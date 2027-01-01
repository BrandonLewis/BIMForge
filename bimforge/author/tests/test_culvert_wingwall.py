import uuid
import pytest
from bimforge.author.gate import run_pre
from bimforge.author.project import ProjectContext
from bimforge.author.families.culvert_wingwall import build

CTX = ProjectContext(name="ww", guid_ns=uuid.UUID(int=22))
STRAIGHT = {"wingwalls": [
    {"name": "WW1", "kind": "straight", "wall_h_ft": 8.0, "length_ft": 18.0,
     "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
     "foot_t_ft": 1.0, "reinf_lb": 640}]}


def _b3():
    from bimforge import caltrans
    return caltrans.load_table("b3-retaining-wall")


#: WW1 typed as D84 Type A on level ground: B3-1A's section, by its H
TYPED = {"wingwalls": [
    {"name": "WW1", "kind": "straight", "type": "A", "loading_case": 1,
     "wall_h_ft": 8.0, "length_ft": 18.0, "min_h_ft": 1.0, "reinf_lb": 640}]}


def _typed(**wall):
    return {"tables": _b3(),
            "wingwalls": [dict(TYPED["wingwalls"][0], **wall)]}


def test_missing_params_raises():
    with pytest.raises(ValueError, match="missing"):
        build({}, CTX)


def test_straight_stem_and_footing_volumes():
    m = build(STRAIGHT, CTX)
    stem = m.element("WW1 wingwall stem")
    foot = m.element("WW1 wingwall footing")
    T, L, W, F = 0.8333, 18.0, 5.0, 1.0
    h_max, h_min = 8.0, 1.0                       # wall_h, min_h (D84 Note 5)
    assert stem.quantities["volume_cf"] == pytest.approx(
        T * L * (h_max + h_min) / 2.0, abs=0.1)
    assert foot.quantities["volume_cf"] == pytest.approx(L * W * F, abs=0.05)
    assert run_pre(m).passed


def test_straight_reinforcing_explicit():
    m = build(STRAIGHT, CTX)
    steel = m.element("WW1 wingwall reinforcing")
    assert steel.ifc_class == "IfcReinforcingBar"
    assert steel.quantities["weight_lb"] == pytest.approx(640.0)
    assert run_pre(m).passed


STEPPED = {"tables": {"steel": {"type_e": {
    "8": {"k_bar": "#5@8", "L_bar": "#7", "L_each_wall": 3}}}},
           "wingwalls": [
    {"name": "WWE", "kind": "stepped",
     "box": {"span_ft": 8.0, "height_ft": 7.5,     # H 7.5 -> type_e "8"
             "roof_t_ft": 0.75, "wall_t_ft": 1.0, "invert_t_ft": 0.75,
             "a_bar": "#5@4.5", "b_bar": "#6@5", "B_ft": 5.75,
             "e_bar": "#4@6"},
     "top_h_ft": 8.0, "rise_ft": 1.0, "n_steps": 7,
     "L_spacing_in": 6.0,
     "hairpin_leg_ft": 2.0}]}


def test_stepped_steps_are_clean_boxes_on_the_apron():
    m = build(STEPPED, CTX)
    for side in ("left", "right"):
        for i, h in enumerate((8, 7, 6, 5, 4, 3, 2), start=1):
            q = m.element(f"WWE wingwall {side} stem step {i}").quantities
            # 1.5 run x 1.0 thick x the step's top
            assert q["volume_cf"] == pytest.approx(1.5 * 1.0 * h)
            assert q["length_ft"] * q["width_ft"] * q["height_ft"] ==                 pytest.approx(q["volume_cf"], abs=1e-6)
    step2 = m.element("WWE wingwall left stem step 2")
    xs = [p[0] for p in step2.geometry.base]
    assert (min(xs), max(xs)) == pytest.approx((1.5, 3.0))
    # 10.5 x 10.0 x (0.75 + 1/12)
    assert m.element("WWE wingwall apron").quantities["volume_cf"] ==         pytest.approx(87.5)
    assert run_pre(m).passed


