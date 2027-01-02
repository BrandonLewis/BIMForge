"""A dig whose ground is in another file (#209): written unhosted, naming
its host, and written as an IfcEarthworksCut voiding that ground once
federate brings both into one file.

A project is built as several files (the structure, the roadway with the
existing ground) and federated. Each test emits real IFC with emit_ifc,
federates it, and reads the result back with ifcopenshell. The dig is a
10 x 8 x 6 ft pit (480 cf), the ground a 50 x 50 x 30 ft block (75,000 cf)
whose top is the dig's, so hosted it draws 75,000 - 480 = 74,520 cf. The
foot is the US survey foot, EPSG:2226's.
"""
from __future__ import annotations

import dataclasses
import uuid

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")

import ifcopenshell.util.element as ue  # noqa: E402
import ifcopenshell.util.placement as up  # noqa: E402

from bimforge.author.emit_ifc import UNHOSTED_SET, emit_ifc  # noqa: E402
from bimforge.author.federate import federate  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.author.spatial import Facility  # noqa: E402

FT = 1200.0 / 3937.0                 # the US survey foot (EPSG:2226)
FT3 = FT ** 3
DIG, GROUND = "Abut 1 excavation", "Existing ground (Ad 1 EG TIN)"


def _ctx(facility=None, schema="IFC4X3_ADD2"):
    return ProjectContext(name="Hosted Digs", epsg=2226, base_e=6_594_000.0,
                          base_n=1_943_000.0, base_h=200.0,
                          guid_ns=uuid.UUID(int=209), schema=schema,
                          facility=Facility.from_spec(facility))


def _prism(x0, x1, y0, y1, z0, z1):
    return {"kind": "prism", "units": "ft",
            "base": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
            "z_bot": z0, "z_top": z1}


def _dig(voids=GROUND, name=DIG):
    # placed off the origin, so a placement hosting moved would show
    return Element(name, ifc_class="IfcEarthworksCut",
                   predefined_type="EXCAVATION", voids=voids,
                   geometry=_prism(0, 10, 0, 8, -6, 0), x_ft=12.0, y_ft=7.0,
                   quantities={"volume_cf": 10 * 8 * 6, "length_ft": 10.0,
                               "width_ft": 8.0})


def _ground(name=GROUND):
    return Element(name, ifc_class="IfcGeographicElement",
                   predefined_type="TERRAIN",
                   geometry=_prism(-20, 30, -20, 30, -30, 0),
                   quantities={"volume_cf": 50 * 50 * 30})


def _emit(path, name, *els, facility=None, schema="IFC4X3_ADD2"):
    m = StructureModel(name, _ctx(facility, schema))
    for el in els:
        m.add(el)
    emit_ifc(m, str(path))
    return path


def _sources(tmp_path, facilities=(None, None), grounds=(GROUND,)):
    s = _emit(tmp_path / "structure.ifc", "structure", _dig(),
              facility=facilities[0])
    r = _emit(tmp_path / "roadway.ifc", "roadway",
              *[_ground(g) for g in grounds], facility=facilities[1])
    return s, r


def _federate(tmp_path, sources, facility=None, name="fed.ifc"):
    out = tmp_path / name
    res = federate([(str(p), n) for p, n in zip(sources, ("Structure",
                                                          "Roadway"))],
                   str(out), _ctx(facility))
    return res, ifcopenshell.open(str(out))


def _named(f, name):
    (el,) = [e for e in f.by_type("IfcProduct") if e.Name == name]
    return el


def _qto(el):
    return {k: {q: v for q, v in s.items() if q != "id"}
            for k, s in ue.get_psets(el, qtos_only=True).items()}


def _volumes(f):
    """{Name: drawn volume, cf}, the ground drawn with its voids."""
    import ifcopenshell.geom as geom
    import numpy as np
    s = geom.settings()
    s.set("use-world-coords", True)
    out = {}
    it = geom.iterator(s, f)
    assert it.initialize()
    while True:
        sh = it.get()
        v = np.asarray(sh.geometry.verts).reshape(-1, 3)
        t = np.asarray(sh.geometry.faces).reshape(-1, 3)
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        out[f.by_id(sh.id).Name] = abs(np.einsum(
            "ij,ij->i", a, np.cross(b, c)).sum()) / 6 / FT3
        if not it.next():
            break
    return out


# ------------------------------------------------------------------ emit
def test_a_dig_whose_ground_is_elsewhere_names_it(tmp_path):
    """Alone, the structure file stays valid: the dig is #364's unhosted
    excavation, with the host it names and what it is to be recorded."""
    from bimforge.author.gate import schema_issues
    f = ifcopenshell.open(str(_sources(tmp_path)[0]))
    dig = _named(f, DIG)
    assert (dig.is_a(), dig.ObjectType) == ("IfcEarthworksElement",
                                            "EXCAVATION")
    assert dig.ContainedInStructure
    rec = ue.get_pset(dig, UNHOSTED_SET)
    assert {k: v for k, v in rec.items() if k != "id"} == {
        "IfcClass": "IfcEarthworksCut", "PredefinedType": "EXCAVATION",
        "VoidsHost": GROUND}
    assert _qto(dig)["BIMForge_BaseQuantities"]["GrossVolume"] == (
        pytest.approx(480 * FT3))
    assert schema_issues(f, rules=True) == []


