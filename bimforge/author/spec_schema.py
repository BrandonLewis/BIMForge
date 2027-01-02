r"""The spec's published schema (W.14).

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
an agent that wants them). The row format holds every row of the merged
tables, not only the rows a spec picks: a partial row is a latent error
for the next item that picks it.

The rule a schema follows: it accepts what the build accepts, with two
exceptions, each documented. (1) JSON types are stricter than the
build's float()/int()/str() casts: cells "1", a numeric string, a
numeric name, extra list items are refused, and spec-check counts only
an int as an "integer" (7.0 is refused, as range() refuses it; the
published spec.schema.json keeps JSON's own integer, a value; see
_validator_class). (2) A schema may refuse
input that is physically impossible or silently lost, if a comment at
that rule says so. Anything else the build accepts must pass. One such
rule is every family's, in check_spec's second pass: inline
params.tables beside a tables_file or tables_pack is refused, since
load_spec replaces it with the merged file/pack tables (silently lost).

A pattern compares a string as the build does. Where the build strips it
(str(v).strip()), the pattern may end `\s*$`; where it does not, it ends
`(?![\s\S])`, since `$` also matches before a trailing newline. Case is
spelt with letter classes ([Ll]), not (?i), which ECMA-262 lacks. The
schema files single-quote their patterns, so a backslash is the regex's.
"""
from __future__ import annotations

import copy
import functools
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
    # formwork.chosen_faces: a FormSurfaces count (formwork.BY_COUNT) or
    # the formed faces by name (formwork.FACES), each once
    "formwork_choice": {
        "description": "the faces of an element that are formed (G.8): the "
                       "estimator's surface count (0 none, 1 soffit, 2 both "
                       "sides, 3 both sides and one end, 4 both sides and "
                       "both ends, 5 sides, ends and soffit), or a list of "
                       "faces (front, back, start, end, soffit)",
        "oneOf": [
            {"type": "integer", "enum": [0, 1, 2, 3, 4, 5]},
            {"type": "array", "uniqueItems": True,
             "items": {"enum": ["front", "back", "start", "end", "soffit"]}}]},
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
    # placement.resolve_refs replaces exactly {ref: NAME}; an inline line
    # is alignment._resolve_pob's: a run and a pob, or an anchor with
    # run_start_station. Open beyond those keys: the run's contents are the
    # alignment module's
    "alignment": {
        "type": "object",
        "description": "an alignment: {ref: NAME} into project.alignments, "
                       "or inline {run, pob} or {run, anchor, "
                       "run_start_station} (bimforge.author.alignment)",
        "properties": {"ref": {"type": "string", "minLength": 1}},
        "anyOf": [
            {"required": ["ref"], "maxProperties": 1},
            {"required": ["run"],
             "anyOf": [{"required": ["pob"]},
                       {"required": ["anchor", "run_start_station"]}]}]},
    # resolve_refs replaces exactly {ref: NAME} by {curves: [...]}, the
    # shape Profile reads (bridge_standard, road_corridor)
    "profile": {
        "type": "object",
        "description": "a vertical profile: {ref: NAME} into "
                       "project.alignments, or inline {curves: [...]}; `end`, "
                       "the station its grade stops at where that is before "
                       "the line's end (#265)",
        "properties": {"ref": {"type": "string", "minLength": 1},
                       "curves": {"type": "array"},
                       "end": {"type": "number"}},
        "anyOf": [{"required": ["ref"], "maxProperties": 1},
                  {"required": ["curves"]}]},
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
    if not isinstance(doc.get("tables"), (dict, type(None))):
        raise ValueError(f"{where}: family {name!r}: tables must be a "
                         f"JSON Schema or null")
    if not isinstance(doc.get("selectors"), (list, type(None))):
        raise ValueError(f"{where}: family {name!r}: selectors must be a "
                         f"list or null")
    for section in ("params", "tables"):
        if _has_defs(doc.get(section)):
            raise ValueError(f"{where}: family {name!r}: {section} carries "
                             f"$defs, which the shared definitions replace "
                             f"(refer to #/$defs/<shared name>, or repeat "
                             f"a part with a YAML anchor)")
    return dict(doc, family=name)


def _has_defs(node) -> bool:
    """Whether a schema section carries $defs anywhere."""
    if isinstance(node, dict):
        return "$defs" in node or any(map(_has_defs, node.values()))
    if isinstance(node, list):
        return any(map(_has_defs, node))
    return False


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
    return None if doc is None else _check_doc(doc, name, "PARAMS_SCHEMA")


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
    """Family `name`'s selectors: [{each, steps}], each a chain of
    into / group / round_up steps down the merged tables."""
    doc = _schema_doc(name, family_paths)
    return list((doc or {}).get("selectors") or [])


#: gate.schema: what est-bim build does with check_spec's problems
SCHEMA_MODES = ("warn", "error", "off")


def _str_or_null() -> dict:
    return {"type": ["string", "null"]}


def _letters(word: str) -> str:
    """A word as a pattern matching it in any case ([Bb][Rr]...)."""
    return "".join(f"[{c.upper()}{c.lower()}]" if c.isalpha()
                   else re.escape(c) for c in word)


def _facility() -> dict:
    """project.facility as spatial.Facility.from_spec takes it: null, a
    kind, or {kind, name?, predefined_type?}. It lowercases the kind
    (str(kind).lower(), no strip), so a kind matches in any case; a name
    or predefined_type it skips when empty."""
    from bimforge.author.spatial import FACILITY_KINDS
    kind = {"type": "string",
            "pattern": "^(" + "|".join(map(_letters, FACILITY_KINDS))
                       + r")(?![\s\S])",
            "description": f"a facility kind, any case "
                           f"({', '.join(FACILITY_KINDS)})"}
    # kind building takes no name or type (an empty one it skips)
    empty = {"anyOf": [{"type": "null"}, {"const": ""}]}
    building = {"type": "string",
                "pattern": "^" + _letters("building") + r"(?![\s\S])"}
    return {"description": "bimforge.author.spatial.Facility.from_spec",
            "anyOf": [
                {"type": "null"},
                kind,
                {"type": "object", "required": ["kind"],
                 "additionalProperties": False,
                 "properties": {"kind": kind,
                                "name": _str_or_null(),
                                "predefined_type": _str_or_null()},
                 "if": {"properties": {"kind": building}},
                 "then": {"properties": {"name": empty,
                                         "predefined_type": empty}}}]}


