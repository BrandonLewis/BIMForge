"""LandXML surfaces in (G.10e): the reader, the clip, the unit rule, and the
spec's `terrain: source: landxml` and `surfaces:` blocks. The fixtures are
synthetic planes written here, so every elevation is known in closed form."""
from __future__ import annotations

import uuid

import numpy as np
import pytest

from bimforge.author.corridor.ground import TinGround
from bimforge.author.model import Element, StructureModel
from bimforge.author.project import ProjectContext
from bimforge.terrain import attach as A
from bimforge.terrain import landxml as LX
from bimforge.terrain import spec as S

BASE_E, BASE_N = 6594000.0, 1943000.0


def _plane(e, n):
    """z = 100 + 0.01 (e - BASE_E) - 0.02 (n - BASE_N)."""
    return 100.0 + 0.01 * (e - BASE_E) - 0.02 * (n - BASE_N)


def _grid_surface(name, *, step=50.0, nx=9, ny=9, e0=BASE_E - 200, n0=BASE_N - 200,
                  unit_scale=1.0, hide=(), id0=1):
    """A <Surface> of a regular grid split into triangles over the plane,
    coordinates times unit_scale (metres per foot writes a metre file)."""
    pts, ids = [], {}
    k = id0
    for j in range(ny):
        for i in range(nx):
            e, n = e0 + i * step, n0 + j * step
            ids[i, j] = k
            pts.append(f'<P id="{k}">{n * unit_scale:.4f} {e * unit_scale:.4f} '
                       f'{_plane(e, n) * unit_scale:.6f}</P>')
            k += 1
    faces = []
    f = 0
    for j in range(ny - 1):
        for i in range(nx - 1):
            a, b, c, d = ids[i, j], ids[i + 1, j], ids[i + 1, j + 1], ids[i, j + 1]
            for tri in ((a, b, c), (a, c, d)):
                hidden = ' i="1"' if f in hide else ""
                faces.append(f"<F{hidden}>{tri[0]} {tri[1]} {tri[2]}</F>")
                f += 1
    return (f'<Surface name="{name}" desc="synthetic plane"><Definition surfType="TIN">'
            f'<Pnts>{"".join(pts)}</Pnts><Faces>{"".join(faces)}</Faces>'
            f'</Definition></Surface>')


def _write(tmp_path, *surfaces, unit="USSurveyFoot", system="Imperial",
           fname="ground.xml"):
    body = (f'<?xml version="1.0"?><LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" '
            f'version="1.2"><Units><{system} linearUnit="{unit}"/></Units>'
            f'<Application name="Synthetic" version="1"/>'
            f'<Surfaces>{"".join(surfaces)}</Surfaces></LandXML>')
    p = tmp_path / fname
    p.write_text(body, encoding="utf-8")
    return p


def ctx(epsg=2226):
    return ProjectContext(name="t", epsg=epsg, base_e=BASE_E, base_n=BASE_N,
                          vertical_datum="NAVD88", guid_ns=uuid.UUID(int=3))


def _box(name, x, y):
    return Element(name, ifc_class="IfcWall", x_ft=x, y_ft=y,
                   geometry={"kind": "prism", "base": [(0, 0), (10, 0), (10, 2), (0, 2)],
                             "z_bot": 0.0, "z_top": 5.0})


# -- the reader -----------------------------------------------------------

def test_reads_points_northing_first_and_every_visible_face(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=3, ny=3))
    s = LX.read_surface(p)
    assert s.name == "EG" and s.linear_unit == "USSurveyFoot"
    assert s.points.shape == (9, 3) and s.faces.shape == (8, 3)
    # column 0 is northing, 1 easting
    assert s.points[:, 0].min() == pytest.approx(BASE_N - 200)
    assert s.points[:, 1].min() == pytest.approx(BASE_E - 200)
    for n, e, z in s.points:
        assert z == pytest.approx(_plane(e, n), abs=1e-6)
    assert s.application == "Synthetic 1"
    assert s.provenance()["Source"] == "LandXML surface EG"


