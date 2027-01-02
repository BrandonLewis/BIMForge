"""Alignment kernel: tangent/curve traverse, vertical profile, vertical-datum
chain, and standard-plan wall sections keyed on design H.

Ported from the bridge-pilot fork of the Work-repo lineage — the most complete of the
seven generations (`_resolve_pob` anchor form kept; offsets are RADIAL,
perpendicular to the tangent at the station, which matters on a 1,400 ft
radius where a densified polyline would introduce chord error).

Everything here is pure geometry; nothing writes files. Scalar survey math
(`dms`, `bearing_to_azimuth`, `forward`, `station`) lives in
:mod:`bimforge.cad.formats` — this module adds only the string-parsing front
ends its YAML dialect needs and delegates the arithmetic.

Examples:
    from bimforge.author.alignment import load
    m = load("bridge.yaml")
    n, e = m.align.station_offset(7220.83, 33.73, "Rt")
    z = m.profile.elev(7218.04)
"""
from __future__ import annotations

import math
from pathlib import Path

import yaml

from bimforge.cad.formats import bearing_to_azimuth as _bearing_to_azimuth
from bimforge.cad.formats import dms as _dms
from bimforge.cad.formats import forward as fwd
from bimforge.cad.formats import station as sta

FT_PER_M = 3937.0 / 1200.0          # US survey feet per metre
M_PER_FT = 1200.0 / 3937.0


# --------------------------------------------------------------------- helpers
def parse_dms(text) -> float:
    """'40-51-47' or '56-17-32.22' -> decimal degrees."""
    parts = [float(x) for x in str(text).split("-")]
    while len(parts) < 3:
        parts.append(0.0)
    return _dms(*parts[:3])


def parse_bearing(bearing: str) -> float:
    """'S 82-50-40.44 E' -> azimuth degrees clockwise from north."""
    ns, ang, ew = bearing.split(" ", 2)
    parts = [float(x) for x in ang.split("-")]
    while len(parts) < 3:
        parts.append(0.0)
    return _bearing_to_azimuth(ns.strip(), *parts[:3], ew.strip())


def parse_batter(text) -> float:
    """'0.5:12' -> 0.5/12 horizontal run per unit rise. 'NONE', '' or any
    numeric zero (0, 0.0, '0.00') -> 0.0."""
    s = str(text).strip().upper()
    if s in ("NONE", ""):
        return 0.0
    if ":" not in s:
        try:
            bare = float(s)
        except ValueError:
            bare = None
        if bare == 0.0:
            return 0.0
        raise ValueError(f"batter {text!r} must be run:rise (e.g. 0.5:12), "
                         f"'NONE' or 0")
    num, den = s.split(":")
    return float(num) / float(den)


# ------------------------------------------------------------------- alignment
#: how far a curve's length may be from radius x delta, feet: 0.01 mm, the
#: tolerance buildingSMART's ALS016 holds segment ends to
CURVE_END_TOL_FT = 0.01 / 304.8


def _ft5(x: float) -> str:
    """A length to 5 decimals, trailing zeros dropped: unlike `:g`, a
    4-digit length keeps the digits a 0.01 mm gap shows in."""
    return f"{x:.5f}".rstrip("0").rstrip(".")


