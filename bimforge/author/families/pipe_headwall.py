"""pipe-headwall -- Caltrans D89 pipe-culvert headwalls (straight and "L",
single/double, circular / CMP round / CMP arch). A HeadwallSection (design-H
cantilever wall) assembled into a stem (SectionPrism, openings cut) + footing
(Prism) main leg, plus an optional perpendicular "L" return leg; concrete by
geometry (CY) and each reinforcing bar drawn (pipe_headwall_rebar: the bars
cut at the openings, and the bars D89 adds round them), one element a mark
and size. The sheet's Reinf LB/LF is a check on them, not the quantity.

Each headwall names its design loading case (`loading_case`, required: no
case is assumed): Case I, level ground with the live load surcharge, takes
D89A's table; Cases II (a 2:1 slope, unlimited) and III (a 1-1/2:1 slope
rising `slope_rise_ft`, 5'-0" Max) take D89B's.
"""
from __future__ import annotations

import math
from collections import defaultdict

from bimforge.author import family_dictionary as fd
from bimforge.author import formwork as fw
from bimforge.author.alignment import WallSection
from bimforge.author.headwall_section import (CASE_3_MAX_SLOPE_RISE_FT,
                                              HeadwallSection)
from bimforge.author.model import Element, StructureModel
from bimforge.author.modified import FIELD_DIMENSIONS
from bimforge.author.opening_cut import Opening
from bimforge.author.pipe_headwall_rebar import leg_bars
from bimforge.author.primitives import (Prism, SectionPrism, bar_role,
                                        circle_poly)
from bimforge.author.spatial import ROADSIDE_PARTS, facility_default

REQUIRED = ("tables", "headwalls")

#: Pipe invert above the top of footing when an opening gives neither
#: `invert_z_ft` nor `center_z_ft`: 6 in, the usual Caltrans practice (a
#: project's specs may set another; give it per opening). The concrete
#: under the invert must have thickness - an opening tangent to the footing
#: leaves a zero-thickness pinch the solid-body gate reports.
DEFAULT_INVERT_FT = 0.5

#: the wall's dictionary class in each loading case, its sheet the
#: Reference: D89A for Case I, D89B for Cases II and III; the footing's is
#: the wall's plus "-footing". An "L" headwall's return leg is the same
#: wall and footing.
WALL_CLASS = {1: "pipe-headwall-d89a", 2: "pipe-headwall-d89b",
              3: "pipe-headwall-d89b"}
#: The section attributes each element is built from (M.9)
_STEM_PARTS = ("T",)
_FOOTING_PARTS = ("W", "C", "B", "F")


def _typed(cls, sec: HeadwallSection, parts) -> dict:
    """The Element fields that type an element as dictionary class `cls`,
    written late so no GlobalId moves (Element.typed_late): the dimensions
    the class declares (M.2) and the table values and row it read (M.8).
    DesignHeight is the row's H, which the wall is built to (its stem 1'-0"
    above it); the spec's design H is in the row's route."""
    have = {"DesignHeight": sec.H, "LoadingCase": str(sec.case),
            "SlopeRise": sec.slope_rise, "StemThickness": sec.T,
            "ToeWidth": sec.C, "HeelWidth": sec.B}
    declared = fd.dimensions(cls)
    reads = {}
    for part in parts:
        for p in sec.sources[part]:
            code = FIELD_DIMENSIONS.get(p[-1])
            reads[p] = code if code in declared else str(p[-1])
    return dict(type_name=fd.type_name(cls), psets=fd.reference_psets(cls),
                family_class=cls, typed_late=True,
                dimensions={k: have[k] for k in declared
                            if have[k] is not None},
                table_reads=reads, table_rows=dict(sec.rows))


def circular_void(dia: float, cu: float, cz: float, n: int = 32) -> list:
    """CCW circle of diameter `dia` centred at (cu, cz) in the stem face
    (u = along wall length, z = height): an equal-area polygon that
    remembers its circle (a CircleRing), so the stem's IFC/STEP carry a
    TRUE round opening and its net volume is the true circle's."""
    return circle_poly(dia / 2.0, n, cu, cz)


