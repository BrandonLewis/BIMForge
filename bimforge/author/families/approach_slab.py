"""approach-slab -- Caltrans B9 structure approach slabs (Types N (30), R
(30), R (10), EQ (10)): a skewed RC slab placed at a bridge abutment by
station, skew and roadway width, its concrete shaped as its sheet draws it
(approach_slab_concrete: the seat end of its abutment detail, X-1's overhang
and haunch, X-3's key, the end stagger) and every bar of its sheet placed in
it, holding its cover: the mats, the chosen abutment detail's ties, B9-5's
chairs, the edge details, the end stagger and the longitudinal joint, with
the hardware they call for. A slab with X-3's longitudinal joint is placed
in two stages, an IfcSlab each. Concrete pays by CY per type; the bars by
weight.

The rows ship in the Caltrans pack (caltrans/2025/b9-structure-approach); a
project's tables merge over them. A slab picks its abutment detail by what
the sheet keys it on: the abutment (seat or diaphragm), the movement rating
(MR <= 2" a sealed joint, MR > 2" the joint seal assembly) and, at a Type R
diaphragm, the existing paving notch (12" or 9") and whether it needs B9's
paving notch extension.

Spec: docs/superpowers/specs/2026-08-31-caltrans-b9-approach-slab-design.md
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping

from bimforge.author import family_dictionary as fd
from bimforge.author.alignment import Alignment, _resolve_pob, check_pob_survey
from bimforge.author.approach_slab_concrete import (DIAPHRAGM, GROUND, TOP, E1,
                                                    SlabConcrete, seat_outline)
from bimforge.author.approach_slab_rebar import (
    Opts, SlabGeom, chair_bars, detail_b, diaphragm_tie, edge_bars,
    joint_bars, joint_hardware, mat_bars, stagger_bars, tie_bars)
from bimforge.author.approach_slab_section import ApproachSlabSection
from bimforge.author.model import Element, StructureModel
from bimforge.author.primitives import Bar, bar_role
from bimforge.author.spatial import facility_default
from bimforge.author.sweep import to_model, to_model_elev

REQUIRED = ("alignment", "tables", "slabs")

#: Skew is used in width/cos(skew) throughout (transverse bars, joint, pipe);
#: past this it explodes toward a divide-by-zero. Mirrors the fail-loud bound
#: in culvert_headwall_section (_MAX_SKEW_DEG = 85.0).
_MAX_SKEW_DEG = 85.0

#: B9-1: "SEAT TYPE ABUTMENT", MR <= 2" a sealed joint (B6-21), MR > 2" the
#: joint seal assembly; "DIAPHRAGM TYPE ABUTMENT", "JOINT SEAL, MR <= 1/2""
SEAT_SEALED_MAX_MR_IN = 2.0
DIAPHRAGM_MAX_MR_IN = 0.5

#: the family dictionary class of each B9 type, by its row's key
CLASSES = {"type_n_30": "approach-slab-b9-type-n-30",
           "type_r_30": "approach-slab-b9-type-r-30",
           "type_r_10": "approach-slab-b9-type-r-10",
           "type_eq_10": "approach-slab-b9-type-eq-10"}


def _slab_element_name(name: str, type_key: str) -> str:
    """The IfcSlab concrete element's name for a slab -- the single source of
    truth shared by build() (creation), the pay-isolation check (verification),
    and the bid-side paycodes rules (classification). The type_key suffix lets
    paycodes route concrete CY per slab type (Structural Concrete, Approach
    Slab (Type __))."""
    return f"{name} approach slab {type_key}"


def _stage_names(s) -> list:
    """The names a slab's concrete is placed under: its own, or one a
    stage where B9-5 X-3's longitudinal joint places it in two."""
    tag = s["name"]
    if s.get("longitudinal_joint"):
        return [f"{tag} stage 1", f"{tag} stage 2"]
    return [tag]


