"""The spec's published schema (W.14): bimforge.author.spec_schema."""
from __future__ import annotations

import copy
import json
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


def test_the_outputs_are_load_spec_s_files_and_options_exactly():
    """The schema's outputs keys are load_spec's own two sets, so an
    option added to OUTPUT_OPTIONS cannot be missed by the schema."""
    from bimforge.author.families.registry import OUTPUT_KEYS, OUTPUT_OPTIONS
    outs = ss.spec_schema()["properties"]["outputs"]["properties"]
    assert set(outs) == set(OUTPUT_KEYS) | set(OUTPUT_OPTIONS)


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
    # every mode, plus the YAML forms each entry's code takes: an empty
    # value (null), and an unquoted `off` (false) where it means off
    assert gate["unread_params"]["enum"] == [*UNREAD_PARAM_MODES, None]
    assert gate["schema"]["enum"] == [*ss.SCHEMA_MODES, False, None]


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
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables_pack")]


def test_feet_inches_keys():
    assert ss._key_value("3-11", "feet_inches") == pytest.approx(3 + 11 / 12)
    assert ss._key_value("12", "number") == 12.0
    assert ss._key_value("8X5", "size") == (8.0, 5.0)


# the selector engine, on small inline tables

# box-culvert's selector as Task 9 ships it (the plan's amendment)
_BOX = {"each": "culverts[]", "steps": [
    {"group": "cells", "map": {1: "single", 2: "double"}, "cast": "int"},
    {"round_up": ["span_ft", "height_ft"], "keys": "size"},
    {"into": "covers"},
    {"round_up": "earth_cover_ft", "keys": "number", "keys_unique": True,
     "min": 0}]}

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
    assert probs[0][1].startswith("no tabulated size in single covers 12x4")
    assert "params.culverts[0].span_ft, params.culverts[0].height_ft" \
        in probs[0][1]
    assert "past the last row" not in probs[0][1]
    probs = _check(_BOX, _box(span=4.0, height=9.0), _BOX_TABLES)
    assert [p for p, _ in probs] == ["params.culverts[0].height_ft"]
    # each covered alone, no size covers both: the first param is named
    tables = {"single": {"10x4": {"covers": {10: {}}},
                         "4x10": {"covers": {10: {}}}}}
    probs = _check(_BOX, _box(span=8.0, height=8.0), tables)
    assert [p for p, _ in probs] == ["params.culverts[0].span_ft"]
    assert "no tabulated size in single covers 8x8" in probs[0][1]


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
    assert _check(sel, {"H": 4 + 8 / 12 + 1e-10}, table) == []
    assert _check(sel, {"H": 4 + 8 / 12 + 5e-9}, table) != []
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
    """The one definition check that goes through _check_selector: a
    selector is checked before it is run."""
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


# review: the selectors decide as the build does

_ROW = {"T_ft": 0.8333, "W_ft": 4.8333, "C_ft": 1.0, "B_ft": 3.8333,
        "F_ft": 1.0, "c": "#4@12", "d": "#5@12", "conc_cy_lf": 0.33,
        "reinf_lb_lf": 32}


def _headwall_keys(tmp_path, *keys):
    path = _pipe_headwall_spec(tmp_path)
    (tmp_path / "caltrans-pipe-headwall-tables.example.yaml").write_text(
        yaml.safe_dump({"headwall": {k: dict(_ROW) for k in keys}}),
        "utf-8")
    return path


def test_headwall_keys_read_as_the_build_reads_them(tmp_path):
    # _parse_h_key reads "5" and "5.0" as 5 ft, and an unquoted 6 too
    assert ss.check_spec(_headwall_keys(tmp_path, "3-11", "5", "5.0",
                                        6)) == []


def test_a_headwall_key_the_build_cannot_read(tmp_path):
    probs = ss.check_spec(_headwall_keys(tmp_path, "3-11", "five"))
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables.headwall.five")]


def test_a_group_cast_to_int_as_the_box_culvert_reads_cells():
    assert _check(_BOX, _box(cells=1.0, height=5.0), _BOX_TABLES) == []
    # without the cast, 1.0 is not 1 (str "1.0")
    uncast = {"each": "culverts[]", "steps": [
        dict(_BOX["steps"][0]), *_BOX["steps"][1:]]}
    del uncast["steps"][0]["cast"]
    assert [p for p, _ in _check(uncast, _box(cells=1.0, height=5.0),
                                 _BOX_TABLES)] == ["params.culverts[0].cells"]


def test_the_box_selector_refuses_a_negative_cover():
    probs = _check(_BOX, _box(height=5.0, cover=-1.0), _BOX_TABLES)
    assert probs == [("params.culverts[0].earth_cover_ft",
                      "-1.0 is below the minimum 0")]


def test_b3_does_not_cast_wall_type():
    # the build refuses wall_type 1.0, so the check does too
    tables = {"type_1_case_1": {"table": {8: {}}}}
    walls = {"walls": [{"wall_type": 1.0,
                        "design_h_segments": [{"H_ft": 8}]}]}
    assert [p for p, _ in _check(_B3, walls, tables)] == [
        "params.walls[0].wall_type"]


def test_a_cast_other_than_int_is_refused():
    with pytest.raises(ValueError, match="cast"):
        ss.check_selectors_defined([{"each": "", "steps": [
            {"group": "n", "cast": "float"}]}])


def test_unique_keys_refuse_one_value_tabulated_twice():
    sel = {"each": "", "steps": [
        {"into": "covers"},
        {"round_up": "c", "keys": "number", "keys_unique": True}]}
    # a quoted key is a key (BoxCulvertSection._cover_row, #138)
    assert _check(sel, {"c": 5}, {"covers": {"10": {}, 20.5: {}}}) == []
    probs = _check(sel, {"c": 5}, {"covers": {10: {}, "10": {}, 20: {}}})
    assert probs == [("params.tables.covers.10",
                      "covers: keys 10 and '10' are one row; the build "
                      "refuses a value tabulated twice (keep one)")]
    # without keys_unique, the two read as one value and pass
    sel["steps"][1].pop("keys_unique")
    assert _check(sel, {"c": 5}, {"covers": {10: {}, "10": {}}}) == []


def test_the_box_build_refuses_what_keys_unique_refuses():
    from bimforge.author.box_section import BoxCulvertSection
    assert BoxCulvertSection._cover_row({"10": "r", 20: "s"}, 9.0) == (
        "10", "r")
    with pytest.raises(ValueError, match="tabulated twice"):
        BoxCulvertSection._cover_row({10: "r", "10": "s"}, 9.0)


# culvert-wingwall's stiffening-beam lookup: a by_l column (rounded up on
# L) is a list of regions, the first whose h_max covers H taken
_BEAM = {"each": "", "steps": [
    {"into": "by_l"},
    {"round_up": "L", "keys": "number"},
    {"round_up": "H", "keys": "number", "field": "h_max"}]}


def test_round_up_on_a_field_scans_a_list_of_rows():
    tables = {"by_l": {16: [{"h_max": 12}, {"h_max": 20}],
                       20: [{"h_max": 20}]}}
    assert _check(_BEAM, {"L": 14, "H": 18}, tables) == []
    assert _check(_BEAM, {"L": 14, "H": 20}, tables) == []
    probs = _check(_BEAM, {"L": 14, "H": 20.5}, tables)
    assert probs == [("params.H", "20.5 is past the last row of by_l.16 "
                                  "(20) in T")]


def test_round_up_on_a_field_takes_the_first_row_that_covers():
    # the first covering row, in list order, as beam_region takes it
    sel = {"each": "", "steps": [
        {"round_up": "H", "keys": "number", "field": "h_max"},
        {"into": "x"}]}
    rows = [{"h_max": 20}, {"h_max": 12, "x": {}}]
    probs = _check(sel, {"H": 10}, rows)
    assert probs == [("params.tables.0.x", "no x in 0 (T)")]
    assert _check(sel, {"H": 10}, [{"h_max": 20, "x": {}}, {"h_max": 12}])         == []


def test_round_up_on_a_field_names_a_row_without_it():
    tables = {"by_l": {16: [{"h_max": 12}, {"total": "6-#7"},
                            {"h_max": "x"}]}}
    probs = _check(_BEAM, {"L": 14, "H": 8}, tables)
    assert probs == [
        ("params.tables.by_l.16.1", "row 1 of by_l.16 has no h_max (T)"),
        ("params.tables.by_l.16.2.h_max",
         "key 'x' does not read as number (T)")]


def test_round_up_on_a_field_meeting_a_mapping_is_not_a_list_of_rows():
    probs = _check(_BEAM, {"L": 14, "H": 8}, {"by_l": {16: {"h_max": 12}}})
    assert probs == [("params.tables.by_l.16",
                      "by_l.16 is not a list of rows (T)")]


def test_a_field_is_one_key_for_one_param():
    with pytest.raises(ValueError, match="field"):
        ss.check_selectors_defined([{"each": "", "steps": [
            {"round_up": "H", "field": ""}]}])
    with pytest.raises(ValueError, match="field"):
        ss.check_selectors_defined([{"each": "", "steps": [
            {"round_up": ["S", "H"], "keys": "size", "field": "k"}]}])


