"""Approach-slab reinforcement and hardware, each bar and piece placed (the
B9 sheets' bars, one by one), in the shaped concrete (approach_slab_concrete).

Everything is authored in the slab's own frame, feet: X along the lane
lines in the direction the slab runs off the seat, Y across it to the left,
Z up from the soffit. BB or EB is the line X = k*Y, k = tan(skew) signed
for the approach direction; a point's section coordinate along the lane
lines is u = X - k*Y. The family maps the frame onto the alignment (a rigid
motion, so every length here is the placed length).

Cover (the user's rule, with B9's "2"* Clr" on top): 2" under the top (2 1/2"
in a Freeze-Thaw Area), 3" off every other face, those against concrete
included; 2" off the paving notch extension's side against the existing
diaphragm, the one exception (the user's ruling: the extension is 6"
wide). A bar along a face keeps its cover plus its radius; a bar ending
at a face keeps its cover to its end.

Mats (B9 Section A-A): the long bars run parallel to the lane lines at
their spacing across the roadway; the transverse bars run normal to the
lane lines at their spacing along the centreline (or, `transverse: bb`, B9-1
Note 4's option, parallel to BB or EB). Bottom long bars lowest, the
transverse bars on them; top long bars highest, the transverse bars under
them. Each bar runs as far as the shaped section lets it hold its cover; a
piece under 1 ft is not placed.

Ties: each abutment detail's bars, from the pack's (u, z) corners, drawn.
Where a drawn leg along a face breaks the cover, the leg moves in, the
least, until it holds it (hold_cover), the rest of the bar keeping its
drawn shape; a continuous bar moves with the tie corner it sits in. A bar
`along: lane` repeats at its spacing across the roadway; `along: normal`
repeats along BB or EB, normal to it, and a bar the skew would push out of
the slab's side is left out. A bar whose leg is too short for two standard
bends (ACI 318's 6 db inside diameter) bends on half that leg. The
drill-and-bond dowels stay as drawn: they reach into the existing concrete.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from bimforge.author.approach_slab_concrete import (SlabConcrete, inside,
                                                    section_ok)
from bimforge.author.primitives import (BAR_PROPS, STEEL_LB_PER_IN3, Bar,
                                        bar_stations)

_IN = 1.0 / 12.0
_EPS = 1e-9
#: a bar the shaped section cuts shorter than this is not placed
MIN_PIECE_FT = 1.0
#: tie marks that stay as drawn: they reach into the existing concrete
DRAWN_MARKS = ("tie_dowel",)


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
    k = tan(skew), signed for the approach direction, and its shaped
    concrete."""

    L: float
    W: float
    T: float
    k: float
    conc: SlabConcrete | None = None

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
    ground_in: float
    diaphragm_in: float
    transverse: str = "normal"
    joint: dict | None = None
    edge_zones: dict = field(default_factory=dict)    # side -> zone (ft)


# ---------------------------------------------------------------- mats
def mat_levels(sec, o: Opts) -> dict:
    """Each mat's bar-axis height above the soffit, ft."""
    m = sec.mats
    T = sec.thickness_ft
    d = {k: db_ft(m[k]["size"]) for k in m}
    bl = o.ground_in * _IN + d["bottom_long"] / 2.0
    bt = o.ground_in * _IN + d["bottom_long"] + d["bottom_tran"] / 2.0
    tl = T - o.top_in * _IN - d["top_long"] / 2.0
    tt = T - o.top_in * _IN - d["top_long"] - d["top_tran"] / 2.0
    return {"bottom_long": bl, "bottom_tran": bt, "top_long": tl,
            "top_tran": tt}


def _joint_y(o: Opts):
    return None if not o.joint else float(o.joint["offset_ft"])


