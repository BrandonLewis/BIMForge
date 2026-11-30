"""estimate5d: the bid as a quantity-backed TENDER cost schedule."""
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.classification
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import ifcopenshell.util.unit
import pytest

from bimforge.bim import estimate5d

M_TO_LF = 3.28083989501


def _pile_ifc(codes=("PILE-200W-FRN",), schema="IFC4"):
    """One IfcPile, Length 12_500 native mm (= 12.5 m), Count 1, one
    classification reference per entry in `codes`, contained in an IfcSite
    under the project (a spatial tree a consumer accepts)."""
    f = ifcopenshell.file(schema=schema)
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject",
                                                  name="p")
    ifcopenshell.api.unit.assign_unit(f)   # default: MILLIMETRES
    site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite",
                                               name="Site")
    ifcopenshell.api.aggregate.assign_object(f, products=[site],
                                             relating_object=project)
    pile = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPile",
                                               name="P-1")
    ifcopenshell.api.spatial.assign_container(f, products=[pile],
                                              relating_structure=site)
    qto = ifcopenshell.api.pset.add_qto(f, product=pile,
                                        name="Qto_PileBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                   properties={"Length": 12_500.0, "Count": 1})
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    for code in codes:
        ifcopenshell.api.classification.add_reference(
            f, products=[pile], identification=code, name=code,
            classification=system)
    return f


PILE_MAP = {"project_ref": "B9", "codes": {
    "PILE-200W-FRN": {"measure": "Length", "unit": "LF",
                      "item_number": "0055"}}}
PILE_COSTS = {"PILE-200W-FRN": {"cost": 500.0, "labor_hours": None,
                                "unit_price": 10.0, "unit": "LF"}}


def _children(parent):
    return [o for rel in (parent.IsNestedBy or []) for o in rel.RelatedObjects
            if o.is_a("IfcCostItem")]


def test_embed_authors_estimate_schedule_with_shared_qto_entity():
    model = _pile_ifc()
    report = estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    (cs,) = model.by_type("IfcCostSchedule")
    assert (cs.PredefinedType, cs.Status) == ("TENDER", "PLANNED")
    assert cs.Name == "B9 bid"               # "<project_ref> bid"
    parents = [ci for rel in (cs.Controls or [])
               for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]
    (parent,) = parents
    assert parent.Identification == "0055"   # the bid item, not the code
    # the parent is VALUELESS — consumers sum the children
    assert not (parent.CostValues or [])
    (child,) = _children(parent)
    # THE headline property: the child's CostQuantities entry IS the pile's
    # own Qto member — one entity, shared by reference, not a copy.
    pile = model.by_type("IfcPile")[0]
    member = [q for rel in pile.IsDefinedBy
              if rel.is_a("IfcRelDefinesByProperties")
              and rel.RelatingPropertyDefinition.is_a("IfcElementQuantity")
              for q in rel.RelatingPropertyDefinition.Quantities
              if q.Name == "Length"]
    assert len(member) == 1
    assert child.CostQuantities[0].id() == member[0].id()
    # editing the element's quantity IS editing the cost item's quantity
    member[0].LengthValue = 13_000.0
    assert child.CostQuantities[0].LengthValue == 13_000.0
    # the element is control-linked (assign_cost_item_quantity authors it)
    assert any(r.is_a("IfcRelAssignsToControl")
               for r in (pile.HasAssignments or []))
    assert report.parents == 1 and report.children == 1


def test_the_tender_is_dated_from_the_data_never_the_clock():
    # C.4: SubmittedOn is the bid's date when one is given; with none it is
    # left unset, and no date attribute takes the write time (#36's rule)
    model = _pile_ifc()
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS,
                              submitted_on="2026-11-20")
    (cs,) = model.by_type("IfcCostSchedule")
    assert cs.SubmittedOn == "2026-11-20T00:00:00"
    assert cs.UpdateDate == "2026-11-20T00:00:00"
    model = _pile_ifc()
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    (cs,) = model.by_type("IfcCostSchedule")
    assert cs.SubmittedOn is None and cs.UpdateDate is None
    with pytest.raises(ValueError, match="submitted_on"):
        estimate5d.embed_estimate(_pile_ifc(), PILE_MAP, PILE_COSTS,
                                  submitted_on="20 Nov")


def test_the_bid_currency_is_configurable():
    # C.4: every cost writer states its currency, USD unless told otherwise
    model = _pile_ifc()
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS, currency="CAD")
    units = model.by_type("IfcProject")[0].UnitsInContext.Units
    assert [u.Currency for u in units if u.is_a("IfcMonetaryUnit")] == ["CAD"]
    with pytest.raises(ValueError, match="CAD"):
        estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS, currency="USD")


def test_rate_is_converted_to_per_raw_model_unit():
    # $10/LF on a native-mm Length of 12_500 (12.5 m = 41.0105 LF):
    # AppliedValue x raw quantity must equal unit_price x pay quantity.
    model = _pile_ifc()
    report = estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    (cs,) = model.by_type("IfcCostSchedule")
    (parent,) = [ci for rel in (cs.Controls or [])
                 for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]
    (child,) = _children(parent)
    applied = child.CostValues[0].AppliedValue.wrappedValue
    expected_total = 10.0 * 12.5 * M_TO_LF          # 410.105
    assert applied * 12_500.0 == pytest.approx(expected_total, rel=1e-9)
    assert report.extended_total == pytest.approx(expected_total, rel=1e-9)
    # variance vs the BM lump 500.0: (410.105 - 500) / 500
    v = report.by_code["PILE-200W-FRN"]
    assert v["extended"] == pytest.approx(expected_total, rel=1e-9)
    assert v["bm_cost"] == 500.0
    assert v["variance_pct"] == pytest.approx(
        (expected_total - 500.0) / 500.0 * 100.0, rel=1e-6)


def test_parent_gets_one_child_per_element():
    model = _pile_ifc()
    # a second pile with the same code — children must partition, one each
    p2 = ifcopenshell.api.root.create_entity(model, ifc_class="IfcPile",
                                             name="P-2")
    qto = ifcopenshell.api.pset.add_qto(model, product=p2,
                                        name="Qto_PileBaseQuantities")
    ifcopenshell.api.pset.edit_qto(model, qto=qto,
                                   properties={"Length": 6_250.0})
    system = model.by_type("IfcClassification")[0]
    ifcopenshell.api.classification.add_reference(
        model, products=[p2], identification="PILE-200W-FRN",
        name="", classification=system)
    report = estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    (cs,) = model.by_type("IfcCostSchedule")
    (parent,) = [ci for rel in (cs.Controls or [])
                 for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]
    kids = _children(parent)
    assert len(kids) == 2
    # each quantity entity appears in exactly one child
    qids = [q.id() for k in kids for q in (k.CostQuantities or [])]
    assert len(qids) == len(set(qids)) == 2
    assert report.children == 2
    assert report.extended_total == pytest.approx(
        10.0 * (12.5 + 6.25) * M_TO_LF, rel=1e-9)


KG_TO_CWT = 0.0220462262185

PLURAL_MAP = {"project_ref": "B9", "codes": {
    "49-3020": {"measures": [
        {"measure": "Length", "unit": "LF", "item_number": "0055",
         "description": "Furnish CISS"},
        {"measure": "Count", "unit": "EA", "item_number": "0056",
         "description": "Drive CISS"}]}}}
PLURAL_COSTS = {"49-3020": {"cost": 1300.0, "labor_hours": None,
                            "unit_price": {"0055": 12.5, "0056": 800.0},
                            "unit": {"0055": "LF", "0056": "EA"}}}


