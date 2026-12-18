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

The road corridor's cuts, fills, courses and railings do not overlap. Earthwork is safe by construction:

- Cuts are earth to be dug, and a cut voids the ground it is dug from.
- Backfill is computed as the pit minus every body standing in it (`author.backfill`).
- Lifts replace their parent element and touch each other only along shared planes, which have no volume.

Bar through bar and concrete against concrete are defects. The rest are not.

## The rule

Each element takes one role:

| Role | Which elements |
|---|---|
| `void` | IfcEarthworksCut, IfcOpeningElement, IfcVoidingFeature, any element whose `body` is not `solid` (a surface: TERRAIN, a design grade) |
| `bar` | IfcReinforcingBar, IfcReinforcingMesh, IfcTendon |
| `fastener` | IfcMechanicalFastener, IfcFastener, IfcDiscreteAccessory (bolts, nuts, couplers, inserts) |
| `host` | material category `concrete` (concrete, grout, mortar, CDF, slurry: `ifc_styles.material_category`) |
| `steel` | material category `steel` or `aluminium`, not a bar or fastener (plates, angles, sleeves, a trash rack) |
| `solid` | everything else (earth, fill, courses, stone, wood, a material not named) |

`void` elements are never checked. For every other pair, the overlap is allowed when:

- one is `host` and the other is `bar`, `fastener` or `steel` (embedded), or
- one is `fastener` and the other is `bar`, `fastener` or `steel` (threaded or inserted).

Every other pair is a finding, including bar against bar, host against host, steel against steel, and any pair with a `solid`.

An element and its own parts never meet as a pair: an assembly's parent has no body of its own.

An overlap counts when the common volume exceeds 0.001 cf and 0.1% of the smaller body. Bodies that only touch along a face give about zero.

## Where it runs

### 1. The build gate (`run_post`)

A new module `bimforge/author/overlap.py`, holding pure functions with no I/O:

- `role(el) -> str`: the table above.
- `allowed(role_a, role_b) -> bool`: the rule.
- `find_overlaps(items, spans=None, allow=()) -> list[Overlap]`: `items` are (name, role, solid) with solid a manifold3d Manifold in model feet. Bounding boxes pair them first (a sort-and-sweep on x), and then `a ^ b` gives the common volume. `Overlap` carries both names and roles, the common volume in cf and in cy, and the share of the smaller body.

The gate builds each element's model-frame solid from its own bodies, the way `author.backfill` does (`body_dicts`, `lifts.solid_of`, then bearing and position), with `solid_of` taught every body kind the model writes. It reads no IFC, because the IFC builder does not close some sweeps (the corridor's IfcCourse). An element whose body cannot be made a closed solid is reported once as not measured, never skipped silently.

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
overlap: "Pier 2 cap" and "Superstructure" (both concrete) share 47.7 cf (1.77 cy), 3.1% of "Pier 2 cap"
```

manifold3d is the `terrain` extra. Without it, the check reports once that it did not run, and passes.

### 2. A 4D file (`est-bim validate`)

The post gate sees a model with no schedule, because `est-bim schedule` adds the schedule afterwards. There, an old bridge and a new one in the same place are a finding, since nothing says when each one stands.

`est-bim validate` gains an `overlap` section, advisory (it does not fail the file), that:

- reads the bodies from the IFC with IfcOpenShell geometry,
- reads each element's life span with `schedule_state.element_spans`, and
- passes the spans to `find_overlaps`.

A pair whose spans never share a day is allowed. A span stands from its appear day up to, not including, its vanish day (`schedule_state.standing`), with a missing end unbounded, so two spans share a day exactly when those intervals meet. An element no task moves stands throughout, as `schedule_state` already says. A body that does not close is listed as not measured.

The role table needs the element's class and material, which the IFC carries (IfcRelAssociatesMaterial, IfcMaterial.Category).

## What changes in the examples

With `warn`, the shipped examples build as today and report:

- bridge: pier cap against superstructure, backwall against superstructure
- D90 headwall: footing against wing, wing against barrier rail
- spillway: footing against chute slab
- B9 approach slab: ties against main bars; #10 bars against #10 bars

The catalog examples (pipe headwall, box culvert, culvert wingwall) take `overlaps_allow` for their alternatives.

Correcting those families is follow-up work, one roadmap row each, not part of G.2. When no shipped example reports a finding, the default becomes `error` in its own PR.

## Tests

Hand-derived, and each mutation-checked (mutate the code, see the test fail, revert):

- `role`: one element per row of the role table, including a proxy with no material (`solid`) and a surface body (`void`).
- `allowed`: every pair of roles, against the rule written out by hand.
- `find_overlaps` on boxes whose common volume is known by hand: two 2 × 2 × 2 ft concrete boxes offset 1 ft in x share 4 cf; a 1 ft bar fully inside a footing is allowed; two crossing bars are a finding; boxes that only touch give nothing; the 0.1% floor.
- `overlaps_allow` either way round, and a regex that matches neither.
- Spans: two concrete boxes in one place, one removed on day 10 and the other built on day 10, are allowed; built on day 9, they are a finding.
- The gate: `warn` puts a finding in warnings and keeps the outputs; `error` fails and deletes them; `off` runs nothing; a body that does not close is reported as not measured.
- The examples: the findings above, by name, so a family fix shows up as a changed test.

## Not in G.2

- Correcting the families that overlap.
- Clash between federated sources (`federate` keeps each source's elements as they are).
- Clearances (two elements too close without touching).
