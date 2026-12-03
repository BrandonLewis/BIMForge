"""Each element's fingerprint: `BIMForge_Fingerprint` (C.16).

`est-bim build` writes one property set on every IfcElement it emits, so a
file that comes back (`est-bim schedule --returned`, #83) shows by itself
which of our elements another tool changed. Comparing the returned file with
a rebuild cannot: a spec changed since the file was issued changes the
rebuild too, and would read as a downstream edit.

- `Attributes`: the element's own attributes (Name, ObjectType, Tag,
  PredefinedType, ...) and the types it is typed by;
- `Placement`: its object placement, down to the placement of the product
  it is placed relative to (that product's GlobalId, not its placement, so
  moving a storey changes nothing below it);
- `Shape`: its representation, every item by value;
- `Sets`: the property and quantity sets named in `Covers`, by value;
- `Covers`: the names of the sets of ours the element had when the
  fingerprint was written. A set one of our later steps adds (the stations'
  `BIMForge_LinearReference`) or another tool adds is not covered, so
  adding one is not an edit; changing or removing a covered one is;
- `Method`: how the hashes are taken, so a reader can refuse a method it
  does not know.

Each hash is the first 16 hex digits of a sha256 over the canonical text of
the entities, GlobalIds standing for rooted entities, OwnerHistory left out,
a representation context by its type and identifier, and every real rounded
to 6 decimals, so a file written and read back by another IFC tool keeps its
fingerprint.
"""
from __future__ import annotations

import hashlib

PSET = "BIMForge_Fingerprint"
METHOD = "bimforge-fingerprint/1"
PARTS = ("Attributes", "Placement", "Shape", "Sets")
_SKIP = {"GlobalId", "OwnerHistory", "ObjectPlacement", "Representation"}


def _real(v: float) -> str:
    return repr(round(v, 6) + 0.0)                # + 0.0: no "-0.0"


class _Canon:
    """Canonical text of entity graphs, each entity's digest kept so a
    shared point or profile is taken once."""

    def __init__(self):
        self.memo: dict[int, str] = {}

    def value(self, v) -> str:
        import ifcopenshell
        if isinstance(v, ifcopenshell.entity_instance):
            if v.id() == 0:                       # a typed value in a select
                return f"{v.is_a()}({self.value(v.wrappedValue)})"
            if v.is_a("IfcRoot"):
                return "#" + v.GlobalId
            if v.is_a("IfcRepresentationContext"):
                return f"ctx:{v.is_a()}:{v.ContextType}:{v.ContextIdentifier}"
            if v.is_a("IfcObjectPlacement"):
                owner = getattr(v, "PlacesObject", None) or ()
                if owner:
                    return "at#" + owner[0].GlobalId
            return self.entity(v)
        if isinstance(v, (tuple, list)):
            return "(" + ",".join(self.value(x) for x in v) + ")"
        if isinstance(v, float):
            return _real(v)
        if v is None:
            return "$"
        return repr(v)

    def entity(self, ent, skip: set | None = None) -> str:
        key = ent.id()
        if skip is None and key in self.memo:
            return self.memo[key]
        if skip is None:
            self.memo[key] = "@cycle"
        parts = [ent.is_a()]
        for i in range(len(ent)):
            name = ent.attribute_name(i)
            if name == "OwnerHistory" or (skip and name in skip):
                continue
            parts.append(f"{name}={self.value(ent[i])}")
        text = _digest("|".join(parts))
        if skip is None:
            self.memo[key] = text
        return text


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _sets(product) -> dict:
    """{name: set} of the property and quantity sets of ours on `product`,
    the fingerprint's own left out."""
    from bimforge.bim.stable_ids import foreign
    out = {}
    for rel in getattr(product, "IsDefinedBy", None) or ():
        if not rel.is_a("IfcRelDefinesByProperties"):
            continue
        defs = rel.RelatingPropertyDefinition
        for d in defs if isinstance(defs, tuple) else (defs,):
            if d is None or foreign(d) or d.Name == PSET:
                continue
            out[d.Name] = d
    return out


def _set_body(canon: _Canon, d) -> str:
    """A set by its contents: its own attributes but its id."""
    return canon.entity(d, skip={"GlobalId"})


def compute(product, covers: list[str] | None = None) -> dict:
    """The fingerprint's parts for `product`, over the sets named in
    `covers` (all of ours when None). A covered set the product no longer
    has hashes as missing."""
    canon = _Canon()
    sets = _sets(product)
    names = sorted(sets) if covers is None else list(covers)
    types = sorted(r.RelatingType.GlobalId
                   for r in getattr(product, "IsTypedBy", None) or ()
                   if r.RelatingType is not None)
    shape, place = product.Representation, product.ObjectPlacement
    return {
        "Attributes": _digest(canon.entity(product, skip=_SKIP)
                              + "|types=" + ",".join(types)),
        "Placement": _digest("$" if place is None else canon.entity(place)),
        "Shape": _digest("$" if shape is None else canon.entity(shape)),
        "Sets": _digest("|".join(
            f"{n}={_set_body(canon, sets[n]) if n in sets else '$missing'}"
            for n in names)),
        "Covers": names,
    }


def write(f, product, guid) -> None:
    """Write `product`'s fingerprint set. `guid(key)` gives a stable
    GlobalId; the set is keyed `pset/<product id>/BIMForge_Fingerprint`
    and its relationship by the set, as the other keyed sets are."""
    import ifcopenshell.api
    fp = compute(product)
    props = {p: f.create_entity("IfcIdentifier", fp[p]) for p in PARTS}
    props["Covers"] = f.create_entity("IfcText", ",".join(fp["Covers"]))
    props["Method"] = f.create_entity("IfcLabel", METHOD)
    pset = ifcopenshell.api.run("pset.add_pset", f, product=product, name=PSET)
    ifcopenshell.api.run("pset.edit_pset", f, pset=pset, properties=props)
    pset.GlobalId = guid(f"pset/{product.GlobalId}/{PSET}")
    for rel in pset.DefinesOccurrence or ():
        rel.GlobalId = guid(f"rel/IfcRelDefinesByProperties/{pset.GlobalId}")


def read(product) -> dict | None:
    """The fingerprint written on `product`, or None when it has none."""
    for rel in getattr(product, "IsDefinedBy", None) or ():
        if not rel.is_a("IfcRelDefinesByProperties"):
            continue
        d = rel.RelatingPropertyDefinition
        if getattr(d, "Name", None) != PSET or not d.is_a("IfcPropertySet"):
            continue
        out = {p.Name: getattr(p.NominalValue, "wrappedValue", None)
               for p in d.HasProperties
               if p.is_a("IfcPropertySingleValue")}
        covers = out.get("Covers") or ""
        out["Covers"] = [c for c in covers.split(",") if c]
        return out
    return None


def changes(product) -> list[str] | None:
    """What changed on `product` since its fingerprint was written: a list
    of PARTS names (empty when nothing did), or None when it has no
    fingerprint or one taken by a method this bimforge does not know."""
    stored = read(product)
    if stored is None or stored.get("Method") != METHOD:
        return None
    now = compute(product, stored["Covers"])
    return [p for p in PARTS if stored.get(p) != now[p]]
