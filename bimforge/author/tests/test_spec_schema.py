"""The spec's published schema (W.14): bimforge.author.spec_schema."""
from __future__ import annotations

import pytest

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
