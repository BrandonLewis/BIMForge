"""Approach-slab reinforcement and hardware, each bar and piece placed (the
B9 sheets' bars, one by one).

Everything is authored in the slab's own frame, feet: X along the lane
lines in the direction the slab runs off the seat, Y across it to the left,
Z up from the soffit. BB or EB is the line X = k*Y, k = tan(skew) signed
for the approach direction, and the slab is k*Y <= X <= k*Y + L, |Y| <=
W/2. The family maps the frame onto the alignment (a rigid motion, so every
length here is the placed length).

Mats (B9 Section A-A): the long bars run parallel to the lane lines at
their spacing across the roadway; the transverse bars run normal to the
lane lines at their spacing along the centreline, each cut to the
parallelogram (or, `transverse: bb`, B9-1 Note 4's option, parallel to BB
or EB). Bottom long bars lowest, the transverse bars on them; top long
bars highest, the transverse bars under them. Each mat holds its clear
cover (the pack's cover_in) to the slab's faces.

Ties: each abutment detail's bars, from the pack's (u, z) corners. A bar
`along: lane` repeats at its spacing across the roadway; `along: normal`
repeats along BB or EB, normal to it, and a bar the skew would push out of
the slab's side is left out. A bar whose drawn leg is too short for two
standard bends (ACI 318's 6 db inside diameter) bends on half that leg.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from bimforge.author.primitives import (BAR_PROPS, STEEL_LB_PER_IN3, Bar,
                                        bar_stations)

_IN = 1.0 / 12.0
#: a transverse bar the skew cuts shorter than this is not placed
MIN_PIECE_FT = 1.0


def db_ft(size: int) -> float:
    return BAR_PROPS[int(size)][0] * _IN


def standard_bend_r(size: int) -> float:
    """ACI 318-19 Table 25.3.2, #3 to #8: inside diameter 6 db, so the
    centreline radius is 3.5 db (RebarBuilder's default)."""
    return 3.5 * db_ft(size)


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _len(a):
    return math.sqrt(sum(x * x for x in a))


def fit_bend_r(pts, r: float) -> float:
    """`r`, or the largest radius whose bends fit the polyline's legs: two
    bends on one leg each take r*tan(theta/2) of it."""
    if len(pts) < 3:
        return r
    half = []
    for i in range(1, len(pts) - 1):
        u = _sub(pts[i - 1], pts[i])
        v = _sub(pts[i + 1], pts[i])
        cos = sum(a * b for a, b in zip(u, v)) / (_len(u) * _len(v))
        theta = math.pi - math.acos(max(-1.0, min(1.0, cos)))
        half.append(math.tan(theta / 2.0))
    best = r
    for j in range(len(pts) - 1):
        leg = _len(_sub(pts[j + 1], pts[j]))
        t = (half[j - 1] if j >= 1 else 0.0) + (half[j] if j < len(half) else 0.0)
        if t > 1e-12:
            best = min(best, 0.999 * leg / t)
    return best


def make_bar(mark: str, size: int, pts, host: str = "slab",
             note: str = "") -> Bar:
    pts = [tuple(float(c) for c in p) for p in pts]
    shape = "straight" if len(pts) == 2 else "profiled"
    return Bar(mark=mark, host=host, size=int(size), pts=pts,
               bend_r=fit_bend_r(pts, standard_bend_r(size)), shape=shape,
               note=note)


@dataclass
class SlabGeom:
    """The slab's extent in its frame: length L, width W, thickness T (ft),
    and k = tan(skew), signed for the approach direction."""

    L: float
    W: float
    T: float
    k: float

    @property
    def root(self) -> float:
        return math.sqrt(1.0 + self.k * self.k)

    def bb_x(self, y: float) -> float:
        return self.k * y


@dataclass
class Opts:
    """The slab's choices that move bars: covers (in), the transverse
    direction, the longitudinal joint."""

    top_in: float
    bottom_in: float
    sides_in: float
    transverse: str = "normal"
    joint: dict | None = None
    edge_zones: dict = field(default_factory=dict)    # side -> zone (ft)


# ---------------------------------------------------------------- mats
def mat_levels(sec, o: Opts) -> dict:
    """Each mat's bar-axis height above the soffit, ft."""
    m = sec.mats
    T = sec.thickness_ft
    d = {k: db_ft(m[k]["size"]) for k in m}
    bl = o.bottom_in * _IN + d["bottom_long"] / 2.0
    bt = o.bottom_in * _IN + d["bottom_long"] + d["bottom_tran"] / 2.0
    tl = T - o.top_in * _IN - d["top_long"] / 2.0
    tt = T - o.top_in * _IN - d["top_long"] - d["top_tran"] / 2.0
    return {"bottom_long": bl, "bottom_tran": bt, "top_long": tl,
            "top_tran": tt}


def _joint_y(o: Opts):
    return None if not o.joint else float(o.joint["offset_ft"])


def long_spans(g: SlabGeom, o: Opts, joint_off_ft: float) -> list:
    """The Y spans the long bars are spaced over: the width inside the side
    cover, split at a longitudinal joint `joint_off_ft` off it each side."""
    c = o.sides_in * _IN
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    yj = _joint_y(o)
    if yj is None:
        return [(lo, hi)]
    return [(lo, yj - joint_off_ft), (yj + joint_off_ft, hi)]


def _in_zone(y: float, g: SlabGeom, o: Opts) -> bool:
    """Whether a long bar at `y` lies in an edge detail's zone, where the
    detail's own bars stand in for the mat's."""
    for side, zone in o.edge_zones.items():
        edge = side * g.W / 2.0
        if abs(edge - y) < zone - 1e-9:
            return True
    return False


def tran_span(g: SlabGeom, o: Opts, layer: str, lap: dict) -> list:
    """The Y spans of a transverse bar of `layer` ("top"/"bottom"): the width
    inside the side cover, or, at a longitudinal joint, each stage's own,
    the first stage's lapping on past the joint where the joint laps."""
    c = o.sides_in * _IN
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    yj = _joint_y(o)
    if yj is None:
        return [(lo, hi)]
    s1 = 1.0 if o.joint["stage1"] == "left" else -1.0
    if o.joint["alternative"] == "lap":
        reach = lap[layer] * _IN
        one = (yj - s1 * reach, hi) if s1 > 0 else (lo, yj - s1 * reach)
        two = (lo, yj - c) if s1 > 0 else (yj + c, hi)
        return [one, two]
    return [(lo, yj - c), (yj + c, hi)]


def mat_bars(sec, g: SlabGeom, o: Opts, lap: dict | None = None) -> list:
    m = sec.mats
    z = mat_levels(sec, o)
    c = o.sides_in * _IN
    bars = []
    joint_off = (sec.longitudinal_joint or {}).get("long_bar_offset_in", 3.0) * _IN
    for name in ("bottom_long", "top_long"):
        size, sp = m[name]["size"], m[name]["spacing_in"] * _IN
        for a, b in long_spans(g, o, joint_off):
            for y in bar_stations(a, b, sp):
                if _in_zone(y, g, o):
                    continue
                x0 = g.bb_x(y) + c
                bars.append(make_bar(name, size, [(x0, y, z[name]),
                                                  (x0 + g.L - 2 * c, y, z[name])]))
    for name, layer in (("bottom_tran", "bottom"), ("top_tran", "top")):
        size, sp = m[name]["size"], m[name]["spacing_in"] * _IN
        for a, b in tran_span(g, o, layer, lap or {}):
            bars.extend(_tran_bars(name, size, sp, z[name], a, b, g, c, o))
    return bars


def _tran_bars(name, size, sp, zz, a, b, g, c, o) -> list:
    out = []
    if o.transverse == "bb":
        # parallel to BB or EB, spaced along the centreline (Note 4)
        for x in bar_stations(c, g.L - c, sp):
            out.append(make_bar(name, size, [(x + g.k * a, a, zz),
                                             (x + g.k * b, b, zz)]))
        return out
    # normal to the lane lines, spaced along the centreline, each cut to
    # the parallelogram inside cover
    reach = abs(g.k) * g.W / 2.0
    for x in bar_stations(c - reach, g.L - c + reach, sp):
        lo, hi = a, b
        if abs(g.k) > 1e-12:
            y1, y2 = (x - c) / g.k, (x - g.L + c) / g.k
            lo, hi = max(lo, min(y1, y2)), min(hi, max(y1, y2))
        elif not (c - 1e-9 <= x <= g.L - c + 1e-9):
            continue
        if hi - lo >= MIN_PIECE_FT:
            out.append(make_bar(name, size, [(x, lo, zz), (x, hi, zz)]))
    return out


# ---------------------------------------------------------------- ties
def _detail_normal(bars) -> bool:
    return any(b.get("along") == "normal" for b in bars)


def tie_bars(entries, g: SlabGeom, o: Opts) -> list:
    """Each abutment-detail bar, placed. `entries` is the pack's list."""
    c = o.sides_in * _IN
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    normal = _detail_normal(entries)
    out = []
    for e in entries:
        size = int(e["size"])
        if "at" in e:
            # parallel to BB or EB, one bar at each (u, z)
            for u, zz in e["at"]:
                du = u * _IN * (g.root if normal else 1.0)
                out.append(make_bar(e["mark"], size,
                                    [(g.bb_x(lo) + du, lo, zz * _IN),
                                     (g.bb_x(hi) + du, hi, zz * _IN)]))
            continue
        sp = float(e["spacing_in"]) * _IN
        pts = [(u * _IN, zz * _IN) for u, zz in e["pts"]]
        if e.get("along") == "normal":
            n = (1.0 / g.root, -g.k / g.root)
            for s in bar_stations(lo * g.root, hi * g.root, sp):
                y0 = s / g.root
                p3 = [(g.bb_x(y0) + u * n[0], y0 + u * n[1], zz)
                      for u, zz in pts]
                if all(lo - 1e-9 <= p[1] <= hi + 1e-9 for p in p3):
                    out.append(make_bar(e["mark"], size, p3))
        else:
            for y in bar_stations(lo, hi, sp):
                out.append(make_bar(e["mark"], size,
                                    [(g.bb_x(y) + u, y, zz) for u, zz in pts]))
    return out


# ---------------------------------------------------------------- chairs
def chair_bars(sec, g: SlabGeom, o: Opts) -> list:
    """B9-5 Detail X-4: a #5 chair at its spacing each way, its feet on the
    bottom mat's transverse bars and its top under the top mat's."""
    ch = sec.need("chair (B9-5 X-4)", sec.chair)
    size = int(ch["size"])
    d = db_ft(size)
    z = mat_levels(sec, o)
    m = sec.mats
    z0 = z["bottom_tran"] + db_ft(m["bottom_tran"]["size"]) / 2.0 + d / 2.0
    z1 = z["top_tran"] - db_ft(m["top_tran"]["size"]) / 2.0 - d / 2.0
    h = z1 - z0
    half_top = float(ch["top_in"]) * _IN / 2.0
    half_base = half_top + float(ch["leg_run_per_rise"]) * h
    foot = float(ch["foot_in"]) * _IN
    c = o.sides_in * _IN
    out = []
    for y in bar_stations(-g.W / 2.0 + c, g.W / 2.0 - c, float(ch["tran_ft"])):
        x_lo = g.bb_x(y) + c + half_base
        for x in bar_stations(x_lo, x_lo + g.L - 2 * (c + half_base),
                              float(ch["long_ft"])):
            out.append(make_bar("chair", size, [
                (x - half_base, y - foot, z0), (x - half_base, y, z0),
                (x - half_top, y, z1), (x + half_top, y, z1),
                (x + half_base, y, z0), (x + half_base, y + foot, z0)]))
    return out


# ---------------------------------------------------------------- edges
def edge_bars(detail: dict, side: float, g: SlabGeom, o: Opts) -> list:
    """An edge detail's bars (B9-5 X-1, X-2) on the side `side` (+1 left,
    -1 right): its continuous bars along the edge, its transverse bars normal
    to the lane lines from the deck joint end to the far end."""
    c = o.sides_in * _IN
    edge = side * g.W / 2.0
    out = []
    cont = detail.get("cont")
    if cont:
        for u, zz in cont["at"]:
            y = edge - side * u * _IN
            x0 = g.bb_x(y) + c
            out.append(make_bar("edge_cont", cont["size"],
                                [(x0, y, zz * _IN), (x0 + g.L - 2 * c, y, zz * _IN)]))
    for t in detail.get("transverse") or ():
        y1 = edge - side * float(t["offset_in"]) * _IN
        y2 = y1 - side * float(t["length_in"]) * _IN
        a = max(g.bb_x(y1), g.bb_x(y2)) + c
        b = min(g.bb_x(y1), g.bb_x(y2)) + g.L - c
        zz = float(t["z_in"]) * _IN
        for x in bar_stations(a, b, float(t["spacing_in"]) * _IN):
            out.append(make_bar(t["mark"], t["size"], [(x, y1, zz), (x, y2, zz)]))
    return out


def stagger_bars(st: dict, lane_lines, sec, g: SlabGeom, o: Opts) -> list:
    """END STAGGER DETAIL: across each lane line, the #6 x 8'-0" bars top
    and bottom, parallel to BB or EB, at their spacing in from the far end."""
    z = mat_levels(sec, o)
    c = o.sides_in * _IN
    size = int(st["size"])
    half = float(st["length_in"]) * _IN / 2.0 / g.root
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    out = []
    for y0 in lane_lines:
        a, b = max(lo, y0 - half), min(hi, y0 + half)
        for j in range(int(st["each_mat"])):
            back = g.L - c - j * float(st["spacing_in"]) * _IN
            for zz in (z["top_tran"], z["bottom_tran"]):
                out.append(make_bar("end_stagger", size,
                                    [(g.bb_x(a) + back, a, zz),
                                     (g.bb_x(b) + back, b, zz)]))
    return out


def joint_bars(sec, g: SlabGeom, o: Opts) -> list:
    """X-3's drill-and-bond alternative: #5 bars across the joint at
    mid-depth, 6" in the first stage's hole and 1'-3" in the second."""
    j = o.joint
    if not j or j["alternative"] != "drill_bond":
        return []
    d = sec.need("longitudinal_joint (B9-5 X-3)", sec.longitudinal_joint)["drill_bond"]
    yj = float(j["offset_ft"])
    s1 = 1.0 if j["stage1"] == "left" else -1.0
    c = o.sides_in * _IN
    zz = g.T / 2.0
    out = []
    for x in bar_stations(g.bb_x(yj) + c, g.bb_x(yj) + g.L - c,
                          float(d["spacing_in"]) * _IN):
        out.append(make_bar("joint_dowel", d["size"], [
            (x, yj + s1 * float(d["stage1_in"]) * _IN, zz),
            (x, yj - s1 * float(d["stage2_in"]) * _IN, zz)]))
    return out


# ---------------------------------------------------------------- hardware
@dataclass
class Piece:
    """One piece of hardware in the slab's frame: a straight round piece
    ("disk": two end points, a radius, an optional bore) or a closed mesh
    ("mesh": verts, tris), with its quantities."""

    group: str
    ifc_class: str
    predefined_type: str | None
    object_type: str | None
    solid: dict
    quantities: dict
    description: str


def _rod(group, ifc, pdt, ot, p0, p1, dia_in, desc, bore_in=0.0,
         steel=True) -> Piece:
    length = _len(_sub(p1, p0))
    r, r_in = dia_in * _IN / 2.0, bore_in * _IN / 2.0
    q = {"count": 1, "length_ft": length}
    if steel:
        q["weight_lb"] = (math.pi * ((r / _IN) ** 2 - (r_in / _IN) ** 2)
                          * length / _IN * STEEL_LB_PER_IN3)
    return Piece(group, ifc, pdt, ot,
                 {"kind": "disk", "p0": p0, "p1": p1, "radius": r,
                  "inner_radius": r_in or None}, q, desc)


def box_mesh(centre, e1, e2, e3, d1, d2, d3):
    """A closed box mesh: centre, unit axes e1..e3 and full sizes."""
    verts = []
    for s3 in (-0.5, 0.5):
        for s2, s1 in ((-0.5, -0.5), (-0.5, 0.5), (0.5, 0.5), (0.5, -0.5)):
            verts.append(tuple(centre[i] + s1 * d1 * e1[i] + s2 * d2 * e2[i]
                               + s3 * d3 * e3[i] for i in range(3)))
    tris = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7),
            (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
            (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    if _signed_volume(verts, tris) < 0:
        tris = [(a, c, b) for a, b, c in tris]
    return verts, tris


def prism_mesh(ring, origin, ex, ey, ez, length):
    """A closed mesh: the convex-or-not `ring` (2D, in the ex-ey plane at
    `origin`) swept `length` along ez."""
    from bimforge.author.primitives import ear_clip
    n = len(ring)
    ccw = sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1]
              for i in range(n)) > 0
    if not ccw:
        ring = ring[::-1]
    at = lambda p, w: tuple(origin[i] + p[0] * ex[i] + p[1] * ey[i] + w * ez[i]
                            for i in range(3))
    verts = [at(p, 0.0) for p in ring] + [at(p, length) for p in ring]
    caps = ear_clip(ring)
    tris = [(a, c, b) for a, b, c in caps] + [(a + n, b + n, c + n) for a, b, c in caps]
    for i in range(n):
        j = (i + 1) % n
        tris += [(i, j, j + n), (i, j + n, i + n)]
    if _signed_volume(verts, tris) < 0:
        tris = [(a, c, b) for a, b, c in tris]
    return verts, tris


