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
import math

import pytest

from bimforge.author.wingwall_type_e import TypeE, type_e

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
    # 7.5 .. 10.3333 (end less c) @ 12: span 2.8333 -> 3, off 0.4167:
    # x = 7.9167, 8.9167, 9.9167, all past the last k (7.25)
    assert len(bars) == 2 * 3
    xs = sorted({round(b.pts[0][0], 4) for b in bars})
    assert xs == pytest.approx([7.9167, 8.9167, 9.9167])
    # a 1-in-6 crank in the apron (the user's ruling) takes the bar from
    # the wall's line, c + #5 k/2 = 0.19271 in, to 3" clear in the cutoff,
    # 0.25 + 0.5/24 = 0.27083 in: 0.078125 over a 6 x 0.078125 = 0.46875
    # rise, done by the cutoff's top (-0.83333), so it starts at -0.36458
    b = next(b for b in bars if abs(b.pts[0][0] - 7.91667) < 1e-4
             and "left" in b.host)
    assert [p[1] for p in b.pts] == pytest.approx(
        [0.270833, 0.270833, 0.192708, 0.192708], abs=1e-6)
    assert [p[2] for p in b.pts[:3]] == pytest.approx(
        [-3.729167, -0.833333, -0.364583], abs=1e-6)
    # 3" clear over the cutoff's bottom: -4 + 0.25 + 0.5/24 = -3.72917.
    # x 7.9167 is in step 6 (top 3), so up to 3 - 0.16667 = 2.83333:
    #   2.89583 (cutoff) + hypot(0.078125, 0.46875) = 0.47522 (crank)
    #   + 2.83333 + 0.36458 = 3.19792 (wall) = 6.56897, less two bends of
    #   atan(1/6) at r = 3.5 x 0.5/12: 2 r tan(t/2) - r t each
    # x 9.9167 is in step 7 (top 2): 1 ft less
    r, t = 3.5 * 0.5 / 12, math.atan(1 / 6)
    bend = 2 * r * math.tan(t / 2) - r * t
    by_x = {round(b.pts[0][0], 4): b.length for b in bars}
    assert by_x[7.9167] == pytest.approx(
        2.895833 + math.hypot(0.078125, 0.46875) + 3.197917 - 2 * bend,
        abs=1e-5)
    assert by_x[9.9167] == pytest.approx(by_x[7.9167] - 1.0, abs=1e-9)


def test_e_bars_box_spacing_in_the_first_two_steps():
    bars = _mark(_build()[2], "e")
    # first two steps, 0 .. 3.0 @ 6" (the box's e): 3.0/0.5 + 1 = 7;
    # then 3.0 .. 10.3333 @ 12: span 7.3333 -> 8 (off 0.1667, from 3.1667)
    assert len(bars) == 2 * (7 + 8)
    # the inside face is 0.8333 off the outside, past the 1'-0" return's
    # 0.75 inside its cover: every e stops 3" clear over the apron bottom,
    # -0.8333 + 0.25 + 0.5/24 = -0.5625. At x = 0 (top 8):
    # 7.8333 + 0.5625 = 8.3958
    at0 = [b for b in bars if abs(b.pts[0][0]) < 1e-9]
    assert len(at0) == 2
    assert at0[0].length == pytest.approx(8.39583, abs=1e-4)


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
    b = bars[0]
    db = 0.875 / 12
    # the inner-corner line z = 8 - x/1.5; the first L sits c + db/2 =
    # 0.203125 under it, square: z = 8 - 0.203125 x sqrt(3.25)/1.5 - x/1.5
    z0 = 8 - (C + db / 2) * math.sqrt(3.25) / 1.5
    # upper end: a standard 90 hook (12 db = 0.875), square to the slope
    # and turned down, its tail reaching the D82 parapet's far face, 1'-0"
    # into the box, less c: x_far = -1 + c + db/2 = -0.796875; the tail runs
    # along (-1, -1.5)/sqrt(3.25), so the corner is 0.875/sqrt(3.25) =
    # 0.485363 further out, at -0.311512
    x_far = -1.0 + C + db / 2
    x_up = x_far + 0.875 / math.sqrt(3.25)
    # low end: the wall's end less c
    x_lo = 10.5 - C - db / 2                            # 10.296875
    assert b.pts[0][0] == pytest.approx(x_far)
    assert b.pts[1][0] == pytest.approx(x_up)
    assert b.pts[1][2] == pytest.approx(z0 - x_up / 1.5)
    assert b.pts[2][2] == pytest.approx(z0 - x_lo / 1.5)
    # the hook turns 90 degrees: the tail is square to the slope
    tail = (b.pts[0][0] - b.pts[1][0], b.pts[0][2] - b.pts[1][2])
    down = (b.pts[2][0] - b.pts[1][0], b.pts[2][2] - b.pts[1][2])
    assert tail[0] * down[0] + tail[1] * down[1] == pytest.approx(0, abs=1e-9)
    assert math.hypot(*tail) == pytest.approx(0.875)
    # the hook, the slope, then the 1'-6" leg down at the end
    slope = (x_lo - x_up) * math.sqrt(3.25) / 1.5       # 12.7477
    r = 3.5 * db
    t_low = math.atan(1.5)                    # down-slope, then straight down
    cut = r * NINETY + 2 * r * math.tan(t_low / 2) - r * t_low
    assert b.length == pytest.approx(0.875 + slope + 1.5 - cut, abs=1e-6)
    # the next L is 6" further under the slope
    assert bars[1].pts[1][2] == pytest.approx(
        b.pts[1][2] - 0.5 * math.sqrt(3.25) / 1.5)


