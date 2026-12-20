"""author.tables: stationed tables read off plan sheets are checked before a
family builds from them (order, duplicates, spacing; two tables agree)."""
import pytest

from bimforge.author.tables import parse_station, stationed_problems, tables_agree


def _rows(*stations):
    return [{"no": i + 1, "station": s} for i, s in enumerate(stations)]


def test_parse_station_reads_plus_notation_and_feet():
    assert parse_station("16+91.31") == pytest.approx(1691.31)
    assert parse_station(" 0+05 ") == pytest.approx(5.0)
    assert parse_station(1691.31) == 1691.31
    for bad in ("11.71.31", "16+", "+91", "abc", "1+2+3", None, True):
        with pytest.raises(ValueError):
            parse_station(bad)


def test_a_station_out_of_order_is_a_problem():
    problems, skips = stationed_problems(
        _rows("16+75.31", "16+83.31", "16+19.31", "16+99.31"), spacing=8.0)
    (p,) = problems
    assert "row 3" in p and "16+19.31" in p and "16+83.31" in p
    # the next row is checked against the last good station, not the bad one
    assert skips == ["row 4: 16+83.31 to 16+99.31 skips 1 position (16.00 ft)"]


def test_a_duplicate_station_is_a_problem():
    problems, _ = stationed_problems(_rows("1+00", "1+08", "1+08.004"), spacing=8.0)
    (p,) = problems
    assert "row 3" in p and "repeats" in p


def test_a_double_spacing_gap_is_a_skip():
    problems, skips = stationed_problems(_rows("1+00", "1+08", "1+24", "1+32"),
                                         spacing=8.0)
    assert problems == []
    assert skips == ["row 3: 1+08.00 to 1+24.00 skips 1 position (16.00 ft)"]


def test_a_gap_off_the_spacing_is_a_problem():
    problems, _ = stationed_problems(_rows("1+00", "1+08", "1+19"), spacing=8.0)
    (p,) = problems
    assert "row 3" in p and "11.00 ft" in p and "8" in p


def test_without_a_spacing_only_order_and_duplicates_count():
    problems, skips = stationed_problems(_rows(0.0, 3.0, 50.0), label="pile")
    assert (problems, skips) == ([], [])


def test_an_unparseable_station_is_a_problem():
    problems, _ = stationed_problems(_rows("11+63.31", "11.71.31", "11+79.31"),
                                     spacing=8.0, label="pile")
    (p,) = problems
    assert "pile 2" in p and "'11.71.31'" in p


def test_tables_agree_reports_a_differing_value():
    segments = [{"pile": 109, "tip": 16.0}, {"pile": 110, "tip": 16.0},
                {"pile": 111, "tip": 16.0}]
    per_row = [{"pile": 109, "tip": 16.0}, {"pile": 110, "tip": 18.5},
               {"pile": 112, "tip": 16.0}]
    out = tables_agree(segments, per_row, keys=["tip"], match="pile")
    assert any("pile 110" in m and "tip" in m and "16" in m and "18.5" in m
               for m in out)
    assert any("pile 111" in m and "no partner" in m for m in out)
    assert any("pile 112" in m and "no partner" in m for m in out)
    assert len(out) == 3
    assert tables_agree(segments, segments, keys=["tip"], match="pile") == []
