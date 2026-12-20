"""What the overlap check (G.2, bimforge.bim.overlap) finds in each shipped
example, as a reader of its IFC finds it: two materials in one place that
the file does not declare may share it. Recorded from the census of every
example (G.2) so a change in what the examples report is seen here.

Each finding is concrete against concrete, bar against bar or steel against
steel: no example puts two other materials in one place. The catalogs
(pipe headwall, box culvert, culvert wingwall and its types) place their
alternatives together and allow them by name in the spec's
`gate: overlaps_allow`, which this reads as the gate does; they report
nothing else. Where an example has many findings of a kind (the B9 slabs'
bars, the 732SW barrier's pockets and posts), they are counted by kind,
the trailing number of each name read as N.

The road corridor reports none, but not because it was measured: its
courses are exact sweeps (IfcSectionedSolidHorizontal), which
ifcopenshell 0.9 draws open (IfcOpenShell#9820), so a reader of the file
alone cannot measure them, and each is "not measured". The gate measures
them on the model's own closed mesh (gate._model_solid); with those
stand-ins the corridor has no finding (test_corridor_fill_meets_courses).
The B9 slabs' bar chairs are swept disks the iterator cannot draw: not
measured either.

The posts against the lower rail (tubular handrail, 732SW) sit at the
floor: each shares 0.0010003 cf, 0.03% over MIN_CF (0.001 cf), and 5.1% of
the post, well over MIN_SHARE. A change in the rail's tessellation or in
MIN_CF that moves them by that much drops or keeps all 18 at once.
"""
from __future__ import annotations

import re
from collections import Counter

import pytest

pytest.importorskip("ifcopenshell")
pytest.importorskip("manifold3d")

from bimforge.bim.tests._conformance import EXAMPLES, X3  # noqa: E402
from bimforge.bim.tests.test_conformance import (  # noqa: E402
    _built_or_skip, _spec_doc)

#: the role pairs an example may report, either way round
ROLES = {("host", "host"), ("bar", "bar"), ("steel", "steel")}

