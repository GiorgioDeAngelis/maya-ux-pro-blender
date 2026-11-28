from __future__ import annotations

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty
from mathutils import Vector

MAYA_MATERIAL_CATALOG = (
    # Maya Classic Surface Shaders (10)
    ("LAMBERT1", "Lambert", "lambert1", "MAYA_CLASSIC", "Matte Maya diffuse shader (no specular)"),
    ("BLINN1", "Blinn", "blinn1", "MAYA_CLASSIC", "Soft metallic/plastic Maya Blinn highlight shader"),
    ("PHONG", "Phong", "phong1", "MAYA_CLASSIC", "Crisp glossy plastic Maya Phong shader"),
    ("PHONG_E", "Phong E", "phongE1", "MAYA_CLASSIC", "Controlled soft-highlight Maya PhongE shader"),
    ("ANISOTROPIC", "Anisotropic", "anisotropic1", "MAYA_CLASSIC", "Brushed anisotropic metal shader"),
    ("SURFACE_SHADER", "Surface Shader", "surfaceShader1", "MAYA_CLASSIC", "Unlit flat Maya Surface Shader (Emission)"),
    ("LAYERED_SHADER", "Layered Shader", "layeredShader1", "MAYA_CLASSIC", "Dual-layer mixed Principled shader stack"),
    ("RAMP_SHADER", "Ramp Shader", "rampShader1", "MAYA_CLASSIC", "Facing-angle ColorRamp Maya Ramp Shader"),
    ("OCEAN_WATER", "Ocean / Water", "oceanShader1", "MAYA_CLASSIC", "Refractive water surface with procedural waves"),
    ("USE_BACKGROUND", "Use Background", "useBackground1", "MAYA_CLASSIC", "Shadow-catcher matte background shader"),
    # Arnold / OpenPBR Shaders (11)
    ("STANDARD_SURFACE", "Standard Surface", "aiStandardSurface1", "ARNOLD_PBR", "Arnold/OpenPBR Principled standard surface"),
    ("CAR_PAINT", "Car Paint", "aiCarPaint1", "ARNOLD_PBR", "Metallic car paint with clearcoat & Voronoi flakes"),
    ("SKIN_SSS", "Skin SSS", "aiSkinSSS1", "ARNOLD_PBR", "Subsurface scattering skin shader"),
    ("STANDARD_HAIR", "Standard Hair", "aiStandardHair1", "ARNOLD_PBR", "Principled Hair BSDF shader"),
    ("GLASS_BASIC", "Glass", "maya_glass", "ARNOLD_PBR", "Refractive solid glass"),
    ("THIN_GLASS", "Thin Glass", "aiThinGlass1", "ARNOLD_PBR", "Thin-wall architectural window glass"),
    ("VELVET_FABRIC", "Velvet / Fabric", "aiVelvet1", "ARNOLD_PBR", "Soft cloth / velvet sheen shader"),
    ("AI_TOON", "Toon (aiToon)", "aiToon1", "ARNOLD_PBR", "Stepped cel-shaded toon shader"),
    ("AI_WIREFRAME", "Wireframe (aiWire)", "aiWireframe1", "ARNOLD_PBR", "Overlay wireframe edge render shader"),
    ("AI_AO", "Ambient Occlusion", "aiAmbientOcclusion1", "ARNOLD_PBR", "Ambient occlusion crevice shader"),
    ("AI_VOLUME", "Volume / Fog", "aiStandardVolume1", "ARNOLD_PBR", "Principled volumetric fog / cloud shader"),
    # LookDev Utility Shaders (3)
    ("CLAY_SCULPT", "Clay Sculpt", "maya_clay", "LOOKDEV", "Warm terracotta sculpt clay"),
    ("CHROME_CHECK", "Chrome Check", "maya_chrome", "LOOKDEV", "Mirror chrome reflection check"),
    ("UV_CHECKER", "UV Checker", "maya_uv_checker", "LOOKDEV", "Procedural 1024px Color Grid UV check"),
)

_CATALOG_MAP = {entry[0]: entry for entry in MAYA_MATERIAL_CATALOG}
_STUDIO_COL_NAME = "MayaStudioLights"


