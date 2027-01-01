"""IFC -> CanonicalTakeoff: group elements by cost code, sum pay quantities.

Reads ANY IFC conforming to the takeoff contract (classification references
keyed by pay code + Qto quantities in the file's DECLARED units, scaled to
SI here per issue #109 — the full contract, with the recognized quantity
names and a producer checklist, is documented in
docs/ifc-takeoff-contract.md; `bimforge.bim.dxf2bim` is one
producer, not the only one), groups elements by their classification code,
sums the chosen pay quantity, converts SI -> the commercial pay unit, and
emits the open CanonicalTakeoff shape
(`estimating_tools.takeoff.model.CanonicalTakeoff`):

    {organization_id, project_ref, rows: [...]}

A quantity row is:
    {description, kind: "quantity", quantity, unit, item_number?, cost_code?, schedule?,
     elements: [...]}

`elements` is the per-element breakdown behind the summed quantity — one entry
per IFC element with a section_type derived from the IFC class/predefined type
(and the source layer name dxf2bim embeds in the element name, for wing walls)
plus length/width/height in FEET recovered from the Qto quantities (null where
not derivable). It feeds the estimate-structures push plan
(`estimating_tools.takeoff.push`), where each element becomes a structure
section.

Pay quantity & unit per cost code come from an optional takeoff map (see
`bimforge/bim/examples/takeoff_map.example.yaml`). Without one, each
code falls back to its natural SI measure (count->EA, volume->M3, area->M2,
linear->M). The map is where you assign commercial pay units
(CY / SF / SY / LF / EA), item numbers, and schedules.
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict
from typing import Optional

import ifcopenshell
import ifcopenshell.util.element as ue
import ifcopenshell.util.unit as unit_util

from bimforge.author.standard_qto import BIMFORGE_SET, BODY_SET, LEGACY_SETS

# ----------------------------------------------------------------------------
# Measure -> physical dimension, and SI -> pay-unit conversion
# ----------------------------------------------------------------------------
MEASURE_DIM = {
    "GrossArea": "area", "NetArea": "area", "OuterSurfaceArea": "area",
    "GrossVolume": "volume", "NetVolume": "volume",
    "Length": "length", "Perimeter": "length", "Width": "length", "Height": "length",
    "Count": "count",
    # standard-set names (M.17) the takeoff could not read before: a
    # course's Thickness, an earthwork's Depth and its in-place, compacted
    # and loose volumes, and a wall's footprint (BIMForge's GrossArea)
    "Depth": "length", "Thickness": "length",
    "UndisturbedVolume": "volume", "CompactedVolume": "volume",
    "LooseVolume": "volume",
    "GrossFootPrintArea": "area", "GrossFootprintArea": "area",
    # formed contact area (G.8): BIMForge_BaseQuantities, form and strip
    # items pay by it
    "FormworkArea": "area",
    # weight-paid metal (issue #108): rebar and fabricated steel pay by
    # LB/CWT/TON off IfcQuantityWeight. Deliberately NOT in pick_measure's
    # natural-preference order — weight is opt-in via a declared measure.
    # Plain "Weight" is Qto_ReinforcingElementBaseQuantities' name for it
    # (the naming exception; plates/beams use Gross/NetWeight).
    "GrossWeight": "mass", "NetWeight": "mass", "Weight": "mass",
}

# A declared measure reads these Qto names too, in order, when the element
# lacks the one named (#363): emit_ifc writes GrossWeight, the reinforcing
# Qto set names it plain Weight, and a map may say either.
MEASURE_ALIASES = {
    # a wall states BIMForge's GrossArea as its standard footprint (M.17);
    # IFC4X3 and IFC4 spell it differently
    "GrossArea": ("GrossFootPrintArea", "GrossFootprintArea"),
    "Weight": ("GrossWeight", "NetWeight"),
    "GrossWeight": ("Weight",),
    "NetWeight": ("Weight",),
}


#: Measures an element must carry when its code pays by them. A form or strip
#: item read as nothing off an element nobody measured would underpay
#: without a word, and the singular path would fall back to GrossArea.
REQUIRED_MEASURES = frozenset({"FormworkArea"})


def require_measure(el_name: str, code: str, measure: str | None,
                    found: str | None) -> None:
    """Raise when a required measure (REQUIRED_MEASURES) is not on the
    element its code pays by it."""
    if measure in REQUIRED_MEASURES and found != measure:
        raise ValueError(
            f"'{el_name}' (code {code}) pays by {measure} but carries none: "
            f"its family or script supplies form_sf, written as "
            f"{BIMFORGE_SET}.{measure}")


def resolve_measure(qtys: dict[str, float], name: str | None) -> Optional[str]:
    """`name` if the element carries it, else the first alias it does carry."""
    if not name:
        return None
    if name in qtys:
        return name
    for alias in MEASURE_ALIASES.get(name, ()):
        if alias in qtys:
            return alias
    return None


# factor to multiply the SI value (m2 / m3 / m / kg / each) by, per pay unit
CONVERT = {
    "area":   {"M2": 1.0, "SM": 1.0, "SF": 10.76391041671, "SY": 1.19599004630},
    "volume": {"M3": 1.0, "CM": 1.0, "CY": 1.30795061931, "CF": 35.3146667215},
    "length": {"M": 1.0, "LM": 1.0, "LF": 3.28083989501, "FT": 3.28083989501,
               "YD": 1.09361329834},
    "count":  {"EA": 1.0, "EACH": 1.0, "LS": 1.0},
    "mass":   {"KG": 1.0, "LB": 2.20462262185, "LBS": 2.20462262185,
               "CWT": 0.0220462262185,          # US hundredweight, 100 lb
               "TON": 0.00110231131092},        # US short ton, 2000 lb
}

# natural default unit when no map entry exists
DEFAULT_UNIT = {"area": "M2", "volume": "M3", "length": "M", "count": "EA",
                "mass": "KG"}

M_TO_FT = 3.28083989501

# IFC class -> BidSheet.ai concrete_section_type (Structures grid).
# IfcSlab covers the FLOOR (deck) case dxf2bim authors; wing walls are split
# off IfcWall by name below.
_SECTION_TYPE = {
    "IfcSlab": "decks",
    "IfcWall": "walls",
    "IfcFooting": "footing",
    "IfcPile": "pile",
}


def section_type_of(element) -> str:
    """BidSheet.ai section type for an IFC element.

    dxf2bim embeds the source DXF layer in the element name
    (`<layer>-<handle>`; count elements carry the block name), and no separate
    layer attribute survives into the IFC — so wall elements whose name/layer
    suggests a wing wall are matched on the name. Everything else falls back
    to the IFC class mapping, then to the lowercased class name.
    """
    cls = element.is_a()
    if cls == "IfcWall" and "wing" in (element.Name or "").lower():
        return "wing_wall"
    return _SECTION_TYPE.get(cls, cls[3:].lower() if cls.startswith("Ifc") else cls.lower())


def _ft(qtys: dict[str, float], name: str) -> Optional[float]:
    """A Qto length quantity (SI metres) in feet, or None when not derivable."""
    if name not in qtys:
        return None
    return round(qtys[name] * M_TO_FT, 4)


def element_entry(element, qtys: dict[str, float], measure: str | None) -> dict:
    """One CanonicalTakeoff row `elements` entry for an IFC element.

    `measure` is the Qto name the row summed for this element; `value_si` is
    that quantity in SI — the audit compares element-level values in SI, so
    no unit table is needed downstream.
    """
    value_si = qtys.get(measure) if measure else None
    entry = {
        "name": element.Name or f"{element.is_a()}-{element.GlobalId[:6]}",
        "global_id": element.GlobalId,
        "section_type": section_type_of(element),
        "count": int(qtys.get("Count", 1)) or 1,
        "length_ft": _ft(qtys, "Length"),
        "width_ft": _ft(qtys, "Width"),
        "height_ft": _ft(qtys, "Height"),
        "measure": measure,
        "value_si": value_si,
    }
    # A volume element carries its cubic yards directly, so the estimate-
    # structures planner need not recover a full L×W×H box from the Qto — it
    # usually can't (a swept solid records only its GrossVolume + a height).
    # value_si is SI (m³); the CONVERT volume table takes it to CY (issue #210).
    if value_si is not None and MEASURE_DIM.get(measure) == "volume":
        entry["cy"] = round(convert(value_si, "volume", "CY"), 4)
    # what it cites and why (#239), where the estimator reads the takeoff
    from bimforge.bim.contract_documents import element_citations
    cited = element_citations(element)
    if cited:
        entry["citations"] = cited
    return entry


def convert(value: float, dim: str, unit: str) -> float:
    table = CONVERT.get(dim, {})
    if unit.upper() not in table:
        raise ValueError(f"unit '{unit}' is not valid for a {dim} quantity "
                         f"(choices: {sorted(table)})")
    return value * table[unit.upper()]


# ----------------------------------------------------------------------------
# Read IFC
# ----------------------------------------------------------------------------
#: The schemas the takeoff reads: IFC4X3 is the target, IFC4 the fallback.
SUPPORTED_SCHEMAS = ("IFC4X3", "IFC4")


def require_supported_schema(model) -> None:
    """Refuse a model the takeoff cannot read, by name. IFC2X3 keeps a
    classification code in a different attribute and has no infrastructure
    entities; it used to fail with an AttributeError deep in the read."""
    if model.schema not in SUPPORTED_SCHEMAS:
        raise ValueError(
            f"{model.schema} is not supported: the takeoff reads IFC4X3, or "
            f"IFC4 as a fallback. Re-export the model as IFC4X3 or IFC4.")


#: The IfcClassification.Name of the family dictionary's class references
#: (roadmap M.1, `bimforge.author.family_dictionary`): what an element IS,
#: never a pay code, so the pay readers skip it.
FAMILY_CLASSIFICATION = "bimforge families"


def _references(element):
    """(IfcClassificationReference, its system's Name) on the element, in
    association order."""
    for rel in getattr(element, "HasAssociations", []) or []:
        if not rel.is_a("IfcRelAssociatesClassification"):
            continue
        ref = rel.RelatingClassification
        if not (ref and ref.is_a("IfcClassificationReference")):
            continue
        src = ref.ReferencedSource
        system = None
        if src and (src.is_a("IfcClassification")
                    or src.is_a("IfcClassificationReference")):
            system = src.Name
        yield ref, system


def family_class_of(element) -> Optional[dict]:
    """The element's family dictionary class (M.1), {code, name, uri}, or
    None: its reference under FAMILY_CLASSIFICATION."""
    for ref, system in _references(element):
        if system == FAMILY_CLASSIFICATION:
            return {"code": ref.Identification or "", "name": ref.Name or "",
                    "uri": ref.Location or ""}
    return None


def classifications_of(element) -> list[dict]:
    """EVERY {system, code, name} pay classification on the element, in
    association order. IFC permits more than one, and heavy-civil pay
    structures require it — furnish by the foot AND drive by the each off
    one physical pile (issue #106). Truncating to the first silently drops
    pay items. The family class reference (FAMILY_CLASSIFICATION) is not a
    pay code and is left out; `family_class_of` reads it."""
    require_supported_schema(element.file)
    out = []
    for ref, system in _references(element):
        if system == FAMILY_CLASSIFICATION:
            continue
        out.append({"system": system,
                    "code": ref.Identification or "",
                    "name": ref.Name or ""})
    return out


def classification_of(element) -> Optional[dict]:
    """The FIRST classification only — kept for single-code callers; anything
    keying pay items must use classifications_of()."""
    got = classifications_of(element)
    return got[0] if got else None


def _declared(model, unit_type: str) -> bool:
    """Whether the project's unit assignment declares `unit_type`."""
    projects = model.by_type("IfcProject")
    units = projects[0].UnitsInContext if projects else None
    return any(getattr(u, "UnitType", None) == unit_type
               for u in (units.Units if units else []))


def _mass_scale(model) -> float:
    """Native mass -> KILOGRAMS. IFC's SI mass unit is the GRAM (kg is the
    KILO prefix), so ifcopenshell's prefix-based scale is gram-based and
    returns 1 for both "GRAM declared" and "no MASSUNIT at all" — the two
    need opposite handling (grams: ÷1000; undeclared: assume kg). Detect
    the declaration ourselves (issue #108's grams caveat)."""
    if not _declared(model, "MASSUNIT"):
        return 1.0
    return unit_util.calculate_unit_scale(model, "MASSUNIT") / 1000.0


def _unit_scales(model) -> dict[str, float]:
    """Per-dimension multipliers taking the file's NATIVE Qto values to SI
    base (m / m² / m³ / kg). Foreign files commonly declare millimetre
    lengths and gram masses (issue #109) — raw values must never be assumed
    SI.

    Each dimension reads its OWN declared unit: AREAUNIT and VOLUMEUNIT
    are independent of LENGTHUNIT (ifcopenshell's default assignment, like
    a Revit metric export, is mm / m² / m³ — cubing the millimetre would
    read 10 m³ as 1e-8). Only an undeclared area or volume unit falls back
    to the length unit squared or cubed; a missing length unit scales by 1.
    A quantity's own `Unit` overrides all of these (`quantity_scale`).
    """
    s = unit_util.calculate_unit_scale(model)                  # LENGTHUNIT
    area = (unit_util.calculate_unit_scale(model, "AREAUNIT")
            if _declared(model, "AREAUNIT") else s * s)
    volume = (unit_util.calculate_unit_scale(model, "VOLUMEUNIT")
              if _declared(model, "VOLUMEUNIT") else s ** 3)
    return {"length": s, "area": area, "volume": volume,
            "mass": _mass_scale(model), "count": 1.0}


# IfcPhysicalSimpleQuantity subtype -> physical dimension
QUANTITY_DIM = {"IfcQuantityLength": "length", "IfcQuantityArea": "area",
                "IfcQuantityVolume": "volume", "IfcQuantityWeight": "mass",
                "IfcQuantityCount": "count"}


def quantity_scale(quantity, scales: dict, dim: str | None) -> float:
    """The multiplier taking one quantity entity's raw value to SI base.

    A quantity that names its own `Unit` is measured in that unit,
    whatever the project declares; otherwise the project scale for `dim`
    applies (1 for an unknown dimension). Mass is in kilograms, as
    `_mass_scale` (IFC's SI mass unit is the gram)."""
    unit = getattr(quantity, "Unit", None)
    if unit is None:
        return scales.get(dim, 1.0)
    scale = unit_util.get_unit_scale(unit)
    return scale / 1000.0 if dim == "mass" else scale


def quantity_sets(element) -> list:
    """The element's IfcElementQuantity sets: its type's first, then its
    own (which win on a repeated name, as `util.element.get_psets` merges
    them)."""
    sets = []
    own = []
    el_type = ue.get_type(element)
    if el_type is not None:
        sets += [p for p in (getattr(el_type, "HasPropertySets", None) or [])
                 if p.is_a("IfcElementQuantity")]
    for rel in getattr(element, "IsDefinedBy", None) or []:
        if rel.is_a("IfcRelDefinesByProperties") and                 rel.RelatingPropertyDefinition.is_a("IfcElementQuantity"):
            own.append(rel.RelatingPropertyDefinition)
    # The element's own sets stay after its type's; among them the higher
    # set_rank goes later and so wins a repeated name (M.17): the standard
    # set over BIMForge_BaseQuantities over the old generic sets.
    return sets + sorted(own, key=lambda q: set_rank(q.Name))


def set_rank(name: str | None) -> int:
    """Which of an element's quantity sets a repeated name is read from
    (M.17), higher wins: a standard set (2), BIMForge_BaseQuantities or
    any other set (1), the old generic Qto_BaseQuantities and
    Qto_TakeoffBaseQuantities, and Qto_BodyGeometryValidation, a check on
    the body rather than a takeoff (0). In a 0.1.135 file, which states
    both, the values agree; the order says which set `source` names."""
    if name in LEGACY_SETS or name == BODY_SET:
        return 0
    if name != BIMFORGE_SET and (name or "").startswith("Qto_"):
        return 2
    return 1


def takeoff_sets(element) -> list:
    """The quantity sets the takeoff reads: quantity_sets but the body
    check (BODY_SET). validate.measure_issues reads the same ones."""
    return [q for q in quantity_sets(element) if q.Name != BODY_SET]


def summable_value(value) -> bool:
    """Whether a quantity's value is one the takeoff sums: an int or a
    float, not a bool and not None."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def quantity_entities(element, sets=None) -> dict:
    """{quantity name: IfcPhysicalSimpleQuantity} across the takeoff's sets
    (takeoff_sets), later sets winning (the flattening `quantities_of`
    returns). `sets`, a predicate on a set's name, limits which are read."""
    out = {}
    for qto in takeoff_sets(element):
        if sets is not None and not sets(qto.Name):
            continue
        for q in qto.Quantities or []:
            if q.is_a("IfcPhysicalSimpleQuantity"):
                out[q.Name] = q
    return out


def states_new_sets(model) -> bool:
    """Whether the file states its quantities in the new sets (M.17): some
    element carries a set other than the old generic two, and every
    quantity of every element's old set is also in its other sets, under
    its own name or an alias (a wall's GrossArea as GrossFootPrintArea).
    False for a file from before M.17, and for one whose standard sets
    hold only part of its quantities (a 0.1.132-0.1.134 road corridor)."""
    return new_sets_state(model)[0]


def new_sets_state(model) -> tuple:
    """(states_new_sets(model), the element that defeats it): the first
    element whose old set holds a quantity none of its other sets states
    (in a file from before M.17, its first element with an old set), or
    None when the file states the new sets or no element has a quantity."""
    any_new = False
    for el in model.by_type("IfcElement"):
        old, new = set(), set()
        for qto in takeoff_sets(el):
            names = {q.Name for q in qto.Quantities or ()
                     if q.is_a("IfcPhysicalSimpleQuantity")}
            (old if qto.Name in LEGACY_SETS else new).update(names)
        any_new = any_new or bool(new)
        present = dict.fromkeys(new, 0.0)
        if any(resolve_measure(present, n) is None for n in old):
            return False, el
    return any_new, None


def quantities_of(element, scales: dict | None = None) -> dict[str, float]:
    """Flatten all Qto sets into {quantity_name: value}.

    Pass the model's `_unit_scales()` dict as `scales` to get SI base
    values: each quantity is scaled by its own `Unit` when it names one,
    else by the project unit of its dimension (MEASURE_DIM by name, else
    the quantity entity's class); a quantity of unknown dimension passes
    through raw. With `scales=None` (the default) values come back
    NATIVE/unscaled — for callers (estimate5d) that convert per quantity
    with `quantity_scale` themselves."""
    flat: dict[str, float] = {}
    for name, q in quantity_entities(element).items():
        v = q[3]                       # the simple quantity's value slot
        if not summable_value(v):
            continue
        if scales is None:
            flat[name] = float(v)
            continue
        dim = MEASURE_DIM.get(name) or QUANTITY_DIM.get(q.is_a())
        flat[name] = float(v) * quantity_scale(q, scales, dim)
    return flat


def ifc_leg(ifc_path: str) -> dict:
    """The audit's IFC leg: {GlobalId: {name, ifc_class, qtys}} for every
    IfcElement, qtys in SI (the same quantities_of + unit scaling the
    takeoff itself sums — audit and takeoff read the model identically by
    construction)."""
    model = ifcopenshell.open(ifc_path)
    require_supported_schema(model)
    scales = _unit_scales(model)
    return {el.GlobalId: {
                "name": el.Name or f"{el.is_a()}-{el.GlobalId[:6]}",
                "ifc_class": el.is_a(),
                "qtys": quantities_of(el, scales)}
            for el in model.by_type("IfcElement")}


# ----------------------------------------------------------------------------
# Build the CanonicalTakeoff
# ----------------------------------------------------------------------------
def pick_measure(qtys: dict[str, float], preferred: Optional[str]) -> Optional[str]:
    found = resolve_measure(qtys, preferred)
    if found is not None:
        return found
    # natural preference order: count, then volume, then area, then length
    for name in ("Count", "GrossVolume", "NetVolume", "GrossArea", "NetArea",
                 "Length"):
        if name in qtys:
            return name
    return None


def _check_count_as(code: str, entry: dict, where: str = "") -> None:
    """`count_as:` (#366) must be a number — the quantity a Count row
    reports in place of its element count (a lump sum, a pay count that
    differs from the modelled one)."""
    if "count_as" not in entry:
        return
    v = entry["count_as"]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"code {code}{where}: count_as must be a number, "
                         f"got {v!r}")


def count_quantity(entry: dict, unit: str, counted: float) -> float:
    """The quantity a Count row reports (#366): `count_as` when the map
    sets one, else 1 for a lump-sum (`LS`) unit, else the element count."""
    if entry.get("count_as") is not None:
        return float(entry["count_as"])
    if str(unit).upper() == "LS":
        return 1.0
    return counted


def measure_entries(code: str, cfg: dict):
    """The code's explicit `measures:` entries, or None for the singular path.

    Explicit entries are validated up front (fail loud, before any element
    is read): a non-empty list of dicts, each naming a known measure.
    """
    if "measures" not in cfg:
        return None
    if "measure" in cfg:
        raise ValueError(f"code {code}: use either 'measure' or 'measures', "
                         f"not both")
    entries = cfg["measures"]
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"code {code}: 'measures' must be a non-empty list")
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or not entry.get("measure"):
            raise ValueError(f"code {code}: measures[{i}] must set 'measure'")
        if entry["measure"] not in MEASURE_DIM:
            raise ValueError(f"code {code}: unknown measure "
                             f"'{entry['measure']}' (choices: {sorted(MEASURE_DIM)})")
        _check_count_as(code, entry, f": measures[{i}]")
    return entries


