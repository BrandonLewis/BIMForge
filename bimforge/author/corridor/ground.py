"""The ground a road corridor is measured against (roadmap P.6).

`terrain`: the spec's top-level `terrain:` block (G.9), the USGS 3DEP
ground fetched over the corridor's footprint, cached under its path stem as
bimforge.terrain caches it (rebuilds are offline), and added as the model's
TERRAIN element. `plane`: a plane through the alignment's point of
beginning, for tests and the shipped example, so CI never touches the
network; with a `terrain:` block the corridor still measures against the
plane, and the TERRAIN element is the fetched ground. `3dep` (0.1.132) is
read as a `terrain:` block of its own `cache`, `spacing_m`, `margin_ft` and
`vshift_m`. A ground answers `z(northing, easting)` in the project's
vertical datum, feet. `TinGround`: a triangulated surface (a LandXML TIN,
stored as .npz), read exactly on its triangles.
"""
from __future__ import annotations

import math

import numpy as np


class PlaneGround:
    """z = elevation + slope_n (n - n0) + slope_e (e - e0)."""

    #: a plane has no cells: one ground reading per subgrade segment is exact
    spacing_ft = None

    def __init__(self, elevation: float, n0: float = 0.0, e0: float = 0.0,
                 slope_n: float = 0.0, slope_e: float = 0.0) -> None:
        self.elevation, self.n0, self.e0 = float(elevation), float(n0), float(e0)
        self.slope_n, self.slope_e = float(slope_n), float(slope_e)

    def z(self, n: float, e: float) -> float:
        return (self.elevation + self.slope_n * (n - self.n0)
                + self.slope_e * (e - self.e0))


class GridGround:
    """A bimforge.terrain TerrainGrid (plan in CRS units, z in NAVD88
    metres), read in feet in the project datum. `crs_per_ft` is CRS units
    per model foot: 1.0 for a ftUS CRS under a ftUS model, `ft_to_m` (the
    default) for a metric CRS. Where the grid has no ground (outside its
    pixel centres, or a nodata pixel) `z` raises, naming the point: the
    corridor is never measured against invented ground."""

    def __init__(self, grid, ft_to_m: float, vshift_m: float = 0.0,
                 crs_per_ft: float | None = None) -> None:
        self.grid, self.ft_to_m, self.vshift_m = grid, float(ft_to_m), float(vshift_m)
        self.crs_per_ft = self.ft_to_m if crs_per_ft is None else float(crs_per_ft)

    def z(self, n: float, e: float) -> float:
        from bimforge.terrain.diff import sample_grid
        zm = float(sample_grid(self.grid.z, self.grid.bbox_m,
                               e * self.crs_per_ft, n * self.crs_per_ft)[0])
        if math.isnan(zm):
            raise ValueError(f"ground: no ground at N {n:.1f} E {e:.1f}: the "
                             f"DEM does not cover it")
        return (zm - self.vshift_m) / self.ft_to_m

    @property
    def spacing_ft(self) -> float:
        """The grid's cell size, model feet."""
        return self.grid.spacing_m / self.crs_per_ft


