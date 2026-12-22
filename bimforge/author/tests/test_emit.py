"""Emitters: takeoff round-trip, georef, GUID/byte determinism, DXF, QTO."""
import uuid

import pytest

pytest.importorskip("ifcopenshell")

from bimforge.author.emit_dxf import emit_dxf
from bimforge.author.emit_ifc import (DuplicateGuidError, GeoreferenceError,
                                      emit_ifc, plan_dims_ft)
from bimforge.author.gate import run_post, run_pre
from bimforge.author.model import Element, StructureModel
from bimforge.author.annotate import AnnotationPlan
from bimforge.author.paycodes import apply as pc_apply
from bimforge.author.paycodes import from_dict
from bimforge.author.primitives import Bolt, Fill, Prism
from bimforge.author.project import ProjectContext

PC = from_dict({
    "project_ref": "fixture",
    "rules": [
        {"match": "(?i)footing", "ifc_class": "IfcFooting", "group": "ftg"},
        {"match": "(?i)anchor bolt", "group": "bolt"},
    ],
    "groups": {"ftg": {"measure": "GrossVolume"},
               "bolt": {"measure": "Count"}},
    "codes": {
        "F-CONC": {"group": "ftg", "measure": "GrossVolume", "unit": "CY",
                   "item_number": "0040", "description": "Fixture footings"},
        "B-AB": {"group": "bolt", "measure": "Count", "unit": "EA",
                 "elements_carry_weight": True},
    },
})


def test_emit_ifc_classifies_under_paycodes_identity(tmp_path):
    import dataclasses

    import ifcopenshell

    m = _fixture_model()
    mf_pc = dataclasses.replace(PC, source_system="MasterFormat", edition="2020")
    out = tmp_path / "mf.ifc"
    emit_ifc(m, str(out), mf_pc)
    f = ifcopenshell.open(str(out))
    cls = f.by_type("IfcClassification")
    assert len(cls) == 1
    assert cls[0].Name == "MasterFormat"
    assert cls[0].Edition == "2020"
    assert cls[0].Source == "CSI/CSC"      # the system's publisher
    # per-code references still emit under that classification
    refs = f.by_type("IfcClassificationReference")
    assert refs and all(r.ReferencedSource == cls[0] for r in refs)


def test_emit_ifc_handles_geometryless_none_sentinel(tmp_path):
    """emit_ifc must treat a geometry={"kind":"none"} element as shape-less
    (exactly like geometry=None), not raise KeyError on an unknown 'none'
    geometry kind. (#255)"""
    import ifcopenshell

    m = _fixture_model()
    m.add(Element("PS-1 headwall reinforcing", ifc_class="IfcReinforcingBar",
                  geometry={"kind": "none"},
                  quantities={"length_ft": 4.0, "weight_lb": 12.0}))
    out = tmp_path / "none.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    bars = f.by_type("IfcReinforcingBar")
    assert len(bars) == 1
    assert bars[0].Representation is None        # shape-less, no crash


def test_emit_ifc_defaults_to_bidschedule_without_identity(tmp_path):
    import ifcopenshell

    m = _fixture_model()
    out = tmp_path / "bs.ifc"
    emit_ifc(m, str(out), PC)  # PC leaves source_system/edition at their defaults
    f = ifcopenshell.open(str(out))
    cls = f.by_type("IfcClassification")
    assert len(cls) == 1
    assert cls[0].Name == "BidSchedule"
    assert not cls[0].Edition  # unchanged from historical output
    assert cls[0].Source == "Project pay codes"


def test_emit_ifc_writes_an_explicit_classification_source(tmp_path):
    import dataclasses

    import ifcopenshell

    out = tmp_path / "src.ifc"
    emit_ifc(_fixture_model(), str(out),
             dataclasses.replace(PC, source="Caltrans", edition="2024"))
    (cls,) = ifcopenshell.open(str(out)).by_type("IfcClassification")
    assert (cls.Name, cls.Source, cls.Edition) == ("BidSchedule", "Caltrans", "2024")


def _fixture_model():
    # The apostrophe in the project name is deliberate: it regression-tests
    # SPF string escaping end-to-end (spec lesson row: an unescaped quote once
    # silently corrupted a hand-authored STEP entity).
    ctx = ProjectContext(name="Fixture Structure (Smith's Crossing)", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID("6b1f3c8e-5a2d-4e77-9c31-0b2f4a6d8e10"))
    m = StructureModel("fixture", ctx)
    for i, x in enumerate((0.0, 90.0)):
        p = Prism(f"PS-{i+1} footing", [(-2, -2), (2, -2), (2, 2), (-2, 2)],
                  z_bot=0.0, z_top=2.0, ifc="IfcFooting")
        m.add(Element.from_geometry(p.name, p, ifc_class="IfcFooting", x_ft=x))
    bolt = Bolt("anchor bolt", 0.75, 18.0, count=4, nuts=2)
    m.add(Element("PS-1 anchor bolt", ifc_class="IfcMechanicalFastener",
                  geometry={"kind": "rod", "units": "in", "axis": "z",
                            "radius": 0.375, "length": 18.0, "segments": 32,
                            "centres": [(3, 10.5, 9), (-3, 10.5, 9),
                                        (3, -10.5, 9), (-3, -10.5, 9)]},
                  quantities={"count": 4, "length_ft": 18.0 / 12.0 * 4,
                              "weight_lb": bolt.weight_lb}))
    pc_apply(m, PC)
    return m


def test_pre_gate_passes_and_refuse_local(tmp_path):
    m = _fixture_model()
    assert run_pre(m, PC).passed
    local = StructureModel("x", ProjectContext(name="x", guid_ns=uuid.UUID(int=2)))
    with pytest.raises(GeoreferenceError, match="allow_local"):
        emit_ifc(local, str(tmp_path / "x.ifc"))


def test_emit_ifc_rejects_guid_key_collisions(tmp_path):
    """Carry-forward from the Task 2 review: StructureModel.add dedupes
    elements by NAME only, so an explicit guid_key override on two
    differently-named elements collides silently unless emit_ifc checks."""
    ctx = ProjectContext(name="dup", epsg=2226, guid_ns=uuid.UUID(int=3))
    m = StructureModel("dup", ctx)
    m.add(Element("footing A", ifc_class="IfcFooting", guid_key="shared/key"))
    m.add(Element("footing B", ifc_class="IfcFooting", guid_key="shared/key"))
    with pytest.raises(DuplicateGuidError, match="footing A") as exc:
        emit_ifc(m, str(tmp_path / "dup.ifc"))
    assert "footing B" in str(exc.value)
    assert not (tmp_path / "dup.ifc").exists()


def test_emit_ifc_rejects_element_annotation_guid_collisions(tmp_path):
    ctx = ProjectContext(name="dup", epsg=2226, guid_ns=uuid.UUID(int=31))
    m = StructureModel("dup", ctx)
    m.add(Element("footing A", ifc_class="IfcFooting",
                  guid_key="annotation/0/Stationing"))
    m.annotations.append(
        AnnotationPlan(stamps={"tick": [[(-1.0, 0.0), (1.0, 0.0)]]},
                       instances=[], name="Stationing"))
    with pytest.raises(DuplicateGuidError, match="footing A") as exc:
        emit_ifc(m, str(tmp_path / "dup.ifc"))
    assert "annotation Stationing" in str(exc.value)
    assert not (tmp_path / "dup.ifc").exists()


def test_emit_ifc_rejects_assembly_guid_collisions(tmp_path):
    """Assemblies share the keyed-GlobalId space too: an element whose explicit
    guid_key resolves to `assembly/<name>` collides with that assembly."""
    ctx = ProjectContext(name="dup", epsg=2226, guid_ns=uuid.UUID(int=32))
    m = StructureModel("dup", ctx)
    m.add(Element("footing A", ifc_class="IfcFooting", guid_key="assembly/rig"))
    m.add(Element("post", ifc_class="IfcColumn"))
    m.assemblies["rig"] = ["post"]
    with pytest.raises(DuplicateGuidError, match="assembly rig"):
        emit_ifc(m, str(tmp_path / "dup.ifc"))
    assert not (tmp_path / "dup.ifc").exists()


def test_emit_ifc_round_trips_through_build_takeoff(tmp_path):
    import ifcopenshell
    from bimforge.bim.ifc_takeoff import build_takeoff
    m = _fixture_model()
    out = tmp_path / "fixture.ifc"
    emit_ifc(m, str(out), PC)
    takeoff, warnings = build_takeoff(str(out), PC.takeoff_map(m.codes_used()))
    rows = {r["cost_code"]: r for r in takeoff["rows"]}
    # two 4x4x2 footings -> 64 cf = 2.3704 CY
    assert rows["F-CONC"]["quantity"] == pytest.approx(64.0 / 27.0, rel=1e-4)
    assert rows["F-CONC"]["unit"] == "CY"
    assert rows["F-CONC"]["item_number"] == "0040"
    assert rows["B-AB"]["quantity"] == pytest.approx(4.0)
    assert rows["B-AB"]["unit"] == "EA"
    # georef: base written in CRS units, scale converts model metres back
    f = ifcopenshell.open(str(out))
    conv = f.by_type("IfcMapConversion")[0]
    assert conv.Eastings == pytest.approx(6_594_000.0)
    assert conv.Northings == pytest.approx(1_943_000.0)
    assert conv.Scale == pytest.approx(1.0 / m.ctx.ft_to_m)
    assert f.by_type("IfcProjectedCRS")[0].Name == "EPSG:2226"
    # #58: the CRS states its unit, and its datum from the EPSG registry
    # when the spec gives none
    crs = f.by_type("IfcProjectedCRS")[0]
    assert crs.MapUnit.Name == "US survey foot"
    assert crs.GeodeticDatum == (m.ctx.geodetic_datum
                                 or "North American Datum 1983")
    # L x W invariant on the emitted Qto (contract: L*W == GrossArea)
    from bimforge.bim.ifc_takeoff import quantities_of
    el = [e for e in f.by_type("IfcFooting")][0]
    q = quantities_of(el)
    assert q["Length"] * q["Width"] == pytest.approx(q["GrossArea"], rel=1e-9)
    assert q["Height"] * q["GrossArea"] == pytest.approx(q["GrossVolume"], rel=1e-9)


def test_emit_ifc_solid_tube_uses_circle_profile(tmp_path):
    """wall == r_outer is a solid cylinder (a boolean void tool, e.g. the
    headwall pipe opening); IfcCircleHollowProfileDef requires
    WallThickness < Radius, so the emitter must fall back to the solid
    IfcCircleProfileDef there."""
    import ifcopenshell
    ctx = ProjectContext(name="tubes", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=7))
    m = StructureModel("tubes", ctx)
    tube = {"kind": "tube", "units": "ft", "x0": 0.0, "length": 4.0,
            "cz": 1.0, "r_outer": 1.0, "axis": "x"}
    m.add(Element("hollow pipe", ifc_class="IfcPipeSegment",
                  geometry={**tube, "wall": 0.25}))
    m.add(Element("solid plug", ifc_class="IfcBuildingElementProxy",
                  geometry={**tube, "wall": 1.0}))
    out = tmp_path / "t.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    hollow = f.by_type("IfcCircleHollowProfileDef")
    assert len(hollow) == 1
    assert hollow[0].WallThickness < hollow[0].Radius
    assert len(f.by_type("IfcCircleProfileDef", include_subtypes=False)) == 1


def test_emit_ifc_is_byte_deterministic(tmp_path):
    m1, m2 = _fixture_model(), _fixture_model()
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(m1, str(a), PC)
    emit_ifc(m2, str(b), PC)
    ca, cb = a.read_bytes(), b.read_bytes()
    assert ca == cb


def _voids_assembly_model():
    """One element voided by an opening + a two-member IfcElementAssembly —
    the relationship paths Task 9's families populate."""
    ctx = ProjectContext(name="Voids Fixture", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID("2c9d4a1b-7e35-4f08-8a66-1d3b5c7e9f21"))
    m = StructureModel("voids", ctx)
    for i, x in enumerate((0.0, 40.0)):
        p = Prism(f"WW-{i+1} footing", [(-3, -3), (3, -3), (3, 3), (-3, 3)],
                  z_bot=0.0, z_top=2.0, ifc="IfcFooting")
        m.add(Element.from_geometry(p.name, p, ifc_class="IfcFooting", x_ft=x))
    sleeve = Element("WW-1 sleeve opening",
                     geometry={"kind": "prism", "units": "ft",
                               "base": [(-0.5, -0.5), (0.5, -0.5),
                                        (0.5, 0.5), (-0.5, 0.5)],
                               "z_bot": 0.5, "z_top": 1.5})
    m.openings.append(("WW-1 footing", sleeve))
    m.assemblies["footing group"] = ["WW-1 footing", "WW-2 footing"]
    return m


def test_emit_ifc_openings_assembly_topology_and_determinism(tmp_path):
    """The generic relationship sort protects the openings/assembly paths:
    two separately-built file objects are byte-identical, AND the topology is
    right by GlobalId — the void links the right host/opening, the assembly
    aggregate carries exactly its two members."""
    import ifcopenshell
    m1, m2 = _voids_assembly_model(), _voids_assembly_model()
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(m1, str(a))
    emit_ifc(m2, str(b))
    assert a.read_bytes() == b.read_bytes()

    f = ifcopenshell.open(str(a))
    guid = m1.ctx.guid
    voids = f.by_type("IfcRelVoidsElement")
    assert len(voids) == 1
    assert voids[0].RelatingBuildingElement.GlobalId == guid("element/WW-1 footing")
    assert voids[0].RelatedOpeningElement.GlobalId == guid("element/WW-1 sleeve opening")
    asms = f.by_type("IfcElementAssembly")
    assert len(asms) == 1
    assert asms[0].GlobalId == guid("assembly/footing group")
    aggs = [r for r in f.by_type("IfcRelAggregates")
            if r.RelatingObject == asms[0]]
    assert len(aggs) == 1
    assert {o.GlobalId for o in aggs[0].RelatedObjects} == {
        guid("element/WW-1 footing"), guid("element/WW-2 footing")}


def test_project_context_defaults_to_ifc4x3_with_ifc4_opt_out(tmp_path):
    """#332 reverses #133's default: IFC4X3_ADD2 is the civil schema
    (IfcAlignment, the facility tree, IfcEarthworksFill) and the only one that
    can carry an alignment-swept solid. #133's reason still holds for the
    opt-out — Navisworks, Revit, Solibri, BIMcollab and most browser viewers
    open IFC4X3 as an empty model with no error — so `schema: IFC4` must keep
    working, and the emitted file must honour whichever is chosen.
    """
    import ifcopenshell
    assert ProjectContext(name="x", guid_ns=uuid.UUID(int=1)).schema == \
        "IFC4X3_ADD2"
    spec = ProjectContext.from_spec(
        {"name": "x", "guid_ns": "00000000-0000-0000-0000-000000000001"})
    assert spec.schema == "IFC4X3_ADD2"
    opt_out = ProjectContext.from_spec(
        {"name": "x", "guid_ns": "00000000-0000-0000-0000-000000000001",
         "schema": "IFC4"})
    assert opt_out.schema == "IFC4"

    m = _fixture_model()
    assert m.ctx.schema == "IFC4X3_ADD2"
    out = tmp_path / "s.ifc"
    emit_ifc(m, str(out), PC)
    assert ifcopenshell.open(str(out)).schema_identifier == "IFC4X3_ADD2"


