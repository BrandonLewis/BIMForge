"""est-bim validate's result (C.11): one verdict from what ships."""
import builtins
import json

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
pytest.importorskip("ezdxf")
pytest.importorskip("shapely")

import ifcopenshell.api.root  # noqa: E402

from bimforge.bim import cli  # noqa: E402
from bimforge.bim.validate import (  # noqa: E402
    FAILING, BadIds, UnreadableFile, validate)


@pytest.fixture(scope="module")
def sample_ifc(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("validate-lib")
    assert cli.main(["sample", "--dir", str(tmp), "--with-configs"]) == 0
    ifc = tmp / "model.ifc"
    assert cli.main(["dxf2bim", "--dxf", str(tmp / "sample_plan.dxf"),
                     "--config", str(tmp / "layer_map.example.yaml"),
                     "--out", str(ifc)]) == 0
    return ifc


def _write(f, tmp_path, name="m.ifc"):
    path = tmp_path / name
    f.write(str(path))
    return path


def test_a_clean_file(sample_ifc):
    pytest.importorskip("ifctester.ids")
    r = validate(sample_ifc)
    assert r["contract"] == "bimforge-validate/1"
    assert r["verdict"] == "clean" and r["failing"] == 0
    for name in FAILING:
        assert r["sections"][name]["status"] == "pass", (name, r["sections"][name])
    assert r["sections"]["coverage"]["status"] == "advisory"
    assert set(r["versions"]) >= {"bimforge", "ifcopenshell", "ifctester"}
    assert r["schema"] and len(r["sha256"]) == 64
    rs = r["not_run"]["normative_rules"]["rule_set"]
    assert rs.startswith("buildingSMART/ifc-gherkin-rules@") and len(rs.split("@")[1]) == 40
    json.dumps(r)                       # serialisable as it stands


def test_a_where_rule_break_fails_rules_only(tmp_path):
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    w = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W1")
    w.PredefinedType = "USERDEFINED"
    r = validate(_write(f, tmp_path))
    assert r["verdict"] == "issues"
    assert r["sections"]["rules"]["status"] == "fail"
    assert any("CorrectPredefinedType" in x["check"] + x["message"]
               for x in r["sections"]["rules"]["findings"])
    assert r["sections"]["schema"]["status"] == "pass"


def test_a_storey_with_no_building_fails_structure(tmp_path):
    f = ifcopenshell.file(schema="IFC4")
    p = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="s")
    st = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="L1")
    f.createIfcRelAggregates(ifcopenshell.guid.new(), None, None, None, p, [site])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), None, None, None, site, [st])
    r = validate(_write(f, tmp_path))
    assert r["sections"]["structure"]["status"] == "fail"
    assert r["verdict"] == "issues"


def test_no_rules_is_incomplete(sample_ifc):
    r = validate(sample_ifc, rules=False)
    assert r["sections"]["rules"] == {"status": "not run", "reason": "--no-rules"}
    assert r["verdict"] == "incomplete"


def test_without_ifctester_the_ids_sections_do_not_run(sample_ifc, monkeypatch):
    real = builtins.__import__

    def no_ifctester(name, *a, **k):
        if name == "ifctester" or name.startswith("ifctester."):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_ifctester)
    r = validate(sample_ifc)
    for name in ("takeoff", "coverage"):
        assert r["sections"][name] == {"status": "not run",
                                       "reason": "pip install bimforge[ids]"}
    assert r["verdict"] == "incomplete"


def test_a_takeoff_failure_fails_and_a_coverage_finding_does_not(sample_ifc, tmp_path):
    pytest.importorskip("ifctester.ids")
    f = ifcopenshell.open(str(sample_ifc))
    wall = f.by_type("IfcWall")[0]
    for rel in list(wall.HasAssociations):
        if rel.is_a("IfcRelAssociatesClassification"):
            f.remove(rel)
    r = validate(_write(f, tmp_path, "uncls.ifc"))
    assert r["sections"]["coverage"]["findings"]
    assert r["sections"]["takeoff"]["status"] == "pass"
    assert r["verdict"] == "clean"
    ref = f.by_type("IfcClassificationReference")[0]
    ref.Identification = None
    r = validate(_write(f, tmp_path, "nocode.ifc"))
    assert r["sections"]["takeoff"]["status"] == "fail"
    assert any("Classification references carry a code" in x["check"]
               for x in r["sections"]["takeoff"]["findings"])


