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


# ---- the spec's formwork: choice, as the schema reads it (W.14) --------------
def _choice_errors(family, part, choice):
    """The schema errors of one wall or headwall whose formwork names
    `part`, at that key only."""
    jsonschema = pytest.importorskip("jsonschema")
    from bimforge.author import spec_schema as ss
    schema = ss.family_schema(family)
    key = "walls" if family == "standard-plan" else "headwalls"
    item = dict(schema["properties"][key]["items"],
                **{"$defs": schema["$defs"]})
    item.pop("required", None)
    item.pop("allOf", None)
    return list(jsonschema.Draft202012Validator(item).iter_errors(
        {"formwork": {part: choice}}))


@pytest.mark.parametrize("family,part", [
    ("standard-plan", "stem"), ("standard-plan", "footing"),
    ("pipe-headwall", "stem"), ("pipe-headwall", "footing"),
    ("pipe-headwall", "return_stem"), ("pipe-headwall", "return_footing")])
def test_the_schema_takes_what_chosen_faces_takes(family, part):
    for choice in (*fw.BY_COUNT, list(fw.FACES), ["front", "back", "start"], []):
        assert not _choice_errors(family, part, choice), choice
        fw.chosen_faces(choice)
    for choice in (6, -1, 2.5, True, "front", ["top"], ["front", "front"]):
        assert _choice_errors(family, part, choice), choice


def test_the_schema_refuses_a_part_the_family_does_not_form():
    assert _choice_errors("standard-plan", "return_stem", 4)
    assert _choice_errors("pipe-headwall", "wing", 4)
