"""Live Autodesk Fusion 360 CNC Aluminum Professional Test Suite (Miscellaneous60).

Host-side orchestration script that uses ``scripts/fusion_mcp_client.py`` to execute
an atomic, lock-protected engineering verification, DFM inspection, 3-Axis CNC CAM
validation, and studio + raytraced rendering pipeline inside live Autodesk Fusion.

Safety guarantee:
    - Snapshots all pre-existing open documents before STEP import.
    - Imports ``export/misc60_assembly.step`` into a brand-new document only.
    - Never modifies, activates for edits, saves, or closes pre-existing user docs.
    - Closes ONLY the newly imported CNC document in a ``finally`` block and verifies
      pre-existing open documents are untouched.

Usage:
    python scripts/fusion_test_cnc.py
"""

from __future__ import annotations

import datetime
import json
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fusion_mcp_client import FusionMCPClient  # noqa: E402

BASELINE_PATH = REPO_ROOT / "docs" / "cadquery_baseline_for_fusion.json"
REPORT_PATH = REPO_ROOT / "docs" / "fusion360_cnc_report.json"
STEP_PATH = REPO_ROOT / "export" / "misc60_assembly.step"
RENDER_DIR = REPO_ROOT / "renders" / "fusion360" / "cnc"
DFM_DIR = RENDER_DIR / "dfm"
F3D_PATH = RENDER_DIR / "misc60_cnc_studio.f3d"

RESULT_MARKER_START = "===MISC60_CNC_JSON_START==="
RESULT_MARKER_END = "===MISC60_CNC_JSON_END==="