def _top_level() -> dict:
    """The spec's own keys, from the constants load_spec checks with."""
    from bimforge.author.emit_ifc import SWEEP_MODES
    from bimforge.author.families.registry import (OUTPUT_KEYS,
                                                   OUTPUT_OPTIONS,
                                                   REQUIRED_SPEC_KEYS)
    from bimforge.author.gate import OVERLAP_MODES, SOLID_BODY_MODES
    from bimforge.author.modified import MODIFIED_MODES
    from bimforge.author.params_tracking import UNREAD_PARAM_MODES
    outputs = {k: _str_or_null() for k in OUTPUT_KEYS}
    # every option load_spec allows, typed here: a new one in
    # OUTPUT_OPTIONS fails here until it is given its type
    option_types = {
        "ifc_allow_local": {"type": "boolean"},
        "ifc_sweeps": {"enum": list(SWEEP_MODES)},
        "ifc_instancing": {"type": "boolean"},
    }
    outputs.update({k: option_types[k] for k in OUTPUT_OPTIONS})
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
                        # from_spec raises without them
                        "required": ["name", "guid_ns"],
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
                            "facility": _facility(),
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
                         # YAML 1.1 reads an unquoted `off` as false and an
                         # empty value as null: each entry takes what the
                         # code reading it takes (solid_bodies: neither;
                         # overlaps: false, meaning off; unread_params: null;
                         # modified_mode and gate.schema: both, false meaning
                         # off)
                         "solid_bodies": {"enum": list(SOLID_BODY_MODES)},
                         "overlaps": {"enum": [*OVERLAP_MODES, False]},
                         "overlaps_allow": {
                             "type": "array", "items": {
                                 "type": "array", "minItems": 2,
                                 "maxItems": 2,
                                 "items": {"type": "string"}}},
                         "unread_params": {
                             "enum": [*UNREAD_PARAM_MODES, None]},
                         "ignore": {"type": "array",
                                    "items": {"type": "string"}},
                         "modified": {
                             "enum": [*MODIFIED_MODES, False, None]},
                         "schema": {
                             "enum": [*SCHEMA_MODES, False, None]}}},
            "style_pack": {"type": "string", "minLength": 1},
            "ifc_surfaces": {"type": "object"},
            # bimforge.bim.documents.parse_rules: a citation needs an
            # identification or a location (IfcExternalReference.WR1)
            "documents": {"type": "array", "items": {
                "type": "object", "required": ["match", "document"],
                "additionalProperties": False,
                "anyOf": [{"required": ["identification"]},
                          {"required": ["location"]}],
                "properties": {
                    "match": {"type": "string", "minLength": 1},
                    "ifc_class": {"type": "string"},
                    "document": {"type": ["string", "number"],
                                 "description": "the document: the plan "
                                                "set, a standard plan "
                                                "book, a spec, a file"},
                    "identification": {"type": ["string", "number"],
                                       "description": "the sheet or detail "
                                                      "number"},
                    "description": {"type": ["string", "number"],
                                    "description": "the drawing code"},
                    "location": {"type": "string",
                                 "description": "a file name or URI"},
                    "detail": {"type": ["string", "number"],
                               "description": "the detail cited on the "
                                              "sheet"}}},
                "description": "bimforge.bim.documents: what the matching "
                               "elements cite"},
            # bimforge.bim.contract_documents.parse (#239)
            "contract_documents": {
                "type": "object", "additionalProperties": False,
                "properties": {
                    "pack": {"type": "string", "minLength": 1,
                             "description": "an agency's edition, "
                                            "<agency>/<edition>, or a pack "
                                            "file"},
                    "standard_plans": {"oneOf": [
                        {"type": "string", "minLength": 1},
                        {"type": "null"},
                        {"type": "object", "additionalProperties": False,
                         "required": ["document", "family_document",
                                      "sheets"],
                         "properties": {
                             "document": {"type": "string"},
                             "family_document": {"type": "string"},
                             "sheets": {"type": "array", "minItems": 1,
                                        "items": {"type": ["string",
                                                           "number"]}}}}],
                        "description": "over the pack's: a pack, or the "
                                       "plans inline"},
                    "standard_specifications": {"oneOf": [
                        {"type": "string", "minLength": 1},
                        {"type": "null"},
                        {"type": "object", "additionalProperties": False,
                         "required": ["document"],
                         "properties": {"document": {"type": "string"}}}],
                        "description": "over the pack's: a pack, or the "
                                       "specifications inline"},
                    "special_provisions": {
                        "type": "object", "additionalProperties": False,
                        "required": ["document"],
                        "properties": {"document": {"type": "string"}}},
                    "plans": {
                        "type": "object", "additionalProperties": False,
                        "required": ["document"],
                        "properties": {"document": {"type": "string"}},
                        "description": "the project plan set"}},
                "description": "bimforge.bim.contract_documents: what the "
                               "project is built to; each element cites the "
                               "standard plan sheet its family class fixes"},
            "bodies": {"type": "array", "items": {
                "type": "object", "required": ["match", "body"]}},
            "placement": {"type": "object"},
            "terrain": {"type": "object",
                        "description": "bimforge.terrain.spec"},
            "surfaces": {"type": "array",
                         "items": {"type": "object", "required": ["source"]},
                         "description": "bimforge.terrain.surfaces"},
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


_NO_INSTANCE = object()


def _spec_path(parts, instance=_NO_INSTANCE) -> str:
    """jsonschema's absolute_path as a spec path: params.headwalls[2].x. A
    list index is written [2], a mapping key .key (a bool key .true, a
    number key .10): with the instance the path walks, each part is
    written as its container takes it; without, an int is an index."""
    out, node = "", instance
    for part in parts:
        if node is not _NO_INSTANCE:
            index = isinstance(node, list)
            try:
                node = node[part]
            except (LookupError, TypeError):
                node = _NO_INSTANCE
        else:
            index = isinstance(part, int) and not isinstance(part, bool)
        if index:
            out += f"[{part}]"
        else:
            out += f".{_key_part(part)}" if out else _key_part(part)
    return out or "(spec)"


def _require_jsonschema():
    try:
        import jsonschema
    except ImportError:
        raise ImportError("checking a spec needs jsonschema: "
                          "pip install bimforge[schema]",
                          name="jsonschema") from None
    return jsonschema


