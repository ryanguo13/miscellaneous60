"""Parametric CNC Bottom Case generator for Miscellaneous60.

Converts Space Invaders FRL's signature sculpted underside (7.5 deg typing angle,
exact 45 deg relative under-bevels, 135 deg stepped side wings, trapezoidal
USB-C bay, 6x pill alignment pins, 8x M3 counterbored screws, 4x rubber feet)
to a 60% MX WKL layout housing the Waffling60 PCB and ai03 UDB C3 daughterboard.

Exports:
  - export/misc60_bottom.step
  - export/misc60_bottom.stl
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

# Allow running from any working directory
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq  # noqa: E402
from cad import params as p  # noqa: E402


# ==============================================================================
# Helper Planes (global & tilted 7.5 deg frame)
# ==============================================================================
def _tilt_uvw_plane(w_offset: float = 0.0) -> cq.Plane:
    """Plane parallel to the 7.5 deg exterior bottom plane at height w = w_offset.

    Local axes: +x = +u (right), +y = +v (rearward along plane), +z = +w (inward normal).
    """
    return cq.Plane(
        origin=p.uvw_to_xyz(0.0, 0.0, w_offset),
        xDir=(1.0, 0.0, 0.0),
        normal=(0.0, p.SIN_A, p.COS_A),
    )


def _tilt_uw_plane(v_offset: float = 0.0) -> cq.Plane:
    """Plane perpendicular to the 7.5 deg bottom plane at v = v_offset.

    Local axes: +x = +u (right), +y = +w (inward/upward), +z = -v (forward).
    """
    # Check right-handedness: xDir=(1,0,0), yDir=(0,SIN_A,COS_A) => zDir = x x y = (0, -COS_A, SIN_A) = -v
    return cq.Plane(
        origin=p.uvw_to_xyz(0.0, v_offset, 0.0),
        xDir=(1.0, 0.0, 0.0),
        normal=(0.0, -p.COS_A, p.SIN_A),
    )


def _rounded_rect_prism(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    z_min: float,
    z_max: float,
    r_front: float,
    r_rear: float,
) -> cq.Shape:
    """Extrude an XY rounded rectangle with independent front (-Y) and rear (+Y) radii."""
    cx = (x_min + x_max) / 2.0
    cy = (y_min + y_max) / 2.0
    wp = (
        cq.Workplane("XY")
        .workplane(offset=z_min)
        .center(cx, cy)
        .rect(x_max - x_min, y_max - y_min)
        .extrude(z_max - z_min)
    )
    if r_front > 0.0:
        front_edges = [e for e in wp.edges("|Z").vals() if e.Center().y < cy]
        wp = wp.newObject(front_edges).fillet(r_front)
    if r_rear > 0.0:
        rear_edges = [e for e in wp.edges("|Z").vals() if e.Center().y > cy]
        wp = wp.newObject(rear_edges).fillet(r_rear)
    return wp.val()


# ==============================================================================
# Exterior Sculpting Builders
# ==============================================================================
def _build_outer_sculpted_shell() -> cq.Shape:
    """Build the solid outer shell with SI FRL 7.5 deg wedge, 45 deg relative bevels,
    R10 front corner bevel transition, and 135 deg stepped left/right side wings.
    """
    z_deep = p.Z_REAR_RIDGE - 10.0  # -35.27 mm

    # 1. Outer vertical prism up to Z_SEAM
    prism = _rounded_rect_prism(
        p.CASE_X_MIN,
        p.CASE_X_MAX,
        p.CASE_Y_MIN,
        p.CASE_Y_MAX,
        z_deep,
        p.Z_SEAM,
        p.OUTER_R_FRONT,
        p.OUTER_R_REAR,
    )

    # 2. Cut everything below the 7.5 deg bottom plane (w < 0)
    tilt_w0 = _tilt_uvw_plane(0.0)
    keep_w_pos = cq.Workplane(tilt_w0).rect(600.0, 600.0).extrude(120.0).val()
    body = prism.intersect(keep_w_pos)

    # 3. Exact 3.0 mm x 45 deg perimeter chamfer measured directly off the 7.5 deg bottom face!
    # Matches SI FRL's exact CAD feature (front 52.5 deg bevel, smooth R10 corner bevel, side 45 deg bevel).
    # Build on a rear-extended prism (sharp rear corners) and intersect back with the R1 prism
    # so there is zero R1 rear-corner chamfer artifact and 100% watertight STEP export.
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
    from OCP.TopoDS import TopoDS

    ext_prism = _rounded_rect_prism(
        p.CASE_X_MIN,
        p.CASE_X_MAX,
        p.CASE_Y_MIN,
        p.CASE_Y_MAX + 15.0,
        z_deep,
        p.Z_SEAM,
        p.OUTER_R_FRONT,
        0.0,
    ).intersect(keep_w_pos)

    bot_face = min(
        ext_prism.Faces(),
        key=lambda f: f.normalAt().dot(cq.Vector(0.0, p.SIN_A, p.COS_A)),
    )
    mk_chamfer = BRepFilletAPI_MakeChamfer(ext_prism.wrapped)
    for e in bot_face.outerWire().Edges():
        if e.Center().y < p.CASE_Y_MAX + 10.0:
            mk_chamfer.AddDA(
                p.WING_OUTER_BEVEL,
                math.radians(45.0),
                TopoDS.Edge_s(e.wrapped),
                TopoDS.Face_s(bot_face.wrapped),
            )
    mk_chamfer.Build()
    if not mk_chamfer.IsDone():
        raise RuntimeError("BRepFilletAPI_MakeChamfer AddDA failed on bottom perimeter")
    body = cq.Shape(mk_chamfer.Shape()).intersect(prism)

    # 4. Rear 37.5 deg sweeping under-bevel (exact 45 deg relative to 7.5 deg bottom plane)
    # Keep points above the plane passing through (Y_REAR_RIDGE, Z_REAR_RIDGE) with slope REAR_BEVEL_SLOPE.
    rear_bevel_plane = cq.Plane(
        origin=(0.0, p.Y_REAR_RIDGE, p.Z_REAR_RIDGE),
        xDir=(1.0, 0.0, 0.0),
        normal=(
            0.0,
            -math.sin(math.radians(45.0 - p.TYPING_ANGLE_DEG)),
            math.cos(math.radians(45.0 - p.TYPING_ANGLE_DEG)),
        ),
    )
    keep_rear_bevel = cq.Workplane(rear_bevel_plane).rect(600.0, 600.0).extrude(120.0).val()
    body = body.intersect(keep_rear_bevel)

    # 5. Iconic 135 deg stepped left/right side wings
    # Profile in global X-Z (extruded along Y spanning the entire case depth):
    # Keep material ABOVE:
    #   - Outer 3.0 mm x 45 deg bevel descending from (|x|=CASE_X_MAX, Z_REAR_WALL_BOT)
    #     to (|x|=CASE_X_MAX - 3.0, Z_WING_SHELF)
    #   - Flat 17.0 mm horizontal shelf at Z_WING_SHELF inward to |x|=CASE_X_MAX - 20.0
    #   - Inner 45 deg bevel descending from (|x|=CASE_X_MAX - 20.0, Z_WING_SHELF)
    #     inward/downward to meet the 7.5 deg bottom plane.
    y_span_start = p.CASE_Y_MIN - 2.0
    y_span_len = p.CASE_D + 4.0
    z_cut_bot = z_deep - 5.0
    x_outer_pad = p.CASE_X_MAX + 5.0
    x_sh_out = p.CASE_X_MAX - p.WING_OUTER_BEVEL        # 150.375
    x_sh_in = p.CASE_X_MAX - p.WING_INNER_X_OFFSET      # 133.375
    z_drop = p.Z_WING_SHELF - z_cut_bot
    x_inner_bot = x_sh_in - z_drop  # exact 45 deg slope inward/downward

    wing_cuts: list[cq.Shape] = []
    xz_plane = cq.Plane(
        origin=(0.0, y_span_start, 0.0),
        xDir=(1.0, 0.0, 0.0),
        normal=(0.0, -1.0, 0.0),  # extrude(-y_span_len) goes along +Y
    )
    for sign in (+1.0, -1.0):
        pts = [
            (sign * x_outer_pad, z_cut_bot),
            (sign * x_outer_pad, p.Z_REAR_WALL_BOT),
            (sign * p.CASE_X_MAX, p.Z_REAR_WALL_BOT),
            (sign * x_sh_out, p.Z_WING_SHELF),
            (sign * x_sh_in, p.Z_WING_SHELF),
            (sign * x_inner_bot, z_cut_bot),
        ]
        # Ensure proper ordering for positive face area in XZ plane
        if sign < 0.0:
            pts = list(reversed(pts))
        cutter = (
            cq.Workplane(xz_plane)
            .polyline(pts)
            .close()
            .extrude(-y_span_len)
            .val()
        )
        wing_cuts.append(cutter)

    for wc in wing_cuts:
        body = body.cut(wc)

    # 6. Continuous 0.4 x 45 deg chamfer around outer top seam perimeter at Z = Z_SEAM
    top_seam_edges = [
        e
        for e in body.Edges()
        if abs(e.BoundingBox().zmin - p.Z_SEAM) < 1e-4
        and abs(e.BoundingBox().zmax - p.Z_SEAM) < 1e-4
    ]
    body = cq.Workplane(body).newObject(top_seam_edges).chamfer(p.SEAM_CHAMFER).val()

    return body


# ==============================================================================
# Internal Features & Fasteners
# ==============================================================================
def _build_alignment_pins() -> list[cq.Shape]:
    """6x stadium pill alignment pins on Z = Z_SEAM with 0.2 mm top chamfer."""
    pins: list[cq.Shape] = []
    for _pid, px, py, orient in p.ALIGNMENT_PINS:
        angle = 90.0 if orient == "Y" else 0.0
        pin = (
            cq.Workplane("XY")
            .workplane(offset=p.Z_SEAM - 0.5)  # 0.5 mm root overlap for clean fuse
            .center(px, py)
            .slot2D(p.PIN_LEN, p.PIN_W, angle=angle)
            .extrude(p.PIN_H + 0.5)
        )
        pin = pin.edges(">Z").chamfer(p.PIN_TOP_CHAMFER)
        pins.append(pin.val())
    return pins


def _build_internal_cavity_cutter() -> cq.Shape:
    """Rounded internal PCB cavity with stepped front floor keeping >= 2.0 mm wall."""
    # Start with full cavity down to Z_CAVITY_FLOOR_MAIN
    cutter = _rounded_rect_prism(
        p.CAVITY_X_MIN,
        p.CAVITY_X_MAX,
        p.CAVITY_Y_MIN,
        p.CAVITY_Y_MAX,
        p.Z_CAVITY_FLOOR_MAIN,
        p.Z_SEAM + 1.0,
        p.BOT_CAVITY_R_FRONT,
        p.BOT_CAVITY_R_REAR,
    )

    # Subtract raised front steps from the cavity cutter so the cut happens in one clean boolean
    y_prev = p.CAVITY_Y_MIN - 1.0
    for y_step_max, z_floor in p.BOT_FLOOR_STEPS:
        step_block = cq.Solid.makeBox(
            p.CAVITY_W + 2.0,
            y_step_max - y_prev,
            z_floor - (p.Z_CAVITY_FLOOR_MAIN - 1.0),
            pnt=cq.Vector(p.CAVITY_X_MIN - 1.0, y_prev, p.Z_CAVITY_FLOOR_MAIN - 1.0),
        )
        cutter = cutter.cut(step_block)
        y_prev = y_step_max

    return cutter


def _build_udb_and_usb_features() -> tuple[list[cq.Shape], list[cq.Shape]]:
    """Build rear trapezoidal USB-C bay, obround USB-C slot, internal ai03 UDB C3
    pocket, 4x M2 standoff pads (to fuse), and 4x M2 blind tap holes (to cut).

    Returns:
        (fuses, cuts)
    """
    cuts: list[cq.Shape] = []
    fuses: list[cq.Shape] = []

    v_dir = cq.Vector(0.0, p.COS_A, -p.SIN_A)
    w_dir = cq.Vector(0.0, p.SIN_A, p.COS_A)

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

    # 1. Rear trapezoidal USB-C bay (cut rearward along +v from UDB_V_BAY_BACK through rear bevel)
    # Local plane (u, w): +x = +u, +y = +w, +z = -v -> extrude(-dist) moves along +v (rearward!)
    bay_plane = _tilt_uw_plane(p.UDB_V_BAY_BACK)
    w_bot = -5.0  # Well below w = 0 bottom plane
    w_roof = p.USB_BAY_ROOF_W
    r_bay = p.USB_BAY_CORNER_R
    # For a horizontal roof filleted to 45 deg cheeks with radius R:
    # tangent setback along roof = R * tan(22.5 deg) = R * (sqrt(2) - 1)
    sharp_roof_half_w = p.USB_BAY_ROOF_FLAT_HALF_W + r_bay * math.tan(math.radians(22.5))
    # 45 deg cheek slope: du = -dw -> half width grows by (w_roof - w_bot)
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
            (e.Center().y - p.Y_REAR_RIDGE) * p.SIN_A
            + (e.Center().z - p.Z_REAR_RIDGE) * p.COS_A
            - w_roof
        )
        < 0.1
    ]
    bay_wp = bay_wp.newObject(upper_edges).fillet(r_bay)
    cuts.append(bay_wp.val())

    # 2. Obround USB-C through-cutout (rounded rect 10.00 x 4.25, R1.85)
    usb_plane = _tilt_uw_plane(p.UDB_V_BAY_BACK + 0.5)
    usb_len = (p.UDB_V_BAY_BACK + 0.5) - (p.UDB_V_PCB_REAR - 0.5)  # 2.50 mm through 1.50 mm wall
    usb_wp = (
        cq.Workplane(usb_plane)
        .center(p.UDB_USB_X_OFFSET_REL_M2, p.UDB_W_USB_CENTER)
        .rect(p.USB_SLOT_W, p.USB_SLOT_H)
        .extrude(usb_len)  # +z on usb_plane is -v (forward toward PCB)
    )
    usb_corner_edges = _edges_parallel_to(usb_wp, v_dir)
    usb_wp = usb_wp.newObject(usb_corner_edges).fillet(p.USB_SLOT_R)
    cuts.append(usb_wp.val())

    # 3. Internal ai03 UDB C3 pocket & JST cable channel
    # u in [-11.0, +11.0], v in [UDB_V_PCB_FRONT - 14.0 (-35.0), UDB_V_PCB_REAR (-4.5)],
    # w from UDB_W_FLOOR (5.0) up to w = 15.5 (breaks cleanly into main cavity Z >= -11.0).
    v_min = p.UDB_V_PCB_FRONT - 14.0
    v_max = p.UDB_V_PCB_REAR
    w_pocket_top = 15.5
    tilt_floor = _tilt_uvw_plane(p.UDB_W_FLOOR)
    pocket_wp = (
        cq.Workplane(tilt_floor)
        .center(0.0, (v_min + v_max) / 2.0)
        .rect(p.UDB_POCKET_W, v_max - v_min)
        .extrude(w_pocket_top - p.UDB_W_FLOOR)
    )
    pocket_corner_edges = _edges_parallel_to(pocket_wp, w_dir)
    pocket_wp = pocket_wp.newObject(pocket_corner_edges).fillet(1.5)
    cuts.append(pocket_wp.val())

    # 4. 4x raised M2 standoff pads (Ø4.0 x 0.50 mm up to w = UDB_W_PCB_BOT)
    # and 4x M2x0.4 blind tap holes (Ø1.60 x 3.50 mm down from w = UDB_W_PCB_BOT)
    tilt_pad_base = _tilt_uvw_plane(p.UDB_W_FLOOR - 0.5)
    tilt_pcb_bot = _tilt_uvw_plane(p.UDB_W_PCB_BOT + 0.5)
    for hu, hv in p.UDB_M2_HOLES_UV:
        pad = (
            cq.Workplane(tilt_pad_base)
            .center(hu, hv)
            .circle(p.UDB_STANDOFF_OD / 2.0)
            .extrude(p.UDB_STANDOFF_H + 0.5)
            .val()
        )
        fuses.append(pad)

        hole = (
            cq.Workplane(tilt_pcb_bot)
            .center(hu, hv)
            .circle(p.M2_TAP_DIA / 2.0)
            .extrude(-(p.M2_TAP_DEPTH + 0.5))
            .val()
        )
        cuts.append(hole)

    return fuses, cuts


def _build_m3_screw_cutters() -> list[cq.Shape]:
    """8x M3x0.5 counterbored through-holes from Z_SEAM through exterior underside."""
    cutters: list[cq.Shape] = []
    z_top = p.Z_SEAM + 1.0
    z_bot = p.Z_REAR_RIDGE - 12.0
    for _sid, sx, sy in p.M3_SCREWS:
        thru = (
            cq.Workplane("XY")
            .workplane(offset=p.M3_CB_TOP_Z - 0.5)
            .center(sx, sy)
            .circle(p.M3_THRU_DIA / 2.0)
            .extrude(z_top - (p.M3_CB_TOP_Z - 0.5))
            .val()
        )
        cb = (
            cq.Workplane("XY")
            .workplane(offset=z_bot)
            .center(sx, sy)
            .circle(p.M3_CB_DIA / 2.0)
            .extrude(p.M3_CB_TOP_Z - z_bot)
            .val()
        )
        cutters.append(thru)
        cutters.append(cb)
    return cutters


def _build_rubber_feet_cutters() -> list[cq.Shape]:
    """4x Ø8.50 x 0.60 mm rubber feet pockets on the 7.5 deg bottom plane (w = 0)."""
    cutters: list[cq.Shape] = []
    tilt_below = _tilt_uvw_plane(-0.5)
    for _fid, fu, fv in p.RUBBER_FEET_UV:
        pocket = (
            cq.Workplane(tilt_below)
            .center(fu, fv)
            .circle(p.FOOT_DIA / 2.0)
            .extrude(p.FOOT_DEPTH + 0.5)
            .val()
        )
        cutters.append(pocket)
    return cutters


# ==============================================================================
# Top-Level Assembly Builder
# ==============================================================================
def build_bottom_case() -> cq.Shape:
    """Build and return the complete Miscellaneous60 bottom case solid."""
    body = _build_outer_sculpted_shell()

    # 1. Cut internal PCB cavity with stepped front floor
    body = body.cut(_build_internal_cavity_cutter())

    # 2. Cut trapezoidal USB-C bay, obround USB slot, and internal UDB C3 pocket
    udb_fuses, udb_cuts = _build_udb_and_usb_features()
    for c in udb_cuts[:3]:  # bay, usb slot, udb pocket
        body = body.cut(c)

    # 3. Fuse UDB M2 standoff pads onto pocket floor, then drill M2 blind tap holes
    for pad in udb_fuses:
        body = body.fuse(pad)
    for hole in udb_cuts[3:]:  # 4x M2 tap holes
        body = body.cut(hole)

    # 4. Cut 8x M3 counterbored through-holes
    for mc in _build_m3_screw_cutters():
        body = body.cut(mc)

    # 5. Cut 4x rubber feet pockets on 7.5 deg underside
    for fc in _build_rubber_feet_cutters():
        body = body.cut(fc)

    # 6. Fuse 6x pill alignment pins onto Z_SEAM rim
    for pin in _build_alignment_pins():
        body = body.fuse(pin)

    return body.clean()


def _probe_z_bounds(solid: cq.Shape, x: float, y: float, z_lo: float = -30.0, z_hi: float = -1.0) -> tuple[float, float] | None:
    """Return (z_min, z_max) of solid along a thin vertical probe column at (x, y)."""
    probe = cq.Solid.makeBox(0.02, 0.02, z_hi - z_lo, pnt=cq.Vector(x - 0.01, y - 0.01, z_lo))
    inter = solid.intersect(probe)
    if inter.Volume() <= 1e-9:
        return None
    bb = inter.BoundingBox()
    return bb.zmin, bb.zmax


def export_bottom_case(out_dir: Path | None = None) -> tuple[Path, Path, cq.Shape]:
    """Generate and export misc60_bottom.step and misc60_bottom.stl."""
    if out_dir is None:
        out_dir = REPO_ROOT / "export"
    out_dir.mkdir(parents=True, exist_ok=True)

    step_path = out_dir / "misc60_bottom.step"
    stl_path = out_dir / "misc60_bottom.stl"

    solid = build_bottom_case()
    cq.exporters.export(solid, str(step_path))
    cq.exporters.export(solid, str(stl_path), tolerance=0.05, angularTolerance=0.1)
    return step_path, stl_path, solid


if __name__ == "__main__":
    p.verify_params()
    step_path, stl_path, bot = export_bottom_case()

    # Re-import STEP to verify exported watertight single solid
    reloaded = cq.importers.importStep(str(step_path)).val()
    solids = reloaded.Solids()
    bb = reloaded.BoundingBox()

    print("=== MISCELLANEOUS60 BOTTOM CASE VERIFICATION ===")
    print(f"STEP path   : {step_path}")
    print(f"STL path    : {stl_path}")
    print(f"isValid     : {reloaded.isValid()}")
    print(f"Solids      : {len(solids)}")
    print(f"Faces       : {len(reloaded.Faces())}")
    print(f"Volume      : {reloaded.Volume():.2f} mm^3 ({reloaded.Volume() * 0.00270:.1f} g Al 6061)")
    print(
        f"BBox X      : [{bb.xmin:.3f}, {bb.xmax:.3f}] (W={bb.xlen:.3f}, exp {p.CASE_W:.3f})"
    )
    print(
        f"BBox Y      : [{bb.ymin:.3f}, {bb.ymax:.3f}] (D={bb.ylen:.3f}, exp {p.CASE_D:.3f})"
    )
    print(
        f"BBox Z      : [{bb.zmin:.3f}, {bb.zmax:.3f}] (exp Z_pin_top={p.Z_SEAM + p.PIN_H:.3f}, Z_ridge={p.Z_REAR_RIDGE:.3f})"
    )

    assert reloaded.isValid(), "Exported STEP solid is invalid!"
    assert len(solids) == 1, f"Expected 1 solid, got {len(solids)}"
    assert abs(bb.xlen - p.CASE_W) < 0.02, f"Width mismatch: {bb.xlen}"
    assert abs(bb.ylen - p.CASE_D) < 0.02, f"Depth mismatch: {bb.ylen}"
    assert abs(bb.zmax - (p.Z_SEAM + p.PIN_H)) < 0.02, f"Z_max mismatch: {bb.zmax}"
    assert abs(bb.zmin - p.Z_REAR_RIDGE) < 0.05, f"Z_min mismatch: {bb.zmin}"

    print("\n--- Cross-Section Spot Checks ---")
    # 1. X-Z wing profile at Y = 0 and Y = +40
    for y_chk in [0.0, 40.0]:
        vals = []
        for x_off in [0.5, 2.0, 3.0, 10.0, 20.0, 25.0, 40.0]:
            b = _probe_z_bounds(reloaded, p.CASE_X_MAX - x_off, y_chk)
            vals.append(f"{x_off:g}:{b[0]:.2f}" if b else f"{x_off:g}:NONE")
        print(f"X-Z wing @ Y={y_chk:4.1f} (inset:z_min): " + "  ".join(vals))

    # 2. Y-Z centerline profile (X = 0) checking floor steps & outer underside
    print("Y-Z centerline (X=0):")
    for label, y_chk in [
        ("front_wall", p.CASE_Y_MIN + 0.2),
        ("front_crease", p.Y_FRONT_CREASE),
        ("step1(-46)", -46.0),
        ("step2(-40.5)", -40.5),
        ("main(-20)", -20.0),
        ("udb_pocket(35)", 35.0),
        ("rear_ridge", p.Y_REAR_RIDGE),
        ("rear_wall", p.CASE_Y_MAX - 0.2),
    ]:
        b = _probe_z_bounds(reloaded, 0.0, y_chk)
        print(f"  {label:16s} Y={y_chk:7.3f}: z=[{b[0]:7.3f}, {b[1]:7.3f}]" if b else f"  {label:16s}: NONE")

    # 3. USB-C cutout center openness check (should be open along v from UDB_V_PCB_REAR to +inf)
    cx, cy, cz = p.uvw_to_xyz(p.UDB_USB_X_OFFSET_REL_M2, p.UDB_V_BAY_BACK - 0.75, p.UDB_W_USB_CENTER)
    usb_probe = cq.Solid.makeBox(0.1, 0.1, 0.1, pnt=cq.Vector(cx - 0.05, cy - 0.05, cz - 0.05))
    usb_hit = reloaded.intersect(usb_probe).Volume()
    print(f"USB-C slot center clear check: vol={usb_hit:.6f} (expect 0.000000)")
    assert usb_hit < 1e-6, "USB-C slot center is blocked!"

    # 4. USB-C wall exists just below slot bottom
    wx, wy, wz = p.uvw_to_xyz(0.0, p.UDB_V_BAY_BACK - 0.75, p.UDB_W_PCB_BOT + 0.5)
    wall_probe = cq.Solid.makeBox(0.1, 0.1, 0.1, pnt=cq.Vector(wx - 0.05, wy - 0.05, wz - 0.05))
    wall_hit = reloaded.intersect(wall_probe).Volume()
    print(f"USB-C lower wall solid check : vol={wall_hit:.6f} (expect 0.001000)")
    assert wall_hit > 0.0009, "USB-C lower wall is missing!"

    # 5. Alignment pin count & height check
    pin_hits = 0
    for pid, px, py, _ in p.ALIGNMENT_PINS:
        b = _probe_z_bounds(reloaded, px, py, p.Z_SEAM - 0.5, p.Z_SEAM + 2.0)
        if b and abs(b[1] - (p.Z_SEAM + p.PIN_H)) < 0.02:
            pin_hits += 1
    print(f"Alignment pins verified      : {pin_hits}/{len(p.ALIGNMENT_PINS)} at X={[a[1] for a in p.ALIGNMENT_PINS]}")
    assert pin_hits == len(p.ALIGNMENT_PINS), "Alignment pin height check failed!"

    print("\nALL BOTTOM CASE VERIFICATIONS PASSED!")