def test_a_slope_bar_that_leaves_the_concrete_is_refused():
    # T2 = 1'-6", L bars 12" apart: W = 11; the L line is y_in - e/2 -
    # #4 - L/2 = (1.5 - 0.16667 - 0.02083) - 0.02083 - 0.04167 - 0.03646 =
    # 1.21354 in, its face 1.25 > the return's 1.0 - 0.25: not over it, so
    # the slope must keep 3" over the apron bottom until 3" (plus db/2)
    # inside the end wall, x = 9.5 + 0.25 + 0.03646 = 9.78646. The third L
    # sits 0.20313 + 2 x 1.0 = 2.20313 under the corner line:
    # z0 = 8 - 2.20313 x sqrt(3.25)/1.5 = 5.35219; z(9.78646) - db/2 =
    # 5.35219 - 6.52431 - 0.03646 = -1.20857, under -0.83333 + 0.25
    hw = dict(HW, box=dict(HW["box"], wall_t_ft=1.5), L_spacing_in=12.0)
    with pytest.raises(ValueError, match="slope bar 3 leaves the concrete"):
        type_e(hw, ROW)
    # the second, 1.20313 under: z0 = 6.55402; 6.55402 - 6.52431 - 0.03646
    # = -0.00675, still over -0.58333; with two L the wall builds
    type_e(hw, dict(ROW, L_each_wall=2))


def test_two_number_five_along_the_top_outside():
    bars = _mark(_build()[2], "top")
    assert len(bars) == 2 * 2 and all(b.size == 5 for b in bars)


def test_apron_n_and_invert_bars():
    bars = _build()[2]
    n = _mark(bars, "n")
    # spans under 10': the a spacing, 4 1/2" (0.375), over 0 .. 10.25
    # (L less 3"): 10.25 / 0.375 = 27.33 -> 28
    assert len(n) == 28 and n[0].size == 5
    # the box's a with 90 legs: straight across the top mat, each end down
    # inside the wall's largest k (the #6 b), c + 0.75/12 + 0.625/24 =
    # 0.25521 off each outside face, so 10 - 2 x 0.25521 = 9.48958 across;
    # down from the axis, -c - 0.625/24 = -0.19271, to the #6 k legs' top,
    # -0.8333 + 0.25 + 0.75/12 + 0.625/24 = -0.49479: 0.30208 each side;
    # two 90 bends at r = 3.5 x 0.625/12
    r = 3.5 * 0.625 / 12
    assert n[0].shape == "U" and n[0].pts[0][2] < n[0].pts[1][2]
    assert n[0].length == pytest.approx(
        9.48958 + 2 * 0.30208 - 2 * r * NINETY, abs=1e-4)
    top, bot = _mark(bars, "invert top"), _mark(bars, "invert bottom")
    # across 0.1667 .. 9.8333 @ 12: span 9.6667 -> 10 a layer
    assert len(top) == len(bot) == 10
    assert top[0].length == pytest.approx(10.25)             # 0 .. 10.25
    assert bot[0].length == pytest.approx(13.25)             # -3.0 .. 10.25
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
    # cover to cover across: 10 - 2 x 0.25 = 9.5, in the k layer, 3" clear:
    # -0.83333 + 0.25 + 0.5/24 = -0.5625
    assert all(b.size == 4 and b.length == pytest.approx(9.5) for b in f)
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
    # a station keeps its two hairpins, a #4 either side of the hoop, inside
    # the 3": 0.25 + 0.5/12 + 0.5/24 = 0.3125 off a face. End wall: 0.3125
    # .. 9.6875 @ 12, span 9.375 -> 10; each return 7.8125 .. 9.5 -> 2
    assert len(hoops) == 10 + 2 * 2
    # inside 3" all round (axis 3.25" in): 0.4583 across, from -0.1875
    # (c + db/2 under the apron top) to -3.7292: 3.5417 deep. Perimeter
    # 8.0, plus a 0.5 tail, four 90 bends at r = 3.5 x 0.5/12
    r = 3.5 * 0.5 / 12
    assert hoops[0].length == pytest.approx(8.0 + 0.5 - 4 * r * NINETY,
                                            abs=1e-6)
    lon = _mark(bars, "cutoff longitudinal")
    # 3.5417 deep at 12 Max: ceil(3.5417) + 1 = 5 rows; a row has 2 along
    # the end wall and 2 along each return
    assert len(lon) == 5 * (2 + 2 * 2)
    assert sorted({round(b.length, 4) for b in lon}) == [2.5, 9.5]
    pins = _mark(bars, "hairpin")
    assert len(pins) == 2 * len(hoops)
    # inside the hoop and the longitudinals: 0.27083 + 0.5/24 + 0.5/12 +
    # 0.5/24 = 0.35417 off each face, so 1.0 - 2 x 0.35417 = 0.29167
    # across; 2'-0" legs; two 90 bends at r = 3.5 x 0.5/12
    r = 3.5 * 0.5 / 12
    assert pins[0].length == pytest.approx(
        2.0 + 0.29167 + 2.0 - 2 * r * NINETY, abs=1e-4)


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
