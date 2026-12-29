"""Full CadQuery assembly builder for Miscellaneous60.

Combines:
  - top_case            : export/misc60_top_wkl.step
  - bottom_case         : export/misc60_bottom.step
  - plate               : export/misc60_plate_mx_wkl.step
  - udb_c3              : ref/udb_c3.step transformed to exact 7.5 deg shelf pose
  - waffling60_envelope : lightweight parametric PCB + keepout compound

Exports:
  - export/misc60_assembly.step
  - export/udb_c3_mounted.step
  - export/waffling60_envelope.step
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

# Allow running directly from any working directory
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder

from cad import params as p

# Raw ref/udb_c3.step datum (verified from docs/interface_audit.json & STEP inspection)
UDB_RAW_PCB_CENTER_X = 75.0045
UDB_RAW_PCB_CENTER_Y = -64.7930
UDB_RAW_PCB_BOT_Z = 0.0

# Kailh hot-swap socket keepout inset from PCB edge
KAILH_SLAB_INSET = 6.0


def _make_box_from_bounds(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    z_min: float,
    z_max: float,
) -> cq.Solid:
    return cq.Solid.makeBox(
        x_max - x_min,
        y_max - y_min,
        z_max - z_min,
        pnt=cq.Vector(x_min, y_min, z_min),
    )


def build_waffling60_envelope() -> tuple[cq.Compound, dict[str, cq.Solid]]:
    """Build lightweight parametric Waffling60 PCB + underside keepout envelope."""
    # 1. Main PCB substrate (284.700 x 94.200 x 1.5914 mm, R2.0 corners)
    pcb = (
        cq.Workplane("XY")
        .workplane(offset=p.Z_PCB_BOT)
        .rect(p.PCB_W, p.PCB_H)
        .extrude(p.PCB_THICKNESS)
        .edges("|Z")
        .fillet(p.PCB_CORNER_R)
        .val()
    )

    # 2. Kailh hot-swap socket keepout slab (inset 6 mm from PCB edge)
    ks_w = p.PCB_W - 2.0 * KAILH_SLAB_INSET
    ks_h = p.PCB_H - 2.0 * KAILH_SLAB_INSET
    kailh_slab = _make_box_from_bounds(
        -ks_w / 2.0,
        +ks_w / 2.0,
        -ks_h / 2.0,
        +ks_h / 2.0,
        p.Z_KAILH_SOCKET_BOT,
        p.Z_PCB_BOT,
    )

    # 3. CON301 onboard USB-C keepout block (overhangs past PCB rear edge to +48.660)
    cx0, cx1, cy0, cy1 = p.WAFFLING_CON301_USB_BOUNDS
    con301_usb = _make_box_from_bounds(
        cx0,
        cx1,
        cy0,
        cy1,
        p.Z_USB_C_ONBOARD_BOT,
        p.Z_PCB_BOT + 1.0,
    )

    # 4. CON302/CON304 JST-SH 4-pin header keepout block
    jx0, jx1, jy0, jy1 = p.WAFFLING_CON302_JST_BOUNDS
    con302_jst = _make_box_from_bounds(
        jx0,
        jx1,
        jy0,
        jy1,
        p.Z_JST_SH_BOT,
        p.Z_PCB_BOT,
    )

    # 5. U301 MCU keepout block
    mx0, mx1, my0, my1 = p.WAFFLING_U301_MCU_BOUNDS
    u301_mcu = _make_box_from_bounds(
        mx0,
        mx1,
        my0,
        my1,
        p.Z_PCB_BOT - 0.5,
        p.Z_PCB_BOT,
    )

    parts = {
        "pcb_substrate": pcb,
        "kailh_sockets": kailh_slab,
        "con301_usb": con301_usb,
        "con302_jst": con302_jst,
        "u301_mcu": u301_mcu,
    }
    compound = cq.Compound.makeCompound(list(parts.values()))
    return compound, parts


def build_udb_c3_mounted(udb_step_path: Path | None = None) -> cq.Shape:
    """Load ref/udb_c3.step and transform it into the exact 7.5 deg shelf mount pose.

    Transform sequence on raw (x, y, z):
      1. Translate (-75.0045, +64.7930, 0.0) so PCB center is (0, 0, 0), bottom Z = 0
      2. Rotate about X-axis by -TYPING_ANGLE_DEG (-7.5 deg) so:
           +X -> u = (1, 0, 0)
           +Y -> v = (0, +cos 7.5 deg, -sin 7.5 deg)
           +Z -> w = (0, +sin 7.5 deg, +cos 7.5 deg)
      3. Translate to uvw_to_xyz(0.0, UDB_V_PCB_CENTER, UDB_W_PCB_BOT)
    """
    if udb_step_path is None:
        udb_step_path = REPO_ROOT / "ref" / "udb_c3.step"

    udb = cq.importers.importStep(str(udb_step_path)).val()
    target_origin = p.uvw_to_xyz(0.0, p.UDB_V_PCB_CENTER, p.UDB_W_PCB_BOT)

    udb_mounted = (
        udb.translate((-UDB_RAW_PCB_CENTER_X, -UDB_RAW_PCB_CENTER_Y, -UDB_RAW_PCB_BOT_Z))
        .rotate((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), -p.TYPING_ANGLE_DEG)
        .translate(target_origin)
    )
    return udb_mounted


def extract_udb_m2_hole_centers_xyz(udb_shape: cq.Shape) -> list[tuple[float, float, float]]:
    """Extract the 4 M2 mounting hole centers (projected onto PCB bottom plane) in global XYZ."""
    # Find the PCB substrate solid (largest volume solid in udb_c3.step)
    pcb_solid = max(udb_shape.Solids(), key=lambda s: s.Volume())
    holes: list[tuple[float, float, float]] = []
    seen_uv: set[tuple[float, float]] = set()

    for f in pcb_solid.Faces():
        surf = BRepAdaptor_Surface(f.wrapped)
        if surf.GetType() == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            r = cyl.Radius()
            if 0.9 <= r <= 1.3:
                loc = cyl.Location()
                u, v, w = p.xyz_to_uvw(loc.X(), loc.Y(), loc.Z())
                key = (round(u, 3), round(v, 3))
                if key not in seen_uv:
                    seen_uv.add(key)
                    # Project to w = UDB_W_PCB_BOT so comparison is along the exact mounting plane
                    holes.append(p.uvw_to_xyz(u, v, p.UDB_W_PCB_BOT))

    return sorted(holes, key=lambda pt: (round(pt[1], 2), round(pt[0], 2)))


def verify_udb_alignment(udb_mounted: cq.Shape) -> dict[str, float]:
    """Verify M2 hole alignment (< 0.01 mm) and USB-C shell centering (< 0.05 mm)."""
    actual_holes = extract_udb_m2_hole_centers_xyz(udb_mounted)
    assert len(actual_holes) == 4, f"Expected 4 UDB M2 holes, found {len(actual_holes)}"

    expected_holes = [p.uvw_to_xyz(u, v, p.UDB_W_PCB_BOT) for u, v in p.UDB_M2_HOLES_UV]
    expected_sorted = sorted(expected_holes, key=lambda pt: (round(pt[1], 2), round(pt[0], 2)))

    max_m2_err = 0.0
    for act, exp in zip(actual_holes, expected_sorted):
        err = math.dist(act, exp)
        max_m2_err = max(max_m2_err, err)

    assert max_m2_err < 0.01, f"UDB M2 hole mismatch: max_err={max_m2_err:.5f} mm (limit 0.01 mm)"

    # USB-C receptacle is the 2nd largest solid in ref/udb_c3.step (vol ~98.27 mm^3)
    solids_by_vol = sorted(udb_mounted.Solids(), key=lambda s: s.Volume(), reverse=True)
    usb_solid = solids_by_vol[1]

    # Measure USB-C receptacle outer shell rear face vertices in tilted (u, v, w) frame
    # Note: raw shell rear face is at Y = -56.5430 -> v = UDB_V_PCB_REAR,
    # X in [70.5325, 79.4725] -> u centered at -0.002,
    # Z in [1.650, 4.860] -> w centered at UDB_W_PCB_BOT + 3.255 = UDB_W_USB_CENTER.
    # Measure exact transformed vertices at v = max(v) (rear face) to avoid shield-tab Z drop.
    pts_uvw = [p.xyz_to_uvw(vtx.X, vtx.Y, vtx.Z) for vtx in usb_solid.Vertices()]
    v_rear = max(pt[1] for pt in pts_uvw)
    rear_pts = [pt for pt in pts_uvw if abs(pt[1] - v_rear) < 0.02]
    u_min = min(pt[0] for pt in rear_pts)
    u_max = max(pt[0] for pt in rear_pts)
    w_min = min(pt[2] for pt in rear_pts)
    w_max = max(pt[2] for pt in rear_pts)

    u_ctr = 0.5 * (u_min + u_max)
    w_ctr = 0.5 * (w_min + w_max)
    usb_offset_u = u_ctr - p.UDB_USB_X_OFFSET_REL_M2
    usb_offset_w = w_ctr - p.UDB_W_USB_CENTER
    usb_offset_v = v_rear - p.UDB_V_PCB_REAR
    usb_center_err = math.hypot(usb_offset_u, usb_offset_w)

    assert usb_center_err < 0.05, (
        f"USB-C shell off-center vs obround cutout: err={usb_center_err:.5f} mm "
        f"(du={usb_offset_u:.5f}, dw={usb_offset_w:.5f}, limit 0.05 mm)"
    )
    assert abs(usb_offset_v) < 0.02, f"USB-C rear face v offset={usb_offset_v:.5f} mm"

    return {
        "max_m2_err_mm": max_m2_err,
        "usb_offset_u_mm": usb_offset_u,
        "usb_offset_v_mm": usb_offset_v,
        "usb_offset_w_mm": usb_offset_w,
        "usb_center_err_mm": usb_center_err,
        "usb_shell_w_mm": u_max - u_min,
        "usb_shell_h_mm": w_max - w_min,
        "usb_v_rear_mm": v_rear,
    }


def build_and_export_assembly(out_dir: Path | None = None) -> dict[str, object]:
    """Build full Miscellaneous60 assembly and export assembly + helper STEPs."""
    if out_dir is None:
        out_dir = REPO_ROOT / "export"
    out_dir.mkdir(parents=True, exist_ok=True)

    top_path = out_dir / "misc60_top_wkl.step"
    bot_path = out_dir / "misc60_bottom.step"
    plate_path = out_dir / "misc60_plate_mx_wkl.step"

    top_shape = cq.importers.importStep(str(top_path)).val()
    bot_shape = cq.importers.importStep(str(bot_path)).val()
    plate_shape = cq.importers.importStep(str(plate_path)).val()

    udb_mounted = build_udb_c3_mounted()
    udb_metrics = verify_udb_alignment(udb_mounted)

    waffling_compound, waffling_parts = build_waffling60_envelope()

    # Build colored CadQuery Assembly
    assy = cq.Assembly(name="miscellaneous60")
    assy.add(top_shape, name="top_case", color=cq.Color(0.72, 0.74, 0.77, 1.0))
    assy.add(bot_shape, name="bottom_case", color=cq.Color(0.42, 0.44, 0.48, 1.0))
    assy.add(plate_shape, name="plate", color=cq.Color(0.82, 0.68, 0.36, 1.0))
    assy.add(udb_mounted, name="udb_c3", color=cq.Color(0.18, 0.42, 0.28, 1.0))

    # Add Waffling60 envelope sub-assembly with distinct colors for easy inspection
    waffling_assy = cq.Assembly(name="waffling60_envelope")
    waffling_assy.add(
        waffling_parts["pcb_substrate"],
        name="pcb_substrate",
        color=cq.Color(0.16, 0.19, 0.24, 1.0),
    )
    waffling_assy.add(
        waffling_parts["kailh_sockets"],
        name="kailh_sockets",
        color=cq.Color(0.85, 0.45, 0.25, 0.65),
    )
    waffling_assy.add(
        waffling_parts["con301_usb"],
        name="con301_usb",
        color=cq.Color(0.78, 0.78, 0.82, 0.85),
    )
    waffling_assy.add(
        waffling_parts["con302_jst"],
        name="con302_jst",
        color=cq.Color(0.92, 0.88, 0.76, 0.85),
    )
    waffling_assy.add(
        waffling_parts["u301_mcu"],
        name="u301_mcu",
        color=cq.Color(0.25, 0.25, 0.28, 0.85),
    )
    assy.add(waffling_assy, name="waffling60_envelope")

    assy_path = out_dir / "misc60_assembly.step"
    udb_out_path = out_dir / "udb_c3_mounted.step"
    waffling_out_path = out_dir / "waffling60_envelope.step"

    assy.export(str(assy_path))
    cq.exporters.export(udb_mounted, str(udb_out_path))
    cq.exporters.export(waffling_compound, str(waffling_out_path))

    return {
        "assembly_step": assy_path,
        "udb_mounted_step": udb_out_path,
        "waffling_envelope_step": waffling_out_path,
        "udb_metrics": udb_metrics,
        "assy": assy,
    }


if __name__ == "__main__":
    p.verify_params()
    result = build_and_export_assembly()
    m = result["udb_metrics"]
    print("=== MISCELLANEOUS60 ASSEMBLY BUILT & EXPORTED ===")
    print(f"Assembly STEP     : {result['assembly_step']}")
    print(f"UDB Mounted STEP  : {result['udb_mounted_step']}")
    print(f"Waffling Env STEP : {result['waffling_envelope_step']}")
    print(f"UDB M2 max error  : {m['max_m2_err_mm']:.6f} mm (limit < 0.01 mm)")
    print(
        f"USB-C shell err   : {m['usb_center_err_mm']:.6f} mm "
        f"(du={m['usb_offset_u_mm']:.5f}, dv={m['usb_offset_v_mm']:.5f}, dw={m['usb_offset_w_mm']:.5f}, limit < 0.05 mm)"
    )
    print(
        f"USB-C shell size  : {m['usb_shell_w_mm']:.3f} x {m['usb_shell_h_mm']:.3f} mm "
        f"at v_rear={m['usb_v_rear_mm']:.3f} mm (expected {p.UDB_V_PCB_REAR:.3f} mm)"
    )
    print("ASSEMBLY EXPORT COMPLETE!")
