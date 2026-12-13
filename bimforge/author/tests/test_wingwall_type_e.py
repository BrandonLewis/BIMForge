"""D85 Type E, every expected value derived by hand from the inputs below.

The wall: a single box S = 8', H = 8', T1 = 9", T2 = 1'-0", T3 = 9", its
a bars #5 @ 4 1/2 and e bars #4 @ 6; the type_e row #5 @ 8 k, 3 #7 L;
first step 8'-0" over the apron, 7 steps of 1'-0" rise; the k U 6" down
with a 1'-0" second leg; L bars 6" apart; the n turn-up 1'-0"; the cutoff
hairpins' legs 2'-0". Cover: 2" on the walls and the apron's top (D80 Note
9), 3" under the apron and round the cutoff (D85).

    run   = 1.5 x 1.0                = 1.5 ft
    L     = 7 x 1.5                  = 10.5 ft
    W     = 8 + 2 x 1.0              = 10.0 ft
    apron = 0.75 + 1/12              = 0.8333 ft deep
    x_cut = 10.5 - 2 x 1.5           = 7.5 ft (cutoff back 2 steps)
    step tops 8, 7, 6, 5, 4, 3, 2 ft
    c = 2/12 = 0.16667; ce = 3/12 = 0.25 (D85 "3" Clr")
    bend radius (centreline) = 3.5 db; hook = 12 db

A 90 degree bend shortens the out-to-out run by r (2 - pi/2); a bend of
deflection t by 2 r tan(t/2) - r t.
"""
import itertools
import math

import numpy as np
import pytest

from bimforge.author.primitives import arc_points_3d, fillet_polyline
from bimforge.author.wingwall_type_e import (TypeE, _clear_x, _max_stations,
                                              type_e)

HW = {"name": "WWE", "kind": "stepped",
      "box": {"span_ft": 8.0, "height_ft": 8.0, "roof_t_ft": 0.75,
              "wall_t_ft": 1.0, "invert_t_ft": 0.75,
              "a_bar": "#5@4.5", "b_bar": "#6@5", "B_ft": 5.75,
              "e_bar": "#4@6"},
      "top_h_ft": 8.0, "rise_ft": 1.0, "n_steps": 7,
      "L_spacing_in": 6.0,
      "hairpin_leg_ft": 2.0}
ROW = {"k_bar": "#5@8", "L_bar": "#7", "L_each_wall": 3}

C = 2 / 12
CE = 3 / 12
NINETY = 2 - math.pi / 2          # a 90 bend's shortening, per unit r


def _build():
    return type_e(HW, ROW)


def _mark(bars, mark):
    return [b for b in bars if b.mark == mark]


def test_concrete_volumes():
    _te, prisms, _bars = _build()
    v = {p.name: p.volume_cf for p in prisms}
    # apron 10.5 x 10.0 x 0.8333 = 87.5
    assert v["WWE wingwall apron"] == pytest.approx(10.5 * 10.0 * (0.75 + 1 / 12))
    # a step: 1.5 run x 1.0 thick x its top; step 1 = 12.0, step 7 = 3.0
    assert v["WWE wingwall left stem step 1"] == pytest.approx(12.0)
    assert v["WWE wingwall right stem step 7"] == pytest.approx(3.0)
    walls = sum(x for k, x in v.items() if "stem step" in k)
    assert walls == pytest.approx(2 * 1.5 * (8 + 7 + 6 + 5 + 4 + 3 + 2))  # 105
    # cutoff, plan: end 1.0 x 10.0 + 2 returns (3.0 - 1.0) x 1.0 = 14 sf;
    # deep 4.0 from the apron top, under the 0.8333 apron: 3.1667
    assert v["WWE wingwall cutoff"] == pytest.approx(14.0 * (4.0 - 0.8333333))


