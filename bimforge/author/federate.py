"""IFC-level model federation — merge N co-registered IFCs into one (#193).

Solved ad hoc at least three times across earlier site builds, each hitting
the same two problems: a merged representation arrives pointing at a COPY of
its source's geometric context (several silently-divergent definitions of one
frame), and two independently authored models collide on GlobalId the moment
they share a file.

`federate` merges each source's products under a per-source storey, carries the
relationships that give a product meaning (property sets, classifications,
materials, the openings that void it, assemblies, connections), re-points every
representation onto ONE geometric context, and applies **stable per-source
GlobalId namespacing** so a collision is impossible and the mapping is
deterministic (same source key + same source id -> same federated id).

IFC4X3 facility trees (#318). A 4X3 source written with `project.facility`
carries an IfcSite > IfcBridge/IfcRoad/... > IfcBridgePart/... tree. Its
facility subtree (the facility, its parts, their aggregation and the
containment of every product in them) is carried whole and hung under the
target's IfcSite instead of being flattened into a storey; the products a
`site`-kind source contains directly in its IfcSite (terrain) are contained in
the target's IfcSite. Anything else a 4X3 source holds (a building/storey tree)
still lands in a per-source storey, created only if needed. Every source must
share one schema, and it must be the target ctx's: mixing IFC4 and IFC4X3 is
refused, because an entity cannot be copied across schemas. IFC4 sources keep
the storey behaviour.

IFC4X3 alignments. An IfcAlignment is a positioning element, not a building
element: it is aggregated to the IfcProject and referenced (not contained) in
the site, and its layouts, segments and stationing referents hang off it by
ordered IfcRelNests. Federation keeps exactly that shape: the alignment and
everything nested under it are carried whole, the alignment is re-aggregated
to the TARGET project and referenced into the target site, none of it is
dropped into a storey, and its Axis representation keeps an Axis
subcontext. So a model's control line survives into the combined file, where
the staging, layout and section tools read their stations.

It MERGES, it does not re-author: quantities/classifications/materials/styles
travel with the product intact, so the federated file says what its sources do.
It does NOT reproject — sources must already sit on the same base point (the
house convention keeps geometry near the origin and the datum in
IfcMapConversion), and a source whose length unit is not SI metre is refused
rather than silently rescaled.
"""
from __future__ import annotations

import dataclasses
import re
import warnings
from dataclasses import dataclass, field
from pathlib import Path

# relationships that carry a product's meaning; everything else about a product
# (placement, representation) travels with the product itself.
_CARRIED = ("IfcRelDefinesByProperties", "IfcRelAssociatesClassification",
            "IfcRelAssociatesMaterial", "IfcRelVoidsElement",
            "IfcRelAggregates", "IfcRelConnectsElements",
            "IfcRelDefinesByType", "IfcRelAssociatesDocument")


def _alignment_ids(src) -> tuple[set, list]:
    """(ids of every alignment and everything nested/aggregated under it,
    the TOP-level alignments) in `src`."""
    tops = []
    ids: set = set()
    for al in src.by_type("IfcAlignment") if _is_4x3(src) else ():
        parent = any(r.RelatingObject.is_a("IfcAlignment")
                     for r in (getattr(al, "Nests", None) or ())) or any(
            r.RelatingObject.is_a("IfcAlignment") for r in al.Decomposes or ())
        if not parent:
            tops.append(al)
    stack = list(tops)
    while stack:
        e = stack.pop()
        if e.id() in ids:
            continue
        ids.add(e.id())
        for rel in (getattr(e, "IsNestedBy", None) or ()) + \
                (getattr(e, "IsDecomposedBy", None) or ()):
            stack += list(rel.RelatedObjects)
    return ids, sorted(tops, key=lambda a: a.id())


def _alignment_signature(src, al) -> tuple | None:
    """What makes two IfcAlignments the same line: the name, the source's map
    conversion (its frame), the alignment's resolved placement, every
    segment's design parameters and placement, and its Axis geometry (all
    rounded), in nest order. None when the alignment carries neither
    segments nor an Axis curve: its identity cannot be established, so it
    is never merged."""
    import ifcopenshell.util.placement as up

    def num(v):
        return round(float(v), 6)

    def flat(v, depth=0):
        """A value, an entity (recursively, by its attributes) or a list -
        as plain rounded data."""
        if v is None or isinstance(v, (str, bool)):
            return v
        if isinstance(v, (int, float)):
            return num(v)
        if isinstance(v, (list, tuple)):
            return tuple(flat(x, depth) for x in v)
        if hasattr(v, "wrappedValue"):
            return flat(v.wrappedValue, depth)
        if hasattr(v, "is_a"):
            if depth > 12:
                return v.is_a()
            info = v.get_info(include_identifier=False, recursive=False)
            return (v.is_a(),) + tuple(
                flat(info[k], depth + 1) for k in sorted(info)
                if k not in ("type", "GlobalId", "OwnerHistory"))
        return str(v)

    def placed(e):
        pl = getattr(e, "ObjectPlacement", None)
        if pl is None:
            return None
        return tuple(num(x) for x in up.get_local_placement(pl).ravel())

    mc = next(iter(src.by_type("IfcMapConversion")), None)
    frame = (None if mc is None else
             (num(mc.Eastings), num(mc.Northings), num(mc.OrthogonalHeight),
              num(mc.XAxisAbscissa or 1.0), num(mc.XAxisOrdinate or 0.0),
              num(mc.Scale or 1.0)))
    segs, stack = [], [al]
    while stack:
        e = stack.pop(0)
        dp = getattr(e, "DesignParameters", None)
        if dp is not None:
            segs.append((flat(dp), placed(e)))
        for rel in (getattr(e, "IsNestedBy", None) or ()):
            stack += list(rel.RelatedObjects)
    axis = tuple(flat(i) for r in ((al.Representation.Representations
                                    if al.Representation else ()))
                 if r.RepresentationIdentifier == "Axis" for i in r.Items)
    if not segs and not axis:
        return None
    return (al.Name, frame, placed(al), tuple(segs), axis)


