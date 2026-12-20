# Two materials in one place (G.2): design

Date: 2026-12-17. Roadmap row G.2.

## Goal

No check finds two elements occupying the same space. That is how a headwall's double-counted concrete passed (10.134 against 9.967 cy, #24). G.2 adds one: two materials may not stand in the same place at the same time, unless one is embedded in the other.

The check must not break earthwork or structures that are modelled correctly. It exists to make better models and to find the issues in the ones we have.

## What overlaps naturally

A survey of every shipped example measured the common volume of every pair of bodies whose bounding boxes meet.

| Kind | Examples | Share of the smaller body |
|---|---|---|
| Steel embedded in concrete | rebar, tie rods, sleeves, bolts, couplers, anchor and shear plates (B9, wingwall, pipe supports) | up to 100% |
| Steel partly embedded | anchor bolt in footing and grout pad, edge angle in slab | 8 to 80% |
| Threaded parts | nut on rod, bolt in coupler, rod through plate | 9 to 19% |
| Bar through bar | B9 ties against main bars, #10 against #10 | 20 to 44% |
| Concrete against concrete at a joint | bridge pier cap and superstructure (1.03 m³, about 1.35 cy), backwall and superstructure (15%), D90 footing and wing, D90 wing and barrier rail, spillway footing and chute slab (1.47 m³) | |
| Catalog alternatives placed together | pipe headwall HW2/HW3, box culvert C1/C2, wingwall WW1/WWW | 88 to 100% |

Structure earthwork is safe by construction:

- Cuts are earth to be dug, and a cut voids the ground it is dug from.
- Backfill is computed as the pit minus every body standing in it (`author.backfill`).
- Lifts replace their parent element and touch each other only along shared planes, which have no volume.

The road corridor was not: its courses could not be measured in that survey (the IFC draws them open), and once the gate measured them on BIMForge's own meshes they shared up to 10.5 cf a station with the fill. Between stations the fill split each twisted subgrade quad on a diagonal while the courses fanned it through its centre; on curves and superelevation transitions the two surfaces parted by a pyramid A·h/3, an overlap on one side and a gap on the other. G.2 fixes it: the fill's top follows the courses' own triangles, subdivided so DEM ground is still read across the lane.

Bar through bar and concrete against concrete are defects. The rest are not.

## The rule

A pair is judged in this order. The first step that decides it wins.

### 1. What the file declares (the IFC way)

IFC has relationships that state an overlap is intended. They decide first:

| Declared in IFC | Effect |
|---|---|
| `IfcRelVoidsElement` | the voiding element (a cut, an opening) removes material and is never checked |
| `IfcRelAggregates` | an element is never checked against its own parts or its whole |
| `IfcRelInterferesElements` | the two elements are meant to overlap: allowed (`ImpliedOrder` says which gives way; the check only needs that the pair is declared) |
| `IfcRelConnectsWithRealizingElements` | a realizing element (a bolt, a coupler, an insert) may overlap each element of the connection it realizes |
| `Status` in the element's `Pset_*Common` | with no schedule: an element that is `DEMOLISH` may overlap one that is `NEW` or `TEMPORARY`. `EXISTING` against `NEW` stays a finding: both stand at the end |
| a schedule (`IfcTask`, `IfcRelAssignsToProduct`) | a pair whose life spans never share a day is allowed (part 2). When a schedule moves both elements, it governs and `Status` is not read |

### 2. The fallback: roles

A pair the file declares nothing about is judged by roles. Today that is every pair in BIMForge's own files, which write only the voids and the aggregates (see "What BIMForge writes" below).

Each element takes one role:

| Role | Which elements |
|---|---|
| `void` | IfcEarthworksCut, IfcOpeningElement, IfcVoidingFeature, IfcVirtualElement, any element whose `body` is not `solid` (a surface: TERRAIN, a design grade) |
| `bar` | IfcReinforcingBar, IfcReinforcingMesh, IfcTendon |
| `fastener` | IfcMechanicalFastener, IfcFastener, IfcDiscreteAccessory (bolts, nuts, couplers, inserts) |
| `host` | material category `concrete` (concrete, grout, mortar, CDF, slurry: `ifc_styles.material_category`) |
| `steel` | material category `steel` or `aluminium`, not a bar or fastener (plates, angles, sleeves, a trash rack) |
| `solid` | everything else (earth, fill, courses, stone, wood, a material not named) |

