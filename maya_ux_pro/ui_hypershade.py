from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, PointerProperty, StringProperty

from .ops_materials import (
    MAYA_MATERIAL_CATALOG,
    assign_material_to_selection,
    build_maya_material,
)

MAYA_NODE_CATALOG = (
    # 2D Textures (6)
    ("FILE", "File Texture", "TEX_2D", "Image Texture pre-wired with Texture Coordinate + Mapping (Place2dTexture)"),
    ("CHECKER", "Checker", "TEX_2D", "2D Checker procedural texture"),
    ("RAMP", "Ramp", "TEX_2D", "Gradient Texture wired into ColorRamp"),
    ("NOISE", "Noise", "TEX_2D", "Procedural Noise texture"),
    ("BRICK", "Grid / Brick", "TEX_2D", "Procedural Brick / Grid tile texture"),
    ("WAVE", "Cloth / Wave", "TEX_2D", "Procedural Wave / band texture"),
    # 3D Textures (4)
    ("FRACTAL", "Fractal", "TEX_3D", "High-detail multi-octave Fractal Noise"),
    ("VORONOI", "Cellular / Cloud", "TEX_3D", "3D Voronoi cellular texture"),
    ("MARBLE", "Marble", "TEX_3D", "Distorted diagonal wave Marble texture"),
    ("MAGIC", "Magic / Iridescent", "TEX_3D", "Procedural Magic color pattern"),
    # Utilities (8)
    ("PLACE2D", "Place2dTexture", "UTILITY", "Texture Coordinate (UV) wired into Mapping node"),
    ("BUMP2D", "Bump 2D", "UTILITY", "Bump node for height-to-normal conversion"),
    ("NORMAL_MAP", "Normal Map", "UTILITY", "Tangent-space Normal Map converter"),
    ("COLOR_CORRECT", "Color Correct (HSV)", "UTILITY", "Hue / Saturation / Value color correction"),
    ("BLEND_COLORS", "Blend Colors", "UTILITY", "RGBA Mix node for blending two colors"),
    ("MULTIPLY_DIVIDE", "Multiply Divide", "UTILITY", "RGBA Multiply Mix node"),
    ("SAMPLER_INFO", "Sampler Info", "UTILITY", "Layer Weight + Geometry shading info pair"),
    ("RANGE_REMAP", "Set Range / Remap", "UTILITY", "Map Range value remapper"),
)


def _is_user_material(mat: bpy.types.Material | None) -> bool:
    if mat is None:
        return False
    if getattr(mat, "is_grease_pencil", False):
        return False
    return mat.name != "Dots Stroke"


def _resolve_browser_material(context, explicit_name: str = "") -> bpy.types.Material | None:
    if explicit_name:
        mat = bpy.data.materials.get(explicit_name)
        if _is_user_material(mat):
            return mat
    hs = getattr(context.scene, "maya_hypershade", None)
    if hs is not None and hs.selected_material:
        mat = bpy.data.materials.get(hs.selected_material)
        if _is_user_material(mat):
            return mat
    active_obj = getattr(context, "active_object", None)
    if active_obj is not None and getattr(active_obj, "active_material", None) is not None:
        if _is_user_material(active_obj.active_material):
            return active_obj.active_material
    for mat in bpy.data.materials:
        if _is_user_material(mat):
            return mat
    return None


def _frame_hypershade_graph(win_ptr: int):
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return None
    for win in wm.windows:
        if win.as_pointer() != win_ptr:
            continue
        for area in win.screen.areas:
            if area.type == "NODE_EDITOR":
                region = next((r for r in area.regions if r.type == "WINDOW"), None)
                if region is None:
                    continue
                try:
                    with bpy.context.temp_override(window=win, area=area, region=region):
                        bpy.ops.node.view_all()
                except Exception:
                    pass
        break
    _activate_hypershade_tab_for_window(win_ptr)
    return None


