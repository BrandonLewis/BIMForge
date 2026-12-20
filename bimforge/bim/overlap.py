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

import math
import re
from dataclasses import dataclass, field
from typing import NamedTuple

from bimforge.bim.schedule_state import Span

#: classes that remove material or are not material
VOID_CLASSES = frozenset(("IfcEarthworksCut", "IfcOpeningElement",
                          "IfcVirtualElement", "IfcVoidingFeature"))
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
#: bodies whose measured volumes agree this closely are the same size
EQUAL_REL = 1e-6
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
                # the smaller body first; equal bodies (to mesh noise) by name
                if math.isclose(vol, ovol, rel_tol=EQUAL_REL):
                    first = it.name <= ot.name
                else:
                    first = vol < ovol
                s, o = (it, ot) if first else (ot, it)
                out.append(Overlap(s.name, o.name, s.role, o.role, common,
                                   common / small, s.id, o.id))
        active.append((it, box, vol))
    return sorted(out, key=lambda o: (o.a, o.b))


def _figure(v: float, places: int) -> str:
    """`v` to `places` decimals, or to 3 significant figures where those
    decimals would round it away (0.00123 cf, not 0.00 cf)."""
    if v <= 0.0 or v >= 10.0 ** -places:
        return f"{v:.{places}f}"
    return f"{v:.{2 - math.floor(math.log10(v))}f}"


def describe(o: Overlap) -> str:
    """One finding as a line of the gate report."""
    return (f'overlap: "{o.a}" ({_LABEL[o.role_a]}) and "{o.b}" '
            f'({_LABEL[o.role_b]}) share {_figure(o.volume_cf, 2)} cf '
            f'({_figure(o.volume_cf / 27.0, 3)} cy), {o.share:.1%} of '
            f'"{o.a}"')


_SURFACE_ITEMS = ("IfcShellBasedSurfaceModel", "IfcFaceBasedSurfaceModel")


def _items(rep):
    for it in rep.Items or ():
        if it.is_a("IfcMappedItem"):
            yield from _items(it.MappingSource.MappedRepresentation)
        else:
            yield it


def _body_items(product) -> list:
    reps = [r for r in getattr(product.Representation, "Representations",
                               None) or ()
            if r.RepresentationIdentifier == "Body"]
    return [i for r in reps for i in _items(r)]


def is_surface(product) -> bool:
    """Whether every item of the product's Body is a surface: an open face
    set (Closed false) or a surface model. A TERRAIN, a design grade. On
    ground (IfcGeographicElement) a face set is a surface unless it says
    it is Closed."""
    ground = product.is_a("IfcGeographicElement")

    def open_set(i):
        closed = getattr(i, "Closed", None)
        return closed is not True if ground else closed is False
    items = _body_items(product)
    return bool(items) and all(
        any(i.is_a(c) for c in _SURFACE_ITEMS)
        or (i.is_a("IfcTessellatedFaceSet") and open_set(i))
        for i in items)


def category(product) -> str | None:
    """The product's IfcMaterial.Category (lower case) where it is one of
    the recommended categories, else the category its material's name says
    (ifc_styles.material_category)."""
    import ifcopenshell.util.element as ue

    from bimforge.author.ifc_styles import MATERIAL_CATEGORIES, material_category
    mats = ue.get_materials(product) or []
    for mat in mats:
        c = (getattr(mat, "Category", None) or "").lower()
        if c in MATERIAL_CATEGORIES:
            return c
    for mat in mats:
        c = material_category(getattr(mat, "Name", None))
        if c:
            return c
    return None


def _all(f, cls) -> list:
    """f.by_type(cls), or nothing where the schema has no such class (an
    IFC2X3 file has no IfcRelInterferesElements)."""
    try:
        return f.by_type(cls)
    except RuntimeError:
        return []


def declared_of(f) -> Declared:
    """The file's declared relationships, keyed by GlobalId."""
    import ifcopenshell.util.element as ue
    d = Declared()
    for rel in _all(f, "IfcRelVoidsElement"):
        d.voiding.add(rel.RelatedOpeningElement.GlobalId)
    for rel in _all(f, "IfcRelAggregates"):
        for part in rel.RelatedObjects or ():
            d.parent[part.GlobalId] = rel.RelatingObject.GlobalId
    for rel in _all(f, "IfcRelInterferesElements"):
        d.interfering.add(frozenset((rel.RelatingElement.GlobalId,
                                     rel.RelatedElement.GlobalId)))
    for rel in _all(f, "IfcRelConnectsWithRealizingElements"):
        for r in rel.RealizingElements or ():
            for e in (rel.RelatingElement, rel.RelatedElement):
                d.realizing.add(frozenset((r.GlobalId, e.GlobalId)))
    for p in _all(f, "IfcElement"):
        for name, props in ue.get_psets(p).items():
            status = props.get("Status")
            if isinstance(status, (list, tuple)):   # an enumerated value
                status = status[0] if status else None
            if name.startswith("Pset_") and name.endswith("Common") and status:
                d.status[p.GlobalId] = str(status).upper()
    return d


