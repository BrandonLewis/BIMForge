"""culvert-wingwall -- Caltrans box-culvert wingwalls (D84 Types A/B/C straight
flared, D85 Type D straight & Type E stepped, D86 warped). The straight and
warped kinds are a tapering cantilever retaining wall: stem + footing (+
stiffening beam for warped). The stepped kind is D85 Type E as drawn: both
walls stepped on the box's invert extended as an apron, with the cutoff wall,
no footing (wingwall_type_e). Concrete is geometry-derived (CY). Type E's
bars are each placed, one IfcReinforcingBar a bar; the warped kind's are a
generated per-mark schedule (wingwall_rebar), one weight-only
IfcReinforcingBar per mark; the straight kinds keep a supplied explicit
`reinf_lb` (their steel is by-reference to the adjoining box).

Typed (X.6) by the family dictionary's classes, each with its standard plan
as Reference: a straight wingwall by its `type` (D84 A, B or C; untyped
when the spec gives none), the stepped kind as D85 Type E, the warped kind
as D86A.

A typed straight wingwall is B3 Type 1's section (D84 Note 1: B3-1A, 1B
or 1C by its loading case), read from the row of its H, so its stem and
footing say what they read and are routed (M.8); a value its spec gives
in the row's place is a difference. The stepped and warped kinds' tables
feed only their bars, which are not typed: they carry no route.
"""
from __future__ import annotations

import re
from collections import defaultdict

from bimforge.author import family_dictionary as fd
from bimforge.author.alignment import WallSection
from bimforge.author.families.standard_plan import _STEM_PARTS, _table_reads
from bimforge.author.model import Element, StructureModel
from bimforge.author.primitives import BatteredWall, Prism, bar_role
from bimforge.author.spatial import facility_default
from bimforge.author.wingwall_rebar import wingwall_bars
from bimforge.author.wingwall_section import (
    WarpedStem, stiffening_beam_prism, taper_footing_prism, taper_stem_prism)
from bimforge.author.wingwall_steel import WingwallSteel
from bimforge.author.wingwall_type_e import type_e

REQUIRED = ("wingwalls",)


#: a wingwall stem retains the fill; its footing (and toe cutoff) runs
#: under it
_PREDEFINED = {"IfcWall": "RETAININGWALL", "IfcFooting": "STRIP_FOOTING",
               "IfcBeam": "HATSTONE"}

#: a straight wingwall's D84 type -> its stem's dictionary class; the
#: footing's is the stem's plus "-footing"
STRAIGHT = {t: f"culvert-wingwall-d84-type-{t.lower()}" for t in "ABC"}
#: a straight wingwall's B3-1 section part -> the spec key that gives it
#: in place of its row's: a typed wall's own value (recorded as a
#: difference), an untyped wall's section
INLINE = {"T": "stem_t_ft", "C": "toe_ft", "B": "heel_ft", "F": "foot_t_ft"}
STEPPED = "culvert-wingwall-d85-type-e"
#: what a D84 footing is built from: its toe and heel (its width C + B),
#: not the row's W, which it does not read
_FOOTING_PARTS = ("C", "B", "F", "slope")
WARPED = "culvert-wingwall-d86a-warped"


def _typed(cls: str | None) -> dict:
    """The Element fields that type an element as dictionary class `cls`,
    written late so no GlobalId moves (Element.typed_late); {} for None."""
    if cls is None:
        return {}
    return dict(type_name=fd.type_name(cls), psets=fd.reference_psets(cls),
                family_class=cls, typed_late=True)


def _add_geom(model: StructureModel, prism, ifc: str, box: bool,
              cls: str | None = None, routed: dict | None = None) -> None:
    """Add a concrete Element from a Prism (or a BatteredWall). Clean boxes
    (with dims_ft) carry L x W x H so the gate's LxWxH==volume invariant
    holds; sloped/trapezoid prisms carry length + volume only (which the
    gate skips). Typed as `cls`, or by the fields `routed` gives (`_routed`)."""
    q = {"volume_cf": prism.volume_cf}
    xs = [p[0] for p in prism.base]
    q["length_ft"] = max(xs) - min(xs)
    if box and prism.dims_ft is not None:
        q["width_ft"] = prism.dims_ft[1]
        q["height_ft"] = (prism.z_top - prism.z_bot)
    model.add(Element.from_geometry(prism.name, prism, ifc_class=ifc,
                                    layer=prism.layer,
                                    predefined_type=_PREDEFINED.get(ifc),
                                    quantities=q,
                                    **(routed if routed is not None
                                       else _typed(cls))))


