"""Generate JLC3DP heat-set insert callout drawing (PNG + A3 PDF) and
Blender 5.3 Cycles MJF PA12 Nylon + Brass Heat-Set Inserts studio render.

Outputs:
  - renders/07_jlc_3dp_inserts_map.png             (2200 x 1300 px)
  - docs/drawings/misc60_jlc_3dp_insert_callout.pdf (A3 landscape, vector PDF)
  - renders/08_jlc_3dp_pa12_iso.png                (1600 x 1000 px)

Usage:
  uv run --python 3.12 --with cadquery --with matplotlib --with numpy python scripts/render_3dp_views.py

Optional env var:
  MISC60_3DP_TASK=map     -> only PNG + A3 PDF callout map
  MISC60_3DP_TASK=render  -> only Blender 5.3 studio render
  MISC60_3DP_TASK=all     -> both (default)
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

BLENDER_EXE = Path(r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
EXPORT_DIR = REPO_ROOT / "export"
EXPORT_3DP_DIR = EXPORT_DIR / "3dp_jlc"
RENDERS_DIR = REPO_ROOT / "renders"
DRAWINGS_DIR = REPO_ROOT / "docs" / "drawings"
MESHES_DIR = RENDERS_DIR / "_meshes_3dp"

OUT_MAP_PNG = RENDERS_DIR / "07_jlc_3dp_inserts_map.png"
OUT_MAP_PDF = DRAWINGS_DIR / "misc60_jlc_3dp_insert_callout.pdf"
OUT_ISO_PNG = RENDERS_DIR / "08_jlc_3dp_pa12_iso.png"

try:
    import bpy  # type: ignore
    from mathutils import Matrix, Vector  # type: ignore

    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False


# ==============================================================================
# PART 1: EXACT STEP CALLOUT MAP (2200x1300 PNG + A3 LANDSCAPE VECTOR PDF)
# ==============================================================================
def _slice_plane_to_paths(
    shape,
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
    x_dir: tuple[float, float, float],
    y_dir: tuple[float, float, float],
    extent: float = 400.0,
    deflection: float = 0.02,
):
    """Slice a CadQuery Shape with an arbitrary plane and return Matplotlib compound Paths
    projected onto (x_dir, y_dir) coordinates centered at `origin`.
    """
    from matplotlib.path import Path as MplPath
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
    from OCP.GCPnts import GCPnts_UniformDeflection
    from OCP.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt
    from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    ox, oy, oz = origin
    xd = x_dir
    yd = y_dir

    def proj(pnt) -> tuple[float, float]:
        dx = pnt.X() - ox
        dy = pnt.Y() - oy
        dz = pnt.Z() - oz
        return (
            dx * xd[0] + dy * xd[1] + dz * xd[2],
            dx * yd[0] + dy * yd[1] + dz * yd[2],
        )

    def sample_wire(wire) -> list[tuple[float, float]]:
        pts: list[tuple[float, float]] = []
        wexp = BRepTools_WireExplorer(wire)
        while wexp.More():
            edge = wexp.Current()
            adaptor = BRepAdaptor_Curve(edge)
            discr = GCPnts_UniformDeflection(adaptor, deflection)
            orient = int(edge.Orientation())
            if discr.IsDone() and discr.NbPoints() >= 2:
                idxs = list(range(1, discr.NbPoints() + 1))
                if orient == 1:
                    idxs.reverse()
                for i in idxs:
                    pt2 = proj(discr.Value(i))
                    if not pts or math.hypot(pt2[0] - pts[-1][0], pt2[1] - pts[-1][1]) > 1e-4:
                        pts.append(pt2)
            else:
                p0 = proj(adaptor.Value(adaptor.FirstParameter()))
                p1 = proj(adaptor.Value(adaptor.LastParameter()))
                pair = [p1, p0] if orient == 1 else [p0, p1]
                for pt2 in pair:
                    if not pts or math.hypot(pt2[0] - pts[-1][0], pt2[1] - pts[-1][1]) > 1e-4:
                        pts.append(pt2)
            wexp.Next()
        if len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) > 1e-3:
            pts.append(pts[0])
        return pts

    def signed_area(pts: list[tuple[float, float]]) -> float:
        a = 0.0
        for i in range(len(pts) - 1):
            a += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
        return 0.5 * a

    ax3 = gp_Ax3(gp_Pnt(*origin), gp_Dir(*normal), gp_Dir(*x_dir))
    pln = gp_Pln(ax3)
    plane_face = BRepBuilderAPI_MakeFace(pln, -extent, extent, -extent, extent).Face()
    common = BRepAlgoAPI_Common(shape.wrapped, plane_face)
    common.Build()
    if not common.IsDone():
        return []

    paths = []
    fexp = TopExp_Explorer(common.Shape(), TopAbs_FACE)
    while fexp.More():
        face = TopoDS.Face_s(fexp.Current())
        outer_wire = BRepTools.OuterWire_s(face)
        outer_pts = sample_wire(outer_wire)
        if len(outer_pts) >= 4:
            if signed_area(outer_pts) < 0:
                outer_pts.reverse()
            verts = list(outer_pts)
            codes = [MplPath.MOVETO] + [MplPath.LINETO] * (len(outer_pts) - 2) + [MplPath.CLOSEPOLY]

            wexp = TopExp_Explorer(face, TopAbs_WIRE)
            while wexp.More():
                w = TopoDS.Wire_s(wexp.Current())
                if not w.IsSame(outer_wire):
                    hpts = sample_wire(w)
                    if len(hpts) >= 4:
                        if signed_area(hpts) > 0:
                            hpts.reverse()
                        verts.extend(hpts)
                        codes.append(MplPath.MOVETO)
                        codes.extend([MplPath.LINETO] * (len(hpts) - 2))
                        codes.append(MplPath.CLOSEPOLY)
                wexp.Next()
            paths.append(MplPath(verts, codes))
        fexp.Next()
    return paths


def _add_paths(
    ax,
    paths,
    facecolor: str = "none",
    edgecolor: str = "#1E293B",
    lw: float = 0.8,
    alpha: float = 1.0,
    hatch: str | None = None,
    linestyle: str = "-",
    zorder: int = 2,
) -> None:
    from matplotlib.patches import PathPatch

    for mp in paths:
        patch = PathPatch(
            mp,
            facecolor=facecolor,
            edgecolor=edgecolor,
            linewidth=lw,
            alpha=alpha,
            hatch=hatch,
            linestyle=linestyle,
            zorder=zorder,
            joinstyle="round",
        )
        ax.add_patch(patch)


def _draw_dim_arrow(
    ax,
    p0: tuple[float, float],
    p1: tuple[float, float],
    label: str,
    text_offset: tuple[float, float] = (0.0, 0.0),
    color: str = "#334155",
    fontsize: float = 6.8,
    rotation: float = 0.0,
    lw: float = 0.75,
    zorder: int = 12,
    bbox_bg: str = "#FFFFFF",
) -> None:
    ax.annotate(
        "",
        xy=p1,
        xytext=p0,
        arrowprops=dict(arrowstyle="<->", color=color, lw=lw, shrinkA=0, shrinkB=0, mutation_scale=7.5),
        zorder=zorder,
    )
    mx = 0.5 * (p0[0] + p1[0]) + text_offset[0]
    my = 0.5 * (p0[1] + p1[1]) + text_offset[1]
    ax.text(
        mx,
        my,
        label,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        rotation=rotation,
        zorder=zorder + 1,
        bbox=dict(boxstyle="round,pad=0.14", fc=bbox_bg, ec="none", alpha=0.92),
    )


def _compute_insert_table_rows(p3) -> list[dict[str, str]]:
    """Compute exact 17-insert coordinates, start faces, and minimum wall thicknesses."""
    r_m3 = p3.JLC_INSERT_M3_HOLE_DIA / 2.0
    r_m2 = p3.INSERT_M2_HOLE_DIA / 2.0
    rows: list[dict[str, str]] = []

    # C1-C8: Top Case fasteners
    for i, (sid, sx, sy) in enumerate(p3.M3_SCREWS_3DP, start=1):
        d_x = p3.CASE_X_MAX - abs(sx) - r_m3
        d_yf = (sy - p3.CASE_Y_MIN) - r_m3
        d_yr = (p3.CASE_Y_MAX - sy) - r_m3
        if abs(sx) <= p3.CAVITY_X_MAX:
            d_cav = (p3.CAVITY_Y_MIN - sy - r_m3) if sy < p3.CAVITY_Y_MIN else (sy - p3.CAVITY_Y_MAX - r_m3)
        else:
            ccx = p3.CAVITY_X_MAX - p3.TOP_CAVITY_R
            ccy = (p3.CAVITY_Y_MIN + p3.TOP_CAVITY_R) if sy < 0 else (p3.CAVITY_Y_MAX - p3.TOP_CAVITY_R)
            d_cav = math.hypot(abs(sx) - ccx, sy - ccy) - p3.TOP_CAVITY_R - r_m3
        walls = [d_x, d_yf, d_yr, d_cav]
        if sid in ("FL", "FR"):
            cx, cy = p3.CASE_X_MAX - p3.OUTER_R_FRONT, p3.CASE_Y_MIN + p3.OUTER_R_FRONT
            walls.append(p3.OUTER_R_FRONT - math.hypot(abs(sx) - cx, sy - cy) - r_m3)
        min_w = min(walls)
        note = " ★" if sid in ("FM1", "FM2") else ""
        rows.append(
            {
                "group": "case",
                "id": f"C{i}",
                "role": f"Case {sid}{note}",
                "sku": "M3×4×3",
                "hole": "Ø3.60 × 5.00",
                "start": "Z = -3.00",
                "wall": f"{min_w:.2f} mm",
                "coord": f"X={sx:+7.3f}, Y={sy:+7.3f}",
                "sx": sx,
                "sy": sy,
                "sid": sid,
            }
        )

    # T1-T5: Top Case plate tabs
    bevel_inset = (p3.Z_PLATE_TOP + p3.JLC_INSERT_M3_HOLE_DEPTH) - (p3.Z_TOP - p3.TOP_CHAMFER_FLR)
    for i, (tid, tx, ty, side) in enumerate(p3.PLATE_TABS_3DP, start=1):
        if side == "REAR":
            d_rad = (ty - p3.KEYWELL_Y_MAX) - r_m3
            note = " ★"
        else:
            d_rad = ((ty - p3.CASE_Y_MIN) - r_m3 - bevel_inset) / math.sqrt(2.0)
            note = ""
        rows.append(
            {
                "group": "tab",
                "id": f"T{i}",
                "role": f"Tab {tid}{note}",
                "sku": "M3×4×3",
                "hole": "Ø3.60 × 5.00",
                "start": "Z =  0.00",
                "wall": f"{d_rad:.2f} / 2.70*",
                "coord": f"X={tx:+7.3f}, Y={ty:+7.3f}",
                "tx": tx,
                "ty": ty,
                "tid": tid,
                "side": side,
            }
        )

    # U1-U4: Bottom Case UDB C3
    rem_floor = p3.UDB_W_STRIP_TOP_3DP - p3.INSERT_M2_HOLE_DEPTH
    for i, (hu, hv) in enumerate(p3.UDB_M2_HOLES_UV, start=1):
        d_trench = abs(hu) - p3.UDB_TRENCH_HALF_W_3DP - r_m2
        rows.append(
            {
                "group": "udb",
                "id": f"U{i}",
                "role": f"UDB C3 #{i}",
                "sku": "M2×3.2×3.0",
                "hole": "Ø3.00 × 3.80",
                "start": "w = +5.50",
                "wall": f"{d_trench:.2f} / {rem_floor:.2f}†",
                "coord": f"U={hu:+5.2f}, V={hv:+6.2f}",
                "hu": hu,
                "hv": hv,
            }
        )
    return rows


def _extract_callout_geometry(p3):
    """Extract all exact planar cross-sections directly from the exported STEP files."""
    import cadquery as cq

    top = cq.importers.importStep(str(EXPORT_3DP_DIR / "misc60_top_wkl_3dp.step")).val()
    bot = cq.importers.importStep(str(EXPORT_3DP_DIR / "misc60_bottom_3dp.step")).val()

    # Panel A: Top Case Underside looking +Z!
    # True technician upside-down view: x_dir = (-1, 0, 0) so +X is LEFT, -X is RIGHT; y_dir = (0, +1, 0) so +Y (rear) is UP!
    neg_x = (-1.0, 0.0, 0.0)
    pos_y = (0.0, 1.0, 0.0)
    pos_z = (0.0, 0.0, 1.0)
    neg_z = (0.0, 0.0, -1.0)

    top_seam_paths = _slice_plane_to_paths(top, (0.0, 0.0, p3.Z_SEAM + 0.05), neg_z, neg_x, pos_y, extent=200.0)
    top_outer_paths = _slice_plane_to_paths(top, (0.0, 0.0, p3.Z_SEAM + 0.80), neg_z, neg_x, pos_y, extent=200.0)
    top_plate_paths = _slice_plane_to_paths(top, (0.0, 0.0, p3.Z_PLATE_TOP + 0.45), neg_z, neg_x, pos_y, extent=200.0)
    top_slot_paths = _slice_plane_to_paths(top, (0.0, 0.0, p3.Z_SEAM + 0.90), neg_z, neg_x, pos_y, extent=200.0)
    top_kw_paths = _slice_plane_to_paths(top, (0.0, 0.0, p3.Z_TOP - 1.00), neg_z, neg_x, pos_y, extent=200.0)

    # Panel A micro-sections:
    # 1) Case M3x4x3 (C2 / FM1) at X = -55.0, Y-Z plane (Y horizontal, Z vertical)
    sec_case_yz = _slice_plane_to_paths(top, (-55.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), pos_z, extent=100.0)
    # 2) Tab M3x4x3 (T1 / RL) at X = -104.775, Y-Z plane (Y horizontal, Z vertical)
    sec_tab_yz = _slice_plane_to_paths(top, (-p3.BLOCKER_X_CENTER, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), pos_z, extent=100.0)

    # Panel B: Bottom Case UDB C3 Pocket in tilted (u, v, w) coordinates
    u_dir = (1.0, 0.0, 0.0)
    v_dir = (0.0, p3.COS_A, -p3.SIN_A)
    w_dir = (0.0, p3.SIN_A, p3.COS_A)

    def uvw_pt(u: float, v: float, w: float) -> tuple[float, float, float]:
        return p3.uvw_to_xyz(u, v, w)

    # Slice at w = 5.25 (inside 0.50 mm raised strips, shows trench open & strips solid!)
    bot_udb_strip = _slice_plane_to_paths(bot, uvw_pt(0.0, 0.0, 5.25), w_dir, u_dir, v_dir, extent=120.0)
    # Slice at w = 5.80 (just above strips, shows full pocket perimeter)
    bot_udb_pocket = _slice_plane_to_paths(bot, uvw_pt(0.0, 0.0, 5.80), w_dir, u_dir, v_dir, extent=120.0)
    # Slice at w = 3.50 (shows the 4x M2 hole rings inside solid floor)
    bot_udb_holes = _slice_plane_to_paths(bot, uvw_pt(0.0, 0.0, 3.50), w_dir, u_dir, v_dir, extent=120.0)

    # Panel B mini-view 1: USB-C rear wall (u-w plane at v = -3.75, middle of 1.5 mm rear wall)
    bot_usb_wall = _slice_plane_to_paths(bot, uvw_pt(0.0, p3.UDB_V_BAY_BACK - 0.75, 0.0), v_dir, u_dir, w_dir, extent=60.0)
    # Panel B mini-view 2: Cross-section through U1/U2 at v = -19.00 (u-w plane)
    bot_udb_sec_uw = _slice_plane_to_paths(bot, uvw_pt(0.0, p3.UDB_V_PCB_CENTER - p3.UDB_M2_PITCH_Y / 2.0, 0.0), v_dir, u_dir, w_dir, extent=60.0)

    return {
        "top_seam_paths": top_seam_paths,
        "top_outer_paths": top_outer_paths,
        "top_plate_paths": top_plate_paths,
        "top_slot_paths": top_slot_paths,
        "top_kw_paths": top_kw_paths,
        "sec_case_yz": sec_case_yz,
        "sec_tab_yz": sec_tab_yz,
        "bot_udb_strip": bot_udb_strip,
        "bot_udb_pocket": bot_udb_pocket,
        "bot_udb_holes": bot_udb_holes,
        "bot_usb_wall": bot_usb_wall,
        "bot_udb_sec_uw": bot_udb_sec_uw,
    }


def _render_callout_figure(
    geom: dict,
    rows: list[dict[str, str]],
    p3,
    figsize: tuple[float, float],
    out_path: Path,
    dpi: float | None = None,
) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, FancyBboxPatch, Patch, Rectangle

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.9,
        }
    )

    is_pdf = out_path.suffix.lower() == ".pdf"
    scale_f = 1.0 if not is_pdf else 1.03

    # Blueprint color palette (crisp white aesthetic ready for JLC3DP CS)
    COL_BG = "#FFFFFF"
    COL_INK = "#0F172A"
    COL_SUB = "#475569"
    COL_CASE_RIM = "#E8EEF5"
    COL_SLOT = "#CBD5E1"
    COL_TAB_POCKET = "#DCE6F2"
    COL_M3_FILL = "#F59E0B"       # Bright amber/gold (C1-C8)
    COL_M3_LEAD = "#FEF3C7"       # Soft gold lead-in ring
    COL_M3_EDGE = "#92400E"       # Deep amber edge
    COL_M3_TAB_FILL = "#EA580C"   # Deep amber-orange (T1-T5, Z_start=0.0 distinction!)
    COL_M3_TAB_EDGE = "#7C2D12"
    COL_M2_FILL = "#2563EB"       # Steel blue (U1-U4)
    COL_M2_EDGE = "#1E3A8A"
    COL_STRIP = "#E2E8F0"
    COL_TRENCH = "#F8FAFC"
    COL_WALL = "#CBD5E1"

    fig = plt.figure(figsize=figsize, facecolor=COL_BG)

    # Outer engineering border frame
    border = Rectangle(
        (0.010, 0.014),
        0.980,
        0.972,
        transform=fig.transFigure,
        fill=False,
        edgecolor="#94A3B8",
        linewidth=1.0,
        zorder=0,
    )
    fig.add_artist(border)

    # Title bar background strip
    title_strip = Rectangle(
        (0.010, 0.916),
        0.980,
        0.070,
        transform=fig.transFigure,
        facecolor="#F8FAFC",
        edgecolor="#94A3B8",
        linewidth=0.9,
        zorder=1,
    )
    fig.add_artist(title_strip)

    # Main title & technical metadata block
    fig.text(
        0.022,
        0.957,
        "MISCELLANEOUS60  —  JLC3DP HEAT-SET INSERT CALLOUT MAP",
        fontsize=15.0 * scale_f,
        fontweight="bold",
        color=COL_INK,
        va="center",
    )
    fig.text(
        0.022,
        0.931,
        "Exact B-Rep STEP Projection  |  Material: MJF PA12 Nylon (±0.20 mm)  |  Units: mm  |  Total: 17 Brass Heat-Set Inserts  (13× M3×4×3  +  4× M2×3.2×3.0)",
        fontsize=8.2 * scale_f,
        color=COL_SUB,
        va="center",
    )

    # Right header spec badge
    badge_box = FancyBboxPatch(
        (0.768, 0.925),
        0.210,
        0.052,
        boxstyle="round,pad=0.002,rounding_size=0.004",
        transform=fig.transFigure,
        facecolor="#0F172A",
        edgecolor="#0F172A",
        zorder=2,
    )
    fig.add_artist(badge_box)
    fig.text(0.873, 0.959, "REV 1.0  •  JLC3DP ORDER ATTACHMENT", fontsize=7.6 * scale_f, fontweight="bold", color="#FBBF24", ha="center", va="center")
    fig.text(0.873, 0.937, "SCALE: AS NOTED  •  SHEET 1 / 1  •  A3 LANDSCAPE", fontsize=6.4 * scale_f, color="#E2E8F0", ha="center", va="center")

    # Footer
    fig.text(
        0.022,
        0.026,
        "Source CAD: export/3dp_jlc/misc60_top_wkl_3dp.step, misc60_bottom_3dp.step, cad/params_3dp.py   |   ★ Shifted vs CNC baseline for ≥ 3.00 mm radial insert wall",
        fontsize=6.8 * scale_f,
        color="#64748B",
        va="center",
    )
    fig.text(
        0.978,
        0.026,
        "Miscellaneous60 JLC3DP Production Spec",
        fontsize=6.8 * scale_f,
        fontweight="bold",
        color="#64748B",
        ha="right",
        va="center",
    )

    # ------------------------------------------------------------------
    # PANEL POSITIONS (explicit normalized axes boxes for zero overlap)
    # ------------------------------------------------------------------
    # Panel A (Left): Main underside plan + two zoomed Y-Z micro-sections underneath
    ax_a_bg = FancyBboxPatch(
        (0.020, 0.048), 0.542, 0.850,
        boxstyle="round,pad=0.002,rounding_size=0.005",
        transform=fig.transFigure, facecolor="#FFFFFF", edgecolor="#CBD5E1", linewidth=0.9, zorder=-1
    )
    fig.add_artist(ax_a_bg)

    fig.text(0.032, 0.877, "A.  TOP CASE UNDERSIDE  (Z = -3.00 mm View, Looking +Z)", fontsize=10.6 * scale_f, fontweight="bold", color=COL_INK, va="center")
    fig.text(0.032, 0.855, "Flipped upside-down technician orientation (+Y Rear ↑, +X Right-side ←, -X Left-side →)  •  13× Unified M3×4×3 SKU (0.30×45° lead-in)", fontsize=7.1 * scale_f, color=COL_SUB, va="center")

    # Main underside plan axes
    ax_a = fig.add_axes([0.030, 0.345, 0.522, 0.495])
    ax_a.set_facecolor("#FFFFFF")
    ax_a.set_aspect("equal")

    # Draw solid top-case rim at Z = -3.0 + slight inset bevel + tab pocket floors + slots + keywell
    _add_paths(ax_a, geom["top_outer_paths"], facecolor=COL_CASE_RIM, edgecolor="#64748B", lw=0.65, zorder=2)
    _add_paths(ax_a, geom["top_seam_paths"], facecolor="none", edgecolor="#0F172A", lw=1.15, zorder=3)
    # Show plate-tab pockets (solid rim material at Z=0.0 behind cavity)
    for _tid, tx, ty, side in p3.PLATE_TABS_3DP:
        px_disp = -tx  # x_dir = (-1, 0, 0)
        hw = 0.5 * p3.PLATE_TAB_W + p3.PLATE_TAB_POCKET_CLEARANCE_3DP
        ext = p3.PLATE_TAB_TIP_EXTENT_3DP + p3.PLATE_TAB_POCKET_CLEARANCE_3DP
        y0 = p3.CAVITY_Y_MAX if side == "REAR" else ty - ext
        y1 = ty + ext if side == "REAR" else p3.CAVITY_Y_MIN
        rect = FancyBboxPatch(
            (px_disp - hw, y0), 2 * hw, y1 - y0,
            boxstyle="round,pad=0,rounding_size=1.8",
            facecolor=COL_TAB_POCKET, edgecolor="#475569", linewidth=0.75, linestyle="-", zorder=4,
        )
        ax_a.add_patch(rect)

    # Alignment slots (6x widened 8.60 x 2.60 x 1.40 mm — DO NOT insert!)
    for _pid, px, py, orient in p3.ALIGNMENT_PINS:
        px_disp = -px
        w = p3.SLOT_LEN_3DP if orient == "X" else p3.SLOT_W_3DP
        h = p3.SLOT_W_3DP if orient == "X" else p3.SLOT_LEN_3DP
        r = p3.SLOT_R_3DP
        slot = FancyBboxPatch(
            (px_disp - w / 2, py - h / 2), w, h,
            boxstyle=f"round,pad=0,rounding_size={r}",
            facecolor=COL_SLOT, edgecolor="#475569", linewidth=0.7, hatch="///", zorder=4.5,
        )
        ax_a.add_patch(slot)

    # Keywell opening & WKL blockers (projected outline from Z=+6.7 inside cavity)
    _add_paths(ax_a, geom["top_kw_paths"], facecolor="none", edgecolor="#64748B", lw=0.75, linestyle="--", zorder=3.5)

    # Subtle centerline crosshairs
    ax_a.axhline(0.0, color="#94A3B8", lw=0.45, ls=":", zorder=1)
    ax_a.axvline(0.0, color="#94A3B8", lw=0.45, ls=":", zorder=1)

    # Draw subtle axis badge inside keywell center (tons of open white space!)
    ax_a.text(0.0, -4.5, "60% WKL KEYWELL OPENING\n286.75 × 96.25 mm  (Through-Cut)", ha="center", va="center", fontsize=6.7, color="#64748B", style="italic", zorder=5)
    # Datum compass cleanly placed between the two front WKL blockers (zero overlap with T2!)
    cy0 = -30.5
    ax_a.annotate("", xy=(0, cy0 + 11.0), xytext=(0, cy0), arrowprops=dict(arrowstyle="->", color="#475569", lw=0.9))
    ax_a.text(0, cy0 + 12.8, "+Y (REAR)", ha="center", va="bottom", fontsize=5.5, fontweight="bold", color="#475569")
    ax_a.annotate("", xy=(-22, cy0), xytext=(0, cy0), arrowprops=dict(arrowstyle="->", color="#475569", lw=0.9))
    ax_a.text(-24, cy0, "+X (RIGHT)", ha="right", va="center", fontsize=5.5, fontweight="bold", color="#475569")
    ax_a.annotate("", xy=(22, cy0), xytext=(0, cy0), arrowprops=dict(arrowstyle="->", color="#475569", lw=0.9))
    ax_a.text(24, cy0, "-X (LEFT)", ha="left", va="center", fontsize=5.5, fontweight="bold", color="#475569")

    # Highlight ALL 13x M3x4x3 insert holes in bright amber/gold with crisp numbered callouts
    # Case mounts C1-C8 (Z_start = -3.00)
    case_label_pos = {
        "C1": (+146.57, -75.0),   # FL (at +X_disp)
        "C2": (+55.00,  -75.0),   # FM1
        "C3": (-55.00,  -75.0),   # FM2
        "C4": (-146.57, -75.0),   # FR
        "C5": (+146.57, +88.0),   # RL
        "C6": (+55.00,  +88.0),   # RM1
        "C7": (-55.00,  +88.0),   # RM2
        "C8": (-146.57, +88.0),   # RR
    }
    for row in rows:
        if row["group"] != "case":
            continue
        xd, yd = -row["sx"], row["sy"]
        # Lead-in ring (Ø4.20 mm at mouth)
        ax_a.add_patch(Circle((xd, yd), 2.10, facecolor=COL_M3_LEAD, edgecolor=COL_M3_EDGE, lw=0.55, zorder=6))
        # Main Ø3.60 mm bore
        ax_a.add_patch(Circle((xd, yd), 1.80, facecolor=COL_M3_FILL, edgecolor=COL_M3_EDGE, lw=1.0, zorder=7))
        # Center cross
        ax_a.plot([xd - 2.9, xd + 2.9], [yd, yd], color=COL_M3_EDGE, lw=0.45, zorder=8)
        ax_a.plot([xd, xd], [yd - 2.9, yd + 2.9], color=COL_M3_EDGE, lw=0.45, zorder=8)

        lx, ly = case_label_pos[row["id"]]
        tag_sub = "Z=-3.0"
        ax_a.annotate(
            "",
            xy=(xd, yd + (2.3 if ly > yd else -2.3)),
            xytext=(lx, ly + (-7.0 if ly > yd else +7.0)),
            arrowprops=dict(arrowstyle="-", color=COL_M3_EDGE, lw=0.85, shrinkA=0, shrinkB=0),
            zorder=9,
        )
        badge = Circle((lx, ly), 6.9, facecolor=COL_M3_FILL, edgecolor=COL_M3_EDGE, lw=1.15, zorder=10)
        ax_a.add_patch(badge)
        ax_a.text(lx, ly + 0.1, row["id"], ha="center", va="center", fontsize=6.9, fontweight="bold", color="#FFFFFF", zorder=11)
        ax_a.text(
            lx,
            ly + (11.0 if ly > yd else -11.0),
            f"{row['sid']}  ({tag_sub})",
            ha="center",
            va="center",
            fontsize=5.2,
            fontweight="bold",
            color=COL_M3_EDGE,
            zorder=11,
        )

    # Plate tab mounts T1-T5 (Z_start = 0.00 — recessed 3.00 mm inside tab pockets!)
    tab_label_pos = {
        "T1": (+104.775, +31.0),   # RL (inside keywell open space — super clean!)
        "T2": (0.0,      +35.0),   # RC
        "T3": (-104.775, +31.0),   # RR
        "T4": (+104.775, -24.0),   # FL (wait: check blocker! Blockers are Y in [-48.125, -29.075], so -20 is clear!)
        "T5": (-104.775, -24.0),   # FR
    }
    tab_label_pos["T4"] = (+104.775, -19.5)
    tab_label_pos["T5"] = (-104.775, -19.5)
    tab_label_pos["T2"] = (0.0, +33.0)
    for row in rows:
        if row["group"] != "tab":
            continue
        xd, yd = -row["tx"], row["ty"]
        # Dashed halo ring distinguishing Z_start = 0.00 (recessed pocket!)
        ax_a.add_patch(Circle((xd, yd), 3.05, facecolor="none", edgecolor=COL_M3_TAB_EDGE, lw=0.75, ls="--", zorder=6))
        ax_a.add_patch(Circle((xd, yd), 2.10, facecolor="#FFEDD5", edgecolor=COL_M3_TAB_EDGE, lw=0.55, zorder=6.5))
        ax_a.add_patch(Circle((xd, yd), 1.80, facecolor=COL_M3_TAB_FILL, edgecolor=COL_M3_TAB_EDGE, lw=1.0, zorder=7))
        ax_a.plot([xd - 3.3, xd + 3.3], [yd, yd], color=COL_M3_TAB_EDGE, lw=0.45, zorder=8)
        ax_a.plot([xd, xd], [yd - 3.3, yd + 3.3], color=COL_M3_TAB_EDGE, lw=0.45, zorder=8)

        lx, ly = tab_label_pos[row["id"]]
        ax_a.annotate(
            "",
            xy=(xd, yd + (-3.2 if ly < yd else 3.2)),
            xytext=(lx, ly + (7.2 if ly < yd else -7.2)),
            arrowprops=dict(arrowstyle="-", color=COL_M3_TAB_EDGE, lw=0.85, ls="-", shrinkA=0, shrinkB=0),
            zorder=9,
        )
        badge = Circle((lx, ly), 6.9, facecolor=COL_M3_TAB_FILL, edgecolor=COL_M3_TAB_EDGE, lw=1.15, zorder=10)
        ax_a.add_patch(badge)
        ax_a.text(lx, ly + 0.1, row["id"], ha="center", va="center", fontsize=6.9, fontweight="bold", color="#FFFFFF", zorder=11)
        ax_a.text(
            lx,
            ly + (-10.8 if ly < yd else +10.8),
            f"{row['tid']}  (Z=0.0)",
            ha="center",
            va="center",
            fontsize=5.2,
            fontweight="bold",
            color=COL_M3_TAB_EDGE,
            zorder=11,
        )

    # Outer envelope dimensions (clean, outside all badges)
    _draw_dim_arrow(ax_a, (-153.375, 111.0), (+153.375, 111.0), "306.75 mm Outer Width", text_offset=(0, 0), fontsize=6.6)
    ax_a.plot([-153.375, -153.375], [72.5, 114.0], color="#94A3B8", lw=0.45, ls=":")
    ax_a.plot([+153.375, +153.375], [72.5, 114.0], color="#94A3B8", lw=0.45, ls=":")

    _draw_dim_arrow(ax_a, (-168.0, -60.125), (-168.0, +72.125), "132.25 mm", text_offset=(0, 0), fontsize=6.2, rotation=90)
    ax_a.plot([-154.0, -171.0], [-60.125, -60.125], color="#94A3B8", lw=0.45, ls=":")
    ax_a.plot([-154.0, -171.0], [+72.125, +72.125], color="#94A3B8", lw=0.45, ls=":")

    # Label an alignment slot so operator knows NOT to put an insert there
    ax_a.annotate(
        "6× Alignment Slots\n8.60×2.60×1.40\n(NO INSERT)",
        xy=(+148.875, 0.0),
        xytext=(+138.0, +2.0),
        ha="right",
        va="center",
        fontsize=4.9,
        fontweight="bold",
        color="#475569",
        arrowprops=dict(arrowstyle="->", color="#475569", lw=0.65),
        bbox=dict(boxstyle="round,pad=0.20", fc="#F1F5F9", ec="#94A3B8", lw=0.55),
        zorder=11,
    )

    ax_a.set_xlim(-180.0, 172.0)
    ax_a.set_ylim(-95.0, 120.0)
    ax_a.set_xticks([])
    ax_a.set_yticks([])
    for sp in ax_a.spines.values():
        sp.set_visible(False)

    # Legend strip right under main Panel A view
    legend_handles = [
        Patch(facecolor=COL_M3_FILL, edgecolor=COL_M3_EDGE, lw=1.0, label="C1–C8: M3×4×3 (Ø3.60×5.00, Z_start = -3.00)"),
        Patch(facecolor=COL_M3_TAB_FILL, edgecolor=COL_M3_TAB_EDGE, lw=1.0, ls="--", label="T1–T5: M3×4×3 (Ø3.60×5.00, Z_start = 0.00 recessed)"),
        Patch(facecolor=COL_TAB_POCKET, edgecolor="#475569", lw=0.7, label="5× Plate-Tab Relief Pocket (Z=-3→0)"),
        Patch(facecolor=COL_SLOT, edgecolor="#475569", lw=0.7, hatch="///", label="6× Alignment Slot (NO INSERT)"),
    ]
    ax_a.legend(
        handles=legend_handles,
        loc="lower center",
        bbox_to_anchor=(0.50, -0.09),
        ncol=2,
        frameon=True,
        facecolor="#F8FAFC",
        edgecolor="#CBD5E1",
        fontsize=6.1 * scale_f,
        columnspacing=1.3,
        handlelength=1.6,
    )

    # ------------------------------------------------------------------
    # PANEL A SUB-SECTIONS: Exact Y-Z Slices at C2/FM1 vs T1/RL
    # ------------------------------------------------------------------
    # Left micro-section: Case mount C2 (X = -55.00, Z_start = -3.00)
    ax_sec1 = fig.add_axes([0.042, 0.080, 0.242, 0.178])
    ax_sec1.set_facecolor("#FFFFFF")
    ax_sec1.set_aspect("equal")
    _add_paths(ax_sec1, geom["sec_case_yz"], facecolor=COL_CASE_RIM, edgecolor="#0F172A", lw=0.95, zorder=2)
    # Highlight M3x4x3 seated insert (OD 4.00, len 3.00 from Z=-3.0 to Z=0.0)
    ax_sec1.add_patch(Rectangle((-55.475, -3.000), 4.000, 3.000, facecolor=COL_M3_FILL, edgecolor=COL_M3_EDGE, lw=0.85, alpha=0.85, zorder=3))
    ax_sec1.add_patch(Rectangle((-54.775, -3.000), 2.600, 3.000, facecolor="#FFFFFF", edgecolor=COL_M3_EDGE, lw=0.55, zorder=4))
    # Reservoir annotation (Z = 0.0 to +2.0)
    ax_sec1.add_patch(Rectangle((-55.275, 0.000), 3.600, 2.000, facecolor=COL_M3_LEAD, edgecolor=COL_M3_EDGE, lw=0.55, ls="--", zorder=2.5))
    ax_sec1.set_xlim(-62.5, -43.5)
    ax_sec1.set_ylim(-5.6, 9.8)
    ax_sec1.set_title("DETAIL A1: Case Mount C1–C8  (X=-55.0, Z_start=-3.0)", fontsize=6.6 * scale_f, fontweight="bold", color=COL_M3_EDGE, pad=3.5)
    _draw_dim_arrow(ax_sec1, (-58.6, -3.0), (-58.6, +2.0), "5.00", text_offset=(-1.85, 0), fontsize=5.3, rotation=90, color=COL_M3_EDGE, lw=0.65)
    _draw_dim_arrow(ax_sec1, (-51.675, 0.6), (-48.625, 0.6), "3.05", text_offset=(0, 1.15), fontsize=5.2, color="#0F172A", lw=0.65)
    _draw_dim_arrow(ax_sec1, (-53.475, 2.0), (-53.475, 7.7), "5.70", text_offset=(1.9, 0), fontsize=5.2, rotation=90, color="#0F172A", lw=0.65)
    ax_sec1.text(-53.0, -4.45, "Ø3.60 bore + 0.30×45° lead-in  |  Z_tip=+2.00", ha="center", va="center", fontsize=5.0, color=COL_SUB)
    ax_sec1.set_xticks([])
    ax_sec1.set_yticks([])
    for sp in ax_sec1.spines.values():
        sp.set_edgecolor("#CBD5E1")

    # Right micro-section: Plate tab T1 (X = -104.775, Z_start = 0.00)
    ax_sec2 = fig.add_axes([0.300, 0.080, 0.242, 0.178])
    ax_sec2.set_facecolor("#FFFFFF")
    ax_sec2.set_aspect("equal")
    _add_paths(ax_sec2, geom["sec_tab_yz"], facecolor=COL_CASE_RIM, edgecolor="#0F172A", lw=0.95, zorder=2)
    # Highlight M3x4x3 seated insert (OD 4.00, len 3.00 from Z=0.0 to Z=+3.0)
    ax_sec2.add_patch(Rectangle((51.000, 0.000), 4.000, 3.000, facecolor=COL_M3_TAB_FILL, edgecolor=COL_M3_TAB_EDGE, lw=0.85, alpha=0.85, zorder=3))
    ax_sec2.add_patch(Rectangle((51.700, 0.000), 2.600, 3.000, facecolor="#FFFFFF", edgecolor=COL_M3_TAB_EDGE, lw=0.55, zorder=4))
    # Reservoir (Z = +3.0 to +5.0)
    ax_sec2.add_patch(Rectangle((51.200, 3.000), 3.600, 2.000, facecolor="#FFEDD5", edgecolor=COL_M3_TAB_EDGE, lw=0.55, ls="--", zorder=2.5))
    ax_sec2.set_xlim(44.0, 63.0)
    ax_sec2.set_ylim(-5.6, 9.8)
    ax_sec2.set_title("DETAIL A2: Plate Tab T1–T5  (X=-104.78, Z_start=0.0)", fontsize=6.6 * scale_f, fontweight="bold", color=COL_M3_TAB_EDGE, pad=3.5)
    _draw_dim_arrow(ax_sec2, (57.3, 0.0), (57.3, 5.0), "5.00", text_offset=(1.9, 0), fontsize=5.3, rotation=90, color=COL_M3_TAB_EDGE, lw=0.65)
    _draw_dim_arrow(ax_sec2, (48.125, 2.2), (51.200, 2.2), "3.08", text_offset=(0, 1.15), fontsize=5.2, color="#0F172A", lw=0.65)
    _draw_dim_arrow(ax_sec2, (53.000, 5.0), (53.000, 7.7), "2.70", text_offset=(1.9, 0), fontsize=5.2, rotation=90, color="#0F172A", lw=0.65)
    # Recessed pocket height callout pointing cleanly to the mouth at Z=0.0
    _draw_dim_arrow(ax_sec2, (49.7, -3.0), (49.7, 0.0), "3.00", text_offset=(-1.75, 0.0), fontsize=4.9, rotation=90, color="#475569", lw=0.6)
    ax_sec2.plot([48.9, 51.0], [-3.0, -3.0], color="#475569", lw=0.5, ls=":")
    ax_sec2.plot([48.9, 51.0], [0.0, 0.0], color="#475569", lw=0.5, ls=":")
    ax_sec2.text(53.5, -4.45, "Pocket Z=-3→0  |  Z_start=0.00  |  Z_tip=+5.00", ha="center", va="center", fontsize=4.95, color=COL_SUB)
    ax_sec2.set_xticks([])
    ax_sec2.set_yticks([])
    for sp in ax_sec2.spines.values():
        sp.set_edgecolor("#CBD5E1")

    # ------------------------------------------------------------------
    # PANEL B (Top Right): Bottom Case UDB C3 Pocket Zoom (7.5° plane)
    # ------------------------------------------------------------------
    ax_b_bg = FancyBboxPatch(
        (0.574, 0.492), 0.406, 0.406,
        boxstyle="round,pad=0.002,rounding_size=0.005",
        transform=fig.transFigure, facecolor="#FFFFFF", edgecolor="#CBD5E1", linewidth=0.9, zorder=-1
    )
    fig.add_artist(ax_b_bg)

    fig.text(0.586, 0.877, "B.  BOTTOM CASE  —  UDB C3 POCKET ZOOM  (7.5° Plane)", fontsize=10.2 * scale_f, fontweight="bold", color=COL_INK, va="center")
    fig.text(0.586, 0.855, "Normal to tilted 7.5° desk plane (looking -w)  •  Solid raised strips + trench (NO fragile Ø4.0 rings)", fontsize=6.9 * scale_f, color=COL_SUB, va="center")

    # Left half of Panel B: Plan view (u-v)
    ax_b = fig.add_axes([0.602, 0.520, 0.206, 0.312])
    ax_b.set_facecolor("#FFFFFF")
    ax_b.set_aspect("equal")

    # Background pocket wall solid
    _add_paths(ax_b, geom["bot_udb_pocket"], facecolor=COL_WALL, edgecolor="#0F172A", lw=0.85, zorder=1)
    # Central relief trench rectangle at w=5.00 (u in [-4.5, +4.5], v in [-24.0, -4.5])
    ax_b.add_patch(Rectangle((-4.5, -24.0), 9.0, 19.5, facecolor=COL_TRENCH, edgecolor="#475569", lw=0.75, ls="--", zorder=2))
    # Solid raised strips at w=5.50
    ax_b.add_patch(Rectangle((-11.0, -24.0), 6.5, 19.5, facecolor=COL_STRIP, edgecolor="#334155", lw=0.65, zorder=2.2))
    ax_b.add_patch(Rectangle((+4.5, -24.0), 6.5, 19.5, facecolor=COL_STRIP, edgecolor="#334155", lw=0.65, zorder=2.2))
    # Re-trace exact pocket outline from STEP at w=5.25 & w=5.80 for precision
    _add_paths(ax_b, geom["bot_udb_strip"], facecolor="none", edgecolor="#0F172A", lw=0.95, zorder=3)
    _add_paths(ax_b, geom["bot_udb_pocket"], facecolor="none", edgecolor="#0F172A", lw=0.95, zorder=3.5)

    # Rear USB-C slot dashed projection at rear wall (v = -4.5 to -3.0)
    ax_b.add_patch(Rectangle((-5.20, -4.50), 10.40, 1.50, facecolor="#DBEAFE", edgecolor=COL_M2_EDGE, lw=0.85, zorder=4))
    ax_b.text(0.0, -3.75, "USB-C 10.40", ha="center", va="center", fontsize=4.3, fontweight="bold", color=COL_M2_EDGE, zorder=5)

    # Trench & strip labels
    ax_b.text(0.0, -12.75, "RELIEF\nTRENCH\nw = 5.00\n(9.0 wide)", ha="center", va="center", fontsize=5.1, color="#475569", fontweight="bold", zorder=4)
    ax_b.text(-7.75, -12.75, "STRIP\nw=5.5", ha="center", va="center", fontsize=4.5, color="#334155", rotation=90, fontweight="bold", zorder=4)
    ax_b.text(+7.75, -12.75, "STRIP\nw=5.5", ha="center", va="center", fontsize=4.5, color="#334155", rotation=90, fontweight="bold", zorder=4)

    # 4x M2x3.2x3.0 insert holes (steel blue)
    for row in rows:
        if row["group"] != "udb":
            continue
        hu, hv = row["hu"], row["hv"]
        ax_b.add_patch(Circle((hu, hv), 1.60, facecolor="#DBEAFE", edgecolor=COL_M2_EDGE, lw=0.5, ls="--", zorder=5))
        ax_b.add_patch(Circle((hu, hv), 1.50, facecolor=COL_M2_FILL, edgecolor=COL_M2_EDGE, lw=1.0, zorder=6))
        ax_b.text(hu, hv + 0.05, row["id"], ha="center", va="center", fontsize=5.2, fontweight="bold", color="#FFFFFF", zorder=7)

    # Dimension arrows inside Panel B plan view
    _draw_dim_arrow(ax_b, (-7.0, -25.4), (+7.0, -25.4), "14.00 mm pitch", fontsize=5.4, color=COL_M2_EDGE, lw=0.7)
    _draw_dim_arrow(ax_b, (+12.8, -19.0), (+12.8, -6.5), "12.50", fontsize=5.4, color=COL_M2_EDGE, rotation=90, lw=0.7)
    _draw_dim_arrow(ax_b, (-11.0, -1.6), (+11.0, -1.6), "22.00 pocket", fontsize=5.2, color="#0F172A", lw=0.65)
    # Show 1.00 mm trench margin on bottom left & 2.50 mm side wall on top left
    ax_b.annotate("1.00\nto trench", xy=(-5.0, -20.2), xytext=(-14.7, -22.8), ha="center", fontsize=4.4, color="#334155", fontweight="bold", arrowprops=dict(arrowstyle="->", color="#334155", lw=0.55))
    ax_b.annotate("2.50\nto wall", xy=(-9.8, -6.5), xytext=(-14.7, -8.5), ha="center", fontsize=4.4, color="#334155", fontweight="bold", arrowprops=dict(arrowstyle="->", color="#334155", lw=0.55))

    ax_b.set_xlim(-17.8, 15.8)
    ax_b.set_ylim(-27.6, -0.2)
    ax_b.set_xlabel("u  [mm]  (Left → Right)", fontsize=5.6, color=COL_SUB, labelpad=1)
    ax_b.set_ylabel("v  [mm]  (Rear ↑)", fontsize=5.6, color=COL_SUB, labelpad=1)
    ax_b.tick_params(labelsize=5.0, colors="#64748B", pad=1)

    # Right-top mini-view of Panel B: Rear USB-C obround cutout (u-w at v=-3.75)
    ax_b_usb = fig.add_axes([0.815, 0.702, 0.154, 0.130])
    ax_b_usb.set_facecolor("#FFFFFF")
    ax_b_usb.set_aspect("equal")
    _add_paths(ax_b_usb, geom["bot_usb_wall"], facecolor=COL_WALL, edgecolor="#0F172A", lw=0.85, zorder=2)
    ax_b_usb.set_xlim(-10.5, 10.5)
    ax_b_usb.set_ylim(4.5, 13.0)
    ax_b_usb.set_title("USB-C Slot (v=-3.75, 1.5 wall)", fontsize=6.0 * scale_f, fontweight="bold", color=COL_M2_EDGE, pad=2.5)
    _draw_dim_arrow(ax_b_usb, (-5.20, 11.75), (+5.20, 11.75), "10.40 mm", fontsize=4.9, color=COL_M2_EDGE, lw=0.6)
    _draw_dim_arrow(ax_b_usb, (7.0, 6.43), (7.0, 11.08), "4.65", fontsize=4.8, color=COL_M2_EDGE, rotation=90, lw=0.6)
    ax_b_usb.text(0.0, 5.4, "R2.05 obround (+0.20/side)", ha="center", va="center", fontsize=4.6, color=COL_SUB)
    ax_b_usb.set_xticks([])
    ax_b_usb.set_yticks([])
    for sp in ax_b_usb.spines.values():
        sp.set_edgecolor("#CBD5E1")

    # Right-bottom mini-view of Panel B: Cross-section through U1/U2 (v=-19.00, u-w plane)
    ax_b_sec = fig.add_axes([0.815, 0.520, 0.154, 0.152])
    ax_b_sec.set_facecolor("#FFFFFF")
    ax_b_sec.set_aspect("equal")
    _add_paths(ax_b_sec, geom["bot_udb_sec_uw"], facecolor=COL_WALL, edgecolor="#0F172A", lw=0.85, zorder=2)
    # Show seated M2x3.2x3.0 brass inserts (OD 3.20, len 3.00 from w=5.50 down to w=2.50) + reservoir down to 1.70
    for hu in (-7.0, +7.0):
        ax_b_sec.add_patch(Rectangle((hu - 1.50, 1.70), 3.00, 0.80, facecolor="#DBEAFE", edgecolor=COL_M2_EDGE, lw=0.5, ls="--", zorder=2.5))
        ax_b_sec.add_patch(Rectangle((hu - 1.60, 2.50), 3.20, 3.00, facecolor=COL_M2_FILL, edgecolor=COL_M2_EDGE, lw=0.8, alpha=0.88, zorder=3))
        ax_b_sec.add_patch(Rectangle((hu - 0.80, 2.50), 1.60, 3.00, facecolor="#FFFFFF", edgecolor=COL_M2_EDGE, lw=0.45, zorder=4))
    ax_b_sec.axhline(0.0, color="#DC2626", lw=0.70, ls="-.", zorder=5)
    ax_b_sec.text(0.0, -0.82, "w = 0.00  (7.5° desk plane)", ha="center", va="center", fontsize=4.4, color="#DC2626", fontweight="bold")
    _draw_dim_arrow(ax_b_sec, (0.0, 0.0), (0.0, 1.70), "1.70 floor", text_offset=(0.0, 1.45), fontsize=4.8, color="#0F172A", lw=0.65, bbox_bg="#FFFFFF")
    _draw_dim_arrow(ax_b_sec, (-10.0, 1.70), (-10.0, 5.50), "3.80", text_offset=(-1.9, 0), fontsize=4.8, color=COL_M2_EDGE, rotation=90, lw=0.6)
    ax_b_sec.set_xlim(-13.8, 13.8)
    ax_b_sec.set_ylim(-1.55, 8.7)
    ax_b_sec.set_title("Section U1–U2 (v=-19.0, u-w)", fontsize=6.0 * scale_f, fontweight="bold", color=COL_M2_EDGE, pad=2.5)
    ax_b_sec.set_xticks([])
    ax_b_sec.set_yticks([])
    for sp in ax_b_sec.spines.values():
        sp.set_edgecolor("#CBD5E1")

    # ------------------------------------------------------------------
    # PANEL C (Bottom Right): Complete 17-Insert Coordinate & Spec Table
    # ------------------------------------------------------------------
    ax_c_bg = FancyBboxPatch(
        (0.574, 0.048), 0.406, 0.432,
        boxstyle="round,pad=0.002,rounding_size=0.005",
        transform=fig.transFigure, facecolor="#FFFFFF", edgecolor="#CBD5E1", linewidth=0.9, zorder=-1
    )
    fig.add_artist(ax_c_bg)

    fig.text(0.586, 0.460, "C.  COMPLETE 17-INSERT COORDINATE & SPECIFICATION TABLE", fontsize=10.2 * scale_f, fontweight="bold", color=COL_INK, va="center")

    ax_c = fig.add_axes([0.583, 0.125, 0.388, 0.318])
    ax_c.axis("off")

    headers = ["ID", "Location", "SKU", "CAD Hole Ø×D", "Start Face", "Min Wall", "Center Coord (mm)"]
    cell_text = [
        [r["id"], r["role"], r["sku"], r["hole"], r["start"], r["wall"], r["coord"]]
        for r in rows
    ]
    col_widths = [0.062, 0.146, 0.130, 0.156, 0.118, 0.142, 0.246]
    tbl = ax_c.table(
        cellText=cell_text,
        colLabels=headers,
        colWidths=col_widths,
        loc="center",
        cellLoc="center",
        bbox=[0.0, 0.0, 1.0, 1.0],
    )
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(5.85 * scale_f)

    for (r_idx, c_idx), cell in tbl.get_celld().items():
        cell.set_edgecolor("#CBD5E1")
        cell.set_linewidth(0.5)
        if r_idx == 0:
            cell.set_facecolor("#0F172A")
            cell.get_text().set_color("#FFFFFF")
            cell.get_text().set_fontweight("bold")
            cell.set_fontsize(5.9 * scale_f)
        else:
            grp = rows[r_idx - 1]["group"]
            if c_idx == 0:
                if grp == "case":
                    cell.set_facecolor(COL_M3_FILL)
                    cell.get_text().set_color("#FFFFFF")
                elif grp == "tab":
                    cell.set_facecolor(COL_M3_TAB_FILL)
                    cell.get_text().set_color("#FFFFFF")
                else:
                    cell.set_facecolor(COL_M2_FILL)
                    cell.get_text().set_color("#FFFFFF")
                cell.get_text().set_fontweight("bold")
            else:
                if grp == "case":
                    cell.set_facecolor("#FFFBEB" if r_idx % 2 == 1 else "#FEF3C7")
                elif grp == "tab":
                    cell.set_facecolor("#FFF7ED" if r_idx % 2 == 1 else "#FFEDD5")
                else:
                    cell.set_facecolor("#EFF6FF" if r_idx % 2 == 1 else "#DBEAFE")
                cell.get_text().set_color("#0F172A")
                if c_idx in (6,):
                    cell.get_text().set_fontfamily("DejaVu Sans Mono")
                    cell.get_text().set_fontsize(5.3 * scale_f)

    fig.text(
        0.585,
        0.114,
        "*Tab wall: radial / top wall above Z_tip=+5.00 mm.   †UDB wall: margin to 0.50 mm trench / remaining floor above w=0.00 plane.",
        fontsize=5.45 * scale_f,
        color="#64748B",
        va="center",
    )

    # Prominent JLC3DP Order Note box at bottom of Panel C
    note_bg = FancyBboxPatch(
        (0.584, 0.056), 0.386, 0.048,
        boxstyle="round,pad=0.002,rounding_size=0.004",
        transform=fig.transFigure, facecolor="#FEF3C7", edgecolor="#D97706", linewidth=1.0, zorder=2
    )
    fig.add_artist(note_bg)
    fig.text(
        0.593,
        0.088,
        "JLC3DP ORDER NOTE:",
        fontsize=6.5 * scale_f,
        fontweight="bold",
        color="#92400E",
        va="center",
    )
    fig.text(
        0.593,
        0.070,
        "13× JLC M3×4×3 unified SKU (Top Case, factory heat-set press-fit: C1–C8 @ Z=-3.0, T1–T5 @ Z=0.0).\n"
        "4× M2×3.2×3.0 self-install or confirm custom (Bottom Case UDB C3 pocket: U1–U4 @ w=+5.50).  Leave slots & BHCS pockets empty.",
        fontsize=5.65 * scale_f,
        color="#451A03",
        va="center",
        linespacing=1.28,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if dpi is not None:
        fig.savefig(out_path, dpi=dpi, facecolor=COL_BG)
    else:
        fig.savefig(out_path, facecolor=COL_BG)
    plt.close(fig)
    print(f"Saved: {out_path} ({out_path.stat().st_size:,} bytes)")


def generate_callout_maps() -> None:
    from cad import params_3dp as p3

    p3.verify_params_3dp()
    geom = _extract_callout_geometry(p3)
    rows = _compute_insert_table_rows(p3)
    assert len(rows) == 17, f"Expected 17 rows, got {len(rows)}"

    # 1) Exact 2200 x 1300 PNG
    _render_callout_figure(
        geom,
        rows,
        p3,
        figsize=(16.5, 9.75),
        out_path=OUT_MAP_PNG,
        dpi=2200.0 / 16.5,
    )

    # 2) Crisp A3 landscape vector PDF (420 x 297 mm)
    _render_callout_figure(
        geom,
        rows,
        p3,
        figsize=(420.0 / 25.4, 297.0 / 25.4),
        out_path=OUT_MAP_PDF,
        dpi=None,
    )


# ==============================================================================
# PART 2: TEMP STL EXPORT + BLENDER 5.3 ORCHESTRATOR
# ==============================================================================
def export_temp_stls_3dp() -> None:
    """Export fine temporary STLs into renders/_meshes_3dp/."""
    import cadquery as cq

    if MESHES_DIR.exists():
        shutil.rmtree(MESHES_DIR)
    MESHES_DIR.mkdir(parents=True, exist_ok=True)

    # 1) Heat-set inserts preview (17 solids split into case_m3, tab_m3, udb_m2)
    ins = cq.importers.importStep(str(EXPORT_3DP_DIR / "heat_set_inserts_preview.step")).val()
    case_m3, tab_m3, udb_m2 = [], [], []
    for s in ins.Solids():
        bb = s.BoundingBox()
        if bb.zmax < -10.0:
            udb_m2.append(s)
        elif bb.zmin < -1.0:
            case_m3.append(s)
        else:
            tab_m3.append(s)
    assert len(case_m3) == 8 and len(tab_m3) == 5 and len(udb_m2) == 4, (
        f"Unexpected insert split: case={len(case_m3)}, tab={len(tab_m3)}, udb={len(udb_m2)}"
    )
    cq.exporters.export(cq.Compound.makeCompound(case_m3), str(MESHES_DIR / "ins_case_m3.stl"), tolerance=0.008, angularTolerance=0.04)
    cq.exporters.export(cq.Compound.makeCompound(tab_m3), str(MESHES_DIR / "ins_tab_m3.stl"), tolerance=0.008, angularTolerance=0.04)
    cq.exporters.export(cq.Compound.makeCompound(udb_m2), str(MESHES_DIR / "ins_udb_m2.stl"), tolerance=0.008, angularTolerance=0.04)

    # 2) UDB C3 mounted (split by volume for PCB / USB / JST / SMD materials)
    udb = cq.importers.importStep(str(EXPORT_DIR / "udb_c3_mounted.step")).val()
    udb_solids = sorted(udb.Solids(), key=lambda s: s.Volume(), reverse=True)
    cq.exporters.export(udb_solids[0], str(MESHES_DIR / "udb_pcb.stl"), tolerance=0.01, angularTolerance=0.05)
    cq.exporters.export(udb_solids[1], str(MESHES_DIR / "udb_usb.stl"), tolerance=0.008, angularTolerance=0.04)
    cq.exporters.export(udb_solids[2], str(MESHES_DIR / "udb_jst.stl"), tolerance=0.01, angularTolerance=0.05)
    if len(udb_solids) > 3:
        cq.exporters.export(cq.Compound.makeCompound(udb_solids[3:]), str(MESHES_DIR / "udb_smd.stl"), tolerance=0.01, angularTolerance=0.05)

    # 3) Waffling60 envelope
    waf = cq.importers.importStep(str(EXPORT_DIR / "waffling60_envelope.step")).val()
    waf_solids = sorted(waf.Solids(), key=lambda s: s.Volume(), reverse=True)
    for sol, fname in zip(waf_solids, ["waf_pcb.stl", "waf_kailh.stl", "waf_con301.stl", "waf_con302.stl", "waf_u301.stl"]):
        cq.exporters.export(sol, str(MESHES_DIR / fname), tolerance=0.02, angularTolerance=0.08)

    print(f"Exported temporary 3DP STLs to {MESHES_DIR}")


def run_blender_iso() -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    export_temp_stls_3dp()
    cmd = [
        str(BLENDER_EXE),
        "--background",
        "--python",
        str(Path(__file__).resolve()),
    ]
    print("Running Blender 5.3 Cycles MJF PA12 Nylon hero render...")
    proc = subprocess.run(cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Blender exited with code {proc.returncode}")

    if MESHES_DIR.exists():
        shutil.rmtree(MESHES_DIR)
        print(f"Cleaned up temporary meshes: {MESHES_DIR}")


def main() -> None:
    task = os.environ.get("MISC60_3DP_TASK", "all").strip().lower()
    if task in ("all", "map"):
        generate_callout_maps()
    if task in ("all", "render"):
        run_blender_iso()
    print("\n=== 3DP DELIVERABLES SUMMARY ===")
    for p in (OUT_MAP_PNG, OUT_MAP_PDF, OUT_ISO_PNG):
        if p.exists():
            print(f"  {p}  ({p.stat().st_size:,} bytes)")


# ==============================================================================
# PART 3: BLENDER 5.3 CYCLES STUDIO RENDER (MJF PA12 NYLON + KNURLED BRASS)
# ==============================================================================
if IN_BLENDER:
    SCALE = 0.001
    TYPING_ANGLE_RAD = math.radians(7.5)
    Y_FRONT_CREASE = -57.15067
    Z_FRONT_CREASE = -10.800

    def hex_to_linear(hex_str: str) -> tuple[float, float, float, float]:
        s = hex_str.lstrip("#")
        vals = [int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

        def srgb_to_lin(c: float) -> float:
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        return (srgb_to_lin(vals[0]), srgb_to_lin(vals[1]), srgb_to_lin(vals[2]), 1.0)

    def make_mjf_pa12_material(name: str = "MJF_PA12_Nylon") -> bpy.types.Material:
        """Bead-blasted matte charcoal MJF PA12 Nylon (rich dark graphite, rough ~0.68, powder micro-bump)."""
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = hex_to_linear("#1E2126")
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.68
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.30
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = 0.0
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        noise_fine = nt.nodes.new("ShaderNodeTexNoise")
        noise_fine.inputs["Scale"].default_value = 2800.0
        noise_fine.inputs["Detail"].default_value = 10.0
        noise_fine.inputs["Roughness"].default_value = 0.72
        nt.links.new(tex_coord.outputs["Object"], noise_fine.inputs["Vector"])

        noise_broad = nt.nodes.new("ShaderNodeTexNoise")
        noise_broad.inputs["Scale"].default_value = 38.0
        noise_broad.inputs["Detail"].default_value = 3.0
        noise_broad.inputs["Roughness"].default_value = 0.55
        nt.links.new(tex_coord.outputs["Object"], noise_broad.inputs["Vector"])

        # Deep matte charcoal powder tonal variation (reads #2A2D32 under bright AgX softboxes)
        mix_col = nt.nodes.new("ShaderNodeMix")
        mix_col.data_type = "RGBA"
        mix_col.inputs["A"].default_value = hex_to_linear("#181A1E")
        mix_col.inputs["B"].default_value = hex_to_linear("#26292E")
        nt.links.new(noise_broad.outputs["Fac"], mix_col.inputs["Factor"])
        nt.links.new(mix_col.outputs["Result"], bsdf.inputs["Base Color"])

        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.inputs["From Min"].default_value = 0.25
        map_r.inputs["From Max"].default_value = 0.75
        map_r.inputs["To Min"].default_value = 0.62
        map_r.inputs["To Max"].default_value = 0.75
        nt.links.new(noise_fine.outputs["Fac"], map_r.inputs["Value"])
        nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.09
        bump.inputs["Distance"].default_value = 0.00018
        nt.links.new(noise_fine.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        return mat

    def make_knurled_brass_material(name: str = "KnurledBrassInsert") -> bpy.types.Material:
        """Polished knurled brass (#D4A33A, metallic 1.0, roughness 0.28, diamond knurl bump)."""
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = hex_to_linear("#D4A33A")
        bsdf.inputs["Metallic"].default_value = 1.0
        bsdf.inputs["Roughness"].default_value = 0.28
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        # Crossed wave textures for crisp diagonal diamond knurling
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        map1 = nt.nodes.new("ShaderNodeMapping")
        map1.inputs["Rotation"].default_value = (0.0, math.radians(40.0), math.radians(40.0))
        nt.links.new(tex_coord.outputs["Object"], map1.inputs["Vector"])

        map2 = nt.nodes.new("ShaderNodeMapping")
        map2.inputs["Rotation"].default_value = (0.0, math.radians(-40.0), math.radians(-40.0))
        nt.links.new(tex_coord.outputs["Object"], map2.inputs["Vector"])

        w1 = nt.nodes.new("ShaderNodeTexWave")
        w1.wave_type = "BANDS"
        w1.bands_direction = "DIAGONAL"
        w1.inputs["Scale"].default_value = 420.0
        w1.inputs["Distortion"].default_value = 0.0
        nt.links.new(map1.outputs["Vector"], w1.inputs["Vector"])

        w2 = nt.nodes.new("ShaderNodeTexWave")
        w2.wave_type = "BANDS"
        w2.bands_direction = "DIAGONAL"
        w2.inputs["Scale"].default_value = 420.0
        w2.inputs["Distortion"].default_value = 0.0
        nt.links.new(map2.outputs["Vector"], w2.inputs["Vector"])

        mult = nt.nodes.new("ShaderNodeMath")
        mult.operation = "MULTIPLY"
        nt.links.new(w1.outputs["Fac"], mult.inputs[0])
        nt.links.new(w2.outputs["Fac"], mult.inputs[1])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.28
        bump.inputs["Distance"].default_value = 0.00025
        nt.links.new(mult.outputs["Value"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        return mat

    def make_metal_material(
        name: str,
        color_hex: str,
        metallic: float = 0.94,
        roughness: float = 0.27,
        noise_scale: float = 4200.0,
        bump_strength: float = 0.016,
    ) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = hex_to_linear(color_hex)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.65
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.0002
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        return mat

    def make_dielectric_material(name: str, color_hex: str, roughness: float = 0.42, coat: float = 0.0, specular: float = 0.45) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = hex_to_linear(color_hex)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = roughness
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = specular
        if coat > 0.0 and "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
            bsdf.inputs["Coat Roughness"].default_value = 0.28
        return mat

    def import_stl(path: Path, name: str, material: bpy.types.Material, split_deg: float = 28.0) -> bpy.types.Object:
        bpy.ops.wm.stl_import(filepath=str(path), global_scale=SCALE)
        obj = bpy.context.selected_objects[0]
        obj.name = name
        obj.data.materials.clear()
        obj.data.materials.append(material)

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bpy.ops.object.shade_smooth()

        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(split_deg)
        mod.use_edge_sharp = True
        return obj

    def add_area_light(
        name: str,
        location_mm: tuple[float, float, float],
        target_mm: tuple[float, float, float],
        energy: float,
        size_x_mm: float,
        size_y_mm: float | None = None,
        color_hex: str = "#FFFFFF",
    ) -> None:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = hex_to_linear(color_hex)[:3]
        if size_y_mm is None:
            ldata.shape = "SQUARE"
            ldata.size = size_x_mm * SCALE
        else:
            ldata.shape = "RECTANGLE"
            ldata.size = size_x_mm * SCALE
            ldata.size_y = size_y_mm * SCALE
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.scene.collection.objects.link(lobj)
        lobj.location = Vector(location_mm) * SCALE
        direction = Vector(target_mm) * SCALE - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    def setup_studio_world() -> None:
        world = bpy.data.worlds.new("StudioWorld3DP")
        bpy.context.scene.world = world
        world.use_nodes = True
        nt = world.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputWorld")
        bg_cam = nt.nodes.new("ShaderNodeBackground")
        bg_cam.inputs["Color"].default_value = hex_to_linear("#E6E9EE")
        bg_cam.inputs["Strength"].default_value = 1.10

        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_linear("#374151")
        ramp.color_ramp.elements[1].position = 0.48
        ramp.color_ramp.elements[1].color = hex_to_linear("#A6B0BF")
        e2 = ramp.color_ramp.elements.new(0.72)
        e2.color = hex_to_linear("#5B6678")
        e3 = ramp.color_ramp.elements.new(0.90)
        e3.color = hex_to_linear("#F8FAFC")
        nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])
        nt.links.new(sep_xyz.outputs["Z"], ramp.inputs["Fac"])

        bg_light = nt.nodes.new("ShaderNodeBackground")
        bg_light.inputs["Strength"].default_value = 0.48
        nt.links.new(ramp.outputs["Color"], bg_light.inputs["Color"])

        lp = nt.nodes.new("ShaderNodeLightPath")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(bg_light.outputs["Background"], mix.inputs[1])
        nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    def render_pa12_iso() -> None:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = 64
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.02
        scene.cycles.use_denoising = False
        scene.cycles.max_bounces = 6
        scene.cycles.diffuse_bounces = 3
        scene.cycles.glossy_bounces = 4
        scene.cycles.sample_clamp_indirect = 8.0
        scene.cycles.sample_clamp_direct = 15.0

        scene.render.resolution_x = 1600
        scene.render.resolution_y = 1000
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.compression = 15

        try:
            scene.view_settings.view_transform = "AgX"
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "None"
        scene.view_settings.exposure = -0.22
        scene.view_settings.gamma = 1.0

        setup_studio_world()

        mat_pa12 = make_mjf_pa12_material()
        mat_brass_ins = make_knurled_brass_material()
        mat_plate = make_metal_material("SandblastedBrassPlate", "#C9A14A", metallic=0.95, roughness=0.29, noise_scale=4600.0, bump_strength=0.015)
        mat_waf_pcb = make_dielectric_material("WafflingPCB", "#0E2019", roughness=0.56, coat=0.04, specular=0.30)
        mat_waf_kailh = make_dielectric_material("KailhSlab", "#3E2D24", roughness=0.55)
        mat_udb_pcb = make_dielectric_material("UDBGreenPCB", "#145331", roughness=0.40, coat=0.14)
        mat_usb_steel = make_metal_material("BrushedStainless", "#DCE1E8", metallic=0.98, roughness=0.17, noise_scale=6000.0, bump_strength=0.008)
        mat_jst = make_dielectric_material("JSTIvory", "#E6DEC8", roughness=0.48)
        mat_smd = make_dielectric_material("SMDDark", "#1A1E24", roughness=0.48)

        parts: dict[str, bpy.types.Object] = {
            "top": import_stl(EXPORT_3DP_DIR / "misc60_top_wkl_3dp.stl", "TopCase3DP", mat_pa12),
            "bot": import_stl(EXPORT_3DP_DIR / "misc60_bottom_3dp.stl", "BottomCase3DP", mat_pa12),
            "plate": import_stl(EXPORT_3DP_DIR / "misc60_plate_mx_wkl_3dp_m3.stl", "PlateMX3DP", mat_plate),
            "ins_case_m3": import_stl(MESHES_DIR / "ins_case_m3.stl", "Inserts_Case_M3", mat_brass_ins),
            "ins_tab_m3": import_stl(MESHES_DIR / "ins_tab_m3.stl", "Inserts_Tab_M3", mat_brass_ins),
            "ins_udb_m2": import_stl(MESHES_DIR / "ins_udb_m2.stl", "Inserts_UDB_M2", mat_brass_ins),
            "udb_pcb": import_stl(MESHES_DIR / "udb_pcb.stl", "UDB_PCB", mat_udb_pcb),
            "udb_usb": import_stl(MESHES_DIR / "udb_usb.stl", "UDB_USB", mat_usb_steel),
            "udb_jst": import_stl(MESHES_DIR / "udb_jst.stl", "UDB_JST", mat_jst),
            "waf_pcb": import_stl(MESHES_DIR / "waf_pcb.stl", "Waf_PCB", mat_waf_pcb),
            "waf_kailh": import_stl(MESHES_DIR / "waf_kailh.stl", "Waf_Kailh", mat_waf_kailh),
            "waf_con301": import_stl(MESHES_DIR / "waf_con301.stl", "Waf_CON301", mat_usb_steel),
            "waf_con302": import_stl(MESHES_DIR / "waf_con302.stl", "Waf_CON302", mat_jst),
            "waf_u301": import_stl(MESHES_DIR / "waf_u301.stl", "Waf_U301", mat_smd),
        }
        if (MESHES_DIR / "udb_smd.stl").exists():
            parts["udb_smd"] = import_stl(MESHES_DIR / "udb_smd.stl", "UDB_SMD", mat_smd)

        # Tilt the entire assembly +7.5 deg so the Bottom Case rests FLAT on the Z=0 studio desk plane!
        # Explode along the desk-vertical axis (+Z in tilted world space) so every brass insert is vividly visible:
        #   - Bottom Case (on Z=0 desk plane showing 135° stepped side wings & UDB raised strips)
        #   - 4x Brass M2x3.2x3.0 inserts hovering cleanly right above the UDB mounting strips
        #   - ai03 UDB C3 board lifted cleanly above the 4x M2 inserts
        #   - Waffling60 PCB lifted cleanly above the UDB
        #   - Sandblasted Brass MX Plate
        #   - 13x Glowing Brass M3x4x3 inserts (8 case + 5 tab slightly staggered!) hovering beneath Top Case holes
        #   - Matte charcoal MJF PA12 Top Case hovering at top of stack
        rot = Matrix.Rotation(TYPING_ANGLE_RAD, 4, "X")
        p_crease = rot @ Vector((0.0, Y_FRONT_CREASE, Z_FRONT_CREASE))
        z_shift_mm = -p_crease.z

        z_offsets_mm = {
            "bot": 0.0,
            "ins_udb_m2": 34.0,
            "udb_pcb": 58.0,
            "udb_usb": 58.0,
            "udb_jst": 58.0,
            "udb_smd": 58.0,
            "waf_pcb": 92.0,
            "waf_kailh": 92.0,
            "waf_con301": 92.0,
            "waf_con302": 92.0,
            "waf_u301": 92.0,
            "plate": 122.0,
            "ins_case_m3": 158.0,
            "ins_tab_m3": 161.0,
            "top": 206.0,
        }
        for key, obj in parts.items():
            dz = z_offsets_mm.get(key, 0.0) * SCALE
            obj.matrix_world = Matrix.Translation((0.0, 0.0, z_shift_mm * SCALE + dz)) @ rot

        # Seamless matte shadow-catcher floor (zero hard horizon line — pure clean studio cyclorama!)
        bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 0.0, 0.0))
        floor = bpy.context.active_object
        floor.name = "StudioFloor"
        floor.is_shadow_catcher = True
        floor.data.materials.append(make_dielectric_material("StudioFloorMat", "#E6E9EE", roughness=0.82, specular=0.15))

        # Studio lighting tuned to make matte charcoal PA12 bevels, UDB C3, AND all 17 brass inserts gleam!
        add_area_light("Key", (-480, -560, 520), (0, 6, 102), energy=13.5, size_x_mm=580, size_y_mm=420, color_hex="#FFFBF2")
        add_area_light("Fill", (560, -320, 290), (0, 6, 98), energy=5.8, size_x_mm=660, size_y_mm=440, color_hex="#E5EEFF")
        add_area_light("Rim", (160, 560, 380), (0, 12, 112), energy=10.5, size_x_mm=740, size_y_mm=280, color_hex="#FFFFFF")
        add_area_light("InsertPopM3", (-100, -480, 115), (0, 10, 158), energy=6.5, size_x_mm=740, size_y_mm=150, color_hex="#FFF3D6")
        add_area_light("InsertPopM2", (-60, -420, 35), (0, 35, 42), energy=3.8, size_x_mm=380, size_y_mm=110, color_hex="#FFF5E0")
        add_area_light("WingRake", (-480, -80, 95), (-80, 20, 10), energy=3.2, size_x_mm=420, size_y_mm=160, color_hex="#FFFFFF")

        # Camera: mathematically separated sightlines so ALL 17 brass inserts AND UDB C3 sit in clean open air!
        cdata = bpy.data.cameras.new("PA12IsoCam")
        cdata.type = "PERSP"
        cdata.lens = 68.0
        cdata.clip_start = 0.001
        cdata.clip_end = 10.0
        cobj = bpy.data.objects.new("PA12IsoCam", cdata)
        scene.collection.objects.link(cobj)
        cobj.location = Vector((-610.0, -740.0, 270.0)) * SCALE
        direction = Vector((-4.0, 10.0, 102.0)) * SCALE - cobj.location
        cobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        scene.camera = cobj

        bpy.context.view_layer.update()
        OUT_ISO_PNG.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(OUT_ISO_PNG)
        bpy.ops.render.render(write_still=True)
        print(f"Rendered: {OUT_ISO_PNG} ({OUT_ISO_PNG.stat().st_size:,} bytes)")

    render_pa12_iso()
else:
    if __name__ == "__main__":
        main()