def _build_fusion_script(config: Dict[str, Any]) -> str:
    """Build the self-contained Python 3.14 script executed inside Autodesk Fusion."""
    config_json = json.dumps(config)
    return f'''import datetime
import json
import math
import os
import time
import traceback
from pathlib import Path

import adsk.core
import adsk.fusion
import adsk.cam

CONFIG = json.loads({config_json!r})
RESULT_MARKER_START = {RESULT_MARKER_START!r}
RESULT_MARKER_END = {RESULT_MARKER_END!r}

CM_TO_MM = 10.0
MM_TO_CM = 0.1
KG_TO_G = 1000.0
CM3_TO_MM3 = 1000.0
CM2_TO_MM2 = 100.0
KGCM2_TO_GMM2 = 100000.0  # 1 kg*cm^2 = 1000 g * 100 mm^2

AL6061_DENSITY_G_CM3 = 2.70
BRASS_847_DENSITY_G_CM3 = 8.47
BRASS_849_DENSITY_G_CM3 = 8.49


def _snapshot_documents(app):
    snap = []
    for idx in range(app.documents.count):
        d = app.documents.item(idx)
        df = None
        try:
            df = d.dataFile.name if d.dataFile is not None else None
        except Exception:
            df = None
        snap.append({{
            "index": idx,
            "name": d.name,
            "isModified": bool(d.isModified),
            "isSaved": bool(d.isSaved),
            "dataFile": df,
        }})
    return snap


def _vec_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vec_scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _vec_norm(a):
    mag = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if mag < 1e-9:
        return (0.0, 0.0, 1.0)
    return (a[0] / mag, a[1] / mag, a[2] / mag)


def _bbox_to_dict_mm(bb):
    min_mm = [
        round(bb.minPoint.x * CM_TO_MM, 4),
        round(bb.minPoint.y * CM_TO_MM, 4),
        round(bb.minPoint.z * CM_TO_MM, 4),
    ]
    max_mm = [
        round(bb.maxPoint.x * CM_TO_MM, 4),
        round(bb.maxPoint.y * CM_TO_MM, 4),
        round(bb.maxPoint.z * CM_TO_MM, 4),
    ]
    size_mm = [round(max_mm[i] - min_mm[i], 4) for i in range(3)]
    center_mm = [round(0.5 * (min_mm[i] + max_mm[i]), 4) for i in range(3)]
    return {{
        "min_mm": min_mm,
        "max_mm": max_mm,
        "size_mm": size_mm,
        "center_mm": center_mm,
    }}


def _union_bbox(boxes):
    valid = [b for b in boxes if b is not None]
    if not valid:
        return None
    return adsk.core.BoundingBox3D.create(
        adsk.core.Point3D.create(
            min(b.minPoint.x for b in valid),
            min(b.minPoint.y for b in valid),
            min(b.minPoint.z for b in valid),
        ),
        adsk.core.Point3D.create(
            max(b.maxPoint.x for b in valid),
            max(b.maxPoint.y for b in valid),
            max(b.maxPoint.z for b in valid),
        ),
    )


def _get_physical_props_safe(entity):
    for accuracy in (
        adsk.fusion.CalculationAccuracy.HighCalculationAccuracy,
        adsk.fusion.CalculationAccuracy.MediumCalculationAccuracy,
        adsk.fusion.CalculationAccuracy.LowCalculationAccuracy,
    ):
        try:
            if hasattr(entity, "getPhysicalProperties"):
                return entity.getPhysicalProperties(accuracy)
        except Exception:
            continue
    try:
        return entity.physicalProperties
    except Exception:
        return None


def _iter_libraries(app, prefer_keyword):
    preferred = []
    others = []
    mat_libs = app.materialLibraries
    for idx in range(mat_libs.count):
        lib = mat_libs.item(idx)
        try:
            name_low = lib.name.lower()
        except Exception:
            continue
        if prefer_keyword in name_low:
            preferred.append(lib)
        else:
            others.append(lib)
    return preferred + others


def _find_library_appearance(app, design, candidate_names, substring_fallbacks):
    for name in candidate_names:
        try:
            hit = design.appearances.itemByName(name)
            if hit is not None:
                return hit
        except Exception:
            pass
    libs = _iter_libraries(app, "appearance")
    for name in candidate_names:
        for lib in libs:
            try:
                hit = lib.appearances.itemByName(name)
                if hit is not None:
                    return hit
            except Exception:
                continue
    for kw in substring_fallbacks:
        kw_low = kw.lower()
        for lib in libs:
            try:
                for idx in range(lib.appearances.count):
                    item = lib.appearances.item(idx)
                    if kw_low in item.name.lower():
                        return item
            except Exception:
                continue
    return None


def _get_or_create_appearance(
    app, design, custom_name, candidate_names, substring_fallbacks, rgb=None, roughness=None
):
    try:
        existing = design.appearances.itemByName(custom_name)
        if existing is not None:
            return existing
    except Exception:
        pass
    base = _find_library_appearance(app, design, candidate_names, substring_fallbacks)
    if base is None:
        return None
    try:
        doc_app = design.appearances.addByCopy(base, custom_name)
    except Exception:
        return base
    try:
        props = doc_app.appearanceProperties
        for idx in range(props.count):
            prop = props.item(idx)
            if getattr(prop, "isReadOnly", True):
                continue
            prop_id = (getattr(prop, "id", "") or "").lower()
            prop_name = (getattr(prop, "name", "") or "").lower()
            if rgb is not None:
                cprop = adsk.core.ColorProperty.cast(prop)
                if cprop is not None and any(
                    tok in prop_id or tok in prop_name
                    for tok in ("albedo", "metal_f0", "color", "diffuse")
                ):
                    r, g, b = rgb
                    cprop.value = adsk.core.Color.create(r, g, b, 255)
            if roughness is not None:
                fprop = adsk.core.FloatProperty.cast(prop)
                if fprop is not None and "roughness" in (prop_id + " " + prop_name):
                    fprop.value = float(max(0.0, min(1.0, roughness)))
    except Exception:
        pass
    return doc_app


def _find_physical_material(app, design, candidate_names, substring_fallbacks):
    for name in candidate_names:
        try:
            hit = design.materials.itemByName(name)
            if hit is not None:
                return hit
        except Exception:
            pass
    libs = _iter_libraries(app, "material")
    for name in candidate_names:
        for lib in libs:
            try:
                hit = lib.materials.itemByName(name)
                if hit is not None:
                    return hit
            except Exception:
                continue
    for kw in substring_fallbacks:
        kw_low = kw.lower()
        for lib in libs:
            try:
                for idx in range(lib.materials.count):
                    item = lib.materials.item(idx)
                    if kw_low in item.name.lower():
                        return item
            except Exception:
                continue
    return None


def _build_cnc_palette(app, design):
    top_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Ano_Silver_Alu",
        [
            "Aluminum - Anodized Glossy (Grey)",
            "Aluminum - Bead Blasted",
            "Aluminum - Satin",
        ],
        ["anodized", "bead blasted", "aluminum - satin", "aluminum"],
        rgb=(206, 210, 216),
        roughness=0.34,
    )
    bot_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Ano_Slate_Alu",
        [
            "Aluminum - Satin",
            "Aluminum - Bead Blasted",
            "Aluminum - Anodized Glossy (Grey)",
        ],
        ["aluminum - satin", "bead blasted", "anodized", "aluminum"],
        rgb=(148, 156, 168),
        roughness=0.36,
    )
    alu_mat = _find_physical_material(
        app,
        design,
        ["Aluminum 6061", "Aluminum 6061-T6", "Aluminum"],
        ["6061", "aluminum"],
    )
    plate_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Sandblasted_Brass",
        ["Brass - Satin", "Brass - Matte", "Brass - Brushed", "Brass - Polished"],
        ["brass - satin", "brass - brushed", "brass"],
        rgb=(216, 182, 110),
        roughness=0.36,
    )
    brass_mat = _find_physical_material(
        app,
        design,
        ["Brass", "Brass, Soft Yellow"],
        ["brass"],
    )
    pcb_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_FR4_Matte_PCB",
        ["Plastic - Matte (Green)", "Plastic - Matte (Black)", "FR4"],
        ["matte (green)", "matte (black)", "plastic - matte"],
        rgb=(28, 62, 46),
        roughness=0.68,
    )
    pcb_mat = _find_physical_material(
        app,
        design,
        ["Epoxy Resin", "FR4", "Phenolic", "Composite"],
        ["epoxy", "fr4", "phenolic", "plastic"],
    )
    usb_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Stainless_USB_Shell",
        ["Stainless Steel - Satin", "Stainless Steel - Brushed", "Stainless Steel - Polished"],
        ["stainless steel", "steel - satin", "chrome"],
        rgb=(205, 208, 214),
        roughness=0.22,
    )
    steel_mat = _find_physical_material(
        app,
        design,
        ["Steel, Stainless", "Stainless Steel", "Steel"],
        ["stainless", "steel"],
    )
    generic_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Generic_Neutral",
        ["Aluminum - Satin", "Plastic - Matte (Gray)"],
        ["satin", "gray", "grey"],
        rgb=(150, 154, 160),
        roughness=0.45,
    )
    return {{
        "top_case": {{"appearance": top_app, "material": alu_mat}},
        "bottom_case": {{"appearance": bot_app, "material": alu_mat}},
        "plate": {{"appearance": plate_app, "material": brass_mat}},
        "pcb": {{"appearance": pcb_app, "material": pcb_mat}},
        "usb_shell": {{"appearance": usb_app, "material": steel_mat}},
        "generic": {{"appearance": generic_app, "material": alu_mat}},
    }}


def _collect_assembly_bodies(root):
    entries = []

    def _add_body(raw_body, occ):
        try:
            if not raw_body.isSolid:
                return
        except Exception:
            return
        if occ is not None:
            try:
                asm_body = raw_body.createForAssemblyContext(occ)
            except Exception:
                asm_body = raw_body
            occ_name = occ.fullPathName if hasattr(occ, "fullPathName") else occ.name
            comp_name = occ.component.name
            label = f"{{occ_name}}::{{raw_body.name}}"
            combined_key = f"{{occ_name}} {{comp_name}} {{raw_body.name}}".lower()
        else:
            asm_body = raw_body
            label = f"{{root.name}}::{{raw_body.name}}"
            combined_key = f"{{root.name}} {{raw_body.name}}".lower()

        try:
            bb = asm_body.boundingBox
        except Exception:
            bb = None
        try:
            vol_cm3 = float(asm_body.volume)
        except Exception:
            try:
                vol_cm3 = float(raw_body.volume)
            except Exception:
                vol_cm3 = 0.0

        entries.append({{
            "body": asm_body,
            "raw_body": raw_body,
            "occurrence": occ,
            "label": label,
            "combined_key": combined_key,
            "bbox": bb,
            "volume_cm3": vol_cm3,
        }})

    for idx in range(root.bRepBodies.count):
        _add_body(root.bRepBodies.item(idx), None)
    all_occs = root.allOccurrences
    for o_idx in range(all_occs.count):
        occ = all_occs.item(o_idx)
        comp = occ.component
        for b_idx in range(comp.bRepBodies.count):
            _add_body(comp.bRepBodies.item(b_idx), occ)
    return entries


def _detect_up_axis_index(assembly_bb):
    if assembly_bb is None:
        return 2
    extents = [
        assembly_bb.maxPoint.x - assembly_bb.minPoint.x,
        assembly_bb.maxPoint.y - assembly_bb.minPoint.y,
        assembly_bb.maxPoint.z - assembly_bb.minPoint.z,
    ]
    return int(extents.index(min(extents)))


def _classify_body(entry, udb_sorted_vols, assembly_bb, up_idx):
    key = entry["combined_key"]
    vol_cm3 = entry["volume_cm3"]

    # Determine assembly group first
    if any(tok in key for tok in ("top_case", "misc60_top", "top_wkl")):
        return "top_case", "top_case", "name_heuristic"
    if any(tok in key for tok in ("bottom_case", "misc60_bottom", "bot_case")):
        return "bottom_case", "bottom_case", "name_heuristic"
    if any(tok in key for tok in ("plate", "misc60_plate")):
        return "plate", "plate", "name_heuristic"
    if any(tok in key for tok in ("udb", "udb_c3", "daughterboard")):
        if len(udb_sorted_vols) >= 2 and abs(vol_cm3 - udb_sorted_vols[1]) < 0.015:
            return "usb_shell", "udb_c3_mounted", "udb_volume_heuristic"
        return "pcb", "udb_c3_mounted", "name_heuristic"
    if any(tok in key for tok in ("waffling", "pcb_substrate", "kailh", "con301", "con302", "u301")):
        if "usb" in key or "con301" in key:
            return "usb_shell", "waffling60_envelope", "name_heuristic"
        return "pcb", "waffling60_envelope", "name_heuristic"

    # BBox fallback
    bb = entry["bbox"]
    if bb is not None:
        size_mm = [
            (bb.maxPoint.x - bb.minPoint.x) * CM_TO_MM,
            (bb.maxPoint.y - bb.minPoint.y) * CM_TO_MM,
            (bb.maxPoint.z - bb.minPoint.z) * CM_TO_MM,
        ]
        sorted_dims = sorted(size_mm, reverse=True)
        length_mm, width_mm, height_mm = sorted_dims
        center = [
            0.5 * (bb.minPoint.x + bb.maxPoint.x),
            0.5 * (bb.minPoint.y + bb.maxPoint.y),
            0.5 * (bb.minPoint.z + bb.maxPoint.z),
        ]
        asm_center_up = 0.0
        if assembly_bb is not None:
            asm_center_up = 0.5 * (
                [assembly_bb.minPoint.x, assembly_bb.minPoint.y, assembly_bb.minPoint.z][up_idx]
                + [assembly_bb.maxPoint.x, assembly_bb.maxPoint.y, assembly_bb.maxPoint.z][up_idx]
            )
        if length_mm >= 290.0 and width_mm >= 120.0:
            if center[up_idx] >= asm_center_up:
                return "top_case", "top_case", "bbox_fallback"
            return "bottom_case", "bottom_case", "bbox_fallback"
        if length_mm >= 260.0 and width_mm >= 80.0 and height_mm <= 2.6:
            if center[up_idx] >= asm_center_up:
                return "plate", "plate", "bbox_fallback"
            return "pcb", "waffling60_envelope", "bbox_fallback"
        if 6.0 <= length_mm <= 13.0 and 5.0 <= width_mm <= 10.5 and 2.5 <= height_mm <= 5.0:
            return "usb_shell", "udb_c3_mounted", "bbox_fallback"
    return "generic", "other", "fallback_default"


def _set_all_bodies_visible(root, entries, visible_roles=None):
    """Toggle visibility cleanly at both occurrence and body levels."""
    all_occs = root.allOccurrences
    for idx in range(all_occs.count):
        occ = all_occs.item(idx)
        try:
            occ.isLightBulbOn = True
        except Exception:
            pass
    for entry in entries:
        show = True if visible_roles is None else (entry["role"] in visible_roles)
        try:
            entry["raw_body"].isLightBulbOn = show
        except Exception:
            pass
    if visible_roles is not None:
        # Also hide top-level occurrences that contain zero visible bodies so analysis doesn't ghost them
        top_occs = root.occurrences
        for idx in range(top_occs.count):
            t_occ = top_occs.item(idx)
            has_visible = any(
                (e["role"] in visible_roles)
                and e["occurrence"] is not None
                and e["occurrence"].fullPathName.startswith(t_occ.name)
                for e in entries
            )
            if not has_visible:
                try:
                    t_occ.isLightBulbOn = False
                except Exception:
                    pass
    adsk.doEvents()


def _hide_reference_folders(root):
    for attr in (
        "isOriginFolderLightBulbOn",
        "isConstructionFolderLightBulbOn",
        "isSketchFolderLightBulbOn",
    ):
        try:
            setattr(root, attr, False)
        except Exception:
            pass
    all_occs = root.allOccurrences
    for idx in range(all_occs.count):
        comp = all_occs.item(idx).component
        for attr in (
            "isOriginFolderLightBulbOn",
            "isConstructionFolderLightBulbOn",
            "isSketchFolderLightBulbOn",
        ):
            try:
                setattr(comp, attr, False)
            except Exception:
                pass


def _apply_camera(vp, spec):
    """Apply camera reliably across Ortho <-> Perspective transitions in Fusion 2706."""
    target_type = (
        adsk.core.CameraTypes.PerspectiveCameraType
        if spec["mode"] == "perspective"
        else adsk.core.CameraTypes.OrthographicCameraType
    )
    # Pass 1: Switch cameraType first if needed so Fusion resets projection cleanly
    cam0 = vp.camera
    cam0.isSmoothTransition = False
    if cam0.cameraType != target_type:
        cam0.cameraType = target_type
        vp.camera = cam0
        adsk.doEvents()

    # Pass 2: Read active camera in the target projection and apply exact pose & extents
    cam = vp.camera
    cam.isSmoothTransition = False
    cam.cameraType = target_type
    tgt = spec["target"]
    dvec = spec["direction"]
    uvec = spec["up"]
    eye = _vec_add(tgt, _vec_scale(dvec, spec["distance"]))
    cam.target = adsk.core.Point3D.create(*tgt)
    cam.eye = adsk.core.Point3D.create(*eye)
    cam.upVector = adsk.core.Vector3D.create(*uvec)
    if spec["mode"] == "perspective":
        cam.perspectiveAngle = math.radians(float(spec["fov_deg"]))
    else:
        ext_w = float(spec.get("extents_w", spec.get("extents", 20.0)))
        ext_h = float(spec.get("extents_h", ext_w * 0.625))
        cam.setExtents(ext_w, ext_h)
    vp.camera = cam
    adsk.doEvents()
    vp.refresh()
    adsk.doEvents()
    return vp.camera


def _get_layout_grid_state(ui):
    """Return current Layout Grid ON/OFF state via ViewLayoutGridOnCommand."""
    try:
        cd = ui.commandDefinitions.itemById("ViewLayoutGridOnCommand")
        if cd is not None:
            lcd = adsk.core.ListControlDefinition.cast(cd.controlDefinition)
            if lcd is not None and lcd.listItems.count >= 2:
                return bool(lcd.listItems.item(0).isSelected), "ViewLayoutGridOnCommand"
    except Exception:
        pass
    try:
        cd = ui.commandDefinitions.itemById("ViewLayoutGridCommand")
        if cd is not None:
            lcd = adsk.core.ListControlDefinition.cast(cd.controlDefinition)
            if lcd is not None and lcd.listItems.count >= 1:
                return bool(lcd.listItems.item(0).isSelected), "ViewLayoutGridCommand"
    except Exception:
        pass
    return None, None


def _set_layout_grid_state(app, ui, enable):
    """Toggle Fusion Layout Grid cleanly and report method + verified state."""
    target = bool(enable)
    before, src = _get_layout_grid_state(ui)
    if before is not None and before == target:
        return {{
            "method": f"{{src}} (already in target state)",
            "target": target,
            "before": before,
            "after": before,
            "success": True,
        }}

    # Attempt 1: ViewLayoutGridOnCommand listItems ("Grid On" / "Grid Off")
    try:
        cd = ui.commandDefinitions.itemById("ViewLayoutGridOnCommand")
        if cd is not None:
            lcd = adsk.core.ListControlDefinition.cast(cd.controlDefinition)
            if lcd is not None and lcd.listItems.count >= 2:
                lcd.listItems.item(0 if target else 1).isSelected = True
                adsk.doEvents()
                after, _ = _get_layout_grid_state(ui)
                if after == target:
                    return {{
                        "method": "ViewLayoutGridOnCommand.listItems",
                        "target": target,
                        "before": before,
                        "after": after,
                        "success": True,
                    }}
    except Exception:
        pass

    # Attempt 2: ViewLayoutGridCommand listItems[0] ("Layout Grid")
    try:
        cd = ui.commandDefinitions.itemById("ViewLayoutGridCommand")
        if cd is not None:
            lcd = adsk.core.ListControlDefinition.cast(cd.controlDefinition)
            if lcd is not None and lcd.listItems.count >= 1:
                lcd.listItems.item(0).isSelected = target
                adsk.doEvents()
                after, _ = _get_layout_grid_state(ui)
                if after == target:
                    return {{
                        "method": "ViewLayoutGridCommand.listItems[0]",
                        "target": target,
                        "before": before,
                        "after": after,
                        "success": True,
                    }}
    except Exception:
        pass

    # Attempt 3: Execute ViewLayoutGridOnCommand toggle via TextCommand
    try:
        app.executeTextCommand("Commands.Start ViewLayoutGridOnCommand")
        adsk.doEvents()
        after, _ = _get_layout_grid_state(ui)
        return {{
            "method": "executeTextCommand(Commands.Start ViewLayoutGridOnCommand)",
            "target": target,
            "before": before,
            "after": after,
            "success": (after == target),
        }}
    except Exception as exc:
        after, _ = _get_layout_grid_state(ui)
        return {{
            "method": "failed",
            "target": target,
            "before": before,
            "after": after,
            "success": False,
            "error": str(exc),
        }}


def _capture_viewport(vp, spec, out_path, width, height, ui=None):
    cam = _apply_camera(vp, spec)
    if ui is not None:
        try:
            ui.activeSelections.clear()
        except Exception:
            pass
    adsk.doEvents()
    vp.refresh()
    adsk.doEvents()
    ok = bool(vp.saveAsImageFile(str(out_path), int(width), int(height)))
    size_bytes = out_path.stat().st_size if out_path.exists() else 0
    return ok, size_bytes, cam


def _clear_all_analyses(design):
    analyses = design.analyses
    deleted = 0
    for coll_name in (
        "sectionAnalyses",
        "accessibilityAnalyses",
        "minimumRadiusAnalyses",
        "zebraAnalyses",
    ):
        try:
            coll = getattr(analyses, coll_name)
            while coll.count > 0:
                coll.item(coll.count - 1).deleteMe()
                deleted += 1
        except Exception:
            pass
    try:
        analyses.isLightBulbOn = False
    except Exception:
        pass
    adsk.doEvents()
    return deleted


def _run_interference(design, entries, include_coincident):
    entities = adsk.core.ObjectCollection.create()
    body_meta = {{}}
    for entry in entries:
        asm_body = entry["body"]
        raw_body = entry["raw_body"]
        entities.add(asm_body)
        meta = {{"label": entry["label"], "group": entry["assembly_group"], "role": entry["role"]}}
        for bobj in (asm_body, raw_body):
            try:
                body_meta[bobj.entityToken] = meta
            except Exception:
                pass

    def _entity_info(ent):
        try:
            tok = ent.entityToken
            if tok in body_meta:
                return body_meta[tok]
        except Exception:
            pass
        # Fallback via assemblyContext / parentComponent
        occ = getattr(ent, "assemblyContext", None)
        name = getattr(ent, "name", str(ent))
        if occ is not None:
            occ_path = occ.fullPathName if hasattr(occ, "fullPathName") else occ.name
            lbl = f"{{occ_path}}::{{name}}"
        else:
            pcomp = getattr(ent, "parentComponent", None)
            lbl = f"{{pcomp.name}}::{{name}}" if pcomp is not None else name
        # Match by label against entries
        for entry in entries:
            if entry["label"] == lbl:
                return {{"label": lbl, "group": entry["assembly_group"], "role": entry["role"]}}
        return {{"label": lbl, "group": "unknown", "role": "unknown"}}

    try:
        inter_input = design.createInterferenceInput(entities)
        inter_input.areCoincidentFacesIncluded = bool(include_coincident)
        results = design.analyzeInterference(inter_input)
    except Exception as exc:
        return {{
            "status": "error",
            "error": str(exc),
            "coincident_faces_included": bool(include_coincident),
            "body_count": entities.count,
            "interference_count": 0,
            "total_volume_cm3": 0.0,
            "total_volume_mm3": 0.0,
            "pairs": [],
        }}

    pairs = []
    total_vol_cm3 = 0.0
    coincident_count = 0
    volumetric_count = 0
    cross_assembly_vol_count = 0
    cross_assembly_vol_mm3 = 0.0
    internal_keepout_vol_count = 0
    internal_keepout_vol_mm3 = 0.0

    for idx in range(results.count):
        res = results.item(idx)
        vol_cm3 = 0.0
        if res.interferenceBody is not None:
            try:
                vol_cm3 = float(res.interferenceBody.volume)
            except Exception:
                vol_cm3 = 0.0
        vol_mm3 = vol_cm3 * CM3_TO_MM3
        info1 = _entity_info(res.entityOne)
        info2 = _entity_info(res.entityTwo)
        is_coinc_flag = bool(getattr(res, "isCoincidentFaces", False))
        is_zero_touch = is_coinc_flag or (vol_mm3 <= 1e-4)
        same_keepout = (
            info1["group"] == "waffling60_envelope" and info2["group"] == "waffling60_envelope"
        )
        if is_zero_touch:
            coincident_count += 1
            pair_category = "coincident_flush_contact"
        else:
            volumetric_count += 1
            if same_keepout:
                internal_keepout_vol_count += 1
                internal_keepout_vol_mm3 += vol_mm3
                pair_category = "internal_waffling60_keepout_overlap"
            else:
                cross_assembly_vol_count += 1
                cross_assembly_vol_mm3 += vol_mm3
                pair_category = "cross_part_volumetric_interference"
        total_vol_cm3 += vol_cm3
        pairs.append({{
            "entity_one": info1["label"],
            "entity_one_group": info1["group"],
            "entity_two": info2["label"],
            "entity_two_group": info2["group"],
            "category": pair_category,
            "is_coincident_faces_flag": is_coinc_flag,
            "volume_cm3": round(vol_cm3, 6),
            "volume_mm3": round(vol_mm3, 4),
        }})
    pairs.sort(key=lambda item: (item["volume_mm3"], item["entity_one"]), reverse=True)
    return {{
        "status": "ok",
        "body_count": entities.count,
        "coincident_faces_included": bool(include_coincident),
        "interference_count": len(pairs),
        "volumetric_pairs_count": volumetric_count,
        "coincident_face_pairs_count": coincident_count,
        "cross_part_volumetric_pairs_count": cross_assembly_vol_count,
        "cross_part_volumetric_mm3": round(cross_assembly_vol_mm3, 4),
        "internal_waffling60_keepout_pairs_count": internal_keepout_vol_count,
        "internal_waffling60_keepout_mm3": round(internal_keepout_vol_mm3, 4),
        "total_volume_cm3": round(total_vol_cm3, 6),
        "total_volume_mm3": round(total_vol_cm3 * CM3_TO_MM3, 4),
        "pairs": pairs,
    }}


def _find_tilted_bottom_face(bottom_entry):
    """Locate the main exterior 7.5 deg tilted bottom planar face on bottom_case."""
    raw_body = bottom_entry["raw_body"]
    asm_body = bottom_entry["body"]
    best_face = None
    best_area = -1.0
    target_sin = math.sin(math.radians(7.5))
    target_cos = math.cos(math.radians(7.5))
    for i in range(asm_body.faces.count):
        face = asm_body.faces.item(i)
        plane = adsk.core.Plane.cast(face.geometry)
        if plane is None:
            continue
        n = plane.normal
        # Exterior bottom plane normal is ~(0, -sin(7.5), -cos(7.5)) or opposite
        if abs(n.x) < 0.02 and abs(abs(n.y) - target_sin) < 0.02 and abs(abs(n.z) - target_cos) < 0.02:
            if face.area > best_area:
                best_area = face.area
                best_face = face
    return best_face, best_area


def _find_usb_wall_face(bottom_entry):
    """Locate a planar face normal to the 7.5 deg v-axis (rear USB bay wall) if available."""
    asm_body = bottom_entry["body"]
    best_face = None
    best_area = -1.0
    target_cos = math.cos(math.radians(7.5))
    target_sin = math.sin(math.radians(7.5))
    for i in range(asm_body.faces.count):
        face = asm_body.faces.item(i)
        plane = adsk.core.Plane.cast(face.geometry)
        if plane is None:
            continue
        n = plane.normal
        # v-axis is (0, cos(7.5), -sin(7.5))
        if abs(n.x) < 0.02 and abs(abs(n.y) - target_cos) < 0.02 and abs(abs(n.z) - target_sin) < 0.02:
            if face.area > best_area:
                best_area = face.area
                best_face = face
    return best_face, best_area


def _set_cam_param_safe(params, name, value):
    try:
        p = params.itemByName(name)
        if p is None:
            return False, f"param {{name}} not found"
        if isinstance(value, bool):
            bval = adsk.cam.BooleanParameterValue.cast(p.value)
            if bval is not None:
                bval.value = value
                return True, f"{{name}}={{value}} (BooleanParameterValue)"
            if hasattr(p, "expression"):
                p.expression = "true" if value else "false"
                return True, f"{{name}}={{p.expression}} (expression)"
        if hasattr(p, "expression") and isinstance(value, str):
            p.expression = value
            return True, f"{{name}}={{value}}"
        v = p.value
        if hasattr(v, "value"):
            v.value = value
            return True, f"{{name}}={{value}}"
        return False, f"param {{name}} unsupported value type"
    except Exception as exc:
        return False, f"param {{name}} error: {{exc}}"


def _read_cam_stock_box_mm(setup):
    """Read Fusion-computed stock box parameters (evaluated mm + expressions) if exposed."""
    info = {{}}
    try:
        params = setup.parameters
        for pname in (
            "job_stockInfoDimensionX",
            "job_stockInfoDimensionY",
            "job_stockInfoDimensionZ",
            "job_stockOffsetSides",
            "job_stockOffsetTop",
            "job_stockOffsetBottom",
            "wcs_orientation_mode",
            "wcs_orientation_flipZ",
        ):
            p = params.itemByName(pname)
            if p is not None:
                val_num = None
                try:
                    raw_v = p.value.value
                    if isinstance(raw_v, (int, float)) and not isinstance(raw_v, bool):
                        val_num = round(float(raw_v) * CM_TO_MM, 4)
                    else:
                        val_num = raw_v
                except Exception:
                    pass
                info[pname] = {{
                    "expression": getattr(p, "expression", None),
                    "value_mm_or_raw": val_num,
                }}
    except Exception:
        pass
    return info


def _compute_billet_metrics(name, bbox_size_mm, finished_vol_cm3, xy_per_side_mm=2.0, z_top_mm=1.5, z_bot_mm=1.5):
    bx = bbox_size_mm[0] + 2.0 * xy_per_side_mm
    by = bbox_size_mm[1] + 2.0 * xy_per_side_mm
    bz = bbox_size_mm[2] + z_top_mm + z_bot_mm
    billet_vol_cm3 = (bx * by * bz) / 1000.0
    billet_mass_g = billet_vol_cm3 * AL6061_DENSITY_G_CM3
    finished_mass_g = finished_vol_cm3 * AL6061_DENSITY_G_CM3
    chips_g = billet_mass_g - finished_mass_g
    removal_pct = (chips_g / billet_mass_g * 100.0) if billet_mass_g > 0 else 0.0
    btf = (billet_mass_g / finished_mass_g) if finished_mass_g > 0 else 0.0
    return {{
        "part": name,
        "material_basis": "Aluminum 6061-T6 (2.70 g/cm^3)",
        "stock_allowance_mm": {{
            "xy_per_side": xy_per_side_mm,
            "z_top": z_top_mm,
            "z_bottom": z_bot_mm,
        }},
        "finished_bbox_mm": [round(v, 4) for v in bbox_size_mm],
        "billet_size_mm": [round(bx, 4), round(by, 4), round(bz, 4)],
        "billet_volume_cm3": round(billet_vol_cm3, 4),
        "billet_mass_g": round(billet_mass_g, 3),
        "finished_volume_cm3": round(finished_vol_cm3, 4),
        "finished_mass_g": round(finished_mass_g, 3),
        "chips_removal_mass_g": round(chips_g, 3),
        "material_removal_pct": round(removal_pct, 2),
        "buy_to_fly_ratio": round(btf, 3),
    }}


def run(_context):
    app = adsk.core.Application.get()
    ui = app.userInterface
    t_start = time.time()

    render_dir = Path(CONFIG["render_dir"])
    dfm_dir = Path(CONFIG["dfm_dir"])
    f3d_path = Path(CONFIG["f3d_path"])
    step_path = Path(CONFIG["step_path"])
    render_dir.mkdir(parents=True, exist_ok=True)
    dfm_dir.mkdir(parents=True, exist_ok=True)

    pre_docs = _snapshot_documents(app)
    pre_doc_refs = [app.documents.item(i) for i in range(app.documents.count)]
    orig_grid_on, orig_grid_src = _get_layout_grid_state(ui)
    grid_toggled_off = False
    imported_doc = None

    report = {{
        "schema_version": "1.0.0",
        "pipeline": "misc60_fusion360_cnc_test_suite",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fusion_version": app.version,
        "step_path": str(step_path),
        "document_safety": {{
            "pre_existing_docs": pre_docs,
            "pre_existing_count": len(pre_docs),
        }},
        "viewport_grid_control": {{
            "original_on": orig_grid_on,
            "original_source": orig_grid_src,
        }},
        "status": "running",
        "logs": [],
    }}

    def log(msg):
        report["logs"].append(f"[{{round(time.time() - t_start, 2):6.2f}}s] {{msg}}")

    try:
        # ------------------------------------------------------------------
        # 1. Import STEP into a brand-new Fusion Document
        # ------------------------------------------------------------------
        import_mgr = app.importManager
        step_opts = import_mgr.createSTEPImportOptions(str(step_path))
        step_opts.isViewFit = False
        imported_doc = import_mgr.importToNewDocument(step_opts)
        if imported_doc is None:
            raise RuntimeError(f"importToNewDocument returned None for {{step_path}}")
        imported_doc.activate()
        adsk.doEvents()

        design = adsk.fusion.Design.cast(app.activeProduct)
        if design is None:
            raise RuntimeError("Active product after STEP import is not a Fusion Design.")
        root = design.rootComponent
        report["imported_document_name"] = imported_doc.name
        report["design_type"] = str(design.designType)
        log(f"Imported STEP into new doc: {{imported_doc.name}}")

        # ------------------------------------------------------------------
        # 2. Collect & Classify all 17 solid bodies + Assign Materials
        # ------------------------------------------------------------------
        entries = _collect_assembly_bodies(root)
        assembly_bb = _union_bbox([e["bbox"] for e in entries]) or root.boundingBox
        up_idx = _detect_up_axis_index(assembly_bb)
        report["detected_up_axis"] = "Z" if up_idx == 2 else "Y"

        udb_vols = sorted(
            (e["volume_cm3"] for e in entries if "udb" in e["combined_key"]),
            reverse=True,
        )
        palette = _build_cnc_palette(app, design)
        role_counts = {{}}
        group_counts = {{}}

        for entry in entries:
            role, group, reason = _classify_body(entry, udb_vols, assembly_bb, up_idx)
            entry["role"] = role
            entry["assembly_group"] = group
            entry["classified_by"] = reason
            role_counts[role] = role_counts.get(role, 0) + 1
            group_counts[group] = group_counts.get(group, 0) + 1

            spec = palette.get(role, palette["generic"])
            raw_body = entry["raw_body"]
            asm_body = entry["body"]
            mat = spec.get("material")
            if mat is not None:
                try:
                    raw_body.material = mat
                except Exception as exc:
                    log(f"Material assign skipped on {{entry['label']}}: {{exc}}")
            app_obj = spec.get("appearance")
            if app_obj is not None:
                try:
                    raw_body.appearance = app_obj
                except Exception:
                    try:
                        asm_body.appearance = app_obj
                    except Exception as exc:
                        log(f"Appearance assign skipped on {{entry['label']}}: {{exc}}")

        adsk.doEvents()
        log(f"Classified {{len(entries)}} solids: roles={{role_counts}}, groups={{group_counts}}")

        # Collect rich per-body B-Rep & physical properties
        bodies_report = []
        total_mass_g = 0.0
        total_vol_cm3 = 0.0
        all_valid = True

        for idx, entry in enumerate(entries):
            raw_body = entry["raw_body"]
            asm_body = entry["body"]
            props = _get_physical_props_safe(asm_body) or _get_physical_props_safe(raw_body)
            bb = entry["bbox"]
            bb_dict = _bbox_to_dict_mm(bb) if bb is not None else None

            is_solid = bool(raw_body.isSolid)
            is_valid = bool(raw_body.isValid)
            if not is_valid:
                all_valid = False

            faces_count = int(raw_body.faces.count)
            edges_count = int(raw_body.edges.count)
            vertices_count = int(raw_body.vertices.count)

            vol_cm3 = float(entry["volume_cm3"])
            area_cm2 = None
            mass_g = None
            com_mm = None
            pmoi_kg_cm2 = None
            pmoi_g_mm2 = None
            density_g_cm3 = None

            if props is not None:
                try:
                    vol_cm3 = float(props.volume)
                except Exception:
                    pass
                try:
                    area_cm2 = float(props.area)
                except Exception:
                    pass
                try:
                    mass_g = float(props.mass) * KG_TO_G
                except Exception:
                    pass
                try:
                    density_g_cm3 = float(props.density) * 1000.0  # kg/cm^3 -> g/cm^3
                except Exception:
                    pass
                try:
                    com = props.centerOfMass
                    com_mm = [
                        round(com.x * CM_TO_MM, 4),
                        round(com.y * CM_TO_MM, 4),
                        round(com.z * CM_TO_MM, 4),
                    ]
                except Exception:
                    pass
                try:
                    ok_i, i1, i2, i3 = props.getPrincipalMomentsOfInertia()
                    if ok_i:
                        pmoi_kg_cm2 = [round(float(i1), 6), round(float(i2), 6), round(float(i3), 6)]
                        pmoi_g_mm2 = [
                            round(float(i1) * KGCM2_TO_GMM2, 2),
                            round(float(i2) * KGCM2_TO_GMM2, 2),
                            round(float(i3) * KGCM2_TO_GMM2, 2),
                        ]
                except Exception:
                    pass

            if area_cm2 is None:
                try:
                    area_cm2 = float(raw_body.area)
                except Exception:
                    area_cm2 = 0.0

            if mass_g is not None:
                total_mass_g += mass_g
            total_vol_cm3 += vol_cm3

            body_rec = {{
                "index": idx,
                "label": entry["label"],
                "role": entry["role"],
                "assembly_group": entry["assembly_group"],
                "classified_by": entry["classified_by"],
                "material": getattr(getattr(raw_body, "material", None), "name", None),
                "appearance": getattr(getattr(raw_body, "appearance", None), "name", None),
                "fusion_density_g_cm3": round(density_g_cm3, 4) if density_g_cm3 is not None else None,
                "isSolid": is_solid,
                "isValid": is_valid,
                "faces_count": faces_count,
                "edges_count": edges_count,
                "vertices_count": vertices_count,
                "volume_cm3": round(vol_cm3, 6),
                "volume_mm3": round(vol_cm3 * CM3_TO_MM3, 4),
                "surface_area_cm2": round(area_cm2, 4),
                "surface_area_mm2": round(area_cm2 * CM2_TO_MM2, 4),
                "bbox_min_mm": bb_dict["min_mm"] if bb_dict else None,
                "bbox_max_mm": bb_dict["max_mm"] if bb_dict else None,
                "bbox_size_mm": bb_dict["size_mm"] if bb_dict else None,
                "mass_g": round(mass_g, 4) if mass_g is not None else None,
                "center_of_mass_mm": com_mm,
                "principal_moments_of_inertia_kg_cm2": pmoi_kg_cm2,
                "principal_moments_of_inertia_g_mm2": pmoi_g_mm2,
            }}
            if entry["role"] == "plate":
                body_rec["mass_al6061_equiv_g"] = round(vol_cm3 * AL6061_DENSITY_G_CM3, 4)
                body_rec["mass_brass_847_equiv_g"] = round(vol_cm3 * BRASS_847_DENSITY_G_CM3, 4)
                body_rec["mass_brass_849_equiv_g"] = round(vol_cm3 * BRASS_849_DENSITY_G_CM3, 4)
            elif entry["role"] in ("top_case", "bottom_case"):
                body_rec["mass_al6061_2p70_equiv_g"] = round(vol_cm3 * AL6061_DENSITY_G_CM3, 4)

            bodies_report.append(body_rec)

        root_props = _get_physical_props_safe(root)
        asm_com_mm = None
        if root_props is not None:
            try:
                com = root_props.centerOfMass
                asm_com_mm = [
                    round(com.x * CM_TO_MM, 4),
                    round(com.y * CM_TO_MM, 4),
                    round(com.z * CM_TO_MM, 4),
                ]
            except Exception:
                pass

        report["brep_audit"] = {{
            "solid_count": len(bodies_report),
            "all_solids_valid": all_valid,
            "role_counts": role_counts,
            "group_counts": group_counts,
            "total_volume_cm3": round(total_vol_cm3, 6),
            "total_volume_mm3": round(total_vol_cm3 * CM3_TO_MM3, 4),
            "total_fusion_mass_g": round(total_mass_g, 4),
            "overall_bbox": _bbox_to_dict_mm(assembly_bb) if assembly_bb else None,
            "assembly_center_of_mass_mm": asm_com_mm,
            "bodies": bodies_report,
        }}
        log(f"B-Rep audit done: {{len(bodies_report)}} solids, all_valid={{all_valid}}, total_vol={{total_vol_cm3:.4f}} cm^3")

        # ------------------------------------------------------------------
        # 3. Dual Native Interference Analysis (Run A & Run B)
        # ------------------------------------------------------------------
        inter_a = _run_interference(design, entries, include_coincident=False)
        inter_b = _run_interference(design, entries, include_coincident=True)
        report["interference_analysis"] = {{
            "run_a_volumetric_only": inter_a,
            "run_b_with_coincident_faces": inter_b,
        }}
        log(
            f"Interference Run A: {{inter_a['interference_count']}} pairs ({{inter_a['total_volume_mm3']:.4f}} mm^3); "
            f"Run B: {{inter_b['interference_count']}} pairs (coinc={{inter_b.get('coincident_face_pairs_count', 0)}}, vol={{inter_b.get('volumetric_pairs_count', 0)}})"
        )

        # ------------------------------------------------------------------
        # 4. Native Fusion DFM Visual Inspection Suite -> renders/fusion360/cnc/dfm/
        # ------------------------------------------------------------------
        _hide_reference_folders(root)
        grid_off_res = _set_layout_grid_state(app, ui, False)
        report["viewport_grid_control"]["disable_result"] = grid_off_res
        grid_toggled_off = True
        log(f"Layout grid disable: {{grid_off_res}}")
        vp = app.activeViewport
        try:
            vp.visualStyle = adsk.core.VisualStyles.ShadedVisualStyle
        except Exception:
            pass

        min_pt = (assembly_bb.minPoint.x, assembly_bb.minPoint.y, assembly_bb.minPoint.z)
        max_pt = (assembly_bb.maxPoint.x, assembly_bb.maxPoint.y, assembly_bb.maxPoint.z)
        center = (
            0.5 * (min_pt[0] + max_pt[0]),
            0.5 * (min_pt[1] + max_pt[1]),
            0.5 * (min_pt[2] + max_pt[2]),
        )
        ext = (max_pt[0] - min_pt[0], max_pt[1] - min_pt[1], max_pt[2] - min_pt[2])
        diag = math.sqrt(ext[0] * ext[0] + ext[1] * ext[1] + ext[2] * ext[2])
        right = (1.0, 0.0, 0.0)
        back = (0.0, 1.0, 0.0) if up_idx == 2 else (0.0, 0.0, -1.0)
        up = (0.0, 0.0, 1.0) if up_idx == 2 else (0.0, 1.0, 0.0)
        width_cm = ext[0]
        depth_cm = ext[1] if up_idx == 2 else ext[2]
        height_cm = ext[2] if up_idx == 2 else ext[1]

        def _dir(rx, by, uz):
            return _vec_norm(
                _vec_add(_vec_add(_vec_scale(right, rx), _vec_scale(back, by)), _vec_scale(up, uz))
            )

        top_entry = next((e for e in entries if e["role"] == "top_case"), None)
        bot_entry = next((e for e in entries if e["role"] == "bottom_case"), None)

        dfm_results = []
        analyses = design.analyses
        try:
            analyses.isLightBulbOn = True
        except Exception:
            pass

        # DFM 01: Centerline YZ Section at X = 0
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_all_bodies_visible(root, entries, None)
            try:
                vp.fit()
                adsk.doEvents()
            except Exception:
                pass
            sec_in = analyses.sectionAnalyses.createInput(root.yZConstructionPlane, 0.0)
            sec_in.isHatchShown = True
            # Check yZConstructionPlane normal (+X): Fusion removes +normal side, so viewing from +X sees cut face
            yz_norm = root.yZConstructionPlane.geometry.normal
            if yz_norm.x < 0:
                sec_in.flip()
            sec = analyses.sectionAnalyses.add(sec_in)
            sec.name = "DFM_01_Centerline_YZ_X0"
            out_p = dfm_dir / "01_section_centerline_yz.png"
            spec_01 = {{
                "mode": "perspective",
                "target": (0.0, 0.6, -0.9),
                "direction": _dir(0.92, -0.28, 0.16),
                "up": up,
                "fov_deg": 26.0,
                "distance": 24.5,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_01, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "01_section_centerline_yz",
                "analysis_type": "sectionAnalyses",
                "parameters": {{"plane": "YZ (X=0.0 mm)", "offset_cm": 0.0, "isHatchShown": True}},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 01 captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "01_section_centerline_yz",
                "analysis_type": "sectionAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 01 error: {{exc}}")

        # DFM 02: XZ Section at Y = -51.625 mm (slices front plate tabs FL/FR M2.5 blind holes + front M3 counterbores + reveals WKL blockers right behind)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_all_bodies_visible(root, entries, None)
            xz_norm = root.xZConstructionPlane.geometry.normal
            target_y_cm = -5.1625  # Y = -51.625 mm (exact PLATE_TAB_HOLE_Y_FRONT)
            # Offset along normal so plane lands at Y = -5.1625 cm
            offset_cm = target_y_cm if xz_norm.y > 0 else -target_y_cm
            sec_in = analyses.sectionAnalyses.createInput(root.xZConstructionPlane, offset_cm)
            sec_in.isHatchShown = True
            # We want to view from -Y looking toward +Y, so cut away the -Y side (keep Y >= -5.1625)
            if xz_norm.y > 0:
                sec_in.flip()
            sec = analyses.sectionAnalyses.add(sec_in)
            sec.name = "DFM_02_WKL_Tab_Boss_XZ"
            out_p = dfm_dir / "02_section_wkl_tab_xz.png"
            spec_02 = {{
                "mode": "perspective",
                "target": (9.5, -4.6, -0.5),
                "direction": _dir(0.28, -0.90, 0.34),
                "up": up,
                "fov_deg": 28.0,
                "distance": 16.5,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_02, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "02_section_wkl_tab_xz",
                "analysis_type": "sectionAnalyses",
                "parameters": {{
                    "plane": "XZ (Y=-51.625 mm, front M2.5 tab seat & M3 counterbore, WKL blocker behind)",
                    "y_mm": -51.625,
                    "xz_plane_normal_y": round(float(xz_norm.y), 4),
                    "isHatchShown": True,
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 02 captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "02_section_wkl_tab_xz",
                "analysis_type": "sectionAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 02 error: {{exc}}")

        # DFM 06 (captured before per-body occurrence isolation so zebra never runs on a re-shown occurrence)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_all_bodies_visible(root, entries, None)
            zb_in = analyses.zebraAnalyses.createInput([top_entry["body"]])
            zb_in.isHighQuality = True
            zb_in.repeats = 14
            zb_in.opacity = 100
            zb = analyses.zebraAnalyses.add(zb_in)
            zb.name = "DFM_06_Zebra_TopCase_Bevel"
            out_p = dfm_dir / "06_zebra_top_bevel.png"
            spec_06 = {{
                "mode": "perspective",
                "target": (11.5, -4.5, 0.2),
                "direction": _dir(0.74, -0.82, 0.56),
                "up": up,
                "fov_deg": 26.0,
                "distance": 16.0,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_06, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "06_zebra_top_bevel",
                "analysis_type": "zebraAnalyses",
                "parameters": {{
                    "target_body": "top_case",
                    "isHighQuality": True,
                    "repeats": 14,
                    "opacity": 100,
                    "focus_features": "5.0 mm x 45 deg FLR chamfers & R10.0 mm front corners",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 06 captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "06_zebra_top_bevel",
                "analysis_type": "zebraAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 06 error: {{exc}}")

        # DFM 03: Accessibility Analysis on top_case cavity (-Z vertical 3-axis approach)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_all_bodies_visible(root, entries, {{"top_case"}})
            acc_in = analyses.accessibilityAnalyses.createInput([top_entry["body"]], root.zConstructionAxis)
            acc_in.directionMode = adsk.fusion.AccessibilityDirectionModes.FlippedAccessibilityDirectionMode
            acc_in.opacity = 100
            acc = analyses.accessibilityAnalyses.add(acc_in)
            acc.name = "DFM_03_Accessibility_TopCase_Cavity"
            out_p = dfm_dir / "03_accessibility_top_cavity.png"
            tbb = top_entry["bbox"]
            t_center = (
                0.5 * (tbb.minPoint.x + tbb.maxPoint.x),
                0.5 * (tbb.minPoint.y + tbb.maxPoint.y),
                0.5 * (tbb.minPoint.z + tbb.maxPoint.z),
            )
            spec_03 = {{
                "mode": "perspective",
                "target": t_center,
                "direction": _dir(0.62, -0.70, -0.78),
                "up": _dir(0.0, 0.72, -0.69),
                "fov_deg": 32.0,
                "distance": diag * 1.42,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_03, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "03_accessibility_top_cavity",
                "analysis_type": "accessibilityAnalyses",
                "parameters": {{
                    "target_body": "top_case",
                    "direction_entity": "zConstructionAxis",
                    "direction_mode": "FlippedAccessibilityDirectionMode (-Z tool approach into cavity)",
                    "opacity": 100,
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 03 captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "03_accessibility_top_cavity",
                "analysis_type": "accessibilityAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 03 error: {{exc}}")

        # DFM 04: Accessibility Analysis on bottom_case cavity (+Z vertical 3-axis approach)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_all_bodies_visible(root, entries, {{"bottom_case"}})
            acc_in = analyses.accessibilityAnalyses.createInput([bot_entry["body"]], root.zConstructionAxis)
            acc_in.directionMode = adsk.fusion.AccessibilityDirectionModes.OneAccessibilityDirectionMode
            acc_in.opacity = 100
            acc = analyses.accessibilityAnalyses.add(acc_in)
            acc.name = "DFM_04_Accessibility_BottomCase_Cavity"
            out_p = dfm_dir / "04_accessibility_bottom_cavity.png"
            bbb = bot_entry["bbox"]
            b_center = (
                0.5 * (bbb.minPoint.x + bbb.maxPoint.x),
                0.5 * (bbb.minPoint.y + bbb.maxPoint.y),
                0.5 * (bbb.minPoint.z + bbb.maxPoint.z),
            )
            spec_04 = {{
                "mode": "perspective",
                "target": b_center,
                "direction": _dir(0.62, 0.78, 0.78),
                "up": up,
                "fov_deg": 32.0,
                "distance": diag * 1.42,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_04, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "04_accessibility_bottom_cavity",
                "analysis_type": "accessibilityAnalyses",
                "parameters": {{
                    "target_body": "bottom_case",
                    "direction_entity": "zConstructionAxis",
                    "direction_mode": "OneAccessibilityDirectionMode (+Z vertical 3-axis tool approach)",
                    "opacity": 100,
                    "engineering_note": "7.5 deg rear trapezoidal USB-C bay & obround slot require indexed 3+1 / 7.5 deg angled vise Op 4 (shadowed/angled from vertical +Z).",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 04 captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "04_accessibility_bottom_cavity",
                "analysis_type": "accessibilityAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 04 error: {{exc}}")

        # DFM 05: Minimum Radius Analysis on isolated bottom_case cavity (R1.5 mm / O3 mm endmill, sharp edges hidden)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_all_bodies_visible(root, entries, {{"bottom_case"}})
            mr_in = analyses.minimumRadiusAnalyses.createInput([bot_entry["body"]])
            mr_in.maximumToolRadius = 0.50  # 5.0 mm max tool radius granularity
            mr_in.minimumRadius = 0.15      # 1.5 mm (O3.0 mm endmill)
            mr_in.opacity = 100
            mr_in.isSharpEdgesShown = False
            optimal_min_r_cm = None
            try:
                optimal_min_r_cm = float(mr_in.optimalMinimumRadius)
            except Exception:
                pass
            mr = analyses.minimumRadiusAnalyses.add(mr_in)
            try:
                mr.isSharpEdgesShown = False
            except Exception:
                pass
            mr.name = "DFM_05_MinRadius_R1p5_BottomCase"
            out_p = dfm_dir / "05_min_radius_cases.png"
            bbb = bot_entry["bbox"]
            b_center = (
                0.5 * (bbb.minPoint.x + bbb.maxPoint.x),
                0.5 * (bbb.minPoint.y + bbb.maxPoint.y),
                0.5 * (bbb.minPoint.z + bbb.maxPoint.z),
            )
            spec_05 = {{
                "mode": "perspective",
                "target": b_center,
                "direction": _dir(0.62, -0.72, 0.85),
                "up": up,
                "fov_deg": 30.0,
                "distance": diag * 1.38,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_05, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "05_min_radius_cases",
                "analysis_type": "minimumRadiusAnalyses",
                "parameters": {{
                    "target_bodies": ["bottom_case"],
                    "isolated_body": "bottom_case",
                    "minimumRadius_cm": 0.15,
                    "minimumRadius_mm": 1.5,
                    "tool_reference": "O3.0 mm endmill (R1.5 mm)",
                    "finisher_comparison_note": "Isolated bottom_case cavity with sharp-edge wireframe disabled (isSharpEdgesShown=False) so curved fillet compliance reads clearly: main cavity corners (R3.0 mm) and USB bay (R3.5 mm / R1.85 mm) pass O3.0 mm endmill (R1.5 mm); rear outer corners (R1.0 mm) and pill alignment pin tips (R1.0 mm) require O2.0 mm finisher (R1.0 mm).",
                    "maximumToolRadius_mm": 5.0,
                    "isSharpEdgesShown": False,
                    "optimalMinimumRadius_mm": round(optimal_min_r_cm * CM_TO_MM, 4) if optimal_min_r_cm is not None else None,
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 05 captured: ok={{ok}}, bytes={{sz}}, optimal_r={{optimal_min_r_cm}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "05_min_radius_cases",
                "analysis_type": "minimumRadiusAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 05 error: {{exc}}")

        dfm_results.sort(key=lambda item: item.get("name", ""))

        # CRITICAL: Remove ALL temporary analyses and restore full body visibility!
        cleared_cnt = _clear_all_analyses(design)
        _set_all_bodies_visible(root, entries, None)
        report["dfm_inspection"] = {{
            "analyses_cleared_after_capture": cleared_cnt,
            "analyses_lightbulb_off": not bool(design.analyses.isLightBulbOn),
            "items": dfm_results,
        }}
        log(f"Cleared {{cleared_cnt}} temporary DFM analyses; restored all 17 bodies visible.")

        # ------------------------------------------------------------------
        # 5. Native Fusion CAM (adsk.cam) 3-Axis CNC Setup Validation
        # ------------------------------------------------------------------
        cam_report = {{
            "workspace_activated": False,
            "cam_product_found": False,
            "setups": [],
            "billet_economics_al6061": [],
        }}
        # Analytical 6061-T6 raw billet metrics (+2.0 mm XY per side, +1.5 mm Z top/bottom)
        for role_key in ("top_case", "bottom_case", "plate"):
            b_rec = next((b for b in bodies_report if b["role"] == role_key), None)
            if b_rec and b_rec["bbox_size_mm"]:
                cam_report["billet_economics_al6061"].append(
                    _compute_billet_metrics(
                        role_key,
                        b_rec["bbox_size_mm"],
                        b_rec["volume_cm3"],
                        xy_per_side_mm=2.0,
                        z_top_mm=1.5,
                        z_bot_mm=1.5,
                    )
                )

        try:
            cam_ws = ui.workspaces.itemById("CAMEnvironment")
            if cam_ws is not None:
                cam_ws.activate()
                adsk.doEvents()
                cam_report["workspace_activated"] = True
            cam = adsk.cam.CAM.cast(imported_doc.products.itemByProductType("CAMProductType"))
            if cam is not None:
                cam_report["cam_product_found"] = True
                tilted_face, tilted_area = _find_tilted_bottom_face(bot_entry)
                usb_wall_face, usb_wall_area = _find_usb_wall_face(bot_entry)
                cam_report["detected_indexed_faces"] = {{
                    "bottom_7p5deg_plane_found": tilted_face is not None,
                    "bottom_7p5deg_plane_area_cm2": round(tilted_area, 4) if tilted_face else None,
                    "rear_usb_7p5deg_wall_found": usb_wall_face is not None,
                    "rear_usb_7p5deg_wall_area_cm2": round(usb_wall_area, 4) if usb_wall_face else None,
                }}

                setup_specs = [
                    {{
                        "name": "Setup1_TopCase_Exterior",
                        "description": "+Z WCS, 3-Axis top exterior contour, 5.0 mm x 45 deg FLR bevels, keywell opening",
                        "model_entry": top_entry,
                        "flip_z": False,
                        "indexed_face": None,
                    }},
                    {{
                        "name": "Setup2_TopCase_Cavity",
                        "description": "-Z WCS, 3-Axis underside pocket, plate tab seats, M2.5/M3 blind tap holes, alignment slots",
                        "model_entry": top_entry,
                        "flip_z": True,
                        "indexed_face": None,
                    }},
                    {{
                        "name": "Setup3_BottomCase_Cavity",
                        "description": "+Z/-Z WCS, 3-Axis stepped bottom cavity, pill pins, M3 thru/counterbores, 7.5 deg exterior rough/finish",
                        "model_entry": bot_entry,
                        "flip_z": True,
                        "indexed_face": None,
                    }},
                    {{
                        "name": "Setup4_BottomCase_USB_7p5deg",
                        "description": "7.5 deg indexed / angled vise orientation for rear trapezoidal USB-C bay, 1.5 mm port wall, obround slot & 4x M2 taps",
                        "model_entry": bot_entry,
                        "flip_z": False,
                        "indexed_face": usb_wall_face or tilted_face,
                    }},
                ]

                for sspec in setup_specs:
                    s_rec = {{
                        "name": sspec["name"],
                        "description": sspec["description"],
                        "created": False,
                        "param_notes": [],
                    }}
                    try:
                        s_in = cam.setups.createInput(adsk.cam.OperationTypes.MillingOperation)
                        s_in.name = sspec["name"]
                        try:
                            s_in.models = [sspec["model_entry"]["body"]]
                        except Exception:
                            if sspec["model_entry"]["occurrence"] is not None:
                                s_in.models = [sspec["model_entry"]["occurrence"]]
                            else:
                                s_in.models = [sspec["model_entry"]["raw_body"]]
                        s_in.stockMode = adsk.cam.SetupStockModes.RelativeBoxStock

                        # Configure stock offsets (+2.0 mm XY sides, +1.5 mm Z top/bottom)
                        for pname, expr in (
                            ("job_stockOffsetMode", "'simple'"),
                            ("job_stockOffsetSides", "2.0 mm"),
                            ("job_stockOffsetTop", "1.5 mm"),
                            ("job_stockOffsetBottom", "1.5 mm"),
                        ):
                            ok_p, note_p = _set_cam_param_safe(s_in.parameters, pname, expr)
                            s_rec["param_notes"].append(note_p)

                        if sspec["flip_z"] and sspec["indexed_face"] is None:
                            try:
                                # modelOrientation locks WCS to +Z; switch to axesZX on XY plane + flipZ=True for real -Z WCS
                                ok_m, note_m = _set_cam_param_safe(s_in.parameters, "wcs_orientation_mode", "'axesZX'")
                                s_rec["param_notes"].append(note_m)
                                z_p = s_in.parameters.itemByName("wcs_orientation_axisZ")
                                if z_p is not None:
                                    cad_val = adsk.cam.CadObjectParameterValue.cast(z_p.value)
                                    if cad_val is not None:
                                        cad_val.value = [root.xYConstructionPlane]
                                        s_rec["param_notes"].append("wcs_orientation_axisZ=root.xYConstructionPlane")
                                ok_p, note_p = _set_cam_param_safe(s_in.parameters, "wcs_orientation_flipZ", True)
                                s_rec["param_notes"].append(note_p)
                            except Exception as exc_fz:
                                s_rec["param_notes"].append(f"flipZ_note: {{exc_fz}}")

                        if sspec["indexed_face"] is not None:
                            try:
                                mode_p = s_in.parameters.itemByName("wcs_orientation_mode")
                                if mode_p is not None:
                                    mode_p.expression = "'axesZX'"
                                z_p = s_in.parameters.itemByName("wcs_orientation_axisZ")
                                if z_p is not None and hasattr(z_p.value, "value"):
                                    cad_val = adsk.cam.CadObjectParameterValue.cast(z_p.value)
                                    if cad_val is not None:
                                        cad_val.value = [sspec["indexed_face"]]
                                        s_rec["param_notes"].append("wcs_orientation_axisZ=7.5deg_planar_face")
                            except Exception as exc_idx:
                                s_rec["param_notes"].append(f"indexed_wcs_note: {{exc_idx}}")

                        setup_obj = cam.setups.add(s_in)
                        adsk.doEvents()
                        if sspec["flip_z"] and sspec["indexed_face"] is None:
                            # Explicitly confirm flipZ on the created Setup object too
                            ok_post, note_post = _set_cam_param_safe(setup_obj.parameters, "wcs_orientation_flipZ", True)
                            s_rec["param_notes"].append(f"post_add_{{note_post}}")
                            adsk.doEvents()
                        s_rec["created"] = True
                        s_rec["setup_name_actual"] = setup_obj.name
                        s_rec["operation_type"] = str(setup_obj.operationType)
                        s_rec["fusion_stock_params"] = _read_cam_stock_box_mm(setup_obj)
                        try:
                            wcs_m = setup_obj.workCoordinateSystem
                            arr = wcs_m.asArray()
                            s_rec["wcs_matrix_4x4"] = [round(float(x), 5) for x in arr]
                            s_rec["wcs_z_axis"] = [round(float(arr[2]), 5), round(float(arr[6]), 5), round(float(arr[10]), 5)]
                        except Exception as exc_w:
                            s_rec["wcs_matrix_note"] = str(exc_w)
                        log(f"CAM Setup created: {{setup_obj.name}}")
                    except Exception as exc_s:
                        s_rec["error"] = str(exc_s)
                        log(f"CAM Setup {{sspec['name']}} error: {{exc_s}}")
                    cam_report["setups"].append(s_rec)
                cam_report["total_setups_created"] = int(cam.setups.count)
            else:
                cam_report["error"] = "CAMProductType product not found on active document."
        except Exception as exc_cam:
            cam_report["error"] = str(exc_cam)
            log(f"CAM workspace error: {{exc_cam}}")

        report["cam_validation"] = cam_report

        # ------------------------------------------------------------------
        # 6. Switch back to Design workspace, Export .f3d & Capture 5 Shaded Views
        # ------------------------------------------------------------------
        design_ws = ui.workspaces.itemById("FusionSolidEnvironment")
        if design_ws is not None:
            design_ws.activate()
            adsk.doEvents()

        design = adsk.fusion.Design.cast(imported_doc.products.itemByProductType("DesignProductType"))
        root = design.rootComponent
        _clear_all_analyses(design)
        _hide_reference_folders(root)
        _set_all_bodies_visible(root, entries, None)
        adsk.doEvents()

        # Export .f3d archive with materials, appearances, and CAM setups
        f3d_rec = {{"path": str(f3d_path), "success": False, "size_bytes": 0}}
        try:
            export_mgr = design.exportManager
            f3d_opts = export_mgr.createFusionArchiveExportOptions(str(f3d_path))
            export_mgr.execute(f3d_opts)
            adsk.doEvents()
            f3d_rec["success"] = f3d_path.exists()
            f3d_rec["size_bytes"] = f3d_path.stat().st_size if f3d_path.exists() else 0
            log(f"Exported .f3d archive: {{f3d_rec['size_bytes']}} bytes")
        except Exception as exc_f3d:
            f3d_rec["error"] = str(exc_f3d)
            log(f".f3d export error: {{exc_f3d}}")
        report["f3d_archive"] = f3d_rec

        # Ensure layout grid remains OFF after returning from Manufacture workspace
        _set_layout_grid_state(app, ui, False)
        adsk.doEvents()

        # 5 Shaded Studio Views (1600x1000)
        vp = app.activeViewport
        try:
            vp.visualStyle = adsk.core.VisualStyles.ShadedVisualStyle
        except Exception:
            pass

        rear_usb_target = (0.0, 6.2, -1.6)

        studio_views = [
            {{
                "name": "01_hero_iso",
                "mode": "perspective",
                "target": center,
                "direction": _dir(0.76, -0.94, 0.66),
                "up": up,
                "fov_deg": 32.0,
                "distance": diag * 1.48,
                "raytrace": True,
            }},
            {{
                "name": "02_bottom_iso",
                "mode": "perspective",
                "target": center,
                "direction": _dir(0.66, 0.86, -0.68),
                "up": up,
                "fov_deg": 32.0,
                "distance": diag * 1.45,
                "raytrace": True,
            }},
            {{
                "name": "03_side_profile",
                "mode": "orthographic",
                "target": center,
                "direction": right,
                "up": up,
                "distance": 40.0,
                "extents_w": 17.6,
                "extents_h": 11.0,
                "raytrace": False,
            }},
            {{
                "name": "04_rear_usb_bay",
                "mode": "perspective",
                "target": rear_usb_target,
                "direction": _dir(0.22, 1.00, 0.08),
                "up": up,
                "fov_deg": 28.0,
                "distance": 10.5,
                "raytrace": True,
            }},
            {{
                "name": "05_top_plan",
                "mode": "orthographic",
                "target": center,
                "direction": up,
                "up": back,
                "distance": 40.0,
                "extents_w": 36.0,
                "extents_h": 22.5,
                "raytrace": False,
            }},
        ]

        shaded_results = []
        saved_cameras = {{}}
        for vspec in studio_views:
            out_p = render_dir / f"{{vspec['name']}}.png"
            try:
                ok, sz, cam = _capture_viewport(vp, vspec, out_p, 1600, 1000, ui=ui)
                saved_cameras[vspec["name"]] = vspec
                shaded_results.append({{
                    "view": vspec["name"],
                    "mode": vspec["mode"],
                    "requested_resolution": "1600x1000",
                    "resolution": "1600x1000",
                    "path": str(out_p),
                    "success": ok,
                    "size_bytes": sz,
                }})
                log(f"Shaded view {{vspec['name']}}: ok={{ok}}, bytes={{sz}}")
            except Exception as exc_v:
                shaded_results.append({{
                    "view": vspec["name"],
                    "mode": vspec["mode"],
                    "resolution": "1600x1000",
                    "path": str(out_p),
                    "success": False,
                    "error": str(exc_v),
                }})
                log(f"Shaded view {{vspec['name']}} error: {{exc_v}}")

        report["shaded_renders"] = shaded_results

        # ------------------------------------------------------------------
        # 7. Render Workspace & 3 Local Raytraced Studio Renders (1280x800)
        # ------------------------------------------------------------------
        raytrace_report = {{
            "render_workspace_activated": False,
            "scene_settings": {{}},
            "available_environments": [],
            "renders": [],
        }}
        try:
            rm = design.renderManager
            rm.activateRenderWorkspace()
            adsk.doEvents()
            raytrace_report["render_workspace_activated"] = bool(rm.isRenderWorkspaceActive)

            ss = rm.sceneSettings
            envs = rm.renderEnvironments
            env_names = []
            chosen_env = None
            preferred_env_tokens = ("soft light", "photobooth", "warm light", "cool light")
            for idx in range(envs.count):
                e = envs.item(idx)
                env_names.append(e.name)
            raytrace_report["available_environments"] = env_names

            for tok in preferred_env_tokens:
                for idx in range(envs.count):
                    e = envs.item(idx)
                    if tok in e.name.lower():
                        chosen_env = e
                        break
                if chosen_env is not None:
                    break

            if chosen_env is not None:
                try:
                    ss.backgroundEnvironment = chosen_env
                    raytrace_report["scene_settings"]["environment"] = chosen_env.name
                except Exception as exc_env:
                    raytrace_report["scene_settings"]["environment_error"] = str(exc_env)

            for prop_name, prop_val in (
                ("brightness", 1050.0),
                ("isGroundDisplayed", True),
                ("isGroundFlattened", True),
                ("isGroundReflections", False),
                ("cameraFocalLength", 65.0),
            ):
                try:
                    setattr(ss, prop_name, prop_val)
                    raytrace_report["scene_settings"][prop_name] = getattr(ss, prop_name)
                except Exception as exc_sp:
                    raytrace_report["scene_settings"][f"{{prop_name}}_error"] = str(exc_sp)

            rendering = rm.rendering
            rendering.resolutionWidth = 1280
            rendering.resolutionHeight = 800
            rendering.renderQuality = 60
            rendering.isBackgroundTransparent = False
            raytrace_report["scene_settings"]["rendering_width_requested"] = int(rendering.resolutionWidth)
            raytrace_report["scene_settings"]["rendering_height_requested"] = int(rendering.resolutionHeight)

            state_names = {{
                int(adsk.fusion.LocalRenderStates.QueuedLocalRenderState): "QueuedLocalRenderState",
                int(adsk.fusion.LocalRenderStates.ProcessingLocalRenderState): "ProcessingLocalRenderState",
                int(adsk.fusion.LocalRenderStates.FinishedLocalRenderState): "FinishedLocalRenderState",
                int(adsk.fusion.LocalRenderStates.FailedLocalRenderState): "FailedLocalRenderState",
            }}

            for vspec in studio_views:
                if not vspec.get("raytrace"):
                    continue
                out_p = render_dir / f"{{vspec['name']}}_raytraced.png"
                r_rec = {{
                    "view": vspec["name"],
                    "requested_resolution": "1280x800",
                    "resolution": "1280x800",
                    "quality": 60,
                    "path": str(out_p),
                    "success": False,
                }}
                t0 = time.time()
                try:
                    vp = app.activeViewport
                    cam = _apply_camera(vp, vspec)
                    future = rendering.startLocalRender(str(out_p), cam)
                    deadline = t0 + 180.0
                    last_state = int(future.renderState)
                    last_progress = float(getattr(future, "progress", 0.0))
                    while time.time() < deadline:
                        adsk.doEvents()
                        last_state = int(future.renderState)
                        try:
                            last_progress = float(future.progress)
                        except Exception:
                            pass
                        if last_state in (
                            int(adsk.fusion.LocalRenderStates.FinishedLocalRenderState),
                            int(adsk.fusion.LocalRenderStates.FailedLocalRenderState),
                        ):
                            break
                        time.sleep(1.0)

                    elapsed = round(time.time() - t0, 2)
                    # Wait briefly for file flush if Finished
                    if last_state == int(adsk.fusion.LocalRenderStates.FinishedLocalRenderState):
                        for _ in range(10):
                            if out_p.exists() and out_p.stat().st_size > 0:
                                break
                            time.sleep(0.25)
                    sz = out_p.stat().st_size if out_p.exists() else 0
                    r_rec["render_state"] = state_names.get(last_state, str(last_state))
                    r_rec["progress"] = round(last_progress, 2)
                    r_rec["elapsed_s"] = elapsed
                    r_rec["size_bytes"] = sz
                    r_rec["success"] = (
                        last_state == int(adsk.fusion.LocalRenderStates.FinishedLocalRenderState)
                        and sz > 10240
                    )
                    log(
                        f"Raytrace {{vspec['name']}}: state={{r_rec['render_state']}}, "
                        f"elapsed={{elapsed}}s, bytes={{sz}}"
                    )
                except Exception as exc_rt:
                    r_rec["elapsed_s"] = round(time.time() - t0, 2)
                    r_rec["error"] = str(exc_rt)
                    log(f"Raytrace {{vspec['name']}} error: {{exc_rt}}")
                raytrace_report["renders"].append(r_rec)
        except Exception as exc_rm:
            raytrace_report["error"] = str(exc_rm)
            log(f"Render workspace error: {{exc_rm}}")

        report["raytraced_renders"] = raytrace_report
        report["status"] = "ok"

    except Exception as exc:
        report["status"] = "error"
        report["error"] = str(exc)
        report["traceback"] = traceback.format_exc()
        log(f"FATAL: {{exc}}")
    finally:
        # ------------------------------------------------------------------
        # 8. Mandatory Safety Cleanup: Restore Grid & Close ONLY imported CNC doc
        # ------------------------------------------------------------------
        closed_ok = False
        close_error = None
        if imported_doc is not None:
            try:
                design_ws = ui.workspaces.itemById("FusionSolidEnvironment")
                if design_ws is not None:
                    design_ws.activate()
                    adsk.doEvents()
            except Exception:
                pass
            if grid_toggled_off and orig_grid_on is not None:
                try:
                    report["viewport_grid_control"]["restore_result"] = _set_layout_grid_state(
                        app, ui, orig_grid_on
                    )
                except Exception as exc_gr:
                    report["viewport_grid_control"]["restore_error"] = str(exc_gr)
            try:
                closed_ok = bool(imported_doc.close(False))
                adsk.doEvents()
            except Exception as exc_c:
                close_error = str(exc_c)

        # Verify no extra documents left open beyond pre-existing snapshot
        post_docs = _snapshot_documents(app)
        pre_sig = [(d["name"], d["isModified"]) for d in pre_docs]
        post_sig = [(d["name"], d["isModified"]) for d in post_docs]
        report["document_safety"]["imported_doc_closed"] = closed_ok
        report["document_safety"]["close_error"] = close_error
        report["document_safety"]["post_existing_docs"] = post_docs
        report["document_safety"]["post_existing_count"] = len(post_docs)
        report["document_safety"]["pre_existing_docs_intact"] = (pre_sig == post_sig)
        report["total_fusion_elapsed_s"] = round(time.time() - t_start, 2)

    print(RESULT_MARKER_START)
    print(json.dumps(report, indent=2))
    print(RESULT_MARKER_END)
'''


