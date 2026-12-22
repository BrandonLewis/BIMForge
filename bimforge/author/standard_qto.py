"""Which set each quantity is written in (roadmap M.17).

Every element's quantities go in buildingSMART's standard quantity set for
the class it is WRITTEN as (ifcopenshell's quantity templates name it),
under the standard names, where the standard meaning is what BIMForge
measured; everything else goes in BIMForge_BaseQuantities. Each quantity is
stated in one of the two, never both, with the value and unit
emit_ifc.base_quantities computed. What goes where is decided by ROWS, a
reviewed table, not by matching names: a name goes in only when its
template definition is what BIMForge's value is. test_standard_qto holds
ROWS to the templates on IFC4X3 and IFC4.

Left out on purpose, so in BIMForge_BaseQuantities:
- Width and Height: the standard sets mean a prismatic element's thickness
  and nominal height; BIMForge's Width is the footprint's mean width
  (L x W = GrossArea) and its Height volume-equivalent (V / GrossArea).
- A slab's Length and Depth: the template gives them for a rectangular
  slab only.
- OuterSurfaceArea: defined without the end caps; surface_sf is not.
- A column's and a member's Length: BIMForge's is the footprint's long
  side (a post's or a column's plan dimension), not the member's length.
- Qto_BuildingElementProxyQuantities: it holds only Net quantities.

A family that knows a standard value (a course's Thickness, a prismatic
wall's thickness) gives it through Element.standard_qto, and `place` puts
it in the standard set with the rest. One code path, `write_set`, writes
every set, for emit_ifc and dxf2bim alike.

The old generic sets (Qto_BaseQuantities; dxf2bim's
Qto_TakeoffBaseQuantities) were written beside the new ones through the
overlap release, 0.1.135, and are not written from 0.1.136; the readers
still read them, last, in an older file. Where each of their quantities is
stated now ships as bimforge/bim/contract/qto_moves.json, generated from
this table, and is printed for readers in docs/qto-moves.md:

    python -m bimforge.author.standard_qto          # write both
    python -m bimforge.author.standard_qto --check  # both are current
    python -m bimforge.author.standard_qto --table  # the release notes' table
"""
from __future__ import annotations

import json
import math
import sys
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

#: classes whose declared length_ft runs up out of a plan footprint, so the
#: footprint is not Length x Width (emit_ifc.base_quantities), and Length x
#: Width x Height is not the volume (ifc_takeoff.element_entry)
UPRIGHT_CLASSES = frozenset({"IfcPile", "IfcColumn"})
#: BIMForge's own set: every quantity the class's standard set does not take
BIMFORGE_SET = "BIMForge_BaseQuantities"
#: the old generic sets: written through 0.1.135, not from 0.1.136;
#: read (last) in an older file, and mapped by qto_moves.json
LEGACY_SET = "Qto_BaseQuantities"
LEGACY_TAKEOFF_SET = "Qto_TakeoffBaseQuantities"
LEGACY_SETS = (LEGACY_SET, LEGACY_TAKEOFF_SET)
#: the template set every class is offered: a check on the body, no takeoff
BODY_SET = "Qto_BodyGeometryValidation"
#: the template schemas, by ifcopenshell.util.pset's names
SCHEMAS = ("IFC4X3", "IFC4")
_WRAPPER = {"IFC4X3": "IFC4X3_ADD2", "IFC4": "IFC4"}

_SWEPT = {"Length": "Length", "CrossSectionArea": "CrossSectionArea",
          "GrossVolume": "GrossVolume", "GrossWeight": "GrossWeight"}
_UPRIGHT = {"CrossSectionArea": "CrossSectionArea",
            "GrossVolume": "GrossVolume", "GrossWeight": "GrossWeight"}

