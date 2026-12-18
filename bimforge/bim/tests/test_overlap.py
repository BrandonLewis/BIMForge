"""Two materials in one place (G.2): the rule, the pair search and the IFC
reader. Every volume here is worked by hand from box corners."""
from __future__ import annotations

import re

import pytest

from bimforge.bim import overlap as ov
from bimforge.bim.schedule_state import Span


@pytest.mark.parametrize("cls, category, surface, want", [
    ("IfcEarthworksCut", "earth", False, "void"),
    ("IfcOpeningElement", None, False, "void"),
    ("IfcVoidingFeature", None, False, "void"),
    ("IfcGeographicElement", "earth", True, "void"),      # TERRAIN
    ("IfcWall", "concrete", True, "void"),                # any surface body
    ("IfcReinforcingBar", "steel", False, "bar"),
    ("IfcReinforcingMesh", "steel", False, "bar"),
    ("IfcTendon", "steel", False, "bar"),
    ("IfcMechanicalFastener", "steel", False, "fastener"),
    ("IfcFastener", "steel", False, "fastener"),
    ("IfcDiscreteAccessory", "steel", False, "fastener"),
    ("IfcFooting", "concrete", False, "host"),
    ("IfcPlate", "steel", False, "steel"),
    ("IfcMember", "aluminium", False, "steel"),
    ("IfcEarthworksFill", "earth", False, "solid"),
    ("IfcCourse", "stone", False, "solid"),
    ("IfcBuildingElementProxy", None, False, "solid"),    # no material named
])
def test_role(cls, category, surface, want):
    assert ov.role(cls, category, surface) == want


# the rule written out by hand: host holds bar/fastener/steel; a fastener
# sits in bar/fastener/steel; every other pair of material is a finding
ALLOWED = {frozenset(p) for p in (
    ("host", "bar"), ("host", "fastener"), ("host", "steel"),
    ("fastener", "bar"), ("fastener",), ("fastener", "steel"))}
MATERIAL = ("host", "bar", "fastener", "steel", "solid")


@pytest.mark.parametrize("a", MATERIAL)
@pytest.mark.parametrize("b", MATERIAL)
def test_allowed_by_role(a, b):
    assert ov.allowed_by_role(a, b) == (frozenset((a, b)) in ALLOWED)


@pytest.mark.parametrize("a, b, want", [
    (None, None, True),                                   # both stand throughout
    (Span("2027-01-10", None, ()), None, True),           # one never goes
    (Span(None, "2027-01-10", ()), Span("2027-01-10", None, ()), False),
    (Span(None, "2027-01-10", ()), Span("2027-01-09", None, ()), True),
    (Span("2027-01-01", "2027-01-05", ()), Span("2027-01-05", "2027-01-09", ()), False),
    (Span("2027-01-01", "2027-01-06", ()), Span("2027-01-05", "2027-01-09", ()), True),
    (Span("2027-01-05", "2027-01-05", ()), None, False),  # appears as it goes
])
def test_share_a_day(a, b, want):
    assert ov.share_a_day(a, b) is want
    assert ov.share_a_day(b, a) is want


def _d(**kw):
    return ov.Declared(**kw)


def test_declared_voiding_is_never_a_pair():
    d = _d(voiding={"cut"})
    assert ov.judge("cut", "host", "wall", "host", d, {}) == "void"


def test_parts_never_meet_their_whole():
    d = _d(parent={"bar 1": "cage", "cage": "pier"})
    assert ov.judge("bar 1", "bar", "pier", "host", d, {}) == "aggregate"
    assert ov.judge("pier", "host", "bar 1", "bar", d, {}) == "aggregate"
    # siblings are not exempt: two bars of one cage are judged
    d2 = _d(parent={"bar 1": "cage", "bar 2": "cage"})
    assert ov.judge("bar 1", "bar", "bar 2", "bar", d2, {}) is None


def test_declared_interference_allows_concrete_in_concrete():
    d = _d(interfering={frozenset(("a", "b"))})
    assert ov.judge("a", "host", "b", "host", d, {}) == "interference"


def test_a_realizing_bolt_may_overlap_what_it_connects_but_they_may_not():
    d = _d(realizing={frozenset(("bolt", "p1")), frozenset(("bolt", "p2"))})
    assert ov.judge("bolt", "fastener", "p1", "steel", d, {}) == "realizes"
    assert ov.judge("p1", "steel", "p2", "steel", d, {}) is None


def test_demolish_against_new_with_no_schedule():
    d = _d(status={"old": "DEMOLISH", "new": "NEW", "kept": "EXISTING",
                   "shore": "TEMPORARY"})
    assert ov.judge("old", "host", "new", "host", d, {}) == "status"
    assert ov.judge("new", "host", "old", "host", d, {}) == "status"
    assert ov.judge("old", "host", "shore", "steel", d, {}) == "status"
    assert ov.judge("kept", "host", "new", "host", d, {}) is None


def test_a_schedule_that_moves_both_governs_status():
    d = _d(status={"old": "DEMOLISH", "new": "NEW"})
    apart = {"old": Span(None, "2027-03-01", ()),
             "new": Span("2027-03-01", None, ())}
    assert ov.judge("old", "host", "new", "host", d, apart) == "schedule"
    both_up = {"old": Span(None, "2027-03-02", ()),
               "new": Span("2027-03-01", None, ())}
    assert ov.judge("old", "host", "new", "host", d, both_up) is None
    # one element moved: the schedule cannot part them, Status decides
    one = {"new": Span("2027-03-01", None, ())}
    assert ov.judge("old", "host", "new", "host", d, one) == "status"


