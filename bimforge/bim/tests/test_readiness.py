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

import ifcopenshell.api.aggregate  # noqa: E402
import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402

from bimforge.bim.readiness import (  # noqa: E402
    COLUMNS, carries, elements, measure, render_grid)
from bimforge.bim.tests._conformance import (  # noqa: E402
    CONFORMANCE_SPECS, EXAMPLES, VARIANTS, X3, schemas_of)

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
             if X3 in schemas_of(_spec_doc(n), n)}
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
    assert "## Family readiness" in lines, (
        "ROADMAP.md has no '## Family readiness' heading over the grid")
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
    assert got == _recorded(name), failure(name, SPECS[name], got)


def _share(value, of: int) -> float:
    """How much of a column `value` is, to compare two rows by: none <
    a count < all, a count as the share of its row's elements."""
    if value == "none":
        return 0.0
    if value == "all":
        return 1.0
    return value / of


def changes(row: dict, got: dict) -> tuple[list, list]:
    """(lost, gained): the columns `got` carries less, and more, of than
    `row` says, each as (column, the row's value, the measured value). A
    count that moves only because the element count did, at the same
    share, is neither (the elements line says the row changed)."""
    lost, gained = [], []
    for c in COLUMNS:
        if row[c] == got[c]:
            continue
        was = _share(row[c], row["elements"])
        now = _share(got[c], got["elements"])
        if now < was:
            lost.append((c, row[c], got[c]))
        elif now > was:
            gained.append((c, row[c], got[c]))
    return lost, gained


def _block(name: str, row: dict, got: dict) -> str:
    """The row to paste for `name`: its grid label, the measured values,
    and its whys for the columns still short of all (a TODO for a column
    newly short)."""
    block = {"grid": row["grid"]} if "grid" in row else {}
    block.update(got)
    why = {c: (row.get("why") or {}).get(c, "TODO: say why")
           for c in COLUMNS if got[c] != "all"}
    if why:
        block["why"] = why
    text = yaml.safe_dump({name: block}, sort_keys=False, width=75)
    return "\n".join("  " + line for line in text.splitlines())


def failure(name: str, row: dict, got: dict) -> str:
    """What the carries test says when `got` is not `row`: what was lost
    (a regression), what was gained (raise the row), and the row to
    paste."""
    lost, gained = changes(row, got)
    out = [f"{name} does not carry its row in {READINESS.name}"]
    if row["elements"] != got["elements"]:
        out.append(f"elements changed: {row['elements']} -> "
                   f"{got['elements']}")
    if lost:
        out.append(f"LOST (regression): {_cells(lost)}")
    if gained:
        out.append(f"GAINED: raise the row: {_cells(gained)}")
    dropped = [c for c in COLUMNS
               if got[c] == "all" and c in (row.get("why") or {})]
    out.append("the row to paste" + (
        f" (the why of {', '.join(dropped)}, now all, is dropped)"
        if dropped else "") + ", and ROADMAP.md's grid with it:")
    out.append(_block(name, row, got))
    return "\n".join(out)


def _cells(items) -> str:
    return "; ".join(f"{c} {was} -> {now}" for c, was, now in items)


def test_a_failure_says_what_was_lost_and_what_gained():
    row = {"grid": "Fake", "elements": 10, "typed": "all", "class": 4,
           "dimensions": "none", "formulas": 5, "route": 5,
           "standard_qto": "none",
           "why": {"class": "the walls", "dimensions": "not yet",
                   "formulas": "not yet", "route": "the barriers",
                   "standard_qto": "proxies"}}
    got = {"elements": 20, "typed": 15, "class": "all",
           "dimensions": "none", "formulas": 10, "route": 8,
           "standard_qto": 1}
    lost, gained = changes(row, got)
    assert lost == [("typed", "all", 15), ("route", 5, 8)]
    assert gained == [("class", 4, "all"), ("standard_qto", "none", 1)]
    msg = failure("fake", row, got)
    assert "elements changed: 10 -> 20" in msg
    assert "LOST (regression): typed all -> 15; route 5 -> 8" in msg
    assert ("GAINED: raise the row: class 4 -> all; standard_qto none -> 1"
            in msg)
    assert "the why of class, now all, is dropped" in msg
    # 10 of 20 is 5 of 10: neither lost nor gained
    assert "formulas" not in msg.split("the row to paste")[0]
    pasted = yaml.safe_load(msg.split("grid with it:\n", 1)[1])["fake"]
    assert {k: v for k, v in pasted.items() if k != "why"} == {
        "grid": "Fake", **got}
    assert pasted["why"] == {"typed": "TODO: say why",
                             "dimensions": "not yet", "formulas": "not yet",
                             "route": "the barriers",
                             "standard_qto": "proxies"}


