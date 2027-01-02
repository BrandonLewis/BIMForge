"""Station an IFC4X3 IfcAlignment: point, plan direction and grade at any
distance along it, in SI metres in the model frame.

Kept free of `bpy` and of the rest of bimforge (its only dependency is
ifcopenshell); the IfcSection Blender add-on
(https://github.com/BrandonLewis/ifcsection) carries its own copy.

The alignment's representation curve (IfcGradientCurve, IfcCompositeCurve or
IfcSegmentedReferenceCurve) is evaluated by ifcopenshell's geometry kernel —
the same function that tessellates it — so every horizontal segment type
(LINE, CIRCULARARC, CLOTHOID, ...) and every vertical one is handled
exactly, not by re-deriving the IFC math here. A polyline-only alignment
(IfcPolyline / IfcIndexedPolyCurve, as `alignment.create_as_polyline`
writes) is evaluated by linear interpolation along its vertices.

The kernel works in SI metres whatever the project's length unit, so
distances along here are METRES; stations are reported in the project unit,
from the alignment's first Pset_Stationing referent (0 when it has none).
Station equations are not applied — distance along is mapped to station
linearly from the start station.

A vertical may end before its horizontal does (#265: IFC 4.3 asks only that
vertical segments join end to start; the gradient curve is parametrized by
its BaseCurve). The alignment then runs its horizontal's whole length: past
the vertical's end a frame's plan point, direction, station and offsets come
from the horizontal, and its height and grade are NaN (`profiled` False).

Examples:
    import ifcopenshell
    from bimforge.bim.alignment_station import AlignmentStationer, alignments
    f = ifcopenshell.open("bridge.ifc")
    st = AlignmentStationer(f, alignments(f)[0])
    fr = st.frame_at_station(1050.0)
    fr.point, fr.plan_tangent, fr.grade
    st.format_station(fr.station)          # '10+50.00' on a feet project
"""
from __future__ import annotations

import math
from typing import NamedTuple

US_SURVEY_FT_M = 1200.0 / 3937.0
INTL_FT_M = 0.3048
#: metres past a short vertical's end still on it: the kernel's length of a
#: gradient curve parts from its segments' sum by a few tenths of a micron
_END_M = 1e-6


class StationFrame(NamedTuple):
    """The alignment at one distance along it (model frame, metres)."""
    distance: float                         # metres along, from the start
    station: float                          # project length unit
    point: tuple[float, float, float]       # on the profile grade line
    tangent: tuple[float, float, float]     # unit, 3-D (carries the grade)
    plan_tangent: tuple[float, float, float]  # unit, horizontal (z = 0)
    left: tuple[float, float, float]        # unit, horizontal, 90 deg CCW
    grade: float                            # rise / run (0.02 = 2 %)
    azimuth: float                          # degrees clockwise from model +y
    #: #265: False past the end of a vertical shorter than its horizontal,
    #: where point[2] and grade are NaN
    profiled: bool = True


def alignments(f) -> list:
    """Every IfcAlignment in the file that has a curve to station along.

    Child alignments (IFC4X3 nests a horizontal-only parent over 3-D
    children) are kept: each is its own stationable curve. Ordered as in the
    file, so the choice is deterministic.
    """
    if not f.schema.upper().startswith("IFC4X3"):
        return []
    return [a for a in f.by_type("IfcAlignment") if _axis_curve(a) is not None]


def _map_shape(settings, inst):
    """The geometry kernel's view of `inst`, on any ifcopenshell this runs
    in: 0.9 takes the entity, 0.8 (Bonsai 0.8.x bundles 0.8.5) the raw
    wrapped instance - handing 0.8 the entity fails with "in method
    'map_shape', argument 2 of type 'IfcUtil::IfcBaseClass *'".
    ifcopenshell.geom.map_shape unwraps correctly in both."""
    import ifcopenshell.geom
    fn = getattr(ifcopenshell.geom, "map_shape", None)
    if fn is not None:
        return fn(settings, inst)
    from ifcopenshell import ifcopenshell_wrapper as w
    return w.map_shape(settings, getattr(inst, "wrapped_data", inst))