def _approach_slab_spec(tmp_path, alignment):
    # the shipped B9 example (W.17 moved it from the conformance specs)
    for f in ("caltrans-b9-approach-slab.spec.yaml",
              "caltrans-b9-approach-slab.paycodes.yaml"):
        shutil.copy(EXAMPLES / f, tmp_path)
    path = tmp_path / "caltrans-b9-approach-slab.spec.yaml"
    doc = yaml.safe_load(path.read_text("utf-8"))
    if alignment is not None:
        doc["params"]["alignment"] = alignment(doc["params"]["alignment"])
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


def _without(*keys):
    return lambda a: {k: v for k, v in a.items() if k not in keys}


@pytest.mark.parametrize("alignment", [
    _without("run"), _without("pob"), lambda a: {},
    lambda a: {"ref": "P", "run": a["run"]},
    lambda a: {**_without("pob")(a), "anchor": a["pob"]},
], ids=["no run", "no pob", "empty", "ref with more", "anchor alone"])
def test_an_alignment_needs_a_ref_or_a_run_with_its_start(tmp_path,
                                                          alignment):
    probs = ss.check_spec(_approach_slab_spec(tmp_path, alignment))
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "params.alignment")]


@pytest.mark.parametrize("alignment", [
    None,
    lambda a: {**_without("pob")(a), "anchor": a["pob"],
               "run_start_station": 0.0},
], ids=["pob", "anchor"])
def test_an_alignment_by_pob_or_anchor_passes(tmp_path, alignment):
    assert ss.check_spec(_approach_slab_spec(tmp_path, alignment)) == []


@pytest.mark.parametrize("change, at", [
    (lambda s: s.pop("wingwall_seat"), "params.slabs[0]"),
    (lambda s: s["edges"].update(right="E-1"),
     "params.slabs[0].wingwall_seat"),
], ids=["E-1 left, no seat", "E-1 right, no right seat"])
def test_an_e1_edge_needs_its_side_s_wingwall_seat(tmp_path, change, at):
    # _e1 reads wingwall_seat.<side> on an E-1 edge, with no default
    path = _approach_slab_spec(tmp_path, None)
    doc = yaml.safe_load(path.read_text("utf-8"))
    change(doc["params"]["slabs"][0])
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [("schema", at)]


def _with_alignments(path, text):
    """The spec at `path` naming an alignments file of `text` beside it."""
    (path.parent / "lines.yaml").write_text(text, "utf-8")
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["project"]["alignments"] = "lines.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


_LINE_P = ("alignments:\n  P:\n"
           "    pob: {station: 0.0, northing: 1943000.0, easting: 6594000.0}\n"
           "    run: [{kind: tangent, bearing: N 0-0-0 E, length: 400.0}]\n")


def test_an_alignment_ref_with_no_alignments_file_fails(tmp_path):
    # the build's resolve_refs refuses a ref no project.alignments resolves
    probs = ss.check_spec(_approach_slab_spec(tmp_path,
                                              lambda a: {"ref": "P"}))
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "params.alignment")]
    assert "project.alignments" in probs[0].message


def test_an_alignment_ref_the_alignments_file_names_passes(tmp_path):
    path = _approach_slab_spec(tmp_path, lambda a: {"ref": "P"})
    assert ss.check_spec(_with_alignments(path, _LINE_P)) == []


def test_an_alignment_ref_the_alignments_file_lacks_fails(tmp_path):
    path = _approach_slab_spec(tmp_path, lambda a: {"ref": "Q"})
    probs = ss.check_spec(_with_alignments(path, _LINE_P))
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "params.alignment")]
    assert "'Q'" in probs[0].message


def test_an_alignments_file_that_does_not_load_fails(tmp_path):
    path = _approach_slab_spec(tmp_path, lambda a: {"ref": "P"})
    probs = ss.check_spec(_with_alignments(path, "alignments: {}\n"))
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "project.alignments")]


def test_an_alignments_file_that_is_not_yaml_fails(tmp_path):
    path = _approach_slab_spec(tmp_path, lambda a: {"ref": "P"})
    probs = ss.check_spec(_with_alignments(path, "alignments: [P\n"))
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "project.alignments")]
    assert "does not parse" in probs[0].message


def test_inline_tables_beside_a_tables_file_are_refused(tmp_path):
    # load_spec replaces the inline tables with the file's: silently lost
    path = _pipe_headwall_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["params"]["tables"] = {}
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "params.tables")]
    assert "give one or the other" in probs[0].message


def test_a_ref_is_resolved_for_a_family_with_no_selectors(tmp_path):
    # the refs are every family's, not only a table-driven one's
    path = _demo_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["project"]["alignments"] = "missing.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [("schema", "(spec)")]


def test_a_fault_several_selectors_meet_is_said_once(tmp_path):
    for f in ("caltrans-culvert-wingwall.spec.yaml",
              "caltrans-culvert-wingwall.paycodes.yaml"):
        shutil.copy(EXAMPLES / f, tmp_path)
    path = tmp_path / "caltrans-culvert-wingwall.spec.yaml"
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["params"].pop("tables_file")     # stepped and warped need steel
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables.steel")]


def test_a_tables_file_that_is_missing_is_a_tables_problem(tmp_path):
    path = _pipe_headwall_spec(tmp_path)
    (tmp_path / "caltrans-pipe-headwall-tables.example.yaml").unlink()
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables_file")]


def test_a_load_spec_failure_not_about_tables_is_the_spec_s(tmp_path):
    path = _pipe_headwall_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["placement"] = {}           # needs project.alignments
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [("schema", "(spec)")]
    assert "placement" in probs[0].message


@pytest.mark.parametrize("bad, match", [
    ({"each": "", "steps": [{"descend": "x"}]}, "unknown step"),
    ({"each": "", "steps": [{"round_up": "x", "keys": "metres"}]}, "keys"),
    ({"each": "", "steps": [{"round_up": "x", "keys": "size"}]}, "keys"),
    ({"each": "", "steps": [{"round_up": "s[].x", "keys": "number"},
                            {"into": "y"}]}, "last step"),
    ({"each": "", "steps": [{"into": "y", "grace": 1}]}, "unknown"),
])
def test_a_badly_defined_selector_is_refused(bad, match):
    with pytest.raises(ValueError, match=match):
        ss.check_selectors_defined([bad])


@pytest.mark.parametrize("family", sorted(ss.declared_families()))
def test_every_shipped_schema_s_selectors_are_well_formed(family):
    ss.check_selectors_defined(ss.selectors(family))


def _tables_file_text(tmp_path, text):
    path = _pipe_headwall_spec(tmp_path)
    (tmp_path / "caltrans-pipe-headwall-tables.example.yaml").write_text(
        text, "utf-8")
    return path


def test_a_tables_file_that_does_not_parse(tmp_path):
    probs = ss.check_spec(_tables_file_text(tmp_path, "headwall: [1, 2"))
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables_file")]


def test_a_tables_file_that_is_not_a_mapping(tmp_path):
    probs = ss.check_spec(_tables_file_text(tmp_path, "[1, 2]"))
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables_file")]
    assert "must be a mapping of tables" in probs[0].message


def test_declared_walks_objects_arrays_and_open_refs():
    sch = ss.family_schema("pipe-headwall")
    assert ss.declared(sch, "headwalls[0].openings[1].dia_ft")
    assert ss.declared(sch, "headwalls[3].form")
    assert not ss.declared(sch, "headwalls[0].colour")
    assert not ss.declared(sch, "skew_deg")
    assert ss.declared(sch, "tables.headwall.3-11.T_ft")   # open object


def test_declared_follows_escaped_refs_branches_and_false():
    root = {"$defs": {"a/b": {"type": "object", "properties": {"x": {}},
                              "additionalProperties": False}}}
    sch = {**root, "type": "object", "additionalProperties": False,
           "properties": {
               "r": {"$ref": "#/$defs/a~1b"},
               "u": {"anyOf": [{"type": "null"},
                               {"properties": {"y": {}}}]},
               "o": {"oneOf": [{"properties": {"z": {}}}]},
               "c": {"additionalProperties": False,
                     "if": {"properties": {"k": {}}},
                     "then": {"properties": {"t": {}}},
                     "else": {"properties": {"e": {}}}},
               "no": False}}
    assert ss.declared(sch, "r.x") and not ss.declared(sch, "r.q")
    assert ss.declared(sch, "u.y") and ss.declared(sch, "o.z")
    assert ss.declared(sch, "c.t") and ss.declared(sch, "c.e")
    assert not ss.declared(sch, "no") and not ss.declared(sch, "no.a")


# --- where: a selector for some items only; into_any: either location ---

_RC = {"each": "s[]", "where": {"pipe.material": {
    "in": ["rc", "rcp", "concrete"], "default": "rc", "norm": "lower"}},
    "steps": [{"into": "schedule"}, {"into": "pipe_dist"}]}