def _emit_bars(model: StructureModel, hw: dict, bars: list) -> None:
    """Emit one weight-only IfcReinforcingBar per (mark, size): count, total
    length, total weight -- aggregated into BAR-STEEL-WW by the paycode. The
    name keeps 'wingwall reinforcing' (the steel paycode rule matches it first,
    so the 'beam' mark is not miscoded as concrete by the `wingwall.*beam`
    rule); the description carries the mark + size for the bar-bending
    schedule."""
    groups: dict = defaultdict(list)
    for b in bars:
        groups[(b.mark, b.size)].append(b)
    for (mark, size), bs in sorted(groups.items()):
        model.add(Element(
            f"{hw['name']} wingwall reinforcing {mark} #{size}",
            "IfcReinforcingBar",
            quantities={"count": len(bs),
                        "length_ft": sum(b.length for b in bs),
                        "weight_lb": sum(b.weight for b in bs)},
            layer="S-REBAR", description=f"#{size} {mark}",
            predefined_type=bar_role(mark), bar_size=size))


def _emit_placed_bars(model: StructureModel, hw: dict, bars: list) -> None:
    """One IfcReinforcingBar a bar, its body the bar swept along its placed
    centreline: `<name> wingwall reinforcing <mark> #<size> <n>`, numbered
    along the mark."""
    seen: dict = defaultdict(int)
    for b in bars:
        seen[(b.mark, b.size)] += 1
        model.add(Element(
            f"{hw['name']} wingwall reinforcing {b.mark} #{b.size} "
            f"{seen[(b.mark, b.size)]}", "IfcReinforcingBar", geometry=b,
            quantities={"count": 1, "length_ft": b.length,
                        "weight_lb": b.weight},
            layer="S-REBAR", description=f"#{b.size} {b.mark}",
            predefined_type=bar_role(b.mark), bar_size=b.size))


def _loading_case(hw: dict) -> int:
    """A D84 wingwall's loading case, which the spec must name (D84's
    Detail of Design Loading Cases, B3-1A/1B/1C): Case 1 is not assumed."""
    if hw.get("loading_case") is None:
        raise ValueError(
            f"{hw['name']}: loading_case missing -- 1 (level ground), 2 (2:1 "
            f"backslope) or 3 (1-1/2:1 backslope); Case 1 is not assumed")
    return WallSection.loading_case(hw["loading_case"])


def _section(hw: dict, ws: WallSection):
    """A D84 wall's (T, C, B, F) from its B3-1 row `ws`, each the spec's
    own (`INLINE`) where it gives another, and {part: difference} for
    those: the row's value standard, the spec's actual (M.8), and the
    table path it replaced, so `modified.assign_routes` measures it
    against the pack's value there, not a project table's."""
    got, diffs = {}, {}
    for part, key in INLINE.items():
        row = getattr(ws, part)
        own = hw.get(key)
        if own is None or abs(float(own) - row) < 1e-9:
            got[part] = row
            continue
        got[part] = float(own)
        diffs[part] = {"name": f"{part}_ft", "standard": row,
                       "actual": float(own),
                       "source": f"spec {hw['name']}.{key}"}
        paths = ws.sources.get(part) or ()
        if len(paths) == 1:
            diffs[part]["path"] = paths[0]
    return got, diffs


def _routed(cls: str, ws: WallSection, parts, diffs: dict) -> dict:
    """`_typed(cls)` with what the element read of its B3-1 row (M.9): the
    `parts` the spec does not give in its place, and the spec's own as
    differences."""
    read = [p for p in parts if p not in diffs]
    return dict(_typed(cls), table_reads=_table_reads(cls, ws, read),
                table_rows=dict(ws.rows),
                differences=[diffs[p] for p in parts if p in diffs])


