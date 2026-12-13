import math
import uuid
import pytest
from bimforge.author.families.pipe_headwall import (
    build, circular_void, arch_void)
from bimforge.author.gate import run_pre
from bimforge.author.primitives import poly_area
from bimforge.author.project import ProjectContext

CTX = ProjectContext(name="hw", guid_ns=uuid.UUID(int=11))
TABLE = {"headwall": {
    "4-8": {"T_ft": 0.8333, "W_ft": 5.3333, "C_ft": 1.3333, "B_ft": 4.0,
            "F_ft": 1.0, "c": "#4@12", "d": "#5@8",
            "conc_cy_lf": 0.37, "reinf_lb_lf": 37}}}
PARAMS = {"tables": TABLE, "headwalls": [
    {"name": "HW1", "form": "straight", "loading_case": 1, "design_h_ft": 4.6, "length_ft": 8.0,
     "openings": [{"shape": "circular", "dia_ft": 2.0, "center_ft": 4.0}]}]}


def test_circular_void_area():
    ring = circular_void(2.0, cu=4.0, cz=3.0, n=64)
    assert poly_area(ring) == pytest.approx(math.pi * 1.0 ** 2, rel=0.01)  # r=1
    xs = [p[0] for p in ring]
    assert min(xs) == pytest.approx(3.0, abs=0.02)   # cu - r
    assert max(xs) == pytest.approx(5.0, abs=0.02)   # cu + r


def test_arch_void_area_and_flat_invert():
    ring = arch_void(span=4.0, rise=3.0, cu=5.0, cz_invert=1.0, n=64)
    assert poly_area(ring) == pytest.approx(math.pi * 2.0 * 3.0 / 2.0, rel=0.02)
    zs = [p[1] for p in ring]
    assert min(zs) == pytest.approx(1.0, abs=1e-6)   # flat invert at cz_invert
    assert max(zs) == pytest.approx(4.0, abs=0.02)   # invert + rise


def test_straight_missing_params_raises():
    with pytest.raises(ValueError, match="missing"):
        build({"tables": TABLE}, CTX)


def test_straight_stem_and_footing_volumes():
    m = build(PARAMS, CTX)
    stem = m.element("HW1 headwall stem")
    foot = m.element("HW1 headwall footing")
    T, Hs, L, W, F = 0.8333, 5.6667, 8.0, 5.3333, 1.0     # H(4-8)=4.6667 +1
    hole = math.pi * 1.0 ** 2                              # dia 2 -> r 1
    assert stem.quantities["volume_cf"] == pytest.approx((L * Hs - hole) * T, abs=0.1)
    assert foot.quantities["volume_cf"] == pytest.approx(L * W * F, abs=0.05)
    assert run_pre(m).passed


def _steel(m, name):
    return [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"
            and e.name.startswith(f"{name} headwall reinforcing ")]


def test_each_bar_is_drawn_one_element_a_mark_and_size():
    m = build(PARAMS, CTX)
    bars = {e.name for e in _steel(m, "HW1")}
    # 4-8: "c" #4 @ 12, "d" #5 @ 8
    for mark in ("c #4", "front_vert #4", "horizontal #4", "top_long #5",
                 "footing_bottom #4", "d #5", "footing_top_long #4",
                 "note4_vert #4", "note4_horiz #4", "diagonal #4", "hoop #6"):
        assert f"HW1 headwall reinforcing {mark}" in bars, mark
    # each element weighs its bars' length at ASTM A615's lb/ft for its size
    plf = {4: 0.668, 5: 1.043, 6: 1.502}
    for e in _steel(m, "HW1"):
        q = e.quantities
        assert q["weight_lb"] == pytest.approx(
            q["length_ft"] * plf[e.bar_size]), e.name
    assert run_pre(m).passed


def test_double_opening_two_holes():
    params = {"tables": TABLE, "headwalls": [
        {"name": "HW2", "form": "straight", "loading_case": 1, "design_h_ft": 4.6, "length_ft": 12.0,
         "openings": [{"shape": "circular", "dia_ft": 2.0, "center_ft": 3.0},
                      {"shape": "circular", "dia_ft": 2.0, "center_ft": 9.0}]}]}
    m = build(params, CTX)
    stem = m.element("HW2 headwall stem")
    T, Hs, L = 0.8333, 5.6667, 12.0
    holes = 2 * math.pi * 1.0 ** 2
    assert stem.quantities["volume_cf"] == pytest.approx((L * Hs - holes) * T, abs=0.1)
    assert run_pre(m).passed