def _sync_hypershade_graph(mat) -> None:
    """Pin the material's node tree in floating Hypershade windows so the graph shows even without an active object."""
    if mat is None or bpy.app.background:
        return
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return
    for win in list(wm.windows)[1:]:
        for area in win.screen.areas:
            if area.type == "NODE_EDITOR" and area.ui_type == "ShaderNodeTree":
                sp = area.spaces.active
                try:
                    sp.pin = True
                    if mat.node_tree is not None:
                        sp.node_tree = mat.node_tree
                except Exception:
                    pass
                for reg in area.regions:
                    if reg.type == "UI":
                        try:
                            reg.width = 250
                        except Exception:
                            pass
                win_ptr = win.as_pointer()
                bpy.app.timers.register(
                    lambda p=win_ptr: _frame_hypershade_graph(p), first_interval=0.3
                )
            elif area.type == "PROPERTIES":
                sp = area.spaces.active
                try:
                    sp.pin_id = mat
                except Exception:
                    pass
            area.tag_redraw()


class MayaHypershadeProps(bpy.types.PropertyGroup):
    """Scene settings and state for the Maya Hypershade Browser & Create panels."""

    search_filter: StringProperty(
        name="Search",
        description="Filter materials in the Hypershade Browser",
        default="",
        options={"TEXTEDIT_UPDATE"},
    )
    selected_material: StringProperty(
        name="Selected Material",
        description="Material currently inspected in Hypershade",
        default="",
    )
    create_category: EnumProperty(
        name="Category",
        items=[
            ("ALL", "All", "Show all Maya, Arnold/PBR, and LookDev materials"),
            ("MAYA_CLASSIC", "Maya", "Classic Maya surface shaders"),
            ("ARNOLD_PBR", "Arnold", "Arnold / OpenPBR modern shaders"),
            ("LOOKDEV", "LookDev", "LookDev diagnostic shaders"),
        ],
        default="ALL",
    )
    auto_assign: BoolProperty(
        name="Assign to Selection on Create",
        description="Automatically assign newly created materials to the current selection",
        default=True,
    )
    node_category: EnumProperty(
        name="Node Category",
        items=[
            ("TEX_2D", "2D Tex", "2D procedural & file textures"),
            ("TEX_3D", "3D Tex", "3D procedural textures"),
            ("UTILITY", "Utilities", "Shading, bump, and vector utilities"),
        ],
        default="TEX_2D",
    )
    auto_connect_node: BoolProperty(
        name="Auto-Connect to Shader",
        description="Automatically connect newly added Texture/Bump nodes to unlinked Principled BSDF sockets",
        default=False,
    )


def _activate_hypershade_tab_for_window(win_ptr: int):
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return None
    for win in wm.windows:
        if win.as_pointer() != win_ptr:
            continue
        for area in win.screen.areas:
            if area.type != "NODE_EDITOR":
                continue
            for reg in area.regions:
                if reg.type == "UI" and hasattr(reg, "active_panel_category"):
                    try:
                        reg.active_panel_category = "Hypershade"
                    except Exception:
                        pass
            area.tag_redraw()
        break
    return None


