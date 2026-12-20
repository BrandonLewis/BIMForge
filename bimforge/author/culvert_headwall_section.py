"""Caltrans D90 culvert headwall: the headwall PANEL (a Retaining-Wall-Type-1
wall spanning the pipe) with a pipe opening, plus its footing box.

The panel is modelled as elevation (length x design-H) extruded by the Type-1
top thickness T, with the pipe cut as a void in the panel face. A pipe that
crosses the vertical wall square (skew_deg = 0) cuts a circle; at plan skew
angle theta it cuts a true ELLIPSE -- horizontal semi-axis (along the wall
length u) = r / cos(theta), vertical semi-axis = r -- so `elliptical_void`
generalizes the proven pipe_headwall._main_leg circular-void model and
`circular_void` is its skew=0 special case. The panel carries the Type-1 BATTER
on its earth face (-Y), its creek face (+Y) plumb, the same faces as the
wingwalls (#24), and its ends may be mitred into the wingwalls that meet it. A
voided panel carries length + net volume only (the gate's LxWxH invariant
applies to solid prisms only).

D90's Type C wall stands 0.6 Dia over the pipe's invert, below its crown, so
the pipe is not a void in it: `notched=True` cuts the same ellipse down from
the panel's top edge instead (`notch_arc`), a face no void can draw.

A panel carrying the Type 836 barrier carries the barrier's haunch too
(2025 Standard Plans B11-80 / D90 Optional Section C-C: the construction
joint is at the top of the haunch, which is poured with the wall):
`haunch=` thickens its top toward the earth (`HaunchedPanel`): the
thickened top the wings carry (culvert_headwall_wingwall.wall_ring), run
along the panel between its mitred ends.
"""
from __future__ import annotations

import math

from bimforge.author.primitives import (CircleRing, Prism, SectionPrism,
                                        _outward_tris, _signed_volume,
                                        _wound, circle_poly, ear_clip,
                                        keyhole_ring, triangulate_planar_face)

#: A pipe skew approaching 90 deg makes the ellipse's horizontal semi-axis
#: r/cos(theta) diverge (the pipe runs parallel to the wall face -- not a real
#: culvert-headwall condition). Fail loud with a clear message rather than let
#: an enormous semi-axis silently trip the containment guard with a misleading
#: "does not fit" error, or emit a degenerate void.
_MAX_SKEW_DEG = 85.0


def _skew_widen(r: float, skew_deg: float) -> float:
    """Skew-widened horizontal semi-axis r/cos(skew), guarded near 90 deg."""
    if abs(skew_deg) >= _MAX_SKEW_DEG:
        raise ValueError(
            f"skew_deg {skew_deg} too extreme: |skew| must be < {_MAX_SKEW_DEG} "
            "deg (r/cos(skew) diverges as the pipe nears parallel to the wall)")
    return r / math.cos(math.radians(skew_deg))


def elliptical_void(dia: float, skew_deg: float, cu: float, cz: float,
                    n: int = 32) -> list:
    """CCW ellipse for a circular pipe of diameter `dia` cutting the vertical
    wall at plan skew `skew_deg` (0 = square): horizontal semi-axis r/cos(skew)
    along the wall length u, vertical semi-axis r, centred at (cu, cz) in the
    (u = along length, z = height) face."""
    r = dia / 2.0
    a = _skew_widen(r, skew_deg)
    # an equal-area polygon that REMEMBERS its curve (CircleRing): the panel's
    # net volume is the true ellipse's, and IFC/STEP draw the true arc
    ring = circle_poly(r, n)                          # equal-area circle at 0, 0
    out = CircleRing((cu + u * (a / r), cz + v) for u, v in ring)
    out.circle = (cu, cz, r) if abs(a - r) < 1e-12 else (cu, cz, a, r)
    return out


def notch_arc(dia: float, skew_deg: float, cu: float, cz: float,
              top: float, n: int = 64) -> list:
    """The pipe's ellipse (as `elliptical_void` draws it) below a wall top
    `top` that crosses it above its center: (u, z) points from where it meets
    the top on the +u side, down round the invert, to where it meets the top
    on the -u side. `n` chords inscribed in the arc: the notch is part of the
    panel's outline, so the face is measured as drawn (64 chords take a
    5 ft pipe's notch to within 0.1% of the true ellipse's area)."""
    r = dia / 2.0
    a = _skew_widen(r, skew_deg)
    s = (top - cz) / r
    if not 0.0 < s < 1.0:
        raise ValueError(
            f"a wall top at {top:g} ft does not cross the pipe (center "
            f"{cz:g}, r {r:g}) above its center")
    t0 = math.asin(s)
    span = math.pi + 2.0 * t0
    pts = [(cu + a * math.cos(t0 - span * i / n),
            cz + r * math.sin(t0 - span * i / n)) for i in range(n + 1)]
    pts[0], pts[-1] = (pts[0][0], top), (pts[-1][0], top)
    return pts


