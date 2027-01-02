"""What a removal takes away is its input (#182): est-bim schedule links a
DEMOLITION / DISMANTLE / DISPOSAL / REMOVAL task's elements by
IfcRelAssignsToProcess (element related, task relating), what any other task
builds by IfcRelAssignsToProduct (#60), and every reader takes both."""
import json

import pytest

ezdxf = pytest.importorskip("ezdxf")
shapely = pytest.importorskip("shapely")
ifcopenshell = pytest.importorskip("ifcopenshell")
pytest.importorskip("pyproj")
yaml = pytest.importorskip("yaml")

from importlib.resources import files  # noqa: E402

import ifcopenshell.api.root as root  # noqa: E402
import ifcopenshell.api.sequence as sq  # noqa: E402

from bimforge.bim import cost5d  # noqa: E402
from bimforge.bim.dxf2bim import UNIT_TO_M, build_ifc, extract_features  # noqa: E402
from bimforge.bim.sample import write_sample_dxf  # noqa: E402
from bimforge.bim.schedule4d import embed_schedule, link_inputs  # noqa: E402
from bimforge.bim.schedule_model import CanonicalSchedule, ScheduleTask  # noqa: E402
from bimforge.bim.schedule_read import (  # noqa: E402
    crews_of, element_start_dates, read_schedule, task_elements,
)
from bimforge.bim.schedule_state import element_spans  # noqa: E402


def _example(name):
    return yaml.safe_load(
        (files("bimforge.bim") / "examples" / name).read_text())


@pytest.fixture(scope="module")
def sample_ifc(tmp_path_factory):
    # sample codes: A-SLAB 03 30 00, A-WALL EF_25_10, 4x COL 05 12 00,
    # curb 32 16 13, hatch EF_25_30
    tmp = tmp_path_factory.mktemp("sched_inputs")
    dxf = write_sample_dxf(str(tmp / "s.dxf"))
    lm = _example("layer_map.example.yaml")
    feats = extract_features(dxf, lm["layers"],
                             UNIT_TO_M[lm["units"]["dxf_length_unit"]])
    ifc = str(tmp / "m.ifc")
    build_ifc(feats, lm, ifc)
    return ifc


def _mixed(removal="REMOVAL"):
    """Pour the deck, take the wall away, demolish the columns."""
    return CanonicalSchedule(name="Mixed", tasks=[
        ScheduleTask(id="deck", name="Pour deck", wbs="1",
                     task_type="CONSTRUCTION",
                     start="2026-07-10", finish="2026-07-14",
                     bid_item_codes=["03 30 00"]),          # -> IfcSlab
        ScheduleTask(id="rm", name="Take out wall", wbs="2",
                     task_type=removal,
                     start="2026-07-01", finish="2026-07-03",
                     bid_item_codes=["EF_25_10"]),          # -> IfcWall
        ScheduleTask(id="demo", name="Demolish columns", wbs="3",
                     task_type="DEMOLITION",
                     start="2026-06-20", finish="2026-06-24",
                     bid_item_codes=["05 12 00"]),          # -> 4 IfcColumns
    ])


def _inputs(model):
    """{task name: sorted classes of the elements it takes as inputs}."""
    out = {}
    for rel in model.by_type("IfcRelAssignsToProcess"):
        out.setdefault(rel.RelatingProcess.Name, []).extend(
            o.is_a() for o in rel.RelatedObjects)
    return {k: sorted(v) for k, v in out.items()}


def _outputs(model):
    """{task name: sorted classes of the elements it outputs}."""
    out = {}
    for rel in model.by_type("IfcRelAssignsToProduct"):
        for task in rel.RelatedObjects:
            out.setdefault(task.Name, []).append(rel.RelatingProduct.is_a())
    return {k: sorted(v) for k, v in out.items()}


@pytest.mark.parametrize("kind", ["REMOVAL", "DEMOLITION", "DISMANTLE",
                                  "DISPOSAL"])