def _signed_volume(verts, tris) -> float:
    v = 0.0
    for a, b, c in tris:
        p, q, r = verts[a], verts[b], verts[c]
        v += (p[0] * (q[1] * r[2] - q[2] * r[1]) - p[1] * (q[0] * r[2] - q[2] * r[0])
              + p[2] * (q[0] * r[1] - q[1] * r[0]))
    return v / 6.0


def _mesh_piece(group, ifc, pdt, ot, mesh, desc, extra=None) -> Piece:
    verts, tris = mesh
    vol = _signed_volume(verts, tris)
    q = {"count": 1, "volume_cf": vol, "weight_lb": vol / _IN ** 3 * STEEL_LB_PER_IN3}
    q.update(extra or {})
    return Piece(group, ifc, pdt, ot, {"kind": "mesh", "verts": verts,
                                       "tris": tris}, q, desc)


def diaphragm_tie(sec, g: SlabGeom, o: Opts, top_z: float) -> list:
    """B9-1's diaphragm tie at its spacing across the roadway: the 3/4"
    rod, its bolt into the diaphragm, the coupling nut, the PVC conduit
    round the rod, the plate and its nut. `top_z`: the slab's top."""
    t = sec.need("diaphragm_tie (B9-1)", sec.diaphragm_tie)
    c = o.sides_in * _IN
    out = []

    def at(y, u, below):
        return (g.bb_x(y) + u * _IN, y, top_z - below * _IN)

    rs, re_ = t["rod"]["start"], t["rod"]["end"]
    slope = (re_[1] - rs[1]) / (re_[0] - rs[0])

    def on_rod(y, u):
        return at(y, u, rs[1] + slope * (u - rs[0]))

    def along_rod(y, u, length_in):
        """A piece's ends on the rod: from u, `length_in` along the rod."""
        du = length_in / math.sqrt(1.0 + slope * slope)
        return on_rod(y, u), on_rod(y, u + du)

    for y in bar_stations(-g.W / 2.0 + c, g.W / 2.0 - c, float(t["spacing_in"]) * _IN):
        out.append(_rod("diaphragm tie rod", "IfcMechanicalFastener", None,
                        "TIE_ROD", on_rod(y, rs[0]), on_rod(y, re_[0]),
                        t["rod"]["dia_in"], '3/4" galv rod, B9-1'))
        b = t["bolt"]
        out.append(_rod("diaphragm tie bolt", "IfcMechanicalFastener", "BOLT",
                        None, at(y, b["start"][0], b["start"][1]),
                        at(y, b["start"][0] + b["length_in"], b["start"][1]),
                        b["dia_in"], '3/4" x 8" bolt, B9-1'))
        cp = t["coupler"]
        out.append(_rod("diaphragm tie coupling nut", "IfcMechanicalFastener",
                        "COUPLER", None, at(y, cp["start"][0], cp["start"][1]),
                        at(y, cp["start"][0] + cp["length_in"], cp["start"][1]),
                        cp["dia_in"], '3/4" galv coupling nut, B9-1'))
        cd = t["conduit"]
        u0 = cd["start"][0]
        out.append(_rod("diaphragm tie conduit", "IfcDiscreteAccessory", None,
                        "SLEEVE", *along_rod(y, u0, cd["length_in"]),
                        cd["dia_in"], '1" PVC conduit round the rod, B9-1',
                        bore_in=t["rod"]["dia_in"], steel=False))
        pl = t["plate"]
        pu = pl["at"][0] + pl["thickness_in"] / 2.0
        mesh = box_mesh(on_rod(y, pu), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                        (0.0, 0.0, 1.0), pl["thickness_in"] * _IN,
                        pl["width_in"] * _IN, pl["width_in"] * _IN)
        piece = _mesh_piece("diaphragm tie plate", "IfcPlate", None, "ANCHOR_PLATE",
                            mesh, 'PL 1/4 x 2 1/4 x 2 1/4 with 1" hole, B9-1')
        # the solid is the plate; its 1" hole comes off the weight only
        hole = math.pi * (pl["hole_in"] / 2.0) ** 2 * pl["thickness_in"]
        piece.quantities["weight_lb"] -= hole * STEEL_LB_PER_IN3
        out.append(piece)
        nt = t["nut"]
        out.append(_rod("diaphragm tie nut", "IfcMechanicalFastener", None, "NUT",
                        *along_rod(y, nt["at"][0], nt["length_in"]),
                        nt["dia_in"], '3/4" hex nut, B9-1', bore_in=t["rod"]["dia_in"]))
    return out


