import copy
import math
import uuid
import pytest
from bimforge.author.gate import run_pre
from bimforge.author.project import ProjectContext
from bimforge.author.families.culvert_headwall import build

CTX = ProjectContext(name="hw", guid_ns=uuid.UUID(int=90))
# B3 Type 1, Case 1 rows: illustrative, NOT the sheet's (that is
# bimforge.caltrans' b3 pack); T 1.0 and no batter keep the hand
# derivations below simple
B3 = {"type_1_case_1": {"table": {
    "6": {"W_ft": 5.0, "C_ft": 1.5, "B_ft": 3.5, "T_ft": 1.0, "F_ft": 1.0,
          "batter": "NONE"},
    "8": {"W_ft": 6.0, "C_ft": 2.0, "B_ft": 4.0, "T_ft": 1.0, "F_ft": 1.0,
          "batter": "NONE"}}}}
SCHED = {"wall_vert": {"size": 5, "spacing_in": 12},
         "footing": {"size": 5, "spacing_in": 12},
         "pipe_dist": {"size": 6, "count": 2},
         "wing_vert": {"size": 4, "spacing_in": 12}}
# D90's smallest pipe, Dia 5'-0", its invert on the top of footing so the
# 6 ft design H leaves the 1'-0" Min cover to its crown
SPEC = {"tables": {"type_1_case_1": B3["type_1_case_1"],
                   "d90": {"schedule": SCHED,
                           "wingwalls": {"A": {"angle_deg": 30.0, "length_ft": 8.0,
                                               "h_far_ft": 1.0, "t_ft": 1.0}}}},
        "structures": [
            {"name": "HW1", "kind": "headwall", "loading_case": 1, "design_h_ft": 6.0,
             "length_ft": 10.0,
             "pipe": {"dia_ft": 5.0, "center_ft": 5.0, "center_z_ft": 2.5, "material": "rc"},
             "wingwalls": [{"type": "A", "side": "left"},
                           {"type": "A", "side": "right"}]}]}


TCB_836 = {
    "barrier_type": "836", "h_ft": 3.0, "per_standard_plan": "B11-80",
    "shape": "single_slope",
    "profile": [[0.0, 0.0], [0.0, 1.8333], [-0.25, 1.8333], [-0.3333, 1.9167],
                [-0.3333, 2.8958], [-0.2292, 3.0], [0.8542, 3.0],
                [0.9507, 2.9177], [1.4167, 0.0]],
    "concrete_cf_per_lf": 3.908, "haunch_ft": 1.0,
    "bars": {"longitudinal": {"size": 5, "count": 12},
             "ties": {"size": 5, "spacing_in": 8},
             "haunch": {"cont": {"size": 4, "count": 2},
                        "dowels": {"size": 5, "spacing_in": 12, "count": 3,
                                   "length_ft": 3.0}}}}


def _barrier_spec(sides=("left",)):
    """A Type B wall in Case 1 with D90 Note 2's optional barrier."""
    d90 = {"schedule": SCHED, "barrier": TCB_836,
           "wingwalls": {"B": {"angle_deg": 30.0, "length_ft": 8.0,
                               "h_far_ft": 1.0, "t_ft": 1.0}}}
    return {"tables": {"type_1_case_1": B3["type_1_case_1"], "d90": d90},
            "structures": [{"name": "HWB", "kind": "headwall",
                            "loading_case": 1, "barrier": True,
                            "design_h_ft": 7.0, "length_ft": 10.0,
                            "pipe": {"dia_ft": 5.0, "center_ft": 5.0, "center_z_ft": 2.5,
                                     "material": "rc"},
                            "wingwalls": [{"type": "B", "side": sd}
                                          for sd in sides]}]}


def test_missing_structures_raises():
    with pytest.raises(ValueError, match="missing"):
        build({}, CTX)


def test_missing_schedule_raises():
    # a project merging only the fixed-rules catalog (no d90.schedule) must
    # fail loud rather than silently emit zero pay steel.
    spec = {"tables": {"type_1_case_1": B3["type_1_case_1"], "d90": {}},
            "structures": [{"name": "HW1", "kind": "headwall",
                            "loading_case": 1, "design_h_ft": 6.0, "length_ft": 10.0,
                            "pipe": {"dia_ft": 5.0, "center_ft": 5.0, "center_z_ft": 2.5,
                                     "material": "rc"},
                            "wingwalls": []}]}
    with pytest.raises(ValueError, match="schedule"):
        build(spec, CTX)


def test_headwall_concrete_and_gate():
    m = build(SPEC, CTX)
    panel = m.element("HW1 headwall panel")
    foot = m.element("HW1 footing")
    assert panel.ifc_class == "IfcWall"
    assert panel.quantities["volume_cf"] > 0
    # Footing is now ONE mitred toe/heel run under headwall + both wingwalls;
    # its volume is the mitred plan x F, NOT a plain 10x5x1 box -- just assert
    # it is a real positive quantity and the gate passes.
    assert foot.ifc_class == "IfcFooting"
    assert foot.quantities["volume_cf"] > 0
    assert "width_ft" not in foot.quantities and "height_ft" not in foot.quantities
    assert run_pre(m).passed
    # The mitred footing and the battered-loft wingwalls carry length+volume
    # only (an irregular prism must not declare L x W x H). The L x W x H ==
    # volume invariant is exercised on the one element that DOES declare all
    # three dims. (No barrier in SPEC: the barrier tests below build one.)
    for nm in m.elements:
        q = nm.quantities
        if all(k in q for k in ("length_ft", "width_ft", "height_ft",
                                "volume_cf")):
            assert (q["length_ft"] * q["width_ft"] * q["height_ft"]
                    == pytest.approx(q["volume_cf"]))


def test_wingwalls_and_reinforcing_emitted():
    m = build(SPEC, CTX)
    assert m.element("HW1 wingwall left").quantities["volume_cf"] > 0
    assert m.element("HW1 wingwall right").quantities["volume_cf"] > 0
    rebar = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    # each element weighs its bars' length at ASTM A615's lb/ft for its size
    plf = {4: 0.668, 5: 1.043, 6: 1.502, 8: 2.670}
    assert rebar
    for e in rebar:
        q = e.quantities
        assert q["weight_lb"] == pytest.approx(
            q["length_ft"] * plf[e.bar_size]), e.name


def test_endwall_kind_builds():
    spec = {**SPEC, "structures": [{**SPEC["structures"][0],
                                    "name": "EW1", "kind": "endwall"}]}
    m = build(spec, CTX)
    assert m.element("EW1 headwall panel").quantities["volume_cf"] > 0
    assert run_pre(m).passed


def test_wingwalls_placed_inboard_mirror():
    # both wingwall plates must sit on the SAME (inboard, +y toward the footing)
    # side of the panel line, i.e. their thickness offset is +y, not one +y and
    # one -y. Guards the Task-2 "+90-CCW normal is the caller's job" contract.
    # (Prism exposes its plan polygon as `.base`; there is no `.plan` attr.)
    m = build(SPEC, CTX)
    for side in ("left", "right"):
        plate = m.element(f"HW1 wingwall {side}").geometry
        ys = [p[1] for p in plate.base]
        assert max(ys) > 1e-9, f"{side} wingwall must extend to +y (inboard)"
        assert min(ys) >= -1e-9, f"{side} wingwall must not cross to -y (outboard)"


def test_wingwall_bad_side_raises():
    # a mistyped side ("Right", "rgt") must fail loud, not silently emit
    # mirrored geometry (the anchor/taper handedness keys off the exact string).
    spec = {**SPEC, "structures": [{**SPEC["structures"][0],
                                    "wingwalls": [{"type": "A", "side": "Right"}]}]}
    with pytest.raises(ValueError, match="side must be"):
        build(spec, CTX)


def test_wingwalls_taper_full_height_at_headwall():
    # The y >= 0 check above is blind to which END is full height (the volume is
    # a mean, order-independent). Pin the taper on the BatteredWall's own
    # top_profile: full height (wall_H) at the panel-connection x, daylighting
    # to h_far at the free-end x -- for BOTH wings. A plate that forgot to place
    # full height at the headwall (short there, full at the channel) fails this.
    # Measured at the wall's OWN two ends, not sampled from `top_profile` at
    # hand-computed plan stations. #314 moved the lol from the earth face to the
    # creek face: the body did not move, but its key stations shifted by one
    # wall thickness along the leg normal, so sampling at the old stations reads
    # mid-wall and fails for no physical reason. The height at its own ends is
    # what this test is about.
    wall_h, h_far_ft = 6.0 + 1.0, 1.0       # design H + the 1'-0" parapet
    m = build(SPEC, CTX)
    for side in ("left", "right"):
        plate = m.element(f"HW1 wingwall {side}").geometry
        # sections run in lol order; each is [lol_base, off_base, off_top, lol_top]
        heights = [max(q[2] for q in s) - min(q[2] for q in s)
                   for s in plate._sections]
        corner = 0 if side == "right" else -1       # the end that meets the panel
        free = -1 if side == "right" else 0
        assert heights[corner] == pytest.approx(wall_h), (
            f"{side} wingwall must be full height at the headwall, got "
            f"{heights[corner]:.4f}")
        assert heights[free] == pytest.approx(h_far_ft), (
            f"{side} wingwall must daylight to h_far at the free end, got "
            f"{heights[free]:.4f}")
        assert heights in (sorted(heights), sorted(heights, reverse=True)), (
            f"{side} wingwall top must taper monotonically: {heights}")


def test_headwall_paycodes_classify():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-d90-headwall.paycodes.yaml")
    pc = pc_mod.load(p)
    m = build(SPEC, CTX)
    pc_mod.apply(m, pc)
    assert m.element("HW1 headwall panel").classifications == ["STRUCT-CONC-HW"]
    steel = m.element("HW1 headwall reinforcing wall_vert #5").classifications
    assert steel == ["BAR-STEEL-HW"]


def test_headwall_example_spec_builds_check_only():
    from pathlib import Path
    from bimforge.author.families.registry import build_from_spec
    spec = (Path(__file__).resolve().parents[1]
            / "examples" / "caltrans-d90-headwall.spec.yaml")
    assert build_from_spec(spec, check_only=True) == 0


def test_headwall_example_full_build_with_bbs(tmp_path):
    from pathlib import Path
    import yaml
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook
    from bimforge.author.families.registry import build_from_spec
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-d90-headwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {"ifc": str(tmp_path / "d.ifc"),
                       "takeoff_map": str(tmp_path / "d-map.yaml"),
                       "bbs": str(tmp_path / "d.bbs.xlsx")}
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    assert (tmp_path / "d.ifc").exists()
    wb = load_workbook(tmp_path / "d.bbs.xlsx")
    rows = list(wb.active.iter_rows(values_only=True))
    assert rows[0] == ("Mark", "Size", "Count", "Length (ft)", "Weight (lb)")
    assert rows[-1][0] == "TOTAL" and rows[-1][4] > 0


