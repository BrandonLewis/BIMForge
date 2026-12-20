import math
import pytest
from bimforge.author.barrier_section import BarrierSection
from bimforge.author.culvert_headwall_wingwall import (
    Seat, flared_wingwall, rail_barrier, rail_haunch, wall_ring)

# a representative Type-836-like explicit profile (x transverse, z up, z=0 base;
# traffic-side base corner at max-x). Values in feet.
TABLE = {"barriers": {"836": {"shape": "single_slope", "variants": {"3.0": {
    "profile": [[0.0, 0.0], [0.0, 1.8333], [-0.3333, 1.9167], [-0.3333, 2.8958],
                [-0.2292, 3.0], [0.8542, 3.0], [0.9507, 2.9177], [1.4167, 0.0]],
    "concrete_cf_per_lf": 3.9}}}}}


def _sec():
    return BarrierSection("836", "3.0", TABLE)


def test_flared_wingwall_tapers_and_volume():
    # a plate from the headwall end, splayed 30 deg, 8 ft long, tapering from
    # h_near=6 to h_far=1, thickness 1
    w = flared_wingwall("WW L", x0=0.0, y0=0.0, angle_deg=30.0, length=8.0,
                        h_near=6.0, h_far=1.0, t=1.0, z_base=0.0)
    # per-vertex tapered top: volume = mean height * length * thickness
    assert w.volume_cf == pytest.approx((6.0 + 1.0) / 2.0 * 8.0 * 1.0, rel=1e-6)
    # the top actually tapers (shape assertion)
    assert max(w.top_z) - min(w.top_z) == pytest.approx(5.0)


def _rail_lol():
    a = math.radians(30.0); wl = 8.0; L = 10.0
    lf = (-math.cos(a) * wl, math.sin(a) * wl)
    rf = (L + math.cos(a) * wl, math.sin(a) * wl)
    lol = [lf, (0.0, 0.0), (L, 0.0), rf]
    top = sorted([(lf[0], 1.0), (0.0, 6.0), (L, 6.0), (rf[0], 1.0)])
    return lol, top


def test_rail_is_continuous_across_wings_and_headwall():
    lol, top = _rail_lol()
    bar = rail_barrier("r", lol, top, _sec(), key_index=0, side_sign=1.0, seat=1.0)
    assert bar.volume_cf > 0
    xs = [p[0] for p in bar.base]
    assert min(xs) < -1.0 and max(xs) > 10.0 + 1.0        # spans both free ends


def test_rail_base_rides_the_wall_top_profile():
    lol, top = _rail_lol()
    bar = rail_barrier("r", lol, top, _sec(), key_index=0, side_sign=1.0, seat=1.0)
    zs = [v[2] for sol in bar.body_solids() for v in sol["verts"]]
    assert max(zs) == pytest.approx(6.0 + 3.0, abs=1e-6)  # top at the headwall corners
    assert min(zs) == pytest.approx(1.0, abs=1e-6)        # base at the free ends (no haunch)


def test_rail_battered_face_lays_to_the_normal_side():
    # side_sign=+1 -> right-of-travel normal is -Y on the +x headwall run, so the
    # battered (max-x) face lands on -Y (earth) and the plumb back on +Y (channel).
    lol = [(0.0, 0.0), (10.0, 0.0)]
    top = [(0.0, 6.0), (10.0, 6.0)]
    bar = rail_barrier("r", lol, top, _sec(), key_index=0, side_sign=1.0, seat=0.0)
    ys = [v[1] for sol in bar.body_solids() for v in sol["verts"]]
    assert min(ys) < -1e-6                                 # body reaches the -Y (earth) side


def _yz_area(ring):
    """Shoelace area of a ring lying in a plane x = const, in (y, z)."""
    return abs(sum(a[1] * b[2] - b[1] * a[2]
                   for a, b in zip(ring, ring[1:] + ring[:1]))) / 2.0


def test_the_haunch_is_the_walls_not_the_rails():
    """2025 Standard Plans B11-80 / D90: the rail's construction joint is at
    the top of the haunch, so the rail stands on the wall's top and the
    haunch (1'-0" drop, 1:1 soffit back to the wall) is the wall's: the rail
    seated 1 ft off the line of layout overhangs the earth face by
    1.4167 + 0.3333 - 1.0 = 0.75 ft, its backface base 0.6667 ft in front."""
    lol, top = _rail_lol()
    rail = rail_barrier("r", lol, top, _sec(), seat=1.0)
    zs = [v[2] for sol in rail.body_solids() for v in sol["verts"]]
    assert min(zs) == pytest.approx(1.0, abs=1e-9)        # the joint at h_far
    ov, hn, o_back = rail_haunch(_sec(), 1.0, 1.0)
    assert (ov, hn, o_back) == pytest.approx((0.75, 1.0, -0.6667), abs=1e-9)
    # a 7 ft wall, 1 ft thick, plumb (batter 0): its section is 7 sf plus
    # the haunch, int_0^0.75 (1.75 - o) do = 1.03125 sf
    seat = Seat((0.0, 0.0), (0.0, -1.0), 7.0, 0.0)
    ring = wall_ring("w", seat, 1.0, 0.0, (ov, hn, o_back))
    assert _yz_area(ring) == pytest.approx(7.0 + 1.03125, abs=1e-12)
    assert min(p[1] for p in ring) == pytest.approx(-0.75)   # toward the earth
    # a 1 ft wall is thickened down to its base: 1 + 0.75 x 1 sf, and the ring
    # keeps its point count (the clipped points stand on the base)
    low = wall_ring("w", seat._replace(z_top=1.0), 1.0, 0.0, (ov, hn, o_back))
    assert len(low) == len(ring)
    assert _yz_area(low) == pytest.approx(1.0 + 0.75, abs=1e-12)
