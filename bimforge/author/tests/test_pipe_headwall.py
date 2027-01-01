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


# -- typed (X.6), dimensioned (M.2), formulas (M.3), routed (M.8) -------------
def _poured(m) -> dict:
    return {el.name: el for el in m.elements
            if el.ifc_class != "IfcReinforcingBar"}


def _type(el) -> tuple:
    """(type name, dictionary class, Reference) an element is typed as."""
    ref = next(iter(el.psets.values()), {}).get("Reference")
    return el.type_name, el.family_class, ref


@pytest.mark.parametrize("case, rise, cls, name, sheet", [
    (1, None, "pipe-headwall-d89a", "Pipe culvert headwall", "D89A"),
    (2, None, "pipe-headwall-d89b",
     "Pipe culvert headwall (Cases II and III)", "D89B"),
    (3, 5.0, "pipe-headwall-d89b",
     "Pipe culvert headwall (Cases II and III)", "D89B"),
])
def test_each_headwall_is_typed_by_its_loading_cases_sheet(
        case, rise, cls, name, sheet):
    """D89A is Case I's sheet, D89B Cases II and III's; an "L" headwall's
    return leg is the same wall and footing."""
    params = _cased(loading_case=case, slope_rise_ft=rise, form="L",
                    return_len_ft=7.0)
    m = build(params, CTX)
    wall = (name, cls, sheet)
    foot = (f"{name} footing", f"{cls}-footing", sheet)
    els = _poured(m)
    assert {n: _type(el) for n, el in els.items()} == {
        "HW1 headwall stem": wall, "HW1 headwall footing": foot,
        "HW1 headwall return stem": wall, "HW1 headwall return footing": foot}
    # G.8: the stem stands clear of the return, so it forms both ends; the
    # footing's far end bears on the return footing and is not formed
    corner = {"FormSurfaces": 3, "FormedFaces": "front, back, start"}
    assert els["HW1 headwall stem"].psets == {
        "Pset_WallCommon": {"Reference": sheet},
        "BIMForge_Formwork": {"FormSurfaces": 4,
                              "FormedFaces": "front, back, start, end"}}
    assert els["HW1 headwall footing"].psets == {
        "Pset_FootingCommon": {"Reference": sheet},
        "BIMForge_Formwork": corner}
    # IFC's retaining wall, the main leg's as the return leg's
    assert {el.predefined_type for el in els.values()} == {
        "RETAININGWALL", "STRIP_FOOTING"}
    assert all(el.typed_late for el in els.values())     # no GlobalId moves
    assert run_pre(m).passed


def test_the_dimensions_are_the_rows():
    """M.2, from row 4-8 (design H 4.6 rounds up to 4'-8"): DesignHeight
    is the row's H, which the stem is built 1'-0" above."""
    m = build(PARAMS, CTX)
    stem = {"DesignHeight": 4 + 8 / 12, "LoadingCase": "1",
            "StemThickness": 0.8333}
    assert m.element("HW1 headwall stem").dimensions == pytest.approx(stem)
    assert m.element("HW1 headwall footing").dimensions == pytest.approx({
        "DesignHeight": 4 + 8 / 12, "LoadingCase": "1",
        "ToeWidth": 1.3333, "HeelWidth": 4.0})
    # D89B's row 4-8: T 10", C 9", B 2'-3"; Case III its slope's rise
    m3 = build(_cased(loading_case=3, slope_rise_ft=5.0), CTX)
    assert m3.element("HW1 headwall stem").dimensions == pytest.approx({
        "DesignHeight": 4 + 8 / 12, "LoadingCase": "3", "SlopeRise": 5.0,
        "StemThickness": 0.8333})
    assert m3.element("HW1 headwall footing").dimensions == pytest.approx({
        "DesignHeight": 4 + 8 / 12, "LoadingCase": "3", "SlopeRise": 5.0,
        "ToeWidth": 0.75, "HeelWidth": 2.25})
    # Case II has no rise to state
    m2 = build(_cased(loading_case=2), CTX)
    assert "SlopeRise" not in m2.element("HW1 headwall stem").dimensions


def test_the_boxes_take_the_box_formula():
    """M.3: the footings and the return stem are boxes; the main stem,
    voided by its pipes, gives no width or height and takes none."""
    m = build(_cased(form="L", return_len_ft=7.0), CTX)
    got = {n: el.volume_formula for n, el in _poured(m).items()}
    assert got == {"HW1 headwall stem": None,
                   "HW1 headwall footing": "box",
                   "HW1 headwall return stem": "box",
                   "HW1 headwall return footing": "box"}
    for n, el in _poured(m).items():
        if el.volume_formula == "box":
            q = el.quantities
            assert q["volume_cf"] == pytest.approx(
                q["length_ft"] * q["width_ft"] * q["height_ft"]), n


