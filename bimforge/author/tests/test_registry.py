"""Registry resolution, spec validation, demo-box build->gate->emit, --check-only."""
import shutil
import uuid
from pathlib import Path

import pytest
import yaml

from bimforge.author.families import registry
from bimforge.author.families.demo_box import build as demo_build
from bimforge.author.project import ProjectContext

EXAMPLES = Path(registry.__file__).resolve().parents[1] / "examples"


def test_available_and_get():
    fams = registry.available()
    assert {"demo-box", "pipe-supports", "standard-plan",
            "headwall-926"} <= set(fams)
    assert registry.get("demo-box") is demo_build
    with pytest.raises(KeyError, match="unknown family"):
        registry.get("flying-buttress")


def test_demo_box_builds_and_checks():
    ctx = ProjectContext(name="d", guid_ns=uuid.UUID(int=9))
    m = demo_build({"count": 2, "size_ft": 4.0, "depth_ft": 2.0,
                    "spacing_ft": 20.0}, ctx)
    assert len(m.elements) == 2
    assert m.elements[0].quantities["volume_cf"] == pytest.approx(32.0)
    with pytest.raises(ValueError, match="missing"):
        demo_build({"count": 2}, ctx)
    from bimforge.author.gate import run_pre
    bad = demo_build({"count": 2, "size_ft": 4.0, "depth_ft": 2.0,
                      "spacing_ft": 2.0}, ctx)          # overlapping
    rep = run_pre(bad)
    assert any("overlap" in f for f in rep.failures)


