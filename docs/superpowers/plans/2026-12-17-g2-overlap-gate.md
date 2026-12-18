# G.2 Overlap Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Report two materials standing in the same place at the same time, judging each pair first by what the IFC declares and only then by material roles, in the build gate and in `est-bim validate`.

**Architecture:** One module, `bimforge/bim/overlap.py`, reads a written IFC: its bodies (the IfcOpenShell geometry iterator, made manifold3d solids), its declared relationships (`IfcRelVoidsElement`, `IfcRelAggregates`, `IfcRelInterferesElements`, `IfcRelConnectsWithRealizingElements`, `Pset_*Common.Status`) and its schedule spans (`schedule_state.element_spans`). Pure functions judge each pair. The build gate calls it on the IFC it has just written, swapping in BIMForge's own mesh for the exact sweeps the iterator cannot close, under a warn/error/off mode. `validate` calls it as an advisory section.

**Tech Stack:** Python 3.14, ifcopenshell 0.9, manifold3d 4.0 (the `terrain` extra), pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-g2-overlap-gate-design.md`

## Ground rules for every task

- Worktree: `C:\Users\brand\PycharmProjects\BIMForge\.claude\worktrees\g2-overlap`, branch `feat/g2-overlap-gate`.
- Files are CRLF. Create and edit them with Python (`open(p, "w", encoding="utf-8", newline="")`, writing `\r\n`), or with the Edit tool on a file that is already CRLF. Never `sed -i`.
- Run tests with: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore <path>`
- Every test is hand-derived. After a test passes, mutation-check it: break the line of code it guards, see it fail, revert. Record the mutation in the commit message body.
- No pip installs.
- Commits end with:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01XRnqNpZ8PeQZGZuTUz1828
  ```

## File structure

| File | Responsibility |
|---|---|
| `bimforge/bim/overlap.py` (create) | Roles, the declared-first judgement, the pair search, the IFC reader, the finding text |
| `bimforge/bim/tests/test_overlap.py` (create) | Pure-function tests and IFC-reader tests |
| `bimforge/author/model.py` (modify) | `StructureModel.overlap_gate`, `StructureModel.overlap_allow` |
| `bimforge/author/gate.py` (modify) | `configure_overlaps`, `_model_solid`, `_ifc_overlap_check`, the call in `run_post` |
| `bimforge/author/families/registry.py` (modify) | call `configure_overlaps`; the spec comment |
| `bimforge/author/spec_schema.py`, `bimforge/author/spec.schema.json` (modify) | the two new `gate:` keys |
| `bimforge/author/tests/test_overlap_gate.py` (create) | Gate tests |
| `bimforge/bim/validate.py` (modify) | the advisory `overlap` section |
| `bimforge/bim/tests/test_validate.py` (modify) | the section's tests |
| `bimforge/bim/tests/test_overlap_examples.py` (create) | What each shipped example reports |
| three catalog example specs (modify) | `gate.overlaps_allow` |
| `README.md`, `CHANGELOG.md`, `ROADMAP.md`, the design doc (modify) | Docs |

---

### Task 0: Bring the design doc in line with the plan

The spec says the gate "reads no IFC". The plan has the gate read the IFC it has just written (one reader shared with `validate`), with BIMForge's own mesh standing in for an exact sweep (an IfcSectionedSolidHorizontal, which ifcopenshell 0.9 does not close: IfcOpenShell#9820).

**Files:** Modify `docs/superpowers/specs/2026-12-17-g2-overlap-gate-design.md`

- [ ] **Step 1: Replace the gate paragraphs**

Run this Python (it asserts each old text is present once):

```python
p = "docs/superpowers/specs/2026-12-17-g2-overlap-gate-design.md"
t = open(p, encoding="utf-8", newline="").read().replace("\r\n", "\n")
old1 = t[t.index("The gate fills `Declared` from the model's own"):t.index("Mode, like `solid_body_gate`:")]
new1 = ("The gate runs the same reader as `validate` on the IFC it has just written, so the two judge a pair the same way. "
        "The written file's `IfcRelVoidsElement` and `IfcRelAggregates` are the model's `Element.voids`, `Element.part_of` and `StructureModel.assemblies`, "
        "and once the writer emits interferences, realizing elements and `Status` (see below) the gate reads them with no change.\n\n"
        "Bodies come from the IfcOpenShell geometry iterator, in world coordinates, made manifold3d solids shape by shape. "
        "An exact alignment sweep (`IfcSectionedSolidHorizontal`, the corridor's courses) is drawn open by ifcopenshell 0.9 (IfcOpenShell#9820), "
        "so the gate uses BIMForge's own closed mesh of that element instead (`body_dicts`, `lifts.solid_of`, placed by bearing and position). "
        "An element whose body still cannot be made a closed solid is reported once as not measured, never skipped silently.\n\n")
assert t.count(old1) == 1
t = t.replace(old1, new1)
old2 = 'overlap: "Pier 2 cap" and "Superstructure" (both concrete) share 47.7 cf (1.77 cy), 3.1% of "Pier 2 cap"'
new2 = 'overlap: "Pier 2 cap" (concrete) and "Superstructure" (concrete) share 47.70 cf (1.767 cy), 3.1% of "Pier 2 cap"'
assert t.count(old2) == 1
t = t.replace(old2, new2)
open(p, "w", encoding="utf-8", newline="").write(t.replace("\n", "\r\n"))
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/specs/2026-12-17-g2-overlap-gate-design.md
git commit -m "G.2 design: the gate reads the IFC it wrote, one reader with validate"
```

---

### Task 1: Roles, the role rule, and shared days

**Files:**
- Create: `bimforge/bim/overlap.py`
- Create: `bimforge/bim/tests/test_overlap.py`

- [ ] **Step 1: Write the failing tests**

`bimforge/bim/tests/test_overlap.py`:

```python
"""Two materials in one place (G.2): the rule, the pair search and the IFC
reader. Every volume here is worked by hand from box corners."""
from __future__ import annotations

import pytest

from bimforge.bim import overlap as ov
from bimforge.bim.schedule_state import Span


@pytest.mark.parametrize("cls, category, surface, want", [
    ("IfcEarthworksCut", "earth", False, "void"),
    ("IfcOpeningElement", None, False, "void"),
    ("IfcVoidingFeature", None, False, "void"),
    ("IfcGeographicElement", "earth", True, "void"),      # TERRAIN
    ("IfcWall", "concrete", True, "void"),                # any surface body
    ("IfcReinforcingBar", "steel", False, "bar"),
    ("IfcReinforcingMesh", "steel", False, "bar"),
    ("IfcTendon", "steel", False, "bar"),
    ("IfcMechanicalFastener", "steel", False, "fastener"),
    ("IfcFastener", "steel", False, "fastener"),
    ("IfcDiscreteAccessory", "steel", False, "fastener"),
    ("IfcFooting", "concrete", False, "host"),
    ("IfcPlate", "steel", False, "steel"),
    ("IfcMember", "aluminium", False, "steel"),
    ("IfcEarthworksFill", "earth", False, "solid"),
    ("IfcCourse", "stone", False, "solid"),
    ("IfcBuildingElementProxy", None, False, "solid"),    # no material named
])
def test_role(cls, category, surface, want):
    assert ov.role(cls, category, surface) == want


# the rule written out by hand: host holds bar/fastener/steel; a fastener
# sits in bar/fastener/steel; every other pair of material is a finding
ALLOWED = {frozenset(p) for p in (
    ("host", "bar"), ("host", "fastener"), ("host", "steel"),
    ("fastener", "bar"), ("fastener",), ("fastener", "steel"))}
MATERIAL = ("host", "bar", "fastener", "steel", "solid")


@pytest.mark.parametrize("a", MATERIAL)
@pytest.mark.parametrize("b", MATERIAL)
def test_allowed_by_role(a, b):
    assert ov.allowed_by_role(a, b) == (frozenset((a, b)) in ALLOWED)


