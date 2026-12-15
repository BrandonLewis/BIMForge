"""The spec's `terrain:` block (roadmap G.9): a model's one existing ground.

`terrain: {source, cache, margin_ft, spacing_m, vshift_m}` names the USGS
3DEP ground a model carries as its TERRAIN element, for any family;
`terrain: {source: landxml, file, surface, margin_ft, vshift_m}` names a
designer's LandXML TIN instead (G.10e), clipped to the model's footprint
grown by `margin_ft`, in the project's datum unless `vshift_m` says
otherwise. A top-level `surfaces:` list adds design grades beside it, each
`{role, source: landxml, file, surface, name, margin_ft}`. The
road corridor calculates against the same ground (`ground: {source:
terrain}`). 3DEP heights are NAVD88; the shift to the project's datum comes
from `vshift_m`, else from `project.vertical_datum` (`terrain_vshift`).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

#: the keys a `terrain:` block may hold
KEYS = ("source", "cache", "margin_ft", "spacing_m", "vshift_m", "file",
        "surface")
#: dem: the 3DEP 1 m DEM; lpc: the lidar point cloud's bare earth;
#: landxml: a designer's TIN (`file`, `surface`)
SOURCES = ("dem", "lpc", "landxml")
#: the keys one `surfaces:` entry may hold
SURFACE_KEYS = ("role", "source", "file", "surface", "name", "margin_ft",
                "vshift_m")


@dataclass
class TerrainSpec:
    """A parsed `terrain:` block. `cache` is the path stem every download
    hangs off; `spacing_m` is METRES (attach_over converts it to the
    CRS's unit for `attach_terrain`); `refresh` is set only by `est-bim
    terrain --refresh`, never by a spec."""

    cache: str
    source: str = "dem"
    margin_ft: float = 200.0
    spacing_m: float = 1.0
    vshift_m: float | None = None
    refresh: bool = False
    file: str | None = None
    surface: str | None = None


@dataclass
class SurfaceSpec:
    """One `surfaces:` entry: a design grade of `role` (attach.SURFACE_ROLES)
    read from a LandXML `surface`; clipped to the footprint grown by
    `margin_ft` when given, else whole."""

    role: str
    file: str
    surface: str | None = None
    name: str | None = None
    margin_ft: float | None = None
    vshift_m: float | None = None


def parse(block, base_dir, where: str = "terrain") -> TerrainSpec:
    """The `terrain:` mapping as a TerrainSpec; a relative `cache` resolves
    against `base_dir` (the spec's directory) unless that is None."""
    if not isinstance(block, dict):
        raise ValueError(  # noqa: TRY004 - a spec error, like the rest
            f"{where}: must be a mapping ({{source, cache, "
            f"margin_ft, spacing_m, vshift_m}})")
    unknown = sorted(set(block) - set(KEYS))
    if unknown:
        raise ValueError(f"{where}: unknown keys {unknown}; it takes "
                         f"{', '.join(KEYS)}")
    source = str(block.get("source", "dem")).lower()
    if source not in SOURCES:
        raise ValueError(f"{where}: source {block['source']!r} is not dem, "
                         f"lpc or landxml")
    if source == "landxml":
        if not block.get("file"):
            raise ValueError(f"{where}: source landxml needs `file`")
        for k in ("cache", "spacing_m"):
            if k in block:
                raise ValueError(f"{where}: `{k}` is for 3DEP; a landxml "
                                 f"ground is read whole from its file")
        vs = block.get("vshift_m")
        return TerrainSpec(cache="", source=source,
                           margin_ft=float(block.get("margin_ft", 200.0)),
                           vshift_m=None if vs is None else float(vs),
                           file=_resolve(block["file"], base_dir),
                           surface=(None if block.get("surface") is None
                                    else str(block["surface"])))
    for k in ("file", "surface"):
        if k in block:
            raise ValueError(f"{where}: `{k}` is for source landxml")
    if not block.get("cache"):
        raise ValueError(f"{where}: needs `cache`, the path stem its "
                         f"downloads are kept under")
    cache = Path(str(block["cache"]))
    if base_dir is not None and not cache.is_absolute():
        cache = Path(base_dir) / cache
    vs = block.get("vshift_m")
    return TerrainSpec(cache=str(cache), source=source,
                       margin_ft=float(block.get("margin_ft", 200.0)),
                       spacing_m=float(block.get("spacing_m", 1.0)),
                       vshift_m=None if vs is None else float(vs))


def _resolve(path, base_dir) -> str:
    p = Path(str(path))
    if base_dir is not None and not p.is_absolute():
        p = Path(base_dir) / p
    return str(p)


def parse_surfaces(block, base_dir, where: str = "surfaces") -> list:
    """The `surfaces:` list as SurfaceSpecs."""
    from bimforge.terrain.attach import SURFACE_ROLES
    if not isinstance(block, list):
        raise ValueError(f"{where}: must be a list of {{role, source, file, "  # noqa: TRY004
                         f"surface, name, margin_ft, vshift_m}}")
    out = []
    for i, b in enumerate(block):
        w = f"{where}[{i}]"
        if not isinstance(b, dict):
            raise ValueError(f"{w}: must be a mapping")  # noqa: TRY004
        unknown = sorted(set(b) - set(SURFACE_KEYS))
        if unknown:
            raise ValueError(f"{w}: unknown keys {unknown}; it takes "
                             f"{', '.join(SURFACE_KEYS)}")
        if str(b.get("source", "landxml")).lower() != "landxml":
            raise ValueError(f"{w}: source {b['source']!r}; a design surface "
                             f"is read from landxml")
        if b.get("role") not in SURFACE_ROLES:
            raise ValueError(f"{w}: role {b.get('role')!r} is not one of "
                             f"{sorted(SURFACE_ROLES)}")
        if not b.get("file"):
            raise ValueError(f"{w}: needs `file`")
        out.append(SurfaceSpec(
            role=b["role"], file=_resolve(b["file"], base_dir),
            surface=None if b.get("surface") is None else str(b["surface"]),
            name=None if b.get("name") is None else str(b["name"]),
            margin_ft=None if b.get("margin_ft") is None else float(b["margin_ft"]),
            vshift_m=None if b.get("vshift_m") is None else float(b["vshift_m"])))
    return out


def from_ground(gp: dict, where: str = "ground: source 3dep") -> TerrainSpec:
    """The road corridor's 0.1.132 `ground: {source: 3dep, cache,
    spacing_m, margin_ft, vshift_m}` as the `terrain:` block it now is (its
    cache path as written, as it was read then); `where` heads its errors."""
    return parse({k: gp[k] for k in ("cache", "spacing_m", "margin_ft",
                                     "vshift_m") if k in gp},
                 None, where)


def crs_per_ft(ctx) -> float:
    """CRS units per model foot: 1.0 for a ftUS CRS under a ftUS model."""
    from bimforge.bim.georef import crs_unit
    return ctx.ft_to_m / crs_unit(ctx.epsg)[1]


def base_lonlat(ctx) -> tuple:
    """(lon, lat) of the project base point."""
    from pyproj import Transformer
    c = crs_per_ft(ctx)
    t = Transformer.from_crs(ctx.epsg, 4326, always_xy=True)
    return t.transform(ctx.base_e * c, ctx.base_n * c)


def _datum(name) -> str:
    return re.sub(r"[\s_\-]", "", str(name or "")).upper()


def terrain_vshift(ctx, cache_stem, vshift_m=None, refresh=False,
                   log=print) -> tuple:
    """(shift_m, source): the NAVD88 -> project-datum shift 3DEP heights take,
    in metres (the mesh moves by -shift_m), and where it came from.
    `vshift_m` when given; NAVD88 none; NGVD29 from NOAA NCAT at the base
    point, cached beside the downloads (refresh=True asks again); anything
    else fails."""
    if vshift_m is not None:
        return float(vshift_m), "spec vshift_m"
    d = _datum(ctx.vertical_datum)
    if d == "NAVD88":
        return 0.0, "NAVD88: none"
    if d == "NGVD29":
        from bimforge.terrain import datum
        path = Path(str(cache_stem) + "-3DEP-vshift.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        lon, lat = base_lonlat(ctx)
        try:
            shift = datum.ncat_vertshift(lat, lon, path, refresh=refresh,
                                         log=log)
        except RuntimeError as e:
            raise ValueError(f"terrain: the NGVD29 shift comes from NOAA NCAT, "
                             f"which did not answer ({e}); give "
                             f"terrain.vshift_m") from None
        source = json.loads(path.read_text()).get("source",
                                                  "NOAA NCAT VERTCON 3.0")
        return float(shift), source
    raise ValueError(f"terrain: 3DEP heights are NAVD88; "
                     f"project.vertical_datum {ctx.vertical_datum!r} has no "
                     f"rule; give terrain.vshift_m")


def model_footprint(model, ctx) -> tuple:
    """(e_min, n_min, e_max, n_max), survey feet: the plan extent of every
    element's placed geometry, leaving out the ground itself."""
    from bimforge.author.emit_ifc import body_dicts
    from bimforge.author.extent import plan_extent
    from bimforge.terrain.attach import is_terrain
    xs, ys = [], []
    for el in model.elements:
        if is_terrain(el):
            continue
        th = math.radians(el.bearing_deg or 0.0)
        c, s = math.cos(th), math.sin(th)
        for dicts in body_dicts(el):
            for d in dicts:
                k = 1.0 if d.get("units", "ft") == "ft" else 1.0 / 12.0
                ext = plan_extent(d)
                if ext is None:
                    continue
                # the extent's corners, turned by the element's bearing
                for x, y in ((ext[0], ext[1]), (ext[2], ext[1]),
                             (ext[2], ext[3]), (ext[0], ext[3])):
                    x, y = x * k, y * k
                    xs.append(x * c - y * s + el.x_ft)
                    ys.append(x * s + y * c + el.y_ft)
    if not xs:
        raise ValueError("terrain: the model has no geometry to put the "
                         "ground around")
    return (min(xs) + ctx.base_e, min(ys) + ctx.base_n,
            max(xs) + ctx.base_e, max(ys) + ctx.base_n)


def attach_over(model, ctx, ts: TerrainSpec, bbox_ft, *, log=print) -> tuple:
    """Fetch `ts`'s ground over `bbox_ft` ((e0, n0, e1, n1), survey feet)
    grown by its margin (at least two cells, so a point at the edge has
    pixel centres around it), and add it to `model` as the TERRAIN element
    in the model frame. Returns (element, grid, shift_m): the corridor
    measures against the grid."""
    from bimforge.bim.georef import crs_unit
    from bimforge.terrain.attach import attach_terrain, fetch_grid, to_model_frame
    if ctx is None or ctx.epsg is None:
        raise ValueError("terrain: needs project.epsg")
    if ts.source == "landxml":
        return _attach_landxml(model, ctx, ts, bbox_ft, log=log)
    c = crs_per_ft(ctx)
    spacing = ts.spacing_m / crs_unit(ctx.epsg)[1]       # in CRS units
    margin = max(ts.margin_ft, 2.0 * ts.spacing_m / ctx.ft_to_m)
    e0, n0, e1, n1 = bbox_ft
    bbox = ((e0 - margin) * c, (n0 - margin) * c,
            (e1 + margin) * c, (n1 + margin) * c)
    Path(ts.cache).parent.mkdir(parents=True, exist_ok=True)
    shift, source = terrain_vshift(ctx, ts.cache, ts.vshift_m,
                                   refresh=ts.refresh, log=log)
    grid = fetch_grid(bbox, crs_epsg=ctx.epsg, cache_stem=ts.cache,
                      spacing_m=spacing, source=ts.source,
                      refresh=ts.refresh, log=log)
    el = attach_terrain(model, bbox, crs_epsg=ctx.epsg, cache_stem=ts.cache,
                        unit_scale=1.0 / ctx.ft_to_m, plan_scale=1.0 / c,
                        spacing_m=spacing, source=ts.source, vshift_m=shift,
                        vshift_source=source, lonlat=base_lonlat(ctx),
                        grid=grid, refresh=ts.refresh, log=log)
    to_model_frame(el, ctx)
    return el, grid, shift


def _read_tin(ctx, file, surface, bbox_ft, margin_ft, vshift_m, where, log):
    """A LandXML surface as ((n, e, z) survey-feet verts, tris, provenance,
    points array), clipped to `bbox_ft` grown by `margin_ft` (no clip when
    either is None)."""
    from bimforge.bim.georef import crs_unit
    from bimforge.terrain import landxml as LX
    s = LX.read_surface(file, surface)
    k = LX.to_crs_scale(s.linear_unit, crs_unit(ctx.epsg)[1])   # CRS / file
    c = crs_per_ft(ctx)                                          # CRS / ft
    pts = s.points * (k / c)                     # survey feet, z in feet too
    faces = s.faces
    if bbox_ft is not None and margin_ft is not None:
        e0, n0, e1, n1 = bbox_ft
        m = float(margin_ft)
        pts, faces = LX.clip(pts, faces, (e0 - m, n0 - m, e1 + m, n1 + m))
        if not len(faces):
            raise ValueError(f"{where}: surface {s.name!r} in {s.source_file} "
                             f"does not reach the model's footprint "
                             f"(E {e0:,.0f} to {e1:,.0f}, N {n0:,.0f} to "
                             f"{n1:,.0f}, +{m:g} ft)")
    shift_m = float(vshift_m or 0.0)
    if shift_m:
        pts = pts.copy()
        pts[:, 2] -= shift_m / ctx.ft_to_m
    prov = s.provenance()
    prov.update({"Points": int(len(pts)), "Faces": int(len(faces)),
                 "AppliedVerticalShift": shift_m,
                 "VerticalShiftSource": ("spec vshift_m" if shift_m else
                                         "designer surface: project datum"),
                 "Clipped": bbox_ft is not None and margin_ft is not None})
    if prov["Clipped"]:
        prov["ClipMarginFt"] = float(margin_ft)
    log(f"{where}: {s.name} from {s.source_file}: {len(pts):,} points, "
        f"{len(faces):,} faces ({s.linear_unit}, x{k / c:.9g} to survey ft)")
    verts = [tuple(p) for p in pts.tolist()]
    return verts, faces.tolist(), prov, pts


def _attach_landxml(model, ctx, ts: TerrainSpec, bbox_ft, *, log=print):
    """The terrain block's LandXML TIN as the TERRAIN element. Returns
    (element, TinGround, shift_m): the corridor measures on the TIN."""
    from bimforge.author.corridor.ground import TinGround
    from bimforge.terrain.attach import add_terrain, to_model_frame
    verts, tris, prov, pts = _read_tin(ctx, ts.file, ts.surface, bbox_ft,
                                       ts.margin_ft, ts.vshift_m, "terrain",
                                       log)
    el = add_terrain(model, f"Existing ground - {prov['SourceSurface']}",
                     verts, tris, prov)
    to_model_frame(el, ctx)
    return el, TinGround(pts, tris), float(ts.vshift_m or 0.0)


def add_spec_surfaces(model, ctx, surfaces, *, log=print) -> list:
    """The spec's `surfaces:` design grades, each clipped to the model's
    footprint grown by its `margin_ft` (whole when it gives none). Returns
    the elements added."""
    from bimforge.terrain.attach import (SURFACE_ROLES, add_surface,
                                         to_model_frame)
    if not surfaces:
        return []
    if ctx is None or ctx.epsg is None:
        raise ValueError("surfaces: needs project.epsg")
    bbox = None
    if any(s.margin_ft is not None for s in surfaces):
        bbox = model_footprint(model, ctx)
    out = []
    for i, s in enumerate(surfaces):
        verts, tris, prov, _pts = _read_tin(
            ctx, s.file, s.surface, bbox if s.margin_ft is not None else None,
            s.margin_ft, s.vshift_m, f"surfaces[{i}]", log)
        name = s.name or f"{SURFACE_ROLES[s.role].title()} - {prov['SourceSurface']}"
        el = add_surface(model, name, s.role, verts, tris, prov)
        to_model_frame(el, ctx)
        out.append(el)
    return out


def add_spec_terrain(model, ctx, ts: TerrainSpec, *, log=print):
    """The spec's ground over the model's footprint, unless the model already
    has a TERRAIN (a family that calculates against it added it while it
    built). Returns the TERRAIN added, or the first already there; a model
    may hold several (G.10i), and none is merged into another."""
    from bimforge.terrain.attach import is_terrain
    for el in model.elements:
        if is_terrain(el):
            return el
    return attach_over(model, ctx, ts, model_footprint(model, ctx), log=log)[0]


def report_lines(el, ctx, ts: TerrainSpec) -> list:
    """What `est-bim terrain` prints for one TERRAIN element."""
    from bimforge.terrain.provenance import spacing_unit
    v = el.geometry["verts"]
    c = crs_per_ft(ctx)
    x0, x1 = min(p[0] for p in v), max(p[0] for p in v)
    y0, y1 = min(p[1] for p in v), max(p[1] for p in v)
    unit = spacing_unit(ctx.epsg) or "CRS units"
    p = el.geometry.get("provenance") or {}
    if ts.source == "landxml":
        return [el.name,
                (f"  footprint: E {(x0 + ctx.base_e) * c:,.1f} to "
                 f"{(x1 + ctx.base_e) * c:,.1f}, N {(y0 + ctx.base_n) * c:,.1f} "
                 f"to {(y1 + ctx.base_n) * c:,.1f} {unit} "
                 f"({x1 - x0:,.0f} x {y1 - y0:,.0f} ft)"),
                f"  TIN: {p.get('Points', len(v)):,} points, "
                f"{p.get('Faces', 0):,} faces",
                f"  source: {p.get('Source', '')} ({p.get('SourceFile', '')})",
                f"  shift {-float(p.get('AppliedVerticalShift', 0.0)):.3f} m "
                f"({p.get('VerticalShiftSource', '')})"]
    lines = [
        el.name,
        (f"  footprint: E {(x0 + ctx.base_e) * c:,.1f} to "
         f"{(x1 + ctx.base_e) * c:,.1f}, N {(y0 + ctx.base_n) * c:,.1f} to "
         f"{(y1 + ctx.base_n) * c:,.1f} {unit} "
         f"({x1 - x0:,.0f} x {y1 - y0:,.0f} ft)"),
        (f"  cells: {len(v):,} points at "
         f"{p.get('MeshSpacing', ts.spacing_m):g} "
         f"{p.get('MeshSpacingUnit', unit)}"),
        f"  source: {p.get('Source', '')}",
    ]
    if p.get("SourceProject"):
        lines.append(f"  project: {p['SourceProject']}")
    if p.get("AcquisitionStart") or p.get("AcquisitionEnd"):
        lines.append(f"  acquired: {p.get('AcquisitionStart', '')} to "
                     f"{p.get('AcquisitionEnd', '')}")
    if p.get("QualityLevel"):
        lines.append(f"  quality level: {p['QualityLevel']}")
    lines.append(f"  shift {-float(p.get('AppliedVerticalShift', 0.0)):.3f} m "
                 f"({p.get('VerticalShiftSource', '')})")
    stem = Path(ts.cache)
    for f in sorted(stem.parent.glob(stem.name + "-3DEP-*")):
        lines.append(f"  cache: {f}")
    return lines
