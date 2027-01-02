"""road-corridor -- a road from an alignment, a profile, a typical section
and the ground (roadmap P.6): pavement courses lofted along the alignment,
cut and fill out to daylight, and the mass haul, in IFC4.3's road terms
(IfcRoad > ROADSEGMENT > CARRIAGEWAY / SHOULDER / CENTRALRESERVE, IfcCourse
typed by IfcCourseType, IfcEarthworksCut and IfcEarthworksFill).

One element per course, component and station band (both sides' lofts),
and one cut and one fill per band. A structure gap ends a run: each run is
its own ROADSEGMENT, and its first and last sections close the courses with
their caps and the earthwork with faces in the section plane, so nothing
lies inside the gap.

V1.1: with `walls: auto` the family first finds where no slope fits
(corridor.walls) and adds a wall gap there, built as a listed wall is, then
writes the wall and structure-candidate tables (StructureModel.tables).
With a steep rule or a `guardrail:` block it lays guardrail
(corridor.guardrail) from the sections' guarded spans and at the structure
gaps, re-resolves every section a rail runs past with the 10:1 widening
behind it (section.resolve's `rail`), and writes each run as an IfcRailing
GUARDRAIL and the guardrail table.

Spec: docs/superpowers/specs/2026-11-21-road-corridor-design.md.
"""
from __future__ import annotations

import math
import sys

# a run's stations and where a side turns are the corridor's (corridor.frame,
# corridor.section); named here too for the family's callers
from bimforge.author.corridor.frame import (  # noqa: F401
    STATION_TOL_FT, geometry_stations, merge_stations)
from bimforge.author.corridor.section import TURN_GAP_FT  # noqa: F401
from bimforge.author.corridor.section import in_lead_in as _in_lead_in
from bimforge.author.spatial import facility_default

REQUIRED = ("alignment", "profile", "ground", "section")
LAYER = "C-ROAD"
#: how far a course's exact volume may stray from its average end areas,
#: and its mesh from its exact volume (check_arc_faceting's
#: FACET_TOLERANCE, the same 0.5%)
AEA_TOL = 0.005
#: how many times walls: auto may add walls the guardrail's widening needs
#: and lay the rail again
RAIL_WALL_ROUNDS = 5


def bands(stations: list, s_start: float, band: float) -> list:
    """[(i0, i1)]: the index range of `stations` in each station band. The
    band boundaries are stations already (params.Corridor.stations)."""
    out = []
    for i in range(len(stations) - 1):
        k = math.floor((stations[i] - s_start) / band + 1e-9)
        if out and out[-1][0] == k:
            out[-1][2] = i + 1
        else:
            out.append([k, i, i + 1])
    return [(i0, i1) for _k, i0, i1 in out]


def per_component(c, ground) -> list:
    """How many parts to cut each component's subgrade into for the
    earthwork (section.Section.earthwork_line): its widest anywhere on the
    corridor, either side, over the ground's cell size, so the ground is
    read about once a cell across the road. One count per corridor, so every
    station's earthwork line has the same points; a plane needs no division."""
    from bimforge.author.corridor.params import SIDES
    spacing = getattr(ground, "spacing_ft", None)
    out = []
    for comp in c.components:
        if not spacing:
            out.append(1)
            continue
        widest = max(_widest(c, comp, side) for side in SIDES)
        out.append(max(1, math.ceil(widest / spacing - 1e-9)))
    return out


def ground_reach(c) -> float:
    """How far from the line the corridor can reach, feet: its widest side
    and the daylight limit past it, or a listed wall's face if farther."""
    from bimforge.author.corridor.params import SIDES
    half = max(sum(_widest(c, comp, side) for comp in c.components)
               for side in SIDES)
    walls = [g.offset for g in c.gaps if g.kind == "wall" and g.offset is not None]
    out = max([half + c.slopes.daylight_limit] + walls)
    if c.path is not None:
        p = c.path
        # the road's widest side, the path's farthest separation, its paved
        # width and both shoulders, then the daylight limit: conservative,
        # as the widest side and the farthest separation need not be at
        # one station, and the strip lies inside it
        far = max(v for _s, v in p.separation) + p.width + 2.0 * p.shoulder_width
        if p.equestrian is not None:
            # a tread: the buffer, the tread and its clear strip in place of
            # the outer shoulder
            eq = p.equestrian
            far += eq.buffer + eq.width + eq.clear - p.shoulder_width
        out = max(out, half + far + c.slopes.daylight_limit)
        for o in p.own:
            # an own stretch (V1.2 C): how far its centreline wanders from
            # the road's, sampled every OWN_REACH_STEP_FT or closer, then
            # its half section (the paved half and the shoulder, or the
            # tread out to its clear strip) and the daylight limit
            half_own = (far - max(v for _s, v in p.separation) - 0.5 * p.width
                        - p.shoulder_width)
            road = [(n, e) for n, e, _s in p.alignment.densify(o.start, o.end,
                                                              OWN_REACH_STEP_FT)]
            wander = max(min(math.hypot(n - rn, e - re) for rn, re in road)
                         for n, e, _t in o.alignment.densify(0.0, o.length,
                                                             OWN_REACH_STEP_FT))
            out = max(out, wander + half_own + c.slopes.daylight_limit)
    return out


#: how often ground_reach samples an own stretch and the road beside it, feet
OWN_REACH_STEP_FT = 5.0


def _widest(c, comp, side: str) -> float:
    """The widest `comp` gets on `side` anywhere in its width table; with
    walls: auto the outermost shoulder at least CUT_WALL_SHOULDER_FT, which a
    cut wall found later may widen it to, on either side."""
    from bimforge.author.corridor.params import CUT_WALL_SHOULDER_FT
    w = max([comp.width] + [w for _s, w in c.widths.get((comp.name, side), ())])
    if c.auto_walls and comp.name == c.widened():
        w = max(w, CUT_WALL_SHOULDER_FT)
    return w


def across_crown(left: list, right: list) -> list:
    """One ring from the left and right rings of a component that meets
    its other side at the crown: the left ring, then the right ring back,
    less the crown edge they share. Both are [crown top, outer top, outer
    bottom, crown bottom] (section.resolve), so the ring has six points at
    every station and winds as the left ring does."""
    if left[0] != right[0] or left[-1] != right[-1]:
        raise ValueError(f"the left and right rings do not share a crown edge "
                         f"({left[0]}, {left[-1]} vs {right[0]}, {right[-1]})")
    return list(left) + list(right[::-1][1:-1])


def _terrain(model, since: int = 0) -> str | None:
    """The name of the TERRAIN element the ground added, when it added one:
    the TERRAIN among the elements from index `since` on, the model's length
    before the ground was added. A model may hold several TERRAINs, so the
    cut voids the one its own ground made, never the first it finds."""
    from bimforge.terrain.attach import is_terrain
    added = [el.name for el in model.elements[since:] if is_terrain(el)]
    if len(added) > 1:
        raise ValueError(f"the corridor's ground added {len(added)} TERRAIN "
                         f"elements ({', '.join(map(repr, added))}); a cut "
                         f"voids one")
    return added[0] if added else None


