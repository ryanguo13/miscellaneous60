# Miscellaneous60 — JLC3DP Heat-Set Insert Variant Verification Report

- **Date:** 2026-12-29
- **Result:** **PASS — 42 / 42 automated checks passed**
- **Verifier Script:** [verify_3dp.py](file:///c:/Users/jguo121/Documents/miscellaneous60/scripts/verify_3dp.py)
- **Assembly STEP:** [misc60_3dp_assembly.step](file:///c:/Users/jguo121/Documents/miscellaneous60/export/3dp_jlc/misc60_3dp_assembly.step)
- **Insert Preview STEP:** [heat_set_inserts_preview.step](file:///c:/Users/jguo121/Documents/miscellaneous60/export/3dp_jlc/heat_set_inserts_preview.step) (`17` hollow brass solids: `13× M3×4×3` + `4× M2×3.2×3.0`)
- **Parametric Spec:** [params_3dp.py](file:///c:/Users/jguo121/Documents/miscellaneous60/cad/params_3dp.py)
- **Ordering & Assembly Guide:** [jlc_3dp_guide.md](file:///c:/Users/jguo121/Documents/miscellaneous60/docs/jlc_3dp_guide.md)

---

## 1. Weight Comparison (JLC MJF PA12 vs SLA 9000R vs CNC Al 6061)

| Component | Volume (`cm³`) | MJF PA12 (`1.01 g/cm³`) | SLA 9000R (`1.18 g/cm³`) | CNC Al 6061 (`2.70 g/cm³`) |
| --- | ---: | ---: | ---: | ---: |
| Top Case (`misc60_top_wkl_3dp`) | `132.09` | `133.41 g` | `155.86 g` | `358.08 g` *(132.62 cm³)* |
| Bottom Case (`misc60_bottom_3dp`) | `337.69` | `341.07 g` | `398.48 g` | `912.54 g` *(337.98 cm³)* |
| Plate M3 `1.5 mm` (`misc60_plate_mx_wkl_3dp_m3`) | `22.53` | `22.76 g` *(ref only)* | `26.59 g` *(ref only)* | `60.82 g` *(22.52 cm³)* |
| Brass Inserts (`13× M3×4×3` + `4× M2×3.2×3.0`, `8.49 g/cm³`) | `0.355` | `3.02 g` | `3.02 g` | — *(direct tapped)* |
| **Shells + Brass Inserts** *(Top + Bottom + 17× Inserts)* | **`470.14`** | **`477.50 g`** | **`557.36 g`** | **`1,270.62 g`** *(shells only)* |
| **Full Kit w/ Al 6061 Plate** *(Recommended Build)* | **`492.66`** | **`538.31 g`** | **`618.18 g`** | **`1,331.44 g`** |

- **Mass reduction (Shells + Inserts vs CNC Al 6061):** **`-62.4%`** for MJF PA12 (`477.50 g` vs `1,270.62 g`), **`-56.1%`** for SLA 9000R (`557.36 g` vs `1,270.62 g`).
- **Note:** Recommended plate manufacturing is laser-cut / CNC `1.5 mm` **FR4 or Al 6061** from [misc60_plate_mx_wkl_3dp_m3.dxf](file:///c:/Users/jguo121/Documents/miscellaneous60/export/3dp_jlc/misc60_plate_mx_wkl_3dp_m3.dxf) rather than 3D printing.

---

## 2. Full Automated Verification Table (42 / 42 PASS)

| Status | Category | Check | Measured | Requirement |
| :---: | --- | --- | --- | --- |
| PASS | STEP Validity | `misc60_top_wkl_3dp.step` | `isValid=True, solids=1, V=132,087.54 mm³` | `isValid=True, solids=1` |
| PASS | STEP Validity | `misc60_bottom_3dp.step` | `isValid=True, solids=1, V=337,693.61 mm³` | `isValid=True, solids=1` |
| PASS | STEP Validity | `misc60_plate_mx_wkl_3dp_m3.step` | `isValid=True, solids=1, V=22,534.51 mm³` | `isValid=True, solids=1` |
| PASS | STEP Validity | `heat_set_inserts_preview.step` | `isValid=True, solids=17, V=355.41 mm³` | `isValid=True, solids=17` |
| PASS | STEP Validity | `udb_c3_mounted.step` | `isValid=True, solids=9, V=604.11 mm³` | `isValid=True, solids=9` |
| PASS | STEP Validity | `waffling60_envelope.step` | `isValid=True, solids=5, V=83,649.45 mm³` | `isValid=True, solids=5` |
| PASS | Interference | `(top_3dp, bottom_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(plate_3dp, top_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(plate_3dp, bottom_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(udb_c3_mounted, bottom_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(udb_c3_mounted, top_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(waffling60_envelope, bottom_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(waffling60_envelope, top_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `(waffling60_envelope, plate_3dp)` | `0.000000 mm³` | `< 1e-04 mm³` |
| PASS | Interference | `5×` virtual M3 ISO 7380 BHCS vs `bottom_3dp` | `max_inter=0.000000 mm³, min_z_clr=0.650 mm` | `0.000000 (< 1e-04) mm³, clr > 0.50 mm` |
| PASS | Insert Audit | Top `13×` `M3×4×3` lead-in cones (`0.30×45°`) | `count=13` | `count=13` |
| PASS | Insert Audit | Top `13/13` `M3×4×3` hole dia & depth | `n=13, max_ΔØ=0.0000, max_Δd=0.0000 mm` | `n=13, Ø3.600 × 5.000 mm (±0.01/0.02)` |
| PASS | Insert Audit | Top case hole roof wall (`8× CASE`) | `min=5.700 mm` | `>= 5.70 mm` |
| PASS | Insert Audit | Top plate-tab hole roof wall (`5× TAB`) | `min=2.700 mm` | `>= 2.70 mm` |
| PASS | Insert Audit | `FM1`/`FM2` radial wall to front cavity | `FM1=3.050, FM2=3.050 mm (front=4.850)` | `>= 3.00 mm` |
| PASS | Insert Audit | `FL`/`FR` radial wall to `R10` front corner | `FL=4.484, FR=4.484 mm` | `>= 3.00 mm` |
| PASS | Insert Audit | `FL`/`FR` radial wall to `R3` cavity corner | `FL=3.441, FR=3.441 mm` | `>= 3.00 mm` |
| PASS | Insert Audit | Rear plate tabs → keywell opening | `RL=3.075, RC=3.075, RR=3.075 mm` | `>= 3.00 mm` |
| PASS | Insert Audit | Front plate tabs → `5×45°` bevel (perp) | `FL=3.111, FR=3.111 mm` | `>= 3.00 mm` |
| PASS | Insert Audit | Bottom `4/4` UDB `M2×3.2×3.0` dia & depth | `n=4, max_ΔØ=0.0000, max_Δd=0.0000 mm` | `n=4, Ø3.000 × 3.800 mm (±0.01/0.02)` |
| PASS | Insert Audit | Bottom UDB M2 remaining floor (`w=0`) | `min=1.700 mm` | `>= 1.70 mm` |
| PASS | Insert Audit | UDB raised strips & central trench | `strips_w=5.500 mm, trench_w=5.000 mm, width=9.000 mm` | `strips w=5.500, trench w=5.000 (u=±4.50)` |
| PASS | Tolerances | `8×` M3 case thru/CB concentricity & dia | `n=(8,8,8), err=(0.00000,0.00000), ΔØ=(0.0000,0.0000)` | `n=(8,8,8), < 0.01 mm, Ø3.50/Ø6.40` |
| PASS | Tolerances | `5×` M3 tab (plate vs top vs BHCS relief) | `n=(5,5,5), err=(0.00000,0.00000), Ø=(3.200/7.500)` | `n=(5,5,5), < 0.01 mm, Ø3.20/Ø7.50` |
| PASS | Tolerances | `4×` M2 UDB C3 concentricity (`udb` vs `bot`) | `n=(4,4), max_err=0.00000 mm` | `n=(4,4), < 0.01 mm` |
| PASS | Tolerances | `6×` alignment pins vs 3DP slots | `ctr_err=0.00000, rad=0.300..0.300, vert=0.400 mm` | `ctr < 0.01, rad=0.30±0.02, vert=0.40±0.02 mm` |
| PASS | Tolerances | Rear USB-C obround cutout & centering | `10.400×4.650 R2.050 (nR=4), off=0.00000, clr=(0.730,0.720)` | `10.40×4.65 R2.05 (nR=4), off < 0.05 mm` |
| PASS | Tolerances | Bottom `8×` M3 CB shoulder thickness | `min=3.000 mm` | `>= 2.50 mm` |
| PASS | Mesh QC | `misc60_bottom_3dp.3mf` | `wt=True, vol_ok=True, faces=29,804, ΔV=0.0001%, unit=millimeter` | `wt=True, vol_ok=True, ΔV < 0.1%, unit=mm` |
| PASS | Mesh QC | `misc60_bottom_3dp.stl` | `wt=True, vol_ok=True, faces=29,804, ΔV=0.0001%` | `wt=True, vol_ok=True, ΔV < 0.1%` |
| PASS | Mesh QC | `misc60_plate_mx_wkl_3dp_m3.3mf` | `wt=True, vol_ok=True, faces=51,356, ΔV=0.0002%, unit=millimeter` | `wt=True, vol_ok=True, ΔV < 0.1%, unit=mm` |
| PASS | Mesh QC | `misc60_plate_mx_wkl_3dp_m3.stl` | `wt=True, vol_ok=True, faces=51,356, ΔV=0.0002%` | `wt=True, vol_ok=True, ΔV < 0.1%` |
| PASS | Mesh QC | `misc60_top_wkl_3dp.3mf` | `wt=True, vol_ok=True, faces=28,712, ΔV=0.0003%, unit=millimeter` | `wt=True, vol_ok=True, ΔV < 0.1%, unit=mm` |
| PASS | Mesh QC | `misc60_top_wkl_3dp.stl` | `wt=True, vol_ok=True, faces=28,712, ΔV=0.0003%` | `wt=True, vol_ok=True, ΔV < 0.1%` |
| PASS | Build Envelope | `top_3dp` vs JLC3DP printers | `306.75×132.25×10.70 mm (MJF_PA12:OK, SLS_PA12:OK, SLA_9000R:OK)` | Fits MJF/SLS/SLA build volumes |
| PASS | Build Envelope | `bottom_3dp` vs JLC3DP printers | `306.75×132.25×23.27 mm (MJF_PA12:OK, SLS_PA12:OK, SLA_9000R:OK)` | Fits MJF/SLS/SLA build volumes |
| PASS | Build Envelope | `plate_3dp` vs JLC3DP printers | `285.75×110.62×1.50 mm (MJF_PA12:OK, SLS_PA12:OK, SLA_9000R:OK)` | Fits MJF/SLS/SLA build volumes |

---

## 3. Detailed Heat-Set Insert & Relief Audits

### 3.1 Top Case — 13× Unified JLC `M3×4×3` Blind Holes (`Ø3.600 × 5.000 mm` + `0.30×45°` Lead-In)

| ID | Center `(X, Y)` mm | Mouth `Z` (mm) | Measured Hole | Roof Wall (mm) | Critical Radial Wall (mm) |
| --- | --- | ---: | :---: | ---: | --- |
| `CASE_FL` | `(-146.570, -52.022)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `4.484` (`R10`), `3.441` (`R3` cav) |
| `CASE_FM1` | `(-55.000, -53.475)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `3.050` (cav), `4.850` (front) |
| `CASE_FM2` | `(+55.000, -53.475)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `3.050` (cav), `4.850` (front) |
| `CASE_FR` | `(+146.570, -52.022)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `4.484` (`R10`), `3.441` (`R3` cav) |
| `CASE_RL` | `(-146.570, +64.022)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `≥ 4.850` (outer) |
| `CASE_RM1` | `(-55.000, +64.022)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `≥ 4.850` (outer) |
| `CASE_RM2` | `(+55.000, +64.022)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `≥ 4.850` (outer) |
| `CASE_RR` | `(+146.570, +64.022)` | `-3.000` | `Ø3.600 × 5.000` | `5.700` | `≥ 4.850` (outer) |
| `TAB_RL` | `(-104.775, +53.000)` | `0.000` | `Ø3.600 × 5.000` | `2.700` | `3.075` (to keywell `+48.125`) |
| `TAB_RC` | `(0.000, +53.000)` | `0.000` | `Ø3.600 × 5.000` | `2.700` | `3.075` (to keywell `+48.125`) |
| `TAB_RR` | `(+104.775, +53.000)` | `0.000` | `Ø3.600 × 5.000` | `2.700` | `3.075` (to keywell `+48.125`) |
| `TAB_FL` | `(-104.775, -51.625)` | `0.000` | `Ø3.600 × 5.000` | `2.700` | `3.111` (perp to `5×45°` bevel) |
| `TAB_FR` | `(+104.775, -51.625)` | `0.000` | `Ø3.600 × 5.000` | `2.700` | `3.111` (perp to `5×45°` bevel) |

- Every radial wall exceeds JLC3DP's `3.00 mm` heat-set insert design rule (minimum: `3.050 mm` at `FM1`/`FM2` → front cavity after `-0.35 mm` shift; `3.075 mm` at rear tabs → keywell after `+0.50 mm` shift; `3.111 mm` perp to `5.0×45°` front bevel).
- `13/13` analytical `0.30 mm × 45°` lead-in cones confirmed on the Top Case mouths.

### 3.2 Bottom Case — 4× UDB C3 `M2×3.2×3.0` Blind Holes (Normal to `7.5°` Plane)

| ID | `(u, v)` mm | Mouth `w` (mm) | Measured Hole | Remaining Floor (`w=0`) |
| --- | --- | ---: | :---: | ---: |
| `UDB_1` | `(-7.00, -19.00)` | `5.500` | `Ø3.000 × 3.800` | `1.700 mm` |
| `UDB_2` | `(+7.00, -19.00)` | `5.500` | `Ø3.000 × 3.800` | `1.700 mm` |
| `UDB_3` | `(-7.00, -6.50)` | `5.500` | `Ø3.000 × 3.800` | `1.700 mm` |
| `UDB_4` | `(+7.00, -6.50)` | `5.500` | `Ø3.000 × 3.800` | `1.700 mm` |

- **Solid raised mounting strips:** `w = 5.500 mm` across `u ∈ [-11.0, -4.5]` and `u ∈ [+4.5, +11.0]` (no fragile `Ø4.0 mm` CNC standoff rings).
- **Central solder/component relief trench:** `w = 5.000 mm` (`0.500 mm` step below mounting strips) across `u ∈ [-4.5, +4.5]` (width `9.000 mm`), `v ∈ [-24.0, -4.5]`.

### 3.3 Virtual `5× M3 ISO 7380 BHCS` Button Heads vs Bottom Case Relief Pockets

Each virtual head (`Ø5.70 × 1.65 mm` below `Z_PLATE_BOT = -1.500 mm`, bottom at `Z = -3.150 mm`) was intersected directly against `misc60_bottom_3dp.step`:

| Tab | Interference (`mm³`) | Pocket Spec | Measured Floor `Z` (mm) | Head-to-Floor Clearance (mm) |
| :---: | ---: | :---: | ---: | ---: |
| `RL` | `0.000000` | `Ø7.50 × 0.80 mm` | `-3.800` | `0.650` |
| `RC` | `0.000000` | `Ø7.50 × 0.80 mm` | `-3.800` | `0.650` |
| `RR` | `0.000000` | `Ø7.50 × 0.80 mm` | `-3.800` | `0.650` |
| `FL` | `0.000000` | `Ø7.50 × 0.80 mm` | `-3.800` | `0.650` |
| `FR` | `0.000000` | `Ø7.50 × 0.80 mm` | `-3.800` | `0.650` |

### 3.4 6× Alignment Pins / Widened 3DP Slots

| ID | Center Error (mm) | Pin (`L×W×H` mm) | Slot (`L×W×D` mm) | Radial Clearance (mm) | Vertical Clearance (mm) |
| --- | ---: | :---: | :---: | :---: | ---: |
| `left` | `0.00000` | `8.00 × 2.00 × 1.00` | `8.60 × 2.60 × 1.40` | `0.300 / 0.300` | `0.400` |
| `right` | `0.00000` | `8.00 × 2.00 × 1.00` | `8.60 × 2.60 × 1.40` | `0.300 / 0.300` | `0.400` |
| `front_L` | `0.00000` | `8.00 × 2.00 × 1.00` | `8.60 × 2.60 × 1.40` | `0.300 / 0.300` | `0.400` |
| `front_R` | `0.00000` | `8.00 × 2.00 × 1.00` | `8.60 × 2.60 × 1.40` | `0.300 / 0.300` | `0.400` |
| `rear_L` | `0.00000` | `8.00 × 2.00 × 1.00` | `8.60 × 2.60 × 1.40` | `0.300 / 0.300` | `0.400` |
| `rear_R` | `0.00000` | `8.00 × 2.00 × 1.00` | `8.60 × 2.60 × 1.40` | `0.300 / 0.300` | `0.400` |

---

## 4. Mesh Watertightness & JLC3DP Build Envelope Audit

| File (`export/3dp_jlc/`) | Size (Bytes) | Faces | Watertight | Valid Volume | Mesh vs STEP `ΔV` | 3MF Unit |
| --- | ---: | ---: | :---: | :---: | ---: | :---: |
| `misc60_top_wkl_3dp.3mf` | `324,346` | `28,712` | Yes | Yes | `0.0003%` | `millimeter` |
| `misc60_top_wkl_3dp.stl` | `1,435,684` | `28,712` | Yes | Yes | `0.0003%` | *(binary STL)* |
| `misc60_bottom_3dp.3mf` | `373,428` | `29,804` | Yes | Yes | `0.0001%` | `millimeter` |
| `misc60_bottom_3dp.stl` | `1,490,284` | `29,804` | Yes | Yes | `0.0001%` | *(binary STL)* |
| `misc60_plate_mx_wkl_3dp_m3.3mf` | `582,433` | `51,356` | Yes | Yes | `0.0002%` | `millimeter` |
| `misc60_plate_mx_wkl_3dp_m3.stl` | `2,567,884` | `51,356` | Yes | Yes | `0.0002%` | *(binary STL)* |

| Part | Bounding Box (`X × Y × Z` mm) | `MJF PA12` (`380×284×380`) | `SLS PA12` (`330×330×420`) | `SLA 9000R` (`600×600×400`) |
| --- | :---: | :---: | :---: | :---: |
| `misc60_top_wkl_3dp` | `306.75 × 132.25 × 10.70` | **PASS** | **PASS** | **PASS** |
| `misc60_bottom_3dp` | `306.75 × 132.25 × 23.27` | **PASS** | **PASS** | **PASS** |
| `misc60_plate_mx_wkl_3dp_m3` | `285.75 × 110.62 × 1.50` | **PASS** | **PASS** | **PASS** |

All `.stl`, `.3mf`, `.step`, and `.dxf` deliverables in `export/3dp_jlc/` pass automated geometric, tolerance, DFM, interference, mesh watertightness, and printer-envelope verification with zero issues.
