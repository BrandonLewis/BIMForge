import uuid
import pytest
from bimforge.author.gate import run_pre
from bimforge.author.project import ProjectContext
from bimforge.author.families.culvert_wingwall import build

CTX = ProjectContext(name="ww", guid_ns=uuid.UUID(int=22))
STRAIGHT = {"wingwalls": [
    {"name": "WW1", "kind": "straight", "wall_h_ft": 8.0, "length_ft": 18.0,
     "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
     "foot_t_ft": 1.0, "reinf_lb": 640}]}


def test_missing_params_raises():
    with pytest.raises(ValueError, match="missing"):
        build({}, CTX)


def test_straight_stem_and_footing_volumes():
    m = build(STRAIGHT, CTX)
    stem = m.element("WW1 wingwall stem")
    foot = m.element("WW1 wingwall footing")
    T, L, W, F = 0.8333, 18.0, 5.0, 1.0
    h_max, h_min = 8.5, 1.0                       # wall_h+0.5, min_h
    assert stem.quantities["volume_cf"] == pytest.approx(
        T * L * (h_max + h_min) / 2.0, abs=0.1)
    assert foot.quantities["volume_cf"] == pytest.approx(L * W * F, abs=0.05)
    assert run_pre(m).passed


def test_straight_reinforcing_explicit():
    m = build(STRAIGHT, CTX)
    steel = m.element("WW1 wingwall reinforcing")
    assert steel.ifc_class == "IfcReinforcingBar"
    assert steel.quantities["weight_lb"] == pytest.approx(640.0)
    assert run_pre(m).passed


STEPPED = {"tables": {"steel": {"type_e": {
    "8": {"k_bar": "#5@8", "L_bar": "#7", "L_each_wall": 3}}}},
           "wingwalls": [
    {"name": "WWE", "kind": "stepped",
     "box": {"span_ft": 8.0, "height_ft": 7.5,     # H 7.5 -> type_e "8"
             "roof_t_ft": 0.75, "wall_t_ft": 1.0, "invert_t_ft": 0.75,
             "a_bar": "#5@4.5", "b_bar": "#6@5", "B_ft": 5.75,
             "e_bar": "#4@6"},
     "top_h_ft": 8.0, "rise_ft": 1.0, "n_steps": 7,
     "L_spacing_in": 6.0,
     "hairpin_leg_ft": 2.0}]}


def test_stepped_steps_are_clean_boxes_on_the_apron():
    m = build(STEPPED, CTX)
    for side in ("left", "right"):
        for i, h in enumerate((8, 7, 6, 5, 4, 3, 2), start=1):
            q = m.element(f"WWE wingwall {side} stem step {i}").quantities
            # 1.5 run x 1.0 thick x the step's top
            assert q["volume_cf"] == pytest.approx(1.5 * 1.0 * h)
            assert q["length_ft"] * q["width_ft"] * q["height_ft"] ==                 pytest.approx(q["volume_cf"], abs=1e-6)
    step2 = m.element("WWE wingwall left stem step 2")
    xs = [p[0] for p in step2.geometry.base]
    assert (min(xs), max(xs)) == pytest.approx((1.5, 3.0))
    # 10.5 x 10.0 x (0.75 + 1/12)
    assert m.element("WWE wingwall apron").quantities["volume_cf"] ==         pytest.approx(87.5)
    assert run_pre(m).passed


def test_stepped_has_no_footing_and_places_each_bar():
    m = build(STEPPED, CTX)
    assert not any("footing" in e.name for e in m.elements)
    rebar = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    assert all(e.quantities["count"] == 1 and e.geometry is not None
               for e in rebar)
    # k: the box's b (#6 @ 5) over the first two steps, 8 a wall, then the
    # "8" row's #5 @ 8, 7 a wall (test_wingwall_type_e derives both)
    def ks(size):
        return [e for e in rebar
                if e.name.startswith(f"WWE wingwall reinforcing k #{size} ")]
    assert (len(ks(6)), len(ks(5))) == (16, 14)
    assert not any(" dowel " in e.name or " spacer " in e.name for e in rebar)
    assert run_pre(m).passed