def arch_void(span: float, rise: float, cu: float, cz_invert: float,
              n: int = 32) -> list:
    """CCW CMP-arch opening: flat invert at z = cz_invert, span wide, with a
    semi-elliptical crown of height `rise`. Centre `cu` along the wall length."""
    a = span / 2.0
    ring = [(cu - a, cz_invert), (cu + a, cz_invert)]      # invert L->R base
    for k in range(1, n):                                  # crown R->L over top
        th = math.pi * k / n
        ring.append((cu + a * math.cos(th), cz_invert + rise * math.sin(th)))
    return ring


def _opening_ring(o: dict, z0: float) -> list:
    """One opening as a CCW void ring in the stem face (u, z).

    Height above the top of footing (z0): `invert_z_ft` (the pipe invert),
    or `center_z_ft` (the centre, as some sheets dimension it); neither ->
    the invert DEFAULT_INVERT_FT up. Was D/3 + 6 in to the CENTRE, which put
    a 36 in pipe's invert exactly on the footing."""
    cu = float(o["center_ft"])
    if o["shape"] == "cmp_arch":
        cz_inv = z0 + float(o.get("invert_z_ft", DEFAULT_INVERT_FT))
        return arch_void(float(o["span_ft"]), float(o["rise_ft"]), cu, cz_inv)
    dia = float(o["dia_ft"])
    if o.get("center_z_ft") is not None:
        cz = z0 + float(o["center_z_ft"])
    else:
        cz = z0 + float(o.get("invert_z_ft", DEFAULT_INVERT_FT)) + dia / 2.0
    return circular_void(dia, cu, cz)


def _formed(kw: dict, areas: dict, choice, default, *, box: bool,
            less: dict | None = None, drop=()) -> dict:
    """`kw` (from _typed) with the element's formwork (G.8): the faces the
    spec's choice (or `default`) forms, less any in `drop` (a face that
    bears on another element), measured from `areas`."""
    faces = tuple(f for f in fw.chosen_faces(choice, default) if f not in drop)
    q, ps, formula = fw.formwork(areas, faces, box=box, less=less)
    return {**kw, "psets": {**kw.get("psets", {}), **ps},
            "form_formula": formula, "_form_q": q}

def _check_openings(name: str, voids: list, length: float, z0: float,
                    z1: float) -> None:
    """Every opening inside the stem face with concrete all round: a void
    touching or crossing the footing, the top of wall or a wall end makes a
    zero-thickness pinch or cuts the stem in two (not a solid body)."""
    for k, ring in enumerate(voids, 1):
        us, zs = [p[0] for p in ring], [p[1] for p in ring]
        why = []
        if min(zs) <= z0 + 1e-6:
            why.append(f"its invert is {min(zs) - z0:+.2f} ft from the top of footing")
        if max(zs) >= z1 - 1e-6:
            why.append(f"its top is {z1 - max(zs):+.2f} ft below the top of wall")
        if min(us) <= 1e-6 or max(us) >= length - 1e-6:
            why.append("it reaches a wall end")
        if why:
            raise ValueError(f"{name}: opening {k} does not fit in the stem - "
                             f"{'; '.join(why)} (set invert_z_ft / center_z_ft"
                             f" / center_ft on the opening)")


