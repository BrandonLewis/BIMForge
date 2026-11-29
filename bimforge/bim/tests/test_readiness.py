"""Every family to one standard (W.17): each example and conformance spec,
built as the conformance suite builds it, carries exactly its row of
readiness.yaml, the columns of ROADMAP.md's "Family readiness" grid.

Exactly, both ways: a column a family has reached cannot be lost, and a
column gained fails until its row is raised, so the file (and the grid,
which is the file rendered) always says what the output carries. A column
short of `all` says why.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
yaml = pytest.importorskip("yaml")
# the conformance build the `built` fixture shares needs what it needs
pytest.importorskip("ifctester.ids")

from bimforge.bim.readiness import COLUMNS, measure, render_grid  # noqa: E402
from bimforge.bim.tests._conformance import (  # noqa: E402
    CONFORMANCE_SPECS, EXAMPLES, VARIANTS, X3, _schemas_of)

READINESS = Path(__file__).with_name("readiness.yaml")
ROADMAP = Path(__file__).resolve().parents[3] / "ROADMAP.md"
SPECS = yaml.safe_load(READINESS.read_text("utf-8"))["specs"]


def _spec_doc(name: str) -> dict:
    from importlib.resources import files
    example = files("bimforge.author") / "examples" / f"{name}.spec.yaml"
    path = example if example.is_file() else (CONFORMANCE_SPECS
                                              / f"{name}.spec.yaml")
    return yaml.safe_load(path.read_text("utf-8"))


def _recorded(name: str) -> dict:
    row = SPECS[name]
    return {k: row[k] for k in ("elements", *COLUMNS)}


def test_every_spec_built_on_ifc4x3_has_a_row():
    """A new example or conformance spec ships with its row."""
    built = {n for n in EXAMPLES + VARIANTS
             if X3 in _schemas_of(_spec_doc(n), n)}
    assert not built - set(SPECS), (
        f"specs with no row in {READINESS.name}: {sorted(built - set(SPECS))}")
    assert not set(SPECS) - built, (
        f"rows for no spec: {sorted(set(SPECS) - built)}")


@pytest.mark.parametrize("name", sorted(SPECS))
def test_a_row_says_why_for_each_column_short_of_all(name):
    row = SPECS[name]
    assert set(row) <= {"grid", "elements", "why", *COLUMNS}, name
    short = {c for c in COLUMNS if row[c] != "all"}
    why = set(row.get("why") or {})
    assert why == short, (
        f"{name}: columns short of all with no why: {sorted(short - why)}; "
        f"a why for a column that is all: {sorted(why - short)}")
    for c in COLUMNS:
        v = row[c]
        assert v in ("all", "none") or (
            isinstance(v, int) and 0 < v < row["elements"]), (name, c, v)


def _grid() -> str:
    return render_grid([(row["grid"], _recorded(name))
                        for name, row in SPECS.items() if "grid" in row])


def test_the_roadmap_grid_is_the_file_rendered():
    if not ROADMAP.is_file():
        pytest.skip("ROADMAP.md is not beside the package (an installed copy)")
    lines = ROADMAP.read_text("utf-8").splitlines()
    start = lines.index("## Family readiness")
    head = next(i for i in range(start, len(lines))
                if lines[i].startswith("| Family |"))
    end = next(i for i in range(head, len(lines))
               if not lines[i].startswith("|"))
    assert "\n".join(lines[head:end]) == _grid(), (
        "ROADMAP.md's Family readiness grid is not readiness.yaml rendered; "
        "replace it with:\n" + _grid())


@pytest.mark.parametrize("name", sorted(SPECS))
def test_a_spec_carries_its_row(built, name):
    path = built[name, X3]
    if isinstance(path, str):
        pytest.skip(path)
    got = measure(ifcopenshell.open(str(path)))
    assert got == _recorded(name), (
        f"{name} carries {got}, its row in {READINESS.name} says "
        f"{_recorded(name)}. A column lost is a regression; a column gained "
        f"raises the row (and says less why), and ROADMAP.md's grid with it")