def long_spans(g: SlabGeom, o: Opts, joint_off_ft: float, rb: float = 0.0) -> list:
    """The Y spans the axes of long bars of radius rb are spaced over: the
    width inside the side cover, split at a longitudinal joint, each bar
    `joint_off_ft` clear of it (X-3's "3" Typ", the ground cover) each
    side."""
    c = o.ground_in * _IN + rb
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    yj = _joint_y(o)
    if yj is None:
        return [(lo, hi)]
    off = max(joint_off_ft, o.ground_in * _IN) + rb
    return [(lo, yj - off), (yj + off, hi)]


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
    c = o.ground_in * _IN
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    yj = _joint_y(o)
    if yj is None:
        return [(lo, hi)]
    s1 = 1.0 if o.joint["stage1"] == "left" else -1.0
    if o.joint["alternative"] == "lap":
        # stage 2 stops its cover short of the joint: stage 1 reaches the
        # Min LAP past that, so the two overlap by the lap itself
        reach = lap[layer] * _IN + c
        one = (yj - s1 * reach, hi) if s1 > 0 else (lo, yj - s1 * reach)
        two = (lo, yj - c) if s1 > 0 else (yj + c, hi)
        return [one, two]
    return [(lo, yj - c), (yj + c, hi)]


def _clip(spans, ranges) -> list:
    out = []
    for a, b in spans:
        for c, d in ranges:
            lo, hi = max(a, c), min(b, d)
            if hi > lo + _EPS:
                out.append((lo, hi))
    return out


def long_bar(mark, size, y, z, g: SlabGeom) -> list:
    """A bar along the lane lines at (y, z), as long as the section lets it
    hold its cover: one bar a span."""
    out = []
    for u0, u1 in g.conc.u_spans(y, z, db_ft(size) / 2.0):
        if u1 - u0 >= MIN_PIECE_FT:
            out.append(make_bar(mark, size, [(g.bb_x(y) + u0, y, z),
                                             (g.bb_x(y) + u1, y, z)]))
    return out


def mat_bars(sec, g: SlabGeom, o: Opts, lap: dict | None = None) -> list:
    m = sec.mats
    z = mat_levels(sec, o)
    bars = []
    joint_off = (sec.longitudinal_joint or {}).get("long_bar_offset_in", 3.0) * _IN
    for name in ("bottom_long", "top_long"):
        size, sp = m[name]["size"], m[name]["spacing_in"] * _IN
        for a, b in long_spans(g, o, joint_off, db_ft(size) / 2.0):
            for y in bar_stations(a, b, sp):
                if _in_zone(y, g, o):
                    continue
                bars.extend(long_bar(name, size, y, z[name], g))
    for name, layer in (("bottom_tran", "bottom"), ("top_tran", "top")):
        size, sp = m[name]["size"], m[name]["spacing_in"] * _IN
        bars.extend(_tran_bars(name, size, sp, z[name],
                               tran_span(g, o, layer, lap or {}), g, o))
    return bars


def _x_range(g: SlabGeom) -> tuple:
    """The X the slab covers, its seat corner to its far corner."""
    hi = max(g.conc.far_lane(b, y) + g.k * y for b in g.conc.strips
             for y in (b.ya, b.yb))
    return min(-g.k * g.W / 2.0, g.k * g.W / 2.0), hi


def _tran_bars(name, size, sp, zz, ranges, g: SlabGeom, o: Opts) -> list:
    rb = db_ft(size) / 2.0
    out = []
    if o.transverse == "bb":
        # parallel to BB or EB, spaced along the centreline (Note 4)
        c = o.ground_in * _IN
        for u in bar_stations(c, g.L - c, sp):
            for a, b in _clip(g.conc.y_spans(zz, rb, u_of_y=u), ranges):
                if b - a >= MIN_PIECE_FT:
                    out.append(make_bar(name, size, [(u + g.k * a, a, zz),
                                                     (u + g.k * b, b, zz)]))
        return out
    # normal to the lane lines, spaced along the centreline, each as long as
    # the section lets it be
    x0, x1 = _x_range(g)
    for x in bar_stations(x0, x1, sp):
        for a, b in _clip(g.conc.y_spans(zz, rb, x=x), ranges):
            if b - a >= MIN_PIECE_FT:
                out.append(make_bar(name, size, [(x, a, zz), (x, b, zz)]))
    return out


# ---------------------------------------------------------------- ties
def _detail_normal(bars) -> bool:
    return any(b.get("along") == "normal" for b in bars)


def _faces(ring, rb, conc, along):
    """The ring's edges, each with its outward normal and the distance a bar
    of radius rb running `along` ("u" or "z") must keep off it."""
    n = len(ring)
    for i in range(n):
        p, q = ring[i], ring[(i + 1) % n]
        du, dz = q[0] - p[0], q[1] - p[1]
        L = math.hypot(du, dz)
        if L < _EPS:
            continue
        nu, nz = dz / L, -du / L
        k = abs(nz) if along == "u" else abs(nu)
        yield p, q, nu, nz, conc.req(p[2], rb * k)


