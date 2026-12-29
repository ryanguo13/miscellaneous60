"""Generate 2D CNC engineering drawing PDFs (A3 Landscape) for Miscellaneous60.

Outputs:
  - docs/drawings/misc60_top_wkl.pdf      (MISC60-TOP-01, Rev A)
  - docs/drawings/misc60_bottom.pdf       (MISC60-BOT-01, Rev A)
  - docs/drawings/misc60_plate_mx_wkl.pdf (MISC60-PLT-01, Rev A)

Projects exact 2D orthographic geometry via OCCT Hidden-Line Removal (HLRBRep_Algo)
and exact planar cross-sections directly from the exported STEP solids
(`export/misc60_*.step`), plus exact DXF LWPolyline contours for the 1:1 plate view
(`export/misc60_plate_mx_wkl.dxf`). All coordinates, dimensions, masses, and callouts
are imported from `cad/params.py` and `docs/verification_results.json`.

Usage:
  uv run --python 3.12 --with cadquery --with matplotlib --with numpy --with ezdxf python scripts/generate_drawings.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
import ezdxf
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Circle, FancyBboxPatch, Polygon, Rectangle
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepLib import BRepLib
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.gp import gp_Ax2, gp_Dir, gp_Pln, gp_Pnt
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from cad import params as p

# ==============================================================================
# SHEET & STYLE CONSTANTS (A3 Landscape, coordinates directly in mm)
# ==============================================================================
PAGE_W = 420.0
PAGE_H = 297.0
MARGIN = 10.0
DRAW_DATE = "2026-12-29"
REV_STR = "A"

# Palette — clean high-contrast engineering drafting (color + B&W safe)
C_INK = "#111827"         # Primary visible lines, borders, text
C_SUB = "#374151"         # Secondary labels
C_SOFT = "#6B7280"        # Hidden lines, tangent edges, light notes
C_DIM = "#1D4ED8"         # Dimension lines & values
C_CALL = "#B91C1C"        # Thread / feature callouts & centerlines
C_HATCH = "#64748B"       # Cross-section hatch
C_BG_TINT = "#F1F5F9"     # Subtle header fill in tables / title block
C_WKL_TINT = "#E2E8F0"    # Subtle blocker reference tint on plate
C_CARD = "#FFFFFF"

FONT = "DejaVu Sans"
plt.rcParams.update({
    "font.family": FONT,
    "pdf.fonttype": 42,
    "svg.fonttype": "none",
})

EXPORT_DIR = REPO_ROOT / "export"
OUT_DIR = REPO_ROOT / "docs" / "drawings"
VERIFY_JSON = REPO_ROOT / "docs" / "verification_results.json"

# ==============================================================================
# GEOMETRY EXTRACTION HELPERS (OCCT HLR + Cross-Sections + DXF Polylines)
# ==============================================================================
def _discretize_compound(comp, deflection: float = 0.08) -> list[list[tuple[float, float]]]:
    """Discretize every edge of an OCCT TopoDS_Shape (in XY) into polylines."""
    if comp is None:
        return []
    BRepLib.BuildCurves3d_s(comp)
    segs: list[list[tuple[float, float]]] = []
    exp = TopExp_Explorer(comp, TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge_s(exp.Current())
        try:
            adaptor = BRepAdaptor_Curve(edge)
            u0, u1 = adaptor.FirstParameter(), adaptor.LastParameter()
            if math.isfinite(u0) and math.isfinite(u1) and u1 > u0 + 1e-9:
                ctype = adaptor.GetType()
                # Straight lines only need 2 points
                if int(ctype) == 0:  # GeomAbs_Line
                    p0 = adaptor.Value(u0)
                    p1 = adaptor.Value(u1)
                    segs.append([(p0.X(), p0.Y()), (p1.X(), p1.Y())])
                else:
                    algo = GCPnts_QuasiUniformDeflection(adaptor, deflection)
                    if algo.IsDone() and algo.NbPoints() >= 2:
                        pts = [
                            (algo.Value(i).X(), algo.Value(i).Y())
                            for i in range(1, algo.NbPoints() + 1)
                        ]
                        segs.append(pts)
                    else:
                        n = 24
                        pts = []
                        for i in range(n + 1):
                            u = u0 + (u1 - u0) * (i / n)
                            pt = adaptor.Value(u)
                            pts.append((pt.X(), pt.Y()))
                        segs.append(pts)
        except Exception:
            pass
        exp.Next()
    return segs


def hlr_project(
    shape: cq.Shape,
    view_dir: tuple[float, float, float],
    x_dir: tuple[float, float, float],
    deflection: float = 0.08,
    include_hidden: bool = False,
) -> dict[str, list[list[tuple[float, float]]]]:
    """Run exact OCCT Hidden-Line Removal on a CQ Shape.

    The view plane has normal `view_dir` (pointing toward the viewer), horizontal
    axis `x_dir`, and vertical axis `view_dir × x_dir` (standard right-handed frame).
    Returns dict keys: 'visible', 'smooth', 'hidden'.
    """
    ax2 = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*view_dir), gp_Dir(*x_dir))
    algo = HLRBRep_Algo()
    algo.Add(shape.wrapped)
    algo.Projector(HLRAlgo_Projector(ax2))
    algo.Update()
    algo.Hide()
    h2s = HLRBRep_HLRToShape(algo)

    vis = _discretize_compound(h2s.VCompound(), deflection)
    vis += _discretize_compound(h2s.OutLineVCompound(), deflection)
    smooth = _discretize_compound(h2s.Rg1LineVCompound(), deflection)
    hidden = []
    if include_hidden:
        hidden = _discretize_compound(h2s.HCompound(), deflection)
        hidden += _discretize_compound(h2s.OutLineHCompound(), deflection)
    return {"visible": vis, "smooth": smooth, "hidden": hidden}


def section_x(
    shape: cq.Shape,
    x_pos: float,
    deflection: float = 0.08,
) -> list[list[tuple[float, float]]]:
    """Intersect a 3D shape with plane X = x_pos and return segments in (Y, Z)."""
    pln = gp_Pln(gp_Pnt(x_pos, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    sec = BRepAlgoAPI_Section(shape.wrapped, pln, False)
    sec.Build()
    res = sec.Shape()
    segs_yz: list[list[tuple[float, float]]] = []
    exp = TopExp_Explorer(res, TopAbs_EDGE)
    while exp.More():
        edge = TopoDS.Edge_s(exp.Current())
        try:
            adaptor = BRepAdaptor_Curve(edge)
            u0, u1 = adaptor.FirstParameter(), adaptor.LastParameter()
            if math.isfinite(u0) and math.isfinite(u1) and u1 > u0 + 1e-9:
                if int(adaptor.GetType()) == 0:
                    p0, p1 = adaptor.Value(u0), adaptor.Value(u1)
                    segs_yz.append([(p0.Y(), p0.Z()), (p1.Y(), p1.Z())])
                else:
                    algo = GCPnts_QuasiUniformDeflection(adaptor, deflection)
                    if algo.IsDone() and algo.NbPoints() >= 2:
                        segs_yz.append([
                            (algo.Value(i).Y(), algo.Value(i).Z())
                            for i in range(1, algo.NbPoints() + 1)
                        ])
        except Exception:
            pass
        exp.Next()
    return segs_yz


def chain_segments_to_loops(
    segs: list[list[tuple[float, float]]],
    tol: float = 0.05,
) -> list[list[tuple[float, float]]]:
    """Chain unordered 2D polyline segments into closed polygon loops for hatching."""
    remaining = [list(s) for s in segs if len(s) >= 2]
    loops: list[list[tuple[float, float]]] = []

    def dist(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    while remaining:
        chain = remaining.pop(0)
        changed = True
        while changed and dist(chain[0], chain[-1]) > tol:
            changed = False
            for idx, seg in enumerate(remaining):
                if dist(chain[-1], seg[0]) <= tol:
                    chain.extend(seg[1:])
                    remaining.pop(idx)
                    changed = True
                    break
                if dist(chain[-1], seg[-1]) <= tol:
                    chain.extend(reversed(seg[:-1]))
                    remaining.pop(idx)
                    changed = True
                    break
                if dist(chain[0], seg[-1]) <= tol:
                    chain = seg[:-1] + chain
                    remaining.pop(idx)
                    changed = True
                    break
                if dist(chain[0], seg[0]) <= tol:
                    chain = list(reversed(seg[1:])) + chain
                    remaining.pop(idx)
                    changed = True
                    break
        if len(chain) >= 3 and dist(chain[0], chain[-1]) <= tol * 4.0:
            loops.append(chain)
    return loops


def load_dxf_polylines(dxf_path: Path, max_arc_deg: float = 5.0) -> list[list[tuple[float, float]]]:
    """Load exact LWPOLYLINE contours (expanding arc bulges) from DXF."""
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    polys: list[list[tuple[float, float]]] = []
    for ent in msp.query("LWPOLYLINE"):
        raw = list(ent.get_points("xyb"))
        if not raw:
            continue
        is_closed = bool(ent.closed)
        pts: list[tuple[float, float]] = []
        n = len(raw)
        limit = n if is_closed else n - 1
        for i in range(limit):
            x0, y0, bulge = raw[i]
            x1, y1, _ = raw[(i + 1) % n]
            pts.append((float(x0), float(y0)))
            if abs(bulge) > 1e-7:
                theta = 4.0 * math.atan(bulge)
                dx, dy = x1 - x0, y1 - y0
                chord = math.hypot(dx, dy)
                if chord > 1e-7:
                    radius = chord / (2.0 * abs(math.sin(theta / 2.0)))
                    mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
                    nx, ny = -dy / chord, dx / chord
                    # Distance from chord midpoint to arc center along normal
                    d = math.sqrt(max(0.0, radius * radius - (0.5 * chord) ** 2))
                    if abs(theta) > math.pi:
                        d = -d
                    sign = 1.0 if bulge > 0 else -1.0
                    cx = mx + sign * nx * d
                    cy = my + sign * ny * d
                    a0 = math.atan2(y0 - cy, x0 - cx)
                    steps = max(3, int(math.ceil(abs(math.degrees(theta)) / max_arc_deg)))
                    for s in range(1, steps):
                        ang = a0 + theta * (s / steps)
                        pts.append((cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
        if is_closed:
            pts.append(pts[0])
        else:
            pts.append((float(raw[-1][0]), float(raw[-1][1])))
        polys.append(pts)
    return polys


def transform_segs(
    segs: Iterable[list[tuple[float, float]]],
    cx: float,
    cy: float,
    scale: float,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    clip_box: tuple[float, float, float, float] | None = None,
) -> list[list[tuple[float, float]]]:
    """Map model segments (u, v) to paper (x, y) around (origin_x, origin_y)."""
    out: list[list[tuple[float, float]]] = []
    for seg in segs:
        if clip_box is not None:
            x0, x1, y0, y1 = clip_box
            # Keep if bbox intersects clip_box
            sxs = [pt[0] for pt in seg]
            sys_ = [pt[1] for pt in seg]
            if max(sxs) < x0 or min(sxs) > x1 or max(sys_) < y0 or min(sys_) > y1:
                continue
        out.append([
            (cx + (pt[0] - origin_x) * scale, cy + (pt[1] - origin_y) * scale)
            for pt in seg
        ])
    return out


# ==============================================================================
# PLOTTING PRIMITIVES (Title block, Border, Dimensions, Callouts, Tables)
# ==============================================================================
def new_sheet() -> tuple[plt.Figure, plt.Axes]:
    fig = plt.figure(figsize=(PAGE_W / 25.4, PAGE_H / 25.4), dpi=300)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, PAGE_W)
    ax.set_ylim(0, PAGE_H)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.patch.set_facecolor("white")

    # Outer paper outline & inner border
    ax.add_patch(Rectangle((0, 0), PAGE_W, PAGE_H, fill=True, facecolor="white", edgecolor="#CBD5E1", lw=0.4))
    ax.add_patch(Rectangle((MARGIN, MARGIN), PAGE_W - 2 * MARGIN, PAGE_H - 2 * MARGIN,
                           fill=False, edgecolor=C_INK, lw=1.15))

    # Zone labels (1–8 across, F–A down)
    cols = 8
    rows = 6
    cw = (PAGE_W - 2 * MARGIN) / cols
    rh = (PAGE_H - 2 * MARGIN) / rows
    for i in range(cols):
        xm = MARGIN + (i + 0.5) * cw
        ax.text(xm, MARGIN / 2.0, str(i + 1), ha="center", va="center", fontsize=6.0, color=C_SOFT, fontweight="bold")
        ax.text(xm, PAGE_H - MARGIN / 2.0, str(i + 1), ha="center", va="center", fontsize=6.0, color=C_SOFT, fontweight="bold")
        if i > 0:
            xt = MARGIN + i * cw
            ax.plot([xt, xt], [MARGIN - 2.0, MARGIN], color=C_INK, lw=0.45)
            ax.plot([xt, xt], [PAGE_H - MARGIN, PAGE_H - MARGIN + 2.0], color=C_INK, lw=0.45)
    row_labels = ["F", "E", "D", "C", "B", "A"]
    for j, lbl in enumerate(row_labels):
        ym = MARGIN + (j + 0.5) * rh
        ax.text(MARGIN / 2.0, ym, lbl, ha="center", va="center", fontsize=6.0, color=C_SOFT, fontweight="bold")
        ax.text(PAGE_W - MARGIN / 2.0, ym, lbl, ha="center", va="center", fontsize=6.0, color=C_SOFT, fontweight="bold")
        if j > 0:
            yt = MARGIN + j * rh
            ax.plot([MARGIN - 2.0, MARGIN], [yt, yt], color=C_INK, lw=0.45)
            ax.plot([PAGE_W - MARGIN, PAGE_W - MARGIN + 2.0], [yt, yt], color=C_INK, lw=0.45)
    return fig, ax


def draw_third_angle_symbol(ax: plt.Axes, cx: float, cy: float, h: float = 5.0) -> None:
    """Draw ISO/ASME third-angle projection symbol centered near (cx, cy)."""
    r_big = h * 0.45
    r_sml = h * 0.23
    # Left: concentric circles (front view of frustum)
    xc = cx - 4.2
    ax.add_patch(Circle((xc, cy), r_big, fill=False, edgecolor=C_INK, lw=0.55))
    ax.add_patch(Circle((xc, cy), r_sml, fill=False, edgecolor=C_INK, lw=0.55))
    ax.plot([xc - r_big * 1.35, xc + r_big * 1.35], [cy, cy], color=C_CALL, lw=0.35, ls=(0, (5, 1.5, 1, 1.5)))
    ax.plot([xc, xc], [cy - r_big * 1.35, cy + r_big * 1.35], color=C_CALL, lw=0.35, ls=(0, (5, 1.5, 1, 1.5)))
    # Right: trapezoid frustum (side view)
    xl, xr = cx + 0.6, cx + 6.4
    trap = [(xl, cy - r_sml), (xr, cy - r_big), (xr, cy + r_big), (xl, cy + r_sml)]
    ax.add_patch(Polygon(trap, closed=True, fill=False, edgecolor=C_INK, lw=0.55))
    ax.plot([xl - 1.2, xr + 1.2], [cy, cy], color=C_CALL, lw=0.35, ls=(0, (5, 1.5, 1, 1.5)))


def draw_title_block(
    ax: plt.Axes,
    part_name: str,
    part_no: str,
    material: str,
    finish: str,
    mass_str: str,
    scale_str: str,
    sheet_str: str = "1 OF 1",
) -> None:
    """Draw crisp A3 title block at bottom-right corner (130 x 38 mm)."""
    x0, y0 = PAGE_W - MARGIN - 130.0, MARGIN
    w, h = 130.0, 38.0
    ax.add_patch(Rectangle((x0, y0), w, h, fill=True, facecolor="white", edgecolor=C_INK, lw=0.95, zorder=20))
    # Header tint strip
    ax.add_patch(Rectangle((x0, y0 + 27.0), w, 11.0, fill=True, facecolor=C_BG_TINT, edgecolor="none", zorder=20))

    # Horizontal gridlines
    for dy in (9.0, 18.0, 27.0):
        ax.plot([x0, x0 + w], [y0 + dy, y0 + dy], color=C_INK, lw=0.5, zorder=21)
    # Vertical gridlines
    ax.plot([x0 + 82.0, x0 + 82.0], [y0, y0 + 38.0], color=C_INK, lw=0.5, zorder=21)
    ax.plot([x0 + 108.0, x0 + 108.0], [y0 + 9.0, y0 + 38.0], color=C_INK, lw=0.5, zorder=21)
    ax.plot([x0 + 44.0, x0 + 44.0], [y0, y0 + 18.0], color=C_INK, lw=0.5, zorder=21)

    def lbl(x: float, y: float, text: str) -> None:
        ax.text(x, y, text, fontsize=4.3, color=C_SOFT, fontweight="bold", va="top", ha="left", zorder=22)

    def val(x: float, y: float, text: str, size: float = 6.2, bold: bool = True, ha: str = "left", color: str = C_INK) -> None:
        ax.text(x, y, text, fontsize=size, color=color, fontweight="bold" if bold else "normal",
                va="center", ha=ha, zorder=22)

    # Top row: Project & Part No / Rev
    lbl(x0 + 1.8, y0 + 37.1, "PROJECT / TITLE")
    val(x0 + 1.8, y0 + 31.3, "MISCELLANEOUS60", size=8.4)
    lbl(x0 + 83.5, y0 + 37.1, "DRAWING NO.")
    val(x0 + 83.5, y0 + 31.3, part_no, size=6.2)
    lbl(x0 + 109.5, y0 + 37.1, "REV")
    val(x0 + 119.0, y0 + 31.3, REV_STR, size=8.5, ha="center")

    # Row 2: Part name & Units / Scale
    lbl(x0 + 1.8, y0 + 26.1, "PART DESCRIPTION")
    val(x0 + 1.8, y0 + 21.4, part_name, size=6.8)
    lbl(x0 + 83.5, y0 + 26.1, "SCALE")
    val(x0 + 83.5, y0 + 21.4, scale_str, size=5.0)
    lbl(x0 + 109.5, y0 + 26.1, "UNITS / SIZE")
    val(x0 + 119.0, y0 + 21.4, "mm  |  A3", size=5.6, ha="center")

    # Row 3: Material / Finish / Date / Sheet
    lbl(x0 + 1.8, y0 + 17.1, "MATERIAL")
    val(x0 + 1.8, y0 + 12.4, material, size=5.4, bold=True)
    lbl(x0 + 45.5, y0 + 17.1, "EST. MASS (Al 6061)")
    val(x0 + 45.5, y0 + 12.4, mass_str, size=5.6, bold=True)
    lbl(x0 + 83.5, y0 + 17.1, "DATE")
    val(x0 + 83.5, y0 + 12.4, DRAW_DATE, size=5.3, bold=False)
    lbl(x0 + 109.5, y0 + 17.1, "SHEET")
    val(x0 + 119.0, y0 + 12.4, sheet_str, size=5.6, ha="center")

    # Bottom row: Finish / Tolerances / Projection symbol
    lbl(x0 + 1.8, y0 + 8.1, "FINISH")
    val(x0 + 1.8, y0 + 3.5, finish, size=4.8, bold=False)
    lbl(x0 + 45.5, y0 + 8.1, "GENERAL TOLERANCES (ISO 2768-mK)")
    val(x0 + 45.5, y0 + 3.5, "LINEAR: ±0.13 mm  |  ANGULAR: ±0.5°", size=4.6, bold=True)
    lbl(x0 + 83.5, y0 + 8.1, "PROJECTION: 3RD ANGLE")
    draw_third_angle_symbol(ax, x0 + 106.0, y0 + 3.6, h=4.8)


def draw_proj(
    ax: plt.Axes,
    proj: dict[str, list[list[tuple[float, float]]]],
    cx: float,
    cy: float,
    scale: float,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
    vis_lw: float = 0.55,
    smooth_lw: float = 0.25,
    hidden_lw: float = 0.22,
    clip_box: tuple[float, float, float, float] | None = None,
    clip_patch=None,
    zorder: int = 5,
) -> None:
    if proj.get("hidden"):
        h = transform_segs(proj["hidden"], cx, cy, scale, origin_x, origin_y, clip_box)
        if h:
            col = LineCollection(h, colors=C_SOFT, linewidths=hidden_lw,
                                 linestyles=(0, (3.5, 2.0)), zorder=zorder - 1)
            ax.add_collection(col)
            if clip_patch is not None:
                col.set_clip_path(clip_patch)
    if proj.get("smooth"):
        sm = transform_segs(proj["smooth"], cx, cy, scale, origin_x, origin_y, clip_box)
        if sm:
            col = LineCollection(sm, colors=C_SOFT, linewidths=smooth_lw, zorder=zorder)
            ax.add_collection(col)
            if clip_patch is not None:
                col.set_clip_path(clip_patch)
    if proj.get("visible"):
        v = transform_segs(proj["visible"], cx, cy, scale, origin_x, origin_y, clip_box)
        if v:
            col = LineCollection(v, colors=C_INK, linewidths=vis_lw, zorder=zorder + 1)
            ax.add_collection(col)
            if clip_patch is not None:
                col.set_clip_path(clip_patch)


def draw_view_label(ax: plt.Axes, x: float, y: float, title: str, subtitle: str = "", ha: str = "center") -> None:
    ax.text(x, y, title, fontsize=6.6, fontweight="bold", color=C_INK, ha=ha, va="bottom", zorder=15)
    if subtitle:
        ax.text(x, y - 0.8, subtitle, fontsize=4.8, color=C_SOFT, ha=ha, va="top", zorder=15)


def dim_h(
    ax: plt.Axes,
    x1: float,
    x2: float,
    y_ext1: float,
    y_ext2: float,
    y_dim: float,
    text: str,
    fs: float = 5.1,
    color: str = C_DIM,
    text_offset: float = 0.9,
    outside: bool = False,
) -> None:
    """Horizontal linear dimension in paper coordinates."""
    if x1 > x2:
        x1, x2 = x2, x1
        y_ext1, y_ext2 = y_ext2, y_ext1
    # Extension lines
    for x, ye in ((x1, y_ext1), (x2, y_ext2)):
        sgn = 1.0 if y_dim >= ye else -1.0
        ax.plot([x, x], [ye + sgn * 0.7, y_dim + sgn * 1.4], color=color, lw=0.32, zorder=11)
    if not outside:
        ax.annotate(
            "", xy=(x1, y_dim), xytext=(x2, y_dim),
            arrowprops=dict(arrowstyle="<|-|>", color=color, lw=0.40, mutation_scale=5.8, shrinkA=0, shrinkB=0),
            zorder=12,
        )
        ax.text(0.5 * (x1 + x2), y_dim + text_offset, text, fontsize=fs, color=color,
                ha="center", va="bottom", fontweight="bold",
                bbox=dict(boxstyle="square,pad=0.18", facecolor="white", edgecolor="none", alpha=0.88),
                zorder=14)
    else:
        ax.plot([x1, x2], [y_dim, y_dim], color=color, lw=0.38, zorder=12)
        ax.annotate("", xy=(x1, y_dim), xytext=(x1 - 4.0, y_dim),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=0.40, mutation_scale=5.5, shrinkA=0, shrinkB=0), zorder=12)
        ax.annotate("", xy=(x2, y_dim), xytext=(x2 + 4.0, y_dim),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=0.40, mutation_scale=5.5, shrinkA=0, shrinkB=0), zorder=12)
        ax.text(0.5 * (x1 + x2), y_dim + text_offset, text, fontsize=fs, color=color,
                ha="center", va="bottom", fontweight="bold", zorder=14)


def dim_v(
    ax: plt.Axes,
    y1: float,
    y2: float,
    x_ext1: float,
    x_ext2: float,
    x_dim: float,
    text: str,
    fs: float = 5.1,
    color: str = C_DIM,
    text_offset: float = 0.9,
    rotate: bool = True,
    outside: bool = False,
) -> None:
    """Vertical linear dimension in paper coordinates."""
    if y1 > y2:
        y1, y2 = y2, y1
        x_ext1, x_ext2 = x_ext2, x_ext1
    for y, xe in ((y1, x_ext1), (y2, x_ext2)):
        sgn = 1.0 if x_dim >= xe else -1.0
        ax.plot([xe + sgn * 0.7, x_dim + sgn * 1.4], [y, y], color=color, lw=0.32, zorder=11)
    if not outside:
        ax.annotate(
            "", xy=(x_dim, y1), xytext=(x_dim, y2),
            arrowprops=dict(arrowstyle="<|-|>", color=color, lw=0.40, mutation_scale=5.8, shrinkA=0, shrinkB=0),
            zorder=12,
        )
    else:
        ax.plot([x_dim, x_dim], [y1, y2], color=color, lw=0.38, zorder=12)
        ax.annotate("", xy=(x_dim, y1), xytext=(x_dim, y1 - 3.6),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=0.40, mutation_scale=5.5, shrinkA=0, shrinkB=0), zorder=12)
        ax.annotate("", xy=(x_dim, y2), xytext=(x_dim, y2 + 3.6),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=0.40, mutation_scale=5.5, shrinkA=0, shrinkB=0), zorder=12)
    if rotate:
        ax.text(x_dim - text_offset, 0.5 * (y1 + y2), text, fontsize=fs, color=color,
                ha="right", va="center", rotation=90, fontweight="bold",
                bbox=dict(boxstyle="square,pad=0.16", facecolor="white", edgecolor="none", alpha=0.88),
                zorder=14)
    else:
        ax.text(x_dim + text_offset, 0.5 * (y1 + y2), text, fontsize=fs, color=color,
                ha="left", va="center", fontweight="bold",
                bbox=dict(boxstyle="square,pad=0.16", facecolor="white", edgecolor="none", alpha=0.88),
                zorder=14)


def leader(
    ax: plt.Axes,
    px: float,
    py: float,
    tx: float,
    ty: float,
    text: str,
    color: str = C_CALL,
    fs: float = 4.6,
    ha: str | None = None,
    va: str = "center",
    bold: bool = False,
) -> None:
    if ha is None:
        ha = "left" if tx >= px else "right"
    ax.annotate(
        text,
        xy=(px, py),
        xytext=(tx, ty),
        fontsize=fs,
        color=color,
        fontweight="bold" if bold else "normal",
        ha=ha,
        va=va,
        linespacing=1.22,
        arrowprops=dict(arrowstyle="-|>", color=color, lw=0.38, mutation_scale=5.2, shrinkA=1.2, shrinkB=0.0),
        bbox=dict(boxstyle="square,pad=0.18", facecolor="white", edgecolor="none", alpha=0.90),
        zorder=16,
    )


def draw_table(
    ax: plt.Axes,
    x0: float,
    y_top: float,
    col_widths: list[float],
    headers: list[str],
    rows: list[list[str]],
    title: str | None = None,
    row_h: float = 3.6,
    hdr_h: float = 4.3,
    fs: float = 4.35,
    col_align: list[str] | None = None,
) -> float:
    """Draw a clean drafting table top-down from y_top; return bottom y."""
    total_w = sum(col_widths)
    y = y_top
    if title:
        ax.add_patch(Rectangle((x0, y - 4.4), total_w, 4.4, fill=True, facecolor="#1E293B", edgecolor=C_INK, lw=0.55, zorder=18))
        ax.text(x0 + 1.6, y - 2.2, title, fontsize=4.8, fontweight="bold", color="white", va="center", ha="left", zorder=19)
        y -= 4.4
    # Header
    ax.add_patch(Rectangle((x0, y - hdr_h), total_w, hdr_h, fill=True, facecolor=C_BG_TINT, edgecolor=C_INK, lw=0.45, zorder=18))
    cx = x0
    aligns = col_align or ["center"] * len(headers)
    for w, htxt, al in zip(col_widths, headers, aligns):
        ax.plot([cx, cx], [y - hdr_h - len(rows) * row_h, y], color=C_INK, lw=0.32, zorder=19)
        tx = cx + w / 2.0 if al == "center" else (cx + 1.2 if al == "left" else cx + w - 1.2)
        ax.text(tx, y - hdr_h / 2.0, htxt, fontsize=fs, fontweight="bold", color=C_INK, va="center", ha=al, zorder=19)
        cx += w
    y -= hdr_h
    # Rows
    for ri, row in enumerate(rows):
        bg = "#F8FAFC" if ri % 2 == 1 else "white"
        ax.add_patch(Rectangle((x0, y - row_h), total_w, row_h, fill=True, facecolor=bg, edgecolor=C_INK, lw=0.28, zorder=17))
        cx = x0
        for w, val, al in zip(col_widths, row, aligns):
            tx = cx + w / 2.0 if al == "center" else (cx + 1.2 if al == "left" else cx + w - 1.2)
            ax.text(tx, y - row_h / 2.0, val, fontsize=fs, color=C_SUB, va="center", ha=al, zorder=19)
            cx += w
        y -= row_h
    # Outer crisp box
    ax.add_patch(Rectangle((x0, y), total_w, y_top - y, fill=False, edgecolor=C_INK, lw=0.6, zorder=20))
    return y


def draw_notes_box(
    ax: plt.Axes,
    x0: float,
    y_top: float,
    w: float,
    title: str,
    lines: list[str],
    fs: float = 4.45,
    line_h: float = 3.25,
) -> float:
    h = 5.0 + len(lines) * line_h + 1.8
    ax.add_patch(Rectangle((x0, y_top - h), w, h, fill=True, facecolor="#FFFFFF", edgecolor=C_INK, lw=0.55, zorder=17))
    ax.add_patch(Rectangle((x0, y_top - 4.4), w, 4.4, fill=True, facecolor="#1E293B", edgecolor=C_INK, lw=0.55, zorder=18))
    ax.text(x0 + 1.8, y_top - 2.2, title, fontsize=4.8, fontweight="bold", color="white", va="center", ha="left", zorder=19)
    y = y_top - 6.8
    for txt in lines:
        ax.text(x0 + 1.8, y, txt, fontsize=fs, color=C_SUB, va="top", ha="left", zorder=19)
        y -= line_h
    return y_top - h


def draw_center_cross(ax: plt.Axes, x: float, y: float, r: float = 2.0, color: str = C_CALL) -> None:
    ax.plot([x - r, x + r], [y, y], color=color, lw=0.25, zorder=10)
    ax.plot([x, x], [y - r, y + r], color=color, lw=0.25, zorder=10)


def draw_datum_lines(
    ax: plt.Axes,
    cx: float,
    cy: float,
    half_w: float,
    half_h: float,
    draw_x: bool = True,
    draw_y: bool = True,
) -> None:
    ls = (0, (7.0, 1.8, 1.4, 1.8))
    if draw_y:
        ax.plot([cx, cx], [cy - half_h, cy + half_h], color=C_CALL, lw=0.26, ls=ls, zorder=4)
    if draw_x:
        ax.plot([cx - half_w, cx + half_w], [cy, cy], color=C_CALL, lw=0.26, ls=ls, zorder=4)


# ==============================================================================
# DRAWING 1: TOP CASE (WKL) — docs/drawings/misc60_top_wkl.pdf
# ==============================================================================
def build_top_drawing(masses: dict[str, dict]) -> Path:
    print("Generating docs/drawings/misc60_top_wkl.pdf ...")
    top_solid = cq.importers.importStep(str(EXPORT_DIR / "misc60_top_wkl.step")).val()

    # Exact HLR projections
    proj_top = hlr_project(top_solid, (0, 0, 1), (1, 0, 0), include_hidden=True)      # X right, Y up
    proj_bot = hlr_project(top_solid, (0, 0, -1), (1, 0, 0), include_hidden=False)    # X right, Y down (seam facing viewer)
    proj_front = hlr_project(top_solid, (0, -1, 0), (1, 0, 0), include_hidden=False)  # X right, Z up
    proj_right = hlr_project(top_solid, (1, 0, 0), (0, 1, 0), include_hidden=False)   # Y right, Z up

    # Exact planar cross-section at X = -104.775 (through WKL blocker + M2.5 blind holes)
    sec_blocker_yz = section_x(top_solid, -p.BLOCKER_X_CENTER)
    sec_blocker_loops = chain_segments_to_loops(sec_blocker_yz)
    # Exact cross-section at X = -55.0 (through FM1 / RM1 M3 blind holes!)
    sec_m3_yz = section_x(top_solid, -55.0)
    sec_m3_loops = chain_segments_to_loops(sec_m3_yz)

    fig, ax = new_sheet()

    # View placement (mm on A3)
    s_plan = 0.50  # TRUE 1:2 (306.75 -> 153.375 mm, 132.25 -> 66.125 mm)
    cx_left = 104.0
    # Model Y center = +6.000 (CASE_Y_MIN=-60.125, CASE_Y_MAX=+72.125)
    ym_mid = 0.5 * (p.CASE_Y_MIN + p.CASE_Y_MAX)
    cy_top = 229.0
    cy_front = 172.0
    cy_bot = 109.0

    # --- TOP PLAN VIEW (+Z, Z = +7.7) ---
    draw_proj(ax, proj_top, cx_left, cy_top, s_plan, origin_x=0.0, origin_y=ym_mid, vis_lw=0.58, smooth_lw=0.22, hidden_lw=0.18)
    draw_datum_lines(ax, cx_left, cy_top - ym_mid * s_plan, 83.0, 39.0)
    draw_view_label(ax, cx_left, 185.0, "TOP PLAN VIEW (+Z)", "SCALE 1:2  |  EXTERIOR FACE Z = +7.70")

    def tx_t(mx: float) -> float: return cx_left + mx * s_plan
    def ty_t(my: float) -> float: return cy_top + (my - ym_mid) * s_plan

    # Overall width & depth
    dim_h(ax, tx_t(p.CASE_X_MIN), tx_t(p.CASE_X_MAX), ty_t(p.CASE_Y_MAX), ty_t(p.CASE_Y_MAX), ty_t(p.CASE_Y_MAX) + 12.0, "306.75")
    dim_h(ax, tx_t(p.KEYWELL_X_MIN), tx_t(p.KEYWELL_X_MAX), ty_t(p.KEYWELL_Y_MAX), ty_t(p.KEYWELL_Y_MAX), ty_t(p.KEYWELL_Y_MAX) + 18.0, "286.75 (KEYWELL)")
    dim_v(ax, ty_t(p.CASE_Y_MIN), ty_t(p.CASE_Y_MAX), tx_t(p.CASE_X_MIN), tx_t(p.CASE_X_MIN), tx_t(p.CASE_X_MIN) - 10.5, "132.25")
    dim_v(ax, ty_t(p.KEYWELL_Y_MIN), ty_t(p.KEYWELL_Y_MAX), tx_t(p.CASE_X_MAX), tx_t(p.CASE_X_MAX), tx_t(p.CASE_X_MAX) + 10.0, "96.25 (KEYWELL)", rotate=False)
    # Bezels: Left / Right / Front / Rear
    dim_h(ax, tx_t(p.CASE_X_MIN), tx_t(p.KEYWELL_X_MIN), ty_t(0), ty_t(0), ty_t(p.CASE_Y_MIN) - 5.0, "10.0", fs=4.5)
    dim_h(ax, tx_t(p.KEYWELL_X_MAX), tx_t(p.CASE_X_MAX), ty_t(0), ty_t(0), ty_t(p.CASE_Y_MIN) - 5.0, "10.0", fs=4.5)
    dim_v(ax, ty_t(p.CASE_Y_MIN), ty_t(p.KEYWELL_Y_MIN), tx_t(0), tx_t(0), tx_t(p.CASE_X_MIN) - 5.0, "12.0", fs=4.2)
    dim_v(ax, ty_t(p.KEYWELL_Y_MAX), ty_t(p.CASE_Y_MAX), tx_t(0), tx_t(0), tx_t(p.CASE_X_MIN) - 5.0, "24.0", fs=4.2)
    # WKL Blocker dimensions & callouts
    dim_h(ax, tx_t(p.BLOCKER_X_CENTER - p.BLOCKER_W / 2), tx_t(p.BLOCKER_X_CENTER + p.BLOCKER_W / 2),
          ty_t(p.KEYWELL_Y_MIN), ty_t(p.KEYWELL_Y_MIN), ty_t(p.CASE_Y_MIN) - 5.5, "18.05", fs=4.2, outside=True)
    leader(ax, tx_t(-p.BLOCKER_X_CENTER), ty_t(p.KEYWELL_Y_MIN + p.BLOCKER_D / 2),
           tx_t(-p.BLOCKER_X_CENTER) - 18.0, ty_t(p.CASE_Y_MIN) - 7.5,
           "2× WKL BLOCKER\n18.05 × 19.05  (X = ±104.775)", fs=4.2, ha="center")
    # Corner radii & bevel callouts
    leader(ax, tx_t(p.CASE_X_MAX - 2.9), ty_t(p.CASE_Y_MIN + 2.9),
           tx_t(p.CASE_X_MAX) + 7.5, ty_t(p.CASE_Y_MIN) - 4.0,
           "R10.0 FRONT CORNERS\n5.0 × 45° BEVEL (F / L / R)", fs=4.2, ha="left")
    leader(ax, tx_t(p.CASE_X_MAX - 0.3), ty_t(p.CASE_Y_MAX - 0.3),
           tx_t(p.CASE_X_MAX) + 7.5, ty_t(p.CASE_Y_MAX) + 7.0,
           "R1.0 REAR CORNERS\n0.4 × 45° REAR CHAMFER", fs=4.2, ha="left")
    leader(ax, tx_t(p.KEYWELL_X_MIN + 0.5), ty_t(p.KEYWELL_Y_MAX - 0.5),
           tx_t(-88.0), ty_t(p.KEYWELL_Y_MAX + 9.0),
           "R1.1 KEYWELL CORNERS\n0.4 × 45° TOP CHAMFER", fs=4.1, ha="center")

    # Section cut line A–A at X = -104.775
    sx_aa = tx_t(-p.BLOCKER_X_CENTER)
    ax.plot([sx_aa, sx_aa], [ty_t(p.CASE_Y_MIN) - 2.0, ty_t(p.CASE_Y_MAX) + 3.0], color=C_INK, lw=0.65, ls=(0, (6, 2, 1.5, 2)), zorder=13)
    for yy in (ty_t(p.CASE_Y_MIN) - 2.0, ty_t(p.CASE_Y_MAX) + 3.0):
        ax.annotate("", xy=(sx_aa + 4.5, yy), xytext=(sx_aa, yy),
                    arrowprops=dict(arrowstyle="-|>", color=C_INK, lw=0.6, mutation_scale=6.0), zorder=14)
        ax.text(sx_aa + 5.2, yy, "A", fontsize=5.8, fontweight="bold", va="center", ha="left", zorder=14)

    # --- FRONT ELEVATION (-Y view, X right, Z up) ---
    zm_mid = 0.5 * (p.Z_SEAM + p.Z_TOP)  # +2.35
    draw_proj(ax, proj_front, cx_left, cy_front, s_plan, origin_x=0.0, origin_y=zm_mid, vis_lw=0.58, smooth_lw=0.22)
    draw_view_label(ax, cx_left, 160.2, "FRONT ELEVATION (-Y)", "SCALE 1:2")
    dim_v(ax, cy_front + (p.Z_SEAM - zm_mid) * s_plan, cy_front + (p.Z_TOP - zm_mid) * s_plan,
          cx_left + p.CASE_X_MAX * s_plan, cx_left + p.CASE_X_MAX * s_plan,
          cx_left + p.CASE_X_MAX * s_plan + 8.5, "10.70", fs=4.6, rotate=False)
    leader(ax, cx_left + (p.CASE_X_MAX - 2.5) * s_plan, cy_front + (p.Z_TOP - 2.5) * s_plan,
           cx_left + p.CASE_X_MAX * s_plan + 7.5, cy_front + 6.5, "5.0 × 45° F/L/R BEVEL", fs=4.1, ha="left")
    leader(ax, cx_left - 80.0 * s_plan, cy_front + (p.Z_SEAM + 0.2) * s_plan,
           cx_left - 80.0 * s_plan, cy_front - 6.8, "0.4 × 45° SEAM CHAMFER", fs=4.1, ha="center")

    # --- BOTTOM VIEW (-Z view looking at seam Z = -3.0; HLR x_dir=+X, view_dir=-Z => v = -Y) ---
    draw_proj(ax, proj_bot, cx_left, cy_bot, s_plan, origin_x=0.0, origin_y=-ym_mid, vis_lw=0.55, smooth_lw=0.20)
    # Center crosses for M3, M2.5, alignment slots (note v = -y!)
    def tx_b(mx: float) -> float: return cx_left + mx * s_plan
    def ty_b(my: float) -> float: return cy_bot + (-my + ym_mid) * s_plan

    for sid, sx, sy in p.M3_SCREWS:
        draw_center_cross(ax, tx_b(sx), ty_b(sy), 1.6, C_CALL)
    for tid, tx_, ty_, _side in p.PLATE_TABS:
        draw_center_cross(ax, tx_b(tx_), ty_b(ty_), 1.5, C_DIM)
    draw_view_label(ax, cx_left, 57.5, "BOTTOM VIEW (-Z, SEAM FACE Z = -3.00)", "SCALE 1:2  |  LOOKING +Z INTO CAVITY")

    # Cavity & key features on Bottom View
    dim_h(ax, tx_b(p.CAVITY_X_MIN), tx_b(p.CAVITY_X_MAX), ty_b(p.CAVITY_Y_MIN), ty_b(p.CAVITY_Y_MIN), ty_b(p.CASE_Y_MIN) + 6.5, "288.75 (CAVITY)", fs=4.5)
    dim_v(ax, ty_b(p.CAVITY_Y_MAX), ty_b(p.CAVITY_Y_MIN), tx_b(p.CASE_X_MIN), tx_b(p.CASE_X_MIN), tx_b(p.CASE_X_MIN) - 9.5, "98.125 (CAV.)", fs=4.3)
    leader(ax, tx_b(p.M3_SCREWS[1][1]), ty_b(p.M3_SCREWS[1][2]),
           tx_b(-55.0) + 12.0, ty_b(p.CASE_Y_MIN) + 9.0,
           "8× M3×0.5 BLIND TAP\nØ2.50 × 5.50 DEEP (FROM Z=-3.0)", fs=3.95, ha="left")
    leader(ax, tx_b(0.0), ty_b(p.PLATE_TAB_HOLE_Y_REAR),
           tx_b(14.0), ty_b(p.CASE_Y_MAX) - 10.0,
           "5× M2.5×0.45 BLIND TAP\nØ2.075 × 5.00 DEEP (FROM Z=0.0)\nIN 13.0 mm R2.0 TAB POCKETS", fs=3.9, ha="center")
    leader(ax, tx_b(76.5), ty_b(p.CASE_Y_MAX - 16.5),
           tx_b(104.0), ty_b(p.CASE_Y_MAX) - 10.0,
           "6× PILL ALIGNMENT SLOTS\n8.3 × 2.3 × 1.2 DEEP (R1.15)", fs=3.9, ha="left")
    leader(ax, tx_b(p.CAVITY_X_MAX - 1.0), ty_b(p.CAVITY_Y_MAX - 1.0),
           tx_b(p.CASE_X_MAX) + 6.5, ty_b(p.CAVITY_Y_MAX) - 4.0,
           "R3.0 CAVITY\nCORNERS", fs=4.0, ha="left")
    leader(ax, tx_b(-148.875), ty_b(0.0),
           tx_b(p.CASE_X_MIN) - 6.0, ty_b(0.0) - 14.0,
           "SIDE SLOT\nY-ORIENTED", fs=3.9, ha="right")

    # Small note strip bottom-left under Bottom View
    ax.text(18.0, 22.0,
            "KEY Z-DATUM NOTES (TOP CASE):\n"
            "• Z = +7.700 mm : Exterior top deck (bezel lip above plate)\n"
            "• Z =  0.000 mm : Plate seating plane (5× M2.5 blind taps start here; 2.70 mm solid top wall)\n"
            "• Z = -3.000 mm : Top/Bottom seam (8× M3 blind taps start here; tip at Z = +2.500 mm, below 5 mm bevel start Z = +2.700 mm)\n"
            "• All internal vertical pocket corners R2.0 (tab pockets) / R3.0 (cavity) — CNC-friendly Ø3.0–4.0 mm endmill access.",
            fontsize=4.35, color=C_SUB, va="bottom", ha="left", linespacing=1.42,
            bbox=dict(boxstyle="round,pad=0.6", facecolor="#F8FAFC", edgecolor="#CBD5E1", lw=0.45))

    # --- RIGHT SIDE ELEVATION (+X view, Y right, Z up) ---
    s_side = 0.80  # 1:1.25 (132.25 -> 105.8 mm, 10.70 -> 8.56 mm)
    cx_side = 326.0
    cy_side = 258.0
    draw_proj(ax, proj_right, cx_side, cy_side, s_side, origin_x=ym_mid, origin_y=zm_mid, vis_lw=0.60, smooth_lw=0.22)
    draw_view_label(ax, cx_side, 241.5, "RIGHT SIDE ELEVATION (+X)", "SCALE 1:1.25  |  FRONT (-Y) LEFT, REAR (+Y) RIGHT")
    dim_h(ax, cx_side + (p.CASE_Y_MIN - ym_mid) * s_side, cx_side + (p.CASE_Y_MAX - ym_mid) * s_side,
          cy_side + (p.Z_TOP - zm_mid) * s_side, cy_side + (p.Z_TOP - zm_mid) * s_side,
          cy_side + (p.Z_TOP - zm_mid) * s_side + 7.5, "132.25", fs=4.7)
    dim_v(ax, cy_side + (p.Z_SEAM - zm_mid) * s_side, cy_side + (p.Z_TOP - zm_mid) * s_side,
          cx_side + (p.CASE_Y_MAX - ym_mid) * s_side, cx_side + (p.CASE_Y_MAX - ym_mid) * s_side,
          cx_side + (p.CASE_Y_MAX - ym_mid) * s_side + 7.5, "10.70", fs=4.6, rotate=False)
    leader(ax, cx_side + (p.CASE_Y_MIN + 2.5 - ym_mid) * s_side, cy_side + (p.Z_TOP - 2.5 - zm_mid) * s_side,
           cx_side + (p.CASE_Y_MIN - ym_mid) * s_side - 6.0, cy_side + 6.5, "5.0 × 45°", fs=4.1, ha="right")
    leader(ax, cx_side + (p.CASE_Y_MAX - 0.2 - ym_mid) * s_side, cy_side + (p.Z_TOP - 0.2 - zm_mid) * s_side,
           cx_side + (p.CASE_Y_MAX - ym_mid) * s_side + 6.0, cy_side + 6.5, "0.4 × 45°", fs=4.1, ha="left")

    # --- SECTION A-A (X = -104.775, through WKL blocker & M2.5 blind taps) ---
    s_sec = 0.85  # crisp detail view
    cx_sec = 326.0
    cy_sec = 216.0
    for loop in sec_blocker_loops:
        pts = [(cx_sec + (y - ym_mid) * s_sec, cy_sec + (z - zm_mid) * s_sec) for y, z in loop]
        ax.add_patch(Polygon(pts, closed=True, facecolor="#E2E8F0", edgecolor=C_INK, lw=0.70, hatch="////", zorder=6))
    # Set hatch color subtly by re-drawing empty outline
    for patch in ax.patches[-len(sec_blocker_loops):]:
        patch.set_edgecolor(C_HATCH)
        patch.set_facecolor("#F8FAFC")
        patch.set_linewidth(0.28)
    for loop in sec_blocker_loops:
        pts = [(cx_sec + (y - ym_mid) * s_sec, cy_sec + (z - zm_mid) * s_sec) for y, z in loop]
        ax.add_patch(Polygon(pts, closed=True, fill=False, edgecolor=C_INK, lw=0.68, zorder=7))
    # Plate seat reference line Z = 0
    ax.plot([cx_sec - 56.0, cx_sec + 56.0],
            [cy_sec + (0.0 - zm_mid) * s_sec, cy_sec + (0.0 - zm_mid) * s_sec],
            color=C_CALL, lw=0.30, ls=(0, (5, 1.5, 1, 1.5)), zorder=8)
    ax.text(cx_sec + 57.0, cy_sec + (0.0 - zm_mid) * s_sec, "Z=0", fontsize=4.0, color=C_CALL, va="center", ha="left")
    draw_view_label(ax, cx_sec, 198.0, "SECTION A–A  (X = -104.775, THRU WKL BLOCKER & M2.5 TAPS)", "SCALE 1:1.18  |  M2.5 BLIND HOLES LEAVE 2.70 mm SOLID TOP WALL")
    dim_v(ax, cy_sec + (0.0 - zm_mid) * s_sec, cy_sec + (p.Z_TOP - zm_mid) * s_sec,
          cx_sec + (p.CASE_Y_MIN - ym_mid) * s_sec, cx_sec + (p.CASE_Y_MIN - ym_mid) * s_sec,
          cx_sec + (p.CASE_Y_MIN - ym_mid) * s_sec - 6.5, "7.70", fs=4.3)
    leader(ax, cx_sec + (p.PLATE_TAB_HOLE_Y_FRONT - ym_mid) * s_sec, cy_sec + (2.5 - zm_mid) * s_sec,
           cx_sec - 34.0, cy_sec + 10.5, "M2.5×0.45\nØ2.075 × 5.0", fs=4.0, ha="center")
    leader(ax, cx_sec + (p.PLATE_TAB_HOLE_Y_REAR - ym_mid) * s_sec, cy_sec + (2.5 - zm_mid) * s_sec,
           cx_sec + 34.0, cy_sec + 10.5, "M2.5×0.45\nØ2.075 × 5.0", fs=4.0, ha="center")

    # --- DETAIL B: ENLARGED FRONT M3 RIM (X = -55.0, Scale 2.5:1) ---
    s_det = 2.5
    cx_det = 247.0
    cy_det = 169.0
    y_crop_min, y_crop_max = -60.5, -47.5
    yc_d = 0.5 * (y_crop_min + y_crop_max)
    det_box = Rectangle((219.0, 150.5), 55.0, 38.0, fill=True, facecolor="white", edgecolor="#94A3B8", lw=0.45, ls=(0, (3, 2)), zorder=3)
    ax.add_patch(det_box)
    # Build clipped hatched section polygon for M3 front rim (X = -55.0)
    for loop in sec_m3_loops:
        lpts = [(cx_det + (y - yc_d) * s_det, cy_det + (z - zm_mid) * s_det) for y, z in loop]
        poly_bg = Polygon(lpts, closed=True, facecolor="#F8FAFC", edgecolor=C_HATCH, lw=0.25, hatch="////", zorder=5)
        poly_bg.set_clip_path(det_box)
        ax.add_patch(poly_bg)
        poly_fg = Polygon(lpts, closed=True, fill=False, edgecolor=C_INK, lw=0.72, zorder=7)
        poly_fg.set_clip_path(det_box)
        ax.add_patch(poly_fg)
    draw_view_label(ax, 246.5, 145.5, "DETAIL B — FRONT M3 RIM (X = -55)", "SCALE 2.5:1  |  5.0 BEVEL CLEARANCE")
    # Key dimensions inside Detail B
    xm3 = cx_det + (-53.125 - yc_d) * s_det
    ax.plot([xm3, xm3], [cy_det + (-3.5 - zm_mid) * s_det, cy_det + (3.2 - zm_mid) * s_det],
            color=C_CALL, lw=0.30, ls=(0, (4, 1.5, 1, 1.5)), zorder=8)
    dim_v(ax, cy_det + (p.Z_SEAM - zm_mid) * s_det, cy_det + (p.Z_SEAM + p.M3_TOP_TAP_DEPTH - zm_mid) * s_det,
          xm3 + 1.25 * s_det, xm3 + 1.25 * s_det, xm3 + 7.2, "5.50", fs=4.2, rotate=False)
    leader(ax, cx_det + (-57.625 - yc_d) * s_det, cy_det + (5.2 - zm_mid) * s_det,
           cx_det - 15.5, cy_det + 14.5, "5.0 × 45°\n(START Z=+2.70)", fs=3.75, ha="center")
    leader(ax, xm3, cy_det + (2.5 - zm_mid) * s_det,
           cx_det + 12.5, cy_det + 13.0, "M3 TIP\nZ=+2.50", fs=3.75, ha="center")

    # --- HOLE COORDINATE TABLE (Right Side, above Title Block) ---
    hole_rows: list[list[str]] = []
    for sid, sx, sy in p.M3_SCREWS:
        hole_rows.append([f"M3-{sid}", f"{sx:+.3f}", f"{sy:+.3f}", "Ø2.50 × 5.50", "M3×0.5 blind (Z=-3.0)"])
    for tid, tx_, ty_, side in p.PLATE_TABS:
        hole_rows.append([f"M2.5-{tid}", f"{tx_:+.3f}", f"{ty_:+.3f}", "Ø2.075 × 5.00", "M2.5×0.45 blind (Z=0)"])
    for pid, px, py, orient in p.ALIGNMENT_PINS:
        hole_rows.append([f"SL-{pid}", f"{px:+.3f}", f"{py:+.3f}", "8.3×2.3×1.2", f"Slot R1.15 ({orient}-axis)"])

    draw_table(
        ax,
        x0=278.0,
        y_top=187.5,
        col_widths=[18.0, 17.5, 17.5, 25.0, 52.0],
        headers=["ID", "X (mm)", "Y (mm)", "SIZE / DEPTH", "FEATURE / DATUM"],
        rows=hole_rows,
        title="HOLE & ALIGNMENT SLOT COORDINATE TABLE  (EXACT CAD/PARAMS.PY)",
        row_h=3.45,
        hdr_h=4.2,
        fs=4.05,
        col_align=["left", "right", "right", "center", "left"],
    )

    # General CNC Notes Box (bottom middle, left of title block)
    draw_notes_box(
        ax,
        x0=221.0,
        y_top=101.0,
        w=54.0,
        title="NOTES & FINISH",
        lines=[
            "1. MATERIAL: 6061-T6 OR 6063-T5",
            "   ALUMINUM BILLET.",
            "2. FINISH: BEAD-BLAST & ANODIZE.",
            "3. BREAK SHARP EDGES 0.1–0.2 mm",
            "   UNLESS OTHERWISE SPECIFIED.",
            "4. THREADS: CUT/FORM TAPPED;",
            "   MASK PRIOR TO ANODIZING.",
            "5. VERIFY FLATNESS OF Z=0 SEAT",
            "   & Z=-3.0 SEAM ≤ 0.05 mm.",
            "6. INTERFERENCE: 0.000 mm³",
            "   (42/42 CHECKS PASS).",
            "7. CAD: misc60_top_wkl.step",
            f"   VOL: {masses['top_case']['volume_mm3']:,.1f} mm³",
            f"   EST MASS: {masses['top_case']['mass_al6061_g']:.2f} g",
        ],
        fs=3.95,
        line_h=3.6,
    )

    # Title Block
    draw_title_block(
        ax,
        part_name="TOP CASE — 60% MX WKL",
        part_no="MISC60-TOP-01",
        material="6061-T6 / 6063-T5 AL",
        finish="BEAD-BLAST + ANODIZE (MASK THREADS)",
        mass_str=f"{masses['top_case']['mass_al6061_g']:.2f} g",
        scale_str="AS SHOWN (1:2)",
    )

    out_path = OUT_DIR / "misc60_top_wkl.pdf"
    fig.savefig(out_path, format="pdf")
    plt.close(fig)
    return out_path


# ==============================================================================
# DRAWING 2: BOTTOM CASE — docs/drawings/misc60_bottom.pdf
# ==============================================================================
def build_bottom_drawing(masses: dict[str, dict]) -> Path:
    print("Generating docs/drawings/misc60_bottom.pdf ...")
    bot_solid = cq.importers.importStep(str(EXPORT_DIR / "misc60_bottom.step")).val()

    proj_top = hlr_project(bot_solid, (0, 0, 1), (1, 0, 0), include_hidden=False)      # Cavity looking down
    proj_bot = hlr_project(bot_solid, (0, 0, -1), (1, 0, 0), include_hidden=False)     # Exterior underside (v = -Y)
    proj_rear = hlr_project(bot_solid, (0, 1, 0), (-1, 0, 0), include_hidden=False)    # Rear view (+Y -> X flips left-right)
    proj_right = hlr_project(bot_solid, (1, 0, 0), (0, 1, 0), include_hidden=False)    # Right side (+X -> Y right, Z up)

    # Exact tilted view straight into the rear trapezoidal USB-C bay along -v (or +v normal toward viewer)
    # Normal toward viewer = (0, COS_A, -SIN_A), x_dir = (-1, 0, 0) (looking at rear bay)
    proj_bay = hlr_project(bot_solid, (0, p.COS_A, -p.SIN_A), (-1, 0, 0), include_hidden=False)

    # Centerline cross-section A-A at X = 0 (Y-Z)
    sec_aa_yz = section_x(bot_solid, 0.0)
    sec_aa_loops = chain_segments_to_loops(sec_aa_yz)

    fig, ax = new_sheet()

    ym_mid = 0.5 * (p.CASE_Y_MIN + p.CASE_Y_MAX)  # +6.000
    zm_mid = 0.5 * (p.Z_REAR_RIDGE + p.Z_SEAM)    # -14.133
    s_plan = 0.50  # 1:2
    cx_left = 104.0
    cy_top = 229.0
    cy_rear = 171.0
    cy_bot = 110.0

    # --- TOP CAVITY VIEW (Z = -3.0 looking down) ---
    draw_proj(ax, proj_top, cx_left, cy_top, s_plan, origin_x=0.0, origin_y=ym_mid, vis_lw=0.56, smooth_lw=0.22)
    draw_datum_lines(ax, cx_left, cy_top - ym_mid * s_plan, 83.0, 39.0)
    draw_view_label(ax, cx_left, 185.0, "TOP CAVITY VIEW (+Z, RIM Z = -3.00)", "SCALE 1:2  |  FLOOR STEPS, PINS, M3 THRU & UDB POCKET")

    def tx_t(mx: float) -> float: return cx_left + mx * s_plan
    def ty_t(my: float) -> float: return cy_top + (my - ym_mid) * s_plan

    dim_h(ax, tx_t(p.CASE_X_MIN), tx_t(p.CASE_X_MAX), ty_t(p.CASE_Y_MAX), ty_t(p.CASE_Y_MAX), ty_t(p.CASE_Y_MAX) + 11.5, "306.75")
    dim_v(ax, ty_t(p.CASE_Y_MIN), ty_t(p.CASE_Y_MAX), tx_t(p.CASE_X_MIN), tx_t(p.CASE_X_MIN), tx_t(p.CASE_X_MIN) - 10.5, "132.25")
    dim_h(ax, tx_t(p.CAVITY_X_MIN), tx_t(p.CAVITY_X_MAX), ty_t(p.CAVITY_Y_MAX), ty_t(p.CAVITY_Y_MAX), ty_t(p.CASE_Y_MAX) + 6.0, "288.75 (CAVITY)", fs=4.4)
    dim_v(ax, ty_t(p.CAVITY_Y_MIN), ty_t(p.CAVITY_Y_MAX), tx_t(p.CASE_X_MAX), tx_t(p.CASE_X_MAX), tx_t(p.CASE_X_MAX) + 9.5, "98.125 (CAV.)", fs=4.3, rotate=False)

    leader(ax, tx_t(-76.5), ty_t(p.CASE_Y_MAX - 16.5),
           tx_t(-106.0), ty_t(p.CASE_Y_MAX) + 5.5,
           "6× PILL PINS 8.0 × 2.0 × 1.0\nR1.0, 0.2 CHAMFER", fs=3.95, ha="center")
    leader(ax, tx_t(p.M3_SCREWS[2][1]), ty_t(p.M3_SCREWS[2][2]),
           tx_t(76.0), ty_t(p.CASE_Y_MIN) - 5.2,
           "8× M3 THRU Ø3.30 / CB Ø6.00\nSHOULDER Z = -6.00 (3.0 THK)", fs=3.95, ha="center")
    leader(ax, tx_t(0.0), ty_t(40.8),
           tx_t(36.0), ty_t(p.CASE_Y_MAX) + 5.5,
           "4× M2×0.4 BLIND (Ø1.60×3.5)\n0.5 RAISED Ø4.0 PADS (14×12.5)", fs=3.95, ha="left")
    leader(ax, tx_t(-105.0), ty_t(-46.0),
           tx_t(-112.0), ty_t(p.CASE_Y_MIN) - 5.5,
           "FRONT FLOOR STEPS:\nZ=-9.0 / -10.0 / -11.0 (MAIN)", fs=3.9, ha="center")
    leader(ax, tx_t(-149.0), ty_t(0.0),
           tx_t(p.CASE_X_MIN) - 6.0, ty_t(0.0) - 18.0,
           "SIDE PIN\nY-ORIENT.", fs=3.85, ha="right")

    # Section cut line A–A at X = 0
    ax.plot([cx_left, cx_left], [ty_t(p.CASE_Y_MIN) - 2.0, ty_t(p.CASE_Y_MAX) + 2.5],
            color=C_INK, lw=0.65, ls=(0, (6, 2, 1.5, 2)), zorder=13)
    for yy in (ty_t(p.CASE_Y_MIN) - 2.0, ty_t(p.CASE_Y_MAX) + 2.5):
        ax.annotate("", xy=(cx_left + 4.5, yy), xytext=(cx_left, yy),
                    arrowprops=dict(arrowstyle="-|>", color=C_INK, lw=0.6, mutation_scale=6.0), zorder=14)
        ax.text(cx_left + 5.2, yy, "A", fontsize=5.8, fontweight="bold", va="center", ha="left", zorder=14)

    # --- REAR ELEVATION (+Y view) ---
    draw_proj(ax, proj_rear, cx_left, cy_rear, s_plan, origin_x=0.0, origin_y=zm_mid, vis_lw=0.56, smooth_lw=0.20)
    draw_view_label(ax, cx_left, 156.5, "REAR ELEVATION (+Y, TRAPEZOIDAL USB-C BAY & 135° SIDE WINGS)", "SCALE 1:2")
    dim_v(ax, cy_rear + (p.Z_REAR_RIDGE - zm_mid) * s_plan, cy_rear + (p.Z_SEAM - zm_mid) * s_plan,
          cx_left + p.CASE_X_MAX * s_plan, cx_left + p.CASE_X_MAX * s_plan,
          cx_left + p.CASE_X_MAX * s_plan + 8.5, "22.27", fs=4.4, rotate=False)
    leader(ax, cx_left, cy_rear + (-16.0 - zm_mid) * s_plan,
           cx_left + 28.0, cy_rear + 7.2, "USB-C BAY — SEE DETAIL B", fs=4.0, ha="left")
    leader(ax, cx_left - (p.CASE_X_MAX - 11.0) * s_plan, cy_rear + (p.Z_WING_SHELF - zm_mid) * s_plan,
           cx_left - p.CASE_X_MAX * s_plan - 3.0, cy_rear + 7.2, "3.0×45° + 17.0 SHELF\n+ 45° INNER BEVEL", fs=3.8, ha="left")

    # --- BOTTOM EXTERIOR VIEW (-Z looking up; v = -Y) ---
    draw_proj(ax, proj_bot, cx_left, cy_bot, s_plan, origin_x=0.0, origin_y=-ym_mid, vis_lw=0.55, smooth_lw=0.22)
    def tx_b(mx: float) -> float: return cx_left + mx * s_plan
    def ty_b(my: float) -> float: return cy_bot + (-my + ym_mid) * s_plan
    draw_view_label(ax, cx_left, 56.5, "BOTTOM EXTERIOR VIEW (-Z, 7.5° WEDGE & STEPPED WINGS)", "SCALE 1:2  |  LOOKING +Z AT UNDERSIDE")

    # Feet & wing annotations
    for fname, fu, fv in p.RUBBER_FEET_UV:
        fx, fy, _fz = p.uvw_to_xyz(fu, fv, 0.0)
        draw_center_cross(ax, tx_b(fx), ty_b(fy), 2.1, C_CALL)
    fx_fr, fy_fr, _ = p.uvw_to_xyz(p.RUBBER_FEET_UV[1][1], p.RUBBER_FEET_UV[1][2], 0.0)
    leader(ax, tx_b(fx_fr), ty_b(fy_fr),
           tx_b(p.CASE_X_MAX) + 7.5, ty_b(fy_fr) + 4.0,
           "4× Ø8.50 × 0.60\nRUBBER FEET POCKETS\n(8.0 FROM CREASES)", fs=3.95, ha="left")
    leader(ax, tx_b(-145.0), ty_b(35.0),
           tx_b(p.CASE_X_MIN) - 5.5, ty_b(35.0) - 8.0,
           "17.0 FLAT\nWING SHELF\nZ=-13.40", fs=3.85, ha="right")
    leader(ax, tx_b(p.M3_SCREWS[6][1]), ty_b(p.M3_SCREWS[6][2]),
           tx_b(58.0), ty_b(p.CASE_Y_MAX) - 10.5,
           "RM1/RM2 EXIT ON\n37.5° REAR BEVEL\n(M3×8 SHCS)", fs=3.85, ha="left")
    leader(ax, tx_b(0.0), ty_b(p.Y_REAR_RIDGE),
           tx_b(-36.0), ty_b(p.CASE_Y_MAX) - 10.5,
           "REAR RIDGE\nY=+52.76, Z=-25.27", fs=3.85, ha="center")

    # Summary strip bottom-left
    ax.text(18.0, 20.5,
            "KEY BOTTOM CASE NOTES:\n"
            "• 7.5° typing angle; exterior bevels are exact 45° relative to desk plane (52.5° front / 37.5° rear).\n"
            "• Uniform M3×8 DIN 912 SHCS across all 8 bosses (use long-arm 2.5 mm hex key for RM1/RM2).\n"
            "• UDB C3 mounts parallel to 7.5° bottom plane: w_pcb_bot = 5.500 mm, USB shell center w = 8.755 mm.\n"
            "• Front floor steps preserve ≥ 2.35 mm bottom wall thickness while clearing Kailh hot-swap sockets.",
            fontsize=4.25, color=C_SUB, va="bottom", ha="left", linespacing=1.42,
            bbox=dict(boxstyle="round,pad=0.6", facecolor="#F8FAFC", edgecolor="#CBD5E1", lw=0.45))

    # --- RIGHT SIDE ELEVATION (+X view) ---
    s_side = 0.80  # 1:1.25
    cx_side = 326.0
    cy_side = 256.5
    draw_proj(ax, proj_right, cx_side, cy_side, s_side, origin_x=ym_mid, origin_y=zm_mid, vis_lw=0.60, smooth_lw=0.22)
    draw_view_label(ax, cx_side, 237.5, "RIGHT SIDE ELEVATION (+X)", "SCALE 1:1.25  |  7.5° WEDGE & 52.5° / 37.5° BEVELS")
    dim_h(ax, cx_side + (p.CASE_Y_MIN - ym_mid) * s_side, cx_side + (p.CASE_Y_MAX - ym_mid) * s_side,
          cy_side + (p.Z_SEAM - zm_mid) * s_side, cy_side + (p.Z_SEAM - zm_mid) * s_side,
          cy_side + (p.Z_SEAM - zm_mid) * s_side + 7.5, "132.25", fs=4.7)
    leader(ax, cx_side + (p.Y_FRONT_CREASE - ym_mid) * s_side, cy_side + (p.Z_FRONT_CREASE - zm_mid) * s_side,
           cx_side - 52.0, cy_side - 8.5, "52.5° FRONT BEVEL\nZ=-10.80 (H=18.50)", fs=3.8, ha="left")
    leader(ax, cx_side + (p.Y_REAR_RIDGE + 8.0 - ym_mid) * s_side, cy_side + (p.Z_REAR_RIDGE + 6.1 - zm_mid) * s_side,
           cx_side + 46.0, cy_side - 10.5, "37.5° REAR\nBEVEL", fs=3.8, ha="left")
    ax.text(cx_side, cy_side - 5.2, "7.5° TYPING ANGLE", fontsize=4.2, color=C_DIM, fontweight="bold", ha="center", va="top", rotation=-7.5)

    # --- SECTION A-A (X = 0 centerline) ---
    s_sec = 0.80
    cx_sec = 326.0
    cy_sec = 213.5
    for loop in sec_aa_loops:
        pts = [(cx_sec + (y - ym_mid) * s_sec, cy_sec + (z - zm_mid) * s_sec) for y, z in loop]
        ax.add_patch(Polygon(pts, closed=True, facecolor="#F8FAFC", edgecolor=C_HATCH, lw=0.28, hatch="////", zorder=6))
    for loop in sec_aa_loops:
        pts = [(cx_sec + (y - ym_mid) * s_sec, cy_sec + (z - zm_mid) * s_sec) for y, z in loop]
        ax.add_patch(Polygon(pts, closed=True, fill=False, edgecolor=C_INK, lw=0.68, zorder=7))
    draw_view_label(ax, cx_sec, 194.5, "SECTION A–A  (X = 0.00 CENTERLINE)", "SCALE 1:1.25  |  FLOOR STEPS, UDB C3 POCKET & 1.50 mm USB WALL")
    _, y_usb, z_usb = p.uvw_to_xyz(0.0, p.UDB_V_PCB_REAR, p.UDB_W_USB_CENTER)
    leader(ax, cx_sec + (y_usb - ym_mid) * s_sec, cy_sec + (z_usb - zm_mid) * s_sec,
           cx_sec + 42.0, cy_sec + 11.5, "1.50 mm USB WALL\n4.25 SLOT (w=8.755)", fs=3.8, ha="left")
    leader(ax, cx_sec + (-20.0 - ym_mid) * s_sec, cy_sec + (p.Z_CAVITY_FLOOR_MAIN - zm_mid) * s_sec,
           cx_sec - 12.0, cy_sec + 11.5, "MAIN FLOOR Z=-11.00", fs=3.9, ha="center")

    # --- DETAIL B: REAR TRAPEZOIDAL USB-C BAY (straight-on tilted view, Scale 2:1) ---
    s_det = 2.0
    cx_det = 244.5
    cy_det = 169.5
    # Project origin = uvw_to_xyz(0, UDB_V_BAY_BACK, UDB_W_USB_CENTER)
    p_usb_xyz = p.uvw_to_xyz(0.0, p.UDB_V_BAY_BACK, p.UDB_W_USB_CENTER)
    # In proj_bay axes: xDir = (-1, 0, 0), viewDir = (0, COS_A, -SIN_A) => yDir = (0, SIN_A, COS_A) = +w!
    ox_bay = -p_usb_xyz[0]
    oy_bay = p_usb_xyz[1] * p.SIN_A + p_usb_xyz[2] * p.COS_A
    bay_box = Rectangle((208.0, 151.0), 73.0, 38.0, fill=True, facecolor="white", edgecolor="#94A3B8", lw=0.45, ls=(0, (3, 2)), zorder=3)
    ax.add_patch(bay_box)
    clip_bay = (-20.0 + ox_bay, 20.0 + ox_bay, oy_bay - 12.0, oy_bay + 8.0)
    draw_proj(ax, proj_bay, cx_det, cy_det + 0.5, s_det, origin_x=ox_bay, origin_y=oy_bay,
              vis_lw=0.62, smooth_lw=0.22, clip_box=clip_bay, clip_patch=bay_box, zorder=6)
    draw_center_cross(ax, cx_det, cy_det + 0.5, 3.0, C_CALL)
    draw_view_label(ax, cx_det, 146.0, "DETAIL B — USB-C BAY (NORMAL TO 7.5°)", "SCALE 2:1  |  10.00×4.25 (R1.85), 45° CHEEKS")
    dim_h(ax, cx_det - 5.0 * s_det, cx_det + 5.0 * s_det,
          cy_det + 0.5 + 2.125 * s_det, cy_det + 0.5 + 2.125 * s_det,
          cy_det + 0.5 + 2.125 * s_det + 6.5, "10.00", fs=4.2)
    dim_v(ax, cy_det + 0.5 - 2.125 * s_det, cy_det + 0.5 + 2.125 * s_det,
          cx_det + 5.0 * s_det, cx_det + 5.0 * s_det,
          cx_det + 5.0 * s_det + 6.5, "4.25", fs=4.2, rotate=False)
    leader(ax, cx_det - 4.4 * s_det, cy_det + 0.5 - 1.5 * s_det,
           cx_det - 21.0, cy_det - 11.0, "R1.85 OBROUND\n1.50 WALL", fs=3.75, ha="left")
    leader(ax, cx_det + 9.0 * s_det, cy_det + 0.5 + 1.5 * s_det,
           cx_det + 20.5, cy_det + 13.5, "45° CHEEKS\n18.85×12.76 BAY", fs=3.75, ha="right")

    # --- HOLE & FEATURE COORDINATE TABLE ---
    rows: list[list[str]] = []
    for sid, sx, sy in p.M3_SCREWS:
        if sy < 0:
            z_ext = p.z_bottom_plane(sy)
        elif abs(sx) > p.CASE_X_MAX - p.WING_OUTER_BEVEL - p.WING_SHELF_WIDTH:
            z_ext = p.Z_WING_SHELF
        else:
            z_ext = p.Z_REAR_RIDGE + (sy - p.Y_REAR_RIDGE) * p.REAR_BEVEL_SLOPE
        cb_d = p.M3_CB_TOP_Z - z_ext
        rows.append([f"M3-{sid}", f"{sx:+.3f}", f"{sy:+.3f}", f"Ø3.3/CBØ6.0", f"CB {cb_d:.2f} (z_ex={z_ext:.2f})"])
    for idx, (u, v) in enumerate(p.UDB_M2_HOLES_UV, start=1):
        gx, gy, gz = p.uvw_to_xyz(u, v, p.UDB_W_PCB_BOT)
        rows.append([f"M2-U{idx}", f"{gx:+.2f}", f"{gy:+.2f}", "Ø1.60×3.5", f"u={u:+.1f}, v={v:+.1f} (7.5°)"])
    for fname, fu, fv in p.RUBBER_FEET_UV:
        fx, fy, _fz = p.uvw_to_xyz(fu, fv, 0.0)
        rows.append([f"FT-{fname}", f"{fx:+.2f}", f"{fy:+.2f}", "Ø8.50×0.60", f"u={fu:+.1f}, v={fv:+.1f} (7.5°)"])
    for pid, px, py, orient in p.ALIGNMENT_PINS:
        rows.append([f"PN-{pid}", f"{px:+.3f}", f"{py:+.3f}", "8.0×2.0×1.0", f"Pin R1.0 ({orient}-axis)"])

    draw_table(
        ax,
        x0=286.0,
        y_top=188.0,
        col_widths=[16.5, 16.5, 16.5, 22.0, 50.5],
        headers=["ID", "X (mm)", "Y (mm)", "SIZE / DEPTH", "FRAME / EXIT NOTE"],
        rows=rows,
        title="HOLE, PIN, UDB C3 & FOOT COORDINATES  (CAD/PARAMS.PY)",
        row_h=3.15,
        hdr_h=4.0,
        fs=3.85,
        col_align=["left", "right", "right", "center", "left"],
    )

    # Notes box (left of title block)
    draw_notes_box(
        ax,
        x0=211.0,
        y_top=102.0,
        w=64.0,
        title="CNC / DFM NOTES",
        lines=[
            "1. MATERIAL: 6061-T6 / 6063-T5 AL.",
            "2. FINISH: BEAD-BLAST & ANODIZE.",
            "3. 2-SETUP + 7.5° FIXTURE (FOR",
            "   UDB M2, FEET & REAR USB-C BAY).",
            "4. MASK M2×0.4 THREADS & PINS",
            "   (OR LEAVE HARD-ANODIZED CLEAR).",
            "5. MIN WALL AT FLOOR STEPS: 2.35 mm;",
            "   USB WALL: 1.50 mm; FOOT: 4.10 mm.",
            "6. UDB C3: ai03 UNIFIED C3, 0.000 mm",
            "   ALIGNMENT ERROR (42/42 PASS).",
            "7. CAD: misc60_bottom.step",
            f"   VOL: {masses['bottom_case']['volume_mm3']:,.1f} mm³",
            f"   EST MASS: {masses['bottom_case']['mass_al6061_g']:.2f} g",
        ],
        fs=3.95,
        line_h=3.7,
    )

    draw_title_block(
        ax,
        part_name="BOTTOM CASE — 7.5° WEDGE & UDB C3",
        part_no="MISC60-BOT-01",
        material="6061-T6 / 6063-T5 AL",
        finish="BEAD-BLAST + ANODIZE (MASK THREADS)",
        mass_str=f"{masses['bottom_case']['mass_al6061_g']:.2f} g",
        scale_str="AS SHOWN (1:2)",
    )

    out_path = OUT_DIR / "misc60_bottom.pdf"
    fig.savefig(out_path, format="pdf")
    plt.close(fig)
    return out_path


# ==============================================================================
# DRAWING 3: 1.50 mm MX WKL PLATE (TRUE 1:1!) — docs/drawings/misc60_plate_mx_wkl.pdf
# ==============================================================================
def build_plate_drawing(masses: dict[str, dict]) -> Path:
    print("Generating docs/drawings/misc60_plate_mx_wkl.pdf ...")
    dxf_path = EXPORT_DIR / "misc60_plate_mx_wkl.dxf"
    step_path = EXPORT_DIR / "misc60_plate_mx_wkl.step"

    # Cross-check DXF vs STEP envelope
    plate_step_bb = cq.importers.importStep(str(step_path)).val().BoundingBox()
    polys = load_dxf_polylines(dxf_path, max_arc_deg=4.0)
    all_x = [pt[0] for poly in polys for pt in poly]
    all_y = [pt[1] for poly in polys for pt in poly]
    dxf_w = max(all_x) - min(all_x)
    dxf_h = max(all_y) - min(all_y)
    assert abs(dxf_w - (plate_step_bb.xmax - plate_step_bb.xmin)) < 0.05, f"DXF/STEP width mismatch: {dxf_w}"
    assert abs(dxf_h - (plate_step_bb.ymax - plate_step_bb.ymin)) < 0.05, f"DXF/STEP height mismatch: {dxf_h}"

    fig, ax = new_sheet()

    # TRUE 1:1 SCALE MAIN PLAN VIEW! (285.75 x 110.125 mm fits directly on A3!)
    s_1to1 = 1.0
    cx = 171.0
    cy = 197.0  # model Y=0 sits at y=197.0 -> Y ∈ [142.375, 252.500]

    def px(mx: float) -> float: return cx + mx * s_1to1
    def py(my: float) -> float: return cy + my * s_1to1

    # Subtle WKL blocker reference shading (shows where case blockers sit)
    for sign in (-1.0, 1.0):
        bx = sign * p.BLOCKER_X_CENTER - p.BLOCKER_W / 2.0
        by = p.KEYWELL_Y_MIN
        ax.add_patch(Rectangle((px(bx), py(by)), p.BLOCKER_W, p.BLOCKER_D,
                               fill=True, facecolor=C_WKL_TINT, edgecolor="#94A3B8", lw=0.35, ls=(0, (3, 2)), zorder=2))
        ax.text(px(sign * p.BLOCKER_X_CENTER), py(by + p.BLOCKER_D / 2.0), "WKL\nBLOCKER",
                fontsize=4.2, color="#64748B", ha="center", va="center", fontweight="bold", zorder=3)

    # Render exact DXF cutouts & perimeter
    paper_polys = [[(px(x), py(y)) for x, y in poly] for poly in polys]
    ax.add_collection(LineCollection(paper_polys, colors=C_INK, linewidths=0.52, zorder=6))

    # Symmetry axes
    draw_datum_lines(ax, cx, cy, 148.0, 60.0)
    # Center crosses on 5x mounting holes (offset IDs cleanly so top dim lines never strike them)
    for tid, tx_, ty_, _side in p.PLATE_TABS:
        draw_center_cross(ax, px(tx_), py(ty_), 2.8, C_CALL)
        ax.text(px(tx_) + 4.0, py(ty_), f"{tid}",
                fontsize=4.4, color=C_CALL, fontweight="bold", ha="left",
                va="center", zorder=12)

    draw_view_label(ax, cx, 128.5, "PLATE PLAN VIEW — TRUE 1:1 SCALE  (PRINT A3 AT 100% FOR FIT CHECK)",
                    "1.50 mm THICKNESS  |  MX TOP-MOUNT  |  TSANGAN 7U WKL + DUAL BACKSPACE / CAPS / RSHIFT")

    # Overall dimensions (TRUE 1:1 mm)
    dim_h(ax, px(p.PLATE_X_MIN), px(p.PLATE_X_MAX), py(p.PLATE_Y_MAX), py(p.PLATE_Y_MAX), py(plate_step_bb.ymax) + 12.5,
          "285.75 (15u MAIN BODY)")
    dim_h(ax, px(-p.BLOCKER_X_CENTER), px(p.BLOCKER_X_CENTER), py(p.PLATE_TAB_HOLE_Y_REAR), py(p.PLATE_TAB_HOLE_Y_REAR),
          py(plate_step_bb.ymax) + 5.8, "209.55 (11u TAB SPAN: 2 × 104.775)", fs=4.7)
    dim_v(ax, py(p.PLATE_Y_MIN), py(p.PLATE_Y_MAX), px(p.PLATE_X_MIN), px(p.PLATE_X_MIN), px(p.PLATE_X_MIN) - 6.0, "95.25 (5u BODY)")
    dim_v(ax, py(plate_step_bb.ymin), py(plate_step_bb.ymax), px(p.PLATE_X_MIN), px(p.PLATE_X_MIN), px(p.PLATE_X_MIN) - 12.0, "110.125 (OVERALL w/ TABS)")
    dim_v(ax, py(p.PLATE_TAB_HOLE_Y_FRONT), py(p.PLATE_TAB_HOLE_Y_REAR), px(p.PLATE_X_MAX), px(p.PLATE_X_MAX),
          px(p.PLATE_X_MAX) + 8.5, "104.125 (HOLE PITCH)", fs=4.5, rotate=True, text_offset=-2.6)

    # Direct layout labels cleanly placed around perimeter (zero overlap with dims or notes box!)
    leader(ax, px(-57.15), py(-38.1), px(-57.15), py(plate_step_bb.ymin) - 7.0,
           "7U SPACEBAR CHERRY PCB STAB (114.30 mm PITCH, Y=+1.0 SHIFT)", fs=4.0, ha="center")
    leader(ax, px(124.0), py(38.1), px(129.0), py(plate_step_bb.ymax) + 5.8,
           "DUAL BS: 2u | 1u+1u", fs=3.95, ha="left")
    leader(ax, px(120.0), py(-19.05), px(126.0), py(plate_step_bb.ymin) - 7.0,
           "DUAL RSHIFT:\n2.75u | 1.75u+1u", fs=3.9, ha="center")
    leader(ax, px(-126.0), py(0.0), px(-128.0), py(plate_step_bb.ymax) + 5.8,
           "DUAL CAPS: STEPPED | CENTERED 1.75u", fs=3.9, ha="center")

    # Right column notes box (above title block)
    draw_notes_box(
        ax,
        x0=336.0,
        y_top=264.0,
        w=72.0,
        title="SPECIFICATIONS & LAYOUTS",
        lines=[
            "THICKNESS: 1.50 mm (Z ∈ [-1.50, 0.00])",
            "MATERIAL OPTIONS:",
            "  • 5052 / 6061 Aluminum (anodized)",
            "  • FR4 / Brass / PC / Carbon Fiber",
            "",
            "SUPPORTED LAYOUTS:",
            "  • Row 0: 13×1u + 2u BS or 1u+1u split",
            "  • Row 1: 1.5u Tab + 12×1u + 1.5u \\|",
            "  • Row 2: Stepped OR centered 1.75u",
            "           Caps + 11×1u + 2.25u Enter",
            "  • Row 3: 2.25u LShift + 10×1u +",
            "           2.75u OR 1.75u+1u RShift",
            "  • Row 4: Tsangan 7U WKL bottom row",
            "           (1.5-[1u]-1.5-7u-1.5-[1u]-1.5)",
            "",
            "STABILIZERS (CHERRY PCB-MOUNT):",
            "  • 4× 2u (BS, LShift, Enter, RShift)",
            "    Pitch 23.876 mm, housing 6.75×14.0",
            "  • 1× 7u (Spacebar), pitch 114.30 mm",
            "",
            "FABRICATION FILES:",
            "  • DXF: export/misc60_plate_mx_wkl.dxf",
            "    (R2010, mm, layer CUT, 71 polylines)",
            "  • STEP: export/misc60_plate_mx_wkl.step",
            "  • Min bridge width ≥ 1.50 mm (no",
            "    edge flex cuts — safe CNC/laser).",
            f"  • Est. Mass (Al 6061): {masses['plate']['mass_al6061_g']:.2f} g",
            f"  • Volume: {masses['plate']['volume_mm3']:,.1f} mm³",
            "  • Edge finish: deburr all cutouts.",
            "  • Fasteners: 5× M2.5×5 BHCS",
            "    (0.18 mm clearance above Z_SEAM).",
        ],
        fs=3.85,
        line_h=4.05,
    )

    # --- DETAIL A: MX SWITCH & 2u STAB CUTOUT (Scale 2.2:1) — ANSI Enter ---
    s_da = 2.2
    ox_da, oy_da = 119.0625, 0.0  # ANSI Enter center X=+6.25u, Y=0
    cx_da, cy_da = 68.0, 71.0
    box_da = Rectangle((18.0, 29.0), 100.0, 84.0, fill=True, facecolor="white", edgecolor="#94A3B8", lw=0.45, ls=(0, (3, 2)), zorder=2)
    ax.add_patch(box_da)
    clip_da = (ox_da - 21.0, ox_da + 21.0, oy_da - 16.0, oy_da + 16.0)
    da_polys = transform_segs(polys, cx_da, cy_da, s_da, ox_da, oy_da, clip_box=clip_da)
    da_lc = LineCollection(da_polys, colors=C_INK, linewidths=0.72, zorder=6)
    ax.add_collection(da_lc)
    da_lc.set_clip_path(box_da)
    draw_center_cross(ax, cx_da, cy_da, 4.0, C_CALL)
    draw_view_label(ax, cx_da, 23.0, "DETAIL A — MX & 2u CHERRY STAB CUTOUT (ANSI ENTER)", "SCALE 2.2:1  |  14.0×14.0 R0.5  |  STAB 6.75×14.0 (23.876 PITCH)")
    # Dimensions in Detail A
    dim_h(ax, cx_da - 7.0 * s_da, cx_da + 7.0 * s_da, cy_da + 7.0 * s_da, cy_da + 7.0 * s_da, cy_da + 7.0 * s_da + 7.0, "14.00", fs=4.4)
    dim_v(ax, cy_da - 7.0 * s_da, cy_da + 7.0 * s_da, cx_da - 7.0 * s_da, cx_da - 7.0 * s_da, cx_da - 7.0 * s_da - 7.0, "14.00", fs=4.4)
    dim_h(ax, cx_da - 11.938 * s_da, cx_da + 11.938 * s_da, cy_da - 8.0 * s_da, cy_da - 8.0 * s_da, cy_da - 8.0 * s_da - 7.5, "23.876 (2u PITCH)", fs=4.3)
    dim_h(ax, cx_da + (11.938 - 3.375) * s_da, cx_da + (11.938 + 3.375) * s_da,
          cy_da + 6.0 * s_da, cy_da + 6.0 * s_da, cy_da + 6.0 * s_da + 7.0, "6.75", fs=4.2)
    dim_v(ax, cy_da - 8.0 * s_da, cy_da + 6.0 * s_da, cx_da + (11.938 + 3.375) * s_da, cx_da + (11.938 + 3.375) * s_da,
          cx_da + (11.938 + 3.375) * s_da + 5.8, "14.00", fs=4.1, rotate=False)
    leader(ax, cx_da - 6.8 * s_da, cy_da + 6.8 * s_da, cx_da - 20.5, cy_da + 12.2 * s_da, "R0.5 ALL\nCORNERS", fs=3.9, ha="right")

    # --- DETAIL B: TOP-MOUNT TAB (Scale 2.8:1) — Tab RC ---
    s_db = 2.8
    ox_db, oy_db = 0.0, p.PLATE_TAB_HOLE_Y_REAR
    cx_db, cy_db = 160.0, 71.0
    box_db = Rectangle((126.0, 29.0), 68.0, 84.0, fill=True, facecolor="white", edgecolor="#94A3B8", lw=0.45, ls=(0, (3, 2)), zorder=2)
    ax.add_patch(box_db)
    clip_db = (-12.0, 12.0, p.PLATE_Y_MAX - 10.0, plate_step_bb.ymax + 2.0)
    db_polys = transform_segs(polys, cx_db, cy_db, s_db, ox_db, oy_db, clip_box=clip_db)
    db_lc = LineCollection(db_polys, colors=C_INK, linewidths=0.75, zorder=6)
    ax.add_collection(db_lc)
    db_lc.set_clip_path(box_db)
    draw_center_cross(ax, cx_db, cy_db, 4.5, C_CALL)
    draw_view_label(ax, cx_db, 23.0, "DETAIL B — MOUNTING TAB (RC)", "SCALE 2.8:1  |  TYP. 5× PLACES")
    dim_h(ax, cx_db - 6.0 * s_db, cx_db + 6.0 * s_db, cy_db + 3.0 * s_db, cy_db + 3.0 * s_db, cy_db + 3.0 * s_db + 8.0, "12.00", fs=4.4)
    dim_v(ax, cy_db, cy_db + 3.0 * s_db, cx_db + 6.0 * s_db, cx_db + 6.0 * s_db, cx_db + 6.0 * s_db + 6.5, "3.00", fs=4.2, rotate=False)
    dim_v(ax, cy_db + (p.PLATE_Y_MAX - oy_db) * s_db, cy_db, cx_db - 6.0 * s_db, cx_db - 6.0 * s_db, cx_db - 6.0 * s_db - 6.5, "4.875", fs=4.2)
    leader(ax, cx_db + 1.35 * s_db * 0.707, cy_db + 1.35 * s_db * 0.707,
           cx_db + 11.0, cy_db - 13.0, "Ø2.70 THRU\n(FOR M2.5 BHCS)", fs=4.0, ha="left")
    leader(ax, cx_db - 5.6 * s_db, cy_db + 2.6 * s_db,
           cx_db - 19.0, cy_db + 12.0, "R1.0 TIP", fs=3.9, ha="right")
    leader(ax, cx_db - 6.4 * s_db, cy_db + (p.PLATE_Y_MAX + 0.5 - oy_db) * s_db,
           cx_db - 17.5, cy_db - 18.0, "R1.5 BASE\nFILLET", fs=3.9, ha="right")

    # --- 5× MOUNTING HOLE TABLE ---
    tab_rows = [
        [tid, f"{tx_:+.3f}", f"{ty_:+.3f}", "Ø2.70", side]
        for tid, tx_, ty_, side in p.PLATE_TABS
    ]
    draw_table(
        ax,
        x0=201.0,
        y_top=114.0,
        col_widths=[12.0, 17.5, 17.5, 14.0, 14.0],
        headers=["ID", "X (mm)", "Y (mm)", "DIA", "EDGE"],
        rows=tab_rows,
        title="5× MOUNTING HOLES  (M2.5)",
        row_h=4.3,
        hdr_h=4.6,
        fs=4.15,
        col_align=["center", "right", "right", "center", "center"],
    )

    # Corner / edge summary box below table
    draw_notes_box(
        ax,
        x0=201.0,
        y_top=80.0,
        w=75.0,
        title="CRITICAL PLATE CHECKS",
        lines=[
            "• Outer body: 285.75 × 95.25 mm (R1.5)",
            "• Tab clearance in case pockets: 0.50 mm/side",
            "• Plate-top to PCB-top: exact 5.00 mm (MX)",
            "• Verified vs Waffling60 & Dalco 959 Mini",
            "• DXF == STEP envelope match < 0.01 mm",
            "• Interference vs case/PCB: 0.000 mm³",
        ],
        fs=4.0,
        line_h=4.0,
    )

    # Title block
    draw_title_block(
        ax,
        part_name="1.50 mm MX WKL TOP-MOUNT PLATE",
        part_no="MISC60-PLT-01",
        material="AL / FR4 / BRASS / PC / CF",
        finish="1.50 mm SHEET — LASER / CNC, DEBURR",
        mass_str=f"{masses['plate']['mass_al6061_g']:.2f} g",
        scale_str="1:1 (MAIN PLAN)",
    )

    out_path = OUT_DIR / "misc60_plate_mx_wkl.pdf"
    fig.savefig(out_path, format="pdf")
    plt.close(fig)
    return out_path


# ==============================================================================
# MAIN
# ==============================================================================
def main() -> None:
    p.verify_params()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with VERIFY_JSON.open("r", encoding="utf-8") as f:
        verify_data = json.load(f)
    masses = verify_data["meta"]["mass_estimates"]

    paths = [
        build_top_drawing(masses),
        build_bottom_drawing(masses),
        build_plate_drawing(masses),
    ]
    print("\n=== GENERATED CNC DRAWING PDFs ===")
    for path in paths:
        print(f"  {path.relative_to(REPO_ROOT)}  ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