@pytest.mark.parametrize("a, b, want", [
    (None, None, True),                                   # both stand throughout
    (Span("2027-01-10", None, ()), None, True),           # one never goes
    (Span(None, "2027-01-10", ()), Span("2027-01-10", None, ()), False),
    (Span(None, "2027-01-10", ()), Span("2027-01-09", None, ()), True),
    (Span("2027-01-01", "2027-01-05", ()), Span("2027-01-05", "2027-01-09", ()), False),
    (Span("2027-01-01", "2027-01-06", ()), Span("2027-01-05", "2027-01-09", ()), True),
])
def test_share_a_day(a, b, want):
    assert ov.share_a_day(a, b) is want
    assert ov.share_a_day(b, a) is want
```

- [ ] **Step 2: Run to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap.py`
Expected: FAIL, `ImportError: cannot import name 'overlap'`.

- [ ] **Step 3: Write the module's first part**

`bimforge/bim/overlap.py`:

```python
"""Two materials in one place (roadmap G.2).

Two elements may not stand in the same space at the same time unless one is
embedded in the other. A pair is judged in order, the first step that
decides it winning:

1. what the file declares, the IFC way: a voiding element
   (IfcRelVoidsElement) removes material; an element never meets its own
   parts or whole (IfcRelAggregates); IfcRelInterferesElements says an
   overlap is meant; a realizing element (IfcRelConnectsWithRealizingElements)
   may overlap each element of its connection; a schedule that moves both
   elements allows a pair that never stands on one day, and with no such
   schedule `Status` (Pset_*Common) lets a DEMOLISH element overlap a NEW or
   TEMPORARY one;
2. else roles: steel, bars and fasteners may sit in concrete or grout, and a
   fastener in a bar, a fastener or steel; every other pair is a finding.

An overlap counts above MIN_CF and MIN_SHARE of the smaller body, so bodies
that only touch report nothing. manifold3d (the `terrain` extra) measures.

Examples:
    from bimforge.bim.overlap import describe, ifc_overlaps
    found, unmeasured = ifc_overlaps("model.ifc")
    print("\\n".join(describe(o) for o in found))
"""
from __future__ import annotations

from bimforge.bim.schedule_state import Span

#: classes that remove material or are not material
VOID_CLASSES = frozenset(("IfcEarthworksCut", "IfcOpeningElement",
                          "IfcVoidingFeature"))
BAR_CLASSES = frozenset(("IfcReinforcingBar", "IfcReinforcingMesh",
                         "IfcTendon"))
FASTENER_CLASSES = frozenset(("IfcMechanicalFastener", "IfcFastener",
                              "IfcDiscreteAccessory"))
#: what each role may hold, both ways round
_EMBEDS = {"host": frozenset(("bar", "fastener", "steel")),
           "fastener": frozenset(("bar", "fastener", "steel"))}
#: the common volume (cf) and share of the smaller body an overlap must pass
MIN_CF = 0.001
MIN_SHARE = 0.001
#: Status values a DEMOLISH element may overlap when no schedule decides
_REPLACES = frozenset(("NEW", "TEMPORARY"))


def role(ifc_class: str, category: str | None, surface: bool) -> str:
    """void, bar, fastener, host, steel or solid (the spec's role table):
    the IFC class first, then the IfcMaterial.Category."""
    if surface or ifc_class in VOID_CLASSES:
        return "void"
    if ifc_class in BAR_CLASSES:
        return "bar"
    if ifc_class in FASTENER_CLASSES:
        return "fastener"
    if category == "concrete":
        return "host"
    if category in ("steel", "aluminium"):
        return "steel"
    return "solid"


def allowed_by_role(a: str, b: str) -> bool:
    """Whether roles `a` and `b` may share space (neither is void)."""
    return b in _EMBEDS.get(a, ()) or a in _EMBEDS.get(b, ())


def share_a_day(a: Span | None, b: Span | None) -> bool:
    """Whether two life spans stand on a common day. A span stands from
    its appear day up to, not including, its vanish day; None is a span
    that stands throughout, as is a missing end."""
    lo = max((s.appear for s in (a, b) if s and s.appear), default=None)
    hi = min((s.vanish for s in (a, b) if s and s.vanish), default=None)
    return lo is None or hi is None or lo < hi
```

- [ ] **Step 4: Run to see them pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap.py`
Expected: all pass.

- [ ] **Step 5: Mutation-check**

One at a time, run the tests and see a failure, then revert:
- in `role`, swap the `bar` and `fastener` checks' return values;
- in `_EMBEDS`, drop `"steel"` from `"fastener"`;
- in `share_a_day`, change `lo < hi` to `lo <= hi`.

- [ ] **Step 6: Commit**

```bash
git add bimforge/bim/overlap.py bimforge/bim/tests/test_overlap.py
git commit -m "G.2: overlap roles, the role rule and shared days"
```

---

### Task 2: The declared-first judgement

**Files:**
- Modify: `bimforge/bim/overlap.py`
- Modify: `bimforge/bim/tests/test_overlap.py`

- [ ] **Step 1: Write the failing tests**

Append to `test_overlap.py`:

```python
def _d(**kw):
    return ov.Declared(**kw)


def test_declared_voiding_is_never_a_pair():
    d = _d(voiding={"cut"})
    assert ov.judge("cut", "host", "wall", "host", d, {}) == "void"


def test_parts_never_meet_their_whole():
    d = _d(parent={"bar 1": "cage", "cage": "pier"})
    assert ov.judge("bar 1", "bar", "pier", "host", d, {}) == "aggregate"
    assert ov.judge("pier", "host", "bar 1", "bar", d, {}) == "aggregate"
    # siblings are not exempt: two bars of one cage are judged
    d2 = _d(parent={"bar 1": "cage", "bar 2": "cage"})
    assert ov.judge("bar 1", "bar", "bar 2", "bar", d2, {}) is None


def test_declared_interference_allows_concrete_in_concrete():
    d = _d(interfering={frozenset(("a", "b"))})
    assert ov.judge("a", "host", "b", "host", d, {}) == "interference"


def test_a_realizing_bolt_may_overlap_what_it_connects_but_they_may_not():
    d = _d(realizing={frozenset(("bolt", "p1")), frozenset(("bolt", "p2"))})
    assert ov.judge("bolt", "fastener", "p1", "steel", d, {}) == "realizes"
    assert ov.judge("p1", "steel", "p2", "steel", d, {}) is None


def test_demolish_against_new_with_no_schedule():
    d = _d(status={"old": "DEMOLISH", "new": "NEW", "kept": "EXISTING",
                   "shore": "TEMPORARY"})
    assert ov.judge("old", "host", "new", "host", d, {}) == "status"
    assert ov.judge("new", "host", "old", "host", d, {}) == "status"
    assert ov.judge("old", "host", "shore", "steel", d, {}) == "status"
    assert ov.judge("kept", "host", "new", "host", d, {}) is None


def test_a_schedule_that_moves_both_governs_status():
    d = _d(status={"old": "DEMOLISH", "new": "NEW"})
    apart = {"old": Span(None, "2027-03-01", ()),
             "new": Span("2027-03-01", None, ())}
    assert ov.judge("old", "host", "new", "host", d, apart) == "schedule"
    both_up = {"old": Span(None, "2027-03-02", ()),
               "new": Span("2027-03-01", None, ())}
    assert ov.judge("old", "host", "new", "host", d, both_up) is None
    # one element moved: the schedule cannot part them, Status decides
    one = {"new": Span("2027-03-01", None, ())}
    assert ov.judge("old", "host", "new", "host", d, one) == "status"


def test_roles_decide_what_nothing_declares():
    d = _d()
    assert ov.judge("bar", "bar", "wall", "host", d, {}) == "role"
    assert ov.judge("bar 1", "bar", "bar 2", "bar", d, {}) is None
