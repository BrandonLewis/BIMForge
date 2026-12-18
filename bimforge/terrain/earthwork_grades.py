"""Excavation and backfill grades, each from its own earthwork's body (#183).

A structure excavation (an IfcEarthworksCut dug for a structure) gets an
EXCAVATIONGRADE, the bottom of its dig; a structure backfill (an
IfcEarthworksFill BACKFILL) gets a BACKFILLGRADE, the top of the fill as
placed. Each is read off the element's own closed body, in the model frame,
so it covers the limits of that work and no more:

* EXCAVATIONGRADE: every triangle of the cut solid whose outward normal does
  not point up. The cut solid is the ground taken away, so those are the
  faces the dig leaves: its bottom, its side slopes and any vertical side.
  The faces that point up are the cut's top, the ground before the dig, and
  are left out. Each triangle is turned over, so the surface faces into the
  open dig, up from the bottom and inward from the sides.
* BACKFILLGRADE: every triangle of the fill solid whose outward normal points
  up and that nothing else of the fill lies above: the top of the fill, open
  to the sky. An up-facing face under the fill (the fill bedded under a
  pipe, say) is inside the work, not its top, and is left out; so are the
  fill's sides and its bottom. Where a stem rises through the fill the top
  has its hole.

A triangle's vertices are the body's own, unmoved; a vertex no kept triangle
uses is not written. A grade has no pay code and no quantities. Its
BIMForge_Terrain record carries `DerivedFrom`, the source element's
GlobalId, with its `DerivedFromName` and `DerivedFromClass`, so a later step
can link the grade to the task that makes it (G.10h).

The ground a dig takes away can be asked for too (role "material"): an
EXCAVATEDMATERIAL, a closed solid of the cut's own body, an
IfcGeographicElement USERDEFINED in the IfcSite like the ground it is. It
stands until its dig starts, so a 4D view sees the pit open as it is dug:
viewers draw the ground with the cut's void from the first day, and no
viewer animates a void, but every one shows and hides a solid (G.10h).

Each structure backfill is also tied to the excavation it fills
(`link_fills`): `derive_backfill` names its pit, and any other is matched by
location, the cut that holds most of its volume. The schedule reads that
link to take the excavation grade away when the backfill is placed.

Grades are asked for, never added by themselves: `add_earthwork_grades`
from a script, or `surfaces: [{source: earthwork}]` in a spec. A model
built without either has the elements it had before.
"""
from __future__ import annotations

#: IfcEarthworksCut predefined types that are a structure's excavation (and
#: an unset one). CUT is the roadway's cut (the corridor's finish grade is
#: G.10b's), and PAVEMENTMILLING, TOPSOILREMOVAL and DREDGING are not a dig
#: for a structure.
STRUCTURE_CUTS = frozenset((None, "", "NOTDEFINED", "USERDEFINED",
                            "EXCAVATION", "BASE_EXCAVATION",
                            "OVEREXCAVATION", "STEPEXCAVATION", "TRENCH"))
#: IfcEarthworksFill predefined types that are a structure's backfill (and an
#: unset one). EMBANKMENT and the rest are the roadway's.
STRUCTURE_FILLS = frozenset((None, "", "NOTDEFINED", "BACKFILL"))

#: a fill is in a cut when more than this share of its volume lies in it
IN_CUT = 0.5

#: a triangle points up when its unit normal's z exceeds this
UP = 1e-9
#: how far above a face (ft) the fill must lie to cover it
COVER_FT = 1e-6


def structure_earthwork(model) -> list:
    """(element, role) for each structure excavation ("excavation") and
    structure backfill ("backfill") in the model, in model order."""
    out = []
    for el in model.elements:
        t = (el.predefined_type or "").upper() or None
        if el.ifc_class == "IfcEarthworksCut" and t in STRUCTURE_CUTS:
            out.append((el, "excavation"))
        elif el.ifc_class == "IfcEarthworksFill" and t in STRUCTURE_FILLS:
            out.append((el, "backfill"))
    return out


