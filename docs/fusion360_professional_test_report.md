# Miscellaneous60 — Live Autodesk Fusion 360 Professional Verification Report

> **中文摘要（Executive Summary）**：本报告基于 **Autodesk Fusion `2706.1.17`**（内置 **Python `3.14.7`** / **ASM** 几何内核）通过本地 Streamable HTTP MCP 服务（`http://127.0.0.1:27182/mcp`）对 **Miscellaneous60** 的 **CNC 6061-T6 铝合金版**（`17` 个实体）与 **JLC3DP 热熔螺母 3D 打印版**（`34` 个实体，含 `17×` 黄铜热熔螺母）完成实机端到端验证。结果表明：两个版本全部实体合法有效，ASM 与 CadQuery（OCCT）跨内核最大体积偏差仅 **`0.000998%`**、包围盒偏差 **`0.0000 mm`**；双版本 **`analyzeInterference`** 结构性跨零件干涉均为 **`0` 对 / `0.0000 mm³`**；4 个原生 `adsk.cam` 3+1 轴 CNC 加工坐标系（含 `-Z` 翻转腔体与 `7.5003°` USB-C 倾角工装）建立成功；Fusion 导出的高精细 STL 经 `trimesh` 验证 100% 水密且欧拉数完全一致；JLC3DP 三种工艺（MJF PA12、SLS PA12、SLA 9000R）打印仓余量全部充裕（最小 `23.25 mm`）。共生成 `28` 张无网格工程/渲染图（含 `6` 张本地光追图）与 `2` 份可继续编辑的 `.f3d` 归档（`2.05 MB` / `2.17 MB`）。

- **Report Date (UTC):** `2026-12-30`
- **Host CAD / Kernel:** Autodesk Fusion `2706.1.17` (Python `3.14.7`, **ASM** B-Rep kernel)
- **Baseline Reference:** CadQuery / **OCCT** kernel at repo commit `c9745f5cafd9302ab87a3d346e838f889916d204` (`docs/cadquery_baseline_for_fusion.json`)
- **Primary Telemetry Artifacts:**
  - [fusion360_cnc_report.json](fusion360_cnc_report.json) (`2026-12-30T03:34:10Z`, `56.42 s` in Fusion / `58.50 s` host)
  - [fusion360_3dp_report.json](fusion360_3dp_report.json) (`2026-12-30T03:40:58Z`, `28.14 s` in Fusion / `28.22 s` host)
  - [qa_cnc_audit.json](qa_cnc_audit.json) (`PASS_WITH_WARNINGS`, post-polish verified)
  - [qa_3dp_audit.json](qa_3dp_audit.json) (`PASS`, 13/14 PASS, 1 optional WARN, 0 mandatory rerenders)
- **Editable Studio Archives:**
  - [misc60_cnc_studio.f3d](../renders/fusion360/cnc/misc60_cnc_studio.f3d) (`2,053,951 B` / `2.05 MB` decimal / `1.96 MiB`)
  - [misc60_3dp_studio.f3d](../renders/fusion360/3dp/misc60_3dp_studio.f3d) (`2,173,096 B` / `2.17 MB` decimal / `2.07 MiB`)

---

## 1. Executive Summary & Manufacturing Go/No-Go Matrix

| Manufacturing Process | Target Variant | Verdict | Key Verified Basis | Mandatory DFM / Production Note |
| :--- | :--- | :---: | :--- | :--- |
| **CNC 6061-T6 Milling** | `export/misc60_assembly.step` (`17` solids) | **GO with DFM note** | `17/17` valid ASM solids; `\|ΔV\| ≤ 0.000998%`; `0` cross-part interference (`0.0000 mm³`); `4/4` native `adsk.cam` setups verified (`-Z` flipped cavities + `7.5003°` USB setup); `1,331.44 g` Al 6061 kit. | Rear USB-C bay & obround slot require indexed `Setup4` (`7.5°` vise or 3+1 axis). Use `Ø2.0 mm` finisher (`R1.0 mm`) for rear outer corners & pill pins; mask `8× M3`, `5× M2.5`, `4× M2` threads before anodizing. |
| **JLC3DP MJF PA12** | `export/3dp_jlc/misc60_3dp_assembly.step` (`34` solids) | **GO** | `34/34` valid ASM solids; `17/17` brass inserts classified; `0` structural interference; watertight Fusion STL (`ΔV ≤ 0.0033%`, matching Euler); bed margin `≥ 73.25 mm` (`380×284×380 mm`). | Recommended prototype process: powder bed is self-supporting (zero supports needed). Specify `13× M3×4×3` + `4× M2×3.2×3.0` inserts per callout PDF; order `1.5 mm` Al plate separately (`60.84 g`). |
| **JLC3DP SLS PA12** | `export/3dp_jlc/misc60_3dp_assembly.step` (`34` solids) | **GO with DFM note** | Identical geometry & watertight STL verification; fits `330×330×420 mm` bed on all 3 parts; self-supporting powder bed. | Tightest build-envelope margin across all processes: **`23.25 mm` on X-axis** (`306.75 mm` case in `330.00 mm` bed). Orient flat on XY plane with clearance from bed edge. |
| **JLC3DP SLA 9000R** | `export/3dp_jlc/misc60_3dp_assembly.step` (`34` solids) | **GO with DFM note** | Watertight Fusion STL verified; generous `600×600×400 mm` bed margin (`≥ 293.25 mm`); est. kit mass `618.20 g` (w/ Al plate & 17× inserts). | Non-self-supporting process: place supports beneath `<45°` overhangs (internal top-case cavity ceiling, tab pockets, `7.5°` tilted underside, rear USB-C bridge, counterbore ledges). Avoid exposing supports on cosmetic `5×45°` bevels. |