```

- [ ] **Step 2: Run to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap.py`
Expected: FAIL, `AttributeError: module 'bimforge.bim.overlap' has no attribute 'Declared'`.

- [ ] **Step 3: Add `Declared` and `judge`**

Add `from dataclasses import dataclass, field` under `from __future__ import annotations`, and append:

```python
@dataclass
class Declared:
    """What a file declares about which elements may share space, keyed by
    element id (a GlobalId)."""
    voiding: set = field(default_factory=set)
    #: element -> the whole it is a part of (IfcRelAggregates)
    parent: dict = field(default_factory=dict)
    #: frozenset pairs (IfcRelInterferesElements)
    interfering: set = field(default_factory=set)
    #: frozenset (realizing element, connected element) pairs
    realizing: set = field(default_factory=set)
    #: element -> Pset_*Common.Status, upper case
    status: dict = field(default_factory=dict)

    def wholes(self, x) -> set:
        """Every whole `x` is a part of, nearest first."""
        out, seen = [], {x}
        while (x := self.parent.get(x)) is not None and x not in seen:
            out.append(x)
            seen.add(x)
        return set(out)


def judge(a, role_a: str, b, role_b: str, declared: Declared,
          spans: dict) -> str | None:
    """Why ids `a` and `b` may share space ("void", "aggregate",
    "interference", "realizes", "schedule", "status", "role"), or None
    when an overlap between them is a finding."""
    if (a in declared.voiding or b in declared.voiding
            or "void" in (role_a, role_b)):
        return "void"
    if a in declared.wholes(b) or b in declared.wholes(a):
        return "aggregate"
    pair = frozenset((a, b))
    if pair in declared.interfering:
        return "interference"
    if pair in declared.realizing:
        return "realizes"
    if a in spans and b in spans:
        if not share_a_day(spans[a], spans[b]):
            return "schedule"
    else:
        sa, sb = declared.status.get(a), declared.status.get(b)
        if ((sa == "DEMOLISH" and sb in _REPLACES)
                or (sb == "DEMOLISH" and sa in _REPLACES)):
            return "status"
    return "role" if allowed_by_role(role_a, role_b) else None
```

- [ ] **Step 4: Run to see them pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap.py`
Expected: all pass.

- [ ] **Step 5: Mutation-check**

One at a time: remove the `b in declared.wholes(a)` half; change `if a in spans and b in spans:` to `if a in spans or b in spans:`; remove `or (sb == "DEMOLISH" and sa in _REPLACES)`. Each must fail a test. Revert.

- [ ] **Step 6: Commit**

```bash
git add bimforge/bim/overlap.py bimforge/bim/tests/test_overlap.py
git commit -m "G.2: judge a pair by what the file declares, then by roles"
```

---

### Task 3: The pair search and the finding text

**Files:**
- Modify: `bimforge/bim/overlap.py`
- Modify: `bimforge/bim/tests/test_overlap.py`

Hand figures: a 2 ft cube on [0,2]³ holds 8 cf. A second one shifted to x [1,3] shares [1,2]×[0,2]×[0,2] = 4 cf, which is 50% of either, 4/27 = 0.148 cy. A cube shifted so it overlaps by a width w shares 4w cf: w = 0.0002 gives 0.0008 cf (under MIN_CF); w = 0.0005 gives 0.002 cf, 0.025% of 8 cf (under MIN_SHARE); w = 0.003 gives 0.012 cf, 0.15% (a finding).

- [ ] **Step 1: Write the failing tests**

Append:

```python
m3 = pytest.importorskip("manifold3d")


def _cube(x0, y0=0.0, z0=0.0, size=2.0):
    return m3.Manifold.cube((size, size, size)).translate((x0, y0, z0))


def _item(i, role, solid):
    return ov.Item(i, f"el {i}", role, solid)


def test_two_concrete_cubes_sharing_half():
    found = ov.find_overlaps([_item("a", "host", _cube(0)),
                              _item("b", "host", _cube(1))], ov.Declared())
    (o,) = found
    assert {o.a, o.b} == {"el a", "el b"}
    assert o.volume_cf == pytest.approx(4.0, rel=1e-9)
    assert o.share == pytest.approx(0.5, rel=1e-9)
    assert ov.describe(o) == ('overlap: "el a" (concrete) and "el b" '
                              '(concrete) share 4.00 cf (0.148 cy), 50.0% '
                              'of "el a"')


def test_cubes_that_touch_report_nothing():
    assert ov.find_overlaps([_item("a", "host", _cube(0)),
                             _item("b", "host", _cube(2))],
                            ov.Declared()) == []


@pytest.mark.parametrize("w, found", [(0.0002, 0), (0.0005, 0), (0.003, 1)])
def test_the_floors(w, found):
    got = ov.find_overlaps([_item("a", "host", _cube(0)),
                            _item("b", "host", _cube(2 - w))], ov.Declared())
    assert len(got) == found


def test_a_bar_in_a_footing_is_allowed_and_crossing_bars_are_not():
    footing = _item("f", "host", _cube(0, size=4))
    bar1 = _item("b1", "bar", m3.Manifold.cube((4, 0.2, 0.2))
                 .translate((0, 1, 1)))
    bar2 = _item("b2", "bar", m3.Manifold.cube((0.2, 4, 0.2))
                 .translate((1.5, 0, 1)))
    (o,) = ov.find_overlaps([footing, bar1, bar2], ov.Declared())
    assert {o.a, o.b} == {"el b1", "el b2"}
    # the crossing: 0.2 x 0.2 x 0.2
    assert o.volume_cf == pytest.approx(0.008, rel=1e-9)


def test_far_apart_boxes_report_nothing():
    items = [_item(str(i), "host", _cube(10 * i)) for i in range(50)]
    assert ov.find_overlaps(items, ov.Declared()) == []


@pytest.mark.parametrize("pair, allowed", [
    (("^el a$", "^el b$"), True),
    (("^el b$", "^el a$"), True),          # either way round
    (("^el a$", "^el c$"), False),
])
def test_allow_by_name(pair, allowed):
    got = ov.find_overlaps([_item("a", "host", _cube(0)),
                            _item("b", "host", _cube(1))], ov.Declared(),
                           allow=[pair])
    assert (got == []) is allowed
```

- [ ] **Step 2: Run to see them fail**

Expected: FAIL, `AttributeError: ... no attribute 'Item'`.

- [ ] **Step 3: Add `Item`, `Overlap`, `find_overlaps`, `describe`**

Add `import re` and `from typing import NamedTuple` to the imports, and append:

```python
_LABEL = {"host": "concrete", "bar": "bar", "fastener": "fastener",
          "steel": "steel", "solid": "solid"}


class Item(NamedTuple):
    """One element's measured body: id (a GlobalId), name, role, and a
    manifold3d solid in feet."""
    id: str
    name: str
    role: str
    solid: object


class Overlap(NamedTuple):
    a: str                      # names; `a` is the smaller body
    b: str
    role_a: str
    role_b: str
    volume_cf: float
    share: float                # of the smaller body


def _allowed_by_name(a: str, b: str, allow) -> bool:
    return any((re.search(p, a) and re.search(q, b))
               or (re.search(p, b) and re.search(q, a)) for p, q in allow)


