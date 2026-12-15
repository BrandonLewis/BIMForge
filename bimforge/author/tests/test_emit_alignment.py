"""The swept-along alignment as an IFC4X3 IfcAlignment (#332).

The curve must lie exactly under the geometry swept from the same Alignment:
the checks below sample bimforge's own alignment/profile and measure the
distance to the IFC curve ifcopenshell builds from the emitted layouts.
"""
from __future__ import annotations

import math
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.validate  # noqa: E402
import numpy as np  # noqa: E402

from bimforge.author import gate  # noqa: E402
from bimforge.author.alignment import Alignment, Profile  # noqa: E402
from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.author.sweep import SweptSection, to_model  # noqa: E402

POB = {"station": 1000.0, "northing": 1_943_100.0, "easting": 6_594_050.0}
RUN = [{"kind": "tangent", "bearing": "N 10-0-0 E", "length": 120.0},
       {"kind": "curve", "delta": "25-0-0", "radius": 400.0, "turn": "R",
        "length": 174.533},
       {"kind": "curve", "delta": "15-0-0", "radius": 300.0, "turn": "L",
        "length": 78.540}]
PROFILE = [{"bvc_station": 1050.0, "bvc_elev": 240.0, "g_in_pct": 3.0,
            "g_out_pct": -2.0, "length_ft": 200.0, "evc_station": 1250.0,
            "evc_elev": 240.0 + 0.03 * 200.0 - 0.05 / 400.0 * 200.0 ** 2}]
RECT = [(-6.0, -3.0), (6.0, -3.0), (6.0, 0.0), (-6.0, 0.0)]


def _model(schema="IFC4X3_ADD2", profile=True):
    ctx = ProjectContext(name="Alignment Fixture", schema=schema, epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID(int=332))
    al = Alignment(POB, RUN, name="ML")
    prof = Profile(PROFILE) if profile else None
    sw = SweptSection("deck", RECT, al, 1010.0, 1360.0, profile=prof,
                      origin=ctx)
    m = StructureModel("align", ctx)
    m.add(Element.from_geometry("deck", sw, ifc_class="IfcSlab",
                                quantities={"volume_cf": sw.volume_cf}))
    return m, al, prof


def _emit(tmp_path, m, name="a.ifc"):
    out = tmp_path / name
    emit_ifc(m, str(out))
    return out, ifcopenshell.open(str(out))


def _worst_offset_m(f, m, al, prof, curve):
    st = ifcopenshell.geom.settings()
    sh = ifcopenshell.geom.create_shape(st, curve)
    v = np.array(sh.verts).reshape(-1, 3)
    e = np.array(sh.edges).reshape(-1, 2)
    a, b = v[e[:, 0]], v[e[:, 1]]
    ab = b - a
    k = m.ctx.ft_to_m
    worst = 0.0
    for s in np.linspace(al.s_start, al.s_end, 151):
        n, east, _az = al.point_az(s)
        z = prof.elev(s) if prof else 0.0
        p = np.array(to_model(m.ctx, n, east, z)) * k
        if prof is None:
            p, pa, pab = p[:2], a[:, :2], ab[:, :2]
        else:
            pa, pab = a, ab
        t = np.clip(((p - pa) * pab).sum(1) / (pab * pab).sum(1), 0.0, 1.0)
        worst = max(worst, np.linalg.norm(pa + pab * t[:, None] - p,
                                          axis=1).min())
    return worst


def test_the_gradient_curve_lies_on_the_swept_alignment(tmp_path):
    m, al, prof = _model()
    out, f = _emit(tmp_path, m)
    (ifc_al,) = f.by_type("IfcAlignment")
    assert ifc_al.Name == "ML"
    segs = [s.DesignParameters for s in f.by_type("IfcAlignmentSegment")
            if s.DesignParameters.is_a("IfcAlignmentHorizontalSegment")]
    # ifcopenshell closes each layout with a zero-length segment
    kinds = [s.PredefinedType for s in segs if s.SegmentLength > 0]
    assert kinds == ["LINE", "CIRCULARARC", "CIRCULARARC"]
    radii = [s.StartRadiusOfCurvature for s in segs if s.SegmentLength > 0]
    k = m.ctx.ft_to_m
    # IFC turns counter-clockwise for a POSITIVE radius: R turn < 0, L > 0
    assert radii[1] == pytest.approx(-400.0 * k)
    assert radii[2] == pytest.approx(300.0 * k)
    (curve,) = f.by_type("IfcGradientCurve")
    assert _worst_offset_m(f, m, al, prof, curve) < 1e-3     # chord sag only


