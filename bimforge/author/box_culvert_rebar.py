"""Caltrans D80 (single) / D81 (double) box culvert reinforcement, every bar
placed: one `Bar` a bar, on a centreline inside the concrete at cover.

Frame, feet: x crosses the box from the left wall's outside face (x = 0) to
the right's (x = W); y runs along the barrel from 0 to its length L; z is up
from the invert's bottom (z = 0) to the roof's top (z = H, the section's
outside height). The section is BoxCulvertSection's; the marks, sizes and
spacings are its table row's (D80/D81 Note 1: a box smaller than the table's
takes the next greater size's reinforcement, its bar lengths made to fit).

Each mark is taken as drawn on the TYPICAL SECTIONs of D80 and D81 (2025
Standard Plans), with lengths the sheets do not dimension read off the drawn
geometry at cover (the user's ruling), and D82's details where D80/D81 say
"For design and details not shown, see Standard Plan D82":

- cover is 2" everywhere (D80 Note 9, D81 Note 10: "2" concrete cover are
  typical except as shown"), at the barrel's two ends as on its faces;
- "b" (each outside wall): one ] bar a station (the sheets' "] OR ]" drawn
  as one piece), down the outside face and along the roof's top and the
  invert's bottom to "DIMENSION "B"" off the outside face;
- "a" (each cell, roof and invert): along the slab's inside face, through
  the walls to the outside face's longitudinals (or, in a double box's
  interior wall, to its far face's). Spans 4' thru 8' end each in a 180
  hook (the sheets' a), standing in the slab where it fits under the far
  face's longitudinals and tilted along the barrel just enough where it
  does not (D82: "Hooks may be rotated or tilted, as necessary, for
  clearance"; the user's ruling); spans 10' thru 14' turn each end up (roof)
  or down (invert) to the far face's longitudinals (the sheets' a);
- "e" (each outside wall, inside face) and, in a double box, "h" (the
  interior wall, both faces): straight between the roof's and invert's a,
  as drawn;
- D81's "f": LONG f across the roof's top and the invert's bottom from one
  b to the other, SHORT f "Bm" each side of the interior wall's centre
  ("DIM "Bm"", measured from the box's centreline), long and short
  alternating at the tabulated spacing (D81 Note 5: "Spacing shown is
  between long and short "f" bars");
- "i" (each cell, the roof's inside face over its middle S/2): the "i" BARS
  table's NUMBER for earth covers up to and including 10'-0", #4 @ 12 Max
  over it (the table's NOTE); the slab's outer S/4 each side, "#4 @ 12
  Max";
- longitudinal #4 @ 12 Max on every face, inside the transverse bars, the
  length of the barrel at cover; at each outside corner, inside the b's
  bend, "3-#4, Typ" for spans 4' thru 8', "#4, Typ" for 10' thru 14' (the
  sheets' corner bars), the three at the bend's two ends and middle;
- bend diameters and the 180 hook's extension are ACI 318-19's standard
  hook (Table 25.3.1: 6db for #3 thru #8, 8db for #9 thru #11; 4db, 2 1/2"
  Min past the bend);
- no two bars overlap: where two marks' bars would cross at one station,
  the later moves along the barrel into contact beside the earlier, one bar
  along (the user's ruling, as Type E's b legs: wingwall_type_e); the
  longitudinals move along their face, as D80 Note 8 / D81 Note 9 ("Stagger
  rebars for wall thickness less than 8"") has them, clear of every
  transverse bar and of each other.

Not placed: the paving notch's "#4 Tot 3" and "#5 @ 12" (D80 Note 5: only
"when top is exposed and when pavement is concrete"; the section carries no
notch), D82's parapet, cutoff wall and utility-opening bars, and laps (D82's
quantities exclude "2% splices"). Nothing is measured off the sheets at
scale (they are marked NO SCALE).
"""
from __future__ import annotations

import bisect
import math
import re

import numpy as np