def normalize_map(tmap: dict):
    """Validate the takeoff map and return (codes_cfg, defaults, entries_by_code).

    Shared by build_takeoff and estimate5d — the two consumers of the map
    must accept and reject exactly the same files. entries_by_code maps each
    code to its explicit `measures:` list, or None on the singular path.
    Raises ValueError on: non-mapping codes/entries, unknown singular
    measure, and everything measure_entries rejects.
    """
    codes_cfg = tmap.get("codes", {}) or {}
    if not isinstance(codes_cfg, dict):
        raise ValueError(f"takeoff map: 'codes' must be a mapping of code -> "
                         f"config, got {type(codes_cfg).__name__}")
    for code, cfg in codes_cfg.items():
        if cfg is not None and not isinstance(cfg, dict):
            raise ValueError(f"code {code}: map entry must be a mapping "
                             f"(measure/unit/item_number/...), got "
                             f"{type(cfg).__name__}")
        # the singular path must fail as loudly as measure_entries does for
        # the plural one — never a bare KeyError or a silent natural-measure
        # fallback on a typo'd measure (issue #108)
        m = (cfg or {}).get("measure")
        if m is not None and m not in MEASURE_DIM:
            raise ValueError(f"code {code}: unknown measure {m!r} "
                             f"(choices: {sorted(MEASURE_DIM)})")
        _check_count_as(code, cfg or {})
    defaults = tmap.get("defaults", {}) or {}
    entries_by_code = {code: measure_entries(code, cfg or {})
                       for code, cfg in codes_cfg.items()}
    return codes_cfg, defaults, entries_by_code


