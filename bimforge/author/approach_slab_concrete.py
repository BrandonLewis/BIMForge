"""Approach-slab concrete, shaped (the B9 sheets' outlines): the slab's long
section lofted across the roadway in bands, and the cover tools the bars are
placed with.

The frame is approach_slab_rebar's: X along the lane lines from BB or EB, Y
left, Z up from the soffit, feet; BB or EB is X = k*Y. A point's section
coordinates are u = X - k*Y (along the lane lines from the end face at BB or
EB) and z.

The long section is one ring in (u, z): the seat end's outline (the pack's
`seat_end`, from the top of the end face down and along the bottom to where
the plain soffit starts: the joint seal assembly's blockout and lip, a Type R
seat's lip, a Type R slab's end in the existing paving notch and its
extension), then the soffit to the far end and back along the top. Across
the roadway the slab is cut into bands at every line where its section
changes: an E-1 edge's overhang (the section above the overhang's soffit)
and haunch (the soffit lowered onto the wingwall), the longitudinal joint's
key (the two stages, the key in the second), and the end stagger's lane
lines (each band's far end square to the lane lines). Each band is the ring
lofted from one side of the band to the other: a closed shell, the shells
of one stage meeting face to face.

Cover (B9, the user's rule: 2" under the top, 2 1/2" in a Freeze-Thaw
Area, 3" off every other face, those against concrete included): an edge of
the ring is a top face (its outward normal up) or a ground face. The one
exception is the paving notch extension's side against the existing
diaphragm, 2" (the user's ruling: the extension is 6" wide, too narrow for
a #5 with 3" each side); its edge is tagged "diaphragm".
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from bimforge.author.primitives import _signed_volume, ear_clip

_IN = 1.0 / 12.0
_EPS = 1e-9
#: far-end u standing in for "no far end" while a span is found
_FAR = 1e6

TOP, GROUND, DIAPHRAGM, JOINT = "top", "ground", "diaphragm", "joint"
#: X-1's haunch soffit: the ground cover, held square to its slope across
#: the roadway, which a section at one y shows only as a height
HAUNCH = "haunch"


def edge_class(p, q) -> str:
    """The cover class of ring edge p -> q (the ring counter-clockwise in
    (u, z), so its outward normal is (dz, -du))."""
    du, dz = q[0] - p[0], q[1] - p[1]
    n = math.hypot(du, dz)
    if -du / n > 0.5:
        return TOP
    return GROUND


def _ccw(ring) -> bool:
    n = len(ring)
    return sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1]
               for i in range(n)) > 0


# ---------------------------------------------------------------- the ring
def seat_outline(sec, tie_key: str, notch_in=None, extension: bool = False) -> list:
    """The seat end's outline, (u, z) feet: from the top of the end face down
    and along the bottom to the first point of the plain soffit (z = 0). A
    point may carry a third item, the tag of the edge leaving it."""
    se = sec.seat_end(tie_key)
    T = sec.thickness_ft
    if "outline" in se:
        pts = [(float(u) * _IN, float(z) * _IN) for u, z in se["outline"]]
    else:
        # a Type R slab's end in the existing paving notch, paving_notch_in
        # deep, to `paving_notch_to_in` off the end face
        zn = T - float(notch_in) * _IN
        if zn < -_EPS:
            raise ValueError(f"{sec.type_key}: a {notch_in}\" paving notch is "
                             f"deeper than the {T * 12:g}\" slab")
        to = float(se["paving_notch_to_in"]) * _IN
        pts = [(0.0, T), (0.0, max(zn, 0.0))]
        if extension:
            ext = sec.need("notch_extension (B9-2, B9-3)", sec.notch_extension)
            a, b = float(ext["from_in"]) * _IN, float(ext["to_in"]) * _IN
            d = float(ext["depth_in"]) * _IN
            pts += [(a, zn, "diaphragm"), (a, zn - d), (b, zn - d), (b, zn)]
        if zn > _EPS:
            pts += [(to, zn), (to, 0.0)]
    if abs(pts[0][0]) > _EPS or abs(pts[0][1] - T) > _EPS or abs(pts[-1][1]) > _EPS:
        raise ValueError(f"{sec.type_key} {tie_key}: a seat_end outline runs from "
                         f"(0, top) to the soffit (z = 0), got {pts}")
    out = []
    for p in pts:
        if not out or math.dist(p[:2], out[-1][:2]) > _EPS:
            out.append(p)
    return out


def long_ring(outline, L: float) -> list:
    """The long section, counter-clockwise: [(u, z, tag)], tag "far" on the
    far end's vertices, "soffit" on those a haunch lowers and "diaphragm" on
    the notch extension's edge against the existing diaphragm."""
    T = outline[0][1]
    ring = [(p[0], p[1], p[2] if len(p) > 2 else "") for p in outline[:-1]]
    ring.append((outline[-1][0], 0.0, "soffit"))
    if outline[-1][0] >= L - _EPS:
        raise ValueError(f"the seat end's outline reaches u = {outline[-1][0]:g} "
                         f"ft, past the {L:g} ft slab")
    ring += [(L, 0.0, "far soffit"), (L, T, "far")]
    if not _ccw([(u, z) for u, z, _ in ring]):
        raise ValueError("the seat end's outline winds the wrong way")
    return ring


