# W.14: a published schema for the spec

Roadmap row W.14 (Stage 3, "The spec as a contract"). Approved 2026-11-28.

## Problem

A spec's format is defined only by what `load_spec` and each family accept
in code. A family is a `build(params, ctx)` function that reads a plain dict
and checks its own `REQUIRED` tuple; nothing declares a parameter's type,
unit or allowed values. A spec is found wrong by building it, and an agent
learns what a family takes by reading its source.

## Goal

A JSON Schema for the spec and for each family's parameters, generated from
the families and shipped in the wheel, that:

- validates a spec before any build, naming each problem by its spec path;
- tells an agent what a family takes without reading its source;
- is checked in CI against the shipped examples and conformance specs.

## Design

### Two layers

A table-driven family (`standard-plan`, `pipe-headwall`, `culvert-headwall`,
`culvert-wingwall`, `box-culvert`, ...) is agency-neutral code; its valid
values come from a tables pack (`bimforge.caltrans`, the Caltrans Standard
Plans by edition) or a project's `tables_file`, merged into `params.tables`
by `load_spec`. The schema keeps that split:

1. **The static schema**, agency-neutral, shipped. It describes what a spec
   author writes and the row format a family reads. It names no agency's
   values.
2. **The pack-dependent check**, run by `spec-check` after the static
   schema passes: it resolves the tables as the build would and checks each
   selector against the merged rows.

Caltrans stays data, `bimforge.caltrans` can still become its own
distribution, and a second agency needs a pack that passes the family's
tables schema, not a new family schema.

### Per-family schema files

`bimforge/author/families/schemas/<family>.yaml`, one per shipped family,
package data. YAML so it can carry comments and sheet citations. No family
module changes (no collision with M.17 or X.6). Three sections:

```yaml
family: pipe-headwall
params:            # JSON Schema for the spec's params (draft 2020-12)
  type: object
  required: [headwalls]
  additionalProperties: false
  properties:
    tables_pack: {$ref: "#/$defs/tables_pack"}
    tables_file: {type: string}
    tables: {$ref: "#/$defs/tables"}          # inline, the same row format
    notes: {}                                  # documentation keys
    headwalls:
      type: array
      items:
        type: object
        required: [name, design_h_ft, length_ft]
        properties:
          design_h_ft: {type: number, exclusiveMinimum: 0,
                        description: "design height, ft (D89 table H)"}
          form: {enum: [straight, L, l]}
          ...
tables:            # JSON Schema for params.tables after the merge: the rows
  ...              # the family reads (D89: headwall rows keyed by H, each
                   # with B_ft, C_ft, F_ft, T_ft, W_ft, conc_cy_lf, ...)
selectors:         # how a param picks a row, for spec-check's second pass
  - param: headwalls[].design_h_ft
    table: headwall
    rule: round_up_h        # a named rule spec_schema.py implements
```

- **Closed:** `additionalProperties: false` on params objects, except for
  the documentation keys `notes` and `sheets`. A misspelt or unknown
  parameter fails. (W.13's citations will add one allowed key per
  parameter when that row lands.)
- **Third-party families** (entry points, `--family-path`) may export
  `PARAMS_SCHEMA` (the same three sections as a dict). A family without one
  gets an open `params: {type: object}` and `spec-check` reports it as
  undeclared; it does not fail.

### The whole-spec schema, generated and checked in

`bimforge/author/spec_schema.py`:

- `spec_schema(families=None) -> dict`: the top-level keys from the
  registry's own constants (`REQUIRED_SPEC_KEYS`, `OUTPUT_KEYS`,
  `SWEEP_MODES`, `UNREAD_PARAM_MODES`, the gate modes), so the schema and
  `load_spec` cannot disagree; each family's `params` (and its `$defs`)
  selected by the spec's `family:` value (`allOf` of `if family const X
  then params $ref X`).
- `family_schema(name)`, `tables_schema(name)`, `selectors(name)`.
- `check_spec(path, family_paths=()) -> list[Problem]`: the static schema
  on the spec as written, then (only if it passes) the selectors against
  the tables `load_spec` resolves. A `Problem` is `{path, message, layer}`,
  path in spec terms (`params.headwalls[2].design_h_ft`).

The output is committed as `bimforge/author/spec.schema.json` and shipped in
the wheel. `scripts/spec_schema.py [--check]` regenerates it; CI fails when
it would change, as it does for the IFC inventory.

### Commands

- `est-bim spec-schema [--family F] [--tables REF ...]`: prints the whole
  schema, or one family's. With `--tables`, the family schema specialised
  to those packs: selectors become enums and ranges (D89 from the 2025
  pack: H 3 to 12 ft), so an agent writing a Caltrans spec sees the valid
  values. The shipped file stays agency-neutral.
- `est-bim spec-check SPEC [--family-path DIR]`: runs `check_spec`, prints
  one line per problem, exits 0 clean, 1 with problems, 2 when the spec
  cannot be read.
- `est-bim build`: a new gate entry `gate: {schema: off|warn|error}`,
  default `warn`, runs `check_spec` before the family. It becomes `error`
  by default once the shipped specs have run clean for a release.

### Dependency

`jsonschema` in a new optional extra `[schema]`, and in `[all]`. Without it
`spec-check`, `spec-schema --tables` validation and the build gate say
"pip install bimforge[schema]"; the build gate then skips with a notice,
never fails.

## Tests

- Every example and conformance spec passes `check_spec` (both layers).
- Every shipped family has a schema file, and every schema file names a
  shipped family.
- Every parameter a family reads while building its examples and
  conformance specs (`params_tracking.TrackedParams`) is declared in its
  schema: a schema cannot omit what the code uses.
- Every shipped tables pack (`bimforge.caltrans`) validates against its
  family's `tables` schema.
- `spec.schema.json` is current (`scripts/spec_schema.py --check`).
- Negative cases: a misspelt parameter, a wrong type, a missing required
  key, an H past the last row, an uninstalled pack, an undeclared
  third-party family (reported, not failed).
- CLI: exit codes and line format of `spec-check`; `spec-schema --family`
  and `--tables`.

## Delivery

1. **PR 1:** the machinery (`spec_schema.py`, the two commands, the gate
   entry at `warn`, the extra, the CI step), the top-level schema, and the
   schemas of the smaller families: demo box, pipe supports, pipe headwall,
   culvert headwall, headwall 926, approach slab, spillway, culvert
   wingwall, box culvert, tubular handrail, both barriers, standard plan.
2. **PR 2:** the bridge and the road corridor, the largest; drafted from
   the tracked reads, then gone through by hand.
3. **PR 3:** the gate default to `error`, ROADMAP's W.14 row and the
   CHANGELOG, after M.17 merges (M.17 holds ROADMAP and CHANGELOG now).

## Out of scope

- W.13's cited parameters (the schema leaves room for them).
- Changing how any family reads its params, or moving families to typed
  parameter classes.
- Validating `paycodes` files or `project.alignments` files (their own
  formats; a later row if wanted).
