"""C.13: a family's facility by default, and `project.facility: building`.

A spec that names no facility, built on IFC4X3, is written as its family's
facility with the family's default parts; `facility: building` asks for the
IfcBuilding > IfcBuildingStorey tree by name; IFC4 is unchanged.
"""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from bimforge.author.spatial import (FACILITY_KINDS, Facility,
                                     facility_default)


def test_building_is_a_kind():
    assert "building" in FACILITY_KINDS
    fac = Facility.from_spec("building")
    assert fac.is_building
    assert fac.facility_class is None and fac.part_class is None
    assert not Facility.from_spec("site").is_building
    assert not Facility.from_spec("bridge").is_building


@pytest.mark.parametrize("key", ["name", "predefined_type"])
def test_building_takes_no_name_or_type(key):
    with pytest.raises(ValueError, match=key):
        Facility.from_spec({"kind": "building", key: "X"})


def test_the_decorator_records_the_default():
    rules = [{"match": ".", "part": {"name": "Roadside",
                                     "predefined_type": "ROADSIDE",
                                     "usage_type": "LATERAL"}}]

    @facility_default("road", parts=rules)
    def build(params, ctx):
        return None

    d = build.facility_default
    assert (d.kind, d.predefined_type) == ("road", None)
    (rule,) = d.rules(model=None)
    assert (rule.pattern, rule.part.name, rule.part.usage_type) == (
        ".", "Roadside", "LATERAL")
    assert build(None, None) is None              # still the builder


def test_the_parts_may_follow_the_model():
    model = SimpleNamespace(elements=[SimpleNamespace(name="A1 stem")])

    @facility_default("bridge", predefined_type="GIRDER",
                      parts=lambda m: [{"match": "^A1 ",
                                        "part": m.elements[0].name[:2]}])
    def build(params, ctx):
        return None

    d = build.facility_default
    assert (d.kind, d.predefined_type) == ("bridge", "GIRDER")
    (rule,) = d.rules(model)
    assert rule.part.name == "A1"


def test_a_default_with_no_parts_has_no_rules():
    @facility_default("facility")
    def build(params, ctx):
        return None

    assert build.facility_default.rules(model=None) == []


@pytest.mark.parametrize("kind", ["building", "tunnel"])
def test_the_decorator_refuses_a_kind(kind):
    with pytest.raises(ValueError, match=kind):
        facility_default(kind)


def test_a_bad_rule_list_is_refused_when_declared():
    with pytest.raises(ValueError, match="needs 'match' and 'part'"):
        facility_default("road", parts=[{"match": "."}])


# ------------------------------------------------------------------ builds
from bimforge.author.tests._facility import (as_building, build_example,
                                             on_ifc4, without_facility)


def _ifc(path):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    return ifcopenshell.open(str(path))


def _roots(path) -> set:
    return {(e.GlobalId, e.is_a()) for e in _ifc(path).by_type("IfcRoot")}


def _civil(f) -> list:
    """The file's facilities that are not buildings."""
    return [x for x in f.by_type("IfcFacility") if not x.is_a("IfcBuilding")]


def test_facility_building_writes_the_old_tree(tmp_path, monkeypatch):
    from bimforge.author.families import registry
    # the tree a spec with no facility wrote before families had defaults
    monkeypatch.setattr(registry, "facility_default", lambda builder: None,
                        raising=False)
    built, _ = build_example(tmp_path / "building", "demo-box", as_building)
    plain, _ = build_example(tmp_path / "plain", "demo-box", without_facility)
    f = _ifc(built)
    assert f.by_type("IfcBuilding") and f.by_type("IfcBuildingStorey")
    assert not _civil(f)
    assert _roots(built) == _roots(plain)


def test_facility_building_on_ifc4_prints_no_note(tmp_path):
    built, err = build_example(tmp_path, "demo-box",
                               lambda t: on_ifc4(as_building(t)))
    assert _ifc(built).by_type("IfcBuildingStorey")
    assert "project.facility" not in err


_PLAIN = '''
from bimforge.author.families import demo_box


def build(params, ctx):
    return demo_box.build(params, ctx)


FAMILIES = {"c13-plain-box": build}
'''

