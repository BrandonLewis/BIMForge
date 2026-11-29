"""What a built family's output carries, by the columns of ROADMAP.md's
"Family readiness" grid (W.17).

Each column is a property of one element: typed (X.6), a family class
reference (M.1), `BIMForge_Dimensions` (M.2), a quantity with a `Formula`
(M.3), `BIMForge_Route` (M.8), and a buildingSMART quantity set, a `Qto_`
set other than BIMForge's own two (M.17). A column reads `all`, `none`, or
the count of elements that carry it.

The elements counted are the family's: every IfcElement but reinforcement
(bars are scheduled, not modelled to this standard), the terrain
(IfcGeographicElement, the ground the family sits on) and the openings
and voids cut in an element (an earthwork cut, also a feature in IFC4X3,
is a paid quantity and counts).
"""
from __future__ import annotations

from typing import Union

from bimforge.author.family_dictionary import DIMENSIONS
from bimforge.author.modified import ROUTE_PSET
from bimforge.bim.ifc_takeoff import family_class_of

#: the grid's columns, in its order, with the roadmap row each one is
COLUMNS = {
    "typed": "Typed (X.6)",
    "class": "Class reference (M.1)",
    "dimensions": "Dimensions (M.2)",
    "formulas": "Formulas (M.3)",
    "route": "Route (M.8)",
    "standard_qto": "Standard quantity set (M.17)",
}
#: BIMForge's own quantity sets, under the `Qto_` prefix until M.17 moves them
OWN_QTO = frozenset({"Qto_BaseQuantities", "Qto_TakeoffBaseQuantities"})
NOT_COUNTED = ("IfcReinforcingElement", "IfcGeographicElement",
               "IfcOpeningElement", "IfcVoidingFeature")

Cell = Union[str, int]


def _definitions(element):
    for rel in getattr(element, "IsDefinedBy", None) or ():
        if rel.is_a("IfcRelDefinesByProperties"):
            yield rel.RelatingPropertyDefinition


def carries(element) -> dict[str, bool]:
    """{column: whether `element` carries it}."""
    defs = [d for d in _definitions(element)
            if d.is_a("IfcPropertySetDefinition")]
    names = {d.Name for d in defs}
    qtos = [d for d in defs if d.is_a("IfcElementQuantity")]
    return {
        "typed": bool(getattr(element, "IsTypedBy", None)),
        "class": family_class_of(element) is not None,
        "dimensions": DIMENSIONS in names,
        "formulas": any(getattr(q, "Formula", None)
                        for s in qtos for q in s.Quantities or ()),
        "route": ROUTE_PSET in names,
        "standard_qto": any((s.Name or "").startswith("Qto_")
                            and s.Name not in OWN_QTO for s in qtos),
    }


def elements(f) -> list:
    """The family's elements in `f`: see the module's note."""
    return [e for e in f.by_type("IfcElement")
            if not any(e.is_a(t) for t in NOT_COUNTED)]


def measure(f) -> dict:
    """{"elements": n, column: "all" | "none" | count} for the file `f`."""
    els = elements(f)
    row: dict = {"elements": len(els)}
    marks = [carries(e) for e in els]
    for col in COLUMNS:
        n = sum(m[col] for m in marks)
        row[col] = "none" if n == 0 else "all" if n == len(els) else n
    return row


def cell(value: Cell, of: int) -> str:
    """A grid cell: `all`, `none`, or `n of m`."""
    return value if isinstance(value, str) else f"{value} of {of}"


def render_grid(rows: list[tuple[str, dict]]) -> str:
    """The Markdown table of (label, row) pairs, in their order."""
    head = ["Family", *COLUMNS.values()]
    lines = ["| " + " | ".join(head) + " |",
             "|" + "---|" * len(head)]
    for label, row in rows:
        cells = [cell(row[c], row["elements"]) for c in COLUMNS]
        lines.append("| " + " | ".join([label, *cells]) + " |")
    return "\n".join(lines)