WARPED = {"tables": {"steel": {"warped": {
    "wall": {"8": {"slopes": {"1.5:1": {"front": "#4@12", "rear": "#4@8"}}}},
    "beam": {"by_l": {"20": [{"h_max": 20, "total": "6-#7"}]}}}}},
    "wingwalls": [
    {"name": "WWW", "kind": "warped", "wall_h_ft": 8.0, "length_ft": 18.0,
     "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
     "foot_t_ft": 1.0, "batter_toe": 0.125, "face_slope": "1.5:1",
     "stiffening_beam": {"w_ft": 1.0, "d_ft": 1.5},
     "toe_cutoff": {"w_ft": 1.0, "d_ft": 1.5}}]}


def test_warped_stem_beam_and_cutoff():
    m = build(WARPED, CTX)
    T, L = 0.8333, 18.0
    stem = m.element("WWW wingwall stem")
    # exact shear-preserved volume (declared closed-form, batter-independent)
    assert stem.quantities["volume_cf"] == pytest.approx(
        T * L * (8.5 + 1.0) / 2.0, rel=1e-9)
    beam = m.element("WWW wingwall stiffening beam")
    assert beam.quantities["volume_cf"] == pytest.approx(L * 1.0 * 1.5, abs=0.02)
    cutoff = m.element("WWW wingwall toe cutoff")
    assert cutoff.quantities["volume_cf"] == pytest.approx(L * 1.0 * 1.5, abs=0.02)
    assert run_pre(m).passed


def test_warped_per_mark_reinforcing_front_rear_beam():
    m = build(WARPED, CTX)
    # front/rear face + beam marks each a weight-only IfcReinforcingBar
    front = m.element("WWW wingwall reinforcing front #4")
    rear = m.element("WWW wingwall reinforcing rear #4")
    beam = m.element("WWW wingwall reinforcing beam #7")
    assert beam.quantities["count"] == 6                 # TOTAL 6-#7
    assert front.quantities["weight_lb"] > 0
    assert rear.quantities["weight_lb"] > 0
    assert run_pre(m).passed


def test_warped_minimal_no_beam_no_cutoff():
    params = {"tables": WARPED["tables"], "wingwalls": [
        {"name": "WWM", "kind": "warped", "wall_h_ft": 8.0, "length_ft": 18.0,
         "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
         "foot_t_ft": 1.0, "batter_toe": 0.125, "face_slope": "1.5:1"}]}
    m = build(params, CTX)
    assert m.element("WWM wingwall stem").quantities["volume_cf"] > 0
    assert m.element("WWM wingwall footing").quantities["volume_cf"] > 0
    for absent in ("WWM wingwall stiffening beam", "WWM wingwall toe cutoff"):
        with pytest.raises(KeyError):
            m.element(absent)
    assert run_pre(m).passed


# -- typed (X.6) -------------------------------------------------------------
def _type(el) -> tuple:
    """(type name, dictionary class, Reference) an element is typed as."""
    ref = next(iter(el.psets.values()), {}).get("Reference")
    return el.type_name, el.family_class, ref