def _ensure_material_nodes(mat: bpy.types.Material):
    if not getattr(mat, "use_nodes", True):
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    return nt, out


def _new_principled(nt, out, location=(80, 0)) -> bpy.types.Node:
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = location
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return bsdf


def _set_input(node: bpy.types.Node, name: str, value):
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = value


def build_maya_material(preset: str, *, unique: bool = False) -> bpy.types.Material:
    """Return existing (when unique=False) or newly built native Blender node tree for any Maya/Arnold preset."""
    if preset not in _CATALOG_MAP:
        preset = "LAMBERT1"
    _pid, _label, base_name, _cat, _desc = _CATALOG_MAP[preset]

    if not unique:
        existing = bpy.data.materials.get(base_name)
        if existing is not None:
            return existing

    mat = bpy.data.materials.new(name=base_name)
    nt, out = _ensure_material_nodes(mat)

    if preset == "LAMBERT1":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.5, 0.5, 0.5, 1.0))
        _set_input(bsdf, "Roughness", 0.85)
        _set_input(bsdf, "Specular IOR Level", 0.0)
        _set_input(bsdf, "Diffuse Roughness", 0.5)
    elif preset == "BLINN1":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.48, 0.50, 0.53, 1.0))
        _set_input(bsdf, "Roughness", 0.22)
        _set_input(bsdf, "Specular IOR Level", 0.5)
        _set_input(bsdf, "Coat Weight", 0.4)
        _set_input(bsdf, "Coat Roughness", 0.15)
    elif preset == "PHONG":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.50, 0.50, 0.52, 1.0))
        _set_input(bsdf, "Roughness", 0.12)
        _set_input(bsdf, "Specular IOR Level", 0.65)
        _set_input(bsdf, "IOR", 1.5)
    elif preset == "PHONG_E":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.52, 0.52, 0.54, 1.0))
        _set_input(bsdf, "Roughness", 0.18)
        _set_input(bsdf, "Specular IOR Level", 0.55)
        _set_input(bsdf, "Coat Weight", 0.20)
        _set_input(bsdf, "Coat Roughness", 0.25)
    elif preset == "ANISOTROPIC":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.82, 0.84, 0.86, 1.0))
        _set_input(bsdf, "Metallic", 0.85)
        _set_input(bsdf, "Roughness", 0.25)
        _set_input(bsdf, "Anisotropic", 0.80)
        _set_input(bsdf, "Anisotropic Rotation", 0.0)
    elif preset == "SURFACE_SHADER":
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.location = (80, 0)
        _set_input(emit, "Color", (0.25, 0.65, 1.0, 1.0))
        _set_input(emit, "Strength", 1.0)
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    elif preset == "LAYERED_SHADER":
        b1 = nt.nodes.new("ShaderNodeBsdfPrincipled")
        b1.location = (-200, 180)
        _set_input(b1, "Base Color", (0.35, 0.35, 0.38, 1.0))
        _set_input(b1, "Roughness", 0.75)
        b2 = nt.nodes.new("ShaderNodeBsdfPrincipled")
        b2.location = (-200, -180)
        _set_input(b2, "Base Color", (0.82, 0.42, 0.16, 1.0))
        _set_input(b2, "Roughness", 0.18)
        _set_input(b2, "Coat Weight", 0.5)
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.location = (180, 0)
        mix.inputs["Fac"].default_value = 0.5
        nt.links.new(b1.outputs["BSDF"], mix.inputs[1])
        nt.links.new(b2.outputs["BSDF"], mix.inputs[2])
        nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    elif preset == "RAMP_SHADER":
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.location = (-520, 80)
        lw.inputs["Blend"].default_value = 0.4
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (-280, 80)
        ramp.color_ramp.elements[0].position = 0.15
        ramp.color_ramp.elements[0].color = (0.08, 0.18, 0.55, 1.0)
        e_mid = ramp.color_ramp.elements.new(0.6)
        e_mid.color = (0.20, 0.65, 0.95, 1.0)
        ramp.color_ramp.elements[-1].position = 0.95
        ramp.color_ramp.elements[-1].color = (0.95, 0.98, 1.0, 1.0)
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Roughness", 0.4)
        nt.links.new(lw.outputs["Facing"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    elif preset == "OCEAN_WATER":
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.location = (-520, -140)
        _set_input(noise, "Scale", 12.0)
        _set_input(noise, "Detail", 6.0)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (-240, -140)
        _set_input(bump, "Strength", 0.15)
        _set_input(bump, "Distance", 0.05)
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.75, 0.92, 0.98, 1.0))
        _set_input(bsdf, "Roughness", 0.02)
        _set_input(bsdf, "Transmission Weight", 1.0)
        _set_input(bsdf, "IOR", 1.333)
        nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    elif preset == "USE_BACKGROUND":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.28, 0.28, 0.28, 1.0))
        _set_input(bsdf, "Roughness", 0.95)
        _set_input(bsdf, "Specular IOR Level", 0.0)
    elif preset == "STANDARD_SURFACE":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.65, 0.65, 0.65, 1.0))
        _set_input(bsdf, "Roughness", 0.35)
        _set_input(bsdf, "Specular IOR Level", 0.5)
        _set_input(bsdf, "IOR", 1.5)
    elif preset == "CAR_PAINT":
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.location = (-520, -160)
        _set_input(vor, "Scale", 250.0)
        bump = nt.nodes.new("ShaderNodeBump")
        bump.location = (-240, -160)
        _set_input(bump, "Strength", 0.04)
        _set_input(bump, "Distance", 0.01)
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.55, 0.04, 0.06, 1.0))
        _set_input(bsdf, "Metallic", 0.85)
        _set_input(bsdf, "Roughness", 0.22)
        _set_input(bsdf, "Coat Weight", 1.0)
        _set_input(bsdf, "Coat Roughness", 0.03)
        _set_input(bsdf, "Coat IOR", 1.5)
        nt.links.new(vor.outputs["Distance"], bump.inputs["Height"])
        nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    elif preset == "SKIN_SSS":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.76, 0.54, 0.44, 1.0))
        _set_input(bsdf, "Roughness", 0.38)
        _set_input(bsdf, "Subsurface Weight", 0.6)
        _set_input(bsdf, "Subsurface Radius", (1.0, 0.35, 0.2))
        _set_input(bsdf, "Subsurface Scale", 0.02)
    elif preset == "STANDARD_HAIR":
        hair = nt.nodes.new("ShaderNodeBsdfHairPrincipled")
        hair.location = (80, 0)
        _set_input(hair, "Melanin", 0.6)
        _set_input(hair, "Melanin Redness", 0.25)
        _set_input(hair, "Roughness", 0.28)
        _set_input(hair, "Radial Roughness", 0.35)
        _set_input(hair, "Coat", 0.2)
        nt.links.new(hair.outputs["BSDF"], out.inputs["Surface"])
    elif preset == "GLASS_BASIC":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.95, 0.98, 1.0, 1.0))
        _set_input(bsdf, "Roughness", 0.05)
        _set_input(bsdf, "Transmission Weight", 0.95)
        _set_input(bsdf, "IOR", 1.45)
    elif preset == "THIN_GLASS":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.96, 0.99, 1.0, 1.0))
        _set_input(bsdf, "Roughness", 0.02)
        _set_input(bsdf, "Transmission Weight", 0.98)
        _set_input(bsdf, "IOR", 1.52)
        _set_input(bsdf, "Thin Wall", True)
    elif preset == "VELVET_FABRIC":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.18, 0.12, 0.32, 1.0))
        _set_input(bsdf, "Roughness", 0.85)
        _set_input(bsdf, "Specular IOR Level", 0.15)
        _set_input(bsdf, "Sheen Weight", 1.0)
        _set_input(bsdf, "Sheen Roughness", 0.45)
    elif preset == "AI_TOON":
        diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
        diff.location = (-520, 60)
        s2r = nt.nodes.new("ShaderNodeShaderToRGB")
        s2r.location = (-320, 60)
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (-120, 60)
        ramp.color_ramp.interpolation = "CONSTANT"
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (0.14, 0.20, 0.38, 1.0)
        e_mid = ramp.color_ramp.elements.new(0.25)
        e_mid.color = (0.35, 0.56, 0.86, 1.0)
        ramp.color_ramp.elements[-1].position = 0.72
        ramp.color_ramp.elements[-1].color = (0.85, 0.94, 1.0, 1.0)
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.location = (180, 60)
        _set_input(emit, "Strength", 1.0)
        nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])
        nt.links.new(s2r.outputs["Color"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    elif preset == "AI_WIREFRAME":
        wf = nt.nodes.new("ShaderNodeWireframe")
        wf.location = (-460, 120)
        _set_input(wf, "Size", 0.015)
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.location = (-200, 120)
        mix.inputs[6].default_value = (0.55, 0.55, 0.55, 1.0)
        mix.inputs[7].default_value = (0.04, 0.04, 0.06, 1.0)
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Roughness", 0.55)
        nt.links.new(wf.outputs["Factor"], mix.inputs[0])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    elif preset == "AI_AO":
        ao = nt.nodes.new("ShaderNodeAmbientOcclusion")
        ao.location = (-440, 80)
        _set_input(ao, "Distance", 1.0)
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.location = (-200, 80)
        ramp.color_ramp.elements[0].position = 0.25
        ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
        ramp.color_ramp.elements[-1].position = 0.95
        ramp.color_ramp.elements[-1].color = (0.95, 0.95, 0.95, 1.0)
        emit = nt.nodes.new("ShaderNodeEmission")
        emit.location = (140, 80)
        _set_input(emit, "Strength", 1.0)
        nt.links.new(ao.outputs["AO"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], emit.inputs["Color"])
        nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    elif preset == "AI_VOLUME":
        vol = nt.nodes.new("ShaderNodeVolumePrincipled")
        vol.location = (80, 0)
        _set_input(vol, "Color", (0.85, 0.88, 0.92, 1.0))
        _set_input(vol, "Density", 0.25)
        _set_input(vol, "Anisotropy", 0.3)
        nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    elif preset == "CLAY_SCULPT":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.55, 0.24, 0.16, 1.0))
        _set_input(bsdf, "Roughness", 0.55)
        _set_input(bsdf, "Specular IOR Level", 0.35)
    elif preset == "CHROME_CHECK":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Base Color", (0.92, 0.92, 0.94, 1.0))
        _set_input(bsdf, "Metallic", 1.0)
        _set_input(bsdf, "Roughness", 0.04)
    elif preset == "UV_CHECKER":
        bsdf = _new_principled(nt, out)
        _set_input(bsdf, "Roughness", 0.60)
        _set_input(bsdf, "Specular IOR Level", 0.3)
        img = bpy.data.images.get("MayaUVChecker")
        if img is None:
            img = bpy.data.images.new("MayaUVChecker", width=1024, height=1024)
            img.generated_type = "COLOR_GRID"
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.location = (-320, 220)
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    try:
        mat.preview_ensure()
    except Exception:
        pass
    return mat