def test_extra_ids_add_to_takeoff(sample_ifc, tmp_path):
    pytest.importorskip("ifctester.ids")
    from importlib.resources import files
    doc = files("bimforge.bim") / "contract" / "takeoff-coverage.ids"
    extra = tmp_path / "extra.ids"
    extra.write_text(doc.read_text("utf-8"), "utf-8")
    f = ifcopenshell.open(str(sample_ifc))
    wall = f.by_type("IfcWall")[0]
    for rel in list(wall.HasAssociations):
        if rel.is_a("IfcRelAssociatesClassification"):
            f.remove(rel)
    r = validate(_write(f, tmp_path), extra_ids=[extra])
    assert r["sections"]["takeoff"]["status"] == "fail"
    assert any(x["check"].startswith("extra.ids:")
               for x in r["sections"]["takeoff"]["findings"])


def test_an_unreadable_file_raises(tmp_path):
    bad = tmp_path / "garbage.ifc"
    bad.write_text("not an IFC", "utf-8")
    with pytest.raises(UnreadableFile, match="garbage.ifc"):
        validate(bad)


REQUIRED_BRIDGE = """<?xml version="1.0" encoding="UTF-8"?>
<ids:ids xmlns:ids="http://standards.buildingsmart.org/IDS"
 xmlns:xs="http://www.w3.org/2001/XMLSchema"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
 xsi:schemaLocation="http://standards.buildingsmart.org/IDS http://standards.buildingsmart.org/IDS/1.0/ids.xsd">
  <ids:info><ids:title>req</ids:title></ids:info>
  <ids:specifications>
    <ids:specification name="There is a bridge" ifcVersion="IFC4 IFC4X3_ADD2">
      <ids:applicability minOccurs="{min}" maxOccurs="{max}">
        <ids:entity><ids:name><ids:simpleValue>{entity}</ids:simpleValue></ids:name></ids:entity>
      </ids:applicability>
    </ids:specification>
  </ids:specifications>
</ids:ids>
"""


def _ids(tmp_path, name, **kw):
    doc = tmp_path / name
    doc.write_text(REQUIRED_BRIDGE.format(**kw), "utf-8")
    return doc


def test_a_required_specification_nothing_applies_to_fails(sample_ifc, tmp_path):
    # ifctester fails the spec with no failed entity: still a finding
    pytest.importorskip("ifctester.ids")
    doc = _ids(tmp_path, "req.ids", min=1, max="unbounded", entity="IFCBRIDGE")
    r = validate(sample_ifc, extra_ids=[doc])
    assert r["verdict"] == "issues"
    (x,) = r["sections"]["takeoff"]["findings"]
    assert x["check"] == "req.ids: There is a bridge" and "instance" not in x
    assert "no applicable entity" in x["message"]


def test_a_prohibited_specification_names_what_it_applies_to(sample_ifc, tmp_path):
    pytest.importorskip("ifctester.ids")
    doc = _ids(tmp_path, "no-walls.ids", min=0, max=0, entity="IFCWALL")
    r = validate(sample_ifc, extra_ids=[doc])
    (x,) = r["sections"]["takeoff"]["findings"]
    assert "IfcWall" in x["instance"] and "prohibited" in x["message"]


def test_an_ids_document_that_does_not_parse_raises_before_any_check(
        sample_ifc, tmp_path, monkeypatch):
    pytest.importorskip("ifctester.ids")
    bad = tmp_path / "bad.ids"
    bad.write_text("<not-ids/>", "utf-8")
    from bimforge.author import gate

    def never(*a, **k):
        raise AssertionError("a check ran before the --ids documents parsed")

    monkeypatch.setattr(gate, "schema_statements", never)
    with pytest.raises(BadIds, match="bad.ids"):
        validate(sample_ifc, extra_ids=[bad])
    with pytest.raises(BadIds, match="nope.ids"):
        validate(sample_ifc, extra_ids=[tmp_path / "nope.ids"])


def test_a_wrong_attribute_fails_schema_not_rules(tmp_path):
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    f.createIfcCartesianPoint()          # Coordinates is required
    r = validate(_write(f, tmp_path))
    assert r["sections"]["schema"]["status"] == "fail"
    assert any("Coordinates" in x["message"]
               for x in r["sections"]["schema"]["findings"])
    assert r["sections"]["rules"]["status"] == "pass"


