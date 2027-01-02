"""author.emit_alignment: the model's alignments as IFC4X3 IfcAlignment (#332).

The model has always carried its alignment — every `SweptSection` sweeps
along one — but the file did not: no IfcAlignment, no IfcCompositeCurve, no
IfcGradientCurve. That curve is the directrix every alignment-swept IFC solid
needs, and a downstream tool that wants stations (staging, layout, #310's
barrier runs) needs it too. This writes it, in the project's model frame, so
it lies exactly under the geometry swept from the same `Alignment`.

Semantic layouts (IfcAlignmentHorizontal / IfcAlignmentVertical segments) are
written and ifcopenshell.api.alignment derives the geometric curves from them,
so the business logic and the geometry cannot disagree. IFC4 has no
IfcAlignment: under it this writes nothing and says so.
"""
from __future__ import annotations

import math
import sys

from bimforge.author.alignment import sta
from bimforge.cad.formats import forward as fwd
from bimforge.author.sweep import to_model, to_model_elev


def model_alignments(models) -> list[tuple]:
    """Distinct (alignment, profile, origin) the models' geometry sweeps along,
    then those a model declares in `StructureModel.alignments` (origin: the
    model's ctx).

    Found from the geometry rather than declared, so no family has to opt
    in: anything exposing `.alignment` (SweptSection, and wrappers that
    delegate to one) contributes, exact or not, and so does every solids
    dict carrying an exact alignment sweep (primitives.exact_of) — a raw
    dict on Element.geometry included. Ordered by first appearance —
    deterministic, since element order is.
    """
    from bimforge.author.emit_ifc import body_dicts
    from bimforge.author.primitives import exact_of
    seen, out = set(), []
    for m in models:
        for el in m.elements:
            if el.geometry is None:
                continue
            geoms = (el.geometry if isinstance(el.geometry, (list, tuple))
                     else [el.geometry])
            found = [(g.alignment, getattr(g, "profile", None),
                      getattr(g, "origin", None)) for g in geoms
                     if not isinstance(g, dict)
                     and getattr(g, "alignment", None) is not None]
            found += [(ex["alignment"], ex["vprofile"], ex["origin"])
                      for dicts in body_dicts(el) for d in dicts
                      if (ex := exact_of(d)) and ex["kind"] == "sectioned"]
            for al, prof, origin in found:
                key = (id(al), id(prof), id(origin))
                if key not in seen:
                    seen.add(key)
                    out.append((al, prof, origin))
    for m in models:
        for al, prof in getattr(m, "alignments", None) or ():
            key = (id(al), id(prof), id(m.ctx))
            if key not in seen:
                seen.add(key)
                out.append((al, prof, m.ctx))
    return out


def _direction(az_deg: float) -> float:
    """Survey azimuth (clockwise from north) -> model-frame angle (radians,
    counter-clockwise from +x = east)."""
    return math.radians(90.0 - az_deg)


def _horizontal(f, layout, al, origin, k):
    import ifcopenshell.api.alignment as api
    for seg in al.segments:
        if seg["kind"] == "tangent":
            n0, e0, az = seg["n0"], seg["e0"], seg["az"]
            r = 0.0
            kind = "LINE"
        else:
            # the curve's own start, never point_az(s0): at a join where
            # the line kinks (an alignment spliced from LandXML pieces)
            # point_az resolves s0 to the PREVIOUS segment and its heading,
            # and the arc would leave on that heading, off the model's
            n0, e0 = fwd(seg["cn"], seg["ce"], seg["radial0"], seg["radius"])
            az = seg["az0"]
            # IFC: positive radius turns counter-clockwise (left); bimforge's
            # sign is +1 for a RIGHT turn.
            r = -seg["sign"] * seg["radius"] * k
            kind = "CIRCULARARC"
        x, y, _z = to_model(origin, n0, e0)
        api.create_layout_segment(f, layout, f.create_entity(
            "IfcAlignmentHorizontalSegment",
            StartPoint=f.create_entity("IfcCartesianPoint",
                                       Coordinates=(x * k, y * k)),
            StartDirection=_direction(az), StartRadiusOfCurvature=r,
            EndRadiusOfCurvature=r, SegmentLength=seg["length"] * k,
            PredefinedType=kind))


