import math
import uuid
from collections import Counter

import pytest

from bimforge import caltrans
from bimforge.author.approach_slab_rebar import fit_bend_r, standard_bend_r
from bimforge.author.families.approach_slab import build
from bimforge.author.gate import run_pre
from bimforge.author.model import Element
from bimforge.author.primitives import bar_stations
from bimforge.author.project import ProjectContext

CTX = ProjectContext(name="b9", guid_ns=uuid.UUID(int=7))

TABLE = caltrans.load_table("b9-structure-approach")
#: X-1 as drawn: the overhang 9" ("9" Max"), 7" deep, on a 12" wingwall
E1 = {"left": {"overhang_in": 9.0, "overhang_depth_in": 7.0, "wall_in": 12.0}}
ALIGN = {"pob": {"station": 0.0, "northing": 0.0, "easting": 0.0},
         "run": [{"kind": "tangent", "bearing": "N 0-0-0 E", "length": 400.0}]}
C = 3.0 / 12.0                                   # the ground cover
E = 3.0 / 12.0                                   # the end face's cover
TP = 2.0 / 12.0                                  # the top's cover
R5, R10 = 0.625 / 24.0, 1.27 / 24.0              # #5, #10 radii, ft


def _params(**over):
    slab = {"name": "Abut 1", "slab_type": "type_n_30", "station": 100.0,
            "skew_deg": 0.0, "width_ft": 44.0, "approach": "ahead",
            "abutment_type": "seat", "movement_rating_in": 1.0,
            "joint": False, "drainage": False}
    slab.update(over)
    return {"alignment": ALIGN, "tables": TABLE, "slabs": [slab]}


def _bars(m, part=""):
    return [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"
            and part in e.name]


def _across(sp, rb=0.0, w=44.0):
    """The stations across a w ft slab of bars of radius rb."""
    return len(bar_stations(-w / 2 + C + rb, w / 2 - C - rb, sp))


def _along(sp, rb, L=30.0, end=E, far=C):
    """The stations along an unskewed L ft slab of bars of radius rb
    normal to the lane lines: spaced over the slab, held off the end face
    and the far end."""
    return sum(1 for x in bar_stations(0.0, L, sp)
               if end + rb - 1e-9 <= x <= L - far - rb + 1e-9)


def _verts(m, name):
    return [v for d in m.element(name).geometry for v in d["verts"]]


def _marks(m, group="slab reinforcing"):
    return Counter(e.name.split(f"approach {group} ")[1].rsplit(" ", 1)[0]
                   for e in m.elements if e.ifc_class == "IfcReinforcingBar"
                   and f"approach {group} " in e.name)


def test_missing_params_raises():
    with pytest.raises(ValueError, match="missing"):
        build({"tables": TABLE}, CTX)


def test_the_pack_carries_each_types_sheet():
    """Section A-A of each sheet: the slab's depth and mats, and B9-5's
    design span L1."""
    rows = TABLE["b9"]["types"]
    want = {"type_n_30": ("B9-1", 1.25, 24.5, 10, 6, 5, 6),
            "type_r_30": ("B9-2", 1.25, 24.5, 10, 6, 5, 6),
            "type_r_10": ("B9-3", 1.0, 7.83, 7, 6, 6, 12),
            "type_eq_10": ("B9-4", 1.0, 7.83, 7, 6, 6, 12)}
    for key, (sheet, t, span, bl, bls, bt, bts) in want.items():
        r = rows[key]
        assert (r["sheet"], r["thickness_ft"], r["design_span_ft"]) == (sheet, t, span)
        assert r["mats"]["bottom_long"] == {"size": bl, "spacing_in": bls}
        assert r["mats"]["bottom_tran"] == {"size": bt, "spacing_in": bts}
        assert r["mats"]["top_long"] == r["mats"]["top_tran"] == {
            "size": 5, "spacing_in": 18}


def test_slab_concrete_volume():
    m = build(_params(), CTX)
    slab = m.element("Abut 1 approach slab type_n_30")
    assert slab.ifc_class == "IfcSlab"
    assert slab.quantities["volume_cf"] == pytest.approx(30.0 * 44.0 * 1.25)
    assert run_pre(m).passed


