"""road-corridor: the fill meets the courses face to face (G.2).

The fill's top under a course is the course's own bottom: each subgrade
quad between two stations fanned through its corners' centroid, as
StationLoft lofts the course. A quad split on a diagonal instead differs
from the fan wherever the quad twists (a superelevation transition, a
graded curve): by a pyramid of height h = (a_L + b_R - b_L - a_R) / 4 at
the centroid, A h / 3 in volume, shared with the course where it is
positive and left empty where it is negative.
"""
import copy
import uuid

import pytest

from bimforge.author.alignment import Alignment, Profile
from bimforge.author.corridor import earthwork
from bimforge.author.corridor.frame import survey_point
from bimforge.author.corridor.ground import PlaneGround
from bimforge.author.corridor.params import parse
from bimforge.author.corridor.section import resolve
from bimforge.author.project import ProjectContext

pytest.importorskip("manifold3d")

AL = Alignment({"station": 0.0, "northing": 0.0, "easting": 0.0},
               [{"kind": "tangent", "bearing": "N 0-0-0 E", "length": 100.0}], name="T")
PROF = Profile([{"bvc_station": 0.0, "bvc_elev": 100.0, "g_in_pct": 0.0,
                 "g_out_pct": 0.0, "length_ft": 100.0, "evc_station": 100.0,
                 "evc_elev": 100.0}])
#: one 10 ft lane each side at the superelevation's cross slope, 1 ft of AB
SECTION = {
    "components": [{"name": "lane", "kind": "carriageway", "width": 10.0}],
    "courses": [{"name": "AB", "type": "CORE", "thickness": 1.0}],
    "side_slopes": {"cut": {"ratio": 2.0}, "fill": {"ratio": 2.0}}}
#: the left lane falls from -2 % to -3.6 % over the 100 ft bay; the right
#: stays at -2 %. Its subgrade edge (u 10) is at 100 + 10 e - 1: 98.80 at
#: station 0, 98.64 at 100; the crown is at 99 at both. The fill's
#: triangles run from left at a to right at b (earthwork.strip), so
#: h = (98.80 + 99 - 98.64 - 99) / 4 = 0.04 ft
C = parse({"section": SECTION,
           "superelevation": [[0.0, -0.02, -0.02], [100.0, -0.036, -0.02]]},
          0.0, 100.0)
GROUND = PlaneGround(95.0)


def survey(s, u, v):
    return survey_point(AL, PROF, s, u, v)


def sections():
    def dz(s, u, v):
        n, e, z = survey(s, u, v)
        return GROUND.z(n, e) - z
    return resolve(C, 0.0, dz), resolve(C, 100.0, dz)


def _key(p):
    return tuple(round(x, 9) for x in p)


def _under_left_lane(fill):
    """The fill columns over the left lane: u 0 to 10 is x -10 to 0 on a
    line due north (u is to the left, x east)."""
    out = []
    for col in fill:
        x = sum(q[0] for q in col.top) / 3.0
        if -10.0 < x < 0.0:
            out.append(col)
    return out


def test_the_fill_under_a_twisted_quad_is_its_centroid_fan(monkeypatch):
    _cut, fill, _cd, _fd = earthwork.strip("t", *sections(), survey, GROUND.z, None)
    lane = _under_left_lane(fill)
    a_l, a_r = (-10.0, 0.0, 98.8), (0.0, 0.0, 99.0)
    b_l, b_r = (-10.0, 100.0, 98.64), (0.0, 100.0, 99.0)
    # the centroid: x -5, y 50, z (98.8 + 99 + 98.64 + 99) / 4
    m = (-5.0, 50.0, 98.86)
    fan = {frozenset(map(_key, t)) for t in
           ((a_l, a_r, m), (a_r, b_r, m), (b_r, b_l, m), (b_l, a_l, m))}
    assert {frozenset(map(_key, col.top)) for col in lane} == fan
    # A = 10 x 100. The fan holds A x (its corners' mean - 95):
    # 1000 x (98.86 - 95) = 3,860 cf. The diagonal split held
    # A / 6 x (2 a_l + b_l + 2 b_r + a_r) - 95 A = 3,873.333 cf: A h / 3 =
    # 1000 x 0.04 / 3 = 13.333 cf more, the space the course also holds
    assert sum(col.volume_cf for col in lane) == pytest.approx(3860.0, rel=1e-12)
    # the same quad held flat (its diagonal kept, as strip keeps a plane
    # quad's): 3,873.333 cf
    monkeypatch.setattr(earthwork, "_twisted", lambda *_a: False)
    _cut, flat, _cd, _fd = earthwork.strip("t", *sections(), survey, GROUND.z, None)
    diagonal = sum(col.volume_cf for col in _under_left_lane(flat))
    assert diagonal == pytest.approx(1000.0 * (593.24 / 6.0 - 95.0), rel=1e-12)
    assert diagonal - 3860.0 == pytest.approx(1000.0 * 0.04 / 3.0, rel=1e-9)


