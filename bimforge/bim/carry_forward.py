"""Carry a returned IFC's own additions onto a rebuilt one (#83).

A downstream tool (a contractor's scheduler, an approvals register) returns
the file bimforge wrote with its own work added: its own IfcWorkSchedule, a
full copy of ours whose tasks are tied to ours by IfcRelDefinesByObject;
IfcApproval on our GlobalIds; progress on its own tasks. It never modifies
an entity of ours (what it added itself it may replace or remove, stamped
MODIFIED), and stamps everything it adds with an IfcOwnerHistory naming its
application. A rebuild regenerates bimforge's part from the source, then
`carry_forward` copies every stamped addition onto the rebuilt file, from the
returned file alone (nothing of an earlier carry is read):

- its GlobalIds are kept exactly, so the tool sees its own entities again;
- what it references of ours is re-pointed onto the rebuilt entity by
  GlobalId (our ids are stable: #74, #80);
- what it references that is not rooted (an IfcApproval, its organizations,
  a task's IfcTaskTime) is copied with it;
- a resource relationship between what it carried, which nothing references
  (a measurement check's IfcResourceApprovalRelationship from its approval
  to its objective, M.5), is copied too.

A measurement check keyed to a quantity of the old generic sets
(Qto_BaseQuantities, Qto_TakeoffBaseQuantities, written through 0.1.135)
is moved onto the set the
rebuilt element states that quantity in, by
bimforge/bim/contract/qto_moves.json (M.17), and the move is reported.

Nothing is merged field by field. The report says, both ways, what no longer
lines up: additions whose target is gone (dropped, or the whole relationship
when nothing is left to relate), our tasks and elements no downstream task
covers, and our entities the returned file changed anyway (they are rebuilt
from the source, so that edit is lost, but loudly).

Our elements are checked against their own fingerprint (C.16,
bimforge.bim.fingerprint), not against the rebuild, so a spec changed since
the file was issued never reads as a downstream edit: each element of ours
another tool changed is named with what changed (attributes, placement,
shape, sets). Ours the rebuild has and the returned file does not are listed
too: deleted downstream, or new in the source since the issue.

An element another tool added that names one of ours as its parent (a
`ParentGlobalId` property in any of its sets: a split piece) is held back,
not carried, with what makes it up (its own sets, type, containment,
material): carrying it would put the piece beside our rebuilt whole and count
the quantity twice. It is reported as a proposed edit, with its parent and
any StationStart, StationEnd and Alignment beside the ParentGlobalId, for the
spec to take (M.16, M.18); what else hangs from it is reported dropped.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from bimforge.bim import fingerprint
from bimforge.bim.stable_ids import _ends, foreign

# what a changed entity of ours is looked for in: what the embedders write
_OURS = ("IfcProcess", "IfcControl", "IfcResource")
# a held piece's own relationships: what makes it up, held with it
_PIECE_RELS = ("IfcRelDefinesByProperties", "IfcRelDefinesByType",
               "IfcRelContainedInSpatialStructure", "IfcRelAssociatesMaterial")
PARENT = "ParentGlobalId"


@dataclass
class CarryReport:
    carried: int = 0                         # rooted additions copied
    already_present: int = 0                 # additions the rebuilt file has
    links: int = 0                           # resource relationships copied
    applications: list[str] = field(default_factory=list)
    vanished: list[dict] = field(default_factory=list)
    dropped: list[dict] = field(default_factory=list)
    uncovered_tasks: list[dict] = field(default_factory=list)
    uncovered_elements: list[dict] = field(default_factory=list)
    modified: list[dict] = field(default_factory=list)
    #: elements another tool added naming one of ours as their parent, held
    #: back: {global_id, class, name, parent, set, station_start, ...}
    proposed: list[dict] = field(default_factory=list)
    #: ours the rebuild has and the returned file does not
    not_returned: list[dict] = field(default_factory=list)
    #: elements of ours with no fingerprint (a file from before C.16)
    unchecked: int = 0
    #: checks moved off the old generic quantity sets (M.17):
    #: {global_id, class, name, from, to}
    moved: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _label(ent) -> dict:
    return {"global_id": ent.GlobalId, "class": ent.is_a(),
            "name": getattr(ent, "Name", None)}


def _app(ent) -> str:
    app = ent.OwnerHistory.OwningApplication
    return app.ApplicationFullName or app.ApplicationIdentifier or "?"


class _Copier:
    """Copies entities of `src` into `dst`. A rooted entity of ours maps to
    the rebuilt one by GlobalId (None when it is gone); anything else is
    copied once, with what it references."""

    def __init__(self, src, dst):
        self.src, self.dst = src, dst
        self.memo: dict[int, object] = {}
        self.missing: dict[str, object] = {}       # GlobalId -> returned entity
        self.held: set[int] = set()                # held back: never copied

    def _ours(self, ent):
        try:
            hit = self.dst.by_guid(ent.GlobalId)
        except RuntimeError:
            hit = None
        if hit is None:
            self.missing[ent.GlobalId] = ent
        return hit

    def entity(self, ent):
        if ent.id() == 0:
            # a typed value in a select (an IfcDuration lag, an IfcLabel
            # NominalValue): not an instance, so every one has id 0 and
            # must never be memoised
            return self.dst.create_entity(ent.is_a(), ent.wrappedValue)
        if ent.id() in self.memo:
            return self.memo[ent.id()]
        if ent.id() in self.held:
            self.missing[ent.GlobalId] = ent
            return None
        if ent.is_a("IfcRoot") and not foreign(ent):
            hit = self._ours(ent)
            self.memo[ent.id()] = hit
            return hit
        if ent.is_a("IfcRoot"):
            try:
                hit = self.dst.by_guid(ent.GlobalId)
            except RuntimeError:
                hit = None
            if hit is not None:                     # carried before
                self.memo[ent.id()] = hit
                return hit
        ctx = self._context(ent)
        if ctx is not None:
            self.memo[ent.id()] = ctx
            return ctx
        new = self.dst.create_entity(ent.is_a())
        self.memo[ent.id()] = new                    # before the attributes: cycles
        for i in range(len(ent)):
            value = self.value(ent[i])
            if value is not None:
                new[i] = value
        return new

    def _context(self, ent):
        """A representation context of ours maps onto the rebuilt file's,
        so a copied shape does not bring a second model context."""
        if not ent.is_a("IfcGeometricRepresentationContext"):
            return None
        sub = ent.is_a("IfcGeometricRepresentationSubContext")
        for c in self.dst.by_type(ent.is_a()):
            if c.is_a() != ent.is_a():
                continue
            same = (c.ContextType, c.ContextIdentifier) == (
                ent.ContextType, ent.ContextIdentifier)
            if same and (not sub or c.TargetView == ent.TargetView):
                return c
        return None

    def value(self, value):
        import ifcopenshell
        if isinstance(value, ifcopenshell.entity_instance):
            return self.entity(value)
        if isinstance(value, tuple):
            items = [self.value(v) for v in value]
            items = [v for v in items if v is not None]
            return tuple(items) if items else None
        return value


def _signature(ent, depth: int = 0):
    """An entity's direct attributes, ours compared by GlobalId and the
    resources it holds (an IfcTaskTime) by value."""
    out = []
    for i in range(len(ent)):
        if ent.attribute_name(i) == "OwnerHistory":
            continue
        out.append(_value_sig(ent[i], depth))
    return tuple(out)


def _value_sig(v, depth):
    import ifcopenshell
    if isinstance(v, ifcopenshell.entity_instance):
        if v.is_a("IfcRoot"):
            return v.GlobalId
        return (v.is_a(), _signature(v, depth + 1)) if depth < 3 else v.is_a()
    if isinstance(v, tuple):
        return tuple(_value_sig(x, depth) for x in v)
    if isinstance(v, float):
        return round(v, 9)
    return v


def carry_forward(returned, rebuilt) -> CarryReport:
    """Copy every addition another application stamped in `returned` onto
    `rebuilt` (in place) and report what no longer lines up.

    Raises ValueError when the two files are different projects."""
    rp, bp = returned.by_type("IfcProject"), rebuilt.by_type("IfcProject")
    if not rp or not bp or rp[0].GlobalId != bp[0].GlobalId:
        raise ValueError(
            "the returned file is another project: its IfcProject GlobalId "
            f"{rp[0].GlobalId if rp else None} is not the rebuilt file's "
            f"{bp[0].GlobalId if bp else None}")
    report = CarryReport()
    added = [e for e in returned.by_type("IfcRoot") if foreign(e)]
    report.applications = sorted({_app(e) for e in added})
    copier = _Copier(returned, rebuilt)
    pieces, held = _held(returned, rebuilt, added, report)
    # all of it, so a reference from something carried (a type's
    # IfcRelDeclares) cannot bring a held definition back
    copier.held = held
    added = [e for e in added if e.id() not in held]

    def present(ent) -> bool:
        try:
            return rebuilt.by_guid(ent.GlobalId) is not None
        except RuntimeError:
            return False

    rels = [e for e in added if e.is_a("IfcRelationship")]
    for ent in [e for e in added if not e.is_a("IfcRelationship")]:
        if present(ent):
            report.already_present += 1
            continue
        copier.entity(ent)
        report.carried += 1
    for rel in rels:
        if present(rel):
            report.already_present += 1
            continue
        relating, related = _ends(rel)
        before = set(copier.missing)
        live_relating = [copier.entity(e) for e in relating]
        live_related = [copier.entity(e) for e in related]
        gone = [copier.missing[g] for g in set(copier.missing) - before]
        if None in live_relating or not any(x is not None for x in live_related):
            report.dropped.append({**_label(rel), "missing": [
                _label(e) for e in gone]})
            continue
        copier.entity(rel)
        report.carried += 1
        if gone:
            report.vanished.append({**_label(rel), "missing": [
                _label(e) for e in gone]})
    report.links = _resource_links(returned, copier)
    _move_checks(rebuilt, report)
    for gid, ent in copier.missing.items():
        if ent.id() in copier.held:
            continue
        if not any(gid in [m["global_id"] for m in r["missing"]]
                   for r in report.vanished + report.dropped):
            report.vanished.append({**_label(ent), "missing": [_label(ent)]})

    _modified(returned, rebuilt, report)
    _elements(returned, rebuilt, report)
    _uncovered(rebuilt, report)
    return report


def _ours(ent, rebuilt) -> bool:
    """An entity of ours: unstamped, or stamped by an editor that kept our
    GlobalId (the rebuild has it) and our fingerprint."""
    if not foreign(ent):
        return True
    try:
        rebuilt.by_guid(ent.GlobalId)
    except RuntimeError:
        return False
    return fingerprint.read(ent) is not None


def _parent(piece, returned, rebuilt):
    """(parent, set, props) when a set on `piece` names one of our entities
    as its ParentGlobalId, else None. The parent is looked for in `returned`,
    then in `rebuilt`: a split may delete the whole it was cut from."""
    for rel in piece.IsDefinedBy or ():
        if not rel.is_a("IfcRelDefinesByProperties"):
            continue
        d = rel.RelatingPropertyDefinition
        if not getattr(d, "is_a", None) or not d.is_a("IfcPropertySet"):
            continue
        props = {p.Name: getattr(p.NominalValue, "wrappedValue", None)
                 for p in d.HasProperties or ()
                 if p.is_a("IfcPropertySingleValue")
                 and p.NominalValue is not None}
        gid = props.get(PARENT)
        if not gid:
            continue
        for f in (returned, rebuilt):
            try:
                parent = f.by_guid(str(gid))
            except RuntimeError:
                continue
            if parent is not None and _ours(parent, rebuilt):
                return parent, d.Name, props
    return None


def _held(returned, rebuilt, added, report: CarryReport):
    """The pieces held back (elements another tool added naming one of ours
    as parent) and every id held with them: their own sets, types and
    relationships. Each piece is reported in `report.proposed`."""
    pieces = []
    for ent in added:
        if not ent.is_a("IfcElement") or _ours(ent, rebuilt):
            continue
        hit = _parent(ent, returned, rebuilt)
        if hit is None:
            continue
        parent, set_name, props = hit
        pieces.append(ent)
        row = {**_label(ent), "parent": _label(parent), "set": set_name}
        for key, prop in (("station_start", "StationStart"),
                          ("station_end", "StationEnd"),
                          ("alignment", "Alignment")):
            if props.get(prop) is not None:
                row[key] = props[prop]
        report.proposed.append(row)
    ids = {e.id() for e in pieces}
    held = set(ids)
    if not pieces:
        return pieces, held
    for rel in added:
        if not rel.is_a("IfcRelationship") or rel.is_a() not in _PIECE_RELS:
            continue
        relating, related = _ends(rel)
        if related and all(r.id() in ids for r in related):
            held.add(rel.id())
            # the set or type the relationship hangs on the piece, when
            # nothing else of the returned file uses it
            for r in relating:
                if foreign(r) and _only_for(r, ids):
                    held.add(r.id())
    # a relationship that only relates what is held with the pieces (an
    # IfcRelDeclares of their types) goes with them too; one on a piece
    # itself (an approval) does not, and is reported dropped
    parts = held - ids
    for rel in added:
        if rel.is_a("IfcRelationship") and rel.id() not in held:
            related = _ends(rel)[1]
            if related and all(r.id() in parts for r in related):
                held.add(rel.id())
    return pieces, held


def _only_for(definition, ids: set[int]) -> bool:
    """True when every object `definition` (a set or a type) is related
    to is one of `ids`."""
    rels = list(getattr(definition, "DefinesOccurrence", None) or ())
    rels += list(getattr(definition, "Types", None) or ())
    objs = [o for rel in rels for o in _ends(rel)[1]]
    return bool(objs) and all(o.id() in ids for o in objs)


def _elements(returned, rebuilt, report: CarryReport) -> None:
    """Our elements another tool changed, by their fingerprint (C.16), and
    ours the rebuild has that the returned file does not."""
    for ent in returned.by_type("IfcElement"):
        if not _ours(ent, rebuilt):
            continue
        changed = fingerprint.changes(ent)
        stamped = (ent.OwnerHistory is not None
                   and ent.OwnerHistory.ChangeAction in ("MODIFIED",
                                                         "MODIFIEDADDED"))
        if changed is None:
            report.unchecked += 1
            changed = []
        if changed or stamped:
            try:
                rebuilt.by_guid(ent.GlobalId)
                still = True
            except RuntimeError:
                still = False
            report.modified.append({**_label(ent), "changed": changed
                                    or ["stamped MODIFIED"],
                                    "rebuilt": still})
    for ent in rebuilt.by_type("IfcElement"):
        if foreign(ent):
            continue
        try:
            returned.by_guid(ent.GlobalId)
        except RuntimeError:
            report.not_returned.append(_label(ent))


def _resource_links(returned, copier) -> int:
    """Copy the resource relationships between what was just carried (a
    check's IfcResourceApprovalRelationship from its approval to its
    objective): nothing references one, so no addition reaches it, and it
    has no OwnerHistory to be stamped with. Carried when every entity it
    names came across in this carry; how many were."""
    import ifcopenshell
    n = 0
    for rel in returned.by_type("IfcResourceLevelRelationship"):
        ends = [v for i in range(len(rel))
                for v in (rel[i] if isinstance(rel[i], tuple) else (rel[i],))
                if isinstance(v, ifcopenshell.entity_instance)]
        if ends and all(copier.memo.get(e.id()) is not None for e in ends):
            copier.entity(rel)
            n += 1
    return n


def _states(element, set_name: str, name: str) -> bool:
    from bimforge.bim.ifc_takeoff import quantity_sets
    return any(qto.Name == set_name
               and any(q.Name == name for q in qto.Quantities or ())
               for qto in quantity_sets(element))


def _move_checks(rebuilt, report: CarryReport) -> None:
    """Move each carried measurement check keyed to a quantity of an old
    generic set onto where the rebuilt element states it (M.17), by the
    shipped moves file and never by name: the old volume-equivalent Height
    goes to BIMForge_BaseQuantities.Height, not to a standard set's Height,
    which means something else. A check keyed to the class's standard set
    that the rebuilt element no longer states there moves too
    (_destination: a 0.1.134 dxf2bim slab's Length, a wall's GrossArea).
    The approval's Identifier and the metrics' reference paths are
    rewritten (and, when the name changes, the titles of the objective,
    the approval and the relationships associating them, whose GlobalIds
    stay). A rebuilt element that does not state the quantity there (a
    rebuild of an older file) keeps the check as it was.

    One check per thing: a check already on the destination wins, and of
    checks moving to one destination (Qto_BaseQuantities.X,
    Qto_TakeoffBaseQuantities.X, a standard set's X) the later approved
    moves, Qto_BaseQuantities on a tie. A move not made is reported with
    `skipped`; its check stays where it was: on an old set, still a check
    of what 0.1.135 and older wrote; on a standard set, lapsed, since
    the rebuild no longer states it there. A move between sets compares
    the carried value at its destination, so a name whose meaning differs
    there (an area slab's Width, its thickness, rebuilt as a line slab,
    whose Width is the ribbon's) reads as disagreeing, never as current."""
    from bimforge.author.standard_qto import LEGACY_SET
    from bimforge.bim.checks import LEVEL
    links: dict[int, list] = {}
    for link in rebuilt.by_type("IfcResourceApprovalRelationship"):
        if link.RelatingApproval is not None:
            links.setdefault(link.RelatingApproval.id(), []).append(link)
    held: set[str] = set()                  # Identifiers checks are on now
    wanted: dict[str, list] = {}            # destination -> its candidates
    seen: set[int] = set()
    for rel in rebuilt.by_type("IfcRelAssociatesApproval"):
        a = rel.RelatingApproval
        if a is None or a.Level != LEVEL:
            continue
        held.add(a.Identifier)
        if not foreign(rel) or a.id() in seen:
            continue
        seen.add(a.id())
        gid, _, rest = (a.Identifier or "").partition("/")
        set_name, _, name = rest.partition("/")
        if not name:
            continue
        try:
            element = rebuilt.by_guid(gid)
        except RuntimeError:
            continue
        dest = _destination(rebuilt.schema, element, set_name, name)
        if dest is None:
            continue
        new_set, new_name = dest.split(".", 1)
        if not _states(element, new_set, new_name):
            continue
        wanted.setdefault(f"{gid}/{new_set}/{new_name}", []).append(
            (a, element, set_name, name, dest))
    for ident, candidates in wanted.items():
        candidates.sort(key=lambda c: (c[0].TimeOfApproval or "",
                                       c[2] == LEGACY_SET), reverse=True)
        for i, (a, element, set_name, name, dest) in enumerate(candidates):
            entry = {"global_id": element.GlobalId, "class": element.is_a(),
                     "name": getattr(element, "Name", None),
                     "from": f"{set_name}.{name}", "to": dest}
            if ident in held or i:
                entry["skipped"] = "a check on the destination exists"
            else:
                _move(rebuilt, a, links.get(a.id(), ()), ident, set_name,
                      name, *dest.split(".", 1))
            report.moved.append(entry)


def _destination(schema: str, element, set_name: str,
                 name: str) -> str | None:
    """Where a check on set_name.name goes (M.17), or None: an old generic
    set's by the moves file; the class's standard set's, when the rebuilt
    element no longer states the name there (dxf2bim's slab and wall sets
    always had the standard name, and this release moves some of their
    quantities), to where the moves file sends the old generic set's
    same-named quantity if that is the standard set (a wall's GrossArea,
    its footprint now) or BIMForge_BaseQuantities, else to
    BIMForge_BaseQuantities under its own name."""
    from bimforge.author.standard_qto import (BIMFORGE_SET, LEGACY_SET,
                                              LEGACY_SETS, moved,
                                              standard_set)
    cls = element.is_a()
    if set_name in LEGACY_SETS:
        return moved(schema, cls, f"{set_name}.{name}")
    if (set_name != standard_set(schema, cls)
            or _states(element, set_name, name)):
        return None
    dest = moved(schema, cls, f"{LEGACY_SET}.{name}")
    if dest is not None and dest.split(".", 1)[0] in (set_name, BIMFORGE_SET):
        return dest
    return f"{BIMFORGE_SET}.{name}"


def _move(rebuilt, a, links, ident: str, set_name: str, name: str,
          new_set: str, new_name: str) -> None:
    """Re-key one check onto new_set.new_name, retitling its parts when
    the name changes."""
    a.Identifier = ident
    titled = [a] + [r for r in rebuilt.get_inverse(a)
                    if r.is_a("IfcRelAssociatesApproval")]
    for link in links:
        for obj in link.RelatedResourceObjects or ():
            for m in getattr(obj, "BenchmarkValues", None) or ():
                ref = m.ReferencePath
                if (ref is not None and ref.InstanceName == set_name
                        and ref.InnerReference is not None
                        and ref.InnerReference.InstanceName == name):
                    ref.InstanceName = new_set
                    ref.InnerReference.InstanceName = new_name
            titled += [obj] + [r for r in rebuilt.get_inverse(obj)
                               if r.is_a("IfcRelAssociatesConstraint")]
    if new_name != name:
        for ent in titled:
            if ent.Name == f"Check: {name}":
                ent.Name = f"Check: {new_name}"


def _modified(returned, rebuilt, report: CarryReport) -> None:
    for cls in _OURS:
        for ent in returned.by_type(cls):
            if foreign(ent):
                continue
            try:
                mine = rebuilt.by_guid(ent.GlobalId)
            except RuntimeError:
                continue                  # the source dropped it
            stamped = (ent.OwnerHistory is not None
                       and ent.OwnerHistory.ChangeAction == "MODIFIED")
            if stamped or _signature(ent) != _signature(mine):
                report.modified.append(_label(ent))


def _uncovered(rebuilt, report: CarryReport) -> None:
    """With a downstream schedule in the file: our tasks no downstream task
    is tied to, and elements our tasks build that no downstream task does."""
    theirs = [ws for ws in rebuilt.by_type("IfcWorkSchedule") if foreign(ws)]
    if not theirs:
        return
    tied = {rel.RelatingObject.id() for rel in rebuilt.by_type("IfcRelDefinesByObject")
            if foreign(rel) and rel.RelatingObject is not None}
    built_by_them, built_by_us = set(), {}
    for rel in rebuilt.by_type("IfcRelAssignsToProduct"):
        if rel.RelatingProduct is None:
            continue
        tasks = [o for o in rel.RelatedObjects if o.is_a("IfcTask")]
        if any(foreign(t) for t in tasks):
            built_by_them.add(rel.RelatingProduct.id())
        if any(not foreign(t) for t in tasks):
            built_by_us[rel.RelatingProduct.id()] = rel.RelatingProduct
    for task in rebuilt.by_type("IfcTask"):
        if not foreign(task) and task.id() not in tied:
            report.uncovered_tasks.append(_label(task))
    for eid, el in built_by_us.items():
        if eid not in built_by_them:
            report.uncovered_elements.append(_label(el))
