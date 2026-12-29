"""Native Autodesk Fusion 360 studio pipeline for Miscellaneous60.

Run inside Autodesk Fusion 360:
    Shift+S -> Scripts and Add-Ins -> + -> select this script -> Run

What this script does:
    1. Resolves the repository root relative to ``__file__``.
    2. Prompts the user to select either:
         - CNC Aluminum variant: ``export/misc60_assembly.step``
         - JLC 3DP heat-set insert variant: ``export/3dp_jlc/misc60_3dp_assembly.step``
       (with safe file-dialog fallback if a file is missing or user chooses Browse).
       Supports optional headless invocation when ``context`` passes
       ``{"variant": "cnc"|"3dp", "step_path": "...", "headless": True}``.
    3. Imports the STEP assembly into a new Fusion Design.
    4. Classifies every occurrence and solid BRepBody by name heuristics with
       bounding-box / volume fallback, then assigns realistic Fusion 360
       physical materials and custom-tinted studio appearances.
    5. Runs native ``design.analyzeInterference(input)`` across all solid bodies
       (excluding flush coincident mating faces).
    6. Collects physical properties (mass in g, volume in cm^3, bounding box
       in mm, center of mass in mm) for every occurrence, body, and the total
       assembly, writing a structured report to ``docs/fusion360_report.json``.
    7. Configures a clean studio viewport, renders 5 high-resolution 1600x1000
       PNGs to ``renders/fusion360/``, and optionally saves a ready-to-render
       Fusion archive (``.f3d``) to ``renders/fusion360/``.

Optional post-import notes for Local Render / In-Canvas Raytracing and
Manufacture (CAM 3-axis / JLC3DP slicer export) are included at the bottom
of this module.
"""

from __future__ import annotations

import datetime
import json
import math
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import adsk.core
import adsk.fusion

# ------------------------------------------------------------------------------
# Repository paths & unit conversion constants
# ------------------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = REPO_ROOT / "docs" / "fusion360_report.json"
RENDER_DIR = REPO_ROOT / "renders" / "fusion360"

VARIANT_SPECS: Dict[str, Dict[str, Any]] = {
    "cnc": {
        "label": "CNC Aluminum (6061-T6)",
        "step_rel_path": Path("export") / "misc60_assembly.step",
        "f3d_name": "misc60_cnc_studio.f3d",
    },
    "3dp": {
        "label": "JLC 3DP Heat-Set Insert (PA12 Nylon)",
        "step_rel_path": Path("export") / "3dp_jlc" / "misc60_3dp_assembly.step",
        "f3d_name": "misc60_3dp_studio.f3d",
    },
}

RENDER_WIDTH = 1600
RENDER_HEIGHT = 1000

# Fusion 360 internal units: cm (length), kg (mass), cm^3 (volume), rad (angle)
CM_TO_MM = 10.0
KG_TO_G = 1000.0
CM3_TO_MM3 = 1000.0


# ------------------------------------------------------------------------------
# Logging helpers
# ------------------------------------------------------------------------------
def _log(
    app: Optional[adsk.core.Application],
    ui: Optional[adsk.core.UserInterface],
    message: str,
    log_buffer: Optional[List[str]] = None,
) -> None:
    """Write a diagnostic message to Fusion Text Commands palette and app log."""
    line = f"[misc60_studio] {message}"
    if log_buffer is not None:
        log_buffer.append(line)
    if ui is not None:
        try:
            palette = ui.palettes.itemById("TextCommands")
            if palette is not None:
                palette.writeText(line)
        except Exception:
            pass
    if app is not None:
        try:
            app.log(line)
        except Exception:
            pass


# ------------------------------------------------------------------------------
# Material & Appearance lookup / tinting utilities
# ------------------------------------------------------------------------------
def _iter_libraries(
    app: adsk.core.Application,
    prefer_keyword: str,
) -> List[adsk.core.MaterialLibrary]:
    """Return loaded material libraries ordered by preference keyword."""
    libs: List[adsk.core.MaterialLibrary] = []
    preferred: List[adsk.core.MaterialLibrary] = []
    others: List[adsk.core.MaterialLibrary] = []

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

    libs.extend(preferred)
    libs.extend(others)
    return libs


def _find_library_appearance(
    app: adsk.core.Application,
    design: adsk.fusion.Design,
    candidate_names: List[str],
    substring_fallbacks: List[str],
) -> Optional[adsk.core.Appearance]:
    """Search document and Fusion appearance libraries using exact then fuzzy names."""
    # 1. Check appearances already cached in the active document
    for name in candidate_names:
        try:
            hit = design.appearances.itemByName(name)
            if hit is not None:
                return hit
        except Exception:
            pass

    libs = _iter_libraries(app, "appearance")

    # 2. Exact match across libraries
    for name in candidate_names:
        for lib in libs:
            try:
                hit = lib.appearances.itemByName(name)
                if hit is not None:
                    return hit
            except Exception:
                continue

    # 3. Case-insensitive substring fallback across libraries
    for kw in substring_fallbacks:
        kw_low = kw.lower()
        for lib in libs:
            try:
                count = lib.appearances.count
                for idx in range(count):
                    item = lib.appearances.item(idx)
                    if kw_low in item.name.lower():
                        return item
            except Exception:
                continue

    return None


def _get_or_create_appearance(
    app: adsk.core.Application,
    design: adsk.fusion.Design,
    custom_name: str,
    candidate_names: List[str],
    substring_fallbacks: List[str],
    rgb: Optional[Tuple[int, int, int]] = None,
    roughness: Optional[float] = None,
) -> Optional[adsk.core.Appearance]:
    """Return a document-local appearance, optionally copying and tinting it."""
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

    # Safely apply optional RGB tint and roughness overrides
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
        # Leave base copy intact if specific schema lacks expected properties
        pass

    return doc_app


