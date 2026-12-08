import math

import pytest

from bimforge.author.alignment import Alignment

EQ = [{"sta_internal": 1000.0, "sta_back": 1000.0, "sta_ahead": 1048.0}]   # printed jumps +48


def _straight(equations=None):
    return Alignment({"northing": 0.0, "easting": 0.0, "station": 0.0},
                     [{"kind": "tangent", "azimuth": 90.0, "length": 2000.0}], equations=equations)


def test_an_azimuth_tangent_runs_due_east():
    n, e, az = _straight().point_az(500.0)
    assert (n, e, az) == pytest.approx((0.0, 500.0, 90.0), abs=1e-9)


def test_printed_station_after_an_equation_maps_back_to_internal():
    assert _straight(EQ).to_internal(1100.0) == pytest.approx(1052.0)
    assert _straight(EQ).to_printed(1052.0) == (pytest.approx(1100.0), 1)


def test_a_station_before_the_equation_is_unchanged():
    assert _straight(EQ).to_internal(900.0) == pytest.approx(900.0)


def test_a_station_jumped_by_the_equation_is_not_on_the_alignment():
    with pytest.raises(ValueError, match="not on alignment"):
        _straight(EQ).to_internal(1020.0)


def test_an_overlapping_equation_needs_a_region():
    back = [{"sta_internal": 1000.0, "sta_back": 1000.0, "sta_ahead": 950.0}]   # printed repeats 950-1000
    a = _straight(back)
    with pytest.raises(ValueError, match="ambiguous"):
        a.to_internal(975.0)
    assert a.to_internal(975.0, region=0) == pytest.approx(975.0)
    assert a.to_internal(975.0, region=1) == pytest.approx(1025.0)


def test_no_equations_is_the_identity():
    assert _straight().to_printed(123.4) == (pytest.approx(123.4), 0)
    assert _straight([]).to_internal(123.4) == pytest.approx(123.4)


def _curve_run(delta):
    return [{"kind": "tangent", "azimuth": 0.0, "length": 100.0},
            {"kind": "curve", "turn": "R", "radius": 1000.0, "delta": delta,
             "length": 1000.0 * math.radians(delta) if not isinstance(delta, str) else 1.0}]


def _end(delta):
    return Alignment({"northing": 0.0, "easting": 0.0, "station": 0.0}, _curve_run(delta)).end_point


def test_a_numeric_delta_is_decimal_degrees():
    # an ordinary float: 30 degrees
    n, e = _end(30.0)
    assert n == pytest.approx(100.0 + 1000.0 * math.sin(math.radians(30.0)))
    assert e == pytest.approx(1000.0 * (1 - math.cos(math.radians(30.0))))
    # scientific-notation float (str() would be '1e-05', which parse_dms cannot read)
    n, e = _end(1e-05)
    assert n == pytest.approx(100.0 + 1000.0 * math.sin(math.radians(1e-05)))
    assert e == pytest.approx(1000.0 * (1 - math.cos(math.radians(1e-05))), abs=1e-12)


def test_a_negative_numeric_delta_is_rejected():
    with pytest.raises(ValueError, match=r"delta -1\.5 is negative.*turn"):
        _end(-1.5)


def test_a_string_delta_still_goes_through_dms():
    n, e = _end("30-00-00")
    assert n == pytest.approx(100.0 + 1000.0 * math.sin(math.radians(30.0)))
