"""Family registry + est-bim build spec loading/orchestration (spec §4).

The spec file:

    family: pipe-supports
    params: { ...family-specific, cites plan sheets... }
            # a table-driven family reads params.tables:
            #   tables_pack: caltrans/2025/d89-pipe-headwall   (one, or a
            #     list: tables shipped in bimforge.caltrans)
            #   tables_file: ./my-tables.yaml   (relative to the spec; merged
            #     over the packaged tables, so it carries the project's rows)
    paycodes: ./paycodes.yaml
    outputs: {dxf: CAD/x.dxf, ifc: CAD/x.ifc,
              takeoff_map: CAD/x-takeoff-map.yaml,
              qto: CAD/x-QTO.xlsx, step: null,
              masshaul: CAD/x.masshaul.csv,   # a road corridor's mass haul
              walls: CAD/x.walls.csv,   # a road corridor's automatic walls
              structures: CAD/x.structures.csv,   # its structure candidates
              guardrail: CAD/x.guardrail.csv,     # its guardrail runs
              path: CAD/x.path.csv,               # its shared-use path by station
              path_checks: CAD/x.path-checks.csv, # the path's HDM 1003.1 rows
              ifc_allow_local: false,
              ifc_sweeps: exact}    # overrides ifc.sweeps for this emit
    ifc: {sweeps: exact}    # exact (default) | mesh: how alignment sweeps
                            # are written (StructureModel.ifc_sweeps; viewers
                            # that cannot draw IfcSectionedSolidHorizontal)
    project: {name: "...", epsg: 2226, base: [.., ..], guid_ns: "<uuid>",
              schema: IFC4X3_ADD2,                       # optional (#318:
              facility: {kind: bridge, predefined_type: GIRDER}}  # 4X3 only)
                                 # none: the family's own (C.13); building: IfcBuilding tree
    spatial_parts:          # optional: element-name regex -> facility part
      - {match: "(?i)abut", part: ABUTMENT}
    gate: {solid_bodies: warn,   # optional: warn (default) | error | off
           unread_params: warn, # optional: off (default) | warn | error -
           ignore: [notes],     #  params the family never reads (params_tracking)
           modified: warn,      # optional: warn (default) | error | off - the
                                #  elements a project's tables modified (M.8)
           overlaps: warn,      # optional: warn (default) | error | off -
                                #  two materials in one place (G.2)
           overlaps_allow: [["^HW2 ", "^HW3 "]]}  # optional: element-name
                                #  regex pairs that may overlap (G.2)
    style_pack: ./palette   # optional: this job's palette (a pack directory,
                            #  relative to the spec, or a package), in place of
                            #  the org pack (#65)
    ifc_surfaces:           # optional: {layer, IfcClass, category:<c> or
      IfcCovering: {rgb: [0.5, 0.5, 0.5]}  # material:<name>: {rgb, ...}}
                            #  merged over the style pack's
    documents:              # optional: element-name regex -> what it cites
      - {match: "(?i)footing", document: Contract plans, identification: "24",
         description: E-1, detail: note 16}   # (bimforge.bim.documents, #208)
    contract_documents:     # optional: what the project is built to (#239);
      pack: caltrans/2025   #  each element cites its family class's
                            #  standard plan sheet (bimforge.bim.
                            #  contract_documents)
    bodies:                 # optional: element-name regex -> body kind
      - {match: "^existing-grade", body: surface}
    placement:              # optional: put a local-frame family on a line
      alignment: ROUTE-1    # (bimforge.author.placement; the line comes from
      items: [...]          #  project.alignments: ./alignments.yaml)

A family is resolved from the shipped set, the `bimforge.families` entry
points, and any `family_paths` directory (`est-bim build --family-path DIR`):
every module there that exports a `FAMILIES = {name: build}` dict. A name
declared twice, anywhere, is an error.

`project.alignments` names the project's shared alignments file: params
`alignment: {ref: NAME}` / `profile: {ref: NAME}` read from it, `placement:`
places on it, and a family's own declared line of a shared name is held to
it and replaced by it (one IfcAlignment per line).

The dispatcher is NOT a geometry language: a family is python; the spec is
parameters. Orchestration: spec -> family.build -> paycodes.apply -> gate
pre (refuse-to-write; --check-only stops here) -> emitters -> gate post
(verify-and-delete).
"""
from __future__ import annotations

import copy
import dataclasses
import importlib
import os
import sys
from pathlib import Path

import yaml

FAMILY_GROUP = "bimforge.families"


