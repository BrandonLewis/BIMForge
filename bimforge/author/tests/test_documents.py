"""Document references (#208): the sheets, standard plans, specs and source
files an element cites, written as IfcDocumentReference.

Each test writes a real IFC with emit_ifc (or federate, or a spec build)
and reads it back with ifcopenshell.
"""
from __future__ import annotations

import uuid
from importlib.resources import files

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
yaml = pytest.importorskip("yaml")

from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.primitives import Prism  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.bim import documents  # noqa: E402

PLANS = "Contract plans"
STD = "2025 Standard Plans"
SHEET_24 = {"document": PLANS, "identification": "24", "description": "E-1"}


def _ctx(schema="IFC4X3_ADD2"):
    return ProjectContext(name="Documents Fixture", epsg=2226,
                          base_e=6_594_000.0, base_n=1_943_000.0,
                          base_h=200.0, guid_ns=uuid.UUID(int=208),
                          schema=schema)


def _block(name, x=0.0, cites=()):
    p = Prism(name, [(x, 0), (x + 2, 0), (x + 2, 2), (x, 2)], z_bot=0.0,
              z_top=2.0, ifc="IfcFooting")
    return Element.from_geometry(p.name, p, ifc_class="IfcFooting",
                                 documents=[dict(c) for c in cites])


def _model(ctx=None, **cites):
    m = StructureModel("blocks", ctx or _ctx())
    for i, (name, c) in enumerate(cites.items()):
        m.add(_block(name, 4.0 * i, c))
    return m


def _emit(tmp_path, model, name="out.ifc"):
    out = tmp_path / name
    emit_ifc(model, str(out))
    return ifcopenshell.open(str(out))


def _rels(f, product):
    return [a for a in product.HasAssociations or ()
            if a.is_a("IfcRelAssociatesDocument")]


def _product(f, name):
    (p,) = [e for e in f.by_type("IfcElement") if e.Name == name]
    return p


# ---------------------------------------------------------------- sharing
def test_two_elements_citing_one_sheet_share_one_reference(tmp_path):
    f = _emit(tmp_path, _model(
        A=[SHEET_24], B=[SHEET_24, {"document": STD,
                                    "identification": "D90"}]))
    infos = sorted(f.by_type("IfcDocumentInformation"),
                   key=lambda d: d.Identification)
    assert [(d.Identification, d.Name) for d in infos] == [
        (STD, STD), (PLANS, PLANS)]
    refs = {r.Identification: r for r in f.by_type("IfcDocumentReference")}
    assert sorted(refs) == ["24", "D90"]
    sheet = refs["24"]
    # WR1: a reference with a ReferencedDocument carries no Name; the
    # drawing code is its Description
    assert (sheet.Name, sheet.Description,
            sheet.ReferencedDocument.Identification) == (None, "E-1", PLANS)
    a, b = _product(f, "A"), _product(f, "B")
    (rel_a,) = _rels(f, a)
    assert rel_a.RelatingDocument == sheet
    assert {o.Name for o in rel_a.RelatedObjects} == {"A", "B"}
    assert len(_rels(f, b)) == 2
    assert len(f.by_type("IfcRelAssociatesDocument")) == 2


def test_each_detail_on_a_sheet_is_its_own_association(tmp_path):
    """The detail cited (`detail`) is the association's Description: one
    reference to the sheet, one association per detail on it."""
    f = _emit(tmp_path, _model(
        A=[dict(SHEET_24, detail="note 16")],
        B=[dict(SHEET_24, detail="TYPICAL ELEVATION")],
        C=[dict(SHEET_24, detail="note 16")]))
    (ref,) = f.by_type("IfcDocumentReference")
    rels = {r.Description: {o.Name for o in r.RelatedObjects}
            for r in f.by_type("IfcRelAssociatesDocument")}
    assert rels == {"note 16": {"A", "C"}, "TYPICAL ELEVATION": {"B"}}
    assert all(r.RelatingDocument == ref
               for r in f.by_type("IfcRelAssociatesDocument"))


def test_a_whole_file_reference_names_its_location(tmp_path):
    """No sheet: the reference is the file itself, so it carries Location
    (IfcExternalReference.WR1: Identification, Location or Name)."""
    f = _emit(tmp_path, _model(A=[{"document": "design.xml",
                                   "location": "design.xml"}]))
    (ref,) = f.by_type("IfcDocumentReference")
    assert (ref.Identification, ref.Location, ref.Name) == (
        None, "design.xml", None)


