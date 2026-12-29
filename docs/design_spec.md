# Miscellaneous60 Design Specification

**Miscellaneous60** converts the 70% NMB **Space Invaders FRL** keyboard into a **60% MX WKL** CNC-machined keyboard, keeping Space Invaders FRL's signature industrial silhouette while integrating:
- **1.5 mm MX top-mount plate** (ANSI + Tsangan 7U WKL, stepped/standard Caps Lock, split/full Backspace, split/full RShift)
- **Waffling60 60% MX PCB** (`waffling60-MXHS-ANSI` hot-swap & `waffling60-DB` daughterboard solder)
- **ai03 Unified Daughterboard C3** (`ref/udb_c3.step`)
- **Dalco 959 Mini** (`ref/dalco/`) as the 60% MX dimensional & mounting reference

## Coordinate System (Master Origin)
- `X = 0`: Left-right symmetry plane (`X ∈ [-153.375, +153.375]`, total width `306.750 mm`)
- `Y = 0`: Center of the `15u × 5u` keywell (`keywell Y ∈ [-48.125, +48.125]`; front outer wall `Y = -60.125`, rear outer wall `Y = +72.125`, total depth `132.250 mm`)
- `Z = 0`: **Top surface of the 1.50 mm MX plate**

## Comparison vs Space Invaders FRL & Dalco 959 Mini

| Feature | Space Invaders FRL (70% NMB) | Dalco 959 Mini (60% MX) | **Miscellaneous60 (60% MX WKL)** |
| --- | --- | --- | --- |
| Width × Depth (mm) | `368.66 × 132.25` | `299.40 × 115.25` | **`306.75 × 132.25`** |
| Bezels L / R / F / R (mm) | `10 / 10 / 12 / 24` | `6.8 / 6.8 / 9.5 / 9.5` | **`10 / 10 / 12 / 24`** (preserved) |
| Outer Corner Radii | Front `R10`, Rear `R1` | Rounded | **Front `R10`, Rear `R1`** (preserved) |
| Top Exterior Bevel | `5.0 × 45°` (F/L/R), `0.4 × 45°` (Rear) | Small chamfer | **`5.0 × 45°` (F/L/R), `0.4 × 45°` (Rear)** (preserved) |
| Typing Angle | `7.5°` | `7.0°` | **`7.5°`** (preserved) |
| Bottom Under-Bevels | `52.5°` F / `37.5°` R (45° to bottom) | Stepped | **`52.5°` F / `37.5°` R (45° to bottom)** (preserved) |
| Side Wings | `3mm × 45°` + `17mm` shelf + `45°` inner | None | **`3mm × 45°` + `17mm` shelf + `45°` inner** (preserved) |
| Seam V-Groove | `0.4 + 0.4 × 45°` | Flush | **`0.4 + 0.4 × 45°`** (preserved) |
| Bezel Lip Above Plate | `7.0 mm` | `7.8 mm` | **`7.7 mm`** |
| Plate | `1.0 mm` NMB | `1.5 mm` MX (5-tab) | **`1.5 mm` MX (5-tab, Dalco positions)** |
| Plate Mounting Screws | 9× `M2.5×0.45` | 5× `M3×0.5` | **5× `M2.5×0.45`** (SI FRL style, clears stabs & PCB) |
| Case Fasteners | 8× `M3×0.5` | 8× `M2.5×0.45` | **8× `M3×0.5`** (4 front + 4 rear) |
| Alignment | 6× pill pins (`8×2×1 mm`) | Pins | **6× pill pins (`8.0×2.0×1.0 mm`)** (preserved) |
| Daughterboard | Squatterboard v1.5 | ai03 UDB C3 | **ai03 UDB C3** (parallel to 7.5° desk plane) |
| Rubber Feet | 4× `Ø8.5 × 0.6 mm` | — | **4× `Ø8.5 × 0.6 mm`** (8 mm from bevel edges) |

## Z-Stackup Summary
- `Z_top = +7.700 mm`
- `Z_plate_top = 0.000 mm`
- `Z_plate_bot = -1.500 mm` (`1.50 mm` plate)
- `Z_seam = -3.000 mm` (Top Case total height `10.70 mm`; clears M2.5 button head `1.32 mm` above seam)
- `Z_pcb_top = -5.000 mm` (exact `5.00 mm` Cherry MX plate-top to PCB-top spec!)
- `Z_pcb_bot = -6.5914 mm` (`1.5914 mm` Waffling60 substrate)
- `Z_kailh_socket_bot = -8.400 mm` (`1.8086 mm` below PCB bottom)
- `Z_jst_sh_bot = -9.546 mm` (`CON302`/`CON304` protrusion `2.955 mm`)
- `Z_usb_c_onboard_bot = -9.801 mm` (`CON301` protrusion `3.21 mm`, if populated)
- `Z_cavity_floor = -11.000 mm` (`2.60 mm` below hot-swap sockets, `1.45 mm` below JST-SH)
- `Z_front_bevel_crease = -10.800 mm` (front vertical height `18.50 mm`)
- `Z_rear_ridge = -25.265 mm` (total height at ridge `32.965 mm`)
- `Z_rear_wall_bot = -10.404 mm` (`7.404 mm` below seam; wing flat shelf `Z = -13.404 mm`)

## Fabrication & Tolerances
- CNC material: 6061-T6 or 6063-T5 aluminum (bead-blasted & anodized).
- General tolerance: `±0.13 mm`.
- Plate: `1.50 mm` aluminum / FR4 / brass / polycarb / CF (export: DXF + STEP).