def _axis_curve(alignment):
    for rep in _representations(alignment):
        if rep.RepresentationIdentifier == "Axis" and rep.Items:
            return rep.Items[0]
    return None


def _representations(product):
    shape = getattr(product, "Representation", None)
    return list(shape.Representations) if shape else []


def _unit_scale(f) -> float:
    import ifcopenshell.util.unit
    return ifcopenshell.util.unit.calculate_unit_scale(f)


def _placement(alignment, scale):
    """The alignment's ObjectPlacement as a 4x4 (rows), translation in m."""
    if alignment.ObjectPlacement is None:
        return None
    import ifcopenshell.util.placement
    m = ifcopenshell.util.placement.get_local_placement(alignment.ObjectPlacement)
    rows = [[float(m[i][j]) for j in range(4)] for i in range(4)]
    for i in range(3):
        rows[i][3] *= scale
    ident = all(abs(rows[i][j] - (i == j)) < 1e-12
                for i in range(4) for j in range(4))
    return None if ident else rows


def station_unit(f) -> str:
    """'ft' or 'm': how stations read on this project.

    A file whose length unit is a foot is a feet project. So is a metre file
    whose IfcMapConversion scales to a feet CRS (bimforge writes SI metres
    with Scale = 3.2808 for a State Plane ftUS grid): its plans and stations
    are in feet even though the IFC is metric.
    """
    scale = _unit_scale(f)
    if abs(scale - US_SURVEY_FT_M) < 1e-6 or abs(scale - INTL_FT_M) < 1e-6:
        return "ft"
    if f.schema.upper().startswith("IFC4"):
        for mc in f.by_type("IfcMapConversion"):
            s = mc.Scale or 1.0
            if abs(s * scale - 1.0 / US_SURVEY_FT_M) < 1e-4 or \
                    abs(s * scale - 1.0 / INTL_FT_M) < 1e-4:
                return "ft"
    return "m"


def foot_m(f) -> float:
    """The foot this file's stations are in, in metres: the international
    foot (0.3048 m) when its length unit - or, for a metre file, its
    IfcMapConversion scale - is the international foot, else the US survey
    foot. A native 50,000 ft station then reads 500+00.00 in either."""
    scale = _unit_scale(f)
    if abs(scale - INTL_FT_M) < 1e-9:
        return INTL_FT_M
    if abs(scale - US_SURVEY_FT_M) < 1e-9:
        return US_SURVEY_FT_M
    if f.schema.upper().startswith("IFC4"):
        for mc in f.by_type("IfcMapConversion"):
            s = (mc.Scale or 1.0) * scale
            if abs(s - 1.0 / INTL_FT_M) < 1e-7:
                return INTL_FT_M
    return US_SURVEY_FT_M


def metres_to(value_m: float, unit: str, foot: float = US_SURVEY_FT_M) -> float:
    """Metres in 'ft' (of `foot` metres: US survey unless the file says
    international, see foot_m) or 'm'."""
    return value_m / foot if unit == "ft" else value_m


def format_station(value: float, unit: str = "ft", places: int | None = None
                   ) -> str:
    """12+34.56 (feet, 100-ft stations) or 1+234.567 (metres, km stations)."""
    per, width, dp = (100, 2, 2) if unit == "ft" else (1000, 3, 3)
    if places is not None:
        dp = places
    sign = "-" if value < 0 else ""
    q = 10 ** dp                       # integer hundredths: no 99.995 -> 100.00
    ticks = int(round(abs(value) * q))
    whole, rest = divmod(ticks, per * q)
    return f"{sign}{whole}+{rest / q:0{width + (dp + 1 if dp else 0)}.{dp}f}"