def _straight(model: StructureModel, hw: dict, table: dict) -> float:
    """A/B/C/D straight flared wingwall: sloped-top stem + footing. Returns the
    total run length (for reinforcing).

    D84 Note 1 sends Types A, B and C to B3-1A/1B/1C: a typed wall is B3
    Type 1's section in its loading case, read from the row of its H at
    the culvert (`wall_h_ft`; up to 6" over H stays on that H's row, D84
    Note 5), its stem's front face vertical and its back battered as the
    row says. The stem stands `wall_h_ft` at the culvert. An untyped wall
    is the spec's own section."""
    name = hw["name"]
    cls = STRAIGHT.get(hw.get("type"))
    if hw.get("type") is not None and cls is None:
        raise ValueError(f"{name}: a straight wingwall's type is one of "
                         f"{sorted(STRAIGHT)}, not {hw['type']!r}")
    L = float(hw["length_ft"])
    h_max, h_min = float(hw["wall_h_ft"]), float(hw["min_h_ft"])
    heel_toe = hw.get("heel_toe_ft")
    if cls is None:
        T, C, B, F = (float(hw[k]) for k in INLINE.values())
        stem = taper_stem_prism(L, T, C, F, h_max, h_min,
                                name=f"{name} wingwall stem")
        _add_geom(model, stem, "IfcWall", box=False)
        foot = taper_footing_prism(L, C, B, F, heel_toe=heel_toe,
                                   name=f"{name} wingwall footing")
        _add_geom(model, foot, "IfcFooting", box=heel_toe is None)
        return L
    ws = WallSection("1", h_max, table, _loading_case(hw),
                     hw.get("slope_rise_ft"))
    sec, diffs = _section(hw, ws)
    T, C, B, F = sec["T"], sec["C"], sec["B"], sec["F"]
    stem = BatteredWall(f"{name} wingwall stem", [(0.0, C), (L, C)],
                        [(0.0, F + h_max), (L, F + h_min)], 0, F, T,
                        ws.batter, -1.0, ifc="IfcWall", layer="S-CONC")
    _add_geom(model, stem, "IfcWall", box=False,
              routed=_routed(cls, ws, _STEM_PARTS, diffs))
    foot = taper_footing_prism(L, C, B, F, heel_toe=heel_toe,
                               name=f"{name} wingwall footing")
    _add_geom(model, foot, "IfcFooting", box=heel_toe is None,
              routed=_routed(f"{cls}-footing", ws, _FOOTING_PARTS, diffs))
    return L


def _stepped_class(prism) -> str:
    """The Type E class of one of type_e's prisms: the apron (the only
    slab), the cutoff, or a step of a wall."""
    if prism.ifc == "IfcSlab":
        return f"{STEPPED}-apron"
    if prism.name.endswith(" wingwall cutoff"):
        return f"{STEPPED}-cutoff"
    return STEPPED


def _stepped(model: StructureModel, hw: dict, steel) -> None:
    """D85 Type E: both walls stepped on the box's invert extended as an
    apron, the cutoff across the end and back two steps; every bar placed
    (wingwall_type_e). The table row is keyed by the box's H, rounded up."""
    row = steel.type_e(float(hw["box"]["height_ft"]))
    _te, prisms, bars = type_e(hw, row)
    for p in prisms:
        _add_geom(model, p, p.ifc, box=p.dims_ft is not None,
                  cls=_stepped_class(p))
    _emit_placed_bars(model, hw, bars)


