#!/usr/bin/env python3
"""Build the Caltrans 2025 dictionaries (bSDD import format) from their sources.

The classes are written by series, as the sheets were read, in
`data/caltrans-2025/classes/<series>.yaml`, and the properties they use once,
in `data/caltrans-2025/classes/properties.yaml`. This script joins them with
the inventory (sheet titles, specification sections) and writes
`bimforge/caltrans/dictionary/caltrans-2025.bsdd.json`.

The pay item dictionary, `caltrans-items-2025.bsdd.json` beside it, has one
class per standard item code in `data/caltrans-2025/item-codes.yaml`, with its
unit and measurement rule, related to the types whose `pay_items` name it.

    python scripts/build_caltrans_dictionary.py           # write both dictionaries
    python scripts/build_caltrans_dictionary.py --check   # exit 1 if either is stale

A class source entry:

    - code: b3-1a-retaining-wall-type-1-case-1
      sheet: B3-1A                    # the inventory's sheet number
      also: [B3-5]                    # detail sheets that also govern it
      name: Retaining wall Type 1 (Case 1)
      definition: ...
      ifc: [IfcWall, IfcWallRETAININGWALL]
      ifc_reason: ...                 # why, from the IFC4X3 definition (not written out)
      pset: Pset_WallCommon           # where the IFC Reference goes; null if none
      parent: b3-retaining-wall       # a grouping class
      part_of: null                   # the whole (or a list of them), for a part
      spec_sections: [51, 52]
      pay_items: {'510060': STRUCTURAL CONCRETE, RETAINING WALL}
      properties:
        - {code: DesignHeight, role: parameter, unit: ft, values: ['4', '6'],
           definition: the sheet's own reading of the property}
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "caltrans-2025"
SOURCES = DATA / "classes"
OUT = ROOT / "bimforge" / "caltrans" / "dictionary" / "caltrans-2025.bsdd.json"
ITEMS = DATA / "item-codes.yaml"
ITEMS_OUT = OUT.with_name("caltrans-items-2025.bsdd.json")

ORGANIZATION = "bimforge"
CODE = "caltrans-2025"
ITEMS_CODE = "caltrans-items-2025"
VERSION = "0.1"
IFC_REFERENCE = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/prop/Reference"

#: role -> the property set its properties are written in
PSETS = {"parameter": "Caltrans_StandardPlan", "project": "Caltrans_StandardPlan",
         "output": "Caltrans_Tabulated"}
SPECIFICATION = "Caltrans_Specification"
ROLES = {"parameter": "Selects or sizes the type, as the sheet tabulates against it.",
         "project": "Supplied by the project's plans; the sheet leaves it to the Engineer.",
         "output": "Tabulated by the sheet for the selected type."}

#: properties every class carries, whatever its sheet
FIXED = {
    "StandardPlan": {"Name": "Standard plan", "DataType": "String",
                     "Definition": "The Caltrans standard plan sheet the element is built to."},
    "SpecificationSection": {"Name": "Specification section", "DataType": "String",
                             "Definition": "A section of the Caltrans 2025 Standard "
                                           "Specifications that governs the type."},
    "PayItem": {"Name": "Pay item", "DataType": "String",
                "Definition": "A Caltrans standard item code that pays for the type."},
}


#: the item list's units, as the measurement rule names them
UNITS = {"LF": "linear foot", "EA": "each", "CY": "cubic yard", "LS": "lump sum",
         "SQFT": "square foot", "TON": "ton", "SQYD": "square yard", "LB": "pound",
         "DAY": "day", "STA": "station", "CF": "cubic foot", "ACRE": "acre",
         "MFBM": "thousand foot board measure", "HR": "hour", "GAL": "gallon",
         "WDAY": "working day", "MO": "month", "LNMI": "lane mile"}
PAY_ITEM = "Caltrans_PayItem"
ITEM_PROPERTIES = {
    "PayItemUnit": {"Name": "Pay item unit", "DataType": "String",
                    "Definition": "The unit the item list pays the item by."},
    "SpecificationSection": FIXED["SpecificationSection"] | {
        "Definition": "The section of the Caltrans 2025 Standard Specifications the "
                      "item list names for the item."},
    "PaymentClause": {"Name": "Payment clause", "DataType": "String",
                      "Definition": "The PAYMENT clause of the Standard Specifications "
                                    "that measures the item."},
    "FinalPayItem": {"Name": "Final pay item", "DataType": "Boolean",
                     "Definition": "The item list marks it F: paid on the Bid Item List "
                                   "quantity (section 9-1.02C)."},
    "MeasurementRule": {"Name": "Measurement rule", "DataType": "String",
                        "Definition": "How the item's payment quantity is measured."},
}


def class_uri(code: str, dictionary: str = CODE) -> str:
    return (f"https://identifier.buildingsmart.org/uri/{ORGANIZATION}/{dictionary}/"
            f"{VERSION}/class/{code}")


def load_sources() -> tuple[dict, list]:
    props = yaml.safe_load((SOURCES / "properties.yaml").read_text(encoding="utf-8"))
    classes = []
    for path in sorted(SOURCES.glob("*.yaml")):
        if path.name != "properties.yaml":
            classes += yaml.safe_load(path.read_text(encoding="utf-8"))
    return props, classes


def build() -> dict:
    props, classes = load_sources()
    inventory = yaml.safe_load((DATA / "inventory.yaml").read_text(encoding="utf-8"))
    sheets = {p["number"]: p for p in inventory["plans"]}
    sections = {s["section"]: s for s in inventory["specifications"]}

    out_classes, used = [], set()
    for c in classes:
        refs = [c["sheet"]] + list(c.get("also", []))
        for r in refs:
            assert r in sheets, f"{c['code']}: {r} is not in the inventory"
        cps = []
        if c.get("pset"):
            cps.append({"Code": "Reference", "PropertyUri": IFC_REFERENCE,
                        "PropertySet": c["pset"], "PredefinedValue": c["sheet"],
                        "IsRequired": True,
                        "Description": "The standard plan the element is built to."})
        cps.append({"Code": "StandardPlan", "PropertyCode": "StandardPlan",
                    "PropertySet": PSETS["parameter"], "PredefinedValue": c["sheet"],
                    "IsRequired": True})
        for p in c.get("properties", []):
            code, role = p["code"], p["role"]
            assert code in props, f"{c['code']}: property {code} is not in properties.yaml"
            units = props[code].get("units", [])
            if p.get("unit") and p["unit"] not in units:
                raise ValueError(f"{c['code']}: {code} is printed in {p['unit']!r}, "
                                 f"not one of its units {units}")
            values = [str(v) for v in p.get("values") or []]
            if len(set(values)) != len(values):
                repeated = sorted({v for v in values if values.count(v) > 1})
                raise ValueError(f"{c['code']}: {code} repeats the values {repeated}")
            used.add(code)
            description = ROLES[role]
            if p.get("definition"):                     # the sheet's own reading
                description = f"{p['definition']} {description}"
            if len(props[code].get("units", [])) > 1:
                description += f" The sheet prints it in {p['unit']}."
            cp = {"Code": code, "PropertyCode": code, "PropertySet": PSETS[role],
                  "IsRequired": role != "output", "Description": description}
            if values:
                cp["AllowedValues"] = [{"Code": v, "Value": v} for v in values]
            cps.append(cp)
        cps.append({"Code": "SpecificationSection", "PropertyCode": "SpecificationSection",
                    "PropertySet": SPECIFICATION, "IsRequired": False,
                    "AllowedValues": [
                        {"Code": str(s), "Value": str(s),
                         "Description": f"Section {s} {sections[s]['title']}"}
                        for s in c["spec_sections"]]})
        if c.get("pay_items"):
            cps.append({"Code": "PayItem", "PropertyCode": "PayItem",
                        "PropertySet": SPECIFICATION, "IsRequired": False,
                        "AllowedValues": [{"Code": k, "Value": k, "Description": v}
                                          for k, v in c["pay_items"].items()]})
        entry = {
            "Code": c["code"], "Name": c["name"], "ClassType": "Class",
            "Definition": " ".join(c["definition"].split()),
            "RelatedIfcEntityNamesList": c["ifc"], "CountryOfOrigin": "US",
            "DocumentReference": "Caltrans 2025 Standard Plans " + ", ".join(refs),
        }
        if c.get("parent"):
            entry["ParentClassCode"] = c["parent"]
        entry["ClassProperties"] = cps
        if c.get("part_of"):                            # one whole, or a list
            wholes = c["part_of"] if isinstance(c["part_of"], list) else [c["part_of"]]
            entry["ClassRelations"] = [{"RelationType": "IsPartOf",
                                        "RelatedClassUri": class_uri(w)} for w in wholes]
        out_classes.append(entry)

    properties = [{"Code": k, **v} for k, v in FIXED.items()]
    for code in sorted(used):
        p = props[code]
        prop = {"Code": code, "Name": p.get("name", code), "DataType": p["datatype"],
                "Definition": " ".join(p["definition"].split())}
        if p.get("units"):
            if p["datatype"] == "String":
                # bSDD gives Units to numbers; a String holds the sheet's
                # printed text (4'-0"), so its unit goes in the definition
                prop["Definition"] += f" Printed in {' or '.join(p['units'])}."
            else:
                prop["Units"] = p["units"]
        properties.append(prop)
    return {
        "ModelVersion": "2.0", "OrganizationCode": ORGANIZATION, "DictionaryCode": CODE,
        "DictionaryName": "Caltrans 2025 Standard Plans", "DictionaryVersion": VERSION,
        "LanguageIsoCode": "en-US", "LanguageOnly": False, "UseOwnUri": False,
        "License": "Apache-2.0", "Status": "Preview",
        "MoreInfoUrl": ("https://dot.ca.gov/programs/design/"
                        "2025-ccs-standard-plans-and-standard-specifications"),
        "Classes": out_classes, "Properties": properties,
    }


def measurement_rule(item: dict) -> str:
    """The item's measurement rule: its unit, the clause that measures it and,
    where that clause names the item, its own sentences."""
    unit = item["unit"]
    rule = f"Paid by the {UNITS[unit]} ({unit})."
    if item.get("final"):
        rule += " A final pay item: paid on the Bid Item List quantity (section 9-1.02C)."
    if item.get("payment_clause"):
        rule += f" Measured as section {item['payment_clause']} provides"
        rule += (": " + " ".join(item["measurement"])) if item.get("measurement") else "."
    else:
        rule += " Measured by the Engineer under section 9-1.02."
    return rule


def build_items(types: dict) -> dict:
    """The pay item dictionary: a class per item code, related to the types
    (in `types`, the built Caltrans dictionary) whose PayItem names it."""
    items = yaml.safe_load(ITEMS.read_text(encoding="utf-8"))
    inventory = yaml.safe_load((DATA / "inventory.yaml").read_text(encoding="utf-8"))
    sections = {s["section"]: s for s in inventory["specifications"]}
    pays_for: dict = {}
    for c in types["Classes"]:
        for cp in c["ClassProperties"]:
            if cp["Code"] == "PayItem":
                for v in cp["AllowedValues"]:
                    pays_for.setdefault(v["Code"], []).append(c["Code"])
    missing = sorted(set(pays_for) - {i["code"] for i in items})
    assert not missing, f"pay items not in {ITEMS.name}: {missing}"
    out = []
    for i in items:
        code, section = i["code"], i["section"]
        title = sections[section]["title"]
        rule = measurement_rule(i)
        cps = [{"Code": "PayItemUnit", "PropertyCode": "PayItemUnit",
                "PropertySet": PAY_ITEM, "PredefinedValue": i["unit"], "IsRequired": True},
               {"Code": "SpecificationSection", "PropertyCode": "SpecificationSection",
                "PropertySet": PAY_ITEM, "PredefinedValue": str(section), "IsRequired": True}]
        if i.get("payment_clause"):
            cps.append({"Code": "PaymentClause", "PropertyCode": "PaymentClause",
                        "PropertySet": PAY_ITEM, "PredefinedValue": i["payment_clause"],
                        "IsRequired": False})
        cps += [{"Code": "FinalPayItem", "PropertyCode": "FinalPayItem",
                 "PropertySet": PAY_ITEM, "PredefinedValue": "true" if i.get("final") else "false",
                 "IsRequired": True},
                {"Code": "MeasurementRule", "PropertyCode": "MeasurementRule",
                 "PropertySet": PAY_ITEM, "PredefinedValue": rule, "IsRequired": True}]
        entry = {"Code": code, "Name": i["description"], "ClassType": "Class",
                 "Definition": f"Caltrans standard item {code}, paid by the "
                               f"{UNITS[i['unit']]} under Section {section} {title}.",
                 "RelatedIfcEntityNamesList": ["IfcCostItem"], "CountryOfOrigin": "US",
                 "DocumentReference": "Caltrans standard item codes, 2026-04-20; "
                                      "Caltrans 2025 Standard Specifications",
                 "ClassProperties": cps}
        if code in pays_for:
            entry["ClassRelations"] = [{"RelationType": "HasReference",
                                        "RelatedClassUri": class_uri(t)}
                                       for t in pays_for[code]]
        out.append(entry)
    return {
        "ModelVersion": "2.0", "OrganizationCode": ORGANIZATION, "DictionaryCode": ITEMS_CODE,
        "DictionaryName": "Caltrans standard item codes (2025 Standard Specifications)",
        "DictionaryVersion": VERSION,
        "LanguageIsoCode": "en-US", "LanguageOnly": False, "UseOwnUri": False,
        "License": "Apache-2.0", "Status": "Preview",
        "MoreInfoUrl": ("https://dot.ca.gov/programs/design/"
                        "2025-ccs-standard-plans-and-standard-specifications"),
        "Classes": out,
        "Properties": [{"Code": k, **v} for k, v in ITEM_PROPERTIES.items()],
    }


def render(doc: dict) -> str:
    """The file's text, LF as git stores it (.gitattributes keeps it LF)."""
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if a dictionary differs from its sources")
    args = ap.parse_args(argv)
    types = build()
    outputs = {OUT: render(types), ITEMS_OUT: render(build_items(types))}
    if args.check:
        # newlines normalised: a checkout made before .gitattributes, or
        # with autocrlf, may hold CRLF, and that is not staleness
        def current(path):
            return path.read_text(encoding="utf-8").replace("\r\n", "\n") \
                if path.exists() else ""
        stale = [path for path, text in outputs.items() if current(path) != text]
        for path in stale:
            print(f"{path.relative_to(ROOT)} is stale: run "
                  "python scripts/build_caltrans_dictionary.py", file=sys.stderr)
        return 1 if stale else 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for path, text in outputs.items():
        path.write_bytes(text.encode("utf-8"))
        print(f"{path.relative_to(ROOT)}: {len(json.loads(text)['Classes'])} classes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