def _bound(ring, rb, conc, a0, a1, at, along):
    """The least and the most `at` may be for a leg spanning a0..a1: a leg
    along u (at its z) between the faces looking down and up across it, an
    upright leg (at its u) between those looking back and on."""
    lo, hi = -math.inf, math.inf
    i_run, i_at = (0, 1) if along == "u" else (1, 0)
    for p, q, nu, nz, need in _faces(ring, rb, conc, along):
        n_at = nz if along == "u" else nu
        if abs(n_at) < 0.1:
            continue
        r0, r1 = sorted((p[i_run], q[i_run]))
        s0, s1 = max(r0, a0), min(r1, a1)
        if s1 < s0 - _EPS:
            continue
        vals = []
        for s in (s0, s1):
            if abs(q[i_run] - p[i_run]) < _EPS:
                vals.append(max(p[i_at], q[i_at]) if n_at < 0 else min(p[i_at], q[i_at]))
            else:
                t = (s - p[i_run]) / (q[i_run] - p[i_run])
                vals.append(p[i_at] + t * (q[i_at] - p[i_at]))
        if n_at < 0 and max(vals) <= at + _EPS:
            lo = max(lo, max(vals) + need)       # a floor, or a back face
        elif n_at > 0 and min(vals) >= at - _EPS:
            hi = min(hi, min(vals) - need)       # a ceiling, or a front face
    return lo, hi


def _leg_ok(a, b, rb, ring, conc, free_a=False, free_b=False) -> bool:
    """Whether the leg a-b holds its cover in `ring` along its length; a
    free end holds only its cover off a face it runs into."""
    du, dz = b[0] - a[0], b[1] - a[1]
    L = math.hypot(du, dz)
    if L < _EPS:
        return True
    tu, tz = du / L, dz / L

    def req(c, nu, nz):
        # the bar reaches rb toward a face but for along its own axis
        return conc.req(c, rb * abs(nu * tz - nz * tu))
    full = conc._req(rb, None)
    n = max(2, int(L / (0.25 * _IN)))
    for i in range(n + 1):
        t = i / n
        p = (a[0] + t * du, a[1] + t * dz)
        end = (i == 0 and free_a) or (i == n and free_b)
        if not section_ok(ring, p[0], p[1], req if end or 0 < i < n else full):
            return False
    return True


def _end_ok(a, b, rb, ring, conc) -> bool:
    """Whether a bar's free end at a, its leg running to b, holds its cover
    (the bar reaching rb toward a face but along its own axis)."""
    du, dz = b[0] - a[0], b[1] - a[1]
    L = math.hypot(du, dz)
    if L < _EPS:
        return section_ok(ring, a[0], a[1], conc._req(rb, None))
    tu, tz = du / L, dz / L
    return section_ok(ring, a[0], a[1],
                      lambda c, nu, nz: conc.req(c, rb * abs(nu * tz - nz * tu)))