_ROADSIDE = '''
from bimforge.author.families import demo_box
from bimforge.author.spatial import ROADSIDE_PARTS, facility_default


@facility_default("road", parts=ROADSIDE_PARTS)
def build(params, ctx):
    return demo_box.build(params, ctx)


FAMILIES = {"c13-roadside-box": build}
'''


@pytest.fixture
def family_dir(tmp_path):
    d = tmp_path / "families"
    d.mkdir()
    (d / "c13_plain_box.py").write_text(_PLAIN, "utf-8")
    (d / "c13_roadside_box.py").write_text(_ROADSIDE, "utf-8")
    return d


def test_a_family_with_no_default_keeps_the_building_tree(tmp_path,
                                                          family_dir):
    built, err = build_example(tmp_path / "b", "demo-box", without_facility,
                               family_paths=[family_dir],
                               family="c13-plain-box")
    f = _ifc(built)
    assert f.by_type("IfcBuildingStorey") and not _civil(f)
    assert "note: no project.facility" not in err


def test_a_spec_with_no_facility_gets_the_familys(tmp_path, family_dir):
    built, err = build_example(tmp_path / "b", "demo-box", without_facility,
                               family_paths=[family_dir],
                               family="c13-roadside-box")
    f = _ifc(built)
    assert not f.by_type("IfcBuilding") and not f.by_type("IfcBuildingStorey")
    (road,) = f.by_type("IfcRoad")
    assert road.Name == "Demo Box Structure"       # the project's name
    (part,) = f.by_type("IfcRoadPart")
    assert (part.Name, part.PredefinedType, part.UsageType) == (
        "Roadside", "ROADSIDE", "LATERAL")
    assert err.count("note: no project.facility") == 1
    assert ("family c13-roadside-box writes IfcRoad (set project.facility: "
            "building for the IfcBuilding tree)") in err


def test_a_declared_facility_is_not_replaced(tmp_path, family_dir):
    built, err = build_example(tmp_path / "b", "demo-box",
                               family_paths=[family_dir],
                               family="c13-roadside-box")
    f = _ifc(built)
    assert not f.by_type("IfcRoad")
    assert [x.is_a() for x in _civil(f)] == ["IfcFacility"]
    assert not f.by_type("IfcFacilityPart")         # no default parts
    assert "note: no project.facility" not in err


def test_a_declared_facility_with_no_name_keeps_the_models(tmp_path):
    # the default takes the project's name; a declared facility's is the
    # spec's own, and with none it is still the model's
    built, _ = build_example(
        tmp_path / "b", "demo-box",
        lambda t: without_facility(t).replace(
            "  guid_ns:", "  facility: {kind: road}\n  guid_ns:"))
    (road,) = _ifc(built).by_type("IfcRoad")
    assert road.Name == "demo-box"


_SEEING = '''
from bimforge.author.families import demo_box
from bimforge.author.spatial import facility_default

SEEN = []


@facility_default("road")
def build(params, ctx):
    SEEN.append(ctx.facility)
    return demo_box.build(params, ctx)


FAMILIES = {"c13-seeing-box": build}
'''


def test_the_family_builds_in_its_default_facility(tmp_path):
    # set before the build, not after: geometry a family sweeps with
    # origin=ctx and the alignments it declares must hold one context, or
    # emit_alignment writes the alignment twice
    d = tmp_path / "families"
    d.mkdir()
    (d / "c13_seeing_box.py").write_text(_SEEING, "utf-8")
    build_example(tmp_path / "b", "demo-box", without_facility,
                  family_paths=[d], family="c13-seeing-box")
    import c13_seeing_box
    assert [f.kind for f in c13_seeing_box.SEEN] == ["road"]


def test_the_default_fills_what_the_spec_leaves(tmp_path, family_dir):
    rule = ('spatial_parts:\n  - {match: "^DB-1 ", part: {name: Custom, '
            'predefined_type: USERDEFINED}}\n')
    built, _ = build_example(tmp_path / "b", "demo-box",
                             lambda t: without_facility(t) + rule,
                             family_paths=[family_dir],
                             family="c13-roadside-box")
    assert _homes(built) == {"DB-1 demo footing": "Custom",
                             "DB-2 demo footing": "Roadside"}