def detail_b(sec, side: float, form: str, end_ft: float, g: SlabGeom) -> list:
    """B9-5 Detail B on the low side's edge: the bent plate (or Note A's
    angle) from 6" past BB or EB to `end_ft` along the edge, its 3/4 x 1/4
    x 8" bars at 12 welded on at 60 deg."""
    d = sec.need("detail_b (B9-5)", sec.detail_b)
    a, bar = d["angle"], d["bar"]
    edge = side * g.W / 2.0
    leg, t = a["leg_in"] * _IN, a["thickness_in"] * _IN
    x0 = g.bb_x(edge) + a["start_in"] * _IN
    x1 = g.bb_x(edge) + end_ft
    if x1 <= x0:
        raise ValueError(f"detail_b end_ft {end_ft} is not past its start "
                         f"({a['start_in']} in. past BB or EB)")
    # the angle's section, w inward from the edge, z up: the vertical leg
    # stands on the edge above the slab, the flat leg lies in its top
    ring = [(0.0, g.T + leg), (0.0, g.T - t), (leg, g.T - t), (leg, g.T),
            (t, g.T), (t, g.T + leg)]
    ey = (0.0, -side, 0.0)
    mesh = prism_mesh(ring, (x0, edge, 0.0), ey, (0.0, 0.0, 1.0),
                      (1.0, 0.0, 0.0), x1 - x0)
    is_plate = form == "plate"
    out = [_mesh_piece("edge angle", "IfcPlate" if is_plate else "IfcMember",
                       None, "EDGE_PLATE" if is_plate else "EDGE_ANGLE", mesh,
                       'bent PL 1/4 x 6 (galv), B9-5 Detail B' if is_plate
                       else 'L3 x 3 x 1/4 (galv), B9-5 Detail B Note A',
                       {"length_ft": x1 - x0})]
    ang = math.radians(bar["angle_deg"])
    e1 = (0.0, -side * math.cos(ang), -math.sin(ang))
    L = bar["length_in"] * _IN
    for x in bar_stations(x0, x1, float(bar["spacing_in"]) * _IN):
        start = (x, edge - side * leg, g.T - t)
        centre = tuple(start[i] + e1[i] * L / 2.0 for i in range(3))
        e3 = (0.0, side * math.sin(ang), -math.cos(ang))
        mesh = box_mesh(centre, e1, (1.0, 0.0, 0.0), e3, L,
                        bar["width_in"] * _IN, bar["thickness_in"] * _IN)
        out.append(_mesh_piece("edge angle bar", "IfcMechanicalFastener",
                               "SHEARCONNECTOR", None, mesh,
                               'bar 3/4 x 1/4 x 8" @ 12, B9-5 Detail B',
                               {"length_ft": L}))
    return out


