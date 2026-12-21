"""The gate's file-only checks run on an open file (C.11): the build and
est-bim validate hold a file to the same functions."""
import ifcopenshell
import ifcopenshell.api.root
import pytest

from bimforge.author import gate


def _project(schema="IFC4X3_ADD2"):
    f = ifcopenshell.file(schema=schema)
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    return f


def test_spatial_issues_names_a_storey_with_no_building():
    f = _project("IFC4")
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="s")
    storey = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcBuildingStorey", name="L1")
    f.createIfcRelAggregates(ifcopenshell.guid.new(), None, None, None,
                             f.by_type("IfcProject")[0], [site])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), None, None, None,
                             site, [storey])
    issues = gate.spatial_issues(f)
    assert any("storey 'L1'" in i and "IfcBuilding" in i for i in issues)


def bad_formula(f, name="W"):
    """A wall whose GrossVolume is not its Formula over its own set."""
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name=name)
    qs = [f.createIfcQuantityLength("Length", None, None, 2.0),
          f.createIfcQuantityLength("Width", None, None, 3.0),
          f.createIfcQuantityLength("Height", None, None, 4.0),
          f.createIfcQuantityVolume("GrossVolume", None, None, 99.0,
                                    "Length * Width * Height")]
    qset = f.createIfcElementQuantity(ifcopenshell.guid.new(), None,
                                      "Qto_BaseQuantities", None, None, qs)
    f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None,
                                      None, [wall], qset)
    return wall


def bad_representation(f, name="S"):
    """A slab whose Body says SweptSolid over an IfcFacetedBrep (#329)."""
    slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name=name)
    origin = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    ctx = f.createIfcGeometricRepresentationContext(None, "Model", 3, 1e-5,
                                                    origin, None)
    brep = f.createIfcFacetedBrep(f.createIfcClosedShell([]))
    rep = f.createIfcShapeRepresentation(ctx, "Body", "SweptSolid", [brep])
    slab.Representation = f.createIfcProductDefinitionShape(None, None, [rep])
    return slab


def test_formula_issues_names_a_formula_that_does_not_hold():
    f = _project()
    bad_formula(f)
    issues = gate.formula_issues(f)
    assert len(issues) == 1 and "GrossVolume" in issues[0]


def test_unhosted_cut_issues_names_the_cut():
    f = _project()
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcEarthworksCut",
                                        name="Cut 1")
    (issue,) = gate.unhosted_cut_issues(f)
    assert "Cut 1" in issue and "IfcRelVoidsElement" in issue


def test_unhosted_cut_issues_is_empty_on_ifc2x3():
    assert gate.unhosted_cut_issues(ifcopenshell.file(schema="IFC2X3")) == []


def test_representation_issues_on_a_clean_file_is_empty():
    assert gate.representation_issues(_project()) == []


def test_representation_issues_names_a_type_that_does_not_admit_its_items():
    f = _project()
    bad_representation(f)
    (issue,) = gate.representation_issues(f)
    assert issue.startswith("S:") and "SweptSolid" in issue
    assert "IfcFacetedBrep" in issue


def test_schema_statements_split_attributes_from_rules():
    f = _project()
    f.createIfcCartesianPoint()          # Coordinates is required
    w = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W1")
    w.PredefinedType = "USERDEFINED"     # with no ObjectType: a WHERE rule
    kinds = gate.schema_statements(f)
    assert {k for k, line in kinds if "Coordinates" in line} == {"schema"}
    assert {k for k, line in kinds if "CorrectPredefinedType" in line} == {"rule"}
    assert [k for k, _ in gate.schema_statements(f, rules=False)] == ["schema"]
    assert gate.schema_issues(f) == [line for _, line in kinds]


def test_a_rule_that_could_not_be_evaluated_is_its_own_kind(monkeypatch):
    # the rule executor logs a RecursionError at info level: the rule did
    # not run, which is neither a finding nor a pass
    import ifcopenshell.validate

    def fake(f, logger, express_rules=False):
        logger.info("maximum recursion depth exceeded")
        logger.error("Attribute not optional")

    monkeypatch.setattr(ifcopenshell.validate, "validate", fake)
    assert gate.schema_statements(_project()) == [
        ("unevaluated", "maximum recursion depth exceeded"),
        ("schema", "Attribute not optional")]
    assert gate.schema_issues(_project()) == ["Attribute not optional"]


def _facility_with_a_rule_break():
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.spatial
    f = _project()
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="s")
    bridge = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBridge", name="b")
    ifcopenshell.api.aggregate.assign_object(
        f, products=[site], relating_object=f.by_type("IfcProject")[0])
    ifcopenshell.api.aggregate.assign_object(f, products=[bridge],
                                             relating_object=site)
    w = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W1")
    w.PredefinedType = "USERDEFINED"
    ifcopenshell.api.spatial.assign_container(f, products=[w],
                                              relating_structure=bridge)
    return f


