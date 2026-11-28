"""The spec's published schema (W.14): bimforge.author.spec_schema."""
from __future__ import annotations

import shutil
import sys
import types
from importlib.resources import files
from pathlib import Path

import pytest
import yaml

from bimforge.author import spec_schema as ss


def test_a_shipped_family_schema_loads():
    sch = ss.family_schema("demo-box")
    assert sch["type"] == "object"
    assert set(sch["required"]) == {"count", "size_ft", "depth_ft",
                                    "spacing_ft"}
    assert sch["additionalProperties"] is False
    # standalone: the shared definitions it refers to come with it
    assert "doc" in sch["$defs"]


def test_a_family_with_no_schema_file_is_undeclared():
    assert ss.family_schema("no-such-family") is None
    assert ss.declared_families() >= {"demo-box"}


def test_a_schema_file_must_name_its_own_family(tmp_path):
    bad = tmp_path / "demo-box.yaml"
    bad.write_text("family: other\nparams: {type: object}\n", "utf-8")
    with pytest.raises(ValueError, match="names family 'other'"):
        ss._read_schema_file(bad)


def test_a_schema_file_has_only_its_known_sections(tmp_path):
    bad = tmp_path / "demo-box.yaml"
    bad.write_text("family: demo-box\nparams: {type: object}\nextra: 1\n",
                   "utf-8")
    with pytest.raises(ValueError, match="unknown sections"):
        ss._read_schema_file(bad)


def test_the_spec_schema_takes_the_registry_s_own_keys():
    from bimforge.author.emit_ifc import SWEEP_MODES
    from bimforge.author.families.registry import (OUTPUT_KEYS,
                                                   REQUIRED_SPEC_KEYS)
    sch = ss.spec_schema()
    assert sch["$schema"] == ss.SCHEMA_DIALECT
    assert set(sch["required"]) == set(REQUIRED_SPEC_KEYS)
    outs = sch["properties"]["outputs"]["properties"]
    assert set(OUTPUT_KEYS) <= set(outs)
    assert outs["ifc_sweeps"]["enum"] == list(SWEEP_MODES)


def test_the_spec_schema_picks_params_by_family():
    sch = ss.spec_schema()
    assert "params/demo-box" in sch["$defs"]
    rule = next(r for r in sch["allOf"]
                if r["if"]["properties"]["family"]["const"] == "demo-box")
    assert rule["then"]["properties"]["params"] == {
        "$ref": "#/$defs/params~1demo-box"}


def test_the_gate_block_takes_every_mode():
    from bimforge.author.params_tracking import UNREAD_PARAM_MODES
    gate = ss.spec_schema()["properties"]["gate"]["properties"]
    assert gate["unread_params"]["enum"] == list(UNREAD_PARAM_MODES)
    assert gate["schema"]["enum"] == list(ss.SCHEMA_MODES)


jsonschema = pytest.importorskip("jsonschema")

EXAMPLES = Path(str(files("bimforge.author") / "examples"))


def _demo_spec(tmp_path, **params_override):
    doc = yaml.safe_load((EXAMPLES / "demo-box.spec.yaml")
                         .read_text("utf-8"))
    doc["params"].update(params_override)
    shutil.copy(EXAMPLES / "demo-box.paycodes.yaml", tmp_path)
    path = tmp_path / "demo-box.spec.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


def test_the_demo_box_example_is_clean(tmp_path):
    assert ss.check_spec(_demo_spec(tmp_path)) == []


def test_a_misspelt_parameter_is_named_by_its_path(tmp_path):
    probs = ss.check_spec(_demo_spec(tmp_path, spacng_ft=20.0))
    assert [(p.path, p.layer) for p in probs] == [("params", "schema")]
    assert "spacng_ft" in probs[0].message


def test_a_wrong_type_is_named_by_its_path(tmp_path):
    probs = ss.check_spec(_demo_spec(tmp_path, count="two"))
    assert [p.path for p in probs] == ["params.count"]


def test_a_missing_required_parameter(tmp_path):
    path = _demo_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    del doc["params"]["depth_ft"]
    path.write_text(yaml.safe_dump(doc), "utf-8")
    probs = ss.check_spec(path)
    assert len(probs) == 1 and "depth_ft" in probs[0].message


def test_an_unknown_top_level_key(tmp_path):
    path = _demo_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["outptus"] = {}
    path.write_text(yaml.safe_dump(doc), "utf-8")
    assert [p.path for p in ss.check_spec(path)] == ["(spec)"]


def test_an_undeclared_family_is_a_notice_not_a_problem(tmp_path,
                                                        monkeypatch):
    monkeypatch.setattr(ss, "_schema_doc", lambda name, fp=(): None)
    probs = ss.check_spec(_demo_spec(tmp_path))
    assert [(p.layer, p.path) for p in probs] == [("notice", "family")]
    assert not ss.failing(probs)