def test_an_alignment_ending_with_a_non_zero_segment_fails_alignment(tmp_path):
    import ifcopenshell.api.alignment as alapi

    from bimforge.bim.add_alignment import add_alignments
    from bimforge.bim.tests.test_add_alignment import ZIGZAG, _model
    f = _model()
    add_alignments(f, [ZIGZAG])
    (al,) = f.by_type("IfcAlignment")
    last = alapi.get_layout_segments(alapi.get_horizontal_layout(al))[-1]
    last.DesignParameters.SegmentLength = 1.0
    r = validate(_write(f, tmp_path))
    assert r["sections"]["alignment"]["status"] == "fail"
    assert any("ends with a segment of length 1.0" in x["message"]
               for x in r["sections"]["alignment"]["findings"])


def test_a_formula_that_does_not_hold_fails_structure(tmp_path):
    from bimforge.author.tests.test_gate_file_issues import bad_formula
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    bad_formula(f)
    r = validate(_write(f, tmp_path))
    assert r["sections"]["structure"]["status"] == "fail"
    assert any(x["check"] == "formula" and "GrossVolume" in x["message"]
               for x in r["sections"]["structure"]["findings"])


def test_a_check_that_raises_is_a_finding_not_a_traceback(sample_ifc, monkeypatch):
    from bimforge.author import gate

    def boom(f, *args):
        raise RuntimeError("hostile file")

    monkeypatch.setattr(gate, "spatial_issues", boom)
    r = validate(sample_ifc)
    assert r["sections"]["structure"]["status"] == "fail"
    raised = {"check": "spatial tree raised",
              "message": "RuntimeError: hostile file"}
    assert raised in r["sections"]["structure"]["findings"]
    assert r["verdict"] == "issues"


def _ifc2x3_project(path):
    """The smallest IFC2X3 file every other section passes: a project with
    its owner history, units and a model context."""
    f = ifcopenshell.file(schema="IFC2X3")
    org = f.createIfcOrganization(None, "o")
    owner = f.createIfcOwnerHistory(
        f.createIfcPersonAndOrganization(f.createIfcPerson(None, None, "x"), org),
        f.createIfcApplication(org, "1", "bimforge", "bimforge"),
        None, "ADDED", None, None, None, 0)
    origin = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    ctx = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5,
                                                    origin, None)
    units = f.createIfcUnitAssignment(
        [f.createIfcSIUnit(None, "LENGTHUNIT", None, "METRE")])
    f.createIfcProject(ifcopenshell.guid.new(), owner, "p", None, None, None,
                       None, [ctx], units)
    f.write(str(path))
    return path


def test_a_schema_outside_the_takeoff_contract_is_not_run(tmp_path):
    pytest.importorskip("ifctester.ids")
    r = validate(_ifc2x3_project(tmp_path / "old.ifc"))
    for name in ("takeoff", "coverage"):
        assert r["sections"][name]["status"] == "not run"
        assert "IFC4" in r["sections"][name]["reason"]
        assert "IFC2X3" in r["sections"][name]["reason"]
    for name in ("schema", "rules", "alignment", "structure"):
        assert r["sections"][name]["status"] == "pass", r["sections"][name]
    assert r["verdict"] == "incomplete"


def test_a_schema_outside_the_contract_names_the_skipped_ids(tmp_path):
    pytest.importorskip("ifctester.ids")
    doc = _ids(tmp_path, "mine.ids", min=1, max="unbounded", entity="IFCWALL")
    r = validate(_ifc2x3_project(tmp_path / "old.ifc"), extra_ids=[doc])
    assert "mine.ids" in r["sections"]["takeoff"]["reason"]
    assert "mine.ids" not in r["sections"]["coverage"]["reason"]


def _hide(monkeypatch, hidden):
    """Make `import X` fail for every name `hidden(name)` is true of."""
    real = builtins.__import__

    def imp(name, *a, **k):
        if hidden(name):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", imp)