def test_spatial_issues_can_leave_the_schema_to_its_caller(tmp_path):
    f = _facility_with_a_rule_break()
    with_schema = gate.spatial_issues(f)
    assert any("ifcopenshell.validate: IfcWall.CorrectPredefinedType" in i
               for i in with_schema)
    assert gate.spatial_issues(f, schema=False) == []
    path = tmp_path / "fac.ifc"
    f.write(str(path))
    assert gate._ifc_spatial_chain_check(None, str(path)) == with_schema


def test_spatial_issues_without_the_rules_keeps_the_attribute_checks(monkeypatch):
    f = _facility_with_a_rule_break()
    assert not any("CorrectPredefinedType" in i
                   for i in gate.spatial_issues(f, rules=False))
    asked = []
    real = gate.schema_issues
    monkeypatch.setattr(gate, "schema_issues",
                        lambda f, rules=True: asked.append(rules) or real(f, rules))
    gate.spatial_issues(f, rules=False)
    assert asked == [False]                      # the attribute pass still runs


def test_rules_runnable_is_false_without_pytest(monkeypatch):
    import sys
    assert gate.rules_runnable()
    monkeypatch.setitem(sys.modules, "_pytest", None)
    assert not gate.rules_runnable()


def test_the_post_gate_runs_without_pytest_and_says_so(tmp_path, monkeypatch):
    """The rule executor imports _pytest; a build without it ran no post gate
    at all (an ImportError). It now runs the attribute pass and warns, in the
    words `est-bim validate` uses."""
    f = _facility_with_a_rule_break()
    path = tmp_path / "fac.ifc"
    f.write(str(path))
    monkeypatch.setattr(gate, "rules_runnable", lambda: False)
    issues = gate._ifc_spatial_chain_check(None, str(path), rules=False)
    assert not any("CorrectPredefinedType" in i for i in issues)
    rep = gate.GateReport()
    gate._spatial_chain(rep, None, str(path))
    assert any(gate.NO_PYTEST in w for w in rep.warnings)
    assert not any("CorrectPredefinedType" in x for x in rep.failures)


def test_no_rules_warning_where_the_rules_would_not_have_run(tmp_path, monkeypatch):
    """A file with no facility never has the schema run on it, so a missing
    pytest skipped nothing there and the report does not say it did."""
    path = tmp_path / "plain.ifc"
    _project().write(str(path))
    monkeypatch.setattr(gate, "rules_runnable", lambda: False)
    rep = gate.GateReport()
    gate._spatial_chain(rep, None, str(path))
    assert not any(gate.NO_PYTEST in w for w in rep.warnings)


@pytest.mark.parametrize("check, fn", [
    ("_ifc_spatial_chain_check", "spatial_issues"),
    ("_ifc_formula_check", "formula_issues"),
    ("_ifc_representation_type_check", "representation_issues"),
])
def test_the_gate_wrappers_return_the_file_functions_findings(
        tmp_path, check, fn):
    f = _project()
    bad_formula(f)
    bad_representation(f)
    path = tmp_path / "m.ifc"
    f.write(str(path))
    found = getattr(gate, fn)(ifcopenshell.open(str(path)))
    assert found                         # something to compare, not [] == []
    assert getattr(gate, check)(None, str(path)) == found


def _wall_with_sets(f, sets):
    """A wall carrying {set name: [quantities]}."""
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W")
    for name, quantities in sets.items():
        qset = f.createIfcElementQuantity(ifcopenshell.guid.new(), None, name,
                                          None, "BaseQuantities", quantities)
        f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None,
                                          None, [wall], qset)
    return wall


def _box(f, volume=24.0, formula="Length * Width * Height"):
    return [f.createIfcQuantityLength("Length", None, None, 2.0),
            f.createIfcQuantityVolume("GrossVolume", None, None, volume,
                                      formula)]


def test_a_formula_reads_the_standard_set_and_bimforges_together():
    f = _project()
    _wall_with_sets(f, {
        "Qto_WallBaseQuantities": _box(f),
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0),
            f.createIfcQuantityLength("Height", None, None, 4.0)]})
    assert gate.formula_issues(f) == []


def test_a_name_the_two_new_sets_state_differently_fails_its_formula():
    f = _project()
    _wall_with_sets(f, {
        "Qto_WallBaseQuantities": _box(f) + [
            f.createIfcQuantityLength("Width", None, None, 2.5)],
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0),
            f.createIfcQuantityLength("Height", None, None, 4.0)]})
    (issue,) = gate.formula_issues(f)
    assert "W: GrossVolume" in issue and "Width, stated as" in issue


def test_a_formula_naming_a_quantity_in_no_set_fails():
    f = _project()
    _wall_with_sets(f, {
        "Qto_WallBaseQuantities": _box(f, formula="Length * Depth"),
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0)]})
    (issue,) = gate.formula_issues(f)
    assert "no quantity 'Depth'" in issue


def test_a_formula_in_the_old_set_reads_its_own_set_alone():
    f = _project()
    _wall_with_sets(f, {
        "Qto_BaseQuantities": _box(f),
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0),
            f.createIfcQuantityLength("Height", None, None, 4.0)]})
    (issue,) = gate.formula_issues(f)
    assert "no quantity 'Width'" in issue