def fix_terminator(api, ifc_al) -> None:
    """The zero-length terminator must carry the alignment's FINAL direction.

    ifcopenshell writes a wrong StartDirection on the terminator's
    IfcAlignmentHorizontalSegment (the IfcCurveSegment geometry is right):
    0.8.5's PI layout, and 0.9 whenever the final heading is past 90 degrees,
    where it comes out pi off (#51). Recompute it from the preceding segment's
    end tangent. Both writers call this: emit_alignments and
    bim.add_alignment.
    """
    segs = api.get_layout_segments(api.get_horizontal_layout(ifc_al))
    if len(segs) < 2:
        return
    term, prev = segs[-1].DesignParameters, segs[-2].DesignParameters
    if term.SegmentLength != 0.0:
        return
    d = prev.StartDirection
    if prev.PredefinedType == "CIRCULARARC" and prev.StartRadiusOfCurvature:
        d += prev.SegmentLength / prev.StartRadiusOfCurvature   # signed: CCW +
    term.StartDirection = math.atan2(math.sin(d), math.cos(d))


def _vertical(f, layout, al, prof, origin, k):
    """The profile over the traverse, cut at every BVC/EVC; to the
    profile's `end` where it stops before the traverse does (#265: IFC 4.3
    asks only that vertical segments join end to start, and buildingSMART's
    ALB / ALS rules compare no extents).

    A piece inside a vertical curve is a PARABOLICARC (a sub-span of a
    parabola is a parabola of the same rate, so a VC clipped by the traverse
    end still maps exactly); a piece between curves is a CONSTANTGRADIENT.
    """
    import ifcopenshell.api.alignment as api
    s0, s1 = al.s_start, al.s_end
    if prof.end is not None:
        if prof.end <= s0 + 1e-6:
            raise ValueError(f"alignment {al.name}: its profile ends at "
                             f"{sta(prof.end)}, at or before the line's start "
                             f"{sta(s0)}")
        s1 = min(s1, prof.end)
    cuts = sorted({s0, s1, *prof.breaks(s0, s1)})
    for a, b in zip(cuts, cuts[1:]):
        eps = 1e-9 * (b - a)
        g0, g1 = prof.grade(a + eps), prof.grade(b - eps)
        curved = abs(g1 - g0) > 1e-12
        kw = {}
        if curved:
            # IFC4.3: the minimum-parabola radius, signed (+ CCW: a sag,
            # - CW: a crest), as bSI's ALB012 checks it (#94)
            kw["RadiusOfCurvature"] = (b - a) * k / (g1 - g0)
        api.create_layout_segment(f, layout, f.create_entity(
            "IfcAlignmentVerticalSegment",
            StartDistAlong=(a - s0) * k, HorizontalLength=(b - a) * k,
            StartHeight=to_model_elev(origin, prof.elev(a)) * k,
            StartGradient=g0, EndGradient=g1,
            PredefinedType="PARABOLICARC" if curved else "CONSTANTGRADIENT",
            **kw))


def _flat_gradient_curve(f, plan, length_m):
    """A level IfcGradientCurve at model z = 0 over the plan curve `plan`:
    the directrix of a sweep with no vertical profile (audit 0.3).

    IfcSectionedSolidHorizontal's DirectrixIs3D refuses the 2D composite
    curve, and z = 0 is exactly where that curve put the sections (the
    sweep lifts them by the datum shift itself), so the geometry is the
    same. Not nested into the IfcAlignment as an IfcAlignmentVertical: the
    alignment has no profile and must not claim one. One CONSTANTGRADIENT
    segment, in ifcopenshell's own mapping of one.
    """
    seg = f.create_entity(
        "IfcCurveSegment", Transition="DISCONTINUOUS",
        Placement=f.create_entity(
            "IfcAxis2Placement2D",
            Location=f.create_entity("IfcCartesianPoint",
                                     Coordinates=(0.0, 0.0)),
            RefDirection=f.create_entity("IfcDirection",
                                         DirectionRatios=(1.0, 0.0))),
        SegmentStart=f.create_entity("IfcLengthMeasure", 0.0),
        SegmentLength=f.create_entity("IfcLengthMeasure", float(length_m)),
        ParentCurve=f.create_entity(
            "IfcLine",
            Pnt=f.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
            Dir=f.create_entity(
                "IfcVector", Magnitude=1.0,
                Orientation=f.create_entity("IfcDirection",
                                            DirectionRatios=(1.0, 0.0)))))
    return f.create_entity("IfcGradientCurve", Segments=[seg],
                           SelfIntersect=False, BaseCurve=plan)