def test_the_slab_is_its_types_class():
    """X.6, M.1, M.2: the slab is typed late as its B9 sheet's class, with
    the sheet as its Reference and its dimensions."""
    m = build(_params(movement_rating_in=1.5), CTX)
    slab = m.element("Abut 1 approach slab type_n_30")
    assert slab.family_class == "approach-slab-b9-type-n-30"
    assert slab.type_name == "Structure approach slab Type N (30)"
    assert slab.typed_late and slab.volume_formula == "box"
    assert slab.psets == {"Pset_SlabCommon": {"Reference": "B9-1"}}
    assert slab.dimensions == {"DesignSpan": 24.5, "AbutmentType": "seat",
                               "MovementRating": pytest.approx(1.5 / 12.0)}
    eq = build(_params(slab_type="type_eq_10", abutment_type="diaphragm",
                       movement_rating_in=None), CTX)
    s = eq.element("Abut 1 approach slab type_eq_10")
    assert s.dimensions == {"DesignSpan": 7.83, "AbutmentType": "diaphragm"}


def test_slab_sits_in_the_model_frame_relative_to_the_base():
    """The soffit is an elevation and the corners survey (n, e): the slab
    lands at model z = E - base_h, its plan local to the project base with
    x east and y north (to_model, #156). On a N 0 E line an ahead slab at
    station 100 runs y 100..130 and spans x -22..22."""
    ctx = ProjectContext(name="b9", guid_ns=uuid.UUID(int=7),
                         base_e=6594000.0, base_n=1943000.0, base_h=300.0)
    p = _params(soffit_elev_ft=310.0)
    p["alignment"] = {**ALIGN, "pob": {"station": 0.0, "northing": 1943000.0,
                                       "easting": 6594000.0}}
    m = build(p, ctx)
    v = _verts(m, "Abut 1 approach slab type_n_30")
    xs, ys, zs = zip(*v)
    assert (min(zs), max(zs)) == (pytest.approx(10.0), pytest.approx(11.25))
    assert (min(xs), max(xs)) == (pytest.approx(-22.0), pytest.approx(22.0))
    assert (min(ys), max(ys)) == (pytest.approx(100.0), pytest.approx(130.0))
    # every bar of the mats lies in the slab's plan and depth (the ties
    # reach into the seat and backwall, drawn so)
    for b in _bars(m, "slab reinforcing ") + _bars(m, "bar chair"):
        if "ties" in b.name:
            continue
        for x, y, z in b.geometry.pts:
            assert -22.0 < x < 22.0 and 100.0 < y < 130.0, b.name
            assert 10.0 < z < 11.25, b.name
    assert run_pre(m).passed


def test_a_local_pob_with_a_real_base_is_refused():
    ctx = ProjectContext(name="b9", guid_ns=uuid.UUID(int=7),
                         base_e=6594000.0, base_n=1943000.0, base_h=300.0)
    with pytest.raises(ValueError, match=r"(?s)alignment pob .*State Plane"):
        build(_params(), ctx)


def test_skew_preserves_volume_and_shears_the_footprint():
    v = {}
    for skew in (0.0, 30.0):
        m = build(_params(skew_deg=skew), CTX)
        v[skew] = m.element("Abut 1 approach slab type_n_30").quantities["volume_cf"]
        seat = sorted({(round(x, 9), round(y, 9))
                       for x, y, _ in _verts(m, "Abut 1 approach slab type_n_30")},
                      key=lambda c: c[1])[:2]
        if skew:
            # the seat's two corners no longer share a station
            assert abs(seat[0][1] - seat[1][1]) == pytest.approx(
                44.0 * math.tan(math.radians(30.0)), abs=1e-6)
    assert v[30.0] == pytest.approx(v[0.0])