> **Document Safety Verification:** Both live Fusion runs snapshotted all pre-existing open documents before STEP import, worked exclusively inside a newly created temporary document, closed only that document in a `finally` block, and confirmed pre-existing state remained intact (`CNC`: `1` pre-existing `Untitled` doc preserved; `3DP`: `0` pre-existing docs, `0` post-run docs).

---

## 2. Cross-Kernel Geometry & Mass Validation (ASM vs OCCT)

Fusion `2706.1.17` (ASM) imported both STEP assemblies directly with `design_type = 1` and `detected_up_axis = Z`. Every solid matched CadQuery (OCCT) well below the `0.05%` QA threshold (`0.5%` script tolerance) and `0.01 mm` bbox threshold:

- **Maximum `|ΔV|` across all parts/groups (both assemblies):** **`0.000998%`** (`udb_c3_mounted`, `-0.0060 mm³` on `604.1137 mm³`).
- **Overall assembly bounding-box delta (both assemblies):** **`0.0000 mm`** (`306.75 × 132.25 × 32.9697 mm`, bounds `[-153.375, -60.125, -25.2697]` to `[153.375, 72.125, 7.7000] mm`).
- **All solids valid:** `17/17` CNC (`isSolid = True, isValid = True`) and `34/34` JLC3DP (`isSolid = True, isValid = True`).

### 2.1 CNC Aluminum Assembly (`17` Solids)

| Part / Group | Solids | Fusion ASM Vol (`mm³` / `cm³`) | OCCT Vol (`mm³`) | `ΔV%` | Surface Area (`mm²`) | BBox Size (`mm`) / `Δ` | CoM `[X, Y, Z]` (`mm`) | Mass Al 6061-T6 (`2.70`) | Other Mass Ref (`g`) |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | :--- |
| `top_case` | 1 | `132,621.0041` (`132.6210`) | `132,621.0041` | `0.000000%` | `43,929.4445` | `306.75 × 132.25 × 10.70` / `0.0000` | `[0.0000, 19.3445, 2.3239]` | `358.0767 g` | — |
| `bottom_case` | 1 | `337,978.3213` (`337.9783`) | `337,978.3585` | `-0.000011%` | `97,675.9554` | `306.75 × 132.25 × 23.2697` / `0.0000` | `[0.0000, 20.4232, -13.0553]` | `912.5415 g` | — |
| `plate` (`1.50 mm`) | 1 | `22,524.8841` (`22.5249`) | `22,524.8841` | `0.000000%` | `36,691.2729` | `285.75 × 110.125 × 1.50` / `0.0000` | `[-1.5582, -4.0989, -0.7500]` | `60.8172 g` | Brass `8.47`: `190.7858 g`<br>Brass `8.49` (Fusion): `191.2363 g` |
| `udb_c3_mounted` | 9 | `604.1077` (`0.6041`) | `604.1137` | `-0.000998%` | — | `18.00 × 16.9932 × 6.6060` / `0.0000`* | — | — | Ref Epoxy (`1.14`) + Steel (`7.85`) |
| `waffling60_envelope` | 5 | `83,649.4468` (`83.6494`) | `83,649.4467` | `0.000000%` | — | `284.70 × 95.76 × 4.8014` / `0.0000` | — | — | Ref Epoxy (`1.14`) + Steel (`7.85`) |
| **CNC Total Assembly** | **17** | **`577,377.7638`** (`577.3778`) | **`577,377.8071`** | **`-0.000008%`** | — | **`306.75 × 132.25 × 32.9697`** / `0.0000` | `[-0.3861, 15.9854, -7.6217]` | **3-part kit: `1,331.4354 g`** (shells: `1,270.6182 g`) | Al shells + Brass plate: `1,461.4039 g` (`8.47`) / `1,461.8545 g` (`8.49`)<br>All 17 bodies native: `1,560.558 g` |

*\*`udb_c3_mounted` min/max bbox delta is `0.0000 mm`; size-Z shows `0.0001 mm` from 4-decimal rounding.*

**CNC Principal Moments of Inertia Highlights (Fusion ASM, `g·mm²`):**
- `top_case` (Al 6061-T6, `2.70`): `[949,267.42, 3,474,407.50, 4,417,251.75]` (`[9.492674, 34.744075, 44.172518] kg·cm²`)
- `bottom_case` (Al 6061-T6, `2.70`): `[1,270,786.30, 6,799,354.48, 8,027,033.31]` (`[12.707863, 67.993545, 80.270333] kg·cm²`)
- `plate` (Brass, `8.49` Fusion studio material): `[167,121.64, 1,319,599.88, 1,486,649.81]` (`[1.671216, 13.195999, 14.866498] kg·cm²`)

