"""Every IFC bimforge writes passes `est-bim validate`'s failing sections:
the schema, its WHERE rules and its global rules (#94, C.7), buildingSMART's
alignment checks (C.12), the gate's structure checks and the takeoff
contract (C.11).

The examples, and the conformance specs (conformance_specs/: the families no
example builds, and options the examples leave off), are built as a user
builds them, on IFC4X3 and on IFC4; every registered family is among
them. The 4D and 5D writers then embed into a built example, federate
merges two, and a schedule rebuild carries a downstream tool's update
forward. A finding here
is a file a third-party tool may refuse, so the gate is strict: no statement.

With BIMFORGE_CONFORMANCE_OUT set, each file checked is also written there
as <name>.ifc (<name>-ifc4.ifc on IFC4), for buildingSMART's normative rules
(scripts/bsi_rules.py).
"""
from __future__ import annotations

import dataclasses
import os
from importlib.resources import files
from pathlib import Path

import pytest

ifcopenshell = pytest.importorskip("ifcopenshell")
yaml = pytest.importorskip("yaml")
# validate's takeoff section: without it no file here could be clean
pytest.importorskip("ifctester.ids")

import ifcopenshell.guid  # noqa: E402

from bimforge.author.gate import alignment_issues  # noqa: E402

from bimforge.bim.tests._conformance import (  # noqa: E402
    CONFORMANCE_SPECS, EXAMPLES, IFC4, SCHEMAS, VARIANTS, X3,
    schemas_of)


def test_no_conformance_spec_shadows_an_example():
    """The suite copies the examples and the conformance specs into one
    directory: a shared name would build one in place of the other."""
    assert not set(EXAMPLES) & set(VARIANTS)
    example_files = {e.name for e in (files("bimforge.author") / "examples")
                     .iterdir()}
    assert not example_files & {p.name for p in CONFORMANCE_SPECS.iterdir()}


def _family_of(spec_path) -> str:
    return yaml.safe_load(Path(spec_path).read_text("utf-8"))["family"]


def test_every_shipped_family_is_built_by_the_suite():
    """Every family the package ships (not a third party's, installed by
    entry point) is built by an example or a conformance spec."""
    from bimforge.author.families.registry import _shipped
    examples = files("bimforge.author") / "examples"
    built_families = {_family_of(examples / f"{n}.spec.yaml") for n in EXAMPLES}
    built_families |= {_family_of(CONFORMANCE_SPECS / f"{n}.spec.yaml")
                       for n in VARIANTS}
    missing = sorted(set(_shipped()) - built_families)
    assert not missing, (f"families no example or conformance spec builds: "
                         f"{missing}; add one under {CONFORMANCE_SPECS.name}/")


def _label(name: str, schema: str) -> str:
    """The name the file is written under for the normative rules."""
    return name if schema == X3 else f"{name}-ifc4"


def _schema_of(schema: str) -> str:
    """What ifcopenshell reports as file.schema for `schema`."""
    return "IFC4X3" if schema == X3 else schema


def test_a_spec_names_the_schemas_it_is_built_on(tmp_path):
    """A variant IFC4 cannot write names IFC4X3 alone; one that names none
    is built on both; and the key does not stop the spec building."""
    from bimforge.author.families.registry import build_from_spec
    examples = files("bimforge.author") / "examples"
    for entry in examples.iterdir():
        if entry.name.startswith("demo-box."):
            (tmp_path / entry.name).write_text(entry.read_text("utf-8"),
                                               "utf-8")
    spec = tmp_path / "demo-box.spec.yaml"
    doc = yaml.safe_load(spec.read_text("utf-8"))
    assert schemas_of(doc, "demo-box") == SCHEMAS
    doc["conformance"] = {"schemas": [X3]}
    assert schemas_of(doc, "demo-box") == (X3,)
    spec.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    assert build_from_spec(str(spec), check_only=True) == 0


@pytest.mark.parametrize("schemas, match", [
    ([], "names no schema"),
    (["IFC4X3"], r"\['IFC4X3'\] not among"),
])
def test_a_spec_naming_no_schema_the_suite_builds_is_refused(schemas, match):
    with pytest.raises(ValueError,
                       match=f"demo-box: conformance.schemas {match}"):
        schemas_of({"conformance": {"schemas": schemas}}, "demo-box")


