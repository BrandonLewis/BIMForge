# The IFC4X3 facility tree by default (C.13) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On IFC4X3, `est-bim build` writes each family's own facility tree (IfcBridge, IfcRoad, IfcFacility, with default parts) when the spec names no `project.facility`, and `project.facility: building` asks for the old IfcBuilding > IfcBuildingStorey tree by name.

**Architecture:** `bimforge/author/spatial.py` gains the `building` kind and a `facility_default(kind, *, predefined_type, parts)` decorator that records a `FacilityDefault` on a family's builder. `registry.apply_facility_default` runs in `build_from_spec` right after `pc_mod.apply`. It sets `model.ctx.facility` from the builder's default when the spec gave none and the schema is IFC4X3, fills parts for elements that still have none, and prints one note. `emit_ifc._effective_facilities` maps `building` to the building path on every schema. Each shipped family is decorated. `bridge-standard` and `culvert-wingwall` compute their parts from the elements they built.

**Tech Stack:** Python 3.11+, ifcopenshell 0.9.x, pytest, PyYAML.

**Spec:** `docs/superpowers/specs/2026-12-05-c13-facility-default-design.md`. Roadmap row C.13. Map: https://claude.ai/artifact/9c8xQU2y8cNFczWQdSPhK7

---

## Refinements (decided while planning, written into the spec)

1. **The 732SW barrier defaults to Roadside** (ROADSIDE, LATERAL), not Surface structure. Its example says Roadside.
2. **One helper, one place.** The facility and its default parts are both set in `registry.apply_facility_default`, called right after `pc_mod.apply`. Nothing between the family build and that point reads `ctx.facility`, so the order is the spec's.
3. **The tree comparison ignores the facility's own Name.** Every example names its facility, while a default takes the model's name (the family id, e.g. `bridge-standard`, as a no-name facility does today). Everything else is compared: classes, PredefinedTypes, part names and usage types, nesting, and each element's container by GlobalId.
4. **"Byte-identical" becomes "every root's GlobalId and class".** The building opt-out is compared with a no-facility build where the family default is switched off (monkeypatched).

## Repo conventions (read first)

- Run tests from the worktree root: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider <paths>`. The full suite takes about 25 to 50 minutes. Tasks run targeted files; the last task runs everything once.
- The working tree is CRLF (`git ls-files --eol` shows `w/crlf`). Edit existing files with the Edit tool, or in Python with `open(..., newline="")`, and never change a file's line endings. Git Bash heredocs eat backslashes, so never write file content through one. New files may be LF.
- Never use bare `git stash`. To set work aside, make a WIP commit.
- `C:/Python314/python.exe scripts/deorg_scan.py` must stay clean.
- Commit messages end with these two trailer lines:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828
  ```
- **Before editing `bimforge/author/families/culvert_headwall.py` (Task 5),** the controller messages a-10, who is working in that family (P.13 part 2), through the lead: `outrider.exe send lead "C.13: adding one decorator line above build() in culvert_headwall.py (facility_default road + ROADSIDE_PARTS); no other change there."` Proceed once a-10 or the lead has acknowledged.
- Merging and releasing need the user's say-so. ProjectCommand is told, through the lead, before the release that carries this.

## File map

| File | Change |
|---|---|
| `bimforge/author/spatial.py` | `building` kind, `Facility.is_building`, refusal of name/type on it; `FacilityDefault`, `facility_default` decorator, `ROADSIDE_PARTS`, `SURFACE_STRUCTURE_PARTS`; module docstring |
| `bimforge/author/emit_ifc.py` | `_effective_facilities`: `building` maps to `None` with no IFC4 note |
| `bimforge/author/families/registry.py` | `facility_default(builder)`, `apply_facility_default(...)`, the call in `build_from_spec`; module docstring |
| `bimforge/author/families/*.py` (15 families) | one `@facility_default(...)` line each; `_default_parts(model)` in `bridge_standard.py` and `culvert_wingwall.py` |
| `bimforge/author/project.py` | `from_spec` docstring lists `building` |
| `bimforge/author/spec.schema.json` | regenerated |
| `bimforge/author/tests/_facility.py` | new: shared test helpers (`without_facility`, `build_example`) |
| `bimforge/author/tests/test_facility_default.py` | new: unit and build tests |
| `bimforge/author/tests/test_example_facilities.py` | the every-example default-tree sweep and IfcRelPositions |
| `CHANGELOG.md`, `ROADMAP.md` | the "For every IFC reader" note; C.13 status |

---

### Task 1: The `building` kind and the `facility_default` decorator

**Files:**
- Modify: `bimforge/author/spatial.py` (FACILITY_KINDS, `Facility`, new code after `apply_spatial_parts`)
- Create: `bimforge/author/tests/test_facility_default.py`

- [ ] **Step 1: Write the failing tests**

Create `bimforge/author/tests/test_facility_default.py`:

