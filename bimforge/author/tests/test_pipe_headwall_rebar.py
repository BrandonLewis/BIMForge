import math
from collections import Counter

import pytest

from bimforge import caltrans
from bimforge.author.headwall_section import HeadwallSection, _parse_h_key
from bimforge.author.opening_cut import Opening, ellipse_perimeter
from bimforge.author.pipe_headwall_rebar import (COVER_FT, development_ft,
                                                 leg_bars)

TABLES = caltrans.load_table("d89-pipe-headwall")
C = COVER_FT


def _sec(key="4-8", case=1):
    return HeadwallSection(_parse_h_key(key), TABLES, case)


def _by(bars, mark):
    return [b for b in bars if b.mark == mark]


@pytest.mark.parametrize("group, case", [("headwall", 1),
                                         ("headwall_case_2_3", 2)])
def test_a_plain_wall_carries_about_the_sheets_lb_per_ft(group, case):
    """The sheet's Reinf LB/LF is a check, not the quantity: a 20 ft wall
    with no opening comes within a few percent of it on every row, a hair
    over (the #5s along the top, which the table's per-foot figure need not
    carry, and a station more at the ends of a finite wall)."""
    for key, row in TABLES[group].items():
        bars = leg_bars(20.0, _sec(key, case))
        per_ft = sum(b.weight for b in bars) / 20.0
        assert 0.97 <= per_ft / row["reinf_lb_lf"] <= 1.10, (group, key)


def test_the_rows_c_and_d_bars_are_the_tables():
    bars = leg_bars(10.0, _sec("6-11"))           # "c" #5 @ 9, "d" #6 @ 6
    assert {b.size for b in _by(bars, "c")} == {5}
    assert {b.size for b in _by(bars, "d")} == {6}
    # over 10 ft less 2 in an end (9.67 ft): @ 9, 13 stations; @ 6, 20
    assert len(_by(bars, "c")) == 13 and len(_by(bars, "d")) == 20


def test_a_c_bar_runs_the_earth_face_and_along_the_footing_to_the_toe():
    sec = _sec()
    [c] = {round(b.length, 9) for b in _by(leg_bars(10.0, sec), "c")}
    assert c == pytest.approx((sec.stem_height - C) + (sec.F - 0.25)
                              + (sec.C + sec.T - 2 * C))


def test_bars_stop_at_the_opening_less_cover():
    sec = _sec()
    o = Opening(cu=5.0, cz=1.5, a=1.0, b=1.0)      # a 2 ft pipe, invert 0.5
    cut = Counter(b.mark for b in leg_bars(10.0, sec, [o]))
    plain = Counter(b.mark for b in leg_bars(10.0, sec))
    # stations centred in 2 in to 9'-10": 0.5, 1.5 ... 9.5 ft; the grown
    # circle (r 1.167 about 5 ft) cuts 4.5 and 5.5, each into a stub under
    # the pipe and a piece over it
    assert cut["front_vert"] == plain["front_vert"] + 2
    assert cut["c"] == plain["c"] + 2
    # rows at 0.33, 1.33, 2.33 ... ft: 1.33 and 2.33 are cut (each face),
    # 0.33 only touches the grown circle's bottom
    assert cut["horizontal"] == plain["horizontal"] + 2 * 2


def test_note_4_replaces_half_the_cut_bars_each_side_full_length():
    sec = _sec()
    o = Opening(cu=5.0, cz=1.5, a=1.0, b=1.0)
    bars = leg_bars(10.0, sec, [o])
    n4v = _by(bars, "note4_vert")
    # 2 cut "c" and 2 cut front #4s: 1 a side of each, the c's in their own
    # shape, full height
    assert len(n4v) == 2 + 2
    assert {b.size for b in n4v} == {4}
    n4h = _by(bars, "note4_horiz")
    # 2 cut rows: 1 above and 1 below, each face; the leg's full length
    assert len(n4h) == 2 * 2
    assert {round(b.length, 9) for b in n4h} == {round(10.0 - 2 * C, 9)}


def test_note_4_counts_each_openings_cut_bars():
    """Two 2 ft pipes at one elevation, 6 ft apart on a 14 ft wall: each
    cuts two of each vertical set and the same two rows, so each takes its
    own Note 4 bars, twice one opening's, not the one opening's count."""
    sec = _sec()
    one = Opening(cu=5.0, cz=1.5, a=1.0, b=1.0)
    two = [Opening(cu=4.0, cz=1.5, a=1.0, b=1.0),
           Opening(cu=10.0, cz=1.5, a=1.0, b=1.0)]
    single = Counter(b.mark for b in leg_bars(10.0, sec, [one]))
    double = Counter(b.mark for b in leg_bars(14.0, sec, two))
    assert single["note4_vert"] == 4 and single["note4_horiz"] == 4
    assert double["note4_vert"] == 2 * single["note4_vert"]
    assert double["note4_horiz"] == 2 * single["note4_horiz"]


def test_the_diagonals_and_hoops_round_a_circle():
    o = Opening(cu=5.0, cz=1.5, a=1.0, b=1.0)
    bars = leg_bars(10.0, _sec(), [o])
    diag = _by(bars, "diagonal")
    assert len(diag) == 8                                # 4 each face
    # a diamond 1'-0" off a 1 ft radius: inradius 2, side 4; + 20 in a side
    assert development_ft(4) * 12 == pytest.approx(20.0)
    assert diag[0].length == pytest.approx(4.0 + 2 * 20.0 / 12.0)
    hoops = _by(bars, "hoop")
    assert len(hoops) == 2 and hoops[0].size == 6
    assert hoops[0].length == pytest.approx(2 * math.pi * (1.0 + C) + 3.25)


def test_an_arch_hoop_runs_its_crown_and_its_flat_invert():
    o = Opening(cu=5.0, cz=0.5, a=2.25, b=3.1, flat_invert=True)
    [h, _] = _by(leg_bars(10.0, _sec("6-11"), [o]), "hoop")
    assert h.length == pytest.approx(
        ellipse_perimeter(2.25 + C, 3.1 + C) / 2 + 2 * (2.25 + C) + 3.25)


def test_a_return_leg_has_corner_bars_and_no_top_longs():
    bars = leg_bars(7.0, _sec(), main=False)
    assert _by(bars, "corner") and not _by(bars, "top_long")
    assert not _by(bars, "hoop") and not _by(bars, "diagonal")
