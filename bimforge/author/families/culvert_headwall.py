"""culvert-headwall -- Caltrans D90 pipe-culvert headwall (inlet) / endwall
(outlet) with a circular/elliptical pipe opening and flared wingwalls (Types
A/B/C), assembled on ONE continuous B3 toe/heel footing (R25).

The headwall panel and both wingwalls stand on a single FootingRun that runs
under all three along a 3-segment plan line-of-layout (LOL):

    [left_free, (0, 0), (L, 0), right_free]

+X is along the headwall; +Y is the channel (footing toe C); -Y is the
retained earth (footing heel B). The wingwalls flare toward +Y; their free-end
plan vertices come from each side's catalog `angle_deg`/`length_ft`:

    right wing free end: (L + cos(a)*wl,  sin(a)*wl)
    left  wing free end: (   - cos(a)*wl,  sin(a)*wl)     a = radians(angle_deg)

Each wingwall stem is a battered wall lofted along its leg of the LOL, its
top daylighting from `wall.H` at the headwall corner to catalog `h_far` at the
free end. The top-of-footing (= wall base) descends by its OWN grade via a per-
wingwall `base_drop_ft` (total drop from the headwall corner at z=0 to the free
end), in `footing` mode "flat" (default; treat drop as 0), "swept" (linear
descent) or "stepped" (level runs snapped to the B3-5 step rise). The footing
is poured first and keeps its body; each stem section stands on one of the
footing's (`FootingRun.stations`: the same vertical plane, the same top-of-
footing z), and where the footing's top is twisted between two sections (the
corner's mitre against a section square to the leg, at another height) the
stem is cut on the footing's crease too (`FootingRun.crease`), so its base
lies on the footing's top at every point: one face, no overlap, no gap. The
mitred footing and battered stems are irregular prisms -- they carry length +
volume only (no L x W x H, per the box-culvert precedent).

The wall is the B3 Type 1 section of the structure's loading case (D90's
table of design loading cases: Types A and B B3-1A/1B/1C, Type C B3-1B/1C
only, its Note 3), design H at most 21'-0" (Section B-B). Design H runs from
the top of footing to finished grade; the parapet stands `parapet_ft` above
it, 1'-0" Min, so the panel and the wings' corner tops are H + parapet. A
barrier replaces the parapet (Optional Section C-C), its construction joint
at FG, so under it those tops are H.

The Type A and B elevation holds the pipe: "Dia = 5'-0" Min, 15'-0" Max",
and "1'-0" Min, 4'-0" Max" from FG down to the pipe (under a barrier, C-C's
"2'-0" Min, 5'-0" Max" from its joint at FG), the dimension ending on its
outside surface. `pipe.dia_ft` is that Dia, the pipe's inside diameter,
and `pipe.wall_t_ft` (optional, 0 when not given, never assumed per pipe
type) its wall: the panel's opening and the distribution bars over it take
the outside diameter, dia_ft + 2 wall_t_ft, and the cover is design H less
the outside crown, `center_z_ft + dia_ft / 2 + wall_t_ft`. The flow line
stays the inside invert, `center_z_ft - dia_ft / 2`.

A Type C wall (`wall_type: C`; read 2026-12-06 off the TYPE C WALL detail
and Section F-F) is D90's wall for a pipe "Dia=60" OR GREATER": a straight
wall, no wingwalls drawn, its Design "H" = 0.6 Dia + 6" from the top of
footing to its flat top, which stands 0.6 Dia over the pipe's inside
invert. So the invert sits 6" over the top of footing (the default
center_z_ft) and the pipe's crown passes above the wall: the panel is
notched round the pipe (`headwall_stem(notched=True)`), not voided. Its B3
table is B3-1B or B3-1C only (Note 3: Cases 2 and 3), it carries no
parapet (the wall's top is Design H) and no barrier, and the Type A and B
elevation's Dia max and cover do not apply. `design_h_ft` is still given
(the B3 row is looked up from it) and must equal 0.6 Dia + 6". Section
F-F's cutoff wall, "if required and as directed by the Engineer", is
built when `cutoff_wall: true`: 1'-0" wide, its creek face on the
footing's toe edge, down to 4'-0" below the top of footing, with its
#4 U @ 12 and six additional #4s, each bar placed as F-F draws it and held
to cover (culvert_headwall_rebar.cutoff_bars), the U's legs up through the
footing to just under its top. The panel's DesignHeight dimension carries
the derived design H.
F-F's 6" is the spacing of the hook bolts' line from the #6 bars' (RC pipe
only, Tot 2: the schedule's pipe_dist), and the outline over Design H the
pipe's, not the wall's.

The Type 836 barrier is not
Type C's: D90 Note 2 makes it an option on a Type B wall in Case 1,
"installed on top of the headwall and wingwall". A structure asks for it with
`barrier: true`; it is the REAL swept Type 836 section (Caltrans Standard
Plans sheet 440 / B11-80), ONE rail lofted across the headwall and every
wing, its base riding the sloping wingwall tops, fed by a `BarrierSection`
built from the catalog's `d90.barrier` row (explicit profile or parametric
dims), or a wing's own `d90.wingwalls.B.barrier`. 2025 Standard Plans B11-80
(Section A-A) and D90 (Optional Section C-C) draw its construction joint at
finished grade, at the top of the haunch: the rail is the Type 836 section
above the joint, on the walls' own sections, and the haunch (the 1'-0" drop
and its 1:1 soffit) is a thickened top on the panel and wings, poured with
them. The rail's length is measured along its top (2025 Standard
Specifications 83-3.04).

Typed (X.6) by the family dictionary's classes, D90 their Reference. The
A and B of Types A and B are the wingwalls' (D90's elevation draws one
headwall with a Type A wing on one side and a Type B wing on the other):
the panel and footing, Section B-B's Retaining Wall Type 1, are the same
under either, so they are one class, Type A/B, with wings of either type
or none; `wall_type: C` makes them Type C's, with its cutoff wall. Each
wingwall is a D90 wingwall of its own type (not D84's box-culvert
wingwalls). The rail stands on the wall and wings with the wall's haunch
below its joint, B11-80's Type 836A (the wall-mounted Type 836), B11-80
its Reference. The walls, footing and cutoff carry
the B3 section's dimensions their class declares (M.2: design H, loading
case, slope rise, stem thickness and batter, toe and heel) and say which
table values and row they read, so the build gives each a route (M.8).
"""
from __future__ import annotations