class Alignment:
    """Tangent/curve traverse with exact station-offset resolution."""

    def __init__(self, pob: dict, run: list[dict], name: str = "P",
                 equations: list[dict] | None = None) -> None:
        self.name = name
        self.pob = pob
        # station equations: [{"sta_internal", "sta_back", "sta_ahead"}], increasing
        self.equations: list[dict] = list(equations or [])
        self.segments: list[dict] = []
        n, e = pob["northing"], pob["easting"]
        station = pob["station"]
        az = pob.get("azimuth")          # None unless a leading curve seeds it

        for seg in run:
            if seg["kind"] == "tangent":
                az = seg["azimuth"] if "azimuth" in seg else parse_bearing(seg["bearing"])
                end_n, end_e = fwd(n, e, az, seg["length"])
                self.segments.append({
                    "kind": "tangent", "s0": station, "s1": station + seg["length"],
                    "n0": n, "e0": e, "az": az, "length": seg["length"],
                })
                n, e, station = end_n, end_e, station + seg["length"]
                continue

            if az is None:
                raise ValueError("curve before any tangent - no incoming azimuth")
            d = seg["delta"]
            # a number is decimal degrees; a string is 'D-M-S'
            delta = float(d) if isinstance(d, (int, float)) else parse_dms(d)
            if isinstance(d, (int, float)) and delta < 0:
                raise ValueError(
                    f"curve {seg.get('no') or len(self.segments) + 1} in alignment {name}: "
                    f"delta {d} is negative; direction comes from turn (R or L), "
                    "so give delta as a positive angle")
            sign = 1.0 if seg.get("turn", "R") == "R" else -1.0
            cn, ce = fwd(n, e, az + sign * 90.0, seg["radius"])
            radial0 = math.degrees(math.atan2(e - ce, n - cn))   # centre -> BC
            self.segments.append({
                "kind": "curve", "s0": station, "s1": station + seg["length"],
                "cn": cn, "ce": ce, "radius": seg["radius"], "delta": delta,
                "sign": sign, "radial0": radial0, "az0": az, "length": seg["length"],
                "no": seg.get("no"),
            })
            station += seg["length"]
            az += sign * delta
            n, e = fwd(cn, ce, radial0 + sign * delta, seg["radius"])

        self.s_start = pob["station"]
        self.s_end = station
        self.end_point = (n, e)

    # -- station equations ----------------------------------------------------
    def _regions(self) -> list[tuple[float, float, float]]:
        """(internal start, internal end, printed start) per region; region 0
        is before the first equation, region k >= 1 is after equation k-1."""
        eqs = self.equations
        out = []
        starts = [self.s_start] + [e["sta_internal"] for e in eqs]
        ends = [e["sta_internal"] for e in eqs] + [self.s_end]
        for k, (a, b) in enumerate(zip(starts, ends)):
            printed0 = a if k == 0 else eqs[k - 1]["sta_ahead"]
            out.append((a, b, printed0))
        return out

    def to_internal(self, printed: float, region: int | None = None) -> float:
        """Internal station for a printed one. Equations can skip stations
        (not on the alignment) or repeat them (pass ``region`` to choose)."""
        hits = []
        for k, (a, b, p0) in enumerate(self._regions()):
            if region is not None and k != region:
                continue
            if p0 - 1e-9 <= printed <= p0 + (b - a) + 1e-9:
                hits.append(a + (printed - p0))
        if not hits:
            raise ValueError(f"station {sta(printed)} is not on alignment {self.name}")
        if len(hits) > 1:
            raise ValueError(f"station {sta(printed)} is ambiguous on alignment "
                             f"{self.name}: pass region")
        return hits[0]

    def to_printed(self, internal: float) -> tuple[float, int]:
        """(printed station, region index) for an internal station."""
        k = 0
        for i, e in enumerate(self.equations):
            if internal >= e["sta_internal"]:
                k = i + 1
        if k == 0:
            return internal, 0
        eq = self.equations[k - 1]
        return eq["sta_ahead"] + (internal - eq["sta_internal"]), k

    def curve_length_notes(self, tol_ft: float = CURVE_END_TOL_FT) -> list[str]:
        """A line for each curve whose length is not its radius times its
        delta. The traverse ends a curve by its delta and stations it by its
        length; IFC ends it at length / radius, so the next segment starts
        that far from where IFC puts the curve's end (buildingSMART's ALS016
        allows 0.01 mm). Plans print the length rounded, so a spec typed from
        them usually has one: which to trust is the engineer's call."""
        out = []
        for i, seg in enumerate(s for s in self.segments if s["kind"] == "curve"):
            exact = seg["radius"] * math.radians(seg["delta"])
            gap = seg["length"] - exact
            if abs(gap) > tol_ft:
                out.append(
                    f"alignment {self.name}: curve {seg.get('no') or i + 1} at "
                    f"{sta(seg['s0'])} has length {_ft5(seg['length'])} ft, but "
                    f"R {_ft5(seg['radius'])} x delta {seg['delta']:.6g} deg is "
                    f"{exact:.5f} ft: in IFC its end is {abs(gap) * 304.8:.2f} mm "
                    "from where the next segment starts. Give the length to "
                    "5 decimals, or the delta that matches it")
        return out

    # -- core ---------------------------------------------------------------
    def point_az(self, station: float) -> tuple[float, float, float]:
        """(northing, easting, tangent azimuth) exactly at a station.

        Stations before the POB or past the end are carried on the first/last
        segment produced by extending it, so wall LOLs that start upstation of
        the structure still resolve.
        """
        seg = self._seg_at(station)

        if seg["kind"] == "tangent":
            d = station - seg["s0"]
            n, e = fwd(seg["n0"], seg["e0"], seg["az"], d)
            return n, e, seg["az"] % 360.0

        frac = (station - seg["s0"]) / seg["length"]
        a = seg["radial0"] + seg["sign"] * seg["delta"] * frac
        n, e = fwd(seg["cn"], seg["ce"], a, seg["radius"])
        az = (seg["az0"] + seg["sign"] * seg["delta"] * frac) % 360.0
        return n, e, az

    def _seg_at(self, station: float) -> dict:
        """The segment covering a station (point_az's selection rule:
        outside the traverse, the first/last segment extends)."""
        for s in self.segments:
            if s["s0"] - 1e-6 <= station <= s["s1"] + 1e-6:
                return s
        return self.segments[0] if station < self.s_start else self.segments[-1]

    def _seg_toward(self, station: float, toward: float) -> dict:
        """The segment on the `toward` side of a station (+: up station, the
        one starting there at a join; -: down station, the one ending
        there), with _seg_at's 1e-6 ft at a join; _seg_at's off the ends."""
        for s in self.segments:
            if (toward > 0.0 and s["s0"] - 1e-6 <= station < s["s1"] - 1e-6
                    or toward < 0.0 and s["s0"] + 1e-6 < station <= s["s1"] + 1e-6):
                return s
        return self._seg_at(station)

    def curvature(self, station: float, toward: float = 0.0) -> float:
        """Signed plan curvature 1/R: positive = curving LEFT, negative =
        right, 0.0 on tangents. Left-positive pairs with `left_normal` so
        a point at +x offset under kappa > 0 lies toward the centre of
        curvature (its swept path is SHORTER: factor 1 - kappa*x).

        At a join (a PC, a PT) it steps: by point_az's rule it is the
        segment's before it; `toward` +1 or -1 reads it on that side, the
        segment after or before."""
        seg = self._seg_at(station) if not toward else self._seg_toward(station, toward)
        if seg["kind"] == "tangent":
            return 0.0
        return -seg["sign"] / seg["radius"]

    def left_normal(self, station: float) -> tuple[float, float]:
        """Unit (dn, de) toward the Lt side (azimuth - 90 deg) — the +x
        axis of a swept section at this station."""
        _n, _e, az = self.point_az(station)
        a = math.radians(az - 90.0)
        return math.cos(a), math.sin(a)

    def seg_breaks(self, s0: float, s1: float) -> list[float]:
        """Segment-end stations strictly inside (s0, s1)."""
        lo, hi = min(s0, s1), max(s0, s1)
        return [s["s1"] for s in self.segments
                if lo + 1e-9 < s["s1"] < hi - 1e-9]

    def kink_check(self, s0: float, s1: float) -> list[str]:
        """Azimuth continuity at joins strictly inside (s0, s1). The
        traverse legitimately kinks (wall LOLs turn corners); a SWEPT run
        must be tangent-continuous, so the sweep refuses on these."""
        fail = []
        lo, hi = min(s0, s1), max(s0, s1)
        for a, b in zip(self.segments, self.segments[1:]):
            if not (lo + 1e-9 < a["s1"] < hi - 1e-9):
                continue
            az_out = (a["az"] if a["kind"] == "tangent"
                      else a["az0"] + a["sign"] * a["delta"])
            az_in = b["az"] if b["kind"] == "tangent" else b["az0"]
            d = (az_in - az_out + 180.0) % 360.0 - 180.0
            if abs(d) > 1e-6:
                fail.append(
                    f"{self.name}: {abs(d):.6f} deg kink at station "
                    f"{sta(a['s1'])} - a swept run must be tangent-continuous")
        return fail

    def station_offset(self, station: float, offset: float, side: str) -> tuple[float, float]:
        """Exact radial offset. side 'Rt'/'R' is right of increasing station."""
        n, e, az = self.point_az(station)
        s = str(side).strip().upper()
        if s in ("RT", "R", "RIGHT"):
            return fwd(n, e, az + 90.0, offset)
        if s in ("LT", "L", "LEFT"):
            return fwd(n, e, az - 90.0, offset)
        raise ValueError(f"bad side {side!r}")

    @staticmethod
    def _side_sign(side: str) -> float:
        """+1 for Rt, -1 for Lt (station_offset's spellings)."""
        s = str(side).strip().upper()
        if s in ("RT", "R", "RIGHT"):
            return 1.0
        if s in ("LT", "L", "LEFT"):
            return -1.0
        raise ValueError(f"bad side {side!r}")

    def locate(self, northing: float, easting: float,
               tol_ft: float = 0.01) -> tuple[float, float]:
        """(station, offset) of a point: the inverse of `station_offset`,
        offset positive Rt of increasing station. The station is the
        internal (continuous) one; `to_printed` gives the printed station on
        an alignment with station equations.

        Each segment gives the foot of the perpendicular (a tangent's
        projection, a curve's radial); a foot outside its segment by more than
        `tol_ft` does not count, and of those left the nearest wins. A point
        with none is refused, never put at the nearest end: before the start,
        beyond the end, or in the gap outside an angle point, where no
        perpendicular reaches either leg. The refusal names the vertex nearest
        the point, so near a short leg a point in an angle-point gap can be
        reported against the start or the end.
        """
        best = None
        for seg in self.segments:
            if seg["kind"] == "tangent":
                a = math.radians(seg["az"])
                dn, de = northing - seg["n0"], easting - seg["e0"]
                s = seg["s0"] + dn * math.cos(a) + de * math.sin(a)
                o = -dn * math.sin(a) + de * math.cos(a)
            else:
                r = math.hypot(northing - seg["cn"], easting - seg["ce"])
                if r < 1e-9:
                    continue                      # the centre: every radial
                a = math.degrees(math.atan2(easting - seg["ce"], northing - seg["cn"]))
                # the angle round from the PC, wrapped about the arc's middle so
                # a curve turning more than 180 deg (a loop ramp) keeps its far
                # end: [delta/2 - 180, delta/2 + 180)
                theta = (seg["sign"] * (a - seg["radial0"])) % 360.0
                if theta >= seg["delta"] / 2.0 + 180.0:
                    theta -= 360.0
                s = seg["s0"] + seg["length"] * theta / seg["delta"]
                o = seg["sign"] * (seg["radius"] - r)
            if seg["s0"] - tol_ft <= s <= seg["s1"] + tol_ft:
                if best is None or abs(o) < abs(best[1]):
                    best = (s, o)
        if best is not None:
            return best
        vertices = [(self.s_start, self.point_az(self.s_start)[:2])]
        vertices += [(seg["s1"], self.point_az(seg["s1"])[:2]) for seg in self.segments]
        s, _ = min(vertices, key=lambda v: math.hypot(v[1][0] - northing,
                                                      v[1][1] - easting))
        where = (f"before the start ({sta(self.s_start)})" if s == self.s_start
                 else f"beyond the end ({sta(self.s_end)})" if s == self.s_end
                 else f"in the gap outside the angle point at {sta(s)}")
        raise ValueError(f"alignment {self.name}: N {northing:.3f} E {easting:.3f} "
                         f"is {where}: no perpendicular foot on the line")

    def offset_length(self, s0: float, s1: float, offset: float, side: str,
                      *, allow_kinks: bool = False, tol_ft: float = 0.01) -> float:
        """Exact length of the line `offset` ft to `side` between two stations:
        the station length on a tangent, x (R -/+ offset) / R on a curve
        (shorter inside).

        Refused: a station more than `tol_ft` off either end of the alignment
        (`locate` would refuse a point there too); an offset that reaches a
        curve's centre on the inside; and an angle point inside the range,
        where the true offset line differs from the summed legs by about
        2 x offset x tan(deflection / 2). `allow_kinks=True` sums the two
        legs' offset lines as they are, neither met nor trimmed."""
        rt = self._side_sign(side)
        lo, hi = min(s0, s1), max(s0, s1)
        if lo < self.s_start - tol_ft or hi > self.s_end + tol_ft:
            raise ValueError(
                f"alignment {self.name}: stations {sta(lo)} to {sta(hi)} run "
                f"off the alignment ({sta(self.s_start)} to {sta(self.s_end)})")
        if not allow_kinks:
            kinks = self.kink_check(lo, hi)
            if kinks:
                raise ValueError(
                    f"{kinks[0]}; the offset line's length is not the legs' "
                    f"sum there (allow_kinks=True sums them as they are)")
        cuts = [lo] + self.seg_breaks(lo, hi) + [hi]
        total = 0.0
        for a, b in zip(cuts, cuts[1:]):
            seg = self._seg_at((a + b) / 2.0)
            if seg["kind"] == "tangent":
                total += b - a
                continue
            factor = (seg["radius"] - seg["sign"] * rt * offset) / seg["radius"]
            if factor <= 0.0:
                raise ValueError(
                    f"alignment {self.name}: offset {offset:g} {side} is inside "
                    f"the curve at {sta(seg['s0'])} by its radius "
                    f"{seg['radius']:g} or more")
            total += (b - a) * factor
        return total

    def densify(self, s0: float, s1: float, step: float = 2.0) -> list[tuple[float, float, float]]:
        """[(n, e, station)] between two stations, tight enough for CAD.

        `step` is the maximum station spacing in survey feet; the range is
        divided evenly, so actual spacing is <= step. s1 < s0 walks the
        alignment backward (stations decrease point to point).
        """
        steps = max(2, int(math.ceil(abs(s1 - s0) / step)))
        out = []
        for i in range(steps + 1):
            s = s0 + (s1 - s0) * i / steps
            n, e, _ = self.point_az(s)
            out.append((n, e, s))
        return out

    def offset_curve(self, s0: float, s1: float, offset: float, side: str,
                     step: float = 2.0) -> list[tuple[float, float, float]]:
        """[(n, e, station)] of the radial offset line between two stations.

        Each point is exactly `station_offset(s, offset, side)`; `step` is the
        maximum station spacing in survey feet (same conventions as densify).
        """
        steps = max(2, int(math.ceil(abs(s1 - s0) / step)))
        out = []
        for i in range(steps + 1):
            s = s0 + (s1 - s0) * i / steps
            n, e = self.station_offset(s, offset, side)
            out.append((n, e, s))
        return out

    # -- checks -------------------------------------------------------------
    def closure(self, check: dict) -> dict:
        n, e = self.end_point
        dn = n - check["northing"]
        de = e - check["easting"]
        run = self.s_end - self.s_start
        d = math.hypot(dn, de)
        return {"computed_n": n, "computed_e": e,
                "published_n": check["northing"], "published_e": check["easting"],
                "dn": dn, "de": de, "dist": d, "run": run,
                "precision": (run / d) if d > 1e-9 else float("inf"),
                "station_computed": self.s_end, "station_published": check["station"]}