@pytest.mark.parametrize("over, message", [
    ({"width_ft": 0.0}, "width_ft must be positive"),
    ({"approach": "sideways"}, "ahead"),
    ({"skew_deg": 88.0}, "skew_deg"),
    ({"movement_rating_in": None}, "movement_rating_in"),
    ({"abutment_type": "Seat"}, "seat or diaphragm"),
    ({"abutment_type": "diaphragm", "movement_rating_in": 1.0}, "1/2"),
    ({"length_ft": 29.0}, "minimum"),
    ({"slab_type": "type_eq_10", "length_ft": 12.0}, "10 ft long"),
    ({"slab_type": "type_r_30", "abutment_type": "diaphragm",
      "movement_rating_in": None}, "paving_notch_in"),
    ({"edges": {"left": "E-1"}, "slab_type": "type_eq_10"}, "no Type E-1"),
    ({"edges": {"left": "E-1"}}, "wingwall_seat.left"),
    ({"edges": {"left": "E-2"}, "wingwall_seat": E1}, "edges.left is not E-1"),
    ({"edges": {"left": "E-3"}}, "E-1, E-2 or none"),
    ({"edges": {"left": "E-2"}, "detail_b": {"side": "right", "form": "plate",
                                             "end_ft": 20.0}}, "E-2"),
    ({"edges": {"left": "E-2"}, "detail_b": {"side": "left", "form": "plate"}},
     "end_ft"),
    ({"slab_type": "type_r_10", "end_stagger_lane_lines_ft": [0.0]},
     "end_stagger"),
    ({"longitudinal_joint": {"offset_ft": 0.0, "stage1": "left",
                             "alternative": "lap"}}, "bottom_lap_in"),
])
def test_a_slab_is_refused_by_name(over, message):
    with pytest.raises(ValueError, match=message):
        build(_params(**over), CTX)


def test_the_extreme_skew_is_still_built():
    assert build(_params(skew_deg=85.0), CTX).elements


def test_each_bar_is_its_own_element():
    """Model each bar: one IfcReinforcingBar a bar, its body the bar."""
    m = build(_params(), CTX)
    bars = _bars(m)
    assert len(bars) > 400
    for b in bars:
        assert b.quantities["count"] == 1
        assert b.layer == "S-REBAR" and b.description.startswith("#")
        assert b.quantities["length_ft"] == pytest.approx(b.geometry.length)
        assert b.quantities["weight_lb"] == pytest.approx(b.geometry.weight)
    assert run_pre(m).passed


def test_the_mats_are_spaced_and_cut_to_the_slab():
    """Section A-A on a 44 ft Type N: #10 @ 6 and #5 @ 18 along the lane
    lines across the width, each 3" plus its radius off the sides, the #5 @ 6
    and #5 @ 18 normal to them along the 30 ft; the long bars run from 3"
    off the end face to 3" off the far end, 3" over the soffit and 2" under
    the top."""
    m = build(_params(), CTX)
    marks = _marks(m)
    assert marks["bottom_long #10"] == _across(0.5, R10)
    assert marks["top_long #5"] == _across(1.5, R5)
    assert marks["bottom_tran #5"] == _along(0.5, R5)
    assert marks["top_tran #5"] == _along(1.5, R5)
    long = [b for b in _bars(m, "bottom_long")]
    assert {round(b.quantities["length_ft"], 9) for b in long} == {
        round(30.0 - E - C, 9)}
    assert {round(b.geometry.pts[0][2], 9) for b in long} == {round(C + R10, 9)}
    top = [b for b in _bars(m, "top_long")]
    assert {round(b.geometry.pts[0][2], 9) for b in top} == {round(1.25 - TP - R5, 9)}


def test_skew_cuts_the_transverse_bars_and_keeps_the_long_ones():
    """Normal to the lane lines, a transverse bar of a skewed slab is cut by
    its skewed ends: the acute corners take short bars, and none leaves the
    parallelogram. The long bars all keep one length, their cover held
    normal to the skewed ends: 2" and 3", each plus the reach of the bar's
    end, rb * sin(skew), stretched along the lane lines by 1/cos(skew)."""
    m0, m30 = build(_params(), CTX), build(_params(skew_deg=30.0), CTX)
    s30, c30 = math.sin(math.radians(30.0)), math.cos(math.radians(30.0))
    want = 30.0 - (E + C + 2 * R10 * s30) / c30
    lengths = {round(b.quantities["length_ft"], 9) for b in _bars(m30, "bottom_long")}
    assert lengths == {round(want, 9)}
    assert len(_bars(m30, "bottom_long")) == len(_bars(m0, "bottom_long"))
    k = math.tan(math.radians(30.0))
    root = math.sqrt(1.0 + k * k)
    for b in _bars(m30, "_tran"):
        for x, y, z in b.geometry.pts:
            # off BB: on N 0 E the slab's left is -x; the faces run with BB,
            # so their cover is measured normal to it
            a = (y - 100.0 + k * x) / root
            assert E + R5 - 1e-6 <= a <= 30.0 / root - C - R5 + 1e-6
            assert abs(x) <= 22.0 - C + 1e-6
    tran = [b.quantities["length_ft"] for b in _bars(m30, "bottom_tran")]
    assert min(tran) < 44.0 - 2 * C - 1.0 and max(tran) == pytest.approx(44.0 - 2 * C)
    # Note 4's option: parallel to BB, each the skewed width
    bb = build(_params(skew_deg=30.0, transverse="bb"), CTX)
    lengths = {round(b.quantities["length_ft"], 6) for b in _bars(bb, "bottom_tran")}
    assert lengths == {round((44.0 - 2 * C) / math.cos(math.radians(30.0)), 6)}


