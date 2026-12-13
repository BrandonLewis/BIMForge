import pytest
from bimforge.author.barrier_section import BarrierSection
from bimforge.author.barrier_rebar import barrier_bars

TABLE = {"barriers": {"type_60": {"shape": "single_slope", "variants": {
    "32": {"height_ft": 2.667, "base_width_ft": 2.0, "top_width_ft": 0.667,
           "concrete_cf_per_lf": 3.556,
           "bars": {"longitudinal": {"size": 5, "count": 6},
                    "ties": {"size": 4, "spacing_in": 12}}}}}}}


def test_longitudinal_bars_run_full_length():
    sec = BarrierSection("type_60", "32", TABLE)
    bars = barrier_bars(sec, TABLE["barriers"]["type_60"]["variants"]["32"],
                        run_length=100.0, cover_in=2.0)
    longs = [b for b in bars if b.mark == "long"]
    assert len(longs) == 6
    assert all(b.size == 5 for b in longs)
    assert all(b.length == pytest.approx(100.0) for b in longs)


def test_ties_count_at_spacing_and_their_length():
    sec = BarrierSection("type_60", "32", TABLE)
    bars = barrier_bars(sec, TABLE["barriers"]["type_60"]["variants"]["32"],
                        run_length=100.0, cover_in=2.0)
    ties = [b for b in bars if b.mark == "tie"]
    # bar_stations(0, 100, 1.0) -> 101 stations
    assert len(ties) == 101
    assert all(b.size == 4 for b in ties)
    assert {round(b.length, 4) for b in ties} == {7.8317}


def test_tie_length_is_the_perimeter_in_by_cover_and_two_hooks():
    """The fixture's trapezoid (base 2.0, top 0.667, height 2.667 ft), worked
    by hand: each sloped side is hypot((2.0 - 0.667) / 2, 2.667)
    = hypot(0.6665, 2.667) = 2.74902 ft, so the perimeter is
    2.0 + 0.667 + 2 x 2.74902 = 8.16504 ft. Less 2 in of cover off each of
    the 4 sides, twice a side (8 x 2/12 = 1.33333), plus two #4 90-degree
    hooks of 12 db (2 x 12 x 0.5 in = 12 in = 1.0 ft):
    8.16504 - 1.33333 + 1.0 = 7.83171 ft."""
    sec = BarrierSection("type_60", "32", TABLE)
    bars = barrier_bars(sec, TABLE["barriers"]["type_60"]["variants"]["32"],
                        run_length=50.0, cover_in=2.0)
    ties = [b for b in bars if b.mark == "tie"]
    assert ties[0].length == pytest.approx(7.83171, abs=1e-5)


def test_longitudinal_total_length_is_count_times_run():
    sec = BarrierSection("type_60", "32", TABLE)
    bars = barrier_bars(sec, TABLE["barriers"]["type_60"]["variants"]["32"],
                        run_length=50.0, cover_in=2.0)
    longs = [b for b in bars if b.mark == "long"]
    assert sum(b.length for b in longs) == pytest.approx(6 * 50.0)
