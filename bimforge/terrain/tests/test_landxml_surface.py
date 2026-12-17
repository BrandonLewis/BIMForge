"""LandXML 1.2 `<Surface>` TINs as design grades (G.10e, #183).

The fixtures are small and synthetic, written here, shaped as a Civil 3D
export writes them: points "northing easting elevation", faces by point id,
invisible faces `i="1"`, a Definition whose elevMin is junk. Each surface is
written into a real model, emitted, and read back from the IFC: the points
the visible faces use, vertex for vertex, and the visible faces, triangle
for triangle.
"""
from __future__ import annotations

import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.util.unit  # noqa: E402

from bimforge.author.model import StructureModel  # noqa: E402
from bimforge.author.project import (INTL_FT_TO_M,  # noqa: E402
                                     US_SURVEY_FT_TO_M, ProjectContext)
from bimforge.terrain import landxml as L  # noqa: E402

BASE_N, BASE_E, BASE_H = 1_943_000.0, 6_594_000.0, 200.0

#: id -> (northing, easting, elevation), survey feet; point 9 is used only
#: by the invisible face, point 10 by no face
PTS = {
    "1": (BASE_N + 0.0, BASE_E + 0.0, 210.0),
    "2": (BASE_N + 0.0, BASE_E + 50.0, 211.5),
    "3": (BASE_N + 40.0, BASE_E + 50.0, 213.25),
    "4": (BASE_N + 40.0, BASE_E + 0.0, 212.0),
    "5": (BASE_N + 20.0, BASE_E + 25.0, 214.125),
    "9": (BASE_N + 90.0, BASE_E + 25.0, 190.0),
    "10": (BASE_N - 30.0, BASE_E - 30.0, 300.0),
}
#: the visible faces, by id, in file order
VISIBLE = [("1", "2", "5"), ("2", "3", "5"), ("3", "4", "5"), ("4", "1", "5")]
#: an invisible face bridging the gap to a point the designer left out
INVISIBLE = [("4", "3", "9")]


def _xml(surfaces=(("FG", PTS, VISIBLE, INVISIBLE),), *,
         units='<Imperial linearUnit="USSurveyFoot" '
               'areaUnit="squareFoot" volumeUnit="cubicYard"/>',
         epsg="2226", elev_min="-1.79769313486232E+308",
         boundary=False) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" '
           'version="1.2">',
           f"<Units>{units}</Units>"]
    if epsg:
        out.append(f'<CoordinateSystem epsgCode="{epsg}" '
                   f'verticalDatum="NAVD88"/>')
    out.append("<Surfaces>")
    for name, pts, vis, inv in surfaces:
        out.append(f'<Surface name="{name}">')
        if boundary:
            out.append('<SourceData><Boundaries><Boundary name="B" '
                       'bndType="outer"/></Boundaries></SourceData>')
        out.append(f'<Definition surfType="TIN" elevMin="{elev_min}" '
                   f'elevMax="1.79769313486232E+308"><Pnts>')
        out += [f'<P id="{i}">{n!r} {e!r} {z!r}</P>' for i, (n, e, z)
                in pts.items()]
        out.append("</Pnts><Faces>")
        out += [f"<F>{' '.join(f)}</F>" for f in vis]
        out += [f'<F i="1">{" ".join(f)}</F>' for f in inv]
        out.append("</Faces></Definition></Surface>")
    out.append("</Surfaces></LandXML>")
    return "\n".join(out)


def _write(tmp_path, text, name="design.xml"):
    p = tmp_path / name
    p.write_text(text, "utf-8")
    return p


def _ctx(unit="us-survey-ft", epsg=2226):
    return ProjectContext(name="grade", epsg=epsg, base_e=BASE_E,
                          base_n=BASE_N, base_h=BASE_H,
                          ft_to_m=US_SURVEY_FT_TO_M if unit == "us-survey-ft"
                          else INTL_FT_TO_M, guid_ns=uuid.UUID(int=183))


def _emit(tmp_path, model):
    from bimforge.author.emit_ifc import emit_ifc
    out = tmp_path / "grade.ifc"
    emit_ifc(model, str(out))
    return ifcopenshell.open(str(out))