def test_the_seat_ties_follow_the_movement_rating():
    """B9-1: MR <= 2" the sealed joint's #5 U @ 6 and dowels @ 12, the
    #5 Cont Tot 2; MR > 2" the joint seal assembly's two bars @ 9, its
    dowels @ 9 and #5 Cont Tot 4."""
    sealed = _marks(build(_params(movement_rating_in=2.0), CTX),
                    "slab reinforcing ties")
    jsa = _marks(build(_params(movement_rating_in=2.5), CTX),
                 "slab reinforcing ties")
    assert sealed == {"tie_u #5": _across(0.5, R5), "tie_dowel #5": _across(1.0, R5),
                      "tie_cont #5": 2}
    assert jsa == {"tie_hook #5": _across(0.75, R5), "tie_l #5": _across(0.75, R5),
                   "tie_dowel #5": _across(0.75, R5), "tie_cont #5": 4}


def test_a_ties_drawn_legs_and_bends_make_its_length():
    """The 2'-6" U, drawn 2" off the end face and 2 1/2" up, held to the
    cover: its upright leg 3" clear of the end face (its axis 3 5/16" off),
    its bottom leg 3" clear of the soffit, so its legs, their free ends where
    drawn, are 2'-5" out to out on a 9 3/16" upright, less the bend deduction of its two 90 deg
    bends at 3.5 db (ACI 318: 6 db inside)."""
    m = build(_params(), CTX)
    (u,) = {round(b.quantities["length_ft"], 9) for b in _bars(m, "tie_u")}
    corner = _bars(m, "tie_u")[0].geometry.pts[2]
    assert corner[1] - 100.0 == pytest.approx((3.0 + 0.3125) / 12.0)
    assert corner[2] == pytest.approx((3.0 + 0.3125) / 12.0)
    r = standard_bend_r(5)
    legs = 32.0 - 3.3125
    assert u == pytest.approx((legs + (12.5 - 3.3125) + legs) / 12.0
                              - 2 * (2 * r - math.pi * r / 2))
    (d,) = {b.quantities["length_ft"] for b in _bars(m, "tie_dowel")}
    assert d == pytest.approx(2.0)               # "#5 x 2'-0""


def test_a_leg_too_short_for_two_bends_bends_on_its_half():
    """B9-3's 9" paving notch draws its U on a 3 3/4 in. leg: two standard
    #5 bends need 4 3/8, so each bends on half the leg."""
    pts = [(20 / 12, 0, 8.75 / 12), (2 / 12, 0, 8.75 / 12),
           (2 / 12, 0, 5 / 12), (20 / 12, 0, 5 / 12)]
    assert fit_bend_r(pts, standard_bend_r(5)) == pytest.approx(
        0.999 * 3.75 / 12 / 2)
    assert fit_bend_r(pts[:2], 1.0) == 1.0


def test_normal_ties_run_normal_to_bb_and_stay_in_the_slab():
    """B9-1 Note 1: at MR > 2" the ties are normal to BB or EB; on a skew
    those the skew would push past the slab's side are left out."""
    m = build(_params(movement_rating_in=3.0, skew_deg=30.0), CTX)
    # BB's direction: on N 0 E the slab's left is -x, its seat tan(30) on
    bb = (-math.cos(math.radians(30.0)), math.sin(math.radians(30.0)))
    hooks = _bars(m, "tie_hook")
    assert hooks
    for b in hooks:
        (x0, y0, _), (x1, y1, _) = b.geometry.pts[:2]
        assert abs((x1 - x0) * bb[0] + (y1 - y0) * bb[1]) < 1e-9
        assert all(abs(x) <= 22.0 - C + 1e-9 for x, _, _ in b.geometry.pts)


