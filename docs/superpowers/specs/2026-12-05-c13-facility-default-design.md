# C.13: the IFC4X3 facility tree by default

ROADMAP C.13. Since #130 (0.1.133) every shipped example and conformance spec declares its `project.facility`. On IFC4X3, a spec with no facility still gets IfcSite > IfcBuilding > IfcBuildingStorey, even for a bridge. buildingSMART certifies importers on "spatial breakdown", and its certification scenes put a bridge under IfcBridge > IfcBridgePart and a road under IfcRoad > IfcRoadPart.

This change makes each family declare the facility it is built as, with default parts. `est-bim build` writes that default when the spec names no facility. `project.facility: building` asks for the old tree by name. IFC4 builds are unchanged.

A map of how a spec becomes the IFC4X3 tree, reviewed with the user on 2026-12-05: https://claude.ai/artifact/9c8xQU2y8cNFczWQdSPhK7

## Decisions (2026-12-05, with the user)

- Every shipped family declares a default. demo-box, pipe-supports and spillway, which have no civil facility class, default to the generic `IfcFacility`. On IFC4X3 the building tree is written only when a spec asks for it.
- The opt-out is `project.facility: building`. It is a new `kind` beside bridge, road, railway, marine, facility and site, and it writes today's Building > Storey tree. `none` was rejected because you get a building, not nothing.
- Alignments are unchanged. A top-level IfcAlignment stays aggregated to the IfcProject and referenced in the IfcSite. `IfcRelPositions` (`bimforge/bim/linear_ref.py`) still positions every element with a body on its alignment, plus each facility whose elements are mostly on it. A facility written by default is positioned like a declared one, and needs no new code.

## 1. The `building` kind

`spatial.FACILITY_KINDS` gains `"building": (None, None)`, so `kind: building` is a known kind. `Facility.is_building` is true for it.

- `emit_ifc._effective_facilities` maps a `building` facility to `None` (the building path) on every schema. Under IFC4 it prints no note, because a building is what IFC4 writes anyway. It keeps the existing note when elements carry a `spatial_part`.
- `name` and `predefined_type` are refused on `kind: building`, with an error naming the key: the building takes the model's name and has no enum here. A bare `facility: building` is the expected form.
- `spec_schema` and `spec.schema.json` gain the kind (regenerate with `python scripts/spec_schema.py`).
- `federate` needs no change, because a `building` source is a building/storey source.

## 2. A family declares its default

A family is a builder function in the registry (`_shipped()`, entry points, `--family-path` folders). The default is declared on the builder, so a family from outside the package declares it the same way:

```python
from bimforge.author.spatial import facility_default

@facility_default("bridge", predefined_type="GIRDER", parts=_bridge_parts)
def build(params, ctx, ...):
    ...
```

- `spatial.facility_default(kind, *, predefined_type=None, parts=None)` returns a decorator. It sets `builder.facility_default = FacilityDefault(kind, predefined_type, parts)`. `kind` is checked against `FACILITY_KINDS` when the decorator runs, and `building` is refused there: a family declares no default to get the building tree.
- `parts` is `None`, a list of rule mappings (the `spatial_parts:` shape, parsed by `parse_rules`), or a callable `parts(model) -> list of rule mappings` for a family whose parts depend on what it built.
- `registry.facility_default(builder) -> FacilityDefault | None` reads the attribute with `getattr(..., None)`, so a family that declares nothing keeps the building tree.

## 3. When the default applies

All in `registry.build_from_spec`, which is the only path that knows the family. A model built in Python and passed to `emit_ifc` stays opt-in, exactly as today.

