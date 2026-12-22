import math
import uuid
from collections import Counter

import numpy as np
import pytest
from bimforge.author.box_culvert_rebar import BoxCage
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
    # one element a bar, each counted once with its own length and weight
    assert len(bars) == len(BoxCage(BoxCulvertSection(
        1, 8.0, 5.0, 10.0, TABLE), 20.0).bars())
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


def test_small_span_a_hooks_tilt_to_clear_the_far_face():
    c = _cage()
    # roof: far face's longitudinals at 78 - 2 - 2*0.375 - 0.25 = 75.0";
    # the a at 70.8746"; room for the hook 75 - 0.25 - 0.375 - 70.8746 =
    # 3.5004" < 2R = 5.25", so it tilts: cos = 3.5004/5.25 = 0.66674
    assert math.degrees(c.hook_tilt("roof")) == pytest.approx(48.19, abs=0.01)
    # invert: longitudinals at 2 + 0.75 + 0.25 = 3.0"; room 6.1246 - 3.625
    # = 2.4996", cos = 0.47611
    assert math.degrees(c.hook_tilt("invert")) == pytest.approx(61.57, abs=0.01)
    a = _marks(c.bars(), "a")
    # the roof's return reaches 5.25*sin(48.19) = 3.9128" along: stations
    # 2.375" to 237.625 - 3.9128 = 233.712", 231.337/5 = 46.3 -> 47; the
    # invert's 4.6168" along, 230.633/5 = 46.1 -> 47
    assert len(a) == 94
    roof = [b for b in a if b.pts[2][2] > 3.0]
    dy = (roof[0].pts[0][1] - roof[0].pts[2][1]) * 12
    assert dy == pytest.approx(3.9128, abs=1e-3)


def test_small_span_a_hooks_stand_where_they_fit():
    c = _cage(cover=20.0)
    # 20' row: H = 5 + 0.9583 + 1.0833 = 7.0416 ft = 84.4992"; #5 b
    # roof: a at 84.4992 - 11.4996 + 2.375 = 75.3746", longitudinals at
    #   84.4992 - 2 - 0.625 - 0.25 = 81.6242": room 81.6242 - 0.25 -
    #   0.375 - 75.3746 = 5.9996" >= 2R = 5.25"
    # invert: a at 12.9996 - 2.375 = 10.6246", longitudinals at 2.875":
    #   room 10.6246 - 3.5 = 7.1246" >= 5.25"
    assert c.hook_tilt("roof") == 0.0 and c.hook_tilt("invert") == 0.0
    a = _marks(c.bars(), "a")
    assert all(p[1] == a[0].pts[0][1] for p in a[0].pts)


def test_a_hook_refused_where_tilted_it_meets_the_next_a():
    # tilted 48.19 deg, a's at 1" stand 1*0.66674 = 0.667" apart square to
    # the hook, under a #6's 0.75"
    t = {"single": {"8x5": {"covers": {10: {**_S10, "a": "#6@1"}}}}}
    with pytest.raises(ValueError, match="meets the next a"):
        _cage(table=t).bars()


def test_big_span_a_legs_reach_the_corner_bar():
    pack = _pack()
    c = BoxCage(BoxCulvertSection(1, 10.0, 5.0, 10.0, pack), 20.0)
    # 10x5 at 10': walls 0.7083, slabs 0.8333, a #6, b #5
    # H = 6.6666 ft = 79.9992", W = 11.4166 ft = 136.9992"
    # roof's far longitudinals 79.9992 - 2 - 0.625 - 0.25 = 77.1242"; the
    #   leg ends a #4 and an a's radius under: 77.1242 - 0.625 = 76.4992"
    # b's bend: R = 3.5*0.625 = 2.1875", centre 2.3125 + 2.1875 = 4.5" in,
    #   z 79.9992 - 2.3125 - 2.1875 = 75.4992"; the corner bar's arc radius
    #   2.1875 - 0.3125 - 0.25 = 1.625"; the leg's end 1.0" above the
    #   centre, 0.625" off the arc: dx = sqrt(1.0^2 - 1.0^2) = 0, x = 4.5"
    a = _marks(c.bars(), "a")
    roof = [b for b in a if b.pts[1][2] * 12 > 40]
    xs = [p[0] * 12 for p in roof[0].pts]
    zs = [p[2] * 12 for p in roof[0].pts]
    assert xs == pytest.approx([4.5, 4.5, 132.4992, 132.4992], abs=1e-3)
    assert zs[0] == pytest.approx(76.4992, abs=1e-3)
    # a at 79.9992 - 9.9996 + 2.375 = 72.3746"; polyline 2*4.1246 + 127.9992
    #   = 136.2484", two #6 bends 2*1.12665 shorter: 133.9951"
    assert zs[1] == pytest.approx(72.3746, abs=1e-3)
    assert roof[0].length * 12 == pytest.approx(133.9951, abs=1e-3)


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
    # S = 96": S/4 = 24" each side at #4 @ 12 Max (0, 12, then the i's), 11
    # i over the middle 48", then 12, 0 from the far face: 2 + 11 + 2 = 15
    assert len(roof) == 15
    x_in = 0.5833 * 12                             # the cell's left face
    mid = [b for b in roof if 24 < b.pts[0][0] * 12 - x_in < 72]
    assert len(mid) == 11
    # over 10' of cover, #4 @ 12: 96/12 = 8 spaces, 9 bars
    assert len(_longs(_cage(cover=20.0).bars(), "roof")) == 9