@functools.cache
def _validator_class():
    """The validator spec-check uses: Draft 2020-12 with "integer"
    meaning a Python int (not a bool). JSON's integer is a value, so 7.0
    is one, but the build counts with range() and int-only arithmetic,
    which refuse the float: exception 1, stricter types. Only spec-check
    is stricter; spec_schema()'s output, the published spec.schema.json,
    keeps standard JSON semantics for any other validator."""
    jsonschema = _require_jsonschema()
    base = jsonschema.Draft202012Validator
    checker = base.TYPE_CHECKER.redefine(
        "integer",
        lambda _c, v: isinstance(v, int) and not isinstance(v, bool))
    return jsonschema.validators.extend(
        base, type_checker=checker,
        validators={"patternProperties": _pattern_properties,
                    "additionalProperties": _additional_properties})


# A YAML mapping key may be a number (a table's rows are keyed by number:
# box culvert's covers), which jsonschema's own patternProperties and
# additionalProperties cannot take: they regex-match the key as a string
# and sort the extras, a TypeError beside a string key. These two are
# jsonschema's, but match a number key as the JSON string it would be
# and sort the extras by str. Every other non-string key is taken out
# before validation (_checkable).
def _pattern_properties(validator, patterns, instance, schema):
    if not validator.is_type(instance, "object"):
        return
    for pattern, sub in patterns.items():
        for k, v in instance.items():
            if re.search(pattern, str(k)):
                yield from validator.descend(v, sub, path=k,
                                             schema_path=pattern)


def _additional_properties(validator, extra, instance, schema):
    if not validator.is_type(instance, "object"):
        return
    from jsonschema.exceptions import ValidationError
    props = schema.get("properties", {})
    patterns = "|".join(schema.get("patternProperties", {}))
    extras = [k for k in instance if k not in props
              and not (patterns and re.search(patterns, str(k)))]
    if validator.is_type(extra, "object"):
        for k in extras:
            yield from validator.descend(instance[k], extra, path=k)
    elif not extra and extras:
        names = sorted(extras, key=str)
        joined = ", ".join(map(repr, names))
        verb = "was" if len(names) == 1 else "were"
        if patterns:
            verb = "does" if len(names) == 1 else "do"
            regexes = ", ".join(map(repr, sorted(
                schema["patternProperties"])))
            yield ValidationError(f"{joined} {verb} not match any of the "
                                  f"regexes: {regexes}")
        else:
            yield ValidationError(f"Additional properties are not allowed "
                                  f"({joined} {verb} unexpected)")


def _errors(validator, instance) -> list:
    """The validator's errors for instance, sorted by path. A TypeError
    is a key no keyword here can take (unevaluatedProperties meeting a
    number key beside patternProperties): it is said, not raised."""
    try:
        return sorted(validator.iter_errors(instance), key=_path_key)
    except TypeError as exc:
        from jsonschema.exceptions import ValidationError
        return [ValidationError(f"cannot be checked against its schema: "
                                f"{exc} (a key that is not a string)")]


def _contains_message(e) -> str:
    """A `contains` failure as the item it lacks ("no item with key
    saddle_wrap_deg"), from the subschema's consts or required keys,
    in place of jsonschema's dump of the whole list."""
    sub = e.validator_value if isinstance(e.validator_value, dict) else {}
    props = sub.get("properties") or {}
    consts = [f"{k} {v['const']}" for k, v in props.items()
              if isinstance(v, dict) and "const" in v]
    if consts:
        what = ", ".join(consts)
    elif sub.get("required"):
        what = ", ".join(map(str, sub["required"]))
    else:
        return e.message
    return f"no item with {what} (the build requires it)"


def _message(e) -> str:
    return _contains_message(e) if e.validator == "contains" else e.message


def _path_key(e) -> list:
    """Sort key for a jsonschema error: its path, list indices numeric."""
    def num(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool)
    return [(num(x), x if num(x) else 0, str(x)) for x in e.absolute_path]


#: what a bool mapping key is: YAML 1.1 (PyYAML) reads a bare on/off/yes/no
#: as one (not y/n); worded as load_spec words it (_refuse_bool_keys)
BOOL_KEY_MESSAGE = ("key read as true/false by YAML 1.1 (a bare "
                    "on/off/yes/no); quote it, e.g. \"on\":")


#: what a null mapping key is: YAML reads a bare ~ or an empty key as one.
#: Exception 2, silently lost: no lookup the build makes reads a null key
NULL_KEY_MESSAGE = ("key read as null by YAML (a bare ~ or an empty "
                    "key); quote it or remove it")


def _key_problem(key) -> str | None:
    """What is wrong with a mapping key no schema can check, or None. A
    string or a number is a key (a table's rows are keyed by number); a
    bool (YAML 1.1's on/off), a null or anything else YAML reads (a date)
    is not."""
    if isinstance(key, bool):
        return BOOL_KEY_MESSAGE
    if key is None:
        return NULL_KEY_MESSAGE
    if isinstance(key, (str, int, float)):
        return None
    return (f"key {key!r} read as a {type(key).__name__} by YAML; quote "
            f"it")


def _key_part(key) -> str:
    """A key as it is written in a spec path: true/false, null."""
    if isinstance(key, bool):
        return str(key).lower()
    return "null" if key is None else str(key)


def _checkable(node, at: str = "", layer: str = "schema"):
    """(node as jsonschema may take it, the problems): a copy without the
    mapping keys _key_problem refuses, each a Problem at its path (the
    key written true/false/null), walking the whole document."""
    if isinstance(node, dict):
        out, probs = {}, []
        for key, val in node.items():
            part = _key_part(key)
            here = f"{at}.{part}" if at else part
            msg = _key_problem(key)
            if msg:
                probs.append(Problem(here, msg, layer))
            sub, more = _checkable(val, here, layer)
            probs += more
            if not msg:
                out[key] = sub
        return out, probs
    if isinstance(node, list):
        out, probs = [], []
        for i, val in enumerate(node):
            sub, more = _checkable(val, f"{at}[{i}]", layer)
            out.append(sub)
            probs += more
        return out, probs
    return node, []


def _static(doc: object, family_paths) -> list[Problem]:
    """The spec against the static schema: its problems, a notice for a
    known family with no schema, a failure for an unknown family."""
    name = doc.get("family") if isinstance(doc, dict) else None
    declared = isinstance(name, str) and _schema_doc(name, family_paths)
    schema = spec_schema([name] if declared else [],
                         {name: declared} if declared else None)
    validator = _validator_class()(schema)
    checked, out = _checkable(doc)
    out += [Problem(_spec_path(e.absolute_path, checked), _message(e))
            for e in _errors(validator, checked)]
    if isinstance(name, str) and not declared:
        from bimforge.author.families import registry
        known = registry.available(family_paths)
        if name in known:
            out.append(Problem("family", f"{name!r} declares no schema: "
                                         f"its params are not checked",
                               "notice"))
        else:
            out.append(Problem("family", f"unknown family {name!r} "
                                         f"(available: {sorted(known)})"))
    return out