import math
from collections import defaultdict

from bimforge.author import family_dictionary as fd
from bimforge.author.alignment import WallSection
from bimforge.author.barrier_rebar import barrier_bars
from bimforge.author.culvert_headwall_rebar import cutoff_bars, headwall_bars
from bimforge.author.culvert_headwall_section import _skew_widen, headwall_stem
from bimforge.author.opening_cut import Opening
from bimforge.author.culvert_headwall_wingwall import (
    Seat, barrier_rail, rail_haunch, wing_stem)
from bimforge.author.families.standard_plan import (
    _FOOTING_PARTS, _STEM_PARTS, _dimensions, _table_reads)
from bimforge.author.footing_run import FootingRun, RISER_FT, step_rise_ft
from bimforge.author.model import Element, StructureModel
from bimforge.author.primitives import (Prism, bar_role, mitre_offset,
                                       outward_normals, profile_at)
from bimforge.author.spatial import ROADSIDE_PARTS, facility_default
from bimforge.author.sweep import to_model_elev
from bimforge.author.type_836_section import type_836_section

REQUIRED = ("tables", "structures")

#: Section B-B: Design "H" = 21'-0" Max, Retaining Wall Type 1
MAX_DESIGN_H_FT = 21.0
#: Section B-B and the loading-case detail: the parapet 1'-0" Min above FG
MIN_PARAPET_FT = 1.0
#: the Type A and B elevation: "Dia = 5'-0" Min, 15'-0" Max"
PIPE_DIA_FT = (5.0, 15.0)
#: the same elevation, FG to the pipe: "1'-0" Min, 4'-0" Max"
PIPE_COVER_FT = (1.0, 4.0)
#: Optional Section C-C (Barrier parapet), the construction joint at FG to
#: the pipe: "2'-0" Min, 5'-0" Max"
PIPE_COVER_BARRIER_FT = (2.0, 5.0)
#: the TYPE C WALL detail: "Dia=60" OR GREATER"
TYPE_C_DIA_MIN_FT = 5.0
#: Section F-F: Design "H" = 0.6 Dia + 6" (H_PER_DIA x Dia + H_PLUS_FT)
TYPE_C_H_PER_DIA, TYPE_C_H_PLUS_FT = 0.6, 0.5
#: Section F-F's cutoff wall: 1'-0" wide, 4'-0" below the top of footing
CUTOFF_W_FT, CUTOFF_DEPTH_FT = 1.0, 4.0

#: the wall's dictionary class, Types A and B's one wall ("AB") or Type C's:
#: the footing's is the wall's plus "-footing", Type C's cutoff wall the
#: wall's plus "-cutoff"
WALL_CLASS = {"AB": "culvert-headwall-d90-type-ab",
              "C": "culvert-headwall-d90-type-c"}
#: a Type A or B wingwall -> its dictionary class
WING_CLASS = {t: f"culvert-headwall-d90-wingwall-type-{t.lower()}"
              for t in "AB"}
#: the barrier on the wall and wings: B11-80's Type 836A, the Type 836 on a
#: retaining wall or wingwall, its haunch the wall's (2025 Standard Plans
#: B11-80)
BARRIER_CLASS = "concrete-barrier-836a"


def _typed(cls, wall=None, h=None, parts=()) -> dict:
    """The Element fields that type an element as dictionary class `cls`,
    written late so no GlobalId moves (Element.typed_late); {} for None.
    With the B3 section `wall` it was built from: the dimensions the class
    declares (M.2; `h` the stem's height, top of footing to top of wall,
    an optional one the section has none of left off) and the table values
    and row it read (M.8: `parts` of the section)."""
    if cls is None:
        # untyped (a wingwall type the catalog adds beyond D90's A and B):
        # no dimensions and no route either, both of which need a class
        return {}
    out = dict(type_name=fd.type_name(cls), psets=fd.reference_psets(cls),
               family_class=cls, typed_late=True)
    if wall is not None:
        out.update(
            dimensions={k: v for k, v in _dimensions(cls, wall, h).items()
                        if v is not None},
            table_reads=_table_reads(cls, wall, parts),
            table_rows=dict(wall.rows))
    return out


