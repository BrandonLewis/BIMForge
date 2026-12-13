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
- the L bars' and the outside "#5 ALONG TOP OF WALL" bars' upper end runs
  through the D82 parapet (1'-0" wide at the box end, "h = s/a, 1'-0" Min")
  to its far face less cover, ending in a standard 90 hook square to the
  slope and turned down, its tail at that face (D85 Note 3: "For parapet
  details not shown, see Standard Plan D82");
- the #4 outside verticals over the cutoff are cranked 1 in 6 in the
  apron (the user's ruling, ACI 318-19 10.7.4.1's offset-bar slope), from
  the wall's line out to 3" clear in the cutoff; they and the e bars stop
  3" clear over the concrete under them;
- the spacing between the L bars across the slope (`L_spacing_in`) and the
  cutoff's hairpin legs (`hairpin_leg_ft`) are spec inputs, as the sheet
  draws them without a dimension;
- the n bars replace the box's a in the apron with 90 legs instead of the
  a's 180 hooks (the user's reading): straight across the top mat, each
  end turned down inside the wall's k (Half Section A-A draws it turned
  down at the wall) to the k legs in the bottom mat;
- D85 gives no wall-face cover: the walls and the apron's top take D80 Note
  9's "2" concrete cover are typical except as shown", the box's own; every
  earth face takes D85's "3" Clr" (A-A's, under the apron; the user's
  ruling for the rest): the apron's bottom and sides, the cutoff's faces,
  and the end face, which the bars reaching into the apron and cutoff
  keep 3" from.