def find_overlaps(items, declared: Declared, spans=None,
                  allow=()) -> list[Overlap]:
    """Every pair of `items` whose bodies share more than MIN_CF and
    MIN_SHARE of the smaller one and that nothing allows: a sweep over the
    bounding boxes in x, then the common volume. `spans`: GlobalId -> Span;
    `allow`: (regex, regex) name pairs, either way round."""
    spans = spans or {}
    live = [(it, it.solid.bounding_box(), it.solid.volume())
            for it in items if it.role != "void"]
    live.sort(key=lambda t: t[1][0])
    out, active = [], []
    for it, box, vol in live:
        active = [t for t in active if t[1][3] > box[0]]
        for ot, obox, ovol in active:
            if not all(obox[i] < box[i + 3] and box[i] < obox[i + 3]
                       for i in range(3)):
                continue
            if judge(it.id, it.role, ot.id, ot.role, declared, spans):
                continue
            if _allowed_by_name(it.name, ot.name, allow):
                continue
            common = (it.solid ^ ot.solid).volume()
            small = min(vol, ovol)
            if common > MIN_CF and common > MIN_SHARE * small:
                # the smaller body first; equal bodies by name
                s, o = ((it, ot) if (vol, it.name) <= (ovol, ot.name)
                        else (ot, it))
                out.append(Overlap(s.name, o.name, s.role, o.role, common,
                                   common / small))
        active.append((it, box, vol))
    return sorted(out, key=lambda o: (o.a, o.b))


def describe(o: Overlap) -> str:
    """One finding as a line of the gate report."""
    return (f'overlap: "{o.a}" ({_LABEL[o.role_a]}) and "{o.b}" '
            f'({_LABEL[o.role_b]}) share {o.volume_cf:.2f} cf '
            f'({o.volume_cf / 27.0:.3f} cy), {o.share:.1%} of "{o.a}"')
```

Equal bodies are ordered by name, so the two 8 cf cubes give `a` = "el a".

- [ ] **Step 4: Run to see them pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap.py`
Expected: all pass.

- [ ] **Step 5: Mutation-check**

One at a time, each must fail a test, then revert: change `common > MIN_CF` to `common > 0` (w = 0.0002 now reports); delete `and common > MIN_SHARE * small` (w = 0.0005 now reports); drop the `or (re.search(p, b) ...)` half (the reversed allow pair now reports); change `(vol, it.name) <= (ovol, ot.name)` to `(vol, it.name) >= (ovol, ot.name)` (the describe line now names "el b").

- [ ] **Step 6: Commit**

```bash
git add bimforge/bim/overlap.py bimforge/bim/tests/test_overlap.py
git commit -m "G.2: the pair search over bounding boxes, and the finding text"
```

---

### Task 4: Reading a written IFC

**Files:**
- Modify: `bimforge/bim/overlap.py`
- Modify: `bimforge/bim/tests/test_overlap.py`

The reader opens a file, finds each product's role, reads `Declared`, the spans, and the bodies, and calls `find_overlaps`. Test files are written by `emit_ifc` from a small `StructureModel`; the relationships BIMForge does not yet write are added to the file with `create_entity`.

- [ ] **Step 1: Write the failing tests**

Append:

```python
ifcopenshell = pytest.importorskip("ifcopenshell")


def _model(*boxes):
    """A StructureModel of 2 ft cubes: (name, ifc_class, material, x_ft)."""
    import uuid

    from bimforge.author.model import Element, StructureModel
    from bimforge.author.project import ProjectContext
    m = StructureModel("overlap", ProjectContext(
        name="overlap", epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
        guid_ns=uuid.UUID(int=2002)))
    for name, cls, material, x in boxes:
        m.add(Element(name, ifc_class=cls, material=material, x_ft=x,
                      geometry={"kind": "box", "units": "ft",
                                "boxes": [(1.0, 1.0, 1.0, 2.0, 2.0, 2.0)]},
                      quantities={"volume_cf": 8.0}))
    return m


def _written(tmp_path, m, name="m.ifc"):
    from bimforge.author.emit_ifc import emit_ifc
    out = tmp_path / name
    emit_ifc(m, str(out))
    return out


def _by_name(f, name):
    (p,) = [p for p in f.by_type("IfcProduct") if p.Name == name]
    return p


def test_two_concrete_walls_overlapping_in_a_file(tmp_path):
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    found, unmeasured = ov.ifc_overlaps(_written(tmp_path, m),
                                        k=m.ctx.ft_to_m)
    assert unmeasured == []
    (o,) = found
    assert {o.a, o.b} == {"wall A", "wall B"}
    assert o.volume_cf == pytest.approx(4.0, rel=1e-6)


def test_a_bar_in_a_wall_in_a_file_is_allowed(tmp_path):
    m = _model(("wall", "IfcWall", "Concrete", 0.0),
               ("bar", "IfcReinforcingBar", "Steel rebar", 1.0))
    assert ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m)[0] == []


def _declare(tmp_path, m, edit):
    """Write `m`, let `edit(f)` add relationships, write it again."""
    path = _written(tmp_path, m)
    f = ifcopenshell.open(str(path))
    edit(f)
    f.write(str(path))
    return path


def test_a_declared_interference_allows_concrete_in_concrete(tmp_path):
    import ifcopenshell.guid
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))

    def edit(f):
        f.create_entity("IfcRelInterferesElements",
                        GlobalId=ifcopenshell.guid.new(),
                        RelatingElement=_by_name(f, "wall A"),
                        RelatedElement=_by_name(f, "wall B"),
                        ImpliedOrder=True)
    assert ov.ifc_overlaps(_declare(tmp_path, m, edit),
                           k=m.ctx.ft_to_m)[0] == []


def test_a_realizing_bolt_through_two_plates(tmp_path):
    import ifcopenshell.guid
    # plates at x 0 and x 1 overlap each other; the bolt at x 0.5 overlaps both
    m = _model(("plate 1", "IfcPlate", "Steel", 0.0),
               ("plate 2", "IfcPlate", "Steel", 1.0),
               ("bolt", "IfcFastener", "Steel bolt", 0.5))

    def edit(f):
        f.create_entity("IfcRelConnectsWithRealizingElements",
                        GlobalId=ifcopenshell.guid.new(),
                        RelatingElement=_by_name(f, "plate 1"),
                        RelatedElement=_by_name(f, "plate 2"),
                        RealizingElements=[_by_name(f, "bolt")])
    found = ov.ifc_overlaps(_declare(tmp_path, m, edit), k=m.ctx.ft_to_m)[0]
    assert [{o.a, o.b} for o in found] == [{"plate 1", "plate 2"}]


def _status(f, name, value):
    import ifcopenshell.api.pset
    p = ifcopenshell.api.pset.add_pset(f, product=_by_name(f, name),
                                       name="Pset_WallCommon")
    ifcopenshell.api.pset.edit_pset(f, pset=p, properties={"Status": value})


@pytest.mark.parametrize("old, found", [("DEMOLISH", 0), ("EXISTING", 1)])
def test_status_with_no_schedule(tmp_path, old, found):
    m = _model(("old wall", "IfcWall", "Concrete", 0.0),
               ("new wall", "IfcWall", "Concrete", 1.0))

    def edit(f):
        _status(f, "old wall", old)
        _status(f, "new wall", "NEW")
    got = ov.ifc_overlaps(_declare(tmp_path, m, edit), k=m.ctx.ft_to_m)[0]
    assert len(got) == found


def test_a_schedule_that_keeps_both_standing_overrides_demolish(tmp_path):
    import ifcopenshell.api.sequence
    m = _model(("old wall", "IfcWall", "Concrete", 0.0),
               ("new wall", "IfcWall", "Concrete", 1.0))

    def task(f, sched, name, kind, start, product):
        t = ifcopenshell.api.sequence.add_task(f, work_schedule=sched,
                                               name=name)
        t.PredefinedType = kind
        tt = ifcopenshell.api.sequence.add_task_time(f, task=t)
        ifcopenshell.api.sequence.edit_task_time(
            f, task_time=tt, attributes={"ScheduleStart": start})
        ifcopenshell.api.sequence.assign_product(
            f, relating_product=product, related_object=t)

    def edit(f):
        _status(f, "old wall", "DEMOLISH")
        _status(f, "new wall", "NEW")
        sched = ifcopenshell.api.sequence.add_work_schedule(f, name="s")
        # built 2027-03-01, removed 2027-03-02: both stand on 03-01
        task(f, sched, "build", "CONSTRUCTION", "2027-03-01T08:00:00",
             _by_name(f, "new wall"))
        task(f, sched, "remove", "DEMOLITION", "2027-03-02T08:00:00",
             _by_name(f, "old wall"))
    assert len(ov.ifc_overlaps(_declare(tmp_path, m, edit),
                               k=m.ctx.ft_to_m)[0]) == 1


def test_an_open_shape_is_no_solid():
    # a 2 ft cube's mesh with its top two triangles left off
    v = [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0),
         (0, 0, 2), (2, 0, 2), (2, 2, 2), (0, 2, 2)]
    closed = [(0, 2, 1), (0, 3, 2), (0, 1, 5), (0, 5, 4), (1, 2, 6),
              (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
              (4, 5, 6), (4, 6, 7)]
    assert ov._solid_of_shape(v, closed).volume() == pytest.approx(8.0)
    assert ov._solid_of_shape(v, closed[:-2]) is None


def test_a_body_that_does_not_close_is_reported_not_measured(
        tmp_path, monkeypatch):
    # an open mesh is written as a surface (Closed=False: no volume, by
    # design), so a shape the iterator draws open is made here by hand
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    path = _written(tmp_path, m)
    real = ov._solid_of_shape
    seen = []

    def first_open(v, f):                # the first shape drawn is open
        seen.append(1)
        return None if len(seen) == 1 else real(v, f)
    monkeypatch.setattr(ov, "_solid_of_shape", first_open)
    found, unmeasured = ov.ifc_overlaps(path, k=m.ctx.ft_to_m)
    assert found == []
    assert len(unmeasured) == 1
    assert unmeasured[0][1] == "its body is not a closed solid"
```

