"""Master parametric specification for Miscellaneous60 (Space Invaders FRL -> 60% MX WKL).

Single source of truth imported by all CAD generators, assembly builders,
verification scripts, and drawing generators.

Coordinate System:
  X = 0 : Left-right symmetry centerline (+X right, -X left)
  Y = 0 : Center of the 15u x 5u MX keywell (+Y rear / forehead, -Y front / spacebar)
  Z = 0 : Top surface of the 1.50 mm MX plate (+Z up toward keycaps)
"""

from __future__ import annotations

import math

# ==============================================================================
# 1. KEYWELL & OUTER ENVELOPE (Preserving Space Invaders FRL DNA)
# ==============================================================================
KEY_UNIT = 19.05  # Standard Cherry MX 1u pitch (mm)

# 60% WKL keywell opening (15u x 5u + 1.0 mm clearance = 0.5 mm/side)
KEYWELL_W = 15.0 * KEY_UNIT + 1.0  # 286.750 mm
KEYWELL_H = 5.0 * KEY_UNIT + 1.0   #  96.250 mm
KEYWELL_X_MIN = -KEYWELL_W / 2.0   # -143.375
KEYWELL_X_MAX = +KEYWELL_W / 2.0   # +143.375
KEYWELL_Y_MIN = -KEYWELL_H / 2.0   #  -48.125
KEYWELL_Y_MAX = +KEYWELL_H / 2.0   #  +48.125
KEYWELL_CORNER_R = 1.1             # Preserved from SI FRL

# WKL Blockers (Tsangan 7u bottom row: 1.5 - [1.0 blocker] - 1.5 - 7.0 - 1.5 - [1.0 blocker] - 1.5)
BLOCKER_W = 18.050                 # 1u - 1.0 mm (0.5 mm gap to adjacent 1.5u caps)
BLOCKER_D = KEY_UNIT               # 19.050 mm
BLOCKER_X_CENTER = 5.5 * KEY_UNIT  # 104.775 mm
BLOCKER_Y_MAX = KEYWELL_Y_MIN + BLOCKER_D  # -29.075 mm
BLOCKER_CORNER_R = 1.1

# Signature Space Invaders FRL bezel widths
BEZEL_LEFT = 10.0
BEZEL_RIGHT = 10.0
BEZEL_FRONT = 12.0
BEZEL_REAR = 24.0  # Iconic chunky forehead

CASE_X_MIN = KEYWELL_X_MIN - BEZEL_LEFT   # -153.375
CASE_X_MAX = KEYWELL_X_MAX + BEZEL_RIGHT  # +153.375
CASE_Y_MIN = KEYWELL_Y_MIN - BEZEL_FRONT  #  -60.125 (front outer wall)
CASE_Y_MAX = KEYWELL_Y_MAX + BEZEL_REAR   #  +72.125 (rear outer wall)
CASE_W = CASE_X_MAX - CASE_X_MIN          #  306.750 mm
CASE_D = CASE_Y_MAX - CASE_Y_MIN          #  132.250 mm (identical to SI FRL!)

OUTER_R_FRONT = 10.0  # Iconic R10 front corners
OUTER_R_REAR = 1.0    # Crisp R1 rear corners

# ==============================================================================
# 2. Z-STACKUP (MX 1.5mm Plate + Waffling60 PCB + Kailh Hot-Swap Sockets)
# ==============================================================================
Z_TOP = 7.700              # MX bezel lip above plate top (Dalco 959 Mini = 7.80)
Z_PLATE_TOP = 0.000        # Plate top seating plane
PLATE_THICKNESS = 1.500
Z_PLATE_BOT = Z_PLATE_TOP - PLATE_THICKNESS  # -1.500
Z_SEAM = -3.000            # Top/Bottom parting line (Top height = 10.70 mm)

# Cherry MX spec: 5.00 mm from plate TOP (Z=0) to PCB TOP
MX_PLATE_TO_PCB_TOP = 5.000
Z_PCB_TOP = Z_PLATE_TOP - MX_PLATE_TO_PCB_TOP  # -5.000
PCB_THICKNESS = 1.5914                          # Exact Waffling60 substrate
Z_PCB_BOT = Z_PCB_TOP - PCB_THICKNESS           # -6.5914