class _Bins:
    """Faces binned by their plan bounding boxes into a uniform grid of
    `cell`-sized squares from `origin` (CSR: `flat[start[c]:start[c+1]]` are
    the faces touching cell c, in ascending face order)."""

    def __init__(self, lo, hi, faces, origin, ncell, cell) -> None:
        self.origin, self.ncell, self.cell = origin, ncell, cell
        i0, i1 = self._index(lo, hi)
        w = i1 - i0 + 1
        per = w[:, 0] * w[:, 1]
        total = int(per.sum())
        # int32 indices wherever they fit: halves the build's peak memory
        dt = np.int32 if max(total, int(ncell.prod()), len(per)) < 2**31 else np.int64
        i0, w, per = i0.astype(dt), w.astype(dt), per.astype(dt)
        pos = np.repeat(np.arange(len(per), dtype=dt), per)
        k = np.arange(total, dtype=dt) - np.repeat(np.cumsum(per, dtype=dt) - per, per)
        wp = w[pos, 0]
        cid = (i0[pos, 0] + k % wp) * dt(ncell[1]) + i0[pos, 1] + k // wp
        del k, wp
        order = np.argsort(cid, kind="stable")  # faces stay in face order
        self.flat = np.asarray(faces).astype(dt)[pos[order]]
        del pos
        counts = np.bincount(cid, minlength=int(ncell.prod()))
        del cid, order
        self.max_per_cell = int(counts.max()) if len(counts) else 0
        self.start = np.concatenate([[0], np.cumsum(counts)]).astype(dt)

    def _index(self, lo, hi):
        top = self.ncell - 1
        i0 = np.clip(np.floor((lo - self.origin) / self.cell).astype(np.int64), 0, top)
        i1 = np.clip(np.floor((hi - self.origin) / self.cell).astype(np.int64), 0, top)
        return i0, i1

    @staticmethod
    def cells_spanned(lo, hi, origin, cell):
        w = (np.floor((hi - origin) / cell) - np.floor((lo - origin) / cell) + 1)
        return w[:, 0] * w[:, 1]

    def ranges(self, n, e):
        """(points with a cell, their first CSR position, their count)."""
        with np.errstate(invalid="ignore"):
            ix = np.floor((n - self.origin[0]) / self.cell)
            iy = np.floor((e - self.origin[1]) / self.cell)
        ok = (ix >= 0) & (ix < self.ncell[0]) & (iy >= 0) & (iy < self.ncell[1])
        idx = np.nonzero(ok)[0]
        cid = ix[idx].astype(np.int64) * self.ncell[1] + iy[idx].astype(np.int64)
        lo = self.start[cid]
        return idx, lo, self.start[cid + 1] - lo


