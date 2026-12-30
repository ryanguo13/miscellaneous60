"""Live Autodesk Fusion 360 JLC 3DP Heat-Set Insert Professional Test Suite (Miscellaneous60).

Host-side orchestration script that uses ``scripts/fusion_mcp_client.py`` to execute
an atomic, lock-protected engineering verification, JLC 3DP printability & heat-set
insert DFM inspection, native STL mesh cross-check, and studio + raytraced rendering
pipeline inside live Autodesk Fusion.

Safety guarantee:
    - Snapshots all pre-existing open documents before STEP import.
    - Imports ``export/3dp_jlc/misc60_3dp_assembly.step`` into a brand-new document only.
    - Never modifies, activates for edits, saves, or closes pre-existing user docs.
    - Closes ONLY the newly imported 3DP document in a ``finally`` block and verifies
      pre-existing open documents are untouched.
    - Cleans up temporary Fusion-exported STL files immediately after trimesh check.

Usage:
    python scripts/fusion_test_3dp.py
"""

from __future__ import annotations

import datetime
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fusion_mcp_client import FusionMCPClient  # noqa: E402

BASELINE_PATH = REPO_ROOT / "docs" / "cadquery_baseline_for_fusion.json"
REPORT_PATH = REPO_ROOT / "docs" / "fusion360_3dp_report.json"
STEP_PATH = REPO_ROOT / "export" / "3dp_jlc" / "misc60_3dp_assembly.step"
CQ_TOP_STL_PATH = REPO_ROOT / "export" / "3dp_jlc" / "misc60_top_wkl_3dp.stl"
CQ_BOT_STL_PATH = REPO_ROOT / "export" / "3dp_jlc" / "misc60_bottom_3dp.stl"
RENDER_DIR = REPO_ROOT / "renders" / "fusion360" / "3dp"
DFM_DIR = RENDER_DIR / "dfm"
F3D_PATH = RENDER_DIR / "misc60_3dp_studio.f3d"

RESULT_MARKER_START = "===MISC60_3DP_JSON_START==="
RESULT_MARKER_END = "===MISC60_3DP_JSON_END==="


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
MJF_PA12_DENSITY_G_CM3 = 1.01
SLA_9000R_DENSITY_G_CM3 = 1.18
BRASS_847_DENSITY_G_CM3 = 8.47
BRASS_849_DENSITY_G_CM3 = 8.49

JLC_BUILD_VOLUMES_MM = {{
    "MJF_PA12": [380.0, 284.0, 380.0],
    "SLS_PA12": [330.0, 330.0, 420.0],
    "SLA_9000R": [600.0, 600.0, 400.0],
}}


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


def _iter_libraries(app, prefer_keywords):
    if isinstance(prefer_keywords, str):
        prefer_keywords = (prefer_keywords,)
    ranked = []
    mat_libs = app.materialLibraries
    for idx in range(mat_libs.count):
        lib = mat_libs.item(idx)
        try:
            name_low = lib.name.lower()
        except Exception:
            continue
        score = len(prefer_keywords)
        for rank, kw in enumerate(prefer_keywords):
            if kw in name_low:
                score = rank
                break
        ranked.append((score, idx, lib))
    ranked.sort(key=lambda t: (t[0], t[1]))
    return [t[2] for t in ranked]


def _read_material_density_g_cm3(mat):
    if mat is None:
        return None
    try:
        prop = mat.materialProperties.itemById("structural_Density")
        if prop is not None:
            # Fusion materialProperties structural_Density is in kg/m^3 -> /1000 for g/cm^3
            return round(float(prop.value) / 1000.0, 5)
    except Exception:
        pass
    return None


def _find_library_appearance(app, design, candidate_names, substring_fallbacks):
    for name in candidate_names:
        try:
            hit = design.appearances.itemByName(name)
            if hit is not None:
                return hit
        except Exception:
            pass
    libs = _iter_libraries(app, ("appearance", "material"))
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


def _find_physical_material(app, design, candidate_names, substring_fallbacks, prefer_lib_keywords=("material",)):
    for name in candidate_names:
        try:
            hit = design.materials.itemByName(name)
            if hit is not None:
                return hit, "Document"
        except Exception:
            pass
    libs = _iter_libraries(app, prefer_lib_keywords)
    for name in candidate_names:
        for lib in libs:
            try:
                hit = lib.materials.itemByName(name)
                if hit is not None:
                    return hit, lib.name
            except Exception:
                continue
    for kw in substring_fallbacks:
        kw_low = kw.lower()
        for lib in libs:
            try:
                for idx in range(lib.materials.count):
                    item = lib.materials.item(idx)
                    if kw_low in item.name.lower():
                        return item, lib.name
            except Exception:
                continue
    return None, None


def _build_3dp_palette(app, design, log):
    # Real Fusion Additive Material: HP 3D HR CB PA 12
    pa12_mat, pa12_lib = _find_physical_material(
        app,
        design,
        [
            "HP 3D HR CB PA 12 (with HP Jet Fusion 580 Color 3D Printer)",
            "Nylon 12 (with Formlabs Fuse 1 3D Printer)",
            "PA 12 - PA 2200 - 120µm - Balance (with EOS 3D printers)",
            "Nylon 12",
        ],
        ["hp 3d hr cb pa 12", "pa 12", "nylon 12"],
        prefer_lib_keywords=("additive", "material"),
    )
    log(
        f"PA12 material resolved: {{getattr(pa12_mat, 'name', None)}} "
        f"(lib={{pa12_lib}}, density={{_read_material_density_g_cm3(pa12_mat)}} g/cm^3)"
    )

    # Probe SLA Tough 2000 density for report comparison
    sla_ref_mat, sla_ref_lib = _find_physical_material(
        app,
        design,
        ["Tough 2000 (with Formlabs SLA 3D Printers)"],
        ["tough 2000", "sla"],
        prefer_lib_keywords=("additive", "material"),
    )
    sla_ref_density = _read_material_density_g_cm3(sla_ref_mat)
    log(
        f"SLA reference material resolved: {{getattr(sla_ref_mat, 'name', None)}} "
        f"(lib={{sla_ref_lib}}, density={{sla_ref_density}} g/cm^3)"
    )

    top_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_PA12_Charcoal_Top",
        [
            "Plastic - Matte (Gray)",
            "Plastic - Matte (Black)",
            "Nylon 12",
            "Plastic - Textured - Regular",
        ],
        ["plastic - matte", "nylon", "matte (gray)", "matte (black)"],
        rgb=(72, 75, 80),
        roughness=0.62,
    )
    bot_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_PA12_Charcoal_Bot",
        [
            "Plastic - Matte (Gray)",
            "Plastic - Matte (Black)",
            "Nylon 12",
            "Plastic - Textured - Regular",
        ],
        ["plastic - matte", "nylon", "matte (gray)", "matte (black)"],
        rgb=(62, 65, 70),
        roughness=0.64,
    )

    # All 17x heat-set inserts: Brass (8.49 g/cm^3) + gleaming polished bright brass
    brass_mat, brass_lib = _find_physical_material(
        app,
        design,
        ["Brass", "Brass, Soft Yellow"],
        ["brass"],
        prefer_lib_keywords=("fusion material", "material"),
    )
    insert_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_Knurled_Brass_Insert",
        ["Brass - Polished", "Brass - Satin", "Brass - Brushed", "Brass - Matte"],
        ["brass - polished", "brass - satin", "brass"],
        rgb=(222, 184, 88),
        roughness=0.24,
    )

    # Plate: Aluminum 6061 (2.70 g/cm^3 recommended real build plate) + satin/bead-blasted silver
    alu_mat, alu_lib = _find_physical_material(
        app,
        design,
        ["Aluminum 6061", "Aluminum 6061-T6", "Aluminum"],
        ["6061", "aluminum"],
        prefer_lib_keywords=("fusion material", "material"),
    )
    plate_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_Plate_Al6061_Satin",
        [
            "Aluminum - Bead Blasted",
            "Aluminum - Satin",
            "Aluminum - Anodized Glossy (Grey)",
        ],
        ["bead blasted", "aluminum - satin", "anodized", "aluminum"],
        rgb=(202, 206, 212),
        roughness=0.35,
    )

    # PCBs & USB-C shells
    pcb_mat, pcb_lib = _find_physical_material(
        app,
        design,
        ["Epoxy Resin", "FR4", "Phenolic", "Composite"],
        ["epoxy", "fr4", "phenolic", "plastic"],
        prefer_lib_keywords=("fusion material", "material"),
    )
    pcb_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_FR4_Matte_PCB",
        ["Plastic - Matte (Green)", "Plastic - Matte (Black)", "FR4"],
        ["matte (green)", "matte (black)", "plastic - matte"],
        rgb=(28, 62, 46),
        roughness=0.68,
    )

    steel_mat, steel_lib = _find_physical_material(
        app,
        design,
        ["Steel, Stainless", "Stainless Steel", "Stainless Steel AISI 304", "Steel"],
        ["stainless", "steel"],
        prefer_lib_keywords=("fusion material", "material"),
    )
    usb_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_Stainless_USB_Shell",
        ["Stainless Steel - Satin", "Stainless Steel - Brushed", "Stainless Steel - Polished"],
        ["stainless steel", "steel - satin", "chrome"],
        rgb=(205, 208, 214),
        roughness=0.22,
    )

    generic_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_3DP_Generic_Neutral",
        ["Plastic - Matte (Gray)", "Aluminum - Satin"],
        ["satin", "gray", "grey"],
        rgb=(150, 154, 160),
        roughness=0.45,
    )

    palette_meta = {{
        "pa12": {{
            "material": getattr(pa12_mat, "name", None),
            "library": pa12_lib,
            "density_g_cm3": _read_material_density_g_cm3(pa12_mat),
        }},
        "sla_tough_2000_reference": {{
            "material": getattr(sla_ref_mat, "name", None),
            "library": sla_ref_lib,
            "density_g_cm3": sla_ref_density,
        }},
        "brass": {{
            "material": getattr(brass_mat, "name", None),
            "library": brass_lib,
            "density_g_cm3": _read_material_density_g_cm3(brass_mat),
        }},
        "aluminum_6061": {{
            "material": getattr(alu_mat, "name", None),
            "library": alu_lib,
            "density_g_cm3": _read_material_density_g_cm3(alu_mat),
        }},
        "pcb": {{
            "material": getattr(pcb_mat, "name", None),
            "library": pcb_lib,
            "density_g_cm3": _read_material_density_g_cm3(pcb_mat),
        }},
        "stainless": {{
            "material": getattr(steel_mat, "name", None),
            "library": steel_lib,
            "density_g_cm3": _read_material_density_g_cm3(steel_mat),
        }},
    }}

    return (
        {{
            "top_case": {{"appearance": top_app, "material": pa12_mat}},
            "bottom_case": {{"appearance": bot_app, "material": pa12_mat}},
            "plate": {{"appearance": plate_app, "material": alu_mat}},
            "insert": {{"appearance": insert_app, "material": brass_mat}},
            "pcb": {{"appearance": pcb_app, "material": pcb_mat}},
            "usb_shell": {{"appearance": usb_app, "material": steel_mat}},
            "generic": {{"appearance": generic_app, "material": pa12_mat}},
        }},
        palette_meta,
    )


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


