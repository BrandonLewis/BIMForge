"""Caltrans D89 pipe-headwall reinforcement, each bar drawn (D89A and D89B:
the Typical Section, Section A-A, the plan views of the stem wall and the
footing, the REINFORCEMENT MODIFICATION detail and Note 4). The sheet's
"Reinf LB/LF" stays in the pack as a check on these, not as the quantity:
it "does not include added diagonals and does not consider pipe occupancy".

Faces are (u, z): u along a leg, z up from the top of footing. Cover is the
sheet's: 2" clear (Typ), 3" clear at the footing's bottom. Where D89 gives
no length, each is the drawn shape held to that cover, as follows (the
interpretations the user chose are marked so):

Stem, each leg (the main leg and an "L" headwall's return):
- `c` (the earth face, the row's "c" size and spacing): from 2" under the
  top, down the earth face, bent (R = 9", not deducted) along the footing's
  bottom 3" up to 2" off the toe: (Hs - 2") + (F - 3") + (C + T - 4").
- `front_vert` (#4 @ 12, the front face): 2" under the top to 3" over the
  footing's bottom, straight (no hook drawn).
- `horizontal` (#4 @ 12, each face): rows at 12 from 2" over the top of
  footing to 2" under the top, each the leg's length less 2" an end.
- `top_long` (#5 Tot 3 along the top of wall): the wall's length less 2" an
  end.
- `corner` (an "L" headwall's #4 corner bars, 2'-0" legs): one a row.
Hs is the stem's height, design H plus the 1'-0" the sheet's quantities
include above it.

Footing, each leg (the user: #4 @ 12 each way on the bottom; the row's "d"
bars and #4 @ 12 longitudinals on top):
- `footing_bottom` #4 @ 12 across W and along the leg; `d` across W on top;
  `footing_top_long` #4 @ 12 along the leg. Each run less 2" an end.

At each opening (the main leg's):
- the `c`, `front_vert` and `horizontal` bars it crosses (grown by 2") are
  cut there, every piece its own bar.
- `note4_vert`, `note4_horiz` (Note 4: "additional reinforcement equivalent
  to half the interrupted main reinforcement", each side, bundled): at each
  opening, half the bars of each set it cuts (rounded up) each side of it,
  each a full replacement
  (the user) for the bar it stands in for: a `c` or a front #4 the full
  height, a horizontal the leg's full length.
- `diagonal` ("4-#4 bars Ea face"): the sides of a diamond standing 1'-0"
  off the opening (from the center, the opening's support at 45 degrees
  plus 1'-0"), each its side's length plus a development length past each
  crossing (the user; ACI's simplified l_d, #4 20 in).
- `hoop` ("2-#6", hoops: the user): round the opening at 2" outside it, its
  perimeter plus ACI's simplified Class B lap (39 in for #6 at D89's f'c
  3,600 and fy 60,000).
"""
from __future__ import annotations

import math

from bimforge.author.box_section import parse_bar_spec
from bimforge.author.opening_cut import (class_b_lap_ft, cut_run,
                                         ellipse_perimeter)
from bimforge.author.primitives import BAR_PROPS, RebarBuilder, bar_stations

#: D89's notes: fy = 60,000 psi, f'c = 3,600 psi
FC_PSI, FY_PSI = 3600.0, 60000.0
#: "2" Clr Typ", and 3" at the footing's bottom
COVER_FT, BOTTOM_COVER_FT = 2.0 / 12.0, 3.0 / 12.0
#: the stem's #4 @ 12 (front verticals, horizontals), the footing's, and the
#: diagonals' size
BAR4, SP12 = 4, 1.0
#: "#5, Tot 3 along top of wall"
TOP_LONG = (5, 3)
#: an "L" headwall's #4 corner bars: 2'-0" legs
CORNER_LEG_FT = 2.0
#: "4-#4 bars Ea face", "1'-0" Typ" off the opening
DIAGONALS_PER_FACE, DIAGONAL_OFFSET_FT = 4, 1.0
#: "2-#6"
HOOPS = (6, 2)


def development_ft(size: int, fy_psi: float = FY_PSI,
                   fc_psi: float = FC_PSI) -> float:
    """ACI 318's simplified tension development length, ft (every factor
    1.0): fy / (25 sqrt(f'c)) db for #6 and smaller, / 20 above."""
    db_in = BAR_PROPS[size][0]
    return fy_psi / ((25.0 if size <= 6 else 20.0) * math.sqrt(fc_psi)) \
        * db_in / 12.0


def _bar(rb, mark, length, shape="straight"):
    rb.bar(mark, "headwall", [(0.0, 0.0, 0.0), (0.0, 0.0, length)], shape)


def _builder(size, spacing_ft=SP12):
    return RebarBuilder(size=size, cover_in=COVER_FT * 12.0,
                        spacing_in=spacing_ft * 12.0)


def _spaced(spec: str):
    """("#5@9") -> (size, spacing ft)."""
    size, sp_in = parse_bar_spec(spec)
    return int(size), float(sp_in) / 12.0