def clip_ring(ring, lo=None, hi=None, lo_cls=GROUND, hi_cls=TOP) -> list:
    """`ring` [(u, z, cls)] (cls the class of the edge leaving the vertex) cut
    to lo <= z <= hi; the cut's own edges take lo_cls / hi_cls."""
    out = ring
    for bound, keep_above, cls in ((lo, True, lo_cls), (hi, False, hi_cls)):
        if bound is None:
            continue
        src, out = out, []
        n = len(src)
        for i in range(n):
            p, q = src[i], src[(i + 1) % n]
            pin = (p[1] >= bound - _EPS) if keep_above else (p[1] <= bound + _EPS)
            qin = (q[1] >= bound - _EPS) if keep_above else (q[1] <= bound + _EPS)
            if pin:
                out.append(p)
            if pin != qin:
                t = (bound - p[1]) / (q[1] - p[1])
                x = (p[0] + t * (q[0] - p[0]), bound)
                # leaving the kept side, the new edge runs along the cut
                out.append((x[0], x[1], cls if pin else p[2]))
        # an edge that ran along the bound is a cut edge too
        cleaned = []
        for v in out:
            if cleaned and math.dist(v[:2], cleaned[-1][:2]) < _EPS:
                continue
            cleaned.append(v)
        if len(cleaned) > 1 and math.dist(cleaned[0][:2], cleaned[-1][:2]) < _EPS:
            cleaned.pop()
        out = cleaned
    return out


def classed(ring) -> list:
    """[(u, z, cls)] from [(u, z, tag)]: each vertex the class of the edge
    leaving it."""
    n = len(ring)
    return [(ring[i][0], ring[i][1], DIAPHRAGM if "diaphragm" in ring[i][2]
             else edge_class(ring[i], ring[(i + 1) % n])) for i in range(n)]


# ---------------------------------------------------------------- bands
@dataclass
class Band:
    """A strip of the slab between ya and yb (ft) whose section is the long
    ring, changed as the fields say."""

    ya: float
    yb: float
    stage: int = 0                 # 0: one placement; 1 or 2: X-3's stages
    lo: float | None = None        # the section cut to z >= lo (ft)
    hi: float | None = None        # ... and to z <= hi
    lo_cls: str = GROUND
    hi_cls: str = TOP
    haunch: tuple = (0.0, 0.0)     # the soffit lowered at ya, yb (ft, <= 0)
    x_end: float | None = None     # a staggered band's far end (X); else u = L

    def contains(self, y: float) -> bool:
        return self.ya - _EPS <= y <= self.yb + _EPS


@dataclass
class E1:
    """B9-5 X-1 at one edge (side +1 left, -1 right), ft: the overhang's width
    and depth, the wingwall's thickness; the drain (2"), the haunch (2'-0"
    wide, 4" + 1" deep) from the pack."""

    side: float
    overhang: float
    overhang_depth: float
    wall: float
    drain: float
    haunch_w: float
    haunch_d: float