@pytest.mark.parametrize("letter", ["A", "B", "C"])
def test_a_straight_wingwall_is_typed_by_its_d84_type(letter):
    params = {"wingwalls": [dict(STRAIGHT["wingwalls"][0], type=letter)]}
    m = build(params, CTX)
    stem, foot = m.element("WW1 wingwall stem"), m.element("WW1 wingwall footing")
    code = f"culvert-wingwall-d84-type-{letter.lower()}"
    assert _type(stem) == (f"Box culvert wingwall Type {letter}", code, "D84")
    assert stem.psets == {"Pset_WallCommon": {"Reference": "D84"}}
    assert _type(foot) == (f"Box culvert wingwall Type {letter} footing",
                           f"{code}-footing", "D84")
    assert foot.psets == {"Pset_FootingCommon": {"Reference": "D84"}}
    assert stem.typed_late and foot.typed_late     # no GlobalId moves
    # the type changes no geometry: the volumes are the untyped wall's
    plain = build(STRAIGHT, CTX)
    for name in ("WW1 wingwall stem", "WW1 wingwall footing"):
        assert m.element(name).quantities == plain.element(name).quantities
    assert run_pre(m).passed


def test_a_straight_wingwall_without_a_type_is_untyped():
    m = build(STRAIGHT, CTX)
    for name in ("WW1 wingwall stem", "WW1 wingwall footing"):
        el = m.element(name)
        assert (el.type_name, el.family_class, el.psets) == (None, None, {})


@pytest.mark.parametrize("bad", ["D", "E", "a", "warped"])
def test_a_straight_wingwall_refuses_another_type(bad):
    params = {"wingwalls": [dict(STRAIGHT["wingwalls"][0], type=bad)]}
    with pytest.raises(ValueError, match=r"one of \['A', 'B', 'C'\]"):
        build(params, CTX)


@pytest.mark.parametrize("kind", ["stepped", "warped"])
def test_only_a_straight_wingwall_takes_a_d84_type(kind):
    """D85 Type E and D86A are typed by their kind: a D84 type on one is
    refused by the build and by the schema, not dropped unread."""
    from jsonschema import Draft202012Validator
    from bimforge.author.spec_schema import family_schema
    base = {"stepped": STEPPED, "warped": WARPED}[kind]
    params = dict(base, wingwalls=[dict(base["wingwalls"][0], type="A")])
    with pytest.raises(ValueError, match=f"a {kind} wingwall takes none"):
        build(params, CTX)
    check = Draft202012Validator(family_schema("culvert-wingwall"))
    assert check.is_valid(base)
    assert not check.is_valid(params)


def test_a_stepped_wingwall_is_typed_as_d85_type_e():
    m = build(STEPPED, CTX)
    concrete = [e for e in m.elements if e.ifc_class != "IfcReinforcingBar"]
    # the apron, 7 steps a wall, the cutoff: 1 + 14 + 1
    assert len(concrete) == 16
    e = "culvert-wingwall-d85-type-e"
    want = {"WWE wingwall apron": ("Box culvert wingwall Type E apron",
                                   f"{e}-apron", "D85"),
            "WWE wingwall cutoff": ("Box culvert wingwall Type E cutoff wall",
                                    f"{e}-cutoff", "D85")}
    for side in ("left", "right"):
        for i in range(1, 8):
            want[f"WWE wingwall {side} stem step {i}"] = (
                "Box culvert wingwall Type E", e, "D85")
    assert {el.name: _type(el) for el in concrete} == want
    assert m.element("WWE wingwall apron").psets == {
        "Pset_SlabCommon": {"Reference": "D85"}}


def test_a_warped_wingwall_is_typed_as_d86a():
    m = build(WARPED, CTX)
    w = "culvert-wingwall-d86a-warped"
    got = {el.name: _type(el) for el in m.elements
           if el.ifc_class != "IfcReinforcingBar"}
    assert got == {
        "WWW wingwall stem": ("Box culvert warped wingwall", w, "D86A"),
        "WWW wingwall footing": ("Box culvert warped wingwall footing",
                                 f"{w}-footing", "D86A"),
        "WWW wingwall stiffening beam": (
            "Box culvert warped wingwall stiffening beam",
            f"{w}-stiffening-beam", "D86A"),
        "WWW wingwall toe cutoff": ("Box culvert warped wingwall toe cutoff",
                                    f"{w}-toe-cutoff", "D86A")}
    # D86A's stiffening beam caps the wall: IfcBeamTypeEnum HATSTONE
    beam = m.element("WWW wingwall stiffening beam")
    assert beam.predefined_type == "HATSTONE"