class TinGround:
    """A triangulated ground: `points` N x 3 (northing, easting, elevation)
    and `faces` M x 3 row indices into it. `z` interpolates exactly on the
    triangle containing the point; where no triangle does (outside the TIN,
    or a hole) it raises, as GridGround does. Where triangles overlap, the
    first in face order wins. Zero-area faces are dropped. Plan lookup is a
    uniform grid of faces (CSR), numpy only, sized from the ordinary faces;
    faces too big for it (the hull triangles of a TIN without a boundary)
    go in a second, coarser grid of their own."""

    _TOL = -1e-9  # barycentric slack so edges and vertices count as inside

    #: a face whose bounding box spans more cells than this (a hull triangle)
    #: goes in the coarse overflow grid, so bin memory stays linear
    _MAX_CELLS_PER_FACE = 64

    #: most cells in the fine grid (a long corridor TIN is mostly empty
    #: cells, so this is a total, not a side); most cells on a side of the
    #: overflow grid, and most entries it holds
    _MAX_CELLS = 8_000_000
    _MAX_OVERFLOW_SIDE = 2000
    _MAX_OVERFLOW_ENTRIES = 4_000_000

    #: candidate (point, face) pairs tested at once in z_many
    _PAIR_CHUNK = 1 << 20

    def __init__(self, points, faces) -> None:
        pts = np.asarray(points, dtype=np.float64)
        fc = np.asarray(faces, dtype=np.int64)
        if pts.ndim != 2 or pts.shape[1] != 3:
            raise ValueError(f"ground: TIN points must be N x 3, got shape {pts.shape}")
        if fc.ndim != 2 or fc.shape[1] != 3:
            raise ValueError(f"ground: TIN faces must be M x 3, got shape {fc.shape}")
        bad = np.nonzero(((fc < 0) | (fc >= len(pts))).any(axis=1))[0]
        if len(bad):
            raise ValueError(f"ground: TIN face {int(bad[0])} {fc[bad[0]].tolist()} "
                             f"indexes outside the {len(pts)} points")
        tri = pts[fc]  # M x 3 x 3
        edges = np.linalg.norm(tri[:, [1, 2, 0], :2] - tri[:, :, :2], axis=2)
        med = float(np.median(edges)) if len(fc) else 0.0
        v1 = tri[:, 1, :2] - tri[:, 0, :2]
        v2 = tri[:, 2, :2] - tri[:, 0, :2]
        det = v1[:, 0] * v2[:, 1] - v2[:, 0] * v1[:, 1]
        keep = np.abs(det) / 2.0 >= 1e-12 * med * med
        if not keep.any():
            raise ValueError("ground: the TIN has no faces with area")
        tri, edges, det = tri[keep], edges[keep], det[keep]
        self.face_count = int(len(tri))
        self.spacing_ft = float(np.median(edges))
        self._p0 = tri[:, 0, :]
        self._v1 = tri[:, 1, :] - tri[:, 0, :]
        self._v2 = tri[:, 2, :] - tri[:, 0, :]
        self._det = det
        self._bin(tri[:, :, :2])

    def _bin(self, xy) -> None:
        lo, hi = xy.min(axis=1), xy.max(axis=1)  # per-face bbox, M x 2
        ext = (hi - lo).max(axis=1)
        # the fine grid: cell twice the median face, over the faces that fit
        # it (a hull face's span must not coarsen the cell for the rest)
        cell = max(2.0 * float(np.median(ext)), 1e-9)
        fits = _Bins.cells_spanned(lo, hi, lo.min(axis=0), cell) <= self._MAX_CELLS_PER_FACE
        origin = lo[fits].min(axis=0)
        span = hi[fits].max(axis=0) - origin
        cell = max(cell, math.sqrt(float(span[0] * span[1]) / self._MAX_CELLS),
                   float(span.max()) / self._MAX_CELLS ** 0.5 / 4.0)
        fits &= _Bins.cells_spanned(lo, hi, origin, cell) <= self._MAX_CELLS_PER_FACE
        binned = np.nonzero(fits)[0]
        self._cell = cell
        self._grid = _Bins(lo[binned], hi[binned], binned, origin,
                           np.floor(span / cell).astype(np.int64) + 1, cell)
        self.bin_entries = int(len(self._grid.flat))
        self._max_per_cell = self._grid.max_per_cell
        # the overflow grid: cell the median overflow face, grown until the
        # entries fit the budget
        self._overflow = np.nonzero(~fits)[0]  # ascending face order
        self._ogrid = None
        if len(self._overflow):
            olo, ohi = lo[self._overflow], hi[self._overflow]
            oorigin = olo.min(axis=0)
            ospan = ohi.max(axis=0) - oorigin
            ocell = max(float(np.median(ext[self._overflow])),
                        float(ospan.max()) / self._MAX_OVERFLOW_SIDE, 1e-9)
            while (_Bins.cells_spanned(olo, ohi, oorigin, ocell).sum()
                   > self._MAX_OVERFLOW_ENTRIES):
                ocell *= 2.0
            self._ogrid = _Bins(olo, ohi, self._overflow, oorigin,
                                np.floor(ospan / ocell).astype(np.int64) + 1, ocell)

    def _contains(self, f, n, e):
        """Barycentric (u, v) of the points in faces f, and whether inside."""
        dn, de = n - self._p0[f, 0], e - self._p0[f, 1]
        a, b, det = self._v1[f], self._v2[f], self._det[f]
        u = (dn * b[:, 1] - b[:, 0] * de) / det
        v = (a[:, 0] * de - dn * a[:, 1]) / det
        return u, v, (u >= self._TOL) & (v >= self._TOL) & (1.0 - u - v >= self._TOL)

    def _first_hits(self, bins, n, e, sel, win) -> None:
        """Lower win[sel] to the lowest face of `bins` containing each point:
        every candidate (point, face) pair of a chunk is tested at once."""
        idx, lo, cnt = bins.ranges(n[sel], e[sel])
        idx = sel[idx]
        if not len(idx):
            return
        ends = np.cumsum(cnt)
        cuts = np.searchsorted(ends, np.arange(self._PAIR_CHUNK, int(ends[-1]),
                                               self._PAIR_CHUNK), side="right")
        for a, b in zip(np.concatenate([[0], cuts]), np.concatenate([cuts, [len(idx)]])):
            if a == b:
                continue
            c = cnt[a:b]
            pt = np.repeat(idx[a:b], c)
            k = np.arange(len(pt)) - np.repeat(np.cumsum(c) - c, c)
            f = bins.flat[np.repeat(lo[a:b], c) + k]
            hit = self._contains(f, n[pt], e[pt])[2]
            pt, f = pt[hit], f[hit]
            # pairs run point by point, faces ascending: the first is lowest
            p, first = np.unique(pt, return_index=True)
            f = f[first]
            cur = win[p]
            win[p] = np.where((cur < 0) | (f < cur), f, cur)

    def z_many(self, n, e) -> np.ndarray:
        """Elevations at the points, NaN where the TIN has no ground. Where
        faces overlap, the lowest-numbered face containing the point wins."""
        n = np.asarray(n, dtype=np.float64)
        e = np.asarray(e, dtype=np.float64)
        shape = np.broadcast(n, e).shape
        n, e = np.broadcast_to(n, shape).ravel(), np.broadcast_to(e, shape).ravel()
        win = np.full(n.shape, -1, dtype=np.int64)
        self._first_hits(self._grid, n, e, np.arange(len(n)), win)
        if self._ogrid is not None:
            sel = np.nonzero((win < 0) | (win > self._overflow[0]))[0]
            self._first_hits(self._ogrid, n, e, sel, win)
        out = np.full(n.shape, np.nan)
        got = np.nonzero(win >= 0)[0]
        f = win[got]
        u, v, _ = self._contains(f, n[got], e[got])
        out[got] = (self._p0[f, 2] + u * self._v1[f, 2] + v * self._v2[f, 2])
        return out.reshape(shape)

    def z(self, n: float, e: float) -> float:
        zv = float(self.z_many(np.array([n]), np.array([e]))[0])
        if math.isnan(zv):
            raise ValueError(f"ground: no ground at N {n:.1f} E {e:.1f}: the "
                             f"TIN does not cover it")
        return zv

    @classmethod
    def from_npz(cls, path) -> "TinGround":
        """Load a stored surface: `points`, `faces` and an `info` JSON object
        whose `axes` must be "NEZ". `path` is a filesystem path or a binary
        file object. A file numpy cannot read (truncated, not an npz) raises
        ValueError, as a malformed one does."""
        import json
        import zipfile
        import zlib
        unreadable = (zipfile.BadZipFile, zlib.error, EOFError, OSError)
        try:
            d = np.load(path, allow_pickle=False)
        except unreadable as exc:
            raise ValueError(f"ground: cannot read the TIN file: {exc}") from exc
        if not isinstance(d, np.lib.npyio.NpzFile):
            raise ValueError("ground: cannot read the TIN file: not an npz archive")
        with d:
            for key in ("points", "faces", "info"):
                if key not in d.files:
                    raise ValueError(f"ground: TIN file has no {key!r} array")
            try:
                info_s, points, faces = str(d["info"]), d["points"], d["faces"]
            except unreadable as exc:
                raise ValueError(f"ground: cannot read the TIN file: {exc}") from exc
            try:
                info = json.loads(info_s)
            except ValueError as exc:
                raise ValueError(f"ground: TIN info is not valid JSON: {exc}") from exc
            if not isinstance(info, dict):
                raise ValueError("ground: TIN info must be a JSON object")
            if info.get("axes") != "NEZ":
                raise ValueError(f"ground: TIN axes are {info.get('axes')!r}, "
                                 f"expected 'NEZ' (northing, easting, elevation)")
            return cls(points, faces)