def test_stepped_has_no_footing_and_places_each_bar():
    m = build(STEPPED, CTX)
    assert not any("footing" in e.name for e in m.elements)
    rebar = [e for e in m.elements if e.ifc_class == "IfcReinforcingBar"]
    assert all(e.quantities["count"] == 1 and e.geometry is not None
               for e in rebar)
    # k: the box's b (#6 @ 5) over the first two steps, 8 a wall, then the
    # "8" row's #5 @ 8, 7 a wall (test_wingwall_type_e derives both)
    def ks(size):
        return [e for e in rebar
                if e.name.startswith(f"WWE wingwall reinforcing k #{size} ")]
    assert (len(ks(6)), len(ks(5))) == (16, 14)
    assert not any(" dowel " in e.name or " spacer " in e.name for e in rebar)
    assert run_pre(m).passed


WARPED = {"tables": {"steel": {"warped": {
    "wall": {"8": {"slopes": {"1.5:1": {"front": "#4@12", "rear": "#4@8"}}}},
    "beam": {"by_l": {"20": [{"h_max": 20, "total": "6-#7"}]}}}}},
    "wingwalls": [
    {"name": "WWW", "kind": "warped", "wall_h_ft": 8.0, "length_ft": 18.0,
     "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
     "foot_t_ft": 1.0, "batter_toe": 0.125, "face_slope": "1.5:1",
     "stiffening_beam": {"w_ft": 1.0, "d_ft": 1.5},
     "toe_cutoff": {"w_ft": 1.0, "d_ft": 1.5}}]}


def test_warped_stem_beam_and_cutoff():
    m = build(WARPED, CTX)
    T, L = 0.8333, 18.0
    stem = m.element("WWW wingwall stem")
    # exact shear-preserved volume (declared closed-form, batter-independent)
    assert stem.quantities["volume_cf"] == pytest.approx(
        T * L * (8.0 + 1.0) / 2.0, rel=1e-9)
    beam = m.element("WWW wingwall stiffening beam")
    assert beam.quantities["volume_cf"] == pytest.approx(L * 1.0 * 1.5, abs=0.02)
    cutoff = m.element("WWW wingwall toe cutoff")
    assert cutoff.quantities["volume_cf"] == pytest.approx(L * 1.0 * 1.5, abs=0.02)
    assert run_pre(m).passed


def test_warped_per_mark_reinforcing_front_rear_beam():
    m = build(WARPED, CTX)
    # front/rear face + beam marks each a weight-only IfcReinforcingBar
    front = m.element("WWW wingwall reinforcing front #4")
    rear = m.element("WWW wingwall reinforcing rear #4")
    beam = m.element("WWW wingwall reinforcing beam #7")
    assert beam.quantities["count"] == 6                 # TOTAL 6-#7
    assert front.quantities["weight_lb"] > 0
    assert rear.quantities["weight_lb"] > 0
    assert run_pre(m).passed


def test_warped_minimal_no_beam_no_cutoff():
    params = {"tables": WARPED["tables"], "wingwalls": [
        {"name": "WWM", "kind": "warped", "wall_h_ft": 8.0, "length_ft": 18.0,
         "min_h_ft": 1.0, "stem_t_ft": 0.8333, "toe_ft": 1.0, "heel_ft": 4.0,
         "foot_t_ft": 1.0, "batter_toe": 0.125, "face_slope": "1.5:1"}]}
    m = build(params, CTX)
    assert m.element("WWM wingwall stem").quantities["volume_cf"] > 0
    assert m.element("WWM wingwall footing").quantities["volume_cf"] > 0
    for absent in ("WWM wingwall stiffening beam", "WWM wingwall toe cutoff"):
        with pytest.raises(KeyError):
            m.element(absent)
    assert run_pre(m).passed