def _compare_vs_baseline(fusion_report: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, Any]:
    """Cross-kernel comparison between Autodesk ASM (Fusion) and OCCT (CadQuery)."""
    cnc_base = baseline["variants"]["cnc"]
    brep = fusion_report.get("brep_audit", {})
    bodies = brep.get("bodies", [])

    def _delta_bbox(f_bb: Dict[str, Any] | None, b_bb: Dict[str, Any]) -> Dict[str, Any]:
        if not f_bb:
            return {"error": "missing_fusion_bbox"}
        return {
            "delta_min_mm": [round(f_bb["min_mm"][i] - b_bb["min_mm"][i], 4) for i in range(3)],
            "delta_max_mm": [round(f_bb["max_mm"][i] - b_bb["max_mm"][i], 4) for i in range(3)],
            "delta_size_mm": [round(f_bb["size_mm"][i] - b_bb["size_mm"][i], 4) for i in range(3)],
            "max_abs_delta_bbox_mm": round(
                max(
                    max(abs(f_bb["min_mm"][i] - b_bb["min_mm"][i]) for i in range(3)),
                    max(abs(f_bb["max_mm"][i] - b_bb["max_mm"][i]) for i in range(3)),
                ),
                4,
            ),
        }

    def _union_bbox_dict(group_bodies: List[Dict[str, Any]]) -> Dict[str, Any] | None:
        valid = [b for b in group_bodies if b.get("bbox_min_mm") and b.get("bbox_max_mm")]
        if not valid:
            return None
        mn = [min(b["bbox_min_mm"][i] for b in valid) for i in range(3)]
        mx = [max(b["bbox_max_mm"][i] for b in valid) for i in range(3)]
        return {
            "min_mm": [round(x, 4) for x in mn],
            "max_mm": [round(x, 4) for x in mx],
            "size_mm": [round(mx[i] - mn[i], 4) for i in range(3)],
        }

    comparisons: Dict[str, Any] = {}
    max_abs_vol_pct = 0.0
    flags: List[str] = []

    # 1. Primary 3 parts: top_case, bottom_case, plate
    for part_key in ("top_case", "bottom_case", "plate"):
        b_part = cnc_base["parts"][part_key]
        f_part = next((b for b in bodies if b["assembly_group"] == part_key), None)
        if f_part is None:
            comparisons[part_key] = {"status": "missing_in_fusion"}
            flags.append(f"Missing part in Fusion: {part_key}")
            continue
        f_vol = float(f_part["volume_mm3"])
        b_vol = float(b_part["volume_mm3"])
        d_vol = f_vol - b_vol
        d_pct = (d_vol / b_vol * 100.0) if b_vol else 0.0
        max_abs_vol_pct = max(max_abs_vol_pct, abs(d_pct))
        if abs(d_pct) > 0.5:
            flags.append(f"{part_key} |delta_volume_pct|={abs(d_pct):.4f}% > 0.5%")
        f_bb = {
            "min_mm": f_part["bbox_min_mm"],
            "max_mm": f_part["bbox_max_mm"],
            "size_mm": f_part["bbox_size_mm"],
        }
        rec: Dict[str, Any] = {
            "fusion_volume_mm3": round(f_vol, 4),
            "cadquery_volume_mm3": round(b_vol, 4),
            "delta_volume_mm3": round(d_vol, 4),
            "delta_volume_pct": round(d_pct, 6),
            "fusion_area_mm2": f_part["surface_area_mm2"],
            "cadquery_area_mm2": b_part["area_mm2"],
            "delta_area_mm2": round(float(f_part["surface_area_mm2"]) - float(b_part["area_mm2"]), 4),
            "bbox_comparison": _delta_bbox(f_bb, b_part["bbox"]),
            "fusion_native_mass_g": f_part["mass_g"],
            "cadquery_mass_al6061_g": b_part["mass_al6061_g"],
        }
        if part_key == "plate":
            rec["fusion_al6061_equiv_mass_g"] = f_part.get("mass_al6061_equiv_g")
            rec["fusion_brass_847_equiv_mass_g"] = f_part.get("mass_brass_847_equiv_g")
            rec["cadquery_mass_brass_847_g"] = b_part["mass_brass_847_g"]
        else:
            rec["fusion_al6061_2p70_equiv_mass_g"] = f_part.get("mass_al6061_2p70_equiv_g")
        comparisons[part_key] = rec

    # 2. Reference sub-assemblies: udb_c3_mounted & waffling60_envelope
    for grp_key in ("udb_c3_mounted", "waffling60_envelope"):
        b_grp = cnc_base["reference_assemblies"][grp_key]
        f_grp_bodies = [b for b in bodies if b["assembly_group"] == grp_key]
        f_vol = sum(float(b["volume_mm3"]) for b in f_grp_bodies)
        b_vol = float(b_grp["total_volume_mm3"])
        d_vol = f_vol - b_vol
        d_pct = (d_vol / b_vol * 100.0) if b_vol else 0.0
        max_abs_vol_pct = max(max_abs_vol_pct, abs(d_pct))
        if abs(d_pct) > 0.5:
            flags.append(f"{grp_key} |delta_volume_pct|={abs(d_pct):.4f}% > 0.5%")
        comparisons[grp_key] = {
            "fusion_solid_count": len(f_grp_bodies),
            "cadquery_solid_count": b_grp["solid_count"],
            "fusion_volume_mm3": round(f_vol, 4),
            "cadquery_volume_mm3": round(b_vol, 4),
            "delta_volume_mm3": round(d_vol, 4),
            "delta_volume_pct": round(d_pct, 6),
            "bbox_comparison": _delta_bbox(_union_bbox_dict(f_grp_bodies), b_grp["overall_bbox"]),
        }

    # 3. Overall assembly & Kit mass verification
    f_total_vol = float(brep.get("total_volume_mm3", 0.0))
    b_total_vol = float(cnc_base["total_assembly_geometry_volume_mm3"])
    d_tot_vol = f_total_vol - b_total_vol
    d_tot_pct = (d_tot_vol / b_total_vol * 100.0) if b_total_vol else 0.0
    max_abs_vol_pct = max(max_abs_vol_pct, abs(d_tot_pct))

    top_b = next((b for b in bodies if b["assembly_group"] == "top_case"), None)
    bot_b = next((b for b in bodies if b["assembly_group"] == "bottom_case"), None)
    plt_b = next((b for b in bodies if b["assembly_group"] == "plate"), None)

    kit_mass = {}
    if top_b and bot_b and plt_b:
        al_shells_2p70 = (top_b["volume_cm3"] + bot_b["volume_cm3"]) * 2.70
        al_kit_2p70 = al_shells_2p70 + plt_b["volume_cm3"] * 2.70
        brass_kit_847 = al_shells_2p70 + plt_b["volume_cm3"] * 8.47
        fusion_native_3part = (top_b["mass_g"] or 0.0) + (bot_b["mass_g"] or 0.0) + (plt_b["mass_g"] or 0.0)
        kit_mass = {
            "cnc_shells_al6061_2p70_g": round(al_shells_2p70, 4),
            "cadquery_shells_al6061_g": cnc_base["totals"]["cnc_shells_only_top_plus_bottom"]["mass_al6061_g"],
            "cnc_full_al6061_kit_2p70_g": round(al_kit_2p70, 4),
            "cadquery_full_al6061_kit_g": cnc_base["totals"]["cnc_aluminum_top_bottom_plate"]["mass_al6061_g"],
            "delta_al6061_kit_g": round(
                al_kit_2p70 - cnc_base["totals"]["cnc_aluminum_top_bottom_plate"]["mass_al6061_g"], 4
            ),
            "cnc_al_shells_brass_plate_847_g": round(brass_kit_847, 4),
            "cadquery_al_shells_brass_plate_847_g": cnc_base["totals"]["cnc_al_shells_with_brass_plate"]["mass_brass_847_g"],
            "delta_brass_kit_847_g": round(
                brass_kit_847 - cnc_base["totals"]["cnc_al_shells_with_brass_plate"]["mass_brass_847_g"], 4
            ),
            "fusion_native_library_3part_mass_g": round(fusion_native_3part, 4),
            "note": "Fusion built-in Aluminum 6061 (2.70 g/cm^3) and Brass (8.49 g/cm^3) densities tracked alongside exact 2.70 / 8.47 g/cm^3 reference densities.",
        }

    invalid_solids = [b["label"] for b in bodies if not b.get("isValid", False)]
    if invalid_solids:
        flags.append(f"Invalid B-Rep solids: {invalid_solids}")
    if brep.get("solid_count") != cnc_base["expected_total_solid_count"]:
        flags.append(
            f"Solid count mismatch: Fusion={brep.get('solid_count')} vs expected={cnc_base['expected_total_solid_count']}"
        )

    return {
        "expected_solid_count": cnc_base["expected_total_solid_count"],
        "fusion_solid_count": brep.get("solid_count"),
        "solid_count_match": brep.get("solid_count") == cnc_base["expected_total_solid_count"],
        "all_solids_valid": bool(brep.get("all_solids_valid", False)),
        "max_abs_delta_volume_pct": round(max_abs_vol_pct, 6),
        "tolerance_volume_pct": 0.5,
        "overall_assembly": {
            "fusion_volume_mm3": round(f_total_vol, 4),
            "cadquery_volume_mm3": round(b_total_vol, 4),
            "delta_volume_mm3": round(d_tot_vol, 4),
            "delta_volume_pct": round(d_tot_pct, 6),
            "bbox_comparison": _delta_bbox(brep.get("overall_bbox"), cnc_base["overall_assembly_bbox"]),
        },
        "parts_and_groups": comparisons,
        "kit_mass_verification": kit_mass,
        "flags": flags,
        "cross_kernel_pass": (len(flags) == 0 and max_abs_vol_pct <= 0.5),
    }