```python
"""C.13: a family's facility by default, and `project.facility: building`.

A spec that names no facility, built on IFC4X3, is written as its family's
facility with the family's default parts; `facility: building` asks for the
IfcBuilding > IfcBuildingStorey tree by name; IFC4 is unchanged.
"""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from bimforge.author.spatial import (FACILITY_KINDS, Facility,
                                     facility_default)


def test_building_is_a_kind():
    assert "building" in FACILITY_KINDS
    fac = Facility.from_spec("building")
    assert fac.is_building
    assert fac.facility_class is None and fac.part_class is None
    assert not Facility.from_spec("site").is_building
    assert not Facility.from_spec("bridge").is_building


@pytest.mark.parametrize("key", ["name", "predefined_type"])
def test_building_takes_no_name_or_type(key):
    with pytest.raises(ValueError, match=key):
        Facility.from_spec({"kind": "building", key: "X"})


def test_the_decorator_records_the_default():
    rules = [{"match": ".", "part": {"name": "Roadside",
                                     "predefined_type": "ROADSIDE",
                                     "usage_type": "LATERAL"}}]

    @facility_default("road", parts=rules)
    def build(params, ctx):
        return None

    d = build.facility_default
    assert (d.kind, d.predefined_type) == ("road", None)
    (rule,) = d.rules(model=None)
    assert (rule.pattern, rule.part.name, rule.part.usage_type) == (
        ".", "Roadside", "LATERAL")
    assert build(None, None) is None              # still the builder


def test_the_parts_may_follow_the_model():
    model = SimpleNamespace(elements=[SimpleNamespace(name="A1 stem")])

    @facility_default("bridge", predefined_type="GIRDER",
                      parts=lambda m: [{"match": "^A1 ",
                                        "part": m.elements[0].name[:2]}])
    def build(params, ctx):
        return None

    d = build.facility_default
    assert (d.kind, d.predefined_type) == ("bridge", "GIRDER")
    (rule,) = d.rules(model)
    assert rule.part.name == "A1"


def test_a_default_with_no_parts_has_no_rules():
    @facility_default("facility")
    def build(params, ctx):
        return None

    assert build.facility_default.rules(model=None) == []


@pytest.mark.parametrize("kind", ["building", "tunnel"])
def test_the_decorator_refuses_a_kind(kind):
    with pytest.raises(ValueError, match=kind):
        facility_default(kind)


def test_a_bad_rule_list_is_refused_when_declared():
    with pytest.raises(ValueError, match="needs 'match' and 'part'"):
        facility_default("road", parts=[{"match": "."}])
```

- [ ] **Step 2: Run the tests to check they fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py`
Expected: an ImportError for `facility_default` (collection error).

- [ ] **Step 3: Add the kind**

In `bimforge/author/spatial.py`, add `building` to `FACILITY_KINDS` after `"site": (None, None),`:

```python
    "site": (None, None),
    # the IfcBuilding > IfcBuildingStorey tree, by name (C.13): what a spec
    # with no facility wrote before families declared their own
    "building": (None, None),
}
```

In `Facility`, extend `__post_init__` and add `is_building` after it:

```python
    def __post_init__(self):
        if self.kind not in FACILITY_KINDS:
            raise ValueError(
                f"project.facility: unknown kind {self.kind!r} "
                f"(choices: {', '.join(FACILITY_KINDS)})")
        if self.kind == "building":
            for key in ("name", "predefined_type"):
                if getattr(self, key):
                    raise ValueError(
                        f"project.facility: kind building takes no {key} (the "
                        f"building is named for the structure and has no "
                        f"type here); write facility: building")

    @property
    def is_building(self) -> bool:
        """`facility: building`: the IfcBuilding > IfcBuildingStorey tree."""
        return self.kind == "building"
```

- [ ] **Step 4: Add the decorator**

In `bimforge/author/spatial.py`, after `apply_spatial_parts` and before the `# ---- enum resolution` banner, add:

```python
# ------------------------------------------------------- family defaults
#: The parts most families default to (C.13): a structure beside a road is
#: the road's ROADSIDE; one mounted on a bridge deck, the bridge's surface
#: structure.
ROADSIDE_PARTS = [{"match": ".", "part": {"name": "Roadside",
                                          "predefined_type": "ROADSIDE",
                                          "usage_type": "LATERAL"}}]
SURFACE_STRUCTURE_PARTS = [{"match": ".", "part": {
    "name": "Surface structure", "predefined_type": "SURFACESTRUCTURE"}}]


@dataclass(frozen=True)
class FacilityDefault:
    """The facility a family is built as when the spec names none (C.13):
    its kind, the facility's predefined type, and its parts as
    `spatial_parts:` rules, or a callable `parts(model) -> rules` for parts
    that follow what the family built."""

    kind: str
    predefined_type: str | None = None
    parts: object = None

    def rules(self, model) -> list[SpatialPartRule]:
        parts = self.parts(model) if callable(self.parts) else self.parts
        return parse_rules(parts, "facility_default parts")


def facility_default(kind: str, *, predefined_type: str | None = None,
                     parts=None):
    """Declare on a family's builder the facility it is built as when a
    spec names none:

        @facility_default("bridge", predefined_type="GIRDER", parts=...)
        def build(params, ctx): ...

    `est-bim build` writes it on IFC4X3 (`registry.apply_facility_default`).
    A family that declares none keeps the building tree, so `building` is
    refused here. A rule list is checked now; a callable when it runs."""
    kind = str(kind).lower()
    if kind == "building" or kind not in FACILITY_KINDS:
        choices = ", ".join(k for k in FACILITY_KINDS if k != "building")
        raise ValueError(
            f"facility_default: kind {kind!r} is not a facility a family can "
            f"declare (choices: {choices}; a family that declares none "
            f"keeps the building tree)")
    if parts is not None and not callable(parts):
        parse_rules(parts, "facility_default parts")
    default = FacilityDefault(kind, predefined_type, parts)

    def mark(builder):
        builder.facility_default = default
        return builder
    return mark
```

- [ ] **Step 5: Run the tests to check they pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py bimforge/author/tests/test_ifc4x3_facility.py`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add bimforge/author/spatial.py bimforge/author/tests/test_facility_default.py
git commit -m "C.13: the building kind and the family facility_default decorator"
```
(with the two trailer lines)

---

### Task 2: `facility: building` writes the building tree on every schema

**Files:**
- Modify: `bimforge/author/emit_ifc.py` (`_effective_facilities`, about line 1884)
- Create: `bimforge/author/tests/_facility.py`
- Test: `bimforge/author/tests/test_facility_default.py`

- [ ] **Step 1: Write the shared test helpers**

Create `bimforge/author/tests/_facility.py`:

