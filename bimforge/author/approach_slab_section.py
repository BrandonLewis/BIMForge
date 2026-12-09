"""Caltrans B9 structure-approach-slab section: one type's row of the B9
table (Types N (30), R (30), R (10), EQ (10)), with the details every type
shares. The rows ship in the Caltrans pack (`tables_pack:
caltrans/2025/b9-structure-approach`, transcribed from B9-1 to B9-5); a project's
`tables` or `tables_file` merges over them.

    tables:
      b9:
        types:
          type_n_30:
            sheet: B9-1
            length_ft: 30.0          # the type key's length: the minimum
            length_varies: true      #   where the sheet says "& VARIES"
            thickness_ft: 1.25
            design_span_ft: 24.5
            mats: {top_long: {size: 5, spacing_in: 18}, ...}
            ties: {seat_sealed: [...], seat_jsa: [...], diaphragm: [...]}
            edges: {E-1: {...}, E-2: {...}}
            end_stagger: {size: 6, length_in: 96.0, each_mat: 3, ...}
            seat_end: {seat_sealed: {outline: [[0, 15], [0, 0]]}, ...}
        chair: {...}
        diaphragm_tie: {...}
        detail_b: {...}
        longitudinal_joint: {...}
        paving_notch_extension: {from_in: 5.5, to_in: 11.5, depth_in: 18}
        wingwall_seat: {drain_in: 2, haunch_width_in: 24, haunch_depth_in: 5}
        cover_in: {top: 2.0, top_freeze_thaw: 2.5, ground: 3.0,
                   notch_extension_diaphragm: 2.0}

The pack's header says how each value was read. Nothing here is a value of
its own: a row missing what a slab picks fails loud, naming it.
"""
from __future__ import annotations

import re
from collections.abc import Mapping

# Integer feet only: N/R/EQ approach-slab keys are all integer-foot lengths.
_LEN_FROM_KEY = re.compile(r"_(\d+)$")

#: the mats a row carries, each {size, spacing_in}
MATS = ("top_long", "top_tran", "bottom_long", "bottom_tran")


def length_from_type_key(key: str) -> float:
    """Slab length (ft) encoded in a type key: `type_n_30` -> 30.0."""
    m = _LEN_FROM_KEY.search(str(key))
    if not m:
        raise ValueError(
            f"approach-slab type key {key!r} must end in _<length_ft>, "
            f"e.g. type_n_30 / type_eq_10")
    return float(m.group(1))


def b9_tables(tables: dict) -> dict:
    """The `b9` table of a family's tables, refused by name when absent."""
    b9 = (tables or {}).get("b9")
    if not isinstance(b9, Mapping) or not isinstance(b9.get("types"), Mapping):
        raise ValueError(
            "approach-slab tables carry no b9.types (name the pack: "
            "tables_pack: caltrans/2025/b9-structure-approach)")
    return b9


class ApproachSlabSection:
    """One B9 type's row, by its key, and the details the types share."""

    def __init__(self, type_key: str, tables: dict) -> None:
        b9 = b9_tables(tables)
        types = b9["types"]
        if type_key not in types:
            raise ValueError(
                f"no approach-slab table row for {type_key!r} "
                f"(have {sorted(types)})")
        row = types[type_key]
        for k in ("length_ft", "thickness_ft", "mats", "ties"):
            if row.get(k) is None:
                raise ValueError(f"{type_key}: {k} is required")
        self.type_key = type_key
        # Parse the key-encoded length now (fail loud at construction) and
        # memoize it, so key_length_ft can't raise later inside a model.checks
        # closure -- gate.run_pre does not catch check exceptions.
        self._key_length_ft = length_from_type_key(type_key)
        self.sheet = row.get("sheet")
        self.length_ft = float(row["length_ft"])
        self.length_varies = bool(row.get("length_varies", False))
        self.thickness_ft = float(row["thickness_ft"])
        self.design_span_ft = float(row.get("design_span_ft", 0.0))
        if self.length_ft <= 0.0 or self.thickness_ft <= 0.0:
            raise ValueError(
                f"{type_key}: length_ft and thickness_ft must be positive")
        self.mats = dict(row["mats"])
        missing = [m for m in MATS if not self.mats.get(m)]
        if missing:
            raise ValueError(f"{type_key}: mats {missing} are required")
        self.ties = dict(row["ties"])
        self.edges = dict(row.get("edges") or {})
        self.end_stagger = row.get("end_stagger")
        self.chair = b9.get("chair")
        self.diaphragm_tie = b9.get("diaphragm_tie")
        self.detail_b = b9.get("detail_b")
        self.longitudinal_joint = b9.get("longitudinal_joint")
        self.cover_in = dict(b9.get("cover_in") or {})
        self.seat_ends = dict(row.get("seat_end") or {})
        self.notch_extension = b9.get("paving_notch_extension")
        self.wingwall_seat = b9.get("wingwall_seat")

    @property
    def key_length_ft(self) -> float:
        """Length encoded in the type key (independent of the row's length_ft
        -- the two are cross-checked by the family's gate check). Parsed and
        validated at construction, so this never raises."""
        return self._key_length_ft

    def need(self, what: str, value):
        """`value`, or a refusal naming what the row lacks."""
        if value is None:
            raise ValueError(f"{self.type_key}: the B9 tables carry no {what}")
        return value

    def tie_bars(self, key: str) -> list:
        """The bars of one abutment detail."""
        if key not in self.ties:
            raise ValueError(
                f"{self.type_key} ({self.sheet}) has no {key!r} abutment "
                f"detail (have {sorted(self.ties)})")
        return list(self.ties[key])

    def seat_end(self, key: str) -> dict:
        """The slab's concrete at the seat end for one abutment detail."""
        if key not in self.seat_ends:
            raise ValueError(
                f"{self.type_key} ({self.sheet}) has no seat_end for its "
                f"{key!r} abutment detail (have {sorted(self.seat_ends)})")
        return dict(self.seat_ends[key])

    def cover(self, face: str, freeze_thaw: bool = False) -> float:
        """Clear cover, inches, under the top, off every other face
        (`ground`) or off the notch extension's side against the existing
        diaphragm."""
        key = "top_freeze_thaw" if face == "top" and freeze_thaw else face
        return float(self.need(f"cover_in.{key}", self.cover_in.get(key)))