def _clean(f, name):
    """validate's verdict on f is clean: no finding in a failing section,
    every check in them run and every rule evaluated. `name` writes f for
    the normative rules; None for a hand-built fixture, whose own shortcuts
    they would report."""
    import tempfile

    from bimforge.bim.validate import FAILING, validate
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "f.ifc"
        f.write(str(path))
        # the overlap section is advisory, never the verdict, and measures
        # every body: test_overlap_examples records what it finds
        r = validate(path, overlap=False)
    secs = r["sections"]
    # the gate's lines carry their own check name
    found = [f"{s}: {x['message']}"
             + (f" [{x['instance']}]" if "instance" in x else "")
             for s in FAILING if secs[s]["status"] == "fail"
             for x in secs[s]["findings"]]
    found += [f"{s}: not run ({secs[s]['reason']})" for s in FAILING
              if secs[s]["status"] == "not run"]
    if secs["rules"].get("unevaluated"):
        found.append(f"rules: {secs['rules']['unevaluated']} unevaluated")
    assert r["verdict"] == "clean", (f"verdict {r['verdict']}:\n"
                                     + "\n".join(found[:20]))
    if name and (out := os.environ.get("BIMFORGE_CONFORMANCE_OUT")):
        Path(out).mkdir(parents=True, exist_ok=True)
        f.write(str(Path(out) / f"{name}.ifc"))


def _built_or_skip(built, name, schema):
    if (name, schema) not in built:
        pytest.skip(f"{name} names the schemas it is built on")
    if isinstance(built[name, schema], str):
        pytest.skip(built[name, schema])
    return built[name, schema]


def _spec_doc(name: str) -> dict:
    """The spec `name` is built from: a conformance spec or an example."""
    p = CONFORMANCE_SPECS / f"{name}.spec.yaml"
    text = (p.read_text("utf-8") if p.exists() else
            (files("bimforge.author") / "examples" / f"{name}.spec.yaml")
            .read_text("utf-8"))
    return yaml.safe_load(text)


def _qsets(el) -> dict:
    """{set name: {quantity name: (entity, value)}} of el's own sets."""
    out = {}
    for rel in el.IsDefinedBy or ():
        d = rel.RelatingPropertyDefinition
        if rel.is_a("IfcRelDefinesByProperties") and \
                d.is_a("IfcElementQuantity"):
            out[d.Name] = {q.Name: (q.is_a(), q[3]) for q in d.Quantities or ()
                           if q.is_a("IfcPhysicalSimpleQuantity")}
    return out


def _carriers(d) -> tuple[list, list]:
    """(the occurrences, the type objects) quantity set d is defined on."""
    occ = [o for r in getattr(d, "DefinesOccurrence", None) or ()
           for o in r.RelatedObjects or ()]
    return occ, list(getattr(d, "DefinesType", None) or ())


def _standard_set_findings(f) -> list[str]:
    """QTY001 as bimforge holds itself to it (M.17), on every quantity set
    in the file, whatever carries it: a Qto_ set is on an element
    occurrence (never on a type object, QTO_OCCURRENCEDRIVEN on IFC4, nor on
    a non-element); it is the standard set the templates apply to the
    element's class, holding only its template's names in its template's
    entities, MethodOfMeasurement BaseQuantities (so the old generic two,
    not written from 0.1.136, are findings); and no name is in both of an
    element's new sets."""
    from bimforge.author.standard_qto import (BIMFORGE_SET, LEGACY_SETS,
                                              standard_set,
                                              template_quantities)
    found = []
    for d in f.by_type("IfcElementQuantity"):
        occ, types = _carriers(d)
        if not d.Name.startswith("Qto_"):
            continue
        for o in types + [o for o in occ if not o.is_a("IfcElement")]:
            found.append(f"{o.Name} ({o.is_a()}) {d.Name}: a Qto_ set on "
                         f"{'a type object' if o in types else 'a non-element'}")
        if d.Name in LEGACY_SETS:
            found.append(f"{d.Name} #{d.id()}: the old generic set "
                         f"(not written from 0.1.136)")
            continue
        if d.MethodOfMeasurement != "BaseQuantities":
            found.append(f"{d.Name} #{d.id()}: MethodOfMeasurement "
                         f"{d.MethodOfMeasurement!r}")
        for el in (o for o in occ if o.is_a("IfcElement")):
            where = f"{el.Name} ({el.is_a()}) {d.Name}"
            std = standard_set(f.schema, el.is_a())
            if d.Name != std:
                found.append(f"{where}: not the class's standard set ({std})")
                continue
            tpl = template_quantities(f.schema, d.Name)
            for q in d.Quantities or ():
                if tpl.get(q.Name) != q.is_a():
                    found.append(f"{where}.{q.Name}: a {q.is_a()}; the "
                                 f"template has {tpl.get(q.Name)}")
    for el in f.by_type("IfcElement"):
        sets = _qsets(el)
        own = set(sets.get(BIMFORGE_SET, {}))
        for s, quantities in sets.items():
            if s not in LEGACY_SETS and s != BIMFORGE_SET                     and own & set(quantities):
                found.append(f"{el.Name}: {sorted(own & set(quantities))} "
                             f"stated in {s} and {BIMFORGE_SET}")
    return found