```python
"""Test helpers for C.13: build a shipped example with its spec text edited."""
from __future__ import annotations

import contextlib
import io
import re
from importlib.resources import files
from pathlib import Path

EXAMPLES = files("bimforge.author") / "examples"


def without_facility(text: str) -> str:
    """A spec's text with its `project.facility` line and its top-level
    `spatial_parts:` block removed: what a user's own spec looks like."""
    text = re.sub(r"(?m)^  facility: .*\n", "", text)
    return re.sub(r"(?ms)^spatial_parts:\n.*?(?=^[A-Za-z_#]|\Z)", "", text)


def as_building(text: str) -> str:
    """A spec's text with `project.facility: building`."""
    return re.sub(r"(?m)^  facility: .*$", "  facility: building", text)


def on_ifc4(text: str) -> str:
    """A spec's text with `project.schema: IFC4`."""
    return re.sub(r"(?m)^project:\n", "project:\n  schema: IFC4\n", text)


def build_example(tmp: Path, example: str, edit=None, *, family_paths=(),
                  family: str | None = None) -> tuple[Path, str]:
    """Build a shipped example in `tmp`, its spec text passed through `edit`
    (and its `family:` renamed to `family`). Returns (its IFC, the build's
    stderr); fails the test unless the build exits 0."""
    import yaml
    from bimforge.author.families.registry import build_from_spec
    tmp.mkdir(parents=True, exist_ok=True)
    for entry in EXAMPLES.iterdir():
        if entry.name.endswith(".yaml"):
            (tmp / entry.name).write_text(entry.read_text("utf-8"), "utf-8")
    path = tmp / f"{example}.spec.yaml"
    text = path.read_text("utf-8")
    if edit is not None:
        text = edit(text)
    if family is not None:
        text = re.sub(r"(?m)^family: .*$", f"family: {family}", text)
    path.write_text(text, "utf-8")
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = build_from_spec(str(path), family_paths=family_paths)
    assert rc == 0, err.getvalue()
    ifc = yaml.safe_load(text)["outputs"]["ifc"]
    return tmp / ifc, err.getvalue()
```

- [ ] **Step 2: Write the failing tests**

Append to `bimforge/author/tests/test_facility_default.py`:

```python
# ------------------------------------------------------------------ builds
from bimforge.author.tests._facility import (as_building, build_example,
                                             on_ifc4, without_facility)


def _ifc(path):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    return ifcopenshell.open(str(path))


def _roots(path) -> set:
    return {(e.GlobalId, e.is_a()) for e in _ifc(path).by_type("IfcRoot")}


def _civil(f) -> list:
    """The file's facilities that are not buildings."""
    return [x for x in f.by_type("IfcFacility") if not x.is_a("IfcBuilding")]


def test_facility_building_writes_the_old_tree(tmp_path, monkeypatch):
    from bimforge.author.families import registry
    # the tree a spec with no facility wrote before families had defaults
    monkeypatch.setattr(registry, "facility_default", lambda builder: None,
                        raising=False)
    built, _ = build_example(tmp_path / "building", "demo-box", as_building)
    plain, _ = build_example(tmp_path / "plain", "demo-box", without_facility)
    f = _ifc(built)
    assert f.by_type("IfcBuilding") and f.by_type("IfcBuildingStorey")
    assert not _civil(f)
    assert _roots(built) == _roots(plain)


def test_facility_building_on_ifc4_prints_no_note(tmp_path):
    built, err = build_example(tmp_path, "demo-box",
                               lambda t: on_ifc4(as_building(t)))
    assert _ifc(built).by_type("IfcBuildingStorey")
    assert "project.facility" not in err
```

- [ ] **Step 3: Run the tests to check they fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py -k building`
Expected: `test_facility_building_writes_the_old_tree` fails. `building` has `facility_class` None, so `_facility_tree` takes it for `site`: no IfcBuilding, elements in the IfcSite. `test_facility_building_on_ifc4_prints_no_note` fails on the "is ignored under schema IFC4" note.

- [ ] **Step 4: Map `building` to the building path**

In `bimforge/author/emit_ifc.py`, `_effective_facilities`, replace

```python
        fac = getattr(m.ctx, "facility", None)
        if fac is not None and not schema_has_facilities(schema):
```

with

```python
        fac = getattr(m.ctx, "facility", None)
        if fac is not None and fac.is_building:
            # facility: building asks for the building tree by name (C.13),
            # which is what IFC4 writes anyway: no note
            fac = None
        elif fac is not None and not schema_has_facilities(schema):
```

and update its docstring to:

```python
    """Per model, its ctx.facility if the schema can express it, else None
    (the building tree). `facility: building` is None on every schema."""
```

- [ ] **Step 5: Run the tests to check they pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py bimforge/author/tests/test_ifc4x3_facility.py bimforge/author/tests/test_nested_facility_parts.py`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add bimforge/author/emit_ifc.py bimforge/author/tests/_facility.py bimforge/author/tests/test_facility_default.py
git commit -m "C.13: facility: building writes the building tree on every schema"
```

---

### Task 3: The spec schema and the docstrings know `building`

**Files:**
- Modify: `bimforge/author/spec.schema.json` (regenerated)
- Modify: `bimforge/author/project.py:116` (the `from_spec` docstring)
- Modify: `bimforge/author/spatial.py` (module docstring)
- Test: `bimforge/author/tests/test_spec_schema.py` (existing, unchanged)

- [ ] **Step 1: Check the schema is now stale**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/spec_schema.py --check`
Expected: a non-zero exit saying `spec.schema.json` would change. The kind pattern is built from `FACILITY_KINDS`.

