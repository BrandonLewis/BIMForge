"""Caltrans D89 pipe-headwall cross-section: a cantilever retaining wall (stem
thickness T on a spread footing W = C + B, thickness F) tabulated by design H.

The sheet tabulates the concrete for a stem 1'-0" taller than the design-H limit
(note: "Quantities include 1'-0" extension above the design H limit"), so the
concrete stem height is H + 1.0 and the perpendicular section area is
T*(H+1) + W*F -- this equals the tabulated conc_cy_lf * 27.
"""
from __future__ import annotations

from bimforge.author.box_section import parse_bar_spec  # noqa: F401 (re-exported)

#: the table of each design loading case: D89A for Case I (level ground,
#: the live load surcharge), D89B for Cases II (a 2:1 slope, unlimited) and
#: III (a 1-1/2:1 slope rising 5'-0" Max), which share one table
CASE_TABLES = {1: "headwall", 2: "headwall_case_2_3", 3: "headwall_case_2_3"}
#: D89B's DETAIL OF DESIGN LOADING CASES: Case III's slope "5'-0", Max"
CASE_3_MAX_SLOPE_RISE_FT = 5.0


def _parse_h_key(key) -> float:
    """'4-8' -> 4.6667 ft; '5' -> 5.0."""
    s = str(key).strip()
    if "-" in s:
        f, i = s.split("-")
        return float(f) + float(i) / 12.0
    return float(s)


class HeadwallSection:
    BAR_MARKS = ("c", "d")

    def __init__(self, design_h_ft, table, case: int = 1,
                 slope_rise_ft=None) -> None:
        self.design_h = float(design_h_ft)
        self.case = case
        #: Case III's slope rise (None otherwise), held to its limit by the
        #: family
        self.slope_rise = slope_rise_ft
        key = CASE_TABLES[case]
        if key not in table:
            raise ValueError(
                f"loading case {case} reads the {key} table (D89"
                f"{'A' if case == 1 else 'B'}), which the tables do not carry")
        group = table[key]
        self.H_key, row = self._lookup(group, self.design_h)
        self.H = _parse_h_key(self.H_key)
        self.T = row["T_ft"]
        self.W = row["W_ft"]
        self.C = row["C_ft"]
        self.B = row["B_ft"]
        self.F = row["F_ft"]
        self.bars = {m: row[m] for m in self.BAR_MARKS}
        self.conc_cy_lf = row["conc_cy_lf"]
        self.reinf_lb_lf = row["reinf_lb_lf"]
        at = (key, self.H_key)
        #: {section attribute: [table paths it was read from]} (M.9), as
        #: WallSection's: which of the project's changes reach which part
        self.sources = {a: [at + (f"{a}_ft",)] for a in "TWCBF"}
        #: {table path: (design H, the row key chosen for it)} (M.9)
        self.rows = {(key,): (self.design_h, self.H_key)}

    @classmethod
    def row_key(cls, path, table: dict, H: float):
        """`StructureModel.row_lookup`: the row the family would choose in
        the table at `path` for design H `H`."""
        return cls._lookup(table, H)[0]

    @staticmethod
    def _lookup(group: dict, h: float):
        """Smallest tabulated design H that covers the request (round up)."""
        best = None
        for key in group:
            hk = _parse_h_key(key)
            if hk + 1e-9 >= h and (best is None or hk < best[0]):
                best = (hk, key)
        if best is None:
            raise ValueError(f"design H {h} exceeds the tabulated headwall sizes")
        return best[1], group[best[1]]

    @property
    def stem_height(self) -> float:
        return self.H + 1.0                     # 1'-0" extension above design H

    @property
    def section_area_sf(self) -> float:
        return self.T * self.stem_height + self.W * self.F