def _dedupe_alignments(src, tops: list, align_ids: set, seen: dict | None):
    """(tops to carry, ids NOT to carry): a top alignment whose signature an
    earlier source already carried is merged into that one - one line, one
    IfcAlignment. Its curves still come along where a solid sweeps on them
    (adding the solid copies them); only the positioning elements drop."""
    if seen is None:
        return tops, set()
    keep, drop = [], set()
    for al in tops:
        sig = _alignment_signature(src, al)
        if sig is not None and sig in seen:
            sub, stack = set(), [al]
            while stack:
                e = stack.pop()
                if e.id() in sub:
                    continue
                sub.add(e.id())
                for rel in (getattr(e, "IsNestedBy", None) or ()) + \
                        (getattr(e, "IsDecomposedBy", None) or ()):
                    stack += list(rel.RelatedObjects)
            drop |= sub
        else:
            if sig is not None:
                seen[sig] = al.Name
            keep.append(al)
    return keep, drop


def _carry_alignment_nests(tgt, src, added: dict, roots: dict,
                           align_ids: set) -> None:
    """The ordered nests (alignment > layouts > segments, alignment >
    referents) and aggregates (parent > child alignments), whole."""
    for kind in ("IfcRelNests", "IfcRelAggregates"):
        for rel in src.by_type(kind):
            if rel.RelatingObject.id() in align_ids and all(
                    o.id() in added for o in rel.RelatedObjects):
                nr = tgt.add(rel)
                roots[nr.id()] = nr


def _place_alignments(tgt, alignments, site, ctx) -> None:
    """Aggregate each carried top-level alignment to the target project and
    reference it into the target site (IFC4.3 CT 4.1.4.1.1). Both rels get a
    deterministic GlobalId keyed on the alignment's (namespaced) id; api
    mints random ones."""
    import ifcopenshell.api
    project = tgt.by_type("IfcProject")[0]
    for al in alignments:
        agg = ifcopenshell.api.run("aggregate.assign_object", tgt,
                                   products=[al], relating_object=project)
        if agg is not None and len(agg.RelatedObjects) == 1:
            agg.GlobalId = ctx.guid(f"federated/aggregate/{al.GlobalId}")
        ref = ifcopenshell.api.run("spatial.reference_structure", tgt,
                                   products=[al], relating_structure=site)
        if ref is not None:
            ref.GlobalId = ctx.guid(f"federated/referenced/{site.GlobalId}")


def _declare_types(tgt) -> None:
    """Declare every carried IfcTypeObject to the target project (C.4). Each
    source's IfcRelDeclares hangs off that source's IfcProject, which is not
    carried, so its types arrive undeclared. Keyed as emit_ifc keys its own
    (`rel/IfcRelDeclares/<project id>`), so a cost schedule cost5d declares
    into the federated file later joins this rel."""
    import ifcopenshell.api

    from bimforge.bim import stable_ids
    types = [t for t in tgt.by_type("IfcTypeObject")
             if not getattr(t, "HasContext", None)]
    if not types:
        return
    project = tgt.by_type("IfcProject")[0]
    rel = ifcopenshell.api.run("project.assign_declaration", tgt,
                               definitions=types, relating_context=project)
    rel.GlobalId = stable_ids.stable_id(
        tgt, f"rel/IfcRelDeclares/{project.GlobalId}")


@dataclass
class FederationResult:
    products: int = 0
    storeys: int = 0
    merged_contexts: int = 0
    per_source: dict = field(default_factory=dict)   # storey name -> product count
    #: IFC4X3 facilities carried whole under the target IfcSite (#318).
    facilities: int = 0
    #: products contained directly in the target IfcSite (`site`-kind sources).
    site_products: int = 0
    #: top-level IfcAlignments carried (aggregated to the project).
    alignments: int = 0
    #: facilities / parts folded into an earlier one (`merge_facilities`).
    merged_facilities: int = 0
    #: what the sources say that a reader should check (each also warned)
    warnings: list = field(default_factory=list)
    #: cuts written unhosted in one source that now void their host from
    #: another (#209)
    hosted_cuts: int = 0


class MixedSchemaError(ValueError):
    """Federation sources (or the target ctx) disagree on the IFC schema."""


def _length_unit_is_metre(f) -> bool:
    ua = f.by_type("IfcUnitAssignment")
    for u in (ua[0].Units if ua else ()):
        if getattr(u, "UnitType", None) == "LENGTHUNIT":
            return u.is_a("IfcSIUnit") and u.Name == "METRE" and not u.Prefix
    return False


def _schema_of(f) -> str:
    return str(getattr(f, "schema_identifier", None) or f.schema).upper()


def _is_4x3(f) -> bool:
    return _schema_of(f).startswith("IFC4X3")


def _storey(f, ctx, building, name: str):
    import ifcopenshell.api
    import numpy as np
    s = ifcopenshell.api.run("root.create_entity", f,
                             ifc_class="IfcBuildingStorey", name=name)
    s.GlobalId = ctx.guid(f"federated/storey/{name}")
    ifcopenshell.api.run("aggregate.assign_object", f, products=[s],
                         relating_object=building)
    ifcopenshell.api.run("geometry.edit_object_placement", f, product=s,
                         matrix=np.eye(4))
    return s


def _contain(tgt, products, structure, rel_key: str, ctx) -> None:
    """Contain `products` in `structure`, ONE product per call, and give the
    containment relationship a deterministic GlobalId.

    One per call: spatial.assign_container iterates a Python set while it
    re-localizes the products' placements, so a multi-product call creates the
    placement entities in a run-dependent order. The relationship it mints
    carries a random GlobalId; `rel_key` replaces it (the rel is shared by
    every product contained in `structure`, so one key per structure)."""
    import ifcopenshell.api
    rel = None
    for p in products:
        rel = ifcopenshell.api.run("spatial.assign_container", tgt,
                                   products=[p], relating_structure=structure)
    if rel is not None:
        rel.GlobalId = ctx.guid(rel_key)