- [ ] **Step 2: Regenerate**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/spec_schema.py`
Then `git diff --stat bimforge/author/spec.schema.json`. Expected: only the facility kind pattern and its description change. If `git ls-files --eol` showed the file `w/crlf` before and the script wrote LF (or the reverse), restore its endings to match what it was.

- [ ] **Step 3: The docstrings**

In `bimforge/author/project.py`, in `ProjectContext.from_spec`'s docstring, replace

```
        facility ({kind: bridge|road|railway|marine|facility|site, name?,
        predefined_type?} — IFC4X3 only, see bimforge.author.spatial),
```

with

```
        facility ({kind: bridge|road|railway|marine|facility|site, name?,
        predefined_type?}, or `building` for the IfcBuilding tree — IFC4X3
        only; with none, the family's own default, see
        bimforge.author.spatial),
```

In `bimforge/author/spatial.py`'s module docstring, replace the paragraph that begins `Opt-in and IFC4X3-only.` (it ends at `the historical\nProject > Site > Building > Storey tree byte-for-byte.`) with:

```
IFC4X3-only. Under IFC4 (opt-in, see ProjectContext.schema) emit_ifc writes
the historical Project > Site > Building > Storey tree byte-for-byte, as it
does under IFC4X3 for `facility: building`. Under IFC4X3 a spec with no
facility is written as its family's (`facility_default`, C.13), and a
family that declares none, or a model built in Python with none, keeps the
building tree.
```

Keep the line `IFC4X3 a structure is written the way 4X3-aware viewers navigate it instead:` and what follows it intact, joining it to the new paragraph as the old text did ("With a facility under IFC4X3 a structure is ...").

- [ ] **Step 4: Run the checks**

Run: `PYTHONPATH=. C:/Python314/python.exe scripts/spec_schema.py --check && PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_spec_schema.py`
Expected: the check exits 0 and the tests pass.

- [ ] **Step 5: Commit**

```bash
git add bimforge/author/spec.schema.json bimforge/author/project.py bimforge/author/spatial.py
git commit -m "C.13: the spec schema and docstrings name facility: building"
```

---

### Task 4: `build_from_spec` applies a family's default

**Files:**
- Modify: `bimforge/author/families/registry.py` (new functions after `get`, about line 185; the call after `pc_mod.apply(model, pc)`, about line 590; module docstring around line 29)
- Test: `bimforge/author/tests/test_facility_default.py`

- [ ] **Step 1: Write the failing tests**

These use external families from a `--family-path` directory: the shipped ones are decorated only in Task 5. Append to `bimforge/author/tests/test_facility_default.py`:

```python
_PLAIN = '''
from bimforge.author.families import demo_box


def build(params, ctx):
    return demo_box.build(params, ctx)


FAMILIES = {"c13-plain-box": build}
'''

_ROADSIDE = '''
from bimforge.author.families import demo_box
from bimforge.author.spatial import ROADSIDE_PARTS, facility_default


@facility_default("road", parts=ROADSIDE_PARTS)
def build(params, ctx):
    return demo_box.build(params, ctx)


FAMILIES = {"c13-roadside-box": build}
'''


@pytest.fixture
def family_dir(tmp_path):
    d = tmp_path / "families"
    d.mkdir()
    (d / "c13_plain_box.py").write_text(_PLAIN, "utf-8")
    (d / "c13_roadside_box.py").write_text(_ROADSIDE, "utf-8")
    return d


def test_a_family_with_no_default_keeps_the_building_tree(tmp_path,
                                                          family_dir):
    built, err = build_example(tmp_path / "b", "demo-box", without_facility,
                               family_paths=[family_dir],
                               family="c13-plain-box")
    f = _ifc(built)
    assert f.by_type("IfcBuildingStorey") and not _civil(f)
    assert "note: no project.facility" not in err


def test_a_spec_with_no_facility_gets_the_familys(tmp_path, family_dir):
    built, err = build_example(tmp_path / "b", "demo-box", without_facility,
                               family_paths=[family_dir],
                               family="c13-roadside-box")
    f = _ifc(built)
    assert not f.by_type("IfcBuilding") and not f.by_type("IfcBuildingStorey")
    (road,) = f.by_type("IfcRoad")
    assert road.Name == "demo-box"                 # the model's name
    (part,) = f.by_type("IfcRoadPart")
    assert (part.Name, part.PredefinedType, part.UsageType) == (
        "Roadside", "ROADSIDE", "LATERAL")
    assert err.count("note: no project.facility") == 1
    assert ("family c13-roadside-box writes IfcRoad (set project.facility: "
            "building for the IfcBuilding tree)") in err


def test_a_declared_facility_is_not_replaced(tmp_path, family_dir):
    built, err = build_example(tmp_path / "b", "demo-box",
                               family_paths=[family_dir],
                               family="c13-roadside-box")
    f = _ifc(built)
    assert not f.by_type("IfcRoad")
    assert [x.is_a() for x in _civil(f)] == ["IfcFacility"]
    assert not f.by_type("IfcFacilityPart")         # no default parts
    assert "note: no project.facility" not in err


def test_ifc4_is_untouched(tmp_path, family_dir):
    built, err = build_example(tmp_path / "b", "demo-box",
                               lambda t: on_ifc4(without_facility(t)),
                               family_paths=[family_dir],
                               family="c13-roadside-box")
    assert _ifc(built).by_type("IfcBuildingStorey")
    assert "project.facility" not in err
    assert "spatial_part" not in err               # no parts were set


def test_the_default_moves_no_element_globalid(tmp_path, family_dir):
    plain, _ = build_example(tmp_path / "p", "demo-box", without_facility,
                             family_paths=[family_dir],
                             family="c13-plain-box")
    road, _ = build_example(tmp_path / "r", "demo-box", without_facility,
                            family_paths=[family_dir],
                            family="c13-roadside-box")
    ids = lambda p: {e.Name: e.GlobalId for e in _ifc(p).by_type("IfcElement")}
    assert ids(road) == ids(plain)
