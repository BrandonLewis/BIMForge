# bimforge roadmap

What is decided, built and next for bimforge. The estimating platform's
roadmap (`docs/ROADMAP.md` in `estimating-tools`, Phase 4) lists the bimforge
rows by ID; this file holds the detail for work developed here. Update it in
the same PR that finishes or adds an item.

## Destination

BIMForge is a factory for IFC models of heavy civil work. The factory is
written once: a spec format, families, an agency's tables and dictionary, and
gates. A job is then specified, not programmed: a whole public job, every bid
item, is built from parameter files with no job-specific code, the same spec
builds the same bytes, and a model is accepted by its checks with nobody
reading it.

The model serves the project's whole lifecycle. Estimating and project
management are two aspects of one project: the same model is priced for the
bid, scheduled and staged (4D), costed (5D), tracked as it is built, changed,
and handed over as the record. BIMForge builds that model and keeps it
current. What other tools add to it (progress, approvals, submittals, actual
cost) stays theirs and is carried through every rebuild (`carry_forward`).
BIMForge depends on no tool that reads its files, and none depends on it:
both sides meet in standard IFC, so any IFC tool can take either part. The
lifecycle rows are under "The model through the project".

**The measure is yield.** For a whole-job model: how many of its bid items,
and of its elements, were built by a family, by a modified standard, by an
element placed on an alignment, or by custom code. The route each element
records (M.8) makes it countable (W.16).

| | |
|---|---|
| Reference job | A Caltrans sound wall job modelled whole by hand: 59 bid items, 1,269 elements, validated IFC4X3 |
| Built by the factory today | 0 of 59 bid items: all of it by 18 job scripts (about 4,650 lines) |
| Target | The reference job rebuilt from parameter files alone, accepted by all three checks |

**Waiting on the owner:** G.7 and G.8, open since 2026-11-14.

## Decisions

| Date | Decision |
|---|---|
| 2026-11-11 | **IFC4X3 is the target schema, IFC4 the fallback.** IFC2X3 is not supported and is refused by name. Revit does not open IFC4X3, so Revit exchanges on IFC4. |
| 2026-11-11 | **The takeoff's input contract is an IDS document**, generated from the reader's own tables, so any IDS checker can test a Revit, Tekla or bimforge model before takeoff. |
| 2026-11-11 | **The family vocabulary lives in one dictionary file in bSDD's import format.** It is a local file. Publishing to the bSDD service, calling its API, and stamping bSDD URIs on classifications are deferred until an owner requires it or third-party models arrive already classified against bSDD. |
| 2026-11-15 | **Agency content lives in a pack: a subpackage of the wheel, `bimforge.caltrans` first.** The core keeps the kernel and the families no agency owns. A pack holds an agency's standard-plan tables, its families and its part of the dictionary, and nothing the core needs to build without it, so it can become a distribution of its own later (an extra cannot carry code or data). Only what public plans, standard plans and specifications state goes in: no prices, no bid data, no job identifiers. |
| 2026-11-17 | **The model is the estimate's record, and a quantity says how it was derived.** Takeoffs are made from the model and checked against the plan sheets, so the IFC carries, for the estimating system to keep: what each element is (its dictionary class), the dimensions that size it, each quantity's formula over those dimensions where the shape has one, where it sits, and the record of its check. All of it in standard IFC places (classification reference, quantity sets, `Formula` on the quantity, IfcApproval), so any reader gets it. BidSheet.ai's side is D8 and rows 5.16 to 5.22 of its roadmap. |
| 2026-11-20 | **Next after M.3: the road corridor family (P.6), then a command that runs the terrain (G.9), then a girder bridge family (P.5).** The girder family starts from the bespoke bridge models in the private Work repository: pick out the bridge types they build and make each one IFC4.3 compliant (typed, classified, under an IfcBridge, passing C.7, C.8 and C.12) as it moves into a family. This is ahead of P.4, which P.5 and P.6 were listed after. |
| 2026-11-22 | **A whole job is the unit, and its families come from one already built.** The corpus (M.12) models entire jobs, every bid item, from the plans and the supplemental documents; the agency's quantity sheets and bid quantities are what a model is checked against, never what it is built from, so a disagreement is a finding. The first whole-job reference is a Caltrans sound wall job modelled by hand in the private Work repository: one validated IFC4X3 site model of 1,269 elements, built by 18 job scripts. Sorting those scripts gives the family list (W rows). An agent's output is a job's parameter files, each value citing its sheet; code is a family's, not a job's. |
| 2026-11-25 | **A disputed rule is accepted with its reasoning on record.** Where a buildingSMART rule contradicts the standard it checks, bimforge writes what the standard says, and the rule goes on a short published list: the rule, the reasoning, the evidence, the report to buildingSMART and the date. A consumer accepts a model whose only rule findings are on that list, and records which. The list is reviewed at every rule-set bump and an entry leaves it when the rule or bimforge changes. It is for rules that are wrong, never for findings that are ours to fix (C.14). First entry: GRF005 (C.15). |
| 2026-11-25 | **When the goals pull apart, IFC4X3 compliance wins, then 4D, then our viewers, then other tools.** The goals: files that work in Revit, Tekla and QGIS; models that look right in our viewers; earthwork as first-class elements a 4D schedule can drive; and IFC compliance. They conflict in three places. Revit does not open IFC4X3, where earthwork, courses, roads and alignments exist; QGIS reads no IFC; and the standard way to take a cut out of the ground (the cut voiding the terrain) is what viewers draw slowest. So the IFC4X3 model is the record; 4D is served by the standard forms (E rows); our viewers are asked to draw those forms well rather than the model bent to them; and Revit, Tekla and QGIS are served by the IFC4 fallback and the georeferenced exports of the same build, carrying the same classes, dimensions and quantities. A model is authored in its map's units, so the IFC, the exports and a GIS agree (and C.15 does not arise). |
| 2026-11-18 | **The spec stays the source of a model; an edit made anywhere is a spec change. Not ruled: the owner's leaning, to keep in mind.** A model is a reproducible, verifiable build from a spec, and that is worth keeping when models come to be created and edited in other tools, which is expected. So a model is never hand-edited and edits do not pile up in the file: a tool that changes a model exports a spec, and the model is rebuilt from it (M.16). Project records (progress, approvals, checks, actual cost) are not design and stay additions carried through a rebuild. The rule about not changing a producer's entities is, since we are the producer, a rule about issued states: nothing issued is changed silently. |
| 2026-11-28 | **The model serves the project's lifecycle, and estimating is one aspect of it.** Project management (issue, change, progress, as-built) is the other, on the same model. BIMForge is its own project: it writes standard IFC for any reader and depends on none, and no reader depends on it. ProjectCommand, Bonsai, Revit and Tekla are readers, not dependencies. A breaking change is announced to known readers, with a release that writes both forms, and is never held for one. The lifecycle work is the L rows. |

## Model exchange: contract and dictionary

Goal: the same barrier, rail or structure modelled in bimforge, Revit or Tekla
reaches the takeoff with the same classification, type names and properties.

