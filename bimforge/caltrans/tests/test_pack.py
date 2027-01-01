"""The Caltrans pack: its tables ship in the package, a spec names one with
`tables_pack`, and a build from the pack is the build from the same rows in a
file."""
from __future__ import annotations

from importlib.resources import files

import pytest

yaml = pytest.importorskip("yaml")

from bimforge import caltrans  # noqa: E402

# example spec -> the packaged table holding the rows its example file carries.
# The B3 and D84 example files hold illustrative rows, so they are not here.
EXAMPLES = {
    "caltrans-box-culvert": "d80-box-culvert",
    "caltrans-pipe-headwall": "d89-pipe-headwall",
}


def test_every_declared_table_ships_and_parses():
    for edition, tables in caltrans.EDITIONS.items():
        shipped = {p.name for p in caltrans.tables_dir(edition).iterdir()}
        assert shipped == set(tables.values())          # none undeclared
        for name in caltrans.table_names(edition):
            assert isinstance(caltrans.load_table(name, edition), dict)
    assert caltrans.EDITION in caltrans.EDITIONS


def test_a_load_is_a_fresh_mapping():
    a = caltrans.load_table("d89-pipe-headwall")
    a.clear()
    assert caltrans.load_table("d89-pipe-headwall")


def test_an_unknown_table_or_edition_names_what_exists():
    with pytest.raises(KeyError, match="d89-pipe-headwall"):
        caltrans.table_path("d99")
    with pytest.raises(KeyError, match="2025"):
        caltrans.load_table("d89-pipe-headwall", "1999")


def _spec(tmp_path, params: str):
    (tmp_path / "pc.yaml").write_text(
        "rules: [{match: x, group: g}]\n"
        "groups: {g: {measure: GrossVolume}}\n"
        "codes: {C: {group: g, measure: GrossVolume, unit: CY}}\n",
        encoding="utf-8")
    (tmp_path / "s.yaml").write_text(
        "family: standard-plan\n"
        f"params: {params}\n"
        "paycodes: ./pc.yaml\n"
        "outputs: {dxf: out.dxf}\n"
        "project: {name: n, epsg: 2226, base: [0,0,0], guid_ns: x}\n",
        encoding="utf-8")
    return tmp_path / "s.yaml"


@pytest.mark.parametrize("ref", ["caltrans/2025/d89-pipe-headwall",
                                 "caltrans/d89-pipe-headwall"])
def test_a_spec_names_a_packaged_table(tmp_path, ref):
    from bimforge.author.families.registry import load_spec
    spec = load_spec(_spec(tmp_path, f"{{tables_pack: {ref}, walls: []}}"))
    assert spec["params"]["tables"] == caltrans.load_table("d89-pipe-headwall")
    assert "tables_pack" not in spec["params"]


@pytest.mark.parametrize("params, message", [
    ("{tables_pack: caltrans/2025/d99, walls: []}", "d89-pipe-headwall"),
    ("{tables_pack: caltrans/1999/d89-pipe-headwall, walls: []}", "edition"),
    ("{tables_pack: nowhere/x, walls: []}", "packs: caltrans"),
    ("{tables_pack: caltrans, walls: []}", "<pack>/<table>"),
    ("{tables_pack: [caltrans/d89-pipe-headwall, caltrans/d99], walls: []}",
     "d99"),
])
def test_a_bad_reference_is_refused_by_spec_name(tmp_path, params, message):
    from bimforge.author.families.registry import load_spec
    with pytest.raises(ValueError, match=message) as err:
        load_spec(_spec(tmp_path, params))
    assert "s.yaml" in str(err.value)


def test_the_projects_file_merges_over_the_packaged_tables(tmp_path):
    from bimforge.author.families.registry import load_spec
    (tmp_path / "t.yaml").write_text(
        "d90: {schedule: {footing: {size: 5}}, pipe: {mine: 1}}\n", "utf-8")
    spec = load_spec(_spec(tmp_path, (
        "{tables_pack: [caltrans/d90-headwall, caltrans/b3-retaining-wall], "
        "tables_file: ./t.yaml, walls: []}")))
    tables = spec["params"]["tables"]
    d90, b3 = (caltrans.load_table(n) for n in ("d90-headwall",
                                                "b3-retaining-wall"))
    assert tables["d90"]["schedule"] == {"footing": {"size": 5}}
    assert tables["d90"]["pipe"] == {**d90["d90"]["pipe"], "mine": 1}
    assert tables["d90"]["wingwall_types"] == d90["d90"]["wingwall_types"]
    assert tables["type_1_case_1"] == b3["type_1_case_1"]
    # the merge wrote into this spec's tables, not into the pack's
    assert "mine" not in caltrans.load_table("d90-headwall")["d90"]["pipe"]


