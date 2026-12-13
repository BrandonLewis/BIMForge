"""Wingwall reinforcement bar-schedule generator (Caltrans D86 warped; D85
Type E places its bars in wingwall_type_e). Each bar's LENGTH is a scalar -- its geometry run (from the family's
own wingwall parameters) plus RebarBuilder hook/lap allowances -- and is built
as a straight `Bar` so `Bar.length` equals that scalar exactly; weight =
length x plf (BAR_PROPS). 3D bent-bar solids are out of scope (spec s3); the
scalar length is exact for the LB pay quantity and the BBS.
"""
from __future__ import annotations

import math

from bimforge.author.box_section import parse_bar_spec
from bimforge.author.primitives import RebarBuilder, bar_stations
from bimforge.author.wingwall_steel import parse_bar_total


def _straight_bar(rb: RebarBuilder, mark: str, host: str, length: float,
                  shape: str = "straight"):
    """A mark whose centreline is a straight run of `length` ft (hooks/laps are
    already folded into `length`)."""
    return rb.bar(mark, host, [(0.0, 0.0, 0.0), (0.0, 0.0, length)], shape)


def _slope_ratio(slope: str) -> float:
    """'1.5:1' -> 1.5 (horizontal run per 1 vertical)."""
    h, v = slope.split(":")
    return float(h) / float(v)


def warped_bars(hw: dict, wall_row: dict, beam_region: dict,
                cover_in: float = 2.0) -> list:
    """D86 warped wingwall: FRONT face verticals up the battered face
    (length = along-face warped height + embed + hook), REAR face verticals up
    the near-vertical face, and the stiffening-beam longitudinal bars."""
    name = hw["name"]
    L = float(hw["length_ft"])
    F = float(hw["foot_t_ft"])
    h_max = float(hw["wall_h_ft"]) + 0.5   # stem is 6" taller than culvert wall H at the culvert (matches R19 WarpedStem geometry)
    h_min = float(hw["min_h_ft"])
    s = _slope_ratio(hw["face_slope"])
    face_factor = math.sqrt(1.0 + s * s)

    def h_at(x: float) -> float:
        return h_max + (h_min - h_max) * (x / L)

    out = []
    for mark, spec, factor in (("front", wall_row["front"], face_factor),
                               ("rear", wall_row["rear"], 1.0)):
        size, sp_in = parse_bar_spec(spec)
        rb = RebarBuilder(size=size, cover_in=cover_in, spacing_in=sp_in)
        for x in bar_stations(0.0, L, sp_in / 12.0):
            _straight_bar(rb, mark, f"{name} {mark} face",
                          h_at(x) * factor + F + rb.hook, "L")
        out += rb.bars

    n_beam, beam_size = parse_bar_total(beam_region["total"])
    rbm = RebarBuilder(size=beam_size, cover_in=cover_in, spacing_in=12.0)
    for _ in range(n_beam):
        _straight_bar(rbm, "beam", f"{name} beam", L + 2 * rbm.hook, "straight")
    out += rbm.bars
    return out


def minor_bars(hw: dict, cover_in: float = 2.0) -> list:
    """The warped wall's minor bars: D86A Section C-C's "#4 x 5'-0 DOWELS @ 12
    Ctrs" and "#4 SPACERS @ 12" along the wall length. D85 Type E has
    neither."""
    name = hw["name"]
    L = float(hw["length_ft"])
    out = []
    rd = RebarBuilder(size=4, cover_in=cover_in, spacing_in=12.0)
    for _ in bar_stations(0.0, L, 1.0):
        _straight_bar(rd, "dowel", f"{name} dowel", 5.0, "straight")
    rs = RebarBuilder(size=4, cover_in=cover_in, spacing_in=12.0)
    for _ in bar_stations(0.0, L, 1.0):
        _straight_bar(rs, "spacer", f"{name} spacer", float(hw["stem_t_ft"]), "straight")
    return rd.bars + rs.bars


def wingwall_bars(hw: dict, steel, cover_in: float = 2.0) -> list:
    """All bars for a warped wingwall (WingwallSteel `steel`)."""
    kind = hw["kind"]
    if kind == "warped":
        h = float(hw["wall_h_ft"])
        wall = steel.warped_wall(h, hw["face_slope"])
        beam = steel.beam_region(float(hw["length_ft"]), h)
        bars = warped_bars(hw, wall, beam, cover_in)
    else:
        return []
    return bars + minor_bars(hw, cover_in)
