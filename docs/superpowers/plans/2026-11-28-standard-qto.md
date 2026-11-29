# Quantities in the standard sets (M.17) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every element's quantities are written in buildingSMART's standard quantity set for the class it is written as, under the standard names where the standard meaning is what BIMForge measured, and everything else in `BIMForge_BaseQuantities`; readers, checks, cost items and carry-forward follow, and the old generic `Qto_BaseQuantities` / `Qto_TakeoffBaseQuantities` are written alongside for one overlap release (0.1.135) before 0.1.136 drops them.

**Architecture:** One new module, `bimforge/author/standard_qto.py`, holds the reviewed table (`ROWS`), the class-to-set lookup over ifcopenshell's quantity templates, `place()` (BIMForge's computed quantities plus a family's `standard_qto` in, `{set: rows}` out, each quantity in exactly one set), `write_set()` (the one writer `emit_ifc` and `dxf2bim` both call), and the generator and reader of the shipped moves file `bimforge/bim/contract/qto_moves.json`. `emit_ifc` keeps writing `Qto_BaseQuantities` (and a family's own standard set) inside the element loop, where they always were, and writes every other new set after the GlobalId sweep with keyed GlobalIds, so no recorded GlobalId moves. Readers rank sets (standard > `BIMForge_BaseQuantities` > old); the gate, `carry_forward`, `model_elements --form-area` and `estimate5d` use the table and the moves file.

**Tech Stack:** Python 3.11+, ifcopenshell 0.9.x (`ifcopenshell.util.pset` templates), pytest, PyYAML, ifctester (`bimforge[ids]`, for the conformance suite), GitHub Actions (`bsi-rules` job).

**Spec:** `docs/superpowers/specs/2026-11-28-standard-qto-design.md`. Roadmap rows M.17 and C.14.

---

## Spec refinements (decided here; the controller confirms before Task 1)

The spec is implemented in full; these points are where the code forced a choice the spec does not state, or where the code contradicts the table.