- [ ] **Step 2: Run to see them fail**

Expected: FAIL, `AttributeError: ... no attribute 'ifc_overlaps'`.

- [ ] **Step 3: Write the reader**

Append to `overlap.py`:

```python
_SURFACE_ITEMS = ("IfcShellBasedSurfaceModel", "IfcFaceBasedSurfaceModel")


def _items(rep):
    for it in rep.Items or ():
        if it.is_a("IfcMappedItem"):
            yield from _items(it.MappingSource.MappedRepresentation)
        else:
            yield it


def is_surface(product) -> bool:
    """Whether every item of the product's Body is a surface: an open face
    set (Closed false) or a surface model. A TERRAIN, a design grade."""
    reps = [r for r in getattr(product.Representation, "Representations",
                               None) or ()
            if r.RepresentationIdentifier == "Body"]
    items = [i for r in reps for i in _items(r)]
    return bool(items) and all(
        any(i.is_a(c) for c in _SURFACE_ITEMS)
        or (i.is_a("IfcTessellatedFaceSet")
            and getattr(i, "Closed", None) is False)
        for i in items)


def category(product) -> str | None:
    """The product's IfcMaterial.Category (lower case) where it is one of
    the recommended categories, else the category its material's name says
    (ifc_styles.material_category)."""
    import ifcopenshell.util.element as ue

    from bimforge.author.ifc_styles import MATERIAL_CATEGORIES, material_category
    mats = ue.get_materials(product) or []
    for mat in mats:
        c = (getattr(mat, "Category", None) or "").lower()
        if c in MATERIAL_CATEGORIES:
            return c
    for mat in mats:
        c = material_category(getattr(mat, "Name", None))
        if c:
            return c
    return None


def declared_of(f) -> Declared:
    """The file's declared relationships, keyed by GlobalId."""
    import ifcopenshell.util.element as ue
    d = Declared()
    for rel in f.by_type("IfcRelVoidsElement"):
        d.voiding.add(rel.RelatedOpeningElement.GlobalId)
    for rel in f.by_type("IfcRelAggregates"):
        for part in rel.RelatedObjects or ():
            d.parent[part.GlobalId] = rel.RelatingObject.GlobalId
    for rel in f.by_type("IfcRelInterferesElements"):
        d.interfering.add(frozenset((rel.RelatingElement.GlobalId,
                                     rel.RelatedElement.GlobalId)))
    for rel in f.by_type("IfcRelConnectsWithRealizingElements"):
        for r in rel.RealizingElements or ():
            for e in (rel.RelatingElement, rel.RelatedElement):
                d.realizing.add(frozenset((r.GlobalId, e.GlobalId)))
    for p in f.by_type("IfcElement"):
        for name, props in ue.get_psets(p).items():
            if (name.startswith("Pset_") and name.endswith("Common")
                    and props.get("Status")):
                d.status[p.GlobalId] = str(props["Status"]).upper()
    return d


def _solid_of_shape(verts, faces):
    """A manifold3d solid of one iterator shape (feet), or None when the
    shape does not close."""
    import manifold3d as m3
    import numpy as np
    mesh = m3.Mesh64(vert_properties=np.asarray(verts, dtype=np.float64),
                     tri_verts=np.asarray(faces, dtype=np.uint64))
    mesh.merge()
    try:
        s = m3.Manifold(mesh)
    except getattr(m3, "ManifoldError", ()):
        return None
    return s if s.status() == m3.Error.NoError and not s.is_empty() else None


def _bodies(f, k: float, skip) -> tuple[dict, dict]:
    """({GlobalId: solid in feet}, {GlobalId: why not measured}) for every
    product the geometry iterator draws, but `skip` (GlobalIds). Each shape
    is made a solid and a product's shapes are united."""
    import ifcopenshell.geom as geom
    import manifold3d as m3
    import numpy as np

    from bimforge.bim.ifc_mesh import quiet_stdout
    s = geom.settings()
    s.set("use-world-coords", True)
    parts: dict = {}
    bad: dict = {}
    with quiet_stdout():
        it = geom.iterator(s, f)
        ok = it.initialize()
        while ok:
            sh = it.get()
            if sh.guid not in skip:
                v = np.asarray(sh.geometry.verts, float).reshape(-1, 3) / k
                fa = np.asarray(sh.geometry.faces, np.int64).reshape(-1, 3)
                if len(v) and len(fa):
                    solid = _solid_of_shape(v, fa)
                    if solid is None:
                        bad[sh.guid] = "its body is not a closed solid"
                    else:
                        parts.setdefault(sh.guid, []).append(solid)
            ok = it.next()
    out = {}
    for gid, ss in parts.items():
        if gid in bad:
            continue
        out[gid] = (m3.Manifold.batch_boolean(ss, m3.OpType.Add)
                    if len(ss) > 1 else ss[0])
    return out, bad


def ifc_overlaps(path_or_file, k: float = 0.3048, allow=(),
                 replace=None) -> tuple[list[Overlap], list[tuple]]:
    """(overlaps, [(name, why not measured)]) for an IFC (a path or an open
    file). `k`: metres per model foot (the iterator draws in metres).
    `replace`: {name: solid in feet} standing in for the file's own body
    (the gate's exact sweeps). The schedule's spans are read from the file."""
    import ifcopenshell

    from bimforge.bim.schedule_state import element_spans
    f = (path_or_file if isinstance(path_or_file, ifcopenshell.file)
         else ifcopenshell.open(str(path_or_file)))
    replace = replace or {}
    by_gid = {p.GlobalId: p for p in f.by_type("IfcElement")}
    swapped = {gid for gid, p in by_gid.items() if p.Name in replace}
    declared = declared_of(f)
    solids, bad = _bodies(f, k, swapped)
    for gid in swapped:
        solids[gid] = replace[by_gid[gid].Name]
    items, unmeasured = [], []
    for gid, p in by_gid.items():
        r = role(p.is_a(), category(p), is_surface(p))
        if r == "void" or gid in declared.voiding:
            continue
        if gid in bad:
            unmeasured.append((p.Name or gid, bad[gid]))
        elif gid in solids:
            items.append(Item(gid, p.Name or gid, r, solids[gid]))
    return (find_overlaps(items, declared, element_spans(f), allow),
            sorted(unmeasured))


def not_measured_line(name: str, why: str) -> str:
    return f'overlap: "{name}" not measured: {why}'
```

