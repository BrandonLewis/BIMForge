"""Caltrans D90 headwall reinforcement: wall verticals + footing bars (sizes/
spacing per the B3 Type-1 reference), the pipe-distribution bars (#6 typical,
schedule-driven) around a CONCRETE (RC) pipe opening only (metal pipe uses
manufacturer hook bolts, not rebar), and wingwall verticals. Weight-only bars
for the LB pay quantity + BBS,
matching the R23 wingwall/barrier precedent (same RebarBuilder/bar_stations/Bar
machinery).

Each bar's LENGTH is a scalar -- its geometry run plus RebarBuilder hook
allowances -- built as a straight `Bar` so `Bar.length` equals that scalar
exactly; weight = length x plf (BAR_PROPS). 3D bent-bar solids are out of scope
here (mirrors wingwall_rebar); the scalar length is exact for the LB pay
quantity and the BBS.

At the pipe (D90's Elevation, Sections C-C and D-D, Note 6), each bar drawn,
its length from the drawn geometry held to cover c where D90 gives none:

- `wall_vert`: each vertical the opening (grown by c) crosses is cut there,
  every piece its own bar, the one on the footing keeping its hook; Type C's
  notch leaves only that one.
- `wall_vert_add` (Note 6): "additional vertical bars bent into footing,
  equivalent to half of the cut-off main bars", each side: ceil(cut / 2) a
  side, the wall verticals' size, wall height plus hook. Types A, B and C.
- `pipe_dist`, an RC pipe's: Types A and B, "2-#6 O" (the schedule's count
  and size), hoops round the opening at c outside it, the ellipse's perimeter
  (a circle, square to the wall) plus ACI's simplified Class B lap
  (opening_cut.class_b_lap_ft; D90's f'c and fy, its DESIGN notes); Type C,
  "#6 BARS FOR RC PIPES, Tot 2", verticals beside the pipe from c over the
  footing's bottom to c under the wall's top, hooked at the top.
- `pipe_top_long` and `pipe_top_stirrup`, Types A and B (Section C-C, over
  the pipe): #8 Tot 6 on the front face, #6 Tot 6 on the back, #4 stirrups
  @ 12, 2 (band - 2c) + (T - 2c), band the wall over the pipe's outside
  crown; the longitudinals run half the pipe's outside diameter past each
  side of the opening (the Elevation), clipped at the panel's end, the #8s
  lapping 18" into a wing there (Section A-A), a free end otherwise c short
  of it; the stirrups along the same run at 12.
- `pipe_bottom_long`, Types A and B (Section D-D, under the pipe): #6 @ 12
  each face, rows from c over the top of footing to c under the outside
  invert, along the same run.
"""
from __future__ import annotations

import math

from bimforge.author.opening_cut import (class_b_lap_ft, cut_run,
                                         ellipse_perimeter)
from bimforge.author.primitives import RebarBuilder, bar_stations

#: D90's DESIGN notes: f'c = 3,600 psi, fy = 60,000 psi
FC_PSI, FY_PSI = 3600.0, 60000.0
#: Section C-C's bars over the pipe: (size, count) front and back, and the
#: stirrups' size and spacing
PIPE_TOP_LONG = ((8, 6), (6, 6))
PIPE_TOP_STIRRUP = (4, 12.0)
#: Section A-A: the #8s lap 18" (Typ) into the wing
PIPE_TOP_LAP_FT = 1.5
#: Section D-D's bars under the pipe: #6 @ 12 each face
PIPE_BOTTOM_LONG = (6, 12.0)


def _straight_bar(rb: RebarBuilder, mark: str, host: str, length: float,
                  shape: str = "straight"):
    """A mark whose centreline is a straight run of `length` ft (hooks/laps are
    already folded into `length`)."""
    return rb.bar(mark, host, [(0.0, 0.0, 0.0), (0.0, 0.0, length)], shape)