def test_without_pytest_the_rules_do_not_run_and_schema_still_does(
        sample_ifc, monkeypatch):
    # ifcopenshell's rule executor imports _pytest; it is not a bimforge
    # dependency outside the ids extra, so the rules must read as not run
    # hidden only around the call: pytest's own reporting imports _pytest
    with monkeypatch.context() as m:
        _hide(m, lambda n: n == "_pytest" or n.startswith("_pytest.")
              or n == "pytest" or n.startswith("pytest."))
        r = validate(sample_ifc)
    assert r["sections"]["schema"] == {"status": "pass", "findings": []}
    assert r["sections"]["rules"]["status"] == "not run"
    assert "pytest" in r["sections"]["rules"]["reason"]
    assert "bimforge[ids]" in r["sections"]["rules"]["reason"]
    assert r["verdict"] == "incomplete"


def test_another_failure_of_the_rules_pass_is_a_rules_finding(tmp_path,
                                                             monkeypatch):
    from bimforge.author import gate
    real = gate.schema_statements

    def rules_crash(f, rules=True):
        if rules:
            raise RuntimeError("rule executor broke")
        return real(f, rules=False)

    monkeypatch.setattr(gate, "schema_statements", rules_crash)
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    f.createIfcCartesianPoint()          # an attribute finding to keep
    r = validate(_write(f, tmp_path))
    assert r["sections"]["rules"] == {"status": "fail", "findings": [
        {"check": "rules raised", "message": "RuntimeError: rule executor broke"}]}
    assert r["sections"]["schema"]["status"] == "fail"
    assert any("Coordinates" in x["message"]
               for x in r["sections"]["schema"]["findings"])


def test_without_ifctester_the_reason_names_the_skipped_ids(sample_ifc, tmp_path,
                                                           monkeypatch):
    real = builtins.__import__

    def no_ifctester(name, *a, **k):
        if name == "ifctester" or name.startswith("ifctester."):
            raise ImportError(name)
        return real(name, *a, **k)

    doc = _ids(tmp_path, "mine.ids", min=1, max="unbounded", entity="IFCWALL")
    monkeypatch.setattr(builtins, "__import__", no_ifctester)
    r = validate(sample_ifc, extra_ids=[doc])
    assert "mine.ids" in r["sections"]["takeoff"]["reason"]
    assert r["verdict"] == "incomplete"


def _bridge_with_a_rule_break(tmp_path):
    """IFC4X3 with a facility (as every family writes) and a wall breaking
    IfcWall.CorrectPredefinedType: USERDEFINED with no ObjectType."""
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.spatial
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    p = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="s")
    bridge = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBridge", name="b")
    ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=p)
    ifcopenshell.api.aggregate.assign_object(f, products=[bridge],
                                             relating_object=site)
    w = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W1")
    w.PredefinedType = "USERDEFINED"
    ifcopenshell.api.spatial.assign_container(f, products=[w],
                                              relating_structure=bridge)
    return _write(f, tmp_path, "bridge.ifc")


def test_a_rule_break_in_a_facility_file_is_counted_once(tmp_path):
    r = validate(_bridge_with_a_rule_break(tmp_path))
    rules = r["sections"]["rules"]["findings"]
    assert any("CorrectPredefinedType" in x["message"] for x in rules)
    assert r["sections"]["structure"] == {"status": "pass", "findings": []}
    assert r["failing"] == len(rules)


def test_without_pytest_a_facility_file_has_a_passing_structure(
        tmp_path, monkeypatch):
    path = _bridge_with_a_rule_break(tmp_path)
    with monkeypatch.context() as m:
        _hide(m, lambda n: n.split(".")[0] in ("_pytest", "pytest"))
        r = validate(path)
    assert r["sections"]["structure"] == {"status": "pass", "findings": []}
    assert r["sections"]["rules"]["status"] == "not run"
    assert r["verdict"] == "incomplete"


def _unevaluated(monkeypatch):
    """A validator that could not evaluate one rule (info level) and
    found nothing wrong."""
    import ifcopenshell.validate

    def fake(f, logger, express_rules=False):
        if express_rules:
            logger.set_state("type", "entity_rule")
            logger.info("maximum recursion depth exceeded")

    monkeypatch.setattr(ifcopenshell.validate, "validate", fake)


def test_a_rule_that_could_not_be_evaluated_is_not_a_pass(sample_ifc,
                                                         monkeypatch):
    pytest.importorskip("ifctester.ids")
    _unevaluated(monkeypatch)
    r = validate(sample_ifc)
    assert r["sections"]["rules"] == {"status": "pass", "findings": [],
                                      "unevaluated": 1}
    assert r["verdict"] == "incomplete"


