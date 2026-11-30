"""The table that places every quantity (M.17), held to buildingSMART's
quantity templates on IFC4X3 and IFC4."""
import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.util.pset  # noqa: E402

from bimforge.author import standard_qto as sq  # noqa: E402

X3 = "IFC4X3_ADD2"
FT = 0.3048006096012192


def _names(rows):
    return [n for _e, n, _v, _f in rows]


def test_every_row_names_only_template_quantities_of_their_measure():
    for set_name in sq.ROWS:
        on = [s for s in sq.SCHEMAS if sq.template_quantities(s, set_name)]
        assert on, f"{set_name}: no template on any schema"
        for schema in on:
            tpl = sq.template_quantities(schema, set_name)
            for ours, std in sq.row(schema, set_name).items():
                assert std in tpl, (schema, set_name, std)
                assert tpl[std] == sq.BIMFORGE_NAMES[ours], (schema, set_name,
                                                             ours, std)


@pytest.mark.parametrize("schema", sq.SCHEMAS)
def test_every_written_class_gets_the_set_its_templates_apply(schema):
    tpl = ifcopenshell.util.pset.get_template(schema)
    for cls in sq.WRITTEN_CLASSES:
        if not sq.schema_has(schema, cls):
            continue
        offered = {n for n in tpl.get_applicable_names(cls, qto_only=True)
                   if n.startswith("Qto_")} - {"Qto_BodyGeometryValidation"}
        # a set the templates offer for a class we write has a row, but
        # the proxy's, which holds only Net quantities
        assert not (offered - set(sq.ROWS)
                    - {"Qto_BuildingElementProxyQuantities"}), (cls, offered)
        std = sq.standard_set(schema, cls)
        assert std is None or std in offered, (cls, std, offered)
        if std is None:
            assert not offered & set(sq.ROWS), (cls, offered)


def test_a_wall_is_placed_by_the_table_not_by_name():
    computed = [("IfcQuantityCount", "Count", 1),
                ("IfcQuantityVolume", "GrossVolume", 2.0),
                ("IfcQuantityArea", "GrossArea", 3.0),
                ("IfcQuantityLength", "Perimeter", 8.0),
                ("IfcQuantityLength", "Height", 0.6),
                ("IfcQuantityLength", "Length", 3.0),
                ("IfcQuantityLength", "Width", 1.0)]
    placed = sq.place(X3, "IfcWall", computed,
                      volume_formula="Length * Width * Height")
    assert list(placed) == ["Qto_WallBaseQuantities", sq.BIMFORGE_SET]
    std = placed["Qto_WallBaseQuantities"]
    assert _names(std) == ["Length", "GrossFootPrintArea", "GrossVolume"]
    assert {n: (v, fm) for _e, n, v, fm in std}["GrossVolume"] == (
        2.0, "Length * Width * Height")
    # the volume-equivalent Height and the mean Width are BIMForge's own
    assert _names(placed[sq.BIMFORGE_SET]) == ["Count", "Perimeter",
                                               "Height", "Width"]


def test_ifc4_spells_the_walls_footprint_its_own_way():
    placed = sq.place("IFC4", "IfcWall",
                      [("IfcQuantityArea", "GrossArea", 3.0)])
    assert _names(placed["Qto_WallBaseQuantities"]) == ["GrossFootprintArea"]


def test_every_quantity_is_in_exactly_one_set():
    computed = [(ent, name, 1.0) for name, ent in sq.BIMFORGE_NAMES.items()]
    for schema in sq.SCHEMAS:
        for cls in sq.WRITTEN_CLASSES:
            if not sq.schema_has(schema, cls):
                continue
            placed = sq.place(schema, cls, computed)
            assert set(placed) <= {sq.standard_set(schema, cls),
                                   sq.BIMFORGE_SET}, (schema, cls)
            assert sum(len(rows) for rows in placed.values()) == len(computed)


def test_reinforcing_takes_count_and_its_weight_as_weight():
    placed = sq.place(X3, "IfcReinforcingBar",
                      [("IfcQuantityCount", "Count", 2),
                       ("IfcQuantityLength", "Length", 1.5),
                       ("IfcQuantityWeight", "GrossWeight", 1.5)])
    assert list(placed) == ["Qto_ReinforcingElementBaseQuantities"]
    assert _names(placed["Qto_ReinforcingElementBaseQuantities"]) == [
        "Count", "Length", "Weight"]


def test_a_columns_plan_length_stays_out_of_its_standard_set():
    placed = sq.place(X3, "IfcColumn",
                      [("IfcQuantityLength", "Length", 1.08),
                       ("IfcQuantityVolume", "GrossVolume", 10.3)])
    assert _names(placed["Qto_ColumnBaseQuantities"]) == ["GrossVolume"]
    assert _names(placed[sq.BIMFORGE_SET]) == ["Length"]