def test_a_where_selects_the_items_a_selector_applies_to():
    params = {"s": [{"pipe": {"material": "metal"}},
                    {"pipe": {"material": " RCP "}},
                    {"pipe": {}}]}
    # metal is not selected; " RCP " normalises (norm: lower) as the
    # build does; a missing material takes the default, rc
    assert _check(_RC, params, {"schedule": {}}) == [
        ("params.tables.schedule.pipe_dist", "no pipe_dist in schedule (T)")]
    assert _check(_RC, {"s": [{"pipe": {"material": "steel"}}]},
                  {"schedule": {}}) == []
    assert _check(_RC, {"s": [{"pipe": {}}]},
                  {"schedule": {"pipe_dist": {}}}) == []


def test_a_where_list_without_a_default_skips_a_missing_value():
    sel = {"each": "s[]", "where": {"type": ["C"]},
           "steps": [{"into": "barrier"}]}
    assert _check(sel, {"s": [{}, {"type": "A"}]}, {}) == []
    assert [p for p, _ in _check(sel, {"s": [{"type": "C"}]}, {})] == [
        "params.tables.barrier"]


def test_a_where_compares_exactly_unless_it_says_norm_lower():
    # exact by default, as culvert_headwall tests typ == "C"
    exact = {"each": "s[]", "where": {"t": ["C"]},
             "steps": [{"into": "x"}]}
    for v in ("c", " C", "C "):
        assert _check(exact, {"s": [{"t": v}]}, {}) == []
    assert len(_check(exact, {"s": [{"t": "C"}]}, {})) == 1
    # norm: lower is str(v).strip().lower() on both sides
    low = {"each": "s[]", "where": {"t": {"in": ["C"], "norm": "lower"}},
           "steps": [{"into": "x"}]}
    for v in ("c", " C", "C "):
        assert len(_check(low, {"s": [{"t": v}]}, {})) == 1
    assert _check(low, {"s": [{"t": "D"}]}, {}) == []
    # a number compares as str(v): 1 is "1"
    assert len(_check({"each": "s[]", "where": {"t": ["1"]},
                       "steps": [{"into": "x"}]}, {"s": [{"t": 1}]}, {})) == 1


def test_into_any_takes_the_first_location_having_the_key():
    sel = {"each": "", "steps": [
        {"into": "d90"},
        {"into_any": ["wingwalls.B.barrier", "barrier"],
         "having": "shape"}]}
    own = {"d90": {"wingwalls": {"B": {"barrier": {"shape": "s"}}}}}
    shared = {"d90": {"wingwalls": {"B": {"barrier": {"h_ft": 3}}},
                      "barrier": {"shape": "s"}}}
    assert _check(sel, {}, own) == [] and _check(sel, {}, shared) == []
    none = {"d90": {"wingwalls": {"B": {"barrier": "optional_case1"}},
                    "barrier": {"shape": ""}}}
    assert _check(sel, {}, none) == [(
        "params.tables.d90.barrier",
        "no shape in d90.wingwalls.B.barrier or d90.barrier (T)")]
    # without having, the first location that exists
    del sel["steps"][1]["having"]
    assert _check(sel, {}, {"d90": {"barrier": {}}}) == []
    assert _check(sel, {}, {"d90": {}}) == [(
        "params.tables.d90.barrier",
        "no d90.wingwalls.B.barrier or d90.barrier (T)")]


@pytest.mark.parametrize("bad, match", [
    ({"each": "", "where": ["x"], "steps": [{"into": "y"}]},
     "where is a mapping"),
    ({"each": "", "where": {"x": "rc"}, "steps": [{"into": "y"}]},
     "where entry 'x'"),
    ({"each": "", "where": {"x": {"in": ["a"], "or": 1}},
      "steps": [{"into": "y"}]}, "where entry 'x'"),
    ({"each": "", "where": {"x": {"default": "a"}},
      "steps": [{"into": "y"}]}, "where entry 'x'"),
    ({"each": "", "where": {"x": {"in": ["a"], "norm": "upper"}},
      "steps": [{"into": "y"}]}, "where entry 'x'"),
    ({"each": "", "steps": [{"into_any": []}]}, "into_any takes"),
    ({"each": "", "steps": [{"into_any": "a"}]}, "into_any takes"),
    ({"each": "", "steps": [{"into_any": ["a"], "having": 1}]},
     "having takes"),
])
def test_a_badly_defined_where_or_into_any_is_refused(bad, match):
    with pytest.raises(ValueError, match=match):
        ss.check_selectors_defined([bad])


@pytest.mark.parametrize("section", ["params", "tables"])
def test_a_section_may_not_carry_its_own_defs(tmp_path, section):
    bad = tmp_path / "demo-box.yaml"
    body = "{type: object, properties: {a: {$defs: {x: {}}}}}"
    other = "params: {type: object}\n" if section == "tables" else ""
    bad.write_text(f"family: demo-box\n{other}{section}: {body}\n", "utf-8")
    with pytest.raises(ValueError, match=r"\$defs"):
        ss._read_schema_file(bad)


def test_a_quoted_box_cover_key_passes_check_spec_and_builds(tmp_path):
    """#138: the build takes a cover row under its key as written, so a
    quoted "10" is a key; 10 beside "10" is one cover twice, refused."""
    from bimforge.author.families.registry import build_from_spec
    for f in ("caltrans-box-culvert.spec.yaml",
              "caltrans-box-culvert.paycodes.yaml",
              "caltrans-box-culvert-tables.example.yaml"):
        shutil.copy(EXAMPLES / f, tmp_path)
    tf = tmp_path / "caltrans-box-culvert-tables.example.yaml"
    tables = yaml.safe_load(tf.read_text("utf-8"))
    n = 0
    for group in ("single", "double"):
        for size in (tables.get(group) or {}).values():
            size["covers"] = {str(k): v for k, v in size["covers"].items()}
            n += len(size["covers"])
    assert n, "no cover keys to quote"
    tf.write_text(yaml.safe_dump(tables), "utf-8")
    assert "'10':" in tf.read_text("utf-8")
    spec = tmp_path / "caltrans-box-culvert.spec.yaml"
    assert ss.failing(ss.check_spec(spec)) == []
    assert build_from_spec(str(spec), check_only=True) == 0
    # one cover twice in every size: check_spec names it, the build refuses
    for group in ("single", "double"):
        for size in (tables.get(group) or {}).values():
            first = next(iter(size["covers"]))
            size["covers"][float(first)] = size["covers"][first]
    tf.write_text(yaml.safe_dump(tables), "utf-8")
    probs = ss.failing(ss.check_spec(spec))
    assert probs and "tabulated twice" in probs[0].message, probs
    with pytest.raises(ValueError, match="tabulated twice"):
        build_from_spec(str(spec), check_only=True)


def _d90_spec(tmp_path, tables_edit):
    """The D90 example copied to tmp_path, its tables file edited."""
    src = Path(str(files("bimforge.author") / "examples"))
    for f in src.glob("caltrans-d90-headwall*"):
        shutil.copy(f, tmp_path)
    tf = tmp_path / "caltrans-d90-headwall-tables.example.yaml"
    tables = yaml.safe_load(tf.read_text("utf-8"))
    tables_edit(tables)
    tf.write_text(yaml.safe_dump(tables, sort_keys=False), "utf-8")
    return tmp_path / "caltrans-d90-headwall.spec.yaml"


def test_a_barrier_needs_its_bars(tmp_path):
    # barrier_rebar reads row["bars"] once a structure asks for the barrier
    def no_bars(t):
        del t["d90"]["barrier"]["bars"]
    probs = ss.check_spec(_d90_spec(tmp_path, no_bars))
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables.d90.barrier")]
    assert "'bars' is a required property" in probs[0].message


