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
    ("IfcVirtualElement", None, False, "void"),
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
    assert (o.a, o.b) == ("el a", "el b")
    assert o.volume_cf == pytest.approx(4.0, rel=1e-9)
    assert o.share == pytest.approx(0.5, rel=1e-9)
    assert ov.describe(o) == ('overlap: "el a" (concrete) and "el b" '
                              '(concrete) share 4.00 cf (0.148 cy), 50.0% '
                              'of "el a"')


@pytest.mark.parametrize("cf, said", [
    (4.0, "4.00 cf (0.148 cy)"),          # 4 / 27 = 0.1481
    (0.27, "0.27 cf (0.010 cy)"),         # 0.27 / 27 = 0.01
    # under 0.001 cy: 0.02 / 27 = 0.000741, to 3 significant figures
    (0.02, "0.02 cf (0.000741 cy)"),
    # under 0.01 cf: 0.00123 cf; 0.00123 / 27 = 0.0000456
    (0.00123, "0.00123 cf (0.0000456 cy)"),
])
def test_a_small_volume_keeps_its_figures(cf, said):
    o = ov.Overlap("el a", "el b", "host", "host", cf, 0.5, "a", "b")
    assert ov.describe(o) == (f'overlap: "el a" (concrete) and "el b" '
                              f'(concrete) share {said}, 50.0% of "el a"')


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


@pytest.mark.parametrize("order", [("a", "b"), ("b", "a")])
def test_equal_bodies_go_by_name_whatever_the_mesh_noise(order):
    # "b" is 2 x 2 x 2 less 3e-10 of its volume: the same size, so "a" first
    cubes = {"a": _cube(0), "b": _cube(1, size=2.0 * (1 - 1e-10))}
    (o,) = ov.find_overlaps([_item(i, "host", cubes[i]) for i in order],
                            ov.Declared())
    assert (o.a, o.b) == ("el a", "el b")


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


ifcopenshell = pytest.importorskip("ifcopenshell")


def _model(*boxes):
    """A StructureModel of 2 ft cubes: (name, ifc_class, material, x_ft)."""
    import uuid

    from bimforge.author.model import Element, StructureModel
    from bimforge.author.project import ProjectContext
    m = StructureModel("overlap", ProjectContext(
        name="overlap", epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
        guid_ns=uuid.UUID(int=2002)))
    for name, cls, material, x in boxes:
        m.add(Element(name, ifc_class=cls, material=material, x_ft=x,
                      geometry={"kind": "box", "units": "ft",
                                "boxes": [(1.0, 1.0, 1.0, 2.0, 2.0, 2.0)]},
                      quantities={"volume_cf": 8.0}))
    return m


def _written(tmp_path, m, name="m.ifc"):
    from bimforge.author.emit_ifc import emit_ifc
    out = tmp_path / name
    emit_ifc(m, str(out))
    return out


def _by_name(f, name):
    (p,) = [p for p in f.by_type("IfcProduct") if p.Name == name]
    return p


def test_two_concrete_walls_overlapping_in_a_file(tmp_path):
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    found, unmeasured = ov.ifc_overlaps(_written(tmp_path, m),
                                        k=m.ctx.ft_to_m)
    assert unmeasured == []
    (o,) = found
    assert {o.a, o.b} == {"wall A", "wall B"}
    assert o.volume_cf == pytest.approx(4.0, rel=1e-6)


def test_a_bar_in_a_wall_in_a_file_is_allowed(tmp_path):
    m = _model(("wall", "IfcWall", "Concrete", 0.0),
               ("bar", "IfcReinforcingBar", "Steel rebar", 1.0))
    assert ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m)[0] == []


def _declare(tmp_path, m, edit):
    """Write `m`, let `edit(f)` add relationships, write it again."""
    path = _written(tmp_path, m)
    f = ifcopenshell.open(str(path))
    edit(f)
    f.write(str(path))
    return path


def test_a_declared_interference_allows_concrete_in_concrete(tmp_path):
    import ifcopenshell.guid
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))

    def edit(f):
        f.create_entity("IfcRelInterferesElements",
                        GlobalId=ifcopenshell.guid.new(),
                        RelatingElement=_by_name(f, "wall A"),
                        RelatedElement=_by_name(f, "wall B"),
                        ImpliedOrder=True)
    assert ov.ifc_overlaps(_declare(tmp_path, m, edit),
                           k=m.ctx.ft_to_m)[0] == []