def _parts(r: int) -> tuple:
    """Run r's ROADSEGMENT, and its lateral parts by component kind."""
    from bimforge.author.corridor.params import PART_TYPES
    seg = {"name": f"Segment {r}", "predefined_type": "ROADSEGMENT",
           "usage_type": "LONGITUDINAL"}
    return seg, {kind: {"name": f"Segment {r} {kind}", "predefined_type": pt,
                        "usage_type": "LATERAL", "parent": seg}
                 for kind, pt in PART_TYPES.items()}


def path_part(segment: dict, r: int) -> dict:
    """Run r's shared-use path (V1.2 C): an IfcRoadPart beside its
    CARRIAGEWAY and SHOULDER, USERDEFINED SHAREDUSEPATH (IfcRoadPartTypeEnum
    has no path value; SIDEWALK is for pedestrians)."""
    return {"name": f"Segment {r} shared-use path",
            "predefined_type": "SHAREDUSEPATH", "usage_type": "LATERAL",
            "parent": segment, "family_class": "road-corridor-shared-use-path"}


def tread_part(segment: dict, r: int) -> dict:
    """Run r's equestrian tread (V1.2 C): its own IfcRoadPart beside the
    path's, USERDEFINED EQUESTRIANTRAIL, which its courses, its fence and
    the rail on a wall along it belong to."""
    return {"name": f"Segment {r} equestrian tread",
            "predefined_type": "EQUESTRIANTRAIL", "usage_type": "LATERAL",
            "parent": segment, "family_class": "road-corridor-equestrian-tread"}


#: the path's rail body: a band this deep from the wall's top up to the
#: rail's height, on the path's side of the face, feet
PATH_RAIL_DEPTH_FT = 0.25
PATH_RAIL_TYPE = "Path rail"
#: the rail on a wall along the tread (an outer wall, with a tread)
EQUESTRIAN_RAIL_TYPE = "Equestrian rail"
#: the fence's body: a band this deep on the buffer, toward the tread, up
#: to its height, feet
FENCE_DEPTH_FT = 0.25
FENCE_TYPE = "Path fence"


def run_of(runs: list, s: float, what: str) -> int:
    """The number (from 1) of the corridor run, of `runs` (each its
    sections), that station s is on: the ROADSEGMENT of `what` (named in the
    error), which starts there."""
    from bimforge.author.alignment import sta
    for r, secs in enumerate(runs, start=1):
        if secs[0].s - 1e-6 <= s <= secs[-1].s + 1e-6:
            return r
    raise ValueError(f"{what}: starts at {sta(s)}, on no corridor run "
                     f"(inside a structure gap?)")


def path_rail_walls(c) -> list:
    """The wall gaps that carry the path's rail: a strip wall at the path's
    inner shoulder, a fill wall on its outer side."""
    return [g for g in c.gaps if g.auto in ("strip-path", "path-fill")]


def on_tread(c, g) -> bool:
    """Whether wall gap `g` runs along the equestrian tread: an outer wall,
    which stands at o, the tread's clear strip's end, where there is one.
    A strip wall is beside the paved path, so it keeps the path's rail."""
    return c.path.equestrian is not None and not g.strip


def path_rail_name(c, g) -> str:
    """The name of the rail on wall gap `g`."""
    from bimforge.author.alignment import sta
    kind = EQUESTRIAN_RAIL_TYPE if on_tread(c, g) else PATH_RAIL_TYPE
    return f"{kind} {g.side} STA {sta(g.start)} to {sta(g.end)}"


def railing_element(name: str, al, prof, ctx, stations: list, rings: list,
                    predefined: str, type_name: str, family_class: str,
                    height: float, part: dict):
    """An IfcRailing lofted through `rings` at `stations` (V1.2 C: the
    path's rail, the tread's rail and fence, beside the road or on an own
    stretch), BIMForge_Guardrail its height and stations, Length =
    EndStation - StartStation."""
    from bimforge.author.alignment import sta
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor.loft import StationLoft
    from bimforge.author.model import Element
    a, b = stations[0], stations[-1]
    loft = StationLoft(name, al, prof, ctx, stations, rings, ifc="IfcRailing",
                       layer=LAYER)
    return Element(
        name, ifc_class="IfcRailing", geometry=[loft], predefined_type=predefined,
        type_name=type_name, typed_late=True, family_class=family_class,
        material="Steel", layer=LAYER, body="solids", spatial_part=part,
        quantities={"length_ft": b - a, "volume_cf": loft.volume_cf},
        dimensions={"RailHeight": height, **dims.stations(a, b)},
        psets={"BIMForge_Guardrail": {
            "RailHeight": ("length", height),
            "StartStation": ("length", a), "EndStation": ("length", b),
            "StartStationText": sta(a), "EndStationText": sta(b)}},
        standard_qto={"Qto_RailingBaseQuantities": {
            "Length": ("length", b - a, dims.LENGTH)}})


def _band(base: tuple, inward: float, height: float, cg: float,
          depth: float) -> list:
    """A rail's or the fence's ring: `depth` from `base` toward `inward`
    (+1 or -1 in u), from base's level up `height` of elevation (v is
    along the plane: over the grade's cos `cg`)."""
    (bu, bv), x = base, base[0] + inward * depth
    top = bv + height / cg
    return [(bu, bv), (x, bv), (x, top), (bu, top)]


def path_rail_element(g, c, al, prof, ctx, segment: dict, r: int):
    """The rail on wall gap `g` as an IfcRailing GUARDRAIL: a
    PATH_RAIL_DEPTH_FT band from the wall's top (q for a strip wall, o for
    an outer one) up its height, on the path's side of the face, lofted at
    the corridor's stations along the road's profile. Along the tread (an
    outer wall, with one) it is the tread's Equestrian rail, 54 in by
    default, in run r's tread part; otherwise the path's 42 in Path rail,
    in its path part; `segment` is run r's ROADSEGMENT."""
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor.frame import densify
    from bimforge.author.corridor.path import surface
    p = c.path
    if on_tread(c, g):
        height, kind, cls = (p.equestrian.rail_height, EQUESTRIAN_RAIL_TYPE,
                             dims.EQUESTRIAN_RAIL)
        part = tread_part(segment, r)
    else:
        height, kind, cls = p.rail_height, PATH_RAIL_TYPE, dims.PATH_RAIL
        part = path_part(segment, r)
    stations = densify(al, prof, c.stations(
        g.start, g.end, geometry_stations(al, prof, g.start, g.end)))
    rings = []
    for s in stations:
        sf = surface(c, s)
        base, inward = (sf.q, p.sign) if g.strip else (sf.o, -p.sign)
        rings.append(_band(base, inward, height, sf.cg, PATH_RAIL_DEPTH_FT))
    return railing_element(path_rail_name(c, g), al, prof, ctx, stations, rings,
                           "GUARDRAIL", kind, cls, height, part)