# -- typed (X.6) -------------------------------------------------------------
def _type(el) -> tuple:
    """(type name, dictionary class, Reference) an element is typed as."""
    ref = next(iter(el.psets.values()), {}).get("Reference")
    return el.type_name, el.family_class, ref


@pytest.mark.parametrize("letter", ["A", "B", "C"])
def test_a_straight_wingwall_is_typed_by_its_d84_type(letter):
    m = build(_typed(type=letter), CTX)
    stem, foot = m.element("WW1 wingwall stem"), m.element("WW1 wingwall footing")
    code = f"culvert-wingwall-d84-type-{letter.lower()}"
    assert _type(stem) == (f"Box culvert wingwall Type {letter}", code, "D84")
    assert stem.psets == {"Pset_WallCommon": {"Reference": "D84"}}
    assert _type(foot) == (f"Box culvert wingwall Type {letter} footing",
                           f"{code}-footing", "D84")
    assert foot.psets == {"Pset_FootingCommon": {"Reference": "D84"}}
    assert stem.typed_late and foot.typed_late     # no GlobalId moves
    # the three types are one section: B3 Type 1's (D84 Note 1)
    a = build(_typed(), CTX)
    for name in ("WW1 wingwall stem", "WW1 wingwall footing"):
        assert m.element(name).quantities == a.element(name).quantities
    assert run_pre(m).passed


def test_a_straight_wingwall_without_a_type_is_untyped():
    m = build(STRAIGHT, CTX)
    for name in ("WW1 wingwall stem", "WW1 wingwall footing"):
        el = m.element(name)
        assert (el.type_name, el.family_class, el.psets) == (None, None, {})


@pytest.mark.parametrize("bad", ["D", "E", "a", "warped"])
def test_a_straight_wingwall_refuses_another_type(bad):
    params = _typed(type=bad)
    with pytest.raises(ValueError, match=r"one of \['A', 'B', 'C'\]"):
        build(params, CTX)


@pytest.mark.parametrize("kind", ["stepped", "warped"])
def test_only_a_straight_wingwall_takes_a_d84_type(kind):
    """D85 Type E and D86A are typed by their kind: a D84 type on one is
    refused by the build and by the schema, not dropped unread."""
    from jsonschema import Draft202012Validator
    from bimforge.author.spec_schema import family_schema
    base = {"stepped": STEPPED, "warped": WARPED}[kind]
    params = dict(base, wingwalls=[dict(base["wingwalls"][0], type="A")])
    with pytest.raises(ValueError, match=f"a {kind} wingwall takes none"):
        build(params, CTX)
    check = Draft202012Validator(family_schema("culvert-wingwall"))
    assert check.is_valid(base)
    assert not check.is_valid(params)



# -- a typed straight wall is B3 Type 1's section (D84 Note 1), routed (M.8) --
def test_a_typed_straight_wall_is_b3_1as_h_8_section():
    """Hand-checked against 2025 Standard Plans B3-1A, Design H 8'-0": W
    6'-7", C 2'-4", B 4'-3", F 1'-4", T 11-1/2", batter 1/2:12. The stem's
    front face is vertical on the toe's edge, its back battered; it stands
    8'-0" at the culvert and 1'-0" at the toe, its section T*h + h^2/48,
    so over 18 ft (h linear) its volume is
    18 * (0.9583 * (8 + 1) / 2 + (8^2 + 8*1 + 1^2) / (24 * 6)) = 86.7473
    cf. The footing is 18 x 6.5833 x 1.3333 = 157.9953 cf, its plan
    18 x 6.5833 = 118.4994 sf."""
    m = build(_typed(), CTX)
    stem = m.element("WW1 wingwall stem")
    foot = m.element("WW1 wingwall footing")
    assert stem.quantities["volume_cf"] == pytest.approx(86.7473, abs=1e-3)
    assert foot.quantities == pytest.approx({
        "volume_cf": 157.9953, "length_ft": 18.0, "width_ft": 6.5833,
        "height_ft": 1.3333, "area_sf": 118.4994}, abs=1e-3)
    secs = stem.geometry._sections                 # culvert end, toe end
    F, C, T = 1.3333, 2.3333, 0.9583
    culvert = [(0.0, C, F), (0.0, C + T + 8.0 / 24, F),
               (0.0, C + T, F + 8.0), (0.0, C, F + 8.0)]
    toe = [(18.0, C, F), (18.0, C + T + 1.0 / 24, F),
           (18.0, C + T, F + 1.0), (18.0, C, F + 1.0)]
    for got, want in ((secs[0], culvert), (secs[-1], toe)):
        assert [tuple(map(float, p)) for p in got] == [
            pytest.approx(w, abs=1e-9) for w in want]
    assert run_pre(m).passed