```

Note: `demo-box.spec.yaml` has no `spatial_parts` and its paycodes have none, so `without_facility` only drops the facility line.

- [ ] **Step 2: Run the tests to check they fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py`
Expected: `test_a_spec_with_no_facility_gets_the_familys` fails (IfcBuilding written, no IfcRoad). The others pass already, which is expected: they pin what must not change.

- [ ] **Step 3: Add the registry functions**

In `bimforge/author/families/registry.py`, after `def get(...)` (ends about line 184), add:

```python
def facility_default(builder):
    """The facility a family declares it is built as
    (`spatial.facility_default`), or None: a family that declares none keeps
    the building tree."""
    return getattr(builder, "facility_default", None)


def apply_facility_default(model, builder, family: str, log=None) -> bool:
    """C.13: a spec that names no facility, built on IFC4X3, is written as
    its family's facility, and the family's default parts go to the
    elements that no family, spec or paycodes rule placed. A declared
    facility (`building` included) and IFC4 are left alone. Prints one note
    when it applies; returns whether it did."""
    import dataclasses

    from bimforge.author.spatial import (Facility, apply_spatial_parts,
                                         schema_has_facilities)
    default = facility_default(builder)
    if (default is None or model.ctx.facility is not None
            or not schema_has_facilities(model.ctx.schema)):
        return False
    fac = Facility(default.kind, predefined_type=default.predefined_type)
    model.ctx = dataclasses.replace(model.ctx, facility=fac)
    apply_spatial_parts(model, default.rules(model))
    what = " ".join(filter(None, (fac.facility_class, fac.predefined_type)))
    (log or (lambda m: print(m, file=sys.stderr)))(
        f"note: no project.facility; family {family} writes {what} (set "
        f"project.facility: building for the IfcBuilding tree)")
    return True
```

- [ ] **Step 4: Call it in `build_from_spec`**

In `build_from_spec`, replace

```python
    pc_mod.apply(model, pc)
    gate.configure_solid_bodies(model, spec)
```

with

```python
    pc_mod.apply(model, pc)
    # C.13: the family's facility when the spec names none; its default
    # parts last, after the spec's and the paycodes' rules
    apply_facility_default(model, builder, spec["family"],
                           log=lambda m: print(m, file=sys.stderr))
    gate.configure_solid_bodies(model, spec)
```

- [ ] **Step 5: Update the module docstring**

In the registry module docstring, find the `project:` example (about line 29):

```
              facility: {kind: bridge, predefined_type: GIRDER}}  # 4X3 only)
```

Add a comment line after it, keeping the indentation of the lines around it:

```
                  # none: the family's own (C.13); building: IfcBuilding tree
```

Read lines 20 to 40 first and fit the comment to the block's layout.

- [ ] **Step 6: Run the tests to check they pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py bimforge/author/tests/test_registry.py`
Expected: all pass.

- [ ] **Step 7: Commit**

```bash
git add bimforge/author/families/registry.py bimforge/author/tests/test_facility_default.py
git commit -m "C.13: est-bim build writes the family's facility when the spec names none"
```

---

### Task 5: The shipped families declare their defaults (fixed parts)

**Files:**
- Modify: one decorator line above `def build` in each of: `approach_slab.py`, `box_culvert.py`, `concrete_barrier_732sw.py`, `concrete_barrier_842.py`, `culvert_headwall.py` (**message a-10 first**, see conventions), `demo_box.py`, `headwall_926.py`, `pipe_headwall.py`, `pipe_supports.py`, `road_corridor.py`, `spillway.py`, `standard_plan.py`, `tubular_handrail.py`, all in `bimforge/author/families/`
- Test: `bimforge/author/tests/test_facility_default.py`

- [ ] **Step 1: Write the failing test**

Append to `bimforge/author/tests/test_facility_default.py`:

```python
#: family -> (default kind, facility predefined type, its parts' names)
DEFAULTS = {
    "approach-slab": ("bridge", None, ["Abutment 1"]),
    "box-culvert": ("bridge", "CULVERT", []),
    "tubular-handrail": ("bridge", None, ["Surface structure"]),
    "concrete-barrier-842": ("bridge", None, ["Surface structure"]),
    "concrete-barrier-732sw": ("road", None, ["Roadside"]),
    "standard-plan": ("road", None, ["Roadside"]),
    "culvert-headwall": ("road", None, ["Roadside"]),
    "pipe-headwall": ("road", None, ["Roadside"]),
    "headwall-926": ("road", None, ["Roadside"]),
    "road-corridor": ("road", None, []),
    "demo-box": ("facility", None, []),
    "pipe-supports": ("facility", None, []),
    "spillway": ("facility", None, []),
}


@pytest.mark.parametrize("family", sorted(DEFAULTS))
def test_the_shipped_family_declares_its_default(family):
    from bimforge.author.families import registry
    d = registry.facility_default(registry._shipped()[family])
    kind, pdt, parts = DEFAULTS[family]
    assert d is not None, family
    assert (d.kind, d.predefined_type) == (kind, pdt)
    assert [r.part.name for r in d.rules(model=None)] == parts
```

- [ ] **Step 2: Run it to check it fails**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py -k shipped`
Expected: 13 failures, `d is not None`.

- [ ] **Step 3: Decorate the families**

In each file, add the import beside the module's other `bimforge.author` imports and the decorator directly above `def build(`:

