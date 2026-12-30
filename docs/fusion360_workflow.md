# Autodesk Fusion 360 Studio Workflow / Fusion 360 自动化工作室流程

> Applicable files / 相关文件：
> - [`scripts/fusion360_studio_pipeline.py`](../scripts/fusion360_studio_pipeline.py)
> - [`scripts/fusion360_studio_pipeline.manifest`](../scripts/fusion360_studio_pipeline.manifest)

---

## 1. Quick Start / 快速运行脚本

1. Open **Autodesk Fusion 360**. / 打开 Autodesk Fusion 360。
2. Press **`Shift + S`** (or **Utilities → Scripts and Add-Ins**). / 按下 `Shift + S` 打开 **脚本和附加模块** 对话框。
3. Under the **Scripts** tab, click **`+`** (**Add**). / 在 **脚本** 选项卡中点击 **`+`**。
4. Select `scripts/fusion360_studio_pipeline.py` (or the `scripts/` folder containing its `.manifest`) and click **Open**. Fusion auto-reads `scripts/fusion360_studio_pipeline.manifest` (`autodeskProduct: "Fusion"`, `type: "script"`, `supportedOS: "windows|mac"`). / 选择 `scripts/fusion360_studio_pipeline.py`，Fusion 会自动识别同目录的 `.manifest` 文件。
5. Select the script and click **Run**. / 选中该脚本并点击 **运行 (Run)**。
6. In the prompt dialog, choose a variant: / 在弹窗中选择要导入的版本：
   - **Yes** → CNC Aluminum Variant (`export/misc60_assembly.step`)
   - **No** → JLC 3DP Heat-Set Insert Variant (`export/3dp_jlc/misc60_3dp_assembly.step`)
   - **Cancel** → Manual file browser for any `.step` / `.stp` file (also triggered automatically if a default STEP file is missing).

> **Headless / MCP Invocation / 无界面或 MCP 调用参数**
> When invoked programmatically with a `context` dict, the script also accepts:
> `{"variant": "cnc" | "3dp", "step_path": "/abs/path/to/model.step", "headless": true}`.

---

## 2. Automated Pipeline & Native Outputs / 自动产出物

| Output / 输出 | Path / 路径 | Description / 说明 |
|---|---|---|
| **Telemetry & QA Report / 物理属性与干涉报告** | `docs/fusion360_report.json` | Native `analyzeInterference` results (pair count, total volume in `mm³` / `cm³`, per-pair breakdown), per-occurrence & per-body mass (`g`), volume (`cm³`), bounding box (`mm`), center of mass (`mm`), detected up axis, material assignment log, and error tracebacks (if any). |
| **5 Studio Renders / 五视角高清渲染图** | `renders/fusion360/01_hero_iso.png`<br>`02_bottom_iso.png`<br>`03_side_profile.png`<br>`04_rear_usb_bay.png`<br>`05_top_plan.png` | `1600×1000` PNGs exported via `viewport.saveAsImageFile` with origin/construction/sketches hidden, `ShadedVisualStyle`, perspective framing for hero/bottom/USB bay, and orthographic framing for side profile & top plan. |
| **Ready-to-Render Scene / 可直接渲染归档文件** | `renders/fusion360/misc60_cnc_studio.f3d`<br>`renders/fusion360/misc60_3dp_studio.f3d` | Local Fusion archive with assigned appearances and physical materials, ready for Raytracing Render, 2D Drawing, or CAM. |

### Assigned Studio Materials / 自动材质与外观映射

- **`top_case`**: Anodized Silver Aluminum (`6061`) for CNC / Matte Charcoal `PA12 Nylon` for 3DP
- **`bottom_case`**: Anodized Slate/Pewter Aluminum (`6061`) for CNC / Matte Charcoal `PA12 Nylon` for 3DP
- **`plate`**: Sandblasted / Satin Brass (`Brass`)
- **`udb_c3` / `waffling60`**: Matte Green/Black FR4 PCB (`Epoxy Resin` / `FR4` fallback) + Stainless Steel USB-C shell (`Steel, Stainless`)
- **`insert`**: Knurled / Polished Brass (`M3×4×3` & `M2×3.2×3.0` heat-set inserts)

*(Generic STEP body names such as `Solid1` / `Body1` fall back automatically to bounding-box + volume classification.)*

---