def _shipped():
    from bimforge.author.families import (
        approach_slab, box_culvert, bridge_standard, concrete_barrier_732sw,
        concrete_barrier_842, culvert_headwall,
        culvert_wingwall, demo_box, headwall_926, pipe_headwall, pipe_supports,
        road_corridor, spillway, standard_plan, tubular_handrail)
    return {
        "demo-box": demo_box.build,
        "pipe-supports": pipe_supports.build,
        "standard-plan": standard_plan.build,
        "headwall-926": headwall_926.build,
        "spillway": spillway.build,
        "box-culvert": box_culvert.build,
        "pipe-headwall": pipe_headwall.build,
        "bridge-standard": bridge_standard.build,
        "culvert-wingwall": culvert_wingwall.build,
        "culvert-headwall": culvert_headwall.build,
        "tubular-handrail": tubular_handrail.build,
        "concrete-barrier-732sw": concrete_barrier_732sw.build,
        "concrete-barrier-842": concrete_barrier_842.build,
        "approach-slab": approach_slab.build,
        "road-corridor": road_corridor.build,
    }


def available(family_paths=()) -> dict:
    """name -> builder, shipped + entry-point registered + `family_paths`
    directories (external wins ties are NOT allowed: a collision is an error,
    not a shadow)."""
    out = dict(_shipped())
    from importlib.metadata import entry_points
    for ep in entry_points(group=FAMILY_GROUP):
        if ep.name in out:
            raise ValueError(f"family {ep.name!r} from {ep.value} collides "
                             f"with a shipped family")
        out[ep.name] = ep.load()
    for name, (builder, origin) in load_family_dirs(family_paths).items():
        if name in out:
            raise ValueError(f"family {name!r} from {origin} collides with a "
                             f"shipped or entry-point family")
        out[name] = builder
    return out


def load_family_dirs(family_paths) -> dict:
    """name -> (builder, origin file) from every module in each directory
    that exports `FAMILIES = {name: build}`.

    Each directory goes on sys.path and its modules are imported by their
    plain names, so family modules can import their siblings (shared checks,
    solids helpers). Discovered rather than listed, so a new family is one new
    module. A module that fails to import for want of an optional dependency
    is skipped with a note rather than taking every other family down with it;
    a name declared twice is an error.

    Because the import is by plain name and the directory goes FIRST on
    sys.path, a module named like one already imported (or like a stdlib
    module) resolves to that module instead: give family modules unique
    names.
    """
    out: dict = {}
    for d in family_paths or ():
        d = Path(d).resolve()
        if not d.is_dir():
            raise ValueError(f"family path {d} is not a directory")
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
        for path in sorted(d.glob("*.py")):
            if path.name.startswith("_"):
                continue
            try:
                mod = importlib.import_module(path.stem)
            except ImportError as exc:
                print(f"skipping {path.name}: {exc}", file=sys.stderr)
                continue
            for name, builder in (getattr(mod, "FAMILIES", None) or {}).items():
                if name in out:
                    raise ValueError(f"family {name!r} is declared in both "
                                     f"{out[name][1]} and {path}")
                out[name] = (builder, str(path))
    return out


def get(name: str, family_paths=()):
    fams = available(family_paths)
    if name not in fams:
        raise KeyError(f"unknown family {name!r} (available: {sorted(fams)})")
    return fams[name]


REQUIRED_SPEC_KEYS = ("family", "params", "paycodes", "outputs", "project")
OUTPUT_KEYS = ("dxf", "ifc", "takeoff_map", "qto", "step", "bbs", "masshaul",
               "walls", "structures", "guardrail", "path", "path_checks")
#: outputs keys that set how a file is written, not a file to write
#: (spec_schema types each one, so a new option is typed there too)
OUTPUT_OPTIONS = ("ifc_allow_local", "ifc_sweeps", "ifc_instancing")
#: outputs a family writes from StructureModel.tables, as CSV
TABLE_OUTPUTS = ("walls", "structures", "guardrail", "path", "path_checks")


# Packs a spec's `params.tables_pack` can name: pack -> the module whose
# `load_ref(ref)` returns the table.
TABLE_PACKS = {"caltrans": "bimforge.caltrans"}

# The packaged tables a family is the standard of: a spec that names no
# `tables_pack` is compared with these (M.9), so a project's `tables_file`
# that copies them reports nothing and one that changes a value says so.
DEFAULT_TABLES_PACKS = {"standard-plan": "caltrans/b3-retaining-wall"}


def facility_default(builder):
    """The facility a family declares it is built as
    (`spatial.facility_default`), or None: a family that declares none keeps
    the building tree."""
    return getattr(builder, "facility_default", None)


def facility_default_ctx(ctx, builder):
    """C.13, before the family builds: a spec that names no facility, built
    on IFC4X3, is written as its family's facility. Returns (the context,
    with that facility, and the family's default), or (ctx, None) for a
    declared facility (`building` included), IFC4, or a family that
    declares none. Set before the build, so the geometry the family sweeps
    and the alignments it declares hold one context."""
    from bimforge.author.spatial import Facility, schema_has_facilities
    default = facility_default(builder)
    if (default is None or ctx.facility is not None
            or not schema_has_facilities(ctx.schema)):
        return ctx, None
    # named for the project, as a declared facility with no name is not:
    # the project is what a reader looks for, the family id is ours
    fac = Facility(default.kind, name=ctx.name,
                   predefined_type=default.predefined_type)
    return dataclasses.replace(ctx, facility=fac), default


