"""#212: an Element.psets (measure, value) pair in a standard set takes the
template's own measure type (buildingSMART PSE001); a project set keeps the
generic measure."""
import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

from bimforge.author.emit_ifc import _pset_properties  # noqa: E402

FT = 0.3048


def _file(schema="IFC4X3"):
    return ifcopenshell.file(schema=schema)


def test_a_standard_set_takes_the_templates_narrower_type():
    f = _file()
    out = _pset_properties(f, {"Height": ("length", 3.5), "Reference": "B11-51"},
                           FT, "Pset_RailingCommon")
    assert out["Height"].is_a() == "IfcPositiveLengthMeasure"
    assert out["Height"].wrappedValue == pytest.approx(3.5 * FT)
    assert out["Reference"] == "B11-51"


def test_non_negative_length():
    f = _file()
    out = _pset_properties(f, {"NominalThickness": ("length", 0.0)}, FT,
                           "Pset_CourseCommon")
    assert out["NominalThickness"].is_a() == "IfcNonNegativeLengthMeasure"


def test_a_project_set_keeps_the_generic_measure():
    f = _file()
    out = _pset_properties(f, {"PlaneElevation": ("length", 100.0)}, FT,
                           "BIMForge_Terrain")
    assert out["PlaneElevation"].is_a() == "IfcLengthMeasure"
    out = _pset_properties(f, {"X": ("area", 2.0)}, FT)   # no set name
    assert out["X"].is_a() == "IfcAreaMeasure"
    assert out["X"].wrappedValue == pytest.approx(2.0 * FT ** 2)


def test_a_name_the_template_lacks_is_refused():
    with pytest.raises(ValueError, match="has no property 'HeightFt'"):
        _pset_properties(_file(), {"HeightFt": ("length", 3.5)}, FT,
                         "Pset_RailingCommon")
    with pytest.raises(ValueError, match="has no property 'Stage'"):
        _pset_properties(_file(), {"Stage": "1"}, FT, "Pset_WallCommon")


def test_a_measure_of_the_wrong_kind_is_refused():
    with pytest.raises(ValueError, match="is an IfcPositiveLengthMeasure, "
                                         "not a area measure"):
        _pset_properties(_file(), {"Height": ("area", 3.5)}, FT,
                         "Pset_RailingCommon")


def test_a_value_outside_the_range_is_refused():
    with pytest.raises(ValueError, match="must be positive"):
        _pset_properties(_file(), {"Height": ("length", 0.0)}, FT,
                         "Pset_RailingCommon")
    with pytest.raises(ValueError, match="must not be negative"):
        _pset_properties(_file(), {"NominalThickness": ("length", -1.0)}, FT,
                         "Pset_CourseCommon")


def test_a_set_the_schema_lacks_is_a_project_set_there():
    # Pset_CourseCommon is IFC4X3's; on IFC4 the name has no template
    out = _pset_properties(_file("IFC4"), {"NominalThickness": ("length", 1.0)},
                           FT, "Pset_CourseCommon")
    assert out["NominalThickness"].is_a() == "IfcLengthMeasure"


def test_an_emitted_railing_height_is_typed_by_its_template(tmp_path):
    """End to end through emit_ifc: the written property is the template's."""
    import uuid
    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.model import Element, StructureModel
    from bimforge.author.primitives import Prism
    from bimforge.author.project import ProjectContext
    import ifcopenshell.util.element as ue
    ctx = ProjectContext(name="t", guid_ns=uuid.UUID(int=212))
    m = StructureModel("t", ctx)
    p = Prism("rail", [(0, 0), (10, 0), (10, 0.5), (0, 0.5)], 0.0, 3.5,
              ifc="IfcRailing")
    m.add(Element.from_geometry(
        "rail", p, ifc_class="IfcRailing", predefined_type="HANDRAIL",
        psets={"Pset_RailingCommon": {"Height": ("length", 3.5)}}))
    out = tmp_path / "t.ifc"
    emit_ifc(m, str(out), allow_local=True)
    f = ifcopenshell.open(str(out))
    rail = f.by_type("IfcRailing")[0]
    prop = next(p for d in rail.IsDefinedBy
                if d.is_a("IfcRelDefinesByProperties")
                and d.RelatingPropertyDefinition.Name == "Pset_RailingCommon"
                for p in d.RelatingPropertyDefinition.HasProperties
                if p.Name == "Height")
    assert prop.NominalValue.is_a() == "IfcPositiveLengthMeasure"
    assert ue.get_psets(rail)["Pset_RailingCommon"]["Height"] == \
        pytest.approx(3.5 * ctx.ft_to_m, rel=1e-6)