class _Frame:
    """The slab's frame (approach_slab_rebar's X, Y, Z) on the alignment:
    X along it in the approach direction from the seat's station, Y to its
    left, Z up from the soffit, in the tangent's frame at the station."""

    def __init__(self, align, ctx, station, approach, z0):
        n0, e0, az = align.point_az(station)
        azr = math.radians(az)
        self.t = (math.cos(azr), math.sin(azr))       # travel unit (n, e)
        self.ln = align.left_normal(station)           # left-normal unit (n, e)
        ap = str(approach).lower()
        if ap not in ("ahead", "back"):
            raise ValueError(f"approach must be 'ahead' or 'back', got {approach!r}")
        self.sign = 1.0 if ap == "ahead" else -1.0
        self.n0, self.e0, self.z0, self.ctx = n0, e0, z0, ctx

    def plan(self, x, y):
        a = self.sign * x
        return to_model(self.ctx, self.n0 + a * self.t[0] + y * self.ln[0],
                        self.e0 + a * self.t[1] + y * self.ln[1])[:2]

    def world(self, p):
        x, y = self.plan(p[0], p[1])
        return (x, y, self.z0 + p[2])

    def tris(self, tris):
        """A mesh's triangles, wound outward in the world: `back` mirrors X,
        which turns every triangle inside out unless it is reversed."""
        return [list(t) if self.sign > 0 else list(t)[::-1] for t in tris]


def _place_bar(frame, b: Bar) -> Bar:
    return Bar(mark=b.mark, host=b.host, size=b.size,
               pts=[frame.world(p) for p in b.pts], bend_r=b.bend_r,
               shape=b.shape, note=b.note)


def _emit_bars(model, frame, tag: str, group: str, bars: list) -> None:
    """One IfcReinforcingBar a bar, its body the bar swept along its placed
    centreline: `<tag> approach <group> <mark> #<size> <n>`, numbered along
    the mark."""
    seen = defaultdict(int)
    for b in bars:
        seen[(b.mark, b.size)] += 1
        model.add(Element(
            f"{tag} approach {group} {b.mark} #{b.size} {seen[(b.mark, b.size)]}",
            "IfcReinforcingBar", geometry=_place_bar(frame, b),
            quantities={"count": 1, "length_ft": b.length,
                        "weight_lb": b.weight},
            layer="S-REBAR", description=f"#{b.size} {b.mark}",
            predefined_type=bar_role(b.mark), bar_size=b.size))


def _emit_pieces(model, frame, tag: str, pieces: list) -> None:
    """One element a piece of hardware: `<tag> approach <group> <n>`."""
    seen = defaultdict(int)
    for p in pieces:
        seen[p.group] += 1
        s = p.solid
        if s["kind"] == "disk":
            geom = {"kind": "swept_disk", "units": "ft",
                    "verts": [frame.world(s["p0"]), frame.world(s["p1"])],
                    "segments": [("line", 0, 1)], "radius": s["radius"]}
            if s.get("inner_radius"):
                geom["inner_radius"] = s["inner_radius"]
        else:
            geom = {"kind": "mesh", "units": "ft",
                    "verts": [frame.world(v) for v in s["verts"]],
                    "tris": frame.tris(s["tris"])}
        model.add(Element(
            f"{tag} approach {p.group} {seen[p.group]}", p.ifc_class,
            geometry=geom, quantities=dict(p.quantities),
            layer="S-STEEL", description=p.description,
            predefined_type=p.predefined_type, object_type=p.object_type))


