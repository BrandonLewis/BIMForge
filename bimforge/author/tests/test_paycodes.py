"""paycodes: validation, rule order, multi-code, weight density, map round-trip."""
import pytest

from bimforge.author.model import Element
from bimforge.author.paycodes import PayCodes, from_dict

pytest.importorskip("yaml")

FIXTURE = {
    "project_ref": "fixture-structure",
    "defaults": {"schedule": "Base Bid"},
    "rules": [
        # order matters: the wall rule must precede the generic footing rule,
        # or "RW2 footing seg 1" bills as a plain footing (ifc_qto lesson).
        {"match": r"retaining wall|^RW\d", "group": "wall"},
        {"match": r"(?i)footing", "ifc_class": "IfcFooting", "group": "footing"},
        {"match": r"(?i)pile", "ifc_class": "IfcPile", "group": "pile"},
        {"match": r"(?i)void", "group": "footing", "sign": -1},
        {"match": r"(?i)plate|saddle", "group": "steel"},
    ],
    "groups": {
        "wall": {"measure": "GrossVolume"},
        "footing": {"measure": "GrossVolume"},
        "pile": {},
        "steel": {"measure": "GrossWeight", "density_pcf": 490.0},
    },
    "codes": {
        "F-CONC": {"group": "footing", "measure": "GrossVolume", "unit": "CY",
                   "item_number": "0040"},
        "W-CONC": {"group": "wall", "measure": "GrossVolume", "unit": "CY"},
        # multi-code group: one element pays two items (furnish + drive)
        "P-FRN": {"group": "pile", "measure": "Length", "unit": "LF"},
        "P-DRV": {"group": "pile", "measure": "Count", "unit": "EA"},
        "S-STL": {"group": "steel", "measure": "GrossWeight", "unit": "LBS"},
    },
}


def test_classification_identity_defaults_and_overrides_and_round_trips():
    # default identity is BidSchedule (backward-compatible), not round-tripped
    pc = from_dict(FIXTURE)
    assert pc.source_system == "BidSchedule"
    assert pc.edition == ""
    default_map = pc.takeoff_map(["F-CONC"])
    assert "source_system" not in default_map and "edition" not in default_map

    # explicit identity is parsed and round-tripped through the takeoff map
    pc2 = from_dict({**FIXTURE, "source_system": "MasterFormat", "edition": "2020"})
    assert pc2.source_system == "MasterFormat"
    assert pc2.edition == "2020"
    doc = pc2.takeoff_map(["F-CONC"])
    assert doc["source_system"] == "MasterFormat"
    assert doc["edition"] == "2020"

    # yaml.safe_load parses an unquoted `edition: 2020` as an int; it must be
    # coerced to a string so it can't leak a non-string into IfcClassification.Edition
    pc3 = from_dict({**FIXTURE, "source_system": "MasterFormat", "edition": 2020})
    assert pc3.edition == "2020" and isinstance(pc3.edition, str)


def test_classification_source_is_explicit_else_the_known_publisher():
    from bimforge.author.paycodes import classification_source
    # the default system is the bid's own pay-code table
    assert classification_source("BidSchedule") == "Project pay codes"
    # the published systems by their publisher, whatever the spelling
    assert classification_source("MasterFormat") == "CSI/CSC"
    assert classification_source("masterformat") == "CSI/CSC"
    assert classification_source("Uniclass 2015") == "NBS"
    # an explicit source wins; an unknown system is left unset, never guessed
    assert classification_source("MasterFormat", "ARCAT") == "ARCAT"
    assert classification_source("Caltrans") is None

    # `source:` is parsed and round-tripped only when set
    pc = from_dict({**FIXTURE, "source": "Caltrans"})
    assert pc.source == "Caltrans"
    assert pc.takeoff_map(["F-CONC"])["source"] == "Caltrans"
    assert "source" not in from_dict(FIXTURE).takeoff_map(["F-CONC"])


def test_rule_order_first_match_wins():
    pc = from_dict(FIXTURE)
    assert pc.group_of("RW2 footing seg 1", "IfcFooting") == ("wall", 1)
    assert pc.group_of("abutment footing", "IfcFooting") == ("footing", 1)
    assert pc.group_of("footing sketch", "IfcAnnotation") == (None, 1)  # class gate
    assert pc.group_of("cell void", "IfcFooting")[1] == -1


