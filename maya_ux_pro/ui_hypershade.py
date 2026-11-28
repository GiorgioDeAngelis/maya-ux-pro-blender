from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, PointerProperty, StringProperty

from .ops_materials import (
    MAYA_MATERIAL_CATALOG,
    assign_material_to_selection,
    build_maya_material,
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
            try:
                active_mat.preview_ensure()
            except Exception:
                pass
            if hasattr(layout, "template_preview"):
                layout.template_preview(active_mat, show_buttons=False)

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


CLASSES = (
    MayaHypershadeProps,
    MAYA_UX_OT_open_hypershade,
    MAYA_UX_OT_hypershade_create_material,
    MAYA_UX_OT_hypershade_select_material,
    MAYA_UX_OT_hypershade_assign_material,
    MAYA_UX_OT_hypershade_select_objects,
    MAYA_UX_OT_hypershade_duplicate_material,
    MAYA_UX_OT_hypershade_delete_unused,
    NODE_PT_maya_hypershade_browser,
    NODE_PT_maya_hypershade_create,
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
