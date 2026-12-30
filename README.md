# Miscellaneous60

> **中文简介**：**Miscellaneous60** 是一个将 70% NMB 开源键盘 **Space Invaders FRL** 的标志性工业外观（`10 / 10 / 12 / 24 mm` 大额头边框、`5.0 × 45°` 顶部斜切、`R10` 前圆角、`7.5°` 输入倾角、`135°` 阶梯侧翼与梯形 USB-C 凹槽）完整移植到 **60% MX WKL** 规格的 CNC 铝合金机械键盘开源项目。兼容 **Waffling60**（热插拔 / 子板焊接）与 **ai03 Unified Daughterboard C3**，采用 **Dalco 959 Mini** 同款 5 耳顶置安装（Top-Mount）`1.50 mm` 定位板。所有参数均由 `cad/params.py` 单一数据源驱动，并通过 **42/42 项自动化 B-Rep / 干涉 / 同心度 / DFM 验证**。

**Miscellaneous60** is a parametric CNC-machined **60% MX WKL** mechanical keyboard that preserves the unmistakable industrial silhouette of the 70% NMB **Space Invaders FRL** while integrating modern MX 60% internals (**Waffling60** PCB, **ai03 Unified Daughterboard C3**, and a `1.50 mm` **Dalco 959 Mini**-derived 5-tab top-mount plate).

- **Outer Envelope:** `306.75 × 132.25 mm` (`7.5°` typing angle, `18.50 mm` front height at crease, `32.97 mm` ridge height)
- **Layout:** ANSI + **Tsangan 7U WKL** (`1.5 – [1u blocker] – 1.5 – 7u – 1.5 – [1u blocker] – 1.5`), dual Backspace (`2u` / `1u+1u`), dual Caps Lock (stepped / centered `1.75u`), dual Right Shift (`2.75u` / `1.75u+1u`)
- **Verification:** **42 / 42 PASS** (`0.000000 mm³` interference across all solids, `0.00000 mm` fastener concentricity & UDB alignment error)
- **Est. CNC Weight (Al 6061-T6, `2.70 g/cm³`):** **`1,331.44 g`** (Top `358.08 g` + Bottom `912.54 g` + Plate `60.82 g`)

---

## Visual Renders

| Hero Isometric | Bottom Isometric (`7.5°` Wedge & Wings) |
| :---: | :---: |
| ![Hero Isometric](renders/01_hero_iso.png) | ![Bottom Isometric](renders/02_bottom_iso.png) |

| Side Profile (`7.5°` / `52.5°` / `37.5°`) | Rear Trapezoidal USB-C Bay |
| :---: | :---: |
| ![Side Profile](renders/03_side_profile.png) | ![Rear USB-C Bay](renders/04_rear_usb_bay.png) |

| Exploded Assembly | Cross-Sections & Clearances |
| :---: | :---: |
| ![Exploded Assembly](renders/05_exploded.png) | ![Cross-Sections](renders/06_cross_sections.png) |

---

## Design Comparison