class MAYA_UX_OT_open_hypershade(bpy.types.Operator):
    """Open a dedicated floating Maya Hypershade window (Shader Graph + Browser Sidebar + Material Properties)."""

    bl_idname = "maya_ux.open_hypershade"
    bl_label = "Open Maya Hypershade"
    bl_options = {"REGISTER"}

    force_new: BoolProperty(name="Always Open New Window", default=False)

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        active_obj = getattr(context, "active_object", None)
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None and active_obj is not None and getattr(active_obj, "active_material", None) is not None:
            hs.selected_material = active_obj.active_material.name

        if bpy.app.background:
            self.report({"INFO"}, "Floating Maya Hypershade requires GUI mode (skipped in background)")
            return {"FINISHED"}

        wm = context.window_manager
        if not self.force_new and len(wm.windows) > 1:
            for win in wm.windows[1:]:
                for area in win.screen.areas:
                    if area.type == "NODE_EDITOR" and area.ui_type == "ShaderNodeTree":
                        _activate_hypershade_tab_for_window(win.as_pointer())
                        self.report({"INFO"}, "Floating Maya Hypershade is already open")
                        return {"FINISHED"}

        prev_ptrs = {w.as_pointer() for w in wm.windows}
        main_ptr = wm.windows[0].as_pointer() if wm.windows else 0
        bpy.ops.wm.window_new()
        new_wins = [w for w in wm.windows if w.as_pointer() not in prev_ptrs]
        if not new_wins or (main_ptr and new_wins[-1].as_pointer() == main_ptr):
            self.report({"WARNING"}, "Could not create floating Maya Hypershade window")
            return {"CANCELLED"}

        new_win = new_wins[-1]
        if new_win.screen.areas:
            main_area = max(new_win.screen.areas, key=lambda a: a.width * a.height)
            try:
                with context.temp_override(window=new_win, screen=new_win.screen, area=main_area):
                    bpy.ops.screen.area_split(direction="VERTICAL", factor=0.70)
            except Exception:
                pass

            sorted_areas = sorted(new_win.screen.areas, key=lambda a: a.x)
            left_area = sorted_areas[0]
            left_area.type = "NODE_EDITOR"
            left_area.ui_type = "ShaderNodeTree"
            space = left_area.spaces.active
            if space is not None:
                space.shader_type = "OBJECT"
                space.show_region_header = True
                space.show_region_ui = True
            for reg in left_area.regions:
                if reg.type == "UI" and hasattr(reg, "active_panel_category"):
                    try:
                        reg.active_panel_category = "Hypershade"
                    except Exception:
                        pass

            if len(sorted_areas) >= 2:
                right_area = sorted_areas[-1]
                right_area.type = "PROPERTIES"
                prop_space = right_area.spaces.active
                if prop_space is not None:
                    prop_space.show_region_header = True
                    mat = _resolve_browser_material(context)
                    if mat is not None and hasattr(prop_space, "pin_id"):
                        try:
                            prop_space.pin_id = mat
                        except Exception:
                            pass
                    try:
                        prop_space.context = "MATERIAL"
                    except (TypeError, ValueError):
                        pass

            win_ptr = new_win.as_pointer()
            bpy.app.timers.register(
                lambda ptr=win_ptr: _activate_hypershade_tab_for_window(ptr),
                first_interval=0.1,
            )

        _sync_hypershade_graph(_resolve_browser_material(context))
        self.report({"INFO"}, "Opened floating Maya Hypershade window")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_create_material(bpy.types.Operator):
    """Create a Maya or Arnold/OpenPBR material and optionally assign it to the selection."""

    bl_idname = "maya_ux.hypershade_create_material"
    bl_label = "Create Maya Material"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(
        name="Material Preset",
        items=[(pid, name, desc) for pid, name, _base, _cat, desc in MAYA_MATERIAL_CATALOG],
        default="STANDARD_SURFACE",
    )
    unique: BoolProperty(name="Create Unique Material", default=True)

    def execute(self, context):
        mat = build_maya_material(self.preset, unique=self.unique)
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.selected_material = mat.name
            _sync_hypershade_graph(mat)

        if hs is None or hs.auto_assign:
            assign_material_to_selection(
                context,
                mat,
                shadow_catcher=(self.preset == "USE_BACKGROUND"),
            )

        self.report({"INFO"}, f"Created Maya Hypershade material '{mat.name}'")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_select_material(bpy.types.Operator):
    """Select and graph a material in Hypershade's Shader Editor work area."""

    bl_idname = "maya_ux.hypershade_select_material"
    bl_label = "Graph Material"
    bl_options = {"REGISTER"}

    material_name: StringProperty(name="Material Name", default="")

    def execute(self, context):
        mat = _resolve_browser_material(context, self.material_name)
        if mat is None:
            self.report({"WARNING"}, "No material available to Graph")
            return {"CANCELLED"}

        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.selected_material = mat.name
            _sync_hypershade_graph(mat)

        active_obj = getattr(context, "active_object", None)
        if active_obj is not None and active_obj.data is not None and hasattr(active_obj.data, "materials"):
            for idx, existing in enumerate(active_obj.data.materials):
                if existing == mat:
                    active_obj.active_material_index = idx
                    break

        area = getattr(context, "area", None)
        if area is not None and area.type == "NODE_EDITOR":
            try:
                bpy.ops.node.view_all()
            except Exception:
                pass
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_assign_material(bpy.types.Operator):
    """Assign the selected Hypershade material to active objects or selected Edit faces."""

    bl_idname = "maya_ux.hypershade_assign_material"
    bl_label = "Assign Material to Selection"
    bl_options = {"REGISTER", "UNDO"}

    material_name: StringProperty(name="Material Name", default="")

    def execute(self, context):
        mat = _resolve_browser_material(context, self.material_name)
        if mat is None:
            self.report({"WARNING"}, "No material selected in Hypershade")
            return {"CANCELLED"}

        count = assign_material_to_selection(
            context,
            mat,
            shadow_catcher=mat.name.startswith("useBackground"),
        )
        if count == 0:
            self.report({"WARNING"}, "Select object(s) or faces to Assign Material")
            return {"CANCELLED"}

        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.selected_material = mat.name
            _sync_hypershade_graph(mat)
        target_lbl = "face(s)" if context.mode == "EDIT_MESH" else "object(s)"
        self.report({"INFO"}, f"Assigned '{mat.name}' to {count} {target_lbl}")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_select_objects(bpy.types.Operator):
    """Select all scene objects that use the chosen Hypershade material (Maya Select Objects with Material)."""

    bl_idname = "maya_ux.hypershade_select_objects"
    bl_label = "Select Objects with Material"
    bl_options = {"REGISTER", "UNDO"}

    material_name: StringProperty(name="Material Name", default="")

    def execute(self, context):
        mat = _resolve_browser_material(context, self.material_name)
        if mat is None:
            self.report({"WARNING"}, "No material selected in Hypershade")
            return {"CANCELLED"}

        if context.mode != "OBJECT":
            try:
                bpy.ops.object.mode_set(mode="OBJECT")
            except RuntimeError:
                pass

        for obj in context.view_layer.objects:
            obj.select_set(False)

        matched = []
        for obj in context.view_layer.objects:
            data = getattr(obj, "data", None)
            mats = getattr(data, "materials", None)
            if mats is not None and mat in list(mats):
                obj.select_set(True)
                matched.append(obj)

        if not matched:
            self.report({"INFO"}, f"No objects using '{mat.name}'")
            return {"CANCELLED"}

        context.view_layer.objects.active = matched[0]
        self.report({"INFO"}, f"Selected {len(matched)} object(s) using '{mat.name}'")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_duplicate_material(bpy.types.Operator):
    """Duplicate the selected material network cleanly (Maya Duplicate Shading Network)."""

    bl_idname = "maya_ux.hypershade_duplicate_material"
    bl_label = "Duplicate Shading Network"
    bl_options = {"REGISTER", "UNDO"}

    material_name: StringProperty(name="Material Name", default="")

    def execute(self, context):
        mat = _resolve_browser_material(context, self.material_name)
        if mat is None:
            self.report({"WARNING"}, "No material selected to Duplicate")
            return {"CANCELLED"}

        copy_mat = mat.copy()
        try:
            copy_mat.preview_ensure()
        except Exception:
            pass
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.selected_material = copy_mat.name
            _sync_hypershade_graph(copy_mat)
        self.report({"INFO"}, f"Duplicated '{mat.name}' -> '{copy_mat.name}'")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_delete_unused(bpy.types.Operator):
    """Remove unused scene materials with 0 users (Maya Edit > Delete Unused Nodes)."""

    bl_idname = "maya_ux.hypershade_delete_unused"
    bl_label = "Delete Unused Materials"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        removed = 0
        for mat in list(bpy.data.materials):
            if not _is_user_material(mat):
                continue
            if mat.users == 0 and not mat.use_fake_user:
                bpy.data.materials.remove(mat)
                removed += 1

        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None and hs.selected_material and bpy.data.materials.get(hs.selected_material) is None:
            hs.selected_material = ""

        self.report({"INFO"}, f"Deleted {removed} unused material(s)")
        return {"FINISHED"}