class SlabConcrete:
    """The shaped slab: its long ring, its bands and their shells.

    The ring is the section normal to BB or EB, as the abutment details
    draw it: u_n = (X - k*Y) / sqrt(1 + k^2), a point's true distance off the
    end face's line. Every face but a staggered far end runs parallel to BB
    or EB, so a distance in that section is the true distance to the face.
    A staggered strip's far end is square to the lane lines (X = x_end) and
    is held apart."""

    def __init__(self, outline, L, W, T, k, *, e1=(), joint=None, key=None,
                 stagger=(), cover=None):
        self.L, self.W, self.T, self.k = L, W, T, k
        self.root = math.sqrt(1.0 + k * k)
        self.outline = outline
        self.ring = long_ring(outline, L / self.root)
        self.cover = dict(cover or {TOP: 2.0 * _IN, GROUND: 3.0 * _IN,
                                    DIAPHRAGM: 2.0 * _IN})
        self.cover.setdefault(JOINT, 0.0)
        self.cover.setdefault(HAUNCH, self.cover[GROUND])
        self.e1 = list(e1)
        # the haunch's slope across the roadway: its soffit's normal leans
        # off the vertical by atan(depth / width)
        self.haunch_lean = max((math.atan2(e.haunch_d, e.haunch_w)
                                for e in self.e1 if e.haunch_w > 0),
                               default=0.0)
        self.joint = joint
        self.bands = self._bands(joint, key, list(stagger))

    # --- bands
    def _bands(self, joint, key, stagger) -> list:
        W, T = self.W, self.T
        cuts = {-W / 2.0, W / 2.0}
        for e in self.e1:
            edge = e.side * W / 2.0
            for d in (e.overhang, e.overhang + e.wall + e.drain,
                      e.overhang + e.wall + e.drain + e.haunch_w):
                cuts.add(edge - e.side * d)
        yj = s1 = None
        if joint:
            yj = float(joint["offset_ft"])
            s1 = 1.0 if joint["stage1"] == "left" else -1.0
            cuts.add(yj)
            if key:
                cuts.add(yj + s1 * key["depth"])
        for y in stagger:
            cuts.add(float(y))
        ys = sorted(c for c in cuts if -W / 2.0 - _EPS <= c <= W / 2.0 + _EPS)
        self.strips = []
        # stagger: each lane group's far end square to the lane lines at its
        # shortest point, "30'-0" Min" (END STAGGER DETAIL)
        lanes = sorted(set([-W / 2.0, W / 2.0] + [float(y) for y in stagger]))
        out = []
        for ya, yb in zip(ys, ys[1:]):
            if yb - ya < 1e-6:
                continue
            ym = (ya + yb) / 2.0
            b = Band(ya, yb)
            if stagger:
                for la, lb in zip(lanes, lanes[1:]):
                    if la - _EPS <= ym <= lb + _EPS:
                        b.x_end = max(self.k * la, self.k * lb) + self.L
            for e in self.e1:
                edge = e.side * W / 2.0
                da, db = (edge - ya) * e.side, (edge - yb) * e.side
                dm = (da + db) / 2.0
                d0 = e.overhang + e.wall + e.drain
                if dm < e.overhang:
                    b.lo, b.lo_cls = T - e.overhang_depth, GROUND
                elif d0 <= dm <= d0 + e.haunch_w:
                    def h(d, e=e, d0=d0):
                        return -e.haunch_d * max(0.0, 1.0 - (d - d0) / e.haunch_w)
                    b.haunch = (h(da), h(db))
            self.strips.append(b)
            if yj is None:
                out.append(b)
                continue
            b.stage = 1 if (ym - yj) * s1 > 0 else 2
            in_key = key and b.stage == 1 and abs(ym - yj) < key["depth"]
            if not in_key:
                out.append(b)
                continue
            # the key: recessed in the first stage, filled by the second
            kb, kt = key["bottom"], key["top"]
            for stage, lo, hi, lc, hc in ((1, None, kb, GROUND, JOINT),
                                          (1, kt, None, JOINT, TOP),
                                          (2, kb, kt, JOINT, JOINT)):
                out.append(Band(ya, yb, stage, lo, hi, lc, hc, b.haunch, b.x_end))
        return out

    # --- the section at y
    def strip_at(self, y: float):
        """The strip (a band before the key splits it) holding y, or None."""
        for b in self.strips:
            if b.contains(y):
                return b
        return None

    def u_n(self, x: float, y: float) -> float:
        """A point's section coordinate: its distance off BB or EB's line."""
        return (x - self.k * y) / self.root

    def far_lane(self, band: Band, y: float) -> float:
        """The far end at y, u along the lane lines off BB or EB."""
        return self.L if band.x_end is None else band.x_end - self.k * y

    def ring_at(self, band: Band, y: float, far: float | None = None) -> list:
        """[(u_n, z, cls)] of `band` at y: the far end at `far` (u_n; default
        the band's own), the soffit lowered by the haunch, the cut applied."""
        if far is None:
            far = self.far_lane(band, y) / self.root
        t = 0.0 if band.yb - band.ya < _EPS else (y - band.ya) / (band.yb - band.ya)
        h = band.haunch[0] + t * (band.haunch[1] - band.haunch[0])
        r = []
        for u, z, tag in self.ring:
            r.append((far if "far" in tag else u,
                      z + h if "soffit" in tag else z, tag))
        r = classed(r)
        if abs(band.haunch[1] - band.haunch[0]) > _EPS:
            n = len(self.ring)
            r = [(u, z, HAUNCH if c == GROUND and "soffit" in self.ring[i][2]
                  and "soffit" in self.ring[(i + 1) % n][2] else c)
                 for i, (u, z, c) in enumerate(r)]
        return clip_ring(r, band.lo, band.hi, band.lo_cls, band.hi_cls)

    def section_at(self, y: float) -> list:
        """The section [(u_n, z, cls)] at y, the joint's key not cut out; a
        staggered strip's far end left open (see `ok`)."""
        b = self.strip_at(y)
        if b is None:
            return None
        return self.ring_at(b, y, _FAR if b.x_end is not None else None)

    def far_u(self, y: float, r: float = 0.0) -> float:
        """The far end's u along the lane lines at y, held r clear of a
        stagger's step: the nearest far end of every strip within r."""
        return min(self.far_lane(b, y) for b in self.strips
                   if b.ya - r - _EPS <= y <= b.yb + r + _EPS)

    def x_end_at(self, y: float, r: float = 0.0):
        """A staggered far end's X near y (within r), or None."""
        ends = [b.x_end for b in self.strips if b.x_end is not None
                and b.ya - r - _EPS <= y <= b.yb + r + _EPS]
        return min(ends) if ends else None

    # --- the solids
    def shells(self) -> list:
        """[(stage, verts, tris, volume_cf, plan)] in the slab's frame: one
        closed shell a stage (the slab's one, or X-3's two), plan its
        strips' footprints [(x, y)]."""
        out = []
        for stage in sorted({b.stage for b in self.bands}):
            bands = [b for b in self.bands if b.stage == stage]
            verts, tris = self._stage_mesh(bands)
            vol = _signed_volume([(verts[a], verts[b], verts[c]) for a, b, c in tris])
            plan = []
            for b in self.strips:
                if b.stage != stage:
                    continue
                xs = []
                for y in (b.ya, b.yb):
                    ring = self.ring_at(b, y)
                    us = [u for u, _z, _c in ring]
                    xs.append((min(us) * self.root + self.k * y,
                               max(us) * self.root + self.k * y, y))
                (a0, a1, ya), (b0, b1, yb) = xs
                plan.append([(a0, ya), (a1, ya), (b1, yb), (b0, yb)])
            out.append((stage, verts, tris, vol, plan))
        return out

    def _p3(self, u, z, y):
        return (u * self.root + self.k * y, y, z)

    def _stage_mesh(self, bands):
        """One closed shell of `bands`: each band's sides lofted across it,
        the faces in each plane between bands their sections' difference,
        every edge split where another face's corner meets it."""
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        q = lambda v: round(v, 9)
        pieces = []
        for b in bands:
            ra = [(q(u), q(z)) for u, z, _c in self.ring_at(b, b.ya)]
            rb = [(q(u), q(z)) for u, z, _c in self.ring_at(b, b.yb)]
            if len(ra) != len(rb):
                raise ValueError(f"approach slab: the section changes shape "
                                 f"across the band {b.ya:g}..{b.yb:g} ft")
            pieces.append({"ya": b.ya, "yb": b.yb, "a": ra, "b": rb,
                           "ins_a": {}, "ins_b": {}})
        planes = sorted({p["ya"] for p in pieces} | {p["yb"] for p in pieces})
        caps = []
        for c in planes:
            left = [p for p in pieces if abs(p["yb"] - c) < 1e-9]
            right = [p for p in pieces if abs(p["ya"] - c) < 1e-9]
            uL = unary_union([Polygon(p["b"]) for p in left]) if left else None
            uR = unary_union([Polygon(p["a"]) for p in right]) if right else None
            here = []
            for one, other, sign in ((uL, uR, 1.0), (uR, uL, -1.0)):
                if one is None:
                    continue
                diff = one if other is None else one.difference(other, grid_size=1e-9)
                for g in getattr(diff, "geoms", [diff]):
                    if g.geom_type != "Polygon" or g.area < 1e-10:
                        continue
                    if len(g.interiors):
                        raise ValueError("approach slab: a section step with a "
                                         "hole is not supported")
                    ring = [(q(u), q(z)) for u, z in list(g.exterior.coords)[:-1]]
                    here.append({"ring": ring, "y": c, "sign": sign, "ins": {}})
            caps += here
            # every corner in this plane, set into every edge it lies on
            rings = ([(p["b"], p["ins_b"]) for p in left]
                     + [(p["a"], p["ins_a"]) for p in right]
                     + [(h["ring"], h["ins"]) for h in here])
            pts = {v for r, _i in rings for v in r}
            for r, ins in rings:
                n = len(r)
                for k in range(n):
                    a, e = r[k], r[(k + 1) % n]
                    du, dz = e[0] - a[0], e[1] - a[1]
                    L2 = du * du + dz * dz
                    on = []
                    for v in pts:
                        t = ((v[0] - a[0]) * du + (v[1] - a[1]) * dz) / L2
                        if 1e-9 < t < 1 - 1e-9 and abs((v[0] - a[0]) * dz
                                                         - (v[1] - a[1]) * du) / math.sqrt(L2) < 1e-8:
                            on.append((t, v))
                    if on:
                        ins[k] = [v for _t, v in sorted(on)]
        verts, index, tris = [], {}, []

        def vid(p):
            key = tuple(round(c, 8) for c in p)
            if key not in index:
                index[key] = len(verts)
                verts.append(tuple(float(c) for c in p))
            return index[key]

        def put(tri):
            ia, ib, ic = (vid(v) for v in tri)
            if len({ia, ib, ic}) == 3:
                tris.append((ia, ib, ic))
        for p in pieces:
            ra, rb, n = p["a"], p["b"], len(p["a"])
            for k in range(n):
                a0, a1 = ra[k], ra[(k + 1) % n]
                b0, b1 = rb[k], rb[(k + 1) % n]
                # the side face between the two sections' edge k, zipped
                # along both edges through the corners set into them
                ca = [a0] + list(p["ins_a"].get(k, ())) + [a1]
                cb = [b0] + list(p["ins_b"].get(k, ())) + [b1]
                ta = _params(ca)
                tb = _params(cb)
                A = [self._p3(*v, p["ya"]) for v in ca]
                B = [self._p3(*v, p["yb"]) for v in cb]
                face = []
                i = j = 0
                while i < len(A) - 1 or j < len(B) - 1:
                    if i < len(A) - 1 and (j == len(B) - 1 or ta[i + 1] <= tb[j + 1]):
                        face.append((A[i], A[i + 1], B[j]))
                        i += 1
                    else:
                        face.append((A[i], B[j + 1], B[j]))
                        j += 1
                # outward: the section's outward normal, (dz, -du) on its
                # counter-clockwise ring, carried into the frame
                du, dz = a1[0] - a0[0], a1[1] - a0[1]
                L = math.hypot(du, dz)
                nu, nz = dz / L, -du / L
                want = (nu / self.root, -nu * self.k / self.root, nz)
                quad = [A[0], A[-1], B[-1], B[0]]
                nrm = _newell(quad)
                flip = sum(nrm[i] * want[i] for i in range(3)) < 0
                for t in face:
                    put((t[0], t[2], t[1]) if flip else t)
        for h in caps:
            ring = h["ring"]
            full = []
            for k in range(len(ring)):
                full.append(ring[k])
                full += h["ins"].get(k, [])
            if _area2(full) < 0:
                full = full[::-1]
            # a counter-clockwise (u, z) triangle faces -Y in the frame
            for i0, i1, i2 in ear_clip(full):
                tri = [self._p3(*full[i], h["y"]) for i in (i0, i1, i2)]
                put((tri[0], tri[2], tri[1]) if h["sign"] > 0 else tuple(tri))
        return verts, tris

    def plan_area(self, stage=None) -> float:
        """The plan area, ft2, of the slab or of one stage (a staggered strip
        its own length)."""
        return sum((self.far_lane(b, b.ya) + self.far_lane(b, b.yb)) / 2.0
                   * (b.yb - b.ya) for b in self.strips
                   if stage is None or b.stage == stage)

    # --- cover
    def req(self, cls: str, extra: float) -> float:
        if cls == HAUNCH:          # a height over the slope: over cos(lean)
            return (self.cover[HAUNCH] + extra) / math.cos(self.haunch_lean)
        return self.cover[cls] + extra

    def _haunch_req(self, rb, along):
        """The height a bar of radius rb keeps over the haunch's soffit: its
        cover plus its reach toward that soffit, square to the slope, over
        cos(lean). Its normal leans in y, so a bar along u reaches rb, an
        upright one rb sin(lean), one with a y run all of rb."""
        a = self.haunch_lean
        if along is None or abs(along[1]) > 1e-9:
            reach = rb
        else:
            nt = math.cos(a) * along[2]
            reach = rb * math.sqrt(max(0.0, 1.0 - nt * nt))
        return self.req(HAUNCH, reach)

    def _req(self, rb, along):
        """The distance a bar of radius rb keeps off a face: its cover plus
        the bar's reach toward the face, rb * sqrt(1 - (n.t)^2) for a bar
        along t (none at its own end). `along`: "u" along the lane lines,
        "z" upright, a unit (dx, dy, dz) in the slab's frame, or None (the
        full rb)."""
        if along == "u":
            along = (1.0, 0.0, 0.0)
        elif along == "z":
            along = (0.0, 0.0, 1.0)

        def f(c, nu, nz):
            if c == HAUNCH:
                return self._haunch_req(rb, along)
            if along is None:
                return self.req(c, rb)
            # the face's normal in the frame: u_n runs (1, -k) / root in plan
            nt = (nu * along[0] - nu * self.k * along[1]) / self.root + nz * along[2]
            k2 = 1.0 - nt * nt
            return self.req(c, rb * (math.sqrt(k2) if k2 > 1e-9 else 0.0))
        return f

    def ok(self, x, y, z, rb: float, along=None, ry=None) -> bool:
        """Whether a bar's axis at (x, y, z), radius rb, holds its cover: in
        the section at y (along: as `_req` takes it), off a staggered far
        end, off X-3's joint (a bar along it: `ry` None), and with
        concrete `ry` (default the ground cover + rb) to each side across
        the roadway."""
        r = self.section_at(y)
        if r is None or not section_ok(r, self.u_n(x, y), z, self._req(rb, along)):
            return False
        if ry is None and self.joint and abs(
                y - float(self.joint["offset_ft"])) < self.cover[GROUND] + rb - 1e-9:
            return False        # each stage's face at X-3's joint, along it
        ry = self.cover[GROUND] + rb if ry is None else ry
        xe = self.x_end_at(y, ry)
        if xe is not None and x > xe - self.cover[GROUND] - (0.0 if along in ("u", (1.0, 0.0, 0.0)) else rb) + 1e-6:
            return False
        for dy in (-ry, ry):
            yy = y + dy
            s = self.section_at(yy) if abs(yy) <= self.W / 2.0 + _EPS else None
            if s is None or not inside(s, self.u_n(x, yy), z):
                return False
        return True

    def y_clear(self, y: float, z: float, r: float) -> bool:
        """Whether the strips within r of y all reach height z: no step
        across the roadway (an E-1 overhang's) comes within r of a bar."""
        for b in self.strips:
            if b.ya - r - _EPS <= y <= b.yb + r + _EPS:
                if (b.lo is not None and z < b.lo + _EPS) or (
                        b.hi is not None and z > b.hi - _EPS):
                    return False
        return True

    def cut_near(self, y: float, r: float) -> bool:
        """Whether a cut strip (an E-1 overhang) lies within r of y."""
        return any(b.lo is not None or b.hi is not None for b in self.strips
                   if b.ya - r - _EPS <= y <= b.yb + r + _EPS)

    # --- spans of straight bars
    def u_spans(self, y, z, rb) -> list:
        """A bar along the lane lines at (y, z): its intervals of u along
        the lane lines off BB or EB."""
        r = self.section_at(y)
        if r is None or not self.y_clear(y, z, self.cover[GROUND] + rb):
            return []
        out = [(a * self.root, b * self.root) for a, b in spans(r, z, self._req(rb, "u"))]
        xe = self.x_end_at(y, self.cover[GROUND] + rb)
        if xe is not None:
            out = [(a, min(b, xe - self.k * y - self.cover[GROUND])) for a, b in out]
        return [(a, b) for a, b in out if b > a + _EPS]

    def y_spans(self, z, rb, u_of_y=None, x=None) -> list:
        """A bar across the roadway at height z: its y intervals. The bar is
        normal to the lane lines at X = x, or parallel to BB or EB at
        u = u_of_y along the lane lines. An end that a strip's edge stops
        (the overhang, the stagger's step) keeps the ground cover off it."""
        got = []
        req = self._req(rb, None)
        for b in self.strips:
            ring = self.ring_at(b, (b.ya + b.yb) / 2.0,
                                _FAR if b.x_end is not None else None)
            if x is None:
                if not section_ok(ring, u_of_y / self.root, z, req):
                    continue
                ya, yb = b.ya, b.yb
                if b.x_end is not None:
                    # off a staggered far end: u + k*y <= x_end - cover - rb
                    lim = b.x_end - self.cover[GROUND] - rb - u_of_y
                    if abs(self.k) < _EPS:
                        if lim < 0:
                            continue
                    elif self.k > 0:
                        yb = min(yb, lim / self.k)
                    else:
                        ya = max(ya, lim / self.k)
                if yb > ya + _EPS:
                    got.append((ya, yb))
                continue
            if b.x_end is not None and x > b.x_end - self.cover[GROUND] - rb + _EPS:
                continue
            for u0, u1 in spans(ring, z, req):
                if abs(self.k) < _EPS:
                    if u0 - _EPS <= x <= u1 + _EPS:
                        got.append((b.ya, b.yb))
                    continue
                # u_n = (x - k*y) / root, so y = (x - u_n*root) / k
                ya, yb = sorted(((x - u1 * self.root) / self.k,
                                 (x - u0 * self.root) / self.k))
                ya, yb = max(ya, b.ya), min(yb, b.yb)
                if yb > ya + _EPS:
                    got.append((ya, yb))
        out = []
        c = self.cover[GROUND]
        bounds = {b.ya for b in self.strips} | {b.yb for b in self.strips}
        for a, b in _merge(got):
            if a > -self.W / 2.0 + _EPS and any(abs(a - t) < 1e-7 for t in bounds):
                a += c
            if b < self.W / 2.0 - _EPS and any(abs(b - t) < 1e-7 for t in bounds):
                b -= c
            if b > a + _EPS:
                out.append((a, b))
        return out


