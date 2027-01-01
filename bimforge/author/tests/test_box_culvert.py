import math
import uuid
from collections import Counter

import numpy as np
import pytest
from bimforge.author.box_culvert_rebar import BoxCage, min_clear, seg_gap
from bimforge.author.box_section import BoxCulvertSection
from bimforge.author.families.box_culvert import build
from bimforge.author.gate import run_pre
from bimforge.author.primitives import arc_points_3d, fillet_polyline
from bimforge.author.project import ProjectContext

CTX = ProjectContext(name="bc", guid_ns=uuid.UUID(int=9))
IN = 1.0 / 12.0

# Real D80 single 8x5 rows (10' and 20' cover) and D81 double 8x5 (10'), as
# the example tables file carries them.
_S10 = {"wall_t_ft": 0.5833, "top_slab_ft": 0.7917, "bot_slab_ft": 0.7083,
        "a": "#6@5", "b": "#6@5", "e": "#4@9", "B_ft": 3.3333, "i": "11-#4",
        "conc_cf_lf": 19.6, "lb_per_lf": 229}
_S20 = {"wall_t_ft": 0.7917, "top_slab_ft": 0.9583, "bot_slab_ft": 1.0833,
        "a": "#6@4.5", "b": "#5@4.5", "e": "#4@8", "B_ft": 2.6667,
        "i": "#4@12", "conc_cf_lf": 27.5, "lb_per_lf": 210}
_D10 = {"wall_t_ft": 0.625, "top_slab_ft": 0.7917, "bot_slab_ft": 0.875,
        "interior_wall_t_ft": 0.5, "a": "#5@5.5", "b": "#5@5", "e": "#4@11",
        "f": "#7@5", "h": "#4@6.5", "B_ft": 3.6667, "Bm_ft": 4.1667,
        "i": "13-#4", "conc_cf_lf": 38.3, "lb_per_lf": 388}
TABLE = {
    "single": {"8x5": {"covers": {10: _S10, 20: _S20}}},
    "double": {"8x5": {"covers": {10: _D10}}},
}

PARAMS = {
    "tables": TABLE,
    "culverts": [{"name": "C1", "cells": 1, "span_ft": 8.0, "height_ft": 5.0,
                  "earth_cover_ft": 10.0, "barrel_length_ft": 20.0}],
}


def _cage(cells=1, cover=10.0, length=20.0, table=TABLE, size=(8.0, 5.0)):
    sec = BoxCulvertSection(cells, *size, cover, table)
    return BoxCage(sec, length)


def _pack():
    from bimforge import caltrans
    return caltrans.load_table("d80-box-culvert")


def _marks(bars, mark):
    return [b for b in bars if b.mark == mark]


def test_single_box_concrete_volume():
    m = build(PARAMS, CTX)
    conc = m.element("C1 box culvert barrel")
    # area = 9.1666*6.5 - 40 = 19.583 sf ; x 20 ft barrel
    assert conc.quantities["volume_cf"] == pytest.approx(19.583 * 20.0, abs=0.5)
    assert run_pre(m).passed


def test_missing_params_raises():
    with pytest.raises(ValueError, match="missing"):
        build({"tables": TABLE}, CTX)


def test_every_bar_is_its_own_element():
    m = build(PARAMS, CTX)
    bars = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    # one element a bar, each counted once with its own length and weight.
    # Transverse: b 96, e 54 (the tests below); a at the b's stations,
    # 2.375" to 237.625", 48 a line, roof and invert 96 (its hooks lean
    # along the barrel and stay on it). Longitudinal, #4 @ 12 Max: H = 78",
    # W = 109.9992"
    #   corners: 3-#4 inside each hook's bend, 12: the left roof's at
    #     (5.75, 71.4996) against the a's body, (3.75, 73.2498) its middle
    #     and (5.75, 75.0) its return, the invert's (5.75, 5.4996), (3.75,
    #     4.2498), (5.75, 3.0)
    #   outside walls: the column 2 + 2*0.375 + 0.25 = 3.0" in, z 6.1246 +
    #     0.625 = 6.7496" to 70.8746 - 0.625 = 70.2496" (63.5"), its end
    #     bars within 12" of each corner's body and middle bars: 7 spaces
    #     of 9.0714" leave the top 12.095" from the roof's middle
    #     (hypot(0.75, 73.2498 - 61.1782)); 8 of 7.9375": the first at
    #     14.6871", 10.464" from the invert's middle (hypot(0.75, 10.4373)),
    #     the last at 62.3121", 10.963" from the roof's: 7 a wall, 14
    #   outside slabs: from the returns, x 5.75" to 104.2492" at z 75.0"
    #     (3.0"), 98.4992", within 12" of each corner's middle and return:
    #     9 spaces of 10.944" leave the first 13.06" from the roof's middle
    #     (hypot(16.694 - 3.75, 1.7502)); 10 of 9.8499": 11.978", 9 a
    #     slab, 18
    #   inside walls: 6.7496" to 70.2496", 63.5/12 = 5.29 -> 6 spaces, 7
    #     a wall, 14
    #   roof 17 (the i's, below); invert 96/12 = 8 spaces, 9
    # 96 + 54 + 96 + 12 + 14 + 18 + 14 + 17 + 9 = 330
    assert len(bars) == 330
    assert all(e.quantities["count"] == 1 for e in bars)
    b1 = m.element("C1 box culvert reinforcing b #6 1")
    # #6 at 1.502 lb/ft (BAR_PROPS)
    assert b1.quantities["weight_lb"] == pytest.approx(
        b1.quantities["length_ft"] * 1.502)
    assert b1.description == "#6 b" and b1.bar_size == 6
    assert run_pre(m).passed


def test_b_bar_length_and_count():
    bars = _cage().bars()
    b = _marks(bars, "b")
    # #6: db 0.75", r 0.375", bend R = (6db/2 + db/2) = 3.5*0.75 = 2.625"
    # centreline at 2 + 0.375 = 2.375" off each face; H = 5 + 0.7917 +
    # 0.7083 = 6.5 ft = 78"; legs to B = 3.3333 ft = 39.9996"
    #   legs 39.9996 - 2.375 = 37.6246" each, upright 78 - 2*2.375 = 73.25"
    #   polyline 2*37.6246 + 73.25 = 148.4992"
    #   two 90 bends, each 2R - pi*R/2 = 2.625*(2 - pi/2) = 1.12665" shorter
    #   148.4992 - 2.2533 = 146.2459"
    assert b[0].length * 12 == pytest.approx(146.2459, abs=1e-3)
    # stations 2.375" to 240 - 2.375 = 237.625": 235.25 / 5 = 47.05 -> 48
    # a side, both walls
    assert len(b) == 96


def test_e_bars_between_the_a_mats():
    e = _marks(_cage().bars(), "e")
    # #4, r 0.25": x = wall 6.9996 - 2 - 0.25 = 4.7496" in from the face
    # z from the invert's a (8.4996 - 2 - 0.375 = 6.1246") + 0.375 + 0.25
    #   = 6.7496" to the roof's a (78 - 9.5004 + 2.375 = 70.8746") - 0.625
    #   = 70.2496": 63.5" long
    x0 = sorted(b.pts[0][0] * 12 for b in e)[0]
    assert x0 == pytest.approx(4.7496, abs=1e-3)
    assert e[0].pts[0][2] * 12 == pytest.approx(6.7496, abs=1e-3)
    assert e[0].length * 12 == pytest.approx(63.5, abs=1e-3)
    # stations 2.25" to 237.75": 235.5 / 9 = 26.2 -> 27 a wall
    assert len(e) == 54


def _hooked(bars):
    """The 180-hooked a's (six points: each end's return, bend and run)."""
    return [b for b in _marks(bars, "a") if len(b.pts) == 6]


def test_small_span_a_hooks_lean_into_the_mat():
    # the owner's rulings: a 180 hook's return lies in the slab's outer mat
    # at cover, against the b's leg; too tall for the slab at ACI's least
    # bend (#6: R = 3.5*0.75 = 2.625"), it leans along the barrel just
    # enough (D82), and no further. _S10 (8x5 @10), H = 78":
    # roof: a at 70.8746", return at 78 - 2 - 0.375 = 75.625": D = 4.7504"
    #   < 2R = 5.25": sqrt(5.25^2 - 4.7504^2) = sqrt(4.9962) = 2.2352" along
    # invert: a at 6.1246", return at 2.375": D = 3.7496": sqrt(27.5625 -
    #   14.0595) = 3.6746" along. On main they tilt under the far face's
    #   longitudinals, the roof's 3.9128" along
    hooks = _hooked(_cage(length=4.0).transverse())
    got = {(round(b.pts[0][2] * 12, 4),
            round(abs(b.pts[0][1] - b.pts[2][1]) * 12, 4)) for b in hooks}
    assert got == {(75.625, 2.2352), (2.375, 3.6746)}
    # each on the least bend
    assert {round(b.bend_r * 12, 4) for b in hooks} == {2.625}


