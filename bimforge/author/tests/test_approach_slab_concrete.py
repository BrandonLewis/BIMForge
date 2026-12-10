"""The B9 slab's shaped concrete (approach_slab_concrete) and the bars placed
in it: the seat end each abutment detail draws, X-1's overhang and haunch,
X-3's key, the end stagger; one closed solid a stage; every bar holding its
cover."""
import math

import pytest

from bimforge import caltrans
from bimforge.author.approach_slab_concrete import (DIAPHRAGM, GROUND, TOP,
                                                    SlabConcrete, seat_outline,
                                                    section_ok, spans)
from bimforge.author.approach_slab_rebar import (Opts, SlabGeom, db_ft,
                                                 hold_cover)
from bimforge.author.approach_slab_section import ApproachSlabSection
from bimforge.author.families import approach_slab as A
from bimforge.bim.ifc_mesh import mesh_topology

TABLE = caltrans.load_table("b9-structure-approach")
IN = 1.0 / 12.0
E1 = {"left": {"overhang_in": 9.0, "overhang_depth_in": 7.0, "wall_in": 12.0}}
BASE = {"name": "A", "slab_type": "type_n_30", "station": 100.0,
        "width_ft": 44.0, "abutment_type": "seat", "movement_rating_in": 1.0}


def _case(**over):
    return {**BASE, **over}


#: the slabs every detail is built on: each seat end, edge, joint and stagger
CASES = {
    "n_sealed": _case(),
    "n_jsa_skew": _case(movement_rating_in=3.0, skew_deg=20.0),
    "n_jsa_freeze_thaw": _case(movement_rating_in=4.0, freeze_thaw=True),
    "n_diaphragm": _case(abutment_type="diaphragm", movement_rating_in=None),
    "n_e1_e2_drill": _case(edges={"left": "E-1", "right": "E-2"}, wingwall_seat=E1,
                           longitudinal_joint={"offset_ft": -4.0, "stage1": "left",
                                               "alternative": "drill_bond"}),
    "n_e1_rod_stagger": _case(
        skew_deg=-15.0, length_ft=36.0, edges={"right": "E-1", "left": "E-2"},
        wingwall_seat={"right": {"overhang_in": 6.0, "overhang_depth_in": 9.0,
                                 "wall_in": 15.0}},
        longitudinal_joint={"offset_ft": 3.0, "stage1": "right",
                            "alternative": "threaded_rod"},
        end_stagger_lane_lines_ft=[-6.0, 6.0]),
    "r30_diaphragm_ext": _case(
        slab_type="type_r_30", abutment_type="diaphragm", movement_rating_in=None,
        paving_notch_in=12, notch_extension=True, skew_deg=25.0, width_ft=40.0,
        length_ft=32.0, approach="back", edges={"left": "E-2"},
        end_stagger_lane_lines_ft=[0.0],
        longitudinal_joint={"offset_ft": 6.0, "stage1": "right",
                            "alternative": "threaded_rod"}),
    "r30_9_ext": _case(slab_type="type_r_30", abutment_type="diaphragm",
                       movement_rating_in=None, paving_notch_in=9,
                       notch_extension=True, width_ft=36.0),
    "r30_seat_lap_bb": _case(
        slab_type="type_r_30", movement_rating_in=1.5, width_ft=40.0, skew_deg=40.0,
        transverse="bb", longitudinal_joint={"offset_ft": -2.0, "stage1": "left",
                                             "alternative": "lap",
                                             "bottom_lap_in": 36.0}),
    "r10_jsa": _case(slab_type="type_r_10", movement_rating_in=3.0, width_ft=36.0),
    "r10_seat_skew": _case(slab_type="type_r_10", width_ft=36.0, skew_deg=30.0),
    "r10_9_ext_skew": _case(slab_type="type_r_10", abutment_type="diaphragm",
                            movement_rating_in=None, paving_notch_in=9,
                            notch_extension=True, width_ft=36.0, skew_deg=15.0),
    "r10_12_ext_skew": _case(slab_type="type_r_10", abutment_type="diaphragm",
                             movement_rating_in=None, paving_notch_in=12,
                             notch_extension=True, width_ft=36.0, skew_deg=35.0),
    "eq_diaphragm_lap": _case(
        slab_type="type_eq_10", abutment_type="diaphragm", movement_rating_in=0.5,
        freeze_thaw=True, skew_deg=-10.0, width_ft=36.0,
        longitudinal_joint={"offset_ft": 0.0, "stage1": "left", "alternative": "lap",
                            "bottom_lap_in": 30.0}),
    "eq_jsa_bb": _case(slab_type="type_eq_10", movement_rating_in=3.0, width_ft=36.0,
                       transverse="bb", skew_deg=30.0),
}