def _moves_findings(f, legacy: str) -> list[str]:
    """Every quantity of the old set `legacy`, on whatever object carries
    it, is, by qto_moves.json, in the set and name that object states it
    in now, the same entity and value."""
    from bimforge.author.standard_qto import moved
    found = []
    for d in f.by_type("IfcElementQuantity"):
        if d.Name != legacy:
            continue
        occ, types = _carriers(d)
        for o in occ + types:
            sets = _qsets(o) if o in occ else {}
            for q in d.Quantities or ():
                if not q.is_a("IfcPhysicalSimpleQuantity"):
                    continue
                ent, name, value = q.is_a(), q.Name, q[3]
                dest = moved(f.schema, o.is_a(), f"{legacy}.{name}")
                if dest is None:
                    found.append(f"{o.Name} ({o.is_a()}): qto_moves.json has "
                                 f"no move for {legacy}.{name}")
                    continue
                s, n = dest.split(".", 1)
                got = sets.get(s, {}).get(n)
                if got is None or got[0] != ent or abs(float(got[1]) - float(
                        value)) > 1e-9 * max(abs(float(value)), 1e-12):
                    found.append(f"{o.Name} ({o.is_a()}): {legacy}.{name} = "
                                 f"{value} moves to {dest}, which is {got}")
    return found


def _with_old_set(path):
    """The IFC at `path` with its old Qto_BaseQuantities put back, as
    0.1.135 and older wrote it (by qto_moves.json)."""
    from bimforge.bim.tests.test_standard_qto_readers import with_old_set
    return with_old_set(path)


def _without_sets(path, drop):
    """The IFC at `path` (or the file `path`) with the quantity sets
    `drop(name)` picks removed."""
    f = path if isinstance(path, ifcopenshell.file) else \
        ifcopenshell.open(str(path))
    for rel in list(f.by_type("IfcRelDefinesByProperties")):
        d = rel.RelatingPropertyDefinition
        if d.is_a("IfcElementQuantity") and drop(d.Name):
            quantities = list(d.Quantities or ())
            f.remove(rel)
            f.remove(d)
            for q in quantities:
                f.remove(q)
    return f


def _pay(f, tmap) -> list:
    """The takeoff's rows: code, item, unit, quantity, and each element's
    GlobalId and value."""
    from bimforge.bim.ifc_takeoff import _build_takeoff
    takeoff, _ = _build_takeoff(f, tmap)
    return [(r["cost_code"], r["item_number"], r["unit"], r["quantity"],
             sorted((e["global_id"], None if e["value_si"] is None
                     else round(e["value_si"], 9)) for e in r["elements"]))
            for r in takeoff["rows"]]


def _qto_file(schema):
    """A file with one IfcWall written as bimforge writes it: its standard
    set and BIMForge_BaseQuantities."""
    from bimforge.author.standard_qto import BIMFORGE_SET, write_set
    f = ifcopenshell.file(schema=schema)
    wall = f.create_entity("IfcWall", GlobalId=ifcopenshell.guid.new(),
                           Name="W")
    write_set(f, wall, "Qto_WallBaseQuantities",
              [("IfcQuantityLength", "Length", 3.0, None)])
    write_set(f, wall, BIMFORGE_SET,
              [("IfcQuantityLength", "Height", 1.0, None)])
    return f, wall


@pytest.mark.parametrize("schema", SCHEMAS)
def test_a_wall_written_as_bimforge_writes_it_has_no_finding(schema):
    f, _wall = _qto_file(schema)
    assert _standard_set_findings(f) == []


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("set_name", ["Qto_WallBaseQuantities",
                                      "Qto_BaseQuantities"])
