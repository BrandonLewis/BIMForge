"""The spec's `surfaces:` block: a model's design grades (G.10, #183).

`terrain:` stays the one existing ground; design surfaces have a block of
their own, a list of entries, each one source:

    surfaces:
      - source: landxml          # a labelled LandXML 1.2 <Surface> TIN
        path: design.xml         # relative to the spec's directory
        surface: FG              # its name; needed when the file has several
        role: finished           # finished (default) | excavation |
                                 # backfill | subgrade
        name: Finished grade     # the element's name (default: the surface's)
      - source: earthwork        # an EXCAVATIONGRADE per structure excavation
        roles: [excavation, backfill]   # and a BACKFILLGRADE per backfill;
                                 # add `material` for the ground each dig
                                 # takes away (EXCAVATEDMATERIAL, G.10h)

Every entry may also give `faces: triangles | merged` (G.10j). An entry
adds its surfaces after the model and its `terrain:` are built; a
`source: earthwork` entry that finds no structure excavation or backfill
fails, as does a LandXML surface that is not in its file.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

#: the sources an entry may name
SOURCES = ("landxml", "earthwork")
#: the keys each source takes
KEYS = {"landxml": ("source", "path", "surface", "role", "name", "faces"),
        "earthwork": ("source", "roles", "faces")}
#: the roles a source: earthwork entry may ask for
EARTHWORK_ROLES = ("excavation", "backfill", "material")
#: the roles it asks for when it names none
DEFAULT_EARTHWORK_ROLES = ("excavation", "backfill")


@dataclass
class SurfaceSpec:
    """One parsed `surfaces:` entry."""

    source: str
    path: str | None = None
    surface: str | None = None
    role: str = "finished"
    name: str | None = None
    roles: tuple = field(default=DEFAULT_EARTHWORK_ROLES)
    faces: str = "triangles"


def _entry(e, base_dir, where) -> SurfaceSpec:
    from bimforge.terrain.attach import SURFACE_FACES, SURFACE_ROLES
    if not isinstance(e, dict):
        raise ValueError(f"{where}: must be a mapping with a `source`")
    source = str(e.get("source", "")).lower()
    if source not in SOURCES:
        raise ValueError(f"{where}: source {e.get('source')!r} is not one "
                         f"of {list(SOURCES)}")
    unknown = sorted(set(e) - set(KEYS[source]))
    if unknown:
        raise ValueError(f"{where}: unknown keys {unknown}; source {source} "
                         f"takes {', '.join(KEYS[source])}")
    faces = str(e.get("faces", "triangles")).lower()
    if faces not in SURFACE_FACES:
        raise ValueError(f"{where}: faces {e['faces']!r} is not one of "
                         f"{list(SURFACE_FACES)}")
    if source == "earthwork":
        roles = e.get("roles", list(DEFAULT_EARTHWORK_ROLES))
        if isinstance(roles, str):
            roles = [roles]
        if (not isinstance(roles, (list, tuple)) or not roles
                or any(r not in EARTHWORK_ROLES for r in roles)):
            raise ValueError(f"{where}: roles {roles!r} must be some of "
                             f"{list(EARTHWORK_ROLES)}")
        return SurfaceSpec(source, roles=tuple(roles), faces=faces)
    if not e.get("path"):
        raise ValueError(f"{where}: source landxml needs `path`, the "
                         f"LandXML file")
    role = str(e.get("role", "finished")).lower()
    if role not in SURFACE_ROLES:
        raise ValueError(f"{where}: role {e['role']!r} is not one of "
                         f"{sorted(SURFACE_ROLES)}")
    path = Path(str(e["path"]))
    if base_dir is not None and not path.is_absolute():
        path = Path(base_dir) / path
    surface = e.get("surface")
    return SurfaceSpec(source, path=str(path),
                       surface=None if surface is None else str(surface),
                       role=role, name=e.get("name"), faces=faces)


def parse(block, base_dir, where: str = "surfaces") -> list:
    """The `surfaces:` list as SurfaceSpecs; a relative `path` resolves
    against `base_dir` (the spec's directory) unless that is None. An empty
    list asks for nothing."""
    if not isinstance(block, list):
        raise ValueError(f"{where}: must be a list of entries, each with a "
                         f"`source` ({' or '.join(SOURCES)})")
    return [_entry(e, base_dir, f"{where}[{i}]") for i, e in enumerate(block)]


def add_spec_surfaces(model, ctx, entries, *, log=print) -> list:
    """Add each entry's surfaces to `model`, in order. Returns them."""
    from bimforge.terrain.earthwork_grades import add_earthwork_grades
    from bimforge.terrain.landxml import add_landxml_surface
    out = []
    for i, s in enumerate(entries):
        if s.source == "landxml":
            el = add_landxml_surface(model, ctx, s.path, surface=s.surface,
                                     role=s.role, name=s.name, faces=s.faces,
                                     log=log)
            p = el.geometry["provenance"]
            log(f"surfaces[{i}]: {el.name!r} {el.object_type} from "
                f"{p['Source']}: {p['PointCount']} points, "
                f"{p['FaceCount']} faces ({p['InvisibleFacesDropped']} "
                f"invisible left out)")
            out.append(el)
            continue
        got = add_earthwork_grades(model, s.roles, faces=s.faces)
        if not got:
            raise ValueError(
                f"surfaces[{i}]: source earthwork found no structure "
                f"{' or '.join(s.roles)} in the model")
        for el in got:
            log(f"surfaces[{i}]: {el.name!r} {el.object_type} from "
                f"{el.geometry['provenance']['DerivedFromName']!r}")
        out += got
    return out