class AlignmentStationer:
    """Evaluate one IfcAlignment by distance along or by station."""

    def __init__(self, f, alignment, step: float = 1.0) -> None:
        import ifcopenshell.geom
        from ifcopenshell import ifcopenshell_wrapper as w

        self.file = f
        self.alignment = alignment
        self.name = alignment.Name or f"#{alignment.id()}"
        self.unit_scale = _unit_scale(f)            # project unit -> metres
        self.station_unit = station_unit(f)
        self.foot_m = foot_m(f)                     # the file's own foot
        self.start_station = self._start_station()
        curve = _axis_curve(alignment)
        if curve is None:
            raise ValueError(f"alignment {self.name!r} has no Axis curve")
        self.curve = curve
        self._xf = _placement(alignment, self.unit_scale)
        self._poly = None
        if curve.is_a() in ("IfcGradientCurve", "IfcCompositeCurve",
                            "IfcSegmentedReferenceCurve"):
            s = ifcopenshell.geom.settings()
            fn = _map_shape(s, curve)
            self._eval = w.function_item_evaluator(s, fn)
            self.length = float(fn.length())
        else:
            self._eval = None
            self._poly = self._polyline(curve)
            self.length = self._poly[-1][0]
        self.has_profile = curve.is_a() != "IfcCompositeCurve" and (
            self._poly is None or any(abs(p[1][2]) > 0 for p in self._poly))
        #: #265: metres along where the vertical ends; `length` where it
        #: covers the whole horizontal
        self.profile_end = self.length
        self._plan = None
        if curve.is_a("IfcGradientCurve"):
            self._short_vertical(curve, s, w)
        self._step = step

    def _short_vertical(self, curve, s, w) -> None:
        """#265: a gradient curve that ends before its BaseCurve does. The
        alignment is then the BaseCurve's length, the profile only its own;
        nothing changes where the two lengths agree."""
        base = _map_shape(s, curve.BaseCurve)
        plan_length = float(base.length())
        if plan_length - self.length <= 1e-6:
            return
        v = _vertical_start(self.alignment)
        if v > 1e-9:
            raise NotImplementedError(
                f"alignment {self.name!r}: its vertical starts {v:.3f} (project "
                f"units) along the horizontal; stationing a vertical that starts "
                f"after its horizontal is not supported (#265)")
        self._plan = w.function_item_evaluator(s, base)
        self.profile_end, self.length = self.length, plan_length

    def profile_covers(self, distance: float) -> bool:
        """Whether the profile gives a height `distance` metres along."""
        return -_END_M <= distance <= self.profile_end + _END_M

    # ------------------------------------------------------------- stations
    def _start_station(self) -> float:
        try:
            import ifcopenshell.api.alignment as api
            v = api.get_alignment_start_station(self.file, self.alignment)
            return float(v or 0.0)
        except Exception:               # older ifcopenshell, odd nests
            return 0.0

    @property
    def end_station(self) -> float:
        return self.station_at(self.length)

    def station_at(self, distance: float) -> float:
        return self.start_station + distance / self.unit_scale

    def distance_at(self, station: float) -> float:
        return (station - self.start_station) * self.unit_scale

    def format_station(self, station: float, unit: str | None = None) -> str:
        """The station in `unit` ('ft' / 'm'; default the project's)."""
        unit = unit or self.station_unit
        return format_station(self.convert(station, unit), unit)

    def convert(self, value: float, unit: str) -> float:
        """A project-unit length (station, elevation) in 'ft' or 'm' (the
        file's own foot)."""
        return metres_to(value * self.unit_scale, unit, self.foot_m)

    def to_unit(self, value_m: float, unit: str) -> float:
        """Metres in 'ft' (the file's own foot) or 'm'."""
        return metres_to(value_m, unit, self.foot_m)

    def from_unit(self, value: float, unit: str) -> float:
        """'ft' (the file's own foot) or 'm' in metres."""
        return value * self.foot_m if unit == "ft" else value

    def elevation_m(self, z: float) -> float:
        """Model-frame z (metres) as a true elevation in metres.

        The model frame sits at the IfcMapConversion's OrthogonalHeight
        (in map units, which are project units / Scale), so a bimforge file
        with its base at elevation 200 ft reports 200 ft at model z = 0.
        """
        for mc in self.file.by_type("IfcMapConversion") if \
                self.file.schema.upper().startswith("IFC4") else []:
            oh = mc.OrthogonalHeight or 0.0
            return z + oh * self.unit_scale / (mc.Scale or 1.0)
        return z

    # --------------------------------------------------------------- frames
    def frame(self, distance: float) -> StationFrame:
        d = min(max(float(distance), 0.0), self.length)
        profiled = True
        if self._plan is not None and d > self.profile_end + _END_M:
            # #265: past the vertical's end, the horizontal alone
            m = self._plan.evaluate(d)
            p = (m[0][3], m[1][3], 0.0)          # NaN after the placement
            t = (m[0][0], m[1][0], 0.0)
            profiled = False
        elif self._eval is not None:
            p, t = self._kernel(d)
        else:
            p, t = self._interp(d)
        if self._xf is not None:
            p, t = _apply(self._xf, p, 1.0), _apply(self._xf, t, 0.0)
        h = math.hypot(t[0], t[1])
        if h < 1e-12:
            raise ValueError(f"alignment {self.name!r} is vertical at {d} m")
        pt = (t[0] / h, t[1] / h, 0.0)
        n = math.sqrt(t[0] ** 2 + t[1] ** 2 + t[2] ** 2)
        if not profiled:
            p = (p[0], p[1], math.nan)
        return StationFrame(
            distance=d, station=self.station_at(d), point=tuple(p),
            tangent=(t[0] / n, t[1] / n, t[2] / n), plan_tangent=pt,
            left=(-pt[1], pt[0], 0.0), grade=t[2] / h if profiled else math.nan,
            azimuth=math.degrees(math.atan2(pt[0], pt[1])) % 360.0,
            profiled=profiled)

    def frame_at_station(self, station: float) -> StationFrame:
        return self.frame(self.distance_at(station))

    def frame_at_fraction(self, u: float) -> StationFrame:
        return self.frame(u * self.length)

    def points(self, step: float | None = None) -> list[tuple]:
        """The curve sampled every `step` metres (and at both ends)."""
        step = step or self._step
        n = max(1, int(math.ceil(self.length / step)))
        return [self.frame(self.length * i / n).point for i in range(n + 1)]

    # ------------------------------------------------------------- offsets
    def point_at(self, distance: float, offset: float) -> tuple:
        """The point `offset` metres LEFT of the alignment (negative = right)
        at `distance`, at the profile grade elevation: offsets are
        horizontal and square to the alignment, as on the plans."""
        fr = self.frame(distance)
        return tuple(fr.point[i] + fr.left[i] * offset for i in range(3))

    def locate(self, x: float, y: float, step: float | None = None
               ) -> tuple[float, float]:
        """(distance, offset_left) of a plan point: the inverse of point_at.

        The nearest point on the alignment in plan, found from a coarse
        sampling and refined by projecting onto the tangent (exact on
        lines, a few iterations on curves). A point beyond either end
        clamps there, its offset still measured square to the end tangent.
        """
        if self._poly is not None:              # straight pieces: exact
            d, o = self._locate_poly([(x, y)])
            return float(d[0]), float(o[0])
        step = step or max(0.25, self.length / 2000.0)
        n = max(1, int(math.ceil(self.length / step)))
        best = min((self.length * i / n for i in range(n + 1)),
                   key=lambda d: _plan_dist2(self.frame(d).point, x, y))
        d = best
        for _ in range(12):
            fr = self.frame(d)
            dx, dy = x - fr.point[0], y - fr.point[1]
            nd = min(max(d + dx * fr.plan_tangent[0] + dy * fr.plan_tangent[1],
                         0.0), self.length)
            if abs(nd - d) < 1e-9:
                break
            d = nd
        fr = self.frame(d)
        off = (x - fr.point[0]) * fr.left[0] + (y - fr.point[1]) * fr.left[1]
        return d, off

    def locate_many(self, xy, step: float | None = None):
        """(distances, offsets_left) arrays for many plan points at once
        (numpy), for bulk work such as stationing every vertex of a model
        for GIS; `locate` refines one point exactly.

        The alignment is drawn every `step` metres (default 0.5 m, at most
        4000 pieces) with its square-to-the-line normals at each node. A
        point takes the piece it projects nearest to, and its position
        along that piece comes from where it falls between the piece's two
        NORMAL lines - exact on a tangent and on a circular curve, where
        the normals meet at the centre - not from projecting onto the chord,
        which is off by offset x half the chord angle. Points past an end
        clamp to it."""
        import numpy as np
        if self._poly is not None:              # straight pieces: exact
            return self._locate_poly(xy)
        step = step or max(min(0.5, self.length / 200.0), self.length / 4000.0)
        n = max(1, int(math.ceil(self.length / step)))
        ds = np.linspace(0.0, self.length, n + 1)
        frames = [self.frame(float(d)) for d in ds]
        P = np.array([fr.point[:2] for fr in frames])
        T = np.array([fr.plan_tangent[:2] for fr in frames])
        A, B = P[:-1], P[1:]
        AB = B - A
        L2 = (AB ** 2).sum(1)
        L2[L2 == 0] = 1e-30
        pts = np.asarray(xy, dtype=float).reshape(-1, 2)
        dist = np.empty(len(pts))
        off = np.empty(len(pts))
        for i in range(0, len(pts), 256):
            q = pts[i:i + 256, None, :]                       # (m, 1, 2)
            t = np.clip(((q - A) * AB).sum(-1) / L2, 0.0, 1.0)
            foot = A + t[..., None] * AB
            j = ((q - foot) ** 2).sum(-1).argmin(1)
            qq = q[:, 0, :]
            # signed distances of q along the tangent from each end's normal
            # line: zero on that normal; t is where it crosses between them
            sa = ((qq - A[j]) * T[j]).sum(1)
            sb = ((qq - B[j]) * T[j + 1]).sum(1)
            den = sa - sb
            tt = np.where(np.abs(den) > 1e-15, sa / np.where(den == 0, 1, den),
                          0.0)
            tt = np.clip(tt, 0.0, 1.0)
            dist[i:i + 256] = ds[j] + tt * (ds[j + 1] - ds[j])
            tan = (1 - tt)[:, None] * T[j] + tt[:, None] * T[j + 1]
            tan /= np.linalg.norm(tan, axis=1)[:, None]
            base = A[j] + tt[:, None] * AB[j]
            rel = qq - base
            off[i:i + 256] = tan[:, 0] * rel[:, 1] - tan[:, 1] * rel[:, 0]
        return dist, off

    def _locate_poly(self, xy):
        """locate_many for a polyline alignment: each point projected onto
        the polyline's own straight pieces in plan, each with ITS tangent -
        sampling across a corner would give the incoming piece the outgoing
        tangent. Past an end, a point clamps there, its offset square to
        that end piece."""
        import numpy as np
        if getattr(self, "_poly_plan", None) is None:
            pts = [p for _d, p in self._poly]
            if self._xf is not None:
                pts = [_apply(self._xf, p, 1.0) for p in pts]
            P = np.array([p[:2] for p in pts], dtype=float)
            D = np.array([d for d, _p in self._poly], dtype=float)
            A, B = P[:-1], P[1:]
            L = np.hypot(*(B - A).T)
            keep = L > 0
            self._poly_plan = (A[keep], B[keep], D[:-1][keep], L[keep])
        A, B, D0, L = self._poly_plan
        T = (B - A) / L[:, None]
        q = np.asarray(xy, dtype=float).reshape(-1, 2)
        dist = np.empty(len(q))
        off = np.empty(len(q))
        last = len(A) - 1
        for i in range(0, len(q), 256):
            qq = q[i:i + 256, None, :]
            s = ((qq - A) * T).sum(-1)                         # along each piece
            sc = np.clip(s, 0.0, L)
            foot = A + sc[..., None] * T
            j = ((qq - foot) ** 2).sum(-1).argmin(1)
            r = np.arange(len(j))
            along = s[r, j]
            # only the end pieces extend past the ends
            lo = np.where(j == 0, -np.inf, 0.0)
            hi = np.where(j == last, np.inf, L[j])
            along = np.clip(along, lo, hi)
            dist[i:i + 256] = np.clip(D0[j] + along, 0.0, self.length)
            rel = q[i:i + 256] - A[j]
            off[i:i + 256] = T[j, 0] * rel[:, 1] - T[j, 1] * rel[:, 0]
        return dist, off

    def _kernel(self, d):
        m = self._eval.evaluate(d)
        return ((m[0][3], m[1][3], m[2][3]), (m[0][0], m[1][0], m[2][0]))

    # ------------------------------------------------- polyline alignments
    def _polyline(self, curve):
        k = self.unit_scale
        if curve.is_a("IfcPolyline"):
            pts = [tuple(p.Coordinates) for p in curve.Points]
        elif curve.is_a("IfcIndexedPolyCurve"):
            pool = [tuple(c) for c in curve.Points.CoordList]
            if not curve.Segments:
                pts = pool                      # no Segments: the list in order
            else:
                # the CoordList is a point POOL: Segments (1-based) say which
                # points connect and how. Line pieces are followed; an arc
                # piece is refused rather than stationed as a chord.
                pts = []
                for seg in curve.Segments:
                    kind = seg.is_a()
                    if kind != "IfcLineIndex":
                        raise NotImplementedError(
                            f"alignment {self.name!r}: cannot station an "
                            f"IfcIndexedPolyCurve {kind} segment")
                    idx = list(seg.wrappedValue)
                    if pts and idx and pool[idx[0] - 1] == pts[-1]:
                        idx = idx[1:]           # joined end to start
                    pts += [pool[i - 1] for i in idx]
        else:
            raise NotImplementedError(
                f"alignment {self.name!r}: cannot station a {curve.is_a()}")
        pts = [(p[0] * k, p[1] * k, (p[2] if len(p) > 2 else 0.0) * k)
               for p in pts]
        out, d = [(0.0, pts[0])], 0.0
        for a, b in zip(pts, pts[1:]):
            step = math.hypot(b[0] - a[0], b[1] - a[1])   # horizontal, as IFC
            if step > 0:
                d += step
                out.append((d, b))
        if len(out) < 2:
            raise ValueError(f"alignment {self.name!r} has no length")
        return out

    def _interp(self, d):
        poly = self._poly
        lo, hi = 0, len(poly) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if poly[mid][0] <= d:
                lo = mid
            else:
                hi = mid
        (d0, a), (d1, b) = poly[lo], poly[hi]
        u = (d - d0) / (d1 - d0)
        p = tuple(a[i] + u * (b[i] - a[i]) for i in range(3))
        t = tuple(b[i] - a[i] for i in range(3))
        return p, t


def format_offset(offset_left_m: float, unit: str = "ft",
                  foot: float = US_SURVEY_FT_M) -> str:
    """'12.00 Lt' / '3.50 Rt' / 'CL' from a metres-left offset."""
    v = metres_to(abs(offset_left_m), unit, foot)
    if round(v, 2) == 0:
        return "CL"
    return f"{v:.2f} {'Lt' if offset_left_m > 0 else 'Rt'}"


def _vertical_start(alignment) -> float:
    """Where the alignment's vertical starts along its horizontal (project
    units): its first segment's StartDistAlong, 0 with none."""
    import ifcopenshell.api.alignment as api
    try:
        v = api.get_vertical_layout(alignment)
        segs = api.get_layout_segments(v) if v is not None else []
    except Exception:                   # older ifcopenshell, odd nests
        return 0.0
    return float(segs[0].DesignParameters.StartDistAlong) if segs else 0.0


def _plan_dist2(p, x, y):
    return (p[0] - x) ** 2 + (p[1] - y) ** 2


def _apply(m, v, w):
    return tuple(sum(m[i][j] * v[j] for j in range(3)) + m[i][3] * w
                 for i in range(3))