def _slab(s):
    """The slab's concrete and its bars by group, in its frame."""
    sec = ApproachSlabSection(s["slab_type"], TABLE)
    L, W = A._slab_length(s, sec), float(s["width_ft"])
    sign = 1.0 if s.get("approach", "ahead") == "ahead" else -1.0
    k = sign * math.tan(math.radians(float(s.get("skew_deg", 0.0))))
    tie_key, ext_key, _rod = A._tie_key(s, sec)
    sides, joint = A._sides(s), A._joint(s)
    o = Opts(top_in=sec.cover("top", bool(s.get("freeze_thaw"))),
             ground_in=sec.cover("ground"),
             diaphragm_in=sec.cover("notch_extension_diaphragm"),
             transverse=s.get("transverse", "normal"), joint=joint,
             edge_zones={side: float(sec.edges[kind]["zone_in"]) / 12.0
                         for side, kind in sides.items()
                         if sec.edges[kind].get("zone_in")})
    conc = A._concrete(s, sec, tie_key, ext_key, L, W, k, sides, joint, o)
    g = SlabGeom(L, W, sec.thickness_ft, k, conc)
    return conc, A._slab_bars(s, sec, g, o, tie_key, ext_key)


@pytest.mark.parametrize("name", sorted(CASES))
def test_each_stage_is_one_closed_solid(name):
    conc, _bars = _slab(CASES[name])
    for _stage, verts, tris, vol, _plan in conc.shells():
        t = mesh_topology(verts, tris)
        assert t["closed"] and t["components"] == 1, t
        assert t["nonmanifold_edges"] == 0 and t["nonmanifold_vertices"] == 0
        assert vol > 0.0


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_bar_holds_its_cover(name):
    """Every bar but the drill-and-bond dowels (drawn into the existing
    concrete) lies in the shaped concrete, 2" under the top (2 1/2" in a
    Freeze-Thaw Area), 2" off the faces looking at BB or EB and 3" off every
    other: checked along each bar every inch, its radius reaching toward a
    face as its direction lets it."""
    conc, groups = _slab(CASES[name])
    bad = []
    for bars in groups.values():
        for b in bars:
            if b.mark == "tie_dowel":
                continue
            rb = db_ft(b.size) / 2.0
            for p, q in zip(b.pts, b.pts[1:]):
                d = [q[i] - p[i] for i in range(3)]
                L = math.sqrt(sum(c * c for c in d))
                t = tuple(c / L for c in d)
                # a bar across the roadway (normal to the lane lines or
                # parallel to BB) ends at the sides: its cover there is its
                # end's, which its span keeps
                across = abs(t[1]) > 0.3
                n = max(2, int(L / IN))
                for i in range(n + 1):
                    x = [p[j] + i / n * d[j] for j in range(3)]
                    if not conc.ok(*x, rb, along=t, ry=0.0 if across else None):
                        bad.append((b.mark, [round(c * 12, 2) for c in x]))
                        break
    assert not bad, bad[:5]


def _vol(conc, stage=None):
    return sum(v for st, _v, _t, v, _p in conc.shells() if stage in (None, st))


def test_the_joint_seal_assemblys_blockout_and_lip():
    """B9-1 MR > 2": the blockout 10" deep to 2'-1 1/2" (the slab's
    concrete, its ties in it), the end face at 1'-1 1/2" down "1'-0" Min" to
    the lip, 1:1 up to the soffit at 3'-1 1/2": 76 in2 more section than a
    plain end, along the 44 ft BB."""
    conc, _ = _slab(_case(movement_rating_in=3.0))
    lip = 17.0 * 7.0 + 7.0 * 7.0 / 2.0
    assert _vol(conc) == pytest.approx(30 * 44 * 1.25 + (lip - 13.5 * 5.0) / 144 * 44)


def test_a_type_r_seat_sits_on_its_lip():
    """B9-2's sealed joint: the end 3" down on the existing backwall, 1'-0"
    long, a 3" chamfer up to the soffit."""
    conc, _ = _slab(_case(slab_type="type_r_30", width_ft=40.0))
    assert _vol(conc) == pytest.approx(30 * 40 * 1.25 + (12 * 3 + 4.5) / 144 * 40)