#: standard set -> {BIMForge quantity name: the standard name it is written
#: under}. GrossFootPrintArea is IFC4X3's spelling; SPELLING has IFC4's.
#: The course and earthworks rows take the measured Length; the rest of
#: those sets is what the road corridor gives (Element.standard_qto).
ROWS = {
    "Qto_WallBaseQuantities": {"Length": "Length",
                               "GrossArea": "GrossFootPrintArea",
                               "GrossVolume": "GrossVolume",
                               "GrossWeight": "GrossWeight"},
    "Qto_FootingBaseQuantities": dict(_SWEPT),
    "Qto_SlabBaseQuantities": {"GrossArea": "GrossArea",
                               "Perimeter": "Perimeter",
                               "GrossVolume": "GrossVolume",
                               "GrossWeight": "GrossWeight"},
    "Qto_BeamBaseQuantities": dict(_SWEPT),
    "Qto_ColumnBaseQuantities": dict(_UPRIGHT),
    "Qto_MemberBaseQuantities": dict(_UPRIGHT),
    "Qto_PileBaseQuantities": dict(_SWEPT),
    "Qto_PlateBaseQuantities": {"GrossVolume": "GrossVolume",
                                "GrossWeight": "GrossWeight"},
    "Qto_PipeSegmentBaseQuantities": {"Length": "Length",
                                      "GrossWeight": "GrossWeight"},
    "Qto_CoveringBaseQuantities": {"GrossArea": "GrossArea"},
    "Qto_ReinforcingElementBaseQuantities": {"Count": "Count",
                                             "Length": "Length",
                                             "GrossWeight": "Weight"},
    "Qto_RailingBaseQuantities": {"Length": "Length"},
    "Qto_CourseBaseQuantities": {"Length": "Length"},
    "Qto_EarthworksCutBaseQuantities": {"Length": "Length"},
    "Qto_EarthworksFillBaseQuantities": {"Length": "Length"},
}

#: a standard name each schema spells its own way
SPELLING = {"IFC4": {"GrossFootPrintArea": "GrossFootprintArea"}}

#: every name emit_ifc.base_quantities writes, with its entity
BIMFORGE_NAMES = {
    "Count": "IfcQuantityCount", "GrossVolume": "IfcQuantityVolume",
    "GrossArea": "IfcQuantityArea", "Perimeter": "IfcQuantityLength",
    "Height": "IfcQuantityLength", "Length": "IfcQuantityLength",
    "Width": "IfcQuantityLength", "CrossSectionArea": "IfcQuantityArea",
    "OuterSurfaceArea": "IfcQuantityArea", "GrossWeight": "IfcQuantityWeight",
}

#: every class build and dxf2bim write quantities on; test_conformance
#: fails on an output element of a class not here. IfcWallStandardCase is
#: a dxf2bim layer's class (IFC4's; IFC4X3 declares it deprecated).
WRITTEN_CLASSES = (
    "IfcBeam", "IfcBearing", "IfcBuildingElementProxy", "IfcColumn",
    "IfcCourse", "IfcCovering", "IfcDiscreteAccessory", "IfcEarthworksCut",
    "IfcEarthworksElement", "IfcEarthworksFill", "IfcElementAssembly",
    "IfcFooting", "IfcGeographicElement", "IfcMechanicalFastener",
    "IfcMember", "IfcPile", "IfcPipeSegment", "IfcPlate", "IfcRailing",
    "IfcReinforcingBar", "IfcSlab", "IfcWall", "IfcWallStandardCase",
)

#: Element.standard_qto measure -> its IfcQuantity entity
MEASURES = {"length": "IfcQuantityLength", "area": "IfcQuantityArea",
            "volume": "IfcQuantityVolume", "count": "IfcQuantityCount",
            "weight": "IfcQuantityWeight"}
LB_TO_KG = 0.45359237

VALUE_ATTR = {"IfcQuantityArea": "AreaValue",
              "IfcQuantityLength": "LengthValue",
              "IfcQuantityVolume": "VolumeValue",
              "IfcQuantityCount": "CountValue",
              "IfcQuantityWeight": "WeightValue"}