## 3. Post-Import Workspace Workflows / 后续工作空间指南

### A. Cloud / Local Raytracing Studio Render / 云端与本地光追渲染
1. Open the exported `.f3d` in the **Render** workspace (`Design → Render`).
2. **Scene Settings → Environment**: select **Rim Highlights** or **Photo Booth** (brightness `1000–1400 lx`, **Ground Plane ON**, **Flatten Ground ON**).
3. **Camera**: focal length `55–85 mm`; enable **Depth of Field** focused on the front-right 5 mm chamfer bezel for hero shots.
4. Click **In-Canvas Render** (set to *Final*) or **Render → Local Render** (`2560×1600`, PNG, transparent background optional).

### B. Fusion 2D Drawing / 二维工程图出图
1. Switch to **Design → Drawing → From Design**.
2. Create sheets for `top_case`, `bottom_case`, and `plate` (`A3` landscape, ISO/Third Angle per vendor requirement).
3. Add **Section Views** across:
   - The `Z = -3.00 mm` waist seam and `5.0 mm × 45°` front/side chamfer
   - The rear `7.5°` tilted UDB C3 shelf and USB-C obround cutout
   - `M3×4×3` (`Ø3.60 × 5.00 mm`) & `M2×3.2×3.0` (`Ø3.00 × 3.80 mm`) blind insert holes (3DP)
4. Export PDF / DXF (matching CNC tolerances `±0.05 mm` on critical bores and keywell/plate pockets).

### C. Fusion CAM Toolpath Setup (6061-T6 3-Axis CNC) / 铝壳三轴 CNC 刀路
1. Switch to the **Manufacture** workspace (`Milling`).
2. **Setup 1 (Top Op)**: Stock `6061-T6` billet (`+2 mm` per side, `+1.5 mm` top). Set WCS at part X/Y center, top face (`Z_TOP`).
   - *Face* (`Ø50 mm` face mill) → *3D Adaptive Clearing* (`Ø6 mm` flat, 3-flute Alu, `0.2 mm` radial stock-to-leave) → *3D Contour / Scallop* (`Ø3 mm` ball/bull) → *Chamfer / Engrave* (`Ø1.5 mm` 90° spot/chamfer mill for `0.4 mm` & `5.0 mm` chamfers).
3. **Setup 2 (Bottom / Internal Cavity Op)**: Flip into machined soft jaws referencing the exterior contour.
   - *3D Adaptive* (`Ø6 mm` flat) → *2D Pocket / Contour* (`Ø3 mm` flat for `R3.0` cavity corners & `R1.1` keywell corners using `Ø2 mm` finisher) → *Bore / Drill / Rigid Tap* for M3 / M2.5 / M2 holes.
4. For the `bottom_case` rear **USB-C bay & 7.5° shelf**, add a dedicated indexed **Setup 3 (3+1 or angled vise fixture at `7.5°`)** so the USB-C obround slot and M2 boss holes machine straight along the `(u, v, w)` datum frame.

### D. Fusion 3D Print / JLC3DP Manufacturing Check / 嘉立创 3D 打印检查
1. Switch to **Inspect → Section Analysis** and **Minimum Radius / Overhang / Accessibility Analysis**:
   - Confirm minimum wall thickness `≥ 1.5 mm` for MJF/SLS PA12.
   - Verify radial wall around all **13× Top Case `M3×4×3` blind holes (`Ø3.60 × 5.00 mm`)** is `≥ 3.0 mm` to the keywell/cavity/outer bevel.
   - Verify **4× Bottom Case `M2×3.2×3.0` blind holes (`Ø3.00 × 3.80 mm`)** sit cleanly on the raised solid strips flanking the central solder relief trench.
2. Check build envelope fits JLC3DP beds: `MJF PA12 (380×284×380 mm)`, `SLS PA12 (330×330×420 mm)`, `SLA 9000R (600×600×400 mm)`.
3. Right-click each body → **Save As Mesh** (`Binary STL` or `3MF`, Refinement: *High*, Unit: `Millimeter`).

---

## 4. Live Local Fusion MCP Server & Automated Test Suite / 本地 Fusion MCP 服务与自动化测试

This workspace is verified against Autodesk Fusion **`2706.1.17`** (Python **`3.14.7`**, ASM kernel) via its live local **Streamable HTTP** MCP server at **`http://127.0.0.1:27182/mcp`**, configured in **`~/.gemini/config/mcp_config.json`** (Windows: `%USERPROFILE%\.gemini\config\mcp_config.json`):