# --------------------------------------------------------------------- profile
class Profile:
    """Symmetric parabolic vertical curves joined by grade tangents.

    `end`: the station the designer's profile grade stops at, where it stops
    before its line does (#265); None runs it the line's whole length, its
    last grade carried on. Nothing may be built on the line past it."""

    def __init__(self, curves: list[dict], end: float | None = None) -> None:
        self.curves = curves
        self.end = None if end is None else float(end)

    @classmethod
    def from_params(cls, value, where: str = "profile") -> "Profile":
        """A Profile from a spec's `{curves: [...], end: STA}` or the bare
        curves list."""
        if isinstance(value, list):
            return cls(value)
        end = value.get("end")
        if end is not None and (isinstance(end, bool) or not isinstance(end, (int, float))):
            raise ValueError(f"{where}.end: a station (ft), not {end!r}")
        return cls(value["curves"], end)

    def check_span(self, s0: float, s1: float, what: str) -> None:
        """Refuse `what` built from s0 to s1 past the profile's end (#265)."""
        if self.end is not None and s1 > self.end + 1e-6:
            raise ValueError(f"{what} runs to {sta(s1)}, past its profile's end at "
                             f"{sta(self.end)} (the vertical there is not the "
                             f"designer's)")

    def signature(self) -> tuple:
        """What the profile IS, for telling two objects with the same
        curves apart from two profiles (emit_alignment, #265)."""
        return (tuple(tuple(sorted(c.items())) for c in self.curves), self.end)

    @classmethod
    def from_pvis(cls, pvis: list[dict]) -> "Profile":
        """Profile from PVIs ``{"sta", "elev", "curve_length"}`` (increasing
        stations, at least two). ``curve_length`` None or 0 is an angle point:
        a zero-length curve at the PVI. The end PVIs take the adjacent tangent
        grade on both sides. The first and last PVI are always angle points: a
        ``curve_length`` there is ignored (no tangent lies beyond them)."""
        if len(pvis) < 2:
            raise ValueError("a profile needs at least two PVIs")
        g = []                                   # tangent grades, ft/ft
        for a, b in zip(pvis, pvis[1:]):
            if b["sta"] <= a["sta"]:
                raise ValueError("PVI stations must increase")
            g.append((b["elev"] - a["elev"]) / (b["sta"] - a["sta"]))
        curves = []
        for i, v in enumerate(pvis):
            g_in = g[i - 1] if i > 0 else g[0]
            g_out = g[i] if i < len(g) else g[-1]
            half = (v.get("curve_length") or 0.0) / 2.0
            if i in (0, len(pvis) - 1):
                half = 0.0
            curves.append({
                "bvc_station": v["sta"] - half, "evc_station": v["sta"] + half,
                "bvc_elev": v["elev"] - g_in * half, "evc_elev": v["elev"] + g_out * half,
                "g_in_pct": g_in * 100.0, "g_out_pct": g_out * 100.0,
                "length_ft": 2.0 * half,
            })
        return cls(curves)

    def elev(self, station: float) -> float:
        for c in self.curves:
            if c["bvc_station"] <= station <= c["evc_station"]:
                x = station - c["bvc_station"]
                g1 = c["g_in_pct"] / 100.0
                g2 = c["g_out_pct"] / 100.0
                r = (g2 - g1) / c["length_ft"] if c["length_ft"] else 0.0
                return c["bvc_elev"] + g1 * x + 0.5 * r * x * x

        first, last = self.curves[0], self.curves[-1]
        if station < first["bvc_station"]:
            return first["bvc_elev"] + (first["g_in_pct"] / 100.0) * (station - first["bvc_station"])
        if station > last["evc_station"]:
            return last["evc_elev"] + (last["g_out_pct"] / 100.0) * (station - last["evc_station"])

        # on a tangent between two curves
        for a, b in zip(self.curves, self.curves[1:]):
            if a["evc_station"] <= station <= b["bvc_station"]:
                return a["evc_elev"] + (a["g_out_pct"] / 100.0) * (station - a["evc_station"])
        raise ValueError(f"station {sta(station)} not on profile")

    def grade(self, station: float) -> float:
        """Analytic grade (ft/ft): g1 + r*x inside a curve, the governing
        tangent grade elsewhere (matching elev()'s selection exactly)."""
        for c in self.curves:
            if c["bvc_station"] <= station <= c["evc_station"]:
                x = station - c["bvc_station"]
                g1 = c["g_in_pct"] / 100.0
                g2 = c["g_out_pct"] / 100.0
                if not c["length_ft"]:
                    return g1
                return g1 + (g2 - g1) * x / c["length_ft"]
        first, last = self.curves[0], self.curves[-1]
        if station < first["bvc_station"]:
            return first["g_in_pct"] / 100.0
        if station > last["evc_station"]:
            return last["g_out_pct"] / 100.0
        for a, b in zip(self.curves, self.curves[1:]):
            if a["evc_station"] <= station <= b["bvc_station"]:
                return a["g_out_pct"] / 100.0
        raise ValueError(f"station {sta(station)} not on profile")

    def breaks(self, s0: float, s1: float) -> list[float]:
        """BVC/EVC stations strictly inside (s0, s1)."""
        lo, hi = min(s0, s1), max(s0, s1)
        out = {s for c in self.curves
               for s in (c["bvc_station"], c["evc_station"])
               if lo + 1e-9 < s < hi - 1e-9}
        return sorted(out)

    def deck_elev(self, station: float, offset: float, cross_slope_pct: float) -> float:
        """Top of deck at a transverse offset from the crown at the control line."""
        return self.elev(station) + (cross_slope_pct / 100.0) * abs(offset)


