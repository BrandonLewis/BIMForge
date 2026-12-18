"""The build gate's overlap check (G.2): warn, error or off, from the spec."""
from __future__ import annotations

import math
import sys
import uuid

import pytest

pytest.importorskip("manifold3d")
ifcopenshell = pytest.importorskip("ifcopenshell")

from bimforge.author import gate  # noqa: E402
from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402


def _walls(x_b=1.0, n=2):
    """2 ft cubes of concrete: wall A at x 0 and wall B at `x_b`, or with
    `n` > 2, n cubes at x = 0, 1, 2, ... each overlapping the next by 1 ft."""
    m = StructureModel("walls", ProjectContext(
        name="walls", epsg=2226, base_e=6_594_000.0, base_n=1_943_000.0,
        guid_ns=uuid.UUID(int=3003)))
    walls = ((("wall A", 0.0), ("wall B", x_b)) if n == 2
             else tuple((f"cube {i:02d}", float(i)) for i in range(n)))
    for name, x in walls:
        m.add(Element(name, ifc_class="IfcWall", material="Concrete",
                      x_ft=x, geometry={"kind": "box", "units": "ft",
                                        "boxes": [(1, 1, 1, 2, 2, 2)]},
                      quantities={"volume_cf": 8.0}))
    return m


def _post(tmp_path, m):
    out = tmp_path / "walls.ifc"
    emit_ifc(m, str(out))
    return gate.run_post(m, {"ifc": str(out)}), out


def _ours(lines):
    return [x for x in lines if x.startswith("overlap")]


def test_warn_reports_and_keeps_the_outputs(tmp_path):
    rep, out = _post(tmp_path, _walls())
    assert rep.failures == []
    (line,) = _ours(rep.warnings)
    assert '"wall A"' in line and '"wall B"' in line and "4.00 cf" in line
    assert out.exists()


def test_walls_that_touch_say_nothing(tmp_path):
    rep, _ = _post(tmp_path, _walls(x_b=2.0))
    assert _ours(rep.warnings) == []


def test_error_fails_and_deletes(tmp_path):
    m = _walls()
    gate.configure_overlaps(m, {"gate": {"overlaps": "error"}})
    rep, out = _post(tmp_path, m)
    assert len(_ours(rep.failures)) == 1
    assert not out.exists()


def test_off_runs_nothing(tmp_path):
    m = _walls()
    gate.configure_overlaps(m, {"gate": {"overlaps": "off"}})
    rep, _ = _post(tmp_path, m)
    assert _ours(rep.warnings + rep.failures) == []


def test_allow_from_the_spec(tmp_path):
    m = _walls()
    gate.configure_overlaps(m, {"gate": {
        "overlaps_allow": [["^wall B$", "^wall A$"]]}})
    rep, _ = _post(tmp_path, m)
    assert _ours(rep.warnings) == []


@pytest.mark.parametrize("bad, match", [
    ({"overlaps": "loud"}, "gate.overlaps"),
    ({"overlaps_allow": [["only one"]]}, "gate.overlaps_allow"),
    ({"overlaps_allow": [["(", "x"]]}, "gate.overlaps_allow"),
    ({"overlaps_allow": "^wall A$"},
     "gate.overlaps_allow must be a list of \[regex, regex\] pairs"),
    ({"overlaps_allow": {"^wall A$": "^wall B$"}},
     "gate.overlaps_allow must be a list"),
    ({"overlaps_allow": [[5, "x"]]}, "gate.overlaps_allow: 5 is not a string"),
])
def test_bad_settings_are_refused(bad, match):
    with pytest.raises(ValueError, match=match):
        gate.configure_overlaps(_walls(), {"gate": bad})


def test_the_model_solid_is_where_the_file_draws_it(tmp_path):
    """The gate's stand-in for an exact sweep must sit where the IFC
    reader puts the same element: a box turned 30 degrees and moved."""
    from bimforge.bim.overlap import _bodies
    m = _walls()
    el = m.element("wall B")
    el.x_ft, el.y_ft, el.z_ft, el.bearing_deg = 10.0, 5.0, 2.0, 30.0
    out = tmp_path / "turned.ifc"
    emit_ifc(m, str(out))
    f = ifcopenshell.open(str(out))
    (wall,) = [p for p in f.by_type("IfcWall") if p.Name == "wall B"]
    drawn = _bodies(f, m.ctx.ft_to_m, [wall])[0][wall.GlobalId].bounding_box()
    ours = gate._model_solid(el).bounding_box()
    assert ours == pytest.approx(drawn, abs=1e-6)
    # by hand: the cube's corner (2, 0) turned 30 degrees lies at x
    # 10 + 2 cos 30 = 11.732; its corner (0, 2) at x 10 - 2 sin 30 = 9.0
    assert ours[0] == pytest.approx(9.0, abs=1e-9)
    assert ours[3] == pytest.approx(10 + 2 * math.cos(math.radians(30)),
                                    abs=1e-9)


