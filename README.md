# bimforge

A standalone CAD/BIM toolkit in Python: measure 2D plan sheets, author
parametric IFC models, roll them up into quantities, stage them in 4D/5D, and
produce control, layout and structure sheets.

- **`bimforge.bim`** — DXF → IFC authoring (IFC4X3 by default, exact
  extrusions and alignment sweeps), IFC → quantity takeoff, plan-sheet
  calibration and vector measurement, georeferencing, 3D KML/KMZ for Google
  Earth, 4D schedule embed/read-back (`IfcWorkSchedule`) and 5D cost and
  resource loading (`IfcCostSchedule`). Schedule readers for GanttWarrior JSON,
  Primavera P6 XER and MS Project MSPDI live here too.
- **`bimforge.author`** — the structure-family kernel: alignments, section
  prisms, battered walls, reinforcing bars, plates, saddles, spillways,
  standard-plan families, with quantities taken from the emitted geometry and
  never from a parallel formula.
- **`bimforge.sheets`** and **`bimforge.cad`** — sheet production and the
  org-neutral DXF/KML/geo engine, styled by pluggable **style packs**.
- **`bimforge.terrain`** — terrain grids, watertight terrain solids and
  excavation carves from point clouds and contours.

## Install

```bash
pip install bimforge            # IFC stack included (ifcopenshell, ezdxf, shapely, pyproj, numpy)
pip install 'bimforge[all]'     # + PDF plan sheets, matplotlib drawing, build123d exact solids
pip install 'bimforge[terrain]' # + point-cloud / mesh terrain
```

Two CLIs ship with the package:

```bash
est-bim --help      # dxf2bim, ifc2dxf, takeoff, schedule, cost5d, kml, calibrate, measure, build, ...
est-sheets --help   # control / layout / structure sheet production
```

## Your own families

`est-bim build spec.yaml --family-path families/` resolves the spec's
`family:` from any module in `families/` that exports
`FAMILIES = {"my-wall": build}`, alongside the shipped families and the
`bimforge.families` entry points. A spec can also carry `ifc_surfaces:`
(colours merged over the style pack for that build) and
`gate: {unread_params: warn}`, which reports any param the family never read.
A table-driven family reads only the catalog row it selects, so give its
spec `gate: {ignore: [tables]}`. A project's tables that change a packaged
value make the elements that read it `modified-by-value` (M.8, M.9), listed
by `gate: {modified: warn}` (the default) and failed by `modified: error`. The Caltrans 2025 Standard Plans tables ship
in `bimforge.caltrans`: name one with `params.tables_pack:
caltrans/2025/d89-pipe-headwall` (or a list), and put the project's own rows in
`tables_file`, which merges over them. Family module names must be unique: the
folder is imported by plain module name.

## Existing ground

A top-level `terrain:` block gives any spec's model its existing ground: one
IfcGeographicElement TERRAIN from USGS 3DEP, over the plan extent of the
model's elements grown by `margin_ft`, with its provenance. It needs
`project.epsg` and a real `project.base`. 3DEP heights are NAVD88: the shift
to the project's datum is `vshift_m` when given, else none for a NAVD88
`project.vertical_datum`, NOAA NCAT at the base point for NGVD29, and any
other datum fails until `vshift_m` is given. The road corridor measures its
cut and fill against the same ground with `ground: {source: terrain}`
(`ground: {source: plane, ...}` stays for tests and the shipped example).

```yaml
terrain:
  source: dem          # dem (3DEP 1 m DEM, default) | lpc (lidar bare earth)
  cache: terrain/site  # path stem, relative to the spec's directory; required
  margin_ft: 200       # around the footprint (default 200)
  spacing_m: 1.0       # cell size, in METRES (default 1.0)
  vshift_m: 0.71       # optional: overrides the datum rule
```

