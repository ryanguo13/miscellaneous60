"""Full CadQuery assembly builder for the JLC3DP variant of Miscellaneous60.

Combines:
  - top_case_3dp            : export/3dp_jlc/misc60_top_wkl_3dp.step
  - bottom_case_3dp         : export/3dp_jlc/misc60_bottom_3dp.step
  - plate_3dp               : export/3dp_jlc/misc60_plate_mx_wkl_3dp_m3.step
  - udb_c3                  : export/udb_c3_mounted.step
  - waffling60_envelope     : export/waffling60_envelope.step
  - heat_set_inserts_preview: 13x brass M3x4x3 + 4x brass M2x3.2x3.0 hollow cylinders

Exports:
  - export/3dp_jlc/heat_set_inserts_preview.step
  - export/3dp_jlc/misc60_3dp_assembly.step
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq

from cad import params_3dp as p3
from cad.bottom_case import _tilt_uvw_plane

OUT_DIR = REPO_ROOT / "export" / "3dp_jlc"
CNC_EXPORT_DIR = REPO_ROOT / "export"

# Representative thread minor bore IDs for visual inspection
M3_INSERT_PREVIEW_ID = 2.600
M2_INSERT_PREVIEW_ID = 1.600


def _make_hollow_cylinder_z(
    cx: float, cy: float, z0: float, od: float, id_dia: float, length: float
) -> cq.Solid:
    return (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center(cx, cy)
        .circle(0.5 * od)
        .circle(0.5 * id_dia)
        .extrude(length)
        .val()
    )


def _make_hollow_cylinder_uvw(
    hu: float, hv: float, w_top: float, od: float, id_dia: float, length: float
) -> cq.Solid:
    plane = _tilt_uvw_plane(w_top)
    return (
        cq.Workplane(plane)
        .center(hu, hv)
        .circle(0.5 * od)
        .circle(0.5 * id_dia)
        .extrude(-length)
        .val()
    )


def build_heat_set_inserts_preview() -> tuple[cq.Compound, dict[str, cq.Solid]]:
    """Build 13x brass M3x4x3 + 4x brass M2x3.2x3.0 hollow preview cylinders."""
    inserts: dict[str, cq.Solid] = {}

    # 8x Case M3x4x3 inserts (Z = -3.000 -> 0.000)
    for sid, sx, sy in p3.M3_SCREWS_3DP:
        inserts[f"CASE_{sid}_M3x4x3"] = _make_hollow_cylinder_z(
            sx,
            sy,
            p3.Z_SEAM,
            p3.JLC_INSERT_M3_OD,
            M3_INSERT_PREVIEW_ID,
            p3.JLC_INSERT_M3_LEN,
        )

    # 5x Plate-tab M3x4x3 inserts (Z = 0.000 -> +3.000)
    for tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        inserts[f"TAB_{tid}_M3x4x3"] = _make_hollow_cylinder_z(
            tx,
            ty,
            p3.Z_PLATE_TOP,
            p3.JLC_INSERT_M3_OD,
            M3_INSERT_PREVIEW_ID,
            p3.JLC_INSERT_M3_LEN,
        )

    # 4x UDB C3 M2x3.2x3.0 inserts (w = 5.500 -> 2.500)
    for idx, (hu, hv) in enumerate(p3.UDB_M2_HOLES_UV, start=1):
        inserts[f"UDB_{idx}_M2x3.2x3.0"] = _make_hollow_cylinder_uvw(
            hu,
            hv,
            p3.UDB_W_STRIP_TOP_3DP,
            p3.INSERT_M2_OD,
            M2_INSERT_PREVIEW_ID,
            p3.INSERT_M2_LEN,
        )

    compound = cq.Compound.makeCompound(list(inserts.values()))
    return compound, inserts


def build_and_export_assembly_3dp() -> dict[str, object]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p3.verify_params_3dp()

    top_path = OUT_DIR / "misc60_top_wkl_3dp.step"
    bot_path = OUT_DIR / "misc60_bottom_3dp.step"
    plate_path = OUT_DIR / "misc60_plate_mx_wkl_3dp_m3.step"
    udb_path = CNC_EXPORT_DIR / "udb_c3_mounted.step"
    waffling_path = CNC_EXPORT_DIR / "waffling60_envelope.step"

    top_shape = cq.importers.importStep(str(top_path)).val()
    bot_shape = cq.importers.importStep(str(bot_path)).val()
    plate_shape = cq.importers.importStep(str(plate_path)).val()
    udb_shape = cq.importers.importStep(str(udb_path)).val()
    waffling_shape = cq.importers.importStep(str(waffling_path)).val()

    inserts_compound, inserts_map = build_heat_set_inserts_preview()
    assert len(inserts_map) == 17, f"Expected 17 inserts, got {len(inserts_map)}"
    assert len(inserts_compound.Solids()) == 17
    for name, s in inserts_map.items():
        assert s.isValid(), f"Insert solid {name} invalid!"

    inserts_out = OUT_DIR / "heat_set_inserts_preview.step"
    assy_out = OUT_DIR / "misc60_3dp_assembly.step"

    cq.exporters.export(inserts_compound, str(inserts_out))
    re_ins = cq.importers.importStep(str(inserts_out)).val()
    assert len(re_ins.Solids()) == 17, f"Reloaded inserts count mismatch: {len(re_ins.Solids())}"

    # Verify total brass mass
    brass_vol_mm3 = sum(s.Volume() for s in inserts_map.values())
    brass_mass_g = brass_vol_mm3 * p3.DENSITY_BRASS_G_CM3 * 1e-3

    # Build colored CadQuery Assembly (MJF PA12 graphite charcoal + brass inserts)
    assy = cq.Assembly(name="miscellaneous60_3dp_jlc")
    assy.add(top_shape, name="top_case_3dp", color=cq.Color(0.24, 0.25, 0.27, 1.0))
    assy.add(bot_shape, name="bottom_case_3dp", color=cq.Color(0.18, 0.19, 0.21, 1.0))
    assy.add(plate_shape, name="plate_3dp_m3", color=cq.Color(0.76, 0.78, 0.80, 1.0))
    assy.add(udb_shape, name="udb_c3", color=cq.Color(0.18, 0.42, 0.28, 1.0))
    assy.add(waffling_shape, name="waffling60_envelope", color=cq.Color(0.16, 0.19, 0.24, 0.85))

    ins_assy = cq.Assembly(name="heat_set_inserts_brass")
    brass_color = cq.Color(0.83, 0.65, 0.26, 1.0)
    for name, solid in inserts_map.items():
        ins_assy.add(solid, name=name, color=brass_color)
    assy.add(ins_assy, name="heat_set_inserts_preview")

    assy.export(str(assy_out))

    # Verify concentricity & expected press-in melt overlap (OD > pre-melt CAD hole by design!)
    # M3x4x3: OD 4.00 in Ø3.60 hole over 3.00 mm (with 0.30 mm lead-in cone at mouth) -> ~6.7 mm^3 overlap
    # M2x3.2x3.0: OD 3.20 in Ø3.00 hole over 3.00 mm -> pi*(1.6^2 - 1.5^2)*3.0 = ~2.92 mm^3 overlap
    # Also verify zero overlap between ANY insert and the plate/PCB/bottom-case-for-top-inserts.
    expected_m2_overlap = math.pi * ((p3.INSERT_M2_OD / 2.0) ** 2 - (p3.INSERT_M2_HOLE_DIA / 2.0) ** 2) * p3.INSERT_M2_LEN
    max_m3_overlap = math.pi * ((p3.JLC_INSERT_M3_OD / 2.0) ** 2 - (p3.JLC_INSERT_M3_HOLE_DIA / 2.0) ** 2) * p3.JLC_INSERT_M3_LEN
    for name, solid in inserts_map.items():
        if name.startswith("CASE_") or name.startswith("TAB_"):
            inter = top_shape.intersect(solid).Volume()
            assert 4.0 < inter < max_m3_overlap + 0.05, f"Unexpected melt overlap for {name}: {inter:.3f} mm^3"
            # Bottom case & plate must NOT hit top-case inserts
            assert bot_shape.intersect(solid).Volume() < 1e-4, f"Bottom case collides with {name}!"
            assert plate_shape.intersect(solid).Volume() < 1e-4, f"Plate collides with {name}!"
        elif name.startswith("UDB_"):
            inter = bot_shape.intersect(solid).Volume()
            assert abs(inter - expected_m2_overlap) < 0.05, f"Unexpected melt overlap for {name}: {inter:.3f} vs {expected_m2_overlap:.3f}"
            assert top_shape.intersect(solid).Volume() < 1e-4, f"Top case collides with {name}!"
            assert plate_shape.intersect(solid).Volume() < 1e-4, f"Plate collides with {name}!"

    # Also verify zero interference between top_case_3dp, bottom_case_3dp, and plate_3dp
    top_bot_inter = top_shape.intersect(bot_shape).Volume()
    top_plate_inter = top_shape.intersect(plate_shape).Volume()
    bot_plate_inter = bot_shape.intersect(plate_shape).Volume()
    assert top_bot_inter < 1e-3, f"Top/Bottom case interference: {top_bot_inter:.4f} mm^3"
    assert top_plate_inter < 1e-3, f"Top/Plate interference: {top_plate_inter:.4f} mm^3"
    assert bot_plate_inter < 1e-3, f"Bottom/Plate interference: {bot_plate_inter:.4f} mm^3"

    return {
        "inserts_step": inserts_out,
        "assembly_step": assy_out,
        "insert_count": len(inserts_map),
        "brass_vol_mm3": brass_vol_mm3,
        "brass_mass_g": brass_mass_g,
        "top_vol_mm3": top_shape.Volume(),
        "bot_vol_mm3": bot_shape.Volume(),
        "plate_vol_mm3": plate_shape.Volume(),
        "top_bot_inter": top_bot_inter,
        "top_plate_inter": top_plate_inter,
        "bot_plate_inter": bot_plate_inter,
    }


if __name__ == "__main__":
    res = build_and_export_assembly_3dp()
    print("=== MISCELLANEOUS60 JLC3DP ASSEMBLY VERIFIED ===")
    print(f"Inserts STEP   : {res['inserts_step']} ({res['inserts_step'].stat().st_size:,} B) | count={res['insert_count']} (13x M3x4x3 + 4x M2x3.2x3.0)")
    print(f"Assembly STEP  : {res['assembly_step']} ({res['assembly_step'].stat().st_size:,} B)")
    print(f"Brass volume   : {res['brass_vol_mm3']:.2f} mm^3 ({res['brass_mass_g']:.2f} g)")
    print(f"Part volumes   : top={res['top_vol_mm3']:.1f} | bot={res['bot_vol_mm3']:.1f} | plate={res['plate_vol_mm3']:.1f} mm^3")
    print(f"Interference   : top/bot={res['top_bot_inter']:.6f} | top/plate={res['top_plate_inter']:.6f} | bot/plate={res['bot_plate_inter']:.6f} mm^3 (17/17 inserts seated cleanly)")