@pytest.mark.parametrize("cls", [
    "IfcBuildingElementProxy", "IfcDiscreteAccessory", "IfcMechanicalFastener",
    "IfcElementAssembly", "IfcEarthworksElement", "IfcBearing",
    "IfcGeographicElement"])
def test_a_class_with_no_standard_set_has_bimforges_alone(cls):
    placed = sq.place(X3, cls, [("IfcQuantityVolume", "GrossVolume", 1.0)])
    assert list(placed) == [sq.BIMFORGE_SET]


def test_an_ifc4x3_class_on_ifc4_has_no_standard_set():
    assert sq.standard_set("IFC4", "IfcCourse") is None
    assert sq.standard_set("IFC4", "IfcBuildingElementProxy") is None


def test_a_family_gives_what_only_it_knows():
    family = {"Qto_CourseBaseQuantities": {
        "Length": ("length", 100.0, "EndStation - StartStation"),
        "Width": ("length", 24.0), "Thickness": ("length", 0.4),
        "Volume": ("volume", 960.0)}}
    computed = [("IfcQuantityCount", "Count", 1),
                ("IfcQuantityVolume", "GrossVolume", 960.0 * FT ** 3),
                ("IfcQuantityLength", "Length", 100.0 * FT)]
    placed = sq.place(X3, "IfcCourse", computed, family, ft_to_m=FT)
    std = placed["Qto_CourseBaseQuantities"]
    assert _names(std) == ["Length", "Width", "Thickness", "Volume"]
    length = std[0]
    assert length[2] == pytest.approx(100.0 * FT)
    assert length[3] == "EndStation - StartStation"
    assert _names(placed[sq.BIMFORGE_SET]) == ["Count", "GrossVolume"]


def test_a_family_value_the_build_measured_differently_is_refused():
    with pytest.raises(ValueError, match="999"):
        sq.place(X3, "IfcFooting", [("IfcQuantityLength", "Length", 4 * FT)],
                 {"Qto_FootingBaseQuantities": {"Length": ("length", 999.0)}},
                 ft_to_m=FT)


@pytest.mark.parametrize("family, why", [
    ({"Qto_FootingBaseQuantities": {"Depth": ("length", 1.0)}},
     "no quantity 'Depth'"),
    ({"Qto_FootingBaseQuantities": {"Length": ("furlong", 1.0)}}, "furlong"),
    ({"Qto_FootingBaseQuantities": {"Length": ("area", 1.0)}},
     "IfcQuantityLength"),
    ({"Qto_WallBaseQuantities": {"Length": ("length", 1.0)}},
     "standard quantity set of IfcFooting"),
])
def test_a_family_set_the_template_does_not_define_is_refused(family, why):
    with pytest.raises(ValueError, match=why):
        sq.place(X3, "IfcFooting", [], family)


def test_a_weight_and_a_count_convert_from_the_feet_domain():
    placed = sq.place(X3, "IfcReinforcingBar", [], {
        "Qto_ReinforcingElementBaseQuantities": {
            "Weight": ("weight", 10.0), "Count": ("count", 3)}})
    rows = {n: (e, v) for e, n, v, _f in
            placed["Qto_ReinforcingElementBaseQuantities"]}
    assert rows["Count"] == ("IfcQuantityCount", 3.0)
    assert rows["Weight"][0] == "IfcQuantityWeight"
    assert rows["Weight"][1] == pytest.approx(10.0 * 0.45359237)


def test_an_empty_family_set_adds_nothing():
    placed = sq.place(X3, "IfcFooting",
                      [("IfcQuantityLength", "Length", 1.0)],
                      {"Qto_FootingBaseQuantities": {}})
    assert _names(placed["Qto_FootingBaseQuantities"]) == ["Length"]


def test_write_set_writes_a_count_as_an_integer_and_the_method():
    f = ifcopenshell.file(schema=X3)
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall")
    qto = sq.write_set(f, wall, sq.BIMFORGE_SET, [
        ("IfcQuantityCount", "Count", 2.0, None),
        ("IfcQuantityVolume", "GrossVolume", 1.5, "Length * Width * Height")])
    assert qto.MethodOfMeasurement == "BaseQuantities"
    count, vol = qto.Quantities
    assert count.CountValue == 2 and isinstance(count.CountValue, int)
    assert vol.VolumeValue == 1.5
    assert vol.Formula == "Length * Width * Height"
    assert count.Formula is None