def test_roles_decide_what_nothing_declares():
    d = _d()
    assert ov.judge("bar", "bar", "wall", "host", d, {}) == "role"
    assert ov.judge("bar 1", "bar", "bar 2", "bar", d, {}) is None


m3 = pytest.importorskip("manifold3d")


def _cube(x0, y0=0.0, z0=0.0, size=2.0):
    return m3.Manifold.cube((size, size, size)).translate((x0, y0, z0))


def _item(i, role, solid):
    return ov.Item(i, f"el {i}", role, solid)


def test_two_concrete_cubes_sharing_half():
    found = ov.find_overlaps([_item("a", "host", _cube(0)),
                              _item("b", "host", _cube(1))], ov.Declared())
    (o,) = found
    assert {o.a, o.b} == {"el a", "el b"}
    assert o.volume_cf == pytest.approx(4.0, rel=1e-9)
    assert o.share == pytest.approx(0.5, rel=1e-9)
    assert ov.describe(o) == ('overlap: "el a" (concrete) and "el b" '
                              '(concrete) share 4.00 cf (0.148 cy), 50.0% '
                              'of "el a"')


def test_cubes_that_touch_report_nothing():
    assert ov.find_overlaps([_item("a", "host", _cube(0)),
                             _item("b", "host", _cube(2))],
                            ov.Declared()) == []


@pytest.mark.parametrize("w, found", [(0.0002, 0), (0.0005, 0), (0.003, 1)])
def test_the_floors(w, found):
    got = ov.find_overlaps([_item("a", "host", _cube(0)),
                            _item("b", "host", _cube(2 - w))], ov.Declared())
    assert len(got) == found


def test_a_bar_in_a_footing_is_allowed_and_crossing_bars_are_not():
    footing = _item("f", "host", _cube(0, size=4))
    bar1 = _item("b1", "bar", m3.Manifold.cube((4, 0.2, 0.2))
                 .translate((0, 1, 1)))
    bar2 = _item("b2", "bar", m3.Manifold.cube((0.2, 4, 0.2))
                 .translate((1.5, 0, 1)))
    (o,) = ov.find_overlaps([footing, bar1, bar2], ov.Declared())
    assert {o.a, o.b} == {"el b1", "el b2"}
    # the crossing: 0.2 x 0.2 x 0.2
    assert o.volume_cf == pytest.approx(0.008, rel=1e-9)


def test_far_apart_boxes_report_nothing():
    items = [_item(str(i), "host", _cube(10 * i)) for i in range(50)]
    assert ov.find_overlaps(items, ov.Declared()) == []


@pytest.mark.parametrize("pair, allowed", [
    (("^el a$", "^el b$"), True),
    (("^el b$", "^el a$"), True),          # either way round
    (("^el a$", "^el c$"), False),
])
def test_allow_by_name(pair, allowed):
    got = ov.find_overlaps([_item("a", "host", _cube(0)),
                            _item("b", "host", _cube(1))], ov.Declared(),
                           allow=[pair])
    assert (got == []) is allowed


@pytest.mark.parametrize("w, found", [(0.002, 0), (0.008, 1)])
def test_the_volume_floor_on_small_bodies(w, found):
    got = ov.find_overlaps([_item("a", "host", _cube(0, size=0.5)),
                            _item("b", "host", _cube(0.5 - w, size=0.5))],
                           ov.Declared())
    assert len(got) == found


def test_the_share_is_of_the_smaller_body():
    big = _item("big", "host", _cube(0))
    small = _item("small", "host", _cube(1.5, size=1.0))
    (o,) = ov.find_overlaps([big, small], ov.Declared())
    assert (o.a, o.b) == ("el small", "el big")
    assert (o.id_a, o.id_b) == ("small", "big")
    assert o.volume_cf == pytest.approx(0.5, rel=1e-9)
    assert o.share == pytest.approx(0.5, rel=1e-9)


def test_the_share_floor_is_of_the_smaller_body():
    big = _item("big", "host", _cube(0))
    small = _item("small", "host", _cube(2 - 0.004, size=1.0))
    assert len(ov.find_overlaps([big, small], ov.Declared())) == 1


def test_a_long_box_stays_in_the_sweep():
    a = _item("A", "host", m3.Manifold.cube((10, 1, 1)))
    b = _item("B", "host",
              m3.Manifold.cube((1, 1, 1)).translate((1, 50, 0)))
    c = _item("C", "host", m3.Manifold.cube((1, 1, 1)).translate((5, 0, 0)))
    (o,) = ov.find_overlaps([a, b, c], ov.Declared())
    assert {o.a, o.b} == {"el A", "el C"}
    assert o.volume_cf == pytest.approx(1.0, rel=1e-9)


def test_a_bad_allow_pattern_raises_even_with_no_pair():
    with pytest.raises(re.error):
        ov.find_overlaps([_item("a", "host", _cube(0))], ov.Declared(),
                         allow=[("(", "x")])