_TEMPLATE_ENTITY = {"Q_LENGTH": "IfcQuantityLength", "Q_AREA": "IfcQuantityArea",
                    "Q_VOLUME": "IfcQuantityVolume", "Q_COUNT": "IfcQuantityCount",
                    "Q_WEIGHT": "IfcQuantityWeight", "Q_TIME": "IfcQuantityTime"}

#: how far a family's value may stray from the one the build measured,
#: relative to the larger of the two; AGREE_FLOOR, in the file's units, is
#: the least it may stray (so a build's 0 agrees with a family's rounding
#: residue)
AGREE = 1e-6
AGREE_FLOOR = 1e-12

#: the shipped moves file; main() writes it into the source tree, for
#: development (an installed package reads it, never writes it)
MOVES_PATH = Path(__file__).resolve().parents[1] / "bim" / "contract" / "qto_moves.json"
#: the moves file printed for readers, in a source checkout's docs/
MOVES_DOC_PATH = Path(__file__).resolve().parents[2] / "docs" / "qto-moves.md"
MOVES_FORMAT = "bimforge-qto-moves/1"


def schema_key(schema: str | None) -> str | None:
    """'IFC4X3' for any IFC4X3 schema, 'IFC4' for IFC4, else None."""
    s = (schema or "").upper()
    if s.startswith("IFC4X3"):
        return "IFC4X3"
    return "IFC4" if s == "IFC4" else None


@lru_cache(maxsize=None)
def _template(key: str):
    import ifcopenshell.util.pset
    return ifcopenshell.util.pset.get_template(key)


def schema_has(schema: str, ifc_class: str) -> bool:
    """Whether the schema declares the class."""
    import ifcopenshell.ifcopenshell_wrapper as wrapper
    key = schema_key(schema)
    if key is None:
        return False
    try:
        wrapper.schema_by_name(_WRAPPER[key]).declaration_by_name(ifc_class)
        return True
    except RuntimeError:
        return False


@lru_cache(maxsize=None)
def template_quantities(schema: str, set_name: str) -> Mapping | None:
    """{quantity name: IfcQuantity entity} the set's template defines on
    the schema, in the template's order, read-only (it is cached); None
    when it has no such set."""
    key = schema_key(schema)
    if key is None:
        return None
    d = _template(key).get_by_name(set_name)
    if d is None:
        return None
    return MappingProxyType({p.Name: _TEMPLATE_ENTITY.get(p.TemplateType)
                             for p in d.HasPropertyTemplates or ()})


@lru_cache(maxsize=None)
def standard_set(schema: str, ifc_class: str) -> str | None:
    """The standard set the templates apply to `ifc_class` on the schema
    and the table has a row for, or None (no such set, or one the table
    leaves out, such as the proxy's)."""
    key = schema_key(schema)
    if key is None or not schema_has(key, ifc_class):
        return None
    names = _template(key).get_applicable_names(ifc_class, qto_only=True)
    ours = sorted(n for n in names if n in ROWS and n != BODY_SET)
    if len(ours) > 1:
        raise RuntimeError(f"{ifc_class} on {key}: the table has rows for "
                           f"{ours}; one class takes one standard set")
    return ours[0] if ours else None


def row(schema: str, set_name: str) -> dict:
    """{BIMForge name: standard name} of `set_name`, spelled for the schema."""
    spell = SPELLING.get(schema_key(schema), {})
    return {ours: spell.get(std, std)
            for ours, std in ROWS.get(set_name, {}).items()}


def _finite(label: str, what: str, value) -> float:
    """`value` as a finite float, else a ValueError naming the element (a
    bool or a numeric string is not a number)."""
    ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    v = float(value) if ok else math.nan
    if not math.isfinite(v):
        raise ValueError(f"{label}: {what} is {value!r}, not a finite number")
    return v


