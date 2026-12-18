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


def test_the_fill_under_a_twisted_quad_is_its_centroid_fan():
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
    diagonal = 1000.0 * ((2 * 98.8 + 98.64 + 2 * 99.0 + 99.0) / 6.0 - 95.0)
    assert diagonal - 3860.0 == pytest.approx(1000.0 * 0.04 / 3.0, rel=1e-12)


def test_the_twisted_bay_s_fill_and_course_share_no_volume():
    from bimforge.author.corridor.loft import StationLoft
    from bimforge.author.families.road_corridor import across_crown
    from bimforge.author.lifts import solid_of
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