from bimforge.author.box_section import BoxCulvertSection, parse_bar_spec
from bimforge.author.primitives import (BAR_PROPS, Bar, arc_points_3d,
                                        bar_stations, fillet_polyline)

_IN = 1.0 / 12.0

#: D80 Note 9 / D81 Note 10
COVER_IN = 2.0
#: "#4 @ 12 Max": the longitudinals and the i bars over 10'-0" of cover
LONG_SIZE, LONG_MAX_SP_IN = 4, 12.0
#: TYPICAL SECTION SPANS 4' THRU 8' (180 hooks, 3 corner bars) and 10' THRU
#: 14' (legs, 1 corner bar)
SMALL_SPAN_MAX_FT = 8.0
CORNER_BARS = {True: 3, False: 1}
#: ACI 318-19 Table 25.3.1: 180 hook extension, 4db, 2 1/2" Min
HOOK_180_EXT_DB, HOOK_180_EXT_MIN_IN = 4.0, 2.5
#: a bar moves along the barrel, or a longitudinal along its face, in steps
#: this small to clear, at most SLIDE_MAX
SLIDE_STEP, SLIDE_MAX = 1.0 / 16.0 * _IN, 6.0 * _IN
#: in contact is not an overlap
TOL = 0.02 * _IN


def _r(size: int) -> float:
    return BAR_PROPS[size][0] * _IN / 2.0


def bend_r(size: int) -> float:
    """Centreline bend radius, ACI 318-19 Table 25.3.1's inside diameter
    (6db for #3 thru #8, 8db for #9 thru #11) plus half a bar."""
    return ((8.0 if size >= 9 else 6.0) / 2.0 + 0.5) * BAR_PROPS[size][0] * _IN


def parse_i(spec: str) -> tuple[int, int | None, float | None]:
    """The i column: "7-#4" (the table's NUMBER) -> (4, 7, None); "#4@12"
    (over 10'-0" of cover) -> (4, None, 12.0)."""
    m = re.fullmatch(r"(\d+)\s*-\s*#(\d+)", str(spec).strip())
    if m:
        return int(m.group(2)), int(m.group(1)), None
    size, sp = parse_bar_spec(spec)
    return size, None, sp


def _section_points(bar: Bar) -> np.ndarray:
    """The bar's filleted centreline, its bends in 16 chords, as (x, z)."""
    v, segs, _ = fillet_polyline(bar.pts, bar.bend_r)
    out = [v[segs[0][1]]]
    for s in segs:
        if s[0] == "line":
            out.append(v[s[2]])
        else:
            out.extend(arc_points_3d(v[s[1]], v[s[2]], v[s[3]], 16))
    a = np.array(out, dtype=float)
    return a[:, [0, 2]]


def _centreline(bar: Bar) -> tuple[np.ndarray, np.ndarray]:
    """The bar's filleted centreline as 3D segments (starts, ends), its
    bends in 16 chords."""
    v, segs, _ = fillet_polyline(bar.pts, bar.bend_r)
    out = []
    for s in segs:
        if s[0] == "line":
            out.append((v[s[1]], v[s[2]]))
        else:
            prev = v[s[1]]
            for p in arc_points_3d(v[s[1]], v[s[2]], v[s[3]], 16):
                out.append((prev, p))
                prev = p
    a = np.array(out, dtype=float)
    return a[:, 0], a[:, 1]


def seg_gap(p0, p1, q0, q1) -> float:
    """The least distance between any segment p0-p1 and any q0-q1
    (Ericson, Real-Time Collision Detection 5.1.9)."""
    d1 = (p1 - p0)[:, None]
    d2 = (q1 - q0)[None]
    r = p0[:, None] - q0[None]
    a = (d1 * d1).sum(-1)
    e = (d2 * d2).sum(-1)
    b = (d1 * d2).sum(-1)
    c = (d1 * r).sum(-1)
    f = (d2 * r).sum(-1)
    den = a * e - b * b
    s = np.where(den > 1e-15, np.clip((b * f - c * e) / np.maximum(den, 1e-15),
                                      0, 1), 0.0)
    t = (b * s + f) / e
    s = np.where(t < 0, np.clip(-c / a, 0, 1),
                 np.where(t > 1, np.clip((b - c) / a, 0, 1), s))
    t = np.clip(t, 0, 1)
    d = (p0[:, None] + d1 * s[..., None]) - (q0[None] + d2 * t[..., None])
    return float(np.sqrt((d * d).sum(-1)).min())