def _footing(build, family_spec, **kw):
    return sq.place(X3, "IfcFooting", [("IfcQuantityLength", "Length", build)],
                    {"Qto_FootingBaseQuantities": {"Length": family_spec}},
                    **kw)


def test_a_family_value_just_inside_agree_is_accepted():
    placed = _footing(4.0, ("length", 4.0 * (1 + 0.5 * sq.AGREE)))
    assert placed["Qto_FootingBaseQuantities"][0][2] == 4.0


def test_a_family_value_just_outside_agree_is_refused():
    with pytest.raises(ValueError, match="build measured"):
        _footing(4.0, ("length", 4.0 * (1 + 2 * sq.AGREE)))


def test_a_small_value_is_held_to_agree_relative():
    # 4e-4 (a post's cross-section in m2) 0.1 % off is no rounding residue
    with pytest.raises(ValueError, match="build measured"):
        _footing(4e-4, ("length", 4e-4 * (1 + 1e-3)))
    assert _footing(4e-4, ("length", 4e-4 * (1 + 0.5 * sq.AGREE)))


@pytest.mark.parametrize("bad", ["4", True])
def test_a_computed_value_that_is_not_a_number_is_refused(bad):
    with pytest.raises(ValueError, match="footing B1.*Length"):
        sq.place(X3, "IfcFooting", [("IfcQuantityLength", "Length", bad)],
                 label="footing B1")


def test_moves_names_a_name_place_does_not_put_in_one_set(monkeypatch):
    monkeypatch.setattr(sq, "place", lambda *a, **k: {})
    with pytest.raises(RuntimeError, match="IFC4X3.*IfcBeam.*Count"):
        sq.moves()


def test_a_build_zero_agrees_with_a_family_rounding_residue():
    placed = _footing(0.0, ("length", 1e-13))
    assert placed["Qto_FootingBaseQuantities"][0][2] == 0.0


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_family_value_that_is_not_finite_is_refused(bad):
    with pytest.raises(ValueError, match="footing B1.*finite"):
        _footing(4.0, ("length", bad), label="footing B1")


@pytest.mark.parametrize("bad", [float("nan"), float("-inf"), None])
def test_a_computed_value_that_is_not_a_finite_number_is_refused(bad):
    with pytest.raises(ValueError, match="footing B1.*Length"):
        sq.place(X3, "IfcFooting", [("IfcQuantityLength", "Length", bad)],
                 label="footing B1")


@pytest.mark.parametrize("spec", [("length",), (), "length", ("length", None),
                                  ("length", "four"), ("length", "4"),
                                  ("length", True), ("length", 4.0, 7),
                                  ("length", 4.0, ["L"])])
def test_a_malformed_family_entry_is_refused_naming_the_element(spec):
    with pytest.raises(ValueError, match="footing B1.*Length"):
        _footing(4.0, spec, label="footing B1")


def test_the_builds_formula_wins_over_the_familys():
    placed = sq.place(X3, "IfcFooting",
                      [("IfcQuantityVolume", "GrossVolume", 2.0)],
                      {"Qto_FootingBaseQuantities": {
                          "GrossVolume": ("volume", 2.0, "family formula")}},
                      volume_formula="Length * Width * Height")
    (gv,) = placed["Qto_FootingBaseQuantities"]
    assert gv[3] == "Length * Width * Height"


def test_a_class_two_rows_apply_to_is_refused(monkeypatch):
    class _Two:
        def get_applicable_names(self, ifc_class, qto_only=True):
            return ["Qto_BodyGeometryValidation", "Qto_WallBaseQuantities",
                    "Qto_SlabBaseQuantities"]
    sq.standard_set.cache_clear()
    monkeypatch.setattr(sq, "_template", lambda key: _Two())
    try:
        with pytest.raises(RuntimeError, match="one standard set"):
            sq.standard_set(X3, "IfcWall")
    finally:
        sq.standard_set.cache_clear()


def test_write_set_refuses_a_count_that_is_not_whole():
    f = ifcopenshell.file(schema=X3)
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall")
    with pytest.raises(ValueError, match="2.5"):
        sq.write_set(f, wall, sq.BIMFORGE_SET,
                     [("IfcQuantityCount", "Count", 2.5, None)])


def test_write_set_refuses_an_empty_set():
    f = ifcopenshell.file(schema=X3)
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall")
    with pytest.raises(ValueError, match="at least one"):
        sq.write_set(f, wall, sq.BIMFORGE_SET, [])


def test_the_shipped_moves_file_is_the_tables():
    from importlib.resources import files
    shipped = (files("bimforge.bim") / "contract"
               / "qto_moves.json").read_bytes()
    assert shipped == sq.moves_json().encode("utf-8"), (
        "regenerate it: python -m bimforge.author.standard_qto")


