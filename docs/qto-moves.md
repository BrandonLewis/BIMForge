# Where the old quantity sets' quantities are now (M.17)

Generated from `bimforge/bim/contract/qto_moves.json` by `python -m bimforge.author.standard_qto`; `python -m bimforge.author.standard_qto --check` and a test hold it current. Do not edit by hand.

BIMForge's build wrote `Qto_BaseQuantities`, and `dxf2bim` `Qto_TakeoffBaseQuantities`, through 0.1.135; neither is written from 0.1.136. Each element's quantities are in the standard quantity set of the class it is written as, or in `BIMForge_BaseQuantities`, each stated once. A row gives, for a quantity of either old set on an element of the class, the set and name it is stated under now. A reader that keeps records keyed by GlobalId, set and name outside the file moves each by this table, as `carry_forward` does, and reads an older file's old set last. A class not in IFC4 is written there as IfcBuildingElementProxy.

## IfcBeam

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `Qto_BeamBaseQuantities.CrossSectionArea` | `Qto_BeamBaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `Qto_BeamBaseQuantities.GrossVolume` | `Qto_BeamBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_BeamBaseQuantities.GrossWeight` | `Qto_BeamBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_BeamBaseQuantities.Length` | `Qto_BeamBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcBearing

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | not in IFC4: see IfcBuildingElementProxy |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | not in IFC4: see IfcBuildingElementProxy |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | not in IFC4: see IfcBuildingElementProxy |
| Height | `BIMForge_BaseQuantities.Height` | not in IFC4: see IfcBuildingElementProxy |
| Length | `BIMForge_BaseQuantities.Length` | not in IFC4: see IfcBuildingElementProxy |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | not in IFC4: see IfcBuildingElementProxy |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | not in IFC4: see IfcBuildingElementProxy |
| Width | `BIMForge_BaseQuantities.Width` | not in IFC4: see IfcBuildingElementProxy |

## IfcBuildingElementProxy

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcColumn

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `Qto_ColumnBaseQuantities.CrossSectionArea` | `Qto_ColumnBaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `Qto_ColumnBaseQuantities.GrossVolume` | `Qto_ColumnBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_ColumnBaseQuantities.GrossWeight` | `Qto_ColumnBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcCourse

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | not in IFC4: see IfcBuildingElementProxy |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | not in IFC4: see IfcBuildingElementProxy |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | not in IFC4: see IfcBuildingElementProxy |
| Height | `BIMForge_BaseQuantities.Height` | not in IFC4: see IfcBuildingElementProxy |
| Length | `Qto_CourseBaseQuantities.Length` | not in IFC4: see IfcBuildingElementProxy |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | not in IFC4: see IfcBuildingElementProxy |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | not in IFC4: see IfcBuildingElementProxy |
| Width | `BIMForge_BaseQuantities.Width` | not in IFC4: see IfcBuildingElementProxy |

