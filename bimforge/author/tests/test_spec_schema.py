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


def test_the_project_block_needs_a_name_and_a_guid_namespace(tmp_path):
    # ProjectContext.from_spec raises without either
    probs = ss.failing(ss.check_spec(_spec_with(tmp_path,
                                                project={"name": "x"})))
    assert [p.path for p in probs] == ["project"]
    assert "guid_ns" in probs[0].message


def _pipe_headwall_spec(tmp_path, h=None, pack=None):
    for f in ("caltrans-pipe-headwall.spec.yaml",
              "caltrans-pipe-headwall.paycodes.yaml",
              "caltrans-pipe-headwall-tables.example.yaml"):
        shutil.copy(EXAMPLES / f, tmp_path)
    path = tmp_path / "caltrans-pipe-headwall.spec.yaml"
    doc = yaml.safe_load(path.read_text("utf-8"))
    if h is not None:
        doc["params"]["headwalls"][1]["design_h_ft"] = h
    if pack is not None:
        doc["params"].pop("tables_file", None)
        doc["params"]["tables_pack"] = pack
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


def test_the_pipe_headwall_example_is_clean(tmp_path):
    assert ss.check_spec(_pipe_headwall_spec(tmp_path)) == []


def test_a_design_h_past_the_last_row_is_a_tables_problem(tmp_path):
    probs = ss.check_spec(_pipe_headwall_spec(tmp_path, h=40.0))
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.headwalls[1].design_h_ft")]
    assert "past the last row" in probs[0].message


def test_the_packaged_table_is_read_as_the_build_reads_it(tmp_path):
    path = _pipe_headwall_spec(tmp_path,
                               pack="caltrans/2025/d89-pipe-headwall")
    assert ss.check_spec(path) == []


def test_a_pack_that_is_not_installed(tmp_path):
    path = _pipe_headwall_spec(tmp_path,
                               pack="caltrans/1999/d89-pipe-headwall")
    probs = ss.check_spec(path)
    assert [p.layer for p in probs] == ["tables"]


def test_feet_inches_keys():
    assert ss._key_value("3-11", "feet_inches") == pytest.approx(3 + 11 / 12)
    assert ss._key_value("12", "number") == 12.0
    assert ss._key_value("8X5", "size") == (8.0, 5.0)


# the selector engine, on small inline tables

_BOX = {"each": "culverts[]", "steps": [
    {"group": "cells", "map": {1: "single", 2: "double"}},
    {"round_up": ["span_ft", "height_ft"], "keys": "size"},
    {"into": "covers"},
    {"round_up": "earth_cover_ft", "keys": "number"}]}

_B3 = {"each": "walls[]", "steps": [
    {"group": "wall_type",
     "map": {"1": "type_1_case_1", "1a": "type_1a_case_1",
             "5": "type_5_case_1", "6a": "type_6a_case_1",
             "6b": "type_6b_case_1"}},
    {"into": "table"},
    {"round_up": "design_h_segments[].H_ft", "keys": "number",
     "grace": 0.5}]}


def _check(sel, params, tables):
    return [(p.path, p.message)
            for p in ss._check_selector(sel, params, tables, "T")]


def _box(cells=1, span=8.0, height=6.0, cover=10.0):
    return {"culverts": [{"cells": cells, "span_ft": span,
                          "height_ft": height, "earth_cover_ft": cover}]}


_BOX_TABLES = {"single": {
    "4x4": {"covers": {10: {}, 20: {}}},
    "8x5": {"covers": {10: {}, 20: {}}},
    "10x8": {"covers": {10: {}}}}}


def test_a_size_covered_in_span_but_not_height_takes_the_next_size():
    # 8x6: 8x5 covers the span, not the height, so the row is 10x8, whose
    # covers stop at 10
    assert _check(_BOX, _box(height=6.0, cover=10.0), _BOX_TABLES) == []
    probs = _check(_BOX, _box(height=6.0, cover=15.0), _BOX_TABLES)
    assert [p for p, _ in probs] == ["params.culverts[0].earth_cover_ft"]
    assert "past the last row of single.10x8.covers (10)" in probs[0][1]
    # 8x5 itself: its covers go to 20
    assert _check(_BOX, _box(height=5.0, cover=15.0), _BOX_TABLES) == []


def test_a_size_past_every_size_names_the_param():
    probs = _check(_BOX, _box(span=12.0, height=4.0), _BOX_TABLES)
    assert [p for p, _ in probs] == ["params.culverts[0].span_ft"]
    assert "past the last row of single" in probs[0][1]
    probs = _check(_BOX, _box(span=4.0, height=9.0), _BOX_TABLES)
    assert [p for p, _ in probs] == ["params.culverts[0].height_ft"]
    # each covered alone, no size covers both: the first param is named
    tables = {"single": {"10x4": {"covers": {10: {}}},
                         "4x10": {"covers": {10: {}}}}}
    probs = _check(_BOX, _box(span=8.0, height=8.0), tables)
    assert [p for p, _ in probs] == ["params.culverts[0].span_ft"]
    assert "8x8" in probs[0][1]


