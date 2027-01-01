"""Formwork (form contact) area by face, in the element's own direction (G.8).

An element's faces are named against its run: Length (L) along the run,
Width (W) across it, Height (H) up.

    front, back   the two long sides       L x H each
    start, end    the two ends             W x H each
    soffit        the underside            L x W

Which faces are formed is the estimator's rule and the family's default; how
big each face is comes from the geometry. The estimator's surface count
(FormSurfaces) is the number of formed faces, and on a box it reads as the
estimating sheet does:

    0  none                                   0
    1  soffit                                 L*W
    2  both sides                             2*L*H
    3  both sides and one end                 2*L*H + W*H
    4  both sides and both ends               2*L*H + 2*W*H
    5  sides, ends and soffit                 L*W + 2*L*H + 2*W*H

A face is measured on its true surface: a battered side on the slope, a side
voided by a pipe less the opening. Only a true box with one of the faces
sets above takes a Formula on its FormworkArea; any other shape carries the
measured area and no formula (M.3).

What the measure does not follow yet:

- A battered stem is measured as the true taper (battered_faces), the
  section the B3 family builds (primitives.BatteredSlice): the front
  plumb, the back on its slope, the ends trapezoids, the soffit the base
  width. The areas come from the table's T, batter and h, not read off
  the solid.
- A run on a curve is measured by its station length (b - a), as its
  volume is, not by each side's own length.
- Where a footing's width steps between segments, the exposed part of
  the wider segment's end is not formed (the joints are not formed).
- FormSurfaces is the number of faces formed, not the sheet's code: a
  middle segment choosing 5 forms front, back and soffit, and writes 3.
"""
from __future__ import annotations

import math

FACES = ("front", "back", "start", "end", "soffit")

#: FormSurfaces -> the faces it forms on a box (C = 3 forms the "end" end;
#: a family names the other with an explicit face list).
BY_COUNT = {
    0: (),
    1: ("soffit",),
    2: ("front", "back"),
    3: ("front", "back", "end"),
    4: ("front", "back", "start", "end"),
    5: ("front", "back", "start", "end", "soffit"),
}

#: The box formula of each face, over the element's quantity set names.
_BOX_TERM = {"front": "Length * Height", "back": "Length * Height",
             "start": "Width * Height", "end": "Width * Height",
             "soffit": "Length * Width"}


def faces_for(count: int) -> tuple:
    if count not in BY_COUNT:
        raise ValueError(f"FormSurfaces {count!r} is not one of "
                         f"{sorted(BY_COUNT)}")
    return BY_COUNT[count]


def box_faces(length: float, width: float, height: float) -> dict:
    """Every face's area of an L x W x H box."""
    return {"front": length * height, "back": length * height,
            "start": width * height, "end": width * height,
            "soffit": length * width}


def battered_faces(length: float, top_width: float, height: float,
                   batter: float) -> dict:
    """A stem T at the top thickening by `batter` (horizontal per vertical)
    on one face: the battered face on its slope, the ends trapezoids."""
    slant = height * math.hypot(1.0, batter)
    mean_w = top_width + batter * height / 2.0
    return {"front": length * height, "back": length * slant,
            "start": mean_w * height, "end": mean_w * height,
            "soffit": length * (top_width + batter * height)}


def ring_area(ring) -> float:
    """A closed 2-D ring's area (shoelace), any winding."""
    pts = list(ring)
    s = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        s += x0 * y1 - x1 * y0
    return abs(s) / 2.0


def _formula(faces) -> str:
    terms: dict = {}
    for face in faces:
        terms[_BOX_TERM[face]] = terms.get(_BOX_TERM[face], 0) + 1
    order = ("Length * Width", "Length * Height", "Width * Height")
    return " + ".join(t if terms[t] == 1 else f"{terms[t]} * {t}"
                      for t in order if t in terms) or "0"


def formwork(areas: dict, faces, *, box: bool = False, less: dict | None = None):
    """(quantities, psets, formula) for an element forming `faces` of the
    face `areas` given (box_faces / battered_faces, or the family's own),
    `less` {face: area} taken off a face (an opening, a contact). The
    formula is written only for a box with nothing taken off and a face set
    BY_COUNT names."""
    faces = tuple(faces)
    bad = [f for f in faces if f not in FACES]
    if bad or len(set(faces)) != len(faces):
        raise ValueError(f"formed faces {faces!r}: each one of {FACES}, once")
    less = less or {}
    total = 0.0
    for face in faces:
        a = areas[face] - less.get(face, 0.0)
        if a < -1e-9:
            raise ValueError(f"{face}: {less[face]} sf taken off a "
                             f"{areas[face]} sf face")
        total += max(a, 0.0)
    # C = 3 is both sides and either end
    named = any(set(faces) == set(v) for v in BY_COUNT.values()) or \
        set(faces) == {"front", "back", "start"}
    formula = (_formula(faces)
               if box and named and not any(less.get(f) for f in faces)
               else None)
    psets = {"BIMForge_Formwork": {
        "FormSurfaces": len(faces),
        "FormedFaces": ", ".join(faces) if faces else "none"}}
    return {"form_sf": total}, psets, formula


def run_ends(i: int, n: int, *, start: bool = True, end: bool = True) -> tuple:
    """The end faces a segment i of n along one run forms: only the run's
    own ends; the joints between segments bear on the next segment."""
    out = ()
    if i == 0 and start:
        out += ("start",)
    if i == n - 1 and end:
        out += ("end",)
    return out


def chosen_faces(choice, default=4) -> tuple:
    """A spec's choice (a FormSurfaces count or a face list; None =
    `default`) as faces."""
    if choice is None:
        choice = default
    if isinstance(choice, bool):
        raise ValueError(f"formwork choice {choice!r}: a count or face list")
    if isinstance(choice, int):
        return faces_for(choice)
    return tuple(choice)


def segment_faces(choice, i: int, n: int, default=4) -> tuple:
    """The faces segment i of n along a run forms: the choice's sides and
    soffit, its ends only at the run's own ends (C = 3 forms the far end)."""
    faces = chosen_faces(choice, default)
    body = tuple(f for f in faces if f not in ("start", "end"))
    return body + run_ends(i, n, start="start" in faces, end="end" in faces)
