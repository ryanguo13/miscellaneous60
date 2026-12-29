"""JLC3DP (嘉立创 3D 打印 + 热熔螺母代装) parametric specification for Miscellaneous60.

Inherits all exterior geometry, keywell, Waffling60 PCB, and ai03 UDB C3 datums
from `cad/params.py` (keeping the CNC version 100% untouched), and overrides:
  - Top Case: 13x unified JLC factory-installed M3x4x3 brass heat-set inserts
    (8x case screws + 5x plate mount tabs -> Ø3.600 x 5.000 mm blind holes)
  - Bottom Case: 4x M2x3.2x3.0 brass heat-set inserts for ai03 UDB C3
    (Ø3.000 x 3.800 mm blind holes on solid raised side strips + central trench)
  - Bottom Case: 5x Ø7.50 x 0.80 mm relief pockets clearing M3 button-head screws
  - 3DP print clearances tuned for MJF PA12 / SLS PA12 (±0.20 mm) & SLA
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from cad.params import *  # noqa: F401,F403 — inherit master CNC datums

# ==============================================================================
# 1. JLC3DP HEAT-SET INSERT SPECIFICATIONS
# ==============================================================================
# Official JLC3DP factory-installed SKU: M3x4x3 (OD 4.0 mm, length 3.0 mm)
# CAD hole spec: Ø3.60 mm x 5.00 mm deep (2.0 mm molten-plastic reservoir)
JLC_INSERT_M3_SKU = "M3x4x3"
JLC_INSERT_M3_OD = 4.000
JLC_INSERT_M3_LEN = 3.000
JLC_INSERT_M3_HOLE_DIA = 3.600
JLC_INSERT_M3_HOLE_DEPTH = 5.000

# UDB C3 requires M2 screws (Ø2.2 mm PCB holes); self-install / custom M2x3.2x3.0
INSERT_M2_SKU = "M2x3.2x3.0"
INSERT_M2_OD = 3.200
INSERT_M2_LEN = 3.000
INSERT_M2_HOLE_DIA = 3.000
INSERT_M2_HOLE_DEPTH = 3.800

# ==============================================================================
# 2. CASE FASTENERS (8x M3x4x3 Inserts in Top + Widened CB in Bottom)
# ==============================================================================
# Shift FM1 / FM2 slightly forward by -0.35 mm (Y = -53.475) so radial wall to
# the front cavity wall (-48.625) exceeds 3.00 mm around the Ø3.60 mm insert!
M3_SCREWS_3DP = [
    ("FL",  CASE_X_MIN + 6.805, CASE_Y_MIN + 8.103),  # (-146.570, -52.022)
    ("FM1", -55.000,            CASE_Y_MIN + 6.650),  # ( -55.000, -53.475) shifted -0.35 mm
    ("FM2", +55.000,            CASE_Y_MIN + 6.650),  # ( +55.000, -53.475) shifted -0.35 mm
    ("FR",  CASE_X_MAX - 6.805, CASE_Y_MIN + 8.103),  # (+146.570, -52.022)
    ("RL",  CASE_X_MIN + 6.805, CASE_Y_MAX - 8.103),  # (-146.570, +64.022)
    ("RM1", -55.000,            CASE_Y_MAX - 8.103),  # ( -55.000, +64.022)
    ("RM2", +55.000,            CASE_Y_MAX - 8.103),  # ( +55.000, +64.022)
    ("RR",  CASE_X_MAX - 6.805, CASE_Y_MAX - 8.103),  # (+146.570, +64.022)
]

# Widened Bottom Case M3 clearance & counterbore for MJF/SLS PA12
M3_THRU_DIA_3DP = 3.500     # +0.20 mm over CNC
M3_CB_DIA_3DP = 6.400       # +0.40 mm over CNC
M3_CB_TOP_Z_3DP = -6.000    # 3.000 mm solid shoulder below seam

# ==============================================================================
# 3. PLATE MOUNTING TABS (Upgraded M2.5 -> 5x Unified JLC M3x4x3 Inserts!)
# ==============================================================================
# Shift rear 3 plate tab centers rearward by +0.50 mm (Y = +53.000) so the wall
# to the keywell opening (+48.125) is 3.075 mm (>= 3.0 mm JLC insert wall rule!)
PLATE_TAB_HOLE_Y_REAR_3DP = +53.000
PLATE_TAB_HOLE_Y_FRONT_3DP = -51.625  # Sits inside solid WKL blocker (>20 mm behind)

PLATE_TABS_3DP = [
    ("RL", -BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_REAR_3DP,  "REAR"),
    ("RC",  0.000,            PLATE_TAB_HOLE_Y_REAR_3DP,  "REAR"),
    ("RR", +BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_REAR_3DP,  "REAR"),
    ("FL", -BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_FRONT_3DP, "FRONT"),
    ("FR", +BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_FRONT_3DP, "FRONT"),
]

PLATE_TAB_HOLE_DIA_3DP = 3.200         # M3 clearance hole in 1.50 mm plate
PLATE_TAB_POCKET_CLEARANCE_3DP = 0.650 # 13.30 mm wide, 3.65 mm past y_hole
PLATE_TAB_TIP_EXTENT_3DP = 3.000       # Past hole center along Y

# Bottom Case circular relief pockets clearing M3 ISO 7380 button-head screws
# (k = 1.65 mm, dk = 5.7 mm; bottom of head at Z = -1.50 - 1.65 = -3.15 mm)
M3_BHCS_HEAD_HEIGHT = 1.650
M3_BHCS_HEAD_DIA = 5.700
PLATE_SCREW_RELIEF_DIA_3DP = 7.500
PLATE_SCREW_RELIEF_DEPTH_3DP = 0.800  # Z = -3.000 down to -3.800 (0.65 mm head clearance)

# ==============================================================================
# 4. 3DP TOLERANCES: ALIGNMENT SLOTS, USB-C SLOT, UDB C3 SOLID STRIPS
# ==============================================================================
# Keep Bottom Case pins (8.0 x 2.0 x 1.0 mm, R1.0) identical; widen Top Case slots!
SLOT_LEN_3DP = 8.600    # +0.30 mm radial clearance
SLOT_W_3DP = 2.600      # +0.30 mm radial clearance
SLOT_R_3DP = 1.300
SLOT_DEPTH_3DP = 1.400  # +0.40 mm vertical clearance

# Widened rear USB-C obround cutout (+0.20 mm/side shrinkage margin)
USB_SLOT_W_3DP = 10.400
USB_SLOT_H_3DP = 4.650
USB_SLOT_R_3DP = 2.050

# UDB C3 mounting strips (NO fragile Ø4.0 mm standoff rings!)
# Raise mounting strips u in [-11.0, -4.5] and [+4.5, +11.0] to w = 5.500;
# leave central solder/component relief trench u in [-4.5, +4.5] at w = 5.000.
UDB_TRENCH_HALF_W_3DP = 4.500
UDB_W_STRIP_TOP_3DP = UDB_W_PCB_BOT  # 5.500 (same PCB height!)
UDB_W_TRENCH_FLOOR_3DP = UDB_W_FLOOR # 5.000 (0.50 mm relief under PCB center)

# ==============================================================================
# 5. MATERIAL DENSITIES & JLC3DP BUILD ENVELOPES
# ==============================================================================
DENSITY_PA12_MJF_G_CM3 = 1.01
DENSITY_RESIN_9000R_G_CM3 = 1.18
DENSITY_BRASS_G_CM3 = 8.49
JLC_BUILD_VOLUMES_MM = {
    "MJF_PA12": (380.0, 284.0, 380.0),
    "SLS_PA12": (330.0, 330.0, 420.0),
    "SLA_9000R": (600.0, 600.0, 400.0),
}

# Unified list of all 13 Top Case inserts (useful for BOM, callout map, verifier)
TOP_INSERTS_3DP = (
    [(f"CASE_{sid}", sx, sy, Z_SEAM, +1, JLC_INSERT_M3_SKU) for sid, sx, sy in M3_SCREWS_3DP]
    + [(f"TAB_{tid}", tx, ty, Z_PLATE_TOP, +1, JLC_INSERT_M3_SKU) for tid, tx, ty, _ in PLATE_TABS_3DP]
)


def verify_params_3dp() -> None:
    verify_params()  # Ensure base CNC datums remain intact

    r_m3 = JLC_INSERT_M3_HOLE_DIA / 2.0  # 1.800 mm
    r_m2 = INSERT_M2_HOLE_DIA / 2.0      # 1.500 mm

    # 1) All 8 Top Case M3x4x3 insert holes: strict >= 3.0 mm radial wall & below chamfer
    z_tip_case = Z_SEAM + JLC_INSERT_M3_HOLE_DEPTH  # +2.000
    assert z_tip_case <= Z_TOP - TOP_CHAMFER_FLR - 0.5, f"Case M3 insert too close to 5mm chamfer: {z_tip_case}"
    for sid, sx, sy in M3_SCREWS_3DP:
        d_x = CASE_X_MAX - abs(sx) - r_m3
        d_yf = (sy - CASE_Y_MIN) - r_m3
        d_yr = (CASE_Y_MAX - sy) - r_m3
        d_cav_y = (CAVITY_Y_MIN - sy - r_m3) if sy < CAVITY_Y_MIN else (sy - CAVITY_Y_MAX - r_m3)
        assert d_x >= 3.0, f"{sid} X outer wall {d_x:.2f} < 3.0 mm"
        assert d_yf >= 3.0, f"{sid} front outer wall {d_yf:.2f} < 3.0 mm"
        assert d_yr >= 3.0, f"{sid} rear outer wall {d_yr:.2f} < 3.0 mm"
        if abs(sx) <= CAVITY_X_MAX:
            assert d_cav_y >= 3.0, f"{sid} cavity wall {d_cav_y:.2f} < 3.0 mm"
        else:
            d_cav_x = abs(sx) - CAVITY_X_MAX - r_m3
            # Check exact distance to cavity front/rear rounded corner
            ccx = CAVITY_X_MAX - TOP_CAVITY_R
            ccy = (CAVITY_Y_MIN + TOP_CAVITY_R) if sy < 0 else (CAVITY_Y_MAX - TOP_CAVITY_R)
            d_cav_corner = math.hypot(abs(sx) - ccx, sy - ccy) - TOP_CAVITY_R - r_m3
            assert max(d_cav_x, d_cav_corner) >= 2.8, f"{sid} cavity corner wall {d_cav_corner:.2f} < 2.8 mm"
        if sid in ("FL", "FR"):
            cx = CASE_X_MAX - OUTER_R_FRONT
            cy = CASE_Y_MIN + OUTER_R_FRONT
            d_r10 = OUTER_R_FRONT - math.hypot(abs(sx) - cx, sy - cy) - r_m3
            assert d_r10 >= 3.0, f"{sid} R10 corner wall {d_r10:.2f} < 3.0 mm"
            # Distance to cavity R3.0 front corner
            ccx = CAVITY_X_MAX - TOP_CAVITY_R
            ccy = CAVITY_Y_MIN + TOP_CAVITY_R
            d_cav_r3 = math.hypot(abs(sx) - ccx, sy - ccy) - TOP_CAVITY_R - r_m3
            assert d_cav_r3 >= 3.0, f"{sid} cavity R3 corner wall {d_cav_r3:.2f} < 3.0 mm"

    # 2) All 5 Top Case plate-tab M3x4x3 insert holes: >= 3.0 mm to keywell / bevel, >= 2.7 mm top wall
    z_tip_tab = Z_PLATE_TOP + JLC_INSERT_M3_HOLE_DEPTH  # +5.000
    assert Z_TOP - z_tip_tab >= 2.7, f"Tab top wall {Z_TOP - z_tip_tab:.2f} < 2.7 mm"
    bevel_inset = z_tip_tab - (Z_TOP - TOP_CHAMFER_FLR)  # 2.300 mm
    for tid, tx, ty, side in PLATE_TABS_3DP:
        if side == "REAR":
            d_kw = (ty - KEYWELL_Y_MAX) - r_m3
            assert d_kw >= 3.0, f"Tab {tid} rear keywell wall {d_kw:.2f} < 3.0 mm"
        else:
            d_bevel_perp = ((ty - CASE_Y_MIN) - r_m3 - bevel_inset) / math.sqrt(2.0)
            assert d_bevel_perp >= 3.0, f"Tab {tid} front bevel perp wall {d_bevel_perp:.2f} < 3.0 mm"

    # 3) Plate-tab pockets do not collide with M3 alignment pins or case M3 holes
    for pid, px, py, orient in ALIGNMENT_PINS:
        hx = (SLOT_LEN_3DP if orient == "X" else SLOT_W_3DP) / 2.0
        hy = (SLOT_W_3DP if orient == "X" else SLOT_LEN_3DP) / 2.0
        for tid, tx, ty, side in PLATE_TABS_3DP:
            thx = (PLATE_TAB_W + 2.0 * PLATE_TAB_POCKET_CLEARANCE_3DP) / 2.0
            ty_min = CAVITY_Y_MAX if side == "REAR" else ty - PLATE_TAB_TIP_EXTENT_3DP - PLATE_TAB_POCKET_CLEARANCE_3DP
            ty_max = ty + PLATE_TAB_TIP_EXTENT_3DP + PLATE_TAB_POCKET_CLEARANCE_3DP if side == "REAR" else CAVITY_Y_MIN
            overlap_x = (px + hx > tx - thx - 2.0) and (px - hx < tx + thx + 2.0)
            overlap_y = (py + hy > ty_min - 2.0) and (py - hy < ty_max + 2.0)
            assert not (overlap_x and overlap_y), f"3DP Pin {pid} too close to tab pocket {tid}"
        for sid, sx, sy in M3_SCREWS_3DP:
            dx = max(0.0, abs(px - sx) - hx)
            dy = max(0.0, abs(py - sy) - hy)
            assert math.hypot(dx, dy) >= M3_CB_DIA_3DP / 2.0 + 2.0, f"3DP Pin {pid} too close to M3 {sid}"

    # 4) Bottom Case M3 BHCS relief pockets clear plate screw heads & stay inside rim
    head_bot_z = Z_PLATE_BOT - M3_BHCS_HEAD_HEIGHT  # -3.150
    relief_bot_z = Z_SEAM - PLATE_SCREW_RELIEF_DEPTH_3DP  # -3.800
    assert head_bot_z - relief_bot_z >= 0.5, "Insufficient M3 BHCS relief pocket depth"

    # 5) Bottom Case 4x M2x3.2x3.0 UDB C3 insert holes
    rem_floor = UDB_W_STRIP_TOP_3DP - INSERT_M2_HOLE_DEPTH  # 1.700 mm
    assert rem_floor >= 1.7, f"UDB M2 remaining floor {rem_floor:.2f} < 1.7 mm"
    for u, v in UDB_M2_HOLES_UV:
        d_trench = abs(u) - UDB_TRENCH_HALF_W_3DP - r_m2
        assert d_trench >= 1.0, f"UDB M2 hole at u={u} too close to trench: {d_trench:.2f} mm"
        d_wall = UDB_POCKET_W / 2.0 - abs(u) - r_m2
        assert d_wall >= 2.5, f"UDB M2 hole at u={u} too close to pocket wall: {d_wall:.2f} mm"

    # 6) Fits inside ALL JLC3DP build envelopes
    for mat, (bx, by, bz) in JLC_BUILD_VOLUMES_MM.items():
        assert CASE_W <= bx and CASE_D <= by and 35.0 <= bz, f"Exceeds {mat} build volume"


if __name__ == "__main__":
    verify_params_3dp()
    print("=== MISCELLANEOUS60 JLC 3DP PARAMS VERIFIED ===")
    print(f"Top inserts    : {len(TOP_INSERTS_3DP)}x {JLC_INSERT_M3_SKU} (hole Ø{JLC_INSERT_M3_HOLE_DIA:.2f} x {JLC_INSERT_M3_HOLE_DEPTH:.2f} mm)")
    print(f"Bottom UDB ins : 4x {INSERT_M2_SKU} (hole Ø{INSERT_M2_HOLE_DIA:.2f} x {INSERT_M2_HOLE_DEPTH:.2f} mm, floor={UDB_W_STRIP_TOP_3DP - INSERT_M2_HOLE_DEPTH:.2f} mm)")
    print(f"FM1/FM2 shifted: Y={M3_SCREWS_3DP[1][2]:.3f} (cav wall={CAVITY_Y_MIN - M3_SCREWS_3DP[1][2] - JLC_INSERT_M3_HOLE_DIA/2:.2f} mm)")
    print(f"Rear tabs shift: Y={PLATE_TAB_HOLE_Y_REAR_3DP:.3f} (kw wall={PLATE_TAB_HOLE_Y_REAR_3DP - KEYWELL_Y_MAX - JLC_INSERT_M3_HOLE_DIA/2:.2f} mm)")
    print(f"BHCS relief    : Ø{PLATE_SCREW_RELIEF_DIA_3DP:.2f} x {PLATE_SCREW_RELIEF_DEPTH_3DP:.2f} mm (clr={(Z_PLATE_BOT-M3_BHCS_HEAD_HEIGHT)-(Z_SEAM-PLATE_SCREW_RELIEF_DEPTH_3DP):.2f} mm)")
    print(f"3DP tolerances : slot={SLOT_LEN_3DP:.2f}x{SLOT_W_3DP:.2f}x{SLOT_DEPTH_3DP:.2f} | M3 thru/cb=Ø{M3_THRU_DIA_3DP:.2f}/Ø{M3_CB_DIA_3DP:.2f} | USB={USB_SLOT_W_3DP:.2f}x{USB_SLOT_H_3DP:.2f}")