def test_each_element_says_what_it_read_so_it_is_routed():
    """M.8: the stems read the row's T, the footings its W, C, B and F, all
    from row 4-8 for design H 4.6; a project's T changes the stems' route,
    not the footings', and a row the standard would not choose is named."""
    from bimforge.author import modified as mod
    m = build(_cased(form="L", return_len_ft=7.0), CTX)
    row = ("headwall", "4-8")
    stems = ("HW1 headwall stem", "HW1 headwall return stem")
    feet = ("HW1 headwall footing", "HW1 headwall return footing")
    for n in stems:
        assert m.element(n).table_reads == {row + ("T_ft",): "StemThickness"}
    for n in feet:
        assert m.element(n).table_reads == {
            row + ("W_ft",): "W_ft", row + ("C_ft",): "ToeWidth",
            row + ("B_ft",): "HeelWidth", row + ("F_ft",): "F_ft"}
    for n in stems + feet:
        assert m.element(n).table_rows == {("headwall",): (4.6, "4-8")}
    assert m.row_lookup is not None
    mod.assign_routes(m, [mod.Difference(row + ("T_ft",), 0.8333, 1.0)],
                      "D89")
    assert {n: m.element(n).route for n in stems + feet} == {
        **{n: "modified-by-value" for n in stems},
        **{n: "standard" for n in feet}}
    assert m.element(stems[0]).differences == [
        {"name": "StemThickness", "standard": 0.8333, "actual": 1.0,
         "source": "D89 headwall.4-8.T_ft"}]
    # a standard with no 4'-8" row rounds 4.6 up to 5-2, not down to 4-2
    m = build(_cased(), CTX)
    r = TABLE["headwall"]["4-8"]
    mod.assign_routes(m, [], "D89",
                      baseline={"headwall": {"4-2": r, "5-2": r}})
    assert m.element("HW1 headwall stem").differences == [
        {"name": "Row", "standard": "5-2", "actual": "4-8",
         "source": "D89 headwall"}]
    # the pack itself chooses 4-8: standard
    from bimforge import caltrans
    m = build(_cased(), CTX)
    mod.assign_routes(m, [], "D89",
                      baseline=caltrans.load_table("d89-pipe-headwall"))
    assert {el.route for el in _poured(m).values()} == {"standard"}


def test_formwork_by_face_g8():
    """G.8: the straight stem forms both faces less its openings and both
    ends; the footing is a box and takes the sheet's four-surface formula."""
    from bimforge.author.formwork import ring_area
    m = build(PARAMS, CTX)
    stem = m.element("HW1 headwall stem")
    foot = m.element("HW1 headwall footing")
    L = foot.quantities["length_ft"]
    W, F = foot.quantities["width_ft"], foot.quantities["height_ft"]
    assert foot.quantities["form_sf"] == pytest.approx(2 * L * F + 2 * W * F)
    assert foot.form_formula == "2 * Length * Height + 2 * Width * Height"
    sec_t = stem.dimensions["StemThickness"]
    hole = sum(ring_area(r) for r in stem.geometry.voids)
    zs = [p[1] for p in stem.geometry.profile]
    h = max(zs) - min(zs)
    assert stem.quantities["form_sf"] == pytest.approx(
        2 * (L * h - hole) + 2 * sec_t * h, rel=1e-3)
    assert stem.form_formula is None
    assert stem.psets["BIMForge_Formwork"]["FormSurfaces"] == 4