def _opening_support(o) -> float:
    """The opening's distance from its center to a tangent line at 45 deg:
    an ellipse's sqrt((a^2 + b^2) / 2); an arch's, its span x rise box's
    (a + b) / sqrt 2 about the box's center (CMP arch: "similar")."""
    if o.flat_invert:
        return (o.a + o.b / 2.0) / math.sqrt(2.0)
    return math.sqrt((o.a ** 2 + o.b ** 2) / 2.0)


def _hoop_ft(o, c) -> float:
    if o.flat_invert:
        return ellipse_perimeter(o.a + c, o.b + c) / 2.0 + 2.0 * (o.a + c)
    return ellipse_perimeter(o.a + c, o.b + c)


def leg_bars(length: float, sec, openings=(), *, main: bool = True) -> list:
    """The bars of one leg (the main leg, or an "L" headwall's return) of a
    HeadwallSection `sec`, its openings (opening_cut.Opening, the main leg's
    alone) cut through it."""
    c, cb = COVER_FT, BOTTOM_COVER_FT
    Hs, F, T, C, W = sec.stem_height, sec.F, sec.T, sec.C, sec.W
    out: list = []
    c_size, c_sp = _spaced(sec.bars["c"])
    d_size, d_sp = _spaced(sec.bars["d"])
    foot_drop = F - cb                  # the top of footing to 3" over its bottom
    toe_leg = C + T - 2.0 * c

    def z_spans(u):
        return [o.z_span(u, c) for o in openings]

    def u_spans(z):
        return [o.u_span(z, c) for o in openings]

    # verticals: the earth face's "c", the front's #4, cut at the openings;
    # each opening's count of the bars it cuts, for its Note 4 bars
    cut = {"c": [0] * len(openings), "front_vert": [0] * len(openings)}
    for mark, size, sp in (("c", c_size, c_sp), ("front_vert", BAR4, SP12)):
        rb = _builder(size, sp)
        for u in bar_stations(c, length - c, sp):
            spans = z_spans(u)
            for i, s in enumerate(spans):
                if s is not None and s[0] < Hs - c and s[1] > -foot_drop:
                    cut[mark][i] += 1
            for lo, hi in cut_run(-foot_drop, Hs - c, spans):
                foot = toe_leg if (mark == "c" and lo <= -foot_drop) else 0.0
                _bar(rb, mark, hi - lo + foot, "L" if foot else "straight")
        out += rb.bars
    # horizontals, each face, cut at the openings
    rh = _builder(BAR4)
    rows = bar_stations(c, Hs - c, SP12)
    cut_rows = [0] * len(openings)
    for z in rows:
        spans = u_spans(z)
        for i, s in enumerate(spans):
            if s is not None and s[0] < length - c and s[1] > c:
                cut_rows[i] += 1
        for _ in range(2):
            for lo, hi in cut_run(c, length - c, spans):
                _bar(rh, "horizontal", hi - lo)
    out += rh.bars
    if main:
        size, count = TOP_LONG
        rt = _builder(size)
        for _ in range(count):
            _bar(rt, "top_long", length - 2.0 * c)
        out += rt.bars
    else:
        rc = _builder(BAR4)
        for _ in rows:
            _bar(rc, "corner", 2.0 * CORNER_LEG_FT, "L")
        out += rc.bars
    # the footing: #4 @ 12 each way on the bottom, "d" and #4 @ 12 on top
    across, along = W - 2.0 * c, length - 2.0 * c
    rf = _builder(BAR4)
    for _ in bar_stations(c, length - c, SP12):
        _bar(rf, "footing_bottom", across)
    for _ in bar_stations(c, W - c, SP12):
        _bar(rf, "footing_bottom", along)
    out += rf.bars
    rd = _builder(d_size, d_sp)
    for _ in bar_stations(c, length - c, d_sp):
        _bar(rd, "d", across)
    out += rd.bars
    rl = _builder(BAR4)
    for _ in bar_stations(c, W - c, SP12):
        _bar(rl, "footing_top_long", along)
    out += rl.bars
    if not openings:
        return out
    # Note 4: at each opening, half the bars of each set it cuts each side
    # of it, full replacements
    full_c = (Hs - c) + foot_drop + toe_leg
    full_front = (Hs - c) + foot_drop

    def each_side(counts):
        return sum(2 * math.ceil(n / 2) for n in counts)

    rn = _builder(c_size, c_sp)
    for _ in range(each_side(cut["c"])):
        _bar(rn, "note4_vert", full_c, "L")
    out += rn.bars
    rn4 = _builder(BAR4)
    for _ in range(each_side(cut["front_vert"])):
        _bar(rn4, "note4_vert", full_front)
    for _ in range(2 * each_side(cut_rows)):               # each face
        _bar(rn4, "note4_horiz", along)
    out += rn4.bars
    # each opening's diagonals and hoops
    ld4 = development_ft(BAR4)
    lap6 = class_b_lap_ft(HOOPS[0], FY_PSI, FC_PSI)
    rg = _builder(BAR4)
    rp = _builder(HOOPS[0])
    for o in openings:
        side = 2.0 * (_opening_support(o) + DIAGONAL_OFFSET_FT)
        for _ in range(2 * DIAGONALS_PER_FACE):
            _bar(rg, "diagonal", side + 2.0 * ld4)
        for _ in range(HOOPS[1]):
            _bar(rp, "hoop", _hoop_ft(o, c) + lap6, "profiled")
    out += rg.bars + rp.bars
    return out