def check_spec(path, family_paths=()) -> list[Problem]:
    """The spec at `path` against its schema, then (only when that is
    clean) the second pass: the spec as load_spec resolves it, its
    alignment refs, and each selector against the tables it resolves."""
    path = Path(path)
    doc = yaml.safe_load(path.read_text("utf-8"))
    if doc is None:
        doc = {}        # an empty file: every required key is missing
    problems = _static(doc, family_paths)
    if failing(problems):
        return problems
    return problems + _second_pass(path, doc, family_paths)


#: how a round_up step's keys read as numbers, and how many params each
#: compares
KEY_KINDS = {"number": 1, "feet_inches": 1, "size": 2}


def _key_value(key, keys: str):
    """A table key as numbers, parsed as the family's lookup parses it:
    feet_inches '4-8' (headwall_section._parse_h_key), size '8x5', a
    (span, height) pair (box_section._parse_size_key), number 12. A bool
    key (YAML 1.1's on/off/yes/no) is no number, though float() takes it."""
    if isinstance(key, bool):
        raise ValueError(f"key {key!r} is a bool, not a number")
    if keys == "feet_inches":
        s = str(key).strip()
        if "-" in s:
            f, i = s.split("-")
            return float(f) + float(i) / 12.0
        return float(s)
    if keys == "size":
        s, h = str(key).lower().split("x")
        return float(s), float(h)
    if keys == "number":
        return float(key)
    raise ValueError(f"unknown selector keys {keys!r} "
                     f"({', '.join(KEY_KINDS)})")


def _walk(node, dotted: str, where: str):
    """(spec path, value) for every value `dotted` names under node:
    `headwalls[].design_h_ft` walks every headwall; "" is node itself."""
    found = [(where, node)]
    for part in filter(None, dotted.split(".")):
        many = part.endswith("[]")
        key = part[:-2] if many else part
        nxt = []
        for at, val in found:
            if not isinstance(val, dict) or key not in val:
                continue        # absent: the static schema's to report
            val = val[key]
            if not many:
                nxt.append((f"{at}.{key}", val))
            elif isinstance(val, list):
                nxt += [(f"{at}.{key}[{i}]", v) for i, v in enumerate(val)]
        found = nxt
    return found


def _num(v):
    """v as a float, or None: a wrong type is the static schema's."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def _tables_path(at) -> str:
    """The spec path of a place in the merged tables: params.tables.a.b"""
    return _spec_path(["params", "tables", *map(_key_part, at)])


def _covers(kv: tuple, vals: list, grace: float) -> bool:
    """Whether key value(s) kv cover vals, compared as the lookups do:
    with a grace, `v <= k + grace` (WallSection._lookup_key); else
    `k + 1e-9 >= v` (HeadwallSection, BoxCulvertSection)."""
    if grace:
        return all(v <= k + grace for v, k in zip(vals, kv))
    return all(k + 1e-9 >= v for v, k in zip(vals, kv))


#: the steps a selector takes, and the options each one takes (an
#: into_any candidate is a dotted path, so it cannot name a key that
#: itself contains a dot; a round_up with `field` reads a list of rows,
#: each keyed by its own FIELD, as WingwallSteel.beam_region scans the
#: regions of a by_l column for the first whose h_max covers H)
STEP_OPTIONS = {"into": (), "into_any": ("having",),
                "group": ("map", "format", "cast"),
                "round_up": ("keys", "grace", "min", "keys_unique", "field")}
#: a group step's casts: the build's own (BoxCulvertSection: int(cells))
GROUP_CASTS = {"int": int}


def _round_up_names(step) -> list:
    """A round_up step's params as a list: one name, or several."""
    names = step["round_up"]
    return [names] if isinstance(names, str) else list(names)


def check_selectors_defined(sels) -> None:
    """Raise ValueError for a selector that is badly defined (an unknown
    step or option, keys the params cannot fill, a list param not last):
    a schema file's bug, found by its own test, not by a user's spec."""
    for n, sel in enumerate(sels or []):
        if (not isinstance(sel, dict)
                or set(sel) - {"each", "steps", "where"}
                or not isinstance(sel.get("each", ""), str)
                or not isinstance(sel.get("steps"), list)
                or not sel["steps"]):
            raise ValueError(f"selector {n}: a selector is "
                             f"{{each: PATH, steps: [...]}}, not {sel!r}")
        where = f"selector {n} ({sel.get('each', '')!r})"
        _check_where_defined(sel.get("where"), where)
        steps = sel["steps"]
        for i, step in enumerate(steps):
            at = f"{where}, step {i}"
            kinds = [k for k in STEP_OPTIONS
                     if isinstance(step, dict) and k in step]
            if len(kinds) != 1:
                raise ValueError(f"{at}: unknown step {step!r} (one of "
                                 f"{', '.join(STEP_OPTIONS)})")
            kind = kinds[0]
            extra = set(step) - {kind, *STEP_OPTIONS[kind]}
            if extra:
                raise ValueError(f"{at}: unknown {sorted(extra)} on "
                                 f"{kind} (it takes "
                                 f"{list(STEP_OPTIONS[kind]) or 'none'})")
            if kind == "into_any" and (
                    not isinstance(step["into_any"], list)
                    or not step["into_any"]
                    or not all(isinstance(p, str) and p
                               for p in step["into_any"])):
                raise ValueError(f"{at}: into_any takes a list of dotted "
                                 f"paths, not {step['into_any']!r}")
            if kind == "into_any" and "having" in step \
                    and not isinstance(step["having"], str):
                raise ValueError(f"{at}: having takes a key, not "
                                 f"{step['having']!r}")
            if kind == "group" and "cast" in step \
                    and step["cast"] not in GROUP_CASTS:
                raise ValueError(f"{at}: cast {step['cast']!r} (only "
                                 f"{', '.join(GROUP_CASTS)})")
            if kind != "round_up":
                continue
            names = _round_up_names(step)
            keys = step.get("keys", "number")
            if "field" in step and (not isinstance(step["field"], str)
                                    or not step["field"]
                                    or len(names) != 1):
                raise ValueError(f"{at}: field takes a key, for one param, "
                                 f"not {step['field']!r} with {names}")
            if keys not in KEY_KINDS or len(names) != KEY_KINDS[keys]:
                raise ValueError(f"{at}: keys {keys!r} with params "
                                 f"{names} ({KEY_KINDS})")
            if any("[]" in nm for nm in names) and (
                    len(names) > 1 or i != len(steps) - 1):
                raise ValueError(f"{at}: a list param ({', '.join(names)})"
                                 f" must be the last step, alone")


