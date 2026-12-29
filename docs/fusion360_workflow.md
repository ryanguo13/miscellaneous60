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

## 4. Connecting a Local Fusion MCP Server to Antigravity / 连接本地 Fusion MCP 服务

To let Antigravity drive Fusion 360 live in future sessions, configure your Fusion MCP server in **`~/.gemini/config/mcp_config.json`** (Windows: `%USERPROFILE%\.gemini\config\mcp_config.json`). Choose **one** template matching the transport your background Fusion MCP server exposes (replace all `<placeholder>` values with your actual server path/port):

### Option 1: `command` (stdio) Transport Template
```json
{
  "mcpServers": {
    "fusion360": {
      "command": "<path-to-python-or-uvx>",
      "args": [
        "<path-to-fusion-mcp-server-entrypoint>"
      ],
      "env": {
        "FUSION_MCP_TIMEOUT": "60"
      }
    }
  }
}
```

### Option 2: `url` (SSE / Streamable HTTP) Transport Template
```json
{
  "mcpServers": {
    "fusion360": {
      "url": "http://<host>:<port>/<mcp-or-sse-endpoint>"
    }
  }
}
```

After updating `mcp_config.json`, restart/reload Antigravity so the Fusion MCP tools mount cleanly, and remember that Fusion 360 itself must be open with the corresponding MCP add-in running inside `Shift + S → Scripts and Add-Ins → Add-Ins`. / 更新配置后重启或重载 Antigravity，并确保 Fusion 360 中对应的 MCP 附加模块处于运行状态。
