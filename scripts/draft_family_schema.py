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
