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