def _facility_subtree(src) -> list:
    """The IFC4X3 facilities hanging off a source's IfcSite, and every spatial
    element below them (parts, nested facilities), in a deterministic order:
    file order for the roots, relationship order below them."""
    roots = []
    for fac in src.by_type("IfcFacility"):
        if fac.is_a("IfcBuilding"):
            continue
        parents = [r.RelatingObject for r in fac.Decomposes or ()]
        if any(p.is_a("IfcSite") for p in parents) or not parents:
            roots.append(fac)
    out, seen, stack = [], set(), list(reversed(roots))
    while stack:
        node = stack.pop()
        if node.id() in seen:
            continue
        seen.add(node.id())
        out.append(node)
        kids = [c for r in node.IsDecomposedBy or ()
                for c in r.RelatedObjects if c.is_a("IfcSpatialElement")]
        stack.extend(reversed(kids))
    return out, roots


def _site_contained_ids(src) -> set:
    return {p.id() for rel in src.by_type("IfcRelContainedInSpatialStructure")
            if rel.RelatingStructure.is_a("IfcSite")
            for p in rel.RelatedElements}


def _is_ground_surface(p) -> bool:
    """The existing ground (TERRAIN), a design surface (attach.add_surface:
    USERDEFINED, its ObjectType a SURFACE_ROLES value) or the excavated
    material a dig takes away (EXCAVATED_MATERIAL)."""
    from bimforge.terrain.attach import EXCAVATED_MATERIAL, SURFACE_ROLES
    if not p.is_a("IfcGeographicElement"):
        return False
    return p.PredefinedType == "TERRAIN" or (
        p.PredefinedType == "USERDEFINED"
        and p.ObjectType in (*SURFACE_ROLES.values(), EXCAVATED_MATERIAL))


#: Words that mark a surface as a design grade, not the existing ground: FG
#: on its own, finish(ed) grade, proposed, design and subgrade, in any case,
#: spaced, joined or underscored. A field that also says "existing" names the
#: existing ground ("Existing ground - design plane"), so it is not one.
_DESIGN_GRADE = re.compile(
    r"(?<![a-z0-9])fg(?![a-z0-9])"
    r"|(?<![a-z])(?:finish(?:ed)?[\s_-]*grade|proposed|design|sub[\s_-]*grade)",
    re.IGNORECASE)


def _reads_as_design_grade(text) -> bool:
    return bool(text) and bool(_DESIGN_GRADE.search(text)) and (
        "existing" not in text.lower())


def _design_grade_terrains(src, label: str) -> list[str]:
    """A note for each TERRAIN in `src` whose Name, ObjectType or Description
    reads as a design grade. A reader takes every TERRAIN as the existing
    ground, so such a surface would be read as the ground before the work.
    It is said, never retagged: which it is is the source's to say."""
    from bimforge.terrain.attach import SURFACE_ROLES
    names = ", ".join(SURFACE_ROLES.values())
    notes = []
    for p in src.by_type("IfcGeographicElement"):
        if p.PredefinedType != "TERRAIN":
            continue
        for attr in ("Name", "ObjectType", "Description"):
            text = getattr(p, attr, None)
            if _reads_as_design_grade(text):
                notes.append(
                    f"{label}: {p.Name!r} is a TERRAIN, which is read as the "
                    f"existing ground, but its {attr} {text!r} reads as a "
                    f"design grade. If it is one, write it as an "
                    f"IfcGeographicElement USERDEFINED with ObjectType one of "
                    f"{names}; federate leaves it as it is.")
                break
    return notes


def _uses_facility_tree(src) -> bool:
    """A 4X3 source whose products sit in a facility tree or directly in the
    site (a `site`-kind source) — as opposed to a building/storey tree. A
    ground surface (the TERRAIN, a finished grade) is in the site on every
    tree (emit_ifc's _Home), so it does not make a building/storey source a
    `site`-kind one. A source with no building or storey at all is
    `site`-kind whatever its site holds: the site's ground written on its
    own is placed in the site, not under a storey made for it."""
    if not _is_4x3(src):
        return False
    subtree, _roots = _facility_subtree(src)
    site_ids = _site_contained_ids(src)
    if site_ids and not (src.by_type("IfcBuilding") or src.by_type("IfcBuildingStorey")):
        return True
    return bool(subtree) or any(not _is_ground_surface(src.by_id(i))
                                for i in site_ids)


def _carry_relationships(tgt, src, added: dict, roots: dict,
                         kinds: tuple = _CARRIED) -> None:
    for kind in kinds:
        for rel in src.by_type(kind):
            if kind == "IfcRelVoidsElement":
                if rel.RelatingBuildingElement.id() in added:
                    nr = tgt.add(rel)
                    roots[nr.id()] = nr
                continue
            # aggregates and nests travel whole (tgt.add keeps a nest's ORDERED
            # membership) or not at all: a partial copy would misstate the host
            if kind in ("IfcRelAggregates", "IfcRelNests"):
                if (rel.RelatingObject.id() in added
                        and all(o.id() in added for o in rel.RelatedObjects)):
                    nr = tgt.add(rel)
                    roots[nr.id()] = nr
                continue
            rel_of = [o for o in (getattr(rel, "RelatedObjects", None) or ())
                      if o.id() in added]
            if rel_of:
                new = tgt.add(rel)
                new.RelatedObjects = [added[o.id()] for o in rel_of]
                roots[new.id()] = new
                # IfcRelDefinesByType also pulls in the IfcTypeObject; it is an
                # IfcRoot too and can collide across sources, so re-id it.
                rt = getattr(new, "RelatingType", None)
                if rt is not None:
                    roots[rt.id()] = rt

    # styles/layers point AT representation items, so adding a product does not
    # reach them; adding now resolves onto the copies already made (add is
    # identity-keyed, so nothing duplicates).
    for st in src.by_type("IfcStyledItem"):
        if st.Item is not None:
            tgt.add(st)
    for lyr in src.by_type("IfcPresentationLayerAssignment"):
        tgt.add(lyr)


def _namespace(roots: dict, storey_name: str, ctx) -> None:
    # stable per-source GlobalId namespacing: every merged root's id becomes a
    # deterministic function of (this source, its original id), so two sources
    # sharing an id (emit_ifc derives a relationship id from what it relates,
    # so the same material association arrives identical from two models) can
    # never collide, and re-running a source maps in unchanged.
    for r in roots.values():
        if r.is_a("IfcRoot"):
            r.GlobalId = ctx.guid(f"{storey_name}/{r.GlobalId}")


