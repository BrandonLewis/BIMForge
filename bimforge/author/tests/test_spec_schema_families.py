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


def _in_tables(path: str) -> bool:
    """Whether a params read is under params.tables (the row format's,
    not the params schema's): tables itself, tables.x or tables[0]."""
    return path == "tables" or path.startswith(("tables.", "tables["))


def test_only_a_read_under_tables_is_the_tables():
    assert _in_tables("tables") and _in_tables("tables.d90")
    assert _in_tables("tables[0]")
    assert not _in_tables("tables_pack") and not _in_tables("tablesx.a")


def _family(path: Path) -> str:
    return yaml.safe_load(path.read_text("utf-8"))["family"]


@pytest.fixture(scope="session")
def staged(tmp_path_factory) -> Path:
    """The examples and the conformance specs in one directory, as the
    conformance suite builds them (_conformance.build_all): a conformance
    spec may name an example's tables or paycodes file. Anything a check
    writes beside a spec (a terrain cache) lands here, not in the tree."""
    out = tmp_path_factory.mktemp("specs")
    for entry in EXAMPLES.iterdir():
        if entry.name.endswith(".yaml"):
            (out / entry.name).write_bytes(entry.read_bytes())
    for entry in CONFORMANCE.iterdir():
        if entry.is_file():
            (out / entry.name).write_bytes(entry.read_bytes())
    return out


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
def test_a_spec_passes_check_spec(spec, staged):
    if _family(spec) in PENDING:
        pytest.skip(f"{_family(spec)}: its schema is PR 2's")
    problems = ss.check_spec(staged / spec.name)
    assert not problems, "\n".join(p.line() for p in problems)


def _reads(spec: Path, monkeypatch) -> set[str]:
    """Every params path the family reads or asks for building `spec`
    (ss.tracked_reads: the model, the paycodes and the pre-emit gate)."""
    from bimforge.author.families.registry import get, load_spec
    if load_spec(spec).get("_terrain") is not None:
        from bimforge.terrain.testing import offline
        offline(monkeypatch)       # the ground answered locally
        if getattr(get(_family(spec)), "takes_terrain", False):
            pytest.skip("a terrain-taking family: its reads need the ground")
    seen, tried = ss.tracked_reads(spec)
    return seen | tried


@pytest.mark.parametrize("spec", SPECS, ids=lambda p: p.stem)
def test_every_parameter_a_family_reads_is_declared(spec, monkeypatch,
                                                    staged):
    name = _family(spec)
    if name in PENDING:
        pytest.skip(f"{name}: its schema is PR 2's")
    schema = ss.family_schema(name)
    assert schema, f"{name} declares no schema"
    undeclared = sorted(p for p in _reads(staged / spec.name, monkeypatch)
                        if not _in_tables(p)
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
    from bimforge import caltrans
    family = caltrans.FAMILIES[table]
    if family in PENDING:
        pytest.skip(f"{family}: its schema is PR 2's")
    schema = ss.tables_schema(family)
    assert schema, f"{family} reads {table} but its schema has no tables:"
    # spec-check's validator: an int is an integer, 7.0 is not
    errors = list(ss._validator_class()(schema).iter_errors(
        caltrans.load_table(table, edition)))
    assert not errors, [f"{list(e.absolute_path)}: {e.message}"
                        for e in errors[:10]]


def _schema_file(name: str) -> dict:
    """A shipped schema file as written (its params section)."""
    path = Path(str(files("bimforge.author.families") / "schemas")) / (
        f"{name}.yaml")
    return yaml.safe_load(path.read_text("utf-8"))["params"]


def _run_schema(name: str) -> dict:
    return _schema_file(name)["properties"]["runs"]["items"]


def _end_block_minimums(run: dict) -> dict:
    """{blocks: minimum} of straight_length_ft: the property's own (no
    block), the rule that holds unless both ends are none (one block) and
    the rule that holds unless either is (two)."""
    out = {0: run["properties"]["straight_length_ft"]["minimum"]}
    for rule in run["allOf"]:
        m = (((rule.get("then") or {}).get("properties") or {})
             .get("straight_length_ft") or {}).get("minimum")
        cond = (rule.get("if") or {}).get("not") or {}
        if m is not None and "allOf" in cond:
            out[1] = m
        elif m is not None and "anyOf" in cond:
            out[2] = m
    return out


@pytest.mark.parametrize("family, module, const", [
    ("concrete-barrier-732sw", "barrier_732sw_endblock", "ENDBLOCK_LEN"),
    ("concrete-barrier-842", "barrier_842_endblock", "ENDBLOCK_842_LEN")])
def test_the_end_block_minimums_are_the_build_s(family, module, const):
    import importlib
    import math
    L = getattr(importlib.import_module(f"bimforge.author.{module}"), const)
    mins = _end_block_minimums(_run_schema(family))
    assert set(mins) == {0, 1, 2}
    for n, m in mins.items():
        # build_barrier: run_len = length - L * n_blocks; run_len < 2.0 fails
        assert m == L * n + 2.0, (n, m)
        assert m - L * n >= 2.0
        assert math.nextafter(m, 0.0) - L * n < 2.0


def test_the_trench_minimum_is_the_build_s():
    from bimforge.author.families import concrete_barrier_842 as cb
    trench = [r["then"]["properties"]["straight_length_ft"]["minimum"]
              for r in _run_schema("concrete-barrier-842")["allOf"]
              if (r.get("if") or {}).get("properties", {}).get(
                  "base_kind") == {"const": "trench"}]
    assert trench == [cb._TRENCH_MIN_LEN]


def test_the_reserved_run_name_pattern_is_rail_run_s():
    from bimforge.author.rail_run import _RESERVED_RUN_NAME_TOKENS
    assert all(c.isalpha() or c == " "
               for t in _RESERVED_RUN_NAME_TOKENS for c in t)
    want = "|".join("".join(f"[{c.upper()}{c.lower()}]" if c.isalpha() else c
                            for c in t) for t in _RESERVED_RUN_NAME_TOKENS)
    handrail = _run_schema("tubular-handrail")["properties"]["name"]
    assert handrail["not"]["pattern"] == want
    barrier = [r["else"]["properties"]["name"]["not"]["pattern"]
               for r in _run_schema("concrete-barrier-732sw")["allOf"]
               if "else" in r]
    assert barrier == [want]


#: the parts of the run block the two barrier files each write out, by path
#: from params
_SHARED_BARRIER_PATHS = [
    ("allOf",),
    ("properties", "alignment"),
    ("properties", "profile"),
    ("properties", "runs", "minItems"),
    ("properties", "runs", "items", "oneOf"),
    ("properties", "runs", "items", "dependentRequired"),
    ("properties", "runs", "items", "allOf", 0),
    ("properties", "runs", "items", "allOf", 1, "if"),
    ("properties", "runs", "items", "allOf", 2, "if"),
    *[("properties", "runs", "items", "properties", k)
      for k in ("straight_length_ft", "path", "on", "start_end", "end_end",
                "approach_end_block", "departure_end_block", "profile",
                "nose_profile")],
]


@pytest.mark.parametrize("path", _SHARED_BARRIER_PATHS,
                         ids=lambda p: ".".join(map(str, p)))
def test_the_two_barriers_write_their_shared_block_alike(path):
    def at(node):
        for k in path:
            node = node[k]
        return node
    assert at(_schema_file("concrete-barrier-732sw")) == at(
        _schema_file("concrete-barrier-842"))
