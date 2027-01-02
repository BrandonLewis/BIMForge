"""FormworkArea (G.8): a formed area a family or script supplies as form_sf,
written in BIMForge_BaseQuantities, pays form and strip items."""
from __future__ import annotations

import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.util.unit as uu  # noqa: E402

from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.primitives import Prism  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.bim import estimate5d  # noqa: E402
from bimforge.bim.ifc_takeoff import build_takeoff  # noqa: E402

#: the fixture's CRS is in US survey feet (EPSG 2226): a model square foot
#: is (1200 / 3937 m)^2, and the takeoff's SF is the international one
US_SF_TO_M2 = (1200.0 / 3937.0) ** 2
SF_TO_M2 = 0.09290304
L, T, H = 20.0, 1.0, 6.0                    # a 20 ft wall, 1 ft thick, 6 ft tall
FORM_SF = 2 * L * H                         # both sides formed (C = 2): 240 SF

MAP = {"project_ref": "fw", "codes": {"WALL": {"measures": [
    {"measure": "FormworkArea", "unit": "SF", "item_number": "wall.form"},
    {"measure": "GrossVolume", "unit": "CY", "item_number": "wall.pour"}]}}}
COSTS = {"WALL": {"cost": 1.0, "labor_hours": None,
                  "unit_price": {"wall.form": 10.0, "wall.pour": 500.0}}}


def _ifc(tmp_path, form_sf):
    ctx = ProjectContext(name="Formwork Fixture", schema="IFC4X3_ADD2",
                         epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
                         base_h=200.0, guid_ns=uuid.UUID(int=3322))
    m = StructureModel("fw", ctx)
    q = {"volume_cf": L * T * H}
    if form_sf is not None:
        q["form_sf"] = form_sf
    m.add(Element("Wall 1", ifc_class="IfcWall",
                  classifications=["WALL"],
                  geometry=Prism("Wall 1", [(0, 0), (L, 0), (L, T), (0, T)],
                                 z_bot=0.0, z_top=H), quantities=q))
    out = tmp_path / "fw.ifc"
    emit_ifc(m, str(out))
    return out


def _own(wall, name):
    return [q for rel in wall.IsDefinedBy
            if rel.is_a("IfcRelDefinesByProperties")
            and rel.RelatingPropertyDefinition.is_a("IfcElementQuantity")
            for q in rel.RelatingPropertyDefinition.Quantities if q.Name == name]


def test_form_sf_is_written_as_formworkarea_in_bimforge_basequantities(tmp_path):
    f = ifcopenshell.open(str(_ifc(tmp_path, FORM_SF)))
    (wall,) = f.by_type("IfcWall")
    sets = {rel.RelatingPropertyDefinition.Name: rel.RelatingPropertyDefinition
            for rel in wall.IsDefinedBy if rel.is_a("IfcRelDefinesByProperties")}
    (q,) = [q for q in sets["BIMForge_BaseQuantities"].Quantities
            if q.Name == "FormworkArea"]
    assert q.is_a("IfcQuantityArea")
    scale = uu.calculate_unit_scale(f, "AREAUNIT")
    assert q.AreaValue * scale == pytest.approx(FORM_SF * US_SF_TO_M2, rel=1e-9)
    # only there: no standard set states it too
    assert len(_own(wall, "FormworkArea")) == 1


def test_estimate5d_pays_a_form_item_by_the_elements_own_formworkarea(tmp_path):
    f = ifcopenshell.open(str(_ifc(tmp_path, FORM_SF)))
    estimate5d.embed_estimate(f, MAP, COSTS)
    (wall,) = f.by_type("IfcWall")
    (member,) = _own(wall, "FormworkArea")
    (form,) = [ci for ci in f.by_type("IfcCostItem")
               if ci.Identification == "wall.form"]
    (child,) = [o for rel in form.IsNestedBy for o in rel.RelatedObjects]
    # the cost item's quantity IS the wall's own FormworkArea
    assert [q.id() for q in child.CostQuantities] == [member.id()]
    (value,) = child.CostValues
    total = value.AppliedValue.wrappedValue * member.AreaValue
    # $10 an (international) SF x 240 model SF
    assert total == pytest.approx(10.0 * FORM_SF * US_SF_TO_M2 / SF_TO_M2, rel=1e-9)


def test_an_element_without_a_form_area_is_an_error_not_a_zero(tmp_path):
    f = ifcopenshell.open(str(_ifc(tmp_path, None)))
    with pytest.raises(ValueError, match="pays by FormworkArea but carries none"):
        estimate5d.embed_estimate(f, MAP, COSTS)


def test_the_takeoff_refuses_a_missing_form_area_on_either_path(tmp_path):
    path = str(_ifc(tmp_path, None))
    with pytest.raises(ValueError, match="'Wall 1' \\(code WALL\\) pays by FormworkArea"):
        build_takeoff(path, MAP)
    single = {"project_ref": "fw", "codes": {"WALL": {
        "measure": "FormworkArea", "unit": "SF", "item_number": "wall.form"}}}
    # the singular path does not fall back to GrossArea
    with pytest.raises(ValueError, match="pays by FormworkArea"):
        build_takeoff(path, single)


def test_the_takeoff_sums_formworkarea_in_sf(tmp_path):
    t, _warnings = build_takeoff(str(_ifc(tmp_path, FORM_SF)), MAP)
    (row,) = [r for r in t["rows"] if r.get("unit") == "SF"]
    assert row["quantity"] == pytest.approx(FORM_SF * US_SF_TO_M2 / SF_TO_M2, rel=1e-5)