def test_a_dig_in_one_file_with_its_ground_records_nothing(tmp_path):
    f = ifcopenshell.open(str(_emit(tmp_path / "one.ifc", "one", _ground(),
                                    _dig())))
    dig = _named(f, DIG)
    assert dig.is_a("IfcEarthworksCut") and dig.VoidsElements
    assert ue.get_pset(dig, UNHOSTED_SET) is None


def test_a_dig_cannot_void_itself_and_needs_ifc4x3(tmp_path):
    with pytest.raises(ValueError, match="itself"):
        _emit(tmp_path / "self.ifc", "self", _dig(voids=DIG))
    with pytest.raises(ValueError, match="needs IFC4X3"):
        _emit(tmp_path / "four.ifc", "four", _dig(), schema="IFC4")


# -------------------------------------------------------------- federate
@pytest.mark.parametrize("facilities", [(None, None), ("bridge", "road")],
                         ids=["storeys", "facilities"])
def test_federated_the_dig_voids_the_ground(tmp_path, facilities):
    from bimforge.author.gate import schema_issues
    sources = _sources(tmp_path, facilities)
    src = ifcopenshell.open(str(sources[0]))
    was = _named(src, DIG)
    res, f = _federate(tmp_path, sources, facilities[0])
    assert (res.hosted_cuts, res.warnings) == (1, [])
    dig = _named(f, DIG)
    assert dig.is_a() == "IfcEarthworksCut"
    assert (dig.PredefinedType, dig.ObjectType) == ("EXCAVATION", None)
    (rel,) = dig.VoidsElements
    ground = rel.RelatingBuildingElement
    assert (ground.Name, ground.PredefinedType) == (GROUND, "TERRAIN")
    assert not dig.ContainedInStructure           # hangs off its host
    assert ue.get_pset(dig, UNHOSTED_SET) is None
    # where it was, and its quantities as a hosted cut's: the same values
    assert up.get_local_placement(dig.ObjectPlacement)[:3, 3] == (
        pytest.approx([12 * FT, 7 * FT, 0.0]))
    before = _qto(was)["BIMForge_BaseQuantities"]
    after = _qto(dig)
    assert before["Length"] == pytest.approx(10 * FT)
    assert after["Qto_EarthworksCutBaseQuantities"] == {
        "Length": pytest.approx(before.pop("Length"))}
    assert after["BIMForge_BaseQuantities"] == pytest.approx(before)
    assert after["BIMForge_BaseQuantities"]["GrossVolume"] == (
        pytest.approx(480 * FT3))
    # the ground draws with the hole; the dig keeps its own body
    vol = _volumes(f)
    assert vol[GROUND] == pytest.approx(75_000 - 480, rel=1e-6)
    assert vol[DIG] == pytest.approx(480, rel=1e-6)
    assert schema_issues(f, rules=True) == []


def test_a_dig_in_one_source_voids_a_tin_terrain_in_another(tmp_path):
    """The flagship's shape: the digs in one file (the drainage's), the
    existing ground an open TIN sheet (add_terrain) in another (the
    earthwork's); only federate holds both."""
    from bimforge.author.gate import schema_issues
    from bimforge.terrain.attach import add_terrain
    s = _emit(tmp_path / "drainage.ifc", "drainage", _dig())
    m = StructureModel("earthwork", _ctx())
    add_terrain(m, GROUND, [(-20, -20, 0.0), (30, -20, 0.0), (30, 30, 0.0),
                            (-20, 30, 0.0)], [(0, 1, 2), (0, 2, 3)],
                {"source": "a test TIN"})
    emit_ifc(m, str(tmp_path / "earthwork.ifc"))
    res, f = _federate(tmp_path, (s, tmp_path / "earthwork.ifc"))
    assert res.hosted_cuts == 1
    dig = _named(f, DIG)
    assert (dig.is_a(), dig.PredefinedType) == ("IfcEarthworksCut",
                                                "EXCAVATION")
    (rel,) = dig.VoidsElements
    assert (rel.RelatingBuildingElement.Name,
            rel.RelatingBuildingElement.PredefinedType) == (GROUND, "TERRAIN")
    assert _qto(dig)["BIMForge_BaseQuantities"]["GrossVolume"] == (
        pytest.approx(480 * FT3))
    assert schema_issues(f, rules=True) == []


def test_federated_it_is_the_cut_one_file_would_write(tmp_path):
    """The same class, type, sets and values as a dig emitted with its
    ground in one file."""
    _, fed = _federate(tmp_path, _sources(tmp_path))
    one = ifcopenshell.open(str(_emit(tmp_path / "one.ifc", "one",
                                      _ground(), _dig())))
    a, b = _named(fed, DIG), _named(one, DIG)
    assert (a.is_a(), a.PredefinedType, a.ObjectType) == (
        b.is_a(), b.PredefinedType, b.ObjectType)
    qa, qb = _qto(a), _qto(b)
    assert list(qa) == list(qb)
    for name in qb:
        assert qa[name] == pytest.approx(qb[name])