def test_k_run_from_the_box_end_to_the_cutoff():
    bars = _mark(_build()[2], "k")
    # the box's b in the first two steps, 0 .. 3.0 @ 5" (0.41667):
    # floor(3.0 / 0.41667) + 1 = 7 + 1 = 8, off (3.0 - 7 x 0.41667) / 2 =
    # 0.04167; then the table's k, 3.0 .. 7.5 @ 8" (0.66667): floor(6.75) +
    # 1 = 7, off (4.5 - 6 x 0.66667) / 2 = 0.25, from 3.25 to 7.25
    assert len(bars) == 2 * (8 + 7)
    first = min(bars, key=lambda b: b.pts[0][0])
    assert first.pts[0][0] == pytest.approx(0.04167, abs=1e-4)
    assert first.size == 6 and first.shape == "L"
    left = [b for b in bars if "left" in b.host]
    b_x = sorted(round(b.pts[0][0], 4) for b in left if b.size == 6)
    k_x = sorted(round(b.pts[0][0], 4) for b in left if b.size == 5)
    assert len(b_x) == 8 and b_x[-1] == pytest.approx(2.9583, abs=1e-4)
    assert k_x == pytest.approx([3.25 + i * 2 / 3 for i in range(7)], abs=1e-4)
    # every k an L ("k" BARS, two L's across the apron), its leg in the
    # apron's bottom mat at 3" clear, out to B = 5.75 off the outside face.
    # #6 (the box's b) at 0.0417, step 1: down from 7.8333 (8 - c) to
    # -0.8333 + 0.25 + 0.75/24 = -0.55208, so 8.38542; in from the outside
    # bar (c + 0.75/24 = 0.19792) to 5.75 = 5.55208; one 90 bend at
    # r = 3.5 x 0.75/12 = 0.21875
    r = 3.5 * 0.75 / 12
    assert first.length == pytest.approx(
        8.38542 + 5.55208 - r * NINETY, abs=1e-4)
    assert first.pts[-1][1] == pytest.approx(5.75)
    # #5 (the table's k) at 3.25, step 3 (top 6): down from 5.8333 to
    # -0.8333 + 0.25 + 0.625/24 = -0.55729, so 6.39063; in from c +
    # 0.625/24 = 0.19271 to 5.75 = 5.55729; r = 3.5 x 0.625/12 = 0.18229
    k = min((b for b in bars if b.size == 5), key=lambda b: b.pts[0][0])
    assert k.shape == "L"
    r = 3.5 * 0.625 / 12
    assert k.length == pytest.approx(
        6.39063 + 5.55729 - r * NINETY, abs=1e-4)
    assert k.pts[-1][1] == pytest.approx(5.75)
    # the two walls' legs pass each other (5.75 + 5.75 > W = 10), so they
    # lap in contact: each right-wall bar one bar diameter along from its
    # left-wall partner, #6 0.0625 and #5 0.05208
    right = {(b.size, round(b.pts[0][0], 5)) for b in bars
             if "right" in b.host}
    for b in left:
        assert (b.size, round(b.pts[0][0] + b.size / 8 / 12, 5)) in right


def test_outside_verticals_over_the_cutoff_steps():
    bars = _mark(_build()[2], "outside vertical")
    # 3" clear of the return's start and the end face (both earth):
    # 7.5 + 0.25 + 0.5/24 = 7.77083 .. 10.5 - 0.27083 = 10.22917 @ 12:
    # span 2.45833 -> 3, off 0.22917: x = 8.0, 9.0, 10.0
    assert len(bars) == 2 * 3
    xs = sorted({round(b.pts[0][0], 4) for b in bars})
    assert xs == pytest.approx([8.0, 9.0, 10.0])
    # a 1-in-6 crank in the apron (the user's ruling) takes the bar from
    # the wall's line, c + #5 k/2 = 0.19271 in, to 3" clear in the cutoff,
    # 0.25 + 0.5/24 = 0.27083 in: 0.078125 over a 6 x 0.078125 = 0.46875
    # rise, done by the cutoff's top (-0.83333), so it starts at -0.36458
    b = next(b for b in bars if abs(b.pts[0][0] - 8.0) < 1e-4
             and "left" in b.host)
    assert [p[1] for p in b.pts] == pytest.approx(
        [0.270833, 0.270833, 0.192708, 0.192708], abs=1e-6)
    assert [p[2] for p in b.pts[:3]] == pytest.approx(
        [-3.729167, -0.833333, -0.364583], abs=1e-6)
    # 3" clear over the cutoff's bottom: -4 + 0.25 + 0.5/24 = -3.72917.
    # x 8.0 is in step 6 (top 3), so up to 3 - 0.16667 = 2.83333:
    #   2.89583 (cutoff) + hypot(0.078125, 0.46875) = 0.47522 (crank)
    #   + 2.83333 + 0.36458 = 3.19792 (wall) = 6.56897, less two bends of
    #   atan(1/6) at r = 3.5 x 0.5/12: 2 r tan(t/2) - r t each
    # x 10.0 is in step 7 (top 2): 1 ft less
    r, t = 3.5 * 0.5 / 12, math.atan(1 / 6)
    bend = 2 * r * math.tan(t / 2) - r * t
    by_x = {round(b.pts[0][0], 4): b.length for b in bars}
    assert by_x[8.0] == pytest.approx(
        2.895833 + math.hypot(0.078125, 0.46875) + 3.197917 - 2 * bend,
        abs=1e-5)
    assert by_x[10.0] == pytest.approx(by_x[8.0] - 1.0, abs=1e-9)