def _merge_source(tgt, src, storey_name: str, dest_storey, ctx, site,
                  seen=None) -> tuple[int, list]:
    """The storey path (IFC4 sources, and 4X3 sources with no facility tree):
    every non-feature product is re-contained in this source's storey, except
    alignments (carried whole, placed by the caller) and every product the
    source contains in its IfcSite, which goes to the target site: a
    site-contained product belongs to the site. On this path that is
    normally the ground, which emit_ifc contains in the site on every tree.
    Returns (products, the carried top-level alignments)."""
    align_ids, tops = _alignment_ids(src)
    tops, dropped = _dedupe_alignments(src, tops, align_ids, seen)
    align_ids -= dropped
    products = [p for p in src.by_type("IfcProduct")
                if not p.is_a("IfcSpatialElement")
                and not p.is_a("IfcSpatialStructureElement")
                and p.id() not in dropped]
    keep = [p for p in products if not p.is_a("IfcFeatureElement")
            and p.id() not in align_ids]
    added = {p.id(): tgt.add(p) for p in products}
    # every merged IfcRoot to re-id, keyed by target id so a type shared by
    # several IfcRelDefinesByType rels is namespaced exactly once (double
    # namespacing would apply ctx.guid twice, defeating stability).
    roots = {e.id(): e for e in added.values()}
    _carry_relationships(tgt, src, added, roots)
    _carry_alignment_nests(tgt, src, added, roots, align_ids)
    _namespace(roots, storey_name, ctx)
    site_ids = _site_contained_ids(src)
    _contain(tgt, [added[p.id()] for p in keep if p.id() not in site_ids],
             dest_storey, f"federated/contained/{storey_name}", ctx)
    _contain(tgt, [added[p.id()] for p in keep if p.id() in site_ids], site,
             "federated/contained/site", ctx)
    return len(keep), [added[a.id()] for a in tops]


def _repoint_to_site(tgt, spatial, site) -> None:
    """Hang a carried facility's placement off the TARGET site's placement.

    `tgt.add` copied the facility's placement chain, so it points at a COPY of
    the source site's placement. When that copy and the target site's placement
    are the same transform (the house convention: both are emit_ifc's origin
    placement) re-point onto the target's and drop the orphaned copy; when they
    differ, keep the copy, which is still world-correct."""
    import ifcopenshell.util.element
    import ifcopenshell.util.placement
    import numpy as np
    pl = getattr(spatial, "ObjectPlacement", None)
    tp = getattr(site, "ObjectPlacement", None)
    if pl is None or tp is None or not pl.is_a("IfcLocalPlacement"):
        return
    old = pl.PlacementRelTo
    if old is None or old == tp:
        return
    if not np.allclose(ifcopenshell.util.placement.get_local_placement(old),
                       ifcopenshell.util.placement.get_local_placement(tp)):
        return
    pl.PlacementRelTo = tp
    if not tgt.get_total_inverses(old):
        ifcopenshell.util.element.remove_deep2(tgt, old)


def _merge_facility_source(tgt, src, name: str, ctx, site, make_storey, seen=None):
    """The IFC4X3 facility path (#318). Returns (products, the carried
    facilities, site_products, alignments)."""
    import ifcopenshell.api
    subtree, fac_roots = _facility_subtree(src)
    spatial_ids = {s.id() for s in subtree}
    site_ids = _site_contained_ids(src)
    align_ids, tops = _alignment_ids(src)
    tops, dropped = _dedupe_alignments(src, tops, align_ids, seen)
    align_ids -= dropped
    products = [p for p in src.by_type("IfcProduct")
                if not p.is_a("IfcSpatialElement")
                and not p.is_a("IfcSpatialStructureElement")
                and p.id() not in dropped]
    keep = [p for p in products if not p.is_a("IfcFeatureElement")
            and p.id() not in align_ids]

    # the facility subtree first (deterministic order), then the products
    added = {s.id(): tgt.add(s) for s in subtree}
    added.update({p.id(): tgt.add(p) for p in products})
    roots = {e.id(): e for e in added.values()}
    # incl. facility -> parts; nests too, because a nested product is not
    # re-contained below (the storey path contains every product, so it can
    # leave nests behind without orphaning anything)
    _carry_relationships(tgt, src, added, roots, _CARRIED + ("IfcRelNests",))
    _carry_alignment_nests(tgt, src, added, roots, align_ids)

    # containment: carried whole when it is IN the facility subtree; the site's
    # own products go to the target site; a building/storey's go to a storey.
    to_site, to_storey, contained = [], [], set()
    for rel in src.by_type("IfcRelContainedInSpatialStructure"):
        members = [p for p in rel.RelatedElements if p.id() in added
                   and p.id() not in align_ids]
        contained |= {p.id() for p in members}
        if rel.RelatingStructure.id() in spatial_ids:
            nr = tgt.add(rel)
            nr.RelatedElements = [added[p.id()] for p in members]
            roots[nr.id()] = nr
        elif rel.RelatingStructure.is_a("IfcSite"):
            to_site += members
        else:
            to_storey += members
    # a product in no container and in no aggregate/nest/void is an orphan:
    # the storey path's rule (every kept product lands in the storey) holds.
    for p in keep:
        if p.id() in contained or p.id() in site_ids:
            continue
        nested = any(r.RelatingObject.id() in added
                     and all(o.id() in added for o in r.RelatedObjects)
                     for r in getattr(p, "Nests", None) or ())
        if p.Decomposes or nested or getattr(p, "VoidsElements", None):
            continue
        to_storey.append(p)

    _namespace(roots, name, ctx)

    facilities = [added[fac.id()] for fac in fac_roots]
    for new in facilities:
        ifcopenshell.api.run("aggregate.assign_object", tgt, products=[new],
                             relating_object=site)
        _repoint_to_site(tgt, new, site)
    if to_site:
        _contain(tgt, [added[p.id()] for p in to_site], site,
                 "federated/contained/site", ctx)
    if to_storey:
        _contain(tgt, [added[p.id()] for p in to_storey], make_storey(),
                 f"federated/contained/{name}", ctx)
    return (len(keep), facilities, len(to_site),
            [added[a.id()] for a in tops])


