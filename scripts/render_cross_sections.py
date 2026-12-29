"""Generate exact 2D engineering cross-sections directly from exported STEP solids.

Slices:
  - export/misc60_top_wkl.step
  - export/misc60_bottom.step
  - export/misc60_plate_mx_wkl.step
  - export/udb_c3_mounted.step
  - export/waffling60_envelope.step

Outputs:
  - renders/06_cross_sections.png (2000 x 1200 px)
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import cadquery as cq
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as MplPath
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCP.BRepTools import BRepTools
from OCP.GCPnts import GCPnts_UniformDeflection
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.BRepTools import BRepTools_WireExplorer

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cad import params as p


def _sample_wire_2d(wire, axis_h: int, axis_v: int, deflection: float = 0.02) -> list[tuple[float, float]]:
    """Sample an oriented TopoDS_Wire into ordered 2D vertices."""
    pts: list[tuple[float, float]] = []
    wexp = BRepTools_WireExplorer(wire)
    while wexp.More():
        edge = wexp.Current()
        adaptor = BRepAdaptor_Curve(edge)
        discr = GCPnts_UniformDeflection(adaptor, deflection)
        orient = edge.Orientation()
        if discr.IsDone() and discr.NbPoints() >= 2:
            indices = range(1, discr.NbPoints() + 1)
            # TopAbs_REVERSED == 1
            if int(orient) == 1:
                indices = reversed(list(indices))
            for i in indices:
                pnt = discr.Value(i)
                coord = (pnt.X(), pnt.Y(), pnt.Z())
                pt2 = (coord[axis_h], coord[axis_v])
                if not pts or math.hypot(pt2[0] - pts[-1][0], pt2[1] - pts[-1][1]) > 1e-5:
                    pts.append(pt2)
        else:
            p0 = adaptor.Value(adaptor.FirstParameter())
            p1 = adaptor.Value(adaptor.LastParameter())
            c0 = (p0.X(), p0.Y(), p0.Z())
            c1 = (p1.X(), p1.Y(), p1.Z())
            pair = [(c0[axis_h], c0[axis_v]), (c1[axis_h], c1[axis_v])]
            if int(orient) == 1:
                pair.reverse()
            for pt2 in pair:
                if not pts or math.hypot(pt2[0] - pts[-1][0], pt2[1] - pts[-1][1]) > 1e-5:
                    pts.append(pt2)
        wexp.Next()
    if len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) > 1e-4:
        pts.append(pts[0])
    return pts


def _signed_area(pts: list[tuple[float, float]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n - 1):
        area += pts[i][0] * pts[i + 1][1] - pts[i + 1][0] * pts[i][1]
    return 0.5 * area


def slice_shape_to_paths(
    shape: cq.Shape,
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
    axis_h: int,
    axis_v: int,
    extent: float = 400.0,
) -> list[MplPath]:
    """Slice a CadQuery Shape with a plane and return Matplotlib compound Paths (with holes)."""
    pln = gp_Pln(gp_Pnt(*origin), gp_Dir(*normal))
    plane_face = BRepBuilderAPI_MakeFace(pln, -extent, extent, -extent, extent).Face()
    common = BRepAlgoAPI_Common(shape.wrapped, plane_face)
    common.Build()
    if not common.IsDone():
        return []

    paths: list[MplPath] = []
    fexp = TopExp_Explorer(common.Shape(), TopAbs_FACE)
    while fexp.More():
        face = TopoDS.Face_s(fexp.Current())
        outer_wire = BRepTools.OuterWire_s(face)
        outer_pts = _sample_wire_2d(outer_wire, axis_h, axis_v)
        if len(outer_pts) >= 4:
            if _signed_area(outer_pts) < 0:
                outer_pts.reverse()
            verts = list(outer_pts)
            codes = [MplPath.MOVETO] + [MplPath.LINETO] * (len(outer_pts) - 2) + [MplPath.CLOSEPOLY]

            # Add any interior hole wires with opposite winding
            wexp = TopExp_Explorer(face, TopAbs_WIRE)
            while wexp.More():
                wire = TopoDS.Wire_s(wexp.Current())
                if not wire.IsSame(outer_wire):
                    hole_pts = _sample_wire_2d(wire, axis_h, axis_v)
                    if len(hole_pts) >= 4:
                        if _signed_area(hole_pts) > 0:
                            hole_pts.reverse()
                        verts.extend(hole_pts)
                        codes.extend(
                            [MplPath.MOVETO] + [MplPath.LINETO] * (len(hole_pts) - 2) + [MplPath.CLOSEPOLY]
                        )
                wexp.Next()

            paths.append(MplPath(verts, codes))
        fexp.Next()
    return paths


def draw_paths(
    ax: plt.Axes,
    paths: list[MplPath],
    facecolor: str,
    edgecolor: str,
    linewidth: float = 1.0,
    hatch: str | None = None,
    hatch_color: str | None = None,
    alpha: float = 1.0,
    zorder: int = 3,
) -> None:
    """Draw sliced polygon paths onto an Axes with crisp CNC hatching."""
    for path in paths:
        patch = PathPatch(
            path,
            facecolor=facecolor,
            edgecolor=edgecolor,
            linewidth=linewidth,
            alpha=alpha,
            zorder=zorder,
            joinstyle="round",
        )
        ax.add_patch(patch)
        if hatch:
            hpatch = PathPatch(
                path,
                facecolor="none",
                edgecolor=hatch_color or edgecolor,
                linewidth=0.0,
                hatch=hatch,
                alpha=0.55,
                zorder=zorder + 0.1,
            )
            ax.add_patch(hpatch)


def _style_axis(ax: plt.Axes, title: str, xlabel: str, ylabel: str) -> None:
    ax.set_facecolor("#FAFBFD")
    ax.set_aspect("equal", adjustable="box")
    ax.grid(True, which="major", color="#D8DEE8", linewidth=0.65, linestyle="-", zorder=0)
    ax.grid(True, which="minor", color="#ECEFF4", linewidth=0.4, linestyle=":", zorder=0)
    ax.minorticks_on()
    ax.set_title(title, fontsize=11.5, fontweight="bold", color="#1E2530", loc="left", pad=8)
    ax.set_xlabel(xlabel, fontsize=9.2, color="#3A4352", labelpad=4)
    ax.set_ylabel(ylabel, fontsize=9.2, color="#3A4352", labelpad=4)
    ax.tick_params(labelsize=8.2, colors="#4A5568")
    for spine in ax.spines.values():
        spine.set_color("#8B95A5")
        spine.set_linewidth(0.9)


def _callout(
    ax: plt.Axes,
    xy: tuple[float, float],
    xytext: tuple[float, float],
    text: str,
    color: str = "#1E293B",
    ha: str = "center",
    va: str = "center",
    fontsize: float = 7.4,
    bbox_alpha: float = 0.90,
) -> None:
    ax.annotate(
        text,
        xy=xy,
        xytext=xytext,
        ha=ha,
        va=va,
        fontsize=fontsize,
        fontweight="normal",
        color=color,
        bbox=dict(
            boxstyle="round,pad=0.22",
            facecolor="#FFFFFF",
            edgecolor="#CBD5E1",
            linewidth=0.6,
            alpha=bbox_alpha,
        ),
        arrowprops=dict(
            arrowstyle="-|>",
            color="#475569",
            lw=0.75,
            shrinkA=1,
            shrinkB=1,
            mutation_scale=8,
        ),
        zorder=15,
    )


def _dim_arrow_h(
    ax: plt.Axes,
    x0: float,
    x1: float,
    y: float,
    label: str,
    color: str = "#0F4C81",
    text_offset: float = 1.4,
    fontsize: float = 7.4,
) -> None:
    ax.annotate(
        "",
        xy=(x1, y),
        xytext=(x0, y),
        arrowprops=dict(arrowstyle="<->", color=color, lw=0.85, shrinkA=0, shrinkB=0),
        zorder=14,
    )
    ax.plot([x0, x0], [y - 1.0, y + 1.0], color=color, lw=0.6, zorder=14)
    ax.plot([x1, x1], [y - 1.0, y + 1.0], color=color, lw=0.6, zorder=14)
    ax.text(
        0.5 * (x0 + x1),
        y + text_offset,
        label,
        ha="center",
        va="bottom" if text_offset >= 0 else "top",
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        bbox=dict(boxstyle="square,pad=0.1", facecolor="#FAFBFD", edgecolor="none", alpha=0.85),
        zorder=15,
    )


def _dim_arrow_v(
    ax: plt.Axes,
    x: float,
    y0: float,
    y1: float,
    label: str,
    color: str = "#0F4C81",
    text_offset: float = 1.2,
    ha: str = "left",
    fontsize: float = 7.4,
) -> None:
    ax.annotate(
        "",
        xy=(x, y1),
        xytext=(x, y0),
        arrowprops=dict(arrowstyle="<->", color=color, lw=0.85, shrinkA=0, shrinkB=0),
        zorder=14,
    )
    ax.plot([x - 1.0, x + 1.0], [y0, y0], color=color, lw=0.6, zorder=14)
    ax.plot([x - 1.0, x + 1.0], [y1, y1], color=color, lw=0.6, zorder=14)
    ax.text(
        x + text_offset,
        0.5 * (y0 + y1),
        label,
        ha=ha,
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color=color,
        bbox=dict(boxstyle="square,pad=0.1", facecolor="#FAFBFD", edgecolor="none", alpha=0.85),
        zorder=15,
    )


def render_cross_sections(out_path: Path | None = None) -> Path:
    if out_path is None:
        out_path = REPO_ROOT / "renders" / "06_cross_sections.png"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    export_dir = REPO_ROOT / "export"
    top = cq.importers.importStep(str(export_dir / "misc60_top_wkl.step")).val()
    bot = cq.importers.importStep(str(export_dir / "misc60_bottom.step")).val()
    plate = cq.importers.importStep(str(export_dir / "misc60_plate_mx_wkl.step")).val()
    udb = cq.importers.importStep(str(export_dir / "udb_c3_mounted.step")).val()
    waf = cq.importers.importStep(str(export_dir / "waffling60_envelope.step")).val()

    # Split Waffling60 solids so substrate and keepout slab have distinct fills
    waf_solids = sorted(waf.Solids(), key=lambda s: s.Volume(), reverse=True)
    waf_pcb = waf_solids[0]
    waf_kailh = waf_solids[1]
    waf_other = cq.Compound.makeCompound(waf_solids[2:]) if len(waf_solids) > 2 else None

    # Split UDB C3 solids: PCB (largest), USB-C shell (2nd), JST/SMD (rest)
    udb_solids = sorted(udb.Solids(), key=lambda s: s.Volume(), reverse=True)
    udb_pcb = udb_solids[0]
    udb_usb = udb_solids[1]
    udb_other = cq.Compound.makeCompound(udb_solids[2:]) if len(udb_solids) > 2 else None

    # Styling palette
    STYLES = {
        "top": dict(facecolor="#CBD2DC", edgecolor="#242C38", hatch="///", hatch_color="#64748B", linewidth=1.05, zorder=4),
        "bot": dict(facecolor="#98A2B0", edgecolor="#1E2530", hatch="\\\\\\", hatch_color="#475569", linewidth=1.05, zorder=3),
        "plate": dict(facecolor="#DFBE6F", edgecolor="#6E5216", hatch=None, linewidth=0.95, zorder=6),
        "waf_pcb": dict(facecolor="#1E4A36", edgecolor="#0F2A1E", hatch=None, linewidth=0.9, zorder=5),
        "waf_kailh": dict(facecolor="#E09F70", edgecolor="#8A4A20", hatch="...", hatch_color="#8A4A20", alpha=0.55, linewidth=0.75, zorder=4.5),
        "udb_pcb": dict(facecolor="#256B45", edgecolor="#0E301D", hatch=None, linewidth=0.9, zorder=6),
        "udb_usb": dict(facecolor="#D8DEE6", edgecolor="#334155", hatch=None, linewidth=0.95, zorder=7),
        "udb_other": dict(facecolor="#EAE2CC", edgecolor="#6B5F47", hatch=None, linewidth=0.8, zorder=6.5),
    }

    fig = plt.figure(figsize=(20, 12), dpi=100, facecolor="#F3F5F8")
    gs = GridSpec(
        2,
        2,
        figure=fig,
        height_ratios=[1.08, 1.0],
        width_ratios=[1.0, 1.0],
        left=0.048,
        right=0.978,
        top=0.885,
        bottom=0.068,
        hspace=0.33,
        wspace=0.11,
    )

    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[1, :])

    # Header banner
    fig.text(
        0.048,
        0.952,
        "MISCELLANEOUS60  —  EXACT STEP ENGINEERING CROSS-SECTIONS",
        fontsize=17,
        fontweight="bold",
        color="#111827",
    )
    fig.text(
        0.048,
        0.922,
        "Generated directly by planar B-Rep intersection of exported CadQuery STEP solids  |  Units: mm  |  Typing angle: 7.5°  |  Case: 306.75 × 132.25 mm  |  60% MX WKL Top-Mount",
        fontsize=10.0,
        color="#4B5563",
    )

    # Shared legend at top-right
    legend_handles = [
        Patch(facecolor="#CBD2DC", edgecolor="#242C38", hatch="///", label="Top Case (6063 Al)"),
        Patch(facecolor="#98A2B0", edgecolor="#1E2530", hatch="\\\\\\", label="Bottom Case (6063 Al)"),
        Patch(facecolor="#DFBE6F", edgecolor="#6E5216", label="1.5 mm MX Plate (Brass)"),
        Patch(facecolor="#1E4A36", edgecolor="#0F2A1E", label="Waffling60 PCB (1.59 mm)"),
        Patch(facecolor="#E09F70", edgecolor="#8A4A20", alpha=0.65, label="Kailh Hot-Swap Keepout"),
        Patch(facecolor="#256B45", edgecolor="#0E301D", label="ai03 UDB C3 PCB"),
        Patch(facecolor="#D8DEE6", edgecolor="#334155", label="USB-C Shell / Shield"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper right",
        bbox_to_anchor=(0.978, 0.968),
        ncol=4,
        frameon=True,
        facecolor="#FFFFFF",
        edgecolor="#CBD5E1",
        fontsize=8.2,
        handlelength=1.8,
        columnspacing=1.1,
    )

    def render_plane(ax, origin, normal, axis_h, axis_v, include_udb=True):
        draw_paths(ax, slice_shape_to_paths(top, origin, normal, axis_h, axis_v), **STYLES["top"])
        draw_paths(ax, slice_shape_to_paths(bot, origin, normal, axis_h, axis_v), **STYLES["bot"])
        draw_paths(ax, slice_shape_to_paths(waf_kailh, origin, normal, axis_h, axis_v), **STYLES["waf_kailh"])
        draw_paths(ax, slice_shape_to_paths(waf_pcb, origin, normal, axis_h, axis_v), **STYLES["waf_pcb"])
        if waf_other is not None:
            draw_paths(ax, slice_shape_to_paths(waf_other, origin, normal, axis_h, axis_v), **STYLES["udb_other"])
        draw_paths(ax, slice_shape_to_paths(plate, origin, normal, axis_h, axis_v), **STYLES["plate"])
        if include_udb:
            draw_paths(ax, slice_shape_to_paths(udb_pcb, origin, normal, axis_h, axis_v), **STYLES["udb_pcb"])
            draw_paths(ax, slice_shape_to_paths(udb_usb, origin, normal, axis_h, axis_v), **STYLES["udb_usb"])
            if udb_other is not None:
                draw_paths(ax, slice_shape_to_paths(udb_other, origin, normal, axis_h, axis_v), **STYLES["udb_other"])

    # ==========================================================================
    # PANEL A: Y-Z Centerline (X = 0)
    # ==========================================================================
    render_plane(ax_a, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), axis_h=1, axis_v=2, include_udb=True)
    _style_axis(ax_a, "A.  Y–Z Centerline Section  (X = 0.0 mm)", "Y  —  Front (Spacebar)  →  Rear (Forehead)  [mm]", "Z  [mm]")
    ax_a.set_xlim(-71.0, 84.0)
    ax_a.set_ylim(-34.5, 22.0)

    # Reference datum line Z=0 (plate top) & seam line Z=-3.0
    ax_a.axhline(0.0, color="#B45309", lw=0.6, ls="--", alpha=0.5, zorder=1)
    ax_a.axhline(-3.0, color="#64748B", lw=0.5, ls=":", alpha=0.5, zorder=1)

    # Desk plane line (parallel to 7.5° bottom plane)
    ys_desk = [-66.0, 78.0]
    zs_desk = [p.z_bottom_plane(y) for y in ys_desk]
    ax_a.plot(ys_desk, zs_desk, color="#DC2626", lw=0.9, ls="-.", alpha=0.75, zorder=2, label="7.5° Desk Plane")

    # Dimensions & callouts Panel A
    _dim_arrow_h(ax_a, p.KEYWELL_Y_MAX, p.CASE_Y_MAX, 10.6, "24.0 mm Forehead")
    _dim_arrow_h(ax_a, p.CASE_Y_MIN, p.KEYWELL_Y_MIN, 11.4, "12.0 mm")
    _dim_arrow_v(ax_a, -63.8, p.Z_FRONT_CREASE, p.Z_TOP, "18.5 mm\nfront", text_offset=-1.2, ha="right")
    _dim_arrow_v(ax_a, 10.0, p.Z_PCB_TOP, p.Z_PLATE_TOP, "5.0 mm MX", color="#92400E", text_offset=1.6, ha="left")
    _dim_arrow_h(ax_a, -60.125, -55.125, 8.7, "5 mm", color="#334155", text_offset=0.5, fontsize=6.4)

    _callout(ax_a, (-57.5, 5.2), (-36.0, 17.5), "5.0 × 45° front bevel")
    _callout(ax_a, (0.0, -0.75), (-1.5, 16.5), "1.5 mm MX plate\n(Z = 0 top datum)")
    _callout(ax_a, (-18.0, -5.8), (-19.0, -17.5), "Waffling60 PCB\n(1.59 mm) + sockets")
    _callout(ax_a, (-58.6, -8.8), (-53.0, -25.0), "52.5° front\nunder-bevel")
    _callout(ax_a, (43.5, -18.5), (27.0, -30.5), "ai03 UDB C3\n(parallel to desk / 7.5° shelf)")
    _callout(ax_a, (62.0, -16.8), (66.0, -29.5), "Rear trapezoidal\nUSB-C bay (37.5° bevel)")
    _callout(ax_a, (60.0, 5.0), (49.0, 17.8), "Keywell rear lip\n& 24 mm forehead")

    ax_a.text(
        -19.0,
        p.z_bottom_plane(-19.0) - 9.2,
        "7.5° typing angle (desk plane)",
        rotation=-7.5,
        fontsize=7.2,
        color="#B91C1C",
        fontweight="bold",
        ha="center",
        va="top",
        zorder=15,
    )
    ax_a.annotate(
        "",
        xy=(-17.0, p.z_bottom_plane(-17.0)),
        xytext=(-17.0, p.z_bottom_plane(-17.0) - 8.2),
        arrowprops=dict(arrowstyle="-|>", color="#DC2626", lw=0.7, mutation_scale=7),
        zorder=14,
    )

    # ==========================================================================
    # PANEL B: Y-Z Cutaway at X = -104.775 mm (WKL blocker & plate tab)
    # ==========================================================================
    render_plane(ax_b, (-p.BLOCKER_X_CENTER, 0.0, 0.0), (1.0, 0.0, 0.0), axis_h=1, axis_v=2, include_udb=False)
    _style_axis(ax_b, "B.  Y–Z WKL Blocker & Plate Tab Section  (X = −104.775 mm)", "Y  —  Front (Spacebar)  →  Rear (Forehead)  [mm]", "Z  [mm]")
    ax_b.set_xlim(-69.0, 82.0)
    ax_b.set_ylim(-33.5, 21.5)

    ax_b.axhline(0.0, color="#B45309", lw=0.6, ls="--", alpha=0.5, zorder=1)
    ax_b.axhline(-3.0, color="#64748B", lw=0.5, ls=":", alpha=0.5, zorder=1)
    ax_b.plot(ys_desk, zs_desk, color="#DC2626", lw=0.9, ls="-.", alpha=0.75, zorder=2)

    # Dimensions & callouts Panel B
    _dim_arrow_v(ax_b, -51.625, 0.0, 5.0, "M2.5\n5.0 mm", color="#7C2D12", text_offset=-1.5, ha="right", fontsize=6.7)
    _dim_arrow_v(ax_b, 52.500, 0.0, 5.0, "M2.5\n5.0 mm", color="#7C2D12", text_offset=1.5, ha="left", fontsize=6.7)
    _dim_arrow_h(ax_b, p.KEYWELL_Y_MIN, p.BLOCKER_Y_MAX, 11.8, "19.05 mm blocker")

    _callout(ax_b, (-38.5, 3.8), (-20.0, 16.5), "WKL blocker roof\n(over Tsangan 1u gap)")
    _callout(ax_b, (-51.625, -0.75), (-52.0, -21.0), "Front plate tab FL\nseated at Z = 0")
    _callout(ax_b, (-45.5, -9.0), (-26.0, -21.8), "Stepped front floor\n(Z = −9.0 → −10.0 → −11.0)")
    _callout(ax_b, (52.5, -0.75), (63.0, -18.5), "Rear plate tab RL\nseated at Z = 0")
    _callout(ax_b, (34.0, -17.5), (32.0, -27.5), "Solid floor ≥ 2.0 mm\nabove 7.5° plane")
    _callout(ax_b, (72.125, -3.0), (65.0, 15.5), "0.8 mm waist seam\nV-groove (0.4 + 0.4)")
    _callout(ax_b, (-12.0, -10.5), (2.0, -22.5), "2.60 mm Kailh\nsocket clearance")

    # ==========================================================================
    # PANEL C: X-Z Mid-Case Cutaway (Y = 0)
    # ==========================================================================
    render_plane(ax_c, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), axis_h=0, axis_v=2, include_udb=False)
    _style_axis(ax_c, "C.  X–Z Mid-Case Section  (Y = 0.0 mm)  —  135° Stepped Side Wings", "X  —  Left (−X)  →  Right (+X)  [mm]", "Z  [mm]")
    ax_c.set_xlim(-174.0, 174.0)
    ax_c.set_ylim(-29.5, 22.0)

    ax_c.axhline(0.0, color="#B45309", lw=0.6, ls="--", alpha=0.5, zorder=1)
    ax_c.axhline(-3.0, color="#64748B", lw=0.5, ls=":", alpha=0.5, zorder=1)

    z_mid_ext = p.z_bottom_plane(0.0)
    # Outer width dimension
    _dim_arrow_h(ax_c, p.CASE_X_MIN, p.CASE_X_MAX, 16.5, "306.75 mm Outer Width")
    # Wing shelf dimensions (right side)
    _dim_arrow_h(ax_c, p.CASE_X_MAX - 20.0, p.CASE_X_MAX - 3.0, -16.6, "17.0 mm shelf", color="#0F4C81", text_offset=-1.0, fontsize=6.9)
    # Floor depth vs Z=0
    _dim_arrow_v(ax_c, -62.0, p.Z_CAVITY_FLOOR_MAIN, p.Z_KAILH_SOCKET_BOT, "2.60 mm", color="#7C2D12", text_offset=1.6, ha="left", fontsize=7.0)
    _dim_arrow_v(ax_c, 85.0, z_mid_ext, p.Z_CAVITY_FLOOR_MAIN, f"{p.Z_CAVITY_FLOOR_MAIN - z_mid_ext:.2f} mm\nfloor wall", color="#0F4C81", text_offset=2.2, ha="left", fontsize=7.0)
    _dim_arrow_v(ax_c, 22.0, p.Z_PCB_TOP, p.Z_PLATE_TOP, "5.0 mm\nMX gap", color="#92400E", text_offset=1.8, ha="left", fontsize=6.9)
    _dim_arrow_v(ax_c, -158.0, z_mid_ext, p.Z_TOP, f"{p.Z_TOP - z_mid_ext:.2f} mm\nat Y=0", color="#334155", text_offset=-1.4, ha="right", fontsize=6.8)

    # Callouts Panel C
    _callout(ax_c, (-150.5, 5.2), (-124.0, 12.0), "5.0 × 45° top side chamfer")
    _callout(ax_c, (-153.375, -3.0), (-155.0, -23.0), "0.8 mm waist\nV-groove")
    _callout(ax_c, (-151.8, -11.9), (-132.0, -24.5), "3.0 × 45° outer\nwing bevel")
    _callout(ax_c, (-131.0, -15.6), (-102.0, -24.5), "45° inner bevel\n(135° stepped wing)")
    _callout(ax_c, (141.5, -13.4), (118.0, -24.5), "135° wing shelf\n(Z = −13.40 mm)")
    _callout(ax_c, (150.5, 5.2), (124.0, 12.0), "10.0 mm side bezel\n(R10 front corners)")
    _callout(ax_c, (0.0, -7.5), (0.0, -24.2), "Waffling60 PCB (Z = −5.00 to −6.59) + Kailh hot-swap slab (Z = −8.40)")
    _callout(ax_c, (-20.0, -0.75), (-32.0, 11.2), "1.50 mm MX plate (15u body, 0.5 mm clearance/side)")

    # Small footer
    fig.text(
        0.978,
        0.018,
        "Miscellaneous60 CAD Visualization  •  Exact B-Rep Section Export (CadQuery / OCP + Matplotlib)",
        ha="right",
        fontsize=8.2,
        color="#64748B",
    )

    fig.savefig(str(out_path), dpi=100, facecolor=fig.get_facecolor())
    plt.close(fig)
    return out_path


if __name__ == "__main__":
    p_out = render_cross_sections()
    print(f"Saved cross-sections: {p_out} ({p_out.stat().st_size:,} bytes)")