def apply_facility_default(model, default, family: str, log=None) -> None:
    """C.13, after the paycodes: the default's parts go to the elements that
    no family, spec or paycodes rule placed, and one note says what the
    build writes. `default` is what `facility_default_ctx` returned."""
    from bimforge.author.spatial import apply_spatial_parts
    # wholes only: a member is contained through its whole, so a default
    # part that only members carried (the spec placed their whole) would be
    # written empty, and the gate refuses an empty part
    apply_spatial_parts(model, default.rules(model), wholes_only=True)
    fac = model.ctx.facility
    what = " ".join(filter(None, (fac.facility_class, fac.predefined_type)))
    (log or (lambda m: print(m, file=sys.stderr)))(
        f"note: no project.facility; family {family} writes {what} (set "
        f"project.facility: building for the IfcBuilding tree)")


def _pack_label(ref) -> str:
    """`caltrans/b3-retaining-wall` -> `caltrans/2025/b3-retaining-wall`:
    the ref with the edition it resolved to."""
    pack, _, rest = str(ref).partition("/")
    if "/" not in rest:
        edition = getattr(importlib.import_module(TABLE_PACKS[pack]),
                          "EDITION", None)
        if edition:
            rest = f"{edition}/{rest}"
    return f"{pack}/{rest}"


def _load_tables_pack(spec_name: str, ref) -> dict:
    """The packaged table `<pack>/<ref>` names, e.g.
    `caltrans/2025/d89-pipe-headwall`."""
    pack, _, rest = str(ref).partition("/")
    if pack not in TABLE_PACKS or not rest:
        raise ValueError(f"{spec_name}: tables_pack {ref!r} must be "
                         f"<pack>/<table>; packs: {', '.join(sorted(TABLE_PACKS))}")
    try:
        return importlib.import_module(TABLE_PACKS[pack]).load_ref(rest)
    except KeyError as exc:
        raise ValueError(f"{spec_name}: tables_pack {ref!r}: {exc.args[0]}") from None


def _numeric_key(key):
    """A table key's number (10, 20.5 or a quoted "10"), else None."""
    if isinstance(key, bool):
        return None
    if isinstance(key, (int, float)):
        return float(key)
    if isinstance(key, str):
        try:
            return float(key.strip())
        except ValueError:
            return None
    return None


def _merge_tables(into: dict, more: dict) -> None:
    """Merge `more` over `into`, mapping by mapping; anything else replaces.
    A numeric key matches the same number written another way (a pack's
    `10:` and a project's `"10":`), so the later file's row lands on that
    row instead of sitting beside it (and being shadowed by it); the key
    keeps the earlier spelling, so the M.9 differences name only the
    fields the project changed."""
    for key, value in more.items():
        if key not in into:
            n = _numeric_key(key)
            if n is not None:
                key = next((k for k in into if _numeric_key(k) == n), key)
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            _merge_tables(into[key], value)
        else:
            into[key] = value


def _refuse_bool_keys(spec_name: str, node, where: str = "") -> None:
    """YAML 1.1 reads a bare on/off/yes/no mapping key as True/False, so a
    run written `on:` (or a curve's `no:`) silently loses its key; refuse
    one anywhere below. `where` is the dotted path so far ("" at the top)."""
    if isinstance(node, dict):
        for key, value in node.items():
            here = str(key).lower() if isinstance(key, bool) else str(key)
            here = f"{where}.{here}" if where else here
            if isinstance(key, bool):
                raise ValueError(
                    f"{spec_name}: {here}: key read as "
                    f"true/false by YAML 1.1 (a bare on/off/yes/no); quote "
                    f"it, e.g. \"on\":")
            _refuse_bool_keys(spec_name, value, here)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            _refuse_bool_keys(spec_name, value, f"{where}[{i}]")