`est-bim terrain SPEC [--refresh] [--family-path DIR]` builds the model in
memory (finding families as `est-bim build --family-path` does), fetches the
ground (or reads it from the cache) and reports its footprint, cells, source,
vintage, quality level, shift and cache files; after it, `est-bim build`
reads only the cache (except the 3DEP work-unit lookup, which is retried on
each build while it has given no answer). `est-bim build --check-only` still fetches the terrain
when the cache is cold, since the build adds the ground before the check-only
return. A build never refetches by itself: when the footprint changes (a
longer wall, another `margin_ft` or `spacing_m`), it fails naming the cache
until `est-bim terrain SPEC --refresh` fetches the new area; so does an
NGVD29 shift cached for another base point. `--refresh` fetches every cache
again: the DEM, the NCAT shift and the work-unit vintage. On `source: lpc` a
cached grid that covers the new footprint is used as it is, another
`spacing_m` fetches by itself (the grid's file name carries its spacing), and
`--refresh` re-bins the LAZ tiles already on disk, downloading only the ones
missing (delete the `<cache>-LPC` folder to download them all again).

A ground surface (the TERRAIN, or a design grade) is written as an
IfcTriangulatedFaceSet of exactly its own points and triangles, in their
order, so a TIN round-trips vertex for vertex. `attach.add_terrain` and
`attach.add_surface` with `faces="merged"` write it losslessly in fewer
faces instead: triangles that lie in one plane and meet edge to edge are one
IfcIndexedPolygonalFace of an IfcPolygonalFaceSet (with its holes, an
IfcIndexedPolygonalFaceWithVoids), every point one of the mesh's own,
unmoved, and every corner a neighbour ends at kept, so the area and plan
footprint are the mesh's; a ground where nothing merges stays an
IfcTriangulatedFaceSet. `est-bim build --ifczip`, or any IFC output named
`.ifczip`, writes buildingSMART's zipped form: one deflated member,
`<stem>.ifc`, and nothing else.

## Design grades

`terrain:` stays the one existing ground; a top-level `surfaces:` list adds
design grades, each an IfcGeographicElement USERDEFINED in the IfcSite named
by its ObjectType (FINISHEDGRADE, EXCAVATIONGRADE, BACKFILLGRADE, SUBGRADE),
with no pay code. Nothing is added without the block.

```yaml
surfaces:
- source: landxml        # a labelled LandXML 1.2 <Surface> TIN
  path: design.xml       # relative to the spec's directory
  surface: FG            # its name; needed when the file has several
  role: finished         # finished (default) | excavation | backfill | subgrade
  name: Finished grade   # optional; the element's name (default: the surface's)
- source: earthwork      # a grade per structure excavation and backfill
  roles: [excavation, backfill]   # optional, both by default; add
                                  # material for the ground a dig takes away
```

A LandXML surface is read as written: its visible faces in file order and
the points they use, unmoved; faces marked `i="1"` are left out, so it ends
at its visible faces (a Boundary is not applied); the elevation range is the
points', never the Definition's elevMin; points are northing, easting,
elevation in the file's `<Units>` (USSurveyFoot, foot or metres), scaled to
the project's foot. A surface not in the file, several with none named, or a
file in another EPSG code than `project.epsg` is refused. `est-bim
landxml-surfaces FILE` lists a file's surfaces. The surface cites the file
it was read from as a document reference (below); `BIMForge_Terrain.Source`
still names it too, deprecated, until the next release.

`source: earthwork` writes an EXCAVATIONGRADE for each structure excavation
(an IfcEarthworksCut that is not the roadway's CUT): the faces of the cut
solid that do not face up, its bottom and sides, turned to face into the
dig; a pit's vertical walls are kept in the IFC (a height-field export
such as LandXML out will leave them out and write the wall lines as
breaklines, G.10g). It writes a BACKFILLGRADE for each structure backfill (an
IfcEarthworksFill BACKFILL): the fill's up-facing faces with no fill above,
its top as placed. With `material` in `roles` it also writes an
EXCAVATEDMATERIAL for each structure excavation: the cut's own closed solid,
the ground the dig takes away, an IfcGeographicElement in the IfcSite with
no pay code. Each records the element it came from in BIMForge_Terrain:
`DerivedFrom` holds its GlobalId and `DerivedFromName` its name. Either
entry takes `faces: merged` (above).

Each structure backfill is tied to the excavation it fills, by
IfcRelInterferesElements (the cut relating, the fill related,
InterferenceType `FILL`): `derive_backfill` names its pit, and any other
backfill is placed in the excavation that holds most of its volume. IFC
documents this link as IfcRelFillsElement, but that relationship cannot
relate an IfcEarthworksCut as the schema stands (buildingSMART
IFC4.x-development#1294), so a valid one stands in until it can.

`est-bim schedule` then moves each with its earthwork. Put a dig on a
CONSTRUCTION task, matched to its IfcEarthworksCut: the cut and its
EXCAVATIONGRADE are the task's outputs and the EXCAVATEDMATERIAL its input,
so a viewer shows the ground until the dig starts and the pit's bottom
from then. The task that places the backfill has the fill and its
BACKFILLGRADE as outputs and the EXCAVATIONGRADE it covers as an input, so
the dig's bottom is gone once the pit is filled. Every 4D reader here
(`kml --schedule`, the dashboard, the GIS export) reads an input as taken
away under any task that also has outputs, as Bonsai does.
[docs/4d-contract.md](docs/4d-contract.md) sets out what a task builds (its
outputs) and takes away (its inputs), with this dig and backfill worked
through, and what a reader that plays outputs only gets wrong.

## What a viewer sees

The IFC is written for FreeCAD, Revit and Bonsai as much as for the takeoff:

- A run is **one whole with parts**: a tubular handrail is one
  `IfcRailing` (HANDRAIL) whose rails, posts, returns and pocket mortar are
  its parts (`IfcRelAggregates`); a Type 842 or 732SW barrier is one
  `IfcWall` (PARAPET) over its barrier, end blocks, reinforcing and
  hardware. Any family or script does the same with `Element.part_of`.
- Every kind of part is **typed** (`Element.type_name` → `IfcMemberType`,
  `IfcRailingType`, ...), so twenty posts are twenty occurrences of one
  type with one predefined type, and the standard plan rides in
  `Pset_*Common.Reference` (`Element.psets`).
- What an element **cites** is a document reference: a plan sheet, a
  standard plan, a spec section, the file a surface or alignment was read
  from. One `IfcDocumentInformation` per document, one
  `IfcDocumentReference` per (document, sheet) shared by every element
  citing it (Identification the sheet number, Description the drawing
  code, no Name, as IFC4X3's WR1 asks; a whole file by its Location), and
  one `IfcRelAssociatesDocument` per (reference, detail cited), the detail
  its Description. A family sets `Element.documents`; a spec adds them by
  element name:

  ```yaml
  documents:
  - match: "(?i)footing"          # element-name regex; every match applies
    ifc_class: IfcFooting         # optional
    document: Contract plans      # the set, standard plan book, spec or file
    identification: "24"          # the sheet or detail number
    description: E-1              # optional: the drawing code
    detail: note 16               # optional: the detail cited on the sheet
    location: plans.pdf           # optional; needed with no identification
  ```

  `federate` keeps them, one document and one reference however many
  sources cite them, and `est-bim check` reads a sheet an element already
  cites instead of writing it again.
- The **contract documents** a project is built to (#239): a spec's
  `contract_documents:` block names an agency's edition as a pack, and each
  element then cites the standard plan sheet its family class fixes, with
  its basis as the association's Name:

  ```yaml
  contract_documents:
    pack: caltrans/2025           # <agency>/<edition>, or a pack file
    plans: {document: Contract plans}            # optional
    special_provisions: {document: Special Provisions}   # optional
  ```

  A class that names another agency's plan, or a sheet the edition does
  not list, cites nothing and is warned of. `est-bim citations --ifc
  model.ifc` lists every citation and its basis; a takeoff's elements carry
  them as `citations`.
- Repeated bodies are **instanced** (`IfcMappedItem`,
  `StructureModel.instancing`, spec `outputs.ifc_instancing`).
- Tessellated bodies have their **coplanar facets merged** into planar
  faces, so a box is six faces, not twelve triangles.
- An exact alignment sweep is an `IfcSectionedSolidHorizontal` (IFC4X3).
  For a consumer that cannot draw it as a solid (ifcopenshell 0.9 lofts it
  open; Revit does not open IFC4X3), `outputs.ifc_sweeps: mesh` writes the
  closed mesh instead and keeps the `IfcAlignment`.

## Checking a model before takeoff

```bash
pip install 'bimforge[ids]'
est-bim validate model.ifc [--json result.json] [--ids extra.ids ...] [--no-rules] [--no-overlap]
```

runs every check that ships with bimforge on any IFC and gives one verdict:
the schema and its where and global rules, buildingSMART's alignment checks,
the structure checks the build gate makes on a written file (the spatial
tree and facility parts, quantity formulas, representation types, an
unhosted cut), and the takeoff contract (`takeoff.ids`, each `--ids`
document, and validate's own check that a classified element carries a
quantity to measure in some quantity set, which IDS cannot state;
`takeoff-coverage.ids` is advisory), and an advisory overlap section: two
materials in one place, judged by the file's `IfcRelVoidsElement`,
`IfcRelAggregates`, `IfcRelInterferesElements`,
`IfcRelConnectsWithRealizingElements`, `Status` and schedule first, then by
material roles (G.2); `--no-overlap` skips that section, the slowest on a
large file, and leaves the verdict as it is. It prints one line per section, the element counts per
class, the verdict, and a line naming the buildingSMART rule set it did not
run (`--json -` prints the JSON result instead):

- `clean` (exit 0): every failing section ran and found nothing;
- `issues` (exit 1): a failing section has findings (a check that crashes
  on the file is one);
- `incomplete` (exit 1): nothing failed, but a check did not run or a rule
  could not be evaluated: `--no-rules`, no `bimforge[ids]` (the extra
  installs ifctester for the contract and pytest, which ifcopenshell's rule
  executor imports), or a schema the contract does not cover (IFC2X3);
- `unreadable` (exit 2): the file cannot be opened as IFC. A missing or
  malformed `--ids` document is exit 2 too.

`--json PATH` writes the `bimforge-validate/1` result (`--json -` prints
it): each section's status and findings, the file's sha256, and the
versions used; the library function is `bimforge.bim.validate.validate`.
buildingSMART's normative rules (ifc-gherkin-rules) are not run on your
machine: CI builds every family bimforge ships, with its options, and holds
it to them, and the result names that rule set
(`bimforge/bim/contract/bsi_rules.yaml`).

`bimforge/bim/contract/takeoff.ids` is the takeoff's input contract as a
buildingSMART IDS document, so a Revit or Tekla export can be checked in any
IDS tool before it reaches `est-bim takeoff`:

```bash
pip install 'bimforge[ids]'
python -m ifctester bimforge/bim/contract/takeoff.ids model.ifc
```

A failure there is a pay quantity that would come out wrong or missing.
That a classified element carries a quantity to measure is not in it, since
IDS cannot say "in some quantity set": `est-bim validate` checks it.
`takeoff-coverage.ids` beside it is advisory: it lists measured elements with
no classification code, which the takeoff only warns about.

Every element's quantities are in buildingSMART's standard quantity set for
its class (`Qto_WallBaseQuantities`, `Qto_FootingBaseQuantities`, ...) under
the standard names, where the standard meaning is what bimforge measured,
and the rest in `BIMForge_BaseQuantities`: Count outside a reinforcing set,
the footprint's mean Width, the volume-equivalent Height, and every quantity
of a class with no standard set. One reviewed table,
`bimforge/author/standard_qto.py`, decides. The old generic
`Qto_BaseQuantities` (dxf2bim's `Qto_TakeoffBaseQuantities`) was written
beside them through 0.1.135 and is not written from 0.1.136.
`bimforge/bim/contract/qto_moves.json` says, per schema and class, where each
of its quantities is now ([docs/qto-moves.md](docs/qto-moves.md) prints it).
The takeoff reads the standard set first, then `BIMForge_BaseQuantities`,
then, in an older file, the old set,
and a map's `GrossArea` reads a wall's `GrossFootPrintArea` (IFC4:
`GrossFootprintArea`), so a wall from another tool that states only
`Qto_WallBaseQuantities` is measured too.

## Web pages: takeoff and the 4D/5D dashboard

```bash
est-bim web --ifc model.5d.ifc --map takeoff_map.yaml --official bid.json --serve --open
```

Writes a static site (`takeoff.html`, `dashboard.html`) and the one JSON
document both pages read, the *bundle* (`bimforge.web.build_bundle`,
contract `bimforge-web/1`): elements with their pay codes, quantities and
4D dates, the pay-item takeoff against the official bid quantities, the
schedule with its element links, and the costs per task with their shares
per element. The takeoff page shows every pay item and the elements behind
it; the dashboard scrubs a day through the schedule with earned pay
against cost, labour and per-item pay-quantity curves, and what stands on
that day. Pay is earned as the work is done: over the tasks that build
each element, weighted by the cost and hours spent on it, at the bid
item's unit price. The labour / material / equipment split of a cost
(`est-bim cost5d --costs` records' `labor`, `material`, `equipment`,
`subcontract`, `other`; the estimate's `cost_split`) is written as one
`IfcCostValue` per kind, `Category` naming the kind, and the dashboard can
earn against one kind alone. The pages carry no external library and open from
disk. A host (an editor's bridge add-on) provides `window.bimforgeHost` to
turn a click into a selection; standalone, a click copies GlobalIds.

## Blender: sections along an alignment

The Blender add-on that slides a live cross-section along an IFC4X3
`IfcAlignment` (station and offset sliders, 4D dates, developed elevations,
DXF sheets) is now its own project:
[IfcSection](https://github.com/BrandonLewis/ifcsection). BIMForge does not
depend on it. BIMForge keeps its own copies of the stationing and drawing
modules (`bimforge.bim.alignment_station`, `developed`, `schedule_state`,
`section_style`) for `est-bim stations` and `est-bim elevation`.

## Alignments on a finished model

```bash
est-bim landxml-alignments alignments/*.xml -o alignments.yaml
est-bim add-alignments model.ifc --spec alignments.yaml --path alignments
```

`landxml-alignments` turns LandXML 1.2 alignments into the `pob`/`run`
traverses the authoring layer uses, gated on closure. `add-alignments` adds
them to a georeferenced IFC4X3 that was not built with them, such as a
federated or foreign file. It writes the horizontal layout, an optional
vertical `profile:`, and stationing referents (`--referents NAME=STA,...` adds
more), and it writes nothing unless every alignment closes on its traverse.
A block's `source` (the file `landxml-alignments` read it from) is written
as a document reference to that file, on add-alignments and in a build that
names the alignments file in `project.alignments`.

## GIS (QGIS)

```bash
est-bim ifc2gis --ifc model.4d.ifc --out model.gpkg
```

The output is a true-3D GeoPackage in the project CRS. It has one layer of
solids and one of lines (the alignment), and each feature carries its class,
name, GlobalId, cost code and quantities. If the IFC has a 4D schedule, each
feature also carries `appear_date` and `vanish_date`. If it has an
alignment, each feature carries its station and offset range. Drag the file
into QGIS and set the project CRS to match. Use *View > 3D Map Views* to
see the Z, and the Temporal Controller (Layer Properties > Temporal >
separate start and end date fields) to play the staging.

## Style packs

CAD styling (title-block borders, layer colours, KML and IFC surface styles)
comes from a *style pack*: a package or directory with `templates/*.dxf` and an
optional `styles.yaml`. Resolution is explicit argument → registered providers
→ built-in neutral defaults. Any installed distribution can register a provider
through the `bimforge.style_packs` entry-point group (a zero-argument callable
returning a pack spec or `None`).

## Fixture provenance

Test fixtures cite public sources or derive their quantities in-repo. They
carry no employer bid numbers and no working-directory paths, and CI's
de-org scan refuses a change that adds one.

## License

Apache-2.0. See `LICENSE` and `NOTICE`. Security reports: `SECURITY.md`.