def headwall_bars(wall_length: float, wall_h: float, footing_w: float,
                  pipe: dict, wingwalls: list, schedule: dict,
                  cover_in: float = 2.0, *, opening, wall_t: float,
                  footing_t: float, type_c: bool = False,
                  wing_ends: tuple = (False, False)) -> list:
    """All reinforcing bars for a D90 headwall + its wingwalls.

    R25 puts the headwall and both wingwalls on ONE continuous toe/heel
    footing, so the reinforcing covers the wingwall footings and the corner
    joints as well.

    Marks: `wall_vert` (panel verticals @spacing, length = `wall_h`, top of
    footing to top of wall, + hook),
    `footing` (transverse bars @spacing, full footing width `footing_w`, run
    under the headwall AND stationed along each wingwall leg so the whole
    continuous footing is covered -- size/spacing from `schedule["footing"]`),
    `pipe_dist` (distribution bars -- #6 typical, schedule-driven -- around an
    RC pipe opening, exactly `count` of them, ZERO for a metal/CMP pipe which
    uses manufacturer hook bolts), `wing_vert` (one set of verticals per
    wingwall, length = `wall_h` + hook), `corner` (top & bottom bars at each
    headwall<->wingwall footing joint -- exactly 4 per corner (2 top + 2
    bottom), one corner per wingwall, `schedule["footing"]` size, each
    developed across the footing width so length = `footing_w`), and
    `wall_dowel` (wall/wingwall verticals dowelled/hooked into the footing --
    `schedule["wall_vert"]` size/spacing, one dowel per `wall_vert` station and
    one per `wing_vert` station, length = a nominal 2 ft lap plus the builder's
    hook allowance = `2.0 + rb.hook`).

    An unrecognized pipe `material` raises ValueError rather than silently
    falling through to the no-rebar branch and under-counting pay steel.

    `opening` is the pipe as the panel cuts it (opening_cut.Opening, its
    outside, skew-widened), `wall_t` the panel's top thickness T,
    `footing_t` the footing's F, `type_c` D90's Type C wall (notched), and
    `wing_ends` whether a wing meets the panel's (left, right) end. The bars
    at the pipe are the module docstring's.
    """
    out: list = []
    c = cover_in / 12.0

    # wall verticals along the panel length, cut at the opening less cover
    wv = schedule["wall_vert"]
    r = RebarBuilder(size=int(wv["size"]), cover_in=cover_in,
                     spacing_in=float(wv["spacing_in"]))
    n_cut = 0
    for u in bar_stations(0.0, wall_length, float(wv["spacing_in"]) / 12.0):
        span = opening.z_span(u, c)
        if span is not None and span[0] < wall_h and span[1] > 0.0:
            n_cut += 1
        for lo, hi in cut_run(0.0, wall_h, [span]):
            if lo <= 0.0:
                _straight_bar(r, "wall_vert", "headwall panel", hi + r.hook,
                              "L")
            else:
                _straight_bar(r, "wall_vert", "headwall panel", hi - lo)
    out += r.bars
    # Note 6: each side, half the cut verticals, bent into the footing
    ra = RebarBuilder(size=int(wv["size"]), cover_in=cover_in,
                      spacing_in=float(wv["spacing_in"]))
    for _ in range(2 * math.ceil(n_cut / 2)):
        _straight_bar(ra, "wall_vert_add", "pipe opening", wall_h + ra.hook,
                      "L")
    out += ra.bars

    # footing transverse bars -- under the headwall AND along each wingwall leg
    # (R25: one continuous toe/heel footing). Same size/spacing throughout.
    fb = schedule["footing"]
    fb_sp = float(fb["spacing_in"]) / 12.0
    rf = RebarBuilder(size=int(fb["size"]), cover_in=cover_in,
                      spacing_in=float(fb["spacing_in"]))
    for _ in bar_stations(0.0, wall_length, fb_sp):
        _straight_bar(rf, "footing", "headwall footing", footing_w)
    for i, ww in enumerate(wingwalls, start=1):
        for _ in bar_stations(0.0, float(ww["length_ft"]), fb_sp):
            _straight_bar(rf, "footing", f"wingwall {i} footing", footing_w)
    out += rf.bars

    # corner bars -- top & bottom at each headwall<->wingwall footing joint.
    # Exactly 4 per corner (2 top + 2 bottom), one corner per wingwall. Same
    # size as the footing run; each developed across the footing width.
    for i, ww in enumerate(wingwalls, start=1):
        rc = RebarBuilder(size=int(fb["size"]), cover_in=cover_in,
                          spacing_in=float(fb["spacing_in"]))
        for _ in range(4):
            _straight_bar(rc, "corner", f"corner {i}", footing_w)
        out += rc.bars

    # pipe-distribution bars -- RC (concrete) pipe only; metal pipe uses
    # manufacturer hook bolts, not rebar. Fail loud on an unrecognized
    # material rather than silently under-counting pay steel.
    material = str(pipe.get("material", "rc")).strip().lower()
    RC = {"rc", "rcp", "concrete"}
    METAL = {"metal", "cmp", "steel"}
    if material in RC:
        pd = schedule["pipe_dist"]
        size = int(pd["size"])
        rp = RebarBuilder(size=size, cover_in=cover_in, spacing_in=12.0)
        for _ in range(int(pd["count"])):
            if type_c:
                # verticals beside the pipe, footing to top, hooked at the top
                _straight_bar(rp, "pipe_dist", "pipe opening",
                              (footing_t - c) + (wall_h - c) + rp.hook, "L")
            else:
                # hoops round the opening at cover outside it, lapped
                _straight_bar(rp, "pipe_dist", "pipe opening",
                              ellipse_perimeter(opening.a + c, opening.b + c)
                              + class_b_lap_ft(size, FY_PSI, FC_PSI),
                              "profiled")
        out += rp.bars
    elif material not in METAL:
        raise ValueError(
            f"pipe material {material!r} not recognized "
            f"(expected one of {sorted(RC | METAL)})")
    # metal -> no distribution bars (manufacturer hook bolts)

    if not type_c:
        out += _over_and_under(opening, wall_length, wall_h, wall_t, c,
                               cover_in, wing_ends)

    # wingwall verticals -- one set per wingwall
    wg = schedule["wing_vert"]
    for i, ww in enumerate(wingwalls, start=1):
        rw = RebarBuilder(size=int(wg["size"]), cover_in=cover_in,
                          spacing_in=float(wg["spacing_in"]))
        for _ in bar_stations(0.0, float(ww["length_ft"]),
                              float(wg["spacing_in"]) / 12.0):
            _straight_bar(rw, "wing_vert", f"wingwall {i}",
                          wall_h + rw.hook, "L")
        out += rw.bars

    # wall dowels -- wall/wingwall verticals hooked into the footing. Sized like
    # the wall verticals; one dowel per wall_vert station and one per wing_vert
    # station. Length = nominal 2 ft lap + the builder's hook allowance.
    rd = RebarBuilder(size=int(wv["size"]), cover_in=cover_in,
                      spacing_in=float(wv["spacing_in"]))
    dowel_len = 2.0 + rd.hook
    for _ in bar_stations(0.0, wall_length, float(wv["spacing_in"]) / 12.0):
        _straight_bar(rd, "wall_dowel", "headwall footing", dowel_len, "L")
    for i, ww in enumerate(wingwalls, start=1):
        for _ in bar_stations(0.0, float(ww["length_ft"]),
                              float(wv["spacing_in"]) / 12.0):
            _straight_bar(rd, "wall_dowel", f"wingwall {i} footing",
                          dowel_len, "L")
    out += rd.bars

    return out