def build_takeoff(ifc_path: str, tmap: dict) -> tuple[dict, list[str]]:
    """Return (CanonicalTakeoff dict, review warnings).

    The dict is the exact shape `CanonicalTakeoff.from_json` loads:
    `organization_id` (the BidSheet.ai org id — an integer; 0 when the map
    doesn't set one), optional `project_ref`, and quantity `rows`.

    A map code with `measures:` (plural) emits one row per entry — the same
    elements pay multiple bid items (e.g. CISS piling furnished by Length
    and driven by Count). Explicit entries are strict: only the named
    measure is summed, and an element lacking it is warned and skipped from
    that row only. The singular `measure:` path keeps its natural-preference
    fallback (`pick_measure`) unchanged.
    """
    return _build_takeoff(ifcopenshell.open(ifc_path), tmap)


def _build_takeoff(model, tmap: dict) -> tuple[dict, list[str]]:
    require_supported_schema(model)
    scales = _unit_scales(model)
    codes_cfg, defaults, entries_by_code = normalize_map(tmap)

    # accumulate per (code, entry index) -> running total in SI + metadata
    # (index 0 is the only entry on the singular path)
    acc: dict[tuple, dict] = defaultdict(lambda: {
        "si_total": 0.0, "dim": None, "description": "", "system": None,
        "measure": None, "n": 0, "elements": []})
    warnings: list[str] = []
    unclassified = 0

    # issue #106 addendum: downstream layers (estimate-spec apply, the audit,
    # BM push) key rows on (schedule, item_number). Two codes sharing one
    # under DIFFERENT measures/units collide there (2 EA + 416.75 LBS ->
    # 418.75 EA in the reporter's consumer); same measure+unit is a
    # legitimate rollup and stays silent.
    by_item: dict[tuple, list] = defaultdict(list)
    for code, cfg in codes_cfg.items():
        cfg = cfg or {}
        ents = entries_by_code.get(code) or [cfg]
        for e in ents:
            item_number = str(e.get("item_number", "") or "")
            if not item_number:
                continue
            sched = e.get("schedule", cfg.get("schedule",
                                              defaults.get("schedule")))
            by_item[(sched, item_number)].append(
                (code, e.get("measure") or cfg.get("measure"),
                 e.get("unit") or cfg.get("unit")))
    for (_sched, item_number), owners in sorted(by_item.items()):
        if len({(m, u) for _, m, u in owners}) > 1:
            codes_str = ", ".join(sorted({c for c, _, _ in owners}))
            warnings.append(f"codes {codes_str} share item_number "
                            f"{item_number} but differ in measure/unit — "
                            f"downstream layers keying on the item number "
                            f"will collide (see issue #106)")

    for el in model.by_type("IfcElement"):
        # EVERY classification participates (issue #106) — furnish-and-drive
        # piling pays two codes off one element, each summing its own
        # measure. Deduped so the same code associated twice counts once.
        clss = []
        seen_codes: set[str] = set()
        for c in classifications_of(el):
            if c["code"] and c["code"] not in seen_codes:
                seen_codes.add(c["code"])
                clss.append(c)
        qtys = quantities_of(el, scales)
        if not clss:
            # a whole that only groups its parts (a handrail run, a barrier
            # run: no quantities, no body) is not an element left out
            if qtys or el.Representation is not None:
                unclassified += 1
            continue
        for cls in clss:
            code = cls["code"]
            cfg = codes_cfg.get(code, {}) or {}
            entries = entries_by_code.get(code)
            if entries is None:
                measure = pick_measure(qtys, cfg.get("measure"))
                require_measure(el.Name, code, cfg.get("measure"), measure)
                if measure is None:
                    warnings.append(f"{el.is_a()} '{el.Name}' (code {code}) "
                                    f"has no usable quantity — skipped")
                    continue
                dim = MEASURE_DIM[measure]
                a = acc[(code, 0)]
                if a["dim"] and a["dim"] != dim:
                    warnings.append(f"code {code}: mixing {a['dim']} and "
                                    f"{dim} measures — check the map")
                a["si_total"] += qtys[measure]
                a["dim"] = dim
                a["measure"] = measure
                a["system"] = cls["system"]
                a["description"] = a["description"] or cls["name"] or code
                a["n"] += 1
                a["elements"].append(element_entry(el, qtys, measure))
                continue
            for i, entry in enumerate(entries):
                measure = resolve_measure(qtys, entry["measure"])
                require_measure(el.Name, code, entry["measure"], measure)
                if measure is None:
                    warnings.append(f"{el.is_a()} '{el.Name}' (code {code}) "
                                    f"lacks {entry['measure']} — skipped from "
                                    f"that row")
                    continue
                a = acc[(code, i)]
                a["si_total"] += qtys[measure]
                a["dim"] = MEASURE_DIM[measure]
                a["measure"] = measure
                a["system"] = cls["system"]
                a["description"] = (a["description"]
                                    or entry.get("description")
                                    or cls["name"] or code)
                a["n"] += 1
                a["elements"].append(element_entry(el, qtys, measure))

    if unclassified:
        warnings.append(f"{unclassified} element(s) had no classification code — "
                        f"add one in the layer map to include them")

    rows, bases = [], []
    for (code, idx), a in sorted(acc.items()):
        cfg = codes_cfg.get(code, {}) or {}
        entries = entries_by_code.get(code)
        entry = entries[idx] if entries else cfg
        unit = entry.get("unit") or DEFAULT_UNIT[a["dim"]]
        if code not in codes_cfg:
            warnings.append(f"code {code}: no map entry — used natural unit "
                            f"'{unit}' and no item number")
        qty = round(convert(a["si_total"], a["dim"], unit), 4)
        stated = a["dim"] == "count" and (
            entry.get("count_as") is not None or str(unit).upper() == "LS")
        bases.append("stated" if stated else "sum")
        if a["dim"] == "count":
            # a lump sum is 1 LS however many elements back it, and
            # `count_as` states the pay count outright (#366); the elements
            # still list below, so the audit and the push see what backs it
            qty = count_quantity(entry, unit, qty)
        elif entry.get("count_as") is not None:
            warnings.append(f"code {code}: count_as is set but the row sums "
                            f"{a['measure']} ({a['dim']}), not Count — ignored")
        rows.append({
            "description": a["description"],
            "kind": "quantity",
            "quantity": qty,
            "unit": unit,
            "item_number": str(entry.get("item_number", "")) or None,
            "cost_code": code,
            "schedule": entry.get("schedule",
                                  cfg.get("schedule", defaults.get("schedule"))),
            "elements": a["elements"],
        })

    # a declared code with no rows is a silent pay-item gap — the exact
    # failure mode of issue #106; make it a review line, never silence
    produced = {r["cost_code"] for r in rows}
    for code in codes_cfg:
        if code not in produced:
            warnings.append(f"code {code}: declared in the takeoff map but "
                            f"produced no rows — no classified element "
                            f"carries it (or none had a usable quantity)")

    takeoff = {
        # CanonicalTakeoff.organization_id is the integer BidSheet.ai org id;
        # default to 0 (placeholder) rather than a string so the JSON always
        # loads into the takeoff model.
        "organization_id": tmap.get("organization_id", 0),
        "project_ref": tmap.get("project_ref"),
        "rows": rows,
    }
    # M.5: the sum, checked against the model and recorded with the takeoff
    from bimforge.bim.takeoff_check import check_takeoff, failures
    takeoff["check"] = check_takeoff(model, takeoff, bases)
    warnings += failures(takeoff["check"])
    return takeoff, warnings