def test_L_return_adds_leg_and_reinf():
    params = {"tables": TABLE, "headwalls": [
        {"name": "HWL", "form": "L", "loading_case": 1, "design_h_ft": 4.6, "length_ft": 8.0,
         "return_len_ft": 7.0,
         "openings": [{"shape": "circular", "dia_ft": 2.0, "center_ft": 4.0}]}]}
    m = build(params, CTX)
    rstem = m.element("HWL headwall return stem")
    rfoot = m.element("HWL headwall return footing")
    T, Hs, W, F, RL = 0.8333, 5.6667, 5.3333, 1.0, 7.0
    assert rstem.quantities["volume_cf"] == pytest.approx(RL * T * Hs, abs=0.1)
    assert rfoot.quantities["volume_cf"] == pytest.approx(RL * W * F, abs=0.05)
    # the return leg's bars, its corner bars among them, no opening's
    corner = m.element("HWL headwall reinforcing corner #4").quantities
    assert corner["count"] == 6                  # a row: 2 in to 5'-6" at 12
    assert corner["length_ft"] == pytest.approx(6 * 4.0)
    straight = build({**params, "headwalls": [
        {**params["headwalls"][0], "form": "straight"}]}, CTX)
    assert sum(e.quantities["weight_lb"] for e in _steel(m, "HWL")) > \
        sum(e.quantities["weight_lb"] for e in _steel(straight, "HWL"))
    assert run_pre(m).passed


def test_headwall_paycodes_classify():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-pipe-headwall.paycodes.yaml")
    pc = pc_mod.load(p)
    m = build(PARAMS, CTX)
    pc_mod.apply(m, pc)
    assert m.element("HW1 headwall stem").classifications == ["STRUCT-CONC-HW"]
    assert m.element("HW1 headwall footing").classifications == ["STRUCT-CONC-HW"]
    for e in _steel(m, "HW1"):
        assert e.classifications == ["BAR-STEEL-HW"], e.name


def test_headwall_example_spec_builds_check_only():
    from pathlib import Path
    from bimforge.author.families.registry import build_from_spec
    spec = (Path(__file__).resolve().parents[1]
            / "examples" / "caltrans-pipe-headwall.spec.yaml")
    assert build_from_spec(spec, check_only=True) == 0


def test_headwall_example_full_build(tmp_path):
    from pathlib import Path
    import yaml
    from bimforge.author.families.registry import build_from_spec
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-pipe-headwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {
        "dxf": str(tmp_path / "hw.dxf"),
        "ifc": str(tmp_path / "hw.ifc"),
        "takeoff_map": str(tmp_path / "hw-takeoff-map.yaml"),
    }
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    assert (tmp_path / "hw.ifc").exists()


def test_headwall_example_fixture_schema():
    from pathlib import Path
    import yaml
    from bimforge.author.headwall_section import HeadwallSection, _parse_h_key
    from bimforge.author.box_section import parse_bar_spec
    t = yaml.safe_load((Path(__file__).resolve().parents[1] / "examples"
                        / "caltrans-pipe-headwall-tables.example.yaml").read_text())
    for key, row in t["headwall"].items():
        _parse_h_key(key)
        assert {"T_ft", "W_ft", "C_ft", "B_ft", "F_ft", "c", "d",
                "conc_cy_lf", "reinf_lb_lf"} <= set(row), key
        assert row["W_ft"] == pytest.approx(row["C_ft"] + row["B_ft"], abs=0.02)
        for mk in ("c", "d"):
            parse_bar_spec(row[mk])
        s = HeadwallSection(_parse_h_key(key), t)
        assert s.section_area_sf == pytest.approx(row["conc_cy_lf"] * 27.0, abs=0.15)


def _stem_void_z(params):
    m = build(params, CTX)
    stem = [e for e in m.elements if e.name.endswith("headwall stem")][0]
    cu, cz, r = stem.geometry.voids[0].circle        # the TRUE circle's invert
    return cz - r, stem.geometry.profile


