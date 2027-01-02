"""A profile that stops before its line does (#265).

An agency's profile grade often covers part of a line. The IfcAlignment
keeps the whole horizontal and its vertical ends where the profile does
(IFC 4.3 asks only that vertical segments join end to start; the gradient
curve is parametrized by its BaseCurve, and buildingSMART's ALB / ALS rules
compare no extents). Two pieces on the line with the same profile are one
IfcAlignment. Figures by hand on test_emit_alignment's line, 10+00 to
13+73.07, with its profile ended at 13+00.
"""
from __future__ import annotations

import contextlib
import io
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.api.alignment as api  # noqa: E402

from bimforge.author.alignment import Profile  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.sweep import SweptSection  # noqa: E402
from bimforge.author.tests.test_emit_alignment import (  # noqa: E402
    PROFILE, RECT, _emit, _model)
from bimforge.bim.alignment_station import AlignmentStationer  # noqa: E402

END = 1300.0
LINE = 120.0 + 174.533 + 78.540


def _short_model():
    m, al, _prof = _model()
    m.elements.clear()
    for name, s0, s1 in (("deck A", 1010.0, 1200.0), ("deck B", 1200.0, 1290.0)):
        # each piece its own Profile object, the same curves and end
        sw = SweptSection(name, RECT, al, s0, s1, profile=Profile(PROFILE, end=END),
                          origin=m.ctx)
        m.add(Element.from_geometry(name, sw, ifc_class="IfcSlab",
                                    quantities={"volume_cf": sw.volume_cf}))
    return m, al


@pytest.fixture(scope="module")
def emitted(tmp_path_factory):
    m, al = _short_model()
    out, f = _emit(tmp_path_factory.mktemp("short"), m)
    return m, al, out, f


def test_the_two_pieces_share_one_alignment(emitted):
    *_, f = emitted
    assert [a.Name for a in f.by_type("IfcAlignment")] == ["ML"]
    assert len(f.by_type("IfcGradientCurve")) == 1


def test_two_copies_of_a_whole_line_profile_are_one_alignment(tmp_path):
    # the dedupe is by what the profile is, with or without an end
    m, al, _prof = _model()
    sw = SweptSection("deck 2", RECT, al, 1010.0, 1100.0, profile=Profile(PROFILE),
                      origin=m.ctx)
    m.add(Element.from_geometry("deck 2", sw, ifc_class="IfcSlab",
                                quantities={"volume_cf": sw.volume_cf}))
    _out, f = _emit(tmp_path, m)
    assert [a.Name for a in f.by_type("IfcAlignment")] == ["ML"]


def test_the_vertical_ends_with_the_profile(emitted):
    m, al, _out, f = emitted
    k = m.ctx.ft_to_m
    (ia,) = f.by_type("IfcAlignment")
    segs = [s.DesignParameters for s in api.get_layout_segments(api.get_vertical_layout(ia))]
    last = segs[-1]
    assert (last.StartDistAlong + last.HorizontalLength) / k == pytest.approx(END - 1000.0)
    horiz = [s.DesignParameters for s in api.get_layout_segments(api.get_horizontal_layout(ia))]
    assert sum(s.SegmentLength for s in horiz) / k == pytest.approx(LINE, abs=1e-6)
    st = AlignmentStationer(f, ia)
    assert st.profile_end / k == pytest.approx(END - 1000.0, abs=1e-6)
    assert st.length / k == pytest.approx(LINE, abs=1e-6)
    # the last grade, 13+00 on the -2 % tangent past the EVC at 12+50
    fr = st.frame_at_station(END * k)
    z = 240.0 + 0.03 * 200.0 - 0.05 / 400.0 * 200.0 ** 2 - 0.02 * 50.0
    assert st.to_unit(st.elevation_m(fr.point[2]), "ft") == pytest.approx(z, abs=1e-4)


def test_the_post_emit_gate_passes_it(emitted):
    from bimforge.author.placement import ifc_alignment_problems
    m, _al, out, _f = emitted
    assert ifc_alignment_problems(m, out) == []


def test_the_gate_catches_a_file_whose_profile_ends_elsewhere(emitted):
    from bimforge.author.placement import ifc_alignment_problems
    m, _al, out, _f = emitted
    profs = {id(el.geometry.profile): el.geometry.profile for el in m.elements}
    try:
        for p in profs.values():
            p.end = None                      # the model now runs it to 13+73.07
        assert ifc_alignment_problems(m, out) == [
            f"alignment ML: the IFC's profile ends at {END:.2f}, the model's at "
            f"{1000.0 + LINE:.2f}"]
    finally:
        for p in profs.values():
            p.end = END