# ------------------------------------------------------------- stable ids
def test_a_rebuild_writes_the_same_globalids(tmp_path):
    cites = {"A": [SHEET_24, dict(SHEET_24, detail="note 16")],
             "B": [{"document": STD, "identification": "D90"}]}
    first = _emit(tmp_path, _model(**cites), "a.ifc")
    # element order and citation order are not part of a key
    again = _emit(tmp_path, _model(B=cites["B"], A=cites["A"][::-1]),
                  "b.ifc")

    def ids(f):
        return {(r.RelatingDocument.Identification, r.Description): r.GlobalId
                for r in f.by_type("IfcRelAssociatesDocument")}

    assert ids(first) == ids(again)
    # the contract's key: rel/IfcRelAssociatesDocument/<reference>[/<detail>]
    ctx = _ctx()
    want = ctx.guid("rel/IfcRelAssociatesDocument/"
                    f"IfcDocumentInformation:{PLANS}/24")
    assert ids(first)[("24", None)] == want
    assert ids(first)[("24", "note 16")] == ctx.guid(
        "rel/IfcRelAssociatesDocument/"
        f"IfcDocumentInformation:{PLANS}/24/note 16")


def test_citing_a_sheet_moves_no_other_globalid(tmp_path):
    """The references are written after the GlobalId sweep, so adding them
    renumbers nothing a consumer holds."""
    plain = _emit(tmp_path, _model(A=[], B=[]), "plain.ifc")
    cited = _emit(tmp_path, _model(A=[SHEET_24], B=[]), "cited.ifc")
    ids = {(e.is_a(), e.GlobalId) for e in plain.by_type("IfcRoot")}
    assert ids <= {(e.is_a(), e.GlobalId) for e in cited.by_type("IfcRoot")}


# ------------------------------------------------------------------ schema
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_references_pass_the_schema_and_its_rules(tmp_path, schema):
    from bimforge.author.gate import schema_issues
    f = _emit(tmp_path, _model(
        _ctx(schema), A=[dict(SHEET_24, detail="note 16")],
        B=[{"document": "design.xml", "location": "design.xml"}]))
    assert schema_issues(f, rules=True) == []


def test_a_named_sheet_reference_fails_wr1(tmp_path):
    """The control: the schema check does see the rule the writer keeps."""
    from bimforge.author.gate import schema_issues
    f = _emit(tmp_path, _model(A=[SHEET_24]))
    (ref,) = f.by_type("IfcDocumentReference")
    ref.Name = "E-1"
    assert any("WR1" in line for line in schema_issues(f, rules=True))


# -------------------------------------------------------------- validation
@pytest.mark.parametrize("entry, why", [
    ({"identification": "24"}, "document"),
    ({"document": PLANS}, "identification or a location"),
    ({"document": PLANS, "identification": "24", "sheet": "x"}, "unknown"),
    ("24", "mapping"),
])
def test_a_citation_says_what_it_cites(entry, why):
    with pytest.raises(ValueError, match=why):
        documents.parse_entry(entry, "A")
    # an Element is held to it when it is made
    with pytest.raises(ValueError, match=why):
        Element("A", documents=[entry])


def test_a_sheet_given_two_drawing_codes_is_refused(tmp_path):
    m = _model(A=[SHEET_24], B=[dict(SHEET_24, description="E-2")])
    with pytest.raises(ValueError, match="E-1.*E-2|E-2.*E-1"):
        emit_ifc(m, str(tmp_path / "x.ifc"))


def test_numbers_read_from_yaml_are_text():
    e = documents.parse_entry({"document": PLANS, "identification": 24},
                              "A")
    assert e["identification"] == "24"


# ----------------------------------------------------------------- readers
def test_read_lists_what_an_element_cites(tmp_path):
    f = _emit(tmp_path, _model(A=[dict(SHEET_24, detail="note 16")]))
    (got,) = documents.read(_product(f, "A"))
    assert got == {"document": PLANS, "identification": "24",
                   "description": "E-1", "location": None,
                   "detail": "note 16", "basis": None, "revision": None,
                   "reference": True}


# ------------------------------------------------------------------- spec
def _demo_spec(tmp_path, extra: dict):
    ex = files("bimforge.author") / "examples"
    for name in ("demo-box.spec.yaml", "demo-box.paycodes.yaml"):
        (tmp_path / name).write_text((ex / name).read_text("utf-8"), "utf-8")
    spec = tmp_path / "demo-box.spec.yaml"
    doc = yaml.safe_load(spec.read_text("utf-8"))
    doc.update(extra)
    doc["outputs"] = {"ifc": "out/demo.ifc"}
    spec.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    return spec, doc