def test_e_bars_box_spacing_in_the_first_two_steps():
    bars = _mark(_build()[2], "e")
    # first two steps, 0 .. 3.0 @ 6" (the box's e): 3.0/0.5 + 1 = 7;
    # then 3.0 .. 10.5 - 0.25 - 0.5/24 = 10.22917 (3" clear of the end
    # face) @ 12: span 7.22917 -> 8, off 0.11458, from 3.11458
    assert len(bars) == 2 * (7 + 8)
    left = sorted(b.pts[0][0] for b in bars if "left" in b.host)
    assert left[7:] == pytest.approx([3.11458 + i for i in range(8)],
                                     abs=1e-5)
    # every e stops on the bottom mat, at the k legs' level like the n
    # legs (the inside face is 0.8333 off the outside, so not between the
    # return's longitudinals, 0.3125 .. 0.6875): -0.8333 + 0.25 + 0.75/12
    # (the #6 b) + 0.5/24 = -0.5. At x = 0 (top 8): 7.8333 + 0.5 = 8.3333
    assert all(b.pts[0][2] == pytest.approx(-0.5) for b in bars)
    at0 = [b for b in bars if abs(b.pts[0][0]) < 1e-9]
    assert len(at0) == 2
    assert at0[0].length == pytest.approx(8.33333, abs=1e-4)
    # each passes between the n bars (0.04948 + 0.375 i), at least (0.5 +
    # 0.625)/24 = 0.04688 off: x = 0 is 0.04948 off, the nearest
    n_x = sorted({b.pts[0][0] for b in _mark(_build()[2], "n")})
    for x in left:
        assert min(abs(x - u) for u in n_x) >= 0.046875 - 1e-9


def test_horizontals_lap_three_feet_into_the_box():
    bars = _build()[2]
    for mark in ("outside horizontal", "inside horizontal"):
        hz = _mark(bars, mark)
        # z = 1 .. 7 ft (@ 12 while z <= 8 - c - 0.25/12 = 7.8125): 7 a face
        assert len(hz) == 2 * 7
        # z = j runs to the riser of step 8 - j, less c, from -3.0:
        # 3 + (8 - j) x 1.5 - 0.1667; summed over j = 1..7:
        # 7 x 2.8333 + 1.5 x 28 = 61.8333 a wall
        assert sum(b.length for b in hz) == pytest.approx(2 * 61.83333,
                                                          abs=1e-3)
        assert min(b.pts[0][0] for b in hz) == pytest.approx(-3.0)


def test_L_bars_along_the_slope_into_the_d82_parapet():
    bars = _mark(_build()[2], "L")
    assert len(bars) == 2 * 3 and all(b.size == 7 for b in bars)
    left = [b for b in bars if "left" in b.host]
    b = left[0]
    db = 0.875 / 12
    r3 = math.sqrt(3.25)
    # the inner-corner line z = 8 - x/1.5; the first L sits c + db/2 =
    # 0.203125 under it, square: z = 8 - 0.203125 x sqrt(3.25)/1.5 - x/1.5
    z0 = 8 - (C + db / 2) * r3 / 1.5                     # 7.75587
    # upper end: a standard 90 hook (12 db = 0.875), square to the slope
    # and turned down, its tail reaching the D82 parapet's far face, 1'-0"
    # into the box, less c: x_far = -1 + c + db/2 = -0.796875; the tail runs
    # along (-1, -1.5)/sqrt(3.25), so the corner is 0.875/sqrt(3.25) =
    # 0.485363 further out, at -0.311512
    x_far = -1.0 + C + db / 2
    x_up = x_far + 0.875 / r3
    # low end, side by side as D85's longitudinal section draws them. The
    # first: 3" clear of the end face, 10.5 - 0.25 - 0.03646 = 10.21354,
    # back off the n at 10.17448 (0.04948 + 27 x 0.375) by (0.875 +
    # 0.625)/24 = 0.0625, to 10.11198; it turns at z0 - 10.11198/1.5 =
    # 1.01455 and its 1'-6" leg ends at -0.48545, its face (-0.52191)
    # under the cage's top longitudinals' (-0.54167 + 0.02083 = -0.52083):
    # so all three stand between the return's longitudinals, at 0.6875 -
    # (0.5 + 0.875)/24 = 0.63021, and the first clear of the outer ones
    # (0.3125 + 0.05729 = 0.37 off the end face) at 10.13021, back off the
    # same n to 10.11198 again.
    # The second, 6" lower (z0 - 0.60093 = 7.15494), turns where its line
    # reaches 1.01455: (7.15494 - 1.01455) x 1.5 = 9.21059, clear of the
    # n (9.04948, 9.42448). The third (6.55402) at 8.30921 is 0.00973 off
    # the n at 8.29948, so back to 8.29948 - 0.0625 = 8.23698
    x_lo = 10.11198
    assert [p[0] for p in b.pts] == pytest.approx(
        [x_far, x_up, x_lo, x_lo], abs=1e-5)
    assert all(p[1] == pytest.approx(0.63021, abs=1e-5)
               for c in left for p in c.pts)
    assert [c.pts[2][0] for c in left] == pytest.approx(
        [10.11198, 9.21059, 8.23698], abs=1e-5)
    assert [c.pts[2][2] for c in left] == pytest.approx(
        [1.01455, 1.01455, 6.55402 - 8.23698 / 1.5], abs=1e-5)
    assert all(c.pts[3][2] == pytest.approx(c.pts[2][2] - 1.5) for c in left)
    assert b.pts[1][2] == pytest.approx(z0 - x_up / 1.5)
    # the hook turns 90 degrees: the tail is square to the slope
    tail = (b.pts[0][0] - b.pts[1][0], b.pts[0][2] - b.pts[1][2])
    down = (b.pts[2][0] - b.pts[1][0], b.pts[2][2] - b.pts[1][2])
    assert tail[0] * down[0] + tail[1] * down[1] == pytest.approx(0, abs=1e-9)
    assert math.hypot(*tail) == pytest.approx(0.875)
    # the hook, the slope, then the 1'-6" leg down
    slope = (x_lo - x_up) * r3 / 1.5                    # 12.6297
    r = 3.5 * db
    t_low = math.atan(1.5)                    # down-slope, then straight down
    cut = r * NINETY + 2 * r * math.tan(t_low / 2) - r * t_low
    assert b.length == pytest.approx(0.875 + slope + 1.5 - cut, abs=1e-5)
    # the next L is 6" further under the slope
    assert left[1].pts[1][2] == pytest.approx(b.pts[1][2] - 0.5 * r3 / 1.5)


