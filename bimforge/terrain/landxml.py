"""LandXML 1.2 `<Surface>` TINs read as design grade surfaces (G.10e, #183).

A `<Surface>` whose `<Definition surfType="TIN">` holds `<Pnts><P id=..>`
and `<Faces><F>` is read as it is written, for `attach.add_surface` to write
as a FINISHEDGRADE (or another role the caller names). Only a labelled
surface is read: the caller names the surface and its role. A file whose
surfaces are not labelled is not classified here (the rest of G.10e); a
named surface missing from the file, or a file of several surfaces with none
named, is refused.

What the reader does with a Civil 3D file, each with a test
(bimforge/terrain/tests/test_landxml_surface.py):

* A face marked `i="1"` is invisible and is left out. Kept, it would bridge
  a gap the designer cut out of the surface.
* The surface's limit is the edge of its visible faces. A Boundary or a
  Breakline is not applied (a Civil 3D export has already marked the faces
  outside its boundary invisible).
* The elevation range comes from the points written. A Definition's
  `elevMin`/`elevMax` are not read: Civil 3D can write junk there (about
  -1.8e308).
* `<P>` text is "northing easting elevation".
* Coordinates are in the file's `<Units>`: Imperial `linearUnit`
  "USSurveyFoot" or "foot", or Metric "meter" (and the other lengths the
  schema names), elevations in `elevationUnit` where the file gives one.

No point is moved, welded or dropped, except a point that only invisible
faces use (or that no face uses): such a point is not part of the surface
and is not written. The points kept keep their file order, and the faces
theirs, so a TIN round-trips vertex for vertex and triangle for triangle.
"""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from bimforge.author.landxml import _child, _ns
from bimforge.author.project import INTL_FT_TO_M, US_SURVEY_FT_TO_M

#: LandXML 1.2 length unit -> metres. The feet are the project's own
#: constants, so a file in the project's foot is read at exactly 1.
LINEAR_UNITS = {
    "USSurveyFoot": US_SURVEY_FT_TO_M,
    "foot": INTL_FT_TO_M,
    "inch": 0.0254,
    "mile": 1609.344,
    "meter": 1.0,
    "millimeter": 0.001,
    "centimeter": 0.01,
    "kilometer": 1000.0,
}


class LandXMLSurfaceError(ValueError):
    """A surface that cannot be read as asked: not in the file, not named
    when the file has several, not a TIN, or malformed."""


@dataclass
class LandXMLSurface:
    """One `<Surface>` as written: `points` (northing, easting, elevation)
    in the file's units, the points the visible faces use, in file order;
    `faces` index triples into `points`, the visible faces in file order.
    `to_m` and `z_to_m` are the plan and elevation units in metres."""

    name: str
    points: list
    faces: list
    unit: str
    to_m: float
    z_to_m: float
    source: str = ""
    epsg: int | None = None
    vertical_datum: str | None = None
    invisible_faces: int = 0
    points_dropped: int = 0
    has_boundary: bool = False
    has_breaklines: bool = False
    description: str = ""

    @property
    def elevation_range(self) -> tuple:
        """(min, max) of the points' elevations, in the file's units: the
        points, never the Definition's elevMin/elevMax."""
        zs = [p[2] for p in self.points]
        return min(zs), max(zs)

    def model_points(self, ft_to_m: float) -> list:
        """The points in the project's feet (`ProjectContext.ft_to_m`),
        still (northing, easting, elevation). When the file's unit is the
        project's foot the factor is exactly 1 and the numbers are the
        file's own."""
        if self.to_m == ft_to_m and self.z_to_m == ft_to_m:
            return [tuple(p) for p in self.points]
        k, kz = self.to_m / ft_to_m, self.z_to_m / ft_to_m
        return [(n * k, e * k, z * kz) for n, e, z in self.points]


def _units(root, where: str) -> tuple:
    """(unit name, plan metres, elevation metres) from <Units>."""
    units = _child(root, "Units")
    sys_el = None
    if units is not None:
        # an Element with no children is falsy: test against None
        for tag in ("Imperial", "Metric"):
            if sys_el is None:
                sys_el = _child(units, tag)
    if sys_el is None or not sys_el.get("linearUnit"):
        raise LandXMLSurfaceError(
            f"{where}: no <Units> linearUnit; the surface's coordinates "
            f"cannot be placed without one")
    unit = sys_el.get("linearUnit")
    zunit = sys_el.get("elevationUnit") or unit
    for u in (unit, zunit):
        if u not in LINEAR_UNITS:
            raise LandXMLSurfaceError(
                f"{where}: unit {u!r} is not one of {sorted(LINEAR_UNITS)}")
    return unit, LINEAR_UNITS[unit], LINEAR_UNITS[zunit]