def test_a_profile_that_ends_at_the_line_s_start_is_refused(tmp_path):
    m, al, _prof = _model()
    m.elements[0].geometry.profile.end = 1000.0
    with pytest.raises(ValueError, match=r"its profile ends at 10\+00\.00, at or before "
                                         r"the line's start"):
        _emit(tmp_path, m)


def test_a_profile_with_no_end_is_written_as_before(tmp_path):
    m, al, _prof = _model()
    _out, f = _emit(tmp_path, m)
    (ia,) = f.by_type("IfcAlignment")
    segs = [s.DesignParameters for s in api.get_layout_segments(api.get_vertical_layout(ia))]
    last = segs[-1]
    assert (last.StartDistAlong + last.HorizontalLength) / m.ctx.ft_to_m == pytest.approx(
        LINE, abs=1e-6)


# ------------------------------------------------ the families that sweep a line
PAYCODES = """rules:
  - {match: "(?i)^HMA ", group: pave}
  - {match: "(?i)^(Cut|Fill) ", group: earth}
groups:
  pave: {measure: GrossVolume}
  earth: {measure: GrossVolume}
codes:
  PAVE: {group: pave, measure: GrossVolume, unit: CY, item_number: "0001",
         description: "Pavement courses"}
  EARTH: {group: earth, measure: GrossVolume, unit: CY, item_number: "0002",
          description: "Earthwork"}
"""


def _corridor(tmp_path, end):
    import yaml
    from bimforge.author.families.registry import build_from_spec
    params = {
        "alignment": {"name": "ML", "pob": {"station": 1000.0, "northing": 1943000.0,
                                            "easting": 6594000.0},
                      "run": [{"kind": "tangent", "bearing": "N 0-0-0 E", "length": 300.0}]},
        "profile": {"curves": [{"bvc_station": 1000.0, "bvc_elev": 300.0, "g_in_pct": 0.0,
                                "g_out_pct": 0.0, "length_ft": 0.0, "evc_station": 1000.0,
                                "evc_elev": 300.0}], "end": end},
        "ground": {"source": "plane", "elevation": 296.0},
        "section": {"components": [{"name": "lane", "kind": "carriageway", "width": 12.0}],
                    "courses": [{"name": "HMA", "type": "PAVEMENT", "thickness": 0.5}],
                    "side_slopes": {"cut": {"ratio": 2.0}, "fill": {"ratio": 2.0},
                                    "daylight_limit_ft": 60}},
        "stations": {"interval": 25, "band": 100}}
    (tmp_path / "c.paycodes.yaml").write_text(PAYCODES, "utf-8")
    spec = {"family": "road-corridor", "params": params, "paycodes": "./c.paycodes.yaml",
            "outputs": {"ifc": "out/c.ifc"},
            "project": {"name": "Short profile", "epsg": 2226,
                        "base": [6594000.0, 1943000.0, 300.0],
                        "guid_ns": str(uuid.UUID(int=265)), "schema": "IFC4X3_ADD2",
                        "facility": {"kind": "road"}}}
    (tmp_path / "c.spec.yaml").write_text(yaml.safe_dump(spec, sort_keys=False), "utf-8")
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        return build_from_spec(str(tmp_path / "c.spec.yaml")), err.getvalue()


def test_a_corridor_past_its_profile_s_end_is_refused(tmp_path):
    with pytest.raises(ValueError, match=r"road-corridor runs to 13\+00\.00, past its "
                                         r"profile's end at 12\+00\.00"):
        _corridor(tmp_path, 1200.0)


def test_a_bad_profile_end_is_refused():
    with pytest.raises(ValueError, match=r"profile\.end: a station \(ft\), not 'x'"):
        Profile.from_params({"curves": PROFILE, "end": "x"})


def test_a_shared_alignment_s_profile_may_say_where_it_ends():
    from bimforge.author.placement import SharedAlignment
    line = {"pob": {"station": 1000.0, "northing": 0.0, "easting": 0.0},
            "run": [{"kind": "tangent", "bearing": "N 0-0-0 E", "length": 300.0}]}
    sa = SharedAlignment("L", dict(line, profile={"curves": PROFILE, "end": END}))
    assert sa.profile.end == END and sa.profile.curves == PROFILE
    assert SharedAlignment("L", dict(line, profile=PROFILE)).profile.end is None
    with pytest.raises(ValueError, match=r"profile is a list of curves, or \{curves"):
        SharedAlignment("L", dict(line, profile={"end": END}))
