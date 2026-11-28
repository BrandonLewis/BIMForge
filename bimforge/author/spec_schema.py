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
from dataclasses import dataclass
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
            "spatial_parts": {"type": "array", "items": {
                "type": "object", "required": ["match", "part"],
                "properties": {"match": {"type": "string"},
                               "part": {"type": "string"}}}},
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
