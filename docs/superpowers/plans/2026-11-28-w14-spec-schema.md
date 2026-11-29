# W.14 PR 1: a published schema for the spec — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Validate a build spec before any build, against a JSON Schema generated from per-family schema files, with a second pass that holds each table selector to the tables the spec resolves.

**Architecture:** One YAML schema file per family (`params`, `tables` row format, `selectors`) under `bimforge/author/families/schemas/`. `bimforge/author/spec_schema.py` assembles them with the registry's own constants into a whole-spec schema (committed as `bimforge/author/spec.schema.json`), and `check_spec` runs the static schema, then the selectors against `load_spec`'s merged tables. `est-bim spec-schema`, `est-bim spec-check` and a `gate: {schema: ...}` entry in `est-bim build` expose it.

**Tech Stack:** Python 3.11+, PyYAML, `jsonschema` (draft 2020-12, new optional extra `[schema]`), pytest, the existing `params_tracking.TrackedParams`.

**Spec:** `docs/superpowers/specs/2026-11-28-w14-spec-schema-design.md`. This plan is PR 1 of 3 (the machinery and the smaller families). The bridge and the road corridor are PR 2; the gate default and ROADMAP/CHANGELOG are PR 3.

---

## Ground rules for this repo

- Worktree: the W.14 worktree, branch `feat/w14-spec-schema`. Run every command from it.
- **Do not edit** (another session, M.17, holds them until its PR merges): `bimforge/author/emit_ifc.py`, `bimforge/author/gate.py`, `bimforge/author/standard_qto.py`, `bimforge/bim/ifc_takeoff.py`, `bimforge/bim/ifc2gis.py`, `bimforge/bim/model_elements.py`, `bimforge/bim/checks.py`, `bimforge/bim/carry_forward.py`, `bimforge/bim/estimate5d.py`, `bimforge/bim/dxf2bim.py`, `bimforge/bim/tests/test_conformance.py`, `scripts/bsi_baseline.yaml`, `docs/ifc-inventory.*`, `CHANGELOG.md`, `ROADMAP.md`, `README.md`.
- `pyproject.toml` is shared with M.17's version bump: Task 1 sends an Outrider note first.
- No family module (`bimforge/author/families/*.py`) changes. The schemas describe the families as they are.
- Commit trailers on every commit:
  ```
  Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_01XRnqNpEZgPBXc8juu3tEFR
  ```
- Never a bare `git stash`; no `rm -rf`; no force push.
- Files are CRLF in the working tree. Use the Edit tool or a Python script for multi-line edits, not heredoc `sed`.

## File structure

| File | Status | Responsibility |
|---|---|---|
| `bimforge/author/spec_schema.py` | new | load family schema files; `SHARED_DEFS`; `family_schema`, `tables_schema`, `selectors`, `spec_schema`, `specialise`; `Problem`; `check_spec`; `declared` (path coverage) |
| `bimforge/author/families/schemas/<family>.yaml` | new, one per PR 1 family | that family's `params`, `tables`, `selectors` |
| `bimforge/author/spec.schema.json` | new, generated | the whole-spec schema, shipped |
| `scripts/spec_schema.py` | new | regenerate `spec.schema.json`; `--check` fails when stale |
| `scripts/draft_family_schema.py` | new | draft a family schema from tracked reads on its specs (a tool for Tasks 9 to 13) |
| `bimforge/caltrans/__init__.py` | modify | `FAMILIES`: which family reads each packaged table |
| `bimforge/author/families/registry.py` | modify | `gate.schema` in `build_from_spec` |
| `bimforge/bim/cli.py` | modify | `spec-schema`, `spec-check` subcommands |
| `pyproject.toml` | modify | `[schema]` extra, `jsonschema` in `[all]`, package data |
| `.github/workflows/ci.yml` | modify | install `[schema]`; the `spec.schema.json` currency step |
| `bimforge/author/tests/test_spec_schema.py` | new | unit tests for `spec_schema.py` |
| `bimforge/author/tests/test_spec_schema_families.py` | new | every spec passes; every read is declared; every pack fits |
| `bimforge/bim/tests/test_cli_spec.py` | new | the two commands |

---

### Task 1: The dependency and package data

**Files:**
- Modify: `pyproject.toml` (the `[project.optional-dependencies]` table and `[tool.setuptools.package-data]`)

- [ ] **Step 1: Tell the M.17 session** (it bumps the version in this file). Send with `mcp__outrider__send`, `to: "windows/142cb442-5e01-493e-aa8d-bba5db785a25"`:

  ```
  BIMForge lead (W.14): I'm adding to pyproject.toml now: a `schema = ["jsonschema>=4.18"]` extra, jsonschema in `all`, and package data for bimforge.author (families/schemas/*.yaml, spec.schema.json). Separate lines from your version bump, so at worst it's a trivial merge. Tell me if you'd rather I wait.
  ```

- [ ] **Step 2: Edit `pyproject.toml`.** In `[project.optional-dependencies]` add after the `ids` line:

  ```toml
  schema = ["jsonschema>=4.18"]   # est-bim spec-check / spec-schema and the build's schema gate (W.14)
  ```

  and change `all` to include it:

  ```toml
  all = ["pymupdf", "matplotlib", "build123d", "openpyxl", "jsonschema>=4.18"]
  ```

  In `[tool.setuptools.package-data]` add:

  ```toml
  "bimforge.author" = ["spec.schema.json", "families/schemas/*.yaml"]
  ```

  If a `"bimforge.author"` key already exists there, append these two patterns to its list instead.

- [ ] **Step 3: Install and check.**

  Run: `pip install -e ".[schema]" && python -c "import jsonschema; print(jsonschema.__version__)"`
  Expected: a version `>= 4.18`.

- [ ] **Step 4: Commit.**

  ```bash
  git add pyproject.toml
  git commit -m "W.14: a [schema] extra (jsonschema) and the schemas as package data"
  ```
  (with the trailers)

---

### Task 2: Loading a family schema file, and the first family (demo-box)

**Files:**
- Create: `bimforge/author/spec_schema.py`
- Create: `bimforge/author/families/schemas/demo-box.yaml`
- Test: `bimforge/author/tests/test_spec_schema.py`

- [ ] **Step 1: Write the failing tests.** Create `bimforge/author/tests/test_spec_schema.py`:

  ```python
  """The spec's published schema (W.14): bimforge.author.spec_schema."""
  from __future__ import annotations

  import pytest

  from bimforge.author import spec_schema as ss


  def test_a_shipped_family_schema_loads():
      sch = ss.family_schema("demo-box")
      assert sch["type"] == "object"
      assert set(sch["required"]) == {"count", "size_ft", "depth_ft",
                                      "spacing_ft"}
      assert sch["additionalProperties"] is False
      # standalone: the shared definitions it refers to come with it
      assert "doc" in sch["$defs"]


  def test_a_family_with_no_schema_file_is_undeclared():
      assert ss.family_schema("no-such-family") is None
      assert ss.declared_families() >= {"demo-box"}


  def test_a_schema_file_must_name_its_own_family(tmp_path):
      bad = tmp_path / "demo-box.yaml"
      bad.write_text("family: other\nparams: {type: object}\n", "utf-8")
      with pytest.raises(ValueError, match="names family 'other'"):
          ss._read_schema_file(bad)


  def test_a_schema_file_has_only_its_known_sections(tmp_path):
      bad = tmp_path / "demo-box.yaml"
      bad.write_text("family: demo-box\nparams: {type: object}\nextra: 1\n",
                     "utf-8")
      with pytest.raises(ValueError, match="unknown sections"):
          ss._read_schema_file(bad)
  ```

