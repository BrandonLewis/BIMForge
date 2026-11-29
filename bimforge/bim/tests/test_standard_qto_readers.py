"""Readers after M.17: a file with all three sets (this release's) and one
with the new sets alone (the next release's) give one takeoff and one
model-elements plan; a name several sets state is read from the standard
set first, then BIMForge_BaseQuantities, then the old generic set."""
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402

from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.primitives import Prism  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.author.standard_qto import LEGACY_SETS  # noqa: E402

TMAP = {"codes": {
    "W": {"measure": "GrossArea", "unit": "SF", "item_number": "10"},
    "F": {"measure": "GrossVolume", "unit": "CY", "item_number": "20"}}}


def _built(tmp_path):
    ctx = ProjectContext(name="readers", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=171))
    m = StructureModel("readers", ctx)
    stem = Prism("stem", [(0, 0), (20, 0), (20, 1), (0, 1)], 0.0, 8.0)
    m.add(Element.from_geometry("stem", stem, ifc_class="IfcWall",
                                classifications=["W"]))
    ftg = Prism("footing", [(0, -2), (20, -2), (20, 3), (0, 3)], -1.0, 0.0)
    m.add(Element.from_geometry("footing", ftg, ifc_class="IfcFooting",
                                classifications=["F"],
                                quantities={"surface_sf": 150.0}))
    out = tmp_path / "readers.ifc"
    emit_ifc(m, str(out))
    return out


def _without(path, drop):
    """The file at `path` with the quantity sets `drop(name)` picks removed."""
    f = ifcopenshell.open(str(path))
    for rel in list(f.by_type("IfcRelDefinesByProperties")):
        d = rel.RelatingPropertyDefinition
        if d.is_a("IfcElementQuantity") and drop(d.Name):
            quantities = list(d.Quantities or ())
            f.remove(rel)
            f.remove(d)
            for q in quantities:
                f.remove(q)
    return f


def _takeoff(f):
    from bimforge.bim.ifc_takeoff import _build_takeoff
    takeoff, _ = _build_takeoff(f, TMAP)
    return takeoff


def _rows(f):
    return {r["cost_code"]: (r["quantity"], r["unit"],
                             [(e["global_id"], e["value_si"], e["measure"])
                              for e in r["elements"]])
            for r in _takeoff(f)["rows"]}


def _named(rows, code, measure):
    """`rows` with the elements of `code` recording `measure`."""
    q, unit, els = rows[code]
    return {**rows, code: (q, unit, [(g, v, measure) for g, v, _ in els])}


def test_the_takeoff_is_the_same_from_all_three_sets_and_the_new_alone(
        tmp_path):
    path = _built(tmp_path)
    every = _rows(ifcopenshell.open(str(path)))
    assert every["W"][2][0][2] == "GrossArea"
    # an element entry records the name it was read under, as for the other
    # aliases (a declared Weight read as GrossWeight): a wall with the new
    # sets alone states its GrossArea as the standard GrossFootPrintArea
    assert _rows(_without(path, lambda n: n in LEGACY_SETS)) == \
        _named(every, "W", "GrossFootPrintArea")
    assert _rows(_without(path, lambda n: n not in LEGACY_SETS)) == every
    # a wall's GrossArea is its standard GrossFootPrintArea
    assert every["W"][0] == pytest.approx(20.0, rel=1e-4)
    assert every["F"][0] == pytest.approx(100.0 / 27.0, rel=1e-4)


def test_model_elements_names_the_new_set_as_source(tmp_path):
    from bimforge.bim.model_elements import plan_modelled_elements
    path = _built(tmp_path)

    def plan(f):
        return {e["name"]: e["quantities"]
                for e in plan_modelled_elements(f)["elements"]}
    every = plan(ifcopenshell.open(str(path)))
    assert every["stem"]["concrete_cy"]["source"] == \
        "Qto_WallBaseQuantities.GrossVolume"
    assert every["footing"]["concrete_cy"]["source"] == \
        "Qto_FootingBaseQuantities.GrossVolume"
    assert plan(_without(path, lambda n: n in LEGACY_SETS)) == every