def _resolve_target_node_tree(context) -> tuple[bpy.types.Material | None, bpy.types.NodeTree | None]:
    space = getattr(context, "space_data", None)
    if space is not None and getattr(space, "type", "") == "NODE_EDITOR":
        edit_tree = getattr(space, "edit_tree", None)
        if edit_tree is not None and getattr(edit_tree, "bl_idname", "") == "ShaderNodeTree":
            space_id = getattr(space, "id", None)
            if isinstance(space_id, bpy.types.Material):
                return space_id, edit_tree
            mat = _resolve_browser_material(context)
            return mat, edit_tree

    mat = _resolve_browser_material(context)
    if mat is None:
        return None, None
    if not getattr(mat, "use_nodes", True):
        mat.use_nodes = True
    return mat, mat.node_tree


class MAYA_UX_OT_hypershade_add_node(bpy.types.Operator):
    """Insert a Maya-named 2D/3D Texture or Utility node network into the active Shader Graph."""

    bl_idname = "maya_ux.hypershade_add_node"
    bl_label = "Add Hypershade Node"
    bl_options = {"REGISTER", "UNDO"}

    node_preset: EnumProperty(
        name="Node Preset",
        items=[(pid, name, desc) for pid, name, _cat, desc in MAYA_NODE_CATALOG],
        default="FILE",
    )
    auto_connect: BoolProperty(name="Auto-Connect to Shader", default=False)

    def execute(self, context):
        mat, nt = _resolve_target_node_tree(context)
        if nt is None:
            self.report({"WARNING"}, "Create or select a Material before adding Hypershade nodes")
            return {"CANCELLED"}

        active = nt.nodes.active
        if active is not None:
            base_x = active.location.x - 300.0
            base_y = active.location.y
        else:
            base_x = -360.0
            base_y = 0.0

        created: list[bpy.types.Node] = []
        primary: bpy.types.Node
        out_sock_name = "Color"

        if self.node_preset == "FILE":
            tc = nt.nodes.new("ShaderNodeTexCoord")
            tc.location = (base_x - 420.0, base_y)
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.location = (base_x - 220.0, base_y)
            img = nt.nodes.new("ShaderNodeTexImage")
            img.location = (base_x, base_y)
            nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
            nt.links.new(mp.outputs["Vector"], img.inputs["Vector"])
            created = [tc, mp, img]
            primary = img
        elif self.node_preset == "RAMP":
            grad = nt.nodes.new("ShaderNodeTexGradient")
            grad.location = (base_x - 240.0, base_y)
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            ramp.location = (base_x, base_y)
            nt.links.new(grad.outputs["Fac"], ramp.inputs["Fac"])
            created = [grad, ramp]
            primary = ramp
        elif self.node_preset == "PLACE2D":
            tc = nt.nodes.new("ShaderNodeTexCoord")
            tc.location = (base_x - 220.0, base_y)
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.location = (base_x, base_y)
            nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
            created = [tc, mp]
            primary = mp
            out_sock_name = "Vector"
        elif self.node_preset == "SAMPLER_INFO":
            geo = nt.nodes.new("ShaderNodeNewGeometry")
            geo.location = (base_x, base_y + 120.0)
            lw = nt.nodes.new("ShaderNodeLayerWeight")
            lw.location = (base_x, base_y - 100.0)
            created = [geo, lw]
            primary = lw
            out_sock_name = "Facing"
        elif self.node_preset == "FRACTAL":
            n = nt.nodes.new("ShaderNodeTexNoise")
            n.location = (base_x, base_y)
            n.inputs["Scale"].default_value = 6.0
            n.inputs["Detail"].default_value = 10.0
            n.inputs["Roughness"].default_value = 0.65
            created = [n]
            primary = n
        elif self.node_preset == "MARBLE":
            w = nt.nodes.new("ShaderNodeTexWave")
            w.location = (base_x, base_y)
            w.wave_type = "BANDS"
            w.bands_direction = "DIAGONAL"
            w.inputs["Distortion"].default_value = 8.0
            w.inputs["Detail"].default_value = 6.0
            created = [w]
            primary = w
        elif self.node_preset == "BUMP2D":
            b = nt.nodes.new("ShaderNodeBump")
            b.location = (base_x, base_y)
            b.inputs["Strength"].default_value = 0.25
            b.inputs["Distance"].default_value = 0.05
            created = [b]
            primary = b
            out_sock_name = "Normal"
        elif self.node_preset == "BLEND_COLORS":
            m = nt.nodes.new("ShaderNodeMix")
            m.data_type = "RGBA"
            m.location = (base_x, base_y)
            created = [m]
            primary = m
            out_sock_name = ""
        elif self.node_preset == "MULTIPLY_DIVIDE":
            m = nt.nodes.new("ShaderNodeMix")
            m.data_type = "RGBA"
            m.blend_type = "MULTIPLY"
            m.inputs[0].default_value = 1.0
            m.location = (base_x, base_y)
            created = [m]
            primary = m
            out_sock_name = ""
        else:
            single_map = {
                "CHECKER": ("ShaderNodeTexChecker", "Color"),
                "NOISE": ("ShaderNodeTexNoise", "Color"),
                "BRICK": ("ShaderNodeTexBrick", "Color"),
                "WAVE": ("ShaderNodeTexWave", "Color"),
                "VORONOI": ("ShaderNodeTexVoronoi", "Color"),
                "MAGIC": ("ShaderNodeTexMagic", "Color"),
                "NORMAL_MAP": ("ShaderNodeNormalMap", "Normal"),
                "COLOR_CORRECT": ("ShaderNodeHueSaturation", "Color"),
                "RANGE_REMAP": ("ShaderNodeMapRange", "Result"),
            }
            node_id, out_sock_name = single_map[self.node_preset]
            n = nt.nodes.new(node_id)
            n.location = (base_x, base_y)
            created = [n]
            primary = n

        for node in nt.nodes:
            node.select = False
        for node in created:
            node.select = True
        nt.nodes.active = primary

        if self.auto_connect:
            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is not None:
                if out_sock_name == "Normal" and "Normal" in bsdf.inputs and not bsdf.inputs["Normal"].is_linked:
                    nt.links.new(primary.outputs["Normal"], bsdf.inputs["Normal"])
                elif self.node_preset in ("BLEND_COLORS", "MULTIPLY_DIVIDE"):
                    if "Base Color" in bsdf.inputs and not bsdf.inputs["Base Color"].is_linked:
                        nt.links.new(primary.outputs[2], bsdf.inputs["Base Color"])
                elif out_sock_name == "Color" and "Base Color" in bsdf.inputs and not bsdf.inputs["Base Color"].is_linked:
                    nt.links.new(primary.outputs["Color"], bsdf.inputs["Base Color"])

        if mat is not None:
            try:
                mat.preview_ensure()
            except Exception:
                pass
        self.report({"INFO"}, f"Added '{primary.name}' to Shader Graph")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_arrange_graph(bpy.types.Operator):
    """Topologically arrange shader nodes left-to-right from Material Output (Maya Rearrange Graph)."""

    bl_idname = "maya_ux.hypershade_arrange_graph"
    bl_label = "Rearrange Graph"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        _mat, nt = _resolve_target_node_tree(context)
        if nt is None or not nt.nodes:
            self.report({"WARNING"}, "No Shader Graph nodes to Rearrange")
            return {"CANCELLED"}

        sinks = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
        if not sinks:
            sinks = [n for n in nt.nodes if not any(o.is_linked for o in n.outputs)]
        if not sinks:
            sinks = [nt.nodes[-1]]

        depth: dict[bpy.types.Node, int] = {s: 0 for s in sinks}
        for _ in range(len(nt.nodes)):
            changed = False
            for link in nt.links:
                if link.to_node in depth:
                    cand = depth[link.to_node] + 1
                    if cand > depth.get(link.from_node, -1):
                        depth[link.from_node] = cand
                        changed = True
            if not changed:
                break

        max_depth = max(depth.values(), default=0)
        for node in nt.nodes:
            if node not in depth:
                depth[node] = max_depth + 1

        columns: dict[int, list[bpy.types.Node]] = {}
        for node, col in depth.items():
            columns.setdefault(col, []).append(node)

        for col, col_nodes in columns.items():
            col_nodes.sort(key=lambda n: (-n.location.y, n.name))
            total = len(col_nodes)
            x = 380.0 - col * 300.0
            for idx, node in enumerate(col_nodes):
                node.location.x = x
                node.location.y = (total - 1) * 130.0 - idx * 260.0

        area = getattr(context, "area", None)
        if area is not None and area.type == "NODE_EDITOR":
            try:
                bpy.ops.node.view_all()
            except Exception:
                pass
        self.report({"INFO"}, f"Rearranged {len(nt.nodes)} Shader Graph node(s)")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_set_preview_shape(bpy.types.Operator):
    """Switch the Hypershade Material Viewer swatch geometry shape (Ball, Sphere, Cube, Cloth, Hair, Flat)."""

    bl_idname = "maya_ux.hypershade_set_preview_shape"
    bl_label = "Set Preview Shape"
    bl_options = {"REGISTER"}

    shape: EnumProperty(
        name="Preview Shape",
        items=[
            ("SHADERBALL", "Ball", "Shaderball preview mesh"),
            ("SPHERE", "Sphere", "Sphere preview mesh"),
            ("CUBE", "Cube", "Cube preview mesh"),
            ("CLOTH", "Cloth", "Cloth drape preview mesh"),
            ("HAIR", "Hair", "Hair strand preview mesh"),
            ("FLUID", "Fluid", "Fluid preview mesh"),
            ("FLAT", "Flat", "Flat 2D shader plane"),
        ],
        default="SHADERBALL",
    )
    material_name: StringProperty(name="Material Name", default="")

    def execute(self, context):
        mat = _resolve_browser_material(context, self.material_name)
        if mat is None:
            self.report({"WARNING"}, "No active Material to change preview shape")
            return {"CANCELLED"}

        mat.preview_render_type = self.shape
        try:
            mat.update_tag()
        except Exception:
            pass
        wm = getattr(context, "window_manager", None)
        if wm is not None:
            for win in wm.windows:
                for area in getattr(win.screen, "areas", ()):
                    for reg in area.regions:
                        reg.tag_redraw()
                    area.tag_redraw()
        return {"FINISHED"}


