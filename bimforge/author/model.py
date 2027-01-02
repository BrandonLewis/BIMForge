"""StructureModel / Element — the model document (spec §1/§2).

The model is the SINGLE source of truth. Emitters read it; they never compute
geometry. Quantities are analytic (closed-form, feet-domain: volume_cf,
area_sf, length/width/height_ft, weight_lb, surface_sf, count) and live on
the Element — computed by the builder from its primitives, or delegated to a
geometry object's properties via `Element.from_geometry`.

Classification: `classifications` is a LIST of pay codes (one element, many
pay items — the furnish-LF + drive-EA lesson; upstream multi-code read landed
in 0.1.33). `[]` means REFERENCE GEOMETRY — deliberately unclassified so it
can never reach a pay quantity.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, NamedTuple

#: Quantity keys an Element may carry (feet/pounds domain; emit_ifc converts).
QUANTITY_KEYS = ("count", "length_ft", "width_ft", "height_ft", "area_sf",
                 "perimeter_ft", "volume_cf", "surface_sf", "weight_lb",
                 "section_sf", "form_sf")

#: geometry attribute -> element quantity key, for from_geometry delegation.
_GEOM_QTY_ATTRS = {
    "volume_cf": "volume_cf", "area_sf": "area_sf", "length_ft": "length_ft",
    "width_ft": "width_ft", "height_ft": "height_ft", "weight_lb": "weight_lb",
    "surface_sf": "surface_sf", "count": "count",
}


class ElementRef(NamedTuple):
    """Another element of the model, by its guid_key, as a provenance value.

    The emitter writes it as that element's GlobalId, which is not known
    until the model is written (a combined file scopes it by structure).
    """
    guid_key: str


#: Element.body values (see Element).
BODY_KINDS = ("solid", "solids", "surface")


@dataclass
class Element:
    """One physical product: name, parametric geometry, analytic quantities,
    zero-or-more pay-code classifications, and a deterministic GUID key."""

    name: str
    ifc_class: str = "IfcBuildingElementProxy"
    #: The geometry payload emit_ifc/emit_dxf/emit_step consume: an object (or
    #: list of objects) exposing `body_solids()` (see primitives), or a raw
    #: solids dict in the same schema.
    geometry: Any = None
    #: Analytic quantities, feet/pounds domain (QUANTITY_KEYS subset).
    quantities: dict[str, float] = field(default_factory=dict)
    #: Pay codes ([] = reference geometry, never a pay quantity).
    classifications: list[str] = field(default_factory=list)
    material: str | None = None
    #: The IfcMaterial.Category the material is written with (#65), one of
    #: ifc_styles.MATERIAL_CATEGORIES. None: from the material's name, else
    #: from the element's surface (ifc_styles.material_category).
    material_category: str | None = None
    density_pcf: float | None = None
    #: Placement: model-frame feet. Emitters place the element here.
    x_ft: float = 0.0
    y_ft: float = 0.0
    z_ft: float = 0.0
    #: Placement: rotation about +Z in degrees, applied about the element's
    #: local origin BEFORE the x/y/z translation. Geometry stays authored in
    #: the element-local frame; emitters compose Rz(bearing) with the x/y/z
    #: offset at emit time, so quantities/volumes remain rigid-motion-invariant.
    bearing_deg: float = 0.0
    #: Where a spec `placement:` put this element: {alignment, station,
    #: offset, side} (bimforge.author.placement); None = not placed on a line.
    placed_on: dict | None = None
    #: DXF layer for the plan footprint (stylepack may restyle it).
    layer: str | None = None
    #: Deterministic-GUID key; defaults to "element/<name>".
    guid_key: str | None = None
    predefined_type: str | None = None
    #: IfcObject.ObjectType: the user-defined type name an importer shows
    #: beside the class ("GROUT_PAD"). IFC carries it only with PredefinedType
    #: USERDEFINED, so emit_ifc writes USERDEFINED with it, and refuses it
    #: beside any other predefined_type (#77); on a typed element the type
    #: carries it as its ElementType. A class the schema lacks overrides it
    #: with the class it wanted (emit_ifc's fallback record).
    object_type: str | None = None
    #: The element TYPE this occurrence is of (IfcRelDefinesByType): one
    #: IfcWallType / IfcRailingType / IfcMemberType ... per distinct
    #: (class, type_name) in the file, named `type_name`, carrying the same
    #: predefined type. A viewer groups occurrences by it (Revit: the family
    #: type; FreeCAD and Bonsai: the type tree), so twenty posts read as one
    #: kind of post. None = untyped, as before.
    type_name: str | None = None
    #: An IfcReinforcingBar's ASTM bar number (#4, #5 ...): emit_ifc types
    #: every bar of one size to one IfcReinforcingBarType carrying its
    #: NominalDiameter, CrossSectionArea and BarSurface. None = a bar total
    #: with no single size (a weight per foot), left untyped.
    bar_size: int | None = None
    #: Write this element's type and property sets after emit_ifc's sweep
    #: numbers the file's roots, each keyed (the type by class and name, a
    #: set by its owner, a relationship by what it relates), so typing a
    #: family that shipped untyped moves no GlobalId a consumer holds
    #: (test_example_globalids). Families typed since 0.1.121 set it.
    typed_late: bool = False
    #: The family dictionary class this element is (roadmap M.1), by Code
    #: ("retaining-wall-b3-type-1"): emit_ifc writes an IfcClassification-
    #: Reference to it under the dictionary's own system ("bimforge
    #: families"), never read as a pay code. A sized bar (`bar_size`) is a
    #: "reinforcing-bar" without saying so. None = no class.
    family_class: str | None = None
    #: The thickness of the one constant-thickness layer of `material` this
    #: element is (roadmap X.6), written as an IfcMaterialLayerSet on its
    #: type and an IfcMaterialLayerSetUsage on it, with an 'Axis'. The IFC
    #: wall concept: its geometry is a Prism authored in its own frame, the
    #: axis along +x from the origin, the layer from y = 0 to the thickness.
    #: Needs `type_name`; every element of one type has the same thickness.
    #: None = a plain material (a battered or non-rectangular section).
    layer_thickness_ft: float | None = None
    #: The dimensions that size the element and are not quantities (roadmap
    #: M.2), {dictionary property Code: value}, lengths in feet: exactly the
    #: ones its `family_class` declares, written as BIMForge_Dimensions with
    #: the measure the dictionary gives each ({"DesignHeight": 8.0}).
    dimensions: dict = field(default_factory=dict)
    #: The route the element was built by (roadmap M.8), one of
    #: `modified.ROUTES`: the family sets it (a barrier's), or
    #: `build_from_spec` gives one to every typed element that says what it
    #: read (`table_reads`, `table_rows`). None = no route written (an
    #: element nothing checks), unless `based_on` is set, which makes it
    #: "bespoke".
    route: str | None = None
    #: The class a modified or bespoke element is based on, by dictionary
    #: Code; None = its `family_class`.
    based_on: str | None = None
    #: What it changed from its standard (M.8): [{"name", "standard",
    #: "actual", "source"}], a dimension Code or the table field as name,
    #: values in the author domain (feet, a ratio, text); "standard" None
    #: for a row the project added.
    differences: list = field(default_factory=list)
    #: The packaged table values it was built from (M.9), {table path:
    #: name}: `modified.assign_routes` turns the ones the project changed
    #: into `differences`.
    table_reads: dict = field(default_factory=dict)
    #: The rows it was built from (M.9), {table path: (design H, the key
    #: the family chose)}, e.g. {("type_1a_case_1", "table"): (10.0, 12)}:
    #: `modified.assign_routes` looks the same H up in the packaged table
    #: (by `StructureModel.row_lookup`) and, when the pack would choose
    #: another row, records a "Row" difference (named by
    #: `StructureModel.row_name` where an element chooses several).
    table_rows: dict = field(default_factory=dict)
    #: How the element's GrossVolume was derived (roadmap M.3), written as
    #: its `Formula` over names in the same quantity set: "box" (Length *
    #: Width * Height, a prism the family sized), "section" (CrossSectionArea
    #: * Length, swept along a line; needs `section_sf` and `length_ft` in
    #: `quantities`) or "solid" (no formula: the volume of the solid itself).
    #: None = the family has not said, and no formula is written.
    volume_formula: str | None = None
    #: The Formula of its FormworkArea (`form_sf`, G.8), over names in the
    #: same quantity set, from bimforge.author.formwork: only a box whose
    #: formed faces are one of the estimator's surface counts takes one.
    form_formula: str | None = None
    #: Property sets written on the product, {pset name: {property: value}}:
    #: the schema's Pset_*Common sets (Reference = the standard plan, e.g.
    #: {"Pset_RailingCommon": {"Reference": "B11-51"}}) or a project pset.
    #: A ("length" | "area" | "volume", value) pair, the value in the feet
    #: domain, is written as that IFC measure in the file's metres.
    psets: dict = field(default_factory=dict)
    #: What only the family knows of the class's standard quantity set
    #: (roadmap M.17), {set name: {quantity name: (measure, value) or
    #: (measure, value, formula)}}, measure one of "length", "area",
    #: "volume", "count", "weight", values in the feet domain (a weight in
    #: lb): bimforge.author.standard_qto places them in the class's
    #: standard set with the quantities the build measured, a formula as
    #: the quantity's Formula (M.3), over names in the element's quantity
    #: sets or its BIMForge_Dimensions ({"Qto_CourseBaseQuantities":
    #: {"Length": ("length", 100.0, "EndStation - StartStation")}}). It is
    #: dropped when the element is written as another class; otherwise a set
    #: the class does not take, a name its template does not define, or a
    #: value the build measured differently fails the emit.
    standard_qto: dict = field(default_factory=dict)
    #: The documents the element cites (#208): plan sheets, standard plans,
    #: spec sections, the file it was read from. Each a mapping {document,
    #: identification?, description?, location?, detail?}: the document (the
    #: plan set, "2025 Standard Plans", "design.xml"), the sheet or detail
    #: number, the drawing code, a file name or URI, the detail cited on the
    #: sheet; an identification or a location is required. emit_ifc writes
    #: one IfcDocumentInformation per document, one IfcDocumentReference per
    #: (document, sheet) shared by every element citing it, and one
    #: IfcRelAssociatesDocument per (reference, detail)
    #: (bimforge.bim.documents).
    documents: list = field(default_factory=list)
    #: The element this one is a PART of (IfcRelAggregates), by name: a
    #: post or rail of a handrail run, an end block of a barrier run. The
    #: part leaves the spatial container and hangs under its whole, which
    #: is what a viewer's tree shows (and what Revit's category is read
    #: from). The whole is an ordinary Element, usually geometry-less, that
    #: carries the run's class and type (an IfcRailing/HANDRAIL). None = a
    #: top-level element, contained in the spatial structure as before.
    part_of: str | None = None
    #: Free-text estimator note (e.g. the spillway-pilot ogee reporting the sf of its
    #: expanded-polystyrene void). Carried on the model document; emitters
    #: that have a description slot may write it, others ignore it.
    description: str | None = None
    #: An excavation that is ground REMOVED, not a body: the name of the
    #: element it voids (the existing-ground solid). An IfcEarthworksCut with
    #: `voids` is emitted as itself, related to that host by
    #: IfcRelVoidsElement, so viewers draw the ground with the hole and do not
    #: draw the cut as a solid, while its quantities and pay codes stay on it.
    #: Without `voids` an IfcEarthworksCut is emitted as before (#364). A
    #: host in another file (the terrain's) is written that way too, naming
    #: it (emit_ifc.UNHOSTED_SET), and federate voids it once both are in
    #: one file (#209).
    voids: str | None = None
    #: A fill placed back into an excavation: the name of the cut it fills
    #: (G.10h). Emitted as IfcRelInterferesElements, the cut relating, the
    #: fill related, InterferenceType "FILL" (`bimforge.bim.fills`), until
    #: IfcRelFillsElement may relate a cut (buildingSMART
    #: IFC4.x-development#1294). `derive_backfill` sets it; a structure
    #: backfill without it is matched to its cut by location when grades are
    #: asked for (`earthwork_grades.link_fills`).
    fills: str | None = None
    #: IFC4X3 facility part this element is contained in (issue #318): a part
    #: name (``"ABUTMENT"``, ``"Abut 1"``) or a mapping ``{name,
    #: predefined_type?, usage_type?}``; normalized to a
    #: `bimforge.author.spatial.SpatialPart`. Only used when the project has a
    #: `facility` under IFC4X3 — ignored otherwise. None = contained in the
    #: facility itself (or matched later by a `spatial_parts:` rule).
    spatial_part: Any = None
    #: What the element's body IS, for the post-emit solid-body check:
    #: "solid" (default) — ONE closed manifold body; "solids" — several
    #: closed bodies that may not touch (a group of separate pieces);
    #: "surface" — deliberately not a solid (a terrain or grade surface),
    #: exempt. Rebar/conduit inside concrete are separate elements and do
    #: not affect the concrete's body.
    body: str = "solid"

    def __post_init__(self):
        if self.body not in BODY_KINDS:
            raise ValueError(f"{self.name}: body {self.body!r} must be one of "
                             f"{BODY_KINDS}")
        if self.spatial_part is not None:
            from bimforge.author.spatial import parse_part
            self.spatial_part = parse_part(self.spatial_part,
                                           f"{self.name}: spatial_part")
        if self.documents:
            from bimforge.bim.documents import parse_entry
            self.documents = [parse_entry(d, f"{self.name}: documents[{i}]")
                              for i, d in enumerate(self.documents)]
        if self.guid_key is None:
            self.guid_key = f"element/{self.name}"
        bad = set(self.quantities) - set(QUANTITY_KEYS)
        if bad:
            raise ValueError(f"{self.name}: unknown quantity keys {sorted(bad)}")

    @classmethod
    def from_geometry(cls, name: str, geometry: Any, **kw) -> "Element":
        """Build an Element whose quantities delegate to the geometry object."""
        q = dict(kw.pop("quantities", {}))
        # A swept member's `area_sf` is its cross-section (SectionPrism, #371):
        # exporting it as the element's area_sf makes the emitter divide it by
        # the pay length and write a 0.03 ft Width and a Height equal to the
        # length. Leave it out; the emitter derives the footprint from L x W.
        section = bool(getattr(geometry, "area_is_section", False))
        for attr, key in _GEOM_QTY_ATTRS.items():
            if key == "area_sf" and section:
                continue
            if key not in q and hasattr(geometry, attr):
                q[key] = float(getattr(geometry, attr))
        return cls(name=name, geometry=geometry, quantities=q, **kw)

    def quantity(self, key: str) -> float | None:
        return self.quantities.get(key)

    @property
    def weight_lb(self) -> float | None:
        """Weight: explicit quantity first, else volume x density."""
        if "weight_lb" in self.quantities:
            return self.quantities["weight_lb"]
        if self.density_pcf is not None and "volume_cf" in self.quantities:
            return self.quantities["volume_cf"] * self.density_pcf
        return None


@dataclass
class StructureModel:
    """The model document a family (or a bespoke script) builds."""

    name: str
    ctx: Any                    # ProjectContext
    elements: list[Element] = field(default_factory=list)
    #: name -> list of element names aggregated into an IfcElementAssembly.
    assemblies: dict[str, list[str]] = field(default_factory=dict)
    #: name -> list of element names assigned to an IfcGroup (#59): things
    #: selected and hidden together without a common parent, such as a pit
    #: (whose parent is the ground it voids) and its backfill.
    groups: dict[str, list[str]] = field(default_factory=dict)
    #: Openings: (host element name, opening Element) — emitted as
    #: IfcOpeningElement voids on the host.
    openings: list[tuple[str, Element]] = field(default_factory=list)
    #: Family/script-registered gate checks: callables (model) -> list[str].
    checks: list = field(default_factory=list)
    #: DXF annotation callbacks: callables (msp, model) drawing sections/dims.
    dxf_annotations: list = field(default_factory=list)
    #: Annotation instancing plans (bimforge.author.annotate.AnnotationPlan):
    #: stationing/callouts emitted as instanced IfcAnnotation (and drawn into
    #: the DXF), kept off the pay-quantity path entirely.
    annotations: list = field(default_factory=list)
    #: (label, got, want, tol) closed-form assertions for the gate built-in.
    stated_quantities: list[tuple[str, float, float, float]] = field(default_factory=list)
    #: (label, value, expected_sign, tol) SIGNED handedness assertions. Unlike
    #: stated_quantities (magnitude-only, blind to a mirror that negates the
    #: value), each entry asserts a family-computed orientation scalar keeps a
    #: given sign — the check that catches a mirrored swept section whose area
    #: and volume are unchanged. expected_sign is +1 or -1; |value| <= tol is a
    #: degenerate/ambiguous failure. (#251)
    stated_orientations: list[tuple[str, float, int, float]] = field(default_factory=list)
    #: Alignments to write as IfcAlignment even though no geometry sweeps
    #: along them: (bimforge.author.alignment.Alignment, Profile | None).
    #: A family whose solids are built off its own line frame declares the
    #: control line here, so the IFC still carries the stations a downstream
    #: tool (staging, section views, layout) reads. A swept-along alignment
    #: is found from the geometry and need not be declared.
    alignments: list = field(default_factory=list)
    #: The post-emit solid-body check's severity: "warn" (report, keep the
    #: outputs), "error" (a failure: outputs deleted) or "off". Warn is the
    #: default while existing families are brought up to solid bodies.
    solid_body_gate: str = "warn"
    #: G.2: the overlap check's mode (warn | error | off) and the
    #: (regex, regex) element-name pairs it allows (gate.configure_overlaps)
    overlap_gate: str = "warn"
    overlap_allow: list = field(default_factory=list)
    #: Write repeated identical bodies (twenty posts, twenty mortar pockets)
    #: as ONE IfcRepresentationMap each, placed by IfcMappedItem, instead of
    #: twenty copies of the solid (emit_ifc; a prism, box, rod or tube body
    #: qualifies; anything else keeps its own solid). A viewer then knows the
    #: parts are the same thing, and the file is smaller. Off by default so
    #: an existing consumer's file is unchanged; the rail and barrier
    #: families turn it on, and a spec may with `outputs.ifc_instancing`.
    instancing: bool = False
    #: How this model's alignment sweeps are written under IFC4X3: "exact"
    #: (default), an IfcSectionedSolidHorizontal on the IfcAlignment's
    #: curve, or "mesh", the faceted brep it is everywhere else (IFC4, DXF,
    #: STEP), for a viewer that cannot draw the sectioned solid: ifcopenshell
    #: 0.8.5 (Bonsai 0.8.x) misplaces every cross-section by an offset that
    #: grows with distance along the curve, and 0.9 lofts it open. The
    #: IfcAlignment is written either way. A spec sets it with
    #: `ifc: {sweeps: mesh}`; `emit_ifc(sweeps=)` / `outputs.ifc_sweeps`
    #: override it for one emit (emit_ifc.SWEEP_MODES).
    ifc_sweeps: str = "exact"
    #: How the family chooses a tabulated row (M.9): `(path, table, H) ->
    #: key` (standard_plan sets `WallSection.row_key`), so the build can
    #: say which row the packaged tables would have chosen for each
    #: element's `table_rows`; None = rows are not checked.
    row_lookup: object = None
    #: What a row difference is named, `(path) -> name`, for a family whose
    #: elements choose more than one row (the box culvert's size and earth
    #: cover), so each is its own property of BIMForge_Route; None = "Row".
    row_name: object = None
    #: A road corridor's mass-haul table (corridor.masshaul.HaulRow per
    #: station band), written to `outputs.masshaul` as a CSV; [] otherwise.
    mass_haul: list = field(default_factory=list)
    #: Tables a family writes as CSV outputs, {output key: CSV text}: a
    #: road corridor's "walls" and "structures" (walls: auto) and
    #: "guardrail" (a steep fill rule or a guardrail: block); {} otherwise.
    #: The registry writes each to outputs.<key> and refuses an output
    #: key the model has no table for.
    tables: dict = field(default_factory=dict)

    def add(self, element: Element) -> Element:
        if any(e.name == element.name for e in self.elements):
            raise ValueError(f"duplicate element name {element.name!r}")
        self.elements.append(element)
        return element

    def element(self, name: str) -> Element:
        for e in self.elements:
            if e.name == name:
                return e
        raise KeyError(name)

    def codes_used(self) -> list[str]:
        return sorted({c for e in self.elements for c in e.classifications})

    def total(self, code: str, key: str) -> float:
        """Sum a quantity over the elements classified under `code`."""
        return sum(e.quantities.get(key) or 0.0
                   for e in self.elements if code in e.classifications)