def test_wingwall_paycodes_classify():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-culvert-wingwall.paycodes.yaml")
    pc = pc_mod.load(p)
    m = build(WARPED, CTX)
    pc_mod.apply(m, pc)
    assert m.element("WWW wingwall stem").classifications == ["STRUCT-CONC-WW"]
    assert m.element("WWW wingwall footing").classifications == ["STRUCT-CONC-WW"]
    assert m.element("WWW wingwall stiffening beam").classifications == ["STRUCT-CONC-WW"]
    assert m.element("WWW wingwall toe cutoff").classifications == ["STRUCT-CONC-WW"]
    # per-mark reinforcing classifies to STEEL -- including the "beam" mark,
    # which the steel rule (matched FIRST) must win over the concrete beam rule
    assert m.element("WWW wingwall reinforcing beam #7").classifications == ["BAR-STEEL-WW"]
    assert m.element("WWW wingwall reinforcing front #4").classifications == ["BAR-STEEL-WW"]


def test_wingwall_example_spec_builds_check_only():
    from pathlib import Path
    from bimforge.author.families.registry import build_from_spec
    spec = (Path(__file__).resolve().parents[1]
            / "examples" / "caltrans-culvert-wingwall.spec.yaml")
    assert build_from_spec(spec, check_only=True) == 0


def test_wingwall_example_full_build(tmp_path):
    from pathlib import Path
    import yaml
    from bimforge.author.families.registry import build_from_spec
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-culvert-wingwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {
        "dxf": str(tmp_path / "ww.dxf"),
        "ifc": str(tmp_path / "ww.ifc"),
        "takeoff_map": str(tmp_path / "ww-takeoff-map.yaml"),
    }
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    assert (tmp_path / "ww.ifc").exists()


def test_wingwall_example_fixture_schema():
    from pathlib import Path
    import yaml
    from bimforge.author.box_section import parse_bar_spec
    from bimforge.author.wingwall_steel import (
        WingwallSteel, parse_bar_size, parse_bar_total)
    t = yaml.safe_load((Path(__file__).resolve().parents[1] / "examples"
                        / "caltrans-culvert-wingwall-tables.example.yaml").read_text())
    steel = t["steel"]
    for h, row in steel["type_e"].items():
        parse_bar_spec(row["k_bar"]); parse_bar_size(row["L_bar"])
        assert int(row["L_each_wall"]) >= 1, h
    for h, row in steel["warped"]["wall"].items():
        for sl in row["slopes"].values():
            parse_bar_spec(sl["front"]); parse_bar_spec(sl["rear"])
    for l, col in steel["warped"]["beam"]["by_l"].items():
        for reg in col:
            parse_bar_total(reg["total"])
    WingwallSteel(steel)                          # constructs cleanly


def test_wingwall_example_full_build_with_bbs(tmp_path):
    from pathlib import Path
    import yaml
    pytest.importorskip("openpyxl")           # optional, non-bundled dependency
    from openpyxl import load_workbook
    from bimforge.author.families.registry import build_from_spec
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-culvert-wingwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {"ifc": str(tmp_path / "ww.ifc"),
                       "takeoff_map": str(tmp_path / "ww-map.yaml"),
                       "bbs": str(tmp_path / "ww.bbs.xlsx")}
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    wb = load_workbook(tmp_path / "ww.bbs.xlsx")
    rows = list(wb.active.iter_rows(values_only=True))
    assert rows[0] == ("Mark", "Size", "Count", "Length (ft)", "Weight (lb)")
    assert rows[-1][0] == "TOTAL" and rows[-1][4] > 0     # nonzero total steel
    # several rows (WWE's placed bars, WWW's per-mark front/rear/beam/...)
    assert len(rows) > 4
