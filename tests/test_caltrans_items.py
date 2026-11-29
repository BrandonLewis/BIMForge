"""`bimforge/caltrans/dictionary/caltrans-items-2025.bsdd.json`, the pay item
dictionary (docs/agency-packs.md): one class per Caltrans standard item code,
with its unit and measurement rule, related to the types that name it. It is
a bSDD import document as the families dictionary is, and it agrees with
`data/caltrans-2025/item-codes.yaml` and the Caltrans dictionary.
"""
import json
import re
from importlib.resources import files
from pathlib import Path

import pytest
import yaml

# the families dictionary's document check, run on this dictionary through the
# `dictionary` fixture below. Its part-relation check is not: an item's
# relations point into the Caltrans dictionary, which
# test_relations_are_the_types_that_name_the_item holds instead.
from bimforge.author.tests.test_dictionary import (  # noqa: F401
    test_it_is_a_bsdd_import_document,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "caltrans-2025"
DICTIONARIES = files("bimforge.caltrans") / "dictionary"
TYPES_BASE = "https://identifier.buildingsmart.org/uri/bimforge/caltrans-2025/0.1/class/"


@pytest.fixture(scope="module")
def dictionary():
    return json.loads((DICTIONARIES / "caltrans-items-2025.bsdd.json")
                      .read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def types():
    return json.loads((DICTIONARIES / "caltrans-2025.bsdd.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def items():
    return yaml.safe_load((DATA / "item-codes.yaml").read_text(encoding="utf-8"))


def props(cls):
    return {cp["Code"]: cp for cp in cls["ClassProperties"]}


def test_the_item_list_cites_the_manifest():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    ids = {d["id"] for d in manifest["documents"]}
    assert {"item-codes-2026-04-20", "standard-specifications-2025"} <= ids


def test_every_item_code_is_a_class(dictionary, items):
    codes = [i["code"] for i in items]
    assert len(codes) == len(set(codes))
    assert all(isinstance(c, str) and re.fullmatch(r"\d{6}", c) for c in codes)
    assert [c["Code"] for c in dictionary["Classes"]] == codes


def test_every_class_has_its_unit_section_and_rule(dictionary, items):
    inventory = yaml.safe_load((DATA / "inventory.yaml").read_text(encoding="utf-8"))
    sections = {str(s["section"]) for s in inventory["specifications"]}
    by_code = {i["code"]: i for i in items}
    for c in dictionary["Classes"]:
        item, p = by_code[c["Code"]], props(c)
        assert c["Name"] == item["description"]
        assert c["RelatedIfcEntityNamesList"] == ["IfcCostItem"]
        assert p["PayItemUnit"]["PredefinedValue"] == item["unit"]
        assert p["SpecificationSection"]["PredefinedValue"] in sections, c["Code"]
        assert p["FinalPayItem"]["PredefinedValue"] == ("true" if item.get("final") else "false")
        rule = p["MeasurementRule"]["PredefinedValue"]
        assert rule.startswith("Paid by the "), c["Code"]
        if item.get("payment_clause"):
            clause = item["payment_clause"]
            # a section's own PAYMENT clause, NN-N.04
            assert re.fullmatch(rf"{item['section']}-\d+\.04", clause), c["Code"]
            assert p["PaymentClause"]["PredefinedValue"] == clause
            assert f"section {clause}" in rule
        for sentence in item.get("measurement", []):
            assert sentence in rule and "$" not in sentence, c["Code"]


#: what a PDF page break leaves in extracted text: the running header
#: (SECTION 19 EARTHWORK) and the headings of the sections that follow
LEAKS = re.compile(r"SECTION \d+|DIVISION [IVX]+|RESERVED")


def test_measurement_quotes_hold_no_page_furniture(items):
    for item in items:
        for sentence in item.get("measurement", []):
            leak = LEAKS.search(sentence)
            assert not leak, (item["code"], leak and leak[0])


def test_every_pay_item_of_a_type_is_an_item(types, dictionary):
    by_code = {c["Code"]: c for c in dictionary["Classes"]}
    for t in types["Classes"]:
        for cp in t["ClassProperties"]:
            if cp["Code"] == "PayItem":
                for v in cp["AllowedValues"]:
                    assert v["Code"] in by_code, (t["Code"], v["Code"])
                    item = by_code[v["Code"]]
                    unit = props(item)["PayItemUnit"]["PredefinedValue"]
                    assert v["Description"] == f"{item['Name']} ({unit})", (t["Code"], v)


def test_a_type_cites_the_sections_of_its_pay_items(types, dictionary):
    """A type's SpecificationSection covers the section of every item it is
    paid by: the section that measures and pays for the item governs it too."""
    section = {c["Code"]: props(c)["SpecificationSection"]["PredefinedValue"]
               for c in dictionary["Classes"]}
    for t in types["Classes"]:
        p = props(t)
        cited = {v["Code"] for v in p["SpecificationSection"]["AllowedValues"]}
        paid = {section[v["Code"]] for v in p.get("PayItem", {}).get("AllowedValues", [])}
        assert paid <= cited, (t["Code"], sorted(paid - cited))


def test_relations_are_the_types_that_name_the_item(types, dictionary):
    named = {}
    for t in types["Classes"]:
        for cp in t["ClassProperties"]:
            if cp["Code"] == "PayItem":
                for v in cp["AllowedValues"]:
                    named.setdefault(v["Code"], set()).add(t["Code"])
    related = {}
    for c in dictionary["Classes"]:
        for r in c.get("ClassRelations", []):
            assert r["RelationType"] == "HasReference"
            assert r["RelatedClassUri"].startswith(TYPES_BASE)
            related.setdefault(c["Code"], set()).add(r["RelatedClassUri"][len(TYPES_BASE):])
    assert related == named