def test_a_crest_curve_has_a_negative_radius(tmp_path):
    """IFC4.3 signs RadiusOfCurvature: positive CCW, negative CW (bSI
    ALB012: HorizontalLength / (EndGradient - StartGradient)). The fixture's
    +3% to -2% crest over 200 ft turns clockwise: R = -4000 ft (#94)."""
    m, _al, _prof = _model()
    _out, f = _emit(tmp_path, m)
    (vc,) = [s.DesignParameters for s in f.by_type("IfcAlignmentSegment")
             if s.DesignParameters.is_a("IfcAlignmentVerticalSegment")
             and s.DesignParameters.PredefinedType == "PARABOLICARC"]
    assert vc.RadiusOfCurvature == pytest.approx(-4000.0 * m.ctx.ft_to_m)
    assert vc.RadiusOfCurvature == pytest.approx(
        vc.HorizontalLength / (vc.EndGradient - vc.StartGradient))


def test_without_a_profile_the_plan_curve_is_written(tmp_path):
    m, al, _ = _model(profile=False)
    _out, f = _emit(tmp_path, m)
    (ifc_al,) = f.by_type("IfcAlignment")
    # the alignment claims no vertical it does not have
    assert not f.by_type("IfcAlignmentVertical")
    (curve,) = f.by_type("IfcCompositeCurve", include_subtypes=False)
    assert _worst_offset_m(f, m, al, None, curve) < 1e-3


def test_without_a_profile_the_sweep_runs_on_a_flat_gradient_curve(tmp_path):
    """IFC 4.3 DirectrixIs3D (audit 0.3): the sweep's directrix is a level
    IfcGradientCurve at model z = 0 over the plan curve, so the section
    heights the 2D curve implied are unchanged and the file validates."""
    m, al, _ = _model(profile=False)
    out, f = _emit(tmp_path, m)
    (solid,) = f.by_type("IfcSectionedSolidHorizontal")
    d = solid.Directrix
    assert d.is_a("IfcGradientCurve") and d.Dim == 3
    assert d.BaseCurve == f.by_type("IfcCompositeCurve", include_subtypes=False)[0]
    (seg,) = d.Segments
    assert seg.Placement.Location.Coordinates == (0.0, 0.0)
    assert seg.SegmentLength.wrappedValue == pytest.approx(
        (al.s_end - al.s_start) * m.ctx.ft_to_m)
    lg = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, lg, express_rules=True)
    assert [s for s in lg.statements
            if "DirectrixIs3D" in str(s.get("message"))] == []
    assert gate._ifc_representation_type_check(m, out) == []


def test_a_declared_alignment_with_no_profile_writes_no_gradient_curve(tmp_path):
    """Nothing sweeps along a declared alignment, so its flat directrix would
    be an orphan resource (bSI IFC106: 9 unreferenced entities per alignment).
    Only the plan curve is written, and it hangs off the IfcAlignment."""
    ctx = _model(profile=False)[0].ctx
    m = StructureModel("declared", ctx)
    m.alignments.append((Alignment(POB, RUN, name="ML"), None))
    _out, f = _emit(tmp_path, m)
    (ifc_al,) = f.by_type("IfcAlignment")
    assert not f.by_type("IfcGradientCurve")
    assert f.by_type("IfcCompositeCurve", include_subtypes=False)
    lg = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, lg)
    assert lg.statements == []


def test_alignment_passes_the_gate_and_validates(tmp_path):
    m, *_ = _model()
    out, f = _emit(tmp_path, m)
    assert gate._products_reach_site(f) == []
    assert gate._ifc_representation_type_check(m, out) == []
    lg = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, lg)
    assert lg.statements == []
    # one Model context, with the Axis subcontext under it
    roots = [c for c in f.by_type("IfcGeometricRepresentationContext")
             if not c.is_a("IfcGeometricRepresentationSubContext")
             and c.ContextType == "Model"]
    assert len(roots) == 1
    (ifc_al,) = f.by_type("IfcAlignment")
    refs = [r.RelatingStructure for r in ifc_al.ReferencedInStructures]
    assert [r.is_a() for r in refs] == ["IfcSite"]


def test_alignment_emission_is_byte_deterministic(tmp_path):
    a, _ = _emit(tmp_path, _model()[0], "one.ifc")
    b, _ = _emit(tmp_path, _model()[0], "two.ifc")
    assert a.read_bytes() == b.read_bytes()


def test_ifc4_opt_out_writes_no_alignment_and_says_so(tmp_path, capsys):
    m, *_ = _model(schema="IFC4")
    _out, f = _emit(tmp_path, m)
    assert f.schema == "IFC4"                 # which has no IfcAlignment at all
    assert "IfcAlignment is IFC4X3-only" in capsys.readouterr().err


def _end_direction(sp):
    """A horizontal segment's direction at its end (radians, CCW from +x)."""
    d = sp.StartDirection
    if sp.PredefinedType == "CIRCULARARC" and sp.StartRadiusOfCurvature:
        d += sp.SegmentLength / sp.StartRadiusOfCurvature
    return d