def test_plural_measures_two_parents_same_elements():
    model = _pile_ifc(codes=("49-3020",))
    report = estimate5d.embed_estimate(model, PLURAL_MAP, PLURAL_COSTS)
    (cs,) = model.by_type("IfcCostSchedule")
    parents = [ci for rel in (cs.Controls or [])
               for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]
    assert len(parents) == 2                      # one per bid item
    by_name = {p.Name: _children(p)[0] for p in parents}
    lf_child = by_name["Furnish CISS"]
    ea_child = by_name["Drive CISS"]
    assert lf_child.CostQuantities[0].is_a("IfcQuantityLength")
    assert ea_child.CostQuantities[0].is_a("IfcQuantityCount")
    # extended: 12.5 $/LF x 41.0105 LF + 800 $/EA x 1 EA, aggregated per CODE
    expected = 12.5 * 12.5 * M_TO_LF + 800.0
    assert report.extended_total == pytest.approx(expected, rel=1e-9)
    assert report.by_code["49-3020"]["extended"] == pytest.approx(
        expected, rel=1e-9)
    assert report.by_code["49-3020"]["bm_cost"] == 1300.0


def test_plural_code_with_bare_number_rate_is_an_error():
    model = _pile_ifc(codes=("49-3020",))
    bad = {"49-3020": {"cost": 1.0, "unit_price": 12.5}}
    with pytest.raises(ValueError, match=r"keyed by item_number"):
        estimate5d.embed_estimate(model, PLURAL_MAP, bad)


def test_unit_cross_check_mismatch_is_an_error():
    model = _pile_ifc()
    bad = {"PILE-200W-FRN": {"cost": 1.0, "unit_price": 10.0, "unit": "CY"}}
    with pytest.raises(ValueError, match=r"contradicts"):
        estimate5d.embed_estimate(model, PILE_MAP, bad)


