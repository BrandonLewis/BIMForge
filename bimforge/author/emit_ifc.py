"""IFC emitter (spec §1/§2): ifcopenshell.api, extending dxf2bim's pattern.

* georef REQUIRED from ProjectContext (`allow_local=True` is the explicit
  opt-out — the rebar-pilot regression made local-only-by-accident a named bug);
* quantities with the L x W invariant: Height is the VOLUME-EQUIVALENT
  mean height (volume/area) and Length x Width == GrossArea exactly (except
  UPRIGHT_CLASSES, whose Length is a declared pay length up out of the plan
  footprint and whose Height is the plan side across Width), so a downstream
  count x L x W x H reproduces GrossVolume to the last decimal
  (bridge-pilot `_plan_dims_ft` / `base_quantities`, ported), each in the
  class's standard set or BIMForge_BaseQuantities by
  `bimforge.author.standard_qto` (M.17); the old generic
  Qto_BaseQuantities, written beside them through 0.1.135, is not
  written from 0.1.136;
* BidSchedule classification references, one IfcClassificationReference per
  code, associating ALL that code's products (multi-code elements carry one
  association per code — IFC4X3 permits it; the reader has been multi-code
  since 0.1.33);
* openings as IfcOpeningElement voids; assemblies as IfcElementAssembly;
* deterministic GUIDs from ProjectContext (elements by guid_key; every other
  IfcRoot swept afterward in file order) and a pinned header timestamp, so a
  rebuild of an unchanged model is byte-identical;
* presentation styling (IfcSurfaceStyle / IfcPresentationLayerAssignment /
  IfcMaterial) from `bimforge.author.ifc_styles` — presentation-only: it must
  never affect geometry, GUIDs, quantities, or determinism.
"""
from __future__ import annotations

import math
import sys
import warnings

import numpy as np

from bimforge.author.alignment import poly_area
from bimforge.author.model import ElementRef
from bimforge.bim import fills
from bimforge.author.ifc_styles import (material_category, resolve_surface,
                                        sanitize_pack)
from bimforge.author.paycodes import classification_source
from bimforge.author.standard_qto import place, write_set
from bimforge.author.primitives import (
    ARC_SEGMENTS, equal_area_polygon_radius, exact_of,
    taper_prism_triangles)
from bimforge.cad.stylepack import resolve_style_pack

BUILD_STAMP = "2026-08-15T12:00:00"


class GeoreferenceError(ValueError):
    pass


class DuplicateGuidError(ValueError):
    """Two elements resolve to the same GlobalId.

    `StructureModel.add` dedupes elements by NAME only; an explicit
    `guid_key` override on two differently-named elements collides silently
    and corrupts the IFC (two products would claim one GlobalId). Verified
    BEFORE any ifcopenshell write.
    """


# --------------------------------------------------------------- quantities
#: length:width above which `width` is really a section thickness, not a
#: plan-rectangle side (#180). Cosmetic threshold — no pay measure reads Length
#: on such an element — kept generous so an honest long-thin run never trips it.
_THICKNESS_ASPECT = 500.0


def _is_thickness_aspect(length: float, width: float) -> bool:
    """True when the length:width ratio is so extreme that `width` can only be a
    section thickness, not a side of the plan/face rectangle (#180)."""
    return length > 0.0 and width > 0.0 and length / width > _THICKNESS_ASPECT


def _rectangle_from_perimeter(area_ft2: float, perim_ft: float):
    """The rectangle with this area AND perimeter, or None if none exists
    (footprint too squat for a real solution). Exact for a true rectangle."""
    half = perim_ft / 2.0
    disc = half * half - 4.0 * area_ft2
    if disc > 0.0:
        root = math.sqrt(disc)
        w = (half - root) / 2.0
        if w > 1e-9:
            return (area_ft2 / w, w)
    return None


def plan_dims_ft(el, area_ft2: float, perim_ft: float):
    """(length, width) in feet whose PRODUCT IS THE PLAN AREA, exactly.

    Width comes from a known section (`dims_ft` on the geometry, or explicit
    width_ft) when available; otherwise from the rectangle with this
    footprint's own area AND perimeter (exact for a rectangle, close for a
    slightly curved strip); footprints too squat for a real solution fall
    back to a square of the same area. (bridge-pilot port.)

    But `width_ft` is the SOLID's section width — a valid plan-rectangle side
    only when `area_sf` is the footprint. When `area_sf` is a FACE, dividing it
    by the section thickness invents an absurd Length (#180: a 15 ft lagging bay
    reported 253 ft). When width_ft is that extreme it is discarded for a real
    plan side — `length_ft` when the element carries one (recovering the true
    face rectangle), else the area+perimeter rectangle solve. If neither yields
    a better rectangle the original (length, width) is kept, so a genuine
    long-thin run is never regressed to a square (the square fallback above
    applies only when width_ft is absent entirely). Either way Length x Width
    still equals the area, and no phantom length is emitted.
    """
    width = el.quantities.get("width_ft")
    if width is None:
        dims = getattr(el.geometry, "dims_ft", None)
        if dims is not None:
            width = abs(dims[1])
    if width and width > 1e-9:
        length = area_ft2 / width
        if not _is_thickness_aspect(length, width):
            return (length, width)
        # width_ft is a section thickness, not a plan side (#180). Warn, then
        # override it ONLY when we have a concretely better rectangle — a real
        # plan side (length_ft) or a valid area+perimeter solve — so a genuine
        # long-thin run (no length_ft, squat/absent perimeter) is NOT regressed
        # to a meaningless square; it keeps its (length, width).
        _warn_if_width_is_a_thickness(el, area_ft2, length, width)
        length_ft = el.quantities.get("length_ft")
        if length_ft and length_ft > 1e-9:
            w = area_ft2 / length_ft
            if not _is_thickness_aspect(length_ft, w):
                return (length_ft, w)      # recovers the true face rectangle
        rect = _rectangle_from_perimeter(area_ft2, perim_ft)
        if rect is not None and not _is_thickness_aspect(*rect):
            return rect
        return (length, width)
    rect = _rectangle_from_perimeter(area_ft2, perim_ft)
    if rect is not None:
        return rect
    side = math.sqrt(area_ft2) if area_ft2 > 0.0 else 0.0
    return (side, side)


def _style_name(appear: dict, key: str | None) -> str:
    """A name a human reads in a viewer's style list.

    The material first (what the thing IS), else the layer or class it
    resolved on. The old `surf-0.75-0.73-0.68-0.0` told a reader nothing and
    changed whenever a colour was tuned.
    """
    return appear.get("material") or key or "Surface"


def _colour_or_factor_attr(v):
    """A palette's factor-or-rgb (ifc_styles._colour_or_factor) as the
    IfcColourOrFactor attribute style.add_surface_style takes."""
    if isinstance(v, list):
        return {"Name": None, "Red": v[0], "Green": v[1], "Blue": v[2]}
    return float(v)


def _surface_style(run, f, cache: dict, appear: dict, key: str | None):
    """The cached IfcSurfaceStyle for one resolved appearance.

    IfcSurfaceStyleRendering when the appearance carries EITHER finish field
    (it is a SUBTYPE of IfcSurfaceStyleShading, so every reader that handled
    the old flat style still does), otherwise plain shading exactly as before.
    Cached on the full appearance so two entries that differ only in finish do
    not collapse onto one style.
    """
    name = _style_name(appear, key)
    diffuse, spec_colour = appear.get("diffuse"), appear.get("specular_colour")
    skey = (name, tuple(appear["rgb"]), appear["transparency"],
            appear.get("reflectance"), appear.get("specular"),
            tuple(diffuse) if isinstance(diffuse, list) else diffuse,
            tuple(spec_colour) if isinstance(spec_colour, list) else spec_colour)
    style = cache.get(skey)
    if style is not None:
        return style
    colour = {"Name": None, "Red": appear["rgb"][0],
              "Green": appear["rgb"][1], "Blue": appear["rgb"][2]}
    attrs = {"SurfaceColour": colour, "Transparency": appear["transparency"]}
    ifc_class = "IfcSurfaceStyleShading"
    # EITHER finish field promotes to rendering: they are documented as
    # independently optional, so a specular set without a reflectance method
    # must not be silently dropped. ReflectanceMethod is mandatory on the
    # entity, and NOTDEFINED is what the enum provides for exactly this.
    if (appear.get("reflectance") or appear.get("specular") is not None
            or diffuse is not None or spec_colour is not None):
        ifc_class = "IfcSurfaceStyleRendering"
        attrs["ReflectanceMethod"] = appear.get("reflectance") or "NOTDEFINED"
        attrs["DiffuseColour"] = (_colour_or_factor_attr(diffuse)
                                  if diffuse is not None
                                  else 1.0 - float(appear["transparency"]))
        if spec_colour is not None:
            attrs["SpecularColour"] = _colour_or_factor_attr(spec_colour)
        if appear.get("specular") is not None:
            attrs["SpecularHighlight"] = {
                "IfcSpecularRoughness": float(appear["specular"])}
    style = run("style.add_style", f, name=name)
    run("style.add_surface_style", f, style=style,
        ifc_class=ifc_class, attributes=attrs)
    cache[skey] = style
    return style


def _note_category(seen: dict, appear: dict, el) -> None:
    """Record the IfcMaterial.Category of `el`'s material (#65), the first
    element that uses a material deciding; a later element that would give
    it another category is warned about, not obeyed."""
    name = appear["material"]
    cat = material_category(name, el.material_category, appear.get("category"))
    if name not in seen:
        seen[name] = (cat, el.name)
    elif cat != seen[name][0]:
        warnings.warn(
            f"material {name!r}: {el.name!r} gives category {cat!r}, but "
            f"{seen[name][1]!r} already gave {seen[name][0]!r} - one material "
            f"has one IfcMaterial.Category; keeping {seen[name][0]!r}",
            UserWarning, stacklevel=2)


def _warn_if_width_is_a_thickness(el, area_ft2: float, length: float,
                                  width: float) -> None:
    """Flag a `width_ft` that is a SECTION thickness, not a plan-rectangle side.

    `width_ft` serves two masters: the gate's `count x L x W x H == volume`
    invariant wants the solid's section width, while `plan_dims_ft` wants a
    side of the plan rectangle. They agree for a run-shaped solid whose
    `area_sf` IS its footprint, and disagree whenever `area_sf` is a FACE and
    `width_ft` a thickness - dividing one by the other reports a Length nobody
    could build (seen in the field as Length = 1,066 ft on a 22 sf covering
    whose width_ft was a 1/4" skin, and 253 ft on a 15 ft bay of lagging).

    Deliberately just the aspect ratio. Comparing `area_sf` against the
    element's own plan footprint sounds sharper and is not: a face area with a
    correct face width trips it too, and a guard that cries wolf gets muted.
    Cosmetic either way - no pay measure reads Length on such an element - so
    warn and carry on.
    """
    if _is_thickness_aspect(length, width):
        warnings.warn(
            f"{el.name}: width_ft {width:g} ft gives Length {length:,.0f} ft "
            f"on {area_ft2:,.1f} sf - width_ft should be a side of the plan "
            f"rectangle, not a section thickness", UserWarning, stacklevel=3)


#: classes whose declared length_ft runs up out of a plan footprint, so the
#: footprint is not Length x Width (base_quantities)
UPRIGHT_CLASSES = frozenset({"IfcPile", "IfcColumn"})


def base_quantities(el, ft_to_m: float):
    """[(ifc entity, quantity name, SI value)] for one element.

    The NAMES are the API — `bimforge.bim.ifc_takeoff` and a takeoff map's
    `measure:` key on exactly these strings — so emit ALL of them and let the
    map choose (the sample-bridge gap-#1 lesson: one measure per element is not
    enough).
    """
    q = el.quantities
    out = [("IfcQuantityCount", "Count", float(int(q.get("count", 1) or 1)))]
    vol_cf = q.get("volume_cf")
    if vol_cf is not None:
        out.append(("IfcQuantityVolume", "GrossVolume", vol_cf * ft_to_m ** 3))
    area = q.get("area_sf")
    base = getattr(el.geometry, "base", None)
    if area is None and base:
        area = poly_area(base)
    if area is None and q.get("length_ft") and q.get("width_ft"):
        # A swept member (SectionPrism, tube) declares its pay length and
        # section width but carries no footprint (#371): the footprint IS
        # L x W, which keeps Length x Width == GrossArea and makes Height the
        # volume-equivalent mean height of the run.
        area = q["length_ft"] * q["width_ft"]
    if area:
        perim = q.get("perimeter_ft")
        if perim is None and base:
            perim = sum(math.dist(base[i], base[(i + 1) % len(base)])
                        for i in range(len(base)))
        perim = perim or 4.0 * math.sqrt(area)
        h_ft = (vol_cf / area) if vol_cf else q.get("height_ft", 0.0) or 0.0
        length_ft, width_ft = plan_dims_ft(el, area, perim)
        # A declared length_ft is the payment length and beats one derived from
        # area+perimeter: a swept member (SectionPrism/tube) whose area_sf is a
        # CROSS-SECTION, not a plan footprint, must not have that section area
        # override its stated LF pay line (#252). Recompute width from the area
        # so the L x W == GrossArea invariant (check_lxw_volume) still holds:
        # width becomes the mean width implied by the footprint and pay length.
        # An UPRIGHT class (UPRIGHT_CLASSES: a pile, a column) is the
        # exception: its area is a plan footprint and its declared length runs
        # up out of that plan, so dividing the footprint by it gives no width
        # at all (a 2 ft pile 22.25 ft long came out 0.14 ft wide). It keeps
        # the declared Length (the pile's pay length, which
        # Qto_PileBaseQuantities.Length copies and the takeoff reads first)
        # and takes its Width from the plan rectangle. L x W == GrossArea does
        # not hold for these classes, and V / GrossArea is the length again,
        # so their Height is the plan side across Width instead (V over
        # L x W): L x W x H == GrossVolume holds for them as for the rest.
        declared = q.get("length_ft")
        if declared is not None:
            length_ft = declared
            if length_ft and el.ifc_class not in UPRIGHT_CLASSES:
                width_ft = area / length_ft
            elif length_ft and width_ft:
                h_ft = (vol_cf / (length_ft * width_ft) if vol_cf
                        else area / width_ft)
        out.append(("IfcQuantityArea", "GrossArea", area * ft_to_m ** 2))
        out.append(("IfcQuantityLength", "Perimeter", perim * ft_to_m))
        out.append(("IfcQuantityLength", "Height", h_ft * ft_to_m))
        out.append(("IfcQuantityLength", "Length", length_ft * ft_to_m))
        out.append(("IfcQuantityLength", "Width", width_ft * ft_to_m))
    else:
        for name, key in (("Length", "length_ft"), ("Width", "width_ft"),
                          ("Height", "height_ft")):
            if q.get(key) is not None:
                out.append(("IfcQuantityLength", name, q[key] * ft_to_m))
    if q.get("section_sf") is not None:
        out.append(("IfcQuantityArea", "CrossSectionArea",
                    q["section_sf"] * ft_to_m ** 2))
    if q.get("surface_sf") is not None:
        out.append(("IfcQuantityArea", "OuterSurfaceArea",
                    q["surface_sf"] * ft_to_m ** 2))
    w = el.weight_lb
    if w is not None:
        out.append(("IfcQuantityWeight", "GrossWeight", w * 0.45359237))  # kg
    return out


#: Element.psets measure -> (IFC measure type, power of ft_to_m)
_PSET_MEASURES = {"length": ("IfcLengthMeasure", 1),
                  "area": ("IfcAreaMeasure", 2),
                  "volume": ("IfcVolumeMeasure", 3)}


#: The measure types a (measure, value) pair may become where a template
#: types the property (#212): the generic measure and its narrower kinds.
_PSET_MEASURE_KINDS = {
    "length": {"IfcLengthMeasure", "IfcPositiveLengthMeasure",
               "IfcNonNegativeLengthMeasure"},
    "area": {"IfcAreaMeasure"},
    "volume": {"IfcVolumeMeasure"},
}


def _pset_template(f, pset_name):
    """buildingSMART's template for `pset_name` on `f`'s schema, or None (a
    project set, or a standard set the schema lacks)."""
    if not pset_name:
        return None
    import ifcopenshell.util.pset
    return ifcopenshell.util.pset.get_template(f.schema).get_by_name(pset_name)


