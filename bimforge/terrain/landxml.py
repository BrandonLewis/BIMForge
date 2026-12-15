"""LandXML surfaces in (roadmap G.10e, with X.11 and W.10).

A designer's ground arrives as a LandXML 1.2 ``<Surface>``: a TIN of
``<Pnts>`` (``<P id="n">northing easting elevation</P>``, northing first)
and ``<Faces>`` (``<F>a b c</F>``, point ids; ``i="1"`` marks a face the
designer hid, a hole or the hull outside the boundary, which is left out).
:func:`read_surface` reads one by name; :func:`clip` keeps the faces that
touch a plan box, so a county-sized existing ground carries only the work's
neighbourhood into a model.

Coordinates stay in the file's own linear unit, which :func:`to_crs_scale`
reconciles with the project CRS: a foot file under a foot CRS (international
or US survey, either way round) is read as the CRS's own unit, since Civil 3D
writes drawing units and labels them loosely, and a 2 ppm rescale would move a
state-plane point several feet; a metre file under a foot CRS, or the
reverse, is scaled. Elevations follow the plan unit.

The file is parsed incrementally (``iterparse``), so a 100 MB ground does not
need a DOM. The standard library's expat resolves no external entities.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

#: metres per unit of each LandXML linear unit (LandXML 1.2 enumeration)
LINEAR_UNITS = {"meter": 1.0, "millimeter": 0.001, "centimeter": 0.01,
                "kilometer": 1000.0, "foot": 0.3048,
                "USSurveyFoot": 1200.0 / 3937.0, "inch": 0.0254, "mile": 1609.344}
_FEET = ("foot", "USSurveyFoot")


@dataclass
class LandXMLSurface:
    """One ``<Surface>``: ``points`` N x 3 (northing, easting, elevation) in
    the file's ``linear_unit``, ``faces`` M x 3 row indices into them."""

    name: str
    points: np.ndarray
    faces: np.ndarray
    linear_unit: str
    description: str = ""
    surf_type: str = ""
    source_file: str = ""
    application: str = ""
    hidden_faces: int = 0
    info: dict = field(default_factory=dict)

    def provenance(self) -> dict:
        """The TERRAIN / design-surface provenance a model carries."""
        out = {"Source": f"LandXML surface {self.name}",
               "SourceFile": self.source_file,
               "SourceSurface": self.name,
               "LinearUnit": self.linear_unit,
               "Points": int(len(self.points)),
               "Faces": int(len(self.faces))}
        if self.description:
            out["SourceSurfaceDescription"] = self.description
        if self.application:
            out["SourceApplication"] = self.application
        if self.hidden_faces:
            out["HiddenFacesDropped"] = int(self.hidden_faces)
        return out


