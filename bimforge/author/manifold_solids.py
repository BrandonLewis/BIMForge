"""manifold3d solids for earthwork bodies: one exact solid from an element's
body_solids() dicts (mesh, prism, the shipped `fill` kind, boxes), and the
tidy step that drops boolean slivers.

Used by `backfill.derive_backfill` (#59) and the author gate. These were the
kernel of `author.lifts`, retired with lift slicing (#59, #237): a 4D viewer
sweeps one earthwork solid by volume over its task, and an IfcEarthworksCut,
the void left in the terrain, cannot be part of a sliced whole.

manifold3d is an optional dependency (``pip install 'bimforge[terrain]'``).
"""
from __future__ import annotations


#: Feature size (ft) below which a boolean's output edges are collapsed.
#: Slicing leaves nanometre slivers where planes graze vertices; they weld
#: into false cracks in IFC and break a STEP shell, and no drawn detail is
#: that small.
SIMPLIFY_FT = 1e-5


def _need_manifold():
    try:
        import manifold3d
    except ImportError as exc:                       # pragma: no cover
        raise ImportError("earthwork solids need manifold3d: "
                          "pip install 'bimforge[terrain]'") from exc
    return manifold3d


def _from_mesh(verts, tris):
    import numpy as np
    m3 = _need_manifold()
    # weld coincident corners: a triangle soup has one vertex per corner,
    # and 4.0's merge() no longer joins them all
    weld, keep, remap = {}, [], []
    for p in verts:
        key = tuple(round(float(c), 9) for c in p)
        if key not in weld:
            weld[key] = len(keep)
            keep.append(p)
        remap.append(weld[key])
    tris = [tuple(remap[i] for i in t) for t in tris]
    mesh = m3.Mesh64(vert_properties=np.asarray(keep, dtype=np.float64),
                     tri_verts=np.asarray(tris, dtype=np.uint64))
    mesh.merge()
    try:
        solid = m3.Manifold(mesh)
    except getattr(m3, "ManifoldError", ()) as exc:  # 4.0 raises, 3.x flags
        raise ValueError(f"not a closed manifold mesh ({exc})") from exc
    if solid.status() != m3.Error.NoError:
        raise ValueError(f"not a closed manifold mesh ({solid.status()})")
    return solid


def _prism(ring, holes, z_bot, z_top):
    m3 = _need_manifold()
    contours = ([list(map(tuple, ring))] +
                [list(map(tuple, h)) for h in holes or ()])
    if hasattr(m3, "FillRule"):                      # manifold3d < 4
        cs = m3.CrossSection(contours, m3.FillRule.EvenOdd)
    else:                                            # 4.0 dropped FillRule
        cs = m3.CrossSection.even_odd(contours)
    return cs.extrude(z_top - z_bot).translate((0.0, 0.0, z_bot))


def solid_of(dicts) -> "object":
    """ONE manifold3d solid from body_solids() dicts (units: ft), the
    union of all of them. Raises on a kind that is not earthwork-shaped."""
    from bimforge.author.primitives import taper_prism_triangles
    m3 = _need_manifold()
    parts = []
    for d in dicts:
        if d.get("units", "ft") != "ft":
            raise ValueError("earthwork solid: only feet-unit solids are supported")
        kind = d["kind"]
        if kind == "none":
            continue
        if kind == "mesh":
            parts.append(_from_mesh(d["verts"], d["tris"]))
        elif kind == "prism":
            if d.get("z_top") is not None and d.get("top_z") is None \
                    and d.get("bottom_z") is None:
                parts.append(_prism(d["base"], d.get("holes"), d["z_bot"],
                                    d["z_top"]))
            else:
                top_z = d.get("top_z") or [d["z_top"]] * len(d["base"])
                tris = taper_prism_triangles(d["base"], top_z, d["z_bot"],
                                             d.get("bottom_z"))
                verts, idx = [], []
                for tri in tris:
                    idx.append(tuple(range(len(verts), len(verts) + 3)))
                    verts += [tuple(p) for p in tri]
                parts.append(_from_mesh(verts, idx))
        elif kind == "fill":
            acc = _prism(d["base"], d.get("holes"), d["z_bot"], d["z_top"])
            for c in d.get("cuts") or ():
                acc = acc - _prism(c["base"], c.get("holes"), c["z_bot"],
                                   c["z_top"])
            parts.append(acc)
        elif kind == "box":
            for cx, cy, cz, dx, dy, dz, *_ in d["boxes"]:
                parts.append(m3.Manifold.cube((dx, dy, dz), center=True)
                             .translate((cx, cy, cz)))
        else:
            raise ValueError(f"earthwork solid: a {kind!r} solid is not earthwork")
    if not parts:
        raise ValueError("earthwork solid: no solid to cut")
    return m3.Manifold.batch_boolean(parts, m3.OpType.Add) \
        if len(parts) > 1 else parts[0]


def _tidy(m3, piece, sliver_cf: float):
    """(piece, dropped_cf): each body of `piece` simplified (collapsing the
    slab's nanometre edges) where that holds its volume - on a body with
    many holes simplify can fold real faces away - and bodies under
    `sliver_cf` dropped."""
    bodies = piece.decompose() if sliver_cf > 0 else [piece]
    keep, dropped = [], 0.0
    for b in bodies:
        v = b.volume()
        if sliver_cf > 0 and v < sliver_cf:
            dropped += v
            continue
        tidy = b.simplify(SIMPLIFY_FT)
        keep.append(tidy if abs(tidy.volume() - v) <= 1e-7 * max(v, 1.0)
                    else b)
    if not keep:
        return m3.Manifold(), dropped
    if len(keep) == 1:
        return keep[0], dropped
    return m3.Manifold.batch_boolean(keep, m3.OpType.Add), dropped