def test_hidden_faces_are_dropped_and_counted(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=3, ny=3, hide=(0, 1)))
    s = LX.read_surface(p)
    assert len(s.faces) == 6 and s.hidden_faces == 2
    # a point only the hidden faces used is dropped too
    assert len(s.points) == 8


def test_point_ids_need_not_start_at_one(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=3, ny=3, id0=1001))
    s = LX.read_surface(p)
    assert s.faces.max() < len(s.points)


def test_picks_a_surface_by_name_and_refuses_ambiguity(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=2, ny=2),
               _grid_surface("FG", nx=3, ny=3))
    assert LX.surface_names(p) == ["EG", "FG"]
    assert len(LX.read_surface(p, "FG").faces) == 8
    assert len(LX.read_surface(p, "EG").faces) == 2
    with pytest.raises(ValueError, match="name one"):
        LX.read_surface(p)
    with pytest.raises(ValueError, match="no surface 'XG'"):
        LX.read_surface(p, "XG")


def test_a_face_naming_a_missing_point_fails(tmp_path):
    bad = ('<Surface name="EG"><Definition surfType="TIN"><Pnts>'
           '<P id="1">0 0 0</P><P id="2">0 1 0</P><P id="3">1 0 0</P></Pnts>'
           '<Faces><F>1 2 4</F></Faces></Definition></Surface>')
    with pytest.raises(ValueError, match="not there"):
        LX.read_surface(_write(tmp_path, bad))


def test_an_unknown_unit_fails(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=2, ny=2), unit="furlong")
    with pytest.raises(ValueError, match="linear unit"):
        LX.read_surface(p)


def test_clip_keeps_faces_touching_the_box_only():
    s_pts = np.array([[0, 0, 0], [0, 10, 0], [10, 10, 0], [10, 0, 0],
                      [0, 100, 0], [0, 110, 0], [10, 110, 0]], dtype=float)
    faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6]])
    pts, fc = LX.clip(s_pts, faces, (-1, -1, 20, 20))      # (e0, n0, e1, n1)
    assert len(fc) == 2 and len(pts) == 4 and fc.max() == 3


@pytest.mark.parametrize("unit,crs_m,expect", [
    ("USSurveyFoot", 1200 / 3937, 1.0),
    ("foot", 1200 / 3937, 1.0),             # loose labels read as the CRS foot
    ("USSurveyFoot", 0.3048, 1.0),
    ("meter", 1200 / 3937, 3937 / 1200),
    ("foot", 1.0, 0.3048),
])
def test_unit_rule(unit, crs_m, expect):
    assert LX.to_crs_scale(unit, crs_m) == pytest.approx(expect)


# -- the spec ---------------------------------------------------------------

def test_parse_a_landxml_terrain_resolves_the_file(tmp_path):
    ts = S.parse({"source": "landxml", "file": "eg.xml", "surface": "EG",
                  "margin_ft": 50}, tmp_path)
    assert ts.source == "landxml" and ts.surface == "EG"
    assert ts.file == str(tmp_path / "eg.xml") and ts.margin_ft == 50


@pytest.mark.parametrize("block,match", [
    ({"source": "landxml"}, "needs `file`"),
    ({"source": "landxml", "file": "a.xml", "cache": "c"}, "for 3DEP"),
    ({"source": "dem", "cache": "c", "file": "a.xml"}, "for source landxml"),
    ({"source": "kml", "cache": "c"}, "not dem, lpc or landxml"),
])
def test_parse_refuses(block, match):
    with pytest.raises(ValueError, match=match):
        S.parse(block, None)


def test_parse_surfaces(tmp_path):
    out = S.parse_surfaces([{"role": "finished", "file": "fg.xml",
                             "surface": "FG"}], tmp_path)
    assert out[0].role == "finished" and out[0].file == str(tmp_path / "fg.xml")
    assert out[0].margin_ft is None
    with pytest.raises(ValueError, match="role"):
        S.parse_surfaces([{"role": "finish", "file": "x"}], None)
    with pytest.raises(ValueError, match="unknown keys"):
        S.parse_surfaces([{"role": "finished", "file": "x", "cache": "c"}], None)
    with pytest.raises(ValueError, match="list"):
        S.parse_surfaces({"role": "finished"}, None)