def _steel_gram_ifc():
    """IfcPlate, GrossWeight 96_000 native GRAMS (= 96 kg), code STL-FAB."""
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    ifcopenshell.api.unit.assign_unit(f)   # mm defaults
    gram = f.create_entity("IfcSIUnit", UnitType="MASSUNIT", Name="GRAM")
    ua = f.by_type("IfcUnitAssignment")[0]
    ua.Units = tuple(ua.Units) + (gram,)
    plate = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPlate",
                                                name="Saddle-1")
    qto = ifcopenshell.api.pset.add_qto(f, product=plate,
                                        name="Qto_PlateBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                   properties={"GrossWeight": 96_000.0})
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    ifcopenshell.api.classification.add_reference(
        f, products=[plate], identification="STL-FAB", name="Fab steel",
        classification=system)
    return f


def test_mass_rate_honors_declared_gram_unit():
    # $50/CWT on 96 kg (= 2.11644 CWT) authored as 96_000 g
    model = _steel_gram_ifc()
    tmap = {"codes": {"STL-FAB": {"measure": "GrossWeight", "unit": "CWT",
                                  "item_number": "0090"}}}
    costs = {"STL-FAB": {"cost": 100.0, "unit_price": 50.0, "unit": "CWT"}}
    report = estimate5d.embed_estimate(model, tmap, costs)
    expected = 50.0 * 96.0 * KG_TO_CWT            # 105.822
    assert report.extended_total == pytest.approx(expected, rel=1e-9)
    (cs,) = model.by_type("IfcCostSchedule")
    (parent,) = [ci for rel in (cs.Controls or [])
                 for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]
    (child,) = _children(parent)
    applied = child.CostValues[0].AppliedValue.wrappedValue
    assert applied * 96_000.0 == pytest.approx(expected, rel=1e-9)


def test_skips_are_reported_never_silent():
    model = _pile_ifc()
    tmap = {"project_ref": "B9", "codes": {
        "PILE-200W-FRN": {"measure": "Length", "unit": "LF",
                          "item_number": "0055"},
        "NO-RATE": {"measure": "Count", "unit": "EA"},
        "NO-MEASURE": {"unit": "EA"},
        "GHOST": {"measure": "Count", "unit": "EA"}}}
    costs = {"PILE-200W-FRN": {"cost": 500.0, "unit_price": 10.0},
             "NO-MEASURE": {"cost": 1.0, "unit_price": 5.0},
             "GHOST": {"cost": 1.0, "unit_price": 5.0}}
    report = estimate5d.embed_estimate(model, tmap, costs)
    assert report.codes_without_rate == ["NO-RATE"]
    assert report.codes_without_measure == ["NO-MEASURE"]
    assert report.codes_without_elements == ["GHOST"]
    assert list(report.by_code) == ["PILE-200W-FRN"]   # only the authored code


def test_element_lacking_the_measure_is_skipped_and_reported():
    model = _pile_ifc()
    # a second element with the code but NO Length quantity
    p2 = ifcopenshell.api.root.create_entity(model, ifc_class="IfcPile",
                                             name="P-noqty")
    system = model.by_type("IfcClassification")[0]
    ifcopenshell.api.classification.add_reference(
        model, products=[p2], identification="PILE-200W-FRN", name="",
        classification=system)
    report = estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    assert report.children == 1
    assert ("P-noqty", "PILE-200W-FRN", "Length") \
        in report.elements_missing_measure


def test_type_level_qto_element_is_skipped_not_mispriced():
    # The pile's Length lives ONLY on its TYPE: quantities_of() inherits type
    # Qtos (get_psets should_inherit), but assign_cost_item_quantity walks the
    # occurrence's IsDefinedBy only — pricing it would author a child whose
    # AppliedValue has NO CostQuantities, which consumers read as a lump
    # total: a silent money error the report never shows.
    import ifcopenshell.api.type as tp
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    ifcopenshell.api.unit.assign_unit(f)
    pile = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPile",
                                               name="P-1")
    ptype = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPileType",
                                                name="PT-200W")
    tp.assign_type(f, related_objects=[pile], relating_type=ptype)
    qto = ifcopenshell.api.pset.add_qto(f, product=ptype,
                                        name="Qto_PileBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                   properties={"Length": 12_500.0})
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    ifcopenshell.api.classification.add_reference(
        f, products=[pile], identification="PILE-200W-FRN", name="",
        classification=system)
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    # never a priced item with empty CostQuantities anywhere in the file
    for ci in f.by_type("IfcCostItem"):
        if ci.CostValues:
            assert ci.CostQuantities
    assert report.children == 0 and report.parents == 0
    assert ("P-1", "PILE-200W-FRN", "Length") in report.elements_missing_measure
    assert report.codes_without_elements == ["PILE-200W-FRN"]
    assert "PILE-200W-FRN" not in report.by_code
    assert report.extended_total == 0.0


def test_unit_dict_missing_item_number_trusts_the_map():
    # unit is an optional CROSS-CHECK: a dict unit that lacks this entry's
    # item_number silently defers to the map's pay unit (contrast unit_price,
    # where the missing key raises — a price is required, corroboration not).
    model = _pile_ifc(codes=("49-3020",))
    costs = {"49-3020": {"cost": 1300.0,
                         "unit_price": {"0055": 12.5, "0056": 800.0},
                         "unit": {"0055": "LF"}}}          # no "0056" key
    report = estimate5d.embed_estimate(model, PLURAL_MAP, costs)
    expected = 12.5 * 12.5 * M_TO_LF + 800.0
    assert report.extended_total == pytest.approx(expected, rel=1e-9)


def test_rerun_is_idempotent_and_never_touches_element_qtos():
    model = _pile_ifc()
    for _ in range(3):
        estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    assert len(model.by_type("IfcCostSchedule")) == 1
    assert len(model.by_type("IfcCostItem")) == 2      # parent + child
    assert len(model.by_type("IfcCostValue")) == 1     # child rate only
    # the pile's OWN quantity survived teardown untouched
    pile = model.by_type("IfcPile")[0]
    member = [q for rel in pile.IsDefinedBy
              if rel.is_a("IfcRelDefinesByProperties")
              and rel.RelatingPropertyDefinition.is_a("IfcElementQuantity")
              for q in rel.RelatingPropertyDefinition.Quantities]
    assert {q.Name for q in member} == {"Length", "Count"}
    assert [q.LengthValue for q in member if q.Name == "Length"] == [12_500.0]
    # no orphaned rels/classification accumulate (schedule->parent is itself
    # an IfcRelAssignsToControl per schema — cs.Controls above reads it)
    assert len(model.by_type("IfcRelAssignsToControl")) == 2  # cs->parent + child->pile
    assert len([r for r in model.by_type("IfcClassificationReference")
                if r.Identification == "PILE-200W-FRN"]) == 2  # element's + item's


def test_coexists_with_cost5d_budget_schedule():
    import ifcopenshell.api.sequence as sq
    from bimforge.bim import cost5d
    from bimforge.bim.schedule_model import (CanonicalSchedule,
                                                 ScheduleTask)
    model = _pile_ifc()
    ws = sq.add_work_schedule(model, name="S")
    sq.add_task(model, work_schedule=ws, name="Drive", identification="1")
    sched = CanonicalSchedule(
        name="S", work_weekdays=[0, 1, 2, 3, 4], holidays=[],
        tasks=[ScheduleTask(id="t1", name="Drive", wbs="1",
                            start="2026-08-10", finish="2026-08-14",
                            bid_item_codes=["PILE-200W-FRN"])])
    cost5d.embed_cost_and_resources(model, sched, PILE_COSTS)
    budget_items = len(model.by_type("IfcCostItem"))
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    kinds = {cs.PredefinedType for cs in model.by_type("IfcCostSchedule")}
    assert kinds == {"BUDGET", "TENDER"}
    # estimate5d added exactly its parent+child; BUDGET items untouched
    assert len(model.by_type("IfcCostItem")) == budget_items + 2
    # and a re-run of estimate5d must not disturb the BUDGET schedule
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    assert len(model.by_type("IfcCostItem")) == budget_items + 2
    assert {cs.PredefinedType for cs in model.by_type("IfcCostSchedule")} \
        == {"BUDGET", "TENDER"}


# ----------------------------------------------------------------------------
# Units per dimension (the shared _unit_scales / quantity_scale): the rate
# per RAW unit must use the declared volume unit, or the quantity's own.
# ----------------------------------------------------------------------------
import ifcopenshell.api.unit as _unit  # noqa: E402

CONC_MAP = {"project_ref": "B9", "codes": {
    "51": {"measure": "NetVolume", "unit": "CY", "item_number": "10"}}}
CONC_COSTS = {"51": {"cost": 1000.0, "labor_hours": None,
                     "unit_price": 100.0, "unit": "CY"}}


def _conc_ifc(volume, own_unit=None):
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    _unit.assign_unit(f)                       # mm length, m2, m3
    ftg = ifcopenshell.api.root.create_entity(f, ifc_class="IfcFooting",
                                              name="F-1")
    qto = ifcopenshell.api.pset.add_qto(f, product=ftg,
                                        name="Qto_FootingBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                   properties={"NetVolume": volume})
    if own_unit:
        u = _unit.add_conversion_based_unit(f, name=own_unit[0])
        u.ConversionFactor.ValueComponent = f.create_entity(
            u.ConversionFactor.ValueComponent.is_a(), own_unit[1])
        qto.Quantities[0].Unit = u
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    ifcopenshell.api.classification.add_reference(
        f, products=[ftg], identification="51", name="Concrete",
        classification=system)
    return f


def test_rate_uses_the_declared_volume_unit_not_length_cubed():
    model = _conc_ifc(10.0)                    # 10 m3 = 13.0795 CY
    report = estimate5d.embed_estimate(model, CONC_MAP, CONC_COSTS)
    assert report.extended_total == pytest.approx(1307.95, abs=0.01)
    (cs,) = model.by_type("IfcCostSchedule")
    (parent,) = [ci for rel in cs.Controls for ci in rel.RelatedObjects]
    (child,) = _children(parent)
    applied = child.CostValues[0].AppliedValue.wrappedValue
    assert applied * 10.0 == pytest.approx(1307.95, abs=0.01)


def test_rate_honours_a_quantity_s_own_unit():
    model = _conc_ifc(27.0, own_unit=("cubic foot", 0.3048 ** 3))
    report = estimate5d.embed_estimate(model, CONC_MAP, CONC_COSTS)
    assert report.extended_total == pytest.approx(100.0, abs=1e-6)


def _signals_ifc(n=2, code="SIG", counts=None):
    """`n` "Temp signal" proxies, each Count=1 (or `counts[i]`), under one
    code (#366)."""
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    ifcopenshell.api.unit.assign_unit(f)
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    for i in range(n):
        el = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcBuildingElementProxy", name=f"Temp signal {i + 1}")
        qto = ifcopenshell.api.pset.add_qto(f, product=el,
                                            name="Qto_BaseQuantities")
        ifcopenshell.api.pset.edit_qto(
            f, qto=qto, properties={"Count": counts[i] if counts else 1})
        ifcopenshell.api.classification.add_reference(
            f, products=[el], identification=code, name="Temp signal",
            classification=system)
    return f


def _child_totals(model):
    """AppliedValue x quantity per child — what a consumer sums."""
    (cs,) = model.by_type("IfcCostSchedule")
    (parent,) = [ci for rel in (cs.Controls or [])
                 for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]
    return [k.CostValues[0].AppliedValue.wrappedValue
            * k.CostQuantities[0].CountValue for k in _children(parent)]


@pytest.mark.parametrize("cfg,price,expected,takeoff_qty", [
    # #369 review: an LS item is 1 LS however many elements back it — the
    # takeoff said 1 LS while the estimate extended 2 x $50,000
    ({"measure": "Count", "unit": "LS"}, 50_000.0, 50_000.0, 1),
    # `count_as` states the pay count outright: 2 signals modelled, 1 paid
    ({"measure": "Count", "unit": "EA", "count_as": 1}, 900.0, 900.0, 1),
])
def test_lump_sum_and_count_as_price_the_capped_quantity(
        tmp_path, cfg, price, expected, takeoff_qty):
    from bimforge.bim.ifc_takeoff import build_takeoff
    model = _signals_ifc()
    tmap = {"codes": {"SIG": dict(cfg, item_number="0120")}}
    costs = {"SIG": {"cost": expected, "unit_price": price,
                     "unit": cfg["unit"]}}
    path = tmp_path / "sig.ifc"
    model.write(str(path))
    report = estimate5d.embed_estimate(model, tmap, costs)
    assert report.extended_total == pytest.approx(expected)
    assert report.by_code["SIG"]["variance_pct"] == pytest.approx(0.0)
    # the takeoff agrees on the pay quantity
    takeoff, _ = build_takeoff(str(path), tmap)
    assert takeoff["rows"][0]["quantity"] == takeoff_qty
    # each element keeps a child; the children sum to the parent's price
    totals = _child_totals(model)
    assert len(totals) == 2
    assert sum(totals) == pytest.approx(expected)
    assert totals[0] == pytest.approx(totals[1])


def test_weight_alias_prices_a_gross_weight_element():
    # #363: a hand-written map says plain Weight (the reinforcing Qto's
    # name); emit_ifc writes GrossWeight — the takeoff reads either, so
    # must the estimate
    model = _steel_gram_ifc()
    tmap = {"codes": {"STL-FAB": {"measure": "Weight", "unit": "CWT",
                                  "item_number": "0090"}}}
    costs = {"STL-FAB": {"cost": 100.0, "unit_price": 50.0, "unit": "CWT"}}
    report = estimate5d.embed_estimate(model, tmap, costs)
    assert not report.elements_missing_measure
    assert report.children == 1
    assert report.extended_total == pytest.approx(50.0 * 96.0 * KG_TO_CWT,
                                                  rel=1e-9)


@pytest.mark.parametrize("cfg,price,pay", [
    ({"measure": "Count", "unit": "LS"}, 50_000.0, 1.0),
    ({"measure": "Count", "unit": "EA", "count_as": 3}, 900.0, 3.0),
])
def test_lump_sum_over_zero_counts_is_reported_not_priced(cfg, price, pay):
    # elements whose Count sums to 0 leave nothing to spread a lump sum /
    # count_as over: extended stays $0, but the report must say why
    model = _signals_ifc(counts=[0, 0])
    tmap = {"codes": {"SIG": dict(cfg, item_number="0120")}}
    costs = {"SIG": {"cost": 1.0, "unit_price": price, "unit": cfg["unit"]}}
    report = estimate5d.embed_estimate(model, tmap, costs)
    assert report.zero_count_lump_sums == [("SIG", pay)]
    assert report.extended_total == 0.0


# ----------------------------------------------------------------------------
# The TENDER schedule: declared, UnitBasis, pay items, the governing code
# ----------------------------------------------------------------------------
def _parents(model):
    (cs,) = model.by_type("IfcCostSchedule")
    return [ci for rel in (cs.Controls or [])
            for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")]


def test_the_schedule_is_declared_to_the_project_and_stays_so_on_rerun():
    model = _pile_ifc()
    for _ in range(2):
        estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    (cs,) = model.by_type("IfcCostSchedule")
    (project,) = model.by_type("IfcProject")
    (rel,) = model.by_type("IfcRelDeclares")    # the old one went with it
    assert rel.RelatingContext == project
    assert list(rel.RelatedDefinitions) == [cs]


def test_awarded_stage_is_a_priced_bill_of_quantities():
    model = _pile_ifc()
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS, stage="awarded")
    (cs,) = model.by_type("IfcCostSchedule")
    assert (cs.PredefinedType, cs.Status) == ("PRICEDBILLOFQUANTITIES",
                                              "APPROVED")
    with pytest.raises(ValueError, match="stage"):
        estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS, stage="budget")


def test_unit_basis_is_one_raw_unit_of_the_quantity():
    # the pile's Length is native mm: AppliedValue is $ per 1 mm, and says so
    model = _pile_ifc()
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    (child,) = _children(_parents(model)[0])
    cv = child.CostValues[0]
    basis = cv.UnitBasis
    assert basis.ValueComponent.wrappedValue == 1.0
    assert basis.UnitComponent == ifcopenshell.util.unit.get_project_unit(
        model, "LENGTHUNIT")
    q = child.CostQuantities[0]
    total = (cv.AppliedValue.wrappedValue * q.LengthValue
             / basis.ValueComponent.wrappedValue)
    assert total == pytest.approx(10.0 * 12.5 * M_TO_LF, rel=1e-9)


@pytest.mark.parametrize("schema", ["IFC4", "IFC4X3_ADD2"])
def test_a_count_basis_is_one_each_and_rerun_leaves_no_orphans(schema):
    # IfcCountMeasure is a NUMBER in IFC4 but an INTEGER in IFC4X3: the
    # basis must be written as 1, not 1.0, or IFC4X3 refuses it
    model = _pile_ifc(schema=schema)
    tmap = {"project_ref": "B9", "codes": {
        "PILE-200W-FRN": {"measure": "Count", "unit": "EA",
                          "item_number": "7"}}}
    costs = {"PILE-200W-FRN": {"cost": 0.0, "labor_hours": None,
                               "unit_price": 900.0}}
    dims = None
    for _ in range(3):
        report = estimate5d.embed_estimate(model, tmap, costs)
        if dims is None:
            dims = len(model.by_type("IfcDimensionalExponents"))
    (child,) = _children(_parents(model)[0])
    cv = child.CostValues[0]
    basis = cv.UnitBasis
    assert basis.UnitComponent.is_a("IfcContextDependentUnit")
    assert basis.UnitComponent.Name == "EACH"
    # the money multiplies out: $900 per 1 EACH x Count 1
    total = (cv.AppliedValue.wrappedValue
             * child.CostQuantities[0].CountValue
             / basis.ValueComponent.wrappedValue)
    assert total == pytest.approx(900.0, rel=1e-9)
    assert report.extended_total == pytest.approx(900.0, rel=1e-9)
    assert all(model.get_inverse(m)
               for m in model.by_type("IfcMeasureWithUnit"))
    assert len([u for u in model.by_type("IfcContextDependentUnit")
                if u.Name == "EACH"]) == 1
    assert len(model.by_type("IfcDimensionalExponents")) == dims


def test_an_undeclared_unit_basis_is_one_unit_of_the_raw_size():
    # undeclared mass is kg, so the unit of the raw size is SI's KILO GRAM
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    beam = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBeam",
                                               name="B")
    qto = ifcopenshell.api.pset.add_qto(f, product=beam,
                                        name="Qto_BeamBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto,
                                   properties={"GrossWeight": 100.0})
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    ifcopenshell.api.classification.add_reference(
        f, products=[beam], identification="STL", name="Steel",
        classification=system)
    report = estimate5d.embed_estimate(f, {"project_ref": "B9", "codes": {
        "STL": {"measure": "GrossWeight", "unit": "KG"}}},
        {"STL": {"cost": 0.0, "labor_hours": None, "unit_price": 3.0}})
    (child,) = _children(_parents(f)[0])
    cv = child.CostValues[0]
    basis = cv.UnitBasis
    unit = basis.UnitComponent
    assert unit.is_a("IfcSIUnit")
    assert (unit.Prefix, unit.Name) == ("KILO", "GRAM")
    assert basis.ValueComponent.wrappedValue == 1.0   # undeclared mass is kg
    # 100 kg at $3/kg: a gram/kilogram mix-up would be off by 1000
    total = (cv.AppliedValue.wrappedValue
             * child.CostQuantities[0].WeightValue
             / basis.ValueComponent.wrappedValue)
    assert total == pytest.approx(300.0, rel=1e-9)
    assert report.extended_total == pytest.approx(300.0, rel=1e-9)