def _unify_contexts(f, model_ctx, body_ctx) -> int:
    """Re-point every representation onto the one model/body context and delete
    the merged copies. Returns the number of contexts collapsed."""
    keep = {model_ctx.id(), body_ctx.id()}
    axis_ctx = None
    for rep in f.by_type("IfcRepresentation"):
        c = rep.ContextOfItems
        if c is not None and c.id() not in keep:
            if rep.RepresentationIdentifier == "Axis":
                # an alignment's curve: keep it in an Axis subcontext of the
                # one model context (as ifcopenshell.api.alignment writes it)
                if axis_ctx is None:
                    axis_ctx = _axis_subcontext(f, model_ctx)
                    keep.add(axis_ctx.id())
                rep.ContextOfItems = axis_ctx
                continue
            rep.ContextOfItems = (body_ctx
                                  if rep.RepresentationIdentifier == "Body"
                                  else model_ctx)
    dead = {c.id() for c in f.by_type("IfcGeometricRepresentationContext")
            if c.id() not in keep}
    for cid in dead:                       # drop from IfcProject.RepresentationContexts
        c = f.by_id(cid)
        for inv in f.get_inverse(c):
            if inv.is_a("IfcProject"):
                inv.RepresentationContexts = tuple(
                    x for x in inv.RepresentationContexts if x.id() != cid)
    # a merged context's WorldCoordinateSystem and TrueNorth go with it, or
    # nothing rooted references them (bSI IFC106, #94)
    owned = [a for cid in dead
             if not f.by_id(cid).is_a("IfcGeometricRepresentationSubContext")
             for a in (f.by_id(cid).WorldCoordinateSystem, f.by_id(cid).TrueNorth)
             if a is not None]
    # subcontexts reference their parent, so remove them first, then parents
    for cid in sorted(dead, key=lambda i: not f.by_id(i).is_a(
            "IfcGeometricRepresentationSubContext")):
        f.remove(f.by_id(cid))
    import ifcopenshell.util.element
    for a in owned:
        if not f.get_total_inverses(a):
            ifcopenshell.util.element.remove_deep2(f, a)
    return len(dead)


def _axis_subcontext(f, model_ctx):
    """The target's Model/Axis subcontext under `model_ctx`, made if absent."""
    for c in f.by_type("IfcGeometricRepresentationSubContext"):
        if c.ParentContext == model_ctx and c.ContextIdentifier == "Axis":
            return c
    import ifcopenshell.api
    return ifcopenshell.api.run(
        "context.add_context", f, context_type="Model",
        context_identifier="Axis", target_view="MODEL_VIEW", parent=model_ctx)


def _dedupe_nonproduct_globalids(f, ctx) -> int:
    """Re-issue any duplicate NON-product IfcRoot GlobalId deterministically.

    Products are namespaced per source at merge time; but relationships the
    federation itself mints (spatial containment per source, the storey's
    aggregate) are api-minted and two sources can land the same id. A duplicate
    IfcRoot id violates IfcRoot.UR1 the moment they share a file, so re-issue
    the later non-product collisions (mirrors emit_ifc's determinism sweep).
    """
    seen: set = set()
    n = 0
    for r in f.by_type("IfcRoot"):
        if r.GlobalId not in seen:
            seen.add(r.GlobalId)
            continue
        if r.is_a("IfcProduct"):
            continue                       # products are the merge key; _assert catches
        while r.GlobalId in seen:
            r.GlobalId = ctx.guid(f"federated/dedup/{r.id()}/{r.GlobalId}")
        seen.add(r.GlobalId)
        n += 1
    return n


def _assert_products_unique(f) -> None:
    seen: dict = {}
    for p in f.by_type("IfcProduct"):
        first = seen.setdefault(p.GlobalId, p)
        if first is not p:
            raise ValueError(
                f"duplicate product GlobalId {p.GlobalId}: {first.is_a()} "
                f"{first.Name!r} and {p.is_a()} {p.Name!r}")


def _georef_of(src):
    """(CRS name, MapConversion eastings, northings, height, x-axis abscissa
    and ordinate, scale) of a source, rounded for comparison; None for a
    file that is not georeferenced."""
    mc = next(iter(src.by_type("IfcMapConversion")), None)
    if mc is None:
        return None
    crs = mc.TargetCRS
    num = (lambda v, d: round(float(d if v is None else v), 6))
    return (getattr(crs, "Name", None), num(mc.Eastings, 0.0),
            num(mc.Northings, 0.0), num(mc.OrthogonalHeight, 0.0),
            num(mc.XAxisAbscissa, 1.0), num(mc.XAxisOrdinate, 0.0),
            num(mc.Scale, 1.0))


def _ctx_georef(ctx):
    """What emit_ifc writes for `ctx` (_georef_of's shape)."""
    if ctx.epsg is None:
        return None
    return (ctx.crs_name, round(float(ctx.base_e), 6),
            round(float(ctx.base_n), 6), round(float(ctx.base_h), 6),
            1.0, 0.0, round(1.0 / ctx.ft_to_m, 6))


def _show_georef(g) -> str:
    if g is None:
        return "not georeferenced"
    name, e, n, h, xa, xo, scale = g
    return (f"{name}, E {e:g} N {n:g} H {h:g}, x-axis ({xa:g}, {xo:g}), "
            f"scale {scale:g}")


def _check_georef(opened, ctx) -> None:
    """Refuse sources whose IfcMapConversion or CRS differ from each other or
    from the target ctx (C.4). The federated file has one georeference and
    federation does not reproject, so a source on another one would land in
    the wrong place with nothing to say so. IFC2X3 has no IfcMapConversion
    (it georeferences by property set) and is not compared."""
    if not opened or _schema_of(opened[0][2]) == "IFC2X3":
        return
    (p0, _n0, s0), g0 = opened[0], _georef_of(opened[0][2])
    for p, _n, src in opened[1:]:
        g = _georef_of(src)
        if g != g0:
            raise ValueError(
                f"federate: the sources are georeferenced differently — "
                f"{p0.name}: {_show_georef(g0)}; {p.name}: {_show_georef(g)}. "
                "Federation does not reproject: re-emit them on one CRS and "
                "base point.")
    want = _ctx_georef(ctx)
    if want != g0:
        raise ValueError(
            f"federate: the target ctx is georeferenced as {_show_georef(want)}"
            f" but the sources ({p0.name}, ...) are {_show_georef(g0)}; give "
            "the target ctx the sources' CRS and base point.")