def load_spec(path: Path | str) -> dict:
    """Parse + validate a build spec; relative paths resolve from the spec."""
    path = Path(path)
    spec = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    _refuse_bool_keys(path.name, spec)
    missing = [k for k in REQUIRED_SPEC_KEYS if not spec.get(k)]
    if missing:
        raise ValueError(f"{path.name}: missing spec keys {missing}")
    outs = spec["outputs"]
    if "ifc_legacy_qto" in outs:
        raise ValueError(f"{path.name}: outputs.ifc_legacy_qto is no "
                         f"longer an option: Qto_BaseQuantities was dropped "
                         f"in 0.1.136 and is not written (M.17); delete the "
                         f"key")
    unknown = set(outs) - set(OUTPUT_KEYS) - set(OUTPUT_OPTIONS)
    if unknown:
        raise ValueError(f"{path.name}: unknown outputs keys {sorted(unknown)}")
    from bimforge.author.emit_ifc import SWEEP_MODES
    if outs.get("ifc_sweeps", "exact") not in SWEEP_MODES:
        raise ValueError(f"{path.name}: outputs.ifc_sweeps "
                         f"{outs['ifc_sweeps']!r} must be one of {SWEEP_MODES}")
    ifc_block = spec.get("ifc") or {}
    if not isinstance(ifc_block, dict):
        raise ValueError(f"{path.name}: ifc: must be a mapping ({{sweeps: mesh}})")
    if str(ifc_block.get("sweeps", "exact")).lower() not in SWEEP_MODES:
        raise ValueError(f"{path.name}: ifc.sweeps {ifc_block['sweeps']!r} "
                         f"must be one of {SWEEP_MODES}")
    if not any(outs.get(k) for k in OUTPUT_KEYS):
        raise ValueError(f"{path.name}: outputs names no files to write")
    base = path.parent
    spec["paycodes"] = str((base / spec["paycodes"]).resolve())
    spec["outputs"] = {k: (str((base / v).resolve()) if isinstance(v, str) else v)
                       for k, v in outs.items()}
    params = spec.get("params") or {}
    tf = params.pop("tables_file", None)
    tp = params.pop("tables_pack", None)
    if tf or tp:
        # packaged tables first, in the order named; the project's own file
        # last, so its rows (a field-varied schedule, say) land on top
        tables: dict = {}
        refs = [tp] if isinstance(tp, str) else list(tp or [])
        for ref in refs:
            _merge_tables(tables, _load_tables_pack(path.name, ref))
        # the standard the project's file is compared with (M.9): the packs
        # it named, else its family's own
        standard_refs = refs or ([DEFAULT_TABLES_PACKS[spec["family"]]]
                                 if spec["family"] in DEFAULT_TABLES_PACKS
                                 else [])
        baseline: dict = copy.deepcopy(tables)
        if not refs:
            for ref in standard_refs:
                _merge_tables(baseline, _load_tables_pack(path.name, ref))
        if tf:
            tf_path = (base / tf).resolve()
            if not tf_path.exists():
                raise ValueError(f"{path.name}: tables_file {tf!r} not found "
                                 f"at {tf_path}")
            project_tables = yaml.safe_load(
                tf_path.read_text(encoding="utf-8")) or {}
            _refuse_bool_keys(tf_path.name, project_tables)
            _merge_tables(tables, project_tables)
        params["tables"] = tables
        spec["params"] = params
        if standard_refs:
            from bimforge.author.modified import table_differences
            spec["_tables_standard"] = " + ".join(
                _pack_label(r) for r in standard_refs)
            spec["_tables_differences"] = (
                table_differences(baseline, tables) if tf else [])
            # the standard's own rows, so the build can say where the
            # project's tables choose another row (M.9); on the spec, not in
            # params, so the unread-params check never sees it
            spec["_tables_baseline"] = baseline
    proj = spec.get("project") or {}
    if proj.get("alignments"):
        ap = (base / proj["alignments"]).resolve()
        if not ap.exists():
            raise ValueError(f"{path.name}: project.alignments {proj['alignments']!r} "
                             f"not found at {ap}")
        proj["alignments"] = str(ap)
    if spec.get("placement") is not None and not proj.get("alignments"):
        raise ValueError(f"{path.name}: placement: needs project.alignments")
    pack = spec.get("style_pack")
    if pack is not None:
        if not isinstance(pack, str) or not pack:
            raise ValueError(f"{path.name}: style_pack: must be a pack "
                             f"directory or package name, not {pack!r}")
        if (base / pack).is_dir():
            spec["style_pack"] = str((base / pack).resolve())
    surfaces = spec.get("ifc_surfaces")
    if surfaces is not None and not isinstance(surfaces, dict):
        raise ValueError(f"{path.name}: ifc_surfaces: must be a mapping "
                         f"({{layer or IfcClass: {{rgb: [r, g, b], ...}}}})")
    from bimforge.author.params_tracking import UNREAD_PARAM_MODES
    unread = (spec.get("gate") or {}).get("unread_params")
    if unread is not None and str(unread).lower() not in UNREAD_PARAM_MODES:
        raise ValueError(f"{path.name}: gate.unread_params {unread!r} must be "
                         f"one of {UNREAD_PARAM_MODES}")
    from bimforge.author.modified import MODIFIED_MODES, modified_mode
    modified = (spec.get("gate") or {}).get("modified")
    if modified is not None and modified_mode(modified) not in MODIFIED_MODES:
        raise ValueError(f"{path.name}: gate.modified {modified!r} must be "
                         f"one of {MODIFIED_MODES}")
    if spec.get("spatial_parts") is not None:
        from bimforge.author.spatial import parse_rules
        parse_rules(spec["spatial_parts"], f"{path.name}: spatial_parts")
    if spec.get("documents") is not None:
        from bimforge.bim.documents import parse_rules as document_rules
        document_rules(spec["documents"], f"{path.name}: documents")
    if spec.get("contract_documents") is not None:
        from bimforge.bim import contract_documents
        spec["_contract_documents"] = contract_documents.parse(
            spec["contract_documents"], f"{path.name}: contract_documents",
            base=path.parent)
    # the model's one existing ground (G.9): the terrain: block, and the
    # road corridor's 0.1.132 ground: {source: 3dep} read as one
    notes = []
    if "terrain" in (spec.get("params") or {}):
        raise ValueError(f"{path.name}: params.terrain is reserved; give the "
                         f"ground in the top-level `terrain:` block")
    gp = (spec.get("params") or {}).get("ground")
    old_3dep = isinstance(gp, dict) and str(gp.get("source", "")).lower() == "3dep"
    if "terrain" in spec:                # an empty `terrain:` is not a mapping
        if old_3dep:
            raise ValueError(f"{path.name}: ground: source 3dep and a terrain: "
                             f"block both name the ground; keep the terrain: block")
        from bimforge.terrain.spec import parse as parse_terrain
        spec["_terrain"] = parse_terrain(spec["terrain"], base.resolve(),
                                         f"{path.name}: terrain")
    elif old_3dep:
        from bimforge.terrain.spec import from_ground
        spec["_terrain"] = from_ground(gp, f"{path.name}: ground: source 3dep")
        spec["params"]["ground"] = {"source": "terrain"}
        notes.append("note: ground: source 3dep is now terrain: {source: dem, "
                     "cache, spacing_m, margin_ft, vshift_m} with ground: "
                     "{source: terrain}")
    if spec.get("_terrain") is not None and not proj.get("epsg"):
        raise ValueError(f"{path.name}: "
                         f"{'ground: source 3dep' if old_3dep else 'terrain'}: "
                         f"needs project.epsg")
    if "surfaces" in spec:      # design grades (G.10, #183), not the ground
        from bimforge.terrain.surfaces import parse as parse_surfaces
        spec["_surfaces"] = parse_surfaces(spec["surfaces"], base.resolve(),
                                           f"{path.name}: surfaces")
    spec["_notes"] = notes
    spec["_dir"] = str(base)
    return spec