def test_a_bolt_through_plates_is_allowed_by_role_and_the_plates_still_overlap(
        tmp_path):
    # plates at x 0 and x 1 overlap each other; the bolt at x 0.5 overlaps
    # both, and a fastener in steel is allowed by role with nothing declared
    m = _model(("plate 1", "IfcPlate", "Steel", 0.0),
               ("plate 2", "IfcPlate", "Steel", 1.0),
               ("bolt", "IfcFastener", "Steel bolt", 0.5))
    found = ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m)[0]
    assert [{o.a, o.b} for o in found] == [{"plate 1", "plate 2"}]


def test_a_realizing_member_only_the_declaration_allows(tmp_path):
    import ifcopenshell.guid
    # a fastener in steel is allowed by role anyway; steel in steel is not,
    # so a steel member realizing the connection is allowed only by the
    # declaration: plates at x 0 and 1 (4 cf, a finding), the member at
    # x 0.5 shares 6 cf with each plate (allowed)
    m = _model(("plate 1", "IfcPlate", "Steel", 0.0),
               ("plate 2", "IfcPlate", "Steel", 1.0),
               ("splice", "IfcMember", "Steel", 0.5))

    def edit(f):
        f.create_entity("IfcRelConnectsWithRealizingElements",
                        GlobalId=ifcopenshell.guid.new(),
                        RelatingElement=_by_name(f, "plate 1"),
                        RelatedElement=_by_name(f, "plate 2"),
                        RealizingElements=[_by_name(f, "splice")])
    found = ov.ifc_overlaps(_declare(tmp_path, m, edit), k=m.ctx.ft_to_m)[0]
    assert [{o.a, o.b} for o in found] == [{"plate 1", "plate 2"}]


def _status(f, name, value):
    import ifcopenshell.api.pset
    p = ifcopenshell.api.pset.add_pset(f, product=_by_name(f, name),
                                       name="Pset_WallCommon")
    ifcopenshell.api.pset.edit_pset(f, pset=p, properties={"Status": value})


@pytest.mark.parametrize("old, found", [("DEMOLISH", 0), ("EXISTING", 1)])
def test_status_with_no_schedule(tmp_path, old, found):
    m = _model(("old wall", "IfcWall", "Concrete", 0.0),
               ("new wall", "IfcWall", "Concrete", 1.0))

    def edit(f):
        _status(f, "old wall", old)
        _status(f, "new wall", "NEW")
    got = ov.ifc_overlaps(_declare(tmp_path, m, edit), k=m.ctx.ft_to_m)[0]
    assert len(got) == found


def test_a_schedule_that_keeps_both_standing_overrides_demolish(tmp_path):
    import ifcopenshell.api.sequence
    m = _model(("old wall", "IfcWall", "Concrete", 0.0),
               ("new wall", "IfcWall", "Concrete", 1.0))

    def task(f, sched, name, kind, start, product):
        t = ifcopenshell.api.sequence.add_task(f, work_schedule=sched,
                                               name=name)
        t.PredefinedType = kind
        tt = ifcopenshell.api.sequence.add_task_time(f, task=t)
        ifcopenshell.api.sequence.edit_task_time(
            f, task_time=tt, attributes={"ScheduleStart": start})
        ifcopenshell.api.sequence.assign_product(
            f, relating_product=product, related_object=t)

    def edit(f):
        _status(f, "old wall", "DEMOLISH")
        _status(f, "new wall", "NEW")
        sched = ifcopenshell.api.sequence.add_work_schedule(f, name="s")
        # built 2027-03-01, removed 2027-03-02: both stand on 03-01
        task(f, sched, "build", "CONSTRUCTION", "2027-03-01T08:00:00",
             _by_name(f, "new wall"))
        task(f, sched, "remove", "DEMOLITION", "2027-03-02T08:00:00",
             _by_name(f, "old wall"))
    assert len(ov.ifc_overlaps(_declare(tmp_path, m, edit),
                               k=m.ctx.ft_to_m)[0]) == 1