def test_a_spec_cites_documents_by_element_name(tmp_path):
    from bimforge.author.families.registry import build_from_spec
    spec, _ = _demo_spec(tmp_path, {"documents": [
        {"match": ".", "document": PLANS, "identification": 24,
         "description": "E-1"},
        {"match": "^NOPE", "document": PLANS, "identification": "99"},
        {"match": ".", "ifc_class": "IfcFooting", "document": STD,
         "identification": "D90", "detail": "note 4"}]})
    assert build_from_spec(str(spec)) == 0
    f = ifcopenshell.open(str(tmp_path / "out" / "demo.ifc"))
    elements = f.by_type("IfcElement")
    sheet = next(r for r in f.by_type("IfcRelAssociatesDocument")
                 if r.RelatingDocument.Identification == "24")
    # every rule that matches applies, not only the first
    assert len(sheet.RelatedObjects) == len(elements)
    assert "99" not in {r.Identification
                        for r in f.by_type("IfcDocumentReference")}
    footings = {e.id() for e in elements if e.is_a("IfcFooting")}
    std = next(r for r in f.by_type("IfcRelAssociatesDocument")
               if r.RelatingDocument.Identification == "D90")
    assert {o.id() for o in std.RelatedObjects} == footings
    assert std.Description == "note 4"


def test_a_spec_rule_is_checked_when_the_spec_loads(tmp_path):
    from bimforge.author.families.registry import load_spec
    spec, _ = _demo_spec(tmp_path, {"documents": [
        {"match": ".", "document": PLANS}]})
    with pytest.raises(ValueError, match="identification or a location"):
        load_spec(str(spec))


def test_the_spec_schema_takes_a_documents_block(tmp_path):
    from bimforge.author.spec_schema import check_spec
    spec, _ = _demo_spec(tmp_path, {"documents": [
        {"match": ".", "document": PLANS, "identification": "24",
         "description": "E-1", "detail": "note 16"}]})
    assert [p for p in check_spec(spec) if p.layer != "notice"] == []
    bad, _ = _demo_spec(tmp_path, {"documents": [
        {"match": ".", "document": PLANS, "identification": "24",
         "sheet": "24"}]})
    assert [p for p in check_spec(bad) if p.layer != "notice"]


# ------------------------------------------------------------- federation
def test_federation_keeps_the_references_once(tmp_path):
    from bimforge.author.federate import federate
    from bimforge.author.gate import schema_issues
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(_model(A=[SHEET_24, dict(SHEET_24, detail="note 16")]), str(a))
    emit_ifc(_model(B=[SHEET_24, {"document": STD,
                                  "identification": "D90"}]), str(b))
    out = tmp_path / "fed.ifc"
    federate([(a, "Wall 1"), (b, "Wall 2")], str(out), _ctx())
    f = ifcopenshell.open(str(out))
    # each source brought its own copy of the set and of sheet 24: merged
    assert sorted(d.Identification
                  for d in f.by_type("IfcDocumentInformation")) == [
        STD, PLANS]
    assert sorted(r.Identification
                  for r in f.by_type("IfcDocumentReference")) == ["24", "D90"]
    cited = {}
    for rel in f.by_type("IfcRelAssociatesDocument"):
        assert rel.RelatingDocument is not None
        for o in rel.RelatedObjects:
            cited.setdefault(o.Name, set()).add(
                (rel.RelatingDocument.Identification, rel.Description))
    assert cited == {"A": {("24", None), ("24", "note 16")},
                     "B": {("24", None), ("D90", None)}}
    assert schema_issues(f, rules=True) == []


def test_federation_is_deterministic(tmp_path):
    from bimforge.author.federate import federate
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(_model(A=[SHEET_24]), str(a))
    emit_ifc(_model(B=[SHEET_24]), str(b))
    ids = []
    for out in (tmp_path / "f1.ifc", tmp_path / "f2.ifc"):
        federate([(a, "Wall 1"), (b, "Wall 2")], str(out), _ctx())
        ids.append(sorted(r.GlobalId for r in ifcopenshell.open(str(out))
                          .by_type("IfcRelAssociatesDocument")))
    assert ids[0] == ids[1] and len(ids[0]) == 2


# --------------------------------------------------------------- LandXML
def test_a_landxml_surface_cites_its_source_file(tmp_path):
    """The file a surface was read from is a reference to the whole file;
    the deprecated BIMForge_Terrain.Source is still written beside it."""
    import ifcopenshell.util.element as E

    from bimforge.terrain import landxml as L
    from bimforge.terrain.tests.test_landxml_surface import (_ctx as gctx,
                                                             _write, _xml)
    ctx = gctx()
    m = StructureModel("grade", ctx)
    L.add_landxml_surface(m, ctx, _write(tmp_path, _xml()))
    f = _emit(tmp_path, m)
    (g,) = f.by_type("IfcGeographicElement")
    (rel,) = _rels(f, g)
    ref = rel.RelatingDocument
    assert (ref.Location, ref.Identification, ref.Name) == (
        "design.xml", None, None)
    assert ref.ReferencedDocument.Identification == "design.xml"
    assert E.get_psets(g)["BIMForge_Terrain"]["Source"] == \
        "LandXML 1.2 design.xml"