def _extract_json_from_output(text: str) -> Dict[str, Any]:
    start_idx = text.find(RESULT_MARKER_START)
    end_idx = text.find(RESULT_MARKER_END)
    if start_idx == -1 or end_idx == -1 or end_idx <= start_idx:
        raise ValueError(f"Could not locate JSON markers in Fusion script output:\n{text[:1500]}")
    payload_str = text[start_idx + len(RESULT_MARKER_START) : end_idx].strip()
    return json.loads(payload_str)


def _read_png_dimensions(path: Path) -> Tuple[int, int] | None:
    """Parse exact (width, height) directly from a PNG file's IHDR header."""
    if not path.is_file():
        return None
    try:
        with path.open("rb") as fh:
            hdr = fh.read(24)
        if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n" and hdr[12:16] == b"IHDR":
            w, h = struct.unpack(">II", hdr[16:24])
            return int(w), int(h)
    except Exception:
        pass
    return None


def _analyze_png_pixels(path: Path) -> Dict[str, Any]:
    """Measure near-white (>=253), near-black (<=2), and mean luma on a PNG."""
    if not path.is_file():
        return {"error": "file_not_found"}
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as img:
            rgb = img.convert("RGB")
            w, h = rgb.size
            data = rgb.tobytes()
            total = w * h
            near_white = 0
            near_black = 0
            luma_sum = 0.0
            mv = memoryview(data)
            for i in range(0, len(mv), 3):
                r = mv[i]
                g = mv[i + 1]
                b = mv[i + 2]
                if r >= 253 and g >= 253 and b >= 253:
                    near_white += 1
                elif r <= 2 and g <= 2 and b <= 2:
                    near_black += 1
                luma_sum += 0.2126 * r + 0.7152 * g + 0.0722 * b
            return {
                "width": w,
                "height": h,
                "total_pixels": total,
                "near_white_pct_ge_253": round(near_white / total * 100.0, 3) if total else 0.0,
                "near_black_pct_le_2": round(near_black / total * 100.0, 3) if total else 0.0,
                "mean_luma": round(luma_sum / total, 2) if total else 0.0,
                "decoder": "PIL",
            }
    except Exception:
        pass

    # Pure-stdlib PNG fallback (supports 8-bit RGB/RGBA non-interlaced PNGs)
    try:
        raw = path.read_bytes()
        if raw[:8] != b"\x89PNG\r\n\x1a\n":
            return {"error": "invalid_png_signature"}
        pos = 8
        w = h = bit_depth = color_type = 0
        idat_chunks = []
        while pos + 8 <= len(raw):
            length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
            cdata = raw[pos + 8 : pos + 8 + length]
            pos += 12 + length
            if ctype == b"IHDR":
                w, h, bit_depth, color_type = struct.unpack(">IIBB", cdata[:10])
            elif ctype == b"IDAT":
                idat_chunks.append(cdata)
            elif ctype == b"IEND":
                break
        if bit_depth != 8 or color_type not in (2, 6):
            return {"width": w, "height": h, "error": f"unsupported_png_format({bit_depth},{color_type})"}
        bpp = 3 if color_type == 2 else 4
        stride = w * bpp
        decomp = zlib.decompress(b"".join(idat_chunks))
        prev = bytearray(stride)
        near_white = 0
        near_black = 0
        luma_sum = 0.0
        idx = 0
        for _row in range(h):
            ftype = decomp[idx]
            idx += 1
            cur = bytearray(decomp[idx : idx + stride])
            idx += stride
            if ftype == 1:
                for i in range(bpp, stride):
                    cur[i] = (cur[i] + cur[i - bpp]) & 0xFF
            elif ftype == 2:
                for i in range(stride):
                    cur[i] = (cur[i] + prev[i]) & 0xFF
            elif ftype == 3:
                for i in range(stride):
                    a = cur[i - bpp] if i >= bpp else 0
                    cur[i] = (cur[i] + ((a + prev[i]) >> 1)) & 0xFF
            elif ftype == 4:
                for i in range(stride):
                    a = cur[i - bpp] if i >= bpp else 0
                    b = prev[i]
                    c = prev[i - bpp] if i >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    cur[i] = (cur[i] + pr) & 0xFF
            for i in range(0, stride, bpp):
                r, g, b = cur[i], cur[i + 1], cur[i + 2]
                if r >= 253 and g >= 253 and b >= 253:
                    near_white += 1
                elif r <= 2 and g <= 2 and b <= 2:
                    near_black += 1
                luma_sum += 0.2126 * r + 0.7152 * g + 0.0722 * b
            prev = cur
        total = w * h
        return {
            "width": w,
            "height": h,
            "total_pixels": total,
            "near_white_pct_ge_253": round(near_white / total * 100.0, 3) if total else 0.0,
            "near_black_pct_le_2": round(near_black / total * 100.0, 3) if total else 0.0,
            "mean_luma": round(luma_sum / total, 2) if total else 0.0,
            "decoder": "stdlib_zlib",
        }
    except Exception as exc:
        return {"error": str(exc)}