def _d90_text(path, old, new):
    text = path.read_text("utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new), "utf-8")


def test_type_c_is_refused_and_a_lower_case_c_is_not_type_c(tmp_path):
    # the build's Type C test is exact (_check_d90's "C" in wing types: D90's
    # Type C is wall_type: C, no wings): a catalog key c and type c wings
    # are a project's own type, built
    def lower_c(t):
        d90 = t["d90"]
        d90["wingwalls"]["c"] = d90["wingwalls"].pop("C")
    path = _d90_spec(tmp_path, lower_c)
    _d90_text(path, "type: A,", "type: c,")
    assert ss.check_spec(path) == []
    _d90_text(path, "type: c,", "type: C,")
    probs = ss.check_spec(path)
    assert probs and {p.path for p in probs} == {
        "params.structures[0].wingwalls[0].type",
        "params.structures[0].wingwalls[1].type"}, probs


@pytest.mark.parametrize("old, new, where", [
    # D90 Note 2: the barrier on a Type B wall in Case 1 only
    ("type: B,", "type: A,", "params.structures[1].wingwalls[0].type"),
    ("loading_case: 1\n      barrier: true",
     "loading_case: 2\n      slope_rise_ft: 2.0\n      barrier: true",
     "params.structures[1].loading_case"),
    # Section B-B: Design "H" = 21'-0" Max
    ("design_h_ft: 6.5\n      length_ft: 10.0\n      skew_deg: 15.0",
     "design_h_ft: 21.5\n      length_ft: 10.0\n      skew_deg: 15.0",
     "params.structures[0].design_h_ft"),
    # the Type A and B elevation: Dia = 5'-0" Min, 15'-0" Max
    ("dia_ft: 5.0, center_ft: 5.0, material: rc",
     "dia_ft: 4.5, center_ft: 5.0, material: rc",
     "params.structures[0].pipe.dia_ft"),
    ("dia_ft: 5.0, center_ft: 5.0, material: rc",
     "dia_ft: 15.5, center_ft: 5.0, material: rc",
     "params.structures[0].pipe.dia_ft"),
    # a wall thickness is 0 or more
    ("dia_ft: 5.0, center_ft: 5.0, material: rc",
     "dia_ft: 5.0, wall_t_ft: -0.25, center_ft: 5.0, material: rc",
     "params.structures[0].pipe.wall_t_ft"),
    # a slope case takes its rise, level ground none
    ("loading_case: 1\n      design_h_ft",
     "loading_case: 3\n      design_h_ft",
     "params.structures[0]"),
    ("loading_case: 1\n      design_h_ft",
     "loading_case: 1\n      slope_rise_ft: 1.0\n      design_h_ft",
     "params.structures[0]"),
    ("loading_case: 1\n      design_h_ft", "design_h_ft",
     "params.structures[0]"),
    # the parapet, 1'-0" Min above FG
    ("loading_case: 1\n      design_h_ft",
     "loading_case: 1\n      parapet_ft: 0.5\n      design_h_ft",
     "params.structures[0].parapet_ft"),
    # the barrier replaces the parapet (Optional Section C-C)
    ("barrier: true", "barrier: true\n      parapet_ft: 1.0",
     "params.structures[1]"),
])
def test_d90_rules_are_in_the_schema(tmp_path, old, new, where):
    path = _d90_spec(tmp_path, lambda t: None)
    assert ss.check_spec(path) == []
    _d90_text(path, old, new)
    probs = ss.failing(ss.check_spec(path))
    assert any(p.path == where for p in probs), probs


def _d90_type_c(tmp_path, change, pipe=None):
    """The D90 example with its inlet made D90's Type C wall on a B3-1B row
    (the B3 pack's), then `change` (and `pipe`) applied to it."""
    def case_2(t):
        from bimforge import caltrans
        t["type_1_case_2"] = caltrans.load_table(
            "b3-retaining-wall")["type_1_case_2"]
    path = _d90_spec(tmp_path, case_2)
    doc = yaml.safe_load(path.read_text("utf-8"))
    s = doc["params"]["structures"][0]
    for k in ("wingwalls", "skew_deg"):
        s.pop(k)
    s.update(wall_type="C", loading_case=2, slope_rise_ft=6.0,
             design_h_ft=3.5, length_ft=12.0,
             pipe={"dia_ft": 5.0, "center_ft": 6.0, "material": "rc"})
    s.update(change)
    s["pipe"].update(pipe or {})
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


def test_a_type_c_wall_passes_the_schema(tmp_path):
    assert ss.check_spec(_d90_type_c(tmp_path, {"cutoff_wall": True})) == []
    # the Type A and B elevation's 15'-0" Max is not Type C's
    assert ss.check_spec(_d90_type_c(
        tmp_path, {"design_h_ft": 10.1, "length_ft": 18.0},
        {"dia_ft": 16.0, "center_ft": 9.0})) == []


@pytest.mark.parametrize("change, pipe, where", [
    # D90 Note 3: B3-1B or B3-1C
    ({"loading_case": 1, "slope_rise_ft": None}, None,
     "params.structures[0].loading_case"),
    ({"wingwalls": [{"type": "A", "side": "left"}]}, None,
     "params.structures[0].wingwalls"),
    ({"barrier": True}, None, "params.structures[0].barrier"),
    ({"parapet_ft": 1.0}, None, "params.structures[0]"),
    # the inside invert 6" over the top of footing, the outside above it
    ({}, {"wall_t_ft": 0.75}, "params.structures[0].pipe.wall_t_ft"),
    # at 6" the outside touches the footing and the notch the panel's bottom
    ({}, {"wall_t_ft": 0.5}, "params.structures[0].pipe.wall_t_ft"),
    # exactly C, or absent
    ({"wall_type": "c"}, None, "params.structures[0].wall_type"),
    # "Dia=60" OR GREATER"
    ({}, {"dia_ft": 4.5}, "params.structures[0].pipe.dia_ft"),
])
def test_type_c_rules_are_in_the_schema(tmp_path, change, pipe, where):
    drop = [k for k, v in change.items() if v is None]
    path = _d90_type_c(tmp_path, {k: v for k, v in change.items()
                                  if v is not None}, pipe)
    if drop:
        doc = yaml.safe_load(path.read_text("utf-8"))
        for k in drop:
            doc["params"]["structures"][0].pop(k)
        path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    probs = ss.failing(ss.check_spec(path))
    assert any(p.path == where for p in probs), probs


def test_the_cutoff_wall_is_the_type_c_walls_in_the_schema(tmp_path):
    path = _d90_spec(tmp_path, lambda t: None)
    _d90_text(path, "design_h_ft: 6.5\n      length_ft: 10.0\n      skew_deg: 15.0",
              "design_h_ft: 6.5\n      cutoff_wall: true\n      length_ft: 10.0\n"
              "      skew_deg: 15.0")
    probs = ss.failing(ss.check_spec(path))
    assert any(p.path == "params.structures[0].cutoff_wall" for p in probs), \
        probs


PIPE_SUPPORTS = EXAMPLES / "pipe-supports.spec.yaml"


def _pipe_supports(tmp_path, edit):
    """The pipe-supports example copied to tmp_path, edited."""
    doc = yaml.safe_load(PIPE_SUPPORTS.read_text("utf-8"))
    edit(doc["params"])
    shutil.copy(PIPE_SUPPORTS.parent / doc["paycodes"], tmp_path)
    path = tmp_path / "x.spec.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path, doc


def test_spec_check_counts_only_an_int_as_an_integer(tmp_path):
    # exception 1: range() refuses 7.0, so spec-check does; the published
    # schema keeps JSON's integer (a value), which 64.0 is
    path, doc = _pipe_supports(
        tmp_path, lambda p: p["validation"].update(arc_segments=64.0))
    probs = ss.check_spec(path)
    assert [p.path for p in probs] == ["params.validation.arc_segments"]
    assert not list(jsonschema.Draft202012Validator(
        ss.spec_schema(["pipe-supports"])).iter_errors(doc))
    assert ss.check_spec(_pipe_supports(tmp_path, lambda p: None)[0]) == []
    v = ss._validator_class()({"type": "integer"})
    assert v.is_valid(7) and not v.is_valid(7.0) and not v.is_valid(True)


def test_an_enum_still_takes_an_integer_written_as_a_float(tmp_path):
    # enum compares values, not types: box cells 1.0 is cells 1
    name = "caltrans-box-culvert"
    doc = yaml.safe_load((EXAMPLES / f"{name}.spec.yaml").read_text("utf-8"))
    for f in (doc["paycodes"], doc["params"]["tables_file"]):
        shutil.copy(EXAMPLES / f, tmp_path)
    doc["params"]["culverts"][0]["cells"] = 1.0
    path = tmp_path / f"{name}.spec.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    assert ss.failing(ss.check_spec(path)) == []


def test_a_missing_contains_item_is_named_by_its_key(tmp_path):
    def drop(p):
        p["assumptions"] = [a for a in p["assumptions"]
                            if a["key"] != "stiffener_x_offset_in"]
    probs = ss.check_spec(_pipe_supports(tmp_path, drop)[0])
    assert [(p.path, p.message) for p in probs] == [
        ("params.assumptions", "no item with key stiffener_x_offset_in "
                               "(the build requires it)")]



def test_a_bare_on_key_is_named_as_yaml_reads_it(tmp_path):
    ex = Path(str(files("bimforge.author") / "examples"))
    for n in ("concrete-barrier-842.spec.yaml",
              "concrete-barrier-842.paycodes.yaml"):
        shutil.copy(ex / n, tmp_path / n)
    path = tmp_path / "concrete-barrier-842.spec.yaml"
    text = path.read_text("utf-8")
    params = ("params:\n"
              "  alignment: {pob: {station: 0.0, northing: 0.0, easting: 0.0},"
              " run: [{kind: tangent, bearing: N 0-0-0 E, length: 400.0}]}\n"
              "  runs:\n"
              "    - name: NB\n"
              "      on: {from_station: 10.0, to_station: 200.0, offset: 5.0,"
              " elevation: 0.0}\n")
    start = text.index("params:")
    path.write_text(text[:start] + params + text[text.index("paycodes:"):],
                    "utf-8")
    assert True in yaml.safe_load(path.read_text("utf-8"))["params"]["runs"][0]
    probs = ss.check_spec(path)
    assert [p for p in probs if p.path == "params.runs[0].true"] == [
        ss.Problem("params.runs[0].true", ss.BOOL_KEY_MESSAGE)]
    # named once: not again as an unexpected property True
    assert not [p for p in probs if "Additional properties" in p.message
                and "True" in p.message], probs


def test_bool_keys_are_found_anywhere():
    checked, probs = ss._checkable({"a": [{"b": {False: 1}}], True: 2})
    assert [p.path for p in probs] == ["a[0].b.false", "true"]
    assert checked == {"a": [{"b": {}}]}


def _demo_with_keys(tmp_path, keys_yaml: str):
    """The demo-box spec with `keys_yaml` (raw YAML lines) added to its
    params, so YAML reads the keys as it reads a user's."""
    path = _demo_spec(tmp_path)
    text = path.read_text("utf-8")
    path.write_text(text.replace("params:\n", "params:\n" + keys_yaml, 1),
                    "utf-8")
    return path


def test_a_bare_on_key_beside_a_misspelt_key_names_each_once(tmp_path):
    path = _demo_with_keys(tmp_path, "  on: 1\n  foo: 1\n")
    assert True in yaml.safe_load(path.read_text("utf-8"))["params"]
    probs = ss.check_spec(path)
    assert ss.Problem("params.true", ss.BOOL_KEY_MESSAGE) in probs
    extra = [p for p in probs if "Additional properties" in p.message]
    assert [p.path for p in extra] == ["params"]
    # the typo is named; the bool key only once, by its own problem
    assert "'foo'" in extra[0].message and "True" not in extra[0].message


def test_a_null_key_is_named_at_its_path(tmp_path):
    path = _demo_with_keys(tmp_path, "  ~: 1\n  foo: 1\n")
    probs = ss.check_spec(path)
    assert [p.path for p in probs if "null" in p.message] == ["params.null"]
    assert not [p for p in probs if "None" in p.message], probs


def test_an_int_key_beside_a_string_key_in_a_closed_mapping(tmp_path):
    probs = ss.check_spec(_demo_with_keys(tmp_path, "  3: 1\n  foo: 1\n"))
    assert [(p.path, p.message) for p in probs] == [
        ("params", "Additional properties are not allowed (3, 'foo' were "
                   "unexpected)")]


def _patterned(monkeypatch):
    """A third-party family whose params schema has patternProperties,
    where jsonschema matches every key as a string."""
    name = _third_party(monkeypatch)
    sys.modules["fake_family_mod"].PARAMS_SCHEMA = {"params": {
        "type": "object", "properties": {"n": {"type": "integer"}},
        "patternProperties": {"^x_": {"type": "number"}},
        "additionalProperties": False}}
    return name


def _as_family(path, name):
    text = path.read_text("utf-8").replace("family: demo-box",
                                           f"family: {name}")
    path.write_text(text, "utf-8")
    return path


@pytest.mark.parametrize("keys", ["  on: 1\n  foo: 1\n",
                                  "  3: 1\n  foo: 1\n"])
def test_non_string_keys_never_crash_a_patterned_schema(tmp_path,
                                                        monkeypatch, keys):
    name = _patterned(monkeypatch)
    path = _as_family(_demo_with_keys(tmp_path, keys), name)
    probs = ss.failing(ss.check_spec(path))
    assert any("'foo'" in p.message for p in probs), probs


def test_non_string_keys_never_crash_spec_check_or_the_build(
        tmp_path, monkeypatch, capsys):
    from bimforge.author.families.registry import build_from_spec
    from bimforge.bim.cli import main
    name = _patterned(monkeypatch)
    path = _as_family(_demo_with_keys(
        tmp_path, "  on: 1\n  3: 1\n  ~: 1\n  foo: 1\n"), name)
    path.write_text(path.read_text("utf-8") + "gate: {schema: error}\n",
                    "utf-8")
    assert main(["spec-check", str(path)]) == 1
    out = capsys.readouterr().out
    assert "schema: params.true:" in out and "schema: params.null:" in out
    # load_spec refuses the bool key itself (#138), before the schema gate:
    # a clean ValueError, an error: line from est-bim build
    with pytest.raises(ValueError, match="params.true: key read as"):
        build_from_spec(str(path), check_only=True)
    assert main(["build", str(path), "--check-only"]) == 1
    assert "params.true: key read as" in capsys.readouterr().err
    # without the bool key the gate runs, and the patterned schema with a
    # number and a null key beside a string one does not crash it
    path.write_text(path.read_text("utf-8").replace("  on: 1\n", ""),
                    "utf-8")
    assert build_from_spec(str(path), check_only=True) == 1
    assert "spec-check: schema: params:" in capsys.readouterr().err


def test_non_string_keys_in_the_tables_never_crash(tmp_path, monkeypatch):
    name = _third_party(monkeypatch)
    sys.modules["fake_family_mod"].PARAMS_SCHEMA = {
        "params": {"type": "object"},
        "tables": {"type": "object", "additionalProperties": {
            "type": "object", "patternProperties": {"^r": {}},
            "additionalProperties": False}}}
    path = _spec_with(tmp_path, family=name, params={"tables_file": "t.yaml"})
    # a bool or null key in a tables_file is named at its merged path,
    # before load_spec (which raises for the bool key, #138) is reached
    (tmp_path / "t.yaml").write_text("a: {r1: 1, 3: 1, on: 1, ~: 1}\n",
                                     "utf-8")
    probs = ss.failing(ss.check_spec(path))
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables.a.true"),
        ("tables", "params.tables.a.null")], probs
    # a number key beside a string one meets the row format, no crash
    (tmp_path / "t.yaml").write_text("a: {r1: 1, 3: 1}\n", "utf-8")
    probs = ss.failing(ss.check_spec(path))
    assert [p.path for p in probs] == ["params.tables.a"], probs
    assert "3" in probs[0].message