def test_ifc4_is_untouched(tmp_path, family_dir):
    built, err = build_example(tmp_path / "b", "demo-box",
                               lambda t: on_ifc4(without_facility(t)),
                               family_paths=[family_dir],
                               family="c13-roadside-box")
    assert _ifc(built).by_type("IfcBuildingStorey")
    assert "project.facility" not in err
    assert "spatial_part" not in err               # no parts were set


def test_the_default_moves_no_element_globalid(tmp_path, family_dir):
    plain, _ = build_example(tmp_path / "p", "demo-box", without_facility,
                             family_paths=[family_dir],
                             family="c13-plain-box")
    road, _ = build_example(tmp_path / "r", "demo-box", without_facility,
                            family_paths=[family_dir],
                            family="c13-roadside-box")
    ids = lambda p: {e.Name: e.GlobalId for e in _ifc(p).by_type("IfcElement")}
    assert ids(road) == ids(plain)


#: family -> (default kind, facility predefined type, its parts' names)
DEFAULTS = {
    "approach-slab": ("bridge", None, ["Abutment 1"]),
    "box-culvert": ("bridge", "CULVERT", []),
    "tubular-handrail": ("bridge", None, ["Surface structure"]),
    "concrete-barrier-842": ("bridge", None, ["Surface structure"]),
    "concrete-barrier-732sw": ("road", None, ["Roadside"]),
    "standard-plan": ("road", None, ["Roadside"]),
    "culvert-headwall": ("road", None, ["Roadside"]),
    "pipe-headwall": ("road", None, ["Roadside"]),
    "headwall-926": ("road", None, ["Roadside"]),
    "road-corridor": ("road", None, []),
    "demo-box": ("facility", None, []),
    "pipe-supports": ("facility", None, []),
    "spillway": ("facility", None, []),
}


@pytest.mark.parametrize("family", sorted(DEFAULTS))
def test_the_shipped_family_declares_its_default(family):
    from bimforge.author.families import registry
    d = registry.facility_default(registry._shipped()[family])
    kind, pdt, parts = DEFAULTS[family]
    assert d is not None, family
    assert (d.kind, d.predefined_type) == (kind, pdt)
    assert [r.part.name for r in d.rules(model=None)] == parts


def _named(*names):
    return SimpleNamespace(elements=[SimpleNamespace(name=n) for n in names])


def _parts_of(family, model) -> dict:
    """{element name: its part} under the family's default rules."""
    from bimforge.author.families import registry
    rules = registry.facility_default(registry._shipped()[family]).rules(model)
    out = {}
    for el in model.elements:
        rule = next((r for r in rules if r.matches(el.name, "")), None)
        out[el.name] = rule.part if rule else None
    return out


def test_the_bridge_default_parts_follow_its_supports():
    parts = _parts_of("bridge-standard", _named(
        "span 1 superstructure", "A1 abutment stem", "B2 column 1",
        "B2 diaphragm cell 1", "B3 bent cap", "A4 abutment backwall"))
    assert parts["span 1 superstructure"].name == "Superstructure"
    assert parts["span 1 superstructure"].predefined_type == "SUPERSTRUCTURE"
    assert parts["B2 diaphragm cell 1"].name == "Superstructure"
    for el, name, pdt in [("A1 abutment stem", "Abutment 1", "ABUTMENT"),
                          ("B2 column 1", "Bent 2", "PIER"),
                          ("B3 bent cap", "Bent 3", "PIER"),
                          ("A4 abutment backwall", "Abutment 4", "ABUTMENT")]:
        part = parts[el]
        assert (part.name, part.predefined_type) == (name, pdt), el
        assert (part.parent.name, part.parent.predefined_type) == (
            "Substructure", "SUBSTRUCTURE")


