"""carry_forward moves a check keyed to an old generic set onto the set the
rebuilt file states the quantity in (M.17), by qto_moves.json and never by
name, so it reads current or lapsed, never gone (ProjectCommand, m-740)."""
import json
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.api.unit  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from bimforge.bim.carry_forward import CarryReport, carry_forward  # noqa: E402
from bimforge.bim.checks import read_checks, standing  # noqa: E402
from bimforge.bim.tests.test_carry_forward import _stamp  # noqa: E402

PROJECT = "0PRJmoves0000000000000"
WALL = "0WALLmoves000000000000"
NS = uuid.UUID(int=0x17017)
SKIPPED = "a check on the destination exists"


def _wall(new_sets: bool = False, *, sets=None, schema="IFC4X3_ADD2",
          ifc_class="IfcWall"):
    """One wall, its quantities as 0.1.134 wrote them, or (new_sets) as
    this release writes them: the old set and the two new ones; or `sets`
    as given."""
    f = ifcopenshell.file(schema=schema)
    p = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    p.GlobalId = PROJECT
    m = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT")
    ifcopenshell.api.unit.assign_unit(f, units=[m])
    wall = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_class,
                                               name="stem")
    wall.GlobalId = WALL
    if sets is None:
        sets = {"Qto_BaseQuantities": {"GrossVolume": 2.0, "Count": 1,
                                       "Height": 2.4}}
        if new_sets:
            sets["Qto_WallBaseQuantities"] = {"GrossVolume": 2.0}
            sets["BIMForge_BaseQuantities"] = {"Count": 1, "Height": 2.4}
    for name, values in sets.items():
        qto = ifcopenshell.api.pset.add_qto(f, product=wall, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=values)
    return f


def _check(f, set_name, name, measure, value, day="2026-11-28"):
    """A check on the wall's set_name.name in ProjectCommand's shape (as
    test_carry_forward._measurement_check builds one), approved on `day`."""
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
                                   f"{day}T00:00:00", "agrees",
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


def _identifiers(f):
    return {c["identifier"] for c in read_checks(f)}


def test_a_rebuild_moves_each_old_set_check_by_the_moves_file():
    rebuilt = _wall(new_sets=True)
    report = carry_forward(_returned(), rebuilt)
    assert sorted((m["from"], m["to"]) for m in report.moved) == [
        ("Qto_BaseQuantities.Count", "BIMForge_BaseQuantities.Count"),
        ("Qto_BaseQuantities.GrossVolume", "Qto_WallBaseQuantities.GrossVolume"),
        ("Qto_BaseQuantities.Height", "BIMForge_BaseQuantities.Height")]
    assert {m["global_id"] for m in report.moved} == {WALL}
    assert not any("skipped" in m for m in report.moved)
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
    assert _identifiers(rebuilt) == {
        f"{WALL}/Qto_BaseQuantities/{n}"
        for n in ("GrossVolume", "Count", "Height")}


def test_carrying_the_carried_file_again_moves_nothing_more():
    """The carried file, returned again, into a fresh rebuild: its checks
    are on the new sets already."""
    first = _wall(new_sets=True)
    carry_forward(_returned(), first)
    moved_ids = _identifiers(first)
    rebuilt = _wall(new_sets=True)
    again = carry_forward(first, rebuilt)
    assert again.moved == []
    assert _identifiers(rebuilt) == moved_ids and len(moved_ids) == 3


def _titles(f):
    """The names of every part of the file's one check."""
    return {e.Name for cls in ("IfcObjective", "IfcApproval",
                               "IfcRelAssociatesApproval",
                               "IfcRelAssociatesConstraint")
            for e in f.by_type(cls)}


def _rel_ids(f):
    return {r.GlobalId for cls in ("IfcRelAssociatesApproval",
                                   "IfcRelAssociatesConstraint")
            for r in f.by_type(cls)}