# ---------------------------------------------------------------- 2D tools
def _params(chain) -> list:
    """Each point's fraction of the way along a straight chain."""
    L = math.dist(chain[0], chain[-1])
    return [math.dist(chain[0], v) / L for v in chain]


def _newell(poly):
    n = [0.0, 0.0, 0.0]
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return n


def _area2(ring) -> float:
    n = len(ring)
    return sum(ring[i][0] * ring[(i + 1) % n][1] - ring[(i + 1) % n][0] * ring[i][1]
               for i in range(n))


def _edges(ring):
    n = len(ring)
    for i in range(n):
        p, q = ring[i], ring[(i + 1) % n]
        du, dz = q[0] - p[0], q[1] - p[1]
        L = math.hypot(du, dz)
        if L < _EPS:
            continue
        yield p, q, p[2], dz / L, -du / L


def inside(ring, u, z) -> bool:
    c = False
    n = len(ring)
    for i in range(n):
        (u1, z1), (u2, z2) = ring[i][:2], ring[(i + 1) % n][:2]
        if (z1 > z) != (z2 > z):
            if u < u1 + (z - z1) * (u2 - u1) / (z2 - z1):
                c = not c
    return c


def seg_dist(u, z, p, q) -> float:
    du, dz = q[0] - p[0], q[1] - p[1]
    L2 = du * du + dz * dz
    t = 0.0 if L2 < _EPS else max(0.0, min(1.0, ((u - p[0]) * du + (z - p[1]) * dz) / L2))
    return math.hypot(u - p[0] - t * du, z - p[1] - t * dz)


