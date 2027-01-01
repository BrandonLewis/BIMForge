"""Contract documents (#239): a project declares what it is built to, and
each element cites the standard plan sheet its family class fixes.

Each test writes a real IFC with emit_ifc (or a spec build) and reads it
back with ifcopenshell. The family classes are the shipped dictionary's:
pipe-guardrail-d90 fixes D90 (2025 Standard Plans D90), concrete-barrier-
836a fixes B11-80 (2025 Standard Plans B11-80), b11-51-post fixes B11-51 by
its DocumentReference alone (it has no Reference), and road-corridor-path-
fence fixes none (its DocumentReference is the Highway Design Manual).
"""
from __future__ import annotations

import contextlib
import io
import json
import uuid
from importlib.resources import files

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
yaml = pytest.importorskip("yaml")

from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.primitives import Prism  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.bim import contract_documents as cd  # noqa: E402
from bimforge.bim import documents  # noqa: E402

STD = "Caltrans 2025 Standard Plans"
RAIL = "pipe-guardrail-d90"           # Pset_RailingCommon.Reference D90
BARRIER = "concrete-barrier-836a"     # Pset_WallCommon.Reference B11-80
POST = "b11-51-post"                  # no Reference; "... Plan B11-51"
FENCE = "road-corridor-path-fence"    # no Reference; HDM Index 1003.4


def _ctx(schema="IFC4X3_ADD2"):
    return ProjectContext(name="Contract Documents Fixture", epsg=2226,
                          base_e=6_594_000.0, base_n=1_943_000.0,
                          base_h=200.0, guid_ns=uuid.UUID(int=239),
                          schema=schema)


IFC = {RAIL: "IfcRailing", BARRIER: "IfcWall", POST: "IfcMember",
       FENCE: "IfcRailing", None: "IfcFooting"}


def _el(name, cls, x=0.0, cites=()):
    p = Prism(name, [(x, 0), (x + 2, 0), (x + 2, 2), (x, 2)], z_bot=0.0,
              z_top=2.0, ifc=IFC[cls])
    return Element.from_geometry(p.name, p, ifc_class=IFC[cls],
                                 family_class=cls,
                                 documents=[dict(c) for c in cites])


def _model(*els, ctx=None):
    m = StructureModel("cited", ctx or _ctx())
    for i, (name, cls, *cites) in enumerate(els):
        m.add(_el(name, cls, 4.0 * i, cites[0] if cites else ()))
    return m


def _emit(tmp_path, model, name="out.ifc"):
    out = tmp_path / name
    emit_ifc(model, str(out))
    return ifcopenshell.open(str(out))


def _cited(f):
    """{element name: [(document, sheet, basis)]} read back."""
    return {
        el.Name: sorted((c["document"], c["identification"], c["basis"])
                        for c in cd.element_citations(el))
        for el in f.by_type("IfcElement")}


PACK = cd.parse({"pack": "caltrans/2025"})


def _cite(model, declared=PACK):
    lines = []
    n = cd.cite(model, declared, log=lines.append)
    return n, lines


# ------------------------------------------------------------------ cite
def test_an_element_cites_the_sheet_its_family_class_fixes(tmp_path):
    m = _model(("rail", RAIL), ("barrier", BARRIER), ("post", POST),
               ("pad", None))
    n, lines = _cite(m)
    assert (n, lines) == (3, [])
    f = _emit(tmp_path, m)
    assert _cited(f) == {
        "rail": [(STD, "D90", f"family class {RAIL}")],
        "barrier": [(STD, "B11-80", f"family class {BARRIER}")],
        # no Reference: the sheet its DocumentReference names
        "post": [(STD, "B11-51", f"family class {POST}")],
        "pad": []}                      # no class: nothing, silently
    (info,) = f.by_type("IfcDocumentInformation")
    assert (info.Identification, info.Name) == (STD, STD)
    rels = {r.RelatingDocument.Identification: r
            for r in f.by_type("IfcRelAssociatesDocument")}
    assert rels["D90"].Name == f"family class {RAIL}"
    assert rels["D90"].Description is None       # the detail stays free
    assert [o.Name for o in rels["D90"].RelatedObjects] == ["rail"]