def test_headwall_steel_weight_rolls_up_nonzero():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-d90-headwall.paycodes.yaml")
    m = build(SPEC, CTX)
    pc_mod.apply(m, pc_mod.load(p))
    steel_els = [e for e in m.elements
                 if e.classifications == ["BAR-STEEL-HW"]]
    assert steel_els, "no element classified as BAR-STEEL-HW (regex miss?)"
    total = sum(e.quantities["weight_lb"] for e in steel_els)
    assert total > 0
    # every reinforcing element must be classified steel, none miscoded concrete
    for e in m.elements:
        if "headwall reinforcing" in e.name:
            assert e.classifications == ["BAR-STEEL-HW"], e.name


def test_headwall_concrete_weight_rolls_up_nonzero():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-d90-headwall.paycodes.yaml")
    # the barrier asked for, so its concrete path is also exercised
    m = build(_barrier_spec(("left", "right")), CTX)
    pc_mod.apply(m, pc_mod.load(p))
    conc = [e for e in m.elements if e.classifications == ["STRUCT-CONC-HW"]]
    assert conc and sum(e.quantities["volume_cf"] for e in conc) > 0
    names = {e.name for e in conc}
    assert {"HWB headwall panel", "HWB footing",
            "HWB wingwall left", "HWB wingwall right"} <= names
    # ONE continuous rail across both wings + the headwall, paid as the
    # barrier (2025 Standard Specifications 83-3.04), not as headwall concrete
    rail = m.element("HWB headwall barrier rail")
    assert "CONC-BARRIER-836A" in rail.classifications
    assert rail.quantities["volume_cf"] > 0


def test_barrier_is_swept_836_rail_not_a_box():
    # _barrier_spec has a LEFT wing -> the rail crosses the headwall too:
    # left wing (8 in plan) + headwall (10) = 18 ft continuous in plan, and
    # along its top the wing's 8 ft rises 6 ft (7 at the corner to h_far 1):
    # 10 + 10 = 20 ft (2025 Standard Specifications 83-3.04).
    m = build(_barrier_spec(), CTX)
    bar = m.element("HWB headwall barrier rail")
    # length + volume only (irregular prism) -- no box width/height keys
    assert "width_ft" not in bar.quantities and "height_ft" not in bar.quantities
    assert bar.quantities["length_ft"] == pytest.approx(20.0)
    # the real 836 section (~3.9 sf) per plan LF, from its joint up -- a real
    # swept section, not a box; the haunch below the joint is the walls'
    per_lf = bar.quantities["volume_cf"] / 18.0
    assert 3.8 < per_lf < 4.0


def test_barrier_base_rides_the_sloping_wingwall_top():
    m = build(_barrier_spec(), CTX)
    zs = [v[2] for sol in m.element("HWB headwall barrier rail").geometry.body_solids()
          for v in sol["verts"]]
    # top at the headwall corner = design H + the 1'-0" parapet + 3.0; the
    # base (the construction joint) rides the wall top down to h_far=1.0 at
    # the free end, and nothing hangs below it: the haunch is the wall's.
    assert max(zs) == pytest.approx(6.0 + 1.0 + 3.0, abs=1e-6)
    assert min(zs) == pytest.approx(1.0, abs=1e-9)


def test_a_barrier_asked_for_without_its_section_raises():
    # With NEITHER a per-wingwall barrier dict NOR a d90.barrier catalog
    # entry, the family must fail loud rather than silently drop the
    # barrier concrete.
    spec = _barrier_spec()
    del spec["tables"]["d90"]["barrier"]
    with pytest.raises(ValueError, match="barrier asked for"):
        build(spec, CTX)


def test_no_barrier_unless_asked_for():
    """D90 Note 2: the barrier is an option, not a Type B or C rule."""
    spec = _barrier_spec()
    del spec["structures"][0]["barrier"]
    names = {e.name for e in build(spec, CTX).elements}
    assert not any("barrier" in n for n in names)


@pytest.mark.parametrize("change, why", [
    ({"loading_case": 2, "slope_rise_ft": 2.0}, "case 2"),
    ({"wingwalls": [{"type": "A", "side": "left"}]}, "wings ['A']"),
    ({"wingwalls": []}, "wings []"),
])
def test_the_barrier_is_type_b_case_1_only(change, why):
    spec = _barrier_spec()
    spec["tables"]["d90"]["wingwalls"]["A"] = SPEC["tables"]["d90"][
        "wingwalls"]["A"]
    spec["structures"][0].update(change)
    with pytest.raises(ValueError, match=r"Type B wall in Case 1 \(.*"
                       + why.replace("[", r"\[").replace("]", r"\]")):
        build(spec, CTX)


def test_type_c_barrier_is_refused_with_its_new_name():
    spec = _barrier_spec()
    spec["tables"]["d90"]["type_c_barrier"] = TCB_836
    with pytest.raises(ValueError, match="type_c_barrier is now d90.barrier"):
        build(spec, CTX)


# D90's Type C wall on a B3-1B row (fixture values, plumb so the panel is a
# straight extrusion): a 5 ft pipe, design H 0.6 x 5 + 0.5 = 3.5 ft, the
# smallest row at or above it the "4"
TC_ROW = {"W_ft": 6.5, "C_ft": 2.25, "B_ft": 4.25, "T_ft": 1.0, "F_ft": 1.5,
          "batter": "NONE"}
TYPE_C = {"tables": {"type_1_case_2": {
              "max_slope_rise_ft": 40.0,
              "table": {h: TC_ROW for h in ("4", "6", "8", "10", "12")}},
              "d90": {"schedule": SCHED}},
          "structures": [
              {"name": "C1", "wall_type": "C", "loading_case": 2,
               "slope_rise_ft": 6.0, "design_h_ft": 3.5, "length_ft": 12.0,
               "pipe": {"dia_ft": 5.0, "center_ft": 6.0, "material": "rc"}}]}


def _type_c(pipe=None, **change):
    spec = copy.deepcopy(TYPE_C)
    s = spec["structures"][0]
    s.update(change)
    s["pipe"].update(pipe or {})
    return spec


def _below(r, cz, top, a=None):
    """The true area of an ellipse (semi-axes a along u, r up; a = r for a
    circle) below a line `top` over its center."""
    a = r if a is None else a
    d = top - cz
    return (a / r) * (r * r * (math.pi - math.acos(d / r))
                      + d * math.sqrt(r * r - d * d))


def test_a_type_c_wall_is_notched_round_its_pipe():
    """The TYPE C WALL detail: the wall's top 0.6 Dia over the inside invert,
    which is 6" over the top of footing, so the pipe passes above the wall
    and the panel is the wall less the pipe's ellipse below its top."""
    m = build(_type_c(fl_elev_ft=100.0), CTX)
    names = [e.name for e in m.elements]
    assert not [n for n in names if "wingwall" in n]
    panel = m.element("C1 headwall panel")
    face = 12.0 * 3.5 - _below(2.5, 3.0, 3.5)
    # 64 chords inscribed in the arc: a hair more concrete than the curve
    assert panel.quantities["volume_cf"] == pytest.approx(face * 1.0, rel=1e-3)
    assert panel.quantities["volume_cf"] > face * 1.0
    # the flow line is the inside invert, 6" over the top of footing
    assert panel.z_ft == pytest.approx(100.0 - 0.5)
    assert run_pre(m).passed


def test_a_type_c_notch_widens_with_skew():
    m = build(_type_c(skew_deg=30.0), CTX)
    a = 2.5 / math.cos(math.radians(30.0))
    face = 12.0 * 3.5 - _below(2.5, 3.0, 3.5, a)
    assert m.element("C1 headwall panel").quantities["volume_cf"] == \
        pytest.approx(face, rel=1e-3)


def test_a_type_c_pipe_wall_widens_the_notch_about_the_same_center():
    m = build(_type_c(pipe={"wall_t_ft": 0.25}), CTX)
    face = 12.0 * 3.5 - _below(2.75, 3.0, 3.5)
    assert m.element("C1 headwall panel").quantities["volume_cf"] == \
        pytest.approx(face, rel=1e-3)


@pytest.mark.parametrize("dia, h", [(5.0, 3.5), (7.5, 5.0), (16.0, 10.1)])
def test_a_type_c_walls_design_h_is_0_6_dia_plus_6_in(dia, h):
    """Section F-F, Design "H" = 0.6 Dia + 6", for any pipe 60 in or larger:
    the Type A and B elevation's 15'-0" Max is not Type C's."""
    m = build(_type_c(design_h_ft=h, pipe={"dia_ft": dia,
                                          "center_ft": dia / 2 + 1.0},
                      length_ft=dia + 2.0), CTX)
    assert m.element("C1 headwall panel").quantities["volume_cf"] > 0
    with pytest.raises(ValueError, match=r'0\.6 Dia \+ 6" \(Section F-F\), '
                                         r'.* not '):
        build(_type_c(design_h_ft=h + 0.25,
                      pipe={"dia_ft": dia, "center_ft": dia / 2 + 1.0},
                      length_ft=dia + 2.0), CTX)


def test_a_type_c_pipe_is_60_in_or_larger():
    with pytest.raises(ValueError, match=r"under D90's Type C wall, "
                                         r"\"Dia=60\" OR GREATER\""):
        build(_type_c(design_h_ft=0.6 * 4.9 + 0.5, pipe={"dia_ft": 4.9}), CTX)


def test_a_type_c_wall_is_case_2_or_3():
    spec = _type_c(loading_case=1)
    del spec["structures"][0]["slope_rise_ft"]
    with pytest.raises(ValueError, match="B3-1B or B3-1C .*not 1"):
        build(spec, CTX)


@pytest.mark.parametrize("change, what", [
    ({"wingwalls": [{"type": "A", "side": "left"}]}, "wingwalls"),
    ({"parapet_ft": 1.0}, "parapet"),
    ({"barrier": True}, "barrier"),
])
def test_a_type_c_wall_has_no_wings_parapet_or_barrier(change, what):
    with pytest.raises(ValueError, match=f"Type C wall carries no {what}"):
        build(_type_c(**change), CTX)


@pytest.mark.parametrize("pipe, why", [
    ({"center_z_ft": 3.1}, "center_z_ft is 3, not 3.1"),
    ({"wall_t_ft": 0.6}, "on or below the top of footing"),
    # at 6" the outside touches the footing: the notch closes on the
    # panel's bottom edge, an outline touching itself
    ({"wall_t_ft": 0.5}, "on or below the top of footing"),
])
def test_a_type_c_pipes_invert_is_6_in_over_the_footing(pipe, why):
    build(_type_c(pipe={"center_z_ft": 3.0, "wall_t_ft": 0.45}), CTX)
    with pytest.raises(ValueError, match=why):
        build(_type_c(pipe=pipe), CTX)


@pytest.mark.parametrize("bad", ["c", "A", "B"])
def test_the_wall_type_is_c_or_absent(bad):
    with pytest.raises(ValueError, match="wall_type is C"):
        build(_type_c(wall_type=bad), CTX)