@pytest.mark.parametrize("notch, ext, add_in2", [
    (12, False, 0.0), (9, False, -13.5 * 3.0), (9, True, -13.5 * 3.0 + 6 * 18.0),
    (12, True, 6 * 18.0)])
def test_a_type_r_slab_in_its_paving_notch(notch, ext, add_in2):
    """B9-3: the slab's end paving_notch_in deep to 1'-1 1/2", the
    extension 6" wide and 1'-6" deep under it; on a 15 deg skew the section
    runs 36 ft / cos 15 along BB."""
    s = _case(slab_type="type_r_10", abutment_type="diaphragm", movement_rating_in=None,
              paving_notch_in=notch, notch_extension=ext, width_ft=36.0, skew_deg=15.0)
    conc, _ = _slab(s)
    along_bb = 36.0 / math.cos(math.radians(15.0))
    assert _vol(conc) == pytest.approx(10 * 36 * 1.0 + add_in2 / 144 * along_bb)


def test_a_paving_notch_deeper_than_the_slab_is_refused():
    sec = ApproachSlabSection("type_r_10", TABLE)
    with pytest.raises(ValueError, match="deeper than"):
        seat_outline(sec, "diaphragm_12", 15)


def test_the_e1_overhang_and_haunch():
    """X-1: the overhang 9" wide to 7" deep, the haunch 2'-0" wide and
    4" + 1" deep, starting 2" past the 12" wingwall, the slab's length."""
    conc, _ = _slab(_case(edges={"left": "E-1"}, wingwall_seat=E1))
    overhang = 9.0 * (15.0 - 7.0)
    haunch = 24.0 * 5.0 / 2.0
    assert _vol(conc) == pytest.approx(30 * 44 * 1.25 + (haunch - overhang) / 144 * 30)


def test_every_bar_clears_the_haunch_square_to_its_slope():
    """X-1's haunch slopes across the roadway, 4" + 1" over 2'-0": a bar
    over it is nearer its soffit than its height above it says. With a 9"
    overhang, 7" deep, on a 10" wall, the haunch runs from 9 + 10 + 2 = 21"
    inside the left edge (5" down) to 45" (flush): every bar there keeps 3"
    clear, measured square to that slope."""
    seat = {"left": {"overhang_in": 9.0, "overhang_depth_in": 7.0,
                     "wall_in": 10.0}}
    _conc, groups = _slab(_case(edges={"left": "E-1"}, wingwall_seat=seat))
    y0, z0 = 22.0 - 21.0 * IN, -5.0 * IN          # the deep end
    y1, z1 = 22.0 - 45.0 * IN, 0.0                # the flush end
    ly, lz = y1 - y0, z1 - z0
    Ls = math.hypot(ly, lz)
    worst = None
    for bars in groups.values():
        for b in bars:
            if b.mark == "tie_dowel":          # drawn into the seat
                continue
            rb = db_ft(b.size) / 2.0
            for p, q in zip(b.pts, b.pts[1:]):
                n = max(2, int(math.dist(p, q) / (0.25 * IN)))
                for i in range(n + 1):
                    y = p[1] + (q[1] - p[1]) * i / n
                    z = p[2] + (q[2] - p[2]) * i / n
                    t = ((y - y0) * ly + (z - z0) * lz) / Ls ** 2
                    if not 0.0 <= t <= 1.0:
                        continue
                    # above the slope: its square distance less the radius
                    clear = ((y - y0) * lz - (z - z0) * ly) / Ls - rb
                    if worst is None or clear < worst[0]:
                        worst = (clear, b.mark)
    assert worst is not None
    assert worst[0] >= 3.0 * IN - 1e-6, (round(worst[0] * 12, 3), worst[1])


def test_a_long_bar_keeps_3_in_clear_of_the_joint():
    """X-3's "3" Typ" off the joint, held as the 3" ground cover: a #10's
    axis 3" + 1.27"/2 = 3.635" off it each side, not 3" (2.365" clear)."""
    from types import SimpleNamespace
    from bimforge.author.approach_slab_rebar import long_spans
    o = Opts(top_in=2.0, ground_in=3.0, diaphragm_in=2.0,
             joint={"offset_ft": -4.0, "stage1": "left",
                    "alternative": "drill_bond"})
    rb = db_ft(10) / 2.0
    (_a, b), (c, _d) = long_spans(SimpleNamespace(W=44.0), o, 3.0 * IN, rb)
    assert -4.0 - b == pytest.approx((3.0 + 1.27 / 2) * IN)
    assert c + 4.0 == pytest.approx((3.0 + 1.27 / 2) * IN)