1. Before the family builds (`registry.facility_default_ctx`), if `ctx.facility is None`, the schema has facilities (`schema_has_facilities`) and the family declares a default, the context the family is built with gets `Facility(kind, name=ctx.name, predefined_type=...)`: the facility is named for the project, not the family (the user's call after #166; a declared facility with no name still takes the model's). It is set before the build, not after, so the geometry a family sweeps with `origin=ctx` and the alignments it declares hold one context (`emit_alignment` keys alignments on it; a context replaced after the build would write an alignment twice, #166 review).
2. Parts, first source wins. Each step fills only elements with no `spatial_part` yet, as `apply_spatial_parts` already does:
   1. the family setting `Element.spatial_part` itself;
   2. the spec's `spatial_parts` (already applied before `pc_mod.apply`);
   3. the paycodes' `spatial_parts` (inside `pc_mod.apply`);
   4. **new:** the family default's `parts`, applied right after `pc_mod.apply` (`registry.apply_facility_default`) to wholes only (not `Element.part_of` members, which are contained through their whole), and only when step 1 set the facility. A spec that declares its own facility, even of the same kind, gets no default parts. It is taking the tree into its own hands, and a bridge's part types mean nothing under an IfcRoad.
3. A spec on IFC4 is untouched. `_effective_facilities` would ignore the default anyway, and setting none keeps the IFC4 note from firing on every IFC4 build.

`build_from_spec` logs one line to stderr when it applies a default, e.g. `note: no project.facility; family bridge-standard writes IfcBridge GIRDER (set project.facility: building for the IfcBuilding tree)`. This is the only notice a user with an existing spec gets that their tree changed.

## 4. The defaults

Taken from what the shipped examples declare today, so an example built without its `facility` key comes out as it does with it.

| Family | Default facility | Default parts |
|---|---|---|
| `bridge-standard` | bridge, GIRDER | computed: Superstructure (superstructure, diaphragm); Substructure > Abutment 1, Bent 2 ... Bent n (PIER), Abutment n+1 (ABUTMENT), from the element name prefixes `A<i> ` / `B<i> ` |
| `approach-slab` | bridge | Abutment 1 (ABUTMENT), all elements |
| `culvert-wingwall` | bridge, CULVERT | computed: one `Wingwall <tag>` part (ABUTMENT) per wingwall tag the model built |
| `box-culvert` | bridge, CULVERT | none |
| `tubular-handrail`, `concrete-barrier-842` | bridge | Surface structure (SURFACESTRUCTURE), all elements |
| `standard-plan`, `culvert-headwall`, `pipe-headwall`, `headwall-926`, `concrete-barrier-732sw` | road | Roadside (ROADSIDE, usage LATERAL), all elements |
| `road-corridor` | road | none |
| `demo-box`, `pipe-supports`, `spillway` | facility | none |

The computed parts come from the built model's element names, not from `params`, so they follow whatever the family actually built. A family default may name a different facility from the example that ships with it. The example's own `facility` always wins.

Before touching `culvert-headwall` (D90), message a-10, who is working in that family (P.13 part 2, per the lead, m-1288). Only the one-line decorator is added there.

## 5. What changes for whom

- **Shipped examples and conformance specs:** nothing. Each declares its facility, so the default never applies. `test_example_globalids`, the golden digests and the readiness grid hold.
- **A user's spec with no facility, on IFC4X3:** the IfcBuilding and IfcBuildingStorey are replaced by the family's facility and parts. Element GlobalIds are unchanged. The spatial entities are new (facility and part ids are keyed by name), and the containment rels change with them. Swept roots that follow them in file order may renumber. The CHANGELOG says so under a "For every IFC reader" note, and the release notice gives `facility: building` as the way to keep the old tree. ProjectCommand is told before the release.
- **IFC4 specs:** nothing.

## 6. Testing

- `spatial`: `building` is a kind. `Facility.from_spec("building")` builds one, and with `name` or `predefined_type` it is refused. The decorator refuses an unknown kind and `building`. `parts` accepts a list or a callable.
- `facility: building` on IFC4X3 writes Site > Building > Storey with every root's GlobalId and class the same as a no-facility build of the same example with no family default (the old behaviour).
- For every shipped example: built with its `project.facility` removed on IFC4X3, the file's spatial tree (classes, PredefinedTypes, part names and usage types, nesting, and each element's container, by element GlobalId) equals the tree built with it. The facility's own Name is not compared: the example names it, the default takes the project's name. This is the test that the defaults table matches the examples. It covers the computed parts for bridge-standard and culvert-wingwall.
- Precedence:
  - a spec `spatial_parts` rule beats the default for the elements it matches, and the default fills the rest;
  - a paycodes rule does the same;
  - a spec declaring `facility: bridge` on a bridge family gets no default parts.
- IFC4: a spec with no facility writes the building tree and prints no facility note.
- An external family with no `facility_default` (a `--family-path` fixture) keeps the building tree on IFC4X3.
- The one-line note is printed when a default applies, and only then.
- Element GlobalIds of a no-facility spec are unchanged by the default (one example, its facility removed, built on main and on the branch).
- `IfcRelPositions` lists the default facility for an example on an alignment (bridge-standard, its facility removed).
- `spec.schema.json` is current (`scripts/spec_schema.py --check`). `deorg_scan.py` is clean.

## Not in scope

- Referencing an alignment from the facility with `IfcRelReferencedInSpatialStructure`. IfcRelPositions already ties the facility to its line.
- Changing any example's declared facility or parts.
- Making `emit_ifc` itself apply defaults to a model built in Python.
- L.6 (locations), which builds on this.