def test_a_wing_typed_c_points_to_the_wall_type():
    spec = copy.deepcopy(SPEC)
    spec["tables"]["d90"]["wingwalls"]["C"] = SPEC["tables"]["d90"][
        "wingwalls"]["A"]
    spec["structures"][0]["wingwalls"] = [{"type": "C", "side": "left"}]
    with pytest.raises(ValueError, match="ask for it with wall_type: C"):
        build(spec, CTX)


def test_the_cutoff_wall_is_section_f_fs():
    """1'-0" wide under the toe edge, to 4'-0" below the top of footing: on
    the 1.5 ft footing, 2.5 ft of it below the footing."""
    m = build(_type_c(cutoff_wall=True), CTX)
    cut = m.element("C1 headwall cutoff wall")
    assert cut.ifc_class == "IfcFooting"
    q = cut.quantities
    assert (q["length_ft"], q["width_ft"], q["height_ft"]) == (12.0, 1.0, 2.5)
    assert q["volume_cf"] == pytest.approx(12.0 * 1.0 * 2.5)
    assert "C1 headwall cutoff wall" not in [
        e.name for e in build(_type_c(), CTX).elements]
    assert run_pre(m).passed


def _cutoff(m, mark):
    return [e for e in m.elements
            if e.name.startswith(f"C1 headwall reinforcing {mark} #4 ")]


@pytest.mark.parametrize("cover_in", [2.0, 3.0])
def test_the_cutoff_walls_bars_are_drawn(cover_in):
    """Section F-F's #4 U @ 12 and six additional #4s, each its own bar
    placed in the headwall's frame and held to cover. F-F draws the U's legs
    up through the 1.5 ft footing to just under its top: each U runs from c
    under the top of footing down the cutoff's faces (its 1'-0" under the
    toe edge, y C - 1 to C) and across its bottom, 4'-0" down, at 12 in
    stations spread between the bars' covered limits along the 12 ft wall.
    The longitudinals run the wall less c each end, inside the U's legs at
    three levels: the U's bottom corners, one cover over the footing's
    bottom, and midway."""
    m = build(_type_c(cutoff_wall=True, cover_in=cover_in), CTX)
    c = cover_in / 12.0
    a = c + 0.5 / 24.0                         # #4: 0.5 in, its axis
    us = _cutoff(m, "cutoff_stirrup")
    assert {e.predefined_type for e in us} == {"LIGATURE"}
    # 12 ft less an axis each end, at 12 in: 12 stations (11.67 or 11.5 ft)
    xs = [e.geometry.pts[0][0] for e in us]
    assert len(us) == 12 and xs[0] >= a and xs[-1] <= 12.0 - a
    assert xs[1] - xs[0] == pytest.approx(1.0)
    y1 = max(y for _, y in m.element("C1 headwall cutoff wall").geometry.base)
    y0 = y1 - 1.0
    for got, want in zip(us[0].geometry.pts,
                         [(xs[0], y0 + a, -c), (xs[0], y0 + a, -4.0 + a),
                          (xs[0], y1 - a, -4.0 + a), (xs[0], y1 - a, -c)]):
        assert got == pytest.approx(want)
    for e in us:
        assert e.quantities == {"count": 1, "length_ft": e.geometry.length,
                                "weight_lb": e.geometry.weight}
        # the U's legs on their axes, less what its two bends (centreline
        # radius 3.5 db) round off: 2r - pi r / 2 each
        r = 3.5 * 0.5 / 12.0
        assert e.geometry.length == pytest.approx(
            2 * (4.0 - c - a) + (1.0 - 2 * a) - 2 * r * (2 - math.pi / 2))
    longs = _cutoff(m, "cutoff_long")
    assert len(longs) == 6
    assert {round(e.geometry.length, 9) for e in longs} == {
        round(12.0 - 2 * c, 9)}
    zs = sorted({round(e.geometry.pts[0][2], 9) for e in longs})
    inset = 0.5 / 12.0                          # inside the U, touching it
    assert zs == pytest.approx([-4.0 + a + inset,
                                (-4.0 + a + inset - 1.5 + a) / 2.0,
                                -1.5 + a])
    # #4: 0.668 lb/ft
    assert longs[0].quantities["weight_lb"] == pytest.approx(
        (12.0 - 2 * c) * 0.668)
    assert not [e for e in build(_type_c(), CTX).elements
                if "cutoff" in e.name]


def test_a_type_c_wall_and_its_cutoff_bars_emit_closed_solids(tmp_path):
    """The notched panel and every placed cutoff bar emit as closed solids:
    a 5 ft pipe in a 0.45 ft wall clears the footing by 0.05 ft, so the
    notch stays off the panel's bottom edge (at 0.5 ft it touched it and
    the outline touched itself), and each bar is its swept centreline."""
    pytest.importorskip("ifcopenshell")
    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.gate import _ifc_solid_body_check
    m = build(_type_c(cutoff_wall=True, pipe={"wall_t_ft": 0.45}), CTX)
    panel = m.element("C1 headwall panel").geometry
    assert min(z for _, z in panel.profile if z > 0.0) == pytest.approx(
        0.05, abs=1e-6)
    assert run_pre(m).passed
    out = tmp_path / "type_c.ifc"
    emit_ifc(m, str(out), allow_local=True)
    assert _ifc_solid_body_check(m, str(out)) == []
    import ifcopenshell
    f = ifcopenshell.open(str(out))
    bars = [b for b in f.by_type("IfcReinforcingBar") if "cutoff" in b.Name]
    assert len(bars) == 12 + 6
    assert {b.Representation.Representations[0].Items[0].is_a()
            for b in bars} == {"IfcSweptDiskSolid"}


@pytest.mark.parametrize("dia, h", [(5.0, 3.5), (6.0, 4.1)])
def test_a_type_c_panel_carries_its_design_h_as_a_dimension(dia, h):
    """M.2: Section F-F's Design "H" = 0.6 Dia + 6" is the panel's
    DesignHeight (0.6 x 5 + 0.5 = 3.5, 0.6 x 6 + 0.5 = 4.1), no longer
    said in its description."""
    m = build(_type_c(pipe={"dia_ft": dia}, design_h_ft=h), CTX)
    panel = m.element("C1 headwall panel")
    assert panel.dimensions["DesignHeight"] == h
    assert panel.description is None


# -- typed (X.6), dimensioned (M.2), routed (M.8) ----------------------------
def _type(el) -> tuple:
    """(type name, dictionary class, Reference) an element is typed as."""
    ref = next(iter(el.psets.values()), {}).get("Reference")
    return el.type_name, el.family_class, ref


def _poured(m) -> dict:
    return {el.name: el for el in m.elements
            if el.ifc_class != "IfcReinforcingBar"}


def _untyped(monkeypatch, spec):
    """The same spec built with no D90 classes: what the family built
    before it was typed."""
    from bimforge.author.families import culvert_headwall as ch
    with monkeypatch.context() as mp:
        mp.setattr(ch, "WALL_CLASS", {})
        mp.setattr(ch, "WING_CLASS", {})
        mp.setattr(ch, "BARRIER_CLASS", None)
        return build(spec, CTX)


def _ab_spec(letter):
    spec = copy.deepcopy(SPEC)
    spec["tables"]["d90"]["wingwalls"][letter] = SPEC["tables"]["d90"][
        "wingwalls"]["A"]
    for ww in spec["structures"][0]["wingwalls"]:
        ww["type"] = letter
    return spec


#: Types A and B's one wall, Section B-B's Retaining Wall Type 1
AB = "culvert-headwall-d90-type-ab"
AB_WALL = ("Culvert headwall Type A/B", AB, "D90")
AB_FOOT = ("Culvert headwall Type A/B footing", f"{AB}-footing", "D90")


def _wing(letter):
    return (f"Culvert headwall wingwall Type {letter}",
            f"culvert-headwall-d90-wingwall-type-{letter.lower()}", "D90")


@pytest.mark.parametrize("letter", ["A", "B"])
def test_a_type_a_or_b_headwall_is_typed_by_its_wingwalls(letter,
                                                         monkeypatch):
    """The letter is the wings': the wall and footing are Types A and B's
    one class under either."""
    spec = _ab_spec(letter)
    m = build(spec, CTX)
    got = {n: _type(el) for n, el in _poured(m).items()}
    assert got == {"HW1 headwall panel": AB_WALL, "HW1 footing": AB_FOOT,
                   "HW1 wingwall left": _wing(letter),
                   "HW1 wingwall right": _wing(letter)}
    els = _poured(m)
    assert els["HW1 headwall panel"].psets == {
        "Pset_WallCommon": {"Reference": "D90"}}
    assert els["HW1 footing"].psets == {
        "Pset_FootingCommon": {"Reference": "D90"}}
    # IFC's retaining wall, as its wings are (D90 Section B-B: Type 1)
    assert els["HW1 headwall panel"].predefined_type == "RETAININGWALL"
    assert all(el.typed_late for el in els.values())     # no GlobalId moves
    # the type changes no geometry: the quantities are the untyped build's
    plain = _poured(_untyped(monkeypatch, spec))
    assert all(el.family_class is None for el in plain.values())
    assert {n: el.quantities for n, el in els.items()} == {
        n: el.quantities for n, el in plain.items()}
    assert run_pre(m).passed


def test_a_type_c_headwall_is_typed_by_its_wall_type(monkeypatch):
    spec = _type_c(cutoff_wall=True)
    m = build(spec, CTX)
    c = "culvert-headwall-d90-type-c"
    assert {n: _type(el) for n, el in _poured(m).items()} == {
        "C1 headwall panel": ("Culvert headwall Type C", c, "D90"),
        "C1 footing": ("Culvert headwall Type C footing", f"{c}-footing",
                       "D90"),
        "C1 headwall cutoff wall": ("Culvert headwall Type C cutoff wall",
                                    f"{c}-cutoff", "D90")}
    assert m.element("C1 headwall cutoff wall").psets == {
        "Pset_FootingCommon": {"Reference": "D90"}}
    plain = _poured(_untyped(monkeypatch, spec))
    assert {n: el.quantities for n, el in _poured(m).items()} == {
        n: el.quantities for n, el in plain.items()}


def test_the_barrier_rail_is_typed_as_type_836a():
    """B11-80's Type 836A: the barrier on a retaining wall or wingwall,
    the 1'-0" haunch below its joint (the wall's here)."""
    m = build(_barrier_spec(), CTX)
    rail = m.element("HWB headwall barrier rail")
    assert _type(rail) == ("Concrete barrier Type 836A",
                           "concrete-barrier-836a", "B11-80")
    assert rail.psets == {"Pset_WallCommon": {"Reference": "B11-80"}}
    assert rail.predefined_type == "PARAPET" and rail.typed_late
    assert rail.dimensions == {} and not rail.table_reads


def test_a_wall_with_no_wingwalls_is_types_a_and_bs_wall():
    """The wall and footing are the same under Types A and B, so a wall
    with no wingwalls, and no wall_type, is that wall, sized as SPEC's."""
    spec = copy.deepcopy(SPEC)
    spec["structures"][0]["wingwalls"] = []
    m = build(spec, CTX)
    assert {n: _type(el) for n, el in _poured(m).items()} == {
        "HW1 headwall panel": AB_WALL, "HW1 footing": AB_FOOT}
    assert m.element("HW1 footing").dimensions == {
        "DesignHeight": 6.0, "LoadingCase": "1", "ToeWidth": 1.5,
        "HeelWidth": 3.5}