def _loading_case(s) -> int:
    """The structure's loading case, which the spec must name, as the
    standard-plan family's walls do: Case 1 is not assumed."""
    if s.get("loading_case") is None:
        raise ValueError(
            f"{s['name']}: loading_case missing -- 1 (level ground), 2 (2:1 "
            f"backslope) or 3 (1-1/2:1 backslope); Case 1 is not assumed")
    return WallSection.loading_case(s["loading_case"])


def _parapet(s) -> float:
    """The parapet above design H, ft: 1'-0" unless the spec says more."""
    p = s.get("parapet_ft", MIN_PARAPET_FT)
    if isinstance(p, bool) or not isinstance(p, (int, float)) \
            or not p >= MIN_PARAPET_FT:
        raise ValueError(f"{s['name']}: parapet_ft must be at least "
                         f"{MIN_PARAPET_FT:g} ft (D90 Section B-B: 1'-0\" "
                         f"Min above FG), not {p!r}")
    return float(p)


def _check_base(name, wall, top_h) -> None:
    """The battered back face leaves the top `wall.batter` per ft of height,
    so the base of a wall `top_h` tall stands that far behind the LOL, which
    the heel must still reach (it ends `wall.B` behind the LOL). B3 sizes the
    heel for design H, and D90 gives the parapet a minimum and no maximum, so
    a parapet tall enough to stand the base off the heel is refused rather
    than built hanging past the footing."""
    back = wall.batter * top_h
    if back > wall.B + 1e-9:
        raise ValueError(
            f"{name}: a {top_h:g} ft wall (design H {wall.H:g} + parapet "
            f"{top_h - wall.H:g}) batters its base {back:.3f} ft behind the "
            f"top, past the B3 heel's {wall.B:g} ft; the parapet can be at "
            f"most {wall.B / wall.batter - wall.H:.3f} ft")


def _wall_t(name, pipe) -> float:
    """The pipe's wall thickness, ft: 0 unless the spec gives it."""
    t = pipe.get("wall_t_ft", 0.0)
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not t >= 0:
        raise ValueError(f"{name}: pipe wall_t_ft must be a thickness of 0 "
                         f"or more, ft, not {t!r}")
    return float(t)


def _opening(name, pipe) -> dict:
    """The pipe as the panel cuts it: the outside diameter about the same
    center, its center_z_ft made explicit (the default reads the inside
    radius, which the outside diameter would change)."""
    dia = float(pipe["dia_ft"])
    return {**pipe, "dia_ft": dia + 2.0 * _wall_t(name, pipe),
            "center_z_ft": float(pipe.get("center_z_ft", dia / 2.0 + 0.5))}


def _wall_type(s):
    """"C" for D90's Type C wall; None for Types A and B, which their wings
    name."""
    t = s.get("wall_type")
    if t is not None and t != "C":
        raise ValueError(f"{s['name']}: wall_type is C (D90's Type C wall), "
                         f"or absent for Types A and B, not {t!r}")
    return t


def _check_type_c(name, s, case) -> None:
    """The TYPE C WALL detail and Section F-F: a pipe 60 in or larger, its
    inside invert 6" over the top of footing, design H 0.6 Dia + 6", B3-1B
    or B3-1C (Note 3), no wingwalls, parapet or barrier."""
    if case == 1:
        raise ValueError(f"{name}: a Type C wall is B3-1B or B3-1C (D90 Note "
                         f"3): loading case 2 or 3, not 1")
    for key, what in (("wingwalls", "wingwalls"),
                      ("parapet_ft", "parapet (its top is Design H)"),
                      ("barrier", "barrier")):
        if s.get(key):
            raise ValueError(f"{name}: D90's Type C wall carries no {what}")
    pipe = s["pipe"]
    dia = float(pipe["dia_ft"])
    if not dia >= TYPE_C_DIA_MIN_FT:
        raise ValueError(f"{name}: pipe dia {dia:g} ft is under D90's Type C "
                         f"wall, \"Dia=60\" OR GREATER\"")
    cz = float(pipe.get("center_z_ft", dia / 2.0 + TYPE_C_H_PLUS_FT))
    if abs(cz - (dia / 2.0 + TYPE_C_H_PLUS_FT)) > 1e-9:
        raise ValueError(
            f"{name}: a Type C wall's pipe has its inside invert 6\" over the "
            f"top of footing (design H 0.6 Dia + 6\" to a top 0.6 Dia over "
            f"the invert), so center_z_ft is {dia / 2.0 + 0.5:g}, not {cz:g}")
    if _wall_t(name, pipe) >= TYPE_C_H_PLUS_FT - 1e-9:
        raise ValueError(
            f"{name}: a {_wall_t(name, pipe):g} ft pipe wall stands the "
            f"pipe's outside on or below the top of footing (the inside "
            f"invert is 6\" over it): the notch would close on the panel's "
            f"bottom edge, so the wall must be under 6\"")
    H = float(s["design_h_ft"])
    want = TYPE_C_H_PER_DIA * dia + TYPE_C_H_PLUS_FT
    if abs(H - want) > 1e-9:
        raise ValueError(
            f"{name}: a Type C wall's design H is 0.6 Dia + 6\" (Section "
            f"F-F), {want:g} ft for a {dia:g} ft pipe, not {H:g}")
    if H > MAX_DESIGN_H_FT:
        raise ValueError(f"{name}: design H {H:g} ft is past D90's "
                         f"{MAX_DESIGN_H_FT:g} ft (Section B-B)")