def test_double_box_f_long_and_short_alternate():
    bars = _cage(cells=2).bars()
    fl, fs = _marks(bars, "f long"), _marks(bars, "f short")
    # #7: r 0.4375", stations 2.4375" to 237.5625": 235.125/5 = 47.0 -> 48,
    # long at the odd and short at the even, top and bottom: 24 * 2 each
    assert len(fl) == 48 and len(fs) == 48
    # centred: (235.125 - 47*5)/2 = 0.0625" off, from 2.5" every 5"; long
    # at 2.5, 12.5, ..., short between at 7.5, 17.5, ... (D81 Note 5).
    # The b's (#5 @ 5: 2.3125" to 237.6875", (235.375 - 235)/2 = 0.1875"
    # off, also from 2.5") lie in the long f's layer where their legs run,
    # so each long f moves along into contact: 0.3125 + 0.4375 = 0.75"
    # (12 steps of 1/16"; 11 are 0.6875" < 0.75 - 0.02), to 3.25"
    def ys(bars):
        return sorted({round(b.pts[0][1] * 12, 4) for b in bars})
    assert ys(fl) == pytest.approx([3.25 + 10 * k for k in range(24)])
    assert ys(fs) == pytest.approx([7.5 + 10 * k for k in range(24)])
    # W = 2*8 + 2*0.625 + 0.5 = 17.75 ft = 213"; long f from inside the b's
    # (2 + 2*0.3125 + 0.4375 = 3.0625") to 213 - 3.0625: 206.875"
    assert fl[0].length * 12 == pytest.approx(206.875, abs=1e-3)
    # short f: Bm = 4.1667 ft each side of the centre, 100.0008"
    assert fs[0].length * 12 == pytest.approx(100.0008, abs=1e-3)
    # h, both faces of the interior wall: #4 @ 6.5, stations 2.25" to
    # 237.75", 235.5/6.5 = 36.2 -> 37 a face
    assert len(_marks(bars, "h")) == 74


def test_lapped_b_legs_stand_one_bar_along():
    # 8x7 at 10': 2B = 2*5.6667 ft = 136" > W = 8 + 2*0.8333 ft = 116", so
    # the two walls' b legs lap across the slab. #9: db 1.128"; the right
    # wall's b moves 1/16" at a time until 1.128 - 0.02 = 1.108" clear:
    # 18/16 = 1.125" (17/16 = 1.0625 is not). Stations 2.564" to 237.436",
    # 234.872/4.5 = 52.2 -> 53, centred from 3.0" to 237.0"; the last can't
    # go 1.125 along past 237.436 and goes back.
    c = BoxCage(BoxCulvertSection(1, 8.0, 7.0, 10.0, _pack()), 20.0)
    b = _marks(c.bars(), "b")
    left = [x.pts[0][1] * 12 for x in b if x.pts[1][0] < 1]
    right = [x.pts[0][1] * 12 for x in b if x.pts[1][0] > 1]
    assert len(left) == len(right) == 53
    assert left[0] == pytest.approx(3.0) and left[-1] == pytest.approx(237.0)
    d = [r - l for l, r in zip(left, right)]
    assert d[:-1] == pytest.approx([1.125] * 52)
    assert d[-1] == pytest.approx(-1.125)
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


def test_box_culvert_example_full_build(tmp_path):
    from pathlib import Path
    import yaml
    from bimforge.author.families.registry import build_from_spec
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
    assert (tmp_path / "bc.ifc").exists()
