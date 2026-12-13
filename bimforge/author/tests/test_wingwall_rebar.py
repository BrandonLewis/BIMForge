import math

import pytest
from bimforge.author.primitives import bar_stations
from bimforge.author.wingwall_rebar import warped_bars


def bar_stations_ft(length, sp_ft):           # local test helper
    return bar_stations(0.0, length, sp_ft)


WHW = {"name": "WWW", "kind": "warped", "wall_h_ft": 8.0, "length_ft": 18.0,
       "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
       "foot_t_ft": 1.0, "face_slope": "1.5:1"}
WALL_ROW = {"front": "#4@12", "rear": "#4@8"}
BEAM_REGION = {"h_max": 20, "A_ft": 1.0, "B_ft": 0.75, "total": "6-#7"}


def test_warped_front_face_uses_slope_length():
    bars = warped_bars(WHW, WALL_ROW, BEAM_REGION, cover_in=2.0)
    front = [b for b in bars if b.mark == "front"]
    # front @12 over L=18 -> 19 stations
    assert len(front) == 19
    s = 1.5                                   # face slope 1.5:1
    F, hook = 1.0, 12 * (0.5 / 12.0)          # #4 db=0.5 in
    # culvert-end station (x~0): h≈h_max=8.5 -> along-face h*sqrt(1+s^2)
    tallest = max(front, key=lambda b: b.length)
    assert tallest.length == pytest.approx(
        8.5 * math.sqrt(1 + s * s) + F + hook, abs=0.05)


def test_warped_rear_face_is_near_vertical():
    bars = warped_bars(WHW, WALL_ROW, BEAM_REGION, cover_in=2.0)
    rear = [b for b in bars if b.mark == "rear"]
    assert len(rear) == len(bar_stations_ft(18.0, 8.0 / 12.0))  # @8 over 18
    F, hook = 1.0, 12 * (0.5 / 12.0)
    tallest = max(rear, key=lambda b: b.length)
    assert tallest.length == pytest.approx(8.5 + F + hook, abs=0.05)  # no slope factor


def test_warped_beam_bars():
    bars = warped_bars(WHW, WALL_ROW, BEAM_REGION, cover_in=2.0)
    beam = [b for b in bars if b.mark == "beam"]
    assert len(beam) == 6                     # TOTAL 6-#7
    assert beam[0].size == 7
    hook = 12 * (0.875 / 12.0)                 # #7 db=0.875
    assert beam[0].length == pytest.approx(18.0 + 2 * hook, abs=1e-6)


def test_minor_bars_full_detailing():
    # D86A C-C: dowels (#4 x 5'-0 @12) + spacers (#4 @12) over L=18
    from bimforge.author.wingwall_rebar import minor_bars
    bars = minor_bars(WHW, cover_in=2.0)      # warped, L=18
    dowels = [b for b in bars if b.mark == "dowel"]
    assert len(dowels) == 19                  # @12 over 18 -> 19
    assert dowels[0].length == pytest.approx(5.0)   # 5'-0 dowel
    spacers = [b for b in bars if b.mark == "spacer"]
    assert len(spacers) == 19
    assert spacers[0].length == pytest.approx(WHW["stem_t_ft"])


def test_wingwall_bars_leave_type_e_to_its_module():
    # D85 Type E places its own bars (wingwall_type_e): none here
    from bimforge.author.wingwall_rebar import wingwall_bars
    assert wingwall_bars({"name": "WWE", "kind": "stepped"}, None) == []


def test_wingwall_bars_dispatch_warped():
    from bimforge.author.wingwall_steel import WingwallSteel
    from bimforge.author.wingwall_rebar import wingwall_bars
    steel = WingwallSteel({"warped": {
        "wall": {"8": {"slopes": {"1.5:1": {"front": "#4@12", "rear": "#4@8"}}}},
        "beam": {"by_l": {"20": [{"h_max": 20, "total": "6-#7"}]}}}})
    bars = wingwall_bars(WHW, steel, cover_in=2.0)   # WHW warped, face_slope 1.5:1, L=18
    assert any(b.mark == "front" for b in bars)
    assert any(b.mark == "beam" for b in bars)
    assert any(b.mark == "spacer" for b in bars)     # minor bars included