def _pset_properties(f, props: dict, ft_to_m: float,
                     pset_name: str | None = None) -> dict:
    """An Element.psets set as pset.edit_pset takes it: a (measure, value)
    pair, the value in the feet domain, becomes a typed measure in the
    file's metres; anything else is passed as it is.

    Where `pset_name` has a buildingSMART template (a Pset_*Common set), a
    pair becomes the property's own PrimaryMeasureType, so the narrower
    IfcPositiveLengthMeasure or IfcNonNegativeLengthMeasure the template
    declares is written, not the generic measure (#212, buildingSMART
    PSE001); a name the template does not define, a measure of the wrong
    kind, or a value outside the type's range raises. A project set keeps
    the generic measures."""
    template = _pset_template(f, pset_name)
    declared = ({p.Name: p for p in template.HasPropertyTemplates or ()}
                if template is not None else None)
    out = {}
    for name, value in props.items():
        if declared is not None and name not in declared:
            raise ValueError(
                f"{pset_name} has no property {name!r} (its template "
                f"defines {', '.join(sorted(declared))}); a project property "
                f"goes in a set of the project's own name")
        if isinstance(value, tuple):
            measure, x = value
            if measure not in _PSET_MEASURES:
                raise ValueError(f"property {name}: measure {measure!r} is "
                                 f"not one of {sorted(_PSET_MEASURES)}")
            ent, power = _PSET_MEASURES[measure]
            si = round(float(x) * ft_to_m ** power, 9)
            if declared is not None:
                primary = getattr(declared[name], "PrimaryMeasureType", None)
                if primary not in _PSET_MEASURE_KINDS[measure]:
                    raise ValueError(
                        f"{pset_name}.{name} is an {primary}, not a "
                        f"{measure} measure")
                if primary == "IfcPositiveLengthMeasure" and not si > 0:
                    raise ValueError(f"{pset_name}.{name} must be positive, "
                                     f"not {x!r}")
                if primary == "IfcNonNegativeLengthMeasure" and si < 0:
                    raise ValueError(f"{pset_name}.{name} must not be "
                                     f"negative, not {x!r}")
                ent = primary
            value = f.create_entity(ent, si)
        out[name] = value
    return out

#: An element's `volume_formula` -> the Formula its GrossVolume is written
#: with (roadmap M.3), over names in the element's quantity sets (its
#: standard set and BIMForge_BaseQuantities, M.17)
VOLUME_FORMULAS = {"box": "Length * Width * Height",
                   "section": "CrossSectionArea * Length",
                   "solid": None}


def formula_reads(formula: str) -> set[str]:
    """The quantity names a VOLUME_FORMULAS product reads."""
    return {n.strip() for n in formula.split("*")}


def volume_formula(el, family=None) -> str | None:
    """The Formula of `el`'s GrossVolume, or None. Raises when the element
    names a grade its quantities cannot carry. `family` is the
    Element.standard_qto the emit writes (none when the element is written
    as another class): its names count as given, the element's own
    standard_qto does not."""
    grade = el.volume_formula
    if grade is None:
        return None
    if grade not in VOLUME_FORMULAS:
        raise ValueError(f"{el.name}: volume_formula {grade!r} is not one of "
                         f"{sorted(VOLUME_FORMULAS)}")
    q = el.quantities
    if grade != "solid" and q.get("volume_cf") is None:
        raise ValueError(f"{el.name}: volume_formula {grade!r} without a "
                         f"volume_cf")
    if grade == "box" and (q.get("count", 1) or 1) != 1:
        raise ValueError(f"{el.name}: a box formula is one element's volume; "
                         f"count is {q['count']}")
    formula = VOLUME_FORMULAS[grade]
    if formula:
        # its names may sit in either of the element's two sets (M.17)
        written = ({name for _ent, name, _v in base_quantities(el, 1.0)}
                   | {name for values in (family or {}).values()
                      for name in values})
        missing = sorted(formula_reads(formula) - written)
        if missing:
            raise ValueError(f"{el.name}: a {grade} formula needs "
                             f"{', '.join(missing)}, which its quantities "
                             f"do not give")
    return formula


# ------------------------------------------------------------------ geometry
def _profile(f, ring, holes=(), circles=None):
    """The profile for an outer ring and its holes (both already scaled).

    `circles` ({"profile": (cx, cy, r) | None, "voids": [...]}, scaled like
    the rings) names which of them are TRUE circles: a round section is an
    IfcCircleProfileDef, a round tube an IfcCircleHollowProfileDef, and a
    round hole (or outline) inside an arbitrary profile an IfcCircle - so
    Revit, Tekla and every CAD kernel see arcs, not facets."""
    def pl(points):
        pts = [f.create_entity("IfcCartesianPoint", Coordinates=(float(u), float(v)))
               for u, v in points]
        return f.create_entity("IfcPolyline", Points=pts + [pts[0]])

    def at(c):
        return f.create_entity(
            "IfcAxis2Placement2D", Location=f.create_entity(
                "IfcCartesianPoint", Coordinates=(float(c[0]), float(c[1]))))

    def circle(c):                     # (cx, cy, r) or ellipse (cx, cy, a, b)
        if len(c) == 4:
            return f.create_entity("IfcEllipse", Position=at(c),
                                   SemiAxis1=float(c[2]), SemiAxis2=float(c[3]))
        return f.create_entity("IfcCircle", Position=at(c), Radius=float(c[2]))
    pc = (circles or {}).get("profile")
    if pc is not None and len(pc) == 4 and not holes:
        return f.create_entity("IfcEllipseProfileDef", ProfileType="AREA",
                               Position=at(pc), SemiAxis1=float(pc[2]),
                               SemiAxis2=float(pc[3]))
    vcs = list((circles or {}).get("voids") or [None] * len(holes))
    vcs += [None] * (len(holes) - len(vcs))
    if pc is not None and not holes:
        return f.create_entity("IfcCircleProfileDef", ProfileType="AREA",
                               Position=at(pc), Radius=float(pc[2]))
    if pc is not None and len(pc) == 3 and len(holes) == 1 and \
            vcs[0] is not None and len(vcs[0]) == 3 and \
            math.hypot(vcs[0][0] - pc[0], vcs[0][1] - pc[1]) < 1e-9 and \
            vcs[0][2] < pc[2]:
        return f.create_entity("IfcCircleHollowProfileDef", ProfileType="AREA",
                               Position=at(pc), Radius=float(pc[2]),
                               WallThickness=float(pc[2] - vcs[0][2]))
    outer = circle(pc) if pc is not None else pl(ring)
    if holes:
        return f.create_entity(
            "IfcArbitraryProfileDefWithVoids", ProfileType="AREA",
            OuterCurve=outer, InnerCurves=[circle(c) if c is not None else pl(h)
                                           for h, c in zip(holes, vcs)])
    return f.create_entity("IfcArbitraryClosedProfileDef", ProfileType="AREA",
                           OuterCurve=outer)


def _place3(f, x, y, z, axis=None, ref=None):
    kw = {"Location": f.create_entity("IfcCartesianPoint",
                                      Coordinates=(float(x), float(y), float(z)))}
    if axis:
        kw["Axis"] = f.create_entity("IfcDirection", DirectionRatios=axis)
    if ref:
        kw["RefDirection"] = f.create_entity("IfcDirection", DirectionRatios=ref)
    return f.create_entity("IfcAxis2Placement3D", **kw)


def _extrude(f, profile, pos, depth_m):
    return f.create_entity(
        "IfcExtrudedAreaSolid", SweptArea=profile, Position=pos,
        ExtrudedDirection=f.create_entity("IfcDirection",
                                          DirectionRatios=(0.0, 0.0, 1.0)),
        Depth=float(depth_m))


#: the Body context's Precision (ifcopenshell's default, metres): two points
#: closer than this are one point to a checker (bSI's GEM111)
PRECISION_M = 1e-5


def _weld(triangles, tol: float = PRECISION_M):
    """`triangles` (metres) with each corner closer than `tol` to an earlier
    one moved onto it, and the slivers that leaves with under three corners
    dropped (#103). A boolean leaves corners microns apart; written as they
    are, a loop holds two points a checker reads as one. Their neighbours
    meet on the welded edge, so a closed mesh stays closed; a thin fin the
    weld flattens into a triangle and its reverse goes too. Every corner
    kept is `tol` or more from every other, and the order of `triangles`
    alone decides which is kept, so the result is deterministic."""
    grid: dict = {}
    seen: dict = {}

    def snap(p):
        if p in seen:
            return seen[p]
        cell = tuple(math.floor(c / tol) for c in p)
        q = next((q for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                  for dz in (-1, 0, 1)
                  for q in grid.get((cell[0] + dx, cell[1] + dy,
                                     cell[2] + dz), ())
                  if math.dist(p, q) < tol), None)
        if q is None:
            q = p
            grid.setdefault(cell, []).append(p)
        seen[p] = q
        return q

    def turn(t):            # one tuple per winding, whatever the start
        i = t.index(min(t))
        return t[i:] + t[:i]

    out = []
    for t in triangles:
        w = tuple(snap(tuple(float(c) for c in p)) for p in t)
        if len(set(w)) == 3:
            out.append(w)
    # a fin the weld flattened, one triangle and its reverse, bounds nothing
    # and puts its edges on four faces: both go
    have = {turn(t) for t in out}
    return [t for t in out if turn(t[::-1]) not in have]


def _is_closed(triangles) -> bool:
    """Every edge is on exactly two triangles, as a closed shell's must be
    (bSI's GEM001)."""
    from collections import Counter
    edges = Counter(frozenset(e) for a, b, c in triangles
                    for e in ((a, b), (b, c), (c, a)))
    return bool(edges) and set(edges.values()) == {2}


def _face_set(f, triangles, closed: bool = False):
    """An IfcTriangulatedFaceSet, the points in first-use order: an open
    surface (Closed=False), or with `closed` a solid whose triangles close
    and are wound outward (roadmap E.5). CoordIndex is 1-based."""
    index: dict = {}
    for t in triangles:
        for p in t:
            index.setdefault(p, len(index) + 1)
    plist = f.create_entity("IfcCartesianPointList3D", CoordList=list(index))
    return f.create_entity(
        "IfcTriangulatedFaceSet", Coordinates=plist, Closed=closed,
        CoordIndex=[tuple(index[p] for p in t) for t in triangles])


def _surface_face_set(f, triangles, faces="triangles", verts=(), tris=()):
    """A ground surface's face set (G.10j, attach.SURFACE_FACES). By
    default ("triangles") the IfcTriangulatedFaceSet of exactly `verts`
    (metres) and `tris` (0-based), in their order, nothing welded or
    dropped, so the TIN round-trips. With "merged", lossless but smaller:
    the welded `triangles` that are coplanar joined edge to edge as an
    IfcPolygonalFaceSet (an IfcIndexedPolygonalFace each, with its holes an
    IfcIndexedPolygonalFaceWithVoids), every point one of the triangles'
    own; the IfcTriangulatedFaceSet when nothing merges
    (`bimforge.author.facets.merge_surface_faces`)."""
    if faces == "triangles":
        plist = f.create_entity("IfcCartesianPointList3D",
                                CoordList=[tuple(v) for v in verts])
        return f.create_entity(
            "IfcTriangulatedFaceSet", Coordinates=plist, Closed=False,
            CoordIndex=[tuple(i + 1 for i in t) for t in tris])
    from bimforge.author.facets import merge_surface_faces
    faces = merge_surface_faces(triangles)
    if all(len(outer) == 3 and not holes for outer, holes in faces):
        return _face_set(f, triangles)
    index: dict = {}

    def ix(ring):
        return [index.setdefault(p, len(index) + 1) for p in ring]

    rings = [(ix(outer), [ix(h) for h in holes]) for outer, holes in faces]
    plist = f.create_entity("IfcCartesianPointList3D", CoordList=list(index))
    return f.create_entity(
        "IfcPolygonalFaceSet", Coordinates=plist, Closed=False,
        Faces=[f.create_entity("IfcIndexedPolygonalFaceWithVoids",
                               CoordIndex=outer, InnerCoordIndices=holes)
               if holes else
               f.create_entity("IfcIndexedPolygonalFace", CoordIndex=outer)
               for outer, holes in rings])


def _faceted_brep(f, triangles, merge: bool = True):
    """An IfcFacetedBrep from explicit triangular facets (metres): the
    per-vertex-top Prism taper has no uniform sweep depth, so it cannot be
    an IfcExtrudedAreaSolid. Every individual facet is trivially planar (3
    points), so this represents the triangulated loft exactly.

    Coplanar facets are merged into one planar IfcFace each (holes as
    IfcFaceBound), so a box reaches a viewer as 6 faces, not 12 triangles,
    and a tapered end block as its 11 planes, not 30 facets
    (`bimforge.author.facets`). The surface and its volume are unchanged,
    and every vertex a neighbouring facet ends at stays on the merged
    boundary, so the shell is as closed as the triangles were. Points are
    shared across the shell, so two faces meeting at a corner reference one
    IfcCartesianPoint.
    """
    from bimforge.author.facets import merge_coplanar_facets
    faces_def = (merge_coplanar_facets(triangles) if merge
                 else [(list(t), []) for t in triangles])
    points: dict = {}

    def pt(p):
        key = tuple(float(c) for c in p)
        ent = points.get(key)
        if ent is None:
            ent = points[key] = f.create_entity("IfcCartesianPoint",
                                                Coordinates=key)
        return ent

    faces = []
    for outer, holes in faces_def:
        loop = f.create_entity("IfcPolyLoop", Polygon=[pt(p) for p in outer])
        bounds = [f.create_entity("IfcFaceOuterBound", Bound=loop,
                                  Orientation=True)]
        for hole in holes:
            hl = f.create_entity("IfcPolyLoop", Polygon=[pt(p) for p in hole])
            bounds.append(f.create_entity("IfcFaceBound", Bound=hl,
                                          Orientation=True))
        faces.append(f.create_entity("IfcFace", Bounds=bounds))
    shell = f.create_entity("IfcClosedShell", CfsFaces=faces)
    return f.create_entity("IfcFacetedBrep", Outer=shell)


D_X, D_Y, D_Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)


def _dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _parametric_solid(f, d, k):
    """The exact IfcExtrudedAreaSolid an "extrusion" dict names (#330).

    The dict's profile plane {"o", "x", "y"} becomes the IfcAxis2Placement3D
    (RefDirection x, Axis x × y, so the profile's (u, v) land on (x, y)
    unchanged) and the sweep vector is re-expressed in that placement's own
    frame, which is what IFC measures it in. The voids are the profile's
    InnerCurves — no keyhole bridge on this path.
    """
    pl = d["plane"]
    x, y = pl["x"], pl["y"]
    z = _cross(x, y)
    sign = 1.0
    if _dot(d["dir"], z) < 0:
        # keep the sweep on the placement's +Z side (a mirrored frame lands
        # it on -Z): flip RefDirection and the profile's u with it, which
        # draws the same section and flips Axis = x × y.
        x, sign, z = tuple(-c for c in x), -1.0, tuple(-c for c in z)
    cs = d.get("circles")

    def sc(c):
        return None if c is None else (sign * c[0] * k, c[1] * k) + tuple(
            r * k for r in c[2:])
    prof = _profile(f, [(sign * u * k, v * k) for u, v in d["profile"]],
                    [[(sign * u * k, v * k) for u, v in h]
                     for h in d.get("voids") or ()],
                    None if not cs else {
                        "profile": sc(cs.get("profile")),
                        "voids": [sc(c) for c in cs.get("voids") or ()]})
    o = pl["o"]
    pos = _place3(f, o[0] * k, o[1] * k, o[2] * k, axis=z, ref=x)
    v = d["dir"]
    depth = math.sqrt(_dot(v, v))
    local = tuple(_dot(v, e) / depth for e in (x, y, z))
    return f.create_entity(
        "IfcExtrudedAreaSolid", SweptArea=prof, Position=pos,
        ExtrudedDirection=f.create_entity("IfcDirection",
                                          DirectionRatios=local),
        Depth=float(depth * k))


def _revolved_solid(f, d, k):
    """The exact IfcRevolvedAreaSolid a "revolution" dict names (#331).

    The profile plane becomes the Position as for an extrusion (RefDirection
    x, Axis x × y), and the turning axis — a line in that plane — is
    re-expressed in the Position's own frame, which is what IFC measures it
    in. The angle is radians, and the file says so (every emitted file
    declares a radian PLANEANGLEUNIT).
    """
    pl, ax = d["plane"], d["axis"]
    x, y = pl["x"], pl["y"]
    z = _cross(x, y)
    o = pl["o"]
    prof = _profile(f, [(u * k, v * k) for u, v in d["profile"]],
                    [[(u * k, v * k) for u, v in h]
                     for h in d.get("voids") or ()])
    rel = tuple(a - b for a, b in zip(ax["o"], o))
    loc = (_dot(rel, x) * k, _dot(rel, y) * k)
    a = ax["dir"]
    return f.create_entity(
        "IfcRevolvedAreaSolid", SweptArea=prof,
        Position=_place3(f, o[0] * k, o[1] * k, o[2] * k, axis=z, ref=x),
        Axis=f.create_entity(
            "IfcAxis1Placement",
            Location=f.create_entity("IfcCartesianPoint",
                                     Coordinates=(float(loc[0]),
                                                  float(loc[1]), 0.0)),
            Axis=f.create_entity("IfcDirection", DirectionRatios=(
                float(_dot(a, x)), float(_dot(a, y)), 0.0))),
        Angle=float(d["angle"]))