- [ ] **Step 2: Run them to see them fail.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q`
  Expected: FAIL, `ModuleNotFoundError: No module named 'bimforge.author.spec_schema'`.

- [ ] **Step 3: Write `bimforge/author/families/schemas/demo-box.yaml`:**

  ```yaml
  # demo-box: N square footings on a line (families/demo_box.py).
  family: demo-box
  params:
    type: object
    required: [count, size_ft, depth_ft, spacing_ft]
    additionalProperties: false
    properties:
      notes: {$ref: "#/$defs/doc"}
      sheets: {$ref: "#/$defs/doc"}
      count: {type: integer, minimum: 1, description: number of footings}
      size_ft: {type: number, exclusiveMinimum: 0,
                description: "footing plan size, ft (square)"}
      depth_ft: {type: number, exclusiveMinimum: 0,
                 description: "footing depth, ft"}
      spacing_ft: {type: number, exclusiveMinimum: 0,
                   description: "centre-to-centre spacing along the line, ft"}
      stated_cy:
        type: number
        minimum: 0
        description: >-
          the plans' total concrete, CY, which the gate holds the model to
          (default: the model's own)
  ```

- [ ] **Step 4: Write the first part of `bimforge/author/spec_schema.py`:**

  ```python
  """The spec's published schema (W.14).

  A family's parameters are described by its schema file,
  `families/schemas/<family>.yaml`, with up to three sections:

      family: pipe-headwall
      params:     # JSON Schema (draft 2020-12) for the spec's params
      tables:     # JSON Schema for params.tables after load_spec's merge:
                  #   the rows the family reads, in no agency's values
      selectors:  # how a param picks a row, checked against the tables a
                  #   spec resolves (check_spec's second pass)

  A schema refers only to the shared definitions here (`#/$defs/<name>`,
  SHARED_DEFS), never to definitions of its own, so it can be embedded in
  the whole-spec schema unchanged. A third-party family may export
  PARAMS_SCHEMA, the same sections as a dict; a family with neither is
  undeclared: its params are an open object and check_spec says so.

  The agency is never in the schema: a table-driven family's valid values
  come from the tables pack a spec names (bimforge.caltrans), so the
  static schema describes the row format and check_spec's second pass
  holds each selector to the rows (`specialise` puts them in a schema for
  an agent that wants them).
  """
  from __future__ import annotations

  import copy
  from importlib.resources import files
  from pathlib import Path

  import yaml

  SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
  SECTIONS = ("family", "params", "tables", "selectors")
  #: documentation keys a closed params object still takes
  DOC_KEYS = ("notes", "sheets")

  _PACK_REF = r"^[a-z0-9_]+/([0-9]{4}/)?[a-z0-9_-]+$"
  SHARED_DEFS = {
      "doc": {"description": "documentation only: the family never reads it"},
      "tables_pack": {
          "description": "a packaged table, <pack>[/<edition>]/<table> "
                         "(caltrans/2025/d89-pipe-headwall), or a list of "
                         "them merged in order",
          "oneOf": [{"type": "string", "pattern": _PACK_REF},
                    {"type": "array", "minItems": 1,
                     "items": {"type": "string", "pattern": _PACK_REF}}]},
      "tables_file": {
          "type": "string", "minLength": 1,
          "description": "the project's own tables, relative to the spec, "
                         "merged over the packaged ones"},
      "line": {
          "type": "object",
          "description": "an alignment or profile: inline, or {ref: NAME} "
                         "into project.alignments (bimforge.author.alignment)"},
  }


  def _schemas_dir() -> Path:
      return Path(str(files("bimforge.author.families") / "schemas"))


  def _read_schema_file(path: Path) -> dict:
      """A family schema file, checked for its own shape."""
      doc = yaml.safe_load(Path(path).read_text("utf-8")) or {}
      name = Path(path).stem
      if doc.get("family") != name:
          raise ValueError(f"{Path(path).name}: names family "
                           f"{doc.get('family')!r}, not {name!r}")
      unknown = set(doc) - set(SECTIONS)
      if unknown:
          raise ValueError(f"{Path(path).name}: unknown sections "
                           f"{sorted(unknown)}; a schema file has "
                           f"{', '.join(SECTIONS)}")
      if not isinstance(doc.get("params"), dict):
          raise ValueError(f"{Path(path).name}: params must be a JSON Schema")
      return doc


  def _schema_doc(name: str, family_paths=()) -> dict | None:
      """The schema file of family `name`, or its builder's PARAMS_SCHEMA,
      or None (undeclared)."""
      path = _schemas_dir() / f"{name}.yaml"
      if path.is_file():
          return _read_schema_file(path)
      if family_paths is None:
          return None
      from bimforge.author.families import registry
      try:
          builder = registry.get(name, family_paths)
      except KeyError:
          return None
      doc = getattr(builder, "PARAMS_SCHEMA", None)
      if doc is None:
          import sys
          doc = getattr(sys.modules.get(builder.__module__), "PARAMS_SCHEMA",
                        None)
      return dict(doc, family=name) if doc else None


  def declared_families() -> set[str]:
      """The families a shipped schema file declares."""
      return {p.stem for p in _schemas_dir().glob("*.yaml")}


  def _standalone(schema: dict) -> dict:
      out = copy.deepcopy(schema)
      out.setdefault("$schema", SCHEMA_DIALECT)
      out["$defs"] = copy.deepcopy(SHARED_DEFS)
      return out


  def family_schema(name: str, family_paths=()) -> dict | None:
      """Family `name`'s params schema with the shared definitions it
      refers to, or None when the family declares none."""
      doc = _schema_doc(name, family_paths)
      return _standalone(doc["params"]) if doc else None


  def tables_schema(name: str, family_paths=()) -> dict | None:
      """The row format family `name` reads from params.tables, or None."""
      doc = _schema_doc(name, family_paths)
      return _standalone(doc["tables"]) if doc and doc.get("tables") else None


  def selectors(name: str, family_paths=()) -> list[dict]:
      """Family `name`'s selectors: [{param, table, rule, ...}]."""
      doc = _schema_doc(name, family_paths)
      return list((doc or {}).get("selectors") or [])
  ```

- [ ] **Step 5: Run the tests.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q`
  Expected: `4 passed`.

- [ ] **Step 6: Commit.**

  ```bash
  git add bimforge/author/spec_schema.py bimforge/author/families/schemas/demo-box.yaml bimforge/author/tests/test_spec_schema.py
  git commit -m "W.14: family schema files, and demo-box's"
  ```

---

### Task 3: The whole-spec schema

**Files:**
- Modify: `bimforge/author/spec_schema.py` (append)
- Test: `bimforge/author/tests/test_spec_schema.py` (append)

- [ ] **Step 1: Write the failing tests** (append):

  ```python
  def test_the_spec_schema_takes_the_registry_s_own_keys():
      from bimforge.author.emit_ifc import SWEEP_MODES
      from bimforge.author.families.registry import (OUTPUT_KEYS,
                                                     REQUIRED_SPEC_KEYS)
      sch = ss.spec_schema()
      assert sch["$schema"] == ss.SCHEMA_DIALECT
      assert set(sch["required"]) == set(REQUIRED_SPEC_KEYS)
      outs = sch["properties"]["outputs"]["properties"]
      assert set(OUTPUT_KEYS) <= set(outs)
      assert outs["ifc_sweeps"]["enum"] == list(SWEEP_MODES)


  def test_the_spec_schema_picks_params_by_family():
      sch = ss.spec_schema()
      assert "params/demo-box" in sch["$defs"]
      rule = next(r for r in sch["allOf"]
                  if r["if"]["properties"]["family"]["const"] == "demo-box")
      assert rule["then"]["properties"]["params"] == {
          "$ref": "#/$defs/params~1demo-box"}


  def test_the_gate_block_takes_every_mode():
      from bimforge.author.params_tracking import UNREAD_PARAM_MODES
      gate = ss.spec_schema()["properties"]["gate"]["properties"]
      assert gate["unread_params"]["enum"] == list(UNREAD_PARAM_MODES)
      assert gate["schema"]["enum"] == list(ss.SCHEMA_MODES)
  ```

- [ ] **Step 2: Run them to see them fail.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k "spec_schema or gate_block"`
  Expected: FAIL, `AttributeError: module 'bimforge.author.spec_schema' has no attribute 'spec_schema'`.

- [ ] **Step 3: Append to `spec_schema.py`:**

  ```python
  #: gate.schema: what est-bim build does with check_spec's problems
  SCHEMA_MODES = ("warn", "error", "off")


  def _str_or_null() -> dict:
      return {"type": ["string", "null"]}


  def _top_level() -> dict:
      """The spec's own keys, from the constants load_spec checks with."""
      from bimforge.author.emit_ifc import SWEEP_MODES
      from bimforge.author.families.registry import (OUTPUT_KEYS,
                                                     REQUIRED_SPEC_KEYS)
      from bimforge.author.gate import SOLID_BODY_MODES
      from bimforge.author.modified import MODIFIED_MODES
      from bimforge.author.params_tracking import UNREAD_PARAM_MODES
      outputs = {k: _str_or_null() for k in OUTPUT_KEYS}
      outputs.update({
          "ifc_allow_local": {"type": "boolean"},
          "ifc_sweeps": {"enum": list(SWEEP_MODES)},
          "ifc_instancing": {"type": "boolean"},
      })
      return {
          "type": "object",
          "required": list(REQUIRED_SPEC_KEYS),
          "additionalProperties": False,
          "properties": {
              "family": {"type": "string", "minLength": 1,
                         "description": "the family that builds this spec"},
              "params": {"type": "object",
                         "description": "the family's parameters"},
              "paycodes": {"type": "string", "minLength": 1,
                           "description": "the paycodes file, relative to "
                                          "the spec"},
              "outputs": {"type": "object", "additionalProperties": False,
                          "minProperties": 1, "properties": outputs},
              "project": {"type": "object",
                          "description": "bimforge.author.project."
                                         "ProjectContext.from_spec",
                          "properties": {
                              "name": {"type": "string"},
                              "epsg": {"type": "integer"},
                              "base": {"type": "array", "minItems": 2,
                                       "maxItems": 3,
                                       "items": {"type": "number"}},
                              "guid_ns": {"type": "string"},
                              "schema": {"enum": ["IFC4X3_ADD2", "IFC4"]},
                              "facility": {"type": "object"},
                              "alignments": {"type": "string"},
                              "vertical_datum": {"type": "string"}}},
              "ifc": {"type": "object", "additionalProperties": False,
                      "properties": {"sweeps": {"enum": list(SWEEP_MODES)}}},
              # a rule's part is a name or a mapping (spatial.parse_part);
              # SHARED_DEFS["spatial_part"] holds both forms (review of
              # Tasks 1-4: the string-only form failed 16 shipped specs)
              "spatial_parts": {"type": "array", "items": {
                  "type": "object", "required": ["match", "part"],
                  "additionalProperties": False,
                  "properties": {"match": {"type": "string", "minLength": 1},
                                 "ifc_class": {"type": "string"},
                                 "part": {"$ref": "#/$defs/spatial_part"}}}},
              "gate": {"type": "object", "additionalProperties": False,
                       "properties": {
                           "solid_bodies": {"enum": list(SOLID_BODY_MODES)},
                           "unread_params": {"enum": list(UNREAD_PARAM_MODES)},
                           "ignore": {"type": "array",
                                      "items": {"type": "string"}},
                           "modified": {"enum": list(MODIFIED_MODES)},
                           "schema": {"enum": list(SCHEMA_MODES)}}},
              "style_pack": {"type": "string", "minLength": 1},
              "ifc_surfaces": {"type": "object"},
              "bodies": {"type": "array", "items": {
                  "type": "object", "required": ["match", "body"]}},
              "placement": {"type": "object"},
              "terrain": {"type": "object",
                          "description": "bimforge.terrain.spec"},
              "conformance": {"type": "object",
                              "description": "read by the conformance "
                                             "suite only"},
              "notes": {"$ref": "#/$defs/doc"},
          },
      }


  def spec_schema(families=None) -> dict:
      """The whole-spec schema: the top-level keys, and each declared
      family's params (`families`: names; default every shipped schema)."""
      names = sorted(declared_families() if families is None else families)
      out = {"$schema": SCHEMA_DIALECT,
             "$id": "https://bimforge.dev/spec.schema.json",
             "title": "bimforge build spec",
             **_top_level(),
             "$defs": copy.deepcopy(SHARED_DEFS),
             "allOf": []}
      for name in names:
          doc = _schema_doc(name, None)
          if doc is None:
              continue
          out["$defs"][f"params/{name}"] = copy.deepcopy(doc["params"])
          out["allOf"].append({
              "if": {"properties": {"family": {"const": name}},
                     "required": ["family"]},
              "then": {"properties": {"params": {
                  "$ref": f"#/$defs/params~1{name}"}}}})
      return out
  ```

  Note: `~1` is JSON Pointer's escape for `/`, so `#/$defs/params~1demo-box` points at the `$defs` key `params/demo-box`.

- [ ] **Step 4: Run the tests.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q`
  Expected: `7 passed`.

- [ ] **Step 5: Commit.** `git commit -am "W.14: the whole-spec schema from the registry's constants"` (with the trailers; `git add` is not needed, both files are tracked).

---

### Task 4: `check_spec`, the static pass

**Files:**
- Modify: `bimforge/author/spec_schema.py` (append)
- Test: `bimforge/author/tests/test_spec_schema.py` (append)

- [ ] **Step 1: Write the failing tests** (append). They write a spec beside a copy of the demo-box example's paycodes:

  ```python
  import shutil
  from importlib.resources import files

  import yaml

  jsonschema = pytest.importorskip("jsonschema")

  EXAMPLES = Path(str(files("bimforge.author") / "examples"))


  def _demo_spec(tmp_path, **params_override):
      doc = yaml.safe_load((EXAMPLES / "demo-box.spec.yaml")
                           .read_text("utf-8"))
      doc["params"].update(params_override)
      shutil.copy(EXAMPLES / "demo-box.paycodes.yaml", tmp_path)
      path = tmp_path / "demo-box.spec.yaml"
      path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
      return path


  def test_the_demo_box_example_is_clean(tmp_path):
      assert ss.check_spec(_demo_spec(tmp_path)) == []


  def test_a_misspelt_parameter_is_named_by_its_path(tmp_path):
      probs = ss.check_spec(_demo_spec(tmp_path, spacng_ft=20.0))
      assert [(p.path, p.layer) for p in probs] == [("params", "schema")]
      assert "spacng_ft" in probs[0].message


  def test_a_wrong_type_is_named_by_its_path(tmp_path):
      probs = ss.check_spec(_demo_spec(tmp_path, count="two"))
      assert [p.path for p in probs] == ["params.count"]


  def test_a_missing_required_parameter(tmp_path):
      path = _demo_spec(tmp_path)
      doc = yaml.safe_load(path.read_text("utf-8"))
      del doc["params"]["depth_ft"]
      path.write_text(yaml.safe_dump(doc), "utf-8")
      probs = ss.check_spec(path)
      assert len(probs) == 1 and "depth_ft" in probs[0].message


  def test_an_unknown_top_level_key(tmp_path):
      path = _demo_spec(tmp_path)
      doc = yaml.safe_load(path.read_text("utf-8"))
      doc["outptus"] = {}
      path.write_text(yaml.safe_dump(doc), "utf-8")
      assert [p.path for p in ss.check_spec(path)] == ["(spec)"]


  def test_an_undeclared_family_is_a_notice_not_a_problem(tmp_path,
                                                          monkeypatch):
      monkeypatch.setattr(ss, "_schema_doc", lambda name, fp=(): None)
      probs = ss.check_spec(_demo_spec(tmp_path))
      assert [(p.layer, p.path) for p in probs] == [("notice", "family")]
      assert not ss.failing(probs)
  ```

  Add `from pathlib import Path` to the test module's imports.

- [ ] **Step 2: Run them to see them fail.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k "clean or misspelt or wrong_type or missing_required or unknown_top or undeclared"`
  Expected: FAIL, `AttributeError: ... has no attribute 'check_spec'`.

- [ ] **Step 3: Append to `spec_schema.py`:**

  ```python
  from dataclasses import dataclass


  @dataclass(frozen=True)
  class Problem:
      """One thing check_spec found. `layer`: schema (the static schema),
      tables (a selector against the resolved tables), notice (not a
      failure: an undeclared family)."""
      path: str
      message: str
      layer: str = "schema"

      def line(self) -> str:
          return f"{self.layer}: {self.path}: {self.message}"


  def failing(problems) -> list[Problem]:
      return [p for p in problems if p.layer != "notice"]


  def _spec_path(parts) -> str:
      """jsonschema's absolute_path as a spec path: params.headwalls[2].x"""
      out = ""
      for part in parts:
          out += f"[{part}]" if isinstance(part, int) else (
              f".{part}" if out else str(part))
      return out or "(spec)"


  def _require_jsonschema():
      try:
          import jsonschema
      except ImportError:
          raise ImportError("checking a spec needs jsonschema: "
                            "pip install bimforge[schema]") from None
      return jsonschema


  def _static(doc: dict, family_paths) -> list[Problem]:
      jsonschema = _require_jsonschema()
      name = doc.get("family") if isinstance(doc, dict) else None
      declared = isinstance(name, str) and _schema_doc(name, family_paths)
      families = [name] if declared else []
      schema = spec_schema(families)
      if declared and family_paths and name not in declared_families():
          # a third-party PARAMS_SCHEMA: embed it as the shipped ones are
          schema["$defs"][f"params/{name}"] = copy.deepcopy(declared["params"])
          schema["allOf"] = [{
              "if": {"properties": {"family": {"const": name}}},
              "then": {"properties": {"params": {
                  "$ref": f"#/$defs/params~1{name}"}}}}]
      validator = jsonschema.Draft202012Validator(schema)
      out = [Problem(_spec_path(e.absolute_path), e.message)
             for e in sorted(validator.iter_errors(doc),
                             key=lambda e: list(map(str, e.absolute_path)))]
      if isinstance(name, str) and not declared:
          out.append(Problem("family", f"{name!r} declares no schema: its "
                                       f"params are not checked", "notice"))
      return out


  def check_spec(path, family_paths=()) -> list[Problem]:
      """The spec at `path` against its schema, then (only when that is
      clean) each selector against the tables the spec resolves."""
      path = Path(path)
      doc = yaml.safe_load(path.read_text("utf-8")) or {}
      problems = _static(doc, family_paths)
      if failing(problems):
          return problems
      return problems + _selectors_pass(path, doc, family_paths)


  def _selectors_pass(path: Path, doc: dict, family_paths) -> list[Problem]:
      return []      # Task 5
  ```

  Move the `from dataclasses import dataclass` import up to the module's import block.

- [ ] **Step 4: Run the tests.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q`
  Expected: `13 passed`. If `test_a_misspelt_parameter_is_named_by_its_path` reports the path as `params.spacng_ft`, that is wrong: an `additionalProperties` error sits on the object (`params`), and the message names the key. Fix the test only if jsonschema's version reports differently, and say so in the commit.

- [ ] **Step 5: Commit.** `git commit -am "W.14: check_spec, the static pass, problems by spec path"`

---

### Amendment (2026-11-28): chained selectors

Read before Task 5. **This replaces the selector format and the selector code in Tasks 5, 11 and 15.** Where those tasks show `{param, table, rule, keys}` selectors, `_check_selector` or `_values_at`, use this instead. Their tests stand, with their expected messages adjusted to the new wording.

Why: a row is chosen in steps, not by one parameter.
- **D80/D81 box culvert** (`box_section.BoxCulvertSection`): `cells` picks the group (1 single, 2 double); `span_ft` and `height_ft` together pick the smallest `SxH` box covering both; `earth_cover_ft` then picks the smallest cover band of that box covering it.
- **B3** (`alignment.WallSection`): `wall_type` picks the table (`1` → `type_1_case_1`, `1a` → `type_1a_case_1`, `5` → `type_5_case_1`, `6a`/`6b` → `type_6a_case_1`/`type_6b_case_1`; Case 1 only); each `design_h_segments[].H_ft` rounds up within its `table` with a 0.5 ft grace.
- **D89**: one step, `design_h_ft` rounds up within `headwall`.

**Format.** A selector is per item, a list of steps that walk down the merged tables:

```yaml
selectors:
  - each: "culverts[]"            # the items a row is chosen for ("" = params itself)
    steps:
      - group: cells              # the param's value names the next key
        map: {1: single, 2: double}   # optional: value -> key; else format
      - round_up: [span_ft, height_ft]  # one param, or several matched to a compound key
        keys: size                # how a key reads as numbers: number, feet_inches, size (SxH)
      - into: covers              # a fixed key
      - round_up: earth_cover_ft
        keys: number
        # min: <from the sheets, if they set one>  (optional lower bound)
```

**Steps.**
- `into: KEY`: descend into `KEY`. If it is missing, report "no KEY in <what>".
- `group: PARAM` with optional `map:` or `format:` (default `"{}"`): the item's value of `PARAM`, mapped or formatted, names the next key. A value is matched to a `map:` key as `str(v).strip().lower() == str(k).lower()`, as `WallSection` normalises `wall_type`, so `1`, `"1"` and `1A` all work. Optional `cast: int` (the only cast) is applied to the value first, as `BoxCulvertSection` does `int(cells)`, so `1.0` selects `single`; B3 does not cast, since the build refuses `wall_type: 1.0`. Missing: "PARAM X has no table (tables: ...)".
- `round_up: PARAM | [PARAMS]`, `keys:`, optional `grace:` (added to each key value), `min:` and `keys_unique: true`: among the current level's keys, the smallest that covers every value. `size` keys compare pairwise, (s, h), as `BoxCulvertSection._lookup` does; when no size covers the pair: "no tabulated size in <where> covers SxH (<param paths>)". `keys_unique: true` means two keys that read as one value are a problem, as the build refuses them (`BoxCulvertSection._cover_row` takes a row under its key as written, so a quoted `"10"` is a key, but `10` beside `"10"` is one cover tabulated twice, which it refuses; #138): "<where>: keys 10 and '10' are one row; the build refuses a value tabulated twice (keep one)". (An earlier draft had `keys_typed: true`, refusing a quoted key, when the build crashed on one; #138 fixed the build and the option went.) `PARAM` may name a list inside the item (`design_h_segments[].H_ft`): every value is checked and the step does not descend (it must be the last step). Past the largest key: "<path>: X is past the last row of <where> (N)". Below `min`: "<path>: X is below the minimum N".
- A path in a message is the spec path of the item's param (`params.culverts[1].earth_cover_ft`).

**Specialise (Task 15).** Only a selector whose steps are all `into`, plus one final single-param `round_up`, gives that param a `maximum`. Any other selector adds a description line naming the tables it is checked against. A pairwise or grouped bound cannot be put in a static schema honestly.

**The selectors for the three families**, to be written in their tasks:

```yaml
# pipe-headwall (Task 5)
selectors:
  - each: "headwalls[]"
    steps:
      - into: headwall
      - {round_up: design_h_ft, keys: feet_inches}
# box-culvert (Task 9)
selectors:
  - each: "culverts[]"
    steps:
      - {group: cells, map: {1: single, 2: double}, cast: int}
      - {round_up: [span_ft, height_ft], keys: size}
      - into: covers
      # the 2025 D80/D81 sheets set no minimum cover for the cast-in-place
      # box ("For boxes with span or height or cover greater than those
      # shown in tables, a special design is required"); min: 0 refuses a
      # negative cover, which the build accepts
      - {round_up: earth_cover_ft, keys: number, keys_unique: true, min: 0}
# standard-plan, B3 (Task 11): Case 1 only, said in the schema's description
selectors:
  - each: "walls[]"
    steps:
      - group: wall_type
        map: {"1": type_1_case_1, "1a": type_1a_case_1, "5": type_5_case_1,
              "6a": type_6a_case_1, "6b": type_6b_case_1}
      - into: table
      - {round_up: "design_h_segments[].H_ft", keys: number, grace: 0.5}
      # the build applies the 6-in grace to every type, Type 6 included,
      # though B3-7A/B cap Type 6 at Design H 6'-0" with no grace note; the
      # selector mirrors the build until that is fixed (roadmap row P.13)
```

Also in Task 5, from the Tasks 1-4 review: the top-level `project` schema gets `"required": ["name", "guid_ns"]`, since `ProjectContext.from_spec` raises without them, with a negative test that leaves out `guid_ns`. And `_static` calls `registry.available(family_paths)` once and uses it for both the unknown-family check and its message.

### Task 5: The selectors pass, and the first table-driven family (pipe-headwall)

**Files:**
- Create: `bimforge/author/families/schemas/pipe-headwall.yaml`
- Modify: `bimforge/author/spec_schema.py` (replace `_selectors_pass`, add rules)
- Test: `bimforge/author/tests/test_spec_schema.py` (append)

- [ ] **Step 1: Write `bimforge/author/families/schemas/pipe-headwall.yaml`.** Its reads are in `families/pipe_headwall.py:52-60,135-150` and `headwall_section.py:23-50`:

  ```yaml
  # pipe-headwall: D89-type straight and L headwalls (families/pipe_headwall.py).
  # The rows come from a tables pack (caltrans/2025/d89-pipe-headwall) or
  # the project's tables_file; nothing here is an agency's value.
  family: pipe-headwall
  params:
    type: object
    required: [headwalls]
    anyOf:
      - required: [tables_pack]
      - required: [tables_file]
      - required: [tables]
    additionalProperties: false
    properties:
      notes: {$ref: "#/$defs/doc"}
      sheets: {$ref: "#/$defs/doc"}
      tables_pack: {$ref: "#/$defs/tables_pack"}
      tables_file: {$ref: "#/$defs/tables_file"}
      tables: {type: object, description: "inline tables, the row format below"}
      headwalls:
        type: array
        minItems: 1
        items:
          type: object
          required: [name, design_h_ft, length_ft]
          additionalProperties: false
          properties:
            name: {type: string, minLength: 1}
            form: {enum: [straight, L, l], default: straight}
            design_h_ft: {type: number, exclusiveMinimum: 0,
                          description: "design H, ft: the row is the smallest tabulated H that covers it"}
            length_ft: {type: number, exclusiveMinimum: 0}
            return_len_ft: {type: number, exclusiveMinimum: 0,
                            description: "an L headwall's return leg, ft"}
            openings:
              type: array
              items:
                type: object
                required: [shape, center_ft]
                additionalProperties: false
                properties:
                  shape: {enum: [circular, cmp_arch]}
                  center_ft: {type: number, description: "along the wall, ft"}
                  dia_ft: {type: number, exclusiveMinimum: 0}
                  span_ft: {type: number, exclusiveMinimum: 0}
                  rise_ft: {type: number, exclusiveMinimum: 0}
                  invert_z_ft: {type: number}
                  center_z_ft: {type: number}
                allOf:
                  - if: {properties: {shape: {const: circular}}}
                    then: {required: [dia_ft]}
                  - if: {properties: {shape: {const: cmp_arch}}}
                    then: {required: [span_ft, rise_ft]}
  tables:
    type: object
    required: [headwall]
    properties:
      headwall:
        type: object
        minProperties: 1
        propertyNames: {pattern: "^[0-9]+-[0-9]{1,2}$",
                        description: "design H, feet-inches (3-11)"}
        additionalProperties:
          type: object
          required: [T_ft, W_ft, C_ft, B_ft, F_ft, c, d, conc_cy_lf, reinf_lb_lf]
          properties:
            T_ft: {type: number, exclusiveMinimum: 0}
            W_ft: {type: number, exclusiveMinimum: 0}
            C_ft: {type: number, minimum: 0}
            B_ft: {type: number, exclusiveMinimum: 0}
            F_ft: {type: number, exclusiveMinimum: 0}
            c: {type: string, description: "bar mark c, size@spacing"}
            d: {type: string, description: "bar mark d, size@spacing"}
            conc_cy_lf: {type: number, exclusiveMinimum: 0}
            reinf_lb_lf: {type: number, minimum: 0}
  selectors:
    - param: "headwalls[].design_h_ft"
      table: headwall
      rule: round_up
      keys: feet_inches
  ```

  Before going on, check the D89 table file's keys match `propertyNames`: `python -c "import yaml;print(list(yaml.safe_load(open('bimforge/caltrans/tables/2025/caltrans-d89-pipe-headwall.yaml'))['headwall'])[:5])"`. If any key is not `F-I`, widen the pattern to what the file has and note why in a comment.

- [ ] **Step 2: Write the failing tests** (append):

  ```python
  def _pipe_headwall_spec(tmp_path, h=None, pack=None):
      for f in ("caltrans-pipe-headwall.spec.yaml",
                "caltrans-pipe-headwall.paycodes.yaml",
                "caltrans-pipe-headwall-tables.example.yaml"):
          shutil.copy(EXAMPLES / f, tmp_path)
      path = tmp_path / "caltrans-pipe-headwall.spec.yaml"
      doc = yaml.safe_load(path.read_text("utf-8"))
      if h is not None:
          doc["params"]["headwalls"][1]["design_h_ft"] = h
      if pack is not None:
          doc["params"].pop("tables_file", None)
          doc["params"]["tables_pack"] = pack
      path.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
      return path


  def test_the_pipe_headwall_example_is_clean(tmp_path):
      assert ss.check_spec(_pipe_headwall_spec(tmp_path)) == []


  def test_a_design_h_past_the_last_row_is_a_tables_problem(tmp_path):
      probs = ss.check_spec(_pipe_headwall_spec(tmp_path, h=40.0))
      assert [(p.layer, p.path) for p in probs] == [
          ("tables", "params.headwalls[1].design_h_ft")]
      assert "past the last row" in probs[0].message


  def test_the_packaged_table_is_read_as_the_build_reads_it(tmp_path):
      path = _pipe_headwall_spec(tmp_path,
                                 pack="caltrans/2025/d89-pipe-headwall")
      assert ss.check_spec(path) == []


  def test_a_pack_that_is_not_installed(tmp_path):
      path = _pipe_headwall_spec(tmp_path, pack="caltrans/1999/d89-pipe-headwall")
      probs = ss.check_spec(path)
      assert [p.layer for p in probs] == ["tables"]


  def test_feet_inches_keys():
      assert ss._key_value("3-11", "feet_inches") == pytest.approx(3 + 11 / 12)
      assert ss._key_value("12", "number") == 12.0
  ```

- [ ] **Step 3: Run them to see them fail.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k "pipe_headwall or past_the_last or packaged or not_installed or feet_inches"`
  Expected: `test_a_design_h_past_the_last_row...` FAILS (no tables problem reported), `test_feet_inches_keys` FAILS (`_key_value` missing), `test_a_pack_that_is_not_installed` FAILS.

- [ ] **Step 4: Replace `_selectors_pass` and add the rules:**

  ```python
  #: how a selector's keys read as numbers
  def _key_value(key, keys: str) -> float:
      if keys == "feet_inches":
          ft, _, inch = str(key).partition("-")
          return float(ft) + (float(inch) / 12.0 if inch else 0.0)
      if keys == "number":
          return float(key)
      raise ValueError(f"unknown selector keys {keys!r}")


  def _values_at(params, dotted: str):
      """(spec path, value) for every value `dotted` names in params:
      `headwalls[].design_h_ft` walks every headwall."""
      found = [("params", params)]
      for part in dotted.split("."):
          many = part.endswith("[]")
          key = part[:-2] if many else part
          nxt = []
          for where, node in found:
              if not isinstance(node, dict) or key not in node:
                  continue
              val = node[key]
              if many and isinstance(val, list):
                  nxt += [(f"{where}.{key}[{i}]", v) for i, v in enumerate(val)]
              elif not many:
                  nxt.append((f"{where}.{key}", val))
          found = nxt
      return found


  def _check_selector(sel: dict, params: dict, tables: dict, label: str):
      rule = sel.get("rule")
      group = tables.get(sel["table"])
      if not isinstance(group, dict) or not group:
          return [Problem(f"params.tables.{sel['table']}",
                          f"no {sel['table']!r} rows in {label}", "tables")]
      out = []
      for where, value in _values_at(params, sel["param"]):
          if rule == "round_up":
              keys = sel.get("keys", "number")
              top = max(_key_value(k, keys) for k in group)
              grace = float(sel.get("grace", 0.0))
              if float(value) > top + grace + 1e-9:
                  out.append(Problem(where, f"{value} is past the last row "
                                     f"of {sel['table']} ({top:g}) in {label}",
                                     "tables"))
          elif rule == "key":
              key = sel.get("format", "{}").format(value)
              if key not in group:
                  out.append(Problem(where, f"{value!r} has no row in "
                                     f"{sel['table']} of {label} (rows: "
                                     f"{', '.join(map(str, group))})",
                                     "tables"))
          else:
              raise ValueError(f"selector {sel['param']}: unknown rule "
                               f"{rule!r} (round_up, key)")
      return out


  def _selectors_pass(path: Path, doc: dict, family_paths) -> list[Problem]:
      """Each selector against the tables load_spec resolves: the error a
      build would meet at the family, found before it."""
      sels = selectors(doc["family"], family_paths)
      if not sels and not tables_schema(doc["family"], family_paths):
          return []       # nothing to hold the tables to
      from bimforge.author.families.registry import load_spec
      raw = doc.get("params") or {}
      try:
          spec = load_spec(path)
      except ValueError as exc:
          return [Problem("params.tables_pack" if raw.get("tables_pack")
                          else "params.tables_file", str(exc), "tables")]
      tables = (spec.get("params") or {}).get("tables") or {}
      out = []
      tschema = tables_schema(doc["family"], family_paths)
      if tschema:
          jsonschema = _require_jsonschema()
          for e in jsonschema.Draft202012Validator(tschema).iter_errors(tables):
              out.append(Problem(_spec_path(["params", "tables",
                                             *e.absolute_path]),
                                 e.message, "tables"))
          if out:
              return out
      label = spec.get("_tables_standard") or "the spec's tables"
      for sel in sels:
          out += _check_selector(sel, raw, tables, label)
      return out
  ```

  `_values_at` reads `raw` (the params as written), so the spec path it reports is the author's. `load_spec` mutates nothing on disk.

- [ ] **Step 5: Run the tests.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q`
  Expected: `18 passed`. If `test_a_pack_that_is_not_installed` fails because `load_spec` raises `KeyError` rather than `ValueError` for an unknown edition, catch `(ValueError, KeyError)` in `_selectors_pass`.

- [ ] **Step 6: Commit.** `git add bimforge/author/families/schemas/pipe-headwall.yaml && git commit -am "W.14: selectors against the resolved tables; pipe-headwall's schema"`

---

### Task 6: Declared paths, and the specs-and-reads test

**Files:**
- Modify: `bimforge/author/spec_schema.py` (append `declared`)
- Create: `bimforge/author/tests/test_spec_schema_families.py`
- Modify: `bimforge/author/tests/test_spec_schema.py` (append)

- [ ] **Step 1: Write the failing unit test** (append to `test_spec_schema.py`):

  ```python
  def test_declared_walks_objects_arrays_and_open_refs():
      sch = ss.family_schema("pipe-headwall")
      assert ss.declared(sch, "headwalls[0].openings[1].dia_ft")
      assert ss.declared(sch, "headwalls[3].form")
      assert not ss.declared(sch, "headwalls[0].colour")
      assert not ss.declared(sch, "skew_deg")
      assert ss.declared(sch, "tables.headwall.3-11.T_ft")   # open object
  ```

- [ ] **Step 2: Append `declared` to `spec_schema.py`:**

  ```python
  import re

  _TOKEN = re.compile(r"\[\d+\]|[^.\[\]]+")


  def _resolve(node: dict, root: dict) -> dict:
      while isinstance(node, dict) and "$ref" in node:
          ref = node["$ref"]
          if not ref.startswith("#/$defs/"):
              return {}
          node = root["$defs"][ref[len("#/$defs/"):].replace("~1", "/")]
      return node


  def declared(schema: dict, read_path: str) -> bool:
      """Whether a params read (a TrackedParams path such as
      `headwalls[0].openings[1].dia_ft`) is one the schema declares. An
      object with no `additionalProperties: false` declares everything
      under it."""
      def walk(node, tokens):
          node = _resolve(node, schema)
          if not tokens:
              return True
          if node is True or node == {}:
              return True
          for key in ("anyOf", "oneOf", "allOf"):
              if any(walk(b, tokens) for b in node.get(key, [])
                     if "properties" in b or "items" in b):
                  return True
          tok, rest = tokens[0], tokens[1:]
          if tok.startswith("["):
              items = node.get("items")
              return items is None or walk(items, rest)
          props = node.get("properties") or {}
          if tok in props:
              return walk(props[tok], rest)
          extra = node.get("additionalProperties", True)
          return extra is not False and walk(extra if isinstance(extra, dict)
                                             else {}, rest)
      return walk(schema, _TOKEN.findall(read_path))
  ```

- [ ] **Step 3: Run the unit test.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k declared`
  Expected: PASS.

- [ ] **Step 4: Write `bimforge/author/tests/test_spec_schema_families.py`:**

  ```python
  """Every family's schema is true to the family (W.14): each example and
  conformance spec passes check_spec, every parameter a family reads while
  building them is declared, and every packaged table fits the row format
  of the family that reads it."""
  from __future__ import annotations

  from importlib.resources import files
  from pathlib import Path

  import pytest
  import yaml

  pytest.importorskip("jsonschema")

  from bimforge.author import spec_schema as ss  # noqa: E402

  EXAMPLES = Path(str(files("bimforge.author") / "examples"))
  CONFORMANCE = (Path(__file__).resolve().parents[2] / "bim" / "tests"
                 / "conformance_specs")
  SPECS = sorted([*EXAMPLES.glob("*.spec.yaml"),
                  *CONFORMANCE.glob("*.spec.yaml")], key=lambda p: p.name)
  #: shipped families whose schema is PR 2's (the largest two); this set
  #: only shrinks
  PENDING = {"bridge-standard", "road-corridor"}


  def _family(path: Path) -> str:
      return yaml.safe_load(path.read_text("utf-8"))["family"]


  def test_every_shipped_family_has_a_schema_and_no_schema_is_stray():
      from bimforge.author.families.registry import _shipped
      shipped = set(_shipped())
      assert ss.declared_families() <= shipped, (
          f"schema files for no family: {ss.declared_families() - shipped}")
      missing = shipped - ss.declared_families() - PENDING
      assert not missing, f"families with no schema file: {sorted(missing)}"
      assert not PENDING & ss.declared_families(), (
          f"declared now, so take them out of PENDING: "
          f"{sorted(PENDING & ss.declared_families())}")


  @pytest.mark.parametrize("spec", SPECS, ids=lambda p: p.stem)
  def test_a_spec_passes_check_spec(spec):
      if _family(spec) in PENDING:
          pytest.skip(f"{_family(spec)}: its schema is PR 2's")
      problems = ss.check_spec(spec)
      assert not problems, "\n".join(p.line() for p in problems)


  def _reads(spec: Path) -> set[str]:
      """Every params path the family reads building `spec` (its model only:
      no gate, no emitter)."""
      from bimforge.author.families.registry import (get, load_spec,
                                                     spec_alignments,
                                                     spec_params)
      from bimforge.author.params_tracking import TrackedParams
      from bimforge.author.project import ProjectContext
      loaded = load_spec(spec)
      if loaded.get("terrain"):
          pytest.skip("a terrain: block: its reads need the terrain fetch")
      ctx = ProjectContext.from_spec(loaded["project"])
      tracked = TrackedParams(spec_params(loaded, spec_alignments(loaded)))
      get(loaded["family"])(tracked, ctx)
      return tracked.seen()


  @pytest.mark.parametrize("spec", SPECS, ids=lambda p: p.stem)
  def test_every_parameter_a_family_reads_is_declared(spec):
      name = _family(spec)
      if name in PENDING:
          pytest.skip(f"{name}: its schema is PR 2's")
      schema = ss.family_schema(name)
      undeclared = sorted(p for p in _reads(spec)
                          if not p.startswith("tables")
                          and not ss.declared(schema, p))
      assert not undeclared, (f"{name} reads parameters its schema does not "
                              f"declare: {undeclared}")
  ```

  `tables.*` reads are left out: those rows are held to the `tables` section by `check_spec` and by Task 7's test.

- [ ] **Step 5: Run it.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema_families.py -q`
  Expected: `test_every_shipped_family_has_a_schema...` FAILS listing the families still to do (`approach-slab`, `box-culvert`, ...); the parametrized tests pass for demo-box and pipe-headwall specs and fail for the rest with "declares no schema" notices. That is the to-do list for Tasks 9 to 13. If a demo-box or pipe-headwall case fails, fix that schema now.

- [ ] **Step 6: Commit** (red for the undone families is expected; mark it):

  ```bash
  git add bimforge/author/tests/test_spec_schema_families.py
  git commit -am "W.14: declared paths; every spec checked, every read declared (red until Tasks 9-13)"
  ```

---

### Task 7: Which family reads each packaged table

**Files:**
- Modify: `bimforge/caltrans/__init__.py` (after `EDITION`)
- Modify: `bimforge/author/tests/test_spec_schema_families.py` (append)

- [ ] **Step 1: Write the failing test** (append):

  ```python
  def _packs():
      from bimforge import caltrans
      return [(ed, table) for ed, tables in caltrans.EDITIONS.items()
              for table in tables]


  @pytest.mark.parametrize("edition, table", _packs(),
                           ids=lambda v: str(v))
  def test_every_packaged_table_fits_its_family_s_rows(edition, table):
      import jsonschema
      from bimforge import caltrans
      family = caltrans.FAMILIES[table]
      if family in PENDING:
          pytest.skip(f"{family}: its schema is PR 2's")
      schema = ss.tables_schema(family)
      assert schema, f"{family} reads {table} but its schema has no tables:"
      errors = list(jsonschema.Draft202012Validator(schema).iter_errors(
          caltrans.load_table(table, edition)))
      assert not errors, [f"{list(e.absolute_path)}: {e.message}"
                          for e in errors[:10]]
  ```

- [ ] **Step 2: Run it to see it fail.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema_families.py -q -k packaged`
  Expected: FAIL, `AttributeError: module 'bimforge.caltrans' has no attribute 'FAMILIES'`.

- [ ] **Step 3: Add to `bimforge/caltrans/__init__.py`**, after `EDITION = "2025"`:

  ```python
  #: the family that reads each table (its schema's `tables:` section is
  #: the row format the table is held to, bimforge.author.spec_schema)
  FAMILIES: dict[str, str] = {
      "b3-retaining-wall": "standard-plan",
      "d80-box-culvert": "box-culvert",
      "d84-wingwall": "culvert-wingwall",
      "d89-pipe-headwall": "pipe-headwall",
      "d90-headwall": "culvert-headwall",
  }
  ```

  Check each mapping against `DEFAULT_TABLES_PACKS` in `registry.py` and the `tables_pack:` lines in `bimforge/author/examples/*.spec.yaml` and `bimforge/caltrans/tests/test_pack.py`. Correct any that differ before going on.

- [ ] **Step 4: Run it.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema_families.py -q -k packaged`
  Expected: `d89-pipe-headwall` PASSES; the others fail with "its schema has no tables:" until their family's task.

- [ ] **Step 5: Commit.** `git commit -am "W.14: caltrans.FAMILIES, and every packaged table held to its family's rows"`

---

### Task 8: The drafting tool

**Files:**
- Create: `scripts/draft_family_schema.py`

This is a tool for writing Tasks 9 to 13's schemas, not a source of truth: it proposes a skeleton from what the family reads on its specs, and the schema is then written by hand from the family's code.

- [ ] **Step 1: Write `scripts/draft_family_schema.py`:**

  ```python
  """Draft a family schema from what the family reads on its specs (W.14).

      python scripts/draft_family_schema.py culvert-headwall

  Builds each example and conformance spec of the family with tracked
  params and prints a YAML skeleton: every key read, with the JSON type of
  the values seen and which keys every item carried (a guess at
  `required`). Write the real schema from the family's code; this only
  makes sure nothing read is forgotten.
  """
  from __future__ import annotations

  import sys
  from collections import defaultdict
  from importlib.resources import files
  from pathlib import Path

  import yaml

  ROOT = Path(__file__).resolve().parents[1]
  sys.path.insert(0, str(ROOT))

  from bimforge.author.families.registry import (  # noqa: E402
      get, load_spec, spec_alignments, spec_params)
  from bimforge.author.params_tracking import TrackedParams  # noqa: E402
  from bimforge.author.project import ProjectContext  # noqa: E402

  JSON = {bool: "boolean", int: "integer", float: "number", str: "string",
          list: "array", dict: "object", type(None): "null"}


  def _specs(family: str):
      dirs = [Path(str(files("bimforge.author") / "examples")),
              ROOT / "bimforge" / "bim" / "tests" / "conformance_specs"]
      for d in dirs:
          for p in sorted(d.glob("*.spec.yaml")):
              if yaml.safe_load(p.read_text("utf-8")).get("family") == family:
                  yield p


  def _value(params, path):
      node = params
      for tok in path.replace("[", ".[").split("."):
          if not tok:
              continue
          node = node[int(tok[1:-1])] if tok.startswith("[") else node[tok]
      return node


  def main(family: str) -> int:
      types = defaultdict(set)
      for spec in _specs(family):
          loaded = load_spec(spec)
          raw = spec_params(loaded, spec_alignments(loaded))
          tracked = TrackedParams(raw)
          get(family)(tracked, ProjectContext.from_spec(loaded["project"]))
          for path in tracked.seen():
              if path.startswith("tables"):
                  continue
              shape = "".join("[]" if t.startswith("[") else f".{t}"
                              for t in path.replace("[", ".[").split(".")
                              if t).lstrip(".")
              types[shape].add(JSON[type(_value(raw, path))])
          print(f"# read on {spec.name}", file=sys.stderr)
      for shape in sorted(types):
          print(f"{shape}: {sorted(types[shape])}")
      return 0


  if __name__ == "__main__":
      sys.exit(main(sys.argv[1]))
  ```

- [ ] **Step 2: Try it on a done family.**

  Run: `python scripts/draft_family_schema.py pipe-headwall`
  Expected: lines such as `headwalls[].design_h_ft: ['number']`, `headwalls[].openings[].shape: ['string']`. Every line's key is in `pipe-headwall.yaml`.

- [ ] **Step 3: Commit.** `git add scripts/draft_family_schema.py && git commit -m "W.14: a tool that drafts a family schema from its tracked reads"`

---

### Tasks 9 to 13: The remaining PR 1 families

Each family is its own commit. The procedure is the same for every one; what differs is listed per task.

**For each family `F`:**

- [ ] **Step 1: Draft.** `python scripts/draft_family_schema.py F > %TEMP%\F.draft.txt`
- [ ] **Step 2: Read the family.** Open `bimforge/author/families/<module>.py`: its docstring (the params it documents), its `REQUIRED` tuple (the schema's `required`), every `params[...]`/`params.get(...)`, and the helpers it hands params to (listed per task below). Defaults in `.get(key, default)` become `default:`; anything compared against string literals becomes an `enum`.
- [ ] **Step 3: Write `bimforge/author/families/schemas/F.yaml`** in the form of `pipe-headwall.yaml`:
  - `family: F`; `params:` closed (`additionalProperties: false`) at every object level the family reads key by key, with `notes` and `sheets` as `{$ref: "#/$defs/doc"}` at the top;
  - `required:` the family's `REQUIRED`, but for table-driven families `tables` is replaced by the `anyOf` of `tables_pack` / `tables_file` / `tables` (as in pipe-headwall);
  - an alignment or profile param is `{$ref: "#/$defs/line"}`;
  - units in `description` (the `_ft`, `_in`, `_deg` suffixes say which);
  - table-driven: a `tables:` section for the row format the family's section class reads, and `selectors:` for each lookup (`rule: round_up` with `keys:` and `grace:` for a table keyed by size; `rule: key` with `format:` for a table chosen by name).
- [ ] **Step 4: Test.** `python -m pytest bimforge/author/tests/test_spec_schema_families.py -q -k "F or packaged"` (replace `F` by a substring of the family's spec names). Every case for `F`'s specs passes: they are clean, and every read is declared. A failing "reads parameters its schema does not declare" lists exactly what to add.
- [ ] **Step 5: Negative check.** Copy one of `F`'s specs to `%TEMP%`, misspell one parameter, and run `python -c "from bimforge.author.spec_schema import check_spec; print([p.line() for p in check_spec(r'%TEMP%\x.spec.yaml')])"`. Expected: one `schema:` problem naming the misspelt key. (The paycodes and tables files must be copied beside it.)
- [ ] **Step 6: Commit.** `git add bimforge/author/families/schemas/F.yaml && git commit -m "W.14: F's schema"`

#### Task 9: culvert-headwall (D90) and box-culvert (D80)

- `culvert-headwall`: `families/culvert_headwall.py` (`REQUIRED = ("tables", "structures")`), `culvert_headwall_section.py`, `culvert_headwall_wingwall.py`, `culvert_headwall_rebar.py`. Pack `caltrans/2025/d90-headwall`; examples `caltrans-d90-headwall.spec.yaml` and its tables file. Find its row lookup in `culvert_headwall_section.py` and express it as a selector.
- `box-culvert`: `families/box_culvert.py` (`REQUIRED = ("tables", "culverts")`), `box_section.py`. Pack `caltrans/2025/d80-box-culvert`; example `caltrans-box-culvert.spec.yaml`. Its rows are chosen by span and height: if `round_up`/`key` cannot express the lookup, use `key` with a `format:` that builds the row key from the param (`"{}"` for one param), and if it needs two params, leave the selector out and say so in a comment in the schema file (the build still catches it).

#### Task 10: culvert-wingwall (D84) and approach-slab (B9)

- `culvert-wingwall`: `families/culvert_wingwall.py` (`REQUIRED = ("wingwalls",)`), `wingwall_section.py`, `wingwall_rebar.py`. Pack `caltrans/2025/d84-wingwall`. `tables` is optional here (not in `REQUIRED`): check whether the family reads `params["tables"]` and require the `anyOf` only if it does.
- `approach-slab`: `families/approach_slab.py` (`REQUIRED = ("alignment", "tables", "slabs")`), `approach_slab_section.py`, `approach_slab_rebar.py`. Conformance spec `approach-slab.spec.yaml`. There is no `caltrans.FAMILIES` entry for it: if its tables come from a pack not in `caltrans.EDITIONS`, the `tables:` section is still written, held to by `check_spec` on its spec.

#### Task 11: standard-plan (B3)

- `families/standard_plan.py` (`REQUIRED = ("alignment", "tables", "walls")`, docstring lists the params), `alignment.py` (`WallSection`, the B3 lookup: design H rounded up with the standard plans' 6-in grace, by wall type). Pack `caltrans/2025/b3-retaining-wall` (`DEFAULT_TABLES_PACKS`). Specs: `caltrans-b3-retaining-wall`, `caltrans-b3-wall-types` (examples), `b3-terrain` (conformance; its reads test skips on the terrain block, its `check_spec` still runs).
- Selectors: the wall type picks the table (`rule: key`, `format:` from how `WallSection` names it, e.g. `"type_{}_case_1"`), and the design H segments' `H_ft` round up within it with `grace: 0.5`. Read `WallSection` to confirm both before writing them; the tables have several groups, so a `round_up` selector's `table:` must be the group the wall's type names. If one selector cannot name a table that depends on another param, add to `_check_selector` a `table_from: {param: wall_type, format: "type_{}_case_1"}` option resolved per item, with a unit test in `test_spec_schema.py` (one passing row, one past the last row), in this task.

#### Task 12: headwall-926, spillway, pipe-supports

Not table-driven: `params:` only.
- `headwall-926`: `families/headwall_926.py` (`REQUIRED` at line 34), conformance spec `headwall-926-rack-guardrail.spec.yaml`, helpers `headwall_section.py` only if it hands params on.
- `spillway`: `families/spillway.py` (`REQUIRED_COMMON` at line 49, and any per-variant required lists after it: express variants with `if/then` on the discriminating param), conformance spec `spillway.spec.yaml`.
- `pipe-supports`: `families/pipe_supports.py` (`REQUIRED` at line 22), conformance spec `pipe-supports.spec.yaml`.

#### Task 13: tubular-handrail, concrete-barrier-732sw, concrete-barrier-842

Not table-driven. Their params hand off to shared helpers, which is where most reads are:
- `tubular-handrail`: `families/tubular_handrail.py`, `rail_run.py`, `rail_section.py`; example `tubular-handrail.spec.yaml`.
- `concrete-barrier-732sw`: `families/concrete_barrier_732sw.py`, `barrier_section.py`, `barrier_template.py`, `barrier_rebar.py`, `barrier_732sw_endblock.py`, `barrier_732sw_transition.py`, `barrier_732sw_rebar.py`, `barrier_custom.py`; example `concrete-barrier-732sw.spec.yaml`.
- `concrete-barrier-842`: `families/concrete_barrier_842.py`, `barrier_842_endblock.py`, `barrier_842_transition.py`, `barrier_842_rebar.py`, `type_842_profile.py`, `barrier_custom.py`; example `concrete-barrier-842.spec.yaml`, conformance specs `barrier-842-mod.spec.yaml`, `barrier-842-profile.spec.yaml`. The two barriers share helpers: if their common block is identical, still write it in each file (a schema refers to no other family's definitions).

After Task 13:

- [ ] Run: `python -m pytest bimforge/author/tests/test_spec_schema_families.py -q`
  Expected: all pass, except the cases skipped for `PENDING` (bridge-standard, road-corridor) and the terrain reads.

---

### Task 14: `spec.schema.json`, generated and checked

**Files:**
- Create: `scripts/spec_schema.py`
- Create: `bimforge/author/spec.schema.json` (generated)
- Modify: `bimforge/author/tests/test_spec_schema.py` (append)
- Modify: `.github/workflows/ci.yml`

- [ ] **Step 1: Write the failing test** (append):

  ```python
  import json


  def test_the_shipped_spec_schema_json_is_current():
      shipped = Path(str(files("bimforge.author") / "spec.schema.json"))
      assert shipped.is_file(), "run: python scripts/spec_schema.py"
      assert json.loads(shipped.read_text("utf-8")) == ss.spec_schema(), (
          "spec.schema.json is stale: run python scripts/spec_schema.py")


  def test_the_spec_schema_is_a_valid_schema():
      jsonschema.Draft202012Validator.check_schema(ss.spec_schema())
  ```

- [ ] **Step 2: Run them to see the first fail.**

  Run: `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k "current or valid_schema"`
  Expected: `test_the_shipped_spec_schema_json_is_current` FAILS ("run: python scripts/spec_schema.py"); `valid_schema` PASSES.

- [ ] **Step 3: Write `scripts/spec_schema.py`:**

  ```python
  """Write bimforge/author/spec.schema.json, the spec's published schema
  (W.14), from the family schema files and the registry.

      python scripts/spec_schema.py           # write it
      python scripts/spec_schema.py --check   # fail if it would change
  """
  from __future__ import annotations

  import argparse
  import json
  import sys
  from pathlib import Path

  ROOT = Path(__file__).resolve().parents[1]
  sys.path.insert(0, str(ROOT))

  from bimforge.author.spec_schema import spec_schema  # noqa: E402

  OUT = ROOT / "bimforge" / "author" / "spec.schema.json"


  def render() -> str:
      return json.dumps(spec_schema(), indent=2, sort_keys=True) + "\n"


  def main(argv=None) -> int:
      ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
      ap.add_argument("--check", action="store_true")
      args = ap.parse_args(argv)
      text = render()
      if args.check:
          if not OUT.is_file() or OUT.read_text("utf-8") != text:
              print(f"{OUT.relative_to(ROOT)} is stale: run "
                    f"python scripts/spec_schema.py", file=sys.stderr)
              return 1
          print(f"{OUT.relative_to(ROOT)} current")
          return 0
      OUT.write_text(text, "utf-8", newline="\n")
      print(f"wrote {OUT.relative_to(ROOT)}")
      return 0


  if __name__ == "__main__":
      sys.exit(main())
  ```

- [ ] **Step 4: Generate, and run the tests.**

  Run: `python scripts/spec_schema.py && python scripts/spec_schema.py --check && python -m pytest bimforge/author/tests/test_spec_schema.py -q`
  Expected: `wrote bimforge/author/spec.schema.json`, `... current`, all pass.

- [ ] **Step 5: Add the CI step.** In `.github/workflows/ci.yml`, in the `test` job (the one running `python -m pytest bimforge tests -q`, around line 46). Its install line (around line 35, `pip install -e '.[all,terrain,ids]' pytest`) needs no change: `[all]` now includes jsonschema. Add before the pytest step:

  ```yaml
      - name: The spec's published schema is current (W.14)
        # a family schema file or a registry constant changed: regenerate
        # with python scripts/spec_schema.py and commit the result
        run: python scripts/spec_schema.py --check
  ```

  Match the indentation of the neighbouring steps exactly (read the file first).

- [ ] **Step 6: Commit.**

  ```bash
  git add scripts/spec_schema.py bimforge/author/spec.schema.json .github/workflows/ci.yml
  git commit -am "W.14: spec.schema.json, generated, shipped, held current in CI"
  ```

---

### Task 15: `specialise`: a family schema with a pack's values

**Files:**
- Modify: `bimforge/author/spec_schema.py` (append)
- Modify: `bimforge/author/tests/test_spec_schema.py` (append)

- [ ] **Step 1: Write the failing test** (append):

  ```python
  def test_specialise_puts_a_pack_s_rows_in_the_schema():
      sch = ss.specialise("pipe-headwall", ["caltrans/2025/d89-pipe-headwall"])
      h = (sch["properties"]["headwalls"]["items"]["properties"]
           ["design_h_ft"])
      from bimforge import caltrans
      rows = caltrans.load_table("d89-pipe-headwall")["headwall"]
      assert h["maximum"] == pytest.approx(
          max(ss._key_value(k, "feet_inches") for k in rows))
      assert "caltrans/2025/d89-pipe-headwall" in h["description"]
  ```

- [ ] **Step 2: Run it to see it fail.** `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k specialise` — FAIL, no `specialise`.

- [ ] **Step 3: Append to `spec_schema.py`:**

  ```python
  def _param_node(schema: dict, dotted: str) -> dict | None:
      node = schema
      for part in dotted.split("."):
          many = part.endswith("[]")
          node = (node.get("properties") or {}).get(part[:-2] if many else part)
          if node is None:
              return None
          if many:
              node = node.get("items")
              if node is None:
                  return None
      return node


  def specialise(name: str, refs, family_paths=()) -> dict:
      """Family `name`'s params schema with the rows of the packs `refs`
      written into it: a `round_up` selector's param gets the last row as
      its maximum, a `key` selector's an enum of the rows. For an agent
      writing a spec against one agency's tables; the shipped schema stays
      agency-neutral."""
      from bimforge.author.families.registry import (_load_tables_pack,
                                                     _merge_tables,
                                                     _pack_label)
      schema = family_schema(name, family_paths)
      if schema is None:
          raise KeyError(f"{name!r} declares no schema")
      tables: dict = {}
      for ref in refs:
          _merge_tables(tables, _load_tables_pack(name, ref))
      label = " + ".join(_pack_label(r) for r in refs)
      for sel in selectors(name, family_paths):
          node = _param_node(schema, sel["param"])
          group = tables.get(sel["table"])
          if node is None or not isinstance(group, dict):
              continue
          if sel.get("rule") == "round_up":
              vals = [_key_value(k, sel.get("keys", "number")) for k in group]
              node["maximum"] = max(vals) + float(sel.get("grace", 0.0))
          elif sel.get("rule") == "key":
              node["enum"] = sorted(group)
          node["description"] = (node.get("description", "")
                                 + f" (rows of {label})").strip()
      return schema
  ```

  A `key` selector with a `format:` lists the row keys, not the param values; note this limit in the docstring if Task 11 added `format:` selectors, and give `specialise` the inverse only if it is a plain `{}` format (then the enum is the keys themselves).

- [ ] **Step 4: Run it.** `python -m pytest bimforge/author/tests/test_spec_schema.py -q` — all pass.

- [ ] **Step 5: Commit.** `git commit -am "W.14: specialise, a family's schema with a pack's rows"`

---

### Task 16: `est-bim spec-schema` and `est-bim spec-check`

**Files:**
- Modify: `bimforge/bim/cli.py` (add two parsers beside `build` at ~line 3253, two dispatch branches beside `if args.cmd == "build":` at ~line 3384, two `_run_*` functions)
- Create: `bimforge/bim/tests/test_cli_spec.py`

- [ ] **Step 1: Write the failing tests:**

  ```python
  """est-bim spec-schema and spec-check (W.14)."""
  from __future__ import annotations

  import json
  import shutil
  from importlib.resources import files
  from pathlib import Path

  import pytest
  import yaml

  pytest.importorskip("jsonschema")

  from bimforge.bim.cli import main  # noqa: E402

  EXAMPLES = Path(str(files("bimforge.author") / "examples"))


  def test_spec_schema_prints_the_whole_schema(capsys):
      assert main(["spec-schema"]) == 0
      out = json.loads(capsys.readouterr().out)
      assert "params/demo-box" in out["$defs"]


  def test_spec_schema_for_one_family_with_a_pack(capsys):
      assert main(["spec-schema", "--family", "pipe-headwall", "--tables",
                   "caltrans/2025/d89-pipe-headwall"]) == 0
      out = json.loads(capsys.readouterr().out)
      h = out["properties"]["headwalls"]["items"]["properties"]["design_h_ft"]
      assert "maximum" in h


  def test_spec_schema_for_an_undeclared_family(capsys):
      assert main(["spec-schema", "--family", "no-such"]) == 1
      assert "declares no schema" in capsys.readouterr().err


  def test_spec_check_clean_and_with_problems(tmp_path, capsys):
      shutil.copy(EXAMPLES / "demo-box.paycodes.yaml", tmp_path)
      doc = yaml.safe_load((EXAMPLES / "demo-box.spec.yaml")
                           .read_text("utf-8"))
      good = tmp_path / "good.spec.yaml"
      good.write_text(yaml.safe_dump(doc), "utf-8")
      assert main(["spec-check", str(good)]) == 0
      assert "clean" in capsys.readouterr().out
      doc["params"]["count"] = "two"
      bad = tmp_path / "bad.spec.yaml"
      bad.write_text(yaml.safe_dump(doc), "utf-8")
      assert main(["spec-check", str(bad)]) == 1
      assert "schema: params.count:" in capsys.readouterr().out


  def test_spec_check_an_unreadable_spec(tmp_path, capsys):
      assert main(["spec-check", str(tmp_path / "missing.spec.yaml")]) == 2
  ```

- [ ] **Step 2: Run them to see them fail.** `python -m pytest bimforge/bim/tests/test_cli_spec.py -q` — FAIL, argparse `invalid choice: 'spec-schema'` (SystemExit 2).

- [ ] **Step 3: Add the parsers** after the `build` parser block (after the `--style-pack` argument, ~line 3264):

  ```python
      ssc = sub.add_parser("spec-schema", help="print the build spec's JSON "
                           "Schema, or one family's params schema (W.14)")
      ssc.add_argument("--family", help="one family's params schema")
      ssc.add_argument("--tables", action="append", default=[], metavar="REF",
                       help="with --family: write these packs' rows into it "
                            "(caltrans/2025/d89-pipe-headwall); repeatable")
      ssc.add_argument("--family-path", action="append", default=[],
                       dest="family_paths", metavar="DIR")
      sck = sub.add_parser("spec-check", help="check a build spec against its "
                           "schema and its tables, before any build (W.14)")
      sck.add_argument("spec", help="build spec YAML")
      sck.add_argument("--family-path", action="append", default=[],
                       dest="family_paths", metavar="DIR")
  ```

- [ ] **Step 4: Add the dispatch** just before `if args.cmd == "build":`:

  ```python
          if args.cmd == "spec-schema":
              return _run_spec_schema(args)
          if args.cmd == "spec-check":
              return _run_spec_check(args)
  ```

- [ ] **Step 5: Add the two functions** near the other `_run_*` functions (put them right before the function that builds the parser; find it with `grep -n "def _parser\|def build_parser\|def main" bimforge/bim/cli.py`):

  ```python
  def _run_spec_schema(args) -> int:
      import json

      from bimforge.author import spec_schema as ss
      if args.tables and not args.family:
          print("error: --tables needs --family", file=sys.stderr)
          return 1
      try:
          if not args.family:
              out = ss.spec_schema()
          elif args.tables:
              out = ss.specialise(args.family, args.tables, args.family_paths)
          else:
              out = ss.family_schema(args.family, args.family_paths)
              if out is None:
                  raise KeyError(f"{args.family!r} declares no schema")
      except (KeyError, ValueError) as exc:
          print(f"error: {exc.args[0] if exc.args else exc}", file=sys.stderr)
          return 1
      print(json.dumps(out, indent=2, sort_keys=True))
      return 0


  def _run_spec_check(args) -> int:
      import yaml

      from bimforge.author import spec_schema as ss
      try:
          problems = ss.check_spec(args.spec, args.family_paths)
      except (OSError, yaml.YAMLError) as exc:
          print(f"error: cannot read {args.spec}: {exc}", file=sys.stderr)
          return 2
      for p in problems:
          print(p.line())
      bad = ss.failing(problems)
      print(f"{args.spec}: {len(bad)} problem(s)" if bad
            else f"{args.spec}: clean")
      return 1 if bad else 0
  ```

  `cli.py` imports `yaml` inside the functions that use it, as `_run_spec_check` does. `main(argv=None)` takes the argument list, as the tests call it. An `ImportError` (no jsonschema) is already turned into the "missing dependency" message by `main`'s `except ImportError`; check that message names `bimforge[schema]` by reading `exc` there, and if it prints only `bimforge[all]`, that is acceptable (`[all]` includes jsonschema now).

- [ ] **Step 6: Run the tests.** `python -m pytest bimforge/bim/tests/test_cli_spec.py -q` — `5 passed`.

- [ ] **Step 7: Commit.** `git add bimforge/bim/tests/test_cli_spec.py && git commit -am "W.14: est-bim spec-schema and spec-check"`

---

### Task 17: The build's schema gate

**Files:**
- Modify: `bimforge/author/families/registry.py` (`build_from_spec`, after `gate_cfg = spec.get("gate") or {}` at ~line 444)
- Test: `bimforge/author/tests/test_spec_schema.py` (append)

- [ ] **Step 1: Write the failing tests** (append):

  ```python
  def test_build_warns_on_a_schema_problem_and_builds(tmp_path, capsys):
      from bimforge.author.families.registry import build_from_spec
      path = _demo_spec(tmp_path, spacng_ft=20.0)
      assert build_from_spec(str(path), check_only=True) == 0
      assert "schema: params:" in capsys.readouterr().err


  def test_build_refuses_with_gate_schema_error(tmp_path, capsys):
      from bimforge.author.families.registry import build_from_spec
      path = _demo_spec(tmp_path, spacng_ft=20.0)
      doc = yaml.safe_load(path.read_text("utf-8"))
      doc["gate"] = {"schema": "error"}
      path.write_text(yaml.safe_dump(doc), "utf-8")
      assert build_from_spec(str(path), check_only=True) == 1
      assert "schema: params:" in capsys.readouterr().err


  def test_build_with_gate_schema_off_says_nothing(tmp_path, capsys):
      from bimforge.author.families.registry import build_from_spec
      path = _demo_spec(tmp_path, spacng_ft=20.0)
      doc = yaml.safe_load(path.read_text("utf-8"))
      doc["gate"] = {"schema": "off"}
      path.write_text(yaml.safe_dump(doc), "utf-8")
      assert build_from_spec(str(path), check_only=True) == 0
      assert "schema:" not in capsys.readouterr().err


  def test_a_clean_example_builds_with_no_schema_line(tmp_path, capsys):
      from bimforge.author.families.registry import build_from_spec
      assert build_from_spec(str(_demo_spec(tmp_path)), check_only=True) == 0
      assert "schema:" not in capsys.readouterr().err
  ```

  `spacng_ft` is also an unread param: with `gate.unread_params` at its default `off`, nothing else prints for it.

- [ ] **Step 2: Run them to see them fail.** `python -m pytest bimforge/author/tests/test_spec_schema.py -q -k build_` — the warn and error tests FAIL (no `schema:` line; error mode returns 0).

- [ ] **Step 3: Add to `build_from_spec`**, right after `gate_cfg = spec.get("gate") or {}`:

  ```python
      from bimforge.author.spec_schema import SCHEMA_MODES, check_spec, failing
      schema_mode = str(gate_cfg.get("schema", "warn")).lower()
      if schema_mode not in SCHEMA_MODES:
          raise ValueError(f"{Path(spec_path).name}: gate.schema "
                           f"{schema_mode!r} must be one of {SCHEMA_MODES}")
      if schema_mode != "off":
          try:
              problems = check_spec(spec_path, family_paths)
          except ImportError as exc:
              problems = None
              print(f"notice: the spec is not checked against its schema "
                    f"({exc})", file=sys.stderr)
          for p in problems or ():
              if p.layer != "notice":
                  print(p.line(), file=sys.stderr)
          if problems and failing(problems) and schema_mode == "error":
              return 1
  ```

  A `notice` (undeclared family) prints nothing in the build: every road-corridor and bridge build would otherwise carry it until PR 2.

- [ ] **Step 4: Run the tests.** `python -m pytest bimforge/author/tests/test_spec_schema.py -q` — all pass.

- [ ] **Step 5: Run the suites that build every example**, to see no shipped spec now prints a `schema:` line or fails:

  Run: `python -m pytest bimforge/author/tests -q -x -p no:cacheprovider`
  Expected: all pass. Then `python -m pytest bimforge/bim/tests/test_cli_validate.py bimforge/bim/tests/test_pipeline.py -q`. A test asserting exact stderr of a build that now has a `schema:` line means that spec has a schema problem: fix the schema (or, if the spec is wrong, report it; do not edit an example to suit a schema without saying so in the commit).

- [ ] **Step 6: Commit.** `git commit -am "W.14: est-bim build checks the spec against its schema (gate.schema, default warn)"`

---

### Task 18: The whole suite, and the PR

- [ ] **Step 1: Full run.** `python -m pytest bimforge tests -q -p no:cacheprovider` (as CI's `test` job runs it). Expected: all pass. The conformance suite is in this run; it builds every spec through `build_from_spec`, so a schema problem in any shipped spec shows as a `schema:` line in its stderr, and in error mode would fail. Then `python scripts/spec_schema.py --check`.
- [ ] **Step 2: Lint.** `python -m pyflakes bimforge/author/spec_schema.py scripts/spec_schema.py scripts/draft_family_schema.py bimforge/author/tests/test_spec_schema.py bimforge/author/tests/test_spec_schema_families.py bimforge/bim/tests/test_cli_spec.py` — no output.
- [ ] **Step 3: Scrub check.** Run the lead's scrub of job, bid and place names over `git log origin/main..HEAD --format=%B` and `git diff origin/main..HEAD` (the list is kept outside the repository, so it is not repeated here) — no hits.
- [ ] **Step 4: Stop and ask the user** before pushing or opening the PR. The PR body: what PR 1 delivers (the machinery, the commands, the gate at `warn`, the 13 families' schemas), what PR 2 and PR 3 add, the test plan, and the ending:

  ```
  🤖 Generated with [Claude Code](https://claude.com/claude-code)

  https://claude.ai/code/session_01XRnqNpEZgPBXc8juu3tEFR
  ```