1. **A column's and a member's Length stay out of their standard sets.** The spec's table puts Length in `Qto_ColumnBaseQuantities` and `Qto_MemberBaseQuantities`. The conformance outputs show BIMForge's Length on those classes is the footprint's long side: `bridge-standard`'s "B2 column 1" has Length 1.08 m and Height 8.82 m; `tubular-handrail`'s "NB post 1" (an `IfcMember`) has Length 0.092 m and Height 0.635 m. The template's Length is the member's length. By the spec's own rule ("a name goes in only when its template definition is what BIMForge measured") those rows take CrossSectionArea, GrossVolume and GrossWeight only, and Length goes to `BIMForge_BaseQuantities`. Beam and pile keep Length (a beam's footprint length is its length; a pile is swept along its length). One line in `ROWS` flips it if the controller wants the table as written.
2. **Rows for plate, pipe segment and covering.** BIMForge writes `IfcPlate`, `IfcPipeSegment` (build) and `IfcCovering` (dxf2bim) today, each with a template set, and the spec says such a class "gets a row when a family writes that class". Conservative rows: `Qto_PlateBaseQuantities` GrossVolume, GrossWeight (its Width is the thickness; its GrossArea is the plate's face, not BIMForge's footprint); `Qto_PipeSegmentBaseQuantities` Length, GrossWeight; `Qto_CoveringBaseQuantities` GrossArea.
3. **GlobalIds.** The sweep numbers every un-keyed root by file position (`root/{i}/{class}`), so a set written inside the element loop renumbers every later root and fails `test_example_globalids`. So the loop writes exactly what it wrote before (`Qto_BaseQuantities`, then a family's own standard set, now built by `place`), and every other new set is written after the sweep, keyed `qto/<element GlobalId>/<set>` and its relationship `rel/IfcRelDefinesByProperties/<set GlobalId>`, as `BIMForge_Dimensions` is. The IFC4 golden digests (`test_ifc4_golden.py`) do change (new entities) and are re-recorded.
4. **A family value and a measured one for the same standard name must agree** (relative 1e-6), else `place` raises; the written quantity carries the measured value and the M.3 formula, else the family's formula. The two existing tests that wrote a family Length of 999 ft and asserted the readers ignored it are replaced by a refusal test.
5. **"A name stated with two different values fails"** fails the formula that reads that name, not every formula of the element: a family may give a prismatic wall's standard Width (thickness) while `BIMForge_BaseQuantities` holds the mean width, as the spec allows.
6. **dxf2bim's wall and slab.** dxf2bim always wrote a slab's and a wall's quantities under the standard set's name (`Qto_SlabBaseQuantities`, `Qto_WallBaseQuantities`), so there is no separate old set to keep for them. dxf2bim gives the measures it knows have the standard meaning as a family gives `standard_qto`: an area slab's Width (its extrusion depth, the thickness, as the spec says) and a linear wall's Width and Height (a constant-section prism: the rule's width and the extrusion height). Those sets are therefore unchanged; an area-drawn wall's Width and Perimeter move to `BIMForge_BaseQuantities` and its GrossArea becomes `GrossFootPrintArea`. Every other dxf2bim class keeps `Qto_TakeoffBaseQuantities` through the overlap.
7. **`carry_forward` moves a check only where the rebuilt element states the destination**, so a rebuild of an older file is left as it was (the existing "gone" test on a file with no quantity set at all still reads gone).
8. **`estimate5d`.** `assign_cost_item_quantity(prop_name=...)` references every same-named quantity of an element's sets: through the overlap that is the old set's and the new set's both (the road corridor's Length items already reference two today). `estimate5d` now assigns control and sets `CostQuantities` to the one quantity it priced. A file "states the new sets" when, for every element carrying an old set, each of its quantities is also in the element's other sets (by name or alias); then every item reads the new sets only. Otherwise each element reads its old set where it has one: an older road-corridor file (a course's GrossVolume only in `Qto_BaseQuantities`) never mixes.
9. **A reader alias for the wall's footprint.** For "takeoff and model-elements read a file with only the new sets ... and give the same answer", a takeoff map's `GrossArea` must resolve on a wall that states it as `GrossFootPrintArea` / `GrossFootprintArea`: added to `MEASURE_ALIASES` and `MEASURE_DIM`.
10. **The no-old-sets CI file.** An emit keyword `legacy_qto=True` and the spec output key `outputs.ifc_legacy_qto: false`, used by one conformance spec (`standard-qto-only`, the B3 example's wall) and by nothing else. Its outputs are listed under GRF005 in `scripts/bsi_baseline.yaml` and not under QTY001, so `scripts/bsi_rules.py` fails on any QTY001 finding on them.
11. **A family set on an element written as another class** (the IFC4 proxy fallback, the #364 cut rewrite) is dropped, as today: its family-only values (a course's Thickness, a cut's LooseVolume) are not moved into `BIMForge_BaseQuantities`.
12. **A course's GrossVolume goes to `BIMForge_BaseQuantities`** (the table's course row is "as the road corridor writes them today": Length, Width, Thickness, Volume), although the course template also defines GrossVolume.

## Repo conventions (read first)

- Run tests: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider <paths>`. The full suite takes about 49 minutes; tasks run targeted files, the final task runs everything once.
- ifctester and the terrain extras are installed locally (`bimforge.terrain.testing.missing_terrain_deps()` is empty); the conformance suite needs both. If either is missing: `C:/Python314/python.exe -m pip install ifctester`, and install the names `missing_terrain_deps()` prints.
- Most files are CRLF (`emit_ifc.py`, `ifc_takeoff.py`, `dxf2bim.py`, `carry_forward.py`, `test_conformance.py`, `test_emit.py`, `CHANGELOG.md`, `ROADMAP.md`, `README.md`, `pyproject.toml`, `scripts/bsi_baseline.yaml`). Edit with the Edit tool, or in Python with `open(..., newline="")`; never rewrite a file's line endings. Git Bash heredocs eat backslashes: never write file content through one.
- Never use bare `git stash`. To set work aside use a WIP commit.
- `python scripts/deorg_scan.py` must stay clean: no machine paths, no bid numbers in code, fixtures or docs. Write repo-relative paths and `out/conformance`.
- Commit messages end with the two trailer lines:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828
  ```
  Commit with `git commit -m "<subject>" -m "<trailer lines>"` (two `-m`, the second holding both lines).
- Work on branch `docs/m17-standard-qto-design` in its worktree (the controller may cut a `feat/` branch from it).
- Versions: this work ships in 0.1.135 (the overlap); 0.1.136 drops the old sets.

## File structure

| File | Responsibility |
|---|---|
| `bimforge/author/standard_qto.py` (create) | `ROWS` (the reviewed table), `standard_set`, `template_quantities`, `place`, `write_set`, `moves`, `moved`, `moves_table`, `python -m` entry that writes the moves file |
| `bimforge/bim/contract/qto_moves.json` (create, generated) | per schema and class, `old set.name -> new set.name` for every quantity BIMForge writes |
| `pyproject.toml` (modify) | `contract/*.json` in `bimforge.bim` package data |
| `bimforge/author/emit_ifc.py` (modify) | the loop writes `Qto_BaseQuantities` (unless `legacy_qto=False`) and a family's own standard set; `_quantity_sets` writes the rest after the sweep, keyed; `volume_formula` checks names over both sets; the old `_standard_quantity` goes |
| `bimforge/author/families/registry.py` (modify) | `outputs.ifc_legacy_qto` passed to `emit_ifc(legacy_qto=)` |
| `bimforge/author/model.py` (modify) | `Element.standard_qto` docstring: what a family gives, `count`/`weight` measures |
| `bimforge/author/gate.py` (modify) | `formula_issues` resolves a new-set formula over the standard set, `BIMForge_BaseQuantities` and `BIMForge_Dimensions`; a name stated twice with two values fails |
| `bimforge/bim/ifc_takeoff.py` (modify) | `set_rank`, standard-first `quantity_sets`, `quantity_entities(sets=)`, `states_new_sets`, new `MEASURE_DIM` names and the footprint alias |
| `bimforge/bim/ifc2gis.py` (modify) | standard-first order |
| `bimforge/bim/model_elements.py` (modify) | `_pick` standard-first, `source` the set read, `--form-area` follows an old `Set.Name` through the moves |
| `bimforge/bim/checks.py` (modify) | a missing quantity's error names the class's standard set |
| `bimforge/bim/carry_forward.py` (modify) | `_move_checks`: an old-set check moved by the moves file, reported in `CarryReport.moved` |
| `bimforge/bim/cli.py` (modify) | `check --what` and `--form-area` help; carry report prints the moves |
| `bimforge/bim/estimate5d.py` (modify) | cost items reference the one priced quantity, from the new sets when the file states them |
| `bimforge/bim/dxf2bim.py` (modify) | `_write_quantities`: standard set + `BIMForge_BaseQuantities` by the table, `Qto_TakeoffBaseQuantities` kept through the overlap |
| `bimforge/bim/tests/conformance_specs/standard-qto-only.spec.yaml` (create) | the B3 wall built without the old sets |
| `bimforge/bim/tests/test_conformance.py` (modify) | standard sets are the templates'; moves match the build; takeoff identical across set families; dxf2bim |
| `scripts/bsi_baseline.yaml` (modify) | the new outputs under GRF005; QTY001's `why` |
| `bimforge/author/tests/test_standard_qto.py` (create) | the table, `place`, `write_set`, the moves file |
| `bimforge/bim/tests/test_standard_qto_readers.py` (create) | takeoff, model-elements and ifc2gis on all three sets and on the new ones alone |
| `bimforge/bim/tests/test_carry_forward_moves.py` (create) | the wall's three moves |
| `bimforge/bim/tests/test_dxf2bim_qto.py` (create) | column, slab, proxy, wall |
| `bimforge/author/tests/test_emit.py`, `test_gate_file_issues.py`, `test_ifc4_golden.py`, `test_dictionary.py`, `test_road_corridor.py`, `bimforge/bim/tests/test_estimate5d.py`, `test_checks.py` (modify) | the writer, the gate, re-recorded digests, tests that read one set by position |
| `docs/ifc-inventory.json`, `docs/ifc-inventory.md` (regenerate) | the inventory (C.9) |
| `README.md`, `bimforge/bim/takeoff_workbook.py`, `CHANGELOG.md`, `ROADMAP.md` (modify) | docs |

---

### Task 1: The table and `place`

**Files:**
- Create: `bimforge/author/standard_qto.py`
- Test: `bimforge/author/tests/test_standard_qto.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `bimforge/author/tests/test_standard_qto.py`:

```python
"""The table that places every quantity (M.17), held to buildingSMART's
quantity templates on IFC4X3 and IFC4."""
import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.util.pset  # noqa: E402

from bimforge.author import standard_qto as sq  # noqa: E402

X3 = "IFC4X3_ADD2"
FT = 0.3048006096012192


def _names(rows):
    return [n for _e, n, _v, _f in rows]


def test_every_row_names_only_template_quantities_of_their_measure():
    for set_name in sq.ROWS:
        on = [s for s in sq.SCHEMAS if sq.template_quantities(s, set_name)]
        assert on, f"{set_name}: no template on any schema"
        for schema in on:
            tpl = sq.template_quantities(schema, set_name)
            for ours, std in sq.row(schema, set_name).items():
                assert std in tpl, (schema, set_name, std)
                assert tpl[std] == sq.BIMFORGE_NAMES[ours], (schema, set_name,
                                                             ours, std)


@pytest.mark.parametrize("schema", sq.SCHEMAS)
def test_every_written_class_gets_the_set_its_templates_apply(schema):
    tpl = ifcopenshell.util.pset.get_template(schema)
    for cls in sq.WRITTEN_CLASSES:
        if not sq.schema_has(schema, cls):
            continue
        offered = {n for n in tpl.get_applicable_names(cls, qto_only=True)
                   if n.startswith("Qto_")} - {"Qto_BodyGeometryValidation"}
        # a set the templates offer for a class we write has a row, but
        # the proxy's, which holds only Net quantities
        assert not (offered - set(sq.ROWS)
                    - {"Qto_BuildingElementProxyQuantities"}), (cls, offered)
        std = sq.standard_set(schema, cls)
        assert std is None or std in offered, (cls, std, offered)
        if std is None:
            assert not offered & set(sq.ROWS), (cls, offered)


def test_a_wall_is_placed_by_the_table_not_by_name():
    computed = [("IfcQuantityCount", "Count", 1),
                ("IfcQuantityVolume", "GrossVolume", 2.0),
                ("IfcQuantityArea", "GrossArea", 3.0),
                ("IfcQuantityLength", "Perimeter", 8.0),
                ("IfcQuantityLength", "Height", 0.6),
                ("IfcQuantityLength", "Length", 3.0),
                ("IfcQuantityLength", "Width", 1.0)]
    placed = sq.place(X3, "IfcWall", computed,
                      volume_formula="Length * Width * Height")
    assert list(placed) == ["Qto_WallBaseQuantities", sq.BIMFORGE_SET]
    std = placed["Qto_WallBaseQuantities"]
    assert _names(std) == ["Length", "GrossFootPrintArea", "GrossVolume"]
    assert {n: (v, fm) for _e, n, v, fm in std}["GrossVolume"] == (
        2.0, "Length * Width * Height")
    # the volume-equivalent Height and the mean Width are BIMForge's own
    assert _names(placed[sq.BIMFORGE_SET]) == ["Count", "Perimeter",
                                               "Height", "Width"]


def test_ifc4_spells_the_walls_footprint_its_own_way():
    placed = sq.place("IFC4", "IfcWall",
                      [("IfcQuantityArea", "GrossArea", 3.0)])
    assert _names(placed["Qto_WallBaseQuantities"]) == ["GrossFootprintArea"]


def test_every_quantity_is_in_exactly_one_set():
    computed = [(ent, name, 1.0) for name, ent in sq.BIMFORGE_NAMES.items()]
    for schema in sq.SCHEMAS:
        for cls in sq.WRITTEN_CLASSES:
            if not sq.schema_has(schema, cls):
                continue
            placed = sq.place(schema, cls, computed)
            assert set(placed) <= {sq.standard_set(schema, cls),
                                   sq.BIMFORGE_SET}, (schema, cls)
            assert sum(len(rows) for rows in placed.values()) == len(computed)


def test_reinforcing_takes_count_and_its_weight_as_weight():
    placed = sq.place(X3, "IfcReinforcingBar",
                      [("IfcQuantityCount", "Count", 2),
                       ("IfcQuantityLength", "Length", 1.5),
                       ("IfcQuantityWeight", "GrossWeight", 1.5)])
    assert list(placed) == ["Qto_ReinforcingElementBaseQuantities"]
    assert _names(placed["Qto_ReinforcingElementBaseQuantities"]) == [
        "Count", "Length", "Weight"]


def test_a_columns_plan_length_stays_out_of_its_standard_set():
    placed = sq.place(X3, "IfcColumn",
                      [("IfcQuantityLength", "Length", 1.08),
                       ("IfcQuantityVolume", "GrossVolume", 10.3)])
    assert _names(placed["Qto_ColumnBaseQuantities"]) == ["GrossVolume"]
    assert _names(placed[sq.BIMFORGE_SET]) == ["Length"]


@pytest.mark.parametrize("cls", [
    "IfcBuildingElementProxy", "IfcDiscreteAccessory", "IfcMechanicalFastener",
    "IfcElementAssembly", "IfcEarthworksElement", "IfcBearing",
    "IfcGeographicElement"])
def test_a_class_with_no_standard_set_has_bimforges_alone(cls):
    placed = sq.place(X3, cls, [("IfcQuantityVolume", "GrossVolume", 1.0)])
    assert list(placed) == [sq.BIMFORGE_SET]


def test_an_ifc4x3_class_on_ifc4_has_no_standard_set():
    assert sq.standard_set("IFC4", "IfcCourse") is None
    assert sq.standard_set("IFC4", "IfcBuildingElementProxy") is None


def test_a_family_gives_what_only_it_knows():
    family = {"Qto_CourseBaseQuantities": {
        "Length": ("length", 100.0, "EndStation - StartStation"),
        "Width": ("length", 24.0), "Thickness": ("length", 0.4),
        "Volume": ("volume", 960.0)}}
    computed = [("IfcQuantityCount", "Count", 1),
                ("IfcQuantityVolume", "GrossVolume", 960.0 * FT ** 3),
                ("IfcQuantityLength", "Length", 100.0 * FT)]
    placed = sq.place(X3, "IfcCourse", computed, family, ft_to_m=FT)
    std = placed["Qto_CourseBaseQuantities"]
    assert _names(std) == ["Length", "Width", "Thickness", "Volume"]
    length = std[0]
    assert length[2] == pytest.approx(100.0 * FT)
    assert length[3] == "EndStation - StartStation"
    assert _names(placed[sq.BIMFORGE_SET]) == ["Count", "GrossVolume"]


def test_a_family_value_the_build_measured_differently_is_refused():
    with pytest.raises(ValueError, match="999"):
        sq.place(X3, "IfcFooting", [("IfcQuantityLength", "Length", 4 * FT)],
                 {"Qto_FootingBaseQuantities": {"Length": ("length", 999.0)}},
                 ft_to_m=FT)


@pytest.mark.parametrize("family, why", [
    ({"Qto_FootingBaseQuantities": {"Depth": ("length", 1.0)}},
     "no quantity 'Depth'"),
    ({"Qto_FootingBaseQuantities": {"Length": ("furlong", 1.0)}}, "furlong"),
    ({"Qto_FootingBaseQuantities": {"Length": ("area", 1.0)}},
     "IfcQuantityLength"),
    ({"Qto_WallBaseQuantities": {"Length": ("length", 1.0)}},
     "standard quantity set of IfcFooting"),
])
def test_a_family_set_the_template_does_not_define_is_refused(family, why):
    with pytest.raises(ValueError, match=why):
        sq.place(X3, "IfcFooting", [], family)


def test_a_weight_and_a_count_convert_from_the_feet_domain():
    placed = sq.place(X3, "IfcReinforcingBar", [], {
        "Qto_ReinforcingElementBaseQuantities": {
            "Weight": ("weight", 10.0), "Count": ("count", 3)}})
    rows = {n: (e, v) for e, n, v, _f in
            placed["Qto_ReinforcingElementBaseQuantities"]}
    assert rows["Count"] == ("IfcQuantityCount", 3.0)
    assert rows["Weight"][0] == "IfcQuantityWeight"
    assert rows["Weight"][1] == pytest.approx(10.0 * 0.45359237)


def test_an_empty_family_set_adds_nothing():
    placed = sq.place(X3, "IfcFooting",
                      [("IfcQuantityLength", "Length", 1.0)],
                      {"Qto_FootingBaseQuantities": {}})
    assert _names(placed["Qto_FootingBaseQuantities"]) == ["Length"]


def test_write_set_writes_a_count_as_an_integer_and_the_method():
    f = ifcopenshell.file(schema=X3)
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall")
    qto = sq.write_set(f, wall, sq.BIMFORGE_SET, [
        ("IfcQuantityCount", "Count", 2.0, None),
        ("IfcQuantityVolume", "GrossVolume", 1.5, "Length * Width * Height")])
    assert qto.MethodOfMeasurement == "BaseQuantities"
    count, vol = qto.Quantities
    assert count.CountValue == 2 and isinstance(count.CountValue, int)
    assert vol.VolumeValue == 1.5
    assert vol.Formula == "Length * Width * Height"
    assert count.Formula is None
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_standard_qto.py`
Expected: FAIL at collection, `ModuleNotFoundError: No module named 'bimforge.author.standard_qto'`.

- [ ] **Step 3: Write the module**

Create `bimforge/author/standard_qto.py`:

```python
"""Which set each quantity is written in (roadmap M.17).

Every element's quantities go in buildingSMART's standard quantity set for
the class it is WRITTEN as (ifcopenshell's quantity templates name it),
under the standard names, where the standard meaning is what BIMForge
measured; everything else goes in BIMForge_BaseQuantities. Each quantity is
stated in one of the two, never both, with the value and unit
emit_ifc.base_quantities computed. What goes where is decided by ROWS, a
reviewed table, not by matching names: a name goes in only when its
template definition is what BIMForge's value is. test_standard_qto holds
ROWS to the templates on IFC4X3 and IFC4.

Left out on purpose, so in BIMForge_BaseQuantities:
- Width and Height: the standard sets mean a prismatic element's thickness
  and nominal height; BIMForge's Width is the footprint's mean width
  (L x W = GrossArea) and its Height volume-equivalent (V / GrossArea).
- A slab's Length and Depth: the template gives them for a rectangular
  slab only.
- OuterSurfaceArea: defined without the end caps; surface_sf is not.
- A column's and a member's Length: BIMForge's is the footprint's long
  side (a post's or a column's plan dimension), not the member's length.
- Qto_BuildingElementProxyQuantities: it holds only Net quantities.

A family that knows a standard value (a course's Thickness, a prismatic
wall's thickness) gives it through Element.standard_qto, and `place` puts
it in the standard set with the rest. One code path, `write_set`, writes
every set, for emit_ifc and dxf2bim alike.

The old generic sets (Qto_BaseQuantities; dxf2bim's
Qto_TakeoffBaseQuantities) are written beside the new ones through the
overlap release, 0.1.135, and dropped in 0.1.136. Where each of their
quantities is stated now ships as bimforge/bim/contract/qto_moves.json,
generated from this table:

    python -m bimforge.author.standard_qto          # write it
    python -m bimforge.author.standard_qto --table  # the release notes'
"""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

#: BIMForge's own set: every quantity the class's standard set does not take
BIMFORGE_SET = "BIMForge_BaseQuantities"
#: the old generic sets: written through 0.1.135, dropped in 0.1.136
LEGACY_SET = "Qto_BaseQuantities"
LEGACY_TAKEOFF_SET = "Qto_TakeoffBaseQuantities"
LEGACY_SETS = (LEGACY_SET, LEGACY_TAKEOFF_SET)
#: the template set every class is offered, which is no takeoff
_NOT_A_TAKEOFF = "Qto_BodyGeometryValidation"
#: the template schemas, by ifcopenshell.util.pset's names
SCHEMAS = ("IFC4X3", "IFC4")
_WRAPPER = {"IFC4X3": "IFC4X3_ADD2", "IFC4": "IFC4"}

_SWEPT = {"Length": "Length", "CrossSectionArea": "CrossSectionArea",
          "GrossVolume": "GrossVolume", "GrossWeight": "GrossWeight"}
_UPRIGHT = {"CrossSectionArea": "CrossSectionArea",
            "GrossVolume": "GrossVolume", "GrossWeight": "GrossWeight"}

#: standard set -> {BIMForge quantity name: the standard name it is written
#: under}. GrossFootPrintArea is IFC4X3's spelling; SPELLING has IFC4's.
#: The course and earthworks rows take the measured Length; the rest of
#: those sets is what the road corridor gives (Element.standard_qto).
ROWS = {
    "Qto_WallBaseQuantities": {"Length": "Length",
                               "GrossArea": "GrossFootPrintArea",
                               "GrossVolume": "GrossVolume",
                               "GrossWeight": "GrossWeight"},
    "Qto_FootingBaseQuantities": dict(_SWEPT),
    "Qto_SlabBaseQuantities": {"GrossArea": "GrossArea",
                               "Perimeter": "Perimeter",
                               "GrossVolume": "GrossVolume",
                               "GrossWeight": "GrossWeight"},
    "Qto_BeamBaseQuantities": dict(_SWEPT),
    "Qto_ColumnBaseQuantities": dict(_UPRIGHT),
    "Qto_MemberBaseQuantities": dict(_UPRIGHT),
    "Qto_PileBaseQuantities": dict(_SWEPT),
    "Qto_PlateBaseQuantities": {"GrossVolume": "GrossVolume",
                                "GrossWeight": "GrossWeight"},
    "Qto_PipeSegmentBaseQuantities": {"Length": "Length",
                                      "GrossWeight": "GrossWeight"},
    "Qto_CoveringBaseQuantities": {"GrossArea": "GrossArea"},
    "Qto_ReinforcingElementBaseQuantities": {"Count": "Count",
                                             "Length": "Length",
                                             "GrossWeight": "Weight"},
    "Qto_RailingBaseQuantities": {"Length": "Length"},
    "Qto_CourseBaseQuantities": {"Length": "Length"},
    "Qto_EarthworksCutBaseQuantities": {"Length": "Length"},
    "Qto_EarthworksFillBaseQuantities": {"Length": "Length"},
}

#: a standard name each schema spells its own way
SPELLING = {"IFC4": {"GrossFootPrintArea": "GrossFootprintArea"}}

#: every name emit_ifc.base_quantities writes, with its entity
BIMFORGE_NAMES = {
    "Count": "IfcQuantityCount", "GrossVolume": "IfcQuantityVolume",
    "GrossArea": "IfcQuantityArea", "Perimeter": "IfcQuantityLength",
    "Height": "IfcQuantityLength", "Length": "IfcQuantityLength",
    "Width": "IfcQuantityLength", "CrossSectionArea": "IfcQuantityArea",
    "OuterSurfaceArea": "IfcQuantityArea", "GrossWeight": "IfcQuantityWeight",
}

#: every class build and dxf2bim write quantities on; test_conformance
#: fails on an output element of a class not here
WRITTEN_CLASSES = (
    "IfcBeam", "IfcBearing", "IfcBuildingElementProxy", "IfcColumn",
    "IfcCourse", "IfcCovering", "IfcDiscreteAccessory", "IfcEarthworksCut",
    "IfcEarthworksElement", "IfcEarthworksFill", "IfcElementAssembly",
    "IfcFooting", "IfcGeographicElement", "IfcMechanicalFastener",
    "IfcMember", "IfcPile", "IfcPipeSegment", "IfcPlate", "IfcRailing",
    "IfcReinforcingBar", "IfcSlab", "IfcWall",
)

#: Element.standard_qto measure -> its IfcQuantity entity
MEASURES = {"length": "IfcQuantityLength", "area": "IfcQuantityArea",
            "volume": "IfcQuantityVolume", "count": "IfcQuantityCount",
            "weight": "IfcQuantityWeight"}
LB_TO_KG = 0.45359237

VALUE_ATTR = {"IfcQuantityArea": "AreaValue",
              "IfcQuantityLength": "LengthValue",
              "IfcQuantityVolume": "VolumeValue",
              "IfcQuantityCount": "CountValue",
              "IfcQuantityWeight": "WeightValue"}
_TEMPLATE_ENTITY = {"Q_LENGTH": "IfcQuantityLength", "Q_AREA": "IfcQuantityArea",
                    "Q_VOLUME": "IfcQuantityVolume", "Q_COUNT": "IfcQuantityCount",
                    "Q_WEIGHT": "IfcQuantityWeight", "Q_TIME": "IfcQuantityTime"}

#: how far a family's value may stray from the one the build measured
AGREE = 1e-6

MOVES_PATH = Path(__file__).resolve().parents[1] / "bim" / "contract" / "qto_moves.json"
MOVES_FORMAT = "bimforge-qto-moves/1"


def schema_key(schema: str | None) -> str | None:
    """'IFC4X3' for any IFC4X3 schema, 'IFC4' for IFC4, else None."""
    s = (schema or "").upper()
    if s.startswith("IFC4X3"):
        return "IFC4X3"
    return "IFC4" if s == "IFC4" else None


@lru_cache(maxsize=None)
def _template(key: str):
    import ifcopenshell.util.pset
    return ifcopenshell.util.pset.get_template(key)


def schema_has(schema: str, ifc_class: str) -> bool:
    """Whether the schema declares the class."""
    import ifcopenshell.ifcopenshell_wrapper as wrapper
    key = schema_key(schema)
    if key is None:
        return False
    try:
        wrapper.schema_by_name(_WRAPPER[key]).declaration_by_name(ifc_class)
        return True
    except RuntimeError:
        return False


@lru_cache(maxsize=None)
def template_quantities(schema: str, set_name: str) -> dict | None:
    """{quantity name: IfcQuantity entity} the set's template defines on
    the schema, in the template's order; None when it has no such set."""
    key = schema_key(schema)
    if key is None:
        return None
    d = _template(key).get_by_name(set_name)
    if d is None:
        return None
    return {p.Name: _TEMPLATE_ENTITY.get(p.TemplateType)
            for p in d.HasPropertyTemplates or ()}


@lru_cache(maxsize=None)
def standard_set(schema: str, ifc_class: str) -> str | None:
    """The standard set the templates apply to `ifc_class` on the schema
    and the table has a row for, or None (no such set, or one the table
    leaves out, such as the proxy's)."""
    key = schema_key(schema)
    if key is None or not schema_has(key, ifc_class):
        return None
    names = _template(key).get_applicable_names(ifc_class, qto_only=True)
    ours = sorted(n for n in names if n in ROWS and n != _NOT_A_TAKEOFF)
    if len(ours) > 1:
        raise RuntimeError(f"{ifc_class} on {key}: the table has rows for "
                           f"{ours}; one class takes one standard set")
    return ours[0] if ours else None


def row(schema: str, set_name: str) -> dict:
    """{BIMForge name: standard name} of `set_name`, spelled for the schema."""
    spell = SPELLING.get(schema_key(schema), {})
    return {ours: spell.get(std, std)
            for ours, std in ROWS.get(set_name, {}).items()}


def _family_value(label: str, set_name: str, name: str, spec,
                  ft_to_m: float):
    """(entity, measure, SI value, formula) of one Element.standard_qto
    entry: (measure, value) or (measure, value, formula), the value in the
    feet domain (a weight in lb)."""
    measure, value = spec[0], spec[1]
    if measure not in MEASURES:
        raise ValueError(f"{label}: standard quantity {set_name}.{name}: "
                         f"measure {measure!r} is not one of "
                         f"{sorted(MEASURES)}")
    factor = {"length": ft_to_m, "area": ft_to_m ** 2,
              "volume": ft_to_m ** 3, "count": 1.0,
              "weight": LB_TO_KG}[measure]
    formula = spec[2] if len(spec) > 2 else None
    return MEASURES[measure], measure, float(value) * factor, formula


def place(schema: str, ifc_class: str, computed, family=None, *,
          ft_to_m: float = 1.0, volume_formula: str | None = None,
          label: str = "element") -> dict:
    """{set name: [(entity, name, SI value, formula)]} for one element
    written as `ifc_class` on `schema`: its standard set first (in the
    template's order), then BIMForge_BaseQuantities; an empty set is left
    out. `computed` is base_quantities' [(entity, name, SI value)];
    `family` an Element.standard_qto (feet domain) for the class written;
    `volume_formula` the M.3 Formula of GrossVolume, wherever it lands.

    A family set the class does not take, a name its template does not
    define, a measure of the wrong kind, or a value the build measured
    differently (beyond AGREE) raises ValueError. Where the family and the
    build give one standard name, the build's value is written with its
    formula, else the family's."""
    key = schema_key(schema)
    std = standard_set(schema, ifc_class)
    tpl = template_quantities(schema, std) if std else {}
    to_std = row(schema, std) if std else {}
    standard: dict = {}
    own: list = []
    for ent, name, value in computed:
        formula = volume_formula if name == "GrossVolume" else None
        if name in to_std:
            standard[to_std[name]] = [ent, float(value), formula]
        else:
            own.append((ent, name, float(value), formula))
    for set_name, values in (family or {}).items():
        if not values:
            continue                    # a set needs at least one quantity
        if set_name != std:
            raise ValueError(f"{label}: standard_qto names {set_name}, but "
                             f"the standard quantity set of {ifc_class} on "
                             f"{key} is {std or 'none'}")
        for name, spec in values.items():
            ent, measure, v, formula = _family_value(label, set_name, name,
                                                     spec, ft_to_m)
            if name not in tpl:
                raise ValueError(f"{label}: {set_name} has no quantity "
                                 f"{name!r} (its template names "
                                 f"{', '.join(tpl)})")
            if tpl[name] != ent:
                raise ValueError(f"{label}: {set_name}.{name} is an "
                                 f"{tpl[name]}, not a {measure} measure")
            if name in standard:
                have = standard[name]
                if abs(have[1] - v) > AGREE * max(abs(have[1]), 1e-12):
                    raise ValueError(
                        f"{label}: standard_qto gives {set_name}.{name} as "
                        f"{spec[1]!r} ({v:.9g} in the file's units), but the "
                        f"build measured {have[1]:.9g}")
                have[2] = have[2] or formula
            else:
                standard[name] = [ent, v, formula]
    out: dict = {}
    rows = [(standard[n][0], n, standard[n][1], standard[n][2])
            for n in tpl if n in standard]
    if rows:
        out[std] = rows
    if own:
        out[BIMFORGE_SET] = own
    return out


def write_set(f, product, name: str, rows):
    """One IfcElementQuantity `name` on `product` holding `rows` [(entity,
    name, SI value, formula)], MethodOfMeasurement BaseQuantities (as
    pset.add_qto writes it), a count as an integer (IFC4X3's IfcCountMeasure
    is one). Returns the set."""
    import ifcopenshell.api.pset
    qto = ifcopenshell.api.pset.add_qto(f, product=product, name=name)
    quantities = []
    for ent, qname, value, formula in rows:
        q = f.create_entity(ent, Name=qname)
        setattr(q, VALUE_ATTR[ent], int(round(value))
                if ent == "IfcQuantityCount" else float(value))
        if formula:
            q.Formula = formula
        quantities.append(q)
    qto.Quantities = tuple(quantities)
    return qto
```

- [ ] **Step 4: Run the tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_standard_qto.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add bimforge/author/standard_qto.py bimforge/author/tests/test_standard_qto.py
git commit -m "M.17: the table that places every quantity" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 2: The moves file

**Files:**
- Modify: `bimforge/author/standard_qto.py` (append)
- Create: `bimforge/bim/contract/qto_moves.json` (generated)
- Modify: `pyproject.toml` (package data)
- Test: `bimforge/author/tests/test_standard_qto.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/author/tests/test_standard_qto.py`:

```python
def test_the_shipped_moves_file_is_the_tables():
    import json
    from importlib.resources import files
    shipped = json.loads((files("bimforge.bim") / "contract"
                          / "qto_moves.json").read_text("utf-8"))
    assert shipped == sq.moves(), (
        "regenerate it: python -m bimforge.author.standard_qto")


def test_a_walls_moves_follow_the_table():
    w = sq.moves()["moves"]["IFC4X3"]["IfcWall"]
    assert w["Qto_BaseQuantities.GrossVolume"] == \
        "Qto_WallBaseQuantities.GrossVolume"
    assert w["Qto_BaseQuantities.Count"] == "BIMForge_BaseQuantities.Count"
    # the volume-equivalent Height is not the standard set's Height
    assert w["Qto_BaseQuantities.Height"] == "BIMForge_BaseQuantities.Height"
    assert w["Qto_BaseQuantities.Width"] == "BIMForge_BaseQuantities.Width"
    assert w["Qto_BaseQuantities.GrossArea"] == \
        "Qto_WallBaseQuantities.GrossFootPrintArea"
    assert w["Qto_TakeoffBaseQuantities.GrossVolume"] == \
        "Qto_WallBaseQuantities.GrossVolume"
    assert sq.moves()["moves"]["IFC4"]["IfcWall"][
        "Qto_BaseQuantities.GrossArea"] == \
        "Qto_WallBaseQuantities.GrossFootprintArea"


def test_every_quantity_of_every_class_has_a_move():
    for schema, by_class in sq.moves()["moves"].items():
        for cls, pairs in by_class.items():
            assert set(pairs) == {f"{old}.{n}" for old in sq.LEGACY_SETS
                                  for n in sq.BIMFORGE_NAMES}, (schema, cls)


def test_moved_reads_the_shipped_file():
    assert sq.moved("IFC4X3_ADD2", "IfcWall", "Qto_BaseQuantities.Height") \
        == "BIMForge_BaseQuantities.Height"
    assert sq.moved("IFC4", "IfcCourse", "Qto_BaseQuantities.Length") is None
    assert sq.moved("IFC4", "IfcBuildingElementProxy",
                    "Qto_BaseQuantities.Length") == \
        "BIMForge_BaseQuantities.Length"
    assert sq.moved("IFC4X3", "IfcWall", "Qto_WallBaseQuantities.Length") \
        is None


def test_the_release_notes_table_lists_every_class():
    table = sq.moves_table()
    for cls in sq.WRITTEN_CLASSES:
        assert f"| {cls} |" in table


def test_the_moves_file_ships_as_package_data():
    import tomllib
    from pathlib import Path
    doc = tomllib.loads((Path(__file__).resolve().parents[3]
                         / "pyproject.toml").read_text("utf-8"))
    assert "contract/*.json" in \
        doc["tool"]["setuptools"]["package-data"]["bimforge.bim"]
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_standard_qto.py`
Expected: the six new tests FAIL (`AttributeError: module 'bimforge.author.standard_qto' has no attribute 'moves'`, and the package-data assertion).

- [ ] **Step 3: Append the generator and the reader**

Append to `bimforge/author/standard_qto.py`:

```python
def moves() -> dict:
    """Where each quantity of the old generic sets is stated now: per
    schema and written class, {'Qto_BaseQuantities.X': 'Set.Name'} and the
    same for Qto_TakeoffBaseQuantities, for every name BIMForge writes. The
    shipped bimforge/bim/contract/qto_moves.json is this."""
    out = {}
    for key in SCHEMAS:
        by_class = {}
        for cls in WRITTEN_CLASSES:
            if not schema_has(key, cls):
                continue
            pairs = {}
            for name, ent in BIMFORGE_NAMES.items():
                ((set_name, ((_e, new, _v, _f),)),) = place(
                    key, cls, [(ent, name, 1.0)]).items()
                for old in LEGACY_SETS:
                    pairs[f"{old}.{name}"] = f"{set_name}.{new}"
            by_class[cls] = pairs
        out[key] = by_class
    return {"format": MOVES_FORMAT,
            "generated_by": "python -m bimforge.author.standard_qto",
            "moves": out}


@lru_cache(maxsize=None)
def _shipped() -> dict:
    from importlib.resources import files
    return json.loads((files("bimforge.bim") / "contract" / "qto_moves.json")
                      .read_text("utf-8"))


def moved(schema: str, ifc_class: str, old: str) -> str | None:
    """Where `old` ('Qto_BaseQuantities.Height') on an element written as
    `ifc_class` is stated now ('BIMForge_BaseQuantities.Height'), by the
    shipped moves file; None for a name, class or schema it does not cover."""
    return (_shipped()["moves"].get(schema_key(schema) or "", {})
            .get(ifc_class, {}).get(old))


def moves_table() -> str:
    """The moves as the release notes print them: per class, what goes to
    its standard set (IFC4X3, and IFC4 where it differs); the rest goes to
    BIMForge_BaseQuantities under its own name."""
    data = moves()["moves"]

    def into(key: str, cls: str) -> str | None:
        pairs = data.get(key, {}).get(cls)
        if pairs is None:
            return None
        got = sorted({(old.split(".", 1)[1], new) for old, new in pairs.items()
                      if not new.startswith(BIMFORGE_SET + ".")})
        if not got:
            return "none"
        set_name = got[0][1].split(".", 1)[0]
        names = [o if n.split(".", 1)[1] == o else
                 f"{o} as {n.split('.', 1)[1]}" for o, n in got]
        return f"`{set_name}`: " + ", ".join(names)

    lines = ["| Class | To its standard set (IFC4X3) | IFC4 |",
             "|---|---|---|"]
    for cls in WRITTEN_CLASSES:
        x3, i4 = into("IFC4X3", cls), into("IFC4", cls)
        if i4 is None:
            i4 = "not in IFC4: written as IfcBuildingElementProxy"
        elif i4 == x3:
            i4 = "the same"
        lines.append(f"| {cls} | {x3} | {i4} |")
    lines += ["", "Every other quantity of `Qto_BaseQuantities` and "
              "`Qto_TakeoffBaseQuantities` goes to `BIMForge_BaseQuantities` "
              "under its own name."]
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv == ["--table"]:
        print(moves_table())
        return 0
    if argv:
        print("usage: python -m bimforge.author.standard_qto [--table]",
              file=sys.stderr)
        return 2
    MOVES_PATH.write_text(json.dumps(moves(), indent=1, sort_keys=True)
                          + "\n", encoding="utf-8")
    print(f"wrote {MOVES_PATH.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Ship JSON in the package data**

In `pyproject.toml` replace

```toml
"bimforge.bim" = ["examples/*", "contract/*.ids", "contract/*.yaml"]
```

with

```toml
"bimforge.bim" = ["examples/*", "contract/*.ids", "contract/*.yaml", "contract/*.json"]
```

- [ ] **Step 5: Generate the moves file**

Run: `PYTHONPATH=. C:/Python314/python.exe -m bimforge.author.standard_qto`
Expected: `wrote qto_moves.json`; `bimforge/bim/contract/qto_moves.json` exists, `"format": "bimforge-qto-moves/1"`, keys `IFC4` and `IFC4X3` under `moves`.

- [ ] **Step 6: Run the tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_standard_qto.py`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add bimforge/author/standard_qto.py bimforge/author/tests/test_standard_qto.py bimforge/bim/contract/qto_moves.json pyproject.toml
git commit -m "M.17: the moves file, generated from the table" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 3: `emit_ifc` writes the new sets

**Files:**
- Modify: `bimforge/author/emit_ifc.py` (module docstring; `_QTY_ATTR`/`_STANDARD_MEASURES`/`_standard_quantity` ~296-322; `VOLUME_FORMULAS` comment and `volume_formula` ~344-378; `emit_ifc`/`emit_combined_ifc` signatures ~2040-2080; the work lists ~2249; the quantity block ~2433-2466; after the sweep ~2641)
- Modify: `bimforge/author/families/registry.py` (docstring ~21-23, `load_spec` ~225, the emit call ~534-538)
- Modify: `bimforge/author/model.py` (`standard_qto` docstring ~156-164)
- Modify: `bimforge/author/tests/test_emit.py`, `bimforge/author/tests/test_dictionary.py`, `bimforge/author/tests/test_road_corridor.py`, `bimforge/author/tests/test_ifc4_golden.py`

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/author/tests/test_emit.py`:

```python
def test_quantities_go_to_the_standard_set_or_bimforges(tmp_path):
    """M.17: a footing's Length and GrossVolume are in
    Qto_FootingBaseQuantities; its Count, GrossArea, Perimeter, mean Width
    and volume-equivalent Height in BIMForge_BaseQuantities; and the old
    Qto_BaseQuantities beside them through the overlap release, holding
    all of them. A fastener's class has no standard set."""
    import ifcopenshell
    import ifcopenshell.util.element as ue

    m = _fixture_model()
    out = tmp_path / "m17.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    el = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    qtos = ue.get_psets(el, qtos_only=True)

    def names(s):
        return set(qtos[s]) - {"id"}
    assert names("Qto_FootingBaseQuantities") == {"Length", "GrossVolume"}
    assert names("BIMForge_BaseQuantities") == {
        "Count", "GrossArea", "Perimeter", "Height", "Width"}
    assert names("Qto_BaseQuantities") == (
        names("Qto_FootingBaseQuantities") | names("BIMForge_BaseQuantities"))
    k = m.ctx.ft_to_m
    assert qtos["Qto_FootingBaseQuantities"]["GrossVolume"] == pytest.approx(
        32.0 * k ** 3)
    assert qtos["BIMForge_BaseQuantities"]["Height"] == pytest.approx(2.0 * k)
    (bolt,) = f.by_type("IfcMechanicalFastener")
    assert set(ue.get_psets(bolt, qtos_only=True)) == {
        "Qto_BaseQuantities", "BIMForge_BaseQuantities"}


def test_legacy_qto_false_writes_the_new_sets_alone(tmp_path):
    import ifcopenshell
    m = _fixture_model()
    out = tmp_path / "new.ifc"
    emit_ifc(m, str(out), PC, legacy_qto=False)
    f = ifcopenshell.open(str(out))
    assert {q.Name for q in f.by_type("IfcElementQuantity")} == {
        "Qto_FootingBaseQuantities", "BIMForge_BaseQuantities"}


def test_the_new_sets_are_keyed_after_the_sweep(tmp_path):
    """The new sets are written after the GlobalId sweep, keyed by their
    element and name (as BIMForge_Dimensions is), so no root the sweep
    numbers by file position moves (test_example_globalids)."""
    import ifcopenshell
    m = _fixture_model()
    out = tmp_path / "keyed.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    new = [q for q in f.by_type("IfcElementQuantity")
           if q.Name != "Qto_BaseQuantities"]
    assert new
    for qs in new:
        (rel,) = qs.DefinesOccurrence
        (prod,) = rel.RelatedObjects
        assert qs.GlobalId == m.ctx.guid(f"qto/{prod.GlobalId}/{qs.Name}")
        assert rel.GlobalId == m.ctx.guid(
            f"rel/IfcRelDefinesByProperties/{qs.GlobalId}")


def test_the_box_formula_holds_across_a_walls_two_sets(tmp_path):
    """M.3 after M.17: a wall's box GrossVolume sits in
    Qto_WallBaseQuantities with its Length; Width and the volume-equivalent
    Height are in BIMForge_BaseQuantities. The formula keeps its text and
    the gate reads it over both."""
    import ifcopenshell
    from bimforge.author.gate import _ifc_formula_check
    ctx = ProjectContext(name="formula", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=32))
    m = StructureModel("wall", ctx)
    stem = Prism("stem", [(0, 0), (20, 0), (20, 1), (0, 1)], 0.0, 8.0)
    m.add(Element.from_geometry("stem", stem, ifc_class="IfcWall",
                                volume_formula="box",
                                quantities={"length_ft": 20.0,
                                            "width_ft": 1.0}))
    out = tmp_path / "wall.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    (wall,) = f.by_type("IfcWall")
    sets = {r.RelatingPropertyDefinition.Name:
            {q.Name: q for q in r.RelatingPropertyDefinition.Quantities}
            for r in wall.IsDefinedBy
            if r.RelatingPropertyDefinition.is_a("IfcElementQuantity")}
    std = sets["Qto_WallBaseQuantities"]
    assert std["GrossVolume"].Formula == "Length * Width * Height"
    assert {"Length", "GrossFootPrintArea"} <= set(std)
    assert not {"Width", "Height"} & set(std)
    assert {"Width", "Height"} <= set(sets["BIMForge_BaseQuantities"])
    assert _ifc_formula_check(m, str(out)) == []


def test_a_family_value_the_build_did_not_measure_is_refused(tmp_path):
    m = _fixture_model()
    m.element("PS-1 footing").standard_qto = {
        "Qto_FootingBaseQuantities": {"Length": ("length", 999.0)}}
    with pytest.raises(ValueError, match="999"):
        emit_ifc(m, str(tmp_path / "clash.ifc"), PC)
```

In the same file, delete the whole functions `test_standard_qto_never_overrides_the_base_quantities` and `test_standard_qto_never_overrides_base_in_ifc2gis` (both wrote a family Length of 999 ft the readers had to ignore; such a value is now refused, by the test above).

Replace the function `test_standard_qto_skips_an_empty_set` (its whole definition) with:

```python
def test_an_empty_family_set_adds_nothing_to_the_standard_set(tmp_path):
    import ifcopenshell
    import ifcopenshell.util.element

    m = _fixture_model()
    m.element("PS-1 footing").standard_qto = {"Qto_FootingBaseQuantities": {}}
    out = tmp_path / "empty.ifc"
    emit_ifc(m, str(out), PC)
    f = ifcopenshell.open(str(out))
    el = next(e for e in f.by_type("IfcFooting") if e.Name == "PS-1 footing")
    std = ifcopenshell.util.element.get_psets(el, qtos_only=True)[
        "Qto_FootingBaseQuantities"]
    assert set(std) - {"id"} == {"Length", "GrossVolume"}
```

In `test_volume_formulas_are_written_and_recompute`, replace

```python
            if qset.is_a("IfcElementQuantity"):
                got[el.Name] = {q.Name: q for q in qset.Quantities}
```

with

```python
            # the new sets (M.17): the formula's names span the two
            if (qset.is_a("IfcElementQuantity")
                    and qset.Name != "Qto_BaseQuantities"):
                got.setdefault(el.Name, {}).update(
                    {q.Name: q for q in qset.Quantities})
```

In `bimforge/author/tests/test_dictionary.py`, replace

```python
        qset = next(r.RelatingPropertyDefinition for r in el.IsDefinedBy
                    if r.RelatingPropertyDefinition.is_a("IfcElementQuantity"))
        q = {x.Name: x for x in qset.Quantities}
```

with

```python
        # the formula's names span the new sets (M.17)
        q = {x.Name: x for r in el.IsDefinedBy
             if r.RelatingPropertyDefinition.is_a("IfcElementQuantity")
             and r.RelatingPropertyDefinition.Name != "Qto_BaseQuantities"
             for x in r.RelatingPropertyDefinition.Quantities}
```

In `bimforge/author/tests/test_road_corridor.py`, replace

```python
        assert set(E.get_psets(prod, qtos_only=True)) <= {"Qto_BaseQuantities"}, prod.Name
```

with

```python
        assert set(E.get_psets(prod, qtos_only=True)) <= {
            "Qto_BaseQuantities", "BIMForge_BaseQuantities"}, prod.Name
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_emit.py -k "standard_qto or standard_set or legacy_qto or keyed or two_sets or did_not_measure or volume_formula"`
Expected: the new tests FAIL (`KeyError: 'Qto_FootingBaseQuantities'`, `TypeError: ... unexpected keyword argument 'legacy_qto'`, `DID NOT RAISE`).

- [ ] **Step 3: Remove the old standard-quantity writer**

In `bimforge/author/emit_ifc.py` delete this block (from `_QTY_ATTR = {` through `    return q`, keeping the `#: Element.psets measure` comment that follows):

```python
_QTY_ATTR = {"IfcQuantityArea": "AreaValue", "IfcQuantityLength": "LengthValue",
             "IfcQuantityVolume": "VolumeValue", "IfcQuantityCount": "CountValue",
             "IfcQuantityWeight": "WeightValue"}

#: Element.standard_qto measure -> (IfcQuantity entity, power of ft_to_m)
_STANDARD_MEASURES = {"length": ("IfcQuantityLength", 1),
                      "area": ("IfcQuantityArea", 2),
                      "volume": ("IfcQuantityVolume", 3)}


def _standard_quantity(f, name: str, measure: str, value: float,
                       ft_to_m: float, formula: str | None = None):
    """One quantity of an Element.standard_qto set, converted to metres,
    with its Formula (M.3) when the family gives one."""
    if measure not in _STANDARD_MEASURES:
        raise ValueError(f"standard quantity {name}: measure {measure!r} is "
                         f"not one of {sorted(_STANDARD_MEASURES)}")
    ent, power = _STANDARD_MEASURES[measure]
    q = f.create_entity(ent, Name=name)
    setattr(q, _QTY_ATTR[ent], float(value) * ft_to_m ** power)
    if formula:
        q.Formula = formula
    return q

```

Add to the imports at the top (after `from bimforge.author.paycodes import classification_source`):

```python
from bimforge.author.standard_qto import LEGACY_SET, place, write_set
```

In the module docstring replace

```
* Qto_BaseQuantities with the L x W invariant: Height is the VOLUME-EQUIVALENT
  mean height (volume/area) and Length x Width == GrossArea exactly, so a
  downstream count x L x W x H reproduces GrossVolume to the last decimal
  (bridge-pilot `_plan_dims_ft` / `base_quantities`, ported);
```

with

```
* quantities with the L x W invariant: Height is the VOLUME-EQUIVALENT
  mean height (volume/area) and Length x Width == GrossArea exactly, so a
  downstream count x L x W x H reproduces GrossVolume to the last decimal
  (bridge-pilot `_plan_dims_ft` / `base_quantities`, ported), each in the
  class's standard set or BIMForge_BaseQuantities by
  `bimforge.author.standard_qto` (M.17), and all of them in the old
  Qto_BaseQuantities through the overlap release (0.1.135);
```

- [ ] **Step 4: `volume_formula` reads both sets**

Replace

```python
#: An element's `volume_formula` -> the Formula its GrossVolume is written
#: with (roadmap M.3), over names in the same quantity set
```

with

```python
#: An element's `volume_formula` -> the Formula its GrossVolume is written
#: with (roadmap M.3), over names in the element's quantity sets (its
#: standard set and BIMForge_BaseQuantities, M.17)
```

and replace

```python
    if formula:
        written = {name for _ent, name, _v in base_quantities(el, 1.0)}
```

with

```python
    if formula:
        # its names may sit in either of the element's two sets (M.17)
        written = ({name for _ent, name, _v in base_quantities(el, 1.0)}
                   | {name for values in (el.standard_qto or {}).values()
                      for name in values})
```

- [ ] **Step 5: The `legacy_qto` keyword**

Replace

```python
def emit_ifc(model, path: str, paycodes=None, *, allow_local: bool = False,
             stylepack=None, sweeps: str | None = None, source=None,
             source_name: str | None = None, identify: bool = True) -> str:
    """Emit one structure. A thin wrapper over emit_combined_ifc so the single-
    and multi-structure paths share one writer (issue #188)."""
    return emit_combined_ifc([model], path, paycodes,
                             allow_local=allow_local, stylepack=stylepack,
                             sweeps=sweeps, source=source,
                             source_name=source_name, identify=identify)


def emit_combined_ifc(models, path: str, paycodes=None, *,
                      allow_local: bool = False, stylepack=None,
                      sweeps: str | None = None, source=None,
                      source_name: str | None = None,
                      identify: bool = True) -> str:
```

with

```python
def emit_ifc(model, path: str, paycodes=None, *, allow_local: bool = False,
             stylepack=None, sweeps: str | None = None, source=None,
             source_name: str | None = None, identify: bool = True,
             legacy_qto: bool = True) -> str:
    """Emit one structure. A thin wrapper over emit_combined_ifc so the single-
    and multi-structure paths share one writer (issue #188)."""
    return emit_combined_ifc([model], path, paycodes,
                             allow_local=allow_local, stylepack=stylepack,
                             sweeps=sweeps, source=source,
                             source_name=source_name, identify=identify,
                             legacy_qto=legacy_qto)


def emit_combined_ifc(models, path: str, paycodes=None, *,
                      allow_local: bool = False, stylepack=None,
                      sweeps: str | None = None, source=None,
                      source_name: str | None = None,
                      identify: bool = True,
                      legacy_qto: bool = True) -> str:
```

In the `emit_combined_ifc` docstring replace

```
    emitted identifies itself. `identify=False` writes no set: federate's
    target, which gets its own once the sources are in."""
```

with

```
    emitted identifies itself. `identify=False` writes no set: federate's
    target, which gets its own once the sources are in.

    Each element's quantities are in its class's standard set and
    BIMForge_BaseQuantities (M.17). `legacy_qto=False` leaves out the old
    generic Qto_BaseQuantities, which this release (0.1.135) still writes
    beside them and 0.1.136 drops: the conformance suite builds one file
    that way (outputs.ifc_legacy_qto: false) so CI holds a file without it
    to buildingSMART's QTY001."""
```

- [ ] **Step 6: The element loop**

After

```python
    routed: list = []          # (product, el): Element.route or based_on
```

add

```python
    quantified: list = []      # (product, {set: rows}): written after the sweep
```

Replace the quantity block (from `            # Qto only when the model carries quantities: terrain and other pure` through the line `                    for qname, spec in values.items())`):

```python
            # Qto only when the model carries quantities: terrain and other pure
            # reference meshes have quantities == {} and get none, while
            # unclassified-but-quantified elements keep theirs (the audit mesh
            # leg reads GrossVolume by GUID on elements with no pay code). The
            # never-a-pay-quantity contract for classifications == [] is
            # enforced by the classification loop below, not here.
            if el.quantities:
                qto = run("pset.add_qto", f, product=product,
                          name="Qto_BaseQuantities")
                quantities = []
                formula = volume_formula(el)
                for ent, qname, value in base_quantities(el, ctx.ft_to_m):
                    qq = f.create_entity(ent, Name=qname)
                    setattr(qq, _QTY_ATTR[ent],
                            int(value) if ent == "IfcQuantityCount"
                            else float(value))
                    if formula and qname == "GrossVolume":
                        qq.Formula = formula
                    quantities.append(qq)
                qto.Quantities = tuple(quantities)

            # the class's standard set (roadmap M.17), beside the base set;
            # it is defined for the class the model asked for only, so an
            # element written as another (the #364 cut rewrite, the IFC4
            # proxy fallback) carries none (bSI QTY001)
            own_class = ifc_class == el.ifc_class
            for qset, values in (el.standard_qto or {}).items():
                if not values or not own_class:
                    continue        # a set needs at least one quantity
                sq = run("pset.add_qto", f, product=product, name=qset)
                sq.Quantities = tuple(
                    _standard_quantity(f, qname, spec[0], spec[1], ctx.ft_to_m,
                                       spec[2] if len(spec) > 2 else None)
                    for qname, spec in values.items())
```

with

```python
            # Quantities only when the model carries them: terrain and other
            # pure reference meshes have quantities == {} and get none, while
            # unclassified-but-quantified elements keep theirs (the audit mesh
            # leg reads GrossVolume by GUID on elements with no pay code). The
            # never-a-pay-quantity contract for classifications == [] is
            # enforced by the classification loop below, not here.
            #
            # M.17: bimforge.author.standard_qto places each quantity in the
            # standard set of the class written or in BIMForge_BaseQuantities.
            # The old generic Qto_BaseQuantities is written first, where it
            # always was, through the overlap release. A family's own
            # standard set (Element.standard_qto, #118) is for the class the
            # model asked for only, so an element written as another (the
            # #364 cut rewrite, the IFC4 proxy fallback) gives none (bSI
            # QTY001); it is written here, where it always was. Every other
            # new set is written after the GlobalId sweep, keyed, so no
            # recorded GlobalId moves (test_example_globalids).
            family_sets = ((el.standard_qto or {})
                           if ifc_class == el.ifc_class else {})
            computed = (base_quantities(el, ctx.ft_to_m)
                        if el.quantities else [])
            formula = volume_formula(el) if el.quantities else None
            if computed and legacy_qto:
                write_set(f, product, LEGACY_SET, [
                    (ent, qname, value,
                     formula if qname == "GrossVolume" else None)
                    for ent, qname, value in computed])
            placed = place(ctx.schema, ifc_class, computed, family_sets,
                           ft_to_m=ctx.ft_to_m, volume_formula=formula,
                           label=el.name)
            for qset in [s for s in placed if family_sets.get(s)]:
                write_set(f, product, qset, placed.pop(qset))
            if placed:
                quantified.append((product, placed))
```

- [ ] **Step 7: The sets after the sweep**

After the function `_dimensions` (before `def _routes`), add:

```python
def _quantity_sets(f, ctx, quantified: list) -> None:
    """Write the quantity sets (M.17) the element loop left for after the
    sweep: each element's standard set, unless its family's own was
    written in the loop, and its BIMForge_BaseQuantities. Each set is keyed
    by its owner and name, its IfcRelDefinesByProperties by the set (as
    BIMForge_Dimensions is), so no GlobalId the sweep numbered moves."""
    for product, sets in quantified:
        for name, rows in sets.items():
            qto = write_set(f, product, name, rows)
            qto.GlobalId = ctx.guid(f"qto/{product.GlobalId}/{name}")
            for rel in qto.DefinesOccurrence or ():
                rel.GlobalId = ctx.guid(
                    f"rel/IfcRelDefinesByProperties/{qto.GlobalId}")
```

Replace

```python
    _routes(run, f, ctx, routed)
    _declare_types(run, f, project)
```

with

```python
    _routes(run, f, ctx, routed)
    _quantity_sets(f, ctx, quantified)
    _declare_types(run, f, project)
```

- [ ] **Step 8: The spec key**

In `bimforge/author/families/registry.py` replace

```python
              ifc_allow_local: false,
              ifc_sweeps: exact}    # overrides ifc.sweeps for this emit
```

with

```python
              ifc_allow_local: false,
              ifc_legacy_qto: true,  # false: no Qto_BaseQuantities (M.17)
              ifc_sweeps: exact}    # overrides ifc.sweeps for this emit
```

replace

```python
    unknown = set(outs) - set(OUTPUT_KEYS) - {"ifc_allow_local", "ifc_sweeps",
                                              "ifc_instancing"}
```

with

```python
    unknown = set(outs) - set(OUTPUT_KEYS) - {"ifc_allow_local", "ifc_sweeps",
                                              "ifc_instancing",
                                              "ifc_legacy_qto"}
```

and replace

```python
                           sweeps=outs.get("ifc_sweeps"),   # None: the model's
```

with

```python
                           sweeps=outs.get("ifc_sweeps"),   # None: the model's
                           legacy_qto=outs.get("ifc_legacy_qto", True)
                           is not False,
```

- [ ] **Step 9: The `standard_qto` docstring**

In `bimforge/author/model.py` replace

```python
    #: The class's standard quantity set (roadmap M.17), {set name:
    #: {quantity name: (measure, value) or (measure, value, formula)}},
    #: measure one of "length", "area", "volume", values in the feet
    #: domain: emit_ifc writes each as an IfcElementQuantity beside
    #: Qto_BaseQuantities, which consumers read until M.17 retires it, a
    #: formula as the quantity's Formula (M.3), over names in the same set or
    #: the element's BIMForge_Dimensions ({"Qto_CourseBaseQuantities":
    #: {"Length": ("length", 100.0, "EndStation - StartStation")}}).
```

with

```python
    #: What only the family knows of the class's standard quantity set
    #: (roadmap M.17), {set name: {quantity name: (measure, value) or
    #: (measure, value, formula)}}, measure one of "length", "area",
    #: "volume", "count", "weight", values in the feet domain (a weight in
    #: lb): bimforge.author.standard_qto places them in the class's
    #: standard set with the quantities the build measured, a formula as
    #: the quantity's Formula (M.3), over names in the element's quantity
    #: sets or its BIMForge_Dimensions ({"Qto_CourseBaseQuantities":
    #: {"Length": ("length", 100.0, "EndStation - StartStation")}}). It is
    #: dropped when the element is written as another class; otherwise a set
    #: the class does not take, a name its template does not define, or a
    #: value the build measured differently fails the emit.
```

- [ ] **Step 10: Run the writer's tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_emit.py bimforge/author/tests/test_standard_qto.py bimforge/author/tests/test_dictionary.py bimforge/author/tests/test_example_globalids.py bimforge/author/tests/test_road_corridor.py`
Expected: all pass. `test_example_globalids` must pass unchanged: if a recorded root moved, a new set is being written inside the loop where none was before; fix the loop, never the fixture.

- [ ] **Step 11: Re-record the golden digests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_ifc4_golden.py`
Expected: failures of the form `<key>: IFC bytes changed (got <digest>)` (the files gained the new sets; all four keys are expected to fail). In `GOLDEN` in `bimforge/author/tests/test_ifc4_golden.py`, replace each failing key's digest with the `got` digest its failure printed, and add to the module docstring, after the paragraph ending "the file without it is the file as it was before M.6.":

```
The digests were re-recorded for M.17 (0.1.135): every quantified element
gains its standard set and BIMForge_BaseQuantities, written after the
GlobalId sweep, keyed; nothing written before them changed.
```

Run the file again. Expected: 4 passed. A key whose digest did not change is left as it is.

- [ ] **Step 12: Commit**

```bash
git add bimforge/author/emit_ifc.py bimforge/author/families/registry.py bimforge/author/model.py bimforge/author/tests/test_emit.py bimforge/author/tests/test_dictionary.py bimforge/author/tests/test_road_corridor.py bimforge/author/tests/test_ifc4_golden.py
git commit -m "M.17: build writes the standard sets and BIMForge_BaseQuantities" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 4: The gate reads a formula over both new sets

**Files:**
- Modify: `bimforge/author/gate.py` (`formula_issues` ~631-662)
- Test: `bimforge/author/tests/test_gate_file_issues.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/author/tests/test_gate_file_issues.py`:

```python
def _wall_with_sets(f, sets):
    """A wall carrying {set name: [quantities]}."""
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name="W")
    for name, quantities in sets.items():
        qset = f.createIfcElementQuantity(ifcopenshell.guid.new(), None, name,
                                          None, "BaseQuantities", quantities)
        f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None,
                                          None, [wall], qset)
    return wall


def _box(f, volume=24.0, formula="Length * Width * Height"):
    return [f.createIfcQuantityLength("Length", None, None, 2.0),
            f.createIfcQuantityVolume("GrossVolume", None, None, volume,
                                      formula)]


def test_a_formula_reads_the_standard_set_and_bimforges_together():
    f = _project()
    _wall_with_sets(f, {
        "Qto_WallBaseQuantities": _box(f),
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0),
            f.createIfcQuantityLength("Height", None, None, 4.0)]})
    assert gate.formula_issues(f) == []


def test_a_name_the_two_new_sets_state_differently_fails_its_formula():
    f = _project()
    _wall_with_sets(f, {
        "Qto_WallBaseQuantities": _box(f) + [
            f.createIfcQuantityLength("Width", None, None, 2.5)],
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0),
            f.createIfcQuantityLength("Height", None, None, 4.0)]})
    (issue,) = gate.formula_issues(f)
    assert "W: GrossVolume" in issue and "Width, stated as" in issue


def test_a_formula_naming_a_quantity_in_no_set_fails():
    f = _project()
    _wall_with_sets(f, {
        "Qto_WallBaseQuantities": _box(f, formula="Length * Depth"),
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0)]})
    (issue,) = gate.formula_issues(f)
    assert "no quantity 'Depth'" in issue


def test_a_formula_in_the_old_set_reads_its_own_set_alone():
    f = _project()
    _wall_with_sets(f, {
        "Qto_BaseQuantities": _box(f),
        "BIMForge_BaseQuantities": [
            f.createIfcQuantityLength("Width", None, None, 3.0),
            f.createIfcQuantityLength("Height", None, None, 4.0)]})
    (issue,) = gate.formula_issues(f)
    assert "no quantity 'Width'" in issue
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_gate_file_issues.py`
Expected: `test_a_formula_reads_the_standard_set_and_bimforges_together` FAILS (`no quantity 'Width'`) and `test_a_name_the_two_new_sets_state_differently_fails_its_formula` FAILS; the other two pass already.

- [ ] **Step 3: Pool the new sets**

In `bimforge/author/gate.py`, before `def formula_issues`, add:

```python
def _formula_names(formula: str) -> set[str]:
    """The quantity names a Formula reads; none when it does not parse
    (formula_value then says why)."""
    if len(formula) > FORMULA_MAX_CHARS:
        return set()
    try:
        tree = ast.parse(formula, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}


def _new_set_values(product, tol: float) -> tuple[dict, dict]:
    """({name: value}, {name: its two statements}) over `product`'s
    quantity sets but the old generic two (M.17: its standard set and
    BIMForge_BaseQuantities): every quantity they state, and the names two
    of them state with values more than `tol` apart."""
    from bimforge.author.standard_qto import LEGACY_SETS
    values: dict = {}
    where: dict = {}
    clash: dict = {}
    for rel in getattr(product, "IsDefinedBy", None) or ():
        qset = getattr(rel, "RelatingPropertyDefinition", None)
        if (qset is None or not qset.is_a("IfcElementQuantity")
                or qset.Name in LEGACY_SETS):
            continue
        for q in qset.Quantities or ():
            if not q.is_a("IfcPhysicalSimpleQuantity"):
                continue
            v = quantity_value(q)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                continue
            if q.Name not in values:
                values[q.Name], where[q.Name] = v, qset.Name
            elif abs(values[q.Name] - v) > tol * max(abs(values[q.Name]), 1e-12):
                clash[q.Name] = (f"{where[q.Name]} {values[q.Name]:.9g} and "
                                 f"{qset.Name} {v:.9g}")
    return values, clash
```

Replace the whole of `formula_issues` (from `def formula_issues(f, tol: float = FORMULA_TOLERANCE) -> list[str]:` through its `    return fail`) with:

```python
def formula_issues(f, tol: float = FORMULA_TOLERANCE) -> list[str]:
    """Every quantity written with a Formula (roadmap M.3) is that formula
    over its element's quantities and BIMForge_Dimensions, as the file
    states them: a reader that recomputes gets the number in the file.

    A formula in one of the new sets (M.17: the class's standard set or
    BIMForge_BaseQuantities) reads both together: the box's Length is in
    the one and its Width and Height in the other. A name the two state
    with values more than `tol` apart fails the formula that reads it. A
    formula in an old generic set (Qto_BaseQuantities,
    Qto_TakeoffBaseQuantities) reads its own set, as before. A set shared
    by several products is checked for each, over that product's sets and
    dimensions, so one that does not hold is named alone."""
    from bimforge.author.standard_qto import LEGACY_SETS
    fail = []
    for qset in f.by_type("IfcElementQuantity"):
        values = {q.Name: quantity_value(q) for q in qset.Quantities
                  if q.is_a("IfcPhysicalSimpleQuantity")}
        for q in qset.Quantities:
            formula = getattr(q, "Formula", None)
            if not formula:
                continue
            products = [o for r in qset.DefinesOccurrence for o in r.RelatedObjects]
            want = quantity_value(q)
            for o in products or [None]:
                owner = o.Name if o is not None else f"#{qset.id()}"
                # the element's dimensions first, then its quantities
                names = _dimension_values(o) if o is not None else {}
                if o is not None and qset.Name not in LEGACY_SETS:
                    pooled, clash = _new_set_values(o, tol)
                else:
                    pooled, clash = values, {}
                names.update(pooled)
                two = sorted(n for n in _formula_names(formula) if n in clash)
                if two:
                    fail.append(f"{owner}: {q.Name} formula {formula} reads "
                                + "; ".join(f"{n}, stated as {clash[n]}"
                                            for n in two))
                    continue
                try:
                    got = formula_value(formula, names)
                    if not math.isfinite(want):
                        raise ValueError(f"= {want}, not finite")
                except ValueError as exc:
                    fail.append(f"{owner}: {q.Name} {exc}")
                    continue
                if abs(got - want) > tol * max(abs(want), 1e-12):
                    fail.append(f"{owner}: {q.Name} {want:.9g} is not its "
                                f"formula {formula} = {got:.9g} (tol {tol:g})")
    return fail
```

In `formula_value`'s error for a missing name, replace

```python
                raise ValueError(f"formula {formula!r}: no quantity {node.id!r} "
                                 f"in the set or the element's dimensions")
```

with

```python
                raise ValueError(f"formula {formula!r}: no quantity {node.id!r} "
                                 f"in the element's sets or its dimensions")
```

- [ ] **Step 4: Run the gate's tests and the writer's formula tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_gate_file_issues.py`
Then: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_emit.py bimforge/author/tests/test_road_corridor.py bimforge/author/tests/test_dictionary.py -k formula`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add bimforge/author/gate.py bimforge/author/tests/test_gate_file_issues.py
git commit -m "M.17: the gate reads a formula over both new sets" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 5: Readers take the standard set first

**Files:**
- Modify: `bimforge/bim/ifc_takeoff.py` (`MEASURE_DIM` ~47, `MEASURE_ALIASES` ~63, `quantity_sets` ~305-322, `quantity_entities` ~325)
- Modify: `bimforge/bim/ifc2gis.py` (~64, ~191)
- Modify: `bimforge/bim/model_elements.py` (imports ~125, docstring ~91, `_pick` ~239, `_form_pick` ~250, call ~666)
- Modify: `bimforge/bim/cli.py` (`--form-area` help ~2825)
- Test: `bimforge/bim/tests/test_standard_qto_readers.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `bimforge/bim/tests/test_standard_qto_readers.py`:

```python
"""Readers after M.17: a file with all three sets (this release's) and one
with the new sets alone (the next release's) give one takeoff and one
model-elements plan; a name several sets state is read from the standard
set first, then BIMForge_BaseQuantities, then the old generic set."""
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402

from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.primitives import Prism  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.author.standard_qto import LEGACY_SETS  # noqa: E402

TMAP = {"codes": {
    "W": {"measure": "GrossArea", "unit": "SF", "item_number": "10"},
    "F": {"measure": "GrossVolume", "unit": "CY", "item_number": "20"}}}


def _built(tmp_path):
    ctx = ProjectContext(name="readers", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, guid_ns=uuid.UUID(int=171))
    m = StructureModel("readers", ctx)
    stem = Prism("stem", [(0, 0), (20, 0), (20, 1), (0, 1)], 0.0, 8.0)
    m.add(Element.from_geometry("stem", stem, ifc_class="IfcWall",
                                classifications=["W"]))
    ftg = Prism("footing", [(0, -2), (20, -2), (20, 3), (0, 3)], -1.0, 0.0)
    m.add(Element.from_geometry("footing", ftg, ifc_class="IfcFooting",
                                classifications=["F"],
                                quantities={"surface_sf": 150.0}))
    out = tmp_path / "readers.ifc"
    emit_ifc(m, str(out))
    return out


def _without(path, drop):
    """The file at `path` with the quantity sets `drop(name)` picks removed."""
    f = ifcopenshell.open(str(path))
    for rel in list(f.by_type("IfcRelDefinesByProperties")):
        d = rel.RelatingPropertyDefinition
        if d.is_a("IfcElementQuantity") and drop(d.Name):
            quantities = list(d.Quantities or ())
            f.remove(rel)
            f.remove(d)
            for q in quantities:
                f.remove(q)
    return f


def _rows(f):
    from bimforge.bim.ifc_takeoff import _build_takeoff
    takeoff, _ = _build_takeoff(f, TMAP)
    return {r["cost_code"]: (r["quantity"], r["unit"],
                             [(e["global_id"], e["value_si"])
                              for e in r["elements"]])
            for r in takeoff["rows"]}


def test_the_takeoff_is_the_same_from_all_three_sets_and_the_new_alone(
        tmp_path):
    path = _built(tmp_path)
    every = _rows(ifcopenshell.open(str(path)))
    assert _rows(_without(path, lambda n: n in LEGACY_SETS)) == every
    assert _rows(_without(path, lambda n: n not in LEGACY_SETS)) == every
    # a wall's GrossArea is its standard GrossFootPrintArea
    assert every["W"][0] == pytest.approx(20.0, rel=1e-4)
    assert every["F"][0] == pytest.approx(100.0 / 27.0, rel=1e-4)


def test_model_elements_names_the_new_set_as_source(tmp_path):
    from bimforge.bim.model_elements import plan_modelled_elements
    path = _built(tmp_path)

    def plan(f):
        return {e["name"]: e["quantities"]
                for e in plan_modelled_elements(f)["elements"]}
    every = plan(ifcopenshell.open(str(path)))
    assert every["stem"]["concrete_cy"]["source"] == \
        "Qto_WallBaseQuantities.GrossVolume"
    assert every["footing"]["concrete_cy"]["source"] == \
        "Qto_FootingBaseQuantities.GrossVolume"
    assert plan(_without(path, lambda n: n in LEGACY_SETS)) == every


def test_form_area_follows_an_old_name_to_its_new_set(tmp_path):
    from bimforge.bim.model_elements import plan_modelled_elements
    path = _built(tmp_path)

    def form(f, what):
        (ftg,) = [e for e in plan_modelled_elements(f, form_area=what)
                  ["elements"] if e["name"] == "footing"]
        return ftg["quantities"]["form_contact_sf"]
    old = form(ifcopenshell.open(str(path)), "Qto_BaseQuantities.OuterSurfaceArea")
    assert old["source"] == "Qto_BaseQuantities.OuterSurfaceArea"
    new_only = _without(path, lambda n: n in LEGACY_SETS)
    moved = form(new_only, "Qto_BaseQuantities.OuterSurfaceArea")
    assert moved["source"] == "BIMForge_BaseQuantities.OuterSurfaceArea"
    assert moved["value"] == old["value"]
    bare = form(new_only, "OuterSurfaceArea")
    assert bare["source"] == "BIMForge_BaseQuantities.OuterSurfaceArea"


def _three_lengths():
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall",
                                               name="W")
    for name, length in (("Qto_WallBaseQuantities", 2.0),
                         ("Qto_BaseQuantities", 1.0),
                         ("BIMForge_BaseQuantities", 3.0)):
        qto = ifcopenshell.api.pset.add_qto(f, product=wall, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                       properties={"Length": length})
    return f, wall


def test_the_standard_set_wins_a_repeated_name():
    from bimforge.bim.ifc2gis import _quantities
    from bimforge.bim.ifc_takeoff import quantities_of, set_rank
    f, wall = _three_lengths()
    assert quantities_of(wall)["Length"] == 2.0
    assert _quantities(wall, 1.0)["Length"] == 2.0
    assert [set_rank(n) for n in ("Qto_BaseQuantities",
                                  "Qto_TakeoffBaseQuantities",
                                  "BIMForge_BaseQuantities",
                                  "Qto_WallBaseQuantities")] == [0, 0, 1, 2]


def test_the_takeoff_reads_the_standard_names_it_could_not_before():
    from bimforge.bim.ifc_takeoff import MEASURE_DIM, resolve_measure
    for name in ("Depth", "Thickness"):
        assert MEASURE_DIM[name] == "length"
    for name in ("UndisturbedVolume", "CompactedVolume", "LooseVolume"):
        assert MEASURE_DIM[name] == "volume"
    assert MEASURE_DIM["Weight"] == "mass"
    assert resolve_measure({"GrossFootPrintArea": 1.0}, "GrossArea") == \
        "GrossFootPrintArea"
    assert resolve_measure({"GrossFootprintArea": 1.0}, "GrossArea") == \
        "GrossFootprintArea"
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_standard_qto_readers.py`
Expected: FAIL: `set_rank` cannot be imported, the old set wins `Length`, `source` is `Qto_BaseQuantities.GrossVolume`, `MEASURE_DIM` lacks `Depth`.

- [ ] **Step 3: `ifc_takeoff`**

In `bimforge/bim/ifc_takeoff.py`, after `import ifcopenshell.util.unit as unit_util`, add:

```python

from bimforge.author.standard_qto import BIMFORGE_SET, LEGACY_SETS
```

Replace

```python
    "Count": "count",
```

(inside `MEASURE_DIM`) with

```python
    "Count": "count",
    # standard-set names (M.17) the takeoff could not read before: a
    # course's Thickness, an earthwork's Depth and its in-place, compacted
    # and loose volumes, and a wall's footprint (BIMForge's GrossArea)
    "Depth": "length", "Thickness": "length",
    "UndisturbedVolume": "volume", "CompactedVolume": "volume",
    "LooseVolume": "volume",
    "GrossFootPrintArea": "area", "GrossFootprintArea": "area",
```

Replace

```python
MEASURE_ALIASES = {
    "Weight": ("GrossWeight", "NetWeight"),
```

with

```python
MEASURE_ALIASES = {
    # a wall states BIMForge's GrossArea as its standard footprint (M.17);
    # IFC4X3 and IFC4 spell it differently
    "GrossArea": ("GrossFootPrintArea", "GrossFootprintArea"),
    "Weight": ("GrossWeight", "NetWeight"),
```

Replace

```python
    # The element's own sets stay after its type's; among them
    # Qto_BaseQuantities goes last, so it wins a repeated name over a
    # class's standard set (Element.standard_qto) until M.17 moves
    # consumers over.
    return sets + sorted(own, key=lambda q: q.Name == "Qto_BaseQuantities")


def quantity_entities(element) -> dict:
    """{quantity name: IfcPhysicalSimpleQuantity} across all Qto sets,
    later sets winning (the flattening `quantities_of` returns)."""
    out = {}
    for qto in quantity_sets(element):
        for q in qto.Quantities or []:
            if q.is_a("IfcPhysicalSimpleQuantity"):
                out[q.Name] = q
    return out
```

with

```python
    # The element's own sets stay after its type's; among them the higher
    # set_rank goes later and so wins a repeated name (M.17): the standard
    # set over BIMForge_BaseQuantities over the old generic sets.
    return sets + sorted(own, key=lambda q: set_rank(q.Name))


def set_rank(name: str | None) -> int:
    """Which of an element's quantity sets a repeated name is read from
    (M.17), higher first: a standard set (2), BIMForge_BaseQuantities or
    any other set (1), the old generic Qto_BaseQuantities and
    Qto_TakeoffBaseQuantities (0). Through the overlap release the values
    agree; the order says which set `source` names."""
    if name in LEGACY_SETS:
        return 0
    if name != BIMFORGE_SET and (name or "").startswith("Qto_"):
        return 2
    return 1


def quantity_entities(element, sets=None) -> dict:
    """{quantity name: IfcPhysicalSimpleQuantity} across all Qto sets,
    later sets winning (the flattening `quantities_of` returns). `sets`, a
    predicate on a set's name, limits which are read."""
    out = {}
    for qto in quantity_sets(element):
        if sets is not None and not sets(qto.Name):
            continue
        for q in qto.Quantities or []:
            if q.is_a("IfcPhysicalSimpleQuantity"):
                out[q.Name] = q
    return out


def states_new_sets(model) -> bool:
    """Whether the file states its quantities in the new sets (M.17): some
    element carries a set other than the old generic two, and every
    quantity of every element's old set is also in its other sets, under
    its own name or an alias (a wall's GrossArea as GrossFootPrintArea).
    False for a file from before M.17, and for one whose standard sets
    hold only part of its quantities (a 0.1.132-0.1.134 road corridor)."""
    any_new = False
    for el in model.by_type("IfcElement"):
        old, new = set(), set()
        for qto in quantity_sets(el):
            names = {q.Name for q in qto.Quantities or ()
                     if q.is_a("IfcPhysicalSimpleQuantity")}
            (old if qto.Name in LEGACY_SETS else new).update(names)
        any_new = any_new or bool(new)
        present = dict.fromkeys(new, 0.0)
        if any(resolve_measure(present, n) is None for n in old):
            return False
    return any_new
```

- [ ] **Step 4: `ifc2gis`**

In `bimforge/bim/ifc2gis.py` replace

```python
from bimforge.bim.ifc_takeoff import FAMILY_CLASSIFICATION
```

with

```python
from bimforge.bim.ifc_takeoff import FAMILY_CLASSIFICATION, set_rank
```

and replace

```python
    # Qto_BaseQuantities last, so it wins over a standard set (M.17)
    qsets.sort(key=lambda s: s.Name == "Qto_BaseQuantities")
```

with

```python
    # the standard set last, so it wins a repeated name (M.17)
    qsets.sort(key=lambda s: set_rank(s.Name))
```

- [ ] **Step 5: `model_elements`**

In `bimforge/bim/model_elements.py` replace

```python
from bimforge.bim.ifc_takeoff import (
    QUANTITY_DIM, classifications_of, family_class_of, quantity_scale,
    quantity_sets, _unit_scales)
```

with

```python
from bimforge.author.standard_qto import LEGACY_SETS, moved
from bimforge.bim.ifc_takeoff import (
    QUANTITY_DIM, classifications_of, family_class_of, quantity_scale,
    quantity_sets, set_rank, _unit_scales)
```

Replace

```python
def _pick(values, names: tuple[str, ...], dim: str):
    """The (set, name, value) of the most-preferred name, a standard
    `Qto_` set first when several sets carry it."""
    hits = [(names.index(n), not s.startswith("Qto_"), s, n, v)
            for s, n, v, d in values if d == dim and n in names]
```

with

```python
def _pick(values, names: tuple[str, ...], dim: str):
    """The (set, name, value) of the most-preferred name, read from the
    standard set first when several sets carry it, then
    BIMForge_BaseQuantities, then the old generic sets (M.17)."""
    hits = [(names.index(n), -set_rank(s), s, n, v)
            for s, n, v, d in values if d == dim and n in names]
```

Replace

```python
def _form_pick(values, form_area: str):
    """The caller-named formed-area quantity: `Set.Name`, or a bare name in
    any set (a standard Qto_ set first)."""
    if "." in form_area:
        want_set, want = form_area.split(".", 1)
        hits = [(s, n, v) for s, n, v, d in values
                if s == want_set and n == want and d == "area"]
        return hits[0] if hits else None
    return _pick(values, (form_area,), "area")
```

with

```python
def _form_pick(values, form_area: str, element=None):
    """The caller-named formed-area quantity: `Set.Name`, or a bare name in
    any set (the standard set first). An old generic set's `Set.Name`
    (Qto_BaseQuantities.OuterSurfaceArea) the element no longer carries is
    followed to where it states the quantity now, by
    bimforge/bim/contract/qto_moves.json (M.17)."""
    if "." in form_area:
        want_set, want = form_area.split(".", 1)
        hits = [(s, n, v) for s, n, v, d in values
                if s == want_set and n == want and d == "area"]
        if not hits and element is not None and want_set in LEGACY_SETS:
            dest = moved(element.file.schema, element.is_a(), form_area)
            if dest is not None:
                return _form_pick(values, dest)
        return hits[0] if hits else None
    return _pick(values, (form_area,), "area")
```

Replace

```python
            form = _form_pick(values, form_area)
```

with

```python
            form = _form_pick(values, form_area, el)
```

In the module docstring replace

```
- `formula` on a quantity: the source quantity's Formula (M.3), over names
  in the source's set;
```

with

```
- `formula` on a quantity: the source quantity's Formula (M.3), over names
  in the element's quantity sets (its standard set and
  BIMForge_BaseQuantities, M.17);
```

- [ ] **Step 6: The `--form-area` help**

In `bimforge/bim/cli.py` replace

```python
                    help="the Qto quantity holding the formed area "
                         "(Qto_Set.Name, or a bare name) -> form_contact_sf; "
                         "never inferred")
```

with

```python
                    help="the Qto quantity holding the formed area "
                         "(Qto_Set.Name, or a bare name; an old "
                         "Qto_BaseQuantities.Name is followed to the set the "
                         "element states it in now) -> form_contact_sf; "
                         "never inferred")
```

- [ ] **Step 7: Run the readers' tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_standard_qto_readers.py bimforge/bim/tests/test_ifc_takeoff.py bimforge/bim/tests/test_model_elements.py bimforge/bim/tests/test_ifc2gis.py`
Expected: all pass.

- [ ] **Step 8: Commit**

```bash
git add bimforge/bim/ifc_takeoff.py bimforge/bim/ifc2gis.py bimforge/bim/model_elements.py bimforge/bim/cli.py bimforge/bim/tests/test_standard_qto_readers.py
git commit -m "M.17: readers take the standard set first" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 6: Checks name the standard set; `carry_forward` moves them

**Files:**
- Modify: `bimforge/bim/checks.py` (`_target` ~65-101)
- Modify: `bimforge/bim/carry_forward.py` (`CarryReport`, `carry_forward`, new `_move_checks`)
- Modify: `bimforge/bim/cli.py` (`check --what` help ~2642, `_report_carry` ~466)
- Test: `bimforge/bim/tests/test_carry_forward_moves.py` (create), `bimforge/bim/tests/test_checks.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/bim/tests/test_checks.py`:

```python
def test_a_missing_quantity_names_the_classs_standard_set():
    """M.17: the error names where a wall's quantities are now."""
    f = _model()
    with pytest.raises(ValueError, match="Qto_WallBaseQuantities and "
                                         "BIMForge_BaseQuantities"):
        record_check(f, WALL, "Qto_BaseQuantities", "Height", sheet="S-3",
                     sheet_value=8.0, unit="FT")
```

Create `bimforge/bim/tests/test_carry_forward_moves.py`:

```python
"""carry_forward moves a check keyed to an old generic set onto the set the
rebuilt file states the quantity in (M.17), by qto_moves.json and never by
name, so it reads current or lapsed, never gone (ProjectCommand, m-740)."""
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.api.pset  # noqa: E402
import ifcopenshell.api.root  # noqa: E402
import ifcopenshell.api.unit  # noqa: E402
import ifcopenshell.guid  # noqa: E402

from bimforge.bim.carry_forward import carry_forward  # noqa: E402
from bimforge.bim.checks import read_checks, standing  # noqa: E402
from bimforge.bim.tests.test_carry_forward import _stamp  # noqa: E402

PROJECT = "0PRJmoves0000000000000"
WALL = "0WALLmoves000000000000"
NS = uuid.UUID(int=0x17017)


def _wall(new_sets: bool):
    """One IFC4X3 wall, its quantities as 0.1.134 wrote them, or (new_sets)
    as this release writes them: the old set and the two new ones."""
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    p = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    p.GlobalId = PROJECT
    m = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT")
    ifcopenshell.api.unit.assign_unit(f, units=[m])
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall",
                                               name="stem")
    wall.GlobalId = WALL
    sets = {"Qto_BaseQuantities": {"GrossVolume": 2.0, "Count": 1,
                                   "Height": 2.4}}
    if new_sets:
        sets["Qto_WallBaseQuantities"] = {"GrossVolume": 2.0}
        sets["BIMForge_BaseQuantities"] = {"Count": 1, "Height": 2.4}
    for name, values in sets.items():
        qto = ifcopenshell.api.pset.add_qto(f, product=wall, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=values)
    return f