def _consistent(tris: list) -> list:
    """`tris` wound one way round: each face's rings come wound as they were
    built, so walk the shell from one triangle, turning each neighbour so a
    shared edge runs opposite ways in the two (`_outward_tris` then turns
    the whole shell outward)."""
    by_edge: dict = {}
    for n, (a, b, c) in enumerate(tris):
        for e in ((a, b), (b, c), (c, a)):
            by_edge.setdefault(frozenset(e), []).append(n)
    out = list(tris)
    seen = [False] * len(tris)
    for root in range(len(tris)):
        if seen[root]:
            continue
        seen[root] = True
        stack = [root]
        while stack:
            n = stack.pop()
            a, b, c = out[n]
            for u, v in ((a, b), (b, c), (c, a)):
                for k in by_edge[frozenset((u, v))]:
                    if seen[k]:
                        continue
                    x, y, z = out[k]
                    if (u, v) in ((x, y), (y, z), (z, x)):
                        out[k] = (x, z, y)          # same direction: turn it
                    seen[k] = True
                    stack.append(k)
    return out


class HaunchedPanel:
    """The voided panel with the barrier's haunch on its top: the panel's
    elevation (`length` x `height`, the pipe's ellipse `void` through it)
    between its creek face (y = T, plumb) and its earth face (through
    y = 0 at the top, battered `batter` per ft below), the top thickened
    toward the earth by `haunch` = (ov, haunch_ft, _): `ov` ft wide at the
    top, dropping `haunch_ft` at its edge, its 1:1 soffit running back to
    the earth face. The ends are cut on x = k0*y and x = length + k1*y, as
    SectionPrism's `end_slopes`. One closed solid, measured from its faces.
    """

    def __init__(self, name, length, height, t, batter, void, haunch,
                 end_slopes=(0.0, 0.0), ifc="IfcWall", layer="S-CONC"):
        self.name, self.ifc, self.layer = name, ifc, layer
        self.length, self.height, self.t = float(length), float(height), t
        self.batter = float(batter)
        self.end_slopes = (float(end_slopes[0]), float(end_slopes[1]))
        ov, hn = float(haunch[0]), float(haunch[1])
        self.haunch = (ov, hn)
        self.d_soffit = (ov + hn) / (1.0 + self.batter)
        self.void = void
        z_low = self.height - self.d_soffit
        if not max(p[1] for p in void) < z_low:
            raise ValueError(
                f"{name}: the pipe reaches into the barrier's haunch (its "
                f"soffit meets the earth face at {z_low:g} ft)")
        self._tris_cache = None

    def _x(self, x, y):
        k0, k1 = self.end_slopes
        if x == 0.0:
            return k0 * y
        if x == self.length:
            return self.length + k1 * y
        return x

    def _rings(self):
        """(rings, keyholed): every face as a planar 3D ring, the two
        keyholed faces (near, far) as (ring, its own (x, z) projection)."""
        L, H, T, b = self.length, self.height, self.t, self.batter
        ov, hn = self.haunch
        ds = self.d_soffit
        z_low = H - ds
        hole = _wound(list(self.void), ccw=False)

        def face(outer, y_of):
            merged = keyhole_ring(outer, [hole])
            ring = [(self._x(x, y_of(z)), y_of(z), z) for x, z in merged]
            return ring, [(p[0], p[2]) for p in ring]

        far = face([(0.0, 0.0), (L, 0.0), (L, H), (0.0, H)], lambda z: T)
        near = face([(0.0, 0.0), (L, 0.0), (L, z_low), (0.0, z_low)],
                    lambda z: -b * (H - z))
        # the section round the ends, creek base to creek top the long way
        sect = [(T, 0.0), (-b * H, 0.0), (-b * ds, z_low), (-ov, H - hn),
                (-ov, H), (T, H)]
        rings = [[(self._x(0.0, y), y, z) for y, z in sect],
                 [(self._x(L, y), y, z) for y, z in sect]]
        for (y0, z0), (y1, z1) in zip(sect, sect[1:] + sect[:1]):
            if y0 == T and y1 == T:
                continue                        # the creek face: `far`
            if (y0, z0) == (-b * H, 0.0):
                continue                        # the earth face: `near`
            rings.append([(self._x(0.0, y0), y0, z0), (self._x(L, y0), y0, z0),
                          (self._x(L, y1), y1, z1), (self._x(0.0, y1), y1, z1)])
        walls = []
        for (x0, z0), (x1, z1) in zip(hole, hole[1:] + hole[:1]):
            yn0, yn1 = -b * (H - z0), -b * (H - z1)
            walls.append([(x0, yn0, z0), (x1, yn1, z1), (x1, T, z1),
                          (x0, T, z0)])
        return rings + walls, [near, far]

    def _mesh(self):
        if self._tris_cache is None:
            rings, keyholed = self._rings()
            verts, index, tris = [], {}, []

            def vid(p):
                k = (round(p[0], 9), round(p[1], 9), round(p[2], 9))
                if k not in index:
                    index[k] = len(verts)
                    verts.append(tuple(float(c) for c in p))
                return index[k]

            for ring in rings:
                for i0, i1, i2 in triangulate_planar_face(ring):
                    tris.append((vid(ring[i0]), vid(ring[i1]), vid(ring[i2])))
            for ring, flat in keyholed:
                for i0, i1, i2 in ear_clip(flat):
                    tris.append((vid(ring[i0]), vid(ring[i1]), vid(ring[i2])))
            tris = _consistent(tris)
            self._tris_cache = (verts, _outward_tris(verts, tris))
        return self._tris_cache

    @property
    def volume_cf(self) -> float:
        verts, tris = self._mesh()
        return abs(_signed_volume([(verts[a], verts[b], verts[c])
                                   for a, b, c in tris]))

    def body_solids(self) -> list[dict]:
        verts, tris = self._mesh()
        L, T = self.length, self.t
        ye = -max(self.haunch[0], self.batter * self.height)
        plan = [(self._x(0.0, ye), ye), (self._x(L, ye), ye),
                (self._x(L, T), T), (self._x(0.0, T), T)]
        return [{"kind": "mesh", "units": "ft", "verts": list(verts),
                 "tris": list(tris), "plan": [plan]}]