def _sectioned_solid(f, d, k, curve):
    """One IfcSectionedSolidHorizontal along the alignment's IfcCurve (#332).

    Sections sit at their DistanceAlong — horizontal distance from the
    alignment's start station — with the placement left implicit, the one
    form ifcopenshell 0.9 draws correctly. IFC 4.3 then squares each section
    to the curve's 3D tangent: pitched with the grade, SweptSection's
    "normal" frame (its exact_reason says when a plumb sweep is close
    enough). Profile u runs to the LEFT of travel, v up the pitched axis,
    the sweep's own section convention.
    """
    s0 = d["alignment"].s_start
    sections, positions = [], []
    for sec in d["sections"]:
        sections.append(_profile(
            f, [(u * k, v * k) for u, v in sec["outer"]],
            [[(u * k, v * k) for u, v in h] for h in sec["voids"]]))
        positions.append(f.create_entity(
            "IfcAxis2PlacementLinear",
            Location=f.create_entity(
                "IfcPointByDistanceExpression",
                DistanceAlong=f.create_entity("IfcLengthMeasure",
                                              float((sec["s"] - s0) * k)),
                BasisCurve=curve)))
    return f.create_entity("IfcSectionedSolidHorizontal", Directrix=curve,
                           CrossSections=sections,
                           CrossSectionPositions=positions)


#: IfcShapeRepresentation.RepresentationType -> the item entities it admits
#: (IFC4 IfcShapeRepresentationTypes / the implementer agreement). Most
#: specific first: representation_type() names the FIRST that admits every
#: item. #329: the old chain fell through to "SweptSolid" for anything it did
#: not name, so every IfcFacetedBrep shipped labelled a swept solid.
REPRESENTATION_ITEMS = {
    "SweptSolid": ("IfcExtrudedAreaSolid", "IfcRevolvedAreaSolid"),
    "AdvancedSweptSolid": ("IfcSweptAreaSolid", "IfcSweptDiskSolid",
                           "IfcSectionedSolidHorizontal"),
    "Brep": ("IfcFacetedBrep",),
    "AdvancedBrep": ("IfcManifoldSolidBrep",),
    "CSG": ("IfcBooleanResult", "IfcCsgPrimitive3D", "IfcCsgSolid"),
    "Tessellation": ("IfcTessellatedItem",),
    "SolidModel": ("IfcSolidModel",),
    "MappedRepresentation": ("IfcMappedItem",),
}
#: tapered sweeps are an AdvancedSweptSolid, never a plain SweptSolid
_NOT_SWEPT_SOLID = ("IfcExtrudedAreaSolidTapered", "IfcRevolvedAreaSolidTapered")


def admits(rep_type: str, item) -> bool:
    """Whether `rep_type` admits `item` (False for an unknown rep_type)."""
    if rep_type == "SweptSolid" and any(item.is_a(e) for e in _NOT_SWEPT_SOLID):
        return False
    return any(item.is_a(e) for e in REPRESENTATION_ITEMS.get(rep_type, ()))


def representation_type(items, where: str = "") -> str:
    """The RepresentationType that names every item in a Body representation.

    Raises rather than guess: a label that does not match its items is
    invisible to ifcopenshell.validate (RepresentationType is a bare
    IfcLabel) but fails strict importers and MVD/IDS checkers.
    """
    for rep_type in REPRESENTATION_ITEMS:
        if all(admits(rep_type, i) for i in items):
            return rep_type
    raise ValueError(
        f"{where}: no RepresentationType admits the item mix "
        f"{sorted({i.is_a() for i in items})} — give the mixed solids "
        "their own Elements")


def body_dicts(el):
    """Each geometry's body_solids() dicts, in order — the one expansion
    solids_for writes from and the gate re-reads exact solids from."""
    geoms = el.geometry if isinstance(el.geometry, (list, tuple)) else [el.geometry]
    out = []
    for g in geoms:
        if hasattr(g, "body_solids"):
            out.append(g.body_solids())
        elif isinstance(g, dict):
            out.append([g])
        # else a bare primitive with no body_solids() (Plate/ArcBand/
        # ShapedStiffener/Bolt): listed alongside its placed-solids dict so
        # check_arc_faceting sees the exact/faceted pair; it carries no
        # geometry of its own, so it emits nothing here.
    return out


def sweep_key(ex) -> tuple:
    """The alignment an exact sweep runs on: emit_alignments' curves key."""
    return (id(ex["alignment"]), id(ex["vprofile"]), id(ex["origin"]))


def solids_for(f, el, ft_to_m: float, curves=None):
    """Every IfcExtrudedAreaSolid of one element, from its body_solids dicts.

    Solid coordinates are relative to the ELEMENT's placement. `units` per
    dict: "ft" (structure primitives) or "in" (steel members). `curves` is
    emit_alignments' {sweep_key: IfcCurve}; an exact alignment sweep whose
    alignment has no curve there (IFC4, or a call without one) is written as
    its mesh.
    """
    out = []
    for dicts in body_dicts(el):
        for d in dicts:
            k = ft_to_m if d.get("units", "ft") == "ft" else ft_to_m / 12.0
            kind = d["kind"]
            if kind == "none":
                # geometry-less sentinel: the {"kind":"none"} form some
                # families/specs use in place of geometry=None for a
                # quantity-only element (rebar/hardware). Emits no solid,
                # exactly as geometry=None does. (#255)
                continue
            if kind == "prism":
                ring = [(u * k, v * k) for u, v in d["base"]]
                holes = [[(u * k, v * k) for u, v in h] for h in d.get("holes", [])]
                if d.get("z_top") is not None and d.get("bottom_z") is None:
                    pos = _place3(f, 0, 0, d["z_bot"] * k)
                    out.append(_extrude(f, _profile(f, ring, holes), pos,
                                        (d["z_top"] - d["z_bot"]) * k))
                else:
                    # per-vertex top and/or per-vertex bottom (a taper / wedge):
                    # no uniform sweep depth exists, so a triangulated B-rep is
                    # the only exact representation (holes are not supported
                    # combined with a per-vertex face; not exercised by any
                    # shipped family). (#251 adds the bottom_z leg.)
                    top_z = (d["top_z"] if d.get("top_z") is not None
                             else [d["z_top"]] * len(ring))
                    bottom_z = ([z * k for z in d["bottom_z"]]
                                if d.get("bottom_z") is not None else None)
                    tris = taper_prism_triangles(
                        ring, [z * k for z in top_z], d["z_bot"] * k, bottom_z)
                    out.append(_faceted_brep(f, _weld(tris)))
            elif kind == "fill":
                # backfill (bridge-pilot port): the gross prism chained-DIFFERENCEd
                # by each cut. The result IS the backfill — the excavated
                # void less the structure standing in it — so a viewer shows
                # the real shape and ifcopenshell derives the real volume
                # from it. Lands in the representation as type "CSG".
                ring = [(u * k, v * k) for u, v in d["base"]]
                holes = [[(u * k, v * k) for u, v in h] for h in d.get("holes", [])]
                pos = _place3(f, 0, 0, d["z_bot"] * k)
                acc = _extrude(f, _profile(f, ring, holes), pos,
                               (d["z_top"] - d["z_bot"]) * k)
                for c in d["cuts"]:
                    if c.get("top_z") is not None:
                        raise ValueError(
                            f"{el.name}: fill cut has a per-vertex top "
                            "(top_z) — not portable to a clean boolean "
                            "difference; cuts must be flat-topped (z_top)")
                    c_ring = [(u * k, v * k) for u, v in c["base"]]
                    c_holes = [[(u * k, v * k) for u, v in h]
                               for h in c.get("holes", [])]
                    tool = _extrude(
                        f, _profile(f, c_ring, c_holes),
                        _place3(f, 0, 0, c["z_bot"] * k),
                        (c["z_top"] - c["z_bot"]) * k)
                    acc = f.create_entity(
                        "IfcBooleanResult", Operator="DIFFERENCE",
                        FirstOperand=acc, SecondOperand=tool)
                out.append(acc)
            elif kind == "box":
                dia = d.get("hole_dia", 0.0)
                segs = d.get("segments", ARC_SEGMENTS)
                for box in d["boxes"]:
                    cx, cy, cz, dx, dy, dz = box[:6]
                    holes_c = box[6] if len(box) > 6 else []
                    ring = [(-dx / 2 * k, -dy / 2 * k), (dx / 2 * k, -dy / 2 * k),
                            (dx / 2 * k, dy / 2 * k), (-dx / 2 * k, dy / 2 * k)]
                    holes = []
                    if holes_c and dia > 0:
                        r = equal_area_polygon_radius(dia / 2.0, segs)
                        for u, v in holes_c:
                            holes.append([
                                ((u + r * math.cos(-2 * math.pi * i / segs)) * k,
                                 (v + r * math.sin(-2 * math.pi * i / segs)) * k)
                                for i in range(segs)])
                    pos = _place3(f, cx * k, cy * k, (cz - dz / 2.0) * k)
                    out.append(_extrude(f, _profile(f, ring, holes), pos, dz * k))
            elif kind == "rod":
                segs, r = d["segments"], d["radius"]
                ring = [(r * math.cos(2 * math.pi * i / segs) * k,
                         r * math.sin(2 * math.pi * i / segs) * k)
                        for i in range(segs)]
                r_in = d.get("r_inner")          # None/0 -> a solid bar (rebar/bolts)
                holes = []
                if r_in:
                    # opposite (clockwise) winding for the void loop, same
                    # convention the "box" bolt-hole rings above use.
                    holes = [[(r_in * math.cos(-2 * math.pi * i / segs) * k,
                              r_in * math.sin(-2 * math.pi * i / segs) * k)
                             for i in range(segs)]]
                prof = _profile(f, ring, holes)
                for cx, cy, cz in d["centres"]:
                    if d["axis"] == "z":
                        pos = _place3(f, cx * k, cy * k, (cz - d["length"] / 2.0) * k)
                    elif d["axis"] == "x":
                        pos = _place3(f, (cx - d["length"] / 2.0) * k, cy * k,
                                      cz * k, axis=D_X, ref=D_Y)
                    else:
                        pos = _place3(f, cx * k, (cy - d["length"] / 2.0) * k,
                                      cz * k, axis=D_Y, ref=D_Z)
                    out.append(_extrude(f, prof, pos, d["length"] * k))
            elif kind == "mesh":
                # indexed triangle mesh (terrain, or any measured surface):
                # verts scaled by the dict's units factor, one facet per
                # triangle — the same exact-triangulation argument as the
                # taper above. An optional "provenance" dict on this solids
                # dict emits as BIMForge_Terrain (see the element loop).
                # A mesh that still IS its exact form is written as that
                # solid instead (#330, #332; primitives.exact_of).
                ex = exact_of(d)
                curve = ((curves or {}).get(sweep_key(ex))
                         if ex and ex["kind"] == "sectioned" else None)
                if ex and ex["kind"] == "extrusion":
                    out.append(_parametric_solid(f, ex, k))
                elif ex and ex["kind"] == "revolution":
                    out.append(_revolved_solid(f, ex, k))
                elif (curve is not None
                      and not any((el.x_ft, el.y_ft, el.z_ft,
                                   el.bearing_deg))):
                    # an alignment sweep on its curve — unless the file has
                    # no directrix (IFC4, or an opening host: see
                    # emit_combined_ifc) or the element is placed, which
                    # the absolute curve would not follow
                    out.append(_sectioned_solid(f, ex, k, curve))
                else:
                    # a closed mesh is a brep; an open one (terrain, a
                    # measured surface) is a face set, its rim edges on one
                    # face each (#103). A "tessellated" mesh (earthwork,
                    # E.5) stays a face set when closed too: its ground side
                    # follows the terrain's triangles, which seldom share a
                    # plane, so merging them saves few faces for many
                    # entities, and the merge was where its shapes broke
                    verts = [tuple(float(c) * k for c in v)
                             for v in d["verts"]]
                    tris = _weld([tuple(verts[i] for i in tri)
                                  for tri in d["tris"]])
                    closed = _is_closed(tris)
                    if d.get("tessellated"):
                        out.append(_face_set(f, tris, closed=closed))
                    elif not closed and el.ifc_class == "IfcGeographicElement":
                        # a ground surface (the TERRAIN, a design grade):
                        # its own triangles, or its flat parts as polygons
                        # when it opts in (G.10j)
                        out.append(_surface_face_set(
                            f, tris, d.get("faces", "triangles"),
                            verts, d["tris"]))
                    else:
                        out.append(_faceted_brep(f, tris) if closed
                                   else _face_set(f, tris))
            elif kind == "arc_band":
                n = d["segments"]
                wrap = math.radians(d["wrap_deg"])
                start = math.radians(d.get("start_deg", 180.0))
                r_i, r_o = d["r_inner"], d["r_outer"]
                ang = [start + wrap * i / n for i in range(n + 1)]
                ring = ([(r_o * math.cos(a) * k, r_o * math.sin(a) * k) for a in ang]
                        + [(r_i * math.cos(a) * k, r_i * math.sin(a) * k)
                           for a in reversed(ang)])
                pos = _place3(f, (d["cx"] - d["width"] / 2.0) * k, 0.0,
                              d["cz"] * k, axis=D_X, ref=D_Y)
                out.append(_extrude(f, _profile(f, ring), pos, d["width"] * k))
            elif kind == "gusset":
                for cx, ring_uv in d["placements"]:
                    ring = [(u * k, v * k) for u, v in ring_uv]
                    pos = _place3(f, (cx - d["thickness"] / 2.0) * k, 0.0,
                                  d["cz"] * k, axis=D_X, ref=D_Y)
                    out.append(_extrude(f, _profile(f, ring), pos,
                                        d["thickness"] * k))
            elif kind == "tube":
                # wall == r_outer means a SOLID cylinder (a boolean void tool,
                # e.g. headwall-926's pipe opening); IfcCircleHollowProfileDef
                # requires WallThickness < Radius, so emit the solid profile
                # (same 1e-9 solid/hollow split as emit_step's tube branch).
                if d["r_outer"] - d["wall"] > 1e-9:
                    prof = f.create_entity(
                        "IfcCircleHollowProfileDef", ProfileType="AREA",
                        Radius=d["r_outer"] * k, WallThickness=d["wall"] * k)
                else:
                    prof = f.create_entity(
                        "IfcCircleProfileDef", ProfileType="AREA",
                        Radius=d["r_outer"] * k)
                axis, ref = {"x": (D_X, D_Y), "y": (D_Y, D_Z)}.get(
                    d.get("axis", "x"), (None, None))
                # "y0" (default 0.0) is the Y origin the branch used to
                # hard-code, which left an axis="y" tube always sweeping
                # world-Y FROM ZERO with no dict key able to move it —
                # issue #131. emit_step reads the same key.
                pos = _place3(f, d["x0"] * k, d.get("y0", 0.0) * k,
                              d["cz"] * k, axis=axis, ref=ref)
                out.append(_extrude(f, prof, pos, d["length"] * k))
            elif kind == "swept_disk":
                # A disk swept along the bar's filleted centreline directrix:
                # ONE IfcSweptDiskSolid (arcs carried exactly as IfcArcIndex)
                # instead of the ~6-IFC-entities-per-triangle mesh a bent bar
                # used to fall back to (issue #191). Indices are 1-based.
                pts = [(x * k, y * k, z * k) for x, y, z in d["verts"]]
                plist = f.create_entity("IfcCartesianPointList3D", CoordList=pts)
                seg_ents = []
                for seg in d["segments"]:
                    if seg[0] == "line":
                        seg_ents.append(f.create_entity(
                            "IfcLineIndex", [seg[1] + 1, seg[2] + 1]))
                    else:                    # ("arc", start, mid, end)
                        seg_ents.append(f.create_entity(
                            "IfcArcIndex",
                            [seg[1] + 1, seg[2] + 1, seg[3] + 1]))
                curve = f.create_entity(
                    "IfcIndexedPolyCurve", Points=plist, Segments=seg_ents,
                    SelfIntersect=False)
                r_in = d.get("inner_radius")
                out.append(f.create_entity(
                    "IfcSweptDiskSolid", Directrix=curve,
                    Radius=d["radius"] * k,
                    InnerRadius=(r_in * k if r_in else None)))
            elif kind == "ribbon":
                # a draped OPEN layout surface (corridor / edge-of-pavement /
                # layout ribbon), issue #192: an IfcTriangulatedFaceSet with
                # Closed=False, not a solid. CoordIndex is 1-based.
                from bimforge.author.ribbon import ribbon_mesh
                verts, tris = ribbon_mesh(d["points"], d["width"])
                pts = [(x * k, y * k, z * k) for x, y, z in verts]
                plist = f.create_entity("IfcCartesianPointList3D", CoordList=pts)
                out.append(f.create_entity(
                    "IfcTriangulatedFaceSet", Coordinates=plist, Closed=False,
                    CoordIndex=[(a + 1, b + 1, c + 1) for a, b, c in tris]))
            else:
                raise KeyError(f"{el.name}: unknown geometry kind {kind!r}")
    return out


