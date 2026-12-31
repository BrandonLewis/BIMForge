"""Document references (#208): what an element cites, in IFC's own shape.

A plan sheet, a standard plan, a spec section, the file a surface or an
alignment was read from: one `IfcDocumentInformation` per document in the
file, one `IfcDocumentReference` per (document, sheet) shared by every
element that cites it, tied to the elements by `IfcRelAssociatesDocument`.

A citation (`Element.documents`, a spec's `documents:` rule) is

    {document, identification?, description?, location?, detail?}

- `document`: the document, as its Identification and Name (the plan set,
  "2025 Standard Plans", a spec book, "design.xml");
- `identification`: the sheet or detail number ("24", "D90"), the
  reference's Identification;
- `description`: the drawing code ("E-1"), the reference's Description;
- `location`: where the reference is (a file name or URI), its Location;
- `detail`: the detail cited on the sheet ("note 16"), the association's
  Description: one association per (reference, detail), so one reference
  serves every citation of its sheet;
- `basis`: why an automatic citation was made ("family class
  culvert-headwall-d90-type-ab", #239), the association's Name: one
  association per (reference, detail, basis). A spec's rules give none.

IFC4X3's IfcDocumentReference.WR1 forbids a Name on a reference that has a
ReferencedDocument (IFC4's is a XOR), so a reference carries none; and
IfcExternalReference.WR1 asks for an Identification, a Location or a Name,
so a citation with no sheet (a whole file) gives a `location`.

Each association's GlobalId is keyed by its reference, detail and basis,
`rel/IfcRelAssociatesDocument/IfcDocumentInformation:<document>/<sheet or
location>[/<detail>][/basis:<basis>]` (stable_ids' `_rel_key` for it), so a
rebuild writes the same ids and adding an element to one keeps its id.
"""
from __future__ import annotations

#: the keys a citation may carry
KEYS = ("document", "identification", "description", "location", "detail",
        "basis")


def _text(v):
    """A YAML value as text: a sheet number read as 24 is "24"."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError(f"{v!r} is not text")
    s = str(v).strip()
    return s or None


def parse_entry(entry, where: str) -> dict:
    """One citation, checked and normalized: every key of KEYS, text or
    None. Refused: not a mapping, an unknown key, no document, neither an
    identification nor a location."""
    if not isinstance(entry, dict):
        raise ValueError(f"{where}: a document citation is a mapping "
                         f"{{document, identification, ...}}, not {entry!r}")
    unknown = sorted(set(entry) - set(KEYS))
    if unknown:
        raise ValueError(f"{where}: unknown document keys {unknown} "
                         f"(a citation takes {', '.join(KEYS)})")
    try:
        out = {k: _text(entry.get(k)) for k in KEYS}
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None
    if out["document"] is None:
        raise ValueError(f"{where}: a citation names its document")
    if out["identification"] is None and out["location"] is None:
        raise ValueError(f"{where}: a citation of {out['document']!r} needs "
                         f"an identification or a location (the sheet, or "
                         f"the file it is)")
    return out


# ------------------------------------------------------------ spec rules
def parse_rules(data, where: str = "documents") -> list[tuple]:
    """A spec's `documents:` list, checked: [(regex, ifc_class or None,
    citation)]. Every rule whose `match` (an element-name regex, any
    case, as spatial_parts:) and `ifc_class` fit an element applies."""
    import re
    if data is None:
        return []
    if not isinstance(data, list):
        raise ValueError(f"{where}: must be a list of {{match, document, "
                         f"identification, ...}} rules")
    rules, msgs = [], []
    for i, r in enumerate(data):
        at = f"{where}[{i}]"
        if not isinstance(r, dict) or not r.get("match"):
            msgs.append(f"{at}: needs 'match', an element-name regex")
            continue
        try:
            re.compile(str(r["match"]))
        except re.error as exc:
            msgs.append(f"{at}: bad regex {r['match']!r} ({exc})")
            continue
        cite = {k: v for k, v in r.items() if k not in ("match", "ifc_class")}
        if "basis" in cite:
            # the basis says why a citation was made automatically (#239)
            msgs.append(f"{at}: 'basis' is the build's, not a rule's")
            continue
        try:
            rules.append((str(r["match"]), r.get("ifc_class"),
                          parse_entry(cite, at)))
        except ValueError as exc:
            msgs.append(str(exc))
    if msgs:
        raise ValueError(f"{where} invalid:\n  - " + "\n  - ".join(msgs))
    return rules


def apply_rules(model, rules) -> int:
    """Add each rule's citation to every element it matches (a citation the
    element already has is not repeated). Returns how many were added."""
    import re
    n = 0
    for el in model.elements:
        have = [parse_entry(d, el.name) for d in el.documents]
        for pattern, ifc_class, cite in rules:
            if ifc_class and ifc_class != el.ifc_class:
                continue
            if re.search(pattern, el.name, re.I) and cite not in have:
                el.documents.append(dict(cite))
                have.append(cite)
                n += 1
    return n


# ----------------------------------------------------------------- write
def _same(value, kept, what: str):
    if value is not None and kept is not None and value != kept:
        raise ValueError(f"{what}: {kept!r} and {value!r}")


def _reference_label(cite: dict) -> str:
    return cite["identification"] or cite["location"]


def _information(f, document: str):
    for d in f.by_type("IfcDocumentInformation"):
        if d.Identification == document and not d.Revision:
            return d
    return f.create_entity("IfcDocumentInformation",
                           Identification=document, Name=document)


def _reference(f, info, cite: dict):
    for r in info.HasDocumentReferences or ():
        if cite["identification"] is not None:
            if r.Identification == cite["identification"]:
                return r
        elif r.Identification is None and r.Location == cite["location"]:
            return r
    return f.create_entity("IfcDocumentReference",
                           Identification=cite["identification"],
                           Location=cite["location"],
                           Description=cite["description"],
                           ReferencedDocument=info)


def rel_key(ref, detail: str | None, basis: str | None = None) -> str:
    """The key an association's GlobalId is made from."""
    from bimforge.bim.stable_ids import _ref
    return "/".join(["rel", "IfcRelAssociatesDocument", _ref(ref)]
                    + ([detail] if detail else [])
                    + ([f"basis:{basis}"] if basis else []))