def fence_element(c, al, prof, ctx, stations: list, surfaces: list, part: dict,
                  label: str = ""):
    """The open rail fence over `stations` (consecutive; `surfaces` the
    path's surface at each, path.Surface beside the road or own.OwnSurface
    on an own stretch, whose `label` is "path <n> ") as an IfcRailing
    FENCE: a FENCE_DEPTH_FT band on the buffer, from `clear_ft` in from the
    tread's inner edge (the surface's `fence`) toward the tread, up
    `fence_height_ft`, lofted at those stations."""
    from bimforge.author.alignment import sta
    from bimforge.author.corridor import dimensions as dims
    p = c.path
    height = p.equestrian.fence_height
    # the tread is out from the paved path, +sign in u, beside the road and
    # on an own stretch alike (its inner edge is on the -sign side)
    rings = [_band(sf.fence, p.sign, height, sf.cg, FENCE_DEPTH_FT) for sf in surfaces]
    name = (f"{FENCE_TYPE} {label}{p.side} STA {sta(stations[0])} to "
            f"{sta(stations[-1])}")
    return railing_element(name, al, prof, ctx, stations, rings, "FENCE", FENCE_TYPE,
                           dims.PATH_FENCE, height, part)


def path_runs(secs: list, breaks=(), has=None) -> list:
    """[(i0, i1)]: the index ranges of `secs` (one band's sections) the path
    is built over: consecutive sections that carry it, two at least, cut
    again at each station of `breaks` (curvature_steps inside the band: the
    path's courses step there, path_rings). Each break must
    be a section's station, as geometry_stations makes it; one that is not
    is a ValueError, as a stretch across it would blend over the step.
    `has(sec)` is whether a section carries the path: by default its
    `path`; on an own stretch every section does."""
    from bimforge.author.alignment import sta
    for b in breaks:
        if not any(abs(sec.s - b) <= STATION_TOL_FT for sec in secs):
            raise ValueError(f"road-corridor: the alignment's segment end at "
                             f"{sta(b)} is no section's station")

    def cut(i):
        return any(abs(secs[i].s - b) <= STATION_TOL_FT for b in breaks)

    out, start = [], None
    if has is None:
        def has(sec):
            return sec.path is not None

    for i, sec in enumerate(list(secs) + [None]):
        here = sec is not None and has(sec)
        if here and start is None:
            start = i
        elif here and cut(i) and i > start:
            out.append((start, i))
            start = i
        elif not here and start is not None:
            if i - 1 > start:
                out.append((start, i - 1))
            start = None
    return out


def curvature_steps(al, s0: float, s1: float) -> list:
    """The alignment's segment ends strictly inside (s0, s1) where its
    curvature steps (a PC, a PT, a curve into one of another radius): not
    a join of two tangents, or of two curves alike."""
    return [b for b in al.seg_breaks(s0, s1)
            if al.curvature(b, 1.0) != al.curvature(b, -1.0)]


def at_break(al, s: float) -> bool:
    """Whether station s is one of curvature_steps, within STATION_TOL_FT."""
    return any(abs(s - b) <= STATION_TOL_FT
               for b in curvature_steps(al, s - 1.0, s + 1.0))


def path_rings(c, al, ss: list, bs: list, tread: bool = False, own=None) -> list:
    """[[ring per station] per path course] over one stretch of a band
    (with `tread`, per tread course): each section's own
    (section.Section.path), but at a step in the
    alignment's curvature the stretch starts or ends on (a PC, a PT;
    curvature_steps), the ring on the
    stretch's own side (path.surface's `toward`). The road's curvature
    steps there, and with it the path's grade along its own length and
    theta: a ring read across the step (the section's, its chord over
    s +/- h solved with both curvatures) is neither side's, and the bay's
    blend from it misses PathLength * Width * Thickness by 1e-4 and more
    (a 3 % path on a 7 % road at R 500, 33 ft out).

    With `own` (own.Own), `al` is its own alignment, `bs` its own sections
    (own.OwnSection) and the one-sided ring own.own_surface's: the paved
    courses are centred on that alignment (cos theta 1), but the tread's
    centre is off it, and its chord across a PC, a PT or a reverse-curve
    join misses by some 3e-6 on a graded curve."""
    from bimforge.author.corridor import own as own_mod
    from bimforge.author.corridor.path import course_rings, surface, tread_rings
    p = c.path

    def rings_of(sec):
        sec = sec if own is not None else sec.path
        return sec.tread_courses if tread else sec.courses

    count = len(p.equestrian.courses) if tread else len(p.courses)
    out = [[rings_of(sec)[k] for sec in bs] for k in range(count)]
    for i, toward in ((0, 1.0), (len(ss) - 1, -1.0)):
        if at_break(al, ss[i]):
            sf = (surface(c, ss[i], toward=toward) if own is None
                  else own_mod.own_surface(p, own, ss[i], toward=toward))
            one = tread_rings(p.equestrian, sf) if tread else course_rings(p, sf)
            for k, rings in enumerate(out):
                rings[i] = one[k]
    return out


def one_sided_ends(bs: list, solve, al, has=None) -> list:
    """`bs` (one band's sections) with its first and last section solved
    again on the band's own side where it stands at a step in the
    alignment's curvature and carries the path (`has(sec)`; on an own
    stretch every section does): `solve(sec, toward)`, toward +1 at the
    first, -1 at the last. path_rings takes the path's courses' end rings
    so, one-sided; the earthwork's line under them then meets them (G.2).

    A known limit: inside a band the fill is one body across the step, and
    its line is the section's own there. So is a band's line where the
    path starts or ends inside the band at a PC or PT (its course's end
    ring is one-sided, the band's end is not there): the fill under the
    path's first or last bay can sit up to the step's few thousandths of a
    foot off the course. Both are left for a roadmap row."""
    out = list(bs)
    for i, toward in ((0, 1.0), (len(bs) - 1, -1.0)):
        sec = bs[i]
        if (has is None or has(sec)) and at_break(al, sec.s):
            out[i] = solve(sec, toward)
    return out