def test_a_group_map_matches_as_the_wall_section_normalises():
    tables = {"type_1_case_1": {"table": {8: {}}},
              "type_1a_case_1": {"table": {8: {}}}}
    walls = {"walls": [
        {"wall_type": 1, "design_h_segments": [{"H_ft": 8}]},
        {"wall_type": "1A", "design_h_segments": [{"H_ft": 8}]},
        {"wall_type": " 1a ", "design_h_segments": [{"H_ft": 8}]},
        {"wall_type": 7, "design_h_segments": [{"H_ft": 8}]}]}
    probs = _check(_B3, walls, tables)
    assert [p for p, _ in probs] == ["params.walls[3].wall_type"]
    assert "wall_type 7 has no table" in probs[0][1]


def test_a_group_value_with_no_table():
    probs = _check(_BOX, _box(cells=2), _BOX_TABLES)
    assert [p for p, _ in probs] == ["params.culverts[0].cells"]
    assert "cells 2 has no table (tables: 1)" in probs[0][1]


def test_a_group_without_a_map_formats_the_value():
    sel = {"each": "", "steps": [{"group": "n", "format": "n{}"}]}
    assert _check(sel, {"n": 2}, {"n2": {}}) == []
    probs = _check(sel, {"n": 3}, {"n2": {}})
    assert probs == [("params.n", "n 3 has no table (tables: n2) in T")]


def test_round_up_with_grace():
    sel = {"each": "", "steps": [{"round_up": "H", "keys": "number",
                                  "grace": 0.5}]}
    table = {4: {}, 6: {}, 8: {}, 10: {}}
    assert _check(sel, {"H": 10.4}, table) == []
    assert _check(sel, {"H": 10.5}, table) == []
    probs = _check(sel, {"H": 10.6}, table)
    assert [p for p, _ in probs] == ["params.H"]
    assert "10.6 is past the last row" in probs[0][1]


def test_round_up_without_grace_allows_only_the_lookups_tolerance():
    sel = {"each": "", "steps": [{"round_up": "H", "keys": "feet_inches"}]}
    table = {"3-11": {}, "4-8": {}}
    assert _check(sel, {"H": 4 + 8 / 12}, table) == []
    assert _check(sel, {"H": 4.67}, table) != []


def test_a_value_below_the_minimum():
    sel = {"each": "", "steps": [{"round_up": "c", "keys": "number",
                                  "min": 2}]}
    probs = _check(sel, {"c": 1.0}, {10: {}})
    assert probs == [("params.c", "1.0 is below the minimum 2")]


def test_a_list_param_reports_every_failing_value_by_its_own_path():
    sel = {"each": "walls[]", "steps": [
        {"into": "table"},
        {"round_up": "segments[].H", "keys": "number"}]}
    params = {"walls": [{"segments": [{"H": 4}, {"H": 12}, {"H": 6}]},
                        {"segments": [{"H": 9}]}]}
    probs = _check(sel, params, {"table": {4: {}, 8: {}}})
    assert [p for p, _ in probs] == ["params.walls[0].segments[1].H",
                                     "params.walls[1].segments[0].H"]


def test_a_list_param_must_be_the_last_step():
    sel = {"each": "", "steps": [{"round_up": "s[].H", "keys": "number"},
                                 {"into": "x"}]}
    with pytest.raises(ValueError, match="last step"):
        ss._check_selector(sel, {"s": [{"H": 1}]}, {1: {"x": {}}}, "T")


def test_a_missing_into_key():
    sel = {"each": "", "steps": [{"into": "headwall"}]}
    probs = _check(sel, {}, {"other": {}})
    assert probs == [("params.tables.headwall",
                      "no headwall in the tables (T)")]


def _resolved(name):
    from bimforge.author.families.registry import load_spec
    path = EXAMPLES / name
    raw = yaml.safe_load(path.read_text("utf-8"))["params"]
    return raw, load_spec(path)["params"]["tables"]


def test_the_box_culvert_example_meets_its_selectors():
    raw, tables = _resolved("caltrans-box-culvert.spec.yaml")
    assert _check(_BOX, raw, tables) == []
    raw["culverts"][0]["height_ft"] = 6.0      # no 8x6 or larger single
    assert [p for p, _ in _check(_BOX, raw, tables)] == [
        "params.culverts[0].height_ft"]


@pytest.mark.parametrize("name", ["caltrans-b3-retaining-wall.spec.yaml",
                                  "caltrans-b3-wall-types.spec.yaml"])
def test_the_b3_examples_meet_their_selectors(name):
    raw, tables = _resolved(name)
    assert _check(_B3, raw, tables) == []
    raw["walls"][0]["design_h_segments"][0]["H_ft"] = 40
    assert [p for p, _ in _check(_B3, raw, tables)] == [
        "params.walls[0].design_h_segments[0].H_ft"]
