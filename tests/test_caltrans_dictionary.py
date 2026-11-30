"""`bimforge/caltrans/dictionary/caltrans-2025.bsdd.json`, the Caltrans 2025
dictionary (docs/agency-packs.md): well formed as the families dictionary is,
built from its sources, and in step with the inventory. Every *type* sheet of
a series the dictionary covers is a class, every class cites a sheet, and
every transcribed table is named for a class.
"""
import json
import re
import sys
from importlib.resources import files
from pathlib import Path

import pytest
import yaml

from bimforge import caltrans
# the families dictionary's well-formedness checks, run on this dictionary
# through the `dictionary` fixture below
from bimforge.author.tests.test_dictionary import (  # noqa: F401
    test_it_is_a_bsdd_import_document,
    test_part_relations_point_at_classes_in_this_dictionary,
)

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "data" / "caltrans-2025" / "inventory.yaml"
DICTIONARY = files("bimforge.caltrans") / "dictionary" / "caltrans-2025.bsdd.json"

#: the series the dictionary covers so far (ROADMAP P.10: one PR per series)
SERIES = ("A", "B", "D", "ES", "H", "P", "RS", "S", "T")

IFC_REFERENCE = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/prop/Reference"


@pytest.fixture(scope="module")
def dictionary():
    return json.loads(DICTIONARY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def inventory():
    return yaml.safe_load(INVENTORY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sheets(inventory):
    return {p["number"]: p for p in inventory["plans"]}


def plan(cls):
    """The sheet a class is built to: its StandardPlan value."""
    (value,) = [cp["PredefinedValue"] for cp in cls["ClassProperties"]
                if cp["Code"] == "StandardPlan"]
    return value


def series(number):
    return re.match(r"[A-Z]+", number).group()


def test_it_is_built_from_its_sources():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import build_caltrans_dictionary as build
    finally:
        sys.path.pop(0)
    assert build.main(["--check"]) == 0


def test_every_class_cites_an_inventory_sheet(dictionary, sheets):
    for c in dictionary["Classes"]:
        assert plan(c) in sheets, c["Code"]
        assert series(plan(c)) in SERIES, c["Code"]
        cited = c["DocumentReference"].removeprefix("Caltrans 2025 Standard Plans ")
        for number in cited.split(", "):
            assert number in sheets, (c["Code"], number)
            assert sheets[number]["class"] != "not modelled", (c["Code"], number)


def test_every_type_sheet_is_a_class(dictionary, inventory):
    planned = {plan(c) for c in dictionary["Classes"]}
    types = {p["number"] for p in inventory["plans"]
             if p["class"] == "type" and series(p["number"]) in SERIES}
    assert types <= planned, sorted(types - planned)


def test_codes_are_the_drawing_number_and_the_type(dictionary):
    for c in dictionary["Classes"]:
        code, number = c["Code"], plan(c).lower()
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", code), code
        # a grouping class is named for its series of sheets (b3-, d84-)
        assert code.startswith(number + "-") or number.startswith(
            code.split("-")[0]), (code, number)


def test_every_table_is_named_for_a_class(dictionary):
    codes = {c["Code"] for c in dictionary["Classes"]}
    for edition in caltrans.EDITIONS:
        names = {n for n in caltrans.table_names(edition)
                 if series(n.upper()) in SERIES}
        assert names, edition
        assert names <= codes, names - codes


def test_parents_are_classes_of_this_dictionary(dictionary):
    codes = {c["Code"] for c in dictionary["Classes"]}
    for c in dictionary["Classes"]:
        if "ParentClassCode" in c:
            assert c["ParentClassCode"] in codes, c["Code"]
            assert c["ParentClassCode"] != c["Code"]


def ifc_name(schema, name):
    """`IfcWallRETAININGWALL` -> (entity IfcWall, 'RETAININGWALL'); the
    predefined type is '' for a bare entity. Raises if either is not IFC4X3."""
    for i in range(len(name), 3, -1):
        try:
            entity = schema.declaration_by_name(name[:i])
        except RuntimeError:
            continue
        predefined = name[i:]
        if predefined:
            (attr,) = [a for a in entity.all_attributes() if a.name() == "PredefinedType"]
            items = attr.type_of_attribute().declared_type().enumeration_items()
            assert predefined in items, f"{name}: {predefined} is not a {entity.name()} type"
        return entity, predefined
    raise AssertionError(f"{name} is not an IFC4X3 entity")


def test_the_ifc_reference_is_the_standard_plan(dictionary):
    wrapper = pytest.importorskip("ifcopenshell.ifcopenshell_wrapper")
    import ifcopenshell.util.pset as psets
    schema = wrapper.schema_by_name("IFC4X3_ADD2")
    templates = psets.PsetQto("IFC4X3")
    for c in dictionary["Classes"]:
        for name in c["RelatedIfcEntityNamesList"]:
            entity, _ = ifc_name(schema, name)
            assert entity.is_abstract() is False, (c["Code"], name)
        for cp in c["ClassProperties"]:
            if cp["Code"] == "Reference":
                assert cp["PropertyUri"] == IFC_REFERENCE
                assert templates.get_by_name(cp["PropertySet"]), (c["Code"], cp["PropertySet"])
                assert cp["PredefinedValue"] == plan(c), c["Code"]


def test_allowed_values_are_unique(dictionary):
    """bSDD: an AllowedValues code is unique within its class property."""
    for c in dictionary["Classes"]:
        for cp in c["ClassProperties"]:
            codes = [v["Code"] for v in cp.get("AllowedValues", [])]
            assert len(set(codes)) == len(codes), (c["Code"], cp["Code"])


def test_only_numbers_carry_units(dictionary):
    for p in dictionary["Properties"]:
        if "Units" in p:
            assert p["DataType"] in ("Real", "Integer"), p["Code"]


def test_specification_sections_are_modelled_sections(dictionary, inventory):
    sections = {str(s["section"]): s for s in inventory["specifications"]}
    for c in dictionary["Classes"]:
        (spec,) = [cp for cp in c["ClassProperties"]
                   if cp["Code"] == "SpecificationSection"]
        assert spec["AllowedValues"], c["Code"]
        for v in spec["AllowedValues"]:
            assert sections[v["Code"]]["class"] in ("type", "detail"), (c["Code"], v)


def test_pay_items_are_standard_item_codes(dictionary):
    for c in dictionary["Classes"]:
        for cp in c["ClassProperties"]:
            if cp["Code"] == "PayItem":
                for v in cp["AllowedValues"]:
                    assert re.fullmatch(r"\d{6}", v["Code"]), (c["Code"], v)
                    assert v["Description"], (c["Code"], v)


def test_a_property_is_written_in_one_set(dictionary):
    """A property code means one thing: written in the same set by every
    class, so a reader finds it in one place."""
    seen = {}
    for c in dictionary["Classes"]:
        for cp in c["ClassProperties"]:
            if cp.get("PropertyCode"):
                assert seen.setdefault(cp["PropertyCode"], cp["PropertySet"]) \
                    == cp["PropertySet"], (c["Code"], cp["PropertyCode"])
