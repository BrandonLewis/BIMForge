"""G.8: formwork area by face, in the element's own direction."""
import math

import pytest

from bimforge.author import formwork as fw

L, W, H = 10.0, 2.0, 5.0


def _sheet(c, b=1):
    """The estimating sheet's formula, verbatim (B count, C surfaces)."""
    F, G, Hh = L, W, H
    return {0: 0, 1: b * F * G, 2: b * 2 * F * Hh,
            3: b * (2 * F * Hh + G * Hh),
            4: b * (2 * F * Hh + 2 * G * Hh),
            5: b * (F * G + 2 * F * Hh + 2 * G * Hh)}[c]


@pytest.mark.parametrize("c", [0, 1, 2, 3, 4, 5])
def test_box_matches_the_estimating_sheet(c):
    q, ps, formula = fw.formwork(fw.box_faces(L, W, H), fw.faces_for(c),
                                 box=True)
    assert q["form_sf"] == pytest.approx(_sheet(c))
    assert ps["BIMForge_Formwork"]["FormSurfaces"] == c
    assert formula is not None
    # the formula, evaluated over the quantity names, gives the same number
    assert eval(formula, {"Length": L, "Width": W, "Height": H}) == \
        pytest.approx(_sheet(c))


def test_unknown_count_refused():
    with pytest.raises(ValueError):
        fw.faces_for(6)


def test_battered_side_measured_on_its_slope_no_formula():
    q, _ps, formula = fw.formwork(fw.battered_faces(L, 1.0, H, 0.25),
                                  ("front", "back"), box=False)
    assert q["form_sf"] == pytest.approx(L * H + L * H * math.hypot(1, 0.25))
    assert formula is None


def test_opening_taken_off_and_no_formula():
    q, _ps, formula = fw.formwork(fw.box_faces(L, W, H), ("front", "back"),
                                  box=True, less={"front": 3.0, "back": 3.0})
    assert q["form_sf"] == pytest.approx(2 * L * H - 6.0)
    assert formula is None


def test_segments_form_only_the_run_ends():
    assert fw.segment_faces(None, 0, 3) == ("front", "back", "start")
    assert fw.segment_faces(None, 1, 3) == ("front", "back")
    assert fw.segment_faces(None, 2, 3) == ("front", "back", "end")
    assert fw.segment_faces(None, 0, 1) == ("front", "back", "start", "end")
    assert fw.segment_faces(3, 0, 2) == ("front", "back")
    assert fw.segment_faces(5, 1, 2) == ("front", "back", "soffit", "end")


def test_ring_area():
    assert fw.ring_area([(0, 0), (2, 0), (2, 3), (0, 3)]) == pytest.approx(6)