def test_without_manifold3d_the_gate_says_so(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "manifold3d", None)
    rep, _ = _post(tmp_path, _walls())
    said = [w for w in rep.warnings if "overlap check not run" in w]
    assert len(said) == 1
    assert [x for x in _ours(rep.warnings + rep.failures)
            if x not in said] == []


def test_yaml_off_is_off():
    """An unquoted `overlaps: off` reaches the gate as false."""
    m = _walls()
    gate.configure_overlaps(m, {"gate": {"overlaps": False}})
    assert m.overlap_gate == "off"


def _as_exact_sweep(monkeypatch, name="wall B"):
    """The gate takes `name` for an exact sweep (only the overlap check
    asks for IfcElement; the other checks still see none)."""
    def sweeps(f, cls="IfcProduct"):
        if cls != "IfcElement":
            return []
        return [p for p in f.by_type("IfcElement") if p.Name == name]
    monkeypatch.setattr(gate, "_exact_sweeps", sweeps)


def _model_body_open(monkeypatch):
    def solid(el):
        raise ValueError("open")
    monkeypatch.setattr(gate, "_model_solid", solid)


def test_a_sweep_with_no_closed_model_body_is_named_once(tmp_path,
                                                        monkeypatch):
    _as_exact_sweep(monkeypatch)
    _model_body_open(monkeypatch)
    rep, _ = _post(tmp_path, _walls())
    (line,) = [x for x in rep.warnings + rep.failures if '"wall B"' in x]
    assert "no closed model body (open)" in line


def test_the_exact_sweep_is_measured_on_the_model_body(tmp_path,
                                                      monkeypatch):
    from bimforge.bim import overlap
    _as_exact_sweep(monkeypatch)
    calls = []
    real = overlap._solid_of_shape

    def counted(v, fa):
        calls.append(len(v))
        return real(v, fa)
    monkeypatch.setattr(overlap, "_solid_of_shape", counted)
    rep, _ = _post(tmp_path, _walls())
    (line,) = _ours(rep.warnings)
    assert '"wall B"' in line and "4.00 cf" in line
    # the iterator drew wall A's one shape only: wall B is the model's
    assert len(calls) == 1


def test_not_measured_is_never_a_failure(tmp_path, monkeypatch):
    _as_exact_sweep(monkeypatch)
    _model_body_open(monkeypatch)
    m = _walls(x_b=2.0)                         # touching: no overlap
    gate.configure_overlaps(m, {"gate": {"overlaps": "error"}})
    rep, out = _post(tmp_path, m)
    assert _ours(rep.failures) == []
    (line,) = _ours(rep.warnings)
    assert "no closed model body (open)" in line
    assert out.exists()


def test_a_surface_has_no_volume_to_overlap(tmp_path):
    m = _walls()
    m.element("wall B").body = "surface"
    rep, _ = _post(tmp_path, m)
    assert _ours(rep.warnings + rep.failures) == []


@pytest.mark.parametrize("mode", ["warn", "error"])
def test_a_flood_of_overlaps_is_capped(tmp_path, mode):
    # 30 cubes, each 1 ft into the next: 29 overlaps; a cube and the one
    # after next only touch. 25 are listed and one line counts the other 4
    m = _walls(n=30)
    gate.configure_overlaps(m, {"gate": {"overlaps": mode}})
    rep, out = _post(tmp_path, m)
    lines = _ours(rep.warnings if mode == "warn" else rep.failures)
    assert len(lines) == 26
    assert lines[-1] == ("overlap: 4 more (est-bim validate --json lists "
                         "them, without the spec's allow-list)")
    assert all("4.00 cf" in x for x in lines[:-1])
    assert out.exists() == (mode == "warn")


@pytest.mark.parametrize("mode", ["warn", "error"])
def test_a_flood_not_measured_is_capped_and_never_fails(tmp_path, monkeypatch,
                                                        mode):
    # 30 cubes, each an exact sweep with no closed model body: each is not
    # measured (and so never paired), 30 lines. 25 are listed and one line
    # counts the other 5, as warnings in either mode
    monkeypatch.setattr(gate, "_exact_sweeps", lambda f, cls="IfcProduct": (
        f.by_type("IfcElement") if cls == "IfcElement" else []))
    _model_body_open(monkeypatch)
    m = _walls(n=30)
    gate.configure_overlaps(m, {"gate": {"overlaps": mode}})
    rep, out = _post(tmp_path, m)
    assert _ours(rep.failures) == []
    lines = _ours(rep.warnings)
    assert len(lines) == 26
    assert lines[:2] == [
        'overlap: "cube 00" not measured: no closed model body (open)',
        'overlap: "cube 01" not measured: no closed model body (open)']
    assert all(" not measured: " in x for x in lines[:-1])
    assert lines[-1] == "overlap: 5 more not measured"
    assert out.exists()