def _enrich_image_metadata(fusion_report: Dict[str, Any]) -> None:
    """Populate exact PNG IHDR dimensions on all DFM, shaded, and raytraced entries + pixel audit."""
    for item in fusion_report.get("dfm_inspection", {}).get("items", []):
        p_str = item.get("path")
        if not p_str:
            continue
        dims = _read_png_dimensions(Path(p_str))
        if dims:
            dim_str = f"{dims[0]}x{dims[1]}"
            item["actual_dimensions_px"] = dim_str
            item["resolution"] = dim_str

    for item in fusion_report.get("shaded_renders", []):
        p_str = item.get("path")
        if not p_str:
            continue
        dims = _read_png_dimensions(Path(p_str))
        if dims:
            dim_str = f"{dims[0]}x{dims[1]}"
            item["actual_dimensions_px"] = dim_str
            item["resolution"] = dim_str

    for item in fusion_report.get("raytraced_renders", {}).get("renders", []):
        p_str = item.get("path")
        if not p_str:
            continue
        p = Path(p_str)
        dims = _read_png_dimensions(p)
        if dims:
            dim_str = f"{dims[0]}x{dims[1]}"
            item["actual_dimensions_px"] = dim_str
            item["resolution"] = dim_str
        if p.is_file() and p.stat().st_size > 0:
            item["pixel_audit"] = _analyze_png_pixels(p)


