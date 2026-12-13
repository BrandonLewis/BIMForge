from collections import Counter

import pytest

from bimforge import caltrans
from bimforge.author.headwall_section import HeadwallSection, _parse_h_key
from bimforge.author.opening_cut import Opening
from bimforge.author.pipe_headwall_rebar import development_ft, leg_bars

TABLES = caltrans.load_table("d89-pipe-headwall")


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
    """2025 Standard Plans D89A, the 4'-8" row: T 10", C 1'-4", F 1'-0".
    The stem stands design H plus the sheet's 1'-0" extension,
    4'-8" + 1'-0" = 5'-8" (5.6667 ft). By hand: up the earth face, top of
    footing to 2" under the top, 5.6667 - 0.1667 = 5.5000; down the footing
    to 3" over its bottom, 1.0 - 0.25 = 0.7500; along it to the toe, T + C
    less 2" at each end, 0.8333 + 1.3333 - 0.3333 = 1.8333; in all
    5.5000 + 0.7500 + 1.8333 = 8.0833 ft."""
    [c] = {round(b.length, 9) for b in _by(leg_bars(10.0, _sec()), "c")}
    assert c == pytest.approx(8.0833, abs=1e-4)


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


def test_the_cut_pieces_stop_2_in_off_the_pipe():
    """The 4'-8" row of 2025 Standard Plans D89A (stem 5'-8", F 1'-0",
    T 10", C 1'-4") with a 2 ft pipe centred 1.5 ft over the footing's top,
    5 ft along the leg: its centre 2.5 ft over the footing's bottom, the
    circle grown by the 2" cover to r = 1.1667 ft. By hand, heights from
    the footing's bottom:
    verticals at 4.5 and 5.5 ft, 0.5 off centre: half chord
    sqrt(1.1667^2 - 0.5^2) = 1.0541, so the grown circle spans 1.4459 to
    3.5541. A front vertical (3" over the bottom to 2" under the top,
    6.6667 - 0.1667 = 6.5) leaves 1.4459 - 0.25 = 1.1959 under the pipe and
    6.5 - 3.5541 = 2.9459 over it (whole, 6.25). A "c" leaves its footing
    legs, 1.8333 + 0.75, plus 1.4459 - 1.0 = 0.4459 up the stem, 3.0292,
    and the same 2.9459 over the pipe (whole, 8.0833).
    rows 1.333 and 2.333 over the footing's top (0.1667 and 0.8333 off
    centre): half chords sqrt(1.1667^2 - 0.1667^2) = 1.1547 and
    sqrt(1.1667^2 - 0.8333^2) = 0.8165, so a row, 2" in from each end of
    the 10 ft leg, leaves (5 - 1.1547) - 0.1667 = 3.6786 and
    (5 - 0.8165) - 0.1667 = 4.0168 a side (whole, 9.6667).
    Without the cover (r 1.0) the verticals would leave 1.3840 and 3.1340."""
    o = Opening(cu=5.0, cz=1.5, a=1.0, b=1.0)
    sec = _sec()
    cut, plain = leg_bars(10.0, sec, [o]), leg_bars(10.0, sec)
    for mark, whole, pieces in (
            ("front_vert", {6.25: 2}, {1.1959: 2, 2.9459: 2}),
            ("c", {8.0833: 2}, {3.0292: 2, 2.9459: 2}),
            ("horizontal", {9.6667: 4}, {3.6786: 4, 4.0168: 4})):
        before = Counter(round(b.length, 4) for b in _by(plain, mark))
        after = Counter(round(b.length, 4) for b in _by(cut, mark))
        assert dict(before - after) == whole, mark
        assert dict(after - before) == pieces, mark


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
    # the 10 ft leg less 2" at each end: 10 - 2 x 0.1667 = 9.6667
    assert {round(b.length, 4) for b in n4h} == {9.6667}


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
    # by hand: a circle 2" outside the 1 ft radius, 2 pi x 1.1667 = 7.3304,
    # and the 39 in Class B lap of a #6, 3.25: 10.5804 ft
    assert hoops[0].length == pytest.approx(10.5804, abs=1e-4)


def test_an_arch_hoop_runs_its_crown_and_its_flat_invert():
    o = Opening(cu=5.0, cz=0.5, a=2.25, b=3.1, flat_invert=True)
    [h, _] = _by(leg_bars(10.0, _sec("6-11"), [o]), "hoop")
    # by hand: the arch grown by the 2" cover, a = 2.4167, b = 3.2667;
    # Ramanujan's second approximation, h = ((a - b) / (a + b))^2 = 0.022368,
    # P = pi (a + b) (1 + 3h / (10 + sqrt(4 - 3h))) = 17.9547; half of it over
    # the crown, 8.9774, the flat invert 2a = 4.8333, and the 39 in Class B
    # lap of a #6 (3.25): 8.9774 + 4.8333 + 3.25 = 17.0607 ft
    assert h.length == pytest.approx(17.0607, abs=1e-4)


def test_a_return_leg_has_corner_bars_and_no_top_longs():
    bars = leg_bars(7.0, _sec(), main=False)
    assert _by(bars, "corner") and not _by(bars, "top_long")
    assert not _by(bars, "hoop") and not _by(bars, "diagonal")