def _check(f, set_name, name, measure, value):
    """A check on the wall's set_name.name in ProjectCommand's shape (as
    test_carry_forward._measurement_check builds one)."""
    wall = f.by_guid(WALL)
    oh = _stamp(f)

    def gid(role):
        return ifcopenshell.guid.compress(
            uuid.uuid5(NS, f"{set_name}/{name}/{role}").hex)
    inner = f.createIfcReference("IfcPhysicalQuantity", "Quantities", name,
                                 None, None)
    path = f.createIfcReference("IfcElementQuantity", None, set_name, None,
                                inner)
    metrics = (
        f.createIfcMetric("SheetValue", None, "ADVISORY", None, None, None,
                          None, "EQUALTO", "S-3", f.create_entity(measure, value),
                          path),
        f.createIfcMetric("ModelValue", None, "ADVISORY", None, None, None,
                          None, "EQUALTO", "stated",
                          f.create_entity(measure, value), path),
        f.createIfcMetric("Tolerance", None, "ADVISORY", None, None, None,
                          None, "LESSTHANOREQUALTO", "relative",
                          f.createIfcRatioMeasure(0.01), None))
    title = f"Check: {name}"
    objective = f.createIfcObjective(title, None, "ADVISORY", None, None, None,
                                     None, metrics, None, "USERDEFINED",
                                     "measurement")
    f.createIfcRelAssociatesConstraint(gid("constraint"), oh, title, None,
                                       [wall], None, objective)
    approval = f.createIfcApproval(f"{WALL}/{set_name}/{name}", title, None,
                                   "2026-11-28T00:00:00", "agrees",
                                   "measurement", "within 1%", None, None)
    f.createIfcResourceApprovalRelationship("Checked", None, (objective,),
                                            approval)
    f.createIfcRelAssociatesApproval(gid("approval"), oh, title, None, [wall],
                                     approval)


