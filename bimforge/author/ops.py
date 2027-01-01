"""Kernel-level drawing/section operations (spec §4 'kernel ops').

* station_line — draw an author Alignment into a DXF modelspace as a
  polyline with station ticks and labels (shared vocabulary with
  `est-sheets layout`, which draws CHORD alignments; this one is exact).
* wingwall_section — a WallSection consumer producing the (footing, stem)
  prisms for one station range, for scripts that want wall slices without
  the standard-plan family's full run machinery.
"""
from __future__ import annotations

from bimforge.cad.formats import station as fmt_station


def station_line(msp, align, s0: float, s1: float, *, step: float = 2.0,
                 tick_interval: float = 100.0, tick_len: float = 5.0,
                 layer: str = "C-ROAD-CNTR", text_h: float = 3.0) -> int:
    """Draw the alignment centreline s0..s1 with ticks+labels; returns the
    entity count drawn. Coordinates land as (E, N) = (x, y), the DXF rule."""
    if layer not in msp.doc.layers:
        msp.doc.layers.add(layer)
    pts = [(e, n) for n, e, _s in align.densify(s0, s1, step)]
    msp.add_lwpolyline(pts, dxfattribs={"layer": layer})
    drawn = 1
    s = s0 - (s0 % tick_interval) + tick_interval if s0 % tick_interval else s0
    while s <= s1 + 1e-6:
        (nl, el_) = align.station_offset(s, tick_len / 2.0, "Lt")
        (nr, er) = align.station_offset(s, tick_len / 2.0, "Rt")
        msp.add_line((el_, nl), (er, nr), dxfattribs={"layer": layer})
        t = msp.add_text(fmt_station(s), height=text_h,
                         dxfattribs={"layer": layer})
        t.set_placement((er, nr))
        drawn += 2
        s += tick_interval
    return drawn


def wingwall_section(align, tables, wall_type: int, H: float,
                     s0: float, s1: float, front: str,
                     ft_top: float, *, case, slope_rise_ft=None, ctx=None):
    """(footing Prism, stem) for one wall slice at design H, in B3 loading
    `case` (1, 2 or 3; a slope case with its `slope_rise_ft`). The stem is
    a Prism, or a BatteredSlice where the section is battered: its front
    face plumb, its back face leaning from T to T + batter x H.

    With the project's `ctx` the slice is in the model frame, as
    standard-plan builds one: `ft_top` is an elevation and becomes z =
    ft_top - base_h, and the plan is x east, y north, local to the base
    (`to_model`). Without one the plan is the alignment's survey (northing,
    easting) and `ft_top` is used as given: a frame no emitter reads, so a
    script that emits the prisms passes its ctx."""
    from bimforge.author.alignment import WallSection
    from bimforge.author.primitives import BatteredSlice, Prism
    from bimforge.author.sweep import to_model, to_model_elev
    ws = WallSection(wall_type, H, tables, case, slope_rise_ft)
    back = "Rt" if str(front).upper().startswith("L") else "Lt"

    def at(station, offset, side):
        n, e = align.station_offset(station, offset, side)
        return (n, e) if ctx is None else to_model(ctx, n, e)[:2]
    if ctx is not None:
        ft_top = to_model_elev(ctx, ft_top)
    foot = [at(s0, ws.C, front), at(s1, ws.C, front),
            at(s1, ws.B, back), at(s0, ws.B, back)]
    th = ws.T + ws.batter * H / 2.0
    name = f"wingwall stem {fmt_station(s0)}"
    if ws.batter:
        stem = BatteredSlice(
            name, [at(s, 0.0, front) for s in (s0, s1)],
            [at(s, ws.T, back) for s in (s0, s1)],
            [at(s, ws.T + ws.batter * H, back) for s in (s0, s1)],
            ft_top, ft_top + H, dims_ft=(s1 - s0, th), ifc="IfcWall")
    else:
        stem = Prism(name, [at(s0, 0.0, front), at(s1, 0.0, front),
                            at(s1, th, back), at(s0, th, back)],
                     ft_top, ft_top + H, dims_ft=(s1 - s0, th), ifc="IfcWall")
    return (Prism(f"wingwall footing {fmt_station(s0)}", foot,
                  ft_top - ws.F, ft_top, dims_ft=(s1 - s0, ws.W),
                  ifc="IfcFooting"),
            stem)