def _reqs(ring, req):
    """Each edge's required distance, and each vertex's: at a corner the
    lesser of its two faces' (a re-entrant corner belongs to both)."""
    edges = list(_edges(ring))
    er = [req(c, nu, nz) for _p, _q, c, nu, nz in edges]
    vr = {}
    for k, (p, q, *_r) in enumerate(edges):
        for v in (p[:2], q[:2]):
            key = (round(v[0], 9), round(v[1], 9))
            vr[key] = min(vr.get(key, math.inf), er[k])
    return edges, er, vr


def section_ok(ring, u, z, req, tol=1e-5) -> bool:
    """(u, z) inside `ring` and at least req(cls, nu, nz) off every face, a
    corner's the lesser of its two faces'."""
    if not inside(ring, u, z):
        return False
    edges, er, vr = _reqs(ring, req)
    for (p, q, *_r), r in zip(edges, er):
        du, dz = q[0] - p[0], q[1] - p[1]
        L2 = du * du + dz * dz
        t = ((u - p[0]) * du + (z - p[1]) * dz) / L2
        if 0.0 < t < 1.0 and abs((u - p[0]) * dz - (z - p[1]) * du) / math.sqrt(L2) < r - tol:
            return False
    return all(math.hypot(u - v[0], z - v[1]) >= r - tol for v, r in vr.items())


