"""Each element's fingerprint, and a returned file's edits to our elements
reported by it (C.16)."""
import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api  # noqa: E402

from bimforge.bim import fingerprint  # noqa: E402
from bimforge.bim.carry_forward import carry_forward  # noqa: E402
from bimforge.bim.stable_ids import stable_id  # noqa: E402
from bimforge.bim.tests.test_carry_forward import _stamp  # noqa: E402
from bimforge.bim.tests.test_stable_ids import _one, _wall_file  # noqa: E402

run = ifcopenshell.api.run


def _walls(name_suffix=""):
    """Three walls, each placed, with a box body and a set of ours, each
    fingerprinted as the build does it."""
    f = _wall_file()
    ctx = run("context.add_context", f, context_type="Model")
    body = run("context.add_context", f, context_type="Model",
               context_identifier="Body", target_view="MODEL_VIEW", parent=ctx)
    for i, w in enumerate(f.by_type("IfcWall")):
        w.Name += name_suffix
        w.ObjectPlacement = f.createIfcLocalPlacement(
            None, f.createIfcAxis2Placement3D(
                f.createIfcCartesianPoint((10.0 * i, 0.0, 0.0))))
        shape = run("geometry.add_wall_representation", f, context=body,
                    length=10.0, height=3.0, thickness=0.3)
        run("geometry.assign_representation", f, product=w,
            representation=shape)
        pset = run("pset.add_pset", f, product=w, name="BIMForge_Dimensions")
        run("pset.edit_pset", f, pset=pset, properties={"Height": 3.0})
    for w in f.by_type("IfcWall"):
        fingerprint.write(f, w, lambda key: stable_id(f, key))
    return f


def _wall(f, n=0):
    return _one(f, "IfcWall", lambda e: e.Name.startswith(f"wall {n}"))


def _reread(f, tmp_path):
    path = tmp_path / "m.ifc"
    f.write(str(path))
    return ifcopenshell.open(str(path))


def test_a_written_and_reread_file_keeps_every_fingerprint(tmp_path):
    f = _reread(_walls(), tmp_path)
    assert [fingerprint.changes(w) for w in f.by_type("IfcWall")] == [[]] * 3
    stored = fingerprint.read(_wall(f))
    assert stored["Covers"] == ["BIMForge_Dimensions"]
    assert stored["Method"] == fingerprint.METHOD


@pytest.mark.parametrize("edit, part", [
    (lambda f, w: setattr(w, "Name", "wall 0 renamed"), "Attributes"),
    (lambda f, w: setattr(w.ObjectPlacement.RelativePlacement.Location,
                          "Coordinates", (1.0, 2.0, 0.0)), "Placement"),
    (lambda f, w: setattr(
        w.Representation.Representations[0].Items[0], "Depth", 4.0), "Shape"),
    (lambda f, w: run("pset.edit_pset", f, pset=f.by_id(
        ifcopenshell.util.element.get_psets(w)["BIMForge_Dimensions"]["id"]),
        properties={"Height": 3.5}), "Sets"),
    (lambda f, w: run("pset.remove_pset", f, product=w, pset=f.by_id(
        ifcopenshell.util.element.get_psets(w)["BIMForge_Dimensions"]["id"])),
     "Sets"),
])
def test_each_kind_of_edit_is_named(edit, part):
    import ifcopenshell.util.element  # noqa: F401
    f = _walls()
    w = _wall(f)
    edit(f, w)
    assert fingerprint.changes(w) == [part]


def test_a_set_added_later_is_not_an_edit():
    f = _walls()
    w = _wall(f)
    run("pset.add_pset", f, product=w, name="BIMForge_LinearReference")
    assert fingerprint.changes(w) == []


def test_no_fingerprint_reads_as_unknown_not_unchanged():
    f = _wall_file()
    assert fingerprint.changes(_wall(f)) is None


def test_an_edit_downstream_is_reported_and_a_spec_change_is_not():
    returned = _walls()
    oh = _stamp(returned)
    _wall(returned, 1).ObjectPlacement.RelativePlacement.Location.Coordinates = (
        99.0, 0.0, 0.0)
    returned.createIfcPropertySet("1PCnote000000000000000", oh, "Notes")
    # the source changed since the issue: every rebuilt wall is renamed
    rebuilt = _walls(name_suffix=" (rev B)")
    report = carry_forward(returned, rebuilt)
    assert [(m["name"], m["changed"], m["rebuilt"]) for m in report.modified] \
        == [("wall 1", ["Placement"], True)]
    assert report.unchecked == 0 and not report.not_returned