def hold_cover(pts, rb, ring, conc) -> list | None:
    """The tie's (u, z) corners, ft, held to the cover in `ring`: each leg
    along u or upright moved in the least to hold it (into the section, if
    the drawn leg lies outside the shaped concrete); a free end that still
    breaks it drawn back along its leg; a sloped leg that still breaks it
    freed by sliding one of its corners along its straight neighbour, the
    least. None when the bar cannot hold it."""
    pts = [list(p) for p in pts]
    n = len(pts)
    if n < 2:
        return None
    for _ in range(4):
        moved = False
        for i in range(n - 1):
            p, q = pts[i], pts[i + 1]
            for along, ia, ir in (("u", 1, 0), ("z", 0, 1)):
                if abs(p[ia] - q[ia]) > _EPS or abs(p[ir] - q[ir]) < _EPS:
                    continue
                a0, a1 = sorted((p[ir], q[ir]))
                at = p[ia]
                if not _leg_inside(ring, a0, a1, at, along):
                    # a leg the shaped concrete leaves (partly) outside: to
                    # the nearest height (or reach) that holds its cover
                    v = _into(ring, rb, conc, a0, a1, at, along)
                    if v is None:
                        return None
                else:
                    lo, hi = _bound(ring, rb, conc, a0, a1, at, along)
                    if lo > hi + _EPS:
                        return None
                    v = min(max(at, lo), hi)
                if abs(v - p[ia]) > _EPS:
                    p[ia] = q[ia] = v
                    moved = True
        if not moved:
            break
    step = 0.125 * _IN
    # a free end, drawn back along its leg
    for i, j in ((0, 1), (n - 1, n - 2)):
        a0, b = list(pts[i]), pts[j]
        L = math.dist(a0, b)
        t = 0.0
        while not _end_ok(pts[i], b, rb, ring, conc):
            t += step
            if t >= L - step:
                return None
            pts[i] = [a0[0] + (b[0] - a0[0]) * t / L, a0[1] + (b[1] - a0[1]) * t / L]

    def straight(a, b):
        return abs(a[0] - b[0]) < _EPS or abs(a[1] - b[1]) < _EPS

    def legs_ok(c):
        return all(_leg_ok(pts[x], pts[x + 1], rb, ring, conc, free_a=(x == 0),
                           free_b=(x + 1 == n - 1))
                   for x in (c - 1, c) if 0 <= x < n - 1)
    # a sloped leg, freed by one corner slid along its straight neighbour
    for i in range(n - 1):
        if straight(pts[i], pts[i + 1]) or (legs_ok(i) and legs_ok(i + 1)):
            continue
        best = None
        for c, nb in ((i, i - 1), (i + 1, i + 2)):
            if not 0 <= nb < n or not straight(pts[c], pts[nb]):
                continue
            c0, o = list(pts[c]), pts[nb]
            L = math.dist(c0, o)
            t = step
            while t < L - step and (best is None or t < best[0]):
                pts[c] = [c0[0] + (o[0] - c0[0]) * t / L, c0[1] + (o[1] - c0[1]) * t / L]
                if legs_ok(c):
                    best = (t, c, list(pts[c]))
                    break
                t += step
            pts[c] = c0
        if best is None:
            return None
        pts[best[1]] = best[2]
    if not all(_leg_ok(pts[x], pts[x + 1], rb, ring, conc, free_a=(x == 0),
                       free_b=(x + 1 == n - 1)) for x in range(n - 1)):
        return None
    return [tuple(p) for p in pts]


def _leg_points(a0, a1, at, along, step=0.25 * _IN):
    n = max(2, int((a1 - a0) / step))
    for i in range(n + 1):
        r = a0 + (a1 - a0) * i / n
        yield (r, at) if along == "u" else (at, r)


def _leg_inside(ring, a0, a1, at, along) -> bool:
    return all(inside(ring, u, z) for u, z in _leg_points(a0, a1, at, along))


def _into(ring, rb, conc, a0, a1, at, along):
    """For a leg along `along` spanning a0..a1 at `at` that the section
    leaves outside: the nearest `at` where the whole leg holds its cover
    (each face across it tried at its cover), or None."""
    i_run, i_at = (0, 1) if along == "u" else (1, 0)
    req = conc._req(rb, "u" if along == "u" else "z")
    cands = []
    for p, q, nu, nz, need in _faces(ring, rb, conc, along):
        n_at = nz if along == "u" else nu
        if abs(n_at) < 0.1 or abs(p[i_at] - q[i_at]) > _EPS:
            continue
        r0, r1 = sorted((p[i_run], q[i_run]))
        if min(r1, a1) - max(r0, a0) < -_EPS:
            continue
        cands.append(p[i_at] + (need if n_at < 0 else -need))
    for v in sorted(cands, key=lambda v: abs(v - at)):
        if all(section_ok(ring, u, z, req) for u, z in _leg_points(a0, a1, v, along)):
            return v
    return None


def _nearest_ok(p, rb, ring, conc, reach=3.0 * _IN, step=0.125 * _IN):
    """`p` (u_n, z), or the nearest point within `reach` where a bar of
    radius rb running across the section holds its cover; None if none."""
    req = conc._req(rb, None)
    if section_ok(ring, p[0], p[1], req):
        return p
    n = int(round(reach / step))
    best = None
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            d = math.hypot(i, j) * step
            if d > reach or (best and d >= best[0]):
                continue
            q = (p[0] + i * step, p[1] + j * step)
            if section_ok(ring, q[0], q[1], req):
                best = (d, q)
    return best and best[1]