def test_no_declared_standard_plans_cite_nothing(tmp_path):
    for declared in (cd.parse(None), cd.parse({}),
                     cd.parse({"pack": "caltrans/2025",
                               "standard_plans": None})):
        m = _model(("rail", RAIL))
        assert _cite(m, declared) == (0, [])
        assert m.elements[0].documents == []
    f = _emit(tmp_path, m)
    assert f.by_type("IfcDocumentReference") == ()


def test_another_agencys_plans_cite_nothing_and_say_which(tmp_path):
    """The class names its plan as Caltrans's: a project built to another
    agency's standard plans does not cite it, even where the sheet numbers
    coincide, and the warning names the class and the sheet."""
    other = cd.parse({"standard_plans": {
        "document": "Example County 2024 Standard Plans",
        "family_document": "Example County Standard Plan",
        "sheets": ["D90", "B11-80"]}})
    m = _model(("rail", RAIL), ("rail 2", RAIL), ("barrier", BARRIER))
    n, lines = _cite(m, other)
    assert n == 0 and all(not el.documents for el in m.elements)
    assert lines == [
        f"warning: family class {BARRIER} fixes standard plan sheet B11-80 "
        f"but names its plan as 'Caltrans Standard Plan B11-80', not "
        f"'Example County Standard Plan B11-80': not cited on 1 element(s)",
        f"warning: family class {RAIL} fixes standard plan sheet D90 but "
        f"names its plan as 'Caltrans Standard Plan D90', not 'Example "
        f"County Standard Plan D90': not cited on 2 element(s)"]


def test_a_sheet_the_edition_does_not_list_is_not_cited():
    short = cd.parse({"standard_plans": {
        "document": STD, "family_document": "Caltrans Standard Plan",
        "sheets": ["B11-80"]}})
    m = _model(("rail", RAIL), ("barrier", BARRIER))
    n, lines = _cite(m, short)
    assert n == 1
    assert [el.documents != [] for el in m.elements] == [False, True]
    assert lines == [f"warning: family class {RAIL} fixes standard plan "
                     f"sheet D90 but {STD} has no sheet D90: not cited on "
                     f"1 element(s)"]


def test_a_class_without_a_reference_fixes_the_sheet_it_names():
    """The Reference wins; without one, the DocumentReference names the
    sheet only as "<family_document> S", the agency's own."""
    plan = "Caltrans Standard Plan"
    assert cd.plan_sheets(POST, f"{plan} B11-51", plan) == ["B11-51"]
    assert cd.plan_sheets(RAIL, f"{plan} B11-80", plan) == ["D90"]
    assert cd.plan_sheets(POST, f"{plan} B11-51",
                          "Example County Standard Plan") == []
    assert cd.plan_sheets(FENCE, "Caltrans Highway Design Manual, Index "
                          "1003.4", plan) == []
    assert cd.plan_sheets(POST, f"{plan}s B11-51", plan) == []
    # a class that fixes no sheet cites nothing, silently
    m = _model(("fence", FENCE))
    assert _cite(m) == (0, []) and m.elements[0].documents == []


def test_a_named_sheet_the_edition_does_not_list_is_not_cited():
    short = cd.parse({"standard_plans": {
        "document": STD, "family_document": "Caltrans Standard Plan",
        "sheets": ["D90"]}})
    m = _model(("post", POST), ("post 2", POST))
    assert _cite(m, short) == (0, [
        f"warning: family class {POST} fixes standard plan sheet B11-51 but "
        f"{STD} has no sheet B11-51: not cited on 2 element(s)"])


def test_only_a_common_sets_reference_is_a_sheet(monkeypatch):
    """The sheet is the class's Pset_*Common.Reference: a Reference in
    another set is not read as one (no shipped class has one; this holds
    the rule for the next)."""
    from bimforge.author import family_dictionary as fd
    real = fd.reference_psets
    monkeypatch.setattr(fd, "reference_psets", lambda code: (
        {"BIMForge_Notes": {"Reference": "D90"}} if code == POST
        else real(code)))
    assert cd.class_sheets(POST) == []
    assert cd.class_sheets(RAIL) == ["D90"]