def add_courses(model, courses, label: str, al, prof, ctx, ss: list, rings: list,
                part: dict, log) -> None:
    """One IfcCourse per course of `courses` (V1.2 C: the path's or the
    tread's) over stations `ss`, `rings[k]` course k's ring at each, one
    body named "<course> <label>" in road part `part`. Its exact volume and
    its centroid's line are loft.centroid_path's; the Volume formula is
    written where it holds and logged where it does not."""
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor.loft import StationLoft, centroid_path
    from bimforge.author.gate import FORMULA_TOLERANCE
    from bimforge.author.model import Element
    b0, b1 = ss[0], ss[-1]
    for k, course in enumerate(courses):
        name = f"{course.name} {label}"
        lofts = [StationLoft(name, al, prof, ctx, ss, rings[k], ifc="IfcCourse",
                             layer=LAYER)]
        centroid = centroid_path(lofts)
        vol = centroid.volume_cf
        aea = lofts[0].average_end_area_cf
        shape, volume = dims.course_volume(vol, centroid.path_ft,
                                           lofts[0].widths_ft, course.thickness)
        if len(volume) == 2:
            log(f"road-corridor: {name}: Volume formula withheld: PathLength * "
                f"Width * Thickness is not its exact volume within "
                f"{FORMULA_TOLERANCE:g}")
        model.add(Element(
            name, ifc_class="IfcCourse", geometry=lofts,
            predefined_type=course.type, type_name=course.name,
            material=course.name, layer=LAYER, body="solids",
            spatial_part=part, family_class=dims.COURSE,
            dimensions={"Thickness": course.thickness, **shape,
                        "Offset": centroid.offset_ft,
                        "PathLength": centroid.path_ft, **dims.stations(b0, b1)},
            quantities={"length_ft": b1 - b0, "volume_cf": vol},
            standard_qto={"Qto_CourseBaseQuantities": {
                "Length": ("length", b1 - b0, dims.LENGTH),
                "Width": ("length", lofts[0].mean_width_ft),
                "Thickness": ("length", course.thickness),
                "Volume": volume}}))
        model.stated_quantities.append(
            (f"{name}: exact volume vs average end area", vol, aea,
             AEA_TOL * max(aea, 1.0)))


def add_path_courses(model, c, al, prof, ctx, ss: list, bs: list, part: dict,
                     log, tread: bool = False, own=None) -> None:
    """The path's courses over one stretch of a band: stations `ss`, their
    sections `bs`, each course one body under the paved width (path_rings);
    with `tread` the equestrian tread's, under the tread's width, as the
    paved courses are; with `own` (own.Own) on that own stretch, `al` and
    `prof` its own and `bs` its own sections, named "path <n>" or "tread
    <n>". add_courses writes each; the formula is withheld where the bays'
    blend cannot follow theta (a separation row's kink inside the
    stretch)."""
    from bimforge.author.alignment import sta
    where = "tread" if tread else "path"
    if own is not None:
        where = f"{where} {own.index}"
    add_courses(model, c.path.equestrian.courses if tread else c.path.courses,
                f"{where} STA {sta(ss[0])} to {sta(ss[-1])}", al, prof, ctx, ss,
                path_rings(c, al, ss, bs, tread=tread, own=own), part, log)


def earthwork_elements(c, tag: str, ss: list, bs: list, cut: list, fill: list,
                       cut_d: float, fill_d: float, segment: dict, host) -> list:
    """The band's cut and fill elements, "Cut <tag>" and "Fill <tag>" (V1,
    V1.1's dimensions), from earthwork.strip's columns `cut` and `fill` and
    their deepest `cut_d` and `fill_d`, over the band's stations `ss` and
    sections `bs`: the road's, or (V1.2 C) an own stretch's on its own
    stations, `c` the corridor its slopes are read on (own.own_corridor).
    A cut voids `host`, the TERRAIN, where there is one."""
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor import earthwork
    from bimforge.author.corridor.params import SIDES
    from bimforge.author.model import Element
    b0, b1 = ss[0], ss[-1]
    # the band's mean width, weighted by length as a course's is
    width = dims.band_mean(ss, [sec.width() for sec in bs])
    cut_cf = sum(p.volume_cf for p in cut)
    fill_cf = sum(p.volume_cf for p in fill)
    out = []
    if cut:
        cut_dims = {"MaxDepth": cut_d,
                    "MeanDepth": mean_depth(cut_cf, cut),
                    "SlopeRatio": c.slopes.cut_ratio,
                    **dims.stations(b0, b1)}
        if c.slopes.rock is not None:
            # how far down the rock lies, the band's mean by length
            cut_dims["RockDepth"] = dims.band_mean(
                ss, [c.slopes.rock.depth_at(s) for s in ss])
        out.append(Element(
            f"Cut {tag}", ifc_class="IfcEarthworksCut",
            geometry=earthwork.merge(f"Cut {tag}", "cut", cut),
            predefined_type="CUT", layer=LAYER, body="solids",
            spatial_part=segment, voids=host,
            family_class=dims.CUT, dimensions=cut_dims,
            quantities={"length_ft": b1 - b0, "volume_cf": cut_cf},
            standard_qto={"Qto_EarthworksCutBaseQuantities": {
                "Length": ("length", b1 - b0, dims.LENGTH),
                "Width": ("length", width),
                "Depth": ("length", cut_d),
                "UndisturbedVolume": ("volume", cut_cf),
                "LooseVolume": ("volume", cut_cf * (1.0 + c.swell))}}))
    if fill:
        bank = fill_cf / (1.0 - c.shrink)
        # the steepest fill slope the band's sections take; none where
        # every fill side is a wall (SlopeRatio is optional)
        ratios = [sec.sides[side].ratio for sec in bs for side in SIDES
                  if sec.sides[side].kind == "fill"
                  and sec.sides[side].ratio is not None]
        fill_dims = {"MaxDepth": fill_d,
                     "MeanDepth": mean_depth(fill_cf, fill),
                     **dims.stations(b0, b1)}
        if ratios:
            fill_dims["SlopeRatio"] = min(ratios)
        out.append(Element(
            f"Fill {tag}", ifc_class="IfcEarthworksFill",
            geometry=earthwork.merge(f"Fill {tag}", "fill", fill),
            predefined_type="EMBANKMENT", layer=LAYER, body="solids",
            spatial_part=segment, family_class=dims.FILL,
            dimensions=fill_dims,
            quantities={"length_ft": b1 - b0, "volume_cf": fill_cf},
            standard_qto={"Qto_EarthworksFillBaseQuantities": {
                "Length": ("length", b1 - b0, dims.LENGTH),
                "Width": ("length", width),
                "Depth": ("length", fill_d),
                "CompactedVolume": ("volume", fill_cf),
                "LooseVolume": ("volume", bank * (1.0 + c.swell))}}))
    return out


def road_walls(c, side: str) -> list:
    """The wall gaps on `side` that bound the road's guardrail: listed walls,
    V1.1's automatic road walls, and a strip wall at the road's hinge
    (V1.2 C). A wall on the path's outer side, or one at the path's
    shoulder, is not the road's."""
    return [g for g in c.gaps if g.kind == "wall" and g.side == side
            and g.auto in (None, "fill", "cut", "strip-road")]


