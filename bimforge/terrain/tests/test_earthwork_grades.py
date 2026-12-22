"""Excavation and backfill grades from their own earthwork's body (#183).

An EXCAVATIONGRADE is the faces of a structure excavation's cut solid that
do not face up (the dig's bottom and sides), turned to face into the dig; a
BACKFILLGRADE is the faces of a structure backfill that face up with no fill
above them (the top of the fill as placed). The models are real, emitted
and read back; each grade's faces are checked against the source element's
own faces as the IFC tessellates them.
"""
from __future__ import annotations

import math
import uuid

import pytest

pytest.importorskip("manifold3d")
ifcopenshell = pytest.importorskip("ifcopenshell")
import ifcopenshell.geom  # noqa: E402
import ifcopenshell.util.element as E  # noqa: E402
import numpy as np  # noqa: E402

from bimforge.author.backfill import derive_backfill  # noqa: E402
from bimforge.author.emit_ifc import emit_ifc  # noqa: E402
from bimforge.author.model import Element, StructureModel  # noqa: E402
from bimforge.author.project import ProjectContext  # noqa: E402
from bimforge.terrain import earthwork_grades as G  # noqa: E402

FT = 1200.0 / 3937.0
PIT, FILL = "Abut 1 excavation", "Abut 1 backfill"


def _prism(x0, x1, y0, y1, z0, z1):
    return {"kind": "prism", "units": "ft",
            "base": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
            "z_bot": z0, "z_top": z1}


def _ctx():
    return ProjectContext(name="abut", epsg=2226, base_e=6_594_000.0,
                          base_n=1_943_000.0, guid_ns=uuid.UUID(int=183))


def _abutment():
    """test_backfill's abutment: a 40 x 20 x 8 ft pit voiding the ground,
    a 30 x 12 x 3 ft footing, a 20 x 4 ft stem from the footing to El +10,
    and the backfill to El -1 derived from the pit."""
    m = StructureModel("abut", _ctx())
    m.add(Element("existing ground", ifc_class="IfcGeographicElement",
                  predefined_type="TERRAIN", geometry=_prism(0, 60, 0, 40, -20, 0),
                  quantities={"volume_cf": 60 * 40 * 20}))
    m.add(Element(PIT, ifc_class="IfcEarthworksCut", predefined_type="EXCAVATION",
                  geometry=_prism(10, 50, 10, 30, -8, 0), voids="existing ground",
                  quantities={"volume_cf": 40 * 20 * 8}))
    m.add(Element("Abut 1 footing", ifc_class="IfcFooting",
                  geometry=_prism(15, 45, 14, 26, -8, -5),
                  quantities={"volume_cf": 30 * 12 * 3}))
    m.add(Element("Abut 1 stem", ifc_class="IfcWall",
                  geometry=_prism(20, 40, 18, 22, -5, 10),
                  quantities={"volume_cf": 20 * 4 * 15}))
    derive_backfill(m, PIT, FILL, top=-1.0)
    return m


def _tri_stats(v, t):
    """(area, plan area, unit normals) of triangles t over vertices v."""
    v, t = np.asarray(v, float), np.asarray(t, int).reshape(-1, 3)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    length = np.linalg.norm(n, axis=1)
    return length.sum() / 2, np.abs(n[:, 2]).sum() / 2, n / length[:, None]


def _ifc_mesh(f, name, world=True):
    s = ifcopenshell.geom.settings()
    s.set("use-world-coords", world)
    el = next(e for e in f.by_type("IfcProduct") if e.Name == name)
    sh = ifcopenshell.geom.create_shape(s, el)
    return (np.asarray(sh.geometry.verts).reshape(-1, 3) / FT,
            np.asarray(sh.geometry.faces).reshape(-1, 3))


def _grade(f, name):
    g = next(e for e in f.by_type("IfcGeographicElement") if e.Name == name)
    (body,) = [r for r in g.Representation.Representations
               if r.RepresentationIdentifier == "Body"]
    (mesh,) = body.Items
    return g, mesh


def _faces_of(v, t, keep):
    """The (area, plan area) of the triangles whose unit normal z passes
    `keep`."""
    _, _, nrm = _tri_stats(v, t)
    sel = np.asarray(t)[keep(nrm[:, 2])]
    a, pa, _ = _tri_stats(v, sel)
    return a, pa


def _emit(tmp_path, m):
    out = tmp_path / "abut.ifc"
    emit_ifc(m, str(out))
    return ifcopenshell.open(str(out))


def test_structure_excavation_and_backfill_are_found():
    m = _abutment()
    m.add(Element("Cut 1", ifc_class="IfcEarthworksCut", predefined_type="CUT",
                  geometry=_prism(0, 1, 0, 1, -1, 0)))
    m.add(Element("Fill 1", ifc_class="IfcEarthworksFill",
                  predefined_type="EMBANKMENT",
                  geometry=_prism(0, 1, 0, 1, 0, 1)))
    # the roadway's cut and embankment are not a structure's
    assert [(el.name, role) for el, role in G.structure_earthwork(m)] == [
        (PIT, "excavation"), (FILL, "backfill")]