def _r9(x: float) -> float:
    return round(float(x), 9) + 0.0


def instance_parts(d: dict) -> list | None:
    """[(key, origin_ft, normalized dict), ...] when every solid of a
    body-solids dict can be an INSTANCE of a solid built at the origin: a
    flat-topped prism, each box of a "box" dict, each centre of a "rod",
    a "tube". None for any other kind (a taper, a mesh, a sweep, a boolean).

    `key` names the solid up to translation (the prism's ring moved to its
    bounding-box corner, a box by its dimensions, a rod by its section and
    length); two elements with the same key share one IfcRepresentationMap.
    `origin_ft` is where that origin solid sits in the element's frame.
    `normalized` is the dict that builds the solid at the origin, through
    the same `solids_for` the direct path uses, so the instanced body is
    the direct body to the last bit.
    """
    kind, units = d.get("kind"), d.get("units", "ft")
    if kind == "prism":
        if d.get("top_z") is not None or d.get("bottom_z") is not None \
                or d.get("z_top") is None:
            return None
        base, holes = list(d["base"]), [list(h) for h in d.get("holes", [])]
        if not base:
            return None
        x0, y0 = min(u for u, _v in base), min(v for _u, v in base)
        depth = d["z_top"] - d["z_bot"]
        nbase = [(u - x0, v - y0) for u, v in base]
        nholes = [[(u - x0, v - y0) for u, v in h] for h in holes]
        key = ("prism", units, tuple((_r9(u), _r9(v)) for u, v in nbase),
               tuple(tuple((_r9(u), _r9(v)) for u, v in h) for h in nholes),
               _r9(depth))
        return [(key, (x0, y0, d["z_bot"]),
                 {"kind": "prism", "units": units, "base": nbase,
                  "holes": nholes, "z_bot": 0.0, "z_top": depth})]
    if kind == "box":
        out = []
        dia, segs = d.get("hole_dia", 0.0), d.get("segments", ARC_SEGMENTS)
        for box in d["boxes"]:
            cx, cy, cz, dx, dy, dz = box[:6]
            holes = list(box[6]) if len(box) > 6 else []
            key = ("box", units, _r9(dx), _r9(dy), _r9(dz),
                   tuple((_r9(u), _r9(v)) for u, v in holes),
                   _r9(dia) if holes else 0.0, segs if holes else 0)
            nd = {"kind": "box", "units": units, "hole_dia": dia,
                  "segments": segs, "boxes": [(0.0, 0.0, dz / 2.0, dx, dy, dz,
                                               holes)]}
            out.append((key, (cx, cy, cz - dz / 2.0), nd))
        return out or None
    if kind == "rod":
        out = []
        L, axis = d["length"], d["axis"]
        r_in = d.get("r_inner") or 0.0
        key = ("rod", units, d["segments"], _r9(d["radius"]), _r9(r_in),
               axis, _r9(L))
        for cx, cy, cz in d["centres"]:
            if axis == "z":
                origin, centre = (cx, cy, cz - L / 2.0), (0.0, 0.0, L / 2.0)
            elif axis == "x":
                origin, centre = (cx - L / 2.0, cy, cz), (L / 2.0, 0.0, 0.0)
            else:
                origin, centre = (cx, cy - L / 2.0, cz), (0.0, L / 2.0, 0.0)
            nd = dict(d, centres=[centre])
            out.append((key, origin, nd))
        return out or None
    if kind == "tube":
        axis = d.get("axis", "x")
        key = ("tube", units, _r9(d["r_outer"]), _r9(d["wall"]),
               _r9(d["length"]), axis)
        nd = dict(d, x0=0.0, y0=0.0, cz=0.0)
        return [(key, (d["x0"], d.get("y0", 0.0), d["cz"]), nd)]
    return None


def instances_for(el) -> list | None:
    """Every solid of `el` as (key, origin_ft, normalized dict), or None when
    any of its body dicts cannot be instanced (the element then keeps its
    own solids: a representation is mapped or direct, never mixed)."""
    out = []
    for dicts in body_dicts(el):
        for d in dicts:
            if d.get("kind") == "none":
                continue
            parts = instance_parts(d)
            if parts is None:
                return None
            out.extend(parts)
    return out or None


def _mapped_items(run, f, el, inst, k, body, map_cache, style):
    """IfcMappedItems for `inst` (instances_for), making each distinct
    (key, style) solid's IfcRepresentationMap on first use, in element
    order: the source body is built at the origin through solids_for, styled
    once (a viewer resolves an instance's style through its map), and each
    instance places it by a translation-only transformation operator."""
    from types import SimpleNamespace
    items = []
    for key, origin, nd in inst:
        mkey = (key, style.id())
        rm = map_cache.get(mkey)
        if rm is None:
            probe = SimpleNamespace(name=el.name, geometry=nd, x_ft=0.0,
                                    y_ft=0.0, z_ft=0.0, bearing_deg=0.0)
            src_items = solids_for(f, probe, k)
            src = f.create_entity(
                "IfcShapeRepresentation", ContextOfItems=body,
                RepresentationIdentifier="Body",
                RepresentationType=representation_type(src_items, el.name),
                Items=src_items)
            run("style.assign_representation_styles", f,
                shape_representation=src, styles=[style])
            rm = f.create_entity(
                "IfcRepresentationMap",
                MappingOrigin=f.create_entity(
                    "IfcAxis2Placement3D",
                    Location=f.create_entity("IfcCartesianPoint",
                                             Coordinates=(0.0, 0.0, 0.0))),
                MappedRepresentation=src)
            map_cache[mkey] = rm
        # the origin is in the dict's own unit ("in" for steel members)
        ku = k if nd.get("units", "ft") == "ft" else k / 12.0
        target = f.create_entity(
            "IfcCartesianTransformationOperator3D",
            LocalOrigin=f.create_entity(
                "IfcCartesianPoint",
                Coordinates=tuple(float(c) * ku for c in origin)),
            Scale=1.0)
        items.append(f.create_entity("IfcMappedItem", MappingSource=rm,
                                     MappingTarget=target))
    return items


#: Carrier for a product class the target schema cannot express. IFC's own
#: "no enumerated type covers this" escape hatch, and the class the field
#: report already reached for (an IfcBuildingElementProxy carries a test
#: boring with its log in the Description perfectly well).
FALLBACK_CLASS = "IfcBuildingElementProxy"


def _class_for_schema(schema: str, ifc_class: str, el_name: str) -> str:
    """`ifc_class` if the target schema HAS it, else FALLBACK_CLASS + a warning.

    IFC4 is the opt-in for mainstream viewers that cannot open IFC4X3
    (issue #133) — but bimforge authors 4X3-only classes (`Fill` defaults to
    IfcEarthworksFill), and under IFC4 ifcopenshell raises "Entity ... not
    found in schema". Refusing would make IFC4 unusable for earthwork;
    swapping silently would hide a real loss of semantics. So downgrade,
    record the intent in ObjectType (see the caller), and say so on stderr —
    which is also what makes the IFC4X3 opt-in discoverable.
    """
    import ifcopenshell.ifcopenshell_wrapper as wrapper
    try:
        wrapper.schema_by_name(schema).declaration_by_name(ifc_class)
        return ifc_class
    except RuntimeError:
        print(f"note: {el_name!r} wants {ifc_class}, which schema {schema} "
              f"does not define — emitting {FALLBACK_CLASS} with "
              f"ObjectType={ifc_class!r}. Drop project.schema: IFC4 (the "
              "default is IFC4X3_ADD2) to keep the civil class.",
              file=sys.stderr)
        return FALLBACK_CLASS


def _schema_has(schema: str, ifc_class: str) -> bool:
    import ifcopenshell.ifcopenshell_wrapper as wrapper
    try:
        wrapper.schema_by_name(schema).declaration_by_name(ifc_class)
        return True
    except RuntimeError:
        return False


#: Pay-item excavation (#364). IfcEarthworksCut is an
#: IfcFeatureElementSubtraction: the schema REQUIRES it to void a host
#: through IfcRelVoidsElement (like an opening), and an Element's class is
#: never hosted that way — the file failed `est-bim validate`. An unhosted
#: cut is therefore written as IfcEarthworksElement with ObjectType
#: EXCAVATION (the class carries no PredefinedType in IFC4X3_ADD2).
EXCAVATION_CLASS = "IfcEarthworksElement"
EXCAVATION_OBJECT_TYPE = "EXCAVATION"


def _unhosted_cut_class(schema: str, ifc_class: str, el_name: str) -> tuple[str, str | None]:
    """(class to emit, ObjectType) — the #364 rewrite for an unhosted cut."""
    if ifc_class != "IfcEarthworksCut" or not _schema_has(schema, EXCAVATION_CLASS):
        return ifc_class, None
    print(f"note: {el_name!r} is an unhosted IfcEarthworksCut (a feature "
          f"subtraction must void a host) — emitting {EXCAVATION_CLASS} "
          f"with ObjectType={EXCAVATION_OBJECT_TYPE!r}, the pay-item "
          "excavation class.", file=sys.stderr)
    return EXCAVATION_CLASS, EXCAVATION_OBJECT_TYPE


def _type_guid_key(type_class: str, type_name: str) -> str:
    """The deterministic-GUID key of one element type. File-wide (no model
    scope): a combined file's structures share one ProjectContext, and a
    type named the same in two of them IS one type."""
    return f"type/{type_class}/{type_name}"


USERDEFINED = "USERDEFINED"


def _predefined_enum(schema: str, ifc_class: str) -> tuple | None:
    """The PredefinedType enumeration `ifc_class` has in `schema`, or None
    when the class carries no PredefinedType (IfcEarthworksElement, and
    IfcVirtualElement in IFC4)."""
    import ifcopenshell.ifcopenshell_wrapper as wrapper
    decl = wrapper.schema_by_name(schema).declaration_by_name(ifc_class)
    for attr in decl.all_attributes():
        if attr.name() == "PredefinedType":
            return attr.type_of_attribute().declared_type().enumeration_items()
    return None


def _check_typing(model) -> None:
    """IFC carries a custom type in ObjectType only beside PredefinedType
    USERDEFINED (the "Object Predefined Type" concept; the CorrectPredefinedType
    where rule), so an element that gives both an object_type and another
    predefined type contradicts itself: one of the two is wrong. And a
    USERDEFINED with nothing to name it is the where rule's failure."""
    for el in model.elements:
        pdt = (el.predefined_type or "").upper()
        if el.object_type and pdt and pdt != USERDEFINED:
            raise ValueError(
                f"{el.name}: object_type {el.object_type!r} with predefined "
                f"type {el.predefined_type!r} - an ObjectType is written only "
                "with PredefinedType USERDEFINED; drop one of the two")
        if pdt == USERDEFINED and not el.object_type:
            raise ValueError(f"{el.name}: predefined type USERDEFINED needs "
                             "an object_type to name it")


def _object_typing(schema: str, ifc_class: str, wanted: str,
                   object_type: str | None, el) -> tuple[str | None, str | None]:
    """(PredefinedType, custom type) an element is written with (#77).

    The custom type rides with USERDEFINED: it is the element's object_type,
    the class it wanted when the schema lacks it (the IFC4 downgrade), or a
    predefined type the schema's enumeration lacks (IFC4 has no PIERCAP).
    A class with no PredefinedType carries the custom type alone."""
    enum = _predefined_enum(schema, ifc_class)
    if ifc_class != wanted:
        custom, pdt = wanted, None
    else:
        custom, pdt = object_type or el.object_type, el.predefined_type
    if enum is None:
        return None, custom or pdt
    if custom:
        return USERDEFINED, custom
    if pdt and pdt.upper() not in enum:
        return USERDEFINED, pdt
    return (pdt.upper() if pdt else None), None


def _assign_type(run, f, ctx, cache: dict, product, el, ifc_class: str,
                 typing: tuple = (None, None)):
    """Relate `product` to the IfcTypeObject of its (class, Element.type_name):
    one per distinct (type class, name, typing) in the file, made on first
    use, named `type_name`, carrying the element's `typing` ((PredefinedType,
    custom type), see _object_typing).

    The type class is the occurrence class + "Type" (IfcWall -> IfcWallType).
    A class the schema has no type for (none among the shipped families)
    leaves the occurrence untyped, with a note, and returns None."""
    type_class = f"{ifc_class}Type"
    if not _schema_has(ctx.schema, type_class):
        print(f"{el.name}: {ctx.schema} has no {type_class}; the type "
              f"{el.type_name!r} is not written", file=sys.stderr)
        return None
    pdt, custom = typing
    key = (type_class, el.type_name, pdt, custom)
    t = cache.get(key)
    if t is None:
        t = run("root.create_entity", f, ifc_class=type_class,
                name=el.type_name)
        t.GlobalId = ctx.guid(_type_guid_key(type_class, el.type_name))
        enum = _predefined_enum(ctx.schema, type_class)
        if pdt and enum is not None:
            # a custom type on a type object is its ElementType ("Element
            # Type Predefined Type"); a value the type's enumeration lacks
            # is one too
            if pdt != USERDEFINED and pdt in enum:
                t.PredefinedType = pdt
            else:
                t.PredefinedType = USERDEFINED
                t.ElementType = custom or pdt
        cache[key] = t
    # the api clears the occurrence's PredefinedType and ObjectType when the
    # type carries a predefined type: IFC's rule ("PredefinedType shall only
    # be used if no IfcWallType is assigned"), and the bSI validator's
    # double-typing check. A reader resolves it through the type
    # (ifcopenshell.util.element.get_predefined_type).
    run("type.assign_type", f, related_objects=[product], relating_type=t)
    if (hasattr(product, "PredefinedType")
            and getattr(t, "PredefinedType", None) not in (None, "NOTDEFINED")):
        # the type says what it is, so the occurrence's is unset, not
        # NOTDEFINED: CorrectPredefinedType ("unset, e.g. because a type is
        # associated") and bSI's OJT001 (#94)
        product.PredefinedType = None
    return t


#: one IfcReinforcingBarType per bar size: "Reinforcing bar #5"
BAR_TYPE_NAME = "Reinforcing bar #{size}"


def _bar_types(run, f, ctx, products: list) -> None:
    """Type every sized bar (Element.bar_size) to one IfcReinforcingBarType
    per size, with the size's NominalDiameter and CrossSectionArea (file
    units: metres) and BarSurface TEXTURED (deformed bar). The type stays
    NOTDEFINED: one size holds main bars and ligatures both, so each
    occurrence keeps its own PredefinedType.

    Written after the sweep numbers the file's other roots, so no existing
    GlobalId moves: the type is keyed like any type (class and name), its
    IfcRelDefinesByType by the type it relates."""
    from bimforge.author.primitives import BAR_PROPS
    by_size: dict = {}
    for product, el in products:
        if el.bar_size not in BAR_PROPS:
            raise ValueError(f"{el.name}: bar_size {el.bar_size!r} is not an "
                             f"ASTM bar number ({min(BAR_PROPS)}-{max(BAR_PROPS)})")
        by_size.setdefault(el.bar_size, []).append(product)
    in_m = 0.0254
    for size in sorted(by_size):
        name = BAR_TYPE_NAME.format(size=size)
        t = run("root.create_entity", f, ifc_class="IfcReinforcingBarType",
                name=name)
        t.GlobalId = ctx.guid(_type_guid_key("IfcReinforcingBarType", name))
        dia_in, area_in2, _plf = BAR_PROPS[size]
        t.NominalDiameter = dia_in * in_m
        t.CrossSectionArea = area_in2 * in_m * in_m
        t.BarSurface = "TEXTURED"
        rel = run("type.assign_type", f, related_objects=by_size[size],
                  relating_type=t)
        rel.GlobalId = ctx.guid(f"rel/IfcRelDefinesByType/{t.GlobalId}")


def _late_typing(run, f, ctx, cache: dict, late: list) -> None:
    """Type and give property sets to the Element.typed_late elements, after
    the sweep, every root keyed: the type as any type (`_assign_type`), its
    IfcRelDefinesByType by the type, a property set by its owner and name,
    its IfcRelDefinesByProperties by the set (the embedders' keys,
    docs/globalid-contract.md)."""
    for product, el, ifc_class, typing in late:
        t = el.type_name and _assign_type(run, f, ctx, cache, product, el,
                                          ifc_class, typing)
        if t:
            for rel in t.Types or ():
                rel.GlobalId = ctx.guid(f"rel/IfcRelDefinesByType/{t.GlobalId}")
        for pset_name, props in (el.psets or {}).items():
            if not props:
                continue
            pset = run("pset.add_pset", f, product=product, name=pset_name)
            run("pset.edit_pset", f, pset=pset,
                properties=_pset_properties(f, props, ctx.ft_to_m, pset_name))
            pset.GlobalId = ctx.guid(f"pset/{product.GlobalId}/{pset_name}")
            for rel in pset.DefinesOccurrence or ():
                rel.GlobalId = ctx.guid(
                    f"rel/IfcRelDefinesByProperties/{pset.GlobalId}")


