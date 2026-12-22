"""The spec's `surfaces:` block (G.10, #183): design grades in a build.

A LandXML surface and the structure excavation and backfill grades, asked
for in the spec, built by `est-bim build` and read back; the same build
without the block is the baseline every other element is held to.
"""
from __future__ import annotations

import contextlib
import io
import re

import pytest

pytest.importorskip("manifold3d")
ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.util.element as E  # noqa: E402
import ifcopenshell.util.unit  # noqa: E402
import yaml  # noqa: E402

from bimforge.author.tests._facility import EXAMPLES  # noqa: E402
from bimforge.terrain import surfaces as S  # noqa: E402

#: demo-box with a structure excavation round its first footing, and the
#: backfill derived from it, as a family on the family path
_FAMILY = '''
from bimforge.author.backfill import derive_backfill
from bimforge.author.families import demo_box
from bimforge.author.model import Element


def build(params, ctx):
    m = demo_box.build(params, ctx)
    m.add(Element("DB-1 excavation", ifc_class="IfcEarthworksCut",
                  predefined_type="EXCAVATION",
                  geometry={"kind": "prism", "units": "ft",
                            "base": [(-4, -4), (4, -4), (4, 4), (-4, 4)],
                            "z_bot": -1.0, "z_top": 3.0}))
    derive_backfill(m, "DB-1 excavation", "DB-1 backfill", top=1.5)
    return m


FAMILIES = {"g10-dug-box": build}
'''

_LANDXML = '''<?xml version="1.0" encoding="UTF-8"?>
<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2" version="1.2">
<Units><Imperial linearUnit="USSurveyFoot"/></Units>
<CoordinateSystem epsgCode="2226"/>
<Surfaces>
<Surface name="FG"><Definition surfType="TIN" elevMin="-1.79769313486232E+308">
<Pnts>
<P id="1">1942990.0 6593990.0 203.0</P>
<P id="2">1942990.0 6594030.0 203.5</P>
<P id="3">1943010.0 6594030.0 204.0</P>
<P id="4">1943010.0 6593990.0 203.25</P>
<P id="5">1943050.0 6594010.0 150.0</P>
</Pnts>
<Faces><F>1 2 3</F><F>1 3 4</F><F i="1">4 3 5</F></Faces>
</Definition></Surface>
</Surfaces>
</LandXML>
'''


def build_dug_box(tmp_path, surfaces=None, schema=None):
    """Build demo-box with a structure excavation and backfill round its
    first footing (and `surfaces:` when given, on `schema` when given).
    Returns (the IFC, read; the takeoff map; the build's stderr)."""
    from bimforge.author.families.registry import build_from_spec
    fam = tmp_path / "families"
    fam.mkdir(parents=True, exist_ok=True)
    (fam / "g10_dug_box.py").write_text(_FAMILY, "utf-8")
    for entry in EXAMPLES.iterdir():
        if entry.name.startswith("demo-box"):
            (tmp_path / entry.name).write_text(entry.read_text("utf-8"), "utf-8")
    (tmp_path / "design.xml").write_text(_LANDXML, "utf-8")
    spec = tmp_path / "demo-box.spec.yaml"
    text = re.sub(r"(?m)^family: .*$", "family: g10-dug-box",
                  spec.read_text("utf-8"))
    if schema is not None:
        text = re.sub(r"(?m)^project:\n", f"project:\n  schema: {schema}\n",
                      text)
    if surfaces is not None:
        text += yaml.safe_dump({"surfaces": surfaces}, sort_keys=False)
    spec.write_text(text, "utf-8")
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = build_from_spec(str(spec), family_paths=[fam])
    assert rc == 0, err.getvalue()
    doc = yaml.safe_load(text)
    return (ifcopenshell.open(str(tmp_path / doc["outputs"]["ifc"])),
            yaml.safe_load((tmp_path / doc["outputs"]["takeoff_map"])
                           .read_text("utf-8")), err.getvalue())


SURFACES = [{"source": "landxml", "path": "design.xml", "surface": "FG"},
            {"source": "earthwork"}]