def _item_ifc():
    """A fence item in miniature: a frame (weight, priced) and two
    footings (volume, no rate of their own), all under item 5."""
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    ifcopenshell.api.unit.assign_unit(f)
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    made = {}
    for name, cls, qname, props, code in (
            ("Frame", "IfcMember", "Qto_MemberBaseQuantities",
             {"GrossWeight": 500.0}, "AC-STL"),
            ("Ftg 1", "IfcFooting", "Qto_FootingBaseQuantities",
             {"GrossVolume": 0.5}, "AC-FTG"),
            ("Ftg 2", "IfcFooting", "Qto_FootingBaseQuantities",
             {"GrossVolume": 0.5}, "AC-FTG")):
        el = ifcopenshell.api.root.create_entity(f, ifc_class=cls, name=name)
        qto = ifcopenshell.api.pset.add_qto(f, product=el, name=qname)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=props)
        ifcopenshell.api.classification.add_reference(
            f, products=[el], identification=code, name=code,
            classification=system)
        made[name] = el
    return f, made


ITEM_MAP = {"project_ref": "B9", "codes": {
    "AC-STL": {"measure": "GrossWeight", "unit": "KG", "item_number": "5"},
    "AC-FTG": {"measure": "GrossVolume", "unit": "M3", "item_number": "5"},
    "LOOSE": {"measure": "GrossVolume", "unit": "M3", "item_number": "6"}}}
