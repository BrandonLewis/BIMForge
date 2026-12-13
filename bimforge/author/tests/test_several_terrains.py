"""Several TERRAIN elements (G.10a): a model may hold one existing ground per
source. They are never merged; a cut voids the one it names; where two cover
the same ground in plan, the gate warns by name.
"""
from __future__ import annotations

import uuid
import warnings

import pytest

from bimforge.author.families.road_corridor import _terrain
from bimforge.author.gate import _terrain_overlap_notes, run_post
from bimforge.author.model import Element, StructureModel
from bimforge.author.project import ProjectContext
from bimforge.terrain.attach import add_surface, add_terrain


def _ctx():
    return ProjectContext(name="ground", epsg=2226, base_e=6_594_000.0,
                          base_n=1_943_000.0, guid_ns=uuid.UUID(int=1010))


def _square(x0, x1, y0, y1, z=0.0):
    """A flat rectangle of ground in the model frame, two triangles."""
    verts = [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
    return verts, [(0, 1, 2), (0, 2, 3)]


def _ground(m, name, x0, x1, y0, y1, **placed):
    el = add_terrain(m, name, *_square(x0, x1, y0, y1),
                     {"Source": name})
    for k, v in placed.items():
        setattr(el, k, v)
    return el


def _three_grounds():
    """A covers x 0..100; B covers x 60..160, so A and B share 40 x 100 =
    4000 sq ft; C is meshed over x 0..100 but placed 100 ft east, so it
    covers x 100..200: it only touches A along x = 100 and shares
    160 - 100 = 60 x 100 = 6000 sq ft with B. All run y 0..100."""
    m = StructureModel("ground", _ctx())
    _ground(m, "A", 0, 100, 0, 100)
    _ground(m, "B", 60, 160, 0, 100)
    _ground(m, "C", 0, 100, 0, 100, x_ft=100.0)
    return m


def test_overlapping_terrains_are_named_by_pair():
    assert _terrain_overlap_notes(_three_grounds()) == [
        "'A' and 'B': two TERRAIN elements cover the same ground "
        "(4000.0 sq ft in plan); they are not merged",
        "'B' and 'C': two TERRAIN elements cover the same ground "
        "(6000.0 sq ft in plan); they are not merged"]


def test_a_turned_terrain_is_read_where_it_is_placed():
    # D is meshed over x 0..100, y 0..20 and turned 90 degrees about the
    # model origin, then placed 300 ft east: it covers x 280..300, y 0..100,
    # clear of A (x 0..100). Unturned it would cover x 300..400 - also clear
    # - so E checks the turn: meshed the same, placed 100 ft east, turned it
    # covers x 80..100, y 0..100, inside A by 20 x 100 = 2000 sq ft, where
    # unturned (x 100..200, y 0..20) it would only touch A.
    m = StructureModel("ground", _ctx())
    _ground(m, "A", 0, 100, 0, 100)
    _ground(m, "D", 0, 100, 0, 20, x_ft=300.0, bearing_deg=90.0)
    _ground(m, "E", 0, 100, 0, 20, x_ft=100.0, bearing_deg=90.0)
    assert _terrain_overlap_notes(m) == [
        "'A' and 'E': two TERRAIN elements cover the same ground "
        "(2000.0 sq ft in plan); they are not merged"]


def test_only_terrains_are_compared():
    # a finished grade over the same ground is a design surface, not a
    # second existing ground
    m = StructureModel("ground", _ctx())
    _ground(m, "A", 0, 100, 0, 100)
    add_surface(m, "FG", "finished", *_square(0, 100, 0, 100, 1.0),
                {"Source": "design"})
    assert _terrain_overlap_notes(m) == []


def test_the_gate_warns_and_keeps_the_outputs():
    rep = run_post(_three_grounds(), {})
    assert rep.passed
    assert [w.split(":")[0] for w in rep.warnings] == ["'A' and 'B'",
                                                      "'B' and 'C'"]


def test_several_terrains_are_kept_apart():
    m = _three_grounds()
    assert [el.name for el in m.elements] == ["A", "B", "C"]
    with pytest.raises(ValueError, match="duplicate element name 'A'"):
        _ground(m, "A", 500, 600, 0, 100)


def test_the_corridor_cut_voids_the_terrain_its_own_ground_added():
    m = StructureModel("ground", _ctx())
    _ground(m, "earlier ground", 0, 100, 0, 100)
    before = len(m.elements)
    m.add(Element("a wall"))
    _ground(m, "corridor ground", 0, 100, 0, 100)
    assert _terrain(m, before) == "corridor ground"
    assert _terrain(m, len(m.elements)) is None
    _ground(m, "third ground", 0, 100, 0, 100)
    with pytest.raises(ValueError, match="added 2 TERRAIN elements"):
        _terrain(m, before)


ifcopenshell = pytest.importorskip("ifcopenshell")


def _pit_between_two_grounds(voids):
    m = StructureModel("pits", _ctx())
    _ground(m, "east ground", 0, 60, 0, 40)
    _ground(m, "west ground", -60, 0, 0, 40)
    m.add(Element("pit", ifc_class="IfcEarthworksCut",
                  predefined_type="EXCAVATION", voids=voids,
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(10, 10), (50, 10), (50, 30), (10, 30)],
                            "z_bot": -8, "z_top": 0},
                  quantities={"volume_cf": 40 * 20 * 8}))
    return m


def test_a_cut_voids_the_terrain_it_names(tmp_path):
    from bimforge.author.emit_ifc import emit_ifc
    out = tmp_path / "named.ifc"
    emit_ifc(_pit_between_two_grounds("west ground"), str(out))
    f = ifcopenshell.open(str(out))
    (cut,) = f.by_type("IfcEarthworksCut")
    assert [r.RelatingBuildingElement.Name
            for r in cut.VoidsElements] == ["west ground"]
    grounds = sorted(g.Name for g in f.by_type("IfcGeographicElement")
                     if g.PredefinedType == "TERRAIN")
    assert grounds == ["east ground", "west ground"]


def test_an_unhosted_cut_beside_two_terrains_is_not_given_one(tmp_path):
    from bimforge.author.emit_ifc import emit_ifc
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        emit_ifc(_pit_between_two_grounds(None), str(tmp_path / "two.ifc"))
    (msg,) = [str(w.message) for w in caught if "voids" in str(w.message)]
    assert msg == ("'pit': an excavation written unhosted while 'east "
                   "ground', 'west ground' are in the model - set voids= to "
                   "the one it is dug from to write it as an IfcEarthworksCut "
                   "voiding the ground")
