# Changelog

Newest first. Versions follow `pyproject.toml`; a tag `vX.Y.Z` releases to PyPI.

## Unreleased

**For model readers: a profile may stop before its line does (#265).**
An agency's profile grade often covers only part of a line. A spec's
`profile:` (and a shared alignment's) may now give `end`, the station the
grade stops at. The IfcAlignment keeps its whole horizontal and writes its
vertical only to there: IFC 4.3 asks only that vertical segments join end to
start, the gradient curve is parametrized by its base curve, and
buildingSMART's alignment rules (ALB, ALS) compare no extents. It used to
carry the last grade on to the line's end, a profile the plans do not give.
A road corridor or bridge that runs past its profile's end is refused. Two
pieces on one line with the same profile are now one IfcAlignment, not
"NAME" and "NAME (2)". Stationing follows (`AlignmentStationer`): a line
runs its horizontal's whole length, so `est-bim stations`, the GIS export's
station columns and developed elevations station and locate past the
profile's end. There a frame's height and grade are NaN (`profiled` False),
and `profile_end` / `profile_covers` say where the profile stops. An empty
cross section past it is refused, as it has no height to hang on. A vertical
that starts after its horizontal does is refused for now. `est-bim
add-alignments` takes a profile that ends before its traverse and refuses
one that starts late or runs past it. A file whose vertical spans its
horizontal stations exactly as before.

**For earthwork readers: a structure excavation voids the ground once
federated (#209).** A project is built as several files, the structure's
digs in one and the existing ground (the roadway's TERRAIN) in another, so
a dig's `voids` names ground that is not in its file. emit_ifc used to
refuse it. It now writes the dig unhosted, as before (#364: an
`IfcEarthworksElement` with ObjectType `EXCAVATION`, the structure file
alone stays valid), with a `BIMForge_Unhosted` set recording what it is to
be: `IfcClass` (IfcEarthworksCut), `PredefinedType` and `VoidsHost` (the
ground's Name). `est-bim federate` then writes each such dig, once exactly
one element of the federated file has that Name, as an `IfcEarthworksCut`
of its predefined type (its GlobalId kept), out of the spatial tree and
related to the ground by `IfcRelVoidsElement`, so viewers draw the ground
with the hole and a reader that goes by class finds a cut. Its quantities
are placed as a hosted cut's: Length moves to
`Qto_EarthworksCutBaseQuantities`, and GrossVolume and the rest stay in
`BIMForge_BaseQuantities`, the same values; the takeoff reads the same
excavation. The record is dropped. A dig whose ground is still missing is
left as it was; one whose host names two elements is left too, and warned
of (`FederationResult.hosted_cuts`, `warnings`). A dig that voids itself is
refused, and naming a host still needs IFC4X3. A dig with no `voids` is
unchanged. In 4D, a dig still written unhosted is a task's output under a
removal (DEMOLITION, DISMANTLE, DISPOSAL, REMOVAL), as a cut is: ground
removed is work done, not an element taken away.

**For estimators: formwork area is written, by formed face (G.8).** A B3
retaining wall (`standard-plan`) and a D89 pipe headwall (`pipe-headwall`)
now carry their form contact area: `FormworkArea` in
`BIMForge_BaseQuantities`, with a `BIMForge_Formwork` property set saying
which faces it counts (`FormSurfaces`, the number of formed faces, and
`FormedFaces`, their names). Faces are named in the element's own direction:
`front` and `back` along the run, `start` and `end`, and `soffit`. Each is
measured from the geometry, a battered stem on its slope and a headwall stem
less its pipe openings. By default a part forms both sides and both ends,
less what bears on another pour: a wall's segments form ends only at the
wall's own ends, an L headwall's main footing does not form the end at its
corner (its main stem does, as the return stem stands C clear of it),
and the two footings give up the face where they meet (W x F, or
the return's own length x F where the return is shorter than W). A spec overrides a part with `formwork:` on the wall or headwall
(`stem`, `footing`, and on an L headwall `return_stem`, `return_footing`),
as the estimating sheet's surface count (0 none, 1 soffit, 2 both sides, 3
both sides and one end, 4 both sides and both ends, 5 sides, ends and
soffit) or a list of faces; both are in `spec.schema.json`. `FormworkArea`
takes a Formula only on a true box forming one of those face sets, so a
battered or voided stem carries the measured area and none. Nothing reads
the quantity into a takeoff yet, and the other families do not write it.

**For model readers: a battered stem is built battered.**
A B3 retaining wall stem whose table row gives a batter was written as a
plumb-sided box at its mid-height thickness: the right volume, the wrong
shape, too thin at the top of footing and too thick at the top of wall by
half the batter's run. It is now its true section, the front face plumb on
the line of layout and the back face leaning from T at the top of wall to
T + batter x h at the top of footing. A straight slice is still one
`IfcExtrudedAreaSolid`, now the trapezoid swept along the run; on a curve
its ends are radial and it is written as its faces. The quantities are the
mean section's: on a straight slice they do not change (Width is the
thickness at mid-height, so Length x Width x Height is still the volume).
On a curve the volume, and the GrossArea taken from it, are now those of the
faces written, which differ from the old box's in the fifth figure (2 parts
in 100,000 on a 200 ft radius). GlobalIds do not change, and an unbattered
stem is untouched. `BatteredSlice` in `primitives` is the new
solid, and `ops.wingwall_section` returns one for a battered row.

**For builders: the build123d volume check is off unless asked for (G.7).**
`est-bim build` and `build_from_spec` no longer import build123d and rebuild
every solid in OpenCascade on every build (`true_volume_check`, about 2.1 s
of 4.6 s on the bridge example). The check now runs when the spec writes
STEP, when the build is given `--volume-check` (`volume_check=True`), or
when `BIMFORGE_VOLUME_CHECK` is set to a value other than `0`, `false`,
`no` or `off` (an empty or blank variable counts as unset);
`--no-volume-check` (`volume_check=False`) skips it even then. The
flag wins over the variable, and the variable over the STEP rule. bimforge's
own CI and release workflows set the variable, so every example still gets
the second kernel's opinion. A build that is not writing STEP and sets
neither is no longer checked this way: set the variable wherever a model is
accepted. As before, the check is skipped without a message where build123d
is not installed, also when it was asked for.

**For model readers: what an element cites is a document reference (#208).**
A plan sheet, a standard plan, a spec section or the file a surface or an
alignment was read from is now written as IFC's own record of it, not only
as free text a consumer has to parse: one `IfcDocumentInformation` per
document, one `IfcDocumentReference` per (document, sheet) shared by every
element that cites it (Identification the sheet number, Description the
drawing code, no Name, as IFC4X3's `IfcDocumentReference.WR1` asks), and one
`IfcRelAssociatesDocument` per (reference, detail cited), the detail its
Description. A family sets the new `Element.documents`; a spec adds them by
element name with a top-level `documents:` list (`match`, `ifc_class`,
`document`, `identification`, `description`, `location`, `detail`; in
`spec.schema.json`). A LandXML surface (`surfaces: source: landxml`) cites
its file by Location, and so does an alignment whose block carries a
`source` (`landxml-alignments` output), in `add-alignments` and in a build's
`project.alignments`. The associations' GlobalIds are keyed by document,
sheet and detail (docs/globalid-contract.md), written after the sweep, so no
existing id moves. `federate` now carries `IfcRelAssociatesDocument` and
merges the copies of a document and of a sheet each source brings, and
`est-bim check` no longer writes a sheet an element already cites as a
reference.

**Deprecated: `BIMForge_Terrain.Source` on a LandXML surface.** It still
names the file (`LandXML 1.2 <file>`) beside the new reference, for this
release only; it will be removed in the next release. Read the surface's
`IfcDocumentReference` (Location the file) instead. The other terrain
sources (3DEP, a design plane, plan-sheet contours, an earthwork's own body)
are not files and keep `Source`.

**For estimators: an element cites its standard plan sheet (#239, step
1).** A spec declares what the project is built to in a new
`contract_documents:` block: an agency's edition as a pack
(`pack: caltrans/2025`), or its `standard_plans` and
`standard_specifications` one at a time, inline or from a pack file, and
the project's `special_provisions` and plan set (`plans`), each
`{document}`. A pack is data (`bimforge/caltrans/contract_documents/2025.yaml`
is the first: the 2025 Standard Plans' sheet list and the Standard
Specifications), so an agency is added without code. An element whose
family dictionary class fixes a standard plan sheet (`Pset_*Common.Reference`)
then cites that sheet of the declared edition through `Element.documents`
(#208), only when the class names the agency's plan ("Caltrans Standard Plan
D90") and the edition lists the sheet; otherwise it cites nothing and the
build warns, naming the class and the sheet. A class with no Reference
fixes the sheet its DocumentReference names as the agency's plan, so the
B11-51 handrail's posts, rails and fittings cite B11-51. A class that fixes
no sheet (the bars, the road corridor's Highway Design Manual classes) and
a project that declares no standard plans cite nothing, silently. Each
automatic citation records its basis ("family class
culvert-headwall-d90-type-ab") as its `IfcRelAssociatesDocument`'s Name, so a
basis makes its own association beside a spec rule's citation of the same
sheet; its GlobalId key gains `/basis:<basis>` (docs/globalid-contract.md), and
an association without one keeps its key. A spec's `documents:` rules may not
give a basis. The Caltrans examples, the tubular handrail and the 732SW and 842
barriers declare the pack and now cite their sheets (B3, B9, D80, D81, D84 to
D86A, D89, D90, B11-51, B11-58, B11-80, B11-81); no existing GlobalId moved.
`est-bim citations --ifc model.ifc [--json out.json]` lists every product's
citations (an alignment's source file too) and their basis, read back from the
model ("basis not recorded" where an association has none), and a takeoff's
element entries carry them as `citations`. Not yet: spec sections from bid
items and special provisions (#239 steps 2 and 3). The families were
transcribed from the 2025 edition; when a second edition's pack ships, a sheet
it lists will not by itself show that the family matches that edition's sheet,
so citing across editions waits on that check (#239).

**For schedulers: a ratio lag is read, kept and embedded (#224).** An IFC
link whose lag is an `IfcRatioMeasure` (a fraction of the predecessor's
duration, "SS + 30%") read back as no lag at all, so the successor looked
free to start with its predecessor and a read-and-embed lost the lag for
good. `read_schedule` now reads it into the new `Dependency.lag_ratio`
(external dependencies too), `est-bim schedule` embeds it as an
`IfcRatioMeasure` with no conversion to days, and a lag value that reads as
neither work days nor a ratio warns instead of passing as zero. A dependency
carries `lag_days` or `lag_ratio`, not both: `validate()` refuses one with
both. The MSPDI reader reads a percent `LagFormat` (19 %, 20 e%, 51 %?,
52 e%?) into `lag_ratio`, where it divided the percent by a per-day
constant and read it as days. The dashboard shows a ratio lag as a percent of
the predecessor's duration. `lag_ratio` is serialized only when set, so
earlier canonical JSON round-trips byte for byte.

**For estimators: the D90 headwall counts each volume once (G.2e).** The
example's five overlaps are gone. Each wingwall now stands on the footing's
own sections, so its base lies on the footing's top: the HWIN wings had 0.77
and 0.17 cf inside their swept footing (and the right one a 0.18 cf gap over
it), and the EWOUT left wing 0.11 cf in its stepped footing. The stepped
footing's first riser at each corner is cut parallel to the corner's mitre
(square to the wing it folded the footing over itself; a footing that folds
is now refused): the EWOUT footing is 0.52 cf smaller. The barrier, B11-80's
Type 836A (the Type 836 on a wall), starts at its construction joint, at the
top of the haunch (2025 Standard Plans B11-80 / D90): the haunch (1'-0" drop
and 1:1 soffit) moves from the rail into the walls it sits on, so the EWOUT
rail is 31.52 cf smaller (116.30 cf) and the panel and wings 10.60, 10.56
and 10.35 cf larger; the rail rode the line of layout and now rides the
walls' tops. The rail is paid as 839742 CONCRETE BARRIER (TYPE 836A), LF, by
the length along its top, measured along the wall's line of layout at the
rail's top (2025 Standard Specifications 83-3.04: 33.33 ft, was 30 ft in
plan), not as 510092 headwall concrete, with tracking codes for its concrete
(B836A-CONC) and its bars (B836A-REBAR): the long bars, ties and the
haunch's #4 Cont and #5 U, which are the barrier sheet's (B11-80). The
barrier's bars are now sized on that length too, so the EWOUT barrier steel
grows 111.1 lb: long 375.5 to 417.2 lb, ties 46 to 50 (423.4 to 460.3 lb),
haunch dowels 93 to 102 (291.0 to 319.2 lb), haunch continuous 40.1 to 44.5
lb, which moves from the headwall steel to the barrier's. No element's
GlobalId moves; the three new classification relationships come ahead of six
of the example's other roots in the file-order sweep (its material, spatial
containment and aggregation relationships), which renumber, and the D90
example's recorded roots are re-recorded.

**For spec authors: the D90 barrier replaces the parapet.** D90's Optional
Section C-C (Barrier parapet) puts the barrier's construction joint at FG,
so under a barrier the wall now tops out at design H, with no 1'-0"
parapet: it had stood about 1 ft too tall under the rail. A `parapet_ft`
given with `barrier: true` is refused, and the pipe is held 2'-0" to 5'-0"
below the joint (C-C), not the elevation's 1'-0" to 4'-0" below FG. To keep
a barrier spec's rail where it was, raise its design H by 1 ft. The
example's endwall (EWOUT) is now design H 7'-6", so its walls top out where
they did. The example tables file gains B3-1A's Design H 8'-0" row as the
sheet tabulates it (2025 Standard Plans B3-1A: W 6'-7", C 2'-4", B 4'-3",
F 1'-4", T 11-1/2", batter 1/2:12), which the endwall now reads, so its
walls and footing take that section. Footing 158.28 to 277.26 cf; panel
62.86 to 69.08 cf; wings 74.92 and 74.58 to 81.67 and 81.33 cf; rail 116.30
to 116.57 cf, still 33.33 ft along its top. Footing bars 172.1 to 226.6 lb;
corner bars 41.7 to 54.9 lb.

**For IFC readers: the D90 culvert headwall is typed (X.6, M.1, M.2), and
its walls and footing are routed (M.8).** Every concrete element of a
`culvert-headwall` structure is typed by a family dictionary class, with a
class reference to it (M.1). The A and B of D90's Types A and B are the
wingwalls' (D90's elevation draws one headwall with a Type A wing on one
side and a Type B wing on the other), so the panel and footing, Section
B-B's Retaining Wall Type 1, are one class under either: "Culvert headwall
Type A/B" (IfcWall, now RETAININGWALL, as its wingwalls are) and "Culvert
headwall Type A/B footing" (IfcFooting STRIP_FOOTING), with wings of either
type, one of each, or none; `wall_type: C` makes them "Culvert headwall Type
C" and "Culvert headwall Type C footing", with "Culvert headwall Type C
cutoff wall" (IfcFooting STRIP_FOOTING). Each wingwall is "Culvert headwall
wingwall Type A" or "Type B" by its own type (IfcWall RETAININGWALL; D90's
pipe-culvert wingwalls, not D84's box-culvert ones). All carry Reference D90
(2025 Standard Plans D90). The barrier rail is "Concrete barrier Type 836A"
(IfcWall, now PARAPET, as the 842 and 732SW barriers are), B11-80's barrier
on a retaining wall or wingwall, Reference B11-80 (2025 Standard Plans
B11-80). The walls and footing carry `BIMForge_Dimensions` from their B3
section (M.2): DesignHeight, LoadingCase, SlopeRise (Cases 2 and 3),
StemThickness, StemBaseThickness and Batter on the panel; DesignHeight,
LoadingCase, SlopeRise, StemThickness and Batter on a wingwall;
DesignHeight, LoadingCase, SlopeRise, ToeWidth and HeelWidth on the footing.
A Type C wall's design H, 0.6 Dia + 6", is now its DesignHeight; the panel's
description no longer says it. The panel, wingwalls, footing and cutoff wall
say which B3 table values and row they read, so the build writes
`BIMForge_Route` on each (standard, or modified by value where a project's
`tables_file` changed what they read). Types, sets and routes are written
late, so no GlobalId moves; the D90 example's recorded GlobalIds all hold. A
new example, `caltrans-d90-headwall-type-c`, builds the Type C wall with its
cutoff wall. Still owed: formulas (M.3) on every D90 element, and dimensions
and a route on the Type 836A rail, whose class declares none.

**For IFC readers: the D89 pipe headwall is typed (X.6, M.1, M.2, M.3),
and its walls and footings are routed (M.8).** Every concrete element of a
`pipe-headwall` headwall is typed by a family dictionary class, with a
class reference to it (M.1), by the sheet of its loading case: "Pipe
culvert headwall" and "Pipe culvert headwall footing", Reference D89A, in
Case I; "Pipe culvert headwall (Cases II and III)" and its footing,
Reference D89B, in Cases II and III (2025 Standard Plans D89A, D89B). An
"L" headwall's return stem and footing are the same classes as its main
leg's. The main stem is now IfcWall RETAININGWALL, as the return stem
was. The walls and footings carry `BIMForge_Dimensions` from their row
(M.2): DesignHeight (the row's H, which the wall is built to, its stem
1'-0" above it), LoadingCase, SlopeRise (Case III) and StemThickness on a
wall; DesignHeight, LoadingCase, SlopeRise, ToeWidth and HeelWidth on a
footing. The footings and the return stem are boxes and take the box
formula (M.3); the main stem, voided by its pipes, gives no width or
height and takes none. Each says which D89A or D89B values and row it read,
so the build writes `BIMForge_Route` (standard, or modified by value where
a project's `tables_file` changes what it read against a `tables_pack` it
names). Types, sets and routes are written late, so no GlobalId moves; the
example's recorded GlobalIds all hold. A new example,
`caltrans-pipe-headwall-slope-cases`, builds a Case II and a Case III
headwall from the pack.

**For takeoff: a box culvert's #4 longitudinals are 12" Max apart on every
face (D80/D81).** Two faces ran over the sheets' "#4 @ 12 Max". Each roof's
outer quarter spans stopped a space short of S/4, so the gap to the first
"i" bar reached 14.4" (double 4x4 at 10 ft of cover); they now run to S/4,
a #4 there each side of the i's, one more bar each side of each cell. And
each outside wall's and slab's bars were spaced as if a corner bar stood
at the face's end, where the corner bars stand on the b's bend, so the
gap to the corner reached 13.8"; each face is now spaced from its corner
bars as placed, a bar added where it needs one. Every face of all 168
pack rows is now within 12", each face's end bars within 12" of the
corner bars on its side, and a face's own bars 2.75" apart at least. The
pack's three D81 "Bm" values that break their columns' trend (double 10x10
and 14x14 at 10 ft, 5'-7"; double 7x6 at 10 ft, 3'-1") are noted as printed
on the sheet.

**For takeoff: a box culvert's bars keep their clearance, and no spacing
grows past the table (D80/D81, D82; the owner's rulings).** A tabulated
spacing is a maximum: a bar in the way of another moves back toward its
mark's last bar, never forward (a line's first bar may, with no room behind
it), and a bar is added where that leaves room. Parallel bars in one layer
stand AASHTO LRFD 5.10.3.1.1's clear apart, max(1.5 db, 1.5 x the 1-1/2"
aggregate, 1-1/2"), 2.25" for every bar in the pack; bars that cross, and
the ruled contact pairs, lie in contact, tied: an a's tail against the b's
leg, a 180 hook's return against the b's top leg (in a double box also
against the short f, or, leaning, under the long f), the b's leg under
D81's long f (the long f now the outer layer at cover, the b and the short f
under it in contact), the two walls' lapped b's where 2B > W, and the two
cells' a ends in the interior wall. Each a's ends stand at the column line,
just inside the b, and turn into the slab's outer mat at cover: spans 10'
thru 14' in a leg, leaning along the barrel where it must; 4' thru 8' in a
180 hook, every other a straight (D80/D81 Note 4). A hook too tall for the
slab at ACI's least bend leans just enough to fit (D82), either way; one
that still can't fit moves to the next a, swapping which of the pair is
hooked, and only then steps back. A straight a whose end at the column line
is inside a big b's bend ends clear of it: single 8x7 and 8x8 at 10 ft (#9
b's), 0.25" shorter each end in the invert and 0.11" in the roof; double
4x4 at 10 ft, 1/16" in the invert. The corner "3-#4, Typ" sit inside the
hook's bend, touching it, or the b where they meet it first; the "#4, Typ"
on an arc concentric with the b's bend, inside the a's legs. The roof's S/4
#4 stands back from S/4 where it would crowd the first i. All 168 pack rows
place; over a 40 ft barrel their steel is 0.992 of the tables' LB/LF on
average (0.912 to 1.175; was 0.978), both without laps (D82's quantities
"do not include 2% splices"). The example
is 593 bars, 6056.332 LB (was 570, 5993.543 LB): C1 206 bars, 2185.753 LB;
C2 387 bars, 3870.579 LB; the concrete is unchanged. **GlobalIds:** the
example's block is re-recorded: 23 bars are new, every other element keeps
its id (a bar keeps its name's id where it moved), and the file-order roots
renumber.

**For 4D readers: what a task builds and takes away is written down.** A
new page, docs/4d-contract.md, linked from the README, says that a task's
outputs (IfcRelAssignsToProduct) are what it builds, and appear at its start
and stay. Its inputs (IfcRelAssignsToProcess) are what it takes away, and
disappear at its start. It also says which tasks take inputs (DEMOLITION,
DISMANTLE, DISPOSAL and REMOVAL; a cut or fill is always an output), and how
a dig and its backfill link their grades and excavated ground. A crew's
IfcRelAssignsToProcess is not an element input. Our readers play both kinds
of link, and a reader that plays outputs only leaves removed ground
standing. Only constructive tasks claim quantities in `schedule-read`. The
code is unchanged.

**Breaking for IFC readers: a box culvert barrel is an IfcPipeSegment
CULVERT, typed (X.6, M.1).** A `box-culvert` barrel was an
IfcBuildingElementProxy with ObjectType `BOX_CULVERT_BARREL`. It is now an
IfcPipeSegment, as the Caltrans pack's D80 and D81 classes have it, of an
IfcPipeSegmentType CULVERT from the family dictionary, with a class
reference to it (M.1): "Single box culvert barrel", Reference D80, for one
cell, and "Double box culvert barrel", Reference D81, for two (2025
Standard Plans D80, D81). The Reference is written as
`Pset_PipeSegmentTypeCommon.Reference`. A reader that finds the barrels as
proxies, or by their ObjectType, finds none. The barrel's Length moves from
`BIMForge_BaseQuantities` to the standard `Qto_PipeSegmentBaseQuantities`
(M.17). Its GrossVolume and Count stay, and its `BIMForge_Fingerprint`
Attributes and Sets change. The bars keep the writer's reinforcing-bar
type. The takeoff is unchanged: the example takes off 21.4508 CY of
concrete, each barrel by its GrossVolume, and 6056.3324 LB of bars, 593 of
them, as on main. Types and sets are written late, so no GlobalId moves;
the example's recorded GlobalIds all hold. The barrels carry no dimensions,
formulas or route yet (M.2, M.3, M.8).

**For IFC readers: a box culvert barrel is routed (M.8).** Each barrel
says which rows of its table it read: the box, the smallest tabulated span
by height that covers it, and that box's earth-cover row (2025 Standard
Plans D80, D81). It also says which values its concrete was built from: the
walls, roof and invert, a double box's interior wall, and a haunch where the
row has one. So the build writes its `BIMForge_Route`: standard, or modified
by value where a project's `tables_file` changes one of those values from
the `tables_pack` it names, or chooses a row that pack would not choose (a
SizeRow difference for the box, a CoverRow for its cover, each its own
property). A bar mark, the tabulated LB/LF or the concrete CF/LF
changes the bars or the check, not the barrel, so it leaves the route
standard. The bars carry no route; they are not typed. The route is written
late, so no GlobalId moves; the example's barrels are both standard.

**For estimators and spec authors: a D84 straight wingwall is B3 Type 1's
section, and is routed (M.8).** D84 has no dimension table: its Note 1
sends Types A, B and C to B3-1A, B3-1B and B3-1C (2025 Standard Plans D84,
B3-1A). A `culvert-wingwall` straight wall with a `type` now reads its
section from B3 Type 1's row in its `loading_case`, which the spec must
name, chosen by `wall_h_ft`. Up to 6" over a row's H stays on that row
(D84 Note 5). Its stem's front face is vertical on the toe's edge and its
back is battered as the row says. The stem used to stand `wall_h_ft` +
6", the family's reading of Note 5; it now stands `wall_h_ft`, and Note 5
is the row rule. The stem and footing say which values and row they read
(the footing its C, B and F: it is C + B wide, not the row's W), so the
build writes their `BIMForge_Route`: standard, or modified by value where a
project's tables change a value they read, or choose another row. A
`stem_t_ft`, `toe_ft`, `heel_ft` or `foot_t_ft` the spec gives stands in
place of its row's and is recorded as a difference from the pack's value
(Source `spec <name>.<key>`); one that restores the pack's value over a
project's table is the standard.
An untyped straight wall is still its spec's own section. The examples
name `tables_pack: caltrans/2025/b3-retaining-wall` and their walls give
no section of their own, so the concrete grows to B3-1A's. WW1 and WWC,
H 8'-0" (W 6'-7", C 2'-4", B 4'-3", F 1'-4", T 11-1/2", batter 1/2:12):
stem 71.2471 to 86.7473 cf, footing 90.00 to 157.9953 cf, 161.2471 to
244.7426 cf in all (5.9721 to 9.0645 CY). WWB, H 6'-0" (W 6'-6", C 2'-6",
B 4'-0"): stem 37.4985 to 43.8319 cf, footing 48.00 to 103.9974 cf. The
spec's 10" stem and 1'-0" footing were thinner than the sheet's. The D85
Type E and D86A walls' tables feed only their bars, which are not typed,
so their concrete carries no route. Geometry and routes are written late,
so no GlobalId moves.

**For estimators: a D86 warped wingwall's stem stands `wall_h_ft`, not 6"
more.** The warped stem took the same reading of D84 Note 5 as the straight
one, but neither D86A nor D86B has a +6" note (2025 Standard Plans D86A,
D86B). Its stem, its face bars and the stiffening beam now start from
`wall_h_ft` at the culvert. The example's WWW, H 8'-0" to 1'-0" over
18'-0", T 10": stem 71.2472 to 67.4973 cf; front #4 191.2005 to 182.6373 ft
(127.7219 to 122.0017 lb), rear #4 175.0 to 168.0 ft (116.9 to 112.224 lb).
The footing, beam, cutoff, dowels and spacers are unchanged, and the beam
sits 6" lower. No GlobalId moves.

## 0.1.145 — 2026-12-22

**For takeoffs: an upright member's Height is its other plan side.** Since
0.1.144 a pile's or a column's Width is a plan side, but its Height was still
GrossVolume / GrossArea, the length again, so Length x Width x Height counted
the vertical twice: some 880 cf for a 2 ft pile 22.25 ft long that holds
70 cf. An IfcPile or IfcColumn with a declared pay length now writes Height
as GrossVolume / (Length x Width), the plan side across Width, so
count x L x W x H reproduces GrossVolume for every element again and a
consumer that takes a volume from the box gets the pile's own. The box
`volume_formula`, refused for these classes in 0.1.144, is allowed again.

**For IFC readers: grades in the schedule (G.10h).** `est-bim schedule`
links what is derived from an earthwork to the tasks of its source: a
structure excavation's EXCAVATIONGRADE is an output of the task that digs
the pit, a backfill's BACKFILLGRADE an output of the task that places it,
and the EXCAVATIONGRADE an input of the task that places the backfill
filling that pit, so a 4D view shows the dig's bottom while the pit is
open. Put digs on CONSTRUCTION tasks (not REMOVAL): the task makes the pit
and its grade. `EmbedReport.derived_assignments` counts these links.

**For IFC readers: inputs are taken away under any task with outputs.**
`schedule_state` (and with it `kml --schedule`, the dashboard and the GIS
export) read an element by its task's type alone. An element linked as an
input (IfcRelAssignsToProcess) of a task that also has outputs now
disappears at the task's start whatever its type, as IFC and Bonsai have
it. A task that links inputs only is read by its type, as before, so files
written before #60 play back unchanged.

**For spec authors: the ground a dig takes away (`roles: [material]`).**
`surfaces: [{source: earthwork, roles: [..., material]}]` adds an
EXCAVATEDMATERIAL for each structure excavation: the cut's own closed
solid, an IfcGeographicElement USERDEFINED in the IfcSite with no pay code,
read as ground (federation, takeoff and readiness skip it). It is an input
of the dig, so it stands until the dig starts: viewers draw the cut's void
in the ground from the first day and animate no void, but every one shows
and hides a solid. The default roles are unchanged.

**For IFC readers: a backfill names the excavation it fills.** Each
structure backfill is related to its IfcEarthworksCut by
IfcRelInterferesElements (the cut relating, the fill related,
InterferenceType `FILL`, ImpliedOrder true). `derive_backfill` names its pit
(`Element.fills`); any other structure backfill is placed in the excavation
holding most of its volume when grades are asked for
(`earthwork_grades.link_fills`). IFC's documented link, IfcRelFillsElement,
cannot relate a cut as the schema stands (buildingSMART
IFC4.x-development#1294); `bimforge.bim.fills` reads both.

**For IFC readers: a grade's `DerivedFrom` is its source's GlobalId.** In
BIMForge_Terrain, `DerivedFrom` held the source earthwork's Name since
0.1.143; it now holds its GlobalId, with `DerivedFromName` beside it.

**DISPOSAL is a removal (#182).** A DISPOSAL task takes its elements as
inputs, as DEMOLITION, DISMANTLE and REMOVAL do, matching what
`schedule_state` already read.

**For takeoff and BidSheet: a box culvert's bars are modelled, one element
a bar (D80/D81).** The `box-culvert` family wrote one "reinforcing" element
per culvert, weighed off the table's LB/LF. It now places every bar the
2025 D80 and D81 TYPICAL SECTIONs draw, each its own IfcReinforcingBar
named by mark, size and number ("C1 box culvert reinforcing b #6 1"): the b
bars on each outside wall to DIMENSION "B", each cell's a (180 hooks on
spans 4 to 8 ft, tilted along the barrel where they would meet the far
face's bars, as D82 allows; legs on 10 to 14 ft), e, D81's long and short f
and its h, the "i" bars, and the #4 longitudinals on every face with the
corner bars, at 2" cover, no two bars overlapping. Bar lengths not
dimensioned on the sheets are read off the drawn geometry; laps, the
paving notch and D82's parapet, cutoff and opening bars are not placed.
The LB/LF stays on the row as a check: every row of both sheets weighs
within 20% of it. **Tables need new columns:** every row now needs `B_ft`
and `i`, and a double box's `f`, `h` and `Bm_ft`; the pack
(`caltrans/2025/d80-box-culvert`) carries them for all 168 rows, and a row
without them is refused. The example tables file gains them, and its single
8x5 rows' a spacing is corrected to the sheet's (#6 @ 5 at 10 ft of cover,
#6 @ 4.5 at 20 ft; they were swapped). **GlobalIds:** the example's block
is re-recorded. The two "reinforcing" elements are gone and the bars are
new elements; the barrels keep their ids. **The example's barrels are now
10 ft (were 40 ft):** a bar is a meshed element in the build's gate, so a
40 ft example built in about 300 s; 10 ft builds in about 80 s and still
places every mark and rule the 40 ft one did.

## 0.1.144 — 2026-12-21

**For job scripts and families: stationed tables checked (G.14), and the
post gate without pytest (G.15).** `bimforge.author.tables` checks a table
transcribed from the sheets before anything is built from it:
`stationed_problems(rows, spacing=...)` returns the stations that do not
parse, do not increase or repeat, and the gaps that are not a whole number
of spacings, with the gaps of two or more spacings reported apart as skips;
a row above its neighbours counts once, like one below them.
`tables_agree(a, b, keys, match)` reports rows where two tables disagree,
one has no partner, a row has no match value, or a match value is listed
twice. `parse_station` reads "16+91.31" and refuses "16+191.31". Nothing is
corrected; nothing calls these yet.
The post gate's spatial check ran ifcopenshell's schema rules, whose
executor imports pytest, so a build without pytest stopped there. It now
runs the attribute pass alone and, on a file the rules would have run on,
warns in the words `est-bim validate` uses; `gate.rules_runnable()` says
which.

**For takeoffs: a pile's Width is its plan width, and coatings pay by face
(G.12, G.13).** An upright member (IfcPile, IfcColumn) with a plan
footprint and a declared pay length wrote `BIMForge_BaseQuantities.Width` as
the footprint divided by that length: a 2 ft pile 22.25 ft long was 0.14 ft
wide. It now keeps the declared pay length as Length, which
`Qto_PileBaseQuantities.Length` copies and the takeoff reads first, and takes
its Width from the plan rectangle; for these classes Length x Width is no
longer GrossArea, and a `box` volume formula on one is refused (`section`
is the formula an upright carries). Every other class is unchanged (#252). `OuterSurfaceArea`,
which elements write from `surface_sf`, is now a measure a pay code can sum
(an anti-graffiti or sealer item paid by the face it covers), and the takeoff
IDS lists it.

**For job scripts: a point's station and offset, an offset line's length,
LandXML to Alignment (W.18).** `Alignment.locate(n, e)` is the inverse of
`station_offset`: the station and the offset (positive Rt) of a point, from
the foot of the perpendicular on a tangent or the radial on a curve (a
loop curve turning more than 180 degrees included). A point beyond either
end, or in the gap outside an angle point, is refused, never put at the
nearest end. `Alignment.offset_length(s0, s1, offset, side)` is the exact
length of a line offset from the alignment, shorter on the inside of a
curve. It refuses stations off either end, an offset that reaches a curve's
centre, and an angle point inside the range, where the legs' sum is not the
offset line's length (`allow_kinks=True` sums them anyway).
`landxml.alignments(paths)` returns `{name: Alignment}` through
`read_landxml`'s gate. Also: `load_alignments` caches a file by its
content, not its mtime, so a file rewritten within one timestamp tick is
read again (it made a placement test fail by timing alone).

**For installers: build123d stays below 0.15.** build123d 0.15.0 replaces
its cadquery-ocp dependency with nanocct, which has no `OCP` module, so a
fresh install of the `solids` or `all` extra could not run the true-volume
check or write STEP. Both extras now ask for `build123d<0.15`.

**For IFC readers: culvert wingwalls are typed (X.6, M.1).** The
`culvert-wingwall` family's concrete now has an element type and a class
reference into the family dictionary, with its standard plan as
`Pset_*Common.Reference`. A straight wingwall takes a new `type` (A, B or
C): its stem is a "Box culvert wingwall Type A" (B, C) and its footing the
same with "footing", Reference D84. A straight wingwall with no `type` stays
untyped, and any other value is refused, as is a `type` on a stepped or
warped wingwall (by the build and by spec-check). A stepped wingwall is D85 Type E:
each step of each wall a "Box culvert wingwall Type E", the apron and the
cutoff wall their own types. A warped wingwall is D86A: the stem, footing,
stiffening beam and toe cutoff, each its own type. The stiffening beam is
now an IfcBeam HATSTONE, as the Caltrans pack's class has it ("a beam on
top of a retaining wall or a wing wall"). Types and sets are written late,
so no GlobalId moves. The example's straight wall is Type A, and a new
example, `caltrans-culvert-wingwall-types`, builds Types B and C. The
wingwalls carry no dimensions, formulas or route yet (M.2, M.3, M.8).

**Two materials in one place (G.2).** The post gate now warns when two
elements share space and neither is embedded in the other. Each pair is
judged first by what the IFC declares (`IfcRelVoidsElement`,
`IfcRelAggregates`, `IfcRelInterferesElements`,
`IfcRelConnectsWithRealizingElements`, `Pset_*Common.Status`, the
schedule), then by roles: steel, bars and fasteners may sit in concrete or
grout, and a fastener in a bar, a fastener or steel; bar against bar,
concrete against concrete and anything against fill are findings. A spec
sets `gate: {overlaps: warn | error | off, overlaps_allow: [[regex,
regex]]}`; the three catalog examples allow their alternatives.
`est-bim validate` reports the same in an advisory `overlap` section.
The gate lists the first 25 findings and one line counting the rest, which
`est-bim validate --json` lists (without the spec's allow-list); an element
it cannot measure is a "not measured" line, always a warning, and capped
the same way (validate files these under their own check, `overlap not
measured`). Volumes under 0.01 cf print to three significant
figures. `est-bim validate --no-overlap` (`validate(..., overlap=False)`)
skips the section, the slowest check on a large file; the verdict does not
change.

**The road corridor's fill meets its courses.** Between stations the fill
split each twisted subgrade quad on a diagonal while the pavement courses
fanned it through its centre, so on curves and superelevation transitions
they shared up to 10.5 cf a station, or left a gap. The fill now follows the
courses' own triangles, read against DEM ground at every `per_component`
point, and uses the courses' one-sided path ring at a PC or PT at a band
end. Fill and cut volumes change by those slivers (the V1 and V1.1
fixtures by 3.5 to 21.8 cf a band); GlobalIds do not move.

## 0.1.143 — 2026-12-17

**For IFC readers: what a removal takes away is the task's input, not its
output (#182).** `est-bim schedule` and `est-bim estimate-model` linked every
task to its elements by IfcRelAssignsToProduct, including what a DEMOLITION,
DISMANTLE or REMOVAL task removes. Those elements are now the task's inputs:
one IfcRelAssignsToProcess per task, RelatedObjects the elements it takes
away and RelatingProcess the task, as IFC and the earthwork naming standard
have it. What a task builds stays an output, and an IfcEarthworksCut or
IfcEarthworksFill is an output under any task. A crew stays in its own
IfcRelAssignsToProcess: `cost5d.assign_crew` no longer adds the crew to
whichever of the task's relationships comes first, so crews and removed
elements never share one. Readers take both forms as before
(`schedule_read.task_elements` reports these links as `"input"`, and
`schedule_state`, `est-bim kml --schedule` and the 4D dashboard still remove
the element at the task's start); a re-run replaces the input links with the
schedule. `schedule4d.link_inputs` and `link_elements` sit beside
`link_outputs`, and `est-bim schedule` says how many links are inputs.

**For spec authors: design grades from a `surfaces:` block (G.10e, #183).**
A spec's new top-level `surfaces:` list adds design grades after the model
and its `terrain:` are built. `{source: landxml, path, surface, role, name}`
reads a labelled LandXML 1.2 `<Surface>` TIN as a FINISHEDGRADE (or the
`role` given): its visible faces and the points they use, in file order,
none moved or welded. Faces marked `i="1"` are left out, so the surface
ends at its visible faces; the elevation range is taken from the points,
never the Definition's elevMin; the file's `<Units>` (USSurveyFoot, foot or
metres) are scaled to the project's foot, exactly 1 when they agree. A
surface not in the file, a file of several surfaces with none named, a
non-TIN surface or a file in another EPSG code than the project's is
refused; unlabelled files are not classified. A LandXML surface whose vertical
datum differs from `project.vertical_datum` (compared without case,
spaces, hyphens or underscores, so "NAVD 88" is NAVD88) is warned and kept
as written, with no shift. `{source: earthwork}` adds an
EXCAVATIONGRADE for each structure excavation (an IfcEarthworksCut that is
not the roadway's CUT) and a BACKFILLGRADE for each structure backfill (an
IfcEarthworksFill BACKFILL), each read off the element's own body. Without
the block a model is built as before. `est-bim landxml-surfaces FILE` lists
a file's surfaces to name one.

**For IFC readers: an excavation or backfill grade says what it was derived
from.** An EXCAVATIONGRADE is the faces of the cut solid that do not face up
(the dig's bottom, side slopes and vertical sides), turned to face into the
dig; a BACKFILLGRADE is the fill's up-facing faces with no fill above them
(its top as placed, with a hole where a stem rises through). Each is an
IfcGeographicElement USERDEFINED in the IfcSite with no pay code, and its
BIMForge_Terrain set carries `DerivedFrom` (the source element's Name) and
`DerivedFromClass`. A LandXML grade's set carries `SourceSurface`,
`SourceUnit`, the point and face counts, the invisible faces and points left
out, and the points' elevation range. Takeoff, readiness, the model-elements
send and derived backfill skip them as they skip the TERRAIN.

## 0.1.142 — 2026-12-16

**For IFC readers: ground surfaces are triangles again by default; merged
faces are opt-in (G.10j).** This changes the default back from 0.1.140 and
0.1.141, which wrote the TERRAIN and the design grades with their coplanar
triangles merged into an IfcPolygonalFaceSet. A ground surface is now an
IfcTriangulatedFaceSet of exactly the points and triangles it was given, in
their order, none welded, merged or dropped, so a TIN round-trips vertex for
vertex and a reader that knows only triangles sees the ground and grades.
`attach.add_terrain` and `attach.add_surface` take `faces="merged"` to get
the 0.1.140 polygons; `faces="triangles"` is the default, and any other
value is refused. `.ifczip` output is unchanged.

0.1.140 was published to PyPI after 0.1.141's note said otherwise.

## 0.1.141 — 2026-12-14

**For IFC readers: an alignment nothing sweeps along writes no gradient
curve.** An alignment with no vertical profile got a level IfcGradientCurve
(with its IfcCurveSegment, IfcLine and placement) whether or not a sweep ran
on it, so a model that only declares its alignments left 9 entities no
product references per alignment, which buildingSMART's IFC106 flags. The
curve is now written the first time a sweep needs it; a sweep gets the same
curve as before (#187).

0.1.140 was never published to PyPI; this release carries its changes too.

## 0.1.140 — 2026-12-13

**For IFC readers: a ground surface's flat parts are polygons, and an IFC
can be written zipped (G.10j).** The TERRAIN and the design grades
(FINISHEDGRADE and the rest) join their triangles that lie in one plane and
meet edge to edge into one IfcIndexedPolygonalFace of an
IfcPolygonalFaceSet, a region with holes an
IfcIndexedPolygonalFaceWithVoids; a ground where nothing merges is still
an IfcTriangulatedFaceSet. It is lossless: every point is one of the
mesh's own, unmoved (a point inside a merged face is no longer written),
every corner a neighbouring face ends at is kept, so the area and plan
footprint are the mesh's; only triangles within 1e-7 m of one plane merge.
A reader that walked `CoordIndex` triples reads `Faces` instead.
`est-bim build --ifczip`, or any IFC output named `.ifczip` (est-bim's
writers all take one), writes the model as a zip of one deflated member,
`<stem>.ifc`, with a fixed timestamp, so an unchanged model writes the
same bytes.

**For model writers and IFC readers: a model may hold several existing
grounds (G.10i).** Each TERRAIN is named for its source and none is merged
or picked first. A corridor's cuts void the TERRAIN its own ground added,
and an unhosted excavation beside several TERRAINs is warned without one
being suggested. The post gate warns, by name, of any two TERRAINs whose
plan outlines share area, and keeps the outputs.

**For culvert-wingwall specs and IFC readers: no two D85 Type E bars
overlap.** The L bars and the #5 along the top turn down side by side, as
D85's longitudinal section draws them; e stops on the bottom mat; the n
legs come down past the k's bend; the cutoff's longitudinals are one U bar
a face and level round the end wall and both returns, its hoops tuck under
the invert top #4, and the returns' hoops stand clear of the bars coming
down through them. Every earth face, the end face included, has 3" clear.
On bigger boxes the first table k no longer lands on the last b. The
example's WWE has 28 fewer bars; every element that remains keeps its
GlobalId.

## 0.1.139 — 2026-12-13

**For culvert-wingwall specs and IFC readers: D85 Type E is built as the
sheet draws it.** A `stepped` wingwall was a cantilever on a footing with a
k run per step, straight L bars and D86A's dowels and spacers. It is now
both walls on the box's invert extended as an apron (T3 + 1"), stepped at
1 1/2:1 (a 1'-0" to 1'-6" rise), with the 1'-0" by 4'-0" cutoff across the
end and back 2 steps; no footing, dowels or spacers. Every bar is placed,
one IfcReinforcingBar each. k runs down the outside face from the box end
to the cutoff, an L whose leg runs D80/D81's "B" into the apron's bottom
mat: it is the box's outside-face "b" continued with its roof bend cut
off, at the box's b size and spacing in the first two steps ("b" BARS ...
CONTINUED FROM BOX AT SAME SPACING) and the D85 table's k from there. The
two walls' legs lap in contact where they pass mid-apron; with the bottom
#4 on them they are the bottom mat, with D85's apron bottom #4 @ 12
across them cover to cover. n
replaces the box's a in the apron, its size and spacing, with 90 legs
down inside each wall's k for the a's 180 hooks. Also placed: #4 @ 12 +/-
over the cutoff (cranked 1 in 6 in the apron to 3" clear in the
cutoff), e, L and the #5 along the top (along the slope, the 1'-6" leg,
the upper end through the D82 parapet to a 90 hook square to the
slope), the horizontals and
invert bars (3'-0" into the box where drawn), and the cutoff's hoops,
hairpins and longitudinals. The spec takes `box` (S, H, T1, T2, T3, a, b,
B and e, as the box's D80 row reads), `top_h_ft`, `rise_ft`, `n_steps`,
and, with no defaults since D85 does not dimension them, `L_spacing_in`
and `hairpin_leg_ft`; it no longer takes `steps`, `stem_t_ft`, `toe_ft`,
`heel_ft` or `foot_t_ft`. Cover is 2" on the walls (D80 Note 9) and 3"
under the apron and round the cutoff. The example's WWE elements are all
new GlobalIds; WW1's and WWW's keep theirs.

**For approach-slab specs: the B9 rows ship in the Caltrans pack, and the
slab picks its abutment ties (P.16).** `tables_pack:
caltrans/2025/b9-structure-approach` carries B9-1 to B9-5; the table's format
changed (`b9.types.<key>`, with mats, ties, seat ends and edges), so a
project's own B9 rows are rewritten to it. A slab now says what the sheet
keys its ties on: a seat abutment needs `movement_rating_in` (MR <= 2" the
sealed joint, more the joint seal assembly), and a Type R slab at an
existing diaphragm needs `paving_notch_in` (12 or 9) and `notch_extension`;
there are no defaults. `abutment_type` is `seat` or `diaphragm`, lower
case. A Type E-1 edge needs `wingwall_seat.<side>` with `overhang_in`,
`overhang_depth_in` and `wall_in` (B9-5 X-1's overhang, its depth and the
wingwall's thickness), no defaults. New and optional: `length_ft` (B9-1 and
B9-2's "30'-0" Min & VARIES"), `edges` (E-1, E-2), `detail_b`,
`end_stagger_lane_lines_ft`, `longitudinal_joint` (X-3), `freeze_thaw`,
`transverse` (Note 4).

**For every IFC reader of the approach slab: the concrete is shaped, each
bar is its own IfcReinforcingBar, and the slab is typed.** The slab was a
box; it is now the sheets' section: the joint seal assembly's blockout and
lip, a Type R seat's lip, a Type R slab's end in its existing paving notch
and the extension, X-1's overhang and haunch, X-3's key and the end
stagger's square lane-group ends. A slab with X-3's longitudinal joint is
two IfcSlab elements, "<name> stage 1" and "stage 2", each one closed solid.
The bars were one element per mark; they are now one per bar, its body the
bar, so the file has hundreds more elements. Every bar but the
drill-and-bond dowels is placed to hold the cover: 2" under the top (2 1/2"
in a Freeze-Thaw Area), 3" off every other face, and 2" off the paving notch
extension's side against the existing diaphragm. X-1's haunch holds its
cover square to its slope, and X-3's joint 3" each side (the long bars and
the ties), and a lapped joint's stages overlap by the full Min LAP. A drawn
tie moves in the least to hold it, and one that cannot fails the build. The slab is typed
late as one of four classes (B9-1 to B9-4), with Pset_SlabCommon.Reference,
BIMForge_Dimensions (DesignSpan, AbutmentType, MovementRating), a box
formula and BIMForge_Route; the route reads every table value the slab
does, so a project's change to the seat, X-3, the cover or a mat routes it
modified-by-value. The drainage pad's area is the shaped slab's (an end
stagger adds to it), and an `approach: back` slab's meshes face outward.
A new schema rule asks for `wingwall_seat.<side>` on each E-1 edge. The
diaphragm tie's rods, bolts, coupling nuts
and nuts (IfcMechanicalFastener), its plates (IfcPlate) and sleeves
(IfcDiscreteAccessory), Detail B's plate or angle and bars, and X-3's bolts
and rods are new elements on layer S-STEEL, mapped to no pay item; the X-4
chairs map to none either. The B9 example's GlobalIds change: its slab is
now one element per stage, each with a new id; and the new
`caltrans-b9-approach-slab-types` example is recorded as it ships. The
ties no longer stand on X-3's joint, so 1 bar of the B9 example and 5 of
the types example are gone; every element left keeps its id.

**Faster post-emit check:** the STEP true-volume check builds only the
elements it compares (those with a volume), not every bar.

**Fixed: earthwork lifts and backfill under manifold3d 4.0.** manifold3d
4.0.0 dropped `FillRule`, raises `ManifoldError` on a mesh that is not
closed instead of flagging it, and its `merge()` no longer welds every
coincident corner. `lifts` now builds an even-odd cross-section with
`CrossSection.even_odd` (the 3.x call where it still exists), reports an
open mesh as the same `ValueError` either way, and welds a triangle soup's
coincident corners itself before it makes a solid. Lifts and backfill come
out the same under 3.x and 4.0.

### Fixed

- A spec that reads its alignment by `{ref: NAME}` but gives its own
  profile inline, and places an item on the line, no longer writes the
  alignment twice (`NAME`, `NAME (2)`). Placement declared the shared
  (alignment, profile) pair beside the one the family swept on; it now
  declares nothing for a line the model already sweeps along in its own
  frame.

- A bridge-standard or road-corridor spec that reads its line by
  `alignment: {ref: NAME}` and places an item on it (`placement:`) wrote
  the alignment twice (`NAME` and `NAME (2)`). The family swept on its own
  copy of the shared line, and the placement declared the shared one. Both
  families now sweep on the shared line itself, so the file has one
  IfcAlignment. With `gate.unread_params` on, such a spec no longer reports
  the line the loader wrote for the ref (`alignment._object`, `pob`, ...)
  as declared but unread.
  A ref the family never reads (a `profile: {ref: NAME}` on a family
  with no profile) is still reported.

## 0.1.138 — 2026-12-08

**`TinGround`: ground elevation on a TIN.** A corridor ground beside
`PlaneGround` and `GridGround`, from points (northing, easting, elevation) and
faces into them. `z(n, e)` interpolates exactly within the containing triangle
and raises off the TIN or in a hole; `z_many` gives NaN there. Zero-area faces
are dropped; where triangles overlap, the first in face order wins. Plan
lookup is a grid sized from the ordinary faces; faces whose box spans many of
its cells (the hull triangles of a TIN without a boundary) go in a coarser
grid of their own, so a TIN without a boundary stays cheap to build and a
single `z` stays well under a millisecond (0.14 ms on a 2.57M-face highway
surface with 10,864 such faces). `from_npz` reads a surface file (`points`,
`faces`, `info` with `"axes": "NEZ"`) from a path or file object; a file numpy
cannot read (truncated, corrupt) raises ValueError, as a malformed one does.

## 0.1.137 — 2026-12-07

**For BidSheet.ai and every takeoff reader: D89 and D90 headwalls draw each
bar, cut at the pipe opening (P.13).** D89 (`pipe-headwall`) wrote its
steel as one element a headwall, the sheet's Reinf LB/LF times the length;
the sheet says that figure leaves out the added diagonals and makes no
deduction for the pipe. It now draws each bar the sheet shows, one element
a mark and size (`<name> headwall reinforcing <mark> #<size>`), cut at the
opening less cover, with Note 4's replacement bars, the diagonals and the
hoops round the opening; a plain wall comes within a few percent of the
sheet's LB/LF on every row. D90 (`culvert-headwall`) cuts its wall
verticals at the opening and adds the bars the sheet draws round it (Note 6,
Sections C-C and D-D); its `pipe_dist` bars are now the "2-#6 O" hoops. D89
also gains D89B (Cases II and III) and a required `loading_case`; its
example's headwalls are Case I. GlobalIds: the D89 example's three
`HWn headwall reinforcing` elements are retired (each split into its marks,
new elements to BidSheet); its other elements and every D90 element keep
their ids. The two examples' file-order relationship and property-set ids
renumber (re-recorded in `example_globalids.json`).

**For every IFC reader: each element now carries `BIMForge_Fingerprint`
(C.16).** `build` and `dxf2bim` write it on every IfcElement: a hash each of
the element's attributes, placement, shape and property sets, the names of
the sets covered, and the method. It adds one property set per element and
moves no GlobalId; ignore it if you don't need it. A tool that edits a
model of ours leaves it alone.

**For every IFC reader: a spec with no `project.facility` is now written in
its family's IFC4X3 facility tree (C.13).** On IFC4X3, `est-bim build`
used to write a spec that names no facility as IfcSite > IfcBuilding >
IfcBuildingStorey, even for a bridge. Each family now declares the facility
it is built as, and its parts:

- the bridge: an IfcBridge GIRDER (Superstructure; Substructure > each
  abutment and bent);
- the culverts: an IfcBridge CULVERT (the wingwall with a part per wall);
- the walls, headwalls and 732SW barrier: an IfcRoad with a Roadside part;
- the deck-mounted barrier and the handrail: an IfcBridge's Surface
  structure;
- the approach slab: an IfcBridge's Abutment 1;
- the road corridor: an IfcRoad;
- the demo box, spillway and pipe supports: an IfcFacility.

The default facility is named for the project (`project.name`), not the
family. The build prints a one-line note when it does this. In such a file
the IfcBuilding and IfcBuildingStorey are gone and the facility and its parts
are new. The relationships and other roots after them in the file may take
new GlobalIds, but **no element's GlobalId changes**. To keep the old tree,
write `project.facility: building` (new). Nothing changes for:

- a spec that declares its facility (every shipped example does);
- an IFC4 build;
- a family from outside the package that declares no default;
- a model built in Python.

A family declares its default with `bimforge.author.spatial.facility_default`.
The spec's and the paycodes' `spatial_parts:` still win over the default
parts. Such rules on a spec with no facility used to be ignored with a
note; on IFC4X3 they now apply, and a rule that leaves a part with nothing
contained in it (one that places only the members of a handrail or barrier
run) fails the build's empty-part check.

**Alignments take station equations, azimuth tangents and profiles from
PVIs; all three are additive.** `Alignment(..., equations=[{"sta_internal",
"sta_back", "sta_ahead"}, ...])` carries station equations, with
`to_internal(printed, region=None)` and `to_printed(internal)` going between
printed and internal stations; every existing station argument stays
internal. A run tangent may give `"azimuth"` (degrees clockwise from north)
in place of `"bearing"`. A numeric curve `delta` is decimal degrees, and a
negative one is refused: the direction comes from `turn`. `Profile.from_pvis`
builds a profile from `{"sta", "elev", "curve_length"}` PVIs, with a PVI
that has no vertical curve as an angle point, and `Profile.elev` and
`Profile.grade` no longer divide by zero on a zero-length curve.

### Fixed

- `est-bim schedule --returned` now reports a returned file's edits to our
  elements. It used to check only tasks, controls and resources, so an
  element another tool moved, reshaped, renamed, re-propertied, split or
  deleted was rebuilt from the source without a word, against
  `docs/globalid-contract.md`. Each element is checked against its own
  fingerprint, not the rebuild, so a spec changed since the issue never
  reads as a downstream edit. The report (`<out>.carry.json`) gains
  `changed` (which parts) on each modified element, `not_returned` (ours the
  rebuild has and the returned file does not), `proposed` and `unchecked`
  (elements from a file written before this change).
- A piece another tool split from one of our elements (an element naming
  ours in a `ParentGlobalId` property, with `StationStart`, `StationEnd`
  and `Alignment` beside it) was carried onto the rebuild beside our whole
  element, counting the quantity twice. It is now held back with what makes
  it up and reported in `proposed`, its parent and stations included, for
  the spec to take (M.16, M.18). The convention is in
  `docs/globalid-contract.md`.

## 0.1.136 — 2026-11-30

**For every IFC reader (ProjectCommand and BidSheet.ai among them):
`Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities` are no longer written
(M.17).** 0.1.135 wrote them beside the new sets for one release, as it
announced. `build` and `dxf2bim` now write each element's quantities in the
standard set of its class (`Qto_WallBaseQuantities`,
`Qto_FootingBaseQuantities`, ...) and in `BIMForge_BaseQuantities`, each
quantity once. Read the standard set, then `BIMForge_BaseQuantities`.
`bimforge/bim/contract/qto_moves.json` maps each old `set.name` to the new
one, per schema and class: the table at the end of this section sums it up
and [docs/qto-moves.md](docs/qto-moves.md) prints all of it. BIMForge's own
readers (`est-bim takeoff`, `ifc2gis`, `model-elements`, `est-bim check`,
`estimate5d`, `carry_forward`) still read the old set of a 0.1.135 or older
file, last. The measure names change as 0.1.135 said they would: a wall's
per-element measure in the takeoff JSON is now `GrossFootPrintArea` (IFC4:
`GrossFootprintArea`) and a rebar's `Weight`, where a 0.1.135 file gave
`GrossArea` and `GrossWeight`, and `ifc2gis` drops its `GrossArea` and
`GrossWeight` attributes on them and keeps `GrossFootPrintArea` and
`Weight`. Totals are unchanged: every example's takeoff is the 0.1.135
one, quantity by quantity and element by element. The old sets' own
GlobalIds (each set and its relationship) go, and no other GlobalId moves.
`model-elements` already named the new sets as `source` on a 0.1.135 file,
so a BidSheet.ai import reports nothing changed. A build-to-build compare
against a 0.1.135 file reports the old sets removed.
`outputs.ifc_legacy_qto` is gone: a spec that still sets it, to true or
false, is refused; delete the key.

**For readers of the terrain set:** the terrain's provenance
set is renamed `Pset_BimforgeTerrain` -> `BIMForge_Terrain`, same
properties; a reader of the old name must read the new one.

### Added

- **A curve whose length is not radius x delta is named at build.** Plans
  print curve lengths rounded, so a spec typed from them ends each curve
  (by its delta) up to a millimetre or so from where IFC ends it (by its
  length): the build prints `warning: alignment ML: curve 1 at 16+00.00 has
  length 349.07 ft, but R 1000 x delta 20 deg is 349.06585 ft: ...` for
  each such curve over 0.01 mm (ALS016's tolerance), and builds on.
  `Alignment.curve_length_notes`.
- **`docs/qto-moves.md`: the moves file as a table, for readers.** Per
  class, each quantity of the old sets with the set and name it is stated
  under on IFC4X3 and on IFC4, printed from
  `bimforge/bim/contract/qto_moves.json`.
  `python -m bimforge.author.standard_qto` writes both, and `--check` (and
  a test) fails when either is stale.
- **A readiness test (W.17).** `test_readiness.py` builds every example
  and conformance spec and holds it to its row of
  `bimforge/bim/tests/readiness.yaml` both ways: a column lost fails, and
  a column gained fails until its row is raised. `bimforge.bim.readiness`
  measures a file by the "Family readiness" columns, and ROADMAP.md's grid
  must be the file rendered.
- **Four more shipped examples:** `caltrans-b9-approach-slab`, `spillway`,
  `pipe-supports`, and `sacramento-county-9-26h-headwall`, the 24 in pipe
  row of the County of Sacramento's Standard Drawings 9-26H and 9-26G with
  the trash rack and guardrail. The 9-26H family is simpler than the
  drawings (P.15).

### Changed

- **The terrain's own set leaves the `Pset_` prefix (C.14, PSE001).**
  `Pset_BimforgeTerrain` is now `BIMForge_Terrain`, beside
  `BIMForge_Dimensions`, `BIMForge_Route` and `BIMForge_Model`:
  buildingSMART keeps `Pset_` for its standard sets. Nothing in BIMForge
  read the old name.
- **The examples' curves are their radius times their delta (C.14,
  ALS016).** The bridge example's curves are 418.87902 and 174.53293 ft
  (were 418.88 and 174.53) and the road corridor's 349.06585 ft (349.07),
  so each ends in IFC (length / radius) where the next segment starts; the
  road's EC and end move 0.004 ft back, to 19+49.06585 and 25+49.06585,
  its profiles with them. ALS016 and PSE001 leave `scripts/bsi_baseline.yaml`.
- **Four conformance specs are examples now (W.17).** A reader building
  `conformance_specs/approach-slab.spec.yaml`,
  `headwall-926-rack-guardrail.spec.yaml`, `spillway.spec.yaml` or
  `pipe-supports.spec.yaml` finds them in `bimforge/author/examples` as
  `caltrans-b9-approach-slab`, `sacramento-county-9-26h-headwall`,
  `spillway` and `pipe-supports`. A new conformance spec,
  `demo-box-facility-part`, writes a facility part.
- The conformance suite builds every spec once a run, in a session fixture
  (`built`, `bimforge/bim/tests/conftest.py`) that `test_readiness.py`
  shares.

### Removed

- **The old generic quantity sets (M.17, C.14, QTY001).** The build no
  longer writes `Qto_BaseQuantities`, and `dxf2bim` no longer writes
  `Qto_TakeoffBaseQuantities`; buildingSMART's QTY001 leaves
  `scripts/bsi_baseline.yaml`, which now holds no finding of ours (GRF005
  is disputed, C.15). The build numbers its other roots as if the old set
  were still written, so no recorded GlobalId moves
  (`test_example_globalids`). The conformance spec `standard-qto-only`
  goes: every build is that shape now, and the suite holds every output to
  having no old set and pays each one the same with the old set put back
  (a 0.1.135 file) and with it alone (an older one).
- **`outputs.ifc_legacy_qto`, and `legacy_qto=` on `emit_ifc` and
  `emit_combined_ifc`.** A spec that sets the key, to true or false, is
  refused: `outputs.ifc_legacy_qto is no longer an option:
  Qto_BaseQuantities was dropped in 0.1.136 and is not written (M.17);
  delete the key`.

### Fixed

- **The examples' Caltrans item numbers match the 2025 item list**
  (`bimforge/caltrans/dictionary/caltrans-items-2025.bsdd.json`), and each
  paycodes header names its items. Headwalls (D89, D90) 510092 (were
  510060), their bars in the concrete; box culvert 510090 / 520107 (were
  510060 / 520102), and the culvert wingwall paid in them; bridge
  substructure 510053 (was 510060), footings 510051; 732SW barrier 839719
  (was 832001), 842 barrier 839746 (was 832005), tubular handrailing 833088
  (was 833601), the transition HS bolts uncoded (were 833602); the road
  corridor's HMA 390132 by the TON (was CY) from a placeholder Gmb 2.35
  density, its path HMA 390132, path base 260203 and path rail 833094.
- A wall table's `batter: 0.0` (or any numeric zero) reads as no batter; a
  bare non-zero number is refused as not `run:rise` (e.g. `0.5:12`).
- Box culvert tables with quoted cover keys (`"10":`, `"20.5":`) find their row;
  a project `tables_file` row keyed `"10":` replaces a pack's `10:` row instead
  of being shadowed by it, and one cover tabulated twice is refused.
- standard-plan refuses a `top_of_wall.grid_ft` that is not a finite number
  greater than zero (zero or less looped forever; true, inf, null, "8").
- A spec (any section, and its `tables_file`) that holds a bare `on:`/`off:`/`yes:`/`no:` key (read as
  true/false by YAML 1.1) is refused with the path to quote; a barrier run
  with no length names its three forms (`straight_length_ft`, `path`, `on`).

### Known limitations

- **`takeoff check` follows the wall alias one way** (as in 0.1.135). A
  takeoff recorded off a file of this release (a wall's measure
  `GrossFootPrintArea`), checked against a 0.1.134 or older file, which
  states the old set alone, reports the wall missing.

#### Where the old quantities are now (M.17)

The summary; [docs/qto-moves.md](docs/qto-moves.md) has every name, per
schema and class, from `bimforge/bim/contract/qto_moves.json`.

| Class | To its standard set (IFC4X3) | IFC4 |
|---|---|---|
| IfcBeam | `Qto_BeamBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight, Length | the same |
| IfcBearing | none | not in IFC4: written as IfcBuildingElementProxy |
| IfcBuildingElementProxy | none | the same |
| IfcColumn | `Qto_ColumnBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight | the same |
| IfcCourse | `Qto_CourseBaseQuantities`: Length | not in IFC4: written as IfcBuildingElementProxy |
| IfcCovering | `Qto_CoveringBaseQuantities`: GrossArea | the same |
| IfcDiscreteAccessory | none | the same |
| IfcEarthworksCut | `Qto_EarthworksCutBaseQuantities`: Length | not in IFC4: written as IfcBuildingElementProxy |
| IfcEarthworksElement | none | not in IFC4: written as IfcBuildingElementProxy |
| IfcEarthworksFill | `Qto_EarthworksFillBaseQuantities`: Length | not in IFC4: written as IfcBuildingElementProxy |
| IfcElementAssembly | none | the same |
| IfcFooting | `Qto_FootingBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight, Length | the same |
| IfcGeographicElement | none | the same |
| IfcMechanicalFastener | none | the same |
| IfcMember | `Qto_MemberBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight | the same |
| IfcPile | `Qto_PileBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight, Length | the same |
| IfcPipeSegment | `Qto_PipeSegmentBaseQuantities`: GrossWeight, Length | the same |
| IfcPlate | `Qto_PlateBaseQuantities`: GrossVolume, GrossWeight | the same |
| IfcRailing | `Qto_RailingBaseQuantities`: Length | the same |
| IfcReinforcingBar | `Qto_ReinforcingElementBaseQuantities`: Count, GrossWeight as Weight, Length | the same |
| IfcSlab | `Qto_SlabBaseQuantities`: GrossArea, GrossVolume, GrossWeight, Perimeter | the same |
| IfcWall | `Qto_WallBaseQuantities`: GrossArea as GrossFootPrintArea, GrossVolume, GrossWeight, Length | `Qto_WallBaseQuantities`: GrossArea as GrossFootprintArea, GrossVolume, GrossWeight, Length |
| IfcWallStandardCase | `Qto_WallBaseQuantities`: GrossArea as GrossFootPrintArea, GrossVolume, GrossWeight, Length | `Qto_WallBaseQuantities`: GrossArea as GrossFootprintArea, GrossVolume, GrossWeight, Length |

Every other quantity of `Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities` goes to `BIMForge_BaseQuantities` under its own name.

## 0.1.135 — 2026-11-29

Quantities in buildingSMART's standard quantity sets (M.17, #139). This release is the overlap: the old generic sets are still written beside the new ones, so readers can move first.

**For every reader: `Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities` are deprecated.** 0.1.135 writes them as before; 0.1.136 drops them, and buildingSMART's QTY001 leaves `scripts/bsi_baseline.yaml` with them (C.14). Read each element's standard set for its class (`Qto_WallBaseQuantities`, `Qto_FootingBaseQuantities`, ...) and `BIMForge_BaseQuantities` instead. The table at the end of this section, and `bimforge/bim/contract/qto_moves.json` per schema and class, say where each old quantity is now. Until 0.1.136 each quantity is stated twice per element. A reader that reads one named quantity from one set, or set by set, sees no change. A reader that adds up every quantity across all of an element's sets counts each one twice. If a reader reports that, the fallback is to make the old set opt-in (a `--legacy-qto` flag, not built) instead. A `dxf2bim` slab or wall never had an old set, so some of its quantities move now (see Changed).

**For BidSheet.ai and other `est-bim` callers:** `est-bim estimate5d` now prices the road-corridor example, which 0.1.134 refused (see Fixed). The first import of a 0.1.135 file reports every modelled quantity as changed, once, with identical values. `est-bim validate` now checks in its own code that a classified element carries a quantity to measure, where `takeoff.ids` checked it before. The finding keeps its label and section, and its message is new. The takeoff JSON names the measure each element was read under. On a 0.1.135 file, which keeps the old sets, a wall's GrossArea still reads from the old set (measure `GrossArea`), and so does a rebar's `GrossWeight`. From 0.1.136, when the old sets are gone, the per-element measure for them becomes `GrossFootPrintArea` (IFC4: `GrossFootprintArea`) and `Weight`, as it already is on a file with the new sets alone. `ifc2gis` attributes change the same way: the `GrossArea` and `GrossWeight` attributes go and `GrossFootPrintArea` and `Weight` stay. Totals are unchanged.

**For IFC readers (ProjectCommand among them):** each cost item references the one quantity it priced, in the new sets. `carry_forward` moves a check on an old set's quantity, or on a standard-set quantity the rebuilt element no longer states there, to the set the rebuilt element states it in, and reports each move.

### Added

- **Quantities in buildingSMART's standard sets (M.17).** `build` and
  `dxf2bim` write every element's quantities in the standard quantity set
  of the class it is written as (`Qto_WallBaseQuantities`,
  `Qto_FootingBaseQuantities`, `Qto_SlabBaseQuantities`, and the beam,
  column, member, pile, plate, pipe-segment, covering, reinforcing,
  railing, course and earthworks sets). A quantity goes there under the
  standard name when the standard meaning is what bimforge measured. The
  rest go in `BIMForge_BaseQuantities`: Count outside a reinforcing set,
  the footprint's mean Width and the volume-equivalent Height, a slab's
  Length, a column's and a member's plan Length, OuterSurfaceArea, and
  every quantity of a class with no standard set (a proxy, a fastener, an
  accessory, an assembly, pay-item excavation, a bearing, a geographic
  element, and the IFC4X3-only classes on IFC4). Each quantity is stated
  once across the two sets, with the value and unit it had. A wall's
  GrossArea is its `GrossFootPrintArea` (IFC4: `GrossFootprintArea`), and
  a bar's GrossWeight its `Weight`. One reviewed table,
  `bimforge/author/standard_qto.py`, decides, and a test holds it to
  ifcopenshell's quantity templates on IFC4X3 and IFC4. The road
  corridor's sets go through it too. M.3's formulas keep their text: the
  box's Length is in the standard set and its Width and Height in
  `BIMForge_BaseQuantities`, and the gate reads a formula over both. A
  name the two sets state with different values fails it.
  `Element.standard_qto` takes `count` and `weight` (lb) measures. The
  emit now fails on a family value that is not a finite number, on a name
  its set's template does not define, and on a value the build measured
  differently (relative 1e-6). No shipped family gives one. The new sets
  have keyed GlobalIds and are written after the sweep, so no recorded
  GlobalId moves; the IFC4 golden digests are re-recorded.
- **`bimforge/bim/contract/qto_moves.json`.** Per schema and class, where
  each quantity of `Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities` is
  stated from this release, for every quantity bimforge writes
  (`Qto_BaseQuantities.Height` -> `BIMForge_BaseQuantities.Height` on a
  wall, never the standard set's Height). It is generated from the table
  (`python -m bimforge.author.standard_qto`) and held by tests to the
  table and to what a build writes. It is for a reader that keys records
  by GlobalId, set and name outside the file.
- **A spec can leave the old sets out.** `outputs: {ifc_legacy_qto:
  false}` builds the IFC without `Qto_BaseQuantities` (default `true`);
  `emit_ifc` and `emit_combined_ifc` take it as the keyword
  `legacy_qto=`.
  The conformance spec `standard-qto-only` builds the B3 wall that way, on
  both schemas, and CI holds its outputs to no QTY001.

### Changed

- **Readers take the standard set first.** A name in several of an
  element's sets is read from the standard set, then
  `BIMForge_BaseQuantities`, then the old set (`ifc_takeoff`, `ifc2gis`,
  `model-elements`). The values agree, so every takeoff of a bimforge file
  is unchanged. The takeoff reads Depth, Thickness, UndisturbedVolume,
  CompactedVolume and LooseVolume, and never reads
  `Qto_BodyGeometryValidation`. A map's `GrossArea` reads a wall's
  `GrossFootPrintArea` (IFC4: `GrossFootprintArea`), so a wall that states
  only `Qto_WallBaseQuantities` (a Revit or Tekla export, say) is now paid
  off its footprint, where it was skipped. The takeoff JSON records the
  name it read: on a file with the new sets alone a wall's element row
  says `GrossFootPrintArea`, and `takeoff check` follows the alias, so an
  overlap takeoff and a new-sets takeoff compare clean.
- **`model-elements` names the set it read.** `source` is the set the
  value was read from (`Qto_WallBaseQuantities.GrossVolume`,
  `BIMForge_BaseQuantities.GrossVolume`). `--form-area` takes the new
  names and follows an old `Qto_BaseQuantities.Name` to its new set.
- **For BidSheet.ai: the first import after the switch reports every
  modelled element as changed, once.** BidSheet.ai stores `source` in each
  modelled quantity's formula text (`IFC <source>`) and matches only its
  `IFC` prefix, so an import of a 0.1.135 file reports every modelled
  quantity changed with identical values. Values, units and prices are
  unchanged, and the workbook fingerprint does not include the formula. A
  build-to-build compare also reports the added sets, and a count of
  stated quantities doubles.
- **`est-bim validate` checks that a classified element has a quantity to
  measure; `takeoff.ids` no longer does.** IDS cannot say "some quantity
  set holds one", and an element's quantities are now split between its
  standard set and `BIMForge_BaseQuantities`. The check reads the same sets
  the takeoff does. Its finding keeps the label `takeoff.ids: Classified
  elements carry a quantity to measure`, the takeoff section and its
  verdict. Its message now names the element and the names the takeoff
  can sum. A third-party IDS tool running `takeoff.ids` no longer checks
  this. `takeoff.ids`'s dimension check takes the new names
  (GrossFootPrintArea and GrossFootprintArea, UndisturbedVolume,
  CompactedVolume, LooseVolume, and Depth and Thickness as lengths), so one
  of those written as the wrong `IfcQuantity` type now fails. The names
  the takeoff can sum, which `takeoff-coverage.ids` and `est-bim validate`
  read, add all of them but Depth and Thickness.
- **Cost items reference the new sets only.** `estimate5d` references the
  one quantity it priced, from the new sets on every item of a schedule
  when the file states its quantities there, so no cost item points at a
  quantity 0.1.136 drops. It no longer references every same-named
  quantity of an element. An older file reads each element's sets with
  its own old set first, name by name, so a name only a standard set
  states (Depth, Thickness, UndisturbedVolume, CompactedVolume,
  LooseVolume, in a federated file mixing a 0.1.134 and a 0.1.135 model)
  is priced as `est-bim takeoff` pays it. The report says which it read
  (`qto_sets`), and `est-bim estimate5d` prints
  `quantities read from the new sets (M.17)`, or the old sets and the
  first element that kept it on them.
- **Checks follow their quantity.** `carry_forward` moves a check keyed to
  `Qto_BaseQuantities.X` or `Qto_TakeoffBaseQuantities.X` onto the set the
  rebuilt element states it in, by `qto_moves.json`, so it reads current
  or lapsed, never gone. A wall's GrossArea check becomes
  `GrossFootPrintArea` (IFC4: `GrossFootprintArea`), retitled. A check
  already on the destination wins, and a move not made stays on the old
  set. A check on a class's standard set that the rebuilt element no
  longer states there follows the quantity, which is how a `dxf2bim`
  slab's or wall's checks follow what this release moves (see `dxf2bim`
  below): a line-drawn slab's
  `Qto_SlabBaseQuantities` Length, Width and Height, and an area-drawn
  wall's `Qto_WallBaseQuantities` Width and Perimeter, go to
  `BIMForge_BaseQuantities`, and the wall's GrossArea to its
  `GrossFootPrintArea` (IFC4: `GrossFootprintArea`), when the rebuilt
  element states them there. The carry report lists each move (`moved`,
  with `skipped` on one not made), and `est-bim schedule --returned`
  prints them. `est-bim check --what` help and a missing quantity's error
  name the class's standard set.
- **`dxf2bim` writes the standard sets.** A column, a covering or a proxy
  keeps `Qto_TakeoffBaseQuantities` through 0.1.135 and gains its standard
  set (where its class has one) and `BIMForge_BaseQuantities`. A slab's and
  a wall's set always had the standard name, so it has no old set to keep,
  and what is not standard moves now. An area slab's extrusion depth stays
  its Width (the thickness), and a line-drawn wall keeps Width and Height.
  A line-drawn slab keeps only GrossVolume; its Length, Width and Height
  move to `BIMForge_BaseQuantities`. An area-drawn wall's Width and
  Perimeter move to `BIMForge_BaseQuantities` and its GrossArea becomes
  `GrossFootPrintArea`. A Count in the new sets is whole; the old set
  writes it as before.

### Fixed

- **`est-bim estimate5d` prices the road-corridor example.** 0.1.134
  refused it: a railing's Length was referenced in both
  `Qto_BaseQuantities` and `Qto_RailingBaseQuantities`, so the schedule
  read back at more than it priced ("the TENDER schedule reads
  $155,050.33 but prices $152,455.33: not written" on a test price
  list). Each cost item now references the one quantity it priced.

### Known limitations

- **`takeoff check` follows the wall alias one way.** A takeoff recorded
  off a file with the new sets alone (a wall's measure
  `GrossFootPrintArea`), checked against a file with the old set alone
  (0.1.134 or older), reports the wall missing.
- **`carry_forward` orders two old-set checks on one quantity by
  `TimeOfApproval` as text.** That orders the times `est-bim check` writes;
  a foreign time with a UTC offset may be misordered.

#### Where the old quantities are now (M.17)

| Class | To its standard set (IFC4X3) | IFC4 |
|---|---|---|
| IfcBeam | `Qto_BeamBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight, Length | the same |
| IfcBearing | none | not in IFC4: written as IfcBuildingElementProxy |
| IfcBuildingElementProxy | none | the same |
| IfcColumn | `Qto_ColumnBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight | the same |
| IfcCourse | `Qto_CourseBaseQuantities`: Length | not in IFC4: written as IfcBuildingElementProxy |
| IfcCovering | `Qto_CoveringBaseQuantities`: GrossArea | the same |
| IfcDiscreteAccessory | none | the same |
| IfcEarthworksCut | `Qto_EarthworksCutBaseQuantities`: Length | not in IFC4: written as IfcBuildingElementProxy |
| IfcEarthworksElement | none | not in IFC4: written as IfcBuildingElementProxy |
| IfcEarthworksFill | `Qto_EarthworksFillBaseQuantities`: Length | not in IFC4: written as IfcBuildingElementProxy |
| IfcElementAssembly | none | the same |
| IfcFooting | `Qto_FootingBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight, Length | the same |
| IfcGeographicElement | none | the same |
| IfcMechanicalFastener | none | the same |
| IfcMember | `Qto_MemberBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight | the same |
| IfcPile | `Qto_PileBaseQuantities`: CrossSectionArea, GrossVolume, GrossWeight, Length | the same |
| IfcPipeSegment | `Qto_PipeSegmentBaseQuantities`: GrossWeight, Length | the same |
| IfcPlate | `Qto_PlateBaseQuantities`: GrossVolume, GrossWeight | the same |
| IfcRailing | `Qto_RailingBaseQuantities`: Length | the same |
| IfcReinforcingBar | `Qto_ReinforcingElementBaseQuantities`: Count, GrossWeight as Weight, Length | the same |
| IfcSlab | `Qto_SlabBaseQuantities`: GrossArea, GrossVolume, GrossWeight, Perimeter | the same |
| IfcWall | `Qto_WallBaseQuantities`: GrossArea as GrossFootPrintArea, GrossVolume, GrossWeight, Length | `Qto_WallBaseQuantities`: GrossArea as GrossFootprintArea, GrossVolume, GrossWeight, Length |
| IfcWallStandardCase | `Qto_WallBaseQuantities`: GrossArea as GrossFootPrintArea, GrossVolume, GrossWeight, Length | `Qto_WallBaseQuantities`: GrossArea as GrossFootprintArea, GrossVolume, GrossWeight, Length |

Every other quantity of `Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities` goes to `BIMForge_BaseQuantities` under its own name.

## 0.1.134 — 2026-11-28

One command to accept a file, `est-bim validate` (#133), with every shipped family and its options held to buildingSMART's normative rules in CI; earthwork as triangle meshes and the terrain carve as a check (#132).

**For BidSheet.ai and other `est-bim validate` callers:** the output is by section with a `verdict:` line, an unreadable file exits 2, `--no-rules` exits 1 (`incomplete`), and the takeoff and rules sections need `bimforge[ids]` (now with pytest). See Changed.

**For IFC readers (ProjectCommand among them):** corridor cut and fill bodies are `IfcTriangulatedFaceSet`s, and the terrain's carve is reported in `Pset_BimforgeTerrain.CarveStatus`; `Carved` is always false.

### Added

- **`est-bim validate` accepts a file in one command (C.11, X.8).** It runs
  the schema, its where and global rules, buildingSMART's alignment checks
  (C.12), the structure checks the build gate makes on a written file (the
  spatial tree and facility parts, products reaching the site, quantity
  formulas, representation types, an unhosted cut) and the takeoff contract
  (`takeoff.ids`, and any `--ids` document; `takeoff-coverage.ids` is
  advisory), and gives one verdict: `clean`; `issues` (a check that crashes
  on the file is a failing finding); `incomplete` when nothing failed but a
  failing section did not run (`--no-rules`, no `bimforge[ids]`, no pytest
  for the rules, or a schema outside the contract's `ifcVersion`, such as
  IFC2X3) or a rule could not be evaluated (`rules.unevaluated`); or
  `unreadable`. Exit 0 when clean, 1 on issues or incomplete, 2 when the
  file or an `--ids` document cannot be read. `--json` writes the
  `bimforge-validate/1` result, with each section's findings, the file's
  sha256, the versions used and the buildingSMART rule set CI held this
  release's families to, read from the shipped
  `bimforge/bim/contract/bsi_rules.yaml` (CI's `bsi-rules` job checks its
  rules out from the same file). Library: `bimforge.bim.validate.validate`.
  The structure checks are the gate's own (`gate.spatial_issues`,
  `formula_issues`, `representation_issues`, `unhosted_cut_issues`), so a
  build and `validate` hold a file to one code path.
- **CI builds every shipped family, with its options.** Seven conformance
  specs (`bimforge/bim/tests/conformance_specs/`) build the four families no
  example built (`approach-slab`, `headwall-926` with its rack and
  guardrail, `pipe-supports`, `spillway`) and options the examples leave off
  (an 842 profile ring and Mod dimension, a B3 wall with a `terrain:` block
  on a stubbed ground), on both schemas, for buildingSMART's normative
  rules. Every file the conformance suite writes must get verdict `clean`
  from `validate`; a shipped family no spec builds fails the suite. The
  offline 3DEP stub the terrain tests use is `bimforge.terrain.testing`.
- **A new-family skill** (`.claude/skills/new-family/SKILL.md`): the steps a
  family takes to ship, each with the check that proves it.

### Changed

- **`est-bim validate` reports by section with a verdict.** Stdout gives
  one line per section, the class counts, `verdict: ...`, then a line saying
  the normative rules were not run, in place of `schema issues: N` and
  findings on stderr. It exits 2, not 1, on a file it cannot read, and
  `--no-rules` now exits 1 (`incomplete`) where it exited 0. Without
  `bimforge[ids]` it exits 1 (`incomplete`, the takeoff contract not run)
  where it exited 0; and the alignment, structure and takeoff-contract
  checks are new failing sections, so a file that passed before (a Revit or
  Tekla export without the contract's quantities, say) can now exit 1.
- **`bimforge[ids]` installs pytest beside ifctester.** ifcopenshell's rule
  executor, which evaluates the schema's where and global rules, imports
  pytest; without it `validate` reports the rules `not run` rather than
  passing them.
- **Earthwork is written as triangle meshes (E.5).** Each road-corridor cut
  and fill body is an `IfcTriangulatedFaceSet` (RepresentationType
  `Tessellation`), one point list and one index list, `Closed` true when it
  closes and wound outward, in place of an `IfcFacetedBrep` of merged
  coplanar faces. The ground side follows the terrain's triangles, which
  seldom share a plane: on a 9,319 ft test road's 64 fills the merge left
  50,113 faces of 58,494 triangles at about 180,000 entities and 8.8 MB,
  and it was where shapes broke (a band under its volume, a face with holes
  web-ifc could not triangulate). Volumes are unchanged: the quantity sets
  come from the columns, not the shape. Other closed meshes stay merged
  breps. **For ProjectCommand:** cut and fill bodies arrive as closed face
  sets; feature edges only, as agreed.
- **A terrain carve is a check, and says what it found (G.5).**
  `attach_terrain(cuts=...)` no longer ships the carved solid: the ground
  is the open surface, each cut voiding it (E.1), and the carve runs beside
  it. Its provenance records `CarveStatus` (`not asked`, `boolean failed`,
  `timed out`, `carved`) beside `Carved` (now always false), and a finished
  carve the existing ground the cuts take out together
  (`CarveRemovedVolume`) and cut by cut (`CarveCutsVolume`); the post gate
  fails when the two differ, since overlapping cuts count that ground twice,
  and warns on a carve that did not finish (`CarveReason`). A carve asked
  for without `trimesh` and `manifold3d` fails the build
  (`CarveUnavailable`), so a spec builds the same file everywhere; the
  boolean runs in a child process stopped after `timeout_s` (600 s). `carve`
  returns a `Carve` in place of its 4-tuple, and the terrain element no
  longer gains "(excavation carved)".

## 0.1.133 — 2026-11-26

Modified standards recorded on the B3 wall and the barriers (#125), terrain from a spec and `est-bim terrain` (#127), the road corridor's shared-use path (#126), and the examples fixed (#130): four families built in the model frame, the ground in the IfcSite, and every example in its IFC4X3 facility.

**For ProjectCommand and BidSheet.ai:** the shipped examples no longer write an IfcBuilding or IfcBuildingStorey. Each is an IfcBridge, IfcRoad or IfcFacility decomposed into IfcBridgePart / IfcRoadPart / IfcFacilityPart, and the TERRAIN ground is contained in the IfcSite. A reader that finds elements through storeys must read the facility parts (any `IfcRelContainedInSpatialStructure`) instead.

**For ProjectCommand and BidSheet.ai:** `BIMForge_Route` holds the first
`IfcComplexProperty`s BIMForge writes (one per changed value, UsageName
`Difference`); a reader of property sets that expects single values must
skip or read them. `model-elements` sends `route`, `based_on` and
`differences`.

### Added

- **Terrain from a spec (G.9).** A top-level `terrain:` block gives any
  model its existing ground: `{source: dem | lpc, cache, margin_ft,
  spacing_m, vshift_m}`, one IfcGeographicElement TERRAIN from USGS 3DEP
  (the 1 m DEM or the lidar point cloud's bare earth) over the plan extent
  of the model's elements grown by `margin_ft`, cached under `cache` so
  rebuilds are offline. The shift from 3DEP's NAVD88 comes from `vshift_m`,
  else from `project.vertical_datum` (NAVD88 none, NGVD29 by NOAA NCAT at
  the base point), and is written into the provenance with its source
  (`VerticalShiftSource`). The road corridor measures against the same
  ground with `ground: {source: terrain}`; a plane-ground corridor with a
  `terrain:` block keeps its plane levels and carries the fetched ground.
  `est-bim terrain SPEC [--refresh] [--family-path DIR]` fetches the ground
  ahead of the build and reports its footprint, cells, source, vintage,
  quality level, shift and cache files. A cached DEM now records the area it
  was fetched for beside it (`<cache>.json`), and a lidar grid its bbox and
  CRS: a build whose footprint, margin, spacing or CRS has changed fails,
  naming the cache and `est-bim terrain SPEC --refresh`, where it stretched
  the old raster over the new area. A `params.terrain` key is refused.
- **Modified standards are recorded (M.8, M.9).** Every element whose
  family checks it (the B3 wall, the 842 and 732SW barriers) carries
  `BIMForge_Route`: its `Route` (standard, modified-by-value,
  modified-by-part, modified-by-section or bespoke), the class it is
  `BasedOn` (its classification stays the standard's, so a Type 842 (MOD)
  is found as a Type 842), and each value it changed as an
  IfcComplexProperty (UsageName `Difference`) of `Standard`, `Actual` and
  `Source`. The differences come from what the spec says: a project's
  `tables_file` is compared with the packaged tables it names, or its
  family's own (the B3 wall's `caltrans/b3-retaining-wall`), and the build
  log lists every changed value and counts the values it adds; a row the
  project's tables choose where the pack would choose another (a table
  missing rows) is a `Row` difference; a barrier run's Mod dimensions (842,
  732SW) are modified by value, its own `profile` modified by section. A
  bespoke `bimforge.author` element may say what it is `based_on`. An
  element its family does not check (the road corridor, the D-series,
  B11-51) gets no route.
  `gate: {modified: warn | error | off}` (default warn) lists, fails on,
  or ignores modified elements. `model-elements` sends `route`,
  `based_on` and `differences`. The shipped B3 examples' tables differ
  from the 2025 pack in 13 values (rounded Type 1 rows), so their Type 1
  slices are modified by value.

- **Road corridor part C: a shared-use path on its own profile (P.6).** All
  optional (`params.path`); a spec without it builds as before. Held to the
  Caltrans HDM (08/08/2025), Index 1003.1, and the USFS Equestrian Design
  Guidebook (2007) as guidance:
  - the path is part of one side of the road's section while it is beside
    the road: its paved edge `separation` ft from the road's outer edge of
    shoulder (5 ft at least - up to a path gap's 1 ft transition foot, so a
    row inside the gap cannot hide a narrowing beside it - narrowing to the
    deck's 1.5 ft over `approach_ft` each side of a bridge, where it must
    meet the deck within 0.01 ft), on the profile the spec gives, its courses held normal to its
    own grade; cut, fill and walls are one earthwork over the whole section,
    counted once, and a course's `Volume = PathLength * Width * Thickness`
    holds across curve ends;
  - between road and path: natural ground where both slopes daylight apart,
    else a slope at `strip.max_ratio` (2:1) or flatter (guarded below a
    higher road where steeper than `fill.ratio`), else a wall at the road's
    hinge (with its barrier) or at the path's shoulder (with the path's
    42 in rail); `walls: auto` places them;
  - `path.gaps`: the path on a structure of its own; `path.equestrian`: an
    unpaved tread beyond a buffer, with an optional open rail fence and a
    54 in rail on walls along it; `path.own`: stretches where the path
    leaves the road on a corridor of its own (its own alignment, profile,
    section, walls and earthwork), handed over where natural ground lies
    between, its footprint never crossing the road's, its profile carrying
    the path's grade on at both ends (both along the path's centreline, so
    on a road curve path.profile's per-station grade over 1 - kappa u), its
    radius (at 20 or 30 mph, `design_speed_mph`), grade and crest checks and
    its runs followed along the path's own length;
  - `outputs.path` lists the path by road station (an own stretch's
    hand-over and rejoin rows note it, `own <n> hand-over` / `rejoin`; a
    strip with no slope or flatter than 100:1 is `level`; the barrier is
    `rail` where the road's guardrail or a `wall-road` strip wall's barrier
    stands, and no barrier-needed check is listed there);
    `outputs.path_checks` lists
    every advisory deviation (grade over 5 %, over 2 % sustained, crests
    short of stopping sight distance with the 30 mph downgrade rule,
    separations needing a barrier, approaches under 5 ft, strip walls, steep
    decks, the deck width a tread needs, radii on own stretches, the
    equestrian guidance).
- **For ProjectCommand and BidSheet.ai:** the path is an `IfcRoadPart`
  USERDEFINED, ObjectType `SHAREDUSEPATH` (class
  `road-corridor-shared-use-path`), and a tread one of ObjectType
  `EQUESTRIANTRAIL` (`road-corridor-equestrian-tread`): spatial parts now
  carry a family-dictionary class reference. Their courses are `IfcCourse`
  (class `road-corridor-course`, named `<course> path STA ...`,
  `<course> tread STA ...`, and `<course> path <n> STA ...` on an own
  stretch's stationing). Rails on walls holding the path up are
  `IfcRailing` GUARDRAIL typed "Path rail" (`road-corridor-path-rail`) or
  "Equestrian rail" (`road-corridor-equestrian-rail`); the fence is
  `IfcRailing` FENCE typed "Path fence" (`road-corridor-path-fence`,
  USERDEFINED FENCE on IFC4). Each carries `BIMForge_Guardrail` with
  `RailHeight` and its stations, and `Length = EndStation - StartStation`.
  An own stretch has its own `IfcAlignment` (`<road> path <n>`), and its
  `Cut path <n> ...` / `Fill path <n> ...` are not in the road's mass haul,
  which is by road station. `outputs.walls` gains a `location` column
  (`outer`, `strip`, `own <n>`) and strip walls the kinds `wall-road` and
  `wall-path`; `outputs.structures` gains `carries` (`road` or `path`) and
  `location` (as the walls table's), the last two columns. The road-corridor
  example gains a path on the right; its GlobalIds were
  re-recorded.

### Changed

- **The examples declare their IFC4X3 facility, by what they serve.** Each
  shipped example sets `project.facility` and, where its elements need
  parts, `spatial_parts:`, so its IFC4X3 file is Site > facility > parts in
  place of Site > Building > Storey: the bridge is an IfcBridge GIRDER
  (Superstructure; Substructure > Abutment 1, Bent 2, Abutment 3); the box
  culvert and the culvert wingwall an IfcBridge CULVERT (each wingwall an
  ABUTMENT part); the B3 walls, the D90 and pipe headwalls and the 732SW
  barrier an IfcRoad with a ROADSIDE part (UsageType LATERAL); the
  deck-mounted 842 barrier and the tubular handrail an IfcBridge with a
  SURFACESTRUCTURE part; the demo box a generic IfcFacility. Each facility
  is named for its structure ("B3 Retaining Wall", "Box Culvert"), not the
  family id. The road corridor is unchanged; an example's IFC4 file keeps
  the building tree (the facility is IFC4X3-only). No element's GlobalId
  changes. The examples' IfcBuilding and IfcBuildingStorey are
  gone, and in the bridge, the box culvert, the culvert wingwall and the
  demo box, whose new tree has a different number of spatial entities, the
  file-order ids of the site, the relationships and the quantity and
  property sets renumber; `example_globalids.json` is re-recorded for every
  example but the road corridor.
- **The ground is contained in the IfcSite.** IFC 4.3 lists IfcSite as
  IfcGeographicElement's spatial container (a storey belongs to a building).
  The existing ground (IfcGeographicElement TERRAIN, from a `terrain:` block
  or the road corridor's ground) was contained where the structure's other
  elements are: the storey, or the IfcRoad for the road corridor. It is now
  contained in the IfcSite on every tree and schema, and stays there when
  federated; a cut still voids it. The road corridor's
  IfcRelContainedInSpatialStructure that held only the ground now relates
  the site; its GlobalId is unchanged. `federate`'s storey path (an IFC4
  source, or a 4X3 one with a building tree) now moves every product a
  source contains in its IfcSite to the target site, where it put it in the
  source's storey; a site-contained product belongs to the site. A
  building/storey source whose only site product is its ground is still
  federated by the storey path.
- The road corridor's `ground: {source: 3dep, cache, spacing_m, margin_ft,
  vshift_m}` is now read as `terrain:` plus `ground: {source: terrain}`,
  with a build-log note; the old and the new form give the same IFC. It
  takes its shift from `project.vertical_datum` when it gives no
  `vshift_m`: an NGVD29 project now gets the NCAT shift where it got 0, and
  a spec with no `vshift_m` and no or an unrecognised
  `project.vertical_datum` now fails, "has no rule; give terrain.vshift_m",
  where it built with a shift of 0. An old-form corridor whose footprint has
  changed since its fetch now fails, naming the cache, where it built. Its
  IFC differs from 0.1.132's in the provenance: a rebuild now records
  `VerticalShiftSource` and the work-unit fields, so the first rebuild after
  upgrading makes one work-unit lookup.
- A DEM cache made by 0.1.132 has no record of its area and is checked only
  by its size: a footprint shifted by the same size is not caught. `est-bim
  terrain SPEC --refresh` fetches it again and writes the record.
- `est-bim terrain --refresh` (or `refresh=True`) fetches every cache again:
  the DEM, the NCAT shift (whose cache for another base point now fails) and
  the work-unit vintage, which is no longer cached when the index does not
  answer. On lidar it re-bins the LAZ tiles on disk and downloads only the
  missing ones; a cached lidar grid that covers the footprint is used as it
  is.

### Fixed

- **Four families are built in the model frame: `standard-plan` (the B3
  wall), `culvert-headwall` (D90), `approach-slab` and `headwall-926`.** The
  model is z = elevation - `project.base`'s elevation, x east and y north,
  local to the base (`ProjectContext.local`), as the bridge and the road
  corridor build it. `standard-plan` put its footing-bottom and top-of-wall
  elevations into the model as they were, and its plan points as (northing,
  easting): a wall on a N 0 E line ran east, mirrored about the 45 degree
  diagonal (#156). `culvert-headwall` lifted the structure to `fl_elev_ft`
  without taking off the base elevation. `approach-slab` put its slab at
  `soffit_elev_ft` as it was and its corners as (northing, easting) survey
  coordinates. `headwall-926` put `el_top_hw` and `el_invert` (and the
  footing, cutoff and pipe opening derived from them) in as they were, and
  set its trash rack at z 0 where the bars are measured from the top of
  footing, so the rack sat below the structure instead of over the pipe. A
  spec whose `project.base` has a nonzero elevation, and any B3 alignment,
  now builds in the right place: each such structure sat its base elevation
  too high (100 ft in the shipped B3 and D90 examples), and a B3 wall ran
  mirrored, in the IFC, the DXF, the KML and against a `terrain:` ground.
  These parameters are true elevations: a spec that gave them relative to
  the base, to make up for the bug, must add the base elevation back. A B3
  or approach-slab alignment's `pob` is survey (State Plane) coordinates,
  as the bridge's is: one given in the local frame of a project with a
  State Plane base (the B3 examples' `{northing: 0, easting: 0}`) is now
  refused once by the family, naming the base point's northing and
  easting, where it would have put the structure at the zone's origin. The
  two B3 examples give the base point's real coordinates; their walls stay
  at the origin. `ops.wingwall_section` takes the project's `ctx=` for the
  same frame; without one it keeps the alignment's survey frame, as before.

- `est-bim add-alignments` (`bim.add_alignment.add_alignments`) crashed on
  a profile with two PVIs (no vertical curve): it is written as one
  gradient.

- **An element is stationed on the alignment it lies along.** With a short
  second alignment (an own path stretch's), an element along its extension
  went to it - `locate_many` clamps a point past an end and keeps only its
  square offset - and was stationed at its end station (`0+00.00` to
  `0+00.01`): the path, tread, fence, rails and road fill beside the road
  before the hand-over and after the rejoin. The linear reference (the
  build's and `est-bim stations`) now ranks the alignments by true plan
  distance (past an end, the distance to it), and an element mostly past
  the nearest one's end goes to an alignment it lies along only if that is
  within twice the nearest distance, or the nearest plus the element's own
  plan extent. So an element just past a short alignment's end - an
  approach slab or a wingwall past a bridge's - stays on it, stationed at
  its end, rather than going to a crossing road it lies along farther off.

- **`station()` rounds before it splits,** so 1299.999999 ft is `13+00.00`,
  not `12+100.00`. A negative station prints its sign in front of the
  rounded value: -50 ft is `-0+50.00` (it was `-1+50.00`, the hundreds
  floored), and -0.001 ft is `0+00.00` (it was `-1+100.00`).

- **Road-corridor earthwork follows the leaning section rays.** A corridor
  section stands square to the road's 3D tangent, so a point v up sits
  v sin(grade angle) back along the line; earthwork columns stood
  vertically over plan triangles folded over at short bays on a grade (a
  wall's 1 ft lead-in, a path's 1 ft end transition), leaving the body not
  closed and the volume over-counted (54 % off the post gate for a fill wall
  on 7 %). Columns are now triangulated in station and offset and run along
  each corner's section ray to the ground. Earthwork volumes move: +0.09 % on
  the V1.1 example (now the test fixture; 1,008,083.5 to 1,009,008.4 cf),
  +0.03 % on V1, with the mass haul. The earthwork's plan
  rings come from its ground corners, for cut as well as fill, and MaxDepth /
  MeanDepth shift slightly (V1.1's last fill band: MaxDepth 22.6011 to
  22.5600 ft).

## 0.1.132 — 2026-11-22

The road corridor (P.6): pavement courses, cut and fill to daylight and mass haul (#118), then slope rules, automatic walls, guardrail and dimensions with arithmetic formulas (#122). `model-elements` now sends each element's measurement checks and, with `--checked-takeoff`, the takeoff's sum (#121), closing M.6's check.

**For BidSheet.ai:** a `model-elements` element may carry `checks` (a list, each with `what`, `unit`, `sheet_value`, `model_value`, `value_now`, `tolerance`, `result`, `standing`, `value_source`, `sheet`, `revision`, `day`, `by`, `model_origin`; a key with no value is left out) and the call may carry `takeoff_check`; both are left out when empty. Only `standing` `agrees` is a check that still holds.

**For ProjectCommand and BidSheet.ai:** quantity `Formula`s are now
arithmetic (`+ - * /`, numbers, parentheses) and may name the element's
`BIMForge_Dimensions` properties, so a reader that recomputes formulas must
evaluate the wider grammar and look names up in the quantity's own set first,
then in the element's dimensions; it should also cap a formula's length
(1,000 characters) and refuse a result that is not finite. Road-corridor
elements carry `StartStation` / `EndStation` dimensions (lengths, with
`StartStationText` / `EndStationText` labels); `BIMForge_LinearReference`
keeps its own `StationStart` / `StationEnd`. A corridor `Offset` is the
centroid's, left positive, as the linear reference's offsets are.

### Added

- **Road corridor V1.1: slope rules, walls, guardrail, dimensions (P.6).**
  Held to Caltrans practice (HDM 08/08/2025, TSSM April 2025, 2025 Standard
  Plans A77N2 and A77N3):
  - a fill rule that switches to a steeper slope above a fill height
    (`fill.steep`, e.g. 4:1, then 2:1 above 10 ft); a cut that runs through
    the soil, then a bench and a rock face below a depth that may vary by
    station (`cut.rock`, e.g. 2:1, then 0.5:1); an optional footprint line
    per side (`footprint_ft`);
  - `walls: auto` (the only value `walls:` takes) places a wall wherever a slope finds no daylight or runs
    past the footprint: a fill wall at the hinge carrying a barrier, a cut
    wall beside a shoulder widened to 10 ft; a fill wall taller than
    `max_wall_height_ft` becomes a structure candidate (a short bridge or a
    culvert). `outputs.walls` and `outputs.structures` list them;
  - guardrail (MGS) on every 2:1 fill and at both ends of each structure gap,
    by the TSSM length of need for each direction of travel, in whole 12.5 ft
    elements with a 150 ft minimum, joined where runs are 200 ft or less
    apart, ending in terminals, Type AGT transitions at bridges and walls, or
    SFT-M anchors; the 10:1 widening behind the rail runs its whole length.
    Each run is an `IfcRailing` typed GUARDRAIL with its length, posts and
    end treatments; `outputs.guardrail` lists them and flags a run under
    150 ft or cut short by the alignment's end;
  - courses, cut, fill and guardrail carry `BIMForge_Dimensions` from new
    family-dictionary classes. Every element's `Length` has the Formula
    `EndStation - StartStation`. A course's declared volume is now exact
    (its section times the path its centroid travels, along plan and grade),
    and `Volume = PathLength * Width * Thickness` (or the trapezoid through a
    taper) is written wherever it holds within the formula check's tolerance.

  The shipped example uses them all and adds a `RAIL-MGS` pay code (no item
  number); its GlobalIds were re-recorded. Other examples are unchanged.
- **The `road-corridor` family (P.6).** A road from an alignment, a
  profile, a typical section and the ground:
  - pavement courses are `IfcCourse` elements typed by `IfcCourseType`,
    written as `IfcSectionedSolidHorizontal` along the alignment on IFC4X3
    (a closed mesh on IFC4), under `IfcRoad` > ROADSEGMENT > CARRIAGEWAY /
    SHOULDER / CENTRALRESERVE;
  - cut and fill run to daylight, with an optional ditch, as
    `IfcEarthworksCut` and `IfcEarthworksFill`, one of each per station
    band; on IFC4X3 every cut voids the TERRAIN element;
  - superelevation, width transitions, and gaps for bridges and walls;
  - a mass-haul table, in a `BIMForge_MassHaul` property set on each band's
    earthwork and as a CSV (`outputs.masshaul`, in CY), with shrink and
    swell; the set's `StartStation` / `EndStation` are `IfcLengthMeasure`
    and `CumulativeVolume` an `IfcVolumeMeasure`, in the file's metres as
    `BIMForge_LinearReference` writes stations, with `StartStationText` /
    `EndStationText` ("14+00.00");
  - ground is a plane (tests and CI, which write a TERRAIN surface too) or
    3DEP over the corridor's footprint, cached.

  Each course's volume is checked against an independent average-end-area
  figure, within 0.5%. The shipped example `road-corridor.spec.yaml` joins
  the conformance set and the buildingSMART rules job.

- **`Element.standard_qto`: a class's standard quantity set**
  (`Qto_CourseBaseQuantities`, `Qto_EarthworksCutBaseQuantities`, ...),
  written beside `Qto_BaseQuantities` and only on the class it belongs to
  (M.17's first step). Where a name is in both, takeoff keeps reading
  `Qto_BaseQuantities`, so no takeoff number changes.

- **`model-elements` sends each element's measurement checks (M.6, M.5).**
  An element with a check (ProjectCommand's or `est-bim check`'s) carries
  `checks`: what was measured (`<set>.<name>`), the sheet value, the model
  value it was checked at and the file's value now, in FT (the project's
  foot), SF or CY, the tolerance, the result as recorded, the sheet,
  revision, day, who and the model it was checked on, and its `standing`
  as ProjectCommand reads it: the result, or `lapsed` when the file's
  value has moved past the tolerance since (a rebuild that changed it), or
  `gone` when the element no longer has what was checked.
  `--checked-takeoff takeoff.json` also sends that takeoff's sum checked
  against the model, as the call-level `takeoff_check`. Additive: BidSheet.ai
  ignores both until it stores them.

### Changed

- **Quantity Formulas are arithmetic.** A `Formula` may use names, numbers,
  `+ - * /` and parentheses (parsed, never evaluated as code), over the
  quantity's own set and then the element's `BIMForge_Dimensions` numbers,
  on `Qto_BaseQuantities` and on standard sets alike. A formula longer than
  1,000 characters, one that cannot be read, or one whose result is not
  finite fails only its own quantity. `BIMForge_Dimensions` may hold text
  (`IfcLabel`, not sent as a parameter) and optional properties.

### Fixed

- **3DEP terrain on a feet CRS.** The terrain module sent the bounding box
  and grid spacing to 3DEP in the CRS's own unit but scaled plan and height
  by one factor, so it only worked on a metric CRS. `grid_to_mesh` and
  `attach_terrain` take an optional `plan_scale`; existing callers are
  unchanged.

- **An uncarved terrain is declared a surface,** so the solid-body check no
  longer reports its rim as open edges.

- **The terrain's mesh spacing names its unit.** `Pset_BimforgeTerrain`
  gains `MeshSpacingUnit` (the CRS's: `ftUS`, `ft` or `m`), and the build
  log gives the spacing in it, not always "m".

- **A facility on an alignment is positioned on it.** `IfcRelPositions`
  now lists the `IfcRoad` (or other facility) as well as its elements.


## 0.1.131 — 2026-11-22

The check is recorded (M.5): every takeoff carries its sum checked against the model (#116), and `est-bim check` records a measurement made in Bonsai in the model, in ProjectCommand's shape (#117). A measurement check now comes through a rebuild whole.

**For ProjectCommand:** a check written by `est-bim check` is the shape your `check.rs` writes, stamped with the application it was made in (`--app`, default Bonsai); recording one again replaces yours under its GlobalIds. A rebuild now carries the `Checked` IfcResourceApprovalRelationship, so a check reads back whole after `carry_forward`.

**For estimating_tools and BidSheet.ai:** the takeoff JSON gains a top-level `check`; `CanonicalTakeoff.from_json` ignores it. Rows are unchanged.

### Added

- **Every takeoff records its sum, checked against the model (M.5).**
  `est-bim takeoff` writes a top-level `check` into the takeoff JSON
  (CanonicalTakeoff readers ignore it): the model's `build_id`, each row's
  quantity beside its elements' sum (`basis` "sum", or "stated" for a lump
  sum or `count_as` row), and the result. It fails when a row does not add
  up to its elements, an element is in a row twice, or a classified element
  with quantities is in no row; each failure is a review line.
  `est-bim takeoff-check --takeoff t.json --ifc model.ifc` re-checks a
  takeoff written earlier against a rebuilt model, by GlobalId: an element
  whose value moved or that is gone fails the rows it backs, and the
  command exits 1.
- **`est-bim check` records a measurement made in Bonsai in the model
  (M.5),** in the shape ProjectCommand writes and reads (its `check.rs`):
  an IfcObjective of `SheetValue`, `ModelValue` and `Tolerance` metrics
  naming what was measured by set and name, an IfcApproval with Level
  `measurement` and Status `agrees` or `differs`, and the sheet as
  IfcDocumentInformation, stamped with the application the check was made
  in so a rebuild carries it. `--what` is a quantity
  (`Qto_BaseQuantities.GrossVolume`) or a property
  (`BIMForge_Dimensions.DesignHeight`); values are given in `--unit` (a
  foot is the project's foot) and written in the file's units; without
  `--measured` the file's own value is checked. Recording the same thing
  again replaces the check under its ids, whoever recorded it. `--list`
  lists every check a model carries.

### Fixed

- **A measurement check carried through a rebuild keeps its link (M.5).**
  `carry_forward` dropped the IfcResourceApprovalRelationship that ties
  ProjectCommand's check approval to its objective (the sheet value, model
  value and tolerance), since nothing references it. It is now copied when
  both ends come across, so a carried check reads whole and a reader can
  call it lapsed.

## 0.1.130 — 2026-11-21

What the model says about each element now goes to BidSheet.ai with its quantities (M.6, #114), and buildingSMART's alignment checks run in CI (C.12, #113). No file BIMForge writes changes.

**For BidSheet.ai:** `upsert_modelled_elements` payloads from `est-bim model-elements` gain optional keys: per element `family_class`, `class_uri`, `type_name`, `standard_plan`, `parameters` and `linear_reference`, per quantity `formula`, and per call `model` (keyed on `build_id`). All are additive; they are ignored until BidSheet.ai stores them (its rows 5.16 to 5.19).

### Added

- **buildingSMART's alignment checks run in CI (C.12).**
  `gate.alignment_issues` holds a file to the checks buildingSMART's IFC4.3
  sample models pass:
  - every alignment layout ends with a zero-length segment;
  - every IfcAlignment is aggregated to the IfcProject;
  - every distance along a curve is an IfcLengthMeasure.

  The conformance suite runs it on every file it writes, beside the schema
  check, and the `add-alignments` tests run it on what that command writes.
  The examples' alignment already passed; nothing written changes.
- **`est-bim model-elements` sends what the model says about each element
  (M.6).** Beside its quantities, an entry now carries, when the file has
  them: `family_class` and `class_uri` (the dictionary class, M.1),
  `type_name`, `standard_plan`, `parameters` (`BIMForge_Dimensions`, M.2,
  {Code: {value, unit}}, lengths in FT of the project's foot, ratios as
  RATIO) and `linear_reference` (alignment, stations and offsets in FT); a
  quantity carries its `formula` (M.3). The call carries `model`, the
  file's identity (`build_id`, `bimforge_version`, `ifc_schema`, `source`).
  Every key is optional and BidSheet.ai ignores keys it does not store, so
  old and new payloads are both valid; BidSheet.ai storing them is its own
  change (its rows 5.16 to 5.19). Named `parameters`, not `dimensions`,
  which a BidSheet.ai takeoff element already uses for "measured from
  dimensions". A parameter, station or offset that is not finite in feet
  (a broken export) is left out with a warning, so the payload stays valid
  JSON.

## 0.1.129 — 2026-11-20

The B3 wall's sizing dimensions (M.2, #109) and how each of its volumes was derived, checked on the written file (M.3, #110). With M.1 in 0.1.128, the B3 wall's part of Stage 1 is done.

**For ProjectCommand and BidSheet.ai:** each B3 stem and footing slice now carries a `BIMForge_Dimensions` property set (`DesignHeight`, `StemThickness`, `StemBaseThickness`, `Batter`, `ToeWidth`, `HeelWidth`, as its class declares), whose names are the family dictionary's Codes and stable; and its `GrossVolume` has `Formula = "Length * Width * Height"` over its own quantity set. No GlobalId moves.

### Added

- **The B3 wall's sizing dimensions are written on each slice (M.2).** A
  property set `BIMForge_Dimensions` whose properties and measures come from
  the family dictionary, so "design height" is one property on every job:
  every slice has `DesignHeight`; a stem has `StemThickness` (and, battered,
  `StemBaseThickness` and `Batter`, a ratio); a footing has `ToeWidth` and
  `HeelWidth`. Lengths are IfcLengthMeasure in the project unit. What is a
  quantity (length, width, height, volume) stays in the quantity set. A
  class declares its dimensions and the build fails on an element missing
  one or carrying an undeclared one (`Element.dimensions`,
  `family_dictionary.dimensions`). Written after the GlobalId sweep, keyed,
  so no GlobalId moves.
- **A quantity says how it was derived (M.3).** A family declares how an
  element's volume was found (`Element.volume_formula`), and its
  `GrossVolume` is written with that `Formula` over names in the same
  quantity set: `box` is `Length * Width * Height`, `section` is
  `CrossSectionArea * Length` (the section area is then written as
  `CrossSectionArea`), and `solid` writes none. Every B3 stem and footing
  slice is a box. A new post-build check recomputes every formula from the
  written file and fails the build, deleting the outputs, when one is more
  than 1e-6 (relative) off its quantity or names a quantity the set does
  not have (`gate.FORMULA_TOLERANCE`, `gate.formula_value`); a formula over a
  quantity the element will not have is refused at build time, naming it.
  Elements of the other families carry no formula until their family
  declares one. No GlobalId moves.

## 0.1.128 — 2026-11-18

The retaining wall typed from the dictionary (X.4, X.6, #105), every typed element's family class (M.1, #106), material layer sets on the constant-thickness B3 stems (X.6, #108), and a fix to `federate(merge_facilities=True)`, which re-keyed a folded facility on 0.1.127.

**For anyone who federated on 0.1.127 with `merge_facilities`:** rebuild on 0.1.128. A facility and its parts whose GlobalIds moved get their 0.1.126 GlobalIds back.

**For ProjectCommand and BidSheet.ai:** typed elements now carry a second IfcClassificationReference, to their family class, under an IfcClassification named `bimforge families`. It is not a pay code: bimforge's pay readers skip it, and so should any reader that keys pay items on element classifications.

### Added

- **Every element of a typed family references its dictionary class
  (M.1).** An IfcClassificationReference with the class's Code as
  Identification ("retaining-wall-b3-type-1"), its Name, and its bSDD URI
  as Location, under one IfcClassification `bimforge families` (Source
  `bimforge`, Edition the dictionary version, the dictionary URI as its
  Location/Specification): the B3 walls and footings, the barrier runs and
  bodies, the B11-51 handrailing and its parts, the D90 guardrail, and
  every sized reinforcing bar. A reader gets the class without matching a
  type name's prefix: `ifc_takeoff.family_class_of(element)`. Written after
  the GlobalId sweep, the relationship keyed by its reference, so no
  GlobalId moves.

- **The B3 retaining wall is typed (X.6).** Every stem slice is an
  IfcWall/RETAININGWALL of an IfcWallType named for its wall type
  ("Retaining wall Type 1"), every footing slice an IfcFooting/STRIP_FOOTING
  of an IfcFootingType ("Retaining wall Type 1 footing"), and both carry the
  B3 sheet they are built to as `Pset_WallCommon.Reference` /
  `Pset_FootingCommon.Reference` (B3-1A, B3-3A, B3-4A, B3-7A). The family
  dictionary has a class for each of the five wall types and its footing.
  A reader groups a run's slices by type instead of by name.
  No GlobalId moves: the types and sets are written after the sweep that
  numbers the file's other roots, each keyed (`Element.typed_late`,
  docs/globalid-contract.md), as the bar types are.

- **The constant-thickness B3 stems carry a material layer set (X.6).**
  Types 1A, 6A and 6B, both stem faces vertical, are written as IFC's "wall
  with material layer set usage": the wall type has a one-layer
  IfcMaterialLayerSet of its concrete at the stem thickness, each slice an
  IfcMaterialLayerSetUsage of it (AXIS2) and an 'Axis' polyline, and the
  slice is placed in its own frame along that axis (where it sits is
  unchanged, to the vertex). The battered stems (Types 1 and 5) and every
  footing keep a plain IfcMaterial: IFC writes a battered or L-shaped
  retaining wall without a layer set, and has no tapered wall layer
  (IfcMaterialLayerWithOffsets offsets a layer's edges, not its thickness;
  the tapering usage is for beams and columns). IfcFooting has no layer
  set concept, and a Type 1 footing's thickness changes with its design H.
  `Element.layer_thickness_ft` asks for it. New example
  `caltrans-b3-wall-types`: one wall of every type on a skewed tangent, so
  conformance and buildingSMART's rules see every wall class.

### Changed

- **Pay readers skip the family class.** `classifications_of` (the
  takeoff, `estimate5d`, `model-elements`, the takeoff workbook, the web
  contract, the 4D schedule) and the GIS export's cost code leave out
  references under `bimforge families`. The takeoff IDS applies its
  classified-element rules to every system but that one.

- **Families read their names from the dictionary (X.4).** The type names
  and standard-plan references of the barriers, the B11-51 handrailing and
  the D90 pipe guardrail come from `bimforge-families.bsdd.json` through
  `bimforge.author.family_dictionary`, not from literals in each family.
  What is written is unchanged. `BarrierTemplate.standard_plan` is gone: the
  plan is the dictionary class's, by `family_id`.

### Fixed

- **Folding one facility from several sources keeps the first source's.**
  `federate(merge_facilities=True)` kept whichever facility came first among
  the site's children, an order that follows entity numbers, so a source
  that wrote fewer entities (0.1.127's mesh weld) could hand the fold to a
  later source and give the facility and its parts new GlobalIds. It now
  keeps the first source's, as documented; files federated on 0.1.126 get
  their GlobalIds back.

## 0.1.127 — 2026-11-18

Conformance as a standing gate on IFC4 too (C.7, #101), the inventory of what each command writes (C.9, #102), the model's identity (M.6, #103), mesh conformance (GEM001, GEM111) and fast output links (#64).

**For ProjectCommand and BidSheet.ai:** this is the first release that writes `BIMForge_Model.BuildId` on the IfcProject. Models built earlier have no set. The estimating plugin's floor need not move.

### Added

- **The model names itself (M.6).** Every file `est-bim build`, `dxf2bim`
  and `federate` write carries `BIMForge_Model` on its IfcProject:
  `BuildId` (sha256 over the canonical source, the bimforge version and the
  schema), `BimforgeVersion`, `Schema` and `Source`. The source is what the
  build reads, parsed: the spec and the files it names, without its output
  paths; dxf2bim's layer map and the features read from the DXF; a
  federation's sources' BuildIds. So the same source gets the same id on any
  machine and after any rebuild, and the embedders leave it alone. A model
  emitted with no source named is identified by the file itself
  (`bimforge.bim.model_identity`).
- **An inventory of what each command writes (C.9).** `docs/ifc-inventory.md`
  lists the entity types, property sets and quantity sets (with their
  properties and the classes they apply to) that `build`, `dxf2bim`,
  `schedule`, `cost5d`, `estimate-model`, a carried rebuild and `federate`
  write, on IFC4X3 and IFC4, generated from the conformance suite's files by
  `scripts/ifc_inventory.py`. CI fails when a writer starts writing something
  the inventory does not hold.
- **Conformance on IFC4 too, and on a carried-forward rebuild (C.7).** The
  conformance suite builds every example on IFC4 as well as IFC4X3, runs the
  4D, cost, estimate, dxf2bim and federate writers on both, and checks a
  schedule rebuild with a downstream update carried onto it. All pass the
  schema's rules, and buildingSMART's rules find nothing beyond the three
  listed kinds.

### Changed

- **A downstream tool may rewrite what it added itself.** The returned-files
  contract (`docs/globalid-contract.md`) keeps "never modifies an entity of
  ours" and now lets the tool replace or remove its own additions: one
  update instead of a pile, a kept update retyped BASELINE, approvals changed
  or withdrawn. `carry_forward` already carried these unchanged; tests now
  pin a MODIFIED update and a kept BASELINE beside the current one.

### Fixed

- **An open mesh is a surface, and a mesh's near-duplicate corners are one
  (#103).** A `mesh` that is not closed (terrain, a measured surface) was
  written as a closed faceted brep, its rim edges each on one face
  (buildingSMART's GEM001); it is now an IfcTriangulatedFaceSet with
  `Closed=False`. A boolean's corners microns apart were written as two
  points one loop holds (GEM111, under the context's 1e-5 m precision); they
  are welded, and the slivers and flattened fins that leaves are dropped, so
  a closed mesh stays closed.

- **Linking a task to many elements is fast again** (follow-up to #60). The output
  links are written once per element by `schedule4d.link_outputs`, not once per
  task-element pair through `sequence.assign_product`, which looked through the
  task's assignments on every call. One task on 4,000 elements took 33 s after #60
  (3.4 s before it) and now takes 0.2 s. The relationships written are the same.

## 0.1.126 — 2026-11-17

IFC compliance audit Phase 2 (roadmap C.5): relationship semantics; and buildingSMART's normative rules in CI (#94).

**For the estimating plugin:** raise the floor to `bimforge>=0.1.126`. An earlier bimforge reads a 0.1.126 cost5d file's task `labor_hours` as null, since it looks for crews only through IfcRelAssignsToResource; per-code hours and estimate-model hours are unaffected.

### Added

- **The CI checks buildingSMART's normative rules (#94).** `validate`, the build
  gate and a new conformance suite check the schema's WHERE and global rules
  on every kind of file bimforge writes (`est-bim validate --no-rules`
  keeps the attribute-only check). A `bsi-rules` CI job runs buildingSMART's
  ifc-gherkin-rules, at a pinned commit, on the same files and fails on any
  finding that `scripts/bsi_baseline.yaml` does not list with its reason.
  Three kinds are listed: QTY001 (the generic Qto set, C.6), ALS016 (plan-rounded
  arc lengths, a warning) and GRF005, where the rule inverts the map
  conversion's Scale.
- `bimforge.bim.materials.governing_material(element)`: the IfcMaterial that governs an element or its type, through an IfcMaterialLayerSetUsage or IfcMaterialProfileSetUsage, a layer, profile or constituent set (its first member) or a list. The developed views' cut layers use it, so they keep naming the material once X.5 and X.6 write sets.
- `schedule_read.crews_of(task)`: the resources assigned to a task, by either relationship below.

### Changed

- **Crews are assigned to tasks with IfcRelAssignsToProcess**, the task relating, in `cost5d` and `estimate-model`; it was IfcRelAssignsToResource (the crew relating). `read_costs` reads both, so earlier files read the same hours. A tool that copies a task's process assignments (ProjectCommand's schedule update) now carries the crew along. A re-embed removes the old crews' assignments with them (ifcopenshell's `remove_resource` leaves process assignments behind). The 4D readers (`task_elements`, element start dates, appear and vanish spans) skip resources among a task's process inputs.
- `read_costs` and the web contract find a work schedule's cost schedule by type and link: a BUDGET or ESTIMATE schedule declared to the project whose cost items control its tasks, whatever it is named. The name "<ws> cost" and the estimate-model marker remain the fallbacks. The error for none or several now says which.
- The web contract reads bid items (`BidSheet_EstimateItem`) only from ESTIMATE cost schedules.

### Fixed

- **A typed occurrence's PredefinedType is unset, not NOTDEFINED.** 0.1.125
  wrote NOTDEFINED on an occurrence whose type carries the predefined type.
  IFC's CorrectPredefinedType has it unset ("e.g. because a type is
  associated"), and buildingSMART's OJT001 refuses NOTDEFINED there. A
  reader still resolves it through the type
  (`ifcopenshell.util.element.get_predefined_type`).
- **A crest vertical curve's radius is negative.** IFC4.3 signs
  `IfcAlignmentVerticalSegment.RadiusOfCurvature` (positive turns
  counter-clockwise, so a sag; negative clockwise, so a crest), and
  buildingSMART's ALB012 checks it as HorizontalLength / (EndGradient −
  StartGradient). The alignment writer wrote every radius positive.
- **`federate` leaves nothing stranded on the storey path.** Each source's own
  site/building/storey placements, and each merged context's
  WorldCoordinateSystem and TrueNorth, were left in the file referenced by
  nothing (buildingSMART IFC106). Only the facility path cleaned up placements.
- **The sample layer map's wall is `SOLIDWALL`.** `STANDARD` is deprecated in
  IFC4.3 (buildingSMART IFC102).

## 0.1.125 — 2026-11-16

IFC compliance audit Phase 1 (roadmap C.4): additive compliance.

### Added

- The project calendar ("<schedule> calendar") controls the root tasks through IfcRelAssignsToControl, with a stable GlobalId; a root on a named calendar keeps only that one.
- P6 XER actual dates (`act_start_date` / `act_end_date`) are carried as `actual_start` / `actual_finish` and written to IfcTaskTime ActualStart / ActualFinish; `schedule-read` returns them.
- **Units:** emitted and dxf2bim IFCs declare MASSUNIT kilogram and PLANEANGLEUNIT radian. cost5d's StandardWork hours are declared as hours (a project TIMEUNIT, or the quantity's own Unit in a file that keeps its own). The currency every cost writer declares is configurable (`--currency` on cost5d, estimate5d and estimate-model; default the file's, else USD), and a conflicting currency is refused.
- IfcProjectedCRS.VerticalDatum comes from a compound EPSG CRS when the spec gives none.
- `estimate5d --submitted-on YYYY-MM-DD` writes the TENDER's SubmittedOn. BUDGET and ESTIMATE cost schedules carry Status PLANNED, as TENDER already did.
- **Element typing:** family elements carry IFC PredefinedTypes: PIERCAP and PIERSTEM bents, RETAININGWALL retaining walls and wingwalls, APPROACH_SLAB, STRIP_FOOTING and PAD_FOOTING footings, MAIN and LIGATURE bars by mark. Values IFC4 lacks are written USERDEFINED with the value as ObjectType.
- Sized bars are typed to one IfcReinforcingBarType per size ("Reinforcing bar #5") with NominalDiameter, CrossSectionArea and BarSurface, and every IfcTypeObject is declared to the IfcProject, in a federated file too (`federate` declares the types it carries to its own project). No existing GlobalId changes; `test_example_globalids` pins every example's ids.
- IfcClassification carries Source: paycodes `source:` (new, optional) or a dxf2bim rule's `source`, else the known publisher (CSI/CSC, ASTM E1557, NBS; "Project pay codes" for the default BidSchedule). dxf2bim classification rules also accept `edition`.

### Changed

- **ObjectType only with USERDEFINED** (#77): an `object_type` with no predefined type is written PredefinedType USERDEFINED, and one beside any other predefined type is refused. A typed element's type carries USERDEFINED with the ElementType, and the occurrence is NOTDEFINED. The IFC4 downgrade writes USERDEFINED. Every family proxy names what it is (BOX_CULVERT_BARREL, GROUT_PAD, TREATED_PERMEABLE_BASE, APPURTENANCE).
- Task ScheduleStart is written at 08:00 and ScheduleFinish at 17:00 instead of midnight, so a one-day task is a working day long; a single-date milestone has zero length. Dates and durations read back unchanged.
- `est-bim estimate-model` writes its tasks with PredefinedType CONSTRUCTION instead of NOTDEFINED.
- `federate` also refuses sources whose MapConversion or CRS differ from each other (including a georeferenced source beside an ungeoreferenced one, or a different OrthogonalHeight), naming both; `georef_check=False` turns this off with the per-source check below.
- `add_declared_cost_schedule` takes `submitted_on` beside 0.1.124's `update_date`; UpdateDate is `update_date`, else `submitted_on`, else unset.
- `add-alignments` aggregates the IfcAlignment to the IfcProject and references it into the IfcSite (IFC4.3 CT 4.1.4.1.1), as emit_ifc and federate do; it was aggregated under the site.
- The IFC4 golden digests are re-recorded under ifcopenshell 0.9.0.post1, so they run in CI again instead of skipping.

### Fixed

- **A georeference base in the wrong unit for its CRS is refused.** #58 checks
  `IfcMapConversion.Scale` against the CRS unit, but metre Eastings/Northings
  under a US-survey-feet zone keep Scale right and still put the model ~1,480 km
  off the coast. `emit_ifc` and `dxf2bim` now refuse a base that falls outside
  the CRS's area of use but inside it in another unit, and say which unit the
  numbers fit (`cad.geo.check_base_in_crs`). A base outside the zone in every
  unit, such as a local test base, only warns; (0, 0) is skipped.
- **`federate` refuses a source on another georeference.** The federated file
  takes its map conversion from the ctx alone, so a source written on another
  CRS, base, Scale or rotation was placed wrong with no error. Pass
  `georef_check=False` when that is deliberate.

## 0.1.124 — 2026-11-15

### Fixed

- A cost schedule's UpdateDate is no longer the clock. ifcopenshell stamps it
  with the current time, so `est-bim cost5d`, `estimate5d` and `estimate-model`
  wrote a different file on every run of the same source.
  `add_declared_cost_schedule` takes an `update_date` from the caller and
  otherwise leaves it unset, like the work schedule's CreationDate (#83).

## 0.1.123 — 2026-11-15

### Added

- **`bimforge.caltrans`: the Caltrans Standard Plans tables ship in the wheel.**
  The 2025 B3, D80, D84, D89 and D90 tables are package data
  (`caltrans.load_table("d89-pipe-headwall")`), so a spec names them instead of
  carrying a copy: `params.tables_pack: caltrans/2025/d89-pipe-headwall`, or a
  list of them. A spec's own `tables_file` now merges over the packaged tables,
  mapping by mapping, so it holds only the project's rows.

### Changed

- The tables moved from `data/caltrans-2025/tables/` to
  `bimforge/caltrans/tables/2025/`. `data/caltrans-2025/` keeps the sheet
  manifest. The catalog tests no longer skip on an installed wheel.

### Fixed

- `est-bim schedule --returned` copies each typed value in a select as written
  (#83). An IfcDuration lag, or an IfcLabel or other measure a property holds, has
  no instance id, and 0.1.122 cached its copies by that id, so every such value
  became the first one copied: a returned file's lags all read alike. Rebuild any
  file carried with 0.1.122.

## 0.1.122 — 2026-11-15

### Added

- **Carry a returned IFC's additions through a rebuild** (#83). `est-bim
  schedule --returned <file>` rebuilds the schedule from the source, then
  copies what another application added to the returned file onto it, with
  its GlobalIds: its own work schedule, its links to our tasks and elements,
  approvals and progress. An addition is anything whose IfcOwnerHistory
  names another application. Anything it points at of ours is re-pointed by
  GlobalId (`bimforge.bim.carry_forward`). A JSON report lists, both ways,
  what no longer lines up: additions whose target is gone, our tasks and
  elements no downstream task covers, and our entities the returned file
  changed, which are rebuilt from the source. A file from another project
  is refused. The model is in `docs/globalid-contract.md`.
- **A schedule type** (#37): the canonical schedule's `schedule_type`
  (BASELINE, PLANNED or ACTUAL), or `est-bim schedule --schedule-type`, sets
  IfcWorkSchedule.PredefinedType, and `schedule-read` reads it back.

### Changed

- `est-bim schedule` writes the IfcWorkSchedule as PLANNED, not NOTDEFINED,
  when the source names no type. Its CreationDate is the schedule's start
  date, not the time of the run, so a rebuild writes the same file.

## 0.1.121 — 2026-11-15

### Changed

- **A spec giving `project.epsg` with a zero base point is refused** (audit 0.7). E=0, N=0 georeferenced the model to the CRS's false origin with TrueNorth about 13° off. Set a real base, drop the EPSG for a local model, or set `project.allow_zero_origin: true` to keep it on purpose. The 732SW, 842 and tubular-handrail examples now use a real base point.
- **KML staging matches elements by GlobalId through `schedule_state.element_spans`** (audit 0.8). An element touched only by tasks of other types (OPERATION, LOGISTIC, …) no longer gets a TimeSpan.

### Fixed

- `federate` no longer orphans the real IfcBuildingStorey entities (WR41): it removes only the placeholder storey from the Building→storeys IfcRelAggregates instead of deleting the whole relationship (audit 0.2).
- An alignment sweep with no vertical profile runs on a flat IfcGradientCurve over the horizontal curve, so IfcSectionedSolidHorizontal passes `DirectrixIs3D` and keeps its exact geometry (audit 0.3).
- IfcAnnotation has an ObjectPlacement relative to its container, fixing `PlacementForShapeRepresentation` (audit 0.4).
- Negative task-sequence lags are written as ISO 8601 `-P1.5D` (was `P-1.5D`, which read back as 0); files with the old form still read correctly (audit 0.5).
- KML staging: elements on DEMOLITION/REMOVAL tasks stand until the removal date and disappear then (an end-only `<TimeSpan>` when nothing builds them), instead of appearing on it (audit 0.8).
- `dxf2bim` refuses IFC2X3 by name before reading the DXF, instead of crashing in `create_owner_history`; the example layer map no longer offers it (audit 0.9).

## 0.1.120 — 2026-11-15

### Added

- **Stable GlobalIds for relationships, property sets and alignments**
  (#80), so a 4D or 5D file is the same run to run, not only its tasks and
  cost items. `stable_ids.key_relationships` keys each property set by its
  owner and name, each IfcRelSequence by its two tasks, and every other
  relationship by its type and relating entity, leaving the related set out
  so adding a member keeps the id. `est-bim schedule`, `cost5d`, `estimate5d`
  and `estimate-model` run it last; a writer that adds to an embedded file
  calls it before saving. `est-bim add-alignments` keys its alignments,
  layouts, segments and referents, and the nests and Pset_Stationing around
  them. The contract is `docs/globalid-contract.md`.

## 0.1.119 — 2026-11-15

### Added

- **Stable GlobalIds for what the embedders write** (#74), so records a
  consumer attaches by GlobalId survive a rebuild or a re-embed. `est-bim
  schedule`, `cost5d`, `estimate5d` and `estimate-model` key their work
  schedules, calendars, tasks, cost schedules, cost items and crews as
  `uuid5(<the file's IfcProject GlobalId>, <key>)`, the rule elements already
  follow (`bimforge.bim.stable_ids`). A task's `global_id` from write-back
  still wins. `dxf2bim` keys its project, spatial containers and elements
  (`element/<layer>-<DXF handle>`) from a new layer-map `project.guid_ns`, and
  warns without one. `est-bim build` keys the IfcProject explicitly, to the id
  it already had. What changes an id, and what never does, is in
  `docs/globalid-contract.md`.

### Changed

- **Re-running an embedder over a file it wrote before this release changes
  that file's schedule and cost ids once**, from random to keyed. After that
  they hold.

## 0.1.118 — 2026-11-14

### Changed

- **`est-bim estimate-model` writes ProjectCommand's ESTIMATE shape.** Each bid
  item's Identification is now its pay item id, the one the TENDER schedule
  (`est-bim estimate5d`) writes, so the two pair by Identification. Beneath it,
  one `"<item>.<cost code>"` item per cost code, and one leaf per share with a
  single ADD-composed IfcCostValue (its components are the money by kind) and
  no CostQuantities. `read_costs` keys and the dashboard's share `code` are
  unchanged; the old key rides on the bid item as `BidSheet_EstimateItem.CostKey`.
  A reader older than 0.1.118 reads the composed leaves as $0, and re-running an
  older `estimate-model` over a new file leaves orphan cost values: adopt
  0.1.118 everywhere at once.
- **Pay item ids are the bare item number** in both schedules
  (`estimate5d.pay_item_id`): "Item # 2" is written "2".
- **A TENDER rate over an undeclared unit is per one raw unit** (`estimate5d`):
  where the project declares no unit for the dimension, the UnitBasis is 1 of a
  unit the size of the raw quantity (a prefixed IfcSIUnit such as MILLI
  SQUARE_METRE, else an IfcConversionBasedUnit), not the SI base unit valued at
  that size, so a reader that divides by the basis value without converting
  units (ProjectCommand's) reads the right money.

### Added

- **Top-level indirects:** an estimate share naming no bid item is filed under
  a top-level cost item keyed by its cost code (`"<code> [indirect]"` when the
  code is also a bid item's id or key). Before, it was dropped with a warning.
- **Composite cost values are read everywhere** (`cost_categories.value_of`):
  `read_costs`, the categories and the web contract sum an ADD value's
  components.
- **`cost_code`** in `read_costs` per-task records and contract shares of
  estimate-model files.
- **The file's currency:** every cost schedule BIMForge writes declares an
  IfcMonetaryUnit (USD) in the project's units when it has none.
- An ESTIMATE schedule renamed in another tool is still found and replaced (its
  `BidSheet_EstimateModel.WorkSchedule`). `estimate-model` warns about a second
  ESTIMATE schedule in the file, bid items that share a pay item id, and any
  repeated Identification.
- **costs.json `"items"`** for bid items no element carries (mobilization):
  `est-bim estimate5d` writes each as a top-level total in the TENDER schedule (#49).

### Fixed

- **The TENDER schedule totals the bid** (#49): a code whose extension is within
  float residue of its `cost` (0.001%, at least $0.01) has its non-count rates
  scaled so its children sum to the cost exactly, and `estimate5d` refuses to
  write a schedule that does not read back at its priced total to $0.01.

## 0.1.117 — 2026-11-14

### Fixed

- **The unhosted-excavation warning names the terrain** (#59). It took the first
  IfcGeographicElement as the ground, so a model with rock slope protection listed first
  was told to void the RSP. It now considers only a TERRAIN IfcGeographicElement, and
  warns only when the model has one.
- **More material names have a Category** (#65): redwood and cedar are wood, baserock is
  stone.

## 0.1.116 — 2026-11-14

### Added

- **A backfill derived from its pit** (#59). `author.backfill.derive_backfill(model,
  pit, name, top=...)` adds one IfcEarthworksFill (BACKFILL) whose solid is the pit
  clipped at the backfill's top (a level or a surface) less every element body
  standing in it, cut with manifold3d when the model is built: a stem rising above the
  backfill takes away only its buried part. Its `volume_cf` is the solid's volume, held
  by a stated-quantity assertion. Ground and other earthwork bodies are never taken
  away; `exclude=` names more. A body that is not a closed solid, nothing left to
  backfill, or a backfill in another number of pieces than `pieces=` (default 1) is
  refused. A 4D viewer animates the one solid by volume, so no lifts are needed;
  `author.lifts` is no longer the way for 4D.
- **Groups** (#59). `StructureModel.groups` ({name: [element names]}) is written as one
  named IfcGroup each, with IfcRelAssignsToGroup; `derive_backfill(group=...)` ties a
  pit and its backfill together ("Abut 1 earthwork"). A group is an assignment, not a
  parent, so a hosted cut (whose parent is the ground it voids) can join one where it
  cannot join an IfcElementAssembly. A group naming a missing element is refused.
- **Every IfcMaterial states its IFC Category** (#65): `concrete`, `steel`, `aluminium`,
  `block`, `brick`, `stone`, `wood`, `glass`, `gypsum`, `plastic` or `earth`, so a
  viewer can give each kind of material its own surface without parsing the free-text
  Name. It comes from `Element.material_category`, else the first keyword in the
  material's name (shotcrete, mortar and concrete are concrete; pipe, rod, bar and cable
  are steel; ground, backfill, fill and excavation are earth; timber and plyform are
  wood; ...), else the element's surface; no match leaves it unset. One material has
  one Category: a clash is warned and the first element decides.
- **Palettes** (#65). A style pack's `ifc.surfaces` can be keyed by
  `material:<name>` and `category:<category>` as well as by layer and IFC class, in
  that order (name, layer, category, class), each key merging field by field over the
  built-in entry. Entries take `diffuse` and `specular_colour` (a factor or an rgb)
  alongside colour, transparency, reflectance and roughness; `texture` is reserved and
  ignored with a warning. A build spec's `style_pack:` (or `est-bim build
  --style-pack`) picks the palette for one job, over the org pack. Every category has a
  built-in look (steel and aluminium METAL, glass GLASS and see-through, concrete,
  stone, masonry, wood and earth MATT), so a material whose layer the table does not
  know now reads as what it is rather than as its IFC class's default.

### Changed

- **An excavation written unhosted while existing ground is in the model is warned**
  (#59). The hosted IfcEarthworksCut (`Element.voids` naming the ground) is the
  standard form a 4D viewer opens the ground with; the unhosted rewrite to
  IfcEarthworksElement / EXCAVATION (#364) is unchanged.

## 0.1.115 — 2026-11-14

### Fixed

- **A georeferenced IFC states the unit of its map coordinates** (#58). Neither
  `emit_ifc` nor `dxf2bim` set `IfcProjectedCRS.MapUnit`, and a CRS without one takes
  the project's length unit, the metre, so a reader that follows the schema took a
  US-survey-feet CRS's eastings and northings as metres. Both now write the CRS's
  unit from the EPSG registry, through one helper (`bim.georef.write_map_unit`): an
  `IfcConversionBasedUnit` ('US survey foot', 'foot') or the SI metre. A
  MapConversion Scale that disagrees with that unit is refused.
- **`dxf2bim` converts a drawing in another unit than its CRS through metres.** A mm
  DXF on a metre CRS passed its mm base through as metre eastings and wrote Scale
  1000, putting the model 1000x off; a drawing in the CRS's own unit (a ft DXF on a
  ftUS CRS) is unchanged.
- **`dxf2bim` names the CRS and its geodetic datum** from the EPSG registry unless the
  layer map's `georeference` block gives `crs_desc` / `geodetic_datum` /
  `vertical_datum`; `emit_ifc` falls back to the registry datum when the project spec
  gives none.

### Changed

- **Tasks link to the elements they build or take away as outputs, not inputs**
  (#60). `est-bim schedule` and `est-bim estimate-model` wrote every task-to-element
  link as `IfcRelAssignsToProcess`, which IFC, Bonsai and other 4D readers take as
  material the task consumes, so a construction task showed nothing built. They now
  write `IfcRelAssignsToProduct` (the element relating, the task related) for both
  construction tasks and DEMOLITION / DISMANTLE / REMOVAL tasks; the task's
  PredefinedType still says which. bimforge's readers read both forms, so older
  models load as before, and re-embedding a schedule replaces its old input links.
  `schedule-read`'s link `direction` is now `"output"` for these links.

## 0.1.114 — 2026-11-13

### Fixed

- **A merged face no longer opens the shell where two pieces touch edge-on** (#47).
  A body fused from separate closed pieces (formwork: a kicker flush against a stud)
  can put two pieces' faces in one plane group as two parts. The T-junction closure
  put every vertex of the group on every part's boundary, so one piece's corners split
  the other's edge where its neighbouring face did not: 3 open edges and 1 non-manifold
  edge, and the post-emit gate deleted the outputs. Each part now keeps only the
  vertices of its own triangles. As a backstop, a body whose merge would leave more
  open or non-manifold edges than its triangles had is written as its triangles.

## 0.1.113 — 2026-11-12

### Fixed

- **An alignment's zero-length closing segment faces the way the alignment ends**
  (#51). ifcopenshell 0.9 writes the terminator `IfcAlignmentHorizontalSegment` π off
  the end tangent whenever the final heading is past 90°; the geometry was right, so
  only the semantic segment disagreed. `emit_alignment.fix_terminator` (moved from
  `bim.add_alignment`, which already applied it) now runs for every authored alignment
  too.
- **`est-bim add-alignments` writes a curve that follows a curve where the traverse
  has it** (#52). ifcopenshell's PI layout misplaces a curve with no tangent before it:
  a curve split across two sheets came out as a 313° loop turning the other way, with
  the next segment starting up to 182 m away, and a reverse curve divided by zero. The
  start and end still matched, so the gate passed. The horizontal segments are now
  written straight from bimforge's traverse, as `emit_alignment` writes them, and the
  vertical is still laid out by PI. The gate also checks that every horizontal segment
  ends where the next one starts.

## 0.1.112 — 2026-11-10

### Changed

- **An IFC2X3 model is refused by name.** `est-bim takeoff`, the takeoff workbook and
  the web bundle now stop with "IFC2X3 is not supported: the takeoff reads IFC4X3, or
  IFC4 as a fallback" (`ifc_takeoff.require_supported_schema`). A classified IFC2X3
  element used to raise an AttributeError mid-read.

### Added

- **The takeoff contract as IDS.** `bimforge/bim/contract/takeoff.ids` states what
  `est-bim takeoff` needs from any IFC (ours, Revit's, Tekla's) as a buildingSMART
  IDS 1.0 document: a classified element carries a quantity to measure, each named
  quantity is stored as its own dimension, and every classification reference has a
  code. `takeoff-coverage.ids` is the advisory companion: every measured element is
  classified. Both are generated from the reader's own tables
  (`python -m bimforge.bim.takeoff_ids`) and run in any IDS checker;
  `pip install 'bimforge[ids]'` adds `ifctester`. IFC4 and IFC4X3 only.
- **A draft family dictionary** in bSDD's import format,
  `bimforge/author/dictionary/bimforge-families.bsdd.json`: the classes the typed
  families emit (Type 842 and 732SW barrier runs, B11-51 tubular handrailing and its
  parts, the D90 pipe guardrail), their IFC entities and standard-plan `Reference`,
  and the `BIMForge_LinearReference` properties. It is a local file; nothing is
  published to bSDD and nothing reads it yet.

### Fixed

- **A coplanar merge no longer writes a face whose hole touches its outer bound**
  (#42). Such a face is valid to OGC, but IFC viewers drop it (web-ifc skips it in
  `GetFlatMesh`), and the 0.1.110 clearance guard missed it because the shared vertex
  lies on the edges it is near. `facets` now writes a plane group as its triangles
  when an inner bound comes within `MIN_CLEARANCE` of the outer bound or of another
  inner bound.

## 0.1.111 — 2026-11-09

### Changed

- **`est-bim estimate5d` writes the bid as a TENDER schedule** (was ESTIMATE). It
  is named `"<name> bid"`, with Status PLANNED, and `--stage awarded` (`embed_estimate(...,
  stage="awarded")`) writes PRICEDBILLOFQUANTITIES / APPROVED. A re-run replaces a
  pre-0.1.111 `"<name> estimate"` ESTIMATE schedule. This frees ESTIMATE for the
  internal cost schedule.
- **Pay items are keyed by bid item.** A parent IfcCostItem's Identification is the
  map entry's `item_number` (the code when there is none), and every code an item
  takes off lands under that one parent. An internal schedule pairs with it by
  Identification.

### Added

- **UnitBasis on every estimate5d cost value**: an IfcMeasureWithUnit of 1 raw unit
  of the child's quantity. That is the quantity's own Unit, else the project unit, else
  EACH for a count, else the SI base unit at the raw unit's size. Item total =
  AppliedValue x quantity / UnitBasis.
- **The governing code.** A code with no `unit_price` whose `item_number` names a
  priced item has its elements assigned (IfcRelAssignsToControl) to that item at $0,
  with no CostQuantities, and is reported in `covered_by_item` rather than as
  missing a rate. A code whose item prices nothing is still `codes_without_rate`.

- **`SectionPrism(batter=, end_slopes=)`**: a section that leans its near face back
  by `batter` (a retaining wall's battered earth face, voids carried straight
  through it) and cuts its ends on vertical planes `x = xmin + k0*y`,
  `x = xmax + k1*y`. Either one measures the volume from the faces and drops the
  `exact` extrusion. **`BatteredWall(mitre_from=, mitre_to=)`** mitres an end
  section as though the wall turned that corner.
- **Mod barriers: a run's own section ring** (`concrete-barrier-842`,
  `concrete-barrier-732sw`; #26). `runs[].profile: [[x, z], ...]` replaces the
  computed section, and the run keeps the family's end blocks, rebar and
  validation, straight, `path` and `on:` alike. The 842 derives its end-block
  nose from the ring (`barrier_custom.plumb_nose`: the B11-82 Section G-G
  substitution, exact for the three standard rings). `nose_profile` (one ring, or
  `{approach: ..., departure: ...}`) gives it outright, and the 732SW, whose nose
  is not a plumbed running section, needs it. A ring that crosses itself, a nose
  that cannot pair with it by index, or a ring given together with the family's
  Mod dimension keys is refused. The 842 also takes **`chamfer_in`**, which cuts
  B11-82's top-corner chamfers on the standard ring and its nose. `template()` on
  both modules returns the family's `BarrierTemplate`, in place of the private
  `_TEMPLATE`.

### Fixed

- **A work schedule's StartTime is never the time the file was written** (#36).
  `embed_schedule` used to pass a source's missing `start_date` (a gw file without
  one, an XER without `plan_start_date`) through to ifcopenshell, which wrote
  `now()`. The schedule now starts at its earliest dated task, and
  `est-bim schedule` says so. A schedule with no date anywhere (an estimate's
  unscheduled activities) still gets today's date, since StartTime is mandatory,
  but `EmbedReport.start_from` is `"none"` and both `est-bim schedule` and
  `est-bim estimate-model` warn that the start is not real.

- **Cost schedules are declared to the IfcProject** (IfcRelDeclares; #38), via
  `cost5d.add_declared_cost_schedule` / `remove_declared_cost_schedule`, in
  estimate5d, cost5d (BUDGET) and estimate-model (ESTIMATE). A re-run drops the old
  declaration with the schedule.
- **estimate5d no longer crashes on an IFC4X3 count.** The EACH UnitBasis wrote its
  IfcCountMeasure as `1.0`, which IFC4X3 (an INTEGER there, a NUMBER in IFC4)
  refuses with `RuntimeError: Attribute not set`, so any IFC4X3 model with an
  IfcQuantityCount could not be estimated. It is now written as `1`.

- **culvert-headwall: the panel batters and the wingwalls close on it** (#24).
  The headwall panel now carries the B3-1A batter on its earth face with its creek
  face plumb, like the wings. Each wing and the panel meet on one vertical plane
  bisecting the corner, so the plumb step at the creek face and the plan overlap
  are gone. On the shipped D90 example (no batter) the two structures' panels and
  wings drop from 10.134 to 9.967 cy, the concrete the square-ended wings counted
  twice. A flared panel is now an `IfcFacetedBrep`, not an extrusion.
- **Plan-sheet vectors honour the PDF's clip paths** (#17). `extract_sheet` cuts
  each stroke to the clip active where it is drawn, so line work outside a
  viewport's clip no longer comes back from `est-bim contours` (or measure,
  regions) as phantom contours and labels that never plot. A clip is taken as its
  bounding box, which is exact for rectangular viewport clips. `est-bim contours`
  logs what the clip removed and records it as `pdf_clip: {cut, dropped}` in the
  manifest; `extract_sheet(..., honor_clip=False)` keeps the old harvest.

## 0.1.110 — 2026-11-08

### Added

- **`est-bim build --family-path DIR`** (repeatable; `registry.load_family_dirs`,
  `available(family_paths)`, `build_from_spec(..., family_paths=)`): resolve a
  spec's family from a folder of family modules, each exporting
  `FAMILIES = {name: build}`, without packaging them as entry points. The folder
  goes on `sys.path`, so a module can import its siblings. A module that fails to
  import is skipped with a note, and a name declared twice or shadowing a shipped
  family is an error.
- **Spec `ifc_surfaces`** (`registry.spec_stylepack`): `{layer or IfcClass: {rgb,
  transparency, material, reflectance, specular}}` merged over the style pack's
  `ifc.surfaces` for one build, so a model can carry its own presentation colours.
- **Spec `gate.unread_params: off | warn | error`** with `gate.ignore`
  (`bimforge.author.params_tracking`): reports spec params the family never read, a
  transcribed value the model silently ignores. `error` makes it a pre-emit gate
  failure. Off by default, so existing specs build exactly as before;
  `build_from_spec(..., unread_params=)` sets the default for a caller.
- **Nested facility parts** (`SpatialPart.parent`, spec part `parent:`): a part
  aggregates under its parent part rather than the facility, so a bridge reads
  Substructure > Abutment 1 > Foundation in one emit, and federate carries the
  nesting. A parent that no element names directly is still written, and a
  bare-name parent resolves to the part declared in full. Two different full
  declarations of one name, or a parent cycle, are refused.
- **`federate(..., merge_facilities=True)`**: sources that describe one facility
  (same class and name, such as a bridge and its structure earthwork modelled
  apart) become one facility. Their part trees merge by part name, recursively,
  and the first source's GlobalIds are kept. Containment, references, aggregates
  and placements move to the surviving parts. Two sources placing the facility
  differently, or one part with two predefined types, are refused. Off by
  default.

### Fixed

- **A merged IFC face no longer opens the shell.** The coplanar-facet merge
  could leave a planar polygon with a vertex a fraction of a millimetre from an
  edge it is not on, for example a notch from a boolean sliver. The kernel's
  tolerance closes the gap and mis-triangulates the face: one earthwork backfill
  read back with 8 open edges and 5.9% over its volume, so the post-emit gate
  deleted the outputs. A plane group whose merged polygon has a
  `minimum_clearance` under 1 mm (`facets.MIN_CLEARANCE`) is now written as its
  triangles.

## 0.1.109 — 2026-11-08

### Added

- **`est-bim add-alignments`** (`bimforge.bim.add_alignment`): adds IfcAlignment to a
  finished, georeferenced IFC4X3 from `pob`/`run` blocks. That covers a federated or
  foreign file, or a model whose alignment is known only after the build. It writes
  the horizontal layout, an optional vertical (`profile: pvis`, `vc_length_ft`) and
  Pset_Stationing referents: at the start, at every segment break, and at any
  `--referents NAME=STA,...`. A tangent-to-tangent break is laid out as an angle
  point (a radius-0 PI), so an all-tangent traverse keeps every leg instead of
  collapsing to one chord. The gate checks start, end, every angle point and every
  PVI elevation; the file is written only if it passes. It refuses a file that
  already holds an alignment of the same name, so a rerun never stacks a second
  copy. This brings upstream a post-processor that lived in an estimating repo.
- **`est-bim landxml-alignments`** (`bimforge.author.landxml`): LandXML 1.2
  alignments to `pob`/`run` YAML. It splits at angle points, dedupes repeated
  files, and is gated on closure, element gaps and a single EPSG code.
  Improvements over the script it replaces:
  - A repeated alignment is gated too: two files with the same traverse but
    different stated end points are no longer silently deduplicated.
  - A `<Line>` without the optional `length` attribute uses its chord.

- **The Caltrans catalog tests and scripts, ported from estimating-plugin**
  (#5). `tests/test_caltrans_manifest.py` checks `data/caltrans-2025/manifest.json`
  (all 91 sheets with URL, sha256 and size, and every transcribed family in
  scope) and, where the sheets are fetched, their digests;
  `tests/test_d90_catalog.py` checks the D90 headwall catalog's fixed rules;
  `tests/test_dgn_to_dxf.py` covers the converter's command lines. CI runs
  `tests/` beside `bimforge/`. `scripts/fetch_caltrans_dgn.py` and
  `scripts/dgn_to_dxf.py` come with them; the converter takes ExDgnImport
  from `--dgn-importer` or `ODA_DGN_IMPORTER` and has no machine default.

### Fixed

- The provenance scan flags a Windows machine path written with
  backslashes, not only one written with forward slashes.

## 0.1.108 — 2026-11-06

### Changed

- **Python 3.10 is no longer supported**: `requires-python` is `>=3.11`.
  3.10 reaches end of life in October 2026, and current dependency fixes
  (pillow 13, scipy 1.16) already need 3.11+. CI runs the floor and the
  newest supported interpreter, 3.11 and 3.13. Nothing in the package
  changed; a 3.10 interpreter now gets 0.1.107 from PyPI instead of a
  broken resolve.

## 0.1.107 — 2026-11-06

### Added

- **`StructureModel.ifc_sweeps = "mesh"`: the sweep mode as a model
  setting**, so a model built for an ifcopenshell 0.8.x viewer carries
  its own choice. A spec sets it with `ifc: {sweeps: mesh}` (`est-bim
  build`); `emit_ifc(sweeps=)` and `outputs.ifc_sweeps` (0.1.102) override
  it for one emit. The default `"exact"` is unchanged: an exact
  `SweptSection` is written as an `IfcSectionedSolidHorizontal` on the
  `IfcAlignment` curve. An unknown value is refused before any write. (PR #6)

### Known limitations

- **ifcopenshell 0.8.5, which Bonsai 0.8.x bundles, misplaces every
  `IfcSectionedSolidHorizontal`.** This is a kernel bug; the emitter's
  output is not the cause. 0.8.5 evaluates the directrix itself exactly as
  0.9 does, but it puts each cross-section at the right point plus an offset
  that grows with `DistanceAlong`, and the direction of that offset changes
  with the curve's heading. A section point (u, v) at distance d along a
  due-east line lands at (d, u + d, v), not (d, u, v); on a due-north line
  at (-u, d, v + d), not (-u, d, v). So the solid draws rotated and moved
  off its line. Files that pass every IFC 4.3 rule are misplaced too. Read
  models (extrusions, faceted breps) and plumb-on-grade sweeps, which are
  already written as meshes, draw the same in both versions. For a model
  meant for a 0.8.x viewer, set `ifc_sweeps = "mesh"`: the fixture wall
  then draws identically under 0.8.5 and 0.9. (ifcopenshell 0.9 draws the
  sectioned solid in the right place but lofts it as an open shell; the
  same mode is the remedy.)
- **A sweep with no vertical profile fails `IfcSectionedSolid.DirectrixIs3D`.**
  Its directrix is the 2D horizontal `IfcCompositeCurve`, which
  `ifcopenshell.validate --rules` reports as an error. ifcopenshell 0.9
  draws it correctly anyway. Separate from the 0.8.5 placement bug: graded
  sweeps on a 3D `IfcGradientCurve` are rule-valid and are still misplaced
  by 0.8.5. Not fixed yet.

## 0.1.106 — 2026-11-06

Review fixes for 0.1.102–0.1.105.

### Fixed

- **One named type has one predefined type.** A type's GlobalId is keyed
  by class and name; two predefined types under one name would have been
  two IfcTypeObjects with one GlobalId. Emit refuses it before any write.
- **Categorising a cost never changes it.** A split that covers less than
  the cost writes the balance as one more value with no Category (it
  reads back in `cost`, not in `categories`); a split that exceeds the
  cost is refused by `validate_costs` and the writer. The writer also
  accepts the reader's own form (`categories: {Labor: 60, ...}`), so
  `read_costs` output re-embeds with its split intact.
- **Web bundle:** each takeoff row's element quantities are scaled to the
  row's pay quantity (a lump sum over three elements is 1 LS, `count_as`
  stands), so the dashboard earns an item once; the bid total follows the
  priced bid list's quantity and price before the estimate's stored
  amount; the 4D spans (appear, vanish) come from the selected schedule's
  tasks only (`element_spans(f, tasks)`), not every task in the file.
- **Dashboard:** a task's own calendar (its weekdays, holidays and yearly
  blackouts) decides its working days; only building tasks
  (construction, installation, undefined) earn pay, not operation or
  logistics; an element's own share with zero of the chosen kind stays
  zero rather than borrowing the task's total; the labour-hours basis
  uses the element's share hours before the task's; an item's cost on the
  day is its bid item's shares, or its code's shares shared equally among
  the items of that code, so a dollar is never counted twice; chart
  tooltips escape their labels; Gantt rows are keyboard-focusable and
  activate on Enter or Space, keeping focus across a redraw.
- **Pages:** a selection with no host copies only when the clipboard
  accepted it and otherwise offers the GlobalIds in a dialog; the takeoff's
  "only items with a variance" keeps an item whose official quantity is
  zero but whose modelled quantity is not.

## 0.1.105 — 2026-11-05

### Added

- **The labour / material / equipment split reaches the IFC, and the pay
  can follow one kind of it** (`bimforge.bim.cost_categories`). IFC puts no
  price on an element, a task or an IfcMaterial: money lives in an
  IfcCostItem as a list of IfcCostValue, each with a `Category`, and the
  item is tied to the task it is spent in and the element it builds by
  IfcRelAssignsToControl. So a split is one cost item with one value per
  kind, Category = Labor / Material / Equipment / Subcontract / Other.
  - `est-bim cost5d --costs`: a code's record may carry `labor`,
    `material`, `equipment`, `subcontract` (or `sub`), `other` (or
    `overhead`), the parts of its `cost`; each task's item is written with
    one value per kind, scaled to the task's part of the code, to the
    cent. An unknown kind is refused.
  - `est-bim estimate5d`: each element's share of an activity is written
    in the activity's own `cost_split` proportions, one value per kind.
  - `schedule_read.read_costs` returns `categories` {kind: amount} per
    task, per code and per task-code (`{}` when the values carry none);
    `cost` stays the sum of every value. The web bundle's `costs.shares`
    carry `categories` too.
  - The 4D/5D dashboard draws cumulative labour, material, equipment (and
    subcontract, other) cost beside total cost and earned pay, shows the
    split on the day, and lets you choose what the pay follows: all cost
    (the default), one kind of cost, or labour hours. A kind recorded
    nowhere for an element falls back to all cost, so a material-only item
    is never earned on nothing.

## 0.1.104 — 2026-11-05

### Changed

- **The pay follows the labour, the tasks and the materials.** The 4D/5D
  dashboard no longer drops an element's pay quantity on its appear date.
  Each element's quantity is EARNED over the tasks that build it, in
  proportion to the cost the 5D schedule spends on that element in each
  task (the estimate's activity shares), else the task's cost under the
  pay item's code, else its labour hours, else its cost, else evenly; and
  within a task evenly over its working days (the schedule's week and
  holidays, which the cost and labour curves now respect too). An element
  no dated task builds is still earned on its appear date; one with
  neither is reported as undated. With unit prices, earned dollars are
  the earned quantity at the bid item's price: the dashboard shows earned
  pay against cost, cumulative and per pay item on the day, with the
  margin.
  - The bundle carries `costs.shares` (every priced cost item of the 5D
    schedule: task, element, bid item, code, cost, labour hours) and each
    takeoff row's `unit_price` and `bid_total`, from the priced bid list
    (`--official` now reads `unit_price` / `price` and `total` / `amount`)
    or, failing that, from the estimate the IFC carries
    (BidSheet_EstimateItem).
  - What the embed does not record yet, the dashboard cannot split: the
    estimate's labour / material / equipment split of an activity is not
    written to the IFC, so pay follows total cost and hours. Writing the
    split as cost categories is the follow-on.

## 0.1.103 — 2026-11-05

### Added

- **Web pages on a JSON contract (`bimforge.web`, `est-bim web`).** A
  takeoff page and a 4D/5D dashboard, written as views of ONE JSON
  document, the *bundle* (`contract: bimforge-web/1`), that
  `bimforge.web.build_bundle` produces headlessly from an IFC: every
  element (class, type, predefined type, whole and parts, container, pay
  codes, Qto values, appear and vanish dates, tasks), the pay-item takeoff
  (the CanonicalTakeoff rows with each element's quantity in the pay unit,
  the official bid quantity and the variance), the IfcWorkSchedule as a
  CanonicalSchedule with its task-to-element links, and the IfcCostSchedule
  costs and labour hours per task. The bundle carries no timestamp, so a
  rebuild of an unchanged model is byte-identical.
  - `est-bim web --ifc model.ifc [--map takeoff_map.yaml] [--official
    bid.json] [--schedule NAME] [--out DIR] [--serve [PORT] --open]` writes
    `index.html`, `takeoff.html`, `dashboard.html`, their assets and
    `data/bundle.json` + `data/bundle.js`, and serves the directory when
    asked. The pages are plain HTML, CSS and JavaScript with no external
    library, and open straight from disk.
  - **Takeoff:** pay items with modelled, official, variance and variance
    %, sortable and filterable, expanding to the elements behind each item
    with class, type, quantity, 4D span and GlobalId; a CSV download; the
    elements no pay item counts.
  - **4D/5D dashboard:** a day scrubber; cost and labour to date; cumulative
    cost and labour curves; the cumulative pay quantity in place per pay
    item (from each element's appear date); a Gantt of the schedule (task
    types coloured, milestones, summaries, the scrubbed day and today);
    a task's cost, hours, predecessors and elements; and what stands on
    the day, by class.
  - **The host adapter.** A page talks to whatever hosts it through
    `window.bimforgeHost` (`select(globalIds, label)`, `gotoDate(day)`) and
    listens for a `bimforge:date` event, so the same page runs standalone
    (a selection copies GlobalIds) or inside an editor's bridge (a Blender
    add-on serving the same bundle from the open file, as Bonsai's web
    pages do).

## 0.1.102 — 2026-11-05

A barrier rail reaches FreeCAD, Revit and Bonsai as a barrier rail, not as
loose triangles and a flat list of posts. Measured on the shipped examples
before and after:

| | before | after |
|---|---|---|
| Type 842 end block | 30 triangular IfcFaces | 11 planar faces |
| Handrail run, 87 elements | 87 unrelated products, no types | 1 IfcRailing whole with 87 parts, 8 types |
| Handrail bodies | 43 IfcExtrudedAreaSolid | 5 solids, 40 IfcMappedItem |

### Added

- **Element types (`Element.type_name`).** One IfcWallType / IfcRailingType /
  IfcMemberType ... per distinct (class, name) in the file, related by
  IfcRelDefinesByType and carrying the element's predefined type (the
  occurrence inherits it, as IFC requires; read it with
  `ifcopenshell.util.element.get_predefined_type`). Revit shows the name
  as the family type, FreeCAD and Bonsai as the type tree: twenty posts are
  twenty occurrences of "B11-51 post HSS2x2x3/16". Type GlobalIds are
  deterministic (`type/<class>/<name>`).
- **Wholes and parts (`Element.part_of`).** An element named as another's
  part hangs under it by IfcRelAggregates and leaves the spatial container,
  which is what a viewer's tree shows and what Revit's category is read
  from. The whole is an ordinary, usually geometry-less, Element; emit
  refuses a part of a missing element, of itself, or a cycle, before any
  write. `paycodes.apply` never classifies a whole that measures nothing,
  so a name rule written for its parts ("842 barrier") does not catch it.
- **Property sets (`Element.psets`)**: `{"Pset_RailingCommon": {"Reference":
  "B11-51"}}` on the product. `Element.object_type` writes
  IfcObject.ObjectType.
- **The rail and barrier families use all three.** A tubular-handrail run
  is one IfcRailing (HANDRAIL, type "Tubular handrailing B11-51",
  Reference B11-51) whose rails, posts (IfcMember/POST), returns, caps,
  sleeves, pocket mortar and dowels are its parts, every kind typed. A
  Type 842 / 732SW run is one IfcWall (PARAPET, type "Concrete barrier
  Type 842", Reference B11-81 / B11-58) whose barrier, end blocks,
  reinforcing and hardware are its parts; the concrete bodies carry the
  same type. The D90 headwall guardrail is an IfcRailing/GUARDRAIL. The
  element lists grow by the wholes (one per run, two for a 732SW with its
  handrail), which measure nothing: every quantity baseline is unchanged.
- **Instancing (`StructureModel.instancing`, spec
  `outputs.ifc_instancing`).** Repeated identical bodies (a flat prism, a
  box, a rod, a tube) are written once as an IfcRepresentationMap and
  placed by IfcMappedItem, keyed by the solid up to translation and its
  style; the instanced mesh equals the direct one to the vertex. Off by
  default (an existing consumer's file is unchanged); the rail and barrier
  families turn it on.
- **`outputs.ifc_sweeps: mesh`** (`emit_ifc(sweeps=)`): an exact alignment
  sweep is written as its closed faceted brep instead of an
  IfcSectionedSolidHorizontal, for a consumer that lofts the sectioned
  solid open (ifcopenshell 0.9, so FreeCAD's native importer and Bonsai:
  17 and 40 open edges measured on the test sweeps) or cannot read IFC4X3
  (Revit opens IFC2x3 and IFC4; IFC4X3 is link-only and experimental). The
  IfcAlignment is written either way. A second "Body-FallBack"
  representation beside the sweep was measured and rejected: ifcopenshell's
  iterator draws both, so every reader built on it would see the body twice.

### Changed

- **Coplanar facets are merged in the IFC brep writer**
  (`bimforge.author.facets`). A tapered prism, a loft, a mesh, or a sweep
  written as its mesh used to reach the IFC as one IfcFace per triangle,
  and every importer showed every triangle edge. Facets in one plane
  (to 0.1 µm) are now unioned into one planar IfcFace each, holes as
  IfcFaceBound, outer loop counter-clockwise about the outward normal;
  the shell's points are shared. The surface and its volume are unchanged,
  every vertex a neighbouring facet ends at stays on the merged boundary
  (the shell is as closed as the triangles were), and a facet that merges
  with nothing is written as it was. Curved surfaces stay faceted. The STEP
  emitter has done this since the hand-off work; the two now agree.
- `developed` resolves an IfcMappedItem to the solid it instances when it
  decides whether a body cuts as a fill or a line.

## 0.1.101 — 2026-11-05

### Fixed

- **Ground still to dig draws its edges beyond the cut.** Before the dig
  date, the visible edges beyond a section or elevation now show the ground
  as it stands, not the ground with its hole already dug. When every void
  of a host is still to dig, the host is drawn uncut beyond the plane. A
  ground solid that its cut removes entirely, lying behind the plane, no
  longer vanishes from the pre-dig view. A host with some voids already
  dug is drawn as before, with all of its voids. Ground that is not
  standing at the date (placed later, or already removed) restores nothing.

## 0.1.100 — 2026-11-05

### Removed

- **The Blender add-on moved to its own project,
  [IfcSection](https://github.com/BrandonLewis/ifcsection)**, with its
  history. `bimforge.blender` and `python -m bimforge.blender` are gone.
  BIMForge does not depend on IfcSection. It keeps its own copies of
  `bimforge.bim.alignment_station`, `developed`, `schedule_state` and
  `section_style`, which `est-bim stations`, `est-bim elevation` and the GIS
  export use. Install the add-on from IfcSection's releases, after removing
  the old "Alignment Section (bimforge)" add-on.

### Added

- **Excavation is drawn as ground removed, not as a block in the hole.**
  The section and elevation readers (`bimforge.bim.developed`, DXF) and the
  Blender add-on never fill an excavation. "Excavation" means either:
  - an `IfcEarthworksCut`, or
  - the pay-item `IfcEarthworksElement` with ObjectType EXCAVATION (#364).

  The excavation's outline in the cut is drawn as the dashed limit of
  excavation: the `E-EXCV-LIMIT` DXF layer, or an orange line in Blender.
  With a 4D date before its dig task, the excavation is still ground and is
  filled as the ground it voids. The add-on reads the excavations from the
  IFC, so they are drawn whether or not the viewer imported them. Its new
  **Excavation** setting picks:
  - **Limits** (the default);
  - **Solid** (the volume removed, filled and shown, as before);
  - **Hidden**.

  In Limits and Hidden, Bonsai's excavation objects are hidden in the
  viewport; Exit shows them again.
- **`Element.voids`: an `IfcEarthworksCut` that voids a host.** Naming the
  host (the existing-ground solid) emits the cut as itself, related by
  `IfcRelVoidsElement`. It is kept out of the spatial tree, and it keeps its
  quantities and pay code (the takeoff counts it as excavation). The cut and
  its host are written as meshes: a boolean against an exact sweep, which
  draws as an open shell, empties the host. Unhosted cuts are written as
  before (#364).

### Fixed

- **A cavity wholly inside a body cuts as a hole.** Sections and
  elevations filled an enclosed cavity as part of the body around it: the
  cavity's boundary is a face of the arrangement too. A wall job's root-crown
  overexcavation, below the footing, showed as ground instead of its CLSM
  backfill. Faces are now kept by even-odd nesting.

### Known limitations

- **Viewers' booleans are unreliable on terrain-scale voids.** These were
  measured on a retaining-wall job's ground (a 1 ft raster): a cut sharing the
  ground's top face is silently dropped. With low-poly voids clear of that
  face:
  - ifcopenshell 0.9 drew one run's strip right, but dropped the other run's
    void;
  - 0.8.5 (Bonsai 0.8.x) drew the first strip wrong by 1,496 CF, and
    returned corrupt geometry for the second.

  So for ground, keep the pay-item excavation body and a ground already
  less the dig (the readers above draw that correctly). Use `voids` where a
  viewer's boolean is sound.

## 0.1.99 — 2026-11-04

### Fixed

- `networkx` is now a core dependency. `est-bim schedule` authors through
  `ifcopenshell.api.sequence`, which needs networkx for `recalculate_schedule`.
  With networkx only in the `terrain` extra, an install without that extra printed
  `API not available due to missing dependencies: sequence.recalculate_schedule`
  and wrote the 4D IFC with schedule recalculation unavailable.

## 0.1.98 — 2026-11-03

Contour reconciliation work built in the estimating-plugin monorepo after the
0.1.94 split, brought upstream (estimating-plugin #400, #402, #404).

### Added

- `est-bim contour-surface` can stop contours facing each other across a gap in the linework
  (a roadway cut) from counting as one interval apart: `--barrier-layers LAYER ...` loads
  manifest layers (such as the proposed-grading contours) as obstacles, never contours or TIN
  lines; a `breaks:` list of page- or world-coordinate polylines in the anchors file does the
  same and survives re-extraction; and `--no-face A,B` drops one pair by line number. Every pair
  set aside is a `barrier` finding naming its lines, what set it aside and the facing it set
  aside, and the run logs a one-line summary. A barrier blocks only where it crosses the
  interior of the gap between two lines, never where it lies along a contour. A barrier that
  stops short leaves the pair in place and is reported as a partial `barrier` finding. Only
  partial findings fail `--strict` (estimating-plugin #397).

### Fixed

- `est-bim contours` keeps every drawing path by default (`--min-path-pt` 0, was 2): the length
  filter dropped the short connector paths contour runs are built from, fragmenting contours and
  silently losing line work, and now warns when set (estimating-plugin #398).
- `est-bim contour-surface` exposes the neighbour graph's `--min-facing-ft` (default 4) beside
  `--contact-ft`, and every reconciliation conflict now lists the chain between each pair of
  conflicting sources with the feet per hop it implies against the contour interval (in the
  report, `review.md`, and `findings.json` `chains`). A chain steeper than the interval is called
  out as a likely `faces` edge spanning a gap in the linework, such as two contours facing each
  other across a roadway prism, so the failure can be diagnosed without tracing lines by hand
  (estimating-plugin #397).

## 0.1.97 — 2026-11-03

### Added

- **Cross sections to DXF.** `bimforge.bim.developed.cross_section(f,
  SectionView(...))` draws the section square to the alignment at one
  station: the cut filled per styling, ground lines, the visible edges
  beyond, and offset ticks (CL, 10 Lt, 10 Rt) on the same DXF sheets as the
  developed elevations. In the Blender add-on, **Export Section DXF** writes
  what the section camera shows (the slider's station, Width, Depth,
  Ahead/Back, the 4D date). It needs no From/To; those belong to the
  developed elevation, whose message now points here.
- **Sections read like drafted sections.** A shared table
  (`bimforge.bim.section_style`) says what each cut is (concrete, lean
  concrete / CDF, concrete backfill, compacted fill, native earth, gravel,
  asphalt, steel, timber, rebar, existing work to remove), by its material
  name, else its object name, and how it is drawn:
  - **DXF:** a standard pattern per kind (CONCRETE1, SACNCR, AR-CONC,
    AR-SAND, EARTH, GRAVEL, ASPHALT, ANSI32, WOOD1, CONC_DEMOLITION), plotting
    at its nominal size at any sheet scale on a `-PATT` layer in ink. The
    colour fill stays on the cut layer (freeze it for black and white).
    Rebar plots solid, and a bar smaller than 0.04" on paper as a dot that
    size.
  - **Blender:** the section fills are unlit (emission), so the viewport
    light no longer tints them, in the style's true colour (sRGB converted to
    linear). They are hatched procedurally in camera space at a size that
    follows the view width: stipple, sand, earth crosshatch, gravel cells,
    lines. Hatches show in Material Preview and Rendered; Solid mode shows
    the flat colour. A cut bar narrower than 0.35% of the view width is
    drawn as a dot that size.
- **Station and offset sliders.** The section's slider is now in stations
  (first to last, in the display unit) instead of a 0-1 fraction, and the
  Offsets box has an offset slider across the view (- Lt, + Rt) that moves
  the 3D cursor and reads the surface as it slides. The typed Go / Locate
  fields stay for exact values. Their ranges follow the loaded alignment, the
  unit and the view width.
- **Exit** (next to View Section) leaves the section completely. It goes
  back to a free 3D view, turns the 4D date filter off so the whole model
  shows, and gives the scene its own camera back. It removes everything the
  section drew (camera, plane frame, cut, lines, ruler, labels, marker,
  axis) and stops the viewport label. The alignment stays loaded, so the
  slider or View Section rebuilds it. In the developed-elevation scene,
  **Back to the model** returns to the scene Develop was run from and
  leaves the section as it was.

### Changed

- **Default colours a section can tell apart.** Native earth
  (0.56/0.44/0.30) and compacted fill (0.80/0.69/0.46, a light straw) are
  now far apart, as are concrete, lean concrete / CDF (0.90/0.85/0.62, pale
  cream) and concrete backfill (0.58/0.64/0.70, blue-grey); concrete
  backfill used to be 0.05 off concrete. `S-EW-FILL` resolves to compacted
  fill, not native earth. Models take the new colours when they are
  rebuilt; their styles are written into the IFC.

### Fixed

- **Cut faces hide what lies behind them** in developed elevations and
  cross sections. The cut polygons are painted into the depth buffer at
  depth 0, so an edge beyond the plane (rebar inside a wall, a footing's far
  edge) no longer draws over the fill.
- **A multi-material product cuts per material** (concrete and steel parts
  of one element each get their own layer, colour and hatch). The kernel's
  materials are named after their IfcSurfaceStyle ("Concrete"), not its
  rendering ("IfcSurfaceStyleRendering-170").
- **"Reinforced concrete" classifies as concrete**, not rebar. A cut's kind
  is judged on its layer name as written (sanitised, 40 characters), so a
  long name keeps its hatch.

- **Cut fills of see-through styles.** The DXF used the kernel's diffuse
  colour, which is scaled by (1 - transparency), so the 50 % transparent
  earth filled half-dark. It now uses the style's surface colour.
- **A cross section closes bodies wider than the view.** The native ground
  was cut only within the view width, so it never closed and drew as a line.
  Everything the plane crosses is now cut, then clipped (as `develop` does).

- **The Blender add-on in Bonsai 0.8.x.** Loading an alignment failed with
  "in method 'map_shape', argument 2 of type 'IfcUtil::IfcBaseClass *'":
  Bonsai 0.8.x bundles ifcopenshell 0.8.5, whose kernel binding takes the
  raw wrapped instance. `AlignmentStationer` now maps the curve through
  `ifcopenshell.geom.map_shape`, which unwraps in 0.8 and 0.9 alike. The
  add-on's reading side (stationing, 4D spans, developed elevations) gives
  identical results under 0.8.5 and 0.9.

## 0.1.96 — 2026-11-02

(0.1.95 is skipped: a plugin runtime already carries a wheel labelled 0.1.95.)

### Added

- **Blender alignment-section add-on (`bimforge.blender`).** A station slider
  in the 3D view sidebar (N) that slides a cross-section along an IFC4X3
  `IfcAlignment`. At each station it stands a vertical plane square to the
  alignment in plan and aims an orthographic camera down the alignment, with
  its near clip on the plane. It cuts every mesh at the plane and fills each
  item per its styling (its material / IFC surface style). Unstyled items
  are filled by what their name says they are: concrete, rebar, asphalt,
  gravel, steel, timber or earthwork. The panel reports station, grade elevation, grade and bearing. It also has step and
  go-to-station controls, can look ahead or back, and can follow the timeline
  for fly-throughs. It reads Bonsai's open IFC or a file on disk.
  `python -m bimforge.blender` builds the installable zip.
- **Solid-body gate check.** Post-emit, every element's mesh must be what
  it declares. `Element.body` is `"solid"` (default: one closed manifold
  shell), `"solids"` (closed shells, none touching) or `"surface"` (exempt,
  e.g. terrain). The check reads the file the way a viewer draws it, and
  reports:
  - open edges (cracks, open surfaces);
  - edges shared by three or more faces (stacked or touching bodies,
    zero-thickness cells);
  - pieces enclosing no volume;
  - several pieces where one body is declared.

  `StructureModel.solid_body_gate` sets it to "warn" (the default: reported,
  outputs kept), "error" or "off". `GateReport.warnings` carries the warn
  output. The measurement is `bimforge.bim.ifc_mesh.mesh_topology` /
  `solid_bodies`. A spec sets it with `gate: {solid_bodies: warn|error|off}`
  and declares bodies by name with `bodies: [{match, body}]`
  (`gate.configure_solid_bodies`, used by `est-bim build`).
- **QGIS: 4D dates and stations on every GIS feature (`ifc2gis`).** When
  the IFC carries a 4D schedule, each feature gets `appear_date` and
  `vanish_date` as GeoPackage DATE columns (NULL = open-ended). QGIS's
  Temporal Controller then plays the staging ("Separate Fields for Start
  and End Date"). When it carries an IfcAlignment, each feature gets
  `alignment`, `sta_from`/`sta_to` (numeric, project station unit),
  `sta_from_txt`/`sta_to_txt` (`547+58.20`) and `off_from`/`off_to`
  (+ = Lt), so a layer filters by station like a plan sheet.
  `AlignmentStationer.locate_many` stations many points at once, exact on
  tangents and circular curves: it interpolates between the normal lines,
  not the chord.
- **True arcs.** Circles reach IFC and STEP as circles, not polygons, so
  Revit and Tekla import round members as round (their IFC converters map an
  IfcCircleProfileDef extrusion to a native pipe or rod section; a faceted
  polygon stays a dumb solid).
  - `circle_poly` returns a `CircleRing`: the same equal-area polygon every
    mesh and volume consumer reads, which also remembers `(cx, cy, r)`.
    Rebuilding the list forgets it, and the polygon is then written, never a
    wrong circle. `copy_ring` keeps it.
  - Exact extrusions carry `circles`. `emit_ifc` writes
    IfcCircleProfileDef, IfcCircleHollowProfileDef (concentric tube), or
    IfcCircle curves inside an arbitrary profile (a round opening).
    `emit_step` writes true cylinders, and now oblique extrusions too.
  - New `CircularColumn(name, bottom, top, r, r_inner=None)`: a TRUE
    cylinder on the axis bottom -> top, cut off level at both ends, for
    piles, posts and sleeves. It is round square to its axis, so on a batter
    the level ends are ellipses (semi-axes r / cos(theta) along the batter
    and r across it). IFC gets an IfcEllipseProfileDef extruded along the
    axis (IfcCircleProfileDef when plumb), and STEP a true cylinder. Its
    volume is pi r^2 x the length along the axis; a section kept horizontal
    instead runs about 5 % short at 3:1. Exact forms' `circles` entries may
    be ellipses `(cx, cy, a, b)`, written as IfcEllipse / IfcEllipseProfileDef
    and as build123d ellipses.
  - `SectionPrism` keeps circular profiles and voids. The `pipe-headwall`
    opening is a CircleRing, so its net volume is now the true circle's
    (about 0.6 % of the opening's area less concrete than the old inscribed
    polygon).
  - The D90 `culvert-headwall` pipe void (`elliptical_void`) is now an
    equal-area CircleRing too: a circle when square, an ellipse
    `(cu, cz, a, r)` when skewed. IFC and STEP draw the true arc, and the
    panel's net volume is the true curve's, not the inscribed polygon's.
  - The gate tessellates curved IFC finely (`GATE_ANGULAR_DEFLECTION`,
    0.1 rad; `mesh_leg(angular_deflection=)`), so it checks the true circle,
    not a viewer's 25-gon, which reads 0.97 % low.
- **STEP for engineering hand-off.** `emit_step` now writes geometry an
  engineer can use, not just view:
  - an exact straight extrusion (SectionPrism: girders, barriers, walls
    with voids) is written as a real extrusion of its profile;
  - other meshes are sewn (OCCT sewing, robust to boolean slivers and
    T-vertices), split one solid per closed shell, and coplanar facets are
    merged, so a box is 6 faces, not 12 triangles. Curved surfaces stay
    faceted, because the model authors them as facets.
  - A 300-element girder bridge with lifted backfill writes 336 valid solids, matching
    the model's volumes to 3e-5. Before, the shell constructor failed on
    every multi-piece lift.
- **`pipe-headwall` opening height.** A circular opening with no
  `center_z_ft` now sits with its pipe INVERT `invert_z_ft` above the top of
  footing, default `DEFAULT_INVERT_FT` = 0.5 ft (6 in, the usual practice).
  The old rule was D/3 + 6 in to the CENTRE, which put a 36 in pipe's invert
  on the footing. An opening that does not fit inside the stem, with
  concrete all round, is refused with the reason. This moves existing specs'
  default openings up (a 24 in pipe by 4 in), but not their volumes.
- **Developed elevations (`bimforge.bim.developed`, `est-bim elevation`,
  Blender "Developed elevation").** A view unrolls the model along an
  offset line of an IfcAlignment (a wall face, the line behind it):
  horizontal = true length along that line (on an arc, not the station
  span), vertical = elevation.
  - **Cut:** everything on the line, filled per IFC surface style; a
    terrain or grade surface cuts as a ground line.
  - **Beyond:** the visible edges of what stands up to `depth` further
    on, hidden lines removed (a depth buffer at 0.02" on the sheet).
  - **Grid and title:** station ticks spaced for the scale, and elevation
    lines.
  - `look_from` left / right picks the side you stand on: a wall's formed
    face, or its retained side and drainage. The view is true (from the
    left, stations run right to left); `true_view: false` mirrors it.
  - `date` draws the 4D model as it stands that day.
  - `est-bim elevation set.yaml [--ifc] [--out] [--date]` writes one DXF
    from a view set YAML (`load_set`): an overall view plus `segments:` of
    a station range at a larger scale. Each view is its own paper-space
    sheet with a viewport at its scale, model in feet, layers `E-CUT-*`
    (hatched per style), `E-GROUND-*`, `E-BEYOND`, `E-GRID`, `E-TEXT`.
  - The Blender add-on's Developed elevation box draws the same view in
    its own scene, with an ortho camera, and exports it to DXF. The add-on
    zip now carries `developed.py` (shapely; ezdxf for the DXF).
- **Barrier runs ON a project line (`on:`).** A Type 842 / 732SW run can
  take `on: {from_station, to_station, offset, side, grade | elevation}`
  in place of `straight_length_ft` / `path`. It sweeps the running barrier
  and its section-morphing end blocks along the spec's alignment (a shared
  line by `params.alignment: {ref: NAME}`): tangents, arcs and the vertical
  profile, with the outboard face (section x = 0) on the offset line. A
  level run is an exact `IfcSectionedSolidHorizontal` on the same
  IfcAlignment; on a grade, the plumb section is kept as its mesh
  (`exact_reason`).
  - Pay length is measured along the face, `barrier_template.offset_length`
    (exact on arcs); the end blocks take their length along the face too.
  - `curved_run.build_running_prism` / `sweep_morph` now take `profile`
    and `origin`.
  - Handrail on such a run is refused, as on a curved `path`.
- **Alignment checks for every model on a line.**
  - An alignments file can carry the plan's `ties:` (station/offset to
    N/E, `tol_ft`) and `profile_ties:` (station to elevation). Every model
    built on the line (declared, adopted, placed on or swept along) is held
    to them pre-emit (`placement.check_ties`; `est-bim build` adds it).
  - Post-emit, the gate re-stations the written IFC against every line
    the model is built on (plan and profile, 0.005 ft) and re-measures
    every spec-placed element's anchor through its placement IN THE FILE
    (`placement.ifc_alignment_problems`).
  - `Element.placed_on` now records the anchor (in the element's own
    frame) and the elevation.
- **Station and offset in the IFC (`bimforge.bim.linear_ref`,
  `est-bim stations`).** Every element with a body gets a property set
  `BIMForge_LinearReference` and is linked to its alignment by
  `IfcRelPositions`. The set holds the alignment, station range and
  offset range (+ = left, as IFC's OffsetLateral), with "547+58.20" /
  "12.00 Lt" texts. A spec-placed element also gets its authored anchor
  station and offset. Ranges are measured on the file's own bodies. An
  element goes to the alignment it was placed on, else the nearest.
  `est-bim build` stations what it writes when the model has an
  alignment. `est-bim stations model.ifc [--out] [--csv]` stations any
  IFC4X3 file, a federated one included; a re-run keeps the anchors, and
  GlobalIds are derived, so a rebuild is byte-stable. `ifc2gis` reads the
  set when present (new `sta_at_txt` / `off_at_txt` anchor columns). The
  Blender add-on's **Go to Selected** slides the section to the selected
  element's station from it, and measures the object when it is absent.
- **Shared alignments and the spec `placement:` block
  (`bimforge.author.placement`).** A spec names the project's alignments
  file (`project.alignments:`). Then:
  - `params.alignment: {ref: NAME}` / `params.profile: {ref: NAME}` give a
    line-native family the shared line.
  - `placement:` puts a family built in its own frame on the line: per
    element-name regex, station, offset and side, an anchor (a local point
    or a bounding-box point of the elements matching `of`), elevation or
    `grade:`, local axes and skew. It sets each element's rigid placement
    (`x_ft`/`y_ft`/`z_ft`/`bearing_deg`, composed with any the family set),
    so exact solids, rebar and quantities are untouched.
  - `Element.placed_on` records the station and offset.
  - A line a family declares under a shared name is held to the shared one
    (a pre-gate check) and replaced by it.

  `est-bim build` applies all of it (`registry.place_from_spec`).
- **`federate` merges duplicate alignments.** A source re-carrying a line
  an earlier source carried (same name, map conversion and segment design
  parameters) is merged into it: one IfcAlignment per line.
- **Lifts of a region less what stands in it (`minus`), level prisms,
  and a weld check.** `split_into_lifts(..., minus=solid)` takes `minus`
  out of each slice. A refill around footings, piles and sheets is sliced
  as the region and then cut. Slicing the already-differenced body loses
  volume on its many holes. `sliver_cf` drops a slice's near-zero boolean
  wedges and counts them in the sum check. `prismatic=True` builds each
  lift as the level plan section at mid-lift, less `minus`, extruded
  through the lift (`section_lifts`). It is robust where the 3D cut leaves
  sub-micron wedges against coincident faces, and its sum is held to
  `prism_tol` (3%). Exact slices are now checked at the solid-body gate's
  weld (`weld`, default `WELD_M`). One that pinches falls back to its
  level prism, is flagged `lift["prismatic"]`, and its exact volume still
  counts in the sum check. The sum tolerance is now relative.
- **Compacted fill styling.** `IfcEarthworksFill` defaults to an opaque
  fill colour, distinct from the existing ground (`IfcGeographicElement`),
  so a section or 4D playback tells the ground dug from the fill put back.
- **Lifts in pieces.** A level lift cut through by a wall or wing is
  several bodies placed together. `Lift.pieces` counts them, and such a lift
  element is declared `body="solids"`.
- **`SectionPrism` with a void touching its edge.** The keyhole bridge
  could land inside an outer edge that the side walls ran past whole,
  leaving a T-junction (an open crack along the cap). Walls now split at
  every such vertex. A void TANGENT to the section edge, such as the D89
  default opening for a 36 in pipe, now reads as what it is: one pinch edge
  of zero-thickness concrete.
- **Earthwork lifts: `bimforge.author.lifts`.** `split_into_lifts(model,
  name, lift_ft)` makes an element's fill body one exact solid. It accepts
  mesh, prism, the `fill` kind (pit less its cuts), boxes, and touching cells,
  which are unioned. It slices that solid into closed lifts of COMPACTED
  thickness, from the body's bottom or a given base elevation. A sub-quarter
  sliver on top joins the lift below. The element is replaced by its lifts,
  named `... lift 07 (El a-b)`, which carry its class, material, pay codes
  and facility part, plus `Element.lift` metadata. The parent becomes an
  IfcElementAssembly, and a stated quantity holds the lifts' sum to it.
  `lift_dates` dates the lifts at a production rate (`rate_cy_per_day`,
  compacted, working days, each lift starting where the one below ends), or
  shares a task's working days by volume when no rate is given.
  `lift_overrun` reports how far the rate misses the task's finish.
  Needs manifold3d (the `terrain` extra).
- **4D date filter in the section add-on.** It shows the model as it stands
  on a date of the IFC's embedded schedule. Construction tasks' elements
  appear at their start, and demolition, dismantle and removal tasks'
  elements disappear at theirs. Hidden elements are not cut. The panel steps
  by day or week, or jumps to the next or previous event, and counts what is
  standing, not yet built and removed. Blender objects are matched to IFC
  elements by Bonsai's link, a GlobalId property or the element name. The
  state logic is `bimforge.bim.schedule_state` (`element_spans`, `standing`,
  `state`, `event_days`), which uses only ifcopenshell and ships inside the
  add-on zip.
- **Declared alignments: `StructureModel.alignments`.** A family whose solids
  are built off its own line frame can declare its control line as
  `(Alignment, Profile | None)`. `emit_ifc` then writes it as an IfcAlignment
  although no geometry sweeps along it.
- **`federate` carries IfcAlignment whole.** The alignment is aggregated to
  the target project and referenced in the site, never contained in a
  storey. Its layouts, segments and stationing referents keep their ordered
  nests. Its Axis curve keeps a Model/Axis subcontext instead of being merged
  into Body. The new relationships get deterministic GlobalIds, and
  `FederationResult.alignments` counts what was carried.
- **Offsets in the section add-on.** An offset ruler (CL, 10' Lt, 10' Rt, ...)
  is drawn and rendered across the section. *Locate* puts the 3D cursor at
  station + offset Lt/Rt and reads the top surface there. *Inquire* reads the
  cursor back as station + offset, and *Cut* slides the section to it. Cut
  edges are outlined with flat strips, so they render, and open cuts such as
  a ground surface show as lines. Existing work to be removed and structure
  backfill get their own fills when unstyled. The false-origin field is now
  *Model shift*, so it isn't confused with station offsets.
- **`bimforge.bim.alignment_station`.** Evaluates an `IfcAlignment` at a
  distance or a station: point, 3-D and plan tangent, grade, azimuth and true
  elevation (through `IfcMapConversion`). It also converts station + offset
  to a point and back (`point_at` / `locate`, offsets square to the
  alignment, as on the plans). It uses ifcopenshell's curve
  kernel, so every segment type is exact. Polyline alignments are
  interpolated. Station equations are not applied yet.

## 0.1.94 — 2026-10-20

(0.1.90 through 0.1.93 were internal builds and were not published.)

### Added

- **`est-bim takeoff-workbook`.** A verifiable per-element takeoff workbook:
  one row per element per pay code with Qty, L, W, H, CY, forming SF, model vs
  L×W×H volume and its delta, surface areas, weight and pay quantity, plus a
  Summary by cost code against official quantities (`--official`), a Legend and
  the SHA-256 of each source IFC. Output is byte-deterministic (the
  `docProps` modified date is pinned too, which openpyxl's save overwrites).
- **`model-elements --takeoff` / `--takeoff-id N`** plans an element payload for
  a named takeoff (no pay items attached).
- **AND-mode filters on the 4D task map.** An entry may carry `filter_re` and/or
  `filter_ifc_class` to narrow its code join, so one bid item spanning several
  stages can be split across tasks.
- **`count_as: <number>`** on a takeoff-map entry overrides the element count.

### Fixed

- A Count row paid LS takes off as 1 (every contributing element is still
  listed), and `estimate5d` prices LS / `count_as` rows at that capped quantity
  instead of rate × element count. The per-task split of such rows sums to the
  row.
- A map saying plain `Weight` resolves to the `GrossWeight` Qto that the emitter
  writes.
- An unhosted `IfcEarthworksCut` is written as `IfcEarthworksElement`, so it
  validates.
- `est-bim validate` no longer crashes on IFC2X3 files.
- A `SectionPrism`'s cross-section area is no longer exported as its plan
  area; the footprint comes from length × width.
- `cost5d --task-map` help says selectors and filters have no effect there.
- CI's pip-audit runs on the 3.12 leg: pillow 13's advisory fixes need Python
  3.11+.

## 0.1.89 — 2026-10-17

(0.1.88 was an internal build and was not published.)

### Fixed

- **IFC area and volume read their own declared units.** The takeoff and
  `estimate5d` scaled area and volume by the length unit squared and cubed,
  ignoring `AREAUNIT` and `VOLUMEUNIT`. A file declaring mm / m² / m³
  (ifcopenshell's default, and the shape of a Revit metric export) therefore
  read 10 m³ as 1e-8 m³. Each dimension now reads its own declared unit, and a
  quantity's own `Unit` wins. Only an undeclared area or volume unit still
  falls back to the length unit.

### Added

- **`bimforge.bim.model_elements` and `est-bim model-elements`.** These plan an
  element upsert from an IFC, keyed by GlobalId:
  - Volumes go to `concrete_cy`, `excavation_cy` (IfcEarthworksCut) or
    `backfill_cy` (IfcEarthworksFill), and a pile's length to `pile_lf`. Each is
    converted into the key's unit and names its source Qto.
  - Pay items are matched by classification code; an ambiguous code maps to
    no item, and the command warns.
  - By default only typed and classified elements are sent (`--all-elements`
    widens this). Malformed or repeated GlobalIds are skipped.
- **`bimforge.bim.estimate_model5d` and `est-bim estimate-model`.** These write
  an estimate document into the IFC:
  - an IfcWorkSchedule with a dated IfcTask per activity, linked to its
    elements;
  - an ESTIMATE IfcCostSchedule with a cost item per bid item and per
    allocation share;
  - an IfcLaborResource per crew.

  Re-runs replace only what the command wrote, and a same-named schedule from
  another tool is refused. `read_costs` reads nested cost items and each task's
  own hours back.
- **New post-emit gate check for revolved solids.** It tessellates each
  `IfcRevolvedAreaSolid` and requires every vertex to be a profile point turned
  by an angle inside the model's sweep. The volume check can't catch these
  errors, because each has the same volume:
  - a solid turned the wrong way;
  - a solid turned about the far side of the axis;
  - a solid turned from a shifted profile.

### Changed

- **The B11-51 handrail's bent-down end returns and their tip caps are exact.**
  Each is one `IfcRevolvedAreaSolid`, replacing a faceted mesh: the rectangular
  HSS section turned about the axis one bend radius below the rail.
  - The declared volume is still the closed-form Pappus volume.
  - DXF and STEP still draw the chorded mesh.
  - A file holding a revolved solid now declares a radian `PLANEANGLEUNIT`; a
    file without one is byte-identical to before.
- **Custom property sets leave the reserved `Pset_` prefix.** 4D tasks now
  carry `Bimforge_Task` and 5D cost items `Bimforge_CostItem`. Models written
  with the old `Pset_BimforgeTask` / `Pset_BimforgeCostItem` still read back
  unchanged.

## 0.1.87 — first public cut

bimforge began life inside a private construction-estimating monorepo, where
it reached this version over some 340 pull requests as the CAD/BIM engine under
an estimating plugin: DXF → IFC authoring, plan-sheet measurement, the
structure-family kernel, terrain, sheet production, 4D/5D schedule and cost
embeds. This repository starts with a fresh history at that version — the
code, its tests and the Caltrans table data as of the public cut, without the
private planning trail. The last change before the cut removed bimforge's
remaining imports of the estimating layer: schedule readers moved in
(`bimforge.bim.schedule_io`, `bimforge.bim.xer`) and CAD style packs resolve
through the `bimforge.style_packs` entry-point group.
