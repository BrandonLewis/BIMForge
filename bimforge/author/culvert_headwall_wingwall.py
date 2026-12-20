"""Caltrans D90 flared wingwalls (Types A/B/C) + the Type C Type-836 barrier.

A wingwall is a thin plate that leaves the headwall end at a splay angle and
runs `length` ft, its top tapering from `h_near` (full, at the headwall) to
`h_far` at the free end -- a per-vertex-`top_z` Prism so the solid reaches full
height at its high end and daylights at its low one (the headwall_926
mean-height-box lesson: right volume AND right shape). Type A/B/C differ only
in parameters (splay/length/height), carried in the catalog. D90 Note 2's
optional Type 836 barrier on a Type B wall is ONE continuous rail swept along
the wingwall tops AND across the headwall.

The barrier starts at its construction joint. 2025 Standard Plans B11-80
(the Type 836 section, Section A-A) and D90 (Optional Section C-C, "Barrier
parapet") draw that joint at finished grade, at the TOP of the haunch: the
1'-0" drop and its 1:1 soffit are poured with the wall and belong to it. So
the rail is the Type 836 section above the joint only, and the haunch is a
thickened top on the wall under it (`rail_haunch`, `wall_ring`).

The walls stand on sections the footing gives them (`Seat`): the same
vertical planes, the same top-of-footing z, so a wall's base lies on the
footing's top and the rail's base on the wall's top. Where a bay of the
footing's top is twisted (a level section on the corner's mitre against
one square to the leg, at another height), it is two triangles whose
crease runs across the wall; `cut_bay` stands a section of the wall (and of
the rail on it) on that crease, so the base folds with the footing's top.

Dimensional validation (length/t/w/h > 0) is the CALLER's responsibility: the
underlying `Prism` does not guard these, and the family supplies already-
validated catalog params -- so the deferral is intentional, not an oversight.
"""
from __future__ import annotations

import math
from typing import NamedTuple

from bimforge.author.primitives import (
    Prism, loft_faces, face_volume, clean_ring, _outward_tris,
    outward_normals, mitre_offset, profile_at, triangulate_planar_face)

#: tolerance for points the footing, walls and rail compute in common, ft
_EPS = 1e-9


def flared_wingwall(name: str, x0: float, y0: float, angle_deg: float,
                    length: float, h_near: float, h_far: float, t: float,
                    z_base: float) -> Prism:
    """Tapered wingwall plate from (x0, y0) at `angle_deg` from the wall line,
    top tapering h_near -> h_far over `length`.

    Thickness `t` is offset to the +90-deg-CCW side of the run direction. The
    caller (family) chooses `angle_deg`/side so that side lands inboard (toward
    the footing/fill); this helper does not decide handedness.
    """
    a = math.radians(angle_deg)
    dx, dy = math.cos(a) * length, math.sin(a) * length
    nx, ny = -math.sin(a), math.cos(a)                 # +90-deg-CCW of the run direction
    p0 = (x0, y0)
    p1 = (x0 + dx, y0 + dy)
    quad = [p0, p1, (p1[0] + nx * t, p1[1] + ny * t),
            (p0[0] + nx * t, p0[1] + ny * t)]
    return Prism(name, quad, z_bot=z_base,
                 top_z=[z_base + h_near, z_base + h_far,
                        z_base + h_far, z_base + h_near],
                 dims_ft=(length, t), ifc="IfcWall", layer="S-CONC")


class _BarrierSolid:
    """A constant barrier section lofted between two 3D end sections (the
    headwall-corner end and the free end). The section is vertical and sheared
    along z to ride the sloping wingwall top, so volume_cf == section area x
    plan length. Mirrors BatteredWall's loft/mesh tail so the declared volume
    IS the emitted-mesh volume."""

    def __init__(self, name, sections, ifc="IfcWall", layer="S-CONC"):
        self.name, self._sections = name, sections
        self.ifc, self.layer = ifc, layer
        self.base = ([(x, y) for (x, y, _z) in sections[0]]
                     + [(x, y) for (x, y, _z) in reversed(sections[-1])])

    @property
    def volume_cf(self):
        return face_volume(loft_faces(self._sections))

    def body_solids(self):
        verts, index, tris = [], {}, []

        def vid(p):
            if p not in index:
                index[p] = len(verts)
                verts.append(tuple(float(c) for c in p))
            return index[p]

        for ring in loft_faces(self._sections):
            r = clean_ring(ring)
            if len(r) < 3:
                continue
            # Ear-clip every face in its own plane: a fan from r[0] is only
            # valid for a convex ring, and the transcribed Type 836 section is
            # re-entrant, so the two full-ring end caps would fan into an
            # inside-out, non-manifold shell (#253). Side faces are triangles,
            # for which this returns the single triangle unchanged.
            for i0, i1, i2 in triangulate_planar_face(r):
                tris.append((vid(r[i0]), vid(r[i1]), vid(r[i2])))
        return [{"kind": "mesh", "units": "ft",
                 "verts": verts, "tris": _outward_tris(verts, tris),
                 "plan": [self.base]}]