def _verify_artifacts() -> Dict[str, Any]:
    expected_pngs = [
        DFM_DIR / "01_section_centerline_yz.png",
        DFM_DIR / "02_section_wkl_tab_xz.png",
        DFM_DIR / "03_accessibility_top_cavity.png",
        DFM_DIR / "04_accessibility_bottom_cavity.png",
        DFM_DIR / "05_min_radius_cases.png",
        DFM_DIR / "06_zebra_top_bevel.png",
        RENDER_DIR / "01_hero_iso.png",
        RENDER_DIR / "02_bottom_iso.png",
        RENDER_DIR / "03_side_profile.png",
        RENDER_DIR / "04_rear_usb_bay.png",
        RENDER_DIR / "05_top_plan.png",
        RENDER_DIR / "01_hero_iso_raytraced.png",
        RENDER_DIR / "02_bottom_iso_raytraced.png",
        RENDER_DIR / "04_rear_usb_bay_raytraced.png",
    ]
    files = []
    all_pngs_gt_10kb = True
    for p in expected_pngs:
        exists = p.exists()
        sz = p.stat().st_size if exists else 0
        dims = _read_png_dimensions(p) if exists else None
        dim_str = f"{dims[0]}x{dims[1]}" if dims else None
        ok_sz = exists and sz > 10240
        if not ok_sz:
            all_pngs_gt_10kb = False
        files.append({
            "path": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "exists": exists,
            "size_bytes": sz,
            "actual_dimensions_px": dim_str,
            "gt_10kb": ok_sz,
        })
    f3d_exists = F3D_PATH.exists()
    f3d_sz = F3D_PATH.stat().st_size if f3d_exists else 0
    return {
        "png_files": files,
        "all_pngs_gt_10kb": all_pngs_gt_10kb,
        "f3d_archive": {
            "path": str(F3D_PATH.relative_to(REPO_ROOT)).replace("\\", "/"),
            "exists": f3d_exists,
            "size_bytes": f3d_sz,
        },
    }


