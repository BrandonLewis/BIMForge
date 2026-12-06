import pytest

from bimforge import caltrans


def test_d90_catalog_fixed_rules_present():
    # the shipped pack (bimforge/caltrans/tables/2025): an old git-ignored
    # copy under data/ was read here, so the test skipped wherever it was
    # missing, CI included
    d90 = caltrans.load_table("d90-headwall")["d90"]

    # Wingwall types A/B/C: A/B straight, C is a wall. The barrier is Note
    # 2's option on Type B in Case 1; A and C carry none.
    wt = d90["wingwall_types"]
    assert set(wt) >= {"A", "B", "C"}
    assert wt["A"]["shape"] == "straight" and wt["B"]["shape"] == "straight"
    assert wt["C"]["shape"] == "wall"
    assert wt["B"]["barrier"] == "optional_case1"
    assert wt["A"]["barrier"] == wt["C"]["barrier"] == "none"
    for t in ("A", "B", "C"):
        assert wt[t]["b3_plans"], t   # each references B3 Type-1 standard plans

    # Pipe distribution reinforcing is RC-only; metal pipe uses hook bolts.
    pipe = d90["pipe"]
    assert pipe["distribution"]["material"] == "rc_only"
    assert 6 in pipe["distribution"]["sizes"]
    assert pipe["metal"] == "hook_bolts"
    # The Type A and B elevation, which the family holds the pipe to.
    from bimforge.author.families.culvert_headwall import (PIPE_COVER_FT,
                                                           PIPE_DIA_FT)
    assert (pipe["dia_min_ft"], pipe["dia_max_ft"]) == PIPE_DIA_FT == (5.0, 15.0)
    assert (pipe["cover_above_min_ft"], pipe["cover_above_max_ft"]) == \
        PIPE_COVER_FT == (1.0, 4.0)

    # The barrier is Caltrans Type 836 (36in = 3.0 ft) per B11-80.
    tcb = d90["barrier"]
    assert tcb["barrier_type"] == "836"
    assert tcb["h_ft"] == pytest.approx(3.0)

    # Design material properties transcribed from the sheet.
    dz = d90["design"]
    assert dz["fc_psi"] == 3600 and dz["fy_psi"] == 60000
    # the hoops' lap is computed from the same two
    from bimforge.author.culvert_headwall_rebar import FC_PSI, FY_PSI
    assert (FC_PSI, FY_PSI) == (dz["fc_psi"], dz["fy_psi"])
    assert dz["soil_unit_weight_pcf"] == 120 and dz["soil_phi_deg"] == 34