def test_every_rule_evaluated_says_so(sample_ifc):
    pytest.importorskip("ifctester.ids")
    r = validate(sample_ifc)
    assert r["sections"]["rules"]["unevaluated"] == 0
    assert r["verdict"] == "clean"


# -- a classified element carries a quantity to measure (M.17) ---------------
# The rule was takeoff.ids' first specification; IDS 1.0 cannot say "some
# set holds one", so validate checks it on the takeoff's own readers.
AREA = {"GrossArea": 2.0, "Perimeter": 6.0, "Width": 0.3, "GrossVolume": 0.6}
LINEAR = {"Length": 2.0, "Width": 0.2, "Height": 3.0, "GrossVolume": 1.2}
PAY = {"system": "MasterFormat", "code": "03 30 00", "name": "concrete"}


def _dxf2bim(tmp_path, schema, features, name="m.ifc", pay=PAY):
    from shapely.geometry import Polygon

    from bimforge.bim.dxf2bim import Feature, build_ifc
    out = tmp_path / name
    build_ifc([Feature(layer="L", ifc_class=cls, predefined_type=None,
                       kind=kind,
                       polygon=Polygon([(0, 0), (2, 0), (2, 1), (0, 1)]),
                       height=0.3, base_elevation=0.0, measures=dict(m),
                       classification=pay, properties={}, name=n)
               for cls, kind, m, n in features],
              {"project": {"schema": schema,
                           "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"}},
              str(out))
    return out


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_a_measure_in_any_one_set_passes(tmp_path, schema):
    # an area wall's BIMForge_BaseQuantities is {Perimeter, Width}, a linear
    # footing's, beam's or pile's {Width, Height}: their standard sets hold
    # what the takeoff sums
    pytest.importorskip("ifctester.ids")
    path = _dxf2bim(tmp_path, schema, [
        ("IfcWall", "area", AREA, "WALL-A"),
        ("IfcFooting", "linear", LINEAR, "FTG-L"),
        ("IfcBeam", "linear", LINEAR, "BM-L"),
        ("IfcPile", "linear", LINEAR, "PILE-L"),
        ("IfcBuildingElementProxy", "area", AREA, "PRX")])
    r = validate(path)
    assert r["sections"]["takeoff"] == {"status": "pass", "findings": []}


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_an_element_with_nothing_to_sum_fails_takeoff(tmp_path, schema):
    # a count-drawn slab whose only measures dimension it: no old set, and
    # BIMForge_BaseQuantities {Width, Height}
    pytest.importorskip("ifctester.ids")
    path = _dxf2bim(tmp_path, schema, [
        ("IfcSlab", "count", {"Width": 0.2, "Height": 3.0}, "SLAB-W"),
        ("IfcWall", "linear", LINEAR, "WALL-L")])
    f = ifcopenshell.open(str(path))
    (slab,) = f.by_type("IfcSlab")
    r = validate(path)
    assert r["verdict"] == "issues"
    assert r["sections"]["takeoff"]["status"] == "fail"
    (x,) = r["sections"]["takeoff"]["findings"]
    # the label the IDS specification's findings had: callers filter on it
    assert x["check"] == ("takeoff.ids: Classified elements carry a quantity "
                          "to measure")
    assert x["instance"] == f"#{slab.id()} IfcSlab 'SLAB-W'"
    assert x["message"].startswith(
        f"IfcSlab {slab.GlobalId} 'SLAB-W': none of its quantity sets holds "
        f"a quantity the takeoff can sum")


def test_an_old_set_only_file_passes(tmp_path):
    pytest.importorskip("ifctester.ids")
    path = _dxf2bim(tmp_path, "IFC4X3_ADD2", [
        ("IfcBuildingElementProxy", "area", AREA, "PRX")], "new.ifc")
    f = ifcopenshell.open(str(path))
    # a proxy's quantities are all BIMForge's: under the old set's name,
    # the file is one dxf2bim wrote before 0.1.135
    (qto,) = f.by_type("IfcElementQuantity")
    assert qto.Name == "BIMForge_BaseQuantities"
    qto.Name = "Qto_TakeoffBaseQuantities"
    (proxy,) = f.by_type("IfcBuildingElementProxy")
    assert [q.Name for q in proxy.IsDefinedBy[0].RelatingPropertyDefinition
            .Quantities] == list(AREA)
    assert len([r for r in proxy.IsDefinedBy
                if r.RelatingPropertyDefinition.is_a("IfcElementQuantity")]) == 1
    r = validate(_write(f, tmp_path, "old.ifc"))
    assert r["sections"]["takeoff"] == {"status": "pass", "findings": []}