def test_the_excavation_grade_is_the_dig_bottom_and_sides(tmp_path):
    m = _abutment()
    n = len(m.elements)
    (eg, bg) = G.add_earthwork_grades(m)
    assert len(m.elements) == n + 2
    assert (eg.name, eg.object_type, eg.predefined_type) == (
        "Abut 1 excavation grade", "EXCAVATIONGRADE", "USERDEFINED")
    assert (eg.classifications, eg.quantities, eg.body) == ([], {}, "surface")
    v, t = eg.geometry["verts"], eg.geometry["tris"]
    area, plan, nrm = _tri_stats(v, t)
    # bottom 40 x 20 and four vertical sides 8 ft high; no top
    assert area == pytest.approx(40 * 20 + 2 * (40 + 20) * 8)
    assert plan == pytest.approx(40 * 20)
    # turned into the dig: up from the bottom, inward from the sides
    assert (nrm[:, 2] >= -1e-9).all()
    cx, cy = 30.0, 20.0
    for tri, nz in zip(t, nrm):
        c = np.mean([v[i] for i in tri], axis=0)
        if abs(nz[2]) < 1e-9:
            assert (cx - c[0]) * nz[0] + (cy - c[1]) * nz[1] > 0
    assert max(p[2] for p in v) == 0.0 and min(p[2] for p in v) == -8.0


def test_the_backfill_grade_is_its_top_with_the_stem_hole():
    m = _abutment()
    G.add_earthwork_grades(m, roles=("backfill",))
    bg = m.element("Abut 1 backfill grade")
    assert bg.object_type == "BACKFILLGRADE"
    v, t = bg.geometry["verts"], bg.geometry["tris"]
    area, plan, nrm = _tri_stats(v, t)
    # the pit's 40 x 20 at El -1 less the stem's 20 x 4
    assert area == pytest.approx(800 - 80) and plan == pytest.approx(720)
    assert all(p[2] == pytest.approx(-1.0) for p in v)
    assert (nrm[:, 2] > 0).all()
    # only the backfill grade was asked for
    assert not [e for e in m.elements if e.object_type == "EXCAVATIONGRADE"]


def test_a_face_under_the_fill_is_not_its_top():
    """A pipe bedded in the trench: the fill under it has an up-facing face
    (the pipe's bed), but fill lies over the pipe, so the bed is inside the
    work and only the top at El -1 is the grade."""
    m = StructureModel("trench", _ctx())
    m.add(Element("Trench", ifc_class="IfcEarthworksCut",
                  predefined_type="TRENCH",
                  geometry=_prism(0, 20, 0, 10, -8, 0)))
    m.add(Element("Pipe", ifc_class="IfcPipeSegment",
                  geometry=_prism(-1, 21, 3, 7, -6, -4)))
    derive_backfill(m, "Trench", "Trench backfill", top=-1.0, pieces=None)
    (bg,) = G.add_earthwork_grades(m, roles=("backfill",))
    v, t = bg.geometry["verts"], bg.geometry["tris"]
    area, _, _ = _tri_stats(v, t)
    assert area == pytest.approx(20 * 10)
    assert all(p[2] == pytest.approx(-1.0) for p in v)
    # the bed is there, facing up, in the fill's own body
    bv, bt = G.body_mesh(m.element("Trench backfill"))
    _, _, nrm = _tri_stats(bv, bt)
    beds = [tri for tri, nz in zip(bt, nrm[:, 2]) if nz > 0.5
            and all(abs(bv[i][2] + 6.0) < 1e-9 for i in tri)]
    assert beds


def test_a_buried_footing_leaves_only_the_top():
    """A footing the fill covers whole is a cavity in the fill: the fill
    under it faces up, inside the work, and is not the grade."""
    m = StructureModel("buried", _ctx())
    m.add(Element("Pit", ifc_class="IfcEarthworksCut",
                  geometry=_prism(-4, 4, -4, 4, -1, 3)))
    m.add(Element("Footing", ifc_class="IfcFooting",
                  geometry=_prism(-2, 2, -2, 2, 0, 2)))
    derive_backfill(m, "Pit", "Pit backfill", top=2.5, pieces=None)
    (bg,) = G.add_earthwork_grades(m, roles=("backfill",))
    area, plan, _ = _tri_stats(bg.geometry["verts"], bg.geometry["tris"])
    assert (area, plan) == pytest.approx((64.0, 64.0))
    assert all(p[2] == pytest.approx(2.5) for p in bg.geometry["verts"])


