"""Test helpers for C.13: build a shipped example with its spec text edited."""
from __future__ import annotations

import contextlib
import io
import re
from importlib.resources import files
from pathlib import Path

EXAMPLES = files("bimforge.author") / "examples"


def without_facility(text: str) -> str:
    """A spec's text with its `project.facility` line and its top-level
    `spatial_parts:` block removed: what a user's own spec looks like."""
    text = re.sub(r"(?m)^  facility: .*\n", "", text)
    return re.sub(r"(?ms)^spatial_parts:\n.*?(?=^[A-Za-z_#]|\Z)", "", text)


def as_building(text: str) -> str:
    """A spec's text with `project.facility: building`."""
    return re.sub(r"(?m)^  facility: .*$", "  facility: building", text)


def on_ifc4(text: str) -> str:
    """A spec's text with `project.schema: IFC4`."""
    return re.sub(r"(?m)^project:\n", "project:\n  schema: IFC4\n", text)


def build_example(tmp: Path, example: str, edit=None, *, family_paths=(),
                  family: str | None = None) -> tuple[Path, str]:
    """Build a shipped example in `tmp`, its spec text passed through `edit`
    (and its `family:` renamed to `family`). Returns (its IFC, the build's
    stderr); fails the test unless the build exits 0."""
    import yaml
    from bimforge.author.families.registry import build_from_spec
    tmp.mkdir(parents=True, exist_ok=True)
    for entry in EXAMPLES.iterdir():
        if entry.name.endswith(".yaml"):
            (tmp / entry.name).write_text(entry.read_text("utf-8"), "utf-8")
    path = tmp / f"{example}.spec.yaml"
    text = path.read_text("utf-8")
    if edit is not None:
        text = edit(text)
    if family is not None:
        text = re.sub(r"(?m)^family: .*$", f"family: {family}", text)
    path.write_text(text, "utf-8")
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        rc = build_from_spec(str(path), family_paths=family_paths)
    assert rc == 0, err.getvalue()
    ifc = yaml.safe_load(text)["outputs"]["ifc"]
    return tmp / ifc, err.getvalue()
