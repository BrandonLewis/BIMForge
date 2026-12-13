"""G.10j: a ground surface's coplanar triangles joined into polygons,
losslessly, and an IFC written as .ifczip. Every expected value is worked
by hand from the fixtures below.

A grid's cells are unit squares, each split by its diagonal from its
lower-left corner, (i, j) -> (i + 1, j + 1), into two triangles wound
counter-clockwise seen from above (normal +z):
    (i, j), (i + 1, j), (i + 1, j + 1)   and   (i, j), (i + 1, j + 1), (i, j + 1)
"""
import math
import uuid
import zipfile

import pytest

from bimforge.author.facets import merge_surface_faces


def _cell(i, j, z=lambda x, y: 0.0):
    p = lambda x, y: (float(x), float(y), float(z(x, y)))   # noqa: E731
    return [(p(i, j), p(i + 1, j), p(i + 1, j + 1)),
            (p(i, j), p(i + 1, j + 1), p(i, j + 1))]


def _grid(n, z=lambda x, y: 0.0, skip=()):
    return [t for j in range(n) for i in range(n) if (i, j) not in skip
            for t in _cell(i, j, z)]


def _area(ring, n=(0.0, 0.0, 1.0)):
    """A planar ring's area about the unit normal n: positive when it runs
    counter-clockwise seen from n."""
    s = [0.0, 0.0, 0.0]
    for p, q in zip(ring, ring[1:] + ring[:1]):
        s[0] += p[1] * q[2] - p[2] * q[1]
        s[1] += p[2] * q[0] - p[0] * q[2]
        s[2] += p[0] * q[1] - p[1] * q[0]
    return 0.5 * sum(a * b for a, b in zip(s, n))


def test_a_flat_two_by_two_grid_is_one_face():
    # 8 triangles, all on z = 0 and joined edge to edge: one face. Its ring
    # is the grid's rim, the 4 corners and the 4 edge midpoints (each a
    # corner of the triangles beside it, so kept though collinear); the
    # centre (1, 1) is inside and no longer referenced. Area 2 x 2 = 4, the
    # 8 triangles' 8 x 1/2
    tris = _grid(2)
    assert len(tris) == 8
    (face,) = merge_surface_faces(tris)
    outer, holes = face
    assert holes == []
    assert sorted(outer) == sorted(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2.0, 1.0, 0.0),
         (2.0, 2.0, 0.0), (1.0, 2.0, 0.0), (0.0, 2.0, 0.0), (0.0, 1.0, 0.0)])
    assert (1.0, 1.0, 0.0) not in outer
    assert _area(outer) == pytest.approx(4.0)          # counter-clockwise
    # the ring walks the rim in order: each step one unit along an edge
    assert all(math.dist(p, q) == pytest.approx(1.0)
               for p, q in zip(outer, outer[1:] + outer[:1]))


def test_a_hipped_surface_keeps_its_planes():
    # a hip roof over the 2 x 2 square: its rim's 8 points (corners and
    # edge midpoints, z = 0) each joined to the apex (1, 1, 1), 8 triangles
    # wound counter-clockwise from above. The two beside each edge share
    # its plane: south z = y through (0,0,0) (1,0,0) (2,0,0) (1,1,1), then
    # east z = 2 - x, north z = 2 - y, west z = x. Four faces of four
    # points (corner, midpoint, corner, apex), each a triangle of base 2
    # and height sqrt(1 + 1) = sqrt(2), so area sqrt(2); 4 sqrt(2) in all,
    # the 8 triangles' 8 x sqrt(2)/2
    rim = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1)]
    apex = (1.0, 1.0, 1.0)
    tris = [((float(a[0]), float(a[1]), 0.0), (float(b[0]), float(b[1]), 0.0),
             apex) for a, b in zip(rim, rim[1:] + rim[:1])]
    faces = merge_surface_faces(tris)
    r = 1 / math.sqrt(2)
    normals = [(0, -r, r), (r, 0, r), (0, r, r), (-r, 0, r)]
    assert len(faces) == 4
    for (outer, holes), n, (a, b, c) in zip(faces, normals,
                                            [(0, 1, 2), (2, 3, 4), (4, 5, 6),
                                             (6, 7, 0)]):
        assert not holes and len(outer) == 4
        assert set(outer) == {(float(rim[k][0]), float(rim[k][1]), 0.0)
                              for k in (a, b, c)} | {apex}
        assert _area(outer, n) == pytest.approx(math.sqrt(2))