def _tie_key(s, sec) -> tuple:
    """The abutment detail a slab picks: (its ties' key, the notch
    extension's key or None, whether the diaphragm tie is placed)."""
    tag = s["name"]
    abut = s.get("abutment_type", "seat")
    mr = s.get("movement_rating_in")
    if abut == "seat":
        if mr is None:
            raise ValueError(
                f"{tag}: a seat abutment needs movement_rating_in (B9: MR <= "
                f"2\" takes the sealed joint, MR > 2\" the joint seal assembly)")
        return ("seat_sealed" if float(mr) <= SEAT_SEALED_MAX_MR_IN
                else "seat_jsa"), None, False
    if abut != "diaphragm":
        raise ValueError(f"{tag}: abutment_type must be seat or diaphragm, "
                         f"got {s.get('abutment_type')!r}")
    if mr is not None and float(mr) > DIAPHRAGM_MAX_MR_IN:
        raise ValueError(
            f"{tag}: a diaphragm abutment's joint seal is for MR <= 1/2\" "
            f"(B9), got movement_rating_in {mr}")
    if sec.type_key.startswith("type_r_"):
        notch, ext = s.get("paving_notch_in"), s.get("notch_extension")
        if notch not in (12, 9) or not isinstance(ext, bool):
            raise ValueError(
                f"{tag}: a Type R slab at an existing diaphragm needs "
                f"paving_notch_in (12 or 9) and notch_extension (true or "
                f"false): site facts, no default")
        if "diaphragm" in sec.ties:          # B9-2 draws one notch for both
            return "diaphragm", ("notch_extension" if ext else None), True
        return (f"diaphragm_{notch}",
                f"notch_extension_{notch}" if ext else None, True)
    return "diaphragm", None, True


def _leaves(node, path: tuple):
    """(path, value) of every leaf under `node`, a list a leaf, as
    modified.table_differences compares them."""
    if not isinstance(node, Mapping):
        yield path, node
        return
    for k, v in node.items():
        yield from _leaves(v, path + (k,))


def _slab_reads(s, sec, tables, tie_key, ext_key, sides, joint,
                tie_rod) -> dict:
    """Every table path the slab's concrete, bars and hardware read, each
    named by its path past `b9` (past the type row for the row's own): the
    row, less the abutment details and edges it did not pick, and the B9
    details it shares that this slab uses. A project's change to any of them
    routes the slab modified-by-value."""
    b9 = tables["b9"]
    base = ("b9", "types", sec.type_key)
    picked = {"ties": {tie_key, ext_key}, "seat_end": {tie_key},
              "edges": set(sides.values())}
    reads = {}
    for k, v in b9["types"][sec.type_key].items():
        if k in picked:
            v = {kk: vv for kk, vv in v.items() if kk in picked[k]}
        elif k == "end_stagger" and not s.get("end_stagger_lane_lines_ft"):
            continue
        for p, _ in _leaves(v, (k,)):
            reads[base + p] = ".".join(map(str, p))
    shared = ["cover_in", "chair"]
    shared += ["diaphragm_tie"] if tie_rod else []
    shared += ["paving_notch_extension"] if ext_key else []
    shared += ["longitudinal_joint"] if joint else []
    shared += ["wingwall_seat"] if "E-1" in sides.values() else []
    shared += ["detail_b"] if s.get("detail_b") else []
    for key in shared:
        for p, _ in _leaves(b9.get(key) or {}, (key,)):
            reads[("b9",) + p] = ".".join(map(str, p))
    reads.update({base + ("length_ft",): "length_ft",
                  base + ("thickness_ft",): "thickness_ft",
                  base + ("design_span_ft",): "DesignSpan"})
    return reads


def _sides(s) -> dict:
    """{+1 or -1: edge type} of a slab's `edges` (left, right)."""
    edges = s.get("edges") or {}
    out = {}
    for name, side in (("left", 1.0), ("right", -1.0)):
        kind = edges.get(name, "none")
        if kind not in ("E-1", "E-2", "none"):
            raise ValueError(f"{s['name']}: edges.{name} must be E-1, E-2 or "
                             f"none, got {kind!r}")
        if kind != "none":
            out[side] = kind
    return out