@pytest.mark.parametrize("schema, footprint", [
    ("IFC4X3_ADD2", "GrossFootPrintArea"), ("IFC4", "GrossFootprintArea")])
def test_a_walls_gross_area_moves_to_its_footprint_retitled(schema, footprint):
    returned = _wall(schema=schema,
                     sets={"Qto_BaseQuantities": {"GrossArea": 3.0}})
    _check(returned, "Qto_BaseQuantities", "GrossArea", "IfcAreaMeasure", 3.0)
    rebuilt = _wall(schema=schema, sets={
        "Qto_BaseQuantities": {"GrossArea": 3.0},
        "Qto_WallBaseQuantities": {footprint: 3.0}})
    report = carry_forward(returned, rebuilt)
    assert [(m["from"], m["to"]) for m in report.moved] == [
        ("Qto_BaseQuantities.GrossArea", f"Qto_WallBaseQuantities.{footprint}")]
    (c,) = read_checks(rebuilt)
    assert c["identifier"] == f"{WALL}/Qto_WallBaseQuantities/{footprint}"
    assert (c["set"], c["name"]) == ("Qto_WallBaseQuantities", footprint)
    assert standing(rebuilt.by_guid(WALL), c)[0] == "agrees"
    # Bonsai and ProjectCommand show one name; the relationships keep ids
    assert _titles(rebuilt) == {f"Check: {footprint}"}
    assert _rel_ids(rebuilt) == _rel_ids(returned)


def test_a_wall_rebuilt_as_a_proxy_moves_to_bimforge_base_quantities():
    """IFC4's proxy fallback: the class changed, and a proxy has no
    standard set the table takes."""
    returned = _wall(schema="IFC4",
                     sets={"Qto_BaseQuantities": {"GrossArea": 3.0}})
    _check(returned, "Qto_BaseQuantities", "GrossArea", "IfcAreaMeasure", 3.0)
    rebuilt = _wall(schema="IFC4", ifc_class="IfcBuildingElementProxy", sets={
        "Qto_BaseQuantities": {"GrossArea": 3.0},
        "BIMForge_BaseQuantities": {"GrossArea": 3.0}})
    report = carry_forward(returned, rebuilt)
    assert [(m["class"], m["to"]) for m in report.moved] == [
        ("IfcBuildingElementProxy", "BIMForge_BaseQuantities.GrossArea")]
    (c,) = read_checks(rebuilt)
    assert c["identifier"] == f"{WALL}/BIMForge_BaseQuantities/GrossArea"
    assert standing(rebuilt.by_guid(WALL), c)[0] == "agrees"
    assert _titles(rebuilt) == {"Check: GrossArea"}


def test_a_line_drawn_slabs_standard_set_checks_move_to_bimforge():
    """dxf2bim's slab set always had the standard name; a 0.1.134 line
    slab's Length, Width and Height were in it, and this release states
    them in BIMForge_BaseQuantities. Its checks follow."""
    returned = _wall(ifc_class="IfcSlab", sets={"Qto_SlabBaseQuantities": {
        "Length": 10.0, "Width": 1.2, "Height": 0.3}})
    for n in ("Length", "Width", "Height"):
        _check(returned, "Qto_SlabBaseQuantities", n, "IfcLengthMeasure",
               {"Length": 10.0, "Width": 1.2, "Height": 0.3}[n])
    rebuilt = _wall(ifc_class="IfcSlab", sets={
        "Qto_SlabBaseQuantities": {"GrossVolume": 3.6},
        "BIMForge_BaseQuantities": {"Length": 10.0, "Width": 1.2,
                                    "Height": 0.3}})
    report = carry_forward(returned, rebuilt)
    assert sorted((m["from"], m["to"]) for m in report.moved) == [
        (f"Qto_SlabBaseQuantities.{n}", f"BIMForge_BaseQuantities.{n}")
        for n in ("Height", "Length", "Width")]
    assert not any("skipped" in m for m in report.moved)
    assert _identifiers(rebuilt) == {
        f"{WALL}/BIMForge_BaseQuantities/{n}"
        for n in ("Length", "Width", "Height")}
    slab = rebuilt.by_guid(WALL)
    assert all(standing(slab, c)[0] == "agrees" for c in read_checks(rebuilt))
    assert _titles(rebuilt) == {f"Check: {n}"
                                for n in ("Length", "Width", "Height")}