def _section_text(ring) -> str:
    return " ".join(f"({u * 12:.2f}, {z * 12:.2f})" for u, z, _c in ring) + " in."


def place_detail(entries, ring, conc, f: float = 1.0) -> list:
    """The detail's entries with their corners held to the cover in `ring`
    (the section normal to BB or EB): [(entry, pts or None)], pts [(u, z)]
    ft. A bar's u is the detail's own (along the lane lines for a detail
    `along: lane`, u_n = u * f off BB or EB's line); a continuous bar's is
    u_n, as drawn. A continuous bar moves with the tie corner nearest it
    (within 2"), then, if it still breaks its cover, to the nearest point
    that holds it."""
    out, moves = [None] * len(entries), []
    for i, e in enumerate(entries):
        if "at" in e:
            continue
        pts = [(u * _IN * f, z * _IN) for u, z in e["pts"]]
        if e["mark"] in DRAWN_MARKS:
            out[i] = (e, [(u / f, z) for u, z in pts])
            continue
        held = hold_cover(pts, db_ft(e["size"]) / 2.0, ring, conc)
        if held is None:
            raise ValueError(
                f"approach slab: the {e['mark']} bar (#{e['size']}) cannot "
                f"hold its cover in the shaped section: {_section_text(ring)}")
        out[i] = (e, [(u / f, z) for u, z in held])
        moves += [(p, _sub(h, p)) for p, h in zip(pts, held)]
    for i, e in enumerate(entries):
        if "at" not in e:
            continue
        got = []
        for u, z in e["at"]:
            p = (u * _IN, z * _IN)
            if moves:
                near = min(moves, key=lambda m: math.dist(m[0], p))
                if math.dist(near[0], p) <= 2.0 * _IN:
                    p = (p[0] + near[1][0], p[1] + near[1][1])
            q = _nearest_ok(p, db_ft(e["size"]) / 2.0, ring, conc)
            if q is None:
                raise ValueError(
                    f"approach slab: the {e['mark']} bar (#{e['size']}) at "
                    f"({p[0] * 12:.2f}, {p[1] * 12:.2f}) in. cannot hold its "
                    f"cover in the shaped section: {_section_text(ring)}")
            got.append(q)
        out[i] = (e, got)
    return out


def tie_bars(entries, g: SlabGeom, o: Opts) -> list:
    """Each abutment-detail bar, placed in the shaped concrete. `entries` is
    the pack's list."""
    c = o.ground_in * _IN
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    normal = _detail_normal(entries)
    # the bars' axes clear of the sides by the cover and their radius
    rmax = max(db_ft(e["size"]) for e in entries) / 2.0
    # a lane detail's u runs along the lane lines; the section's, normal to
    # BB or EB
    f = 1.0 if normal else 1.0 / g.root
    cache = {}

    def detail_at(y):
        """The detail held in the section at y; None where the section is
        cut (an E-1 overhang carries no abutment ties)."""
        strip = g.conc.strip_at(y)
        if strip is None or g.conc.cut_near(y, c + rmax):
            return None
        ring = g.conc.ring_at(strip, y)
        key = tuple((round(u, 6), round(z, 6), cl) for u, z, cl in ring)
        if key not in cache:
            cache[key] = place_detail(entries, ring, g.conc, f)
        return cache[key]

    # each stage's own: a tie keeps the ground cover off X-3's joint too
    yj = _joint_y(o)
    ranges = ([(lo + rmax, hi - rmax)] if yj is None else
              [(lo + rmax, yj - c - rmax), (yj + c + rmax, hi - rmax)])
    out = []
    # the continuous bars parallel to BB or EB, held in the section at the
    # centreline, each as long as the strips let it hold its cover
    centre = detail_at(0.0) or place_detail(entries, g.conc.section_at(0.0), g.conc, f)
    for e, pts in centre:
        if "at" not in e:
            continue
        rb = db_ft(e["size"]) / 2.0
        for u, zz in pts:
            du = u * g.root
            for a, b in _clip(g.conc.y_spans(zz, rb, u_of_y=du), [(lo, hi)]):
                if b - a >= MIN_PIECE_FT:
                    out.append(make_bar(e["mark"], e["size"],
                                        [(g.bb_x(a) + du, a, zz),
                                         (g.bb_x(b) + du, b, zz)]))
    for i, e in enumerate(entries):
        if "at" in e:
            continue
        size = int(e["size"])
        sp = float(e["spacing_in"]) * _IN
        if e.get("along") == "normal":
            n = (1.0 / g.root, -g.k / g.root)
            for s in (s for a, b in ranges
                      for s in bar_stations(a * g.root, b * g.root, sp)):
                y0 = s / g.root
                d = detail_at(y0)
                if d is None:
                    continue
                p3 = [(g.bb_x(y0) + u * n[0], y0 + u * n[1], zz) for u, zz in d[i][1]]
                if all(lo - 1e-9 <= p[1] <= hi + 1e-9 for p in p3):
                    out.append(make_bar(e["mark"], size, p3))
        else:
            for y in (y for a, b in ranges for y in bar_stations(a, b, sp)):
                d = detail_at(y)
                if d is None:
                    continue
                out.append(make_bar(e["mark"], size,
                                    [(g.bb_x(y) + u, y, zz) for u, zz in d[i][1]]))
    return out