def _joint(s) -> dict | None:
    j = s.get("longitudinal_joint")
    if not j:
        return None
    tag = s["name"]
    if j.get("alternative") not in ("drill_bond", "threaded_rod", "lap"):
        raise ValueError(f"{tag}: longitudinal_joint.alternative must be "
                         f"drill_bond, threaded_rod or lap (B9-5 X-3)")
    if j.get("stage1") not in ("left", "right"):
        raise ValueError(f"{tag}: longitudinal_joint.stage1 must be left or "
                         f"right: the side placed first")
    if j.get("offset_ft") is None:
        raise ValueError(f"{tag}: longitudinal_joint.offset_ft (left of the "
                         f"alignment) is required")
    return dict(j)


def _slab_bars(s, sec, g, o, tie_key, ext_key):
    """Every bar of one slab, in its frame, by group."""
    groups = {}
    lap = None
    if o.joint and o.joint["alternative"] == "lap":
        lj = sec.need("longitudinal_joint (B9-5 X-3)", sec.longitudinal_joint)["lap"]
        bottom = (lj["bottom_freeze_thaw_in"] if s.get("freeze_thaw")
                  else o.joint.get("bottom_lap_in"))
        if bottom is None:
            raise ValueError(
                f"{s['name']}: a lapped longitudinal joint needs bottom_lap_in "
                f"(B9-5 X-3: \"Min LAP\", 3'-6\" only in a Freeze-Thaw Area)")
        lap = {"top": float(lj["top_in"]), "bottom": float(bottom)}
    groups["slab reinforcing"] = mat_bars(sec, g, o, lap)
    ties = sec.tie_bars(tie_key)
    if ext_key:
        ties += sec.tie_bars(ext_key)
    groups["slab reinforcing ties"] = tie_bars(ties, g, o)
    groups["bar chair"] = chair_bars(sec, g, o)
    edges = []
    for side, kind in _sides(s).items():
        detail = sec.edges.get(kind)
        if detail is None:
            raise ValueError(f"{s['name']}: {sec.type_key} ({sec.sheet}) has "
                             f"no Type {kind} edge (have {sorted(sec.edges)})")
        edges += edge_bars(detail, side, g, o)
    groups["slab reinforcing edges"] = edges
    lanes = s.get("end_stagger_lane_lines_ft")
    if lanes:
        st = sec.need("end_stagger (B9-1, B9-2)", sec.end_stagger)
        groups["slab reinforcing end stagger"] = stagger_bars(
            st, [float(y) for y in lanes], sec, g, o)
    groups["slab reinforcing joint"] = joint_bars(sec, g, o)
    return groups


def _hardware(s, sec, g, o, tie_rod: bool, top_z: float) -> list:
    out = diaphragm_tie(sec, g, o, top_z) if tie_rod else []
    db = s.get("detail_b")
    if db:
        side = {"left": 1.0, "right": -1.0}.get(db.get("side"))
        if side is None:
            raise ValueError(f"{s['name']}: detail_b.side must be left or right "
                             f"(the low side)")
        if _sides(s).get(side) != "E-2" or not sec.edges.get("E-2", {}).get("detail_b"):
            raise ValueError(f"{s['name']}: Detail B is on a Type E-2 edge "
                             f"(B9-5 X-2): edges.{db['side']} must be E-2")
        if db.get("form") not in ("plate", "angle"):
            raise ValueError(f"{s['name']}: detail_b.form must be plate (bent "
                             f"PL 1/4 x 6) or angle (Note A: L3 x 3 x 1/4)")
        if db.get("end_ft") is None:
            raise ValueError(
                f"{s['name']}: detail_b.end_ft is required: B9-5 Note 1 ends "
                f"the plate at the barrier transition, the wingwall's end or "
                f"the slab's end, as the site has it")
        out += detail_b(sec, side, db["form"], float(db["end_ft"]), g)
    out += joint_hardware(sec, g, o)
    return out