def spec_alignments(spec: dict) -> dict | None:
    """The spec's shared alignments ({name: SharedAlignment}) or None."""
    path = (spec.get("project") or {}).get("alignments")
    if not path:
        return None
    from bimforge.author.placement import load_alignments
    return load_alignments(path)


def spec_params(spec: dict, alignments: dict | None) -> dict:
    """The family's params with `{ref: NAME}` alignment/profile resolved."""
    if not alignments:
        return spec["params"]
    from bimforge.author.placement import resolve_refs
    return resolve_refs(spec["params"], alignments)


def place_from_spec(model, spec: dict, alignments: dict | None, log=None) -> None:
    """After the family built: hold a declared line of a shared name to the
    shared one (a pre-gate check when it does not agree) and apply the
    spec's `placement:` block."""
    if not alignments:
        return
    from bimforge.author.placement import adopt_shared, apply_placement, check_ties
    model.checks.append(check_ties(alignments))
    problems = adopt_shared(model, alignments)
    if problems:
        def check_shared_alignment(_model, _p=tuple(problems)):
            """A line the family declares under a shared name is the shared line."""
            return list(_p)
        model.checks.append(check_shared_alignment)
    for line in apply_placement(model, spec.get("placement") or {}, alignments):
        if log:
            log(f"placed {line}")


def station_ifc(model, ifc_path, log=None) -> dict | None:
    """Write every element's station / offset into the emitted IFC
    (bimforge.bim.linear_ref) when the model declares an alignment, with the
    spec-placed elements' anchors. Returns the report, or None."""
    from bimforge.author.emit_alignment import model_alignments
    if not getattr(model, "alignments", None) and not model_alignments([model]):
        return None
    from bimforge.bim.linear_ref import anchors_from_model, annotate
    rep = annotate(str(ifc_path), anchors=anchors_from_model(model))
    if log and rep["elements"]:
        log(f"stationed {rep['elements']} elements on "
            + ", ".join(f"{k} ({v})" for k, v in rep["alignments"].items()))
    return rep


def spec_stylepack(spec: dict, style_pack: str | None = None):
    """The job's style pack with the spec's `ifc_surfaces` merged OVER its
    `ifc.surfaces`: a model's own presentation colours (stone tones for rock
    slope protection, say) without touching the pack.

    The pack is `style_pack` (the CLI's --style-pack), else the spec's
    `style_pack` (#65: a palette per job), else the org pack. None when the
    spec names neither a pack nor surfaces, so emit_ifc resolves the pack
    exactly as before."""
    explicit = style_pack or spec.get("style_pack")
    extra = spec.get("ifc_surfaces")
    if not extra and not explicit:
        return None
    from bimforge.cad.stylepack import StylePack, resolve_style_pack
    base = resolve_style_pack(explicit)
    if not extra:
        return base
    styles = dict(base.styles)
    ifc = dict(styles.get("ifc") or {})
    ifc["surfaces"] = {**(ifc.get("surfaces") or {}), **extra}
    styles["ifc"] = ifc
    return StylePack(templates_dir=base.templates_dir, styles=styles)