def test_the_key_is_the_second_stages():
    """X-3: the 1 1/2" x 3 1/2" key at mid-depth, recessed in the first
    stage, filled by the second; the two stages make the slab."""
    s = _case(longitudinal_joint={"offset_ft": -4.0, "stage1": "left",
                                  "alternative": "drill_bond"})
    conc, _ = _slab(s)
    key = 1.5 * 3.5 / 144 * 30
    assert _vol(conc, 1) == pytest.approx(26 * 30 * 1.25 - key)
    assert _vol(conc, 2) == pytest.approx(18 * 30 * 1.25 + key)
    lap = _case(longitudinal_joint={"offset_ft": -4.0, "stage1": "left",
                                    "alternative": "lap", "bottom_lap_in": 30.0})
    conc, _ = _slab(lap)
    assert _vol(conc, 1) == pytest.approx(26 * 30 * 1.25)    # a lap has no key


def test_the_end_stagger_squares_each_lane_groups_end():
    """END STAGGER DETAIL: each group of lanes ends square to the lane lines
    at its shortest, 30'-0" Min."""
    conc = SlabConcrete([(0.0, 1.25), (0.0, 0.0)], 30.0, 40.0, 1.25,
                        math.tan(math.radians(25.0)), stagger=[0.0])
    dk = 20.0 * math.tan(math.radians(25.0))
    assert conc.plan_area() == pytest.approx(2 * (30.0 + dk / 2) * 20.0)
    assert _vol(conc) == pytest.approx(conc.plan_area() * 1.25)


def test_a_bar_exactly_at_its_cover_holds_it_and_a_corner_takes_the_lesser():
    ring = [(0.0, 1.0, DIAPHRAGM), (0.0, 0.0, GROUND), (2.0, 0.0, GROUND), (2.0, 1.0, TOP)]
    req = lambda c, nu, nz: {DIAPHRAGM: 2 * IN, GROUND: 3 * IN, TOP: 2 * IN}[c]
    assert section_ok(ring, 0.5, 3 * IN, req)
    assert not section_ok(ring, 0.5, 3 * IN - 1e-4, req)
    assert spans(ring, 3 * IN, req) == [(pytest.approx(2 * IN), pytest.approx(2.0 - 3 * IN))]
    # a re-entrant corner: the lesser of its two faces' covers
    notch = [(0.0, 1.0, DIAPHRAGM), (0.0, 0.5, GROUND), (0.5, 0.5, DIAPHRAGM),
             (0.5, 0.0, GROUND), (2.0, 0.0, GROUND), (2.0, 1.0, TOP)]
    off = 2.5 * IN / math.sqrt(2.0)
    assert section_ok(notch, 0.5 + off, 0.5 + off, req)


def test_a_drawn_tie_moves_in_the_least():
    """B9-1's sealed joint U, drawn 2" off the end face and 2 1/2" up: its
    upright leg moves to 3" clear of the end face, its bottom leg to 3" clear
    of the soffit; its top leg, already 2" clear of the top, stays."""
    sec = ApproachSlabSection("type_n_30", TABLE)
    conc = SlabConcrete([(0.0, 1.25), (0.0, 0.0)], 30.0, 44.0, 1.25, 0.0)
    ring = conc.section_at(0.0)
    u = next(e for e in sec.tie_bars("seat_sealed") if e["mark"] == "tie_u")
    held = hold_cover([(a * IN, b * IN) for a, b in u["pts"]], db_ft(5) / 2, ring, conc)
    assert [(round(a * 12, 4), round(b * 12, 4)) for a, b in held] == [
        (32.0, 12.5), (3.3125, 12.5), (3.3125, 3.3125), (32.0, 3.3125)]


def test_the_notch_extensions_bars_hold_both_faces():
    """B9-2's two #5 in the 6" extension, drawn 8" off the end face: 2 3/16"
    clear of the existing diaphragm's face, 3 3/16" of the earth's."""
    conc, groups = _slab(CASES["r30_9_ext"])
    notch = [b for b in groups["slab reinforcing ties"] if b.mark == "tie_notch"]
    assert len(notch) == 2
    for b in notch:
        assert b.pts[0][0] * 12 == pytest.approx(8.0)