def test_a_bool_key_is_the_static_pass_s_not_load_spec_s(tmp_path):
    """load_spec refuses a bool key under params itself (#138); check_spec
    reports it from the static pass and never reaches load_spec."""
    from bimforge.author.families.registry import load_spec
    path = _demo_with_keys(tmp_path, "  on: 1\n")
    with pytest.raises(ValueError, match="params.true: key read as"):
        load_spec(path)
    assert ss.check_spec(path) == [ss.Problem("params.true",
                                              ss.BOOL_KEY_MESSAGE)]


def test_spec_check_and_load_spec_say_a_bool_key_alike(tmp_path):
    from bimforge.author.families.registry import load_spec
    path = _demo_with_keys(tmp_path, "  on: 1\n")
    with pytest.raises(ValueError) as exc:
        load_spec(path)
    assert str(exc.value).endswith(ss.BOOL_KEY_MESSAGE)


def test_the_shipped_spec_schema_json_is_current():
    shipped = Path(str(files("bimforge.author") / "spec.schema.json"))
    assert shipped.is_file(), "run: python scripts/spec_schema.py"
    assert json.loads(shipped.read_text("utf-8")) == ss.spec_schema(), (
        "spec.schema.json is stale: run python scripts/spec_schema.py")


def test_the_spec_schema_is_a_valid_schema():
    jsonschema.Draft202012Validator.check_schema(ss.spec_schema())


def test_the_spec_schema_renders_the_same_every_time():
    # sorted keys, LF endings: byte-stable on Windows and Linux CI
    import importlib.util
    path = (Path(__file__).resolve().parents[3] / "scripts"
            / "spec_schema.py")
    mod_spec = importlib.util.spec_from_file_location(
        "_spec_schema_script", path)
    script = importlib.util.module_from_spec(mod_spec)
    mod_spec.loader.exec_module(script)
    text = script.render()
    assert text == script.render()
    assert "\r" not in text and text.endswith("}\n")