def get_or_create_maya_material(preset: str) -> bpy.types.Material:
    """Return existing or newly created Maya starter Principled BSDF material."""
    return build_maya_material(preset, unique=False)


def assign_material_to_selection(
    context,
    mat: bpy.types.Material,
    *,
    shadow_catcher: bool = False,
) -> int:
    """Assign material to selected objects (slot 0) or selected faces in Edit Mode."""
    if mat is None:
        return 0

    if context.mode == "EDIT_MESH":
        objs = [
            o
            for o in (getattr(context, "objects_in_mode_unique_data", ()) or ())
            if o is not None and o.type == "MESH"
        ]
        if not objs and context.active_object is not None and context.active_object.type == "MESH":
            objs = [context.active_object]

        assigned_faces = 0
        for obj in objs:
            mats = obj.data.materials
            slot_idx = -1
            for idx, existing in enumerate(mats):
                if existing == mat:
                    slot_idx = idx
                    break
            if slot_idx < 0:
                mats.append(mat)
                slot_idx = len(mats) - 1

            bm = bmesh.from_edit_mesh(obj.data)
            for f in bm.faces:
                if f.select:
                    f.material_index = slot_idx
                    assigned_faces += 1
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
            obj.active_material_index = slot_idx
            if shadow_catcher and hasattr(obj, "is_shadow_catcher"):
                obj.is_shadow_catcher = True
        return assigned_faces

    targets = [
        o
        for o in (getattr(context, "selected_objects", ()) or ())
        if o is not None and o.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"}
    ]
    if (
        not targets
        and context.active_object is not None
        and context.active_object.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"}
    ):
        targets = [context.active_object]

    for obj in targets:
        if len(obj.data.materials) == 0:
            obj.data.materials.append(mat)
        else:
            obj.data.materials[0] = mat
        obj.active_material_index = 0
        if shadow_catcher and hasattr(obj, "is_shadow_catcher"):
            obj.is_shadow_catcher = True
    return len(targets)