def _check_where_defined(filters, at) -> None:
    """Raise ValueError for a where that is badly defined: a mapping of
    dotted path -> a list of values, or {in: [values], default: value,
    norm: lower}."""
    if filters is None:
        return
    if not isinstance(filters, dict) or not filters:
        raise ValueError(f"{at}: where is a mapping of path -> values, "
                         f"not {filters!r}")
    for path, ent in filters.items():
        ok = (isinstance(ent, list) and ent) or (
            isinstance(ent, dict) and "in" in ent
            and set(ent) <= {"in", "default", "norm"}
            and isinstance(ent["in"], list) and ent["in"]
            and ent.get("norm", "lower") in WHERE_NORMS)
        if not isinstance(path, str) or not path or not ok:
            raise ValueError(f"{at}: where entry {path!r} is a list of "
                             f"values or {{in: [values], default: value, "
                             f"norm: lower}}, not {ent!r}")


#: how a where entry may normalise both sides before comparing: lower is
#: str(v).strip().lower(), as culvert_headwall_rebar reads pipe.material;
#: without norm the comparison is exact, str(v) == str(k), as
#: culvert_headwall tests a wing's typ == "C"
WHERE_NORMS = {"lower": lambda v: str(v).strip().lower()}


def _selected(filters, item: dict) -> bool:
    """Whether a selector's where takes this item: every entry's value
    (a dotted path in the item; missing, its default) is one listed,
    compared exactly, or normalised on both sides with `norm`."""
    for path, ent in (filters or {}).items():
        allowed, has_default, norm = ent, False, str
        if isinstance(ent, dict):
            allowed, has_default = ent["in"], "default" in ent
            if "norm" in ent:
                norm = WHERE_NORMS[ent["norm"]]
        node, found = item, True
        for part in path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                found = False
                break
        if not found:
            if not has_default:
                return False
            node = ent["default"]
        if norm(node) not in {norm(a) for a in allowed}:
            return False
    return True


def _into_any(step: dict, level: dict, at: list, label: str):
    """An into_any step: (the path parts it descends, or None; problems).
    It takes the first listed location that exists, or with `having`,
    the first that is a mapping with that key set (as culvert_headwall
    takes a Type C wing's own barrier row only when it has a shape).
    When none qualifies, the problem is reported at the last candidate,
    the fallback the build reads last."""
    having = step.get("having")
    for path in step["into_any"]:
        node, parts = level, path.split(".")
        for part in parts:
            if not isinstance(node, dict) or part not in node:
                break
            node = node[part]
        else:
            if having is None or (isinstance(node, dict)
                                  and node.get(having)):
                return parts, []
    full = " or ".join(".".join(map(str, [*at, p]))
                       for p in step["into_any"])
    what = f"{having} in {full}" if having else full
    last = step["into_any"][-1].split(".")
    return None, [Problem(_tables_path([*at, *last]),
                          f"no {what} ({label})", "tables")]


def _group_key(step: dict, value, level: dict):
    """The key a group step's value names in `level`, or None; and the
    values that have a table there, for the message. A map's keys match
    as WallSection normalises wall_type: 1, "1" and "1A" all work; `cast`
    is applied first, as BoxCulvertSection does int(cells)."""
    m = step.get("map")
    valid = ([str(k) for k, t in m.items() if t in level] if m is not None
             else [str(k) for k in level])
    if "cast" in step:
        try:
            value = GROUP_CASTS[step["cast"]](value)
        except (TypeError, ValueError):
            return None, valid
    if m is not None:
        norm = str(value).strip().lower()
        for k, t in m.items():
            if norm == str(k).lower():
                return (t if t in level else None), valid
        return None, valid
    want = str(step.get("format", "{}")).format(value)
    return next((k for k in level if str(k) == want), None), valid


def _level_keys(level, step: dict, at, label):
    """[(key, the value read as the key, its tables path)] for a level: a
    mapping's own keys, or with `field`, a list's rows, each keyed by its
    FIELD (a row that is no mapping or has no FIELD is a Problem)."""
    field = step.get("field")
    if field is None:
        return [(k, k, [*at, k]) for k in level], []
    out, bad = [], []
    for i, row in enumerate(level):
        if isinstance(row, dict) and field in row:
            out.append((i, row[field], [*at, i, field]))
        else:
            bad.append(Problem(_tables_path([*at, i]),
                               f"row {i} of {'.'.join(map(str, at))} has "
                               f"no {field} ({label})", "tables"))
    return out, bad


def _parsed_keys(level, step: dict, at, label):
    """([(key, value tuple, shown)], [Problem]) for a level's keys: a
    Problem for every key the build would not read: one its parse refuses,
    or (with keys_unique) a key that reads as the same value as an earlier
    one (10 and "10"), which BoxCulvertSection._cover_row refuses since one
    row would shadow the other. Every such key is reported, a key the
    lookup never reaches too: the same policy as the row format's (every
    row, not only those picked)."""
    keys = step.get("keys", "number")
    name = ".".join(map(str, at)) or "the tables"
    out = []
    entries, bad = _level_keys(level, step, at, label)
    seen: dict = {}
    for k, v, where in entries:
        try:
            kv = _key_value(v, keys)
        except (TypeError, ValueError):
            bad.append(Problem(_tables_path(where),
                               f"key {v!r} does not read as {keys} "
                               f"({label})", "tables"))
            continue
        kv = kv if isinstance(kv, tuple) else (kv,)
        if step.get("keys_unique") and kv in seen:
            bad.append(Problem(_tables_path(where),
                               f"{name}: keys {seen[kv]!r} and {v!r} are "
                               f"one row; the build refuses a value "
                               f"tabulated twice (keep one)", "tables"))
            continue
        seen[kv] = v
        out.append((k, kv, v))
    return out, bad