def _returned():
    f = _wall(new_sets=False)
    _check(f, "Qto_BaseQuantities", "GrossVolume", "IfcVolumeMeasure", 2.0)
    _check(f, "Qto_BaseQuantities", "Count", "IfcCountMeasure", 1)
    _check(f, "Qto_BaseQuantities", "Height", "IfcLengthMeasure", 2.4)
    return f


def test_a_rebuild_moves_each_old_set_check_by_the_moves_file():
    rebuilt = _wall(new_sets=True)
    report = carry_forward(_returned(), rebuilt)
    assert sorted((m["from"], m["to"]) for m in report.moved) == [
        ("Qto_BaseQuantities.Count", "BIMForge_BaseQuantities.Count"),
        ("Qto_BaseQuantities.GrossVolume", "Qto_WallBaseQuantities.GrossVolume"),
        ("Qto_BaseQuantities.Height", "BIMForge_BaseQuantities.Height")]
    assert {m["global_id"] for m in report.moved} == {WALL}
    assert "moved" in report.to_dict()
    checks = {c["identifier"]: c for c in read_checks(rebuilt)}
    assert set(checks) == {f"{WALL}/Qto_WallBaseQuantities/GrossVolume",
                           f"{WALL}/BIMForge_BaseQuantities/Count",
                           f"{WALL}/BIMForge_BaseQuantities/Height"}
    wall = rebuilt.by_guid(WALL)
    for ident in (f"{WALL}/Qto_WallBaseQuantities/GrossVolume",
                  f"{WALL}/BIMForge_BaseQuantities/Height"):
        c = checks[ident]
        assert (c["set"], c["name"]) == tuple(ident.split("/")[1:])
        assert standing(wall, c)[0] == "agrees"


