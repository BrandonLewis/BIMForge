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
- "a" (each cell, roof and invert): along the slab's inside face, each
  end turned at the column line, just inside and touching the b's leg, into
  the slab's outer mat at cover (the owner's rulings). Spans 4' thru 8' end
  each in a 180 hook (the sheets' a), its return against the b's leg, every
  other a straight (D80/D81 Note 4), and a straight a's end inside a large
  b's bend in from it, clear; a hook too tall for the slab at ACI's least
  bend leans along the barrel just enough to fit (D82: "Hooks may be
  rotated or tilted, as necessary, for clearance"), and one in the way of a
  bar leans the other way, or moves to the next a, swapping which of the
  Note 4 pair is hooked, or, only then, steps back. Spans 10' thru 14' turn each end up (roof) or down
  (invert) in a leg, leaning where it must, or, where the clearance does
  not allow it in the mat, turned under the slab's longitudinals;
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
  length of the barrel at cover; at each outside corner "3-#4, Typ" for
  spans 4' thru 8', inside the 180 hook's bend and touching it, at its two
  ends and middle, and "#4, Typ" for 10' thru 14', inside the a's legs in
  the b's bend (the sheets' corner bars; the owner's rulings); each
  outside wall and slab spaced from its corners' bars as placed, so no two
  neighbours on the face are over 12" apart, and the roof's outer S/4 run
  to S/4, a #4 there beside the i's (the user's rulings);
- bend diameters and the 180 hook's extension are ACI 318-19's standard
  hook (Table 25.3.1: 6db for #3 thru #8, 8db for #9 thru #11; 4db, 2 1/2"
  Min past the bend);
- spacing is a maximum (the owner's ruling): a bar in the way of another
  moves back toward its mark's last bar, never forward (a line's first bar
  may, with no room behind it), and a bar is added where that leaves room;
  parallel bars in one layer keep min_clear between them, except the
  CONTACT_PAIRS, which lie in contact, tied, as do bars that cross; the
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
from collections import Counter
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
#: the maximum size of the aggregate, 1-1/2" (Caltrans Standard
#: Specifications 52-1.03D)
AGG_MAX_IN = 1.5
#: two bar segments this near in direction are parallel
PARALLEL_COS = math.cos(math.radians(10.0))


def min_clear(size1: int, size2: int) -> float:
    """The least clear distance, ft, between two parallel bars in one
    layer: 1.5 times the larger bar's diameter, 1.5 times the maximum size
    of the aggregate, and 1-1/2" (AASHTO LRFD BDS 5.10.3.1.1; Caltrans
    Standard Specifications 52-1.03D; the owner's ruling). Bars that cross
    are tied in contact, and so are the CONTACT_PAIRS."""
    db = max(BAR_PROPS[size1][0], BAR_PROPS[size2][0])
    return max(1.5 * db, 1.5 * AGG_MAX_IN, 1.5) * _IN


#: the parallel pairs that lie in contact, tied, instead of min_clear apart
#: (the owner's rulings); every other parallel pair keeps min_clear
CONTACT_PAIRS = {
    ("a tail", "b"): "an a tail beside the b's vertical leg (D82)",
    ("a hook", "b top leg"): "a 180 hook's return against the b's top (or "
                             "bottom) leg (D82; the owner's ruling)",
    ("a hook", "f short"): "a 180 hook's return in a double box's interior "
                           "wall, in the short f's layer, against the short "
                           "f (the owner's ruling)",
    ("a hook", "f long"): "a 180 hook's return, leaning, under the long f, "
                          "stacked as the b's leg is (the owner's ruling)",
    ("b", "f long"): "D81's b leg directly under the long f: a contact lap "
                     "(Standard Specifications 52-6.03B)",
    ("b", "f short"): "D81's short f in the b's layer, against the b",
    ("b", "b"): "the two walls' b legs, where 2B > W: a contact lap "
                "(52-6.03B)",
    ("a", "a"): "the two cells' a ends in a double box's interior wall: a "
                "contact lap (52-6.03B)",
    ("corner", "a tail"): "the corner \"3-#4 Typ\" against the 180 hooks, "
                          "inside their bend; \"#4 Typ\" against the a tails "
                          "(longitudinals: see BoxCage.ring, hook_corner)",
}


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
    """The least distance between any segment p0-p1 and any q0-q1."""
    return float(seg_dists(p0[:, None], p1[:, None], q0[None], q1[None]).min())


def seg_dists(p0, p1, q0, q1) -> np.ndarray:
    """The distance between segments p0-p1 and q0-q1, broadcast over their
    leading axes (Ericson, Real-Time Collision Detection 5.1.9)."""
    d1 = p1 - p0
    d2 = q1 - q0
    r = p0 - q0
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
    d = (p0 + d1 * s[..., None]) - (q0 + d2 * t[..., None])
    return np.sqrt((d * d).sum(-1))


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
    return min(_pts_poly_dist(p, q), _pts_poly_dist(q, p))


def _pts_poly_dist(pts: np.ndarray, poly: np.ndarray) -> float:
    """Least distance from any of the 2D points `pts` to the polyline."""
    a, b = (x[None] for x in _segs(poly))
    p = pts[:, None]
    d = b - a
    dd = (d * d).sum(-1)
    t = np.clip(((p - a) * d).sum(-1) / np.maximum(dd, 1e-18), 0.0, 1.0)
    q = a + d * t[..., None]
    return float(np.sqrt(((q - p) ** 2).sum(-1)).min())


class _Shape:
    """One transverse mark's bar, or a piece of one, before it is placed at
    a station: its points as a function of the station y, the stretch of
    the barrel it occupies, [y - back, y + dy] (a tail leaning along the
    barrel reaches that far either way), and its bend radius (ACI's
    least, unless given)."""

    def __init__(self, mark: str, size: int, pts_at, dy: float = 0.0,
                 back: float = 0.0, bend: float | None = None):
        self.mark, self.size = mark, size
        self.where = "mat"                   # an a tail's: "mat" or "low"
        self.cell = None                     # an a's: its cell
        self.part = None                     # an a's: "tail" or None
        self.pts_at = pts_at                 # y -> [(x, y', z)]
        self.dy, self.back = dy, back
        self.r = _r(size)
        self.bend_r = bend_r(size) if bend is None else bend
        bar = Bar(mark, "", size, pts_at(0.0), self.bend_r, "profiled")
        self.section = _section_points(bar)
        self.line = _centreline(bar)         # at y = 0
        self.flat = tuple(np.where([True, False, True], q, 0.0)
                          for q in self.line)    # its section, y dropped
        d = self.line[1] - self.line[0]
        self.dirs = d / np.maximum(np.linalg.norm(d, axis=1), 1e-12)[:, None]


def _shape_or_none(*args, **kw) -> "_Shape | None":
    """A tail's shape, or None where its legs are too short for its bend
    (a slab too thin for it)."""
    try:
        return _Shape(*args, **kw)
    except ValueError:
        return None


class _ALine:
    """One cell's roof or invert a line. Each a runs along the slab's
    inside face, and each of its ends turns into the slab's outer mat, the
    b's and f's, at cover (the owner's ruling): spans 4' thru 8' in a 180
    hook, its return in that mat against the b's leg, every other a
    straight, without its hooks (D80 and D81 Note 4); spans 10' thru 14' in
    a leg. A hook stands in the section's plane, or, too tall for the slab
    at ACI's least bend, leans just enough that its return lies in the mat
    (D82: "Hooks may be rotated or tilted, as necessary, for clearance"),
    and no further: one in the way of a bar leans the other way, or moves
    to the next a, that a straight, the alternation carried on from it
    (BoxCage.transverse), or, only then, steps back along the barrel (the
    owner's rulings), its corner bars inside its bend (hook_corner). A
    leg stands where it may and leans, either way, where it must, to clear
    the bars already in the mat, up to one a spacing, or turns under the
    far face's longitudinals."""

    def __init__(self, cage: "BoxCage", slab: str, k: int) -> None:
        self.slab, self.k = slab, k
        size = self.size = cage.a[0]
        ra = _r(size)
        self.Rmin = bend_r(size)
        self.ext = max(HOOK_180_EXT_DB * BAR_PROPS[size][0],
                       HOOK_180_EXT_MIN_IN) * _IN
        self.za = cage.za_roof if slab == "roof" else cage.za_inv
        self.zo = (cage.H - cage.c - cage.drop - ra if slab == "roof"
                   else cage.c + cage.drop + ra)
        self.D = abs(self.zo - self.za)
        # where a tail cannot lie in the mat at the clearance it turns under
        # the far face's longitudinals instead (the owner's ruling, D82)
        self.zf = (cage.z_top_long - cage.r4 - ra if slab == "roof"
                   else cage.z_bot_long + cage.r4 + ra)
        self.room = abs(self.zf - self.za)
        # turned under them, a tail stands inside the outside ring, as before
        # (the a's end the farthest out its profile clears the ring at)
        R, sg = self.Rmin, (1.0 if self.zf > self.za else -1.0)
        if cage.small:
            h = min(2 * R, self.room)
            prof = [(R - R * math.sin(f), self.za + sg * h * (1 - math.cos(f)) / 2)
                    for f in np.linspace(0.0, math.pi, 17)]
            prof += [(R + self.ext, self.za + sg * h)]
        else:
            prof = [(0.0, self.za + (self.zf - self.za) * j / 8)
                    for j in range(9)]
        self.xL, self.xR = cage._a_ends(k, cage.a_out_end)
        if cage.LOW_AT_COLUMN:
            # at the column line, as the tails in the mat (the owner's
            # ruling), the ring's corner and first slab bars between
            self.xLo, self.xRo = self.xL, self.xR
        else:
            out_low = max(cage.x_clear(z, ra) - dx for dx, z in prof)
            self.xLo, self.xRo = cage._a_ends(k, out_low)
        self.small = cage.small
        self.lo, self.hi = cage.c + ra, cage.L - cage.c - ra
        R0 = max(self.Rmin, self.D / 2) if self.small else self.Rmin
        d0 = math.sqrt(max(4 * R0 * R0 - self.D * self.D, 0.0)) if self.small else 0.0
        sp = cage.a[1] * _IN
        self.R0, self.d0 = R0, d0
        self.leans = ([d0] if self.small else
                      [j * SLIDE_STEP
                       for j in range(int(sp / SLIDE_STEP + 1e-9) + 1)])
        xL, xR, za = self.xL, self.xR, self.za
        # a straight a ends at the column line, or, where that is inside the
        # b's bend, where it clears it (the sheets do not dimension it)
        self.sL, self.sR = cage._straight_a_ends(self)
        sL, sR = self.sL, self.sR
        self.straight = _Shape("a", size, lambda y: [(sL, y, za), (sR, y, za)])
        # the body both kinds of tail share: from past the inner tail's bend
        t = R0 if self.small else self.Rmin
        bl, br = max(xL, self.xLo) + t, min(xR, self.xRo) - t
        self.bl, self.br = bl, br
        self.body = _Shape("a", size, lambda y: [(bl, y, za), (br, y, za)])
        self.straight.cell = self.body.cell = k
        self._tails: dict = {}

    def kinds(self) -> list[str]:
        """The kinds its bars take in turn."""
        return ["hooked", "straight"] if self.small else ["leg"]

    def bend(self, d: float) -> float:
        """The bend radius of a tail leaning d along the barrel."""
        return math.hypot(d, self.D) / 2 if self.small else self.Rmin

    def tail(self, end: int, j: int, s: float) -> _Shape:
        """End 0's (left) or 1's tail, leaning leans[j] along the barrel,
        forward (s = 1) or back (-1): its bend and the run into the mat."""
        key = (end, j, s)
        if key not in self._tails:
            d, R = self.leans[j], self.bend(self.leans[j])
            X, e = (self.xL, 1.0) if end == 0 else (self.xR, -1.0)
            B = self.bl if end == 0 else self.br   # the body's end
            za, zo, ext = self.za, self.zo, self.ext
            if self.small:
                pts = (lambda y: [(X + e * (R + ext), y + s * d, zo),
                                  (X, y + s * d, zo), (X, y, za),
                                  (X + e * max(2 * R, abs(B - X)), y, za)])
            else:
                pts = (lambda y: [(X, y + s * d, zo), (X, y, za),
                                  (X + e * max(2 * R, abs(B - X)), y, za)])
            self._tails[key] = _shape_or_none("a", self.size, pts,
                                              dy=d if s > 0 else 0.0,
                                              back=d if s < 0 else 0.0,
                                              bend=R)
            if self._tails[key] is not None:
                self._tails[key].cell, self._tails[key].part = self.k, "tail"
        return self._tails[key]

    def low(self, end: int, j: int, s: float) -> _Shape:
        """End 0's or 1's leg turned under the far face's longitudinals,
        leaning leans[j] along the barrel, forward or back (a hook does not
        turn under them: it holds the corner bars)."""
        key = ("low", end, j, s)
        if key not in self._tails:
            X, e = (self.xLo, 1.0) if end == 0 else (self.xRo, -1.0)
            B = self.bl if end == 0 else self.br   # the body's end
            za, R = self.za, self.Rmin
            d, zr = self.leans[j], self.zf
            pts = (lambda y: [(X, y + s * d, zr), (X, y, za),
                              (X + e * max(2 * R, abs(B - X)), y, za)])
            self._tails[key] = _shape_or_none("a", self.size, pts,
                                              dy=d if s > 0 else 0.0,
                                              back=d if s < 0 else 0.0,
                                              bend=R)
            if self._tails[key] is not None:
                self._tails[key].where = "low"
                self._tails[key].cell, self._tails[key].part = self.k, "tail"
        return self._tails[key]

    def bar(self, host: str, kind: str, v: float, tails) -> Bar:
        """The bar of `kind` at station v, its two tails' shapes."""
        if kind == "straight":
            return Bar("a", host, self.size,
                       [(self.sL, v, self.za), (self.sR, v, self.za)],
                       self.Rmin, "profiled")
        left, right = (t.pts_at(v) for t in tails)
        # each tail's points run from its tip to past its bend on the body
        pts = left[:-1] + [p for p in reversed(right[:-1])]
        return Bar("a", host, self.size, pts, tails[0].bend_r, "profiled")


class BoxCage:
    """The bars of one box culvert barrel (see the module docstring)."""

    #: an a tail turned under the far face's longitudinals stands at the
    #: column line, as one in the mat (the owner's ruling), not inside the
    #: outside ring
    LOW_AT_COLUMN = True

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
        # D81's long f is the outer layer, at cover; the b's legs and the
        # short f lie in the layer under it, in contact (the owner's
        # ruling: CONTACT_PAIRS)
        self.drop = BAR_PROPS[self.f[0]][0] * _IN if self.cells > 1 else 0.0
        # the two b's legs overlap across the slab: a contact lap splice
        # (Standard Specifications 52-6.03B; the owner's ruling)
        self.r4 = _r(LONG_SIZE)
        self.b_lap = 2 * self.B > self.W
        # in a double box, the two cells' a ends meet or pass each other in
        # the interior wall: a contact lap splice too (52-6.03B; the
        # owner's ruling)
        self.a_lap = (self.cells > 1 and self._a_ends(0, 0.0)[1]
                      > self._a_ends(1, 0.0)[0] - 2 * _r(self.a[0]) - TOL)
        self._need: dict = {}
        #: (mark, y or path length) of each line's first bar moved forward
        self.first_forward: list = []
        #: the a tails: in the mat or low; the a's moved back
        self.a_stats: Counter = Counter()
        #: (slab, cell, end): how far, in, a straight a's end stands in from
        #: the column line to clear the b's bend
        self.a_trim: dict = {}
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
        return self.H - self.c - self.drop - 2 * self.top_r - self.r4

    @property
    def z_bot_long(self) -> float:
        return self.c + self.drop + 2 * self.top_r + self.r4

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
        bend, inside the a's tails there, which stand just inside the b
        (the owner's ruling: the ring moves inside the tails), up (or down)
        to the slab's row: a quarter circle, or less where a bigger f holds
        the row lower. The column stands beside the b, below (above) the
        a's."""
        rb, Rb, r4 = _r(self.b[0]), bend_r(self.b[0]), self.r4
        ra = _r(self.a[0])
        xb, zt, zb = (self.c + rb, self.H - self.c - self.drop - rb,
                      self.c + self.drop + rb)
        rho = Rb - rb - 2 * ra - r4
        if rho <= 0.0:
            raise ValueError(f"{self.host}: no room for the corner bars "
                             f"inside the a's tails in the b's bend")
        sweep = math.asin(min(1.0, (self.z_top_long - (zt - Rb)) / rho))
        return xb + rb + r4, xb + Rb, zt - Rb, zb + Rb, rho, sweep

    def hook_corner(self, slab: str) -> list[np.ndarray]:
        """Spans 4' thru 8': the left wall's roof (or invert) corner's
        "3-#4, Typ", inside the a's 180 hook's bend, touching it, or the b
        where that is met first (a b bigger than the a, its leg thicker
        than the hook's return and its bend wider; the owner's rulings):
        against its body, at its bend's middle and against its return, as
        (x, z), the body's first. A hook too tall for the slab leans
        (_ALine), its bend seen in section as half an ellipse D/2 high; the
        middle bar stands the least x clear of it and the b."""
        line = _ALine(self, slab, 0)
        tail = line.tail(0, 0, 1.0)
        if tail is None:
            raise ValueError(f"{self.host}: the {slab}'s a hook does not fit "
                             f"the slab")
        X, za, zo = line.xL, line.za, line.zo
        sg = 1.0 if zo > za else -1.0
        off = _r(self.a[0]) + self.r4
        b = self._b_shapes()[0].section
        off_b = _r(self.b[0]) + self.r4

        def clear(q):
            return (_point_poly_dist(q, tail.section) >= off - TOL / 2
                    and _point_poly_dist(q, b) >= off_b - TOL / 2)

        def walk(q, step):
            while not clear(q):
                q = q + step
                if abs(q[1] - zo) > line.D or q[0] > xc:
                    raise ValueError(f"{self.host}: no room for the corner "
                                     f"bars inside the {slab}'s a hook")
            return q
        xc = X + line.bend(line.leans[0])
        dz = np.array([0.0, sg * SLIDE_STEP / 4])
        body = walk(np.array([xc, za + sg * off]), dz)
        ret = walk(np.array([xc, zo - sg * off]), -dz)
        mid = walk(np.array([X + off, (za + zo) / 2]),
                   np.array([SLIDE_STEP / 4, 0.0]))
        group = [body, mid, ret]
        if (min(math.dist(p, q) for p, q in zip(group, group[1:] + group[:1]))
                < 2 * self.r4 - TOL
                or min(_point_poly_dist(p, tail.section) for p in group)
                < off - TOL):
            raise ValueError(f"{self.host}: no room for the corner bars "
                             f"inside the {slab}'s a hook")
        return group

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
        xb, zt, zb = (self.c + r, self.H - self.c - self.drop - r,
                      self.c + self.drop + r)
        out = []
        for side in (0, 1):
            X = self._x_out(side)
            out.append(_Shape("b", size, lambda y, X=X: [
                (X(self.B), y, zt), (X(xb), y, zt), (X(xb), y, zb),
                (X(self.B), y, zb)]))
        return out

    @property
    def a_out_end(self) -> float:
        """An a's end at an outside wall, in from its face: its tail just
        inside the b's outside leg, in contact with it (the sheets' TYPICAL
        SECTIONs: the hook beside the b, the leg on the outside face's
        longitudinals' line)."""
        return self.c + 2 * _r(self.b[0]) + _r(self.a[0])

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

    def _straight_a_ends(self, line: "_ALine") -> tuple[float, float]:
        """A straight a's two ends: at the column line, or, an end there
        inside the b's bend (a large b's, ACI's 8db), in from it where it
        clears it, in 1/64" steps (lengths read off the drawn geometry at
        cover; the owner's ruling)."""
        bs, step = self._b_shapes(), _IN / 64.0
        ends = [line.xL, line.xR]
        for end, e in ((0, 1.0), (1, -1.0)):
            for n in range(129):
                x = ends[end] + e * n * step
                xl, xr = (x, line.xR) if end == 0 else (line.xL, x)
                sh = _Shape("a", line.size,
                            lambda y, xl=xl, xr=xr: [(xl, y, line.za),
                                                     (xr, y, line.za)])
                need = self._pair(sh, bs[end])[0]
                self._need.pop((id(sh), id(bs[end])), None)
                if need == 0:
                    ends[end] = x
                    break
            else:
                raise ValueError(f"{self.host}: the straight a cannot clear "
                                 f"the b's bend")
            if n:
                self.a_trim[(line.slab, line.k, end)] = round(n * step / _IN, 4)
        return ends[0], ends[1]

    def _a_lines(self) -> list["_ALine"]:
        """Each cell's roof and invert a line."""
        return [_ALine(self, slab, k) for slab in ("roof", "invert")
                for k in range(self.cells)]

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
        for z, sg in ((zt, -1.0), (zb, 1.0)):
            out["f long"].append(_Shape("f long", size, lambda y, z=z: [
                (x0, y, z), (self.W - x0, y, z)]))
            zs = z + sg * self.drop      # the short f: the b's leg's layer
            for k in range(self.cells - 1):
                xc = self.cell_x(k)[1] + self.Ti / 2
                out["f short"].append(_Shape("f short", size, lambda y, z=zs,
                                             xc=xc: [(xc - self.Bm, y, z),
                                                     (xc + self.Bm, y, z)]))
        return out

    def _stations(self, size: int, sp_in: float) -> list[float]:
        """A mark's stations along the barrel at its spacing, its bars at
        cover from both ends."""
        r = _r(size)
        ys = bar_stations(self.c + r, self.L - self.c - r, sp_in * _IN)
        if not ys:
            raise ValueError(f"{self.host}: a {self.L:g} ft barrel has no "
                             f"room along it for a #{size} bar at cover")
        return ys

    def _lines(self) -> list[tuple[object, list[float], float]]:
        """Every transverse line, in mark order (b, f, a, e, h): the groups
        of shapes its bars take in turn (f long, then the f short), or an
        a line; its nominal stations; its spacing."""
        lines = []
        for sh in self._b_shapes():
            lines.append(([[sh]], self._stations(*self.b), self.b[1] * _IN))
        if self.cells > 1:
            fs, n = self._f_shapes(), self.cells - 1
            st = self._stations(*self.f)
            for j in range(2):
                lines.append(([[fs["f long"][j]],
                               fs["f short"][j * n:(j + 1) * n]],
                              st, self.f[1] * _IN))
        for line in self._a_lines():
            lines.append((line, self._stations(*self.a), self.a[1] * _IN))
        for sh in self._e_shapes():
            lines.append(([[sh]], self._stations(*self.e), self.e[1] * _IN))
        if self.cells > 1:
            for sh in self._h_shapes():
                lines.append(([[sh]], self._stations(*self.h),
                              self.h[1] * _IN))
        return lines

    def transverse(self) -> list[Bar]:
        """Every transverse bar, line by line in mark order (b, f, a, e, h).
        A line's spacing is a maximum (the owner's ruling): each bar stands
        its spacing on from the line's last, and one in the way of an
        earlier bar moves back toward that last bar, never forward (an a
        first leans its tails, see _ALine); the rest of the line is spaced
        from it, and the line still ends at its last nominal station, so a
        bar is added where that leaves room."""
        self._need = {}          # keyed by the shapes' ids: this call's
        self._placed: list[tuple[_Shape, list[float]]] = []
        self._ys: dict = {}
        self._near_seen: dict = {}
        bars: list[Bar] = []
        for line, ys, sp in self._lines():
            if isinstance(line, _ALine):
                kinds = line.kinds()

                def fit(k, v, line=line, kinds=kinds):
                    return self._fit_a(line, kinds[k % len(kinds)], v)
                lo = line.lo
            else:
                for sh in (sh for g in line for sh in g):
                    self._register(sh)

                def fit(k, v, line=line):
                    group = line[k % len(line)]
                    if not all(self._clear(sh, v) for sh in group):
                        return None
                    return ([(sh, v) for sh in group],
                            [Bar(sh.mark, self.host, sh.size, sh.pts_at(v),
                                 sh.bend_r, "profiled") for sh in group])
                lo = max(self.c + sh.r for g in line for sh in g)
            prev, k, end, swapped = None, 0, ys[-1], False
            while True:
                target = ys[0] if prev is None else min(prev + sp, end)
                if prev is not None and target <= prev + TOL:
                    break
                got = None
                hook = (isinstance(line, _ALine)
                        and kinds[k % len(kinds)] == "hooked")
                was, swapped = swapped, False

                def swap():
                    # a hook that fits neither standing nor leaning, either
                    # way, moves to the neighbouring straight a, both at
                    # their stations, the alternation carried on from it
                    # (the owner's ruling); not twice running, or the hooks
                    # would drift on
                    got = None if was else fit(k + 1, target)
                    if got is not None:
                        self.a_stats["swapped"] += 1
                        return target, got
                    return None
                if hook and prev is not None:
                    # only then does it step back (the owner's ruling)
                    hooked = fit(k, target)
                    got = (target, hooked) if hooked is not None else swap()
                    if got is not None and hooked is None:
                        k, swapped = k + 1, True
                if got is None:
                    # a line's first bar moves forward, with no room behind
                    # it, before its hook moves to the next a (the lead's
                    # ruling)
                    got = self._walk_back(fit, k, target,
                                          lo if prev is None else prev + TOL,
                                          prev is None)
                if got is None and hook and prev is None:
                    got = swap()
                    if got is not None:
                        k, swapped = k + 1, True
                if got is None:
                    if prev is not None and target >= end - TOL:
                        break           # no room left before the line's end
                    mark = "a" if isinstance(line, _ALine) else line[k % len(line)][0].mark
                    raise ValueError(f"{self.host}: no room for the {mark} bar "
                                     f"near y = {target:.3f} ft")
                v, (pieces, made) = got
                for sh, y in pieces:
                    self._register(sh)
                    bisect.insort(self._ys[id(sh)], y)
                bars += made
                if (isinstance(line, _ALine) and prev is not None
                        and v < target - TOL):
                    self.a_stats["moved back"] += 1
                prev, k = v, k + 1
        return bars

    def _walk_back(self, fit, k: int, target: float, lo: float, first: bool):
        """(station, fit) nearest `target`, at it or back toward `lo` (the
        line's last bar, or the barrel's start); a line's first bar, with
        no room behind it, forward, the line then spaced from it (no gap of
        the line grows). None if none fits."""
        for j in range(int(max(target - lo, 0.0) / SLIDE_STEP + 1e-9) + 1):
            v = target - j * SLIDE_STEP
            got = fit(k, v)
            if got is not None:
                return v, got
        if first:
            for j in range(1, int(SLIDE_MAX / SLIDE_STEP) + 1):
                v = target + j * SLIDE_STEP
                if v > self.L - self.c:
                    break
                got = fit(k, v)
                if got is not None:
                    self.first_forward.append((got[1][0].mark, round(v, 4)))
                    return v, got
        return None

    def _fit_a(self, line: _ALine, kind: str, v: float):
        """An a of `kind` at station v, its tails leaning as little as
        they must to clear: (pieces to register, [its bar]), or None."""
        if kind == "straight":
            if not self._clear(line.straight, v):
                return None
            return [(line.straight, v)], [line.bar(self.host, kind, v, None)]
        if not self._clear(line.body, v):
            return None

        def fits(t: _Shape | None) -> bool:
            return (t is not None and line.lo - 1e-9 <= v - t.back and v + t.dy <= line.hi + 1e-9
                    and self._clear(t, v))

        def signs(j):
            return (1.0,) if line.leans[j] == 0 else (1.0, -1.0)

        n = range(len(line.leans))
        tails = None
        if kind == "hooked":
            # both hooks in the mat, holding the corner bars, or the bar
            # steps back (the owner's ruling)
            tails = tuple(next((t for s in signs(0)
                                if fits(t := line.tail(end, 0, s))), None)
                          for end in (0, 1))
        else:
            tails = tuple(
                next((t for j in n for s in signs(j)
                      if fits(t := line.tail(end, j, s))), None)
                or next((t for j in n for s in signs(j)
                         if fits(t := line.low(end, j, s))), None)
                for end in (0, 1))
        if None in tails:
            return None
        self.a_stats.update(t.where for t in tails)
        pieces = [(line.body, v)] + [(t, v) for t in tails]
        return pieces, [line.bar(self.host, kind, v, tails)]

    def _register(self, shape: _Shape) -> None:
        if id(shape) not in self._ys:
            self._ys[id(shape)] = []
            self._placed.append((shape, self._ys[id(shape)]))

    def _clear(self, shape: _Shape, v: float) -> bool:
        """A bar of `shape` at v clears every bar placed."""
        n, near = self._near_seen.get(id(shape), (0, []))
        for o, oys in self._placed[n:]:
            need_y = self._need_dy(shape, o)
            if need_y > 0:
                near.append((o, oys, need_y))
        self._near_seen[id(shape)] = (len(self._placed), near)
        return self._clash(shape, v, near) is None

    def _pair(self, p: _Shape, q: _Shape):
        """How two bars of these shapes may meet: (how far apart along y
        they must stand, both square to the barrel, 0 if never; and the
        segment pairs that can meet, (i, j, least centre distance)). A pair
        of segments parallel and in one layer (over each other or side by
        side in section) keeps min_clear between them, any other pair
        only does not overlap."""
        key = (id(p), id(q))
        if key not in self._need:
            rs = p.r + q.r
            d2 = seg_dists(p.flat[0][:, None], p.flat[1][:, None],
                           q.flat[0][None], q.flat[1][None])
            par = np.abs(p.dirs @ q.dirs.T) > PARALLEL_COS
            thr = np.where(par & (d2 < rs + TOL) & ~self._contact(p, q),
                           rs + min_clear(p.size, q.size), rs)
            i, j = np.nonzero(d2 < thr - TOL)
            need = (0.0 if len(i) == 0 else
                    float(np.sqrt(thr[i, j] ** 2 - d2[i, j] ** 2).max()))
            self._need[key] = (need, i, j, thr[i, j])
        return self._need[key]

    def _contact(self, p: _Shape, q: _Shape) -> np.ndarray:
        """Which of two shapes' segment pairs are one of CONTACT_PAIRS."""
        def role(s):
            return "a tail" if s.part == "tail" else s.mark
        both = np.ones((len(p.dirs), len(q.dirs)), dtype=bool)
        roles = {role(p), role(q)}
        if p.mark == q.mark == "a":
            ok = (self.a_lap and None not in (p.cell, q.cell)
                  and p.cell != q.cell)
            return both & ok
        if p.mark == q.mark == "b":
            return both & (self.b_lap and p is not q)
        if roles in ({"a tail", "b"}, {"b", "f long"}, {"b", "f short"}):
            # an a tail against the b: its leg beside the b's vertical leg,
            # a hook's return along its top (bottom) leg, and their bends
            # between
            return both
        if self.small and roles in ({"a tail", "f short"}, {"a tail", "f long"}):
            # a 180 hook's return against the short f, or under the long f
            return both
        return ~both

    def _need_dy(self, p: _Shape, q: _Shape) -> float:
        """How far apart along y two bars of these shapes must stand, both
        square to the barrel: 0 if they never meet."""
        return self._pair(p, q)[0]

    def _clash(self, shape: _Shape, v: float, near: list):
        """The bar (mark, y) in the way of one of `shape` at v, or None: two
        bars square to the barrel are a station's distance apart; a tilted
        one is measured in 3D."""
        for o, oys, need_y in near:
            _, i, j, thr = self._pair(shape, o)
            reach = float(thr.max())
            lo_y = v - shape.back - o.dy - reach
            hi_y = v + shape.dy + o.back + reach
            for oy in oys[bisect.bisect_left(oys, lo_y):]:
                if oy > hi_y:
                    break
                if shape.dy == shape.back == o.dy == o.back == 0:
                    hit = abs(oy - v) < need_y - TOL
                else:
                    off = np.array([0.0, oy - v, 0.0])
                    d3 = seg_dists(shape.line[0][i], shape.line[1][i],
                                   o.line[0][j] + off, o.line[1][j] + off)
                    hit = bool((d3 < thr - TOL).any())
                if hit:
                    return (o.mark, round(oy, 4))
        return None

    # --------------------------------------------------- longitudinal
    def _rows(self) -> list[tuple[str, np.ndarray, list[float]]]:
        """Every longitudinal row: (name, its path in (x, z), the nominal
        positions along it as path lengths, a corner's key (side, +1 top or
        -1 bottom) or None). An outside face's positions are a function of
        the placed corner bars, {key: their (x, z)}."""
        r4 = self.r4
        rows = []
        ra = _r(self.a[0])
        gap_a = ra + r4
        # outside ring: the corners inside the hooks' bends (spans 4' thru
        # 8') or the b's, the faces between
        if self.small:
            hooks = {1.0: self.hook_corner("roof"),
                     -1.0: self.hook_corner("invert")}
            x_col = self.c + 2 * _r(self.b[0]) + r4
        else:
            x_col, cx, czt, czb, rho, sweep = self.ring
        for side in (0, 1):
            X = self._x_out(side)
            if self.small:
                for sgn, group in hooks.items():
                    path = np.array([(X(x), z) for x, z in group])
                    d = np.sqrt((np.diff(path, axis=0) ** 2).sum(1))
                    rows.append(("corner", path,
                                 [0.0] + list(np.cumsum(d)), (side, sgn)))
                # the column beside the b, between the hooks
                pieces = [((x_col, self.za_inv + gap_a),
                           (x_col, self.za_roof - gap_a))]
            else:
                rows += self._b_corners(X, side)
                # the column beside the b between the a's, and over each
                # a, where its tails cross beside the b, the ring's line
                # inside them, to the corner
                x_in = cx - rho
                pieces = [((x_in, czb), (x_in, self.za_inv - gap_a)),
                          ((x_col, max(czb, self.za_inv + gap_a)),
                           (x_col, min(czt, self.za_roof - gap_a))),
                          ((x_in, self.za_roof + gap_a), (x_in, czt))]
            # the face between the corners' bars nearest it, as placed, #4
            # @ 12 Max from them (the user's ruling): a wall from each
            # corner's bars on its side, its first (against the a's body)
            # and middle, a slab from the middle and last (the return's);
            # the middle, at the corner's apex, neighbours both faces
            col = np.array([(X(x), z) for p0, p1 in pieces
                            if p1[1] > p0[1] + TOL for x, z in (p0, p1)])

            def wall(corner, col=col, side=side):
                pb, pt = (np.array(corner[side, sg][:2])
                          for sg in (-1.0, 1.0))
                ua, ub = (_nearest_u(col, _nearest_bar(col, g))
                          for g in (pb, pt))
                return (_between(col, ua, pb, ub, pt), ((ua, pb), (ub, pt)))
            rows.append(("outside wall", col, wall, None))
        for z, sgn in ((self.z_top_long, 1.0), (self.z_bot_long, -1.0)):
            x0 = (hooks[sgn][-1][0] if self.small
                  else cx - rho * math.cos(sweep))
            x1 = self.W - x0
            slab = np.array([(x0, z), (x1, z)])

            def over(corner, slab=slab, sgn=sgn, x0=x0):
                pl, pr = (np.array(corner[side, sgn][-2:])
                          for side in (0, 1))
                ua, ub = (_nearest_u(slab, _nearest_bar(slab, g))
                          for g in (pl, pr))
                return (_between(slab, ua, pl, ub, pr), ((ua, pl), (ub, pr)))
            rows.append(("outside slab", slab, over, None))
        rows += self._inside_rows()
        return rows

    def _b_corners(self, X, side: int) -> list:
        """Spans 10' thru 14': each corner's "#4, Typ" on its arc inside
        the b's bend (BoxCage.ring)."""
        r4 = self.r4
        cx, czt, czb, rho, sweep = self.ring[1:]
        rows = []
        for cz, sgn in ((czt, 1.0), (czb, -1.0)):
            # the arc, from the column, after a lead down the column
            lead = 4 * r4
            ts = np.linspace(0.0, sweep, 17)
            arc = np.array([(X(cx - rho), cz - sgn * lead)]
                           + [(X(cx - rho * math.cos(t)),
                               cz + sgn * rho * math.sin(t)) for t in ts])
            rows.append(("corner", arc, [lead + rho * sweep / 2], (side, sgn)))
        return rows

    def _inside_rows(self) -> list:
        """The inside faces' rows (see _rows)."""
        r4 = self.r4
        rows = []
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
                         _inclusive(z1 - z0), None))
        for k in range(self.cells):
            xl, xr = self.cell_x(k)
            zr = self.za_roof + ra + r4
            rows.append(("roof", np.array([(xl, zr), (xr, zr)]),
                         self._roof_positions(), None))
            zi = self.za_inv - ra - r4
            rows.append(("invert", np.array([(xl, zi), (xr, zi)]),
                         _inclusive(xr - xl), None))
        return rows

    def _roof_positions(self) -> list[float]:
        """Along a cell's roof, from its left face: "#4 @ 12 Max" over each
        outer S/4, to S/4 (the user's ruling); the i bars over the middle
        S/2, the table's NUMBER spread evenly, or @ 12 Max over 10'-0" of
        cover."""
        S, q = self.S, self.S / 4
        if self.i_count is None:
            return _inclusive(S, self.i_sp)
        n = self.i_count
        mid = [q + (j + 0.5) * (S / 2) / n for j in range(n)]
        # the S/4 #4 stands back from S/4 by what it lacks of min_clear from
        # the first i (the owner's ruling)
        side = _inclusive(q)
        side[-1] = min(q, mid[0] - self.r4 - _r(self.i_size)
                       - min_clear(LONG_SIZE, self.i_size))
        return side + mid + [S - p for p in reversed(side)]

    def longitudinal(self, transverse: list[Bar]) -> list[Bar]:
        """The longitudinal bars, row by row, each clear of every
        transverse bar's section (crossing it, in contact at most) and of
        each other: min_clear apart within one face's mat (the outside
        ring, an inside wall, a cell's roof or invert), a corner's drawn
        group in contact, and not overlapping across mats. An interior
        wall's two faces are separate layers across its thickness, so
        AASHTO LRFD 5.10.3.1.3's clear of max(1", db) holds between them,
        not the in-layer min_clear: at 8" they stand 2.0" clear, and under
        8" they stagger (D80 Note 8 / D81 Note 9)."""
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
        mats: list = []
        out = []
        y0, y1 = self.c + r4, self.L - self.c - r4
        same = 2 * r4 + min_clear(LONG_SIZE, LONG_SIZE)
        corners: dict = {}
        for n, (name, path, pos, key) in enumerate(self._rows()):
            # the outside ring is one mat, but a corner's drawn group
            # stands as drawn, without the clearance among its bars (the
            # owner's ruling)
            mat = (("outside", key) if name in ("corner", "outside wall",
                                                 "outside slab") else n)
            ends = None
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
                if not placed:
                    return True
                d = np.hypot(*(np.array(placed) - p).T)
                need = np.array([
                    2 * r4 if (m == mat and key is not None)
                    else same if (m == mat or (isinstance(m, tuple)
                                               and isinstance(mat, tuple)))
                    else 2 * r4 for m in mats])
                return bool((d >= need - TOL).all())

            try:
                if callable(pos):
                    pos, ends = pos(corners)
                walked = self._walk_row(at, clear, pos, cum[-1], ends,
                                        2 * r4 if key is not None else same)
            except ValueError as e:
                raise ValueError(f"{e} (the {name} row)") from None
            for p in walked:
                placed.append(p)
                mats.append(mat)
                if key is not None:
                    corners.setdefault(key, []).append(p)
                out.append(Bar(name + " longitudinal", self.host, LONG_SIZE,
                               [(p[0], y0, p[1]), (p[0], y1, p[1])],
                               bend_r(LONG_SIZE), "straight"))
        return out

    def _walk_row(self, at, clear_of_placed, pos: list[float], u_max: float,
                  ends, apart: float) -> list[np.ndarray]:
        """A row's bars at its nominal positions `pos` (path lengths), each
        its nominal gap on from the row's last bar; one in the way moves
        back toward that bar, never forward (the owner's ruling: a spacing
        is a maximum), and the rest are spaced from it. `ends` is None
        where the row's last nominal position ends it, else the bars it
        runs between, ((ua, pa), (ub, pb)): bars are then added until the
        last is within 12" of pb. Its bars stand `apart` centre to centre
        (a mat's min_clear, or a corner's drawn group's contact)."""
        sp = LONG_MAX_SP_IN * _IN
        out: list[np.ndarray] = []

        def clear(p):
            return (clear_of_placed(p)
                    and all(math.dist(p, q) >= apart - TOL for q in out))
        prev = None if ends is None else ends[0][0]

        def back(target: float, first: bool) -> tuple[float, np.ndarray] | None:
            lo = 0.0 if prev is None else prev + TOL
            for k in range(int(max(target - lo, 0.0) / SLIDE_STEP + 1e-9) + 1):
                v = target - k * SLIDE_STEP
                p = at(v)
                if clear(p):
                    return v, p
            if first:
                # a row's first bar, no room behind it: forward, the row
                # then spaced from it
                for k in range(1, int(SLIDE_MAX / SLIDE_STEP) + 1):
                    v = target + k * SLIDE_STEP
                    if v > u_max:
                        break
                    p = at(v)
                    if clear(p):
                        self.first_forward.append(("longitudinal", round(v, 4)))
                        return v, p
            return None

        for j, u in enumerate(pos):
            target = u if j == 0 else prev + (u - pos[j - 1])
            got = back(min(target, u_max), j == 0 and ends is None)
            if got is None:
                raise ValueError(f"{self.host}: no room for a longitudinal "
                                 f"near (x, z) = "
                                 f"{tuple(round(float(c), 3) for c in at(u))} ft")
            prev = got[0]
            out.append(got[1])
        # the row's end: its last nominal position, or within 12" of the
        # bar it runs to
        if ends is None:
            u_end, gap = pos[-1], (pos[-1] - pos[-2] if len(pos) > 1 else sp)

            def short(p):
                return prev < u_end - TOL
        else:
            (u_end, pb) = ends[1]
            gap = (pos[-1] - pos[-2]) if len(pos) > 1 else sp

            def short(p):
                return _far(p, pb) > sp + 1e-9
        while out and short(out[-1]):
            got = back(min(prev + gap, u_end), False)
            if got is None or got[0] <= prev + TOL:
                if ends is not None:
                    raise ValueError(f"{self.host}: no room for a "
                                     f"longitudinal within 12\" of "
                                     f"{_where(pb)}")
                break
            prev = got[0]
            out.append(got[1])
        return out

    def bars(self) -> list[Bar]:
        t = self.transverse()
        return t + self.longitudinal(t)


def _inclusive(length: float, sp_in: float = LONG_MAX_SP_IN) -> list[float]:
    """Positions from 0 to `length`, both ends, sp_in Max apart."""
    n = max(1, math.ceil(length / (sp_in * _IN) - 1e-9))
    return [length * j / n for j in range(n + 1)]


def _path_point(path: np.ndarray, u: float) -> np.ndarray:
    """The point a path length u along the polyline `path`, clamped."""
    seg = np.diff(path, axis=0)
    cum = np.concatenate([[0.0], np.cumsum(np.sqrt((seg ** 2).sum(1)))])
    u = min(max(u, 0.0), cum[-1])
    j = min(int(np.searchsorted(cum, u, side="right")) - 1, len(seg) - 1)
    t = 0.0 if cum[j + 1] == cum[j] else (u - cum[j]) / (cum[j + 1] - cum[j])
    return path[j] + seg[j] * t


def _nearest_u(path: np.ndarray, p) -> float:
    """The path length along the polyline `path` of its point nearest p."""
    seg = np.diff(path, axis=0)
    ln = np.sqrt((seg ** 2).sum(1))
    cum = np.concatenate([[0.0], np.cumsum(ln)])
    t = np.clip(((np.asarray(p) - path[:-1]) * seg).sum(1)
                / np.maximum(ln * ln, 1e-12), 0.0, 1.0)
    d = np.hypot(*(path[:-1] + seg * t[:, None] - np.asarray(p)).T)
    j = int(np.argmin(d))
    return float(cum[j] + ln[j] * t[j])


def _nearest_bar(path: np.ndarray, bars) -> np.ndarray:
    """Of a corner's bars, the one nearest the face `path`."""
    def gap(p):
        return math.dist(p, _path_point(path, _nearest_u(path, p)))
    return min(np.atleast_2d(bars), key=gap)


def _far(p, bars) -> float:
    """How far p is from the farthest of a bar or a corner's bars (each a
    neighbour of the face's end bar: no gap over 12")."""
    return float(max(math.dist(p, q) for q in np.atleast_2d(bars)))


def _where(bars) -> tuple:
    """A bar's, or a corner's nearest bar's, (x, z), ft, for a message."""
    return tuple(round(float(c), 3) for c in np.atleast_2d(bars)[0])


def _between(path: np.ndarray, ua: float, pa, ub: float, pb,
             sp_in: float = LONG_MAX_SP_IN) -> list[float]:
    """Positions along `path` (path lengths) strictly between two bars
    standing at pa and pb (on the path or off it, their nearest path
    lengths ua and ub), evenly spread, the fewest with no two neighbours,
    end bars included, over sp_in apart. An end may be a corner's bars,
    each then within sp_in of the face's bar next to it."""
    sp = sp_in * _IN
    n = max(1, math.ceil((ub - ua) / sp - 1e-9))
    while True:
        us = [ua + (ub - ua) * k / n for k in range(1, n)]
        pts = [_path_point(path, u) for u in us]
        gaps = ([_far(pts[0], pa), _far(pts[-1], pb)] if pts else
                [min(math.dist(p, q) for p in np.atleast_2d(pa)
                     for q in np.atleast_2d(pb))])
        gaps += [math.dist(p, q) for p, q in zip(pts, pts[1:])]
        if max(gaps) <= sp + 1e-9:
            return us
        if n > 2 * (ub - ua) / sp + 50:
            raise ValueError(f"no room for a longitudinal within 12\" of "
                             f"{_where(pb)}: the face between is too short")
        n += 1


def box_bars(sec: BoxCulvertSection, length: float,
             host: str = "box culvert") -> list[Bar]:
    return BoxCage(sec, length, host).bars()