ITEM_COSTS = {"AC-STL": {"cost": 0.0, "labor_hours": None,
                         "unit_price": 4.0}}


def test_unrated_codes_are_covered_at_zero_by_their_items_governing_code():
    model, els = _item_ifc()
    report = estimate5d.embed_estimate(model, ITEM_MAP, ITEM_COSTS)
    (parent,) = _parents(model)
    assert parent.Identification == "5"
    # the price stays on the steel: one child, the frame's weight
    (child,) = _children(parent)
    assert [q.Name for q in child.CostQuantities] == ["GrossWeight"]
    assert report.extended_total == pytest.approx(2000.0)
    # the footings are the pay item's, at $0, with no quantities of its own
    linked = {o.Name for rel in (parent.Controls or [])
              for o in rel.RelatedObjects}
    assert linked == {"Ftg 1", "Ftg 2"}
    assert not (parent.CostQuantities or []) and not (parent.CostValues or [])
    assert report.covered_by_item == {"AC-FTG": "5"}
    # an unrated code whose item prices nothing is still a missing rate
    assert report.codes_without_rate == ["LOOSE"]


def test_a_rerun_drops_the_governing_links_with_the_schedule():
    model, els = _item_ifc()
    for _ in range(2):
        estimate5d.embed_estimate(model, ITEM_MAP, ITEM_COSTS)
    for ftg in (els["Ftg 1"], els["Ftg 2"]):
        rels = [r for r in (ftg.HasAssignments or [])
                if r.is_a("IfcRelAssignsToControl")]
        assert len(rels) == 1


def test_a_pre_0_1_111_estimate_schedule_is_replaced_on_rerun():
    import ifcopenshell.api.cost as cost
    model = _pile_ifc()
    cost.add_cost_schedule(model, name="B9 estimate",
                           predefined_type="ESTIMATE")
    estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)
    assert [cs.Name for cs in model.by_type("IfcCostSchedule")] == ["B9 bid"]


@pytest.mark.parametrize("number,code,want", [
    ("31", "X", "31"), ("Item # 2", "X", "2"), ("item no. 7", "X", "7"),
    ("ITEM 12A", "X", "12A"), ("0055", "X", "0055"), ("", "MOB", "MOB"),
    (None, "MOB", "MOB"), ("Itemized 3", "X", "Itemized 3"),
    ("Item note 3", "X", "note 3"), ("Item No7", "X", "7"), ("Item-5", "X", "5")])
def test_pay_item_id_is_the_bare_item_number_else_the_code(number, code, want):
    from bimforge.bim.estimate5d import pay_item_id
    assert pay_item_id(number, code) == want


def test_the_tender_pay_item_is_the_bare_number():
    f = _pile_ifc()
    tmap = {"codes": {"PILE-200W-FRN": {**PILE_MAP["codes"]["PILE-200W-FRN"],
                                        "item_number": "Item # 55"}}}
    estimate5d.embed_estimate(f, tmap, PILE_COSTS)
    (cs,) = [c for c in f.by_type("IfcCostSchedule")]
    tops = {ci.Identification for rel in cs.Controls or []
            for ci in rel.RelatedObjects if ci.is_a("IfcCostItem")}
    assert tops == {"55"}


def _two_piles():
    model = _pile_ifc()
    p2 = ifcopenshell.api.root.create_entity(model, ifc_class="IfcPile",
                                             name="P-2")
    qto = ifcopenshell.api.pset.add_qto(model, product=p2,
                                        name="Qto_PileBaseQuantities")
    ifcopenshell.api.pset.edit_qto(model, qto=qto,
                                   properties={"Length": 6_250.0})
    ifcopenshell.api.classification.add_reference(
        model, products=[p2], identification="PILE-200W-FRN", name="",
        classification=model.by_type("IfcClassification")[0])
    return model


def _money(child):
    cv = child.CostValues[0]
    q = child.CostQuantities[0]
    return (cv.AppliedValue.wrappedValue * q[3]
            / cv.UnitBasis.ValueComponent.wrappedValue)


def test_residue_is_trimmed_so_the_children_sum_to_the_cost():
    # $10/LF x 18.75 m = $615.1575; the bid's cost is the rounded $615.16
    model = _two_piles()
    costs = {"PILE-200W-FRN": {**PILE_COSTS["PILE-200W-FRN"], "cost": 615.16}}
    report = estimate5d.embed_estimate(model, PILE_MAP, costs)
    kids = _children(_parents(model)[0])
    assert sum(_money(k) for k in kids) == pytest.approx(615.16, abs=1e-9)
    assert report.by_code["PILE-200W-FRN"]["extended"] == \
        pytest.approx(615.16, abs=1e-9)
    assert report.extended_total == pytest.approx(615.16, abs=1e-9)
    assert report.snapped_to_cost["PILE-200W-FRN"]["drift"] == \
        pytest.approx(10.0 * 18.75 * M_TO_LF - 615.16, abs=1e-9)


def test_a_real_variance_is_reported_not_trimmed():
    model = _pile_ifc()
    report = estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)  # 500
    (child,) = _children(_parents(model)[0])
    assert _money(child) == pytest.approx(10.0 * 12.5 * M_TO_LF, rel=1e-9)
    assert report.snapped_to_cost == {}


def test_an_item_with_no_elements_is_a_total_leaf():
    model = _pile_ifc()
    costs = {**PILE_COSTS,
             "items": {"Item # 1": {"cost": 7670.0,
                                    "description": "Mobilization"}}}
    report = estimate5d.embed_estimate(model, PILE_MAP, costs)
    tops = {ci.Identification: ci for ci in _parents(model)}
    assert set(tops) == {"0055", "1"}
    mob = tops["1"]
    assert mob.Name == "Mobilization"
    assert not _children(mob) and not (mob.CostQuantities or ())
    (cv,) = mob.CostValues
    assert cv.AppliedValue.wrappedValue == 7670.0 and cv.Category is None
    assert report.items_without_elements == {"1": 7670.0}
    assert report.extended_total == pytest.approx(
        7670.0 + 10.0 * 12.5 * M_TO_LF, rel=1e-9)
    assert report.parents == 2


def test_an_items_entry_that_elements_already_price_is_refused():
    model = _pile_ifc()
    with pytest.raises(ValueError, match="0055"):
        estimate5d.embed_estimate(model, PILE_MAP, {
            **PILE_COSTS, "items": {"0055": {"cost": 1.0}}})


def test_the_schedule_must_read_back_at_the_priced_total(monkeypatch):
    model = _pile_ifc()
    real = estimate5d._leaf_money
    monkeypatch.setattr(estimate5d, "_leaf_money",
                        lambda ci, scales: real(ci, scales) + 0.02)
    with pytest.raises(ValueError, match="not written"):
        estimate5d.embed_estimate(model, PILE_MAP, PILE_COSTS)


def test_a_rerun_with_items_leaves_one_of_each():
    model = _pile_ifc()
    costs = {**PILE_COSTS, "items": {"1": {"cost": 7670.0}}}
    for _ in range(2):
        estimate5d.embed_estimate(model, PILE_MAP, costs)
    assert sorted(ci.Identification for ci in _parents(model)) == \
        ["0055", "1"]
    assert len(model.by_type("IfcCostSchedule")) == 1


