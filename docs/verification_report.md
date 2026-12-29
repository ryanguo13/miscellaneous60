# Miscellaneous60 Assembly Verification Report

- **Date:** 2026-12-29
- **Result:** **PASS — 42 / 42 automated checks passed**
- **Assembly STEP:** [misc60_assembly.step](file:///c:/Users/jguo121/Documents/miscellaneous60/export/misc60_assembly.step)
- **Mounted Helper STEPs:** [udb_c3_mounted.step](file:///c:/Users/jguo121/Documents/miscellaneous60/export/udb_c3_mounted.step), [waffling60_envelope.step](file:///c:/Users/jguo121/Documents/miscellaneous60/export/waffling60_envelope.step)
- **Verifier Script:** [verify_assembly.py](file:///c:/Users/jguo121/Documents/miscellaneous60/scripts/verify_assembly.py)
- **Raw JSON Metrics:** [verification_results.json](file:///c:/Users/jguo121/Documents/miscellaneous60/docs/verification_results.json)

---

## 1. Summary & Mass Estimates (Al 6061-T6, `2.70 g/cm³`)

| Part | File | BRep Valid | Solids | Volume (`mm³`) | Est. Mass (`g`) |
| --- | --- | :---: | :---: | ---: | ---: |
| Top Case (WKL) | `export/misc60_top_wkl.step` | Yes | 1 | `132,621.00` | `358.08` |
| Bottom Case | `export/misc60_bottom.step` | Yes | 1 | `337,978.36` | `912.54` |
| Plate (1.5 mm MX WKL) | `export/misc60_plate_mx_wkl.step` | Yes | 1 | `22,524.88` | `60.82` |
| **Total CNC Aluminum** | *(Top + Bottom + Plate)* | — | **3** | **`493,124.24`** | **`1,331.44`** |
| ai03 UDB C3 (mounted) | `export/udb_c3_mounted.step` | Yes | 9 | `604.1` | *(FR4/conn)* |
| Waffling60 Envelope | `export/waffling60_envelope.step` | Yes | 5 | `83,649.4` | *(PCB keepout)* |

- **Outer Envelope:** `306.750 × 132.250 mm` (`X ∈ [-153.375, +153.375]`, `Y ∈ [-60.125, +72.125]`)
- **Top Case Z Range:** `[-3.000, +7.700] mm` (height `10.700 mm`)
- **Bottom Case Z Range:** `[-25.266, -2.000] mm` (pin tips at `-2.000 mm`, seam at `-3.000 mm`)
- **Plate Z Range:** `[-1.500, 0.000] mm` (`1.500 mm` thickness)

---

## 2. Full Automated Verification Table (42 / 42 PASS)

| Status | Category | Check | Measured | Requirement |
| :---: | --- | --- | --- | --- |
| PASS | Validity | `top_case` BRep valid & solid count | `valid=True, solids=1, vol=132621.0 mm³` | `valid=True, solids=1` |
| PASS | Validity | `bottom_case` BRep valid & solid count | `valid=True, solids=1, vol=337978.4 mm³` | `valid=True, solids=1` |
| PASS | Validity | `plate` BRep valid & solid count | `valid=True, solids=1, vol=22524.9 mm³` | `valid=True, solids=1` |
| PASS | Validity | `udb_c3_mounted` BRep valid & solid count | `valid=True, solids=9, vol=604.1 mm³` | `valid=True, solids=9` |
| PASS | Validity | `waffling60_envelope` BRep valid & solid count | `valid=True, solids=5, vol=83649.4 mm³` | `valid=True, solids=5` |
| PASS | Envelope | Assembled outer `W × D` | `306.750 × 132.250 mm` | `306.750 × 132.250 mm (±0.02)` |
| PASS | Interference | `top_case` vs `bottom_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `plate` vs `top_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `plate` vs `bottom_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `udb_c3` vs `bottom_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `udb_c3` vs `top_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `waffling60_envelope` vs `bottom_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `waffling60_envelope` vs `top_case` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `waffling60_envelope` vs `plate` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `udb_c3` vs `waffling60_envelope` | `0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `con301_usb` vs case / UDB | `bot=0.000000, top=0.000000, udb=0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `con302_jst` vs case / UDB | `bot=0.000000, top=0.000000, udb=0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `kailh_sockets` vs case / UDB | `bot=0.000000, top=0.000000, udb=0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Interference | `u301_mcu` vs case / UDB | `bot=0.000000, top=0.000000, udb=0.000000 mm³` | `< 1e-4 mm³` |
| PASS | Concentricity | 8× M3 tap (top) vs thru (bot) | `n=(8,8), max_err=0.00000 mm` | `n=(8,8), < 0.02 mm` |
| PASS | Concentricity | 8× M3 tap (top) vs counterbore (bot) | `n=(8,8), max_err=0.00000 mm` | `n=(8,8), < 0.02 mm` |
| PASS | Concentricity | 5× M2.5 plate holes vs top taps | `n=(5,5), max_err=0.00000 mm` | `n=(5,5), < 0.02 mm` |
| PASS | Concentricity | 4× M2 UDB C3 holes vs bot taps | `n=(4,4), max_err=0.00000 mm` | `n=(4,4), < 0.02 mm` |
| PASS | Concentricity | 6× alignment pin vs slot centers | `max_err=0.00000 mm, rad_clr=0.150 mm, vert_clr=0.200 mm` | `ctr < 0.01, rad >= 0.14, vert >= 0.19 mm` |
| PASS | Clearance | Bezel lip (`Z_TOP - Z_PLATE_TOP`) | `7.700 mm` | `>= 7.50 mm` |
| PASS | Clearance | MX plate-top to PCB-top | `5.0000 mm` | `5.000 ± 0.010 mm` |
| PASS | Clearance | Kailh socket bottom → main floor | `2.600 mm` *(step2=`1.600 mm`, step1 z=`-9.000 mm`)* | `>= 2.00 mm` (main) |
| PASS | Clearance | `CON302`/`CON304` JST-SH → floor | `1.454 mm` | `>= 1.00 mm` |
| PASS | Clearance | `CON301` onboard USB-C → rear wall | `bot=0.840 mm, top=0.840 mm` | `>= 0.50 mm` |
| PASS | Clearance | UDB C3 USB-C shell vs obround slot | `offset=0.00000 mm, clr_u=0.530, clr_w=0.520, slot=10.00×4.25 mm` | `offset < 0.10 mm, clr >= 0.30 mm` |
| PASS | Clearance | USB-C plug pocket opening | `18.85 × 12.76 mm` *(up=`4.00`, down=`8.76 mm`)* | `>= 12.0 × 6.5 mm` |
| PASS | Clearance | USB-C outward cable path | `hits=0` *(clear `> 30 mm`)* | `0 hits` |
| PASS | Clearance | JST-SH cable path (`CON302` → UDB C3) | `len=97.1 mm, hits=(0,0), gap=2.60 mm, plug_clr=13.9 mm` | `0 hits, gap >= 1.50, plug >= 10 mm` |
| PASS | Clearance | M2.5 button head above `Z_SEAM` | `head_z=-2.820 mm, clr=0.180 mm` | `> 0.00 mm` |
| PASS | Wall/DFM | Top M3 blind hole → outer surface | `5.200 mm` | `>= 1.50 mm` |
| PASS | Wall/DFM | Bottom M3 CB shoulder thickness | `3.000 mm` | `>= 2.00 mm` |
| PASS | Wall/DFM | Bottom M3 CB → outer edge | `3.805 mm` | `>= 2.50 mm` |
| PASS | Wall/DFM | Top M2.5 blind hole → `Z_TOP` | `2.700 mm` | `>= 2.00 mm` |
| PASS | Wall/DFM | Bottom M2 blind hole → `w=0` plane | `2.000 mm` | `>= 1.40 mm` |
| PASS | Wall/DFM | Front cavity floor step min wall | `step1(-48.4)=2.95, step2(-42.8)=2.69, main(-37.8)=2.35 mm` | `>= 2.00 mm` |
| PASS | Wall/DFM | USB-C port wall thickness | `1.500 mm` | `>= 1.20 mm` |
| PASS | Wall/DFM | Rubber foot pocket → floor/cavity | `4.104 mm` | `>= 2.00 mm` |

---

## 3. ai03 UDB C3 Mounted Pose Verification

- **Raw datum** (`ref/udb_c3.step`): PCB center `(75.0045, -64.7930, 0.0)`, USB-C face at `Y_max = -56.5430`, JST-SH opening `-Y`.
- **Transform:** translate `(-75.0045, +64.7930, 0.0)` → rotate about `+X` by `-7.5°` → translate to `uvw_to_xyz(0.0, -12.750, 5.500)`.
- **M2 Hole Alignment Error:** `0.000000 mm` (requirement `< 0.01 mm`).
- **USB-C Shell Centering Error:** `0.000000 mm` (`du = 0.00000`, `dv = 0.00000`, `dw = 0.00000 mm`, requirement `< 0.05 mm`).
- **Shell Geometry:** `8.940 × 3.210 mm`, flush with inner wall face at `v_rear = -4.500 mm`.
- **Obround Slot Geometry:** `10.00 × 4.25 mm` (`R1.85`), giving `0.530 mm` lateral and `0.520 mm` vertical clearance per side around the shell.

---

## 4. Detailed Spot-Checks & DFM Notes

1. **Top Case M3 Radial Corner Walls (at blind hole tip `Z = +2.40 mm`):**
   - `FL` / `FR`: `5.03 mm` diagonal to front `R10` bevel cone, `5.38 mm` to side wall, `6.34 mm` to front wall.
   - `FM1` / `FM2`: `3.75 mm` to cavity wall, `5.75 mm` to front wall.
   - `RL` / `RR`: `5.56 mm` to side wall, `6.85 mm` to rear wall.
2. **Bottom Case M3 Counterbore Depths (`M3_CB_TOP_Z = -6.000 mm`, `3.000 mm` shoulder):**
   - `FL` / `FR`: `cb_depth = 5.48 mm` (`z_exit = -11.478 mm`).
   - `FM1` / `FM2`: `cb_depth = 5.33 mm` (`z_exit = -11.333 mm`).
   - `RL` / `RR`: `cb_depth = 7.41 mm` (`z_exit = -13.408 mm`, flat exit on `Z_WING_SHELF`).
   - `RM1` / `RM2`: `cb_depth = 10.64 mm` at bore center (`z_exit = -16.641 mm`, elliptical exit on the `37.5°` rear bevel).
   - **Fastener Note:** Uniform **M3×8 mm DIN 912 SHCS** provides `5.0 mm` thread engagement inside the `5.5 mm` deep Top Case blind holes with `0.5 mm` tip clearance across all 8 locations. Use a long-arm 2.5 mm hex key for `RM1`/`RM2`.
3. **JST-SH Cable Routing:**
   - Recommended cable length: **~120–150 mm** 4-pin JST-SH (`1.0 mm` pitch) harness.
   - The physical routed path exits `CON302`/`CON304` (`-92.13, +29.94`) toward `+X`, travels horizontally inside the `2.60 mm` clear cavity channel beneath the Kailh sockets (`Z = -8.40` to `-11.00`), and drops cleanly down into the `22 mm` wide open UDB pocket (`X ∈ [-11, +11], Y ∈ [19, 49]`) with `13.9 mm` straight plug/bend clearance ahead of the UDB C3 JST header (`Y = 33.01, Z = -14.00`).
4. **Waffling60 Compatibility Notes:**
   - Both `waffling60-MXHS-ANSI` (hot-swap) and `waffling60-DB` (solder + daughterboard) clear all cavity walls and floors. If `CON301` (onboard USB-C) is populated on `MXHS-ANSI`, it retains `0.840 mm` rear wall clearance.
   - Note that `ref/waffling60/waffling60-MXHS-ANSI.step` was represented by the verified parametric envelope (`waffling60_envelope.step`) to keep assembly loading sub-second; front floor step 1 (`Z = -9.000 mm` for `Y ≤ -43.000 mm`) still clears the worst-case Kailh socket bottom (`-8.400 mm`) by `0.60 mm`.
5. **No CAD Modifications Required:**
   - All 42 geometry, interference, concentricity, clearance, and DFM checks passed directly on the exported Milestone 2 parts (`top_case`, `bottom_case`, `plate`) without needing any geometry changes.
