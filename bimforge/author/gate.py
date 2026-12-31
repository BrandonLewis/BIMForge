"""The validation gate (spec §5): pre-emit refuse-to-write, post-emit
verify-and-delete.

Pre-emit built-ins (all run, all failures reported together):
  * lxw-volume     — every classified element carrying the full L/W/H/volume
                     quantity set has Count x L x W x H reproduce its
                     GrossVolume (the bridge-pilot §3a invariant `push-takeoff`
                     depends on); elements measured by Count or weight
                     legitimately lack those keys and are skipped;
  * arc-faceting   — every geometry carrying a faceted counterpart stays
                     within FACET_TOLERANCE of its closed form (the check
                     that caught the 1.7% arc error); covers both the
                     fabrication-domain volume_in3/faceted_volume_in3 pair
                     and the sweep engine's volume_cf/faceted_volume_cf;
  * classification — every element is classified or DELIBERATELY reference
                     ([]); every code used exists in the paycodes table;
  * stated-qty     — the model's `stated_quantities` closed-form assertions
                     (got vs an independently stated figure, NOT x == x);
  * local-coords   — geometry sits near the model ORIGIN, not at raw survey
                     coordinates or true elevation. Volume is
                     translation-invariant, so this is the only pre-emit
                     check able to see it (issue #156).

Family/script checks: `model.checks` callables plus anything passed in
`extra_checks`. Each is (model) -> list[str] of failure messages.

Post-emit: reopen what was written and verify — IFC mesh volumes vs analytic
(ifcopenshell.geom ITERATOR; per-product create_shape silently returns EMPTY
meshes and must not be used — pipe-supports-pilot lesson), IFC spatial-decomposition
reachability (Project -> Site -> Building -> Storey; the ONLY check that
looks at the file the way a third-party importer does — issue #132),
quantity formulas (every Formula recomputed over its own quantity set
within FORMULA_TOLERANCE, roadmap M.3),
takeoff-map <-> classification coverage (multi-code aware), DXF entity
sanity, and solid bodies (each element's rendered mesh is one closed
manifold body unless it declares `body="solids"` or `"surface"`; a warning
or a failure per `model.solid_body_gate`). Failure DELETES the outputs and
reports.
"""
from __future__ import annotations

import ast
import math
import operator
from dataclasses import dataclass, field
from pathlib import Path

from bimforge.author.primitives import FACET_TOLERANCE
from bimforge.bim.ifc_mesh import quiet_stdout

#: Post-emit mesh-vs-analytic tolerance (tessellation is the only slack).
MESH_TOLERANCE = 0.005
#: The gate's own tessellation of curved IFC geometry (radians): fine
#: enough that a true circle reads within 0.05% of its area at any radius.
GATE_ANGULAR_DEFLECTION = 0.1


@dataclass
class GateReport:
    failures: list[str] = field(default_factory=list)
    checks_run: int = 0
    #: Reported, but not failures: outputs are kept (e.g. the solid-body
    #: check while a model's `solid_body_gate` is "warn").
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.failures

    def extend(self, msgs) -> None:
        self.failures.extend(msgs)

    def format(self, phase: str = "pre") -> str:
        head = ("validation gate passed"
                if self.passed else
                f"VALIDATION GATE FAILED ({phase}-emit) - nothing written:"
                if phase == "pre" else
                f"POST-EMIT GATE FAILED - outputs deleted:")
        lines = [head] + [f"  - {f}" for f in self.failures]
        if self.warnings:
            lines.append(f"  warnings ({len(self.warnings)}):")
            lines += [f"  ! {w}" for w in self.warnings]
        lines.append(f"  ({self.checks_run} checks run)")
        return "\n".join(lines)


# ------------------------------------------------------------- pre built-ins
def check_lxw_volume(model) -> list[str]:
    fail = []
    for el in model.elements:
        if not el.classifications:
            continue
        q = el.quantities
        need = ("length_ft", "width_ft", "height_ft", "volume_cf")
        if not all(k in q for k in need):
            continue
        n = q.get("count", 1) or 1
        got = n * q["length_ft"] * q["width_ft"] * q["height_ft"]
        want = q["volume_cf"]
        if want > 1e-9 and abs(got - want) / want > 1e-6:
            fail.append(f"{el.name}: count x L x W x H = {got:.6f} cf does not "
                        f"reproduce GrossVolume {want:.6f} cf")
    return fail


def check_arc_faceting(model, tol: float = FACET_TOLERANCE) -> list[str]:
    fail = []
    for el in model.elements:
        geoms = el.geometry if isinstance(el.geometry, (list, tuple)) else [el.geometry]
        for g in geoms:
            for exact_key, facet_key in (("volume_in3", "faceted_volume_in3"),
                                         ("volume_cf", "faceted_volume_cf")):
                exact = getattr(g, exact_key, None)
                faceted = getattr(g, facet_key, None)
                if exact is None or faceted is None:
                    continue
                if exact and abs(faceted - exact) / exact > tol:
                    # swept sections face by station bays, not arc segments,
                    # so the segment count is reported only when it exists
                    segs = getattr(g, "arc_segments", None)
                    at = f" at {segs} segments" if segs is not None else ""
                    fail.append(
                        f"{el.name}: faceting error "
                        f"{abs(faceted - exact) / exact:.4%} exceeds "
                        f"{tol:.2%}{at}")
    return fail


def check_classification(model, paycodes=None) -> list[str]:
    fail = []
    for el in model.elements:
        for code in el.classifications:
            if paycodes is not None and code not in paycodes.codes:
                fail.append(f"{el.name}: code {code!r} not in the paycodes table")
    if paycodes is not None and not model.codes_used():
        fail.append("no element carries any pay code - a model that pays "
                    "nothing is a wiring error, not a takeoff")
    return fail


def check_stated_quantities(model) -> list[str]:
    fail = []
    for label, got, want, tol in model.stated_quantities:
        if abs(got - want) > tol:
            fail.append(f"{label}: computed {got:.4f} != stated {want} "
                        f"(tolerance {tol})")
    return fail


def check_stated_orientations(model) -> list[str]:
    """Assert each declared SIGNED handedness scalar keeps its expected sign.

    The check no scalar-magnitude check could be: a MIRRORED swept section has
    identical area and volume, so check_lxw_volume, check_stated_quantities and
    _ifc_mesh_check all pass on a shape that is geometrically backwards (the
    #251 mirror-wedge, caught only by a human in Bonsai). A family computes an
    orientation scalar that FLIPS SIGN under a mirror — e.g. the direction a
    section's reference edge slopes, or a signed cross-product of two landmark
    edges — and declares the sign it must hold. A value within `tol` of zero is
    ambiguous (neither hand) and fails rather than silently satisfy either."""
    fail = []
    for label, value, expected_sign, tol in model.stated_orientations:
        if abs(value) <= tol:
            fail.append(f"{label}: orientation scalar {value:.4f} is within "
                        f"tolerance {tol} of zero — degenerate/ambiguous "
                        f"handedness")
        elif (value > 0) != (expected_sign > 0):
            want = "+" if expected_sign > 0 else "-"
            fail.append(f"{label}: orientation scalar {value:.4f} has the "
                        f"wrong sign (expected {want}) — a mirrored/flipped "
                        f"section")
    return fail


#: Largest plausible |model coordinate|, feet (~19 miles). A structure model
#: is authored LOCAL to its project base — the datum rides in
#: IfcMapConversion, not in every vertex. State Plane eastings run 1e6-1e7 ft
#: and true elevations 1e2-1e4 ft, so this separates "a long corridor" from "a
#: survey coordinate leaked into the geometry" with orders of magnitude spare.
LOCAL_COORD_LIMIT_FT = 1e5


