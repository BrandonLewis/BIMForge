"""bimforge.bim.alignment_station: a vertical shorter than its horizontal (#265).

IFC 4.3 lets a vertical end before its horizontal: its segments need only
join end to start, and the gradient curve is parametrized by its BaseCurve
(buildingSMART's ALB / ALS rules compare no extents). An agency profile
often covers part of a line. The alignment still runs the horizontal's whole
length: plan points, stations and offsets there come from the horizontal,
and only the height is missing.

Worked by hand on a feet file: a 200 ft tangent heading +x from (100, 0),
then a quarter circle of R 100 ft turning left, centre (300, 100); the
vertical rises at 2 % from elevation 10 over the first 150 ft only.
"""
from __future__ import annotations

import math

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.api  # noqa: E402
import ifcopenshell.api.alignment as api  # noqa: E402

from bimforge.bim.alignment_station import AlignmentStationer  # noqa: E402
from bimforge.bim.tests.test_alignment_station import _feet_file  # noqa: E402

FT = 0.3048
ARC = math.pi * 50.0                       # a quarter of R 100 ft


def _horizontal(f, ia):
    lay = api.get_horizontal_layout(ia)
    api.create_layout_segment(f, lay, f.create_entity(
        "IfcAlignmentHorizontalSegment", StartPoint=f.create_entity(
            "IfcCartesianPoint", Coordinates=(100.0, 0.0)),
        StartDirection=0.0, StartRadiusOfCurvature=0.0, EndRadiusOfCurvature=0.0,
        SegmentLength=200.0, PredefinedType="LINE"))
    api.create_layout_segment(f, lay, f.create_entity(
        "IfcAlignmentHorizontalSegment", StartPoint=f.create_entity(
            "IfcCartesianPoint", Coordinates=(300.0, 0.0)),
        StartDirection=0.0, StartRadiusOfCurvature=100.0,
        EndRadiusOfCurvature=100.0, SegmentLength=ARC, PredefinedType="CIRCULARARC"))


def _vertical(f, ia, length, start=0.0):
    api.create_layout_segment(f, api.get_vertical_layout(ia), f.create_entity(
        "IfcAlignmentVerticalSegment", StartDistAlong=start, HorizontalLength=length,
        StartHeight=10.0, StartGradient=0.02, EndGradient=0.02,
        PredefinedType="CONSTANTGRADIENT"))


@pytest.fixture()
def short():
    f = _feet_file()
    ia = api.create(f, "S", include_vertical=True)
    _horizontal(f, ia)
    _vertical(f, ia, 150.0)
    return AlignmentStationer(f, ia)


def test_the_line_runs_the_horizontal_s_length(short):
    st = short
    assert st.has_profile
    assert st.length == pytest.approx((200.0 + ARC) * FT, rel=1e-9)
    assert st.profile_end == pytest.approx(150.0 * FT, rel=1e-9)
    assert st.end_station == pytest.approx(200.0 + ARC, rel=1e-9)
    assert st.profile_covers(150.0 * FT) and not st.profile_covers(151.0 * FT)


def test_inside_the_profile_a_frame_has_its_height(short):
    fr = short.frame(100.0 * FT)
    assert fr.profiled
    assert fr.point == pytest.approx((200.0 * FT, 0.0, 12.0 * FT), abs=1e-9)
    assert fr.grade == pytest.approx(0.02)


def test_past_the_profile_a_frame_is_the_horizontal_without_a_height(short):
    # halfway round the arc: 45 degrees from its start about (300, 100)
    fr = short.frame((200.0 + ARC / 2.0) * FT)
    assert not fr.profiled
    r = 100.0 / math.sqrt(2.0)
    assert fr.point[:2] == pytest.approx(((300.0 + r) * FT, (100.0 - r) * FT), abs=1e-6)
    assert math.isnan(fr.point[2]) and math.isnan(fr.grade)
    assert fr.azimuth == pytest.approx(45.0, abs=1e-6)      # heading NE
    assert fr.station == pytest.approx(200.0 + ARC / 2.0, rel=1e-9)
    end = short.frame(short.length)
    assert end.point[:2] == pytest.approx((400.0 * FT, 100.0 * FT), abs=1e-6)