- [ ] **Step 4: Run to see them pass**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap.py`
Expected: all pass. If `test_a_bar_in_a_wall_in_a_file_is_allowed` reports a finding, print `category(p)` for the bar: the writer must give it `steel` or the role comes from the class alone (`IfcReinforcingBar` -> bar), so the pair is host/bar whatever the category; check `category` on the wall is `concrete`.

- [ ] **Step 5: Mutation-check**

One at a time: drop the `IfcRelInterferesElements` loop; drop the `IfcRelConnectsWithRealizingElements` loop; return `None` from `category` always (the wall/bar test must fail: two solids); make `is_surface` return False always (no test may fail here; add the TERRAIN case: `_model` plus `add_terrain` from `bimforge.terrain.attach` with a flat square under the walls at z 0.5, assert no finding names it, then rerun the mutation and see it fail).

- [ ] **Step 6: Commit**

```bash
git add bimforge/bim/overlap.py bimforge/bim/tests/test_overlap.py
git commit -m "G.2: read a written IFC's bodies, declarations and schedule"
```

---

### Task 5: The gate

**Files:**
- Modify: `bimforge/author/model.py` (after `solid_body_gate: str = "warn"`)
- Modify: `bimforge/author/gate.py`
- Modify: `bimforge/author/families/registry.py:33-37` and `:650`
- Modify: `bimforge/author/spec_schema.py:350`
- Regenerate: `bimforge/author/spec.schema.json`
- Create: `bimforge/author/tests/test_overlap_gate.py`

- [ ] **Step 1: Write the failing tests**

`bimforge/author/tests/test_overlap_gate.py`:

```python
"""The build gate's overlap check (G.2): warn, error or off, from the spec."""
from __future__ import annotations

import math
import uuid

import pytest

pytest.importorskip("manifold3d")
ifcopenshell = pytest.importorskip("ifcopenshell")

from bimforge.author import gate  # noqa: E402
from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402


def _walls(x_b=1.0):
    m = StructureModel("walls", ProjectContext(
        name="walls", epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
        guid_ns=uuid.UUID(int=3003)))
    for name, x in (("wall A", 0.0), ("wall B", x_b)):
        m.add(Element(name, ifc_class="IfcWall", material="Concrete",
                      x_ft=x, geometry={"kind": "box", "units": "ft",
                                        "boxes": [(1, 1, 1, 2, 2, 2)]},
                      quantities={"volume_cf": 8.0}))
    return m


def _post(tmp_path, m):
    out = tmp_path / "walls.ifc"
    emit_ifc(m, str(out))
    return gate.run_post(m, {"ifc": str(out)}), out


def _ours(lines):
    return [x for x in lines if x.startswith("overlap")]


def test_warn_reports_and_keeps_the_outputs(tmp_path):
    rep, out = _post(tmp_path, _walls())
    assert rep.failures == []
    (line,) = _ours(rep.warnings)
    assert '"wall A"' in line and '"wall B"' in line and "4.00 cf" in line
    assert out.exists()


def test_walls_that_touch_say_nothing(tmp_path):
    rep, _ = _post(tmp_path, _walls(x_b=2.0))
    assert _ours(rep.warnings) == []


def test_error_fails_and_deletes(tmp_path):
    m = _walls()
    gate.configure_overlaps(m, {"gate": {"overlaps": "error"}})
    rep, out = _post(tmp_path, m)
    assert len(_ours(rep.failures)) == 1
    assert not out.exists()


def test_off_runs_nothing(tmp_path):
    m = _walls()
    gate.configure_overlaps(m, {"gate": {"overlaps": "off"}})
    rep, _ = _post(tmp_path, m)
    assert _ours(rep.warnings + rep.failures) == []


def test_allow_from_the_spec(tmp_path):
    m = _walls()
    gate.configure_overlaps(m, {"gate": {
        "overlaps_allow": [["^wall B$", "^wall A$"]]}})
    rep, _ = _post(tmp_path, m)
    assert _ours(rep.warnings) == []


@pytest.mark.parametrize("bad, match", [
    ({"overlaps": "loud"}, "gate.overlaps"),
    ({"overlaps_allow": [["only one"]]}, "gate.overlaps_allow"),
    ({"overlaps_allow": [["(", "x"]]}, "gate.overlaps_allow"),
])
def test_bad_settings_are_refused(bad, match):
    with pytest.raises(ValueError, match=match):
        gate.configure_overlaps(_walls(), {"gate": bad})


def test_the_model_solid_is_where_the_file_draws_it(tmp_path):
    """The gate's stand-in for an exact sweep must sit where the IFC
    reader puts the same element: a box turned 30 degrees and moved."""
    from bimforge.bim.overlap import _bodies
    m = _walls()
    el = m.element("wall B")
    el.x_ft, el.y_ft, el.z_ft, el.bearing_deg = 10.0, 5.0, 2.0, 30.0
    out = tmp_path / "turned.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    gid = next(p.GlobalId for p in f.by_type("IfcWall")
               if p.Name == "wall B")
    drawn = _bodies(f, m.ctx.ft_to_m, set())[0][gid].bounding_box()
    ours = gate._model_solid(el).bounding_box()
    assert ours == pytest.approx(drawn, abs=1e-6)
    # by hand: the cube's corner (2, 0) turned 30 degrees lies at x
    # 10 + 2 cos 30 = 11.732; its corner (0, 2) at x 10 - 2 sin 30 = 9.0
    assert ours[0] == pytest.approx(9.0, abs=1e-9)
    assert ours[3] == pytest.approx(10 + 2 * math.cos(math.radians(30)),
                                    abs=1e-9)
```

- [ ] **Step 2: Run to see them fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/author/tests/test_overlap_gate.py`
Expected: FAIL (`configure_overlaps` and the overlap lines do not exist; `test_warn_reports_and_keeps_the_outputs` fails on `(line,) = ...`).

If `rep.failures` is not empty in the warn test for a reason other than overlap, fix the fixture (its quantities, names, material), not the assertion.

- [ ] **Step 3: Add the model fields**

In `bimforge/author/model.py`, after the `solid_body_gate: str = "warn"` line, keeping its comment style:

```python
    #: G.2: the overlap check's mode (warn | error | off) and the
    #: (regex, regex) element-name pairs it allows (gate.configure_overlaps)
    overlap_gate: str = "warn"
    overlap_allow: list = field(default_factory=list)
```

- [ ] **Step 4: Add `configure_overlaps`, `_model_solid` and `_ifc_overlap_check` to `gate.py`**

After `configure_solid_bodies`:

