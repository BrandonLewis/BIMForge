"""est-bim spec-schema and spec-check (W.14)."""
from __future__ import annotations

import importlib.util
import json
import shutil
from importlib.resources import files
from pathlib import Path

import pytest
import yaml

from bimforge.bim.cli import main

#: spec-check validates with jsonschema; spec-schema, and a spec-check that
#: fails before it validates, do not need it
needs_jsonschema = pytest.mark.skipif(
    importlib.util.find_spec("jsonschema") is None,
    reason="jsonschema is not installed (bimforge[schema])")

EXAMPLES = Path(str(files("bimforge.author") / "examples"))


def test_spec_schema_prints_the_whole_schema(capsys):
    assert main(["spec-schema"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "params/demo-box" in out["$defs"]


def test_spec_schema_for_one_family(capsys):
    assert main(["spec-schema", "--family", "demo-box"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "count" in out["properties"]


def test_spec_schema_for_one_family_with_a_pack(capsys):
    assert main(["spec-schema", "--family", "pipe-headwall", "--tables",
                 "caltrans/2025/d89-pipe-headwall"]) == 0
    out = json.loads(capsys.readouterr().out)
    h = out["properties"]["headwalls"]["items"]["properties"]["design_h_ft"]
    # D89's H is looked up in the loading case's table (D89A Case I, D89B
    # Cases II and III): no one maximum holds every item, so each table is
    # named for the items it checks, and spec-check holds them to it
    lines = h["description"].split("\n")
    for table in ("headwall", "headwall_case_2_3"):
        assert any(f": {table} > the smallest row covering design_h_ft, "
                   f"for items with loading_case as listed" in line
                   for line in lines), table
    assert "maximum" not in h


def test_spec_schema_for_an_undeclared_family(capsys):
    assert main(["spec-schema", "--family", "no-such"]) == 1
    assert "declares no schema" in capsys.readouterr().err


def test_spec_schema_for_an_undeclared_family_with_tables(capsys):
    assert main(["spec-schema", "--family", "no-such", "--tables",
                 "caltrans/2025/d89-pipe-headwall"]) == 1
    assert "declares no schema" in capsys.readouterr().err


def test_spec_schema_tables_needs_a_family(capsys):
    assert main(["spec-schema", "--tables",
                 "caltrans/2025/d89-pipe-headwall"]) == 1
    assert "--tables needs --family" in capsys.readouterr().err


def test_spec_schema_with_a_bad_pack(capsys):
    assert main(["spec-schema", "--family", "pipe-headwall", "--tables",
                 "caltrans/2025/no-such-pack"]) == 1
    assert capsys.readouterr().err.startswith("error:")


@needs_jsonschema
def test_spec_check_clean_and_with_problems(tmp_path, capsys):
    shutil.copy(EXAMPLES / "demo-box.paycodes.yaml", tmp_path)
    doc = yaml.safe_load((EXAMPLES / "demo-box.spec.yaml")
                         .read_text("utf-8"))
    good = tmp_path / "good.spec.yaml"
    good.write_text(yaml.safe_dump(doc), "utf-8")
    assert main(["spec-check", str(good)]) == 0
    assert f"{good}: clean" in capsys.readouterr().out
    doc["params"]["count"] = "two"
    bad = tmp_path / "bad.spec.yaml"
    bad.write_text(yaml.safe_dump(doc), "utf-8")
    assert main(["spec-check", str(bad)]) == 1
    out = capsys.readouterr().out
    assert "schema: params.count:" in out
    assert f"{bad}: 1 problem(s)" in out


@needs_jsonschema
def test_spec_check_a_notice_only_spec_is_clean(capsys):
    # bridge-standard declares no schema yet: a notice, not a failure
    spec = EXAMPLES / "bridge-standard.spec.yaml"
    assert main(["spec-check", str(spec)]) == 0
    out = capsys.readouterr().out
    assert "notice:" in out
    assert f"{spec}: clean" in out


def test_spec_check_an_unreadable_spec(tmp_path, capsys):
    assert main(["spec-check", str(tmp_path / "missing.spec.yaml")]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_spec_check_a_spec_that_is_not_yaml(tmp_path, capsys):
    bad = tmp_path / "bad.spec.yaml"
    bad.write_text("family: [demo-box\nparams: {", "utf-8")
    assert main(["spec-check", str(bad)]) == 2
    assert "cannot read" in capsys.readouterr().err


def test_a_missing_jsonschema_names_the_schema_extra(monkeypatch, capsys):
    from bimforge.author import spec_schema as ss

    def no_jsonschema(*_a, **_k):
        # as spec_schema._require_jsonschema raises it
        raise ImportError("checking a spec needs jsonschema: "
                          "pip install bimforge[schema]", name="jsonschema")
    monkeypatch.setattr(ss, "check_spec", no_jsonschema)
    assert main(["spec-check", "whatever.spec.yaml"]) == 1
    assert ('pip install "bimforge[schema]"  (or "bimforge[all]")'
            in capsys.readouterr().err)


@pytest.mark.parametrize("exc", [ValueError("a family module failed"),
                                 KeyError("a family module failed")])
def test_spec_check_a_family_that_cannot_load(monkeypatch, capsys, exc):
    from bimforge.author import spec_schema as ss

    def fails(*_a, **_k):
        raise exc
    monkeypatch.setattr(ss, "check_spec", fails)
    assert main(["spec-check", "whatever.spec.yaml"]) == 1
    assert (capsys.readouterr().err
            == "error: a family module failed\n")


@needs_jsonschema
def test_spec_check_with_two_families_of_one_name(tmp_path, capsys):
    shutil.copy(EXAMPLES / "demo-box.paycodes.yaml", tmp_path)
    spec = tmp_path / "demo-box.spec.yaml"
    shutil.copy(EXAMPLES / "demo-box.spec.yaml", spec)
    fams = tmp_path / "fams"
    fams.mkdir()
    for n in ("dup_a1", "dup_b1"):
        (fams / f"{n}.py").write_text("FAMILIES = {'side-box': print}\n",
                                      "utf-8")
    text = spec.read_text("utf-8").replace("family: demo-box",
                                           "family: side-box")
    spec.write_text(text, "utf-8")
    assert main(["spec-check", str(spec), "--family-path", str(fams)]) == 1
    err = capsys.readouterr().err
    assert err.startswith("error:") and "declared in both" in err


def test_spec_schema_family_path_needs_a_family(tmp_path, capsys):
    assert main(["spec-schema", "--family-path", str(tmp_path)]) == 1
    assert "--family-path needs --family" in capsys.readouterr().err