## IfcCovering

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `Qto_CoveringBaseQuantities.GrossArea` | `Qto_CoveringBaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcDiscreteAccessory

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcEarthworksCut

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | not in IFC4: see IfcBuildingElementProxy |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | not in IFC4: see IfcBuildingElementProxy |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | not in IFC4: see IfcBuildingElementProxy |
| Height | `BIMForge_BaseQuantities.Height` | not in IFC4: see IfcBuildingElementProxy |
| Length | `Qto_EarthworksCutBaseQuantities.Length` | not in IFC4: see IfcBuildingElementProxy |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | not in IFC4: see IfcBuildingElementProxy |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | not in IFC4: see IfcBuildingElementProxy |
| Width | `BIMForge_BaseQuantities.Width` | not in IFC4: see IfcBuildingElementProxy |

## IfcEarthworksElement

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | not in IFC4: see IfcBuildingElementProxy |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | not in IFC4: see IfcBuildingElementProxy |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | not in IFC4: see IfcBuildingElementProxy |
| Height | `BIMForge_BaseQuantities.Height` | not in IFC4: see IfcBuildingElementProxy |
| Length | `BIMForge_BaseQuantities.Length` | not in IFC4: see IfcBuildingElementProxy |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | not in IFC4: see IfcBuildingElementProxy |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | not in IFC4: see IfcBuildingElementProxy |
| Width | `BIMForge_BaseQuantities.Width` | not in IFC4: see IfcBuildingElementProxy |

## IfcEarthworksFill

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | not in IFC4: see IfcBuildingElementProxy |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | not in IFC4: see IfcBuildingElementProxy |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | not in IFC4: see IfcBuildingElementProxy |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | not in IFC4: see IfcBuildingElementProxy |
| Height | `BIMForge_BaseQuantities.Height` | not in IFC4: see IfcBuildingElementProxy |
| Length | `Qto_EarthworksFillBaseQuantities.Length` | not in IFC4: see IfcBuildingElementProxy |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | not in IFC4: see IfcBuildingElementProxy |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | not in IFC4: see IfcBuildingElementProxy |
| Width | `BIMForge_BaseQuantities.Width` | not in IFC4: see IfcBuildingElementProxy |

## IfcElementAssembly

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcFooting

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `Qto_FootingBaseQuantities.CrossSectionArea` | `Qto_FootingBaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `Qto_FootingBaseQuantities.GrossVolume` | `Qto_FootingBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_FootingBaseQuantities.GrossWeight` | `Qto_FootingBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_FootingBaseQuantities.Length` | `Qto_FootingBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcGeographicElement

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcMechanicalFastener

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcMember

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `Qto_MemberBaseQuantities.CrossSectionArea` | `Qto_MemberBaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `Qto_MemberBaseQuantities.GrossVolume` | `Qto_MemberBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_MemberBaseQuantities.GrossWeight` | `Qto_MemberBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcPile

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `Qto_PileBaseQuantities.CrossSectionArea` | `Qto_PileBaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `Qto_PileBaseQuantities.GrossVolume` | `Qto_PileBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_PileBaseQuantities.GrossWeight` | `Qto_PileBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_PileBaseQuantities.Length` | `Qto_PileBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcPipeSegment

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `Qto_PipeSegmentBaseQuantities.GrossWeight` | `Qto_PipeSegmentBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_PipeSegmentBaseQuantities.Length` | `Qto_PipeSegmentBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcPlate

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `Qto_PlateBaseQuantities.GrossVolume` | `Qto_PlateBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_PlateBaseQuantities.GrossWeight` | `Qto_PlateBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcRailing

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `BIMForge_BaseQuantities.GrossWeight` | `BIMForge_BaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_RailingBaseQuantities.Length` | `Qto_RailingBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcReinforcingBar

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `Qto_ReinforcingElementBaseQuantities.Count` | `Qto_ReinforcingElementBaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `BIMForge_BaseQuantities.GrossArea` | `BIMForge_BaseQuantities.GrossArea` |
| GrossVolume | `BIMForge_BaseQuantities.GrossVolume` | `BIMForge_BaseQuantities.GrossVolume` |
| GrossWeight | `Qto_ReinforcingElementBaseQuantities.Weight` | `Qto_ReinforcingElementBaseQuantities.Weight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_ReinforcingElementBaseQuantities.Length` | `Qto_ReinforcingElementBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcSlab

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `Qto_SlabBaseQuantities.GrossArea` | `Qto_SlabBaseQuantities.GrossArea` |
| GrossVolume | `Qto_SlabBaseQuantities.GrossVolume` | `Qto_SlabBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_SlabBaseQuantities.GrossWeight` | `Qto_SlabBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `BIMForge_BaseQuantities.Length` | `BIMForge_BaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `Qto_SlabBaseQuantities.Perimeter` | `Qto_SlabBaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcWall

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `Qto_WallBaseQuantities.GrossFootPrintArea` | `Qto_WallBaseQuantities.GrossFootprintArea` |
| GrossVolume | `Qto_WallBaseQuantities.GrossVolume` | `Qto_WallBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_WallBaseQuantities.GrossWeight` | `Qto_WallBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_WallBaseQuantities.Length` | `Qto_WallBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |

## IfcWallStandardCase

| Old name | IFC4X3 | IFC4 |
|---|---|---|
| Count | `BIMForge_BaseQuantities.Count` | `BIMForge_BaseQuantities.Count` |
| CrossSectionArea | `BIMForge_BaseQuantities.CrossSectionArea` | `BIMForge_BaseQuantities.CrossSectionArea` |
| GrossArea | `Qto_WallBaseQuantities.GrossFootPrintArea` | `Qto_WallBaseQuantities.GrossFootprintArea` |
| GrossVolume | `Qto_WallBaseQuantities.GrossVolume` | `Qto_WallBaseQuantities.GrossVolume` |
| GrossWeight | `Qto_WallBaseQuantities.GrossWeight` | `Qto_WallBaseQuantities.GrossWeight` |
| Height | `BIMForge_BaseQuantities.Height` | `BIMForge_BaseQuantities.Height` |
| Length | `Qto_WallBaseQuantities.Length` | `Qto_WallBaseQuantities.Length` |
| OuterSurfaceArea | `BIMForge_BaseQuantities.OuterSurfaceArea` | `BIMForge_BaseQuantities.OuterSurfaceArea` |
| Perimeter | `BIMForge_BaseQuantities.Perimeter` | `BIMForge_BaseQuantities.Perimeter` |
| Width | `BIMForge_BaseQuantities.Width` | `BIMForge_BaseQuantities.Width` |