| Feature | Space Invaders FRL (70% NMB) | Dalco 959 Mini (60% MX) | **Miscellaneous60 (60% MX WKL)** |
| :--- | :--- | :--- | :--- |
| **Width × Depth (mm)** | `368.66 × 132.25` | `299.40 × 115.25` | **`306.75 × 132.25`** |
| **Bezels L / R / F / R (mm)** | `10 / 10 / 12 / 24` | `6.8 / 6.8 / 9.5 / 9.5` | **`10 / 10 / 12 / 24`** (preserved) |
| **Outer Corner Radii** | Front `R10`, Rear `R1` | Rounded | **Front `R10`, Rear `R1`** (preserved) |
| **Top Exterior Chamfers** | `5.0 × 45°` (F/L/R), `0.4 × 45°` (Rear) | Small chamfer | **`5.0 × 45°` (F/L/R), `0.4 × 45°` (Rear)** (preserved) |
| **Typing Angle** | `7.5°` | `7.0°` | **`7.5°`** (preserved) |
| **Bottom Under-Bevels** | `52.5°` F / `37.5°` R (`45°` to bottom) | Stepped | **`52.5°` F / `37.5°` R (`45°` to bottom)** (preserved) |
| **Side Wings** | `3 mm × 45°` + `17 mm` shelf + `45°` inner | None | **`3 mm × 45°` + `17 mm` shelf + `45°` inner** (preserved) |
| **Seam V-Groove** | `0.4 + 0.4 × 45°` | Flush | **`0.4 + 0.4 × 45°`** (preserved) |
| **Bezel Lip Above Plate** | `7.0 mm` | `7.8 mm` | **`7.7 mm`** |
| **Plate** | `1.0 mm` NMB | `1.5 mm` MX (5-tab) | **`1.50 mm` MX (5-tab, Dalco positions)** |
| **Plate Mounting Screws** | `9× M2.5×0.45` | `5× M3×0.5` | **`5× M2.5×0.45` BHCS** |
| **Case Fasteners** | `8× M3×0.5` | `8× M2.5×0.45` | **`8× M3×0.5` SHCS** (4 front + 4 rear) |
| **Case Alignment** | `6×` pill pins (`8.0×2.0×1.0 mm`) | Pins | **`6×` pill pins (`8.0×2.0×1.0 mm`)** (preserved) |
| **Daughterboard** | Squatterboard v1.5 | ai03 UDB C3 | **ai03 UDB C3** (parallel to `7.5°` desk plane) |
| **Rubber Feet** | `4× Ø8.5 × 0.6 mm` | — | **`4× Ø8.5 × 0.6 mm`** (`8.0 mm` from creases) |

---

## Verified Stats & Mass Estimates

All checks come from [docs/verification_report.md](docs/verification_report.md) (`42 / 42 PASS`, raw data in [docs/verification_results.json](docs/verification_results.json)).

| Part | Volume (`mm³`) | Est. Mass (`g`, Al 6061-T6) | Solids / B-Rep |
| :--- | ---: | ---: | :---: |
| Top Case (WKL) | `132,621.00` | `358.08` | 1 / Valid |
| Bottom Case | `337,978.36` | `912.54` | 1 / Valid |
| Plate (`1.50 mm` MX WKL) | `22,524.88` | `60.82` | 1 / Valid |
| **Total CNC Aluminum** | **`493,124.24`** | **`1,331.44`** | **3 / Valid** |

### Key Verified Clearances & DFM Margins
- **Boolean Interference:** `0.000000 mm³` across every pair (`top`, `bottom`, `plate`, `udb_c3`, `waffling60_envelope`, `CON301`, `CON302`, `kailh_sockets`, `U301`).
- **Concentricity & Alignment:** `0.00000 mm` error on `8× M3`, `5× M2.5`, `4× M2`, `6×` pill pins/slots (`0.150 mm` radial / `0.200 mm` vertical clearance), and UDB C3 USB-C shell.
- **MX Stackup:** `5.0000 mm` exact plate-top (`Z = 0.000`) to PCB-top (`Z = -5.000`); `7.700 mm` bezel lip (`Z_top = +7.700`).
- **Under-PCB Clearances:** `2.600 mm` Kailh socket → main floor (`Z = -11.000`), `1.454 mm` `CON302`/`CON304` JST-SH → floor, `0.840 mm` `CON301` onboard USB-C → rear cavity wall (`Y = +49.500`).
- **USB-C Bay:** `10.00 × 4.25 mm` (`R1.85`) obround cutout on a `1.50 mm` solid wall (`0.530 mm` lateral / `0.520 mm` vertical clearance per side around `8.94 × 3.21 mm` shell) inside an `18.85 × 12.76 mm` trapezoidal plug pocket.
- **Minimum Wall Thicknesses:** `≥ 2.35 mm` at front cavity floor steps, `3.00 mm` M3 counterbore shoulder, `2.70 mm` above M2.5 blind holes, `2.00 mm` below M2 blind holes, `4.104 mm` beneath rubber feet pockets.

---

## Bill of Materials (BOM)

