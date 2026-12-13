import math
from collections import Counter

import pytest
from bimforge.author.culvert_headwall_rebar import headwall_bars
from bimforge.author.opening_cut import Opening, class_b_lap_ft

SCHED = {"wall_vert": {"size": 5, "spacing_in": 12},
         "footing": {"size": 5, "spacing_in": 12},
         "pipe_dist": {"size": 6, "count": 2},
         "wing_vert": {"size": 4, "spacing_in": 12}}
C = 2.0 / 12.0
# ASTM A615 Table 1 nominal weights, lb/ft
PLF = {4: 0.668, 5: 1.043, 6: 1.502, 8: 2.670}
# a 3 ft pipe centred on a 10 ft panel, its invert 6 in over the footing
PIPE = Opening(cu=5.0, cz=2.0, a=1.5, b=1.5)


def _bars(material="rc", wingwalls=(), opening=PIPE, **kw):
    return headwall_bars(
        wall_length=kw.pop("wall_length", 10.0), wall_h=kw.pop("wall_h", 6.0),
        footing_w=5.0, pipe={"dia_ft": 3.0, "center_ft": 5.0,
                             "material": material},
        wingwalls=list(wingwalls), schedule=SCHED, cover_in=2.0,
        opening=opening, wall_t=kw.pop("wall_t", 1.0),
        footing_t=kw.pop("footing_t", 1.0), **kw)


def _by(bars, mark, size=None):
    return [b for b in bars if b.mark == mark
            and (size is None or b.size == size)]


def test_headwall_bars_marks_and_weights():
    bars = _bars(wingwalls=[{"length_ft": 8.0}, {"length_ft": 8.0}],
                 wing_ends=(True, True))
    marks = {b.mark for b in bars}
    assert {"wall_vert", "footing", "pipe_dist", "wing_vert"} <= marks
    # every bar weighs its length at its size's ASTM A615 weight per foot
    for b in bars:
        assert b.weight == pytest.approx(b.length * PLF[b.size]), b.mark
    # pipe distribution bars are #6, count 2 (RC pipe)
    pd = _by(bars, "pipe_dist")
    assert len(pd) == 2 and all(b.size == 6 for b in pd)
    # Pin the COUNTS so an off-by-one in bar_stations or a swap of
    # wall_length/footing_w cannot pass silently. 10 ft @ 12" -> 11 stations;
    # each 8 ft wingwall @ 12" -> 9 stations, and the per-wingwall loop runs
    # twice.
    c = Counter(b.mark for b in bars)
    # 11 stations; the opening grown by cover, 1.667 ft a side of 5 ft, cuts
    # the verticals at 4, 5 and 6 ft, each in two
    assert c["wall_vert"] == 11 + 3
    # R25 continuous footing: 11 under the headwall + 9 under each 8 ft wingwall
    assert c["footing"] == 11 + 9 + 9
    assert c["pipe_dist"] == 2
    assert c["wing_vert"] == 2 * 9      # verifies the per-wingwall loop


def test_metal_pipe_has_no_distribution_bars():
    assert not _by(_bars(material="metal"), "pipe_dist")  # hook bolts


def test_unknown_pipe_material_raises():
    with pytest.raises(ValueError, match="material"):
        _bars(material="bogus")


def test_footing_bars_cover_wingwalls_and_corners():
    bars = _bars(wingwalls=[{"length_ft": 8.0}, {"length_ft": 8.0}])
    marks = Counter(b.mark for b in bars)
    assert marks["corner"] == 8                          # 4 per corner x 2 wings
    # a dowel at each vertical's station: 10 ft @ 12" is 11, each 8 ft
    # wingwall @ 12" is 9
    assert marks["wall_dowel"] == 11 + 9 + 9
    # footing bars run under the headwall (11) and both wingwalls (9 each);
    # with no wingwalls, the headwall's 11 alone
    assert marks["footing"] == 11 + 9 + 9
    assert Counter(b.mark for b in _bars())["footing"] == 11


def test_no_wingwalls_no_corner_or_wingfooting_bars():
    # zero wingwalls -> zero corner bars and zero wingwall-footing additions
    # (guards that corner/footing counts actually key off the wingwall list,
    # not a hardcoded constant).
    assert Counter(b.mark for b in _bars())["corner"] == 0


def test_the_verticals_stop_at_the_opening_less_cover():
    """A #5 vertical is the 6 ft wall plus its 90-degree hook into the
    footing, 12 db = 12 x 0.625 in = 0.625 ft: 6.625 ft. The 3 ft pipe,
    centred 2 ft up at 5 ft, grown by the 2" cover to r = 1.6667, cuts the
    stations at 4, 5 and 6 ft. By hand: through the centre, 2.0 - 1.6667
    + 0.625 = 0.9583 under it and 6.0 - (2.0 + 1.6667) = 2.3333 over it;
    1 ft off centre the half chord is sqrt(1.6667^2 - 1) = 1.3333, leaving
    2.0 - 1.3333 + 0.625 = 1.2917 and 6.0 - 3.3333 = 2.6667."""
    pieces = Counter(round(b.length, 4) for b in _by(_bars(), "wall_vert"))
    assert pieces == {6.625: 8, 0.9583: 1, 2.3333: 1, 1.2917: 2, 2.6667: 2}


def test_note_6_puts_half_the_cut_verticals_each_side():
    """Note 6: "additional vertical bars bent into footing, equivalent to
    half of the cut-off main bars", each side of the opening."""
    add = _by(_bars(), "wall_vert_add")
    assert len(add) == 2 * math.ceil(3 / 2)          # 3 cut, 2 a side
    assert all(b.size == 5 for b in add)
    # a wider pipe cuts 5: 3 a side
    wide = Opening(cu=5.0, cz=3.0, a=2.5, b=2.5)
    assert len(_by(_bars(opening=wide), "wall_vert_add")) == 6