# ---------------------------------------------------------------- chairs
def chair_bars(sec, g: SlabGeom, o: Opts) -> list:
    """B9-5 Detail X-4: a #5 chair at its spacing each way, its feet on the
    bottom mat's transverse bars and its top under the top mat's; a chair
    the section cannot hold (the blockout, a lip, an overhang) is left out."""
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
    c = o.ground_in * _IN
    x_lo, x_hi = _x_range(g)
    out = []
    for y in bar_stations(-g.W / 2.0 + c, g.W / 2.0 - c, float(ch["tran_ft"])):
        for x in bar_stations(x_lo, x_hi, float(ch["long_ft"])):
            pts = [(x - half_base, y - foot, z0), (x - half_base, y, z0),
                   (x - half_top, y, z1), (x + half_top, y, z1),
                   (x + half_base, y, z0), (x + half_base, y + foot, z0)]
            if all(g.conc.ok(*p, d / 2.0) for p in pts):
                out.append(make_bar("chair", size, pts))
    return out


# ---------------------------------------------------------------- edges
def _floor(g: SlabGeom, ya, yb, rb, o: Opts) -> float:
    """The lowest a bar across ya..yb may sit: its cover over the highest
    soffit under it (an E-1 overhang's)."""
    lo = 0.0
    a, b = min(ya, yb), max(ya, yb)
    for s in g.conc.strips:
        if s.lo is not None and s.yb >= a - _EPS and s.ya <= b + _EPS:
            lo = max(lo, s.lo)
    return lo + o.ground_in * _IN + rb


def edge_bars(detail: dict, side: float, g: SlabGeom, o: Opts) -> list:
    """An edge detail's bars (B9-5 X-1, X-2) on the side `side` (+1 left,
    -1 right): its continuous bars along the edge, its transverse bars normal
    to the lane lines from the deck joint end to the far end. The drawn
    continuous bars move in together to hold the side cover, and each bar
    rises or drops to hold its own over the soffit and under the top."""
    c = o.ground_in * _IN
    edge = side * g.W / 2.0
    top = g.T - o.top_in * _IN
    out = []
    cont = detail.get("cont")
    if cont:
        rb = db_ft(cont["size"]) / 2.0
        shift = max(0.0, c + rb - min(u for u, _ in cont["at"]) * _IN)
        for u, zz in cont["at"]:
            y = edge - side * (u * _IN + shift)
            z = min(max(zz * _IN, _floor(g, y, y, rb, o)), top - rb)
            out.extend(long_bar("edge_cont", cont["size"], y, z, g))
    for t in detail.get("transverse") or ():
        rb = db_ft(t["size"]) / 2.0
        y1 = edge - side * max(float(t["offset_in"]) * _IN, c)
        y2 = y1 - side * float(t["length_in"]) * _IN
        z = min(max(float(t["z_in"]) * _IN, _floor(g, y1, y2, rb, o)), top - rb)
        ya, yb = sorted((y1, y2))
        x0, x1 = _x_range(g)
        for x in bar_stations(x0, x1, float(t["spacing_in"]) * _IN):
            # a bar is placed whole, where the section holds all of it
            if any(a <= ya + 1e-7 and b >= yb - 1e-7
                   for a, b in g.conc.y_spans(z, rb, x=x)):
                out.append(make_bar(t["mark"], t["size"], [(x, y1, z), (x, y2, z)]))
    return out