# ----------------------------------------------------------------------- datum
class Datum:
    """Project vertical datum (NGVD29) -> NAVD88 -> EGM96 (KML altitude).

    Guarded: pyproj happily returns a "ballpark vertical transformation" with a
    ZERO shift when the VERTCON/geoid grids are absent, which would silently put
    every 3D element ~3.5 ft low. verify() refuses that outcome.
    """

    VERTCON = "us_noaa_vertconw.tif"
    GEOID18 = "us_noaa_g2018u0.tif"
    EGM96 = "us_nga_egm96_15.tif"

    # NGS datasheet for PID JS0517 (designation "F 127", El Dorado County).
    BM = {"lat": 38.7275, "lon": -120.8237, "ngvd29_m": 511.350, "navd88_m": 512.21}

    def __init__(self, epsg_grid: int = 2226) -> None:
        self.epsg_grid = epsg_grid
        self._built = False

    def _ensure(self) -> None:
        """Build the pyproj transformers on first use (lazy).

        Construction is deferred so instantiating a Datum can never fail;
        any pyproj failure (typically missing PROJ grid files) surfaces on
        the first conversion call as a clear RuntimeError instead of a
        cryptic pyproj traceback from deep inside model code.
        """
        if self._built:
            return
        try:
            from pyproj import Transformer

            self._T = Transformer
            self._to_ll = Transformer.from_crs(self.epsg_grid, 4326, always_xy=True)
            self._v88 = self._pipe(f"+step +inv +proj=vgridshift +grids={self.VERTCON}")
            self._egm = self._pipe(
                f"+step +inv +proj=vgridshift +grids={self.VERTCON} "
                f"+step +proj=vgridshift +grids={self.GEOID18} "
                f"+step +inv +proj=vgridshift +grids={self.EGM96}")
        except Exception as exc:
            raise RuntimeError(
                f"Datum transforms unavailable: {exc}. PROJ grid files "
                f"({self.VERTCON}, {self.GEOID18}, {self.EGM96}) may be "
                "missing — run Datum.verify() for details.") from exc
        self._built = True

    @property
    def to_ll(self):
        self._ensure()
        return self._to_ll

    def _pipe(self, steps: str):
        return self._T.from_pipeline(
            "+proj=pipeline +step +proj=axisswap +order=2,1 "
            "+step +proj=unitconvert +xy_in=deg +xy_out=rad " + steps +
            " +step +proj=unitconvert +xy_in=rad +xy_out=deg "
            "+step +proj=axisswap +order=2,1")

    def lonlat(self, northing: float, easting: float) -> tuple[float, float]:
        lon, lat = self.to_ll.transform(easting, northing)
        return lon, lat

    def ngvd29_to_navd88_m(self, h_ft: float, lat: float, lon: float) -> float:
        self._ensure()
        return self._v88.transform(lat, lon, h_ft * M_PER_FT)[2]

    def ngvd29_to_egm96_m(self, h_ft: float, lat: float, lon: float) -> float:
        """KML absolute altitude, in metres."""
        self._ensure()
        return self._egm.transform(lat, lon, h_ft * M_PER_FT)[2]

    def verify(self, tol_m: float = 0.10) -> dict:
        """Check the chain against the NGS benchmark. Raises if it null-transforms."""
        got = self.ngvd29_to_navd88_m(self.BM["ngvd29_m"] * FT_PER_M,
                                      self.BM["lat"], self.BM["lon"])
        shift = got - self.BM["ngvd29_m"]
        resid = got - self.BM["navd88_m"]
        if abs(shift) < 1e-4:
            raise RuntimeError(
                "NGVD29->NAVD88 produced a ZERO shift: the PROJ grid "
                f"{self.VERTCON} is missing, so pyproj fell back to a ballpark "
                "null transform. Install the grid into pyproj's proj data dir.")
        if abs(resid) > tol_m:
            raise RuntimeError(
                f"NGVD29->NAVD88 off by {resid:+.3f} m at NGS PID JS0517 "
                f"(tolerance {tol_m} m).")
        net = self.ngvd29_to_egm96_m(1681.69, self.BM["lat"], self.BM["lon"]) * FT_PER_M - 1681.69
        return {"shift_m": shift, "residual_m": resid, "net_ngvd29_to_egm96_ft": net}


