"""Tables read off plan sheets, checked before a family builds from them.

A pile layout, a post schedule or a tip-elevation table is transcribed by
hand or by an agent from the sheets, and the sheets themselves carry typos:
a station printed 64 ft out of order, two tables that give one pile two tip
elevations, a station that does not parse. Each check here returns what it
found as lines, for a family or a build script to refuse or report; nothing
is corrected.

    problems, skips = stationed_problems(rows, spacing=8.0, label="pile")
    problems += tables_agree(segment_tips, pile_tips, keys=["tip"], match="pile")
"""
from __future__ import annotations

import math
import re

from bimforge.cad.formats import station as sta

_PLUS = re.compile(r"^\s*(-?\d+)\+(\d+(?:\.\d*)?)\s*$")


def parse_station(value) -> float:
    """'16+91.31' -> 1691.31 ft; a number is feet already. Anything else
    (a second decimal point, a missing half, text) raises ValueError."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"station {value!r} is not a station")
    if isinstance(value, (int, float)):
        return float(value)
    m = _PLUS.match(str(value))
    if not m:
        raise ValueError(f"station {value!r} does not parse as 12+34.56")
    hundreds, rest = m.groups()
    sign = -1.0 if hundreds.startswith("-") else 1.0
    return sign * (abs(int(hundreds)) * 100.0 + float(rest))


def _name(rows: list[dict], i: int, label: str) -> str:
    row = rows[i]
    ident = next((row[k] for k in ("no", "id", "name") if k in row), i + 1)
    return f"{label} {ident}"


def stationed_problems(rows: list[dict], *, station: str = "station",
                       spacing: float | None = None, tol_ft: float = 0.01,
                       label: str = "row") -> tuple[list[str], list[str]]:
    """(problems, skips) for a table whose rows run up station.

    A problem: a station that does not parse, one that does not increase
    (checked against the last good station, so one typo is one problem), one
    that repeats within `tol_ft`, and with a `spacing`, a gap that is not a
    whole number of spacings within `tol_ft`. A gap of two or more spacings
    is a skip, reported apart: plans skip positions on purpose (a utility
    crossing), so a skip is a question, not an error.
    """
    problems, skips = [], []
    prev = None                                  # (row index, station ft)
    for i, row in enumerate(rows):
        try:
            s = parse_station(row.get(station))
        except ValueError:
            problems.append(f"{_name(rows, i, label)}: station {row.get(station)!r} "
                            "does not parse")
            continue
        if prev is None:
            prev = (i, s)
            continue
        d = s - prev[1]
        here = f"{_name(rows, i, label)}: {sta(prev[1])} to {sta(s)}"
        if abs(d) <= tol_ft:
            problems.append(f"{_name(rows, i, label)}: station {sta(s)} repeats "
                            f"{_name(rows, prev[0], label)}")
            continue
        if d < 0:
            problems.append(f"{_name(rows, i, label)}: station {sta(s)} does not "
                            f"increase from {sta(prev[1])} ({d:+.2f} ft)")
            continue
        if spacing:
            k = round(d / spacing)
            if k < 1 or abs(d - k * spacing) > tol_ft:
                problems.append(f"{here} is {d:.2f} ft, not a multiple of the "
                                f"{spacing:g} ft spacing")
            elif k >= 2:
                n = k - 1
                skips.append(f"{here} skips {n} position{'s' if n > 1 else ''} "
                             f"({d:.2f} ft)")
        prev = (i, s)
    return problems, skips


def _differ(a, b, tol: float) -> bool:
    try:
        return not math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=tol)
    except (TypeError, ValueError):
        return a != b


def tables_agree(a: list[dict], b: list[dict], *, keys: list[str], match: str,
                 tol: float = 0.005) -> list[str]:
    """Where two tables give the same rows (matched on `match`), the values
    under `keys` agree within `tol`; a row either table has and the other
    lacks is reported too."""
    out = []
    by_b = {}
    for row in b:
        by_b.setdefault(row.get(match), row)
    seen = set()
    for row in a:
        m = row.get(match)
        seen.add(m)
        other = by_b.get(m)
        if other is None:
            out.append(f"{match} {m}: in the first table, no partner in the second")
            continue
        for k in keys:
            if _differ(row.get(k), other.get(k), tol):
                out.append(f"{match} {m}: {k} is {row.get(k)} in the first table, "
                           f"{other.get(k)} in the second")
    for row in b:
        if row.get(match) not in seen:
            out.append(f"{match} {row.get(match)}: in the second table, no partner "
                       "in the first")
    return out