def test_a_rebuild_without_the_new_sets_leaves_the_checks_as_they_were():
    rebuilt = _wall(new_sets=False)
    report = carry_forward(_returned(), rebuilt)
    assert report.moved == []
    assert {c["identifier"] for c in read_checks(rebuilt)} == {
        f"{WALL}/Qto_BaseQuantities/{n}"
        for n in ("GrossVolume", "Count", "Height")}


def test_carrying_twice_moves_nothing_more():
    returned, rebuilt = _returned(), _wall(new_sets=True)
    carry_forward(returned, rebuilt)
    again = carry_forward(returned, rebuilt)
    assert again.moved == []
    assert len(read_checks(rebuilt)) == 3
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_carry_forward_moves.py bimforge/bim/tests/test_checks.py`
Expected: FAIL: `AttributeError: 'CarryReport' object has no attribute 'moved'`, and the checks error has no hint.

- [ ] **Step 3: The checks error names the standard set**

In `bimforge/bim/checks.py` replace

```python
    raise ValueError(f"element {element.GlobalId} has no {set_name}.{name}")
```

with

```python
    from bimforge.author.standard_qto import BIMFORGE_SET, standard_set
    hint = ""
    if set_name.startswith("Qto_") or set_name == BIMFORGE_SET:
        # M.17: where a quantity of this class is stated now
        std = standard_set(element.file.schema, element.is_a())
        hint = (f"; a {element.is_a()}'s quantities are in "
                + (f"{std} and {BIMFORGE_SET}" if std else BIMFORGE_SET))
    raise ValueError(f"element {element.GlobalId} has no {set_name}.{name}"
                     f"{hint}")