@pytest.mark.parametrize("wall_h, row", [(8.0, 8), (8.5, 8), (8.51, 10),
                                         (7.9, 8)])
def test_up_to_6_in_over_h_stays_on_its_row(wall_h, row):
    """D84 Note 5: "Wall height may be exceeded by 6" before going to next
    greater 'H'": the stem stands its own H, the row is H's."""
    m = build(_typed(wall_h_ft=wall_h), CTX)
    stem = m.element("WW1 wingwall stem")
    assert stem.table_rows == {("type_1_case_1", "table"): (wall_h, row)}
    top = max(p[2] for p in stem.geometry._sections[0])
    assert top == pytest.approx(_b3()["type_1_case_1"]["table"][row]["F_ft"]
                                + wall_h)


def test_a_typed_wall_names_its_loading_case():
    with pytest.raises(ValueError, match="WW1: loading_case missing"):
        build(_typed(loading_case=None), CTX)
    # B3-1B's row of a 2:1 backslope, its rise held to the case's limit
    m = build(_typed(loading_case=2, slope_rise_ft=6.0), CTX)
    stem = m.element("WW1 wingwall stem")
    assert set(stem.table_rows) == {("type_1_case_2", "table")}


def test_each_element_says_what_it_read_so_it_is_routed():
    """M.9: the stem reads its row's T and batter, the footing its C, B
    and F (it is C + B wide, not the row's W); a project's T routes the
    stem as modified, not the footing; a row the standard would not choose
    is named."""
    from bimforge.author import modified as mod
    m = build(_typed(), CTX)
    row = ("type_1_case_1", "table", 8)
    stem, foot = m.element("WW1 wingwall stem"), m.element("WW1 wingwall footing")
    assert stem.table_reads == {row + ("T_ft",): "T_ft",
                                row + ("batter",): "batter"}
    assert foot.table_reads == {row + (f,): f
                                for f in ("C_ft", "B_ft", "F_ft")}
    assert stem.table_rows == foot.table_rows == {
        ("type_1_case_1", "table"): (8.0, 8)}
    assert m.row_lookup is not None
    mod.assign_routes(m, [mod.Difference(row + ("T_ft",), 0.9583, 1.0)],
                      "B3")
    assert (stem.route, foot.route) == ("modified-by-value", "standard")
    assert stem.differences == [{"name": "T_ft", "standard": 0.9583,
                                 "actual": 1.0,
                                 "source": "B3 type_1_case_1.table.8.T_ft"}]
    # a standard with no 8 row chooses 10 for H 8
    m = build(_typed(), CTX)
    r = _b3()["type_1_case_1"]["table"][8]
    mod.assign_routes(m, [], "B3",
                      baseline={"type_1_case_1": {"table": {6: r, 10: r}}})
    assert m.element("WW1 wingwall footing").differences == [
        {"name": "Row", "standard": 10, "actual": 8,
         "source": "B3 type_1_case_1.table"}]
    # the pack itself: standard; the reinforcing, untyped, has no route
    m = build(_typed(), CTX)
    mod.assign_routes(m, [], "B3", baseline=_b3())
    assert {e.name: e.route for e in m.elements} == {
        "WW1 wingwall stem": "standard", "WW1 wingwall footing": "standard",
        "WW1 wingwall reinforcing": None}