def test_terrain_attaches_clipped_to_the_footprint_in_the_model_frame(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=21, ny=21, step=50,
                                       e0=BASE_E - 500, n0=BASE_N - 500))
    model = StructureModel("t", ctx())
    model.add(_box("w", 0.0, 0.0))
    ts = S.parse({"source": "landxml", "file": p.name, "surface": "EG",
                  "margin_ft": 60}, tmp_path)
    el, ground, shift = S.attach_over(model, ctx(), ts,
                                      S.model_footprint(model, ctx()),
                                      log=lambda m: None)
    assert A.is_terrain(el) and shift == 0.0
    assert isinstance(ground, TinGround)
    v = np.array(el.geometry["verts"])
    # model frame: x east, y north, local to the base; clipped near the box
    assert v[:, 0].min() >= -60 - 50 and v[:, 0].max() <= 10 + 60 + 50
    for x, y, z in v:
        assert z == pytest.approx(_plane(x + BASE_E, y + BASE_N), abs=1e-6)
    assert len(el.geometry["tris"]) < 800
    prov = el.geometry["provenance"]
    assert prov["Clipped"] and prov["SourceSurface"] == "EG"
    # the corridor's ground answers on the TIN, exactly on the plane
    assert ground.z(BASE_N + 13.0, BASE_E + 7.0) == pytest.approx(
        _plane(BASE_E + 7.0, BASE_N + 13.0), abs=1e-6)


def test_a_metre_file_is_scaled_to_the_foot_crs(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=5, ny=5, unit_scale=1200 / 3937),
               unit="meter", system="Metric")
    model = StructureModel("t", ctx())
    model.add(_box("w", 0.0, 0.0))
    ts = S.parse({"source": "landxml", "file": str(p)}, None)
    el, _g, _s = S.attach_over(model, ctx(), ts, S.model_footprint(model, ctx()),
                               log=lambda m: None)
    for x, y, z in el.geometry["verts"]:
        assert z == pytest.approx(_plane(x + BASE_E, y + BASE_N), abs=1e-4)


def test_a_terrain_that_misses_the_footprint_fails(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=3, ny=3, e0=BASE_E + 5000))
    model = StructureModel("t", ctx())
    model.add(_box("w", 0.0, 0.0))
    ts = S.parse({"source": "landxml", "file": str(p), "margin_ft": 10}, None)
    with pytest.raises(ValueError, match="does not reach"):
        S.attach_over(model, ctx(), ts, S.model_footprint(model, ctx()),
                      log=lambda m: None)


def test_a_vshift_moves_the_surface_down(tmp_path):
    p = _write(tmp_path, _grid_surface("EG", nx=3, ny=3))
    model = StructureModel("t", ctx())
    model.add(_box("w", 0.0, 0.0))
    ts = S.parse({"source": "landxml", "file": str(p), "vshift_m": 0.3048006096},
                 None)
    el, _g, shift = S.attach_over(model, ctx(), ts,
                                  S.model_footprint(model, ctx()),
                                  log=lambda m: None)
    x, y, z = el.geometry["verts"][0]
    assert z == pytest.approx(_plane(x + BASE_E, y + BASE_N) - 1.0, abs=1e-6)


def test_design_surfaces_are_finished_grade_beside_the_terrain(tmp_path):
    p = _write(tmp_path, _grid_surface("FG", nx=3, ny=3))
    model = StructureModel("t", ctx())
    model.add(_box("w", 0.0, 0.0))
    sp = S.parse_surfaces([{"role": "finished", "file": p.name}], tmp_path)
    (el,) = S.add_spec_surfaces(model, ctx(), sp, log=lambda m: None)
    assert A.is_ground_surface(el) and not A.is_terrain(el)
    assert el.object_type == "FINISHEDGRADE"
    assert el.name == "Finishedgrade - FG"
    assert len(el.geometry["tris"]) == 8              # whole: no margin given
    assert not el.geometry["provenance"]["Clipped"]