def _solid_points(d):
    """Yield representative (x, y, z) points a solids dict contributes.

    Extremes are not needed — a survey coordinate is off by six orders of
    magnitude, so one point per feature localizes the element beyond doubt.
    A GENERATOR on purpose: the caller only iterates, and a terrain `mesh`
    can carry six figures of vertices that would otherwise be copied into a
    throwaway list on every pre-emit run.
    """
    kind = d.get("kind")
    if kind in ("prism", "fill"):
        z = d.get("z_bot", 0.0)
        for u, v in d.get("base", ()):
            yield u, v, z
        for h in d.get("holes", ()) or ():
            for u, v in h:
                yield u, v, z
    elif kind == "mesh":
        yield from d.get("verts", ())          # already (x, y, z)
    elif kind == "swept_disk":
        yield from d.get("verts", ())          # bar directrix, already (x, y, z)
    elif kind == "ribbon":
        yield from d.get("points", ())         # centreline, already (x, y, z)
    elif kind == "box":
        for b in d.get("boxes", ()):
            yield b[0], b[1], b[2]
    elif kind == "rod":
        yield from d.get("centres", ())
    elif kind == "tube":
        yield d.get("x0", 0.0), d.get("y0", 0.0), d.get("cz", 0.0)
    elif kind == "arc_band":
        yield d.get("cx", 0.0), 0.0, d.get("cz", 0.0)
    elif kind == "gusset":
        # a gusset keys its X off each entry in `placements`, NOT a `cx`
        # key — reading cx scored every gusset at the origin and let a
        # far-flung one straight through this gate (PR #157 review).
        cz = d.get("cz", 0.0)
        for cx, ring_uv in d.get("placements", ()):
            for u, v in ring_uv:
                yield cx, u, cz + v


def check_local_coordinates(model, limit_ft: float = LOCAL_COORD_LIMIT_FT):
    """Every element's geometry sits within `limit_ft` of the model origin.

    The check no other check could be. Volume is translation-invariant, so a
    model authored at raw State Plane coordinates — or at true elevation
    rather than relative to the datum — passes lxw, faceting,
    mesh-vs-analytic and STEP true-volume without a murmur (issue #156:
    `bridge_standard` put all 11 elements ~2,009,887 m from the origin;
    issue #134: the high-elevation bridge authored at 2440 ft elevation). The only symptom was
    `est-bim kml` refusing the file, and misattributing it when it did.

    It matters because a viewer's default view never frames geometry that far
    out — the model reads as EMPTY, the same end state #132 and #133 produced
    by other routes — and single-precision graphics pipelines lose visible
    resolution there. Fail at build time, naming the fix.
    """
    fail = []
    for el in model.elements:
        geoms = (el.geometry if isinstance(el.geometry, (list, tuple))
                 else [el.geometry])
        place = (el.x_ft, el.y_ft, el.z_ft)
        worst, axis = 0.0, "x"
        for i, p in enumerate(place):
            if abs(p) > worst:
                worst, axis = abs(p), "xyz"[i]
        for g in geoms:
            if hasattr(g, "body_solids"):
                dicts = g.body_solids()
            elif isinstance(g, dict):
                dicts = [g]
            else:
                continue
            for d in dicts:
                scale = 1.0 if d.get("units", "ft") == "ft" else 1.0 / 12.0
                for pt in _solid_points(d):
                    for i, c in enumerate(pt):
                        v = abs(c * scale + place[i])
                        if v > worst:
                            worst, axis = v, "xyz"[i]
        if worst > limit_ft:
            fail.append(
                f"{el.name}: {axis} reaches {worst:,.0f} ft from the model "
                f"origin (limit {limit_ft:,.0f}) — survey coordinates or true "
                "elevations look baked into the geometry. Author LOCAL to the "
                "project base (ctx.local) and let IfcMapConversion carry the "
                "datum; a viewer never frames geometry this far out and reads "
                "the model as empty.")
    return fail


BUILTINS = (check_lxw_volume, check_arc_faceting, check_stated_quantities,
            check_stated_orientations, check_local_coordinates)


def run_pre(model, paycodes=None, extra_checks=()) -> GateReport:
    """Run every pre-emit check; ANY failure blocks ALL writes."""
    rep = GateReport()
    for chk in BUILTINS:
        rep.extend(chk(model))
        rep.checks_run += 1
    rep.extend(check_classification(model, paycodes))
    rep.checks_run += 1
    for chk in tuple(model.checks) + tuple(extra_checks):
        rep.extend(chk(model))
        rep.checks_run += 1
    return rep


# ------------------------------------------------------------ post built-ins
def _exact_sweeps(f, cls: str = "IfcProduct") -> list:
    """The `cls` products of an open file whose Body is an
    IfcSectionedSolidHorizontal (IFC4X3 only)."""
    if not f.schema_identifier.upper().startswith("IFC4X3"):
        return []
    return [i for i in f.by_type(cls) if i.Representation
            and any(it.is_a("IfcSectionedSolidHorizontal")
                    for r in i.Representation.Representations
                    for it in r.Items)]


def _exact_sweep_names(ifc_path: str) -> set:
    """Products whose Body is an IfcSectionedSolidHorizontal."""
    import ifcopenshell
    return {i.Name for i in _exact_sweeps(ifcopenshell.open(str(ifc_path)))}


def _ifc_mesh_check(model, ifc_path: str, tol: float) -> list[str]:
    from bimforge.bim.ifc_mesh import mesh_leg
    got: dict[str, float] = {}
    # tessellate finely: the gate checks the SOLID the file states (a true
    # circle), not a viewer's 25-gon of it (-0.97% on a small bar)
    for info in mesh_leg(str(ifc_path),
                         angular_deflection=GATE_ANGULAR_DEFLECTION).values():
        got[info["name"]] = got.get(info["name"], 0.0) + info["mesh"]["volume_m3"]
    # ifcopenshell 0.9 draws an IfcSectionedSolidHorizontal with its caps
    # doubled and a stray cap inside (IfcOpenShell#9820), so the shell is not
    # closed and its "volume" depends on where the solid sits — not a check.
    # _ifc_exact_sweep_check verifies those elements instead.
    exact = _exact_sweep_names(ifc_path)
    fail = []
    m_per_ft = model.ctx.ft_to_m
    for el in model.elements:
        want_cf = el.quantities.get("volume_cf")
        if not want_cf or el.name not in got or el.name in exact:
            continue
        want_m3 = want_cf * m_per_ft ** 3
        err = abs(got[el.name] - want_m3) / want_m3
        if err > tol:
            fail.append(f"{el.name}: IFC mesh volume {got[el.name]:.6f} m3 is "
                        f"{err:.4%} off analytic {want_m3:.6f} m3 (tol {tol:.2%})")
    return fail


#: how far an engine's drawing of an exact sweep may stray from the true
#: swept surface, feet (5 mm). Measured: 0.02 mm on a plan-only directrix,
#: under 1.5 mm with a vertical curve (ifcopenshell's gradient evaluation).
#: A wrong side, datum or station mapping is off by feet.
EXACT_SWEEP_TOL_FT = 0.005 / 0.3048
#: relative tolerance on the swept wall area (measured agreement: 0.01%)
EXACT_SWEEP_AREA_TOL = 0.005


def _tessellate_item(st, item, matrix, k):
    """(verts in model feet, tris) of one representation item, moved by its
    product's placement `matrix` (metres)."""
    import ifcopenshell.geom
    import numpy as np
    g = ifcopenshell.geom.create_shape(st, item)
    v = np.asarray(g.verts, float).reshape(-1, 3)
    v = (v @ matrix[:3, :3].T + matrix[:3, 3]) / k
    fc = g.faces
    return ([tuple(p) for p in v.tolist()],
            [(fc[i], fc[i + 1], fc[i + 2]) for i in range(0, len(fc), 3)])