def _main_leg(model: StructureModel, name: str, sec: HeadwallSection,
              length: float, openings: list, forms: dict | None = None,
              return_len: float | None = None) -> None:
    forms = forms or {}
    # An L headwall's return stem stands C clear of this stem's far end (it
    # starts at x = length + C, _return_leg), so that end is exposed and is
    # formed like the other. If the corner is later built as one pour, the
    # stem runs on to the return and the contact (T x stem height) comes off
    # the return stem's inner side instead.
    z0, z1 = sec.F, sec.F + sec.stem_height
    face = [(0.0, z0), (length, z0), (length, z1), (0.0, z1)]
    voids = [_opening_ring(o, z0) for o in openings]
    _check_openings(f"{name} headwall stem", voids, length, z0, z1)
    stem = SectionPrism(f"{name} headwall stem", face, sec.T, y0=sec.C,
                        voids=voids, ifc="IfcWall", layer="S-CONC")
    # a voided SectionPrism carries length + net volume only (box-culvert
    # precedent) -- bounding width/height would trip the gate's LxWxH check,
    # and with no width and height it takes no formula (M.3)
    cls = WALL_CLASS[sec.case]
    # both faces lose each pipe opening, so no formula (the stem has none)
    hole = sum(fw.ring_area(r) for r in voids)
    kw = _formed(_typed(cls, sec, _STEM_PARTS),
                 fw.box_faces(length, sec.T, sec.stem_height),
                 forms.get("stem"), 4, box=False,
                 less={"front": hole, "back": hole})
    fq = kw.pop("_form_q")
    model.add(Element.from_geometry(
        stem.name, stem, ifc_class="IfcWall", layer="S-CONC",
        predefined_type="RETAININGWALL", **kw,
        quantities={"length_ft": length, "volume_cf": stem.volume_cf, **fq}))
    foot = Prism(f"{name} headwall footing",
                 [(0.0, 0.0), (length, 0.0), (length, sec.W), (0.0, sec.W)],
                 z_bot=0.0, z_top=sec.F, dims_ft=(length, sec.W),
                 ifc="IfcFooting", layer="S-CONC")
    # the return footing bears on the far end over its own length: the whole
    # W x F, or what a return shorter than W covers, the rest still formed
    bears = min(return_len or 0.0, sec.W) * sec.F
    covered = bool(return_len) and return_len >= sec.W
    kw = _formed(_typed(f"{cls}-footing", sec, _FOOTING_PARTS),
                 fw.box_faces(length, sec.W, sec.F), forms.get("footing"), 4,
                 box=True, drop=("end",) if covered else (),
                 less=None if covered else {"end": bears})
    fq = kw.pop("_form_q")
    model.add(Element.from_geometry(
        foot.name, foot, ifc_class="IfcFooting", layer="S-CONC",
        predefined_type="STRIP_FOOTING", volume_formula="box", **kw,
        quantities={"length_ft": length, "width_ft": sec.W,
                    "height_ft": sec.F, "volume_cf": foot.volume_cf, **fq}))


def _return_leg(model: StructureModel, name: str, sec: HeadwallSection,
                length: float, return_len: float,
                forms: dict | None = None) -> None:
    forms = forms or {}
    # perpendicular leg at the far end (x = length), running +y; no opening,
    # so the stem is a plain vertical box.
    x0 = length
    rstem = Prism(f"{name} headwall return stem",
                  [(x0 + sec.C, 0.0), (x0 + sec.C + sec.T, 0.0),
                   (x0 + sec.C + sec.T, return_len), (x0 + sec.C, return_len)],
                  z_bot=sec.F, z_top=sec.F + sec.stem_height,
                  dims_ft=(return_len, sec.T), ifc="IfcWall", layer="S-CONC")
    rkw = _formed(_typed(WALL_CLASS[sec.case], sec, _STEM_PARTS),
                  fw.box_faces(return_len, sec.T, sec.stem_height),
                  forms.get("return_stem"), 4, box=True)
    rq = rkw.pop("_form_q")
    model.add(Element.from_geometry(
        rstem.name, rstem, ifc_class="IfcWall", layer="S-CONC",
        predefined_type="RETAININGWALL", volume_formula="box", **rkw,
        quantities={"length_ft": return_len, "width_ft": sec.T,
                    "height_ft": sec.stem_height, "volume_cf": rstem.volume_cf,
                    **rq}))
    rfoot = Prism(f"{name} headwall return footing",
                  [(x0, 0.0), (x0 + sec.W, 0.0),
                   (x0 + sec.W, return_len), (x0, return_len)],
                  z_bot=0.0, z_top=sec.F, dims_ft=(return_len, sec.W),
                  ifc="IfcFooting", layer="S-CONC")
    # its inner side (x = x0) bears on the main footing's end: over W x F,
    # or over its whole length where the return is shorter than W
    fkw = _formed(_typed(f"{WALL_CLASS[sec.case]}-footing", sec, _FOOTING_PARTS),
                  fw.box_faces(return_len, sec.W, sec.F),
                  forms.get("return_footing"), 4, box=True,
                  less={"front": min(return_len, sec.W) * sec.F})
    fq = fkw.pop("_form_q")
    model.add(Element.from_geometry(
        rfoot.name, rfoot, ifc_class="IfcFooting", layer="S-CONC",
        predefined_type="STRIP_FOOTING", volume_formula="box", **fkw,
        quantities={"length_ft": return_len, "width_ft": sec.W,
                    "height_ft": sec.F, "volume_cf": rfoot.volume_cf, **fq}))