def _offset_void_model(y0: float):
    """A wall voided by a pipe sleeve, BOTH placed at y = `y0`.

    The issue #131 field case reduced: two identical Caltrans dual-pipe
    headwalls in one family, the second offset down the culvert run. The
    declared volume is net of the sleeve, so any emitter that leaves the void
    behind at y = 0 reports the GROSS volume and the gate catches it.
    """
    ctx = ProjectContext(name="Offset Voids", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID("9f2e7c41-3b6a-4d95-8e02-5a7c1f3b9d64"))
    m = StructureModel("offset voids", ctx)
    wall_base = [(-4, -1), (4, -1), (4, 1), (-4, 1)]
    gross_cf = 8.0 * 2.0 * 6.0                       # 8 x 2 plan, 6 tall
    sleeve_cf = 1.0 * 2.0 * 2.0                      # 1 wide, through the 2 ft
    #                                                  thickness, 2 tall
    m.add(Element("headwall", ifc_class="IfcWall", y_ft=y0,
                  geometry={"kind": "prism", "units": "ft", "base": wall_base,
                            "z_bot": 0.0, "z_top": 6.0},
                  quantities={"volume_cf": gross_cf - sleeve_cf}))
    m.openings.append(("headwall", Element(
        "headwall sleeve", y_ft=y0,
        geometry={"kind": "prism", "units": "ft",
                  "base": [(-0.5, -1), (0.5, -1), (0.5, 1), (-0.5, 1)],
                  "z_bot": 2.0, "z_top": 4.0})))
    return m


def test_emit_ifc_applies_an_opening_elements_placement(tmp_path):
    """Issue #131: emit_ifc built openings with `root.create_entity` and never
    read the opening Element's x_ft/y_ft/z_ft, so a void stayed at the origin
    while its host moved. Regular elements honoured those fields all along.
    """
    import ifcopenshell
    import ifcopenshell.util.placement
    m = _offset_void_model(35.0)
    out = tmp_path / "v.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    op = f.by_type("IfcOpeningElement")[0]
    mtx = ifcopenshell.util.placement.get_local_placement(op.ObjectPlacement)
    assert mtx[1, 3] == pytest.approx(35.0 * m.ctx.ft_to_m)
    # and it still voids the right host
    assert op.VoidsElements[0].RelatingBuildingElement.Name == "headwall"


def test_emit_ifc_and_emit_step_agree_on_an_offset_void(tmp_path):
    """The half of #131 that mattered most: after setting y_ft on the opening,
    emit_step's true-volume check passed while emit_ifc's mesh check still
    failed — the two emitters disagreed about the same model. Both legs of
    the post-emit gate must now pass on the same offset-void model.
    """
    m = _offset_void_model(35.0)
    ifc = tmp_path / "agree.ifc"
    emit_ifc(m, str(ifc))
    rep = run_post(m, {"ifc": str(ifc)})
    assert rep.passed, rep.format("post")

    b3d = pytest.importorskip("build123d")     # noqa: F841 - [solids] extra
    from bimforge.author.emit_step import true_volume_check
    assert true_volume_check(m, {}) == []


def test_base_quantities_declared_length_keeps_lxw_equals_area():
    """A declared length_ft overrides the perimeter-derived Length (#252), but
    Width must then be recomputed from the area so L x W == GrossArea still
    holds — otherwise check_lxw_volume fails on any element that carries both a
    real footprint area and a declared pay length."""
    from bimforge.author.emit_ifc import base_quantities
    el = Element("footprint", classifications=["F"], quantities={
        "area_sf": 40.0, "length_ft": 10.0, "perimeter_ft": 28.0,
        "volume_cf": 80.0})
    q = {name: val for _entity, name, val in base_quantities(el, ft_to_m=1.0)}
    assert q["Length"] == pytest.approx(10.0)          # the declared pay length
    assert q["Width"] == pytest.approx(4.0)            # area / length, not perim
    assert q["Length"] * q["Width"] == pytest.approx(q["GrossArea"])


def test_section_prism_section_area_is_not_the_footprint():
    """SectionPrism.area_sf is the CROSS-SECTION (volume = area x length). A
    1 x 1 ft beam 36 ft long used to emit Width 0.03 ft and Height 36 ft,
    because from_geometry exported the section as area_sf and the emitter read
    it as the plan footprint, dividing it by the declared pay length (#371).
    The section must stay out of the element's area_sf, and with L and W
    declared the footprint is L x W, keeping both invariants."""
    from bimforge.author.emit_ifc import base_quantities
    from bimforge.author.primitives import SectionPrism
    beam = SectionPrism("beam", [(-0.5, 0.0), (0.5, 0.0), (0.5, 1.0), (-0.5, 1.0)], 36.0)
    el = Element.from_geometry("beam", beam, ifc_class="IfcBeam",
                               quantities={"length_ft": 36.0, "width_ft": 1.0, "height_ft": 1.0})
    assert "area_sf" not in el.quantities
    assert el.quantities["volume_cf"] == pytest.approx(36.0)
    q = {name: val for _entity, name, val in base_quantities(el, ft_to_m=1.0)}
    assert q["Length"] == pytest.approx(36.0)
    assert q["Width"] == pytest.approx(1.0)
    assert q["Height"] == pytest.approx(1.0)
    assert q["GrossArea"] == pytest.approx(36.0)          # the footprint, L x W
    assert q["Height"] * q["GrossArea"] == pytest.approx(q["GrossVolume"])
    # an explicit footprint still wins over the derived one
    el2 = Element.from_geometry("beam", beam, ifc_class="IfcBeam",
                                quantities={"length_ft": 36.0, "width_ft": 1.0, "area_sf": 36.0})
    assert el2.quantities["area_sf"] == 36.0


def test_emit_ifc_prism_per_vertex_bottom_meshes_the_wedge(tmp_path):
    """A Prism carrying a per-vertex `bottom_z` (sloping floor) has no uniform
    sweep depth, so emit_ifc must build the triangulated B-rep — the same path
    a per-vertex `top_z` takes — and the read-back GrossVolume must equal the
    analytic wedge. The post-emit mesh gate must also pass. (#251)"""
    import ifcopenshell
    from bimforge.bim.ifc_takeoff import quantities_of
    ctx = ProjectContext(name="wedge", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=13))
    m = StructureModel("wedge", ctx)
    base = [(0, 0), (10, 0), (10, 2), (0, 2)]
    p = Prism("wedge", base, z_bot=0.0, z_top=4.0,       # depth 4 -> 2, mean 3
              bottom_z=[0.0, 2.0, 2.0, 0.0], ifc="IfcWall")
    m.add(Element.from_geometry("wedge", p, ifc_class="IfcWall"))
    out = tmp_path / "wedge.ifc"
    emit_ifc(m, str(out))
    # A faceted B-rep, not a uniform extrude, carries the wedge:
    f = ifcopenshell.open(str(out))
    assert not f.by_type("IfcExtrudedAreaSolid")
    assert f.by_type("IfcFacetedBrep")
    q = quantities_of(f.by_type("IfcWall")[0])
    # Qto is in model units (metres): 60 cf * (ft->m)^3.
    assert q["GrossVolume"] == pytest.approx(60.0 * ctx.ft_to_m ** 3, rel=1e-6)
    assert run_post(m, {"ifc": str(out)}).passed


def test_emit_ifc_tube_honours_a_y_origin(tmp_path):
    """The second half of #131: the tube branch hard-coded the Y component of
    its placement, so a Y-axis tube always swept world-Y FROM ZERO and the
    geometry dict exposed no y-origin key beside `x0`. Both emitters now read
    `y0` (default 0.0, so every existing dict is untouched)."""
    import ifcopenshell
    ctx = ProjectContext(name="ytube", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=11))
    m = StructureModel("ytube", ctx)
    m.add(Element("y sleeve", ifc_class="IfcPipeSegment",
                  geometry={"kind": "tube", "units": "ft", "axis": "y",
                            "x0": 2.0, "y0": 7.0, "cz": 1.5,
                            "r_outer": 0.5, "wall": 0.5, "length": 4.0}))
    out = tmp_path / "y.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    loc = f.by_type("IfcExtrudedAreaSolid")[0].Position.Location.Coordinates
    k = ctx.ft_to_m
    assert loc == pytest.approx((2.0 * k, 7.0 * k, 1.5 * k))


def test_emit_step_tube_honours_the_same_y_origin():
    """Companion to the IFC assertion: the STEP emitter reads `y0` too, so the
    two never disagree about where a Y-axis tube starts (the #131 lesson)."""
    pytest.importorskip("build123d")
    from bimforge.author.emit_step import _solid_from_dict
    d = {"kind": "tube", "units": "ft", "axis": "y", "x0": 2.0, "y0": 7.0,
         "cz": 1.5, "r_outer": 0.5, "wall": 0.5, "length": 4.0}
    part = _solid_from_dict(None, d)[0]
    bb = part.bounding_box()
    assert bb.min.Y == pytest.approx(7.0, abs=1e-9)
    assert bb.max.Y == pytest.approx(11.0, abs=1e-9)


def _spatial_children(obj):
    """The IfcRelAggregates children of one spatial element — the traversal an
    importer performs walking Project -> Site -> Building -> Storey."""
    return [o for rel in obj.IsDecomposedBy for o in rel.RelatedObjects]


def test_emit_ifc_decomposes_project_site_building_storey(tmp_path):
    """Issue #132: the storey used to aggregate DIRECTLY under the site.

    That is an invalid spatial decomposition in every IFC schema — a storey
    decomposes a BUILDING, and a site contains buildings, not storeys — so an
    importer walking Project -> Site -> Building -> Storey never reaches the
    storey and the whole model renders as nothing (confirmed empty in
    Bonsai 0.8.5). Neither `ifcopenshell.validate()` nor `geom.iterator`
    catches it, because products carry ABSOLUTE placements and never traverse
    the spatial tree; only walking the chain does. `dxf2bim.build_ifc` has
    always written the building — this is emit_ifc catching up.
    """
    import ifcopenshell
    m = _fixture_model()
    out = tmp_path / "b.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))

    sites = _spatial_children(f.by_type("IfcProject")[0])
    assert [s.is_a() for s in sites] == ["IfcSite"]
    buildings = _spatial_children(sites[0])
    assert [b.is_a() for b in buildings] == ["IfcBuilding"]
    storeys = _spatial_children(buildings[0])
    assert [s.is_a() for s in storeys] == ["IfcBuildingStorey"]

    # and every product still lands in the storey the walk now reaches
    contained = {p.GlobalId
                 for rel in storeys[0].ContainsElements
                 for p in rel.RelatedElements}
    assert {m.ctx.guid(el.guid_key) for el in m.elements} <= contained


def test_emit_ifc_gives_every_spatial_container_an_origin_placement(tmp_path):
    """Companion to #132: the spatial containers carried NO ObjectPlacement.

    Products place absolutely (PlacementRelTo $), so nothing moves either
    way — but an importer that resolves a product's container chain to build
    a transform hits a null placement on the way up. The postprocess proven
    to open in Bonsai adds these, so the emitter writes them itself.
    """
    import ifcopenshell
    import ifcopenshell.util.placement
    m = _fixture_model()
    out = tmp_path / "p.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    for cls in ("IfcSite", "IfcBuilding", "IfcBuildingStorey"):
        spatial = f.by_type(cls)[0]
        assert spatial.ObjectPlacement is not None, f"{cls} has no placement"
        mtx = ifcopenshell.util.placement.get_local_placement(
            spatial.ObjectPlacement)
        assert list(mtx[:3, 3]) == [0.0, 0.0, 0.0], f"{cls} is not at the origin"


def test_post_gate_rejects_a_storey_unreachable_from_the_project(tmp_path):
    """The gate check that would have caught #132 before delivery: an IFC
    whose storey cannot be reached from IfcProject through IfcRelAggregates
    fails post-emit and the outputs are DELETED."""
    import ifcopenshell
    m = _fixture_model()
    ifc = tmp_path / "orphan.ifc"
    emit_ifc(m, str(ifc), PC)

    # sever the building -> storey link, reproducing the pre-fix topology
    f = ifcopenshell.open(str(ifc))
    storey = f.by_type("IfcBuildingStorey")[0]
    for rel in list(storey.Decomposes):
        f.remove(rel)
    f.write(str(ifc))

    rep = run_post(m, {"ifc": str(ifc)}, PC)
    assert not rep.passed
    assert any("spatial" in msg.lower() for msg in rep.failures), rep.failures
    assert not ifc.exists()


def test_post_gate_mesh_and_map_coverage(tmp_path):
    import yaml
    m = _fixture_model()
    ifc = tmp_path / "m.ifc"
    emit_ifc(m, str(ifc), PC)
    tmap = tmp_path / "map.yaml"
    tmap.write_text(yaml.safe_dump(PC.takeoff_map(m.codes_used())),
                    encoding="utf-8")
    rep = run_post(m, {"ifc": str(ifc), "takeoff_map": str(tmap)}, PC)
    assert rep.passed, rep.format("post")
    assert ifc.exists()
    # coverage failure deletes outputs
    bad = tmp_path / "bad-map.yaml"
    bad.write_text("codes: {GHOST: {measure: Count, unit: EA}}\n",
                   encoding="utf-8")
    ifc2 = tmp_path / "m2.ifc"
    emit_ifc(m, str(ifc2), PC)
    rep = run_post(m, {"ifc": str(ifc2), "takeoff_map": str(bad)}, PC)
    assert not rep.passed
    assert not ifc2.exists() and not bad.exists()


def test_emit_dxf_draws_and_is_deterministic(tmp_path):
    import ezdxf
    m = _fixture_model()
    m.dxf_annotations.append(
        lambda msp, model: msp.add_text("FIXTURE PLAN", height=0.2,
                                        dxfattribs={"layer": "S-ANNO-TEXT"}))
    a, b = tmp_path / "a.dxf", tmp_path / "b.dxf"
    emit_dxf(m, str(a))
    emit_dxf(m, str(b))
    assert a.read_bytes() == b.read_bytes()
    doc = ezdxf.readfile(str(a))
    kinds = [e.dxftype() for e in doc.modelspace()]
    assert kinds.count("LWPOLYLINE") == 2      # two footing footprints
    assert kinds.count("CIRCLE") == 4          # four bolt circles
    assert "TEXT" in kinds                     # the annotation callback ran