```

- [ ] **Step 4: `carry_forward` moves the old-set checks**

In `bimforge/bim/carry_forward.py`, in `CarryReport`, replace

```python
    modified: list[dict] = field(default_factory=list)
```

with

```python
    modified: list[dict] = field(default_factory=list)
    #: checks moved off the old generic quantity sets (M.17):
    #: {global_id, class, name, from, to}
    moved: list[dict] = field(default_factory=list)
```

In the module docstring replace

```
Nothing is merged field by field. The report says, both ways, what no longer
```

with

```
A measurement check keyed to a quantity of the old generic sets
(Qto_BaseQuantities, Qto_TakeoffBaseQuantities) is moved onto the set the
rebuilt element states that quantity in, by
bimforge/bim/contract/qto_moves.json (M.17), and the move is reported.

Nothing is merged field by field. The report says, both ways, what no longer
```

In `carry_forward`, replace

```python
    report.links = _resource_links(returned, copier)
```

with

```python
    report.links = _resource_links(returned, copier)
    _move_checks(rebuilt, report)
```

After the function `_resource_links`, add:

```python
def _states(element, set_name: str, name: str) -> bool:
    from bimforge.bim.ifc_takeoff import quantity_sets
    return any(qto.Name == set_name
               and any(q.Name == name for q in qto.Quantities or ())
               for qto in quantity_sets(element))


def _move_checks(rebuilt, report: CarryReport) -> None:
    """Move each carried measurement check keyed to a quantity of an old
    generic set onto where the rebuilt element states it (M.17), by the
    shipped moves file and never by name: the old volume-equivalent Height
    goes to BIMForge_BaseQuantities.Height, not to a standard set's Height,
    which means something else. The approval's Identifier and the metrics'
    reference paths are rewritten (and the titles, when the name changes).
    A rebuilt element that does not state the quantity there (a rebuild of
    an older file) keeps the check as it was."""
    from bimforge.author.standard_qto import LEGACY_SETS, moved
    from bimforge.bim.checks import LEVEL
    links: dict[int, list] = {}
    for link in rebuilt.by_type("IfcResourceApprovalRelationship"):
        if link.RelatingApproval is not None:
            links.setdefault(link.RelatingApproval.id(), []).append(link)
    for rel in rebuilt.by_type("IfcRelAssociatesApproval"):
        a = rel.RelatingApproval
        if a is None or a.Level != LEVEL or not foreign(rel):
            continue
        gid, _, rest = (a.Identifier or "").partition("/")
        set_name, _, name = rest.partition("/")
        if set_name not in LEGACY_SETS or not name:
            continue
        try:
            element = rebuilt.by_guid(gid)
        except RuntimeError:
            continue
        dest = moved(rebuilt.schema, element.is_a(), f"{set_name}.{name}")
        if dest is None:
            continue
        new_set, new_name = dest.split(".", 1)
        if not _states(element, new_set, new_name):
            continue
        a.Identifier = f"{gid}/{new_set}/{new_name}"
        retitle = new_name != name
        for link in links.get(a.id(), ()):
            for obj in link.RelatedResourceObjects or ():
                for m in getattr(obj, "BenchmarkValues", None) or ():
                    ref = m.ReferencePath
                    if (ref is not None and ref.InstanceName == set_name
                            and ref.InnerReference is not None
                            and ref.InnerReference.InstanceName == name):
                        ref.InstanceName = new_set
                        ref.InnerReference.InstanceName = new_name
                if retitle and obj.Name == f"Check: {name}":
                    obj.Name = f"Check: {new_name}"
        if retitle and a.Name == f"Check: {name}":
            a.Name = f"Check: {new_name}"
        report.moved.append({"global_id": gid, "class": element.is_a(),
                             "name": getattr(element, "Name", None),
                             "from": f"{set_name}.{name}", "to": dest})
```

- [ ] **Step 5: The CLI**

In `bimforge/bim/cli.py` replace

```python
    ck.add_argument("--what", help="SET.NAME measured: a quantity "
                                   "(Qto_BaseQuantities.GrossVolume) or a "
                                   "property (BIMForge_Dimensions.DesignHeight)")
```

with

```python
    ck.add_argument("--what", help="SET.NAME measured: a quantity in the "
                                   "element's standard set "
                                   "(Qto_WallBaseQuantities.GrossVolume on a "
                                   "wall) or in BIMForge_BaseQuantities "
                                   "(BIMForge_BaseQuantities.Height), or a "
                                   "property (BIMForge_Dimensions.DesignHeight)")
```

In `_report_carry` replace

```python
    print(f"Carried {carried.carried} addition(s) from {apps} "
          f"({carried.already_present} already present); report {path}")
```

with

```python
    print(f"Carried {carried.carried} addition(s) from {apps} "
          f"({carried.already_present} already present); report {path}")
    for m in carried.moved:
        print(f"  moved check {m['from']} -> {m['to']} on {m['class']} "
              f"{m.get('name') or ''} {m['global_id']} (M.17)")
```

- [ ] **Step 6: Run the tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_carry_forward_moves.py bimforge/bim/tests/test_checks.py bimforge/bim/tests/test_carry_forward.py bimforge/bim/tests/test_model_elements.py`
Expected: all pass (the existing "gone" test rebuilds a wall with no quantity set at all, so nothing moves and it still reads gone).

- [ ] **Step 7: Commit**

```bash
git add bimforge/bim/checks.py bimforge/bim/carry_forward.py bimforge/bim/cli.py bimforge/bim/tests/test_carry_forward_moves.py bimforge/bim/tests/test_checks.py
git commit -m "M.17: checks follow the quantities to their new sets" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 7: Cost items reference the new sets only

**Files:**
- Modify: `bimforge/bim/estimate5d.py` (imports ~87-90, `basis_of` ~425, the eligibility loop ~466-482, the child loop ~497-521)
- Test: `bimforge/bim/tests/test_estimate5d.py` (append)

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/bim/tests/test_estimate5d.py`:

```python
def _pile_with_sets(sets):
    """_pile_ifc's pile with its quantity sets replaced by {set: values}."""
    f = _pile_ifc()
    pile = f.by_type("IfcPile")[0]
    for rel in list(pile.IsDefinedBy or ()):
        if rel.RelatingPropertyDefinition.is_a("IfcElementQuantity"):
            ifcopenshell.api.pset.remove_pset(
                f, product=pile, pset=rel.RelatingPropertyDefinition)
    for name, values in sets.items():
        qto = ifcopenshell.api.pset.add_qto(f, product=pile, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=values)
    return f


def _cost_sets(f):
    """[[the set of each CostQuantities entry] per cost item that has one]."""
    out = []
    for ci in f.by_type("IfcCostItem"):
        if ci.CostQuantities:
            out.append([next(e.Name for e in f.get_inverse(q)
                             if e.is_a("IfcElementQuantity"))
                        for q in ci.CostQuantities])
    return out


def test_cost_items_reference_the_new_sets_only():
    """M.17: through the overlap the pile's Length is in the old set and its
    standard set; the cost item references the standard set's alone."""
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0},
        "BIMForge_BaseQuantities": {"Count": 1}})
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert _cost_sets(f) == [["Qto_PileBaseQuantities"]]


def test_a_file_from_before_references_its_old_set_once():
    f = _pile_with_sets({"Qto_BaseQuantities": {"Length": 12_500.0,
                                                "Count": 1}})
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert _cost_sets(f) == [["Qto_BaseQuantities"]]


def test_a_file_whose_standard_set_holds_part_never_mixes():
    # a 0.1.132-0.1.134 road corridor: a standard set beside the old one,
    # which alone has the element's Count
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0}})
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert _cost_sets(f) == [["Qto_BaseQuantities"]]
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_estimate5d.py -k "new_sets or before or never_mixes"`
Expected: FAIL: each item references both `Length` quantities (`[['Qto_BaseQuantities', 'Qto_PileBaseQuantities']]`, in either order).

- [ ] **Step 3: Read one set family, reference one quantity**

In `bimforge/bim/estimate5d.py` replace

```python
from bimforge.bim.ifc_takeoff import (
    DEFAULT_UNIT, MEASURE_DIM, classifications_of, convert, count_quantity,
    QUANTITY_DIM, normalize_map, quantities_of, quantity_entities,
    quantity_scale, resolve_measure, _declared, _unit_scales)
```

with

```python
from bimforge.author.standard_qto import LEGACY_SETS
from bimforge.bim.ifc_takeoff import (
    DEFAULT_UNIT, MEASURE_DIM, classifications_of, convert, count_quantity,
    QUANTITY_DIM, normalize_map, quantity_entities, quantity_scale,
    quantity_sets, resolve_measure, states_new_sets, _declared,
    _unit_scales)
```

Before `def embed_estimate`, add:

```python
def _new_set(name: str) -> bool:
    return name not in LEGACY_SETS


def _old_set(name: str) -> bool:
    return name in LEGACY_SETS


def _cost_sets(model):
    """element -> the predicate on a set's name its cost quantities are read
    through (M.17), one set family per schedule. A file that states its
    quantities in the new sets (ifc_takeoff.states_new_sets) is read
    through those alone, on every item, so no cost item points at a
    quantity of Qto_BaseQuantities, which the next release drops
    (ProjectCommand apportions a cost item's value through these
    references). An older file reads each element's old generic set where
    it has one, else its others."""
    if states_new_sets(model):
        return lambda el: _new_set

    def per_element(el):
        return (_old_set if any(q.Name in LEGACY_SETS
                                for q in quantity_sets(el)) else None)
    return per_element


def _on_occurrence(el, q) -> bool:
    """Whether quantity `q` is in one of `el`'s own sets, not its type's."""
    return any(q in (rel.RelatingPropertyDefinition.Quantities or ())
               for rel in getattr(el, "IsDefinedBy", None) or ()
               if rel.is_a("IfcRelDefinesByProperties")
               and rel.RelatingPropertyDefinition.is_a("IfcElementQuantity"))
```

Replace

```python
    basis_of = _UnitBasis(model)
```

with

```python
    basis_of = _UnitBasis(model)
    cost_sets = _cost_sets(model)
```

Replace

```python
            for el in elements:
                qtys = quantities_of(el)          # NATIVE — matches the rate
                # the takeoff's aliases (#363): a map's plain Weight reads
                # an element's GrossWeight, and the other way round
                found = resolve_measure(qtys, measure)
                if found is None:
                    report.elements_missing_measure.append(
                        (el.Name or el.is_a(), code, measure))
                    continue
                # the raw value's own scale: its quantity's Unit when it
                # names one, else the project unit of the dimension
                q_ent = quantity_entities(el).get(found)
```

with

```python
            for el in elements:
                # one set family for the whole schedule (M.17, _cost_sets)
                ents = quantity_entities(el, sets=cost_sets(el))
                qtys = {n: float(q[3]) for n, q in ents.items()   # NATIVE
                        if isinstance(q[3], (int, float))
                        and not isinstance(q[3], bool)}
                # the takeoff's aliases (#363): a map's plain Weight reads
                # an element's GrossWeight, and the other way round
                found = resolve_measure(qtys, measure)
                if found is None:
                    report.elements_missing_measure.append(
                        (el.Name or el.is_a(), code, measure))
                    continue
                # the raw value's own scale: its quantity's Unit when it
                # names one, else the project unit of the dimension
                q_ent = ents[found]
```

Replace

```python
                child = cost.add_cost_item(model, cost_item=parent)
                cost.edit_cost_item(model, child, attributes={
                    "Name": el.Name or f"{el.is_a()}-{el.GlobalId[:6]}"})
                cost.assign_cost_item_quantity(model, cost_item=child,
                                               products=[el],
                                               prop_name=found)
                if not (child.CostQuantities or ()):
                    # The measure passed eligibility off an INHERITED type
                    # Qto (quantities_of reads the type; assign walks only
                    # the occurrence's IsDefinedBy) — pricing this child
                    # would leave a rate with no quantities, which consumers
                    # read as a lump total. Unwind it: unassign first
                    # (remove_cost_item skips rels it is RelatingControl of,
                    # which would dangle), then reroute the element.
                    for arel in list(child.Controls or []):
                        ctl.unassign_control(
                            model, relating_control=child,
                            related_objects=list(arel.RelatedObjects))
                    cost.remove_cost_item(model, cost_item=child)
                    report.elements_missing_measure.append(
                        (el.Name or el.is_a(), code, measure))
                    continue
```

with

```python
                if not _on_occurrence(el, q_ent):
                    # The measure passed eligibility off an INHERITED type
                    # Qto (quantity_entities reads the type): a child priced
                    # on it would hold none of its element's own quantities,
                    # which consumers read as a lump total. Reroute the
                    # element instead.
                    report.elements_missing_measure.append(
                        (el.Name or el.is_a(), code, measure))
                    continue
                child = cost.add_cost_item(model, cost_item=parent)
                cost.edit_cost_item(model, child, attributes={
                    "Name": el.Name or f"{el.is_a()}-{el.GlobalId[:6]}"})
                # the one quantity priced (M.17), never every same-named
                # quantity of the element's sets, which
                # assign_cost_item_quantity(prop_name=) would reference:
                # through the overlap that is the old set's too
                ctl.assign_control(model, related_objects=[el],
                                   relating_control=child)
                child.CostQuantities = (q_ent,)
```

- [ ] **Step 4: Run the tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_estimate5d.py bimforge/bim/tests/test_cli_estimate5d.py`
Expected: all pass (the type-inherited-quantity test still reports the element as missing its measure).

- [ ] **Step 5: Commit**

```bash
git add bimforge/bim/estimate5d.py bimforge/bim/tests/test_estimate5d.py
git commit -m "M.17: cost items reference the new sets only" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 8: `dxf2bim` writes the standard sets

**Files:**
- Modify: `bimforge/bim/dxf2bim.py` (new `_write_quantities` after `_add_quantities` ~198-212; the call ~395-399)
- Test: `bimforge/bim/tests/test_dxf2bim_qto.py` (create)

- [ ] **Step 1: Write the failing test**

Create `bimforge/bim/tests/test_dxf2bim_qto.py`:

