"""Automated geometric, interference, concentricity, clearance, and DFM verifier
for the Miscellaneous60 assembly.

Loads exported STEP artifacts directly:
  - export/misc60_top_wkl.step
  - export/misc60_bottom.step
  - export/misc60_plate_mx_wkl.step
  - export/udb_c3_mounted.step
  - export/waffling60_envelope.step
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import cadquery as cq
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder

from cad import params as p

AL6061_DENSITY_G_PER_CM3 = 2.70
INTERFERENCE_VOL_TOL_MM3 = 1e-4
CONCENTRICITY_TOL_MM = 0.02
PIN_SLOT_CENTER_TOL_MM = 0.01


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
    """Extract unique cylindrical hole/boss axes within radius range."""
    found: list[dict[str, object]] = []
    axis_vec = cq.Vector(*axis_target).normalized() if axis_target else None

    for f in shape.Faces():
        surf = BRepAdaptor_Surface(f.wrapped)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder()
        r = cyl.Radius()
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

        # Deduplicate coaxial cylinders with matching radius
        is_dup = False
        for item in found:
            if abs(item["r"] - r) > 0.01:
                continue
            prev_orig = item["origin"]
            diff = origin - prev_orig
            perp = diff - d_vec * diff.dot(d_vec)
            if perp.Length < 0.01:
                # Merge z bounds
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
                }
            )
    return found


def _perp_dist_point_to_axis(pt: cq.Vector, axis_origin: cq.Vector, axis_dir: cq.Vector) -> float:
    d = axis_dir.normalized()
    v = pt - axis_origin
    perp = v - d * v.dot(d)
    return perp.Length


def _probe_column_intervals(
    solid: cq.Shape,
    origin: cq.Vector,
    direction: cq.Vector,
    t_min: float,
    t_max: float,
    width: float = 0.04,
) -> list[tuple[float, float]]:
    """Probe solid along a line segment origin + t * direction, returning occupied t-intervals."""
    d = direction.normalized()
    # Orthonormal basis (e1, e2, d)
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
    # Merge touching intervals
    merged: list[tuple[float, float]] = []
    for a, b in intervals:
        if not merged or a > merged[-1][1] + 1e-3:
            merged.append((a, b))
        else:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
    return merged


def _solid_z_intervals(solid: cq.Shape, x: float, y: float, z_lo: float, z_hi: float) -> list[tuple[float, float]]:
    return _probe_column_intervals(
        solid,
        cq.Vector(x, y, 0.0),
        cq.Vector(0.0, 0.0, 1.0),
        z_lo,
        z_hi,
        width=0.04,
    )


def _intersect_volume(a: cq.Shape, b: cq.Shape) -> float:
    """Compute robust intersection volume between two solids or compounds."""
    sols_a = a.Solids() if len(a.Solids()) > 1 else [a]
    sols_b = b.Solids() if len(b.Solids()) > 1 else [b]
    total = 0.0
    for sa in sols_a:
        bba = sa.BoundingBox()
        for sb in sols_b:
            bbb = sb.BoundingBox()
            # Fast AABB rejection
            if (
                bba.xmax < bbb.xmin - 1e-5
                or bbb.xmax < bba.xmin - 1e-5
                or bba.ymax < bbb.ymin - 1e-5
                or bbb.ymax < bba.ymin - 1e-5
                or bba.zmax < bbb.zmin - 1e-5
                or bbb.zmax < bba.zmin - 1e-5
            ):
                continue
            inter = sa.intersect(sb)
            vol = inter.Volume()
            if vol > 0.0:
                total += vol
    return total


def _match_hole_sets(
    set_a: list[dict[str, object]],
    set_b: list[dict[str, object]],
    expected_xy_or_uv: list[tuple[float, float]],
    frame_to_xyz=lambda u, v: cq.Vector(u, v, 0.0),
    axis_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> tuple[float, list[tuple[tuple[float, float], float]]]:
    """Match two cylindrical hole lists to expected centers and compute max coaxial error."""
    ad = cq.Vector(*axis_dir).normalized()
    max_err = 0.0
    details = []
    for ex, ey in expected_xy_or_uv:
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


def _extract_alignment_pin_and_slot_centers(
    top: cq.Shape,
    bot: cq.Shape,
) -> tuple[list[tuple[str, float, float, float, float, float]], list[tuple[str, float, float, float, float, float]]]:
    """Measure each pill pin on bottom_case and slot on top_case by local bounding boxes."""
    pins_info = []
    slots_info = []
    for pid, px, py, orient in p.ALIGNMENT_PINS:
        hx = (p.SLOT_LEN if orient == "X" else p.SLOT_W) / 2.0 + 0.5
        hy = (p.SLOT_W if orient == "X" else p.SLOT_LEN) / 2.0 + 0.5

        # Bottom pin: isolate geometry strictly above Z_SEAM + 0.05
        pin_box = cq.Solid.makeBox(
            2.0 * hx, 2.0 * hy, 3.0, pnt=cq.Vector(px - hx, py - hy, p.Z_SEAM + 0.05)
        )
        pin_inter = bot.intersect(pin_box)
        pbb = pin_inter.BoundingBox()
        # Account for top chamfer by measuring near Z_SEAM + 0.1
        pin_slice = cq.Solid.makeBox(
            2.0 * hx, 2.0 * hy, 0.1, pnt=cq.Vector(px - hx, py - hy, p.Z_SEAM + 0.1)
        )
        psbb = bot.intersect(pin_slice).BoundingBox()
        pins_info.append(
            (
                pid,
                0.5 * (psbb.xmin + psbb.xmax),
                0.5 * (psbb.ymin + psbb.ymax),
                psbb.xlen,
                psbb.ylen,
                pbb.zmax - p.Z_SEAM,
            )
        )

        # Top slot: subtract top_case from a local air box above Z_SEAM to recover exact void solid
        slot_air = cq.Solid.makeBox(
            2.0 * hx, 2.0 * hy, p.SLOT_DEPTH + 0.5, pnt=cq.Vector(px - hx, py - hy, p.Z_SEAM)
        )
        slot_void = slot_air.cut(top)
        # Keep only void inside slot perimeter (closest solid to center)
        void_solids = slot_void.Solids()
        best_void = min(
            void_solids,
            key=lambda s: math.hypot(s.Center().x - px, s.Center().y - py),
        )
        sbb = best_void.BoundingBox()
        # Measure slot height cleanly via vertical probe at center
        z_hits = _solid_z_intervals(top, px, py, p.Z_SEAM - 0.1, p.Z_SEAM + 3.0)
        slot_depth = z_hits[0][0] - p.Z_SEAM if z_hits else 0.0
        slots_info.append(
            (
                pid,
                0.5 * (sbb.xmin + sbb.xmax),
                0.5 * (sbb.ymin + sbb.ymax),
                sbb.xlen,
                sbb.ylen,
                slot_depth,
            )
        )
    return pins_info, slots_info


def run_verification() -> tuple[list[CheckResult], dict[str, object]]:
    export_dir = REPO_ROOT / "export"
    top = cq.importers.importStep(str(export_dir / "misc60_top_wkl.step")).val()
    bot = cq.importers.importStep(str(export_dir / "misc60_bottom.step")).val()
    plate = cq.importers.importStep(str(export_dir / "misc60_plate_mx_wkl.step")).val()
    udb = cq.importers.importStep(str(export_dir / "udb_c3_mounted.step")).val()
    waffling = cq.importers.importStep(str(export_dir / "waffling60_envelope.step")).val()

    results: list[CheckResult] = []
    meta: dict[str, object] = {}

    def add(cat: str, name: str, measured: str, req: str, passed: bool) -> None:
        results.append(CheckResult(cat, name, measured, req, bool(passed)))

    # ------------------------------------------------------------------
    # 1. SOLID VALIDITY & MASS ESTIMATES
    # ------------------------------------------------------------------
    masses = {}
    for label, shp, exp_solids in [
        ("top_case", top, 1),
        ("bottom_case", bot, 1),
        ("plate", plate, 1),
        ("udb_c3_mounted", udb, 9),
        ("waffling60_envelope", waffling, 5),
    ]:
        valid = shp.isValid()
        n_sol = len(shp.Solids())
        vol_mm3 = shp.Volume()
        mass_g = vol_mm3 / 1000.0 * AL6061_DENSITY_G_PER_CM3
        masses[label] = {"volume_mm3": round(vol_mm3, 2), "mass_al6061_g": round(mass_g, 2), "solids": n_sol}
        add(
            "Validity",
            f"{label} BRep valid & solid count",
            f"valid={valid}, solids={n_sol}, vol={vol_mm3:.1f} mm^3",
            f"valid=True, solids={exp_solids}",
            valid and n_sol == exp_solids,
        )
    meta["mass_estimates"] = masses

    # Overall envelope check
    top_bb = top.BoundingBox()
    bot_bb = bot.BoundingBox()
    plate_bb = plate.BoundingBox()
    add(
        "Envelope",
        "Assembled outer W x D",
        f"{top_bb.xlen:.3f} x {top_bb.ylen:.3f} mm",
        f"{p.CASE_W:.3f} x {p.CASE_D:.3f} mm (±0.02)",
        abs(top_bb.xlen - p.CASE_W) < 0.02 and abs(top_bb.ylen - p.CASE_D) < 0.02
        and abs(bot_bb.xlen - p.CASE_W) < 0.02 and abs(bot_bb.ylen - p.CASE_D) < 0.02,
    )

    # ------------------------------------------------------------------
    # 2. PAIRWISE SOLID-SOLID INTERFERENCE
    # ------------------------------------------------------------------
    pairs = [
        ("top_case", top, "bottom_case", bot),
        ("plate", plate, "top_case", top),
        ("plate", plate, "bottom_case", bot),
        ("udb_c3", udb, "bottom_case", bot),
        ("udb_c3", udb, "top_case", top),
        ("waffling60_envelope", waffling, "bottom_case", bot),
        ("waffling60_envelope", waffling, "top_case", top),
        ("waffling60_envelope", waffling, "plate", plate),
        ("udb_c3", udb, "waffling60_envelope", waffling),
    ]
    for n1, s1, n2, s2 in pairs:
        vol = _intersect_volume(s1, s2)
        add(
            "Interference",
            f"{n1} vs {n2}",
            f"{vol:.6f} mm^3",
            f"< {INTERFERENCE_VOL_TOL_MM3:.0e} mm^3",
            vol < INTERFERENCE_VOL_TOL_MM3,
        )

    # Identify individual Waffling60 envelope components by bounding box for explicit callout
    w_solids = waffling.Solids()
    # Map by unique centroid/size
    w_named: dict[str, cq.Solid] = {}
    for ws in w_solids:
        wb = ws.BoundingBox()
        if wb.xlen > 280.0:
            w_named["pcb_substrate"] = ws
        elif wb.xlen > 200.0:
            w_named["kailh_sockets"] = ws
        elif wb.ymin > 38.0:
            w_named["con301_usb"] = ws
        elif wb.ymin > 20.0:
            w_named["con302_jst"] = ws
        else:
            w_named["u301_mcu"] = ws

    for comp_name in ["con301_usb", "con302_jst", "kailh_sockets", "u301_mcu"]:
        cs = w_named[comp_name]
        v_bot = _intersect_volume(cs, bot)
        v_top = _intersect_volume(cs, top)
        v_udb = _intersect_volume(cs, udb)
        v_max = max(v_bot, v_top, v_udb)
        add(
            "Interference",
            f"component {comp_name} vs case/udb",
            f"bot={v_bot:.6f}, top={v_top:.6f}, udb={v_udb:.6f} mm^3",
            f"< {INTERFERENCE_VOL_TOL_MM3:.0e} mm^3",
            v_max < INTERFERENCE_VOL_TOL_MM3,
        )

    # ------------------------------------------------------------------
    # 3. CONCENTRICITY CHECKS (< 0.02 mm)
    # ------------------------------------------------------------------
    # 3a. 8x M3 screws
    top_m3 = _extract_cylinders(top, 1.20, 1.30, (0, 0, 1))
    bot_m3_thru = _extract_cylinders(bot, 1.60, 1.70, (0, 0, 1))
    # Exclude internal R3.0 cavity corner fillets (zmax = Z_SEAM = -3.000); CB tops are at -6.000
    bot_m3_cb = [h for h in _extract_cylinders(bot, 2.95, 3.05, (0, 0, 1)) if h["zmax"] < p.Z_SEAM - 1.0]
    m3_xy = [(x, y) for _, x, y in p.M3_SCREWS]
    m3_thru_err, _ = _match_hole_sets(top_m3, bot_m3_thru, m3_xy)
    m3_cb_err, _ = _match_hole_sets(top_m3, bot_m3_cb, m3_xy)
    add(
        "Concentricity",
        "8x M3 tap (top) vs thru (bot)",
        f"n=({len(top_m3)},{len(bot_m3_thru)}), max_err={m3_thru_err:.5f} mm",
        f"n=(8,8), < {CONCENTRICITY_TOL_MM:.2f} mm",
        len(top_m3) == 8 and len(bot_m3_thru) == 8 and m3_thru_err < CONCENTRICITY_TOL_MM,
    )
    add(
        "Concentricity",
        "8x M3 tap (top) vs counterbore (bot)",
        f"n=({len(top_m3)},{len(bot_m3_cb)}), max_err={m3_cb_err:.5f} mm",
        f"n=(8,8), < {CONCENTRICITY_TOL_MM:.2f} mm",
        len(top_m3) == 8 and len(bot_m3_cb) == 8 and m3_cb_err < CONCENTRICITY_TOL_MM,
    )

    # 3b. 5x M2.5 plate tabs (exclude outer rear R1.0 corner fillets)
    top_m2p5 = _extract_cylinders(top, 1.02, 1.06, (0, 0, 1))
    plate_m2p5 = _extract_cylinders(plate, 1.30, 1.40, (0, 0, 1))
    tab_xy = [(x, y) for _, x, y, _ in p.PLATE_TABS]
    m2p5_err, _ = _match_hole_sets(top_m2p5, plate_m2p5, tab_xy)
    add(
        "Concentricity",
        "5x M2.5 plate holes vs top taps",
        f"n=({len(plate_m2p5)},{len(top_m2p5)}), max_err={m2p5_err:.5f} mm",
        f"n=(5,5), < {CONCENTRICITY_TOL_MM:.2f} mm",
        len(plate_m2p5) == 5 and len(top_m2p5) == 5 and m2p5_err < CONCENTRICITY_TOL_MM,
    )

    # 3c. 4x M2 UDB C3 holes (normal to 7.5 deg plane)
    tilt_n = (0.0, p.SIN_A, p.COS_A)
    bot_m2 = _extract_cylinders(bot, 0.75, 0.85, tilt_n)
    udb_pcb = max(udb.Solids(), key=lambda s: s.Volume())
    udb_m2 = _extract_cylinders(udb_pcb, 1.05, 1.15, tilt_n)
    m2_err, _ = _match_hole_sets(
        udb_m2,
        bot_m2,
        p.UDB_M2_HOLES_UV,
        frame_to_xyz=lambda u, v: cq.Vector(*p.uvw_to_xyz(u, v, p.UDB_W_PCB_BOT)),
        axis_dir=tilt_n,
    )
    add(
        "Concentricity",
        "4x M2 UDB C3 holes vs bot taps",
        f"n=({len(udb_m2)},{len(bot_m2)}), max_err={m2_err:.5f} mm",
        f"n=(4,4), < {CONCENTRICITY_TOL_MM:.2f} mm",
        len(udb_m2) == 4 and len(bot_m2) == 4 and m2_err < CONCENTRICITY_TOL_MM,
    )

    # 3d. 6x pill alignment pins vs slots
    pins_info, slots_info = _extract_alignment_pin_and_slot_centers(top, bot)
    max_pin_ctr_err = 0.0
    min_rad_clr = 999.0
    min_vert_clr = 999.0
    for (pid, px, py, pw, pl, ph), (_sid, sx, sy, sw, sl, sd) in zip(pins_info, slots_info):
        max_pin_ctr_err = max(max_pin_ctr_err, math.hypot(px - sx, py - sy))
        min_rad_clr = min(min_rad_clr, 0.5 * (sw - pw), 0.5 * (sl - pl))
        min_vert_clr = min(min_vert_clr, sd - ph)
    add(
        "Concentricity",
        "6x alignment pin vs slot centers",
        f"max_err={max_pin_ctr_err:.5f} mm, rad_clr={min_rad_clr:.3f} mm, vert_clr={min_vert_clr:.3f} mm",
        f"ctr < {PIN_SLOT_CENTER_TOL_MM:.2f}, rad >= 0.14, vert >= 0.19 mm",
        max_pin_ctr_err < PIN_SLOT_CENTER_TOL_MM and min_rad_clr >= 0.14 and min_vert_clr >= 0.19,
    )

    # ------------------------------------------------------------------
    # 4. CLEARANCE & FUNCTIONAL CHECKS
    # ------------------------------------------------------------------
    pcb_bb = w_named["pcb_substrate"].BoundingBox()
    kailh_bb = w_named["kailh_sockets"].BoundingBox()
    con301_bb = w_named["con301_usb"].BoundingBox()
    con302_bb = w_named["con302_jst"].BoundingBox()

    # 4a. Bezel lip height
    bezel_lip = top_bb.zmax - plate_bb.zmax
    add("Clearance", "Bezel lip (Z_TOP - Z_PLATE_TOP)", f"{bezel_lip:.3f} mm", ">= 7.50 mm", bezel_lip >= 7.5)

    # 4b. Cherry MX plate-top to PCB-top
    mx_gap = plate_bb.zmax - pcb_bb.zmax
    add("Clearance", "MX plate-top to PCB-top", f"{mx_gap:.4f} mm", "5.000 ± 0.010 mm", abs(mx_gap - 5.0) < 0.01)

    # 4c. Hot-swap socket bottom to floor (main + step 1 + step 2)
    z_floor_main = _solid_z_intervals(bot, 0.0, 0.0, -25.0, -3.0)[-1][1]
    z_floor_step1 = _solid_z_intervals(bot, 0.0, -45.5, -25.0, -3.0)[-1][1]
    z_floor_step2 = _solid_z_intervals(bot, 0.0, -40.5, -25.0, -3.0)[-1][1]
    ks_to_main = kailh_bb.zmin - z_floor_main
    ks_to_step2 = kailh_bb.zmin - z_floor_step2
    add(
        "Clearance",
        "Kailh socket bottom -> main floor",
        f"{ks_to_main:.3f} mm (step2={ks_to_step2:.3f}, step1_z={z_floor_step1:.3f})",
        ">= 2.00 mm (main)",
        ks_to_main >= 2.0 and ks_to_step2 >= 1.0,
    )

    # 4d. JST-SH bottom to floor
    jx, jy = p.WAFFLING_CON302_JST_CENTER
    z_floor_jst = _solid_z_intervals(bot, jx, jy, -25.0, -3.0)[-1][1]
    jst_to_floor = con302_bb.zmin - z_floor_jst
    add("Clearance", "CON302/304 JST-SH -> floor", f"{jst_to_floor:.3f} mm", ">= 1.00 mm", jst_to_floor >= 1.0)

    # 4e. CON301 onboard USB-C overhang to rear cavity wall (bottom & top case)
    con301_cx = 0.5 * (con301_bb.xmin + con301_bb.xmax)
    con301_cz = con301_bb.zmin + 1.0
    bot_rear_wall = _probe_column_intervals(
        bot, cq.Vector(con301_cx, 0.0, con301_cz), cq.Vector(0.0, 1.0, 0.0), 40.0, 72.0
    )
    top_rear_wall = _probe_column_intervals(
        top, cq.Vector(con301_cx, 0.0, p.Z_PLATE_BOT - 0.5), cq.Vector(0.0, 1.0, 0.0), 40.0, 72.0
    )
    clr_con301_bot = bot_rear_wall[0][0] - con301_bb.ymax if bot_rear_wall else -1.0
    clr_con301_top = top_rear_wall[0][0] - con301_bb.ymax if top_rear_wall else -1.0
    add(
        "Clearance",
        "CON301 onboard USB-C -> rear wall",
        f"bot={clr_con301_bot:.3f} mm, top={clr_con301_top:.3f} mm",
        ">= 0.50 mm",
        clr_con301_bot >= 0.5 and clr_con301_top >= 0.5,
    )

    # 4f. UDB C3 USB-C shell vs rear obround slot & plug pocket
    sols_by_vol = sorted(udb.Solids(), key=lambda s: s.Volume(), reverse=True)
    usb_solid = sols_by_vol[1]
    pts_uvw = [p.xyz_to_uvw(vtx.X, vtx.Y, vtx.Z) for vtx in usb_solid.Vertices()]
    v_rear = max(pt[1] for pt in pts_uvw)
    rear_pts = [pt for pt in pts_uvw if abs(pt[1] - v_rear) < 0.02]
    sh_u_min, sh_u_max = min(pt[0] for pt in rear_pts), max(pt[0] for pt in rear_pts)
    sh_w_min, sh_w_max = min(pt[2] for pt in rear_pts), max(pt[2] for pt in rear_pts)
    sh_u_ctr = 0.5 * (sh_u_min + sh_u_max)
    sh_w_ctr = 0.5 * (sh_w_min + sh_w_max)

    # Probe obround slot edges from inside slot center outward along ±u and ±w at v = UDB_V_BAY_BACK - 0.75
    v_mid_wall = p.UDB_V_BAY_BACK - 0.75
    slot_origin = cq.Vector(*p.uvw_to_xyz(sh_u_ctr, v_mid_wall, sh_w_ctr))
    u_dir = cq.Vector(1.0, 0.0, 0.0)
    w_dir = cq.Vector(0.0, p.SIN_A, p.COS_A)
    v_dir = cq.Vector(0.0, p.COS_A, -p.SIN_A)

    hit_u_pos = _probe_column_intervals(bot, slot_origin, u_dir, 0.0, 10.0)[0][0]
    hit_u_neg = -_probe_column_intervals(bot, slot_origin, -u_dir, 0.0, 10.0)[0][0]
    hit_w_pos = _probe_column_intervals(bot, slot_origin, w_dir, 0.0, 8.0)[0][0]
    hit_w_neg = -_probe_column_intervals(bot, slot_origin, -w_dir, 0.0, 8.0)[0][0]

    slot_ctr_du = 0.5 * (hit_u_pos + hit_u_neg)
    slot_ctr_dw = 0.5 * (hit_w_pos + hit_w_neg)
    slot_offset = math.hypot(slot_ctr_du, slot_ctr_dw)
    half_sh_w = 0.5 * (sh_u_max - sh_u_min)
    half_sh_h = 0.5 * (sh_w_max - sh_w_min)
    rad_clr_u = min(hit_u_pos - half_sh_w, -hit_u_neg - half_sh_w)
    rad_clr_w = min(hit_w_pos - half_sh_h, -hit_w_neg - half_sh_h)
    min_usb_clr = min(rad_clr_u, rad_clr_w)
    add(
        "Clearance",
        "UDB C3 USB-C shell vs obround slot",
        f"offset={slot_offset:.5f} mm, clr_u={rad_clr_u:.3f}, clr_w={rad_clr_w:.3f}, slot={hit_u_pos-hit_u_neg:.2f}x{hit_w_pos-hit_w_neg:.2f}",
        "offset < 0.10 mm, clr >= 0.30 mm",
        slot_offset < 0.1 and min_usb_clr >= 0.3,
    )

    # Plug pocket opening just behind UDB_V_BAY_BACK (v = UDB_V_BAY_BACK + 1.0)
    bay_origin = cq.Vector(*p.uvw_to_xyz(sh_u_ctr, p.UDB_V_BAY_BACK + 1.0, sh_w_ctr))
    bay_u_pos = _probe_column_intervals(bot, bay_origin, u_dir, 0.0, 25.0)
    bay_u_neg = _probe_column_intervals(bot, bay_origin, -u_dir, 0.0, 25.0)
    bay_w_pos = _probe_column_intervals(bot, bay_origin, w_dir, 0.0, 12.0)
    bay_w_neg = _probe_column_intervals(bot, bay_origin, -w_dir, 0.0, 12.0)
    bay_open_w = (bay_u_pos[0][0] if bay_u_pos else 25.0) + (bay_u_neg[0][0] if bay_u_neg else 25.0)
    bay_open_h_up = bay_w_pos[0][0] if bay_w_pos else 12.0
    # Lower side opens straight out bottom plane w=0
    bay_open_h_down = sh_w_ctr
    bay_open_h = bay_open_h_up + bay_open_h_down
    add(
        "Clearance",
        "USB-C plug pocket opening",
        f"{bay_open_w:.2f} x {bay_open_h:.2f} mm (up={bay_open_h_up:.2f}, down={bay_open_h_down:.2f})",
        ">= 12.0 x 6.5 mm",
        bay_open_w >= 12.0 and bay_open_h >= 6.5 and bay_open_h_up >= 3.25,
    )

    # Verify straight line out of USB-C shell along +v is completely clear
    usb_exit_hits = _probe_column_intervals(
        bot, cq.Vector(*p.uvw_to_xyz(sh_u_ctr, p.UDB_V_PCB_REAR + 0.05, sh_w_ctr)), v_dir, 0.0, 30.0, width=0.5
    )
    add(
        "Clearance",
        "USB-C outward cable path",
        f"hits={len(usb_exit_hits)} (clear > 30 mm)",
        "0 hits",
        len(usb_exit_hits) == 0,
    )

    # 4g. JST cable clearance path: CON302/CON304 (-92.1338, +29.9411) -> UDB C3 JST header (0, y_udb_jst)
    # Route follows physical interior channel: horizontal at Z=-9.50 across open cavity, then drop into UDB pocket.
    udb_jst_solid = sols_by_vol[2]  # 3rd largest solid: JST-SH header (~49.20 mm^3)
    jst_pts_uvw = [p.xyz_to_uvw(v.X, v.Y, v.Z) for v in udb_jst_solid.Vertices()]
    udb_jst_v_front = min(pt[1] for pt in jst_pts_uvw)
    udb_jst_w_mid = 0.5 * (min(pt[2] for pt in jst_pts_uvw) + max(pt[2] for pt in jst_pts_uvw))
    p_jst_udb = cq.Vector(*p.uvw_to_xyz(0.0, udb_jst_v_front - 0.5, udb_jst_w_mid))
    p_jst_pcb = cq.Vector(con302_bb.xmax + 0.5, 0.5 * (con302_bb.ymin + con302_bb.ymax), -9.5)
    p_jst_elbow = cq.Vector(0.0, p_jst_pcb.y, -9.5)
    seg1 = p_jst_elbow - p_jst_pcb
    seg2 = p_jst_udb - p_jst_elbow
    jst_dist = seg1.Length + seg2.Length
    jst_bot_hits = (
        len(_probe_column_intervals(bot, p_jst_pcb, seg1, 0.0, seg1.Length, width=1.0))
        + len(_probe_column_intervals(bot, p_jst_elbow, seg2, 0.0, seg2.Length, width=1.0))
    )
    jst_top_hits = (
        len(_probe_column_intervals(top, p_jst_pcb, seg1, 0.0, seg1.Length, width=1.0))
        + len(_probe_column_intervals(top, p_jst_elbow, seg2, 0.0, seg2.Length, width=1.0))
    )
    # Check straight-ahead plug/bend space in front of UDB JST header along -v
    jst_front_hits = _probe_column_intervals(
        bot, p_jst_udb, -v_dir, 0.0, 20.0, width=1.0
    )
    jst_front_clr = jst_front_hits[0][0] if jst_front_hits else 20.0
    # Vertical channel height between Kailh sockets (-8.400) and bottom floor along horizontal run
    min_wire_gap = 999.0
    for frac in np.linspace(0.0, 1.0, 11):
        pt = p_jst_pcb + seg1 * float(frac)
        z_fl = _solid_z_intervals(bot, pt.x, pt.y, -25.0, -3.0)
        if z_fl:
            gap = p.Z_KAILH_SOCKET_BOT - z_fl[-1][1]
            min_wire_gap = min(min_wire_gap, gap)
    add(
        "Clearance",
        "JST-SH cable path (CON302 -> UDB C3)",
        f"len={jst_dist:.1f} mm, hits=({jst_bot_hits},{jst_top_hits}), gap={min_wire_gap:.2f}, plug_clr={jst_front_clr:.1f} mm",
        "0 hits, gap >= 1.50, plug >= 10 mm",
        jst_bot_hits == 0 and jst_top_hits == 0 and min_wire_gap >= 1.5 and jst_front_clr >= 10.0,
    )

    # 4h. Top M2.5 button-head clearance above Z_SEAM
    m2p5_head_z = plate_bb.zmin - 1.32
    m2p5_seam_clr = m2p5_head_z - p.Z_SEAM
    add(
        "Clearance",
        "M2.5 button head above Z_SEAM",
        f"head_z={m2p5_head_z:.3f} mm, clr={m2p5_seam_clr:.3f} mm",
        "> 0.00 mm",
        m2p5_seam_clr > 0.0,
    )

    # ------------------------------------------------------------------
    # 5. MINIMUM WALL THICKNESS CHECKS (DFM)
    # ------------------------------------------------------------------
    # 5a. Top M3 blind hole wall above tip (measured directly via cylinder zmax + vertical probe)
    min_m3_top_wall = 999.0
    for h in top_m3:
        z_above = _solid_z_intervals(top, h["x"], h["y"], h["zmax"] + 0.01, p.Z_TOP + 1.0)
        if z_above:
            wall = z_above[0][1] - h["zmax"]
            min_m3_top_wall = min(min_m3_top_wall, wall)
    add("Wall/DFM", "Top M3 blind hole -> outer surface", f"{min_m3_top_wall:.3f} mm", ">= 1.50 mm", min_m3_top_wall >= 1.5)

    # 5b. Bottom M3 counterbore shoulder thickness & min outer wall margin
    min_m3_shoulder = 999.0
    min_m3_cb_wall = 999.0
    for sid, sx, sy in p.M3_SCREWS:
        # Check shoulder at r = 2.0 mm (between thru r=1.65 and cb r=3.0)
        z_sh = _solid_z_intervals(bot, sx + 2.0, sy, p.M3_CB_TOP_Z - 1.0, p.Z_SEAM + 0.1)
        if z_sh:
            min_m3_shoulder = min(min_m3_shoulder, z_sh[-1][1] - z_sh[-1][0])
        # Min horizontal wall from CB edge to outer boundary
        dx_wall = min(sx - p.CASE_X_MIN, p.CASE_X_MAX - sx) - p.M3_CB_DIA / 2.0
        dy_wall = min(sy - p.CASE_Y_MIN, p.CASE_Y_MAX - sy) - p.M3_CB_DIA / 2.0
        min_m3_cb_wall = min(min_m3_cb_wall, dx_wall, dy_wall)
    add("Wall/DFM", "Bottom M3 CB shoulder thickness", f"{min_m3_shoulder:.3f} mm", ">= 2.00 mm", min_m3_shoulder >= 2.0)
    add("Wall/DFM", "Bottom M3 CB -> outer edge", f"{min_m3_cb_wall:.3f} mm", ">= 2.50 mm", min_m3_cb_wall >= 2.5)

    # 5c. Top M2.5 blind hole wall above tip
    min_m2p5_top_wall = 999.0
    for h in top_m2p5:
        z_above = _solid_z_intervals(top, h["x"], h["y"], h["zmax"] + 0.01, p.Z_TOP + 1.0)
        if z_above:
            wall = z_above[0][1] - h["zmax"]
            min_m2p5_top_wall = min(min_m2p5_top_wall, wall)
    add("Wall/DFM", "Top M2.5 blind hole -> Z_TOP", f"{min_m2p5_top_wall:.3f} mm", ">= 2.00 mm", min_m2p5_top_wall >= 2.0)

    # 5d. Bottom M2 blind hole wall below tip (along -w to w = 0 exterior plane)
    min_m2_bot_wall = 999.0
    for hu, hv in p.UDB_M2_HOLES_UV:
        orig = cq.Vector(*p.uvw_to_xyz(hu, hv, 0.0))
        segs = _probe_column_intervals(bot, orig, w_dir, -0.5, p.UDB_W_PCB_BOT + 0.5, width=0.04)
        if segs:
            # First solid segment goes from w=0 to tip of M2 blind hole
            min_m2_bot_wall = min(min_m2_bot_wall, segs[0][1] - segs[0][0])
    add("Wall/DFM", "Bottom M2 blind hole -> w=0 plane", f"{min_m2_bot_wall:.3f} mm", ">= 1.40 mm", min_m2_bot_wall >= 1.4)

    # 5e. Front cavity floor steps minimum vertical wall thickness
    step_walls = []
    for label, y_sample in [
        ("step1(-48.4)", p.CAVITY_Y_MIN + 0.2),
        ("step2(-42.8)", -42.8),
        ("main(-37.8)", -37.8),
    ]:
        z_ints = _solid_z_intervals(bot, 0.0, y_sample, -30.0, -3.0)
        t_wall = z_ints[0][1] - z_ints[0][0] if z_ints else 0.0
        step_walls.append((label, t_wall))
    min_step_wall = min(w for _, w in step_walls)
    add(
        "Wall/DFM",
        "Front cavity floor step min wall",
        ", ".join(f"{l}={w:.2f}" for l, w in step_walls) + " mm",
        ">= 2.00 mm",
        min_step_wall >= 2.0,
    )

    # 5f. Rear USB-C port wall thickness (measured just below slot bottom at w = UDB_W_PCB_BOT + 0.5)
    usb_wall_orig = cq.Vector(*p.uvw_to_xyz(0.0, p.UDB_V_PCB_REAR - 0.5, p.UDB_W_PCB_BOT + 0.5))
    usb_wall_segs = _probe_column_intervals(bot, usb_wall_orig, v_dir, 0.0, 4.0)
    usb_wall_t = usb_wall_segs[0][1] - usb_wall_segs[0][0] if usb_wall_segs else 0.0
    add("Wall/DFM", "USB-C port wall thickness", f"{usb_wall_t:.3f} mm", ">= 1.20 mm", usb_wall_t >= 1.2)

    # 5g. Rubber feet pocket remaining floor thickness
    min_foot_wall = 999.0
    for _fid, fu, fv in p.RUBBER_FEET_UV:
        orig = cq.Vector(*p.uvw_to_xyz(fu, fv, 0.0))
        segs = _probe_column_intervals(bot, orig, w_dir, 0.0, 20.0, width=0.04)
        if segs:
            min_foot_wall = min(min_foot_wall, segs[0][1] - segs[0][0])
    add("Wall/DFM", "Rubber foot pocket -> floor/cavity", f"{min_foot_wall:.3f} mm", ">= 2.00 mm", min_foot_wall >= 2.0)

    # Record geometry metadata for report
    meta["geometry"] = {
        "top_bbox": {"x": [round(top_bb.xmin, 3), round(top_bb.xmax, 3)], "y": [round(top_bb.ymin, 3), round(top_bb.ymax, 3)], "z": [round(top_bb.zmin, 3), round(top_bb.zmax, 3)]},
        "bot_bbox": {"x": [round(bot_bb.xmin, 3), round(bot_bb.xmax, 3)], "y": [round(bot_bb.ymin, 3), round(bot_bb.ymax, 3)], "z": [round(bot_bb.zmin, 3), round(bot_bb.zmax, 3)]},
        "plate_bbox": {"x": [round(plate_bb.xmin, 3), round(plate_bb.xmax, 3)], "y": [round(plate_bb.ymin, 3), round(plate_bb.ymax, 3)], "z": [round(plate_bb.zmin, 3), round(plate_bb.zmax, 3)]},
        "alignment_pins": [
            {"id": pid, "pin_ctr": [round(px, 3), round(py, 3)], "slot_ctr": [round(sx, 3), round(sy, 3)], "pin_h": round(ph, 3), "slot_d": round(sd, 3)}
            for (pid, px, py, pw, pl, ph), (_sid, sx, sy, sw, sl, sd) in zip(pins_info, slots_info)
        ],
    }

    return results, meta


def print_table(results: list[CheckResult]) -> None:
    hdr = f"{'Status':<6} | {'Category':<13} | {'Check':<38} | {'Measured':<44} | {'Requirement'}"
    sep = "-" * len(hdr)
    print(hdr)
    print(sep)
    for r in results:
        st = "PASS" if r.passed else "FAIL"
        print(f"{st:<6} | {r.category:<13} | {r.name:<38} | {r.measured:<44} | {r.requirement}")
    print(sep)
    n_pass = sum(1 for r in results if r.passed)
    print(f"TOTAL: {n_pass}/{len(results)} CHECKS PASSED")


if __name__ == "__main__":
    results, meta = run_verification()
    print_table(results)
    out_json = REPO_ROOT / "docs" / "verification_results.json"
    out_json.write_text(
        json.dumps({"results": [asdict(r) for r in results], "meta": meta}, indent=2),
        encoding="utf-8",
    )
    print(f"\nSaved JSON metrics to: {out_json}")
    print("\nMass estimates (Al 6061, 2.70 g/cm^3):")
    for k, v in meta["mass_estimates"].items():
        if k in ("top_case", "bottom_case", "plate"):
            print(f"  {k:<14s}: {v['volume_mm3']:10.2f} mm^3 -> {v['mass_al6061_g']:7.2f} g")
    if not all(r.passed for r in results):
        sys.exit(1)