def _family_value(label: str, set_name: str, name: str, spec,
                  ft_to_m: float):
    """(entity, measure, SI value, formula) of one Element.standard_qto
    entry: (measure, value) or (measure, value, formula), the value in the
    feet domain (a weight in lb)."""
    if not isinstance(spec, (tuple, list)) or not 2 <= len(spec) <= 3:
        raise ValueError(f"{label}: standard quantity {set_name}.{name} is "
                         f"{spec!r}, not (measure, value[, formula])")
    measure = spec[0]
    if measure not in MEASURES:
        raise ValueError(f"{label}: standard quantity {set_name}.{name}: "
                         f"measure {measure!r} is not one of "
                         f"{sorted(MEASURES)}")
    factor = {"length": ft_to_m, "area": ft_to_m ** 2,
              "volume": ft_to_m ** 3, "count": 1.0,
              "weight": LB_TO_KG}[measure]
    value = _finite(label, f"standard quantity {set_name}.{name}", spec[1])
    formula = spec[2] if len(spec) > 2 else None
    if formula is not None and not isinstance(formula, str):
        raise ValueError(f"{label}: standard quantity {set_name}.{name}: "
                         f"formula {formula!r} is not a string")
    return MEASURES[measure], measure, value * factor, formula


def place(schema: str, ifc_class: str, computed, family=None, *,
          ft_to_m: float = 1.0, volume_formula: str | None = None,
          label: str = "element") -> dict:
    """{set name: [(entity, name, SI value, formula)]} for one element
    written as `ifc_class` on `schema`: its standard set first (in the
    template's order), then BIMForge_BaseQuantities; an empty set is left
    out. `computed` is base_quantities' [(entity, name, SI value)];
    `family` an Element.standard_qto (feet domain) for the class written;
    `volume_formula` the M.3 Formula of GrossVolume, wherever it lands.

    A family set the class does not take, a name its template does not
    define, a measure of the wrong kind, a malformed entry, a value (family
    or computed) that is not a finite number, or a value the build measured
    differently (beyond AGREE) raises ValueError, naming `label`. Where the
    family and the build give one standard name, the build's value is
    written with its formula, else the family's."""
    key = schema_key(schema)
    std = standard_set(schema, ifc_class)
    tpl = template_quantities(schema, std) if std else {}
    to_std = row(schema, std) if std else {}
    standard: dict = {}
    own: list = []
    for ent, name, value in computed:
        value = _finite(label, f"computed {name}", value)
        formula = volume_formula if name == "GrossVolume" else None
        if name in to_std:
            standard[to_std[name]] = [ent, value, formula]
        else:
            own.append((ent, name, value, formula))
    for set_name, values in (family or {}).items():
        if not values:
            continue                    # a set needs at least one quantity
        if set_name != std:
            raise ValueError(f"{label}: standard_qto names {set_name}, but "
                             f"the standard quantity set of {ifc_class} on "
                             f"{key} is {std or 'none'}")
        for name, spec in values.items():
            ent, measure, v, formula = _family_value(label, set_name, name,
                                                     spec, ft_to_m)
            if name not in tpl:
                raise ValueError(f"{label}: {set_name} has no quantity "
                                 f"{name!r} (its template names "
                                 f"{', '.join(tpl)})")
            if tpl[name] != ent:
                raise ValueError(f"{label}: {set_name}.{name} is an "
                                 f"{tpl[name]}, not a {measure} measure")
            if name in standard:
                have = standard[name]
                if abs(have[1] - v) > max(
                        AGREE * max(abs(have[1]), abs(v)), AGREE_FLOOR):
                    raise ValueError(
                        f"{label}: standard_qto gives {set_name}.{name} as "
                        f"{spec[1]!r} ({v:.9g} in the file's units), but the "
                        f"build measured {have[1]:.9g}")
                have[2] = have[2] or formula
            else:
                standard[name] = [ent, v, formula]
    out: dict = {}
    rows = [(standard[n][0], n, standard[n][1], standard[n][2])
            for n in tpl if n in standard]
    if rows:
        out[std] = rows
    if own:
        out[BIMFORGE_SET] = own
    return out


