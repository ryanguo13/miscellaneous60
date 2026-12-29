"""Parametric 1.50 mm 60% MX WKL top-mount plate generator for Miscellaneous60.

Layout:
  - ANSI + Tsangan 7U WKL bottom row (1.5 - [1u blocker] - 1.5 - 7u - 1.5 - [1u blocker] - 1.5)
  - Row 0: 13 x 1u + dual-layout Backspace (2u ANSI OR split 1u+1u)
  - Row 1: 1.5u Tab + 12 x 1u + 1.5u Backslash
  - Row 2: dual-layout Caps Lock (stepped OR centered 1.75u) + 11 x 1u + 2.25u ANSI Enter
  - Row 3: 2.25u LShift + 10 x 1u + dual-layout RShift (2.75u full OR split 1.75u+1u)
  - Row 4: Tsangan 7u WKL (1.5u Ctrl, [1u blocker], 1.5u Alt, 7u Spacebar, 1.5u Alt, [1u blocker], 1.5u Ctrl)
  - 5x top-mount tabs matching exact PLATE_TABS in cad/params.py (Ø2.70 mm for M2.5 button head)
  - Dalco 959 Mini proven Cherry PCB-mount stabilizer cutout geometry (6.75 x 14.0, R0.5 corners)
  - Stress-relief 19.05 x 1.0 mm flex slots intentionally omitted (2.525 mm edge band cannot maintain
    >= 1.50 mm bridges on both sides of a 1.0 mm slot).

Exports:
  - export/misc60_plate_mx_wkl.step
  - export/misc60_plate_mx_wkl.stl
  - export/misc60_plate_mx_wkl.dxf  (R2010, mm, exact closed LWPOLYLINE with arc bulges on layer CUT)
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from pathlib import Path

# Ensure repo root is importable when running from any working directory
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
import ezdxf
from OCP.BRepTools import BRepTools_WireExplorer

from cad.params import (
    KEY_UNIT,
    MX_CUTOUT,
    MX_CUTOUT_R,
    PLATE_BODY_H,
    PLATE_BODY_W,
    PLATE_CORNER_R,
    PLATE_TAB_CORNER_R,
    PLATE_TAB_HOLE_DIA,
    PLATE_TAB_W,
    PLATE_TABS,
    PLATE_THICKNESS,
    PLATE_X_MAX,
    PLATE_X_MIN,
    PLATE_Y_MAX,
    PLATE_Y_MIN,
    STAB_HOUSING_H,
    STAB_HOUSING_W,
    Z_PLATE_BOT,
    Z_PLATE_TOP,
)

# ==============================================================================
# LAYOUT CONSTANTS (verified against ref/dalco/PLATE_ANSI_V2.step & waffling60)
# ==============================================================================
STAB_2U_HALF_PITCH = 11.938          # 23.876 mm / 2 (0.940" Cherry 2u stabilizer pitch)
STAB_7U_HALF_PITCH = 57.150          # 114.300 mm / 2 (4.500" Cherry 7u stabilizer pitch)
STAB_Y_SHIFT_MINUS = -1.000          # LShift, Enter, RShift, Backspace (big hole on -Y side)
STAB_Y_SHIFT_PLUS = +1.000           # 7u Spacebar (big hole on +Y side)

TAB_TIP_PAST_HOLE = 3.000            # Tab extends 3.0 mm past mounting hole center
TAB_BASE_FILLET_R = 1.500            # Base transition fillet where tab joins main body
MIN_BRIDGE_MM = 1.500                # Minimum CNC/laser-safe web thickness

EXPORT_DIR = REPO_ROOT / "export"
OUT_STEP = EXPORT_DIR / "misc60_plate_mx_wkl.step"
OUT_STL = EXPORT_DIR / "misc60_plate_mx_wkl.stl"
OUT_DXF = EXPORT_DIR / "misc60_plate_mx_wkl.dxf"

# ==============================================================================
# CUTOUT DEFINITIONS
# ==============================================================================
@dataclass(frozen=True)
class Rect:
    xmin: float
    xmax: float
    ymin: float
    ymax: float


def rect_centered(cx: float, cy: float, w: float, h: float) -> Rect:
    return Rect(cx - w / 2.0, cx + w / 2.0, cy - h / 2.0, cy + h / 2.0)


def mx_rect(cx: float, cy: float) -> Rect:
    return rect_centered(cx, cy, MX_CUTOUT, MX_CUTOUT)


def stab_rect(cx: float, cy: float, y_shift: float) -> Rect:
    return rect_centered(cx, cy + y_shift, STAB_HOUSING_W, STAB_HOUSING_H)


def build_layout_cutout_groups() -> tuple[list[tuple[str, list[Rect]]], list[tuple[str, float, float]]]:
    """Return (cutout_groups, switch_centers).

    Each group is a list of axis-aligned Rects to be boolean-unioned into one 2D cutout
    profile (single rectangle for normal switches/stabs; multi-rectangle union for
    dual-layout Backspace and RShift openings). All inner concave corners receive
    R = MX_CUTOUT_R (0.5 mm).
    """
    u = KEY_UNIT
    groups: list[tuple[str, list[Rect]]] = []
    switch_centers: list[tuple[str, float, float]] = []

    # --------------------------------------------------------------------------
    # Row 0 (Y = +2u = +38.100): Esc, 1..0, -, =, dual Backspace (2u | 1u+1u)
    # --------------------------------------------------------------------------
    y0 = +2.0 * u
    r0_labels = ["Esc", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "="]
    for i, label in enumerate(r0_labels):
        cx = (-7.0 + i) * u
        groups.append((f"R0_{label}", [mx_rect(cx, y0)]))
        switch_centers.append((f"R0_{label}", cx, y0))

    # Backspace: full 2u center (+6.5u) + split 1u+1u (+6.0u, +7.0u) + 2u Cherry stabs
    bs_center_x = +6.5 * u
    switch_centers.append(("R0_BS_2u", bs_center_x, y0))
    switch_centers.append(("R0_BS_splitL", +6.0 * u, y0))
    switch_centers.append(("R0_BS_splitR", +7.0 * u, y0))
    groups.append((
        "R0_Backspace_dual",
        [
            Rect(+6.0 * u - MX_CUTOUT / 2.0, +7.0 * u + MX_CUTOUT / 2.0, y0 - MX_CUTOUT / 2.0, y0 + MX_CUTOUT / 2.0),
            stab_rect(bs_center_x - STAB_2U_HALF_PITCH, y0, STAB_Y_SHIFT_MINUS),
            stab_rect(bs_center_x + STAB_2U_HALF_PITCH, y0, STAB_Y_SHIFT_MINUS),
        ],
    ))

    # --------------------------------------------------------------------------
    # Row 1 (Y = +1u = +19.050): 1.5u Tab, Q..P, [, ], 1.5u Backslash
    # --------------------------------------------------------------------------
    y1 = +1.0 * u
    tab_x = -6.75 * u
    groups.append(("R1_Tab", [mx_rect(tab_x, y1)]))
    switch_centers.append(("R1_Tab", tab_x, y1))

    r1_labels = ["Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "[", "]"]
    for i, label in enumerate(r1_labels):
        cx = (-5.5 + i) * u
        groups.append((f"R1_{label}", [mx_rect(cx, y1)]))
        switch_centers.append((f"R1_{label}", cx, y1))

    bslash_x = +6.75 * u
    groups.append(("R1_Backslash", [mx_rect(bslash_x, y1)]))
    switch_centers.append(("R1_Backslash", bslash_x, y1))

    # --------------------------------------------------------------------------
    # Row 2 (Y = 0.000): dual Caps (stepped | centered), A..L, ;, ', 2.25u Enter
    # --------------------------------------------------------------------------
    y2 = 0.0
    caps_stepped_x = -6.875 * u
    caps_centered_x = -6.625 * u
    switch_centers.append(("R2_Caps_stepped", caps_stepped_x, y2))
    switch_centers.append(("R2_Caps_centered", caps_centered_x, y2))
    groups.append((
        "R2_CapsLock_dual",
        [Rect(caps_stepped_x - MX_CUTOUT / 2.0, caps_centered_x + MX_CUTOUT / 2.0, y2 - MX_CUTOUT / 2.0, y2 + MX_CUTOUT / 2.0)],
    ))

    r2_labels = ["A", "S", "D", "F", "G", "H", "J", "K", "L", ";", "'"]
    for i, label in enumerate(r2_labels):
        cx = (-5.25 + i) * u
        groups.append((f"R2_{label}", [mx_rect(cx, y2)]))
        switch_centers.append((f"R2_{label}", cx, y2))

    enter_x = +6.375 * u
    switch_centers.append(("R2_Enter", enter_x, y2))
    groups.append(("R2_Enter", [mx_rect(enter_x, y2)]))
    groups.append(("R2_Enter_stabL", [stab_rect(enter_x - STAB_2U_HALF_PITCH, y2, STAB_Y_SHIFT_MINUS)]))
    groups.append(("R2_Enter_stabR", [stab_rect(enter_x + STAB_2U_HALF_PITCH, y2, STAB_Y_SHIFT_MINUS)]))

    # --------------------------------------------------------------------------
    # Row 3 (Y = -1u = -19.050): 2.25u LShift, Z..M, ,, ., /, dual RShift
    # --------------------------------------------------------------------------
    y3 = -1.0 * u
    lshift_x = -6.375 * u
    switch_centers.append(("R3_LShift", lshift_x, y3))
    groups.append(("R3_LShift", [mx_rect(lshift_x, y3)]))
    groups.append(("R3_LShift_stabL", [stab_rect(lshift_x - STAB_2U_HALF_PITCH, y3, STAB_Y_SHIFT_MINUS)]))
    groups.append(("R3_LShift_stabR", [stab_rect(lshift_x + STAB_2U_HALF_PITCH, y3, STAB_Y_SHIFT_MINUS)]))

    r3_labels = ["Z", "X", "C", "V", "B", "N", "M", ",", ".", "/"]
    for i, label in enumerate(r3_labels):
        cx = (-4.75 + i) * u
        groups.append((f"R3_{label}", [mx_rect(cx, y3)]))
        switch_centers.append((f"R3_{label}", cx, y3))

    # RShift: full 2.75u (+6.125u) with 2u stabs OR split 1.75u (+5.625u) + 1u (+7.0u)
    rshift_full_x = +6.125 * u
    rshift_175_x = +5.625 * u
    rshift_1u_x = +7.0 * u
    switch_centers.append(("R3_RShift_275u", rshift_full_x, y3))
    switch_centers.append(("R3_RShift_175u", rshift_175_x, y3))
    switch_centers.append(("R3_RShift_1u", rshift_1u_x, y3))
    groups.append((
        "R3_RShift_dual_L",
        [
            Rect(rshift_175_x - MX_CUTOUT / 2.0, rshift_full_x + MX_CUTOUT / 2.0, y3 - MX_CUTOUT / 2.0, y3 + MX_CUTOUT / 2.0),
            stab_rect(rshift_full_x - STAB_2U_HALF_PITCH, y3, STAB_Y_SHIFT_MINUS),
        ],
    ))
    groups.append((
        "R3_RShift_dual_R",
        [
            mx_rect(rshift_1u_x, y3),
            stab_rect(rshift_full_x + STAB_2U_HALF_PITCH, y3, STAB_Y_SHIFT_MINUS),
        ],
    ))

    # --------------------------------------------------------------------------
    # Row 4 (Y = -2u = -38.100): Tsangan 7U WKL (no cutouts at ±5.5u blockers!)
    # --------------------------------------------------------------------------
    y4 = -2.0 * u
    for label, cx in [
        ("R4_LCtrl", -6.75 * u),
        ("R4_LAlt", -4.25 * u),
        ("R4_Space7u", 0.0),
        ("R4_RAlt", +4.25 * u),
        ("R4_RCtrl", +6.75 * u),
    ]:
        groups.append((label, [mx_rect(cx, y4)]))
        switch_centers.append((label, cx, y4))

    groups.append(("R4_Space7u_stabL", [stab_rect(-STAB_7U_HALF_PITCH, y4, STAB_Y_SHIFT_PLUS)]))
    groups.append(("R4_Space7u_stabR", [stab_rect(+STAB_7U_HALF_PITCH, y4, STAB_Y_SHIFT_PLUS)]))

    return groups, switch_centers


# ==============================================================================
# CAD SOLID BUILDER
# ==============================================================================
def _make_rect_solid(r: Rect, z0: float, height: float) -> cq.Solid:
    return (
        cq.Workplane("XY")
        .workplane(offset=z0)
        .center((r.xmin + r.xmax) / 2.0, (r.ymin + r.ymax) / 2.0)
        .rect(r.xmax - r.xmin, r.ymax - r.ymin)
        .extrude(height)
        .val()
    )


def _make_rect_union_wire_solid(
    ccw_pts: list[tuple[float, float]],
    z0: float,
    height: float,
    corner_r: float,
) -> cq.Solid:
    """Build an exact extruded orthogonal polygon solid with R=corner_r on convex corners only.

    Matches Dalco PLATE_ANSI_V2.step: concave (inside-of-hole) corners are exact R=0.5 mm
    circular arcs; re-entrant (outside-of-material) corners stay sharp 90 deg.
    """
    n = len(ccw_pts)
    # Build exact 2D LINE + quarter-circle tangentArc edges
    def _unit(vx: float, vy: float) -> tuple[float, float]:
        length = math.hypot(vx, vy)
        return (vx / length, vy / length)

    seg_starts: list[tuple[float, float]] = []
    seg_ends: list[tuple[float, float]] = []
    arc_info: list[tuple[bool, tuple[float, float], tuple[float, float], tuple[float, float]] | None] = []

    for i in range(n):
        p_prev = ccw_pts[(i - 1) % n]
        p_curr = ccw_pts[i]
        p_next = ccw_pts[(i + 1) % n]
        u_in = _unit(p_curr[0] - p_prev[0], p_curr[1] - p_prev[1])
        u_out = _unit(p_next[0] - p_curr[0], p_next[1] - p_curr[1])
        cross = u_in[0] * u_out[1] - u_in[1] * u_out[0]
        is_convex = cross > 0.0  # CCW polygon: left turn = convex corner
        if is_convex:
            len_in = math.hypot(p_curr[0] - p_prev[0], p_curr[1] - p_prev[1])
            len_out = math.hypot(p_next[0] - p_curr[0], p_next[1] - p_curr[1])
            assert len_in >= corner_r - 1e-9 and len_out >= corner_r - 1e-9, (
                f"Edge too short for R={corner_r} at {p_curr}: in={len_in:.4f}, out={len_out:.4f}"
            )
            a_start = (p_curr[0] - u_in[0] * corner_r, p_curr[1] - u_in[1] * corner_r)
            a_end = (p_curr[0] + u_out[0] * corner_r, p_curr[1] + u_out[1] * corner_r)
            # Midpoint of CCW quarter-circle centered at p_curr - u_in*r + u_out*r
            cx = a_start[0] + u_out[0] * corner_r
            cy = a_start[1] + u_out[1] * corner_r
            mx = cx + (u_in[0] - u_out[0]) * corner_r / math.sqrt(2.0)
            my = cy + (u_in[1] - u_out[1]) * corner_r / math.sqrt(2.0)
            seg_starts.append(a_start)
            seg_ends.append(a_end)
            arc_info.append((True, a_start, (mx, my), a_end))
        else:
            seg_starts.append(p_curr)
            seg_ends.append(p_curr)
            arc_info.append(None)

    edges: list[cq.Edge] = []
    for i in range(n):
        info = arc_info[i]
        if info is not None:
            _, a_start, a_mid, a_end = info
            edges.append(cq.Edge.makeThreePointArc(
                cq.Vector(a_start[0], a_start[1], z0),
                cq.Vector(a_mid[0], a_mid[1], z0),
                cq.Vector(a_end[0], a_end[1], z0),
            ))
        p0 = seg_ends[i]
        p1 = seg_starts[(i + 1) % n]
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) > 1e-7:
            edges.append(cq.Edge.makeLine(
                cq.Vector(p0[0], p0[1], z0),
                cq.Vector(p1[0], p1[1], z0),
            ))

    wire = cq.Wire.assembleEdges(edges)
    face = cq.Face.makeFromWires(wire)
    return cq.Solid.extrudeLinear(face, cq.Vector(0.0, 0.0, height))


def _make_cutout_tool(rects: list[Rect], z0: float, height: float, corner_r: float) -> cq.Solid:
    if len(rects) == 1:
        r = rects[0]
        return (
            cq.Workplane("XY")
            .workplane(offset=z0)
            .center((r.xmin + r.xmax) / 2.0, (r.ymin + r.ymax) / 2.0)
            .rect(r.xmax - r.xmin, r.ymax - r.ymin)
            .extrude(height)
            .edges("|Z")
            .fillet(corner_r)
            .val()
        )
    # Build exact CCW orthogonal boundary from the named multi-rect union shapes
    # (Backspace dual, RShift dual L, RShift dual R)
    r_sw = rects[0]
    if len(rects) == 3:
        # Backspace: switch top + left/right stabs protruding downward
        sl, sr = rects[1], rects[2]
        ccw = [
            (r_sw.xmin, r_sw.ymin),
            (sl.xmin, r_sw.ymin),
            (sl.xmin, sl.ymin),
            (sl.xmax, sl.ymin),
            (sl.xmax, r_sw.ymin),
            (sr.xmin, r_sw.ymin),
            (sr.xmin, sr.ymin),
            (sr.xmax, sr.ymin),
            (sr.xmax, r_sw.ymin),
            (r_sw.xmax, r_sw.ymin),
            (r_sw.xmax, r_sw.ymax),
            (r_sw.xmin, r_sw.ymax),
        ]
    elif len(rects) == 2:
        st = rects[1]
        if st.xmin > r_sw.xmin:
            # RShift_dual_L: stab sits inside X range, protrudes downward
            ccw = [
                (r_sw.xmin, r_sw.ymin),
                (st.xmin, r_sw.ymin),
                (st.xmin, st.ymin),
                (st.xmax, st.ymin),
                (st.xmax, r_sw.ymin),
                (r_sw.xmax, r_sw.ymin),
                (r_sw.xmax, r_sw.ymax),
                (r_sw.xmin, r_sw.ymax),
            ]
        else:
            # RShift_dual_R: stab protrudes left and downward from 1u switch
            ccw = [
                (st.xmin, st.ymin),
                (st.xmax, st.ymin),
                (st.xmax, r_sw.ymin),
                (r_sw.xmax, r_sw.ymin),
                (r_sw.xmax, r_sw.ymax),
                (r_sw.xmin, r_sw.ymax),
                (r_sw.xmin, st.ymax),
                (st.xmin, st.ymax),
            ]
    else:
        raise ValueError(f"Unsupported multi-rect cutout count: {len(rects)}")
    return _make_rect_union_wire_solid(ccw, z0, height, corner_r)


def build_plate() -> tuple[cq.Workplane, list[tuple[str, list[Rect]]], list[tuple[str, float, float]]]:
    """Construct the complete 1.50 mm Miscellaneous60 MX WKL plate solid."""
    groups, switch_centers = build_layout_cutout_groups()

    # 1. Main body rectangle (Z ∈ [Z_PLATE_BOT, Z_PLATE_TOP])
    body = (
        cq.Workplane("XY")
        .workplane(offset=Z_PLATE_BOT)
        .rect(PLATE_BODY_W, PLATE_BODY_H)
        .extrude(PLATE_THICKNESS)
    )

    # 2. Fuse 5x top-mount tabs (overlap 1.0 mm into body for watertight union)
    tab_overlap = 1.0
    for _tid, tx, ty, side in PLATE_TABS:
        if side == "REAR":
            y_bot = PLATE_Y_MAX - tab_overlap
            y_top = ty + TAB_TIP_PAST_HOLE
        else:
            y_bot = ty - TAB_TIP_PAST_HOLE
            y_top = PLATE_Y_MIN + tab_overlap
        tab_solid = _make_rect_solid(
            Rect(tx - PLATE_TAB_W / 2.0, tx + PLATE_TAB_W / 2.0, y_bot, y_top),
            Z_PLATE_BOT,
            PLATE_THICKNESS,
        )
        body = cq.Workplane("XY").add(body.val().fuse(tab_solid).clean())

    # 3. Fillet outer perimeter vertical edges:
    #    - Main body 4 corners: R = PLATE_CORNER_R (1.5 mm)
    #    - Tab tip 10 corners: R = PLATE_TAB_CORNER_R (1.0 mm)
    #    - Tab base 10 transition corners: R = TAB_BASE_FILLET_R (1.5 mm)
    body_corner_edges = []
    tab_tip_edges = []
    tab_base_edges = []
    solid_outer = body.val()
    for e in solid_outer.Edges():
        if e.geomType() != "LINE":
            continue
        p0, p1 = e.startPoint(), e.endPoint()
        if abs(p0.x - p1.x) > 1e-6 or abs(p0.y - p1.y) > 1e-6:
            continue
        ex, ey = p0.x, p0.y
        if abs(abs(ex) - PLATE_X_MAX) < 1e-3 and abs(abs(ey) - PLATE_Y_MAX) < 1e-3:
            body_corner_edges.append(e)
        elif abs(ey - PLATE_Y_MAX) < 1e-3 or abs(ey - PLATE_Y_MIN) < 1e-3:
            tab_base_edges.append(e)
        else:
            tab_tip_edges.append(e)

    assert len(body_corner_edges) == 4, f"Expected 4 body corners, got {len(body_corner_edges)}"
    assert len(tab_base_edges) == 10, f"Expected 10 tab base corners, got {len(tab_base_edges)}"
    assert len(tab_tip_edges) == 10, f"Expected 10 tab tip corners, got {len(tab_tip_edges)}"

    solid_outer = solid_outer.fillet(PLATE_CORNER_R, body_corner_edges + tab_base_edges)
    # Re-fetch tip edges after first fillet (topology pointers change)
    tip_edges_after = [
        e for e in solid_outer.Edges()
        if e.geomType() == "LINE"
        and abs(e.startPoint().x - e.endPoint().x) < 1e-6
        and abs(e.startPoint().y - e.endPoint().y) < 1e-6
        and (e.startPoint().y > PLATE_Y_MAX + 5.0 or e.startPoint().y < PLATE_Y_MIN - 5.0)
    ]
    assert len(tip_edges_after) == 10, f"Expected 10 tab tip edges after base fillet, got {len(tip_edges_after)}"
    solid_outer = solid_outer.fillet(PLATE_TAB_CORNER_R, tip_edges_after)

    # 4. Build single compound of all cutouts (switch/stab cutouts + 5x Ø2.70 mm tab holes)
    cut_z0 = Z_PLATE_BOT - 1.0
    cut_h = PLATE_THICKNESS + 2.0
    cut_tools: list[cq.Solid] = [
        _make_cutout_tool(rects, cut_z0, cut_h, MX_CUTOUT_R)
        for _name, rects in groups
    ]
    for _tid, tx, ty, _side in PLATE_TABS:
        hole = (
            cq.Workplane("XY")
            .workplane(offset=cut_z0)
            .center(tx, ty)
            .circle(PLATE_TAB_HOLE_DIA / 2.0)
            .extrude(cut_h)
            .val()
        )
        cut_tools.append(hole)

    cut_compound = cq.Compound.makeCompound(cut_tools)
    final_solid = solid_outer.cut(cut_compound).clean()
    return cq.Workplane("XY").add(final_solid), groups, switch_centers


# ==============================================================================
# DXF EXPORT (EXACT CLOSED LWPOLYLINE WITH ARC BULGES)
# ==============================================================================
def _ordered_wire_edges(wire: cq.Wire) -> list[cq.Edge]:
    """Return wire edges in exact continuous head-to-tail order."""
    exp = BRepTools_WireExplorer(wire.wrapped)
    result: list[cq.Edge] = []
    while exp.More():
        result.append(cq.Edge(exp.Current()))
        exp.Next()
    return result


def _circumcenter_xy(p0: cq.Vector, pm: cq.Vector, p1: cq.Vector) -> tuple[float, float]:
    """Exact 2D circle center passing through three non-collinear points."""
    ax, ay = p0.x, p0.y
    bx, by = pm.x, pm.y
    cx, cy = p1.x, p1.y
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    assert abs(d) > 1e-12, "Collinear points passed to _circumcenter_xy"
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return ux, uy


def _arc_bulge(p0: cq.Vector, p1: cq.Vector, pm: cq.Vector) -> float:
    cx, cy = _circumcenter_xy(p0, pm, p1)
    a0 = math.atan2(p0.y - cy, p0.x - cx)
    a1 = math.atan2(p1.y - cy, p1.x - cx)
    am = math.atan2(pm.y - cy, pm.x - cx)
    two_pi = 2.0 * math.pi
    ccw_01 = (a1 - a0) % two_pi
    ccw_0m = (am - a0) % two_pi
    if 1e-12 < ccw_0m < ccw_01 - 1e-12:
        signed_angle = ccw_01
    else:
        signed_angle = -(two_pi - ccw_01)
    return math.tan(signed_angle / 4.0)


def _wire_to_lwpolyline_points(wire: cq.Wire) -> list[tuple[float, float, float, float, float]]:
    """Convert a planar XY closed CadQuery Wire into exact ezdxf LWPOLYLINE xyseb tuples.

    Chains edges strictly by geometric endpoint continuity (never relying on wrapper
    orientation flags) and asserts continuity < 1e-4 mm between every consecutive edge.
    """
    ordered = _ordered_wire_edges(wire)
    if len(ordered) == 1 and ordered[0].geomType() == "CIRCLE":
        e = ordered[0]
        c = e.Center()
        r = e.radius()
        # Split full circle into two 180-deg arcs with exact bulge = +1.0
        return [
            (c.x + r, c.y, 0.0, 0.0, 1.0),
            (c.x - r, c.y, 0.0, 0.0, 1.0),
        ]

    # Determine starting direction by matching ordered[0] to ordered[1]
    def _dist_xy(a: cq.Vector, b: cq.Vector) -> float:
        return math.hypot(a.x - b.x, a.y - b.y)

    e0_s, e0_e = ordered[0].startPoint(), ordered[0].endPoint()
    e1_s, e1_e = ordered[1].startPoint(), ordered[1].endPoint()
    if min(_dist_xy(e0_e, e1_s), _dist_xy(e0_e, e1_e)) <= min(_dist_xy(e0_s, e1_s), _dist_xy(e0_s, e1_e)):
        cur_end = e0_s  # so edge 0 starts at e0_s and ends at e0_e
    else:
        cur_end = e0_e  # so edge 0 starts at e0_e and ends at e0_s

    pts: list[tuple[float, float, float, float, float]] = []
    for e in ordered:
        s, end = e.startPoint(), e.endPoint()
        if _dist_xy(s, cur_end) <= _dist_xy(end, cur_end):
            p_start, p_end = s, end
        else:
            p_start, p_end = end, s
        gap = _dist_xy(p_start, cur_end)
        assert gap < 1e-4, f"Wire discontinuity detected: {gap:.6f} mm"

        gt = e.geomType()
        if gt == "LINE":
            bulge = 0.0
        elif gt == "CIRCLE":
            p_mid = e.positionAt(0.5)
            bulge = _arc_bulge(p_start, p_end, p_mid)
        else:
            raise ValueError(f"Unsupported edge geomType in DXF export: {gt}")
        pts.append((p_start.x, p_start.y, 0.0, 0.0, bulge))
        cur_end = p_end

    # Verify loop closes seamlessly
    close_gap = math.hypot(cur_end.x - pts[0][0], cur_end.y - pts[0][1])
    assert close_gap < 1e-4, f"Wire failed to close: gap={close_gap:.6f} mm"
    return pts


def export_top_face_dxf(top_face: cq.Face, dxf_path: Path) -> int:
    """Export exact outer + inner loops of top face to DXF layer CUT as closed LWPOLYLINEs."""
    doc = ezdxf.new(dxfversion="R2010")
    doc.header["$INSUNITS"] = 4  # millimeters
    msp = doc.modelspace()
    doc.layers.add("CUT", color=7)

    wires = [top_face.outerWire()] + list(top_face.innerWires())
    for w in wires:
        pts = _wire_to_lwpolyline_points(w)
        poly = msp.add_lwpolyline(pts, format="xyseb", close=True, dxfattribs={"layer": "CUT"})
        assert poly.is_closed, "Generated LWPOLYLINE is not closed!"

    dxf_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(dxf_path))
    return len(wires)


# ==============================================================================
# VERIFICATION
# ==============================================================================
def get_top_face(solid: cq.Solid) -> cq.Face:
    faces = [
        f for f in solid.Faces()
        if f.geomType() == "PLANE" and abs(f.normalAt().z - 1.0) < 1e-4 and abs(f.Center().z - Z_PLATE_TOP) < 1e-4
    ]
    faces.sort(key=lambda f: f.Area(), reverse=True)
    assert faces, "No top planar face found at Z = 0.000!"
    return faces[0]


def verify_geometry(
    solid: cq.Solid,
    top_face: cq.Face,
    groups: list[tuple[str, list[Rect]]],
    switch_centers: list[tuple[str, float, float]],
) -> dict[str, object]:
    # 1. Solid validity
    assert solid.isValid(), "Plate solid is NOT valid!"
    solids = solid.Solids()
    assert len(solids) == 1, f"Expected 1 solid, got {len(solids)}"

    bb = solid.BoundingBox()
    assert abs(bb.zmin - Z_PLATE_BOT) < 1e-4, f"Z min mismatch: {bb.zmin}"
    assert abs(bb.zmax - Z_PLATE_TOP) < 1e-4, f"Z max mismatch: {bb.zmax}"
    assert abs(bb.xmin - PLATE_X_MIN) < 1e-4, f"X min mismatch: {bb.xmin}"
    assert abs(bb.xmax - PLATE_X_MAX) < 1e-4, f"X max mismatch: {bb.xmax}"
    expected_ymin = min(ty for _, _, ty, s in PLATE_TABS if s == "FRONT") - TAB_TIP_PAST_HOLE
    expected_ymax = max(ty for _, _, ty, s in PLATE_TABS if s == "REAR") + TAB_TIP_PAST_HOLE
    assert abs(bb.ymin - expected_ymin) < 1e-4, f"Y min mismatch: {bb.ymin} vs {expected_ymin}"
    assert abs(bb.ymax - expected_ymax) < 1e-4, f"Y max mismatch: {bb.ymax} vs {expected_ymax}"

    # 2. Inner loop count = cutout groups + 5 mounting holes
    inner_wires = list(top_face.innerWires())
    expected_inner = len(groups) + len(PLATE_TABS)
    assert len(inner_wires) == expected_inner, (
        f"Expected {expected_inner} inner loops ({len(groups)} cutouts + {len(PLATE_TABS)} tab holes), "
        f"got {len(inner_wires)}"
    )

    # 3. Verify WKL blockers are solid plate (no switch cutout at ±5.5u, -2u)
    for side, bx in [("L", -5.5 * KEY_UNIT), ("R", +5.5 * KEY_UNIT)]:
        p = cq.Vector(bx, -2.0 * KEY_UNIT, (Z_PLATE_BOT + Z_PLATE_TOP) / 2.0)
        assert solid.isInside(p), f"WKL blocker zone {side} at ({bx:.3f}, {-2.0*KEY_UNIT:.3f}) is NOT solid!"

    # 4. Pairwise minimum bridge width between ALL inner cutout wires & outer wire
    #    (using exact OCCT distance between 2D top-face wires)
    min_inner_gap = float("inf")
    min_inner_pair = (-1, -1)
    for i in range(len(inner_wires)):
        bi = inner_wires[i].BoundingBox()
        for j in range(i + 1, len(inner_wires)):
            bj = inner_wires[j].BoundingBox()
            # Fast AABB lower-bound skip
            dx = max(0.0, bi.xmin - bj.xmax, bj.xmin - bi.xmax)
            dy = max(0.0, bi.ymin - bj.ymax, bj.ymin - bi.ymax)
            if math.hypot(dx, dy) >= min_inner_gap:
                continue
            d = inner_wires[i].distance(inner_wires[j])
            if d < min_inner_gap:
                min_inner_gap = d
                min_inner_pair = (i, j)

    assert min_inner_gap >= MIN_BRIDGE_MM, (
        f"Bridge between inner loops {min_inner_pair} is too thin: {min_inner_gap:.4f} mm < {MIN_BRIDGE_MM:.2f} mm!"
    )

    # 5. Minimum distance from every inner wire to outer perimeter
    outer_w = top_face.outerWire()
    min_outer_gap = min(w.distance(outer_w) for w in inner_wires)
    assert min_outer_gap >= MIN_BRIDGE_MM, (
        f"Cutout-to-outer edge margin too thin: {min_outer_gap:.4f} mm < {MIN_BRIDGE_MM:.2f} mm!"
    )

    # 6. Verify all 5 mounting tab holes exist at exact centers and diameters, and check min clearance to cutouts
    hole_wires = []
    cutout_wires = []
    for w in inner_wires:
        edges = list(w.Edges())
        if len(edges) == 1 and edges[0].geomType() == "CIRCLE":
            hole_wires.append(w)
        else:
            cutout_wires.append(w)

    assert len(hole_wires) == len(PLATE_TABS), f"Expected {len(PLATE_TABS)} circular tab holes, got {len(hole_wires)}"
    tab_clearances: list[tuple[str, float, float]] = []
    for tid, tx, ty, _side in PLATE_TABS:
        matches = [
            w for w in hole_wires
            if math.hypot(w.Edges()[0].Center().x - tx, w.Edges()[0].Center().y - ty) < 1e-4
        ]
        assert len(matches) == 1, f"Tab hole {tid} missing at ({tx:.3f}, {ty:.3f})!"
        hw = matches[0]
        dia = 2.0 * hw.Edges()[0].radius()
        assert abs(dia - PLATE_TAB_HOLE_DIA) < 1e-4, f"Tab hole {tid} dia={dia:.4f}, expected {PLATE_TAB_HOLE_DIA}"
        d_cut = min(hw.distance(cw) for cw in cutout_wires)
        d_edge = hw.distance(outer_w)
        assert d_cut >= 3.0, f"Tab hole {tid} too close to cutout: {d_cut:.3f} mm"
        assert d_edge >= 1.5, f"Tab hole {tid} too close to tab edge: {d_edge:.3f} mm"
        tab_clearances.append((tid, d_cut, d_edge))

    # 7. Check every logical switch center lies strictly inside a cutout (not inside solid plate)
    for label, sx, sy in switch_centers:
        p = cq.Vector(sx, sy, (Z_PLATE_BOT + Z_PLATE_TOP) / 2.0)
        assert not solid.isInside(p), f"Switch center {label} ({sx:.3f}, {sy:.3f}) is NOT open!"

    return {
        "bbox": (bb.xmin, bb.xmax, bb.ymin, bb.ymax, bb.zmin, bb.zmax),
        "volume_mm3": solid.Volume(),
        "top_area_mm2": top_face.Area(),
        "outer_loops": 1,
        "inner_loops": len(inner_wires),
        "cutout_loops": len(cutout_wires),
        "tab_hole_loops": len(hole_wires),
        "total_loops": 1 + len(inner_wires),
        "min_inner_bridge_mm": min_inner_gap,
        "min_outer_margin_mm": min_outer_gap,
        "tab_clearances": tab_clearances,
    }


def verify_exports(expected_loops: int, expected_volume: float) -> dict[str, object]:
    # Verify STEP round-trip
    re_step = cq.importers.importStep(str(OUT_STEP))
    re_val = re_step.val()
    assert re_val.isValid(), "Re-imported STEP is NOT valid!"
    re_solids = re_val.Solids()
    assert len(re_solids) == 1, f"Re-imported STEP has {len(re_solids)} solids!"
    assert abs(re_val.Volume() - expected_volume) < 0.05, "Re-imported STEP volume mismatch!"

    # Verify DXF
    doc = ezdxf.readfile(str(OUT_DXF))
    insunits = doc.header.get("$INSUNITS")
    assert insunits == 4, f"Expected DXF $INSUNITS=4 (mm), got {insunits}"
    msp = doc.modelspace()
    cut_entities = [e for e in msp if e.dxf.layer == "CUT"]
    assert len(cut_entities) == expected_loops, (
        f"DXF CUT entity count {len(cut_entities)} != expected loops {expected_loops}"
    )
    for e in cut_entities:
        assert e.dxftype() == "LWPOLYLINE", f"Expected LWPOLYLINE on CUT, got {e.dxftype()}"
        assert e.is_closed, "Found open LWPOLYLINE on CUT layer!"
        for _x, _y, _sw, _ew, bulge in e.get_points("xyseb"):
            assert abs(bulge) <= 1.0 + 1e-6, f"Inverted/oversized arc bulge detected: {bulge:.4f}"
    other_entities = [e for e in msp if e.dxf.layer != "CUT"]
    assert not other_entities, f"Unexpected non-CUT entities in DXF: {len(other_entities)}"

    return {
        "step_bytes": OUT_STEP.stat().st_size,
        "stl_bytes": OUT_STL.stat().st_size,
        "dxf_bytes": OUT_DXF.stat().st_size,
        "step_valid": re_val.isValid(),
        "step_solids": len(re_solids),
        "step_volume_mm3": re_val.Volume(),
        "dxf_version": doc.dxfversion,
        "dxf_insunits": insunits,
        "dxf_cut_count": len(cut_entities),
        "dxf_all_closed": all(e.is_closed for e in cut_entities),
    }


def main() -> None:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    plate_wp, groups, switch_centers = build_plate()
    solid = plate_wp.val()
    top_face = get_top_face(solid)

    stats = verify_geometry(solid, top_face, groups, switch_centers)

    # Export STEP, STL, DXF
    cq.exporters.export(plate_wp, str(OUT_STEP))
    cq.exporters.export(plate_wp, str(OUT_STL), tolerance=0.02, angularTolerance=0.1)
    dxf_loops = export_top_face_dxf(top_face, OUT_DXF)
    assert dxf_loops == stats["total_loops"]

    exp_stats = verify_exports(stats["total_loops"], stats["volume_mm3"])

    xmin, xmax, ymin, ymax, zmin, zmax = stats["bbox"]
    print("=== MISCELLANEOUS60 PLATE (MX WKL 1.5mm) GENERATED & VERIFIED ===")
    print(f"Solid validity   : isValid={exp_stats['step_valid']}, len(solids)={exp_stats['step_solids']}")
    print(f"Bounding box (mm): X=[{xmin:.3f}, {xmax:.3f}] (W={xmax-xmin:.3f}), "
          f"Y=[{ymin:.3f}, {ymax:.3f}] (H={ymax-ymin:.3f}), "
          f"Z=[{zmin:.3f}, {zmax:.3f}] (T={zmax-zmin:.3f})")
    print(f"Volume / Top Area: {stats['volume_mm3']:.2f} mm^3 / {stats['top_area_mm2']:.2f} mm^2")
    print(f"Loops            : {stats['total_loops']} total (1 outer + {stats['cutout_loops']} cutouts + {stats['tab_hole_loops']} tab holes)")
    print(f"Min bridge width : {stats['min_inner_bridge_mm']:.3f} mm (inner-to-inner, spec >= {MIN_BRIDGE_MM:.2f})")
    print(f"Min outer margin : {stats['min_outer_margin_mm']:.3f} mm (cutout-to-perimeter, spec >= {MIN_BRIDGE_MM:.2f})")
    print("Tab hole clearances (hole edge -> nearest cutout / nearest tab outer edge):")
    for tid, d_cut, d_edge in stats["tab_clearances"]:
        print(f"  {tid}: cutout={d_cut:.3f} mm, tab_edge={d_edge:.3f} mm")
    print(f"DXF verify       : {exp_stats['dxf_version']}, $INSUNITS={exp_stats['dxf_insunits']}, "
          f"CUT closed LWPOLYLINEs={exp_stats['dxf_cut_count']}/{stats['total_loops']}, "
          f"all_closed={exp_stats['dxf_all_closed']}")
    print(f"Exports          : STEP={exp_stats['step_bytes']} B | STL={exp_stats['stl_bytes']} B | DXF={exp_stats['dxf_bytes']} B")


if __name__ == "__main__":
    main()