def _closed_volume(verts, tris) -> float:
    return abs(sum(
        (verts[a][0] * (verts[b][1] * verts[c][2] - verts[b][2] * verts[c][1])
         - verts[a][1] * (verts[b][0] * verts[c][2] - verts[b][2] * verts[c][0])
         + verts[a][2] * (verts[b][0] * verts[c][1] - verts[b][1] * verts[c][0]))
        for a, b, c in tris) / 6.0)


def _ifc_exact_sweep_check(model, ifc_path: str,
                           tol: float = MESH_TOLERANCE) -> list[str]:
    """Every exact alignment sweep is drawn where its SweptSection is (#332).

    Stands in for the volume check, which ifcopenshell 0.9 cannot give for
    this entity (IfcOpenShell#9820). Each IfcSectionedSolidHorizontal item is
    paired, in order, with the exact sweep the element's solids carry
    (primitives.exact_of — so a raw dict, a wrapper or a list of sweeps all
    count) and measured four ways, none of which needs a closed shell:
    every tessellated vertex lies on the true swept surface; the vertices
    span exactly the sweep's stations; every cap lies in a section plane, so
    no section leans; and the swept wall area matches the sweep's own mesh,
    so no wall (outer or void) is missing. With the shapes
    proven, the element's declared volume must be its sweeps' closed forms
    plus its other items' drawn volumes, within `tol` — the leg the volume
    check carried for these elements.
    """
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.placement as up
    from bimforge.author.emit_ifc import body_dicts
    from bimforge.author.primitives import exact_of
    exact = _exact_sweep_names(ifc_path)
    if not exact:
        return []
    f = ifcopenshell.open(str(ifc_path))
    st = ifcopenshell.geom.settings()
    k = model.ctx.ft_to_m
    by_name = {p.Name: p for p in f.by_type("IfcProduct") if p.Name in exact}
    fail = []
    for el in model.elements:
        prod = by_name.get(el.name)
        if prod is None:
            continue
        items = [it for r in prod.Representation.Representations
                 if r.RepresentationIdentifier == "Body" for it in r.Items]
        drawn = [it for it in items if it.is_a("IfcSectionedSolidHorizontal")]
        sweeps = [ex["sweep"] for dicts in body_dicts(el) for d in dicts
                  if (ex := exact_of(d)) and ex["kind"] == "sectioned"]
        if len(sweeps) != len(drawn):
            fail.append(f"{el.name}: {len(drawn)} exact sweeps in the IFC, "
                        f"{len(sweeps)} in the model")
            continue
        matrix = up.get_local_placement(prod.ObjectPlacement)
        volume = 0.0
        with quiet_stdout():
            for i, (sw, item) in enumerate(zip(sweeps, drawn)):
                tag = el.name if len(sweeps) == 1 else f"{el.name} sweep {i + 1}"
                verts, tris = _tessellate_item(st, item, matrix, k)
                res, s_lo, s_hi = sw.surface_residual_ft(verts)
                if res > EXACT_SWEEP_TOL_FT:
                    fail.append(f"{tag}: IFC sweep strays {res * 304.8:.1f} mm "
                                f"from the swept surface (tol "
                                f"{EXACT_SWEEP_TOL_FT * 304.8:.0f} mm)")
                if (abs(s_lo - sw.s0) > EXACT_SWEEP_TOL_FT
                        or abs(s_hi - sw.s1) > EXACT_SWEEP_TOL_FT):
                    fail.append(f"{tag}: IFC sweep spans stations "
                                f"{s_lo:.3f}-{s_hi:.3f}, the sweep "
                                f"{sw.s0:.3f}-{sw.s1:.3f}")
                cap = sw.cap_station_error_ft(verts, tris)
                if cap > EXACT_SWEEP_TOL_FT:
                    fail.append(f"{tag}: IFC sweep end sections lean "
                                f"{cap * 304.8:.0f} mm off their stations "
                                f"(tol {EXACT_SWEEP_TOL_FT * 304.8:.0f} mm)")
                d = sw.body_solids()[0]
                want = sw.wall_area_sf(d["verts"], d["tris"])
                got = sw.wall_area_sf(verts, tris)
                if want and abs(got - want) / want > EXACT_SWEEP_AREA_TOL:
                    fail.append(f"{tag}: IFC sweep wall area {got:.1f} sf vs "
                                f"{want:.1f} sf swept — a wall is missing or "
                                f"extra")
                volume += sw.volume_cf
            for item in items:
                if not item.is_a("IfcSectionedSolidHorizontal"):
                    volume += _closed_volume(
                        *_tessellate_item(st, item, matrix, k))
        want_cf = el.quantities.get("volume_cf")
        if want_cf and abs(want_cf - volume) / volume > tol:
            fail.append(f"{el.name}: declared volume {want_cf:.3f} cf is "
                        f"{abs(want_cf - volume) / volume:.4%} off the "
                        f"{volume:.3f} cf its exact sweeps and other solids "
                        f"hold (tol {tol:.2%})")
    return fail


#: how far an engine's drawing of an exact revolution may stray from the
#: model's, feet (0.1 mm): its vertices are the profile's corners, turned
EXACT_REVOLUTION_TOL_FT = 0.0001 / 0.3048


def _ifc_exact_revolution_check(model, ifc_path: str) -> list[str]:
    """Every IfcRevolvedAreaSolid is drawn where its model revolution is (#331).

    The volume check cannot see a turn the wrong way, about the wrong side of
    the axis or from a shifted profile: each has the same volume. So each
    item is paired, in order, with the revolutions the element's solids
    carry (primitives.exact_of), tessellated by ifcopenshell, and every
    drawn vertex must be a profile point turned by an angle inside the
    model's sweep, with the profile drawn at both ends.
    """
    import ifcopenshell
    import ifcopenshell.geom
    import numpy as np
    from bimforge.author.emit_ifc import body_dicts
    from bimforge.author.primitives import _on_revolution, exact_of
    f = ifcopenshell.open(str(ifc_path))
    st = ifcopenshell.geom.settings()
    k = model.ctx.ft_to_m
    by_name = {p.Name: p for p in f.by_type("IfcProduct") if p.Representation
               and any(it.is_a("IfcRevolvedAreaSolid")
                       for r in p.Representation.Representations
                       for it in r.Items)}
    fail = []
    for el in model.elements:
        prod = by_name.get(el.name)
        if prod is None:
            continue
        drawn = [it for r in prod.Representation.Representations
                 if r.RepresentationIdentifier == "Body" for it in r.Items
                 if it.is_a("IfcRevolvedAreaSolid")]
        revs = [ex for dicts in body_dicts(el) for d in dicts
                if (ex := exact_of(d)) and ex["kind"] == "revolution"]
        if len(revs) != len(drawn):
            fail.append(f"{el.name}: {len(drawn)} revolved solids in the IFC, "
                        f"{len(revs)} in the model")
            continue
        # the model's revolutions are element-local (solids_for writes them
        # relative to the element's placement), so the drawn solid is held
        # to them in that frame, not moved by the product's placement
        matrix = np.eye(4)
        with quiet_stdout():
            for i, (ex, item) in enumerate(zip(revs, drawn)):
                verts, _tris = _tessellate_item(st, item, matrix, k)
                if not _on_revolution(verts, ex, EXACT_REVOLUTION_TOL_FT):
                    tag = el.name if len(revs) == 1 else f"{el.name} solid {i + 1}"
                    fail.append(f"{tag}: the IFC revolved solid is not drawn "
                                f"where the model's revolution is (turned the "
                                f"other way, about another axis, or from "
                                f"another profile)")
    return fail


