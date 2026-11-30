"""Draft a family schema from what the family reads on its specs (W.14).

    python scripts/draft_family_schema.py culvert-headwall

Builds each example and conformance spec of the family with probing params
(the model, the paycodes and the pre-emit gate, as `est-bim build` does) and
prints a skeleton: every key read, with the JSON type of the values seen,
`required?` on a key every item carried, and `read, absent on every spec`
on a key the family asks for that no spec sets (an optional parameter).
Write the real schema from the family's code; this only makes sure nothing
read is forgotten. A family that takes terrain (road-corridor) may fetch
ground over the network or from the cache; a spec with a terrain: block for
another family is built as the tests do, with the ground answered locally.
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
from bimforge.author.spec_schema import tracked_reads  # noqa: E402

JSON = {bool: "boolean", int: "integer", float: "number", str: "string",
        list: "array", dict: "object", type(None): "null"}


def _specs(family: str):
    dirs = [Path(str(files("bimforge.author") / "examples")),
            ROOT / "bimforge" / "bim" / "tests" / "conformance_specs"]
    for d in dirs:
        for p in sorted(d.glob("*.spec.yaml")):
            if yaml.safe_load(p.read_text("utf-8")).get("family") == family:
                yield p


def _in_tables(path: str) -> bool:
    """A read under params.tables (the row format's, not the params'):
    tables itself, tables.x or tables[0], not tables_pack."""
    return path == "tables" or path.startswith(("tables.", "tables["))


def _value(params, path):
    node = params
    for tok in path.replace("[", ".[").split("."):
        if not tok:
            continue
        node = node[int(tok[1:-1])] if tok.startswith("[") else node[tok]
    return node


def _shape(path: str) -> str:
    return "".join("[]" if t.startswith("[") else f".{t}"
                   for t in path.replace("[", ".[").split(".")
                   if t).lstrip(".")


def _parent(path: str) -> str:
    """The item or object a key sits in: `a[2].b` -> `a[2]`."""
    return path.rpartition(".")[0]


def main(family: str) -> int:
    types = defaultdict(set)
    present = defaultdict(int)       # shape -> times read
    absent = set()
    builder = get(family)
    for spec in _specs(family):
        loaded = load_spec(spec)
        if loaded.get("_terrain") is not None:
            if getattr(builder, "takes_terrain", False):
                pass                  # fetches its ground itself
            else:
                from bimforge.terrain.testing import offline
                import pytest
                mp = pytest.MonkeyPatch()
                offline(mp)
        try:
            seen, tried = tracked_reads(spec)
        except Exception as exc:     # a spec that cannot build here
            print(f"# skipped {spec.name}: {exc}", file=sys.stderr)
            continue
        raw = spec_params(loaded, spec_alignments(loaded))
        for path in seen:
            if _in_tables(path):
                continue
            shape = _shape(path)
            types[shape].add(JSON.get(type(_value(raw, path)),
                                      type(_value(raw, path)).__name__))
            present[shape] += 1
        for path in tried - seen:
            if not _in_tables(path):
                absent.add(_shape(path))
        print(f"# read on {spec.name}", file=sys.stderr)
    # a key is `required?` when every parent object that was read carried it
    for shape, kinds in sorted(types.items()):
        parent = _parent(shape)
        mark = ("  required?" if not shape.endswith("[]") and parent
                and present[shape] == present[parent] else "")
        print(f"{shape}: {sorted(kinds)}{mark}")
    for shape in sorted(absent - set(types)):
        print(f"{shape}: read, absent on every spec")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