| Qty | Item | Specification / Notes |
| :---: | :--- | :--- |
| 1 | **Top Case (WKL)** | CNC 6061-T6 or 6063-T5 aluminum, bead-blasted & anodized; mask `8× M3` & `5× M2.5` threads |
| 1 | **Bottom Case** | CNC 6061-T6 or 6063-T5 aluminum, bead-blasted & anodized; mask `4× M2` threads (`7.5°` fixture op) |
| 1 | **MX WKL Plate (`1.50 mm`)** | Aluminum (5052/6061), FR4, Brass, Polycarbonate, or Carbon Fiber (`export/misc60_plate_mx_wkl.dxf` / `.step`) |
| 1 | **PCB** | **Waffling60** (`waffling60-MXHS-ANSI` hot-swap or `waffling60-DB` solder daughterboard) |
| 1 | **Daughterboard** | **ai03 Unified Daughterboard C3** (USB-C, JST-SH 4-pin) |
| 1 | **4-pin JST-SH Cable** | `1.0 mm` pitch, **recommended length `≥ 120 mm`** (`120–150 mm`) for clean slack routing from PCB `CON302`/`CON304` (`+X` opening) to centered UDB C3 (`-Y` opening) |
| 8 | **Case Screws** | **M3 × 8 mm** DIN 912 Socket Head Cap Screw (SHCS) — uniform across all 8 bosses (`5.0 mm` thread engagement; use long-arm `2.5 mm` hex key for `RM1`/`RM2`) |
| 5 | **Plate Screws** | **M2.5 × 5 mm** ISO 7380 Button Head Cap Screw (BHCS) — clears `Z_SEAM` by `0.180 mm` |
| 4 | **Daughterboard Screws** | **M2 × 4 mm** DIN 912 SHCS (mounts UDB C3 to `0.5 mm` raised pads on `7.5°` plane) |
| 4 | **Rubber Feet** | **`Ø8.5 mm`** adhesive cylindrical bumpons (recessed into `Ø8.5 × 0.6 mm` pockets) |
| 1 set | **Stabilizers** | Cherry PCB-mount (`4× 2u` for BS/LShift/Enter/RShift + `1× 7u` Spacebar) |

> **Note:** Keycaps, MX switches, and a USB-C data cable are not listed above. General CNC tolerances: `±0.13 mm` linear, `±0.5°` angular (ISO 2768-mK).

---

## Export & Drawing Files

### CAD / CAM Exports (`export/`)
| File | Format | Purpose |
| :--- | :---: | :--- |
| [misc60_top_wkl.step](export/misc60_top_wkl.step) | STEP | CNC machining — Top Case (WKL) |
| [misc60_top_wkl.stl](export/misc60_top_wkl.stl) | STL | 3D print test fit / visualization |
| [misc60_bottom.step](export/misc60_bottom.step) | STEP | CNC machining — Bottom Case |
| [misc60_bottom.stl](export/misc60_bottom.stl) | STL | 3D print test fit / visualization |
| [misc60_plate_mx_wkl.step](export/misc60_plate_mx_wkl.step) | STEP | 3D plate model (`1.50 mm` thick) |
| [misc60_plate_mx_wkl.dxf](export/misc60_plate_mx_wkl.dxf) | DXF (R2010) | Laser / waterjet / 2.5D CNC plate cutting (`mm`, layer `CUT`, 71 closed `LWPOLYLINE`s) |
| [misc60_plate_mx_wkl.stl](export/misc60_plate_mx_wkl.stl) | STL | 3D print plate fit check |
| [misc60_assembly.step](export/misc60_assembly.step) | STEP | Complete verified assembly (case + plate + UDB C3 + PCB envelope) |
| [udb_c3_mounted.step](export/udb_c3_mounted.step) | STEP | Reference ai03 UDB C3 transformed to mounted `7.5°` pose |
| [waffling60_envelope.step](export/waffling60_envelope.step) | STEP | Reference Waffling60 keepout envelope (`PCB`, `CON301`, `CON302`, Kailh sockets, `U301`) |

### 2D CNC Engineering Drawings (`docs/drawings/`, A3 Landscape PDF)
| Drawing | Drawing No. | Highlights |
| :--- | :---: | :--- |
| [misc60_top_wkl.pdf](docs/drawings/misc60_top_wkl.pdf) | `MISC60-TOP-01` (Rev A) | Top/Bottom/Front/Right views (`1:2` / `1:1.25`), Section A–A through WKL blocker & `M2.5`, Detail B front `M3` rim (`2.5:1`), full hole & slot coordinate table |
| [misc60_bottom.pdf](docs/drawings/misc60_bottom.pdf) | `MISC60-BOT-01` (Rev A) | Cavity/Exterior/Rear/Right views, centerline Section A–A (`7.5°` wedge & floor steps), Detail B USB-C bay normal to `7.5°` (`2:1`), full `M3` / `M2` / feet / pin coordinate table |
| [misc60_plate_mx_wkl.pdf](docs/drawings/misc60_plate_mx_wkl.pdf) | `MISC60-PLT-01` (Rev A) | **True `1:1` plan view** (print A3 at 100% for physical fit check), Detail A MX + `2u` stab cutout (`2.2:1`), Detail B tab (`2.8:1`), mounting hole table & layout notes |

