import io
import json
import time

import numpy as np
import pytest

from bimforge.author.corridor.ground import TinGround


def _grid_tin(nx, ny, f=lambda n, e: 100 + 0.02 * n - 0.03 * e, step=10.0):
    pts = [(j * step, i * step, 0.0) for j in range(ny) for i in range(nx)]
    pts = np.array([(n, e, f(n, e)) for n, e, _ in pts])
    faces = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            b = a + 1
            c = a + nx
            d = c + 1
            faces += [(a, b, d), (a, d, c)]
    return pts, np.array(faces)


def test_plane_is_exact_at_random_points():
    pts, faces = _grid_tin(11, 11)
    g = TinGround(pts, faces)
    rng = np.random.default_rng(0)
    n, e = rng.uniform(0, 100, 500), rng.uniform(0, 100, 500)
    assert np.allclose(g.z_many(n, e), 100 + 0.02 * n - 0.03 * e, atol=1e-9)


def test_vertex_and_edge_midpoint_found():
    pts, faces = _grid_tin(3, 3)
    g = TinGround(pts, faces)
    assert g.z(10.0, 10.0) == pytest.approx(pts[4, 2])
    assert g.z(10.0, 5.0) == pytest.approx(100 + 0.2 - 0.15)


def test_hole_and_outside_raise_and_give_nan():
    pts, faces = _grid_tin(3, 3)
    g = TinGround(pts, faces[2:])  # drop the two triangles of the first cell
    with pytest.raises(ValueError, match="no ground at N"):
        g.z(2.0, 5.0)
    with pytest.raises(ValueError, match="no ground at N"):
        g.z(500.0, 500.0)
    assert np.isnan(g.z_many(np.array([2.0, 500.0]), np.array([5.0, 500.0]))).all()


def test_zero_area_faces_dropped():
    pts, faces = _grid_tin(3, 3)
    g = TinGround(pts, np.vstack([faces, [[0, 1, 2]]]))  # collinear
    assert g.face_count == len(faces)


def test_overlap_first_face_wins():
    pts = np.array([[0, 0, 1.0], [0, 10, 1.0], [10, 0, 1.0], [0, 0, 5.0], [0, 10, 5.0], [10, 0, 5.0]])
    g = TinGround(pts, np.array([[0, 1, 2], [3, 4, 5]]))
    assert g.z(2.0, 2.0) == pytest.approx(1.0)


def test_spacing_is_median_edge():
    pts, faces = _grid_tin(5, 5)
    assert TinGround(pts, faces).spacing_ft == pytest.approx(10.0)


def test_from_npz_round_trip_and_axes_check(tmp_path):
    pts, faces = _grid_tin(3, 3)
    p = tmp_path / "s.npz"
    np.savez_compressed(p, points=pts, faces=faces.astype(np.int32), info=json.dumps({"axes": "NEZ"}))
    assert TinGround.from_npz(p).z(5.0, 5.0) == pytest.approx(TinGround(pts, faces).z(5.0, 5.0))
    np.savez_compressed(p, points=pts, faces=faces.astype(np.int32), info=json.dumps({"axes": "ENZ"}))
    with pytest.raises(ValueError, match="axes"):
        TinGround.from_npz(p)


def test_from_npz_accepts_file_object():
    pts, faces = _grid_tin(3, 3)
    buf = io.BytesIO()
    np.savez_compressed(buf, points=pts, faces=faces.astype(np.int32), info=json.dumps({"axes": "NEZ"}))
    buf.seek(0)
    assert TinGround.from_npz(buf).z(5.0, 5.0) == pytest.approx(TinGround(pts, faces).z(5.0, 5.0))


def test_large_tin_performance():
    pts, faces = _grid_tin(359, 359)  # 256,328 faces
    t0 = time.perf_counter()
    g = TinGround(pts, faces)
    built = time.perf_counter() - t0
    rng = np.random.default_rng(1)
    t0 = time.perf_counter()
    g.z_many(rng.uniform(0, 3580, 10_000), rng.uniform(0, 3580, 10_000))
    queried = time.perf_counter() - t0
    assert built < 5.0, f"build took {built:.2f}s"
    assert queried < 2.0, f"10k queries took {queried:.2f}s"