_REPO_SPECS = sorted(
    list(EXAMPLES.glob("*.spec.yaml"))
    + list((Path(str(files("bimforge.bim"))) / "tests" / "conformance_specs")
           .glob("*.spec.yaml")), key=lambda p: p.name)


@pytest.mark.parametrize("spec", _REPO_SPECS, ids=lambda p: p.name)
def test_every_shipped_spec_passes_outside_params(spec):
    bad = [p for p in ss.failing(ss.check_spec(spec))
           if not p.path.startswith("params")]
    assert bad == []


def _spec_with(tmp_path, **top):
    path = _demo_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc.update(top)
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


def test_a_spatial_part_may_be_a_mapping_with_a_parent(tmp_path):
    rules = [{"match": "^F", "ifc_class": "IfcFooting",
              "part": {"name": "A", "usage_type": "LONGITUDINAL",
                       "parent": {"name": "B"}}}]
    assert ss.check_spec(_spec_with(tmp_path, spatial_parts=rules)) == []
    bad = [{"match": "^F", "part": {"nme": "A"}}]
    assert ss.failing(ss.check_spec(_spec_with(tmp_path, spatial_parts=bad)))


def _third_party(monkeypatch, name="third-party"):
    from bimforge.author.families import registry
    real = registry.get
    mod = types.ModuleType("fake_family_mod")
    mod.PARAMS_SCHEMA = {"params": {
        "type": "object", "properties": {"n": {"type": "integer"}}}}
    monkeypatch.setitem(sys.modules, "fake_family_mod", mod)

    def build(params, ctx):
        raise NotImplementedError
    build.__module__ = "fake_family_mod"
    monkeypatch.setattr(registry, "get", lambda n, fp=(): (
        build if n == name else real(n, fp)))
    return name


def test_a_third_party_params_schema_is_checked_by_default(tmp_path,
                                                           monkeypatch):
    name = _third_party(monkeypatch)
    path = _spec_with(tmp_path, family=name, params={"n": "x"})
    assert [p.path for p in ss.check_spec(path)] == ["params.n"]


def test_a_bad_params_schema_names_its_family(monkeypatch):
    _third_party(monkeypatch)
    sys.modules["fake_family_mod"].PARAMS_SCHEMA = {"params": 3}
    with pytest.raises(ValueError, match="third-party"):
        ss._schema_doc("third-party", ())


def test_a_family_name_cannot_reach_a_file_or_break_a_pointer(tmp_path):
    assert ss._schema_doc("../schemas/demo-box", ()) is None
    probs = ss.check_spec(_spec_with(tmp_path, family="../schemas/demo-box"))
    assert all(isinstance(p, ss.Problem) for p in probs)
    assert ss.escape_pointer("a/b~c") == "a~1b~0c"


def test_list_indices_sort_numerically(tmp_path):
    path = _spec_with(tmp_path, spatial_parts=[
        {"match": "x", "part": "p"} if i not in (2, 10) else
        {"match": "x", "part": 5} for i in range(12)])
    paths = [p.path for p in ss.check_spec(path)]
    assert paths.index("spatial_parts[2].part") < paths.index(
        "spatial_parts[10].part")


def test_a_misspelt_family_fails(tmp_path):
    probs = ss.check_spec(_spec_with(tmp_path, family="demo-bx"))
    assert [(p.path, p.layer) for p in probs] == [("family", "schema")]
    assert "unknown family 'demo-bx'" in probs[0].message
    assert "demo-box" in probs[0].message


def test_a_third_party_name_need_not_be_a_file_name(tmp_path, monkeypatch):
    name = _third_party(monkeypatch, "my_wall")
    path = _spec_with(tmp_path, family=name, params={"n": "x"})
    assert [p.path for p in ss.check_spec(path)] == ["params.n"]


def test_a_name_with_a_trailing_newline_is_no_file_name():
    assert ss._schema_doc("demo-box\n", None) is None


def test_a_schema_file_must_carry_family(tmp_path):
    bad = tmp_path / "demo-box.yaml"
    bad.write_text("params: {type: object}\n", "utf-8")
    with pytest.raises(ValueError, match="names family None"):
        ss._read_schema_file(bad)


def test_the_project_block_is_closed(tmp_path):
    ok = {"name": "x", "guid_ns": "00000000-0000-0000-0000-000000000001",
          "allow_zero_origin": True, "unit": "ft", "site_name": "s"}
    assert ss.check_spec(_spec_with(tmp_path, project=ok)) == []
    bad = dict(ok, guid_nz="x")
    assert ss.failing(ss.check_spec(_spec_with(tmp_path, project=bad)))
