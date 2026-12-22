"""Tables read off plan sheets, checked before a family builds from them.

A pile layout, a post schedule or a tip-elevation table is transcribed by
hand or by an agent from the sheets, and the sheets themselves carry typos:
a station printed 72 ft out of order, two tables that give one pile two tip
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

# hundreds, '+', then exactly two digits of feet and any decimals
_PLUS = re.compile(r"^\s*(-?\d+)\+(\d{2}(?:\.\d*)?)\s*$")


def parse_station(value) -> float:
    """'16+91.31' -> 1691.31 ft; a finite number is feet already.

    Refused (ValueError): anything but exactly two digits between the '+' and
    the decimal point ('16+191.31', '16+9.31'), a second decimal point, a
    missing half, text, NaN and infinity. Not parsed, so refused too: a
    Unicode minus, a side suffix ('16+91.31 LT'), a station equation
    (BK/AH) and a plain number written as text ('1691.31')."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"station {value!r} is not a station")
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError(f"station {value!r} is not finite")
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


def _parsed(rows: list[dict], station: str) -> list[float | None]:
    out = []
    for row in rows:
        try:
            out.append(parse_station(row.get(station)))
        except ValueError:
            out.append(None)
    return out


def stationed_problems(rows: list[dict], *, station: str = "station",
                       spacing: float | None = None, tol_ft: float = 0.01,
                       label: str = "row") -> tuple[list[str], list[str]]:
    """(problems, skips) for a table whose rows run up station.

    A problem: a station that does not parse, one that is out of order, one
    that repeats within `tol_ft`, and with a `spacing`, a gap that is not a
    whole number of spacings within `tol_ft`. Each row is checked against the
    last good station, so one typo is one problem, high or low: a row above
    its neighbours (the next station falls back between the last good one and
    it) is reported as out of order and is not taken as the last good station.
    A gap of two or more spacings is a skip, reported apart: plans skip
    positions on purpose (a utility crossing), so a skip is a question, not
    an error.
    """
    problems, skips = [], []
    stations = _parsed(rows, station)
    prev = None                                  # (row index, station ft)
    for i, s in enumerate(stations):
        if s is None:
            problems.append(f"{_name(rows, i, label)}: station {rows[i].get(station)!r} "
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
        nxt = next((stations[j] for j in range(i + 1, len(stations))
                    if stations[j] is not None), None)
        if nxt is not None and prev[1] + tol_ft < nxt < s - tol_ft:
            problems.append(f"{_name(rows, i, label)}: station {sta(s)} is out of "
                            f"order between {sta(prev[1])} and {sta(nxt)}")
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


def _key(value):
    """A match value as both tables may write it: 109, 109.0 and '109' agree."""
    if value is None:
        return None
    text = str(value).strip()
    try:
        x = float(text)
    except ValueError:
        return text
    return int(x) if x.is_integer() else x


def _by_key(rows: list[dict], match: str, which: str, out: list[str]) -> dict:
    """{key: [rows]} in table order; a row with no `match` value is reported
    and left out, never paired with another such row."""
    groups: dict = {}
    for i, row in enumerate(rows):
        k = _key(row.get(match))
        if k is None or k == "":
            out.append(f"{which} table, row {i + 1}: no {match}")
            continue
        groups.setdefault(k, []).append(row)
    for k, group in groups.items():
        if len(group) > 1:
            out.append(f"{match} {k}: listed {len(group)} times in the {which} table")
    return groups


def tables_agree(a: list[dict], b: list[dict], *, keys: list[str], match: str,
                 tol: float = 0.005) -> list[str]:
    """Where two tables give the same rows (matched on `match`, so 109 and
    '109' are one row), the values under `keys` agree within `tol`. Also
    reported: a row either table has and the other lacks, a row with no
    `match` value, and a `match` value listed more than once in a table
    (each of its rows is still compared with each partner)."""
    out: list[str] = []
    by_a = _by_key(a, match, "first", out)
    by_b = _by_key(b, match, "second", out)
    for m, rows_a in by_a.items():
        rows_b = by_b.get(m)
        if rows_b is None:
            out.append(f"{match} {m}: in the first table, no partner in the second")
            continue
        for row in rows_a:
            for other in rows_b:
                for k in keys:
                    if _differ(row.get(k), other.get(k), tol):
                        out.append(f"{match} {m}: {k} is {row.get(k)} in the first "
                                   f"table, {other.get(k)} in the second")
    for m in by_b:
        if m not in by_a:
            out.append(f"{match} {m}: in the second table, no partner in the first")
    return out