def _mesh(f, object_type="FINISHEDGRADE"):
    (g,) = [g for g in f.by_type("IfcGeographicElement")
            if g.ObjectType == object_type]
    (body,) = [r for r in g.Representation.Representations
               if r.RepresentationIdentifier == "Body"]
    (mesh,) = body.Items
    return g, mesh


def _used():
    """The ids the visible faces use, in point (file) order."""
    used = {i for f in VISIBLE for i in f}
    return [i for i in PTS if i in used]


def test_the_surface_reads_its_visible_faces_and_their_points(tmp_path):
    s = L.read_surface(_write(tmp_path, _xml()))
    ids = _used()
    assert s.name == "FG" and s.unit == "USSurveyFoot" and s.epsg == 2226
    # northing, easting, elevation as written, in file order, unmoved
    assert s.points == [PTS[i] for i in ids]
    assert s.faces == [tuple(ids.index(i) for i in f) for f in VISIBLE]
    # the invisible face, and the points only it (or nothing) uses, are out
    assert (s.invisible_faces, s.points_dropped) == (1, 2)


def test_the_elevation_range_is_the_points_not_the_definition(tmp_path):
    # Civil 3D can write elevMin about -1.8e308: it is never read
    s = L.read_surface(_write(tmp_path, _xml()))
    zs = [PTS[i][2] for i in _used()]
    assert s.elevation_range == (min(zs), max(zs)) == (210.0, 214.125)
    p = L.provenance(s, "FINISHEDGRADE")
    assert (p["ElevationMin"], p["ElevationMax"]) == (210.0, 214.125)
    # not the invisible face's low point either
    assert 190.0 not in s.elevation_range


def test_a_surface_round_trips_through_the_ifc(tmp_path):
    """Points to IFC vertices, one for one and in order; visible faces to
    IFC triangles, one for one and in order. The file's survey feet are the
    project's, so every coordinate is the file's own less the base point."""
    ctx = _ctx()
    m = StructureModel("grade", ctx)
    el = L.add_landxml_surface(m, ctx, _write(tmp_path, _xml()))
    assert (el.name, el.object_type, el.body) == ("FG", "FINISHEDGRADE",
                                                  "surface")
    assert (el.classifications, el.quantities) == ([], {})
    f = _emit(tmp_path, m)
    g, mesh = _mesh(f)
    assert mesh.is_a("IfcTriangulatedFaceSet") and mesh.Closed is False
    k = ifcopenshell.util.unit.calculate_unit_scale(f) / ctx.ft_to_m
    got = [tuple(c * k for c in p) for p in mesh.Coordinates.CoordList]
    ids = _used()
    want = [(PTS[i][1] - BASE_E, PTS[i][0] - BASE_N, PTS[i][2] - BASE_H)
            for i in ids]
    assert len(got) == len(want)
    assert all(abs(a - b) < 1e-9 for p, q in zip(got, want) for a, b in zip(p, q))
    # IFC indices are 1-based
    assert [tuple(i - 1 for i in t) for t in mesh.CoordIndex] == [
        tuple(ids.index(i) for i in fc) for fc in VISIBLE]
    # no pay code, no openings, its provenance in BIMForge_Terrain
    assert not [r for r in f.by_type("IfcRelAssociatesClassification")
                if g in r.RelatedObjects]
    import ifcopenshell.util.element as E
    p = E.get_psets(g)["BIMForge_Terrain"]
    assert (p["Source"], p["SourceSurface"], p["SourceUnit"]) == (
        "LandXML 1.2 design.xml", "FG", "USSurveyFoot")
    assert (p["PointCount"], p["FaceCount"], p["InvisibleFacesDropped"],
            p["PointsDropped"]) == (5, 4, 1, 2)
    assert E.get_container(g) == f.by_type("IfcSite")[0]


def test_an_invisible_face_leaves_its_gap(tmp_path):
    """Kept, the invisible face would bridge the gap to point 9: the plan
    area is the visible faces' alone."""
    ctx = _ctx()
    m = StructureModel("grade", ctx)
    el = L.add_landxml_surface(m, ctx, _write(tmp_path, _xml()))
    v, t = el.geometry["verts"], el.geometry["tris"]

    def area(a, b, c):
        return abs((b[0] - a[0]) * (c[1] - a[1])
                   - (c[0] - a[0]) * (b[1] - a[1])) / 2
    assert sum(area(*(v[i] for i in tri)) for tri in t) == pytest.approx(
        50.0 * 40.0)
    assert min(p[1] for p in v) == 0.0 and max(p[1] for p in v) == 40.0