### 2.2 JLC3DP Heat-Set Insert Assembly (`34` Solids)

Assigned physical materials resolved directly from **Fusion Additive Material Library** and **Fusion Material Library**: `HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D Printer)` (`0.99285 g/cm³`), `Tough 2000 (with Formlabs SLA 3D Printers)` (`1.17162 g/cm³`, SLA reference), `Brass` (`8.49 g/cm³`), `Aluminum 6061` (`2.70 g/cm³`), `Epoxy Resin` (`1.14 g/cm³`), and `Steel` (`7.85 g/cm³`).

| Part / Group | Solids | Fusion ASM Vol (`mm³` / `cm³`) | OCCT Vol (`mm³`) | `ΔV%` | Area (`mm²`) | CoM `[X, Y, Z]` (`mm`) | HP PA12 (`0.99285`) | JLC MJF PA12 (`1.01`) | SLA 9000R (`1.18`) | Tough 2000 (`1.17162`) | Al `2.70` / Brass `8.49` (`8.47`) |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :--- |
| `top_case_3dp` | 1 | `132,087.5373` (`132.0875`) | `132,087.5373` | `0.000000%` | `44,176.2042` | `[0.0000, 19.3690, 2.3334]` | `131.1431 g` | `133.4084 g` | `155.8633 g` | `154.7564 g` | — |
| `bottom_case_3dp` | 1 | `337,693.5769` (`337.6936`) | `337,693.6142` | `-0.000011%` | `97,825.2078` | `[0.0000, 20.4299, -13.0639]` | `335.2791 g` | `341.0705 g` | `398.4784 g` | `395.6485 g` | — |
| `plate_3dp_m3` | 1 | `22,534.5072` (`22.5345`) | `22,534.5072` | `0.000000%` | `36,720.3847` | `[-1.5575, -4.0396, -0.7500]` | — | `22.7599 g` | `26.5907 g` | `26.4019 g` | Al: **`60.8432 g`**<br>Brass: `191.3180 g` (`190.8673 g`) |
| `CASE M3×4×3` (inserts) | 8 | `174.1696` (`0.1742`) | `174.1699` | `-0.000170%` | — | — | — | — | — | — | Brass `8.49`: `1.4784 g` native (`1.4787 g` exact) |
| `TAB M3×4×3` (inserts) | 5 | `108.8560` (`0.1089`) | `108.8562` | `-0.000170%` | — | — | — | — | — | — | Brass `8.49`: `0.9240 g` native (`0.9242 g` exact) |
| `UDB M2×3.2×3.0` (inserts) | 4 | `72.3824` (`0.0724`) | `72.3823` | `+0.000144%` | — | — | — | — | — | — | Brass `8.49`: `0.6144 g` native (`0.6145 g` exact) |
| *Inserts Subtotal* | *17* | *`355.4080`* | *`355.4084`* | *`-0.000106%`* | — | — | — | — | — | — | *`3.0168 g` native (`3.0174 g` `@8.49` / `3.0103 g` `@8.47`)* |
| `udb_c3_mounted` | 9 | `604.1077` | `604.1137` | `-0.000998%` | — | — | — | — | — | — | Ref PCB / USB |
| `waffling60_envelope` | 5 | `83,649.4468` | `83,649.4467` | `0.000000%` | — | — | — | — | — | — | Ref Keepout |
| **3DP Total Assembly** | **34** | **`576,924.5841`** (`576.9246`) | **`576,924.6274`** | **`-0.000008%`** | — | `[-0.2414, 14.7762, -7.6341]` | Shells: `466.4222 g`<br>Kit*: `530.2822 g` | Shells: `474.4789 g`<br>Kit*: **`538.3395 g`** | Shells: `554.3417 g`<br>Kit*: **`618.2023 g`** | Shells: `550.4049 g`<br>Kit*: `614.2655 g` | All 34 bodies native: `626.9912 g` |

*\*Full Kit = `top_case_3dp` + `bottom_case_3dp` + `17×` brass heat-set inserts (`8.49 g/cm³`) + `1.5 mm` Al 6061-T6 `plate_3dp_m3` (`60.8432 g`). Using a Brass plate instead yields `668.3565 g` (`@8.47`) / `668.8143 g` (`@8.49`) with MJF PA12, or `748.6771 g` (`@8.49`) with SLA 9000R.*

**3DP Principal Moments of Inertia Highlights (Fusion ASM, `g·mm²`):**
- `top_case_3dp` (HP PA12, `0.99285`): `[347,538.05, 1,272,254.70, 1,617,441.37]` (`[3.475381, 12.722547, 16.174414] kg·cm²`)
- `bottom_case_3dp` (HP PA12, `0.99285`): `[466,009.97, 2,495,948.14, 2,946,148.85]` (`[4.660100, 24.959481, 29.461488] kg·cm²`)
- `plate_3dp_m3` (Al 6061-T6, `2.70`): `[53,270.69, 419,783.08, 473,030.95]` (`[0.532707, 4.197831, 4.730309] kg·cm²`)