def test_a_type_a_and_a_type_b_wing_on_one_wall(monkeypatch):
    """D90's elevation draws one headwall with a Type A wing on one side
    and a Type B wing on the other: it builds, each wing its own type, the
    B wing 45 degrees and 10 ft long as the B catalog says, the A wing 30
    and 8."""
    spec = copy.deepcopy(SPEC)
    spec["tables"]["d90"]["wingwalls"]["B"] = {
        "angle_deg": 45.0, "length_ft": 10.0, "h_far_ft": 1.5, "t_ft": 1.0}
    spec["structures"][0]["wingwalls"] = [{"type": "A", "side": "left"},
                                          {"type": "B", "side": "right"}]
    m = build(spec, CTX)
    assert {n: _type(el) for n, el in _poured(m).items()} == {
        "HW1 headwall panel": AB_WALL, "HW1 footing": AB_FOOT,
        "HW1 wingwall left": _wing("A"), "HW1 wingwall right": _wing("B")}
    assert m.element("HW1 wingwall left").quantities["length_ft"] == 8.0
    assert m.element("HW1 wingwall right").quantities["length_ft"] == 10.0
    plain = _poured(_untyped(monkeypatch, spec))
    assert {n: el.quantities for n, el in _poured(m).items()} == {
        n: el.quantities for n, el in plain.items()}
    assert run_pre(m).passed


def test_the_dimensions_are_the_b3_section():
    """M.2 by hand: SPEC's row "6" (C 1'-6", B 3'-6", T 1'-0"), battered
    0.5:12, the panel 6 + 1'-0" parapet = 7 ft tall from the top of
    footing, so its base is 1 + 7 x 0.5 / 12 thick; Case 1 has no slope,
    so no SlopeRise."""
    m = build(_battered_spec(), CTX)
    b = 0.5 / 12.0
    assert m.element("HW1 headwall panel").dimensions == pytest.approx({
        "DesignHeight": 6.0, "LoadingCase": "1", "StemThickness": 1.0,
        "StemBaseThickness": 1.0 + 7.0 * b, "Batter": b})
    assert m.element("HW1 footing").dimensions == {
        "DesignHeight": 6.0, "LoadingCase": "1", "ToeWidth": 1.5,
        "HeelWidth": 3.5}
    for side in ("left", "right"):
        assert m.element(f"HW1 wingwall {side}").dimensions == pytest.approx({
            "DesignHeight": 6.0, "LoadingCase": "1", "StemThickness": 1.0,
            "Batter": b})


def test_a_type_c_walls_dimensions_carry_its_slope():
    """TC_ROW (C 2'-3", B 4'-3", T 1'-0", plumb), Case 2 under a 6 ft rise;
    the cutoff wall's class declares none (F-F's 1'-0" by 4'-0")."""
    m = build(_type_c(cutoff_wall=True), CTX)
    assert m.element("C1 headwall panel").dimensions == {
        "DesignHeight": 3.5, "LoadingCase": "2", "SlopeRise": 6.0,
        "StemThickness": 1.0, "StemBaseThickness": 1.0, "Batter": 0.0}
    assert m.element("C1 footing").dimensions == {
        "DesignHeight": 3.5, "LoadingCase": "2", "SlopeRise": 6.0,
        "ToeWidth": 2.25, "HeelWidth": 4.25}
    assert m.element("C1 headwall cutoff wall").dimensions == {}


def test_each_element_says_what_it_read_so_it_is_routed():
    """M.8: the walls read the row's T and batter, the footing its W, C, B
    and F, the cutoff the toe edge (C) and the footing's bottom (F), all
    from row "6" for design H 6; a project's T changes the walls' route,
    not the footing's."""
    from bimforge.author import modified as mod
    m = build(copy.deepcopy(SPEC), CTX)
    row = ("type_1_case_1", "table", "6")
    walls = ("HW1 headwall panel", "HW1 wingwall left", "HW1 wingwall right")
    for name in walls:
        assert m.element(name).table_reads == {
            row + ("T_ft",): "StemThickness", row + ("batter",): "Batter"}
    assert m.element("HW1 footing").table_reads == {
        row + ("W_ft",): "W_ft", row + ("C_ft",): "ToeWidth",
        row + ("B_ft",): "HeelWidth", row + ("F_ft",): "F_ft"}
    for name in walls + ("HW1 footing",):
        assert m.element(name).table_rows == {
            ("type_1_case_1", "table"): (6.0, "6")}
    assert m.row_lookup is not None
    mod.assign_routes(m, [mod.Difference(row + ("T_ft",), 0.75, 1.0)], "B3")
    assert {n: m.element(n).route for n in walls + ("HW1 footing",)} == {
        **{n: "modified-by-value" for n in walls},
        "HW1 footing": "standard"}
    # Type C: the cutoff reads the toe edge, the footing's bottom and, as
    # the panel and footing do, the slope's limit that admits the section,
    # so a project's 40 ft limit changed routes all three
    tc = build(_type_c(cutoff_wall=True), CTX)
    c = tc.element("C1 headwall cutoff wall")
    crow = ("type_1_case_2", "table", "4")
    limit = ("type_1_case_2", "max_slope_rise_ft")
    assert c.table_reads == {crow + ("C_ft",): "C_ft",
                             crow + ("F_ft",): "F_ft",
                             limit: "max_slope_rise_ft"}
    mod.assign_routes(tc, [mod.Difference(limit, 30.0, 40.0)], "B3")
    assert {el.name: el.route for el in _poured(tc).values()} == {
        "C1 headwall panel": "modified-by-value",
        "C1 footing": "modified-by-value",
        "C1 headwall cutoff wall": "modified-by-value"}


def test_the_cutoff_wall_is_the_type_c_walls():
    spec = copy.deepcopy(SPEC)
    spec["structures"][0]["cutoff_wall"] = True
    with pytest.raises(ValueError, match="the Type C wall's"):
        build(spec, CTX)


def test_a_footing_as_deep_as_the_cutoff_is_refused():
    spec = _type_c(cutoff_wall=True)
    for row in spec["tables"]["type_1_case_2"]["table"].values():
        row["F_ft"] = 4.0
    with pytest.raises(ValueError, match="reaches the cutoff wall's 4 ft"):
        build(spec, CTX)


def test_the_d90_pack_records_the_type_c_wall():
    from bimforge import caltrans
    from bimforge.author.families import culvert_headwall as ch
    c = caltrans.load_table("d90-headwall")["d90"]["wingwall_types"]["C"]
    assert c["dia_min_ft"] == ch.TYPE_C_DIA_MIN_FT == 5.0
    assert (c["design_h"]["per_dia"], c["design_h"]["plus_ft"]) == (
        ch.TYPE_C_H_PER_DIA, ch.TYPE_C_H_PLUS_FT) == (0.6, 0.5)
    cw = c["cutoff_wall"]
    assert (cw["width_ft"], cw["depth_below_top_of_footing_ft"]) == (
        ch.CUTOFF_W_FT, ch.CUTOFF_DEPTH_FT) == (1.0, 4.0)
    assert c["b3_plans"] == ["B3-1B", "B3-1C"] and c["barrier"] == "none"


def test_the_loading_case_is_required():
    spec = copy.deepcopy(SPEC)
    del spec["structures"][0]["loading_case"]
    with pytest.raises(ValueError, match="loading_case missing"):
        build(spec, CTX)


def test_a_slope_case_reads_its_own_b3_table():
    """B3-1B: the 2:1 backslope's row, its rise held to 40'-0"."""
    row = {"W_ft": 7.0, "C_ft": 2.0, "B_ft": 5.0, "T_ft": 1.0, "F_ft": 1.5,
           "batter": "NONE"}
    spec = copy.deepcopy(SPEC)
    spec["tables"]["type_1_case_2"] = {"max_slope_rise_ft": 40.0,
                                       "table": {"6": row}}
    spec["structures"][0].update(loading_case=2, slope_rise_ft=10.0)
    foot = build(spec, CTX).element("HW1 footing")
    assert foot.geometry.thickness == pytest.approx(1.5)
    spec["structures"][0]["slope_rise_ft"] = 41.0
    with pytest.raises(ValueError, match="past the case's 40 ft"):
        build(spec, CTX)


def _max_z(el):
    return max(v[2] for sol in el.geometry.body_solids() for v in sol["verts"])


def test_the_panel_stands_the_parapet_above_design_h():
    """D90 Section B-B: design H to FG, the parapet 1'-0" Min above it."""
    m = build(SPEC, CTX)
    assert _max_z(m.element("HW1 headwall panel")) == pytest.approx(7.0)
    spec = copy.deepcopy(SPEC)
    spec["structures"][0]["parapet_ft"] = 1.5
    assert _max_z(build(spec, CTX).element("HW1 headwall panel")) == \
        pytest.approx(7.5)
    for bad in (0.5, True, "1"):
        spec["structures"][0]["parapet_ft"] = bad
        with pytest.raises(ValueError, match="parapet_ft must be at least 1"):
            build(spec, CTX)


def test_a_parapet_that_stands_the_base_off_the_heel_is_refused():
    """The panel and the wings' corners stand design H + the parapet, their
    back faces battered the whole way, but B3 sizes the heel for design H:
    at 0.5:12 and a 3.5 ft heel the base reaches the heel's edge at 84 ft."""
    spec = _battered_spec()

    def back_and_heel(parapet):
        spec["structures"][0]["parapet_ft"] = parapet
        m = build(spec, CTX)
        panel = [v for so in m.element("HW1 headwall panel").geometry
                 .body_solids() for v in so["verts"]]
        foot = [v for so in m.element("HW1 footing").geometry.body_solids()
                for v in so["verts"]]
        return (min(p[1] for p in panel if abs(p[2]) < 1e-9),
                min(p[1] for p in foot))

    back, heel = back_and_heel(78.0)               # 84 ft: on the edge
    assert heel == pytest.approx(-3.5) and back == pytest.approx(heel)
    for bad in (78.5, 120.0):
        spec["structures"][0]["parapet_ft"] = bad
        with pytest.raises(ValueError,
                           match=r"past the B3 heel's 3\.5 ft; the parapet "
                                 r"can be at most 78\.000 ft"):
            build(spec, CTX)


@pytest.mark.parametrize("dia, ok", [
    (4.9, False), (5.0, True), (15.0, True), (15.1, False)])
def test_the_pipe_dia_is_held_to_5_to_15_ft(dia, ok):
    """D90's Type A and B elevation: "Dia = 5'-0" Min, 15'-0" Max". The
    panel is sized round each pipe, the cover held at 1'-0"."""
    spec = copy.deepcopy(SPEC)
    s = spec["structures"][0]
    s.update(design_h_ft=dia + 1.0, length_ft=dia + 4.0,
             pipe={**s["pipe"], "dia_ft": dia, "center_ft": dia / 2 + 2.0,
                   "center_z_ft": dia / 2})
    table = spec["tables"]["type_1_case_1"]["table"]
    table["16"] = table["6"]
    if ok:
        build(spec, CTX)
    else:
        with pytest.raises(ValueError, match=r"pipe dia .* \"Dia = 5'-0\" "
                                             r"Min, 15'-0\" Max\""):
            build(spec, CTX)