# Waffling60 PCB envelope (verified from GM1 & ASCII STEP, NOT corrupted json)
PCB_W = 284.700            # Main body X [-142.35, +142.35] (step edge -142.373)
PCB_H = 94.200             # Y [-47.10, +47.10]
PCB_CORNER_R = 2.0
KAILH_SOCKET_DROP = 1.8086
JST_SH_DROP = 2.955
USB_C_ONBOARD_DROP = 3.210
Z_KAILH_SOCKET_BOT = Z_PCB_BOT - KAILH_SOCKET_DROP    # -8.4000
Z_JST_SH_BOT = Z_PCB_BOT - JST_SH_DROP                # -9.5464
Z_USB_C_ONBOARD_BOT = Z_PCB_BOT - USB_C_ONBOARD_DROP  # -9.8014

# Waffling60 connector positions (in master KB coordinates)
WAFFLING_CON301_USB_BOUNDS = (-128.775, -119.835, 40.760, 48.660)  # xmin, xmax, ymin, ymax
WAFFLING_CON302_JST_BOUNDS = (-97.0838, -92.1338, 26.9411, 32.9411)
WAFFLING_CON302_JST_CENTER = (-94.6088, 29.9411)  # Opens +X toward keyboard center
WAFFLING_U301_MCU_BOUNDS = (-94.5177, -84.6182, 6.3853, 16.2848)

# ==============================================================================
# 3. TOP CASE EXTERIOR CHAMFERS & INTERNAL CAVITY
# ==============================================================================
TOP_CHAMFER_FLR = 5.0   # Signature 5.0 x 45 deg chamfer on Front, Left, Right
TOP_CHAMFER_REAR = 0.4  # Crisp 0.4 x 45 deg chamfer on Rear edge
KEYWELL_TOP_CHAMFER = 0.4
SEAM_CHAMFER = 0.4      # 0.4 top + 0.4 bottom = 0.8 mm V-groove waist seam

# Internal cavity opening (symmetric clearance around plate body & Waffling60 PCB)
# Rear wall at +49.500 clears CON301 onboard USB overhang (+48.660) by 0.84 mm!
CAVITY_X_MIN = -144.375  # 1.00 mm outside keywell, 2.025 mm outside PCB, 9.00 mm wall
CAVITY_X_MAX = +144.375
CAVITY_Y_MIN = -48.625   # 0.50 mm outside keywell, 1.525 mm outside PCB, 11.50 mm front wall
CAVITY_Y_MAX = +49.500   # 1.375 mm outside keywell, 2.40 mm outside PCB, 0.84 mm clear of CON301
CAVITY_W = CAVITY_X_MAX - CAVITY_X_MIN  # 288.750
CAVITY_D = CAVITY_Y_MAX - CAVITY_Y_MIN  #  98.125
TOP_CAVITY_R = 3.0
BOT_CAVITY_R_FRONT = 3.0
BOT_CAVITY_R_REAR = 3.0

# Bottom cavity floor & front clearance steps (maintaining >= 2.0 mm wall thickness)
Z_CAVITY_FLOOR_MAIN = -11.000
BOT_FLOOR_STEPS = [
    # (y_max, z_floor) -- moving rearward from CAVITY_Y_MIN (-48.625)
    (-43.000, -9.000),  # Clears PCB bottom (-6.59) by 2.41 mm & sockets (-8.40) by 0.60 mm
    (-38.000, -10.000), # Transition step ahead of bottom-row hot-swap centers (Y=-38.10)
]

# ==============================================================================
# 4. BOTTOM CASE SCULPTED EXTERIOR (7.5 deg wedge + 135 deg stepped side wings)
# ==============================================================================
TYPING_ANGLE_DEG = 7.5
TYPING_ANGLE_RAD = math.radians(TYPING_ANGLE_DEG)
COS_A = math.cos(TYPING_ANGLE_RAD)  # 0.99144486
SIN_A = math.sin(TYPING_ANGLE_RAD)  # 0.13052619
TAN_A = math.tan(TYPING_ANGLE_RAD)  # 0.13165250

# Front height at crease (exact SI FRL front bevel horizontal run = 2.97433 mm)
FRONT_BEVEL_DY = 2.97433
REAR_BEVEL_DY = 19.36756  # Preserved from SI FRL