@pytest.mark.parametrize("removed, found", [
    ("2027-03-01", 0),          # gone before the new wall's day: apart
    ("2027-03-03", 1),          # both stand on 03-02: one finding
])
def test_a_schedule_in_the_file_parts_a_pair(tmp_path, removed, found):
    """No Status: the file's own schedule alone parts the walls. The old
    wall is taken away by a DEMOLITION task (an input,
    IfcRelAssignsToProcess) on `removed`; the new wall is built by a
    CONSTRUCTION task (an output, IfcRelAssignsToProduct) on 2027-03-02.
    They share 4 cf (two 2 ft cubes 1 ft apart)."""
    import ifcopenshell.api.sequence as seq
    m = _model(("old wall", "IfcWall", "Concrete", 0.0),
               ("new wall", "IfcWall", "Concrete", 1.0))

    def task(f, sched, kind, start):
        t = seq.add_task(f, work_schedule=sched, name=kind.lower())
        t.PredefinedType = kind
        tt = seq.add_task_time(f, task=t)
        seq.edit_task_time(f, task_time=tt,
                           attributes={"ScheduleStart": start})
        return t

    def edit(f):
        sched = seq.add_work_schedule(f, name="s")
        seq.assign_process(f, relating_process=task(
            f, sched, "DEMOLITION", f"{removed}T08:00:00"),
            related_object=_by_name(f, "old wall"))
        seq.assign_product(f, relating_product=_by_name(f, "new wall"),
                           related_object=task(f, sched, "CONSTRUCTION",
                                               "2027-03-02T08:00:00"))
    got = ov.ifc_overlaps(_declare(tmp_path, m, edit), k=m.ctx.ft_to_m)[0]
    assert [(o.volume_cf, {o.a, o.b}) for o in got] == [
        (pytest.approx(4.0, rel=1e-6), {"old wall", "new wall"})] * found


def test_an_open_shape_is_no_solid():
    # a 2 ft cube's mesh with its top two triangles left off
    v = [(0, 0, 0), (2, 0, 0), (2, 2, 0), (0, 2, 0),
         (0, 0, 2), (2, 0, 2), (2, 2, 2), (0, 2, 2)]
    closed = [(0, 2, 1), (0, 3, 2), (0, 1, 5), (0, 5, 4), (1, 2, 6),
              (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
              (4, 5, 6), (4, 6, 7)]
    assert ov._solid_of_shape(v, closed).volume() == pytest.approx(8.0)
    assert ov._solid_of_shape(v, closed[:-2]) is None


def test_a_body_that_does_not_close_is_reported_not_measured(
        tmp_path, monkeypatch):
    # an open mesh is written as a surface (Closed=False: no volume, by
    # design), so a shape the iterator draws open is made here by hand
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    path = _written(tmp_path, m)
    real = ov._solid_of_shape
    seen = []

    def first_open(v, f):                # the first shape drawn is open
        seen.append(1)
        return None if len(seen) == 1 else real(v, f)
    monkeypatch.setattr(ov, "_solid_of_shape", first_open)
    found, unmeasured = ov.ifc_overlaps(path, k=m.ctx.ft_to_m)
    assert found == []
    assert len(unmeasured) == 1
    assert unmeasured[0][1] == "its body is not a closed solid"


def test_an_unnamed_element_is_named_by_its_globalid(tmp_path):
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    gids = []

    def edit(f):
        a, b = _by_name(f, "wall A"), _by_name(f, "wall B")
        gids.extend((a.GlobalId, b.GlobalId))
        b.Name = None
    (o,) = ov.ifc_overlaps(_declare(tmp_path, m, edit), k=m.ctx.ft_to_m)[0]
    assert {o.a, o.b} == {"wall A", gids[1]}
    assert {o.id_a, o.id_b} == set(gids)


def test_a_terrain_under_walls_is_not_material(tmp_path):
    from bimforge.terrain.attach import add_terrain
    m = _model(("wall", "IfcWall", "Concrete", 0.0))
    # a flat 10 x 10 ft square at z 1 ft, through the wall's middle
    add_terrain(m, "ground",
                [(-4, -4, 1.0), (6, -4, 1.0), (6, 6, 1.0), (-4, 6, 1.0)],
                [(0, 1, 2), (0, 2, 3)], {"Source": "test"})
    assert ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m) == ([], [])


def test_overlapping_items_in_one_element_count_once(tmp_path):
    from bimforge.author.model import Element
    # the pier's two boxes run x 0..2 and 0.5..2.5: one body 2.5 x 2 x 2
    # = 10 cf, not 16; the wall at x 1.5..3.5 (8 cf) shares x 1.5..2.5,
    # 1 x 2 x 2 = 4 cf, half of the smaller body, the wall
    m = _model(("wall", "IfcWall", "Concrete", 1.5))
    m.add(Element("pier", ifc_class="IfcWall", material="Concrete", x_ft=0.0,
                  geometry={"kind": "box", "units": "ft",
                            "boxes": [(1.0, 1.0, 1.0, 2.0, 2.0, 2.0),
                                      (1.5, 1.0, 1.0, 2.0, 2.0, 2.0)]},
                  quantities={"volume_cf": 10.0}))
    (o,) = ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m)[0]
    assert o.volume_cf == pytest.approx(4.0, rel=1e-6)
    assert o.share == pytest.approx(0.5, rel=1e-6)
    assert o.a == "wall"