def test_a_citation_the_element_has_is_not_repeated():
    m = _model(("rail", RAIL))
    assert _cite(m)[0] == 1
    assert _cite(m)[0] == 0
    assert len(m.elements[0].documents) == 1


# ------------------------------------------------------------- stable ids
def test_the_basis_is_part_of_the_association_key(tmp_path):
    ctx = _ctx()
    m = _model(("rail", RAIL), ctx=ctx)
    _cite(m)
    f = _emit(tmp_path, m)
    (rel,) = f.by_type("IfcRelAssociatesDocument")
    key = (f"rel/IfcRelAssociatesDocument/IfcDocumentInformation:{STD}/D90"
           f"/basis:family class {RAIL}")
    assert rel.GlobalId == ctx.guid(key)
    # stable_ids keys the written association the same way
    from bimforge.bim.stable_ids import _rel_key
    assert _rel_key(rel) == key == documents.rel_key(
        rel.RelatingDocument, None, f"family class {RAIL}")


def test_a_rule_citation_keeps_its_238_globalid(tmp_path):
    """A citation with no basis (a spec's documents: rule, #238) of the very
    sheet the build also cites is its own association, under #238's key
    exactly; the automatic one sits beside it."""
    ctx = _ctx()
    m = _model(("rail", RAIL, [{"document": STD, "identification": "D90"}]),
               ctx=ctx)
    _cite(m)
    f = _emit(tmp_path, m)
    rels = {r.Name: r for r in f.by_type("IfcRelAssociatesDocument")}
    assert set(rels) == {None, f"family class {RAIL}"}
    assert rels[None].GlobalId == ctx.guid(
        f"rel/IfcRelAssociatesDocument/IfcDocumentInformation:{STD}/D90")
    assert rels[None].RelatingDocument == rels[
        f"family class {RAIL}"].RelatingDocument
    from bimforge.bim.stable_ids import _rel_key
    assert _rel_key(rels[None]) == (
        f"rel/IfcRelAssociatesDocument/IfcDocumentInformation:{STD}/D90")


def test_citing_moves_no_other_globalid_and_a_rebuild_repeats(tmp_path):
    def build(cite):
        m = _model(("rail", RAIL), ("barrier", BARRIER), ("post", POST))
        if cite:
            _cite(m)
        return m
    plain = _emit(tmp_path, build(False), "plain.ifc")
    cited = _emit(tmp_path, build(True), "cited.ifc")
    again = _emit(tmp_path, build(True), "again.ifc")

    def roots(f):
        return {(e.is_a(), e.GlobalId) for e in f.by_type("IfcRoot")}
    assert roots(plain) < roots(cited)
    assert roots(cited) == roots(again)


# ------------------------------------------------------------------ schema
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_citations_pass_the_schema_and_its_rules(tmp_path, schema):
    from bimforge.author.gate import schema_issues
    m = _model(("rail", RAIL), ("barrier", BARRIER), ctx=_ctx(schema))
    _cite(m)
    f = _emit(tmp_path, m)
    assert len(f.by_type("IfcRelAssociatesDocument")) == 2
    assert schema_issues(f, rules=True) == []


# ---------------------------------------------------------- declaration
def test_the_pack_resolves_and_stands_alone():
    plans = PACK["standard_plans"]
    assert plans["document"] == STD
    assert plans["family_document"] == "Caltrans Standard Plan"
    assert {"D90", "B11-80", "D80", "D81", "B3-1A"} <= plans["sheets"]
    assert PACK["standard_specifications"] == {
        "document": "Caltrans 2025 Standard Specifications"}
    assert (PACK["special_provisions"], PACK["plans"]) == (None, None)


