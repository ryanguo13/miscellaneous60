"""Parametric JLC3DP (MJF/SLS PA12 + heat-set inserts) Top Case (WKL) for Miscellaneous60.

Reuses the exact analytical B-Rep exterior shell, 5.0 x 45 deg F/L/R chamfers
(with conical R10->R5 front corners & exact R1 ellipse transition), 0.4 x 45 deg
rear/seam/keywell chamfers, 60% WKL blockers, and main internal cavity from
`cad/top_case.py`, and overrides internal mounting geometry using `cad/params_3dp.py`:
  - 8x case M3x4x3 insert blind holes at M3_SCREWS_3DP: Ø3.600 x 5.000 mm (Z=-3 -> +2)
  - 5x plate-tab M3x4x3 insert blind holes at PLATE_TABS_3DP: Ø3.600 x 5.000 mm (Z=0 -> +5)
  - 0.30 mm x 45 deg analytical lead-in chamfers at all 13 insert mouths
  - 5x widened plate-tab relief pockets (13.30 mm wide, 3.65 mm past y_hole, R2.0 fillets)
  - 6x widened alignment slots (8.60 x 2.60 x 1.40 mm, R1.30)

Exports:
  - export/3dp_jlc/misc60_top_wkl_3dp.step
  - export/3dp_jlc/misc60_top_wkl_3dp.stl
  - export/3dp_jlc/misc60_top_wkl_3dp.3mf
"""

from __future__ import annotations

import math
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
import trimesh
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane
from OCP.TopAbs import TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from cad import params_3dp as p3
from cad.top_case import (
    _make_blind_hole_cutter,
    _make_cavity_cutter,
    _make_keywell_cutter,
    _make_outer_body,
)

OUT_DIR = REPO_ROOT / "export" / "3dp_jlc"
INSERT_LEAD_IN_CHAMFER = 0.300  # 0.30 mm x 45 deg lead-in at insert mouth