def test_a_userdefined_dig_keeps_its_object_type(tmp_path):
    """A USERDEFINED cut is recorded with its ObjectType and hosted with it
    (IfcEarthworksCut.CorrectPredefinedType wants one), as one file writes
    it; a predefined type the schema has is recorded alone (above)."""
    from bimforge.author.gate import schema_issues
    special = dataclasses.replace(_dig(), predefined_type="USERDEFINED",
                                  object_type="SPECIAL_EXCAVATION")
    s = _emit(tmp_path / "structure.ifc", "structure", special)
    r = _emit(tmp_path / "roadway.ifc", "roadway", _ground())
    src = ifcopenshell.open(str(s))
    rec = ue.get_pset(_named(src, DIG), UNHOSTED_SET)
    assert (rec["PredefinedType"], rec["ObjectType"]) == (
        "USERDEFINED", "SPECIAL_EXCAVATION")
    res, f = _federate(tmp_path, (s, r))
    assert res.hosted_cuts == 1
    dig = _named(f, DIG)
    assert (dig.is_a(), dig.PredefinedType, dig.ObjectType) == (
        "IfcEarthworksCut", "USERDEFINED", "SPECIAL_EXCAVATION")
    assert schema_issues(f, rules=True) == []
    g = ifcopenshell.open(str(_emit(tmp_path / "one.ifc", "one", _ground(),
                                    special)))
    one = _named(g, DIG)
    assert (one.PredefinedType, one.ObjectType) == (dig.PredefinedType,
                                                    dig.ObjectType)

def test_the_takeoff_reads_the_same_excavation(tmp_path):
    from bimforge.bim.model_elements import plan_modelled_elements
    sources = _sources(tmp_path)
    _federate(tmp_path, sources)

    def cy(path):
        plan = plan_modelled_elements(str(path), all_elements=True,
                                      takeoff=True)
        (dig,) = [e for e in plan["elements"] if e["name"] == DIG]
        return dig["element_type"], dig["quantities"]["excavation_cy"]["value"]
    assert cy(sources[0]) == cy(tmp_path / "fed.ifc") == (
        "excavation", pytest.approx(480 / 27, rel=1e-3))


def test_a_host_still_missing_leaves_the_dig_unhosted(tmp_path):
    s, _ = _sources(tmp_path)
    other = _emit(tmp_path / "roadway.ifc", "roadway",
                  _ground("Borrow site ground"))
    res, f = _federate(tmp_path, (s, other))
    assert (res.hosted_cuts, res.warnings) == (0, [])
    dig = _named(f, DIG)
    assert (dig.is_a(), dig.ObjectType) == ("IfcEarthworksElement",
                                            "EXCAVATION")
    assert ue.get_pset(dig, UNHOSTED_SET)["VoidsHost"] == GROUND
    assert not f.by_type("IfcRelVoidsElement")


def test_an_ambiguous_host_is_left_and_warned_of(tmp_path):
    sources = _sources(tmp_path)
    second = _emit(tmp_path / "terrain.ifc", "terrain", _ground())
    with pytest.warns(UserWarning, match="names 2 elements"):
        res = federate([(str(sources[0]), "Structure"),
                        (str(sources[1]), "Roadway"),
                        (str(second), "Terrain")],
                       str(tmp_path / "fed.ifc"), _ctx())
    assert res.hosted_cuts == 0
    assert [w for w in res.warnings if "names 2 elements" in w]
    f = ifcopenshell.open(str(tmp_path / "fed.ifc"))
    assert _named(f, DIG).is_a("IfcEarthworksElement")


def test_federating_again_writes_the_same_ids(tmp_path):
    sources = _sources(tmp_path)
    _, a = _federate(tmp_path, sources, name="a.ifc")
    _, b = _federate(tmp_path, sources, name="b.ifc")

    def ids(f):
        return sorted((e.is_a(), e.GlobalId) for e in f.by_type("IfcRoot"))
    assert ids(a) == ids(b)
    rel = _named(a, DIG).VoidsElements[0]
    assert rel.GlobalId == _named(b, DIG).VoidsElements[0].GlobalId


def test_ifc4_federates_the_dig_as_it_was(tmp_path):
    """IFC4 has no IfcEarthworksCut; an unhosted dig there names no host
    (emit refuses one), so federate has nothing to host."""
    s = _emit(tmp_path / "s.ifc", "s", _dig(voids=None), schema="IFC4")
    r = _emit(tmp_path / "r.ifc", "r", _ground(), schema="IFC4")
    res = federate([(str(s), "Structure"), (str(r), "Roadway")],
                   str(tmp_path / "fed.ifc"),
                   dataclasses.replace(_ctx(), schema="IFC4"))
    assert res.hosted_cuts == 0