def _family_classes(f, ctx, classed: list) -> None:
    """Reference each Element.family_class (M.1): one IfcClassification for
    the family dictionary (`family_dictionary.system`, its Name the one the
    pay readers skip), one IfcClassificationReference per class, its Code
    as Identification and its bSDD URI as Location, and one
    IfcRelAssociatesClassification per class, keyed by the reference
    (stable_ids' key for it). After the sweep, so nothing renumbers."""
    if not classed:
        return
    from bimforge.author import family_dictionary as fd
    from bimforge.bim.stable_ids import _ref
    sysd = fd.system()
    system = f.create_entity("IfcClassification", Name=sysd["name"],
                             Source=sysd["source"], Edition=sysd["edition"])
    # the system's URI: Location in IFC4, Specification in IFC4X3
    for attr in ("Specification", "Location"):
        if hasattr(system, attr):
            setattr(system, attr, sysd["location"])
            break
    by_code: dict = {}
    for product, code in classed:
        by_code.setdefault(code, []).append(product)
    for code in sorted(by_code):
        ref = f.create_entity(
            "IfcClassificationReference", Identification=code,
            Name=fd.type_name(code), Location=fd.class_uri(code),
            ReferencedSource=system)
        rel = f.create_entity(
            "IfcRelAssociatesClassification",
            GlobalId=ctx.guid(f"rel/IfcRelAssociatesClassification/{_ref(ref)}"),
            RelatedObjects=by_code[code], RelatingClassification=ref)


def _layer_axis_length(el, t_ft: float) -> float:
    """The axis length of a layered element (`Element.layer_thickness_ft`),
    checked against the wall concept the field promises: a prism whose base,
    in its own frame, runs from x = 0 to the length and from y = 0 to the
    layer's thickness. Anything else is refused by name, before any of it
    is written."""
    base = getattr(el.geometry, "base", None)
    if not base:
        raise ValueError(f"{el.name}: layer_thickness_ft needs a prism "
                         f"geometry with a base, got {type(el.geometry).__name__}")
    xs, ys = [x for x, _y in base], [y for _x, y in base]
    tol = 1e-6 * max(1.0, max(xs) - min(xs), t_ft)
    if (abs(min(xs)) > tol or max(xs) <= tol or abs(min(ys)) > tol
            or abs(max(ys) - t_ft) > tol):
        raise ValueError(
            f"{el.name}: layer_thickness_ft needs its base in its own frame, "
            f"x from 0 along the axis and y from 0 to {t_ft} ft; its base spans "
            f"x {min(xs):.4f}..{max(xs):.4f}, y {min(ys):.4f}..{max(ys):.4f}")
    return max(xs)


def _material_layers(run, f, ctx, mctx, layered: list) -> None:
    """Write each Element.layer_thickness_ft (X.6) as the IFC wall concept
    "IfcWall with IfcMaterialLayerSetUsage": one single-layer
    IfcMaterialLayerSet per type, its layer the element's own IfcMaterial,
    associated to the type; on each element an IfcMaterialLayerSetUsage of
    it in place of the plain material (LayerSetDirection AXIS2, the layer
    from the axis toward +y) and an 'Axis' polyline along its local +x.
    After the sweep, every relationship keyed, so nothing renumbers: the
    type's by its layer set's name, an element's by the element."""
    if not layered:
        return
    import ifcopenshell.util.element as ue
    k = ctx.ft_to_m
    axis_ctx = next((c for c in f.by_type("IfcGeometricRepresentationSubContext")
                     if c.ContextIdentifier == "Axis"), None) or run(
        "context.add_context", f, context_type="Model",
        context_identifier="Axis", target_view="MODEL_VIEW", parent=mctx)
    sets: dict = {}            # type GlobalId -> (thickness ft, layer set)
    for product, el in layered:
        el_type = ue.get_type(product)
        material = ue.get_material(product)
        if el_type is None or material is None or not material.is_a("IfcMaterial"):
            raise ValueError(f"{el.name}: layer_thickness_ft needs a type and "
                             f"a plain material, got {el_type} / {material}")
        t_ft = float(el.layer_thickness_ft)
        length_ft = _layer_axis_length(el, t_ft)
        if el_type.GlobalId not in sets:
            layer = f.create_entity("IfcMaterialLayer", Material=material,
                                    LayerThickness=t_ft * k, Name=material.Name)
            lset = f.create_entity("IfcMaterialLayerSet", MaterialLayers=[layer],
                                   LayerSetName=el_type.Name)
            f.create_entity(
                "IfcRelAssociatesMaterial",
                GlobalId=ctx.guid("rel/IfcRelAssociatesMaterial/"
                                  f"IfcMaterialLayerSet:{el_type.Name}"),
                RelatedObjects=[el_type], RelatingMaterial=lset)
            sets[el_type.GlobalId] = (t_ft, lset)
        t0, lset = sets[el_type.GlobalId]
        if abs(t0 - t_ft) > 1e-9:
            raise ValueError(f"{el.name}: layer {t_ft} ft, but its type "
                             f"{el_type.Name!r} is a {t0} ft layer")
        for rel in list(product.HasAssociations or ()):
            if rel.is_a("IfcRelAssociatesMaterial"):
                rest = [o for o in rel.RelatedObjects if o != product]
                if rest:
                    rel.RelatedObjects = rest
                else:
                    f.remove(rel)
        usage = f.create_entity(
            "IfcMaterialLayerSetUsage", ForLayerSet=lset,
            LayerSetDirection="AXIS2", DirectionSense="POSITIVE",
            OffsetFromReferenceLine=0.0)
        f.create_entity(
            "IfcRelAssociatesMaterial",
            GlobalId=ctx.guid("rel/IfcRelAssociatesMaterial/"
                              f"IfcMaterialLayerSetUsage/{product.GlobalId}"),
            RelatedObjects=[product], RelatingMaterial=usage)
        length = length_ft * k
        axis = f.create_entity("IfcPolyline", Points=[
            f.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
            f.create_entity("IfcCartesianPoint", Coordinates=(length, 0.0))])
        shape = product.Representation
        shape.Representations = [f.create_entity(
            "IfcShapeRepresentation", ContextOfItems=axis_ctx,
            RepresentationIdentifier="Axis", RepresentationType="Curve2D",
            Items=[axis])] + list(shape.Representations)


def _dimensions(run, f, ctx, dimensioned: list) -> None:
    """Write each element's Element.dimensions (M.2) as BIMForge_Dimensions,
    each property the measure the family dictionary gives it, a length
    scaled from feet. An element carries every dimension its class requires
    and none it does not declare; anything else fails the build. A text
    dimension is an IfcLabel. After the sweep, the set
    keyed by its owner and name, its IfcRelDefinesByProperties by the set."""
    from bimforge.author import family_dictionary as fd
    for product, el in dimensioned:
        declared = fd.dimensions(el.family_class) if el.family_class else []
        required = (fd.required_dimensions(el.family_class)
                    if el.family_class else [])
        given = set(el.dimensions)
        if not set(required) <= given <= set(declared):
            raise ValueError(
                f"{el.name}: dimensions {sorted(given)}, but its class "
                f"{el.family_class!r} requires {sorted(required)} and "
                f"declares {sorted(declared)}")
        if not given:
            continue
        props = {}
        for code in declared:
            if code not in given:
                continue                    # an optional dimension
            ifc_type, scales = fd.measure(code)
            if ifc_type == fd.TEXT[0]:
                props[code] = f.create_entity(ifc_type, str(el.dimensions[code]))
                continue
            value = float(el.dimensions[code]) * (ctx.ft_to_m if scales else 1.0)
            props[code] = f.create_entity(ifc_type, round(value, 9))
        pset = run("pset.add_pset", f, product=product, name=fd.DIMENSIONS)
        run("pset.edit_pset", f, pset=pset, properties=props)
        pset.GlobalId = ctx.guid(f"pset/{product.GlobalId}/{fd.DIMENSIONS}")
        for rel in pset.DefinesOccurrence or ():
            rel.GlobalId = ctx.guid(f"rel/IfcRelDefinesByProperties/{pset.GlobalId}")


def _quantity_sets(f, ctx, quantified: list) -> None:
    """Write the quantity sets (M.17) the element loop left for after the
    sweep: each element's standard set, unless its family's own was
    written in the loop, and its BIMForge_BaseQuantities. Each set is keyed
    by its owner and name, its IfcRelDefinesByProperties by the set (as
    BIMForge_Dimensions is), so no GlobalId the sweep numbered moves."""
    for product, sets in quantified:
        for name, rows in sets.items():
            qto = write_set(f, product, name, rows)
            qto.GlobalId = ctx.guid(f"qto/{product.GlobalId}/{name}")
            for rel in qto.DefinesOccurrence or ():
                rel.GlobalId = ctx.guid(
                    f"rel/IfcRelDefinesByProperties/{qto.GlobalId}")


def _routes(run, f, ctx, routed: list) -> None:
    """Write each routed element's BIMForge_Route (M.8): its Route (a
    `modified.ROUTES` value; "bespoke" when only `based_on` is set), the
    class it is BasedOn, and each difference as an IfcComplexProperty
    (UsageName "Difference") of Standard, Actual and Source, a length in
    the file's metres. After the sweep, keyed as BIMForge_Dimensions is."""
    from bimforge.author import modified as mod
    for product, el in routed:
        route = el.route or "bespoke"
        if route not in mod.ROUTES:
            raise ValueError(f"{el.name}: route {route!r} must be one of "
                             f"{mod.ROUTES}")
        props = {"Route": f.create_entity("IfcLabel", route)}
        based = el.based_on or el.family_class
        if based:
            props["BasedOn"] = f.create_entity("IfcLabel", based)
        pset = run("pset.add_pset", f, product=product, name=mod.ROUTE_PSET)
        run("pset.edit_pset", f, pset=pset, properties=props)
        # a property set's names are unique (IfcPropertySet WR31)
        names = list(props) + [d["name"] for d in el.differences]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise ValueError(f"{el.name}: {mod.ROUTE_PSET} would name "
                             f"{', '.join(map(repr, twice))} twice")
        extra = [_difference_property(f, ctx, d) for d in el.differences]
        if extra:
            pset.HasProperties = list(pset.HasProperties) + extra
        pset.GlobalId = ctx.guid(f"pset/{product.GlobalId}/{mod.ROUTE_PSET}")
        for rel in pset.DefinesOccurrence or ():
            rel.GlobalId = ctx.guid(f"rel/IfcRelDefinesByProperties/{pset.GlobalId}")


def _difference_property(f, ctx, d: dict):
    """One difference {name, standard, actual, source} as an
    IfcComplexProperty: Standard (left out for a value the project added)
    and Actual in the measure `modified.difference_measure` gives the name,
    a length scaled from feet, text (or a list, as written) an IfcLabel;
    Source an IfcLabel."""
    from bimforge.author import modified as mod
    ifc_type, per_ft = mod.difference_measure(d["name"])

    def single(name, value):
        if isinstance(value, str):
            nv = f.create_entity("IfcLabel", value)
        elif not isinstance(value, (int, float)):     # a list: an outline
            nv = f.create_entity("IfcLabel", str(value))
        else:
            v = float(value) * (per_ft * ctx.ft_to_m if per_ft else 1.0)
            nv = f.create_entity(ifc_type, round(v, 9))
        return f.create_entity("IfcPropertySingleValue", Name=name,
                               NominalValue=nv)

    parts = []
    if d.get("standard") is not None:
        parts.append(single("Standard", d["standard"]))
    parts.append(single("Actual", d["actual"]))
    if d.get("source"):
        parts.append(f.create_entity("IfcPropertySingleValue", Name="Source",
                                     NominalValue=f.create_entity(
                                         "IfcLabel", d["source"])))
    return f.create_entity("IfcComplexProperty", Name=d["name"],
                           UsageName=mod.DIFFERENCE, HasProperties=parts)


def _declare_types(run, f, project) -> None:
    """Declare every IfcTypeObject to the IfcProject (IfcRelDeclares, the
    Project Declaration concept): a type nothing declares sits outside the
    project. An untyped file declares nothing.

    Keyed as the embedders key a relationship (stable_ids:
    `rel/IfcRelDeclares/<project id>` under the project's GlobalId), so a
    cost schedule cost5d declares later joins this one and its re-key
    (key_relationships) leaves the id alone. Written after the sweep, so
    no existing GlobalId moves."""
    from bimforge.bim import stable_ids
    types = f.by_type("IfcTypeObject")
    if not types:
        return
    rel = run("project.assign_declaration", f, definitions=types,
              relating_context=project)
    rel.GlobalId = stable_ids.stable_id(
        f, f"rel/IfcRelDeclares/{project.GlobalId}")


def _check_parts(model) -> None:
    """Every Element.part_of names another element of the same model, and
    the whole/part links form a tree: no cycle, no part that is also a cut
    voiding a host (a feature hangs off its host, not under a whole)."""
    names = {el.name for el in model.elements}
    parent = {el.name: el.part_of for el in model.elements if el.part_of}
    for name, whole in parent.items():
        if whole not in names:
            raise ValueError(f"{name}: part_of {whole!r}, which is not an "
                             f"element of {model.name!r}")
        if whole == name:
            raise ValueError(f"{name}: part_of itself")
        if getattr(model.element(name), "voids", None):
            raise ValueError(f"{name}: a cut that voids a host cannot also "
                             f"be part of {whole!r}")
        seen, node = {name}, whole
        while node in parent:
            node = parent[node]
            if node in seen:
                raise ValueError(f"{name}: part_of cycle through {node!r}")
            seen.add(node)


def _place_product(run, f, product, el, ft_to_m: float) -> None:
    """Put one product at its Element's model-frame x/y/z.

    Shared by the element loop and the OPENING loop: openings used to skip
    this entirely, so a void stayed at the origin while its host moved and
    the host emitted solid (issue #131). emit_step has always placed
    openings, so the two emitters silently disagreed — one function, called
    from both loops, is what keeps them from drifting apart again.
    """
    mtx = np.eye(4)
    if el.bearing_deg:
        # Rotate about +Z (element-local origin) BEFORE the translation.
        # Guarded so bearing_deg == 0 leaves the identity 3x3 byte-identical
        # to before (no computed cos/sin introducing -0.0 / 1e-17).
        th = math.radians(el.bearing_deg)
        c, s = math.cos(th), math.sin(th)
        mtx[0, 0], mtx[0, 1] = c, -s
        mtx[1, 0], mtx[1, 1] = s, c
    mtx[0, 3] = el.x_ft * ft_to_m
    mtx[1, 3] = el.y_ft * ft_to_m
    mtx[2, 3] = el.z_ft * ft_to_m
    run("geometry.edit_object_placement", f, product=product, matrix=mtx)


# ------------------------------------------------------------- annotations
def _emit_annotation_plan(f, run, plan, anno_ctx, storey, ctx, guid_key,
                          layer_cache) -> None:
    """One AnnotationPlan (#195) as an IfcAnnotation whose representation is a
    set of IfcMappedItems: each unique stamp becomes ONE IfcRepresentationMap
    (built once, in the plan's deterministic stamp order) and each placement a
    mapped item with a rotate+translate transform. Coordinates scale ft -> m;
    rotation-derived ratios round to 9 dp (the TrueNorth precedent)."""
    k = ctx.ft_to_m
    repmaps: dict[str, object] = {}
    for key, polys in plan.stamps.items():
        curves = [
            f.create_entity("IfcPolyline", Points=[
                f.create_entity("IfcCartesianPoint",
                                Coordinates=(round(x * k, 9), round(y * k, 9), 0.0))
                for x, y in poly])
            for poly in polys]
        src = f.create_entity(
            "IfcShapeRepresentation", ContextOfItems=anno_ctx,
            RepresentationIdentifier="Annotation",
            RepresentationType="GeometricCurveSet", Items=curves)
        origin = f.create_entity(
            "IfcAxis2Placement3D",
            Location=f.create_entity("IfcCartesianPoint",
                                     Coordinates=(0.0, 0.0, 0.0)))
        repmaps[key] = f.create_entity(
            "IfcRepresentationMap", MappingOrigin=origin, MappedRepresentation=src)

    items = []
    for inst in plan.instances:
        th = math.radians(inst.rot_deg)
        c, s = math.cos(th), math.sin(th)
        target = f.create_entity(
            "IfcCartesianTransformationOperator3D",
            Axis1=f.create_entity("IfcDirection",
                                  DirectionRatios=(round(c, 9), round(s, 9), 0.0)),
            Axis2=f.create_entity("IfcDirection",
                                  DirectionRatios=(round(-s, 9), round(c, 9), 0.0)),
            Axis3=f.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0)),
            LocalOrigin=f.create_entity(
                "IfcCartesianPoint",
                Coordinates=(round(inst.x * k, 9), round(inst.y * k, 9), 0.0)),
            Scale=1.0)
        items.append(f.create_entity(
            "IfcMappedItem", MappingSource=repmaps[inst.stamp],
            MappingTarget=target))

    ann = run("root.create_entity", f, ifc_class="IfcAnnotation", name=plan.name)
    ann.GlobalId = ctx.guid(guid_key)
    rep = f.create_entity(
        "IfcShapeRepresentation", ContextOfItems=anno_ctx,
        RepresentationIdentifier="Annotation",
        RepresentationType="MappedRepresentation", Items=items)
    ann.Representation = f.create_entity(
        "IfcProductDefinitionShape", Representations=[rep])
    # audit 0.4 (PlacementForShapeRepresentation): a product with a shape
    # needs a placement. An identity offset on the container's, so the
    # stamps stay where their coordinates say
    ann.ObjectPlacement = f.create_entity(
        "IfcLocalPlacement", PlacementRelTo=storey.ObjectPlacement,
        RelativePlacement=f.create_entity(
            "IfcAxis2Placement3D",
            Location=f.create_entity("IfcCartesianPoint",
                                     Coordinates=(0.0, 0.0, 0.0))))
    run("spatial.assign_container", f, products=[ann], relating_structure=storey)
    if plan.layer:
        lyr = layer_cache.get(plan.layer)
        if lyr is None:
            lyr = f.create_entity("IfcPresentationLayerAssignment",
                                  Name=plan.layer, AssignedItems=[])
            layer_cache[plan.layer] = lyr
        lyr.AssignedItems = tuple(lyr.AssignedItems or ()) + tuple(rep.Items)