Y_FRONT_CREASE = CASE_Y_MIN + FRONT_BEVEL_DY  # -57.15067
Y_REAR_RIDGE = CASE_Y_MAX - REAR_BEVEL_DY     # +52.75744

# Front vertical height at crease = 18.50 mm (Z_top=7.700 -> Z_crease=-10.800)
FRONT_HEIGHT_AT_CREASE = 18.500
Z_FRONT_CREASE = Z_TOP - FRONT_HEIGHT_AT_CREASE  # -10.800

def z_bottom_plane(y: float) -> float:
    """Z of the exterior 7.5 deg bottom plane at global Y."""
    return Z_FRONT_CREASE - (y - Y_FRONT_CREASE) * TAN_A

Z_REAR_RIDGE = z_bottom_plane(Y_REAR_RIDGE)  # -25.2660 mm

# Every under-bevel is an exact 45 deg angle measured relative to the 7.5 deg plane!
# Front bevel: slope 52.5 deg -> tan(52.5) = 1.30322537
FRONT_BEVEL_SLOPE = math.tan(math.radians(45.0 + TYPING_ANGLE_DEG))
Z_FRONT_WALL_BOT = Z_FRONT_CREASE + FRONT_BEVEL_DY * FRONT_BEVEL_SLOPE  # -6.9238 mm

# Rear bevel: slope 37.5 deg -> tan(37.5) = 0.76732699
REAR_BEVEL_SLOPE = math.tan(math.radians(45.0 - TYPING_ANGLE_DEG))
Z_REAR_WALL_BOT = Z_REAR_RIDGE + REAR_BEVEL_DY * REAR_BEVEL_SLOPE  # -10.4049 mm

# Iconic 135 deg stepped side wings (identical cross-section to SI FRL!)
WING_OUTER_BEVEL = 3.0     # 3.0 mm x 45 deg outer bevel from Z_REAR_WALL_BOT
WING_SHELF_WIDTH = 17.0    # 17.0 mm flat horizontal shelf
WING_INNER_X_OFFSET = WING_OUTER_BEVEL + WING_SHELF_WIDTH  # 20.0 mm from outer side wall
Z_WING_SHELF = Z_REAR_WALL_BOT - WING_OUTER_BEVEL          # -13.4049 mm

# Exact Y where horizontal wing shelf meets the 7.5 deg bottom plane
Y_WING_FRONT_START = Y_FRONT_CREASE + (Z_FRONT_CREASE - Z_WING_SHELF) / TAN_A
# Exact Y where horizontal wing shelf meets the 37.5 deg rear bevel
Y_WING_REAR_END = Y_REAR_RIDGE + (Z_WING_SHELF - Z_REAR_RIDGE) / REAR_BEVEL_SLOPE

# Tilted 7.5 deg coordinate frame origin at (X=0, Y_REAR_RIDGE, Z_REAR_RIDGE)
#   u = (+1, 0, 0) right
#   v = (0, COS_A, -SIN_A) rearward along 7.5 deg plane
#   w = (0, SIN_A, +COS_A) inward/upward normal to 7.5 deg plane
TILT_ORIGIN = (0.0, Y_REAR_RIDGE, Z_REAR_RIDGE)

def uvw_to_xyz(u: float, v: float, w: float) -> tuple[float, float, float]:
    """Convert tilted 7.5 deg bottom-plane coordinates (u, v, w) to global (X, Y, Z)."""
    return (
        u,
        Y_REAR_RIDGE + v * COS_A + w * SIN_A,
        Z_REAR_RIDGE - v * SIN_A + w * COS_A,
    )