@pytest.mark.parametrize("center_z, ok", [
    (2.5, True),          # crown 5.0: 1'-0" below FG, the Min
    (2.6, False),         # crown 5.1: 0.9 ft
])
def test_the_cover_to_the_crown_is_held_to_1_to_4_ft(center_z, ok):
    """D90's Type A and B elevation: "1'-0" Min, 4'-0" Max" from FG to the
    pipe, FG at design H, the crown at center_z_ft + dia_ft / 2."""
    spec = copy.deepcopy(SPEC)
    spec["structures"][0]["pipe"]["center_z_ft"] = center_z
    if ok:
        build(spec, CTX)
    else:
        with pytest.raises(ValueError, match=r"below FG \(design H 6\), "
                                             r"outside D90's Type A and B "
                                             r"elevation"):
            build(spec, CTX)


@pytest.mark.parametrize("h, ok", [
    (6.5, False),         # crown 5.0: 1.5 ft under the joint, under the Min
    (7.0, True),          # 2'-0" below FG, the Min
    (10.0, True),         # 5'-0", the Max
    (10.25, False),       # 5.25 ft: past the Max
])
def test_under_a_barrier_the_cover_is_2_to_5_ft(h, ok):
    """D90's Optional Section C-C (Barrier parapet): the barrier's
    construction joint at FG, "2'-0" Min, 5'-0" Max" from it to the pipe,
    the crown at 2.5 + 2.5 = 5.0 ft."""
    spec = copy.deepcopy(_barrier_spec())
    spec["structures"][0]["design_h_ft"] = h
    spec["tables"]["type_1_case_1"]["table"]["10"] = (
        spec["tables"]["type_1_case_1"]["table"]["8"])
    if ok:
        build(spec, CTX)
    else:
        with pytest.raises(ValueError, match=r"outside D90's Optional "
                                             r"Section C-C"):
            build(spec, CTX)


def test_the_barrier_replaces_the_parapet():
    """Optional Section C-C draws no parapet under the barrier: its joint is
    at FG, so a parapet asked for with it is refused, and the panel tops
    out at design H (7.0), not a parapet above it."""
    spec = copy.deepcopy(_barrier_spec())
    spec["structures"][0]["parapet_ft"] = 1.0
    with pytest.raises(ValueError, match="the barrier replaces the parapet"):
        build(spec, CTX)
    panel = build(_barrier_spec(), CTX).element("HWB headwall panel").geometry
    assert panel.height == pytest.approx(7.0, abs=1e-9)


def _walled(wall_t, h=6.5, center_z=2.75):
    """SPEC's 5 ft pipe with a wall, its center up so the outside clears the
    footing."""
    spec = copy.deepcopy(SPEC)
    s = spec["structures"][0]
    s["design_h_ft"] = h
    s["pipe"].update(center_z_ft=center_z, wall_t_ft=wall_t)
    return spec


def test_the_cover_runs_to_the_pipes_outside_crown():
    """D90 dimensions the cover to the pipe's outside surface: a 3 in wall
    on the 5 ft pipe takes the crown from 5.25 to 5.5 ft, and the cover
    from 1.25 to the 1'-0" Min."""
    build(_walled(0.25), CTX)                    # outside crown 5.5: 1.0 ft
    with pytest.raises(ValueError, match=r"outside crown at 5\.5 ft stands "
                                         r"0\.75 ft below FG"):
        build(_walled(0.25, h=6.25), CTX)
    build(_walled(0.0, h=6.25), CTX)             # no wall: the crown 5.25


def test_the_opening_is_the_pipes_outside_and_the_flow_line_its_inside():
    bare, walled = build(_walled(0.0), CTX), build(_walled(0.25), CTX)
    cut = (bare.element("HW1 headwall panel").quantities["volume_cf"]
           - walled.element("HW1 headwall panel").quantities["volume_cf"])
    # plumb, square through a 1 ft panel: the ring between r 2.5 and 2.75
    assert cut == pytest.approx(math.pi * (2.75 ** 2 - 2.5 ** 2) * 1.0)
    lifts = []
    for spec in (_walled(0.0), _walled(0.25)):
        spec["structures"][0]["fl_elev_ft"] = 100.0
        m = build(spec, CTX)
        lifts.append(m.element("HW1 headwall panel").z_ft)
    # the flow line is the inside invert, center_z - dia / 2, wall or none
    assert lifts == [pytest.approx(100.0 - 0.25)] * 2
    # the RC hoops ("2-#6 O") ring the outside: each 2 pi x 0.25 ft
    # longer, as many of them
    bars = [m.element("HW1 headwall reinforcing pipe_dist #6").quantities
            for m in (bare, walled)]
    assert bars[1]["count"] == bars[0]["count"] == 2
    assert (bars[1]["length_ft"] - bars[0]["length_ft"]) / bars[0]["count"] \
        == pytest.approx(2 * math.pi * 0.25)


@pytest.mark.parametrize("bad", [-0.1, True, "0.25"])
def test_a_wall_thickness_is_a_number_of_0_or_more(bad):
    with pytest.raises(ValueError, match="wall_t_ft must be a thickness"):
        build(_walled(bad), CTX)


def test_the_cover_max_is_4_ft():
    spec = copy.deepcopy(SPEC)
    s = spec["structures"][0]
    s["design_h_ft"] = 9.0           # crown 5.0: 4'-0" below FG, the Max
    spec["tables"]["type_1_case_1"]["table"]["9"] =         spec["tables"]["type_1_case_1"]["table"]["6"]
    build(spec, CTX)
    s["design_h_ft"] = 9.25          # 4.25 ft: past the Max
    with pytest.raises(ValueError, match="stands 4.25 ft below FG"):
        build(spec, CTX)


def test_design_h_is_held_to_21_ft():
    spec = copy.deepcopy(SPEC)
    spec["structures"][0]["design_h_ft"] = 21.5
    with pytest.raises(ValueError, match="past D90's 21 ft"):
        build(spec, CTX)


def test_barrier_concrete_and_steel_classify_correctly():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-d90-headwall.paycodes.yaml")
    m = build(_barrier_spec(), CTX)
    pc_mod.apply(m, pc_mod.load(p))
    assert sorted(m.element("HWB headwall barrier rail").classifications) == [
        "B836A-CONC", "CONC-BARRIER-836A"]
    # the barrier's bars go with the barrier, their length into the wall
    # too: the haunch's #4 Cont and #5 U are B11-80's (the barrier sheet's)
    tie = next(e for e in m.elements if " tie #" in e.name)
    assert tie.classifications == ["B836A-REBAR"]
    dowel = next(e for e in m.elements if "haunch_dowel" in e.name)
    assert dowel.classifications == ["B836A-REBAR"]
    cont = next(e for e in m.elements if "haunch_cont" in e.name)
    assert cont.classifications == ["B836A-REBAR"]


def test_footing_self_intersection_raises():
    # A short, steeply-flared wingwall on a wide toe folds the mitred toe/heel
    # plan ring back over itself; the family must fail loud rather than emit a
    # tangled footing solid. Guards the self-intersection check (which otherwise
    # never fires on any passing test -- a vacuous safety net). This config
    # (60 deg flare, 2 ft legs, C=8) self-intersects WITHOUT tripping
    # mitre_offset's ~135 deg limit first, so it exercises the guard itself.
    big_c = {"type_1_case_1": {"table": {
        "6": {"W_ft": 11.5, "C_ft": 8.0, "B_ft": 3.5, "T_ft": 1.0, "F_ft": 1.0,
              "batter": "NONE"}}}}
    spec = {"tables": {"type_1_case_1": big_c["type_1_case_1"],
                       "d90": {"schedule": SCHED,
                               "wingwalls": {"A": {"angle_deg": 60.0,
                                                   "length_ft": 2.0,
                                                   "h_far_ft": 1.0, "t_ft": 1.0}}}},
            "structures": [{"name": "HW1", "kind": "headwall", "loading_case": 1, "design_h_ft": 6.0,
                            "length_ft": 10.0,
                            "pipe": {"dia_ft": 5.0, "center_ft": 5.0, "center_z_ft": 2.5,
                                     "material": "rc"},
                            "wingwalls": [{"type": "A", "side": "left"},
                                          {"type": "A", "side": "right"}]}]}
    with pytest.raises(ValueError, match="self-intersect"):
        build(spec, CTX)


def test_headwall_pipe_dist_rc_vs_metal():
    # RC pipe emits pipe-distribution bars; metal pipe emits none (manufacturer
    # hook bolts) -- pins the branch the example spec (HWIN rc / EWOUT metal)
    # was built to demonstrate.
    rc = build(SPEC, CTX)
    assert any("pipe_dist" in e.name for e in rc.elements
               if e.ifc_class == "IfcReinforcingBar")
    metal_spec = {**SPEC, "structures": [
        {**SPEC["structures"][0],
         "pipe": {**SPEC["structures"][0]["pipe"], "material": "metal"}}]}
    metal = build(metal_spec, CTX)
    assert not any("pipe_dist" in e.name for e in metal.elements
                   if e.ifc_class == "IfcReinforcingBar")


def test_footing_runs_under_headwall_and_both_wingwalls():
    m = build(SPEC, CTX)
    foot = m.element("HW1 footing").geometry
    xs = [p[0] for p in foot.base]
    assert min(xs) < -1.0 and max(xs) > 10.0 + 1.0      # extends under both wings
    assert m.element("HW1 footing").quantities["volume_cf"] > 0


def test_wingwall_stems_are_battered_lofts_inboard():
    m = build(SPEC, CTX)
    for side in ("left", "right"):
        w = m.element(f"HW1 wingwall {side}")
        assert w.ifc_class == "IfcWall" and w.quantities["volume_cf"] > 0
        ys = [p[1] for p in w.geometry.base]
        assert max(ys) > 1e-9 and min(ys) >= -1e-9        # inboard +Y


def _default_invert(s):
    """SPEC's structure with its pipe's invert at the default 6 in up, the
    design H raised 6 in (the B3 row's grace) to keep the 1'-0" cover."""
    pipe = {k: v for k, v in s["pipe"].items() if k != "center_z_ft"}
    return {**s, "design_h_ft": 6.5, "pipe": pipe}