def test_a_value_the_spec_gives_is_a_difference():
    """A typed wall's own stem_t_ft, toe_ft, heel_ft or foot_t_ft stands in
    place of its row's: the element is built from it, no longer reads the
    row's, and records it. A value equal to the row's is the row's."""
    from bimforge.author import modified as mod
    m = build(_typed(stem_t_ft=0.8333, heel_ft=4.0, foot_t_ft=1.3333), CTX)
    mod.assign_routes(m, [], "B3", baseline=_b3())
    stem, foot = m.element("WW1 wingwall stem"), m.element("WW1 wingwall footing")
    row = ("type_1_case_1", "table", 8)
    assert stem.table_reads == {row + ("batter",): "batter"}
    assert foot.table_reads == {row + (f,): f for f in ("C_ft", "F_ft")}
    assert (stem.route, stem.differences) == ("modified-by-value", [
        {"name": "T_ft", "standard": 0.9583, "actual": 0.8333,
         "source": "spec WW1.stem_t_ft"}])
    assert (foot.route, foot.differences) == ("modified-by-value", [
        {"name": "B_ft", "standard": 4.25, "actual": 4.0,
         "source": "spec WW1.heel_ft"}])
    # built from them: 18 * (2.3333 + 4.0) * 1.3333
    assert foot.quantities["volume_cf"] == pytest.approx(
        18 * 6.3333 * 1.3333, abs=1e-3)
    assert stem.quantities["volume_cf"] == pytest.approx(
        18 * (0.8333 * 4.5 + 73 / 144), abs=1e-3)
    # a project's change to the T it no longer reads does not reach it
    m = build(_typed(stem_t_ft=0.8333), CTX)
    mod.assign_routes(m, [mod.Difference(row + ("T_ft",), 0.9583, 1.0)],
                      "B3")
    assert [d["source"] for d in m.element("WW1 wingwall stem").differences] \
        == ["spec WW1.stem_t_ft"]


def _project_t(t):
    """The pack with a project's T at row 8 (pack 0.9583), and its
    differences as load_spec keeps them."""
    from bimforge.author import modified as mod
    proj = _b3()
    proj["type_1_case_1"]["table"][8]["T_ft"] = t
    return proj, mod.table_differences(_b3(), proj)


def test_a_spec_value_is_measured_against_the_pack_not_a_project_table():
    """A project's table changes T (1.0, the pack's 0.9583); the spec's
    own T stands in its place. The route measures it against the standard:
    the spec restoring the pack's T is the standard, built as the standard;
    another is a difference from the pack's value, not the table's."""
    from bimforge.author import modified as mod
    proj, diffs = _project_t(1.0)
    m = build(dict(_typed(stem_t_ft=0.9583), tables=proj), CTX)
    mod.assign_routes(m, diffs, "B3", baseline=_b3())
    stem = m.element("WW1 wingwall stem")
    assert (stem.route, stem.differences) == ("standard", [])
    assert stem.quantities["volume_cf"] == pytest.approx(
        18 * (0.9583 * 4.5 + 73 / 144), abs=1e-3)
    m = build(dict(_typed(stem_t_ft=0.8333), tables=proj), CTX)
    mod.assign_routes(m, diffs, "B3", baseline=_b3())
    assert m.element("WW1 wingwall stem").differences == [
        {"name": "T_ft", "standard": 0.9583, "actual": 0.8333,
         "source": "spec WW1.stem_t_ft"}]
    # the spec giving the project table's own T is that table's: it reads it
    m = build(dict(_typed(stem_t_ft=1.0), tables=proj), CTX)
    mod.assign_routes(m, diffs, "B3", baseline=_b3())
    assert m.element("WW1 wingwall stem").differences == [
        {"name": "T_ft", "standard": 0.9583, "actual": 1.0,
         "source": "B3 type_1_case_1.table.8.T_ft"}]