class MAYA_UX_OT_assign_maya_material(bpy.types.Operator):
    """Assign a Maya or Arnold/OpenPBR preset material to selection (Objects or Edit Faces)."""

    bl_idname = "maya_ux.assign_maya_material"
    bl_label = "Assign Maya Material"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(
        name="Material Preset",
        items=[(pid, name, desc) for pid, name, _base, _cat, desc in MAYA_MATERIAL_CATALOG],
        default="LAMBERT1",
    )

    def execute(self, context):
        mat = get_or_create_maya_material(self.preset)
        count = assign_material_to_selection(
            context,
            mat,
            shadow_catcher=(self.preset == "USE_BACKGROUND"),
        )
        if count == 0:
            msg = (
                "Select faces to assign material in Edit Mode"
                if context.mode == "EDIT_MESH"
                else "Select at least one object"
            )
            self.report({"WARNING"}, msg)
            return {"CANCELLED"}
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.selected_material = mat.name
        target_lbl = "face(s)" if context.mode == "EDIT_MESH" else "object(s)"
        self.report({"INFO"}, f"Assigned '{mat.name}' to {count} {target_lbl}")
        return {"FINISHED"}


def _aim_light_at(light_obj: bpy.types.Object, target: Vector):
    direction = target - light_obj.location
    rot_quat = direction.to_track_quat("-Z", "Y")
    light_obj.rotation_euler = rot_quat.to_euler()


