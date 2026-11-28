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
    assert schema, f"{name} declares no schema"
    undeclared = sorted(p for p in _reads(spec)
                        if not p.startswith("tables")
                        and not ss.declared(schema, p))
    assert not undeclared, (f"{name} reads parameters its schema does not "
                            f"declare: {undeclared}")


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