def test_the_diaphragm_ties_and_their_hardware():
    """B9-1's diaphragm: the U @ 6, Cont Tot 2, and at each 3/4" rod @ 24
    its bolt, coupling nut, conduit, plate and nut, each its own element."""
    m = build(_params(abutment_type="diaphragm", movement_rating_in=None), CTX)
    assert _marks(m, "slab reinforcing ties") == {"tie_u #5": _across(0.5, R5),
                                                  "tie_cont #5": 2}
    n = _across(2.0)
    kinds = Counter((e.ifc_class, e.predefined_type, e.object_type)
                    for e in m.elements if e.layer == "S-STEEL")
    assert kinds == {("IfcMechanicalFastener", None, "TIE_ROD"): n,
                     ("IfcMechanicalFastener", "BOLT", None): n,
                     ("IfcMechanicalFastener", "COUPLER", None): n,
                     ("IfcDiscreteAccessory", None, "SLEEVE"): n,
                     ("IfcPlate", None, "ANCHOR_PLATE"): n,
                     ("IfcMechanicalFastener", None, "NUT"): n}
    sleeve = next(e for e in m.elements if e.object_type == "SLEEVE")
    assert sleeve.quantities["length_ft"] == pytest.approx(28.0 / 12.0)
    bolt = next(e for e in m.elements if e.predefined_type == "BOLT")
    assert bolt.quantities["length_ft"] == pytest.approx(8.0 / 12.0)
    assert run_pre(m).passed


@pytest.mark.parametrize("key, notch, ext, want", [
    ("type_r_30", 12, False, {"tie_u", "tie_bent", "tie_cont", "tie_dowel"}),
    ("type_r_30", 9, True, {"tie_u", "tie_bent", "tie_cont", "tie_dowel",
                            "tie_notch"}),
    ("type_r_10", 12, True, {"tie_u", "tie_cont", "tie_dowel", "tie_notch"}),
    ("type_r_10", 9, False, {"tie_u", "tie_bent", "tie_cont", "tie_par_bb",
                             "tie_dowel"}),
])
def test_a_type_r_diaphragm_picks_its_paving_notch(key, notch, ext, want):
    m = build(_params(slab_type=key, abutment_type="diaphragm",
                      movement_rating_in=None, paving_notch_in=notch,
                      notch_extension=ext), CTX)
    got = {k.split()[0] for k in _marks(m, "slab reinforcing ties")}
    assert got == want


def test_the_edges():
    """B9-5 X-1 (Type E-1, Type N): #5 Cont Tot 5 and the #8 x 8'-0" @ 9
    and #5 x 4'-0" @ 18 normal to the lane lines the slab's length; X-2
    (Type E-2): #10 @ 6 Tot 5 and five bundles of two in place of the mats'
    long bars near the edge."""
    plain = build(_params(), CTX)
    m = build(_params(edges={"left": "E-1", "right": "E-2"}, wingwall_seat=E1), CTX)
    edges = _marks(m, "slab reinforcing edges")
    assert edges == {"edge_cont #5": 5, "edge_tran #8": _along(0.75, 0.5 / 12.0),
                     "edge_tran #5": _along(1.5, R5), "edge_cont #10": 15}
    eight = _bars(m, "edge_tran #8")
    assert {round(b.quantities["length_ft"], 9) for b in eight} == {8.0}
    # E-2 stands in for the long bars within its zone of the right edge
    zone = 29.75 / 12.0
    lost = lambda name: (_marks(plain)[name] - _marks(m)[name])
    ys = bar_stations(-22.0 + C + R10, 22.0 - C - R10, 0.5)
    right = sum(1 for y in ys if y + 22.0 < zone)
    # E-1's overhang (9" wide, 7" deep) holds no bottom bar, nor does its
    # 3" cover plus a bar's radius off the overhang's step
    left = sum(1 for y in ys if 22.0 - y < (9.0 + 3.0) / 12.0 + R10)
    assert lost("bottom_long #10") == right + left
    assert run_pre(m).passed


