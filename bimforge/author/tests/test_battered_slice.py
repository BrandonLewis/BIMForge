"""BatteredSlice: a wall stem slice with a plumb front and a leaning back."""
import math

import pytest

from bimforge.author.primitives import BatteredSlice, exact_of


def _slice(side=1.0, length=8.0, t_top=1.0, t_base=1.5, h=10.0, bearing=0.0):
    """A straight slice running at `bearing` (degrees from +x), its back
    `side` (+1 left of the run, -1 right)."""
    c, s = math.cos(math.radians(bearing)), math.sin(math.radians(bearing))
    run, across = (c, s), (-s * side, c * side)

    def at(along, off):
        return (3.0 + along * run[0] + off * across[0],
                4.0 + along * run[1] + off * across[1])
    return BatteredSlice(
        "stem", [at(0, 0), at(length, 0)], [at(0, t_top), at(length, t_top)],
        [at(0, t_base), at(length, t_base)], 2.0, 2.0 + h,
        dims_ft=(length, (t_top + t_base) / 2.0))


@pytest.mark.parametrize("side", [1.0, -1.0])
@pytest.mark.parametrize("bearing", [0.0, 37.5, 90.0, 232.0])
def test_volume_is_the_trapezoid_and_the_mean_section(side, bearing):
    p = _slice(side=side, bearing=bearing)
    assert p.volume_cf == pytest.approx(8.0 * 1.25 * 10.0)
    assert p.area_sf == pytest.approx(8.0 * 1.25)
    assert p.perimeter_ft == pytest.approx(2 * (8.0 + 1.25))
    assert p.height_ft == pytest.approx(10.0)
    assert p.area_sf * p.height_ft == pytest.approx(p.volume_cf)


@pytest.mark.parametrize("side", [1.0, -1.0])
def test_the_mesh_is_closed_outward_and_tapers(side):
    d = _slice(side=side, bearing=20.0).body_solids()[0]
    v, tris = d["verts"], d["tris"]
    assert len(v) == 8
    edges = {}
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            edges[e] = edges.get(e, 0) + 1
    # closed and consistently wound: every directed edge once, its twin once
    assert all(n == 1 and edges.get((b, a)) == 1 for (a, b), n in edges.items())
    vol = sum(
        (v[a][0] * (v[b][1] * v[c][2] - v[b][2] * v[c][1])
         - v[a][1] * (v[b][0] * v[c][2] - v[b][2] * v[c][0])
         + v[a][2] * (v[b][0] * v[c][1] - v[b][1] * v[c][0])) / 6.0
        for a, b, c in tris)
    assert vol == pytest.approx(100.0)            # outward: positive
    base = [p for p in v if p[2] == pytest.approx(2.0)]
    top = [p for p in v if p[2] == pytest.approx(12.0)]
    width = lambda ring: max(math.dist(p[:2], q[:2]) for p in ring for q in ring)
    assert width(base) == pytest.approx(math.hypot(8.0, 1.5))
    assert width(top) == pytest.approx(math.hypot(8.0, 1.0))
    # the plan drawn is the footprint at the base
    assert [c for pt in sorted(d["plan"][0]) for c in pt] == pytest.approx(
        [c for pt in sorted(p[:2] for p in base) for c in pt])


@pytest.mark.parametrize("side", [1.0, -1.0])
def test_a_straight_slice_is_one_extrusion_of_its_end_section(side):
    d = _slice(side=side, bearing=37.5).body_solids()[0]
    ex = exact_of(d)
    assert ex is not None and ex["kind"] == "extrusion"
    assert [c for pt in ex["profile"] for c in pt] == pytest.approx(
        [0.0, 0.0, 1.5, 0.0, 1.0, 10.0, 0.0, 10.0])
    assert math.hypot(*ex["dir"]) == pytest.approx(8.0)
    assert ex["dir"][2] == 0.0
    # the section plane is plumb and square to the run
    x, y = ex["plane"]["x"], ex["plane"]["y"]
    assert y == (0.0, 0.0, 1.0)
    assert sum(a * b for a, b in zip(x, ex["dir"])) == pytest.approx(0.0, abs=1e-9)


def test_a_slice_on_a_curve_is_a_mesh_with_no_extrusion():
    """Radial ends are not parallel: nothing is swept, the faces are written."""
    r0 = 200.0

    def at(theta, off):
        r = r0 + off
        return (r * math.cos(theta), r * math.sin(theta))
    a, b = 0.0, 8.0 / r0
    p = BatteredSlice("stem", [at(a, 0), at(b, 0)], [at(a, 1.0), at(b, 1.0)],
                      [at(a, 1.5), at(b, 1.5)], 0.0, 10.0)
    d = p.body_solids()[0]
    assert "exact" not in d and exact_of(d) is None
    assert p.area_sf * p.height_ft == pytest.approx(p.volume_cf)
    # chords, not arcs: a little under the arc's 8 ft at the mean radius
    assert p.volume_cf == pytest.approx(8.0 * (r0 + 0.625) / r0 * 1.25 * 10.0,
                                        rel=1e-3)


def test_what_is_not_a_slice_is_refused():
    good = dict(front=[(0, 0), (8, 0)], back_top=[(0, 1), (8, 1)],
                back_base=[(0, 1.5), (8, 1.5)], z_bot=0.0, z_top=10.0)
    BatteredSlice("ok", **good)
    with pytest.raises(ValueError, match="not above"):
        BatteredSlice("flat", **{**good, "z_top": 0.0})
    with pytest.raises(ValueError, match="two plan points"):
        BatteredSlice("short", **{**good, "front": [(0, 0)]})
    with pytest.raises(ValueError, match="no thickness"):
        BatteredSlice("thin", **{**good, "back_top": [(0, 0), (8, 1)]})
    with pytest.raises(ValueError, match="not on the side"):
        BatteredSlice("folded", **{**good, "back_base": [(0, -1.5), (8, 1.5)]})