```json
{
  "mcpServers": {
    "fusion": {
      "url": "http://127.0.0.1:27182/mcp"
    }
  }
}
```

Ensure Fusion 360 is running with its MCP add-in active (`Shift + S → Scripts and Add-Ins → Add-Ins`), and restart/reload Antigravity after editing `mcp_config.json`. *(For stdio-based MCP servers, use `command` + `args` instead of `url`.)*

### Host-Side Automation Scripts / 自动化脚本清单

| Script / 脚本 | Purpose / 用途 | Primary Outputs / 主要产出 |
|---|---|---|
| [`scripts/fusion_mcp_client.py`](../scripts/fusion_mcp_client.py) | Stdlib-only Streamable HTTP MCP client (`--ping`, `--run-script`, `--api-doc`, `--query`) with cross-process Windows exclusive lock (`.fusion_mcp.lock`, gitignored). | JSON status / script stdout / API doc results |
| [`scripts/fusion_test_cnc.py`](../scripts/fusion_test_cnc.py) | Atomic CNC 6061-T6 suite: imports `export/misc60_assembly.step` (`17` solids), cross-checks OCCT baseline, runs dual `analyzeInterference`, captures `6` DFM views, builds `4` `adsk.cam` Milling setups (`+Z`, `-Z`, `7.5003°`), exports `.f3d` + `5` shaded + `3` raytraced renders. | `docs/fusion360_cnc_report.json`, `renders/fusion360/cnc/` |
| [`scripts/fusion_test_3dp.py`](../scripts/fusion_test_3dp.py) | Atomic JLC3DP suite: imports `export/3dp_jlc/misc60_3dp_assembly.step` (`34` solids incl. `17×` brass inserts), assigns `HP 3D HR CB PA 12` & `Brass`, runs dual `analyzeInterference`, captures `5` DFM views, validates JLC3DP beds & high-refinement Fusion STLs via `trimesh`, exports `.f3d` + `6` shaded + `3` raytraced renders. | `docs/fusion360_3dp_report.json`, `renders/fusion360/3dp/` |

```powershell
# Quick MCP ping check
python scripts/fusion_mcp_client.py --ping --timeout 10

# Re-run live CNC & JLC3DP verification suites
python scripts/fusion_test_cnc.py
python scripts/fusion_test_3dp.py
```

### Verified Fusion `2706.1.17` Automation Guardrails / 已验证的避坑指南

1. **Top-level `import adsk.*` (Python `3.14.7`)**: Always keep `import adsk.core`, `import adsk.fusion`, and `import adsk.cam` at module top level in scripts sent over MCP; local imports inside functions can cause `UnboundLocalError` under Python `3.14.7`.
2. **Avoid crash-prone render API properties**: Do **not** set `sceneSettings.groundOffset`, `sceneSettings.groundPosition`, `rendering.aspectRatio`, or `rendering.resolution` — suspected crash triggers in Fusion `2706.1.17`. Use `rendering.imageWidth` / `imageHeight` and standard scene settings (`environment`, `brightness`, `isGroundDisplayed`, `isGroundFlattened`, `isGroundReflections`, `cameraFocalLength`).
3. **Keep `≥ 1` Design tab open**: Leaving Fusion on the Home tab with `0` open documents can hang the MCP server in `2706.1.17`; keep at least one blank/scratch Design tab open during automation runs.
4. **Read actual PNG IHDR dimensions**: Local raytracing locks to viewport canvas aspect ratio (`1681×800` actual on disk vs `1280×800` requested), and a render frame may finish flushing shortly after `FinishedLocalRenderState`. Always inspect PNG IHDR headers and bytes on disk.
5. **Grid & selection hygiene**: Toggle `ViewLayoutGridOnCommand` (restoring original state in `finally`) to hide the layout grid, and call `ui.activeSelections.clear()` before every `viewport.saveAsImageFile()`.
6. **Zero-volume coincident contacts (`analyzeInterference`)**: Fusion `2706.1.17` returns `isCoincidentFaces = False` on zero-volume touching pairs even when `areCoincidentFacesIncluded = True`; classify zero-volume pairs explicitly as flush contacts while keeping the raw Fusion flag for traceability.