def footprint(alignment, reach: float) -> tuple:
    """(e_min, n_min, e_max, n_max), survey feet: the alignment, sampled
    every 10 ft or closer, grown by `reach` each way."""
    run = alignment.s_end - alignment.s_start
    n = max(1, math.ceil(run / 10.0))
    pts = [alignment.point_az(alignment.s_start + run * i / n)[:2]
           for i in range(n + 1)]
    ns, es = [p[0] for p in pts], [p[1] for p in pts]
    return (min(es) - reach, min(ns) - reach, max(es) + reach, max(ns) + reach)


#: the plane's TERRAIN mesh cell, feet: a plane needs no density
PLANE_CELL_FT = 50.0


def _plane_terrain(ground, alignment, ctx, reach: float, margin: float,
                   model) -> None:
    """The plane as a TERRAIN element over the footprint a 3DEP fetch would
    cover: a coarse grid of the plane, meshed by bimforge.terrain as a DEM
    is, so a cut voids it exactly as it voids 3DEP ground."""
    import numpy as np

    from bimforge.terrain.attach import add_terrain, to_model_frame
    from bimforge.terrain.grid import TerrainGrid, grid_to_mesh
    cell = PLANE_CELL_FT
    margin = max(margin, 2.0 * cell)
    e0, n0, e1, n1 = footprint(alignment, reach + margin)
    cols = max(2, math.ceil((e1 - e0) / cell))
    rows = max(2, math.ceil((n1 - n0) / cell))
    e1, n1 = e0 + cols * cell, n0 + rows * cell
    # pixel centres, row 0 north (TerrainGrid); z in metres, as a DEM's
    es = e0 + (np.arange(cols) + 0.5) * cell
    ns = n1 - (np.arange(rows) + 0.5) * cell
    k = ctx.ft_to_m
    z = np.array([[ground.z(n, e) * k for e in es] for n in ns])
    grid = TerrainGrid(z=z, bbox_m=(e0, n0, e1, n1), spacing_m=cell,
                       crs_epsg=ctx.epsg)
    verts, tris = grid_to_mesh(grid, 1.0 / k, 0.0, plan_scale=1.0)
    prov = {"Source": "Design plane (ground: plane)",
            "PlaneElevation": ground.elevation, "PlaneSlopeN": ground.slope_n,
            "PlaneSlopeE": ground.slope_e, "MeshSpacing": cell,
            "MeshSpacingUnit": "ftUS" if abs(k - 1200.0 / 3937.0) < 1e-12 else "ft",
            "Carved": False, "CarveStatus": "not asked", "SurveyGrade": False}
    to_model_frame(add_terrain(model, "Existing ground - design plane",
                               verts, tris, prov), ctx)