def _check_d90(name, s, case, wing_types) -> None:
    """D90's rules on the wall type, design H, pipe and barrier. Types A and B
    take every B3 case (D90's table of design loading cases: B3-1A/1B/1C),
    so the case needs no check of its own here."""
    if "C" in wing_types:
        raise ValueError(f"{name}: D90's Type C wall has no wingwalls: ask "
                         f"for it with wall_type: C")
    if s.get("cutoff_wall"):
        raise ValueError(f"{name}: the cutoff wall is Section F-F's, the Type "
                         f"C wall's (wall_type: C)")
    H = float(s["design_h_ft"])
    if H > MAX_DESIGN_H_FT:
        raise ValueError(f"{name}: design H {H:g} ft is past D90's "
                         f"{MAX_DESIGN_H_FT:g} ft (Section B-B)")
    pipe = s["pipe"]
    dia = float(pipe["dia_ft"])
    lo, hi = PIPE_DIA_FT
    if not lo <= dia <= hi:
        raise ValueError(
            f"{name}: pipe dia {dia:g} ft is outside D90's Type A and B "
            f"elevation, \"Dia = 5'-0\" Min, 15'-0\" Max\"")
    opening = _opening(name, pipe)
    crown = opening["center_z_ft"] + opening["dia_ft"] / 2.0
    cover = H - crown
    if s.get("barrier"):
        # Optional Section C-C: the barrier replaces the parapet, its
        # construction joint at FG, the pipe 2'-0" to 5'-0" below it
        (lo, hi), where = PIPE_COVER_BARRIER_FT, (
            "Optional Section C-C (Barrier parapet), \"2'-0\" Min, 5'-0\" "
            "Max\" from the construction joint at FG to the pipe")
    else:
        (lo, hi), where = PIPE_COVER_FT, (
            "Type A and B elevation, \"1'-0\" Min, 4'-0\" Max\" from FG "
            "to the pipe")
    if not lo - 1e-9 <= cover <= hi + 1e-9:
        raise ValueError(
            f"{name}: the pipe's outside crown at {crown:g} ft stands "
            f"{cover:g} ft below FG (design H {H:g}), outside D90's {where}")
    if s.get("barrier"):
        if "parapet_ft" in s:
            raise ValueError(
                f"{name}: the barrier replaces the parapet (D90 Optional "
                f"Section C-C, its construction joint at FG): drop parapet_ft")
        if case != 1 or not wing_types or set(wing_types) != {"B"}:
            raise ValueError(
                f"{name}: the Type 836 barrier is D90 Note 2's option for a "
                f"Type B wall in Case 1 (wings {sorted(wing_types)}, case "
                f"{case})")


def _emit_bars(model, sname, bars):
    groups = defaultdict(list)
    for b in bars:
        groups[(b.mark, b.size)].append(b)
    for (mark, size), bs in sorted(groups.items()):
        model.add(Element(
            f"{sname} headwall reinforcing {mark} #{size}", "IfcReinforcingBar",
            quantities={"count": len(bs),
                        "length_ft": sum(b.length for b in bs),
                        "weight_lb": sum(b.weight for b in bs)},
            layer="S-REBAR", description=f"#{size} {mark}",
            predefined_type=bar_role(mark), bar_size=size))


def _emit_placed_bars(model, sname, bars):
    """One IfcReinforcingBar a bar, its body the bar swept along its
    placed centreline: `<sname> headwall reinforcing <mark> #<size> <n>`,
    numbered along the mark."""
    seen = defaultdict(int)
    for b in bars:
        seen[(b.mark, b.size)] += 1
        model.add(Element(
            f"{sname} headwall reinforcing {b.mark} #{b.size} "
            f"{seen[(b.mark, b.size)]}", "IfcReinforcingBar", geometry=b,
            quantities={"count": 1, "length_ft": b.length,
                        "weight_lb": b.weight},
            layer="S-REBAR", description=f"#{b.size} {b.mark}",
            predefined_type=bar_role(b.mark), bar_size=b.size))


def _lol_length(lol: list) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in zip(lol, lol[1:]))


def _wing_points(xc: float, xf: float, drop: float, mode: str,
                 rise: float) -> list:
    """Top-of-footing (x, elev) points for one wing leg, from the headwall
    corner (xc, elev 0) to the free end (xf, elev -drop), inclusive.

    flat  -> level at 0.
    swept -> a single linear descent to -drop.
    stepped -> level runs joined by plumb risers (near-coincident stations
               RISER_FT apart) snapped DOWN to multiples of `rise`. The first
               riser sits at the corner (the wing footing steps below the flat
               headwall footing), parallel to its mitre (FootingRun); each
               further riser is where the linear descent crosses the next
               multiple of the rise.
    """
    if mode == "flat" or drop == 0.0:
        return [(xc, 0.0), (xf, 0.0)]
    if mode == "swept":
        return [(xc, 0.0), (xf, -drop)]
    # stepped
    sign = 1.0 if xf > xc else -1.0
    lf = math.floor((-drop) / rise + 1e-9) * rise      # snapped free-end level
    count = int(round(-lf / rise))                     # number of down-steps
    pts = [(xc, 0.0)]
    prev = 0.0
    for m in range(count):
        new_level = -(m + 1) * rise
        if m == 0:
            x_r = xc                                    # first riser at corner
        else:
            t = (m * rise) / drop
            x_r = xc + (xf - xc) * t
            pts.append((x_r, prev))                     # top of the riser
        pts.append((x_r + sign * RISER_FT, new_level))  # bottom of the riser
        prev = new_level
    pts.append((xf, lf))
    return pts