def _over_and_under(opening, wall_length, wall_h, wall_t, c, cover_in,
                    wing_ends) -> list:
    """Sections C-C and D-D: the longitudinals over and under the pipe and
    the stirrups over it (the module docstring)."""
    half = opening.b                        # half the outside diameter
    lo = opening.cu - opening.a - half
    hi = opening.cu + opening.a + half
    # an end that reaches the panel's end, or comes within cover of it,
    # is clipped there: it laps into a wing, else stops cover short of the
    # panel's end (a run landing exactly on the end is clipped too)
    clip_lo, clip_hi = lo <= c, hi >= wall_length - c

    def run(lap_ft):
        """The run's length, each clipped end lapping `lap_ft` into its
        wing or held to cover at a bare end."""
        a = (-lap_ft if wing_ends[0] else c) if clip_lo else lo
        b = (wall_length + lap_ft if wing_ends[1] else wall_length - c) \
            if clip_hi else hi
        return b - a

    out: list = []
    for (size, count), lap in zip(PIPE_TOP_LONG, (PIPE_TOP_LAP_FT, 0.0)):
        rl = RebarBuilder(size=size, cover_in=cover_in, spacing_in=12.0)
        for _ in range(count):
            _straight_bar(rl, "pipe_top_long", "over pipe", run(lap))
        out += rl.bars
    size, sp_in = PIPE_TOP_STIRRUP
    band = wall_h - (opening.cz + opening.b)
    rs = RebarBuilder(size=size, cover_in=cover_in, spacing_in=sp_in)
    # the stirrups stay in the panel, inside cover at either end
    for _ in bar_stations(max(lo, c), min(hi, wall_length - c),
                          sp_in / 12.0):
        _straight_bar(rs, "pipe_top_stirrup", "over pipe",
                      2.0 * (band - 2.0 * c) + (wall_t - 2.0 * c), "U")
    out += rs.bars
    size, sp_in = PIPE_BOTTOM_LONG
    rows = bar_stations(c, (opening.cz - opening.b) - c, sp_in / 12.0)
    rb = RebarBuilder(size=size, cover_in=cover_in, spacing_in=sp_in)
    for _ in range(2 * len(rows)):          # each face
        _straight_bar(rb, "pipe_bottom_long", "under pipe", run(0.0))
    out += rb.bars
    return out


