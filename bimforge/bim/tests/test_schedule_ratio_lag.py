"""Ratio lags (issue #224): an IfcLagTime whose LagValue is an IfcRatioMeasure
is a fraction of the predecessor's duration ("SS + 30%"). It reads into
Dependency.lag_ratio, embeds back as an IfcRatioMeasure, and is never read
as a zero day lag."""
import json
import os

import pytest

ezdxf = pytest.importorskip("ezdxf")
pytest.importorskip("shapely")
ifcopenshell = pytest.importorskip("ifcopenshell")
pytest.importorskip("pyproj")
yaml = pytest.importorskip("yaml")

from importlib.resources import files  # noqa: E402

import ifcopenshell.api.sequence as sq  # noqa: E402

from bimforge.bim.dxf2bim import UNIT_TO_M, build_ifc, extract_features  # noqa: E402
from bimforge.bim.sample import write_sample_dxf  # noqa: E402
from bimforge.bim.schedule4d import embed_schedule  # noqa: E402
from bimforge.bim.schedule_io import from_mspdi  # noqa: E402
from bimforge.bim.schedule_model import (  # noqa: E402
    CanonicalSchedule, Dependency, ScheduleTask,
)
from bimforge.bim.schedule_read import read_schedule  # noqa: E402


@pytest.fixture(scope="module")
def sample_ifc(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ratio_lag")
    dxf = write_sample_dxf(str(tmp / "s.dxf"))
    lm = yaml.safe_load(
        (files("bimforge.bim") / "examples" / "layer_map.example.yaml")
        .read_text())
    feats = extract_features(dxf, lm["layers"],
                             UNIT_TO_M[lm["units"]["dxf_length_unit"]])
    ifc = str(tmp / "m.ifc")
    build_ifc(feats, lm, ifc)
    return ifc


def _sched(dep: Dependency) -> CanonicalSchedule:
    """FORM (10 days) and REBAR (5 days), linked by `dep`."""
    return CanonicalSchedule(name="Ratio", tasks=[
        ScheduleTask(id="FORM", name="Forms", start="2026-06-01",
                     finish="2026-06-12", duration_days=10.0),
        ScheduleTask(id="REBAR", name="Rebar", start="2026-06-04",
                     finish="2026-06-10", duration_days=5.0,
                     dependencies=[dep]),
    ])


def _embed(ifc_path, sched, out_name):
    model = ifcopenshell.open(ifc_path)
    embed_schedule(model, sched)
    out = os.path.join(os.path.dirname(ifc_path), out_name)
    model.write(out)
    return out


def _lag_values(path):
    model = ifcopenshell.open(path)
    return [(r.TimeLag.LagValue.is_a(), r.TimeLag.LagValue.wrappedValue)
            for r in model.by_type("IfcRelSequence") if r.TimeLag]


@pytest.mark.parametrize("ratio", [0.3, -0.25])
def test_ratio_lag_round_trips_write_read_write(sample_ifc, ratio):
    # SS + 30% (and a 25% lead) survive embed -> read -> embed as a ratio,
    # never converted to days and never dropped to zero
    first = _embed(sample_ifc, _sched(Dependency("FORM", "SS",
                                                 lag_ratio=ratio)),
                   f"ratio{ratio:g}.a.4d.ifc")
    assert _lag_values(first) == [("IfcRatioMeasure", pytest.approx(ratio))]

    got = read_schedule(ifcopenshell.open(first))
    dep = got.tasks[1].dependencies[0]
    assert (dep.predecessor, dep.type) == ("FORM", "SS")
    assert dep.lag_ratio == pytest.approx(ratio)
    assert dep.lag_days == 0.0

    # the read schedule embeds again (through its JSON, as a consumer would)
    again = CanonicalSchedule.from_json(got.to_json())
    second = _embed(sample_ifc, again, f"ratio{ratio:g}.b.4d.ifc")
    assert _lag_values(second) == [("IfcRatioMeasure", pytest.approx(ratio))]
    assert read_schedule(ifcopenshell.open(second)) \
        .tasks[1].dependencies[0].lag_ratio == pytest.approx(ratio)


def test_duration_lag_is_unchanged(sample_ifc):
    path = _embed(sample_ifc, _sched(Dependency("FORM", "SS", 3.0)),
                  "days.4d.ifc")
    assert _lag_values(path) == [("IfcDuration", "P3D")]
    dep = read_schedule(ifcopenshell.open(path)).tasks[1].dependencies[0]
    assert dep.lag_days == 3.0
    assert dep.lag_ratio is None


def test_canonical_json_without_a_ratio_is_byte_identical():
    text = _sched(Dependency("FORM", "SS", 3.0)).to_json()
    assert "lag_ratio" not in text
    assert CanonicalSchedule.from_json(text).to_json() == text
    # and the dependency dict is exactly the pre-#224 shape
    dep = json.loads(text)["tasks"][1]["dependencies"][0]
    assert dep == {"predecessor": "FORM", "type": "SS", "lag_days": 3.0}


def test_canonical_json_carries_a_ratio():
    sched = _sched(Dependency("FORM", "SS", lag_ratio=0.3))
    sched.tasks[1].external_dependencies = [
        Dependency("GC-1", "FS", lag_ratio=-0.1)]
    d = sched.to_dict()
    assert d["tasks"][1]["dependencies"][0] == {
        "predecessor": "FORM", "type": "SS", "lag_days": 0.0,
        "lag_ratio": 0.3}
    assert d["tasks"][1]["external_dependencies"][0]["lag_ratio"] == -0.1
    assert CanonicalSchedule.from_json(sched.to_json()) == sched


@pytest.mark.parametrize("external", [False, True])
def test_both_kinds_of_lag_are_refused(external):
    both = Dependency("FORM", "SS", lag_days=2.0, lag_ratio=0.3)
    sched = _sched(Dependency("FORM"))
    if external:
        sched.tasks[1].external_dependencies = [both]
    else:
        sched.tasks[1].dependencies = [both]
    with pytest.raises(ValueError, match="lag_days or lag_ratio"):
        sched.validate()


def test_embed_refuses_both_kinds_of_lag(sample_ifc):
    sched = _sched(Dependency("FORM", "SS", lag_days=2.0, lag_ratio=0.3))
    with pytest.raises(ValueError, match="lag_days or lag_ratio"):
        embed_schedule(ifcopenshell.open(sample_ifc), sched)


def test_external_dependency_reads_its_ratio(sample_ifc):
    path = _embed(sample_ifc, _sched(Dependency("FORM")), "ext.4d.ifc")
    model = ifcopenshell.open(path)
    other = sq.add_work_schedule(model, name="GC")
    gc = sq.add_task(model, work_schedule=other, name="GC tie",
                     identification="GC-1")
    rebar = next(t for t in model.by_type("IfcTask") if t.Name == "Rebar")
    rel = sq.assign_sequence(model, relating_process=gc,
                             related_process=rebar,
                             sequence_type="START_START")
    rel.TimeLag = model.create_entity(
        "IfcLagTime", DurationType="WORKTIME",
        LagValue=model.create_entity("IfcRatioMeasure", 0.4))
    ext = read_schedule(model, "Ratio").tasks[1].external_dependencies
    assert len(ext) == 1
    assert ext[0].type == "SS"
    assert ext[0].lag_ratio == pytest.approx(0.4)
    assert ext[0].lag_days == 0.0


def test_unreadable_lag_warns_instead_of_reading_zero(sample_ifc):
    path = _embed(sample_ifc, _sched(Dependency("FORM", "SS", 3.0)),
                  "bad.4d.ifc")
    model = ifcopenshell.open(path)
    rel = next(r for r in model.by_type("IfcRelSequence") if r.TimeLag)
    # years are not work time: no fixed number of work days
    rel.TimeLag.LagValue = model.create_entity("IfcDuration", "P1Y")
    with pytest.warns(UserWarning, match=r"REBAR.*FORM.*P1Y"):
        got = read_schedule(model)
    assert got.tasks[1].dependencies[0].lag_ratio is None


# ---------------------------------------------------------------------------
# MSPDI: LagFormat 19 (%) / 20 (e%) / 51 (%?) / 52 (e%?) are percent lags
# ---------------------------------------------------------------------------

def _mspdi(link_lag: int, lag_format: int | None) -> bytes:
    fmt = f"<LagFormat>{lag_format}</LagFormat>" if lag_format else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Project xmlns="http://schemas.microsoft.com/project">
  <Name>Ratio</Name>
  <Tasks>
    <Task><UID>1</UID><Name>Forms</Name><OutlineNumber>1</OutlineNumber>
      <Start>2026-06-01T08:00:00</Start><Finish>2026-06-12T17:00:00</Finish>
    </Task>
    <Task><UID>2</UID><Name>Rebar</Name><OutlineNumber>2</OutlineNumber>
      <Start>2026-06-04T08:00:00</Start><Finish>2026-06-10T17:00:00</Finish>
      <PredecessorLink><PredecessorUID>1</PredecessorUID><Type>3</Type>
        <LinkLag>{link_lag}</LinkLag>{fmt}</PredecessorLink>
    </Task>
  </Tasks>
</Project>""".encode()


@pytest.mark.parametrize("fmt", [19, 20, 51, 52])
def test_mspdi_percent_lag_reads_as_a_ratio(fmt):
    dep = from_mspdi(_mspdi(30, fmt)).tasks[1].dependencies[0]
    assert dep.type == "SS"
    assert dep.lag_ratio == pytest.approx(0.3)
    assert dep.lag_days == 0.0


def test_mspdi_negative_percent_lag_is_a_lead():
    dep = from_mspdi(_mspdi(-25, 19)).tasks[1].dependencies[0]
    assert dep.lag_ratio == pytest.approx(-0.25)


@pytest.mark.parametrize("fmt", [7, None])
def test_mspdi_duration_lag_still_reads_as_days(fmt):
    # 2 work days = 2 * 8 h * 60 min * 10 tenths
    dep = from_mspdi(_mspdi(9600, fmt)).tasks[1].dependencies[0]
    assert dep.lag_days == 2.0
    assert dep.lag_ratio is None