def write_set(f, product, name: str, rows):
    """One IfcElementQuantity `name` on `product` holding `rows` [(entity,
    name, SI value, formula)], MethodOfMeasurement BaseQuantities (as
    pset.add_qto writes it), a count as an integer (IFC4X3's IfcCountMeasure
    is one; a count that is not whole raises ValueError, as does an empty
    `rows`: Quantities is SET [1:?]). Returns the set."""
    import ifcopenshell.api.pset
    rows = list(rows)
    if not rows:
        raise ValueError(f"{name}: a quantity set needs at least one "
                         f"quantity")
    for ent, qname, value, _formula in rows:
        if ent == "IfcQuantityCount" and not float(value).is_integer():
            raise ValueError(f"{name}.{qname}: a count of {value!r} is not "
                             f"a whole number")
    qto = ifcopenshell.api.pset.add_qto(f, product=product, name=name)
    quantities = []
    for ent, qname, value, formula in rows:
        q = f.create_entity(ent, Name=qname)
        setattr(q, VALUE_ATTR[ent], int(value)
                if ent == "IfcQuantityCount" else float(value))
        if formula:
            q.Formula = formula
        quantities.append(q)
    qto.Quantities = tuple(quantities)
    return qto


def moves() -> dict:
    """Where each quantity of the old generic sets is stated now: per
    schema and written class, {'Qto_BaseQuantities.X': 'Set.Name'} and the
    same for Qto_TakeoffBaseQuantities, for every name BIMForge writes. The
    shipped bimforge/bim/contract/qto_moves.json is this."""
    out = {}
    for key in SCHEMAS:
        by_class = {}
        for cls in WRITTEN_CLASSES:
            if not schema_has(key, cls):
                continue
            pairs = {}
            for name, ent in BIMFORGE_NAMES.items():
                placed = place(key, cls, [(ent, name, 1.0)])
                if len(placed) != 1 or len(next(iter(placed.values()))) != 1:
                    raise RuntimeError(f"{key} {cls}: place put {name} in "
                                       f"{placed!r}, not in one set")
                ((set_name, ((_e, new, _v, _f),)),) = placed.items()
                for old in LEGACY_SETS:
                    pairs[f"{old}.{name}"] = f"{set_name}.{new}"
            by_class[cls] = pairs
        out[key] = by_class
    return {"format": MOVES_FORMAT,
            "generated_by": "python -m bimforge.author.standard_qto",
            "moves": out}


@lru_cache(maxsize=None)
def _shipped() -> dict:
    from importlib.resources import files
    return json.loads((files("bimforge.bim") / "contract" / "qto_moves.json")
                      .read_text("utf-8"))


def moved(schema: str, ifc_class: str, old: str) -> str | None:
    """Where `old` ('Qto_BaseQuantities.Height') on an element written as
    `ifc_class` is stated now ('BIMForge_BaseQuantities.Height'), by the
    shipped moves file; None for a name, class or schema it does not cover."""
    return (_shipped()["moves"].get(schema_key(schema) or "", {})
            .get(ifc_class, {}).get(old))


def moves_json() -> str:
    """The moves file's text, as main() writes it."""
    return json.dumps(moves(), indent=1, sort_keys=True) + "\n"


def moves_table() -> str:
    """The moves as the release notes print them: per class, what goes to
    its standard set (IFC4X3, and IFC4 where it differs); the rest goes to
    BIMForge_BaseQuantities under its own name."""
    data = moves()["moves"]

    def into(key: str, cls: str) -> str | None:
        pairs = data.get(key, {}).get(cls)
        if pairs is None:
            return None
        got = sorted({(old.split(".", 1)[1], new) for old, new in pairs.items()
                      if not new.startswith(BIMFORGE_SET + ".")})
        if not got:
            return "none"
        set_name = got[0][1].split(".", 1)[0]
        names = [o if n.split(".", 1)[1] == o else
                 f"{o} as {n.split('.', 1)[1]}" for o, n in got]
        return f"`{set_name}`: " + ", ".join(names)

    lines = ["| Class | To its standard set (IFC4X3) | IFC4 |",
             "|---|---|---|"]
    for cls in WRITTEN_CLASSES:
        x3, i4 = into("IFC4X3", cls), into("IFC4", cls)
        if i4 is None:
            i4 = "not in IFC4: written as IfcBuildingElementProxy"
        elif i4 == x3:
            i4 = "the same"
        lines.append(f"| {cls} | {x3} | {i4} |")
    lines += ["", "Every other quantity of `Qto_BaseQuantities` and "
              "`Qto_TakeoffBaseQuantities` goes to `BIMForge_BaseQuantities` "
              "under its own name."]
    return "\n".join(lines)