def _raw_unit_ifc(length_unit, measure, value):
    """A slab whose `measure` (NetArea / NetVolume) is `value` raw units in
    a file that declares ONLY a length unit ("mm" or "foot"): the area and
    volume units are undeclared, so the raw value is length^2 / length^3."""
    f = ifcopenshell.file(schema="IFC4")
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="p")
    if length_unit == "mm":
        lu = ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT",
                                               prefix="MILLI")
    else:
        lu = ifcopenshell.api.unit.add_conversion_based_unit(f, name="foot")
    ifcopenshell.api.unit.assign_unit(f, units=[lu])
    slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab",
                                               name="S")
    qto = ifcopenshell.api.pset.add_qto(f, product=slab,
                                        name="Qto_SlabBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={measure: value})
    system = ifcopenshell.api.classification.add_classification(
        f, classification="BidSchedule")
    ifcopenshell.api.classification.add_reference(
        f, products=[slab], identification="SLAB", name="Slab",
        classification=system)
    return f


FT = 0.3048
RAW_UNIT_CASES = [
    # (length unit, measure, raw value, pay unit, $/unit, priced total,
    #  the basis unit: (SI prefix, SI name), or a conversion factor in SI)
    ("mm", "NetArea", 1e7, "M2", 50.0, 500.0, ("MILLI", "SQUARE_METRE")),
    ("mm", "NetVolume", 1e9, "M3", 100.0, 100.0, ("MILLI", "CUBIC_METRE")),
    ("foot", "NetArea", 100.0, "M2", 50.0, 50.0 * 100 * FT ** 2, FT ** 2),
    ("foot", "NetVolume", 100.0, "M3", 100.0, 100.0 * 100 * FT ** 3,
     FT ** 3),
]


@pytest.mark.parametrize("lu,measure,raw,unit,price,want,basis_unit",
                         RAW_UNIT_CASES)
def test_an_undeclared_area_or_volume_reads_back_at_its_priced_total(
        lu, measure, raw, unit, price, want, basis_unit):
    model = _raw_unit_ifc(lu, measure, raw)
    tmap = {"project_ref": "B9", "codes": {
        "SLAB": {"measure": measure, "unit": unit}}}
    costs = {"SLAB": {"cost": 0.0, "labor_hours": None,
                      "unit_price": price}}
    for _ in range(3):                        # re-runs leave no orphans
        report = estimate5d.embed_estimate(model, tmap, costs)
    assert report.extended_total == pytest.approx(want, rel=1e-9)
    (child,) = _children(_parents(model)[0])
    cv = child.CostValues[0]
    # one raw unit, in a unit of the raw quantity's own size
    assert cv.UnitBasis.ValueComponent.wrappedValue == 1.0
    u = cv.UnitBasis.UnitComponent
    if isinstance(basis_unit, tuple):
        assert u.is_a("IfcSIUnit") and (u.Prefix, u.Name) == basis_unit
    else:
        assert u.is_a("IfcConversionBasedUnit")
        assert u.ConversionFactor.ValueComponent.wrappedValue == \
            pytest.approx(basis_unit, rel=1e-12)
        assert ifcopenshell.util.unit.get_unit_scale(u) == \
            pytest.approx(basis_unit, rel=1e-12)
    # ProjectCommand's NAIVE reading, AppliedValue x q / ValueComponent,
    # is the priced total, and so is the gate's unit-aware one
    assert _money(child) == pytest.approx(want, rel=1e-9)
    assert estimate5d._leaf_money(
        child, estimate5d._unit_scales(model)) == pytest.approx(want,
                                                                rel=1e-9)
    foot = 1 if lu == "foot" else 0           # the project's own unit
    made = 0 if isinstance(basis_unit, tuple) else 1
    assert len(model.by_type("IfcConversionBasedUnit")) == foot + made
    assert all(model.get_inverse(m)
               for m in model.by_type("IfcMeasureWithUnit"))
    # dropping the code removes the basis and every unit made for it
    estimate5d.embed_estimate(model, {"project_ref": "B9", "codes": {}}, {})
    assert len(model.by_type("IfcConversionBasedUnit")) == foot
    for kind in ("IfcMeasureWithUnit", "IfcSIUnit",
                 "IfcDimensionalExponents"):
        assert all(model.get_inverse(e) for e in model.by_type(kind)), kind


def test_the_unit_aware_reading_honours_an_si_base_basis():
    # a basis in the SI base unit valued at the raw unit's size (1e-6 m2
    # for a raw mm2): the gate takes both sides to SI, so this reads $500
    model = _raw_unit_ifc("mm", "NetArea", 1e7)
    estimate5d.embed_estimate(model, {"project_ref": "B9", "codes": {
        "SLAB": {"measure": "NetArea", "unit": "M2"}}},
        {"SLAB": {"cost": 0.0, "labor_hours": None, "unit_price": 50.0}})
    (child,) = _children(_parents(model)[0])
    child.CostValues[0].UnitBasis = model.create_entity(
        "IfcMeasureWithUnit",
        ValueComponent=model.create_entity("IfcAreaMeasure", 1e-6),
        UnitComponent=ifcopenshell.api.unit.add_si_unit(
            model, unit_type="AREAUNIT"))
    scales = estimate5d._unit_scales(model)
    assert estimate5d._leaf_money(child, scales) == \
        pytest.approx(500.0, rel=1e-9)


def _plural_ls():
    """PLURAL_MAP with its Count entry a $5,000 lump sum, and the code's
    cost the extension rounded to the cent."""
    lf, ea = PLURAL_MAP["codes"]["49-3020"]["measures"]
    tmap = {"project_ref": "B9", "codes": {"49-3020": {"measures": [
        dict(lf), {**ea, "unit": "LS"}]}}}
    want = 12.5 * 12.5 * M_TO_LF + 5000.0
    costs = {"49-3020": {"cost": round(want, 2), "labor_hours": None,
                         "unit_price": {"0055": 12.5, "0056": 5000.0},
                         "unit": {"0055": "LF", "0056": "LS"}}}
    return tmap, costs, want


def test_a_snap_never_moves_a_count_entry():
    tmap, costs, want = _plural_ls()
    bm = costs["49-3020"]["cost"]
    model = _pile_ifc(codes=("49-3020",))
    report = estimate5d.embed_estimate(model, tmap, costs)
    by_item = {p.Identification: _children(p) for p in _parents(model)}
    (ls,) = by_item["0056"]
    assert _money(ls) == 5000.0               # exact: the lump sum's price
    lf = sum(_money(k) for k in by_item["0055"])
    assert lf + _money(ls) == pytest.approx(bm, abs=1e-9)
    assert report.by_code["49-3020"]["extended"] == pytest.approx(bm,
                                                                  abs=1e-9)
    snap = report.snapped_to_cost["49-3020"]
    assert snap["drift"] == pytest.approx(want - bm, abs=1e-9)
    assert snap["cost"] == bm
    assert snap["scale_pct"] == pytest.approx(
        ((bm - 5000.0) / (want - 5000.0) - 1) * 100, rel=1e-9)


def test_an_all_count_code_is_never_snapped():
    tmap = {"project_ref": "B9", "codes": {"PILE-200W-FRN": {
        "measure": "Count", "unit": "LS", "item_number": "9"}}}
    model = _pile_ifc()
    report = estimate5d.embed_estimate(model, tmap, {"PILE-200W-FRN": {
        "cost": 5000.01, "labor_hours": None, "unit_price": 5000.0}})
    assert report.snapped_to_cost == {}
    (child,) = _children(_parents(model)[0])
    assert _money(child) == 5000.0


@pytest.mark.parametrize("extended,cost,want", [
    (100.01, 100.0, True), (100.0, 100.01, True),     # $0.01, both ways
    (100.02, 100.0, False), (100.0, 100.02, False),
    (0.02, 0.01, True)])
def test_the_residue_floor_is_a_cent_both_ways(extended, cost, want):
    assert estimate5d._is_residue(extended, cost) is want


def test_a_gap_past_the_residue_tolerance_is_not_snapped():
    # $1e5/LF x 18.75 m: a gap of 0.001% of the cost plus $1 is a variance
    assert estimate5d.RESIDUE_REL == 1e-5
    pile = {**PILE_COSTS["PILE-200W-FRN"], "unit_price": 1e5}
    ext = 1e5 * 18.75 * M_TO_LF
    for gap, snapped in ((estimate5d.RESIDUE_REL * ext + 1.0, False),
                         (estimate5d.RESIDUE_REL * ext * 0.9, True)):
        report = estimate5d.embed_estimate(_two_piles(), PILE_MAP, {
            "PILE-200W-FRN": {**pile, "cost": ext - gap}})
        assert bool(report.snapped_to_cost) is snapped


def _cap_map(cap_item):
    """A priced pile (item 0055) and an unrated CAP code on `cap_item`."""
    cap = {"measure": "Count", "unit": "EA"}
    if cap_item is not None:
        cap["item_number"] = cap_item
    return {"project_ref": "B9", "codes": {**PILE_MAP["codes"], "CAP": cap}}


@pytest.mark.parametrize("cap_item,item,code", [
    (None, "0055", "PILE-200W-FRN"),   # a priced code's pay item
    ("Item # 7", "7", "CAP"),          # an unrated code's (no priced parent)
    ("0055", "Item # 0055", "CAP"),    # a code covered by the priced one
    (None, "CAP", "CAP")])             # a bare code is its own pay item
def test_an_items_entry_a_map_entry_makes_is_refused_before_writing(
        cap_item, item, code):
    model = _pile_ifc(codes=("PILE-200W-FRN", "CAP"))
    with pytest.raises(ValueError, match=code):
        estimate5d.embed_estimate(model, _cap_map(cap_item), {
            **PILE_COSTS, "items": {item: {"cost": 1.0}}})
    assert not model.by_type("IfcCostSchedule")       # nothing mutated
    assert not model.by_type("IfcCostItem")


def test_items_normalising_to_one_pay_item_are_refused():
    model = _pile_ifc()
    with pytest.raises(ValueError, match="items"):
        estimate5d.embed_estimate(model, PILE_MAP, {
            **PILE_COSTS,
            "items": {"1": {"cost": 1.0}, "Item # 1": {"cost": 2.0}}})
    assert not model.by_type("IfcCostItem")


def test_an_items_entry_no_element_here_makes_is_a_lump_leaf():
    # MOB is in a shared map but no element carries it, so it makes no parent
    model = _pile_ifc()
    tmap = {"project_ref": "B9", "codes": {
        **PILE_MAP["codes"], "MOB": {"measure": "Count", "unit": "LS",
                                     "item_number": "1"}}}
    report = estimate5d.embed_estimate(model, tmap, {
        **PILE_COSTS, "items": {"1": {"cost": 7670.0}}})
    assert report.items_without_elements == {"1": 7670.0}
    mob = {ci.Identification: ci for ci in _parents(model)}["1"]
    assert not _children(mob)


def test_an_items_entry_is_still_refused_when_the_code_has_an_element():
    model = _pile_ifc(codes=("PILE-200W-FRN", "MOB"))
    tmap = {"project_ref": "B9", "codes": {
        **PILE_MAP["codes"], "MOB": {"measure": "Count", "unit": "LS",
                                     "item_number": "1"}}}
    with pytest.raises(ValueError, match="MOB"):
        estimate5d.embed_estimate(model, tmap, {
            **PILE_COSTS, "items": {"1": {"cost": 7670.0}}})
    assert not model.by_type("IfcCostSchedule")


def test_the_snap_tolerance_is_relative_to_the_measured_part():
    # $5,000 LS + ~$0.41 LF, cost $0.04 off: a real variance on the LF part
    tmap, costs, want = _plural_ls()
    costs["49-3020"]["unit_price"]["0055"] = 0.01
    ext = 0.01 * 12.5 * M_TO_LF + 5000.0
    costs["49-3020"]["cost"] = round(ext, 2) + 0.04
    report = estimate5d.embed_estimate(_pile_ifc(codes=("49-3020",)),
                                       tmap, costs)
    assert report.snapped_to_cost == {}


def test_a_credit_snaps_to_its_cost():
    costs = {"PILE-200W-FRN": {**PILE_COSTS["PILE-200W-FRN"],
                               "unit_price": -10.0, "cost": -615.16}}
    model = _two_piles()
    report = estimate5d.embed_estimate(model, PILE_MAP, costs)
    assert "PILE-200W-FRN" in report.snapped_to_cost
    assert report.by_code["PILE-200W-FRN"]["extended"] ==         pytest.approx(-615.16, abs=1e-9)


def _pile_with_sets(sets):
    """_pile_ifc's pile with its quantity sets replaced by {set: values}."""
    f = _pile_ifc()
    pile = f.by_type("IfcPile")[0]
    for rel in list(pile.IsDefinedBy or ()):
        if rel.RelatingPropertyDefinition.is_a("IfcElementQuantity"):
            ifcopenshell.api.pset.remove_pset(
                f, product=pile, pset=rel.RelatingPropertyDefinition)
    for name, values in sets.items():
        qto = ifcopenshell.api.pset.add_qto(f, product=pile, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=values)
    return f


def _cost_sets(f):
    """[[the set of each CostQuantities entry] per cost item that has one]."""
    out = []
    for ci in f.by_type("IfcCostItem"):
        if ci.CostQuantities:
            out.append([next(e.Name for e in f.get_inverse(q)
                             if e.is_a("IfcElementQuantity"))
                        for q in ci.CostQuantities])
    return out


def test_cost_items_reference_the_new_sets_only():
    """M.17: through the overlap the pile's Length is in the old set and its
    standard set; the cost item references the standard set's alone."""
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0},
        "BIMForge_BaseQuantities": {"Count": 1}})
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert _cost_sets(f) == [["Qto_PileBaseQuantities"]]