def _opening(o: dict) -> Opening:
    """An opening as the bars meet it, in the stem face from the top of
    footing (the same placement as _opening_ring's at z0 = 0)."""
    if o["shape"] == "cmp_arch":
        return Opening(float(o["center_ft"]),
                       float(o.get("invert_z_ft", DEFAULT_INVERT_FT)),
                       float(o["span_ft"]) / 2.0, float(o["rise_ft"]),
                       flat_invert=True)
    return Opening.of_ring(_opening_ring(o, 0.0))


def _emit_bars(model, name, bars) -> None:
    """One IfcReinforcingBar a (mark, size), as culvert_headwall's."""
    groups = defaultdict(list)
    for b in bars:
        groups[(b.mark, b.size)].append(b)
    for (mark, size), bs in sorted(groups.items()):
        model.add(Element(
            f"{name} headwall reinforcing {mark} #{size}", "IfcReinforcingBar",
            quantities={"count": len(bs),
                        "length_ft": sum(b.length for b in bs),
                        "weight_lb": sum(b.weight for b in bs)},
            layer="S-REBAR", description=f"#{size} {mark}",
            predefined_type=bar_role(mark), bar_size=size))


def _loading_case(hw) -> int:
    """The headwall's design loading case, which the spec must name; Case
    III's slope rise held to D89B's 5'-0" Max, and no rise on the others."""
    name = hw["name"]
    if hw.get("loading_case") is None:
        raise ValueError(
            f"{name}: loading_case missing -- 1 (level ground with the live "
            f"load surcharge, D89A), 2 (a 2:1 slope, D89B) or 3 (a 1-1/2:1 "
            f"slope rising 5'-0\" Max, D89B); Case I is not assumed")
    case = WallSection.loading_case(hw["loading_case"])
    rise = hw.get("slope_rise_ft")
    if case == 3:
        if isinstance(rise, bool) or not isinstance(rise, (int, float)) \
                or not 0 <= rise <= CASE_3_MAX_SLOPE_RISE_FT:
            raise ValueError(
                f"{name}: Case III's 1-1/2:1 slope rises slope_rise_ft, 0 to "
                f"{CASE_3_MAX_SLOPE_RISE_FT:g} ft (D89B: \"5'-0\", Max\"), "
                f"not {rise!r}")
    elif rise is not None:
        raise ValueError(
            f"{name}: slope_rise_ft is Case III's (D89B); Case {case} "
            f"{'is level' if case == 1 else 'has an unlimited 2:1 slope'}")
    return case


@facility_default("road", parts=ROADSIDE_PARTS)
def build(params: dict, ctx) -> StructureModel:
    missing = [k for k in REQUIRED if params.get(k) is None]
    if missing:
        raise ValueError(f"pipe-headwall params missing {missing}")
    table = params["tables"]
    model = StructureModel("pipe-headwall", ctx)
    model.row_lookup = HeadwallSection.row_key       # how a row is chosen
    for hw in params["headwalls"]:
        name = hw["name"]
        sec = HeadwallSection(hw["design_h_ft"], table, _loading_case(hw),
                              hw.get("slope_rise_ft"))
        length = float(hw["length_ft"])
        openings = hw.get("openings", [])
        forms = hw.get("formwork") or {}
        returned = bool(str(hw.get("form", "straight")).lower() == "l"
                        and hw.get("return_len_ft"))
        _main_leg(model, name, sec, length, openings, forms,
                  float(hw["return_len_ft"]) if returned else None)
        bars = leg_bars(length, sec, [_opening(o) for o in openings])
        if str(hw.get("form", "straight")).lower() == "l" and hw.get("return_len_ft"):
            rl = float(hw["return_len_ft"])
            _return_leg(model, name, sec, length, rl, forms)
            bars += leg_bars(rl, sec, main=False)
        _emit_bars(model, name, bars)
    return model