class NODE_PT_maya_hypershade_browser(bpy.types.Panel):
    """Maya Hypershade Material Browser, Live Swatch Preview, and Assign/Graph actions."""

    bl_label = "Browser (Materials)"
    bl_idname = "NODE_PT_maya_hypershade_browser"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "Hypershade"

    @classmethod
    def poll(cls, context):
        space = getattr(context, "space_data", None)
        return space is None or getattr(space, "tree_type", "ShaderNodeTree") == "ShaderNodeTree"

    def draw(self, context):
        layout = self.layout
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is None:
            return

        top = layout.row(align=True)
        top.prop(hs, "search_filter", text="", icon="VIEWZOOM")
        top.operator("maya_ux.hypershade_delete_unused", text="", icon="TRASH")

        active_mat = _resolve_browser_material(context)
        if active_mat is not None:
            if hasattr(layout, "template_preview"):
                layout.template_preview(
                    active_mat,
                    show_buttons=True,
                    preview_id=f"maya_hs_{active_mat.preview_render_type}",
                )

            act_box = layout.box()
            act_box.label(text=f"Selected: {active_mat.name}", icon="MATERIAL")
            r1 = act_box.row(align=True)
            op_a = r1.operator("maya_ux.hypershade_assign_material", text="Assign", icon="MATERIAL")
            op_a.material_name = active_mat.name
            op_s = r1.operator("maya_ux.hypershade_select_objects", text="Select Obj", icon="RESTRICT_SELECT_OFF")
            op_s.material_name = active_mat.name
            r2 = act_box.row(align=True)
            op_g = r2.operator("maya_ux.hypershade_select_material", text="Graph", icon="NODETREE")
            op_g.material_name = active_mat.name
            op_d = r2.operator("maya_ux.hypershade_duplicate_material", text="Duplicate", icon="DUPLICATE")
            op_d.material_name = active_mat.name
            act_box.operator("maya_ux.hypershade_arrange_graph", text="Rearrange Graph", icon="NODETREE")

        query = (hs.search_filter or "").strip().lower()
        mats = [m for m in bpy.data.materials if _is_user_material(m) and (not query or query in m.name.lower())]
        list_box = layout.box()
        if not mats:
            list_box.label(text="No materials match filter", icon="INFO")
            return

        for mat in mats:
            is_sel = active_mat is not None and mat == active_mat
            row = list_box.row(align=True)
            icon_val = layout.icon(mat) if hasattr(layout, "icon") else 0
            if isinstance(icon_val, int) and icon_val > 0:
                op_sel = row.operator(
                    "maya_ux.hypershade_select_material",
                    text="",
                    icon_value=icon_val,
                    depress=is_sel,
                )
            else:
                op_sel = row.operator(
                    "maya_ux.hypershade_select_material",
                    text="",
                    icon="MATERIAL",
                    depress=is_sel,
                )
            op_sel.material_name = mat.name
            row.prop(mat, "name", text="")
            row.label(text=str(mat.users))
            op_asg = row.operator("maya_ux.hypershade_assign_material", text="", icon="CHECKMARK")
            op_asg.material_name = mat.name