def test_types_a_and_b_hoop_the_pipe_with_a_class_b_lap():
    """"2-#6 O": hoops at cover outside the opening, lapped (ACI simplified
    Class B, 39 in for #6 at D90's f'c 3,600 and fy 60,000)."""
    [h, h2] = _by(_bars(), "pipe_dist")
    assert h.length == pytest.approx(2 * math.pi * (1.5 + C) + 39.0 / 12.0)
    assert h2.length == h.length
    assert class_b_lap_ft(6, 60000, 3600) == pytest.approx(3.25)
    skew = Opening(cu=5.0, cz=2.0, a=1.5 / math.cos(math.radians(30)), b=1.5)
    # by hand: the skewed opening grown by cover, a = 1.5 / cos 30 + 0.1667
    # = 1.8987, b = 1.6667; Ramanujan's second approximation,
    # h = ((a - b) / (a + b))^2 = 0.0042360,
    # P = pi (a + b) (1 + 3h / (10 + sqrt(4 - 3h))) = 11.2128, + 3.25 lap
    assert _by(_bars(opening=skew), "pipe_dist")[0].length == pytest.approx(
        14.4628, abs=1e-4)


def test_type_c_takes_two_verticals_beside_the_pipe():
    """TYPE C WALL: "#6 BARS FOR RC PIPES, Tot 2", footing to top, hooked."""
    notch = Opening(cu=5.0, cz=3.0, a=2.5, b=2.5)   # its top 3.5 ft
    bars = _bars(opening=notch, wall_h=3.5, footing_t=1.5, type_c=True)
    pd = _by(bars, "pipe_dist")
    hook = pd[0].length - ((1.5 - C) + (3.5 - C))
    assert len(pd) == 2 and hook == pytest.approx(12 * 0.75 / 12)  # 12 db
    # the notch leaves each cut vertical its lower piece alone
    verts = _by(bars, "wall_vert")
    assert len(verts) == 11
    # Note 6's verticals too (the user: A, B and C)
    assert _by(bars, "wall_vert_add")
    # Sections C-C and D-D are the Type A and B elevation's
    assert not [b for b in bars if b.mark.startswith("pipe_t")
                or b.mark.startswith("pipe_b")]


def test_section_c_c_puts_bars_over_the_pipe():
    """#8 Tot 6 front, #6 Tot 6 back, half the outside diameter past each
    side (3 + 2 x 1.5 = 6 ft, inside the 10 ft panel), and #4 stirrups @ 12
    over the same run, 2 (band - 2c) + (T - 2c)."""
    bars = _bars()
    p8 = _by(bars, "pipe_top_long", 8)
    p6 = _by(bars, "pipe_top_long", 6)
    assert len(p8) == len(p6) == 6
    assert all(b.length == pytest.approx(6.0) for b in p8 + p6)
    st = _by(bars, "pipe_top_stirrup")
    assert len(st) == 7                              # 2 to 8 ft at 12 in
    band = 6.0 - (2.0 + 1.5)
    assert st[0].length == pytest.approx(2 * (band - 2 * C) + (1.0 - 2 * C))
    assert st[0].size == 4


def test_the_run_laps_into_a_wing_or_stops_short_of_a_bare_end():
    # a 5 ft pipe centred on a 6 ft panel: 5 + 5 = 10 ft of run, clipped
    # to the panel at both ends
    big = Opening(cu=3.0, cz=3.0, a=2.5, b=2.5)
    winged = _bars(opening=big, wall_length=6.0, wall_h=7.5,
                   wing_ends=(True, False))
    p8 = _by(winged, "pipe_top_long", 8)[0].length
    p6 = _by(winged, "pipe_top_long", 6)[0].length
    assert p8 == pytest.approx(6.0 + 1.5 - C)        # 18 in lap, a bare end
    assert p6 == pytest.approx(6.0 - C)              # the #6s do not lap


@pytest.mark.parametrize("wing_ends, p8, p6", [
    # bare ends: the panel's 10 ft less cover each end, 9'-8"
    ((False, False), 10.0 - 2 * C, 10.0 - 2 * C),
    # wings at both ends: the #8s lap 18 in into each, 13 ft; the #6s
    # run to the panel's ends
    ((True, True), 10.0 + 2 * 1.5, 10.0),
])
def test_a_run_landing_on_the_panels_end_is_clipped_there(wing_ends, p8, p6):
    """A 5 ft pipe centred on a 10 ft panel: half its outside diameter past
    each side puts the run's ends exactly on the panel's ends, which clip
    it as one past them would, and the stirrups stay inside cover."""
    on_end = Opening(cu=5.0, cz=3.0, a=2.5, b=2.5)
    bars = _bars(opening=on_end, wall_length=10.0, wall_h=7.5,
                 wing_ends=wing_ends)
    assert {round(b.length, 9) for b in _by(bars, "pipe_top_long", 8)} == {
        round(p8, 9)}
    assert {round(b.length, 9) for b in _by(bars, "pipe_top_long", 6)} == {
        round(p6, 9)}
    # 10 ft less cover each end at 12 in: 10 stirrups, 0.5 to 9.5 ft
    assert len(_by(bars, "pipe_top_stirrup")) == 10


def test_section_d_d_puts_rows_under_a_raised_pipe():
    # the invert 3.5 ft up: rows at 12 in from c to 3.5 - c, each face
    raised = Opening(cu=5.0, cz=5.0, a=1.5, b=1.5)
    rows = _by(_bars(opening=raised, wall_h=8.0), "pipe_bottom_long")
    assert len(rows) == 2 * 4 and all(b.size == 6 for b in rows)