def _dimensions(cls, sec, s) -> dict:
    """The dimensions the class declares: B9-5's design span (L1), the
    abutment, and the movement rating where the spec gives one."""
    have = {"DesignSpan": sec.design_span_ft,
            "AbutmentType": s.get("abutment_type", "seat")}
    if s.get("movement_rating_in") is not None:
        have["MovementRating"] = float(s["movement_rating_in"]) / 12.0
    return {code: have[code] for code in fd.dimensions(cls) if code in have}


def _add_joint_and_drainage(model, tag, s, width, skew, area):
    """Optional transverse joint (LF) and under-slab drainage (TPB area + pipe
    LF) -- each toggleable (default on), each on its own layer/ifc class so it
    never folds into the concrete CY pay line. The joint and slotted pipe run
    parallel to BB/EB along the skewed abutment edge, so their LF stretches by
    1/cos(skew) -- the same factor the transverse rebar uses. The TPB pad is
    the slab's plan area, `area`, as its concrete is shaped (an end stagger
    grows it past length x width)."""
    skew_w = float(width) / math.cos(math.radians(skew))
    if s.get("joint", True):
        # a thin ribbon across the roadway (transverse) end of the slab
        model.add(Element(
            f"{tag} approach joint", "IfcCovering",
            quantities={"length_ft": skew_w},
            layer="S-CONC-JT", predefined_type="MEMBRANE",
            description="expansion joint filler + seal (B9)"))
    if s.get("drainage", True):
        # TPB pad = slab footprint area; slotted pipe = one run across the width
        model.add(Element(
            f"{tag} approach drainage TPB", "IfcBuildingElementProxy",
            object_type="TREATED_PERMEABLE_BASE", quantities={"area_sf": area},
            layer="S-DRAIN", description="treated permeable base (B9-6)"))
        model.add(Element(
            f"{tag} approach drainage pipe", "IfcPipeSegment",
            quantities={"length_ft": skew_w},
            layer="S-DRAIN", description="3-inch slotted plastic pipe (B9-6)"))


def _slab_length(s, sec) -> float:
    """The slab's length along the lane lines: the spec's, held to the
    sheet's ("30'-0" Min & VARIES"; "10'-0"")."""
    want = s.get("length_ft")
    if want is None:
        return sec.length_ft
    want = float(want)
    if sec.length_varies and want < sec.length_ft - 1e-9:
        raise ValueError(f"{s['name']}: length_ft {want} is under {sec.sheet}'s "
                         f"{sec.length_ft:g} ft minimum")
    if not sec.length_varies and abs(want - sec.length_ft) > 1e-9:
        raise ValueError(f"{s['name']}: {sec.sheet}'s slab is {sec.length_ft:g} "
                         f"ft long, not {want}")
    return want


def _e1(s, sec, sides) -> list:
    """Each E-1 edge's X-1 geometry: the spec's overhang and wingwall (the
    site's: "9" Max", "MATCH DECK OVERHANG"), the pack's drain and haunch."""
    out = []
    ws = s.get("wingwall_seat") or {}
    for name in ws:
        if sides.get({"left": 1.0, "right": -1.0}.get(name)) != "E-1":
            raise ValueError(f"{s['name']}: wingwall_seat.{name} is for a Type "
                             f"E-1 edge (B9-5 X-1), and edges.{name} is not E-1")
    for side, kind in sides.items():
        if kind != "E-1":
            continue
        name = "left" if side > 0 else "right"
        site = ws.get(name)
        need = ("overhang_in", "overhang_depth_in", "wall_in")
        if not isinstance(site, Mapping) or any(site.get(k) is None for k in need):
            raise ValueError(
                f"{s['name']}: a Type E-1 edge needs wingwall_seat.{name} "
                f"{{overhang_in, overhang_depth_in, wall_in}} (B9-5 X-1: the "
                f"overhang \"9\" Max\", its depth \"MATCH DECK OVERHANG\", the "
                f"wingwall's thickness): site facts, no default")
        x1 = sec.need("wingwall_seat (B9-5 X-1)", sec.wingwall_seat)
        out.append(E1(side=side, overhang=float(site["overhang_in"]) / 12.0,
                      overhang_depth=float(site["overhang_depth_in"]) / 12.0,
                      wall=float(site["wall_in"]) / 12.0,
                      drain=float(x1["drain_in"]) / 12.0,
                      haunch_w=float(x1["haunch_width_in"]) / 12.0,
                      haunch_d=float(x1["haunch_depth_in"]) / 12.0))
    return out