def _merge(iv):
    out = []
    for a, b in sorted(iv):
        if out and a <= out[-1][1] + _EPS:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _subtract(keep, cut):
    out = []
    for a, b in keep:
        pieces = [(a, b)]
        for c, d in cut:
            nxt = []
            for x, y in pieces:
                if d <= x or c >= y:
                    nxt.append((x, y))
                    continue
                if c > x:
                    nxt.append((x, c))
                if d < y:
                    nxt.append((d, y))
            pieces = nxt
        out += pieces
    return [(a, b) for a, b in out if b - a > _EPS]


def _band_line(p, q, r, at):
    """The open interval of the line z = at nearer than r to the segment
    p-q within its length (the band beside it, square at its ends), or
    None. A point exactly r off is clear."""
    du, dz = q[0] - p[0], q[1] - p[1]
    L = math.hypot(du, dz)
    if L < _EPS or r <= 0:
        return None
    # along the line (u, at): the perpendicular offset is a*u + b, the
    # fraction along the segment c*u + d
    a, b = -dz / L, ((at - p[1]) * du + p[0] * dz) / L
    c, d = du / (L * L), (-p[0] * du + (at - p[1]) * dz) / (L * L)
    lo, hi = -math.inf, math.inf
    for k, m, x0, x1 in ((a, b, -r, r), (c, d, 0.0, 1.0)):
        if abs(k) < 1e-15:
            # parallel: a bar exactly at its cover (to rounding) holds it
            if not x0 + 1e-9 < m < x1 - 1e-9:
                return None
            continue
        e, f = sorted(((x0 - m) / k, (x1 - m) / k))
        lo, hi = max(lo, e), min(hi, f)
    return (lo, hi) if hi > lo else None