def _annotation_guid_key(scope, i, plan):
    return _gk(scope, f"annotation/{i}/{plan.name}")


# ------------------------------------------------------- deterministic order
def _pin_relationship_order(f) -> None:
    """Sort every relationship's entity-list attributes by GlobalId.

    ifcopenshell.api's usecases (spatial/aggregate/classification/pset/unit,
    and whatever a later task adds) merge relationship members through
    Python `set` unions hashed on (step id, FILE POINTER) — a raw memory
    address that differs between two separately-built `ifcopenshell.file`
    objects — so rebuilding an UNCHANGED model can silently reorder a
    relationship's members even though every GlobalId is identical.

    Generic on purpose: every IfcRelationship attribute whose value is a
    non-empty tuple/list of GlobalId-carrying entities is sorted by
    GlobalId, so ANY relationship type a future emitter path creates is
    covered with no allowlist to maintain. (These aggregates are SETs in
    the EXPRESS schema, so order carries no meaning — with the one
    schema-verified exception, IfcRelNests, whose member order IS
    semantically meaningful; it is skipped below rather than normalized.)
    Call AFTER the deterministic GUID sweep so swept roots sort on their
    final GlobalIds. IfcUnitAssignment.Units (same set-union
    nondeterminism, but units have no GlobalId) sorts by UnitType.
    """
    for rel in f.by_type("IfcRelationship"):
        if rel.is_a("IfcRelNests"):
            continue
        for i in range(len(rel)):
            v = rel[i]
            if (isinstance(v, (tuple, list)) and v
                    and all(hasattr(x, "GlobalId") for x in v)):
                rel[i] = tuple(sorted(v, key=lambda e: e.GlobalId))
    for ua in f.by_type("IfcUnitAssignment"):
        ua.Units = tuple(sorted(
            ua.Units, key=lambda u: str(getattr(u, "UnitType", "") or u.is_a())))


# ------------------------------------------------------------ GUID collision
#: the IfcProject's GlobalId key (#74)
PROJECT_GUID_KEY = "root/0/IfcProject"


def _assert_guid_uniqueness(model, *, scope: str = "", spatial_keys=()) -> None:
    """Every authored item's resolved GlobalId must be unique.

    `StructureModel.add` only rejects duplicate NAMES; an explicit `guid_key`
    override is not similarly checked, so two differently-named items can
    collide on the same GlobalId and silently corrupt the IFC (two IfcRoots
    claiming one identity). The keyed roots share ONE GlobalId space —
    elements (`guid_key`), openings (`guid_key`), assemblies
    (`assembly/<name>`) and annotation plans (`annotation/<i>/<name>`) — and
    the deterministic sweep's `assigned` set dedupes by value, so a collision
    between ANY two of them writes duplicate identities. Check the whole space
    under the same scope prefix the writer uses; fail loud before any write,
    naming every colliding item."""
    by_guid: dict[str, list[str]] = {}

    def note(key: str, label: str) -> None:
        by_guid.setdefault(model.ctx.guid(_gk(scope, key)), []).append(label)

    for el in model.elements:
        note(el.guid_key, el.name)
    for _host, op in model.openings:
        note(op.guid_key, f"opening {op.name}")
    for asm_name in model.assemblies:
        note(f"assembly/{asm_name}", f"assembly {asm_name}")
    for grp_name in getattr(model, "groups", None) or {}:
        note(f"group/{grp_name}", f"group {grp_name}")
    # one named type is ONE IfcTypeObject: its GlobalId is keyed by class
    # and name, so two predefined types under one name would be two type
    # objects with one GlobalId. Refused here, before any write.
    pdts: dict = {}
    for el in model.elements:
        if el.type_name:
            typing = (f"USERDEFINED {el.object_type}" if el.object_type
                      else el.predefined_type)
            pdts.setdefault((el.ifc_class, el.type_name), {}).setdefault(
                typing, []).append(el.name)
    for (cls, name), by_pdt in sorted(pdts.items()):
        if len(by_pdt) > 1:
            detail = "; ".join(f"{p or 'none'}: {', '.join(sorted(n)[:3])}"
                               for p, n in sorted(by_pdt.items(),
                                                  key=lambda kv: str(kv[0])))
            raise ValueError(
                f"{model.name}: type {name!r} ({cls}Type) is given more than "
                f"one predefined type ({detail}); one named type has one")
    for key, label in sorted({
            (_type_guid_key(f"{el.ifc_class}Type", el.type_name),
             f"type {el.type_name}")
            for el in model.elements if el.type_name}):
        by_guid.setdefault(model.ctx.guid(key), []).append(label)   # unscoped
    for i, plan in enumerate(getattr(model, "annotations", None) or []):
        note(f"annotation/{i}/{plan.name}", f"annotation {plan.name}")
    for key, label in spatial_keys:
        note(key, label)
    by_guid.setdefault(model.ctx.guid(PROJECT_GUID_KEY), []).append(
        "the project")                                          # unscoped

    collisions = {g: names for g, names in by_guid.items() if len(names) > 1}
    if not collisions:
        return
    detail = "; ".join(f"{{{', '.join(sorted(names))}}}"
                       for names in collisions.values())
    raise DuplicateGuidError(
        f"{model.name}: {len(collisions)} GlobalId collision(s) — items "
        f"{detail} resolve to the same GlobalId (duplicate/shared guid_key). "
        "Explicit guid_key overrides must be unique.")


# ---------------------------------------------------------------- the writer
def _gk(scope: str, key: str) -> str:
    """GUID key, namespaced by structure. In a combined (multi-structure) file
    two structures can share an element name — and the default guid_key is
    ``element/<name>`` — so without a per-structure prefix their GlobalIds
    collide. An empty scope returns the key unchanged, so a single-structure
    emit stays byte-identical to historical output.

    The prefix is length-tagged (``<len(scope)>:<scope><key>``) so the map is
    injective regardless of what characters a structure name or key contains —
    a plain separator like ``::`` is NOT injective (scope="a::b",key="c" would
    collide with scope="a",key="b::c")."""
    return f"{len(scope)}:{scope}{key}" if scope else key


def _ctx_site_identity(ctx):
    """The ProjectContext fields that define the shared IfcSite, its georeference
    and the GUID space. Every structure in a combined model must agree on these,
    or combining them would silently adopt the first structure's site/datum."""
    return (ctx.schema, ctx.name, ctx.long_name, ctx.epsg,
            ctx.base_e, ctx.base_n, ctx.base_h, ctx.ft_to_m, ctx.guid_ns,
            ctx.site_name, ctx.site_desc, ctx.crs_desc,
            ctx.geodetic_datum, ctx.vertical_datum)


# ------------------------------------------------- IFC4X3 facility tree (#318)
class _Home:
    """Where one structure's products are contained.

    The building path has one container (the storey). The facility path has
    the facility (or, for kind `site`, the IfcSite) plus one part per distinct
    `Element.spatial_part`. `keyed` lists the spatial entities that carry an
    explicit GlobalId, so the deterministic sweep leaves them alone. `site` is
    the IfcSite: a ground surface (the existing ground, IfcGeographicElement
    TERRAIN, or a design surface such as the finished grade) is always
    contained there, whatever the tree, because IFC 4.3 lists IfcSite as
    IfcGeographicElement's spatial container (a storey belongs to a building,
    a road to its road)."""

    def __init__(self, default, parts=None, keyed=(), owner="", site=None):
        self.default = default
        self.parts = parts or {}
        self.keyed = list(keyed)
        self.owner = owner
        self.site = site

    def container_for(self, el):
        from bimforge.terrain.attach import is_ground_surface
        if self.site is not None and is_ground_surface(el):
            return self.site
        part = getattr(el, "spatial_part", None)
        if part is not None and part.name in self.parts:
            return self.parts[part.name]
        return self.default

    def container_for_assembly(self, asm_name, members):
        """An IfcElementAssembly's members leave their container when they are
        aggregated (ifcopenshell's aggregate.assign_object unassigns it), so
        the ASSEMBLY carries their part. Members spread over several parts
        cannot be expressed (one assembly has one container), so that is
        refused rather than silently emptying a part."""
        if not self.parts or not members:
            return self.default
        containers = {self.container_for(el).id(): self.container_for(el)
                      for el in members}
        if len(containers) > 1:
            names = sorted(c.Name or "" for c in containers.values())
            raise ValueError(
                f"{self.owner}: assembly {asm_name!r} spans spatial "
                f"containers {names}: an IfcElementAssembly is contained in "
                "ONE spatial structure; give its members one spatial_part")
        return next(iter(containers.values()))


def _effective_facilities(models, schema):
    """Per model, its ctx.facility if the schema can express it, else None
    (the building tree). `facility: building` is None on every schema."""
    from bimforge.author.spatial import schema_has_facilities
    out = []
    for m in models:
        fac = getattr(m.ctx, "facility", None)
        if fac is not None and fac.is_building:
            # facility: building asks for the building tree by name (C.13),
            # which is what IFC4 writes anyway: no note
            fac = None
        elif fac is not None and not schema_has_facilities(schema):
            print(f"note: {m.name!r}: project.facility ({fac.kind}) is ignored "
                  f"under schema {schema}; the facility tree is IFC4X3-only. "
                  "Set project.schema: IFC4X3_ADD2 to write it (most viewers "
                  "cannot open IFC4X3).", file=sys.stderr)
            fac = None
        if fac is None and any(getattr(e, "spatial_part", None)
                               for e in m.elements):
            print(f"note: {m.name!r}: elements carry spatial_part but the "
                  "project has no IFC4X3 facility; parts are ignored.",
                  file=sys.stderr)
        out.append(fac)
    return out


def _model_parts(m, fac):
    """Distinct parts of a model, ancestors included, parents before their
    children, otherwise in first-appearance order: name -> part. A bare-name
    reference (a parent written by name only) resolves to the part declared in
    full; two full declarations of one name that differ are a spec error."""
    parts: dict = {}
    if fac is None or fac.part_class is None:
        return parts
    for el in m.elements:
        part = getattr(el, "spatial_part", None)
        if part is None:
            continue
        for node in part.lineage():
            seen = parts.get(node.name)
            if seen is None or (seen.bare and not node.bare):
                parts[node.name] = node
            elif not node.bare and seen != node:
                raise ValueError(
                    f"{m.name}: spatial part {node.name!r} is declared twice "
                    f"with different types ({seen} vs {node}, on {el.name!r})")
    # a bare reference first seen before its full declaration was registered
    # out of order: re-sort so every parent precedes its children
    ordered: dict = {}

    def visit(name, stack=()):
        if name in ordered:
            return
        if name in stack:
            raise ValueError(f"{m.name}: spatial part parent cycle through {name!r}")
        part = parts[name]
        if part.parent is not None:
            visit(part.parent.name, (*stack, name))
        ordered[name] = parts[name]
    for name in list(parts):
        visit(name)
    return ordered


def _spatial_keys(m, fac):
    """(guid key, label) for the spatial entities given explicit GlobalIds."""
    if fac is None or fac.facility_class is None:
        return []
    keys = [("spatial/facility", f"facility {fac.name or m.name}")]
    keys += [(f"spatial/part/{name}", f"spatial part {name}")
             for name in _model_parts(m, fac)]
    return keys


def _facility_tree(run, f, ctx, models, facilities, site, project, combined):
    """Build Site > facility > parts (and, for a model with no facility in a
    mixed combined file, the usual Building > Storey). Returns one _Home per
    model. Entities first, then aggregates, then origin placements: the
    same discipline as the building path, so the sweep's file order (and so
    every swept GlobalId) is a function of the models alone."""
    from bimforge.author.spatial import resolve_part_type, resolve_predefined

    homes, spatials, aggregates = [], [], []
    for m, fac in zip(models, facilities):
        scope = m.name if combined else ""
        if fac is None:
            building = run("root.create_entity", f, ifc_class="IfcBuilding",
                           name=m.name)
            storey = run("root.create_entity", f,
                         ifc_class="IfcBuildingStorey", name=m.name)
            spatials += [building, storey]
            aggregates += [(building, site), (storey, building)]
            homes.append(_Home(storey, owner=m.name, site=site))
            continue
        if fac.facility_class is None:              # kind: site
            if any(getattr(e, "spatial_part", None) for e in m.elements):
                print(f"note: {m.name!r}: facility kind 'site' has no parts; "
                      "spatial_part is ignored and elements are contained in "
                      "the IfcSite.", file=sys.stderr)
            homes.append(_Home(site, owner=m.name, site=site))
            continue
        facility = run("root.create_entity", f, ifc_class=fac.facility_class,
                       name=fac.name or m.name)
        facility.GlobalId = ctx.guid(_gk(scope, "spatial/facility"))
        pdt, obj = resolve_predefined(ctx.schema, fac.facility_class,
                                      fac.predefined_type)
        if pdt is not None:
            facility.PredefinedType = pdt
        facility.ObjectType = obj
        spatials.append(facility)
        aggregates.append((facility, site))
        parts = {}
        model_parts = _model_parts(m, fac)
        for name, part in model_parts.items():
            ent = run("root.create_entity", f, ifc_class=fac.part_class,
                      name=name)
            ent.GlobalId = ctx.guid(_gk(scope, f"spatial/part/{name}"))
            pdt, obj = resolve_part_type(ctx.schema, fac.part_class, part)
            ent.PredefinedType = pdt
            ent.ObjectType = obj
            # UsageType is REQUIRED on every IfcFacilityPart in IFC4X3_ADD2.
            ent.UsageType = part.usage_type or "NOTDEFINED"
            spatials.append(ent)
            parent = model_parts[name].parent
            aggregates.append((ent, parts[parent.name] if parent else facility))
            parts[name] = ent
        homes.append(_Home(facility, parts,
                           keyed=[facility, *parts.values()], owner=m.name,
                           site=site))

    run("aggregate.assign_object", f, products=[site], relating_object=project)
    for child, parent in aggregates:
        run("aggregate.assign_object", f, products=[child],
            relating_object=parent)
    for spatial in (site, *spatials):
        run("geometry.edit_object_placement", f, product=spatial,
            matrix=np.eye(4))
    return homes


#: How an exact alignment sweep is written (`StructureModel.ifc_sweeps`,
#: spec `ifc: {sweeps: mesh}`; overridden for one emit by `emit_ifc(sweeps=)`
#: / spec `outputs.ifc_sweeps`). "exact": IfcSectionedSolidHorizontal on the
#: IfcAlignment's curve (IFC4X3), the entity the schema defines for it.
#: "mesh": the same solid as a closed faceted brep (coplanar facets merged),
#: for a consumer that cannot draw the sectioned solid as a solid: ifcopenshell
#: 0.8.5 (Bonsai 0.8.x) misplaces every cross-section by an offset that grows
#: with distance along the curve, 0.9 (FreeCAD's native importer, Bonsai 0.9)
#: lofts it as an open shell (#9820), and Revit does not open IFC4X3 at all.
#: The IfcAlignment is written either way, so stationing, sections and
#: layout keep their line. A second "Body-FallBack" representation beside
#: the sweep was measured and rejected: ifcopenshell's iterator draws BOTH,
#: so every reader built on it (the takeoff, the solid-body gate, Bonsai)
#: would see the body twice.
SWEEP_MODES = ("exact", "mesh")