def _round_up(step, item, where, level, at, label):
    """A round_up step: (problems, the key it descends into, or None when
    it does not descend)."""
    names = _round_up_names(step)
    listy = any("[]" in n for n in names)
    name = ".".join(map(str, at)) or "the tables"
    parsed, bad = _parsed_keys(level, step, at, label)
    if bad:
        return bad, None
    if not parsed:
        return [Problem(_tables_path(at), f"{name} has no rows ({label})",
                        "tables")], None
    grace = float(step.get("grace", 0.0))
    if listy:
        groups = [[pv] for pv in _walk(item, names[0], where)]
    else:
        # a dotted param (box.height_ft) reads down the item
        groups = [[(_walk(item, n, where) or [(f"{where}.{n}", None)])[0]
                   for n in names]]
    out, pick = [], None
    for group in groups:
        vals = [_num(v) for _, v in group]
        if None in vals:
            continue            # absent or not a number: the schema's
        if "min" in step:
            low = float(step["min"])
            out += [Problem(p, f"{v} is below the minimum {low:g}",
                            "tables")
                    for (p, v), x in zip(group, vals) if x < low]
        fits = [(kv, k) for k, kv, _ in parsed if _covers(kv, vals, grace)]
        if fits:
            # a list's rows are taken in order, the first that covers (as
            # beam_region scans them); a mapping's key, the smallest
            pick = (fits[0] if "field" in step
                    else min(fits, key=lambda t: t[0]))[1]
            continue
        # name the param no key covers on its own, else the first
        alone = [i for i in range(len(vals))
                 if not any(_covers(kv[i:i + 1], vals[i:i + 1], grace)
                            for _, kv, _ in parsed)]
        path = group[alone[0] if alone else 0][0]
        if len(vals) > 1:
            # a pairwise bound has no last row: say what it covers
            shown = "x".join(f"{x:g}" for x in vals)
            msg = (f"no tabulated size in {name} covers {shown} "
                   f"({', '.join(p for p, _ in group)}) in {label}")
        else:
            top = max(parsed, key=lambda t: t[1])[2]
            msg = (f"{group[0][1]} is past the last row of {name} "
                   f"({top}) in {label}")
        out.append(Problem(path, msg, "tables"))
    return out, (None if listy or out else pick)


def _chain(steps, item: dict, where: str, tables, label: str):
    """One item's steps down the tables; the first problem stops it, as
    the build stops at the first row it cannot find."""
    level, at = tables, []
    for step in steps:
        name = ".".join(map(str, at)) or "the tables"
        rows = "round_up" in step and "field" in step
        if not isinstance(level, list if rows else dict):
            what = "a list of rows" if rows else "a table"
            return [Problem(_tables_path(at), f"{name} is not {what} "
                                              f"({label})", "tables")]
        if "into" in step:
            key = step["into"]
            if key not in level:
                return [Problem(_tables_path([*at, key]),
                                f"no {key} in {name} ({label})", "tables")]
        elif "into_any" in step:
            parts, out = _into_any(step, level, at, label)
            if out:
                return out
            for part in parts:
                level = level[part]
                at.append(part)
            continue
        elif "group" in step:
            param = step["group"]
            if param not in item:
                return []       # absent: the static schema's
            key, valid = _group_key(step, item[param], level)
            if key is None:
                return [Problem(f"{where}.{param}",
                                f"{param} {item[param]} has no table "
                                f"(tables: {', '.join(valid)}) in {label}",
                                "tables")]
        else:
            out, key = _round_up(step, item, where, level, at, label)
            if out or key is None:
                return out
        level = level[key]
        at.append(key)
    return []


def _check_selector(sel: dict, params: dict, tables: dict, label: str):
    """A selector's steps for each of its items: the problems a build
    would meet at the family's row lookup, named by spec path."""
    check_selectors_defined([sel])
    out = []
    for where, item in _walk(params, sel.get("each", ""), "params"):
        if isinstance(item, dict) and _selected(sel.get("where"), item):
            out += _chain(sel["steps"], item, where, tables, label)
    # a fault in the tables (a key the build cannot read) is met by every
    # item that reaches it: say it once
    return list(dict.fromkeys(out))


def _tables_file_problems(path: Path, tf) -> list[Problem]:
    """A tables_file that does not parse to a mapping, which load_spec
    would let through as a YAMLError or an AttributeError in its merge;
    or its keys that are no keys (a bool, which load_spec refuses with a
    ValueError, a null), each a Problem at its merged path."""
    if not isinstance(tf, str):
        return []
    tf_path = path.parent / tf
    if not tf_path.exists():
        return []               # load_spec says it is not found
    if tf_path.is_dir():
        return [Problem("params.tables_file", f"{tf}: is a directory, not a "
                                              f"tables file", "tables")]
    try:
        data = yaml.safe_load(tf_path.read_text("utf-8"))
    except UnicodeDecodeError as exc:
        return [Problem("params.tables_file", f"{tf}: is not UTF-8 text "
                                              f"({exc})", "tables")]
    except OSError as exc:
        return [Problem("params.tables_file", f"{tf}: cannot be read "
                                              f"({exc})", "tables")]
    except yaml.YAMLError as exc:
        return [Problem("params.tables_file", f"{tf}: does not parse: {exc}",
                        "tables")]
    if data is not None and not isinstance(data, dict):
        return [Problem("params.tables_file", f"{tf}: must be a mapping of "
                                              f"tables, not a "
                                              f"{type(data).__name__}",
                        "tables")]
    return _checkable(data, "params.tables", "tables")[1]


def _refs_problems(spec: dict) -> list[Problem]:
    """The spec's {ref: NAME} lines resolved as build_from_spec resolves
    them (spec_alignments, then placement.resolve_refs), a failure a
    Problem at the ref's path. spec_params skips resolve_refs when the
    spec names no alignments file, leaving the ref for the family to
    fail on (a KeyError deep in it); resolve_refs itself refuses it, so
    it is called here either way."""
    from bimforge.author.families.registry import spec_alignments
    from bimforge.author.placement import resolve_refs
    try:
        alignments = spec_alignments(spec)
    except yaml.YAMLError as exc:
        return [Problem("project.alignments", f"does not parse: {exc}",
                        "schema")]
    except AttributeError:
        # load_alignments reads doc.get("alignments") of whatever parsed
        return [Problem("project.alignments",
                        f"{(spec.get('project') or {}).get('alignments')}: "
                        f"must be a mapping with an `alignments:` mapping",
                        "schema")]
    except (ValueError, KeyError, TypeError, OSError) as exc:
        msg = str(exc.args[0]) if exc.args else str(exc)
        return [Problem("project.alignments", msg, "schema")]
    try:
        resolve_refs(spec.get("params") or {}, alignments)
    except (ValueError, KeyError) as exc:
        # resolve_refs names the ref it fails on: "params.alignment: ..."
        msg = str(exc.args[0]) if exc.args else str(exc)
        where = re.match(r"(params\.[a-z_]+):", msg)
        return [Problem(where.group(1) if where else "params", msg,
                        "schema")]
    return []