def test_a_project_w_the_footing_does_not_read_is_no_difference():
    """The footing is C + B wide (2.3333 + 4.25 = 6.5833, the row's W): a
    project's W alone (7.0) changes nothing built, so routes nothing."""
    from bimforge.author import modified as mod
    proj = _b3()
    proj["type_1_case_1"]["table"][8]["W_ft"] = 7.0
    m = build(_typed(tables=proj), CTX)
    mod.assign_routes(m, mod.table_differences(_b3(), proj), "B3",
                      baseline=_b3())
    foot = m.element("WW1 wingwall footing")
    assert (foot.route, foot.differences) == ("standard", [])
    assert foot.quantities["volume_cf"] == pytest.approx(
        18 * 6.5833 * 1.3333, abs=2e-2)



def test_the_schema_asks_what_a_straight_wall_reads():
    """A typed straight wall names its loading case (its B3-1 row is read
    in it), a slope case its rise; an untyped one gives its own section."""
    from jsonschema import Draft202012Validator
    from bimforge.author.spec_schema import family_schema
    check = Draft202012Validator(family_schema("culvert-wingwall"))
    wall = TYPED["wingwalls"][0]

    def ok(**w):
        return check.is_valid({"wingwalls": [
            {k: v for k, v in dict(wall, **w).items() if v is not None}]})

    assert ok()
    assert not ok(loading_case=None)
    assert ok(loading_case=2, slope_rise_ft=6.0)
    assert not ok(loading_case=2)
    assert not ok(slope_rise_ft=6.0)                # level ground has none
    assert ok(stem_t_ft=0.8333)                     # in place of the row's
    assert check.is_valid(STRAIGHT)                 # untyped: its own section
    untyped = {k: v for k, v in STRAIGHT["wingwalls"][0].items()
               if k != "stem_t_ft"}
    assert not check.is_valid({"wingwalls": [untyped]})

def _route_set(product) -> dict:
    """{name: value, or {part: value} for a difference} of a product's
    BIMForge_Route; {} when it has none."""
    for rel in product.IsDefinedBy:
        p = rel.RelatingPropertyDefinition
        if p.is_a("IfcPropertySet") and p.Name == "BIMForge_Route":
            out = {}
            for q in p.HasProperties:
                if q.is_a("IfcComplexProperty"):
                    out[q.Name] = {s.Name: s.NominalValue.wrappedValue
                                   for s in q.HasProperties}
                else:
                    out[q.Name] = q.NominalValue.wrappedValue
            return out
    return {}


def test_the_ifc_wall_carries_its_route_and_no_globalid_moves(tmp_path):
    """On the IFC: the spec's 10" stem over B3-1A's 11-1/2" makes the stem
    modified by value, its difference in metres, the footing standard; the
    stem, footing and reinforcing keep the GlobalIds they had unrouted."""
    ifcopenshell = pytest.importorskip("ifcopenshell")
    from bimforge.author import modified as mod
    from bimforge.author.emit_ifc import emit_ifc
    ctx = ProjectContext(name="ww", epsg=2226, base_e=6_594_000.0,
                         base_n=1_943_000.0, base_h=100.0,
                         guid_ns=uuid.UUID(int=22))

    def emit(route: bool, name: str):
        m = build(_typed(stem_t_ft=0.8333), ctx)
        if route:
            mod.assign_routes(m, [], "caltrans/2025/b3-retaining-wall",
                              baseline=_b3())
        out = tmp_path / name
        emit_ifc(m, str(out))
        return ifcopenshell.open(str(out))

    f = emit(True, "routed.ifc")
    (stem,) = f.by_type("IfcWall")
    (foot,) = f.by_type("IfcFooting")
    got = _route_set(stem)
    assert set(got) == {"Route", "BasedOn", "T_ft"}
    assert (got["Route"], got["BasedOn"]) == ("modified-by-value",
                                              "culvert-wingwall-d84-type-a")
    assert got["T_ft"]["Standard"] == pytest.approx(0.9583 * 0.3048006096)
    assert got["T_ft"]["Actual"] == pytest.approx(0.8333 * 0.3048006096)
    assert got["T_ft"]["Source"] == "spec WW1.stem_t_ft"
    assert _route_set(foot) == {"Route": "standard",
                                "BasedOn": "culvert-wingwall-d84-type-a-footing"}
    assert all(_route_set(b) == {} for b in f.by_type("IfcReinforcingBar"))
    plain = emit(False, "plain.ifc")
    ids = {e.Name: e.GlobalId for e in plain.by_type("IfcElement")}
    assert ids == {e.Name: e.GlobalId for e in f.by_type("IfcElement")}