class MAYA_UX_OT_setup_studio_lighting(bpy.types.Operator):
    """Create or remove a 3-point Maya Studio Lighting rig around the selection."""

    bl_idname = "maya_ux.setup_studio_lighting"
    bl_label = "Toggle 3-Point Studio Lights"
    bl_options = {"REGISTER", "UNDO"}

    remove: BoolProperty(name="Remove Existing Lights", default=False)

    def execute(self, context):
        existing = bpy.data.collections.get(_STUDIO_COL_NAME)
        if existing is not None:
            for obj in list(existing.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(existing)
            if self.remove:
                self.report({"INFO"}, "Removed Maya Studio Lights")
                return {"FINISHED"}
            self.report({"INFO"}, "Removed Maya Studio Lights")
            return {"FINISHED"}

        if self.remove:
            return {"CANCELLED"}

        target = context.active_object.matrix_world.translation.copy() if context.active_object else Vector((0.0, 0.0, 0.0))
        col = bpy.data.collections.new(_STUDIO_COL_NAME)
        context.scene.collection.children.link(col)

        specs = (
            ("MayaKeyLight", Vector((4.5, -4.5, 5.0)), 250.0, 2.5, (1.0, 0.96, 0.90)),
            ("MayaFillLight", Vector((-5.0, -3.5, 2.5)), 90.0, 4.0, (0.82, 0.90, 1.0)),
            ("MayaRimLight", Vector((-2.5, 5.5, 4.5)), 180.0, 2.0, (0.95, 0.98, 1.0)),
        )
        for name, offset, energy, size, color in specs:
            ldata = bpy.data.lights.new(name=name, type="AREA")
            ldata.energy = energy
            ldata.size = size
            ldata.color = color
            lobj = bpy.data.objects.new(name, ldata)
            lobj.location = target + offset
            _aim_light_at(lobj, target)
            col.objects.link(lobj)

        self.report({"INFO"}, "Created 3-Point Maya Studio Lights")
        return {"FINISHED"}


CLASSES = (
    MAYA_UX_OT_assign_maya_material,
    MAYA_UX_OT_setup_studio_lighting,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
