import pytest

from bimforge.author.alignment import Profile

P = [{"sta": 0.0, "elev": 100.0, "curve_length": None},
     {"sta": 100.0, "elev": 102.0, "curve_length": None},     # angle point: +2% then -1%
     {"sta": 300.0, "elev": 100.0, "curve_length": 200.0},    # sag-free crest: -1% then +1%
     {"sta": 500.0, "elev": 102.0, "curve_length": None}]


def test_elevation_at_every_angle_point_is_the_pvi():
    p = Profile.from_pvis(P)
    for v in (P[0], P[1], P[3]):
        assert p.elev(v["sta"]) == pytest.approx(v["elev"])


def test_tangent_between_pvis_is_linear():
    assert Profile.from_pvis(P).elev(50.0) == pytest.approx(101.0)


def test_vertical_curve_mid_ordinate():
    # g1=-1%, g2=+1%, L=200: elevation at the PVI is 100 + (g2-g1)*L/8 = 100.5
    assert Profile.from_pvis(P).elev(300.0) == pytest.approx(100.5)


def test_two_pvis_are_a_single_grade():
    p = Profile.from_pvis(P[:2])
    assert p.elev(50.0) == pytest.approx(101.0) and p.grade(50.0) == pytest.approx(0.02)


def test_a_zero_length_curve_does_not_divide_by_zero():
    assert Profile.from_pvis(P).grade(100.0) in (pytest.approx(0.02), pytest.approx(-0.01))