def test_a_slope_bar_that_leaves_the_concrete_is_refused():
    # T2 = 1'-6": W = 11; the L line is y_in - e/2 - #4 - L/2 = (1.5 -
    # 0.16667 - 0.02083) - 0.02083 - 0.04167 - 0.03646 = 1.21354 in, its
    # face 1.25 past the return's 1.0 - 0.25: not over it, so the first L
    # must keep 3" over the apron bottom until 3" (plus db/2) inside the
    # end wall. Five 1'-6" steps from 6'-6" (tops 6.5 .. 0.5): L = 11.25,
    # x = 11.25 - 1.0 + 0.25 + 0.03646 = 10.53646. The first L's line
    # z0 = 6.5 - 0.20313 x sqrt(3.25)/1.5 = 6.25587; z(10.53646) - db/2 =
    # 6.25587 - 7.02431 - 0.03646 = -0.80490, under -0.83333 + 0.25
    hw = dict(HW, box=dict(HW["box"], wall_t_ft=1.5), top_h_ft=6.5,
              rise_ft=1.5, n_steps=5)
    with pytest.raises(ValueError, match="slope bar 1 leaves the concrete"):
        type_e(hw, ROW)
    # T2 = 1'-0": the L bars stand over the return, whose cutoff is under
    # them from x_cut = 11.25 - 4.5 = 6.75: the wall builds
    type_e(dict(hw, box=HW["box"]), ROW)


def test_two_number_five_along_the_top_outside():
    bars = _mark(_build()[2], "top")
    assert len(bars) == 2 * 2 and all(b.size == 5 for b in bars)
    left = [b for b in bars if "left" in b.host]
    # inside the outside horizontals: c + 0.75/12 (the #6 b) + 0.5/12 +
    # 0.625/24 = 0.29688; the first 3" clear of the end face, 10.5 - 0.25
    # - 0.02604 = 10.22396, back off the n at 10.17448 by (0.625 +
    # 0.625)/24 = 0.05208 to 10.12240. Its line z0 = 8 - 0.19271 x
    # sqrt(3.25)/1.5 = 7.76840 turns at 7.76840 - 6.74827 = 1.02013; the
    # leg ends at -0.47987, its face (-0.50591) over the cage's top
    # longitudinals' (-0.52083), so the bars stay at 0.29688. The second
    # (7.167469) turns at (7.167469 - 1.020130) x 1.5 = 9.221008
    assert all(p[1] == pytest.approx(0.29688, abs=1e-5)
               for b in left for p in b.pts)
    assert [b.pts[2][0] for b in left] == pytest.approx(
        [10.12240, 9.22101], abs=1e-5)
    assert [b.pts[3][2] for b in left] == pytest.approx(
        [-0.47987, -0.47987], abs=1e-5)