def _find_physical_material(
    app: adsk.core.Application,
    design: adsk.fusion.Design,
    candidate_names: List[str],
    substring_fallbacks: List[str],
) -> Optional[adsk.core.Material]:
    """Locate a physical material in the active document or Fusion Material Library."""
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
                count = lib.materials.count
                for idx in range(count):
                    item = lib.materials.item(idx)
                    if kw_low in item.name.lower():
                        return item
            except Exception:
                continue

    return None


def _build_material_palette(
    app: adsk.core.Application,
    design: adsk.fusion.Design,
    variant: str,
) -> Dict[str, Dict[str, Any]]:
    """Build role-keyed studio appearances and physical materials for the variant."""
    is_3dp = variant == "3dp"

    if is_3dp:
        top_app = _get_or_create_appearance(
            app,
            design,
            "Misc60_PA12_Charcoal_Top",
            ["Nylon 12", "PA 12", "Plastic - Matte (Black)", "Plastic - Matte (Gray)"],
            ["nylon", "matte (black)", "matte (gray)", "plastic"],
            rgb=(46, 48, 52),
            roughness=0.72,
        )
        bot_app = _get_or_create_appearance(
            app,
            design,
            "Misc60_PA12_Charcoal_Bottom",
            ["Nylon 12", "PA 12", "Plastic - Matte (Black)", "Plastic - Matte (Gray)"],
            ["nylon", "matte (black)", "matte (gray)", "plastic"],
            rgb=(40, 42, 46),
            roughness=0.76,
        )
        case_mat = _find_physical_material(
            app,
            design,
            ["Nylon 12", "Nylon 6/6", "Nylon", "ABS Plastic"],
            ["nylon 12", "nylon", "pa 12", "plastic"],
        )
    else:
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
            rgb=(196, 200, 206),
            roughness=0.34,
        )
        bot_app = _get_or_create_appearance(
            app,
            design,
            "Misc60_Ano_Slate_Alu",
            [
                "Aluminum - Anodized Glossy (Grey)",
                "Aluminum - Bead Blasted",
                "Aluminum - Satin",
            ],
            ["anodized", "bead blasted", "aluminum - satin", "aluminum"],
            rgb=(92, 98, 108),
            roughness=0.38,
        )
        case_mat = _find_physical_material(
            app,
            design,
            ["Aluminum 6061", "Aluminum", "Aluminum 6061-T6"],
            ["6061", "aluminum"],
        )

    plate_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Sandblasted_Brass",
        ["Brass - Satin", "Brass - Matte", "Brass - Brushed", "Brass - Polished"],
        ["brass - satin", "brass - brushed", "brass"],
        rgb=(198, 165, 96),
        roughness=0.40,
    )
    insert_app = _get_or_create_appearance(
        app,
        design,
        "Misc60_Knurled_Brass_Insert",
        ["Brass - Knurled", "Brass - Polished", "Brass - Satin"],
        ["brass - knurled", "brass - polished", "brass"],
        rgb=(214, 178, 92),
        roughness=0.26,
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

    return {
        "top_case": {"appearance": top_app, "material": case_mat},
        "bottom_case": {"appearance": bot_app, "material": case_mat},
        "plate": {"appearance": plate_app, "material": brass_mat},
        "pcb": {"appearance": pcb_app, "material": pcb_mat},
        "usb_shell": {"appearance": usb_app, "material": steel_mat},
        "insert": {"appearance": insert_app, "material": brass_mat},
        "generic": {"appearance": generic_app, "material": case_mat},
    }


# ------------------------------------------------------------------------------
# Variant selection & STEP import
# ------------------------------------------------------------------------------
def _prompt_for_step(
    ui: Optional[adsk.core.UserInterface],
    context: Optional[Dict[str, Any]],
) -> Tuple[Optional[str], Optional[str]]:
    """Return ``(variant, step_path)`` using context override or Fusion dialogs."""
    if isinstance(context, dict) and context.get("step_path"):
        req_variant = str(context.get("variant", "cnc")).lower()
        if req_variant not in VARIANT_SPECS:
            req_variant = "3dp" if "3dp" in str(context["step_path"]).lower() else "cnc"
        p = Path(str(context["step_path"]))
        if p.is_file():
            return req_variant, str(p)

    if isinstance(context, dict) and context.get("headless"):
        req_variant = str(context.get("variant", "cnc")).lower()
        if req_variant not in VARIANT_SPECS:
            req_variant = "cnc"
        candidate = REPO_ROOT / VARIANT_SPECS[req_variant]["step_rel_path"]
        if candidate.is_file():
            return req_variant, str(candidate)
        return None, None

    if ui is None:
        return None, None

    cnc_path = REPO_ROOT / VARIANT_SPECS["cnc"]["step_rel_path"]
    dp3_path = REPO_ROOT / VARIANT_SPECS["3dp"]["step_rel_path"]

    prompt_msg = (
        "Select the Miscellaneous60 assembly STEP variant to import:\n\n"
        f"  • YES    = CNC Aluminum ({cnc_path.name})\n"
        f"  • NO     = JLC 3DP Heat-Set Insert ({dp3_path.name})\n"
        "  • CANCEL = Browse manually for a .step/.stp file"
    )
    choice = ui.messageBox(
        prompt_msg,
        "Miscellaneous60 Fusion 360 Studio Pipeline",
        adsk.core.MessageBoxButtonTypes.YesNoCancelButtonType,
        adsk.core.MessageBoxIconTypes.QuestionIconType,
    )

    if choice == adsk.core.DialogResults.DialogYes:
        if cnc_path.is_file():
            return "cnc", str(cnc_path)
        ui.messageBox(
            f"CNC STEP not found at:\n{cnc_path}\n\nPlease browse to a STEP file.",
            "Missing STEP File",
            adsk.core.MessageBoxButtonTypes.OKButtonType,
            adsk.core.MessageBoxIconTypes.WarningIconType,
        )
        return _browse_step_file(ui, default_variant="cnc")

    if choice == adsk.core.DialogResults.DialogNo:
        if dp3_path.is_file():
            return "3dp", str(dp3_path)
        fallback_note = (
            f"\nFallback CNC assembly is available at:\n{cnc_path}"
            if cnc_path.is_file()
            else ""
        )
        ui.messageBox(
            f"JLC 3DP STEP not found at:\n{dp3_path}{fallback_note}\n\n"
            "Please select a STEP file manually.",
            "Missing 3DP STEP File",
            adsk.core.MessageBoxButtonTypes.OKButtonType,
            adsk.core.MessageBoxIconTypes.WarningIconType,
        )
        return _browse_step_file(ui, default_variant="3dp")

    # DialogCancel -> allow manual browse or clean abort
    return _browse_step_file(ui, default_variant="cnc")


def _browse_step_file(
    ui: adsk.core.UserInterface,
    default_variant: str = "cnc",
) -> Tuple[Optional[str], Optional[str]]:
    """Open Fusion file picker filtered to STEP files."""
    dlg = ui.createFileDialog()
    dlg.title = "Select Miscellaneous60 Assembly STEP File"
    dlg.isMultiSelectEnabled = False
    dlg.filter = "STEP Files (*.step;*.stp);;All Files (*.*)"
    export_dir = REPO_ROOT / "export"
    if export_dir.is_dir():
        dlg.initialDirectory = str(export_dir)
    if dlg.showOpen() != adsk.core.DialogResults.DialogOK:
        return None, None

    selected = Path(dlg.filename)
    low = str(selected).lower()
    if any(tok in low for tok in ("3dp", "jlc", "pa12", "insert")):
        variant = "3dp"
    elif "cnc" in low or "misc60_assembly" in low:
        variant = "cnc"
    else:
        variant = default_variant
    return variant, str(selected)


def _import_step_to_new_design(
    app: adsk.core.Application,
    step_path: str,
) -> Tuple[adsk.core.Document, adsk.fusion.Design]:
    """Import a STEP file into a new Fusion document and return ``(doc, design)``."""
    import_mgr = app.importManager
    step_opts = import_mgr.createSTEPImportOptions(step_path)
    step_opts.isViewFit = False
    doc = import_mgr.importToNewDocument(step_opts)
    if doc is None:
        raise RuntimeError(f"importToNewDocument returned None for {step_path}")
    doc.activate()
    design = adsk.fusion.Design.cast(app.activeProduct)
    if design is None:
        raise RuntimeError("Active product after STEP import is not a Fusion Design.")
    return doc, design


# ------------------------------------------------------------------------------
# Geometry & Bounding Box utilities
# ------------------------------------------------------------------------------
def _bbox_to_dict_mm(bb: adsk.core.BoundingBox3D) -> Dict[str, Any]:
    """Convert a Fusion BoundingBox3D (cm) to a JSON-friendly dict in mm."""
    min_mm = [round(bb.minPoint.x * CM_TO_MM, 3), round(bb.minPoint.y * CM_TO_MM, 3), round(bb.minPoint.z * CM_TO_MM, 3)]
    max_mm = [round(bb.maxPoint.x * CM_TO_MM, 3), round(bb.maxPoint.y * CM_TO_MM, 3), round(bb.maxPoint.z * CM_TO_MM, 3)]
    size_mm = [round(max_mm[i] - min_mm[i], 3) for i in range(3)]
    center_mm = [round(0.5 * (min_mm[i] + max_mm[i]), 3) for i in range(3)]
    return {"min_mm": min_mm, "max_mm": max_mm, "size_mm": size_mm, "center_mm": center_mm}


def _union_bbox(boxes: List[adsk.core.BoundingBox3D]) -> Optional[adsk.core.BoundingBox3D]:
    """Compute the axis-aligned union of one or more Fusion BoundingBox3D objects."""
    if not boxes:
        return None
    min_x = min(b.minPoint.x for b in boxes)
    min_y = min(b.minPoint.y for b in boxes)
    min_z = min(b.minPoint.z for b in boxes)
    max_x = max(b.maxPoint.x for b in boxes)
    max_y = max(b.maxPoint.y for b in boxes)
    max_z = max(b.maxPoint.z for b in boxes)
    return adsk.core.BoundingBox3D.create(
        adsk.core.Point3D.create(min_x, min_y, min_z),
        adsk.core.Point3D.create(max_x, max_y, max_z),
    )


def _get_physical_props_safe(entity: Any) -> Optional[adsk.fusion.PhysicalProperties]:
    """Retrieve high-accuracy physical properties with safe fallbacks."""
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


# ------------------------------------------------------------------------------
# Body collection, classification & appearance assignment
# ------------------------------------------------------------------------------
def _collect_assembly_bodies(
    root: adsk.fusion.Component,
) -> List[Dict[str, Any]]:
    """Collect every unique solid BRepBody in assembly context.

    Returns a list of entry dicts containing:
        - ``body``: assembly-context proxy (or root BRepBody)
        - ``raw_body``: underlying component BRepBody (for material/appearance)
        - ``occurrence``: owning Occurrence or None (for root-level bodies)
        - ``label``: human-readable hierarchical name
        - ``combined_key``: lowercased concatenation of occurrence/component/body names
        - ``bbox``: BoundingBox3D in assembly space (cm)
        - ``volume_cm3``: body volume in cm^3
    """
    entries: List[Dict[str, Any]] = []

    def _add_body(
        raw_body: adsk.fusion.BRepBody,
        occ: Optional[adsk.fusion.Occurrence],
    ) -> None:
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
            label = f"{occ_name}::{raw_body.name}"
            combined_key = f"{occ_name} {comp_name} {raw_body.name}".lower()
        else:
            asm_body = raw_body
            label = f"{root.name}::{raw_body.name}"
            combined_key = f"{root.name} {raw_body.name}".lower()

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

        entries.append(
            {
                "body": asm_body,
                "raw_body": raw_body,
                "occurrence": occ,
                "label": label,
                "combined_key": combined_key,
                "bbox": bb,
                "volume_cm3": vol_cm3,
            }
        )

    # Root-level solid bodies
    for idx in range(root.bRepBodies.count):
        _add_body(root.bRepBodies.item(idx), None)

    # Bodies inside all nested occurrences (in assembly space)
    all_occs = root.allOccurrences
    for o_idx in range(all_occs.count):
        occ = all_occs.item(o_idx)
        comp = occ.component
        for b_idx in range(comp.bRepBodies.count):
            _add_body(comp.bRepBodies.item(b_idx), occ)

    return entries


def _detect_up_axis_index(assembly_bb: Optional[adsk.core.BoundingBox3D]) -> int:
    """Detect vertical axis index (2 for Z-up, 1 for Y-up) from keyboard proportions."""
    if assembly_bb is None:
        return 2
    extents = [
        assembly_bb.maxPoint.x - assembly_bb.minPoint.x,
        assembly_bb.maxPoint.y - assembly_bb.minPoint.y,
        assembly_bb.maxPoint.z - assembly_bb.minPoint.z,
    ]
    # Miscellaneous60 is ~306.75 x 132.25 x 33.0 mm -> shortest axis is vertical
    return int(extents.index(min(extents)))


def _classify_body(
    entry: Dict[str, Any],
    udb_sorted_vols: List[float],
    assembly_bb: Optional[adsk.core.BoundingBox3D],
    up_idx: int,
) -> Tuple[str, str]:
    """Classify a solid body into a material role.

    Returns ``(role, classified_by)`` where role is one of:
    ``top_case``, ``bottom_case``, ``plate``, ``pcb``, ``usb_shell``, ``insert``, ``generic``.
    """
    key = entry["combined_key"]
    vol_cm3 = entry["volume_cm3"]

    # 1. Explicit name heuristics
    if any(tok in key for tok in ("insert", "heat_set", "heatset", "m3x4x3", "m2x3.2", "knurl")):
        return "insert", "name_heuristic"

    if any(tok in key for tok in ("top_case", "misc60_top", "top_wkl")):
        return "top_case", "name_heuristic"

    if any(tok in key for tok in ("bottom_case", "misc60_bottom", "bot_case")):
        return "bottom_case", "name_heuristic"

    if any(tok in key for tok in ("plate", "misc60_plate")):
        return "plate", "name_heuristic"

    if any(tok in key for tok in ("usb", "receptacle", "shield", "shell", "con301")):
        return "usb_shell", "name_heuristic"

    if any(tok in key for tok in ("udb", "udb_c3", "daughterboard")):
        # Inside ref/udb_c3.step, the 2nd largest solid (~0.098 cm^3) is the USB-C shell
        if len(udb_sorted_vols) >= 2 and abs(vol_cm3 - udb_sorted_vols[1]) < 0.015:
            return "usb_shell", "udb_volume_heuristic"
        return "pcb", "name_heuristic"

    if any(tok in key for tok in ("waffling", "pcb", "kailh", "mcu", "jst", "con302", "u301")):
        return "pcb", "name_heuristic"

    # 2. Bounding-box / volume fallback for generic STEP solid names (e.g., Solid1, Body1)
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

        # Tiny heat-set brass inserts: M3x4x3 (OD 4.0 x 3.0) & M2x3.2x3.0 (OD 3.2 x 3.0)
        if length_mm <= 5.0 and height_mm <= 4.5 and 0.005 <= vol_cm3 <= 0.08:
            return "insert", "bbox_volume_fallback"

        # USB-C receptacle metal shell (~9 x 7 x 3.2 mm)
        if 6.0 <= length_mm <= 13.0 and 5.0 <= width_mm <= 10.5 and 2.5 <= height_mm <= 5.0:
            return "usb_shell", "bbox_fallback"

        # Full-size thin MX plate vs Waffling60 PCB substrate (~285 x 94 x 1.5 mm)
        if length_mm >= 260.0 and width_mm >= 80.0 and height_mm <= 2.6:
            if center[up_idx] >= asm_center_up:
                return "plate", "bbox_fallback"
            return "pcb", "bbox_fallback"

        # Outer case halves (~306.75 x 132.25 mm)
        if length_mm >= 290.0 and width_mm >= 120.0:
            if center[up_idx] >= asm_center_up:
                return "top_case", "bbox_fallback"
            return "bottom_case", "bbox_fallback"

        # Daughterboard PCB (~20-35 mm)
        if 15.0 <= length_mm <= 45.0 and 10.0 <= width_mm <= 30.0 and height_mm <= 2.8:
            return "pcb", "bbox_fallback"

    return "generic", "fallback_default"


def _apply_materials_and_appearances(
    entries: List[Dict[str, Any]],
    palette: Dict[str, Dict[str, Any]],
    assembly_bb: Optional[adsk.core.BoundingBox3D],
    up_idx: int,
    log_fn: Any,
) -> Dict[str, int]:
    """Classify all solid bodies and assign physical materials + appearances."""
    # Pre-sort UDB volumes so the USB-C shell (2nd largest solid in udb_c3.step) is detected
    udb_vols = sorted(
        (e["volume_cm3"] for e in entries if "udb" in e["combined_key"]),
        reverse=True,
    )

    role_counts: Dict[str, int] = {}
    for entry in entries:
        role, reason = _classify_body(entry, udb_vols, assembly_bb, up_idx)
        entry["role"] = role
        entry["classified_by"] = reason
        role_counts[role] = role_counts.get(role, 0) + 1

        spec = palette.get(role, palette["generic"])
        raw_body: adsk.fusion.BRepBody = entry["raw_body"]
        asm_body: adsk.fusion.BRepBody = entry["body"]

        mat = spec.get("material")
        if mat is not None:
            try:
                raw_body.material = mat
            except Exception as exc:
                log_fn(f"Material assignment skipped on {entry['label']}: {exc}")

        app_obj = spec.get("appearance")
        if app_obj is not None:
            try:
                raw_body.appearance = app_obj
            except Exception:
                try:
                    asm_body.appearance = app_obj
                except Exception as exc:
                    log_fn(f"Appearance assignment skipped on {entry['label']}: {exc}")

    return role_counts


# ------------------------------------------------------------------------------
# Native interference analysis & physical properties report
# ------------------------------------------------------------------------------
def _run_interference_analysis(
    design: adsk.fusion.Design,
    entries: List[Dict[str, Any]],
    log_fn: Any,
) -> Dict[str, Any]:
    """Run Fusion native ``design.analyzeInterference`` across all solid bodies."""
    entities = adsk.core.ObjectCollection.create()
    body_labels: Dict[str, str] = {}

    for entry in entries:
        asm_body = entry["body"]
        entities.add(asm_body)
        try:
            body_labels[asm_body.entityToken] = entry["label"]
        except Exception:
            pass

    if entities.count < 2:
        return {
            "status": "skipped",
            "reason": "Fewer than 2 solid bodies found in assembly.",
            "body_count": entities.count,
            "interference_count": 0,
            "total_volume_cm3": 0.0,
            "total_volume_mm3": 0.0,
            "pairs": [],
        }

    def _entity_label(ent: Any) -> str:
        try:
            tok = ent.entityToken
            if tok in body_labels:
                return body_labels[tok]
        except Exception:
            pass
        return getattr(ent, "name", str(ent))

    try:
        inter_input = design.createInterferenceInput(entities)
        inter_input.areCoincidentFacesIncluded = False
        results = design.analyzeInterference(inter_input)
    except Exception as exc:
        log_fn(f"analyzeInterference failed: {exc}")
        return {
            "status": "error",
            "error": str(exc),
            "body_count": entities.count,
            "interference_count": 0,
            "total_volume_cm3": 0.0,
            "total_volume_mm3": 0.0,
            "pairs": [],
        }

    pairs: List[Dict[str, Any]] = []
    total_vol_cm3 = 0.0

    for idx in range(results.count):
        res = results.item(idx)
        vol_cm3 = 0.0
        if res.interferenceBody is not None:
            try:
                vol_cm3 = float(res.interferenceBody.volume)
            except Exception:
                vol_cm3 = 0.0
        total_vol_cm3 += vol_cm3
        pairs.append(
            {
                "entity_one": _entity_label(res.entityOne),
                "entity_two": _entity_label(res.entityTwo),
                "is_coincident_faces": bool(getattr(res, "isCoincidentFaces", False)),
                "volume_cm3": round(vol_cm3, 6),
                "volume_mm3": round(vol_cm3 * CM3_TO_MM3, 4),
            }
        )

    pairs.sort(key=lambda item: item["volume_mm3"], reverse=True)
    return {
        "status": "ok",
        "body_count": entities.count,
        "coincident_faces_included": False,
        "interference_count": len(pairs),
        "total_volume_cm3": round(total_vol_cm3, 6),
        "total_volume_mm3": round(total_vol_cm3 * CM3_TO_MM3, 4),
        "pairs": pairs,
    }


def _collect_physical_properties(
    root: adsk.fusion.Component,
    entries: List[Dict[str, Any]],
    assembly_bb: Optional[adsk.core.BoundingBox3D],
) -> Dict[str, Any]:
    """Collect physical properties for every occurrence, body, and the assembly total."""
    occurrence_reports: List[Dict[str, Any]] = []
    all_occs = root.allOccurrences
    for idx in range(all_occs.count):
        occ = all_occs.item(idx)
        props = _get_physical_props_safe(occ)
        try:
            occ_bb = occ.boundingBox
            bb_dict = _bbox_to_dict_mm(occ_bb)
        except Exception:
            bb_dict = None

        item: Dict[str, Any] = {
            "name": occ.fullPathName if hasattr(occ, "fullPathName") else occ.name,
            "component": occ.component.name,
            "bounding_box": bb_dict,
            "mass_g": None,
            "volume_cm3": None,
            "center_of_mass_mm": None,
        }
        if props is not None:
            try:
                com = props.centerOfMass
                item["mass_g"] = round(float(props.mass) * KG_TO_G, 4)
                item["volume_cm3"] = round(float(props.volume), 4)
                item["center_of_mass_mm"] = [
                    round(com.x * CM_TO_MM, 3),
                    round(com.y * CM_TO_MM, 3),
                    round(com.z * CM_TO_MM, 3),
                ]
            except Exception:
                pass
        occurrence_reports.append(item)

    body_reports: List[Dict[str, Any]] = []
    total_mass_g = 0.0
    total_volume_cm3 = 0.0
    for entry in entries:
        raw_body = entry["raw_body"]
        props = _get_physical_props_safe(entry["body"]) or _get_physical_props_safe(raw_body)
        bb = entry["bbox"]
        mass_g: Optional[float] = None
        vol_cm3 = float(entry["volume_cm3"])
        com_mm: Optional[List[float]] = None

        if props is not None:
            try:
                mass_g = round(float(props.mass) * KG_TO_G, 4)
                vol_cm3 = float(props.volume)
                com = props.centerOfMass
                com_mm = [
                    round(com.x * CM_TO_MM, 3),
                    round(com.y * CM_TO_MM, 3),
                    round(com.z * CM_TO_MM, 3),
                ]
            except Exception:
                pass

        if mass_g is not None:
            total_mass_g += mass_g
        total_volume_cm3 += vol_cm3

        body_reports.append(
            {
                "label": entry["label"],
                "role": entry.get("role", "generic"),
                "classified_by": entry.get("classified_by", "unknown"),
                "material": getattr(getattr(raw_body, "material", None), "name", None),
                "appearance": getattr(getattr(raw_body, "appearance", None), "name", None),
                "mass_g": mass_g,
                "volume_cm3": round(vol_cm3, 4),
                "bounding_box": _bbox_to_dict_mm(bb) if bb is not None else None,
                "center_of_mass_mm": com_mm,
            }
        )

    root_props = _get_physical_props_safe(root)
    asm_com_mm: Optional[List[float]] = None
    if root_props is not None:
        try:
            com = root_props.centerOfMass
            asm_com_mm = [
                round(com.x * CM_TO_MM, 3),
                round(com.y * CM_TO_MM, 3),
                round(com.z * CM_TO_MM, 3),
            ]
        except Exception:
            pass

    return {
        "assembly_summary": {
            "total_mass_g": round(total_mass_g, 3),
            "total_volume_cm3": round(total_volume_cm3, 4),
            "bounding_box": _bbox_to_dict_mm(assembly_bb) if assembly_bb is not None else None,
            "center_of_mass_mm": asm_com_mm,
            "occurrence_count": len(occurrence_reports),
            "solid_body_count": len(body_reports),
        },
        "occurrences": occurrence_reports,
        "bodies": body_reports,
    }


# ------------------------------------------------------------------------------
# Studio viewport & 5-camera rendering
# ------------------------------------------------------------------------------
def _vec_add(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vec_scale(a: Tuple[float, float, float], s: float) -> Tuple[float, float, float]:
    return (a[0] * s, a[1] * s, a[2] * s)


def _vec_norm(a: Tuple[float, float, float]) -> Tuple[float, float, float]:
    mag = math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])
    if mag < 1e-9:
        return (0.0, 0.0, 1.0)
    return (a[0] / mag, a[1] / mag, a[2] / mag)