| File | Import | Decorator |
|---|---|---|
| `approach_slab.py` | `from bimforge.author.spatial import facility_default` | `@facility_default("bridge", parts=[{"match": ".", "part": {"name": "Abutment 1", "predefined_type": "ABUTMENT"}}])` (wrap at 79 columns) |
| `box_culvert.py` | `from bimforge.author.spatial import facility_default` | `@facility_default("bridge", predefined_type="CULVERT")` |
| `tubular_handrail.py`, `concrete_barrier_842.py` | `from bimforge.author.spatial import SURFACE_STRUCTURE_PARTS, facility_default` | `@facility_default("bridge", parts=SURFACE_STRUCTURE_PARTS)` |
| `concrete_barrier_732sw.py`, `standard_plan.py`, `culvert_headwall.py`, `pipe_headwall.py`, `headwall_926.py` | `from bimforge.author.spatial import ROADSIDE_PARTS, facility_default` | `@facility_default("road", parts=ROADSIDE_PARTS)` |
| `road_corridor.py` | `from bimforge.author.spatial import facility_default` | `@facility_default("road")` |
| `demo_box.py`, `pipe_supports.py`, `spillway.py` | `from bimforge.author.spatial import facility_default` | `@facility_default("facility")` |

For example, `box_culvert.py` ends up with:

```python
@facility_default("bridge", predefined_type="CULVERT")
def build(params: dict, ctx) -> StructureModel:
```

If a module already imports from `bimforge.author.spatial` (the road corridor does, for `SpatialPart` or `parse_part`), add the names to that import rather than a second line. `road_corridor.py` sets `build.takes_terrain = True` after the function. The decorator returns the same function object, so that line still works.

- [ ] **Step 4: Run the test and the family tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py bimforge/author/tests/test_registry.py bimforge/author/tests/test_example_facilities.py`
Expected: all pass. The examples declare their facility, so their trees do not change.

- [ ] **Step 5: Commit**

```bash
git add bimforge/author/families bimforge/author/tests/test_facility_default.py
git commit -m "C.13: every fixed-part family declares its default facility"
```

---

### Task 6: The bridge and the culvert wingwall compute their parts

**Files:**
- Modify: `bimforge/author/families/bridge_standard.py` (new `_default_parts`, decorator on `build` at line 253)
- Modify: `bimforge/author/families/culvert_wingwall.py` (new `_default_parts`, decorator on `build` at line 139)
- Test: `bimforge/author/tests/test_facility_default.py`

Element names, from building the two examples: the bridge's supports are tagged `A<i>` (abutment) and `B<i>` (bent) by `bridge_standard.py:294` (`tag = f"{'A' if kind == 'abutment' else 'B'}{j}"`), so its names are `A1 abutment stem`, `B2 column 1`, `B2 diaphragm cell 1`, `span 1 superstructure`. Every wingwall element is `<tag> wingwall ...` (`WW1 wingwall stem`, `WWE wingwall footing`).

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/author/tests/test_facility_default.py`:

```python
def _named(*names):
    return SimpleNamespace(elements=[SimpleNamespace(name=n) for n in names])


def _parts_of(family, model) -> dict:
    """{element name: its part} under the family's default rules."""
    from bimforge.author.families import registry
    rules = registry.facility_default(registry._shipped()[family]).rules(model)
    out = {}
    for el in model.elements:
        rule = next((r for r in rules if r.matches(el.name, "")), None)
        out[el.name] = rule.part if rule else None
    return out


def test_the_bridge_default_parts_follow_its_supports():
    parts = _parts_of("bridge-standard", _named(
        "span 1 superstructure", "A1 abutment stem", "B2 column 1",
        "B2 diaphragm cell 1", "B3 bent cap", "A4 abutment backwall"))
    assert parts["span 1 superstructure"].name == "Superstructure"
    assert parts["span 1 superstructure"].predefined_type == "SUPERSTRUCTURE"
    assert parts["B2 diaphragm cell 1"].name == "Superstructure"
    for el, name, pdt in [("A1 abutment stem", "Abutment 1", "ABUTMENT"),
                          ("B2 column 1", "Bent 2", "PIER"),
                          ("B3 bent cap", "Bent 3", "PIER"),
                          ("A4 abutment backwall", "Abutment 4", "ABUTMENT")]:
        part = parts[el]
        assert (part.name, part.predefined_type) == (name, pdt), el
        assert (part.parent.name, part.parent.predefined_type) == (
            "Substructure", "SUBSTRUCTURE")


def test_each_wingwall_gets_its_own_default_part():
    parts = _parts_of("culvert-wingwall", _named(
        "WW1 wingwall stem", "WWE wingwall footing",
        "WWE wingwall reinforcing L 12", "WWW wingwall toe cutoff"))
    assert {n: p.name for n, p in parts.items()} == {
        "WW1 wingwall stem": "Wingwall WW1",
        "WWE wingwall footing": "Wingwall WWE",
        "WWE wingwall reinforcing L 12": "Wingwall WWE",
        "WWW wingwall toe cutoff": "Wingwall WWW"}
    assert {p.predefined_type for p in parts.values()} == {"ABUTMENT"}


def test_every_shipped_family_declares_a_default():
    from bimforge.author.families import registry
    computed = {"bridge-standard": ("bridge", "GIRDER"),
                "culvert-wingwall": ("bridge", "CULVERT")}
    shipped = registry._shipped()
    assert sorted(shipped) == sorted(set(DEFAULTS) | set(computed))
    for family, want in computed.items():
        d = registry.facility_default(shipped[family])
        assert (d.kind, d.predefined_type) == want
        assert callable(d.parts)
```