def body_mesh(el) -> tuple:
    """(verts, tris) of the element's closed body in the model frame (ft),
    as one manifold3d solid (manifold3d is the optional terrain extra)."""
    from bimforge.author.backfill import _solid
    try:
        solid, _ = _solid(el)
    except ValueError as exc:
        raise ValueError(f"grade: {el.name!r}: {exc}") from exc
    mesh = solid.to_mesh()
    verts = [tuple(float(c) for c in p[:3]) for p in mesh.vert_properties]
    tris = [tuple(int(i) for i in t) for t in mesh.tri_verts]
    return verts, tris


def _normals(v, t):
    import numpy as np
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    n = np.cross(b - a, c - a)
    length = np.linalg.norm(n, axis=1)
    return n, length


def _covered(v, t, cand, chunk: int = 256):
    """For each candidate triangle, whether another triangle of the mesh lies
    above its centroid (a vertical ray up from it hits one)."""
    import numpy as np
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    v1, v2 = b[:, :2] - a[:, :2], c[:, :2] - a[:, :2]
    det = v1[:, 0] * v2[:, 1] - v2[:, 0] * v1[:, 1]
    ok = np.abs(det) > 1e-12                 # a vertical facet covers nothing
    a, b, c, v1, v2, det = a[ok], b[ok], c[ok], v1[ok], v2[ok], det[ok]
    cen = (v[t[cand, 0]] + v[t[cand, 1]] + v[t[cand, 2]]) / 3.0
    out = np.zeros(len(cand), dtype=bool)
    for s in range(0, len(cand), chunk):
        p = cen[s:s + chunk]
        dx = p[:, None, 0] - a[None, :, 0]
        dy = p[:, None, 1] - a[None, :, 1]
        u = (dx * v2[None, :, 1] - v2[None, :, 0] * dy) / det[None, :]
        w = (v1[None, :, 0] * dy - dx * v1[None, :, 1]) / det[None, :]
        inside = (u >= -1e-9) & (w >= -1e-9) & (1.0 - u - w >= -1e-9)
        z = a[None, :, 2] + u * (b - a)[None, :, 2] + w * (c - a)[None, :, 2]
        out[s:s + chunk] = (inside & (z > p[:, None, 2] + COVER_FT)).any(axis=1)
    return out


def grade_faces(verts, tris, role: str) -> tuple:
    """(verts, tris) of the grade `role` ("excavation" or "backfill") of a
    closed body: see the module docstring. Vertices are the body's own, in
    its order, less the ones no kept triangle uses."""
    import numpy as np
    v = np.asarray(verts, dtype=np.float64)
    t = np.asarray(tris, dtype=np.int64).reshape(-1, 3)
    n, length = _normals(v, t)
    nz = np.divide(n[:, 2], length, out=np.zeros(len(t)), where=length > 0)
    live = length > 0
    if role == "excavation":
        keep = np.nonzero(live & (nz <= UP))[0]
        out = t[keep][:, ::-1]                # turned to face into the dig
    elif role == "backfill":
        up = np.nonzero(live & (nz > UP))[0]
        keep = up[~_covered(v, t, up)] if len(up) else up
        out = t[keep]
    else:
        raise ValueError(f"grade: role {role!r} is not excavation or backfill")
    used = np.unique(out.ravel())
    index = np.full(len(v), -1, dtype=np.int64)
    index[used] = np.arange(len(used))
    return ([tuple(float(c) for c in v[i]) for i in used],
            [tuple(int(i) for i in tri) for tri in index[out]])


def grade_name(el, role: str) -> str:
    return f"{el.name} grade"


