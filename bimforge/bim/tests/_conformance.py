"""The specs the conformance suite builds, and the build itself: the
`built` fixture (conftest.py) that test_conformance.py and
test_readiness.py share, so a run builds every spec once.
"""
from __future__ import annotations

from importlib.resources import files
from pathlib import Path

import pytest

EXAMPLES = sorted(e.name[:-len(".spec.yaml")]
                  for e in (files("bimforge.author") / "examples").iterdir()
                  if e.name.endswith(".spec.yaml"))
#: specs for the families no example builds, and options the examples
#: leave off; `conformance: schemas:` names the schemas one is built on
CONFORMANCE_SPECS = Path(__file__).with_name("conformance_specs")
VARIANTS = sorted(p.name[:-len(".spec.yaml")]
                  for p in CONFORMANCE_SPECS.glob("*.spec.yaml"))
X3, IFC4 = "IFC4X3_ADD2", "IFC4"
#: every writer is checked on both schemas it writes: IFC4X3 by default,
#: IFC4 a project's opt-out for viewers that cannot read 4X3
SCHEMAS = (X3, IFC4)


def schemas_of(doc: dict, name: str) -> tuple:
    """The schemas spec `name` is built on: its `conformance: schemas:`
    (read by this suite only; load_spec ignores the key), else every one.
    A list that names nothing, or a schema the suite does not build, is the
    spec's error: it would build on nothing while counting as built."""
    schemas = (doc.get("conformance") or {}).get("schemas", SCHEMAS)
    if not schemas:
        raise ValueError(f"{name}: conformance.schemas names no schema")
    bad = [s for s in schemas if s not in SCHEMAS]
    if bad:
        raise ValueError(f"{name}: conformance.schemas {bad} not among "
                         f"{list(SCHEMAS)}")
    return tuple(schemas)


def build_all(tmp_path_factory) -> dict:
    """{(name, schema): path of its IFC}: every example, and every
    conformance spec on the schemas it names, built as a user builds them,
    the IFC4 copy with `project: schema: IFC4`. A spec this interpreter
    cannot build (a terrain: block without bimforge[terrain]) maps to the
    reason, a str: its cases skip, the others still run."""
    import yaml

    from bimforge.author.families.registry import build_from_spec
    from bimforge.terrain.testing import missing_terrain_deps, offline
    no_terrain = missing_terrain_deps()
    out = {}
    for schema in SCHEMAS:
        tmp = tmp_path_factory.mktemp(f"conformance-{schema}")
        for entry in (files("bimforge.author") / "examples").iterdir():
            if entry.name.endswith(".yaml"):
                (tmp / entry.name).write_text(entry.read_text("utf-8"),
                                              "utf-8")
        for entry in CONFORMANCE_SPECS.iterdir():
            if entry.is_file():
                (tmp / entry.name).write_bytes(entry.read_bytes())
        for name in EXAMPLES + VARIANTS:
            spec = tmp / f"{name}.spec.yaml"
            doc = yaml.safe_load(spec.read_text("utf-8"))
            if schema not in schemas_of(doc, name):
                continue
            if doc.get("terrain") and no_terrain:
                out[name, schema] = (f"{name}: its terrain: block needs "
                                     f"{', '.join(no_terrain)} "
                                     f"(pip install bimforge[terrain])")
                continue
            if schema != X3:
                doc.setdefault("project", {})["schema"] = schema
                spec.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
            with pytest.MonkeyPatch.context() as mp:
                if doc.get("terrain"):
                    offline(mp)     # 3DEP answered locally: a flat DEM
                assert build_from_spec(str(spec)) == 0, (name, schema)
            out[name, schema] = tmp / doc["outputs"]["ifc"]
    return out