`void` elements are never checked, even when no `IfcRelVoidsElement` names them (a surface has no volume). For every other pair, the overlap is allowed when:

- one is `host` and the other is `bar`, `fastener` or `steel` (embedded), or
- one is `fastener` and the other is `bar`, `fastener` or `steel` (threaded or inserted).

Every other pair is a finding, including bar against bar, host against host, steel against steel, and any pair with a `solid`.

An overlap counts when the common volume exceeds 0.001 cf and 0.1% of the smaller body. Bodies that only touch along a face give about zero.

## Where it runs

### 1. The build gate (`run_post`)

A new module `bimforge/bim/overlap.py` (beside `validate`, which calls it too). Its pure functions:

- `role(ifc_class, category, surface) -> str`: the role table, from the IFC class, the `IfcMaterial.Category` and whether the body is a surface.
- `allowed_by_role(role_a, role_b) -> bool`: the role rule.
- `judge(...)`: why a pair may overlap (step 1, then the roles), or None for a finding.
- `Declared`: the declared pairs and states of step 1, as sets: voiding elements, part-whole pairs, interfering pairs, realizing-to-connected pairs, `Status` by element. `declared_of` fills one from the file, and `find_overlaps` does not know where it came from.
- `find_overlaps(items, declared, spans=None, allow=()) -> list[Overlap]`: `items` are (id, name, role, solid) with solid a manifold3d Manifold in model feet. A pair is first judged by `declared` and `spans`, then by roles. Bounding boxes pair them first (a sort-and-sweep on x), and then `a ^ b` gives the common volume. `Overlap` carries both names, roles and GlobalIds, the common volume in cf, and the share of the smaller body; `describe` gives the line below, with the cy.

The gate runs the same reader as `validate` on the IFC it has just written, so the two judge a pair the same way. The written file's `IfcRelVoidsElement` and `IfcRelAggregates` are the model's `Element.voids`, `Element.part_of` and `StructureModel.assemblies`, and once the writer emits interferences, realizing elements and `Status` (see below) the gate reads them with no change.

