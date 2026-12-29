"""Generate all 6 high-resolution studio PNG renders for Miscellaneous60.

Runs cleanly from normal Python via:
    uv run --python 3.12 python scripts/render_views.py

It automatically:
  1. Exports fine temporary STLs of udb_c3_mounted.step and waffling60_envelope.step
     (split by solid for distinct materials) into renders/_meshes/.
  2. Launches Blender 5.3 headless (Cycles CPU) using this same script to render:
       - renders/01_hero_iso.png       (1600x1000)
       - renders/02_bottom_iso.png     (1600x1000)
       - renders/03_side_profile.png   (1600x1000)
       - renders/04_rear_usb_bay.png   (1600x1000)
       - renders/05_exploded.png       (1600x1000)
  3. Calls scripts/render_cross_sections.py to generate:
       - renders/06_cross_sections.png (2000x1200)
  4. Removes temporary renders/_meshes/ folder so no clutter remains.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

BLENDER_EXE = Path(r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe")
REPO_ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = REPO_ROOT / "export"
RENDERS_DIR = REPO_ROOT / "renders"
MESHES_DIR = RENDERS_DIR / "_meshes"

# Detect whether we are running inside Blender's embedded Python
try:
    import bpy  # type: ignore
    from mathutils import Euler, Matrix, Vector  # type: ignore

    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False


# ==============================================================================
# PART 1: HOST PYTHON ORCHESTRATOR (exports temp STLs, runs Blender + Matplotlib)
# ==============================================================================
def export_temp_stls() -> None:
    """Export fine separated STLs for udb_c3_mounted.step and waffling60_envelope.step."""
    import cadquery as cq

    if MESHES_DIR.exists():
        shutil.rmtree(MESHES_DIR)
    MESHES_DIR.mkdir(parents=True, exist_ok=True)

    # UDB C3 mounted (9 solids: PCB, USB-C shell, JST-SH header, 6 small SMD parts)
    udb = cq.importers.importStep(str(EXPORT_DIR / "udb_c3_mounted.step")).val()
    udb_solids = sorted(udb.Solids(), key=lambda s: s.Volume(), reverse=True)
    cq.exporters.export(
        udb_solids[0],
        str(MESHES_DIR / "udb_pcb.stl"),
        tolerance=0.01,
        angularTolerance=0.05,
    )
    cq.exporters.export(
        udb_solids[1],
        str(MESHES_DIR / "udb_usb.stl"),
        tolerance=0.008,
        angularTolerance=0.04,
    )
    cq.exporters.export(
        udb_solids[2],
        str(MESHES_DIR / "udb_jst.stl"),
        tolerance=0.01,
        angularTolerance=0.05,
    )
    if len(udb_solids) > 3:
        smd_cmp = cq.Compound.makeCompound(udb_solids[3:])
        cq.exporters.export(
            smd_cmp,
            str(MESHES_DIR / "udb_smd.stl"),
            tolerance=0.01,
            angularTolerance=0.05,
        )

    # Waffling60 envelope (5 solids: PCB, Kailh slab, CON301 USB, CON302 JST, U301 MCU)
    waf = cq.importers.importStep(str(EXPORT_DIR / "waffling60_envelope.step")).val()
    waf_solids = sorted(waf.Solids(), key=lambda s: s.Volume(), reverse=True)
    names = ["waf_pcb.stl", "waf_kailh.stl", "waf_con301.stl", "waf_con302.stl", "waf_u301.stl"]
    for sol, fname in zip(waf_solids, names):
        cq.exporters.export(
            sol,
            str(MESHES_DIR / fname),
            tolerance=0.02,
            angularTolerance=0.08,
        )
    print(f"Exported temporary STLs to {MESHES_DIR}")


def run_all() -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    export_temp_stls()

    only_views = os.environ.get("MISC60_VIEWS", "").strip()
    blender_cmd = [
        str(BLENDER_EXE),
        "--background",
        "--python",
        str(Path(__file__).resolve()),
    ]
    if only_views:
        blender_cmd.extend(["--", only_views])

    print("Running Blender 5.3 Cycles renders...")
    proc = subprocess.run(blender_cmd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Blender exited with code {proc.returncode}")

    # Clean up temporary STL meshes
    if MESHES_DIR.exists():
        shutil.rmtree(MESHES_DIR)
        print(f"Cleaned up temporary meshes: {MESHES_DIR}")

    # Generate 2D exact STEP cross-sections
    if not only_views or "06" in only_views:
        cross_script = REPO_ROOT / "scripts" / "render_cross_sections.py"
        if cross_script.exists():
            print("Running 2D cross-section render...")
            proc2 = subprocess.run(
                [sys.executable, str(cross_script)],
                check=False,
            )
            if proc2.returncode != 0:
                raise RuntimeError(f"render_cross_sections.py failed with code {proc2.returncode}")

    print("\n=== ALL RENDERS COMPLETE ===")
    for png in sorted(RENDERS_DIR.glob("*.png")):
        print(f"  {png.name:28s}  {png.stat().st_size:>10,} bytes")


# ==============================================================================
# PART 2: BLENDER 5.3 CYCLES RENDERER
# ==============================================================================
if IN_BLENDER:
    SCALE = 0.001  # mm -> meters
    TYPING_ANGLE_DEG = 7.5
    TYPING_ANGLE_RAD = math.radians(TYPING_ANGLE_DEG)
    Y_FRONT_CREASE = -57.15067
    Z_FRONT_CREASE = -10.800

    def hex_to_linear(hex_str: str) -> tuple[float, float, float, float]:
        s = hex_str.lstrip("#")
        vals = [int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

        def srgb_to_lin(c: float) -> float:
            return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

        return (srgb_to_lin(vals[0]), srgb_to_lin(vals[1]), srgb_to_lin(vals[2]), 1.0)

    def clear_scene() -> None:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    def make_metal_material(
        name: str,
        color_hex: str,
        metallic: float = 0.92,
        roughness: float = 0.25,
        noise_scale: float = 900.0,
        rough_var: float = 0.035,
        bump_strength: float = 0.02,
    ) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = hex_to_linear(color_hex)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        # Subtle bead-blasted anodized micro-texture
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = noise_scale
        noise.inputs["Detail"].default_value = 6.0
        noise.inputs["Roughness"].default_value = 0.65
        nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])

        map_r = nt.nodes.new("ShaderNodeMapRange")
        map_r.inputs["From Min"].default_value = 0.30
        map_r.inputs["From Max"].default_value = 0.70
        map_r.inputs["To Min"].default_value = max(0.04, roughness - rough_var)
        map_r.inputs["To Max"].default_value = min(0.95, roughness + rough_var)
        nt.links.new(noise.outputs["Fac"], map_r.inputs["Value"])
        nt.links.new(map_r.outputs["Result"], bsdf.inputs["Roughness"])

        bump = nt.nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = bump_strength
        bump.inputs["Distance"].default_value = 0.0002
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])

        return mat

    def make_dielectric_material(
        name: str,
        color_hex: str,
        roughness: float = 0.42,
        coat: float = 0.0,
        specular: float = 0.5,
    ) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = hex_to_linear(color_hex)
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = roughness
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = specular
        if coat > 0.0 and "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
            bsdf.inputs["Coat Roughness"].default_value = 0.30
        return mat

    def import_stl(path: Path, name: str, material: bpy.types.Material, split_deg: float = 28.0) -> bpy.types.Object:
        bpy.ops.wm.stl_import(filepath=str(path), global_scale=SCALE)
        obj = bpy.context.selected_objects[0]
        obj.name = name
        obj.data.materials.clear()
        obj.data.materials.append(material)

        # Smooth shading + sharp Edge Split > 28 deg for crisp CNC chamfers & fillets
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        # Apply global_scale so vertices are truly in meters before matrix_world is set
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bpy.ops.object.shade_smooth()

        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(split_deg)
        mod.use_edge_sharp = True

        return obj

    def setup_render_engine(width: int = 1600, height: int = 1000, samples: int = 56) -> None:
        scene = bpy.context.scene
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = samples
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.02
        scene.cycles.use_denoising = False
        scene.cycles.max_bounces = 6
        scene.cycles.diffuse_bounces = 3
        scene.cycles.glossy_bounces = 4
        scene.cycles.transmission_bounces = 2
        scene.cycles.transparent_max_bounces = 4
        scene.cycles.sample_clamp_indirect = 8.0
        scene.cycles.sample_clamp_direct = 15.0

        scene.render.resolution_x = width
        scene.render.resolution_y = height
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        scene.render.image_settings.compression = 15

        # Clean studio color management (AgX if available)
        try:
            scene.view_settings.view_transform = "AgX"
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            scene.view_settings.view_transform = "Filmic"
            scene.view_settings.look = "None"
        scene.view_settings.exposure = -0.35
        scene.view_settings.gamma = 1.0

    def setup_world(bg_hex: str = "#ECEEF2", strength: float = 0.55) -> None:
        world = bpy.data.worlds.new("StudioWorld")
        bpy.context.scene.world = world
        world.use_nodes = True
        nt = world.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputWorld")
        bg_cam = nt.nodes.new("ShaderNodeBackground")
        bg_cam.inputs["Color"].default_value = hex_to_linear(bg_hex)
        # Keep camera background clean soft studio grey-white under AgX
        bg_cam.inputs["Strength"].default_value = 1.35

        # Rich studio softbox reflection dome so metallic aluminum shows crisp bevel contrast
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        # Blender color_ramp starts with 2 elements [0] and [1]
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = hex_to_linear("#3E4652")
        ramp.color_ramp.elements[1].position = 0.50
        ramp.color_ramp.elements[1].color = hex_to_linear("#9AA4B2")
        e2 = ramp.color_ramp.elements.new(0.68)
        e2.color = hex_to_linear("#4B5563")
        e3 = ramp.color_ramp.elements.new(0.88)
        e3.color = hex_to_linear("#EDF2F7")
        nt.links.new(tex_coord.outputs["Generated"], sep_xyz.inputs["Vector"])
        nt.links.new(sep_xyz.outputs["Z"], ramp.inputs["Fac"])

        bg_light = nt.nodes.new("ShaderNodeBackground")
        bg_light.inputs["Strength"].default_value = strength
        nt.links.new(ramp.outputs["Color"], bg_light.inputs["Color"])

        lp = nt.nodes.new("ShaderNodeLightPath")
        mix = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(lp.outputs["Is Camera Ray"], mix.inputs["Fac"])
        nt.links.new(bg_light.outputs["Background"], mix.inputs[1])
        nt.links.new(bg_cam.outputs["Background"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    def add_area_light(
        name: str,
        location_mm: tuple[float, float, float],
        target_mm: tuple[float, float, float],
        energy: float,
        size_x_mm: float,
        size_y_mm: float | None = None,
        color_hex: str = "#FFFFFF",
    ) -> bpy.types.Object:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = hex_to_linear(color_hex)[:3]
        if size_y_mm is None:
            ldata.shape = "SQUARE"
            ldata.size = size_x_mm * SCALE
        else:
            ldata.shape = "RECTANGLE"
            ldata.size = size_x_mm * SCALE
            ldata.size_y = size_y_mm * SCALE
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.scene.collection.objects.link(lobj)
        lobj.location = Vector(location_mm) * SCALE
        direction = Vector(target_mm) * SCALE - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    def add_studio_floor(z_mm: float, color_hex: str = "#E6EAF0") -> bpy.types.Object:
        bpy.ops.mesh.primitive_plane_add(size=4.0, location=(0.0, 0.0, z_mm * SCALE))
        floor = bpy.context.active_object
        floor.name = "StudioFloor"
        mat = make_dielectric_material("FloorMat", color_hex, roughness=0.78, specular=0.25)
        floor.data.materials.append(mat)
        return floor

    def clear_lights_and_floor() -> None:
        for obj in list(bpy.data.objects):
            if obj.type in ("LIGHT", "CAMERA") or obj.name == "StudioFloor":
                bpy.data.objects.remove(obj, do_unlink=True)

    def make_camera(
        name: str,
        location_mm: tuple[float, float, float],
        target_mm: tuple[float, float, float],
        lens_mm: float = 85.0,
        ortho_scale_mm: float | None = None,
        up_axis: str = "Y",
    ) -> bpy.types.Object:
        cdata = bpy.data.cameras.new(name)
        cdata.clip_start = 0.001
        cdata.clip_end = 10.0
        if ortho_scale_mm is not None:
            cdata.type = "ORTHO"
            cdata.ortho_scale = ortho_scale_mm * SCALE
        else:
            cdata.type = "PERSP"
            cdata.lens = lens_mm
        cobj = bpy.data.objects.new(name, cdata)
        bpy.context.scene.collection.objects.link(cobj)
        cobj.location = Vector(location_mm) * SCALE
        direction = Vector(target_mm) * SCALE - cobj.location
        cobj.rotation_euler = direction.to_track_quat("-Z", up_axis).to_euler()
        bpy.context.scene.camera = cobj
        return cobj

    def set_group_pose(
        parts: dict[str, bpy.types.Object],
        tilt_desk: bool = False,
        z_offsets_mm: dict[str, float] | None = None,
    ) -> float:
        """Reset all parts to origin, optionally tilt +7.5 deg so bottom plane is horizontal Z=0.

        Returns the lowest Z coordinate in mm after transform.
        """
        rot = Matrix.Rotation(TYPING_ANGLE_RAD, 4, "X") if tilt_desk else Matrix.Identity(4)
        # Compute Z shift so bottom crease touches Z=0 when tilted
        z_shift_mm = 0.0
        if tilt_desk:
            p_crease = rot @ Vector((0.0, Y_FRONT_CREASE, Z_FRONT_CREASE))
            z_shift_mm = -p_crease.z

        for key, obj in parts.items():
            dz = (z_offsets_mm.get(key, 0.0) if z_offsets_mm else 0.0) * SCALE
            mat = Matrix.Translation((0.0, 0.0, z_shift_mm * SCALE + dz)) @ rot
            obj.matrix_world = mat

        bpy.context.view_layer.update()
        return 0.0 if tilt_desk else Z_FRONT_CREASE

    def build_scene_assets() -> tuple[dict[str, bpy.types.Object], dict[str, bpy.types.Material]]:
        mats = {
            "top": make_metal_material("AnodizedSilver", "#C8CFD8", metallic=0.90, roughness=0.25, noise_scale=4200.0, rough_var=0.03, bump_strength=0.012),
            "bot": make_metal_material("AnodizedPewter", "#66707D", metallic=0.92, roughness=0.27, noise_scale=4200.0, rough_var=0.03, bump_strength=0.014),
            "plate": make_metal_material("SandblastedBrass", "#C9A14A", metallic=0.95, roughness=0.27, noise_scale=4800.0, rough_var=0.03, bump_strength=0.014),
            "waf_pcb": make_dielectric_material("WafflingPCB", "#172520", roughness=0.40, coat=0.18),
            "waf_kailh": make_dielectric_material("KailhSlab", "#3E2D24", roughness=0.55),
            "udb_pcb": make_dielectric_material("UDBGreenPCB", "#145331", roughness=0.36, coat=0.22),
            "usb_steel": make_metal_material("BrushedStainless", "#DCE1E8", metallic=0.98, roughness=0.17, noise_scale=6000.0, rough_var=0.02, bump_strength=0.008),
            "jst_ivory": make_dielectric_material("JSTIvory", "#E6DEC8", roughness=0.48),
            "smd_dark": make_dielectric_material("SMDDark", "#1A1E24", roughness=0.48),
        }

        parts: dict[str, bpy.types.Object] = {}
        parts["top"] = import_stl(EXPORT_DIR / "misc60_top_wkl.stl", "TopCase", mats["top"])
        parts["bot"] = import_stl(EXPORT_DIR / "misc60_bottom.stl", "BottomCase", mats["bot"])
        parts["plate"] = import_stl(EXPORT_DIR / "misc60_plate_mx_wkl.stl", "PlateMX", mats["plate"])

        # UDB C3 sub-parts
        parts["udb_pcb"] = import_stl(MESHES_DIR / "udb_pcb.stl", "UDB_PCB", mats["udb_pcb"])
        parts["udb_usb"] = import_stl(MESHES_DIR / "udb_usb.stl", "UDB_USB", mats["usb_steel"])
        parts["udb_jst"] = import_stl(MESHES_DIR / "udb_jst.stl", "UDB_JST", mats["jst_ivory"])
        if (MESHES_DIR / "udb_smd.stl").exists():
            parts["udb_smd"] = import_stl(MESHES_DIR / "udb_smd.stl", "UDB_SMD", mats["smd_dark"])

        # Waffling60 envelope sub-parts
        parts["waf_pcb"] = import_stl(MESHES_DIR / "waf_pcb.stl", "Waf_PCB", mats["waf_pcb"])
        parts["waf_kailh"] = import_stl(MESHES_DIR / "waf_kailh.stl", "Waf_Kailh", mats["waf_kailh"])
        parts["waf_con301"] = import_stl(MESHES_DIR / "waf_con301.stl", "Waf_CON301", mats["usb_steel"])
        parts["waf_con302"] = import_stl(MESHES_DIR / "waf_con302.stl", "Waf_CON302", mats["jst_ivory"])
        parts["waf_u301"] = import_stl(MESHES_DIR / "waf_u301.stl", "Waf_U301", mats["smd_dark"])

        return parts, mats

    def render_to(filename: str) -> None:
        out_path = RENDERS_DIR / filename
        bpy.context.scene.render.filepath = str(out_path)
        bpy.ops.render.render(write_still=True)
        print(f"Rendered: {out_path} ({out_path.stat().st_size:,} bytes)")

    def run_blender_renders() -> None:
        RENDERS_DIR.mkdir(parents=True, exist_ok=True)
        only_arg = ""
        if "--" in sys.argv:
            idx = sys.argv.index("--")
            if idx + 1 < len(sys.argv):
                only_arg = sys.argv[idx + 1]
        requested = set(only_arg.split(",")) if only_arg else {"01", "02", "03", "04", "05"}

        clear_scene()
        setup_render_engine(1600, 1000, samples=56)
        setup_world("#ECEEF2", strength=0.50)
        parts, _mats = build_scene_assets()

        # ------------------------------------------------------------------
        # VIEW 1: 01_hero_iso.png (Front-left 3/4 isometric, resting on desk)
        # ------------------------------------------------------------------
        if "01" in requested:
            clear_lights_and_floor()
            set_group_pose(parts, tilt_desk=True)
            add_studio_floor(0.0, "#DFE4EB")

            # Balanced studio 3-point + chamfer strip light (meters-scaled wattages!)
            add_area_light("Key", (-460, -520, 440), (0, 5, 14), energy=6.5, size_x_mm=520, size_y_mm=340, color_hex="#FFFBF5")
            add_area_light("Fill", (520, -340, 260), (0, 5, 10), energy=2.2, size_x_mm=620, size_y_mm=360, color_hex="#E5EEFF")
            add_area_light("Rim", (160, 540, 310), (0, 10, 18), energy=4.8, size_x_mm=700, size_y_mm=220, color_hex="#FFFFFF")
            add_area_light("TopStrip", (-60, -140, 540), (0, 5, 18), energy=1.6, size_x_mm=760, size_y_mm=140, color_hex="#FFFFFF")

            bpy.context.scene.view_settings.exposure = -0.30
            bpy.context.scene.cycles.samples = 64
            make_camera("HeroCam", (-425, -495, 290), (0, 6, 13), lens_mm=70.0)
            render_to("01_hero_iso.png")

        # ------------------------------------------------------------------
        # VIEW 2: 02_bottom_iso.png (Underside 3/4 isometric showing wings & feet)
        # ------------------------------------------------------------------
        if "02" in requested:
            clear_lights_and_floor()
            set_group_pose(parts, tilt_desk=False)

            # Studio lights positioned beneath to sculpt 135 deg stepped side wings,
            # 4x rubber feet pockets, 8x M3 counterbores, and rear USB bay
            add_area_light("KeyBot", (460, 380, -380), (0, 5, -14), energy=6.0, size_x_mm=540, size_y_mm=360, color_hex="#FFFDF9")
            add_area_light("FillBot", (-500, -280, -320), (0, 5, -12), energy=2.8, size_x_mm=600, size_y_mm=380, color_hex="#E6EEFF")
            add_area_light("RimBot", (-140, 560, -180), (0, 40, -16), energy=3.8, size_x_mm=480, size_y_mm=200, color_hex="#FFFFFF")
            add_area_light("SideWing", (540, -100, -120), (100, 10, -14), energy=2.4, size_x_mm=420, size_y_mm=160, color_hex="#FFFFFF")

            bpy.context.scene.view_settings.exposure = -0.25
            bpy.context.scene.cycles.samples = 64
            make_camera("BottomCam", (405, 445, -310), (0, 6, -12), lens_mm=70.0)
            render_to("02_bottom_iso.png")

        # ------------------------------------------------------------------
        # VIEW 3: 03_side_profile.png (Pure right-side orthographic +X -> -X)
        # ------------------------------------------------------------------
        if "03" in requested:
            clear_lights_and_floor()
            set_group_pose(parts, tilt_desk=True)
            add_studio_floor(0.0, "#DFE4EB")

            # Clean raking lights to sharply define 5mm front bevel, 52.5/37.5 bevels, 0.8mm waist groove
            add_area_light("KeySide", (480, -220, 260), (0, 5, 16), energy=5.2, size_x_mm=420, size_y_mm=220, color_hex="#FFFDF8")
            add_area_light("FillSide", (480, 280, 90), (0, 15, 14), energy=1.8, size_x_mm=500, size_y_mm=200, color_hex="#E6EEFF")
            add_area_light("RimSide", (180, 20, 440), (0, 5, 22), energy=2.6, size_x_mm=280, size_y_mm=420, color_hex="#FFFFFF")
            add_area_light("LowBounce", (420, 40, -100), (0, 5, 4), energy=0.9, size_x_mm=420, size_y_mm=180, color_hex="#FFFFFF")

            bpy.context.scene.view_settings.exposure = -0.25
            bpy.context.scene.cycles.samples = 56
            make_camera("SideCam", (420, 6.0, 16.5), (0.0, 6.0, 16.5), ortho_scale_mm=162.0)
            render_to("03_side_profile.png")

        # ------------------------------------------------------------------
        # VIEW 4: 04_rear_usb_bay.png (Close-up rear-3/4 into trapezoidal USB bay)
        # ------------------------------------------------------------------
        if "04" in requested:
            clear_lights_and_floor()
            set_group_pose(parts, tilt_desk=True)
            # Compute transformed position of the USB-C receptacle center for exact framing
            rot = Matrix.Rotation(TYPING_ANGLE_RAD, 4, "X")
            p_crease = rot @ Vector((0.0, Y_FRONT_CREASE, Z_FRONT_CREASE))
            z_shift_mm = -p_crease.z
            usb_center_raw = Vector((0.0, 49.0, -16.2))
            usb_center_tilted = (rot @ usb_center_raw) + Vector((0.0, 0.0, z_shift_mm))
            target = (usb_center_tilted.x, usb_center_tilted.y, usb_center_tilted.z)

            add_studio_floor(0.0, "#DCE1E8")

            # Focused softboxes directly lighting inside the trapezoidal bay without blowing out
            add_area_light("BayKey", (140, 220, 110), target, energy=2.0, size_x_mm=160, size_y_mm=110, color_hex="#FFFDF8")
            add_area_light("BayFill", (-150, 210, 80), target, energy=1.1, size_x_mm=180, size_y_mm=110, color_hex="#E6EEFF")
            add_area_light("BayPort", (-15, 220, 16), target, energy=0.9, size_x_mm=100, size_y_mm=50, color_hex="#FFFFFF")
            add_area_light("BayTop", (0, 150, 240), target, energy=2.2, size_x_mm=280, size_y_mm=160, color_hex="#FFFFFF")

            bpy.context.scene.view_settings.exposure = -0.30
            bpy.context.scene.cycles.samples = 64
            # Closer to centerline so BOTH 45 deg bay cheeks and 100% of USB-C shell are visible!
            cam_pos = (target[0] + 19.0, target[1] + 74.0, target[2] + 5.5)
            make_camera("RearBayCam", cam_pos, (target[0], target[1] - 3.5, target[2] + 0.8), lens_mm=68.0)
            render_to("04_rear_usb_bay.png")

        # ------------------------------------------------------------------
        # VIEW 5: 05_exploded.png (Clean vertical exploded isometric)
        # ------------------------------------------------------------------
        if "05" in requested:
            clear_lights_and_floor()
            z_offsets = {
                "top": 90.0,
                "plate": 45.0,
                "waf_pcb": 15.0,
                "waf_kailh": 15.0,
                "waf_con301": 15.0,
                "waf_con302": 15.0,
                "waf_u301": 15.0,
                "udb_pcb": -15.0,
                "udb_usb": -15.0,
                "udb_jst": -15.0,
                "udb_smd": -15.0,
                "bot": -40.0,
            }
            set_group_pose(parts, tilt_desk=False, z_offsets_mm=z_offsets)

            add_area_light("ExpKey", (-480, -520, 480), (0, 6, 18), energy=7.2, size_x_mm=620, size_y_mm=420, color_hex="#FFFBF5")
            add_area_light("ExpFill", (520, -340, 260), (0, 6, 12), energy=2.8, size_x_mm=660, size_y_mm=420, color_hex="#E6EEFF")
            add_area_light("ExpRim", (200, 560, 320), (0, 10, 20), energy=4.5, size_x_mm=720, size_y_mm=260, color_hex="#FFFFFF")
            add_area_light("ExpUnder", (80, -320, -360), (0, 10, -25), energy=2.4, size_x_mm=620, size_y_mm=340, color_hex="#FFFFFF")

            bpy.context.scene.view_settings.exposure = -0.30
            bpy.context.scene.cycles.samples = 64
            make_camera("ExplodedCam", (-525, -580, 255), (0, 6, 16), lens_mm=70.0)
            render_to("05_exploded.png")

    run_blender_renders()
else:
    if __name__ == "__main__":
        run_all()