```python
"""dxf2bim writes the standard sets (M.17): a column its
Qto_ColumnBaseQuantities, a slab its thickness as the standard Width, a
proxy BIMForge_BaseQuantities alone, and every element whose set was the
generic Qto_TakeoffBaseQuantities keeps it through the overlap release."""
import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
pytest.importorskip("shapely")

import ifcopenshell.util.element as ue  # noqa: E402
from shapely.geometry import Polygon  # noqa: E402

from bimforge.bim.dxf2bim import Feature, build_ifc  # noqa: E402

COLUMN = {"GrossArea": 2.0, "Perimeter": 6.0, "Width": 3.0, "GrossVolume": 6.0}
SLAB = {"GrossArea": 2.0, "Perimeter": 6.0, "Width": 0.3, "GrossVolume": 0.6}
WALL = {"Length": 2.0, "Width": 0.2, "Height": 3.0, "GrossVolume": 1.2}


def _feature(cls, kind, measures, name):
    return Feature(layer="L", ifc_class=cls, predefined_type=None, kind=kind,
                   polygon=Polygon([(0, 0), (2, 0), (2, 1), (0, 1)]),
                   height=0.3, base_elevation=0.0, measures=dict(measures),
                   classification=None, properties={}, name=name)


def _sets(tmp_path, schema):
    features = [_feature("IfcColumn", "area", COLUMN, "COL-1"),
                _feature("IfcSlab", "area", SLAB, "SLAB-1"),
                _feature("IfcBuildingElementProxy", "area", SLAB, "PROXY-1"),
                _feature("IfcWall", "linear", WALL, "WALL-1")]
    out = tmp_path / "m.ifc"
    build_ifc(features, {"project": {
        "schema": schema,
        "guid_ns": "3b7a5c2e-0000-4000-8000-0000000d2b17"}}, str(out))
    f = ifcopenshell.open(str(out))
    return {e.Name: {s: {n: v for n, v in q.items() if n != "id"}
                     for s, q in ue.get_psets(e, qtos_only=True).items()}
            for e in f.by_type("IfcElement")}


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_dxf2bim_writes_the_standard_sets(tmp_path, schema):
    got = _sets(tmp_path, schema)
    col = got["COL-1"]
    assert set(col) == {"Qto_TakeoffBaseQuantities", "Qto_ColumnBaseQuantities",
                        "BIMForge_BaseQuantities"}
    assert col["Qto_TakeoffBaseQuantities"] == COLUMN
    assert col["Qto_ColumnBaseQuantities"] == {"GrossVolume": 6.0}
    assert col["BIMForge_BaseQuantities"] == {
        "GrossArea": 2.0, "Perimeter": 6.0, "Width": 3.0}
    # the slab's set always had the standard name: now standard names only,
    # its extrusion depth the standard Width
    assert got["SLAB-1"] == {"Qto_SlabBaseQuantities": SLAB}
    proxy = got["PROXY-1"]
    assert set(proxy) == {"Qto_TakeoffBaseQuantities", "BIMForge_BaseQuantities"}
    assert proxy["BIMForge_BaseQuantities"] == SLAB
    # a wall drawn as a line is a constant-section prism: its Width and
    # Height are the standard thickness and height
    assert got["WALL-1"] == {"Qto_WallBaseQuantities": WALL}
```

- [ ] **Step 2: Run the test to see it fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_dxf2bim_qto.py`
Expected: FAIL: the column has `Qto_TakeoffBaseQuantities` alone.

- [ ] **Step 3: Write the sets by the table**

In `bimforge/bim/dxf2bim.py`, after the function `_add_quantities`, add:

```python
#: a layer's measures whose meaning is the standard one for the class
#: (M.17), given to the standard set as a family gives Element.standard_qto:
#: a slab drawn as an area is extruded by its thickness, so its Width is the
#: standard thickness; a wall drawn as a line is a constant-section prism,
#: so its Width and Height are the standard thickness and height
_STANDARD_MEASURES = {("IfcSlab", "area"): ("Width",),
                      ("IfcWall", "linear"): ("Width", "Height")}
#: the classes whose set always had the standard set's name
_STANDARD_NAMED = ("IfcSlab", "IfcWall")


def _write_quantities(model, element, feature: Feature) -> None:
    """The element's quantity sets (M.17): its class's standard set and
    BIMForge_BaseQuantities, by the table emit_ifc uses
    (bimforge.author.standard_qto), and, for an element whose set was the
    generic Qto_TakeoffBaseQuantities, that set as before, through the
    overlap release. A slab's and a wall's set always had the standard
    set's name; it now holds the standard names only."""
    from bimforge.author.standard_qto import (LEGACY_TAKEOFF_SET, place,
                                              standard_set, write_set)
    cls = element.is_a()
    if cls not in _STANDARD_NAMED:
        _add_quantities(model, element, LEGACY_TAKEOFF_SET, feature.measures)
    std = standard_set(model.schema, cls)
    declared = _STANDARD_MEASURES.get((cls, feature.kind), ()) if std else ()
    known = {n: ("length", v) for n, v in feature.measures.items()
             if n in declared}
    computed = [(_QTY_ENTITY.get(n, ("IfcQuantityLength",))[0], n, float(v))
                for n, v in feature.measures.items() if n not in known]
    placed = place(model.schema, cls, computed,
                   {std: known} if known else None, label=feature.name)
    for set_name, rows in placed.items():
        write_set(model, element, set_name, rows)
```

Replace

```python
        # quantities
        qto_name = {"IfcSlab": "Qto_SlabBaseQuantities",
                    "IfcWall": "Qto_WallBaseQuantities"}.get(f.ifc_class,
                    "Qto_TakeoffBaseQuantities")
        _add_quantities(model, element, qto_name, f.measures)
```

with

```python
        # quantities (M.17): the class's standard set and
        # BIMForge_BaseQuantities, and the old generic set through the
        # overlap release
        _write_quantities(model, element, f)
```

- [ ] **Step 4: Run the dxf2bim tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_dxf2bim_qto.py bimforge/bim/tests/test_dxf2bim_classification.py bimforge/bim/tests/test_georef.py bimforge/bim/tests/test_georef_base_in_crs.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add bimforge/bim/dxf2bim.py bimforge/bim/tests/test_dxf2bim_qto.py
git commit -m "M.17: dxf2bim writes the standard sets" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 9: The conformance suite, the rule baseline and the inventory

**Files:**
- Create: `bimforge/bim/tests/conformance_specs/standard-qto-only.spec.yaml`
- Modify: `bimforge/bim/tests/test_conformance.py`
- Modify: `scripts/bsi_baseline.yaml`
- Regenerate: `docs/ifc-inventory.json`, `docs/ifc-inventory.md`

- [ ] **Step 1: The file without the old sets**

Create `bimforge/bim/tests/conformance_specs/standard-qto-only.spec.yaml`:

```yaml
# Conformance spec (CI builds it; no example does): the B3 retaining wall of
# caltrans-b3-retaining-wall.spec.yaml written without the old generic
# Qto_BaseQuantities (outputs.ifc_legacy_qto: false), the shape the release
# after the M.17 overlap writes, so the bsi-rules job holds a file with the
# standard sets alone to an empty QTY001 baseline entry.
# Fixture values from that example; not a project or a bid.
family: standard-plan
params:
  tables_file: ./caltrans-b3-tables.example.yaml
  alignment:
    pob: {station: 0.0, northing: 1943000.0, easting: 6594000.0}
    run: [{kind: tangent, bearing: "N 0-0-0 E", length: 64.0}]
  walls:
    - name: R1
      wall_type: 1
      front_side: Lt
      beg: {station: 0.0}
      end: {station: 64.0}
      grid_ft: 8.0
      design_h_segments: [{length_ft: 32.0, H_ft: 8}, {length_ft: 32.0, H_ft: 10}]
      top_of_wall: {start_station: 0.0, grid_ft: 8.0, elevs: [109.0, 109.0, 109.0, 109.0, 109.0, 109.0, 109.0, 109.0, 109.0]}
      footing_bottom: {steps: [{station: 0.0, elev: 100.0}]}
paycodes: ./caltrans-b3-retaining-wall.paycodes.yaml
outputs:
  ifc: out/standard-qto-only.ifc
  takeoff_map: out/standard-qto-only-takeoff-map.yaml
  ifc_legacy_qto: false
project:
  name: "B3 Retaining Wall, standard sets only (conformance)"
  epsg: 2226
  base: [6594000.0, 1943000.0, 100.0]
  guid_ns: "3b7a5c2e-0000-4000-8000-00000c110017"
  facility: {kind: road, name: "B3 Retaining Wall"}

# IFC4X3: the road it serves, its roadside part
spatial_parts:
  - {match: ".", part: {name: Roadside, predefined_type: ROADSIDE, usage_type: LATERAL}}
```

- [ ] **Step 2: Write the conformance tests**

In `bimforge/bim/tests/test_conformance.py`, after the function `_clean`, add:

```python
def _built_or_skip(built, name, schema):
    if (name, schema) not in built:
        pytest.skip(f"{name} names the schemas it is built on")
    if isinstance(built[name, schema], str):
        pytest.skip(built[name, schema])
    return built[name, schema]


def _spec_doc(name: str) -> dict:
    """The spec `name` is built from: a conformance spec or an example."""
    p = CONFORMANCE_SPECS / f"{name}.spec.yaml"
    text = (p.read_text("utf-8") if p.exists() else
            (files("bimforge.author") / "examples" / f"{name}.spec.yaml")
            .read_text("utf-8"))
    return yaml.safe_load(text)


def _qsets(el) -> dict:
    """{set name: {quantity name: (entity, value)}} of el's own sets."""
    out = {}
    for rel in el.IsDefinedBy or ():
        d = rel.RelatingPropertyDefinition
        if rel.is_a("IfcRelDefinesByProperties") and \
                d.is_a("IfcElementQuantity"):
            out[d.Name] = {q.Name: (q.is_a(), q[3]) for q in d.Quantities or ()
                           if q.is_a("IfcPhysicalSimpleQuantity")}
    return out


def _standard_set_findings(f) -> list[str]:
    """QTY001 as bimforge holds itself to it (M.17), on every set but the
    old generic two: a Qto_ set is the standard set the templates apply to
    the element's class, holding only its template's names in its
    template's entities, MethodOfMeasurement BaseQuantities; and no name is
    in both of an element's new sets."""
    from bimforge.author.standard_qto import (BIMFORGE_SET, LEGACY_SETS,
                                              standard_set,
                                              template_quantities)
    found = []
    for el in f.by_type("IfcElement"):
        for rel in el.IsDefinedBy or ():
            d = rel.RelatingPropertyDefinition
            if not (rel.is_a("IfcRelDefinesByProperties")
                    and d.is_a("IfcElementQuantity")) or d.Name in LEGACY_SETS:
                continue
            where = f"{el.Name} ({el.is_a()}) {d.Name}"
            if d.MethodOfMeasurement != "BaseQuantities":
                found.append(f"{where}: MethodOfMeasurement "
                             f"{d.MethodOfMeasurement!r}")
            if d.Name == BIMFORGE_SET:
                continue
            std = standard_set(f.schema, el.is_a())
            if d.Name != std:
                found.append(f"{where}: not the class's standard set ({std})")
                continue
            tpl = template_quantities(f.schema, d.Name)
            for q in d.Quantities or ():
                if tpl.get(q.Name) != q.is_a():
                    found.append(f"{where}.{q.Name}: a {q.is_a()}; the "
                                 f"template has {tpl.get(q.Name)}")
        sets = _qsets(el)
        own = set(sets.get(BIMFORGE_SET, {}))
        for s, quantities in sets.items():
            if s not in LEGACY_SETS and s != BIMFORGE_SET \
                    and own & set(quantities):
                found.append(f"{el.Name}: {sorted(own & set(quantities))} "
                             f"stated in {s} and {BIMFORGE_SET}")
    return found


def _moves_findings(f, legacy: str) -> list[str]:
    """Every quantity of the old set `legacy` is, by qto_moves.json, in the
    set and name the element states it in now, the same entity and value."""
    from bimforge.author.standard_qto import moved
    found = []
    for el in f.by_type("IfcElement"):
        sets = _qsets(el)
        for name, (ent, value) in sets.get(legacy, {}).items():
            dest = moved(f.schema, el.is_a(), f"{legacy}.{name}")
            if dest is None:
                found.append(f"{el.Name} ({el.is_a()}): qto_moves.json has no "
                             f"move for {legacy}.{name}")
                continue
            s, n = dest.split(".", 1)
            got = sets.get(s, {}).get(n)
            if got is None or got[0] != ent or abs(float(got[1]) - float(
                    value)) > 1e-9 * max(abs(float(value)), 1e-12):
                found.append(f"{el.Name} ({el.is_a()}): {legacy}.{name} = "
                             f"{value} moves to {dest}, which is {got}")
    return found


def _without_sets(path, drop):
    """The IFC at `path` with the quantity sets `drop(name)` picks removed."""
    f = ifcopenshell.open(str(path))
    for rel in list(f.by_type("IfcRelDefinesByProperties")):
        d = rel.RelatingPropertyDefinition
        if d.is_a("IfcElementQuantity") and drop(d.Name):
            quantities = list(d.Quantities or ())
            f.remove(rel)
            f.remove(d)
            for q in quantities:
                f.remove(q)
    return f


def _pay(f, tmap) -> list:
    """The takeoff's rows: code, item, unit, quantity, and each element's
    GlobalId and value."""
    from bimforge.bim.ifc_takeoff import _build_takeoff
    takeoff, _ = _build_takeoff(f, tmap)
    return [(r["cost_code"], r["item_number"], r["unit"], r["quantity"],
             sorted((e["global_id"], None if e["value_si"] is None
                     else round(e["value_si"], 9)) for e in r["elements"]))
            for r in takeoff["rows"]]


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", EXAMPLES + VARIANTS)
def test_every_quantity_is_in_its_standard_set_or_bimforges(built, name,
                                                            schema):
    """M.17, on every output: each standard set is the class's, holds only
    its template's names, no name is in both new sets, and every quantity
    of the old set is where qto_moves.json says, with its value."""
    f = ifcopenshell.open(str(_built_or_skip(built, name, schema)))
    assert _standard_set_findings(f) == []
    assert _moves_findings(f, "Qto_BaseQuantities") == []


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", EXAMPLES + VARIANTS)
def test_the_takeoff_is_one_from_either_set_family(built, name, schema):
    """M.17: all three sets (this release's file), the new sets alone (the
    next release's) and the old sets alone (a file from before) give one
    takeoff, row by row and element by element."""
    from bimforge.author.standard_qto import LEGACY_SETS
    path = _built_or_skip(built, name, schema)
    doc = _spec_doc(name)
    rel = (doc.get("outputs") or {}).get("takeoff_map")
    if not rel:
        pytest.skip(f"{name} writes no takeoff map")
    tmp = Path(path).parents[len(Path(doc["outputs"]["ifc"]).parts) - 1]
    tmap = yaml.safe_load((tmp / rel).read_text("utf-8"))
    every = _pay(ifcopenshell.open(str(path)), tmap)
    assert _pay(_without_sets(path, lambda n: n in LEGACY_SETS), tmap) == every
    f = ifcopenshell.open(str(path))
    if any(q.Name in LEGACY_SETS for q in f.by_type("IfcElementQuantity")):
        assert _pay(_without_sets(path, lambda n: n not in LEGACY_SETS),
                    tmap) == every


@pytest.mark.parametrize("schema", SCHEMAS)
def test_the_standard_sets_alone_variant_writes_no_old_set(built, schema):
    from bimforge.author.standard_qto import LEGACY_SETS
    f = ifcopenshell.open(str(_built_or_skip(built, "standard-qto-only",
                                             schema)))
    names = {q.Name for q in f.by_type("IfcElementQuantity")}
    assert not names & set(LEGACY_SETS)
    assert {"Qto_WallBaseQuantities", "Qto_FootingBaseQuantities",
            "BIMForge_BaseQuantities"} <= names
```

In `test_dxf2bim_sample_is_conformant`, replace

```python
    f = ifcopenshell.open(str(out))
    assert f.schema == _schema_of(schema)
    _clean(f, _label("dxf2bim-sample", schema))
```

with

```python
    f = ifcopenshell.open(str(out))
    assert f.schema == _schema_of(schema)
    _clean(f, _label("dxf2bim-sample", schema))
    # M.17: the standard sets, and the old generic set's moves
    assert _standard_set_findings(f) == []
    assert _moves_findings(f, "Qto_TakeoffBaseQuantities") == []