def test_the_twisted_bay_s_fill_and_course_share_no_volume():
    from bimforge.author.corridor.loft import StationLoft
    from bimforge.author.families.road_corridor import across_crown
    from bimforge.author.manifold_solids import solid_of
    from bimforge.bim.overlap import MIN_CF
    a, b = sections()
    _cut, fill, _cd, _fd = earthwork.strip("t", a, b, survey, GROUND.z, None)
    ring = [across_crown(sec.courses[0, 0, "L"], sec.courses[0, 0, "R"])
            for sec in (a, b)]
    course = solid_of(StationLoft("AB", AL, PROF, None, [0.0, 100.0],
                                  ring).body_solids())
    earth = solid_of([d for m in earthwork.merge("Fill", "fill", fill)
                      for d in m.body_solids()])
    assert (course ^ earth).volume() < MIN_CF


class Ridge:
    """Level ground at 95 with a ridge along the road under the left lane:
    2 ft high at u 2.5 (x -2.5), falling 0.8 ft per ft to nothing at u 0
    and u 5. Its section is 1/2 x 5 x 2 = 5 sf: 500 cf over the bay."""

    def z(self, n, e):
        return 95.0 + max(0.0, 2.0 - abs(e + 2.5) / 1.25)


def _ridge_excess(n):
    """What the subdivided fan over the left lane reads of the ridge short
    of its 500 cf, exactly, in (s, u) (the line is level and straight, so
    plan is (s, u)): the quad s 0 to 100, u 0 to 10, its edges along each
    station cut in n, drawn in n times toward its centroid (50, 5) as strip
    draws them, each strip of quads split as strip splits it. The ground
    under a triangle is its corners' plane, so a triangle holds its area
    times its corners' mean height."""
    from fractions import Fraction as F

    def g(u):
        return max(F(0), 2 - F(4, 5) * abs(u - F(5, 2))) if 0 <= u <= 5 else F(0)
    ring = ([(F(0), F(10) * i / n) for i in range(n + 1)]
            + [(F(100), F(10) * (n - i) / n) for i in range(n + 1)])
    m = (F(50), F(5))
    layers = [[(s + (m[0] - s) * F(j, n), u + (m[1] - u) * F(j, n)) for s, u in ring]
              for j in range(n)]
    tris = []
    for outer, inner in zip(layers, layers[1:]):
        for r in range(len(outer)):
            q = (r + 1) % len(outer)
            tris += [(outer[r], outer[q], inner[q]), (outer[r], inner[q], inner[r])]
    tris += [(p, q, m) for p, q in zip(layers[-1], layers[-1][1:] + layers[-1][:1])]
    held = sum(abs((q[0] - p[0]) * (r[1] - p[1]) - (r[0] - p[0]) * (q[1] - p[1])) / 2
               * (g(p[1]) + g(q[1]) + g(r[1])) / 3 for p, q, r in tris)
    return 500 - held


