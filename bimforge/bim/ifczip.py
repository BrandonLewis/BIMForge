"""Writing an IFC as .ifc or, by its name, as buildingSMART's .ifczip (G.10j).

An .ifczip is a zip archive holding the model as one STEP file. A terrain
writes thousands of coordinate triples that deflate well, so the archive is
a fraction of the file. `write_ifc` writes exactly one member, `<stem>.ifc`
(the archive's own name less its extension), deflated, and nothing else, so
a reader that takes the archive's one .ifc finds it. The member's
timestamp and attributes are fixed, so an unchanged model writes the same
bytes on every machine, as a plain .ifc does. ifcopenshell.open reads either
form, so a build reads back what it wrote whichever it is.
"""
from __future__ import annotations

import os
import tempfile
import zipfile
from pathlib import Path

#: the zip epoch: a member's time is not the build's, so builds stay equal
_STAMP = (1980, 1, 1, 0, 0, 0)


def is_ifczip(path) -> bool:
    """The output name asks for an .ifczip (any case)."""
    return Path(path).suffix.lower() == ".ifczip"


def ifczip_name(path) -> str:
    """`path` with its extension made .ifczip (`est-bim build --ifczip`)."""
    p = Path(path)
    return str(p if is_ifczip(p) else p.with_suffix(".ifczip"))


def write_ifc(f, path) -> None:
    """Write the ifcopenshell file `f` to `path`: the STEP file itself, or,
    for an .ifczip name, an archive of that file as its one deflated
    member, `<stem>.ifc`."""
    path = Path(path)
    if not is_ifczip(path):
        f.write(str(path))
        return
    fd, tmp = tempfile.mkstemp(suffix=".ifc", dir=path.parent)
    os.close(fd)
    try:
        f.write(tmp)
        info = zipfile.ZipInfo(path.stem + ".ifc", date_time=_STAMP)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 0                 # the same bytes on every OS
        info.external_attr = 0
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(info, Path(tmp).read_bytes())
    finally:
        os.unlink(tmp)