def _render_studio_views(
    app: adsk.core.Application,
    root: adsk.fusion.Component,
    assembly_bb: adsk.core.BoundingBox3D,
    up_idx: int,
    log_fn: Any,
) -> List[Dict[str, Any]]:
    """Capture 5 studio PNG views at 1600x1000 into ``renders/fusion360/``."""
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    vp = app.activeViewport

    # Hide origin planes, construction geometry, and sketches for clean renders
    for attr in (
        "isOriginFolderLightBulbOn",
        "isConstructionFolderLightBulbOn",
        "isSketchFolderLightBulbOn",
    ):
        try:
            setattr(root, attr, False)
        except Exception:
            pass

    try:
        vp.visualStyle = adsk.core.VisualStyles.ShadedVisualStyle
    except Exception as exc:
        log_fn(f"Could not set ShadedVisualStyle: {exc}")

    min_pt = (assembly_bb.minPoint.x, assembly_bb.minPoint.y, assembly_bb.minPoint.z)
    max_pt = (assembly_bb.maxPoint.x, assembly_bb.maxPoint.y, assembly_bb.maxPoint.z)
    center = (
        0.5 * (min_pt[0] + max_pt[0]),
        0.5 * (min_pt[1] + max_pt[1]),
        0.5 * (min_pt[2] + max_pt[2]),
    )
    ext = (max_pt[0] - min_pt[0], max_pt[1] - min_pt[1], max_pt[2] - min_pt[2])
    diag = math.sqrt(ext[0] * ext[0] + ext[1] * ext[1] + ext[2] * ext[2])

    # Axis basis matching cad/params.py (Z-up: +X right, +Y rear/USB, +Z up)
    # with clean fallback if user's Fusion preference imports Y-up.
    if up_idx == 2:
        right = (1.0, 0.0, 0.0)
        back = (0.0, 1.0, 0.0)
        up = (0.0, 0.0, 1.0)
        depth_cm = ext[1]
        height_cm = ext[2]
    else:
        right = (1.0, 0.0, 0.0)
        back = (0.0, 0.0, -1.0)
        up = (0.0, 1.0, 0.0)
        depth_cm = ext[2]
        height_cm = ext[1]

    width_cm = ext[0]
    rear_usb_target = _vec_add(center, _vec_scale(back, 0.45 * depth_cm))
    rear_usb_target = _vec_add(rear_usb_target, _vec_scale(up, -0.10 * height_cm))

    def _dir(rx: float, by: float, uz: float) -> Tuple[float, float, float]:
        return _vec_norm(
            _vec_add(_vec_add(_vec_scale(right, rx), _vec_scale(back, by)), _vec_scale(up, uz))
        )

    views: List[Dict[str, Any]] = [
        {
            "name": "01_hero_iso",
            "mode": "perspective",
            "target": center,
            "direction": _dir(0.76, -0.94, 0.66),
            "up": up,
            "fov_deg": 32.0,
            "distance": diag * 1.48,
        },
        {
            "name": "02_bottom_iso",
            "mode": "perspective",
            "target": center,
            "direction": _dir(0.70, 0.88, -0.72),
            "up": up,
            "fov_deg": 32.0,
            "distance": diag * 1.50,
        },
        {
            "name": "03_side_profile",
            "mode": "orthographic",
            "target": center,
            "direction": right,
            "up": up,
            "distance": max(width_cm, diag) * 1.25,
            "extents": max(depth_cm * 1.35, height_cm * 3.0),
        },
        {
            "name": "04_rear_usb_bay",
            "mode": "perspective",
            "target": rear_usb_target,
            "direction": _dir(0.16, 1.00, 0.18),
            "up": up,
            "fov_deg": 28.0,
            "distance": max(depth_cm * 0.72, 6.0),
        },
        {
            "name": "05_top_plan",
            "mode": "orthographic",
            "target": center,
            "direction": up,
            "up": back,  # Spacebar at bottom, chunky forehead (+Y) at top
            "distance": max(diag * 1.4, 20.0),
            "extents": max(width_cm * 1.12, depth_cm * 1.65),
        },
    ]

    rendered: List[Dict[str, Any]] = []
    for spec in views:
        out_path = RENDER_DIR / f"{spec['name']}.png"
        cam = vp.camera
        cam.isSmoothTransition = False

        tgt = spec["target"]
        dvec = spec["direction"]
        uvec = spec["up"]
        eye = _vec_add(tgt, _vec_scale(dvec, spec["distance"]))

        if spec["mode"] == "perspective":
            cam.cameraType = adsk.core.CameraTypes.PerspectiveCameraType
            cam.perspectiveAngle = math.radians(float(spec["fov_deg"]))
        else:
            cam.cameraType = adsk.core.CameraTypes.OrthographicCameraType
            cam.viewExtents = float(spec["extents"])

        cam.target = adsk.core.Point3D.create(*tgt)
        cam.eye = adsk.core.Point3D.create(*eye)
        cam.upVector = adsk.core.Vector3D.create(*uvec)
        vp.camera = cam

        adsk.doEvents()
        vp.refresh()
        adsk.doEvents()

        ok = False
        try:
            ok = bool(vp.saveAsImageFile(str(out_path), RENDER_WIDTH, RENDER_HEIGHT))
        except Exception as exc:
            log_fn(f"Failed rendering {spec['name']}: {exc}")

        rendered.append(
            {
                "view": spec["name"],
                "mode": spec["mode"],
                "path": str(out_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                "resolution": f"{RENDER_WIDTH}x{RENDER_HEIGHT}",
                "success": ok,
            }
        )
        log_fn(f"Rendered {spec['name']} -> {out_path.name} (ok={ok})")

    return rendered


# ------------------------------------------------------------------------------
# Archive .f3d export
# ------------------------------------------------------------------------------
def _export_f3d_archive(
    design: adsk.fusion.Design,
    variant: str,
    log_fn: Any,
) -> Dict[str, Any]:
    """Export a ready-to-render Fusion archive (.f3d) into ``renders/fusion360/``."""
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    f3d_path = RENDER_DIR / VARIANT_SPECS[variant]["f3d_name"]
    try:
        export_mgr = design.exportManager
        f3d_opts = export_mgr.createFusionArchiveExportOptions(str(f3d_path))
        export_mgr.execute(f3d_opts)
        log_fn(f"Saved Fusion archive: {f3d_path}")
        return {
            "success": True,
            "path": str(f3d_path.relative_to(REPO_ROOT)).replace("\\", "/"),
        }
    except Exception as exc:
        log_fn(f"Optional .f3d export skipped: {exc}")
        return {
            "success": False,
            "path": str(f3d_path.relative_to(REPO_ROOT)).replace("\\", "/"),
            "error": str(exc),
        }


# ------------------------------------------------------------------------------
# Report writer
# ------------------------------------------------------------------------------
def _write_report(payload: Dict[str, Any]) -> None:
    """Persist structured JSON report to ``docs/fusion360_report.json``."""
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


# ------------------------------------------------------------------------------
# Entry point required by Autodesk Fusion 360
# ------------------------------------------------------------------------------
def run(context: Any) -> None:
    """Fusion 360 script entry point."""
    app: Optional[adsk.core.Application] = None
    ui: Optional[adsk.core.UserInterface] = None
    log_buffer: List[str] = []
    report: Dict[str, Any] = {
        "pipeline": "misc60_fusion360_studio_pipeline",
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": "starting",
        "repo_root": str(REPO_ROOT),
    }

    try:
        app = adsk.core.Application.get()
        ui = app.userInterface
        log_fn = lambda msg: _log(app, ui, msg, log_buffer)

        ctx_dict = context if isinstance(context, dict) else None
        variant, step_path = _prompt_for_step(ui, ctx_dict)
        if not variant or not step_path:
            log_fn("Cancelled by user; no STEP file imported.")
            return

        report["variant"] = variant
        report["variant_label"] = VARIANT_SPECS[variant]["label"]
        report["step_path"] = step_path
        log_fn(f"Starting studio pipeline for {VARIANT_SPECS[variant]['label']}: {step_path}")

        doc, design = _import_step_to_new_design(app, step_path)
        root = design.rootComponent
        report["document_name"] = doc.name
        report["design_type"] = str(design.designType)

        entries = _collect_assembly_bodies(root)
        boxes = [e["bbox"] for e in entries if e["bbox"] is not None]
        assembly_bb = _union_bbox(boxes)
        if assembly_bb is None:
            assembly_bb = root.boundingBox
        up_idx = _detect_up_axis_index(assembly_bb)
        report["detected_up_axis"] = "Z" if up_idx == 2 else "Y"
        log_fn(f"Collected {len(entries)} solid bodies (up axis={report['detected_up_axis']}).")

        # Assign realistic Fusion appearances and physical materials
        palette = _build_material_palette(app, design, variant)
        role_counts = _apply_materials_and_appearances(
            entries, palette, assembly_bb, up_idx, log_fn
        )
        report["material_role_counts"] = role_counts
        log_fn(f"Applied studio materials/appearances: {role_counts}")

        # Run native interference check across all solid bodies
        interference = _run_interference_analysis(design, entries, log_fn)
        report["interference_analysis"] = interference
        log_fn(
            "Interference check: "
            f"{interference['interference_count']} pair(s), "
            f"{interference['total_volume_mm3']:.4f} mm^3"
        )

        # Collect physical properties per occurrence, body, and assembly total
        phys = _collect_physical_properties(root, entries, assembly_bb)
        report["physical_properties"] = phys

        # Capture 5 studio PNG renders at 1600x1000
        renders = _render_studio_views(app, root, assembly_bb, up_idx, log_fn)
        report["renders"] = renders

        # Export optional .f3d archive ready for Cloud/Local Raytracing, Drawings, CAM
        report["f3d_archive"] = _export_f3d_archive(design, variant, log_fn)

        report["status"] = "ok"
        report["logs"] = log_buffer
        _write_report(report)
        log_fn(f"Wrote report to {REPORT_PATH}")

        ok_renders = sum(1 for r in renders if r["success"])
        summary_msg = (
            f"Miscellaneous60 Fusion 360 Studio Pipeline completed!\n\n"
            f"Variant: {VARIANT_SPECS[variant]['label']}\n"
            f"Solid bodies: {phys['assembly_summary']['solid_body_count']}\n"
            f"Total mass: {phys['assembly_summary']['total_mass_g']:.1f} g\n"
            f"Interferences: {interference['interference_count']} "
            f"({interference['total_volume_mm3']:.4f} mm^3)\n"
            f"Renders exported: {ok_renders}/{len(renders)} -> renders/fusion360/\n"
            f"Report saved: docs/fusion360_report.json"
        )
        if ui is not None and not (ctx_dict and ctx_dict.get("headless")):
            ui.messageBox(
                summary_msg,
                "Miscellaneous60 Studio Pipeline Complete",
                adsk.core.MessageBoxButtonTypes.OKButtonType,
                adsk.core.MessageBoxIconTypes.InformationIconType,
            )

    except Exception as exc:
        tb = traceback.format_exc()
        _log(app, ui, f"FATAL ERROR: {exc}\n{tb}", log_buffer)
        report["status"] = "error"
        report["error"] = str(exc)
        report["traceback"] = tb
        report["logs"] = log_buffer
        try:
            _write_report(report)
        except Exception:
            pass
        if ui is not None and not (isinstance(context, dict) and context.get("headless")):
            try:
                ui.messageBox(
                    f"Pipeline failed:\n{exc}\n\nFull traceback logged to Text Commands "
                    f"and docs/fusion360_report.json.",
                    "Miscellaneous60 Studio Pipeline Error",
                    adsk.core.MessageBoxButtonTypes.OKButtonType,
                    adsk.core.MessageBoxIconTypes.CriticalIconType,
                )
            except Exception:
                pass


# ==============================================================================
# OPTIONAL NEXT-STEP AUTOMATION NOTES (NOT AUTO-EXECUTED)
# ==============================================================================
# 1. Fusion Local Render / In-Canvas Raytracing:
#    Fusion's public Python API does not expose full Render-workspace raytracing
#    job controls (environment dome selection, sample count, denoiser, depth of
#    field). After running this script, switch to the Render workspace inside
#    Fusion using the saved ``misc60_<variant>_studio.f3d`` file:
#      - Scene Settings -> Environment Library: "Rim Highlights" or "Photo Booth"
#      - Brightness: 1000-1400 lx, Ground Plane ON, Flatten Ground ON
#      - Camera: Focal Length 55-85 mm, enable DOF focused on front-right bezel
#      - Render -> Local Render (or In-Canvas Render -> Final) at 2560x1600 PNG.
#
# 2. Fusion Manufacture (CAM 3-Axis 6061-T6 / JLC3DP Slicer Export):
#    For CNC (6061-T6):
#      - Switch to Manufacture workspace -> ``cam = adsk.cam.CAM.cast(doc.products.itemByProductType('CAMProductType'))``
#      - Create Top/Bottom Setup with WCS at center-top (Z=0 plate seating plane
#        or stock top) and 2 mm stock offset per side.
#      - Typical sequence: Face -> 3D Adaptive (Ø6 mm flat) -> 3D Contour/Parallel
#        (Ø3 mm ball/bull) -> Bore/Chamfer (Ø1.5 mm 90 deg spot/chamfer mill).
#    For JLC3DP (MJF/SLS PA12 or SLA 9000R):
#      - Right-click top_case / bottom_case -> Save As Mesh (Binary STL / 3MF,
#        Refinement: High) or use ``design.exportManager.createSTLExportOptions(body, path)``.
#      - Verify wall thickness (>= 1.5 mm PA12; >= 3.0 mm radial wall around
#        all 13x M3x4x3 and 4x M2x3.2x3.0 heat-set insert blind holes).
# ==============================================================================