def test_a_stepped_wingwall_is_typed_as_d85_type_e():
    m = build(STEPPED, CTX)
    concrete = [e for e in m.elements if e.ifc_class != "IfcReinforcingBar"]
    # the apron, 7 steps a wall, the cutoff: 1 + 14 + 1
    assert len(concrete) == 16
    e = "culvert-wingwall-d85-type-e"
    want = {"WWE wingwall apron": ("Box culvert wingwall Type E apron",
                                   f"{e}-apron", "D85"),
            "WWE wingwall cutoff": ("Box culvert wingwall Type E cutoff wall",
                                    f"{e}-cutoff", "D85")}
    for side in ("left", "right"):
        for i in range(1, 8):
            want[f"WWE wingwall {side} stem step {i}"] = (
                "Box culvert wingwall Type E", e, "D85")
    assert {el.name: _type(el) for el in concrete} == want
    assert m.element("WWE wingwall apron").psets == {
        "Pset_SlabCommon": {"Reference": "D85"}}


def test_a_warped_wingwall_is_typed_as_d86a():
    m = build(WARPED, CTX)
    w = "culvert-wingwall-d86a-warped"
    got = {el.name: _type(el) for el in m.elements
           if el.ifc_class != "IfcReinforcingBar"}
    assert got == {
        "WWW wingwall stem": ("Box culvert warped wingwall", w, "D86A"),
        "WWW wingwall footing": ("Box culvert warped wingwall footing",
                                 f"{w}-footing", "D86A"),
        "WWW wingwall stiffening beam": (
            "Box culvert warped wingwall stiffening beam",
            f"{w}-stiffening-beam", "D86A"),
        "WWW wingwall toe cutoff": ("Box culvert warped wingwall toe cutoff",
                                    f"{w}-toe-cutoff", "D86A")}
    # D86A's stiffening beam caps the wall: IfcBeamTypeEnum HATSTONE
    beam = m.element("WWW wingwall stiffening beam")
    assert beam.predefined_type == "HATSTONE"


def test_wingwall_paycodes_classify():
    from pathlib import Path
    from bimforge.author import paycodes as pc_mod
    p = (Path(__file__).resolve().parents[1]
         / "examples" / "caltrans-culvert-wingwall.paycodes.yaml")
    pc = pc_mod.load(p)
    m = build(WARPED, CTX)
    pc_mod.apply(m, pc)
    assert m.element("WWW wingwall stem").classifications == ["STRUCT-CONC-WW"]
    assert m.element("WWW wingwall footing").classifications == ["STRUCT-CONC-WW"]
    assert m.element("WWW wingwall stiffening beam").classifications == ["STRUCT-CONC-WW"]
    assert m.element("WWW wingwall toe cutoff").classifications == ["STRUCT-CONC-WW"]
    # per-mark reinforcing classifies to STEEL -- including the "beam" mark,
    # which the steel rule (matched FIRST) must win over the concrete beam rule
    assert m.element("WWW wingwall reinforcing beam #7").classifications == ["BAR-STEEL-WW"]
    assert m.element("WWW wingwall reinforcing front #4").classifications == ["BAR-STEEL-WW"]