def test_legs_into_the_cage_clear_its_corner():
    # the first step 3" lower (7'-9"): the top #5's line z0 = 7.75 -
    # 0.19271 x sqrt(3.25)/1.5 = 7.51839 turns at 10.12240 (as above) at
    # 0.77013, and its leg's face reaches -0.75591, under the cage's top
    # longitudinals (-0.52083): so the bars move between the return's
    # longitudinals, to 0.3125 + (0.5 + 0.625)/24 = 0.35938, and the first
    # leg stays (0.5 + 0.625)/24 = 0.04688 off the outer ones' corner bend
    # (r = 0.14583, centre 0.45833 off both faces). At y = 0.35938 that
    # is 0.45833 - 0.35938 = 0.09896 = r - 0.04688 below the centre, so
    # x = 10.5 - 0.45833 = 10.04167 (clear of the n at 10.17448). The
    # second (6.91747) turns where its line reaches 7.51839 - 10.04167/1.5
    # = 0.82395: (6.91747 - 0.82395) x 1.5 = 9.14028
    bars = _mark(type_e(dict(HW, top_h_ft=7.75), ROW)[2], "top")
    left = [b for b in bars if "left" in b.host]
    assert all(p[1] == pytest.approx(0.35938, abs=1e-5)
               for b in left for p in b.pts)
    assert [b.pts[2][0] for b in left] == pytest.approx(
        [10.04167, 9.14028], abs=1e-5)


def test_stations_clear_of_the_bars_through():
    # nearest clear of a bar at 1.0 needing 0.25: 1.1 -> 1.25 (either
    # side), 0.9 -> 0.75 (at or below), 0.9 -> 1.25 (at or above)
    obst = [(1.0, 0.25)]
    assert _clear_x(1.1, obst) == pytest.approx(1.25)
    assert _clear_x(0.9, obst, -1) == pytest.approx(0.75)
    assert _clear_x(0.9, obst, +1) == pytest.approx(1.25)
    # @ 12 Max from 0 until within 12" of 2.5, nothing in the way: 0, 1, 2
    assert _max_stations(0.0, 2.5, 1.0, [], 0.125) == pytest.approx(
        [0.0, 1.0, 2.0])
    # a bar at 0.6 needing 0.45 blocks 0.15 .. 1.05: from 0, the farthest
    # clear within 1.0 is 0.15, at least the 0.125 asked past 0, so taken;
    # needing 0.55 it blocks 0.05 .. 1.15, and 0.05 is too close
    assert _max_stations(0.0, 2.5, 1.0, [(0.6, 0.45)], 0.125)[1] ==         pytest.approx(0.15)
    with pytest.raises(ValueError, match="no station clear"):
        _max_stations(0.0, 2.5, 1.0, [(0.6, 0.55)], 0.125)


def test_the_first_k_clears_the_last_b_of_both_walls():
    # a 14' x 12' box, b #7 @ 6, the table's k #5 @ 4, 1'-6" rises (run
    # 2.25): b over 0 .. 4.5 @ 0.5, 10 from 0 to 4.5; k over 4.5 .. 11.25
    # (x_cut = 15.75 - 4.5) @ 1/3: span 6.75 -> 21, off (6.75 - 20/3)/2 =
    # 0.04167, from 4.54167, 0.04167 past the last b. The right wall's b
    # is one #7 along, at 4.57292; the k moves to clear it by (0.875 +
    # 0.625)/24 = 0.0625: 4.5 + 0.07292 + 0.0625 = 4.63542
    hw = dict(HW, box=dict(HW["box"], span_ft=14.0, height_ft=12.0,
                           roof_t_ft=1.0, invert_t_ft=1.0, a_bar="#7@8",
                           b_bar="#7@6", B_ft=8.0),
              top_h_ft=12.5, rise_ft=1.5)
    te = TypeE.from_params(hw, dict(ROW, k_bar="#5@4"))
    ks = te._k_stations()
    assert [w for _, w in ks].count("b") == 10
    assert ks[9][0] == pytest.approx(4.5)
    assert ks[10] == (pytest.approx(4.63542, abs=1e-5), "k")
    assert ks[11][0] == pytest.approx(4.54167 + 1 / 3, abs=1e-5)