def test_emit_qto_workbook(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    from bimforge.author.emit_qto import emit_qto
    m = _fixture_model()
    out = tmp_path / "q.xlsx"
    emit_qto(m, str(out), PC)
    wb = openpyxl.load_workbook(str(out))
    rows = {r[0]: r for r in wb["Summary"].iter_rows(min_row=2, values_only=True)}
    assert rows["F-CONC"][3] == pytest.approx(64.0 / 27.0, abs=1e-3)
    assert rows["B-AB"][3] == 4
    assert wb["Elements"].max_row == 4          # header + 3 elements


def test_plan_dims_rectangle_and_squat_fallback():
    el = Element("x", quantities={})
    L, W = plan_dims_ft(el, area_ft2=16.0, perim_ft=16.0)   # 4x4 rectangle
    assert (L, W) == (pytest.approx(4.0), pytest.approx(4.0))
    L, W = plan_dims_ft(el, area_ft2=16.0, perim_ft=10.0)   # impossible: square
    assert L == W == pytest.approx(4.0)
    el2 = Element("y", quantities={"width_ft": 2.0})
    assert plan_dims_ft(el2, 16.0, 100.0) == (pytest.approx(8.0), 2.0)


def test_plan_dims_uses_a_real_side_when_width_ft_is_a_thickness():
    """#180: width_ft serves two masters — the gate's count×L×W×H invariant
    wants the solid's SECTION width, plan_dims wants a side of the plan/face
    rectangle. When area_sf is a FACE, dividing it by the section thickness
    invents an absurd Length (RW2 lagging: 126.5 sf / 0.5 ft = 253 ft). Derive
    the rectangle from a real side (length_ft) instead, keeping L×W == area."""
    el = Element("RW2 lagging", quantities={
        "area_sf": 126.5, "width_ft": 0.5, "length_ft": 12.0,
        "height_ft": 0.9583, "volume_cf": 63.25, "count": 11})
    L, W = plan_dims_ft(el, area_ft2=126.5, perim_ft=25.0)
    assert L * W == pytest.approx(126.5)              # the invariant still holds
    assert L == pytest.approx(12.0)                  # the real course length
    assert W == pytest.approx(126.5 / 12.0)          # ~10.54 ft, the face height
    assert L / W < 500                               # NOT the 506:1 thickness ratio


def test_plan_dims_falls_back_to_rectangle_solve_without_a_real_side():
    """When width_ft is a thickness and there is no length_ft to lean on, fall
    back to the area+perimeter rectangle solve (then a square) — never the
    thickness-divided nonsense."""
    el = Element("skin", quantities={"area_sf": 240.0, "width_ft": 0.02})
    L, W = plan_dims_ft(el, area_ft2=240.0, perim_ft=62.0)   # footprint perim
    assert L * W == pytest.approx(240.0)
    assert L / max(W, 1e-9) < 500                     # no 12000×0.02 phantom


def test_plan_dims_keeps_a_genuine_long_thin_run():
    """A real long-thin run (area IS the footprint, width_ft IS the plan side)
    can exceed the aspect threshold too. With no length_ft and no rectangle
    solution, keep (length, width) — do NOT regress it to a square."""
    el = Element("long run", quantities={"area_sf": 1000.0, "width_ft": 1.0})
    # perim = 4*sqrt(area): the squat default that has no rectangle solution
    L, W = plan_dims_ft(el, area_ft2=1000.0, perim_ft=4.0 * (1000.0 ** 0.5))
    assert (L, W) == (pytest.approx(1000.0), pytest.approx(1.0))


def _terrain_model():
    ctx = ProjectContext(name="Terrain Fixture", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=11))
    m = StructureModel("terrain", ctx)
    verts = [(0.0, 0.0, 100.0), (10.0, 0.0, 101.0),
             (0.0, 10.0, 102.0), (10.0, 10.0, 103.0)]
    m.add(Element(
        "Existing ground — USGS 3DEP DEM",
        ifc_class="IfcGeographicElement", predefined_type="TERRAIN",
        classifications=[],                       # reference geometry
        geometry={"kind": "mesh", "verts": verts,
                  "tris": [(0, 1, 2), (1, 3, 2)], "units": "ft",
                  "provenance": {"Source": "USGS 3DEP DEM",
                                 "SurveyGrade": False}}))
    return m


def test_emit_ifc_mesh_kind_terrain_reference_element(tmp_path):
    """The "mesh" geometry kind (terrain): an IfcGeographicElement/TERRAIN
    whose representation is the mesh's facets, verts scaled by the dict's
    units factor; reference geometry (classifications []) gets NO
    IfcElementQuantity and no classification association, and the
    provenance dict on the mesh rides as BIMForge_Terrain.

    The fixture is an open surface, so it is an IfcTriangulatedFaceSet with
    Closed=False, not a brep: a closed shell's every edge is used by two
    faces (bSI's GEM001), and a surface's rim edges are used by one. Its two
    triangles lie in one plane, z = 100 + 0.1 x + 0.2 y ((10, 10): 100 + 1
    + 2 = 103), but a ground surface keeps its own triangles unless it opts
    in to merged faces (G.10j)."""
    import ifcopenshell
    import ifcopenshell.util.element
    m = _terrain_model()
    out = tmp_path / "terrain.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    geo = f.by_type("IfcGeographicElement")
    assert len(geo) == 1
    assert geo[0].PredefinedType == "TERRAIN"
    (rep,) = geo[0].Representation.Representations
    assert rep.RepresentationType == "Tessellation"
    (face_set,) = rep.Items
    assert face_set.is_a("IfcTriangulatedFaceSet")
    assert face_set.Closed is False
    assert [tuple(t) for t in face_set.CoordIndex] == [(1, 2, 3), (2, 4, 3)]
    coords = {tuple(c) for c in face_set.Coordinates.CoordList}
    assert len(coords) == 4
    k = m.ctx.ft_to_m
    assert (10.0 * k, 10.0 * k, 103.0 * k) in coords
    assert not f.by_type("IfcFacetedBrep")
    # reference geometry: never a pay quantity — no Qto, and no
    # classification reference on the product (the empty BidSchedule
    # IfcClassification itself is always declared, associated to the
    # project — pre-existing behavior, not a product classification).
    assert not f.by_type("IfcElementQuantity")
    assert not f.by_type("IfcClassificationReference")
    assert not [r for r in f.by_type("IfcRelAssociatesClassification")
                if geo[0] in r.RelatedObjects]
    # provenance pset
    psets = ifcopenshell.util.element.get_psets(geo[0])
    assert psets["BIMForge_Terrain"]["Source"] == "USGS 3DEP DEM"
    assert psets["BIMForge_Terrain"]["SurveyGrade"] is False


def _tetra_with_a_sliver(gap_ft):
    """A closed tetrahedron (ft) whose edge AB is split at E, `gap_ft` from
    A, as a boolean leaves it: AEC and AED are slivers, and the faces in
    ABC's and ABD's planes hold A and E both."""
    a, b, c, d = (0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (0.0, 10.0, 0.0), (0.0, 0.0, 10.0)
    e = (gap_ft, 0.0, 0.0)
    verts = [a, b, c, d, e]
    A, B, C, D, E = range(5)
    tris = [(A, C, E), (E, C, B), (A, E, D), (E, B, D), (A, D, C), (B, C, D)]
    return verts, tris


def _loops(item):
    return [[tuple(p.Coordinates) for p in bound.Bound.Polygon]
            for face in item.Outer.CfsFaces for bound in face.Bounds]


def _edge_use(loops):
    from collections import Counter
    return Counter(frozenset(e) for loop in loops
                   for e in zip(loop, loop[1:] + loop[:1]))


def test_emit_ifc_closed_mesh_welds_points_closer_than_the_precision(tmp_path):
    """Two corners a boolean left 3 microns apart are one point to a
    checker, whose Precision is 1e-5 m (bSI's GEM111: no two points of a
    loop that close). The brep welds them, drops the slivers between them,
    and stays closed: every edge on two faces (GEM001)."""
    import math

    import ifcopenshell
    ctx = ProjectContext(name="sliver", epsg=2226, guid_ns=uuid.UUID(int=15))
    m = StructureModel("sliver", ctx)
    verts, tris = _tetra_with_a_sliver(1e-5)          # 3 microns
    m.add(Element("Backfill", ifc_class="IfcEarthworksFill",
                  geometry={"kind": "mesh", "units": "ft", "verts": verts,
                            "tris": tris}))
    out = tmp_path / "sliver.ifc"
    emit_ifc(m, str(out))
    (brep,) = ifcopenshell.open(str(out)).by_type("IfcFacetedBrep")
    loops = _loops(brep)
    assert len(loops) == 4                            # the tetrahedron's faces
    for loop in loops:
        assert all(math.dist(p, q) >= 1e-5
                   for i, p in enumerate(loop) for q in loop[i + 1:])
    assert set(_edge_use(loops).values()) == {2}


def test_weld_drops_a_fin_it_flattens():
    """A fin 3 microns thick welds into one triangle and its reverse: no
    volume, and its edges on four faces (GEM001), so both go; the rest of
    the mesh stays as it was, each triangle as it started."""
    from bimforge.author.emit_ifc import _weld
    a, b, c, d = (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    c2 = (0.0, 1.0, 3e-6)
    keep = [(b, c, d), (a, d, c)]
    assert _weld([(a, b, c), (a, c2, b)] + keep) == keep


def test_emit_ifc_closed_mesh_keeps_points_the_precision_tells_apart(tmp_path):
    """A gap above the precision is real geometry: E stays, the shell is
    closed."""
    import ifcopenshell
    ctx = ProjectContext(name="gap", epsg=2226, guid_ns=uuid.UUID(int=16))
    m = StructureModel("gap", ctx)
    verts, tris = _tetra_with_a_sliver(1e-3)          # 0.3 mm
    m.add(Element("Backfill", ifc_class="IfcEarthworksFill",
                  geometry={"kind": "mesh", "units": "ft", "verts": verts,
                            "tris": tris}))
    out = tmp_path / "gap.ifc"
    emit_ifc(m, str(out))
    (brep,) = ifcopenshell.open(str(out)).by_type("IfcFacetedBrep")
    loops = _loops(brep)
    assert len({p for loop in loops for p in loop}) == 5
    assert set(_edge_use(loops).values()) == {2}


def test_emit_ifc_terrain_is_byte_deterministic(tmp_path):
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(_terrain_model(), str(a))
    emit_ifc(_terrain_model(), str(b))
    assert a.read_bytes() == b.read_bytes()


def _fill_model(schema="IFC4X3_ADD2"):
    """A 10x10 backfill 0->5 ft gross with a 6x6 footing cut 0->2 ft:
    gross 500 cf less 72 cf = 428 cf net (the bridge-pilot backfill shape).

    Pinned to IFC4X3 by default because `Fill` defaults to IfcEarthworksFill,
    a 4X3-only class — this fixture exercises the CSG geometry, and the
    schema-downgrade path gets its own test.
    """
    ctx = ProjectContext(name="Fill Fixture", epsg=2226, schema=schema,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=13))
    m = StructureModel("fill", ctx)
    fill = Fill("backfill", base=[(0, 0), (10, 0), (10, 10), (0, 10)],
                z_bot=0.0, z_top=5.0,
                cuts=[Prism("ftg", [(2, 2), (8, 2), (8, 8), (2, 8)],
                            0.0, 2.0)])
    # off-origin placement on purpose: a regression that offsets the cuts (or
    # the gross) by element placement a second time would shift the cut out
    # of the gross and the difference silently no-ops — at the origin that
    # bug is invisible to the volume assertion.
    m.add(Element.from_geometry(fill.name, fill, ifc_class=fill.ifc,
                                classifications=[], x_ft=25.0, y_ft=10.0))
    return m, fill


def test_emit_ifc_fill_boolean_difference_is_the_real_shape(tmp_path):
    """The "fill" geometry kind: gross prism chained-DIFFERENCEd by its cuts
    (IfcBooleanResult), the body ShapeRepresentation typed "CSG", and the
    emitted boolean IS the backfill — re-tessellating it through the geometry
    iterator integrates to the analytic net volume (bridge-pilot port: the viewer
    shows the real shape and ifcopenshell derives the real volume from it)."""
    import ifcopenshell
    import ifcopenshell.geom
    import numpy as np
    m, fill = _fill_model()
    out = tmp_path / "fill.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    bools = f.by_type("IfcBooleanResult")
    assert len(bools) >= 1
    assert all(b.Operator == "DIFFERENCE" for b in bools)
    (el,) = f.by_type("IfcEarthworksFill")
    (rep,) = el.Representation.Representations
    assert rep.RepresentationIdentifier == "Body"
    assert rep.RepresentationType == "CSG"
    # the boolean is the real shape: mesh volume within 0.5% of 428 cf
    shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), el)
    v = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
    t = np.asarray(shape.geometry.faces, dtype=int).reshape(-1, 3)
    vol = abs(np.einsum("ij,ij->i", v[t[:, 0]],
                        np.cross(v[t[:, 1]], v[t[:, 2]])).sum()) / 6.0
    assert fill.volume_cf == pytest.approx(500.0 - 72.0)
    assert vol == pytest.approx(fill.volume_cf * m.ctx.ft_to_m ** 3, rel=5e-3)


def test_emit_ifc_downgrades_a_4x3_only_class_and_says_so(tmp_path, capsys):
    """Fallout from #133 that the issue did not anticipate: `Fill` defaults to
    IfcEarthworksFill, which exists ONLY in IFC4X3 — under the new IFC4
    default ifcopenshell raises "Entity ... not found in schema 'IFC4'".

    Refusing to emit would make IFC4 unusable for earthwork; silently
    swapping the class would hide it. So: carry the element as an
    IfcBuildingElementProxy, record the intended class in ObjectType so a
    civil consumer can still recover it, and WARN — which is what makes the
    IFC4X3 opt-in discoverable at the moment it matters.
    """
    import ifcopenshell
    m, fill = _fill_model(schema="IFC4")
    out = tmp_path / "fill4.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    assert f.schema == "IFC4"
    # (no by_type("IfcEarthworksFill") here — it RAISES on a schema that has
    # no such declaration rather than returning an empty list)
    (el,) = [p for p in f.by_type("IfcBuildingElementProxy")
             if p.Name == "backfill"]
    assert el.ObjectType == "IfcEarthworksFill"
    err = capsys.readouterr().err
    assert "IfcEarthworksFill" in err and "IFC4" in err
    assert "IFC4X3_ADD2" in err              # names the default to return to


def test_emit_ifc_keeps_a_4x3_class_when_4x3_is_opted_into(tmp_path, capsys):
    """The other side of the downgrade: opting in keeps the real class and
    emits no warning at all."""
    import ifcopenshell
    m, _fill = _fill_model(schema="IFC4X3_ADD2")
    out = tmp_path / "fill43.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    assert len(f.by_type("IfcEarthworksFill")) == 1
    assert "IfcEarthworksFill" not in capsys.readouterr().err


def test_emit_ifc_fill_is_byte_deterministic(tmp_path):
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(_fill_model()[0], str(a))
    emit_ifc(_fill_model()[0], str(b))
    assert a.read_bytes() == b.read_bytes()


def test_emit_dxf_mesh_plan_ring_draws_one_closed_polyline(tmp_path):
    """A "mesh" dict WITH the new "plan" key draws its ring(s) as closed
    LWPOLYLINEs at the element offset; a mesh WITHOUT "plan" still draws
    nothing (the R5a terrain behavior must not change)."""
    import ezdxf
    ctx = ProjectContext(name="mesh dxf", epsg=2226, guid_ns=uuid.UUID(int=14))
    m = StructureModel("meshdxf", ctx)
    verts = [(0.0, 0.0, 0.0), (4.0, 0.0, 0.0), (0.0, 10.0, 0.0),
             (4.0, 10.0, 1.0)]
    tris = [(0, 1, 2), (1, 3, 2)]
    m.add(Element("weir with plan",
                  geometry={"kind": "mesh", "units": "ft", "verts": verts,
                            "tris": tris,
                            "plan": [[(0, 0), (4, 0), (4, 10), (0, 10)]]},
                  x_ft=100.0))
    m.add(Element("terrain no plan",
                  geometry={"kind": "mesh", "units": "ft", "verts": verts,
                            "tris": tris}))
    out = tmp_path / "m.dxf"
    emit_dxf(m, str(out))
    doc = ezdxf.readfile(str(out))
    ents = list(doc.modelspace())
    assert [e.dxftype() for e in ents] == ["LWPOLYLINE"]
    (poly,) = ents
    assert poly.closed
    pts = {(round(x, 6), round(y, 6)) for x, y, *_ in poly.get_points()}
    assert pts == {(100.0, 0.0), (104.0, 0.0), (104.0, 10.0), (100.0, 10.0)}


def test_emit_dxf_fill_draws_gross_base_on_element_layer(tmp_path):
    """A "fill" dict draws its GROSS base ring (one closed polyline, not the
    cuts) on the element's layer."""
    import ezdxf
    ctx = ProjectContext(name="fill dxf", epsg=2226, guid_ns=uuid.UUID(int=15))
    m = StructureModel("filldxf", ctx)
    fill = Fill("backfill", base=[(0, 0), (10, 0), (10, 10), (0, 10)],
                z_bot=0.0, z_top=5.0,
                cuts=[Prism("ftg", [(2, 2), (8, 2), (8, 8), (2, 8)],
                            0.0, 2.0)])
    m.add(Element.from_geometry(fill.name, fill, ifc_class=fill.ifc,
                                classifications=[], layer="S-EW-FILL"))
    out = tmp_path / "f.dxf"
    emit_dxf(m, str(out))
    doc = ezdxf.readfile(str(out))
    ents = list(doc.modelspace())
    assert [e.dxftype() for e in ents] == ["LWPOLYLINE"]
    (poly,) = ents
    assert poly.closed
    assert poly.dxf.layer == "S-EW-FILL"
    pts = {(round(x, 6), round(y, 6)) for x, y, *_ in poly.get_points()}
    assert pts == {(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)}