def test_a_qto_set_on_a_type_is_a_finding(schema, set_name):
    """QTY001 reads type objects too (on IFC4, QTO_OCCURRENCEDRIVEN: a
    quantity is the occurrence's): bimforge writes none on a type."""
    from bimforge.author.standard_qto import write_set
    f, _wall = _qto_file(schema)
    wt = f.create_entity("IfcWallType", GlobalId=ifcopenshell.guid.new(),
                         Name="WT", PredefinedType="NOTDEFINED")
    write_set(f, wt, set_name, [("IfcQuantityLength", "Length", 3.0, None)])
    found = _standard_set_findings(f)
    assert "WT (IfcWallType)" in found[0], found
    # the old generic set is a finding of its own (not written from 0.1.136)
    assert len(found) == (2 if set_name == "Qto_BaseQuantities" else 1), found


@pytest.mark.parametrize("schema", SCHEMAS)
def test_a_qto_set_on_a_non_element_is_a_finding(schema):
    from bimforge.author.standard_qto import write_set
    f, _wall = _qto_file(schema)
    site = f.create_entity("IfcSite", GlobalId=ifcopenshell.guid.new(),
                           Name="S")
    write_set(f, site, "Qto_SiteBaseQuantities",
              [("IfcQuantityArea", "GrossArea", 3.0, None)])
    found = _standard_set_findings(f)
    assert len(found) == 1 and "S (IfcSite)" in found[0], found


@pytest.mark.parametrize("schema", SCHEMAS)
def test_only_a_qto_set_is_held_to_its_method_of_measurement(schema):
    from bimforge.author.standard_qto import BIMFORGE_SET
    f, _wall = _qto_file(schema)
    for q in f.by_type("IfcElementQuantity"):
        q.MethodOfMeasurement = "Other"
    found = _standard_set_findings(f)
    assert len(found) == 1 and "Qto_WallBaseQuantities" in found[0]         and BIMFORGE_SET not in found[0], found


@pytest.mark.parametrize("schema", SCHEMAS)
def test_an_old_set_on_a_non_element_has_no_move(schema):
    from bimforge.author.standard_qto import write_set
    f, _wall = _qto_file(schema)
    site = f.create_entity("IfcSite", GlobalId=ifcopenshell.guid.new(),
                           Name="S")
    write_set(f, site, "Qto_BaseQuantities",
              [("IfcQuantityArea", "GrossArea", 3.0, None)])
    found = _moves_findings(f, "Qto_BaseQuantities")
    assert len(found) == 1 and "S (IfcSite)" in found[0], found


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", EXAMPLES + VARIANTS)
def test_every_quantity_is_in_its_standard_set_or_bimforges(built, name,
                                                            schema):
    """M.17, on every output: each standard set is the class's, holds only
    its template's names, no name is in both new sets, and the old generic
    set is not written (0.1.136)."""
    f = ifcopenshell.open(str(_built_or_skip(built, name, schema)))
    assert _standard_set_findings(f) == []


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", EXAMPLES + VARIANTS)
def test_every_element_carries_a_fingerprint_that_holds(built, name, schema):
    """C.16, on every output: each element has its BIMForge_Fingerprint,
    and the file as written and read back matches it, so a returned file
    shows an edit to one of ours, and nothing else."""
    from bimforge.bim import fingerprint
    f = ifcopenshell.open(str(_built_or_skip(built, name, schema)))
    els = f.by_type("IfcElement")
    assert els
    bad = {e.Name: fingerprint.changes(e) for e in els
           if fingerprint.changes(e) != []}
    assert bad == {}


def _built_with_map(built, name, schema):
    """(the IFC `name` built on `schema`, the takeoff map it wrote)."""
    path = _built_or_skip(built, name, schema)
    doc = _spec_doc(name)
    rel = (doc.get("outputs") or {}).get("takeoff_map")
    if not rel:
        pytest.skip(f"{name} writes no takeoff map")
    tmp = Path(path).parents[len(Path(doc["outputs"]["ifc"]).parts) - 1]
    return path, yaml.safe_load((tmp / rel).read_text("utf-8"))


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", EXAMPLES + VARIANTS)
def test_the_takeoff_is_one_from_either_set_family(built, name, schema):
    """M.17: the new sets alone (this release's file), all three (a
    0.1.135 file) and the old set alone (a file from before) give one
    takeoff, row by row and element by element: the readers still read
    an older file's old set, last."""
    from bimforge.author.standard_qto import LEGACY_SETS
    path, tmap = _built_with_map(built, name, schema)
    f = ifcopenshell.open(str(path))
    assert not {q.Name for q in f.by_type("IfcElementQuantity")} \
        & set(LEGACY_SETS)
    every = _pay(f, tmap)
    assert _pay(_with_old_set(path), tmap) == every
    assert _pay(_without_sets(_with_old_set(path),
                              lambda n: n not in LEGACY_SETS), tmap) == every


