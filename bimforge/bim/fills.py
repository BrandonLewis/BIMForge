"""Which excavation a fill was placed back into (G.10h).

IFC documents the link as IfcRelFillsElement (the Earthworks Cuttings
concept template), but its RelatingOpeningElement must be an
IfcOpeningElement, which an IfcEarthworksCut is not, so a file written that
way is not valid (buildingSMART IFC4.x-development#1294). Until that is
settled the link is IfcRelInterferesElements: the cut relating, the fill
related, InterferenceType "FILL", ImpliedOrder true (the cut comes first).
It is valid for any two elements in IFC4 and IFC 4.3.

Every writer and reader of the link goes through this module, so a change
to IfcRelFillsElement is made here alone; the reader already takes it.

Examples:
    from bimforge.bim.fills import filled_cut, fills_of
    cut = filled_cut(f, backfill)          # the IfcEarthworksCut, or None
    for fill in fills_of(f, cut): ...
"""
from __future__ import annotations

#: IfcRelInterferesElements.InterferenceType of the link
FILL_TYPE = "FILL"


def write_fill(f, cut, fill, global_id: str):
    """Relate `fill` to the `cut` it was placed back into; returns the
    relationship."""
    return f.create_entity(
        "IfcRelInterferesElements", GlobalId=global_id,
        RelatingElement=cut, RelatedElement=fill,
        InterferenceType=FILL_TYPE, ImpliedOrder=True)


def _links(f):
    for rel in f.by_type("IfcRelInterferesElements"):
        if (rel.InterferenceType or "").upper() == FILL_TYPE:
            yield rel.RelatingElement, rel.RelatedElement
    # the documented form, should a cut ever be allowed to relate (#1294)
    for rel in f.by_type("IfcRelFillsElement"):
        if rel.RelatingOpeningElement.is_a("IfcEarthworksCut"):
            yield rel.RelatingOpeningElement, rel.RelatedBuildingElement


def fill_pairs(f) -> list:
    """[(cut, fill)] for every fill-to-excavation link in the file, in file
    order."""
    return list(_links(f))


def filled_cut(f, fill):
    """The cut `fill` was placed back into, or None."""
    return next((cut for cut, el in _links(f) if el == fill), None)


def fills_of(f, cut) -> list:
    """The fills placed back into `cut`, in file order."""
    return [el for c, el in _links(f) if c == cut]