class Seat(NamedTuple):
    """Where a wall section stands: `v` its plan point on the line of layout
    (the earth face's top), `m` the plan offset toward the earth per ft of
    offset (a unit normal, or a corner's mitre, 1/cos(theta/2) long), `z_top`
    the top of wall and `z_base` the top of footing under it."""
    v: tuple
    m: tuple
    z_top: float
    z_base: float

    def at(self, o: float, z: float) -> tuple:
        """The point `o` ft toward the earth off the line of layout (o < 0
        toward the channel), at elevation `z`."""
        return (self.v[0] + self.m[0] * o, self.v[1] + self.m[1] * o, z)


def rail_haunch(section, seat: float, haunch_ft: float):
    """The wall's share of the barrier, from its section (B11-80, Section
    A-A): (`ov`, `haunch_ft`, `o_back`). `ov` is how far the rail's traffic
    face base stands past the line of layout toward the earth, so how wide
    the thickened top is; `haunch_ft` its 1'-0" drop there, whose 1:1 soffit
    then runs back to the wall's earth face; `o_back` the offset of the
    rail's recessed backface base, where its joint starts. The rail's
    channel-most point (Type 836's thickened upper backface) is placed
    `seat` ft off the line of layout, on the wall's creek face. None when
    the rail does not overhang the earth face (no haunch to carry)."""
    tmin = min(t for t, _z in section.outline)
    base = [t for t, z in section.outline if abs(z) < _EPS]
    ov = max(base) - tmin - seat
    o_back = min(base) - tmin - seat
    if not (haunch_ft > 0 and ov > _EPS):
        return None
    return ov, float(haunch_ft), o_back


def wall_ring(name, seat: Seat, t_top: float, batter: float, haunch=None):
    """One section of a battered wall standing on `seat`: its creek face
    plumb `t_top` ft off the line of layout toward the channel, its earth
    face through the line of layout at the top and battered `batter` ft per
    ft of height below it. Ring [creek base, earth base, earth top, creek
    top], `BatteredWall`'s order.

    With `haunch` (`rail_haunch`) the top is thickened under the barrier:
    [creek base, earth base, soffit at the earth face, haunch bottom,
    haunch top, rail backface base, creek top]. The soffit meets the earth
    face (ov + haunch) / (1 + batter) below the top; a wall too low for
    that is thickened down to its base, the points below it standing on
    the base (duplicates the loft drops), so every section keeps one count.
    The top runs from the haunch to the creek face, the way the rail's base
    runs from its traffic face to its backface, so the loft splits the two
    faces on the same diagonal and the joint is one face."""
    h = seat.z_top - seat.z_base
    if h < 0:
        raise ValueError(f"{name}: top of wall below its base at "
                         f"{seat.v[0]:g}, {seat.v[1]:g}")
    if t_top + h * batter <= 0:
        raise ValueError(f"{name}: base thickness {t_top + h * batter:g} ft "
                         f"<= 0 (t_top {t_top:g} + H {h:g} x batter "
                         f"{batter:g} inverts the section)")
    zt, zb = seat.z_top, seat.z_base
    if haunch is None:
        return [seat.at(-t_top, zb), seat.at(h * batter, zb),
                seat.at(0.0, zt), seat.at(-t_top, zt)]
    ov, hn, o_back = haunch
    d_soffit = (ov + hn) / (1.0 + batter)
    # (offset, depth below the top) down the earth side, clipped at the base
    down = [(ov, 0.0), (ov, hn), (batter * d_soffit, d_soffit),
            (batter * h, h)]
    kept = [down[0]]
    for (o0, d0), (o1, d1) in zip(down, down[1:]):
        if d1 < h - _EPS:
            kept.append((o1, d1))
            continue
        f = (h - d0) / (d1 - d0) if d1 > d0 else 1.0
        kept.append((o0 + (o1 - o0) * f, h))
        break
    kept += [kept[-1]] * (len(down) - len(kept))
    return ([seat.at(-t_top, zb)]
            + [seat.at(o, zt - d) for o, d in reversed(kept)]
            + [seat.at(o_back, zt), seat.at(-t_top, zt)])