@pytest.mark.parametrize("bearing", ["N 10-0-0 E", "S 80-0-0 E",
                                     "S 10-0-0 W", "N 80-0-0 W"])
@pytest.mark.parametrize("ends_on", ["tangent", "curve"])
def test_the_closing_segment_carries_the_final_direction(tmp_path, bearing,
                                                          ends_on):
    """ifcopenshell 0.9 writes the zero-length terminator pi off the end
    tangent when the final heading is past 90 degrees (#51); the geometry is
    right, so only the semantic segment disagrees. Every quadrant, ending on a
    tangent or on a curve, closes facing the way the alignment ends."""
    import ifcopenshell.api.alignment as api
    run = [{"kind": "tangent", "bearing": bearing, "length": 120.0}]
    if ends_on == "curve":
        run.append({"kind": "curve", "delta": "25-0-0", "radius": 400.0,
                    "turn": "R", "length": 174.533})
    ctx = ProjectContext(name="Alignment Fixture", schema="IFC4X3_ADD2",
                         epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
                         base_h=200.0, guid_ns=uuid.UUID(int=51))
    al = Alignment(POB, run, name="ML")
    sw = SweptSection("deck", RECT, al, al.s_start, al.s_end, origin=ctx)
    m = StructureModel("align", ctx)
    m.add(Element.from_geometry("deck", sw, ifc_class="IfcSlab",
                                quantities={"volume_cf": sw.volume_cf}))
    _out, f = _emit(tmp_path, m)
    (ifc_al,) = f.by_type("IfcAlignment")
    segs = [s.DesignParameters for s in
            api.get_layout_segments(api.get_horizontal_layout(ifc_al))]
    last, term = segs[-2], segs[-1]
    assert term.SegmentLength == 0.0
    d = term.StartDirection - _end_direction(last)
    assert abs(math.atan2(math.sin(d), math.cos(d))) < 1e-9


def _spliced_kinked_alignment():
    """A line spliced from two pieces whose join kinks, as a LandXML line is
    read in when its elements' directions disagree: a tangent at N 10 E,
    then a right curve leaving 0.5 deg further east than the tangent ran."""
    a = Alignment(POB, [{"kind": "tangent", "bearing": "N 10-0-0 E",
                         "length": 120.0}], name="KL")
    n1, e1 = a.end_point[0], a.end_point[1]
    b = Alignment({"station": a.s_end, "northing": n1, "easting": e1,
                   "azimuth": 10.5},
                  [{"kind": "curve", "delta": "25-0-0", "radius": 400.0,
                    "turn": "R", "length": 174.533},
                   {"kind": "tangent", "bearing": "N 35-30-0 E",
                    "length": 100.0}], name="KL")
    a.segments.extend(b.segments)
    a.s_end, a.end_point = b.s_end, b.end_point
    return a


def test_a_curve_after_a_kink_leaves_on_its_own_heading(tmp_path):
    """At a kinked join point_az(s0) resolves to the previous segment, whose
    heading the arc used to take: the IFC's arc then ran 0.5 deg off the
    model's and ended ~1.5 ft from the next tangent (DISCONTINUOUS, which
    also broke IfcCompositeCurve.CurveContinuous)."""
    from bimforge.author.placement import ifc_alignment_problems
    ctx = ProjectContext(name="Kink Fixture", schema="IFC4X3_ADD2", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0, base_h=200.0,
                         guid_ns=uuid.UUID(int=333))
    al = _spliced_kinked_alignment()
    seg = al.segments[1]
    assert seg["kind"] == "curve"
    assert abs(al.point_az(seg["s0"])[2] - seg["az0"]) > 0.4   # the kink
    # a sweep refuses a kink; it runs past the join, the IfcAlignment is whole
    sw = SweptSection("deck", RECT, al, 1130.0, al.s_end - 10.0, origin=ctx)
    m = StructureModel("kink", ctx)
    m.add(Element.from_geometry("deck", sw, ifc_class="IfcSlab",
                                quantities={"volume_cf": sw.volume_cf}))
    out, f = _emit(tmp_path, m)
    assert ifc_alignment_problems(m, out) == []
    hz = [s for s in f.by_type("IfcAlignmentHorizontalSegment")
          if s.PredefinedType == "CIRCULARARC"]
    assert len(hz) == 1
    assert math.isclose(hz[0].StartDirection,
                        math.radians(90.0 - seg["az0"]), abs_tol=1e-9)
    # only the closing segment of the plan curve is DISCONTINUOUS
    for cc in f.by_type("IfcCompositeCurve"):
        segs = [s for s in cc.Segments if s.is_a("IfcCurveSegment")]
        assert [s.Transition for s in segs].count("DISCONTINUOUS") <= 1