def headwall_stem(name: str, wall, length: float, pipe: dict,
                  skew_deg: float = 0.0,
                  end_slopes: tuple = (0.0, 0.0),
                  height: float | None = None,
                  notched: bool = False,
                  haunch=None) -> SectionPrism | HaunchedPanel:
    """Headwall panel: length x `height` elevation (top of footing to top of
    wall: design H plus the parapet; `wall.H` when not given), thickness T
    at the top battering
    by `wall.batter` toward the earth (-Y) with the creek face (y = T) plumb,
    elliptical pipe void widened by plan skew (skew_deg = 0 -> circular void).

    `end_slopes = (k0, k1)`: the ends cut on the vertical planes
    x = k0*y and x = length + k1*y (the mitres the wingwalls close on), as
    `SectionPrism` takes them.

    `notched`: the panel's top crosses the pipe above its center (D90's
    Type C wall), so the ellipse is cut down from the top edge, not voided;
    the pipe must still clear the ends and sit above the footing (a pipe
    whose outside touches the footing would close the notch on the panel's
    bottom edge, an outline touching itself).

    `haunch` (culvert_headwall_wingwall.rail_haunch): the barrier's haunch
    on the panel's top, a `HaunchedPanel`."""
    H, T = (wall.H if height is None else float(height)), wall.T
    dia = float(pipe["dia_ft"])
    r = dia / 2.0
    a = _skew_widen(r, skew_deg)
    cu = float(pipe["center_ft"])
    cz = float(pipe.get("center_z_ft", r + 0.5))   # invert ~6in up
    # Full containment of the PLACED void: SectionPrism.area_sf subtracts the
    # whole ellipse regardless of where it lands, so a pipe poking through the
    # panel top/side/end would silently under-report net volume. Guard the
    # actual position, not just dia vs H (using the skew-widened semi-axis a
    # along u, and the unwidened r along z).
    # ... and a mitred end trims the creek face back by k*T: the void has to
    # clear the panel where it is shortest
    lo = max(0.0, end_slopes[0] * T)
    hi = length + min(0.0, end_slopes[1] * T)
    if notched:
        if not (lo + a <= cu <= hi - a and r < cz < H < cz + r):
            raise ValueError(
                f"pipe (dia {dia}, center u={cu}, z={cz}, skew {skew_deg}) "
                f"does not sit in a notch of the {length} x {H} ft headwall "
                f"panel: it must clear the ends and the footing, the top "
                f"crossing it above its center")
        face = [(0.0, 0.0), (length, 0.0), (length, H),
                *notch_arc(dia, skew_deg, cu, cz, H), (0.0, H)]
        return SectionPrism(name, face, T, y0=0.0,
                            ifc="IfcWall", layer="S-CONC",
                            batter=float(getattr(wall, "batter", 0.0) or 0.0),
                            end_slopes=end_slopes)
    if not (lo + a <= cu <= hi - a and r <= cz <= H - r):
        raise ValueError(
            f"pipe (dia {dia}, center u={cu}, z={cz}, skew {skew_deg}) "
            f"does not fit inside the {length} x {H} ft headwall panel")
    face = [(0.0, 0.0), (length, 0.0), (length, H), (0.0, H)]
    void = elliptical_void(dia, skew_deg, cu, cz)
    if haunch is not None:
        return HaunchedPanel(name, length, H, T,
                             float(getattr(wall, "batter", 0.0) or 0.0), void,
                             haunch, end_slopes=end_slopes)
    return SectionPrism(name, face, T, y0=0.0, voids=[void],
                        ifc="IfcWall", layer="S-CONC",
                        batter=float(getattr(wall, "batter", 0.0) or 0.0),
                        end_slopes=end_slopes)


def headwall_footing(name: str, wall, length: float) -> Prism:
    """Footing box under the panel: length x W x F."""
    W, F = wall.W, wall.F
    return Prism(name, [(0.0, 0.0), (length, 0.0), (length, W), (0.0, W)],
                 z_bot=-F, z_top=0.0, dims_ft=(length, W),
                 ifc="IfcFooting", layer="S-CONC")