def test_a_sloped_dig_is_a_grade_up_into_the_dig():
    """A 1:1 pit, 10 x 10 at the bottom (El -5) and 20 x 20 at the top: the
    grade is the bottom and four slopes, every face up, over the top's
    20 x 20 in plan and no more."""
    lo, hi = [(-5, -5), (5, -5), (5, 5), (-5, 5)], [(-10, -10), (10, -10),
                                                     (10, 10), (-10, 10)]
    verts = [(x, y, -5.0) for x, y in lo] + [(x, y, 0.0) for x, y in hi]
    tris = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)]
    for i in range(4):
        j = (i + 1) % 4
        tris += [(i, j, 4 + j), (i, 4 + j, 4 + i)]
    m = StructureModel("pit", _ctx())
    m.add(Element("Pit", ifc_class="IfcEarthworksCut",
                  predefined_type="BASE_EXCAVATION",
                  geometry={"kind": "mesh", "units": "ft", "verts": verts,
                            "tris": tris}))
    (eg,) = G.add_earthwork_grades(m)
    area, plan, nrm = _tri_stats(eg.geometry["verts"], eg.geometry["tris"])
    assert area == pytest.approx(100 + 4 * 15 * 5 * math.sqrt(2))
    assert plan == pytest.approx(400)
    assert (nrm[:, 2] > 0).all()


def test_the_grades_match_their_elements_faces_in_the_ifc(tmp_path):
    """Read back: each grade is an open IfcTriangulatedFaceSet in the
    IfcSite whose faces are the source element's own, as the IFC writes the
    element: the same area, over the same plan, every grade vertex on the
    element's surface."""
    m = _abutment()
    G.add_earthwork_grades(m)
    f = _emit(tmp_path, m)
    for gname, src, keep in (
            ("Abut 1 excavation grade", PIT, lambda nz: nz <= 1e-9),
            ("Abut 1 backfill grade", FILL, lambda nz: nz > 1e-9)):
        g, mesh = _grade(f, gname)
        assert mesh.is_a("IfcTriangulatedFaceSet") and mesh.Closed is False
        assert E.get_container(g) == f.by_type("IfcSite")[0]
        assert not [r for r in f.by_type("IfcRelAssociatesClassification")
                    if g in r.RelatedObjects]
        p = E.get_psets(g)["BIMForge_Terrain"]
        (el,) = [e for e in f.by_type("IfcElement") if e.Name == src]
        # the source by its GlobalId (G.10h), and by name for a reader
        assert (p["DerivedFrom"], p["DerivedFromName"],
                p["SurfaceRole"]) == (el.GlobalId, src, g.ObjectType)
        gv, gt = _ifc_mesh(f, gname)
        sv, st = _ifc_mesh(f, src)
        ga, gp = _faces_of(gv, gt, lambda nz: nz > -2)
        sa, sp = _faces_of(sv, st, keep)
        if src == FILL:
            # the fill's up faces are its top; none is covered here
            assert sa == pytest.approx(ga, rel=1e-9)
        else:
            assert (ga, gp) == pytest.approx((sa, sp), rel=1e-9)
        # every grade vertex is one of the element's own (no point moved)
        d = np.min(np.linalg.norm(gv[:, None, :] - sv[None, :, :], axis=2),
                   axis=1)
        assert d.max() < 1e-6


def test_the_other_elements_are_unchanged(tmp_path):
    """The grades add two IfcGeographicElements and nothing else: every
    other element's quantities, the readiness row and the model-elements
    send are the model's own."""
    from bimforge.bim.model_elements import plan_modelled_elements
    from bimforge.bim.readiness import measure
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    plain = _emit(tmp_path / "a", _abutment())
    m = _abutment()
    G.add_earthwork_grades(m)
    graded = _emit(tmp_path / "b", m)

    def products(f):
        return sorted((e.GlobalId, e.is_a(), e.Name) for e in
                      f.by_type("IfcElement")
                      if e.ObjectType not in ("EXCAVATIONGRADE",
                                              "BACKFILLGRADE"))

    def qtos(f):
        return {e.GlobalId: {k: {n: x for n, x in v.items() if n != "id"}
                             for k, v in E.get_psets(e, qtos_only=True)
                             .items()} for e in f.by_type("IfcElement")
                if e.ObjectType not in ("EXCAVATIONGRADE", "BACKFILLGRADE")}
    assert products(graded) == products(plain)
    assert qtos(graded) == qtos(plain)
    assert measure(graded) == measure(plain)
    a = plan_modelled_elements(plain, all_elements=True)
    b = plan_modelled_elements(graded, all_elements=True)
    assert a["elements"] == b["elements"]
    assert {s["name"] for s in b["skipped"]} - {s["name"] for s in
                                               a["skipped"]} == {
        "Abut 1 excavation grade", "Abut 1 backfill grade"}


def test_grades_are_asked_for_never_added_by_themselves(tmp_path):
    f = _emit(tmp_path, _abutment())
    assert not [g for g in f.by_type("IfcGeographicElement")
                if g.ObjectType in ("EXCAVATIONGRADE", "BACKFILLGRADE")]


def test_a_derived_backfill_ignores_the_grades():
    """A backfill derived after the grades are added takes nothing away for
    them: they are ground, not bodies standing in the pit."""
    m = _abutment()
    before = m.element(FILL).quantities["volume_cf"]
    m.elements.remove(m.element(FILL))
    G.add_earthwork_grades(m, roles=("excavation",))
    derive_backfill(m, PIT, FILL, top=-1.0)
    assert m.element(FILL).quantities["volume_cf"] == pytest.approx(before)