def add_earthwork_grade(model, el, role: str, *, name: str | None = None,
                        faces: str = "triangles"):
    """Add the EXCAVATIONGRADE (role "excavation") or BACKFILLGRADE
    ("backfill") of earthwork element `el`, derived from its own body.
    Raises ValueError when the body has no such faces."""
    from bimforge.author.model import ElementRef
    from bimforge.terrain.attach import SURFACE_ROLES, add_surface
    verts, tris = grade_faces(*body_mesh(el), role)
    if not tris:
        raise ValueError(f"grade: {el.name!r} has no faces for its "
                         f"{SURFACE_ROLES[role]}")
    what = ("the faces of the cut that do not face up: the dig's bottom "
            "and sides" if role == "excavation" else
            "the faces of the fill that face up with no fill above: the top "
            "of the fill as placed")
    prov = {"Source": "derived from the earthwork's own body",
            "SurfaceRole": SURFACE_ROLES[role],
            "DerivedFrom": ElementRef(el.guid_key),     # its GlobalId
            "DerivedFromName": el.name,
            "DerivedFromClass": el.ifc_class,
            "DerivedFaces": what,
            "FaceCount": len(tris),
            "Limit": "the limits of the earthwork"}
    if el.predefined_type:
        prov["DerivedFromType"] = el.predefined_type
    return add_surface(model, name or grade_name(el, role), role, verts, tris,
                       prov, faces=faces)


def material_name(el) -> str:
    return f"{el.name} material"


def add_excavated_material(model, el, *, name: str | None = None):
    """Add the EXCAVATEDMATERIAL of structure excavation `el`: the ground its
    dig takes away, a closed solid of the cut's own body, unmoved."""
    from bimforge.author.model import Element, ElementRef
    from bimforge.terrain.attach import EXCAVATED_MATERIAL
    verts, tris = body_mesh(el)
    prov = {"Source": "derived from the earthwork's own body",
            "DerivedFrom": ElementRef(el.guid_key),     # its GlobalId
            "DerivedFromName": el.name,
            "DerivedFromClass": el.ifc_class,
            "DerivedFaces": "the cut's closed body: the ground the dig "
                            "takes away",
            "FaceCount": len(tris)}
    if el.predefined_type:
        prov["DerivedFromType"] = el.predefined_type
    return model.add(Element(
        name or material_name(el), ifc_class="IfcGeographicElement",
        predefined_type="USERDEFINED", object_type=EXCAVATED_MATERIAL,
        classifications=[], quantities={},
        geometry={"kind": "mesh", "units": "ft", "verts": verts,
                  "tris": tris, "provenance": prov}))


def link_fills(model) -> list:
    """Tie each structure backfill to the excavation it fills
    (`Element.fills`), and return the (fill, cut) names tied here.

    A backfill that already names its cut (`derive_backfill` does) keeps
    it. Any other is placed where it lies: in the structure excavation that
    holds more than IN_CUT of its volume. One in no excavation (fill on
    ground that was never dug) is left untied.
    """
    from bimforge.author.backfill import _solid
    work = structure_earthwork(model)
    cuts = [(el, _solid(el)[0]) for el, role in work if role == "excavation"]
    tied = []
    for el, role in work:
        if role != "backfill" or el.fills is not None or not cuts:
            continue
        fill, _ = _solid(el)
        volume = fill.volume()
        if volume <= 0.0:
            continue
        share, cut = 0.0, None
        for c, solid in cuts:
            if _boxes_meet(fill, solid):
                s = (fill ^ solid).volume() / volume
                if s > share:
                    share, cut = s, c
        if share > IN_CUT:
            el.fills = cut.name
            tied.append((el.name, cut.name))
    return tied


def _boxes_meet(a, b) -> bool:
    a, b = a.bounding_box(), b.bounding_box()
    return all(a[i] <= b[i + 3] and b[i] <= a[i + 3] for i in range(3))


def add_earthwork_grades(model, roles=("excavation", "backfill"), *,
                         faces: str = "triangles") -> list:
    """Add a grade for every structure excavation and backfill whose role is
    in `roles`, in model order, named "<element> grade", and with role
    "material" the ground each excavation takes away, "<element> material".
    Each backfill is first tied to the excavation it fills (`link_fills`).
    Returns the elements added."""
    link_fills(model)
    out = []
    for el, role in structure_earthwork(model):
        if role in roles:
            out.append(add_earthwork_grade(model, el, role, faces=faces))
        if role == "excavation" and "material" in roles:
            out.append(add_excavated_material(model, el))
    return out