def _make_insert_hole_cutter(
    cx: float,
    cy: float,
    dia: float,
    z_mouth: float,
    depth: float,
    lead_in: float = INSERT_LEAD_IN_CHAMFER,
) -> cq.Solid:
    """Blind vertical hole upward from z_mouth with optional 45 deg analytical lead-in cone."""
    r = 0.5 * dia
    pad = 0.5
    hole = _make_blind_hole_cutter(cx, cy, dia, z_mouth - pad, z_mouth + depth).val()

    if lead_in <= 0.0:
        return hole

    # Conical frustum revolved around global +Z: tapers from r + lead_in at z_mouth
    # to r at z_mouth + lead_in (extended downward by pad so no coplanar faces).
    pts = [
        (0.0, z_mouth - pad),
        (r + lead_in + pad, z_mouth - pad),
        (r, z_mouth + lead_in),
        (0.0, z_mouth + lead_in),
    ]
    cone = (
        cq.Workplane("XZ")
        .polyline(pts)
        .close()
        .revolve(360.0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        .translate((cx, cy, 0.0))
        .val()
    )
    return hole.fuse(cone).clean()


def _make_plate_tab_pocket_cutter_3dp(
    tx: float, ty: float, side: str, back_fillet_r: float = 2.0
) -> cq.Workplane:
    """Widened 3DP top-mount plate tab relief pocket (13.30 mm wide, 3.65 mm past y_hole)."""
    half_w = 0.5 * p3.PLATE_TAB_W + p3.PLATE_TAB_POCKET_CLEARANCE_3DP  # 6.65 -> 13.30 mm
    ext = p3.PLATE_TAB_TIP_EXTENT_3DP + p3.PLATE_TAB_POCKET_CLEARANCE_3DP  # 3.65 mm past hole

    if side == "REAR":
        y0 = p3.CAVITY_Y_MAX - 1.0
        y1 = ty + ext
        y_back = y1
    elif side == "FRONT":
        y0 = ty - ext
        y1 = p3.CAVITY_Y_MIN + 1.0
        y_back = y0
    else:
        raise ValueError(f"Unknown plate tab side: {side}")

    z0 = p3.Z_SEAM - 1.0
    z1 = p3.Z_PLATE_TOP
    pocket = (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center(tx, 0.5 * (y0 + y1))
        .rect(2.0 * half_w, y1 - y0)
        .extrude(z1 - z0)
    )

    if back_fillet_r > 0:
        back_edges = (
            pocket.edges("|Z")
            .filter(lambda e: abs(e.Center().y - y_back) < 1e-3)
        )
        pocket = back_edges.fillet(back_fillet_r)

    return pocket


def _make_slot_cutter_3dp(cx: float, cy: float, orient: str) -> cq.Workplane:
    """Widened 3DP pill alignment slot (8.60 x 2.60 x 1.40 mm, R1.30)."""
    z0 = p3.Z_SEAM - 0.5
    z1 = p3.Z_SEAM + p3.SLOT_DEPTH_3DP
    return (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center(cx, cy)
        .slot2D(p3.SLOT_LEN_3DP, p3.SLOT_W_3DP, angle=90.0 if orient == "Y" else 0.0)
        .extrude(z1 - z0)
    )


def build_top_case_3dp() -> cq.Workplane:
    """Build and return the complete JLC3DP Miscellaneous60 WKL top case."""
    p3.verify_params_3dp()

    # 1. Exact proven outer body (5x45 F/L/R, R10->R5 cones, R1 ellipse, 0.4 rear & seam)
    top = _make_outer_body()

    # 2. 60% WKL keywell through-cut + 0.4 x 45 deg top inner chamfer
    top = top.cut(_make_keywell_cutter())

    def _is_keywell_top_edge(e: cq.Edge) -> bool:
        bb = e.BoundingBox()
        if abs(bb.zmin - p3.Z_TOP) > 1e-4 or abs(bb.zmax - p3.Z_TOP) > 1e-4:
            return False
        return (
            bb.xmin >= p3.KEYWELL_X_MIN - 0.1
            and bb.xmax <= p3.KEYWELL_X_MAX + 0.1
            and bb.ymin >= p3.KEYWELL_Y_MIN - 0.1
            and bb.ymax <= p3.KEYWELL_Y_MAX + 0.1
        )

    kw_top_edges = top.edges().filter(_is_keywell_top_edge)
    n_kw_edges = len(kw_top_edges.vals())
    assert n_kw_edges == 24, f"Expected 24 keywell top edges, got {n_kw_edges}"
    top = kw_top_edges.chamfer(p3.KEYWELL_TOP_CHAMFER)

    # 3. Main internal cavity (Z_SEAM -> Z_PLATE_TOP)
    top = top.cut(_make_cavity_cutter())

    # 4. 5x widened 3DP plate-tab relief pockets (Z_SEAM -> Z_PLATE_TOP)
    for _tid, tx, ty, side in p3.PLATE_TABS_3DP:
        top = top.cut(_make_plate_tab_pocket_cutter_3dp(tx, ty, side, back_fillet_r=2.0))

    # 5. 5x plate-tab M3x4x3 insert blind holes (Z=0.000 -> +5.000) + 0.3 mm lead-in
    for _tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        top = top.cut(
            _make_insert_hole_cutter(
                tx,
                ty,
                p3.JLC_INSERT_M3_HOLE_DIA,
                p3.Z_PLATE_TOP,
                p3.JLC_INSERT_M3_HOLE_DEPTH,
            )
        )

    # 6. 8x case M3x4x3 insert blind holes (Z=-3.000 -> +2.000) + 0.3 mm lead-in
    for _sid, sx, sy in p3.M3_SCREWS_3DP:
        top = top.cut(
            _make_insert_hole_cutter(
                sx,
                sy,
                p3.JLC_INSERT_M3_HOLE_DIA,
                p3.Z_SEAM,
                p3.JLC_INSERT_M3_HOLE_DEPTH,
            )
        )

    # 7. 6x widened 3DP alignment slots (8.60 x 2.60 x 1.40 mm)
    for _pid, px, py, orient in p3.ALIGNMENT_PINS:
        top = top.cut(_make_slot_cutter_3dp(px, py, orient))

    return cq.Workplane("XY").add(top.val().clean())


def export_stl_and_3mf(
    shape: cq.Workplane | cq.Shape,
    stl_path: Path,
    threemf_path: Path,
    tolerance: float = 0.015,
    angular_tolerance: float = 0.08,
) -> dict[str, object]:
    """Export high-res binary STL and millimeter 3MF, verifying watertightness & volume."""
    cq.exporters.export(
        shape,
        str(stl_path),
        tolerance=tolerance,
        angularTolerance=angular_tolerance,
    )

    stl_mesh = trimesh.load_mesh(str(stl_path), force="mesh")
    assert stl_mesh.is_watertight, f"STL mesh is NOT watertight: {stl_path}"
    assert stl_mesh.is_volume, f"STL mesh is NOT a valid volume: {stl_path}"

    # Export millimeter 3MF via trimesh
    stl_mesh.metadata["units"] = "millimeter"
    stl_mesh.export(str(threemf_path), file_type="3mf")

    # Confirm 3MF unit attribute & reload geometry
    with zipfile.ZipFile(threemf_path, "r") as zf:
        model_xml = zf.read("3D/3dmodel.model").decode("utf-8", errors="replace")
        has_mm = 'unit="millimeter"' in model_xml
    assert has_mm, f"3MF missing unit=\"millimeter\": {threemf_path}"

    mf_mesh = trimesh.load(str(threemf_path), force="mesh")
    assert mf_mesh.is_watertight, f"3MF mesh is NOT watertight: {threemf_path}"
    assert mf_mesh.is_volume, f"3MF mesh is NOT a valid volume: {threemf_path}"

    return {
        "stl_bytes": stl_path.stat().st_size,
        "threemf_bytes": threemf_path.stat().st_size,
        "stl_faces": len(stl_mesh.faces),
        "stl_watertight": bool(stl_mesh.is_watertight),
        "stl_is_volume": bool(stl_mesh.is_volume),
        "stl_volume_mm3": float(stl_mesh.volume),
        "mf_faces": len(mf_mesh.faces),
        "mf_watertight": bool(mf_mesh.is_watertight),
        "mf_is_volume": bool(mf_mesh.is_volume),
        "mf_volume_mm3": float(mf_mesh.volume),
        "mf_unit_mm": has_mm,
    }


def _verify_and_report(top: cq.Workplane) -> float:
    solids = top.solids().vals()
    assert len(solids) == 1, f"Expected 1 solid, got {len(solids)}"
    solid = solids[0]
    assert solid.isValid(), "Top case 3DP solid failed OCCT isValid()!"

    bb = solid.BoundingBox()
    vol = solid.Volume()
    faces = solid.Faces()

    assert abs(bb.xmin - p3.CASE_X_MIN) < 1e-4
    assert abs(bb.xmax - p3.CASE_X_MAX) < 1e-4
    assert abs(bb.ymin - p3.CASE_Y_MIN) < 1e-4
    assert abs(bb.ymax - p3.CASE_Y_MAX) < 1e-4
    assert abs(bb.zmin - p3.Z_SEAM) < 1e-4
    assert abs(bb.zmax - p3.Z_TOP) < 1e-4

    # Count front R10->R5 cones and 13 lead-in cones
    front_cones = 0
    leadin_cones = 0
    for f in faces:
        surf = BRepAdaptor_Surface(TopoDS.Face_s(f.wrapped))
        if surf.GetType() == GeomAbs_Cone:
            cone = surf.Cone()
            fbb = f.BoundingBox()
            if abs(abs(cone.SemiAngle()) - math.radians(45.0)) < 1e-3:
                if fbb.zmax - fbb.zmin > 4.5:
                    front_cones += 1
                elif abs((fbb.zmax - fbb.zmin) - INSERT_LEAD_IN_CHAMFER) < 0.05:
                    leadin_cones += 1
    assert front_cones == 2, f"Expected 2 front R10->R5 cones, got {front_cones}"
    assert leadin_cones == 13, f"Expected 13 insert lead-in cones, got {leadin_cones}"

    # Verify zero sliver faces
    min_area = min(f.Area() for f in faces)
    assert min_area > 0.05, f"Sliver face detected: min_area={min_area:.6f} mm^2"

    # Surface type summary
    type_counts = {}
    exp = TopExp_Explorer(solid.wrapped, TopAbs_FACE)
    while exp.More():
        t = BRepAdaptor_Surface(TopoDS.Face_s(exp.Current())).GetType()
        type_counts[t] = type_counts.get(t, 0) + 1
        exp.Next()

    # Check zero slot <-> tab pocket overlaps
    for pid, px, py, orient in p3.ALIGNMENT_PINS:
        hl = 0.5 * p3.SLOT_LEN_3DP if orient == "X" else 0.5 * p3.SLOT_W_3DP
        hw = 0.5 * p3.SLOT_W_3DP if orient == "X" else 0.5 * p3.SLOT_LEN_3DP
        px0, px1, py0, py1 = px - hl, px + hl, py - hw, py + hw
        for tid, tx, ty, side in p3.PLATE_TABS_3DP:
            half_w = 0.5 * p3.PLATE_TAB_W + p3.PLATE_TAB_POCKET_CLEARANCE_3DP
            ext = p3.PLATE_TAB_TIP_EXTENT_3DP + p3.PLATE_TAB_POCKET_CLEARANCE_3DP
            tx0, tx1 = tx - half_w, tx + half_w
            ty0 = p3.CAVITY_Y_MAX if side == "REAR" else ty - ext
            ty1 = ty + ext if side == "REAR" else p3.CAVITY_Y_MIN
            assert not (min(px1, tx1) > max(px0, tx0) and min(py1, ty1) > max(py0, ty0)), (
                f"3DP slot '{pid}' overlaps tab pocket '{tid}'!"
            )

    # Probe exact insert hole depth/radius clearance: all 13 holes should be EMPTY at mouth+4.9 and SOLID at mouth+5.1
    for sid, sx, sy in p3.M3_SCREWS_3DP:
        p_in = cq.Vector(sx, sy, p3.Z_SEAM + p3.JLC_INSERT_M3_HOLE_DEPTH - 0.1)
        p_out = cq.Vector(sx, sy, p3.Z_SEAM + p3.JLC_INSERT_M3_HOLE_DEPTH + 0.1)
        assert not solid.isInside(p_in), f"Case insert {sid} too shallow!"
        assert solid.isInside(p_out), f"Case insert {sid} too deep!"
    for tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        p_in = cq.Vector(tx, ty, p3.Z_PLATE_TOP + p3.JLC_INSERT_M3_HOLE_DEPTH - 0.1)
        p_out = cq.Vector(tx, ty, p3.Z_PLATE_TOP + p3.JLC_INSERT_M3_HOLE_DEPTH + 0.1)
        assert not solid.isInside(p_in), f"Tab insert {tid} too shallow!"
        assert solid.isInside(p_out), f"Tab insert {tid} too deep!"

    print("=== MISCELLANEOUS60 TOP CASE 3DP (JLC3DP) VERIFICATION ===")
    print(f"Valid solid    : {solid.isValid()} | solids={len(solids)} | faces={len(faces)} | min_area={min_area:.3f} mm^2")
    print(f"Bounding box   : X=[{bb.xmin:.3f}, {bb.xmax:.3f}] ({bb.xlen:.3f}) | "
          f"Y=[{bb.ymin:.3f}, {bb.ymax:.3f}] ({bb.ylen:.3f}) | "
          f"Z=[{bb.zmin:.3f}, {bb.zmax:.3f}] ({bb.zlen:.3f})")
    print(f"Volume         : {vol:.2f} mm^3 ({vol * 1e-3:.2f} cm^3 | MJF PA12 ~{vol * p3.DENSITY_PA12_MJF_G_CM3 * 1e-3:.1f} g | 9000R ~{vol * p3.DENSITY_RESIN_9000R_G_CM3 * 1e-3:.1f} g)")
    print(f"Bevels/cones   : {front_cones} front R10->R5 cones | {leadin_cones}x 0.30x45° insert lead-in cones")
    print(f"Face counts    : planes={type_counts.get(GeomAbs_Plane, 0)}, cylinders={type_counts.get(GeomAbs_Cylinder, 0)}, cones={type_counts.get(GeomAbs_Cone, 0)}")
    print("Slot/Tab check : PASS (zero overlaps, 13/13 blind insert holes depth=5.00 mm verified)")
    return vol


def export_top_case_3dp(out_dir: Path | None = None) -> tuple[Path, Path, Path]:
    if out_dir is None:
        out_dir = OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    step_path = out_dir / "misc60_top_wkl_3dp.step"
    stl_path = out_dir / "misc60_top_wkl_3dp.stl"
    mf_path = out_dir / "misc60_top_wkl_3dp.3mf"

    top = build_top_case_3dp()
    orig_vol = _verify_and_report(top)

    cq.exporters.export(top, str(step_path))
    reloaded = cq.importers.importStep(str(step_path))
    r_solids = reloaded.solids().vals()
    assert len(r_solids) == 1 and r_solids[0].isValid()
    r_vol = r_solids[0].Volume()
    assert abs(r_vol - orig_vol) < 0.05, f"STEP round-trip ΔV={r_vol - orig_vol:.4f}"

    mesh_stats = export_stl_and_3mf(top, stl_path, mf_path)
    print(f"STEP exported  : {step_path} ({step_path.stat().st_size:,} B) | ΔV={r_vol - orig_vol:.4f} mm^3")
    print(f"STL exported   : {stl_path} ({mesh_stats['stl_bytes']:,} B) | faces={mesh_stats['stl_faces']:,} | watertight={mesh_stats['stl_watertight']} | is_volume={mesh_stats['stl_is_volume']} | V={mesh_stats['stl_volume_mm3']:.1f} mm^3")
    print(f"3MF exported   : {mf_path} ({mesh_stats['threemf_bytes']:,} B) | faces={mesh_stats['mf_faces']:,} | watertight={mesh_stats['mf_watertight']} | is_volume={mesh_stats['mf_is_volume']} | unit_mm={mesh_stats['mf_unit_mm']}")
    return step_path, stl_path, mf_path


if __name__ == "__main__":
    export_top_case_3dp()