### Documentation
- [docs/design_spec.md](docs/design_spec.md) — Coordinate system, Z-stackup, and design specification
- [docs/verification_report.md](docs/verification_report.md) — Detailed 42/42 automated verification report & DFM notes

---

## Reproduction Commands

Requires [`uv`](https://docs.astral.sh/uv/) (automatically provisions Python 3.12 and dependencies):

```powershell
# 1. Validate master parameters
uv run --python 3.12 python cad/params.py

# 2. Regenerate parametric CNC solids & plate exports (STEP / STL / DXF)
uv run --python 3.12 --with cadquery --with ezdxf python cad/top_case.py
uv run --python 3.12 --with cadquery --with ezdxf python cad/bottom_case.py
uv run --python 3.12 --with cadquery --with ezdxf python cad/plate.py
uv run --python 3.12 --with cadquery --with ezdxf python cad/assembly.py

# 3. Run full 42-check automated verification suite
uv run --python 3.12 --with cadquery --with numpy python scripts/verify_assembly.py

# 4. Generate 2D A3 CNC engineering drawing PDFs
uv run --python 3.12 --with cadquery --with matplotlib --with numpy --with ezdxf python scripts/generate_drawings.py

# 5. Re-render visual inspection views & cross-sections
uv run --python 3.12 --with cadquery --with matplotlib --with numpy --with trimesh --with pyrender python scripts/render_views.py
uv run --python 3.12 --with cadquery --with matplotlib --with numpy python scripts/render_cross_sections.py
```

---

## JLC 3D Printing Prototype Variant (Heat-Set Inserts / 热熔螺母代装)

A dedicated parallel 3D-printable variant is provided under `export/3dp_jlc/` without altering any CNC files:

- **Unified Top Case Inserts (`13× JLC M3×4×3`)**: Single factory-installed SKU (`Ø3.60 × 5.00 mm` blind holes; `8×` case mounts + `5×` plate tabs). All radial walls verified `≥ 3.05 mm` (`FM1/FM2` shifted to `Y = -53.475`, rear tabs shifted to `Y = +53.000`), top wall `≥ 2.70 mm`.
- **Bottom Case UDB C3 Inserts (`4× M2×3.2×3.0`)**: `Ø3.00 × 3.80 mm` blind holes on solid raised mounting strips (`w = 5.50`) with a central solder relief trench (`w = 5.00`, zero fragile `Ø4.0` bosses), leaving `1.70 mm` solid floor.
- **M3 Button-Head Relief**: `5× Ø7.50 × 0.80 mm` circular relief pockets on the Bottom rim clearing `ISO 7380` M3 plate-screw heads by `0.65 mm`.
- **MJF/SLS PA12 Tolerances**: Alignment slots widened to `8.60 × 2.60 × 1.40 mm`, M3 thru/CB widened to `Ø3.50 / Ø6.40 mm`, rear USB-C cutout widened to `10.40 × 4.65 mm` (`R2.05`).
- **Verification**: **42 / 42 PASS** ([verification_3dp_report.md](docs/verification_3dp_report.md)) — all `.stl`/`.3mf` meshes verified watertight (`ΔV ≤ 0.0003%`), `0.000000 mm³` interference including virtual M3 BHCS heads.
- **Estimated Weight (shells + 17 brass inserts + 1.5 mm Al plate)**: MJF PA12 **`538.31 g`** | SLA 9000R **`618.18 g`** | CNC Al 6061 **`1,331.44 g`**.
- **Order Guide & Attachment**: [docs/jlc_3dp_guide.md](docs/jlc_3dp_guide.md) | [docs/drawings/misc60_jlc_3dp_insert_callout.pdf](docs/drawings/misc60_jlc_3dp_insert_callout.pdf)

| JLC3DP Heat-Set Insert Callout Map (17 Inserts) | MJF PA12 + Knurled Brass Inserts Exploded Render |
| :---: | :---: |
| ![JLC3DP Insert Callout Map](renders/07_jlc_3dp_inserts_map.png) | ![MJF PA12 Exploded Render](renders/08_jlc_3dp_pa12_iso.png) |

---

## Live Autodesk Fusion 360 Verification & Raytraced Studio Renders

Both the CNC 6061-T6 (`17` solids) and JLC3DP heat-set insert (`34` solids, `17×` brass inserts) assemblies were verified live inside **Autodesk Fusion `2706.1.17`** (ASM kernel, Python `3.14.7`) via local MCP (`http://127.0.0.1:27182/mcp`):

- **Cross-Kernel Agreement (ASM vs OCCT):** **`17/17`** & **`34/34`** valid solids, max **`|ΔV| ≤ 0.000998%`**, bbox delta **`0.0000 mm`**.
- **Native Interference (`analyzeInterference`):** **`0.0000 mm³`** cross-part structural overlap on both variants (`17×` intentional press-in insert overlaps on 3DP; `6` CNC / `23` 3DP zero-volume flush contacts verified).
- **CAM & Additive Readiness:** **`4`** native `adsk.cam` CNC Milling setups (`+Z`, flipped `-Z` cavities, indexed `7.5003°` USB-C bay); watertight high-refinement Fusion STLs (`ΔV ≤ 0.0033%`, matching Euler numbers); all 3 JLC3DP build envelopes pass (`≥ 23.25 mm` margin).
- **Full Report:** [docs/fusion360_professional_test_report.md](docs/fusion360_professional_test_report.md)
- **Editable `.f3d` Archives:** [misc60_cnc_studio.f3d](renders/fusion360/cnc/misc60_cnc_studio.f3d) (`2.05 MB`) | [misc60_3dp_studio.f3d](renders/fusion360/3dp/misc60_3dp_studio.f3d) (`2.17 MB`)
- **Automation & Scripts:** [scripts/fusion360_studio_pipeline.py](scripts/fusion360_studio_pipeline.py) (in-app `Shift+S`) · [scripts/fusion_mcp_client.py](scripts/fusion_mcp_client.py) · [scripts/fusion_test_cnc.py](scripts/fusion_test_cnc.py) · [scripts/fusion_test_3dp.py](scripts/fusion_test_3dp.py) · [docs/fusion360_workflow.md](docs/fusion360_workflow.md)

| CNC 6061-T6 Hero (Raytraced, `1681×800`) | CNC Rear USB-C Bay (Raytraced, `1681×800`) |
| :---: | :---: |
| ![CNC Hero Raytraced](renders/fusion360/cnc/01_hero_iso_raytraced.png) | ![CNC Rear USB-C Bay Raytraced](renders/fusion360/cnc/04_rear_usb_bay_raytraced.png) |

| JLC3DP PA12 Hero (Raytraced, `1681×800`) | JLC3DP Brass Heat-Set Inserts Closeup |
| :---: | :---: |
| ![JLC3DP Hero Raytraced](renders/fusion360/3dp/01_hero_iso_raytraced.png) | ![JLC3DP Brass Heat-Set Inserts Closeup](renders/fusion360/3dp/06_inserts_closeup.png) |

---

## Attribution & Licenses

This project builds on the following open-hardware keyboard designs — please respect each upstream project's license when redistributing or manufacturing derivatives:

- **Space Invaders FRL** by *ramonimbao* — case industrial design DNA, bezels, bevels, `7.5°` wedge, stepped side wings, and alignment pin geometry ([CERN-OHL-P-2.0](ref/SpaceInvadersFRL/LICENSE)).
- **Dalco 959 Mini** by *Hand Engineering* — `60%` MX dimensional reference, 5-tab top-mount plate positioning, and Cherry PCB-mount stabilizer cutout reference ([CC BY-NC-SA 4.0](ref/dalco/LICENSE.md)).
- **Waffling60** by *4pplet* — `60%` MX PCB geometry, `CON301` / `CON302` / `CON304` connector positions, and component keepout reference.
- **ai03 Unified Daughterboard C3** — standardized open-source USB-C daughterboard (`ref/udb_c3.step`).