def lay_rails(c, runs: list) -> list:
    """The guardrail runs (corridor.guardrail.RailRun) of corridor `c`, from
    `runs`, each corridor run's sections (section.Section) by station: each
    side's guarded spans, run by run so none straddles a structure gap, and
    bridge rail at each structure gap's ends, tied into the side's walls.

    The rail face is the shoulder edge; its offsets (L2 from the edge of
    traveled way, L from the centreline) are read where each length of
    need is laid (guardrail.lay_out's `offsets`), so a shoulder widening
    elsewhere on the run changes no rail; one widening under a rail is
    refused (rail_element). An
    automatic cut wall's 10 ft shoulder widens over its 1 ft lead-ins, so a
    rail tying into one ends at the lead-in's far end, the shoulder edge not
    moving under it (rail_element)."""
    from bimforge.author.corridor import guardrail
    from bimforge.author.corridor.params import SIDES, WALL_TRANSITION_FT
    from bimforge.author.corridor.section import grade_edge
    out = []
    for side in SIDES:
        walls = [(g.start - WALL_TRANSITION_FT, g.end + WALL_TRANSITION_FT)
                 if g.auto == "cut" else (g.start, g.end)
                 for g in road_walls(c, side)]
        for secs in runs:
            s0, s1 = secs[0].s, secs[-1].s
            spans = guardrail.spans([sec.s for sec in secs],
                                    [sec.sides[side].guarded for sec in secs])

            def offsets(s, side=side):
                face = abs(grade_edge(c, s, side)[0])
                return face - c.etw(side, s), face

            out += guardrail.side_runs(side, spans, None, None,
                                       c.guard.speed_mph, [(s0, s1)],
                                       c.s_start, c.s_end, walls=walls,
                                       offsets=offsets)
    # side_runs drops empty runs; rail_element is never handed one
    return [r for r in out if r.length > guardrail.EDGE_TOL_FT]


def under_rail(c, rails: list, s: float) -> tuple:
    """The sides a rail of `rails` runs past at station s, its ends
    included, that take its widening there: not in a wall's 1 ft lead-in
    on that side (WALL_TRANSITION_FT), whose far end is the slope
    walls.find checked fits, and which turns into the wall as V1's does.
    The widening starts a foot further out (rail_stations)."""
    from bimforge.author.corridor.params import WALL_TRANSITION_FT
    lead = WALL_TRANSITION_FT + 1e-6

    def in_lead_in(side):
        return any(g.start - lead <= s < g.start - 1e-6
                   or g.end + 1e-6 < s <= g.end + lead
                   for g in road_walls(c, side))

    return tuple(sorted({r.side for r in rails
                         if r.start - 1e-6 <= s <= r.end + 1e-6
                         and not in_lead_in(r.side)}))


def rail_stations(c, rails: list, s0: float, s1: float) -> list:
    """The stations on [s0, s1] a section is cut at for `rails`: each rail's
    ends, and a foot past each wall lead-in under a rail, so the widening
    starts and stops at them."""
    from bimforge.author.corridor.params import SIDES, WALL_TRANSITION_FT
    out = [s for r in rails for s in (r.start, r.end)]
    for side in SIDES:
        for g in road_walls(c, side):
            for s in (g.start - 2 * WALL_TRANSITION_FT,
                      g.end + 2 * WALL_TRANSITION_FT):
                if any(r.side == g.side and r.start - 1e-6 <= s <= r.end + 1e-6
                       for r in rails):
                    out.append(s)
    return [s for s in out if s0 - 1e-6 <= s <= s1 + 1e-6]


def mean_depth(volume_cf: float, columns: list) -> float:
    """A band's mean cut or fill depth: its volume over the plan area under
    its columns (earthwork.plan_area_sf). Every column has plan area
    (earthwork.strip drops a triangle that has none), so a band with earthwork
    has some; MeanDepth is a required dimension, so none gives 0 rather
    than a division by zero."""
    from bimforge.author.corridor import earthwork
    area = earthwork.plan_area_sf(columns)
    return volume_cf / area if area > 0.0 else 0.0


def rail_name(rail) -> str:
    from bimforge.author.alignment import sta
    return f"Guardrail {rail.side} STA {sta(rail.start)} to {sta(rail.end)}"


def rail_element(rail, c, al, prof, ctx, segment):
    """`rail` (corridor.guardrail.RailRun) as an IfcRailing GUARDRAIL: the
    W-beam band at the shoulder edge, 31 in to the top of rail, a plumb
    SweptSection along the alignment and profile, raised by the edge's
    height off the profile grade line (its camber, at the corridor's
    stations, linear between them as superelevation is). Posts, terminals,
    AGTs and anchors are counted (BIMForge_Guardrail), not modelled; its
    class, BIMForge_Dimensions and Length formula are corridor.dimensions'.
    A rail
    is one section, so a shoulder edge moving sideways under it (a width
    transition) is refused."""
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor import guardrail
    from bimforge.author.corridor.section import grade_edge
    from bimforge.author.model import Element
    from bimforge.author.sweep import SweptSection
    name = rail_name(rail)
    stations = c.stations(rail.start, rail.end)
    edges = [grade_edge(c, s, rail.side) for s in stations]
    faces = [abs(u) for u, _v in edges]
    if max(faces) - min(faces) > guardrail.EDGE_TOL_FT:
        raise ValueError(
            f"{name}: the shoulder edge moves {max(faces) - min(faces):.2f} ft "
            f"under the rail (a width transition); a rail is one section, so "
            f"end the transition outside the run")
    sweep = SweptSection(name, guardrail.band(rail.side, edges[0][0]), al,
                         rail.start, rail.end, profile=prof,
                         camber=[(s, v) for s, (_u, v) in zip(stations, edges)],
                         frame="plumb", ifc="IfcRailing", layer=LAYER, origin=ctx)
    return Element.from_geometry(
        name, sweep, ifc_class="IfcRailing", predefined_type="GUARDRAIL",
        type_name=guardrail.TYPE_NAME, typed_late=True,
        family_class=dims.GUARDRAIL, material="Steel", layer=LAYER,
        spatial_part=segment,
        quantities={"length_ft": rail.length},
        dimensions={"RailHeight": guardrail.RAIL_TOP_FT,
                    "PostSpacing": guardrail.POST_SPACING_FT,
                    **dims.stations(rail.start, rail.end)},
        psets={"BIMForge_Guardrail": {
            "PostCount": rail.posts, "StartTreatment": rail.start_end,
            "EndTreatment": rail.end_end, "Terminals": rail.terminals,
            "AGTTransitions": rail.agts, "Anchors": rail.anchors}},
        standard_qto={"Qto_RailingBaseQuantities": {
            "Length": ("length", rail.length, dims.LENGTH)}})


def _rail_warnings(rail, c) -> list:
    """What the build warns of for `rail`: a run held short of its minimum,
    a terminal held at the alignment's end."""
    from bimforge.author.alignment import sta
    from bimforge.author.corridor import guardrail
    from bimforge.author.corridor.guardrail import TERMINAL
    name = rail_name(rail)
    out = []
    if rail.below_minimum:
        out.append(f"road-corridor: guardrail {name}: {rail.length:.2f} ft "
                   f"between fixed ends, under the {guardrail.MIN_RUN_FT:g} ft "
                   f"minimum length of need (TSSM 3.6(1))")
    if rail.short_end:
        for s, kind in ((rail.start, rail.start_end), (rail.end, rail.end_end)):
            if kind != TERMINAL or min(abs(s - c.s_start), abs(s - c.s_end)) > 1e-6:
                continue
            out.append(f"road-corridor: guardrail {name}: its terminal at STA "
                       f"{sta(s)} is held at the alignment's end, with no room "
                       f"for its gating; its length of need may run past it")
    return out