def _classify_body_3dp(entry, udb_sorted_vols, assembly_bb, up_idx):
    key = entry["combined_key"]
    vol_cm3 = entry["volume_cm3"]

    # 1. Check heat-set inserts FIRST (before udb_c3 because UDB_1_M2x3.2x3.0 contains "udb"!)
    if any(
        tok in key
        for tok in (
            "heat_set_insert",
            "m3x4x3",
            "m2x3.2x3.0",
            "m2x3p2x3",
            "case_fl",
            "case_fm",
            "case_fr",
            "case_rl",
            "case_rm",
            "case_rr",
            "tab_rl",
            "tab_rc",
            "tab_rr",
            "tab_fl",
            "tab_fr",
            "udb_1_",
            "udb_2_",
            "udb_3_",
            "udb_4_",
        )
    ):
        if "m2x3.2" in key or "udb_" in key:
            return "insert", "heat_set_inserts_preview", "m2x3p2x3_udb", "name_heuristic"
        if "tab_" in key:
            return "insert", "heat_set_inserts_preview", "m3x4x3_plate_tab", "name_heuristic"
        return "insert", "heat_set_inserts_preview", "m3x4x3_case", "name_heuristic"

    # 2. Structural parts
    if any(tok in key for tok in ("top_case", "misc60_top", "top_wkl")):
        return "top_case", "top_case_3dp", None, "name_heuristic"
    if any(tok in key for tok in ("bottom_case", "misc60_bottom", "bot_case")):
        return "bottom_case", "bottom_case_3dp", None, "name_heuristic"
    if any(tok in key for tok in ("plate_3dp", "plate", "misc60_plate")):
        return "plate", "plate_3dp_m3", None, "name_heuristic"

    # 3. Reference sub-assemblies
    if any(tok in key for tok in ("udb_c3", "daughterboard")) or ("udb" in key and "m2x" not in key):
        if len(udb_sorted_vols) >= 2 and abs(vol_cm3 - udb_sorted_vols[1]) < 0.015:
            return "usb_shell", "udb_c3_mounted", None, "udb_volume_heuristic"
        return "pcb", "udb_c3_mounted", None, "name_heuristic"
    if any(tok in key for tok in ("waffling", "pcb_substrate", "kailh", "con301", "con302", "u301")):
        if "usb" in key or "con301" in key:
            return "usb_shell", "waffling60_envelope", None, "name_heuristic"
        return "pcb", "waffling60_envelope", None, "name_heuristic"

    # 4. BBox / volume fallback
    bb = entry["bbox"]
    if bb is not None:
        size_mm = [
            (bb.maxPoint.x - bb.minPoint.x) * CM_TO_MM,
            (bb.maxPoint.y - bb.minPoint.y) * CM_TO_MM,
            (bb.maxPoint.z - bb.minPoint.z) * CM_TO_MM,
        ]
        sorted_dims = sorted(size_mm, reverse=True)
        length_mm, width_mm, height_mm = sorted_dims
        if abs(vol_cm3 - 0.021771) < 0.002 and 3.5 <= length_mm <= 4.5:
            z_min_mm = bb.minPoint.z * CM_TO_MM
            sub = "m3x4x3_plate_tab" if z_min_mm > -1.0 else "m3x4x3_case"
            return "insert", "heat_set_inserts_preview", sub, "volume_bbox_fallback"
        if abs(vol_cm3 - 0.018096) < 0.002 and 2.8 <= length_mm <= 4.0:
            return "insert", "heat_set_inserts_preview", "m2x3p2x3_udb", "volume_bbox_fallback"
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
                return "top_case", "top_case_3dp", None, "bbox_fallback"
            return "bottom_case", "bottom_case_3dp", None, "bbox_fallback"
        if length_mm >= 260.0 and width_mm >= 80.0 and height_mm <= 2.6:
            if center[up_idx] >= asm_center_up:
                return "plate", "plate_3dp_m3", None, "bbox_fallback"
            return "pcb", "waffling60_envelope", None, "bbox_fallback"
    return "generic", "other", None, "fallback_default"


def _set_visibility(root, entries, visible_groups=None, visible_roles=None, visible_subgroups=None):
    """Toggle visibility cleanly at occurrence & body levels."""
    all_occs = root.allOccurrences
    for idx in range(all_occs.count):
        occ = all_occs.item(idx)
        try:
            occ.isLightBulbOn = True
        except Exception:
            pass
    for entry in entries:
        if visible_groups is None and visible_roles is None and visible_subgroups is None:
            show = True
        else:
            show = False
            if visible_groups is not None and entry["assembly_group"] in visible_groups:
                show = True
            if visible_roles is not None and entry["role"] in visible_roles:
                show = True
            if visible_subgroups is not None and entry.get("insert_subgroup") in visible_subgroups:
                show = True
        try:
            entry["raw_body"].isLightBulbOn = show
        except Exception:
            pass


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
    cam0 = vp.camera
    cam0.isSmoothTransition = False
    if cam0.cameraType != target_type:
        cam0.cameraType = target_type
        vp.camera = cam0
        adsk.doEvents()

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
        "draftAnalyses",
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


