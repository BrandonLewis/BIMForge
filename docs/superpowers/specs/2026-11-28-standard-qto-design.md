# Quantities in the standard sets (M.17): design

Date: 2026-11-28. Roadmap row M.17; clears C.14's QTY001. Builds on #118 (`Element.standard_qto`), M.3 (quantity formulas) and C.11 (`est-bim validate`).

## Goal

Every element's quantities are written in buildingSMART's standard quantity set for its class, with the standard meanings, so importers and IDS checks find them where they look. What BIMForge measures that the standard set has no name for goes in one set of BIMForge's own. Readers move first: one release writes both the new sets and the old `Qto_BaseQuantities`, the next drops the old.

## What the code does today

- `build` writes every element's quantities as `Qto_BaseQuantities` (`emit_ifc.base_quantities`, `emit_ifc.py:236`): Count, GrossVolume, GrossArea, Perimeter, Height (volume-equivalent, V / area), Length and Width (L x W = GrossArea), and when declared CrossSectionArea, OuterSurfaceArea and GrossWeight. The M.3 formula sits on GrossVolume (`VOLUME_FORMULAS`: `Length * Width * Height`, `CrossSectionArea * Length`).
- `Element.standard_qto` (#118) writes a hand-authored standard set beside it; only the road corridor uses it (railing, course, cut, fill), with formulas over `BIMForge_Dimensions`. There is no class-to-set lookup.
- `dxf2bim` writes `Qto_SlabBaseQuantities` on a slab, `Qto_WallBaseQuantities` on a wall, and `Qto_TakeoffBaseQuantities` on anything else (`dxf2bim.py:396`).
- Readers: takeoff and ifc2gis flatten every set by quantity name, `Qto_BaseQuantities` winning (`ifc_takeoff.quantity_sets`, `ifc2gis.py:191`); `model_elements._pick` prefers `Qto_*` sets and sends `source: "Set.Name"`; `est-bim check` targets an exact `SET.NAME`, and `carry_forward` copies that reference verbatim, so a check on a removed set reads "gone"; `gate.formula_issues` evaluates a formula over its own set and `BIMForge_Dimensions`; `takeoff.ids` matches sets by `Qto_.*|.*BaseQuantities`.
- QTY001 (buildingSMART) requires every set named `Qto_...` to be a standard set, holding only its names, on a class it applies to, with `MethodOfMeasurement` `BaseQuantities`. The baseline lists it on 48 outputs, all for `Qto_BaseQuantities` or `Qto_TakeoffBaseQuantities`.

## 1. The sets an element carries

### The standard set

The set is the one ifcopenshell's quantity templates (`ifcopenshell.util.pset.get_template(schema)`) apply to the class the element is **written** as, on the schema written, leaving out `Qto_BodyGeometryValidation`. A class written as something else (an IFC4 proxy for an IFC4X3-only class, the #364 unhosted cut as `IfcEarthworksElement`) gets that class's set or none.

What goes in it is decided by one reviewed table, `bimforge/author/standard_qto.py`, not by matching names: for each standard set, which BIMForge quantity fills which standard name. A name goes in only when its template definition is what BIMForge measured. The first table:

| Standard set | From BIMForge's quantities |
|---|---|
| `Qto_WallBaseQuantities` | Length, GrossVolume, GrossWeight; GrossArea as `GrossFootPrintArea` (IFC4X3) / `GrossFootprintArea` (IFC4) |
| `Qto_FootingBaseQuantities` | Length, CrossSectionArea, GrossVolume, GrossWeight |
| `Qto_SlabBaseQuantities` | GrossArea, Perimeter, GrossVolume, GrossWeight; dxf2bim's declared thickness as Width |
| `Qto_BeamBaseQuantities`, `Qto_PileBaseQuantities` | Length, CrossSectionArea, GrossVolume, GrossWeight |
| `Qto_ColumnBaseQuantities`, `Qto_MemberBaseQuantities` | CrossSectionArea, GrossVolume, GrossWeight (BIMForge's Length on these is the footprint's long side, not the member's length) |
| `Qto_PlateBaseQuantities` | GrossVolume, GrossWeight |
| `Qto_PipeSegmentBaseQuantities` | Length, GrossWeight |
| `Qto_CoveringBaseQuantities` | GrossArea (dxf2bim) |
| `Qto_ReinforcingElementBaseQuantities` | Count, Length; GrossWeight as Weight |
| `Qto_RailingBaseQuantities` | Length |
| `Qto_CourseBaseQuantities`, `Qto_EarthworksCutBaseQuantities`, `Qto_EarthworksFillBaseQuantities` | as the road corridor writes them today (#118) |

Some names are left out on purpose, because the template gives them a meaning BIMForge's value does not have:
- **Width and Height.** The standard sets define them as the thickness and the nominal height, given only for a prismatic or constant shape. BIMForge's Width is the footprint's mean width (L x W = GrossArea) and its Height is volume-equivalent (V / GrossArea).
- **A slab's Length and Depth.** The template gives them only for a rectangular slab.
- **OuterSurfaceArea.** It is defined without the end caps, and `surface_sf` is not stated that way.
- **The proxy's Qto_BuildingElementProxyQuantities.** It holds only Net quantities.

These stay in `BIMForge_BaseQuantities`, and a family that knows the standard value (a prismatic wall's thickness, say) can give it through `standard_qto`.

The table names the template's quantity names, and a test holds it to the templates on both schemas (see Testing), so a name a set does not define cannot be written. Any other set the templates offer for a class BIMForge writes gets a row when a family writes that class; until then the class's quantities all go to BIMForge's set. `MethodOfMeasurement` is `BaseQuantities` on every standard set.

The road corridor's hand-written `standard_qto` goes through the same table: the family gives its values and the table places them, so one code path writes every standard set. `Element.standard_qto` keeps its shape for a value only a family knows (a course's Thickness).

### `BIMForge_BaseQuantities`

Everything the standard set does not take, including:
- Count, outside the rebar set.
- Width and the volume-equivalent Height.
- Any name the class's set lacks or that the table leaves out.
- Every quantity of a class with no standard set. These are IfcGeographicElement, IfcDiscreteAccessory, IfcMechanicalFastener, IfcElementAssembly, IfcEarthworksElement, IfcBearing, IfcBuildingElementProxy, and the IFC4X3-only classes on IFC4.

Each quantity is stated once, in one of the two sets, never both. The one exception is a family's standard value with the same name as one of BIMForge's, such as a prismatic wall's thickness as the standard Width. That value must agree with BIMForge's measured one, or the build fails. The values and units are those `base_quantities` computes today; nothing is recomputed. The name ends in `BaseQuantities`, so `takeoff.ids`' set pattern matches it unchanged; QTY001 checks only sets named `Qto_`.

### Formulas

The M.3 formula stays on GrossVolume, wherever the table puts it, with the same text: the box is still `Length * Width * Height`. Its names can now sit in either of the element's two sets, so `gate.formula_issues` resolves them over the element's standard set, `BIMForge_BaseQuantities` and `BIMForge_Dimensions` together. A name stated with two different values fails. `volume_formula` checks a formula's names against the same union, so a formula is written only when all its names are.

### The overlap release

The first release writes `Qto_BaseQuantities` as well, exactly as today, with a CHANGELOG deprecation naming the release that drops it. Cost items (`estimate5d`, `IfcCostItem.CostQuantities`) reference the new sets' quantity instances only (each quantity is in exactly one of them), from the overlap release on, on every item of a schedule: never the old set's, never a mix. So no cost item points at a quantity the next release drops (ProjectCommand apportions a cost item's value through those references). dxf2bim already writes a slab's and a wall's quantities under the standard set's name, so those two have no old set to keep. The measures dxf2bim knows to have the standard meaning stay in the standard set: an area slab's thickness as Width, and a linear wall's Width and Height. An area-drawn wall's Width and Perimeter move to `BIMForge_BaseQuantities`, and its GrossArea becomes the footprint area. `dxf2bim`'s `Qto_TakeoffBaseQuantities` is handled the same way: its quantities go to the standard set or `BIMForge_BaseQuantities` by the same table, and the old set is written through the overlap. QTY001 stays in the baseline through the overlap and leaves it in the release that drops the old sets (that release's PR removes it and C.14 records it).

Through the overlap a reader that adds up every quantity on an element, across all its sets, counts each one twice; a reader that reads one named quantity from one set, or set by set, does not. Accepted on 2026-11-28: the overlap is the default, and if a reader reports it, the old set becomes opt-in (`est-bim build --legacy-qto`) instead.

## 2. Readers

- **Takeoff and ifc2gis.** A quantity name found in more than one set is read from the standard set first, then `BIMForge_BaseQuantities`, then `Qto_BaseQuantities`. The values agree through the overlap, so every takeoff is unchanged. `ifc_takeoff.MEASURE_DIM` learns the standard names it cannot read today: Depth and Thickness as lengths; UndisturbedVolume, CompactedVolume and LooseVolume as volumes; Weight as GrossWeight's alias.
- **model-elements.** `_pick` takes the same order. `source` becomes the set the value was read from (`Qto_WallBaseQuantities.GrossVolume`, `BIMForge_BaseQuantities.Count`). `--form-area` takes the new names and, through the overlap, the old.
- **`est-bim check`.** The help and errors name the class's standard set where there is one. A check written against `Qto_BaseQuantities.X` keeps working through the overlap.
- **`carry_forward`.** A check keyed to `Qto_BaseQuantities.X` or `Qto_TakeoffBaseQuantities.X` is moved by the moves table (below), never by matching the name: the volume-equivalent `Qto_BaseQuantities.Height` goes to `BIMForge_BaseQuantities.Height`, not to a standard set's Height, which means something else. Width likewise. So it reads current or lapsed, never gone (ProjectCommand, m-740). The move is recorded in the carry-forward report.
- **The moves, as data.** Readers keep checks outside the file too (ProjectCommand keys them by GlobalId, set and name in its records), so the rule ships as data: `bimforge/bim/contract/qto_moves.json`, generated from the table and held current by a test, giving per schema and class `old set.name -> new set.name` for every quantity BIMForge writes. The release notes print it as a table. `carry_forward` reads the same file.
- **What a reader sees once.** Through the overlap each quantity is stated twice per element, so a count of stated quantities doubles and a build-to-build compare reports the added sets. BidSheet.ai stores `source` in each modelled quantity's formula text (`IFC <source>`) and matches on nothing but the `IFC` prefix. Its first import of a new-set file reports every modelled quantity as changed, with identical values. The CHANGELOG says so.
- **Docs.** `takeoff_workbook` and the README name the new sets; the example takeoff map is unchanged (it keys on quantity names, not sets).

ProjectCommand and BidSheet.ai were sent the set names and the overlap on 2026-11-28, ahead of the build, as M.17 asks. ProjectCommand reads every quantity set generically. One release of overlap is enough for it, given the cost-item rule above and the moves file. BidSheet.ai stores `source` as text and never matches on it (only its `IFC` prefix is checked), and one release of overlap is enough for it too. It asks that the release notes say an import right after the switch reports every modelled element as changed, once; values, units and prices are unchanged, and the workbook fingerprint does not include the formula.

## Not changed

- Quantity values, units and which elements carry them; every takeoff total.
- `BIMForge_Dimensions` and the road corridor's dimension formulas.
- `takeoff.ids` and `takeoff-coverage.ids` keep their set pattern, which already matches both new sets. They only gain names: the standard names the takeoff now reads (Depth, Thickness, UndisturbedVolume, CompactedVolume, LooseVolume, GrossFootPrintArea, GrossFootprintArea) join the dimension check, and the footprint areas and the three earthwork volumes join the names a classified element may carry to be measured.
- The rule that a classified element carries a quantity to measure moves out of `takeoff.ids` into `est-bim validate`'s takeoff section (`validate.measure_issues`, same names): IDS 1.0 cannot say "some set". A property facet holds every set its pattern matches, so an area wall's `BIMForge_BaseQuantities` {Perimeter, Width} failed it although its standard set holds GrossVolume.
- The build's other property sets, the GlobalIds.

## Testing

- For every class BIMForge writes, on IFC4X3 and IFC4: its standard set is the one the templates apply to it, holds only template names of the template's measure types, and carries `MethodOfMeasurement` `BaseQuantities`; a class with no set writes none and has its quantities in `BIMForge_BaseQuantities`.
- The table: each row's names exist in the template on each schema that has the set.
- Every example's takeoff is identical before and after (the conformance outputs' takeoff, compared quantity by quantity).
- M.3: the box formula on a wall holds with Length in the standard set and Width and Height in `BIMForge_BaseQuantities`; a formula naming a quantity in no set fails the build; a name stated in two sets with different values fails `formula_issues`.
- No quantity is stated in both new sets.
- Readers: takeoff and model-elements read a file with only the new sets (the next release's shape) and with all three, and give the same answer; `source` names the new set.
- `carry_forward` reports every check it moves. On a wall it moves:
  - a `Qto_BaseQuantities.GrossVolume` check onto `Qto_WallBaseQuantities.GrossVolume`;
  - a `Qto_BaseQuantities.Count` check onto `BIMForge_BaseQuantities.Count`;
  - a `Qto_BaseQuantities.Height` check onto `BIMForge_BaseQuantities.Height`.
- `qto_moves.json` matches the table and what a build writes, on both schemas, for every class.
- Cost items reference only new-set quantities, on every item of a schedule.
- `dxf2bim`: a column gets `Qto_ColumnBaseQuantities`, a slab its thickness as the standard Width, a proxy only `BIMForge_BaseQuantities`, and all keep the old set through the overlap.
- CI: `bsi-rules` raises no QTY001 finding beyond the old sets (checked by building one file without them in the conformance suite and holding it to an empty QTY001 baseline entry), and the inventory is regenerated.