```python
OVERLAP_MODES = ("warn", "error", "off")


def configure_overlaps(model, spec: dict) -> None:
    """Apply a spec's overlap settings (G.2) to `model`:

        gate: {overlaps: warn,                     # warn (default) | error | off
               overlaps_allow: [["^HW2 ", "^HW3 "]]}  # names that may overlap
    """
    import re
    g = spec.get("gate") or {}
    mode = str(g.get("overlaps", "warn")).lower()
    if mode not in OVERLAP_MODES:
        raise ValueError(f"gate.overlaps {mode!r} must be one of "
                         f"{OVERLAP_MODES}")
    allow = []
    for pair in g.get("overlaps_allow") or ():
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            raise ValueError(f"gate.overlaps_allow: {pair!r} must be two "
                             f"element-name regexes")
        for p in pair:
            try:
                re.compile(p)
            except re.error as exc:
                raise ValueError(f"gate.overlaps_allow: {p!r}: {exc}") from exc
        allow.append((str(pair[0]), str(pair[1])))
    model.overlap_gate = mode
    model.overlap_allow = allow


def _model_solid(el):
    """The element's body as one model-frame manifold3d solid (feet), from
    its own dicts: the stand-in for an exact sweep the IFC reader cannot
    close (IfcOpenShell#9820)."""
    from bimforge.author.emit_ifc import body_dicts
    from bimforge.author.lifts import solid_of
    solid = solid_of([d for ds in body_dicts(el) for d in ds])
    if el.bearing_deg:
        solid = solid.rotate((0.0, 0.0, float(el.bearing_deg)))
    if el.x_ft or el.y_ft or el.z_ft:
        solid = solid.translate((el.x_ft, el.y_ft, el.z_ft))
    return solid


def _ifc_overlap_check(model, ifc_path: str) -> list[str]:
    """Two materials in one place (G.2, bimforge.bim.overlap) in the file
    just written, each exact sweep measured on the model's own mesh."""
    from bimforge.bim.overlap import describe, ifc_overlaps, not_measured_line
    replace, unmade = {}, []
    for name in _exact_sweep_names(ifc_path):
        try:
            replace[name] = _model_solid(model.element(name))
        except (ValueError, KeyError) as exc:
            unmade.append(not_measured_line(name, f"no closed model body "
                                                  f"({exc})"))
    found, unmeasured = ifc_overlaps(ifc_path, k=model.ctx.ft_to_m,
                                     allow=model.overlap_allow,
                                     replace=replace)
    return ([describe(o) for o in found] + unmade
            + [not_measured_line(n, why) for n, why in unmeasured])
```

In `run_post`, right after the solid-body block (the lines ending `(rep.failures if mode == "error" else rep.warnings).extend(probe.failures)`), at the same indent:

```python
        omode = getattr(model, "overlap_gate", "warn")
        if omode != "off":
            try:
                import manifold3d  # noqa: F401
            except ImportError:
                rep.warnings.append("overlap check not run: it needs "
                                    "manifold3d (pip install "
                                    "'bimforge[terrain]')")
            else:
                probe = GateReport()
                with quiet_stdout():
                    _run_contained(probe, _ifc_overlap_check, model,
                                   outputs["ifc"])
                rep.checks_run += probe.checks_run
                (rep.failures if omode == "error" else rep.warnings).extend(
                    probe.failures)
```

- [ ] **Step 5: Wire the spec**

`registry.py:650`, after `gate.configure_solid_bodies(model, spec)`:

```python
    gate.configure_overlaps(model, spec)
```

`registry.py` docstring, the `gate:` comment block (lines 33-37): add two lines after `modified: warn}`'s comment, matching its alignment:

```
           overlaps: warn,      # optional: warn (default) | error | off -
           overlaps_allow: [["^HW2 ", "^HW3 "]]}  # two materials in one place (G.2)
```

and move the closing `}` from `modified: warn}` to the new last line (so `modified: warn,`).

`spec_schema.py`: import `OVERLAP_MODES` beside `SOLID_BODY_MODES` (find the import with `grep -n "SOLID_BODY_MODES" bimforge/author/spec_schema.py`), and in the `gate` properties after `"solid_bodies": ...`:

```python
                         "overlaps": {"enum": list(OVERLAP_MODES)},
                         "overlaps_allow": {
                             "type": "array", "items": {
                                 "type": "array", "minItems": 2,
                                 "maxItems": 2,
                                 "items": {"type": "string"}}},
```

Regenerate: `PYTHONPATH=. C:/Python314/python.exe scripts/spec_schema.py`

- [ ] **Step 6: Run the gate and schema tests**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/author/tests/test_overlap_gate.py bimforge/author/tests/test_spec_schema.py bimforge/author/tests/test_gate.py`
Expected: all pass.

- [ ] **Step 7: Mutation-check**

One at a time: in `run_post` swap `rep.failures`/`rep.warnings`; in `_model_solid` drop the rotate; in `configure_overlaps` drop the `len(pair) == 2` test. Each must fail a test. Revert.

- [ ] **Step 8: Commit**

```bash
git add bimforge/author/model.py bimforge/author/gate.py bimforge/author/families/registry.py bimforge/author/spec_schema.py bimforge/author/spec.schema.json bimforge/author/tests/test_overlap_gate.py
git commit -m "G.2: the post gate's overlap check, warn by default"
```

---

### Task 6: `est-bim validate`'s advisory overlap section

**Files:**
- Modify: `bimforge/bim/validate.py` (in `_validate`, after the `"structure"` entry is built)
- Modify: `bimforge/bim/tests/test_validate.py`
- Modify: `README.md:130-140`

- [ ] **Step 1: Write the failing tests**

Append to `bimforge/bim/tests/test_validate.py` (reuse its imports; add any missing):

```python
def test_the_overlap_section_is_advisory(tmp_path):
    pytest.importorskip("manifold3d")
    import uuid

    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.model import Element, StructureModel
    from bimforge.author.project import ProjectContext
    from bimforge.bim.validate import validate
    m = StructureModel("v", ProjectContext(
        name="v", epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
        guid_ns=uuid.UUID(int=4004)))
    for name, x in (("wall A", 0.0), ("wall B", 1.0)):
        m.add(Element(name, ifc_class="IfcWall", material="Concrete",
                      x_ft=x, geometry={"kind": "box", "units": "ft",
                                        "boxes": [(1, 1, 1, 2, 2, 2)]},
                      quantities={"volume_cf": 8.0}))
    out = tmp_path / "v.ifc"
    emit_ifc(m, str(out))
    sec = validate(out)["sections"]["overlap"]
    assert sec["status"] == "advisory"
    (finding,) = sec["findings"]
    assert finding["check"] == "overlap"
    assert '"wall A"' in finding["message"]
    assert "overlap" not in __import__(
        "bimforge.bim.validate", fromlist=["FAILING"]).FAILING
```

The file's `k` is 0.3048 in `validate` (a foreign file has no model foot); the walls' common volume reads as about 4.00 cf either way, so the test does not pin the figure.

- [ ] **Step 2: Run to see it fail**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_validate.py -k overlap`
Expected: FAIL, `KeyError: 'overlap'`.

- [ ] **Step 3: Add the section**

In `validate.py`, add:

```python
def _overlap_section(f) -> dict:
    """Two materials in one place (G.2): advisory, judged by what the file
    declares, then by roles, with the file's own schedule."""
    try:
        import manifold3d  # noqa: F401
    except ImportError:
        return _not_run("pip install bimforge[terrain]")
    from bimforge.bim.overlap import describe, ifc_overlaps, not_measured_line
    try:
        found, unmeasured = ifc_overlaps(f)
    except Exception as exc:     # noqa: BLE001 - a hostile file is a finding
        return _section([_raised("overlap", exc)], advisory=True)
    return _section([_finding("overlap", describe(o)) for o in found]
                    + [_finding("overlap", not_measured_line(n, why))
                       for n, why in unmeasured], advisory=True)
```

and in `_validate`, after the `sections = {...}` literal closes:

```python
    sections["overlap"] = _overlap_section(f)
```

- [ ] **Step 4: Run validate's and the conformance tests that touch sections**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_validate.py bimforge/bim/tests/test_cli_validate.py`
Expected: all pass. If a CLI test pins the printed section lines, add the `overlap` line it now prints to that test's expectation, and say so in the commit message.

- [ ] **Step 5: README**

In the `est-bim validate` paragraph (README.md:130-140), after "`takeoff-coverage.ids` is advisory)", add: ", and an advisory overlap section: two materials in one place, judged by the file's `IfcRelVoidsElement`, `IfcRelAggregates`, `IfcRelInterferesElements`, `IfcRelConnectsWithRealizingElements`, `Status` and schedule first, then by material roles (G.2)". Keep the paragraph's line width.

- [ ] **Step 6: Mutation-check**