def section_at(runs: list, s: float):
    """The section of `runs` (each corridor run's, by station) at station
    s, within STATION_TOL_FT, or None."""
    return next((sec for secs in runs for sec in secs
                 if abs(sec.s - s) <= STATION_TOL_FT), None)


def own_rail_element(c, o, g, al, prof, ctx, part: dict, tpart: dict):
    """The rail on own stretch `o`'s fill wall `g` (own stations) as an
    IfcRailing GUARDRAIL, as path_rail_element's beside the road: a
    PATH_RAIL_DEPTH_FT band from the wall's top, q on the inner side or o
    on the outer, back toward the paved path, lofted along the own
    alignment `al` and profile `prof` at its corridor's stations. With a
    tread, a wall on the outer side runs along it and takes the
    Equestrian rail, in the tread's part `tpart`; otherwise the Path rail,
    in the path's `part`."""
    from bimforge.author.alignment import sta
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor import own as own_mod
    from bimforge.author.corridor.frame import densify
    p = c.path
    oc = own_mod.own_corridor(c, o)
    stations = densify(al, prof, oc.stations(
        g.start, g.end, geometry_stations(al, prof, g.start, g.end)))
    # the outer side: the one the inner edge is not on (OwnSurface.inward)
    outer = (g.side == "L") != (own_mod.own_surface(p, o, g.start).inward > 0)
    if p.equestrian is not None and outer:
        height, kind, cls, where = (p.equestrian.rail_height, EQUESTRIAN_RAIL_TYPE,
                                    dims.EQUESTRIAN_RAIL, tpart)
    else:
        height, kind, cls, where = p.rail_height, PATH_RAIL_TYPE, dims.PATH_RAIL, part
    rings = []
    for t in stations:
        sf = own_mod.own_surface(p, o, t)
        base, sign = own_mod._start(sf, g.side)
        rings.append(_band(base, -sign, height, sf.cg, PATH_RAIL_DEPTH_FT))
    name = f"{kind} path {o.index} {g.side} STA {sta(g.start)} to {sta(g.end)}"
    return railing_element(name, al, prof, ctx, stations, rings, "GUARDRAIL", kind,
                           cls, height, where)


def add_own(model, c, o, ground, ctx, log, runs: list, host) -> list:
    """Own stretch `o` (corridor.own.Own) of corridor `c`'s path (V1.2 C):
    its walls (with walls: auto) and sections, its plan footprint checked
    against the road's, run by run, then band by band on its own
    stationing its courses and the tread's (path <n>, tread <n>), cut at
    its curvature steps as the path's are beside the road, its cut and
    fill (Cut path <n> ..., Fill path <n> ...), and the rails on its fill
    walls and its fence: all lofted along its own alignment and profile,
    so emit_alignments writes its IfcAlignment. They are in the path's and
    the tread's parts of the run `o` hands over from; its earthwork, by
    its own stations, is not in the road's mass haul. `runs` are the
    road's sections; returns its walls' rows (walls.WallRow) and its
    structure candidates (walls.StructureRow) on its own stations, their
    low points on its own centreline."""
    from bimforge.author.alignment import sta
    from bimforge.author.corridor import earthwork
    from bimforge.author.corridor import own as own_mod
    from bimforge.author.corridor import walls as auto_walls
    from bimforge.author.corridor.frame import survey_point
    p = c.path
    al, prof = o.alignment, o.profile

    def survey(t, u, v):
        return survey_point(al, prof, t, u, v)

    def ground_dz(t, u, v):
        n, e, z = survey(t, u, v)
        return ground.z(n, e) - z

    def road_survey(s, u, v):
        return survey_point(p.alignment, p.road_profile, s, u, v)

    oc = own_mod.own_corridor(c, o)
    if c.auto_walls:
        o, oc = own_mod.find_walls(c, oc, o, ground_dz)
    secs_runs = own_mod.own_sections(c, oc, o, ground_dz)
    # the road's sections along the stretch, where it is the road's alone
    # (path_at: False), each run's apart so no edge spans a structure gap
    lo, hi = o.start + own_mod.HANDOVER_FT, o.end - own_mod.HANDOVER_FT
    for secs in secs_runs:
        mine = own_mod.plan(survey, ground.z, secs, own=o)
        for road in runs:
            along = [sec for sec in road if lo - 1e-6 <= sec.s <= hi + 1e-6]
            if along:
                own_mod.check_footprints(
                    o, own_mod.plan(road_survey, ground.z, along), mine)
    r = run_of(runs, o.start, f"path.own[{o.entry}]")
    segment = _parts(r)[0]
    part, tpart = path_part(segment, r), tread_part(segment, r)
    eq = p.equestrian
    for secs in secs_runs:
        stations = [x.s for x in secs]
        for i0, i1 in bands(stations, 0.0, c.band):
            ss, bs = stations[i0:i1 + 1], secs[i0:i1 + 1]
            tag = f"path {o.index} STA {sta(ss[0])} to {sta(ss[-1])}"
            # cut where the own alignment's curvature steps: so does the
            # tread's theta (path_rings)
            for p0, p1 in path_runs(bs, curvature_steps(al, ss[0], ss[-1]),
                                    has=lambda sec: True):
                add_path_courses(model, c, al, prof, ctx, ss[p0:p1 + 1],
                                 bs[p0:p1 + 1], part, log, own=o)
                if eq is not None:
                    add_path_courses(model, c, al, prof, ctx, ss[p0:p1 + 1],
                                     bs[p0:p1 + 1], tpart, log, tread=True, own=o)
            cut, fill, cut_d, fill_d = [], [], 0.0, 0.0
            ends = one_sided_ends(bs, lambda sec, toward: own_mod.own_section(
                c, oc, o, sec.s, ground_dz, toward=toward), al)
            for a, b in zip(ends, ends[1:]):
                cp, fp, cd, fd = earthwork.strip(f"{tag} {sta(a.s)}", a, b, survey,
                                                 ground.z, ctx)
                cut += cp
                fill += fp
                cut_d, fill_d = max(cut_d, cd), max(fill_d, fd)
            for el in earthwork_elements(oc, tag, ss, ends, cut, fill, cut_d, fill_d,
                                         segment, host):
                model.add(el)
    for g in o.walls:
        if g.auto == "path-fill":
            model.add(own_rail_element(c, o, g, al, prof, ctx, part, tpart))
    if eq is not None and eq.fence:
        # over each own run: it stops at the stretch's own gaps
        for secs in secs_runs:
            model.add(fence_element(c, al, prof, ctx, [x.s for x in secs],
                                    [x.surface for x in secs], tpart,
                                    label=f"path {o.index} "))
    every = [x for secs in secs_runs for x in secs]
    rows = own_mod.wall_rows(c, oc, o, ground_dz, secs=every)
    return rows, auto_walls.structures(rows, [x.s for x in every],
                                       lambda t: ground.z(*survey(t, 0.0, 0.0)[:2]))