def _run_interference_3dp(design, entries, include_coincident):
    entities = adsk.core.ObjectCollection.create()
    body_meta = {{}}
    for entry in entries:
        asm_body = entry["body"]
        raw_body = entry["raw_body"]
        entities.add(asm_body)
        meta = {{
            "label": entry["label"],
            "group": entry["assembly_group"],
            "role": entry["role"],
            "insert_subgroup": entry.get("insert_subgroup"),
        }}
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
        occ = getattr(ent, "assemblyContext", None)
        name = getattr(ent, "name", str(ent))
        if occ is not None:
            occ_path = occ.fullPathName if hasattr(occ, "fullPathName") else occ.name
            lbl = f"{{occ_path}}::{{name}}"
        else:
            pcomp = getattr(ent, "parentComponent", None)
            lbl = f"{{pcomp.name}}::{{name}}" if pcomp is not None else name
        for entry in entries:
            if entry["label"] == lbl:
                return {{
                    "label": lbl,
                    "group": entry["assembly_group"],
                    "role": entry["role"],
                    "insert_subgroup": entry.get("insert_subgroup"),
                }}
        return {{"label": lbl, "group": "unknown", "role": "unknown", "insert_subgroup": None}}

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
    structural_vol_count = 0
    structural_vol_mm3 = 0.0
    insert_press_count = 0
    insert_press_mm3 = 0.0
    insert_m3_vols = []
    insert_m2_vols = []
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
        g1, g2 = info1["group"], info2["group"]
        is_coinc_flag = bool(getattr(res, "isCoincidentFaces", False))
        is_zero_touch = is_coinc_flag or (vol_mm3 <= 1e-4)

        same_keepout = (g1 == "waffling60_envelope" and g2 == "waffling60_envelope")
        is_expected_insert_in_shell = (
            (g1 == "heat_set_inserts_preview" and g2 in ("top_case_3dp", "bottom_case_3dp"))
            or (g2 == "heat_set_inserts_preview" and g1 in ("top_case_3dp", "bottom_case_3dp"))
        )

        if is_zero_touch:
            coincident_count += 1
            pair_category = "coincident_flush_contact"
        else:
            volumetric_count += 1
            if is_expected_insert_in_shell:
                insert_press_count += 1
                insert_press_mm3 += vol_mm3
                pair_category = "heat_set_insert_press_in_overlap"
                ins_info = info1 if g1 == "heat_set_inserts_preview" else info2
                if ins_info.get("insert_subgroup") == "m2x3p2x3_udb":
                    insert_m2_vols.append(vol_mm3)
                else:
                    insert_m3_vols.append(vol_mm3)
            elif same_keepout:
                internal_keepout_vol_count += 1
                internal_keepout_vol_mm3 += vol_mm3
                pair_category = "internal_waffling60_keepout_overlap"
            else:
                structural_vol_count += 1
                structural_vol_mm3 += vol_mm3
                pair_category = "cross_part_structural_volumetric"

        total_vol_cm3 += vol_cm3
        pairs.append({{
            "entity_one": info1["label"],
            "entity_one_group": g1,
            "entity_two": info2["label"],
            "entity_two_group": g2,
            "category": pair_category,
            "is_coincident_faces_flag": bool(is_coinc_flag or is_zero_touch),
            "fusion_is_coincident_faces_prop": is_coinc_flag,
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
        "cross_part_structural_volumetric_pairs_count": structural_vol_count,
        "cross_part_structural_volumetric_mm3": round(structural_vol_mm3, 4),
        "heat_set_insert_press_in_pairs_count": insert_press_count,
        "heat_set_insert_press_in_mm3": round(insert_press_mm3, 4),
        "heat_set_insert_press_in_breakdown": {{
            "m3x4x3_count": len(insert_m3_vols),
            "m3x4x3_min_mm3": round(min(insert_m3_vols), 4) if insert_m3_vols else None,
            "m3x4x3_max_mm3": round(max(insert_m3_vols), 4) if insert_m3_vols else None,
            "m3x4x3_total_mm3": round(sum(insert_m3_vols), 4),
            "m2x3p2x3_count": len(insert_m2_vols),
            "m2x3p2x3_min_mm3": round(min(insert_m2_vols), 4) if insert_m2_vols else None,
            "m2x3p2x3_max_mm3": round(max(insert_m2_vols), 4) if insert_m2_vols else None,
            "m2x3p2x3_total_mm3": round(sum(insert_m2_vols), 4),
        }},
        "internal_waffling60_keepout_pairs_count": internal_keepout_vol_count,
        "internal_waffling60_keepout_mm3": round(internal_keepout_vol_mm3, 4),
        "total_volume_cm3": round(total_vol_cm3, 6),
        "total_volume_mm3": round(total_vol_cm3 * CM3_TO_MM3, 4),
        "pairs": pairs,
    }}


def _check_jlc_build_envelopes(bodies_report):
    target_groups = ("top_case_3dp", "bottom_case_3dp", "plate_3dp_m3")
    out = {{}}
    for proc_name, bed_mm in JLC_BUILD_VOLUMES_MM.items():
        parts_out = {{}}
        all_fit = True
        for grp in target_groups:
            b = next((x for x in bodies_report if x["assembly_group"] == grp), None)
            if not b or not b.get("bbox_size_mm"):
                parts_out[grp] = {{"fits": False, "error": "missing_body"}}
                all_fit = False
                continue
            sz = b["bbox_size_mm"]
            margins = [round(bed_mm[i] - sz[i], 4) for i in range(3)]
            min_m = min(margins)
            fits = all(m >= 0.0 for m in margins)
            if not fits:
                all_fit = False
            parts_out[grp] = {{
                "part_size_mm": sz,
                "margin_mm": margins,
                "min_margin_mm": round(min_m, 4),
                "fits": fits,
                "status": "PASS" if fits else "FAIL",
            }}
        out[proc_name] = {{
            "bed_size_mm": bed_mm,
            "all_parts_fit": all_fit,
            "status": "PASS" if all_fit else "FAIL",
            "parts": parts_out,
        }}
    return out


def run(_context):
    app = adsk.core.Application.get()
    ui = app.userInterface
    t_start = time.time()

    render_dir = Path(CONFIG["render_dir"])
    dfm_dir = Path(CONFIG["dfm_dir"])
    f3d_path = Path(CONFIG["f3d_path"])
    step_path = Path(CONFIG["step_path"])
    tmp_stl_dir = Path(CONFIG["tmp_stl_dir"])
    render_dir.mkdir(parents=True, exist_ok=True)
    dfm_dir.mkdir(parents=True, exist_ok=True)
    tmp_stl_dir.mkdir(parents=True, exist_ok=True)

    pre_docs = _snapshot_documents(app)
    imported_doc = None
    orig_grid_on = None
    grid_toggled_off = False

    report = {{
        "schema_version": "1.0.0",
        "pipeline": "misc60_fusion360_3dp_test_suite",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "fusion_version": app.version,
        "step_path": str(step_path),
        "appearance_palette_rgb": {{
            "top_case_3dp": {{"rgb": [72, 75, 80], "roughness": 0.62}},
            "bottom_case_3dp": {{"rgb": [62, 65, 70], "roughness": 0.64}},
            "heat_set_inserts_17x": {{"rgb": [222, 184, 88], "roughness": 0.24}},
        }},
        "viewport_grid_control": {{}},
        "document_safety": {{
            "pre_existing_docs": pre_docs,
            "pre_existing_count": len(pre_docs),
        }},
        "status": "running",
        "logs": [],
    }}

    def log(msg):
        report["logs"].append(f"[{{round(time.time() - t_start, 2):6.2f}}s] {{msg}}")

    try:
        # ------------------------------------------------------------------
        # 1. Import 3DP STEP into a brand-new Fusion Document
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
        log(f"Imported 3DP STEP into new doc: {{imported_doc.name}}")

        # ------------------------------------------------------------------
        # 2. Collect & Classify all 34 solid bodies + Assign Real Materials
        # ------------------------------------------------------------------
        entries = _collect_assembly_bodies(root)
        assembly_bb = _union_bbox([e["bbox"] for e in entries]) or root.boundingBox
        up_idx = _detect_up_axis_index(assembly_bb)
        report["detected_up_axis"] = "Z" if up_idx == 2 else "Y"

        udb_vols = sorted(
            (
                e["volume_cm3"]
                for e in entries
                if ("udb" in e["combined_key"] and "m2x" not in e["combined_key"] and "heat_set" not in e["combined_key"])
            ),
            reverse=True,
        )
        palette, palette_meta = _build_3dp_palette(app, design, log)
        report["material_library_resolution"] = palette_meta

        role_counts = {{}}
        group_counts = {{}}
        insert_subgroup_counts = {{}}

        for entry in entries:
            role, group, ins_sub, reason = _classify_body_3dp(entry, udb_vols, assembly_bb, up_idx)
            entry["role"] = role
            entry["assembly_group"] = group
            entry["insert_subgroup"] = ins_sub
            entry["classified_by"] = reason
            role_counts[role] = role_counts.get(role, 0) + 1
            group_counts[group] = group_counts.get(group, 0) + 1
            if ins_sub is not None:
                insert_subgroup_counts[ins_sub] = insert_subgroup_counts.get(ins_sub, 0) + 1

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
        log(
            f"Classified {{len(entries)}} solids: roles={{role_counts}}, "
            f"groups={{group_counts}}, inserts={{insert_subgroup_counts}}"
        )

        # Collect rich per-body B-Rep & physical properties
        bodies_report = []
        total_mass_g = 0.0
        total_vol_cm3 = 0.0
        all_valid = True

        sla_tough_density = palette_meta.get("sla_tough_2000_reference", {{}}).get("density_g_cm3")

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
                "insert_subgroup": entry.get("insert_subgroup"),
                "classified_by": entry["classified_by"],
                "material": getattr(getattr(raw_body, "material", None), "name", None),
                "appearance": getattr(getattr(raw_body, "appearance", None), "name", None),
                "fusion_density_g_cm3": round(density_g_cm3, 5) if density_g_cm3 is not None else None,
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
            if entry["role"] in ("top_case", "bottom_case"):
                body_rec["mass_mjf_pa12_1p01_equiv_g"] = round(vol_cm3 * MJF_PA12_DENSITY_G_CM3, 4)
                body_rec["mass_sla_9000r_1p18_equiv_g"] = round(vol_cm3 * SLA_9000R_DENSITY_G_CM3, 4)
                if sla_tough_density is not None:
                    body_rec["mass_fusion_sla_tough2000_equiv_g"] = round(vol_cm3 * sla_tough_density, 4)
            elif entry["role"] == "plate":
                body_rec["mass_al6061_2p70_equiv_g"] = round(vol_cm3 * AL6061_DENSITY_G_CM3, 4)
                body_rec["mass_brass_847_equiv_g"] = round(vol_cm3 * BRASS_847_DENSITY_G_CM3, 4)
                body_rec["mass_brass_849_equiv_g"] = round(vol_cm3 * BRASS_849_DENSITY_G_CM3, 4)
                body_rec["mass_mjf_pa12_1p01_equiv_g"] = round(vol_cm3 * MJF_PA12_DENSITY_G_CM3, 4)
                body_rec["mass_sla_9000r_1p18_equiv_g"] = round(vol_cm3 * SLA_9000R_DENSITY_G_CM3, 4)
                if sla_tough_density is not None:
                    body_rec["mass_fusion_sla_tough2000_equiv_g"] = round(vol_cm3 * sla_tough_density, 4)
            elif entry["role"] == "insert":
                body_rec["mass_brass_847_equiv_g"] = round(vol_cm3 * BRASS_847_DENSITY_G_CM3, 4)
                body_rec["mass_brass_849_equiv_g"] = round(vol_cm3 * BRASS_849_DENSITY_G_CM3, 4)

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
            "insert_count": role_counts.get("insert", 0),
            "insert_subgroup_counts": insert_subgroup_counts,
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
        log(f"B-Rep audit done: {{len(bodies_report)}} solids, inserts={{role_counts.get('insert', 0)}}, all_valid={{all_valid}}")

        # ------------------------------------------------------------------
        # 3. Dual Native Interference Analysis (Run A & Run B)
        # ------------------------------------------------------------------
        inter_a = _run_interference_3dp(design, entries, include_coincident=False)
        inter_b = _run_interference_3dp(design, entries, include_coincident=True)
        report["interference_analysis"] = {{
            "run_a_volumetric_only": inter_a,
            "run_b_with_coincident_faces": inter_b,
        }}
        log(
            f"Interference Run A: total={{inter_a['interference_count']}} "
            f"(structural={{inter_a.get('cross_part_structural_volumetric_pairs_count')}}, "
            f"inserts={{inter_a.get('heat_set_insert_press_in_pairs_count')}}, "
            f"keepouts={{inter_a.get('internal_waffling60_keepout_pairs_count')}}); "
            f"Run B: total={{inter_b['interference_count']}} (coinc={{inter_b.get('coincident_face_pairs_count')}})"
        )

        # ------------------------------------------------------------------
        # 4. Native Fusion 3DP Printability & Heat-Set Insert DFM Suite -> dfm/
        # ------------------------------------------------------------------
        _hide_reference_folders(root)
        orig_grid_on, grid_src = _get_layout_grid_state(ui)
        grid_off_res = _set_layout_grid_state(app, ui, False)
        grid_toggled_off = bool(grid_off_res.get("success"))
        report["viewport_grid_control"] = {{
            "initial_state": orig_grid_on,
            "initial_source": grid_src,
            "disable_result": grid_off_res,
        }}
        log(f"Viewport layout grid disable: {{grid_off_res}}")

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

        def _dir(rx, by, uz):
            return _vec_norm(
                _vec_add(_vec_add(_vec_scale(right, rx), _vec_scale(back, by)), _vec_scale(up, uz))
            )

        top_entry = next((e for e in entries if e["role"] == "top_case"), None)
        bot_entry = next((e for e in entries if e["role"] == "bottom_case"), None)

        dfm_results = []
        analyses = design.analyses

        # DFM 01: Draft / Overhang Analysis on top_case_3dp along +Z (Fusion API max +/-15 deg; 45 deg 3DP overhang note)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_visibility(root, entries, visible_groups={{"top_case_3dp"}})
            try:
                vp.fit()
                adsk.doEvents()
            except Exception:
                pass
            dr_in = analyses.draftAnalyses.createInput([top_entry["body"]], root.zConstructionAxis)
            # Fusion 2706 DraftAnalysisInput enforces draftAnglePositive/Negative in [-15, +15] deg
            dr_in.draftAnglePositive = math.radians(15.0)
            dr_in.draftAngleNegative = math.radians(-15.0)
            dr_in.isToleranceShown = False
            dr_in.isHighQuality = True
            dr_in.opacity = 100
            dr = analyses.draftAnalyses.add(dr_in)
            dr.name = "DFM_01_Draft_Overhang_Top_Z"
            out_p = dfm_dir / "01_draft_overhang_top_z.png"
            tbb = top_entry["bbox"]
            t_center = (
                0.5 * (tbb.minPoint.x + tbb.maxPoint.x),
                0.5 * (tbb.minPoint.y + tbb.maxPoint.y),
                0.5 * (tbb.minPoint.z + tbb.maxPoint.z),
            )
            spec_d1 = {{
                "mode": "perspective",
                "target": t_center,
                "direction": _dir(0.64, -0.74, -0.76),
                "up": _dir(0.0, 0.72, -0.69),
                "fov_deg": 32.0,
                "distance": diag * 1.78,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_d1, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "01_draft_overhang_top_z",
                "analysis_type": "draftAnalyses",
                "requested_resolution": "1600x1000",
                "resolution": "1600x1000",
                "parameters": {{
                    "target_body": "top_case_3dp",
                    "direction_entity": "zConstructionAxis (+Z print build direction)",
                    "requested_overhang_threshold_deg": 45.0,
                    "draft_angle_positive_deg": round(math.degrees(dr.draftAnglePositive), 2),
                    "draft_angle_negative_deg": round(math.degrees(dr.draftAngleNegative), 2),
                    "api_note": "Fusion 2706 DraftAnalysisInput clamps draftAnglePositive/Negative to [-15, +15] deg; Fusion displays blue (< -15 deg downward overhang), red (+/-15 deg vertical walls/steps), and green (> +15 deg upward self-supporting faces), with no yellow zone when isToleranceShown=False.",
                    "isHighQuality": True,
                    "opacity": 100,
                    "process_note": "MJF/SLS PA12 powder bed is self-supporting (zero supports); SLA 9000R requires supports on horizontal internal cavity ceiling & tab pocket overhangs (45 deg exterior chamfers are self-supporting).",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 01 (draft top) captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "01_draft_overhang_top_z",
                "analysis_type": "draftAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 01 error: {{exc}}")

        # DFM 02: Draft / Overhang Analysis on bottom_case_3dp along +Z (Fusion API max +/-15 deg)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_visibility(root, entries, visible_groups={{"bottom_case_3dp"}})
            dr_in = analyses.draftAnalyses.createInput([bot_entry["body"]], root.zConstructionAxis)
            dr_in.draftAnglePositive = math.radians(15.0)
            dr_in.draftAngleNegative = math.radians(-15.0)
            dr_in.isToleranceShown = False
            dr_in.isHighQuality = True
            dr_in.opacity = 100
            dr = analyses.draftAnalyses.add(dr_in)
            dr.name = "DFM_02_Draft_Overhang_Bottom_Z"
            out_p = dfm_dir / "02_draft_overhang_bottom_z.png"
            bbb = bot_entry["bbox"]
            b_center = (
                0.5 * (bbb.minPoint.x + bbb.maxPoint.x),
                0.5 * (bbb.minPoint.y + bbb.maxPoint.y),
                0.5 * (bbb.minPoint.z + bbb.maxPoint.z),
            )
            spec_d2 = {{
                "mode": "perspective",
                "target": b_center,
                "direction": _dir(0.62, 0.78, 0.78),
                "up": up,
                "fov_deg": 32.0,
                "distance": diag * 1.42,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_d2, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "02_draft_overhang_bottom_z",
                "analysis_type": "draftAnalyses",
                "requested_resolution": "1600x1000",
                "resolution": "1600x1000",
                "parameters": {{
                    "target_body": "bottom_case_3dp",
                    "direction_entity": "zConstructionAxis (+Z print build direction)",
                    "requested_overhang_threshold_deg": 45.0,
                    "draft_angle_positive_deg": round(math.degrees(dr.draftAnglePositive), 2),
                    "draft_angle_negative_deg": round(math.degrees(dr.draftAngleNegative), 2),
                    "api_note": "Fusion 2706 DraftAnalysisInput clamps draftAnglePositive/Negative to [-15, +15] deg; Fusion displays blue (< -15 deg downward overhang), red (+/-15 deg vertical walls/steps), and green (> +15 deg upward self-supporting floors/strips), with no yellow zone when isToleranceShown=False.",
                    "isHighQuality": True,
                    "opacity": 100,
                    "process_note": "MJF/SLS PA12 requires zero supports; SLA 9000R needs supports beneath 7.5 deg tilted underside, rear USB-C cutout bridge, and counterbore ledges.",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 02 (draft bottom) captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "02_draft_overhang_bottom_z",
                "analysis_type": "draftAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 02 error: {{exc}}")

        # DFM 03: Section slicing Top Case M3x4x3 blind bore & brass insert (YZ at X = 0.0 mm -> TAB_RC at Y = +53.0 mm)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_visibility(root, entries, None)
            yz_norm = root.yZConstructionPlane.geometry.normal
            sec_in = analyses.sectionAnalyses.createInput(root.yZConstructionPlane, 0.0)
            sec_in.isHatchShown = True
            if yz_norm.x < 0:
                sec_in.flip()
            sec = analyses.sectionAnalyses.add(sec_in)
            sec.name = "DFM_03_Section_Top_M3_Inserts"
            out_p = dfm_dir / "03_section_top_m3_inserts.png"
            spec_d3 = {{
                "mode": "perspective",
                "target": (0.0, 5.45, 0.15),
                "direction": _dir(0.96, -0.22, 0.16),
                "up": up,
                "fov_deg": 24.0,
                "distance": 6.2,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_d3, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "03_section_top_m3_inserts",
                "analysis_type": "sectionAnalyses",
                "requested_resolution": "1600x1000",
                "resolution": "1600x1000",
                "parameters": {{
                    "plane": "YZ (X = 0.000 mm, slicing TAB_RC_M3x4x3 at Y = +53.000 mm)",
                    "offset_cm": 0.0,
                    "isHatchShown": True,
                    "verified_features": "M3x4x3 brass insert seated in Ø3.60 x 5.00 mm PA12 blind bore, 2.00 mm molten-plastic reservoir, 3.075 mm (>= 3.05 mm) radial wall to keywell (+48.125 mm), and 2.70 mm top ceiling to Z=+7.70 mm.",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 03 (section top M3 insert) captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "03_section_top_m3_inserts",
                "analysis_type": "sectionAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 03 error: {{exc}}")

        # DFM 04: Section slicing rear 7.5 deg UDB C3 mounting strips, M2x3.2x3.0 blind bores, central trench & USB-C cutout
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_visibility(
                root,
                entries,
                visible_groups={{"bottom_case_3dp", "udb_c3_mounted", "heat_set_inserts_preview"}},
            )
            xz_norm = root.xZConstructionPlane.geometry.normal
            target_y_cm = 4.680
            offset_cm = target_y_cm if xz_norm.y > 0 else -target_y_cm
            sec_in = analyses.sectionAnalyses.createInput(root.xZConstructionPlane, offset_cm)
            sec_in.isHatchShown = True
            if xz_norm.y > 0:
                sec_in.flip()
            sec = analyses.sectionAnalyses.add(sec_in)
            sec.name = "DFM_04_Section_Bottom_UDB_M2_Inserts"
            out_p = dfm_dir / "04_section_bottom_udb_m2_inserts.png"
            spec_d4 = {{
                "mode": "perspective",
                "target": (0.0, 5.05, -1.78),
                "direction": _dir(0.18, -0.94, 0.28),
                "up": up,
                "fov_deg": 26.0,
                "distance": 6.4,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_d4, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "04_section_bottom_udb_m2_inserts",
                "analysis_type": "sectionAnalyses",
                "requested_resolution": "1600x1000",
                "resolution": "1600x1000",
                "parameters": {{
                    "plane": "XZ (Y = +46.80 mm, slicing UDB_3 & UDB_4 M2x3.2x3.0 inserts at X = +/-7.0 mm)",
                    "y_mm": 46.8,
                    "isHatchShown": True,
                    "verified_features": "7.5 deg UDB C3 raised solid mounting strips (w=5.50 mm, 6.50 mm wide in u), Ø3.00 x 3.80 mm M2 blind bores (1.70 mm remaining floor), central 9.00 mm solder relief trench (w=5.00 mm, 0.50 mm step), and rear 10.40 x 4.65 mm USB-C obround cutout behind.",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 04 (section UDB M2 strips) captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "04_section_bottom_udb_m2_inserts",
                "analysis_type": "sectionAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 04 error: {{exc}}")

        # DFM 05: Section slicing Bottom rim M3 BHCS button-head relief pocket (YZ at X = +104.775 mm -> TAB_FR at Y = -51.625 mm)
        try:
            _clear_all_analyses(design)
            analyses.isLightBulbOn = True
            _set_visibility(root, entries, None)
            yz_norm = root.yZConstructionPlane.geometry.normal
            target_x_cm = 10.4775
            offset_cm = target_x_cm if yz_norm.x > 0 else -target_x_cm
            sec_in = analyses.sectionAnalyses.createInput(root.yZConstructionPlane, offset_cm)
            sec_in.isHatchShown = True
            if yz_norm.x < 0:
                sec_in.flip()
            sec = analyses.sectionAnalyses.add(sec_in)
            sec.name = "DFM_05_Section_Bottom_M3_BHCS_Relief"
            out_p = dfm_dir / "05_section_bottom_m3_bhcs_relief.png"
            spec_d5 = {{
                "mode": "perspective",
                "target": (10.4775, -5.18, -0.18),
                "direction": _dir(0.95, -0.26, 0.14),
                "up": up,
                "fov_deg": 24.0,
                "distance": 5.8,
            }}
            ok, sz, _ = _capture_viewport(vp, spec_d5, out_p, 1600, 1000, ui=ui)
            dfm_results.append({{
                "name": "05_section_bottom_m3_bhcs_relief",
                "analysis_type": "sectionAnalyses",
                "requested_resolution": "1600x1000",
                "resolution": "1600x1000",
                "parameters": {{
                    "plane": "YZ (X = +104.775 mm, slicing TAB_FR front rim M3 BHCS relief pocket at Y = -51.625 mm)",
                    "x_mm": 104.775,
                    "isHatchShown": True,
                    "verified_features": "Ø7.50 x 0.80 mm M3 ISO 7380 BHCS relief pocket on bottom_case_3dp rim (Z=-3.00 to -3.80 mm, 0.65 mm clearance below 1.65 mm head at Z=-3.15 mm) aligned beneath plate_3dp_m3 Ø3.20 mm tab hole and top_case_3dp TAB_FR_M3x4x3 insert.",
                }},
                "path": str(out_p),
                "success": ok,
                "size_bytes": sz,
            }})
            log(f"DFM 05 (section BHCS relief) captured: ok={{ok}}, bytes={{sz}}")
        except Exception as exc:
            dfm_results.append({{
                "name": "05_section_bottom_m3_bhcs_relief",
                "analysis_type": "sectionAnalyses",
                "success": False,
                "error": str(exc),
            }})
            log(f"DFM 05 error: {{exc}}")

        # CRITICAL: Remove ALL temporary analyses & restore all 34 bodies visible!
        cleared_cnt = _clear_all_analyses(design)
        _set_visibility(root, entries, None)
        report["dfm_inspection"] = {{
            "analyses_cleared_after_capture": cleared_cnt,
            "analyses_lightbulb_off": not bool(design.analyses.isLightBulbOn),
            "items": dfm_results,
        }}
        log(f"Cleared {{cleared_cnt}} temporary DFM analyses; restored all {{len(entries)}} bodies visible.")

        # ------------------------------------------------------------------
        # 5. JLC3DP Build-Envelope Check, Additive CAM Probe & Native STL Export
        # ------------------------------------------------------------------
        report["jlc3dp_build_envelopes"] = _check_jlc_build_envelopes(bodies_report)

        # Probe adsk.cam AdditiveOperation gracefully
        additive_probe = {{
            "workspace_activated": False,
            "cam_product_found": False,
            "additive_setup_created": False,
            "note": None,
        }}
        try:
            cam_ws = ui.workspaces.itemById("CAMEnvironment")
            if cam_ws is not None:
                cam_ws.activate()
                adsk.doEvents()
                additive_probe["workspace_activated"] = True
            cam = adsk.cam.CAM.cast(imported_doc.products.itemByProductType("CAMProductType"))
            if cam is not None:
                additive_probe["cam_product_found"] = True
                try:
                    add_in = cam.setups.createInput(adsk.cam.OperationTypes.AdditiveOperation)
                    add_in.name = "JLC3DP_MJF_PA12_Probe"
                    try:
                        add_in.models = [top_entry["body"], bot_entry["body"]]
                    except Exception:
                        add_in.models = [top_entry["raw_body"], bot_entry["raw_body"]]
                    add_setup = cam.setups.add(add_in)
                    adsk.doEvents()
                    additive_probe["additive_setup_created"] = True
                    additive_probe["setup_name"] = add_setup.name
                    additive_probe["operation_type"] = str(add_setup.operationType)
                    additive_probe["note"] = "Native AdditiveOperation setup created cleanly in Fusion Manufacture."
                    log(f"Additive CAM probe succeeded: {{add_setup.name}}")
                except Exception as exc_add:
                    additive_probe["note"] = f"AdditiveOperation requires printer/machine preset or print setting: {{exc_add}}"
                    log(f"Additive CAM probe limitation (graceful): {{exc_add}}")
            else:
                additive_probe["note"] = "CAMProductType not present on active document."
        except Exception as exc_cam:
            additive_probe["note"] = f"CAM workspace probe exception: {{exc_cam}}"
            log(f"Additive CAM probe error: {{exc_cam}}")
        finally:
            design_ws = ui.workspaces.itemById("FusionSolidEnvironment")
            if design_ws is not None:
                design_ws.activate()
                adsk.doEvents()

        report["additive_cam_probe"] = additive_probe

        # Refresh Design handle & ensure clean visibility/analyses state
        design = adsk.fusion.Design.cast(imported_doc.products.itemByProductType("DesignProductType"))
        root = design.rootComponent
        _clear_all_analyses(design)
        _hide_reference_folders(root)
        _set_visibility(root, entries, None)
        adsk.doEvents()

        # Export High-Refinement binary STLs in millimeters to temporary directory outside repo
        try:
            design.fusionUnitsManager.distanceDisplayUnits = adsk.fusion.DistanceUnits.MillimeterDistanceUnits
        except Exception:
            pass
        stl_exports = {{}}
        export_mgr = design.exportManager
        for key_name, entry_obj, fname in (
            ("top_case_3dp", top_entry, "fusion_top_case_3dp.stl"),
            ("bottom_case_3dp", bot_entry, "fusion_bottom_case_3dp.stl"),
        ):
            out_stl = tmp_stl_dir / fname
            stl_rec = {{"path": str(out_stl), "success": False, "size_bytes": 0}}
            try:
                stl_opts = export_mgr.createSTLExportOptions(entry_obj["body"], str(out_stl))
                stl_opts.isBinaryFormat = True
                stl_opts.meshRefinement = adsk.fusion.MeshRefinementSettings.MeshRefinementHigh
                stl_opts.sendToPrintUtility = False
                stl_opts.unitType = adsk.fusion.MeshUnits.MillimeterMeshUnit
                export_mgr.execute(stl_opts)
                adsk.doEvents()
                stl_rec["success"] = out_stl.exists() and out_stl.stat().st_size > 0
                stl_rec["size_bytes"] = out_stl.stat().st_size if out_stl.exists() else 0
                stl_rec["mesh_refinement"] = "MeshRefinementHigh"
                stl_rec["requested_unit_type"] = "MillimeterMeshUnit"
                stl_rec["actual_unit_type_enum"] = int(stl_opts.unitType)
                stl_rec["is_binary"] = True
                log(f"Exported Fusion STL {{key_name}}: {{stl_rec['size_bytes']}} bytes (unitType={{stl_rec['actual_unit_type_enum']}})")
            except Exception as exc_stl:
                stl_rec["error"] = str(exc_stl)
                log(f"Fusion STL export error ({{key_name}}): {{exc_stl}}")
            stl_exports[key_name] = stl_rec

        report["fusion_stl_exports_temp"] = stl_exports

        # ------------------------------------------------------------------
        # 6. Export .f3d Archive & Capture 6 Shaded Studio Views (1600x1000)
        # ------------------------------------------------------------------
        f3d_rec = {{"path": str(f3d_path), "success": False, "size_bytes": 0}}
        try:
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

        vp = app.activeViewport
        try:
            vp.visualStyle = adsk.core.VisualStyles.ShadedVisualStyle
        except Exception:
            pass

        rear_usb_target = (0.0, 6.4, -1.55)
        studio_views = [
            {{
                "name": "01_hero_iso",
                "mode": "perspective",
                "target": center,
                "direction": _dir(0.76, -0.94, 0.66),
                "up": up,
                "fov_deg": 32.0,
                "distance": diag * 1.68,
                "raytrace": True,
                "raytrace_env": "photobooth",
                "raytrace_brightness": 950.0,
                "raytrace_ground": True,
                "visibility": "all",
            }},
            {{
                "name": "02_bottom_iso",
                "mode": "perspective",
                "target": center,
                "direction": _dir(0.64, 0.86, -0.58),
                "up": up,
                "fov_deg": 32.0,
                "distance": diag * 1.52,
                "raytrace": True,
                "raytrace_env": "soft light",
                "raytrace_brightness": 1150.0,
                "raytrace_ground": False,
                "visibility": "all",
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
                "visibility": "all",
            }},
            {{
                "name": "04_rear_usb_bay",
                "mode": "perspective",
                "target": rear_usb_target,
                "direction": _dir(0.06, 0.99, -0.11),
                "up": up,
                "fov_deg": 28.0,
                "distance": 17.0,
                "raytrace": True,
                "raytrace_env": "soft light",
                "raytrace_brightness": 1150.0,
                "raytrace_ground": False,
                "visibility": "all",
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
                "visibility": "all",
            }},
            {{
                "name": "06_inserts_closeup",
                "mode": "perspective",
                "target": (10.5, -5.0, -0.15),
                "direction": _dir(0.45, -0.65, -0.78),
                "up": _dir(0.0, 0.78, -0.63),
                "fov_deg": 28.0,
                "distance": 15.5,
                "raytrace": False,
                "visibility": "top_and_top_inserts",
            }},
        ]

        shaded_results = []
        for vspec in studio_views:
            out_p = render_dir / f"{{vspec['name']}}.png"
            try:
                if vspec.get("visibility") == "top_and_top_inserts":
                    _set_visibility(
                        root,
                        entries,
                        visible_groups={{"top_case_3dp"}},
                        visible_subgroups={{"m3x4x3_case", "m3x4x3_plate_tab"}},
                    )
                else:
                    _set_visibility(root, entries, None)
                adsk.doEvents()
                ok, sz, _ = _capture_viewport(vp, vspec, out_p, 1600, 1000, ui=ui)
                shaded_results.append({{
                    "view": vspec["name"],
                    "mode": vspec["mode"],
                    "requested_resolution": "1600x1000",
                    "resolution": "1600x1000",
                    "visibility": vspec.get("visibility", "all"),
                    "path": str(out_p),
                    "success": ok,
                    "size_bytes": sz,
                }})
                log(f"Shaded view {{vspec['name']}}: ok={{ok}}, bytes={{sz}}")
            except Exception as exc_v:
                shaded_results.append({{
                    "view": vspec["name"],
                    "mode": vspec["mode"],
                    "requested_resolution": "1600x1000",
                    "resolution": "1600x1000",
                    "path": str(out_p),
                    "success": False,
                    "error": str(exc_v),
                }})
                log(f"Shaded view {{vspec['name']}} error: {{exc_v}}")

        # Restore ALL 34 bodies visible immediately before raytracing!
        _set_visibility(root, entries, None)
        adsk.doEvents()
        report["shaded_renders"] = shaded_results

        # ------------------------------------------------------------------
        # 7. Render Workspace & 3 Local Raytraced Studio Renders (Safe 2706 API)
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
            # Prefer Soft Light for uniform, hotspot-free studio wrap on matte graphite PA12
            preferred_env_tokens = (
                "soft light",
                "photobooth",
                "photo booth",
                "cool light",
                "warm light",
            )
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

            # Safe Fusion 2706 scene properties ONLY (never touch groundOffset/groundPosition/aspectRatio/resolution enum)
            for prop_name, prop_val in (
                ("brightness", 1000.0),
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
                view_bright = float(vspec.get("raytrace_brightness", 950.0))
                view_ground = bool(vspec.get("raytrace_ground", True))
                view_env_tok = vspec.get("raytrace_env", "photobooth").lower()
                view_env_obj = None
                for idx in range(envs.count):
                    e = envs.item(idx)
                    if view_env_tok in e.name.lower():
                        view_env_obj = e
                        break
                r_rec = {{
                    "view": vspec["name"],
                    "requested_resolution": "1280x800",
                    "resolution": "1280x800",
                    "quality": 60,
                    "environment": view_env_obj.name if view_env_obj is not None else raytrace_report["scene_settings"].get("environment"),
                    "brightness": view_bright,
                    "isGroundDisplayed": view_ground,
                    "isGroundReflections": False,
                    "path": str(out_p),
                    "success": False,
                }}
                t0 = time.time()
                try:
                    try:
                        if view_env_obj is not None:
                            ss.backgroundEnvironment = view_env_obj
                        ss.brightness = view_bright
                        ss.isGroundDisplayed = view_ground
                        ss.isGroundFlattened = True
                        ss.isGroundReflections = False
                        adsk.doEvents()
                    except Exception as exc_vs:
                        r_rec["scene_override_note"] = str(exc_vs)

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
                        f"bright={{view_bright}}, ground={{view_ground}}, elapsed={{elapsed}}s, bytes={{sz}}"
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
        # 8. Mandatory Safety Cleanup: Restore Grid & Close ONLY our 3DP doc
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


def _run_trimesh_stl_crosscheck(fusion_stl_map: Dict[str, Any]) -> Dict[str, Any]:
    """Run trimesh via uv python 3.12 to cross-check Fusion STLs vs CadQuery STLs."""
    pairs = {
        "top_case_3dp": {
            "fusion_stl": fusion_stl_map.get("top_case_3dp", {}).get("path"),
            "cadquery_stl": str(CQ_TOP_STL_PATH),
        },
        "bottom_case_3dp": {
            "fusion_stl": fusion_stl_map.get("bottom_case_3dp", {}).get("path"),
            "cadquery_stl": str(CQ_BOT_STL_PATH),
        },
    }
    trimesh_code = r'''
import json
import sys
from pathlib import Path
import trimesh

pairs = json.loads(sys.argv[1])

def inspect_mesh(path_str):
    p = Path(path_str)
    if not p.is_file():
        return {"exists": False, "error": f"File not found: {path_str}"}
    mesh = trimesh.load(str(p), force="mesh")
    bmin = [round(float(x), 4) for x in mesh.bounds[0]]
    bmax = [round(float(x), 4) for x in mesh.bounds[1]]
    bsize = [round(bmax[i] - bmin[i], 4) for i in range(3)]
    return {
        "exists": True,
        "file_size_bytes": p.stat().st_size,
        "is_watertight": bool(mesh.is_watertight),
        "is_winding_consistent": bool(mesh.is_winding_consistent),
        "is_volume": bool(mesh.is_volume),
        "euler_number": int(mesh.euler_number),
        "vertex_count": int(len(mesh.vertices)),
        "face_count": int(len(mesh.faces)),
        "volume_mm3": round(float(mesh.volume), 4),
        "volume_cm3": round(float(mesh.volume) / 1000.0, 6),
        "bbox_min_mm": bmin,
        "bbox_max_mm": bmax,
        "bbox_size_mm": bsize,
    }

out = {"status": "ok", "trimesh_version": trimesh.__version__, "parts": {}, "all_pass": True}
for part_name, cfg in pairs.items():
    f_info = inspect_mesh(cfg["fusion_stl"])
    c_info = inspect_mesh(cfg["cadquery_stl"])
    rec = {"fusion_stl": f_info, "cadquery_stl": c_info}
    if f_info.get("exists") and c_info.get("exists"):
        # Fusion STLExportOptions on BRepBody writes coordinates in Fusion internal cm unless scaled
        ratio_x = c_info["bbox_size_mm"][0] / f_info["bbox_size_mm"][0] if f_info["bbox_size_mm"][0] else 1.0
        if 9.5 <= ratio_x <= 10.5:
            lin_scale = 10.0
            vol_scale = 1000.0
            unit_note = "cm (Fusion API internal units; normalized x10 linear / x1000 volume to mm)"
        else:
            lin_scale = 1.0
            vol_scale = 1.0
            unit_note = "mm (native millimeter STL coordinates)"

        f_vol_mm3 = round(f_info["volume_mm3"] * vol_scale, 4)
        f_bmin_mm = [round(v * lin_scale, 4) for v in f_info["bbox_min_mm"]]
        f_bmax_mm = [round(v * lin_scale, 4) for v in f_info["bbox_max_mm"]]
        f_bsize_mm = [round(v * lin_scale, 4) for v in f_info["bbox_size_mm"]]
        f_info["raw_stl_units_detected"] = unit_note
        f_info["normalized_volume_mm3"] = f_vol_mm3
        f_info["normalized_volume_cm3"] = round(f_vol_mm3 / 1000.0, 6)
        f_info["normalized_bbox_min_mm"] = f_bmin_mm
        f_info["normalized_bbox_max_mm"] = f_bmax_mm
        f_info["normalized_bbox_size_mm"] = f_bsize_mm

        dv = f_vol_mm3 - c_info["volume_mm3"]
        dpct = (dv / c_info["volume_mm3"] * 100.0) if c_info["volume_mm3"] else 0.0
        max_bb_d = max(
            max(abs(f_bmin_mm[i] - c_info["bbox_min_mm"][i]) for i in range(3)),
            max(abs(f_bmax_mm[i] - c_info["bbox_max_mm"][i]) for i in range(3)),
        )
        ok = (
            f_info["is_watertight"]
            and f_info["is_winding_consistent"]
            and f_info["is_volume"]
            and abs(dpct) < 0.05
        )
        rec["comparison"] = {
            "fusion_stl_units_detected": unit_note,
            "fusion_volume_mm3": f_vol_mm3,
            "cadquery_volume_mm3": c_info["volume_mm3"],
            "delta_volume_mm3": round(dv, 4),
            "delta_volume_pct": round(dpct, 6),
            "abs_delta_volume_pct": round(abs(dpct), 6),
            "tolerance_pct": 0.05,
            "fusion_vertex_count": f_info["vertex_count"],
            "cadquery_vertex_count": c_info["vertex_count"],
            "fusion_face_count": f_info["face_count"],
            "cadquery_face_count": c_info["face_count"],
            "euler_match": f_info["euler_number"] == c_info["euler_number"],
            "max_abs_delta_bbox_mm": round(max_bb_d, 4),
            "pass": ok,
        }
        if not ok:
            out["all_pass"] = False
    else:
        rec["comparison"] = {"pass": False, "error": "missing_stl"}
        out["all_pass"] = False
    out["parts"][part_name] = rec

print(json.dumps(out, indent=2))
'''
    proc = subprocess.run(
        ["uv", "run", "--python", "3.12", "--with", "trimesh", "python", "-c", trimesh_code, json.dumps(pairs)],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if proc.returncode != 0:
        return {
            "status": "error",
            "returncode": proc.returncode,
            "stderr": proc.stderr[-2000:],
            "stdout": proc.stdout[-1000:],
            "all_pass": False,
        }
    return json.loads(proc.stdout.strip())


def _compare_vs_baseline_3dp(fusion_report: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, Any]:
    """Cross-kernel comparison between Autodesk ASM (Fusion) and OCCT (CadQuery) for 3DP."""
    base_3dp = baseline["variants"]["3dp"]
    brep = fusion_report.get("brep_audit", {})
    bodies = brep.get("bodies", [])
    mat_res = fusion_report.get("material_library_resolution", {})
    fusion_pa12_dens = mat_res.get("pa12", {}).get("density_g_cm3")
    fusion_sla_dens = mat_res.get("sla_tough_2000_reference", {}).get("density_g_cm3")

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

    # 1. Primary 3 parts: top_case_3dp, bottom_case_3dp, plate_3dp_m3
    for part_key in ("top_case_3dp", "bottom_case_3dp", "plate_3dp_m3"):
        b_part = base_3dp["parts"][part_key]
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
        }
        if part_key in ("top_case_3dp", "bottom_case_3dp"):
            rec["fusion_mjf_pa12_1p01_equiv_g"] = f_part.get("mass_mjf_pa12_1p01_equiv_g")
            rec["cadquery_mass_mjf_pa12_g"] = b_part["mass_mjf_pa12_g"]
            rec["fusion_sla_9000r_1p18_equiv_g"] = f_part.get("mass_sla_9000r_1p18_equiv_g")
            rec["cadquery_mass_sla_9000r_g"] = b_part["mass_sla_9000r_g"]
            rec["fusion_sla_tough2000_equiv_g"] = f_part.get("mass_fusion_sla_tough2000_equiv_g")
        else:
            rec["fusion_al6061_2p70_equiv_g"] = f_part.get("mass_al6061_2p70_equiv_g")
            rec["cadquery_mass_al6061_recommended_g"] = b_part["mass_al6061_recommended_g"]
            rec["fusion_brass_847_equiv_g"] = f_part.get("mass_brass_847_equiv_g")
            rec["fusion_brass_849_equiv_g"] = f_part.get("mass_brass_849_equiv_g")
            rec["fusion_mjf_pa12_1p01_equiv_g"] = f_part.get("mass_mjf_pa12_1p01_equiv_g")
            rec["fusion_sla_9000r_1p18_equiv_g"] = f_part.get("mass_sla_9000r_1p18_equiv_g")
        comparisons[part_key] = rec

    # 2. Heat-set inserts (17 total: 8 case M3 + 5 tab M3 + 4 UDB M2)
    f_inserts = [b for b in bodies if b["assembly_group"] == "heat_set_inserts_preview"]
    b_ins_grp = base_3dp["heat_set_inserts_groups"]
    f_ins_vol = sum(float(b["volume_mm3"]) for b in f_inserts)
    b_ins_vol = float(b_ins_grp["all_17x_total"]["total_volume_mm3"])
    d_ins_vol = f_ins_vol - b_ins_vol
    d_ins_pct = (d_ins_vol / b_ins_vol * 100.0) if b_ins_vol else 0.0
    max_abs_vol_pct = max(max_abs_vol_pct, abs(d_ins_pct))
    if abs(d_ins_pct) > 0.5:
        flags.append(f"heat_set_inserts_preview |delta_volume_pct|={abs(d_ins_pct):.4f}% > 0.5%")
    if len(f_inserts) != 17:
        flags.append(f"Heat-set insert count mismatch: Fusion={len(f_inserts)} vs expected=17")

    ins_subgroups = {}
    for sub_key, base_key in (
        ("m3x4x3_case", "m3x4x3_case_8x"),
        ("m3x4x3_plate_tab", "m3x4x3_plate_tab_5x"),
        ("m2x3p2x3_udb", "m2x3p2x3_udb_4x"),
    ):
        sub_b = [b for b in f_inserts if b.get("insert_subgroup") == sub_key]
        b_sub = b_ins_grp[base_key]
        sv = sum(float(x["volume_mm3"]) for x in sub_b)
        bv = float(b_sub["group_volume_mm3"])
        sdv = sv - bv
        sdp = (sdv / bv * 100.0) if bv else 0.0
        max_abs_vol_pct = max(max_abs_vol_pct, abs(sdp))
        ins_subgroups[base_key] = {
            "fusion_count": len(sub_b),
            "cadquery_count": b_sub["count"],
            "fusion_volume_mm3": round(sv, 4),
            "cadquery_volume_mm3": round(bv, 4),
            "delta_volume_mm3": round(sdv, 4),
            "delta_volume_pct": round(sdp, 6),
            "fusion_native_brass_mass_g": round(sum(float(x["mass_g"] or 0.0) for x in sub_b), 4),
            "cadquery_mass_brass_849_g": b_sub["group_mass_brass_849_g"],
        }

    comparisons["heat_set_inserts_preview"] = {
        "fusion_solid_count": len(f_inserts),
        "cadquery_solid_count": b_ins_grp["all_17x_total"]["count"],
        "fusion_volume_mm3": round(f_ins_vol, 4),
        "cadquery_volume_mm3": round(b_ins_vol, 4),
        "delta_volume_mm3": round(d_ins_vol, 4),
        "delta_volume_pct": round(d_ins_pct, 6),
        "fusion_native_brass_mass_g": round(sum(float(x["mass_g"] or 0.0) for x in f_inserts), 4),
        "cadquery_mass_brass_847_g": b_ins_grp["all_17x_total"]["total_mass_brass_847_g"],
        "cadquery_mass_brass_849_g": b_ins_grp["all_17x_total"]["total_mass_brass_849_g"],
        "bbox_comparison": _delta_bbox(_union_bbox_dict(f_inserts), b_ins_grp["overall_bbox"]),
        "subgroups": ins_subgroups,
    }

    # 3. Reference sub-assemblies: udb_c3_mounted & waffling60_envelope
    cnc_refs = baseline["variants"]["cnc"]["reference_assemblies"]
    for grp_key in ("udb_c3_mounted", "waffling60_envelope"):
        b_grp = base_3dp["reference_assemblies"][grp_key]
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
            "bbox_comparison": _delta_bbox(_union_bbox_dict(f_grp_bodies), cnc_refs[grp_key]["overall_bbox"]),
        }

    # 4. Overall assembly & Kit mass comparison (MJF PA12, Fusion HP PA12, SLA 9000R, Fusion Tough 2000)
    f_total_vol = float(brep.get("total_volume_mm3", 0.0))
    b_total_vol = float(base_3dp["total_assembly_geometry_volume_mm3"])
    d_tot_vol = f_total_vol - b_total_vol
    d_tot_pct = (d_tot_vol / b_total_vol * 100.0) if b_total_vol else 0.0
    max_abs_vol_pct = max(max_abs_vol_pct, abs(d_tot_pct))

    top_b = next((b for b in bodies if b["assembly_group"] == "top_case_3dp"), None)
    bot_b = next((b for b in bodies if b["assembly_group"] == "bottom_case_3dp"), None)
    plt_b = next((b for b in bodies if b["assembly_group"] == "plate_3dp_m3"), None)

    kit_mass: Dict[str, Any] = {}
    if top_b and bot_b and plt_b:
        shells_cm3 = top_b["volume_cm3"] + bot_b["volume_cm3"]
        plt_cm3 = plt_b["volume_cm3"]
        ins_cm3 = sum(x["volume_cm3"] for x in f_inserts)
        ins_mass_847 = ins_cm3 * 8.47
        ins_mass_849 = ins_cm3 * 8.49
        ins_mass_fusion = sum(float(x["mass_g"] or 0.0) for x in f_inserts)
        plt_mass_al = plt_cm3 * 2.70
        plt_mass_brass_847 = plt_cm3 * 8.47
        plt_mass_brass_849 = plt_cm3 * 8.49

        shells_mjf_1p01 = shells_cm3 * 1.01
        shells_sla_1p18 = shells_cm3 * 1.18
        shells_fusion_pa12 = (top_b["mass_g"] or 0.0) + (bot_b["mass_g"] or 0.0)
        shells_fusion_tough2000 = (shells_cm3 * fusion_sla_dens) if fusion_sla_dens else None

        kit_mass = {
            "densities_g_cm3": {
                "fusion_hp_pa12": fusion_pa12_dens,
                "jlc_mjf_pa12": 1.01,
                "fusion_formlabs_tough_2000": fusion_sla_dens,
                "jlc_sla_9000r": 1.18,
                "aluminum_6061": 2.70,
                "brass_baseline_847": 8.47,
                "brass_fusion_and_params_849": 8.49,
            },
            "shells_only_top_plus_bottom_g": {
                "fusion_hp_pa12_native": round(shells_fusion_pa12, 4),
                "jlc_mjf_pa12_1p01": round(shells_mjf_1p01, 4),
                "cadquery_mjf_pa12": base_3dp["totals"]["shells_only_top_plus_bottom"]["mass_mjf_pa12_g"],
                "fusion_sla_tough2000_equiv": round(shells_fusion_tough2000, 4) if shells_fusion_tough2000 else None,
                "jlc_sla_9000r_1p18": round(shells_sla_1p18, 4),
                "cadquery_sla_9000r": base_3dp["totals"]["shells_only_top_plus_bottom"]["mass_sla_9000r_g"],
            },
            "heat_set_inserts_17x_brass_g": {
                "fusion_native_brass": round(ins_mass_fusion, 4),
                "brass_849_equiv": round(ins_mass_849, 4),
                "brass_847_equiv": round(ins_mass_847, 4),
                "cadquery_brass_849": base_3dp["heat_set_inserts_groups"]["all_17x_total"]["total_mass_brass_849_g"],
            },
            "plate_3dp_m3_material_equivalents_g": {
                "al6061_2p70_recommended_fusion_native": plt_b["mass_g"],
                "al6061_2p70_equiv": round(plt_mass_al, 4),
                "brass_847_equiv": round(plt_mass_brass_847, 4),
                "brass_849_equiv": round(plt_mass_brass_849, 4),
                "mjf_pa12_1p01_equiv": round(plt_cm3 * 1.01, 4),
                "sla_9000r_1p18_equiv": round(plt_cm3 * 1.18, 4),
            },
            "full_kit_shells_17inserts_al6061_plate_g": {
                "fusion_native_hp_pa12_al_brass": round(shells_fusion_pa12 + ins_mass_fusion + (plt_b["mass_g"] or 0.0), 4),
                "jlc_mjf_pa12_al_brass_849": round(shells_mjf_1p01 + ins_mass_849 + plt_mass_al, 4),
                "cadquery_mjf_pa12_al_brass_849": base_3dp["totals"]["full_kit_with_al6061_plate_recommended"]["mass_mjf_pa12_al_plate_brass_849_g"],
                "jlc_sla_9000r_al_brass_849": round(shells_sla_1p18 + ins_mass_849 + plt_mass_al, 4),
                "cadquery_sla_9000r_al_brass_849": base_3dp["totals"]["full_kit_with_al6061_plate_recommended"]["mass_sla_9000r_al_plate_brass_849_g"],
                "fusion_sla_tough2000_al_brass_849": round(shells_fusion_tough2000 + ins_mass_849 + plt_mass_al, 4) if shells_fusion_tough2000 else None,
            },
            "full_kit_shells_17inserts_brass_plate_g": {
                "jlc_mjf_pa12_brass847": round(shells_mjf_1p01 + ins_mass_847 + plt_mass_brass_847, 4),
                "jlc_mjf_pa12_brass849": round(shells_mjf_1p01 + ins_mass_849 + plt_mass_brass_849, 4),
                "jlc_sla_9000r_brass849": round(shells_sla_1p18 + ins_mass_849 + plt_mass_brass_849, 4),
            },
        }

    invalid_solids = [b["label"] for b in bodies if not b.get("isValid", False)]
    if invalid_solids:
        flags.append(f"Invalid B-Rep solids: {invalid_solids}")
    if brep.get("solid_count") != base_3dp["expected_total_solid_count"]:
        flags.append(
            f"Solid count mismatch: Fusion={brep.get('solid_count')} vs expected={base_3dp['expected_total_solid_count']}"
        )

    return {
        "expected_solid_count": base_3dp["expected_total_solid_count"],
        "fusion_solid_count": brep.get("solid_count"),
        "solid_count_match": brep.get("solid_count") == base_3dp["expected_total_solid_count"],
        "expected_insert_count": 17,
        "fusion_insert_count": len(f_inserts),
        "insert_count_match": len(f_inserts) == 17,
        "all_solids_valid": bool(brep.get("all_solids_valid", False)),
        "max_abs_delta_volume_pct": round(max_abs_vol_pct, 6),
        "tolerance_volume_pct": 0.5,
        "overall_assembly": {
            "fusion_volume_mm3": round(f_total_vol, 4),
            "cadquery_volume_mm3": round(b_total_vol, 4),
            "delta_volume_mm3": round(d_tot_vol, 4),
            "delta_volume_pct": round(d_tot_pct, 6),
            "bbox_comparison": _delta_bbox(brep.get("overall_bbox"), base_3dp["overall_assembly_bbox"]),
        },
        "parts_and_groups": comparisons,
        "kit_mass_comparison": kit_mass,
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
    """Parse exact (width, height) directly from a PNG file IHDR header."""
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


def _analyze_png_batch(paths: List[Path]) -> Dict[str, Dict[str, Any]]:
    """Compute exact PNG dimensions + pixel luminance stats via uv python 3.12 + pillow + numpy."""
    code = r'''
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image

paths = json.loads(sys.argv[1])
out = {}
for p_str in paths:
    p = Path(p_str)
    if not p.is_file():
        out[p_str] = {"exists": False}
        continue
    with Image.open(p) as img:
        arr = np.asarray(img.convert("RGB"), dtype=np.float32)
        h, w = arr.shape[:2]
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
        n = float(w * h)
        pure_black = float(np.sum((r == 0) & (g == 0) & (b == 0))) / n * 100.0
        lum_lt_10 = float(np.sum(lum < 10.0)) / n * 100.0
        lum_lt_20 = float(np.sum(lum < 20.0)) / n * 100.0
        white_ge_250 = float(np.sum((r >= 250) & (g >= 250) & (b >= 250))) / n * 100.0
        pure_white = float(np.sum((r == 255) & (g == 255) & (b == 255))) / n * 100.0
        out[p_str] = {
            "exists": True,
            "width": int(w),
            "height": int(h),
            "actual_dimensions_px": f"{w}x{h}",
            "pixel_stats": {
                "mean_luminance": round(float(np.mean(lum)), 2),
                "pct_pure_black": round(pure_black, 3),
                "pct_lum_lt_10": round(lum_lt_10, 3),
                "pct_lum_lt_20": round(lum_lt_20, 3),
                "pct_white_clip_ge_250": round(white_ge_250, 3),
                "pct_pure_white_rgb255": round(pure_white, 3),
            },
        }
print(json.dumps(out))
'''
    proc = subprocess.run(
        [
            "uv",
            "run",
            "--python",
            "3.12",
            "--with",
            "pillow",
            "--with",
            "numpy",
            "python",
            "-c",
            code,
            json.dumps([str(p) for p in paths]),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if proc.returncode != 0:
        # Fallback to PNG header dimensions only if pillow fails
        fallback: Dict[str, Dict[str, Any]] = {}
        for p in paths:
            dims = _read_png_dimensions(p)
            fallback[str(p)] = {
                "exists": p.is_file(),
                "actual_dimensions_px": f"{dims[0]}x{dims[1]}" if dims else None,
                "pixel_stats_error": proc.stderr[-500:],
            }
        return fallback
    return json.loads(proc.stdout.strip())


def _sync_png_metadata(fusion_report: Dict[str, Any], png_meta: Dict[str, Dict[str, Any]]) -> None:
    """Populate exact PNG header dimensions and pixel stats across all report render entries."""
    def _apply(rec: Dict[str, Any]) -> None:
        p_str = rec.get("path")
        if not p_str:
            return
        p = Path(p_str)
        dims = _read_png_dimensions(p)
        meta = png_meta.get(str(p), {})
        actual_dim = f"{dims[0]}x{dims[1]}" if dims else meta.get("actual_dimensions_px")
        if actual_dim:
            rec["actual_dimensions_px"] = actual_dim
            rec["resolution"] = actual_dim
        if "pixel_stats" in meta:
            rec["pixel_stats"] = meta["pixel_stats"]

    for item in fusion_report.get("dfm_inspection", {}).get("items", []):
        _apply(item)
    for item in fusion_report.get("shaded_renders", []):
        _apply(item)
    for item in fusion_report.get("raytraced_renders", {}).get("renders", []):
        _apply(item)


def _verify_artifacts(png_meta: Dict[str, Dict[str, Any]] | None = None) -> Dict[str, Any]:
    expected_pngs = [
        DFM_DIR / "01_draft_overhang_top_z.png",
        DFM_DIR / "02_draft_overhang_bottom_z.png",
        DFM_DIR / "03_section_top_m3_inserts.png",
        DFM_DIR / "04_section_bottom_udb_m2_inserts.png",
        DFM_DIR / "05_section_bottom_m3_bhcs_relief.png",
        RENDER_DIR / "01_hero_iso.png",
        RENDER_DIR / "02_bottom_iso.png",
        RENDER_DIR / "03_side_profile.png",
        RENDER_DIR / "04_rear_usb_bay.png",
        RENDER_DIR / "05_top_plan.png",
        RENDER_DIR / "06_inserts_closeup.png",
        RENDER_DIR / "01_hero_iso_raytraced.png",
        RENDER_DIR / "02_bottom_iso_raytraced.png",
        RENDER_DIR / "04_rear_usb_bay_raytraced.png",
    ]
    files = []
    all_pngs_gt_10kb = True
    for p in expected_pngs:
        exists = p.exists()
        sz = p.stat().st_size if exists else 0
        ok_sz = exists and sz > 10240
        if not ok_sz:
            all_pngs_gt_10kb = False
        dims = _read_png_dimensions(p)
        meta = (png_meta or {}).get(str(p), {})
        f_rec: Dict[str, Any] = {
            "path": str(p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "exists": exists,
            "size_bytes": sz,
            "gt_10kb": ok_sz,
            "actual_dimensions_px": f"{dims[0]}x{dims[1]}" if dims else None,
        }
        if "pixel_stats" in meta:
            f_rec["pixel_stats"] = meta["pixel_stats"]
        files.append(f_rec)
    f3d_exists = F3D_PATH.exists()
    f3d_sz = F3D_PATH.stat().st_size if f3d_exists else 0
    return {
        "png_count_expected": len(expected_pngs),
        "png_count_valid_gt_10kb": sum(1 for f in files if f["gt_10kb"]),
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
    tmp_stl_dir = Path(tempfile.gettempdir()) / "misc60_fusion_stl_check"
    if tmp_stl_dir.exists():
        shutil.rmtree(tmp_stl_dir, ignore_errors=True)
    tmp_stl_dir.mkdir(parents=True, exist_ok=True)

    config = {
        "step_path": str(STEP_PATH),
        "render_dir": str(RENDER_DIR),
        "dfm_dir": str(DFM_DIR),
        "f3d_path": str(F3D_PATH),
        "tmp_stl_dir": str(tmp_stl_dir),
    }
    fusion_script = _build_fusion_script(config)

    try:
        print(f"[3DP Test Suite] Executing live Fusion 360 3DP pipeline on {STEP_PATH.name}...")
        t0 = time.time()
        client = FusionMCPClient(timeout=900)
        res = client.run_script(fusion_script, read_only=False, timeout=900, lock_timeout=600)
        host_elapsed = round(time.time() - t0, 2)

        if not res.get("success"):
            print(f"[3DP Test Suite] Fusion MCP execution FAILED after {host_elapsed}s:", file=sys.stderr)
            print(res.get("error") or res.get("message"), file=sys.stderr)
            return 1

        fusion_report = _extract_json_from_output(res.get("message", ""))
        fusion_report["host_elapsed_s"] = host_elapsed

        # Run trimesh cross-check on Fusion-exported high-refinement binary STLs vs CadQuery STLs
        print("[3DP Test Suite] Running trimesh watertight & volume cross-check on Fusion STLs...")
        stl_check = _run_trimesh_stl_crosscheck(fusion_report.get("fusion_stl_exports_temp", {}))
        stl_check["temp_stl_dir_cleaned"] = False
        fusion_report["stl_mesh_crosscheck"] = stl_check
    finally:
        # Always remove temporary Fusion-exported STL files outside repo
        if tmp_stl_dir.exists():
            shutil.rmtree(tmp_stl_dir, ignore_errors=True)

    if "stl_mesh_crosscheck" in fusion_report:
        fusion_report["stl_mesh_crosscheck"]["temp_stl_dir_cleaned"] = not tmp_stl_dir.exists()

    fusion_report["cross_kernel_comparison"] = _compare_vs_baseline_3dp(fusion_report, baseline)

    all_png_paths = [
        DFM_DIR / "01_draft_overhang_top_z.png",
        DFM_DIR / "02_draft_overhang_bottom_z.png",
        DFM_DIR / "03_section_top_m3_inserts.png",
        DFM_DIR / "04_section_bottom_udb_m2_inserts.png",
        DFM_DIR / "05_section_bottom_m3_bhcs_relief.png",
        RENDER_DIR / "01_hero_iso.png",
        RENDER_DIR / "02_bottom_iso.png",
        RENDER_DIR / "03_side_profile.png",
        RENDER_DIR / "04_rear_usb_bay.png",
        RENDER_DIR / "05_top_plan.png",
        RENDER_DIR / "06_inserts_closeup.png",
        RENDER_DIR / "01_hero_iso_raytraced.png",
        RENDER_DIR / "02_bottom_iso_raytraced.png",
        RENDER_DIR / "04_rear_usb_bay_raytraced.png",
    ]
    print("[3DP Test Suite] Reading exact PNG headers and computing pixel luminance stats...")
    png_meta = _analyze_png_batch(all_png_paths)
    _sync_png_metadata(fusion_report, png_meta)
    fusion_report["artifact_verification"] = _verify_artifacts(png_meta)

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
    ds = fusion_report.get("document_safety", {})
    av = fusion_report.get("artifact_verification", {})
    stl = fusion_report.get("stl_mesh_crosscheck", {})
    env = fusion_report.get("jlc3dp_build_envelopes", {})

    print("\n=== FUSION 360 JLC 3DP TEST SUITE SUMMARY ===")
    print(f"Status                : {fusion_report.get('status')} (host elapsed {host_elapsed}s)")
    print(f"Solids / Inserts      : {ck['fusion_solid_count']}/{ck['expected_solid_count']} solids, {ck['fusion_insert_count']}/{ck['expected_insert_count']} inserts (all_valid={ck['all_solids_valid']})")
    print(f"Max |delta V%|        : {ck['max_abs_delta_volume_pct']:.6f}% (pass={ck['cross_kernel_pass']})")
    if ck.get("flags"):
        print(f"FLAGS                 : {ck['flags']}")
    km = ck.get("kit_mass_comparison", {})
    if km:
        fk = km.get("full_kit_shells_17inserts_al6061_plate_g", {})
        print(f"Full Kit MJF PA12+Al  : {fk.get('jlc_mjf_pa12_al_brass_849')} g (Fusion HP PA12 native: {fk.get('fusion_native_hp_pa12_al_brass')} g)")
        print(f"Full Kit SLA 9000R+Al : {fk.get('jlc_sla_9000r_al_brass_849')} g (Fusion Tough 2000 equiv: {fk.get('fusion_sla_tough2000_al_brass_849')} g)")
    print(
        f"Interference Run A    : {ia_a.get('interference_count')} pairs "
        f"(structural={ia_a.get('cross_part_structural_volumetric_pairs_count')} / {ia_a.get('cross_part_structural_volumetric_mm3')} mm^3, "
        f"inserts={ia_a.get('heat_set_insert_press_in_pairs_count')} / {ia_a.get('heat_set_insert_press_in_mm3')} mm^3, "
        f"keepouts={ia_a.get('internal_waffling60_keepout_pairs_count')} / {ia_a.get('internal_waffling60_keepout_mm3')} mm^3)"
    )
    print(f"Interference Run B    : {ia_b.get('interference_count')} pairs (coinc={ia_b.get('coincident_face_pairs_count')}, vol={ia_b.get('volumetric_pairs_count')})")
    print(f"JLC Build Envelopes   : " + ", ".join(f"{k}={v.get('status')}" for k, v in env.items()))
    print(f"Fusion STL CrossCheck : all_pass={stl.get('all_pass')} (temp_cleaned={stl.get('temp_stl_dir_cleaned')})")
    for p_name, p_res in stl.get("parts", {}).items():
        cmp_d = p_res.get("comparison", {})
        f_s = p_res.get("fusion_stl", {})
        print(
            f"  STL {p_name:15s} : watertight={f_s.get('is_watertight')}, faces={f_s.get('face_count')}, "
            f"deltaV={cmp_d.get('delta_volume_pct')}%"
        )
    print(f"DFM Analyses          : {sum(1 for x in fusion_report.get('dfm_inspection', {}).get('items', []) if x.get('success'))}/5 OK")
    print(f"Shaded Renders        : {sum(1 for x in fusion_report.get('shaded_renders', []) if x.get('success'))}/6 OK")
    print(f"Raytraced Renders     : {sum(1 for x in fusion_report.get('raytraced_renders', {}).get('renders', []) if x.get('success'))}/3 OK")
    print(f"F3D Archive           : {av['f3d_archive']['exists']} ({av['f3d_archive']['size_bytes']} bytes)")
    print(f"All PNGs > 10 KB      : {av['all_pngs_gt_10kb']} ({av['png_count_valid_gt_10kb']}/{av['png_count_expected']})")
    print(f"Pre-existing Docs OK  : {ds.get('pre_existing_docs_intact')} (pre={ds.get('pre_existing_count')}, post={ds.get('post_existing_count')})")
    print(f"Report written to     : {REPORT_PATH}")

    return 0 if fusion_report.get("status") == "ok" and ds.get("pre_existing_docs_intact") else 1


if __name__ == "__main__":
    raise SystemExit(main())