class NODE_PT_maya_hypershade_create(bpy.types.Panel):
    """Maya & Arnold/OpenPBR Create Material Library inside Hypershade."""

    bl_label = "Create (Maya Materials)"
    bl_idname = "NODE_PT_maya_hypershade_create"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "Hypershade"

    @classmethod
    def poll(cls, context):
        space = getattr(context, "space_data", None)
        return space is None or getattr(space, "tree_type", "ShaderNodeTree") == "ShaderNodeTree"

    def draw(self, context):
        layout = self.layout
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is None:
            return

        row_cat = layout.row(align=True)
        row_cat.prop(hs, "create_category", expand=True)
        layout.prop(hs, "auto_assign")

        cat = hs.create_category
        grid = layout.grid_flow(columns=2, align=True)
        for pid, name, _base, entry_cat, _desc in MAYA_MATERIAL_CATALOG:
            if cat == "ALL" or entry_cat == cat:
                op = grid.operator("maya_ux.hypershade_create_material", text=name)
                op.preset = pid
                op.unique = True


class NODE_PT_maya_hypershade_nodes(bpy.types.Panel):
    """Maya Hypershade Create Textures & Utilities Node Library and Graph Cleanup."""

    bl_label = "Create (Textures & Utilities)"
    bl_idname = "NODE_PT_maya_hypershade_nodes"
    bl_space_type = "NODE_EDITOR"
    bl_region_type = "UI"
    bl_category = "Hypershade"

    @classmethod
    def poll(cls, context):
        space = getattr(context, "space_data", None)
        return space is None or getattr(space, "tree_type", "ShaderNodeTree") == "ShaderNodeTree"

    def draw(self, context):
        layout = self.layout
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is None:
            return

        row_cat = layout.row(align=True)
        row_cat.prop(hs, "node_category", expand=True)
        layout.prop(hs, "auto_connect_node")

        ncat = hs.node_category
        grid = layout.grid_flow(columns=2, align=True)
        for pid, name, entry_cat, _desc in MAYA_NODE_CATALOG:
            if entry_cat == ncat:
                op = grid.operator("maya_ux.hypershade_add_node", text=name)
                op.node_preset = pid
                op.auto_connect = hs.auto_connect_node

        layout.separator()
        layout.operator("maya_ux.hypershade_arrange_graph", text="Rearrange Graph", icon="NODETREE")


CLASSES = (
    MayaHypershadeProps,
    MAYA_UX_OT_open_hypershade,
    MAYA_UX_OT_hypershade_create_material,
    MAYA_UX_OT_hypershade_select_material,
    MAYA_UX_OT_hypershade_assign_material,
    MAYA_UX_OT_hypershade_select_objects,
    MAYA_UX_OT_hypershade_duplicate_material,
    MAYA_UX_OT_hypershade_delete_unused,
    MAYA_UX_OT_hypershade_add_node,
    MAYA_UX_OT_hypershade_arrange_graph,
    MAYA_UX_OT_hypershade_set_preview_shape,
    NODE_PT_maya_hypershade_browser,
    NODE_PT_maya_hypershade_create,
    NODE_PT_maya_hypershade_nodes,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.maya_hypershade = PointerProperty(type=MayaHypershadeProps)


def unregister():
    if hasattr(bpy.types.Scene, "maya_hypershade"):
        del bpy.types.Scene.maya_hypershade
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