def from_params(gp: dict, alignment, ctx, reach: float, model, log=print,
                terrain=None):
    """The ground `gp` (the spec's `ground:`) names, which the corridor
    calculates against. `reach` is how far from the line the corridor can
    reach, feet; `terrain` is the spec's `terrain:` block (a
    `bimforge.terrain.spec.TerrainSpec`), or None.

    `source: terrain`: the terrain block's 3DEP ground, fetched over the
    corridor's footprint, which it adds as the TERRAIN element. `source:
    plane`: a test plane; the TERRAIN element is the terrain block's ground
    when there is one, else the plane meshed over the same footprint.
    `source: 3dep` (0.1.132) is read as a terrain block of its own settings.
    The element is added in the model frame."""
    source = str((gp or {}).get("source", "")).lower()
    if source == "3dep":
        # load_spec reads this form first; these guard a direct call, in its
        # words (from_ground refuses a missing `cache` as parse does)
        if terrain is not None:
            raise ValueError("ground: source 3dep and a terrain: block both "
                             "name the ground; keep the terrain: block")
        from bimforge.terrain.spec import from_ground
        terrain, source = from_ground(gp), "terrain"
    if source == "plane":
        n0, e0, _az = alignment.point_az(alignment.s_start)
        ground = PlaneGround(float(gp["elevation"]), n0=n0, e0=e0,
                             slope_n=float(gp.get("slope_n", 0.0)),
                             slope_e=float(gp.get("slope_e", 0.0)))
        if model is not None and ctx is not None:
            if terrain is not None:
                from bimforge.terrain.spec import attach_over
                attach_over(model, ctx, terrain, footprint(alignment, reach),
                            log=log)
            else:
                _plane_terrain(ground, alignment, ctx, reach,
                               float(gp.get("margin_ft", 200.0)), model)
        return ground
    if source == "terrain":
        if terrain is None:
            raise ValueError("ground: source terrain needs a top-level "
                             "terrain: block")
        if ctx is None or ctx.epsg is None:
            raise ValueError("terrain: needs project.epsg")
        from bimforge.author.model import StructureModel
        from bimforge.terrain.spec import attach_over, crs_per_ft
        target = model if model is not None else StructureModel("ground", ctx)
        _el, grid, shift = attach_over(target, ctx, terrain,
                                       footprint(alignment, reach), log=log)
        if isinstance(grid, TinGround):     # a landxml terrain (G.10e)
            return grid
        return GridGround(grid, ctx.ft_to_m, shift, crs_per_ft=crs_per_ft(ctx))
    raise ValueError(f"ground: source {gp.get('source') if gp else None!r} is "
                     f"not plane, terrain or 3dep")