def test_small_span_a_hooks_stand_where_they_fit():
    # 20' row: H = 5 + 0.9583 + 1.0833 = 7.0416 ft = 84.4992"; #5 b, #6 a
    # roof: a at 84.4992 - 11.4996 + 2.375 = 75.3746", return at 84.4992 -
    #   2.375 = 82.1242": D = 6.7496" >= 2R = 5.25", so it stands, bent on
    #   D/2 = 3.3748"
    # invert: a at 12.9996 - 2.375 = 10.6246", return at 2.375": D =
    #   8.2496", R = 4.1248". On main they stand on the least bend, 2.625"
    hooks = _hooked(_cage(cover=20.0, length=4.0).transverse())
    assert all(p[1] == b.pts[0][1] for b in hooks for p in b.pts)
    got = {(round(b.pts[0][2] * 12, 4), round(b.bend_r * 12, 4))
           for b in hooks}
    assert got == {(82.1242, 3.3748), (2.375, 4.1248)}


def test_a_180_hook_length():
    a = _hooked(_cage(cover=20.0, length=4.0).transverse())
    # 20' row, a #6: the roof's hook stands on R = D/2 = 3.3748"
    # (test_small_span_a_hooks_stand_where_they_fit), extension max(4*0.75,
    # 2.5) = 3.0" (ACI 318-19 25.3.1). W = 96 + 2*9.5004 = 115.0008". Its
    # leg at the column line, just inside the b #5: 2 + 2*0.3125 + 0.375 =
    # 3.0" in from each face (the owner's ruling), 115.0008 - 6 = 109.0008"
    # between; the return 3.0 + 3.3748 + 3.0 = 9.3748" in
    roof = next(b for b in a if b.pts[0][2] * 12 > 42)
    xs = [p[0] * 12 for p in roof.pts]
    assert xs == pytest.approx([9.3748, 3.0, 3.0, 112.0008, 112.0008,
                                105.626], abs=1e-3)
    # polyline: 109.0008 + 2*(2R = 6.7496 up + R + 3.0 = 6.3748 back) =
    # 135.2496"; four 90 bends, each R(2 - pi/2) = 3.3748*0.429204 =
    # 1.448478" shorter (the two at an end make the semicircle):
    # 135.2496 - 5.793912 = 129.4557"
    assert roof.length * 12 == pytest.approx(129.4557, abs=1e-3)
    # the return 3.0" straight past the semicircle, as ACI has it
    assert (xs[0] - xs[1]) - 3.3748 == pytest.approx(3.0, abs=1e-3)


def test_an_a_line_closer_than_the_clearance_is_refused():
    # a's at 1": two parallel #6 a's in one layer stand 0.75 + 2.25 =
    # 3.0" apart at least (min_clear), so the second can stand nowhere
    # back toward the first (the owner's ruling: spacing is a maximum).
    # On main the tilted hooks were refused for meeting the next a
    t = {"single": {"8x5": {"covers": {10: {**_S10, "a": "#6@1"}}}}}
    with pytest.raises(ValueError, match="no room for the a bar"):
        _cage(table=t, length=4.0).transverse()


def test_big_span_a_legs_at_the_column_line_into_the_mat():
    pack = _pack()
    c = BoxCage(BoxCulvertSection(1, 10.0, 5.0, 10.0, pack), 4.0)
    # 10x5 at 10': walls 0.7083, slabs 0.8333, a #6, b #5
    # H = 6.6666 ft = 79.9992", W = 11.4166 ft = 136.9992"
    # the owner's rulings: each leg at the column line, just inside and
    #   touching the b's leg, 2 + 2*0.3125 + 0.375 = 3.0" in, and up into
    #   the outer mat at cover, 79.9992 - 2 - 0.375 = 77.6242"; the a
    #   itself at 79.9992 - 9.9996 + 2.375 = 72.3746" (the legs lean along
    #   the barrel, clear of the b's bend at their station). On main the
    #   legs stand inside the corner bar, 4.5" in, under the far face's
    #   longitudinals
    a = _marks(c.transverse(), "a")
    roof = [b for b in a if b.pts[1][2] * 12 > 40]
    assert {tuple((round(p[0] * 12, 4), round(p[2] * 12, 4)) for p in b.pts)
            for b in roof} == {((3.0, 77.6242), (3.0, 72.3746),
                                (133.9992, 72.3746), (133.9992, 77.6242))}


def _longs(bars, name):
    return [b for b in bars if b.mark == f"{name} longitudinal"]


def test_corner_bars_three_small_one_big():
    small = _cage().bars()
    assert len(_longs(small, "corner")) == 12       # 3-#4 at 4 corners
    big = BoxCage(BoxCulvertSection(1, 10.0, 5.0, 10.0, _pack()), 20.0).bars()
    assert len(_longs(big, "corner")) == 4          # #4 at 4 corners


def test_i_bars_the_tables_number_over_the_roofs_middle():
    c = _cage()
    roof = _longs(c.bars(), "roof")
    # S = 96": S/4 = 24" each side at #4 @ 12 Max to S/4 (0, 12, 24, the
    # user's ruling), 11 i over the middle 48" (24 + 48/22 = 26.18" on),
    # then 72, 84, 96: 3 + 11 + 3 = 17
    assert len(roof) == 17
    x_in = 0.5833 * 12                             # the cell's left face
    mid = [b for b in roof if 25 < b.pts[0][0] * 12 - x_in < 71]
    assert len(mid) == 11
    # the S/4 #4 stands back from 24" by what it lacks of min_clear from the
    # first i (the owner's ruling): 26.1818 - 2.75 = 23.4318"; and the right
    # side's mirror, 96 - 23.4318 = 72.5682"
    xs = sorted(round(b.pts[0][0] * 12 - x_in, 4) for b in roof)
    assert xs[2] == pytest.approx(23.4318, abs=1e-3)
    assert xs[-3] == pytest.approx(72.5682, abs=1e-3)
    # over 10' of cover, #4 @ 12: 96/12 = 8 spaces, 9 bars
    assert len(_longs(_cage(cover=20.0).bars(), "roof")) == 9


def _face_gaps(cage):
    """The widest gap, inches, between neighbouring longitudinals on each
    face: the outside ring (corners, outside walls and slabs, in order
    round the section's centre), each inside wall's column, each cell's
    roof and invert row, and each cell's inside corners (a roof's or an
    invert's end bar to the inside wall bar nearest it)."""
    longs = [b for b in cage.bars() if b.mark.endswith("longitudinal")]
    xz = {id(b): (b.pts[0][0] * 12, b.pts[0][2] * 12) for b in longs}
    cx, cz = cage.W * 6, cage.H * 6
    ring = sorted((xz[id(b)] for b in longs if b.mark.split()[0] in
                   ("corner", "outside")),
                  key=lambda p: math.atan2(p[1] - cz, p[0] - cx))
    out = {"outside": max(math.dist(p, q)
                          for p, q in zip(ring, ring[1:] + ring[:1]))}
    lines, rows, walls = {}, {}, []
    for b in longs:
        x, z = xz[id(b)]
        if b.mark == "inside wall longitudinal":
            lines.setdefault(("inside wall", round(x, 3)), []).append(z)
            walls.append((x, z))
        elif b.mark in ("roof longitudinal", "invert longitudinal"):
            k = next(k for k in range(cage.cells)
                     if x <= cage.cell_x(k)[1] * 12 + 1e-6)
            lines.setdefault((b.mark.split()[0], k), []).append(x)
            rows.setdefault((b.mark, k), []).append((x, z))
    for (face, _), us in lines.items():
        us.sort()
        out[face] = max(out.get(face, 0.0),
                        max(b - a for a, b in zip(us, us[1:])))
    for ps in rows.values():
        ps.sort()
        out["inside corner"] = max(
            [out.get("inside corner", 0.0)]
            + [min(math.dist(p, q) for q in walls) for p in (ps[0], ps[-1])])
    return out