@pytest.mark.parametrize("pc, excess", [(4, 125 / 6), (8, 5125 / 768)])
def test_a_divided_fan_reads_the_ground_across_its_bay(pc, excess):
    # The bay's fill under the left lane is the fan's 3,860 cf less what of
    # the ridge it reads: 3,360 cf if it read all 500. A bare fan reads the
    # ground at the lane's edges and its centroid only (u 0, 5 and 10, where
    # the ridge is nothing): 3,860 at any per_component. Divided, its
    # points lie on lines u = 5 j / n in the fan's facets along the lane's
    # edges, so for n even the ridge's breaks at u 0, 2.5 and 5 lie on mesh
    # lines there, and it is read exactly; and the ridge is concave between
    # u 0 and 5, so no triangle reads more of it than there is: the fill is
    # never under 3,360. The rest is the facets at each station, where the
    # break at u 2.5 crosses the lines drawn in toward the centroid: the
    # ridge read short by _ridge_excess, 125 / 6 = 20.833 cf at n 4 and
    # 5125 / 768 = 6.673 cf at n 8 (1.745 at 16: about a quarter each time
    # n doubles)
    from bimforge.author.corridor.loft import StationLoft
    from bimforge.author.families.road_corridor import across_crown
    from bimforge.author.manifold_solids import solid_of
    from bimforge.bim.overlap import MIN_CF
    from bimforge.author.tests.test_corridor_earthwork import assert_closed
    from fractions import Fraction
    assert float(_ridge_excess(pc)) == pytest.approx(excess, rel=1e-12)
    assert _ridge_excess(2) == Fraction(125)
    assert _ridge_excess(8) < _ridge_excess(4)      # more division, closer
    ground = Ridge()

    def dz(s, u, v):
        n, e, z = survey(s, u, v)
        return ground.z(n, e) - z
    a, b = resolve(C, 0.0, dz), resolve(C, 100.0, dz)
    _cut, fill, _cd, _fd = earthwork.strip("t", a, b, survey, ground.z, None,
                                           per_component=pc)
    assert_closed(fill)
    lane = sum(col.volume_cf for col in _under_left_lane(fill))
    assert lane == pytest.approx(3360.0 + excess, rel=1e-9)
    # and the fill still meets the course face to face
    ring = [across_crown(sec.courses[0, 0, "L"], sec.courses[0, 0, "R"])
            for sec in (a, b)]
    course = solid_of(StationLoft("AB", AL, PROF, None, [0.0, 100.0],
                                  ring).body_solids())
    earth = solid_of([d for m in earthwork.merge("Fill", "fill", fill)
                      for d in m.body_solids()])
    assert (course ^ earth).volume() < MIN_CF


class OffRidge:
    """Level ground at 95 with a ridge along the road under the left lane
    whose breaks fall on no mesh line: 2 ft high at u 3.7 (x -3.7), falling
    2 / 2.2 ft per ft to nothing at u 1.5 and u 5.9. Its section is
    1/2 x 4.4 x 2 = 4.4 sf: 440 cf over the bay, so the true fill under
    the lane is 3,860 - 440 = 3,420 cf."""

    def z(self, n, e):
        return 95.0 + max(0.0, 2.0 - abs(e + 3.7) / 1.1)


def test_a_divided_fan_converges_on_ground_off_its_mesh():
    # Checked through strip alone, its mesh not restated: per_component 4,
    # 8 and 16 hold 3,413.50, 3,418.31 and 3,420.11 cf (32: 3,420.02).
    # The breaks cut across the triangles, so the interpolated ridge is
    # neither over nor under the true one throughout (16 overshoots by
    # 0.11 cf) and no bound from below holds; but each doubling closes
    # most of the gap: 4.80 cf from 4 to 8, 1.81 from 8 to 16. Read as a
    # second-order error, f16 + (f16 - f8) / 3 = 3,420.72 cf: within the
    # 1 cf asserted (0.23 % of the ridge's 440). The bare fan reads it at
    # the edge points and the centroid only: 3,443.33, 3,433.86, 3,438.60
    # cf, no nearer at 16 than at 4, its estimate 3,440.18
    ground = OffRidge()

    def dz(s, u, v):
        n, e, z = survey(s, u, v)
        return ground.z(n, e) - z
    a, b = resolve(C, 0.0, dz), resolve(C, 100.0, dz)
    f = {}
    for pc in (4, 8, 16):
        _cut, fill, _cd, _fd = earthwork.strip("t", a, b, survey, ground.z, None,
                                               per_component=pc)
        f[pc] = sum(col.volume_cf for col in _under_left_lane(fill))
    assert abs(f[16] - f[8]) < abs(f[8] - f[4])
    assert f[16] + (f[16] - f[8]) / 3.0 == pytest.approx(3420.0, abs=1.0)


# a small corridor with every twist the example has: a right curve on a
# 4 % grade (its quads' inner and outer edges rise alike over different
# lengths), a superelevation run off and back, and a path whose courses
# step at the PC and PT (path_rings), both band ends here
N0, E0 = 1943000.0, 6594000.0