def moves_doc(data: dict | None = None) -> str:
    """docs/qto-moves.md: the moves file (`data`, the shipped one by
    default) as a table per class, each old name with where it is stated
    on IFC4X3 and on IFC4. Both old sets move alike, so a row is a name."""
    data = (data or _shipped())["moves"]
    lines = [
        "# Where the old quantity sets' quantities are now (M.17)",
        "",
        "Generated from `bimforge/bim/contract/qto_moves.json` by "
        "`python -m bimforge.author.standard_qto`; "
        "`python -m bimforge.author.standard_qto --check` and a test hold "
        "it current. Do not edit by hand.",
        "",
        f"BIMForge's build wrote `{LEGACY_SET}`, and `dxf2bim` "
        f"`{LEGACY_TAKEOFF_SET}`, through 0.1.135; neither is written from "
        "0.1.136. Each element's quantities are in the standard "
        "quantity set of the class it is written as, or in "
        f"`{BIMFORGE_SET}`, each stated once. A row gives, for a quantity "
        "of either old set on an element of the class, the set and name "
        "it is stated under now. A reader that keeps records keyed by "
        "GlobalId, set and name outside the file moves each by this table, "
        "as `carry_forward` does, and reads an older file's old set last. "
        "A class not in IFC4 is written there as IfcBuildingElementProxy.",
    ]
    for cls in WRITTEN_CLASSES:
        x3 = data.get("IFC4X3", {}).get(cls)
        i4 = data.get("IFC4", {}).get(cls)
        lines += ["", f"## {cls}", "",
                  "| Old name | IFC4X3 | IFC4 |", "|---|---|---|"]
        for name in sorted(BIMFORGE_NAMES):
            cells = []
            for pairs in (x3, i4):
                new = {(pairs or {}).get(f"{old}.{name}")
                       for old in LEGACY_SETS} - {None}
                if len(new) > 1:
                    raise RuntimeError(f"{cls} {name}: the old sets move "
                                       f"apart ({sorted(new)})")
                cells.append(f"`{new.pop()}`" if new else
                             "not in IFC4: see IfcBuildingElementProxy")
            lines.append(f"| {name} | {cells[0]} | {cells[1]} |")
    return "\n".join(lines) + "\n"


def _stale() -> list[str]:
    """The generated files that are not what main() would write."""
    stale = []
    if MOVES_PATH.read_text("utf-8") != moves_json():
        stale.append(str(MOVES_PATH))
    if (not MOVES_DOC_PATH.is_file() or MOVES_DOC_PATH.read_text("utf-8")
            .replace("\r\n", "\n") != moves_doc(moves())):
        stale.append(str(MOVES_DOC_PATH))
    return stale


def main(argv=None) -> int:
    """Write the moves file (MOVES_PATH) and its doc (MOVES_DOC_PATH),
    check that both are current (--check), or print the release notes'
    table (--table)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv == ["--table"]:
        print(moves_table())
        return 0
    if argv == ["--check"]:
        stale = _stale()
        for p in stale:
            print(f"{p} is stale: run python -m bimforge.author.standard_qto",
                  file=sys.stderr)
        return 1 if stale else 0
    if argv:
        print("usage: python -m bimforge.author.standard_qto "
              "[--check | --table]", file=sys.stderr)
        return 2
    MOVES_PATH.write_text(moves_json(), encoding="utf-8", newline="\n")
    print(f"wrote {MOVES_PATH.name}")
    MOVES_DOC_PATH.write_text(moves_doc(moves()), encoding="utf-8")
    print(f"wrote {MOVES_DOC_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