def emit_alignments(run, f, models, ctx, site) -> dict:
    """Write each swept-along alignment; returns {(id(al), id(profile),
    id(origin)): IfcGradientCurve} for the sweep emitter — the profile's
    gradient curve, or with no profile a flat one over the horizontal
    composite curve (_flat_gradient_curve), made the first time a sweep
    asks for it: an alignment nothing sweeps along (one a model only
    declares) gets none, which would otherwise be 9 entities no product
    references (bSI IFC106).

    The alignment is aggregated to the IfcProject (IFC4.3 concept template
    4.1.4.1.1, which ifcopenshell.api does) and referenced into the site, so
    a tree-driven outliner shows it where the structure is.
    """
    found = model_alignments(models)
    if not found:
        return {}
    if not ctx.schema.upper().startswith("IFC4X3"):
        print(f"note: {len(found)} alignment(s) not written — IfcAlignment is "
              f"IFC4X3-only and project.schema is {ctx.schema}",
              file=sys.stderr)
        return {}
    import ifcopenshell.api.alignment as api
    k = ctx.ft_to_m
    out = _Directrices(f)
    names: dict[str, int] = {}
    # #265: two objects with the same profile on one line (two corridor
    # pieces, each with its own copy) are the one IfcAlignment, not "NAME (2)"
    written: dict[tuple, tuple] = {}
    for al, prof, origin in found:
        key = (id(al), id(prof), id(origin))
        same = (id(al), None if prof is None else prof.signature(), id(origin))
        if same in written:
            first = written[same]
            if first in out.flat:
                out.flat[key] = out.flat[first]
            else:
                out[key] = out.curves[first]
            continue
        written[same] = key
        n = names[al.name] = names.get(al.name, 0) + 1
        ifc_al = api.create(f, al.name if n == 1 else f"{al.name} ({n})",
                            include_vertical=prof is not None)
        _horizontal(f, api.get_horizontal_layout(ifc_al), al, origin, k)
        fix_terminator(api, ifc_al)
        if prof is not None:
            _vertical(f, api.get_vertical_layout(ifc_al), al, prof, origin, k)
        api.add_stationing_referent(
            f, name=sta(al.s_start), alignment=ifc_al, distance_along=0.0,
            station=al.s_start * k)
        run("spatial.reference_structure", f, products=[ifc_al],
            relating_structure=site)
        if getattr(al, "source", None):
            # the file it was read from (a LandXML line), cited by the
            # caller after its GlobalId sweep (#208)
            out.sources.append((ifc_al, {"document": al.source,
                                         "location": al.source}))
        curve = api.get_curve(ifc_al)
        if prof is None:
            out.flat[key] = (curve, (al.s_end - al.s_start) * k)
        else:
            out[key] = curve
    return out


class _Directrices:
    """emit_alignments' {sweep_key: IfcCurve}, read with `get` alone: a flat
    gradient curve (an alignment with no profile) is written on its first
    `get`. Not a dict, so nothing can count or iterate curves not yet made."""

    def __init__(self, f):
        self.f, self.curves, self.flat = f, {}, {}
        #: [(IfcAlignment, citation)]: the files the lines were read from
        self.sources = []

    def __setitem__(self, key, curve):
        self.curves[key] = curve

    def get(self, key, default=None):
        if key in self.flat:
            self.curves[key] = _flat_gradient_curve(self.f, *self.flat.pop(key))
        return self.curves.get(key, default)

    def __bool__(self):
        return bool(self.curves or self.flat)