def write(f, cited, guid) -> list:
    """Write `cited`, [(product, citation)], into `f`: one information per
    document, one reference per (document, sheet), one association per
    (reference, detail, basis) relating every product citing it, each found in
    `f` first when an earlier write left one (a product is added to it).
    `guid(key)` makes an association's GlobalId. A sheet given two drawing
    codes or two locations is refused. Returns the associations written
    or added to."""
    from bimforge.bim.stable_ids import foreign
    refs: dict = {}         # (document, sheet label) -> merged citation
    # (document, sheet label, detail, basis) -> [products]
    by_rel: dict = {}
    for product, cite in cited:
        cite = parse_entry(cite, getattr(product, "Name", None) or "element")
        key = (cite["document"], _reference_label(cite))
        kept = refs.setdefault(key, dict(cite))
        for attr in ("description", "location", "identification"):
            _same(cite[attr], kept[attr],
                  f"{cite['document']} {key[1]} is given two {attr}s")
            kept[attr] = kept[attr] or cite[attr]
        by_rel.setdefault(key + (cite["detail"], cite["basis"]),
                          []).append(product)
    out = []
    for key in sorted(by_rel, key=lambda k: tuple(x or "" for x in k)):
        cite = refs[key[:2]]
        info = _information(f, cite["document"])
        ref = _reference(f, info, cite)
        for attr, ifc in (("description", "Description"),
                          ("location", "Location")):
            _same(cite[attr], getattr(ref, ifc),
                  f"{cite['document']} {key[1]} is given two {attr}s")
            if getattr(ref, ifc) is None and cite[attr] is not None:
                setattr(ref, ifc, cite[attr])
        detail, basis = key[2], key[3]
        products = list({p.id(): p for p in by_rel[key]}.values())
        rel = next((r for r in ref.DocumentRefForObjects or ()
                    if (r.Description or None) == detail
                    and (r.Name or None) == basis and not foreign(r)),
                   None)
        if rel is None:
            rel = f.create_entity("IfcRelAssociatesDocument",
                                  GlobalId=guid(rel_key(ref, detail, basis)),
                                  Name=basis, Description=detail,
                                  RelatedObjects=products,
                                  RelatingDocument=ref)
        else:
            have = {o.id() for o in rel.RelatedObjects}
            rel.RelatedObjects = list(rel.RelatedObjects) + [
                p for p in products if p.id() not in have]
        out.append(rel)
    return out


# ------------------------------------------------------------------ read
def read(element) -> list[dict]:
    """What `element` cites, in either shape: a reference (this module's)
    or a document associated directly (bimforge.bim.checks' sheet).
    {document, identification, description, location, detail, basis,
    revision, reference}, sorted."""
    out = []
    for rel in getattr(element, "HasAssociations", None) or ():
        if not rel.is_a("IfcRelAssociatesDocument"):
            continue
        doc = rel.RelatingDocument
        if doc is None:
            continue
        if doc.is_a("IfcDocumentReference"):
            info = doc.ReferencedDocument
            out.append({"document": info.Identification if info else None,
                        "identification": doc.Identification,
                        "description": doc.Description,
                        "location": doc.Location,
                        "detail": rel.Description,
                        "basis": rel.Name,
                        "revision": info.Revision if info else None,
                        "reference": True})
        else:
            out.append({"document": doc.Identification,
                        "identification": None,
                        "description": doc.Description,
                        "location": getattr(doc, "Location", None),
                        "detail": rel.Description,
                        "basis": rel.Name,
                        "revision": doc.Revision,
                        "reference": False})
    return sorted(out, key=lambda d: tuple(str(v or "") for v in d.values()))


# ------------------------------------------------------------ federation
def _scalar_key(ent) -> tuple:
    """`ent`'s attributes, an entity by its id: what makes two copies one."""
    out = []
    for i in range(len(ent)):
        v = ent[i]
        if hasattr(v, "id"):
            v = ("#", v.id())
        elif isinstance(v, tuple):
            v = tuple(("#", x.id()) if hasattr(x, "id") else x for x in v)
        out.append(v)
    return (ent.is_a(), tuple(out))


def _merge(f, cls: str) -> int:
    import ifcopenshell.util.element as eu
    kept: dict = {}
    n = 0
    for ent in sorted(f.by_type(cls), key=lambda e: e.id()):
        key = _scalar_key(ent)
        first = kept.setdefault(key, ent)
        if first.id() == ent.id():
            continue
        for inv in f.get_inverse(ent):
            eu.replace_attribute(inv, ent, first)
        f.remove(ent)
        n += 1
    return n


def merge_copies(f) -> int:
    """Merge the copies of one document, and of one reference, that several
    federated sources each brought: kept is the first (by entity number),
    the others' references and associations pointed at it, and they go.
    Documents first, so two references to one document then compare equal.
    Entities compared by id(): ifcopenshell gives a new wrapper on each
    access. Returns how many went."""
    return (_merge(f, "IfcDocumentInformation")
            + _merge(f, "IfcDocumentReference"))