#: example -> its findings, each pair of names sorted ("pairs"), or by kind
#: ("pair_kinds", a name's trailing number read as N), and its elements not
#: measured by kind (the corridor's by the name before its stations)
EXPECTED = {
    "bridge-standard": {
        "pairs": [
            ("A1 abutment backwall", "span 1 superstructure"),
            ("A3 abutment backwall", "span 2 superstructure"),
            ("B2 bent cap", "B2 diaphragm cell 2"),
            ("B2 bent cap", "span 1 superstructure"),
            ("B2 bent cap", "span 2 superstructure"),
        ],
        "unmeasured_kinds": {},
    },
    "caltrans-b3-retaining-wall": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "caltrans-b3-slope-cases": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "caltrans-b3-wall-types": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "caltrans-b9-approach-slab": {
        "pair_kinds": {
            ("Abut 1 approach slab reinforcing bottom_long #10 N",
             "Abut 1 approach slab reinforcing edges edge_cont #10 N"): 1,
            ("Abut 1 approach slab reinforcing bottom_long #10 N",
             "Abut 1 approach slab reinforcing ties tie_u #5 N"): 76,
            ("Abut 1 approach slab reinforcing edges edge_tran #5 N",
             "Abut 1 approach slab reinforcing edges edge_tran #8 N"): 19,
            ("Abut 1 approach slab reinforcing edges edge_tran #8 N",
             "Abut 1 approach slab reinforcing top_tran #5 N"): 19,
            ("Abut 1 approach slab reinforcing ties tie_u #5 N",
             "Abut 1 approach slab reinforcing top_long #5 N"): 16,
        },
        "unmeasured_kinds": {
            "Abut 1 approach bar chair chair #5 N": 112,
        },
    },
    "caltrans-b9-approach-slab-types": {
        "pair_kinds": {
            ("Abut 2 approach slab reinforcing bottom_long #10 N",
             "Abut 2 approach slab reinforcing edges edge_cont #10 N"): 1,
            ("Abut 2 approach slab reinforcing ties tie_bent #5 N",
             "Abut 2 approach slab reinforcing ties tie_u #5 N"): 78,
            ("Abut 3 approach slab reinforcing ties tie_hook #5 N",
             "Abut 3 approach slab reinforcing ties tie_l #5 N"): 48,
            ("Abut 4 approach slab reinforcing bottom_long #7 N",
             "Abut 4 approach slab reinforcing ties tie_u #5 N"): 70,
            ("Abut 4 approach slab reinforcing bottom_tran #6 N",
             "Abut 4 approach slab reinforcing bottom_tran #6 N"): 10,
            ("Abut 4 approach slab reinforcing top_tran #5 N",
             "Abut 4 approach slab reinforcing top_tran #5 N"): 6,
        },
        "unmeasured_kinds": {
            "Abut 2 approach bar chair chair #5 N": 103,
            "Abut 3 approach bar chair chair #5 N": 24,
            "Abut 4 approach bar chair chair #5 N": 26,
        },
    },
    "caltrans-box-culvert": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "caltrans-culvert-wingwall": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "caltrans-culvert-wingwall-types": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "caltrans-d90-headwall": {
        "pairs": [
            ("EWOUT footing", "EWOUT wingwall left"),
            ("EWOUT headwall barrier rail", "EWOUT wingwall left"),
            ("EWOUT headwall barrier rail", "EWOUT wingwall right"),
            ("HWIN footing", "HWIN wingwall left"),
            ("HWIN footing", "HWIN wingwall right"),
        ],
        "unmeasured_kinds": {},
    },
    "caltrans-pipe-headwall": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "concrete-barrier-732sw": {
        "pair_kinds": {
            ("NB 732SW 732sw barrier",
             "NB 732SW pocket mortar N"): 18,
            ("NB 732SW 732sw barrier end block (approach) [start]",
             "NB 732SW pocket mortar N"): 1,
            ("NB 732SW 732sw barrier end block (departure) [end]",
             "NB 732SW pocket mortar N"): 1,
            ("NB 732SW lower rail",
             "NB 732SW post N"): 18,
        },
        "unmeasured_kinds": {},
    },
    "concrete-barrier-842": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "demo-box": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "pipe-supports": {
        "pairs": [
            ("PS-1 end plate", "PS-1 saddle plate"),
            ("PS-2 end plate", "PS-2 saddle plate"),
        ],
        "unmeasured_kinds": {},
    },
    "road-corridor": {
        "pairs": [],
        "unmeasured_kinds": {
            "AB lane": 15,
            "AB shoulder": 15,
            "HMA lane": 15,
            "HMA shoulder": 15,
            "PATH-AB path": 16,
            "PATH-HMA path": 16,
        },
    },
    "sacramento-county-9-26h-headwall": {
        "pairs": [],
        "unmeasured_kinds": {},
    },
    "spillway": {
        "pairs": [
            ("auxiliary spillway chute slab", "auxiliary spillway east wall footing"),
            ("auxiliary spillway chute slab", "auxiliary spillway west wall footing"),
        ],
        "unmeasured_kinds": {},
    },
    "tubular-handrail": {
        "pairs": [
            ("NB lower rail", "NB post 10"),
            ("NB lower rail", "NB post 11"),
            ("NB lower rail", "NB post 12"),
            ("NB lower rail", "NB post 13"),
            ("NB lower rail", "NB post 14"),
            ("NB lower rail", "NB post 15"),
            ("NB lower rail", "NB post 16"),
            ("NB lower rail", "NB post 17"),
            ("NB lower rail", "NB post 18"),
            ("NB lower rail", "NB post 19"),
            ("NB lower rail", "NB post 2"),
            ("NB lower rail", "NB post 3"),
            ("NB lower rail", "NB post 4"),
            ("NB lower rail", "NB post 5"),
            ("NB lower rail", "NB post 6"),
            ("NB lower rail", "NB post 7"),
            ("NB lower rail", "NB post 8"),
            ("NB lower rail", "NB post 9"),
        ],
        "unmeasured_kinds": {},
    },
}


def _kind(name: str) -> str:
    return re.sub(r"\d+$", "N", name)


def test_every_example_is_recorded():
    assert set(EXPECTED) == set(EXAMPLES)


@pytest.mark.parametrize("name", EXAMPLES)
def test_each_example_reports_its_recorded_overlaps(built, name):
    from bimforge.bim.ifc_mesh import quiet_stdout
    from bimforge.bim.overlap import ifc_overlaps
    path = _built_or_skip(built, name, X3)
    allow = (_spec_doc(name).get("gate") or {}).get("overlaps_allow") or ()
    with quiet_stdout():
        found, unmeasured = ifc_overlaps(path, allow=[tuple(p) for p in allow])
    want = EXPECTED[name]
    assert {tuple(sorted((o.role_a, o.role_b))) for o in found} <= ROLES, [
        (o.a, o.b, o.role_a, o.role_b) for o in found]
    pairs = sorted(tuple(sorted((o.a, o.b))) for o in found)
    if "pair_kinds" in want:
        assert Counter(tuple(sorted((_kind(a), _kind(b)))) for a, b in pairs) == (
            Counter(want["pair_kinds"]))
    else:
        assert pairs == want["pairs"]
    if name == "road-corridor":
        assert Counter(n.split(" STA ")[0] for n, _why in unmeasured) == (
            Counter(want["unmeasured_kinds"]))
        assert {why for _n, why in unmeasured} == {"its body is not a closed solid"}
    else:
        assert Counter(_kind(n) for n, _why in unmeasured) == (
            Counter(want["unmeasured_kinds"]))
        assert {why for _n, why in unmeasured} <= {"its body could not be drawn"}