def stagger_bars(st: dict, lane_lines, sec, g: SlabGeom, o: Opts) -> list:
    """END STAGGER DETAIL: across each lane line, the #6 x 8'-0" bars top
    and bottom, parallel to BB or EB, at their spacing in from the far end
    at the step's re-entrant corner."""
    z = mat_levels(sec, o)
    c = o.ground_in * _IN
    size = int(st["size"])
    rb = db_ft(size) / 2.0
    half = float(st["length_in"]) * _IN / 2.0 / g.root
    lo, hi = -g.W / 2.0 + c, g.W / 2.0 - c
    out = []
    for y0 in lane_lines:
        back0 = g.conc.far_u(y0) - c - rb
        for j in range(int(st["each_mat"])):
            u = back0 - j * float(st["spacing_in"]) * _IN
            for zz in (z["top_tran"], z["bottom_tran"]):
                for a, b in _clip(g.conc.y_spans(zz, rb, u_of_y=u),
                                  [(max(lo, y0 - half), min(hi, y0 + half))]):
                    out.append(make_bar("end_stagger", size,
                                        [(g.bb_x(a) + u, a, zz),
                                         (g.bb_x(b) + u, b, zz)]))
    return out


def joint_bars(sec, g: SlabGeom, o: Opts) -> list:
    """X-3's drill-and-bond alternative: #5 bars across the joint at
    mid-depth, 6" in the first stage's hole and 1'-3" in the second, where
    the section holds both ends."""
    j = o.joint
    if not j or j["alternative"] != "drill_bond":
        return []
    d = sec.need("longitudinal_joint (B9-5 X-3)", sec.longitudinal_joint)["drill_bond"]
    yj = float(j["offset_ft"])
    s1 = 1.0 if j["stage1"] == "left" else -1.0
    zz = g.T / 2.0
    rb = db_ft(d["size"]) / 2.0
    out = []
    x0, x1 = _x_range(g)
    for x in bar_stations(x0, x1, float(d["spacing_in"]) * _IN):
        ends = [(x, yj + s1 * float(d["stage1_in"]) * _IN, zz),
                (x, yj - s1 * float(d["stage2_in"]) * _IN, zz)]
        if all(g.conc.ok(*p, rb) for p in ends):
            out.append(make_bar("joint_dowel", d["size"], ends))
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
    c = o.ground_in * _IN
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
    zz = g.T / 2.0
    cl = d["coupler"]["length_in"] * _IN
    bl = d["bolt"]["length_in"] * _IN
    rl = d["rod"]["length_in"] * _IN
    rr = d["rod"]["dia_in"] * _IN / 2.0
    out = []
    x0, x1 = _x_range(g)
    for x in bar_stations(x0, x1, float(d["spacing_in"]) * _IN):
        p = lambda w: (x, yj + s1 * w, zz)
        # where the section holds the bolt's end and the rod's
        if not all(g.conc.ok(*p(w), rr) for w in (cl / 2.0 + bl, cl / 2.0 - rl)):
            continue
        out.append(_rod("joint coupling nut", "IfcMechanicalFastener", "COUPLER",
                        None, p(0.0), p(cl), d["coupler"]["dia_in"],
                        '3/4" x 3" coupling nut, B9-5 X-3'))
        out.append(_rod("joint bolt", "IfcMechanicalFastener", "BOLT", None,
                        p(cl / 2.0), p(cl / 2.0 + bl),
                        d["bolt"]["dia_in"], '3/4" x 8" bolt, B9-5 X-3'))
        out.append(_rod("joint threaded rod", "IfcMechanicalFastener", None,
                        "THREADED_ROD", p(cl / 2.0), p(cl / 2.0 - rl),
                        d["rod"]["dia_in"], '3/4" x 1\'-0" threaded rod, B9-5 X-3'))
    return out