def test_a_spec_asks_for_its_grades(tmp_path):
    f, _, err = build_dug_box(tmp_path, SURFACES)
    grades = {g.Name: g.ObjectType for g in f.by_type("IfcGeographicElement")
              if g.PredefinedType == "USERDEFINED"}
    assert grades == {"FG": "FINISHEDGRADE",
                      "DB-1 excavation grade": "EXCAVATIONGRADE",
                      "DB-1 backfill grade": "BACKFILLGRADE"}
    assert "surfaces[0]: 'FG' FINISHEDGRADE" in err
    assert "1 invisible left out" in err
    fg = next(g for g in f.by_type("IfcGeographicElement") if g.Name == "FG")
    (mesh,) = [r for r in fg.Representation.Representations
               if r.RepresentationIdentifier == "Body"][0].Items
    # the four visible-face points, less the base point, in metres
    k = ifcopenshell.util.unit.calculate_unit_scale(f)
    ft = 1200.0 / 3937.0
    assert [tuple(round(c * k / ft, 6) for c in p)
            for p in mesh.Coordinates.CoordList] == [
        (-10.0, -10.0, 3.0), (30.0, -10.0, 3.5), (30.0, 10.0, 4.0),
        (-10.0, 10.0, 3.25)]
    assert [tuple(t) for t in mesh.CoordIndex] == [(1, 2, 3), (1, 3, 4)]
    eg = next(g for g in f.by_type("IfcGeographicElement")
              if g.ObjectType == "EXCAVATIONGRADE")
    p = E.get_psets(eg)["BIMForge_Terrain"]
    (dig,) = [e for e in f.by_type("IfcElement")
              if e.Name == "DB-1 excavation"]
    assert (p["DerivedFrom"], p["DerivedFromName"]) == (
        dig.GlobalId, "DB-1 excavation")


def test_the_grades_change_no_takeoff(tmp_path):
    from bimforge.bim.ifc_takeoff import _build_takeoff
    from bimforge.bim.readiness import measure
    plain, tmap, _ = build_dug_box(tmp_path / "a")
    graded, tmap2, _ = build_dug_box(tmp_path / "b", SURFACES)
    assert tmap == tmap2

    def rows(f):
        takeoff, _ = _build_takeoff(f, tmap)
        return [(r["cost_code"], r["unit"], r["quantity"],
                 sorted(e["global_id"] for e in r["elements"]))
                for r in takeoff["rows"]]
    assert rows(graded) == rows(plain)
    assert measure(graded) == measure(plain)
    assert len(graded.by_type("IfcElement")) == \
        len(plain.by_type("IfcElement")) + 3


@pytest.mark.parametrize("block, match", [
    ({}, "must be a list"),
    (["x"], r"surfaces\[0\]: must be a mapping"),
    ([{"source": "npz"}], "source 'npz' is not one of"),
    ([{"source": "landxml"}], "needs `path`"),
    ([{"source": "landxml", "path": "a.xml", "role": "existing"}],
     "role 'existing'"),
    ([{"source": "landxml", "path": "a.xml", "roles": ["backfill"]}],
     r"unknown keys \['roles'\]"),
    ([{"source": "earthwork", "roles": ["finished"]}], "must be some of"),
    ([{"source": "earthwork", "roles": 42}], "must be some of"),
    ([{"source": "earthwork", "faces": "quads"}], "faces 'quads'"),
])
def test_a_bad_block_is_refused(block, match):
    with pytest.raises(ValueError, match=match):
        S.parse(block, None)


def test_an_empty_block_asks_for_nothing():
    assert S.parse([], None) == []


def test_the_block_parses(tmp_path):
    a, b = S.parse([{"source": "landxml", "path": "d.xml", "surface": "FG",
                     "role": "subgrade", "name": "Sub", "faces": "merged"},
                    {"source": "earthwork", "roles": "backfill"}], tmp_path)
    assert (a.path, a.surface, a.role, a.name, a.faces) == (
        str(tmp_path / "d.xml"), "FG", "subgrade", "Sub", "merged")
    assert (b.source, b.roles, b.faces) == ("earthwork", ("backfill",),
                                            "triangles")


def test_an_earthwork_entry_with_nothing_to_grade_fails(tmp_path):
    from bimforge.author.model import StructureModel
    from bimforge.author.project import ProjectContext
    import uuid
    ctx = ProjectContext(name="x", guid_ns=uuid.UUID(int=1))
    with pytest.raises(ValueError, match="found no structure excavation"):
        S.add_spec_surfaces(StructureModel("x", ctx), ctx,
                            S.parse([{"source": "earthwork"}], None),
                            log=lambda m: None)
