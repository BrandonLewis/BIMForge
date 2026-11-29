"""What a built family's output carries, by the columns of ROADMAP.md's
"Family readiness" grid (W.17).

Each column is a property of one element: typed (X.6), a family class
reference (M.1), `BIMForge_Dimensions` (M.2), a quantity with a `Formula`
(M.3), `BIMForge_Route` (M.8), and the standard quantity set of the class the
element is written as, as M.17 defines it (standard_qto.standard_set: a
class with no such set, such as the proxy, never carries it). Quantities
and their formulas are read as the takeoff reads them (ifc_takeoff's
quantity_entities: the body check Qto_BodyGeometryValidation is not a
takeoff set, and a name stated in two sets is read from the one that wins).
A column reads `all`, `none`, or the count of elements that carry it.

The elements counted are the family's: every IfcElement but reinforcement
(bars are scheduled, not modelled to this standard), the terrain
(IfcGeographicElement, the ground the family sits on), the openings and
voids cut in an element (an earthwork cut, also a feature in IFC4X3, is a
paid quantity and counts), and a container: an element decomposed into
others that has no body of its own (a barrier run, a handrail run, a
saddle assembly). Its parts are the things modelled and counted; it has no
geometry to type, dimension or take off, so counting it would hold the
family short for a column no container can carry.
"""
from __future__ import annotations

from typing import Union

from bimforge.author.family_dictionary import DIMENSIONS
from bimforge.author.modified import ROUTE_PSET
from bimforge.author.standard_qto import standard_set
from bimforge.bim.ifc_takeoff import (family_class_of, quantity_entities,
                                      quantity_sets)

#: the grid's columns, in its order, with the roadmap row each one is
COLUMNS = {
    "typed": "Typed (X.6)",
    "class": "Class reference (M.1)",
    "dimensions": "Dimensions (M.2)",
    "formulas": "Formulas (M.3)",
    "route": "Route (M.8)",
    "standard_qto": "Standard quantity set (M.17)",
}
NOT_COUNTED = ("IfcReinforcingElement", "IfcGeographicElement",
               "IfcOpeningElement", "IfcVoidingFeature")

Cell = Union[str, int]


def _definitions(element):
    for rel in getattr(element, "IsDefinedBy", None) or ():
        if rel.is_a("IfcRelDefinesByProperties"):
            yield rel.RelatingPropertyDefinition


def carries(element) -> dict[str, bool]:
    """{column: whether `element` carries it}."""
    names = {d.Name for d in _definitions(element)
             if d.is_a("IfcPropertySetDefinition")}
    std = standard_set(element.file.schema, element.is_a())
    return {
        "typed": bool(getattr(element, "IsTypedBy", None)),
        "class": family_class_of(element) is not None,
        "dimensions": DIMENSIONS in names,
        "formulas": any(getattr(q, "Formula", None)
                        for q in quantity_entities(element).values()),
        "route": ROUTE_PSET in names,
        "standard_qto": std is not None and std in {
            s.Name for s in quantity_sets(element)},
    }


def elements(f) -> list:
    """The family's elements in `f`: see the module's note."""
    return [e for e in f.by_type("IfcElement")
            if not any(e.is_a(t) for t in NOT_COUNTED)
            and not is_container(e)]


def is_container(element) -> bool:
    """Whether `element` is decomposed into others and has no body of its
    own: a run or an assembly, not a thing modelled (the module's note)."""
    return (bool(getattr(element, "IsDecomposedBy", None))
            and element.Representation is None)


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
