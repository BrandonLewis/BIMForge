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

import re
from dataclasses import dataclass, field
from typing import NamedTuple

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


@dataclass
class Declared:
    """What a file declares about which elements may share space, keyed by
    element id (a GlobalId)."""
    voiding: set = field(default_factory=set)
    #: element -> the whole it is a part of (IfcRelAggregates)
    parent: dict = field(default_factory=dict)
    #: frozenset pairs (IfcRelInterferesElements)
    interfering: set = field(default_factory=set)
    #: frozenset (realizing element, connected element) pairs
    realizing: set = field(default_factory=set)
    #: element -> Pset_*Common.Status, upper case
    status: dict = field(default_factory=dict)

    def wholes(self, x) -> set:
        """Every whole `x` is a part of, up its chain of IfcRelAggregates."""
        out, seen = [], {x}
        while (x := self.parent.get(x)) is not None and x not in seen:
            out.append(x)
            seen.add(x)
        return set(out)


def judge(a, role_a: str, b, role_b: str, declared: Declared,
          spans: dict) -> str | None:
    """Why ids `a` and `b` may share space ("void", "aggregate",
    "interference", "realizes", "schedule", "status", "role"), or None
    when an overlap between them is a finding."""
    if (a in declared.voiding or b in declared.voiding
            or "void" in (role_a, role_b)):
        return "void"
    if a in declared.wholes(b) or b in declared.wholes(a):
        return "aggregate"
    pair = frozenset((a, b))
    if pair in declared.interfering:
        return "interference"
    if pair in declared.realizing:
        return "realizes"
    if a in spans and b in spans:
        if not share_a_day(spans[a], spans[b]):
            return "schedule"
    else:
        sa, sb = declared.status.get(a), declared.status.get(b)
        if ((sa == "DEMOLISH" and sb in _REPLACES)
                or (sb == "DEMOLISH" and sa in _REPLACES)):
            return "status"
    return "role" if allowed_by_role(role_a, role_b) else None


_LABEL = {"host": "concrete", "bar": "bar", "fastener": "fastener",
          "steel": "steel", "solid": "solid"}


class Item(NamedTuple):
    """One element's measured body: id (a GlobalId), name, role, and a
    manifold3d solid in feet. `name` is never None: the reader falls back
    to the GlobalId."""
    id: str
    name: str
    role: str
    solid: object


class Overlap(NamedTuple):
    a: str                      # names; `a` is the smaller body
    b: str
    role_a: str
    role_b: str
    volume_cf: float
    share: float                # of the smaller body
    id_a: str                   # GlobalIds, in the order of a and b
    id_b: str


def _allowed_by_name(a: str, b: str, allow) -> bool:
    return any((p.search(a) and q.search(b)) or (p.search(b) and q.search(a))
               for p, q in allow)


def find_overlaps(items, declared: Declared, spans=None,
                  allow=()) -> list[Overlap]:
    """Every pair of `items` whose bodies share more than MIN_CF and
    MIN_SHARE of the smaller one and that nothing allows: a sweep over the
    bounding boxes in x, then the common volume. `spans`: GlobalId -> Span;
    `allow`: (regex, regex) name pairs, either way round."""
    spans = spans or {}
    allow = [(re.compile(p), re.compile(q)) for p, q in allow]
    live = [(it, it.solid.bounding_box(), it.solid.volume())
            for it in items if it.role != "void"]
    live.sort(key=lambda t: t[1][0])
    out, active = [], []
    for it, box, vol in live:
        active = [t for t in active if t[1][3] > box[0]]
        for ot, obox, ovol in active:
            if not all(obox[i] < box[i + 3] and box[i] < obox[i + 3]
                       for i in range(3)):
                continue
            if judge(it.id, it.role, ot.id, ot.role, declared, spans):
                continue
            if _allowed_by_name(it.name, ot.name, allow):
                continue
            common = (it.solid ^ ot.solid).volume()
            small = min(vol, ovol)
            if common > MIN_CF and common > MIN_SHARE * small:
                # the smaller body first; equal bodies by name
                s, o = ((it, ot) if (vol, it.name) <= (ovol, ot.name)
                        else (ot, it))
                out.append(Overlap(s.name, o.name, s.role, o.role, common,
                                   common / small, s.id, o.id))
        active.append((it, box, vol))
    return sorted(out, key=lambda o: (o.a, o.b))


def describe(o: Overlap) -> str:
    """One finding as a line of the gate report."""
    return (f'overlap: "{o.a}" ({_LABEL[o.role_a]}) and "{o.b}" '
            f'({_LABEL[o.role_b]}) share {o.volume_cf:.2f} cf '
            f'({o.volume_cf / 27.0:.3f} cy), {o.share:.1%} of "{o.a}"')