#: D90 Section F-F: the cutoff wall's "#4 U @ 12" and "ADDITIONAL #4 BARS"
CUTOFF_BAR_SIZE, CUTOFF_U_SPACING_IN = 4, 12.0
#: the additional #4s: three levels, each face (the elevation's #4 leader
#: on three lines; F-F's six dots, two inside the footing)
CUTOFF_LONG_COUNT = 6


def cutoff_bars(wall_length: float, y0: float, y1: float, footing_t: float,
                depth: float, cover_in: float = 2.0) -> list:
    """Section F-F's cutoff wall bars, "in addition to regular wall Reinf",
    each placed in the headwall's frame (x along the wall, y across it, z up
    from the top of footing): the cutoff runs y0 to y1 under the footing,
    its bottom `depth` (4'-0") below the top of footing.

    Neither bar is dimensioned, so each is the drawn shape held to cover
    `c`. F-F draws the U's legs up through the footing to just under its
    top, so a U runs from c under the top of footing, down each face of the
    cutoff, across its bottom: one at each 12 in station along the wall,
    the stations spread between the bars' covered limits. The six
    additional #4s run the wall's length less c each end, inside the U's
    legs at F-F's three levels: in the U's bottom corners, one cover over
    the footing's bottom (the pair F-F draws inside the footing), and
    midway between."""
    c = cover_in / 12.0
    out: list = []
    ru = RebarBuilder(size=CUTOFF_BAR_SIZE, cover_in=cover_in,
                      spacing_in=CUTOFF_U_SPACING_IN)
    a = ru.axis_drop
    ya, yb, zb = y0 + a, y1 - a, -depth + a
    for x in bar_stations(a, wall_length - a, CUTOFF_U_SPACING_IN / 12.0):
        ru.bar("cutoff_stirrup", "cutoff wall",
               [(x, ya, -c), (x, ya, zb), (x, yb, zb), (x, yb, -c)], "U")
    out += ru.bars
    rl = RebarBuilder(size=CUTOFF_BAR_SIZE, cover_in=cover_in,
                      spacing_in=CUTOFF_U_SPACING_IN)
    inset = (ru.db + rl.db) / 2.0             # inside the U, touching it
    z_low = zb + inset
    z_high = -footing_t + c + rl.db / 2.0
    levels = (z_low, (z_low + z_high) / 2.0, z_high)
    for z in levels:
        for y in (ya + inset, yb - inset):
            rl.bar("cutoff_long", "cutoff wall",
                   [(c, y, z), (wall_length - c, y, z)], "straight")
    out += rl.bars
    return out