Pass `advisory=False` in the success `_section`: the test must fail. Revert.

- [ ] **Step 7: Commit**

```bash
git add bimforge/bim/validate.py bimforge/bim/tests/test_validate.py README.md
git commit -m "G.2: est-bim validate reports overlaps, advisory"
```

---

### Task 7: The shipped examples

**Files:**
- Modify: `bimforge/author/examples/caltrans-pipe-headwall.spec.yaml`, `caltrans-box-culvert.spec.yaml`, `caltrans-culvert-wingwall.spec.yaml`
- Create: `bimforge/bim/tests/test_overlap_examples.py`

- [ ] **Step 1: Census the examples**

Write `C:\Users\brand\AppData\Local\Temp\claude\C--Users-brand-PycharmProjects-BIMForge\142cb442-5e01-493e-aa8d-bba5db785a25\scratchpad\g2\census.py`:

```python
"""Build every example into a temp dir and print its overlap findings."""
import shutil, sys, tempfile
from importlib.resources import files
from pathlib import Path

from bimforge.author.families.registry import build_from_spec
from bimforge.bim.overlap import describe, ifc_overlaps

ex = Path(str(files("bimforge.author") / "examples"))
tmp = Path(tempfile.mkdtemp())
for p in ex.iterdir():
    if p.is_file():
        shutil.copy(p, tmp / p.name)
for spec in sorted(tmp.glob("*.spec.yaml")):
    build_from_spec(str(spec))
for ifc in sorted(tmp.rglob("*.ifc")):
    found, un = ifc_overlaps(ifc)
    print(f"== {ifc.name}: {len(found)} overlaps, {len(un)} not measured")
    for o in found:
        print("  ", describe(o))
    for n, why in un:
        print("   not measured:", n, why)
```

Run: `PYTHONPATH=. C:/Python314/python.exe -P <that path> > <scratchpad>\g2\census.txt 2>&1` (the output goes to a file: OCC writes to stdout). Read `census.txt`.

Expected, matching the spec's table: bridge (pier cap and superstructure, backwall and superstructure), D90 headwall (footing and wing, wing and barrier rail), spillway (footing and chute slab), B9 approach slab (ties and main bars, #10 against #10), and the three catalogs' alternatives. No finding against an earthwork fill or a corridor course. **If any earthwork or corridor finding appears, stop and report it: the spec promised none.** The census's `ifc_overlaps` runs without the gate's exact-sweep stand-in, so the corridor's courses show as not measured here; that is expected.

- [ ] **Step 2: Allow the catalog alternatives**

For each of the three catalog specs, read the alternatives' element names from the census and add to the spec's `gate:` block (create it if absent, as YAML, CRLF):

```yaml
gate:
  overlaps_allow:            # catalog alternatives placed together (G.2)
    - ["<regex for one alternative's names>", "<regex for the other's>"]
```

One pair per pair of alternatives the census lists. Anchor each regex (`^HW2 ` style) so it names only that alternative's elements.

- [ ] **Step 3: Pin what each example reports**

`bimforge/bim/tests/test_overlap_examples.py`:

```python
"""What G.2's overlap check reports on each shipped example, with the
example's own `gate.overlaps_allow`. A family fix changes this list: shrink
it then. (A census, recorded when G.2 landed, of overlaps the design names:
concrete against concrete at joints, and bars through bars.)"""
from __future__ import annotations

import pytest

pytest.importorskip("manifold3d")

from bimforge.bim.overlap import ifc_overlaps  # noqa: E402
from bimforge.bim.tests._conformance import EXAMPLES, X3  # noqa: E402
from bimforge.bim.tests.test_conformance import (  # noqa: E402
    _built_or_skip, _spec_doc)

#: example -> sorted [(smaller body, other body)] the census found
EXPECTED: dict[str, list[tuple[str, str]]] = {
    # filled from census.txt in Step 3, one entry per example with findings
}


@pytest.mark.parametrize("name", EXAMPLES)
def test_each_example_reports_what_was_recorded(built, name):
    path = _built_or_skip(built, name, X3)
    allow = [tuple(p) for p in
             ((_spec_doc(name).get("gate") or {}).get("overlaps_allow") or ())]
    found, _ = ifc_overlaps(path, allow=allow)
    assert sorted((o.a, o.b) for o in found) == EXPECTED.get(name, [])
```

Fill `EXPECTED` from the census, after the allow-lists of Step 2 (rerun the census with them, or drop the allowed pairs by hand). Check every entry against the spec's table before writing it: each must be concrete against concrete, or bar against bar. One that is neither is a finding to report, not to record.

- [ ] **Step 4: Run it**

Run: `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore bimforge/bim/tests/test_overlap_examples.py`
Expected: all pass (the `built` fixture builds every example once; this takes minutes).

- [ ] **Step 5: Mutation-check**

Remove one catalog spec's `overlaps_allow`: its test must fail. Revert.

- [ ] **Step 6: Commit**

```bash
git add bimforge/author/examples bimforge/bim/tests/test_overlap_examples.py
git commit -m "G.2: catalog examples allow their alternatives; pin each example's findings"
```

---

### Task 8: Roadmap and changelog

**Files:**
- Modify: `ROADMAP.md` (the G.2 row, line 348)
- Modify: `CHANGELOG.md`

- [ ] **Step 1: ROADMAP**

G.2's status cell: `Building`. Add three rows after G.2, in the table's style, each with status `After G.2`:

- `G.2a` — "`Status` on elements. An element field (`new`, `existing`, `demolish`, `temporary`) written to its class's `Pset_*Common.Status`, so a model with no schedule says which elements are coming out; the overlap check (G.2) lets DEMOLISH overlap NEW or TEMPORARY. Existing ground and a bridge to be removed are the first users."
- `G.2b` — "Fasteners as realizing elements. A bolt, coupler or insert names the elements it connects, written as `IfcRelConnectsWithRealizingElements`, so the overlap check reads the connection the file declares rather than the fastener role."
- `G.2c` — "Declared interferences. A family names a pair it means to overlap, written as `IfcRelInterferesElements`, which the overlap check allows."

And one row per family the census found overlapping (bridge, D90 headwall, spillway, B9 approach slab), status `After G.2`, each naming its pairs from `EXPECTED`, e.g. "`G.2d` — The bridge's pier cap and superstructure share 1.35 cy, and its backwall and superstructure 15% of the backwall (G.2's census): correct the joint so each volume is counted once."

- [ ] **Step 2: CHANGELOG**

Under `## Unreleased` (create the heading above the newest released version if absent; never edit a released entry), add:

```markdown
- The post gate warns of two materials in one place (G.2): each pair is judged first by what the IFC declares (`IfcRelVoidsElement`, `IfcRelAggregates`, `IfcRelInterferesElements`, `IfcRelConnectsWithRealizingElements`, `Pset_*Common.Status`, the schedule), then by roles (steel, bars and fasteners may sit in concrete; bar against bar, concrete against concrete and anything against fill are findings). `gate: {overlaps: warn | error | off, overlaps_allow: [[regex, regex]]}`. `est-bim validate` reports the same, advisory.
```

- [ ] **Step 3: Commit**

```bash
git add ROADMAP.md CHANGELOG.md
git commit -m "ROADMAP, CHANGELOG: G.2 and what it found"
```

---

### Task 9: Whole suite

- [ ] **Step 1:** Run in the background (about 85 min): `PYTHONPATH=. C:/Python314/python.exe -m pytest -q -p no:cacheprovider -W ignore` and `C:/Python314/python.exe scripts/deorg_scan.py`. If the system stops it for low memory, report that and do not restart it unasked.
- [ ] **Step 2:** Every test passes and the scan is clean. A failure in a test this plan did not touch is diagnosed with superpowers:systematic-debugging before any change.
- [ ] **Step 3:** Report to the user. Push and PR only with their approval.
