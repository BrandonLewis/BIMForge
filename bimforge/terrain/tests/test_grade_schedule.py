"""Grades in the schedule (G.10h): what is derived from an earthwork follows
its task.

A backfill is tied to the excavation it fills (derive_backfill names its pit;
any other fill is placed by location), the ground a dig takes away is an
EXCAVATEDMATERIAL solid, and `est-bim schedule` links the grades and that
solid to the tasks of the cut and fill they come from. The 4D state read
back from the file is what a viewer plays: the dug ground stands until the
dig, the excavation grade from the dig until the backfill covers it, and the
backfill grade from the backfill on. Every model is emitted and read back.
"""
from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("manifold3d")
ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.util.element as E  # noqa: E402

from bimforge.author.model import Element  # noqa: E402
from bimforge.bim.fills import FILL_TYPE, fill_pairs, filled_cut  # noqa: E402
from bimforge.bim.schedule4d import embed_schedule  # noqa: E402
from bimforge.bim.schedule_model import (CanonicalSchedule,  # noqa: E402
                                         ScheduleTask)
from bimforge.bim.schedule_state import element_spans, standing  # noqa: E402
from bimforge.terrain import earthwork_grades as G  # noqa: E402
from bimforge.terrain.tests.test_earthwork_grades import (  # noqa: E402
    FILL, PIT, _abutment, _emit, _ifc_mesh, _prism)

ALL = ("excavation", "backfill", "material")
MATERIAL = "Abut 1 excavation material"
EXC_GRADE, FILL_GRADE = "Abut 1 excavation grade", "Abut 1 backfill grade"


def _named(f, name):
    return next(e for e in f.by_type("IfcProduct") if e.Name == name)


def _volume(v, t):
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6.0)


def test_a_derived_backfill_is_linked_to_its_pit(tmp_path):
    m = _abutment()
    f = _emit(tmp_path, m)
    pit, fill = _named(f, PIT), _named(f, FILL)
    assert [(c.Name, el.Name) for c, el in fill_pairs(f)] == [(PIT, FILL)]
    assert filled_cut(f, fill) == pit
    (rel,) = f.by_type("IfcRelInterferesElements")
    assert (rel.RelatingElement, rel.RelatedElement) == (pit, fill)
    assert (rel.InterferenceType, rel.ImpliedOrder) == (FILL_TYPE, True)
    # never the schema-invalid IfcRelFillsElement (IFC4.x-development#1294)
    assert not f.by_type("IfcRelFillsElement")
    # keyed to its fill, not renumbered by the GlobalId sweep of the
    # file's other roots
    assert rel.GlobalId == m.ctx.guid(f"fills/{m.element(FILL).guid_key}")


def test_a_hand_built_fill_is_placed_in_the_cut_that_holds_it():
    """Two pits: a fill drawn inside the second is tied to it, and a fill on
    ground that was never dug is tied to none."""
    m = _abutment()
    m.add(Element("Pit 2", ifc_class="IfcEarthworksCut",
                  predefined_type="EXCAVATION",
                  geometry=_prism(70, 80, 10, 20, -6, 0)))
    m.add(Element("Pit 2 backfill", ifc_class="IfcEarthworksFill",
                  predefined_type="BACKFILL",
                  geometry=_prism(70, 80, 10, 20, -6, -2)))
    m.add(Element("Mound", ifc_class="IfcEarthworksFill",
                  predefined_type="BACKFILL",
                  geometry=_prism(100, 110, 0, 10, 0, 2)))
    assert G.link_fills(m) == [("Pit 2 backfill", "Pit 2")]
    assert m.element(FILL).fills == PIT          # derive_backfill named it
    assert m.element("Mound").fills is None