def test_an_alignment_read_from_landxml_cites_its_file(tmp_path):
    from bimforge.author.alignment import Alignment
    from bimforge.author.gate import schema_issues
    m = _model(A=[])
    al = Alignment({"station": 0.0, "northing": 0.0, "easting": 0.0},
                   [{"kind": "tangent", "bearing": "N 0-0-0 E",
                     "length": 100.0}], name="ROUTE")
    al.source = "route.xml"
    m.alignments.append((al, None))
    f = _emit(tmp_path, m)
    (ifc_al,) = f.by_type("IfcAlignment")
    (rel,) = _rels(f, ifc_al)
    assert (rel.RelatingDocument.Location,
            rel.RelatingDocument.ReferencedDocument.Identification) == (
        "route.xml", "route.xml")
    assert schema_issues(f, rules=True) == []


def test_add_alignments_cites_the_landxml_file(tmp_path):
    """est-bim add-alignments: a block from landxml-alignments carries its
    file as `source`; two lines from one file share one reference, and a
    second run keeps the association's id."""
    from bimforge.bim.add_alignment import add_alignments
    from bimforge.bim.tests.test_add_alignment import CURVED, ZIGZAG, _model
    f = _model()
    add_alignments(f, [dict(ZIGZAG, source="route.xml")])
    (rel,) = f.by_type("IfcRelAssociatesDocument")
    gid = rel.GlobalId
    add_alignments(f, [dict(CURVED, source="route.xml")])
    (rel,) = f.by_type("IfcRelAssociatesDocument")
    assert rel.GlobalId == gid
    assert sorted(o.Name for o in rel.RelatedObjects) == ["CURVED", "ZIGZAG"]
    (ref,) = f.by_type("IfcDocumentReference")
    assert (ref.Location, ref.ReferencedDocument.Identification) == (
        "route.xml", "route.xml")
    # the same ids on a file built again the same way
    g = _model()
    g.by_type("IfcProject")[0].GlobalId = f.by_type("IfcProject")[0].GlobalId
    add_alignments(g, [dict(ZIGZAG, source="route.xml")])
    assert g.by_type("IfcRelAssociatesDocument")[0].GlobalId == gid


def test_a_shared_alignment_keeps_its_source():
    from bimforge.author.placement import SharedAlignment
    sa = SharedAlignment("ROUTE", {
        "pob": {"station": 0.0, "northing": 0.0, "easting": 0.0},
        "run": [{"kind": "tangent", "bearing": "N 0-0-0 E",
                 "length": 100.0}], "source": "route.xml"})
    assert sa.alignment.source == "route.xml"


# ----------------------------------------------------------------- checks
def test_a_check_reads_the_sheet_a_build_cites(tmp_path):
    """record_check ties the sheet to the element unless the element
    already cites it: a build's reference to sheet 24 is that sheet."""
    from bimforge.bim.checks import record_check
    from bimforge.bim.tests.test_checks import DIMS, WALL, _model as cmodel
    f = cmodel()
    wall = f.by_guid(WALL)
    documents.write(f, [(wall, documents.parse_entry(SHEET_24, "wall"))],
                    lambda key: ifcopenshell.guid.new())
    record_check(f, WALL, DIMS, "DesignHeight", sheet="24", sheet_value=8.0,
                 unit="FT")
    (info,) = f.by_type("IfcDocumentInformation")
    assert info.Identification == PLANS
    # and by its drawing code
    record_check(f, WALL, DIMS, "DesignHeight", sheet="E-1", sheet_value=8.0,
                 unit="FT")
    assert len(f.by_type("IfcDocumentInformation")) == 1


def test_a_check_still_reads_the_sheet_it_wrote(tmp_path):
    from bimforge.bim.checks import record_check
    from bimforge.bim.tests.test_checks import DIMS, WALL, _model as cmodel
    f = cmodel()
    for _ in range(2):
        record_check(f, WALL, DIMS, "DesignHeight", sheet="S-3",
                     sheet_value=8.0, unit="FT", revision="Add. 2")
    (info,) = f.by_type("IfcDocumentInformation")
    assert (info.Identification, info.Revision) == ("S-3", "Add. 2")
    (got,) = documents.read(f.by_guid(WALL))
    assert (got["document"], got["revision"], got["reference"]) == (
        "S-3", "Add. 2", False)