def test_an_agency_pack_is_a_file(tmp_path):
    """A new agency is data: a pack file by path, no code."""
    (tmp_path / "packs").mkdir()
    (tmp_path / "packs" / "county.yaml").write_text(yaml.safe_dump({
        "agency": "Example County", "edition": "2024",
        "standard_plans": {"document": "Example County 2024 Standard Plans",
                           "family_document": "Caltrans Standard Plan",
                           "sheets": ["D90"]}}), "utf-8")
    declared = cd.parse({"pack": "packs/county.yaml",
                         "plans": {"document": "Contract plans"}},
                        base=tmp_path)
    assert declared["standard_specifications"] is None
    assert declared["plans"] == {"document": "Contract plans"}
    m = _model(("rail", RAIL))
    assert _cite(m, declared) == (1, [])
    assert m.elements[0].documents[0]["document"] == (
        "Example County 2024 Standard Plans")


@pytest.mark.parametrize("block, why", [
    ({"pack": "caltrans"}, "<agency>/<edition>"),
    ({"pack": "nowhere/2025"}, "<agency>/<edition>"),
    ({"pack": "caltrans/1999"}, "no 1999"),
    ({"standard_plan": "caltrans/2025"}, "unknown keys"),
    ({"plans": "Contract plans"}, "document"),
    ({"standard_plans": {"document": STD, "sheets": ["D90"]}},
     "family_document"),
    ({"standard_plans": {"document": STD, "family_document": "x",
                         "sheets": []}}, "sheets"),
    ("caltrans/2025", "mapping"),
])
def test_a_declaration_is_checked(block, why):
    with pytest.raises(ValueError, match=why):
        cd.parse(block)


def test_a_malformed_pack_file_says_which(tmp_path):
    (tmp_path / "bad.yaml").write_text("standard_plans: [", "utf-8")
    with pytest.raises(ValueError, match=r"contract_documents\.pack: pack "
                                         r"'bad\.yaml'"):
        cd.parse({"pack": "bad.yaml"}, base=tmp_path)


def test_a_spec_rule_cannot_give_a_basis():
    with pytest.raises(ValueError, match="basis"):
        documents.parse_rules([{"match": ".", "document": STD,
                                "identification": "D90",
                                "basis": "family class x"}])


# ------------------------------------------------------------------- spec
EXAMPLE = "caltrans-d90-headwall-type-c"


def _example(tmp_path, block="as shipped"):
    ex = files("bimforge.author") / "examples"
    for entry in ex.iterdir():
        if entry.name.startswith("caltrans-d90-headwall") and \
                entry.name.endswith(".yaml"):
            (tmp_path / entry.name).write_text(entry.read_text("utf-8"),
                                               "utf-8")
    spec = tmp_path / f"{EXAMPLE}.spec.yaml"
    doc = yaml.safe_load(spec.read_text("utf-8"))
    if block != "as shipped":
        if block is None:
            doc.pop("contract_documents", None)
        else:
            doc["contract_documents"] = block
    spec.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return spec, tmp_path / doc["outputs"]["ifc"]


def _build(spec):
    from bimforge.author.families.registry import build_from_spec
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert build_from_spec(str(spec)) == 0
    return err.getvalue()


@pytest.fixture(scope="module")
def shipped(tmp_path_factory):
    spec, ifc = _example(tmp_path_factory.mktemp("shipped"))
    log = _build(spec)
    return ifcopenshell.open(str(ifc)), ifc, log


def test_the_shipped_example_cites_its_standard_plans(shipped):
    f, _, log = shipped
    assert "warning: family class" not in log
    rows = cd.citations(f)
    by_basis = {}
    for r in rows:
        by_basis.setdefault(r["basis"], set()).add(r["identification"])
    # the D90 Type C wall, its footing and cutoff cite D90; the bars,
    # whose class fixes no sheet, cite nothing
    assert by_basis == {
        "family class culvert-headwall-d90-type-c": {"D90"},
        "family class culvert-headwall-d90-type-c-footing": {"D90"},
        "family class culvert-headwall-d90-type-c-cutoff": {"D90"}}
    assert all(r["document"] == STD for r in rows)
    bars = [e for e in f.by_type("IfcReinforcingBar")]
    assert bars and not any(cd.element_citations(b) for b in bars)