def test_apron_n_and_invert_bars():
    bars = _build()[2]
    n = _mark(bars, "n")
    # spans under 10': the a spacing, 4 1/2" (0.375), over 0 .. 10.22396
    # (3" clear of the end face, 10.5 - 0.25 - 0.625/24): 27.26 -> 28
    assert len(n) == 28 and n[0].size == 5
    # the box's a with 90 legs: straight across the top mat, each end down
    # inside the wall's k, past the largest k's bend (the #6 b: c +
    # 0.75/24 + 3.5 x 0.75/12 = 0.41667 off each outside face), so its end
    # sits on that k's leg where the bend ends: 10 - 2 x 0.41667 = 9.16667
    # across; down from the axis, -c - 0.625/24 = -0.19271, to the #6 k
    # legs' top, -0.8333 + 0.25 + 0.75/12 + 0.625/24 = -0.49479: 0.30208
    # each side; two 90 bends at r = 3.5 x 0.625/12
    r = 3.5 * 0.625 / 12
    assert n[0].shape == "U" and n[0].pts[0][2] < n[0].pts[1][2]
    assert n[0].pts[0][1] == pytest.approx(0.41667, abs=1e-5)
    assert n[0].length == pytest.approx(
        9.16667 + 2 * 0.30208 - 2 * r * NINETY, abs=1e-4)
    top, bot = _mark(bars, "invert top"), _mark(bars, "invert bottom")
    # across @ 12, between the n's bends (0.41667 + 3.5 x 0.625/12 =
    # 0.59896) and clear of the returns' hoops (inner leg 1.0 - 0.25 -
    # 0.5/24 = 0.72917, + 0.5/12 = 0.77083): 0.77083 .. 9.22917, span
    # 8.45833 -> 9, off 0.22917: y = 1 .. 9
    assert len(top) == len(bot) == 9
    assert sorted(b.pts[0][1] for b in top) == pytest.approx(
        [1.0 + i for i in range(9)])
    # to 3" clear of the end face, 10.5 - 0.25 - 0.5/24 = 10.22917
    assert top[0].length == pytest.approx(10.22917, abs=1e-5)
    assert bot[0].length == pytest.approx(13.22917, abs=1e-5)  # from -3.0
    # the bottom #4 sits on the k legs (the largest, the #6 b): -0.8333 +
    # 0.25 + 0.75/12 + 0.5/24 = -0.5
    assert bot[0].pts[0][2] == pytest.approx(-0.5, abs=1e-4)


def test_apron_bottom_number_four_laps_the_k_legs():
    bars = _build()[2]
    f = _mark(bars, "apron bottom")
    # #4 @ 12 over the k's run, 0 .. 7.5 (x_cut): 8 stations, off 0.25:
    # 0.25, 1.25 .. 7.25. Each moves beside its nearest left-wall k, on the
    # side away from the right-wall partner: the #6 b (k at 0.04167 +
    # 5/12 i, i = 0..7) less (0.75 + 0.5)/24 = 0.05208; the #5 k (3.25 +
    # 8/12 i, i = 0..6) less (0.625 + 0.5)/24 = 0.04688. The b at 0.04167
    # would put the #4 out of the apron (-0.01042), so it is skipped.
    #   0.25 -> 0.40625; 1.25 -> 1.23958; 2.25 -> 2.07292 (2.48958 is
    #   further); 3.25 -> 3.20313; 4.25 -> 4.53646 (3.86979 is further);
    #   5.25 -> 5.20313; 6.25 -> 6.53646; 7.25 -> 7.20313
    assert [round(b.pts[0][0], 5) for b in f] == pytest.approx(
        [0.40625, 1.23958, 2.07292, 3.20313, 4.53646, 5.20313, 6.53646,
         7.20313], abs=1e-5)
    # cover to cover across, 3" clear of each side face: 10 - 2 x (0.25 +
    # 0.5/24) = 9.45833; in the k layer, 3" clear: -0.83333 + 0.25 +
    # 0.5/24 = -0.5625
    assert all(b.size == 4 and b.length == pytest.approx(9.45833, abs=1e-5)
               for b in f)
    assert all(p[2] == pytest.approx(-0.5625) for b in f for p in b.pts)
    # each touches its k: (k db + 0.5)/2 apart, and laps both walls' legs
    k_left = [b for b in _mark(bars, "k") if "left" in b.host]
    for b in f:
        k = min(k_left, key=lambda k: abs(k.pts[0][0] - b.pts[0][0]))
        assert k.pts[0][0] - b.pts[0][0] == pytest.approx(
            (k.size / 8 + 0.5) / 24)
        assert b.pts[0][1] < k.pts[2][1] and b.pts[1][1] > 10 - 5.75


