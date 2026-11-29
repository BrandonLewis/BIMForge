"""`data/caltrans-2025/inventory.yaml` lists every 2025 Standard Plan sheet
and Standard Specification section, each classed type, detail or not modelled
(docs/agency-packs.md, "Order of work"). It decides what the Caltrans
dictionary must hold: every *type* sheet becomes a class.

The book itself is not committed, so these tests hold the inventory to what
can be checked without it: that it cites the manifest, that it is complete
and self-consistent, and that it agrees with the manifest's DGN sheets and the
tables already transcribed.
"""
import json
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CALTRANS = ROOT / "data" / "caltrans-2025"
INVENTORY = CALTRANS / "inventory.yaml"
MANIFEST = CALTRANS / "manifest.json"

CLASSES = {"type", "detail", "not modelled"}
SPEC_CLASSES = CLASSES | {"reserved"}

# Pages in the 2025 book's table of contents. The book's sheets run 1..615
# with no gaps; a sheet dropped from the inventory leaves a hole here.
BOOK_PAGES = 615


@pytest.fixture(scope="module")
def inventory():
    return yaml.safe_load(INVENTORY.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def plans(inventory):
    return {p["number"]: p for p in inventory["plans"]}


def test_every_source_is_a_manifest_document(inventory, manifest):
    """Cite everything: the inventory names its sources by manifest id."""
    ids = {d["id"] for d in manifest["documents"]}
    for role, doc_id in inventory["sources"].items():
        assert doc_id in ids, f"{role}: {doc_id} is not in manifest.json documents"


def test_manifest_documents_carry_url_and_digest(manifest):
    for doc in manifest["documents"]:
        assert doc["url"].startswith("https://dot.ca.gov/"), doc["id"]
        assert re.fullmatch(r"[0-9a-f]{64}", doc["sha256"]), doc["id"]
        assert doc["bytes"] > 0 and doc["fetched"], doc["id"]


def test_sheet_numbers_are_unique(inventory):
    numbers = [p["number"] for p in inventory["plans"]]
    assert len(set(numbers)) == len(numbers)


def test_the_book_is_covered_page_by_page(inventory):
    pages = sorted(p["page"] for p in inventory["plans"] if "page" in p)
    assert pages == list(range(1, BOOK_PAGES + 1))


def test_sheets_outside_the_book_come_from_the_errata(inventory):
    for p in inventory["plans"]:
        if "page" not in p:
            assert "revised" in p, f"{p['number']} has no book page and no RSP"


def test_every_sheet_is_classed(inventory):
    for p in inventory["plans"]:
        n = p["number"]
        assert p["class"] in CLASSES, n
        assert p["title"], n
        if p["class"] == "not modelled":
            assert p.get("reason"), f"{n}: not modelled without a reason"
        if p["class"] == "detail":
            assert p.get("of") or p.get("reason"), f"{n}: detail of nothing"


def test_details_belong_to_type_sheets(inventory, plans):
    for p in inventory["plans"]:
        for target in p.get("of", []):
            assert target in plans, f"{p['number']}: of {target}, not in the inventory"
            assert plans[target]["class"] == "type", (
                f"{p['number']}: of {target}, which is {plans[target]['class']}")


def test_revisions_cite_distinct_errata_pages(inventory):
    pages = [p[k]["errata_page"] for p in inventory["plans"]
             for k in ("revised", "cancelled") if k in p]
    assert len(set(pages)) == len(pages)
    assert all(page >= 1 for page in pages)


def sheet_number(dgn):
    """`2025__b03-01a.dgn` -> `B3-1A`, `2025__d086c.dgn` -> `D86C`."""
    stem = dgn.removeprefix("2025__").removesuffix(".dgn").upper()
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", stem)


@pytest.mark.parametrize("dgn,number", [
    ("2025__b03-01a.dgn", "B3-1A"), ("2025__b00-01.dgn", "B0-1"),
    ("2025__d080.dgn", "D80"), ("2025__d086c.dgn", "D86C"),
    ("2025__b11-200.dgn", "B11-200"),
])
def test_sheet_number_reads_the_dgn_name(dgn, number):
    assert sheet_number(dgn) == number


def test_every_manifest_dgn_is_an_inventory_sheet(manifest, plans):
    missing = [f["sheet"] for f in manifest["files"]
               if sheet_number(f["sheet"]) not in plans]
    assert not missing, missing


# The sheets the five transcribed tables come from (bimforge/caltrans/tables/2025/).
TABLE_SHEETS = ["B3-1A", "B3-3A", "B3-4A", "B3-7A", "D80", "D81", "D84", "D89A", "D90"]


@pytest.mark.parametrize("number", TABLE_SHEETS)
def test_transcribed_sheets_are_types(plans, number):
    assert plans[number]["class"] == "type"


def test_specifications_cover_every_section(inventory):
    sections = [s["section"] for s in inventory["specifications"]]
    assert sections == list(range(1, 100))


def test_every_section_is_classed(inventory):
    for s in inventory["specifications"]:
        assert s["class"] in SPEC_CLASSES, s["section"]
        assert s["title"] and s["division"], s["section"]
        if s["class"] in ("not modelled", "detail"):
            assert s.get("reason"), s["section"]