def test_emit_ifc_writes_true_north_from_convergence(tmp_path):
    pytest.importorskip("pyproj")
    import math
    import ifcopenshell
    from bimforge.cad.geo import true_north_direction
    m = _fixture_model()
    out = tmp_path / "tn.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    ctxs = [c for c in f.by_type("IfcGeometricRepresentationContext")
            if not c.is_a("IfcGeometricRepresentationSubContext")]
    tn = ctxs[0].TrueNorth
    assert tn is not None
    x, y = float(tn.DirectionRatios[0]), float(tn.DirectionRatios[1])
    ex, ey = true_north_direction(2226, 6_594_000.0, 1_943_000.0)
    assert (x, y) != (0.0, 1.0)
    assert x == pytest.approx(ex, abs=1e-6)
    assert y == pytest.approx(ey, abs=1e-6)
    assert math.hypot(x, y) == pytest.approx(1.0, abs=1e-6)


# ---------------------------------------------------------------------------
# Local-coordinate gate (issue #156). The check that would have caught
# bridge-standard authoring at raw State Plane coordinates — and the high-elevation bridge (#134)
# authoring at true elevation — at BUILD time, with an accurate message.
#
# Nothing else can see it. Volume is translation-invariant, so the lxw,
# faceting, mesh and true-volume checks all pass on a model sitting a million
# feet from the origin; the only symptom was `est-bim kml` refusing the file
# and blaming the pre-0.1.11 georeferencing bug instead.
# ---------------------------------------------------------------------------

def test_local_coordinate_gate_passes_a_normally_placed_model():
    from bimforge.author.gate import check_local_coordinates
    assert check_local_coordinates(_fixture_model()) == []


def test_local_coordinate_gate_catches_survey_coordinates_in_geometry():
    """Geometry authored at State Plane easting instead of model feet."""
    from bimforge.author.gate import check_local_coordinates
    ctx = ProjectContext(name="survey", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=31))
    m = StructureModel("survey", ctx)
    e, n = 6_594_010.0, 1_943_010.0
    m.add(Element("footing at survey coords", ifc_class="IfcFooting",
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(e, n), (e + 4, n), (e + 4, n + 4),
                                     (e, n + 4)],
                            "z_bot": 0.0, "z_top": 2.0},
                  quantities={"volume_cf": 32.0}))
    fail = check_local_coordinates(m)
    assert len(fail) == 1
    assert "footing at survey coords" in fail[0]
    assert "ctx.local" in fail[0]          # names the fix


def test_local_coordinate_gate_catches_it_via_element_placement_too():
    """The same mistake made through the placement rather than the vertices."""
    from bimforge.author.gate import check_local_coordinates
    ctx = ProjectContext(name="survey", epsg=2226, guid_ns=uuid.UUID(int=32))
    m = StructureModel("survey", ctx)
    m.add(Element("far footing", ifc_class="IfcFooting",
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(0, 0), (4, 0), (4, 4), (0, 4)],
                            "z_bot": 0.0, "z_top": 2.0},
                  quantities={"volume_cf": 32.0},
                  x_ft=6_594_000.0))
    fail = check_local_coordinates(m)
    assert len(fail) == 1 and "far footing" in fail[0]


def test_local_coordinate_gate_runs_as_a_pre_emit_builtin():
    """Wired into run_pre, not merely importable — otherwise it guards
    nothing."""
    ctx = ProjectContext(name="survey", epsg=2226, guid_ns=uuid.UUID(int=33))
    m = StructureModel("survey", ctx)
    m.add(Element("far footing", ifc_class="IfcFooting",
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(0, 0), (4, 0), (4, 4), (0, 4)],
                            "z_bot": 0.0, "z_top": 2.0},
                  quantities={"volume_cf": 32.0},
                  y_ft=1_943_000.0))
    rep = run_pre(m)
    assert not rep.passed
    assert any("far footing" in f for f in rep.failures), rep.failures


def test_local_coordinate_gate_reads_gusset_placements():
    """PR #157 review: a gusset carries its X positions in `placements`, not
    a `cx` key — reading `cx` silently scored every gusset at the origin and
    let a far-flung one through the gate."""
    from bimforge.author.gate import check_local_coordinates
    ctx = ProjectContext(name="g", epsg=2226, guid_ns=uuid.UUID(int=34))
    m = StructureModel("g", ctx)
    m.add(Element("survey gusset", ifc_class="IfcPlate",
                  geometry={"kind": "gusset", "units": "ft", "cz": 1.0,
                            "thickness": 0.5,
                            "placements": [(6_594_000.0,
                                            [(0.0, 0.0), (1.0, 0.0),
                                             (0.0, 1.0)])]},
                  quantities={"volume_cf": 0.25}))
    fail = check_local_coordinates(m)
    assert len(fail) == 1 and "survey gusset" in fail[0]


def _styled_model():
    import uuid as _uuid
    from bimforge.author.primitives import Prism
    ctx = ProjectContext(name="Styled", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, base_h=100.0,
                         guid_ns=_uuid.UUID("11111111-2222-4333-8444-555555555555"))
    m = StructureModel("styled", ctx)
    w = Prism("W1 wall", [(0, 0), (10, 0), (10, 1), (0, 1)], z_bot=0.0, z_top=6.0,
              ifc="IfcWall", layer="S-CONC")
    m.add(Element.from_geometry(w.name, w, ifc_class="IfcWall", layer="S-CONC",
                                quantities={"length_ft": 10.0, "width_ft": 1.0,
                                            "height_ft": 6.0, "volume_cf": 60.0}))
    w2 = Prism("W2 wall", [(0, 3), (10, 3), (10, 4), (0, 4)], z_bot=0.0, z_top=6.0,
               ifc="IfcWall", layer="S-CONC")
    m.add(Element.from_geometry(w2.name, w2, ifc_class="IfcWall", layer="S-CONC",
                                quantities={"length_ft": 10.0, "width_ft": 1.0,
                                            "height_ft": 6.0, "volume_cf": 60.0}))
    m.add(Element("W1 reinforcing", ifc_class="IfcReinforcingBar", layer="S-REBAR",
                  quantities={"weight_lb": 120.0}))
    return m


def test_surface_style_colours_each_geometric_element(tmp_path):
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    assert f.by_type("IfcStyledItem"), "no IfcStyledItem emitted — styling is vacuous"
    colours = {(round(c.Red, 2), round(c.Green, 2), round(c.Blue, 2))
               for c in f.by_type("IfcColourRgb")}
    assert (0.75, 0.73, 0.68) in colours


def test_surface_style_is_shared_across_same_appearance(tmp_path):
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    concrete = [s for s in f.by_type("IfcSurfaceStyleShading")
                if (round(s.SurfaceColour.Red, 2), round(s.SurfaceColour.Green, 2),
                    round(s.SurfaceColour.Blue, 2)) == (0.75, 0.73, 0.68)]
    assert len(concrete) == 1


def test_presentation_layer_per_layer_name(tmp_path):
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    names = {l.Name for l in f.by_type("IfcPresentationLayerAssignment")}
    assert "S-CONC" in names
    conc = next(l for l in f.by_type("IfcPresentationLayerAssignment")
                if l.Name == "S-CONC")
    assert len(conc.AssignedItems) == 2
    assert all(i.is_a("IfcRepresentationItem") for i in conc.AssignedItems)


def test_material_created_once_and_associated(tmp_path):
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    mats = {m.Name for m in f.by_type("IfcMaterial")}
    assert "Concrete" in mats and "Reinforcing Steel" in mats
    assert len([m for m in f.by_type("IfcMaterial") if m.Name == "Concrete"]) == 1
    rel = f.by_type("IfcRelAssociatesMaterial")
    associated = {prod.Name for r in rel for prod in r.RelatedObjects}
    assert "W1 reinforcing" in associated       # weight-only rebar still gets material


def test_element_material_field_overrides_default(tmp_path):
    import ifcopenshell, uuid as _uuid
    from bimforge.author.primitives import Prism
    ctx = ProjectContext(name="M", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, base_h=100.0,
                         guid_ns=_uuid.UUID("22222222-3333-4444-8555-666666666666"))
    m = StructureModel("m", ctx)
    w = Prism("W wall", [(0, 0), (10, 0), (10, 1), (0, 1)], z_bot=0.0, z_top=6.0,
              ifc="IfcWall", layer="S-CONC")
    el = Element.from_geometry(w.name, w, ifc_class="IfcWall", layer="S-CONC",
                               quantities={"volume_cf": 60.0})
    el.material = "HES Concrete"
    m.add(el)
    p = str(tmp_path / "m.ifc")
    emit_ifc(m, p)
    f = ifcopenshell.open(p)
    assert "HES Concrete" in {mm.Name for mm in f.by_type("IfcMaterial")}


def test_styling_keeps_byte_determinism(tmp_path):
    p1 = str(tmp_path / "a.ifc")
    p2 = str(tmp_path / "b.ifc")
    emit_ifc(_styled_model(), p1)
    emit_ifc(_styled_model(), p2)
    assert open(p1, "rb").read() == open(p2, "rb").read()


def test_styling_preserves_guid_uniqueness(tmp_path):
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)          # emit_ifc calls _assert_guid_uniqueness internally
    f = ifcopenshell.open(p)
    gids = [e.GlobalId for e in f.by_type("IfcRoot")]
    assert len(gids) == len(set(gids))    # includes the new IfcRelAssociatesMaterial rels


def test_malformed_org_pack_degrades_not_crashes(tmp_path):
    import ifcopenshell
    from bimforge.cad.stylepack import StylePack
    bad = [
        {"ifc": {"surfaces": {"S-CONC": {"rgb": [0.75, 0.73, 0.68], "material": ["Concrete"]}}}},
        {"ifc": {"surfaces": {"S-CONC": {"rgb": [0.75, 0.73, 0.68], "material": 123}}}},
        {"ifc": ["not", "a", "mapping"]},
        {"ifc": {"surfaces": "nope"}},
    ]
    for i, styles in enumerate(bad):
        p = str(tmp_path / f"bad{i}.ifc")
        emit_ifc(_styled_model(), p, stylepack=StylePack(styles=styles))  # must NOT raise
        f = ifcopenshell.open(p)
        assert f.by_type("IfcStyledItem"), f"case {i}: styling vanished instead of degrading"


def test_org_pack_override_flows_through_emit(tmp_path):
    import ifcopenshell
    from bimforge.cad.stylepack import StylePack
    pack = StylePack(styles={"ifc": {"surfaces": {
        "S-CONC": {"rgb": [0.1, 0.2, 0.3], "transparency": 0.0, "material": "OrgConcrete"}}}})
    p = str(tmp_path / "o.ifc")
    emit_ifc(_styled_model(), p, stylepack=pack)
    f = ifcopenshell.open(p)
    colours = {(round(c.Red, 2), round(c.Green, 2), round(c.Blue, 2))
               for c in f.by_type("IfcColourRgb")}
    assert (0.1, 0.2, 0.3) in colours
    assert "OrgConcrete" in {m.Name for m in f.by_type("IfcMaterial")}


def test_rendering_style_carries_reflectance_and_specular(tmp_path):
    """Concrete/steel must emit IfcSurfaceStyleRendering, not flat shading.

    Rendering is a SUBTYPE of IfcSurfaceStyleShading, so the older assertions
    above still hold — this asserts the extra information is actually there.
    """
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    rend = f.by_type("IfcSurfaceStyleRendering")
    assert rend, "no IfcSurfaceStyleRendering — the finish fields are vacuous"
    by_method = {r.ReflectanceMethod for r in rend}
    assert "MATT" in by_method and "METAL" in by_method
    conc = next(r for r in rend if r.ReflectanceMethod == "MATT")
    assert conc.SpecularHighlight is not None
    assert abs(conc.SpecularHighlight.wrappedValue - 0.85) < 1e-9
    assert conc.DiffuseColour is not None


def test_style_names_are_semantic_not_rgb_slugs(tmp_path):
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    names = {s.Name for s in f.by_type("IfcSurfaceStyle")}
    assert "Concrete" in names and "Reinforcing Steel" in names
    assert not any((n or "").startswith("surf-") for n in names), \
        f"RGB-slug style names survived: {names}"


def test_materials_carry_their_own_appearance(tmp_path):
    """IfcMaterialDefinitionRepresentation — viewers that colour by material."""
    import ifcopenshell
    p = str(tmp_path / "styled.ifc")
    emit_ifc(_styled_model(), p)
    f = ifcopenshell.open(p)
    defs = f.by_type("IfcMaterialDefinitionRepresentation")
    assert defs, "materials have no appearance — colour-by-material shows nothing"
    styled = {d.RepresentedMaterial.Name for d in defs}
    assert "Concrete" in styled and "Reinforcing Steel" in styled
    for d in defs:
        for rep in d.Representations:
            assert rep.is_a("IfcStyledRepresentation")
            assert rep.Items and all(i.is_a("IfcStyledItem") for i in rep.Items)


def test_absurd_width_ft_warns_but_still_emits(tmp_path):
    """A thickness passed as width_ft reports a nonsense Length. Warn, don't fail."""
    import warnings
    from bimforge.author.primitives import Prism
    m = _styled_model()
    # a skin whose declared area is the FACE it covers, divided by its own
    # 1/4" thickness -> a Length nobody could build
    m.add(Element("thin skin", ifc_class="IfcCovering", layer="S-CONC",
                  geometry=Prism("skin", [(0.0, 0.0), (30.0, 0.0),
                                          (30.0, 1.0), (0.0, 1.0)], 0.0, 0.02),
                  quantities={"count": 1, "area_sf": 240.0, "width_ft": 0.02,
                              "volume_cf": 5.0}))
    p = str(tmp_path / "warned.ifc")
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        emit_ifc(m, p)
    msgs = [str(x.message) for x in w if "width_ft" in str(x.message)]
    assert any("thin skin" in m for m in msgs), [str(x.message) for x in w]
    # and the honest walls beside it must NOT be flagged
    assert not any("W1 wall" in m or "W2 wall" in m for m in msgs), msgs
    import ifcopenshell
    assert ifcopenshell.open(p).by_type("IfcCovering"), "warning must not abort"


def test_perimeter_ft_is_an_accepted_quantity_and_reaches_the_ifc():
    """base_quantities has always READ perimeter_ft; QUANTITY_KEYS rejected it."""
    from bimforge.author.emit_ifc import base_quantities
    el = Element("slab", ifc_class="IfcSlab",
                 quantities={"count": 1, "area_sf": 100.0, "perimeter_ft": 40.0,
                             "width_ft": 10.0, "volume_cf": 50.0})
    q = {n: v for _, n, v in base_quantities(el, 0.3048)}
    assert abs(q["Perimeter"] - 40.0 * 0.3048) < 1e-9


def test_specular_alone_still_promotes_to_rendering(tmp_path):
    """The two finish fields are documented as independently optional.

    A pack that sets specular but no reflectance must not have it dropped;
    ReflectanceMethod is mandatory on the entity, so NOTDEFINED fills in.
    """
    import ifcopenshell
    m = _styled_model()
    p = str(tmp_path / "spec-only.ifc")
    from bimforge.cad.stylepack import StylePack
    emit_ifc(m, p, stylepack=StylePack(styles={"ifc": {"surfaces": {
        "S-CONC": {"reflectance": None, "specular": 0.4}}}}))
    f = ifcopenshell.open(p)
    rend = [r for r in f.by_type("IfcSurfaceStyleRendering")
            if r.ReflectanceMethod == "NOTDEFINED"]
    assert rend, [r.ReflectanceMethod for r in f.by_type("IfcSurfaceStyleRendering")]
    assert abs(rend[0].SpecularHighlight.wrappedValue - 0.4) < 1e-9