@pytest.mark.parametrize("schema, footprint", [
    ("IFC4X3_ADD2", "GrossFootPrintArea"), ("IFC4", "GrossFootprintArea")])
def test_an_area_drawn_walls_standard_set_checks_move(schema, footprint):
    """A 0.1.134 area wall: Qto_WallBaseQuantities held GrossArea, Width
    and Perimeter; now GrossArea is its footprint and the other two are in
    BIMForge_BaseQuantities. Each check moves, GrossArea's retitled."""
    old = {"GrossArea": 3.0, "Width": 0.3, "Perimeter": 20.6}
    measure = {"GrossArea": "IfcAreaMeasure", "Width": "IfcLengthMeasure",
               "Perimeter": "IfcLengthMeasure"}
    returned = _wall(schema=schema, sets={"Qto_WallBaseQuantities": old})
    for n, v in old.items():
        _check(returned, "Qto_WallBaseQuantities", n, measure[n], v)
    rebuilt = _wall(schema=schema, sets={
        "Qto_WallBaseQuantities": {footprint: 3.0},
        "BIMForge_BaseQuantities": {"Width": 0.3, "Perimeter": 20.6}})
    report = carry_forward(returned, rebuilt)
    assert sorted((m["from"], m["to"]) for m in report.moved) == [
        ("Qto_WallBaseQuantities.GrossArea",
         f"Qto_WallBaseQuantities.{footprint}"),
        ("Qto_WallBaseQuantities.Perimeter",
         "BIMForge_BaseQuantities.Perimeter"),
        ("Qto_WallBaseQuantities.Width", "BIMForge_BaseQuantities.Width")]
    assert _identifiers(rebuilt) == {
        f"{WALL}/Qto_WallBaseQuantities/{footprint}",
        f"{WALL}/BIMForge_BaseQuantities/Width",
        f"{WALL}/BIMForge_BaseQuantities/Perimeter"}
    wall = rebuilt.by_guid(WALL)
    assert all(standing(wall, c)[0] == "agrees" for c in read_checks(rebuilt))
    assert _titles(rebuilt) == {f"Check: {footprint}", "Check: Width",
                                "Check: Perimeter"}


def test_a_standard_set_check_stays_where_the_rebuild_still_states_it():
    """An area slab's Width is the standard thickness: stated in the
    standard set still, its check is not moved; nor is one whose name the
    rebuild states nowhere (refinement 7)."""
    returned = _wall(ifc_class="IfcSlab", sets={"Qto_SlabBaseQuantities": {
        "Width": 0.3, "Length": 10.0}})
    _check(returned, "Qto_SlabBaseQuantities", "Width", "IfcLengthMeasure",
           0.3)
    _check(returned, "Qto_SlabBaseQuantities", "Length", "IfcLengthMeasure",
           10.0)
    rebuilt = _wall(ifc_class="IfcSlab", sets={
        "Qto_SlabBaseQuantities": {"Width": 0.3}})
    assert carry_forward(returned, rebuilt).moved == []
    assert _identifiers(rebuilt) == {
        f"{WALL}/Qto_SlabBaseQuantities/Width",
        f"{WALL}/Qto_SlabBaseQuantities/Length"}


def test_a_check_already_on_a_new_set_is_left_alone():
    returned = _wall(new_sets=True)
    _check(returned, "Qto_WallBaseQuantities", "GrossVolume",
           "IfcVolumeMeasure", 2.0)
    rebuilt = _wall(new_sets=True)
    assert carry_forward(returned, rebuilt).moved == []
    assert _identifiers(rebuilt) == {
        f"{WALL}/Qto_WallBaseQuantities/GrossVolume"}