def _concrete(s, sec, tie_key, ext_key, length, width, k, sides, joint, o):
    """The slab's shaped concrete: the seat end the abutment detail draws,
    the E-1 overhang and haunch, X-3's key, the end stagger."""
    outline = seat_outline(sec, tie_key, s.get("paving_notch_in"),
                           extension=bool(ext_key))
    key = None
    if joint and joint["alternative"] in ("drill_bond", "threaded_rod"):
        kj = sec.need("longitudinal_joint.key (B9-5 X-3)",
                      (sec.longitudinal_joint or {}).get("key"))
        h = float(kj["height_in"]) / 12.0
        key = {"depth": float(kj["depth_in"]) / 12.0,
               "bottom": sec.thickness_ft / 2.0 - h / 2.0,
               "top": sec.thickness_ft / 2.0 + h / 2.0}
    return SlabConcrete(
        outline, length, width, sec.thickness_ft, k, e1=_e1(s, sec, sides),
        joint=joint, key=key,
        stagger=[float(y) for y in s.get("end_stagger_lane_lines_ft") or ()],
        cover={TOP: o.top_in / 12.0, GROUND: o.ground_in / 12.0,
               DIAPHRAGM: o.diaphragm_in / 12.0})


def _emit_slab(model, frame, s, sec, conc, reads: dict) -> None:
    """The slab's concrete: one IfcSlab, or one a stage where X-3 places it
    in two, its body the shells of its bands."""
    tag = s["name"]
    shells = conc.shells()
    stages = sorted({st for st, *_ in shells})
    cls = CLASSES.get(sec.type_key)
    for stage in stages:
        mine = [sh for sh in shells if sh[0] == stage]
        geoms = []
        for _st, verts, tris, _vol, plan in mine:
            geoms.append({"kind": "mesh", "units": "ft",
                          "verts": [frame.world(v) for v in verts],
                          "tris": frame.tris(tris),
                          "plan": [[frame.plan(x, y) for x, y in quad]
                                   for quad in plan]})
        vol = sum(sh[3] for sh in mine)
        area = conc.plan_area(stage)
        typed = {}
        if cls and fd.has_class(cls):
            typed = dict(
                type_name=fd.type_name(cls), psets=fd.reference_psets(cls),
                family_class=cls, typed_late=True,
                dimensions=_dimensions(cls, sec, s), volume_formula="box",
                table_reads=reads)
        name = _stage_names(s)[stage - 1] if stage else tag
        model.add(Element(
            _slab_element_name(name, sec.type_key), "IfcSlab", geometry=geoms,
            layer="S-CONC-OTLN", predefined_type="APPROACH_SLAB", **typed,
            quantities={"length_ft": conc.L, "width_ft": area / conc.L,
                        "height_ft": vol / area, "area_sf": area,
                        "volume_cf": vol}))