def _second_pass(path: Path, doc: dict, family_paths) -> list[Problem]:
    """The spec as load_spec resolves it: its refs, then each selector
    against the tables it resolves: the error a build would meet at the
    family, found before it."""
    name = doc["family"]
    sels = selectors(name, family_paths)
    tschema = tables_schema(name, family_paths)
    from bimforge.author.families.registry import load_spec
    raw = doc.get("params") or {}
    bad = _tables_file_problems(path, raw.get("tables_file"))
    if bad:
        return bad
    try:
        spec = load_spec(path)
    except yaml.YAMLError as exc:
        return [Problem("params.tables_file", f"does not parse: {exc}",
                        "tables")]
    except (ValueError, KeyError) as exc:
        # a failure about the tables is the tables'; anything else
        # (alignments, placement, a regex) is the spec's. This relies on
        # registry's messages naming the key: _load_tables_pack's
        # "tables_pack ..." and load_spec's "tables_file ... not found"
        msg = str(exc.args[0]) if exc.args else str(exc)
        key = next((k for k in ("tables_pack", "tables_file")
                    if k in msg), None)
        if key:
            return [Problem(f"params.{key}", msg, "tables")]
        return [Problem("(spec)", msg, "schema")]
    refs = _refs_problems(spec)
    if "tables" in raw and ("tables_file" in raw or "tables_pack" in raw):
        # exception 2, silently lost: load_spec builds params.tables from
        # the packs and the file alone
        refs.append(Problem(
            "params.tables", "load_spec replaces inline tables with the "
            "merged tables_file/tables_pack tables: give one or the other",
            "schema"))
    if not sels and not tschema:
        return refs     # nothing to hold the tables to
    tables = (spec.get("params") or {}).get("tables") or {}
    if tschema:
        checked, out = _checkable(tables, "params.tables", "tables")
        out += [Problem(_spec_path(["params", "tables", *e.absolute_path],
                                   {"params": {"tables": checked}}),
                        _message(e), "tables")
                for e in _errors(_validator_class()(tschema), checked)]
        if out:
            return refs + out
    label = spec.get("_tables_standard") or "the spec's tables"
    out = []
    for sel in sels:
        out += _check_selector(sel, raw, tables, label)
    # several selectors may meet one fault (a missing table they all start
    # at): say it once
    return refs + list(dict.fromkeys(out))


_TOKEN = re.compile(r"\[\d+\]|[^.\[\]]+")


def _resolve(node, root: dict):
    """A node with its `#/$defs/<name>` reference followed (pointer
    escapes undone, as `escape_pointer` wrote them)."""
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/$defs/"):
            return {}
        name = ref[len("#/$defs/"):].replace("~1", "/").replace("~0", "~")
        node = root.get("$defs", {}).get(name, {})
    return node


def declared(schema: dict, read_path: str) -> bool:
    """Whether a params read (a TrackedParams path such as
    `headwalls[0].openings[1].dia_ft`) is one the schema declares. An
    object with no `additionalProperties: false` declares everything
    under it."""
    def shaped(b):
        # a branch that spells out properties or items, its $ref followed
        b = _resolve(b, schema)
        return isinstance(b, dict) and ("properties" in b or "items" in b)

    def walk(node, tokens):
        node = _resolve(node, schema)
        if node is False:
            return False
        if not tokens:
            return True
        if node is True or node == {}:
            return True
        types = node.get("type")
        types = [types] if isinstance(types, str) else types
        if isinstance(types, list) and not {"object", "array"} & set(types):
            return False        # a scalar has nothing under it
        branches = [b for key in ("anyOf", "oneOf", "allOf")
                    for b in node.get(key, [])]
        branches += [node[k] for k in ("if", "then", "else") if k in node]
        if any(walk(b, tokens) for b in branches if shaped(b)):
            return True
        tok, rest = tokens[0], tokens[1:]
        if tok.startswith("["):
            items = node.get("items")
            return items is None or walk(items, rest)
        props = node.get("properties") or {}
        if tok in props:
            return walk(props[tok], rest)
        extra = node.get("additionalProperties", True)
        return extra is not False and walk(
            extra if isinstance(extra, dict) else {}, rest)
    return walk(schema, _TOKEN.findall(read_path))


def tracked_reads(spec_path, family_paths=()) -> tuple[set, set]:
    """(seen, tried): the params paths a family reads, and those it asks
    for, building `spec_path` as `est-bim build` does up to the gate: the
    model, the paycodes, then the pre-emit checks (a check may read a
    param). Nothing is written. A spec with a terrain: block needs its
    ground fetched for a family that takes it (road-corridor)."""
    from bimforge.author import gate, paycodes as pc_mod
    from bimforge.author.families.registry import (
        get, load_spec, spec_alignments, spec_params)
    from bimforge.author.params_tracking import ProbingParams
    from bimforge.author.project import ProjectContext
    spec = load_spec(spec_path)
    builder = get(spec["family"], family_paths)
    ctx = ProjectContext.from_spec(spec["project"])
    params = spec_params(spec, spec_alignments(spec))
    terrain = spec.get("_terrain")
    if terrain is not None and getattr(builder, "takes_terrain", False):
        params = dict(params)
        params["terrain"] = terrain
    tracked = ProbingParams(params)
    model = builder(tracked, ctx)
    pc = pc_mod.load(spec["paycodes"])
    pc_mod.apply(model, pc)
    gate.run_pre(model, pc)
    return tracked.seen(), tracked.tried()


def _param_node(schema: dict, dotted: str) -> dict | None:
    """The schema node of a dotted params path (`headwalls[].design_h_ft`;
    "" is the schema itself), or None where the schema does not spell it
    out as properties and items."""
    node = schema
    for part in filter(None, dotted.split(".")):
        many = part.endswith("[]")
        props = node.get("properties") if isinstance(node, dict) else None
        node = (props or {}).get(part[:-2] if many else part)
        if many and isinstance(node, dict):
            node = node.get("items")
        if not isinstance(node, dict):
            return None
    return node


def _step_params(steps) -> list[str]:
    """The params a selector's steps read, in order (group, round_up)."""
    out = []
    for step in steps:
        names = ([step["group"]] if "group" in step
                 else _round_up_names(step) if "round_up" in step else [])
        out += [n for n in names if n not in out]
    return out