@pytest.mark.parametrize("return_len", [8.0, 2.0, 0.5])
def test_the_return_footing_bears_on_what_it_covers_g8(return_len):
    """G.8: an L headwall's footings meet over the return footing's own
    length, at most W. A return as long as W covers the main footing's
    whole end; a shorter one builds too, and leaves the rest of that end
    formed."""
    import copy
    params = copy.deepcopy(PARAMS)
    params["headwalls"][0].update(form="L", return_len_ft=return_len)
    m = build(params, CTX)
    foot = m.element("HW1 headwall footing")
    ret = m.element("HW1 headwall return footing")
    L = foot.quantities["length_ft"]
    W, F = foot.quantities["width_ft"], foot.quantities["height_ft"]
    bears = min(return_len, W) * F
    # the return footing: both sides less the contact, and both ends
    assert ret.quantities["form_sf"] == pytest.approx(
        2 * return_len * F - bears + 2 * W * F)
    assert ret.form_formula is None
    # the stems stand C apart at the corner (the return starts at x = L + C),
    # so neither bears on the other: the return stem forms all four faces,
    # 2 R h + 2 T h (D89 Case I, 4.6 ft: T = 10 in, h = 5 ft 8 in), and the
    # main stem 2 (L h - the pipe) + 2 T h, its far end with the rest
    T, h = 10.0 / 12.0, 5.0 + 8.0 / 12.0
    rstem = m.element("HW1 headwall return stem")
    assert rstem.quantities["form_sf"] == pytest.approx(
        2 * return_len * h + 2 * T * h, rel=1e-4)
    assert rstem.form_formula == "2 * Length * Height + 2 * Width * Height"
    stem = m.element("HW1 headwall stem")
    pipe = math.pi * 1.0 ** 2           # the 24 in pipe, less its polygon's
    assert stem.quantities["form_sf"] == pytest.approx(
        2 * (L * h - pipe) + 2 * T * h, rel=2e-3)
    assert stem.psets["BIMForge_Formwork"]["FormedFaces"] ==         "front, back, start, end"
    if return_len >= W:
        assert foot.psets["BIMForge_Formwork"]["FormedFaces"] == \
            "front, back, start"
        assert foot.quantities["form_sf"] == pytest.approx(2 * L * F + W * F)
        assert foot.form_formula == "2 * Length * Height + Width * Height"
    else:
        assert foot.psets["BIMForge_Formwork"]["FormedFaces"] == \
            "front, back, start, end"
        assert foot.quantities["form_sf"] == pytest.approx(
            2 * L * F + 2 * W * F - bears)
        assert foot.form_formula is None
    assert run_pre(m).passed


def test_formwork_area_and_its_formula_are_written_g8(tmp_path):
    """G.8: FormworkArea is written in BIMForge_BaseQuantities, in m2, with
    the sheet's formula on a box and none on the voided stem. An L headwall
    with an 8 ft return (D89 Case I, 4.6 ft: W = 5 ft 4 in, F = 1 ft,
    T = 10 in, h = 5 ft 8 in), read back from the file."""
    import copy
    ifcopenshell = pytest.importorskip("ifcopenshell")
    import ifcopenshell.util.unit as uu
    from bimforge.author.emit_ifc import emit_ifc
    params = copy.deepcopy(PARAMS)
    params["headwalls"][0].update(form="L", return_len_ft=8.0)
    out = tmp_path / "hw.ifc"
    emit_ifc(build(params, CTX), str(out), allow_local=True)
    f = ifcopenshell.open(str(out))
    m2 = uu.calculate_unit_scale(f, "AREAUNIT")
    sf = 0.3048 ** 2

    def form(name):
        (el,) = [e for e in f.by_type("IfcElement") if e.Name == name]
        (q,) = [q for rel in el.IsDefinedBy
                if rel.is_a("IfcRelDefinesByProperties")
                and rel.RelatingPropertyDefinition.Name
                == "BIMForge_BaseQuantities"
                for q in rel.RelatingPropertyDefinition.Quantities
                if q.Name == "FormworkArea"]
        return q.AreaValue * m2 / sf, q.Formula

    L, W, F, R = 8.0, 5.0 + 4.0 / 12.0, 1.0, 8.0
    T, h = 10.0 / 12.0, 5.0 + 8.0 / 12.0
    # main footing: both sides and its free end, the far end on the return
    area, formula = form("HW1 headwall footing")
    assert area == pytest.approx(2 * L * F + W * F, rel=1e-4)
    assert formula == "2 * Length * Height + Width * Height"
    # return stem: a box, all four faces
    area, formula = form("HW1 headwall return stem")
    assert area == pytest.approx(2 * R * h + 2 * T * h, rel=1e-4)
    assert formula == "2 * Length * Height + 2 * Width * Height"
    # return footing: its inner side less W x F, so no formula
    area, formula = form("HW1 headwall return footing")
    assert area == pytest.approx(2 * R * F - W * F + 2 * W * F, rel=1e-4)
    assert formula is None
    # main stem: the 24 in pipe off both faces, so no formula
    area, formula = form("HW1 headwall stem")
    assert area == pytest.approx(
        2 * (L * h - math.pi * 1.0 ** 2) + 2 * T * h, rel=2e-3)
    assert formula is None