@facility_default("bridge", parts=[{
    "match": ".",
    "part": {"name": "Abutment 1", "predefined_type": "ABUTMENT"},
}])
def build(params: dict, ctx) -> StructureModel:
    missing = [k for k in REQUIRED if params.get(k) is None]
    if missing:
        raise ValueError(f"approach-slab params missing {missing}")
    pl = params["alignment"]
    pob = _resolve_pob(pl)
    check_pob_survey(pob, ctx, "approach-slab")
    align = Alignment(pob, pl["run"], name=pl.get("name", "P"))
    tables = params["tables"]
    model = StructureModel("approach-slab", ctx)

    for s in params["slabs"]:
        tag = s["name"]
        sec = ApproachSlabSection(s["slab_type"], tables)
        width = float(s["width_ft"])
        if width <= 0.0:
            raise ValueError(f"{tag}: width_ft must be positive")
        length = _slab_length(s, sec)
        # the soffit is an elevation: model z = E - base_h (ProjectContext.local)
        z0 = to_model_elev(ctx, float(s.get("soffit_elev_ft", 0.0)))
        skew = float(s.get("skew_deg", 0.0))
        if abs(skew) > _MAX_SKEW_DEG:
            raise ValueError(
                f"{tag}: skew_deg {skew} exceeds +/-{_MAX_SKEW_DEG} deg "
                f"(width/cos(skew) becomes unstable near 90 deg)")
        frame = _Frame(align, ctx, float(s["station"]),
                       s.get("approach", "ahead"), z0)
        k = frame.sign * math.tan(math.radians(skew))
        tie_key, ext_key, tie_rod = _tie_key(s, sec)
        ft = bool(s.get("freeze_thaw", False))
        transverse = s.get("transverse", "normal")
        if transverse not in ("normal", "bb"):
            raise ValueError(f"{tag}: transverse must be normal (to the lane "
                             f"lines) or bb (parallel to BB or EB, Note 4)")
        sides = _sides(s)
        for side, kind in sides.items():
            if kind not in sec.edges:
                raise ValueError(f"{tag}: {sec.type_key} ({sec.sheet}) has no "
                                 f"Type {kind} edge (have {sorted(sec.edges)})")
        joint = _joint(s)
        o = Opts(top_in=sec.cover("top", ft), ground_in=sec.cover("ground"),
                 diaphragm_in=sec.cover("notch_extension_diaphragm"),
                 transverse=transverse,
                 joint=joint, edge_zones={
                     side: float(sec.edges[kind].get("zone_in", 0.0)) / 12.0
                     for side, kind in sides.items()
                     if kind in sec.edges and sec.edges[kind].get("zone_in")})
        conc = _concrete(s, sec, tie_key, ext_key, length, width, k, sides,
                         joint, o)
        g = SlabGeom(L=length, W=width, T=sec.thickness_ft, k=k, conc=conc)
        _emit_slab(model, frame, s, sec, conc, _slab_reads(
            s, sec, tables, tie_key, ext_key, sides, joint, tie_rod))

        for group, bars in _slab_bars(s, sec, g, o, tie_key, ext_key).items():
            _emit_bars(model, frame, tag, group, bars)
        _emit_pieces(model, frame, tag,
                     _hardware(s, sec, g, o, tie_rod, sec.thickness_ft))
        _add_joint_and_drainage(model, tag, s, width, skew, conc.plan_area())
    model.checks.append(_check_length_vs_type_key(params))
    model.checks.append(_check_pay_isolation(params))
    return model


def _check_length_vs_type_key(params):
    def check(model):
        fail = []
        tables = params["tables"]
        for s in params["slabs"]:
            sec = ApproachSlabSection(s["slab_type"], tables)
            if abs(sec.length_ft - sec.key_length_ft) > 1e-6:
                fail.append(
                    f"{s['name']}: type key {sec.type_key!r} encodes "
                    f"{sec.key_length_ft} ft but row length_ft is {sec.length_ft}")
        return fail
    return check


def _check_pay_isolation(params):
    def check(model):
        slab_names = {_slab_element_name(n, s["slab_type"])
                      for s in params["slabs"] for n in _stage_names(s)}
        fail = []
        for e in model.elements:
            if e.ifc_class == "IfcSlab" and e.name not in slab_names:
                fail.append(
                    f"{e.name}: non-slab element carries IfcSlab (concrete pay "
                    f"class) -- would fold into the CY pay line")
        return fail
    return check