def _coordinate_system(root) -> tuple:
    """(EPSG code or None, vertical datum or None) from <CoordinateSystem>."""
    cs = _child(root, "CoordinateSystem")
    if cs is None:
        return None, None
    code = cs.get("epsgCode")
    try:
        epsg = int(code) if code else None
    except ValueError:
        epsg = None
    return epsg, cs.get("verticalDatum") or None


def _surfaces(root) -> list:
    return [s for el in root if _ns(el.tag) == "Surfaces"
            for s in el if _ns(s.tag) == "Surface"]


def _root(path):
    try:
        return ET.parse(path).getroot()
    except ET.ParseError as e:
        raise LandXMLSurfaceError(f"{Path(path).name}: not XML: {e}") from e


def surface_names(path) -> list:
    """The names of the file's `<Surface>` elements, in file order."""
    return [s.get("name", "") for s in _surfaces(_root(path))]


def _pick(surfaces, name, where):
    names = [s.get("name", "") for s in surfaces]
    if not surfaces:
        raise LandXMLSurfaceError(f"{where}: the file has no <Surface>")
    if name is None:
        if len(surfaces) > 1:
            raise LandXMLSurfaceError(
                f"{where}: the file has {len(surfaces)} surfaces {names}; "
                f"name the one to read (a file whose surfaces are not "
                f"labelled is not classified)")
        return surfaces[0]
    hits = [s for s in surfaces if s.get("name", "") == name]
    if not hits:
        raise LandXMLSurfaceError(
            f"{where}: no surface named {name!r}; the file has {names}")
    if len(hits) > 1:
        raise LandXMLSurfaceError(
            f"{where}: {len(hits)} surfaces are named {name!r}")
    return hits[0]


def _xyz(p, where) -> tuple:
    vals = (p.text or "").split()
    try:
        n, e, z = (float(v) for v in vals[:3])
    except ValueError:
        vals = []
    if len(vals) < 3 or not all(math.isfinite(v) for v in (n, e, z)):
        raise LandXMLSurfaceError(
            f"{where}: point {p.get('id')!r} is not 'northing easting "
            f"elevation': {p.text!r}")
    return n, e, z


def read_surface(path, name: str | None = None) -> LandXMLSurface:
    """The `<Surface>` called `name` in LandXML file `path` (or its only
    surface when `name` is None), its visible faces and the points they use.
    Raises LandXMLSurfaceError when the surface is missing, not named among
    several, not a TIN, or malformed (a face naming a point that is not
    there, a point id written twice, a face of other than three points)."""
    path = Path(path)
    where = path.name
    root = _root(path)
    unit, to_m, z_to_m = _units(root, where)
    epsg, vdatum = _coordinate_system(root)
    surf = _pick(_surfaces(root), name, where)
    sname = surf.get("name", "")
    where = f"{path.name}: surface {sname!r}"
    defn = _child(surf, "Definition")
    if defn is None:
        raise LandXMLSurfaceError(f"{where}: has no <Definition>")
    stype = defn.get("surfType", "TIN")
    if stype.upper() != "TIN":
        raise LandXMLSurfaceError(
            f"{where}: surfType {stype!r} is not TIN")
    pnts, faces_el = _child(defn, "Pnts"), _child(defn, "Faces")
    if pnts is None or faces_el is None:
        raise LandXMLSurfaceError(f"{where}: needs <Pnts> and <Faces>")
    order, xyz = [], {}
    for p in pnts:
        if _ns(p.tag) != "P":
            continue
        pid = p.get("id")
        if pid is None:
            raise LandXMLSurfaceError(f"{where}: a <P> has no id")
        if pid in xyz:
            raise LandXMLSurfaceError(f"{where}: point id {pid!r} is "
                                      f"written twice")
        xyz[pid] = _xyz(p, where)
        order.append(pid)
    visible, invisible = [], 0
    for k, f in enumerate(x for x in faces_el if _ns(x.tag) == "F"):
        ids = (f.text or "").split()
        if len(ids) != 3:
            raise LandXMLSurfaceError(
                f"{where}: face {k} has {len(ids)} points, not 3")
        missing = [i for i in ids if i not in xyz]
        if missing:
            raise LandXMLSurfaceError(
                f"{where}: face {k} names point(s) {missing} not in <Pnts>")
        if f.get("i") == "1":
            invisible += 1
            continue
        visible.append(ids)
    if not visible:
        raise LandXMLSurfaceError(f"{where}: has no visible faces")
    used = {i for ids in visible for i in ids}
    kept = [pid for pid in order if pid in used]
    index = {pid: k for k, pid in enumerate(kept)}
    src = _child(surf, "SourceData")
    return LandXMLSurface(
        name=sname, points=[xyz[pid] for pid in kept],
        faces=[tuple(index[i] for i in ids) for ids in visible],
        unit=unit, to_m=to_m, z_to_m=z_to_m, source=path.name, epsg=epsg,
        vertical_datum=vdatum, invisible_faces=invisible,
        points_dropped=len(order) - len(kept),
        has_boundary=src is not None and _child(src, "Boundaries") is not None,
        has_breaklines=src is not None and _child(src, "Breaklines") is not None,
        description=surf.get("desc", ""))