def test_detail_b_on_the_low_side():
    m = build(_params(edges={"left": "E-2"},
                      detail_b={"side": "left", "form": "angle", "end_ft": 20.0}),
              CTX)
    (angle,) = [e for e in m.elements if e.object_type == "EDGE_ANGLE"]
    assert angle.ifc_class == "IfcMember"
    assert angle.quantities["length_ft"] == pytest.approx(20.0 - 0.5)
    bars = [e for e in m.elements if e.predefined_type == "SHEARCONNECTOR"]
    assert len(bars) == len(bar_stations(0.5, 20.0, 1.0))
    assert run_pre(m).passed


def test_the_end_stagger_and_chairs():
    m = build(_params(skew_deg=30.0, end_stagger_lane_lines_ft=[-6.0, 6.0]), CTX)
    st = _bars(m, "end stagger")
    assert len(st) == 2 * 6                       # "Tot 6" at each lane line
    assert {round(b.quantities["length_ft"], 9) for b in st} == {8.0}
    chairs = _bars(m, "bar chair")
    assert chairs and all(b.size == 5 for b in (c.geometry for c in chairs))


@pytest.mark.parametrize("alternative, extra", [
    ("drill_bond", {}), ("threaded_rod", {}), ("lap", {"bottom_lap_in": 30.0})])
def test_the_longitudinal_joint(alternative, extra):
    """B9-5 X-3: the transverse bars stop at the joint, or lap past it; the
    tie across it is the drilled #5, the threaded rod or the lap."""
    joint = {"offset_ft": 2.0, "stage1": "left", "alternative": alternative,
             **extra}
    m = build(_params(longitudinal_joint=joint), CTX)
    assert _marks(m)["bottom_tran #5"] == 2 * _along(0.5, R5)
    if alternative == "drill_bond":
        d = _bars(m, "joint_dowel")
        assert d and {round(b.quantities["length_ft"], 9) for b in d} == {1.75}
    if alternative == "threaded_rod":
        assert [e for e in m.elements if e.object_type == "THREADED_ROD"]
    if alternative == "lap":
        top = {round(b.quantities["length_ft"], 9) for b in _bars(m, "top_tran")}
        # the joint is 2 ft left of the line. The second stage's bars stop
        # cover short of it: -22 + C .. 2 - C, 24 - 2C long. The first
        # stage's reach the Min LAP (2'-0") past that: 2 - C - 2 = -C .. 22
        # - C, 22.0 long. They overlap -C .. 2 - C: 2'-0", the lap itself
        one, two = 22.0, 2.0 - C - (-22.0 + C)
        assert top == {round(one, 9), round(two, 9)}
        assert one + two - (44.0 - 2 * C) == pytest.approx(2.0)
    assert run_pre(m).passed


def test_joint_and_drainage_default_on():
    p = _params()
    for k in ("joint", "drainage"):
        del p["slabs"][0][k]
    m = build(p, CTX)
    names = {e.name for e in m.elements}
    assert {"Abut 1 approach joint", "Abut 1 approach drainage TPB",
            "Abut 1 approach drainage pipe"} <= names
    assert run_pre(m).passed


def test_joint_and_pipe_length_follow_skew():
    m = build(_params(joint=True, drainage=True, skew_deg=30.0), CTX)
    expect = 44.0 / math.cos(math.radians(30.0))
    assert m.element("Abut 1 approach joint").quantities["length_ft"] == \
        pytest.approx(expect)
    assert m.element("Abut 1 approach drainage pipe").quantities["length_ft"] == \
        pytest.approx(expect)
    assert m.element("Abut 1 approach drainage TPB").quantities["area_sf"] == \
        pytest.approx(30.0 * 44.0)


def _signed_volume(g):
    """A mesh's volume by the divergence theorem: positive when its
    triangles wind outward."""
    v = g["verts"]
    tot = 0.0
    for i, j, k in g["tris"]:
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = v[i], v[j], v[k]
        tot += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx)
                + az * (bx * cy - by * cx)) / 6.0
    return tot


@pytest.mark.parametrize("approach", ["ahead", "back"])
def test_every_mesh_winds_outward_either_way(approach):
    # back mirrors the frame's X: unreversed, every shell faces inward
    m = build(_params(approach=approach, abutment_type="diaphragm",
                      movement_rating_in=None), CTX)
    meshes = [g for e in m.elements
              for g in (e.geometry if isinstance(e.geometry, list)
                        else [e.geometry])
              if isinstance(g, dict) and g.get("kind") == "mesh"]
    assert meshes
    assert all(_signed_volume(g) > 0 for g in meshes)