def _georef_mismatch(src, ctx) -> str | None:
    """Why a source's own georeference disagrees with the federation ctx, or
    None. The federated file takes its IfcMapConversion from ctx alone, so a
    source written on another base, CRS or scale would be placed wrong with
    no error. A source with no georeference is not a mismatch."""
    convs, crss = src.by_type("IfcMapConversion"), src.by_type("IfcProjectedCRS")
    if ctx.epsg is None or not convs or not crss:
        return None
    c = convs[0]
    out = []
    if crss[0].Name != ctx.crs_name:
        out.append(f"CRS {crss[0].Name} vs {ctx.crs_name}")
    for attr, want, default in (("Eastings", ctx.base_e, 0.0),
                                ("Northings", ctx.base_n, 0.0),
                                ("Scale", 1.0 / ctx.ft_to_m, 1.0)):
        got = getattr(c, attr)
        got = default if got is None else float(got)
        if abs(got - want) > 1e-6 * max(1.0, abs(want)):
            out.append(f"{attr} {got!r} vs {want!r}")
    xa, xo = c.XAxisAbscissa, c.XAxisOrdinate
    if (xa is not None or xo is not None) and (abs(float(xo or 0.0)) > 1e-9):
        out.append(f"map conversion rotated (XAxis {xa}, {xo})")
    return "; ".join(out) or None


def _open_sources(sources, ctx, unit_check: bool, georef_check: bool = True):
    """Open every source BEFORE anything is written, and refuse a federation
    whose sources (or target ctx) disagree on the schema or the
    georeference."""
    import ifcopenshell
    opened = []
    for src_path, name in sources:
        src = ifcopenshell.open(str(src_path))
        if unit_check and not _length_unit_is_metre(src):
            raise ValueError(
                f"{src_path}: length unit is not SI metre — a federation cannot "
                "silently rescale geometry")
        if georef_check:
            why = _georef_mismatch(src, ctx)
            if why:
                raise ValueError(
                    f"{src_path}: georeference does not match the federation "
                    f"ctx ({why}). federate does not reproject; re-emit the "
                    "source on the shared base point, or pass "
                    "georef_check=False if that is deliberate.")
        opened.append((Path(src_path), name, src))
    schemas = {_schema_of(src) for _p, _n, src in opened}
    if len(schemas) > 1:
        detail = ", ".join(f"{p.name}: {_schema_of(s)}" for p, _n, s in opened)
        raise MixedSchemaError(
            f"federate: sources mix IFC schemas ({detail}). An entity cannot be "
            "copied across schemas; re-emit every source with one "
            "project.schema (IFC4X3_ADD2 to keep facility trees, IFC4 for "
            "mainstream viewers).")
    want = str(ctx.schema).upper()
    if schemas and schemas != {want}:
        raise MixedSchemaError(
            f"federate: the sources are {schemas.pop()} but the federation "
            f"ctx.schema is {ctx.schema}; give the target ctx the sources' "
            "schema.")
    if georef_check:
        _check_georef(opened, ctx)
    return opened


def _spatial_children(ent) -> list:
    return [c for r in ent.IsDecomposedBy or () for c in r.RelatedObjects
            if c.is_a("IfcSpatialElement")]


def _fold_spatial(tgt, keep, dup) -> int:
    """Move everything `dup` holds onto `keep` (same class and name) and
    remove `dup`: contained products, non-spatial aggregates, and child parts,
    which fold recursively into a same-named child of `keep` or are
    re-aggregated under it. Returns the number of spatial entities removed."""
    import ifcopenshell.api
    import ifcopenshell.util.element
    import ifcopenshell.util.placement
    import numpy as np
    kp, dp = keep.ObjectPlacement, dup.ObjectPlacement
    if kp is not None and dp is not None and not np.allclose(
            ifcopenshell.util.placement.get_local_placement(kp),
            ifcopenshell.util.placement.get_local_placement(dp)):
        raise ValueError(f"merge_facilities: {dup.is_a()} {dup.Name!r} is placed "
                         "differently in two sources; cannot merge")
    removed = 0
    mine = {(c.is_a(), c.Name): c for c in _spatial_children(keep)}
    for child in _spatial_children(dup):
        twin = mine.get((child.is_a(), child.Name))
        if twin is not None:
            if getattr(twin, "PredefinedType", None) != getattr(child, "PredefinedType", None):
                raise ValueError(f"merge_facilities: part {child.Name!r} has two "
                                 "different predefined types")
            removed += _fold_spatial(tgt, twin, child)
        else:
            ifcopenshell.api.run("aggregate.assign_object", tgt, products=[child],
                                 relating_object=keep)
            mine[(child.is_a(), child.Name)] = child
    for rel in (list(dup.ContainsElements or ())
                + list(getattr(dup, "ReferencesElements", None) or ())):
        rel.RelatingStructure = keep
    others = [o for r in dup.IsDecomposedBy or () for o in r.RelatedObjects
              if not o.is_a("IfcSpatialElement")]
    if others:
        ifcopenshell.api.run("aggregate.assign_object", tgt, products=others,
                             relating_object=keep)
    for rel in list(dup.Decomposes or ()):
        rest = [o for o in rel.RelatedObjects if o != dup]
        if rest:
            rel.RelatedObjects = rest
        else:
            tgt.remove(rel)
    if dp is not None and kp is not None:
        for pl in list(tgt.get_inverse(dp)):
            if pl.is_a("IfcLocalPlacement") and pl.PlacementRelTo == dp:
                pl.PlacementRelTo = kp
    for rel in list(tgt.get_inverse(dup)):
        if rel.is_a("IfcRelationship"):
            tgt.remove(rel)
    tgt.remove(dup)
    if dp is not None and not tgt.get_total_inverses(dp):
        ifcopenshell.util.element.remove_deep2(tgt, dp)
    return removed + 1