Bodies come from the IfcOpenShell geometry iterator, in world coordinates, made manifold3d solids shape by shape. An exact alignment sweep (`IfcSectionedSolidHorizontal`, the corridor's courses) is drawn open by ifcopenshell 0.9 (IfcOpenShell#9820), so the gate uses BIMForge's own closed mesh of that element instead (`body_dicts`, `lifts.solid_of`, placed by bearing and position). An element whose body still cannot be made a closed solid is reported once as not measured, never skipped silently.

Mode, like `solid_body_gate`:

```yaml
gate:
  overlaps: warn          # warn (default) | error | off
  overlaps_allow:         # pairs of element-name regexes that may overlap
    - ["^HW2 ", "^HW3 "]
```

- `warn` puts each finding in the report's warnings.
- `error` makes each finding a failure, which deletes the outputs as every gate failure does.
- `overlaps_allow` is the opt-out for catalog examples that place alternatives together. A pair is allowed when one name matches the first regex and the other the second, either way round.

A finding reads:

```
overlap: "Pier 2 cap" (concrete) and "Superstructure" (concrete) share 47.70 cf (1.767 cy), 3.1% of "Pier 2 cap"
```

Not measured is never a failure: those lines are warnings in every mode. The gate lists at most 25 findings and then says how many more; `est-bim validate --json` lists them all, without the spec's allow-list and without the gate's stand-ins (so a corridor's courses are not measured there). The gate measures in the model's foot (`ctx.ft_to_m`, usually the US survey foot); `validate` knows no model and uses the international foot, about 6 ppm apart.

manifold3d is the `terrain` extra. Without it, the check reports once that it did not run, and passes.

### 2. A 4D file (`est-bim validate`)

The post gate sees a model with no schedule, because `est-bim schedule` adds the schedule afterwards. There, an old bridge and a new one in the same place are a finding, since nothing says when each one stands.

`est-bim validate` gains an `overlap` section, advisory (it does not fail the file), that:

- reads the bodies from the IFC with IfcOpenShell geometry,
- fills `Declared` from the file's own `IfcRelVoidsElement`, `IfcRelAggregates`, `IfcRelInterferesElements`, `IfcRelConnectsWithRealizingElements` and `Pset_*Common.Status`, so a file from another tool is judged by what its author declared,
- reads each element's life span with `schedule_state.element_spans`, and
- passes the spans to `find_overlaps`.

A pair whose spans never share a day is allowed. A span stands from its appear day up to, not including, its vanish day (`schedule_state.standing`), with a missing end unbounded, so two spans share a day exactly when those intervals meet. An element no task moves stands throughout, as `schedule_state` already says. A body that does not close is listed as not measured.

The role table needs the element's class and material, which the IFC carries (IfcRelAssociatesMaterial, IfcMaterial.Category).

## What BIMForge writes

BIMForge's writer emits `IfcRelVoidsElement` and `IfcRelAggregates` today, and not `IfcRelInterferesElements`, `IfcRelConnectsWithRealizingElements` or `Status`. G.2 reads all five, and falls back to roles where nothing is declared.

Writing the other three is follow-up work, one roadmap row each, so BIMForge's files declare their intent and lean on the fallback less:

- `Status`: an element field (`new`, `existing`, `demolish`, `temporary`), written to the class's `Pset_*Common`; existing ground and a bridge to be removed are the first users.
- Realizing elements: a fastener names the elements it connects, written as an `IfcRelConnectsElements` subtype with the fastener as realizing element.
- Interferences: a family names a pair it means to overlap, written as `IfcRelInterferesElements`.

When a model carries one of these, the gate reads it through `Declared` with no other change.

## What changes in the examples

With `warn`, the shipped examples build as today. G.2's census (every example through the gate) reports:

- bridge: the B2 bent cap against both spans' superstructure (1.345 cy), the A1 and A3 backwalls against theirs, B2 diaphragm cell 2 against the bent cap
- D90 headwall: the wingwalls against their footings and against the headwall barrier rail
- spillway: the wall footings against the chute slab (25.87 cf each)
- B9 approach slabs: 131 and 213 bars through bars (ties through the bottom bars, edge bars through transverse bars), and 112 and 153 bar chairs IfcOpenShell cannot draw (not measured)
- 732SW barrier: its pocket mortar 100% inside the barrier (the pocket is not cut out); its posts 0.001 cf into the lower rail
- tubular handrail: posts 0.001 cf into the lower rail
- pipe supports: end plates against saddle plates (0.01 cf)

Each is a roadmap row (G.2d to G.2j). The posts-in-rails findings sit at the 0.001 cf floor, so a small tessellation change can flip them.

The catalog examples (pipe headwall, box culvert, culvert wingwall) take `overlaps_allow` for their alternatives.

Correcting those families is follow-up work, one roadmap row each, not part of G.2. When no shipped example reports a finding, the default becomes `error` in its own PR.

## Tests

Step 1 before step 2:

- Each declared relationship allows a pair that the roles would report: two concrete boxes in one place with `IfcRelInterferesElements`; a steel plate through a steel plate with a bolt realizing their connection (the bolt may overlap both; the plates still may not overlap each other); `DEMOLISH` against `NEW` with no schedule; `EXISTING` against `NEW` stays a finding; a schedule that keeps both standing overrides `DEMOLISH`.
- A void declared by `IfcRelVoidsElement` with a solid body is never checked.
- `validate` on a written IFC with these relationships (made with ifcopenshell.api in the test) gives the same verdicts as the gate on the matching model.

Roles:

Hand-derived, and each mutation-checked (mutate the code, see the test fail, revert):

- `role`: one element per row of the role table, including a proxy with no material (`solid`) and a surface body (`void`).
- `allowed`: every pair of roles, against the rule written out by hand.
- `find_overlaps` on boxes whose common volume is known by hand: two 2 × 2 × 2 ft concrete boxes offset 1 ft in x share 4 cf; a 1 ft bar fully inside a footing is allowed; two crossing bars are a finding; boxes that only touch give nothing; the 0.1% floor.
- `overlaps_allow` either way round, and a regex that matches neither.
- Spans: two concrete boxes in one place, one removed on day 10 and the other built on day 10, are allowed; built on day 9, they are a finding.
- The gate: `warn` puts a finding in warnings and keeps the outputs; `error` fails and deletes them; `off` runs nothing; a body that does not close is reported as not measured.
- The examples: the findings above, by name, or by kind and count where there are many (the B9 bars, the 732SW pockets), so a family fix shows up as a changed test.

## Not in G.2

- Correcting the families that overlap.
- Clash between federated sources (`federate` keeps each source's elements as they are).
- Clearances (two elements too close without touching).
- Writing `Status`, realizing elements and interferences (the follow-up rows above).
- Findings as BCF, buildingSMART's issue format, for other tools to read.
