"""terrain/attach: the fetch -> shift -> mesh -> carve -> provenance orchestration.

Offline and deterministic: the collaborators (fetch_3dep_dem / fetch_3dep_lpc,
ncat_vertshift, workunit_meta, carve) are monkeypatched AT THE ATTACH MODULE'S
NAMES; grid_to_mesh and build_provenance run for real so the test exercises the
actual wiring between them.
"""
import uuid

import numpy as np
import pytest

from bimforge.author.model import StructureModel
from bimforge.author.project import ProjectContext
from bimforge.terrain import attach as A
from bimforge.terrain.grid import TerrainGrid

FT = 1.0 / 0.3048


def _model():
    ctx = ProjectContext(name="Terrain Fixture", epsg=26942,
                         guid_ns=uuid.UUID(int=11))
    return StructureModel("terrain", ctx)


def _grid(crs_epsg=26942, info=None):
    z = np.full((4, 4), 10.0)
    return TerrainGrid(z=z, bbox_m=(0.0, 0.0, 4.0, 4.0), spacing_m=1.0,
                       crs_epsg=crs_epsg, info=dict(info or {}))


def _never(*a, **k):
    raise AssertionError("collaborator should not have been called")


# ------------------------------------------------------------ DEM, explicit shift

def test_attach_dem_explicit_vshift_no_cuts(tmp_path, monkeypatch):
    seen = {}

    def fake_dem(bbox_m, spacing_m, crs_epsg, cache_path, refresh=False,
                 log=print):
        seen.update(bbox=bbox_m, spacing=spacing_m, crs=crs_epsg,
                    cache=str(cache_path), refresh=refresh)
        return _grid()

    monkeypatch.setattr(A, "fetch_3dep_dem", fake_dem)
    monkeypatch.setattr(A, "ncat_vertshift", _never)   # explicit vshift_m wins
    monkeypatch.setattr(A, "workunit_meta", _never)    # no lon/lat -> skipped
    monkeypatch.setattr(A, "carve", _never)            # cuts=() -> no carve
    m = _model()
    logs = []
    el = A.attach_terrain(m, (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          spacing_m=1.0, vshift_m=0.5, log=logs.append)
    assert len(m.elements) == 1 and el is m.elements[0]
    assert el.name.startswith("Existing ground")
    assert "USGS 3DEP DEM" in el.name
    assert "carved" not in el.name                     # no carve happened
    assert el.ifc_class == "IfcGeographicElement"
    assert el.predefined_type == "TERRAIN"
    assert el.classifications == []                    # reference geometry
    assert el.quantities == {}
    g = el.geometry
    assert g["kind"] == "mesh"
    assert g["units"] == "ft"
    assert len(g["verts"]) == 16                       # 4x4, all valid
    assert len(g["tris"]) == 18                        # 3x3 quads x 2
    # z = (z_m - vshift_m) * unit_scale, the single datum/unit conversion.
    assert g["verts"][0][2] == pytest.approx((10.0 - 0.5) * FT)
    prov = g["provenance"]
    assert prov["Source"] == "USGS 3DEP 1m DEM"
    assert prov["AppliedVerticalShift"] == pytest.approx(-0.5)
    assert prov["SourceCRS"] == "EPSG:26942 / EPSG:5703"
    assert prov["Carved"] is False
    assert prov["SurveyGrade"] is False
    assert "SourceWorkUnit" not in prov                # vintage skipped
    # the fetcher got the caller's bbox/CRS and a cache path off the stem
    assert seen["bbox"] == (0.0, 0.0, 4.0, 4.0)
    assert seen["crs"] == 26942
    assert seen["cache"].endswith("-3DEP-DEM.tif")
    assert any("vintage skipped" in ln for ln in logs)


def test_attach_requires_a_vertical_shift(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid())
    with pytest.raises(ValueError, match="vshift"):
        A.attach_terrain(_model(), (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                         cache_stem=str(tmp_path / "s"), unit_scale=FT)


# --------------------------------------------------- NCAT lookup + workunit

def test_attach_vshift_lookup_drives_ncat_and_workunit(tmp_path, monkeypatch):
    calls = {}

    def fake_shift(lat, lon, cache_path, *, fallback=None, log=print, **kw):
        calls["ncat"] = (lat, lon, str(cache_path), fallback)
        return 0.5

    def fake_wu(lon, lat, cache_path, refresh=False, log=print):
        calls["wu"] = (lon, lat, str(cache_path))
        return {"project": "CA_Test_2020", "workunit": "CA_Test_2020_A",
                "collect_start": "2020-02-01", "collect_end": "2020-03-01",
                "ql": "QL2"}

    fb = lambda lat, lon: 0.643
    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid())
    monkeypatch.setattr(A, "ncat_vertshift", fake_shift)
    monkeypatch.setattr(A, "workunit_meta", fake_wu)
    m = _model()
    el = A.attach_terrain(m, (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          vshift_lookup=(38.0, -120.0, fb), log=lambda s: None)
    lat, lon, cache, fallback = calls["ncat"]
    assert (lat, lon) == (38.0, -120.0)
    assert cache.endswith("-3DEP-vshift.json")
    assert fallback is fb
    # workunit lon/lat derive from the lookup tuple (lat, lon) -> (lon, lat)
    wlon, wlat, wcache = calls["wu"]
    assert (wlon, wlat) == (-120.0, 38.0)
    assert wcache.endswith("-3DEP-workunit.json")
    prov = el.geometry["provenance"]
    assert prov["AppliedVerticalShift"] == pytest.approx(-0.5)
    assert prov["SourceWorkUnit"] == "CA_Test_2020_A"
    assert prov["QualityLevel"] == "QL2"


# ------------------------------------------------------------------- carve

CUT = ([(0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0)],
       [(-2.0, -2.0), (-2.0, 12.0), (12.0, 12.0), (12.0, -2.0)],
       -5.0, 30.0)


def test_cuts_are_carved_as_a_check_and_the_open_ground_ships(tmp_path, monkeypatch):
    """G.5: the carve is a check. Its volumes go into the provenance; the
    ground shipped is the open surface it was given, each cut voiding it."""
    from bimforge.terrain.solid import CARVED, Carve
    seen = {}

    def fake_carve(verts, tris, cuts, log=print):
        seen["cuts"], seen["verts"] = cuts, verts
        return Carve(CARVED, 100.0, 100.0, [(0, 0, 0)], [(0, 0, 0)])

    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid())
    monkeypatch.setattr(A, "carve", fake_carve)
    m = _model()
    el = A.attach_terrain(m, (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          vshift_m=0.5, cuts=(CUT,), log=lambda s: None)
    assert list(seen["cuts"]) == [CUT]
    prov = el.geometry["provenance"]
    assert prov["Carved"] is False
    assert prov["CarveStatus"] == "carved"
    assert prov["CarveRemovedVolume"] == prov["CarveCutsVolume"] == 100.0
    assert el.geometry["verts"] == seen["verts"]       # not the carved solid
    assert "carved" not in el.name
    assert el.body == "surface"


def test_a_carve_that_does_not_finish_says_why(tmp_path, monkeypatch):
    from bimforge.terrain.solid import TIMED_OUT, Carve
    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid())
    monkeypatch.setattr(A, "carve", lambda *a, **k: Carve(TIMED_OUT,
                                                          reason="over 600 s"))
    el = A.attach_terrain(_model(), (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          vshift_m=0.5, cuts=(CUT,), log=lambda s: None)
    prov = el.geometry["provenance"]
    assert prov["CarveStatus"] == "timed out"
    assert prov["CarveReason"] == "over 600 s"
    assert "CarveRemovedVolume" not in prov


def test_an_uncarved_terrain_is_declared_a_surface(tmp_path, monkeypatch):
    # an open sheet of ground: the solid-body check must not read its rim as
    # open edges of a broken solid
    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid())
    el = A.attach_terrain(_model(), (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          vshift_m=0.5, log=lambda s: None)
    assert el.body == "surface"


# --------------------------------------------------------------------- LPC

def test_attach_lpc_builds_wgs_bbox_and_names_lidar(tmp_path, monkeypatch):
    pytest.importorskip("pyproj")
    seen = {}

    def fake_lpc(bbox_m, spacing_m, crs_epsg, wgs_bbox, cache_stem,
                 refresh=False, log=print):
        seen.update(bbox=bbox_m, crs=crs_epsg, wgs=wgs_bbox,
                    stem=str(cache_stem))
        return _grid(crs_epsg=crs_epsg,
                     info={"project": "CA_P", "tiles": 1,
                           "publication": "2020-01-01"})

    monkeypatch.setattr(A, "fetch_3dep_lpc", fake_lpc)
    monkeypatch.setattr(A, "fetch_3dep_dem", _never)
    m = _model()
    # crs_epsg=4326 makes the pyproj transform an identity, so the WGS
    # discovery bbox is checkable exactly.
    el = A.attach_terrain(m, (-120.0, 38.0, -119.99, 38.01), crs_epsg=4326,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          source="lpc", vshift_m=0.5, log=lambda s: None)
    lo1, la1, lo2, la2 = [float(x) for x in seen["wgs"].split(",")]
    assert (lo1, la1) == pytest.approx((-120.0, 38.0))
    assert (lo2, la2) == pytest.approx((-119.99, 38.01))
    assert seen["crs"] == 4326
    assert "lidar" in el.name
    prov = el.geometry["provenance"]
    assert prov["Source"].startswith("USGS 3DEP Lidar")
    assert prov["SourceProject"] == "CA_P"
    # the grid's crs_epsg reaches provenance through the info dict
    assert prov["SourceCRS"] == "EPSG:4326 / EPSG:5703"


def test_attach_passes_plan_scale_to_the_mesh(tmp_path, monkeypatch):
    # a feet CRS: plan coordinates kept as they are, z metres -> ft
    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid(2226))
    m = _model()
    el = A.attach_terrain(m, (0.0, 0.0, 4.0, 4.0), crs_epsg=2226,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          spacing_m=1.0, vshift_m=0.0, plan_scale=1.0,
                          log=lambda *_: None)
    assert el.geometry["verts"][0] == pytest.approx((3.5, 0.5, 10.0 * FT))


@pytest.mark.parametrize("epsg, unit", [(2226, "ftUS"), (26942, "m")])
def test_the_log_gives_the_spacing_in_the_crs_unit(tmp_path, monkeypatch, epsg, unit):
    monkeypatch.setattr(A, "fetch_3dep_dem", lambda *a, **k: _grid(crs_epsg=epsg))
    logs = []
    el = A.attach_terrain(_model(), (0.0, 0.0, 4.0, 4.0), crs_epsg=epsg,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          spacing_m=3.0, vshift_m=0.0, log=logs.append)
    assert el.geometry["provenance"]["MeshSpacingUnit"] == unit
    assert any(f"@ 3 {unit}," in line for line in logs), logs


def test_a_supplied_grid_is_not_fetched_and_the_shift_source_is_kept(tmp_path,
                                                                     monkeypatch):
    monkeypatch.setattr(A, "fetch_3dep_dem", _never)
    monkeypatch.setattr(A, "fetch_3dep_lpc", _never)
    monkeypatch.setattr(A, "workunit_meta", _never)
    m = _model()
    el = A.attach_terrain(m, (0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                          cache_stem=str(tmp_path / "site"), unit_scale=FT,
                          spacing_m=1.0, vshift_m=0.0, vshift_source="NAVD88: none",
                          grid=_grid(), log=lambda *_: None)
    assert el.geometry["provenance"]["VerticalShiftSource"] == "NAVD88: none"


def test_fetch_grid_picks_the_dem_cache_path(tmp_path, monkeypatch):
    seen = {}

    def fake_dem(bbox_m, spacing_m, crs_epsg, cache_path, refresh=False, log=print):
        seen.update(cache=str(cache_path), refresh=refresh)
        return _grid()

    monkeypatch.setattr(A, "fetch_3dep_dem", fake_dem)
    g = A.fetch_grid((0.0, 0.0, 4.0, 4.0), crs_epsg=26942,
                     cache_stem=str(tmp_path / "site"), spacing_m=1.0,
                     refresh=True, log=lambda *_: None)
    assert g.z.shape == (4, 4)
    assert seen == {"cache": str(tmp_path / "site") + "-3DEP-DEM.tif",
                    "refresh": True}


def test_fetch_grid_lpc_hands_over_bbox_wgs_and_stem(tmp_path, monkeypatch):
    pytest.importorskip("pyproj")
    seen = {}

    def fake_lpc(bbox_m, spacing_m, crs_epsg, wgs_bbox, cache_stem,
                 refresh=False, log=print):
        seen.update(bbox=bbox_m, spacing=spacing_m, epsg=crs_epsg,
                    wgs=wgs_bbox, stem=cache_stem, refresh=refresh)
        return _grid(crs_epsg=crs_epsg)

    monkeypatch.setattr(A, "fetch_3dep_lpc", fake_lpc)
    monkeypatch.setattr(A, "fetch_3dep_dem", _never)
    bbox = (6594000.0, 1943000.0, 6594500.0, 1943400.0)
    A.fetch_grid(bbox, crs_epsg=2226, cache_stem=str(tmp_path / "site"),
                 spacing_m=2.5, source="lpc", log=lambda *_: None)
    assert seen["bbox"] == bbox and seen["spacing"] == 2.5
    assert seen["epsg"] == 2226 and seen["stem"] == str(tmp_path / "site")
    lon0, lat0, lon1, lat1 = [float(x) for x in seen["wgs"].split(",")]
    assert lon0 < lon1 and lat0 < lat1
    assert -125 < lon0 < -114 and 32 < lat0 < 42        # California


def test_is_terrain_and_to_model_frame():
    from bimforge.author.model import Element
    m = _model()
    el = A.add_terrain(m, "g", [(10.0, 20.0, 30.0)], [], {})
    assert A.is_terrain(el)
    assert not A.is_terrain(Element("w", ifc_class="IfcWall"))
    ctx = ProjectContext(name="t", epsg=26942, base_e=5.0, base_n=8.0,
                         base_h=1.0, guid_ns=uuid.UUID(int=11))
    A.to_model_frame(el, ctx)
    # (northing 10, easting 20, elevation 30) -> x = 20 - 5, y = 10 - 8, z = 29
    assert el.geometry["verts"] == [(15.0, 2.0, 29.0)]


def test_a_finished_grade_is_a_userdefined_ground_surface():
    """G.10: IFC 4.3 has no design-surface type, so the finished grade is an
    IfcGeographicElement USERDEFINED named by its ObjectType: a reference
    like the TERRAIN (no pay code, no quantities, an open surface), but not
    the TERRAIN, so no cut voids it."""
    m = _model()
    el = A.add_surface(m, "Finished grade", "finished",
                       [(0.0, 0.0, 1.0)], [], {"Source": "test"})
    assert m.elements == [el]
    assert (el.ifc_class, el.predefined_type, el.object_type) == (
        "IfcGeographicElement", "USERDEFINED", "FINISHEDGRADE")
    assert (el.classifications, el.quantities, el.body) == ([], {}, "surface")
    assert el.geometry["provenance"] == {"Source": "test"}
    assert A.is_ground_surface(el) and not A.is_terrain(el)
    # the bottom of a dig, the top of fill as placed and the top of
    # subgrade, by the agreed names
    assert [A.add_surface(m, r, r, [], [], {}).object_type
            for r in ("excavation", "backfill", "subgrade")] == [
        "EXCAVATIONGRADE", "BACKFILLGRADE", "SUBGRADE"]
    assert all(A.is_ground_surface(e) for e in m.elements)


def test_a_surface_names_a_role_it_knows():
    # the existing ground is the TERRAIN's
    with pytest.raises(ValueError, match="role 'existing'"):
        A.add_surface(_model(), "s", "existing", [], [], {})


@pytest.mark.parametrize("ifc_class, predefined, object_type, ground", [
    ("IfcGeographicElement", "TERRAIN", None, True),
    ("IfcGeographicElement", "USERDEFINED", "FINISHEDGRADE", True),
    ("IfcGeographicElement", "USERDEFINED", "EXCAVATIONGRADE", True),
    ("IfcGeographicElement", "USERDEFINED", "BACKFILLGRADE", True),
    ("IfcGeographicElement", "USERDEFINED", "SUBGRADE", True),
    # the names are exact: capitals, no space or underscore
    ("IfcGeographicElement", "USERDEFINED", "FinishedGrade", False),
    ("IfcGeographicElement", "USERDEFINED", "FINISHED_GRADE", False),
    ("IfcGeographicElement", "USERDEFINED", "FINISHED GRADE", False),
    ("IfcGeographicElement", "USERDEFINED", "SUB_GRADE", False),
    # any other kind (a tree), the name without USERDEFINED, not geographic
    ("IfcGeographicElement", "USERDEFINED", "TREE", False),
    ("IfcGeographicElement", "NOTDEFINED", "FINISHEDGRADE", False),
    ("IfcWall", "USERDEFINED", "FINISHEDGRADE", False),
])
def test_what_is_a_ground_surface(ifc_class, predefined, object_type, ground):
    from bimforge.author.model import Element
    assert A.is_ground_surface(Element(
        "e", ifc_class=ifc_class, predefined_type=predefined,
        object_type=object_type)) is ground