def _host_cuts(f, ctx) -> tuple[int, list[str]]:
    """#209: each cut a source wrote unhosted, naming a host it did not
    hold (emit_ifc.UNHOSTED_SET), voids that host when exactly one element
    of the federated file has its Name: it is rewritten as the class and
    predefined type it records (its GlobalId kept), taken out of the
    spatial tree (a feature hangs off its host), related by
    IfcRelVoidsElement, and its quantities placed as a hosted cut's are,
    the same values. A cut whose host is still missing is left as it is;
    one whose host is ambiguous too, and is warned of. Returns (cuts
    hosted, warnings)."""
    import ifcopenshell.api
    import ifcopenshell.util.element as ue
    import ifcopenshell.util.placement as up
    import numpy as np

    from bimforge.author.emit_ifc import UNHOSTED_SET
    from bimforge.author.standard_qto import BIMFORGE_SET, place, write_set

    if not _is_4x3(f):
        return 0, []
    n, notes = 0, []
    for cut in list(f.by_type("IfcProduct")):
        rec = ue.get_pset(cut, UNHOSTED_SET)
        if not rec or not rec.get("VoidsHost"):
            continue
        name = rec["VoidsHost"]
        hosts = [e for e in f.by_type("IfcElement") if e.Name == name
                 and not e.is_a("IfcFeatureElement") and e != cut]
        if len(hosts) != 1:
            if hosts:
                notes.append(f"{cut.Name!r} voids {name!r}, which names "
                             f"{len(hosts)} elements of the federated file: "
                             f"left unhosted")
            continue
        where = up.get_local_placement(cut.ObjectPlacement)
        qto = next((f.by_id(v["id"]) for k, v in ue.get_psets(
            cut, qtos_only=True).items() if k == BIMFORGE_SET), None)
        computed = ([(q.is_a(), q.Name, q[3]) for q in qto.Quantities]
                    if qto else [])
        formula = next((q.Formula for q in (qto.Quantities if qto else ())
                        if q.Name == "GrossVolume"), None)
        ifcopenshell.api.run("pset.remove_pset", f, product=cut,
                             pset=f.by_id(rec["id"]))
        if qto:
            ifcopenshell.api.run("pset.remove_pset", f, product=cut, pset=qto)
        gid = cut.GlobalId
        cut = ifcopenshell.api.run("root.reassign_class", f, product=cut,
                                   ifc_class=rec.get("IfcClass")
                                   or "IfcEarthworksCut",
                                   predefined_type=rec.get("PredefinedType"))
        cut.GlobalId = gid
        # the EXCAVATION an unhosted dig is written with goes; a USERDEFINED
        # cut takes back the custom type it recorded (CorrectPredefinedType)
        cut.ObjectType = (rec.get("ObjectType")
                          if rec.get("PredefinedType") == "USERDEFINED"
                          else None)
        if cut.ContainedInStructure:
            ifcopenshell.api.run("spatial.unassign_container", f,
                                 products=[cut])
        rel = ifcopenshell.api.run("feature.add_feature", f, feature=cut,
                                   element=hosts[0])
        rel.GlobalId = ctx.guid(f"federated/voids/{gid}")
        if not np.allclose(up.get_local_placement(cut.ObjectPlacement),
                           where):
            raise AssertionError(f"{cut.Name!r}: hosting moved it")
        placed = place(f.schema_identifier, cut.is_a(), computed,
                       volume_formula=formula, label=cut.Name)
        for set_name, rows in placed.items():
            new = write_set(f, cut, set_name, rows)
            new.GlobalId = ctx.guid(f"federated/voids/{gid}/{set_name}")
            for r in new.DefinesOccurrence:
                r.GlobalId = ctx.guid(f"federated/voids/{gid}/{set_name}/rel")
        n += 1
    return n, notes


def _merge_same_facilities(tgt, facilities) -> int:
    """Fold facilities of one class and name into the first, in source order.
    Not the site's child order: that follows entity numbers, which any change
    in what a source writes reshuffles, and the facility kept keeps its
    GlobalIds."""
    first: dict = {}
    removed = 0
    for fac in facilities:
        if not fac.is_a("IfcFacility") or fac.is_a("IfcBuilding"):
            continue
        key = (fac.is_a(), fac.Name)
        if key in first:
            removed += _fold_spatial(tgt, first[key], fac)
        else:
            first[key] = fac
    return removed