def test_the_drainage_pad_is_the_staggered_slab_s_plan_area():
    # END STAGGER DETAIL at 25 deg, the stagger on the centre lane line: two
    # 20 ft groups, each a trapezoid 30 ft at its short side and
    # 20 tan 25 = 9.326 ft longer at its long one:
    # 2 x (30 + 9.326/2) x 20 = 1386.5 sf, not 30 x 40 = 1200
    m = build(_params(drainage=True, skew_deg=25.0, width_ft=40.0,
                      end_stagger_lane_lines_ft=[0.0]), CTX)
    dk = 20.0 * math.tan(math.radians(25.0))
    assert m.element("Abut 1 approach drainage TPB").quantities["area_sf"] ==         pytest.approx(2 * (30.0 + dk / 2) * 20.0)


def test_length_vs_type_key_check_fails_on_mismatch():
    import copy
    bad = copy.deepcopy(TABLE)
    bad["b9"]["types"]["type_n_30"]["length_ft"] = 10.0
    p = _params(length_ft=30.0)
    p["tables"] = bad
    rep = run_pre(build(p, CTX))
    assert not rep.passed
    assert any("type key" in f.lower() for f in rep.failures)


def test_pay_isolation_check_fires_on_stray_ifcslab():
    m = build(_params(joint=True, drainage=True), CTX)
    assert sum(1 for e in m.elements if e.ifc_class == "IfcSlab") == 1
    assert run_pre(m).passed
    m.add(Element("bogus curb", "IfcSlab", quantities={}))
    rep = run_pre(m)
    assert not rep.passed
    assert any("pay" in f.lower() for f in rep.failures)


def test_registered_in_family_registry():
    from bimforge.author.families.registry import available
    assert "approach-slab" in available()


@pytest.mark.parametrize("path, value, route", [
    # X-1's haunch, which an E-1 slab's concrete is shaped by
    (("b9", "wingwall_seat", "haunch_depth_in"), 9.0, "modified-by-value"),
    # the row's own mat
    (("b9", "types", "type_n_30", "mats", "top_long", "spacing_in"), 12,
     "modified-by-value"),
    # X-3, which a slab with no longitudinal joint does not read
    (("b9", "longitudinal_joint", "long_bar_offset_in"), 4.0, "standard"),
    # the joint seal assembly's ties, which an MR 1 slab does not pick
    (("b9", "types", "type_n_30", "ties", "seat_jsa"), [], "standard"),
])
def test_a_project_change_to_what_the_slab_reads_routes_it(path, value,
                                                           route):
    import copy
    from bimforge.author import modified
    tables = copy.deepcopy(TABLE)
    node = tables
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    p = _params(edges={"left": "E-1"}, wingwall_seat=E1)
    p["tables"] = tables
    m = build(p, CTX)
    modified.assign_routes(m, modified.table_differences(TABLE, tables),
                           "caltrans/2025")
    slab = next(e for e in m.elements if e.ifc_class == "IfcSlab")
    assert slab.route == route
    assert run_pre(m).passed


def test_multi_type_concrete_routes_per_type():
    """The shipped paycodes route each type's concrete to its own item, and
    every bar but the chairs to the bar reinforcing steel."""
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    shipped = (Path(__file__).resolve().parent.parent / "examples"
               / "caltrans-b9-approach-slab.paycodes.yaml")
    p = _params()
    p["slabs"].append({"name": "B", "slab_type": "type_eq_10", "station": 300.0,
                       "width_ft": 40.0, "abutment_type": "seat",
                       "movement_rating_in": 1.0, "joint": False,
                       "drainage": False})
    m = build(p, CTX)
    pc_mod.apply(m, pc_mod.load(str(shipped)))
    assert m.element("Abut 1 approach slab type_n_30").classifications == [
        "STRUCT-CONC-AS-N"]
    assert m.element("B approach slab type_eq_10").classifications == [
        "STRUCT-CONC-AS-EQ"]
    for b in _bars(m):
        want = [] if "bar chair" in b.name else ["BAR-STEEL-AS"]
        assert b.classifications == want, b.name
