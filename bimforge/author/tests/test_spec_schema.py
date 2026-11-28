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