def test_a_d90_headwall_builds_from_the_pack_and_its_own_schedule(tmp_path):
    """D90 fixes little: the wall section comes from B3 and the Engineer
    varies the wingwalls and bars, so a project names two packaged tables and
    supplies the rest."""
    pytest.importorskip("ifcopenshell")
    from bimforge.author.families.registry import build_from_spec
    examples = files("bimforge.author") / "examples"
    for entry in examples.iterdir():
        if entry.name.endswith(".yaml"):
            (tmp_path / entry.name).write_text(entry.read_text("utf-8"), "utf-8")
    path = tmp_path / "caltrans-d90-headwall.spec.yaml"
    spec = yaml.safe_load(path.read_text("utf-8"))
    example = yaml.safe_load(
        (tmp_path / spec["params"]["tables_file"]).read_text("utf-8"))
    (tmp_path / "mine.yaml").write_text(yaml.safe_dump({"d90": {
        k: example["d90"][k] for k in ("schedule", "wingwalls")}}), "utf-8")
    spec["params"]["tables_file"] = "./mine.yaml"
    spec["params"]["tables_pack"] = ["caltrans/2025/d90-headwall",
                                     "caltrans/2025/b3-retaining-wall"]
    path.write_text(yaml.safe_dump(spec, sort_keys=False), "utf-8")
    assert build_from_spec(str(path)) == 0
    assert (tmp_path / spec["outputs"]["ifc"]).stat().st_size


@pytest.mark.parametrize("example, table", sorted(EXAMPLES.items()))
def test_a_build_from_the_pack_is_the_build_from_the_example_rows(
        tmp_path, example, table):
    """The example table files carry real rows, so swapping one for the
    packaged table must not move a byte of the model. Only its BuildId
    moves: the source is another (M.6)."""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    from bimforge.author.families.registry import build_from_spec
    from bimforge.bim import model_identity
    examples = files("bimforge.author") / "examples"
    built = {}
    for how in ("file", "pack"):
        d = tmp_path / how
        d.mkdir()
        for entry in examples.iterdir():
            if entry.name.endswith(".yaml"):
                (d / entry.name).write_text(entry.read_text("utf-8"), "utf-8")
        path = d / f"{example}.spec.yaml"
        spec = yaml.safe_load(path.read_text("utf-8"))
        assert spec["params"]["tables_file"]
        if how == "pack":
            del spec["params"]["tables_file"]
            spec["params"]["tables_pack"] = f"caltrans/2025/{table}"
            path.write_text(yaml.safe_dump(spec, sort_keys=False), "utf-8")
        assert build_from_spec(str(path)) == 0
        out = d / spec["outputs"]["ifc"]
        bid = model_identity.read(ifcopenshell.open(str(out)))["BuildId"]
        built[how] = out.read_bytes().replace(bid.encode(), b"<BuildId>")
    assert built["file"] == built["pack"]


def test_a_project_file_over_the_default_pack_is_diffed(tmp_path):
    from bimforge.author.families.registry import load_spec
    from bimforge.author.modified import Difference
    pack = caltrans.load_table("b3-retaining-wall")
    (tmp_path / "full.yaml").write_text(yaml.safe_dump(
        {**pack, "type_1_case_1": {**pack["type_1_case_1"], "table": {
            **pack["type_1_case_1"]["table"],
            8: {**pack["type_1_case_1"]["table"][8], "W_ft": 7.0}}}}), "utf-8")
    spec = load_spec(_spec(tmp_path, "{tables_file: ./full.yaml, walls: []}"))
    assert spec["_tables_standard"] == "caltrans/2025/b3-retaining-wall"
    assert spec["_tables_differences"] == [Difference(
        ("type_1_case_1", "table", 8, "W_ft"),
        pack["type_1_case_1"]["table"][8]["W_ft"], 7.0)]