@pytest.mark.parametrize("unit, project, k", [
    # survey feet into a survey-foot project: the numbers are the file's
    ("USSurveyFoot", "us-survey-ft", 1.0),
    # international feet into a survey-foot project
    ("foot", "us-survey-ft", INTL_FT_TO_M / US_SURVEY_FT_TO_M),
    # survey feet into an international-foot project
    ("USSurveyFoot", "ft", US_SURVEY_FT_TO_M / INTL_FT_TO_M),
    # metres into a survey-foot project
    ("meter", "us-survey-ft", 1.0 / US_SURVEY_FT_TO_M),
])
def test_the_file_unit_maps_to_the_project_foot(tmp_path, unit, project, k):
    system = "Metric" if unit == "meter" else "Imperial"
    text = _xml(units=f'<{system} linearUnit="{unit}"/>')
    ctx = _ctx(project)
    s = L.read_surface(_write(tmp_path, text))
    pts = s.model_points(ctx.ft_to_m)
    want = [PTS[i] for i in _used()]
    if k == 1.0:
        assert pts == want                   # not even a rounding
    else:
        assert all(abs(a - b * k) <= 1e-12 * abs(b * k) for p, q
                   in zip(pts, want) for a, b in zip(p, q))
    # and in the written IFC (SI metres), the file's own metres
    m = StructureModel("grade", ctx)
    L.add_landxml_surface(m, ctx, tmp_path / "design.xml")
    f = _emit(tmp_path, m)
    _, mesh = _mesh(f)
    si = ifcopenshell.util.unit.calculate_unit_scale(f)
    to_m = L.LINEAR_UNITS[unit]
    base = (BASE_E * ctx.ft_to_m, BASE_N * ctx.ft_to_m, BASE_H * ctx.ft_to_m)
    for p, q in zip(mesh.Coordinates.CoordList, want):
        got = (p[0] * si + base[0], p[1] * si + base[1], p[2] * si + base[2])
        assert got == pytest.approx((q[1] * to_m, q[0] * to_m, q[2] * to_m),
                                    abs=1e-6)


def test_a_survey_foot_surface_in_a_survey_foot_project_is_not_rescaled():
    s = L.LandXMLSurface("s", [(1.1, 2.2, 3.3)], [], "USSurveyFoot",
                         L.LINEAR_UNITS["USSurveyFoot"],
                         L.LINEAR_UNITS["USSurveyFoot"])
    assert s.model_points(US_SURVEY_FT_TO_M) == [(1.1, 2.2, 3.3)]


def test_an_elevation_unit_of_its_own(tmp_path):
    text = _xml(units='<Metric linearUnit="meter" elevationUnit="millimeter"/>')
    s = L.read_surface(_write(tmp_path, text))
    (n, e, z), = s.model_points(1.0)[:1]
    assert (n, e) == PTS["1"][:2] and z == pytest.approx(PTS["1"][2] / 1000)


def test_the_caller_picks_the_surface_and_its_role(tmp_path):
    other = {k: (n, e, z - 3.0) for k, (n, e, z) in PTS.items()}
    p = _write(tmp_path, _xml((("FG", PTS, VISIBLE, INVISIBLE),
                               ("Datum", other, VISIBLE, []))))
    ctx = _ctx()
    m = StructureModel("grade", ctx)
    el = L.add_landxml_surface(m, ctx, p, surface="Datum", role="subgrade",
                               name="Subgrade")
    assert (el.name, el.object_type) == ("Subgrade", "SUBGRADE")
    assert el.geometry["provenance"]["SourceSurface"] == "Datum"
    assert L.surface_names(p) == ["FG", "Datum"]


def test_several_surfaces_and_none_named_is_refused(tmp_path):
    p = _write(tmp_path, _xml((("FG", PTS, VISIBLE, []),
                               ("EG", PTS, VISIBLE, []))))
    with pytest.raises(L.LandXMLSurfaceError,
                       match=r"2 surfaces \['FG', 'EG'\]; name the one"):
        L.read_surface(p)


