"""Two materials in one place (roadmap G.2).

Two elements may not stand in the same space at the same time unless one is
embedded in the other. A pair is judged in order, the first step that
decides it winning:

1. what the file declares, the IFC way: a voiding element
   (IfcRelVoidsElement) removes material; an element never meets its own
   parts or whole (IfcRelAggregates); IfcRelInterferesElements says an
   overlap is meant; a realizing element (IfcRelConnectsWithRealizingElements)
   may overlap each element of its connection; a schedule that moves both
   elements allows a pair that never stands on one day, and with no such
   schedule `Status` (Pset_*Common) lets a DEMOLISH element overlap a NEW or
   TEMPORARY one;
2. else roles: steel, bars and fasteners may sit in concrete or grout, and a
   fastener in a bar, a fastener or steel; every other pair is a finding.

An overlap counts above MIN_CF and MIN_SHARE of the smaller body, so bodies
that only touch report nothing. manifold3d (the `terrain` extra) measures.

Examples:
    from bimforge.bim.overlap import describe, ifc_overlaps
    found, unmeasured = ifc_overlaps("model.ifc")
    print("\n".join(describe(o) for o in found))
"""
from __future__ import annotations

from bimforge.bim.schedule_state import Span

#: classes that remove material or are not material
VOID_CLASSES = frozenset(("IfcEarthworksCut", "IfcOpeningElement",
                          "IfcVoidingFeature"))
BAR_CLASSES = frozenset(("IfcReinforcingBar", "IfcReinforcingMesh",
                         "IfcTendon"))
FASTENER_CLASSES = frozenset(("IfcMechanicalFastener", "IfcFastener",
                              "IfcDiscreteAccessory"))
#: what each role may hold, both ways round
_EMBEDS = {"host": frozenset(("bar", "fastener", "steel")),
           "fastener": frozenset(("bar", "fastener", "steel"))}
#: the common volume (cf) and share of the smaller body an overlap must pass
MIN_CF = 0.001
MIN_SHARE = 0.001
#: Status values a DEMOLISH element may overlap when no schedule decides
_REPLACES = frozenset(("NEW", "TEMPORARY"))


def role(ifc_class: str, category: str | None, surface: bool) -> str:
    """void, bar, fastener, host, steel or solid (the spec's role table):
    the IFC class first, then the IfcMaterial.Category."""
    if surface or ifc_class in VOID_CLASSES:
        return "void"
    if ifc_class in BAR_CLASSES:
        return "bar"
    if ifc_class in FASTENER_CLASSES:
        return "fastener"
    if category == "concrete":
        return "host"
    if category in ("steel", "aluminium"):
        return "steel"
    return "solid"


def allowed_by_role(a: str, b: str) -> bool:
    """Whether roles `a` and `b` may share space (neither is void)."""
    return b in _EMBEDS.get(a, ()) or a in _EMBEDS.get(b, ())


def share_a_day(a: Span | None, b: Span | None) -> bool:
    """Whether two life spans stand on a common day. A span stands from
    its appear day up to, not including, its vanish day; None is a span
    that stands throughout, as is a missing end."""
    lo = max((s.appear for s in (a, b) if s and s.appear), default=None)
    hi = min((s.vanish for s in (a, b) if s and s.vanish), default=None)
    return lo is None or hi is None or lo < hi