| ID | Item | State |
|---|---|---|
| X.1 | Takeoff contract as IDS: `bimforge/bim/contract/takeoff.ids` (hard rules) and `takeoff-coverage.ids` (advisory), generated by `bimforge.bim.takeoff_ids`; the `ids` extra installs `ifctester`. | Done in #48 |
| X.2 | Draft family dictionary: `bimforge/author/dictionary/bimforge-families.bsdd.json`. Covers what the typed families emit: Type 842 and 732SW barrier runs, B11-51 tubular handrailing and its parts, the D90 pipe guardrail, and the `BIMForge_LinearReference` properties. A test holds it to the built examples. | Done in #48 |
| X.3 | IFC2X3 refused by name (`ifc_takeoff.require_supported_schema`). | Done in #48 |
| X.4 | Families read their type names and standard-plan references from the dictionary; the string literals in `rail_run.py`, `barrier_template.py` and `headwall_926.py` go. | Done (`bimforge.author.family_dictionary`) |
| X.5 | Section size as a property. It is baked into type names today ("B11-51 post HSS2x2x3/16"), so the dictionary can only match by name prefix. Write it as an IfcMaterialProfileSet on the type (an HSS 2x2x3/16 IfcRectangleHollowProfileDef under "B11-51 post"), after the C.5 readers unwrap set usages. The governing material goes first: readers (`governing_material`, and IFC readers generally) take the first. | Parked 2026-11-25: not on the path to a whole job from parameter files. Taken up again when a model has to be exchanged with a design office |
| X.6 | Type the untyped families. The retaining wall, box culvert, headwalls, wingwalls, approach slab and bridge emit plain walls, footings and bars with no type, so the dictionary has nothing to name. Wall and slab types carry an IfcMaterialLayerSet, their occurrences the usage, after the C.5 readers unwrap set usages; the governing layer goes first. | Retaining wall (B3) typed: wall and footing types per wall type, with the B3 sheet as Reference; layer sets on the constant-thickness stems (1A, 6A, 6B), a plain material on the battered stems and the footings, as IFC's wall concept has it. The other families after |
| X.7 | Revit and Tekla: IFC4 export presets and property mappings generated from the dictionary, then run `takeoff.ids` on real exports from both. Not yet checked: how much each tool takes from a file. | Parked 2026-11-25: not on the path to a whole job from parameter files. Taken up again when a model has to be exchanged with a design office |
| X.8 | An `est-bim` subcommand that runs the contract, so a user needs no separate checker. | Done with C.11 in #133: `est-bim validate` runs `takeoff.ids` (and any `--ids` document; `takeoff-coverage.ids` advisory) |
| X.10 | A FootPrint subcontext (audit Phase 1), in the PR of the first family that draws a FootPrint shape or the first reader that uses one: plan sheets reading outlines from the IFC, or an X.7 export showing Revit/Tekla plan views take it. Nothing writes or reads one today. Key the new context explicitly, as the Axis one is, so no pinned GlobalId moves. | Later |
| X.9 | bSDD service: register an organisation code, publish the dictionary, write dictionary and class URIs on IfcClassification and IfcClassificationReference. The codes `bimforge` / `families` in the draft are placeholders, and the IFC property URI used for `Reference` is unverified against the live service. | Deferred (see Decisions) |
| X.11 | LandXML in: the designer's geometry as a spec source. `est-bim landxml-alignments` reads LandXML 1.2 horizontal alignments only (`bimforge.author.landxml`): it drops the profile and refuses spirals, because the pob/run traverse has no spiral kind. Read the rest of what a Civil 3D or OpenRoads export carries: the vertical, the `<Profile>` (`<ProfAlign>` PVIs and vertical curves) into the alignment's profile, so an alignment arrives in three dimensions as the designer drew it. `Profile` holds symmetric parabolic curves only today (`bimforge.author.alignment`), so it gains unsymmetric parabolic curves (`<UnsymParaCurve>`, still a PARABOLICARC per side in IFC) and circular vertical curves (`<CircCurve>`, IFC's CIRCULARARC vertical segment), each held by `add-alignments`' PVI round trip as the parabolic ones are; then horizontal spirals (`<Spiral>`, clothoid first), which needs a spiral segment in `Alignment` and is written as IFC4X3's CLOTHOID segment; and `<Surfaces>` TINs as existing ground (W.10). A spec names them directly (`alignment: {landxml: <file>, name: <alignment>}`, `terrain: {source: landxml, file: <file>, surface: <name>}`), so a job built from a designer's files needs no conversion step, and the closure gate `read_landxml` runs today covers the profile and the spirals too. | Next |
| X.12 | LandXML out: `est-bim landxml` writes a built model's alignments, with stationing and profiles, and its surfaces (the existing ground, and the finished grade once G.10 says what that surface is) as LandXML 1.2, for Civil 3D, OpenRoads, machine control and agency reviewers. It is an export of the same build, as KML and GeoPackage are, never a source. The gate is the round trip: read back through X.11, the alignments close within `read_landxml`'s tolerance and the surface matches the TERRAIN triangle for triangle. The output is checked against the LandXML 1.2 schema. Corridor cross sections and quantities are left out until a reader asks for them. | After X.11; the surfaces after G.10 |

Known limits of X.1, by design of IDS: quantity sets are selected by name
(`Qto_*` or `*BaseQuantities`), where the reader takes any quantity set; and
measure selection, the takeoff map, unit scaling and unmatched map codes are
not expressible.

## 5D and IFC compliance

Goal: everything BIMForge writes is standard IFC: valid against the schema and
buildingSMART's rules, and read correctly by any IFC tool. No reader is a dependency: BIMForge
writes to the standard, not to a tool. This is work in progress; C.9 is where its current state is stated. The audit is `docs/superpowers/specs/2026-11-09-ifc-compliance-audit.md`.

| ID | Item | State |
|---|---|---|
| C.1 | TENDER schedule from the takeoff (`est-bim estimate5d`). | Done in #39 (0.1.111) |
| C.1a | TENDER totals the bid: no-element items, children sum to the cost, a $0.01 read-back gate, a value-1 UnitBasis over undeclared units (#49). | Done in #71 (0.1.118) |
| C.2 | ESTIMATE schedule keyed by pay item, cost codes nested, ADD-composed leaves, one cost evaluator, currency. Spec `docs/superpowers/specs/2026-11-09-estimate-schedule-by-bid-item-design.md`. | Done in #71 (0.1.118) |
| C.2a | Stable GlobalIds for schedules, tasks, cost items, crews and dxf2bim output (#74), then relationships, property sets and alignments (#80). | Done in #75 (0.1.119) and #81 (0.1.120) |
| C.3 | Audit Phase 0: the remaining bugs (0.2 to 0.10). 0.6 was fixed in #58 and 0.10 in #46. | Done in #82 (0.1.121) |
| C.4 | Audit Phase 1: additive units, types and statuses (#37, #77). Type declarations through `federate` are included. Moved out: material layer/profile set usages (readers in C.5, writers in X.5/X.6) and the FootPrint subcontext (X.10). | Done in #88 (0.1.125) |
| C.5 | Audit Phase 2: relationship semantics. Task outputs as IfcRelAssignsToProduct in #62 (0.1.115); the cost evaluator and ESTIMATE re-key with C.2. Then: crews assigned by IfcRelAssignsToProcess, the task relating (readers take both forms); cost schedules found by type and their links to the tasks, the name as fallback; the contract's bid items from the ESTIMATE schedule only; readers unwrap material set usages to the governing (first) material, before X.5/X.6 write them. All of it is the standard IFC form, so any conforming reader takes it. Not taken up: IfcCrewResource over the labor resources, which no reader wants yet; do it when a crew's members need telling apart. | Done in #98 (0.1.126) |
| C.6 | Audit Phase 3: renames out of the reserved `Qto_`/`Pset_` prefixes, behind GlobalId stability. | Later; the estimating plugin shims first |
| C.7 | Conformance is a standing gate, not an audit. Every kind of file a command writes is validated in CI with `ifcopenshell.validate`, EXPRESS where-rules and global rules included (`gate.schema_issues`, `est-bim validate`), on IFC4X3 and on IFC4: the shipped examples (the families), `dxf2bim`, `schedule`, `cost5d`, `estimate5d`, `estimate-model`, `federate` and a carried-forward rebuild (`bimforge/bim/tests/test_conformance.py`). A finding fails the build. | Done in #97 (0.1.126); IFC4 and the carried-forward rebuild in #101 (0.1.127) |
| C.8 | buildingSMART's normative rules. Schema validity is the floor: the audit found almost no schema failures and many semantic ones. buildingSMART's own rule set (`ifc-gherkin-rules`, the checks its validation service runs) runs in CI on every file the conformance suite writes (`scripts/bsi_rules.py`, the `bsi-rules` job). A finding passes only if `scripts/bsi_baseline.yaml` lists it with the reason, and a listed finding no longer found fails too, so the baseline can only shrink. The first run fixed four findings (a typed occurrence's PredefinedType, a crest curve's radius sign, what `federate` strands, a deprecated wall type); three rules are accepted in the baseline. Remaining: clear the baseline. | Done in #97 (#94); baseline open |
| C.9 | A profile of the schema, generated, and the conformance statement rendered from it. Not a copy of IFC4X3: the schema ships in IfcOpenShell as EXPRESS (C.7) and buildingSMART's rules cover what it cannot state (C.8). The profile is the part of it BIMForge writes and what it promises about it, from one source, as the takeoff contract is generated from the reader's own tables (X.1). **First, an inventory**, made by scanning every file the test suite writes: the entity types, relationships, property sets and quantity sets each command produces, on each schema. It needs no design and shows at once where a writer strays. **Then IDS documents per concept** (a bid schedule, an estimate schedule, a class reference, a borehole and its strata), so any IDS checker tests a file against the profile with no code of ours. **Then `docs/ifc-conformance.md`**, rendered from the two for each release: the schemas written, what sits in standard sets and what in BIMForge's own, every known deviation with its roadmap row (C.5, C.6), and the validator and rule-set versions the release passed. IDS cannot say that cost items nest correctly, that composed values sum, or that a rebuild kept its GlobalIds: those stay coded checks, and the profile lists them. It describes BIMForge's files; it is not a model view definition. Its readers are this CI, a conformed.ai worker accepting a model, and any IFC tool that wants to know what a BIMForge file holds. | Inventory done in #102 (0.1.127): `docs/ifc-inventory.md` (generated by `scripts/ifc_inventory.py`, held current in CI). IDS and statement after |
| C.10 | New kinds of content arrive conformant: class references (M.1), quantity formulas (M.3), approvals (M.5), boreholes and strata (M.15). Each uses the standard entity, property set and quantity set where IFC has one, says in C.9 where it does not, and ships with its C.7 and C.8 checks. | With each M row |
| C.11 | One command a consumer runs to accept a file: `est-bim validate` reports schema, where-rules, the normative rules, the takeoff contract (X.1, X.8) and the profile's IDS documents and coded checks (C.9) in one machine-readable result, with the versions used. The corpus build (M.12) accepts a model only when it is clean. | Done in #133: `est-bim validate` (schema, rules, alignment, structure, takeoff; coverage advisory) gives one verdict (`clean`, `issues`, `incomplete`, `unreadable`; exit 0/1/2) and the `bimforge-validate/1` JSON with the versions used; the normative rules are held in CI over every shipped family, with option variants (seven conformance specs), and named in the result from `bimforge/bim/contract/bsi_rules.yaml`. The profile's IDS documents (C.9) go in through `--ids` when they exist |
| C.12 | buildingSMART's alignment checks, the ones its IFC4.3 sample models are held to (`IFC4.3.x-sample-models`, `test/alignment_tests.py`): every alignment layout ends with a zero-length segment, every IfcAlignment is aggregated to the IfcProject (directly or through a parent alignment), and every distance along a curve (IfcCurveSegment start and length, a directrix solid's parameters, IfcPointByDistanceExpression) is an IfcLengthMeasure. `gate.alignment_issues`, run on every file the conformance suite writes and on what `add-alignments` writes. | Done in #113 (0.1.130); in `est-bim validate` (C.11) in #133 |
| C.13 | The IFC4X3 facility tree by default. Every shipped example writes IfcSite > IfcBuilding > IfcBuildingStorey, the bridge included, because `project.facility` is opt-in (`author.spatial`, #318). buildingSMART's certification scenes put a bridge under IfcBridge > IfcBridgePart (SUBSTRUCTURE > PIER, ABUTMENT, DECK, SUPERSTRUCTURE) and a road under IfcRoad > IfcRoadPart (ROADSEGMENT > CARRIAGEWAY, SHOULDER), and "spatial breakdown" is one of the criteria an importer is certified on. On IFC4X3 a family that knows its facility (the bridge, the approach slab, the barriers and handrail on a bridge, the culverts and walls on a road) writes it unless the spec says otherwise, with its parts from the family's own `spatial_parts` defaults; IFC4 keeps the building tree. Changes every example's spatial GlobalIds and what `federate` folds, so it is its own PR, announced in the CHANGELOG for readers that key on the old tree. | Next |
| C.14 | Clear the rule baseline. `scripts/bsi_baseline.yaml` accepts four buildingSMART rules, up from three when C.8 landed, and a model that breaks any of them is not accepted into the corpus. Ours to fix: **QTY001**, 34 outputs, the generic quantity set name (M.17, first step done); **PSE001**, 2 outputs, the terrain's own set under the reserved `Pset_` prefix (a rename, readers accepting both); **ALS016**, 5 outputs, alignment segments meeting about 1 mm apart where the rule allows 0.01 mm, because a curve's end is placed by its delta while IFC evaluates length over radius. Not ours: **GRF005** (C.15). The baseline may only shrink, and it is empty of our own findings before stage 4. | Next (stage 1) |
| C.15 | Disputed rules (ruled 2026-11-25, see Decisions). **GRF005**, 32 outputs: every model in metres on a map in feet. The standard is plain: IfcMapConversion transforms the local engineering system into the map's, by "a scaling of the three axes (x,y,z), by the same IfcMapConversion.Scale", then a rotation, then a translation by Eastings and Northings, and Scale "must have the value of the scale from the source to the target units" (IFC4.3 documentation, `IfcMapConversion.md`). So local times Scale is map, and a metre model on a US-foot CRS has Scale 3.28083; IfcOpenShell's conversion agrees and documents 0.001 for a millimetre project on a metre CRS. The rule, read at the commit CI pins (`893f827`, release 1.0.2), quotes the same sentence in its description and its step reads "the quotient of the project length units and the target CRS length units", both giving 3.28083; but its code divides the CRS unit by the project unit (`features/steps/steps/crs.py`), giving 0.3048, and its own passing test file is a metre project on a US-foot CRS with Scale 0.3048. For the millimetre case the rule would want 1000. It is tagged industry practice. A model authored in the map's own units has Scale 1 and does not meet the rule. The owner's call, 2026-11-25: wait for upstream. The report to buildingSMART is drafted and is the owner's to file; when the rule is fixed, GRF005 leaves the baseline and nothing else changes. Until then a metre-authored model on a foot CRS is not accepted into the corpus; the reference job, authored in feet, is. The separate list and the consumer's handling of it are built only if upstream does not act and such a model has to be accepted. | Ruled; waits on upstream. Not scheduled |

## Order of work (reset 2026-11-25)

Replaces the order set on 2026-11-17. Of that order, the foundation is done
(validation and buildingSMART's rules in CI, the inventory, the B3 wall typed,
classed, dimensioned and with formulas), and the road corridor shipped ahead
of the wall pilot it was scheduled behind. The epic still spans three
repositories: this one, conformed.ai (its `docs/ROADMAP.md`, R rows) and
BidSheet.ai (its roadmap, D8 and rows 5.16 to 5.28).

Gates before families: a model that fails a gate is not accepted into the
corpus, so a family built before the gates are clean produces models nobody
can use.

| Stage | What | Rows | State |
|---|---|---|---|
| 1. Gates clean | The rule baseline emptied of what is ours to fix; one command that reports all three checks for a consumer. The one disputed rule (C.15) waits on upstream and holds nothing here up. | C.14, C.11, M.17 | Next |
| 2. Every family to one standard | Each shipped family carries what the B3 wall carries. The grid under "Family readiness" is the list. | X.6, M.1 to M.3, M.8, M.9, M.17, W.17 | Next |
| 3. The spec as a contract | A published schema for the spec, cited parameters, and custom code bounded so it still counts. This is what an agent's output is checked against. | W.14, W.13, W.15 | Next |
| 4. The reference job, family by family | Placed along an alignment, drainage run, the corridor on a non-road job, sound wall on drilled piles. After each, the reference job is rebuilt and its yield reported. | W.1 to W.5, W.16 | After 1 to 3 |
| **Decision** | With the reference job mostly off the line: is the yield high enough, and the cost per job low enough, to model the next jobs on a conformed.ai worker? | M.12 | |
| 5. The second and third jobs | A rehabilitation job with a bridge, then an interchange: the girder bridge family, borings, the remaining families. | P.5, M.15, W.6 to W.8 | After the decision |
| Alongside | The retaining wall through to a bid in BidSheet.ai; agency surveys; derived features. | M.6, P.10, P.11, M.13 | |

## The model as the estimate's record

Goal: an element modelled for one bid arrives in the estimating system as a
thing that can be found, compared and scaled on the next: a D89 headwall of a
stated height on a stated pipe, with the dimensions its concrete comes from
and the sheet it was checked against, where today it arrives as a volume.

What is there today: `est-bim model-elements` sends GlobalId, name, IFC class,
structure id and quantities in the estimate's units (`bimforge/bim/model_elements.py`).
The emitter already writes Length, Width and Height beside volume on some
elements; nothing writes a `Formula`, a class reference or an approval.

| ID | Item | State |
|---|---|---|
| M.1 | Every element of a typed family references its dictionary class: an IfcClassificationReference into the family dictionary, in its own classification system so it is never read as a pay code. A reader gets the class without matching a type name's prefix. Needs X.4, and X.6 for the families that emit no type today (walls, culverts, headwalls, wingwalls, approach slab, bridge), which are most of what is estimated. | Done for the typed families (the B3 wall, barriers, B11-51, D90, bars): `bimforge families` classification, `ifc_takeoff.family_class_of`; the families still untyped after X.6 |
| M.2 | The dimensions that size an element are written on it: the family's parameters for that element (design height, pipe diameter, cover, skew, run length, section dimensions), in a property set whose names and units come from the dictionary, so "design height" is one property on every job. Dimensions that are quantities (Length, Width, Height, a section's CrossSectionArea) stay in the quantity set. | Done for the B3 wall in #109 (0.1.129): `BIMForge_Dimensions` (design H, stem thickness, batter, toe, heel); the road corridor in #122 (0.1.132), stations as lengths; the other families as they are typed |
| M.3 | A quantity says how it was derived, in the quantity's own `Formula` attribute (IFC4 and IFC4X3 both have it), over names in the same quantity set. Three grades: **box** (`Length * Width * Height`), **section by length** (`CrossSectionArea * Length`, for anything swept along a line), and **solid** (no formula: a warped wingwall, earthwork between surfaces). A build gate holds every written formula to its quantity within a stated tolerance, so a reader that recomputes gets the number in the file. | Done for the B3 wall in #110 (0.1.129), every slice a box: `Element.volume_formula`, the post-build formula check; arithmetic formulas over the dimensions, and the road corridor's, in #122 (0.1.132); the other families as they are typed |
| M.4 | The standard plan's own figure, where the pack's table tabulates one (D89: concrete CY/LF and reinforcing LB/LF by design height): written on the element with the table and row it came from, and the build compares it to the modelled quantity as the catalog tests already do. Needs the tables keyed by class (P.3, P.12). | After P.3 |
| M.5 | The check is recorded in the model. How the check is made today (settled 2026-11-17): the owner measures the IFC model in an IFC tool (Bonsai, ProjectCommand or another), compares the measurements to the plan sheets, then confirms the takeoff adds up. So there are two records. **The measurement:** what was measured on an element (a dimension from M.2, or a quantity), the value in the model, the value on the sheet, the sheet, the date, who, and the result, as an IfcApproval on the element with the sheet as a document reference. Checking dimensions is enough where the quantity has a formula over them (M.3): the quantity is then verified by construction. A tool that writes IfcApproval records the check itself in one step; for a check made in a tool that cannot, an `est-bim` command records it. The shape is standard IFC, so any tool can write and read it. **The sum:** that the takeoff's rows add up to the model's elements is arithmetic, so it is checked and recorded by the tool on every takeoff, not by a person. Both are keyed by GlobalId, survive a rebuild through the stable GlobalIds (C.2a), and are dropped when what they approved changes. | The sum done: `check` on every takeoff, `est-bim takeoff-check` (#116, 0.1.131). The measurement: one standard shape (IfcObjective of SheetValue, ModelValue and Tolerance metrics, IfcApproval with Level `measurement`, the sheet as IfcDocumentInformation), carried whole through a rebuild and called lapsed by readers, not dropped; `est-bim check` records one made in Bonsai in the same shape (#117, 0.1.131). How a reader shows a check, calls it lapsed or counts it for a derived quantity is that reader's own work |
| M.6 | `model-elements` sends all of it: class, type name, standard-plan reference, family and parameters, alignment, station and offset (the `BIMForge_LinearReference` properties), dimensions and formulas, the standard-plan figure, the check, and the model's own identity (file sha256, schema, bimforge version, spec). The identity is in the file: `BIMForge_Model` on the IfcProject (`BuildId`, sha256 over the canonical source, the bimforge version and the schema; `BimforgeVersion`; `Schema`; `Source`), written by `build`, `dxf2bim` and `federate` (#103); Any reader can key a model on `BuildId`; BidSheet.ai keys its model record on it (5.18). A contract change with BidSheet.ai (its rows 5.16 to 5.19): additive, old payloads still accepted. | With BidSheet.ai 5.16; the model's identity done in #103 (0.1.127); the payload (class, type, standard plan, parameters, linear reference, formulas, `model`) sent by `model-elements` in #114 (0.1.130), which BidSheet.ai ignores until it stores them; the check (M.5) sent in #121 (0.1.132): each element's measurement checks with their standing, and with `--checked-takeoff` the takeoff's sum; the standard-plan figure with M.4 |
| M.7 | An advisory IDS beside the takeoff contract (X.1): an element that is paid carries a class reference and the dimensions its class declares. It is how a Revit or Tekla export is held to what a bimforge model carries (X.7). | After M.1 and M.2 |
| M.8 | A modified standard (the plans' "(MOD)") is its standard class plus recorded differences, never a new class and never an unlabelled bespoke shape. On the element: the base class reference (so a Type 842 (MOD) is found as a Type 842), the route it was built by (standard, modified by value, by part, by section, or bespoke), and each changed property with its standard and its actual value. A bespoke `bimforge.author` model declares the class it is based on, if any. Needs M.1 and M.2. | The B3 wall and the 842 and 732SW barriers in #125 (0.1.133): `BIMForge_Route` (Route, BasedOn, a `Difference` complex property per changed value), sent by `model-elements`; a bespoke element's `based_on`. The other table families (D80, D84, D89, the D90 headwall, B9) next |
| M.9 | Modified by value, from what exists. A project's `tables_file` already overrides rows of a packaged table (P.1), silently. The merge reports every packaged value the project changed, and those become the element's recorded differences (M.8) with no extra authoring. No check held an element to its packaged table, and `gate: {ignore: [...]}` only silences the unread-params check, so the gate gains `modified: warn | error | off` (default warn), listing each modified element's differences. | The B3 wall in #125 (0.1.133): `load_spec` compares a `tables_file` with the packs it names or its family's own, and the build log lists every changed value. The other table families next |
| M.10 | Modified by part and by section. A family takes a part swapped, added or dropped (another rail on a barrier, an added curb, an omitted end block), and an explicit section in place of the standard one while keeping its run, end treatments, reinforcing rules and checks. The section case is filed for barriers as BIMForge #26 (estimating plugin roadmap 4.2: three bids have each replaced the section by hand); generalise it family by family as modifications recur. | After M.8 |
| M.11 | The standard beside the modification. A modified element carries the standard plan's figure (M.4) as well as its own, so the difference (concrete per foot as built against the table's) is in the model. Across many projects the route in M.8 measures what share of elements build standard, modified and bespoke, which is how the next family option gets chosen. | After M.4 and M.8 |
| M.12 | Build a corpus. About 300 public projects are to be modelled by an agent on a conformed.ai worker, which holds the plans and keeps the models (decided 2026-11-17); BidSheet.ai consumes the result as reference data (its rows 5.23 to 5.26). BIMForge's part is to be driven unattended: a project is a folder of specs built in one command, every failure is a structured report an agent can act on, each model is compared to the engineer's published bid quantities per pay item with a report of what agrees and by how much, and every element carries its route (M.8). Staged by structure type, starting with what the Caltrans pack covers; the share built standard, modified and bespoke after each stage says which family or pack to deepen next (P.10, P.11). | After M.8, staged |
| M.13 | Derived features: what the model implies, computed and kept. At build, for each element, from the geometry and relationships already in the model, never typed in as a property. **From the alignment:** grade and cross slope at its station, curve radius, skew to the line, change in elevation along its run. **From the ground** (existing and finished): cut depth or fill height, depth of excavation to the bottom of footing, height of a deck or cap above ground (the falsework height), ground slope across the footprint. **From borings** (M.15): distance to the nearest one, thickness of each material an excavation or pile passes through, blow counts over a pile's length, depth to rock against pile tip, groundwater against the bottom of excavation. **From other elements:** what bears on what, clearance over a road or channel, distance to existing structures and live traffic. Each value is stored beside the element with the method and its version, outside the IFC, so a feature is recomputed from the kept model when its definition improves. `model-elements` sends them (M.6). Exact coordinates are not a feature; district, county and site elevation are. | After M.6, feature by feature |
| M.14 | Existing ground in every corpus model. The alignment features need only the line the families already build; the ground features need a surface. Plan-sheet contours already become terrain (`est-bim contours`, `contour-surface`, with `terrain-diff` against public elevation data as the check); the corpus build (M.12) makes it a step of every project and writes the surface into the model. | With M.12 |
| M.15 | Borings in the model. The log of test borings is a drawing on the plans, and reading it is already built outside this repository: conformed.ai's `geotech` app extracts holes, layers (USCS symbol, description, bedrock and fill flags), samples with blow counts and refusal, lab tests, groundwater observations and coordinates into a standalone database, as printed, with alignment, station and offset where the sheet gives them. BIMForge reads that export and writes each hole as an IfcBorehole with its IfcGeotechnicalStratum layers (IFC4X3; on IFC4, which has neither, as proxies with the same properties), placed by station and offset on the project's alignment, or by coordinates where the sheet prints the zone. conformed.ai does not convert coordinates and has no export or API for the data yet: both are needed first. Borings first on projects with piles, deep excavation or walls. | After an export exists in conformed.ai |
| M.16 | A model exports the spec that builds it. Each element built by a family names the family and the parameters that built it (M.2), and the model names its spec (M.6), so `est-bim` writes a spec back out of a model: family, parameters, paycodes, tables and project. The gate is the round trip: build, export, build again, and the second file is the first, byte for byte. It is how an edit made in another tool (a project tool changing a height, a station, a row) returns as a spec change and a rebuild, with the stable GlobalIds (C.2a) keeping schedules, costs, approvals and checks attached. It also recovers a spec for a model whose spec was lost, and shows what a private family folder does that no spec states. A bespoke `bimforge.author` model has code where a family has parameters: it exports the parameters its author declared and says what it could not. | After M.2 and M.6; to keep in mind, not scheduled |
| M.17 | Quantities in the standard sets. `build` writes every element's quantities as `Qto_BaseQuantities` and `dxf2bim` as `Qto_TakeoffBaseQuantities`; neither is a buildingSMART template, though the `Qto_` prefix is reserved for them, and importers and IDS checks look for the per-class sets (`Qto_WallBaseQuantities`, `Qto_FootingBaseQuantities`, `Qto_BeamBaseQuantities`, ...). Write each element's standard set with the standard meanings, and move BIMForge's own values into a `BIMForge_` set: the volume-equivalent `Height` (V / (L x W)) that keeps count x L x W x H equal to the volume on any solid, and whatever a class's standard set has no name for. M.3's formulas move with them: the B3 box (`Length * Width * Height`) uses names both the wall and footing sets have, with the same meaning, so it is unchanged; `CrossSectionArea * Length` needs a set that has `CrossSectionArea` (footing, beam, column, member, pile; not wall). Readers known to take `Qto_BaseQuantities` today are told in the CHANGELOG, and both names are written through one release. Checks follow the move: `est-bim check` names the class's standard set where the element has one, and `carry_forward` moves a check keyed to a `Qto_BaseQuantities` quantity onto the same-named quantity in the standard set, so it reads current or lapsed, never gone. | First step done in #118 (0.1.132): `Element.standard_qto` writes a class's standard set beside `Qto_BaseQuantities`, takeoff unchanged. Next: the rest of the move |

## The model through the project

Goal: the model is the project's record through its lifecycle, and the
estimate is one part of it. It is issued, changed, built, tracked and handed
over, and every record a tool adds stays attached through each rebuild. What
is there today: 4D schedules with planned, baseline and actual dates (P6 and
MS Project in); BUDGET, ESTIMATE and TENDER cost schedules; checks as
IfcApproval (M.5); stable GlobalIds (C.2a); `carry_forward`, which keeps
another tool's additions on a rebuilt model; and the spec as the source of
every edit (2026-11-18, M.16). The rows are proposed and their place in the
order of work is the owner's call.

| ID | Item | State |
|---|---|---|
| L.1 | Issued states. A model says what it was issued for and at which revision: `BIMForge_Model` gains `Purpose` (estimate, bid, coordination, construction, record) and `Revision`, both from the spec, and an issued model is never changed silently. The issue states and their names are the owner's call. | Proposed |
| L.2 | What changed between two builds. `est-bim diff` compares two models by GlobalId: elements added, removed, moved, resized or with changed quantities, with the dimension and quantity differences per pay item, in a machine-readable report. It is the backbone of a change order and of a revised estimate. | Proposed |
| L.3 | Elements divided as the work is done. E.7 does it for earthwork. For structures, a construction breakdown beside the takeoff one: pours between construction joints, lifts, stages and segments, each an element a 4D task takes, their quantities summing to the takeoff's. | Proposed, after E.7 |
| L.4 | Progress against the pay items. The quantity installed to date per pay item, from the elements whose tasks are complete or from progress a tool recorded (IfcTaskTime completion, carried forward), gives progress pay estimates and earned value against the BUDGET schedule and an ACTUAL one. The bid items become the contract's pay items. | Proposed |
| L.5 | Existing, new, temporary, removed. Every element states its status (the `Status` of its class's common property set: NEW, EXISTING, DEMOLISH, TEMPORARY), and temporary works are modelled: falsework, shoring, cofferdams (P.8), traffic control stages (#76), removals (W.1). | Proposed |
| L.6 | Locations. Work is planned and tracked by place: the IFC4X3 facility tree (C.13), a tree from a spec (W.9), and work areas as IfcZone (stages, pour areas, haul segments), so a schedule, progress or cost rolls up by location. | Proposed, after C.13 |
| L.7 | Fitness for use. A model measured off PDF plan sheets is fit to price, not to stake. The model and each element say what they are fit for and how accurate they are (a designer's file, a measured sheet, an assumption; the citations of W.13), so a project tool knows what to trust. The sheets' NOT FOR CONSTRUCTION LAYOUT note becomes a property of the model. | Proposed |
| L.8 | As-built. Survey and field changes return as spec changes and a rebuild (M.16), with the issued revision kept beside it (L.1), so the record model is built as every other model is. | Proposed, after M.16 |
| L.9 | A neutral command name. BIMForge's commands are `est-bim` and `est-sheets`, named in the estimating plugin's `est-` family beside the plugin's own `est-schedule` and `est-takeoff`. Add a `bimforge` entry point with the same subcommands, keep `est-bim` and `est-sheets` as aliases for a stated deprecation window, and write the docs for both uses. The plugin's skills move to `bimforge` within the window; the aliases go only after they have. | Ruled 2026-11-28: the alias and the deprecation. The window's length is still to set |

## Agency packs

Goal: an agency engineer or a bidder models a job from the agency's standard
plans without transcribing a table, and the public repository carries a whole
road-and-bridge project built that way. One pack per agency: the state, then
the cities and counties whose standards we build to. `docs/agency-packs.md`
is the brief for building one.

| ID | Item | State |
|---|---|---|
| P.1 | The pack and its tables. `bimforge.caltrans` ships the 2025 Standard Plans tables (B3, D80, D84, D89, D90) as package data, moved from `data/caltrans-2025/tables/`. A spec names them with `params.tables_pack` (one or a list, `caltrans/2025/d89-pipe-headwall`), and its own `tables_file` merges over them: a D90 headwall takes D90 and B3 from the pack and its field-varied schedule from the project. | Done in #78 (0.1.123) |
| P.2 | Example fixtures. The B3 and D84 example table files hold illustrative rows that differ from the standard plans; the D80 and D89 ones are true subsets. Point the example specs at the pack and delete the fixtures. Changes the example outputs, so it is its own PR. | Next |
| P.3 | The Caltrans part of the dictionary moves into the pack. Of the dictionary's 22 classes, 21 are Caltrans types (the barriers, B11-51 handrailing and its parts, the D90 guardrail, the B3 walls and footings); the reinforcing bar and the 19 properties are not. Split it: properties and agency-neutral classes stay in the core dictionary, the Caltrans classes go to a Caltrans dictionary that references them, and `bimforge.author.family_dictionary`, through which the families now read their names (X.4), reads both. X.4 merged without the split, so nothing blocks it. | Next |
| P.4 | The Caltrans family modules move into the pack: Type 842 and 732SW barrier, B11-51 handrail, B3 walls, B9 approach slab, D80 culvert, D84 wingwall, D89 and D90 headwalls. Family names in specs do not change. The old import paths stay as shims until the estimating plugin and private family folders import from the pack. | After P.3 |
| P.5 | Girder bridge family: spans, girders, deck, abutments and bents on an alignment, barrier from the pack. Picked out of the bespoke bridge models in the private Work repository and made IFC4.3 compliant as each type moves in (see the 2026-11-20 decision); their line and mirror helpers become public kernel first. Foundations come with it from the start (pier footings, pile caps or drilled shafts to the bed), since a crossing that stands in water needs them more than any other part. Today's only bridge family is `bridge-standard`, a CIP box girder with no foundations or reinforcing. | Next, third (after P.6 and G.9) |
| P.6 | Road corridor family: alignment, typical section, pavement layers and earthwork between daylight lines, generalised from a private trail family. In IFC4.3's terms, as buildingSMART's road scene and samples write it: IfcRoad > IfcRoadPart (ROADSEGMENT > CARRIAGEWAY, SHOULDER), an IfcCourse per pavement layer typed by IfcCourseType (PAVEMENT, CORE, ...), IfcEarthworksFill and IfcEarthworksCut between the daylight lines, the bodies as IfcSectionedSolidHorizontal along the alignment's IfcGradientCurve, quantities in `Qto_CourseBaseQuantities` and `Qto_EarthworksFillBaseQuantities`, and cut and fill against the terrain (G.9). | V1 done in #118 (0.1.132); V1.1 (slope rules, automatic walls, guardrail, dimensions and formulas) done in #122 (0.1.132). Part C, a shared-use path beside the road on its own profile (path gaps, an equestrian tread, own stretches with their own alignment), done in #126 (0.1.133). Earthwork next: the E rows |
| P.7 | Demo project in the repository: an imaginary road with a bridge, a culvert and a wall, built in CI from specs alone, pay items keyed by Caltrans standard item codes, with a 4D schedule and a TENDER cost schedule, opening in any IFC4X3 viewer. The item codes to use are the owner's call. | After P.5 and P.6 |
| P.8 | Agency-neutral families from private folders, into the core: lofted retaining wall, soldier pile wall, soldier pile and sheet pile cofferdams, with their steel shape tables as catalogs keyed by dictionary class; seven geometric gate checks; culvert options (channel transition, skewed section, headwall set to an elevation). A family moves once it emits its types from the dictionary. | Later |
| P.9 | Split the pack into its own distribution, registering through the `bimforge.families` entry points and a table-pack entry point. Do it when a second agency pack exists or the pack needs its own release cadence, not before. | Later |
| P.10 | Caltrans survey: inventory every 2025 Standard Plan and Standard Specification section, then a dictionary class for every type, series by series, and a pay item dictionary from the standard item codes. Today the manifest covers the B series and D80 to D91 (91 sheets), five tables are transcribed and eleven classes exist. | Next: needs someone assigned |
| P.11 | City of Sacramento pack: the same survey over the city's standard drawings and standard specifications. Starts from the inventory; the S-280 and S-290 pipe inlet and outlet structure tables already exist in a private family and move in with it. | Next: needs someone assigned |
| P.12 | Pack mechanics for more than one agency: a conformance test every pack passes (declared tables ship, table names are class codes, manifest present), and `est-bim` listing the packs and their tables. | With P.11 |

## Family readiness

What each shipped family's output carries, measured on 2026-11-25 by building
its shipped example at 0.1.132 and reading the file (elements other than
reinforcing bars). It replaces the "done for the B3 wall, the other families
next" tails of X.6, M.1, M.2, M.3, M.8, M.9 and M.17: this grid is the list of
what those rows still owe. A family is ready when its row is full, and a test
holds every family to its row (W.17).

| Family | Typed (X.6) | Class reference (M.1) | Dimensions (M.2) | Formulas (M.3) | Route (M.8) | Standard quantity set (M.17) |
|---|---|---|---|---|---|---|
| B3 retaining wall | all | all | all | all | all | none |
| Road corridor | 65 of 83 | 82 of 83 | 82 of 83 | 82 of 83 | none | 82 of 83 |
| B11-51 tubular handrail | all | all | none | none | none | none |
| Type 732SW barrier | 52 of 58 | 52 of 58 | none | none | 4 of 58 | none |
| Type 842 barrier | 4 of 10 | 4 of 10 | none | none | 4 of 10 | none |
| Bridge (standard) | none | none | none | none | none | none |
| Box culvert (D80) | none | none | none | none | none | none |
| Culvert wingwall (D84) | none | none | none | none | none | none |
| Pipe headwall (D89) | none | none | none | none | none | none |
| Culvert headwall (D90) | none | none | none | none | none | none |

Not measured, having no shipped example to build: approach slab, spillway,
headwall 926, pipe supports. No family is ready. The two furthest along each
lack one column: the wall its standard quantity set, the corridor its route.

## Whole-job families

Goal: a whole public job, every bid item, is built from parameter files with no
job-specific code. From a sort on 2026-11-22 of the 18 scripts (about 4,650
lines) that built the first whole-job reference model (see Decisions): about
half the code becomes families, a fifth is already here or belongs in the
kernel, and the rest is particular to that job. A second from-scratch design
is expected to add to this list.

Families, in the order that unlocks the most bid items across the first three
target jobs:

| ID | Item | State |
|---|---|---|
| W.1 | Placed along an alignment. One generic family for what is a run or a count at a station and offset: barrier and railing runs, fence, temporary barrier and screens, crash cushions, drums, and removals of the same (an existing element, marked for removal). A section or a symbol, a station range or a station, a side and an offset; the IFC class and predefined type by kind of item. Where the plans do not dimension the section it is an assumption, and the element says so. The road corridor already places guardrail and walls along its own alignment (P.6 V1.1); this family takes that placement out of the corridor so a job with no corridor has it, and the corridor uses it. | Stage 4, first |
| W.2 | Drainage run. Inlets, pipe runs by station and invert, flared end sections, rock slope protection, and removals, as IfcPipeSegment, IfcDistributionChamberElement and their ports, sized from the D-series standard plans in the pack. | Next |
| W.3 | The road corridor (P.6) on a job that is not a road job: a narrow paved strip along a structure, trench surfacing over a pipe, removal of existing surfacing, and structure excavation and backfill to the plans' limits of payment, in layers where the specifications pay them apart. | Stage 4. P.6 is done through V1.1 |
| W.4 | Sound wall on drilled piles: piles at a spacing with skips where the plans straddle a utility, pile caps, the barrier under the wall, wall panels between expansion joints, coating by face. Needs the masonry sound wall standard plans in the pack's manifest, which leaves that series out today (P.10), and the 842SV variant in the barrier family. | After W.1 |
| W.5 | A drilled-pile part, for any family with piles: the cage (bars and spiral by pitch zone) and inspection pipes. Weight is bar length times weight per foot, never solid volume times density, so faceting cannot move a pay quantity; a spiral is a shell of the same steel volume, not a helix. | With W.4 |
| W.6 | Sign installation: panel, posts sized and counted by the specification and the standard plan, footing, from a sign schedule. On nearly every job as construction area signs. | Later |
| W.7 | Barrier-mounted lighting and conduit, from the electrical standard plans: electroliers, pull boxes, conduit runs with their fittings at boxes and expansion joints, joined by ports. | Later |
| W.8 | Masonry at the unit: every block by panel and course, grout, bars and joint filler, as a detail level of W.4, for checking a masonry price. | Later |

Kernel and commands, for what the job scripts did that is not a family:

| ID | Item | State |
|---|---|---|
| W.9 | A facility tree from a spec, as a command: elements sorted into IfcFacility and IfcFacilityPart nodes by rule, with a report of what matched nothing. Today a tool in the private repository run after `federate`. With it, a lighter copy of a model for viewers (faceted solids as triangulated sets, voids as interferences), which that job also scripted. | Next |
| W.10 | Terrain from a designer's surface (the LandXML reader is X.11): a LandXML TIN for existing ground and a corridor surface for finished grade, clipped to the work, with a check against the plans' cross sections. Beside G.9, which fetches public elevation data where the designer's is not supplied. | With G.9 |
| W.11 | Place a plan sheet by its station labels: match each label's foot on the drawn line to the alignment, fit the transform, and refuse above a stated residual (the job that did this held 0.2 ft over the line). It is how anything is measured off a sheet in project coordinates, so it belongs with `est-bim calibrate`. | Next |
| W.12 | The model against the agency, per pay item, as an output of the takeoff: official quantity, modelled quantity, difference and element count. The corpus stores it (conformed.ai's item coverage); a difference is reported, never tuned away. | Next |
| W.13 | Cited parameters. A spec's parameter may carry the sheet it was read from, and an assumption its reason, and the build can be told to refuse a parameter with neither. The reference job's parameter files already do this by comment (about 860 lines, every value cited); it becomes part of the spec, and what an agent's output is checked for. Feeds the modification record (M.8) and the spec export (M.16). | Next |
| W.14 | A published schema for the spec. The format is defined today only by what `load_spec` and each family accept in code, so a spec is found wrong by building it. A JSON Schema for the spec and for each family's parameters, generated from the families and shipped in the wheel, lets a spec be validated before any build, tells an agent what a family takes without reading its source, and is checked in CI against the shipped examples. | Stage 3 |
| W.15 | Custom code, bounded. A bespoke `bimforge.author` model is the escape for what no family builds, and stays one. It declares what it is based on (M.8), exposes the values it was written around as parameters with their citations (W.13), and is built by the same command through the same gates, so it counts in the yield as custom and not as nothing. A job script that reads no spec is not a model the factory accepts. | Stage 3 |
| W.16 | Yield, reported. For a model: bid items and elements by route (family, modified, placed, custom, no geometry, not modelled), from the route each element records. Written beside the takeoff and stored by the corpus with the item coverage. It is the number under "Destination", reported after every family that lands. | Stage 4, with W.1 |
| W.17 | A readiness test. One test builds every shipped family's example and holds it to its row of the grid under "Family readiness": a column a family has reached cannot be lost, and a new family ships with a full row or says which column it lacks and why. Families with no shipped example get one. | Stage 2 |

Not families, and where they go: existing utilities drawn for a clearance check
are the overlap gate (G.2); traffic control layouts and staged overlays wrote
no IFC and are issue #76.

## Earthwork

Goal: earthwork as first-class elements: measured, priced and scheduled as
it is built, shown changing the ground in a 4D view, and read the same by
any IFC tool. Ruled 2026-11-25 with the goal order under Decisions. The road
corridor's earthwork (P.6) measures soundly: from the subgrade, so the
pavement is not counted twice, and in exact columns between the design
surface and the ground. What these rows change is what that measurement
becomes. Figures are from the hypothetical road-and-bridge test project's
corridor (9,319 ft, two bridges, 61 cut and 64 fill bands).

Order (set 2026-11-25): the shapes and checks first, then what decides a
balance, then the 4D work, then the agency comparison.

1. E.5 and G.5, with stage 1 (gates clean): the earthwork's shapes and its
   carve check are trusted before its numbers are worked on, and everything
   after is written in its final form.
2. E.3, E.2, then E.4's stripping, before the test road's corridor is called
   final: each changes its balance or its cost. E.2 leans to rock and soil
   as two elements per band, since a schedule takes rock apart. Stripping comes
   first in E.4 because it lowers the ground every volume is measured from;
   then keying and benching, then unsuitable material; structure excavation
   joins the haul when the families that dig it supply it (P.5).
3. E.7, after E.2 and E.3, whose segments and materials it divides by.
4. E.1 when ProjectCommand can apply a cut to the ground in plan; worth most
   after E.7, so a 4D view has the pieces to show.
5. E.6 with W.12 (stage 4), when models are compared with bid quantities.

| ID | Item | State |
|---|---|---|
| E.1 | The existing ground stays whole, and a cut voids it. The corridor already writes each cut voiding the TERRAIN (#364), the standard form, and the one a 4D view needs: a viewer takes a cut out of the ground when its task is done, where a terrain carved at build time shows every pit from the first day. The cost is in the viewer: a full 3D boolean of 61 cuts against the test road's terrain did not finish in 50 min, so that project wrote its cuts unhosted. The ground is a height field, so a viewer can apply its voids in plan, far more cheaply; ProjectCommand is asked to. The finished grade as a surface of its own is G.10, so a viewer that can do neither still shows the end state. The carve stays, as a check (G.5). | Planned |
| E.2 | Rock and soil apart. A cut is one volume with one swell today, and records only how deep the rock lies (`RockDepth`), though the corridor knows the rock surface (`rock.depth_at`). Each cut is split there into soil and rock, each with its own volume, swell and pay code, and the mass haul takes rock's own bulking (bank rock to compacted rockfill). The test road's balance was made outside BIMForge with rock at 4x soil and its own 30 % swell, which the model could not state. | Planned |
| E.3 | The haul ends at a structure. `masshaul.py` runs one cumulative ordinate down the whole line, across bridges, so a balance can rest on hauling across water. A structure gap ends a haul segment; the mass haul reports each segment's balance, and material crossing a structure is a stated choice, not an artefact. | Planned |
| E.4 | The earthwork a model leaves out: clearing and grubbing; topsoil stripped under the cut and fill, and its replacement; fills keyed and benched into hillsides; unsuitable material; and the structure excavation and backfill of the other families (bridges, culverts, walls), which never reach the road's mass haul. Each is a pay item and each moves the balance. | Planned |
| E.5 | Earthwork written as triangle meshes. Each band is written as an IfcFacetedBrep whose coplanar triangles are merged into faces (`bimforge.author.facets`). The ground side follows the terrain's triangles, which are seldom coplanar, so the merge saves little and costs much: on the test road's 64 fills, 50,113 merged faces against 58,494 triangles, but about 180,000 entities and 8.8 MB against about 130 entities and an estimated 2.5 MB as IfcTriangulatedFaceSet (one point list and one index list per element), on a 29.9 MB file. The merge is also where the shapes broke: a cut band written 81 % under its volume, and a fill face of 112 points enclosing 2.69 m2 with two holes, which web-ifc could not triangulate. The volume in the quantity set is computed from the columns, not read off the shape, so it does not change; a closed IfcTriangulatedFaceSet (`Closed` true only when it is) is a solid whose volume the post gate checks as now; Revit and Tekla read it through IFC4; web-ifc loads it fastest. The cost is the look: edge views draw every triangle where merged faces drew clean outlines, so viewers are asked to draw feature edges only. **Backup:** IfcPolygonalFaceSet, the same indexed point list with merged polygonal faces and inner loops, if triangle edges look wrong in practice; it keeps the merge, so the slivers are fixed there first. | Planned |
| E.6 | The agency's method beside ours. Earthwork volumes are exact; an engineer's quantity is usually average end areas between cross sections at 25 or 50 ft. Courses already report both (`average_end_area_cf`); earthwork reports both too, so a difference in W.12 is the design's and not the arithmetic's. | Planned |
| E.7 | Earthwork divided as it is built. Beside the 100 ft takeoff bands, earthwork can be divided as the work is scheduled: cut and fill per haul segment (E.3), fill in lifts (`bimforge.author.lifts`), rock apart (E.2), each an element a 4D task is assigned to (`est-bim schedule`). | Planned |

## Geometry: checks and outputs

From a review on 2026-11-14 of how bodies are created and checked, against
how open-source CAD kernels work. The ten shipped examples were rebuilt and
measured: every body is a closed solid, 139 of 158 are exact parametric
solids (extrusions and revolutions), and each matches its stated volume
within the gate's 0.5% tolerance. These rows are not yet listed in the
platform roadmap's Phase 4.

| ID | Item | State |
|---|---|---|
| G.1 | The QTO and bar-schedule workbooks are not byte-identical between rebuilds. `openpyxl` overwrites the modified time on save, so pinning it in `emit_qto.py` and `emit_bbs.py` has no effect; the created time is pinned correctly. `takeoff_workbook._save_deterministic` rewrites the modified time after saving: reuse it, and test it. | Next (bug) |
| G.2 | An overlap gate. No check finds two elements occupying the same space, which is how a headwall's double-counted concrete passed (10.134 against 9.967 cy, #24). Bounding boxes first, then the common volume, with an opt-out for catalog examples that place alternatives together. | Next |
| G.3 | Two outputs disagree with the IFC. STEP writes a post as a true cylinder where the IFC writes the equal-area polygon: +0.64% on the posts alone and about +0.25% on their element, inside the 0.5% tolerance today and outside it at fewer segments. The DXF plan of a tube is drawn at the origin, ignoring its position and axis. | Next |
| G.4 | Orientation checked face by face. Edges are compared undirected and volumes taken absolute, so one flipped face lowers the stated and the emitted volume together. A directed-edge check in `mesh_topology`. | Next |
| G.5 | What a terrain carve that cannot run does. The carve (`bimforge.terrain.solid.carve`) closes the ground into a solid and subtracts each excavation with a mesh boolean; it gives up when the optional mesh libraries (`trimesh`, `manifold3d`) are missing or the boolean raises (a ground with holes, a bad excavation solid), and the build goes on with the open surface and `Carved: false`. That hides four things: `Carved: false` reads the same whether no cut was asked for, the libraries were missing or the boolean failed; the same spec builds different files where the libraries are and are not installed; everything that reads the ground (M.13, G.2, G.10) sees the pits full; and which cuts are into existing ground is not known. It also checks nothing when it succeeds: the volume removed is computed and thrown away, and success is not tested for a closed result. A boolean that never returns (61 cuts against a test road's 3DEP mesh ran past 50 min) has no fallback at all. Ruled 2026-11-25: a build that asks for cuts **fails** when the libraries are missing (an install fault, and builds stay identical everywhere); a boolean that raises or runs past a time limit keeps the open surface, and the terrain's provenance records `CarveStatus` (not asked, libraries missing, boolean failed, timed out, carved) beside `Carved`; a carve that succeeds is held closed and its removed volume is compared, in the post gate, with the excavations' own. The carve becomes that check, not the terrain a model ships (E.1). | Ruled; next |
| G.6 | The post-gate tessellates the written IFC twice, at different settings on purpose: `_ifc_mesh_check` finely (an angular deflection of 0.1) to measure the solid the file states, and `_ifc_solid_body_check` at the defaults to test the mesh as a viewer draws it. One pass cannot serve both unchanged. Worth doing: skip the topology of surface bodies, which is computed and then set aside. | Later |
| G.7 | Owner's call. Whenever build123d is installed, every build imports it and runs `true_volume_check`, which rebuilds each solid in OpenCascade, with or without STEP output. On the bridge example that is 4.6 s against 1.7 s without it: about 1.3 s is the import and about 0.8 s the check, so both have to be skipped to get the time back. Limiting them to STEP builds or a gate flag is faster, and gives up a second kernel's opinion on every solid. | Not ruled |
| G.8 | Owner's call. Formwork contact area counts side faces that lie against another element. Measured on the examples and not yet verified: 6 to 22% of side area on the D90 headwall, 40 to 46% on the retaining wall's footings. Whether a contact is a joint that needs a bulkhead is an estimator's judgment, so a deduction would need a flag per element from the family. | Not ruled |
| G.9 | Terrain from a spec and a command. `bimforge.terrain.attach_terrain` fetches USGS 3DEP existing ground (the 1 m DEM, or the lidar point cloud's classified ground), shifts it to the project's vertical datum through NOAA NCAT, meshes it, carves the excavations into it and adds it as an IfcGeographicElement TERRAIN with its provenance. Nothing outside the library calls it: a spec has no `terrain:` key and `est-bim` no command, so a model gets terrain only from a script. Add both, over the spec's footprint and margin, with the same caching so rebuilds stay offline. The corridor's cut and fill (P.6) is measured against it. | Done in #127 (0.1.133): the top-level terrain: block for every family (USGS 3DEP DEM or lidar, over the model's footprint, cached), the road corridor's ground: {source: terrain}, the shift from project.vertical_datum (NAVD88 none, NGVD29 by NOAA NCAT), and est-bim terrain |
| G.10 | Finish grade, examined. A model writes its existing grade as one surface (the TERRAIN element, voided where the work cuts it), but its finish grade only as the tops of what is built: the IfcCourse solids, the IfcEarthworksFill bodies, the face a cut leaves, a structure's concrete and backfill. No one surface says "finish grade", so nothing can stake it, feed it to machine control, or compare it with the existing grade surface to surface. Examine whether to write one: what it would be built from, how IFC4.3 carries it (IfcGeographicElement offers TERRAIN and USERDEFINED, no design surface; what buildingSMART's road samples and the LandXML and machine-control consumers expect), and whether takeoff or the earthwork check would read it. A finding first, then a row to build it if it is worth it. | Next: examine |
| G.11 | The pipe-supports family's own datum. It writes z = elevation - z0 (`local_origin`, `pipe_supports.py`), where every other family writes z = elevation - `project.base`'s elevation (`ProjectContext.local`). With `project.epsg` set and a base elevation other than z0, its IfcMapConversion OrthogonalHeight is off by (z0 - base elevation): the model sits that far from its true elevation in every georeferenced consumer. Found in the review of the family-frame fixes (2026-11-25); out of their scope, no shipped example. | Open |

Considered and not taken up:

- One OpenCascade solid as the source of every output. A B-rep cannot
  give back the parametric solids the IFC states, and Revit and Tekla
  import a circle-profile extrusion as a native pipe or rod only because
  the file says it is a circle. It would also replace "quantities from the
  emitted faces".
- `WarpedStem` stating its analytic volume, 0.3% off the facets it emits.
  That is the documented rule for warped and curved primitives: the closed
  form is the pay quantity, and the faceted volume is held to it within
  tolerance.
- Stable names for faces. Faces are classified by direction on every read
  and no face identity is stored anywhere, so there is nothing to keep
  stable.
- Exact-arithmetic or all-manifold booleans. The degenerate-geometry bugs
  on record came from export precision and from readers' kernels, and each
  was fixed more cheaply.
- A cache of built geometry. A build takes 2 to 5 s and the geometry under
  10 ms of it.
