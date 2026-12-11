"""Caltrans D85 Type E stepped wingwall (single box culvert), concrete and bars.

The sheet's Type E is not a cantilever on a footing. Both walls stand on the
box's invert slab extended as an apron ("T3 + 1"" deep, Half Section A-A).
Their tops step down at 1 1/2:1, each step rising 1'-0" to 1'-6" ("SLOPE
1 1/2:1 OR AS DIRECTED BY ENGINEER STEPS VARIABLE 1'-0" TO 1'-6""). A 1'-0"
cutoff wall, 4'-0" deep from the apron top, crosses the end, and runs "BACK 2
STEPS" under each wall, 1'-0" wide off the wall's outside face (A-A's end
elevation). There are no dowels and no spacers on D85 Type E.

Frame, feet: x runs out from the box end (x = 0, the parapet face) to the
wall's end (x = L); y crosses from the left wall's outside face (y = 0) to
the right wall's (y = W = S + 2 T2); z is up from the apron top, which
matches the box's invert ("MATCH INSIDE FACE OF RCB").

Every mark is its own placed bar, on a centreline that stays inside the
concrete at cover. Each is taken as drawn on D85, with these exceptions:
- the k U's slab embed and second leg are spec inputs (`k_embed_ft`,
  `k_leg_ft`), as the sheet dimensions neither;
- the L bars' and the outside "#5 ALONG TOP OF WALL" bars' upper end runs
  through the D82 parapet (1'-0" wide at the box end, "h = s/a, 1'-0" Min")
  to its far face less cover, then a standard 90 hook down (D85 Note 3: "For
  parapet details not shown, see Standard Plan D82");
- the spacing between the L bars across the slope (`L_spacing_in`), the n
  bars' turn-up into each wall (`n_leg_ft`) and the cutoff's hairpin legs
  (`hairpin_leg_ft`) are spec inputs, as the sheet draws them without a
  dimension;
- D85 gives no wall-face cover: the walls and the apron's top take D80 Note
  9's "2" concrete cover are typical except as shown", the box's own; the
  apron's bottom and the cutoff take D85's "3" Clr".
- the "b" bars are the k bars (the user's reading: D80/D81's outside-face
  "b" bar, continued into the wall with its top hook cut off). In the first
  two steps they are the box's b ("IN FIRST TWO STEPS, "b" BARS and "e" BARS
  CONTINUED FROM BOX AT SAME SPACING"): its size and spacing, and its shape
  less the roof leg, an L down the outside face with its "B" leg into the
  apron, B off the outside face (D80's "DIMENSION "B"", a box input), on
  the invert bottom #4. From there to the cutoff they are the D85 table's
  k U, 12" or closer on every row ("@ 12 Max").
Nothing is measured off the sheet at scale (D85 is marked NO SCALE).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from bimforge.author.box_section import parse_bar_spec
from bimforge.author.primitives import Prism, RebarBuilder, bar_stations
from bimforge.author.wingwall_steel import parse_bar_size

_IN = 1.0 / 12.0

#: D85, as drawn and dimensioned
SLOPE = 1.5                 # "SLOPE 1 1/2:1"
RISE_MIN, RISE_MAX = 1.0, 1.5   # "STEPS VARIABLE 1'-0" TO 1'-6""
CUTOFF_T = 1.0              # "1'-0"" cutoff wall, and its return's width
CUTOFF_D = 4.0              # "CUTOFF WALL 4'-0"", from the apron top (A-A)
CUTOFF_STEPS = 2            # "EXTEND CUTOFF BACK 2 STEPS"
APRON_EXTRA = 1.0 * _IN     # "T3 + 1""
EARTH_CLR_IN = 3.0          # "3" Clr" under the apron (A-A)
WALL_CLR_IN = 2.0           # D80 Note 9: "2" concrete cover are typical"
LAP_INTO_BOX = 3.0          # "3'-0"": horizontals and the bottom invert #4
L_LEG = 1.5                 # "1'-6"" leg at the L bars' low end
E_STEPS = 2                 # "IN FIRST TWO STEPS ... AT SAME SPACING"
MAX_SP_IN = 12.0            # "@ 12 Max", "#4 @ 12"
N_HALF_SPAN = 10.0          # n bars: half the a spacing for spans 10' thru 14'
#: D82 PARAPET DETAIL
PARAPET_W = 1.0             # "1'-0""
PARAPET_H_MIN = 1.0         # "h = Height, 1'-0" Min"


@dataclass(frozen=True)
class TypeE:
    name: str
    S: float                # box clear span (D85 "S", same as the RCB)
    H: float                # box height (D85 "H", keys the Type E table)
    T1: float               # box roof
    T2: float               # box wall = wingwall thickness
    T3: float               # box invert
    a_bar: str              # box "a" callout, for the n bars
    b_bar: str              # box "b" callout, the k in the first steps
    B: float                # box "DIMENSION "B"", the b's invert leg
    e_bar: str              # box "e" callout, continued in the first steps
    top_h: float            # first step's top above the apron top
    rise: float
    n_steps: int
    k_embed: float          # k U bottom, below the apron top (bar axis)
    k_leg: float            # k U second leg, up from the U bottom
    L_spacing_in: float     # between L bars, square to the slope
    n_leg: float            # n turn-up into each wall, up from its axis
    hairpin_leg: float      # cutoff hairpin legs, down from its top
    k_bar: str              # D85 table row, keyed by H
    L_bar: str
    L_count: int            # "NUMBER EACH WALL"

    @classmethod
    def from_params(cls, hw: dict, row: dict) -> "TypeE":
        box = hw["box"]
        need = [k for k in ("top_h_ft", "rise_ft", "n_steps", "k_embed_ft",
                            "k_leg_ft", "L_spacing_in", "n_leg_ft",
                            "hairpin_leg_ft")
                if hw.get(k) is None]
        need += [f"box.{k}" for k in ("span_ft", "height_ft", "roof_t_ft",
                                      "wall_t_ft", "invert_t_ft", "a_bar",
                                      "b_bar", "B_ft", "e_bar") if box.get(k) is None]
        if need:
            raise ValueError(f"{hw['name']}: Type E needs {need} (D85 does "
                             f"not dimension them; no defaults)")
        te = cls(hw["name"], float(box["span_ft"]), float(box["height_ft"]),
                 float(box["roof_t_ft"]), float(box["wall_t_ft"]),
                 float(box["invert_t_ft"]), str(box["a_bar"]),
                 str(box["b_bar"]), float(box["B_ft"]),
                 str(box["e_bar"]), float(hw["top_h_ft"]),
                 float(hw["rise_ft"]), int(hw["n_steps"]),
                 float(hw["k_embed_ft"]),
                 float(hw["k_leg_ft"]), float(hw["L_spacing_in"]),
                 float(hw["n_leg_ft"]), float(hw["hairpin_leg_ft"]),
                 str(row["k_bar"]), str(row["L_bar"]), int(row["L_each_wall"]))
        te.check()
        return te

    # ---------------------------------------------------------- geometry
    @property
    def run(self) -> float:
        return SLOPE * self.rise

    @property
    def L(self) -> float:
        return self.n_steps * self.run

    @property
    def W(self) -> float:
        return self.S + 2 * self.T2

    @property
    def apron_t(self) -> float:
        return self.T3 + APRON_EXTRA

    @property
    def x_cut(self) -> float:
        """Where the cutoff's return starts under the walls."""
        return self.L - CUTOFF_STEPS * self.run

    @property
    def c(self) -> float:
        return WALL_CLR_IN * _IN

    @property
    def ce(self) -> float:
        return EARTH_CLR_IN * _IN

    @property
    def parapet_top(self) -> float:
        """D82: h = s/a, a = 12 cos(skew); square ends, so a = 12."""
        return self.H + self.T1 + max(PARAPET_H_MIN, self.S / 12.0)

    def step_top(self, i: int) -> float:
        return self.top_h - i * self.rise

    def top_at(self, x: float) -> float:
        i = min(int(math.floor(x / self.run + 1e-9)), self.n_steps - 1)
        return self.step_top(max(i, 0))

    def check(self) -> None:
        n = self.name
        if not RISE_MIN - 1e-9 <= self.rise <= RISE_MAX + 1e-9:
            raise ValueError(f"{n}: D85 steps rise 1'-0\" to 1'-6\", "
                             f"got {self.rise} ft")
        if self.n_steps < CUTOFF_STEPS + 1:
            raise ValueError(f"{n}: the cutoff runs back {CUTOFF_STEPS} "
                             f"steps; give at least {CUTOFF_STEPS + 1}")
        if self.step_top(self.n_steps - 1) <= 0:
            raise ValueError(f"{n}: the last step's top is at or below the "
                             f"apron")
        if self.top_h > self.H + self.T1 + 1e-9:
            raise ValueError(f"{n}: the first step ({self.top_h} ft) is above "
                             f"the box roof ({self.H + self.T1} ft)")
        if self.T2 < 8 * _IN - 1e-9:
            raise ValueError(f"{n}: D85 T2 is 8\" Min")
        if not self.T2 < self.B <= self.W - self.ce + 1e-9:
            raise ValueError(f"{n}: the b's \"B\" ({self.B} ft) must reach "
                             f"past the wall and stay in the apron")

    def concrete(self) -> list[Prism]:
        n, W, L, T2 = self.name, self.W, self.L, self.T2
        out = [Prism(f"{n} wingwall apron",
                     [(0.0, 0.0), (L, 0.0), (L, W), (0.0, W)],
                     z_bot=-self.apron_t, z_top=0.0, dims_ft=(L, W),
                     ifc="IfcSlab", layer="S-CONC")]
        for side, y0 in (("left", 0.0), ("right", W - T2)):
            for i in range(self.n_steps):
                x0 = i * self.run
                out.append(Prism(
                    f"{n} wingwall {side} stem step {i + 1}",
                    [(x0, y0), (x0 + self.run, y0), (x0 + self.run, y0 + T2),
                     (x0, y0 + T2)],
                    z_bot=0.0, z_top=self.step_top(i),
                    dims_ft=(self.run, T2), ifc="IfcWall", layer="S-CONC"))
        xc, xe, t = self.x_cut, L - CUTOFF_T, CUTOFF_T
        out.append(Prism(          # the end wall and its two returns, in plan
            f"{n} wingwall cutoff",
            [(xc, 0.0), (L, 0.0), (L, W), (xc, W), (xc, W - t), (xe, W - t),
             (xe, t), (xc, t)],
            z_bot=-CUTOFF_D, z_top=-self.apron_t, ifc="IfcWall",
            layer="S-CONC"))
        return out

    # -------------------------------------------------------------- bars
    def bars(self) -> list:
        out = []
        for side in ("left", "right"):
            out += self._wall_bars(side)
        out += self._apron_bars()
        out += self._cutoff_bars()
        return out

    def _y(self, side: str, y: float) -> float:
        """A left-wall offset, mirrored for the right wall."""
        return y if side == "left" else self.W - y

    def _wall_bars(self, side: str) -> list:
        n, c, ce, L = self.name, self.c, self.ce, self.L
        host = f"{n} wingwall {side} stem"
        Y = lambda y: self._y(side, y)          # noqa: E731
        k_size, k_sp = parse_bar_spec(self.k_bar)
        b_size, b_sp = parse_bar_spec(self.b_bar)
        e_size, e_sp = parse_bar_spec(self.e_bar)
        rk = RebarBuilder(size=k_size, cover_in=WALL_CLR_IN, spacing_in=k_sp)
        rbk = RebarBuilder(size=b_size, cover_in=WALL_CLR_IN, spacing_in=b_sp)
        r4 = RebarBuilder(size=4, cover_in=WALL_CLR_IN, spacing_in=MAX_SP_IN)
        re_ = RebarBuilder(size=e_size, cover_in=WALL_CLR_IN, spacing_in=e_sp)
        k_db = max(rk.db, rbk.db)           # the outside face's verticals
        y_out = c + rk.db / 2
        y_in = self.T2 - c - re_.db / 2

        # k: outside face, box end to the cutoff. The box's b in the first
        # two steps, an L with its "B" leg on the invert bottom #4; then the
        # table's k, a U into the apron
        k1 = bar_stations(0.0, E_STEPS * self.run, b_sp * _IN)
        k2 = [x for x in bar_stations(E_STEPS * self.run, self.x_cut,
                                      k_sp * _IN) if x > k1[-1] + 1e-6]
        zb = -self.k_embed
        if zb - rk.db / 2 < -self.apron_t + ce - 1e-9:
            raise ValueError(f"{n}: k_embed_ft {self.k_embed} leaves less "
                             f"than 3\" under the k U")
        zB = -self.apron_t + ce + r4.db + rbk.db / 2
        yo = c + rbk.db / 2
        for x in k1:
            rbk.bar("k", host, [(x, Y(yo), self.top_at(x) - c),
                                (x, Y(yo), zB), (x, Y(self.B), zB)], "L")
        yo = c + rk.db / 2
        for x in k2:
            rk.bar("k", host, [(x, Y(yo), self.top_at(x) - c),
                               (x, Y(yo), zb), (x, Y(y_in), zb),
                               (x, Y(y_in), zb + self.k_leg)], "U")
        k_x = k1 + k2

        # #4 @ 12 +/- : outside face over the cutoff's two steps
        bot_cut = -CUTOFF_D + ce
        for x in bar_stations(self.x_cut, L - c, MAX_SP_IN * _IN):
            if k_x and x <= k_x[-1] + 1e-6:
                continue
            r4.bar("outside vertical", host,
                   [(x, Y(y_out), bot_cut), (x, Y(y_out), self.top_at(x) - c)],
                   "straight")

        # e: inside face, the box's spacing in the first two steps, then 12
        e1 = bar_stations(0.0, E_STEPS * self.run, e_sp * _IN)
        e2 = [x for x in bar_stations(E_STEPS * self.run, L - c,
                                      MAX_SP_IN * _IN) if x > e1[-1] + 1e-6]
        over_return = y_in + re_.db / 2 <= CUTOFF_T - ce + 1e-9
        for x in e1 + e2:
            zb_e = (bot_cut if x >= self.x_cut and over_return
                    else -self.apron_t + ce)
            re_.bar("e", host, [(x, Y(y_in), zb_e),
                                (x, Y(y_in), self.top_at(x) - c)], "straight")

        # horizontals: #4 @ 12 up both faces, from 3'-0" inside the box to
        # the riser of the last step tall enough
        rh = RebarBuilder(size=4, cover_in=WALL_CLR_IN, spacing_in=MAX_SP_IN)
        for mark, y in (("outside horizontal", c + k_db + rh.db / 2),
                        ("inside horizontal", y_in - re_.db / 2 - rh.db / 2)):
            j = 1
            while j * MAX_SP_IN * _IN <= self.top_h - c - rh.db / 2 + 1e-9:
                z = j * MAX_SP_IN * _IN
                i_last = max(i for i in range(self.n_steps)
                             if self.step_top(i) - c - rh.db / 2 >= z - 1e-9)
                x_end = (i_last + 1) * self.run - c
                rh.bar(mark, host, [(-LAP_INTO_BOX, Y(y), z),
                                    (x_end, Y(y), z)], "straight")
                j += 1

        # L along the slope (inside) and #5 along the top (outside)
        L_size = parse_bar_size(self.L_bar)
        rL = RebarBuilder(size=L_size, cover_in=WALL_CLR_IN,
                          spacing_in=self.L_spacing_in)
        r5 = RebarBuilder(size=5, cover_in=WALL_CLR_IN,
                          spacing_in=self.L_spacing_in)
        for rb, mark, count, y in (
                (rL, "L", self.L_count,
                 y_in - re_.db / 2 - rh.db - rL.db / 2),
                (r5, "top", 2, c + k_db + rh.db + r5.db / 2)):
            for j in range(count):
                rb.bar(mark, host, self._slope_bar(rb, j, Y(y)), "profiled")
        return rbk.bars + rk.bars + r4.bars + re_.bars + rh.bars + rL.bars + r5.bars

    def _slope_bar(self, rb: RebarBuilder, j: int, y: float) -> list:
        """The j-th bar under the line through the steps' inner corners
        (z = top_h - x / 1.5), square to it: a 1'-6" leg down at the end, a
        90 hook down at the D82 parapet's far face."""
        r = math.hypot(SLOPE, 1.0)
        off = self.c + rb.db / 2 + j * self.L_spacing_in * _IN
        # the offset line z = z0 - x / SLOPE, moved `off` square below
        z0 = self.top_h - off * r / SLOPE
        z = lambda x: z0 - x / SLOPE             # noqa: E731
        x_up = -PARAPET_W + self.c + rb.db / 2
        x_lo = self.L - self.c - rb.db / 2
        if z(x_up) + rb.db / 2 > self.parapet_top - self.c + 1e-9:
            raise ValueError(f"{self.name}: the slope bars rise above the D82 "
                             f"parapet's top")
        if z(x_lo) - L_LEG < -CUTOFF_D + self.ce - 1e-9:
            raise ValueError(f"{self.name}: the 1'-6\" leg runs out of the "
                             f"cutoff")
        return [(x_up, y, z(x_up) - rb.hook), (x_up, y, z(x_up)),
                (x_lo, y, z(x_lo)), (x_lo, y, z(x_lo) - L_LEG)]

    def _apron_bars(self) -> list:
        n, c, ce, L, W = self.name, self.c, self.ce, self.L, self.W
        host = f"{n} wingwall apron"
        a_size, a_sp = parse_bar_spec(self.a_bar)
        n_sp = a_sp / 2 if self.S >= N_HALF_SPAN - 1e-9 else a_sp
        rn = RebarBuilder(size=a_size, cover_in=WALL_CLR_IN, spacing_in=n_sp)
        r4 = RebarBuilder(size=4, cover_in=WALL_CLR_IN, spacing_in=MAX_SP_IN)
        zn = -c - rn.db / 2
        # the turn-up stands inside each wall's k (A-A), n_leg up
        k_db = max(RebarBuilder(size=parse_bar_spec(m)[0],
                                cover_in=WALL_CLR_IN, spacing_in=12.0).db
                   for m in (self.k_bar, self.b_bar))
        yn = c + k_db + rn.db / 2
        for x in bar_stations(0.0, L - ce, n_sp * _IN):
            if zn + self.n_leg + rn.db / 2 > self.top_at(x) - c + 1e-9:
                raise ValueError(f"{n}: n_leg_ft {self.n_leg} rises out of "
                                 f"the wall's top at x = {x:.3f} ft")
            rn.bar("n", host, [(x, yn, zn + self.n_leg), (x, yn, zn),
                               (x, W - yn, zn), (x, W - yn, zn + self.n_leg)],
                   "U")
        ys = bar_stations(c, W - c, MAX_SP_IN * _IN)
        z_top = zn - rn.db / 2 - r4.db / 2
        z_bot = -self.apron_t + ce + r4.db / 2
        for y in ys:
            r4.bar("invert top", host, [(0.0, y, z_top), (L - ce, y, z_top)],
                   "straight")
            r4.bar("invert bottom", host,
                   [(-LAP_INTO_BOX, y, z_bot), (L - ce, y, z_bot)], "straight")
        return rn.bars + r4.bars

    def _cutoff_bars(self) -> list:
        """#4 hoops @ 12 Max round the cutoff's section, along the end wall
        and both returns; at each hoop, "2-#4 [hairpin] @ 12 Max", one each
        side of it, their legs `hairpin_leg` down inside the longitudinals;
        and #4 @ 12 Max down each face, run along it."""
        n, ce, L, W = self.name, self.ce, self.L, self.W
        host = f"{n} wingwall cutoff"
        rh = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        h = rh.db / 2
        z_hi, z_lo = -self.c - h, -CUTOFF_D + ce + h
        a_lo, a_hi = ce + h, CUTOFF_T - ce - h   # across the 1'-0", each face

        def hoop(pt):
            """A closed loop in the section through `pt(u, z)`, its tail one
            standard hook past the start."""
            ring = [pt(a_lo, z_hi), pt(a_lo, z_lo), pt(a_hi, z_lo),
                    pt(a_hi, z_hi), pt(a_lo, z_hi)]
            tail = pt(a_lo, z_hi - rh.hook)
            return ring + [tail]

        rl = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        rp = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        p_lo = a_lo + rh.db / 2 + rl.db + rp.db / 2   # inside the longitudinals
        p_hi = a_hi - rh.db / 2 - rl.db - rp.db / 2
        p_bot = z_hi - self.hairpin_leg
        if p_bot - rp.db / 2 < -CUTOFF_D + ce - 1e-9:
            raise ValueError(f"{n}: hairpin_leg_ft {self.hairpin_leg} runs "
                             f"out of the cutoff's bottom")
        off = rh.db / 2 + rp.db / 2                   # beside the hoop
        m = ce + off + rp.db / 2         # a station's hairpins inside cover

        def hairpins(pt, s):
            for ds in (-off, off):
                rp.bar("hairpin", host, [pt(p_lo, p_bot, s + ds),
                                         pt(p_lo, z_hi, s + ds),
                                         pt(p_hi, z_hi, s + ds),
                                         pt(p_hi, p_bot, s + ds)], "U")

        for y in bar_stations(m, W - m, MAX_SP_IN * _IN):            # end wall
            rh.bar("hoop", host, hoop(lambda u, z: (L - CUTOFF_T + u, y, z)),
                   "profiled")
            hairpins(lambda u, z, s: (L - CUTOFF_T + u, s, z), y)
        for x in bar_stations(self.x_cut + m, L - CUTOFF_T, MAX_SP_IN * _IN):
            for side in ("left", "right"):                            # returns
                rh.bar("hoop", host, hoop(
                    lambda u, z: (x, self._y(side, u), z)), "profiled")
                hairpins(lambda u, z, s, side=side: (s, self._y(side, u), z),
                         x)

        span = z_hi - z_lo
        nz = math.ceil(span / (MAX_SP_IN * _IN) - 1e-9) + 1
        zs = [z_lo + i * span / (nz - 1) for i in range(nz)]
        d = rh.db / 2 + rl.db / 2              # inside the hoops
        for z in zs:
            for u in (a_lo + d, a_hi - d):
                x = L - CUTOFF_T + u
                rl.bar("cutoff longitudinal", host,
                       [(x, ce, z), (x, W - ce, z)], "straight")
                for side in ("left", "right"):
                    y = self._y(side, u)
                    rl.bar("cutoff longitudinal", host,
                           [(self.x_cut + ce, y, z), (L - ce, y, z)],
                           "straight")
        return rh.bars + rp.bars + rl.bars


def type_e(hw: dict, row: dict) -> tuple[TypeE, list, list]:
    """The wall from its spec and the D85 table row keyed by the box's H
    -> (TypeE, concrete prisms, bars)."""
    te = TypeE.from_params(hw, row)
    return te, te.concrete(), te.bars()