def test_a_named_pack_is_the_standard(tmp_path):
    from bimforge.author.families.registry import load_spec
    (tmp_path / "t.yaml").write_text(
        "type_1_case_1: {table: {8: {W_ft: 7.0}}}\n", "utf-8")
    spec = load_spec(_spec(tmp_path, (
        "{tables_pack: caltrans/b3-retaining-wall, tables_file: ./t.yaml, "
        "walls: []}")))
    assert [d.path for d in spec["_tables_differences"]] == [
        ("type_1_case_1", "table", 8, "W_ft")]
    # the baseline was copied: the pack's own row is untouched
    assert caltrans.load_table("b3-retaining-wall")["type_1_case_1"][
        "table"][8]["W_ft"] != 7.0


def test_the_pack_alone_differs_in_nothing(tmp_path):
    from bimforge.author.families.registry import load_spec
    spec = load_spec(_spec(tmp_path,
                           "{tables_pack: caltrans/b3-retaining-wall, walls: []}"))
    assert spec["_tables_differences"] == []


def test_gate_modified_must_be_a_mode(tmp_path):
    from bimforge.author.families.registry import load_spec
    path = _spec(tmp_path, "{tables_pack: caltrans/b3-retaining-wall, walls: []}")
    text = path.read_text("utf-8") + "gate: {modified: loud}\n"
    path.write_text(text, "utf-8")
    with pytest.raises(ValueError, match="gate.modified"):
        load_spec(path)


def test_tables_a_family_does_not_check_are_said_once(tmp_path, capsys):
    """A D85 Type E wingwall's tables feed only its bars, which are not
    typed, so its concrete reads no table it can name (M.9): a project's
    added values are summarised, and the build says their routes are not
    kept."""
    from bimforge.author.families.registry import build_from_spec
    examples = files("bimforge.author") / "examples"
    for entry in examples.iterdir():
        if entry.name.endswith(".yaml"):
            (tmp_path / entry.name).write_text(entry.read_text("utf-8"), "utf-8")
    path = tmp_path / "caltrans-culvert-wingwall.spec.yaml"
    spec = yaml.safe_load(path.read_text("utf-8"))
    tf = tmp_path / spec["params"]["tables_file"]
    rows = yaml.safe_load(tf.read_text("utf-8"))
    row = rows["steel"]["type_e"]["8"]
    row.update(note_a_ft=1.0, note_b_ft=2.0)
    tf.write_text(yaml.safe_dump(rows), "utf-8")
    spec["params"]["tables_pack"] = "caltrans/2025/d84-wingwall"
    # the example's Type E wall alone (its straight wall reads B3-1A)
    spec["params"]["wingwalls"] = [w for w in spec["params"]["wingwalls"]
                                   if w["name"] == "WWE"]
    spec.pop("gate", None)
    spec["spatial_parts"] = [r for r in spec["spatial_parts"]
                             if r["match"] == "^WWE "]
    path.write_text(yaml.safe_dump(spec, sort_keys=False), "utf-8")
    build_from_spec(str(path), check_only=True)
    err = capsys.readouterr().err
    assert ("tables: 2 values added that the standard does not have "
            "(caltrans/2025/d84-wingwall)") in err
    assert "note_a_ft" not in err
    assert err.count("warning: tables differ from "
                     "caltrans/2025/d84-wingwall but family "
                     "culvert-wingwall does not say which values its "
                     "elements read; their routes are not recorded") == 1

# ------------------------------------------------------ contract documents
def _dictionary_sheets(edition: str) -> set:
    """Every sheet the edition's dictionary names, from its classes'
    DocumentReference lists ("Caltrans 2025 Standard Plans D90, B3-1A")."""
    import json
    import re
    d = json.loads((files("bimforge.caltrans") / "dictionary"
                    / f"caltrans-{edition}.bsdd.json").read_text("utf-8"))
    head = re.compile(rf"^Caltrans {edition} Standard Plans (.+)$")
    out = set()
    for c in d["Classes"]:
        m = head.match(c.get("DocumentReference") or "")
        assert m, c["Code"]
        out |= {s.strip() for s in m.group(1).split(",")}
    return out


def test_the_contract_documents_pack_lists_the_editions_sheets():
    """The pack's sheet list stands alone (an agency may have no
    dictionary), and is held to the dictionary's here."""
    pack = yaml.safe_load((files("bimforge.caltrans") / "contract_documents"
                           / "2025.yaml").read_text("utf-8"))
    assert (pack["agency"], pack["edition"]) == ("Caltrans", "2025")
    sheets = pack["standard_plans"]["sheets"]
    assert all(isinstance(s, str) for s in sheets)      # none read as a number
    assert len(sheets) == len(set(sheets))
    assert set(sheets) == _dictionary_sheets("2025")
