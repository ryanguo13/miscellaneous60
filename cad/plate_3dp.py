"""Parametric 1.50 mm 60% MX WKL M3 top-mount plate generator (JLC3DP variant).

Reuses the exact verified 65 switch/stabilizer cutout loops (Tsangan 7U WKL, dual
Caps/BS/RShift, Cherry PCB-mount stabilizer cutouts, R0.5 corner fillets) and
R2010 closed LWPOLYLINE DXF exporter from `cad/plate.py`, updating ONLY the 5
mounting tabs to match `cad/params_3dp.py`:
  - PLATE_TABS_3DP: Y_REAR = +53.000 mm (+0.50 mm shift), Y_FRONT = -51.625 mm
  - Ø3.200 mm M3 clearance holes (PLATE_TAB_HOLE_DIA_3DP) matching JLC M3x4x3 inserts

Exports:
  - export/3dp_jlc/misc60_plate_mx_wkl_3dp_m3.step
  - export/3dp_jlc/misc60_plate_mx_wkl_3dp_m3.stl
  - export/3dp_jlc/misc60_plate_mx_wkl_3dp_m3.3mf
  - export/3dp_jlc/misc60_plate_mx_wkl_3dp_m3.dxf
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
import ezdxf

from cad import params_3dp as p3
from cad.plate import (
    MIN_BRIDGE_MM,
    TAB_TIP_PAST_HOLE,
    Rect,
    _make_cutout_tool,
    _make_rect_solid,
    build_layout_cutout_groups,
    export_top_face_dxf,
    get_top_face,
)
from cad.top_case_3dp import export_stl_and_3mf

OUT_DIR = REPO_ROOT / "export" / "3dp_jlc"
OUT_STEP = OUT_DIR / "misc60_plate_mx_wkl_3dp_m3.step"
OUT_STL = OUT_DIR / "misc60_plate_mx_wkl_3dp_m3.stl"
OUT_3MF = OUT_DIR / "misc60_plate_mx_wkl_3dp_m3.3mf"
OUT_DXF = OUT_DIR / "misc60_plate_mx_wkl_3dp_m3.dxf"


def build_plate_3dp() -> tuple[cq.Workplane, list[tuple[str, list[Rect]]], list[tuple[str, float, float]]]:
    """Construct the 1.50 mm Miscellaneous60 MX WKL M3 plate solid."""
    groups, switch_centers = build_layout_cutout_groups()

    # 1. Main body rectangle (Z in [Z_PLATE_BOT, Z_PLATE_TOP])
    body = (
        cq.Workplane("XY")
        .workplane(offset=p3.Z_PLATE_BOT)
        .rect(p3.PLATE_BODY_W, p3.PLATE_BODY_H)
        .extrude(p3.PLATE_THICKNESS)
    )

    # 2. Fuse 5x M3 top-mount tabs at PLATE_TABS_3DP (overlap 1.0 mm into body)
    tab_overlap = 1.0
    for _tid, tx, ty, side in p3.PLATE_TABS_3DP:
        if side == "REAR":
            y_bot = p3.PLATE_Y_MAX - tab_overlap
            y_top = ty + TAB_TIP_PAST_HOLE
        else:
            y_bot = ty - TAB_TIP_PAST_HOLE
            y_top = p3.PLATE_Y_MIN + tab_overlap
        tab_solid = _make_rect_solid(
            Rect(tx - p3.PLATE_TAB_W / 2.0, tx + p3.PLATE_TAB_W / 2.0, y_bot, y_top),
            p3.Z_PLATE_BOT,
            p3.PLATE_THICKNESS,
        )
        body = cq.Workplane("XY").add(body.val().fuse(tab_solid).clean())

    # 3. Fillet outer perimeter vertical edges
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
        if abs(abs(ex) - p3.PLATE_X_MAX) < 1e-3 and abs(abs(ey) - p3.PLATE_Y_MAX) < 1e-3:
            body_corner_edges.append(e)
        elif abs(ey - p3.PLATE_Y_MAX) < 1e-3 or abs(ey - p3.PLATE_Y_MIN) < 1e-3:
            tab_base_edges.append(e)
        else:
            tab_tip_edges.append(e)

    assert len(body_corner_edges) == 4, f"Expected 4 body corners, got {len(body_corner_edges)}"
    assert len(tab_base_edges) == 10, f"Expected 10 tab base corners, got {len(tab_base_edges)}"
    assert len(tab_tip_edges) == 10, f"Expected 10 tab tip corners, got {len(tab_tip_edges)}"

    solid_outer = solid_outer.fillet(p3.PLATE_CORNER_R, body_corner_edges + tab_base_edges)
    tip_edges_after = [
        e
        for e in solid_outer.Edges()
        if e.geomType() == "LINE"
        and abs(e.startPoint().x - e.endPoint().x) < 1e-6
        and abs(e.startPoint().y - e.endPoint().y) < 1e-6
        and (e.startPoint().y > p3.PLATE_Y_MAX + 5.0 or e.startPoint().y < p3.PLATE_Y_MIN - 5.0)
    ]
    assert len(tip_edges_after) == 10, f"Expected 10 tab tip edges after base fillet, got {len(tip_edges_after)}"
    solid_outer = solid_outer.fillet(p3.PLATE_TAB_CORNER_R, tip_edges_after)

    # 4. Cut all 65 switch/stab cutouts + 5x Ø3.200 mm M3 clearance tab holes
    cut_z0 = p3.Z_PLATE_BOT - 1.0
    cut_h = p3.PLATE_THICKNESS + 2.0
    cut_tools: list[cq.Solid] = [
        _make_cutout_tool(rects, cut_z0, cut_h, p3.MX_CUTOUT_R)
        for _name, rects in groups
    ]
    for _tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        hole = (
            cq.Workplane("XY")
            .workplane(offset=cut_z0)
            .center(tx, ty)
            .circle(p3.PLATE_TAB_HOLE_DIA_3DP / 2.0)
            .extrude(cut_h)
            .val()
        )
        cut_tools.append(hole)

    cut_compound = cq.Compound.makeCompound(cut_tools)
    final_solid = solid_outer.cut(cut_compound).clean()
    return cq.Workplane("XY").add(final_solid), groups, switch_centers


def _verify_plate_3dp(
    solid: cq.Solid,
    top_face: cq.Face,
    groups: list[tuple[str, list[Rect]]],
    switch_centers: list[tuple[str, float, float]],
) -> dict[str, object]:
    assert solid.isValid(), "Plate 3DP solid is NOT valid!"
    solids = solid.Solids()
    assert len(solids) == 1, f"Expected 1 solid, got {len(solids)}"

    bb = solid.BoundingBox()
    assert abs(bb.zmin - p3.Z_PLATE_BOT) < 1e-4
    assert abs(bb.zmax - p3.Z_PLATE_TOP) < 1e-4
    assert abs(bb.xmin - p3.PLATE_X_MIN) < 1e-4
    assert abs(bb.xmax - p3.PLATE_X_MAX) < 1e-4
    exp_ymin = min(ty for _, _, ty, s in p3.PLATE_TABS_3DP if s == "FRONT") - TAB_TIP_PAST_HOLE
    exp_ymax = max(ty for _, _, ty, s in p3.PLATE_TABS_3DP if s == "REAR") + TAB_TIP_PAST_HOLE
    assert abs(bb.ymin - exp_ymin) < 1e-4, f"ymin mismatch: {bb.ymin} vs {exp_ymin}"
    assert abs(bb.ymax - exp_ymax) < 1e-4, f"ymax mismatch: {bb.ymax} vs {exp_ymax}"

    inner_wires = list(top_face.innerWires())
    exp_inner = len(groups) + len(p3.PLATE_TABS_3DP)
    assert len(inner_wires) == exp_inner, f"Expected {exp_inner} inner loops, got {len(inner_wires)}"
    assert 1 + len(inner_wires) == 71, f"Expected 71 total loops, got {1 + len(inner_wires)}"

    # Verify WKL blockers remain solid
    for side, bx in [("L", -5.5 * p3.KEY_UNIT), ("R", +5.5 * p3.KEY_UNIT)]:
        assert solid.isInside(cq.Vector(bx, -2.0 * p3.KEY_UNIT, -0.75)), f"WKL blocker {side} not solid!"

    # Verify all 5 Ø3.200 mm M3 holes at exact PLATE_TABS_3DP centers
    hole_wires = []
    cutout_wires = []
    for w in inner_wires:
        edges = list(w.Edges())
        if len(edges) == 1 and edges[0].geomType() == "CIRCLE":
            hole_wires.append(w)
        else:
            cutout_wires.append(w)
    assert len(hole_wires) == len(p3.PLATE_TABS_3DP)

    tab_clearances = []
    outer_w = top_face.outerWire()
    for tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        matches = [
            w
            for w in hole_wires
            if math.hypot(w.Edges()[0].Center().x - tx, w.Edges()[0].Center().y - ty) < 1e-4
        ]
        assert len(matches) == 1, f"Tab hole {tid} missing at ({tx:.3f}, {ty:.3f})!"
        hw = matches[0]
        dia = 2.0 * hw.Edges()[0].radius()
        assert abs(dia - p3.PLATE_TAB_HOLE_DIA_3DP) < 1e-4, f"Tab {tid} dia={dia:.4f}"
        d_cut = min(hw.distance(cw) for cw in cutout_wires)
        d_edge = hw.distance(outer_w)
        assert d_cut >= 3.0 and d_edge >= 1.399, f"Tab {tid} clearance low: cut={d_cut:.3f}, edge={d_edge:.3f}"
        tab_clearances.append((tid, d_cut, d_edge))

    # Minimum outer margin
    min_outer = min(w.distance(outer_w) for w in inner_wires)
    assert min_outer >= 1.399, f"Outer margin too thin: {min_outer:.3f} mm"

    # Switch centers open
    for label, sx, sy in switch_centers:
        assert not solid.isInside(cq.Vector(sx, sy, -0.75)), f"Switch {label} blocked!"

    return {
        "bbox": (bb.xmin, bb.xmax, bb.ymin, bb.ymax, bb.zmin, bb.zmax),
        "volume_mm3": solid.Volume(),
        "top_area_mm2": top_face.Area(),
        "total_loops": 1 + len(inner_wires),
        "cutout_loops": len(cutout_wires),
        "tab_hole_loops": len(hole_wires),
        "min_outer_margin_mm": min_outer,
        "tab_clearances": tab_clearances,
    }


def export_plate_3dp() -> tuple[Path, Path, Path, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p3.verify_params_3dp()

    plate_wp, groups, switch_centers = build_plate_3dp()
    solid = plate_wp.val()
    top_face = get_top_face(solid)
    stats = _verify_plate_3dp(solid, top_face, groups, switch_centers)

    cq.exporters.export(plate_wp, str(OUT_STEP))
    re_step = cq.importers.importStep(str(OUT_STEP)).val()
    assert re_step.isValid() and len(re_step.Solids()) == 1
    assert abs(re_step.Volume() - stats["volume_mm3"]) < 0.05

    mesh_stats = export_stl_and_3mf(plate_wp, OUT_STL, OUT_3MF)

    dxf_loops = export_top_face_dxf(top_face, OUT_DXF)
    assert dxf_loops == 71, f"Expected 71 DXF loops, got {dxf_loops}"
    doc = ezdxf.readfile(str(OUT_DXF))
    assert doc.header.get("$INSUNITS") == 4
    cut_entities = [e for e in doc.modelspace() if e.dxf.layer == "CUT"]
    assert len(cut_entities) == 71 and all(e.dxftype() == "LWPOLYLINE" and e.is_closed for e in cut_entities)

    xmin, xmax, ymin, ymax, zmin, zmax = stats["bbox"]
    print("=== MISCELLANEOUS60 PLATE 3DP (MX WKL 1.5mm M3) VERIFICATION ===")
    print(f"Valid solid    : {re_step.isValid()} | solids={len(re_step.Solids())}")
    print(f"Bounding box   : X=[{xmin:.3f}, {xmax:.3f}] ({xmax-xmin:.3f}) | "
          f"Y=[{ymin:.3f}, {ymax:.3f}] ({ymax-ymin:.3f}) | "
          f"Z=[{zmin:.3f}, {zmax:.3f}] ({zmax-zmin:.3f})")
    print(f"Volume / Area  : {stats['volume_mm3']:.2f} mm^3 / {stats['top_area_mm2']:.2f} mm^2")
    print(f"Loops          : {stats['total_loops']} (1 outer + {stats['cutout_loops']} cutouts + {stats['tab_hole_loops']} M3 Ø3.20 holes)")
    print(f"Min outer mgn  : {stats['min_outer_margin_mm']:.3f} mm")
    for tid, d_cut, d_edge in stats["tab_clearances"]:
        print(f"  Tab {tid:2s}       : cutout_clr={d_cut:.3f} mm | tab_edge_clr={d_edge:.3f} mm")
    print(f"DXF exported   : {OUT_DXF} ({OUT_DXF.stat().st_size:,} B) | {doc.dxfversion}, mm, {len(cut_entities)}/71 closed LWPOLYLINE")
    print(f"STEP exported  : {OUT_STEP} ({OUT_STEP.stat().st_size:,} B)")
    print(f"STL exported   : {OUT_STL} ({mesh_stats['stl_bytes']:,} B) | faces={mesh_stats['stl_faces']:,} | watertight={mesh_stats['stl_watertight']} | is_volume={mesh_stats['stl_is_volume']} | V={mesh_stats['stl_volume_mm3']:.1f} mm^3")
    print(f"3MF exported   : {OUT_3MF} ({mesh_stats['threemf_bytes']:,} B) | faces={mesh_stats['mf_faces']:,} | watertight={mesh_stats['mf_watertight']} | is_volume={mesh_stats['mf_is_volume']} | unit_mm={mesh_stats['mf_unit_mm']}")
    return OUT_STEP, OUT_STL, OUT_3MF, OUT_DXF


if __name__ == "__main__":
    export_plate_3dp()
