import copy

import pytest

from bimforge import caltrans
from bimforge.author.approach_slab_section import (ApproachSlabSection,
                                                   length_from_type_key)

TABLE = caltrans.load_table("b9-structure-approach")


def test_length_from_type_key():
    assert length_from_type_key("type_n_30") == 30.0
    assert length_from_type_key("type_eq_10") == 10.0


def test_length_from_type_key_rejects_unkeyed():
    with pytest.raises(ValueError, match="_<length_ft>"):
        length_from_type_key("type_n")


def test_section_loads_the_packs_row():
    sec = ApproachSlabSection("type_r_10", TABLE)
    assert (sec.sheet, sec.length_ft, sec.length_varies) == ("B9-3", 10.0, False)
    assert sec.thickness_ft == 1.0 and sec.design_span_ft == 7.83
    assert sorted(sec.ties) == ["diaphragm_12", "diaphragm_9", "notch_extension_12",
                                "notch_extension_9", "seat_jsa", "seat_sealed"]
    assert sec.cover("top") == 2.0 and sec.cover("top", freeze_thaw=True) == 2.5
    assert ApproachSlabSection("type_n_30", TABLE).length_varies


def test_section_unknown_type_raises():
    with pytest.raises(ValueError, match="no approach-slab table row"):
        ApproachSlabSection("type_x_30", TABLE)


def test_tables_without_b9_name_the_pack():
    with pytest.raises(ValueError, match="caltrans/2025/b9-structure-approach"):
        ApproachSlabSection("type_n_30", {"type_n_30": {}})


@pytest.mark.parametrize("drop, message", [
    ("thickness_ft", "thickness_ft is required"),
    ("mats", "mats is required"),
    ("ties", "ties is required"),
])
def test_a_row_missing_what_the_build_reads_raises(drop, message):
    t = copy.deepcopy(TABLE)
    del t["b9"]["types"]["type_n_30"][drop]
    with pytest.raises(ValueError, match=message):
        ApproachSlabSection("type_n_30", t)


def test_a_missing_mat_or_detail_is_named():
    t = copy.deepcopy(TABLE)
    del t["b9"]["types"]["type_n_30"]["mats"]["top_tran"]
    with pytest.raises(ValueError, match="top_tran"):
        ApproachSlabSection("type_n_30", t)
    sec = ApproachSlabSection("type_eq_10", TABLE)
    with pytest.raises(ValueError, match="no 'diaphragm_9'"):
        sec.tie_bars("diaphragm_9")


def test_section_nonpositive_thickness_raises():
    t = copy.deepcopy(TABLE)
    t["b9"]["types"]["type_n_30"]["thickness_ft"] = 0.0
    with pytest.raises(ValueError, match="positive"):
        ApproachSlabSection("type_n_30", t)


def test_key_length_independent_of_row_length():
    t = copy.deepcopy(TABLE)
    t["b9"]["types"]["type_n_30"]["length_ft"] = 10.0
    sec = ApproachSlabSection("type_n_30", t)
    assert sec.length_ft == 10.0 and sec.key_length_ft == 30.0


def test_malformed_type_key_raises_at_construction():
    t = copy.deepcopy(TABLE)
    t["b9"]["types"]["type_n"] = t["b9"]["types"]["type_n_30"]
    with pytest.raises(ValueError, match="_<length_ft>"):
        ApproachSlabSection("type_n", t)