def takeoff_by_task(ifc_path: str, tmap: dict, schedule=None
                    ) -> tuple[dict, list[str]]:
    """`build_takeoff`, with each row split across the schedule's tasks (#335).

    Every row gains `tasks` ({task id: quantity in the row's unit}) and
    `unassigned` (the quantity no task claims), with
    `sum(tasks.values()) + unassigned == quantity` to the row's rounding.
    A pile item thus splits between its stage 1 and stage 2 piling tasks.

    Only a constructive task claims an element — type CONSTRUCTION,
    INSTALLATION, NOTDEFINED or none (`schedule_read.CONSTRUCTIVE_TYPES`);
    a removal or demolition task never takes the quantity of what it
    removes. An element two constructive tasks link to goes to the
    earliest-starting one (schedule order breaks a tie), with a warning.

    `schedule` is a CanonicalSchedule whose task ids match the IFC's (a
    consumer's re-plan of what `read_schedule` returned); None reads the
    IFC's only work schedule. Links in both directions count
    (`schedule_read.task_elements`).
    """
    from bimforge.bim.schedule_read import (
        CONSTRUCTIVE_TYPES, read_schedule, schedule_links)

    model = ifcopenshell.open(ifc_path)
    takeoff, warnings = _build_takeoff(model, tmap)
    if schedule is None:
        schedule = read_schedule(model)
    links = schedule_links(model, schedule)

    order = {t.id: i for i, t in enumerate(schedule.tasks)}
    candidates: dict[str, list] = defaultdict(list)
    for t in schedule.tasks:
        if (t.task_type or "NOTDEFINED").upper() not in CONSTRUCTIVE_TYPES:
            continue
        for link in links.get(t.id, []):
            if t not in candidates[link["global_id"]]:
                candidates[link["global_id"]].append(t)
    claim: dict[str, str] = {}
    for gid, tasks in candidates.items():
        tasks.sort(key=lambda t: (t.start is None, t.start or "", order[t.id]))
        claim[gid] = tasks[0].id
        if len(tasks) > 1:
            warnings.append(
                f"element {gid} is linked to {len(tasks)} construction tasks "
                f"({', '.join(t.id for t in tasks)}) — claimed by the "
                f"earliest-starting, {tasks[0].id}")

    for row in takeoff["rows"]:
        unit = row["unit"]
        split: dict[str, float] = defaultdict(float)
        backing = 0.0          # what every element sums to, claimed or not
        counted = False
        for el in row["elements"]:
            if el["value_si"] is None:
                continue
            dim = MEASURE_DIM[el["measure"]]
            counted = counted or dim == "count"
            q = convert(el["value_si"], dim, unit)
            backing += q
            owner = claim.get(el["global_id"])
            if owner is not None:
                split[owner] += q
        if counted and backing and row["quantity"] != backing:
            # a lump-sum or `count_as` row (#366) reports a quantity other
            # than its element count; each element backs its proportion of
            # that quantity, so the shares scale to it — and an element no
            # task claims keeps its proportion in `unassigned`
            scale = row["quantity"] / backing
            split = {tid: q * scale for tid, q in split.items()}
        row["tasks"], row["unassigned"] = _apportion(
            row["quantity"],
            sorted(split.items(), key=lambda kv: order[kv[0]]))
    return takeoff, warnings