def _tag(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def surface_names(path) -> list[str]:
    """The names of every ``<Surface>`` in the file, in file order."""
    names = []
    for ev, el in ET.iterparse(str(path), events=("start", "end")):
        tag = _tag(el)
        if ev == "start":
            if tag == "Surface":
                names.append(el.get("name") or "")
        elif tag in ("P", "F", "Surface"):
            el.clear()
    return names


def read_surface(path, surface: str | None = None) -> LandXMLSurface:
    """Read the ``<Surface>`` named ``surface`` (the only one when None).

    Raises ValueError when the name is not in the file, when the file holds
    several and none is named, when a face names a point that is not there,
    or when the surface has no visible faces."""
    path = Path(path)
    names = surface_names(path)
    if not names:
        raise ValueError(f"{path.name}: no <Surface> in the file")
    if surface is None:
        if len(names) > 1:
            raise ValueError(f"{path.name}: holds surfaces {names}; name one")
        surface = names[0]
    elif surface not in names:
        raise ValueError(f"{path.name}: no surface {surface!r}; it holds {names}")

    unit, app = "", ""
    inside = done = False
    desc, stype = "", ""
    ids: list[int] = []
    xyz: list[tuple] = []
    faces: list[tuple] = []
    hidden = 0
    for ev, el in ET.iterparse(str(path), events=("start", "end")):
        tag = _tag(el)
        if ev == "start":
            if tag in ("Imperial", "Metric") and not unit:
                unit = el.get("linearUnit") or ""
            elif tag == "Application" and not app:
                app = " ".join(x for x in (el.get("name"), el.get("version")) if x)
            elif tag == "Surface" and not done:
                inside = el.get("name") == surface
                if inside:
                    desc = el.get("desc") or ""
            elif tag == "Definition" and inside:
                stype = el.get("surfType") or ""
            continue
        if inside and tag == "P":
            n, e, z = (float(v) for v in el.text.split()[:3])
            ids.append(int(el.get("id")))
            xyz.append((n, e, z))
        elif inside and tag == "F":
            if el.get("i") == "1":
                hidden += 1
            else:
                faces.append(tuple(int(v) for v in el.text.split()[:3]))
        elif tag == "Surface" and inside:
            inside, done = False, True
        if tag in ("P", "F") or (tag == "Surface"):
            el.clear()

    if unit not in LINEAR_UNITS:
        raise ValueError(f"{path.name}: linear unit {unit!r} is not one of "
                         f"{sorted(LINEAR_UNITS)}")
    if not faces:
        raise ValueError(f"{path.name}: surface {surface!r} has no visible faces")
    pts = np.asarray(xyz, dtype=np.float64)
    id_arr = np.asarray(ids, dtype=np.int64)
    order = np.argsort(id_arr)
    sorted_ids = id_arr[order]
    if len(np.unique(sorted_ids)) != len(sorted_ids):
        raise ValueError(f"{path.name}: surface {surface!r} repeats a point id")
    fid = np.asarray(faces, dtype=np.int64)
    pos = np.searchsorted(sorted_ids, fid)
    pos = np.clip(pos, 0, len(sorted_ids) - 1)
    bad = np.nonzero((sorted_ids[pos] != fid).any(axis=1))[0]
    if len(bad):
        raise ValueError(f"{path.name}: surface {surface!r} face "
                         f"{fid[bad[0]].tolist()} names a point that is not there")
    tri = order[pos]
    used = np.unique(tri)
    remap = np.full(len(pts), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    return LandXMLSurface(
        name=surface, points=pts[used], faces=remap[tri], linear_unit=unit,
        description=desc, surf_type=stype, source_file=path.name,
        application=app, hidden_faces=hidden)


def clip(points, faces, bbox) -> tuple[np.ndarray, np.ndarray]:
    """The faces whose plan bounding box meets ``bbox`` = (e0, n0, e1, n1),
    with only the points they use, re-indexed. ``points`` are (northing,
    easting, elevation), so E is column 1 and N column 0."""
    pts = np.asarray(points, dtype=np.float64)
    fc = np.asarray(faces, dtype=np.int64)
    e0, n0, e1, n1 = bbox
    tri = pts[fc]
    lo, hi = tri.min(axis=1), tri.max(axis=1)
    keep = ((hi[:, 1] >= e0) & (lo[:, 1] <= e1)
            & (hi[:, 0] >= n0) & (lo[:, 0] <= n1))
    fc = fc[keep]
    if not len(fc):
        return pts[:0], fc
    used = np.unique(fc)
    remap = np.full(len(pts), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    return pts[used], remap[fc]


def to_crs_scale(linear_unit: str, crs_unit_m: float) -> float:
    """CRS units per file unit. A foot file under a foot CRS is read as the
    CRS's own foot (1.0), whichever foot each names; otherwise the file's
    metres per unit over the CRS's."""
    if linear_unit not in LINEAR_UNITS:
        raise ValueError(f"linear unit {linear_unit!r} is not one of "
                         f"{sorted(LINEAR_UNITS)}")
    crs_is_foot = abs(crs_unit_m - 0.3048) < 1e-5
    if linear_unit in _FEET and crs_is_foot:
        return 1.0
    return LINEAR_UNITS[linear_unit] / crs_unit_m
