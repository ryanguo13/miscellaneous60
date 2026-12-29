"""Parametric CadQuery generator for the Miscellaneous60 Top Case (WKL).

Preserves the Space Invaders FRL design DNA adapted to a 60% MX WKL layout:
  - 306.750 x 132.250 mm outer envelope, R10 front / R1 rear corners
  - Signature 5.0 x 45 deg Front/Left/Right top chamfers running all the way
    to the rear wall (exact R10->R5 front corner cones and exact elliptical
    plane-cylinder intersections at rear R1 corners)
  - 0.4 x 45 deg rear top chamfer applied after the 5 mm side chamfers
  - 0.4 x 45 deg bottom seam chamfer around the entire outer perimeter
  - 60% WKL keywell through-cut with R1.1 corners & 0.4 x 45 deg top chamfer
  - Internal cavity (Z_SEAM -> Z_PLATE_TOP) with R3.0 corners
  - 5x top-mount plate tab relief pockets (R2.0 inner corners) & M2.5 tap holes
  - 8x M3 blind tap holes from Z_SEAM (strictly below 5 mm chamfer zone)
  - 6x pill alignment slots from Z_SEAM

Exports:
  - export/misc60_top_wkl.step
  - export/misc60_top_wkl.stl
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
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from cad import params as p


def _make_rounded_rect_prism(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    z_min: float,
    z_max: float,
    r_front: float,
    r_rear: float,
) -> cq.Workplane:
    """Create a vertical prism from a rectangle with distinct front/rear corner radii."""
    w = x_max - x_min
    d = y_max - y_min
    cx = 0.5 * (x_min + x_max)
    cy = 0.5 * (y_min + y_max)
    h = z_max - z_min

    wp = (
        cq.Workplane("XY")
        .workplane(offset=z_min)
        .center(cx, cy)
        .rect(w, d)
        .extrude(h)
    )

    if r_front > 0:
        front_edges = (
            wp.edges("|Z")
            .filter(lambda e: abs(e.Center().y - y_min) < 1e-3)
        )
        wp = front_edges.fillet(r_front)

    if r_rear > 0:
        rear_edges = (
            wp.edges("|Z")
            .filter(lambda e: abs(e.Center().y - y_max) < 1e-3)
        )
        wp = rear_edges.fillet(r_rear)

    return wp


def _make_front_left_right_5mm_cutter() -> cq.Solid:
    """Build an exact analytical cutter for the 5.0 x 45 deg F/L/R top chamfers.

    Uses 3 planar bevel wedges (Front, Left, Right) plus 2 exact 90 deg conical
    annular cutters at the R10 front corners, joined into a single cutter solid.
    The Left and Right planar wedges extend past CASE_Y_MAX so that cutting
    them against the R1 rear vertical cylinders produces exact analytical
    ellipses from Z_TOP - 5.0 (side wall) to Z_TOP - 4.0 (rear wall).
    """
    c = p.TOP_CHAMFER_FLR
    rf = p.OUTER_R_FRONT
    zt = p.Z_TOP
    pad = 2.0

    # Corner arc centers
    cx_l = p.CASE_X_MIN + rf
    cx_r = p.CASE_X_MAX - rf
    cy_f = p.CASE_Y_MIN + rf

    # Shared bevel slope line: offset_from_wall = z - (zt - c)
    # Extending by `pad` outward/down and upward/inward gives zero coplanar faces.
    z_lo = zt - c - pad
    z_hi = zt + pad

    # 1. Front planar wedge: X in [cx_l, cx_r]
    front_pts = [
        (p.CASE_Y_MIN - pad, z_lo),
        (p.CASE_Y_MIN + c + pad, z_hi),
        (p.CASE_Y_MIN - pad, z_hi),
    ]
    front_cutter = (
        cq.Workplane("YZ")
        .workplane(offset=cx_l)
        .polyline(front_pts)
        .close()
        .extrude(cx_r - cx_l)
    )

    # 2. Left planar wedge: Y in [cy_f, CASE_Y_MAX + pad]
    left_pts = [
        (p.CASE_X_MIN - pad, z_lo),
        (p.CASE_X_MIN + c + pad, z_hi),
        (p.CASE_X_MIN - pad, z_hi),
    ]
    left_cutter = (
        cq.Workplane("XZ")
        .workplane(offset=-(p.CASE_Y_MAX + pad))
        .polyline(left_pts)
        .close()
        .extrude((p.CASE_Y_MAX + pad) - cy_f)
    )
    # Note: In CadQuery's default XZ plane, normal is -Y, so offset=-(y_max+pad)
    # places the sketch at y = y_max+pad, and extrude(+L) moves in -Y to y = cy_f.
    # Verify bounds explicitly to avoid any sign error.
    bb_l = left_cutter.val().BoundingBox()
    assert abs(bb_l.ymin - cy_f) < 1e-4 and abs(bb_l.ymax - (p.CASE_Y_MAX + pad)) < 1e-4, (
        f"Left cutter Y bounds unexpected: {bb_l.ymin:.4f}..{bb_l.ymax:.4f}"
    )

    # 3. Right planar wedge: Y in [cy_f, CASE_Y_MAX + pad]
    right_pts = [
        (p.CASE_X_MAX + pad, z_lo),
        (p.CASE_X_MAX - c - pad, z_hi),
        (p.CASE_X_MAX + pad, z_hi),
    ]
    right_cutter = (
        cq.Workplane("XZ")
        .workplane(offset=-(p.CASE_Y_MAX + pad))
        .polyline(right_pts)
        .close()
        .extrude((p.CASE_Y_MAX + pad) - cy_f)
    )

    # 4. Exact 45 deg conical cutters at front R10 corners
    # Cone wall: r(z) = rf - (z - (zt - c)) = rf + zt - c - z
    r_lo = rf + pad          # at z = z_lo = zt - c - pad
    r_hi = rf - c - pad      # at z = z_hi = zt + pad
    r_out = rf + pad + 1.0   # outer wall strictly outside outer corner
    assert r_hi > 0.5, f"Cone inner radius too small: {r_hi}"

    def _make_corner_cone(cx: float, cy: float, start_angle_deg: float) -> cq.Workplane:
        # Build profile in radial (local X) vs Z (local Y) on XZ plane at y=0,
        # revolve 90 deg around Z axis, then rotate/translate into corner quadrant.
        cone_pts = [
            (r_lo, z_lo),
            (r_hi, z_hi),
            (r_out, z_hi),
            (r_out, z_lo),
        ]
        rev = (
            cq.Workplane("XZ")
            .polyline(cone_pts)
            .close()
            .revolve(90.0, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        )
        # In XZ plane, local X = global +X, local Y = global +Z.
        # After revolve around local Y (= global +Z), angle runs from +X toward -Y!
        # Let's normalize explicitly with exact rotation angle checked against bbox.
        rev = rev.rotate((0, 0, 0), (0, 0, 1), start_angle_deg).translate((cx, cy, 0.0))
        return rev

    # Right-hand rule around +Z: revolve(90) sweeps [+X (0 deg) -> +Y (+90 deg)].
    #   rotate +180 puts [0, 90] onto [180, 270] = FL quadrant (X <= cx_l, Y <= cy_f).
    #   rotate +270 puts [0, 90] onto [270, 360] = FR quadrant (X >= cx_r, Y <= cy_f).
    cone_fl = _make_corner_cone(cx_l, cy_f, 180.0)
    cone_fr = _make_corner_cone(cx_r, cy_f, 270.0)

    bb_fl = cone_fl.val().BoundingBox()
    bb_fr = cone_fr.val().BoundingBox()
    assert bb_fl.xmax <= cx_l + 1e-4 and bb_fl.ymax <= cy_f + 1e-4, (
        f"FL cone in wrong quadrant: X=[{bb_fl.xmin:.3f},{bb_fl.xmax:.3f}] Y=[{bb_fl.ymin:.3f},{bb_fl.ymax:.3f}]"
    )
    assert bb_fr.xmin >= cx_r - 1e-4 and bb_fr.ymax <= cy_f + 1e-4, (
        f"FR cone in wrong quadrant: X=[{bb_fr.xmin:.3f},{bb_fr.xmax:.3f}] Y=[{bb_fr.ymin:.3f},{bb_fr.ymax:.3f}]"
    )

    cutter = (
        front_cutter
        .union(left_cutter)
        .union(right_cutter)
        .union(cone_fl)
        .union(cone_fr)
    )
    return cutter.val()


def _make_rear_top_chamfer_cutter() -> cq.Solid:
    """Build exact 0.4 x 45 deg cutter along the rear (+Y) top edge."""
    c = p.TOP_CHAMFER_REAR
    zt = p.Z_TOP
    pad = 2.0
    pts = [
        (p.CASE_Y_MAX + pad, zt - c - pad),
        (p.CASE_Y_MAX - c - pad, zt + pad),
        (p.CASE_Y_MAX + pad, zt + pad),
    ]
    return (
        cq.Workplane("YZ")
        .workplane(offset=p.CASE_X_MIN - pad)
        .polyline(pts)
        .close()
        .extrude(p.CASE_W + 2.0 * pad)
        .val()
    )


def _make_outer_body() -> cq.Workplane:
    """Construct the outer top-case shell with exact SI FRL chamfers."""
    body = _make_rounded_rect_prism(
        x_min=p.CASE_X_MIN,
        x_max=p.CASE_X_MAX,
        y_min=p.CASE_Y_MIN,
        y_max=p.CASE_Y_MAX,
        z_min=p.Z_SEAM,
        z_max=p.Z_TOP,
        r_front=p.OUTER_R_FRONT,
        r_rear=p.OUTER_R_REAR,
    )

    # Step 1: 5.0 x 45 deg chamfer on Front, Left, Right all the way to rear wall
    body = body.cut(_make_front_left_right_5mm_cutter())

    # Step 2: 0.4 x 45 deg chamfer on Rear top edge
    body = body.cut(_make_rear_top_chamfer_cutter())

    # Step 3: Continuous 0.4 x 45 deg bottom seam chamfer around entire perimeter
    body = body.edges("<Z").chamfer(p.SEAM_CHAMFER)

    return body


def _make_keywell_cutter() -> cq.Workplane:
    """Build the 60% WKL keywell through-cutter with R1.1 interior/blocker fillets."""
    kx0, kx1 = p.KEYWELL_X_MIN, p.KEYWELL_X_MAX
    ky0, ky1 = p.KEYWELL_Y_MIN, p.KEYWELL_Y_MAX
    by1 = p.BLOCKER_Y_MAX
    bw_half = p.BLOCKER_W / 2.0
    bl_x0, bl_x1 = -p.BLOCKER_X_CENTER - bw_half, -p.BLOCKER_X_CENTER + bw_half
    br_x0, br_x1 = +p.BLOCKER_X_CENTER - bw_half, +p.BLOCKER_X_CENTER + bw_half

    # CCW 12-vertex WKL opening polygon
    pts = [
        (kx0, ky1),
        (kx0, ky0),
        (bl_x0, ky0),
        (bl_x0, by1),
        (bl_x1, by1),
        (bl_x1, ky0),
        (br_x0, ky0),
        (br_x0, by1),
        (br_x1, by1),
        (br_x1, ky0),
        (kx1, ky0),
        (kx1, ky1),
    ]

    z0 = p.Z_SEAM - 1.0
    z1 = p.Z_TOP + 1.0
    cutter = (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .polyline(pts)
        .close()
        .extrude(z1 - z0)
    )

    # Fillet all 12 vertical corner edges (distinguish outer keywell vs blocker if ever different)
    if abs(p.KEYWELL_CORNER_R - p.BLOCKER_CORNER_R) < 1e-9:
        cutter = cutter.edges("|Z").fillet(p.KEYWELL_CORNER_R)
    else:
        def _is_blocker_edge(e: cq.Edge) -> bool:
            c = e.Center()
            return c.y < by1 + 0.5 and abs(abs(c.x) - p.BLOCKER_X_CENTER) < bw_half + 0.5

        cutter = cutter.edges("|Z").filter(_is_blocker_edge).fillet(p.BLOCKER_CORNER_R)
        cutter = cutter.edges("|Z").filter(lambda e: not _is_blocker_edge(e)).fillet(p.KEYWELL_CORNER_R)

    return cutter


def _make_cavity_cutter() -> cq.Workplane:
    """Main internal cavity recessed upward from Z_SEAM to Z_PLATE_TOP (0.000)."""
    return _make_rounded_rect_prism(
        x_min=p.CAVITY_X_MIN,
        x_max=p.CAVITY_X_MAX,
        y_min=p.CAVITY_Y_MIN,
        y_max=p.CAVITY_Y_MAX,
        z_min=p.Z_SEAM - 1.0,
        z_max=p.Z_PLATE_TOP,
        r_front=p.TOP_CAVITY_R,
        r_rear=p.TOP_CAVITY_R,
    )


def _make_plate_tab_pocket_cutter(
    tx: float, ty: float, side: str, back_fillet_r: float = 2.0
) -> cq.Workplane:
    """Single top-mount plate tab relief pocket recessed upward to Z_PLATE_TOP."""
    half_w = 0.5 * p.PLATE_TAB_W + p.PLATE_TAB_POCKET_CLEARANCE  # 6.5 mm -> 13.0 mm total
    ext = 0.5 * p.PLATE_TAB_TIP_EXTENT + p.PLATE_TAB_POCKET_CLEARANCE  # 3.5 mm past hole

    if side == "REAR":
        y0 = p.CAVITY_Y_MAX - 1.0
        y1 = ty + ext
        y_back = y1
    elif side == "FRONT":
        y0 = ty - ext
        y1 = p.CAVITY_Y_MIN + 1.0
        y_back = y0
    else:
        raise ValueError(f"Unknown plate tab side: {side}")

    z0 = p.Z_SEAM - 1.0
    z1 = p.Z_PLATE_TOP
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


def _make_slot_cutter(cx: float, cy: float, orient: str) -> cq.Workplane:
    """Pill alignment slot recessed upward from Z_SEAM by SLOT_DEPTH."""
    z0 = p.Z_SEAM - 0.5
    z1 = p.Z_SEAM + p.SLOT_DEPTH
    wp = (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center(cx, cy)
        .slot2D(p.SLOT_LEN, p.SLOT_W, angle=90.0 if orient == "Y" else 0.0)
        .extrude(z1 - z0)
    )
    return wp


def _make_blind_hole_cutter(cx: float, cy: float, dia: float, z_start: float, z_end: float) -> cq.Workplane:
    """Vertical cylindrical blind hole cutter from z_start to z_end."""
    return (
        cq.Workplane("XY")
        .workplane(offset=z_start)
        .center(cx, cy)
        .circle(0.5 * dia)
        .extrude(z_end - z_start)
    )


def build_top_case() -> cq.Workplane:
    """Build and return the complete parametric Miscellaneous60 WKL top case."""
    p.verify_params()

    # 1. Outer body with exact SI FRL top & seam chamfers
    top = _make_outer_body()

    # 2. 60% WKL keywell through-cut + 0.4 x 45 deg top inner chamfer
    top = top.cut(_make_keywell_cutter())

    # Select top edges strictly belonging to the keywell opening at Z = Z_TOP
    def _is_keywell_top_edge(e: cq.Edge) -> bool:
        bb = e.BoundingBox()
        if abs(bb.zmin - p.Z_TOP) > 1e-4 or abs(bb.zmax - p.Z_TOP) > 1e-4:
            return False
        # Keywell lies strictly inside [KEYWELL_X_MIN, KEYWELL_X_MAX] x [KEYWELL_Y_MIN, KEYWELL_Y_MAX]
        # while the outer top plateau starts at X = ±148.375, Y_min = -55.125, Y_max = +71.725
        return (
            bb.xmin >= p.KEYWELL_X_MIN - 0.1
            and bb.xmax <= p.KEYWELL_X_MAX + 0.1
            and bb.ymin >= p.KEYWELL_Y_MIN - 0.1
            and bb.ymax <= p.KEYWELL_Y_MAX + 0.1
        )

    kw_top_edges = top.edges().filter(_is_keywell_top_edge)
    n_kw_edges = len(kw_top_edges.vals())
    assert n_kw_edges == 24, f"Expected 24 keywell top edges (12 lines + 12 arcs), got {n_kw_edges}"
    top = kw_top_edges.chamfer(p.KEYWELL_TOP_CHAMFER)

    # 3. Main internal cavity (Z_SEAM -> Z_PLATE_TOP)
    top = top.cut(_make_cavity_cutter())

    # 4. 5x plate tab relief pockets (Z_SEAM -> Z_PLATE_TOP)
    for _tid, tx, ty, side in p.PLATE_TABS:
        top = top.cut(_make_plate_tab_pocket_cutter(tx, ty, side, back_fillet_r=2.0))

    # 5. 5x M2.5x0.45 blind tap holes (Z_PLATE_TOP -> Z_PLATE_TOP + M2P5_TAP_DEPTH)
    for _tid, tx, ty, _side in p.PLATE_TABS:
        top = top.cut(
            _make_blind_hole_cutter(
                tx, ty, p.M2P5_TAP_DIA, p.Z_PLATE_TOP - 0.5, p.Z_PLATE_TOP + p.M2P5_TAP_DEPTH
            )
        )

    # 6. 8x M3x0.5 blind tap holes (Z_SEAM -> Z_SEAM + M3_TOP_TAP_DEPTH)
    for _sid, sx, sy in p.M3_SCREWS:
        top = top.cut(
            _make_blind_hole_cutter(
                sx, sy, p.M3_TAP_DIA, p.Z_SEAM - 0.5, p.Z_SEAM + p.M3_TOP_TAP_DEPTH
            )
        )

    # 7. 6x pill alignment slots (Z_SEAM -> Z_SEAM + SLOT_DEPTH)
    for _pid, px, py, orient in p.ALIGNMENT_PINS:
        top = top.cut(_make_slot_cutter(px, py, orient))

    return top


def _verify_and_report(top: cq.Workplane) -> None:
    """Run B-Rep validity, envelope, feature clearance, and surface-type checks."""
    solids = top.solids().vals()
    assert len(solids) == 1, f"Expected 1 solid, got {len(solids)}"
    solid = solids[0]
    assert solid.isValid(), "Exported solid failed OCCT isValid() check!"

    bb = solid.BoundingBox()
    vol = solid.Volume()
    faces = solid.Faces()
    edges = solid.Edges()

    # Verify exact bounding box
    assert abs(bb.xmin - p.CASE_X_MIN) < 1e-4, f"xmin mismatch: {bb.xmin}"
    assert abs(bb.xmax - p.CASE_X_MAX) < 1e-4, f"xmax mismatch: {bb.xmax}"
    assert abs(bb.ymin - p.CASE_Y_MIN) < 1e-4, f"ymin mismatch: {bb.ymin}"
    assert abs(bb.ymax - p.CASE_Y_MAX) < 1e-4, f"ymax mismatch: {bb.ymax}"
    assert abs(bb.zmin - p.Z_SEAM) < 1e-4, f"zmin mismatch: {bb.zmin}"
    assert abs(bb.zmax - p.Z_TOP) < 1e-4, f"zmax mismatch: {bb.zmax}"

    # Verify rear corner ellipse transition (R1 vertical cylinders stop below Z_TOP - 4.0)
    rear_r1_zmax = []
    for f in faces:
        surf = BRepAdaptor_Surface(TopoDS.Face_s(f.wrapped))
        if surf.GetType() == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            r = cyl.Radius()
            loc = cyl.Location()
            if abs(r - p.OUTER_R_REAR) < 1e-3 and loc.Y() > p.CASE_Y_MAX - 2.0:
                fbb = f.BoundingBox()
                rear_r1_zmax.append(fbb.zmax)

    # Count front R10->R5 cones (OCCT may report signed SemiAngle before STEP normalization)
    front_cones = []
    for f in faces:
        surf = BRepAdaptor_Surface(TopoDS.Face_s(f.wrapped))
        if surf.GetType() == GeomAbs_Cone:
            cone = surf.Cone()
            fbb = f.BoundingBox()
            if abs(abs(cone.SemiAngle()) - math.radians(45.0)) < 1e-3 and fbb.zmax - fbb.zmin > 4.5:
                front_cones.append((round(fbb.zmin, 3), round(fbb.zmax, 3), round(cone.Apex().Z(), 3)))
    assert len(front_cones) == 2, f"Expected 2 front R10->R5 conical bevels, got {len(front_cones)}"

    # Verify tiny/sliver faces
    min_face_area = min(f.Area() for f in faces)
    assert min_face_area > 0.05, f"Unexpected tiny sliver face detected: area={min_face_area:.6f} mm^2"

    # Verify M3 blind holes do NOT pierce 5 mm outer bevel & M2.5 leave 2.70 mm top wall
    m3_top_z = p.Z_SEAM + p.M3_TOP_TAP_DEPTH
    m3_min_bevel_margin = float("inf")
    m3_min_wall = float("inf")
    for sid, sx, sy in p.M3_SCREWS:
        dx = min(sx - p.CASE_X_MIN, p.CASE_X_MAX - sx)
        dy = min(sy - p.CASE_Y_MIN, p.CASE_Y_MAX - sy)
        if sy < p.CASE_Y_MIN + p.OUTER_R_FRONT and abs(sx) > p.CASE_X_MAX - p.OUTER_R_FRONT:
            cx = math.copysign(p.CASE_X_MAX - p.OUTER_R_FRONT, sx)
            cy = p.CASE_Y_MIN + p.OUTER_R_FRONT
            d_outer = p.OUTER_R_FRONT - math.hypot(sx - cx, sy - cy)
        else:
            d_outer = min(dx, dy)
        edge_dist = d_outer - 0.5 * p.M3_TAP_DIA
        m3_min_wall = min(m3_min_wall, edge_dist)
        z_bevel_at_edge = (p.Z_TOP - p.TOP_CHAMFER_FLR) + edge_dist
        m3_min_bevel_margin = min(m3_min_bevel_margin, z_bevel_at_edge - m3_top_z)

    m2p5_top_wall = p.Z_TOP - (p.Z_PLATE_TOP + p.M2P5_TAP_DEPTH)
    assert m3_min_bevel_margin > 0.0, f"M3 hole pierces 5 mm outer bevel: {m3_min_bevel_margin}"
    assert abs(m2p5_top_wall - 2.700) < 1e-4, f"Unexpected M2.5 top wall: {m2p5_top_wall}"

    # Check alignment slot vs plate tab pocket overlaps (informational warning)
    overlaps = []
    for pid, px, py, orient in p.ALIGNMENT_PINS:
        hl = 0.5 * p.SLOT_LEN if orient == "X" else 0.5 * p.SLOT_W
        hw = 0.5 * p.SLOT_W if orient == "X" else 0.5 * p.SLOT_LEN
        px0, px1, py0, py1 = px - hl, px + hl, py - hw, py + hw
        for tid, tx, ty, side in p.PLATE_TABS:
            tx0 = tx - (0.5 * p.PLATE_TAB_W + p.PLATE_TAB_POCKET_CLEARANCE)
            tx1 = tx + (0.5 * p.PLATE_TAB_W + p.PLATE_TAB_POCKET_CLEARANCE)
            ty0 = p.CAVITY_Y_MAX if side == "REAR" else ty - (0.5 * p.PLATE_TAB_TIP_EXTENT + p.PLATE_TAB_POCKET_CLEARANCE)
            ty1 = ty + (0.5 * p.PLATE_TAB_TIP_EXTENT + p.PLATE_TAB_POCKET_CLEARANCE) if side == "REAR" else p.CAVITY_Y_MIN
            ox = min(px1, tx1) - max(px0, tx0)
            oy = min(py1, ty1) - max(py0, ty0)
            if ox > 0 and oy > 0:
                overlaps.append((pid, tid, ox, oy))

    # Surface type summary
    type_counts = {}
    exp = TopExp_Explorer(solid.wrapped, TopAbs_FACE)
    while exp.More():
        t = BRepAdaptor_Surface(TopoDS.Face_s(exp.Current())).GetType()
        type_counts[t] = type_counts.get(t, 0) + 1
        exp.Next()

    print("=== MISCELLANEOUS60 TOP CASE (WKL) VERIFICATION ===")
    print(f"Valid solid    : {solid.isValid()} | solids={len(solids)} | faces={len(faces)} | edges={len(edges)}")
    print(f"Bounding box   : X=[{bb.xmin:.3f}, {bb.xmax:.3f}] ({bb.xlen:.3f})")
    print(f"                 Y=[{bb.ymin:.3f}, {bb.ymax:.3f}] ({bb.ylen:.3f})")
    print(f"                 Z=[{bb.zmin:.3f}, {bb.zmax:.3f}] ({bb.zlen:.3f})")
    print(f"Volume         : {vol:.2f} mm^3 ({vol * 1e-3:.2f} cm^3 | Al 6061 ~{vol * 2.70e-3:.1f} g)")
    print(f"Front R10->R5  : {len(front_cones)} conical faces -> {front_cones}")
    print(f"Rear R1 cyl    : zmax={sorted(round(z, 4) for z in rear_r1_zmax)} (expected {p.Z_TOP - p.TOP_CHAMFER_FLR + p.OUTER_R_REAR:.4f})")
    print(f"Min face area  : {min_face_area:.3f} mm^2 (no slivers)")
    print(f"M3 blind holes : Z=[{p.Z_SEAM:.3f}, {m3_top_z:.3f}], min_wall={m3_min_wall:.3f} mm, min_bevel_margin={m3_min_bevel_margin:.3f} mm (below Z_TOP-5={p.Z_TOP-p.TOP_CHAMFER_FLR:.3f})")
    print(f"M2.5 tap holes : Z=[{p.Z_PLATE_TOP:.3f}, {p.Z_PLATE_TOP + p.M2P5_TAP_DEPTH:.3f}], solid top wall={m2p5_top_wall:.3f} mm")
    print(f"Face counts    : planes={type_counts.get(GeomAbs_Plane, 0)}, cylinders={type_counts.get(GeomAbs_Cylinder, 0)}, cones={type_counts.get(GeomAbs_Cone, 0)}")
    if overlaps:
        print("WARNING: Alignment slot <-> Plate tab pocket overlaps detected from params.py:")
        for pid, tid, ox, oy in overlaps:
            print(f"  - slot '{pid}' overlaps tab pocket '{tid}' by {ox:.3f} x {oy:.3f} mm")
    else:
        print("Slot/Tab check : PASS (zero overlaps)")


def export_top_case(out_dir: Path | None = None) -> tuple[Path, Path]:
    """Build, verify, and export STEP and STL files."""
    if out_dir is None:
        out_dir = REPO_ROOT / "export"
    out_dir.mkdir(parents=True, exist_ok=True)

    step_path = out_dir / "misc60_top_wkl.step"
    stl_path = out_dir / "misc60_top_wkl.stl"

    top = build_top_case()
    _verify_and_report(top)

    cq.exporters.export(top, str(step_path))
    cq.exporters.export(top, str(stl_path), tolerance=0.05, angularTolerance=0.1)

    # Round-trip check on exported STEP file
    reloaded = cq.importers.importStep(str(step_path))
    r_solids = reloaded.solids().vals()
    assert len(r_solids) == 1, f"STEP round-trip expected 1 solid, got {len(r_solids)}"
    assert r_solids[0].isValid(), "STEP round-trip solid failed isValid()!"
    r_vol = r_solids[0].Volume()
    orig_vol = top.solids().vals()[0].Volume()
    assert abs(r_vol - orig_vol) < 1e-2, f"STEP round-trip volume mismatch: {r_vol:.3f} vs {orig_vol:.3f}"

    print(f"STEP exported  : {step_path} ({step_path.stat().st_size:,} bytes) | round-trip valid, ΔV={r_vol-orig_vol:.4f} mm^3")
    print(f"STL exported   : {stl_path} ({stl_path.stat().st_size:,} bytes)")
    return step_path, stl_path


if __name__ == "__main__":
    export_top_case()
