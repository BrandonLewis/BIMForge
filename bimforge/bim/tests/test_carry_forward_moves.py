"""carry_forward moves a check keyed to an old generic set onto the set the
rebuilt file states the quantity in (M.17), by qto_moves.json and never by
name, so it reads current or lapsed, never gone (ProjectCommand, m-740)."""
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.api.unit  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from bimforge.bim.carry_forward import carry_forward  # noqa: E402
from bimforge.bim.checks import read_checks, standing  # noqa: E402
from bimforge.bim.tests.test_carry_forward import _stamp  # noqa: E402

PROJECT = "0PRJmoves0000000000000"
WALL = "0WALLmoves000000000000"
NS = uuid.UUID(int=0x17017)


def _wall(new_sets: bool):
    """One IFC4X3 wall, its quantities as 0.1.134 wrote them, or (new_sets)
    as this release writes them: the old set and the two new ones."""
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    p = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    p.GlobalId = PROJECT
    m = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT")
    ifcopenshell.api.unit.assign_unit(f, units=[m])
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall",
                                               name="stem")
    wall.GlobalId = WALL
    sets = {"Qto_BaseQuantities": {"GrossVolume": 2.0, "Count": 1,
                                   "Height": 2.4}}
    if new_sets:
        sets["Qto_WallBaseQuantities"] = {"GrossVolume": 2.0}
        sets["BIMForge_BaseQuantities"] = {"Count": 1, "Height": 2.4}
    for name, values in sets.items():
        qto = ifcopenshell.api.pset.add_qto(f, product=wall, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=values)
    return f


def _check(f, set_name, name, measure, value):
    """A check on the wall's set_name.name in ProjectCommand's shape (as
    test_carry_forward._measurement_check builds one)."""
    wall = f.by_guid(WALL)
    oh = _stamp(f)

    def gid(role):
        return ifcopenshell.guid.compress(
            uuid.uuid5(NS, f"{set_name}/{name}/{role}").hex)
    inner = f.createIfcReference("IfcPhysicalQuantity", "Quantities", name,
                                 None, None)
    path = f.createIfcReference("IfcElementQuantity", None, set_name, None,
                                inner)
    metrics = (
        f.createIfcMetric("SheetValue", None, "ADVISORY", None, None, None,
                          None, "EQUALTO", "S-3", f.create_entity(measure, value),
                          path),
        f.createIfcMetric("ModelValue", None, "ADVISORY", None, None, None,
                          None, "EQUALTO", "stated",
                          f.create_entity(measure, value), path),
        f.createIfcMetric("Tolerance", None, "ADVISORY", None, None, None,
                          None, "LESSTHANOREQUALTO", "relative",
                          f.createIfcRatioMeasure(0.01), None))
    title = f"Check: {name}"
    objective = f.createIfcObjective(title, None, "ADVISORY", None, None, None,
                                     None, metrics, None, "USERDEFINED",
                                     "measurement")
    f.createIfcRelAssociatesConstraint(gid("constraint"), oh, title, None,
                                       [wall], None, objective)
    approval = f.createIfcApproval(f"{WALL}/{set_name}/{name}", title, None,
                                   "2026-11-28T00:00:00", "agrees",
                                   "measurement", "within 1%", None, None)
    f.createIfcResourceApprovalRelationship("Checked", None, (objective,),
                                            approval)
    f.createIfcRelAssociatesApproval(gid("approval"), oh, title, None, [wall],
                                     approval)


def _returned():
    f = _wall(new_sets=False)
    _check(f, "Qto_BaseQuantities", "GrossVolume", "IfcVolumeMeasure", 2.0)
    _check(f, "Qto_BaseQuantities", "Count", "IfcCountMeasure", 1)
    _check(f, "Qto_BaseQuantities", "Height", "IfcLengthMeasure", 2.4)
    return f


def test_a_rebuild_moves_each_old_set_check_by_the_moves_file():
    rebuilt = _wall(new_sets=True)
    report = carry_forward(_returned(), rebuilt)
    assert sorted((m["from"], m["to"]) for m in report.moved) == [
        ("Qto_BaseQuantities.Count", "BIMForge_BaseQuantities.Count"),
        ("Qto_BaseQuantities.GrossVolume", "Qto_WallBaseQuantities.GrossVolume"),
        ("Qto_BaseQuantities.Height", "BIMForge_BaseQuantities.Height")]
    assert {m["global_id"] for m in report.moved} == {WALL}
    assert "moved" in report.to_dict()
    checks = {c["identifier"]: c for c in read_checks(rebuilt)}
    assert set(checks) == {f"{WALL}/Qto_WallBaseQuantities/GrossVolume",
                           f"{WALL}/BIMForge_BaseQuantities/Count",
                           f"{WALL}/BIMForge_BaseQuantities/Height"}
    wall = rebuilt.by_guid(WALL)
    for ident in (f"{WALL}/Qto_WallBaseQuantities/GrossVolume",
                  f"{WALL}/BIMForge_BaseQuantities/Height"):
        c = checks[ident]
        assert (c["set"], c["name"]) == tuple(ident.split("/")[1:])
        assert standing(wall, c)[0] == "agrees"


def test_a_rebuild_without_the_new_sets_leaves_the_checks_as_they_were():
    rebuilt = _wall(new_sets=False)
    report = carry_forward(_returned(), rebuilt)
    assert report.moved == []
    assert {c["identifier"] for c in read_checks(rebuilt)} == {
        f"{WALL}/Qto_BaseQuantities/{n}"
        for n in ("GrossVolume", "Count", "Height")}


def test_carrying_twice_moves_nothing_more():
    returned, rebuilt = _returned(), _wall(new_sets=True)
    carry_forward(returned, rebuilt)
    again = carry_forward(returned, rebuilt)
    assert again.moved == []
    assert len(read_checks(rebuilt)) == 3
