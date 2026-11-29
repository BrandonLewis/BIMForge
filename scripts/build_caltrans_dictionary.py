#!/usr/bin/env python3
"""Build the Caltrans 2025 dictionary (bSDD import format) from its sources.

The classes are written by series, as the sheets were read, in
`data/caltrans-2025/classes/<series>.yaml`, and the properties they use once,
in `data/caltrans-2025/classes/properties.yaml`. This script joins them with
the inventory (sheet titles, specification sections) and writes
`bimforge/caltrans/dictionary/caltrans-2025.bsdd.json`.

    python scripts/build_caltrans_dictionary.py           # write the dictionary
    python scripts/build_caltrans_dictionary.py --check   # exit 1 if it is stale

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

ORGANIZATION = "bimforge"
CODE = "caltrans-2025"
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


def class_uri(code: str) -> str:
    return (f"https://identifier.buildingsmart.org/uri/{ORGANIZATION}/{CODE}/"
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


def render(doc: dict) -> str:
    """The file's text, LF as git stores it (.gitattributes keeps it LF)."""
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="exit 1 if the dictionary differs from its sources")
    args = ap.parse_args(argv)
    text = render(build())
    if args.check:
        # newlines normalised: a checkout made before .gitattributes, or
        # with autocrlf, may hold CRLF, and that is not staleness
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current.replace("\r\n", "\n") != text:
            print(f"{OUT.relative_to(ROOT)} is stale: run "
                  "python scripts/build_caltrans_dictionary.py", file=sys.stderr)
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(text.encode("utf-8"))
    print(f"{OUT.relative_to(ROOT)}: {len(json.loads(text)['Classes'])} classes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