def representation_issues(f) -> list[str]:
    """Every shape representation's items are ones its RepresentationType admits.

    The check ifcopenshell.validate cannot make (#329): RepresentationType is
    a bare IfcLabel, so 'SweptSolid' over an IfcFacetedBrep validates clean
    while strict importers and MVD/IDS checkers reject it. A Body
    representation must also carry a type the table knows at all.
    """
    from bimforge.author.emit_ifc import REPRESENTATION_ITEMS, admits
    fail = []
    for rep in f.by_type("IfcShapeRepresentation"):
        rt = rep.RepresentationType
        if rt not in REPRESENTATION_ITEMS:
            if rep.RepresentationIdentifier == "Body":
                fail.append(f"#{rep.id()} Body representation has "
                            f"unrecognised RepresentationType {rt!r}")
            continue
        bad = sorted({i.is_a() for i in rep.Items if not admits(rt, i)})
        if bad:
            owners = [p.Name for s in (rep.OfProductRepresentation or ())
                      for p in (s.ShapeOfProduct or ())]
            fail.append(f"{', '.join(owners) or f'#{rep.id()}'}: "
                        f"RepresentationType {rt!r} does not admit {bad}")
    return fail


def _ifc_representation_type_check(model, ifc_path: str) -> list[str]:
    """representation_issues on the written IFC."""
    import ifcopenshell
    return representation_issues(ifcopenshell.open(str(ifc_path)))


#: How far a quantity may stray from its Formula recomputed over the
#: quantity set it is in (relative): the formula and the values are written
#: from one computation, so only float rounding separates them.
FORMULA_TOLERANCE = 1e-6


def quantity_value(q):
    """A simple quantity's value: its LengthValue, AreaValue, VolumeValue,
    CountValue, ... by name. IFC4 and IFC4X3 alike put it fourth, after
    Name, Description and Unit; there is no attribute called `Value`."""
    return getattr(q, q.attribute_name(3))


#: the arithmetic a quantity Formula may use
_FORMULA_OPS = {ast.Add: operator.add, ast.Sub: operator.sub,
                ast.Mult: operator.mul, ast.Div: operator.truediv}

#: the longest Formula read: one from a file someone else wrote is refused
#: past this rather than parsed (ours are a few names long)
FORMULA_MAX_CHARS = 1000