def test_the_example_without_the_block_cites_nothing(tmp_path):
    spec, ifc = _example(tmp_path, None)
    _build(spec)
    assert cd.citations(ifcopenshell.open(str(ifc))) == []


def test_a_spec_declaration_is_checked_when_the_spec_loads(tmp_path):
    from bimforge.author.families.registry import load_spec
    spec, _ = _example(tmp_path, {"pack": "caltrans/1999"})
    with pytest.raises(ValueError, match="contract_documents.*1999"):
        load_spec(str(spec))


def test_the_spec_schema_takes_a_contract_documents_block(tmp_path):
    from bimforge.author.spec_schema import check_spec
    (tmp_path / "good").mkdir()
    good, _ = _example(tmp_path / "good", {
        "pack": "caltrans/2025", "plans": {"document": "Contract plans"},
        "special_provisions": {"document": "Special Provisions"}})
    assert [p for p in check_spec(good) if p.layer != "notice"] == []
    (tmp_path / "bad").mkdir()
    bad, _ = _example(tmp_path / "bad", {"pack": "caltrans/2025",
                                         "sheets": ["D90"]})
    assert [p for p in check_spec(bad) if p.layer != "notice"]


# ---------------------------------------------------------------- report
def test_the_citations_report_reads_the_model(shipped, tmp_path, capsys):
    from bimforge.bim.cli import main
    f, ifc, _ = shipped
    out = tmp_path / "citations.json"
    assert main(["citations", "--ifc", str(ifc), "--json", str(out)]) == 0
    rows = json.loads(out.read_text("utf-8"))
    assert rows == cd.citations(f)
    wall = next(r for r in rows
                if r["basis"] == "family class culvert-headwall-d90-type-c")
    assert wall["global_id"] == next(
        e.GlobalId for e in f.by_type("IfcElement")
        if e.Name == wall["element"])
    text = capsys.readouterr().out
    assert (f"{wall['element']} ({wall['global_id']}): {STD} D90 "
            f"[family class culvert-headwall-d90-type-c]") in text
    assert f"{len(rows)} citation(s) on {len(rows)} element(s)" in text


def test_the_report_reads_every_product_and_names_no_basis_it_lacks(
        shipped, tmp_path, capsys):
    """An alignment cites the file it was read from (add_alignment), with
    no basis: the report lists it, and does not say the spec cited it."""
    from bimforge.bim.cli import main
    f = ifcopenshell.open(str(shipped[1]))       # a copy: the fixture's stays
    al = f.create_entity("IfcAlignment", GlobalId=ifcopenshell.guid.new(),
                         Name="Route A")
    documents.write(f, [(al, {"document": "route.xml",
                              "location": "route.xml"})],
                    lambda key: ifcopenshell.guid.new())
    ifc = tmp_path / "aligned.ifc"
    f.write(str(ifc))
    rows = cd.citations(ifcopenshell.open(str(ifc)))
    assert [r for r in rows if r["global_id"] == al.GlobalId] == [{
        "element": "Route A", "global_id": al.GlobalId,
        "ifc_class": "IfcAlignment", "document": "route.xml",
        "identification": "route.xml", "detail": None, "basis": None}]
    assert main(["citations", "--ifc", str(ifc)]) == 0
    text = capsys.readouterr().out
    assert (f"Route A ({al.GlobalId}): route.xml route.xml "
            f"[basis not recorded]") in text
    assert "cited by the spec" not in text


def test_the_takeoff_carries_each_elements_citations(shipped):
    from bimforge.bim.ifc_takeoff import build_takeoff
    f, ifc, _ = shipped
    takeoff, _ = build_takeoff(str(ifc), {})
    entries = {e["global_id"]: e for row in takeoff["rows"]
               for e in row["elements"]}
    for el in f.by_type("IfcElement"):
        if el.GlobalId not in entries:
            continue
        got = entries[el.GlobalId].get("citations")
        assert got == (cd.element_citations(el) or None)
    assert any(e.get("citations") for e in entries.values())