def test_cutoff_hoops_and_longitudinals():
    bars = _build()[2]
    hoops = _mark(bars, "hoop")
    # tops under the invert top #4 (-c - 0.625/12 - 0.5/24 = -0.23958):
    # -0.28125; bottoms 3" clear, -4 + 0.25 + 0.5/24 = -3.72917; legs 3"
    # clear, 0.27083 and 0.72917 across: 0.45833 x 3.44792. Perimeter
    # 7.8125, plus a 0.5 tail, four 90 bends at r = 3.5 x 0.5/12
    r = 3.5 * 0.5 / 12
    assert hoops[0].length == pytest.approx(7.8125 + 0.5 - 4 * r * NINETY,
                                            abs=1e-6)
    assert {round(p[2], 5) for p in hoops[0].pts[:5]} == {-0.28125, -3.72917}
    # end wall: midway between the invert's #4 (1 .. 9), 1.5 .. 8.5: 8
    end = [b for b in hoops if abs(b.pts[0][1] - b.pts[2][1]) < 1e-9]
    assert sorted(b.pts[0][1] for b in end) == pytest.approx(
        [1.5 + i for i in range(8)])
    # each return: from 7.5 + 0.25 + 0.5/12 (a hairpin beside the hoop) +
    # 0.5/24 = 7.8125, each as far as 12" Max allows clear of the bars
    # down through it, by 0.5/12 + 0.5/24 + their radius (the n's 0.0885;
    # the #4 verticals' and L legs' less): 7.8125 (n at 7.92448, 0.112
    # off), 8.8125 (n 8.67448, 0.138; L 8.23698; vertical 9.0); 9.8125
    # passes the end wall's inner face (9.5), so two
    ret = sorted({round(b.pts[0][0], 5) for b in hoops} - {9.77083})
    assert ret == pytest.approx([7.8125, 8.8125])
    assert len(hoops) == 8 + 2 * 2
    lon = _mark(bars, "cutoff longitudinal")
    # rows from the hoops' bottom bend, -3.72917 + 0.14583 = -3.58333, to
    # under the invert bottom #4, -0.5 - 0.04167 = -0.54167 (lower than the
    # top bend's -0.42708): 3.04167 at 12 Max, 5 rows. A row is two U
    # bars, round the end wall and both returns, inside the hoops' legs:
    # 0.3125 and 0.6875 off the outside faces, from 3" clear of the
    # returns' start (7.77083). Outer: 2 x (10.1875 - 7.77083) + (10 -
    # 0.625) = 14.20833; inner: 2 x (9.8125 - 7.77083) + (10 - 1.375) =
    # 12.70833; each two 90 bends
    assert len(lon) == 5 * 2 and all(b.shape == "U" for b in lon)
    assert sorted({round(b.pts[0][2], 5) for b in lon}) == pytest.approx(
        [-3.58333 + i * 3.04167 / 4 for i in range(5)], abs=1e-5)
    assert sorted({round(b.length, 4) for b in lon}) == pytest.approx(
        [12.70833 - 2 * r * NINETY, 14.20833 - 2 * r * NINETY], abs=1e-4)
    pins = _mark(bars, "hairpin")
    assert len(pins) == 2 * len(hoops)
    # inside the longitudinals: 0.3125 + 0.5/12 = 0.35417 off each face,
    # so 1.0 - 2 x 0.35417 = 0.29167 across; 2'-0" legs from the hoops'
    # top; two 90 bends at r = 3.5 x 0.5/12
    assert pins[0].length == pytest.approx(
        2.0 + 0.29167 + 2.0 - 2 * r * NINETY, abs=1e-4)


def _segments(bar):
    """The bar's centreline as straight pieces, its bends in 16 chords."""
    v, segs, _ = fillet_polyline(bar.pts, bar.bend_r)
    out = []
    for s in segs:
        if s[0] == "line":
            out.append((v[s[1]], v[s[2]]))
        else:
            prev = v[s[1]]
            for p in arc_points_3d(v[s[1]], v[s[2]], v[s[3]], 16):
                out.append((prev, p))
                prev = p
    a = np.array(out, dtype=float)
    return a[:, 0], a[:, 1]


def _gap(p0, p1, q0, q1):
    """The least distance between any segment p0-p1 and any q0-q1
    (Ericson, Real-Time Collision Detection 5.1.9)."""
    d1 = (p1 - p0)[:, None]
    d2 = (q1 - q0)[None]
    r = p0[:, None] - q0[None]
    a = (d1 * d1).sum(-1)
    e = (d2 * d2).sum(-1)
    b = (d1 * d2).sum(-1)
    c = (d1 * r).sum(-1)
    f = (d2 * r).sum(-1)
    den = a * e - b * b
    s = np.where(den > 1e-15, np.clip((b * f - c * e) / np.maximum(den, 1e-15),
                                      0, 1), 0.0)
    t = (b * s + f) / e
    s = np.where(t < 0, np.clip(-c / a, 0, 1),
                 np.where(t > 1, np.clip((b - c) / a, 0, 1), s))
    t = np.clip(t, 0, 1)
    d = r + d1 * s[..., None] - d2 * t[..., None]
    return float(np.sqrt((d * d).sum(-1)).min())


