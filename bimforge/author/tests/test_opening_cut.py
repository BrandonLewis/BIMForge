import math

import pytest

from bimforge.author.opening_cut import (Opening, class_b_lap_ft, cut_run,
                                         ellipse_perimeter)


def _same_pieces(got, want):
    """pytest.approx takes no nested structures: each piece in turn."""
    assert len(got) == len(want)
    for g, w in zip(got, want):
        assert g == pytest.approx(w)


def test_a_vertical_stops_at_a_circle_less_cover():
    o = Opening(cu=5.0, cz=3.0, a=2.5, b=2.5)
    # through the center: 3 - 2.5 - 1/6 and 3 + 2.5 + 1/6
    lo, hi = o.z_span(5.0, grow=1 / 6)
    assert (lo, hi) == pytest.approx((3.0 - 2.5 - 1 / 6, 3.0 + 2.5 + 1 / 6))
    _same_pieces(cut_run(0.0, 7.5, [o.z_span(5.0, 1 / 6)]),
                 [(0.0, lo), (hi, 7.5)])
    # 2 ft off center: the chord of the grown circle
    r = 2.5 + 1 / 6
    lo, hi = o.z_span(7.0, 1 / 6)
    assert hi - lo == pytest.approx(2 * math.sqrt(r * r - 4.0))
    # clear of it
    assert o.z_span(7.7, 1 / 6) is None
    assert cut_run(0.0, 7.5, [o.z_span(7.7, 1 / 6)]) == [(0.0, 7.5)]


def test_a_skew_ellipse_is_wider_not_taller():
    o = Opening(cu=0.0, cz=0.0, a=2.5 / math.cos(math.radians(30)), b=2.5)
    assert o.u_span(0.0) == pytest.approx((-o.a, o.a))
    assert o.z_span(0.0) == pytest.approx((-2.5, 2.5))


def test_an_arch_has_a_flat_invert():
    o = Opening(cu=0.0, cz=1.0, a=2.25, b=3.1, flat_invert=True)
    assert o.z_span(0.0, grow=0.25) == pytest.approx((0.75, 1.0 + 3.35))
    assert o.z_span(2.0, grow=0.0)[0] == pytest.approx(1.0)
    # a horizontal under the invert less cover misses it
    assert o.u_span(0.7, grow=0.25) is None
    assert o.u_span(0.8, grow=0.25) == pytest.approx((-2.5, 2.5))


def test_a_notch_leaves_only_the_lower_piece():
    # D90 Type C: the wall's top (3.5) under the pipe's crown (5.5)
    o = Opening(cu=6.0, cz=3.0, a=2.5, b=2.5)
    [piece] = cut_run(0.0, 3.5, [o.z_span(6.0, 1 / 6)])
    assert piece == pytest.approx((0.0, 0.5 - 1 / 6))


def test_two_openings_cut_one_run():
    a = Opening(3.0, 2.0, 1.0, 1.0)
    b = Opening(9.0, 2.0, 1.0, 1.0)
    _same_pieces(cut_run(0.0, 12.0, [a.u_span(2.0), b.u_span(2.0)]),
                 [(0.0, 2.0), (4.0, 8.0), (10.0, 12.0)])


def test_the_aci_class_b_lap():
    # #6: 60,000 / (25 sqrt 3,600) x 0.75 in = 30 in; x 1.3 = 39 in
    assert class_b_lap_ft(6, 60000, 3600) * 12 == pytest.approx(39.0)
    # #8 is over #6: / 20, db 1.0 in, 50 in, x 1.3 = 65 in
    assert class_b_lap_ft(8, 60000, 3600) * 12 == pytest.approx(65.0)


def test_an_ellipse_perimeter_is_a_circles_at_a_equal_b():
    assert ellipse_perimeter(2.0, 2.0) == pytest.approx(4 * math.pi)
    # Ramanujan II against a known value: a = 3, b = 1 -> 13.36489
    assert ellipse_perimeter(3.0, 1.0) == pytest.approx(13.36489, rel=1e-5)