def test_cleared_finish_falls_back_to_flat_shading(tmp_path):
    """Clearing both finish fields must yield plain IfcSurfaceStyleShading."""
    import ifcopenshell
    p = str(tmp_path / "flat.ifc")
    from bimforge.cad.stylepack import StylePack
    emit_ifc(_styled_model(), p, stylepack=StylePack(styles={"ifc": {"surfaces": {
        "S-CONC": {"reflectance": None, "specular": None},
        "S-REBAR": {"reflectance": None, "specular": None}}}}))
    f = ifcopenshell.open(p)
    assert not f.by_type("IfcSurfaceStyleRendering"), \
        "finish survived an explicit null"
    assert f.by_type("IfcSurfaceStyleShading"), "styling vanished entirely"


# ---- issue #188: navigable spatial tree (one IfcBuilding per structure) ----

def _combo_ctx():
    return ProjectContext(name="Combo Project", epsg=2226,
                          base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                          guid_ns=uuid.UUID("aa1f3c8e-5a2d-4e77-9c31-0b2f4a6d8e10"))


def _combo_structure(ctx, struct_name, x):
    """A one-footing structure sharing the project's ProjectContext."""
    m = StructureModel(struct_name, ctx)
    p = Prism(f"{struct_name} footing", [(-2, -2), (2, -2), (2, 2), (-2, 2)],
              z_bot=0.0, z_top=2.0, ifc="IfcFooting")
    m.add(Element.from_geometry(p.name, p, ifc_class="IfcFooting", x_ft=x))
    pc_apply(m, PC)
    return m


def test_emit_combined_ifc_gives_each_structure_its_own_building(tmp_path):
    """Issue #188 Lever A: a combined project model must spread its structures
    across the spatial tree — one named IfcBuilding per structure under one
    shared IfcSite — so the Bonsai outliner branches per structure instead of
    dumping everything in a single flat storey."""
    import ifcopenshell
    from bimforge.author.emit_ifc import emit_combined_ifc

    ctx = _combo_ctx()
    a = _combo_structure(ctx, "RW1", 0.0)
    b = _combo_structure(ctx, "RW2", 90.0)
    out = tmp_path / "combo.ifc"
    emit_combined_ifc([a, b], str(out), PC)

    f = ifcopenshell.open(str(out))
    sites = f.by_type("IfcSite")
    assert len(sites) == 1, "the combined model shares ONE site"
    buildings = _spatial_children(sites[0])
    assert [x.is_a() for x in buildings] == ["IfcBuilding", "IfcBuilding"]
    assert sorted(x.Name for x in buildings) == ["RW1", "RW2"]

    # each building has exactly one storey, and each structure's element lands
    # under ITS OWN building's storey
    for bld in buildings:
        storeys = _spatial_children(bld)
        assert [s.is_a() for s in storeys] == ["IfcBuildingStorey"]
        contained = [e.Name for rel in storeys[0].ContainsElements
                     for e in rel.RelatedElements]
        assert contained == [f"{bld.Name} footing"]


def test_emit_combined_ifc_namespaces_guids_so_same_named_elements_dont_collide(
        tmp_path):
    """Two structures may hold identically-named elements (the default guid_key
    is ``element/<name>``). A combined file that shares one GUID namespace must
    namespace per structure, or the two products get the SAME GlobalId — an
    invalid IFC that silently drops one element in most importers."""
    import ifcopenshell
    from bimforge.author.emit_ifc import emit_combined_ifc

    ctx = _combo_ctx()

    def one(struct_name, x):
        m = StructureModel(struct_name, ctx)
        p = Prism("footing", [(-2, -2), (2, -2), (2, 2), (-2, 2)],
                  z_bot=0.0, z_top=2.0, ifc="IfcFooting")   # SAME element name
        m.add(Element.from_geometry(p.name, p, ifc_class="IfcFooting", x_ft=x))
        pc_apply(m, PC)
        return m

    out = tmp_path / "collide.ifc"
    emit_combined_ifc([one("RW1", 0.0), one("RW2", 90.0)], str(out), PC)
    f = ifcopenshell.open(str(out))
    footings = f.by_type("IfcFooting")
    assert len(footings) == 2
    assert footings[0].GlobalId != footings[1].GlobalId, \
        "same-named elements in different structures collided on one GlobalId"


def test_gk_namespace_is_injective():
    """The per-structure GUID-key namespace must be injective: distinct
    (scope, key) pairs must never map to the same string, or two elements get
    the same GlobalId. A plain '::' separator is NOT injective."""
    from bimforge.author.emit_ifc import _gk
    # the classic '::'-separator collision
    assert _gk("A::b", "c") != _gk("A", "b::c")
    # empty scope is the identity (single-structure byte-identity)
    assert _gk("", "element/x") == "element/x"
    # a scope whose length prefix could be confused still stays distinct
    assert _gk("1", "0:x") != _gk("10", ":x")


def test_emit_combined_ifc_passes_the_post_emit_spatial_gate(tmp_path):
    """Every structure's storey must be reachable from IfcProject and decompose
    an IfcBuilding — the check that guards issue #132/#189 — for the combined
    file too, not just single-structure emits."""
    from bimforge.author.emit_ifc import emit_combined_ifc
    from bimforge.author.gate import _ifc_spatial_chain_check

    ctx = _combo_ctx()
    models = [_combo_structure(ctx, "RW1", 0.0), _combo_structure(ctx, "RW2", 90.0)]
    out = tmp_path / "gate.ifc"
    emit_combined_ifc(models, str(out), PC)
    assert _ifc_spatial_chain_check(None, str(out)) == []


def test_emit_combined_ifc_is_byte_deterministic(tmp_path):
    from bimforge.author.emit_ifc import emit_combined_ifc

    def build(dest):
        ctx = _combo_ctx()
        emit_combined_ifc(
            [_combo_structure(ctx, "RW1", 0.0), _combo_structure(ctx, "RW2", 90.0)],
            str(dest), PC)
        return dest.read_bytes()

    assert build(tmp_path / "a.ifc") == build(tmp_path / "b.ifc")


def test_emit_ifc_names_the_lone_building_after_the_structure(tmp_path):
    """Issue #188: the single-structure building was the hardcoded placeholder
    "Building"; it now carries the structure's name so the outliner node is
    meaningful."""
    import ifcopenshell
    m = _fixture_model()
    out = tmp_path / "named.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    buildings = f.by_type("IfcBuilding")
    assert len(buildings) == 1
    assert buildings[0].Name == m.name
    assert buildings[0].Name != "Building"


def test_emit_combined_ifc_rejects_incompatible_or_duplicate_structures(tmp_path):
    from bimforge.author.emit_ifc import emit_combined_ifc

    ctx = _combo_ctx()
    # duplicate structure names -> ambiguous IfcBuildings
    with pytest.raises(ValueError, match="unique"):
        emit_combined_ifc([_combo_structure(ctx, "RW1", 0.0),
                           _combo_structure(ctx, "RW1", 5.0)],
                          str(tmp_path / "dup.ifc"), PC)

    # a structure authored against a different site/GUID-namespace can't share
    # the one IfcSite
    other = ProjectContext(name="Other Project", epsg=2226,
                           base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                           guid_ns=uuid.UUID(int=999))
    with pytest.raises(GeoreferenceError, match="shares ONE IfcSite"):
        emit_combined_ifc([_combo_structure(ctx, "RW1", 0.0),
                           _combo_structure(other, "RW2", 90.0)],
                          str(tmp_path / "mix.ifc"), PC)


def test_emit_ifc_writes_element_description_onto_the_product(tmp_path):
    """Issue #190: Element.description (estimator notes — assumptions,
    placement-honesty notes, sheet cites) was carried on the model but never
    written to the product's IfcRoot.Description, so it was lost from the IFC.
    An element without a description leaves Description null (not "")."""
    import ifcopenshell
    ctx = ProjectContext(name="Desc", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=190))
    m = StructureModel("desc", ctx)
    m.add(Element("noted footing", ifc_class="IfcFooting", x_ft=0.0,
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(-2, -2), (2, -2), (2, 2), (-2, 2)],
                            "z_bot": 0.0, "z_top": 2.0},
                  description="EPS void 3.5 sf per sheet S-12"))
    m.add(Element("plain footing", ifc_class="IfcFooting", x_ft=20.0,
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(-2, -2), (2, -2), (2, 2), (-2, 2)],
                            "z_bot": 0.0, "z_top": 2.0}))
    out = tmp_path / "desc.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    by_name = {p.Name: p for p in f.by_type("IfcFooting")}
    assert by_name["noted footing"].Description == "EPS void 3.5 sf per sheet S-12"
    assert by_name["plain footing"].Description is None


def test_emit_ifc_writes_opening_description_onto_the_void(tmp_path):
    """Issue #190 (openings too): an estimator note on an opening Element must
    reach the IfcOpeningElement, not just regular products."""
    import ifcopenshell
    ctx = ProjectContext(name="OpDesc", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=191))
    m = StructureModel("opdesc", ctx)
    m.add(Element("headwall", ifc_class="IfcWall",
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(-4, -1), (4, -1), (4, 1), (-4, 1)],
                            "z_bot": 0.0, "z_top": 6.0},
                  quantities={"volume_cf": 88.0}))
    m.openings.append(("headwall", Element(
        "pipe sleeve",
        geometry={"kind": "prism", "units": "ft",
                  "base": [(-0.5, -1), (0.5, -1), (0.5, 1), (-0.5, 1)],
                  "z_bot": 2.0, "z_top": 4.0},
        description="24in RCP per sheet D-3")))
    out = tmp_path / "opdesc.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    op = f.by_type("IfcOpeningElement")[0]
    assert op.Description == "24in RCP per sheet D-3"


def _excavation_model():
    ctx = ProjectContext(name="exc", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID(int=7))
    m = StructureModel("exc", ctx)
    cut = Prism("structure excavation", [(0, 0), (10, 0), (10, 10), (0, 10)],
                z_bot=-5.0, z_top=0.0, ifc="IfcEarthworksCut")
    m.add(Element.from_geometry(cut.name, cut, ifc_class="IfcEarthworksCut",
                                classifications=["EXC"]))
    return m


def test_unhosted_earthworks_cut_is_emitted_as_earthworks_element(tmp_path, capsys):
    """#364: IfcEarthworksCut is an IfcFeatureElementSubtraction — it MUST void
    a host through IfcRelVoidsElement, and emit_ifc never hosts an Element's
    class that way, so the file failed schema validation. Pay-item excavation
    is written as IfcEarthworksElement (ObjectType EXCAVATION) with a note."""
    import ifcopenshell
    import ifcopenshell.validate as V
    from bimforge.bim.ifc_takeoff import build_takeoff
    out = tmp_path / "exc.ifc"
    emit_ifc(_excavation_model(), str(out))
    err = capsys.readouterr().err
    assert "IfcEarthworksCut" in err and "IfcEarthworksElement" in err
    f = ifcopenshell.open(str(out))
    assert not f.by_type("IfcEarthworksCut")
    (el,) = f.by_type("IfcEarthworksElement")
    assert el.is_a() == "IfcEarthworksElement"
    assert el.ObjectType == "EXCAVATION"
    logger = V.json_logger()
    V.validate(f, logger)
    assert list(logger.statements) == []
    # the pay quantity is unchanged: 10 x 10 x 5 ft = 500 cf
    takeoff, warnings = build_takeoff(
        str(out), {"codes": {"EXC": {"measure": "GrossVolume", "unit": "CY"}}})
    (row,) = takeoff["rows"]
    assert row["quantity"] == pytest.approx(500.0 / 27.0, rel=1e-4)
    assert not warnings


# ------------------------------------------------- types, psets, wholes/parts
def _typed_model(schema="IFC4X3_ADD2"):
    ctx = ProjectContext(name="Typed Fixture", schema=schema, epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID(int=4242))
    m = StructureModel("typed", ctx)
    m.add(Element("NB handrail run", "IfcRailing", predefined_type="HANDRAIL",
                  type_name="Tubular handrailing B11-51",
                  psets={"Pset_RailingCommon": {"Reference": "B11-51",
                                                "IsExternal": True}}))
    for i, s in enumerate((0.0, 6.0, 12.0), start=1):
        p = Prism(f"NB post {i}", [(-0.1, s - 0.1), (0.1, s - 0.1),
                                   (0.1, s + 0.1), (-0.1, s + 0.1)],
                  z_bot=0.0, z_top=1.333, ifc="IfcMember")
        m.add(Element.from_geometry(p.name, p, ifc_class="IfcMember",
                                    predefined_type="POST",
                                    type_name="B11-51 post HSS2x2x3/16",
                                    part_of="NB handrail run"))
    p = Prism("NB top rail", [(-0.1, 0.0), (0.1, 0.0), (0.1, 12.0), (-0.1, 12.0)],
              z_bot=1.25, z_top=1.4167, ifc="IfcRailing")
    m.add(Element.from_geometry(p.name, p, ifc_class="IfcRailing",
                                predefined_type="HANDRAIL",
                                type_name="B11-51 top rail HSS3x2x3/16",
                                part_of="NB handrail run",
                                quantities={"length_ft": 12.0}))
    return m


def test_emit_ifc_types_occurrences_and_hangs_parts_under_their_whole(tmp_path):
    """Element.type_name -> one IfcXType per (class, name), related by
    IfcRelDefinesByType, carrying the predefined type (the occurrence
    inherits it: IFC's rule, and ifcopenshell clears it). Element.psets ->
    property sets on the product. Element.part_of -> IfcRelAggregates under
    the whole; the parts leave the spatial container, the whole stays in it,
    and the post-gate's container-chain walk reaches the site through it."""
    import ifcopenshell
    import ifcopenshell.util.element as ue
    m = _typed_model()
    out = tmp_path / "typed.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    types = {t.Name: t for t in f.by_type("IfcTypeObject")}
    assert set(types) == {"Tubular handrailing B11-51",
                          "B11-51 post HSS2x2x3/16",
                          "B11-51 top rail HSS3x2x3/16"}
    assert types["B11-51 post HSS2x2x3/16"].is_a("IfcMemberType")
    assert types["B11-51 post HSS2x2x3/16"].PredefinedType == "POST"
    assert types["Tubular handrailing B11-51"].is_a("IfcRailingType")
    assert types["Tubular handrailing B11-51"].PredefinedType == "HANDRAIL"
    posts = [p for p in f.by_type("IfcMember")]
    assert len(posts) == 3
    for p in posts:
        assert ue.get_type(p) == types["B11-51 post HSS2x2x3/16"]
        assert ue.get_predefined_type(p) == "POST"
        # inherited, not doubled: unset (CorrectPredefinedType, bSI OJT001, #94)
        assert p.PredefinedType is None and p.ObjectType is None
    # the whole
    (whole,) = [r for r in f.by_type("IfcRailing") if r.Name == "NB handrail run"]
    assert whole.Representation is None
    assert ue.get_psets(whole)["Pset_RailingCommon"]["Reference"] == "B11-51"
    assert ue.get_psets(whole)["Pset_RailingCommon"]["IsExternal"] is True
    parts = {p.Name for r in whole.IsDecomposedBy for p in r.RelatedObjects}
    assert parts == {"NB post 1", "NB post 2", "NB post 3", "NB top rail"}
    assert whole.ContainedInStructure
    for p in posts:
        assert not p.ContainedInStructure
        assert p.Decomposes[0].RelatingObject == whole
    # the gate's tree walk and every other post check pass on it
    rep = run_post(m, {"ifc": str(out)})
    assert rep.passed, rep.failures
    # the top rail's pay length survives the aggregation
    (rail,) = [r for r in f.by_type("IfcRailing") if r.Name == "NB top rail"]
    assert ue.get_psets(rail)["Qto_RailingBaseQuantities"]["Length"] == \
        pytest.approx(12.0 * m.ctx.ft_to_m)