def test_fl_places_pipe_invert_at_flowline():
    # FL = pipe invert. center_z defaults to r + 0.5 (r=2.5 -> invert sits 0.5 ft
    # above the local datum), so the structure lifts by fl - 0.5 and the EMITTED
    # invert (z_ft + invert_local) lands EXACTLY at fl_elev_ft. Bearing/offset
    # are still set; the two structures are opposites, placed apart.
    s0 = _default_invert(SPEC["structures"][0])
    spec = {**SPEC, "structures": [
        {**s0, "name": "HWIN", "kind": "headwall",
         "fl_elev_ft": 100.0, "bearing_deg": 0.0, "position_ft": [0.0, 0.0]},
        {**s0, "name": "EWOUT", "kind": "endwall",
         "fl_elev_ft": 96.0, "bearing_deg": 180.0, "position_ft": [0.0, 40.0]}]}
    m = build(spec, CTX)
    invert_local = (2.5 + 0.5) - 2.5                 # center_z(default) - r = 0.5
    hw = [e for e in m.elements if e.name.startswith("HWIN ")]
    ew = [e for e in m.elements if e.name.startswith("EWOUT ")]
    assert hw and ew
    # emitted invert == z_ft + invert_local must equal fl_elev_ft (reverting the
    # fix to z_ft == fl_elev would land the invert at 100.5 and fail here).
    assert all(e.bearing_deg == 0.0 and e.y_ft == 0.0
               and e.z_ft + invert_local == pytest.approx(100.0) for e in hw)
    assert all(e.bearing_deg == 180.0 and e.y_ft == 40.0
               and e.z_ft + invert_local == pytest.approx(96.0) for e in ew)
    assert run_pre(m).passed                          # placement doesn't break gate


def test_fl_is_model_z_relative_to_base_h():
    # The model frame is z = elevation - base_h (ProjectContext.local): with the
    # project base at elevation 90, an FL of 100 puts the emitted invert at
    # model z 10, not 100 (the build used to drop base_h and float the
    # structure base_h ft above its flow line in every consumer).
    ctx = ProjectContext(name="hw", guid_ns=uuid.UUID(int=90), base_h=90.0)
    spec = {**SPEC, "structures": [
        {**_default_invert(SPEC["structures"][0]), "name": "HWIN",
         "kind": "headwall", "fl_elev_ft": 100.0}]}
    m = build(spec, ctx)
    invert_local = (2.5 + 0.5) - 2.5
    hw = [e for e in m.elements if e.name.startswith("HWIN ")]
    assert hw and all(e.z_ft + invert_local == pytest.approx(10.0) for e in hw)


def test_endwall_fl_above_headwall_raises():
    with pytest.raises(ValueError, match="EW .* HW|flow line"):
        build({**SPEC, "structures": [
            {**SPEC["structures"][0], "name": "A", "kind": "headwall",
             "fl_elev_ft": 90.0},
            {**SPEC["structures"][0], "name": "B", "kind": "endwall",
             "fl_elev_ft": 95.0}]}, CTX)     # outlet higher than inlet -> raise


def test_placement_default_zero_is_unplaced():
    # default SPEC (no bearing/offset/FL) leaves every element at the origin,
    # so existing single-structure output is unchanged.
    m = build(SPEC, CTX)
    for e in m.elements:
        assert e.bearing_deg == 0.0 and e.x_ft == 0.0 and e.y_ft == 0.0 and e.z_ft == 0.0


def test_headwall_example_full_build_qto_and_paycode_rollup(tmp_path):
    # Companion to the BBS full-build test: the same example must also surface a
    # positive concrete volume in the QTO xlsx and roll BOTH pay quantities up
    # nonzero through the example paycodes (concrete CF and steel LB).
    from pathlib import Path
    import yaml
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook
    from bimforge.author.families.registry import build_from_spec, load_spec
    from bimforge.author import paycodes as pc_mod
    from bimforge.author.project import ProjectContext
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-d90-headwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {"ifc": str(tmp_path / "d.ifc"),
                       "takeoff_map": str(tmp_path / "d-map.yaml"),
                       "qto": str(tmp_path / "d.qto.xlsx"),
                       "bbs": str(tmp_path / "d.bbs.xlsx")}
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0     # gate passes / rc 0
    assert (tmp_path / "d.ifc").exists()

    # QTO surfaces a positive concrete quantity (STRUCT-CONC-HW, unit CY).
    wb = load_workbook(tmp_path / "d.qto.xlsx")
    summary = {r[0]: r for r in wb["Summary"].iter_rows(values_only=True)}
    conc_row = summary["STRUCT-CONC-HW"]
    assert conc_row[4] == "CY" and conc_row[3] > 0        # Modelled CY positive

    bbs = load_workbook(tmp_path / "d.bbs.xlsx")
    rows = list(bbs.active.iter_rows(values_only=True))
    assert rows[-1][0] == "TOTAL"

    # Both pay quantities roll up nonzero through paycodes.apply: concrete
    # volume_cf for STRUCT-CONC-HW AND steel weight_lb for BAR-STEEL-HW.
    full = load_spec(src)
    ctx = ProjectContext.from_spec(full["project"])
    pc = pc_mod.load(full["paycodes"])
    m = build(full["params"], ctx)
    pc_mod.apply(m, pc)
    conc = [e for e in m.elements if e.classifications == ["STRUCT-CONC-HW"]]
    steel = [e for e in m.elements
             if e.classifications in (["BAR-STEEL-HW"], ["B836A-REBAR"])]
    assert conc and sum(e.quantities["volume_cf"] for e in conc) > 0
    # every bar is paid, the headwall's under BAR-STEEL-HW and the barrier's
    # under B836A-REBAR, and the BBS totals the same steel
    bars = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    assert steel and steel == bars
    lb = sum(e.quantities["weight_lb"] for e in bars)
    assert rows[-1][4] == pytest.approx(lb)


def test_swept_wingwall_footing_descends():
    # base_drop_ft descends the footing top along the wing; free end sits below 0.
    spec = {**SPEC, "structures": [{**SPEC["structures"][0],
        "wingwalls": [{"type": "A", "side": "left", "base_drop_ft": 3.0, "footing": "swept"},
                      {"type": "A", "side": "right", "base_drop_ft": 3.0, "footing": "swept"}]}]}
    m = build(spec, CTX)
    foot = m.element("HW1 footing").geometry
    zbots = [v[2] for sec in foot._sections for v in sec]   # any footing z
    assert min(zbots) < -1.0                                  # descended below datum
    assert run_pre(m).passed


# --- #314: which FACE batters ------------------------------------------------

#: B3-1A Type 1 Case 1 row 6 with the batter the sheet actually gives, in place
#: of the shipped fixture's "NONE". That NONE is why nothing here caught #314:
#: with zero batter the two faces are indistinguishable, so no fixture in this
#: file could tell a wall battered on the creek side from one battered on the
#: earth side. The flare was never the missing ingredient -- SPEC already flares
#: both wings 30 degrees -- the batter was.
def _battered_spec():
    spec = copy.deepcopy(SPEC)
    spec["tables"]["type_1_case_1"]["table"]["6"]["batter"] = "0.5:12"
    return spec


def test_wingwall_stems_stand_plumb_on_the_channel_and_batter_toward_the_earth():
    """#314. `BatteredWall`'s lol IS its plumb face and it batters the face it
    offsets toward, so handing it the earth-side line battered the exposed CREEK
    face and stood the wall plumb on the retained earth -- backwards to B3-1A
    Type 1. The magnitude was right (0.25 ft over a 6 ft wall, 0.5:12), only the
    side, so no volume and no length moved and nothing noticed. On a flared wing
    each base then stood PROUD of the panel's exposed face and crossed back
    inside it partway up: a visible non-plumb twist on the front elevation.

    -Y is the retained earth here and +Y the channel, fixed by the footing: it
    is built `side=-1.0`, which puts the toe (C) on +Y and the heel (B) on -Y.
    """
    from bimforge.author.primitives import outward_normals
    m = build(_battered_spec(), CTX)
    for side in ("left", "right"):
        plate = m.element(f"HW1 wingwall {side}").geometry
        assert plate.batter == pytest.approx(0.5 / 12.0), "fixture lost its batter"
        for i, s in enumerate(plate._sections):
            lol_base, off_base, off_top, lol_top = s
            # the lol face is PLUMB: identical plan position at base and top
            assert lol_base[0] == pytest.approx(lol_top[0], abs=1e-12)
            assert lol_base[1] == pytest.approx(lol_top[1], abs=1e-12), (
                f"{side} section {i}: the lol face is not plumb")
            # the offset face BATTERS by exactly H*batter, measured square to
            # the face (the mitred corner section runs along the mitre, #24) ...
            n = outward_normals(plate.lol, +1.0)[0]
            spread = abs((off_base[0] - off_top[0]) * n[0]
                         + (off_base[1] - off_top[1]) * n[1])
            h = lol_top[2] - lol_base[2]
            assert spread == pytest.approx(h * plate.batter, abs=1e-9), (
                f"{side} section {i}: {spread:.6f} ft of batter over {h:.4f} ft "
                f"of wall is not 0.5:12")
            # ... and it leans toward the retained earth, -Y
            if h > 1e-9:
                assert off_base[1] < off_top[1] - 1e-9, (
                    f"{side} section {i}: the base thickening leans to +Y, the "
                    f"channel. B3-1A batters the RETAINED-EARTH face and keeps "
                    f"the exposed face plumb.")


def test_putting_the_batter_on_the_right_face_kept_the_top_of_wall():
    """#314 slid the lol one wall thickness onto the creek face and offset back
    the other way, so only the base thickening swapped sides. The same wing
    built the old way (lol on the earth face, offset toward the channel, the
    same mitre) has the identical top-of-wall footprint: the wall did not move.
    """
    from bimforge.author.primitives import BatteredWall, outward_normals
    m = build(_battered_spec(), CTX)
    T, batter = 1.0, 0.5 / 12.0
    for side in ("left", "right"):
        fixed = m.element(f"HW1 wingwall {side}").geometry
        ci = -1 if side == "left" else 0
        earth_corner = fixed._sections[ci][2][:2]          # earth face, top
        n_earth = outward_normals(fixed.lol, +1.0)[0]
        free = fixed.lol[0] if side == "left" else fixed.lol[-1]
        free = (free[0] + n_earth[0] * T, free[1] + n_earth[1] * T)
        lol = [free, earth_corner] if side == "left" else [earth_corner, free]
        top = [(p[0], e) for p, e in zip(lol, (
            (1.0, 7.0) if side == "left" else (7.0, 1.0)))]
        nb = (earth_corner[0] + (1.0 if side == "left" else -1.0), 0.0)
        was = BatteredWall(
            "pre-#314", lol=lol, top_profile=top, key_index=0, base_el=0.0,
            t_top=T, batter=batter, side=-1.0,
            mitre_to=nb if side == "left" else None,
            mitre_from=nb if side == "right" else None)
        top_fixed = sorted((round(q[0], 9), round(q[1], 9), round(q[2], 9))
                           for s in fixed._sections for q in (s[2], s[3]))
        top_was = sorted((round(q[0], 9), round(q[1], 9), round(q[2], 9))
                         for s in was._sections for q in (s[2], s[3]))
        assert top_fixed == top_was, f"{side}: the wall moved"


# --- #24: the panel batters too, and the wings close on it ------------------