- no two bars overlap (D82: "Hooks may be rotated or tilted, as necessary,
  for clearance"). The L bars and the #5 along the top turn down side by
  side, as D85's longitudinal section draws them: the highest 3" clear of
  the end face, each lower one where its line reaches the level the
  highest turned at. Bars down through the apron's top mat (e, the L and
  #5 legs) move along the wall, if they must, to pass between the n bars.
  e stops on the bottom mat, as drawn. The cutoff's longitudinals are one
  U bar a face and level round the end wall and both returns, inside the
  hoops' legs, the top and bottom rows where the hoops' bends start; the
  hoops and hairpins tuck under the apron's invert top #4; the end wall's
  hoops stand midway between the invert's #4, the returns' each as far as
  "12 Max" allows while clear of the bars down through them; slope-bar
  legs and e that reach the cage stand between its longitudinals.
- the "b" bars are the k bars (the user's reading: D80/D81's outside-face
  "b" bar, continued into the wall with its top hook cut off). Each is an
  L ("k" BARS, drawn as two L's meeting across the apron) down the outside
  face, its leg in the apron's bottom mat under the invert bottom #4,
  reaching D80/D81's "DIMENSION "B"" off the outside face for development
  (a box input; D85 gives k no length). In the first two steps they are the
  box's b in size and spacing ("IN FIRST TWO STEPS, "b" BARS and "e" BARS
  CONTINUED FROM BOX AT SAME SPACING"); from there to the cutoff, the D85
  table's k, 12" or closer on every row ("@ 12 Max"). As on D80 (the
  user's reading), the two walls' legs at B are the bottom mat, lapped in
  contact where they pass (each right-wall bar one bar along);
- D85 draws a separate bottom bar across the apron (Half Section A-A past
  the k leg's break; the multi-box END ELEVATION's "#4 @ 12" under the k
  L's ends), lapping the two walls' k legs whatever "B" is. The user's
  ruling: #4 @ 12 cover to cover, in the k layer, each in contact beside
  its nearest left-wall k. D85 does not call it "f" (D80 has no "f" bar;
  LONG and SHORT "f" bars are D81's, multiple box). The n legs come down
  past the k's bend, so each ends on a k's leg; the invert #4 lie between
  the n's bends and clear of the returns' cages.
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


def _clear_x(x: float, obst: list, sense: int = 0) -> float:
    """The position nearest `x` (at or below it for sense -1, at or above
    it for +1, either side for 0) at least each obstacle's gap from it;
    `obst` is [(position, gap)]."""
    def ok(v):
        return all(abs(v - u) >= g - 1e-9 for u, g in obst)
    if ok(x):
        return x
    cand = [v for v in (u + s * g for u, g in obst for s in (-1, 1))
            if ok(v) and sense * (v - x) >= -1e-12]
    if not cand:
        raise ValueError(f"no position clear of the bars near {x:.4f} ft")
    return min(cand, key=lambda v: abs(v - x))


def _max_stations(a: float, b: float, sp: float, obst: list,
                  min_gap: float) -> list[float]:
    """Stations from `a` until one is within `sp` of `b`, each as far past
    the last as `sp` ("@ 12 Max") allows while clear of `obst` (as
    `_clear_x`), and at least `min_gap` past it."""
    xs = [_clear_x(a, obst, +1)]
    while xs[-1] + sp < b - 1e-9:
        x = _clear_x(xs[-1] + sp, obst, -1)
        if x < xs[-1] + min_gap - 1e-9:
            raise ValueError(f"no station clear of the bars within "
                             f"{sp * 12:g}in past {xs[-1]:.4f} ft")
        xs.append(x)
    return xs


@dataclass(frozen=True)
class _Cage:
    """The cutoff's #4 cage across its 1'-0", in the left return's frame
    (u across from its outside face; the end wall's u is L - x)."""
    a_lo: float             # the hoops' legs, 3" clear of each face
    a_hi: float
    z_hi: float             # hoop and hairpin tops, under the invert top #4
    z_lo: float             # hoop bottoms, 3" clear of the cutoff's bottom
    o_out: float            # the longitudinals, inside the hoops' legs
    o_in: float
    zs: tuple               # the longitudinals' levels
    r: float                # a #4's centreline bend radius
    db: float               # a #4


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
    L_spacing_in: float     # between L bars, square to the slope
    hairpin_leg: float      # cutoff hairpin legs, down from its top
    k_bar: str              # D85 table row, keyed by H
    L_bar: str
    L_count: int            # "NUMBER EACH WALL"

    @classmethod
    def from_params(cls, hw: dict, row: dict) -> "TypeE":
        box = hw["box"]
        need = [k for k in ("top_h_ft", "rise_ft", "n_steps",
                            "L_spacing_in",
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
                 float(hw["L_spacing_in"]),
                 float(hw["hairpin_leg_ft"]),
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
        obst: list = []         # (x, radius) of the bars down through the
        out = []                # returns' cage, for its hoops to clear
        for side in ("left", "right"):
            out += self._wall_bars(side, obst)
        out += self._apron_bars(obst)
        out += self._cutoff_bars(obst)
        return out

    def _y(self, side: str, y: float) -> float:
        """A left-wall offset, mirrored for the right wall."""
        return y if side == "left" else self.W - y

    def _k_stations(self) -> list[tuple[float, str]]:
        """The left wall's k stations, each tagged "b" (the box's b, first
        two steps) or "k" (the D85 table's, on to the cutoff). The first k
        moves along, if it must, to clear the last b of both walls (the
        right wall's one bar along)."""
        rb, rk = self._k_builders()
        k1 = bar_stations(0.0, E_STEPS * self.run, rb.spacing_in * _IN)
        k2 = [x for x in bar_stations(E_STEPS * self.run, self.x_cut,
                                      rk.spacing_in * _IN) if x > k1[-1] + 1e-6]
        if k2:
            k2[0] = max(k2[0], k1[-1] + rb.db + (rb.db + rk.db) / 2)
        return [(x, "b") for x in k1] + [(x, "k") for x in k2]

    def _k_builders(self) -> tuple[RebarBuilder, RebarBuilder]:
        """(the box's b, the table's k), both down the outside face."""
        return tuple(RebarBuilder(size=parse_bar_spec(m)[0],
                                  cover_in=WALL_CLR_IN,
                                  spacing_in=parse_bar_spec(m)[1])
                     for m in (self.b_bar, self.k_bar))

    @property
    def k_db(self) -> float:
        """The outside face's verticals: the larger of b and k."""
        return max(r.db for r in self._k_builders())

    def _n_builder(self) -> RebarBuilder:
        a_size, a_sp = parse_bar_spec(self.a_bar)
        n_sp = a_sp / 2 if self.S >= N_HALF_SPAN - 1e-9 else a_sp
        return RebarBuilder(size=a_size, cover_in=WALL_CLR_IN, spacing_in=n_sp)

    def _n_stations(self) -> list[float]:
        """The n bars, to 3" clear of the end face (earth, the cutoff's)."""
        rn = self._n_builder()
        return bar_stations(0.0, self.L - self.ce - rn.db / 2,
                            rn.spacing_in * _IN)

    @property
    def n_y(self) -> float:
        """The n bars' legs across: inside the outside face's verticals,
        past their bend, so each leg's end sits on a k's leg where its
        bend ends."""
        return max(self.c + r.db / 2 + r.bend_r for r in self._k_builders())

    def _invert_ys(self) -> list[float]:
        """The apron's invert top and bottom #4 across, @ 12, between the
        n bars' bends (the top ones under the n's straight) and clear of
        the returns' cages (the first each side touching the inner legs of
        its hoops)."""
        a_hi = CUTOFF_T - self.ce - 4 / 16 * _IN       # a #4 hoop's leg
        y0 = max(self.n_y + self._n_builder().bend_r, a_hi + 4 / 8 * _IN)
        return bar_stations(y0, self.W - y0, MAX_SP_IN * _IN)

    def _cage(self) -> _Cage:
        r4 = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        db, h = r4.db, r4.db / 2
        a_lo = self.ce + h
        z_top4 = -self.c - self._n_builder().db - h   # invert top, under n
        z_bot4 = -self.apron_t + self.ce + self.k_db + h  # invert bottom
        z_hi, z_lo = z_top4 - db, -CUTOFF_D + self.ce + h
        # the longitudinals: top and bottom rows where the hoops' bends
        # start, the top one no higher than under the invert bottom
        top = min(z_hi - r4.bend_r, z_bot4 - db)
        bot = z_lo + r4.bend_r
        nz = math.ceil((top - bot) / (MAX_SP_IN * _IN) - 1e-9) + 1
        zs = tuple(bot + i * (top - bot) / (nz - 1) for i in range(nz))
        return _Cage(a_lo, CUTOFF_T - a_lo, z_hi, z_lo, a_lo + db,
                     CUTOFF_T - a_lo - db, zs, r4.bend_r, db)

    def _cage_x_end(self, y: float, db: float) -> float:
        """The farthest x a bar `db` across, standing at `y` (the left
        wall's frame) between the cage's longitudinals, can reach: clear of
        the outer ones' corner bend, centre (L - o_out - r, o_out + r)."""
        cg = self._cage()
        need = (cg.db + db) / 2
        dy = max(0.0, cg.o_out + cg.r - y)
        return (self.L - cg.o_out - cg.r
                + math.sqrt((cg.r - need) ** 2 - dy ** 2))

    def _wall_bars(self, side: str, obst: list) -> list:
        n, c, ce, L = self.name, self.c, self.ce, self.L
        host = f"{n} wingwall {side} stem"
        Y = lambda y: self._y(side, y)          # noqa: E731
        rbk, rk = self._k_builders()
        e_size, e_sp = parse_bar_spec(self.e_bar)
        r4 = RebarBuilder(size=4, cover_in=WALL_CLR_IN, spacing_in=MAX_SP_IN)
        re_ = RebarBuilder(size=e_size, cover_in=WALL_CLR_IN, spacing_in=e_sp)
        k_db = self.k_db
        y_out = c + rk.db / 2
        y_in = self.T2 - c - re_.db / 2
        n_db, n_x = self._n_builder().db, self._n_stations()

        # k: outside face, box end to the cutoff, an L with its "B" leg in
        # the apron's bottom mat; the box's b in the first two steps, then
        # the table's k. The two walls' legs pass each other mid-apron, so
        # they lap: the right wall's bars sit one bar along from the left's
        for x, which in self._k_stations():
            r = rbk if which == "b" else rk
            yo, zB = c + r.db / 2, -self.apron_t + ce + r.db / 2
            x += r.db if side == "right" else 0.0
            r.bar("k", host, [(x, Y(yo), self.top_at(x) - c),
                              (x, Y(yo), zB), (x, Y(self.B), zB)], "L")

        # #4 @ 12 +/- : outside face over the cutoff's two steps, cranked
        # 1 in 6 in the apron (the user's ruling, ACI 318-19 10.7.4.1's
        # offset-bar slope) from the wall's line out to 3" clear in the
        # cutoff, the crank done by the cutoff's top; 3" clear of the
        # return's start and of the end face
        y_cut = ce + r4.db / 2
        rise = 6.0 * (y_cut - y_out)
        if rise >= self.apron_t - 1e-9:
            raise ValueError(f"{n}: the outside verticals' 1:6 crank "
                             f"({rise * 12:.3f}in) does not fit in the apron")
        for x in bar_stations(self.x_cut + ce + r4.db / 2,
                              L - ce - r4.db / 2, MAX_SP_IN * _IN):
            r4.bar("outside vertical", host,
                   [(x, Y(y_cut), -CUTOFF_D + ce + r4.db / 2),
                    (x, Y(y_cut), -self.apron_t),
                    (x, Y(y_out), -self.apron_t + rise),
                    (x, Y(y_out), self.top_at(x) - c)], "cranked")
            obst.append((x, r4.db / 2))

        # e: inside face, the box's spacing in the first two steps, then
        # 12, to 3" clear of the end face; each moved along the wall, if it
        # must, to pass between the n bars, and stopped on the bottom mat
        # (the k legs' level, as D85 draws it), or, where it stands over
        # the return between the cage's longitudinals, on down to 3" clear
        # of the cutoff's bottom
        cg = self._cage()
        need = (cg.db + re_.db) / 2
        inside = cg.o_out + need - 1e-9 <= y_in <= cg.o_in - need + 1e-9
        x_e = L - ce - re_.db / 2
        if inside:
            x_e = min(x_e, self._cage_x_end(y_in, re_.db))
        e1 = bar_stations(0.0, E_STEPS * self.run, e_sp * _IN)
        e2 = [x for x in bar_stations(E_STEPS * self.run, x_e,
                                      MAX_SP_IN * _IN) if x > e1[-1] + 1e-6]
        gap_n = [(u, (re_.db + n_db) / 2) for u in n_x]
        for x in e1 + e2:
            x = _clear_x(x, gap_n)
            into = inside and x >= self.x_cut + ce + re_.db / 2 - 1e-9
            zb_e = (-CUTOFF_D + ce if into
                    else -self.apron_t + ce + k_db) + re_.db / 2
            re_.bar("e", host, [(x, Y(y_in), zb_e),
                                (x, Y(y_in), self.top_at(x) - c)], "straight")
            if x >= self.x_cut and y_in < cg.a_hi + need:   # through hoops
                obst.append((x, re_.db / 2))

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
            for pts in self._slope_bars(rb, count, y, side, obst):
                rb.bar(mark, host, pts, "profiled")
        return rbk.bars + rk.bars + r4.bars + re_.bars + rh.bars + rL.bars + r5.bars

    def _slope_bars(self, rb: RebarBuilder, count: int, y: float, side: str,
                    obst: list) -> list[list]:
        """`count` bars under the line through the steps' inner corners
        (z = top_h - x / 1.5), each square to it and `L_spacing_in` below
        the last, `y` across in the left wall's frame. At the top, each
        ends in a standard 90 hook, square to the slope and turned down,
        its tail at the D82 parapet's far face less cover. At the low end
        they turn down side by side, as D85's longitudinal section draws
        them: the first (highest) 3" clear of the end face, each lower one
        where its line reaches the level the first turned at, each moved
        back along the wall, if it must, to pass between the n bars; each
        leg is the sheet's 1'-6". Legs that reach the cutoff's cage stand
        between its longitudinals, the first clear of their corner bend."""
        n, ce, db, L = self.name, self.ce, rb.db, self.L
        r = math.hypot(SLOPE, 1.0)
        # the offset lines z = z0 - x / SLOPE, each moved `off` square below
        z0 = [self.top_h - (self.c + db / 2 + j * self.L_spacing_in * _IN)
              * r / SLOPE for j in range(count)]
        gap_n = [(u, (db + self._n_builder().db) / 2)
                 for u in self._n_stations()]

        def legs(x_end: float) -> list[float]:
            xs = [_clear_x(x_end, gap_n, -1)]
            z_turn = z0[0] - xs[0] / SLOPE
            for j in range(1, count):
                xs.append(_clear_x((z0[j] - z_turn) * SLOPE, gap_n, -1))
            return xs

        cage = self._cage()
        need = (cage.db + db) / 2
        x_end = L - ce - db / 2
        xs = legs(x_end)
        low = min(z0[j] - xs[j] / SLOPE for j in range(count)) - L_LEG
        if low - db / 2 < cage.zs[-1] + cage.db / 2 + 1e-9:
            # into the longitudinals' levels: between the return's, if over
            # it, and the end leg between the end wall's, clear of the
            # outer ones' corner bend
            if cage.o_out + need > cage.o_in - need + 1e-9:
                raise ValueError(f"{n}: the cutoff's cage has no room for "
                                 f"the slope bars' legs")
            if y < cage.o_in + need - 1e-9:
                y = min(max(y, cage.o_out + need), cage.o_in - need)
            xs = legs(min(x_end, self._cage_x_end(y, db)))
        # down past the hoops' tops: they keep clear
        through = low - db / 2 < cage.z_hi + cage.db / 2 + 1e-9
        y_over_return = y + db / 2 <= CUTOFF_T - ce + 1e-9
        x_far = -PARAPET_W + self.c + db / 2
        x_up = x_far + rb.hook / r                   # the hook's corner
        out = []
        for j in range(count):
            z = lambda x, j=j: z0[j] - x / SLOPE        # noqa: E731
            x_lo = xs[j]
            if z(x_up) + db / 2 > self.parapet_top - self.c + 1e-9:
                raise ValueError(f"{n}: the slope bars rise above the D82 "
                                 f"parapet's top")
            z_leg = z(x_lo) - L_LEG - db / 2
            if z_leg < -CUTOFF_D + ce - 1e-9:
                raise ValueError(f"{n}: the 1'-6\" leg runs out of the "
                                 f"cutoff")
            over_cut = (x_lo >= L - CUTOFF_T + ce + db / 2 - 1e-9
                        or (y_over_return
                            and x_lo >= self.x_cut + ce + db / 2 - 1e-9))
            if z_leg < -self.apron_t + ce - 1e-9 and not over_cut:
                raise ValueError(f"{n}: slope bar {j + 1}'s 1'-6\" leg "
                                 f"leaves the apron's bottom")
            # the slope falls as x grows, so its lowest point outside the
            # cutoff is 3" (plus the bar's radius) inside the cutoff's
            # inner face: the return's, x_cut, if the bar is over it, else
            # the end wall's. There it must still be 3" clear over the
            # apron's bottom
            x_edge = ((self.x_cut if y_over_return else L - CUTOFF_T)
                      + ce + db / 2)
            if x_edge < x_lo and z(x_edge) - db / 2 < -self.apron_t + ce - 1e-9:
                raise ValueError(f"{n}: slope bar {j + 1} leaves the concrete "
                                 f"under the apron before the cutoff")
            Y = self._y(side, y)
            out.append([(x_far, Y, z(x_up) - SLOPE * rb.hook / r),
                        (x_up, Y, z(x_up)), (x_lo, Y, z(x_lo)),
                        (x_lo, Y, z(x_lo) - L_LEG)])
            if through and x_lo >= self.x_cut:
                obst.append((x_lo, db / 2))
        return out

    def _apron_bars(self, obst: list) -> list:
        c, ce, L, W = self.c, self.ce, self.L, self.W
        host = f"{self.name} wingwall apron"
        rn = self._n_builder()
        r4 = RebarBuilder(size=4, cover_in=WALL_CLR_IN, spacing_in=MAX_SP_IN)
        k_db = self.k_db
        zn = -c - rn.db / 2
        # straight across the top mat, a 90 leg down at each wall inside
        # its k, to the k legs in the bottom mat
        yn = self.n_y
        z_leg = -self.apron_t + ce + k_db + rn.db / 2
        for x in self._n_stations():
            rn.bar("n", host, [(x, yn, z_leg), (x, yn, zn),
                               (x, W - yn, zn), (x, W - yn, z_leg)], "U")
            if x >= self.x_cut:
                obst.append((x, rn.db / 2))
        z_top = zn - rn.db / 2 - r4.db / 2
        z_bot = -self.apron_t + ce + k_db + r4.db / 2    # on the k legs
        x_end = L - ce - r4.db / 2                       # 3" clear, earth
        for y in self._invert_ys():
            r4.bar("invert top", host, [(0.0, y, z_top), (x_end, y, z_top)],
                   "straight")
            r4.bar("invert bottom", host,
                   [(-LAP_INTO_BOX, y, z_bot), (x_end, y, z_bot)], "straight")

        # D85's apron bottom bar, drawn on both Type E views (A-A past the
        # k leg's break; the multi-box END ELEVATION's "#4 @ 12" under the
        # k L's ends), lapping the two walls' k legs whatever "B" is. The
        # user's ruling: #4 @ 12 across the apron cover to cover, in the k
        # layer (3" clear), each moved into contact beside its nearest
        # left-wall k on the side away from that k's right-wall partner
        rf = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        k_dbs = {w: r.db for w, r in zip(("b", "k"), self._k_builders())}
        beside = [(x - (k_dbs[w] + rf.db) / 2) for x, w in self._k_stations()]
        beside = [x for x in beside if x >= rf.db / 2 - 1e-9]  # in the apron
        z_f = -self.apron_t + ce + rf.db / 2
        y_f = ce + rf.db / 2
        for x in sorted({min(beside, key=lambda b: abs(b - s))
                         for s in bar_stations(0.0, self.x_cut,
                                               MAX_SP_IN * _IN)}):
            rf.bar("apron bottom", host, [(x, y_f, z_f), (x, W - y_f, z_f)],
                   "straight")
        return rn.bars + r4.bars + rf.bars

    def _cutoff_bars(self, obst: list) -> list:
        """#4 hoops @ 12 Max round the cutoff's section, along the end wall
        and both returns; at each hoop, "2-#4 [hairpin] @ 12 Max", one each
        side of it, their legs `hairpin_leg` down inside the longitudinals;
        and #4 @ 12 Max down each face, one U-shaped bar a face and level
        round the end wall and both returns. The hoops' and hairpins' tops
        tuck under the apron's invert top #4; the end wall's hoops stand
        midway between the invert's #4, the returns' each as far past the
        last as 12" Max allows while clear of the bars that come down
        through them (`obst`)."""
        n, ce, L, W = self.name, self.ce, self.L, self.W
        host = f"{n} wingwall cutoff"
        cg = self._cage()
        db = cg.db
        rh = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        rl = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        rp = RebarBuilder(size=4, cover_in=EARTH_CLR_IN, spacing_in=MAX_SP_IN)
        z_hi, z_lo, a_lo, a_hi = cg.z_hi, cg.z_lo, cg.a_lo, cg.a_hi

        def hoop(pt):
            """A closed loop in the section through `pt(u, z)`, its tail one
            standard hook past the start."""
            ring = [pt(a_lo, z_hi), pt(a_lo, z_lo), pt(a_hi, z_lo),
                    pt(a_hi, z_hi), pt(a_lo, z_hi)]
            tail = pt(a_lo, z_hi - rh.hook)
            return ring + [tail]

        p_lo, p_hi = cg.o_out + db, cg.o_in - db     # inside the longitudinals
        p_bot = z_hi - self.hairpin_leg
        if p_bot - db / 2 < -CUTOFF_D + ce - 1e-9:
            raise ValueError(f"{n}: hairpin_leg_ft {self.hairpin_leg} runs "
                             f"out of the cutoff's bottom")
        off = db                                      # beside the hoop
        m = ce + off + db / 2            # a station's hairpins inside cover

        def hairpins(pt, s):
            for ds in (-off, off):
                rp.bar("hairpin", host, [pt(p_lo, p_bot, s + ds),
                                         pt(p_lo, z_hi, s + ds),
                                         pt(p_hi, z_hi, s + ds),
                                         pt(p_hi, p_bot, s + ds)], "U")

        ys = self._invert_ys()
        for y in [(a + b) / 2 for a, b in zip(ys, ys[1:])]:        # end wall
            if not CUTOFF_T <= y <= W - CUTOFF_T:
                continue
            rh.bar("hoop", host, hoop(lambda u, z: (L - CUTOFF_T + u, y, z)),
                   "profiled")
            hairpins(lambda u, z, s: (L - CUTOFF_T + u, s, z), y)
        gaps = [(x, off + db / 2 + rad) for x, rad in obst]
        for x in _max_stations(self.x_cut + m, L - CUTOFF_T,         # returns
                               MAX_SP_IN * _IN, gaps, 2 * off + db):
            for side in ("left", "right"):
                rh.bar("hoop", host, hoop(
                    lambda u, z: (x, self._y(side, u), z)), "profiled")
                hairpins(lambda u, z, s, side=side: (s, self._y(side, u), z),
                         x)

        x_s = self.x_cut + ce + db / 2          # 3" clear of the returns' start
        for z in cg.zs:
            for o in (cg.o_out, cg.o_in):
                rl.bar("cutoff longitudinal", host,
                       [(x_s, o, z), (L - o, o, z), (L - o, W - o, z),
                        (x_s, W - o, z)], "U")
        return rh.bars + rp.bars + rl.bars


def type_e(hw: dict, row: dict) -> tuple[TypeE, list, list]:
    """The wall from its spec and the D85 table row keyed by the box's H
    -> (TypeE, concrete prisms, bars)."""
    te = TypeE.from_params(hw, row)
    return te, te.concrete(), te.bars()