def test_a_facility_part_holds_its_elements_on_ifc4x3(built):
    """The demo-box-facility-part variant keeps the IfcFacilityPartCommon
    writer built: its part, under the facility, holds the footings."""
    import ifcopenshell.util.element as E
    f = ifcopenshell.open(str(_built_or_skip(built, "demo-box-facility-part",
                                             X3)))
    (part,) = f.by_type("IfcFacilityPartCommon")
    assert (part.Name, part.UsageType) == ("Demo Footings", "REGION")
    assert part.Decomposes[0].RelatingObject.is_a() == "IfcFacility"
    footings = f.by_type("IfcFooting")
    assert len(footings) == 2
    assert all(E.get_container(el) == part for el in footings)


def test_ifc4_writes_the_facility_part_as_a_building_storey(built):
    """IFC4 has no facility: the same spec writes a building and storey,
    and the storey holds the footings."""
    import ifcopenshell.util.element as E
    f = ifcopenshell.open(str(_built_or_skip(built, "demo-box-facility-part",
                                             IFC4)))
    assert f.schema == "IFC4"
    (storey,) = f.by_type("IfcBuildingStorey")
    assert storey.Decomposes[0].RelatingObject.is_a() == "IfcBuilding"
    assert all(E.get_container(el) == storey
               for el in f.by_type("IfcFooting"))


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", EXAMPLES + VARIANTS)
def test_every_spec_builds_conformant(built, name, schema):
    """Each example and conformance spec, built on each schema it names,
    is a file validate calls clean."""
    if (name, schema) not in built:
        pytest.skip(f"{name} names the schemas it is built on")
    if isinstance(built[name, schema], str):
        pytest.skip(built[name, schema])
    f = ifcopenshell.open(str(built[name, schema]))
    assert f.schema == _schema_of(schema)
    _clean(f, _label(name, schema))


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("name", ["sacramento-county-9-26h-headwall",
                                  "pipe-supports"])
def test_the_options_are_inside_the_takeoff_contract(built, name, schema):
    """The options these specs carry (the 9-26H headwall's rack and
    guardrail, the pipe supports' steel) are classified, so the failing
    takeoff section holds their quantities: the advisory coverage section
    names nothing but the pipe supports' casing, reference geometry the
    family leaves unpaid on purpose (named so no pay rule matches it)."""
    if (name, schema) not in built:
        pytest.skip(f"{name} names the schemas it is built on")
    if isinstance(built[name, schema], str):
        pytest.skip(built[name, schema])
    from bimforge.bim.validate import validate
    r = validate(built[name, schema], overlap=False)
    unpaid =[x.get("instance", x["check"])
              for x in r["sections"]["coverage"]["findings"]
              if "(REFERENCE)" not in x.get("instance", "")]
    assert unpaid == []


def test_the_alignment_checks_have_an_alignment_to_check(built):
    """The bridge carries the examples' alignment, so the alignment checks
    in `_clean` are not passing on files that have none."""
    f = ifcopenshell.open(str(built["bridge-standard", X3]))
    assert f.by_type("IfcAlignment")
    assert not alignment_issues(f)


def _schedule():
    from bimforge.bim.schedule_model import CanonicalSchedule, ScheduleTask
    return CanonicalSchedule(
        name="BL", start_date="2026-07-10", work_weekdays=[0, 1, 2, 3, 4],
        tasks=[ScheduleTask(id="s", name="Structure", wbs="1"),
               ScheduleTask(id="a", name="Build", wbs="1.1",
                            start="2026-07-10", finish="2026-07-24",
                            match_ifc_class="IfcElement",
                            bid_item_codes=["A"])])