def main() -> int:
    if not STEP_PATH.is_file():
        print(f"ERROR: STEP file not found: {STEP_PATH}", file=sys.stderr)
        return 1
    if not BASELINE_PATH.is_file():
        print(f"ERROR: Baseline JSON not found: {BASELINE_PATH}", file=sys.stderr)
        return 1

    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    DFM_DIR.mkdir(parents=True, exist_ok=True)

    config = {
        "step_path": str(STEP_PATH),
        "render_dir": str(RENDER_DIR),
        "dfm_dir": str(DFM_DIR),
        "f3d_path": str(F3D_PATH),
    }
    fusion_script = _build_fusion_script(config)

    print(f"[CNC Test Suite] Executing live Fusion 360 CNC pipeline on {STEP_PATH.name}...")
    t0 = time.time()
    client = FusionMCPClient(timeout=420)
    res = client.run_script(fusion_script, read_only=False, timeout=420, lock_timeout=300)
    host_elapsed = round(time.time() - t0, 2)

    if not res.get("success"):
        print(f"[CNC Test Suite] Fusion MCP execution FAILED after {host_elapsed}s:", file=sys.stderr)
        print(res.get("error") or res.get("message"), file=sys.stderr)
        return 1

    fusion_report = _extract_json_from_output(res.get("message", ""))
    fusion_report["host_elapsed_s"] = host_elapsed
    fusion_report["cross_kernel_comparison"] = _compare_vs_baseline(fusion_report, baseline)
    _enrich_image_metadata(fusion_report)
    fusion_report["artifact_verification"] = _verify_artifacts()

    # Post-run independent read-only ping to double-verify pre-existing docs
    ping_res = client.run_script(
        """import json
import adsk.core
def run(_context):
    app = adsk.core.Application.get()
    docs = [{"name": d.name, "isModified": bool(d.isModified), "isSaved": bool(d.isSaved)} for d in app.documents]
    print(json.dumps(docs))
""",
        read_only=True,
        timeout=60,
    )
    if ping_res.get("success"):
        try:
            fusion_report["document_safety"]["independent_post_ping_docs"] = json.loads(
                ping_res["message"].strip()
            )
        except Exception:
            fusion_report["document_safety"]["independent_post_ping_raw"] = ping_res["message"]

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(fusion_report, indent=2, ensure_ascii=False), encoding="utf-8")

    # Print structured summary
    ck = fusion_report["cross_kernel_comparison"]
    ia = fusion_report.get("interference_analysis", {})
    ia_a = ia.get("run_a_volumetric_only", {})
    ia_b = ia.get("run_b_with_coincident_faces", {})
    cam = fusion_report.get("cam_validation", {})
    ds = fusion_report.get("document_safety", {})
    av = fusion_report.get("artifact_verification", {})

    print("\n=== FUSION 360 CNC TEST SUITE SUMMARY ===")
    print(f"Status                : {fusion_report.get('status')} (host elapsed {host_elapsed}s)")
    print(f"Solids                : {ck['fusion_solid_count']}/{ck['expected_solid_count']} (all_valid={ck['all_solids_valid']})")
    print(f"Max |delta V%|        : {ck['max_abs_delta_volume_pct']:.6f}% (pass={ck['cross_kernel_pass']})")
    if ck.get("kit_mass_verification"):
        km = ck["kit_mass_verification"]
        print(f"Al 6061-T6 3-part kit : {km['cnc_full_al6061_kit_2p70_g']} g (baseline {km['cadquery_full_al6061_kit_g']} g)")
        print(f"Al+Brass studio kit   : {km['cnc_al_shells_brass_plate_847_g']} g (baseline {km['cadquery_al_shells_brass_plate_847_g']} g)")
    print(
        f"Interference Run A    : {ia_a.get('interference_count')} pairs, {ia_a.get('total_volume_mm3')} mm^3 "
        f"(cross-part={ia_a.get('cross_part_volumetric_pairs_count')} / {ia_a.get('cross_part_volumetric_mm3')} mm^3, "
        f"waffling60-keepout-internal={ia_a.get('internal_waffling60_keepout_pairs_count')} / {ia_a.get('internal_waffling60_keepout_mm3')} mm^3)"
    )
    print(f"Interference Run B    : {ia_b.get('interference_count')} pairs (coinc={ia_b.get('coincident_face_pairs_count')}, vol={ia_b.get('volumetric_pairs_count')})")
    print(f"DFM Analyses          : {sum(1 for x in fusion_report.get('dfm_inspection', {}).get('items', []) if x.get('success'))}/6 OK")
    print(f"CAM Setups Created    : {cam.get('total_setups_created', 0)}/4")
    print(f"Shaded Renders        : {sum(1 for x in fusion_report.get('shaded_renders', []) if x.get('success'))}/5 OK")
    print(f"Raytraced Renders     : {sum(1 for x in fusion_report.get('raytraced_renders', {}).get('renders', []) if x.get('success'))}/3 OK")
    print(f"F3D Archive           : {av['f3d_archive']['exists']} ({av['f3d_archive']['size_bytes']} bytes)")
    print(f"All PNGs > 10 KB      : {av['all_pngs_gt_10kb']}")
    print(f"Pre-existing Docs OK  : {ds.get('pre_existing_docs_intact')} (pre={ds.get('pre_existing_count')}, post={ds.get('post_existing_count')})")
    print(f"Report written to     : {REPORT_PATH}")

    return 0 if fusion_report.get("status") == "ok" and ds.get("pre_existing_docs_intact") else 1


if __name__ == "__main__":
    raise SystemExit(main())