def test_default_invert_is_six_inches_above_the_footing():
    from bimforge.author.families.pipe_headwall import DEFAULT_INVERT_FT
    assert DEFAULT_INVERT_FT == 0.5
    p = {"tables": TABLE, "headwalls": [dict(PARAMS["headwalls"][0], openings=[
        {"shape": "circular", "dia_ft": 3.0, "center_ft": 4.0}])]}
    inv, profile = _stem_void_z(p)
    tof = min(z for _u, z in profile)
    # was D/3 + 6 in to the centre: a 36 in pipe's invert ON the footing
    assert inv - tof == pytest.approx(0.5, abs=1e-3)


def test_invert_or_centre_can_be_given_per_opening():
    base = PARAMS["headwalls"][0]
    for o, want in (({"invert_z_ft": 0.75}, 0.75), ({"center_z_ft": 1.5}, 0.5)):
        p = {"tables": TABLE, "headwalls": [dict(base, openings=[
            dict({"shape": "circular", "dia_ft": 2.0, "center_ft": 4.0}, **o)])]}
        inv, profile = _stem_void_z(p)
        assert inv - min(z for _u, z in profile) == pytest.approx(want, abs=1e-3)


def test_an_opening_that_does_not_fit_the_stem_is_refused():
    base = PARAMS["headwalls"][0]
    for o, msg in (({"invert_z_ft": 0.0}, "invert"),
                   ({"center_z_ft": 5.0}, "top of wall"),
                   ({"center_ft": 0.5}, "wall end")):
        p = {"tables": TABLE, "headwalls": [dict(base, openings=[
            dict({"shape": "circular", "dia_ft": 2.0, "center_ft": 4.0}, **o)])]}
        with pytest.raises(ValueError, match=msg):
            build(p, CTX)


def _cased(**change):
    import copy
    from bimforge import caltrans
    params = copy.deepcopy(PARAMS)
    params["tables"] = caltrans.load_table("d89-pipe-headwall")
    hw = params["headwalls"][0]
    hw.update(change)
    for k in [k for k, v in hw.items() if v is None]:
        del hw[k]
    return params


def test_the_loading_case_is_required():
    with pytest.raises(ValueError, match="loading_case missing.*Case I is "
                                         "not assumed"):
        build(_cased(loading_case=None), CTX)


@pytest.mark.parametrize("case, rise, h_key", [
    (1, None, "4-8"),        # D89A: 3'-11" to 6'-11"
    (2, None, "4-8"),        # D89B: 2'-8" to 6'-5"
    (3, 5.0, "4-8"),
])
def test_the_case_picks_d89a_or_d89b(case, rise, h_key):
    from bimforge.author.headwall_section import HeadwallSection
    from bimforge import caltrans
    t = caltrans.load_table("d89-pipe-headwall")
    m = build(_cased(loading_case=case, slope_rise_ft=rise), CTX)
    footing = m.element("HW1 headwall footing")
    row = t["headwall" if case == 1 else "headwall_case_2_3"][h_key]
    assert footing.quantities["width_ft"] == pytest.approx(row["W_ft"])
    assert HeadwallSection(4.6, t, case).H_key == h_key


def test_a_low_wall_is_d89bs_alone():
    # D89B starts at 2'-8", D89A at 3'-11"
    build(_cased(loading_case=2, design_h_ft=2.6), CTX)
    with pytest.raises(ValueError, match="exceeds|covers|tabulated"):
        build(_cased(loading_case=1, design_h_ft=7.5), CTX)


@pytest.mark.parametrize("case, rise, why", [
    (3, None, "Case III's 1-1/2:1 slope rises slope_rise_ft"),
    (3, 5.25, r"0 to 5 ft .*not 5\.25"),
    (1, 2.0, "slope_rise_ft is Case III's .*Case 1 is level"),
    (2, 2.0, "Case 2 has an unlimited 2:1 slope"),
])
def test_only_case_iii_takes_a_slope_rise_held_to_5_ft(case, rise, why):
    with pytest.raises(ValueError, match=why):
        build(_cased(loading_case=case, slope_rise_ft=rise), CTX)


def test_a_case_needs_its_table():
    params = _cased(loading_case=2)
    del params["tables"]["headwall_case_2_3"]
    with pytest.raises(ValueError, match="headwall_case_2_3 table \\(D89B\\)"):
        build(params, CTX)