def test_the_excavated_material_is_the_cut_body_as_ground(tmp_path):
    m = _abutment()
    G.add_earthwork_grades(m, roles=ALL)
    f = _emit(tmp_path, m)
    mat, pit = _named(f, MATERIAL), _named(f, PIT)
    assert mat.is_a("IfcGeographicElement")
    assert (mat.PredefinedType, mat.ObjectType) == ("USERDEFINED",
                                                    "EXCAVATEDMATERIAL")
    assert E.get_container(mat) == f.by_type("IfcSite")[0]
    p = E.get_psets(mat)["BIMForge_Terrain"]
    assert (p["DerivedFrom"], p["DerivedFromName"]) == (pit.GlobalId, PIT)
    assert not [r for r in f.by_type("IfcRelAssociatesClassification")
                if mat in r.RelatedObjects]
    # the ground the dig takes away: the pit's own solid, 40 x 20 x 8 ft
    assert _volume(*_ifc_mesh(f, MATERIAL)) == pytest.approx(40 * 20 * 8)


def test_the_material_changes_no_takeoff(tmp_path):
    from bimforge.bim.ifc_takeoff import _build_takeoff
    from bimforge.bim.readiness import measure
    from bimforge.terrain.tests.test_surfaces_spec import build_dug_box
    plain, tmap, _ = build_dug_box(tmp_path / "a")
    dug, _, err = build_dug_box(tmp_path / "b", [{"source": "earthwork",
                                                  "roles": list(ALL)}])

    def rows(f):
        takeoff, _ = _build_takeoff(f, tmap)
        return [(r["cost_code"], r["unit"], r["quantity"],
                 sorted(e["global_id"] for e in r["elements"]))
                for r in takeoff["rows"]]
    assert rows(dug) == rows(plain)
    assert measure(dug) == measure(plain)
    assert "'DB-1 excavation material' EXCAVATEDMATERIAL" in err
    assert len(dug.by_type("IfcElement")) == \
        len(plain.by_type("IfcElement")) + 3


def _schedule():
    def task(tid, name, kind, start, finish, pattern):
        return ScheduleTask(id=tid, name=name, wbs=tid, task_type=kind,
                            start=start, finish=finish,
                            match_name_re=pattern)
    return CanonicalSchedule(name="Abut 1", tasks=[
        task("1", "Dig", "CONSTRUCTION", "2027-06-01", "2027-06-04",
             f"^{PIT}$"),
        task("2", "Footing and stem", "CONSTRUCTION", "2027-06-07",
             "2027-06-25", "footing|stem"),
        task("3", "Backfill", "CONSTRUCTION", "2027-07-01", "2027-07-02",
             f"^{FILL}$")])


def _scheduled(tmp_path):
    m = _abutment()
    G.add_earthwork_grades(m, roles=ALL)
    f = _emit(tmp_path, m)
    return f, embed_schedule(f, _schedule())


def test_the_grades_follow_the_tasks_of_their_earthwork(tmp_path):
    f, report = _scheduled(tmp_path)
    tasks = {t.Name: t for t in f.by_type("IfcTask")}

    def outputs(t):
        return sorted(r.RelatingProduct.Name for r in t.HasAssignments
                      if r.is_a("IfcRelAssignsToProduct"))

    def inputs(t):
        return sorted(o.Name for r in t.OperatesOn
                      if r.is_a("IfcRelAssignsToProcess")
                      for o in r.RelatedObjects)
    assert outputs(tasks["Dig"]) == [PIT, EXC_GRADE]
    assert inputs(tasks["Dig"]) == [MATERIAL]
    assert outputs(tasks["Backfill"]) == [FILL, FILL_GRADE]
    assert inputs(tasks["Backfill"]) == [EXC_GRADE]
    assert report.derived_assignments == 4
    assert not {MATERIAL, EXC_GRADE, FILL_GRADE} & set(
        report.unscheduled_elements)


def test_a_viewer_sees_the_pit_open_and_close(tmp_path):
    f, _ = _scheduled(tmp_path)
    spans = element_spans(f)

    def up(day):
        return {n for n in (MATERIAL, PIT, EXC_GRADE, FILL, FILL_GRADE)
                if standing(spans.get(_named(f, n).GlobalId), day)}
    assert up("2027-05-31") == {MATERIAL}                 # ground undug
    assert up("2027-06-15") == {PIT, EXC_GRADE}           # the pit is open
    assert up("2027-07-01") == {PIT, FILL, FILL_GRADE}    # backfilled