- [ ] **Step 2: Run them to check they fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py -k "bridge or wingwall or every_shipped"`
Expected: failures with an `AttributeError` on `None.rules` or `None.kind`.

- [ ] **Step 3: The bridge's parts**

In `bimforge/author/families/bridge_standard.py`, import `re` if the module does not already, and `from bimforge.author.spatial import facility_default`. Above `def build(` add:

```python
def _default_parts(model) -> list[dict]:
    """The bridge's parts from what it built (C.13): spans and diaphragms in
    the Superstructure; each support's members, by their tag (`A1 `, `B2 `),
    in its Abutment i or Bent i under the Substructure. As the example's
    own spatial_parts read."""
    sub = {"name": "Substructure", "predefined_type": "SUBSTRUCTURE"}
    rules = [{"match": "superstructure|diaphragm",
              "part": {"name": "Superstructure",
                       "predefined_type": "SUPERSTRUCTURE"}}]
    tags = []
    for el in model.elements:
        m = re.match(r"([AB])(\d+) ", el.name)
        if m and m.group(0) not in tags:
            tags.append(m.group(0))
    for tag in tags:
        n = tag[1:].strip()
        name, pdt = ((f"Abutment {n}", "ABUTMENT") if tag[0] == "A"
                     else (f"Bent {n}", "PIER"))
        rules.append({"match": f"^{tag}",
                      "part": {"name": name, "predefined_type": pdt,
                               "parent": sub}})
    return rules


@facility_default("bridge", predefined_type="GIRDER", parts=_default_parts)
def build(params: dict, ctx) -> "StructureModel":
```

`tag` keeps its trailing space (`"A1 "`), so the rule `^A1 ` does not match `A10 ...`.

- [ ] **Step 4: The wingwall's parts**

In `bimforge/author/families/culvert_wingwall.py`, import `re` if needed and `from bimforge.author.spatial import facility_default`. Above `def build(` add:

```python
def _default_parts(model) -> list[dict]:
    """One part per wingwall the family built (C.13), `Wingwall <tag>`
    (ABUTMENT), from its members' `<tag> wingwall ...` names. As the
    example's own spatial_parts read."""
    tags = []
    for el in model.elements:
        m = re.match(r"(\S+) wingwall\b", el.name)
        if m and m.group(1) not in tags:
            tags.append(m.group(1))
    return [{"match": f"^{re.escape(tag)} ",
             "part": {"name": f"Wingwall {tag}", "predefined_type": "ABUTMENT"}}
            for tag in tags]


@facility_default("bridge", predefined_type="CULVERT", parts=_default_parts)
def build(params: dict, ctx) -> StructureModel:
```

- [ ] **Step 5: Run the tests to check they pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py bimforge/author/tests/test_bridge_standard.py bimforge/author/tests/test_culvert_wingwall.py`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add bimforge/author/families/bridge_standard.py bimforge/author/families/culvert_wingwall.py bimforge/author/tests/test_facility_default.py
git commit -m "C.13: the bridge and culvert wingwall defaults follow what they built"
```

---

### Task 7: Every example's default tree is the tree it declares

**Files:**
- Modify: `bimforge/author/tests/test_example_facilities.py`

- [ ] **Step 1: Write the tests**

Append to `bimforge/author/tests/test_example_facilities.py`:

```python
@pytest.fixture(scope="module")
def built_default(tmp_path_factory) -> dict:
    """The examples again, their project.facility and spatial_parts removed:
    what each family writes for a spec that names no facility (C.13)."""
    from bimforge.author.tests._facility import build_example, without_facility
    tmp = tmp_path_factory.mktemp("defaults")
    out = {}
    for name in BUILT:
        def edit(text):
            text = without_facility(text)
            spec = yaml.safe_load(text)
            assert "facility" not in spec["project"], name
            assert "spatial_parts" not in spec, name
            return text
        ifc, err = build_example(tmp / name, name, edit)
        assert "note: no project.facility" in err, name
        out[name] = ifcopenshell.open(str(ifc))
    return out


def _path(ent) -> tuple:
    """An entity's place in the spatial tree under the IfcSite, outermost
    first: each facility by class and type (not name, which the example
    sets and a default takes from the model), each part by class, name,
    type and usage."""
    out = []
    while ent is not None and not ent.is_a("IfcSite"):
        if ent.is_a("IfcFacilityPart"):
            out.append((ent.is_a(), ent.Name, ent.PredefinedType,
                        ent.UsageType))
        else:
            out.append((ent.is_a(), getattr(ent, "PredefinedType", None)))
        ent = ent.Decomposes[0].RelatingObject if ent.Decomposes else None
    return tuple(reversed(out))


def _tree(f) -> dict:
    """{element GlobalId: its container's path} and the set of part paths."""
    import ifcopenshell.util.element as E
    tree = {el.GlobalId: _path(E.get_container(el))
            for el in f.by_type("IfcElement")
            if E.get_container(el) is not None}
    tree["parts"] = {_path(p) for p in f.by_type("IfcFacilityPart")}
    return tree


@pytest.mark.parametrize("example", BUILT)
def test_the_family_default_is_the_examples_tree(built, built_default,
                                                 example):
    assert _tree(built_default[example]) == _tree(built[example])


def test_the_default_bridge_is_positioned_on_its_alignment(built,
                                                           built_default):
    for f in (built["bridge-standard"], built_default["bridge-standard"]):
        (bridge,) = f.by_type("IfcBridge")
        on = {p.id() for rel in f.by_type("IfcRelPositions")
              for p in rel.RelatedProducts}
        assert bridge.id() in on
```

- [ ] **Step 2: Run them**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_example_facilities.py`
Expected: all pass. If an example's tree differs, the assertion diff names the element GlobalIds whose container path moved. Fix the family's default in Tasks 5 or 6, not the test, unless the example's own rules are what is odd. Then tell the controller: a default that differs from its example is a spec question.

If `test_the_default_bridge_is_positioned_on_its_alignment` fails on `built` (the declared example), the facility is not in IfcRelPositions today. That is a spec premise, so stop and report it; don't change `linear_ref.py`.

- [ ] **Step 3: Commit**

```bash
git add bimforge/author/tests/test_example_facilities.py
git commit -m "C.13: each example built with no facility writes the tree it declares"
```

---

### Task 8: Precedence

**Files:**
- Test: `bimforge/author/tests/test_facility_default.py`

`tubular-handrail` defaults to one part, `Surface structure`, for every element. Its elements include mortar pieces (its paycodes match `(?i)mortar`), which these tests move into a part of their own.

- [ ] **Step 1: Write the tests**

Append to `bimforge/author/tests/test_facility_default.py`:

```python
_MORTAR = ('  - {match: "(?i)mortar", part: {name: Mortar, '
           'predefined_type: USERDEFINED}}\n')


def _homes(path) -> dict:
    import ifcopenshell.util.element as E
    return {el.Name: E.get_container(el).Name
            for el in _ifc(path).by_type("IfcElement")
            if E.get_container(el) is not None}


def _check_mortar_split(homes):
    mortar = {n for n in homes if "mortar" in n.lower()}
    assert mortar, "the handrail example has mortar elements"
    assert {homes[n] for n in mortar} == {"Mortar"}
    assert {h for n, h in homes.items() if n not in mortar} == {
        "Surface structure"}


def test_a_spec_rule_beats_the_default(tmp_path):
    ifc, _ = build_example(
        tmp_path, "tubular-handrail",
        lambda t: without_facility(t) + "spatial_parts:\n" + _MORTAR)
    _check_mortar_split(_homes(ifc))


def test_a_paycodes_rule_beats_the_default(tmp_path):
    def edit(text):
        pc = tmp_path / "tubular-handrail.paycodes.yaml"
        pc.write_text(pc.read_text("utf-8") + "\nspatial_parts:\n" + _MORTAR,
                      "utf-8")
        return without_facility(text)
    ifc, _ = build_example(tmp_path, "tubular-handrail", edit)
    _check_mortar_split(_homes(ifc))


def test_a_declared_facility_gets_no_default_parts(tmp_path):
    def edit(text):
        text = without_facility(text)
        return re.sub(r"(?m)^project:\n", "project:\n  facility: bridge\n",
                      text)
    ifc, err = build_example(tmp_path, "tubular-handrail", edit)
    f = _ifc(ifc)
    assert f.by_type("IfcBridge") and not f.by_type("IfcFacilityPart")
    assert "note: no project.facility" not in err
```

`build_example` copies the examples into `tmp_path` before calling `edit`, so the paycodes file the second test appends to is the copy.

- [ ] **Step 2: Run them**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider bimforge/author/tests/test_facility_default.py`
Expected: all pass. They pin behaviour Task 4 already built. If one fails, the precedence in `build_from_spec` is wrong. Fix the code, not the test.

- [ ] **Step 3: Commit**

```bash
git add bimforge/author/tests/test_facility_default.py
git commit -m "C.13: the spec's and the paycodes' parts win over the family default"
```

---

### Task 9: CHANGELOG, ROADMAP, and the whole suite

**Files:**
- Modify: `CHANGELOG.md` (under `## Unreleased`)
- Modify: `ROADMAP.md` (row C.13, line 104)

- [ ] **Step 1: CHANGELOG**

In `CHANGELOG.md`, under `## Unreleased`, after the existing `**For every IFC reader: ... (C.16).**` paragraph, add:

```markdown
**For every IFC reader: a spec with no `project.facility` is now written in
its family's IFC4X3 facility tree (C.13).** On IFC4X3, `est-bim build`
used to write a spec that names no facility as IfcSite > IfcBuilding >
IfcBuildingStorey, even for a bridge. Each family now declares the facility
it is built as, and its parts: the bridge an IfcBridge GIRDER
(Superstructure; Substructure > each abutment and bent), the culverts an
IfcBridge CULVERT, the walls, headwalls and 732SW barrier an IfcRoad with a
Roadside part, the deck-mounted barrier and the handrail an IfcBridge's
Surface structure, the approach slab an IfcBridge's Abutment 1, the road
corridor an IfcRoad, and the demo box, spillway and pipe supports an
IfcFacility. The build prints a one-line note when it does this. In such a
file the IfcBuilding and IfcBuildingStorey are gone, the facility and its
parts are new, and the relationships and other roots after them in the
file may take new GlobalIds; **no element's GlobalId changes**. To keep the
old tree, write `project.facility: building` (new). A spec that declares
its facility (every shipped example does), an IFC4 build, a family from
outside the package that declares no default, and a model built in Python
are unchanged. A family declares its default with
`bimforge.author.spatial.facility_default`.
```

- [ ] **Step 2: ROADMAP**

In `ROADMAP.md` row C.13, replace the last cell `Examples done in #130 (0.1.133); the family default next` with `Examples done in #130 (0.1.133); the family default and facility: building in #<PR>`. Fill in `<PR>` when the PR is opened (Step 5).

- [ ] **Step 3: Checks**

Run:
```
PYTHONPATH=. C:/Python314/python.exe scripts/spec_schema.py --check
C:/Python314/python.exe scripts/deorg_scan.py
```
Expected: both exit 0.

- [ ] **Step 4: The whole suite**

Run (in the background, about 25 to 50 minutes): `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider`
Expected: all pass, including `test_example_globalids.py` and `test_ifc4_golden.py` unchanged (the examples declare their facility; IFC4 is untouched). If either moves, stop and report: the spec says neither should.

- [ ] **Step 5: Commit, push, PR**

```bash
git add CHANGELOG.md ROADMAP.md docs/superpowers/specs/2026-12-05-c13-facility-default-design.md docs/superpowers/plans/2026-12-05-c13-facility-default.md
git commit -m "C.13: CHANGELOG and ROADMAP for the facility tree by default"
git push -u origin feat/c13-facility-default
gh pr create --title "C.13: the IFC4X3 facility tree by default" --body-file <body>
```

The PR body covers: what changes for a no-facility spec; `facility: building`; the defaults table; that examples, IFC4 and element GlobalIds don't move; and the test list. It ends with the attribution lines. Put the PR number into the ROADMAP row, then commit and push. **Do not merge.** Merging needs the user's word, and the lead tells ProjectCommand before the release.
