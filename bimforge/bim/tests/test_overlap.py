"""Two materials in one place (G.2): the rule, the pair search and the IFC
reader. Every volume here is worked by hand from box corners."""
from __future__ import annotations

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