def test_the_panel_batters_toward_the_earth_with_its_creek_face_plumb():
    m = build(_battered_spec(), CTX)
    panel = m.element("HW1 headwall panel").geometry
    assert panel.batter == pytest.approx(0.5 / 12.0)
    v = panel.body_solids()[0]["verts"]
    assert {round(p[1], 9) for p in v if p[1] > 0.5} == {1.0}        # plumb, y = T
    base_earth = min(p[1] for p in v if p[2] == 0.0)
    # the batter over the whole panel, design H + the 1'-0" parapet
    assert base_earth == pytest.approx(-7.0 * 0.5 / 12.0)


@pytest.mark.parametrize("batter", ["NONE", "0.5:12"])
def test_each_wing_closes_on_the_panel_end_with_no_gap_or_overlap(batter):
    """The wing's corner section IS the panel's end face: the same four points
    (creek base, earth base, earth top, creek top). Anything else is a plumb
    step at the creek face, a wing proud of the panel, or concrete counted
    twice, which is what ending the wing square to its own leg produced."""
    spec = copy.deepcopy(SPEC)
    spec["tables"]["type_1_case_1"]["table"]["6"]["batter"] = batter
    m = build(spec, CTX)
    panel = m.element("HW1 headwall panel").geometry
    k0, k1 = panel.end_slopes
    assert k0 > 0 and k1 < 0, "a 30 deg flare must mitre both ends"
    v = panel.body_solids()[0]["verts"]
    for side, k, x_end in (("left", k0, 0.0), ("right", k1, 10.0)):
        end = {tuple(round(c, 9) for c in p) for p in v
               if abs(p[0] - (x_end + k * p[1])) < 1e-9}
        wing = m.element(f"HW1 wingwall {side}").geometry
        corner = wing._sections[-1 if side == "left" else 0]
        assert {tuple(round(c, 9) for c in p) for p in corner} == end, (
            f"{side}: the wing's corner section is not the panel's end face")


def test_the_mitre_trims_the_concrete_the_square_ends_double_counted():
    """Square-ended wings overlapped the panel in plan; mitred, the panel is
    shorter at its creek face by T*tan(a/2) a side and the wings stop on it."""
    m = build(SPEC, CTX)
    panel = m.element("HW1 headwall panel").geometry
    k0, k1 = panel.end_slopes
    assert k0 == pytest.approx(math.tan(math.radians(15.0)), abs=1e-9)
    assert k1 == pytest.approx(-math.tan(math.radians(15.0)), abs=1e-9)


# --- G.2e: each volume counted once ------------------------------------------
#
# The footing is poured first and keeps its body; each wing stands on it, the
# Type 836 rail stands on the walls from its construction joint up (2025
# Standard Plans B11-80 / D90: the joint is at finished grade, at the top of
# the haunch, which is poured with the wall), and nothing shares a volume.

def _solid(el):
    from bimforge.author.manifold_solids import solid_of
    return solid_of(el.geometry.body_solids())


def _concrete(m, prefix):
    return [e for e in m.elements if e.name.startswith(prefix + " ")
            and e.ifc_class != "IfcReinforcingBar"]


def _common_cf(m, prefix):
    """{(name, name): cf} of every pair of `prefix`'s concrete that shares
    more than 1e-9 cf (all in the structure's own frame)."""
    els = _concrete(m, prefix)
    solids = {e.name: _solid(e) for e in els}
    out = {}
    for i, a in enumerate(els):
        for b in els[i + 1:]:
            v = (solids[a.name] ^ solids[b.name]).volume()
            if v > 1e-9:
                out[(a.name, b.name)] = v
    return out


def _footing_top_z(fr, x, y):
    """The z of the footing's emitted top over plan point x, y: each bay's
    top quad is the two triangles loft_faces splits it into, (heel_a, toe_a,
    toe_b) and (heel_a, toe_b, heel_b) of the ring [toe_bot, heel_bot,
    heel_top, toe_top]."""
    for a, b in zip(fr._sections, fr._sections[1:]):
        for p, q, r in ((a[2], a[3], b[3]), (a[2], b[3], b[2])):
            d = (q[0] - p[0]) * (r[1] - p[1]) - (r[0] - p[0]) * (q[1] - p[1])
            if abs(d) < 1e-12:
                continue                        # a riser: no plan extent
            u = ((x - p[0]) * (r[1] - p[1]) - (r[0] - p[0]) * (y - p[1])) / d
            v = ((q[0] - p[0]) * (y - p[1]) - (x - p[0]) * (q[1] - p[1])) / d
            if u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9:
                return p[2] + u * (q[2] - p[2]) + v * (r[2] - p[2])
    raise AssertionError(f"{x}, {y} is not over the footing")


def _graded(spec, mode):
    spec = copy.deepcopy(spec)
    for w in spec["structures"][0]["wingwalls"]:
        w.update(base_drop_ft=3.0, footing=mode)
    return spec


_BOTH = _barrier_spec(("left", "right"))


@pytest.mark.parametrize("mode", ["swept", "stepped"])
@pytest.mark.parametrize("spec, name", [(SPEC, "HW1"), (_BOTH, "HWB")],
                         ids=["no barrier", "barrier"])
def test_the_wing_base_lies_on_the_footing_top(spec, name, mode):
    """Every point of each wing's base edges -- the creek face's and the
    earth face's, sampled every tenth of each bay, and across each section --
    stands at the footing top's z over it, within 1e-6 ft. On a swept wing
    the footing's top bay from the corner's mitre to the free end is twisted
    (a level line on the mitre against a level line square to the leg 3 ft
    lower), so it is two planes folded on a crease; a base drawn straight
    from the corner to the free end cuts into one plane and floats over the
    other (the old 0.77 cf / 0.17 cf overlaps). Its corner also read the
    footing's level one wall thickness along the leg, below the corner's."""
    m = build(_graded(spec, mode), CTX)
    fr = m.element(f"{name} footing").geometry
    for side in ("left", "right"):
        rings = m.element(f"{name} wingwall {side}").geometry._sections
        for a, b in zip(rings, rings[1:]):
            for k in range(11):
                f = k / 10.0
                for p in (tuple(a[j][c] + (b[j][c] - a[j][c]) * f
                                for c in range(3)) for j in (0, 1)):
                    assert p[2] == pytest.approx(
                        _footing_top_z(fr, p[0], p[1]), abs=1e-6), (
                        f"{side} wing base at {p} is off the footing top")
        for ring in rings:
            for k in range(11):
                f = k / 10.0
                p = tuple(ring[0][c] + (ring[1][c] - ring[0][c]) * f
                          for c in range(3))
                assert p[2] == pytest.approx(
                    _footing_top_z(fr, p[0], p[1]), abs=1e-6)


@pytest.mark.parametrize("mode", ["flat", "swept", "stepped"])
@pytest.mark.parametrize("spec, name", [(SPEC, "HW1"), (_BOTH, "HWB")],
                         ids=["no barrier", "barrier"])
def test_no_two_elements_share_a_volume(spec, name, mode):
    """The footing, the panel, both wings and the rail meet on faces: no
    pair shares as much as 1e-6 cf (manifold3d, each element's own body)."""
    pytest.importorskip("manifold3d")
    m = build(_graded(spec, mode), CTX)
    shared = {k: v for k, v in _common_cf(m, name).items() if v > 1e-6}
    assert shared == {}


def test_the_example_reports_no_overlap():
    """The example's two structures, as the overlap check (G.2) reads them:
    no finding at all, where it used to report five."""
    pytest.importorskip("manifold3d")
    from pathlib import Path
    from bimforge.author.families.registry import load_spec
    from bimforge.author.project import ProjectContext
    from bimforge.bim.overlap import Declared, Item, find_overlaps
    full = load_spec(Path(__file__).resolve().parents[1] / "examples"
                     / "caltrans-d90-headwall.spec.yaml")
    m = build(full["params"], ProjectContext.from_spec(full["project"]))
    for name in ("HWIN", "EWOUT"):
        items = [Item(e.name, e.name, "host", _solid(e))
                 for e in _concrete(m, name)]
        assert len(items) == (5 if name == "EWOUT" else 4)
        assert find_overlaps(items, Declared()) == []
        assert max(_common_cf(m, name).values(), default=0.0) < 1e-6


#: B11-80's Type 836 section (the pack's profile, TCB_836): its area by the
#: shoelace, sum(t_i z_i+1 - t_i+1 z_i) / 2 round its nine points, by hand:
#:    0 + 0.458325 + 0.131865 - 0.326334 - 0.336183 - 3.2502 - 0.359800
#:      - 4.133506 + 0 = -7.815833  ->  3.907917 sf (the pack's band
#: integration says 3.908 sf/lf).
AREA_836 = 3.907917


def test_the_rail_starts_at_the_construction_joint():
    """The rail's lowest point at each of its sections is the top of the
    wall under it -- the joint -- and every point of the section is above
    it; the free ends, the lowest joints, stand at h_far 1.0."""
    m = build(_BOTH, CTX)
    rail = m.element("HWB headwall barrier rail").geometry
    walls = [m.element(f"HWB wingwall {s}").geometry for s in ("left",
                                                                 "right")]
    joints = sorted({round(min(p[2] for p in sec), 9)
                     for sec in rail._sections})
    assert joints[0] == pytest.approx(1.0, abs=1e-9)
    tops = {round(w_sec[-1][2], 9) for w in walls for w_sec in w._sections}
    # wing tops, or the panel's at FG, design H 7.0 (no parapet under it)
    assert set(joints) <= tops | {7.0}


def test_the_rail_is_the_836_section_above_the_joint():
    """On a straight run its sections are parallel, so the swept body is the
    section times the run, however it slopes: area x 10 ft, the area by hand
    (AREA_836) -- no haunch below the joint."""
    from bimforge.author.barrier_section import BarrierSection
    from bimforge.author.culvert_headwall_wingwall import rail_barrier
    section = BarrierSection("836", "3.0", {"barriers": {"836": {
        "shape": "single_slope", "variants": {"3.0": TCB_836}}}})
    rail = rail_barrier("r", [(0.0, 0.0), (10.0, 0.0)],
                        [(0.0, 7.0), (10.0, 4.0)], section, seat=1.0)
    assert rail.volume_cf == pytest.approx(AREA_836 * 10.0, abs=1e-4)
    zs = [p[2] for sec in rail._sections for p in sec]
    assert min(zs) == pytest.approx(4.0, abs=1e-12)  # the joint, the low end