def test_a_walls_moves_follow_the_table():
    w = sq.moves()["moves"]["IFC4X3"]["IfcWall"]
    assert w["Qto_BaseQuantities.GrossVolume"] == \
        "Qto_WallBaseQuantities.GrossVolume"
    assert w["Qto_BaseQuantities.Count"] == "BIMForge_BaseQuantities.Count"
    # the volume-equivalent Height is not the standard set's Height
    assert w["Qto_BaseQuantities.Height"] == "BIMForge_BaseQuantities.Height"
    assert w["Qto_BaseQuantities.Width"] == "BIMForge_BaseQuantities.Width"
    assert w["Qto_BaseQuantities.GrossArea"] == \
        "Qto_WallBaseQuantities.GrossFootPrintArea"
    assert w["Qto_TakeoffBaseQuantities.GrossVolume"] == \
        "Qto_WallBaseQuantities.GrossVolume"
    assert sq.moves()["moves"]["IFC4"]["IfcWall"][
        "Qto_BaseQuantities.GrossArea"] == \
        "Qto_WallBaseQuantities.GrossFootprintArea"


def test_every_quantity_of_every_class_has_a_move():
    for schema, by_class in sq.moves()["moves"].items():
        for cls, pairs in by_class.items():
            assert set(pairs) == {f"{old}.{n}" for old in sq.LEGACY_SETS
                                  for n in sq.BIMFORGE_NAMES}, (schema, cls)


def test_moved_reads_the_shipped_file():
    assert sq.moved("IFC4X3_ADD2", "IfcWall", "Qto_BaseQuantities.Height") \
        == "BIMForge_BaseQuantities.Height"
    assert sq.moved("IFC4", "IfcCourse", "Qto_BaseQuantities.Length") is None
    assert sq.moved("IFC4", "IfcBuildingElementProxy",
                    "Qto_BaseQuantities.Length") == \
        "BIMForge_BaseQuantities.Length"
    assert sq.moved("IFC4X3", "IfcWall", "Qto_WallBaseQuantities.Length") \
        is None


def test_a_wall_standard_case_moves_as_a_wall():
    """dxf2bim writes a layer's IfcWallStandardCase as is: its old
    quantities move where an IfcWall's do, on both schemas."""
    for schema in sq.SCHEMAS:
        for name in sq.BIMFORGE_NAMES:
            old = f"Qto_TakeoffBaseQuantities.{name}"
            assert sq.moved(schema, "IfcWallStandardCase", old) ==                 sq.moved(schema, "IfcWall", old) is not None, (schema, name)


def test_the_moves_doc_is_the_shipped_file():
    """docs/qto-moves.md, the release's old -> new table for readers, is
    the shipped moves file printed: every class, every name, both
    schemas."""
    if not sq.MOVES_DOC_PATH.parent.is_dir():
        pytest.skip("not a source checkout: no docs/")
    assert sq.MOVES_DOC_PATH.read_text("utf-8").replace("\r\n", "\n") == \
        sq.moves_doc(), "regenerate it: python -m bimforge.author.standard_qto"
    assert sq.main(["--check"]) == 0
    doc = sq.moves_doc()
    for cls in sq.WRITTEN_CLASSES:
        assert f"## {cls}\n" in doc
    assert ("| GrossArea | `Qto_WallBaseQuantities.GrossFootPrintArea` | "
            "`Qto_WallBaseQuantities.GrossFootprintArea` |") in doc
    assert ("| GrossWeight | `Qto_ReinforcingElementBaseQuantities.Weight` "
            "| `Qto_ReinforcingElementBaseQuantities.Weight` |") in doc


def test_the_moves_doc_says_where_a_class_is_not_in_the_schema():
    data = {"moves": {"IFC4X3": {"IfcCourse": {
        f"{old}.{n}": f"{sq.BIMFORGE_SET}.{n}"
        for old in sq.LEGACY_SETS for n in sq.BIMFORGE_NAMES}}, "IFC4": {}}}
    doc = sq.moves_doc(data)
    assert ("| Length | `BIMForge_BaseQuantities.Length` | not in IFC4: see "
            "IfcBuildingElementProxy |") in doc


def test_the_release_notes_table_lists_every_class():
    table = sq.moves_table()
    for cls in sq.WRITTEN_CLASSES:
        assert f"| {cls} |" in table


def test_the_moves_file_ships_as_package_data():
    import tomllib
    from pathlib import Path
    doc = tomllib.loads((Path(__file__).resolve().parents[3]
                         / "pyproject.toml").read_text("utf-8"))
    assert "contract/*.json" in \
        doc["tool"]["setuptools"]["package-data"]["bimforge.bim"]