def _nodes(node, key):
    """Every value of `key` anywhere in a schema."""
    if isinstance(node, dict):
        yield from ([node[key]] if key in node else [])
        for v in node.values():
            yield from _nodes(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _nodes(v, key)


def _one_table_d89():
    """pipe-headwall's schema with one selector, D89A's table for every
    headwall (as it was before D89B): the static bound's subject on real
    rows, since the shipped family picks its table by loading case."""
    doc = copy.deepcopy(ss._schema_doc("pipe-headwall"))
    doc["selectors"] = [{"each": "headwalls[]", "steps": [
        {"into": "headwall"}, {"round_up": "design_h_ft",
                               "keys": "feet_inches"}]}]
    return doc


def test_specialise_puts_a_pack_s_rows_in_the_schema():
    from bimforge import caltrans
    tables = caltrans.load_table("d89-pipe-headwall")
    sch = ss._standalone(ss._specialised(
        _one_table_d89(), tables, "caltrans/2025/d89-pipe-headwall"))
    h = (sch["properties"]["headwalls"]["items"]["properties"]
         ["design_h_ft"])
    assert h["maximum"] == pytest.approx(
        max(ss._key_value(k, "feet_inches") for k in tables["headwall"]))
    assert "caltrans/2025/d89-pipe-headwall" in h["description"]
    # the static description is kept, the pack's line added under it
    assert h["description"].startswith(
        ss.family_schema("pipe-headwall")["properties"]["headwalls"]
        ["items"]["properties"]["design_h_ft"]["description"])
    jsonschema.Draft202012Validator.check_schema(sch)
    # a spec's design H past the last row is refused by the schema itself
    v = jsonschema.Draft202012Validator(sch)
    item = {"name": "HW1", "loading_case": 1,
            "design_h_ft": h["maximum"] + 0.1, "length_ft": 10.0}
    assert any(e.validator == "maximum" for e in v.iter_errors(
        {"headwalls": [item]}))


def test_specialise_names_d89s_table_per_loading_case():
    # D89A for Case I, D89B for Cases II and III: a bound per case, so no
    # maximum, a line per table
    sch = ss.specialise("pipe-headwall", ["caltrans/2025/d89-pipe-headwall"])
    h = (sch["properties"]["headwalls"]["items"]["properties"]
         ["design_h_ft"])
    assert "maximum" not in h
    for table in ("headwall >", "headwall_case_2_3 >"):
        assert f"caltrans/2025/d89-pipe-headwall: {table}" in \
            h["description"], table
    jsonschema.Draft202012Validator.check_schema(sch)


def test_specialise_takes_a_ref_without_its_edition():
    sch = ss.specialise("pipe-headwall", "caltrans/d89-pipe-headwall")
    h = (sch["properties"]["headwalls"]["items"]["properties"]
         ["design_h_ft"])
    assert "caltrans/2025/d89-pipe-headwall" in h["description"]


def test_specialise_gives_a_pairwise_bound_no_maximum():
    # the cover step follows a size step picked by span and height
    # together: no single maximum is honest, so a line names the tables
    sch = ss.specialise("box-culvert", ["caltrans/2025/d80-box-culvert"])
    assert list(_nodes(sch, "maximum")) == list(
        _nodes(ss.family_schema("box-culvert"), "maximum"))
    props = sch["properties"]["culverts"]["items"]["properties"]
    for p in ("span_ft", "height_ft", "earth_cover_ft"):
        assert "caltrans/2025/d80-box-culvert" in props[p]["description"], p
        assert "maximum" not in props[p]
    # cells: the enum keeps the values that have a table in the pack
    assert props["cells"]["enum"] == [1, 2]
    jsonschema.Draft202012Validator.check_schema(sch)


def test_specialise_filters_a_group_enum_to_the_tables_a_pack_has(
        monkeypatch):
    from bimforge.author.families import registry
    real = registry._load_tables_pack

    def only_single(name, ref):
        tables = real(name, ref)
        return {"single": tables["single"]}
    monkeypatch.setattr(registry, "_load_tables_pack", only_single)
    sch = ss.specialise("box-culvert", ["caltrans/2025/d80-box-culvert"])
    cells = sch["properties"]["culverts"]["items"]["properties"]["cells"]
    assert cells["enum"] == [1]


def test_specialise_gives_a_grouped_bound_no_maximum():
    # the wall type picks the table, so the H bound is per wall type
    sch = ss.specialise("standard-plan", ["caltrans/2025/b3-retaining-wall"])
    walls = sch["properties"]["walls"]["items"]["properties"]
    h = walls["design_h_segments"]["items"]["properties"]["H_ft"]
    assert "maximum" not in h
    assert "caltrans/2025/b3-retaining-wall" in h["description"]
    assert "type_1_case_1" in h["description"]
    # wall_type is a pattern, matched as the build normalises it: no enum
    assert "enum" not in walls["wall_type"]
    assert "caltrans/2025/b3-retaining-wall" in walls["wall_type"][
        "description"]
    jsonschema.Draft202012Validator.check_schema(sch)


def test_specialise_leaves_a_family_with_no_selectors_unchanged():
    assert not ss.selectors("demo-box")
    assert ss.specialise("demo-box", []) == ss.family_schema("demo-box")


def test_specialise_refuses_an_unknown_family_and_a_missing_pack():
    with pytest.raises(KeyError, match="no-such-family"):
        ss.specialise("no-such-family", [])
    with pytest.raises(ValueError, match="tables_pack"):
        ss.specialise("pipe-headwall", ["caltrans/2025/no-such-table"])
    with pytest.raises(ValueError, match="tables_pack"):
        ss.specialise("pipe-headwall", ["nopack/2025/d89-pipe-headwall"])


def test_specialise_bounds_a_param_by_every_into_only_selector():
    sels = [{"each": "items[]", "steps": [
        {"into": "t"}, {"round_up": "h", "keys": "number", "grace": 0.5,
                        "min": 1}]}]
    doc = {"params": {"type": "object", "properties": {"items": {
        "type": "array", "items": {"type": "object", "properties": {
            "h": {"type": "number", "maximum": 100}}}}}},
        "selectors": sels}
    h = ss._specialised(doc, {"t": {4: {}, 8: {}, "6": {}}}, "pack/t")[
        "properties"]["items"]["items"]["properties"]["h"]
    assert h["maximum"] == 8.5 and h["minimum"] == 1
    # a where: bounds only some items, so it bounds none
    doc["selectors"][0]["where"] = {"kind": ["a"]}
    h = ss._specialised(doc, {"t": {4: {}, 8: {}}}, "pack/t")[
        "properties"]["items"]["items"]["properties"]["h"]
    assert h["maximum"] == 100 and "pack/t" in h["description"]


def test_specialise_refuses_no_pack_for_a_family_with_selectors():
    with pytest.raises(ValueError, match="name a tables pack"):
        ss.specialise("pipe-headwall", [])
    # a family without selectors may still take none
    assert ss.specialise("demo-box", []) == ss.family_schema("demo-box")


def test_specialise_names_the_tables_a_group_picks_among():
    sch = ss.specialise("standard-plan", ["caltrans/2025/b3-retaining-wall"])
    wall_type = sch["properties"]["walls"]["items"]["properties"][
        "wall_type"]
    # one selector per loading case (and Type 6, without the grace)
    for picks in ("type_1_case_1, type_1a_case_1, type_5_case_1",
                  "type_1_case_2, type_1a_case_2, type_5_case_2",
                  "type_1_case_3, type_5_case_3",
                  "type_6a_case_1, type_6b_case_1"):
        assert (f"wall_type picks one of: {picks} >"
                in wall_type["description"]), picks
    assert "(+0.001 grace)" in wall_type["description"]


#: the packs each bounded family is specialised against in the test below.
#: None today: culvert-headwall's and pipe-headwall's selectors are one per
#: loading case, behind a where, so they carry no table bound (D90's design
#: H is its 21 ft, in its schema); the test runs _one_table_d89 instead
_BOUND_PACKS: dict = {}


def _nest(each: str, item: dict) -> dict:
    """params holding `item` as the one item at `each` (`a[].b[]`)."""
    node = item
    for part in reversed([p for p in each.split(".") if p]):
        node = {part[:-2]: [node]} if part.endswith("[]") else {part: node}
    return node


def test_a_specialised_bound_agrees_with_check_spec_to_the_last_float():
    from bimforge.author.families.registry import (_load_tables_pack,
                                                   _merge_tables)
    import math
    # (name, selector, packs, schema doc or None for the shipped one)
    cases = [(name, sel, _BOUND_PACKS[name], None)
             for name in sorted(ss.declared_families()) if name in _BOUND_PACKS
             for sel in ss.selectors(name)]
    one = _one_table_d89()
    cases.append(("one-table d89", one["selectors"][0],
                  ["caltrans/2025/d89-pipe-headwall"], one))
    seen = set()
    for name, sel, refs, doc in cases:
        tables: dict = {}
        for ref in refs:
            _merge_tables(tables, _load_tables_pack("pipe-headwall", ref))
        if ss._bound(sel, tables, "t") is None:
            continue
        seen.add(name)
        param = ss._round_up_names(sel["steps"][-1])[0]
        sch = (ss.specialise(name, refs) if doc is None else
               ss._standalone(ss._specialised(doc, tables, refs[0])))
        node = ss._param_node(ss._param_node(sch, sel["each"]), param)
        top = node["maximum"]
        v = jsonschema.Draft202012Validator(node)
        for x, ok in ((math.nextafter(top, -math.inf), True),
                      (top, True),
                      (math.nextafter(top, math.inf), False)):
            params = _nest(sel["each"], {param: x})
            passes = not ss._check_selector(sel, params, tables, "t")
            assert passes is ok, (name, x)
            assert v.is_valid(x) is ok, (name, x)
    # every bounded selector shipped today, and the one-table D89
    assert seen == set(_BOUND_PACKS) | {"one-table d89"}


def test_build_warns_on_a_schema_problem_and_builds(tmp_path, capsys):
    from bimforge.author.families.registry import build_from_spec
    path = _demo_spec(tmp_path, spacng_ft=20.0)
    assert build_from_spec(str(path), check_only=True) == 0
    assert "spec-check: schema: params:" in capsys.readouterr().err


def test_build_refuses_with_gate_schema_error(tmp_path, capsys):
    from bimforge.author.families.registry import build_from_spec
    path = _demo_spec(tmp_path, spacng_ft=20.0)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["gate"] = {"schema": "error"}
    path.write_text(yaml.safe_dump(doc), "utf-8")
    assert build_from_spec(str(path), check_only=True) == 1
    assert "spec-check: schema: params:" in capsys.readouterr().err


def test_build_with_gate_schema_off_says_nothing(tmp_path, capsys):
    from bimforge.author.families.registry import build_from_spec
    path = _demo_spec(tmp_path, spacng_ft=20.0)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["gate"] = {"schema": "off"}
    path.write_text(yaml.safe_dump(doc), "utf-8")
    assert build_from_spec(str(path), check_only=True) == 0
    assert "schema:" not in capsys.readouterr().err


def test_an_unquoted_off_in_the_gate_reads_as_the_build_reads_it(tmp_path,
                                                                 capsys):
    """YAML 1.1 reads `off` as false: gate.schema and gate.modified take it
    as off (as modified_mode does), gate.unread_params and solid_bodies
    refuse it (as load_spec and configure_solid_bodies do)."""
    from bimforge.author.families.registry import build_from_spec
    path = _demo_spec(tmp_path, spacng_ft=20.0)
    text = path.read_text("utf-8")
    path.write_text(text + "gate: {schema: off, modified: off}\n", "utf-8")
    assert yaml.safe_load(path.read_text("utf-8"))["gate"]["schema"] is False
    assert build_from_spec(str(path), check_only=True) == 0
    assert "schema:" not in capsys.readouterr().err

    clean = _demo_spec(tmp_path)
    base = clean.read_text("utf-8")
    for gate, ok in (("{modified: off}", True), ("{schema: off}", True),
                     ("{modified: }", True), ("{unread_params: }", True),
                     ("{unread_params: off}", False),
                     ("{solid_bodies: off}", False)):
        clean.write_text(base + f"gate: {gate}\n", "utf-8")
        problems = ss.failing(ss.check_spec(clean))
        assert (not problems) is ok, (gate, [p.line() for p in problems])


def test_build_with_an_unknown_gate_schema_mode(tmp_path):
    from bimforge.author.families.registry import build_from_spec
    path = _demo_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["gate"] = {"schema": "loud"}
    path.write_text(yaml.safe_dump(doc), "utf-8")
    with pytest.raises(ValueError, match="gate.schema"):
        build_from_spec(str(path), check_only=True)


def test_a_clean_example_builds_with_no_schema_line(tmp_path, capsys):
    from bimforge.author.families.registry import build_from_spec
    assert build_from_spec(str(_demo_spec(tmp_path)), check_only=True) == 0
    assert "schema:" not in capsys.readouterr().err


def test_a_build_without_jsonschema_notes_it_and_goes_on(tmp_path, capsys,
                                                          monkeypatch):
    from bimforge.author.families.registry import build_from_spec

    def no_jsonschema(*_a, **_k):
        # as spec_schema._require_jsonschema raises it
        raise ImportError("checking a spec needs jsonschema: "
                          "pip install bimforge[schema]", name="jsonschema")
    monkeypatch.setattr(ss, "check_spec", no_jsonschema)
    path = _demo_spec(tmp_path, spacng_ft=20.0)
    assert build_from_spec(str(path), check_only=True) == 0
    err = capsys.readouterr().err
    assert "not checked against its schema" in err
    assert err.count("notice:") == 1


def test_a_family_without_a_schema_builds_with_no_notice(capsys):
    from bimforge.author.families.registry import build_from_spec
    spec = EXAMPLES / "bridge-standard.spec.yaml"
    assert build_from_spec(str(spec), check_only=True) == 0
    err = capsys.readouterr().err
    assert "declares no schema" not in err
    assert "notice:" not in err


# --- the review's important items (W.14) ---------------------------------

@pytest.mark.parametrize("facility, ok", [
    ("bridge", True), ("Road", True), (None, True),
    ({"kind": "bridge", "name": "B1"}, True),
    ({"kind": "Marine", "predefined_type": "x", "name": None}, True),
    ("building", True), ({"kind": "Building"}, True),
    ({"kind": "building", "name": "", "predefined_type": None}, True),
    ({"kind": "building", "name": "B1"}, False),
    ({"kind": "BUILDING", "predefined_type": "x"}, False),
    ("bridges", False), ("bridge\n", False),
    ({"name": "B1"}, False), ({"kind": "bridge", "nme": "B1"}, False),
    ({"kind": None}, False)])
def test_the_facility_takes_what_facility_from_spec_takes(tmp_path,
                                                          facility, ok):
    from bimforge.author.spatial import Facility
    project = {"name": "x",
               "guid_ns": "00000000-0000-0000-0000-000000000001",
               "facility": facility}
    probs = ss.failing(ss.check_spec(_spec_with(tmp_path, project=project)))
    assert (not probs) is ok, [p.line() for p in probs]
    try:
        Facility.from_spec(facility)
        built = True
    except ValueError:
        built = False
    assert built is ok


def test_the_facility_kinds_are_spatial_s():
    from bimforge.author.spatial import FACILITY_KINDS
    fac = ss._top_level()["properties"]["project"]["properties"]["facility"]
    kinds = [b for b in fac["anyOf"] if b.get("type") == "string"]
    assert kinds and kinds[0]["description"].endswith(
        ", ".join(FACILITY_KINDS) + ")")


def _no_jsonschema(*_a, **_k):
    raise ImportError("checking a spec needs jsonschema: "
                      "pip install bimforge[schema]", name="jsonschema")


def test_a_build_with_gate_schema_error_fails_without_jsonschema(
        tmp_path, capsys, monkeypatch):
    from bimforge.author.families.registry import build_from_spec
    monkeypatch.setattr(ss, "check_spec", _no_jsonschema)
    path = _demo_spec(tmp_path)
    path.write_text(path.read_text("utf-8") + "gate: {schema: error}\n",
                    "utf-8")
    assert build_from_spec(str(path), check_only=True) == 1
    err = capsys.readouterr().err
    assert "error:" in err and "jsonschema" in err


def test_an_unrelated_import_error_in_the_check_is_raised(tmp_path,
                                                          monkeypatch):
    from bimforge.author.families.registry import build_from_spec

    def broken(*_a, **_k):
        raise ImportError("no module named other", name="other")
    monkeypatch.setattr(ss, "check_spec", broken)
    with pytest.raises(ImportError, match="other"):
        build_from_spec(str(_demo_spec(tmp_path)), check_only=True)


def test_an_alignments_file_that_is_not_a_mapping_fails(tmp_path):
    path = _approach_slab_spec(tmp_path, lambda a: {"ref": "P"})
    probs = ss.check_spec(_with_alignments(path, "- P\n- Q\n"))
    assert [(p.layer, p.path) for p in probs] == [
        ("schema", "project.alignments")]
    assert "mapping" in probs[0].message


def test_a_tables_file_that_is_a_directory(tmp_path):
    path = _pipe_headwall_spec(tmp_path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    doc["params"]["tables_file"] = "adir"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    (tmp_path / "adir").mkdir()
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables_file")]
    assert "directory" in probs[0].message


def test_a_tables_file_that_is_not_utf8(tmp_path):
    path = _pipe_headwall_spec(tmp_path)
    (tmp_path / "caltrans-pipe-headwall-tables.example.yaml").write_bytes(
        b"headwall: \xff\xfe\n")
    probs = ss.check_spec(path)
    assert [(p.layer, p.path) for p in probs] == [
        ("tables", "params.tables_file")]
    assert "UTF-8" in probs[0].message


@pytest.mark.parametrize("doc, match", [
    ({"params": {}, "tables": 3}, "tables must be"),
    ({"params": {}, "tables": []}, "tables must be"),
    ({"params": {}, "selectors": {}}, "selectors must be"),
    ({"params": {}, "selectors": "x"}, "selectors must be"),
    ({}, "params must be")])
def test_a_params_schema_s_sections_have_their_types(monkeypatch, doc,
                                                     match):
    _third_party(monkeypatch)
    sys.modules["fake_family_mod"].PARAMS_SCHEMA = doc
    with pytest.raises(ValueError, match=match):
        ss._schema_doc("third-party", ())


def test_a_params_schema_may_leave_tables_and_selectors_null(monkeypatch):
    _third_party(monkeypatch)
    sys.modules["fake_family_mod"].PARAMS_SCHEMA = {
        "params": {"type": "object"}, "tables": None, "selectors": None}
    assert ss._schema_doc("third-party", ())["params"] == {"type": "object"}


def test_a_bool_table_key_does_not_read_as_a_number():
    with pytest.raises(ValueError):
        ss._key_value(True, "number")
    sel = {"each": "", "steps": [
        {"into": "covers"}, {"round_up": "c", "keys": "number"}]}
    assert [p for p, _ in _check(sel, {"c": 5}, {"covers": {True: {},
                                                            10: {}}})] == [
        "params.tables.covers.true"]
    sel["steps"][1]["keys_unique"] = True
    assert [p for p, _ in _check(sel, {"c": 5}, {"covers": {False: {},
                                                            10: {}}})] == [
        "params.tables.covers.false"]


def test_a_spec_path_writes_a_list_index_in_brackets_and_a_key_with_a_dot():
    doc = {"covers": {10: {"rows": [{"x": 1}]}}, "on": {True: 1}}
    assert ss._spec_path(["covers", 10, "rows", 0, "x"], doc) == (
        "covers.10.rows[0].x")
    assert ss._spec_path(["on", True], doc) == "on.true"
    # without the instance, an int is a list index (jsonschema's paths)
    assert ss._spec_path(["a", 2, False]) == "a[2].false"


def _box_spec(tmp_path):
    for f in ("caltrans-box-culvert.spec.yaml",
              "caltrans-box-culvert.paycodes.yaml"):
        shutil.copy(EXAMPLES / f, tmp_path)
    path = tmp_path / "caltrans-box-culvert.spec.yaml"
    doc = yaml.safe_load(path.read_text("utf-8"))
    for k in ("tables_pack", "tables"):
        doc["params"].pop(k, None)
    doc["params"]["tables_file"] = "t.yaml"
    path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return path


def test_a_tables_problem_at_a_number_key_is_written_with_a_dot(tmp_path):
    path = _box_spec(tmp_path)
    (tmp_path / "t.yaml").write_text(
        "single:\n  4x4:\n    covers:\n      10: {wall_t_ft: 1}\n", "utf-8")
    probs = ss.failing(ss.check_spec(path))
    assert probs and all(p.path == "params.tables.single.4x4.covers.10"
                         for p in probs), [p.line() for p in probs]


def test_a_negative_earth_cover_is_refused_by_the_static_schema():
    from jsonschema import Draft202012Validator
    cover = ss.family_schema("box-culvert")["properties"]["culverts"][
        "items"]["properties"]["earth_cover_ft"]
    assert cover["minimum"] == 0
    published = json.loads(Path(str(files("bimforge.author")
                                    / "spec.schema.json")).read_text("utf-8"))
    node = published["$defs"]["params/box-culvert"]["properties"][
        "culverts"]["items"]["properties"]["earth_cover_ft"]
    assert node["minimum"] == 0
    assert not Draft202012Validator(cover).is_valid(-5)


@pytest.mark.parametrize("family", ["concrete-barrier-732sw",
                                    "concrete-barrier-842"])
def test_a_barrier_profile_curve_has_every_key_profile_reads(family):
    from jsonschema import Draft202012Validator

    from bimforge.author.alignment import Profile
    prof = ss.family_schema(family)["properties"]["profile"]
    v = Draft202012Validator(ss._standalone(prof))
    curve = {"bvc_station": 0.0, "bvc_elev": 10.0, "evc_station": 100.0,
             "evc_elev": 11.0, "g_in_pct": 1.0, "g_out_pct": 1.0,
             "length_ft": 100.0}
    assert v.is_valid({"curves": [curve]}) and v.is_valid([curve])
    for k in curve:
        part = {x: y for x, y in curve.items() if x != k}
        assert not v.is_valid({"curves": [part]}), k
        assert not v.is_valid([part]), k
    # Profile reads every one of them, at some station
    reads = set()

    class Spy(dict):
        def __getitem__(self, key):
            reads.add(key)
            return dict.__getitem__(self, key)
    two = [Spy(curve), Spy(curve, bvc_station=200.0, evc_station=300.0)]
    for station in (-10.0, 50.0, 150.0, 400.0):
        Profile(two).elev(station)
    assert reads == set(curve)


# --- the review's smaller items (W.14) -----------------------------------

@pytest.mark.parametrize("text", ["[]\n", "false\n", "0\n"])
def test_a_spec_that_is_not_a_mapping_is_named_as_one(tmp_path, text):
    path = tmp_path / "x.spec.yaml"
    path.write_text(text, "utf-8")
    probs = ss.check_spec(path)
    assert [p.path for p in probs] == ["(spec)"], probs
    assert "is not of type 'object'" in probs[0].message


def test_an_empty_spec_is_the_empty_mapping(tmp_path):
    path = tmp_path / "x.spec.yaml"
    path.write_text("", "utf-8")
    assert all("is a required property" in p.message
               for p in ss.check_spec(path))


def test_declared_resolves_a_ref_before_it_reads_a_branch():
    sch = {"$defs": {"closed": {"type": "object",
                                "additionalProperties": False,
                                "properties": {"a": {"type": "number"}}}},
           "type": "object", "additionalProperties": False,
           "properties": {"x": {"type": "object",
                                "additionalProperties": False,
                                "anyOf": [{"$ref": "#/$defs/closed"}]}}}
    # x is closed, and declares a only through its referenced branch
    assert ss.declared(sch, "x.a")
    assert not ss.declared(sch, "x.b")


def test_declared_walks_if_then_else():
    sch = {"type": "object", "additionalProperties": False,
           "properties": {"x": {
               "type": "object", "additionalProperties": False,
               "if": {"required": ["k"]},
               "then": {"$ref": "#/$defs/t"},
               "else": {"properties": {"e": {}},
                        "additionalProperties": False}}},
           "$defs": {"t": {"properties": {"t": {}},
                           "additionalProperties": False}}}
    assert ss.declared(sch, "x.t") and ss.declared(sch, "x.e")
    assert not ss.declared(sch, "x.z")


def test_declared_does_not_open_a_scalar():
    sch = {"type": "object", "additionalProperties": False,
           "properties": {"count": {"type": "integer"},
                          "either": {"type": ["number", "null"]},
                          "any": {}}}
    assert ss.declared(sch, "count")
    assert not ss.declared(sch, "count.anything")
    assert not ss.declared(sch, "either[0]")
    assert ss.declared(sch, "any.anything")


def test_the_shared_alignment_and_profile_refs_are_names():
    from jsonschema import Draft202012Validator
    for name in ("alignment", "profile"):
        v = Draft202012Validator(dict(ss.SHARED_DEFS[name],
                                      **{"$defs": ss.SHARED_DEFS}))
        assert v.is_valid({"ref": "P"}), name
        assert not v.is_valid({"ref": ""}), name
        assert not v.is_valid({"ref": 3}), name
    v = Draft202012Validator(ss.SHARED_DEFS["profile"])
    assert v.is_valid({"curves": []})
    assert not v.is_valid({"curves": {"a": 1}})


def _shipped_schema(name: str) -> dict:
    path = Path(str(files("bimforge.author.families") / "schemas")) / (
        f"{name}.yaml")
    return yaml.safe_load(path.read_text("utf-8"))


def test_the_b3_type_1_rows_are_written_alike_in_both_schemas():
    std = _shipped_schema("standard-plan")["tables"]["properties"]
    chw = _shipped_schema("culvert-headwall")["tables"]["properties"]
    for case in (1, 2, 3):
        assert std[f"type_1_case_{case}"] == chw[f"type_1_case_{case}"], case


def _v(family, section="params"):
    return ss._validator_class()(
        ss._standalone(_shipped_schema(family)[section]))


def test_an_opening_without_a_shape_meets_no_branch():
    item = _shipped_schema("pipe-headwall")["params"]["properties"][
        "headwalls"]["items"]["properties"]["openings"]["items"]
    v = ss._validator_class()(item)
    errs = [e.message for e in v.iter_errors({"center_ft": 1.0})]
    assert errs == ["'shape' is a required property"], errs
    assert v.is_valid({"shape": "circular", "center_ft": 1.0, "dia_ft": 2.0,
                       "center_z_ft": None})


def test_a_pipe_supports_row_without_its_key_meets_no_branch():
    params = _shipped_schema("pipe-supports")["params"]["properties"]
    v = ss._validator_class()(params["assumptions"]["items"])
    assert [e.message for e in v.iter_errors(
        {"value": 1, "reason": "r"})] == ["'key' is a required property"]
    v = ss._validator_class()(params["quantities"]["items"])
    assert [e.message for e in v.iter_errors({"qty": 1})] == [
        "'unit' is a required property"]


def test_a_spillway_cutoff_has_a_depth():
    slab = _shipped_schema("spillway")["params"]
    node = slab
    for k in ("principal", "slab", "cutoffs"):
        node = node["properties"][k]
    depth = node["items"]["properties"]["depth_ft"]
    assert depth["exclusiveMinimum"] == 0


def test_the_d90_haunch_bars_may_be_null_or_empty():
    tables = _shipped_schema("culvert-headwall")["tables"]
    path = [p for p in _paths_to(tables, "haunch")]
    assert path, "no haunch in culvert-headwall's tables"
    haunch = path[0]
    v = ss._validator_class()(haunch)
    for ok in (None, {}, {"cont": None, "dowels": None},
               {"cont": {}, "dowels": {}},
               {"cont": {"size": 5, "count": 2},
                "dowels": {"size": 4, "spacing_in": 12}}):
        assert v.is_valid(ok), ok
    assert not v.is_valid({"dowels": {"size": 4}})
    assert not v.is_valid({"cont": {"size": 5}})


def _paths_to(node, key):
    if isinstance(node, dict):
        if key in node.get("properties", {}):
            yield node["properties"][key]
        for v in node.values():
            yield from _paths_to(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _paths_to(v, key)


@pytest.mark.parametrize("family", ["standard-plan", "culvert-headwall"])
def test_a_batter_is_what_parse_batter_reads(family):
    """#138: parse_batter reads any numeric zero (0, 0.0, "0.00") as no
    batter and refuses a bare non-zero number."""
    from bimforge.author.alignment import parse_batter
    row = _shipped_schema(family)["tables"]["properties"]["type_1_case_1"][
        "properties"]["table"]["additionalProperties"]["properties"]["batter"]
    v = ss._validator_class()(row)
    for ok in (0, 0.0, -0.0, "0", "0.0", "0.00", " 0 ", ".0", "0e3", "NONE",
               "none", "", "0.5:12", "1 : 12"):
        assert v.is_valid(ok), ok
        parse_batter(ok)
    for bad in (1, 0.5, "1", "0.5", "1:0", "x", "1:2:3", True, False):
        assert not v.is_valid(bad), bad
        with pytest.raises((ValueError, ZeroDivisionError)):
            parse_batter(bad)