def test_the_haunch_is_the_panels():
    """The panel under the rail gains the haunch, by hand. The rail's traffic
    face base stands ov = 1.4167 - (-0.3333) - T (1.0) = 0.75 ft past the
    earth face; the haunch drops 1.0 there and its 1:1 soffit runs back to
    the (plumb, batter NONE) earth face 1.75 down. At depth d below the top
    it is 1.75 - o deep at offset o, so
        A = int_0^0.75 (1.75 - o) do = 1.03125 sf,
        Q = int_0^0.75 o (1.75 - o) do = 0.3515625 sf-ft.
    The panel's ends are the 30-degree wings' mitres, x = -o tan 15 and
    L + o tan 15 at o toward the earth, so the strip at offset o is
    10 + 2 o tan 15 long: V = 10 A + 2 tan 15 Q = 10.500901 cf.
    The barrier replaces the parapet (D90 Optional Section C-C, its joint
    at FG), so the panel loses the 1'-0" x T (1.0) parapet the plain wall
    stands above design H. Its strip at offset o toward the creek is
    10 - 2 o tan 15 long: 10 - tan 15 = 9.732051 cf. Net 0.768851 cf."""
    plain = build({**_BOTH, "structures": [
        {k: v for k, v in _BOTH["structures"][0].items() if k != "barrier"}]},
        CTX)
    barrier = build(_BOTH, CTX)
    gain = (barrier.element("HWB headwall panel").quantities["volume_cf"]
            - plain.element("HWB headwall panel").quantities["volume_cf"])
    t15 = math.tan(math.radians(15.0))
    haunch = 10.0 * 1.03125 + 2.0 * t15 * 0.3515625
    parapet = 1.0 * (10.0 - t15)
    assert gain == pytest.approx(haunch - parapet, abs=1e-6)
    # ... and the wings gain theirs; each body still closes on its own
    for side in ("left", "right"):
        assert (barrier.element(f"HWB wingwall {side}").quantities["volume_cf"]
                > plain.element(f"HWB wingwall {side}").quantities["volume_cf"]
                + 1.0)


def test_the_example_counts_each_volume_once():
    """Each structure's concrete, summed element by element, is the volume
    of their union: nothing is counted twice."""
    pytest.importorskip("manifold3d")
    import manifold3d as m3
    from pathlib import Path
    from bimforge.author.families.registry import load_spec
    from bimforge.author.project import ProjectContext
    full = load_spec(Path(__file__).resolve().parents[1] / "examples"
                     / "caltrans-d90-headwall.spec.yaml")
    m = build(full["params"], ProjectContext.from_spec(full["project"]))
    for name in ("HWIN", "EWOUT"):
        solids = [_solid(e) for e in _concrete(m, name)]
        union = m3.Manifold.batch_boolean(solids, m3.OpType.Add).volume()
        assert sum(s.volume() for s in solids) == pytest.approx(union,
                                                                abs=1e-5)


def test_the_rail_is_paid_as_type_836a_barrier_by_the_length_along_its_top():
    """2025 Standard Specifications 83-3.04: "The payment quantity for
    concrete barriers ... is the length measured along the top of the
    barrier", item 839742 CONCRETE BARRIER (TYPE 836A), LF: B11-80's
    Type 836A, the barrier on a retaining wall or wingwall. Along the top
    here: each 30-degree wing is 8 ft in plan and its top falls 6 ft (7.0
    at the corner to h_far 1.0), sqrt(8^2 + 6^2) = 10 ft, and the panel 10
    ft level: 30 ft."""
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    pc = pc_mod.load(Path(__file__).resolve().parents[1] / "examples"
                     / "caltrans-d90-headwall.paycodes.yaml")
    m = build(_BOTH, CTX)
    pc_mod.apply(m, pc)
    rail = m.element("HWB headwall barrier rail")
    lf = [c for c in rail.classifications
          if pc.codes[c].get("measure") == "Length"]
    assert lf == ["CONC-BARRIER-836A"]
    code = pc.codes["CONC-BARRIER-836A"]
    assert (code["item_number"], code["unit"]) == ("839742", "LF")
    import json
    from importlib.resources import files
    items = json.loads((files("bimforge.caltrans") / "dictionary"
                        / "caltrans-items-2025.bsdd.json").read_text("utf-8"))
    assert {c["Code"]: c["Name"] for c in items["Classes"]}["839742"] == (
        "CONCRETE BARRIER (TYPE 836A)")
    assert rail.quantities["length_ft"] == pytest.approx(30.0, abs=1e-9)
    assert "STRUCT-CONC-HW" not in rail.classifications


def test_the_barrier_bars_run_the_length_along_the_rails_top():
    """The bars are sized on the length the rail is paid on. The one-wing
    rail is 18 ft in plan and 20 ft along its top (the wing's 8 ft rising
    6 ft: 10, and the panel's 10). TCB_836's bars, by hand, on 20 ft:
      long: 12 #5 x 20 = 240 ft
      tie: #5 @ 8 in, floor(20 / (8/12)) + 1 = 31 ties
      haunch_cont: 2 #4 x 20 = 40 ft
      haunch_dowel: #5 @ 12 in, floor(20 / 1) + 1 = 21 stations x 3 = 63,
        x 3.0 ft = 189 ft
    (on the 18 ft plan length: 216 ft, 28 ties, 36 ft and 57 dowels)."""
    m = build(_barrier_spec(), CTX)

    def bars(mark, size):
        return m.element(f"HWB headwall reinforcing {mark} #{size}").quantities

    assert m.element("HWB headwall barrier rail").quantities["length_ft"] \
        == pytest.approx(20.0, abs=1e-9)
    assert bars("long", 5)["count"] == 12
    assert bars("long", 5)["length_ft"] == pytest.approx(240.0, abs=1e-9)
    assert bars("tie", 5)["count"] == 31
    assert bars("haunch_cont", 4)["length_ft"] == pytest.approx(40.0, abs=1e-9)
    assert bars("haunch_dowel", 5)["count"] == 63
    assert bars("haunch_dowel", 5)["length_ft"] == pytest.approx(189.0,
                                                                abs=1e-9)


def _top_z(rings, x, y):
    """The z of a loft's top over plan point x, y, or None: the top runs
    between consecutive ring points at the top of the first ring (a
    section on a seat, level; a ring cut on a crease is not), each strip
    split as loft_faces splits it, (a_j, a_k, b_k) and (a_j, b_k, b_j)."""
    n = len(rings[0])
    z0 = max(p[2] for p in rings[0])
    top = {j for j in range(n) if abs(rings[0][j][2] - z0) < 1e-9}
    for a, b in zip(rings, rings[1:]):
        for j in range(n):
            k = (j + 1) % n
            if not (j in top and k in top):
                continue
            for p, q, r in ((a[j], a[k], b[k]), (a[j], b[k], b[j])):
                d = ((q[0] - p[0]) * (r[1] - p[1])
                     - (r[0] - p[0]) * (q[1] - p[1]))
                if abs(d) < 1e-12:
                    continue
                u = ((x - p[0]) * (r[1] - p[1])
                     - (r[0] - p[0]) * (y - p[1])) / d
                v = ((q[0] - p[0]) * (y - p[1])
                     - (x - p[0]) * (q[1] - p[1])) / d
                if u >= -1e-9 and v >= -1e-9 and u + v <= 1 + 1e-9:
                    return p[2] + u * (q[2] - p[2]) + v * (r[2] - p[2])
    return None


@pytest.mark.parametrize("mode", ["flat", "swept", "stepped"])
def test_the_rails_base_lies_on_the_wall_tops(mode):
    """Every point of the rail's base -- its two base edges (backface and
    traffic face), sampled every tenth of each bay, and each triangle of
    its base face as the rail's own mesh splits it (its corners, edge
    midpoints and centroid) -- stands on a wing's top or on the panel's
    (level at design H + parapet, 7.0), within 1e-6 ft: no gap and no
    overlap at the joint. The wing tops are twisted from the corner's mitre
    to the free end, so a rail split on the other diagonal floats over one
    half and cuts into the other."""
    m = build(_graded(_BOTH, mode) if mode != "flat" else _BOTH, CTX)
    rail = m.element("HWB headwall barrier rail").geometry
    rings = rail._sections
    wings = [m.element(f"HWB wingwall {s}").geometry._sections
             for s in ("left", "right")]
    panel = m.element("HWB headwall panel").geometry
    k0, k1 = panel.end_slopes
    # the outline's points on its joint (z = 0): backface and traffic face
    base = [j for j, (_t, z) in enumerate(TCB_836["profile"]) if z == 0.0]
    assert len(base) == 2
    points = [tuple(a[j][c] + (b[j][c] - a[j][c]) * i / 10.0
                    for c in range(3))
              for a, b in zip(rings, rings[1:]) for j in base
              for i in range(11)]
    on_base = {tuple(round(c, 9) for c in r[j]) for r in rings for j in base}
    mesh = rail.body_solids()[0]
    verts = mesh["verts"]
    for tri in mesh["tris"]:
        ps = [verts[i] for i in tri]
        if all(tuple(round(c, 9) for c in p) in on_base for p in ps):
            for w in ((1, 0, 0), (.5, .5, 0), (0, .5, .5), (.5, 0, .5),
                      (1 / 3, 1 / 3, 1 / 3)):
                points.append(tuple(sum(wi * p[c] for wi, p in zip(w, ps))
                                    for c in range(3)))
    assert len(points) > 11 * 2 * (len(rings) - 1)    # base triangles read
    for x, y, z in points:
        tops = [t for t in (_top_z(w, x, y) for w in wings) if t is not None]
        if k0 * y - 1e-9 <= x <= 10.0 + k1 * y + 1e-9:
            tops.append(7.0)                        # over the panel
        assert tops, f"{x}, {y} is over no wall"
        assert any(abs(z - t) < 1e-6 for t in tops), (
            f"rail base at {x:.4f}, {y:.4f}, {z:.6f}: wall tops {tops}")


def test_no_headwall_mark_is_paid_as_barrier_steel():
    """The first steel rule pays a bar as the barrier's (B836A-REBAR) by its
    whole mark. Every mark the headwall's schedule and the cutoff wall
    draw (culvert_headwall_rebar), on every wall here, falls to the next
    rule; every mark barrier_rebar draws falls to the first."""
    import re
    from pathlib import Path
    import yaml
    from bimforge.author.barrier_rebar import barrier_bars
    from bimforge.author.barrier_section import BarrierSection
    rules = yaml.safe_load((Path(__file__).resolve().parents[1] / "examples"
                            / "caltrans-d90-headwall.paycodes.yaml"
                            ).read_text())["rules"]
    barrier_rx = re.compile(rules[0]["match"])
    assert rules[0]["group"] == "b836a_steel"
    section = BarrierSection("836", "3.0", {"barriers": {"836": {
        "shape": "single_slope", "variants": {"3.0": TCB_836}}}})
    barrier = {b.mark for b in barrier_bars(section, TCB_836, 10.0)}
    assert barrier == {"long", "tie", "haunch_cont", "haunch_dowel"}
    for mark in barrier:
        assert barrier_rx.search(f"X headwall reinforcing {mark} #5"), mark
    metal = copy.deepcopy(SPEC)
    metal["structures"][0]["pipe"]["material"] = "metal"
    headwall = set()
    for spec in (SPEC, metal, _type_c(cutoff_wall=True), _BOTH):
        for e in build(spec, CTX).elements:
            if e.ifc_class == "IfcReinforcingBar":
                headwall.add(e.description.split(" ", 1)[1])
    headwall -= barrier
    assert {"wall_vert", "footing", "pipe_top_long"} <= headwall
    for mark in headwall:
        assert not barrier_rx.search(
            f"X headwall reinforcing {mark} #5"), mark