def test_form_area_follows_an_old_name_to_its_new_set(tmp_path):
    from bimforge.bim.model_elements import plan_modelled_elements
    path = _built(tmp_path)

    def form(f, what):
        (ftg,) = [e for e in plan_modelled_elements(f, form_area=what)
                  ["elements"] if e["name"] == "footing"]
        return ftg["quantities"]["form_contact_sf"]
    old = form(ifcopenshell.open(str(path)), "Qto_BaseQuantities.OuterSurfaceArea")
    assert old["source"] == "Qto_BaseQuantities.OuterSurfaceArea"
    new_only = _without(path, lambda n: n in LEGACY_SETS)
    moved = form(new_only, "Qto_BaseQuantities.OuterSurfaceArea")
    assert moved["source"] == "BIMForge_BaseQuantities.OuterSurfaceArea"
    assert moved["value"] == old["value"]
    bare = form(new_only, "OuterSurfaceArea")
    assert bare["source"] == "BIMForge_BaseQuantities.OuterSurfaceArea"


def _three_lengths():
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall",
                                               name="W")
    for name, length in (("Qto_WallBaseQuantities", 2.0),
                         ("Qto_BaseQuantities", 1.0),
                         ("BIMForge_BaseQuantities", 3.0)):
        qto = ifcopenshell.api.pset.add_qto(f, product=wall, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                       properties={"Length": length})
    return f, wall


def test_the_standard_set_wins_a_repeated_name():
    from bimforge.bim.ifc2gis import _quantities
    from bimforge.bim.ifc_takeoff import quantities_of, set_rank
    f, wall = _three_lengths()
    assert quantities_of(wall)["Length"] == 2.0
    assert _quantities(wall, 1.0)["Length"] == 2.0
    assert [set_rank(n) for n in ("Qto_BaseQuantities",
                                  "Qto_TakeoffBaseQuantities",
                                  "BIMForge_BaseQuantities",
                                  "Qto_WallBaseQuantities",
                                  "Qto_BodyGeometryValidation")] == \
        [0, 0, 1, 2, 0]


def test_a_body_check_set_does_not_tie_with_the_standard_set():
    from bimforge.bim.ifc_takeoff import quantities_of
    f, wall = _three_lengths()
    qto = ifcopenshell.api.pset.add_qto(f, product=wall,
                                        name="Qto_BodyGeometryValidation")
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={"Length": 9.0})
    assert quantities_of(wall)["Length"] == 2.0


def test_a_takeoff_of_the_overlap_file_checks_against_the_new_sets_alone(
        tmp_path):
    from bimforge.bim.takeoff_check import check_takeoff
    path = _built(tmp_path)
    takeoff = _takeoff(ifcopenshell.open(str(path)))
    new_only = _without(path, lambda n: n in LEGACY_SETS)
    record = check_takeoff(new_only, takeoff)
    assert record["changed"] == []
    assert all(r["agrees"] for r in record["rows"])


def test_the_takeoff_reads_the_standard_names_it_could_not_before():
    from bimforge.bim.ifc_takeoff import MEASURE_DIM, resolve_measure
    for name in ("Depth", "Thickness"):
        assert MEASURE_DIM[name] == "length"
    for name in ("UndisturbedVolume", "CompactedVolume", "LooseVolume"):
        assert MEASURE_DIM[name] == "volume"
    assert MEASURE_DIM["Weight"] == "mass"
    assert resolve_measure({"GrossFootPrintArea": 1.0}, "GrossArea") == \
        "GrossFootPrintArea"
    assert resolve_measure({"GrossFootprintArea": 1.0}, "GrossArea") == \
        "GrossFootprintArea"