def test_wingwall_example_spec_builds_check_only():
    from pathlib import Path
    from bimforge.author.families.registry import build_from_spec
    spec = (Path(__file__).resolve().parents[1]
            / "examples" / "caltrans-culvert-wingwall.spec.yaml")
    assert build_from_spec(spec, check_only=True) == 0


def test_wingwall_example_full_build(tmp_path):
    from pathlib import Path
    import yaml
    from bimforge.author.families.registry import build_from_spec
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-culvert-wingwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {
        "dxf": str(tmp_path / "ww.dxf"),
        "ifc": str(tmp_path / "ww.ifc"),
        "takeoff_map": str(tmp_path / "ww-takeoff-map.yaml"),
    }
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    assert (tmp_path / "ww.ifc").exists()
    # WW1, B3-1A's own section, is standard; the stepped and warped walls'
    # tables feed only their bars, so their concrete carries no route
    ifcopenshell = pytest.importorskip("ifcopenshell")
    f = ifcopenshell.open(str(tmp_path / "ww.ifc"))
    routes = {e.Name: _route_set(e) for e in f.by_type("IfcElement")
              if not e.is_a("IfcReinforcingBar")}
    assert {n: r for n, r in routes.items() if r} == {
        "WW1 wingwall stem": {"Route": "standard",
                              "BasedOn": "culvert-wingwall-d84-type-a"},
        "WW1 wingwall footing": {
            "Route": "standard",
            "BasedOn": "culvert-wingwall-d84-type-a-footing"}}


def test_wingwall_example_fixture_schema():
    from pathlib import Path
    import yaml
    from bimforge.author.box_section import parse_bar_spec
    from bimforge.author.wingwall_steel import (
        WingwallSteel, parse_bar_size, parse_bar_total)
    t = yaml.safe_load((Path(__file__).resolve().parents[1] / "examples"
                        / "caltrans-culvert-wingwall-tables.example.yaml").read_text())
    steel = t["steel"]
    for h, row in steel["type_e"].items():
        parse_bar_spec(row["k_bar"]); parse_bar_size(row["L_bar"])
        assert int(row["L_each_wall"]) >= 1, h
    for h, row in steel["warped"]["wall"].items():
        for sl in row["slopes"].values():
            parse_bar_spec(sl["front"]); parse_bar_spec(sl["rear"])
    for l, col in steel["warped"]["beam"]["by_l"].items():
        for reg in col:
            parse_bar_total(reg["total"])
    WingwallSteel(steel)                          # constructs cleanly


def test_wingwall_example_full_build_with_bbs(tmp_path):
    from pathlib import Path
    import yaml
    pytest.importorskip("openpyxl")           # optional, non-bundled dependency
    from openpyxl import load_workbook
    from bimforge.author.families.registry import build_from_spec
    src = (Path(__file__).resolve().parents[1]
           / "examples" / "caltrans-culvert-wingwall.spec.yaml")
    spec = yaml.safe_load(src.read_text())
    spec["params"]["tables_file"] = str(
        (src.parent / spec["params"]["tables_file"]).resolve())
    spec["paycodes"] = str((src.parent / spec["paycodes"]).resolve())
    spec["outputs"] = {"ifc": str(tmp_path / "ww.ifc"),
                       "takeoff_map": str(tmp_path / "ww-map.yaml"),
                       "bbs": str(tmp_path / "ww.bbs.xlsx")}
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(spec))
    assert build_from_spec(p, check_only=False) == 0
    wb = load_workbook(tmp_path / "ww.bbs.xlsx")
    rows = list(wb.active.iter_rows(values_only=True))
    assert rows[0] == ("Mark", "Size", "Count", "Length (ft)", "Weight (lb)")
    assert rows[-1][0] == "TOTAL" and rows[-1][4] > 0     # nonzero total steel
    # several rows (WWE's placed bars, WWW's per-mark front/rear/beam/...)
    assert len(rows) > 4
