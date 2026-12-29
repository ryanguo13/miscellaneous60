"""Comprehensive automated DFM, interference, tolerance, and mesh verifier
for the JLC3DP heat-set insert variant of Miscellaneous60 (`export/3dp_jlc/`).

Checks and reports PASS/FAIL for:
  1. STEP validity & solid counts (top_3dp, bottom_3dp, plate_3dp, helpers)
  2. Pairwise solid-solid interference (< 1e-4 mm^3), including virtual
     5x M3 ISO 7380 BHCS button heads vs bottom_3dp relief pockets
  3. Heat-set insert hole audit:
       - 13/13 Top Case M3x4x3 blind holes (Ø3.600 x 5.000 mm + 0.30x45° lead-in,
         top wall >= 2.70 mm on tabs / >= 5.70 mm on case, radial walls >= 3.00 mm)
       - 4/4 Bottom Case M2x3.2x3.0 blind holes (Ø3.000 x 3.800 mm normal to 7.5°,
         remaining floor >= 1.70 mm, solid raised strips, central trench w=5.000 mm)
  4. 3DP tolerances & concentricity:
       - 8x M3 case screws (top vs bottom thru/cb, < 0.01 mm, Ø3.50/Ø6.40 mm)
       - 5x M3 plate tabs (plate vs top vs bottom BHCS relief, < 0.01 mm)
       - 4x M2 UDB C3 holes (udb_c3 vs bottom, < 0.01 mm)
       - 6x alignment pins/slots (0.30 mm radial, 0.40 mm vertical clearance)
       - Rear USB-C obround cutout (10.40 x 4.65 mm, R2.05, centered < 0.05 mm)
  5. Mesh watertightness (.stl & .3mf via trimesh + lxml unit check), volume match
     vs STEP (< 0.1%), JLC3DP build envelope checks, and weight estimates
     (MJF PA12, SLA 9000R, 17x brass inserts, plus CNC Al 6061 reference).
"""

from __future__ import annotations

import math
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
import numpy as np
import trimesh
from lxml import etree
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder

from cad import params as p_cnc
from cad import params_3dp as p3

EXPORT_3DP_DIR = REPO_ROOT / "export" / "3dp_jlc"
EXPORT_CNC_DIR = REPO_ROOT / "export"

INTERFERENCE_VOL_TOL_MM3 = 1e-4
CONCENTRICITY_TOL_MM = 0.01
USB_CENTER_TOL_MM = 0.05
HOLE_DIA_TOL_MM = 0.01
HOLE_DEPTH_TOL_MM = 0.02
MESH_VOL_REL_TOL = 0.001  # 0.1%
AL6061_DENSITY_G_CM3 = 2.70
INSERT_LEAD_IN_MM = 0.300


@dataclass
class CheckResult:
    category: str
    name: str
    measured: str
    requirement: str
    passed: bool


def _extract_cylinders(
    shape: cq.Shape,
    r_min: float,
    r_max: float,
    axis_target: tuple[float, float, float] | None = None,
    z_filter: tuple[float, float] | None = None,
) -> list[dict[str, object]]:
    """Extract unique cylindrical features within radius range and optional axis/Z filter."""
    found: list[dict[str, object]] = []
    axis_vec = cq.Vector(*axis_target).normalized() if axis_target else None

    for f in shape.Faces():
        surf = BRepAdaptor_Surface(f.wrapped)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder()
        r = float(cyl.Radius())
        if not (r_min <= r <= r_max):
            continue
        ax = cyl.Axis().Direction()
        d_vec = cq.Vector(ax.X(), ax.Y(), ax.Z()).normalized()
        if axis_vec is not None and abs(d_vec.dot(axis_vec)) < 0.999:
            continue
        fb = f.BoundingBox()
        if z_filter is not None:
            if fb.zmax < z_filter[0] or fb.zmin > z_filter[1]:
                continue
        loc = cyl.Location()
        origin = cq.Vector(loc.X(), loc.Y(), loc.Z())

        is_dup = False
        for item in found:
            if abs(item["r"] - r) > 0.01:
                continue
            diff = origin - item["origin"]
            perp = diff - d_vec * diff.dot(d_vec)
            if perp.Length < 0.01:
                item["zmin"] = min(item["zmin"], fb.zmin)
                item["zmax"] = max(item["zmax"], fb.zmax)
                is_dup = True
                break
        if not is_dup:
            found.append(
                {
                    "origin": origin,
                    "dir": d_vec,
                    "r": r,
                    "x": origin.x,
                    "y": origin.y,
                    "z": origin.z,
                    "zmin": fb.zmin,
                    "zmax": fb.zmax,
                    "face_center": f.Center(),
                }
            )
    return found


def _extract_cones(
    shape: cq.Shape,
    semi_angle_deg: float = 45.0,
    z_height_range: tuple[float, float] = (0.20, 0.40),
) -> list[cq.Face]:
    matches: list[cq.Face] = []
    target = math.radians(semi_angle_deg)
    for f in shape.Faces():
        surf = BRepAdaptor_Surface(f.wrapped)
        if surf.GetType() != GeomAbs_Cone:
            continue
        cone = surf.Cone()
        if abs(abs(cone.SemiAngle()) - target) < 1e-3:
            bb = f.BoundingBox()
            dz = bb.zmax - bb.zmin
            if z_height_range[0] <= dz <= z_height_range[1]:
                matches.append(f)
    return matches


def _perp_dist_point_to_axis(pt: cq.Vector, axis_origin: cq.Vector, axis_dir: cq.Vector) -> float:
    d = axis_dir.normalized()
    v = pt - axis_origin
    perp = v - d * v.dot(d)
    return float(perp.Length)


def _probe_column_intervals(
    solid: cq.Shape,
    origin: cq.Vector,
    direction: cq.Vector,
    t_min: float,
    t_max: float,
    width: float = 0.04,
) -> list[tuple[float, float]]:
    """Probe solid along origin + t*direction, returning merged occupied t-intervals."""
    d = direction.normalized()
    ref = cq.Vector(1.0, 0.0, 0.0) if abs(d.x) < 0.9 else cq.Vector(0.0, 1.0, 0.0)
    e1 = ref.cross(d).normalized()
    e2 = d.cross(e1).normalized()
    pl = cq.Plane(origin=origin + d * t_min, xDir=e1, normal=d)
    beam = cq.Workplane(pl).rect(width, width).extrude(t_max - t_min).val()
    inter = solid.intersect(beam)
    if inter.Volume() <= 1e-8:
        return []
    intervals: list[tuple[float, float]] = []
    for s in inter.Solids():
        pts = [(cq.Vector(v.X, v.Y, v.Z) - origin).dot(d) for v in s.Vertices()]
        if pts:
            intervals.append((min(pts), max(pts)))
    intervals.sort()
    merged: list[tuple[float, float]] = []
    for a, b in intervals:
        if not merged or a > merged[-1][1] + 1e-3:
            merged.append((a, b))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
    return merged


def _solid_z_intervals(solid: cq.Shape, x: float, y: float, z_lo: float, z_hi: float) -> list[tuple[float, float]]:
    return _probe_column_intervals(solid, cq.Vector(x, y, 0.0), cq.Vector(0.0, 0.0, 1.0), z_lo, z_hi)