def test_emit_ifc_typed_model_is_byte_deterministic_and_types_keyed(tmp_path):
    import ifcopenshell
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(_typed_model(), str(a))
    emit_ifc(_typed_model(), str(b))
    assert a.read_bytes() == b.read_bytes()
    f = ifcopenshell.open(str(a))
    m = _typed_model()
    t = {t.Name: t.GlobalId for t in f.by_type("IfcTypeObject")}
    assert t["B11-51 post HSS2x2x3/16"] == m.ctx.guid(
        "type/IfcMemberType/B11-51 post HSS2x2x3/16")


def test_emit_ifc_types_under_ifc4_too(tmp_path):
    import ifcopenshell
    m = _typed_model(schema="IFC4")
    out = tmp_path / "typed4.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    assert f.schema == "IFC4"
    assert {t.is_a() for t in f.by_type("IfcTypeObject")} == {"IfcRailingType",
                                                              "IfcMemberType"}
    assert len(f.by_type("IfcRelAggregates")) >= 1


def test_part_of_is_validated_before_any_write(tmp_path):
    ctx = ProjectContext(name="Parts Fixture", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=4243))
    m = StructureModel("parts", ctx)
    m.add(Element("a", "IfcWall", part_of="nope"))
    with pytest.raises(ValueError, match="not an element"):
        emit_ifc(m, str(tmp_path / "x.ifc"))
    m = StructureModel("parts", ctx)
    m.add(Element("a", "IfcWall", part_of="b"))
    m.add(Element("b", "IfcWall", part_of="a"))
    with pytest.raises(ValueError, match="cycle"):
        emit_ifc(m, str(tmp_path / "x.ifc"))
    m = StructureModel("parts", ctx)
    m.add(Element("a", "IfcWall", part_of="a"))
    with pytest.raises(ValueError, match="itself"):
        emit_ifc(m, str(tmp_path / "x.ifc"))
    assert not (tmp_path / "x.ifc").exists()


def test_paycodes_skip_a_whole_that_measures_nothing():
    """A run's whole (no geometry, no quantities) is never classified, even
    when a name rule written for its parts would catch it."""
    m = _typed_model()
    pc = from_dict({
        "rules": [{"match": "(?i)handrail", "group": "hr"}],
        "groups": {"hr": {"measure": "Length"}},
        "codes": {"HR": {"group": "hr", "measure": "Length", "unit": "LF"}},
    })
    pc_apply(m, pc)
    assert m.element("NB handrail run").classifications == []
    assert m.element("NB top rail").classifications == []     # no rule hit
    assert m.element("NB post 1").classifications == []


# ------------------------------------------------------------- instancing
def _repeats_model(instancing: bool):
    ctx = ProjectContext(name="Repeats Fixture", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID(int=4343))
    m = StructureModel("repeats", ctx)
    m.instancing = instancing
    for i, s in enumerate((0.0, 6.0, 12.0), start=1):       # three posts
        p = Prism(f"post {i}", [(-0.1, s - 0.1), (0.1, s - 0.1),
                                (0.1, s + 0.1), (-0.1, s + 0.1)],
                  z_bot=0.0, z_top=1.5, ifc="IfcMember")
        m.add(Element.from_geometry(p.name, p, ifc_class="IfcMember",
                                    material="Steel", layer="S-METAL"))
    # the same post section in concrete: another style, so another map
    p = Prism("stub", [(5.0, -0.1), (5.2, -0.1), (5.2, 0.1), (5.0, 0.1)],
              z_bot=0.0, z_top=1.5, ifc="IfcColumn")
    m.add(Element.from_geometry(p.name, p, ifc_class="IfcColumn",
                                material="Concrete", layer="S-CONC"))
    # bolts: one "rod" dict, four centres -> four instances of one rod
    m.add(Element("bolts", ifc_class="IfcMechanicalFastener",
                  geometry={"kind": "rod", "units": "in", "axis": "z",
                            "radius": 0.375, "length": 18.0, "segments": 32,
                            "centres": [(3, 10.5, 9), (-3, 10.5, 9),
                                        (3, -10.5, 9), (-3, -10.5, 9)]},
                  quantities={"count": 4}, layer="S-METAL"))
    # a taper: not instanceable, keeps its own brep
    w = Prism("wedge", [(20, 0), (30, 0), (30, 4), (20, 4)], z_bot=0.0,
              top_z=[3.0, 3.0, 5.0, 5.0], ifc="IfcWall")
    m.add(Element.from_geometry(w.name, w, ifc_class="IfcWall"))
    return m


def test_instancing_maps_repeated_bodies_and_draws_the_same(tmp_path):
    """StructureModel.instancing: identical bodies become IfcMappedItems of
    one IfcRepresentationMap each (keyed by the solid up to translation AND
    its style), the mesh a viewer draws is the direct path's to the vertex,
    and the post-gate passes."""
    import ifcopenshell
    import ifcopenshell.geom
    import numpy as np
    outs = {}
    for flag in (False, True):
        out = tmp_path / f"{'mapped' if flag else 'direct'}.ifc"
        emit_ifc(_repeats_model(flag), str(out))
        outs[flag] = ifcopenshell.open(str(out))
    d, mp = outs[False], outs[True]
    assert not d.by_type("IfcMappedItem")
    assert len(d.by_type("IfcExtrudedAreaSolid")) == 3 + 1 + 4
    # mapped: posts share one map, the stub (another style) its own, the
    # four bolts one; the wedge stays a brep of its own
    maps = mp.by_type("IfcRepresentationMap")
    assert len(maps) == 3
    assert len(mp.by_type("IfcMappedItem")) == 3 + 1 + 4
    assert len(mp.by_type("IfcExtrudedAreaSolid")) == 3
    assert len(mp.by_type("IfcFacetedBrep")) == 1
    for p in mp.by_type("IfcMember"):
        (rep,) = p.Representation.Representations
        assert rep.RepresentationType == "MappedRepresentation"
    post_maps = {p.Representation.Representations[0].Items[0].MappingSource
                 for p in mp.by_type("IfcMember")}
    assert len(post_maps) == 1
    (stub,) = mp.by_type("IfcColumn")
    assert stub.Representation.Representations[0].Items[0].MappingSource \
        not in post_maps
    # the source is styled once; the instances carry no styled item (the
    # Item-less styled items are the materials' presentation, not bodies)
    styled = [s for s in mp.by_type("IfcStyledItem") if s.Item is not None]
    assert len(styled) == 3 + 1                            # 3 maps + wedge
    assert not any(s.Item.is_a("IfcMappedItem") for s in styled)
    # same geometry, vertex for vertex, in world coordinates
    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", True)
    for p in d.by_type("IfcElement"):
        if p.Representation is None:
            continue
        q = mp.by_guid(p.GlobalId)
        va = np.asarray(ifcopenshell.geom.create_shape(s, p).geometry.verts)
        vb = np.asarray(ifcopenshell.geom.create_shape(s, q).geometry.verts)
        assert va.shape == vb.shape
        assert np.allclose(np.sort(va.reshape(-1, 3), axis=0),
                           np.sort(vb.reshape(-1, 3), axis=0), atol=1e-9)
    m = _repeats_model(True)
    rep = run_post(m, {"ifc": str(tmp_path / "mapped.ifc")})
    assert rep.passed, rep.failures


def test_instancing_is_byte_deterministic(tmp_path):
    a, b = tmp_path / "a.ifc", tmp_path / "b.ifc"
    emit_ifc(_repeats_model(True), str(a))
    emit_ifc(_repeats_model(True), str(b))
    assert a.read_bytes() == b.read_bytes()


def test_instance_parts_normalizes_each_kind():
    from bimforge.author.emit_ifc import instance_parts
    prism = {"kind": "prism", "units": "ft", "base": [(2, 3), (4, 3), (4, 5), (2, 5)],
             "z_bot": 1.0, "z_top": 2.5}
    (key, origin, nd), = instance_parts(prism)
    assert origin == (2, 3, 1.0)
    assert nd["base"] == [(0, 0), (2, 0), (2, 2), (0, 2)]
    assert nd["z_bot"] == 0.0 and nd["z_top"] == 1.5
    same = dict(prism, base=[(12, 13), (14, 13), (14, 15), (12, 15)],
                z_bot=4.0, z_top=5.5)
    assert instance_parts(same)[0][0] == key
    assert instance_parts(dict(prism, top_z=[1, 2, 3, 4])) is None
    rods = instance_parts({"kind": "rod", "units": "in", "axis": "x",
                           "radius": 0.5, "length": 10.0, "segments": 8,
                           "centres": [(0, 0, 0), (0, 5, 0)]})
    assert len(rods) == 2 and rods[0][0] == rods[1][0]
    assert rods[0][1] == (-5.0, 0, 0) and rods[0][2]["centres"] == [(5.0, 0.0, 0.0)]
    assert instance_parts({"kind": "mesh", "verts": [], "tris": []}) is None


def test_one_named_type_has_one_predefined_type(tmp_path):
    """A type's GlobalId is keyed by class and name, so two predefined types
    under one name would be two IfcTypeObjects with one GlobalId: refused
    before any write."""
    ctx = ProjectContext(name="Types Fixture", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=4244))
    m = StructureModel("types", ctx)
    m.add(Element("a", "IfcMember", predefined_type="POST", type_name="HSS 2x2"))
    m.add(Element("b", "IfcMember", predefined_type="BRACE", type_name="HSS 2x2"))
    with pytest.raises(ValueError, match="more than one predefined type"):
        emit_ifc(m, str(tmp_path / "x.ifc"))
    assert not (tmp_path / "x.ifc").exists()


def _slab(name, **kw):
    p = Prism(name, [(-2, -2), (2, -2), (2, 2), (-2, 2)], z_bot=0.0, z_top=1.0)
    return Element.from_geometry(name, p, ifc_class="IfcSlab", **kw)


def test_each_material_states_its_ifc_category(tmp_path):
    # #65: a reader styles by IfcMaterial.Category, never by the free Name
    import ifcopenshell
    m = _fixture_model()
    m.add(_slab("facing", material="Structural shotcrete", x_ft=200.0))
    m.add(_slab("pad", material="Joint seal, Type A", x_ft=300.0))
    m.add(_slab("stone", material="Concrete", material_category="stone",
                x_ft=400.0))
    out = tmp_path / "cat.ifc"
    with pytest.warns(UserWarning, match="Concrete.*stone"):
        emit_ifc(m, str(out), PC)
    cats = {mat.Name: mat.Category
            for mat in ifcopenshell.open(str(out)).by_type("IfcMaterial")}
    assert cats["Structural shotcrete"] == "concrete"
    # no keyword and a slab with no surface entry: left unset, not guessed
    assert cats["Joint seal, Type A"] is None
    # one material, one Category: the first element that uses it decides
    # (the footings' Concrete), and the clash is warned
    assert cats["Concrete"] == "concrete"


def _rendering_of(f, material_name):
    """The IfcSurfaceStyleRendering on `material_name`'s IfcMaterial."""
    mat = next(m for m in f.by_type("IfcMaterial") if m.Name == material_name)
    styled = mat.HasRepresentation[0].Representations[0].Items[0]
    return next(s for st in styled.Styles for s in st.Styles
                if s.is_a("IfcSurfaceStyleRendering"))


def test_a_palette_styles_materials_by_category(tmp_path):
    # #65: a job's palette restyles every steel material, keyed by category,
    # without touching model code; glass reads as glass out of the box
    import ifcopenshell
    from bimforge.cad.stylepack import StylePack
    m = _fixture_model()
    m.add(_slab("rail", material="Galvanized pipe", x_ft=200.0))
    m.add(_slab("pane", material="Laminated glass", x_ft=300.0))
    palette = StylePack(styles={"ifc": {"surfaces": {"category:steel": {
        "rgb": [0.9, 0.9, 0.9], "specular": 0.1,
        "specular_colour": [1.0, 1.0, 1.0], "diffuse": 0.7}}}})
    out = tmp_path / "palette.ifc"
    emit_ifc(m, str(out), PC, stylepack=palette)
    f = ifcopenshell.open(str(out))
    steel = _rendering_of(f, "Galvanized pipe")
    assert steel.ReflectanceMethod == "METAL"
    assert steel.SpecularHighlight.wrappedValue == pytest.approx(0.1)
    assert (steel.SurfaceColour.Red, steel.SurfaceColour.Green) == \
        pytest.approx((0.9, 0.9))
    assert steel.SpecularColour.Red == pytest.approx(1.0)
    assert steel.DiffuseColour.wrappedValue == pytest.approx(0.7)
    glass = _rendering_of(f, "Laminated glass")
    assert glass.ReflectanceMethod == "GLASS" and glass.Transparency > 0.5
    # presentation only: the takeoff is untouched
    from bimforge.bim.ifc_takeoff import build_takeoff
    plain = tmp_path / "plain.ifc"
    emit_ifc(m, str(plain), PC)
    tmap = PC.takeoff_map(m.codes_used())
    styled, unstyled = (build_takeoff(str(p), tmap)[0] for p in (out, plain))
    # the palette is part of the source, so only the build id differs
    assert styled["check"].pop("build_id") != unstyled["check"].pop("build_id")
    assert styled == unstyled


def test_the_project_is_keyed_not_numbered_by_file_order(tmp_path):
    """#74: the IfcProject's id is what the embedders key under, so it holds
    when the spec changes, and keeps the value it had before it was keyed."""
    import ifcopenshell

    from bimforge.author.emit_ifc import PROJECT_GUID_KEY

    a, b = _fixture_model(), _fixture_model()
    b.elements.insert(0, Element("PS-0 footing", ifc_class="IfcFooting"))
    emit_ifc(a, str(tmp_path / "a.ifc"), PC)
    emit_ifc(b, str(tmp_path / "b.ifc"), PC)
    (pa,) = ifcopenshell.open(str(tmp_path / "a.ifc")).by_type("IfcProject")
    (pb,) = ifcopenshell.open(str(tmp_path / "b.ifc")).by_type("IfcProject")
    assert pa.GlobalId == pb.GlobalId == a.ctx.guid(PROJECT_GUID_KEY)


def test_an_element_keyed_like_the_project_is_refused(tmp_path):
    from bimforge.author.emit_ifc import PROJECT_GUID_KEY

    m = _fixture_model()
    m.add(Element("odd", ifc_class="IfcFooting", guid_key=PROJECT_GUID_KEY))
    with pytest.raises(DuplicateGuidError, match="the project"):
        emit_ifc(m, str(tmp_path / "dup.ifc"))


def test_emit_ifc_names_both_datums_of_a_compound_crs(tmp_path):
    # C.4: pyproj gives the geodetic datum of any CRS and the height datum
    # of a compound one; the MapConversion keeps its Scale
    import dataclasses
    import ifcopenshell
    m = _fixture_model()
    m.ctx = dataclasses.replace(m.ctx, epsg=8700, ft_to_m=0.3048)
    out = tmp_path / "compound.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    crs = f.by_type("IfcProjectedCRS")[0]
    assert crs.GeodeticDatum == "North American Datum 1983"
    assert crs.VerticalDatum == "North American Vertical Datum 1988"
    assert float(f.by_type("IfcMapConversion")[0].Scale) == \
        pytest.approx(1 / 0.3048)


def test_emit_ifc_declares_kilograms_and_radians(tmp_path):
    # C.4: rebar and fastener weights are written in kg, which a reader of a
    # file with no MASSUNIT takes in IFC's SI default, the gram; alignment
    # segments carry radians. Each unit type is declared exactly once.
    import ifcopenshell
    out = tmp_path / "units.ifc"
    emit_ifc(_fixture_model(), str(out), PC)
    f = ifcopenshell.open(str(out))
    by_type: dict = {}
    for u in f.by_type("IfcProject")[0].UnitsInContext.Units:
        by_type.setdefault(u.UnitType, []).append(u)
    assert all(len(v) == 1 for v in by_type.values())
    (kg,) = by_type["MASSUNIT"]
    assert (kg.Prefix, kg.Name) == ("KILO", "GRAM")
    (rad,) = by_type["PLANEANGLEUNIT"]
    assert (rad.Prefix, rad.Name) == (None, "RADIAN")