@pytest.mark.parametrize("schema", SCHEMAS)
def test_4d_and_cost5d_on_a_built_bridge_are_conformant(built, schema):
    from bimforge.bim import cost5d
    from bimforge.bim.schedule4d import embed_schedule
    f = ifcopenshell.open(str(built["bridge-standard", schema]))
    report = embed_schedule(f, _schedule())
    assert report.assigned_elements
    cost5d.embed_cost_and_resources(
        f, _schedule(), {"A": {"cost": 1000.0, "labor_hours": 40.0}})
    _clean(f, _label("bridge-standard-4d-cost5d", schema))


@pytest.mark.parametrize("schema", SCHEMAS)
def test_estimate_model_on_a_built_bridge_is_conformant(built, schema):
    from bimforge.bim.estimate_model5d import embed_estimate_model
    from bimforge.bim.tests.test_estimate_model5d import _model_json
    f = ifcopenshell.open(str(built["bridge-standard", schema]))
    a, b = f.by_type("IfcElement")[:2]
    embed_estimate_model(f, _model_json(a.GlobalId, b.GlobalId))
    _clean(f, _label("bridge-standard-estimate-model", schema))


@pytest.mark.parametrize("schema", SCHEMAS)
def test_estimate5d_is_conformant(schema):
    from bimforge.bim import estimate5d
    from bimforge.bim.tests.test_estimate5d import (
        PILE_COSTS, PILE_MAP, _pile_ifc,
    )
    f = _pile_ifc(schema=schema)
    estimate5d.embed_estimate(f, PILE_MAP, PILE_COSTS)
    # a pile with no body: held to every failing section, not written for
    # the normative rules (a file with no geometry is not one they judge)
    _clean(f, None)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_dxf2bim_sample_is_conformant(tmp_path, schema):
    pytest.importorskip("ezdxf")
    pytest.importorskip("shapely")
    from bimforge.bim import cli
    assert cli.main(["sample", "--dir", str(tmp_path), "--with-configs"]) == 0
    config = tmp_path / "layer_map.example.yaml"
    if schema != X3:
        doc = yaml.safe_load(config.read_text("utf-8"))
        doc.setdefault("project", {})["schema"] = schema
        config.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    out = tmp_path / "model.ifc"
    assert cli.main(["dxf2bim", "--dxf", str(tmp_path / "sample_plan.dxf"),
                     "--config", str(config), "--out", str(out)]) == 0
    f = ifcopenshell.open(str(out))
    assert f.schema == _schema_of(schema)
    _clean(f, _label("dxf2bim-sample", schema))
    # M.17: the standard sets alone; the old generic set is not written
    assert _standard_set_findings(f) == []
    assert "Qto_TakeoffBaseQuantities" not in {
        q.Name for q in f.by_type("IfcElementQuantity")}


@pytest.mark.parametrize("schema", SCHEMAS)
def test_federating_two_examples_is_conformant(built, tmp_path, schema):
    from bimforge.author.federate import federate
    from bimforge.author.tests.test_federate import _ctx
    out = tmp_path / "federated.ifc"
    federate([(str(built["caltrans-pipe-headwall", schema]), "Headwall"),
              (str(built["caltrans-d90-headwall", schema]), "Guardrail")],
             str(out), dataclasses.replace(_ctx(), schema=schema),
             georef_check=False)
    f = ifcopenshell.open(str(out))
    assert f.schema == _schema_of(schema)
    _clean(f, _label("federated-headwalls", schema))
    # C.16: federation renames ids and moves placements, then takes the
    # fingerprints again, so an untouched federated file reads unedited
    from bimforge.bim import fingerprint
    assert {e.Name: fingerprint.changes(e) for e in f.by_type("IfcElement")
            if fingerprint.changes(e) != []} == {}


def _quantities(f) -> dict:
    """Each element's quantity sets but the ground's, by name, without the
    file's own entity ids."""
    import ifcopenshell.util.element as E

    def strip(d):
        return {k: strip(v) if isinstance(v, dict) else v
                for k, v in d.items() if k != "id"}
    return {e.Name: strip(E.get_psets(e, qtos_only=True))
            for e in f.by_type("IfcElement")
            if not e.is_a("IfcGeographicElement")}