def _describe(sel: dict, tables: dict, label: str) -> str:
    """A selector as one description line: the tables it walks in `label`,
    step by step, and the params that pick each row."""
    level, parts = tables, []
    for step in sel["steps"]:
        if "into" in step:
            parts.append(str(step["into"]))
            level = level.get(step["into"]) if isinstance(level, dict) \
                else None
        elif "into_any" in step:
            parts.append(" or ".join(step["into_any"]))
            level = None
        elif "group" in step:
            m = step.get("map")
            if m is not None:
                targets = [str(t) for t in m.values()
                           if not isinstance(level, dict) or t in level]
            else:
                targets = ([str(k) for k in level]
                           if isinstance(level, dict) else [])
            parts.append(f"{step['group']} picks one of: "
                         f"{', '.join(targets)}" if targets
                         else f"{step['group']} picks a table")
            level = None
        else:
            names = " x ".join(_round_up_names(step))
            grace = float(step.get("grace", 0.0))
            parts.append((f"the first row whose {step['field']} covers "
                          if "field" in step else
                          "the smallest row covering ") + names
                         + (f" (+{grace:g} grace)" if grace else ""))
            level = None
    where = sel.get("where")
    only = (f", for items with {', '.join(map(str, where))} as listed"
            if where else "")
    return (f"checked against {label}: {' > '.join(parts)}{only} "
            f"(est-bim spec-check)")


def _walk_into(steps, tables):
    """(level, at) after a run of into steps, or (None, at) when the
    tables lack one."""
    level, at = tables, []
    for step in steps:
        if not isinstance(level, dict) or step["into"] not in level:
            return None, at
        level = level[step["into"]]
        at.append(step["into"])
    return level, at


def _only_into(steps) -> bool:
    return all(set(s) == {"into"} for s in steps)


def _bound(sel: dict, tables: dict, label: str):
    """(maximum, minimum or None, the last key, the key's value plus any
    grace, for the description) for a selector whose steps
    are all into plus one final single-param round_up, over every item
    (no where): the one bound a static schema can carry honestly. None
    for any other selector, or tables that do not parse (check_spec
    names those)."""
    *head, last = sel["steps"]
    if sel.get("where") or not _only_into(head) or "round_up" not in last \
            or len(_round_up_names(last)) != 1:
        return None
    level, at = _walk_into(head, tables)
    if not isinstance(level, list if "field" in last else dict):
        return None
    parsed, bad = _parsed_keys(level, last, at, label)
    if bad or not parsed:
        return None
    _, kv, shown = max(parsed, key=lambda t: t[1])
    low = float(last["min"]) if "min" in last else None
    grace = float(last.get("grace", 0.0))
    # exactly what _covers accepts: v <= k + grace with a grace, else
    # k + 1e-9 >= v (the lookups' tolerance), so the schema and check_spec
    # agree to the last float
    top = kv[0] + grace if grace else kv[0] + 1e-9
    return top, low, shown, kv[0] + grace


def _group_enum(sel: dict, param: str, node: dict, tables: dict):
    """The enum a selector's first group step gives its param, or None:
    the param's own enum kept to the values that have a table (matched as
    the build matches them), or, with a plain "{}" format, no map and no
    cast on a string param, the keys themselves. Only when every step
    before it is into and the selector takes every item (no where)."""
    if sel.get("where"):
        return None
    steps = sel["steps"]
    i = next((n for n, s in enumerate(steps) if "group" in s), None)
    if i is None or steps[i]["group"] != param or not _only_into(steps[:i]):
        return None
    step = steps[i]
    level, _ = _walk_into(steps[:i], tables)
    if not isinstance(level, dict):
        return None
    if isinstance(node.get("enum"), list):
        return [v for v in node["enum"]
                if _group_key(step, v, level)[0] is not None]
    if ("map" in step or "cast" in step
            or str(step.get("format", "{}")) != "{}"
            or node.get("type") != "string"
            or not all(isinstance(k, str) for k in level)):
        return None
    return sorted(level)


def _specialised(doc: dict, tables: dict, label: str) -> dict:
    """A schema doc's params with the merged `tables` written in, per
    selector: a maximum (and minimum) where _bound gives one, a group
    param's enum where _group_enum gives one, and on every param the
    selector reads, a description line naming the tables it is checked
    against."""
    schema = copy.deepcopy(doc["params"])
    for sel in doc.get("selectors") or []:
        check_selectors_defined([sel])
        item = _param_node(schema, sel.get("each", ""))
        if item is None:
            continue
        line = _describe(sel, tables, label)
        bound = _bound(sel, tables, label)
        for param in _step_params(sel["steps"]):
            node = _param_node(item, param)
            if node is None:
                continue
            said = line
            if bound and param in _round_up_names(sel["steps"][-1]):
                top, low, shown, value = bound
                node["maximum"] = min(node.get("maximum", top), top)
                if low is not None:
                    node["minimum"] = max(node.get("minimum", low), low)
                said = f"at most {value:g} (the last row, {shown}): {line}"
            enum = _group_enum(sel, param, node, tables)
            if enum is not None:
                node["enum"] = enum
            text = node.get("description", "")
            if said not in text.split("\n"):
                node["description"] = f"{text}\n{said}" if text else said
    return schema


def specialise(name: str, refs, family_paths=()) -> dict:
    """Family `name`'s params schema with the tables packs `refs` (one
    ref or a list, merged in order as load_spec merges a tables_pack)
    written into it, for an agent writing a spec against one agency's
    tables; the shipped schema stays agency-neutral. A selector whose
    steps are all into plus one final single-param round_up gives that
    param a maximum, the last row's value plus its grace (or, with none,
    plus the lookups' 1e-9 tolerance, as _covers compares); a group step
    may keep its param's enum to the values that have a table. Any other
    bound (pairwise, as box culvert's span x height; or grouped, as B3's
    H per wall type) cannot be put in a static schema honestly: the
    params it reads get a description line naming the tables instead,
    which est-bim spec-check holds the spec to. A family with no
    selectors comes back as family_schema gives it.

    Raises KeyError for a family that declares no schema, ValueError for
    a ref that names no packaged table, or for no refs at all when the
    family has selectors (a family without may take [])."""
    from bimforge.author.families.registry import (_load_tables_pack,
                                                   _merge_tables,
                                                   _pack_label)
    doc = _schema_doc(name, family_paths)
    if doc is None:
        raise KeyError(f"{name!r} declares no schema")
    refs = [refs] if isinstance(refs, str) else list(refs)
    if not refs and doc.get("selectors"):
        raise ValueError(f"{name}: name a tables pack to specialise against")
    tables: dict = {}
    for ref in refs:
        # a copy: a later pack's merge must not reach a cached table
        _merge_tables(tables, copy.deepcopy(_load_tables_pack(name, ref)))
    label = " + ".join(_pack_label(r) for r in refs) or "no tables pack"
    return _standalone(_specialised(doc, tables, label))
