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
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

import yaml

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
#: a family name that may be looked up as a schema file (a registry entry
#: may be named anything)
_FILE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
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
    "spatial_part": {
        "description": "a spatial part: its name, or {name, ...} "
                       "(bimforge.author.spatial.parse_part)",
        "oneOf": [
            {"type": "string", "minLength": 1},
            {"type": "object", "required": ["name"],
             "additionalProperties": False,
             "properties": {
                 "name": {"type": "string", "minLength": 1},
                 "predefined_type": {"type": "string"},
                 "usage_type": {"type": "string"},
                 "family_class": {"type": "string"},
                 "parent": {"$ref": "#/$defs/spatial_part"}}}]},
    "line": {
        "type": "object",
        "description": "an alignment or profile: inline, or {ref: NAME} "
                       "into project.alignments (bimforge.author.alignment)"},
}


def _schemas_dir() -> Path:
    return Path(str(files("bimforge.author.families") / "schemas"))


def _check_doc(doc, name: str, where: str,
               require_family: bool = False) -> dict:
    """A family's schema sections (a file's, or a PARAMS_SCHEMA), checked
    for their own shape; `where` names the source in the error."""
    if not isinstance(doc, dict):
        raise ValueError(f"{where}: family {name!r}: not a mapping")
    if ("family" in doc or require_family) and doc.get("family") != name:
        raise ValueError(f"{where}: names family "
                         f"{doc.get('family')!r}, not {name!r}")
    unknown = set(doc) - set(SECTIONS)
    if unknown:
        raise ValueError(f"{where}: family {name!r}: unknown sections "
                         f"{sorted(unknown)}; a schema has "
                         f"{', '.join(SECTIONS)}")
    if not isinstance(doc.get("params"), dict):
        raise ValueError(f"{where}: family {name!r}: params must be a "
                         f"JSON Schema")
    return dict(doc, family=name)


def _read_schema_file(path: Path) -> dict:
    """A family schema file, checked for its own shape."""
    doc = yaml.safe_load(Path(path).read_text("utf-8")) or {}
    return _check_doc(doc, Path(path).stem, Path(path).name,
                      require_family=True)


def _schema_doc(name: str, family_paths=()) -> dict | None:
    """The schema file of family `name`, or its builder's PARAMS_SCHEMA,
    or None (undeclared)."""
    if not isinstance(name, str):
        return None
    if _FILE_NAME.fullmatch(name):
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
    return _check_doc(doc, name, "PARAMS_SCHEMA") if doc else None


def _is_family(name: str, family_paths=()) -> bool:
    """Whether the registry has a family `name`."""
    from bimforge.author.families import registry
    try:
        registry.get(name, family_paths)
    except KeyError:
        return False
    return True


def declared_families() -> set[str]:
    """The families a shipped schema file declares."""
    return {p.stem for p in _schemas_dir().glob("*.yaml")}


def escape_pointer(name: str) -> str:
    """A name as one JSON Pointer token (RFC 6901)."""
    return name.replace("~", "~0").replace("/", "~1")


def _standalone(schema: dict) -> dict:
    """A params schema made self-contained: the shared definitions added."""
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
            "project": {"type": "object", "additionalProperties": False,
                        "description": "bimforge.author.project."
                                       "ProjectContext.from_spec",
                        "properties": {
                            "name": {"type": "string"},
                            "epsg": {"type": "integer"},
                            "base": {"type": "array", "minItems": 2,
                                     "maxItems": 3,
                                     "items": {"type": "number"}},
                            "guid_ns": {"type": "string"},
                            # the schemas ProjectContext.schema takes
                            # (project.py has no constant for them)
                            "schema": {"enum": ["IFC4X3_ADD2", "IFC4"]},
                            "facility": {"type": "object"},
                            "alignments": {"type": "string"},
                            "crs_desc": {"type": "string"},
                            "geodetic_datum": {"type": "string"},
                            "long_name": {"type": "string"},
                            "site_name": {"type": "string"},
                            "site_desc": {"type": "string"},
                            "unit": {"enum": ["us-survey-ft", "ft"]},
                            "allow_zero_origin": {"type": "boolean"},
                            "vertical_datum": {"type": "string"}}},
            "ifc": {"type": "object", "additionalProperties": False,
                    "properties": {"sweeps": {"enum": list(SWEEP_MODES)}}},
            "spatial_parts": {"type": "array", "items": {
                "type": "object", "required": ["match", "part"],
                "additionalProperties": False,
                "properties": {
                    "match": {"type": "string", "minLength": 1},
                    "ifc_class": {"type": "string"},
                    "part": {"$ref": "#/$defs/spatial_part"}}}},
            # the gate enums are lower case only: load_spec lowercases, the
            # schema is deliberately stricter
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


def spec_schema(families=None, extra=None) -> dict:
    """The whole-spec schema: the top-level keys, and each declared
    family's params (`families`: names; default every shipped schema;
    `extra`: {name: schema doc} for families with no shipped file)."""
    extra = extra or {}
    names = sorted(declared_families() if families is None else families)
    out = {"$schema": SCHEMA_DIALECT,
           "$id": "https://bimforge.dev/spec.schema.json",
           "title": "bimforge build spec",
           **_top_level(),
           "$defs": copy.deepcopy(SHARED_DEFS),
           "allOf": []}
    for name in names:
        doc = extra.get(name) or _schema_doc(name, None)
        if doc is None:
            continue
        out["$defs"][f"params/{name}"] = copy.deepcopy(doc["params"])
        out["allOf"].append({
            "if": {"properties": {"family": {"const": name}},
                   "required": ["family"]},
            "then": {"properties": {"params": {
                "$ref": f"#/$defs/params~1{escape_pointer(name)}"}}}})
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
    """The problems that fail a spec (every one but the notices)."""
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


def _path_key(e) -> list:
    """Sort key for a jsonschema error: its path, list indices numeric."""
    return [(isinstance(x, int), x if isinstance(x, int) else 0, str(x))
            for x in e.absolute_path]


def _static(doc: object, family_paths) -> list[Problem]:
    """The spec against the static schema: its problems, a notice for a
    known family with no schema, a failure for an unknown family."""
    jsonschema = _require_jsonschema()
    name = doc.get("family") if isinstance(doc, dict) else None
    declared = isinstance(name, str) and _schema_doc(name, family_paths)
    schema = spec_schema([name] if declared else [],
                         {name: declared} if declared else None)
    validator = jsonschema.Draft202012Validator(schema)
    out = [Problem(_spec_path(e.absolute_path), e.message)
           for e in sorted(validator.iter_errors(doc), key=_path_key)]
    if isinstance(name, str) and not declared:
        if _is_family(name, family_paths):
            out.append(Problem("family", f"{name!r} declares no schema: "
                                         f"its params are not checked",
                               "notice"))
        else:
            from bimforge.author.families import registry
            known = sorted(registry.available(family_paths))
            out.append(Problem("family", f"unknown family {name!r} "
                                         f"(available: {known})"))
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