def _segs(poly: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return poly[:-1], poly[1:]


def _point_segs_dist(p: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Distance from 2D point p to each segment a[i]-b[i]."""
    d = b - a
    dd = (d * d).sum(1)
    t = np.where(dd > 1e-18, ((p - a) * d).sum(1) / np.maximum(dd, 1e-18), 0)
    q = a + d * np.clip(t, 0.0, 1.0)[:, None]
    return np.sqrt(((q - p) ** 2).sum(1))


def _point_poly_dist(p: np.ndarray, poly: np.ndarray) -> float:
    """Least distance from 2D point p to the 2D polyline `poly`."""
    return float(_point_segs_dist(p, *_segs(poly)).min())


def _poly_poly_dist(p: np.ndarray, q: np.ndarray) -> float:
    """Least distance between two 2D polylines: 0 where they cross, else the
    least vertex-to-segment distance either way (exact for segments)."""
    a0, a1 = (x[:, None] for x in _segs(p))
    b0, b1 = (x[None] for x in _segs(q))

    def cr(u, v):
        return u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]

    d1, d2 = cr(a1 - a0, b0 - a0), cr(a1 - a0, b1 - a0)
    d3, d4 = cr(b1 - b0, a0 - b0), cr(b1 - b0, a1 - b0)
    if ((d1 * d2 < 0) & (d3 * d4 < 0)).any():
        return 0.0
    return min(min(_point_poly_dist(x, q) for x in p),
               min(_point_poly_dist(x, p) for x in q))


class _Shape:
    """One transverse mark's bar, before it is placed at a station: its
    points as a function of the station y, and the stretch of the barrel
    it occupies, [y, y + dy] (a tilted hook's return reaches dy along)."""

    def __init__(self, mark: str, size: int, pts_at, dy: float = 0.0):
        self.mark, self.size = mark, size
        self.pts_at = pts_at                 # y -> [(x, y', z)]
        self.dy = dy
        self.r = _r(size)
        self.bend_r = bend_r(size)
        bar = Bar(mark, "", size, pts_at(0.0), self.bend_r, "profiled")
        self.section = _section_points(bar)
        self.line = _centreline(bar)         # at y = 0


class BoxCage:
    """The bars of one box culvert barrel (see the module docstring)."""

    def __init__(self, sec: BoxCulvertSection, length: float,
                 host: str = "box culvert") -> None:
        self.sec, self.L, self.host = sec, float(length), host
        row = sec.row
        need = ("a", "b", "e", "B_ft", "i") + (("f", "h", "Bm_ft")
                                               if sec.cells > 1 else ())
        missing = [k for k in need if row.get(k) is None]
        if missing:
            raise ValueError(f"{host}: the {sec.S_key} box's {sec.cover_key} "
                             f"ft cover row has no {', '.join(missing)}")
        self.c = COVER_IN * _IN
        self.W, self.H = sec.W_out, sec.H_out
        self.T1, self.T2, self.T3 = sec.top_slab, sec.wall_t, sec.bot_slab
        self.Ti = sec.interior_wall
        self.cells, self.S = sec.cells, sec.S
        span_key = float(sec.S_key.lower().split("x")[0])
        self.span_key = span_key
        self.small = span_key <= SMALL_SPAN_MAX_FT
        self.a, self.b, self.e = (parse_bar_spec(row[m]) for m in "abe")
        self.B = float(row["B_ft"])
        self.i_size, self.i_count, self.i_sp = parse_i(row["i"])
        if self.cells > 1:
            self.f, self.h = parse_bar_spec(row["f"]), parse_bar_spec(row["h"])
            self.Bm = float(row["Bm_ft"])
        self.r4 = _r(LONG_SIZE)
        self._need: dict = {}
        self._check()

    # ---------------------------------------------------------- layout
    def _check(self) -> None:
        if self.L <= 2 * self.c + 2 * _IN:
            raise ValueError(f"{self.host}: a {self.L:g} ft barrel is too "
                             f"short to reinforce at 2\" cover")
        if self.B <= self.c + 2 * _r(self.b[0]) + bend_r(self.b[0]):
            raise ValueError(f"{self.host}: \"B\" {self.B:g} ft is too short "
                             f"for the b bar's bend")

    def cell_x(self, k: int) -> tuple[float, float]:
        """Cell k's inside faces."""
        x0 = self.T2 + k * (self.S + self.Ti)
        return x0, x0 + self.S

    @property
    def top_r(self) -> float:
        """The top (and bottom) transverse layer's largest radius."""
        rs = [_r(self.b[0])] + ([_r(self.f[0])] if self.cells > 1 else [])
        return max(rs)

    @property
    def z_top_long(self) -> float:
        return self.H - self.c - 2 * self.top_r - self.r4

    @property
    def z_bot_long(self) -> float:
        return self.c + 2 * self.top_r + self.r4

    @property
    def za_roof(self) -> float:
        return self.H - self.T1 + self.c + _r(self.a[0])

    @property
    def za_inv(self) -> float:
        return self.T3 - self.c - _r(self.a[0])

    @property
    def ring(self) -> tuple[float, float, float, float, float, float]:
        """The outside ring of longitudinals, left wall: (its column's x,
        its corner arcs' centre x, top centre z, bottom centre z, radius,
        the arc's sweep). Each corner's arc is concentric with the b's
        bend, in contact inside it, from the column up (or down) to the
        slab's row: a quarter circle, or less where a bigger f holds the
        row lower."""
        rb, Rb, r4 = _r(self.b[0]), bend_r(self.b[0]), self.r4
        xb, zt, zb = self.c + rb, self.H - self.c - rb, self.c + rb
        rho = Rb - rb - r4
        sweep = math.asin(min(1.0, (self.z_top_long - (zt - Rb)) / rho))
        return xb + rb + r4, xb + Rb, zt - Rb, zb + Rb, rho, sweep

    def x_clear(self, z: float, r: float) -> float:
        """The least x (from the left wall's outside face) at height z of a
        bar of radius r, clear inside the outside ring's longitudinals: off
        the column, or off a corner's arc."""
        x_col, cx, czt, czb, rho, _sweep = self.ring
        d = self.r4 + r
        dz = z - czt if z > czt else (czb - z if z < czb else 0.0)
        if dz == 0.0:
            return x_col + d
        if dz > rho - d + 1e-9:
            raise ValueError(f"{self.host}: a bar at z = {z:.3f} ft is "
                             f"outside the corner's longitudinals")
        return cx - math.sqrt(max((rho - d) ** 2 - dz * dz, 0.0))

    def _x_out(self, side: int) -> callable:
        """x measured in from side 0's (left) or side 1's outside face."""
        return (lambda x: x) if side == 0 else (lambda x: self.W - x)

    # ----------------------------------------------------- transverse
    def _b_shapes(self) -> list[_Shape]:
        size = self.b[0]
        r = _r(size)
        xb, zt, zb = self.c + r, self.H - self.c - r, self.c + r
        out = []
        for side in (0, 1):
            X = self._x_out(side)
            out.append(_Shape("b", size, lambda y, X=X: [
                (X(self.B), y, zt), (X(xb), y, zt), (X(xb), y, zb),
                (X(self.B), y, zb)]))
        return out

    def _a_ends(self, k: int, out_end: float) -> tuple[float, float]:
        """Cell k's a ends (their outermost centreline x): `out_end` in from
        an outside wall's face, or an interior wall's far face's
        longitudinals in from its h."""
        ra = _r(self.a[0])
        if self.cells > 1:
            in_end = self.c + 2 * _r(self.h[0]) + 2 * self.r4 + ra
        x_l, x_r = self.cell_x(k)
        left = out_end if k == 0 else x_l - self.Ti + in_end
        right = (self.W - out_end if k == self.cells - 1
                 else x_r + self.Ti - in_end)
        return left, right

    def hook_tilt(self, slab: str) -> float:
        """The 180 hook's tilt off the section's plane, radians: 0 where it
        stands in the slab under the far face's longitudinals, else just
        enough that its return clears them (D82; the user's ruling)."""
        size = self.a[0]
        ra, R = _r(size), bend_r(size)
        room = (self.z_top_long - self.r4 - ra - self.za_roof if slab == "roof"
                else self.za_inv - (self.z_bot_long + self.r4 + ra))
        if room <= 0:
            raise ValueError(f"{self.host}: no room in the {slab} for the a "
                             f"bar's 180 hook")
        th = 0.0 if room >= 2 * R else math.acos(room / (2 * R))
        if self.a[1] * _IN * math.cos(th) < 2 * ra - TOL:
            raise ValueError(f"{self.host}: tilted to clear the {slab}'s far "
                             f"face, the a bar's 180 hook meets the next a")
        return th

    def _a_shapes(self) -> list[_Shape]:
        """Each cell's roof and invert a; a 180 hook tilts forward, along
        +y (D82: "rotated or tilted, as necessary, for clearance")."""
        size = self.a[0]
        ra, R = _r(size), bend_r(size)
        ext = max(HOOK_180_EXT_DB * BAR_PROPS[size][0], HOOK_180_EXT_MIN_IN) * _IN
        out = []
        for slab, za, sgn in (("roof", self.za_roof, 1.0),
                              ("invert", self.za_inv, -1.0)):
            # the end's profile, (x past the end, z): a leg, or the hook
            # (its semicircle foreshortened by the tilt) and its return
            if not self.small:
                leg = (self.z_top_long - self.r4 - ra if slab == "roof"
                       else self.z_bot_long + self.r4 + ra)
                prof = [(0.0, za + (leg - za) * j / 8) for j in range(9)]
            else:
                th = self.hook_tilt(slab)
                dy, dz = 2 * R * math.sin(th), sgn * 2 * R * math.cos(th)
                prof = [(R - R * math.sin(f), za + dz * (1 - math.cos(f)) / 2)
                        for f in np.linspace(0.0, math.pi, 17)]
                prof += [(R + ext, za + dz)]
            out_end = max(self.x_clear(z, ra) - dx for dx, z in prof)
            for k in range(self.cells):
                xL, xR = self._a_ends(k, out_end)
                if not self.small:
                    out.append(_Shape("a", size, lambda y, za=za, leg=leg,
                                      xL=xL, xR=xR: [(xL, y, leg), (xL, y, za),
                                                     (xR, y, za), (xR, y, leg)]))
                    continue
                out.append(_Shape("a", size, lambda y, za=za, xL=xL, xR=xR,
                                  dy=dy, dz=dz: [
                    (xL + R + ext, y + dy, za + dz), (xL, y + dy, za + dz),
                    (xL, y, za), (xR, y, za), (xR, y + dy, za + dz),
                    (xR - R - ext, y + dy, za + dz)], dy=dy))
        return out

    def _vertical(self, mark: str, size: int, x: float) -> _Shape:
        """A straight bar up a wall face between the a mats."""
        r, ra = _r(size), _r(self.a[0])
        z0, z1 = self.za_inv + ra + r, self.za_roof - ra - r
        return _Shape(mark, size, lambda y: [(x, y, z0), (x, y, z1)])

    def _e_shapes(self) -> list[_Shape]:
        size = self.e[0]
        x = self.T2 - self.c - _r(size)
        return [self._vertical("e", size, X(x))
                for X in (self._x_out(0), self._x_out(1))]

    def _h_shapes(self) -> list[_Shape]:
        size = self.h[0]
        r = _r(size)
        out = []
        for k in range(self.cells - 1):
            x0 = self.cell_x(k)[1]
            out += [self._vertical("h", size, x0 + self.c + r),
                    self._vertical("h", size, x0 + self.Ti - self.c - r)]
        return out

    def _f_shapes(self) -> dict[str, list[_Shape]]:
        size = self.f[0]
        r = _r(size)
        zt, zb = self.H - self.c - r, self.c + r
        x0 = self.c + 2 * _r(self.b[0]) + r
        out = {"f long": [], "f short": []}
        for z in (zt, zb):
            out["f long"].append(_Shape("f long", size, lambda y, z=z: [
                (x0, y, z), (self.W - x0, y, z)]))
            for k in range(self.cells - 1):
                xc = self.cell_x(k)[1] + self.Ti / 2
                out["f short"].append(_Shape("f short", size, lambda y, z=z,
                                             xc=xc: [(xc - self.Bm, y, z),
                                                     (xc + self.Bm, y, z)]))
        return out

    def _stations(self, size: int, sp_in: float, dy: float = 0.0) -> list[float]:
        """A mark's stations along the barrel at its spacing, its bars (a
        tilted hook's return `dy` along) at cover from both ends."""
        r = _r(size)
        return bar_stations(self.c + r, self.L - self.c - r - dy, sp_in * _IN)

    def transverse(self) -> list[Bar]:
        """Every transverse bar, placed in mark order (b, f, a, e, h) so a
        later mark's bar moves one bar along to clear an earlier's."""
        plan: list[tuple[_Shape, list[float]]] = []
        for sh in self._b_shapes():
            plan.append((sh, self._stations(*self.b)))
        if self.cells > 1:
            fs = self._f_shapes()
            st = self._stations(*self.f)
            plan += [(sh, st[0::2]) for sh in fs["f long"]]
            plan += [(sh, st[1::2]) for sh in fs["f short"]]
        plan += [(sh, self._stations(*self.a, sh.dy)) for sh in self._a_shapes()]
        plan += [(sh, self._stations(*self.e)) for sh in self._e_shapes()]
        if self.cells > 1:
            plan += [(sh, self._stations(*self.h)) for sh in self._h_shapes()]
        placed: list[tuple[_Shape, list[float]]] = []
        bars: list[Bar] = []
        for sh, ys in plan:
            got: list[float] = []
            placed.append((sh, got))
            for y in ys:
                v = self._clear_y(sh, y, placed)
                bisect.insort(got, v)
                bars.append(Bar(sh.mark, self.host, sh.size, sh.pts_at(v),
                                sh.bend_r, "profiled"))
        return bars

    def _need_dy(self, p: _Shape, q: _Shape) -> float:
        """How far apart along y two bars of these shapes must stand, both
        square to the barrel: 0 if their sections never come within a bar
        of each other."""
        key = (id(p), id(q))
        if key not in self._need:
            need = p.r + q.r
            d = _poly_poly_dist(p.section, q.section)
            self._need[key] = (0.0 if d >= need - TOL
                               else math.sqrt(need * need - d * d))
        return self._need[key]

    def _clear_y(self, shape: _Shape, y: float, placed: list) -> float:
        """y, moved along the barrel (+y, else -y) to the nearest station
        where a bar of `shape` clears every bar already placed."""
        lo = self.c + shape.r
        hi = self.L - self.c - shape.r - shape.dy
        near = [(o, oys, self._need_dy(shape, o)) for o, oys in placed
                if oys and self._need_dy(shape, o) > 0]

        def clash(v: float):
            """The bar (mark, y) in the way of one at v, or None: two bars
            square to the barrel are a station's distance apart; a tilted
            one is measured in 3D."""
            for o, oys, need_y in near:
                need = shape.r + o.r
                lo_y = v - o.dy - need
                hi_y = v + shape.dy + need
                for oy in oys[bisect.bisect_left(oys, lo_y):]:
                    if oy > hi_y:
                        break
                    if shape.dy == 0 and o.dy == 0:
                        hit = abs(oy - v) < need_y - TOL
                    else:
                        q0, q1 = (q + (0.0, oy - v, 0.0) for q in o.line)
                        hit = seg_gap(*shape.line, q0, q1) < need - TOL
                    if hit:
                        return (o.mark, round(oy, 4))
            return None

        for sense in (1.0, -1.0):
            for k in range(int(SLIDE_MAX / SLIDE_STEP) + 1):
                v = y + sense * k * SLIDE_STEP
                if not lo - 1e-9 <= v <= hi + 1e-9:
                    break
                if clash(v) is None:
                    return v
        raise ValueError(f"{self.host}: no room for the {shape.mark} bar "
                         f"near y = {y:.3f} ft ({clash(y)} in the way)")

    # --------------------------------------------------- longitudinal
    def _rows(self) -> list[tuple[str, np.ndarray, list[float]]]:
        """Every longitudinal row: (name, its path in (x, z), the nominal
        positions along it as path lengths)."""
        r4 = self.r4
        rows = []
        # outside ring: the corners inside the b's bends, the faces between
        x_col, cx, czt, czb, rho, sweep = self.ring
        n_corner = CORNER_BARS[self.small]
        for side in (0, 1):
            X = self._x_out(side)
            for cz, sgn in ((czt, 1.0), (czb, -1.0)):
                # the arc, from the column, after a lead down the column
                # for three bars an arc too short (under a bigger f) has
                # no room for
                lead = 4 * r4
                ts = np.linspace(0.0, sweep, 17)
                arc = np.array([(X(x_col), cz - sgn * lead)]
                               + [(X(cx - rho * math.cos(t)),
                                   cz + sgn * rho * math.sin(t)) for t in ts])
                L_arc = rho * sweep
                gap = max(L_arc / 2, 2.1 * r4)
                pos = ([lead + L_arc / 2] if n_corner == 1
                       else [lead + L_arc - 2 * gap, lead + L_arc - gap,
                             lead + L_arc])
                rows.append(("corner", arc, pos))
            col = np.array([(X(x_col), czb), (X(x_col), czt)])
            rows.append(("outside wall", col, _interior(czt - czb)))
        x0 = cx - rho * math.cos(sweep)
        x1 = self.W - x0
        for z in (self.z_top_long, self.z_bot_long):
            rows.append(("outside slab", np.array([(x0, z), (x1, z)]),
                         _interior(x1 - x0)))
        # inside faces: each wall's column between the a mats, each cell's
        # roof and invert
        ra = _r(self.a[0])
        z0, z1 = self.za_inv + ra + r4, self.za_roof - ra - r4
        xs = []
        for X in (self._x_out(0), self._x_out(1)):
            xs.append(X(self.T2 - self.c - 2 * _r(self.e[0]) - r4))
        for k in range(self.cells - 1):
            x0w = self.cell_x(k)[1]
            rh = _r(self.h[0])
            xs += [x0w + self.c + 2 * rh + r4,
                   x0w + self.Ti - self.c - 2 * rh - r4]
        for x in xs:
            rows.append(("inside wall", np.array([(x, z0), (x, z1)]),
                         _inclusive(z1 - z0)))
        for k in range(self.cells):
            xl, xr = self.cell_x(k)
            zr = self.za_roof + ra + r4
            rows.append(("roof", np.array([(xl, zr), (xr, zr)]),
                         self._roof_positions()))
            zi = self.za_inv - ra - r4
            rows.append(("invert", np.array([(xl, zi), (xr, zi)]),
                         _inclusive(xr - xl)))
        return rows

    def _roof_positions(self) -> list[float]:
        """Along a cell's roof, from its left face: "#4 @ 12 Max" over each
        outer S/4; the i bars over the middle S/2, the table's NUMBER spread
        evenly, or @ 12 Max over 10'-0" of cover."""
        S, q = self.S, self.S / 4
        if self.i_count is None:
            return _inclusive(S, self.i_sp)
        side = _inclusive(q)
        n = self.i_count
        mid = [q + (j + 0.5) * (S / 2) / n for j in range(n)]
        return side[:-1] + mid + [S - p for p in reversed(side[:-1])]

    def longitudinal(self, transverse: list[Bar]) -> list[Bar]:
        """The longitudinal bars, each slid along its row, where it must,
        clear of every transverse bar's section and of each other."""
        sections = {}
        for b in transverse:
            key = (b.mark, b.size, tuple(round(p[0], 6) for p in b.pts),
                   tuple(round(p[2], 6) for p in b.pts))
            if key not in sections:
                sections[key] = (_section_points(b), _r(b.size))
        oa = np.concatenate([sec[:-1] for sec, _ in sections.values()])
        ob = np.concatenate([sec[1:] for sec, _ in sections.values()])
        orad = np.concatenate([np.full(len(sec) - 1, rt)
                               for sec, rt in sections.values()])
        r4 = self.r4
        placed: list[np.ndarray] = []
        out = []
        y0, y1 = self.c + r4, self.L - self.c - r4
        for name, path, pos in self._rows():
            seg = np.diff(path, axis=0)
            cum = np.concatenate([[0.0], np.cumsum(np.sqrt((seg ** 2).sum(1)))])

            def at(u):
                u = min(max(u, 0.0), cum[-1])
                j = min(int(np.searchsorted(cum, u, side="right")) - 1,
                        len(seg) - 1)
                t = 0.0 if cum[j + 1] == cum[j] else (u - cum[j]) / (cum[j + 1] - cum[j])
                return path[j] + seg[j] * t

            def clear(p):
                if (_point_segs_dist(p, oa, ob) < r4 + orad - TOL).any():
                    return False
                return not placed or bool(
                    (np.hypot(*(np.array(placed) - p).T) >= 2 * r4 - TOL).all())

            for u in pos:
                p = self._slide(at, clear, u, cum[-1])
                placed.append(p)
                out.append(Bar(name + " longitudinal", self.host, LONG_SIZE,
                               [(p[0], y0, p[1]), (p[0], y1, p[1])],
                               bend_r(LONG_SIZE), "straight"))
        return out

    def _slide(self, at, clear, u: float, u_max: float) -> np.ndarray:
        for k in range(int(SLIDE_MAX / SLIDE_STEP) + 1):
            for v in ((u,) if k == 0 else (u + k * SLIDE_STEP, u - k * SLIDE_STEP)):
                if 0.0 <= v <= u_max:
                    p = at(v)
                    if clear(p):
                        return p
        raise ValueError(f"{self.host}: no room for a longitudinal near "
                         f"(x, z) = {tuple(round(float(v), 3) for v in at(u))} ft")

    def bars(self) -> list[Bar]:
        t = self.transverse()
        return t + self.longitudinal(t)


def _inclusive(length: float, sp_in: float = LONG_MAX_SP_IN) -> list[float]:
    """Positions from 0 to `length`, both ends, sp_in Max apart."""
    n = max(1, math.ceil(length / (sp_in * _IN) - 1e-9))
    return [length * j / n for j in range(n + 1)]


def _interior(length: float, sp_in: float = LONG_MAX_SP_IN) -> list[float]:
    """As _inclusive, without its two ends (a corner's bars stand there)."""
    return _inclusive(length, sp_in)[1:-1]


def box_bars(sec: BoxCulvertSection, length: float,
             host: str = "box culvert") -> list[Bar]:
    return BoxCage(sec, length, host).bars()