def test_multi_code_classification():
    pc = from_dict(FIXTURE)
    el = Element("bent pile 3", ifc_class="IfcPile")
    assert pc.classify(el) == ["P-DRV", "P-FRN"]      # sorted, both codes
    assert pc.classify(Element("mystery", ifc_class="IfcWall")) == []


def test_apply_fills_weight_from_group_density():
    from bimforge.author.model import StructureModel
    from bimforge.author.paycodes import apply
    from bimforge.author.project import ProjectContext
    import uuid
    m = StructureModel("f", ProjectContext(name="f", guid_ns=uuid.UUID(int=1)))
    el = m.add(Element("base plate", quantities={"volume_cf": 2.0}))
    apply(m, from_dict(FIXTURE))
    assert el.classifications == ["S-STL"]
    assert el.quantities["weight_lb"] == pytest.approx(980.0)


def test_validation_errors_reported_together():
    bad = {
        "rules": [{"match": "(", "group": "ghost", "sign": 3}],
        "groups": {"g": {"measure": "Sideways"}},
        "codes": {
            "A": {"group": "ghost", "measure": "GrossVolume", "unit": "CY"},
            "B": {"group": "g", "measure": "Nope", "unit": "CY"},
            "C": {"group": "g", "measure": "GrossWeight", "unit": "LBS"},
            "D": {"group": "g", "measure": "GrossVolume"},
        },
    }
    with pytest.raises(ValueError) as exc:
        from_dict(bad)
    msg = str(exc.value)
    for frag in ("bad regex", "sign must be", "unknown measure", "not in groups",
                 "density_pcf", "needs a pay unit"):
        assert frag in msg, f"missing {frag!r} in: {msg}"


def test_takeoff_map_round_trips_through_normalize_map():
    pc = from_dict(FIXTURE)
    tmap = pc.takeoff_map(["F-CONC", "P-FRN", "P-DRV", "S-STL"])
    assert tmap["project_ref"] == "fixture-structure"
    assert tmap["codes"]["F-CONC"] == {"measure": "GrossVolume", "unit": "CY",
                                       "item_number": "0040"}
    assert tmap["codes"]["S-STL"]["measure"] == "GrossWeight"
    pytest.importorskip("ifcopenshell")
    from bimforge.bim.ifc_takeoff import normalize_map
    codes_cfg, defaults, entries = normalize_map(tmap)   # must not raise
    assert set(codes_cfg) == {"F-CONC", "P-FRN", "P-DRV", "S-STL"}
    assert defaults == {"schedule": "Base Bid"}
    assert all(v is None for v in entries.values())      # singular form


def test_measure_weight_resolves_to_the_gross_weight_qto_emit_ifc_writes(tmp_path):
    """#363: a code declared `measure: Weight` (Qto_ReinforcingElementBaseQuantities'
    name for it) must take off against the GrossWeight Qto emit_ifc writes —
    the map normalises Weight to GrossWeight, and the takeoff treats the two
    as aliases. A 2 cf plate at 490 pcf pays 980 LBS."""
    import uuid
    pytest.importorskip("ifcopenshell")
    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.model import StructureModel
    from bimforge.author.paycodes import apply
    from bimforge.author.primitives import Prism
    from bimforge.author.project import ProjectContext
    from bimforge.bim.ifc_takeoff import build_takeoff

    pc = from_dict({
        "rules": [{"match": r"(?i)plate", "group": "steel"}],
        "groups": {"steel": {"measure": "Weight", "density_pcf": 490.0}},
        "codes": {"S-STL": {"group": "steel", "measure": "Weight", "unit": "LBS"}},
    })
    assert pc.codes["S-STL"]["measure"] == "GrossWeight"
    assert pc.groups["steel"]["measure"] == "GrossWeight"
    m = StructureModel("f", ProjectContext(name="f", epsg=2226, base_e=6_594_000.0,
                                           base_n=1_943_000.0, base_h=200.0,
                                           guid_ns=uuid.UUID(int=1)))
    p = Prism("base plate", [(0, 0), (2, 0), (2, 1), (0, 1)], z_bot=0.0, z_top=1.0,
              ifc="IfcPlate")
    m.add(Element.from_geometry(p.name, p, ifc_class="IfcPlate"))
    apply(m, pc)
    out = tmp_path / "plate.ifc"
    emit_ifc(m, str(out), pc)
    tmap = pc.takeoff_map(m.codes_used())
    assert tmap["codes"]["S-STL"]["measure"] == "GrossWeight"
    takeoff, warnings = build_takeoff(str(out), tmap)
    (row,) = takeoff["rows"]
    assert row["unit"] == "LBS"
    assert row["quantity"] == pytest.approx(980.0, rel=1e-6)
    assert not warnings
    # a hand-written map that still says `Weight` reads the same Qto
    takeoff2, warnings2 = build_takeoff(
        str(out), {"codes": {"S-STL": {"measure": "Weight", "unit": "LBS"}}})
    assert takeoff2["rows"][0]["quantity"] == pytest.approx(980.0, rel=1e-6)
    assert not warnings2