def test_longitudinals_at_most_12_in_apart_on_every_face():
    # "#4 @ 12 Max" (D80, D81): on every face of every pack row, the
    # outside ring through its corner bars (the user's ruling: each face
    # spaced from the corner bars on the b's bend), the inside walls, and
    # each cell's roof (a #4 at S/4 each side of the i's, the user's
    # ruling) and invert, and round each cell's inside corners, a roof's or
    # an invert's end bar to the inside wall bar nearest it
    pack = _pack()
    over = []
    for group, cells in (("single", 1), ("double", 2)):
        for key, row in pack[group].items():
            S, H = map(float, key.split("x"))
            for cover in row["covers"]:
                cage = BoxCage(BoxCulvertSection(cells, S, H, float(cover),
                                                 pack), 2.0)
                for face, g in _face_gaps(cage).items():
                    if g > 12.0 + 1e-6:
                        over.append((group, key, cover, face, round(g, 3)))
    assert over == []


def _line_gaps(cage, bars):
    """Each transverse line's widest gap along the barrel over its mark's
    tabulated spacing, inches: each wall's b; the roof's and the invert's
    f, long and short together (D81 Note 5); each cell's roof and invert
    a; each wall face's e and h."""
    sp = {"b": cage.b[1], "a": cage.a[1], "e": cage.e[1]}
    if cage.cells > 1:
        sp.update({"f": cage.f[1], "h": cage.h[1]})
    lines = {}
    for b in bars:
        m, p = b.mark.split()[0], b.pts
        if m not in sp:
            continue
        if m == "a":        # its middle run's z and centre (a straight
            q = p[len(p) // 2]  # a's ends may stand in from a b's bend)
            k = (round(q[2], 4), round((p[len(p) // 2 - 1][0] + q[0]) / 2, 1))
        elif m == "b":      # its outside leg's x
            q = p[1]
            k = round(q[0], 4)
        elif m == "f":      # roof or invert (the long f over the short)
            q = p[0]
            k = q[2] > cage.H / 2
        else:               # its face's x
            q = p[0]
            k = round(q[0], 4)
        lines.setdefault((m, k), []).append(q[1] * 12)
    out = []
    for (m, k), ys in lines.items():
        ys.sort()
        g = max([b - a for a, b in zip(ys, ys[1:])] or [0.0])
        out.append((m, k, round(g, 4), sp[m]))
    return out


def test_no_transverse_gap_exceeds_its_marks_spacing():
    # the owner's ruling: a tabulated spacing is a maximum. A bar in the
    # way of an earlier one moves back toward its line's last bar, never
    # forward, the rest of the line spaced from it, so no gap of any line
    # is over its spacing, on every pack row
    pack = _pack()
    over = []
    for group, cells in (("single", 1), ("double", 2)):
        for key, row in pack[group].items():
            S, H = map(float, key.split("x"))
            for cover in row["covers"]:
                cage = BoxCage(BoxCulvertSection(cells, S, H, float(cover),
                                                 pack), 4.0)
                for m, k, g, sp in _line_gaps(cage, cage.transverse()):
                    if g > sp + 1e-6:
                        over.append((group, key, cover, m, k, g, sp))
    assert over == []


def test_every_other_small_span_a_has_no_180_hook():
    # D80 and D81 Note 4: "It is permissible to eliminate the 180° hooks on
    # every other "a" bar" (the owner's ruling: do). In each a line of every
    # 4' thru 8' pack row, in station order, hooked a's (six points: each
    # end's return, bend and run) and straight ones (two) alternate, but
    # for a hook that can't fit moving to the next a (the owner's ruling):
    # two straights there, never three, and never two hooks running
    pack = _pack()
    bad = []
    for group, cells in (("single", 1), ("double", 2)):
        for key, row in pack[group].items():
            S, H = map(float, key.split("x"))
            if S > 8.0:
                continue
            for cover in row["covers"]:
                cage = BoxCage(BoxCulvertSection(cells, S, H, float(cover),
                                                 pack), 4.0)
                lines = {}
                for b in _marks(cage.transverse(), "a"):
                    q, p = b.pts[len(b.pts) // 2], b.pts[len(b.pts) // 2 - 1]
                    lines.setdefault((round(q[2], 4), round(p[0] + q[0], 1)),
                                     []).append((q[1], len(b.pts)))
                for k, got in lines.items():
                    kinds = "".join("H" if n == 6 else "S"
                                    for _, n in sorted(got))
                    if "HH" in kinds or "SSS" in kinds:
                        bad.append((group, key, cover, k, kinds))
    assert bad == []


def test_min_clear_is_aashtos_with_1_5_in_aggregate():
    # AASHTO LRFD 5.10.3.1.1 / Std Specs 52-1.03D (the owner's ruling):
    # clear = max(1.5 db, 1.5 x 1-1/2" aggregate, 1-1/2"). #5: 1.5 x 0.625
    # = 0.9375 < 2.25, so 2.25", centre to centre 2.25 + 0.625 = 2.875";
    # #9: 1.5 x 1.128 = 1.692 < 2.25, so 2.25", #9/#9 cc 2.25 + 1.128 =
    # 3.378"; #5 beside a #9: still 2.25"
    assert min_clear(5, 5) * 12 == pytest.approx(2.25)
    assert (min_clear(5, 5) + 2 * 0.625 / 2 * IN) * 12 == pytest.approx(2.875)
    assert (min_clear(9, 9) + 1.128 * IN) * 12 == pytest.approx(3.378)
    assert min_clear(5, 9) * 12 == pytest.approx(2.25)


def _straights(bar):
    """The straight runs of a bar's filleted centreline, (start, end)."""
    v, segs, _ = fillet_polyline(bar.pts, bar.bend_r)
    return [(np.asarray(v[s[1]], float), np.asarray(v[s[2]], float))
            for s in segs if s[0] == "line"]


def _contact_pair(cage, p, q, sp, sq):
    """The owner's ruled contact pairs (CONTACT_PAIRS), read off the bars:
    b's leg under the long f and the short f against b; the two walls' b's
    where 2B > W; two cells' a's (a double box's interior wall); an a's
    tail against a b: its leg beside the b's vertical, a hook's return along
    the b's top (bottom) leg; spans 4' thru 8', a hook's return against the
    short f, or under the long f."""
    marks = {p.mark, q.mark}
    if marks in ({"b", "f long"}, {"b", "f short"}):
        return True
    if cage.small and marks in ({"a", "f long"}, {"a", "f short"}):
        return True
    side = lambda b: b.pts[1][0] < cage.W / 2          # noqa: E731
    if p.mark == q.mark == "b":
        return 2 * cage.B > cage.W and side(p) != side(q)
    cell = lambda b: np.mean([x for x, _, _ in b.pts]) < cage.W / 2  # noqa
    if p.mark == q.mark == "a":
        return cage.cells > 1 and cell(p) != cell(q)
    return marks == {"a", "b"}


def _too_close(cage, bars):
    """Pairs of transverse bars with a straight run each, parallel (within
    10 deg) and in one layer (their sections touching or overlapping, the
    barrel's direction dropped), closer centre to centre than their radii
    and min_clear: (marks, cc in inches, the rule's cc)."""
    runs = [_straights(b) for b in bars]
    hits = []
    for i in range(len(bars)):
        for j in range(i + 1, len(bars)):
            p, q = bars[i], bars[j]
            rs = (p.dia + q.dia) / 2
            need = rs + min_clear(p.size, q.size)
            for sp in runs[i]:
                for sq in runs[j]:
                    u, w = sp[1] - sp[0], sq[1] - sq[0]
                    cos = abs(u @ w) / (np.linalg.norm(u) * np.linalg.norm(w))
                    if cos < math.cos(math.radians(10.0)):
                        continue
                    d = seg_gap(*(np.array([x]) for x in (*sp, *sq)))
                    if d >= need - 0.02 * IN:
                        continue
                    flat = [np.array([[x[0], 0.0, x[2]]]) for x in (*sp, *sq)]
                    if not seg_gap(*flat) <= rs + 0.02 * IN:
                        continue        # different layers
                    if not _contact_pair(cage, p, q, sp, sq):
                        hits.append((p.mark, q.mark, round(d * 12, 3),
                                     round(need * 12, 3)))
    return hits


@pytest.mark.parametrize("cells,size,cover", [
    (1, (8.0, 4.0), 20.0), (2, (8.0, 6.0), 20.0), (2, (12.0, 9.0), 10.0)])
def test_no_parallel_transverse_pair_under_the_clearance(cells, size, cover):
    # the owner's ruling (AASHTO 5.10.3.1.1): parallel bars in one layer
    # stand min_clear apart, centre to centre their radii more (a #5 pair
    # 2.875", a #9 pair 3.378"); only the ruled contact pairs touch. The
    # 4'-8' rows' a hooks are where it binds; on main the double 12x9's
    # long and short f (#9) share the outer layer 3.25" apart
    cage = BoxCage(BoxCulvertSection(cells, *size, cover, _pack()), 4.0)
    assert _too_close(cage, cage.transverse()) == []


@pytest.mark.parametrize("cells,size,cover", [
    (1, (12.0, 6.0), 10.0), (2, (10.0, 8.0), 10.0)])
def test_no_longitudinal_pair_in_one_mat_under_the_clearance(cells, size,
                                                             cover):
    # #4 @ 12 Max longitudinals in one face's mat: 2 x 0.25 + 2.25 = 2.75"
    # centre to centre at least; the outside ring (corners, outside walls
    # and slabs) is one mat, a corner's drawn group excepted among itself
    # (the owner's ruling: placed as drawn); each inside wall face is its
    # own (an interior wall's two faces are layers across its thickness,
    # AASHTO 5.10.3.1.3: the 8" wall's stand 8 - 2 x 2 - 2 x 0.5 - 0.5 =
    # 2.5" centre to centre, 2.0" clear). On main a row's bars were not
    # kept clear of each other: the roof's S/4 #4 stands 2.4" from the
    # first i
    cage = BoxCage(BoxCulvertSection(cells, *size, cover, _pack()), 4.0)
    ring = ("corner", "outside wall", "outside slab")
    longs = [(b.mark.replace(" longitudinal", ""), b.pts[0])
             for b in cage.bars() if b.mark.endswith("longitudinal")]

    def mat(name, p):
        return ("ring" if name in ring else
                (name, round(p[0], 4)) if name == "inside wall" else name)

    def corner(p):
        return (p[0] < cage.W / 2, p[2] > cage.H / 2)
    bad = []
    for k, (n1, p1) in enumerate(longs):
        for n2, p2 in longs[k + 1:]:
            if mat(n1, p1) != mat(n2, p2):
                continue
            if n1 == n2 == "corner" and corner(p1) == corner(p2):
                continue
            cc = math.hypot(p1[0] - p2[0], p1[2] - p2[2]) * 12
            if cc < 2.75 - 0.02:
                bad.append((n1, n2, round(cc, 3)))
    assert bad == []


def test_a_rows_bars_keep_the_clearance_among_themselves():
    # a row's own bars, not only those of the rows before, stand min_clear
    # apart: #4s 2.75" centre to centre. A row along x with nothing else
    # placed: bars at 0 and 3" stand; at 0 and 2" the second has nowhere
    # to go (back would close the gap further; spacing is a maximum)
    cage = _cage()
    apart = 2.75 * IN

    def walk(pos):
        return cage._walk_row(lambda u: np.array([u, 0.0]), lambda p: True,
                              pos, pos[-1], None, apart)
    assert [p[0] * 12 for p in walk([0.0, 3 * IN])] == pytest.approx([0, 3])
    with pytest.raises(ValueError, match="no room for a longitudinal"):
        walk([0.0, 2 * IN])


@pytest.mark.parametrize("size,cover,leg_x,mat_z,low_z", [
    # single 12x6 @10: b #6, a #7; the leg just inside the b, 2 + 2 x 0.375
    # + 0.4375 = 3.1875" in; in the mat at cover, 94.5 - 2 - 0.4375 =
    # 92.0625" (the invert's 2.4375"); under the slab row, 91.5 - 0.25 -
    # 0.4375 = 90.8125"
    ((12.0, 6.0), 10.0, 3.1875, 92.0625, 90.8125),
    # single 8x4 @20: b #5, a #6; 2 + 2 x 0.3125 + 0.375 = 3.0"; mat
    # 73.5 - 2 - 0.375 = 71.125"; under the slab row 70.625 - 0.25 - 0.375
    # = 70.0" (its hooks there: from za 63.3746" up 2R = 2 x 2.625" =
    # 68.6246", ACI's least bend standing)
    ((8.0, 4.0), 20.0, 3.0, 71.125, 70.0),
])
def test_a_tails_beside_the_b_in_the_mat_or_under_the_slab_row(
        size, cover, leg_x, mat_z, low_z):
    # the owner's rulings: each a tail stands at the column line, just
    # inside and touching the b's vertical leg (D82), and ends in the outer
    # mat at cover, or, where the clearance does not allow, turns under the
    # slab row's longitudinals. On main the tails stand inside the corner
    # bars
    cage = BoxCage(BoxCulvertSection(1, *size, cover, _pack()), 4.0)
    W, H = cage.W * 12, cage.H * 12
    legs, tips = set(), []
    for b in _marks(cage.transverse(), "a"):
        if len(b.pts) == 2:
            continue                       # Note 4's straight a
        legs |= {round(b.pts[1][0] * 12, 4), round(b.pts[-2][0] * 12, 4)}
        tips += [p[2] * 12 for p in (b.pts[0], b.pts[-1])]
    assert legs == {leg_x, round(W - leg_x, 4)}
    for z in tips:
        top = min(z, H - z)                  # in from the nearer face
        # in the mat, or exactly under the slab row; no 2025 pack row's
        # tail reaches the slab row today, every one ends in the mat
        assert (top == pytest.approx(H - mat_z, abs=1e-3)
                or top == pytest.approx(H - low_z, abs=1e-3)), z


def test_small_span_corner_bars_inside_the_hooks_bend():
    # the owner's ruling: spans 4' thru 8', the "3-#4 Typ" sit inside the
    # 180 hook's bend, touching it, against its body, at its bend's middle
    # and against its return. _S20 (8x5 @20): H = 84.4992", W = 115.0008",
    # b #5, a #6 (r 0.375"); the hook's leg 2 + 2 x 0.3125 + 0.375 = 3.0" in
    # roof: a at 75.3746", its return at 84.4992 - 2 - 0.375 = 82.1242":
    #   D = 6.7496" >= 2 x 2.625", so it stands, R = D/2 = 3.3748", about
    #   (6.3748", 78.7494"); the bars a #4 and an a's radius, 0.625", inside:
    #   (6.3748, 75.9996), (3.625, 78.7494), (6.3748, 81.4992)
    # invert: a at 12.9996 - 2.375 = 10.6246", return at 2.375": D =
    #   8.2496", R 4.1248" about (7.1248", 6.4998"): (7.1248, 9.9996),
    #   (3.625, 6.4998), (7.1248, 3.0)
    # the right wall's the mirror, 115.0008 - x. On main they stand on an
    # arc inside the b's bend
    left = [(6.3748, 75.9996), (3.625, 78.7494), (6.3748, 81.4992),
            (7.1248, 9.9996), (3.625, 6.4998), (7.1248, 3.0)]
    want = sorted(left + [(round(115.0008 - x, 4), z) for x, z in left])
    bars = _cage(cover=20.0, length=4.0).bars()
    got = sorted((round(b.pts[0][0] * 12, 4), round(b.pts[0][2] * 12, 4))
                 for b in _longs(bars, "corner"))
    assert got == want


def test_straight_a_ends_clear_of_a_big_bs_bend():
    # the owner's ruling: a straight a ends at the column line or, where
    # that is inside the b's bend, where it clears it, in 1/64" steps.
    # 8x7 @10: b #9 (r 0.564", bent on 8db, R = 4.5 x 1.128 = 5.076"), a #5
    # (r 0.3125"); the column line 2 + 1.128 + 0.3125 = 3.4405" in. The
    # bend's centre 2.564 + 5.076 = 7.64" in, at z 7.64" (the invert) and
    # 101.4996 - 7.64 = 93.8596" (the roof); an end clears it where its
    # distance from the centre is at most 5.076 - (0.564 + 0.3125) + 0.02 =
    # 4.2195" (two bars crossing, in contact at most)
    # invert: a at 8.4996 - 2 - 0.3125 = 6.1871", 1.4529" under: x >=
    #   7.64 - sqrt(4.2195^2 - 1.4529^2) = 3.6785", 0.2380" in, so 16/64 =
    #   0.25" (15/64 leaves it 4.2229" off)
    # roof: a at 101.4996 - 9.0 + 2.3125 = 94.8121", 0.9525" over: x >=
    #   3.5294", 0.0889" in; 6/64 = 0.0938" leaves it 4.2148" off, inside
    #   the bend's 16 chords (each 5.625 deg): 13.06 deg round, its chord's
    #   middle at 14.06, 5.076 cos(2.8125)/cos(1.0) = 5.0707" from the
    #   centre, 0.0053" inside the arc, so 4.2142" at most; 7/64 = 0.1094"
    #   (4.1995"). On main the straight a ends inside the bend
    c = BoxCage(BoxCulvertSection(1, 8.0, 7.0, 10.0, _pack()), 4.0)
    straight = [b for b in _marks(c.transverse(), "a") if len(b.pts) == 2]
    got = {(round(b.pts[0][2] * 12, 4), round(b.pts[0][0] * 12, 4),
            round(c.W * 12 - b.pts[1][0] * 12, 4)) for b in straight}
    assert got == {(6.1871, 3.6905, 3.6905), (94.8121, 3.5499, 3.5499)}


def test_small_span_corner_bars_touch_a_big_b_first():
    # the owner's ruling: a corner bar touches whichever it meets first,
    # the hook or the b. 8x7 @10 roof (above): the hook stands, D = (101.4996
    # - 2 - 0.3125 = 99.1871) - 94.8121 = 4.375" = 2 x 2.1875", about x =
    # 3.4405 + 2.1875 = 5.628"; against its body, 94.8121 + 0.3125 + 0.25 =
    # 95.3746", the b far off. Against its return, 99.1871 - 0.5625 =
    # 98.6246", the bar would be inside the b's bend: it stands down,
    # 1/64" at a time, until 0.564 + 0.25 - 0.01 = 0.804" off it, at most
    # 5.076 - 0.804 = 4.272" from its centre (7.64", 93.8596"): z <=
    # 93.8596 + sqrt(4.272^2 - 2.012^2) = 97.628", the steps from 98.6246"
    # meeting it at 97.6246" (64), 1.0" off the hook. On main they stand on
    # an arc inside the b's bend
    c = BoxCage(BoxCulvertSection(1, 8.0, 7.0, 10.0, _pack()), 4.0)
    body, _, ret = (p * 12 for p in c.hook_corner("roof"))
    assert body == pytest.approx([5.628, 95.3746], abs=1e-4)
    assert ret[0] == pytest.approx(5.628, abs=1e-4)
    assert 97.628 - 1 / 64 < ret[1] <= 97.628


def test_double_box_long_f_over_b_and_short_f():
    # the owner's ruling (D81: the long f drawn above the b's leg): the long
    # f is the outer layer at 2" cover, the b's top leg and the short f
    # directly under it, in contact. _D10: f #7 (0.875"), b #5 (0.625"),
    # H 60 + 9.5004 + 10.5 = 80.0004" (5' and the 0.7917' and 0.875'
    # slabs); long f 80.0004 - 2 - 0.4375 = 77.5629"; b's leg 80.0004 - 2 -
    # 0.875 - 0.3125 = 76.8129"; short f 80.0004 - 2 - 0.875 - 0.4375 =
    # 76.6879"; at the invert the mirror,
    # 2.4375", 3.1875", 3.3125"
    bars = _cage(cells=2, length=4.0).transverse()
    zs = {m: sorted({round(z * 12, 4) for b in _marks(bars, m)
                     for _, _, z in b.pts})
          for m in ("f long", "f short")}
    assert zs["f long"] == [2.4375, 77.5629]
    assert zs["f short"] == [3.3125, 76.6879]
    b = _marks(bars, "b")[0]
    assert sorted({round(p[2] * 12, 4) for p in b.pts}) == [3.1875, 76.8129]


def test_double_box_f_long_and_short_alternate():
    bars = _cage(cells=2).bars()
    fl, fs = _marks(bars, "f long"), _marks(bars, "f short")
    # #7: r 0.4375", stations 2.4375" to 237.5625": 235.125/5 = 47.0 -> 48,
    # long at the odd and short at the even, top and bottom: 24 * 2 each
    assert len(fl) == 48 and len(fs) == 48
    # centred: (235.125 - 47*5)/2 = 0.0625" off, from 2.5" every 5"; long
    # at 2.5, 12.5, ..., short between at 7.5, 17.5, ... (D81 Note 5).
    # The b's (#5 @ 5, also from 2.5") lie under the long f, in contact
    # (the owner's ruling), so neither moves
    def ys(bars):
        return sorted({round(b.pts[0][1] * 12, 4) for b in bars})
    assert ys(fl) == pytest.approx([2.5 + 10 * k for k in range(24)])
    assert ys(fs) == pytest.approx([7.5 + 10 * k for k in range(24)])
    # W = 2*8 + 2*0.625 + 0.5 = 17.75 ft = 213"; long f from inside the b's
    # (2 + 2*0.3125 + 0.4375 = 3.0625") to 213 - 3.0625: 206.875"
    assert fl[0].length * 12 == pytest.approx(206.875, abs=1e-3)
    # short f: Bm = 4.1667 ft each side of the centre, 100.0008"
    assert fs[0].length * 12 == pytest.approx(100.0008, abs=1e-3)
    # h, both faces of the interior wall: #4 @ 6.5, stations 2.25" to
    # 237.75", 235.5/6.5 = 36.2 -> 37 a face
    assert len(_marks(bars, "h")) == 74


def test_double_box_a_hooks_in_the_interior_wall():
    c = _cage(cells=2, length=4.0)
    a = _hooked(c.transverse())
    # 8x5 double at 10': walls 7.5", interior wall 6", cells 7.5" to 103.5"
    # and 109.5" to 205.5". Each a reaches through the interior wall to its
    # far face's longitudinals: cover 2 + the h (#4) 0.5 + a #4 0.5 + the a
    # (#5) 0.3125 = 3.3125" in from the far face: cell 0's at 109.5 -
    # 3.3125 = 106.1875", cell 1's at 103.5 + 3.3125 = 106.8125"
    ends = {(round(b.pts[3][0] * 12, 4), round(b.pts[4][0] * 12, 4))
            for b in a if b.pts[2][0] < c.W / 4}
    assert ends == {(106.1875, 106.1875)}
    ends = {(round(b.pts[1][0] * 12, 4), round(b.pts[2][0] * 12, 4))
            for b in a if b.pts[2][0] > c.W / 4}
    assert ends == {(106.8125, 106.8125)}
    # spans 4' thru 8' end in a 180 hook there too, extension max(4*0.625,
    # 2.5) = 2.5", the return in the b's layer, under the long f: the
    # roof's at 76.8129", D = 76.8129 - 72.8125 = 4.0004" < 2 x 2.1875"
    # (#5, R = 3.5*0.625), so on R = 2.1875" (leaning), 4.6875" back into
    # the cell's own side: 101.5" and 111.5"; the invert's at 3.1875", its
    # a at 10.5 - 2 - 0.3125 = 8.1875", D = 5.0", standing on R = 2.5": 5.0"
    # back, 101.1875" and 111.8125"
    rets = {round(b.pts[5][0] * 12, 4) for b in a if b.pts[2][0] < c.W / 4}
    assert rets == {101.5, 101.1875}
    rets = {round(b.pts[0][0] * 12, 4) for b in a if b.pts[2][0] > c.W / 4}
    assert rets == {111.5, 111.8125}


def test_double_box_big_span_a_legs_in_the_interior_wall():
    c = BoxCage(BoxCulvertSection(2, 10.0, 5.0, 10.0, _pack()), 20.0)
    a = _marks(c.bars(), "a")
    # 10x5 double at 10': walls 0.7083 ft = 8.4996", interior wall 0.6667
    # ft = 8.0004", S = 120": cells 8.4996" to 128.4996" and 136.5" to
    # 256.5". h #4, a #5: the a's end 2 + 0.5 + 0.5 + 0.3125 = 3.3125" in
    # from the interior wall's far face: 136.5 - 3.3125 = 133.1875" and
    # 128.4996 + 3.3125 = 131.8121"
    xs = {tuple(round(p[0] * 12, 4) for p in b.pts[2:]) for b in a
          if b.pts[1][0] < c.W / 4}
    assert xs == {(133.1875, 133.1875)}
    xs = {tuple(round(p[0] * 12, 4) for p in b.pts[:2]) for b in a
          if b.pts[1][0] > c.W / 4}
    assert xs == {(131.8121, 131.8121)}
    # spans 10' thru 14' turn up into the outer mat (the owner's ruling):
    # H = 82.5", the long f #9 (1.128") at cover over the b's layer, the
    # leg in it at 82.5 - 2 - 1.128 - 0.3125 = 79.0595"; the a itself at
    # 82.5 - 12 + 2 + 0.3125 = 72.8125"
    roof = [b for b in a if b.pts[1][2] * 12 > 40][0]
    assert [p[2] * 12 for p in roof.pts] == pytest.approx(
        [79.0595, 72.8125, 72.8125, 79.0595], abs=1e-3)


def test_double_box_roof_i_bars_each_cell():
    roof = _longs(_cage(cells=2).bars(), "roof")
    # each cell, from its left face (7.5" and 109.5"): #4 @ 12 Max over S/4
    # = 24" (0, 12, 24), the table's 13 i over the middle 48" (24 + (j +
    # 0.5)*48/13), then 72, 84, 96: 3 + 13 + 3 = 19 a cell. The S/4 #4 is
    # 25.8462 - 24 = 1.8462" from the first i, under 2*0.25 + 2.25 =
    # 2.75", so it stands back to 25.8462 - 2.75 = 23.0962" (the owner's
    # ruling), and 72 to 70.1538 + 2.75 = 72.9038"
    cell = ([0.0, 12.0, 24 + 24 / 13 - 2.75]
            + [24 + (j + 0.5) * 48 / 13 for j in range(13)]
            + [72 - 24 / 13 + 2.75, 84.0, 96.0])
    want = sorted([7.5 + u for u in cell] + [109.5 + u for u in cell])
    assert sorted(b.pts[0][0] * 12 for b in roof) == pytest.approx(want,
                                                                   abs=1e-3)


def test_a_hook_that_fits_nowhere_moves_to_the_next_a():
    # the owner's ruling: a hook that fits neither standing nor leaning,
    # either way, moves to the next a, that one straight, and only then
    # steps back. 0.51 ft = 6.12": the a's room 2.375" to 6.12 - 2.375 =
    # 3.745", 1.37" < 5", so one station, centred at 3.06". The roof's hook
    # leans 2.2352" (test_small_span_a_hooks_lean_into_the_mat), the
    # invert's 3.6746": forward from 3.06" it reaches 5.2952" > 3.745",
    # back 0.8248" < 2.375", nor does it fit back to 2.375" or on to 6"
    # forward (a line's first bar's room); so the a at 3.06" is straight,
    # one a slab. On main the barrel was refused
    c = _cage(length=0.51)
    a = _marks(c.transverse(), "a")
    assert [(len(b.pts), round(b.pts[0][1] * 12, 4)) for b in a] == [
        (2, 3.06), (2, 3.06)]
    assert c.a_stats["swapped"] == 2


def test_lapped_b_legs_stand_one_bar_along():
    # 8x7 at 10': 2B = 2*5.6667 ft = 136" > W = 8 + 2*0.8333 ft = 116", so
    # the two walls' b legs lap across the slab. #9: db 1.128"; the right
    # wall's b moves 1/16" at a time until 1.128 - 0.02 = 1.108" clear:
    # 18/16 = 1.125" (17/16 = 1.0625 is not). Stations 2.564" to 237.436",
    # 234.872/4.5 = 52.2 -> 53, centred from 3.0" to 237.0". The right
    # wall's last can't go 1.125 along past 237.436, nor back: its own
    # line's last, at 232.5 + 1.125 = 233.625", holds it 1.128 + 2.25 =
    # 3.378" on (min_clear), to 237.003" > 237.0 - 1.125. Its line ends
    # there, 3.375" short of 237.0", under the 4.5"
    c = BoxCage(BoxCulvertSection(1, 8.0, 7.0, 10.0, _pack()), 20.0)
    b = _marks(c.transverse(), "b")
    left = [x.pts[0][1] * 12 for x in b if x.pts[1][0] < 1]
    right = [x.pts[0][1] * 12 for x in b if x.pts[1][0] > 1]
    assert len(left) == 53 and len(right) == 52
    assert left[0] == pytest.approx(3.0) and left[-1] == pytest.approx(237.0)
    d = [r - l for l, r in zip(left, right)]
    assert d == pytest.approx([1.125] * 52)
    # a #9 bends on 8db (ACI 318-19 Table 25.3.1): R = (8/2 + 1/2)*1.128 =
    # 5.076"; H = 7 + 0.75 + 0.7083 = 8.4583 ft = 101.4996"; centreline
    # 2.564" in: upright 101.4996 - 2*2.564 = 96.3716", legs 68.0004 -
    # 2.564 = 65.4364" each, polyline 227.2444"; each bend 5.076*(2 -
    # pi/2) = 2.17864" shorter: 222.8871"
    assert b[0].length * 12 == pytest.approx(222.8871, abs=1e-3)


def _samples(bar, step=1 / 32 * IN):
    """The bar's filleted centreline as points at most `step` apart."""
    v, segs, _ = fillet_polyline(bar.pts, bar.bend_r)
    pts = [np.asarray(v[segs[0][1]], float)]
    for s in segs:
        ends = ([v[s[2]]] if s[0] == "line"
                else arc_points_3d(v[s[1]], v[s[2]], v[s[3]], 64))
        for q in ends:
            p0, q = pts[-1], np.asarray(q, float)
            n = max(1, math.ceil(np.linalg.norm(q - p0) / step))
            pts += [p0 + (q - p0) * k / n for k in range(1, n + 1)]
    return np.array(pts)


def _overlaps(bars):
    """Pairs of bars closer than their two radii (less 0.02"), sampling
    both centrelines 1/32" apart: a sample misses a crossing by at most
    1/64", so an overlap of a bar's width is always found."""
    pts = [_samples(b) for b in bars]
    lo = np.array([p.min(0) for p in pts])
    hi = np.array([p.max(0) for p in pts])
    hits = []
    for i in range(len(bars)):
        for j in range(i + 1, len(bars)):
            need = (bars[i].dia + bars[j].dia) / 2
            if (lo[i] > hi[j] + need).any() or (lo[j] > hi[i] + need).any():
                continue
            a, b = pts[i], pts[j]
            # only the samples of each within reach of the other's box
            a = a[((a > lo[j] - need) & (a < hi[j] + need)).all(1)]
            b = b[((b > lo[i] - need) & (b < hi[i] + need)).all(1)]
            if not len(a) or not len(b):
                continue
            d = np.sqrt(((a[:, None] - b[None]) ** 2).sum(-1)).min()
            if d < need - 0.02 * IN - 1 / 64 * IN:
                hits.append((bars[i].mark, bars[j].mark, round(d * 12, 3)))
    return hits


@pytest.mark.parametrize("cells,size,cover", [
    (1, (8.0, 5.0), 10.0), (1, (8.0, 5.0), 20.0), (2, (8.0, 5.0), 10.0)])
def test_no_two_bars_overlap(cells, size, cover):
    bars = _cage(cells=cells, cover=cover, length=4.0, size=size).bars()
    assert _overlaps(bars) == []


@pytest.mark.parametrize("cells,size", [(1, (8.0, 7.0)), (1, (12.0, 6.0)),
                                        (2, (14.0, 14.0))])
def test_no_two_bars_overlap_pack_rows(cells, size):
    bars = BoxCage(BoxCulvertSection(cells, *size, 10.0, _pack()), 4.0).bars()
    assert _overlaps(bars) == []


@pytest.mark.parametrize("cells,cover", [(1, 10.0), (1, 20.0), (2, 10.0)])
def test_every_bar_inside_the_concrete_at_cover(cells, cover):
    sec = BoxCulvertSection(cells, 8.0, 5.0, cover, TABLE)
    L = 6.0
    c = 2 * IN
    voids = [(min(x for x, _ in v), max(x for x, _ in v),
              min(z for _, z in v), max(z for _, z in v))
             for v in sec.cell_voids()]
    for bar in BoxCage(sec, L).bars():
        p = _samples(bar)
        r = bar.dia / 2
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        tol = 1e-6
        assert (x >= c + r - tol).all() and (x <= sec.W_out - c - r + tol).all()
        assert (z >= c + r - tol).all() and (z <= sec.H_out - c - r + tol).all()
        assert (y >= c + r - tol).all() and (y <= L - c - r + tol).all()
        for x0, x1, z0, z1 in voids:
            dx = np.maximum(np.maximum(x0 - x, x - x1), 0)
            dz = np.maximum(np.maximum(z0 - z, z - z1), 0)
            inside = (x > x0) & (x < x1) & (z > z0) & (z < z1)
            assert not inside.any(), bar.mark
            assert (np.hypot(dx, dz) >= c + r - tol).all(), bar.mark


def test_every_pack_row_weighs_near_its_tabulated_lb_per_lf():
    # D82's quantities "do not include 2% splices", and its bars run
    # through the barrel as ours do: every row of D80/D81 within 20% of
    # its LB/LF over a 40 ft barrel (the model carries no laps or paving
    # notch, and lengths read off the drawn geometry)
    pack = _pack()
    off = []
    for group, cells in (("single", 1), ("double", 2)):
        for key, row in pack[group].items():
            S, H = map(float, key.split("x"))
            for cover in row["covers"]:
                sec = BoxCulvertSection(cells, S, H, float(cover), pack)
                w = sum(b.weight for b in BoxCage(sec, 40.0).bars()) / 40.0
                ratio = w / sec.lb_per_lf
                if not 0.8 <= ratio <= 1.2:
                    off.append((group, key, cover, round(ratio, 3)))
    assert off == []


def test_a_row_without_the_bar_columns_is_refused():
    row = {k: v for k, v in _S10.items() if k != "B_ft"}
    t = {"single": {"8x5": {"covers": {10: row}}}}
    with pytest.raises(ValueError, match="has no B_ft"):
        build({**PARAMS, "tables": t}, CTX)
    drow = {k: v for k, v in _D10.items() if k not in ("f", "Bm_ft")}
    t = {"double": {"8x5": {"covers": {10: drow}}}}
    with pytest.raises(ValueError, match="has no f, Bm_ft"):
        _cage(cells=2, table=t)


def test_double_box_two_cell_volume():
    params = {"tables": TABLE,
              "culverts": [{"name": "C2", "cells": 2, "span_ft": 8.0,
                            "height_ft": 5.0, "earth_cover_ft": 10.0,
                            "barrel_length_ft": 20.0}]}
    m = build(params, CTX)
    conc = m.element("C2 box culvert barrel")
    # area = 17.75*(5 + 0.7917 + 0.875) - 80 = 38.334 sf (D81's 38.3
    # CF/LF) ; x 20 ft
    assert conc.quantities["volume_cf"] == pytest.approx(38.334 * 20.0, abs=0.5)
    assert run_pre(m).passed


# -- typed (X.6) -------------------------------------------------------------
@pytest.mark.parametrize("cells, code, name, sheet", [
    (1, "box-culvert-d80-single", "Single box culvert barrel", "D80"),
    (2, "box-culvert-d81-double", "Double box culvert barrel", "D81")])
def test_a_barrel_is_typed_by_its_cells(cells, code, name, sheet):
    params = {"tables": TABLE,
              "culverts": [{"name": "C", "cells": cells, "span_ft": 8.0,
                            "height_ft": 5.0, "earth_cover_ft": 10.0,
                            "barrel_length_ft": 20.0}]}
    m = build(params, CTX)
    barrel = m.element("C box culvert barrel")
    # the Caltrans pack's D80 and D81 classes: IfcPipeSegment CULVERT
    assert (barrel.ifc_class, barrel.predefined_type) == ("IfcPipeSegment",
                                                          "CULVERT")
    assert (barrel.type_name, barrel.family_class) == (name, code)
    assert barrel.psets == {"Pset_PipeSegmentTypeCommon": {"Reference": sheet}}
    assert barrel.typed_late                       # no GlobalId moves
    # the family types no bar (the writer gives each its reinforcing-bar
    # type, as before)
    bars = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    assert bars and all(e.type_name is None and e.family_class is None
                        for e in bars)
    assert run_pre(m).passed


def test_box_culvert_paycodes_classify():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-box-culvert.paycodes.yaml")
    pc = pc_mod.load(p)
    m = build(PARAMS, CTX)
    pc_mod.apply(m, pc)
    conc = m.element("C1 box culvert barrel")
    assert conc.classifications == ["STRUCT-CONC-BC"]
    steel = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    assert steel and {tuple(e.classifications) for e in steel} == {
        ("BAR-STEEL-BC",)}
    marks = Counter(e.description.split()[1] for e in steel)
    assert {"a", "b", "e"} <= set(marks)


def test_box_culvert_example_spec_builds_check_only():
    from pathlib import Path
    from bimforge.author.families.registry import build_from_spec
    spec = (Path(__file__).resolve().parents[1]
            / "examples" / "caltrans-box-culvert.spec.yaml")
    assert build_from_spec(spec, check_only=True) == 0


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    """The example, built in full once for this module (about 80 s: the
    post gate meshes every bar): (its IFC path, its takeoff map)."""
    from pathlib import Path
    import yaml
    from bimforge.author.families.registry import build_from_spec
    tmp_path = tmp_path_factory.mktemp("box_culvert")
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-box-culvert.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {
        "dxf": str(tmp_path / "bc.dxf"),
        "ifc": str(tmp_path / "bc.ifc"),
        "takeoff_map": str(tmp_path / "bc-takeoff-map.yaml"),
    }
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    return tmp_path / "bc.ifc", tmp_path / "bc-takeoff-map.yaml"


def test_box_culvert_example_full_build(example):
    assert example[0].exists()


#: the barrels' GlobalIds as main (e8ed75be) wrote them, while each was an
#: IfcBuildingElementProxy: the move to IfcPipeSegment keeps them
MAIN_GLOBALIDS = {"C1 box culvert barrel": "3qZQ5EsYTS5xisvkLs6LxL",
                  "C2 box culvert barrel": "1QEUh4N_vIw98lLXXagXUq"}


def test_the_example_barrels_are_typed_by_the_dictionary(example):
    """X.6/M.1, on the IFC: each barrel an IfcPipeSegment CULVERT of its
    dictionary class's type, its sheet on the occurrence as
    Pset_PipeSegmentTypeCommon.Reference, a class reference to that class;
    the bars the writer's reinforcing-bar class. (test_dictionary leaves
    these classes to this test, so it need not build the example again.)"""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    import ifcopenshell.util.element as ue
    from bimforge.author import family_dictionary as fd
    from bimforge.bim.ifc_takeoff import family_class_of
    f = ifcopenshell.open(str(example[0]))
    want = {"C1 box culvert barrel": "box-culvert-d80-single",
            "C2 box culvert barrel": "box-culvert-d81-double"}
    barrels = {e.Name: e for e in f.by_type("IfcPipeSegment")}
    assert set(barrels) == set(want)
    for name, code in want.items():
        el, cls = barrels[name], fd.classes()[code]
        # CULVERT, on the type (IFC leaves a typed occurrence's unset)
        assert ue.get_predefined_type(el) == "CULVERT"
        assert {"IfcPipeSegment", "IfcPipeSegmentCULVERT"} <= set(
            cls["RelatedIfcEntityNamesList"])
        assert ue.get_type(el).Name == cls["Name"]
        sheet = fd.standard_plan(code)
        assert sheet == {"box-culvert-d80-single": "D80",
                         "box-culvert-d81-double": "D81"}[code]
        occ = ue.get_psets(el, should_inherit=False)
        assert occ["Pset_PipeSegmentTypeCommon"]["Reference"] == sheet
        assert family_class_of(el) == {"code": code, "name": cls["Name"],
                                       "uri": fd.class_uri(code)}
        assert el.GlobalId == MAIN_GLOBALIDS[name]
    assert not f.by_type("IfcBuildingElementProxy")
    bars = f.by_type("IfcReinforcingBar")
    # the bars keep the writer's reinforcing-bar class, as on main
    assert bars and {family_class_of(b)["code"] for b in bars} == {
        "reinforcing-bar"}


def test_the_example_takes_off_as_on_main(example):
    """The class move changes no pay quantity: the example takes off what
    main (e8ed75be) took off from the same spec, 21.4508 CY of concrete,
    each barrel by its GrossVolume, and 6056.3324 LB of bars, 593 of them."""
    import yaml
    from bimforge.bim.ifc_takeoff import build_takeoff
    tmap = yaml.safe_load(example[1].read_text())
    takeoff, _warnings = build_takeoff(str(example[0]), tmap)
    rows = {r["cost_code"]: r for r in takeoff["rows"]}
    conc, bars = rows["STRUCT-CONC-BC"], rows["BAR-STEEL-BC"]
    assert (conc["quantity"], conc["unit"]) == (21.4508, "CY")
    assert {e["measure"] for e in conc["elements"]} == {"GrossVolume"}
    assert (bars["quantity"], bars["unit"]) == (6056.3324, "LB")
    assert len(bars["elements"]) == 593


# -- routed (M.8) ------------------------------------------------------------
def _barrel(cells=1, cover=10.0, table=TABLE, size=(8.0, 5.0), length=20.0,
            ctx=CTX):
    params = {"tables": table,
              "culverts": [{"name": "C", "cells": cells, "span_ft": size[0],
                            "height_ft": size[1], "earth_cover_ft": cover,
                            "barrel_length_ft": length}]}
    m = build(params, ctx)
    return m, m.element("C box culvert barrel")


def test_a_barrel_says_which_rows_and_thicknesses_it_read():
    """M.9: the single 8x5 box's 10' cover row, its walls, roof and invert;
    not the bar marks, which shape the bars (as D89's walls leave theirs)."""
    m, barrel = _barrel()
    row = ("single", "8x5", "covers", 10)
    assert barrel.table_reads == {row + (f,): f for f in (
        "wall_t_ft", "top_slab_ft", "bot_slab_ft")}
    assert barrel.table_rows == {("single",): ((8.0, 5.0), "8x5"),
                                 ("single", "8x5", "covers"): (10.0, 10)}
    assert m.row_lookup is not None
    # a double box reads its interior wall too
    _m, barrel = _barrel(cells=2)
    assert set(barrel.table_reads) == {
        ("double", "8x5", "covers", 10, f) for f in (
            "wall_t_ft", "interior_wall_t_ft", "top_slab_ft", "bot_slab_ft")}


def test_a_haunch_is_read_and_a_single_box_reads_no_interior_wall():
    """A row's haunch shapes the cells; a single box has no interior wall,
    so a row that carries one is not read for it."""
    import copy
    table = copy.deepcopy(TABLE)
    table["single"]["8x5"]["covers"][10].update(haunch_ft=0.5,
                                                interior_wall_t_ft=0.5)
    _m, barrel = _barrel(table=table)
    assert {p[-1] for p in barrel.table_reads} == {
        "wall_t_ft", "top_slab_ft", "bot_slab_ft", "haunch_ft"}


@pytest.mark.parametrize("field, value, route", [
    ("wall_t_ft", 0.6667, "modified-by-value"),
    ("bot_slab_ft", 0.75, "modified-by-value"),
    # a bar mark changes the bars, not the barrel's concrete
    ("a", "#5@5", "standard"),
    ("lb_per_lf", 240, "standard"),
])
def test_a_project_change_to_what_the_barrel_reads_routes_it(field, value,
                                                             route):
    import copy
    from bimforge.author import modified as mod
    table = copy.deepcopy(TABLE)
    table["single"]["8x5"]["covers"][10][field] = value
    m, barrel = _barrel(table=table)
    mod.assign_routes(m, mod.table_differences(TABLE, table), "D80",
                      baseline=TABLE)
    assert barrel.route == route
    if route == "standard":
        assert barrel.differences == []
    else:
        assert barrel.differences == [
            {"name": field, "standard": _S10[field], "actual": value,
             "source": f"D80 single.8x5.covers.10.{field}"}]


def test_a_row_the_standard_would_not_choose_is_named():
    """Each of the two choices is checked against the standard: the box
    (8x5 rounds up to the project's 8x6, where the standard has 8x5) and
    its cover (4' rounds up to the project's 10, where the standard has
    5)."""
    from bimforge.author import modified as mod
    # the box: the project has no 8x5, the standard does
    proj = {"single": {"8x6": {"covers": {10: _S10}}}}
    std = {"single": {"8x5": {"covers": {10: _S10}},
                      "8x6": {"covers": {10: _S10}}}}
    m, barrel = _barrel(table=proj)
    mod.assign_routes(m, [], "D80", baseline=std)
    assert (barrel.route, barrel.differences) == ("modified-by-value", [
        {"name": "SizeRow", "standard": "8x5", "actual": "8x6",
         "source": "D80 single"}])
    # the cover: the project has no 5' row, the standard does
    std = {"single": {"8x5": {"covers": {5: _S10, 10: _S10, 20: _S20}}}}
    m, barrel = _barrel(cover=4.0)
    mod.assign_routes(m, [], "D80", baseline=std)
    assert (barrel.route, barrel.differences) == ("modified-by-value", [
        {"name": "CoverRow", "standard": 5, "actual": 10,
         "source": "D80 single.8x5.covers"}])


def test_a_box_and_its_cover_both_chosen_otherwise_are_two_properties(
        tmp_path):
    """Both choices differ at once (the project's 8x6 with a 10' cover;
    the standard would choose 8x5 and, for a 4' cover, 5'): two
    differences, each its own property of BIMForge_Route, a valid set."""
    import ifcopenshell
    from bimforge.author import modified as mod
    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.gate import schema_issues
    proj = {"single": {"8x6": {"covers": {10: _S10}}}}
    std = {"single": {"8x5": {"covers": {5: _S10, 10: _S10}},
                      "8x6": {"covers": {5: _S10, 10: _S10}}}}
    m, barrel = _barrel(table=proj, cover=4.0)
    mod.assign_routes(m, [], "D80", baseline=std)
    assert barrel.differences == [
        {"name": "SizeRow", "standard": "8x5", "actual": "8x6",
         "source": "D80 single"},
        {"name": "CoverRow", "standard": 5, "actual": 10,
         "source": "D80 single.8x6.covers"}]
    out = tmp_path / "box.ifc"
    emit_ifc(m, str(out), allow_local=True)   # CTX has no EPSG
    f = ifcopenshell.open(str(out))
    (el,) = [e for e in f.by_type("IfcElement")
             if e.Name == "C box culvert barrel"]
    (pset,) = [r.RelatingPropertyDefinition for r in el.IsDefinedBy
               if r.RelatingPropertyDefinition.Name == "BIMForge_Route"]
    names = [p.Name for p in pset.HasProperties]
    assert sorted(names) == ["BasedOn", "CoverRow", "Route", "SizeRow"]
    assert schema_issues(f, rules=True) == []


@pytest.mark.parametrize("cells", [1, 2])
def test_the_pack_against_itself_is_standard(cells):
    from bimforge.author import modified as mod
    pack = _pack()
    m, barrel = _barrel(cells=cells, cover=2.0, table=pack)
    mod.assign_routes(m, [], "caltrans/2025/d80-box-culvert", baseline=pack)
    assert (barrel.route, barrel.differences) == ("standard", [])
    # the bars are not typed, so carry no route
    assert {e.route for e in m.elements if e is not barrel} == {None}


def _route_set(product) -> dict:
    """{name: value, or {part: value} for a difference} of a product's
    BIMForge_Route; {} when it has none."""
    for rel in product.IsDefinedBy:
        p = rel.RelatingPropertyDefinition
        if p.is_a("IfcPropertySet") and p.Name == "BIMForge_Route":
            out = {}
            for q in p.HasProperties:
                if q.is_a("IfcComplexProperty"):
                    out[q.Name] = {s.Name: s.NominalValue.wrappedValue
                                   for s in q.HasProperties}
                else:
                    out[q.Name] = q.NominalValue.wrappedValue
            return out
    return {}


def test_the_ifc_barrel_carries_its_route_and_no_globalid_moves(tmp_path):
    """On the IFC: a project's 8" walls over the pack's 7" make the single
    8x5 box's barrel modified by value, its difference in metres; the
    barrel and every bar keep the GlobalIds they had unrouted."""
    import copy
    ifcopenshell = pytest.importorskip("ifcopenshell")
    from bimforge.author import modified as mod
    from bimforge.author.emit_ifc import emit_ifc
    pack = _pack()
    proj = copy.deepcopy(pack)
    proj["single"]["8x5"]["covers"][10]["wall_t_ft"] = 0.6667
    ctx = ProjectContext(name="bc", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, base_h=100.0,
                         guid_ns=uuid.UUID(int=9))

    def emit(route: bool, name: str):
        m, _b = _barrel(table=proj, length=2.0, ctx=ctx)
        if route:
            mod.assign_routes(m, mod.table_differences(pack, proj),
                              "caltrans/2025/d80-box-culvert", baseline=pack)
        out = tmp_path / name
        emit_ifc(m, str(out))
        return ifcopenshell.open(str(out))

    f = emit(True, "routed.ifc")
    (barrel,) = f.by_type("IfcPipeSegment")
    got = _route_set(barrel)
    assert set(got) == {"Route", "BasedOn", "wall_t_ft"}
    assert (got["Route"], got["BasedOn"]) == ("modified-by-value",
                                              "box-culvert-d80-single")
    diff = got["wall_t_ft"]
    assert diff["Standard"] == pytest.approx(
        pack["single"]["8x5"]["covers"][10]["wall_t_ft"] * 0.3048006096)
    assert diff["Actual"] == pytest.approx(0.6667 * 0.3048006096)
    assert diff["Source"] == ("caltrans/2025/d80-box-culvert "
                              "single.8x5.covers.10.wall_t_ft")
    assert all(_route_set(b) == {} for b in f.by_type("IfcReinforcingBar"))
    plain = emit(False, "plain.ifc")
    ids = {e.Name: e.GlobalId for e in plain.by_type("IfcElement")}
    assert ids == {e.Name: e.GlobalId for e in f.by_type("IfcElement")}
    assert _route_set(plain.by_type("IfcPipeSegment")[0]) == {}


def test_the_example_barrels_are_standard(example):
    """The example's tables are the sheets' own rows and name no pack, so
    each barrel is routed standard, with no difference."""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    f = ifcopenshell.open(str(example[0]))
    got = {e.Name: _route_set(e) for e in f.by_type("IfcPipeSegment")}
    assert got == {
        "C1 box culvert barrel": {"Route": "standard",
                                  "BasedOn": "box-culvert-d80-single"},
        "C2 box culvert barrel": {"Route": "standard",
                                  "BasedOn": "box-culvert-d81-double"}}