def joint_hardware(sec, g: SlabGeom, o: Opts) -> list:
    """X-3's threaded-rod alternative: at mid-depth, a 3/4" x 8" bolt in
    the first stage, the 3" coupling nut at its face, the 1'-0" rod into
    the second stage."""
    j = o.joint
    if not j or j["alternative"] != "threaded_rod":
        return []
    d = sec.need("longitudinal_joint (B9-5 X-3)", sec.longitudinal_joint)["threaded_rod"]
    yj = float(j["offset_ft"])
    s1 = 1.0 if j["stage1"] == "left" else -1.0
    c = o.sides_in * _IN
    zz = g.T / 2.0
    cl = d["coupler"]["length_in"] * _IN
    out = []
    for x in bar_stations(g.bb_x(yj) + c, g.bb_x(yj) + g.L - c,
                          float(d["spacing_in"]) * _IN):
        p = lambda w: (x, yj + s1 * w, zz)
        out.append(_rod("joint coupling nut", "IfcMechanicalFastener", "COUPLER",
                        None, p(0.0), p(cl), d["coupler"]["dia_in"],
                        '3/4" x 3" coupling nut, B9-5 X-3'))
        out.append(_rod("joint bolt", "IfcMechanicalFastener", "BOLT", None,
                        p(cl / 2.0), p(cl / 2.0 + d["bolt"]["length_in"] * _IN),
                        d["bolt"]["dia_in"], '3/4" x 8" bolt, B9-5 X-3'))
        out.append(_rod("joint threaded rod", "IfcMechanicalFastener", None,
                        "THREADED_ROD", p(cl / 2.0),
                        p(cl / 2.0 - d["rod"]["length_in"] * _IN),
                        d["rod"]["dia_in"], '3/4" x 1\'-0" threaded rod, B9-5 X-3'))
    return out
