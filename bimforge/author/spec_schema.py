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
