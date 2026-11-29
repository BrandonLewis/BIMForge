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


def _build(tmp_path, schema, unit="mm"):
    features = [_feature("IfcColumn", "area", COLUMN, "COL-1"),
                _feature("IfcSlab", "area", SLAB, "SLAB-1"),
                _feature("IfcBuildingElementProxy", "area", SLAB, "PROXY-1"),
                _feature("IfcWall", "linear", WALL, "WALL-1")]
    out = tmp_path / "m.ifc"
    build_ifc(features, {"project": {
        "schema": schema,
        "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"},
        "units": {"dxf_length_unit": unit}}, str(out))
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


def test_the_standard_measures_are_in_the_files_units(tmp_path):
    """A feature's measures are already metres (extract_features scales
    them), so the ones given as the standard set's are written as they are,
    whatever the drawing's unit: place's ft_to_m stays 1."""
    for unit in ("mm", "ft"):
        sub = tmp_path / unit
        sub.mkdir()
        got = _sets(_build(sub, "IFC4X3_ADD2", unit))
        assert got["SLAB-1"]["Qto_SlabBaseQuantities"]["Width"] == 0.3
        assert got["WALL-1"]["Qto_WallBaseQuantities"]["Width"] == 0.2
        assert got["WALL-1"]["Qto_WallBaseQuantities"]["Height"] == 3.0