def _apportion(quantity: float, shares: list[tuple[str, float]]
               ) -> tuple[dict[str, float], float]:
    """Round task shares to the row's 4 decimals so they and `unassigned`
    sum to `quantity` exactly, with `unassigned` never negative.

    Rounding each share on its own does not: two 0.00006 shares of a
    0.0001 row both round up, leaving -0.0001 unassigned. Work in
    ten-thousandths: the claimed total is rounded once (and capped at the
    row), each share takes its floor, and the units left over go to the
    largest remainders (schedule order breaks a tie).
    """
    total = round(quantity * 10_000)
    exact = [(tid, q * 10_000) for tid, q in shares]
    claimed = min(total, round(sum(q for _, q in exact)))
    units = {tid: int(q // 1) for tid, q in exact}
    # floors <= claimed: they sum below the exact total, which rounds to
    # at least their (integer) sum, and the row was rounded from that total
    spare = claimed - sum(units.values())
    by_remainder = sorted(range(len(exact)),
                          key=lambda i: -(exact[i][1] - units[exact[i][0]]))
    for i in by_remainder[:spare]:
        units[exact[i][0]] += 1
    tasks = {tid: round(u / 10_000, 4) for tid, u in units.items()}
    return tasks, round((total - sum(units.values())) / 10_000, 4)


# ----------------------------------------------------------------------------
# Output
# ----------------------------------------------------------------------------
def print_summary(takeoff: dict):
    rows = takeoff["rows"]
    print(f"\nCanonicalTakeoff — {len(rows)} bid-item rows "
          f"(org={takeoff['organization_id'] or '<unset>'}, "
          f"project={takeoff['project_ref'] or '<unset>'})\n")
    hdr = f"{'Item':6} {'Cost code':12} {'Description':26} {'Qty':>12} {'Unit':5} {'Sched':6}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{(r['item_number'] or '-'):6} {r['cost_code']:12} "
              f"{r['description'][:26]:26} {r['quantity']:>12,.2f} {r['unit']:5} "
              f"{str(r['schedule'] or '-'):6}")
    check = takeoff.get("check")
    if check:
        print(f"\nCheck: {check['result']} — {len(check['rows'])} rows, "
              f"{check['elements']} elements against the model"
              f"{' ' + check['build_id'][:12] if check.get('build_id') else ''}")
    print()


def write_csv(takeoff: dict, csv_path: str):
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["item_number", "cost_code",
                           "description", "quantity", "unit", "schedule"])
        w.writeheader()
        for r in takeoff["rows"]:
            w.writerow({k: r.get(k) for k in w.fieldnames})


def print_warnings(warnings: list[str]):
    if warnings:
        print("\nReview:", file=sys.stderr)
        for wmsg in warnings:
            print(f"  ! {wmsg}", file=sys.stderr)
