# Caltrans 2025 Standard Plans — manifest and inventory

`manifest.json` records every source document read for the pack:

- `documents`: the 2025 Standard Plans book, its Errata No. 1 (the Revised
  Standard Plans of 2026-04-20), the 2025 Standard Specifications and the
  contract item code list, each with URL, sha256 and the date fetched;
- `files`: the Standard Plan sheets (URL and sha256 of each DGN) that the
  transcribed tables came from.

None of them is committed. Re-download the DGNs with
`scripts/fetch_caltrans_dgn.py`, which keeps the `documents` it finds; fetch
the documents from their recorded URLs.

`inventory.yaml` lists every sheet in the book (and the four the errata adds)
and every section of the specifications, each classed *type*, *detail* or *not
modelled* as `docs/agency-packs.md` defines. A *type* sheet is one the Caltrans
dictionary must hold a class for. `tests/test_caltrans_inventory.py` checks it.

`classes/` holds the dictionary's sources, one file per series of sheets
(`b.yaml`, `d.yaml`) and the properties they share (`properties.yaml`): each
class cites its sheet, its IFC class and why, the specification sections and
standard item codes that govern and pay for it, and what the sheet tabulates.
`notes` quote the sheet's limits; `unread` lists what could not be read off
the sheet, never guessed. `scripts/build_caltrans_dictionary.py` builds them
into `bimforge/caltrans/dictionary/caltrans-2025.bsdd.json` (bSDD import
format), and `tests/test_caltrans_dictionary.py` holds the two in step and
against the inventory.

`item-codes.yaml` is every standard item code of the 2026-04-20 list, with its
unit, its specification section, whether it is a final pay item, and the
PAYMENT clause that measures it, quoting that clause's sentences where they
define the item's payment quantity by name. Where it is given, `subsection`
is the specification subsection that describes the item's work (`13-4` Job
Site Management); its PAYMENT clause may be that subsection's own
(`19-3.04`) or the section's general one (`13-1.04`), and some items have a
subsection but no clause that names them. It is a reading aid for finding
the item in the book: the dictionary does not carry it. The same script builds it into
the pay item dictionary, `caltrans-items-2025.bsdd.json`: a class per code,
related to the Caltrans types whose `pay_items` name it.
`tests/test_caltrans_items.py` checks it.

The tables are package data now: `bimforge/caltrans/tables/2025/`, read with
`bimforge.caltrans.load_table` or a spec's `params.tables_pack`. They are
hand-transcribed dimension, quantity and reinforcement tables from the
**Caltrans Standard Plans, 2025 edition** (California Department of
Transportation, <https://dot.ca.gov/programs/design/ccs-standard-plans-and-standard-specifications>):
B3 retaining walls, D80/D81 box culverts, D84 wingwalls, D89 pipe headwalls,
D90 headwalls. Public-agency source; cite the edition when you use them.

The production-catalog tests under `bimforge/author/tests/` validate the
transcription (for example `W == C + B` on every row). Set
`BIMFORGE_CALTRANS_TABLES` to validate a copy in another directory.