def _intersect_volume(a: cq.Shape, b: cq.Shape) -> float:
    """Compute robust intersection volume between two solids or compounds."""
    sols_a = a.Solids() if len(a.Solids()) > 1 else [a]
    sols_b = b.Solids() if len(b.Solids()) > 1 else [b]
    total = 0.0
    for sa in sols_a:
        bba = sa.BoundingBox()
        for sb in sols_b:
            bbb = sb.BoundingBox()
            if (
                bba.xmax < bbb.xmin - 1e-5
                or bbb.xmax < bba.xmin - 1e-5
                or bba.ymax < bbb.ymin - 1e-5
                or bbb.ymax < bba.ymin - 1e-5
                or bba.zmax < bbb.zmin - 1e-5
                or bbb.zmax < bba.zmin - 1e-5
            ):
                continue
            vol = sa.intersect(sb).Volume()
            if vol > 0.0:
                total += vol
    return total


def _match_hole_sets(
    set_a: list[dict[str, object]],
    set_b: list[dict[str, object]],
    expected_pts: list[tuple[float, float]],
    frame_to_xyz=lambda u, v: cq.Vector(u, v, 0.0),
    axis_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> tuple[float, list[tuple[tuple[float, float], float]]]:
    ad = cq.Vector(*axis_dir).normalized()
    max_err = 0.0
    details = []
    for ex, ey in expected_pts:
        ep = frame_to_xyz(ex, ey)
        best_a = min(set_a, key=lambda h: _perp_dist_point_to_axis(h["origin"], ep, ad))
        best_b = min(set_b, key=lambda h: _perp_dist_point_to_axis(h["origin"], ep, ad))
        err_ab = _perp_dist_point_to_axis(best_a["origin"], best_b["origin"], best_b["dir"])
        err_ae = _perp_dist_point_to_axis(best_a["origin"], ep, ad)
        err_be = _perp_dist_point_to_axis(best_b["origin"], ep, ad)
        err = max(err_ab, err_ae, err_be)
        max_err = max(max_err, err)
        details.append(((ex, ey), err_ab))
    return max_err, details


def _measure_cyl_depth_uvw(shape: cq.Shape, hu: float, hv: float, w_mouth: float, max_depth: float) -> float:
    """Measure exact blind hole depth along -w by locating bottom face hit along hole axis."""
    w_dir = cq.Vector(0.0, p3.SIN_A, p3.COS_A)
    orig = cq.Vector(*p3.uvw_to_xyz(hu, hv, 0.0))
    segs = _probe_column_intervals(shape, orig, w_dir, -0.5, w_mouth + 0.5, width=0.04)
    if not segs:
        return 0.0
    # First segment starts at w=0 exterior bottom plane and ends at blind hole tip
    tip_w = segs[0][1]
    return w_mouth - tip_w


def _extract_alignment_pin_and_slot_metrics(
    top: cq.Shape,
    bot: cq.Shape,
) -> tuple[float, float, float, float, list[dict[str, float]]]:
    """Measure all 6 pill pins (bottom) and slots (top) directly from STEP geometry."""
    max_ctr_err = 0.0
    min_rad_clr = 999.0
    max_rad_clr = 0.0
    min_vert_clr = 999.0
    per_pin: list[dict[str, float]] = []

    for pid, px, py, orient in p3.ALIGNMENT_PINS:
        hx = (p3.SLOT_LEN_3DP if orient == "X" else p3.SLOT_W_3DP) / 2.0 + 0.5
        hy = (p3.SLOT_W_3DP if orient == "X" else p3.SLOT_LEN_3DP) / 2.0 + 0.5

        pin_box = cq.Solid.makeBox(2.0 * hx, 2.0 * hy, 3.0, pnt=cq.Vector(px - hx, py - hy, p3.Z_SEAM + 0.05))
        pbb = bot.intersect(pin_box).BoundingBox()
        pin_slice = cq.Solid.makeBox(2.0 * hx, 2.0 * hy, 0.1, pnt=cq.Vector(px - hx, py - hy, p3.Z_SEAM + 0.1))
        psbb = bot.intersect(pin_slice).BoundingBox()
        pin_cx = 0.5 * (psbb.xmin + psbb.xmax)
        pin_cy = 0.5 * (psbb.ymin + psbb.ymax)
        pin_h = pbb.zmax - p3.Z_SEAM

        slot_air = cq.Solid.makeBox(
            2.0 * hx, 2.0 * hy, p3.SLOT_DEPTH_3DP + 0.5, pnt=cq.Vector(px - hx, py - hy, p3.Z_SEAM)
        )
        slot_void = slot_air.cut(top)
        best_void = min(slot_void.Solids(), key=lambda s: math.hypot(s.Center().x - px, s.Center().y - py))
        sbb = best_void.BoundingBox()
        slot_cx = 0.5 * (sbb.xmin + sbb.xmax)
        slot_cy = 0.5 * (sbb.ymin + sbb.ymax)
        z_hits = _solid_z_intervals(top, px, py, p3.Z_SEAM - 0.1, p3.Z_SEAM + 3.0)
        slot_d = z_hits[0][0] - p3.Z_SEAM if z_hits else 0.0

        ctr_err = math.hypot(pin_cx - slot_cx, pin_cy - slot_cy)
        rad_x = 0.5 * (sbb.xlen - psbb.xlen)
        rad_y = 0.5 * (sbb.ylen - psbb.ylen)
        vert = slot_d - pin_h

        max_ctr_err = max(max_ctr_err, ctr_err)
        min_rad_clr = min(min_rad_clr, rad_x, rad_y)
        max_rad_clr = max(max_rad_clr, rad_x, rad_y)
        min_vert_clr = min(min_vert_clr, vert)
        per_pin.append(
            {
                "id": pid,
                "ctr_err": ctr_err,
                "pin_len": max(psbb.xlen, psbb.ylen),
                "pin_w": min(psbb.xlen, psbb.ylen),
                "pin_h": pin_h,
                "slot_len": max(sbb.xlen, sbb.ylen),
                "slot_w": min(sbb.xlen, sbb.ylen),
                "slot_d": slot_d,
                "rad_x": rad_x,
                "rad_y": rad_y,
                "vert": vert,
            }
        )
    return max_ctr_err, min_rad_clr, max_rad_clr, min_vert_clr, per_pin


def _parse_3mf_unit(threemf_path: Path) -> str:
    """Parse 3D/3dmodel.model inside .3mf archive using lxml and return unit attribute."""
    with zipfile.ZipFile(threemf_path, "r") as zf:
        xml_bytes = zf.read("3D/3dmodel.model")
    root = etree.fromstring(xml_bytes)
    return str(root.get("unit", ""))


def run_verification_3dp() -> tuple[list[CheckResult], dict[str, object]]:
    p3.verify_params_3dp()

    top_step = EXPORT_3DP_DIR / "misc60_top_wkl_3dp.step"
    bot_step = EXPORT_3DP_DIR / "misc60_bottom_3dp.step"
    plate_step = EXPORT_3DP_DIR / "misc60_plate_mx_wkl_3dp_m3.step"
    inserts_step = EXPORT_3DP_DIR / "heat_set_inserts_preview.step"
    udb_step = EXPORT_CNC_DIR / "udb_c3_mounted.step"
    waffling_step = EXPORT_CNC_DIR / "waffling60_envelope.step"

    top = cq.importers.importStep(str(top_step)).val()
    bot = cq.importers.importStep(str(bot_step)).val()
    plate = cq.importers.importStep(str(plate_step)).val()
    inserts = cq.importers.importStep(str(inserts_step)).val()
    udb = cq.importers.importStep(str(udb_step)).val()
    waffling = cq.importers.importStep(str(waffling_step)).val()

    # Load CNC reference parts for weight comparison only
    cnc_top_vol = cq.importers.importStep(str(EXPORT_CNC_DIR / "misc60_top_wkl.step")).val().Volume()
    cnc_bot_vol = cq.importers.importStep(str(EXPORT_CNC_DIR / "misc60_bottom.step")).val().Volume()
    cnc_plate_vol = cq.importers.importStep(str(EXPORT_CNC_DIR / "misc60_plate_mx_wkl.step")).val().Volume()

    results: list[CheckResult] = []
    meta: dict[str, object] = {}

    def add(cat: str, name: str, measured: str, req: str, passed: bool) -> None:
        results.append(CheckResult(cat, name, measured, req, bool(passed)))

    # ==================================================================
    # 1. STEP VALIDITY
    # ==================================================================
    step_volumes: dict[str, float] = {}
    for label, shp, exp_solids in [
        ("misc60_top_wkl_3dp.step", top, 1),
        ("misc60_bottom_3dp.step", bot, 1),
        ("misc60_plate_mx_wkl_3dp_m3.step", plate, 1),
        ("heat_set_inserts_preview.step", inserts, 17),
        ("udb_c3_mounted.step", udb, 9),
        ("waffling60_envelope.step", waffling, 5),
    ]:
        valid = shp.isValid()
        n_sol = len(shp.Solids())
        vol = shp.Volume()
        step_volumes[label] = vol
        add(
            "STEP Validity",
            f"{label}",
            f"isValid={valid}, solids={n_sol}, V={vol:,.2f} mm^3",
            f"isValid=True, solids={exp_solids}",
            valid and n_sol == exp_solids,
        )

    # ==================================================================
    # 2. PAIRWISE INTERFERENCE (< 1e-4 mm^3)
    # ==================================================================
    pairs = [
        ("top_3dp", top, "bottom_3dp", bot),
        ("plate_3dp", plate, "top_3dp", top),
        ("plate_3dp", plate, "bottom_3dp", bot),
        ("udb_c3_mounted", udb, "bottom_3dp", bot),
        ("udb_c3_mounted", udb, "top_3dp", top),
        ("waffling60_envelope", waffling, "bottom_3dp", bot),
        ("waffling60_envelope", waffling, "top_3dp", top),
        ("waffling60_envelope", waffling, "plate_3dp", plate),
    ]
    for n1, s1, n2, s2 in pairs:
        vol = _intersect_volume(s1, s2)
        add(
            "Interference",
            f"({n1}, {n2})",
            f"{vol:.6f} mm^3",
            f"< {INTERFERENCE_VOL_TOL_MM3:.0e} mm^3",
            vol < INTERFERENCE_VOL_TOL_MM3,
        )

    # Virtual 5x M3 ISO 7380 BHCS button heads (Ø5.70 x 1.65 mm below Z_PLATE_BOT = -1.500)
    bhcs_details = []
    bhcs_max_vol = 0.0
    bhcs_min_floor_clr = 999.0
    for tid, tx, ty, _side in p3.PLATE_TABS_3DP:
        z_head_bot = p3.Z_PLATE_BOT - p3.M3_BHCS_HEAD_HEIGHT  # -3.150
        bhcs_cyl = (
            cq.Workplane("XY")
            .workplane(offset=z_head_bot)
            .center(tx, ty)
            .circle(p3.M3_BHCS_HEAD_DIA / 2.0)
            .extrude(p3.M3_BHCS_HEAD_HEIGHT)
            .val()
        )
        iv = _intersect_volume(bhcs_cyl, bot)
        bhcs_max_vol = max(bhcs_max_vol, iv)
        # Measure actual pocket floor directly below head center
        z_ints = _solid_z_intervals(bot, tx, ty, p3.Z_SEAM - 3.0, p3.Z_SEAM + 0.5)
        pocket_floor_z = z_ints[0][1] if z_ints else 0.0
        head_clr = z_head_bot - pocket_floor_z
        bhcs_min_floor_clr = min(bhcs_min_floor_clr, head_clr)
        bhcs_details.append((tid, iv, pocket_floor_z, head_clr))

    add(
        "Interference",
        "5x virtual M3 ISO 7380 BHCS vs bottom_3dp",
        f"max_inter={bhcs_max_vol:.6f} mm^3, min_z_clr={bhcs_min_floor_clr:.3f} mm",
        f"0.000000 (< {INTERFERENCE_VOL_TOL_MM3:.0e}) mm^3, clr > 0.50 mm",
        bhcs_max_vol < INTERFERENCE_VOL_TOL_MM3 and bhcs_min_floor_clr > 0.50,
    )
    meta["bhcs_details"] = bhcs_details

    # ==================================================================
    # 3. HEAT-SET INSERT HOLE AUDIT
    # ==================================================================
    # 3a. 13/13 Top Case blind holes (Ø3.600 x 5.000 mm + 0.30x45° lead-in)
    top_m3_cyls = _extract_cylinders(top, 1.75, 1.85, (0, 0, 1))
    leadin_cones = _extract_cones(top, 45.0, (0.20, 0.40))
    add(
        "Insert Audit",
        "Top 13x M3x4x3 lead-in cones (0.30x45°)",
        f"count={len(leadin_cones)}",
        "count=13",
        len(leadin_cones) == 13,
    )

    top_insert_checks = []
    min_case_top_wall = 999.0
    min_tab_top_wall = 999.0
    max_dia_err_m3 = 0.0
    max_depth_err_m3 = 0.0

    for sid, sx, sy in p3.M3_SCREWS_3DP:
        ep = cq.Vector(sx, sy, 0.0)
        h = min(top_m3_cyls, key=lambda c: _perp_dist_point_to_axis(c["origin"], ep, cq.Vector(0, 0, 1)))
        dia = 2.0 * h["r"]
        # Measure actual blind hole tip from Z_SEAM upward along hole center
        z_above = _solid_z_intervals(top, sx, sy, p3.Z_SEAM, p3.Z_TOP + 0.5)
        hole_tip_z = z_above[0][0]
        outer_top_z = z_above[0][1]
        depth = hole_tip_z - p3.Z_SEAM
        top_wall = outer_top_z - hole_tip_z
        max_dia_err_m3 = max(max_dia_err_m3, abs(dia - p3.JLC_INSERT_M3_HOLE_DIA))
        max_depth_err_m3 = max(max_depth_err_m3, abs(depth - p3.JLC_INSERT_M3_HOLE_DEPTH))
        min_case_top_wall = min(min_case_top_wall, top_wall)
        top_insert_checks.append((f"CASE_{sid}", sx, sy, p3.Z_SEAM, dia, depth, top_wall))

    for tid, tx, ty, side in p3.PLATE_TABS_3DP:
        ep = cq.Vector(tx, ty, 0.0)
        h = min(top_m3_cyls, key=lambda c: _perp_dist_point_to_axis(c["origin"], ep, cq.Vector(0, 0, 1)))
        dia = 2.0 * h["r"]
        z_above = _solid_z_intervals(top, tx, ty, p3.Z_PLATE_TOP, p3.Z_TOP + 0.5)
        hole_tip_z = z_above[0][0]
        outer_top_z = z_above[0][1]
        depth = hole_tip_z - p3.Z_PLATE_TOP
        top_wall = outer_top_z - hole_tip_z
        max_dia_err_m3 = max(max_dia_err_m3, abs(dia - p3.JLC_INSERT_M3_HOLE_DIA))
        max_depth_err_m3 = max(max_depth_err_m3, abs(depth - p3.JLC_INSERT_M3_HOLE_DEPTH))
        min_tab_top_wall = min(min_tab_top_wall, top_wall)
        top_insert_checks.append((f"TAB_{tid}", tx, ty, p3.Z_PLATE_TOP, dia, depth, top_wall))

    add(
        "Insert Audit",
        "Top 13/13 M3x4x3 hole dia & depth",
        f"n={len(top_m3_cyls)}, max_ΔØ={max_dia_err_m3:.4f}, max_Δd={max_depth_err_m3:.4f} mm",
        "n=13, Ø3.600 x 5.000 mm (±0.01/0.02)",
        len(top_m3_cyls) == 13 and max_dia_err_m3 < HOLE_DIA_TOL_MM and max_depth_err_m3 < HOLE_DEPTH_TOL_MM,
    )
    add(
        "Insert Audit",
        "Top case hole roof wall (8x CASE)",
        f"min={min_case_top_wall:.3f} mm",
        ">= 5.70 mm",
        min_case_top_wall >= 5.70 - 1e-3,
    )
    add(
        "Insert Audit",
        "Top plate-tab hole roof wall (5x TAB)",
        f"min={min_tab_top_wall:.3f} mm",
        ">= 2.70 mm",
        min_tab_top_wall >= 2.70 - 1e-3,
    )
    meta["top_insert_checks"] = top_insert_checks

    # 3b. Top Case radial walls >= 3.00 mm (FM1/FM2, FL/FR R10, FL/FR R3, rear tabs -> keywell, front tabs -> 5x45° bevel)
    r_m3 = p3.JLC_INSERT_M3_HOLE_DIA / 2.0  # 1.800 mm
    fm_walls = {}
    flfr_r10_walls = {}
    flfr_r3_walls = {}
    case_outer_min = 999.0
    for sid, sx, sy in p3.M3_SCREWS_3DP:
        d_x = p3.CASE_X_MAX - abs(sx) - r_m3
        d_yf = (sy - p3.CASE_Y_MIN) - r_m3
        d_yr = (p3.CASE_Y_MAX - sy) - r_m3
        case_outer_min = min(case_outer_min, d_x, d_yf, d_yr)
        if sid in ("FM1", "FM2"):
            d_cav = (p3.CAVITY_Y_MIN - sy) - r_m3
            # Also verify with direct 3D solid ray along +Y at z = -0.5 (inside hole barrel)
            ray_segs = _probe_column_intervals(top, cq.Vector(sx, sy + r_m3, -0.5), cq.Vector(0, 1, 0), 0.0, 10.0)
            meas_cav = ray_segs[0][1] - ray_segs[0][0] if ray_segs else 0.0
            fm_walls[sid] = (d_cav, meas_cav, d_yf)
        if sid in ("FL", "FR"):
            # R10 front corner radial wall
            cx10 = p3.CASE_X_MAX - p3.OUTER_R_FRONT
            cy10 = p3.CASE_Y_MIN + p3.OUTER_R_FRONT
            d_r10 = p3.OUTER_R_FRONT - math.hypot(abs(sx) - cx10, sy - cy10) - r_m3
            # R3 front cavity inner corner radial wall
            cx3 = p3.CAVITY_X_MAX - p3.TOP_CAVITY_R
            cy3 = p3.CAVITY_Y_MIN + p3.TOP_CAVITY_R
            d_r3 = math.hypot(abs(sx) - cx3, sy - cy3) - p3.TOP_CAVITY_R - r_m3
            flfr_r10_walls[sid] = d_r10
            flfr_r3_walls[sid] = d_r3

    min_fm_wall = min(v[1] for v in fm_walls.values())
    min_r10_wall = min(flfr_r10_walls.values())
    min_r3_wall = min(flfr_r3_walls.values())
    add(
        "Insert Audit",
        "FM1/FM2 radial wall to front cavity",
        f"FM1={fm_walls['FM1'][1]:.3f}, FM2={fm_walls['FM2'][1]:.3f} mm (front={fm_walls['FM1'][2]:.3f})",
        ">= 3.00 mm",
        min_fm_wall >= 3.00 and min(v[2] for v in fm_walls.values()) >= 3.00,
    )
    add(
        "Insert Audit",
        "FL/FR radial wall to R10 front corner",
        f"FL={flfr_r10_walls['FL']:.3f}, FR={flfr_r10_walls['FR']:.3f} mm",
        ">= 3.00 mm",
        min_r10_wall >= 3.00,
    )
    add(
        "Insert Audit",
        "FL/FR radial wall to R3 cavity corner",
        f"FL={flfr_r3_walls['FL']:.3f}, FR={flfr_r3_walls['FR']:.3f} mm",
        ">= 3.00 mm",
        min_r3_wall >= 3.00,
    )

    # Rear tabs -> keywell (probe directly at Z = +4.5 mm inside blind hole barrel)
    rear_tab_walls = {}
    front_tab_bevel_walls = {}
    z_tip_tab = p3.Z_PLATE_TOP + p3.JLC_INSERT_M3_HOLE_DEPTH  # +5.000
    bevel_inset = z_tip_tab - (p3.Z_TOP - p3.TOP_CHAMFER_FLR)  # 2.300 mm
    bevel_normal_fwd = cq.Vector(0.0, -1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0))

    for tid, tx, ty, side in p3.PLATE_TABS_3DP:
        if side == "REAR":
            ray = _probe_column_intervals(top, cq.Vector(tx, ty - r_m3, z_tip_tab - 0.5), cq.Vector(0, -1, 0), 0.0, 10.0)
            meas_kw = ray[0][1] - ray[0][0] if ray else 0.0
            rear_tab_walls[tid] = meas_kw
        else:
            # Nearest point on hole tip circle (Z = +5.000) toward front bevel (-Y)
            pt_tip_edge = cq.Vector(tx, ty - r_m3, z_tip_tab)
            ray = _probe_column_intervals(top, pt_tip_edge, bevel_normal_fwd, 0.0, 12.0)
            meas_bevel = ray[0][1] - ray[0][0] if ray else 0.0
            # Analytical check for cross-verification
            ana_bevel = ((ty - p3.CASE_Y_MIN) - r_m3 - bevel_inset) / math.sqrt(2.0)
            front_tab_bevel_walls[tid] = (meas_bevel, ana_bevel)

    min_rear_kw = min(rear_tab_walls.values())
    min_front_bev = min(v[0] for v in front_tab_bevel_walls.values())
    add(
        "Insert Audit",
        "Rear plate tabs -> keywell opening",
        ", ".join(f"{k}={v:.3f}" for k, v in rear_tab_walls.items()) + " mm",
        ">= 3.00 mm",
        min_rear_kw >= 3.00,
    )
    add(
        "Insert Audit",
        "Front plate tabs -> 5x45° bevel (perp)",
        ", ".join(f"{k}={v[0]:.3f}" for k, v in front_tab_bevel_walls.items()) + " mm",
        ">= 3.00 mm",
        min_front_bev >= 3.00,
    )
    meta["radial_walls"] = {
        "fm": fm_walls,
        "flfr_r10": flfr_r10_walls,
        "flfr_r3": flfr_r3_walls,
        "rear_tabs_kw": rear_tab_walls,
        "front_tabs_bevel": front_tab_bevel_walls,
        "case_outer_min": case_outer_min,
    }

    # 3c. 4/4 Bottom Case UDB C3 blind holes (Ø3.000 x 3.800 mm normal to 7.5° plane)
    # Filter by face center w < UDB_W_STRIP_TOP_3DP to exclude the 4x R1.50 UDB pocket corner fillets above w=5.500
    tilt_n = (0.0, p3.SIN_A, p3.COS_A)
    w_dir = cq.Vector(*tilt_n)
    bot_r1p5_cyls = _extract_cylinders(bot, 1.45, 1.55, tilt_n)
    bot_m2_cyls = [
        c
        for c in bot_r1p5_cyls
        if p3.xyz_to_uvw(c["face_center"].x, c["face_center"].y, c["face_center"].z)[2]
        < p3.UDB_W_STRIP_TOP_3DP
    ]
    max_dia_err_m2 = 0.0
    max_depth_err_m2 = 0.0
    min_m2_floor = 999.0
    bot_m2_audit = []
    for idx, (hu, hv) in enumerate(p3.UDB_M2_HOLES_UV, start=1):
        ep = cq.Vector(*p3.uvw_to_xyz(hu, hv, p3.UDB_W_STRIP_TOP_3DP))
        h = min(bot_m2_cyls, key=lambda c: _perp_dist_point_to_axis(c["origin"], ep, w_dir))
        dia = 2.0 * h["r"]
        depth = _measure_cyl_depth_uvw(bot, hu, hv, p3.UDB_W_STRIP_TOP_3DP, p3.INSERT_M2_HOLE_DEPTH)
        rem_floor = p3.UDB_W_STRIP_TOP_3DP - depth
        max_dia_err_m2 = max(max_dia_err_m2, abs(dia - p3.INSERT_M2_HOLE_DIA))
        max_depth_err_m2 = max(max_depth_err_m2, abs(depth - p3.INSERT_M2_HOLE_DEPTH))
        min_m2_floor = min(min_m2_floor, rem_floor)
        bot_m2_audit.append((f"UDB_{idx}", hu, hv, dia, depth, rem_floor))
    meta["bot_m2_audit"] = bot_m2_audit

    add(
        "Insert Audit",
        "Bottom 4/4 UDB M2x3.2x3.0 dia & depth",
        f"n={len(bot_m2_cyls)}, max_ΔØ={max_dia_err_m2:.4f}, max_Δd={max_depth_err_m2:.4f} mm",
        "n=4, Ø3.000 x 3.800 mm (±0.01/0.02)",
        len(bot_m2_cyls) == 4 and max_dia_err_m2 < HOLE_DIA_TOL_MM and max_depth_err_m2 < HOLE_DEPTH_TOL_MM,
    )
    add(
        "Insert Audit",
        "Bottom UDB M2 remaining floor (w=0)",
        f"min={min_m2_floor:.3f} mm",
        ">= 1.70 mm",
        min_m2_floor >= 1.70 - 1e-3,
    )

    # Solid raised mounting strips (u in [-11,-4.5] & [+4.5,+11], w=5.500) & central trench (w=5.000)
    strip_w_vals = []
    for su in (-9.5, -6.0, +6.0, +9.5):
        orig = cq.Vector(*p3.uvw_to_xyz(su, -14.0, 0.0))
        segs = _probe_column_intervals(bot, orig, w_dir, -0.5, 8.0)
        strip_w_vals.append(segs[0][1] if segs else -1.0)
    trench_w_vals = []
    for tu in (-3.5, 0.0, +3.5):
        orig = cq.Vector(*p3.uvw_to_xyz(tu, -14.0, 0.0))
        segs = _probe_column_intervals(bot, orig, w_dir, -0.5, 8.0)
        trench_w_vals.append(segs[0][1] if segs else -1.0)
    # Probe trench edges along u at w=5.25, v=-14.0
    t_edge_orig = cq.Vector(*p3.uvw_to_xyz(0.0, -14.0, 5.25))
    t_pos = _probe_column_intervals(bot, t_edge_orig, cq.Vector(1, 0, 0), 0.0, 10.0)[0][0]
    t_neg = -_probe_column_intervals(bot, t_edge_orig, cq.Vector(-1, 0, 0), 0.0, 10.0)[0][0]
    trench_width = t_pos - t_neg
    strips_ok = all(abs(w - 5.500) < 0.01 for w in strip_w_vals)
    trench_ok = all(abs(w - 5.000) < 0.01 for w in trench_w_vals) and abs(trench_width - 9.000) < 0.02
    add(
        "Insert Audit",
        "UDB raised strips & central trench",
        f"strips_w={strip_w_vals[0]:.3f} mm, trench_w={trench_w_vals[0]:.3f} mm, width={trench_width:.3f} mm",
        "strips w=5.500, trench w=5.000 (u=±4.50)",
        strips_ok and trench_ok,
    )

    # ==================================================================
    # 4. 3DP TOLERANCES & CONCENTRICITY
    # ==================================================================
    # 4a. 8x M3 case screws (top vs bottom thru/cb, Ø3.50 / Ø6.40)
    top_case_m3 = [h for h in top_m3_cyls if h["zmin"] < p3.Z_SEAM + 0.5]
    bot_m3_thru = _extract_cylinders(bot, 1.70, 1.80, (0, 0, 1))
    bot_m3_cb = [h for h in _extract_cylinders(bot, 3.15, 3.25, (0, 0, 1)) if h["zmax"] < p3.Z_SEAM - 1.0]
    m3_xy = [(sx, sy) for _, sx, sy in p3.M3_SCREWS_3DP]
    err_m3_thru, _ = _match_hole_sets(top_case_m3, bot_m3_thru, m3_xy)
    err_m3_cb, _ = _match_hole_sets(top_case_m3, bot_m3_cb, m3_xy)
    max_d_thru = max((abs(2 * h["r"] - p3.M3_THRU_DIA_3DP) for h in bot_m3_thru), default=99.0)
    max_d_cb = max((abs(2 * h["r"] - p3.M3_CB_DIA_3DP) for h in bot_m3_cb), default=99.0)
    add(
        "Tolerances",
        "8x M3 case thru/CB concentricity & dia",
        f"n=({len(top_case_m3)},{len(bot_m3_thru)},{len(bot_m3_cb)}), err=({err_m3_thru:.5f},{err_m3_cb:.5f}), ΔØ=({max_d_thru:.4f},{max_d_cb:.4f})",
        f"n=(8,8,8), < {CONCENTRICITY_TOL_MM:.2f} mm, Ø3.50/Ø6.40",
        len(top_case_m3) == 8
        and len(bot_m3_thru) == 8
        and len(bot_m3_cb) == 8
        and err_m3_thru < CONCENTRICITY_TOL_MM
        and err_m3_cb < CONCENTRICITY_TOL_MM
        and max_d_thru < HOLE_DIA_TOL_MM
        and max_d_cb < HOLE_DIA_TOL_MM,
    )

    # 4b. 5x M3 plate tabs (plate vs top vs bottom BHCS relief)
    top_tab_m3 = [h for h in top_m3_cyls if h["zmin"] >= p3.Z_PLATE_TOP - 0.1]
    plate_m3 = _extract_cylinders(plate, 1.55, 1.65, (0, 0, 1))
    bot_bhcs = _extract_cylinders(bot, 3.70, 3.80, (0, 0, 1))
    tab_xy = [(tx, ty) for _, tx, ty, _ in p3.PLATE_TABS_3DP]
    err_pt, _ = _match_hole_sets(plate_m3, top_tab_m3, tab_xy)
    err_pb, _ = _match_hole_sets(plate_m3, bot_bhcs, tab_xy)
    max_d_plate = max((abs(2 * h["r"] - p3.PLATE_TAB_HOLE_DIA_3DP) for h in plate_m3), default=99.0)
    max_d_bhcs = max((abs(2 * h["r"] - p3.PLATE_SCREW_RELIEF_DIA_3DP) for h in bot_bhcs), default=99.0)
    add(
        "Tolerances",
        "5x M3 tab (plate vs top vs BHCS relief)",
        f"n=({len(plate_m3)},{len(top_tab_m3)},{len(bot_bhcs)}), err=({err_pt:.5f},{err_pb:.5f}), Ø=({2*plate_m3[0]['r']:.3f}/{2*bot_bhcs[0]['r']:.3f})",
        f"n=(5,5,5), < {CONCENTRICITY_TOL_MM:.2f} mm, Ø3.20/Ø7.50",
        len(plate_m3) == 5
        and len(top_tab_m3) == 5
        and len(bot_bhcs) == 5
        and err_pt < CONCENTRICITY_TOL_MM
        and err_pb < CONCENTRICITY_TOL_MM
        and max_d_plate < HOLE_DIA_TOL_MM
        and max_d_bhcs < HOLE_DIA_TOL_MM,
    )

    # 4c. 4x M2 UDB C3 concentricity (udb_c3_mounted vs bottom_3dp)
    udb_pcb = max(udb.Solids(), key=lambda s: s.Volume())
    udb_m2 = _extract_cylinders(udb_pcb, 1.05, 1.15, tilt_n)
    err_udb_m2, _ = _match_hole_sets(
        udb_m2,
        bot_m2_cyls,
        p3.UDB_M2_HOLES_UV,
        frame_to_xyz=lambda u, v: cq.Vector(*p3.uvw_to_xyz(u, v, p3.UDB_W_STRIP_TOP_3DP)),
        axis_dir=tilt_n,
    )
    add(
        "Tolerances",
        "4x M2 UDB C3 concentricity (udb vs bot)",
        f"n=({len(udb_m2)},{len(bot_m2_cyls)}), max_err={err_udb_m2:.5f} mm",
        f"n=(4,4), < {CONCENTRICITY_TOL_MM:.2f} mm",
        len(udb_m2) == 4 and len(bot_m2_cyls) == 4 and err_udb_m2 < CONCENTRICITY_TOL_MM,
    )

    # 4d. 6x alignment pins/slots (0.30 mm radial, 0.40 mm vertical clearance)
    max_pin_err, min_rad_clr, max_rad_clr, min_vert_clr, per_pin = _extract_alignment_pin_and_slot_metrics(top, bot)
    add(
        "Tolerances",
        "6x alignment pins vs 3DP slots",
        f"ctr_err={max_pin_err:.5f}, rad={min_rad_clr:.3f}..{max_rad_clr:.3f}, vert={min_vert_clr:.3f} mm",
        "ctr < 0.01, rad=0.30±0.02, vert=0.40±0.02 mm",
        max_pin_err < CONCENTRICITY_TOL_MM
        and abs(min_rad_clr - 0.30) < 0.02
        and abs(min_vert_clr - 0.40) < 0.02,
    )
    meta["alignment_pins"] = per_pin

    # 4e. Rear USB-C obround cutout (10.40 x 4.65 mm, R2.05, centered < 0.05 mm)
    sols_by_vol = sorted(udb.Solids(), key=lambda s: s.Volume(), reverse=True)
    usb_solid = sols_by_vol[1]
    pts_uvw = [p3.xyz_to_uvw(v.X, v.Y, v.Z) for v in usb_solid.Vertices()]
    v_rear = max(pt[1] for pt in pts_uvw)
    rear_pts = [pt for pt in pts_uvw if abs(pt[1] - v_rear) < 0.02]
    sh_u_min, sh_u_max = min(pt[0] for pt in rear_pts), max(pt[0] for pt in rear_pts)
    sh_w_min, sh_w_max = min(pt[2] for pt in rear_pts), max(pt[2] for pt in rear_pts)
    sh_u_ctr = 0.5 * (sh_u_min + sh_u_max)
    sh_w_ctr = 0.5 * (sh_w_min + sh_w_max)

    v_mid_wall = p3.UDB_V_BAY_BACK - 0.75
    slot_orig = cq.Vector(*p3.uvw_to_xyz(sh_u_ctr, v_mid_wall, sh_w_ctr))
    u_dir = cq.Vector(1.0, 0.0, 0.0)
    v_dir = cq.Vector(0.0, p3.COS_A, -p3.SIN_A)

    hit_up = _probe_column_intervals(bot, slot_orig, u_dir, 0.0, 10.0)[0][0]
    hit_un = -_probe_column_intervals(bot, slot_orig, -u_dir, 0.0, 10.0)[0][0]
    hit_wp = _probe_column_intervals(bot, slot_orig, w_dir, 0.0, 8.0)[0][0]
    hit_wn = -_probe_column_intervals(bot, slot_orig, -w_dir, 0.0, 8.0)[0][0]

    usb_slot_w = hit_up - hit_un
    usb_slot_h = hit_wp - hit_wn
    usb_offset = math.hypot(0.5 * (hit_up + hit_un), 0.5 * (hit_wp + hit_wn))

    # Extract USB-C slot fillet radius R2.05 along v_dir
    usb_fillets = _extract_cylinders(bot, 2.00, 2.10, (v_dir.x, v_dir.y, v_dir.z))
    usb_r_vals = [h["r"] for h in usb_fillets]
    usb_r_ok = len(usb_r_vals) == 4 and all(abs(r - p3.USB_SLOT_R_3DP) < 0.01 for r in usb_r_vals)
    usb_r_avg = float(np.mean(usb_r_vals)) if usb_r_vals else 0.0
    clr_u = min(hit_up - 0.5 * (sh_u_max - sh_u_min), -hit_un - 0.5 * (sh_u_max - sh_u_min))
    clr_w = min(hit_wp - 0.5 * (sh_w_max - sh_w_min), -hit_wn - 0.5 * (sh_w_max - sh_w_min))

    add(
        "Tolerances",
        "Rear USB-C obround cutout & centering",
        f"{usb_slot_w:.3f}x{usb_slot_h:.3f} R{usb_r_avg:.3f} (nR={len(usb_r_vals)}), off={usb_offset:.5f}, clr=({clr_u:.3f},{clr_w:.3f})",
        f"10.40x4.65 R2.05 (nR=4), off < {USB_CENTER_TOL_MM:.2f} mm",
        abs(usb_slot_w - p3.USB_SLOT_W_3DP) < 0.02
        and abs(usb_slot_h - p3.USB_SLOT_H_3DP) < 0.02
        and usb_r_ok
        and usb_offset < USB_CENTER_TOL_MM,
    )

    # ==================================================================
    # 5. MESH WATERTIGHTNESS, BUILD ENVELOPES & WEIGHT ESTIMATES
    # ==================================================================
    mesh_to_step = {
        "misc60_top_wkl_3dp.stl": ("misc60_top_wkl_3dp.step", top_step),
        "misc60_top_wkl_3dp.3mf": ("misc60_top_wkl_3dp.step", top_step),
        "misc60_bottom_3dp.stl": ("misc60_bottom_3dp.step", bot_step),
        "misc60_bottom_3dp.3mf": ("misc60_bottom_3dp.step", bot_step),
        "misc60_plate_mx_wkl_3dp_m3.stl": ("misc60_plate_mx_wkl_3dp_m3.step", plate_step),
        "misc60_plate_mx_wkl_3dp_m3.3mf": ("misc60_plate_mx_wkl_3dp_m3.step", plate_step),
    }

    mesh_files = sorted(
        f for f in EXPORT_3DP_DIR.iterdir() if f.is_file() and f.suffix.lower() in (".stl", ".3mf")
    )
    mesh_report: list[dict[str, object]] = []
    for mf in mesh_files:
        mesh = trimesh.load(str(mf), force="mesh")
        wt = bool(mesh.is_watertight)
        is_vol = bool(mesh.is_volume)
        faces = int(len(mesh.faces))
        m_vol = float(mesh.volume)
        step_name, _ = mesh_to_step[mf.name]
        s_vol = step_volumes[step_name]
        rel_err = abs(m_vol - s_vol) / s_vol
        unit_ok = True
        unit_str = "stl"
        if mf.suffix.lower() == ".3mf":
            unit_str = _parse_3mf_unit(mf)
            unit_ok = unit_str == "millimeter"
        ok = wt and is_vol and rel_err < MESH_VOL_REL_TOL and unit_ok
        add(
            "Mesh QC",
            mf.name,
            f"wt={wt}, vol_ok={is_vol}, faces={faces:,}, ΔV={rel_err*100:.4f}%"
            + (f", unit={unit_str}" if mf.suffix.lower() == ".3mf" else ""),
            "wt=True, vol_ok=True, ΔV < 0.1%" + (", unit=mm" if mf.suffix.lower() == ".3mf" else ""),
            ok,
        )
        mesh_report.append(
            {
                "file": mf.name,
                "bytes": mf.stat().st_size,
                "faces": faces,
                "watertight": wt,
                "is_volume": is_vol,
                "mesh_vol_mm3": m_vol,
                "step_vol_mm3": s_vol,
                "rel_err_pct": rel_err * 100.0,
                "unit": unit_str,
            }
        )
    meta["meshes"] = mesh_report

    # Check bottom M3 CB shoulder thickness (3.000 mm)
    min_cb_shoulder = 999.0
    for _sid, sx, sy in p3.M3_SCREWS_3DP:
        z_sh = _solid_z_intervals(bot, sx + 2.2, sy, p3.M3_CB_TOP_Z_3DP - 0.5, p3.Z_SEAM + 0.1)
        if z_sh:
            min_cb_shoulder = min(min_cb_shoulder, z_sh[-1][1] - z_sh[-1][0])
    add(
        "Tolerances",
        "Bottom 8x M3 CB shoulder thickness",
        f"min={min_cb_shoulder:.3f} mm",
        ">= 2.50 mm",
        min_cb_shoulder >= 2.50,
    )

    # Build envelope checks (all 3 printed parts vs MJF_PA12, SLS_PA12, SLA_9000R)
    envelope_report: list[dict[str, object]] = []
    for pname, shp in [("top_3dp", top), ("bottom_3dp", bot), ("plate_3dp", plate)]:
        bb = shp.BoundingBox()
        dims = (bb.xlen, bb.ylen, bb.zlen)
        fits_all = True
        fit_summary = []
        for mat, env in p3.JLC_BUILD_VOLUMES_MM.items():
            # Allow checking raw axis orientation (X<=env_x, Y<=env_y, Z<=env_z)
            fits = dims[0] <= env[0] and dims[1] <= env[1] and dims[2] <= env[2]
            fits_all = fits_all and fits
            fit_summary.append(f"{mat}:{'OK' if fits else 'NO'}")
        add(
            "Build Envelope",
            f"{pname} vs JLC3DP printers",
            f"{dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm ({', '.join(fit_summary)})",
            "Fits MJF/SLS/SLA build volumes",
            fits_all,
        )
        envelope_report.append({"part": pname, "dims_mm": dims, "fits_all": fits_all})
    meta["envelopes"] = envelope_report

    # Weight estimates
    top_v = step_volumes["misc60_top_wkl_3dp.step"]
    bot_v = step_volumes["misc60_bottom_3dp.step"]
    plate_v = step_volumes["misc60_plate_mx_wkl_3dp_m3.step"]
    ins_v = step_volumes["heat_set_inserts_preview.step"]

    brass_g = ins_v * 1e-3 * p3.DENSITY_BRASS_G_CM3
    weights = {
        "top_3dp": {
            "vol_cm3": top_v * 1e-3,
            "mjf_pa12_g": top_v * 1e-3 * p3.DENSITY_PA12_MJF_G_CM3,
            "sla_9000r_g": top_v * 1e-3 * p3.DENSITY_RESIN_9000R_G_CM3,
            "cnc_al6061_g": cnc_top_vol * 1e-3 * AL6061_DENSITY_G_CM3,
            "cnc_vol_cm3": cnc_top_vol * 1e-3,
        },
        "bottom_3dp": {
            "vol_cm3": bot_v * 1e-3,
            "mjf_pa12_g": bot_v * 1e-3 * p3.DENSITY_PA12_MJF_G_CM3,
            "sla_9000r_g": bot_v * 1e-3 * p3.DENSITY_RESIN_9000R_G_CM3,
            "cnc_al6061_g": cnc_bot_vol * 1e-3 * AL6061_DENSITY_G_CM3,
            "cnc_vol_cm3": cnc_bot_vol * 1e-3,
        },
        "plate_3dp": {
            "vol_cm3": plate_v * 1e-3,
            "mjf_pa12_g": plate_v * 1e-3 * p3.DENSITY_PA12_MJF_G_CM3,
            "sla_9000r_g": plate_v * 1e-3 * p3.DENSITY_RESIN_9000R_G_CM3,
            "cnc_al6061_g": cnc_plate_vol * 1e-3 * AL6061_DENSITY_G_CM3,
            "cnc_vol_cm3": cnc_plate_vol * 1e-3,
        },
        "inserts_17x_brass": {
            "vol_cm3": ins_v * 1e-3,
            "mass_g": brass_g,
        },
    }
    meta["weights"] = weights

    return results, meta