def test_a_hole_is_a_ring_wound_the_other_way():
    # a 3 x 3 grid without its centre cell: 16 triangles, one face. Outer
    # ring: the rim's 12 points (3 a side), counter-clockwise, area 9;
    # hole: the missing cell's 4 corners, clockwise, area -1; 8 in all
    tris = _grid(3, skip={(1, 1)})
    assert len(tris) == 16
    ((outer, holes),) = merge_surface_faces(tris)
    assert len(outer) == 12 and _area(outer) == pytest.approx(9.0)
    (hole,) = holes
    assert sorted(hole) == [(1.0, 1.0, 0.0), (1.0, 2.0, 0.0),
                            (2.0, 1.0, 0.0), (2.0, 2.0, 0.0)]
    assert _area(hole) == pytest.approx(-1.0)


def test_a_hole_that_touches_the_rim_stays_triangles():
    # the 3 x 3 grid without its centre and its north-east cells: the hole
    # and the rim meet at (2, 2), where the boundary passes twice, so the
    # 14 triangles are written as they are
    tris = _grid(3, skip={(1, 1), (2, 2)})
    faces = merge_surface_faces(tris)
    assert len(faces) == 14
    assert [f[0] for f in faces] == [list(t) for t in tris]


def test_only_what_lies_in_the_plane_merges():
    # one cell, its far corner 1e-6 off the plane of the first triangle:
    # more than the 1e-7 tolerance, so two faces; 1e-8 is within it, one
    for dz, n in ((1e-6, 2), (1e-8, 1)):
        tris = _cell(0, 0, lambda x, y, dz=dz: dz if (x, y) == (0, 1) else 0)
        assert len(merge_surface_faces(tris)) == n


def test_a_triangle_wound_the_other_way_does_not_merge():
    # the cell's second triangle reversed (normal -z): not the same face
    a, b = _cell(0, 0)
    assert len(merge_surface_faces([a, b[::-1]])) == 2


def test_a_reversed_triangle_leaves_the_rest_to_merge():
    # the flat 2 x 2 grid with its first triangle, (0,0) (1,0) (1,1),
    # reversed: it stays alone, and the other 7 join. Their ring is the
    # rim's 8 points with the centre (1, 1) added, the reversed triangle's
    # edges (0,0)-(1,1)-(1,0) now on the boundary: 9 points, area 4 - 1/2
    tris = _grid(2)
    tris[0] = tris[0][::-1]
    (alone, _), (outer, holes) = merge_surface_faces(tris)
    assert alone == list(tris[0])
    assert len(outer) == 9 and not holes and (1.0, 1.0, 0.0) in outer
    assert _area(outer) == pytest.approx(3.5)


def test_an_edge_on_three_triangles_is_not_crossed():
    # three flat triangles on the one edge (0,0)-(1,0): a fold, not a
    # surface, so none joins another across it
    tris = [((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 1.0, 0.0)),
            ((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.5, -1.0, 0.0)),
            ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 2.0, 0.0))]
    assert [f[0] for f in merge_surface_faces(tris)] == [list(t) for t in tris]


def test_faces_are_disjoint_pieces_in_first_triangle_order():
    # two flat cells, apart: each its own square, in the order given
    tris = _cell(5, 0) + _cell(0, 0)
    faces = merge_surface_faces(tris)
    assert [sorted(f[0]) for f in faces] == [
        sorted([(5.0, 0.0, 0.0), (6.0, 0.0, 0.0), (6.0, 1.0, 0.0),
                (5.0, 1.0, 0.0)]),
        sorted([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0),
                (0.0, 1.0, 0.0)])]


# ------------------------------------------------------------- the IFC


def _ground_model(tris_ft, name="ground", predefined="TERRAIN"):
    from bimforge.author.model import Element, StructureModel
    from bimforge.author.project import ProjectContext
    ctx = ProjectContext(name="Surface Fixture", epsg=2226,
                         base_e=6_594_000.0, base_n=1_943_000.0,
                         guid_ns=uuid.UUID(int=12))
    m = StructureModel(name, ctx)
    index = {}
    tris = []
    for t in tris_ft:
        tris.append(tuple(index.setdefault(p, len(index)) for p in t))
    verts = list(index)
    m.add(Element(
        "Existing ground", ifc_class="IfcGeographicElement",
        predefined_type=predefined, classifications=[], quantities={},
        body="surface",
        geometry={"kind": "mesh", "verts": verts, "tris": tris,
                  "units": "ft", "provenance": {"Source": "fixture"}}))
    return m