def test_a_surface_not_in_the_file_is_refused(tmp_path):
    with pytest.raises(L.LandXMLSurfaceError,
                       match=r"no surface named 'Top'; the file has \['FG'\]"):
        L.read_surface(_write(tmp_path, _xml()), "Top")


@pytest.mark.parametrize("text, match", [
    (_xml(units=""), "no <Units> linearUnit"),
    (_xml(units='<Imperial linearUnit="chain"/>'), "unit 'chain'"),
    (_xml((("FG", PTS, [("1", "2", "77")], []),)),
     r"names point\(s\) \['77'\]"),
    (_xml((("FG", PTS, [("1", "2")], []),)), "has 2 points, not 3"),
    (_xml((("FG", PTS, [], VISIBLE),)), "no visible faces"),
    (_xml().replace('surfType="TIN"', 'surfType="grid"'), "is not TIN"),
    (_xml().replace('<P id="2">', '<P id="1">'), "written twice"),
])
def test_a_malformed_surface_is_refused(tmp_path, text, match):
    with pytest.raises(L.LandXMLSurfaceError, match=match):
        L.read_surface(_write(tmp_path, text))


def test_another_crs_is_refused(tmp_path):
    ctx = _ctx(epsg=2227)
    with pytest.raises(L.LandXMLSurfaceError,
                       match="in EPSG:2226, the project in EPSG:2227"):
        L.add_landxml_surface(StructureModel("g", ctx), ctx,
                              _write(tmp_path, _xml()))


def test_a_boundary_is_recorded_not_applied(tmp_path):
    s = L.read_surface(_write(tmp_path, _xml(boundary=True)))
    assert len(s.faces) == len(VISIBLE)
    p = L.provenance(s, "FINISHEDGRADE")
    assert p["SourceDataNotApplied"] == "Boundaries"
    assert p["Limit"] == "the edge of the visible faces"
    # with no Boundary or Breaklines there is nothing to record
    assert "SourceDataNotApplied" not in L.provenance(
        L.read_surface(_write(tmp_path, _xml(), "plain.xml")), "FINISHEDGRADE")


def test_est_bim_lists_a_files_surfaces(tmp_path, capsys):
    from bimforge.bim.cli import main
    p = _write(tmp_path, _xml((("FG", PTS, VISIBLE, INVISIBLE),
                               ("Bad", PTS, [], VISIBLE))))
    assert main(["landxml-surfaces", str(p)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == ("'FG': 5 points, 4 faces (1 invisible left out, 2 "
                      "points no visible face uses), elevation 210 to 214.125 "
                      "USSurveyFoot, EPSG:2226")
    assert out[1].startswith("'Bad': not read:")
    assert main(["landxml-surfaces", str(tmp_path / "none.xml")]) == 1
    (tmp_path / "junk.xml").write_text("<LandXML>", "utf-8")
    assert main(["landxml-surfaces", str(tmp_path / "junk.xml")]) == 1


@pytest.mark.parametrize("file_datum, project_datum, warned", [
    ("NAVD88", "NGVD29", True),
    # the same after case, spaces, hyphens and underscores
    ("NAVD 88", "navd-88", False),
    ("NAVD_88", "NAVD88", False),
    # either missing: nothing to compare
    (None, "NGVD29", False),
    ("NAVD88", None, False),
])
def test_another_vertical_datum_is_warned_and_kept(tmp_path, file_datum,
                                                   project_datum, warned):
    import dataclasses
    text = _xml()
    text = (text.replace(' verticalDatum="NAVD88"', "") if file_datum is None
            else text.replace('verticalDatum="NAVD88"',
                              f'verticalDatum="{file_datum}"'))
    ctx = dataclasses.replace(_ctx(), vertical_datum=project_datum)
    m = StructureModel("grade", ctx)
    said = []
    el = L.add_landxml_surface(m, ctx, _write(tmp_path, text), log=said.append)
    assert m.elements == [el]                      # kept either way
    assert [s for s in said if s.startswith("warning:")] == (
        [f"warning: design.xml: surface 'FG' is in vertical datum "
         f"{file_datum!r}, the project in {project_datum!r}; it is kept as "
         f"written, with no shift"] if warned else [])
    # no shift: the elevations are the file's own
    assert el.geometry["verts"][0][2] == PTS["1"][2] - BASE_H
