"""dxf2bim writes the standard sets (M.17): a column its
Qto_ColumnBaseQuantities, a slab its thickness as the standard Width, a
proxy BIMForge_BaseQuantities alone, and every element whose set was the
generic Qto_TakeoffBaseQuantities keeps it through the overlap release."""
import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
pytest.importorskip("shapely")

import ifcopenshell.util.element as ue  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from bimforge.bim import ifc_takeoff  # noqa: E402
from bimforge.bim.dxf2bim import Feature, build_ifc  # noqa: E402

COLUMN = {"GrossArea": 2.0, "Perimeter": 6.0, "Width": 3.0, "GrossVolume": 6.0}
SLAB = {"GrossArea": 2.0, "Perimeter": 6.0, "Width": 0.3, "GrossVolume": 0.6}
WALL = {"Length": 2.0, "Width": 0.2, "Height": 3.0, "GrossVolume": 1.2}


def _feature(cls, kind, measures, name):
    return Feature(layer="L", ifc_class=cls, predefined_type=None, kind=kind,
                   polygon=Polygon([(0, 0), (2, 0), (2, 1), (0, 1)]),
                   height=0.3, base_elevation=0.0, measures=dict(measures),
                   classification=None, properties={}, name=name)


def _build(tmp_path, schema):
    features = [_feature("IfcColumn", "area", COLUMN, "COL-1"),
                _feature("IfcSlab", "area", SLAB, "SLAB-1"),
                _feature("IfcBuildingElementProxy", "area", SLAB, "PROXY-1"),
                _feature("IfcWall", "linear", WALL, "WALL-1")]
    out = tmp_path / "m.ifc"
    build_ifc(features, {"project": {
        "schema": schema,
        "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"}}, str(out))
    return ifcopenshell.open(str(out))


def _sets(f):
    return {e.Name: {s: {n: v for n, v in q.items() if n != "id"}
                     for s, q in ue.get_psets(e, qtos_only=True).items()}
            for e in f.by_type("IfcElement")}


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_dxf2bim_writes_the_standard_sets(tmp_path, schema):
    model = _build(tmp_path, schema)
    got = _sets(model)
    col = got["COL-1"]
    assert set(col) == {"Qto_TakeoffBaseQuantities", "Qto_ColumnBaseQuantities",
                        "BIMForge_BaseQuantities"}
    assert col["Qto_TakeoffBaseQuantities"] == COLUMN
    assert col["Qto_ColumnBaseQuantities"] == {"GrossVolume": 6.0}
    assert col["BIMForge_BaseQuantities"] == {
        "GrossArea": 2.0, "Perimeter": 6.0, "Width": 3.0}
    # the slab's set always had the standard name: now standard names only,
    # its extrusion depth the standard Width
    assert got["SLAB-1"] == {"Qto_SlabBaseQuantities": SLAB}
    proxy = got["PROXY-1"]
    assert set(proxy) == {"Qto_TakeoffBaseQuantities", "BIMForge_BaseQuantities"}
    assert proxy["BIMForge_BaseQuantities"] == SLAB
    # a wall drawn as a line is a constant-section prism: its Width and
    # Height are the standard thickness and height
    assert got["WALL-1"] == {"Qto_WallBaseQuantities": WALL}
    # every old set's quantity is stated again: the readers price the new sets
    assert ifc_takeoff.states_new_sets(model)


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_what_the_table_leaves_moves_to_bimforge(tmp_path, schema):
    """An area wall's footprint and volume are standard, its Perimeter and
    Width BIMForge's; a linear slab's and a count's measures move too, and a
    slab's or a wall's set never had an old twin."""
    out = tmp_path / "m.ifc"
    build_ifc([_feature("IfcWall", "area", SLAB, "WALL-A"),
               _feature("IfcSlab", "linear", WALL, "SLAB-L"),
               _feature("IfcSlab", "count", {"Count": 1.0}, "SLAB-C"),
               _feature("IfcWall", "count", {"Count": 1.0}, "WALL-C")],
              {"project": {"schema": schema,
                           "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"}},
              str(out))
    got = _sets(ifcopenshell.open(str(out)))
    footprint = "GrossFootprintArea" if schema == "IFC4" else "GrossFootPrintArea"
    assert got["WALL-A"] == {
        "Qto_WallBaseQuantities": {footprint: 2.0, "GrossVolume": 0.6},
        "BIMForge_BaseQuantities": {"Perimeter": 6.0, "Width": 0.3}}
    # refinement 6 gives an area slab its Width: a linear slab's own
    # measures are not the standard ones, so they move
    assert got["SLAB-L"] == {
        "Qto_SlabBaseQuantities": {"GrossVolume": 1.2},
        "BIMForge_BaseQuantities": {"Length": 2.0, "Width": 0.2,
                                    "Height": 3.0}}
    assert got["SLAB-C"] == {"BIMForge_BaseQuantities": {"Count": 1}}
    assert got["WALL-C"] == {"BIMForge_BaseQuantities": {"Count": 1}}


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_a_count_is_written_whole(tmp_path, schema):
    """A hand-built Feature's count of 2.4 builds as before: the old set's
    as _add_quantities writes it, the new sets' rounded."""
    out = tmp_path / "m.ifc"
    build_ifc([_feature("IfcBuildingElementProxy", "count", {"Count": 2.4},
                        "PROXY-C"),
               _feature("IfcSlab", "count", {"Count": 2.4}, "SLAB-C")],
              {"project": {"schema": schema,
                           "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"}},
              str(out))
    got = _sets(ifcopenshell.open(str(out)))
    assert got["PROXY-C"]["BIMForge_BaseQuantities"] == {"Count": 2}
    assert got["PROXY-C"]["Qto_TakeoffBaseQuantities"] == {
        "Count": 2.4 if schema == "IFC4" else 2}
    assert got["SLAB-C"] == {"BIMForge_BaseQuantities": {"Count": 2}}