def test_a_failure_with_only_gains_says_no_regression():
    row = {"elements": 4, "typed": 2, "class": "all", "dimensions": "all",
           "formulas": "all", "route": "all", "standard_qto": "all",
           "why": {"typed": "the bolts"}}
    got = {k: v for k, v in row.items() if k != "why"}
    got["typed"] = "all"
    msg = failure("fake", row, got)
    assert "LOST" not in msg and "elements changed" not in msg
    assert "GAINED: raise the row: typed 2 -> all" in msg
    pasted = yaml.safe_load(msg.split("grid with it:\n", 1)[1])["fake"]
    assert pasted == got


def _file():
    f = ifcopenshell.file(schema=X3)
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    return f


def _entities(f, *classes):
    return [ifcopenshell.api.root.create_entity(f, ifc_class=c)
            for c in classes]


def _qto(f, element, name, props):
    qto = ifcopenshell.api.pset.add_qto(f, product=element, name=name)
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=props)
    return qto


def test_the_standard_set_is_the_one_of_the_class_written_as():
    """M.17's definition: a wall carries Qto_WallBaseQuantities; another
    Qto_ set (the old generic one, a slab's) is not its standard set, and
    a proxy has none to carry."""
    f = _file()
    wall, other, proxy = _entities(f, "IfcWall", "IfcWall",
                                   "IfcBuildingElementProxy")
    _qto(f, wall, "Qto_WallBaseQuantities", {"Length": 3.0})
    _qto(f, other, "Qto_BaseQuantities", {"Length": 3.0})
    _qto(f, other, "Qto_SlabBaseQuantities", {"GrossArea": 3.0})
    _qto(f, proxy, "Qto_BuildingElementProxyQuantities", {"NetVolume": 1.0})
    assert [carries(e)["standard_qto"] for e in (wall, other, proxy)] == [
        True, False, False]


def test_a_formula_counts_where_the_takeoff_reads_it():
    """In a takeoff set only: the body check is not one."""
    f = _file()
    wall, checked = _entities(f, "IfcWall", "IfcWall")
    for el, name in ((wall, "Qto_WallBaseQuantities"),
                     (checked, "Qto_BodyGeometryValidation")):
        qto = _qto(f, el, name, {"Length": 3.0})
        qto.Quantities[0].Formula = "EndStation - StartStation"
    assert carries(wall)["formulas"]
    assert not carries(checked)["formulas"]


def test_a_bodiless_aggregate_is_a_container_not_counted():
    """A run with no body of its own is not counted; its parts are, and
    so is an aggregate with a body, and an element on its own."""
    f = _file()
    run, part, bodied, sub, lone = _entities(
        f, "IfcRailing", "IfcMember", "IfcElementAssembly", "IfcMember",
        "IfcWall")
    ifcopenshell.api.aggregate.assign_object(f, products=[part],
                                             relating_object=run)
    ifcopenshell.api.aggregate.assign_object(f, products=[sub],
                                             relating_object=bodied)
    bodied.Representation = f.createIfcProductDefinitionShape(None, None, ())
    assert {e.id() for e in elements(f)} == {
        part.id(), bodied.id(), sub.id(), lone.id()}