def provenance(s: LandXMLSurface, role_type: str) -> dict:
    """The BIMForge_Terrain record a LandXML grade carries."""
    lo, hi = s.elevation_range
    out = {"Source": f"LandXML 1.2 {s.source}",
           "SourceSurface": s.name,
           "SourceUnit": s.unit,
           "SurfaceRole": role_type,
           "PointCount": len(s.points),
           "FaceCount": len(s.faces),
           "InvisibleFacesDropped": s.invisible_faces,
           "PointsDropped": s.points_dropped,
           "ElevationMin": lo, "ElevationMax": hi,
           "Limit": "the edge of the visible faces"}
    unread = [k for k, v in (("Boundaries", s.has_boundary),
                             ("Breaklines", s.has_breaklines)) if v]
    if unread:
        # read for the record only: the faces are the surface
        out["SourceDataNotApplied"] = ", ".join(unread)
    if s.epsg is not None:
        out["SourceCRS"] = f"EPSG:{s.epsg}"
    if s.vertical_datum:
        out["SourceVerticalDatum"] = s.vertical_datum
    return out


def add_landxml_surface(model, ctx, path, *, surface: str | None = None,
                        role: str = "finished", name: str | None = None,
                        faces: str = "triangles", log=print):
    """Read `surface` from LandXML file `path` and add it to `model` as a
    design grade of `role` (attach.SURFACE_ROLES; FINISHEDGRADE by default),
    named `name` or the surface's own name, in the model frame. The points
    are scaled from the file's unit to the project's foot (exactly 1 when
    they agree) and moved to the project base, nothing else. A file whose
    CoordinateSystem names another EPSG code than `project.epsg` is
    refused: a scale cannot move a surface between two CRSs. A file whose
    CoordinateSystem names another vertical datum than
    `project.vertical_datum` (compared without case, spaces, hyphens or
    underscores, so "NAVD 88" is NAVD88) is warned through `log` and kept:
    no shift is applied, and the names are too loose to refuse on."""
    from bimforge.terrain.attach import (SURFACE_ROLES, add_surface,
                                         to_model_frame)
    if role not in SURFACE_ROLES:
        raise ValueError(f"surface: role {role!r} is not one of "
                         f"{sorted(SURFACE_ROLES)}")
    s = read_surface(path, surface)
    if s.epsg is not None and ctx.epsg is not None and s.epsg != ctx.epsg:
        raise LandXMLSurfaceError(
            f"{s.source}: surface {s.name!r} is in EPSG:{s.epsg}, the "
            f"project in EPSG:{ctx.epsg}")
    from bimforge.terrain.spec import _datum
    project_datum = getattr(ctx, "vertical_datum", None)
    if (s.vertical_datum and project_datum
            and _datum(s.vertical_datum) != _datum(project_datum)):
        log(f"warning: {s.source}: surface {s.name!r} is in vertical datum "
            f"{s.vertical_datum!r}, the project in {project_datum!r}; it is "
            f"kept as written, with no shift")
    el = add_surface(model, name or s.name, role, s.model_points(ctx.ft_to_m),
                     list(s.faces), provenance(s, SURFACE_ROLES[role]),
                     faces=faces)
    # the file it was read from, as a reference to the whole file (#208);
    # BIMForge_Terrain.Source still names it, deprecated, for one release
    el.documents.append({"document": s.source, "location": s.source})
    to_model_frame(el, ctx)
    return el