def test_a_check_on_the_destination_wins_over_an_old_set_one():
    """Even an old-set check approved later does not displace it: one
    check per thing, and the old one stays on the old set."""
    returned = _wall(new_sets=True)
    _check(returned, "Qto_BaseQuantities", "GrossVolume", "IfcVolumeMeasure",
           2.0, day="2026-11-29")
    _check(returned, "Qto_WallBaseQuantities", "GrossVolume",
           "IfcVolumeMeasure", 2.0, day="2026-11-01")
    rebuilt = _wall(new_sets=True)
    report = carry_forward(returned, rebuilt)
    assert report.moved == [{
        "global_id": WALL, "class": "IfcWall", "name": "stem",
        "from": "Qto_BaseQuantities.GrossVolume",
        "to": "Qto_WallBaseQuantities.GrossVolume", "skipped": SKIPPED}]
    assert _identifiers(rebuilt) == {
        f"{WALL}/Qto_BaseQuantities/GrossVolume",
        f"{WALL}/Qto_WallBaseQuantities/GrossVolume"}


@pytest.mark.parametrize("base_day, takeoff_day, winner, loser", [
    ("2026-11-28", "2026-11-28", "Qto_BaseQuantities",
     "Qto_TakeoffBaseQuantities"),
    ("2026-11-01", "2026-11-28", "Qto_TakeoffBaseQuantities",
     "Qto_BaseQuantities"),
    ("2026-11-28", "2026-11-01", "Qto_BaseQuantities",
     "Qto_TakeoffBaseQuantities")])
def test_of_two_old_set_checks_on_one_destination_the_later_moves(
        base_day, takeoff_day, winner, loser):
    returned = _wall()
    _check(returned, "Qto_BaseQuantities", "GrossVolume", "IfcVolumeMeasure",
           2.0, day=base_day)
    _check(returned, "Qto_TakeoffBaseQuantities", "GrossVolume",
           "IfcVolumeMeasure", 2.0, day=takeoff_day)
    rebuilt = _wall(new_sets=True)
    report = carry_forward(returned, rebuilt)
    assert sorted((m["from"], m.get("skipped")) for m in report.moved) == \
        sorted([(f"{winner}.GrossVolume", None),
                (f"{loser}.GrossVolume", SKIPPED)])
    assert _identifiers(rebuilt) == {
        f"{WALL}/Qto_WallBaseQuantities/GrossVolume",
        f"{WALL}/{loser}/GrossVolume"}


def test_the_carry_report_prints_each_move(tmp_path, capsys):
    from bimforge.bim.cli import _report_carry
    report = CarryReport(moved=[
        {"global_id": WALL, "class": "IfcWall", "name": "stem",
         "from": "Qto_BaseQuantities.Height",
         "to": "BIMForge_BaseQuantities.Height"},
        {"global_id": WALL, "class": "IfcWall", "name": None,
         "from": "Qto_BaseQuantities.GrossVolume",
         "to": "Qto_WallBaseQuantities.GrossVolume", "skipped": SKIPPED}])
    _report_carry(report, str(tmp_path / "out.ifc"), None)
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert (f"  moved check Qto_BaseQuantities.Height -> "
            f"BIMForge_BaseQuantities.Height on IfcWall stem {WALL} (M.17)"
            in lines)
    assert (f"  kept check Qto_BaseQuantities.GrossVolume on IfcWall {WALL}: "
            f"{SKIPPED} (Qto_WallBaseQuantities.GrossVolume) (M.17)" in lines)
    assert not any("  " in line.strip() for line in lines)
    written = json.loads((tmp_path / "out.carry.json").read_text("utf-8"))
    assert written["moved"] == report.moved