def test_the_standard_measures_are_in_the_files_units(tmp_path):
    """A drawing in feet is read into metres (extract_features scales it),
    and the standard sets carry those metres: place's ft_to_m stays 1."""
    ezdxf = pytest.importorskip("ezdxf")
    from bimforge.bim.dxf2bim import UNIT_TO_M, extract_features
    doc = ezdxf.new()
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10, 0), (10, 5), (0, 5)], close=True,
                       dxfattribs={"layer": "SLAB"})
    msp.add_line((0, 10), (20, 10), dxfattribs={"layer": "WALL"})
    dxf = tmp_path / "ft.dxf"
    doc.saveas(dxf)
    layers = {"SLAB": {"feature": "area", "ifc_class": "IfcSlab",
                       "height": 0.3},
              "WALL": {"feature": "linear", "ifc_class": "IfcWall",
                       "width": 0.2, "height": 3.0}}
    features = extract_features(str(dxf), layers, UNIT_TO_M["ft"])
    out = tmp_path / "m.ifc"
    build_ifc(features, {"project": {
        "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"},
        "units": {"dxf_length_unit": "ft"}}, str(out))
    got = {name.split("-")[0]: sets
           for name, sets in _sets(ifcopenshell.open(str(out))).items()}
    slab = got["SLAB"]["Qto_SlabBaseQuantities"]
    wall = got["WALL"]["Qto_WallBaseQuantities"]
    ft = 0.3048
    assert slab["GrossArea"] == pytest.approx(50 * ft * ft)
    assert slab["Perimeter"] == pytest.approx(30 * ft)
    assert slab["Width"] == pytest.approx(0.3)
    assert slab["GrossVolume"] == pytest.approx(50 * ft * ft * 0.3)
    assert wall["Length"] == pytest.approx(20 * ft)
    assert (wall["Width"], wall["Height"]) == (pytest.approx(0.2),
                                               pytest.approx(3.0))
    assert wall["GrossVolume"] == pytest.approx(20 * ft * 0.2 * 3.0)


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_a_wall_standard_case_layers_old_quantities_all_move(tmp_path,
                                                             schema):
    """A layer mapped to IfcWallStandardCase (IFC4's, deprecated but
    declared on IFC4X3) keeps Qto_TakeoffBaseQuantities through the
    overlap; qto_moves.json says where each of its quantities is now, and
    the element states it there with its value."""
    from bimforge.author.standard_qto import moved
    out = tmp_path / "m.ifc"
    build_ifc([_feature("IfcWallStandardCase", "linear", WALL, "WSC-L"),
               _feature("IfcWallStandardCase", "area", SLAB, "WSC-A")],
              {"project": {"schema": schema,
                           "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"}},
              str(out))
    model = ifcopenshell.open(str(out))
    got = _sets(model)
    for name in ("WSC-L", "WSC-A"):
        old = got[name]["Qto_TakeoffBaseQuantities"]
        assert old
        for q, value in old.items():
            dest = moved(schema, "IfcWallStandardCase",
                         f"Qto_TakeoffBaseQuantities.{q}")
            assert dest, (name, q)
            s, n = dest.split(".", 1)
            assert got[name][s][n] == pytest.approx(value), (name, q, dest)