def xyz_to_uvw(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Convert global (X, Y, Z) to tilted 7.5 deg bottom-plane coordinates (u, v, w)."""
    dy = y - Y_REAR_RIDGE
    dz = z - Z_REAR_RIDGE
    return (
        x,
        dy * COS_A - dz * SIN_A,
        dy * SIN_A + dz * COS_A,
    )

# ==============================================================================
# 5. AI03 UNIFIED DAUGHTERBOARD C3 & REAR TRAPEZOIDAL USB-C BAY
# ==============================================================================
UDB_PCB_W = 18.0
UDB_PCB_D = 16.5
UDB_PCB_T = 1.6
UDB_PCB_R = 2.0
UDB_M2_PITCH_X = 14.0  # +/- 7.0
UDB_M2_PITCH_Y = 12.5  # +/- 6.25
UDB_USB_SHELL_W = 8.94
UDB_USB_SHELL_H = 3.21
UDB_USB_SHELL_Z_CENTER_REL_PCB_BOT = 3.255  # Exact from udb_c3.step (3.205 flush)
UDB_USB_X_OFFSET_REL_M2 = -0.002
UDB_JST_SIZE_XYZ = (6.0, 4.95, 2.9)
UDB_JST_Y_RANGE_REL_CENTER = (-7.80, -2.85)  # Opens -Y (front, toward PCB)

# Placement in tilted 7.5 deg frame (u, v, w)
# Rear bevel is v = -w (exact 45 deg line in v-w plane!)
UDB_W_FLOOR = 5.000           # 5.0 mm solid aluminum floor below UDB pocket
UDB_STANDOFF_H = 0.500        # 0.5 mm raised standoff around M2 holes
UDB_W_PCB_BOT = UDB_W_FLOOR + UDB_STANDOFF_H  # 5.500
UDB_V_BAY_BACK = -3.000       # Outer wall face inside trapezoidal USB bay
UDB_USB_WALL_THICK = 1.500    # Solid aluminum wall at USB-C port (stronger than SI FRL 1.05)
UDB_V_PCB_REAR = UDB_V_BAY_BACK - UDB_USB_WALL_THICK  # -4.500 (flush with USB-C port face)
UDB_V_PCB_CENTER = UDB_V_PCB_REAR - UDB_PCB_D / 2.0   # -12.750
UDB_V_PCB_FRONT = UDB_V_PCB_REAR - UDB_PCB_D          # -21.000
UDB_W_USB_CENTER = UDB_W_PCB_BOT + UDB_USB_SHELL_Z_CENTER_REL_PCB_BOT  # 8.755

# 4x M2x0.4 tap holes in bottom case (normal to 7.5 deg plane)
M2_TAP_DIA = 1.600
M2_TAP_DEPTH = 3.500  # Leaves >= 1.50 mm solid floor below hole tip
UDB_M2_HOLES_UV = [
    (-UDB_M2_PITCH_X / 2.0, UDB_V_PCB_CENTER - UDB_M2_PITCH_Y / 2.0),
    (+UDB_M2_PITCH_X / 2.0, UDB_V_PCB_CENTER - UDB_M2_PITCH_Y / 2.0),
    (-UDB_M2_PITCH_X / 2.0, UDB_V_PCB_CENTER + UDB_M2_PITCH_Y / 2.0),
    (+UDB_M2_PITCH_X / 2.0, UDB_V_PCB_CENTER + UDB_M2_PITCH_Y / 2.0),
]
UDB_STANDOFF_OD = 4.0

# USB-C port obround cutout (centered on receptacle shell)
USB_SLOT_W = 10.000  # 0.53 mm radial clearance on each side of 8.94 mm shell
USB_SLOT_H = 4.250   # 0.52 mm vertical clearance on top/bot of 3.21 mm shell
USB_SLOT_R = 1.850

# Rear trapezoidal USB-C bay (45 deg angled cheeks relative to 7.5 deg plane!)
USB_BAY_ROOF_W = UDB_W_USB_CENTER + 4.000  # 12.755 mm -> generous plug pocket
USB_BAY_ROOF_FLAT_HALF_W = 4.000           # 8.0 mm flat roof + R3.5 corner fillets
USB_BAY_CORNER_R = 3.500
# At any height w, cheek X = ±(USB_BAY_ROOF_HALF_AT_W + (USB_BAY_ROOF_W - w))
USB_BAY_HALF_W_AT_BOTTOM = USB_BAY_ROOF_FLAT_HALF_W + USB_BAY_CORNER_R + (USB_BAY_ROOF_W - USB_BAY_CORNER_R)
# Pocket width inside cavity clearing 18.0 mm UDB PCB
UDB_POCKET_W = 22.000  # 2.0 mm clearance per side

# ==============================================================================
# 6. FASTENERS & ALIGNMENT PINS
# ==============================================================================
# 6x Pill Alignment Pins (on Bottom rim, mating with slots in Top rim)
PIN_LEN = 8.0
PIN_W = 2.0
PIN_R = 1.0
PIN_H = 1.0
PIN_TOP_CHAMFER = 0.2

SLOT_LEN = 8.3
SLOT_W = 2.3
SLOT_R = 1.15
SLOT_DEPTH = 1.2

ALIGNMENT_PINS = [
    # (id, x, y, orientation)
    ("left",    CASE_X_MIN + 4.500,  0.000,               "Y"),  # Centered on keywell Y=0
    ("right",   CASE_X_MAX - 4.500,  0.000,               "Y"),
    ("front_L", -76.500,             CASE_Y_MIN + 5.750,  "X"),  # Between FM1 (±55) & FL tab pocket (±98.275)
    ("front_R", +76.500,             CASE_Y_MIN + 5.750,  "X"),
    ("rear_L",  -76.500,             CASE_Y_MAX - 16.500, "X"),  # Between RM1 (±55) & RL tab pocket (±98.275)
    ("rear_R",  +76.500,             CASE_Y_MAX - 16.500, "X"),
]

# 8x M3x0.5 Case Screws (4 front + 4 rear, uniform M3x8 cap head BOM)
M3_TAP_DIA = 2.500
M3_TOP_TAP_DEPTH = 5.500  # Z = -3.000 to +2.500 (stays below 5mm chamfer start Z=+2.700!)
M3_THRU_DIA = 3.300
M3_CB_DIA = 6.000
M3_CB_TOP_Z = -6.000      # 3.000 mm shoulder thickness below Z_SEAM (-3.000)

M3_SCREWS = [
    # (id, x, y)
    ("FL",  CASE_X_MIN + 6.805, CASE_Y_MIN + 8.103),  # (-146.570, -52.022) clears R10 corner
    ("FM1", -55.000,            CASE_Y_MIN + 7.000),  # ( -55.000, -53.125)
    ("FM2", +55.000,            CASE_Y_MIN + 7.000),  # ( +55.000, -53.125)
    ("FR",  CASE_X_MAX - 6.805, CASE_Y_MIN + 8.103),  # (+146.570, -52.022)
    ("RL",  CASE_X_MIN + 6.805, CASE_Y_MAX - 8.103),  # (-146.570, +64.022) exits on wing shelf
    ("RM1", -55.000,            CASE_Y_MAX - 8.103),  # ( -55.000, +64.022)
    ("RM2", +55.000,            CASE_Y_MAX - 8.103),  # ( +55.000, +64.022)
    ("RR",  CASE_X_MAX - 6.805, CASE_Y_MAX - 8.103),  # (+146.570, +64.022) exits on wing shelf
]

# 5x Top-Mount Plate Tabs (Dalco 959 Mini proven positions, SI FRL M2.5x0.45 screws)
M2P5_TAP_DIA = 2.075
M2P5_TAP_DEPTH = 5.000    # Z = 0.000 to +5.000 (2.70 mm solid aluminum above blind hole!)
PLATE_TAB_HOLE_DIA = 2.700
PLATE_TAB_W = 12.000      # Tab width along X
PLATE_TAB_CORNER_R = 1.0
PLATE_TAB_POCKET_CLEARANCE = 0.500
PLATE_TAB_HOLE_Y_REAR = +52.500   # 3.00 mm beyond rear cavity (+49.500), clears CON301 & stabs
PLATE_TAB_HOLE_Y_FRONT = -51.625  # 3.00 mm beyond front cavity (-48.625)
PLATE_TAB_TIP_EXTENT = 6.000      # Distance from hole center? No, half-length past hole = 3.0 mm

PLATE_TABS = [
    # (id, x, y_hole, side)
    ("RL", -BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_REAR,  "REAR"),
    ("RC",  0.000,            PLATE_TAB_HOLE_Y_REAR,  "REAR"),
    ("RR", +BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_REAR,  "REAR"),
    ("FL", -BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_FRONT, "FRONT"),
    ("FR", +BLOCKER_X_CENTER, PLATE_TAB_HOLE_Y_FRONT, "FRONT"),
]

# Plate outer body (0.5 mm clearance per side inside Top/Bottom cavity)
PLATE_BODY_W = 285.750    # Exact 15u (matches Dalco 959 Mini plate body)
PLATE_BODY_H = 95.250     # Exact 5u
PLATE_X_MIN = -PLATE_BODY_W / 2.0  # -142.875
PLATE_X_MAX = +PLATE_BODY_W / 2.0  # +142.875
PLATE_Y_MIN = -PLATE_BODY_H / 2.0  #  -47.625
PLATE_Y_MAX = +PLATE_BODY_H / 2.0  #  +47.625
PLATE_CORNER_R = 1.5

# Standard MX switch & Cherry PCB-mount stabilizer cutouts (verified vs Dalco PLATE_ANSI_V2.step)
MX_CUTOUT = 14.0
MX_CUTOUT_R = 0.5
STAB_HOUSING_W = 6.75
STAB_HOUSING_H = 14.0

# ==============================================================================
# 7. RUBBER FEET (4x Ø8.50 x 0.60 mm on 7.5 deg bottom plane)
# ==============================================================================
FOOT_DIA = 8.500
FOOT_DEPTH = 0.600
FOOT_MARGIN_FROM_CREASE = 8.000  # Exact SI FRL design rule!

# Compute exact (u, v) on 7.5 deg bottom plane (w = 0)
_v_front_crease = (Y_FRONT_CREASE - Y_REAR_RIDGE) / COS_A  # negative
_v_front_foot = _v_front_crease + FOOT_MARGIN_FROM_CREASE
_v_rear_foot = -FOOT_MARGIN_FROM_CREASE

# Rear foot X inset: inner wing bevel crease in (u, v) runs from (|u|=CASE_X_MAX-20, y=Y_WING_FRONT_START)
# at angle atan(sin(7.5°))? Exact: on w=0, z = Z_WING_SHELF - (|x| - (CASE_X_MAX - 20))
# equals Z_FRONT_CREASE - (y - Y_FRONT_CREASE)*TAN_A -> |x|_crease(y) = CASE_X_MAX - 20 - (Z_WING_SHELF - z_bottom_plane(y))
_y_rear_foot = Y_REAR_RIDGE + _v_rear_foot * COS_A
_x_wing_crease_at_rear_foot = CASE_X_MAX - WING_INNER_X_OFFSET - (Z_WING_SHELF - z_bottom_plane(_y_rear_foot))
_x_rear_foot = _x_wing_crease_at_rear_foot - FOOT_MARGIN_FROM_CREASE * math.sqrt(1.0 + SIN_A * SIN_A)
_x_front_foot = CASE_X_MAX - 17.000  # Exact SI FRL 17.0 mm from outer side wall

RUBBER_FEET_UV = [
    ("FL", -_x_front_foot, _v_front_foot),
    ("FR", +_x_front_foot, _v_front_foot),
    ("RL", -_x_rear_foot,  _v_rear_foot),
    ("RR", +_x_rear_foot,  _v_rear_foot),
]


# ==============================================================================
# 8. MATHEMATICAL SANITY CHECKS
# ==============================================================================
def verify_params() -> None:
    # Overall dimensions
    assert abs(CASE_W - 306.750) < 1e-6
    assert abs(CASE_D - 132.250) < 1e-6
    assert abs(KEYWELL_W - 286.750) < 1e-6
    assert abs(KEYWELL_H - 96.250) < 1e-6

    # Z stackup clearances
    assert Z_TOP - Z_PLATE_TOP >= 7.5, "Bezel lip too low for MX housings"
    assert Z_PLATE_BOT - Z_SEAM >= 1.4, "M2.5 button head may protrude past seam"
    assert Z_PLATE_TOP - Z_PCB_TOP == 5.0, "Cherry MX plate-top to PCB-top must be 5.0 mm"
    assert Z_KAILH_SOCKET_BOT - Z_CAVITY_FLOOR_MAIN >= 2.0, "Insufficient socket-to-floor clearance"
    assert Z_JST_SH_BOT - Z_CAVITY_FLOOR_MAIN >= 1.0, "Insufficient JST-to-floor clearance"

    # Rear cavity clears Waffling60 onboard USB-C CON301
    assert CAVITY_Y_MAX >= WAFFLING_CON301_USB_BOUNDS[3] + 0.5, "Rear cavity hits CON301"

    # Top M3 blind holes stay strictly below 5 mm top chamfer start (Z=+2.700)
    top_chamfer_start_z = Z_TOP - TOP_CHAMFER_FLR
    assert Z_SEAM + M3_TOP_TAP_DEPTH < top_chamfer_start_z, "M3 tap drill enters chamfer zone!"

    # Top M2.5 blind holes leave >= 2.5 mm aluminum above tip
    assert Z_TOP - (Z_PLATE_TOP + M2P5_TAP_DEPTH) >= 2.5, "M2.5 blind hole too close to top surface"

    # Plate tabs clear front bevel (Y_min + 5.0) and M3 screws
    for tid, tx, ty, side in PLATE_TABS:
        tab_y_edge = ty + (3.0 if side == "REAR" else -3.0)
        assert abs(tab_y_edge - (CASE_Y_MIN if side == "FRONT" else CASE_Y_MAX)) >= 5.0
        for sid, sx, sy in M3_SCREWS:
            dist = math.hypot(tx - sx, ty - sy)
            assert dist >= 6.0, f"Plate tab {tid} too close to M3 screw {sid}: {dist:.2f} mm"

    # Rear tab RL clears CON301 USB-C and CON302 JST-SH
    rl_tab_x_min = -BLOCKER_X_CENTER - PLATE_TAB_W / 2.0
    assert rl_tab_x_min - WAFFLING_CON301_USB_BOUNDS[1] >= 5.0, "RL tab too close to CON301"

    # Alignment pin slots clear plate tab relief pockets and M3 counterbores
    for pid, px, py, orient in ALIGNMENT_PINS:
        hx = (SLOT_LEN if orient == "X" else SLOT_W) / 2.0
        hy = (SLOT_W if orient == "X" else SLOT_LEN) / 2.0
        for tid, tx, ty, side in PLATE_TABS:
            thx = (PLATE_TAB_W + 2.0 * PLATE_TAB_POCKET_CLEARANCE) / 2.0
            ty_min = (CAVITY_Y_MAX if side == "REAR" else ty - 3.0 - PLATE_TAB_POCKET_CLEARANCE)
            ty_max = (ty + 3.0 + PLATE_TAB_POCKET_CLEARANCE if side == "REAR" else CAVITY_Y_MIN)
            overlap_x = (px + hx > tx - thx - 2.0) and (px - hx < tx + thx + 2.0)
            overlap_y = (py + hy > ty_min - 2.0) and (py - hy < ty_max + 2.0)
            assert not (overlap_x and overlap_y), f"Pin {pid} too close to tab pocket {tid}"
        for sid, sx, sy in M3_SCREWS:
            dx = max(0.0, abs(px - sx) - hx)
            dy = max(0.0, abs(py - sy) - hy)
            assert math.hypot(dx, dy) >= M3_CB_DIA / 2.0 + 2.0, f"Pin {pid} too close to M3 {sid}"

    # Front cavity floor step minimum wall thickness >= 2.0 mm
    for y_step_max, z_floor in BOT_FLOOR_STEPS:
        z_ext_at_step_front = z_bottom_plane(CAVITY_Y_MIN if y_step_max == BOT_FLOOR_STEPS[0][0] else BOT_FLOOR_STEPS[0][0])
        assert z_floor - z_ext_at_step_front >= 2.0, f"Thin floor at step y<={y_step_max}: {z_floor - z_ext_at_step_front:.2f} mm"
    z_ext_at_main_start = z_bottom_plane(BOT_FLOOR_STEPS[-1][0])
    assert Z_CAVITY_FLOOR_MAIN - z_ext_at_main_start >= 2.0, f"Thin floor at main start: {Z_CAVITY_FLOOR_MAIN - z_ext_at_main_start:.2f} mm"

    # M3 counterbore exits well below Z_CB_TOP_Z and stays inside outer walls
    for sid, sx, sy in M3_SCREWS:
        assert abs(sx) + M3_CB_DIA / 2.0 <= CASE_X_MAX - 2.5, f"M3 {sid} too close to side wall"
        assert sy - M3_CB_DIA / 2.0 >= CASE_Y_MIN + 2.5, f"M3 {sid} too close to front wall"
        assert sy + M3_CB_DIA / 2.0 <= CASE_Y_MAX - 2.5, f"M3 {sid} too close to rear wall"
        if sy < 0:
            z_ext = z_bottom_plane(sy)
        elif abs(sx) > CASE_X_MAX - WING_OUTER_BEVEL - WING_SHELF_WIDTH:
            z_ext = Z_WING_SHELF
        else:
            z_ext = Z_REAR_RIDGE + (sy - Y_REAR_RIDGE) * REAR_BEVEL_SLOPE
        cb_depth = M3_CB_TOP_Z - z_ext
        assert cb_depth >= 3.5, f"M3 {sid} counterbore too shallow: {cb_depth:.2f} mm"

    # UDB C3 bay roof & M2 holes clearances
    assert UDB_W_FLOOR - M2_TAP_DEPTH >= 1.5, "M2 tap drill too close to bottom plane"
    _, y_bay_roof, z_bay_roof = uvw_to_xyz(0.0, UDB_V_BAY_BACK, USB_BAY_ROOF_W)
    assert z_bay_roof < Z_CAVITY_FLOOR_MAIN - 0.5, f"USB bay roof too high: {z_bay_roof:.2f} vs floor {Z_CAVITY_FLOOR_MAIN}"
    assert y_bay_roof > CAVITY_Y_MAX, f"USB bay roof Y {y_bay_roof:.2f} inside cavity {CAVITY_Y_MAX}"


if __name__ == "__main__":
    verify_params()
    print("=== MISCELLANEOUS60 MASTER PARAMS VERIFIED ===")
    print(f"Outer envelope : {CASE_W:.3f} x {CASE_D:.3f} mm (X:[{CASE_X_MIN:.3f},{CASE_X_MAX:.3f}], Y:[{CASE_Y_MIN:.3f},{CASE_Y_MAX:.3f}])")
    print(f"Keywell (WKL)  : {KEYWELL_W:.3f} x {KEYWELL_H:.3f} mm, blockers W={BLOCKER_W:.3f} D={BLOCKER_D:.3f} at X=±{BLOCKER_X_CENTER:.3f}")
    print(f"Z stackup      : top={Z_TOP:.3f} | plate=[{Z_PLATE_BOT:.3f},{Z_PLATE_TOP:.3f}] | seam={Z_SEAM:.3f} | pcb=[{Z_PCB_BOT:.3f},{Z_PCB_TOP:.3f}] | floor={Z_CAVITY_FLOOR_MAIN:.3f}")
    print(f"Clearances     : lip={Z_TOP-Z_PLATE_TOP:.2f} | socket->floor={Z_KAILH_SOCKET_BOT-Z_CAVITY_FLOOR_MAIN:.2f} | jst->floor={Z_JST_SH_BOT-Z_CAVITY_FLOOR_MAIN:.2f} | con301->rear={CAVITY_Y_MAX-WAFFLING_CON301_USB_BOUNDS[3]:.2f}")
    print(f"Bottom profile : front_wall_bot={Z_FRONT_WALL_BOT:.3f} | front_crease=({Y_FRONT_CREASE:.3f},{Z_FRONT_CREASE:.3f}) | ridge=({Y_REAR_RIDGE:.3f},{Z_REAR_RIDGE:.3f}) | rear_wall_bot={Z_REAR_WALL_BOT:.3f}")
    print(f"Side wings     : shelf Z={Z_WING_SHELF:.3f}, Y=[{Y_WING_FRONT_START:.3f}, {Y_WING_REAR_END:.3f}], rear flat pad half-W={CASE_X_MAX - WING_INNER_X_OFFSET - (Z_WING_SHELF - Z_REAR_RIDGE):.2f}")
    print(f"UDB C3 (u,v,w) : center=(0,{UDB_V_PCB_CENTER:.3f},{UDB_W_PCB_BOT:.3f}) | usb_center_w={UDB_W_USB_CENTER:.3f} | bay_roof_w={USB_BAY_ROOF_W:.3f}")
    print(f"UDB roof (Y,Z) : {uvw_to_xyz(0.0, UDB_V_BAY_BACK, USB_BAY_ROOF_W)[1:]}")
    print(f"Rubber feet    : {[(f[0], round(uvw_to_xyz(f[1],f[2],0)[0],2), round(uvw_to_xyz(f[1],f[2],0)[1],2), round(uvw_to_xyz(f[1],f[2],0)[2],2)) for f in RUBBER_FEET_UV]}")
    print(f"Front floor w/ : step1={-9.0-z_bottom_plane(CAVITY_Y_MIN):.2f}, step2={-10.0-z_bottom_plane(-43.0):.2f}, main={Z_CAVITY_FLOOR_MAIN-z_bottom_plane(-38.0):.2f}")