def sweep_mode(model, override: str | None = None) -> str:
    """The mode one model's sweeps are written in: `override` when given,
    else the model's own `ifc_sweeps`; refused unless in SWEEP_MODES."""
    mode = override if override is not None else getattr(model, "ifc_sweeps",
                                                         "exact")
    if mode not in SWEEP_MODES:
        raise ValueError(f"{model.name}: ifc_sweeps {mode!r} must be one of "
                         f"{SWEEP_MODES}")
    return mode


def emit_ifc(model, path: str, paycodes=None, *, allow_local: bool = False,
             stylepack=None, sweeps: str | None = None, source=None,
             source_name: str | None = None, identify: bool = True) -> str:
    """Emit one structure. A thin wrapper over emit_combined_ifc so the single-
    and multi-structure paths share one writer (issue #188)."""
    return emit_combined_ifc([model], path, paycodes,
                             allow_local=allow_local, stylepack=stylepack,
                             sweeps=sweeps, source=source,
                             source_name=source_name, identify=identify)


def emit_combined_ifc(models, path: str, paycodes=None, *,
                      allow_local: bool = False, stylepack=None,
                      sweeps: str | None = None, source=None,
                      source_name: str | None = None,
                      identify: bool = True) -> str:
    """Emit one or more structures into a single IFC, each structure as its own
    named IfcBuilding under one shared IfcSite (issue #188, Lever A).

    The Bonsai outliner mirrors the spatial-decomposition tree, so giving each
    structure its own building makes a multi-structure model navigable instead
    of collapsing to one flat storey. A single structure degenerates to one
    building (named after the structure, not the old hardcoded "Building") and
    is emitted byte-for-byte as before apart from that name.

    Under IFC4X3, a model whose ctx carries a `facility` (#318) becomes its own
    IfcBridge/IfcRoad/... (or, kind `site`, is contained in the IfcSite) with
    one facility part per distinct `Element.spatial_part` — see
    bimforge.author.spatial. Without one, or under IFC4, nothing changes.

    `source` is the canonical source the models were built from, and
    `source_name` its name, for the file's BIMForge_Model set
    (bimforge.bim.model_identity, M.6); without a source the file as
    emitted identifies itself. `identify=False` writes no set: federate's
    target, which gets its own once the sources are in.

    Each element's quantities are in its class's standard set and
    BIMForge_BaseQuantities (M.17). The old generic Qto_BaseQuantities,
    written beside them through 0.1.135, is not written (0.1.136), so a
    file holds to buildingSMART's QTY001."""
    from ifcopenshell.api import run

    if not models:
        raise ValueError("emit_combined_ifc: no models to emit")
    if sweeps is not None and sweeps not in SWEEP_MODES:
        raise ValueError(f"emit_combined_ifc: sweeps={sweeps!r} is not one of "
                         f"{SWEEP_MODES}")
    for m in models:
        sweep_mode(m, sweeps)                    # refused before any write
    combined = len(models) > 1
    ctx = models[0].ctx

    if combined:
        names = [m.name for m in models]
        if len(set(names)) != len(names):
            dupe = sorted({n for n in names if names.count(n) > 1})
            raise ValueError(
                "emit_combined_ifc: structure names must be unique — each "
                f"becomes an IfcBuilding; duplicates {dupe}")
        for m in models[1:]:
            if _ctx_site_identity(m.ctx) != _ctx_site_identity(ctx):
                raise GeoreferenceError(
                    f"emit_combined_ifc: {m.name!r} has a different "
                    "ProjectContext (site/EPSG/datum/GUID-namespace) than "
                    f"{models[0].name!r} — a combined model shares ONE IfcSite, "
                    "so every structure must share one project context.")

    if ctx.epsg is None and not allow_local:
        raise GeoreferenceError(
            f"{ctx.name}: ProjectContext has no EPSG — a local-only IFC is a "
            "drift bug unless deliberate. Set project.epsg, or pass "
            "allow_local=True (est-bim build: outputs.ifc_allow_local: true).")

    facilities = _effective_facilities(models, ctx.schema)
    for m, fac in zip(models, facilities):
        scope = m.name if combined else ""
        _assert_guid_uniqueness(m, scope=scope,
                                spatial_keys=_spatial_keys(m, fac))

    f = run("project.create_file", version=ctx.schema)
    project = run("root.create_entity", f, ifc_class="IfcProject", name=ctx.name)
    # keyed, not left to the sweep (#74): the embedders key their schedules
    # and cost items under this id. PROJECT_GUID_KEY is the key the sweep
    # gave it as the file's first root, so files built before keep theirs
    project.GlobalId = ctx.guid(PROJECT_GUID_KEY)
    project.LongName = ctx.long_name or None
    # C.4: kg because weights are written in kg (IFC's SI mass unit is the
    # gram, which a file declaring none leaves its reader to assume), and
    # radians because alignment segments and revolutions carry them
    run("unit.assign_unit", f, units=[
        run("unit.add_si_unit", f, unit_type="LENGTHUNIT"),
        run("unit.add_si_unit", f, unit_type="AREAUNIT"),
        run("unit.add_si_unit", f, unit_type="VOLUMEUNIT"),
        run("unit.add_si_unit", f, unit_type="MASSUNIT", prefix="KILO"),
        run("unit.add_si_unit", f, unit_type="PLANEANGLEUNIT"),
    ])
    mctx = run("context.add_context", f, context_type="Model")
    body = run("context.add_context", f, context_type="Model",
               context_identifier="Body", target_view="MODEL_VIEW", parent=mctx)

    # Project -> Site -> Building -> Storey. The BUILDING level is not
    # decoration: a storey decomposes a building and a site contains
    # buildings, so an importer walking the IfcRelAggregates chain stops dead
    # at a site whose only child is a storey and renders NOTHING — while
    # ifcopenshell.validate() and geom.iterator both pass, because products
    # place absolutely and never traverse the tree (issue #132; dxf2bim's
    # build_ifc has always written this level). The post-emit gate
    # _ifc_spatial_chain_check refuses to ship a file without it.
    #
    # Issue #188: each structure gets its OWN named IfcBuilding under the one
    # shared site, so a combined model's outliner branches per structure. A
    # lone structure is the one-building case, named after the structure —
    # de-hardcoding the old "Building" placeholder.
    site = run("root.create_entity", f, ifc_class="IfcSite",
               name=ctx.site_name or "Site")
    site.Description = ctx.site_desc or None
    site.RefElevation = ctx.base_h * ctx.ft_to_m
    if not any(facilities):
        # Create every spatial ENTITY first, then every aggregate RELATIONSHIP —
        # site, building, storey, then site->project, building->site, storey->
        # building. That is the exact creation order of the historical single-
        # structure path, so with one model the swept relationship GUIDs (and thus
        # the bytes) are unchanged; only the building's name differs.
        buildings, storeys = [], []
        for m in models:
            buildings.append(run("root.create_entity", f, ifc_class="IfcBuilding",
                                 name=m.name))
            storeys.append(run("root.create_entity", f,
                               ifc_class="IfcBuildingStorey", name=m.name))
        run("aggregate.assign_object", f, products=[site], relating_object=project)
        for building, storey in zip(buildings, storeys):
            run("aggregate.assign_object", f, products=[building],
                relating_object=site)
            run("aggregate.assign_object", f, products=[storey],
                relating_object=building)
        # Origin placements on the containers: every product places ABSOLUTELY
        # (PlacementRelTo $), so nothing moves — but an importer resolving a
        # product's container chain into a transform must not hit a null
        # placement on the way up.
        for spatial in (site, *buildings, *storeys):
            run("geometry.edit_object_placement", f, product=spatial,
                matrix=np.eye(4))
        homes = [_Home(storey, site=site) for storey in storeys]
    else:
        # Issue #318: the IFC4X3 facility tree. A separate branch so the
        # building path above stays byte-identical (golden test).
        homes = _facility_tree(run, f, ctx, models, facilities, site, project,
                               combined)

    if ctx.epsg is not None:
        from bimforge.bim.georef import (crs_datum, crs_vertical_datum,
                                         write_map_unit)
        from bimforge.cad.geo import check_base_in_crs
        # write_map_unit (#58) refuses a Scale that disagrees with the CRS
        # unit, but not a base given in the wrong unit: metre values under a
        # ftUS zone keep Scale right and put the model ~1,480 km off the
        # coast. Refuse a base outside its CRS first.
        check_base_in_crs(ctx.epsg, ctx.base_e, ctx.base_n,
                          what=f"{ctx.name}: project base")
        run("georeference.add_georeferencing", f)
        run("georeference.edit_georeferencing", f,
            projected_crs={"Name": ctx.crs_name,
                           "Description": ctx.crs_desc or None,
                           "GeodeticDatum": (ctx.geodetic_datum
                                             or crs_datum(ctx.epsg)),
                           # a compound CRS names its height datum (C.4)
                           "VerticalDatum": (ctx.vertical_datum
                                             or crs_vertical_datum(ctx.epsg))},
            coordinate_operation={
                "Eastings": ctx.base_e, "Northings": ctx.base_n,
                "OrthogonalHeight": ctx.base_h,
                "Scale": 1.0 / ctx.ft_to_m,
            })
        # #58: without MapUnit the CRS would take the project's metre
        write_map_unit(f, ctx.epsg, 1.0 / ctx.ft_to_m)

        # Grid north != true north by the grid convergence angle. Model axes
        # ARE the grid axes, so the declaration belongs on the context's
        # TrueNorth — NOT on the MapConversion rotation, which would claim
        # the model is rotated relative to grid.
        from bimforge.cad.geo import convergence_deg, true_north_direction
        tnx, tny = true_north_direction(ctx.epsg, ctx.base_e, ctx.base_n)
        mctx.TrueNorth = f.create_entity(
            "IfcDirection", DirectionRatios=(round(tnx, 9), round(tny, 9)))
        print(f"true north ({tnx:+.6f}, {tny:+.6f}) — grid convergence "
              f"{convergence_deg(ctx.epsg, ctx.base_e, ctx.base_n):+.3f} deg "
              f"at project base", file=sys.stderr)

    # #332: the alignments the geometry sweeps along, as IfcAlignment with its
    # IfcCompositeCurve / IfcGradientCurve — written BEFORE the elements,
    # because an exact sweep is built on its curve. Only models
    # that sweep get one, and only under IFC4X3; every other file is
    # byte-identical. The Axis subcontext is made here, under the ONE Model
    # context: left to itself ifcopenshell.api.alignment mints a second one.
    from bimforge.author.emit_alignment import emit_alignments, model_alignments
    if model_alignments(models) and ctx.schema.upper().startswith("IFC4X3"):
        run("context.add_context", f, context_type="Model",
            context_identifier="Axis", target_view="MODEL_VIEW", parent=mctx)
    curves = emit_alignments(run, f, models, ctx, site)

    pack = stylepack if stylepack is not None else resolve_style_pack()
    _ifc = pack.styles.get("ifc")
    if _ifc is not None and not isinstance(_ifc, dict):
        warnings.warn(f"ifc styles: 'ifc' section is not a mapping "
                      f"({type(_ifc).__name__}); ignoring", UserWarning)
        _ifc = {}
    pack_ifc = sanitize_pack((_ifc or {}).get("surfaces"))
    style_cache: dict = {}     # resolved appearance -> IfcSurfaceStyle
    layer_cache: dict = {}     # layer name -> IfcPresentationLayerAssignment
    type_cache: dict = {}      # (type class, name, predefined) -> IfcTypeObject
    sized_bars: list = []      # (product, el): typed after the sweep
    late: list = []            # (product, el, ifc_class, typing): Element.typed_late
    classed: list = []         # (product, family class code): Element.family_class
    layered: list = []         # (product, el): Element.layer_thickness_ft
    dimensioned: list = []     # (product, el): a family_class or dimensions
    routed: list = []          # (product, el): Element.route or based_on
    documented: list = []      # (product, citation): Element.documents
    quantified: list = []      # (product, {set: rows}): written after the sweep
    # (product, set): an empty stand-in for the old Qto_BaseQuantities,
    # written where 0.1.135 wrote it and removed after the GlobalId sweep,
    # so the sweep numbers every other root as it did and none moves
    old_qto_slots: list = []
    map_cache: dict = {}       # (instance key, style id) -> IfcRepresentationMap
    for m in models:
        _check_parts(m)
        _check_typing(m)
    # a facility part's dictionary class (SpatialPart.family_class), written
    # with the elements' after the sweep
    for m, home, fac in zip(models, homes, facilities):
        for name, part in _model_parts(m, fac).items():
            if part.family_class and name in home.parts:
                classed.append((home.parts[name], part.family_class))
    by_material: dict = {}     # material name -> [products]
    mat_appear: dict = {}      # material name -> the appearance it resolved on
    mat_category: dict = {}    # material name -> (IfcMaterial.Category, element)
    cls_cache: dict = {}
    by_code: dict[str, list] = {}
    by_name_by_model: dict[int, dict] = {}
    for idx, m in enumerate(models):
        home = homes[idx]
        scope = m.name if combined else ""
        by_name: dict[str, object] = {}
        hosts = {h for h, _op in m.openings}
        names = {el.name for el in m.elements}
        # "mesh" sweeps: the alignments are written (above), but no solid is
        # built on their curves -- solids_for then writes each sweep's mesh
        m_curves = curves if sweep_mode(m, sweeps) == "exact" else None
        voiding = {}                          # cut element name -> host name
        for el in m.elements:
            host = getattr(el, "voids", None)
            if not host:
                continue
            if el.ifc_class != "IfcEarthworksCut":
                raise ValueError(f"{el.name}: only an IfcEarthworksCut voids a "
                                 f"host (is {el.ifc_class})")
            if host not in names or host == el.name:
                raise ValueError(f"{el.name}: voids {host!r}, which is not "
                                 f"another element of {m.name!r}")
            if not _schema_has(ctx.schema, "IfcEarthworksCut"):
                # IFC4 has no IfcEarthworksCut: the class would fall back to
                # a proxy, which cannot void anything (IfcRelVoidsElement
                # wants an IfcFeatureElementSubtraction)
                raise ValueError(f"{el.name}: a cut that voids a host needs "
                                 f"IFC4X3 (the schema is {ctx.schema})")
            voiding[el.name] = host
        hosts |= set(voiding.values())
        # the ground a pit is dug from is TERRAIN; another geographic element
        # (rock slope protection, say) is not what an excavation voids
        ground = [e.name for e in m.elements
                  if e.ifc_class == "IfcGeographicElement"
                  and (e.predefined_type or "").upper() == "TERRAIN"]
        for el in m.elements:
            # an IfcEarthworksCut voids a host only when it names one
            # (Element.voids); unhosted, it is rewritten (#364)
            if el.name in voiding:
                wanted, object_type = el.ifc_class, None
            else:
                wanted, object_type = _unhosted_cut_class(ctx.schema, el.ifc_class,
                                                          el.name)
                if el.ifc_class == "IfcEarthworksCut" and ground:
                    # #59: the hosted cut is the standard form; a 4D viewer
                    # opens the ground over a pit as it is dug. A model may
                    # hold several TERRAINs, and which one a pit is dug from
                    # is the cut's to name, so none is picked for it
                    if len(ground) == 1:
                        hint = (f"{ground[0]!r} is in the model - set voids="
                                f"{ground[0]!r}")
                    else:
                        hint = (f"{', '.join(map(repr, ground))} are in the "
                                f"model - set voids= to the one it is dug "
                                f"from")
                    warnings.warn(
                        f"{el.name!r}: an excavation written unhosted while "
                        f"{hint} to write it as an IfcEarthworksCut voiding "
                        f"the ground", UserWarning, stacklevel=2)
            ifc_class = _class_for_schema(ctx.schema, wanted, el.name)
            product = run("root.create_entity", f, ifc_class=ifc_class,
                          name=el.name)
            product.GlobalId = ctx.guid(_gk(scope, el.guid_key))
            typing = _object_typing(ctx.schema, ifc_class, wanted, object_type,
                                    el)
            typed = (el.type_name and not el.typed_late
                     and _assign_type(run, f, ctx, type_cache, product, el,
                                      ifc_class, typing))
            if el.typed_late:
                late.append((product, el, ifc_class, typing))
            family = el.family_class or el.based_on or (
                "reinforcing-bar" if el.bar_size is not None
                and product.is_a("IfcReinforcingBar") else None)
            if family:
                classed.append((product, family))
            if el.layer_thickness_ft is not None:
                layered.append((product, el))
            if el.family_class or el.dimensions:
                dimensioned.append((product, el))
            if el.route or el.based_on:
                routed.append((product, el))
            if (el.bar_size is not None and not el.type_name
                    and product.is_a("IfcReinforcingBar")):
                sized_bars.append((product, el))
            pdt, custom = typing
            if not typed or pdt is None:          # else the type carries it
                if pdt:
                    product.PredefinedType = pdt
                product.ObjectType = custom
            for pset_name, props in (el.psets or {}).items():
                if props and not el.typed_late:
                    pset = run("pset.add_pset", f, product=product,
                               name=pset_name)
                    run("pset.edit_pset", f, pset=pset,
                        properties=_pset_properties(f, props, ctx.ft_to_m,
                                                    pset_name))
            # Issue #190: carry the estimator's per-element note (assumptions,
            # placement-honesty notes, sheet cites) onto IfcRoot.Description.
            # `or None` keeps an unset description a true null, not "".
            product.Description = el.description or None
            if el.name not in voiding:        # a feature hangs off its host
                run("spatial.assign_container", f, products=[product],
                    relating_structure=home.container_for(el))
            # the material's own category keys its look (#65), after its
            # name and layer, before its class
            appear = resolve_surface(
                el.layer, el.ifc_class, pack_ifc, el.material,
                category=material_category(el.material, el.material_category))
            if appear["material"]:
                by_material.setdefault(appear["material"], []).append(product)
                mat_appear.setdefault(appear["material"], appear)
                _note_category(mat_category, appear, el)
            # an opening host keeps its sweeps as meshes: ifcopenshell draws
            # an IfcSectionedSolidHorizontal as an open shell (#9820), and a
            # boolean against an open shell is silently dropped — the
            # opening would not show
            # ...and so does a cut that voids one: a boolean against an open
            # shell empties the host altogether
            direct = el.name in hosts or el.name in voiding
            style = None
            inst = (instances_for(el)
                    if getattr(m, "instancing", False) and not direct
                    and el.geometry is not None else None)
            if inst:
                # repeated bodies as instances of one mapped solid
                # (StructureModel.instancing): styled at the source
                style = _surface_style(run, f, style_cache, appear,
                                       el.layer or el.ifc_class)
                items = _mapped_items(run, f, el, inst, ctx.ft_to_m, body,
                                      map_cache, style)
            else:
                items = (solids_for(f, el, ctx.ft_to_m,
                                    None if direct else m_curves)
                         if el.geometry is not None else [])
            if items:
                # an open surface (a ribbon or an open mesh -> a face
                # set) cannot share ONE Body representation
                # with solids — the RepresentationType can only name one, and
                # a mixed list is invalid IFC. Author a surface as its own
                # element rather than beside solid geometry.
                face_sets = [i for i in items if i.is_a("IfcTessellatedFaceSet")]
                if face_sets and len(face_sets) != len(items):
                    raise ValueError(
                        f"{el.name}: an open surface (a ribbon, or a mesh "
                        "that is not closed) cannot share a representation "
                        "with solid geometry — give it its own Element")
                # named from the items themselves (#329): CSG for booleans,
                # Tessellation for a ribbon, Brep for a faceted mesh,
                # SweptSolid / AdvancedSweptSolid for the sweeps,
                # MappedRepresentation for instances.
                rep_type = representation_type(items, el.name)
                rep = f.create_entity(
                    "IfcShapeRepresentation", ContextOfItems=body,
                    RepresentationIdentifier="Body",
                    RepresentationType=rep_type, Items=items)
                product.Representation = f.create_entity(
                    "IfcProductDefinitionShape", Representations=[rep])

                if style is None:
                    style = _surface_style(run, f, style_cache, appear,
                                           el.layer or el.ifc_class)
                    run("style.assign_representation_styles", f,
                        shape_representation=rep, styles=[style])
                if el.layer:
                    lyr = layer_cache.get(el.layer)
                    if lyr is None:
                        # built by hand (not layer.assign_layer):
                        # IfcPresentationLayerAssignment is neither IfcRoot nor
                        # IfcRelationship, so it escapes both determinism sweeps;
                        # append-ordered AssignedItems keeps emits byte-stable.
                        lyr = f.create_entity("IfcPresentationLayerAssignment",
                                              Name=el.layer, AssignedItems=[])
                        layer_cache[el.layer] = lyr
                    lyr.AssignedItems = (tuple(lyr.AssignedItems or ())
                                         + tuple(rep.Items))
            _place_product(run, f, product, el, ctx.ft_to_m)

            # Quantities only when the model carries them: terrain and other
            # pure reference meshes have quantities == {} and get none, while
            # unclassified-but-quantified elements keep theirs (the audit mesh
            # leg reads GrossVolume by GUID on elements with no pay code). The
            # never-a-pay-quantity contract for classifications == [] is
            # enforced by the classification loop below, not here.
            #
            # M.17: bimforge.author.standard_qto places each quantity in the
            # standard set of the class written or in BIMForge_BaseQuantities
            # (the old generic Qto_BaseQuantities went in 0.1.136). A
            # family's own standard set (Element.standard_qto, #118) is for the class the
            # model asked for only, so an element written as another (the
            # #364 cut rewrite, the IFC4 proxy fallback) gives none (bSI
            # QTY001); it is written here, where it always was. Every other
            # new set is written after the GlobalId sweep, keyed, so no
            # recorded GlobalId moves (test_example_globalids).
            family_sets = ((el.standard_qto or {})
                           if ifc_class == el.ifc_class else {})
            # plain floats: place refuses a number of any other type
            computed = ([(ent, qname, float(value)) for ent, qname, value
                         in base_quantities(el, ctx.ft_to_m)]
                        if el.quantities else [])
            formula = (volume_formula(el, family_sets) if el.quantities
                       else None)
            if computed:
                old_qto_slots.append((product, run(
                    "pset.add_qto", f, product=product,
                    name="Qto_BaseQuantities")))
            placed = place(ctx.schema, ifc_class, computed, family_sets,
                           ft_to_m=ctx.ft_to_m, volume_formula=formula,
                           label=el.name)
            for qset in [s for s in placed if family_sets.get(s)]:
                write_set(f, product, qset, placed.pop(qset))
            if placed:
                quantified.append((product, placed))

            # provenance rides the solids dict (smallest carrier: no new Element
            # field) and emits as a Pset on the product — terrain's source/
            # vintage/datum-shift record, BIMForge_Terrain: our own set, not
            # under the Pset_ prefix buildingSMART keeps for its own (PSE001).
            prov: dict = {}
            for g in (el.geometry if isinstance(el.geometry, (list, tuple))
                      else [el.geometry]):
                if isinstance(g, dict) and g.get("provenance"):
                    prov.update(g["provenance"])
            # another element named in the record is written as its GlobalId
            prov = {k: ctx.guid(_gk(scope, v.guid_key))
                    if isinstance(v, ElementRef) else v
                    for k, v in prov.items()}
            if prov:
                pset = run("pset.add_pset", f, product=product,
                           name="BIMForge_Terrain")
                run("pset.edit_pset", f, pset=pset, properties=prov)
            # what it cites (#208): written after the sweep, keyed
            documented += [(product, d) for d in el.documents]

            for code in el.classifications:
                by_code.setdefault(code, []).append(product)
            by_name[el.name] = product
        # parts hang under their whole (Element.part_of, IfcRelAggregates):
        # one member per call, in model order, for the same creation-order
        # determinism the assemblies below need. The api takes the part out
        # of its spatial container, as IFC requires of an aggregated element.
        for el in m.elements:
            if el.part_of:
                run("aggregate.assign_object", f, products=[by_name[el.name]],
                    relating_object=by_name[el.part_of])
        by_name_by_model[idx] = by_name

    # Classification identity comes from the paycodes (the cost-code system's IFC
    # identity -- spec §5.4): source_system -> IfcClassification.Name, edition ->
    # .Edition. Default "BidSchedule" with no edition keeps historical output
    # byte-identical.
    system = (paycodes.source_system if paycodes else None) or "BidSchedule"
    edition = (paycodes.edition if paycodes else "") or ""
    if system not in cls_cache:
        cls = run("classification.add_classification", f, classification=system)
        if edition:
            cls.Edition = edition
        # audit C.4: who publishes it -- paycodes `source:`, else the known
        # publisher (CSI/CSC, NBS, ...; "Project pay codes" for BidSchedule)
        cls.Source = classification_source(system, paycodes.source if paycodes else "")
        cls_cache[system] = cls
    for code in sorted(by_code):
        desc = ""
        if paycodes is not None and code in paycodes.codes:
            desc = paycodes.codes[code].get("description", "") or ""
        run("classification.add_reference", f, products=by_code[code],
            identification=code, name=desc, classification=cls_cache[system])

    for idx, m in enumerate(models):
        scope = m.name if combined else ""
        home = homes[idx]
        by_name = by_name_by_model[idx]
        for el in m.elements:                 # excavation as ground removed
            host_name = getattr(el, "voids", None)
            if host_name:
                cut = by_name[el.name]
                run("feature.add_feature", f, feature=cut,
                    element=by_name[host_name])
                _place_product(run, f, cut, el, ctx.ft_to_m)   # after, as below
        for host_name, opening in m.openings:
            op = run("root.create_entity", f, ifc_class="IfcOpeningElement",
                     name=opening.name)
            op.GlobalId = ctx.guid(_gk(scope, opening.guid_key))
            op.Description = opening.description or None   # issue #190, openings too
            items = solids_for(f, opening, ctx.ft_to_m)
            rep = f.create_entity("IfcShapeRepresentation", ContextOfItems=body,
                                  RepresentationIdentifier="Body",
                                  RepresentationType=representation_type(
                                      items, opening.name),
                                  Items=items)
            op.Representation = f.create_entity("IfcProductDefinitionShape",
                                                Representations=[rep])
            run("feature.add_feature", f, feature=op,
                element=by_name[host_name])
            # AFTER add_feature: it re-applies an existing placement on its way
            # through, so placing first would just be redone. An opening carries
            # the same model-frame x/y/z any element does (issue #131).
            _place_product(run, f, op, opening, ctx.ft_to_m)

        for asm_name, members in m.assemblies.items():
            asm = run("root.create_entity", f, ifc_class="IfcElementAssembly",
                      name=asm_name)
            asm.GlobalId = ctx.guid(_gk(scope, f"assembly/{asm_name}"))
            run("spatial.assign_container", f, products=[asm],
                relating_structure=home.container_for_assembly(
                    asm_name, [m.element(n) for n in members]))
            # one member per call, in model order: a multi-product call iterates
            # a Python set while re-localizing each member's placement, so the
            # placement entities' CREATION ORDER (not just relationship member
            # order) goes nondeterministic — and creation order is beyond
            # _pin_relationship_order's post-hoc reach.
            for n in members:
                run("aggregate.assign_object", f, products=[by_name[n]],
                    relating_object=asm)

        # #59: an IfcGroup ties a pit to its backfill. It is an assignment,
        # not a parent, so a hosted cut (whose parent is its ground) can join
        for grp_name, members in (getattr(m, "groups", None) or {}).items():
            missing = [n for n in members if n not in by_name]
            if missing:
                raise ValueError(f"{m.name}: group {grp_name!r} names "
                                 f"{', '.join(map(repr, missing))}, not an "
                                 f"element of the model")
            grp = run("root.create_entity", f, ifc_class="IfcGroup",
                      name=grp_name)
            grp.GlobalId = ctx.guid(_gk(scope, f"group/{grp_name}"))
            run("group.assign_group", f,
                products=[by_name[n] for n in members], group=grp)

        # G.10h: a fill names the cut it was placed back into
        for el in m.elements:
            if el.fills is None:
                continue
            cut = m.element(el.fills) if el.fills in by_name else None
            if cut is None or cut.ifc_class != "IfcEarthworksCut":
                raise ValueError(f"{el.name!r} fills {el.fills!r}, which is "
                                 f"not an IfcEarthworksCut of the model")
            fills.write_fill(f, by_name[el.fills], by_name[el.name],
                             ctx.guid(_gk(scope, f"fills/{el.guid_key}")))

    # annotations (issue #195): instanced IfcAnnotation, only when a model
    # carries a plan — so every family that emits none is byte-identical to
    # before (no annotation context, no IfcAnnotation created). The Plan/
    # Annotation context is built lazily on the first plan for the same reason.
    anno_ctx = None
    for idx, m in enumerate(models):
        plans = getattr(m, "annotations", None) or []
        if not plans:
            continue
        scope = m.name if combined else ""
        storey = homes[idx].default
        for i, plan in enumerate(plans):
            if anno_ctx is None:
                anno_ctx = run("context.add_context", f, context_type="Plan",
                               context_identifier="Annotation",
                               target_view="PLAN_VIEW", parent=mctx)
            _emit_annotation_plan(f, run, plan, anno_ctx, storey, ctx,
                                  _annotation_guid_key(scope, i, plan),
                                  layer_cache)

    for name in sorted(by_material):
        mat = run("material.add_material", f, name=name)
        # #65: what kind of material this is, in IFC's own keywords; a reader
        # styles by it, never by the free-text Name
        mat.Category = (mat_category.get(name) or (None,))[0]
        run("material.assign_material", f, products=by_material[name], material=mat)
        # Give the MATERIAL an appearance too, not just the shapes. Viewers
        # that colour by material (and Revit's IFC link) read
        # IfcMaterialDefinitionRepresentation; without it a file can carry
        # nine named materials and show nothing. The shape's own style still
        # wins where both exist, so this only adds a fallback.
        appear = mat_appear.get(name)
        if appear is not None:
            run("style.assign_material_style", f, material=mat, context=body,
                style=_surface_style(run, f, style_cache, appear, name))

    # deterministic sweep: every remaining IfcRoot (rels, psets, spatial) in
    # file order — creation order is deterministic, so the file is diffable.
    # `assigned` must cover EVERYTHING given an explicit key above — elements,
    # openings, assemblies — or the sweep clobbers those stable GlobalIds.
    assigned = set()
    for m in models:
        scope = m.name if combined else ""
        assigned |= {ctx.guid(_gk(scope, el.guid_key)) for el in m.elements}
        assigned |= {ctx.guid(_gk(scope, op.guid_key))
                     for _host, op in m.openings}
        assigned |= {ctx.guid(_gk(scope, f"assembly/{name}"))
                     for name in m.assemblies}
        assigned |= {ctx.guid(_gk(scope, f"group/{name}"))
                     for name in (getattr(m, "groups", None) or {})}
        assigned |= {ctx.guid(_gk(scope, f"fills/{el.guid_key}"))
                     for el in m.elements if el.fills is not None}
        assigned |= {ctx.guid(_annotation_guid_key(scope, i, plan))
                     for i, plan in enumerate(getattr(m, "annotations", None)
                                              or [])}
    assigned |= {h.GlobalId for home in homes for h in home.keyed}
    assigned |= {t.GlobalId for t in type_cache.values()}
    assigned.add(project.GlobalId)
    for i, ent in enumerate(f.by_type("IfcRoot")):
        if ent.GlobalId not in assigned:
            ent.GlobalId = ctx.guid(f"root/{i}/{ent.is_a()}")
    # the old Qto_BaseQuantities went in 0.1.136: its stand-ins held its
    # places in the sweep, and go now
    for product, qto in old_qto_slots:
        run("pset.remove_pset", f, product=product, pset=qto)
    # roots added since the sweep was first written are keyed and come
    # after it, so they renumber nothing (test_example_globalids)
    _bar_types(run, f, ctx, sized_bars)
    _late_typing(run, f, ctx, type_cache, late)
    _family_classes(f, ctx, classed)
    _material_layers(run, f, ctx, mctx, layered)
    _dimensions(run, f, ctx, dimensioned)
    _routes(run, f, ctx, routed)
    # the documents the elements cite and the files the alignments were
    # read from (#208), keyed by reference and detail
    from bimforge.bim import documents
    documents.write(f, documented + list(getattr(curves, "sources", ())),
                    ctx.guid)
    _quantity_sets(f, ctx, quantified)
    _declare_types(run, f, project)

    # then pin every relationship's member order (see _pin_relationship_order:
    # ifcopenshell.api set-unions reorder members nondeterministically) — after
    # the sweep, so the sort keys are the final GlobalIds.
    _pin_relationship_order(f)
    # each element's fingerprint (C.16), over everything above, so a
    # returned file shows by itself which of ours another tool changed
    from bimforge.bim import fingerprint
    for product in f.by_type("IfcElement"):
        fingerprint.write(f, product, ctx.guid)
    # last, so a model without a named source is identified by all of it
    if identify:
        from bimforge.bim import model_identity
        model_identity.write(f, source if source is not None
                             else model_identity.file_source(f), source_name)

    try:
        # NOT os.path.basename(path): the header must depend only on the
        # MODEL, never on the output path, or writing an unchanged model to
        # two different paths would spuriously break byte-determinism.
        f.header.file_name.name = ctx.name if combined else models[0].name
        f.header.file_name.time_stamp = BUILD_STAMP
        f.header.file_name.author = ("bimforge",)
        f.header.file_name.organization = ("bimforge",)
        f.header.file_name.originating_system = "bimforge.author.emit_ifc"
    except (AttributeError, TypeError):
        pass
    from bimforge.bim.ifczip import write_ifc
    write_ifc(f, path)                     # .ifc, or by its name .ifczip
    total = sum(len(m.elements) for m in models)
    return f"{total} elements written to {path}"