def test_an_unclassified_element_with_nothing_to_sum_is_not_a_takeoff_finding(
        tmp_path):
    # the rule applies to classified elements only, as takeoff.ids' did
    pytest.importorskip("ifctester.ids")
    path = _dxf2bim(tmp_path, "IFC4X3_ADD2", [
        ("IfcSlab", "count", {"Width": 0.2, "Height": 3.0}, "SLAB-W")])
    f = ifcopenshell.open(str(path))
    for rel in list(f.by_type("IfcRelAssociatesClassification")):
        f.remove(rel)
    r = validate(_write(f, tmp_path, "uncls.ifc"))
    assert r["sections"]["takeoff"] == {"status": "pass", "findings": []}


def _nothing_to_sum(tmp_path, system="MasterFormat"):
    """A classified count-drawn slab whose only set is
    BIMForge_BaseQuantities {Width, Height}, opened (path, file, slab)."""
    path = _dxf2bim(tmp_path, "IFC4X3_ADD2", [
        ("IfcSlab", "count", {"Width": 0.2, "Height": 3.0}, "SLAB-W")],
        pay=dict(PAY, system=system))
    f = ifcopenshell.open(str(path))
    (slab,) = f.by_type("IfcSlab")
    return f, slab


def _measured(f, tmp_path, name):
    r = validate(_write(f, tmp_path, name))
    return [x["instance"] for x in r["sections"]["takeoff"]["findings"]]


def test_a_family_class_reference_is_no_pay_classification(tmp_path):
    pytest.importorskip("ifctester.ids")
    from bimforge.bim.ifc_takeoff import FAMILY_CLASSIFICATION
    f, slab = _nothing_to_sum(tmp_path, FAMILY_CLASSIFICATION)
    assert _measured(f, tmp_path, "family.ifc") == []


def test_a_classification_on_the_type_applies(tmp_path):
    pytest.importorskip("ifctester.ids")
    import ifcopenshell.api.type
    f, slab = _nothing_to_sum(tmp_path)
    slab_type = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcSlabType", name="T")
    ifcopenshell.api.type.assign_type(f, related_objects=[slab],
                                      relating_type=slab_type)
    (rel,) = slab.HasAssociations
    rel.RelatedObjects = [slab_type]
    assert not slab.HasAssociations
    assert _measured(f, tmp_path, "type.ifc") == [f"#{slab.id()} IfcSlab 'SLAB-W'"]


def test_a_reference_under_a_parent_reference_applies(tmp_path):
    pytest.importorskip("ifctester.ids")
    f, slab = _nothing_to_sum(tmp_path)
    (ref,) = f.by_type("IfcClassificationReference")
    parent = f.create_entity("IfcClassificationReference",
                             Identification="03", Name="concrete",
                             ReferencedSource=ref.ReferencedSource)
    ref.ReferencedSource = parent
    assert _measured(f, tmp_path, "nested.ifc") == [f"#{slab.id()} IfcSlab 'SLAB-W'"]


def test_a_quantity_on_the_type_is_measured(tmp_path):
    # the takeoff reads a type's quantity sets (quantity_sets), so a
    # summable quantity there passes
    pytest.importorskip("ifctester.ids")
    import ifcopenshell.api.pset
    import ifcopenshell.api.type

    from bimforge.bim.ifc_takeoff import quantities_of
    f, slab = _nothing_to_sum(tmp_path)
    slab_type = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcSlabType", name="T")
    ifcopenshell.api.type.assign_type(f, related_objects=[slab],
                                      relating_type=slab_type)
    qto = ifcopenshell.api.pset.add_qto(f, product=slab_type,
                                        name="Qto_SlabBaseQuantities")
    qto.Quantities = [f.create_entity("IfcQuantityVolume", "GrossVolume",
                                      None, None, 0.6)]
    assert quantities_of(slab)["GrossVolume"] == 0.6
    assert _measured(f, tmp_path, "type-qto.ifc") == []


