"""Parametric JLC3DP (MJF/SLS PA12 + heat-set inserts) Bottom Case for Miscellaneous60.

Reuses the exact sculpted exterior shell (7.5 deg wedge, 52.5/37.5 deg under-bevels,
AddDA(3.0, 45 deg) front R10 corner bevel, 135 deg stepped side wings, 0.4 x 45 deg
seam chamfer, stepped front floor, 4x rubber feet pockets, 6x pill alignment pins)
from `cad/bottom_case.py`, and overrides features using `cad/params_3dp.py`:
  - 8x widened M3 clearance (Ø3.500) & counterbores (Ø6.400, shoulder Z=-6.000)
    at M3_SCREWS_3DP (FM1/FM2 shifted to Y=-53.475)
  - 5x Ø7.500 x 0.800 mm M3 button-head screw relief pockets on top mating rim
    (Z=-3.000 -> -3.800) centered at PLATE_TABS_3DP
  - Widened USB-C obround cutout (10.400 x 4.650, R2.050)
  - UDB C3 pocket with solid raised mounting strips (w=5.500) + central solder
    relief trench (u in [-4.5, +4.5], v in [-24.0, -4.5], w=5.000) — NO fragile
    Ø4.0 mm standoff rings!
  - 4x M2x3.2x3.0 blind insert holes at UDB_M2_HOLES_UV: Ø3.000 x 3.800 mm
    (w=5.500 -> 1.700)

Exports:
  - export/3dp_jlc/misc60_bottom_3dp.step
  - export/3dp_jlc/misc60_bottom_3dp.stl
  - export/3dp_jlc/misc60_bottom_3dp.3mf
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
from cad.bottom_case import (
    _build_alignment_pins,
    _build_internal_cavity_cutter,
    _build_outer_sculpted_shell,
    _build_rubber_feet_cutters,
    _probe_z_bounds,
    _tilt_uw_plane,
    _tilt_uvw_plane,
)
from cad.top_case_3dp import export_stl_and_3mf

OUT_DIR = REPO_ROOT / "export" / "3dp_jlc"


def _build_udb_and_usb_features_3dp() -> list[cq.Shape]:
    """Build rear trapezoidal USB-C bay, widened obround slot, solid-strip UDB C3
    pocket + central solder relief trench, and 4x M2x3.2x3.0 blind insert holes.
    """
    cuts: list[cq.Shape] = []
    v_dir = cq.Vector(0.0, p3.COS_A, -p3.SIN_A)
    w_dir = cq.Vector(0.0, p3.SIN_A, p3.COS_A)

    def _edges_parallel_to(wp_obj: cq.Workplane, direction: cq.Vector) -> list[cq.Edge]:
        res = []
        for e in wp_obj.edges().vals():
            if e.geomType() != "LINE":
                continue
            d = e.endPoint() - e.startPoint()
            if d.Length < 1e-6:
                continue
            if abs(d.normalized().dot(direction)) > 0.999:
                res.append(e)
        return res

    # 1. Rear trapezoidal USB-C bay (identical exterior scoop as CNC)
    bay_plane = _tilt_uw_plane(p3.UDB_V_BAY_BACK)
    w_bot = -5.0
    w_roof = p3.USB_BAY_ROOF_W
    r_bay = p3.USB_BAY_CORNER_R
    sharp_roof_half_w = p3.USB_BAY_ROOF_FLAT_HALF_W + r_bay * math.tan(math.radians(22.5))
    u_bot = sharp_roof_half_w + (w_roof - w_bot)

    bay_pts = [
        (-u_bot, w_bot),
        (+u_bot, w_bot),
        (+sharp_roof_half_w, w_roof),
        (-sharp_roof_half_w, w_roof),
    ]
    bay_wp = cq.Workplane(bay_plane).polyline(bay_pts).close().extrude(-40.0)
    upper_edges = [
        e
        for e in _edges_parallel_to(bay_wp, v_dir)
        if abs(
            (e.Center().y - p3.Y_REAR_RIDGE) * p3.SIN_A
            + (e.Center().z - p3.Z_REAR_RIDGE) * p3.COS_A
            - w_roof
        )
        < 0.1
    ]
    bay_wp = bay_wp.newObject(upper_edges).fillet(r_bay)
    cuts.append(bay_wp.val())

    # 2. Widened 3DP obround USB-C through-cutout (10.400 x 4.650, R2.050)
    usb_plane = _tilt_uw_plane(p3.UDB_V_BAY_BACK + 0.5)
    usb_len = (p3.UDB_V_BAY_BACK + 0.5) - (p3.UDB_V_PCB_REAR - 0.5)
    usb_wp = (
        cq.Workplane(usb_plane)
        .center(p3.UDB_USB_X_OFFSET_REL_M2, p3.UDB_W_USB_CENTER)
        .rect(p3.USB_SLOT_W_3DP, p3.USB_SLOT_H_3DP)
        .extrude(usb_len)
    )
    usb_corner_edges = _edges_parallel_to(usb_wp, v_dir)
    usb_wp = usb_wp.newObject(usb_corner_edges).fillet(p3.USB_SLOT_R_3DP)
    cuts.append(usb_wp.val())

    # 3. Internal ai03 UDB C3 pocket cut down to w = UDB_W_STRIP_TOP_3DP (5.500)
    #    This leaves solid raised mounting strips across u in [-11, -4.5] & [+4.5, +11]!
    v_min = p3.UDB_V_PCB_FRONT - 14.0  # -35.0
    v_max = p3.UDB_V_PCB_REAR          # -4.5
    w_pocket_top = 15.5
    tilt_strip = _tilt_uvw_plane(p3.UDB_W_STRIP_TOP_3DP)
    pocket_wp = (
        cq.Workplane(tilt_strip)
        .center(0.0, 0.5 * (v_min + v_max))
        .rect(p3.UDB_POCKET_W, v_max - v_min)
        .extrude(w_pocket_top - p3.UDB_W_STRIP_TOP_3DP)
    )
    pocket_corner_edges = _edges_parallel_to(pocket_wp, w_dir)
    pocket_wp = pocket_wp.newObject(pocket_corner_edges).fillet(1.5)
    cuts.append(pocket_wp.val())

    # 4. Central solder relief trench: u in [-4.5, +4.5], v in [-24.0, -4.5], w = 5.000
    trench_v_min = -24.0
    trench_v_max = p3.UDB_V_PCB_REAR  # -4.5
    tilt_trench = _tilt_uvw_plane(p3.UDB_W_TRENCH_FLOOR_3DP)
    trench_wp = (
        cq.Workplane(tilt_trench)
        .center(0.0, 0.5 * (trench_v_min + trench_v_max))
        .rect(2.0 * p3.UDB_TRENCH_HALF_W_3DP, trench_v_max - trench_v_min)
        .extrude((p3.UDB_W_STRIP_TOP_3DP + 0.5) - p3.UDB_W_TRENCH_FLOOR_3DP)
    )
    cuts.append(trench_wp.val())

    # 5. 4x M2x3.2x3.0 blind insert holes (Ø3.000 x 3.800 mm, w=5.500 -> 1.700)
    tilt_strip_above = _tilt_uvw_plane(p3.UDB_W_STRIP_TOP_3DP + 0.5)
    for hu, hv in p3.UDB_M2_HOLES_UV:
        hole = (
            cq.Workplane(tilt_strip_above)
            .center(hu, hv)
            .circle(p3.INSERT_M2_HOLE_DIA / 2.0)
            .extrude(-(p3.INSERT_M2_HOLE_DEPTH + 0.5))
            .val()
        )
        cuts.append(hole)

    return cuts


def _build_m3_screw_cutters_3dp() -> list[cq.Shape]:
    """8x widened M3 clearance (Ø3.500) & counterbores (Ø6.400) at M3_SCREWS_3DP."""
    cutters: list[cq.Shape] = []
    z_top = p3.Z_SEAM + 1.0
    z_bot = p3.Z_REAR_RIDGE - 12.0
    for _sid, sx, sy in p3.M3_SCREWS_3DP:
        thru = (
            cq.Workplane("XY")
            .workplane(offset=p3.M3_CB_TOP_Z_3DP - 0.5)
            .center(sx, sy)
            .circle(p3.M3_THRU_DIA_3DP / 2.0)
            .extrude(z_top - (p3.M3_CB_TOP_Z_3DP - 0.5))
            .val()
        )
        cb = (
            cq.Workplane("XY")
            .workplane(offset=z_bot)
            .center(sx, sy)
            .circle(p3.M3_CB_DIA_3DP / 2.0)
            .extrude(p3.M3_CB_TOP_Z_3DP - z_bot)
            .val()
        )
        cutters.append(thru)
        cutters.append(cb)
    return cutters


def _build_plate_screw_relief_cutters_3dp() -> list[cq.Shape]:
    """5x Ø7.500 x 0.800 mm circular relief pockets on top mating rim (Z=-3.00 -> -3.80)."""
    cutters: list[cq.Shape] = []
    z_bot = p3.Z_SEAM - p3.PLATE_SCREW_RELIEF_DEPTH_3DP
    z_top = p3.Z_SEAM + 0.5
    for _tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        pocket = (
            cq.Workplane("XY")
            .workplane(offset=z_bot)
            .center(tx, ty)
            .circle(p3.PLATE_SCREW_RELIEF_DIA_3DP / 2.0)
            .extrude(z_top - z_bot)
            .val()
        )
        cutters.append(pocket)
    return cutters


def build_bottom_case_3dp() -> cq.Shape:
    """Build and return the complete JLC3DP Miscellaneous60 bottom case solid."""
    p3.verify_params_3dp()

    body = _build_outer_sculpted_shell()

    # 1. Cut internal PCB cavity with stepped front floor
    body = body.cut(_build_internal_cavity_cutter())

    # 2. Cut trapezoidal USB-C bay, widened USB slot, solid-strip UDB pocket + trench, 4x M2 inserts
    for c in _build_udb_and_usb_features_3dp():
        body = body.cut(c)

    # 3. Cut 8x widened M3 counterbored through-holes at M3_SCREWS_3DP
    for mc in _build_m3_screw_cutters_3dp():
        body = body.cut(mc)

    # 4. Cut 5x M3 plate-screw button-head relief pockets on top rim (Z=-3.0 -> -3.8)
    for rc in _build_plate_screw_relief_cutters_3dp():
        body = body.cut(rc)

    # 5. Cut 4x rubber feet pockets on 7.5 deg underside
    for fc in _build_rubber_feet_cutters():
        body = body.cut(fc)

    # 6. Fuse 6x pill alignment pins onto Z_SEAM rim
    for pin in _build_alignment_pins():
        body = body.fuse(pin)

    return body.clean()


def _verify_and_report(reloaded: cq.Shape) -> None:
    solids = reloaded.Solids()
    bb = reloaded.BoundingBox()
    vol = reloaded.Volume()
    faces = reloaded.Faces()
    min_area = min(f.Area() for f in faces)

    assert reloaded.isValid(), "Exported Bottom Case 3DP STEP is invalid!"
    assert len(solids) == 1, f"Expected 1 solid, got {len(solids)}"
    assert abs(bb.xlen - p3.CASE_W) < 0.02, f"Width mismatch: {bb.xlen}"
    assert abs(bb.ylen - p3.CASE_D) < 0.02, f"Depth mismatch: {bb.ylen}"
    assert abs(bb.zmax - (p3.Z_SEAM + p3.PIN_H)) < 0.02, f"Z_max mismatch: {bb.zmax}"
    assert abs(bb.zmin - p3.Z_REAR_RIDGE) < 0.05, f"Z_min mismatch: {bb.zmin}"

    # Verify USB-C widened cutout center clear & lower wall solid
    cx, cy, cz = p3.uvw_to_xyz(p3.UDB_USB_X_OFFSET_REL_M2, p3.UDB_V_BAY_BACK - 0.75, p3.UDB_W_USB_CENTER)
    assert reloaded.intersect(cq.Solid.makeBox(0.1, 0.1, 0.1, pnt=cq.Vector(cx - 0.05, cy - 0.05, cz - 0.05))).Volume() < 1e-6
    wx, wy, wz = p3.uvw_to_xyz(0.0, p3.UDB_V_BAY_BACK - 0.75, p3.UDB_W_PCB_BOT + 0.5)
    assert reloaded.intersect(cq.Solid.makeBox(0.1, 0.1, 0.1, pnt=cq.Vector(wx - 0.05, wy - 0.05, wz - 0.05))).Volume() > 0.0009

    # Verify solid raised mounting strips (w=5.500) vs central trench (w=5.000)
    # Strip point: u = -7.0, v = -14.0 -> solid at w=5.40, empty at w=5.60
    s_in = cq.Vector(*p3.uvw_to_xyz(-7.0, -14.0, 5.40))
    s_out = cq.Vector(*p3.uvw_to_xyz(-7.0, -14.0, 5.60))
    assert reloaded.isInside(s_in), "UDB mounting strip missing at w=5.40!"
    assert not reloaded.isInside(s_out), "UDB mounting strip too high at w=5.60!"

    # Trench point: u = 0.0, v = -14.0 -> solid at w=4.90, empty at w=5.10
    t_in = cq.Vector(*p3.uvw_to_xyz(0.0, -14.0, 4.90))
    t_out = cq.Vector(*p3.uvw_to_xyz(0.0, -14.0, 5.10))
    assert reloaded.isInside(t_in), "UDB trench floor missing at w=4.90!"
    assert not reloaded.isInside(t_out), "UDB trench too shallow at w=5.10!"

    # Verify 4x M2x3.2x3.0 blind insert holes (w=5.500 -> 1.700)
    for hu, hv in p3.UDB_M2_HOLES_UV:
        h_empty = cq.Vector(*p3.uvw_to_xyz(hu, hv, p3.UDB_W_STRIP_TOP_3DP - p3.INSERT_M2_HOLE_DEPTH + 0.1))
        h_solid = cq.Vector(*p3.uvw_to_xyz(hu, hv, p3.UDB_W_STRIP_TOP_3DP - p3.INSERT_M2_HOLE_DEPTH - 0.1))
        assert not reloaded.isInside(h_empty), f"UDB M2 hole ({hu}, {hv}) too shallow!"
        assert reloaded.isInside(h_solid), f"UDB M2 hole ({hu}, {hv}) too deep (floor pierced)!"

    # Verify 5x M3 BHCS relief pockets (Z=-3.00 -> -3.80)
    for tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        p_empty = cq.Vector(tx, ty, p3.Z_SEAM - p3.PLATE_SCREW_RELIEF_DEPTH_3DP + 0.1)
        p_solid = cq.Vector(tx, ty, p3.Z_SEAM - p3.PLATE_SCREW_RELIEF_DEPTH_3DP - 0.1)
        assert not reloaded.isInside(p_empty), f"BHCS relief pocket {tid} too shallow!"
        assert reloaded.isInside(p_solid), f"BHCS relief pocket {tid} too deep!"

    # Verify 6x alignment pins height
    pin_hits = 0
    for _pid, px, py, _ in p3.ALIGNMENT_PINS:
        b = _probe_z_bounds(reloaded, px, py, p3.Z_SEAM - 0.5, p3.Z_SEAM + 2.0)
        if b and abs(b[1] - (p3.Z_SEAM + p3.PIN_H)) < 0.02:
            pin_hits += 1
    assert pin_hits == len(p3.ALIGNMENT_PINS), f"Alignment pins verified: {pin_hits}/6"

    # Verify 8x M3 holes clear at top rim and counterbore open below shoulder
    for sid, sx, sy in p3.M3_SCREWS_3DP:
        assert not reloaded.isInside(cq.Vector(sx, sy, p3.Z_SEAM - 0.5)), f"M3 thru {sid} blocked!"
        assert not reloaded.isInside(cq.Vector(sx, sy, p3.M3_CB_TOP_Z_3DP - 0.5)), f"M3 CB {sid} blocked!"

    print("=== MISCELLANEOUS60 BOTTOM CASE 3DP (JLC3DP) VERIFICATION ===")
    print(f"Valid solid    : {reloaded.isValid()} | solids={len(solids)} | faces={len(faces)} | min_area={min_area:.4f} mm^2")
    print(f"Bounding box   : X=[{bb.xmin:.3f}, {bb.xmax:.3f}] ({bb.xlen:.3f}) | "
          f"Y=[{bb.ymin:.3f}, {bb.ymax:.3f}] ({bb.ylen:.3f}) | "
          f"Z=[{bb.zmin:.3f}, {bb.zmax:.3f}] ({bb.zlen:.3f})")
    print(f"Volume         : {vol:.2f} mm^3 ({vol * 1e-3:.2f} cm^3 | MJF PA12 ~{vol * p3.DENSITY_PA12_MJF_G_CM3 * 1e-3:.1f} g | 9000R ~{vol * p3.DENSITY_RESIN_9000R_G_CM3 * 1e-3:.1f} g)")
    print("UDB C3 pocket  : solid strips w=5.500 | trench w=5.000 (u=[-4.5,4.5], v=[-24.0,-4.5]) | 4x M2 Ø3.00x3.80 (floor=1.70 mm) PASS")
    print("BHCS reliefs   : 5x Ø7.50x0.80 mm (Z=-3.00->-3.80) PASS | 8x M3 thru/cb=Ø3.50/Ø6.40 PASS | 6x alignment pins PASS")


def export_bottom_case_3dp(out_dir: Path | None = None) -> tuple[Path, Path, Path]:
    if out_dir is None:
        out_dir = OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    step_path = out_dir / "misc60_bottom_3dp.step"
    stl_path = out_dir / "misc60_bottom_3dp.stl"
    mf_path = out_dir / "misc60_bottom_3dp.3mf"

    solid = build_bottom_case_3dp()
    orig_vol = solid.Volume()
    cq.exporters.export(solid, str(step_path))

    reloaded = cq.importers.importStep(str(step_path)).val()
    _verify_and_report(reloaded)
    r_vol = reloaded.Volume()
    # Note: OCCT AddDA(3.0, 45°) corner bevel BSpline re-tessellation on STEP round-trip
    # can produce ~0.0001% (~0.37 mm^3 on 337,694 mm^3) numerical volume delta.
    rel_dv = abs(r_vol - orig_vol) / orig_vol
    assert rel_dv < 1e-5, f"STEP round-trip ΔV={r_vol - orig_vol:.4f} ({rel_dv:.2e})"

    mesh_stats = export_stl_and_3mf(solid, stl_path, mf_path)
    print(f"STEP exported  : {step_path} ({step_path.stat().st_size:,} B) | ΔV={r_vol - orig_vol:.4f} mm^3")
    print(f"STL exported   : {stl_path} ({mesh_stats['stl_bytes']:,} B) | faces={mesh_stats['stl_faces']:,} | watertight={mesh_stats['stl_watertight']} | is_volume={mesh_stats['stl_is_volume']} | V={mesh_stats['stl_volume_mm3']:.1f} mm^3")
    print(f"3MF exported   : {mf_path} ({mesh_stats['threemf_bytes']:,} B) | faces={mesh_stats['mf_faces']:,} | watertight={mesh_stats['mf_watertight']} | is_volume={mesh_stats['mf_is_volume']} | unit_mm={mesh_stats['mf_unit_mm']}")
    return step_path, stl_path, mf_path


if __name__ == "__main__":
    export_bottom_case_3dp()