def _warped(model: StructureModel, hw: dict) -> float:
    """D86 warped wingwall: twisted-face stem + optional stiffening beam / toe
    cutoff. Returns the total length."""
    name = hw["name"]
    L = float(hw["length_ft"])
    T, C, B, F = (float(hw["stem_t_ft"]), float(hw["toe_ft"]),
                  float(hw["heel_ft"]), float(hw["foot_t_ft"]))
    h_max = float(hw["wall_h_ft"])
    h_min = float(hw["min_h_ft"])
    batter = float(hw.get("batter_toe", 0.0))
    stem = WarpedStem(f"{name} wingwall stem", length=L, stem_t=T, toe=C,
                      foot_t=F, h_max=h_max, h_min=h_min, batter_toe=batter)
    _add_geom(model, stem, "IfcWall", box=False, cls=WARPED)
    foot = taper_footing_prism(L, C, B, F, heel_toe=hw.get("heel_toe_ft"),
                               name=f"{name} wingwall footing")
    _add_geom(model, foot, "IfcFooting", box=hw.get("heel_toe_ft") is None,
              cls=f"{WARPED}-footing")
    sb = hw.get("stiffening_beam")
    if sb:
        beam = stiffening_beam_prism(L, float(sb["w_ft"]), float(sb["d_ft"]),
                                     z0=F + h_max, toe=C,
                                     name=f"{name} wingwall stiffening beam")
        _add_geom(model, beam, "IfcBeam", box=True,
                  cls=f"{WARPED}-stiffening-beam")
    tc = hw.get("toe_cutoff")
    if tc:
        cw, cd = float(tc["w_ft"]), float(tc["d_ft"])
        cut = Prism(f"{name} wingwall toe cutoff",
                    [(0.0, 0.0), (L, 0.0), (L, cw), (0.0, cw)],
                    z_bot=-cd, z_top=0.0, dims_ft=(L, cw),
                    ifc="IfcFooting", layer="S-CONC")
        _add_geom(model, cut, "IfcFooting", box=True,
                  cls=f"{WARPED}-toe-cutoff")
    return L


def _default_parts(model) -> list[dict]:
    """One part per wingwall the family built (C.13), `Wingwall <name>`
    (ABUTMENT), its members named `<name> wingwall ...`. Every wall has one
    `<name> wingwall footing`, or a Type E one `<name> wingwall apron`,
    which gives the names, spaces and all; longest first, so `West` never
    takes `West wall`'s members. As the example's own spatial_parts read."""
    names = {m.group(1) for el in model.elements
             if (m := re.fullmatch(r"(.+) wingwall (?:footing|apron)",
                                   el.name))}
    return [{"match": f"^{re.escape(name)} wingwall\\b",
             "part": {"name": f"Wingwall {name}",
                      "predefined_type": "ABUTMENT"}}
            for name in sorted(names, key=lambda n: (-len(n), n))]


@facility_default("bridge", predefined_type="CULVERT", parts=_default_parts)
def build(params: dict, ctx) -> StructureModel:
    missing = [k for k in REQUIRED if params.get(k) is None]
    if missing:
        raise ValueError(f"culvert-wingwall params missing {missing}")
    table = params.get("tables") or {}
    steel = WingwallSteel(table["steel"]) if table.get("steel") else None
    model = StructureModel("culvert-wingwall", ctx)
    model.row_lookup = WallSection.row_key          # how a B3 row is chosen
    for hw in params["wingwalls"]:
        kind = hw.get("kind", "straight")
        if kind == "straight":
            total_len = _straight(model, hw, table)
            if hw.get("reinf_lb"):                # skip None/0 (parity w/ R19)
                model.add(Element(
                    f"{hw['name']} wingwall reinforcing", "IfcReinforcingBar",
                    quantities={"length_ft": total_len,
                                "weight_lb": float(hw["reinf_lb"])},
                    layer="S-REBAR"))
        elif kind in ("stepped", "warped"):
            if hw.get("type") is not None:
                # D85 and D86A draw one type each, which the kind already
                # names: a D84 type here would be dropped unread
                raise ValueError(
                    f"{hw['name']}: type (D84 A/B/C) is a straight "
                    f"wingwall's; a {kind} wingwall takes none")
            if steel is None:
                raise ValueError(
                    f"{hw['name']}: {kind} wingwall needs a steel table "
                    f"(params.tables.steel)")
            if kind == "stepped":
                _stepped(model, hw, steel)
            else:
                _warped(model, hw)
                _emit_bars(model, hw, wingwall_bars(
                    hw, steel, float(hw.get("cover_in", 2.0))))
        else:
            raise ValueError(f"{hw['name']}: unknown wingwall kind {kind!r}")
    return model