### 2.3 Baseline Reconciliation Notes
1. **3DP plate mass in `verification_3dp_report.md`:** The earlier markdown report summed the CNC plate mass (`60.82 g`, `22.5249 cm³`) into the full kit totals (`538.31 g` MJF / `618.18 g` SLA). Using the actual 3DP M3 plate (`22.5345 cm³` → `60.8432 g`, `+9.62 mm³` from rear tabs shifted `+0.50 mm` to `Y = +53.000 mm` minus enlarged `Ø3.20` vs `Ø2.70 mm` holes) shifts totals by **`+0.026 g`** (`538.3395 g` MJF / `618.2023 g` SLA).
2. **`brass` density constant:** Baseline notes cite `8.47 g/cm³`, whereas `cad/params_3dp.py` and Fusion's built-in `Brass` library both use **`8.49 g/cm³`** (`+0.236%`, a `0.007 g` difference across all 17 inserts and `~0.45 g` on a brass plate). Both columns are tracked transparently above.
3. **`strips_w` / `trench_w` naming in `docs/verification_3dp_report.md`:** `'strips_w=5.500 mm, trench_w=5.000 mm, width=9.000 mm'` denotes **`w`-axis elevation (height above `w = 0` plane)** — raised strips top at `w = 5.500 mm` (each strip is `6.500 mm` wide in `u`), and the central solder trench floor sits at `w = 5.000 mm` (`9.000 mm` wide in `u`).
4. **OCCT STEP round-trip residual on `bottom_case`:** Individual vs assembly STEP differs by `0.0003 mm³` (`<1e-6%`) on both CNC and 3DP due to normal BSpline precision from the `AddDA(3.0, 45°)` corner bevel.

---

## 3. Dual Native `analyzeInterference` Results

Both assemblies were evaluated with two native Fusion `design.analyzeInterference()` passes: **Run A** (`areCoincidentFacesIncluded = False`, volumetric intersections only) and **Run B** (`areCoincidentFacesIncluded = True`, adds zero-volume flush seating contacts).