@facility_default("road")
def build(params: dict, ctx) -> "StructureModel":
    from bimforge.author.alignment import sta
    from bimforge.author.corridor import dimensions as dims
    from bimforge.author.corridor import earthwork, guardrail, masshaul
    from bimforge.author.corridor import walls as auto_walls
    from bimforge.author.corridor.frame import densify, survey_point
    from bimforge.author.corridor.ground import from_params
    from bimforge.author.corridor.loft import StationLoft, pappus
    from bimforge.author.corridor.params import SIDES, parse
    from bimforge.author.corridor.section import NoDaylight, kind_changes, resolve
    from bimforge.author.model import Element, StructureModel
    from bimforge.author.placement import family_line

    missing = [k for k in REQUIRED if params.get(k) is None]
    if missing:
        raise ValueError(f"road-corridor params missing {missing}")
    al, prof = family_line(params, "ML")
    if prof is not None:
        prof.check_span(al.s_start, al.s_end, "road-corridor")
    c = parse(params, al.s_start, al.s_end, alignment=al, profile=prof)
    model = StructureModel("road-corridor", ctx)
    def log(msg):
        print(msg, file=sys.stderr)

    before = len(model.elements)
    ground = from_params(params["ground"], al, ctx, ground_reach(c), model,
                         log=log, terrain=params.get("terrain"))
    divide = per_component(c, ground)
    # a cut is ground taken out of the TERRAIN (emit_ifc #364), when there
    # is one to void and a schema with IfcEarthworksCut to void it with
    from bimforge.author.spatial import schema_has_facilities
    host = (_terrain(model, before) if schema_has_facilities(ctx.schema)
            else None)

    def survey(s, u, v):
        return survey_point(al, prof, s, u, v)

    def ground_dz(s, u, v):
        n, e, z = survey(s, u, v)
        return ground.z(n, e) - z

    def run_stations(s0, s1):
        return densify(al, prof, c.stations(
            s0, s1, geometry_stations(al, prof, s0, s1)))

    if c.auto_walls:
        # V1.1: a wall wherever a side's slope cannot fit, found on the
        # stations the corridor cuts, then added as wall gaps. `c` changes
        # here, so run_stations below also cuts each wall's ends and the
        # foot outside them (params.Corridor.stations)
        c = c.with_walls([g for s0, s1 in c.runs()
                          for g in auto_walls.find(c, run_stations(s0, s1),
                                                   ground_dz)])
    def first_pass(c):
        """Each corridor run's sections, with a section where a side turns."""
        runs = []
        for s0, s1 in c.runs():
            stations = run_stations(s0, s1)
            secs = [resolve(c, s, ground_dz) for s in stations]
            # a section where a side turns between cut and fill
            # (section.kind_changes), unless a station is already that close
            # or it falls in an automatic wall's lead-in: walls.find checked
            # only the lead-in's far end, and the slope inside it may not fit
            turns = [t for a, b in zip(secs, secs[1:])
                     for t in kind_changes(c, a, b, ground_dz)
                     if min(t - a.s, b.s - t) > TURN_GAP_FT
                     and not _in_lead_in(c, t)]
            if turns:
                stations = merge_stations(stations, turns)
                known = {sec.s: sec for sec in secs}
                secs = [known.get(s) or resolve(c, s, ground_dz) for s in stations]
            runs.append(secs)
        return runs

    def with_rail_stations(c, runs, rails):
        """Each run's stations, with rail_stations added."""
        out = []
        for secs in runs:
            have = [sec.s for sec in secs]
            out.append(merge_stations(have, rail_stations(c, rails, have[0],
                                                          have[-1])))
        return out

    def second_pass(c, runs, rails):
        """`runs` with every section a rail runs past resolved again with
        the widening behind it, and one at each rail_stations station.

        The widening is full from the section at a rail's end (or a foot
        past a wall's lead-in): beyond it, it tapers to nothing over the
        station interval to the next section, lofted point to point."""
        out = []
        for secs, stations in zip(runs, with_rail_stations(c, runs, rails)):
            known = {sec.s: sec for sec in secs}
            done = []
            for s in stations:
                sides = under_rail(c, rails, s)
                if not sides and s in known:
                    done.append(known[s])
                    continue
                try:
                    done.append(resolve(c, s, ground_dz, rail=sides))
                except NoDaylight as exc:
                    # with walls: auto, walls.find has placed a wall
                    # wherever the widening does not fit (below)
                    raise ValueError(
                        f"guardrail: the widening behind the rail at {sta(s)} "
                        f"pushes the slope out: {exc}; list a wall gap there, "
                        f"widen footprint_ft, or set walls: auto") from None
            out.append(done)
        return out

    hauls, haul_elements, every = [], [], []
    runs = first_pass(c)
    rails = []
    if c.guard is not None:
        # V1.1: rail from the guarded spans and at the structure gaps, then
        # every section a rail runs past again, with the widening behind
        # it, and one at each rail end, so the widening starts and stops
        # there. The guarded flags are read at the subgrade hinge, which
        # the widening does not move. Under walls: auto, a slope the
        # widening pushes past the footprint takes a wall (walls.find with
        # the rail), the rail is laid again to tie into it, and so on until
        # no wall is added
        for _round in range(RAIL_WALL_ROUNDS + 1):
            rails = lay_rails(c, runs)
            if not c.auto_walls:
                break
            new = [g for secs, stations in zip(runs, with_rail_stations(c, runs, rails))
                   for g in auto_walls.find(
                       c, stations, ground_dz,
                       rail=lambda s, side: side in under_rail(c, rails, s))]
            if not new:
                break
            if _round == RAIL_WALL_ROUNDS:
                raise ValueError(
                    f"guardrail: walls: auto still adds a {new[0].auto} wall on "
                    f"the {new[0].side} side at {sta(new[0].start)} to "
                    f"{sta(new[0].end)} behind the rail after "
                    f"{RAIL_WALL_ROUNDS} rounds; list a wall gap there")
            c = c.with_walls(new)
            runs = first_pass(c)
        runs = second_pass(c, runs, rails)
    for r, secs in enumerate(runs, start=1):
        segment, parts = _parts(r)
        stations = [sec.s for sec in secs]
        every.extend(secs)
        for i0, i1 in bands(stations, al.s_start, c.band):
            b0, b1 = stations[i0], stations[i1]
            ss, bs = stations[i0:i1 + 1], secs[i0:i1 + 1]
            tag = f"STA {sta(b0)} to {sta(b1)}"
            for k, course in enumerate(c.courses):
                for j, comp in enumerate(c.components):
                    name = f"{course.name} {comp.name} {tag}"
                    if j == 0:
                        # the two sides meet at the crown: one body, so
                        # the element's bodies do not touch
                        rings = [[across_crown(sec.courses[k, j, "L"],
                                               sec.courses[k, j, "R"])
                                  for sec in bs]]
                        names = [name]
                    else:
                        rings = [[sec.courses[k, j, side] for sec in bs]
                                 for side in SIDES]
                        names = [f"{name} {side}" for side in SIDES]
                    lofts = [StationLoft(n, al, prof, ctx, ss, rs,
                                         ifc="IfcCourse", layer=LAYER)
                             for n, rs in zip(names, rings)]
                    # the bodies' exact volume and their combined
                    # centroid's path (loft.pappus); the Volume formula
                    # only where that path box is the volume
                    centroid = pappus(lofts)
                    vol = centroid.volume_cf
                    aea = sum(lf.average_end_area_cf for lf in lofts)
                    shape, volume = dims.course_volume(
                        vol, centroid.path_ft,
                        [sum(ws) for ws in zip(*(lf.widths_ft for lf in lofts))],
                        course.thickness)
                    model.add(Element(
                        name, ifc_class="IfcCourse", geometry=lofts,
                        predefined_type=course.type, type_name=course.name,
                        material=course.name, layer=LAYER, body="solids",
                        spatial_part=parts[comp.kind], family_class=dims.COURSE,
                        dimensions={"Thickness": course.thickness, **shape,
                                    "Offset": centroid.offset_ft,
                                    "PathLength": centroid.path_ft,
                                    **dims.stations(b0, b1)},
                        quantities={"length_ft": b1 - b0, "volume_cf": vol},
                        standard_qto={"Qto_CourseBaseQuantities": {
                            "Length": ("length", b1 - b0, dims.LENGTH),
                            "Width": ("length", sum(lf.mean_width_ft for lf in lofts)),
                            "Thickness": ("length", course.thickness),
                            "Volume": volume}}))
                    # the exact volume (loft.pappus) against a figure that
                    # does not read it; the mesh is held to the exact
                    # volume by the pre gate's arc-faceting check, and the
                    # post gate's exact-sweep leg sums the same exact figure
                    model.stated_quantities.append(
                        (f"{name}: exact volume vs average end area", vol, aea,
                         AEA_TOL * max(aea, 1.0)))
            if c.path is not None:
                # cut where the alignment's curvature steps as well: so
                # does theta
                for p0, p1 in path_runs(bs, curvature_steps(al, b0, b1)):
                    add_path_courses(model, c, al, prof, ctx, ss[p0:p1 + 1],
                                     bs[p0:p1 + 1], path_part(segment, r), log)
                    if c.path.equestrian is not None:
                        add_path_courses(model, c, al, prof, ctx, ss[p0:p1 + 1],
                                         bs[p0:p1 + 1], tread_part(segment, r), log,
                                         tread=True)
            cut, fill, cut_d, fill_d = [], [], 0.0, 0.0
            # the band's end sections as its path's courses take them
            ends = one_sided_ends(bs, lambda sec, toward: resolve(
                c, sec.s, ground_dz, rail=under_rail(c, rails, sec.s),
                toward=toward), al, has=lambda sec: sec.path is not None)
            for a, b in zip(ends, ends[1:]):
                cp, fp, cd, fd = earthwork.strip(f"{tag} {sta(a.s)}", a, b,
                                                 survey, ground.z, ctx,
                                                 per_component=divide)
                cut += cp
                fill += fp
                cut_d, fill_d = max(cut_d, cd), max(fill_d, fd)
            # its width and slopes read from the sections its body was
            # built from
            els = [model.add(el) for el in earthwork_elements(
                c, tag, ss, ends, cut, fill, cut_d, fill_d, segment, host)]
            cut_cf = sum(p.volume_cf for p in cut)
            fill_cf = sum(p.volume_cf for p in fill)
            hauls.append((b0, b1, cut_cf, fill_cf))
            haul_elements.append(els)
    # after every run's courses and earthwork, so their order is V1's
    for rail in rails:
        r = run_of(runs, rail.start, rail_name(rail))
        model.add(rail_element(rail, c, al, prof, ctx, _parts(r)[0]))
        for msg in _rail_warnings(rail, c):
            log(msg)
    if c.path is not None:
        for g in path_rail_walls(c):
            r = run_of(runs, g.start, path_rail_name(c, g))
            model.add(path_rail_element(g, c, al, prof, ctx, _parts(r)[0], r))
        eq = c.path.equestrian
        if eq is not None and eq.fence:
            # over the tread's stations, one per stretch of sections that
            # carry the path: it stops at road and path gaps
            for r, secs in enumerate(runs, start=1):
                for i0, i1 in path_runs(secs):
                    model.add(fence_element(
                        c, al, prof, ctx, [x.s for x in secs[i0:i1 + 1]],
                        [x.path.surface for x in secs[i0:i1 + 1]],
                        tread_part(_parts(r)[0], r)))
    own_rows, own_structures = [], []
    if c.path is not None:
        from bimforge.author.corridor import own as own_mod
        for o in c.path.own:
            # the beside sections at both ends (stations_extra cuts them)
            ends = [section_at(runs, s) or resolve(c, s, ground_dz,
                                                   rail=under_rail(c, rails, s))
                    for s in (o.start, o.end)]
            own_mod.check_handover(o, *ends)
            got, candidates = add_own(model, c, o, ground, ctx, log, runs, host)
            own_rows += got
            own_structures += candidates
    model.mass_haul = masshaul.mass_haul(hauls, c.shrink)
    for els, row in zip(haul_elements, model.mass_haul):
        for el in els:
            # stations as BIMForge_LinearReference writes them: lengths,
            # with their texts; the ordinate a volume (the CSV keeps CY)
            el.psets["BIMForge_MassHaul"] = {
                "StartStation": ("length", row.start),
                "EndStation": ("length", row.station),
                "StartStationText": sta(row.start),
                "EndStationText": sta(row.station),
                "CumulativeVolume": ("volume",
                                     row.cumulative_cy * masshaul.CF_PER_CY)}
    wall_rows = []
    if c.auto_walls:
        # outputs.walls and outputs.structures (the registry writes them);
        # a structure candidate's low point is the lowest ground on the
        # centreline among the stations cut
        rows = wall_rows = auto_walls.rows(c, every, ground_dz)
        # an own stretch's walls and structure candidates too, on its own
        # stations (location "own <n>"), after the road's
        model.tables["walls"] = auto_walls.walls_csv(rows + own_rows)
        model.tables["structures"] = auto_walls.structures_csv(
            auto_walls.structures(rows, sorted(sec.s for sec in every),
                                  lambda s: ground.z(*survey(s, 0.0, 0.0)[:2]))
            + own_structures)
    if c.guard is not None:
        model.tables["guardrail"] = guardrail.to_csv(rails)
    if c.path is not None:
        from bimforge.author.corridor import path_checks
        model.tables["path"] = path_checks.path_csv(c, sorted(every, key=lambda x: x.s),
                                                    rails, wall_rows)
        model.tables["path_checks"] = path_checks.checks_csv(
            path_checks.checks(c, rails, wall_rows))
    return model

#: the corridor calculates against the ground, so build_from_spec hands it the
#: spec's terrain: block (params["terrain"]) instead of adding the ground after
build.takes_terrain = True