def test_a_point_past_the_profile_locates_on_the_horizontal(short):
    # 10 ft left of the arc's end (heading +y there, so left is -x)
    d, off = short.locate(390.0 * FT, 100.0 * FT)
    assert d == pytest.approx(short.length, abs=1e-6)
    assert off == pytest.approx(10.0 * FT, abs=1e-6)
    # and one 5 ft right of the tangent, past the profile's end at 180 ft
    ds, offs = short.locate_many([(280.0 * FT, -5.0 * FT), (390.0 * FT, 100.0 * FT)])
    assert ds == pytest.approx([180.0 * FT, short.length], abs=1e-5)
    assert offs == pytest.approx([-5.0 * FT, 10.0 * FT], abs=1e-5)


def test_a_full_vertical_is_stationed_as_before():
    f = _feet_file()
    ia = api.create(f, "F", include_vertical=True)
    _horizontal(f, ia)
    _vertical(f, ia, 200.0 + ARC)
    st = AlignmentStationer(f, ia)
    assert st.profile_end == st.length
    assert st._plan is None                 # the one curve, as before
    assert st.frame(st.length).profiled


def test_a_vertical_that_starts_late_is_refused():
    f = _feet_file()
    ia = api.create(f, "L", include_vertical=True)
    _horizontal(f, ia)
    _vertical(f, ia, 100.0, start=50.0)
    with pytest.raises(NotImplementedError, match=r"starts 50\.000 .*not supported \(#265\)"):
        AlignmentStationer(f, ia)


# ------------------------------------------------- the readers built on it
def _box(x0, x1, y0, y1, n=10):
    import numpy as np
    X, Y = np.meshgrid(np.linspace(x0, x1, n), np.linspace(y0, y1, n))
    return np.column_stack([X.ravel(), Y.ravel(), np.zeros(X.size)]) * FT


def test_linear_ref_stations_an_element_past_the_profile(short, monkeypatch):
    # a slab on the tangent 160 to 190 ft along, 2 to 8 ft right: all of it
    # past the profile's end at 150 ft
    from types import SimpleNamespace
    import bimforge.bim.linear_ref as lr
    monkeypatch.setattr(lr, "_bodies", lambda f: {1: _box(260.0, 290.0, -8.0, -2.0)})
    f = SimpleNamespace(by_id=lambda i: SimpleNamespace(GlobalId="g", Name="slab"))
    (v,) = lr.measure(f, stationers=[short]).values()
    assert (v["StationStart"], v["StationEnd"]) == pytest.approx((160.0, 190.0), abs=1e-4)
    assert (v["OffsetLeftMin"], v["OffsetLeftMax"]) == pytest.approx((-8.0, -2.0), abs=1e-4)


def test_ifc2gis_stations_a_feature_past_the_profile(short):
    from bimforge.bim.ifc2gis import _station_range
    r = _station_range(short, _box(260.0, 290.0, -8.0, -2.0))
    assert (r["sta_from"], r["sta_to"]) == (160.0, 190.0)
    assert (r["sta_from_txt"], r["sta_to_txt"]) == ("1+60.00", "1+90.00")


def test_developed_draws_along_the_whole_horizontal(short):
    from bimforge.bim.developed import ElevationView, develop
    d = develop(short.file, ElevationView(name="E", from_station=100.0, to_station=250.0,
                                          alignment="S"))
    # on the line itself, half of it round the arc (_Unroll's 0.25 m chords)
    assert d.length == pytest.approx(150.0, abs=1e-3)


def test_an_empty_section_past_the_profile_has_no_height(short):
    from bimforge.bim.developed import SectionView, cross_section
    inside = cross_section(short.file, SectionView(name="X1", station=100.0, alignment="S"))
    assert inside.extent[1] == pytest.approx(12.0 - 1.0)    # the grade, +/- 1
    with pytest.raises(ValueError, match=r"X2: station 180\.0 is past the end of S's "
                                         r"profile and cuts nothing"):
        cross_section(short.file, SectionView(name="X2", station=180.0, alignment="S"))