def print_summary(results: list[CheckResult], meta: dict[str, object]) -> None:
    hdr = f"{'Status':<6} | {'Category':<14} | {'Check':<42} | {'Measured':<56} | {'Requirement'}"
    sep = "-" * len(hdr)
    print(hdr)
    print(sep)
    for r in results:
        st = "PASS" if r.passed else "FAIL"
        print(f"{st:<6} | {r.category:<14} | {r.name:<42} | {r.measured:<56} | {r.requirement}")
    print(sep)
    n_pass = sum(1 for r in results if r.passed)
    print(f"TOTAL: {n_pass}/{len(results)} CHECKS PASSED")

    print("\n--- BHCS Virtual Screw Head Relief Details ---")
    for tid, iv, pfloor, hclr in meta["bhcs_details"]:
        print(f"  {tid:<2s}: inter={iv:.6f} mm^3 | pocket_floor_Z={pfloor:.3f} mm | head_bot_clr={hclr:.3f} mm")

    print("\n--- Top Case 13x M3x4x3 Blind Hole Audit ---")
    for name, x, y, zm, dia, depth, wall in meta["top_insert_checks"]:
        print(f"  {name:<8s}: ({x:8.3f}, {y:7.3f}) mouth_Z={zm:6.3f} | Ø{dia:.3f} x {depth:.3f} mm | roof_wall={wall:.3f} mm")

    print("\n--- Radial Wall Spot-Checks ---")
    rw = meta["radial_walls"]
    print(f"  FM1/FM2 cavity (ana/ray)  : FM1={rw['fm']['FM1'][0]:.3f}/{rw['fm']['FM1'][1]:.3f}, FM2={rw['fm']['FM2'][0]:.3f}/{rw['fm']['FM2'][1]:.3f} mm")
    print(f"  FL/FR R10 outer / R3 cav  : R10=({rw['flfr_r10']['FL']:.3f},{rw['flfr_r10']['FR']:.3f}), R3=({rw['flfr_r3']['FL']:.3f},{rw['flfr_r3']['FR']:.3f}) mm")
    print(f"  Case outer min wall       : {rw['case_outer_min']:.3f} mm")
    print(f"  Rear tabs -> keywell      : " + ", ".join(f"{k}={v:.3f}" for k, v in rw["rear_tabs_kw"].items()) + " mm")
    print(f"  Front tabs -> bevel (ray/ana): " + ", ".join(f"{k}={v[0]:.3f}/{v[1]:.3f}" for k, v in rw["front_tabs_bevel"].items()) + " mm")

    print("\n--- Bottom Case 4x UDB M2x3.2x3.0 Blind Hole Audit ---")
    for name, hu, hv, dia, depth, rem in meta["bot_m2_audit"]:
        print(f"  {name:<6s}: (u={hu:6.2f}, v={hv:7.2f}) mouth_w={p3.UDB_W_STRIP_TOP_3DP:.3f} | Ø{dia:.3f} x {depth:.3f} mm | rem_floor={rem:.3f} mm")

    print("\n--- 6x Alignment Pins / Slots ---")
    for row in meta["alignment_pins"]:
        print(
            f"  {row['id']:<7s}: err={row['ctr_err']:.5f} | pin={row['pin_len']:.2f}x{row['pin_w']:.2f}x{row['pin_h']:.2f} "
            f"| slot={row['slot_len']:.2f}x{row['slot_w']:.2f}x{row['slot_d']:.2f} | rad=({row['rad_x']:.3f},{row['rad_y']:.3f}) | vert={row['vert']:.3f}"
        )

    print("\n--- Weight Estimates ---")
    w = meta["weights"]
    shell_mjf = w["top_3dp"]["mjf_pa12_g"] + w["bottom_3dp"]["mjf_pa12_g"]
    shell_9000r = w["top_3dp"]["sla_9000r_g"] + w["bottom_3dp"]["sla_9000r_g"]
    shell_al = w["top_3dp"]["cnc_al6061_g"] + w["bottom_3dp"]["cnc_al6061_g"]
    ins_g = w["inserts_17x_brass"]["mass_g"]
    print(f"  Top Case 3DP     : {w['top_3dp']['vol_cm3']:7.2f} cm^3 | MJF PA12={w['top_3dp']['mjf_pa12_g']:6.2f} g | 9000R={w['top_3dp']['sla_9000r_g']:6.2f} g | (CNC Al6061={w['top_3dp']['cnc_al6061_g']:6.2f} g)")
    print(f"  Bottom Case 3DP  : {w['bottom_3dp']['vol_cm3']:7.2f} cm^3 | MJF PA12={w['bottom_3dp']['mjf_pa12_g']:6.2f} g | 9000R={w['bottom_3dp']['sla_9000r_g']:6.2f} g | (CNC Al6061={w['bottom_3dp']['cnc_al6061_g']:6.2f} g)")
    print(f"  Plate M3 1.5 mm  : {w['plate_3dp']['vol_cm3']:7.2f} cm^3 | MJF PA12={w['plate_3dp']['mjf_pa12_g']:6.2f} g | 9000R={w['plate_3dp']['sla_9000r_g']:6.2f} g | (CNC Al6061={w['plate_3dp']['cnc_al6061_g']:6.2f} g)")
    print(f"  17x Brass Inserts: {w['inserts_17x_brass']['vol_cm3']:7.3f} cm^3 | Brass={ins_g:6.2f} g")
    print(f"  Shells + Inserts : MJF PA12={shell_mjf + ins_g:6.2f} g | 9000R={shell_9000r + ins_g:6.2f} g | (CNC Al6061 shells={shell_al:6.2f} g)")
    print(f"  Full (+Al Plate) : MJF PA12={shell_mjf + ins_g + w['plate_3dp']['cnc_al6061_g']:6.2f} g | 9000R={shell_9000r + ins_g + w['plate_3dp']['cnc_al6061_g']:6.2f} g | (CNC Al6061 total={shell_al + w['plate_3dp']['cnc_al6061_g']:6.2f} g)")


if __name__ == "__main__":
    res, meta = run_verification_3dp()
    print_summary(res, meta)
    if not all(r.passed for r in res):
        sys.exit(1)