def test_a_file_from_before_references_its_old_set_once():
    f = _pile_with_sets({"Qto_BaseQuantities": {"Length": 12_500.0,
                                                "Count": 1}})
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert _cost_sets(f) == [["Qto_BaseQuantities"]]


def test_a_file_whose_standard_set_holds_part_never_mixes():
    # a 0.1.132-0.1.134 road corridor: a standard set beside the old one,
    # which alone has the element's Count
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0}})
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert _cost_sets(f) == [["Qto_BaseQuantities"]]


def test_the_report_names_the_new_sets():
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0},
        "BIMForge_BaseQuantities": {"Count": 1}})
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert (report.qto_sets, report.qto_sets_held_by) == ("new", None)


def test_the_report_names_the_element_that_keeps_the_old_sets():
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0}})
    pile = f.by_type("IfcPile")[0]
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert report.qto_sets == "old"
    assert report.qto_sets_held_by == (pile.GlobalId, "IfcPile")


def test_a_file_from_before_reads_old_naming_its_first_element():
    f = _pile_with_sets({"Qto_BaseQuantities": {"Length": 12_500.0,
                                                "Count": 1}})
    pile = f.by_type("IfcPile")[0]
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert report.qto_sets == "old"
    assert report.qto_sets_held_by == (pile.GlobalId, "IfcPile")


def test_a_type_level_old_set_does_not_hide_the_occurrence_quantity():
    # an older foreign file: the type carries Qto_BaseQuantities, which
    # alone has Count, and the occurrence states its own Length
    import ifcopenshell.api.type
    f = _pile_with_sets({"Qto_PileBaseQuantities": {"Length": 12_500.0}})
    pile = f.by_type("IfcPile")[0]
    ptype = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPileType",
                                                name="PT")
    ifcopenshell.api.type.assign_type(f, related_objects=[pile],
                                      relating_type=ptype)
    qto = ifcopenshell.api.pset.add_qto(f, product=ptype,
                                        name="Qto_BaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={
        "Length": 12_500.0, "Count": 1})
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert report.qto_sets == "old"
    assert report.elements_missing_measure == []
    assert _cost_sets(f) == [["Qto_PileBaseQuantities"]]


