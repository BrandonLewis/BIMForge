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
    assert built < 5.0 and time.perf_counter() - t0 < 2.0