def volume_check_wanted(volume_check: bool | None, writes_step: bool) -> bool:
    """G.7: whether a build runs the build123d volume check. An explicit
    choice wins; otherwise BIMFORGE_VOLUME_CHECK, when it is set and not
    empty (0/false/no/off turn it off, any other value on); otherwise only
    a STEP build runs it. An empty or blank variable is an unset one."""
    if volume_check is not None:
        return bool(volume_check)
    env = os.environ.get("BIMFORGE_VOLUME_CHECK", "").strip().lower()
    if env:
        return env not in ("0", "false", "no", "off")
    return writes_step


def build_from_spec(spec_path: Path | str, check_only: bool = False,
                    family_paths=(), unread_params: str = "off",
                    style_pack: str | None = None,
                    ifczip: bool = False,
                    volume_check: bool | None = None) -> int:
    """The est-bim build pipeline. Returns a process exit code.

    `volume_check`: rebuild each solid in OpenCascade (build123d) and check
    its volume (G.7). None runs it when the spec writes STEP or the
    BIMFORGE_VOLUME_CHECK environment variable turns it on (CI and the
    corpus build set it; see volume_check_wanted); True asks for it, False
    skips it.

    `style_pack`: the palette to style the IFC with, over the spec's own.
    `ifczip`: write the spec's IFC output as an .ifczip of that name (G.10j);
    an output already named .ifczip is one without it.

    `family_paths`: directories of extra family modules (`load_family_dirs`).
    `unread_params`: the default for the spec's `gate.unread_params`.
    """
    from bimforge.author import gate, paycodes as pc_mod
    from bimforge.author.params_tracking import (
        TrackedParams, unread_params as find_unread, unread_params_check)
    from bimforge.author.project import ProjectContext

    spec = load_spec(spec_path)
    builder = get(spec["family"], family_paths)
    ctx = ProjectContext.from_spec(spec["project"])
    pc = pc_mod.load(spec["paycodes"])
    alignments = spec_alignments(spec)
    gate_cfg = spec.get("gate") or {}
    # the spec against its schema and tables (W.14): warn (the default)
    # prints each problem, error also refuses the build, off skips it. A
    # notice (a family that declares no schema yet) prints nothing here. A
    # missing jsonschema is one notice under warn and the build goes on;
    # under error the check it asks for cannot run, so the build fails.
    from bimforge.author import spec_schema as ss
    # as gate.modified reads it: YAML 1.1 reads an unquoted `off` as
    # false, and an empty `schema:` is the default
    schema_raw = gate_cfg.get("schema")
    schema_mode = ("warn" if schema_raw is None else "off"
                   if schema_raw is False else str(schema_raw).lower())
    if schema_mode not in ss.SCHEMA_MODES:
        raise ValueError(f"{Path(spec_path).name}: gate.schema "
                         f"{schema_mode!r} must be one of {ss.SCHEMA_MODES}")
    if schema_mode != "off":
        # its lines carry `spec-check:` so they are not read as the
        # build's own `tables:` report of a project's table changes (M.9)
        try:
            schema_bad = ss.failing(ss.check_spec(spec_path, family_paths))
        except ImportError as exc:
            if exc.name != "jsonschema":
                raise
            if schema_mode == "error":
                print(f"error: gate.schema is error, but the spec cannot be "
                      f"checked against its schema ({exc})", file=sys.stderr)
                return 1
            schema_bad = []
            print(f"notice: the spec is not checked against its schema "
                  f"({exc})", file=sys.stderr)
        except ValueError as exc:
            # a schema that cannot be read (a third party's PARAMS_SCHEMA):
            # warn never fails a build for it, error does
            if schema_mode == "error":
                raise
            schema_bad = []
            print(f"notice: the spec is not checked against its schema "
                  f"({exc})", file=sys.stderr)
        for p in schema_bad:
            print(f"spec-check: {p.line()}", file=sys.stderr)
        if schema_bad and schema_mode == "error":
            return 1
    unread = str(gate_cfg.get("unread_params", unread_params)).lower()
    ignore = tuple(gate_cfg.get("ignore") or ())
    whole = ()
    if alignments:
        # the spec declared the ref, not the line resolve_refs wrote for it:
        # read if the family read the key at all
        from bimforge.author.placement import ref_keys
        whole = ref_keys(spec["params"])
    params = spec_params(spec, alignments)
    terrain = spec.get("_terrain")
    for note in spec.get("_notes") or ():
        print(note, file=sys.stderr)
    if terrain is not None and getattr(builder, "takes_terrain", False):
        # a family that calculates against the ground fetches it itself, over
        # its own footprint (the road corridor)
        params = dict(params)
        params["terrain"] = terrain
    if unread != "off":
        params = TrackedParams(params)
    # C.13: the family's facility when the spec names none, before the
    # build (its parts come after the spec's and the paycodes' rules)
    ctx, default = facility_default_ctx(ctx, builder)
    model = builder(params, ctx)
    # the project's changes to the packaged tables, then the route of every
    # element its family checks (M.8, M.9), before anything reads them
    from bimforge.author import modified as mod
    diffs = spec.get("_tables_differences") or []
    standard = spec.get("_tables_standard", "")
    for line in mod.tables_lines(diffs, standard):
        print(line, file=sys.stderr)
    mod.assign_routes(model, diffs, standard,
                      baseline=spec.get("_tables_baseline"))
    if diffs and not any(el.table_reads or el.table_rows
                         for el in model.elements):
        print(f"warning: tables differ from {standard} but family "
              f"{spec['family']} does not say which values its elements "
              f"read; their routes are not recorded", file=sys.stderr)
    modified = mod.modified_mode(gate_cfg.get("modified"))
    if spec["outputs"].get("masshaul") and not model.mass_haul:
        raise ValueError(f"{Path(spec_path).name}: outputs.masshaul is set, but "
                         f"family {spec['family']!r} makes no mass haul (only a "
                         f"road corridor does)")
    for key in TABLE_OUTPUTS:
        if spec["outputs"].get(key) and key not in model.tables:
            raise ValueError(
                f"{Path(spec_path).name}: outputs.{key} is set, but family "
                f"{spec['family']!r} makes no {key} table here (a road "
                f"corridor makes walls and structures with walls: auto, "
                f"guardrail with a steep fill rule, a guardrail: block or a "
                f"path, and path and path_checks with a path:)")
    place_from_spec(model, spec, alignments,
                    log=lambda m: print(m, file=sys.stderr))
    if spec.get("spatial_parts"):
        # the spec's own rules first: apply() only fills elements that have no
        # part yet, so these win over the paycodes' spatial_parts.
        from bimforge.author.spatial import apply_spatial_parts, parse_rules
        apply_spatial_parts(model, parse_rules(spec["spatial_parts"]))
    if spec.get("documents"):
        # what the elements cite (#208): every rule that matches applies
        from bimforge.bim import documents
        documents.apply_rules(model, documents.parse_rules(spec["documents"]))
    if spec.get("_contract_documents"):
        # the standard plan sheet each family class fixes (#239)
        from bimforge.bim import contract_documents
        contract_documents.cite(model, spec["_contract_documents"],
                                log=lambda m: print(m, file=sys.stderr))
    if terrain is not None:
        # the ground, once: over the model's footprint unless the family
        # already added it
        from bimforge.terrain.spec import add_spec_terrain
        add_spec_terrain(model, ctx, terrain,
                         log=lambda m: print(m, file=sys.stderr))
    if spec.get("_surfaces"):
        # the design grades, after the model and its ground (#183)
        from bimforge.terrain.surfaces import add_spec_surfaces
        add_spec_surfaces(model, ctx, spec["_surfaces"],
                          log=lambda m: print(m, file=sys.stderr))
    pc_mod.apply(model, pc)
    if default is not None:                         # C.13, parts last
        apply_facility_default(model, default, spec["family"],
                               log=lambda m: print(m, file=sys.stderr))
    gate.configure_solid_bodies(model, spec)
    gate.configure_overlaps(model, spec)
    if "ifc_instancing" in spec["outputs"]:         # overrides the family
        model.instancing = bool(spec["outputs"]["ifc_instancing"])
    # ifc: {sweeps: mesh} - the model's own sweep mode (StructureModel.ifc_sweeps)
    if "sweeps" in (spec.get("ifc") or {}):
        model.ifc_sweeps = str(spec["ifc"]["sweeps"]).lower()

    extra_pre = ([unread_params_check(params, ignore, whole)]
                 if unread == "error" else [])
    if modified == "error":
        extra_pre.append(mod.modified_check(model))
    rep = gate.run_pre(model, pc, extra_checks=extra_pre)
    print(rep.format("pre"), file=sys.stderr)
    if unread == "warn":
        # after the gate, so a parameter a check reads lazily counts as read
        for p in find_unread(params, ignore, whole):
            print(f"warning: spec declares {p!r} but the family never reads it",
                  file=sys.stderr)
    if modified == "warn":
        for line in mod.modified_lines(model):
            print(f"modified: {line}", file=sys.stderr)
    for line in alignment_notes(model):
        print(f"warning: {line}", file=sys.stderr)
    if not rep.passed:
        return 1
    if check_only:
        print("--check-only: nothing written", file=sys.stderr)
        return 0

    outs = spec["outputs"]
    if ifczip and outs.get("ifc"):
        from bimforge.bim.ifczip import ifczip_name
        outs = dict(outs, ifc=ifczip_name(outs["ifc"]))
    written = {}
    try:
        if outs.get("dxf"):
            from bimforge.author.emit_dxf import emit_dxf
            print(emit_dxf(model, outs["dxf"]), file=sys.stderr)
            written["dxf"] = outs["dxf"]
        if outs.get("ifc"):
            from bimforge.author.emit_ifc import emit_ifc
            from bimforge.bim.model_identity import spec_source
            print(emit_ifc(model, outs["ifc"], pc,
                           allow_local=bool(outs.get("ifc_allow_local")),
                           stylepack=spec_stylepack(spec, style_pack),
                           sweeps=outs.get("ifc_sweeps"),   # None: the model's
                           source=spec_source(spec_path, builder, style_pack),
                           source_name=Path(spec_path).name),
                  file=sys.stderr)
            written["ifc"] = outs["ifc"]
            station_ifc(model, outs["ifc"], log=lambda m: print(m, file=sys.stderr))
        if outs.get("takeoff_map"):
            tmap = pc.takeoff_map(model.codes_used())
            p = Path(outs["takeoff_map"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                "# GENERATED by est-bim build - DO NOT EDIT BY HAND\n"
                f"# family: {spec['family']}; paycodes: {Path(spec['paycodes']).name}\n"
                + yaml.safe_dump(tmap, sort_keys=False), encoding="utf-8")
            print(f"takeoff map written to {p}", file=sys.stderr)
            written["takeoff_map"] = str(p)
        if outs.get("qto"):
            from bimforge.author.emit_qto import emit_qto
            print(emit_qto(model, outs["qto"], pc), file=sys.stderr)
            written["qto"] = outs["qto"]
        if outs.get("bbs"):
            from bimforge.author.emit_bbs import emit_bbs
            print(emit_bbs(model, outs["bbs"]), file=sys.stderr)
            written["bbs"] = outs["bbs"]
        if outs.get("step"):
            from bimforge.author.emit_step import emit_step
            print(emit_step(model, outs["step"]), file=sys.stderr)
            written["step"] = outs["step"]
        if outs.get("masshaul") and model.mass_haul:
            from bimforge.author.corridor.masshaul import to_csv
            p = Path(outs["masshaul"])
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(to_csv(model.mass_haul), encoding="utf-8")
            print(f"mass haul written to {p}", file=sys.stderr)
            written["masshaul"] = str(p)
        for key in TABLE_OUTPUTS:
            if outs.get(key):
                p = Path(outs[key])
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(model.tables[key], encoding="utf-8")
                print(f"{key} table written to {p}", file=sys.stderr)
                written[key] = str(p)
    except Exception:
        # refuse-partial: an emitter failing mid-loop (unwritable path, disk
        # full) must not orphan the outputs already written — the same
        # contract as the post-gate's verify-and-delete, extended to I/O
        # failures.
        gate.delete_outputs(written)
        raise

    extra_post = []
    if volume_check_wanted(volume_check, bool(outs.get("step"))):
        try:
            import build123d  # noqa: F401
            from bimforge.author.emit_step import true_volume_check
            extra_post.append(true_volume_check)
        except ImportError:
            pass
    post = gate.run_post(model, written, pc, extra_checks=extra_post)
    print(post.format("post"), file=sys.stderr)
    return 0 if post.passed else 1


def alignment_notes(model) -> list[str]:
    """Each line the model's alignments warn of (a curve whose length is not
    radius x delta: `Alignment.curve_length_notes`), once per alignment."""
    from bimforge.author.emit_alignment import model_alignments
    try:
        found = model_alignments([model])
    except Exception:                      # a geometry the scan cannot read
        return []
    seen, out = set(), []
    for al, _prof, _origin in found:
        notes = getattr(al, "curve_length_notes", None)
        if notes is not None and id(al) not in seen:
            seen.add(id(al))
            out += notes()
    return out


def terrain_from_spec(spec_path: Path | str, refresh: bool = False,
                      family_paths=(), log=None):
    """Fetch the ground a spec asks for (or read it from the cache), building
    the model in memory to find its footprint: no gate, nothing written.
    Returns (TERRAIN elements, ProjectContext, TerrainSpec), or ([], None,
    None) when the spec asks for none."""
    from bimforge.author.project import ProjectContext
    from bimforge.terrain.attach import is_terrain
    from bimforge.terrain.spec import add_spec_terrain
    spec = load_spec(spec_path)
    terrain = spec.get("_terrain")
    if terrain is None:
        return [], None, None
    terrain.refresh = bool(refresh)
    say = log or (lambda m: print(m, file=sys.stderr))
    for note in spec.get("_notes") or ():
        say(note)
    builder = get(spec["family"], family_paths)
    ctx = ProjectContext.from_spec(spec["project"])
    alignments = spec_alignments(spec)
    params = spec_params(spec, alignments)
    if getattr(builder, "takes_terrain", False):
        params = dict(params)
        params["terrain"] = terrain
    model = builder(params, ctx)
    place_from_spec(model, spec, alignments)
    add_spec_terrain(model, ctx, terrain, log=say)
    return [el for el in model.elements if is_terrain(el)], ctx, terrain