def _solid_of_shape(verts, faces):
    """A manifold3d solid of one iterator shape (feet), or None when the
    shape does not close. The iterator merges a product's items into one
    mesh, so items that overlap are united here, not counted twice."""
    import manifold3d as m3
    import numpy as np
    mesh = m3.Mesh64(vert_properties=np.asarray(verts, dtype=np.float64),
                     tri_verts=np.asarray(faces, dtype=np.uint64))
    mesh.merge()
    try:
        s = m3.Manifold(mesh)
    except getattr(m3, "ManifoldError", ()):
        return None
    if s.status() != m3.Error.NoError or s.is_empty():
        return None
    parts = s.decompose()
    if len(parts) > 1:
        return m3.Manifold.batch_boolean(parts, m3.OpType.Add)
    return s


def _bodies(f, k: float, include) -> tuple[dict, dict]:
    """({GlobalId: solid in feet}, {GlobalId: why not measured}) for the
    products `include` (entities) as the geometry iterator draws them. Each
    shape is made a solid and a product's shapes are united."""
    if not include:
        return {}, {}
    import ifcopenshell.geom as geom
    import manifold3d as m3
    import numpy as np

    from bimforge.bim.ifc_mesh import quiet_stdout
    s = geom.settings()
    s.set("use-world-coords", True)
    parts: dict = {}
    bad: dict = {}
    with quiet_stdout():
        it = geom.iterator(s, f, include=list(include))
        ok = it.initialize()
        while ok:
            sh = it.get()
            v = np.asarray(sh.geometry.verts, float).reshape(-1, 3) / k
            fa = np.asarray(sh.geometry.faces, np.int64).reshape(-1, 3)
            if len(v) and len(fa):
                solid = _solid_of_shape(v, fa)
                if solid is None:
                    bad[sh.guid] = "its body is not a closed solid"
                else:
                    parts.setdefault(sh.guid, []).append(solid)
            ok = it.next()
    out = {}
    for gid, ss in parts.items():
        if gid in bad:
            continue
        out[gid] = (m3.Manifold.batch_boolean(ss, m3.OpType.Add)
                    if len(ss) > 1 else ss[0])
    return out, bad


def ifc_overlaps(path_or_file, k: float = 0.3048, allow=(),
                 replace=None, exclude=()) -> tuple[list[Overlap],
                                                    list[tuple]]:
    """(overlaps, [(name, why not measured)]) for an IFC (a path or an open
    file). `k`: metres per model foot (the iterator draws in metres).
    `replace`: {GlobalId: solid in feet} standing in for that element's own
    body (the gate's exact sweeps); a GlobalId that names no IfcElement is
    a ValueError. `exclude`: GlobalIds the caller measures or reports
    itself: never drawn, measured or reported here. Roles are decided first
    and only the elements measured are drawn. The schedule's spans are
    read from the file."""
    import ifcopenshell

    from bimforge.bim.schedule_state import element_spans
    f = (path_or_file if isinstance(path_or_file, ifcopenshell.file)
         else ifcopenshell.open(str(path_or_file)))
    replace = replace or {}
    exclude = set(exclude)
    by_gid = {p.GlobalId: p for p in _all(f, "IfcElement")}
    for gid in replace:
        if gid not in by_gid:
            raise ValueError(f"overlap: replace names no element {gid!r}")
    declared = declared_of(f)
    roles = {}
    for gid, p in by_gid.items():
        r = role(p.is_a(), category(p), is_surface(p))
        if (r != "void" and gid not in declared.voiding
                and gid not in exclude):
            roles[gid] = r
    solids, bad = _bodies(f, k, [by_gid[gid] for gid in roles
                                 if gid not in replace])
    items, unmeasured = [], []
    for gid, r in roles.items():
        p = by_gid[gid]
        name = p.Name or gid
        if gid in replace:
            items.append(Item(gid, name, r, replace[gid]))
        elif gid in bad:
            unmeasured.append((name, bad[gid]))
        elif gid in solids:
            items.append(Item(gid, name, r, solids[gid]))
        elif _body_items(p):
            unmeasured.append((name, "its body could not be drawn"))
    return (find_overlaps(items, declared, element_spans(f), allow),
            sorted(unmeasured))


def not_measured_line(name: str, why: str) -> str:
    return f'overlap: "{name}" not measured: {why}'