def _disc_line(c, r, at):
    dz = at - c[1]
    if r <= 0 or abs(dz) >= r - 1e-9:
        return None
    h = math.sqrt(r * r - dz * dz)
    return c[0] - h, c[0] + h


def spans(ring, at: float, req, horizontal=True) -> list:
    """The intervals of the line z = at (u = at when not horizontal) inside
    `ring` and at least req(cls, nu, nz) off every face, a corner's the
    lesser of its two faces'."""
    flip = (lambda p: p) if horizontal else (lambda p: (p[1], p[0]))
    n = len(ring)
    xs = []
    for i in range(n):
        p, q = flip(ring[i][:2]), flip(ring[(i + 1) % n][:2])
        if (p[1] > at) != (q[1] > at):
            xs.append(p[0] + (at - p[1]) * (q[0] - p[0]) / (q[1] - p[1]))
    xs.sort()
    keep = [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]
    edges, er, vr = _reqs(ring, req)
    cut = []
    for (p, q, *_r), r in zip(edges, er):
        iv = _band_line(flip(p[:2]), flip(q[:2]), r, at)
        if iv:
            cut.append(iv)
    for v, r in vr.items():
        iv = _disc_line(flip(v), r, at)
        if iv:
            cut.append(iv)
    return _subtract(keep, _merge(cut))
