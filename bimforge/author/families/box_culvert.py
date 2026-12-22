"""box_culvert -- Caltrans D80 (single) / D81 (double) CIP RC box culverts,
generalized to N cells. A section (BoxCulvertSection) times a barrel run
(SectionPrism); every bar placed, one IfcReinforcingBar a bar
(box_culvert_rebar, which records how each mark is read off the sheets).

Params (all data; agency tables live bid-side via params.tables_file):
    tables: {single: {...}, double: {...}}   # BoxCulvertSection format
    culverts:
      - name: C1
        cells: 1
        span_ft, height_ft, earth_cover_ft
        barrel_length_ft
"""
from __future__ import annotations

from collections import defaultdict

from bimforge.author.box_culvert_rebar import box_bars
from bimforge.author.box_section import BoxCulvertSection
from bimforge.author.model import Element, StructureModel
from bimforge.author.primitives import SectionPrism, bar_role
from bimforge.author.spatial import facility_default

REQUIRED = ("tables", "culverts")


@facility_default("bridge", predefined_type="CULVERT")
def build(params: dict, ctx) -> StructureModel:
    missing = [k for k in REQUIRED if params.get(k) is None]
    if missing:
        raise ValueError(f"box-culvert params missing {missing}")
    table = params["tables"]
    model = StructureModel("box-culvert", ctx)

    for c in params["culverts"]:
        tag = c["name"]
        sec = BoxCulvertSection(c["cells"], c["span_ft"], c["height_ft"],
                                c["earth_cover_ft"], table)
        length = float(c["barrel_length_ft"])
        p = SectionPrism(f"{tag} box culvert barrel", sec.outer_profile(),
                         length, voids=sec.cell_voids(),
                         ifc="IfcBuildingElementProxy", layer="S-CONC-OTLN")
        # A voided SectionPrism is not a solid L x W x H box, so it carries
        # length + net volume only (like the spillway ogee weir) -- emitting
        # bounding width/height would trip the gate's L x W x H = volume check.
        model.add(Element.from_geometry(
            p.name, p, ifc_class="IfcBuildingElementProxy", layer="S-CONC-OTLN",
            object_type="BOX_CULVERT_BARREL",
            quantities={"length_ft": length, "volume_cf": p.volume_cf}))

        seen: dict = defaultdict(int)
        for b in box_bars(sec, length, host=f"{tag} box culvert"):
            seen[(b.mark, b.size)] += 1
            model.add(Element(
                f"{tag} box culvert reinforcing {b.mark} #{b.size} "
                f"{seen[(b.mark, b.size)]}", "IfcReinforcingBar", geometry=b,
                quantities={"count": 1, "length_ft": b.length,
                            "weight_lb": b.weight},
                layer="S-REBAR", description=f"#{b.size} {b.mark}",
                predefined_type=bar_role(b.mark), bar_size=b.size))
    return model