def cut_bay(ring_a, ring_b, p, q, base=None):
    """The ring where the vertical plane through plan points `p`, `q` cuts
    the bay of a loft from `ring_a` to `ring_b`: each pair of corresponding
    points is joined by a straight line, and the plane cuts it once.

    `base` = (z_a, z_b, z_of): the points standing on the base in both
    rings (at z_a and z_b) take z_of(x, y) instead, the z of the crease the
    plane runs along -- the wall's base folds there with the footing's
    top."""
    dx, dy = q[0] - p[0], q[1] - p[1]

    def side(pt):
        return dx * (pt[1] - p[1]) - dy * (pt[0] - p[0])

    out = []
    for a, b in zip(ring_a, ring_b):
        fa, fb = side(a), side(b)
        if abs(fa - fb) < 1e-15:
            raise ValueError("cut_bay: a loft line runs along the cut")
        lam = fa / (fa - fb)
        if not -_EPS <= lam <= 1.0 + _EPS:
            raise ValueError(f"cut_bay: the cut misses the bay "
                             f"(lambda {lam:.4f})")
        pt = tuple(a[k] + (b[k] - a[k]) * lam for k in range(3))
        if (base is not None and abs(a[2] - base[0]) < _EPS
                and abs(b[2] - base[1]) < _EPS):
            pt = (pt[0], pt[1], base[2](pt[0], pt[1]))
        out.append(pt)
    return out


def _with_cuts(rings, cuts, on_base):
    """`rings` with a ring stood in each bay `cuts` names, {bay: (p, q,
    z_of)} (FootingRun.crease); `on_base`: the points on the base (at the
    first point's z, the creek base, in both rings) follow the crease."""
    out = list(rings)
    for k in sorted(cuts, reverse=True):
        p, q, z_of = cuts[k]
        a, b = rings[k], rings[k + 1]
        out.insert(k + 1, cut_bay(a, b, p, q,
                                  (a[0][2], b[0][2], z_of) if on_base
                                  else None))
    return out


class WingStem(_BarrierSolid):
    """A wing's stem lofted through `wall_ring` sections: `lol` its creek
    face line (BatteredWall's convention), `batter` its earth face's."""

    def __init__(self, name, sections, lol, batter, ifc="IfcWall",
                 layer="S-CONC"):
        super().__init__(name, sections, ifc=ifc, layer=layer)
        self.lol, self.batter = [tuple(p) for p in lol], batter
        self.base = ([(sc[0][0], sc[0][1]) for sc in sections]
                     + [(sc[1][0], sc[1][1]) for sc in reversed(sections)])


def wing_stem(name, seats, t_top, batter, haunch=None, cuts=None):
    """A wing on its `seats` (one `wall_ring` each, in the run's order),
    its base folded on each of the footing's `cuts` ({bay: crease})."""
    rings = _with_cuts([wall_ring(name, st, t_top, batter, haunch)
                        for st in seats], cuts or {}, on_base=True)
    return WingStem(name, rings, lol=[rings[0][0][:2], rings[-1][0][:2]],
                    batter=batter)


def barrier_rail(name, seats, section, seat, cuts=None):
    """The Type 836 rail on the walls' `seats`, from the joint up, cut on
    the same creases as the walls under it so its base and their top are one
    face."""
    return _BarrierSolid(name, _with_cuts(rail_sections(seats, section, seat),
                                          cuts or {}, on_base=False))


def rail_sections(seats, section, seat: float):
    """The rail's section on each wall section's seat: the Type 836 outline
    (transverse t, z up from its joint) with its channel-most point `seat`
    ft off the line of layout toward the channel, its base on the top of
    wall. The battered traffic face points to the earth/roadway side."""
    tmin = min(t for t, _z in section.outline)
    return [[st.at((t - tmin) - seat, st.z_top + z)
             for t, z in section.outline] for st in seats]


def rail_barrier(name, lol, top_profile, section, *, key_index=0,
                 side_sign=1.0, seat=0.0):
    """One CONTINUOUS Type 836 rail swept along the plan polyline `lol`
    (left wingwall -> across the headwall -> right wingwall), mitred at the
    interior corners like the footing, its base (the construction joint)
    riding `top_profile` (the wall-top elevation, piecewise-linear, keyed on
    the plan coordinate `key_index`: 0=x, 1=y).

    The section's transverse x runs from the plumb BACK face (min x, the
    channel/water side) to the battered TRAFFIC face base (max x). The body is
    laid toward `side_sign` * the run's outward normal so the battered face
    points to the EARTH/roadway side; the plumb back is seated `seat` ft off the
    LOL toward the channel side (so the barrier rides on top of the wall). The
    haunch under it is the wall's (`rail_haunch`)."""
    normals = outward_normals(lol, side_sign)
    # Seat datum = the section's CHANNEL-MOST point (min transverse x). For
    # Type 836 that is the thickened upper backface, which `seat` places on the
    # wall's channel face; the recessed lower backface then sits a few inches
    # inboard (the sheet's back reveal). This is intentional -- NOT the base
    # backface -- and matches the reviewed placement (earth-side overhang ~0.75
    # ft past the wall's earth face, the haunch under it).
    seats = []
    for i, (px, py) in enumerate(lol):
        if i == 0:
            m = normals[0]
        elif i == len(lol) - 1:
            m = normals[-1]
        else:
            m = mitre_offset(normals[i - 1], normals[i])
        be = profile_at(top_profile, (px, py)[key_index])
        seats.append(Seat((px, py), m, be, be))
    return _BarrierSolid(name, rail_sections(seats, section, seat))