```

- [ ] **Step 3: The rule baseline**

In `scripts/bsi_baseline.yaml` replace QTY001's `why`:

```yaml
    why: >-
      Every element carries one generic quantity set, Qto_BaseQuantities
      (dxf2bim's Qto_TakeoffBaseQuantities); the standard names are per
      class (Qto_WallBaseQuantities, Qto_FootingBaseQuantities, ...). Audit
      phase 3 / C.6 writes the standard sets.
```

with

```yaml
    why: >-
      M.17 writes every element's quantities in its class's standard set
      and BIMForge_BaseQuantities, and keeps the old generic
      Qto_BaseQuantities (dxf2bim's Qto_TakeoffBaseQuantities) beside them
      through the overlap release, 0.1.135, for readers to move first. The
      finding is that set; it and this entry go in 0.1.136. The
      standard-qto-only output, built without it, is held to no QTY001.
```

and add the new outputs under GRF005 (not under QTY001: a QTY001 finding on them fails `scripts/bsi_rules.py`). Replace

```yaml
      - spillway
      - spillway-ifc4
      - tubular-handrail
      - tubular-handrail-ifc4
  ALS016:
```

with

```yaml
      - spillway
      - spillway-ifc4
      - standard-qto-only
      - standard-qto-only-ifc4
      - tubular-handrail
      - tubular-handrail-ifc4
  ALS016:
```

- [ ] **Step 4: Run the conformance suite, writing its files**

Run: `BIMFORGE_CONFORMANCE_OUT=out/conformance PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_conformance.py`
Expected: all pass, none skipped for a missing dependency; `out/conformance/standard-qto-only.ifc` and `out/conformance/standard-qto-only-ifc4.ifc` exist. If `_moves_findings` names a class qto_moves.json has no move for, add the class to `WRITTEN_CLASSES` in `bimforge/author/standard_qto.py`, regenerate the moves file (Task 2 Step 5) and run again; if that class's templates offer a set (the Task 1 test then fails), stop and report it to the controller: a row is a reviewed decision.

- [ ] **Step 5: Regenerate the inventory**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/ifc_inventory.py out/conformance`
Then: `PYTHONPATH=. C:/Python314/python.exe scripts/ifc_inventory.py out/conformance --check`
Expected: the second exits 0. `git diff docs/ifc-inventory.md` shows `BIMForge_BaseQuantities` and the standard sets on more classes (footing, wall, beam, column, member, plate, pipe segment, slab, reinforcing bar, covering) and no other change.

- [ ] **Step 6 (optional locally; CI runs it): buildingSMART's rules**

With an ifc-gherkin-rules checkout at the ref `bimforge/bim/contract/bsi_rules.yaml` pins and a Python that runs it: `PYTHONPATH=. C:/Python314/python.exe scripts/bsi_rules.py --rules <checkout> --python <its python> out/conformance`
Expected: exit 0: no new finding, no stale entry (QTY001 still found on every output it lists, and not on `standard-qto-only`).

- [ ] **Step 7: Commit**

```bash
git add bimforge/bim/tests/conformance_specs/standard-qto-only.spec.yaml bimforge/bim/tests/test_conformance.py scripts/bsi_baseline.yaml docs/ifc-inventory.json docs/ifc-inventory.md
git commit -m "M.17: conformance holds every output to the standard sets" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 10: Docs

**Files:**
- Modify: `README.md`, `bimforge/bim/takeoff_workbook.py` (docstring ~14-16, note ~597), `CHANGELOG.md`, `ROADMAP.md`

- [ ] **Step 1: README**

In `README.md` replace

```
no classification code, which the takeoff only warns about.
```

with

```
no classification code, which the takeoff only warns about.

Every element's quantities are in buildingSMART's standard quantity set for
its class (`Qto_WallBaseQuantities`, `Qto_FootingBaseQuantities`, ...) under
the standard names, where the standard meaning is what bimforge measured,
and the rest in `BIMForge_BaseQuantities`: Count outside a reinforcing set,
the footprint's mean Width, the volume-equivalent Height, and every quantity
of a class with no standard set. One reviewed table,
`bimforge/author/standard_qto.py`, decides. Through 0.1.135 the old generic
`Qto_BaseQuantities` (dxf2bim's `Qto_TakeoffBaseQuantities`) is written
beside them; 0.1.136 drops it. `bimforge/bim/contract/qto_moves.json` says,
per schema and class, where each of its quantities is now.
```

- [ ] **Step 2: The takeoff workbook's docs**

In `bimforge/bim/takeoff_workbook.py` replace

```
`Qto_BaseQuantities` in the file's declared units (scaled to SI by
```

with

```
the element's quantity sets (its class's standard set and
`BIMForge_BaseQuantities`, M.17) in the file's declared units (scaled to SI by
```

and replace

```python
        "of the emitted solid (Qto_BaseQuantities GrossVolume). Δ box vs "
```

with

```python
        "of the emitted solid (its GrossVolume). Δ box vs "
```

- [ ] **Step 3: The release notes' table**

Run: `PYTHONPATH=. C:/Python314/python.exe -m bimforge.author.standard_qto --table`
Expected: a Markdown table, one row per class in `WRITTEN_CLASSES`, and a closing sentence. Keep the output for Step 4.

- [ ] **Step 4: CHANGELOG**

In `CHANGELOG.md`, under `## Unreleased`, insert at the top of `### Added` (directly after the `### Added` line and its blank line):

```
- **Quantities in buildingSMART's standard sets (M.17).** `build` and
  `dxf2bim` write every element's quantities in the standard quantity set
  of the class it is written as (`Qto_WallBaseQuantities`,
  `Qto_FootingBaseQuantities`, `Qto_SlabBaseQuantities`, and the beam,
  column, member, pile, plate, pipe-segment, covering, reinforcing,
  railing, course and earthworks sets), under the standard names, where the
  standard meaning is what bimforge measured, and the rest in
  `BIMForge_BaseQuantities`: Count outside a reinforcing set, the
  footprint's mean Width and the volume-equivalent Height, a slab's Length,
  a column's and a member's plan Length, OuterSurfaceArea, and every
  quantity of a class with no standard set (a proxy, a fastener, an
  accessory, an assembly, pay-item excavation, a bearing, a geographic
  element, and the IFC4X3-only classes on IFC4). Each quantity is stated
  once across the two, with the value and unit it had; a wall's GrossArea
  is its `GrossFootPrintArea` (IFC4: `GrossFootprintArea`), a bar's
  GrossWeight its `Weight`. One reviewed table,
  `bimforge/author/standard_qto.py`, decides, held by a test to
  ifcopenshell's quantity templates on IFC4X3 and IFC4; the road
  corridor's sets go through it too. M.3's formulas keep their text: the
  box's Length is in the standard set and its Width and Height in
  `BIMForge_BaseQuantities`, and the gate reads a formula over both (a
  name the two state with different values fails it).
  `Element.standard_qto` takes `count` and `weight` (lb) measures, and
  refuses a name its set's template does not define or a value the build
  measured differently. The new sets have keyed GlobalIds and are written
  after the sweep, so no recorded GlobalId moves; the IFC4 golden digests
  are re-recorded.
- **`bimforge/bim/contract/qto_moves.json`.** Per schema and class, where
  each quantity of `Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities` is
  stated from this release (`Qto_BaseQuantities.Height` ->
  `BIMForge_BaseQuantities.Height` on a wall, never the standard set's
  Height), for every quantity bimforge writes; generated from the table
  (`python -m bimforge.author.standard_qto`) and held by tests to the table
  and to what a build writes. For a reader that keys records by GlobalId,
  set and name outside the file. A conformance spec
  (`standard-qto-only`) builds a file without the old sets
  (`outputs: {ifc_legacy_qto: false}`) and CI holds it to no QTY001.
```

and insert at the top of `### Changed` (directly after the `### Changed` line and its blank line):

```
- **Deprecated: `Qto_BaseQuantities` and `Qto_TakeoffBaseQuantities`.**
  0.1.135 writes them as before, beside the new sets, so readers move
  first; 0.1.136 drops them, and buildingSMART's QTY001 leaves
  `scripts/bsi_baseline.yaml` with them (C.14). Through 0.1.135 each
  quantity is stated twice per element: a reader that reads one named
  quantity from one set, or set by set, sees no change; one that adds up
  every quantity across all of an element's sets counts each twice. If a
  reader reports that, the old set becomes opt-in (`est-bim build
  --legacy-qto`) instead. The moves are tabled below.
- **Readers take the standard set first.** A name in several of an
  element's sets is read from the standard set, then
  `BIMForge_BaseQuantities`, then the old set (`ifc_takeoff`, `ifc2gis`,
  `model-elements`); the values agree, so every takeoff is unchanged.
  `est-bim model-elements` sends `source` as the set the value was read
  from (`Qto_WallBaseQuantities.GrossVolume`,
  `BIMForge_BaseQuantities.GrossVolume`), and `--form-area` takes the new
  names and follows an old `Qto_BaseQuantities.Name` to its new set. The
  takeoff reads Depth, Thickness, UndisturbedVolume, CompactedVolume and
  LooseVolume, and a map's GrossArea reads a wall's GrossFootPrintArea.
- **For BidSheet.ai: the first import after the switch reports every
  modelled element as changed, once.** BidSheet.ai stores `source` in each
  modelled quantity's formula text (`IFC <source>`) and matches only its
  `IFC` prefix, so an import of a 0.1.135 file reports every modelled
  quantity changed with identical values; values, units and prices are
  unchanged, and the workbook fingerprint does not include the formula.
  A build-to-build compare also reports the added sets, and a count of
  stated quantities doubles.
- **Cost items reference the new sets only.** `estimate5d` references the
  one quantity it priced, from the new sets on every item of a schedule
  when the file states its quantities there, so no cost item points at a
  quantity 0.1.136 drops (ProjectCommand apportions a cost item through
  these references). It no longer references every same-named quantity of
  an element (an older road corridor's Length items referenced two). An
  older file reads each element's old set.
- **Checks follow their quantity.** `carry_forward` moves a check keyed to
  `Qto_BaseQuantities.X` or `Qto_TakeoffBaseQuantities.X` onto the set the
  rebuilt element states it in, by `qto_moves.json`, so it reads current
  or lapsed, never gone (ProjectCommand, m-740); the carry report lists
  each move (`moved`). `est-bim check` help and a missing quantity's error
  name the class's standard set.
- **`dxf2bim` writes the standard sets.** A column, a covering or a proxy
  keeps `Qto_TakeoffBaseQuantities` through 0.1.135 and gains its standard
  set (where its class has one) and `BIMForge_BaseQuantities`. A slab's and
  a wall's set always had the standard name: an area slab's extrusion depth
  stays its Width (the thickness) and a line-drawn wall keeps Width and
  Height, while an area-drawn wall's Width and Perimeter move to
  `BIMForge_BaseQuantities` and its GrossArea becomes
  `GrossFootPrintArea`.
```

Then, at the end of the Unreleased `### Changed` section (directly before the line `## 0.1.133 — 2026-11-26`), insert

```
#### Where the old quantities are now (M.17)

```

followed by the Step 3 output and one blank line, so the table closes the Unreleased section after its last entry.

- [ ] **Step 5: ROADMAP**

In `ROADMAP.md`, in the `| M.17 |` row, replace

```
First step done in #118 (0.1.132): `Element.standard_qto` writes a class's standard set beside `Qto_BaseQuantities`, takeoff unchanged. Next: the rest of the move |
```

with

```
Done in #<PR> (0.1.135, the overlap): every element's quantities in its class's standard set or `BIMForge_BaseQuantities` by one reviewed table (`bimforge/author/standard_qto.py`), M.3's formulas read over both, readers standard-first, cost items on the new sets only, checks moved by the shipped `bimforge/bim/contract/qto_moves.json`, and `Qto_BaseQuantities` / `Qto_TakeoffBaseQuantities` written alongside for one release. Next (0.1.136): drop them, and QTY001 with them (C.14) |
```

`#<PR>` is left as that literal text: the controller fills it in after the PR is opened. Nothing else in the plan uses a placeholder.

In the `| C.14 |` row replace

```
**QTY001**, 34 outputs, the generic quantity set name (M.17, first step done);
```

with

```
**QTY001**, the generic quantity set name: from 0.1.135 every element's quantities are in its standard set or `BIMForge_BaseQuantities` (M.17) and a conformance file built without the old sets raises none, but the old sets are written through that release for readers, so QTY001 stays on their outputs and leaves the baseline in 0.1.136, when they are dropped;
```

- [ ] **Step 6: Check the docs and the provenance scan**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/deorg_scan.py`
Expected: `provenance scan clean ...`.
Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/bim/tests/test_takeoff_workbook.py`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add README.md bimforge/bim/takeoff_workbook.py CHANGELOG.md ROADMAP.md
git commit -m "M.17: docs, release notes and the roadmap" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

---

### Task 11: Full verification

- [ ] **Step 1: The full suite**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider` (about 49 minutes; run it in the background and wait for it).
Expected: all pass. A failure is a regression to debug with superpowers:systematic-debugging, not an assertion to relax. The one kind of test that may need its reading changed is one that took an element's quantity set by position (`next(...)` over `IsDefinedBy`, or the last set of a loop winning) and asserted the old single-set shape; change it to read the sets by name, as Task 3 does for `test_dictionary.py` and `test_volume_formulas_are_written_and_recompute`, and note each such edit in the PR description.

- [ ] **Step 2: The inventory and the moves file are current**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/ifc_inventory.py out/conformance --check`
Expected: exit 0.
Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_standard_qto.py -k shipped`
Expected: 1 passed.

- [ ] **Step 3: Provenance**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/deorg_scan.py`
Expected: clean.

- [ ] **Step 4: Commit any fix from Step 1**

```bash
git add -u
git commit -m "M.17: tests read the quantity sets by name" -m "Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828"
```

(Skip when Step 1 needed no change.)

---

## Self-review against the spec

| Spec requirement | Where |
|---|---|
| The standard set is the one the templates apply to the class written, on the schema written, without `Qto_BodyGeometryValidation`; a class written as another gets that class's set or none | Task 1 (`standard_set`, `_NOT_A_TAKEOFF`), Task 3 (`place(ctx.schema, ifc_class, ...)`, family sets dropped when the class differs) |
| One reviewed table decides, not name matching; the first table's rows | Task 1 `ROWS` (refinements 1, 2, 12 where it departs) |
| Width, Height, a slab's Length and Depth, OuterSurfaceArea, the proxy set left out | Task 1 `ROWS` and module docstring; tests `test_a_wall_is_placed...`, `test_a_class_with_no_standard_set...` |
| A family that knows a standard value gives it through `standard_qto` | Task 1 `place(family=)`, Task 3 loop, Task 8 dxf2bim |
| A test holds the table to the templates on both schemas | Task 1 `test_every_row_names_only_template_quantities_of_their_measure` |
| Any other set the templates offer for a written class gets a row | Task 1 `test_every_written_class_gets_the_set_its_templates_apply` |
| `MethodOfMeasurement` BaseQuantities on every standard set | Task 1 `write_set` test; Task 9 `_standard_set_findings` |
| The road corridor's `standard_qto` goes through the same table, one code path writes every set | Task 3 (in-loop family set via `place` + `write_set`), Task 1 course test |
| `Element.standard_qto` keeps its shape; count and weight measures | Task 1 `MEASURES`, Task 3 Step 9 |
| `BIMForge_BaseQuantities`: Count outside rebar, Width, Height, names the set lacks or leaves out, every quantity of a class with no set (the listed classes and IFC4X3-only classes on IFC4) | Task 1 `place`, tests; Task 3 `test_quantities_go_to_the_standard_set_or_bimforges` |
| Each quantity once, in one of the two, never both; values and units as computed today | Task 1 `test_every_quantity_is_in_exactly_one_set`; Task 9 `_standard_set_findings` (by name) and `_moves_findings` (values) |
| The set name ends in BaseQuantities so `takeoff.ids` matches unchanged | `BIMFORGE_SET`; the conformance verdict (takeoff contract) in Task 9 |
| The M.3 formula stays on GrossVolume wherever it lands, same text | Task 1 `volume_formula=` in `place`; Task 3 `test_the_box_formula_holds_across_a_walls_two_sets` |
| `gate.formula_issues` resolves over standard set + `BIMForge_BaseQuantities` + `BIMForge_Dimensions`; a name stated with two values fails | Task 4 (refinement 5) |
| `volume_formula` checks names against the same union | Task 3 Step 4 |
| Overlap: `Qto_BaseQuantities` written exactly as today; CHANGELOG deprecation naming the dropping release | Task 3 (legacy written first, unchanged); Task 10 CHANGELOG (0.1.136) |
| Cost items reference the new sets' quantity instances only, every item of a schedule, never a mix | Task 7 (refinement 8) |
| dxf2bim's `Qto_TakeoffBaseQuantities` placed by the same table, old set written through the overlap | Task 8 (refinement 6) |
| QTY001 stays in the baseline through the overlap | Task 9 Step 3 (entry kept, `why` updated) |
| The double count through the overlap accepted; `--legacy-qto` fallback named | Task 10 CHANGELOG |
| Takeoff and ifc2gis read standard, then BIMForge, then old | Task 5 (`set_rank`, `quantity_sets`, `ifc2gis`) |
| `MEASURE_DIM` learns Depth, Thickness, UndisturbedVolume, CompactedVolume, LooseVolume; Weight as GrossWeight's alias | Task 5 Step 3 (Weight alias already present; test asserts it) |
| model-elements `_pick` same order; `source` the set read; `--form-area` new names and the old through the overlap | Task 5 Steps 5-6 and tests |
| `est-bim check` help and errors name the class's standard set; a check on `Qto_BaseQuantities.X` keeps working through the overlap | Task 6 Steps 3, 5 (the old set is still written, so `_target` finds it) |
| `carry_forward` moves by the moves table, never by name; Height to `BIMForge_BaseQuantities.Height`; reported | Task 6 Step 4, tests (refinement 7) |
| `qto_moves.json` generated from the table, held current by a test, per schema and class, every quantity; release notes print it as a table; `carry_forward` reads it | Task 2; Task 9 `_moves_findings`; Task 10 Steps 3-4; Task 6 |
| What a reader sees once: doubled count, build-to-build compare, BidSheet.ai's "every modelled element changed once" | Task 10 CHANGELOG |
| Docs: `takeoff_workbook` and README name the new sets; the example takeoff map unchanged | Task 10 Steps 1-2 (no map edited) |
| Not changed: values, units, which elements carry them, takeoff totals, `BIMForge_Dimensions`, the corridor's dimension formulas, `takeoff.ids`' set pattern, other psets, GlobalIds | Task 9 takeoff test; Task 3 keyed sets + `test_example_globalids` (refinement 3); no edit to `dimensions.py` |
| `takeoff.ids` and `takeoff-coverage.ids` gain the new measure names (additions only): `MEASURE_DIM`'s new names in the dimension check, the footprint areas and earthwork volumes in `SUMMABLE` | Task 5: `takeoff_ids.SUMMABLE`, both files regenerated by `python -m bimforge.bim.takeoff_ids`, `test_committed_documents_are_the_generated_ones` |
| Test: every class on both schemas, its set the templates', only template names and measure types, MethodOfMeasurement; a class with no set writes none | Task 1; Task 9 `_standard_set_findings` |
| Test: each row's names exist in the template on each schema that has the set | Task 1 |
| Test: every example's takeoff identical before and after, quantity by quantity | Task 9 `test_the_takeoff_is_one_from_either_set_family` |
| Test: box formula on a wall across the two sets; a formula naming a quantity in no set fails; a name in two sets with two values fails `formula_issues` | Task 3, Task 4; existing `test_volume_formula_refuses_what_the_quantities_cannot_carry` |
| Test: no quantity stated in both new sets | Task 1, Task 9 |
| Test: readers on new-only and all-three files give the same answer; `source` names the new set | Task 5 |
| Test: `carry_forward` moves GrossVolume, Count and Height on a wall, and reports each | Task 6 |
| Test: `qto_moves.json` matches the table and what a build writes, both schemas, every class | Task 2, Task 9 |
| Test: cost items reference only new-set quantities, every item | Task 7 |
| Test: dxf2bim column, slab Width, proxy, all keep the old set | Task 8 (the slab's and wall's old set is the standard-named set, refinement 6) |
| CI: no QTY001 beyond the old sets, by a file without them held to an empty QTY001 entry; inventory regenerated | Task 9 (refinement 10) |
| ROADMAP M.17 and C.14 rows | Task 10 Step 5 |