def test_a_removal_task_takes_its_elements_as_inputs(sample_ifc, kind):
    sched = CanonicalSchedule(name="Rm", tasks=[
        ScheduleTask(id="rm", name="Take out", wbs="1", task_type=kind,
                     start="2026-07-10", finish="2026-07-12",
                     bid_item_codes=["05 12 00"])])         # 4 columns
    model = ifcopenshell.open(sample_ifc)
    report = embed_schedule(model, sched)
    (task,) = model.by_type("IfcTask")
    assert task.PredefinedType == kind
    # element related, task relating; one relationship holds all four
    (rel,) = model.by_type("IfcRelAssignsToProcess")
    assert rel.RelatingProcess == task
    assert sorted(o.is_a() for o in rel.RelatedObjects) == ["IfcColumn"] * 4
    assert not model.by_type("IfcRelAssignsToProduct")
    assert (report.assignments, report.input_assignments) == (4, 4)


def test_a_construction_task_outputs_what_it_builds(sample_ifc):
    sched = CanonicalSchedule(name="Build", tasks=[
        ScheduleTask(id="cols", name="Set columns", wbs="1",
                     task_type="CONSTRUCTION",
                     start="2026-07-10", finish="2026-07-12",
                     bid_item_codes=["05 12 00"])])
    model = ifcopenshell.open(sample_ifc)
    report = embed_schedule(model, sched)
    assert not model.by_type("IfcRelAssignsToProcess")
    assert _outputs(model) == {"Set columns": ["IfcColumn"] * 4}
    assert report.input_assignments == 0


def test_a_mixed_schedule_links_each_task_its_own_way(sample_ifc, tmp_path):
    model = ifcopenshell.open(sample_ifc)
    report = embed_schedule(model, _mixed())
    path = str(tmp_path / "mixed.4d.ifc")
    model.write(path)
    back = ifcopenshell.open(path)
    assert _outputs(back) == {"Pour deck": ["IfcSlab"]}
    assert _inputs(back) == {"Take out wall": ["IfcWall"],
                             "Demolish columns": ["IfcColumn"] * 4}
    # one input relationship per removal task
    assert len(back.by_type("IfcRelAssignsToProcess")) == 2
    assert (report.assignments, report.input_assignments) == (6, 5)


def test_readers_take_inputs_and_outputs_alike(sample_ifc, tmp_path):
    model = ifcopenshell.open(sample_ifc)
    embed_schedule(model, _mixed())
    path = str(tmp_path / "mixed.4d.ifc")
    model.write(path)
    back = ifcopenshell.open(path)

    # schedule_read: the task types and both link directions come back
    sched = read_schedule(back, "Mixed")
    assert {t.id: t.task_type for t in sched.tasks} == {
        "deck": "CONSTRUCTION", "rm": "REMOVAL", "demo": "DEMOLITION"}
    links = task_elements(back, "Mixed")
    assert {tid: sorted({(l["direction"]) for l in ls})  # noqa: E741
            for tid, ls in links.items()} == {
        "deck": ["output"], "rm": ["input"], "demo": ["input"]}
    assert len(links["demo"]) == 4

    # schedule_state: built at its start, removed at the removal's start
    wall = back.by_type("IfcWall")[0].GlobalId
    slab = back.by_type("IfcSlab")[0].GlobalId
    spans = element_spans(back)
    assert (spans[slab].appear, spans[slab].vanish) == ("2026-07-10", None)
    assert (spans[wall].appear, spans[wall].vanish) == (None, "2026-07-01")
    assert all(spans[c.GlobalId].vanish == "2026-06-20"
               for c in back.by_type("IfcColumn"))

    # element_start_dates (the per-element start) sees the inputs too
    starts = element_start_dates(back)
    assert starts[back.by_type("IfcWall")[0].id()] == "2026-07-01"