def test_load_spec_validation(tmp_path):
    spec = tmp_path / "s.yaml"
    spec.write_text("family: demo-box\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing spec keys"):
        registry.load_spec(spec)
    spec.write_text(
        "family: demo-box\nparams: {a: 1}\npaycodes: p.yaml\n"
        "outputs: {nonsense: x}\nproject: {name: x}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown outputs"):
        registry.load_spec(spec)
    spec.write_text(
        "family: demo-box\nparams: {a: 1}\npaycodes: p.yaml\n"
        "outputs: {ifc: null}\nproject: {name: x}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="names no files"):
        registry.load_spec(spec)


@pytest.mark.parametrize("params, where", [
    ("{runs: [{name: R, on: {from_station: 0, to_station: 10, offset: 0}}]}",
     "params.runs[0].true"),
    ("{a: {b: {no: 1}}}", "params.a.b.false"),
    ("{yes: 1}", "params.true"),
    ("{a: [[{off: 1}]]}", "params.a[0][0].false"),
])
def test_load_spec_refuses_a_key_yaml_read_as_bool(tmp_path, params, where):
    # YAML 1.1: a bare on/off/yes/no key is True/False, so a barrier run
    # written `on:` lost its placement silently
    spec = tmp_path / "s.yaml"
    spec.write_text(
        f"family: demo-box\nparams: {params}\npaycodes: p.yaml\n"
        "outputs: {ifc: x.ifc}\nproject: {name: x}\n", encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        registry.load_spec(spec)
    msg = str(exc.value)
    assert msg.startswith(f"s.yaml: {where}: key read as true/false by "
                          "YAML 1.1 (a bare on/off/yes/no); quote it")
    assert '"on":' in msg


@pytest.mark.parametrize("section, where", [
    ("project: {name: x, alignments: [{segments: [{no: 3}]}]}",
     "project.alignments[0].segments[0].false"),
    ("project: {name: x}\ngate: {yes: warn}", "gate.true"),
    ("project: {name: x}\nplacement: {off: 1}", "placement.false"),
    ("project: {name: x}\non: 1", "true"),
])
def test_load_spec_refuses_a_bool_key_in_any_section(tmp_path, section, where):
    # not only params: a curve's `no:` under project.alignments lost its
    # number the same way
    spec = tmp_path / "s.yaml"
    spec.write_text(
        "family: demo-box\nparams: {a: 1}\npaycodes: p.yaml\n"
        f"outputs: {{ifc: x.ifc}}\n{section}\n", encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        registry.load_spec(spec)
    assert str(exc.value).startswith(
        f"s.yaml: {where}: key read as true/false by YAML 1.1")


def test_load_spec_refuses_a_bool_key_in_its_tables_file(tmp_path):
    (tmp_path / "t.yaml").write_text(
        "runs:\n  - {on: {offset: 0}}\n", encoding="utf-8")
    spec = tmp_path / "s.yaml"
    spec.write_text(
        "family: demo-box\nparams: {tables_file: ./t.yaml}\n"
        "paycodes: p.yaml\noutputs: {ifc: x.ifc}\nproject: {name: x}\n",
        encoding="utf-8")
    with pytest.raises(ValueError) as exc:
        registry.load_spec(spec)
    assert str(exc.value).startswith(
        "t.yaml: runs[0].true: key read as true/false by YAML 1.1")


def test_a_project_cover_row_replaces_the_packs_however_its_key_is_written(
        tmp_path):
    # the d80 pack keys its covers 10:, 20:; a project tables_file that
    # quotes "10": must land on that row, not sit beside it and lose
    from bimforge.caltrans import load_ref
    from bimforge.author.box_section import BoxCulvertSection
    pack_covers = load_ref("d80-box-culvert")["single"]["10x10"]["covers"]
    assert 10 in pack_covers and "10" not in pack_covers
    row = dict(pack_covers[10], lb_per_lf=12345)
    (tmp_path / "t.yaml").write_text(yaml.safe_dump(
        {"single": {"10x10": {"covers": {"10": row}}}}), encoding="utf-8")
    spec = tmp_path / "s.yaml"
    spec.write_text(
        "family: box-culvert\n"
        "params: {tables_pack: caltrans/d80-box-culvert, "
        "tables_file: ./t.yaml}\n"
        "paycodes: p.yaml\noutputs: {ifc: x.ifc}\nproject: {name: x}\n",
        encoding="utf-8")
    loaded = registry.load_spec(spec)
    tables = loaded["params"]["tables"]
    covers = tables["single"]["10x10"]["covers"]
    assert "10" not in covers and covers[10]["lb_per_lf"] == 12345
    s = BoxCulvertSection(1, 10.0, 10.0, 10.0, tables)
    assert s.cover_key == 10 and s.lb_per_lf == 12345
    # the standard comparison names only the field the project changed
    assert [d.path for d in loaded["_tables_differences"]] == [
        ("single", "10x10", "covers", 10, "lb_per_lf")]


def test_load_spec_keeps_a_quoted_on_key(tmp_path):
    spec = tmp_path / "s.yaml"
    spec.write_text(
        "family: demo-box\nparams: {runs: [{\"on\": {offset: 0}}], "
        "flag: yes}\npaycodes: p.yaml\n"
        "outputs: {ifc: x.ifc}\nproject: {name: x}\n", encoding="utf-8")
    loaded = registry.load_spec(spec)
    assert loaded["params"]["runs"][0]["on"] == {"offset": 0}
    assert loaded["params"]["flag"] is True      # a bool VALUE is fine


def _stage_example(tmp_path) -> Path:
    for f in ("demo-box.spec.yaml", "demo-box.paycodes.yaml"):
        shutil.copy(EXAMPLES / f, tmp_path / f)
    return tmp_path / "demo-box.spec.yaml"


@pytest.mark.parametrize("name", sorted(
    p.name for p in EXAMPLES.glob("*.spec.yaml")))
def test_every_example_spec_builds(tmp_path, name):
    """Every shipped example still passes `est-bim build` (audit 0.7 moved
    the three zero-base examples onto a real base point)."""
    pytest.importorskip("ifcopenshell")
    work = tmp_path / "examples"
    shutil.copytree(EXAMPLES, work)
    assert registry.build_from_spec(work / name) == 0


def test_check_only_writes_nothing(tmp_path):
    spec = _stage_example(tmp_path)
    rc = registry.build_from_spec(spec, check_only=True)
    assert rc == 0
    assert not (tmp_path / "out").exists()


def test_alignment_notes_once_per_alignment():
    """An alignment swept under two profiles warns once; two alignments
    whose notes read the same both warn."""
    from types import SimpleNamespace

    class Al:
        def __init__(self):
            self.calls = 0

        def curve_length_notes(self):
            self.calls += 1
            return ["alignment ML: curve 1 is off"]

    a, b = Al(), Al()
    model = SimpleNamespace(elements=[], ctx=object(),
                            alignments=[(a, "p1"), (a, "p2"), (b, "p1")])
    assert registry.alignment_notes(model) == [
        "alignment ML: curve 1 is off", "alignment ML: curve 1 is off"]
    assert (a.calls, b.calls) == (1, 1)


def test_build_prints_the_alignment_notes(tmp_path, capsys, monkeypatch):
    spec = _stage_example(tmp_path)
    monkeypatch.setattr(registry, "alignment_notes",
                        lambda model: ["alignment ML: curve 1 is off"])
    assert registry.build_from_spec(spec, check_only=True) == 0
    assert "warning: alignment ML: curve 1 is off" in capsys.readouterr().err


def test_build_happy_path_and_round_trip(tmp_path):
    pytest.importorskip("ifcopenshell")
    spec = _stage_example(tmp_path)
    rc = registry.build_from_spec(spec)
    assert rc == 0
    out = tmp_path / "out"
    assert (out / "demo-box.ifc").exists()
    assert (out / "demo-box.dxf").exists()
    import yaml
    from bimforge.bim.ifc_takeoff import build_takeoff
    tmap = yaml.safe_load((out / "demo-box-takeoff-map.yaml").read_text(
        encoding="utf-8"))
    takeoff, _warnings = build_takeoff(str(out / "demo-box.ifc"), tmap)
    rows = {r["cost_code"]: r for r in takeoff["rows"]}
    assert rows["DEMO-FTG"]["quantity"] == pytest.approx(2.3704, abs=2e-3)
    assert rows["DEMO-FTG"]["unit"] == "CY"


def test_gate_failure_blocks_writes(tmp_path):
    import yaml
    spec_path = _stage_example(tmp_path)
    doc = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    doc["params"]["stated_cy"] = 99.0        # stated-quantity gate must trip
    spec_path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    rc = registry.build_from_spec(spec_path)
    assert rc == 1
    assert not (tmp_path / "out").exists()


def test_emitter_failure_cleans_partial_outputs(tmp_path):
    """An emitter raising mid-loop (unwritable second path) must not orphan
    the outputs already written — refuse-partial holds for I/O failures."""
    pytest.importorskip("ifcopenshell")
    import yaml
    spec_path = _stage_example(tmp_path)
    doc = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    (tmp_path / "f").write_text("a file, not a directory", encoding="utf-8")
    doc["outputs"]["ifc"] = "f/demo-box.ifc"      # parent is a FILE -> OSError
    spec_path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(OSError):
        registry.build_from_spec(spec_path)
    assert not (tmp_path / "out" / "demo-box.dxf").exists()


def test_cli_build_unknown_family_one_liner(tmp_path, capsys):
    """est-bim build with an unknown family prints the error one-liner (no
    traceback) and exits 1 — the sibling _run_* CLI convention."""
    from bimforge.bim.cli import main
    spec = tmp_path / "s.yaml"
    spec.write_text(
        "family: flying-buttress\nparams: {a: 1}\npaycodes: p.yaml\n"
        "outputs: {ifc: x.ifc}\n"
        "project: {name: x, guid_ns: '3b7a5c2e-0000-4000-8000-000000000001'}\n",
        encoding="utf-8")
    rc = main(["build", str(spec)])
    assert rc == 1
    err = capsys.readouterr().err
    assert err.startswith("error:")
    assert "unknown family" in err
    assert "Traceback" not in err


def test_tables_file_is_resolved_and_inlined(tmp_path):
    from bimforge.author.families.registry import load_spec
    (tmp_path / "t.yaml").write_text(
        "type_1_case_1:\n  table:\n    8: {W_ft: 6.0}\n", encoding="utf-8")
    (tmp_path / "pc.yaml").write_text(
        "rules: [{match: x, group: g}]\n"
        "groups: {g: {measure: GrossVolume}}\n"
        "codes: {C: {group: g, measure: GrossVolume, unit: CY}}\n",
        encoding="utf-8")
    (tmp_path / "s.yaml").write_text(
        "family: standard-plan\n"
        "params: {tables_file: ./t.yaml, walls: []}\n"
        "paycodes: ./pc.yaml\n"
        "outputs: {dxf: out.dxf}\n"
        "project: {name: n, epsg: 2226, base: [0,0,0], guid_ns: x}\n",
        encoding="utf-8")
    spec = load_spec(tmp_path / "s.yaml")
    assert spec["params"]["tables"]["type_1_case_1"]["table"][8]["W_ft"] == 6.0
    assert "tables_file" not in spec["params"]


def test_tables_file_missing_raises_with_spec_name(tmp_path):
    import pytest
    from bimforge.author.families.registry import load_spec
    (tmp_path / "pc.yaml").write_text(
        "rules: [{match: x, group: g}]\n"
        "groups: {g: {measure: GrossVolume}}\n"
        "codes: {C: {group: g, measure: GrossVolume, unit: CY}}\n",
        encoding="utf-8")
    (tmp_path / "s.yaml").write_text(
        "family: standard-plan\n"
        "params: {tables_file: ./nope.yaml, walls: []}\n"
        "paycodes: ./pc.yaml\n"
        "outputs: {dxf: out.dxf}\n"
        "project: {name: n, epsg: 2226, base: [0,0,0], guid_ns: x}\n",
        encoding="utf-8")
    with pytest.raises(ValueError, match="tables_file"):
        load_spec(tmp_path / "s.yaml")


def test_a_mass_haul_output_needs_a_family_that_makes_one(tmp_path):
    spec = _stage_example(tmp_path)
    text = spec.read_text(encoding="utf-8")
    spec.write_text(text.replace("outputs:\n", "outputs:\n  masshaul: out/x.csv\n", 1),
                    encoding="utf-8")
    with pytest.raises(ValueError, match=r"outputs\.masshaul.*demo-box.*no mass haul"):
        registry.build_from_spec(spec, check_only=True)


@pytest.mark.parametrize("key", ["walls", "structures", "guardrail", "path",
                                 "path_checks"])
def test_a_corridor_table_output_needs_a_family_that_makes_it(tmp_path, key):
    spec = _stage_example(tmp_path)
    text = spec.read_text(encoding="utf-8")
    spec.write_text(text.replace("outputs:\n", f"outputs:\n  {key}: out/x.csv\n", 1),
                    encoding="utf-8")
    with pytest.raises(ValueError, match=rf"outputs\.{key}.*demo-box.*no {key} table"):
        registry.build_from_spec(spec, check_only=True)


def test_a_build_writes_no_old_quantity_set(tmp_path):
    """M.17, 0.1.136: the build writes the standard sets and
    BIMForge_BaseQuantities alone, never the old Qto_BaseQuantities."""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    spec = _stage_example(tmp_path)
    assert registry.build_from_spec(spec) == 0
    names = {q.Name for q in ifcopenshell.open(
        str(tmp_path / "out" / "demo-box.ifc")).by_type("IfcElementQuantity")}
    assert "Qto_BaseQuantities" not in names
    assert "BIMForge_BaseQuantities" in names


@pytest.mark.parametrize("value", ["true", "false", "\"no\""])
def test_outputs_ifc_legacy_qto_is_refused(tmp_path, value):
    """The option went with the old set (0.1.136): a spec that still sets
    it, to anything, is told to delete it."""
    spec = _stage_example(tmp_path)
    text = spec.read_text(encoding="utf-8")
    spec.write_text(text.replace("outputs:\n",
                                 f"outputs:\n  ifc_legacy_qto: {value}\n", 1),
                    encoding="utf-8")
    with pytest.raises(ValueError, match=r"demo-box\.spec\.yaml: "
                       r"outputs\.ifc_legacy_qto is no longer an option: "
                       r"Qto_BaseQuantities was dropped in 0\.1\.136 .*"
                       r"delete the key"):
        registry.load_spec(spec)