@pytest.mark.parametrize("hw, row", [
    (HW, ROW),
    # 10' x 10', 10" walls: the inside face over the return's cage
    (dict(HW, box=dict(HW["box"], span_ft=10.0, height_ft=10.0,
                       roof_t_ft=0.833, wall_t_ft=0.833, invert_t_ft=0.833,
                       a_bar="#6@6", b_bar="#6@6", B_ft=6.0, e_bar="#4@8"),
          top_h_ft=10.0, n_steps=9), dict(ROW, k_bar="#5@7")),
    # 14' x 12', 1'-6" rises: the table's k past the box's b
    (dict(HW, box=dict(HW["box"], span_ft=14.0, height_ft=12.0,
                       roof_t_ft=1.0, invert_t_ft=1.0, a_bar="#7@8",
                       b_bar="#7@6", B_ft=8.0),
          top_h_ft=12.5, rise_ft=1.5), dict(ROW, k_bar="#5@4")),
    # 10 1/2" walls: e over the return's hoops, outside its longitudinals
    (dict(HW, box=dict(HW["box"], wall_t_ft=0.875, B_ft=5.5)), ROW),
    # 9" walls, 1'-6" rises: e down through the return's cage
    (dict(HW, box=dict(HW["box"], wall_t_ft=0.75, B_ft=5.5), top_h_ft=8.5,
          rise_ft=1.5, n_steps=5), ROW),
    # a lower first step: the top #5's legs into the cage's corner
    (dict(HW, top_h_ft=7.75), ROW),
], ids=["8x8", "10x10-thin", "14x12", "8x8-10.5in", "8x8-9in-steep",
        "8x8-low"])
def test_no_two_bars_overlap(hw, row):
    bars = type_e(hw, row)[2]
    segs = [_segments(b) for b in bars]
    lo = [np.minimum(p, q).min(0) for p, q in segs]
    hi = [np.maximum(p, q).max(0) for p, q in segs]
    tol = 0.02 / 12                     # in contact is not an overlap
    hits = []
    for i, j in itertools.combinations(range(len(bars)), 2):
        need = (bars[i].size + bars[j].size) / 8 / 24
        if (lo[i] > hi[j] + need).any() or (lo[j] > hi[i] + need).any():
            continue
        g = _gap(*segs[i], *segs[j])
        if g < need - tol:
            hits.append((bars[i].mark, bars[j].mark, round(g * 12, 3)))
    assert not hits


def test_no_dowels_no_spacers_no_footing():
    _te, prisms, bars = _build()
    assert not any(b.mark in ("dowel", "spacer") for b in bars)
    assert not any("footing" in p.name for p in prisms)


def test_every_bar_point_is_inside_the_concrete():
    te, _prisms, bars = _build()
    for b in bars:
        for x, y, z in b.pts:
            assert -3.0 - 1e-9 <= x <= te.L - 1e-9, (b.mark, x)
            assert 0 < y < te.W, (b.mark, y)
            assert -4.0 < z < te.parapet_top, (b.mark, z)


@pytest.mark.parametrize("key, value, match", [
    ("rise_ft", 1.75, "1'-0\" to 1'-6\""),
    ("n_steps", 2, "at least 3"),
    ("top_h_ft", 9.0, "above the box roof"),
    ("hairpin_leg_ft", 3.6, "out of the cutoff's bottom"),
])
def test_refuses_what_d85_does_not_allow(key, value, match):
    with pytest.raises(ValueError, match=match):
        type_e(dict(HW, **{key: value}), ROW)


@pytest.mark.parametrize("key", ["L_spacing_in", "hairpin_leg_ft",
                                 "top_h_ft"])
def test_no_defaults_for_what_d85_does_not_dimension(key):
    hw = {k: v for k, v in HW.items() if k != key}
    with pytest.raises(ValueError, match=key):
        TypeE.from_params(hw, ROW)


def test_no_default_for_the_box_s_b():
    for key in ("b_bar", "B_ft"):
        hw = dict(HW, box={k: v for k, v in HW["box"].items() if k != key})
        with pytest.raises(ValueError, match=f"box.{key}"):
            TypeE.from_params(hw, ROW)


@pytest.mark.parametrize("B", [1.0, 9.8])
def test_the_b_leg_reaches_past_the_wall_inside_the_apron(B):
    # T2 1.0 < B <= W - 3" = 9.75
    with pytest.raises(ValueError, match='"B"'):
        type_e(dict(HW, box=dict(HW["box"], B_ft=B)), ROW)


def test_spans_ten_and_over_halve_the_n_spacing():
    hw = dict(HW, box=dict(HW["box"], span_ft=10.0))
    n = _mark(type_e(hw, ROW)[2], "n")
    # 0.1875 over 0 .. 10.25: 54.67 -> 55
    assert len(n) == 55