def _layered_wall(base, geometry=True):
    ctx = ProjectContext(name="Layer Fixture", schema="IFC4X3_ADD2", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID(int=4243))
    m = StructureModel("layered", ctx)
    if geometry:
        p = Prism("Stem", base, z_bot=0.0, z_top=8.0, ifc="IfcWall")
        m.add(Element.from_geometry(p.name, p, ifc_class="IfcWall",
                                    material="Concrete", type_name="Stem 1 ft",
                                    layer_thickness_ft=1.0))
    else:
        m.add(Element("Stem", "IfcWall", material="Concrete",
                      type_name="Stem 1 ft", layer_thickness_ft=1.0))
    return m


def test_a_layered_walls_axis_is_its_bases_length_whatever_the_winding(tmp_path):
    """The Axis runs the base's whole x-extent, not its first edge's: a base
    that starts across the thickness still gets the wall's length (#108)."""
    import ifcopenshell
    out = tmp_path / "layered.ifc"
    m = _layered_wall([(0, 0), (0, 1), (10, 1), (10, 0)])
    emit_ifc(m, str(out))
    (wall,) = ifcopenshell.open(str(out)).by_type("IfcWall")
    (axis,) = [r for r in wall.Representation.Representations
               if r.RepresentationIdentifier == "Axis"]
    p0, p1 = axis.Items[0].Points
    assert p0.Coordinates == (0.0, 0.0)
    assert abs(p1.Coordinates[0] - 10 * m.ctx.ft_to_m) < 1e-9


@pytest.mark.parametrize("kw, message", [
    ({"base": [(5, 2), (15, 2), (15, 3), (5, 3)]}, "its own frame"),
    ({"base": [(0, 0), (10, 0), (10, 2), (0, 2)]}, "y from 0 to 1.0"),
    ({"base": None, "geometry": False}, "needs a prism geometry"),
])
def test_a_layered_element_outside_the_wall_concept_is_refused(tmp_path, kw,
                                                                message):
    with pytest.raises(ValueError, match=message):
        emit_ifc(_layered_wall(**kw), str(tmp_path / "x.ifc"))


def _formula_model(**els):
    ctx = ProjectContext(name="formula", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=31))
    m = StructureModel("formula", ctx)
    for name, (geom, grade, extra) in els.items():
        m.add(Element.from_geometry(name, geom, ifc_class="IfcFooting",
                                    volume_formula=grade,
                                    quantities=extra))
    return m


def test_volume_formulas_are_written_and_recompute(tmp_path):
    """M.3: GrossVolume carries the Formula its element declares, over names
    in its own quantity set, and the post-emit gate recomputes it from the
    file. A box is L x W x H; a section is CrossSectionArea x Length, with
    the section area written beside it; a solid and an undeclared element
    carry none."""
    import ifcopenshell
    from bimforge.author.gate import _ifc_formula_check
    from bimforge.author.primitives import SectionPrism
    box = Prism("box", [(0, 0), (12, 0), (12, 3), (0, 3)], 0.0, 2.0)
    beam = SectionPrism("beam", [(-0.5, 0.0), (0.5, 0.0), (0.5, 1.5),
                                 (-0.5, 1.5)], 36.0)
    m = _formula_model(
        box=(box, "box", {"length_ft": 12.0, "width_ft": 3.0}),
        beam=(beam, "section", {"length_ft": 36.0, "width_ft": 1.0,
                                "section_sf": 1.5}),
        solid=(Prism("solid", [(0, 0), (4, 0), (4, 4)], 0.0, 1.0), "solid", {}),
        plain=(Prism("plain", [(0, 0), (4, 0), (4, 4)], 0.0, 1.0), None, {}))
    out = tmp_path / "formula.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    got = {}
    for el in f.by_type("IfcFooting"):
        for rel in el.IsDefinedBy:
            qset = rel.RelatingPropertyDefinition
            # the new sets (M.17): the formula's names span the two
            if (qset.is_a("IfcElementQuantity")
                    and qset.Name != "Qto_BaseQuantities"):
                got.setdefault(el.Name, {}).update(
                    {q.Name: q for q in qset.Quantities})
    assert got["box"]["GrossVolume"].Formula == "Length * Width * Height"
    assert got["beam"]["GrossVolume"].Formula == "CrossSectionArea * Length"
    assert got["beam"]["CrossSectionArea"].AreaValue == pytest.approx(
        1.5 * m.ctx.ft_to_m ** 2)
    assert got["solid"]["GrossVolume"].Formula is None
    assert got["plain"]["GrossVolume"].Formula is None
    assert "CrossSectionArea" not in got["box"]
    assert _ifc_formula_check(m, str(out)) == []
    assert run_post(m, {"ifc": str(out)}).passed


def test_formula_gate_catches_a_quantity_that_does_not_recompute(tmp_path):
    """A Formula the set does not reproduce, or one over a name the set does
    not have, fails the gate and deletes the file."""
    import ifcopenshell
    from bimforge.author.gate import _ifc_formula_check
    box = Prism("box", [(0, 0), (12, 0), (12, 3), (0, 3)], 0.0, 2.0)
    m = _formula_model(box=(box, "box", {"length_ft": 12.0, "width_ft": 3.0}))
    out = tmp_path / "formula.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    vol = next(q for q in f.by_type("IfcQuantityVolume")
               if q.Name == "GrossVolume")
    vol.VolumeValue *= 1.001
    bad = tmp_path / "bad.ifc"
    f.write(str(bad))
    fails = _ifc_formula_check(m, str(bad))
    assert len(fails) == 1 and "box: GrossVolume" in fails[0]
    vol.VolumeValue /= 1.001
    vol.Formula = "Length * Depth"
    f.write(str(bad))
    assert "no quantity 'Depth'" in _ifc_formula_check(m, str(bad))[0]
    vol.Formula = "Length ** Width"
    f.write(str(bad))
    assert "not a quantity name" in _ifc_formula_check(m, str(bad))[0]
    rep = run_post(m, {"ifc": str(bad)})
    assert not rep.passed and not bad.exists()


@pytest.mark.parametrize("grade, quantities, why", [
    ("cube", {"length_ft": 1.0}, "not one of"),
    ("box", {"count": 3, "length_ft": 12.0, "width_ft": 3.0}, "count is 3"),
    ("section", {"length_ft": 12.0}, "needs CrossSectionArea"),
    ("box", {"length_ft": 12.0, "height_ft": 2.0, "area_sf": 0.0}, "needs Width"),
])
def test_volume_formula_refuses_what_the_quantities_cannot_carry(
        grade, quantities, why):
    from bimforge.author.emit_ifc import volume_formula
    box = Prism("box", [(0, 0), (12, 0), (12, 3), (0, 3)], 0.0, 2.0)
    el = Element.from_geometry("box", box, volume_formula=grade,
                               quantities=quantities)
    with pytest.raises(ValueError, match=why):
        volume_formula(el)


def test_standard_qto_is_written_beside_the_base_set(tmp_path):
    import ifcopenshell
    import ifcopenshell.util.element

    m = _fixture_model()
    m.element("PS-1 footing").standard_qto = {"Qto_FootingBaseQuantities": {
        "Length": ("length", 4.0), "Width": ("length", 4.0),
        "GrossVolume": ("volume", 32.0)}}
    out = tmp_path / "std.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    el = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    qtos = ifcopenshell.util.element.get_psets(el, qtos_only=True)
    k = m.ctx.ft_to_m
    assert "Qto_FootingBaseQuantities" in qtos
    assert "Qto_BaseQuantities" not in qtos
    std = qtos["Qto_FootingBaseQuantities"]
    assert std["Length"] == pytest.approx(4.0 * k)
    assert std["GrossVolume"] == pytest.approx(32.0 * k ** 3)


def test_standard_qto_is_written_only_on_the_class_it_is_for(tmp_path):
    # a standard set is defined for its own class (bSI QTY001): an element
    # written as another class (IFC4's proxy fallback here) carries none;
    # its quantities are in BIMForge_BaseQuantities
    import dataclasses

    import ifcopenshell
    import ifcopenshell.util.element

    m = _fixture_model()
    m.ctx = dataclasses.replace(m.ctx, schema="IFC4")
    el = m.element("PS-1 footing")
    el.ifc_class = "IfcEarthworksFill"           # not in IFC4: a proxy
    el.standard_qto = {"Qto_EarthworksFillBaseQuantities": {
        "Length": ("length", 4.0)}}
    out = tmp_path / "std4.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    (prod,) = [e for e in f.by_type("IfcBuildingElementProxy") if e.Name == "PS-1 footing"]
    qtos = ifcopenshell.util.element.get_psets(prod, qtos_only=True)
    assert set(qtos) == {"BIMForge_BaseQuantities"}


def test_standard_qto_refuses_an_unknown_measure(tmp_path):
    m = _fixture_model()
    m.element("PS-1 footing").standard_qto = {
        "Qto_FootingBaseQuantities": {"Length": ("furlong", 1.0)}}
    with pytest.raises(ValueError, match="furlong"):
        emit_ifc(m, str(tmp_path / "bad.ifc"), PC)


def test_an_empty_family_set_adds_nothing_to_the_standard_set(tmp_path):
    import ifcopenshell
    import ifcopenshell.util.element

    m = _fixture_model()
    m.element("PS-1 footing").standard_qto = {"Qto_FootingBaseQuantities": {}}
    out = tmp_path / "empty.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    el = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    std = ifcopenshell.util.element.get_psets(el, qtos_only=True)[
        "Qto_FootingBaseQuantities"]
    assert set(std) - {"id"} == {"Length", "GrossVolume"}


def test_a_pset_measure_is_written_typed_in_project_units(tmp_path):
    import ifcopenshell
    import ifcopenshell.util.element

    m = _fixture_model()
    m.element("PS-1 footing").psets["Pset_Fixture"] = {
        "Run": ("length", 10.0), "Bulk": ("volume", 27.0), "Note": "plain"}
    out = tmp_path / "pm.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    el = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    (ps,) = [r.RelatingPropertyDefinition for r in el.IsDefinedBy
             if r.is_a("IfcRelDefinesByProperties")
             and r.RelatingPropertyDefinition.Name == "Pset_Fixture"]
    props = {p.Name: p.NominalValue for p in ps.HasProperties}
    k = m.ctx.ft_to_m
    assert props["Run"].is_a("IfcLengthMeasure")
    assert props["Run"].wrappedValue == pytest.approx(10.0 * k)
    assert props["Bulk"].is_a("IfcVolumeMeasure")
    assert props["Bulk"].wrappedValue == pytest.approx(27.0 * k ** 3)
    assert props["Note"].is_a("IfcLabel")


def test_a_standard_quantity_may_carry_its_formula(tmp_path):
    import ifcopenshell
    from bimforge.author.gate import _ifc_formula_check
    m = _fixture_model()
    # a 4 x 4 x 2 ft footing: GrossVolume 32 cf is its box
    m.element("PS-1 footing").standard_qto = {"Qto_FootingBaseQuantities": {
        "Length": ("length", 4.0), "Width": ("length", 4.0),
        "Height": ("length", 2.0),
        "GrossVolume": ("volume", 32.0, "Length * Width * Height")}}
    out = tmp_path / "std.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    # PS-1's own: every footing has the set now (M.17)
    q = {x.Name: x for qs in f.by_type("IfcElementQuantity")
         if qs.Name == "Qto_FootingBaseQuantities"
         and qs.DefinesOccurrence[0].RelatedObjects[0].Name == "PS-1 footing"
         for x in qs.Quantities}
    assert q["GrossVolume"].Formula == "Length * Width * Height"
    assert q["Length"].Formula is None
    assert _ifc_formula_check(m, str(out)) == []


def test_a_formula_is_arithmetic_over_names():
    from bimforge.author.gate import formula_value
    v = {"EndStation": 1275.0, "StartStation": 1000.0, "PathLength": 100.0,
         "StartWidth": 10.0, "EndWidth": 15.0, "Thickness": 0.4}
    assert formula_value("EndStation - StartStation", v) == 275.0
    # the trapezoid: 100 x (10 + 15) / 2 x 0.4 = 500
    assert formula_value("PathLength * (StartWidth + EndWidth) / 2 * Thickness",
                         v) == pytest.approx(500.0)
    for bad in ("Thickness ** 2", "__import__('os')", "Thickness[0]",
                "Thickness +", "Thickness.real", "True * Thickness"):
        with pytest.raises(ValueError, match="not a quantity name"):
            formula_value(bad, v)
    with pytest.raises(ValueError, match="no quantity 'Depth'"):
        formula_value("Depth * 2", v)


def test_a_hostile_formula_is_a_value_error():
    """A Formula read from a file someone else wrote is refused, never
    raised past the gate: too long, too deep, too large, or not finite."""
    import sys
    from bimforge.author.gate import formula_value
    v = {"A": 2.0}
    with pytest.raises(ValueError, match="longer than 1000"):
        formula_value(" + ".join(["A"] * 1200), v)        # a 1,200-term chain
    with pytest.raises(ValueError, match="longer than 1000"):
        formula_value("-" * 100_000 + "A", v)
    with pytest.raises(ValueError, match="too large"):
        formula_value("1" + "0" * 400, v)                 # a 400-digit literal
    with pytest.raises(ValueError, match="not finite"):
        formula_value("1e309 - 1e309", v)
    with pytest.raises(ValueError, match="not finite"):
        formula_value("1e308 * 10 * A", v)
    # under the cap but deeper than the stack allows
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(200)
    try:
        with pytest.raises(ValueError, match="too deep"):
            formula_value("-" * 900 + "A", v)
    finally:
        sys.setrecursionlimit(limit)
    assert formula_value("-" * 10 + "A", v) == 2.0


def test_one_hostile_formula_fails_only_its_own_quantity(tmp_path):
    """The rest of the file is still checked: a GrossVolume that misses its
    formula beside a Length whose formula is NaN fails as well."""
    from bimforge.author.gate import _ifc_formula_check
    m = _fixture_model()
    # the values are the build's (M.17 refuses any other); the formulas
    # are the family's
    m.element("PS-1 footing").standard_qto = {"Qto_FootingBaseQuantities": {
        "Length": ("length", 4.0, "1e309 - 1e309"),
        "Width": ("length", 4.0, "Length"),                   # holds
        "Height": ("length", 2.0),
        "GrossVolume": ("volume", 32.0, "Length * Width")}}
    out = tmp_path / "hostile.ifc"
    emit_ifc(m, str(out), PC)
    fails = _ifc_formula_check(m, str(out))
    assert len(fails) == 2, fails
    assert any("PS-1 footing: Length" in x and "not finite" in x for x in fails)
    assert any("PS-1 footing: GrossVolume" in x for x in fails)


def test_a_shared_quantity_set_is_checked_per_product(tmp_path):
    """Two products sharing one set each read their own dimensions; one
    whose dimension the formula misses fails, named alone."""
    import ifcopenshell
    import ifcopenshell.api.pset
    import ifcopenshell.api.root
    import ifcopenshell.guid
    from bimforge.author.family_dictionary import DIMENSIONS
    from bimforge.author.gate import _ifc_formula_check
    f = ifcopenshell.file(schema="IFC4X3")
    a, b = (ifcopenshell.api.root.create_entity(f, ifc_class="IfcFooting", name=n)
            for n in ("F-a", "F-b"))
    for prod, depth in ((a, 3.0), (b, 5.0)):
        pset = ifcopenshell.api.pset.add_pset(f, product=prod, name=DIMENSIONS)
        pset.HasProperties = [f.createIfcPropertySingleValue(
            "D", None, f.createIfcLengthMeasure(depth))]
    q = f.createIfcQuantityLength("Length", None, None, 3.0)
    q.Formula = "D"
    qset = f.createIfcElementQuantity(
        ifcopenshell.guid.new(), None, "Qto_FootingBaseQuantities",
        None, None, [q])
    f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None, None,
                                      [a, b], qset)
    path = tmp_path / "shared.ifc"
    f.write(str(path))
    (fail,) = _ifc_formula_check(None, str(path))
    assert fail.startswith("F-b: Length")