def test_a_wingwall_name_may_have_spaces():
    parts = _parts_of("culvert-wingwall", _named(
        "West wingwall footing", "West wingwall stem",
        "West wall wingwall footing", "West wall wingwall stem"))
    assert {n: p.name for n, p in parts.items()} == {
        "West wingwall footing": "Wingwall West",
        "West wingwall stem": "Wingwall West",
        "West wall wingwall footing": "Wingwall West wall",
        "West wall wingwall stem": "Wingwall West wall"}


def test_each_wingwall_gets_its_own_default_part():
    parts = _parts_of("culvert-wingwall", _named(
        "WW1 wingwall stem", "WW1 wingwall footing",
        "WWE wingwall apron", "WWE wingwall reinforcing L #7 3",
        "WWW wingwall footing", "WWW wingwall toe cutoff"))
    assert {n: p.name for n, p in parts.items()} == {
        "WW1 wingwall stem": "Wingwall WW1",
        "WW1 wingwall footing": "Wingwall WW1",
        "WWW wingwall footing": "Wingwall WWW",
        "WWE wingwall apron": "Wingwall WWE",
        "WWE wingwall reinforcing L #7 3": "Wingwall WWE",
        "WWW wingwall toe cutoff": "Wingwall WWW"}
    assert {p.predefined_type for p in parts.values()} == {"ABUTMENT"}


def test_every_shipped_family_declares_a_default():
    from bimforge.author.families import registry
    computed = {"bridge-standard": ("bridge", "GIRDER"),
                "culvert-wingwall": ("bridge", "CULVERT")}
    shipped = registry._shipped()
    assert sorted(shipped) == sorted(set(DEFAULTS) | set(computed))
    for family, want in computed.items():
        d = registry.facility_default(shipped[family])
        assert (d.kind, d.predefined_type) == want
        assert callable(d.parts)


# the example's rails, posts, mortar and dowels are aggregated parts of one
# "<run> handrail run" whole and follow its container, so a rule that named
# only some elements would leave the default's part empty (the post-emit gate
# refuses that); the rule names every element, and the default gets none
_RUN = ('  - {match: ".", part: {name: Run, '
        'predefined_type: USERDEFINED}}\n')


def _homes(path) -> dict:
    import ifcopenshell.util.element as E
    f = _ifc(path)      # held: the entities die with the file object
    return {el.Name: E.get_container(el).Name
            for el in f.by_type("IfcElement")
            if E.get_container(el) is not None}


def _check_run_part(homes):
    assert any("mortar" in n.lower() for n in homes)
    assert set(homes.values()) == {"Run"}


def test_a_spec_rule_beats_the_default(tmp_path):
    ifc, _ = build_example(
        tmp_path, "tubular-handrail",
        lambda t: without_facility(t) + "spatial_parts:\n" + _RUN)
    _check_run_part(_homes(ifc))


def test_a_rule_on_a_whole_leaves_the_default_part_unwritten(tmp_path):
    # every handrail member is part_of its run: placing the run alone used
    # to leave the default part with members only, written empty
    whole = ('  - {match: "^NB handrail run$", part: {name: Run, '
             'predefined_type: USERDEFINED}}\n')
    ifc, _ = build_example(
        tmp_path, "tubular-handrail",
        lambda t: without_facility(t) + "spatial_parts:\n" + whole)
    _check_run_part(_homes(ifc))
    assert [p.Name for p in _ifc(ifc).by_type("IfcFacilityPart")] == ["Run"]


def test_a_paycodes_rule_beats_the_default(tmp_path):
    def edit(text):
        pc = tmp_path / "tubular-handrail.paycodes.yaml"
        pc.write_text(pc.read_text("utf-8") + "\nspatial_parts:\n" + _RUN,
                      "utf-8")
        return without_facility(text)
    ifc, _ = build_example(tmp_path, "tubular-handrail", edit)
    _check_run_part(_homes(ifc))


def test_a_declared_facility_gets_no_default_parts(tmp_path):
    def edit(text):
        text = without_facility(text)
        return re.sub(r"(?m)^project:\n", "project:\n  facility: bridge\n",
                      text)
    ifc, err = build_example(tmp_path, "tubular-handrail", edit)
    f = _ifc(ifc)
    assert f.by_type("IfcBridge") and not f.by_type("IfcFacilityPart")
    assert "note: no project.facility" not in err