def _merge_profile(pts: list) -> list:
    """Sort (x, elev) points by x and drop exact duplicates (shared corners)."""
    out = sorted(pts, key=lambda p: p[0])
    dedup: list = []
    for x, e in out:
        if (dedup and abs(dedup[-1][0] - x) < 1e-9
                and abs(dedup[-1][1] - e) < 1e-9):
            continue
        dedup.append((x, e))
    return dedup


def _seg_cross(p1, p2, p3, p4) -> bool:
    """True iff open segments p1p2 and p3p4 properly cross (pure Python -- the
    author path has no shapely)."""
    def ccw(a, b, c):
        return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])

    d1, d2 = ccw(p3, p4, p1), ccw(p3, p4, p2)
    d3, d4 = ccw(p1, p2, p3), ccw(p1, p2, p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def _footing_plan_ring(lol: list, toe: float, heel: float, side: float) -> list:
    """The mitred toe/heel PLAN ring at the LOL vertices only (FootingRun's
    convention: toe on +side, heel on -side). This is the essential plan
    shape -- independent of how densely the top profile is sampled -- so the
    self-intersection guard reads a real skew/flare fold, not a z-only riser
    sliver that leaves the plan unchanged."""
    def mitres(sd):
        nrm = outward_normals(lol, sd)
        out = []
        for i in range(len(lol)):
            if i == 0:
                out.append(nrm[0])
            elif i == len(lol) - 1:
                out.append(nrm[-1])
            else:
                out.append(mitre_offset(nrm[i - 1], nrm[i]))
        return out

    mt, mh = mitres(side), mitres(-side)
    toe_pts = [(v[0] + mt[i][0] * toe, v[1] + mt[i][1] * toe)
               for i, v in enumerate(lol)]
    heel_pts = [(v[0] + mh[i][0] * heel, v[1] + mh[i][1] * heel)
                for i, v in enumerate(lol)]
    return toe_pts + list(reversed(heel_pts))


def _is_simple_polygon(ring: list) -> bool:
    n = len(ring)
    if n < 4:
        return True
    edges = [(ring[i], ring[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue                                # adjacent edges share a vertex
            if _seg_cross(edges[i][0], edges[i][1], edges[j][0], edges[j][1]):
                return False
    return True


def _place(elements, bearing_deg: float, dx: float, dy: float,
           zlift: float) -> None:
    """Set the per-structure placement on every element of one structure.

    Geometry stays authored in the shared element-LOCAL frame; the emitters
    compose the Z-rotation (bearing) with the x/y/z translation at emit time,
    so quantities/volumes are unaffected (rigid motion). `zlift` is the vertical
    translation the caller derived so the pipe invert lands at fl_elev_ft."""
    for e in elements:
        e.bearing_deg = bearing_deg
        e.x_ft = dx
        e.y_ft = dy
        e.z_ft = zlift


@facility_default("road", parts=ROADSIDE_PARTS)
def build(params: dict, ctx) -> StructureModel:
    missing = [k for k in REQUIRED if params.get(k) is None]
    if missing:
        raise ValueError(f"culvert-headwall params missing {missing}")
    tables = params["tables"]
    # The project's tables_file merges the committed fixed-rules D90 catalog
    # (wingwall_types, barrier, pipe, design) with the project-supplied
    # field-varied wingwalls + schedule -- both halves are expected here.
    d90 = tables.get("d90") or {}
    wing_cat = d90.get("wingwalls") or {}
    sched = d90.get("schedule") or {}
    if "type_c_barrier" in d90:
        raise ValueError(
            "culvert-headwall: d90.type_c_barrier is now d90.barrier -- the "
            "Type 836 barrier is D90 Note 2's option on a Type B wall in "
            "Case 1, not Type C's")
    if params["structures"] and not sched:
        raise ValueError(
            "culvert-headwall: no d90.schedule in tables -- a D90 headwall "
            "always carries wall/footing reinforcing; supply the field-varied "
            "bar schedule (d90.schedule) in the project tables")
    model = StructureModel("culvert-headwall", ctx)
    model.row_lookup = WallSection.row_key          # how a B3 row is chosen
    hw_fls: list[float] = []      # explicit flow-line elevs by structure kind
    ew_fls: list[float] = []
    for s in params["structures"]:
        if s.get("kind", "headwall") not in ("headwall", "endwall"):
            raise ValueError(f"{s['name']}: kind must be headwall|endwall")
        start = len(model.elements)               # elements added for THIS structure
        name, L = s["name"], float(s["length_ft"])
        # B3 Type 1 in the structure's loading case (B3-1A/1B/1C)
        case = _loading_case(s)
        type_c = _wall_type(s) == "C"
        if type_c:
            _check_type_c(name, s, case)
        else:
            _check_d90(name, s, case,
                       [ww.get("type") for ww in s.get("wingwalls", [])])
        wall = WallSection("1", float(s["design_h_ft"]), tables, case,
                           s.get("slope_rise_ft"))
        # the wall tops out at FG (design H) under Type C's top or the
        # barrier, whose construction joint is at FG (Optional Section C-C);
        # else the parapet stands above it (Section B-B)
        top_h = (wall.H if type_c or s.get("barrier")
                 else wall.H + _parapet(s))
        # the wall and footing: Type C's, else Types A and B's one wall,
        # whatever its wings (A, B, one of each, or none)
        wall_cls = WALL_CLASS.get("C" if type_c else "AB")
        _check_base(name, wall, top_h)
        rise = step_rise_ft(wall.H)

        # --- gather wingwalls per side (catalog dims + field grade/mode) ------
        wings: dict = {}
        for ww in s.get("wingwalls", []):
            side = ww.get("side", "left")
            if side not in ("left", "right"):
                raise ValueError(
                    f"wingwall side must be 'left' or 'right', got {side!r}")
            typ = ww["type"]
            if typ not in wing_cat:
                raise ValueError(
                    f"{name}: wingwall type {typ!r} not in catalog "
                    f"(have {sorted(wing_cat)})"
                    " -- field-varied wingwall dims go under d90.wingwalls "
                    "(distinct from the fixed d90.wingwall_types rules)")
            wc = wing_cat[typ]
            wl = float(wc["length_ft"])
            a = math.radians(float(wc["angle_deg"]))
            if side == "right":
                free = (L + math.cos(a) * wl, math.sin(a) * wl)
            else:
                free = (-math.cos(a) * wl, math.sin(a) * wl)
            mode = ww.get("footing", "flat")
            if mode not in ("flat", "swept", "stepped"):
                raise ValueError(
                    f"{name}: wingwall footing mode must be flat|swept|stepped, "
                    f"got {mode!r}")
            drop = 0.0 if mode == "flat" else float(ww.get("base_drop_ft", 0.0))
            wings[side] = {"wc": wc, "ww": ww, "wl": wl, "free": free,
                           "mode": mode, "drop": drop, "typ": typ}

        # --- plan LOL: left_free, corner, corner, right_free -----------------
        lol = []
        if "left" in wings:
            lol.append(wings["left"]["free"])
        lol.append((0.0, 0.0))
        lol.append((L, 0.0))
        if "right" in wings:
            lol.append(wings["right"]["free"])

        # --- top-of-footing elevation profile across the whole LOL -----------
        pts = [(0.0, 0.0), (L, 0.0)]
        if "left" in wings:
            w = wings["left"]
            pts += _wing_points(0.0, w["free"][0], w["drop"], w["mode"], rise)
        if "right" in wings:
            w = wings["right"]
            pts += _wing_points(L, w["free"][0], w["drop"], w["mode"], rise)
        foot_top = _merge_profile(pts)

        # --- ONE continuous toe/heel footing ---------------------------------
        # side=-1 puts the toe (C) on +Y (channel) and the heel (B) on -Y
        # (retained earth). Feeding the PRE-STEPPED foot_top with bottom="swept"
        # renders the steps as near-vertical risers AND makes the footing top
        # match each stem base exactly.
        if not _is_simple_polygon(_footing_plan_ring(lol, wall.C, wall.B, -1.0)):
            raise ValueError(
                f"{name}: footing self-intersects (skew/flare too extreme)")
        fr = FootingRun(f"{name} footing", lol=lol, toe=wall.C, heel=wall.B,
                        side=-1.0, thickness=wall.F, top_profile=foot_top,
                        key_index=0, bottom="swept")
        model.add(Element.from_geometry(
            fr.name, fr, ifc_class="IfcFooting", layer="S-CONC",
            predefined_type="STRIP_FOOTING",
            quantities={"length_ft": _lol_length(lol),
                        "volume_cf": fr.volume_cf},
            **_typed(wall_cls and f"{wall_cls}-footing", wall, top_h,
                     _FOOTING_PARTS)))
        if s.get("cutoff_wall"):
            # Section F-F: under the footing, its creek face on the toe edge
            # (y = C), down to 4'-0" below the top of footing; a key below a
            # footing is the footing's, as D84's toe cutoff; "headwall" in
            # its name pays it with the headwall's concrete
            if CUTOFF_DEPTH_FT <= wall.F:
                raise ValueError(
                    f"{name}: the {wall.F:g} ft footing reaches the cutoff "
                    f"wall's {CUTOFF_DEPTH_FT:g} ft below its top")
            cut = Prism(f"{name} headwall cutoff wall",
                        [(0.0, wall.C - CUTOFF_W_FT), (L, wall.C - CUTOFF_W_FT),
                         (L, wall.C), (0.0, wall.C)],
                        z_bot=-CUTOFF_DEPTH_FT, z_top=-wall.F,
                        dims_ft=(L, CUTOFF_W_FT), ifc="IfcFooting",
                        layer="S-CONC")
            model.add(Element.from_geometry(
                cut.name, cut, ifc_class="IfcFooting", layer="S-CONC",
                predefined_type="STRIP_FOOTING",
                quantities={"length_ft": L, "width_ft": CUTOFF_W_FT,
                            "height_ft": CUTOFF_DEPTH_FT - wall.F,
                            "volume_cf": cut.volume_cf},
                # its creek face on the toe edge (C), its top the footing's
                # bottom (F): F-F's 1'-0" and 4'-0" are the sheet's own; the
                # slope's limit admits the whole section, the cutoff's too
                **_typed(wall_cls and f"{wall_cls}-cutoff", wall, top_h,
                         ("C", "F", "slope"))))

        # --- the Type 836 barrier's section, when asked for (D90 Note 2, a
        #     Type B wall in Case 1): the rail starts at its construction
        #     joint, at the top of the haunch (2025 Standard Plans B11-80 /
        #     D90 Optional Section C-C), so the haunch is the walls' -------
        section = haunch = row = None
        typeb = [side for side in ("left", "right") if side in wings]
        if s.get("barrier"):
            wcb = wings[typeb[0]]["wc"].get("barrier")
            row = (wcb if (isinstance(wcb, dict) and wcb.get("shape"))
                   else d90.get("barrier") or {})
            if not row.get("shape"):
                raise ValueError(
                    f"{name}: barrier asked for -- supply a d90.barrier "
                    f"section (shape + profile/dims)")
            section = type_836_section(row)
            haunch = rail_haunch(section, float(wall.T),
                                 float(row.get("haunch_ft", 1.0)))

        # --- wingwall stems, each section standing on one of the footing's
        # (the same vertical plane and top-of-footing z), so the base lies
        # on the footing's top ----------------------------------------------
        wws = []
        seats_of: dict = {}
        cuts_of: dict = {}
        end_slopes = [0.0, 0.0]          # the panel's mitres, left and right
        corner_i = {x: next(i for i, st in enumerate(fr.stations)
                            if st[0] == (x, 0.0)) for x in (0.0, L)}
        for side in ("left", "right"):
            if side not in wings:
                continue
            w = wings[side]
            wc, wl, free = w["wc"], w["wl"], w["free"]
            h_far = float(wc["h_far_ft"])
            if side == "left":
                leg_lol = [free, (0.0, 0.0)]
                top_prof = [(free[0], h_far), (0.0, top_h)]
                bays = range(0, corner_i[0.0] + 1)
            else:
                leg_lol = [(L, 0.0), free]
                top_prof = [(L, top_h), (free[0], h_far)]
                bays = range(corner_i[L], len(fr.stations))
            # B3-1A Type 1 batters the earth face and keeps the creek face
            # plumb (#314): the stem's sections stand on the line of layout
            # (the earth face's top) and reach the creek face one T toward
            # the channel, the toe's side of the footing.
            n_creek = outward_normals(leg_lol, -1.0)[0]
            dx, dy = n_creek[0] * wall.T, n_creek[1] * wall.T
            dkey = (dx, dy)[0]                        # key_index=0 -> shift x
            creek = [(x + dx, y + dy) for (x, y) in leg_lol]
            # The wing meets the panel on ONE vertical plane (#24): through
            # the corner where the two earth faces meet (the LOL vertex) and
            # where the two creek faces meet, the wing's creek line crossing
            # the panel's at y = T. Both faces of both walls sit the same
            # distance off their LOL, so that plane bisects the corner, and
            # the battered earth faces meet on it at every height too -- it
            # is the footing's mitre there.
            ci, fi = (1, 0) if side == "left" else (0, 1)
            (cx0, cy0), (fx, fy) = creek[ci], creek[fi]
            ux, uy = fx - cx0, fy - cy0
            s_t = 0.0 if abs(uy) < 1e-12 else (wall.T - cy0) / uy
            corner = (cx0 + ux * s_t, wall.T)
            earth_x = 0.0 if side == "left" else L
            end_slopes[0 if side == "left" else 1] = (corner[0] - earth_x) / wall.T
            # The design top of wall runs straight along the creek face, from
            # the corner to the free end: keyed on the creek point's x.
            top_prof = [((corner[0] if i == ci else k + dkey), e)
                        for i, (k, e) in enumerate(top_prof)]
            seats = []
            for v, m_toe, z_base in (fr.stations[i] for i in bays):
                z_top = profile_at(top_prof, v[0] + m_toe[0] * wall.T)
                seats.append(Seat(v, (-m_toe[0], -m_toe[1]), z_top, z_base))
            cuts = {k: c for k, c in ((k, fr.crease(i))
                                      for k, i in enumerate(list(bays)[:-1]))
                    if c is not None}
            seats_of[side], cuts_of[side] = seats, cuts
            bw = wing_stem(f"{name} wingwall {side}", seats, wall.T,
                           wall.batter, haunch, cuts)
            model.add(Element.from_geometry(
                bw.name, bw, ifc_class="IfcWall", layer="S-CONC",
                predefined_type="RETAININGWALL",
                quantities={"length_ft": wl, "volume_cf": bw.volume_cf},
                **_typed(WING_CLASS.get(w["typ"]), wall, top_h, _STEM_PARTS)))
            wws.append({"length_ft": wl})

        # --- headwall panel ---------------------------------------------------
        opening = _opening(name, s["pipe"])
        stem = headwall_stem(f"{name} headwall panel", wall, L, opening,
                             skew_deg=float(s.get("skew_deg", 0.0)),
                             end_slopes=tuple(end_slopes), height=top_h,
                             notched=type_c, haunch=haunch)
        # a retaining wall (D90 Section B-B: Retaining Wall Type 1), as its
        # wingwalls are; Type C's design H, 0.6 Dia + 6", its DesignHeight
        model.add(Element.from_geometry(
            stem.name, stem, ifc_class="IfcWall", layer="S-CONC",
            predefined_type="RETAININGWALL",
            quantities={"length_ft": L, "volume_cf": stem.volume_cf},
            **_typed(wall_cls, wall, top_h, _STEM_PARTS)))

        # --- Type 836 barrier: ONE continuous rail across the headwall AND
        #     its wings, on the walls' own sections, battered face to the
        #     earth/roadway side --------------------------------------------
        barrier_reinf = []
        if section is not None:
            end = [Seat((x, 0.0), (0.0, -1.0), top_h, 0.0) for x in (0.0, L)]
            left = seats_of.get("left", end[:1])
            seats = left + seats_of.get("right", end[1:])
            cuts = dict(cuts_of.get("left", {}))
            cuts.update({len(left) + k: c
                         for k, c in cuts_of.get("right", {}).items()})
            rail = barrier_rail(f"{name} headwall barrier rail", seats,
                                section, float(wall.T), cuts)
            # 2025 Standard Specifications 83-3.04: a barrier is paid by "the
            # length measured along the top of the barrier" -- measured along
            # the wall's line of layout at the rail's top (not along the
            # rail's own offset line), which rides the sloping wing tops
            top_len = sum(math.dist((*a.v, a.z_top), (*b.v, b.z_top))
                          for a, b in zip(seats, seats[1:]))
            # IFC's PARAPET, the barriers' wall-top predefined type
            model.add(Element.from_geometry(
                rail.name, rail, ifc_class="IfcWall", layer="S-CONC",
                predefined_type="PARAPET",
                quantities={"length_ft": top_len,
                            "volume_cf": rail.volume_cf},
                **_typed(BARRIER_CLASS)))
            # the bars run the rail's length along its top, as it is paid
            barrier_reinf += barrier_bars(
                section, row, run_length=top_len,
                cover_in=float(s.get("cover_in", 2.0)))

        # sched is guaranteed present (checked up front): a D90 headwall always
        # carries wall/footing reinforcing, so emit unconditionally.
        if s.get("cutoff_wall"):
            _emit_placed_bars(model, name, cutoff_bars(
                L, wall.C - CUTOFF_W_FT, wall.C, wall.F, CUTOFF_DEPTH_FT,
                cover_in=float(s.get("cover_in", 2.0))))
        r_out = float(opening["dia_ft"]) / 2.0
        _emit_bars(model, name, headwall_bars(
            wall_length=L, wall_h=top_h, footing_w=wall.W,
            pipe=opening, wingwalls=wws, schedule=sched,
            cover_in=float(s.get("cover_in", 2.0)),
            opening=Opening(float(opening["center_ft"]),
                            float(opening["center_z_ft"]),
                            _skew_widen(r_out, float(s.get("skew_deg", 0.0))),
                            r_out),
            wall_t=wall.T, footing_t=wall.F, type_c=type_c,
            wing_ends=("left" in wings, "right" in wings)) + barrier_reinf)

        # --- per-structure placement: bearing (rotate about Z) + planar
        # offset + flow-line elevation -------------------------------------
        bearing_deg = float(s.get("bearing_deg", 0.0))
        pos = s.get("position_ft", [0.0, 0.0])
        dx, dy = float(pos[0]), float(pos[1])
        # FL = flow line = pipe INVERT elevation. The opening's invert sits at
        # local z = center_z - r (center_z defaults to r + 0.5), so lift the
        # whole structure by fl_elev - invert_local -- placing the emitted
        # invert EXACTLY at fl_elev_ft, per the spec ("FL = pipe invert"). With
        # no fl_elev_ft the structure stays on the local datum (z=0), unplaced.
        # The FL is an elevation, the lift a model z: z = E - base_h
        # (ProjectContext.local), so the base comes off here.
        if "fl_elev_ft" in s:
            pr = float(s["pipe"]["dia_ft"]) / 2.0
            cz_local = float(s["pipe"].get("center_z_ft", pr + 0.5))
            zlift = (to_model_elev(ctx, float(s["fl_elev_ft"]))
                     - (cz_local - pr))
            (ew_fls if s.get("kind", "headwall") == "endwall"
             else hw_fls).append(float(s["fl_elev_ft"]))
        else:
            zlift = 0.0
        _place(model.elements[start:], bearing_deg, dx, dy, zlift)

    # Flow-line sanity: when both an inlet headwall and an outlet endwall carry
    # an explicit FL, the outlet cannot sit HIGHER than the inlet (water runs
    # downhill). Compare the highest headwall FL against the lowest endwall FL.
    if hw_fls and ew_fls and min(ew_fls) > max(hw_fls):
        raise ValueError(
            f"EW flow line {min(ew_fls):.3f} > HW flow line {max(hw_fls):.3f}: "
            "the outlet endwall cannot sit higher than the inlet headwall")
    return model