def formula_value(formula: str, values: dict) -> float:
    """A quantity Formula evaluated over {name: value}: names, numbers,
    `+ - * /` and parentheses (`Length * Width * Height`, `EndStation -
    StartStation`, `PathLength * (StartWidth + EndWidth) / 2 * Thickness`).
    Anything else, or a name not in `values`, raises ValueError. Parsed by
    ast and walked here, so nothing in it is run.

    A number is unitless: it is not scaled to the file's units, so `2` in
    `Width / 2` is right in any file, but a constant meant as a length (`Depth
    + 0.5`, half a foot) is wrong in a metre file. A Formula is a file's to
    state, so one that is too long, too deep, too large or not finite
    (`1e309 - 1e309`) is a ValueError too: it fails its own quantity only."""
    if len(formula) > FORMULA_MAX_CHARS:
        raise ValueError(f"formula of {len(formula)} characters: longer than "
                         f"{FORMULA_MAX_CHARS}")
    grammar = (f"formula {formula!r}: not a quantity name, a number, or "
               f"+ - * / ( ) of them")
    try:
        tree = ast.parse(formula, mode="eval")
    except SyntaxError:
        raise ValueError(grammar) from None
    except (RecursionError, MemoryError):
        raise ValueError(f"formula {formula!r}: too deep to read") from None

    def ev(node) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.BinOp) and type(node.op) in _FORMULA_OPS:
            try:
                return _FORMULA_OPS[type(node.op)](ev(node.left), ev(node.right))
            except ZeroDivisionError:
                raise ValueError(f"formula {formula!r}: divides by zero") from None
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if (isinstance(node, ast.Constant) and isinstance(node.value, (int, float))
                and not isinstance(node.value, bool)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise ValueError(f"formula {formula!r}: no quantity {node.id!r} "
                                 f"in the element's sets or its dimensions")
            return values[node.id]
        raise ValueError(f"{grammar} ({ast.unparse(node)!r})")

    try:
        got = ev(tree)
    except (RecursionError, MemoryError):
        raise ValueError(f"formula {formula!r}: too deep to read") from None
    except OverflowError:
        raise ValueError(f"formula {formula!r}: a number too large") from None
    if not math.isfinite(got):
        raise ValueError(f"formula {formula!r}: = {got}, not finite")
    return got


def _dimension_values(product) -> dict:
    """{name: value} of a product's BIMForge_Dimensions numbers (M.2), in
    the file's units: what a Formula may read beside its own set."""
    from bimforge.author.family_dictionary import DIMENSIONS
    out = {}
    for rel in getattr(product, "IsDefinedBy", None) or ():
        pset = getattr(rel, "RelatingPropertyDefinition", None)
        if pset is None or not pset.is_a("IfcPropertySet") or pset.Name != DIMENSIONS:
            continue
        for prop in pset.HasProperties or ():
            nv = getattr(prop, "NominalValue", None)
            if (nv is not None and isinstance(nv.wrappedValue, (int, float))
                    and not isinstance(nv.wrappedValue, bool)):
                out[prop.Name] = float(nv.wrappedValue)
    return out


def _formula_names(formula: str) -> set[str]:
    """The quantity names a Formula reads; none when it does not parse
    (formula_value then says why)."""
    if len(formula) > FORMULA_MAX_CHARS:
        return set()
    try:
        tree = ast.parse(formula, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def _new_set_values(product, tol: float) -> tuple[dict, dict]:
    """({name: value}, {name: its two statements}) over `product`'s
    quantity sets but the old generic two and the body check (M.17: its
    standard set and BIMForge_BaseQuantities): every quantity they state,
    and the names two of them state with values more than `tol` apart."""
    from bimforge.author.standard_qto import BODY_SET, LEGACY_SETS
    values: dict = {}
    where: dict = {}
    clash: dict = {}
    for rel in getattr(product, "IsDefinedBy", None) or ():
        qset = getattr(rel, "RelatingPropertyDefinition", None)
        if (qset is None or not qset.is_a("IfcElementQuantity")
                or qset.Name in LEGACY_SETS or qset.Name == BODY_SET):
            continue
        for q in qset.Quantities or ():
            if not q.is_a("IfcPhysicalSimpleQuantity"):
                continue
            v = quantity_value(q)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            if q.Name not in values:
                values[q.Name], where[q.Name] = v, qset.Name
            elif abs(values[q.Name] - v) > tol * max(abs(values[q.Name]), 1e-12):
                clash[q.Name] = (f"{where[q.Name]} {values[q.Name]:.9g} and "
                                 f"{qset.Name} {v:.9g}")
    return values, clash


def formula_issues(f, tol: float = FORMULA_TOLERANCE) -> list[str]:
    """Every quantity written with a Formula (roadmap M.3) is that formula
    over its element's quantities and BIMForge_Dimensions, as the file
    states them: a reader that recomputes gets the number in the file.

    A formula in one of the new sets (M.17: the class's standard set or
    BIMForge_BaseQuantities) reads both together: the box's Length is in
    the one and its Width and Height in the other. A name the two state
    with values more than `tol` apart fails the formula that reads it. A
    formula in an old generic set (Qto_BaseQuantities,
    Qto_TakeoffBaseQuantities) reads its own set, as before. A set shared
    by several products is checked for each, over that product's sets and
    dimensions, so one that does not hold is named alone."""
    from bimforge.author.standard_qto import LEGACY_SETS
    fail = []
    for qset in f.by_type("IfcElementQuantity"):
        values = {q.Name: quantity_value(q) for q in qset.Quantities
                  if q.is_a("IfcPhysicalSimpleQuantity")}
        for q in qset.Quantities:
            formula = getattr(q, "Formula", None)
            if not formula:
                continue
            products = [o for r in qset.DefinesOccurrence for o in r.RelatedObjects]
            want = quantity_value(q)
            for o in products or [None]:
                owner = o.Name if o is not None else f"#{qset.id()}"
                # the element's dimensions first, then its quantities
                names = _dimension_values(o) if o is not None else {}
                if o is not None and qset.Name not in LEGACY_SETS:
                    pooled, clash = _new_set_values(o, tol)
                else:
                    pooled, clash = values, {}
                names.update(pooled)
                two = sorted(n for n in _formula_names(formula) if n in clash)
                if two:
                    fail.append(f"{owner}: {q.Name} formula {formula} reads "
                                + "; ".join(f"{n}, stated as {clash[n]}"
                                            for n in two))
                    continue
                try:
                    got = formula_value(formula, names)
                    if not math.isfinite(want):
                        raise ValueError(f"= {want}, not finite")
                except ValueError as exc:
                    fail.append(f"{owner}: {q.Name} {exc}")
                    continue
                if abs(got - want) > tol * max(abs(want), 1e-12):
                    fail.append(f"{owner}: {q.Name} {want:.9g} is not its "
                                f"formula {formula} = {got:.9g} (tol {tol:g})")
    return fail


def _ifc_formula_check(model, ifc_path: str,
                       tol: float = FORMULA_TOLERANCE) -> list[str]:
    """formula_issues on the written IFC."""
    import ifcopenshell
    return formula_issues(ifcopenshell.open(str(ifc_path)), tol)


def spatial_issues(f, schema: bool = True, rules: bool = True) -> list[str]:
    """Every storey must be reachable from IfcProject through IfcRelAggregates.

    `rules=False` runs the schema's attribute checks without its WHERE and
    global rules (they need pytest; see `rules_runnable`).

    The check none of the others could be: `ifcopenshell.validate()` returns
    0 issues on a storey with no building and `geom.iterator` builds every
    shape, because products carry ABSOLUTE placements and never traverse the
    spatial tree — so unit scale, georeference round-trip, mesh-vs-analytic
    volume and takeoff coverage all pass on a file no third-party viewer will
    render (issue #132: Site -> Storey with no IfcBuilding opened completely
    empty in Bonsai). Reading the file back with the library that wrote it
    proves nothing about an importer; walking the decomposition the way an
    importer does is the only thing that can.

    Also (#318): every product's container chain reaches the IfcSite, and an
    IFC4X3 file with a facility tree has every facility under the site, every
    part under a facility, no empty part, and a clean ifcopenshell.validate.
    `schema=False` leaves that last to a caller that reports the schema and
    its rules itself (bimforge.bim.validate), so a break is counted once.
    """
    projects = f.by_type("IfcProject")
    if not projects:
        return ["no IfcProject — the file has no spatial root"]

    reached, frontier = set(), [projects[0]]
    while frontier:
        for rel in frontier.pop().IsDecomposedBy or []:
            for child in rel.RelatedObjects:
                if child.id() not in reached:
                    reached.add(child.id())
                    frontier.append(child)

    fail = []
    for storey in f.by_type("IfcBuildingStorey"):
        if storey.id() not in reached:
            fail.append(
                f"spatial tree: storey '{storey.Name}' is not reachable from "
                "IfcProject through IfcRelAggregates — an importer walking "
                "Project -> Site -> Building -> Storey never visits it, so "
                "the model renders empty")
            continue
        parents = [r.RelatingObject for r in storey.Decomposes]
        if not any(p.is_a("IfcBuilding") for p in parents):
            fail.append(
                f"spatial tree: storey '{storey.Name}' decomposes "
                f"{[p.is_a() for p in parents]}, not an IfcBuilding — a "
                "storey decomposes a building and a site contains buildings")
    for rel in f.by_type("IfcRelContainedInSpatialStructure"):
        if rel.RelatingStructure.id() not in reached:
            fail.append(
                f"spatial tree: {len(rel.RelatedElements)} product(s) hang "
                f"off {rel.RelatingStructure.is_a()} "
                f"'{rel.RelatingStructure.Name}', which is not reachable "
                "from IfcProject")
    if f.schema.upper().startswith("IFC4X3"):
        fail += _ifc4x3_facility_check(f, reached, schema=schema, rules=rules)
    fail += _products_reach_site(f)
    return fail


def _ifc_spatial_chain_check(model, ifc_path: str, rules: bool = True,
                             warnings: list | None = None) -> list[str]:
    """spatial_issues on the written IFC. With `rules` False, a note goes to
    `warnings` when the schema's rules would have run on this file."""
    import ifcopenshell
    f = ifcopenshell.open(str(ifc_path))
    if not rules and warnings is not None and _schema_checked(f):
        warnings.append(f"schema rules not run: {NO_PYTEST}")
    return spatial_issues(f, rules=rules)


NO_PYTEST = ("the schema's rules need pytest, which ifcopenshell's rule "
             "executor imports (pip install bimforge[ids])")


def rules_runnable() -> bool:
    """Whether ifcopenshell's rule executor can run: it imports _pytest."""
    try:
        import _pytest  # noqa: F401
    except ImportError:
        return False
    return True


def _schema_checked(f) -> bool:
    """Whether spatial_issues runs the schema on `f` (_ifc4x3_facility_check:
    an IFC4X3 file with a facility other than a building, or a facility part)."""
    return f.schema.upper().startswith("IFC4X3") and bool(
        any(not x.is_a("IfcBuilding") for x in f.by_type("IfcFacility"))
        or f.by_type("IfcFacilityPart"))


def _spatial_chain(rep, model, ifc_path: str) -> None:
    """The spatial chain check, with the schema's rules when they can run.
    Without pytest the attribute pass runs alone and, where the rules would
    have run, the report says so as `est-bim validate` does: the build is not
    stopped by a missing test library, and a check that did not run is never
    a pass."""
    _run_contained(rep, _ifc_spatial_chain_check, model, ifc_path,
                   rules_runnable(), rep.warnings)


#: the json_logger statement types the schema's rules log under (ifcopenshell
#: express.rule_executor); the attribute pass logs as "schema"
RULE_STATEMENT_TYPES = ("entity_rule", "global_rule", "simpletype_rule")


def schema_statements(f, rules: bool = True) -> list[tuple[str, str]]:
    """ifcopenshell.validate's findings in one pass, as (kind, line): kind
    "rule" for a WHERE or global rule's finding (only when `rules`), else
    "schema" (attribute types, cardinalities, inverses). A statement below
    error level is the rule executor saying it could not evaluate a rule (a
    RecursionError): kind "unevaluated", neither a finding nor a pass."""
    import ifcopenshell.validate
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, logger, express_rules=rules)
    out = []
    for stmt in logger.statements:
        if not isinstance(stmt, dict):
            out.append(("schema", str(stmt)))
            continue
        msg = (str(stmt.get("message", "")).strip().splitlines() or [""])[0]
        where = stmt.get("instance") or ""
        what = stmt.get("attribute")      # the rule, or the attribute
        if stmt.get("level", "error") != "error":
            kind = "unevaluated"
        elif stmt.get("type") in RULE_STATEMENT_TYPES:
            kind = "rule"
        else:
            kind = "schema"
        out.append((kind, ": ".join(str(p) for p in (what, where, msg) if p)))
    return out


def schema_issues(f, rules: bool = True) -> list[str]:
    """ifcopenshell.validate's findings, one line each. `rules` adds the
    schema's WHERE and global rules (#94): attribute checks alone pass a
    file that breaks, say, IfcWall.CorrectPredefinedType. A rule that could
    not be evaluated is not a finding."""
    return [line for kind, line in schema_statements(f, rules)
            if kind != "unevaluated"]


#: (entity, attribute) holding a distance along a curve, which
#: buildingSMART's alignment checks require as IfcLengthMeasure, never
#: IfcParameterValue
_CURVE_MEASURES = (("IfcCurveSegment", "SegmentStart"),
                   ("IfcCurveSegment", "SegmentLength"),
                   ("IfcDirectrixCurveSweptAreaSolid", "StartParam"),
                   ("IfcDirectrixCurveSweptAreaSolid", "EndParam"),
                   ("IfcPointByDistanceExpression", "DistanceAlong"))


def alignment_issues(f) -> list[str]:
    """buildingSMART's alignment checks, one line each: the ones its IFC4.3
    sample models are held to (IFC4.3.x-sample-models, test/alignment_tests.py).
    Every layout of an IfcAlignment ends with a zero-length segment (the
    samples' test looks at the horizontal; their files end the vertical and
    cant the same way), every alignment is aggregated to the IfcProject,
    directly or through a parent alignment, and every distance along a curve
    is an IfcLengthMeasure. IFC4 has no IfcAlignment: nothing to find."""
    if f.schema != "IFC4X3":
        return []
    out = []
    for al in f.by_type("IfcAlignment"):
        label = f"IfcAlignment '{al.Name}'"
        for layout in (x for rel in al.IsNestedBy for x in rel.RelatedObjects):
            if not layout.is_a("IfcLinearElement"):
                continue      # an IfcReferent
            segments = [s for rel in layout.IsNestedBy
                        for s in rel.RelatedObjects
                        if s.is_a("IfcAlignmentSegment")]
            if not segments:
                continue
            dp = segments[-1].DesignParameters
            length = (dp.SegmentLength if layout.is_a("IfcAlignmentHorizontal")
                      else dp.HorizontalLength)
            if length != 0.0:
                out.append(f"{label}: {layout.is_a()} ends with a segment of "
                           f"length {length}, not a zero-length one")
        parent, chain = al, []
        while parent.Decomposes:
            parent = parent.Decomposes[0].RelatingObject
            chain.append(parent.is_a())
            if not parent.is_a("IfcAlignment"):
                break
        if not chain or chain[-1] != "IfcProject":
            out.append(f"{label}: not aggregated to the IfcProject "
                       f"(decomposes {' > '.join(chain) or 'nothing'})")
    for entity, attr in _CURVE_MEASURES:
        for inst in f.by_type(entity):
            value = getattr(inst, attr)
            if value is not None and not value.is_a("IfcLengthMeasure"):
                out.append(f"{entity}.{attr}: #{inst.id()} is "
                           f"{value.is_a()}, not IfcLengthMeasure")
    return out


def unhosted_cut_issues(f) -> list[str]:
    """An IfcEarthworksCut that voids no host (#364): a feature subtraction
    must be the RelatedOpeningElement of an IfcRelVoidsElement. The
    validator's "With inverse: VoidsElements ... Not valid" names no element;
    this says which cut is unhosted and what pay-item excavation is. IFC2X3
    and IFC4 have no such entity, and by_type raises on a name the schema
    does not declare, so the schema's own declarations are asked first."""
    from bimforge.author.emit_ifc import _schema_has
    if not _schema_has(f.schema_identifier, "IfcEarthworksCut"):
        return []
    return [f"IfcEarthworksCut {cut.Name!r} ({cut.GlobalId}) voids no host: "
            f"a feature subtraction must be the RelatedOpeningElement of an "
            f"IfcRelVoidsElement. Pay-item excavation is IfcEarthworksElement "
            f"with ObjectType EXCAVATION — emit_ifc writes an unhosted cut "
            f"that way."
            for cut in f.by_type("IfcEarthworksCut")
            if not getattr(cut, "VoidsElements", None)]


def _ifc4x3_facility_check(f, reached, schema: bool = True,
                           rules: bool = True) -> list[str]:
    """The IFC4X3 facility tree (#318): every facility hangs off the IfcSite,
    every facility part off a facility, and no part is empty — then the file
    must pass ifcopenshell.validate (the 4X3 path writes entities and
    enumerations the IFC4 path never touches, e.g. the REQUIRED
    IfcFacilityPart.UsageType), unless `schema` is False."""
    fail = []
    facilities = [x for x in f.by_type("IfcFacility")
                  if not x.is_a("IfcBuilding")]
    parts = f.by_type("IfcFacilityPart")
    for fac in facilities:
        parents = [r.RelatingObject for r in fac.Decomposes]
        if fac.id() not in reached or not any(
                p.is_a("IfcSite") or p.is_a("IfcFacility") for p in parents):
            fail.append(
                f"spatial tree: {fac.is_a()} '{fac.Name}' does not decompose "
                "an IfcSite reachable from IfcProject")
    for part in parts:
        parents = [r.RelatingObject for r in part.Decomposes]
        if part.id() not in reached or not any(
                p.is_a("IfcFacility") or p.is_a("IfcFacilityPart")
                for p in parents):
            fail.append(
                f"spatial tree: {part.is_a()} '{part.Name}' does not decompose "
                "a facility reachable from IfcProject")
        contains = any(r.RelatedElements for r in part.ContainsElements or ())
        children = any(r.RelatedObjects for r in part.IsDecomposedBy or ())
        if not (contains or children):
            fail.append(
                f"spatial tree: {part.is_a()} '{part.Name}' is empty — a part "
                "that contains nothing is a navigation dead end")
    if schema and (facilities or parts):
        issues = schema_issues(f, rules)
        fail += [f"ifcopenshell.validate: {msg}" for msg in issues[:20]]
        if len(issues) > 20:
            fail.append(f"ifcopenshell.validate: ... {len(issues) - 20} more")
    return fail


def _products_reach_site(f) -> list[str]:
    """Every non-spatial product's container chain must reach the IfcSite.

    An element is placed in the tree by containment (IfcRelContainedIn-
    SpatialStructure), by aggregation into another product (assembly
    members), by nesting, or, for an opening, by the element it voids. Walk
    those links upward the way an importer resolves a product's location; a
    product whose walk never meets an IfcSite is invisible in a tree-driven
    outliner even though it renders.

    The one other legal end is the IfcProject, reached THROUGH a positioning
    element: IFC4.3 aggregates a top-level IfcAlignment to the project
    (concept template 4.1.4.1.1), and its layouts, segments and referents
    nest under it (#332)."""
    fail, bad = [], []
    for p in f.by_type("IfcProduct"):
        if p.is_a("IfcSpatialElement") or p.is_a("IfcSite"):
            continue
        node, seen, positioned = p, set(), False
        while node is not None and not node.is_a("IfcSite"):
            positioned = positioned or node.is_a("IfcPositioningElement")
            if positioned and node.is_a("IfcProject"):
                break
            if node.id() in seen:
                node = None
                break
            seen.add(node.id())
            nxt = None
            for attr, end in (("ContainedInStructure", "RelatingStructure"),
                              ("Decomposes", "RelatingObject"),
                              ("Nests", "RelatingObject"),
                              ("VoidsElements", "RelatingBuildingElement")):
                rels = getattr(node, attr, None) or ()
                if rels:
                    nxt = getattr(rels[0], end)
                    break
            node = nxt
        if node is None:
            bad.append(f"{p.is_a()} '{p.Name}'")
    if bad:
        fail.append(
            f"spatial tree: {len(bad)} product(s) have no container chain to "
            f"the IfcSite: {', '.join(bad[:10])}"
            + (f" ... {len(bad) - 10} more" if len(bad) > 10 else ""))
    return fail


def _map_coverage_check(model, map_path: str) -> list[str]:
    import yaml
    doc = yaml.safe_load(Path(map_path).read_text(encoding="utf-8")) or {}
    map_codes = set(doc.get("codes") or {})
    model_codes = set(model.codes_used())
    fail = []
    if map_codes != model_codes:
        missing = sorted(model_codes - map_codes)
        extra = sorted(map_codes - model_codes)
        if missing:
            fail.append(f"takeoff map is missing model codes {missing}")
        if extra:
            fail.append(f"takeoff map carries codes no element uses {extra}")
    return fail


def _dxf_sanity_check(model, dxf_path: str) -> list[str]:
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    n = sum(1 for _ in doc.modelspace())
    if n == 0:
        return [f"{dxf_path}: DXF modelspace is empty"]
    return []


def _ifc_solid_body_check(model, ifc_path: str) -> list[str]:
    """Every element's rendered body is what it says it is (Element.body).

    "solid": one closed manifold shell. "solids": closed manifold shells,
    any number, none touching another. "surface": exempt. Reads the file the
    way a viewer draws it (the geometry iterator, all of a product's items
    merged), so it sees what Blender/Bonsai render and what a section cuts:
    an open surface, a crack, faces stacked on faces, boxes touching boxes.
    """
    from bimforge.bim.ifc_mesh import solid_bodies
    body = {el.name: el.body for el in model.elements}
    out = []
    for info in sorted(solid_bodies(ifc_path).values(),
                       key=lambda i: i["name"]):
        kind = body.get(info["name"], "solid")
        t = info["topology"]
        if kind == "surface" or t["triangles"] == 0:
            continue
        why = []
        if t["open_edges"]:
            why.append(f"{t['open_edges']} open edges")
        if t["nonmanifold_edges"]:
            why.append(f"{t['nonmanifold_edges']} edges shared by 3+ faces")
        if t.get("nonmanifold_vertices"):
            why.append(f"{t['nonmanifold_vertices']} points where bodies touch")
        if t.get("empty_components"):
            why.append(f"{t['empty_components']} pieces enclosing no volume")
        if kind == "solid" and t["components"] > 1:
            why.append(f"{t['components']} separate pieces")
        if why:
            out.append(f"{info['name']} ({info['ifc_class']}): not a "
                       f"{'solid body' if kind == 'solid' else 'set of solids'}"
                       f" - {', '.join(why)}")
    return out


SOLID_BODY_MODES = ("warn", "error", "off")


def configure_solid_bodies(model, spec: dict) -> None:
    """Apply a spec's solid-body settings to `model`:

        gate:   {solid_bodies: error}           # warn (default) | error | off
        bodies: [{match: "^existing-grade", body: surface},
                 {match: "sheet pile run", body: solids}]

    `bodies` rules are element-name regexes, first match wins, and only set
    an element still at the default "solid" (a family's own declaration
    stands). Shared by `est-bim build` and bid-side build scripts."""
    import re
    from bimforge.author.model import BODY_KINDS
    mode = str((spec.get("gate") or {}).get("solid_bodies", "warn")).lower()
    if mode not in SOLID_BODY_MODES:
        raise ValueError(f"gate.solid_bodies {mode!r} must be one of "
                         f"{SOLID_BODY_MODES}")
    model.solid_body_gate = mode
    rules = []
    for r in spec.get("bodies") or ():
        if r.get("body") not in BODY_KINDS:
            raise ValueError(f"bodies: {r!r}: body must be one of {BODY_KINDS}")
        rules.append((re.compile(r["match"]), r["body"]))
    for el in model.elements:
        if el.body != "solid":
            continue
        for rx, kind in rules:
            if rx.search(el.name):
                el.body = kind
                break


OVERLAP_MODES = ("warn", "error", "off")
#: Overlap findings the post gate lists before it summarises the rest
OVERLAP_LINE_CAP = 25


def configure_overlaps(model, spec: dict) -> None:
    """Apply a spec's overlap settings (G.2) to `model`:

        gate: {overlaps: warn,                     # warn (default) | error | off
               overlaps_allow: [["^HW2 ", "^HW3 "]]}  # names that may overlap

    YAML reads an unquoted `off` as false: false is "off".
    """
    import re
    g = spec.get("gate") or {}
    raw = g.get("overlaps", "warn")
    mode = "off" if raw is False else str(raw).lower()
    if mode not in OVERLAP_MODES:
        raise ValueError(f"gate.overlaps {mode!r} must be one of "
                         f"{OVERLAP_MODES}")
    pairs = g.get("overlaps_allow") or ()
    if not isinstance(pairs, (list, tuple)):
        raise ValueError("gate.overlaps_allow must be a list of "
                         "[regex, regex] pairs")
    allow = []
    for pair in pairs:
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            raise ValueError(f"gate.overlaps_allow: {pair!r} must be two "
                             f"element-name regexes")
        for p in pair:
            if not isinstance(p, str):
                raise ValueError(f"gate.overlaps_allow: {p!r} is not a "
                                 f"string")
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(f"gate.overlaps_allow: {p!r}: {exc}") from exc
        allow.append((str(pair[0]), str(pair[1])))
    model.overlap_gate = mode
    model.overlap_allow = allow


def _model_solid(el):
    """The element's body as one model-frame manifold3d solid (feet), from
    its own dicts: the stand-in for an exact sweep the IFC reader cannot
    close (IfcOpenShell#9820)."""
    from bimforge.author.emit_ifc import body_dicts
    from bimforge.author.manifold_solids import solid_of
    solid = solid_of([d for ds in body_dicts(el) for d in ds])
    if el.bearing_deg:
        solid = solid.rotate((0.0, 0.0, float(el.bearing_deg)))
    if el.x_ft or el.y_ft or el.z_ft:
        solid = solid.translate((el.x_ft, el.y_ft, el.z_ft))
    return solid


def _ifc_overlap_check(model, ifc_path: str, notes: list) -> list[str]:
    """Two materials in one place (G.2, bimforge.bim.overlap) in the file
    just written: the overlap findings. Each exact sweep is measured on the
    model's own mesh (keyed by its GlobalId); one whose model body does not
    close is not measured. An element the model says is a surface has no
    volume and is left out. The not-measured lines go on `notes`: they are
    never a failure."""
    import ifcopenshell

    from bimforge.bim.overlap import describe, ifc_overlaps, not_measured_line
    f = ifcopenshell.open(str(ifc_path))
    surfaces = {el.name for el in model.elements if el.body == "surface"}
    exclude = {p.GlobalId for p in f.by_type("IfcElement")
               if p.Name in surfaces}
    replace = {}
    for p in _exact_sweeps(f, "IfcElement"):
        if p.GlobalId in exclude:
            continue
        try:
            el = model.element(p.Name)
        except KeyError:
            continue                    # not the model's: the reader's
        try:
            replace[p.GlobalId] = _model_solid(el)
        except ValueError as exc:
            notes.append(not_measured_line(p.Name,
                                           f"no closed model body ({exc})"))
            exclude.add(p.GlobalId)
    found, unmeasured = ifc_overlaps(f, k=model.ctx.ft_to_m,
                                     allow=model.overlap_allow,
                                     replace=replace, exclude=exclude)
    notes.extend(not_measured_line(n, why) for n, why in unmeasured)
    return [describe(o) for o in found]


#: the line counting the findings past the cap: validate lists them, but it
#: does not read the spec, so it lists the pairs the spec allows too
MORE_FOUND = ("overlap: {n} more (est-bim validate --json lists them, "
              "without the spec's allow-list)")
#: the line counting the elements not measured past the cap
MORE_UNMEASURED = "overlap: {n} more not measured"


def _capped(lines: list, more: str = MORE_FOUND,
            cap: int = OVERLAP_LINE_CAP) -> list:
    """The first `cap` overlap lines and one line (`more`) counting the
    rest."""
    if len(lines) <= cap:
        return list(lines)
    return lines[:cap] + [more.format(n=len(lines) - cap)]


def _run_contained(rep: GateReport, chk, *args) -> None:
    """Run one post-check; a RAISE becomes a failure entry instead of
    propagating. An uncontained exception would bypass delete_outputs and
    leave unverified outputs on disk — the delete-on-fail contract must hold
    even when a check crashes rather than politely returning failures."""
    try:
        rep.extend(chk(*args))
    except Exception as exc:
        name = getattr(chk, "__name__", repr(chk))
        rep.failures.append(f"{name} raised: {exc!r}")
    rep.checks_run += 1


def _terrain_carves(model):
    """(element name, provenance) of each TERRAIN element whose carve check
    (G.5) was asked for."""
    from bimforge.terrain.attach import is_terrain
    for el in model.elements:
        geom = el.geometry if isinstance(el.geometry, dict) else {}
        prov = geom.get("provenance") or {}
        if is_terrain(el) and prov.get("CarveStatus", "not asked") != "not asked":
            yield el.name, prov


def _terrain_carve_check(model, tol: float = MESH_TOLERANCE) -> list[str]:
    """A finished carve check (G.5): the existing ground the cuts take out
    together is what they take out cut by cut. They differ where cuts
    overlap, so their volumes count that ground twice, or where the boolean
    went wrong."""
    fail = []
    for name, prov in _terrain_carves(model):
        if prov["CarveStatus"] != "carved":
            continue
        together = float(prov["CarveRemovedVolume"])
        each = float(prov["CarveCutsVolume"])
        if abs(together - each) > tol * max(abs(each), 1.0):
            fail.append(f"{name}: the cuts take out {together:.1f} units^3 of "
                        f"existing ground together but {each:.1f} cut by cut "
                        "(cuts overlapping, or a failed boolean)")
    return fail


def _plan_outline(el):
    """The plan outline of a ground surface's mesh, model frame feet: the
    union of its triangles seen from above, placed as the element is."""
    import shapely
    th = math.radians(el.bearing_deg or 0.0)
    c, s = math.cos(th), math.sin(th)
    v = el.geometry["verts"]
    pts = [(x * c - y * s + el.x_ft, x * s + y * c + el.y_ft)
           for x, y, _z in v]
    tris = [shapely.Polygon([pts[a], pts[b], pts[d]])
            for a, b, d in el.geometry["tris"]]
    return shapely.union_all([t for t in tris if t.area > 0.0])


def _terrain_overlap_notes(model, tol: float = 1e-6) -> list[str]:
    """Each two TERRAIN elements whose plan outlines overlap, by name. A
    model may hold several (one per source); they are never merged, so
    where two cover the same ground a reader sees two existing grounds
    there. Outlines that only touch along an edge do not overlap; `tol` is
    the least shared area, square feet, that does."""
    from bimforge.terrain.attach import is_terrain
    ground = [el for el in model.elements
              if is_terrain(el) and isinstance(el.geometry, dict)
              and el.geometry.get("tris")]
    if len(ground) < 2:
        return []
    outlines = [(el.name, _plan_outline(el)) for el in ground]
    notes = []
    for i, (a, pa) in enumerate(outlines):
        for b, pb in outlines[i + 1:]:
            shared = pa.intersection(pb).area
            if shared > tol:
                notes.append(f"{a!r} and {b!r}: two TERRAIN elements cover "
                             f"the same ground ({shared:.1f} sq ft in plan); "
                             "they are not merged")
    return notes


def _terrain_carve_notes(model) -> list[str]:
    """A carve check that did not finish (G.5): the ground ships as it
    always does, unchecked, and the provenance says why."""
    return [f"{name}: terrain carve check {prov['CarveStatus']}"
            + (f" ({prov['CarveReason']})" if prov.get("CarveReason") else "")
            for name, prov in _terrain_carves(model)
            if prov["CarveStatus"] != "carved"]


def _sweeps_on_a_line(model) -> bool:
    from bimforge.author.emit_alignment import model_alignments
    try:
        return bool(model_alignments([model]))
    except Exception:                      # a geometry the scan cannot read
        return False


def _ifc_alignment_check(model, ifc_path) -> list[str]:
    """Every alignment the model is built on reads back from the IFC onto
    the model's own line (plan and profile), and every spec-placed anchor
    lands where the spec put it."""
    from bimforge.author.placement import ifc_alignment_problems
    return ifc_alignment_problems(model, ifc_path)


def run_post(model, outputs: dict, paycodes=None,
             mesh_tol: float = MESH_TOLERANCE,
             extra_checks=()) -> GateReport:
    """Verify written outputs; on failure DELETE them all and report.

    `outputs`: {"ifc": path|None, "dxf": path|None, "takeoff_map": path|None,
    "qto": path|None, "step": path|None} — whatever was written.
    """
    rep = GateReport()
    if outputs.get("ifc"):
        with quiet_stdout():
            _run_contained(rep, _ifc_mesh_check, model, outputs["ifc"],
                           mesh_tol)
        _spatial_chain(rep, model, outputs["ifc"])
        _run_contained(rep, _ifc_representation_type_check, model,
                       outputs["ifc"])
        _run_contained(rep, _ifc_formula_check, model, outputs["ifc"])
        _run_contained(rep, _ifc_exact_sweep_check, model, outputs["ifc"],
                       mesh_tol)
        _run_contained(rep, _ifc_exact_revolution_check, model,
                       outputs["ifc"])
        if getattr(model, "alignments", None) or _sweeps_on_a_line(model):
            # the IFC's alignments and spec-placed anchors against the model
            # (bimforge.author.placement.ifc_alignment_problems)
            _run_contained(rep, _ifc_alignment_check, model, outputs["ifc"])
        mode = getattr(model, "solid_body_gate", "warn")
        if mode != "off":
            with quiet_stdout():
                probe = GateReport()
                _run_contained(probe, _ifc_solid_body_check, model,
                               outputs["ifc"])
            rep.checks_run += probe.checks_run
            (rep.failures if mode == "error" else rep.warnings).extend(
                probe.failures)
        omode = getattr(model, "overlap_gate", "warn")
        if omode != "off":
            try:
                import manifold3d  # noqa: F401
            except ImportError:
                rep.warnings.append("overlap check not run: it needs "
                                    "manifold3d (pip install "
                                    "'bimforge[terrain]')")
            else:
                probe, notes = GateReport(), []
                with quiet_stdout():
                    _run_contained(probe, _ifc_overlap_check, model,
                                   outputs["ifc"], notes)
                rep.checks_run += probe.checks_run
                (rep.failures if omode == "error" else rep.warnings).extend(
                    _capped(probe.failures))
                # not measured: never a failure
                rep.warnings.extend(_capped(notes, MORE_UNMEASURED))
    if any(_terrain_carves(model)):
        _run_contained(rep, _terrain_carve_check, model)
        rep.warnings.extend(_terrain_carve_notes(model))
    rep.warnings.extend(_terrain_overlap_notes(model))
    if outputs.get("takeoff_map"):
        _run_contained(rep, _map_coverage_check, model, outputs["takeoff_map"])
    if outputs.get("dxf"):
        _run_contained(rep, _dxf_sanity_check, model, outputs["dxf"])
    for chk in tuple(extra_checks):
        _run_contained(rep, chk, model, outputs)
    if not rep.passed:
        delete_outputs(outputs)
    return rep


def delete_outputs(outputs: dict) -> None:
    for path in outputs.values():
        if path and Path(path).exists():
            Path(path).unlink()