# ---------------------------------------------------------------- wall section
class WallSection:
    """Caltrans B3 retaining-wall section as a function of design H and the
    loading case.

    Local 2D coordinates, origin at the top of footing on the stem FRONT face:
        x = horizontal, positive toward the RETAINED side (into the backfill)
        y = vertical, positive up; y = 0 is top of footing

    The loading case names the table group, type_<type>_case_<case>: Case 1
    is level ground with the variable live load surcharge, Case 2 a 2:1
    backslope from the gutter or toe-of-slope line, Case 3 a 1-1/2:1 one,
    each sheet its own table (Type 1: B3-1A/1B/1C; 1A: B3-3A/3B; 5: B3-4A/4B/
    4C; 6A and 6B: B3-7A/7B). A slope case takes the slope's rise above the
    gutter or toe-of-slope line, held to the group's limit: max_slope_rise_ft
    on the rise itself, or max_retained_height_ft on design H plus the rise.

    Supported types (sheet -> geometry), read off the 2025 B3 sheets:
      1   front (exposed) face VERTICAL, back face battered; W/C/B/F/T and the
          back batter all tabulated per design H (H 4'-36').
      1a  a constant-thickness VERTICAL stem (no batter) on a spread footing;
          W/C/B tabulated (H 4'-12'), stem T = 1'-0"; F constant in Case 1
          (1'-2"), tabulated in Case 2.
      5   front face VERTICAL on the line of layout, flush with the footing's
          front edge (no toe), back face battered; W and the batter
          tabulated (H 4'-12'), stem top T = 11-1/2"; F constant in Case 1
          (1'-6"), tabulated in Cases 2 and 3.
      6a  short masonry/concrete VERTICAL stem, H <= 6'; only W tabulated
          (H 3'-4"..6'-0"), stem T = 7-5/8" (8" nominal), footing F = 1'-0",
          the stem near the heel: 8" from its back face to the heel edge.
      6b  as 6a but the stem near the toe: 8" from the footing's front edge
          to its front face; its own W table.

    W == C + B on every type: C is the toe (footing toe edge to stem FRONT
    face), B the heel (front face to footing heel edge; the stem base lies
    inside the B span). Design H is the sheets' Design H: top of footing to
    finished grade (Case 1) or to the gutter or toe-of-slope line (Cases 2
    and 3), the wall top projecting above it. It picks the row; `stem_height`
    defaults to it where the caller knows no top of wall.
    """

    #: B3-1A to B3-4C: "Design H may be exceeded by 6" before going to the
    #: next size". B3-7A/7B carry no such note, and their Note 3 limits Type 6
    #: to "Design H of 6'-0" or less": no grace, but the transcription's
    #: rounding (its keys are to 0.0001 ft: 3'-4" is 3.3333).
    GRACE_FT = 0.5
    ROUNDING_FT = 0.001
    NO_GRACE = ("6a", "6b")
    #: a slope case's limits on its slope, at least one per group
    LIMITS = ("max_slope_rise_ft", "max_retained_height_ft")
    #: the loading cases each type's sheets define
    CASES = {"1": (1, 2, 3), "1a": (1, 2), "5": (1, 2, 3), "6a": (1, 2),
             "6b": (1, 2)}
    #: why a case the sheets define is not built
    NOT_BUILT = {
        ("6a", 2): "above Design H 4'-8\" B3-7B thickens the masonry stem "
                   "to 11-5/8\" over its lowest 3'-4\" Min, and it does not "
                   "give the footing thickness of every section",
        ("6b", 2): "above Design H 4'-8\" B3-7B thickens the masonry stem "
                   "to 11-5/8\" over its lowest 3'-4\" Min, and it does not "
                   "give the footing thickness of every section",
    }

    def __init__(self, wall_type, H: float, tables: dict, case,
                 slope_rise_ft: float | None = None) -> None:
        # int 1/5 or str "1a"/"6a"/"6b" -> normalised lower-case tag
        self.wall_type = str(wall_type).strip().lower()
        self.H = float(H)
        wt = self.wall_type
        if wt not in self.CASES:
            raise ValueError(f"unsupported wall type {wall_type!r}")
        self.case = self.loading_case(case)
        if self.case not in self.CASES[wt]:
            raise ValueError(
                f"wall type {wt}: no loading case {self.case} (its sheets "
                f"define {', '.join(map(str, self.CASES[wt]))})")
        if (wt, self.case) in self.NOT_BUILT:
            raise ValueError(
                f"wall type {wt} case {self.case} is not built: "
                f"{self.NOT_BUILT[(wt, self.case)]}")
        tkey = self.group(wt, self.case)
        if tkey not in tables:
            raise ValueError(f"wall type {wt} case {self.case}: no {tkey} "
                             f"in the tables")
        tt = tables[tkey]
        #: the slope's rise above the gutter or toe-of-slope line (None in
        #: Case 1), held to the group's limit
        self.slope_rise = self._slope_rise(tkey, tt, slope_rise_ft)
        #: the sheet the group was read from, when the tables say
        self.sheet = tt.get("sheet")
        k = self._lookup_key(tt["table"], H, self.grace(wt))
        t, row = tt["table"][k], (tkey, "table", k)

        def foot():
            # F tabulated per row (the slope cases), else the group's constant
            if "F_ft" in t:
                return t["F_ft"], [row + ("F_ft",)]
            return tt["footing_thickness_ft"], [(tkey, "footing_thickness_ft")]

        if wt in ("1", "1a"):
            self.W, self.C, self.B = t["W_ft"], t["C_ft"], t["B_ft"]
            src = {"W": [row + ("W_ft",)], "C": [row + ("C_ft",)],
                   "B": [row + ("B_ft",)]}
            if wt == "1":
                self.T, self.F = t["T_ft"], t["F_ft"]
                self.batter = parse_batter(t["batter"])
                src |= {"T": [row + ("T_ft",)], "F": [row + ("F_ft",)],
                        "batter": [row + ("batter",)]}
            else:                        # 1a: constant vertical stem, no batter
                self.T = tt["stem_thickness_ft"]
                self.F, src["F"] = foot()
                self.batter = 0.0
                src["T"] = [(tkey, "stem_thickness_ft")]
        elif wt == "5":
            # the front face is on the line of layout, flush with the
            # footing's front edge: no toe, the heel the whole width
            self.T = tt["stem_top_thickness_ft"]
            self.F, f_src = foot()
            self.W = t["W_ft"]
            self.batter = parse_batter(t["batter"])
            self.C = 0.0
            self.B = self.W
            src = {"T": [(tkey, "stem_top_thickness_ft")], "F": f_src,
                   "W": [row + ("W_ft",)], "batter": [row + ("batter",)],
                   "B": [row + ("W_ft",)]}
        else:                            # 6a, 6b
            self.T = tt["stem_thickness_ft"]
            self.F = tt["footing_thickness_ft"]
            self.W = t["W_ft"]
            self.batter = 0.0
            if wt == "6a":
                # 8" from the stem's back face to the heel edge
                self.B = self.T + tt["heel_ft"]
                self.C = self.W - self.B
                src = {"B": [(tkey, "stem_thickness_ft"), (tkey, "heel_ft")],
                       "C": [row + ("W_ft",), (tkey, "stem_thickness_ft"),
                             (tkey, "heel_ft")]}
            else:
                # 8" from the footing's front edge to the stem's front face
                self.C = tt["toe_ft"]
                self.B = self.W - self.C
                src = {"C": [(tkey, "toe_ft")],
                       "B": [row + ("W_ft",), (tkey, "toe_ft")]}
            src |= {"T": [(tkey, "stem_thickness_ft")],
                    "F": [(tkey, "footing_thickness_ft")],
                    "W": [row + ("W_ft",)]}
        if self.C < 0.0:
            raise ValueError(f"{tkey} row {k}: W {self.W} is narrower than "
                             f"the stem and heel {self.B}")
        # the slope's limit admits the whole section: a project's change to
        # it routes the elements as modified like any value they read
        src["slope"] = [(tkey, n) for n in self.LIMITS if n in tt]
        self.front = "vertical"          # every type's exposed face
        #: {section attribute: [table paths it was read from]} (M.9): which
        #: of the project's changes to the tables reach which part
        self.sources = src
        #: {table path: (design H, the row key chosen for it)} (M.9): the
        #: build checks the packaged table would choose the same row
        self.rows = {(tkey, "table"): (self.H, k)}

        self.stem_base_thickness = self.T + self.batter * self.H

    @staticmethod
    def loading_case(case) -> int:
        """1, 2 or 3 from an int or its string; anything else refused."""
        if not isinstance(case, bool) and str(case).strip() in ("1", "2", "3"):
            return int(str(case).strip())
        raise ValueError(f"loading case must be 1, 2 or 3, not {case!r}")

    @staticmethod
    def group(wall_type, case) -> str:
        """The table group of a wall type and loading case: type_1a_case_2."""
        return (f"type_{str(wall_type).strip().lower()}_case_"
                f"{WallSection.loading_case(case)}")

    @classmethod
    def grace(cls, wall_type) -> float:
        """The design H a row may be exceeded by before the next one."""
        return cls.ROUNDING_FT if str(wall_type).strip().lower() in \
            cls.NO_GRACE else cls.GRACE_FT

    def _slope_rise(self, tkey, tt, rise):
        if self.case == 1:
            if rise is not None:
                raise ValueError(f"{tkey}: Case 1 is level ground, it takes "
                                 f"no slope rise (got {rise!r})")
            return None
        if isinstance(rise, bool) or not isinstance(rise, (int, float)) \
                or not rise >= 0.0:
            raise ValueError(f"{tkey}: Case {self.case} needs the slope's rise "
                             f"above the gutter or toe of slope, ft >= 0, not "
                             f"{rise!r}")
        rise = float(rise)
        if not any(n in tt for n in self.LIMITS):
            raise ValueError(
                f"{tkey}: Case {self.case} tables give no limit on the slope "
                f"({' or '.join(self.LIMITS)}), so the rise cannot be held "
                f"to the sheet's")
        top = tt.get("max_slope_rise_ft")
        if top is not None and rise > top + 1e-9:
            raise ValueError(f"{tkey}: a slope rising {rise:g} ft is past the "
                             f"case's {top:g} ft (sheet {tt.get('sheet')})")
        top = tt.get("max_retained_height_ft")
        if top is not None and self.H + rise > top + 1e-9:
            raise ValueError(
                f"{tkey}: design H {self.H:g} ft plus a slope rising {rise:g} "
                f"ft retains {self.H + rise:g} ft, past the case's {top:g} ft "
                f"(sheet {tt.get('sheet')})")
        return rise

    @staticmethod
    def _lookup_key(table: dict, H: float, grace: float = GRACE_FT):
        """The key of the nearest tabulated design H at or above the
        requested one, less `grace` (see `_lookup`)."""
        pairs = sorted((float(k), k) for k in table)
        for fk, k in pairs:
            if H <= fk + grace:
                return k
        raise ValueError(
            f"design H {H} ft exceeds the tabulated range {pairs[-1][0]} ft"
            + (f" (+{grace:g} ft grace)" if grace >= 0.5 else ""))

    @classmethod
    def row_key(cls, path, table: dict, H: float):
        """`StructureModel.row_lookup`: the row the family would choose in
        the table at `path` ((group, "table")), with its type's grace."""
        wt = str(path[0]).split("_case_")[0].removeprefix("type_")
        return cls._lookup_key(table, H, cls.grace(wt))

    @staticmethod
    def _lookup(table: dict, H: float, grace: float = GRACE_FT) -> dict:
        """Nearest tabulated design H at or above the requested one.

        The B3-1 to B3-4 sheets note "Design H may be exceeded by 6 in before
        going to the next size", so round UP to the next tabulated size with
        that grace (none for Type 6). Keys may be int or float feet (Type 6
        uses 8-in increments); the original key is preserved.
        """
        return table[WallSection._lookup_key(table, H, grace)]

    # -- section outlines ---------------------------------------------------
    def stem_polygon(self) -> list[tuple[float, float]]:
        H, T, b = self.H, self.T, self.batter
        # vertical front face at x = 0; back face battered (b = 0 => rectangle)
        return [(0.0, 0.0), (0.0, H), (T, H), (T + b * H, 0.0)]

    def footing_polygon(self) -> list[tuple[float, float]]:
        x_toe = -self.C
        x_heel = x_toe + self.W
        return [(x_toe, -self.F), (x_heel, -self.F), (x_heel, 0.0), (x_toe, 0.0)]

    def area_sf(self) -> float:
        return poly_area(self.stem_polygon()) + poly_area(self.footing_polygon())

    def front_face_x(self, y: float) -> float:
        """Horizontal position of the exposed face at height y above top of
        footing: every type's is vertical, on the line of layout."""
        return 0.0