def test_body_geometry_validation_is_never_a_cost_set():
    f = _pile_with_sets({
        "Qto_PileBaseQuantities": {"Count": 1},
        "Qto_BodyGeometryValidation": {"Length": 12_500.0}})
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert report.children == 0
    assert report.elements_missing_measure == [
        ("P-1", "PILE-200W-FRN", "Length")]


def test_a_body_check_does_not_state_an_old_quantity():
    # the old set's Length is elsewhere only in Qto_BodyGeometryValidation,
    # which is no takeoff: the file is not new-sets, the old set is read
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Count": 1},
        "Qto_BodyGeometryValidation": {"Length": 12_500.0}})
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert report.qto_sets == "old"
    assert report.elements_missing_measure == []
    assert _cost_sets(f) == [["Qto_BaseQuantities"]]


def test_two_elements_each_read_by_the_rule():
    """A file that is not new-sets: the element with an old set reads it
    alone; the element without one reads its own new sets."""
    f = _pile_with_sets({
        "Qto_BaseQuantities": {"Length": 12_500.0, "Count": 1},
        "Qto_PileBaseQuantities": {"Length": 12_500.0}})
    site = f.by_type("IfcSite")[0]
    p2 = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPile",
                                             name="P-2")
    ifcopenshell.api.spatial.assign_container(f, products=[p2],
                                              relating_structure=site)
    qto = ifcopenshell.api.pset.add_qto(f, product=p2,
                                        name="Qto_PileBaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={
        "Length": 12_500.0, "Count": 1})
    ifcopenshell.api.classification.add_reference(
        f, products=[p2], identification="PILE-200W-FRN",
        name="PILE-200W-FRN",
        classification=f.by_type("IfcClassification")[0])
    report = estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    assert report.qto_sets == "old"
    by_name = {ci.Name: s for ci, s in zip(
        [c for c in f.by_type("IfcCostItem") if c.CostQuantities],
        _cost_sets(f))}
    assert by_name == {"P-1": ["Qto_BaseQuantities"],
                       "P-2": ["Qto_PileBaseQuantities"]}


def test_an_old_set_element_reads_a_name_only_its_standard_set_has(tmp_path):
    """A file that is not new-sets (a federated 0.1.134 pile beside a
    0.1.135 fill): the fill's old set has no LooseVolume, its standard set
    does. The old set ranks first, name by name, so the fill is priced off
    its standard set's quantity, once, as the takeoff pays it."""
    from bimforge.bim.ifc_takeoff import build_takeoff
    f = _pile_ifc(schema="IFC4X3_ADD2")
    pile = f.by_type("IfcPile")[0]
    qto = ifcopenshell.api.pset.add_qto(f, product=pile,
                                        name="Qto_BaseQuantities")
    ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={
        "Length": 12_500.0, "Count": 1})
    fill = ifcopenshell.api.root.create_entity(
        f, ifc_class="IfcEarthworksFill", name="F-1")
    ifcopenshell.api.spatial.assign_container(
        f, products=[fill], relating_structure=f.by_type("IfcSite")[0])
    for name, values in (
            ("Qto_BaseQuantities", {"Count": 1}),
            ("Qto_EarthworksFillBaseQuantities", {"LooseVolume": 2.0})):
        qto = ifcopenshell.api.pset.add_qto(f, product=fill, name=name)
        ifcopenshell.api.pset.edit_qto(f, qto=qto, properties=values)
    ifcopenshell.api.classification.add_reference(
        f, products=[fill], identification="FILL", name="FILL",
        classification=f.by_type("IfcClassification")[0])
    tmap = {"project_ref": "B9", "codes": {
        **PILE_MAP["codes"],
        "FILL": {"measure": "LooseVolume", "unit": "M3",
                 "item_number": "0060"}}}
    costs = {**PILE_COSTS, "FILL": {"cost": 20.0, "labor_hours": None,
                                    "unit_price": 10.0, "unit": "M3"}}
    path = tmp_path / "mixed.ifc"
    f.write(str(path))
    report = estimate5d.embed_estimate(f, tmap, costs)
    assert report.qto_sets == "old"
    assert report.elements_missing_measure == []
    by_name = {ci.Name: s for ci, s in zip(
        [c for c in f.by_type("IfcCostItem") if c.CostQuantities],
        _cost_sets(f))}
    assert by_name == {"P-1": ["Qto_BaseQuantities"],
                       "F-1": ["Qto_EarthworksFillBaseQuantities"]}
    takeoff, _ = build_takeoff(str(path), tmap)
    row = next(r for r in takeoff["rows"] if r["cost_code"] == "FILL")
    assert report.by_code["FILL"]["extended"] == pytest.approx(
        10.0 * row["quantity"])
    assert row["quantity"] == pytest.approx(2.0)


_EXAMPLES = Path(__file__).resolve().parents[2] / "author" / "examples"


@pytest.fixture(scope="module")
def built_estimates(tmp_path_factory):
    """{(spec, schema, old set): (estimated file, report)} for two
    shipped specs built through the registry, as this release writes them
    and with the old Qto_BaseQuantities put back, a 0.1.135 file (M.17)."""
    import copy

    from bimforge.author import paycodes as pc_mod
    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.families import registry as reg
    from bimforge.author.project import ProjectContext
    from bimforge.bim.ifc_takeoff import normalize_map
    from bimforge.bim.tests.test_standard_qto_readers import with_old_set

    out = tmp_path_factory.mktemp("overlap")
    built = {}
    for name in ("demo-box", "caltrans-b3-retaining-wall"):
        spec0 = reg.load_spec(_EXAMPLES / f"{name}.spec.yaml")
        for schema in ("IFC4X3_ADD2", "IFC4"):
            for legacy in (True, False):
                spec = copy.deepcopy(spec0)
                spec["project"]["schema"] = schema
                if schema == "IFC4":
                    spec["project"].pop("facility", None)
                ctx = ProjectContext.from_spec(spec["project"])
                pc = pc_mod.load(spec["paycodes"])
                al = reg.spec_alignments(spec)
                model = reg.get(spec["family"])(reg.spec_params(spec, al),
                                                ctx)
                reg.place_from_spec(model, spec, al)
                pc_mod.apply(model, pc)
                path = out / f"{name}-{schema}-{legacy}.ifc"
                emit_ifc(model, str(path), pc,
                         sweeps=spec["outputs"].get("ifc_sweeps"))
                tmap = pc.takeoff_map(model.codes_used())
                costs = {code: {"cost": 1000.0, "labor_hours": None,
                                "unit_price": 3.0}
                         for code in normalize_map(tmap)[0]}
                f = (with_old_set(path) if legacy
                     else ifcopenshell.open(str(path)))
                built[(name, schema, legacy)] = (
                    f, estimate5d.embed_estimate(f, tmap, costs))
    return built


@pytest.mark.parametrize("name", ["demo-box", "caltrans-b3-retaining-wall"])
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_a_built_model_is_priced_once_from_the_new_sets(built_estimates,
                                                        name, schema):
    from bimforge.author.standard_qto import LEGACY_SETS
    from bimforge.bim.ifc_takeoff import states_new_sets

    totals = {}
    for legacy in (True, False):
        f, report = built_estimates[(name, schema, legacy)]
        assert states_new_sets(f)
        assert report.qto_sets == "new"
        assert report.children > 0
        assert report.elements_missing_measure == []
        for sets in _cost_sets(f):
            assert len(sets) == 1
            assert not set(sets) & set(LEGACY_SETS)
        totals[legacy] = (report.extended_total, report.children)
    assert totals[True] == pytest.approx(totals[False])