@pytest.mark.parametrize("schema", SCHEMAS)
def test_a_finished_grade_beside_the_ground_is_conformant(built, tmp_path,
                                                          monkeypatch, schema):
    """G.10a: the B3 terrain variant built as a user builds it, with a
    finished grade 1 ft over its ground. The finished grade is an
    IfcGeographicElement USERDEFINED, ObjectType FINISHEDGRADE, an open
    Body Tessellation face set in the IfcSite beside the TERRAIN, with no
    pay code and no void. The file is clean, and it is written for the
    normative rules. Nothing else reads it: the takeoff, the readiness row
    and every other element's quantities (the backfill's among them) are
    the variant's own."""
    import ifcopenshell.util.element as E
    import ifcopenshell.util.unit

    from bimforge.author.families.registry import build_from_spec
    from bimforge.bim.readiness import measure
    from bimforge.terrain import spec as terrain_spec
    from bimforge.terrain.attach import add_surface
    from bimforge.terrain.testing import offline
    base = _built_or_skip(built, "b3-terrain", schema)
    for entry in CONFORMANCE_SPECS.iterdir():
        if entry.is_file():
            (tmp_path / entry.name).write_bytes(entry.read_bytes())
    spec = tmp_path / "b3-terrain.spec.yaml"
    doc = yaml.safe_load(spec.read_text("utf-8"))
    if schema != X3:
        doc.setdefault("project", {})["schema"] = schema
        spec.write_text(yaml.safe_dump(doc, sort_keys=False), "utf-8")
    add_ground = terrain_spec.add_spec_terrain

    def with_finished_grade(model, ctx, ts, *, log=print):
        ground = add_ground(model, ctx, ts, log=log)
        g = ground.geometry
        add_surface(model, "Finished grade", "finished",
                    [(x, y, z + 1.0) for x, y, z in g["verts"]], g["tris"],
                    {"Source": "conformance fixture"})
        return ground
    monkeypatch.setattr(terrain_spec, "add_spec_terrain", with_finished_grade)
    offline(monkeypatch)
    assert build_from_spec(str(spec)) == 0
    f = ifcopenshell.open(str(tmp_path / doc["outputs"]["ifc"]))
    _clean(f, _label("b3-finished-grade", schema))

    (eg,) = [g for g in f.by_type("IfcGeographicElement")
             if g.PredefinedType == "TERRAIN"]
    (fg,) = [g for g in f.by_type("IfcGeographicElement")
             if g.ObjectType == "FINISHEDGRADE"]
    assert fg.PredefinedType == "USERDEFINED" and fg.Name == "Finished grade"
    assert E.get_container(fg) == E.get_container(eg)         == f.by_type("IfcSite")[0]
    (body,) = [r for r in fg.Representation.Representations
               if r.RepresentationIdentifier == "Body"]
    assert body.RepresentationType == "Tessellation"
    (mesh,) = body.Items
    # the offline ground is flat, but a surface keeps its own triangles
    # unless it opts in to merged faces (G.10j)
    assert mesh.is_a("IfcTriangulatedFaceSet") and mesh.Closed is False
    # the ground's own points, each 1 ft higher: the project's CRS (EPSG
    # 2226) is in US survey feet, so 1 ft is 1200 / 3937 = 0.3048006 m
    (ground,) = [r for r in eg.Representation.Representations
                 if r.RepresentationIdentifier == "Body"][0].Items
    m = ifcopenshell.util.unit.calculate_unit_scale(f)
    pairs = list(zip(mesh.Coordinates.CoordList,
                     ground.Coordinates.CoordList, strict=True))
    assert all(p[:2] == q[:2] and abs((p[2] - q[2]) * m - 1200 / 3937) < 1e-9
               for p, q in pairs)
    assert not [r for r in f.by_type("IfcRelAssociatesClassification")
                if fg in r.RelatedObjects]
    assert not fg.HasOpenings

    b = ifcopenshell.open(str(base))
    tmap = yaml.safe_load(
        (tmp_path / doc["outputs"]["takeoff_map"]).read_text("utf-8"))
    assert _pay(f, tmap) == _pay(b, tmap)
    assert measure(f) == measure(b)
    assert _quantities(f) == _quantities(b)