def poly_area(pts: list[tuple[float, float]]) -> float:
    """Shoelace area of a closed 2D polygon (public: the primitives use it too).

    Vertices are shifted to the first point before the sum: on absolute
    State-Plane coordinates the x1*y2 - x2*y1 terms catastrophically cancel
    (the bim/ifc_mesh.mesh_volume lesson; 2.3% measured error on the origin
    job). Area is translation-invariant, so the shift is free insurance for
    any world-coordinate caller."""
    if not pts:
        return 0.0
    x0, y0 = pts[0]
    a = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        a += (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    return abs(a) / 2.0


# ------------------------------------------------------------------ container
class AlignmentModel:
    """The parsed alignment YAML: control line, profile, datum, wall tables.

    `profile` is None when the YAML has no `profile:` block (headwall-class
    structures have none).
    """

    def __init__(self, data: dict) -> None:
        self.data = data
        pl = data["p_line"]
        self.align = Alignment(_resolve_pob(pl), pl["run"], name=pl.get("name", "P"))
        self.profile = Profile(data["profile"]["curves"]) if "profile" in data else None
        self.wall_tables = data.get("caltrans_wall_types", {})
        self._datum = None

    @property
    def datum(self) -> Datum:
        if self._datum is None:
            self._datum = Datum(self.data["datum"]["horizontal"]["epsg"])
        return self._datum

    def wall_section(self, wall_type: int, H: float, case,
                     slope_rise_ft: float | None = None) -> WallSection:
        return WallSection(wall_type, H, self.wall_tables, case, slope_rise_ft)

    def wall(self, name: str) -> dict:
        return self.data["retaining_walls"][name]


def _resolve_pob(pl: dict) -> dict:
    """Return the run's start point, either given directly or derived.

    Two YAML forms are supported:
      pob    - station/northing/easting of the run's first vertex
      anchor - a published coordinate at some station further along the FIRST
               tangent, plus run_start_station; the start is back-computed along
               that tangent's reverse bearing (the bridge-pilot form, anchored on a
               published bearing coordinate when the full alignment is not yet
               transcribed).
    """
    if "pob" in pl:
        return pl["pob"]
    a = pl["anchor"]
    s0 = pl["run_start_station"]
    first = pl["run"][0]
    if first["kind"] != "tangent":
        raise ValueError("anchor form requires the run to start with a tangent")
    az = parse_bearing(first["bearing"])
    n, e = fwd(a["northing"], a["easting"], az + 180.0, a["station"] - s0)
    return {"station": s0, "northing": n, "easting": e}


#: How far (ft) a pob may sit from a real project base before it reads as a
#: local-frame pob: the gate's local-coordinate limit
#: (gate.LOCAL_COORD_LIMIT_FT); keep the two equal
POB_FAR_FT = 100_000.0


def check_pob_survey(pob: dict, ctx, where: str) -> None:
    """Refuse, once, a pob given in the local frame under a real base.

    A pob is survey (State Plane) coordinates, as the bridge's is; to_model
    makes the plan local to the base. A {0, 0} pob under a State Plane base
    puts the structure at the zone's origin, which the gate refuses slice by
    slice as survey coordinates baked into the geometry - the opposite of
    the fix. A base at 0, 0 is a local model, where any pob is."""
    be = float(getattr(ctx, "base_e", 0.0) or 0.0)
    bn = float(getattr(ctx, "base_n", 0.0) or 0.0)
    if be == 0.0 and bn == 0.0:
        return
    n, e = float(pob["northing"]), float(pob["easting"])
    d = math.hypot(n - bn, e - be)
    if d > POB_FAR_FT:
        raise ValueError(
            f"{where}: the alignment pob (northing {n:.1f}, easting {e:.1f}) "
            f"is {d:,.0f} ft from the project base. The pob is survey (State "
            "Plane) coordinates, as the bridge's is; {northing: 0, easting: "
            "0} is the local frame, and a pob with its northing and easting "
            "swapped is as far off. Give the pob in the CRS: the base point "
            f"is northing {bn:.1f}, easting {be:.1f}.")


def load(path: Path | str) -> AlignmentModel:
    """Parse an alignment YAML. The path is REQUIRED — no module-level default."""
    with open(path, "r", encoding="utf-8") as fh:
        return AlignmentModel(yaml.safe_load(fh))