def test_cli_schedule_then_kml_removes_at_the_right_time(sample_ifc, tmp_path,
                                                         capsys):
    from bimforge.bim.cli import main
    src = tmp_path / "mixed.json"
    src.write_text(_mixed().to_json(), encoding="utf-8")
    out = tmp_path / "mixed.4d.ifc"
    assert main(["schedule", "--ifc", sample_ifc, "--schedule", str(src),
                 "--out", str(out)]) == 0
    assert "5 of those links" in capsys.readouterr().out
    back = ifcopenshell.open(str(out))
    assert _inputs(back) == {"Take out wall": ["IfcWall"],
                             "Demolish columns": ["IfcColumn"] * 4}
    kml = tmp_path / "mixed.kml"
    assert main(["kml", str(out), "--out", str(kml), "--schedule"]) == 0
    text = kml.read_text(encoding="utf-8")
    # the slab appears when poured; the wall and columns stand until taken
    assert "<TimeSpan><begin>2026-07-10</begin></TimeSpan>" in text
    assert "<TimeSpan><end>2026-07-01</end></TimeSpan>" in text
    assert text.count("<TimeSpan><end>2026-06-20</end></TimeSpan>") == 4


def test_a_rerun_does_not_duplicate_inputs(sample_ifc):
    model = ifcopenshell.open(sample_ifc)
    for _ in range(3):
        embed_schedule(model, _mixed())
    assert len(model.by_type("IfcTask")) == 3
    assert len(model.by_type("IfcRelAssignsToProcess")) == 2
    assert _inputs(model) == {"Take out wall": ["IfcWall"],
                              "Demolish columns": ["IfcColumn"] * 4}
    # link_inputs extends, never repeats: the same pairs again add nothing
    pairs = [(o, r.RelatingProcess)
             for r in model.by_type("IfcRelAssignsToProcess")
             for o in r.RelatedObjects]
    link_inputs(model, pairs + pairs)
    assert len(model.by_type("IfcRelAssignsToProcess")) == 2
    assert _inputs(model) == {"Take out wall": ["IfcWall"],
                              "Demolish columns": ["IfcColumn"] * 4}


def test_a_rerun_as_construction_drops_the_inputs(sample_ifc):
    # the same task re-planned as construction: its element moves from
    # input to output, nothing left behind
    model = ifcopenshell.open(sample_ifc)
    embed_schedule(model, _mixed())
    embed_schedule(model, _mixed(removal="CONSTRUCTION"))
    assert _inputs(model) == {"Demolish columns": ["IfcColumn"] * 4}
    assert _outputs(model) == {"Pour deck": ["IfcSlab"],
                               "Take out wall": ["IfcWall"]}


def test_crews_and_element_inputs_keep_their_own_relationships(sample_ifc):
    model = ifcopenshell.open(sample_ifc)
    sched = _mixed()
    embed_schedule(model, sched)
    costs = {"EF_25_10": {"cost": 5000.0, "labor_hours": 80.0},
             "05 12 00": {"cost": 9000.0, "labor_hours": 120.0}}
    cost5d.embed_cost_and_resources(model, sched, costs)
    tasks = {t.Name: t for t in model.by_type("IfcTask")}
    for name in ("Take out wall", "Demolish columns"):
        task = tasks[name]
        rels = [r for r in task.OperatesOn if r.is_a("IfcRelAssignsToProcess")]
        kinds = sorted({o.is_a("IfcResource") for o in r.RelatedObjects}
                       for r in rels)
        # one all-elements relationship, one all-crew: never mixed
        assert [sorted(k) for k in kinds] == [[False], [True]]
        (crew,) = crews_of(task)
        assert crew.is_a("IfcLaborResource")
    # the readers see the elements, not the crews, and vice versa
    links = task_elements(model, "Mixed")
    wall = model.by_type("IfcWall")[0]
    assert [(link["global_id"], link["direction"]) for link in links["rm"]] \
        == [(wall.GlobalId, "input")]
    assert len(links["demo"]) == 4
    assert crews_of(tasks["Pour deck"]) == []        # no cost for its code
    # costs again (cost5d replaces its crews): elements stay put
    cost5d.embed_cost_and_resources(model, sched, costs)
    assert _inputs(model)["Demolish columns"].count("IfcColumn") == 4
    assert len(model.by_type("IfcLaborResource")) == 2