def _terrain_model():
    from bimforge.terrain.attach import add_terrain
    m = _model(("wall", "IfcWall", "Concrete", 0.0))
    add_terrain(m, "ground",
                [(-4, -4, 1.0), (6, -4, 1.0), (6, 6, 1.0), (-4, 6, 1.0)],
                [(0, 1, 2), (0, 2, 3)], {"Source": "test"})
    return m


def test_a_terrain_is_never_drawn(tmp_path, monkeypatch):
    m = _terrain_model()
    real = ov._solid_of_shape
    calls = []

    def counted(v, f):
        calls.append(len(v))
        return real(v, f)
    monkeypatch.setattr(ov, "_solid_of_shape", counted)
    assert ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m) == ([], [])
    assert len(calls) == 1                       # the wall alone


def test_status_as_an_enumerated_value(tmp_path):
    import ifcopenshell.guid
    m = _model(("old wall", "IfcWall", "Concrete", 0.0),
               ("new wall", "IfcWall", "Concrete", 1.0))

    def status(f, name, value):
        prop = f.create_entity(
            "IfcPropertyEnumeratedValue", Name="Status",
            EnumerationValues=[f.create_entity("IfcLabel", value)])
        pset = f.create_entity("IfcPropertySet",
                               GlobalId=ifcopenshell.guid.new(),
                               Name="Pset_WallCommon", HasProperties=[prop])
        f.create_entity("IfcRelDefinesByProperties",
                        GlobalId=ifcopenshell.guid.new(),
                        RelatedObjects=[_by_name(f, name)],
                        RelatingPropertyDefinition=pset)

    def edit(f):
        status(f, "old wall", "DEMOLISH")
        status(f, "new wall", "NEW")
    assert ov.ifc_overlaps(_declare(tmp_path, m, edit),
                           k=m.ctx.ft_to_m)[0] == []


def test_an_ifc2x3_file_reads():
    assert ov.ifc_overlaps(ifcopenshell.file(schema="IFC2X3")) == ([], [])


def test_replace_is_keyed_by_globalid(tmp_path):
    # two walls in one place, both named "w": one moved far away by its
    # GlobalId leaves nothing to find
    # (the model refuses two elements of one name, so the file names them)
    m = _model(("w1", "IfcWall", "Concrete", 0.0),
               ("w2", "IfcWall", "Concrete", 0.0))
    f = ifcopenshell.open(str(_written(tmp_path, m)))
    for w in f.by_type("IfcWall"):
        w.Name = "w"
    gid = f.by_type("IfcWall")[0].GlobalId
    assert ov.ifc_overlaps(f, k=m.ctx.ft_to_m,
                           replace={gid: _cube(100.0)}) == ([], [])


def test_replace_naming_no_element_raises(tmp_path):
    m = _model(("w", "IfcWall", "Concrete", 0.0))
    with pytest.raises(ValueError, match="replace names no element"):
        ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m,
                        replace={"w": _cube(0.0)})


def test_a_body_the_iterator_never_draws_is_reported(tmp_path, monkeypatch):
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    real = ov._bodies

    def lose_a(f, k, include):           # the iterator yields no wall A
        out, bad = real(f, k, include)
        out.pop(_by_name(f, "wall A").GlobalId)
        return out, bad
    monkeypatch.setattr(ov, "_bodies", lose_a)
    assert ov.ifc_overlaps(_written(tmp_path, m), k=m.ctx.ft_to_m) == (
        [], [("wall A", "its body could not be drawn")])


def test_ground_with_closed_unset_is_a_surface(tmp_path):
    m = _terrain_model()
    path = _written(tmp_path, m)
    f = ifcopenshell.open(str(path))
    ground = _by_name(f, "ground")
    (fs,) = [i for r in ground.Representation.Representations
             if r.RepresentationIdentifier == "Body" for i in ov._items(r)]
    fs.Closed = None
    f.write(str(path))
    assert ov.ifc_overlaps(path, k=m.ctx.ft_to_m) == ([], [])


def test_an_excluded_element_is_never_reported(tmp_path):
    # wall B overlaps wall A, but the caller reports wall B itself
    m = _model(("wall A", "IfcWall", "Concrete", 0.0),
               ("wall B", "IfcWall", "Concrete", 1.0))
    f = ifcopenshell.open(str(_written(tmp_path, m)))
    gid = _by_name(f, "wall B").GlobalId
    assert ov.ifc_overlaps(f, k=m.ctx.ft_to_m, exclude={gid}) == ([], [])