def test_outer_surface_area_is_a_known_measure():
    """A coating paid by the face it covers (anti-graffiti, sealer) sums the
    OuterSurfaceArea emit_ifc writes from `surface_sf`."""
    pc = from_dict({
        "rules": [{"match": r"(?i)wall", "group": "coat"}],
        "groups": {"coat": {"measure": "OuterSurfaceArea"}},
        "codes": {"C-AG": {"group": "coat", "measure": "OuterSurfaceArea", "unit": "SF"}},
    })
    assert pc.codes["C-AG"]["measure"] == "OuterSurfaceArea"


def test_takeoff_sums_outer_surface_area(tmp_path):
    import uuid
    pytest.importorskip("ifcopenshell")
    from bimforge.author.emit_ifc import emit_ifc
    from bimforge.author.model import StructureModel
    from bimforge.author.paycodes import apply
    from bimforge.author.primitives import Prism
    from bimforge.author.project import ProjectContext
    from bimforge.bim.ifc_takeoff import build_takeoff

    pc = from_dict({
        "rules": [{"match": r"(?i)wall", "group": "coat"}],
        "groups": {"coat": {"measure": "OuterSurfaceArea"}},
        "codes": {"C-AG": {"group": "coat", "measure": "OuterSurfaceArea", "unit": "SF"}},
    })
    m = StructureModel("f", ProjectContext(name="f", epsg=2226, base_e=6_594_000.0,
                                           base_n=1_943_000.0, base_h=200.0,
                                           guid_ns=uuid.UUID(int=1)))
    p = Prism("wall panel", [(0, 0), (10, 0), (10, 1), (0, 1)], z_bot=0.0, z_top=6.0,
              ifc="IfcWall")
    m.add(Element.from_geometry(p.name, p, ifc_class="IfcWall",
                                quantities={"surface_sf": 120.0}))
    apply(m, pc)
    out = tmp_path / "wall.ifc"
    emit_ifc(m, str(out), pc)
    takeoff, warnings = build_takeoff(str(out), pc.takeoff_map(m.codes_used()))
    (row,) = takeoff["rows"]
    assert row["unit"] == "SF"
    # EPSG 2226 is in US survey feet and SF converts by the international
    # foot: 4 ppm, the same on every area measure
    assert row["quantity"] == pytest.approx(120.0, rel=1e-5)
    assert not warnings

def test_a_code_may_pay_by_formworkarea():
    # a form item by the formed area (G.8), beside the pour by volume, off
    # one footing; the generated map carries the measure to the takeoff
    pc = from_dict({**FIXTURE, "codes": {**FIXTURE["codes"],
        "F-FORM": {"group": "footing", "measure": "FormworkArea", "unit": "SF",
                   "item_number": "footing.form"}}})
    el = Element("F1 footing", ifc_class="IfcFooting")
    assert "F-FORM" in pc.classify(el) and "F-CONC" in pc.classify(el)
    assert pc.takeoff_map(["F-FORM"])["codes"]["F-FORM"]["measure"] == "FormworkArea"