def test_element_inputs_never_join_a_crews_relationship():
    # the crew is assigned first; the removal's elements come after
    f = ifcopenshell.file(schema="IFC4")
    root.create_entity(f, ifc_class="IfcProject")
    ws = sq.add_work_schedule(f, name="S")
    task = sq.add_task(f, work_schedule=ws, name="Demo",
                       predefined_type="DEMOLITION")
    crew = root.create_entity(f, ifc_class="IfcLaborResource", name="crew")
    cost5d.assign_crew(f, crew, task)
    walls = [root.create_entity(f, ifc_class="IfcWall", name=f"W{i}")
             for i in range(3)]
    link_inputs(f, [(w, task) for w in walls])
    cost5d.assign_crew(f, crew, task)                # held already
    rels = sorted(task.OperatesOn, key=lambda r: len(r.RelatedObjects))
    assert [list(r.RelatedObjects) for r in rels] == [[crew], walls]
    assert crews_of(task) == [crew]
    # and a second crew joins the crew's relationship, not the elements'
    other = root.create_entity(f, ifc_class="IfcLaborResource", name="crew 2")
    cost5d.assign_crew(f, other, task)
    rels = sorted(task.OperatesOn, key=lambda r: len(r.RelatedObjects))
    assert [list(r.RelatedObjects) for r in rels] == [[crew, other], walls]
    cost5d.remove_crew(f, crew)
    cost5d.remove_crew(f, other)
    assert [list(r.RelatedObjects) for r in task.OperatesOn] == [walls]


def test_earthworks_cut_and_fill_stay_outputs_under_a_removal():
    from bimforge.bim.schedule4d import link_elements
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    root.create_entity(f, ifc_class="IfcProject")
    ws = sq.add_work_schedule(f, name="S")
    task = sq.add_task(f, work_schedule=ws, name="Remove roadway",
                       predefined_type="REMOVAL")
    cut = root.create_entity(f, ifc_class="IfcEarthworksCut", name="cut")
    fill = root.create_entity(f, ifc_class="IfcEarthworksFill", name="fill")
    pave = root.create_entity(f, ifc_class="IfcPavement", name="old AC")
    assert link_elements(f, [(cut, task), (fill, task), (pave, task)]) == 1
    assert sorted(r.RelatingProduct.Name
                  for r in f.by_type("IfcRelAssignsToProduct")) == ["cut", "fill"]
    (rel,) = f.by_type("IfcRelAssignsToProcess")
    assert list(rel.RelatedObjects) == [pave] and rel.RelatingProcess == task


def test_an_unhosted_dig_stays_an_output_under_a_removal():
    """#209: a dig written unhosted (#364: IfcEarthworksElement, ObjectType
    EXCAVATION) is ground removed, done work like a cut; another earthworks
    element is not, and a removal takes it as its input."""
    from bimforge.bim.schedule4d import link_elements
    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    root.create_entity(f, ifc_class="IfcProject")
    ws = sq.add_work_schedule(f, name="S")
    task = sq.add_task(f, work_schedule=ws, name="Remove roadway",
                       predefined_type="REMOVAL")
    dig = root.create_entity(f, ifc_class="IfcEarthworksElement", name="dig")
    dig.ObjectType = "excavation"
    mound = root.create_entity(f, ifc_class="IfcEarthworksElement",
                               name="stockpile")
    mound.ObjectType = "STOCKPILE"
    assert link_elements(f, [(dig, task), (mound, task)]) == 1
    (out,) = f.by_type("IfcRelAssignsToProduct")
    assert out.RelatingProduct == dig
    (rel,) = f.by_type("IfcRelAssignsToProcess")
    assert list(rel.RelatedObjects) == [mound]


def test_a_userdefined_removal_type_is_read_from_object_type():
    from bimforge.bim.schedule4d import takes_away
    f = ifcopenshell.file(schema="IFC4")
    root.create_entity(f, ifc_class="IfcProject")
    ws = sq.add_work_schedule(f, name="S")
    task = sq.add_task(f, work_schedule=ws, name="T",
                       predefined_type="USERDEFINED")
    task.ObjectType = "removal"
    assert takes_away(task)
    task.ObjectType = "SHORING"
    assert not takes_away(task)