def grade(elev, pct, s0, s1):
    return {"curves": [{"bvc_station": s0, "bvc_elev": elev, "g_in_pct": pct,
                        "g_out_pct": pct, "length_ft": s1 - s0, "evc_station": s1,
                        "evc_elev": round(elev + pct / 100.0 * (s1 - s0), 5)}]}


PARAMS = {
    "alignment": {"name": "ML", "pob": {"station": 1000.0, "northing": N0,
                                        "easting": E0},
                  "run": [{"kind": "tangent", "bearing": "N 0-0-0 E", "length": 100.0},
                          {"kind": "curve", "delta": "11-27-33", "radius": 500.0,
                           "turn": "R", "length": 100.0},
                          {"kind": "tangent", "bearing": "N 11-27-33 E",
                           "length": 200.0}]},
    "profile": grade(300.0, 4.0, 1000.0, 1400.0),
    "ground": {"source": "plane", "elevation": 296.0, "slope_n": 0.04},
    "section": {
        "components": [{"name": "lane", "kind": "carriageway", "width": 12.0},
                       {"name": "shoulder", "kind": "shoulder", "width": 5.0,
                        "slope": -0.05}],
        "courses": [{"name": "HMA", "type": "PAVEMENT", "thickness": 0.4},
                    {"name": "AB", "type": "CORE", "thickness": 1.0}],
        "side_slopes": {"cut": {"ratio": 2.0}, "fill": {"ratio": 2.0},
                        "daylight_limit_ft": 150}},
    "superelevation": [[1000, -0.02, -0.02], [1100, 0.04, -0.04],
                       [1200, 0.04, -0.04], [1300, -0.02, -0.02],
                       [1400, -0.02, -0.02]],
    "stations": {"interval": 25, "band": 100},
    "path": {"side": "R", "separation": [[1000, 10.0]], "width": 12.0,
             "courses": [{"name": "PATH-HMA", "type": "PAVEMENT", "thickness": 0.25},
                         {"name": "PATH-AB", "type": "CORE", "thickness": 0.5}],
             "profile": grade(299.5, 4.0, 1000.0, 1400.0)},
}
CTX = ProjectContext(name="fm", epsg=2226, base_e=E0, base_n=N0, base_h=300.0,
                     guid_ns=uuid.UUID(int=21))


@pytest.fixture(scope="module")
def built():
    import contextlib
    import io

    from bimforge.author.families.road_corridor import build
    with contextlib.redirect_stderr(io.StringIO()):
        return build(copy.deepcopy(PARAMS), CTX)


def test_no_course_shares_volume_with_its_band_s_fill(built):
    from bimforge.author.gate import _model_solid
    from bimforge.bim.overlap import MIN_CF
    m = built
    fills = {e.name.split("STA ")[1]: _model_solid(e) for e in m.elements
             if e.ifc_class == "IfcEarthworksFill"}
    courses = [e for e in m.elements if e.ifc_class == "IfcCourse"]
    assert fills and courses
    shared = {}
    for el in courses:
        band = el.name.split("STA ")[1]
        # a path course cut at a PC or PT lies in the band it starts in
        for tag, fill in fills.items():
            if tag[:8] <= band[:8] < tag[-8:]:
                shared[el.name] = (_model_solid(el) ^ fill).volume()
    assert shared and max(shared.values()) < MIN_CF, {
        n: v for n, v in shared.items() if v >= MIN_CF}


def test_at_the_pc_the_fill_s_top_is_the_path_course_s_one_sided_bottom(built):
    # the path's courses take the PC's ring solved on their own side
    # (path_rings); the band's fill takes the same at its first station
    m = built
    loft = m.element("PATH-AB path STA 11+00.00 to 12+00.00").geometry[0]
    assert loft.stations[0] == pytest.approx(1100.0)
    (u_in, v_in), (u_out, v_out) = loft.rings[0][3], loft.rings[0][2]
    fill = m.element("Fill STA 11+00.00 to 12+00.00")
    at_pc = {}
    for body in fill.geometry:
        for p in body.verts:
            s, u, v = loft._section_coords(*p, margin=5.0)
            if abs(s - 1100.0) < 1e-6:
                at_pc[round(u, 6)] = at_pc.get(round(u, 6), []) + [v]
    for u, v in ((u_in, v_in), (u_out, v_out)):
        assert min(abs(w - v) for w in at_pc[round(u, 6)]) < 1e-9, (u, v, at_pc[round(u, 6)])