def _body(path):
    import ifcopenshell
    f = ifcopenshell.open(str(path))
    (g,) = f.by_type("IfcGeographicElement")
    (rep,) = g.Representation.Representations
    assert rep.RepresentationType == "Tessellation"
    (item,) = rep.Items
    return f, item


def test_a_flat_ground_is_one_polygon_in_the_ifc(tmp_path):
    # the flat 2 x 2 grid, 100 ft up: one IfcIndexedPolygonalFace of the 8
    # rim points, and only those 8 in the point list (the centre gone),
    # each the grid's own point in metres
    from bimforge.author.emit_ifc import emit_ifc
    m = _ground_model(_grid(2, lambda x, y: 100.0))
    emit_ifc(m, str(tmp_path / "g.ifc"))
    _f, fs = _body(tmp_path / "g.ifc")
    assert fs.is_a("IfcPolygonalFaceSet") and fs.Closed is False
    (face,) = fs.Faces
    assert face.is_a("IfcIndexedPolygonalFace")
    assert len(face.CoordIndex) == 8
    k = m.ctx.ft_to_m
    pts = {tuple(c) for c in fs.Coordinates.CoordList}
    assert len(pts) == 8 and (1.0 * k, 1.0 * k, 100.0 * k) not in pts
    assert (2.0 * k, 2.0 * k, 100.0 * k) in pts


def test_a_hole_is_written_as_a_face_with_voids(tmp_path):
    from bimforge.author.emit_ifc import emit_ifc
    m = _ground_model(_grid(3, skip={(1, 1)}))
    emit_ifc(m, str(tmp_path / "g.ifc"))
    _f, fs = _body(tmp_path / "g.ifc")
    (face,) = fs.Faces
    assert face.is_a("IfcIndexedPolygonalFaceWithVoids")
    assert len(face.CoordIndex) == 12
    assert [len(h) for h in face.InnerCoordIndices] == [4]


def test_a_ground_where_nothing_merges_stays_triangles(tmp_path):
    # a saddle: z = x y on the 1 x 1 cell's corners, (1, 1) at 1, the rest
    # 0; the two triangles share no plane, so the IfcTriangulatedFaceSet
    from bimforge.author.emit_ifc import emit_ifc
    m = _ground_model(_cell(0, 0, lambda x, y: x * y))
    emit_ifc(m, str(tmp_path / "g.ifc"))
    _f, fs = _body(tmp_path / "g.ifc")
    assert fs.is_a("IfcTriangulatedFaceSet") and len(fs.CoordIndex) == 2


def test_a_design_grade_merges_too(tmp_path):
    from bimforge.author.emit_ifc import emit_ifc
    m = _ground_model(_grid(2), predefined="USERDEFINED")
    m.elements[0].object_type = "FINISHEDGRADE"
    emit_ifc(m, str(tmp_path / "g.ifc"))
    _f, fs = _body(tmp_path / "g.ifc")
    assert fs.is_a("IfcPolygonalFaceSet") and len(fs.Faces) == 1


# ------------------------------------------------------------ .ifczip


def test_an_ifczip_name_writes_one_deflated_ifc(tmp_path):
    from bimforge.author.emit_ifc import emit_ifc
    m = _ground_model(_grid(2))
    emit_ifc(m, str(tmp_path / "g.ifc"))
    emit_ifc(m, str(tmp_path / "g.ifcZIP"))
    with zipfile.ZipFile(tmp_path / "g.ifcZIP") as z:
        (info,) = z.infolist()
        assert info.filename == "g.ifc"
        assert info.compress_type == zipfile.ZIP_DEFLATED
        assert info.date_time == (1980, 1, 1, 0, 0, 0)
        assert z.read(info) == (tmp_path / "g.ifc").read_bytes()
    # the same bytes again: a build stays byte-identical
    first = (tmp_path / "g.ifcZIP").read_bytes()
    emit_ifc(m, str(tmp_path / "g.ifcZIP"))
    assert (tmp_path / "g.ifcZIP").read_bytes() == first
    # and it reads back
    _f, fs = _body(tmp_path / "g.ifcZIP")
    assert fs.is_a("IfcPolygonalFaceSet")


def test_build_ifczip_names_the_output(tmp_path):
    from bimforge.bim.ifczip import ifczip_name, is_ifczip
    assert ifczip_name("out/model.ifc") == str(
        __import__("pathlib").Path("out/model.ifczip"))
    assert ifczip_name("m.IFCZIP") == "m.IFCZIP"
    assert is_ifczip("a.IfcZip") and not is_ifczip("a.ifc")