@pytest.mark.parametrize("schema", SCHEMAS)
def test_design_grades_from_a_spec_are_conformant(tmp_path, schema):
    """G.10e, #183: a spec's `surfaces:` block, a LandXML finished grade and
    the grades of a structure excavation and its backfill, built as a user
    builds it, with the ground the dig takes away (G.10h). The file is clean
    and is written for the normative rules; the grades are open face sets
    and the dug ground a closed one, in the IfcSite with no pay code, and
    the backfill is tied to its pit (IfcRelInterferesElements, FILL)."""
    pytest.importorskip("manifold3d")
    import ifcopenshell.util.element as E

    from bimforge.bim.fills import fill_pairs
    from bimforge.terrain.tests.test_surfaces_spec import (SURFACES,
                                                           build_dug_box)
    surfaces = [SURFACES[0], {"source": "earthwork",
                              "roles": ["excavation", "backfill", "material"]}]
    f, _, _ = build_dug_box(tmp_path, surfaces,
                            None if schema == X3 else schema)
    _clean(f, _label("demo-box-grades", schema))
    grades = [g for g in f.by_type("IfcGeographicElement")
              if g.PredefinedType == "USERDEFINED"]
    assert sorted(g.ObjectType for g in grades) == [
        "BACKFILLGRADE", "EXCAVATEDMATERIAL", "EXCAVATIONGRADE",
        "FINISHEDGRADE"]
    site = f.by_type("IfcSite")[0]
    for g in grades:
        assert E.get_container(g) == site and not g.HasOpenings
        (mesh,) = [r for r in g.Representation.Representations
                   if r.RepresentationIdentifier == "Body"][0].Items
        if g.ObjectType == "EXCAVATEDMATERIAL":       # a closed solid
            assert mesh.is_a("IfcFacetedBrep")
        else:
            assert mesh.is_a("IfcTriangulatedFaceSet")
            assert mesh.Closed is False
        assert not [r for r in f.by_type("IfcRelAssociatesClassification")
                    if g in r.RelatedObjects]
    assert [(c.Name, el.Name) for c, el in fill_pairs(f)] == [
        ("DB-1 excavation", "DB-1 backfill")]


def _downstream_update(f) -> None:
    """What a downstream tool returns on top of our schedule (#83): its own
    update, a copy of our Build task tied to ours and carrying progress, and
    an approval on one of our elements, all stamped with its application."""
    import ifcopenshell.api.sequence as sq
    from bimforge.bim.tests.test_carry_forward import _stamp
    oh = _stamp(f, "MODIFIED")
    ours = next(t for t in f.by_type("IfcTask") if t.Name == "Build")
    ws = sq.add_work_schedule(f, name="Update")
    ws.Purpose, ws.CreationDate = "Contractor update", "2026-07-15T00:00:00"
    copy = sq.add_task(f, work_schedule=ws, name="Build")
    tt = sq.add_task_time(f, copy)
    tt.ScheduleStart, tt.ScheduleFinish = (ours.TaskTime.ScheduleStart,
                                           "2026-07-28T17:00:00")
    tt.ActualStart, tt.Completion = ours.TaskTime.ScheduleStart, 0.4
    tie = f.createIfcRelDefinesByObject(ifcopenshell.guid.new(), oh, None,
                                        None, [copy], ours)
    approval = f.createIfcApproval("03-01", "Shop drawing", None,
                                   "2026-07-14T00:00:00", "approved as noted",
                                   None, None, None, None)
    f.createIfcRelAssociatesApproval(ifcopenshell.guid.new(), oh, None, None,
                                     [f.by_type("IfcElement")[0]], approval)
    # the api leaves what it made unstamped: stamp it as the tool would
    made = [ws, copy, tie] + [rel for rel in f.get_inverse(copy)
                              if rel.is_a("IfcRelationship")]
    for ent in made:
        ent.OwnerHistory = oh


@pytest.mark.parametrize("schema", SCHEMAS)
def test_a_carried_forward_rebuild_is_conformant(built, schema):
    """`est-bim schedule --returned`: the rebuild with a downstream tool's
    update and approval carried onto it."""
    from bimforge.bim.carry_forward import carry_forward
    from bimforge.bim.schedule4d import embed_schedule
    path = str(built["bridge-standard", schema])
    returned = ifcopenshell.open(path)
    embed_schedule(returned, _schedule())
    _downstream_update(returned)
    rebuilt = ifcopenshell.open(path)
    embed_schedule(rebuilt, _schedule())
    report = carry_forward(returned, rebuilt)
    assert report.carried and not (report.dropped or report.vanished
                                   or report.modified)
    assert any(w.Purpose == "Contractor update"
               for w in rebuilt.by_type("IfcWorkSchedule"))
    _clean(rebuilt, _label("bridge-standard-carried", schema))