#: a family dictionary of one class, "x": two lengths, a text and an
#: optional length
_TEXT_DOC = {
    "OrganizationCode": "bimforge", "DictionaryCode": "families",
    "DictionaryVersion": "0.1",
    "Classes": [{"Code": "x", "Name": "X", "ClassProperties": [
        {"Code": p, "PropertyCode": p, "PropertySet": "BIMForge_Dimensions",
         "IsRequired": p != "O"} for p in ("A", "B", "T", "O")]}],
    "Properties": [{"Code": "A", "DataType": "Real", "PhysicalQuantity": "length"},
                   {"Code": "B", "DataType": "Real", "PhysicalQuantity": "length"},
                   {"Code": "T", "DataType": "String"},
                   {"Code": "O", "DataType": "Real", "PhysicalQuantity": "length"}]}


def test_dimensions_take_text_leave_out_an_optional_one_and_feed_a_formula(
        tmp_path, monkeypatch):
    import ifcopenshell
    from bimforge.author import family_dictionary as fd
    from bimforge.author.gate import _ifc_formula_check
    monkeypatch.setattr(fd, "_document", lambda: _TEXT_DOC)
    m = _fixture_model()
    el = m.element("PS-1 footing")
    el.family_class = "x"
    el.dimensions = {"A": 12.0, "B": 8.0, "T": "12+50.00"}
    # a Length over two dimensions in another set: 12 - 8 = 4 ft, the
    # footing's measured Length (M.17 refuses any other)
    el.standard_qto = {"Qto_FootingBaseQuantities": {
        "Length": ("length", 4.0, "A - B")}}
    out = tmp_path / "dims.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    foot = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    dims = {p.Name: p.NominalValue for r in foot.IsDefinedBy
            if r.RelatingPropertyDefinition.is_a("IfcPropertySet")
            and r.RelatingPropertyDefinition.Name == fd.DIMENSIONS
            for p in r.RelatingPropertyDefinition.HasProperties}
    assert set(dims) == {"A", "B", "T"}                   # O is optional
    assert dims["T"].is_a("IfcLabel") and dims["T"].wrappedValue == "12+50.00"
    assert dims["A"].wrappedValue == pytest.approx(12.0 * m.ctx.ft_to_m)
    assert _ifc_formula_check(m, str(out)) == []
    # a dimension the formula reads, changed in the file, fails it
    a = next(p for p in f.by_type("IfcPropertySingleValue") if p.Name == "A")
    a.NominalValue = f.create_entity("IfcLengthMeasure", 13.0 * m.ctx.ft_to_m)
    bad = tmp_path / "bad.ifc"
    f.write(str(bad))
    (fail,) = _ifc_formula_check(m, str(bad))
    assert "PS-1 footing: Length" in fail
    # a required dimension left out is refused
    el.dimensions = {"A": 12.0, "T": "12+50.00"}
    with pytest.raises(ValueError, match=r"requires \['A', 'B', 'T'\]"):
        emit_ifc(m, str(tmp_path / "missing.ifc"), PC)


def test_quantities_go_to_the_standard_set_or_bimforges(tmp_path):
    """M.17: a footing's Length and GrossVolume are in
    Qto_FootingBaseQuantities; its Count, GrossArea, Perimeter, mean Width
    and volume-equivalent Height in BIMForge_BaseQuantities; the old
    Qto_BaseQuantities is not written (0.1.136). A fastener's class has no
    standard set."""
    import ifcopenshell
    import ifcopenshell.util.element as ue

    m = _fixture_model()
    out = tmp_path / "m17.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    el = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    qtos = ue.get_psets(el, qtos_only=True)

    def names(s):
        return set(qtos[s]) - {"id"}
    assert names("Qto_FootingBaseQuantities") == {"Length", "GrossVolume"}
    assert names("BIMForge_BaseQuantities") == {
        "Count", "GrossArea", "Perimeter", "Height", "Width"}
    assert "Qto_BaseQuantities" not in qtos
    k = m.ctx.ft_to_m
    assert qtos["Qto_FootingBaseQuantities"]["GrossVolume"] == pytest.approx(
        32.0 * k ** 3)
    assert qtos["BIMForge_BaseQuantities"]["Height"] == pytest.approx(2.0 * k)
    (bolt,) = f.by_type("IfcMechanicalFastener")
    assert set(ue.get_psets(bolt, qtos_only=True)) == {
        "BIMForge_BaseQuantities"}


def test_the_new_sets_alone_are_written(tmp_path):
    """0.1.136: the old generic set is gone; every set written is one of
    the new two."""
    import ifcopenshell
    m = _fixture_model()
    out = tmp_path / "new.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    assert {q.Name for q in f.by_type("IfcElementQuantity")} == {
        "Qto_FootingBaseQuantities", "BIMForge_BaseQuantities"}
    with pytest.raises(TypeError, match="legacy_qto"):
        emit_ifc(m, str(out), PC, legacy_qto=True)


def test_the_new_sets_are_keyed_after_the_sweep(tmp_path):
    """The new sets are written after the GlobalId sweep, keyed by their
    element and name (as BIMForge_Dimensions is), so no root the sweep
    numbers by file position moves (test_example_globalids)."""
    import ifcopenshell
    m = _fixture_model()
    # a family's own standard set is written in the loop, where it always
    # was, so the sweep numbers it: the one new set that is not keyed
    m.element("PS-1 footing").standard_qto = {
        "Qto_FootingBaseQuantities": {"Length": ("length", 4.0)}}
    out = tmp_path / "keyed.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    new = [q for q in f.by_type("IfcElementQuantity")
           if q.Name != "Qto_BaseQuantities"]
    assert new
    unkeyed = []
    for qs in new:
        (rel,) = qs.DefinesOccurrence
        (prod,) = rel.RelatedObjects
        if qs.GlobalId != m.ctx.guid(f"qto/{prod.GlobalId}/{qs.Name}"):
            unkeyed.append((prod.Name, qs.Name))
            continue
        assert rel.GlobalId == m.ctx.guid(
            f"rel/IfcRelDefinesByProperties/{qs.GlobalId}")
    assert unkeyed == [("PS-1 footing", "Qto_FootingBaseQuantities")]


def test_the_box_formula_holds_across_a_walls_two_sets(tmp_path):
    """M.3 after M.17: a wall's box GrossVolume sits in
    Qto_WallBaseQuantities with its Length; Width and the volume-equivalent
    Height are in BIMForge_BaseQuantities. The formula keeps its text and
    the gate reads it over both."""
    import ifcopenshell
    from bimforge.author.gate import _ifc_formula_check
    ctx = ProjectContext(name="formula", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=32))
    m = StructureModel("wall", ctx)
    stem = Prism("stem", [(0, 0), (20, 0), (20, 1), (0, 1)], 0.0, 8.0)
    m.add(Element.from_geometry("stem", stem, ifc_class="IfcWall",
                                volume_formula="box",
                                quantities={"length_ft": 20.0,
                                            "width_ft": 1.0}))
    out = tmp_path / "wall.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    (wall,) = f.by_type("IfcWall")
    sets = {r.RelatingPropertyDefinition.Name:
            {q.Name: q for q in r.RelatingPropertyDefinition.Quantities}
            for r in wall.IsDefinedBy
            if r.RelatingPropertyDefinition.is_a("IfcElementQuantity")}
    std = sets["Qto_WallBaseQuantities"]
    assert std["GrossVolume"].Formula == "Length * Width * Height"
    assert {"Length", "GrossFootPrintArea"} <= set(std)
    assert not {"Width", "Height"} & set(std)
    assert {"Width", "Height"} <= set(sets["BIMForge_BaseQuantities"])
    assert _ifc_formula_check(m, str(out)) == []


def _section_beam(ifc_class="IfcBeam", schema="IFC4X3_ADD2"):
    """A 36 ft beam of a 1 x 2 ft section, its GrossVolume a section
    formula, with no section_sf: only a family can give CrossSectionArea."""
    from bimforge.author.primitives import SectionPrism
    ctx = ProjectContext(name="section", schema=schema, epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=33))
    m = StructureModel("section", ctx)
    beam = SectionPrism("beam", [(-0.5, 0.0), (0.5, 0.0), (0.5, 2.0),
                                 (-0.5, 2.0)], 36.0)
    el = Element.from_geometry("beam", beam, ifc_class=ifc_class,
                               volume_formula="section",
                               quantities={"length_ft": 36.0, "width_ft": 1.0})
    m.add(el)
    return m, el


def test_a_formula_over_a_family_quantity_is_on_the_standard_set(tmp_path):
    """A section formula whose CrossSectionArea only the family gives is
    written on the standard set, where the gate reads it over both new
    sets; no old Qto_BaseQuantities is written."""
    import ifcopenshell
    from bimforge.author.gate import _ifc_formula_check
    m, el = _section_beam()
    el.standard_qto = {"Qto_BeamBaseQuantities": {
        "CrossSectionArea": ("area", 2.0)}}
    out = tmp_path / "beam.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    sets = {qs.Name: {q.Name: q for q in qs.Quantities}
            for qs in f.by_type("IfcElementQuantity")}
    assert sets["Qto_BeamBaseQuantities"]["GrossVolume"].Formula == (
        "CrossSectionArea * Length")
    assert "Qto_BaseQuantities" not in sets
    assert _ifc_formula_check(m, str(out)) == []


def test_a_formula_over_a_dropped_family_set_is_refused(tmp_path):
    """A family set is dropped when the element is written as another
    class (here IFC4's proxy for an IfcEarthworksFill), so a formula over
    one of its names reads a quantity the file never states: refused, as
    it was before M.17."""
    m, el = _section_beam("IfcEarthworksFill", "IFC4")
    el.standard_qto = {"Qto_EarthworksFillBaseQuantities": {
        "CrossSectionArea": ("area", 2.0)}}
    with pytest.raises(ValueError, match="needs CrossSectionArea"):
        emit_ifc(m, str(tmp_path / "proxy.ifc"))


def test_a_family_value_the_build_did_not_measure_is_refused(tmp_path):
    m = _fixture_model()
    m.element("PS-1 footing").standard_qto = {
        "Qto_FootingBaseQuantities": {"Length": ("length", 999.0)}}
    with pytest.raises(ValueError, match="999"):
        emit_ifc(m, str(tmp_path / "clash.ifc"), PC)


def _round_pile(ifc_class="IfcPile"):
    """A 2 ft round pile, 22.25 ft long: a plan footprint and a pay length."""
    import math
    area = math.pi * 1.0 ** 2
    return Element("pile", ifc_class=ifc_class, classifications=["P"],
                   quantities={"area_sf": area, "perimeter_ft": 2 * math.pi,
                               "volume_cf": area * 22.25, "length_ft": 22.25})


@pytest.mark.parametrize("ifc_class", ["IfcPile", "IfcColumn"])
def test_an_upright_member_keeps_its_pay_length_and_plan_width(ifc_class):
    """footprint / pay length is not a width: a 2 ft pile 22.25 ft long came
    out 0.1412 ft wide. An upright class keeps its declared Length and takes
    Width from the plan rectangle; Height is the plan side across Width, so
    Length x Width x Height is still the volume (not some 880 cf for this
    70 cf pile, as a Height of V / GrossArea, the length again, made it)."""
    from bimforge.author.emit_ifc import base_quantities
    q = {name: val for _entity, name, val
         in base_quantities(_round_pile(ifc_class), ft_to_m=1.0)}
    assert q["Length"] == pytest.approx(22.25)
    assert 1.7 <= q["Width"] <= 2.0
    assert q["Width"] * q["Height"] == pytest.approx(q["GrossArea"])
    assert (q["Length"] * q["Width"] * q["Height"]
            == pytest.approx(q["GrossVolume"]))


def test_a_piles_standard_length_in_the_file_is_its_pay_length(tmp_path):
    """Qto_PileBaseQuantities.Length is copied from Length, and the takeoff
    reads it first: it must be the pay length, read back from the file."""
    import ifcopenshell
    import ifcopenshell.util.element as ue
    m = _fixture_model()
    m.add(_round_pile())
    out = tmp_path / "pile.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    pile = f.by_type("IfcPile")[0]
    q = ue.get_psets(pile, qtos_only=True)
    # the fixture is in survey feet, the scale in international feet: 2 ppm
    scale = ifcopenshell.util.unit.calculate_unit_scale(f) / 0.3048
    assert q["Qto_PileBaseQuantities"]["Length"] * scale == pytest.approx(22.25, rel=1e-5)
    assert 1.7 <= q["BIMForge_BaseQuantities"]["Width"] * scale <= 2.0


def test_a_pile_paid_by_length_takes_off_as_a_box_of_its_volume(tmp_path):
    """A pile pays by LF, and a consumer that takes a volume from the
    takeoff element's Length x Width x Height (a structure section built
    from an LF pile) gets the pile's own 70 cf, read back from the file."""
    import math
    from bimforge.bim.ifc_takeoff import build_takeoff
    m = _fixture_model()
    m.add(_round_pile())
    out = tmp_path / "pile.ifc"
    emit_ifc(m, str(out))
    takeoff, _ = build_takeoff(
        str(out), {"codes": {"P": {"measure": "Length", "unit": "LF"}}})
    (row,) = [r for r in takeoff["rows"] if r["cost_code"] == "P"]
    assert row["quantity"] == pytest.approx(22.25, rel=1e-4)
    (el,) = row["elements"]
    box_cf = el["length_ft"] * el["width_ft"] * el["height_ft"]
    assert box_cf == pytest.approx(math.pi * 22.25, rel=1e-3)


def test_a_horizontal_footprint_member_keeps_252():
    """Off the upright classes, a declared length beats the plan rectangle
    and Width is the footprint over it (L x W == GrossArea), even for a
    member whose declared length equals its height (an 8 ft x 8 ft wall bay)."""
    from bimforge.author.emit_ifc import base_quantities
    el = Element("bay", ifc_class="IfcWall", classifications=["W"], quantities={
        "area_sf": 12.0, "perimeter_ft": 19.0, "volume_cf": 96.0,
        "length_ft": 8.0})
    q = {name: val for _entity, name, val in base_quantities(el, ft_to_m=1.0)}
    assert q["Length"] == pytest.approx(8.0)
    assert q["Width"] == pytest.approx(1.5)
    assert q["Length"] * q["Width"] == pytest.approx(q["GrossArea"])
    assert q["Height"] == pytest.approx(8.0)


def test_a_horizontal_swept_member_keeps_252():
    """The upright rule leaves a run's declared pay length alone."""
    from bimforge.author.emit_ifc import base_quantities
    el = Element("run", classifications=["B"], quantities={
        "length_ft": 100.0, "width_ft": 2.0, "volume_cf": 600.0})
    q = {name: val for _entity, name, val in base_quantities(el, ft_to_m=1.0)}
    assert q["Length"] == pytest.approx(100.0)
    assert q["Width"] == pytest.approx(2.0)
    assert q["GrossArea"] == pytest.approx(200.0)
    assert q["Height"] == pytest.approx(3.0)


@pytest.mark.parametrize("ifc_class", ["IfcPile", "IfcColumn"])
def test_an_upright_member_takes_the_box_formula(ifc_class):
    """Height is the plan side across Width, so Length x Width x Height is
    the upright's volume and the box formula is a true one for it."""
    from bimforge.author.emit_ifc import VOLUME_FORMULAS, volume_formula
    el = _round_pile(ifc_class)
    el.volume_formula = "box"
    assert volume_formula(el) == VOLUME_FORMULAS["box"]