def test_hull_triangles_stay_out_of_the_grid():
    pts, faces = _grid_tin(101, 101, step=3.0)  # 20,000 fine faces over 300 ft
    nf = len(faces)
    far = 6000.0
    hull_pts = np.array([[-far, -far, 50.0], [far, -far, 50.0], [0.0, far, 50.0]])
    allpts = np.vstack([pts, hull_pts])
    h = len(pts)
    hull = np.array([[h, h + 1, h + 2]] * 50)
    t0 = time.perf_counter()
    g = TinGround(allpts, np.vstack([faces, hull]))
    assert time.perf_counter() - t0 < 1.0
    assert g.bin_entries < 10 * nf
    # a point covered only by a hull triangle
    assert g.z(-1000.0, 1000.0) == pytest.approx(50.0)
    # fine faces still answer, and win over the later hull faces
    assert g.z(150.0, 150.0) == pytest.approx(100 + 0.02 * 150 - 0.03 * 150)


def test_lower_index_hull_face_wins_over_grid_face():
    pts, faces = _grid_tin(21, 21, step=3.0)
    h = len(pts)
    allpts = np.vstack([pts, [[-5000.0, -5000.0, 7.0], [5000.0, -5000.0, 7.0], [0.0, 5000.0, 7.0]]])
    hull = np.array([[h, h + 1, h + 2]])
    g = TinGround(allpts, np.vstack([hull, faces]))
    assert g.z(30.0, 30.0) == pytest.approx(7.0)


def test_state_plane_magnitudes_exact():
    n0, e0 = 2_000_123.0, 6_000_456.0
    pts = np.array([[n0, e0, 10.0], [n0 + 3, e0, 13.0], [n0, e0 + 3, 16.0], [n0 + 3, e0 + 3, 19.0]])
    g = TinGround(pts, np.array([[0, 1, 3], [0, 3, 2]]))
    assert g.z(n0 + 3, e0 + 3) == pytest.approx(19.0, abs=1e-9)
    assert g.z(n0 + 1.5, e0 + 1.5) == pytest.approx(14.5, abs=1e-9)  # shared edge midpoint


def test_bad_face_indices_and_shapes_rejected():
    pts, faces = _grid_tin(3, 3)
    with pytest.raises(ValueError, match="face 1"):
        TinGround(pts, np.vstack([faces[:1], [[0, 1, -1]]]))
    with pytest.raises(ValueError, match="face 0"):
        TinGround(pts, np.array([[0, 1, len(pts)]]))
    with pytest.raises(ValueError, match="N x 3"):
        TinGround(pts[:, :2], faces)
    with pytest.raises(ValueError, match="M x 3"):
        TinGround(pts, faces.ravel())


def test_from_npz_malformed(tmp_path):
    pts, faces = _grid_tin(3, 3)
    f32 = faces.astype(np.int32)
    p = tmp_path / "s.npz"
    np.savez(p, points=pts, faces=f32)
    with pytest.raises(ValueError, match="'info'"):
        TinGround.from_npz(p)
    np.savez(p, faces=f32, info=json.dumps({"axes": "NEZ"}))
    with pytest.raises(ValueError, match="'points'"):
        TinGround.from_npz(p)
    np.savez(p, points=pts, info=json.dumps({"axes": "NEZ"}))
    with pytest.raises(ValueError, match="'faces'"):
        TinGround.from_npz(p)
    np.savez(p, points=pts, faces=f32, info=json.dumps([1, 2]))
    with pytest.raises(ValueError, match="JSON object"):
        TinGround.from_npz(p)
    np.savez(p, points=pts, faces=f32, info="not json")
    with pytest.raises(ValueError, match="valid JSON"):
        TinGround.from_npz(p)