| Variant | Run A Total | Cross-Part Structural Overlaps | Intentional Insert Press-In Overlaps | Internal `waffling60_envelope` Keepouts | Run B Total | Run B Coincident Flush Contacts (`0.0000 mm³`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **CNC (`17` bodies)** | `4` (`164.8925 mm³`) | **`0` (`0.0000 mm³`)** | N/A (`0`) | `4` (`164.8925 mm³`) | `10` | **`6`** (`top↔bot`, `top↔plate`, `bot↔udb`, `3×` internal) |
| **JLC3DP (`34` bodies)** | `21` (`263.5427 mm³`) | **`0` (`0.0000 mm³`)** | **`17` (`98.6502 mm³`)** | `4` (`164.8925 mm³`) | `44` | **`23`** (`top↔bot`, `top↔plate`, `5× plate↔tab`, `8× bot↔case`, `bot↔udb`, `4× udb↔insert`, `3×` internal) |

### Volumetric Overlap Breakdown (Run A)
- **4 Internal `waffling60_envelope` Keepout Proxy Overlaps (`164.8925 mm³`, identical on CNC & 3DP — zero overlap with cases, plate, or UDB C3):**
  - `pcb_substrate` × `con301_usb`: `56.6796 mm³`
  - `kailh_sockets` × `con302_jst`: `53.7154 mm³`
  - `kailh_sockets` × `u301_mcu`: `49.0001 mm³`
  - `kailh_sockets` × `con301_usb`: `5.4974 mm³`
- **17 Intentional JLC3DP Knurled Heat-Set Insert Melt/Press-In Overlaps (`98.6502 mm³`):**
  - `13× M3×4×3` (`OD 4.00 mm` inside `Ø3.60 mm` pre-melt bore minus `0.30 mm × 45°` lead-in chamfer): `6.6895 mm³` each → **`86.9635 mm³`** total (`8× CASE` + `5× TAB`, host-case mismatches = `0`).
  - `4× M2×3.2×3.0` (`OD 3.20 mm` inside `Ø3.00 mm` pre-melt bore): `2.9217 mm³` each → **`11.6867 mm³`** total (`UDB_1`–`UDB_4`, host-case mismatches = `0`).
- **Fusion 2706.1.17 API Note on Run B:** Fusion reports `isCoincidentFaces = False` on zero-volume touching pairs even when `areCoincidentFacesIncluded = True`. Both scripts classify zero-volume touching pairs accurately as `coincident_flush_contact` while preserving the raw Fusion flag (`fusion_is_coincident_faces_prop: false` in `fusion360_3dp_report.json`).

---

## 4. CNC 3-Axis DFM & CAM Setup Summary

### 4.1 Four Native `adsk.cam` Milling Setups

All 4 setups created cleanly in the **Manufacture** workspace with `job_stockOffsetMode = 'simple'` (`+2.0 mm` XY per side, `+1.5 mm` top Z, `+1.5 mm` bottom Z):

| Setup Name | WCS Mode / `flipZ` | WCS Z-Axis Vector | Stock Size (`X × Y × Z mm`) | Primary Operations |
| :--- | :---: | :---: | :---: | :--- |
| `Setup1_TopCase_Exterior` | `modelOrientation` / `false` | `[0.00000, 0.00000, +1.00000]` | `310.75 × 136.25 × 13.70` | `+Z` exterior contour, `5.0 × 45°` FLR chamfers, keywell opening |
| `Setup2_TopCase_Cavity` | `axesZX` / **`true`** | `[-0.00000, -0.00000, -1.00000]` | `310.75 × 136.25 × 13.70` | Flipped `-Z` underside cavity, plate tab seats, `8× M3` / `5× M2.5` blind taps, alignment slots |
| `Setup3_BottomCase_Cavity` | `axesZX` / **`true`** | `[-0.00000, -0.00000, -1.00000]` | `310.75 × 136.25 × 26.2697` | Flipped `-Z` stepped bottom cavity, pill pins, M3 thru/CB, `7.5°` exterior rough/finish |
| `Setup4_BottomCase_USB_7p5deg` | `axesZX` / `false` | `[0.00000, +0.99144, -0.13053]` (`7.5003°`, `det = 0.999991`) | `310.75 × 28.5549 × 135.0334` | Indexed `7.5°` rear trapezoidal USB-C bay, `1.5 mm` port wall, obround slot, `4× M2` taps |

*Detected indexed faces on `bottom_case`: `7.5°` bottom planar face (`287.0187 cm²`) and `7.5°` rear USB-C wall (`2.6162 cm²`).*

### 4.2 6061-T6 Billet Economics (`2.70 g/cm³`, `+2.0 mm` XY / `+1.5 mm` Z)

| Part | Finished BBox (`mm`) | Billet Size (`mm`) | Billet Vol (`cm³`) | Billet Mass (`g`) | Finished Mass (`g`) | Chips Removed (`g`) | Material Removal | Buy-to-Fly Ratio |
| :--- | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `top_case` | `306.75 × 132.25 × 10.70` | `310.75 × 136.25 × 13.70` | `580.0537` | `1,566.145` | `358.077` | `1,208.068` | `77.14%` | **`4.374×`** |
| `bottom_case` | `306.75 × 132.25 × 23.2697` | `310.75 × 136.25 × 26.2697` | `1,112.2509` | `3,003.077` | `912.541` | `2,090.536` | `69.61%` | **`3.291×`** |
| `plate` | `285.75 × 110.125 × 1.50` | `289.75 × 114.125 × 4.50` | `148.8047` | `401.773` | `60.817` | `340.956` | `84.86%` | **`6.606×`** |

*(For production, cutting the `1.50 mm` plate from `1.5 mm` sheet via laser/waterjet eliminates the `6.606×` billet waste.)*

### 4.3 CNC DFM Inspection Findings (`6` Grid-Free Native Analyses)
1. **Centerline YZ & WKL Tab XZ Cross-Sections (`sectionAnalyses`):** Confirms `Z = -3.0 mm` parting seam, `5.0 mm` plate-to-PCB stackup, `waffling60_envelope` clearance, rear `udb_c3` bay, recessed brass plate tab under `M2.5` blind tap, and `M3` counterbore shoulder.
2. **Top Cavity Accessibility (`accessibilityAnalyses`, `-Z`):** Solid green across the entire cavity — 100% reachable in vertical 3-axis `Setup2` with zero undercuts.
3. **Bottom Cavity Accessibility (`accessibilityAnalyses`, `+Z`):** Red vertical face inside the rear USB-C pocket cleanly confirms the undercut hidden from vertical `+Z`, mathematically justifying indexed `Setup4_BottomCase_USB_7p5deg` (`7.5003°`).
4. **Minimum Radius (`minimumRadiusAnalyses`, isolated `bottom_case`, `R1.5 mm` / `Ø3.0 mm` ref, `isSharpEdgesShown = False`):** Optimal minimum radius computed as `0.8 mm`. Main cavity corners (`R3.0 mm`) and outer USB bay (`R3.5 / R1.85 mm`) pass a `Ø3.0 mm` endmill; rear outer corners (`R1.0 mm`), pill pins (`R1.0 mm`), and tight pocket/M2 corners require `Ø2.0 mm` finisher (`R1.0 mm`) or drill/tap ops.
5. **Surface Continuity (`zebraAnalyses`, `top_case`, `repeats = 14`, high quality):** Clean tangent stripe transitions across `5.0 × 45°` FLR bevels, `R10.0 mm` front corner cones, and right WKL blocker.

---

## 5. JLC3DP Additive & Heat-Set Insert DFM Summary

### 5.1 Native Draft / Overhang Analysis (`draftAnalyses`, `+Z` Build Direction)
Fusion `2706` `DraftAnalysisInput` clamps `draftAnglePositive/Negative` to **`±15°`** (with `isToleranceShown = False`, rendering **blue `< -15°` downward overhang**, **red `±15°` vertical walls/steps**, **green `> +15°` upward self-supporting faces**, and zero yellow zone — pixel-verified in `qa_3dp_audit.json`):
- `top_case_3dp`: `9.521%` blue, `3.917%` red, `0.0%` green, `0.0%` yellow — MJF/SLS PA12 powder bed prints **support-free**; **SLA 9000R** requires supports on horizontal internal cavity ceilings and tab pocket overhangs (`45°` exterior bevels are self-supporting).
- `bottom_case_3dp`: `0.0%` blue, `2.054%` red, `20.756%` green, `0.0%` yellow — MJF/SLS PA12 prints **support-free**; **SLA 9000R** requires supports beneath the `7.5°` tilted underside, rear USB-C cutout bridge, and counterbore ledges.

### 5.2 Heat-Set Insert Bore & Relief Evidence (`sectionAnalyses`)
- **Top Case (`13× M3×4×3`):** `Ø3.60 × 5.00 mm` blind bores (`0.30 mm × 45°` lead-in chamfer). Section at `X = 0.000 mm` (`TAB_RC` at `Y = +53.000 mm`) verifies the brass insert seating, `2.00 mm` molten-plastic reservoir, `3.075 mm` radial wall to keywell (`+48.125 mm`), and `2.70 mm` roof wall to `Z = +7.70 mm`. Minimum radial wall across all 13 holes is **`3.05 mm`** (`CASE_FM1/FM2` shifted `-0.35 mm` to `Y = -53.475 mm`).
- **Bottom Case UDB C3 (`4× M2×3.2×3.0`):** XZ section at `Y = +46.80 mm` (`UDB_3/UDB_4` at `X = ±7.0 mm`) verifies the `7.5°` raised solid PA12 mounting strips (`w = 5.50 mm`, `6.50 mm` wide in `u`), `Ø3.00 × 3.80 mm` blind bores (`1.70 mm` remaining floor to `w = 0`), central `9.00 mm`-wide solder relief trench (`w = 5.00 mm`, `0.50 mm` step), and `10.40 × 4.65 mm` rear USB-C obround cutout (`+0.20 mm`/side clearance over CNC).
- **Bottom Case BHCS Relief (`5× Ø7.50 × 0.80 mm`):** YZ section at `X = +104.775 mm` (`TAB_FR`, `Y = -51.625 mm`) confirms `Z = -3.00` to `-3.80 mm` pocket clears the `ISO 7380` M3 BHCS head (`Ø5.70 × 1.65 mm`, bottom at `Z = -3.15 mm`) by **`0.65 mm`**.

### 5.3 JLC3DP Build-Envelope Margin Matrix

| Process | Machine Bed (`X × Y × Z mm`) | `top_case_3dp` Margin (`mm`) | `bottom_case_3dp` Margin (`mm`) | `plate_3dp_m3` Margin (`mm`) | Fit |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **MJF PA12** | `380.0 × 284.0 × 380.0` | `73.25 × 151.75 × 369.30` | `73.25 × 151.75 × 356.73` | `94.25 × 173.38 × 378.50` | **PASS** |
| **SLS PA12** | `330.0 × 330.0 × 420.0` | **`23.25`** `× 197.75 × 409.30` | **`23.25`** `× 197.75 × 396.73` | `44.25 × 219.38 × 418.50` | **PASS** *(tightest: `23.25 mm` X)* |
| **SLA 9000R** | `600.0 × 600.0 × 400.0` | `293.25 × 467.75 × 389.30` | `293.25 × 467.75 × 376.73` | `314.25 × 489.38 × 398.50` | **PASS** |

### 5.4 Native Fusion High-Refinement STL Watertight Cross-Check (`trimesh 5.2.6`)
Temporary binary STLs exported by Fusion (`MeshRefinementHigh`, internal cm units normalized `×10` linear / `×1000` volume) were verified against CadQuery reference STLs and deleted immediately afterward (`0` leftover temp STLs in repo):

| Part | Fusion Faces / Bytes | Fusion Vol (`mm³`, norm.) | CadQuery Vol (`mm³`) | `ΔV%` (tol `0.05%`) | Watertight / Winding | Euler (Fusion vs CQ) | Max `Δ` BBox | Verdict |
| :--- | :---: | ---: | ---: | ---: | :---: | :---: | ---: | :---: |
| `top_case_3dp` | `5,628` / `281,484 B` | `132,089.3` | `132,087.1757` | **`+0.001608%`** | `True` / `True` | `0 == 0` | `0.0000 mm` | **PASS** |
| `bottom_case_3dp` | `6,972` / `348,684 B` | `337,705.2` | `337,694.0135` | **`+0.003313%`** | `True` / `True` | `-16 == -16` | `0.0003 mm` | **PASS** |

> **Additive CAM Probe Limitation:** Automated `adsk.cam` `AdditiveOperation` setup creation returned `3 : Setup creation failed` because Fusion requires an interactive printer/machine preset or print setting selection in the UI. This is documented as an informational limitation; build envelopes, overhangs, wall sections, and STL watertightness are all verified independently above.

---

## 6. Fusion Studio Raytraced & DFM Render Gallery

All **28 PNGs** (`14` CNC + `14` JLC3DP) are grid-free, with `1600×1000` shaded/DFM captures and `1681×800` local raytraced renders (actual PNG IHDR dimensions). Editable archives: [misc60_cnc_studio.f3d](../renders/fusion360/cnc/misc60_cnc_studio.f3d) (`2.05 MB`) · [misc60_3dp_studio.f3d](../renders/fusion360/3dp/misc60_3dp_studio.f3d) (`2.17 MB`).

### 6.1 CNC 6061-T6 Studio & Raytraced Renders (`renders/fusion360/cnc/`)

| Hero Isometric (Raytraced, `1681×800`) | Bottom Isometric `7.5°` (Raytraced, `1681×800`) |
| :---: | :---: |
| ![CNC Hero Raytraced](../renders/fusion360/cnc/01_hero_iso_raytraced.png) | ![CNC Bottom Raytraced](../renders/fusion360/cnc/02_bottom_iso_raytraced.png) |
| Rear Trapezoidal USB-C Bay (Raytraced, `1681×800`) | Hero Isometric (Shaded, `1600×1000`) |
| ![CNC Rear USB Raytraced](../renders/fusion360/cnc/04_rear_usb_bay_raytraced.png) | ![CNC Hero Shaded](../renders/fusion360/cnc/01_hero_iso.png) |
| Side Profile (`1600×1000`) | Top Plan (`1600×1000`) |
| ![CNC Side Profile](../renders/fusion360/cnc/03_side_profile.png) | ![CNC Top Plan](../renders/fusion360/cnc/05_top_plan.png) |

### 6.2 CNC DFM Analyses (`renders/fusion360/cnc/dfm/`)

| Centerline YZ Section | WKL Tab XZ Section (`Y = -51.625 mm`) |
| :---: | :---: |
| ![CNC YZ Section](../renders/fusion360/cnc/dfm/01_section_centerline_yz.png) | ![CNC XZ Tab Section](../renders/fusion360/cnc/dfm/02_section_wkl_tab_xz.png) |
| Top Cavity Accessibility (`-Z`) | Bottom Cavity Accessibility (`+Z`, Red USB Undercut) |
| ![CNC Top Accessibility](../renders/fusion360/cnc/dfm/03_accessibility_top_cavity.png) | ![CNC Bottom Accessibility](../renders/fusion360/cnc/dfm/04_accessibility_bottom_cavity.png) |
| Minimum Radius (`bottom_case`, `R1.5 mm` Ref) | Zebra Continuity (`5×45°` Bevels & `R10` Corner) |
| ![CNC Min Radius](../renders/fusion360/cnc/dfm/05_min_radius_cases.png) | ![CNC Zebra Bevel](../renders/fusion360/cnc/dfm/06_zebra_top_bevel.png) |

### 6.3 JLC3DP PA12 + 17× Brass Inserts Renders (`renders/fusion360/3dp/`)

| Hero Isometric — Photobooth (Raytraced, `1681×800`) | Bottom Isometric — Soft Light (Raytraced, `1681×800`) |
| :---: | :---: |
| ![3DP Hero Raytraced](../renders/fusion360/3dp/01_hero_iso_raytraced.png) | ![3DP Bottom Raytraced](../renders/fusion360/3dp/02_bottom_iso_raytraced.png) |
| Rear USB-C Bay — Soft Light (Raytraced, `1681×800`) | Knurled Brass Heat-Set Inserts Closeup (`1600×1000`) |
| ![3DP Rear USB Raytraced](../renders/fusion360/3dp/04_rear_usb_bay_raytraced.png) | ![3DP Inserts Closeup](../renders/fusion360/3dp/06_inserts_closeup.png) |
| Hero Isometric (Shaded, `1600×1000`) | Top Plan (Shaded, `1600×1000`) |
| ![3DP Hero Shaded](../renders/fusion360/3dp/01_hero_iso.png) | ![3DP Top Plan](../renders/fusion360/3dp/05_top_plan.png) |

### 6.4 JLC3DP DFM Analyses (`renders/fusion360/3dp/dfm/`)

| Draft/Overhang Top (`±15°`: Blue/Red) | Draft/Overhang Bottom (`±15°`: Green/Red) |
| :---: | :---: |
| ![3DP Draft Top](../renders/fusion360/3dp/dfm/01_draft_overhang_top_z.png) | ![3DP Draft Bottom](../renders/fusion360/3dp/dfm/02_draft_overhang_bottom_z.png) |
| Section: `TAB_RC M3×4×3` Insert (`X = 0`) | Section: `UDB_3/4 M2×3.2×3.0` Strips (`Y = +46.8`) |
| ![3DP Top M3 Section](../renders/fusion360/3dp/dfm/03_section_top_m3_inserts.png) | ![3DP Bottom UDB Section](../renders/fusion360/3dp/dfm/04_section_bottom_udb_m2_inserts.png) |
| Section: `TAB_FR` M3 BHCS Relief (`X = +104.775`) | *(Full shaded archive also includes [02_bottom_iso.png](../renders/fusion360/3dp/02_bottom_iso.png), [03_side_profile.png](../renders/fusion360/3dp/03_side_profile.png), [04_rear_usb_bay.png](../renders/fusion360/3dp/04_rear_usb_bay.png))* |
| ![3DP BHCS Relief Section](../renders/fusion360/3dp/dfm/05_section_bottom_m3_bhcs_relief.png) | — |

### 6.5 Visual & Metadata QA Summary
- **CNC ([qa_cnc_audit.json](qa_cnc_audit.json) — `PASS_WITH_WARNINGS`, post-polish verified):** All engineering, B-Rep, cross-kernel, kit-mass, interference, CAM WCS orientation (`Setup2/3` `flipZ = true`), billet-economics, document-safety, `.f3d` (`2,053,951 B`), and PNG IHDR dimension checks PASS. Near-white clipping on `01_hero_iso_raytraced.png` dropped from `14.95%` to **`0.230%`** (`RGB ≥ 253`). Non-blocking residual visual notes:
  1. `01_hero_iso_raytraced.png`: an intruding white-beveled softbox panel appears in the bottom-right corner (`100.0%` of all `RGB ≥ 250` pixels), and a diagonal studio horizon band crosses behind the keyboard.
  2. `dfm/03_accessibility_top_cavity.png`, `dfm/04_accessibility_bottom_cavity.png`, and `dfm/05_min_radius_cases.png`: a faint stray white-outlined black horizontal viewport bar persists across the frame (unrelated to B-Rep geometry; grid/axes and sharp-edge wireframe are completely removed).
  3. `04_rear_usb_bay_raytraced.png`: flushed on disk `~77.7 s` after JSON report write (`279,182 B`, `mean_luma 100.13` vs reported `273,860 B`, `98.03`), still a valid crisp `1681×800` render with `0.000%` white clipping.
- **JLC3DP ([qa_3dp_audit.json](qa_3dp_audit.json) — `PASS`, post-polish verified):** **13/14 PNGs PASS**, **1 optional WARN** (shaded `02_bottom_iso.png` underside slab dim at `RGB [8,8,9]`, `0.000%` pure black; companion `02_bottom_iso_raytraced.png` renders cleanly at `RGB [20,22,24]`, `0.050%` `lum < 10`), **0 mandatory rerenders**. All `14/14` PNG IHDR dimensions and byte sizes match `fusion360_3dp_report.json` exactly, draft legend matches rendered pixels, and brass inserts contrast unmistakably against matte graphite PA12.

---

## 7. Live Fusion MCP Automation & Verified Fusion `2706.1.17` Guardrails

| Component | Path / Endpoint | Role |
| :--- | :--- | :--- |
| **Live MCP Endpoint** | `http://127.0.0.1:27182/mcp` | Streamable HTTP MCP endpoint hosted by Fusion 360 add-in (configured in `~/.gemini/config/mcp_config.json`). |
| **Stdlib MCP Client** | [scripts/fusion_mcp_client.py](../scripts/fusion_mcp_client.py) | Zero-dependency Python client supporting `--ping`, `--run-script`, `--api-doc`, and `--query`, with cross-process Windows exclusive file lock (`.fusion_mcp.lock`, gitignored). |
| **CNC Test Suite** | [scripts/fusion_test_cnc.py](../scripts/fusion_test_cnc.py) | Atomic end-to-end CNC audit, dual `analyzeInterference`, 6 DFM captures, 4 `adsk.cam` setups, billet economics, `.f3d` export, 5 shaded + 3 raytraced renders. |
| **JLC3DP Test Suite** | [scripts/fusion_test_3dp.py](../scripts/fusion_test_3dp.py) | Atomic end-to-end 3DP audit (`34` solids, `17×` brass inserts), dual `analyzeInterference`, 5 DFM captures, JLC bed checks, Fusion STL `trimesh` check, `.f3d` export, 6 shaded + 3 raytraced renders. |

### Verified Fusion `2706.1.17` Automation Guardrails
1. **Top-level `import adsk.*` in Python `3.14.7`:** Always place `import adsk.core`, `import adsk.fusion`, and `import adsk.cam` at module top level in MCP-executed scripts; function-local imports combined with branching can trigger `UnboundLocalError` under Python `3.14.7` scoping.
2. **Avoid suspected crash triggers:** Do **not** mutate `sceneSettings.groundOffset`, `sceneSettings.groundPosition`, `rendering.aspectRatio`, or `rendering.resolution` via API — suspected crash triggers in Fusion `2706.1.17`. Use `rendering.imageWidth` / `imageHeight` and standard scene settings (`environment`, `brightness`, `isGroundDisplayed`, `isGroundFlattened`, `isGroundReflections`, `cameraFocalLength`).
3. **Keep `≥ 1` Design tab open:** Closing documents down to `0` open tabs (leaving Fusion on the Home tab) can hang the MCP endpoint in `2706.1.17`. Always keep a scratch/blank Design tab open before invoking MCP scripts.
4. **Record actual PNG IHDR dimensions:** Local raytracing snaps to viewport canvas aspect ratio (`1681×800` actual on disk vs requested `1280×800`). Always read PNG IHDR headers directly after render completion and wait for file flush before hashing.
5. **Grid & selection hygiene before captures:** Toggle `ViewLayoutGridOnCommand` (restoring initial state in `finally`) to hide the layout grid, and call `ui.activeSelections.clear()` before every `viewport.saveAsImageFile()`.

### PowerShell Reproduction Commands

```powershell
# 1. Verify live Fusion MCP server & open documents
python scripts/fusion_mcp_client.py --ping --timeout 10

# 2. Run CNC 6061-T6 verification, 4 CAM setups, DFM & raytraced studio renders
python scripts/fusion_test_cnc.py

# 3. Run JLC3DP PA12 + 17x heat-set insert verification, STL check, DFM & raytraced renders
python scripts/fusion_test_3dp.py
```