def test_a_body_check_holds_nothing_to_measure(tmp_path):
    # the takeoff skips Qto_BodyGeometryValidation (ifc_takeoff.takeoff_sets),
    # and so does validate: they never disagree on what a file can sum
    pytest.importorskip("ifctester.ids")
    import ifcopenshell.api.pset

    from bimforge.bim.ifc_takeoff import quantities_of
    f, slab = _nothing_to_sum(tmp_path)
    qto = ifcopenshell.api.pset.add_qto(f, product=slab,
                                        name="Qto_BodyGeometryValidation")
    qto.Quantities = [f.create_entity("IfcQuantityVolume", "GrossVolume",
                                      None, None, 0.6)]
    assert "GrossVolume" not in quantities_of(slab)
    assert _measured(f, tmp_path, "body.ifc") == [f"#{slab.id()} IfcSlab 'SLAB-W'"]


def _two_walls(tmp_path):
    import uuid

    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.model import Element, StructureModel
    from bimforge.author.project import ProjectContext
    m = StructureModel("v", ProjectContext(
        name="v", epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
        guid_ns=uuid.UUID(int=4004)))
    # wall A a 2 ft cube, x 0 to 2; wall B 2 x 2 x 3 ft tall, x 1 to 3:
    # they share 1 x 2 x 2 = 4 cf, and A is the smaller body (8 cf to 12)
    for name, x, h in (("wall A", 0.0, 2.0), ("wall B", 1.0, 3.0)):
        m.add(Element(name, ifc_class="IfcWall", material="Concrete",
                      x_ft=x, geometry={"kind": "box", "units": "ft",
                                        "boxes": [(1, 1, h / 2, 2, 2, h)]},
                      quantities={"volume_cf": 4.0 * h}))
    out = tmp_path / "v.ifc"
    emit_ifc(m, str(out))
    return out


def test_the_overlap_section_is_advisory(tmp_path):
    pytest.importorskip("manifold3d")
    r = validate(_two_walls(tmp_path))
    sec = r["sections"]["overlap"]
    assert sec["status"] == "advisory"
    # 4 cf, 4 / 27 = 0.148 cy, half of wall A (8 cf), the smaller; the
    # check name leads, so the message drops "overlap: "
    assert sec["findings"] == [{
        "check": "overlap",
        "message": '"wall A" (concrete) and "wall B" (concrete) share '
                   '4.00 cf (0.148 cy), 50.0% of "wall A"'}]
    assert "overlap" not in FAILING


def test_not_measured_has_its_own_check_name(tmp_path, monkeypatch):
    pytest.importorskip("manifold3d")
    out = _two_walls(tmp_path)
    # every shape the iterator draws is open: neither wall is measured
    monkeypatch.setattr("bimforge.bim.overlap._solid_of_shape",
                        lambda v, fa: None)
    sec = validate(out)["sections"]["overlap"]
    assert sec == {"status": "advisory", "findings": [
        {"check": "overlap not measured",
         "message": f'"{w}": its body is not a closed solid'}
        for w in ("wall A", "wall B")]}


def test_no_overlap_leaves_the_section_not_run(tmp_path, monkeypatch):
    out = _two_walls(tmp_path)
    on = validate(out)

    def boom(*a, **k):
        raise AssertionError("the overlap check ran")
    monkeypatch.setattr("bimforge.bim.overlap.ifc_overlaps", boom)
    off = validate(out, overlap=False)
    assert off["sections"]["overlap"] == {"status": "not run",
                                          "reason": "--no-overlap"}
    # advisory: the verdict is the same either way
    assert off["verdict"] == on["verdict"]
    assert off["failing"] == on["failing"]


def test_the_overlap_section_without_manifold3d(tmp_path, monkeypatch):
    import sys
    out = _two_walls(tmp_path)
    monkeypatch.setitem(sys.modules, "manifold3d", None)
    r = validate(out)
    assert r["sections"]["overlap"] == {
        "status": "not run", "reason": "pip install bimforge[terrain]"}


def test_an_overlap_check_that_raises_is_an_advisory_finding(tmp_path,
                                                             monkeypatch):
    pytest.importorskip("manifold3d")
    out = _two_walls(tmp_path)

    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr("bimforge.bim.overlap.ifc_overlaps", boom)
    sec = validate(out)["sections"]["overlap"]
    assert sec["status"] == "advisory"
    (finding,) = sec["findings"]
    assert finding["check"] == "overlap raised"