def federate(sources, out_path: str, ctx, *, unit_check: bool = True,
             merge_facilities: bool = False,
             georef_check: bool = True) -> FederationResult:
    """Merge co-registered source IFCs into one federated file at `out_path`.

    `sources` is a list of ``(ifc_path, storey_name)``; each source's products
    land under a storey of that name — or, for an IFC4X3 source written with
    a facility tree (#318), its facility subtree is carried under the target
    IfcSite (the name then only namespaces its GlobalIds). `ctx` is the
    ProjectContext for the federated file — its base point, guid_ns and
    schema, which must match the sources'. Returns a FederationResult.

    `merge_facilities`: sources that describe one facility (same class and
    name, e.g. a bridge and the bridge's earthwork modelled apart) become one
    facility, their part trees merged by part name, the first source's
    GlobalIds kept. Off: every source's facility is carried as its own.

    A source's TERRAIN whose Name, ObjectType or Description reads as a
    design grade (FG, finished grade, proposed, design, subgrade) is
    warned of, and listed in the result's `warnings`: it will be read as
    the existing ground. It is never retagged.

    A dig one source wrote unhosted, naming ground another source holds
    (`Element.voids`, #209), is written as the IfcEarthworksCut it records,
    voiding that ground, when exactly one element has the host's Name
    (`_host_cuts`; counted in `hosted_cuts`).
    """
    import ifcopenshell

    from bimforge.author.emit_ifc import _pin_relationship_order, emit_ifc
    from bimforge.author.model import StructureModel

    opened = _open_sources(sources, ctx, unit_check, georef_check)
    identity = _identity(opened, merge_facilities)
    notes = [n for p, _n, src in opened
             for n in _design_grade_terrains(src, p.name)]
    for note in notes:
        warnings.warn(note, UserWarning, stacklevel=2)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    # the target opens as a plain Site > Building > Storey file: a ctx facility
    # is a property of the SOURCES' trees, not something to mint here.
    base_ctx = (dataclasses.replace(ctx, facility=None)
                if getattr(ctx, "facility", None) is not None else ctx)
    # no identity yet: it would shift the entity numbers the merged ids are
    # deduped by (_dedupe_nonproduct_globalids); written once merged
    emit_ifc(StructureModel(name="Federated Model", ctx=base_ctx),
             str(out_path), identify=False)
    f = ifcopenshell.open(str(out_path))
    site = f.by_type("IfcSite")[0]
    building = f.by_type("IfcBuilding")[0]
    placeholder = f.by_type("IfcBuildingStorey")[0]
    model_ctx = next(c for c in f.by_type("IfcGeometricRepresentationContext")
                     if not c.is_a("IfcGeometricRepresentationSubContext"))
    body_ctx = next((c for c in f.by_type("IfcGeometricRepresentationSubContext")
                     if c.ContextIdentifier == "Body"), model_ctx)

    result = FederationResult(warnings=notes)
    used_facility_path = False
    # one IfcAlignment per line: a source re-carrying a line an earlier one
    # carried (same name, frame and segments) is merged into it
    seen_alignments: dict = {}
    carried: list = []      # the sources' facilities, in source order
    for src_path, name, src in opened:
        if _uses_facility_tree(src):
            used_facility_path = True
            storey: list = []

            def make_storey(name=name, storey=storey):
                if not storey:
                    storey.append(_storey(f, ctx, building, name))
                return storey[0]

            n, facs, n_site, als = _merge_facility_source(
                f, src, name, ctx, site, make_storey, seen_alignments)
            carried += facs
            result.facilities += len(facs)
            result.site_products += n_site
        else:
            n, als = _merge_source(f, src, name,
                                   _storey(f, ctx, building, name), ctx, site,
                                   seen_alignments)
        _place_alignments(f, als, site, ctx)
        result.alignments += len(als)
        result.per_source[name] = n
        result.products += n

    if merge_facilities and used_facility_path:
        result.merged_facilities = _merge_same_facilities(f, carried)
        result.facilities = sum(1 for c in _spatial_children(site)
                                if c.is_a("IfcFacility") and not c.is_a("IfcBuilding"))
    # the placeholder storey emit_ifc opened the file with holds nothing
    placeholder_pl = placeholder.ObjectPlacement
    # the Building->storeys aggregation it sits in is shared with every real
    # storey _storey() assigned since: unassign only the placeholder, and
    # drop the rel only once it is empty (audit 0.2: WR41 orphaned storeys).
    for rel in list(placeholder.Decomposes or ()):
        rest = [o for o in rel.RelatedObjects if o != placeholder]
        if rest:
            rel.RelatedObjects = rest
        else:
            f.remove(rel)
    for rel in list(f.get_inverse(placeholder)):
        f.remove(rel)
    f.remove(placeholder)
    # ...and on the facility path, neither may the building: an empty
    # IfcBuilding beside the facilities is a navigation dead end.
    if used_facility_path and not any(
            r.RelatedObjects for r in building.IsDecomposedBy or ()):
        for rel in list(building.Decomposes or ()):
            rest = [o for o in rel.RelatedObjects if o != building]
            if rest:
                rel.RelatedObjects = rest
            else:
                f.remove(rel)
        for rel in list(building.IsDecomposedBy or ()):
            f.remove(rel)
        import ifcopenshell.util.element
        if placeholder_pl is not None and not f.get_total_inverses(
                placeholder_pl):
            ifcopenshell.util.element.remove_deep2(f, placeholder_pl)
        bpl = building.ObjectPlacement
        f.remove(building)
        if bpl is not None and not f.get_total_inverses(bpl):
            ifcopenshell.util.element.remove_deep2(f, bpl)
    # #209: a dig from one source voids its ground from another
    result.hosted_cuts, hosted_notes = _host_cuts(f, ctx)
    for note in hosted_notes:
        warnings.warn(note, UserWarning, stacklevel=2)
    result.warnings += hosted_notes
    # products, carried spatial elements and site products are re-localized
    # onto the target's placements, on either path, which strands the copies
    # of each source's site/building/storey placements; nothing references
    # them any more (bSI IFC106, #94). Removing one can strand its parent.
    import ifcopenshell.util.element
    while stranded := [pl for pl in f.by_type("IfcLocalPlacement")
                       if not f.get_total_inverses(pl)]:
        for pl in stranded:
            ifcopenshell.util.element.remove_deep2(f, pl)

    # each source brought its own copy of a document it shares with another
    # and of each sheet both cite (#208): one of each, the associations
    # pointed at it
    from bimforge.bim import documents
    documents.merge_copies(f)
    _dedupe_nonproduct_globalids(f, ctx)
    _assert_products_unique(f)
    # after the dedupe, so the declaration's id is not re-keyed with the rest
    _declare_types(f)
    result.merged_contexts = _unify_contexts(f, model_ctx, body_ctx)
    # the sources' fingerprints (C.16) hashed their own ids and placements,
    # which namespacing and containment changed: take them again here
    from bimforge.bim import fingerprint
    fingerprint.refresh(f, ctx.guid)
    # ifcopenshell.api's aggregate/containment usecases merge members through
    # Python set unions, so relationship member order is run-dependent; sort
    # them by GlobalId exactly as emit_ifc does (#318: byte-deterministic).
    _pin_relationship_order(f)
    result.storeys = len(f.by_type("IfcBuildingStorey"))
    from bimforge.bim import model_identity
    model_identity.write(f, identity, " + ".join(p.name for p, _n, _s in opened))
    from bimforge.bim.ifczip import write_ifc
    write_ifc(f, out_path)
    return result


def _identity(opened, merge_facilities: bool) -> dict:
    """The federation's canonical source (M.6): each source's label and
    BuildId (a file without one, its sha256), and how they were merged."""
    import hashlib

    from bimforge.bim import model_identity
    parts = []
    for path, name, src in opened:
        bid = (model_identity.read(src) or {}).get("BuildId")
        parts.append([name, bid or hashlib.sha256(path.read_bytes()).hexdigest()])
    return {"federate": parts, "merge_facilities": merge_facilities}