def test_ours_not_in_the_returned_file_are_listed():
    returned, rebuilt = _walls(), _walls()
    run("root.remove_product", returned, product=_wall(returned, 2))
    report = carry_forward(returned, rebuilt)
    assert [r["name"] for r in report.not_returned] == ["wall 2"]
    assert not report.modified


def test_a_file_from_before_fingerprints_is_counted_unchecked():
    report = carry_forward(_wall_file(), _wall_file())
    assert report.unchecked == 3 and not report.modified


def _split(f):
    """wall 0 split by a downstream tool: two pieces naming it as parent,
    each with its stations, contained in the storey's place, one with an
    approval on it."""
    oh = _stamp(f)
    parent = _wall(f)
    pieces = []
    for n, (a, b) in enumerate(((0.0, 100.0), (100.0, 600.0))):
        piece = f.createIfcWall(f"1PCpiece{n}0000000000000", oh, f"pipe {n}")
        pset = f.createIfcPropertySet(
            f"1PCsplit{n}0000000000000", oh, "ProjectCommand_Split", None, [
                f.createIfcPropertySingleValue(
                    "ParentGlobalId", None,
                    f.createIfcGloballyUniqueId(parent.GlobalId), None),
                f.createIfcPropertySingleValue(
                    "StationStart", None, f.createIfcLengthMeasure(a), None),
                f.createIfcPropertySingleValue(
                    "StationEnd", None, f.createIfcLengthMeasure(b), None)])
        f.createIfcRelDefinesByProperties(f"1PCdefsplit{n}0000000000",
                                          oh, None, None, [piece], pset)
        pieces.append(piece)
    proj = f.by_type("IfcProject")[0]
    site = f.createIfcSite("1PCsite000000000000000", oh, "site")
    f.createIfcRelAggregates("1PCagg0000000000000000", oh, None, None, proj,
                             [site])
    f.createIfcRelContainedInSpatialStructure(
        "1PCcontain000000000000", oh, None, None, pieces, site)
    asker, giver = (f.createIfcOrganization(Name=n) for n in ("Sub", "Owner"))
    approval = f.createIfcApproval("04-01", "Cut", "split", None, None, None,
                                   None, asker, giver)
    f.createIfcRelAssociatesApproval("1PCapprove000000000000", oh, "Cut", None,
                                     [pieces[0]], approval)
    return pieces


def test_a_split_piece_is_held_back_and_proposed():
    returned, rebuilt = _walls(), _walls()
    _split(returned)
    report = carry_forward(returned, rebuilt)
    for gid in ("1PCpiece00000000000000", "1PCpiece10000000000000",
                "1PCsplit00000000000000", "1PCcontain000000000000"):
        with pytest.raises(RuntimeError):
            rebuilt.by_guid(gid)
    assert [(p["name"], p["parent"]["name"], p["set"], p["station_start"],
             p["station_end"]) for p in report.proposed] == [
        ("pipe 0", "wall 0", "ProjectCommand_Split", 0.0, 100.0),
        ("pipe 1", "wall 0", "ProjectCommand_Split", 100.0, 600.0)]
    # the approval on a piece has nothing left to relate
    assert [d["global_id"] for d in report.dropped] == ["1PCapprove000000000000"]
    # the site it added is carried as before; our parent is untouched
    assert rebuilt.by_guid("1PCsite000000000000000") is not None
    assert not report.modified and len(rebuilt.by_type("IfcWall")) == 3


def test_a_piece_naming_no_element_of_ours_is_carried():
    returned, rebuilt = _walls(), _walls()
    oh = _stamp(returned)
    piece = returned.createIfcWall("1PCloose00000000000000", oh, "loose")
    pset = returned.createIfcPropertySet(
        "1PClooseset00000000000", oh, "ProjectCommand_Split", None, [
            returned.createIfcPropertySingleValue(
                "ParentGlobalId", None,
                returned.createIfcGloballyUniqueId("0000000000000000000000"),
                None)])
    returned.createIfcRelDefinesByProperties("1PCloosedef00000000000", oh,
                                             None, None, [piece], pset)
    report = carry_forward(returned, rebuilt)
    assert not report.proposed
    assert rebuilt.by_guid("1PCloose00000000000000") is not None
