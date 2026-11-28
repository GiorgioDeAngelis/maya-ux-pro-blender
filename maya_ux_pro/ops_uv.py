from __future__ import annotations

import math

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty


def _collect_edit_meshes(context) -> list[bpy.types.Object]:
    objs = [
        o
        for o in (getattr(context, "objects_in_mode_unique_data", ()) or ())
        if o is not None and o.type == "MESH"
    ]
    if not objs:
        active = getattr(context, "active_object", None)
        if active is not None and active.type == "MESH":
            objs = [active]
    return objs


def _is_uv_editor(context) -> bool:
    area = getattr(context, "area", None)
    return area is not None and getattr(area, "type", "") == "IMAGE_EDITOR"


def _is_uv_loop_selected(
    loop: bmesh.types.BMLoop,
    uv_layer,
    sync_sel: bool,
    sel_mode: tuple[bool, bool, bool] = (False, False, True),
) -> bool:
    if sync_sel:
        if loop.face.select:
            return True
        if sel_mode[2]:
            return False
        if sel_mode[0] and loop.vert.select:
            return True
        if sel_mode[1] and (loop.edge.select or loop.link_loop_prev.edge.select):
            return True
        return False
    if getattr(loop, "uv_select_vert", False) or getattr(loop, "uv_select_edge", False):
        return True
    if getattr(loop.face, "uv_select", False):
        return True
    uv_data = loop[uv_layer]
    return bool(getattr(uv_data, "select", False))


def _ensure_uv_layer(bm: bmesh.types.BMesh):
    return bm.loops.layers.uv.verify()


def _get_target_mesh_object(context) -> bpy.types.Object | None:
    active = getattr(context, "active_object", None)
    if active is not None and active.type == "MESH":
        return active
    for obj in getattr(context, "selected_objects", ()) or ():
        if obj is not None and obj.type == "MESH":
            return obj
    return None


class MAYA_UX_OT_uv_mode(bpy.types.Operator):
    """Switch UV selection mode (Vertex, Edge, Face, or UV Shell/Island)."""

    bl_idname = "maya_ux.uv_mode"
    bl_label = "Maya UV Select Mode"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="UV Mode",
        items=[
            ("VERTEX", "UV Vertex", "Select UV vertices"),
            ("EDGE", "UV Edge", "Select UV edges"),
            ("FACE", "UV Face", "Select UV faces"),
            ("ISLAND", "UV Shell (Island)", "Select UV islands/shells"),
        ],
        default="VERTEX",
    )

    def execute(self, context):
        ts = context.scene.tool_settings
        if self.mode == "ISLAND":
            ts.uv_select_mode = "FACE"
            if hasattr(ts, "use_uv_select_island"):
                ts.use_uv_select_island = True
        else:
            if hasattr(ts, "use_uv_select_island"):
                ts.use_uv_select_island = False
            ts.uv_select_mode = self.mode
        return {"FINISHED"}


class MAYA_UX_OT_uv_tool(bpy.types.Operator):
    """Switch UV Editor active tool (Q/W/E/R)."""

    bl_idname = "maya_ux.uv_tool"
    bl_label = "Maya UV Tool"
    bl_options = {"REGISTER"}

    tool_id: StringProperty(name="Tool ID", default="builtin.select_box")

    def execute(self, context):
        try:
            bpy.ops.wm.tool_set_by_id(name=self.tool_id)
        except Exception as exc:
            self.report({"WARNING"}, f"Could not set UV tool {self.tool_id}: {exc}")
            return {"CANCELLED"}
        return {"FINISHED"}


class MAYA_UX_OT_uv_cut(bpy.types.Operator):
    """Mark seams / cut selected UV edges (Maya Cut UVs)."""

    bl_idname = "maya_ux.uv_cut"
    bl_label = "Cut UVs"
    bl_options = {"REGISTER", "UNDO"}

    split_shell: BoolProperty(name="Split Selection", default=False)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if _is_uv_editor(context):
            try:
                bpy.ops.uv.mark_seam(clear=False)
            except RuntimeError:
                bpy.ops.mesh.mark_seam(clear=False)
            if self.split_shell:
                try:
                    bpy.ops.uv.select_split()
                except RuntimeError:
                    pass
        else:
            bpy.ops.mesh.mark_seam(clear=False)
        self.report({"INFO"}, "Cut UVs (seams marked)")
        return {"FINISHED"}


class MAYA_UX_OT_uv_sew(bpy.types.Operator):
    """Stitch selected UVs together and clear seams (Maya Sew UVs)."""

    bl_idname = "maya_ux.uv_sew"
    bl_label = "Sew UVs"
    bl_options = {"REGISTER", "UNDO"}

    clear_seams: BoolProperty(name="Clear Seams", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if _is_uv_editor(context):
            res = bpy.ops.uv.stitch(clear_seams=self.clear_seams)
            self.report({"INFO"}, "Sew UVs (stitch) applied")
            return res
        bpy.ops.mesh.mark_seam(clear=True)
        self.report({"INFO"}, "Sew UVs (seams cleared)")
        return {"FINISHED"}


class MAYA_UX_OT_uv_create_shell(bpy.types.Operator):
    """Split selected faces/UVs into an independent UV Shell and mark border seams (Maya Create UV Shell)."""

    bl_idname = "maya_ux.uv_create_shell"
    bl_label = "Create UV Shell"
    bl_options = {"REGISTER", "UNDO"}

    mark_boundary_seams: BoolProperty(name="Mark Shell Seams", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if _is_uv_editor(context):
            try:
                bpy.ops.uv.select_split()
            except RuntimeError:
                pass
            if self.mark_boundary_seams:
                try:
                    bpy.ops.uv.seams_from_islands()
                except RuntimeError:
                    pass
        else:
            created = 0
            for obj in _collect_edit_meshes(context):
                bm = bmesh.from_edit_mesh(obj.data)
                sel_faces = {f for f in bm.faces if f.select}
                if not sel_faces:
                    continue
                if self.mark_boundary_seams:
                    for e in bm.edges:
                        if sum(1 for f in e.link_faces if f in sel_faces) == 1:
                            e.seam = True
                            created += 1
                bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
            if created > 0:
                try:
                    bpy.ops.uv.unwrap(method="ANGLE_BASED")
                except RuntimeError:
                    pass
        self.report({"INFO"}, "Created UV Shell")
        return {"FINISHED"}


class MAYA_UX_OT_uv_merge(bpy.types.Operator):
    """Merge selected UVs by distance threshold or weld to center (Maya Merge UVs)."""

    bl_idname = "maya_ux.uv_merge"
    bl_label = "Merge UVs"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="Mode",
        items=[
            ("DISTANCE", "By Distance", "Merge UVs within threshold"),
            ("WELD", "Weld to Center", "Weld all selected UVs to center"),
        ],
        default="DISTANCE",
    )
    threshold: FloatProperty(name="Threshold", default=0.02, min=0.0, max=1.0, precision=4)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if self.mode == "WELD":
            try:
                bpy.ops.uv.weld()
            except RuntimeError:
                bpy.ops.uv.remove_doubles(threshold=max(self.threshold, 10.0))
        else:
            bpy.ops.uv.remove_doubles(threshold=self.threshold)
        self.report({"INFO"}, "Merged selected UVs")
        return {"FINISHED"}


class MAYA_UX_OT_uv_delete_reset(bpy.types.Operator):
    """Collapse selected UVs to (0, 0) or reset faces to full 0-1 UV tile (Maya Delete UVs equivalent)."""

    bl_idname = "maya_ux.uv_delete_reset"
    bl_label = "Delete / Reset UVs"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="Mode",
        items=[
            (
                "COLLAPSE",
                "Collapse Selected to (0,0)",
                "Zero/collapse selected UV coordinates to origin (Maya Delete UVs equivalent)",
            ),
            ("RESET", "Reset Faces (0-1)", "Reset selected face UVs to full 0-1 tile"),
        ],
        default="COLLAPSE",
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if self.mode == "RESET":
            res = bpy.ops.uv.reset()
            self.report({"INFO"}, "Reset selected UVs to 0-1 tile")
            return res

        sync_sel = bool(getattr(context.scene.tool_settings, "use_uv_select_sync", True))
        sel_mode = tuple(bool(x) for x in context.tool_settings.mesh_select_mode)
        collapsed = 0
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            uv_layer = _ensure_uv_layer(bm)
            for f in bm.faces:
                for loop in f.loops:
                    if _is_uv_loop_selected(loop, uv_layer, sync_sel, sel_mode):
                        loop[uv_layer].uv = (0.0, 0.0)
                        collapsed += 1
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)

        if collapsed == 0:
            self.report({"WARNING"}, "Select UVs to Delete / Collapse")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Collapsed {collapsed} UV loop(s) to (0, 0)")
        return {"FINISHED"}


class MAYA_UX_OT_uv_unfold(bpy.types.Operator):
    """Unfold selected UV shells or faces (Maya Unfold)."""

    bl_idname = "maya_ux.uv_unfold"
    bl_label = "Unfold"
    bl_options = {"REGISTER", "UNDO"}

    method: EnumProperty(
        name="Method",
        items=[
            ("MINIMUM_STRETCH", "Minimum Stretch (SLIM)", "Iterative low-distortion unfold"),
            ("ANGLE_BASED", "Angle Based (ABF)", "Classic angle-based unfold"),
            ("CONFORMAL", "Conformal (LSCM)", "Conformal unfold"),
        ],
        default="ANGLE_BASED",
    )
    fill_holes: BoolProperty(name="Fill Holes", default=True)
    correct_aspect: BoolProperty(name="Correct Aspect", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        bpy.ops.uv.unwrap(
            method=self.method,
            fill_holes=self.fill_holes,
            correct_aspect=self.correct_aspect,
        )
        self.report({"INFO"}, f"Unfold ({self.method.replace('_', ' ').title()}) applied")
        return {"FINISHED"}


class MAYA_UX_OT_uv_optimize(bpy.types.Operator):
    """Relax and minimize UV distortion evenly across shells (Maya Optimize)."""

    bl_idname = "maya_ux.uv_optimize"
    bl_label = "Optimize"
    bl_options = {"REGISTER", "UNDO"}

    iterations: IntProperty(name="Iterations", default=10, min=1, max=200)
    blend: FloatProperty(name="Blend", default=0.0, min=0.0, max=1.0, subtype="FACTOR")
    fill_holes: BoolProperty(name="Fill Holes", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        bpy.ops.uv.minimize_stretch(
            fill_holes=self.fill_holes,
            blend=self.blend,
            iterations=self.iterations,
        )
        self.report({"INFO"}, f"Optimize UVs ({self.iterations} iterations)")
        return {"FINISHED"}


class MAYA_UX_OT_uv_layout(bpy.types.Operator):
    """Normalize texel scale optionally and pack UV shells into 0-1 UV space (Maya Layout)."""

    bl_idname = "maya_ux.uv_layout"
    bl_label = "Layout"
    bl_options = {"REGISTER", "UNDO"}

    average_scale: BoolProperty(name="Normalize Texel Scale", default=True)
    rotate: BoolProperty(name="Allow Rotation", default=True)
    margin: FloatProperty(name="Shell Margin", default=0.02, min=0.0, max=0.5)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if self.average_scale:
            try:
                bpy.ops.uv.average_islands_scale()
            except RuntimeError:
                pass
        bpy.ops.uv.pack_islands(rotate=self.rotate, margin=self.margin)
        self.report({"INFO"}, f"Layout UV Shells (margin={self.margin:.3f})")
        return {"FINISHED"}


class MAYA_UX_OT_uv_flip(bpy.types.Operator):
    """Flip selected UV loops or shells horizontally (U) or vertically (V) around their bounding center (Maya Flip)."""

    bl_idname = "maya_ux.uv_flip"
    bl_label = "Flip UVs"
    bl_options = {"REGISTER", "UNDO"}

    axis: EnumProperty(
        name="Axis",
        items=[
            ("U", "Horizontal (U)", "Flip UV shell horizontally across U center"),
            ("V", "Vertical (V)", "Flip UV shell vertically across V center"),
        ],
        default="U",
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        sync_sel = bool(getattr(context.scene.tool_settings, "use_uv_select_sync", True))
        sel_mode = tuple(bool(x) for x in context.tool_settings.mesh_select_mode)
        flipped = 0
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            uv_layer = _ensure_uv_layer(bm)
            loops = [
                loop
                for f in bm.faces
                for loop in f.loops
                if _is_uv_loop_selected(loop, uv_layer, sync_sel, sel_mode)
            ]
            if not loops:
                continue
            us = [loop[uv_layer].uv.x for loop in loops]
            vs = [loop[uv_layer].uv.y for loop in loops]
            cu = 0.5 * (min(us) + max(us))
            cv = 0.5 * (min(vs) + max(vs))
            for loop in loops:
                if self.axis == "U":
                    loop[uv_layer].uv.x = 2.0 * cu - loop[uv_layer].uv.x
                else:
                    loop[uv_layer].uv.y = 2.0 * cv - loop[uv_layer].uv.y
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
            flipped += len(loops)

        if flipped == 0:
            self.report({"WARNING"}, "Select UVs or a UV Shell to Flip")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Flipped {flipped} UV loop(s) along {self.axis}")
        return {"FINISHED"}


class MAYA_UX_OT_uv_auto_seams(bpy.types.Operator):
    """Automatically cut UV seams by hard edge angles or Smart UV island boundaries (Maya Auto Seams)."""

    bl_idname = "maya_ux.uv_auto_seams"
    bl_label = "Auto Seams"
    bl_options = {"REGISTER", "UNDO"}

    method: EnumProperty(
        name="Method",
        items=[
            ("ANGLE", "Hard Angle Edges", "Mark UV seams on edges sharper than Angle Limit"),
            ("SMART", "Smart UV Islands", "Run Smart UV Project and derive clean island seams"),
        ],
        default="ANGLE",
    )
    angle_limit: FloatProperty(
        name="Angle Limit",
        subtype="ANGLE",
        default=math.radians(66.0),
        min=math.radians(5.0),
        max=math.radians(179.0),
    )
    clear_existing: BoolProperty(name="Clear Existing Seams", default=False)
    unfold_after: BoolProperty(name="Unfold After Seams", default=False)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        if self.method == "SMART":
            if self.clear_existing:
                for obj in _collect_edit_meshes(context):
                    bm = bmesh.from_edit_mesh(obj.data)
                    for e in bm.edges:
                        e.seam = False
                    bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
            bpy.ops.uv.smart_project(angle_limit=self.angle_limit, island_margin=0.02)
            bpy.ops.uv.seams_from_islands()
            self.report({"INFO"}, "Auto Seams (Smart UV Islands) applied")
            return {"FINISHED"}

        marked = 0
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            bm.normal_update()
            sel_faces = [f for f in bm.faces if f.select]
            target_edges = {e for f in sel_faces for e in f.edges} if sel_faces else list(bm.edges)
            if self.clear_existing:
                for e in target_edges:
                    e.seam = False
            for e in target_edges:
                if len(e.link_faces) == 2:
                    ang = e.calc_face_angle(0.0)
                    if ang >= self.angle_limit or not e.smooth:
                        e.seam = True
                        marked += 1
            bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)

        if self.unfold_after and marked > 0:
            try:
                bpy.ops.uv.unwrap(method="ANGLE_BASED")
            except RuntimeError:
                pass
        self.report({"INFO"}, f"Auto Seams: marked {marked} edge seam(s)")
        return {"FINISHED"}


class MAYA_UX_OT_uv_toggle_texture_borders(bpy.types.Operator):
    """Toggle UV Seams / Texture Borders display in 3D Viewports and sync missing borders from UV islands."""

    bl_idname = "maya_ux.uv_toggle_texture_borders"
    bl_label = "Texture Borders"
    bl_options = {"REGISTER", "UNDO"}

    sync_from_islands: BoolProperty(name="Sync Borders from UV Islands", default=True)

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        v3d_spaces = []
        wm = getattr(context, "window_manager", None)
        if wm is not None:
            for win in wm.windows:
                for area in win.screen.areas:
                    if area.type == "VIEW_3D" and area.spaces.active is not None:
                        v3d_spaces.append(area.spaces.active)
        if not v3d_spaces:
            space = getattr(context, "space_data", None)
            if space is not None and getattr(space, "type", "") == "VIEW_3D":
                v3d_spaces.append(space)

        if not v3d_spaces:
            self.report({"WARNING"}, "No 3D Viewport available to toggle Texture Borders")
            return {"CANCELLED"}

        current = any(s.overlay.show_edge_seams for s in v3d_spaces)
        new_state = not current
        for s in v3d_spaces:
            s.overlay.show_edge_seams = new_state

        if new_state and self.sync_from_islands and context.mode == "EDIT_MESH":
            missing_seams = any(
                not any(e.seam for e in bmesh.from_edit_mesh(obj.data).edges)
                for obj in _collect_edit_meshes(context)
            )
            if missing_seams:
                try:
                    bpy.ops.uv.seams_from_islands()
                except RuntimeError:
                    pass

        self.report({"INFO"}, f"Texture Borders (UV Seams): {'ON' if new_state else 'OFF'}")
        return {"FINISHED"}


class MAYA_UX_OT_uv_grab_brush(bpy.types.Operator):
    """Activate Blender's UV Sculpt Grab / Relax / Pinch brush in the UV Editor."""

    bl_idname = "maya_ux.uv_grab_brush"
    bl_label = "UV Grab Brush"
    bl_options = {"REGISTER"}

    brush: EnumProperty(
        name="Brush",
        items=[
            ("GRAB", "Grab UV", "Sculpt/drag UVs interactively"),
            ("RELAX", "Relax UV", "Smooth/relax UVs interactively"),
            ("PINCH", "Pinch UV", "Pinch UVs interactively"),
        ],
        default="GRAB",
    )

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        tool_map = {
            "GRAB": "sculpt.uv_sculpt_grab",
            "RELAX": "sculpt.uv_sculpt_relax",
            "PINCH": "sculpt.uv_sculpt_pinch",
        }
        try:
            bpy.ops.wm.tool_set_by_id(name=tool_map[self.brush])
        except Exception:
            self.report({"WARNING"}, "Switch to UV Editor in Edit Mode to use UV Grab/Relax/Pinch Brush")
            return {"CANCELLED"}
        self.report({"INFO"}, f"UV {self.brush.title()} Brush active")
        return {"FINISHED"}


class MAYA_UX_OT_open_uv_editor(bpy.types.Operator):
    """Open a dedicated floating UV Editor window and enter Edit Mode on the selected Mesh (Maya UV Editor)."""

    bl_idname = "maya_ux.open_uv_editor"
    bl_label = "Open UV Editor"
    bl_options = {"REGISTER"}

    auto_edit_mode: BoolProperty(name="Show Selected Mesh UVs (Edit Mode)", default=True)
    force_new: BoolProperty(name="Always Open New Window", default=False)

    @classmethod
    def poll(cls, context):
        return True

    def execute(self, context):
        if self.auto_edit_mode and context.mode == "OBJECT":
            mesh_obj = _get_target_mesh_object(context)
            if mesh_obj is not None:
                context.view_layer.objects.active = mesh_obj
                mesh_obj.select_set(True)
                try:
                    bpy.ops.object.mode_set(mode="EDIT")
                except RuntimeError:
                    pass

        if bpy.app.background:
            self.report({"INFO"}, "Floating UV Editor requires GUI mode (skipped in background)")
            return {"FINISHED"}

        wm = context.window_manager
        if not self.force_new and len(wm.windows) > 1:
            for win in wm.windows[1:]:
                for area in win.screen.areas:
                    if area.type == "IMAGE_EDITOR" and area.ui_type == "UV":
                        self.report({"INFO"}, "Floating UV Editor is already open")
                        return {"FINISHED"}

        prev_ptrs = {w.as_pointer() for w in wm.windows}
        main_ptr = wm.windows[0].as_pointer() if wm.windows else 0
        res = bpy.ops.wm.window_new()
        new_wins = [w for w in wm.windows if w.as_pointer() not in prev_ptrs]
        if not new_wins or (main_ptr and new_wins[-1].as_pointer() == main_ptr):
            self.report({"WARNING"}, "Could not create floating UV Editor window")
            return {"CANCELLED"}

        new_win = new_wins[-1]
        if new_win.screen.areas:
            target_area = max(new_win.screen.areas, key=lambda a: a.width * a.height)
            target_area.type = "IMAGE_EDITOR"
            target_area.ui_type = "UV"
            space = target_area.spaces.active
            if space is not None:
                space.show_region_header = True
                space.show_region_toolbar = True

        self.report({"INFO"}, "Opened floating UV Editor window")
        return {"FINISHED"}


class MAYA_UX_OT_uv_set_action(bpy.types.Operator):
    """Create, duplicate, delete, or activate UV Maps / UV Sets on the active Mesh."""

    bl_idname = "maya_ux.uv_set_action"
    bl_label = "UV Set Action"
    bl_options = {"REGISTER", "UNDO"}

    action: EnumProperty(
        name="Action",
        items=[
            ("NEW", "New", "Create new UV Set"),
            ("DUPLICATE", "Duplicate", "Duplicate UV Set"),
            ("DELETE", "Delete", "Delete UV Set"),
            ("SET_ACTIVE", "Set Active", "Set active UV Set"),
            ("SET_RENDER", "Set Render", "Set active render UV Set"),
        ],
        default="NEW",
    )
    index: IntProperty(name="UV Set Index", default=-1)

    @classmethod
    def poll(cls, context):
        return _get_target_mesh_object(context) is not None

    def execute(self, context):
        obj = _get_target_mesh_object(context)
        if obj is None or obj.data is None:
            return {"CANCELLED"}
        uv_layers = obj.data.uv_layers

        if self.action == "NEW":
            new_layer = uv_layers.new(name=f"UVMap_{len(uv_layers) + 1}", do_init=True)
            if new_layer is not None:
                uv_layers.active = new_layer
                self.report({"INFO"}, f"Created UV Set '{new_layer.name}'")
        elif self.action == "DUPLICATE":
            if 0 <= self.index < len(uv_layers):
                src = uv_layers[self.index]
                uv_layers.active_index = self.index
                dup = uv_layers.new(name=f"{src.name}_copy", do_init=True)
                if dup is not None:
                    uv_layers.active = dup
                    self.report({"INFO"}, f"Duplicated UV Set '{src.name}' -> '{dup.name}'")
        elif self.action == "DELETE":
            if 0 <= self.index < len(uv_layers):
                name = uv_layers[self.index].name
                uv_layers.remove(uv_layers[self.index])
                self.report({"INFO"}, f"Deleted UV Set '{name}'")
        elif self.action == "SET_ACTIVE":
            if 0 <= self.index < len(uv_layers):
                uv_layers.active_index = self.index
        elif self.action == "SET_RENDER":
            if 0 <= self.index < len(uv_layers):
                uv_layers[self.index].active_render = True

        obj.data.update()
        return {"FINISHED"}


class MAYA_UX_OT_uv_set_editor(bpy.types.Operator):
    """Interactive Maya-style UV Set Editor popup to manage, rename, switch, and duplicate UV Maps."""

    bl_idname = "maya_ux.uv_set_editor"
    bl_label = "Maya UV Set Editor"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return _get_target_mesh_object(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=380)

    def draw(self, context):
        layout = self.layout
        obj = _get_target_mesh_object(context)
        if obj is None or obj.data is None:
            layout.label(text="Select a Mesh object", icon="ERROR")
            return
        uv_layers = obj.data.uv_layers

        top = layout.row(align=True)
        top.label(text=f"Object: {obj.name} ({len(uv_layers)} UV Set(s))", icon="GROUP_UVS")
        op_new = top.operator("maya_ux.uv_set_action", text="New UV Set", icon="ADD")
        op_new.action = "NEW"

        box = layout.box()
        if len(uv_layers) == 0:
            box.label(text="No UV Sets — click 'New UV Set' above", icon="INFO")
            return

        for idx, layer in enumerate(uv_layers):
            row = box.row(align=True)
            is_active = idx == uv_layers.active_index
            op_a = row.operator(
                "maya_ux.uv_set_action",
                text="",
                icon="RADIOBUT_ON" if is_active else "RADIOBUT_OFF",
            )
            op_a.action = "SET_ACTIVE"
            op_a.index = idx
            row.prop(layer, "name", text="")
            op_r = row.operator(
                "maya_ux.uv_set_action",
                text="",
                icon="RESTRICT_RENDER_OFF" if layer.active_render else "RESTRICT_RENDER_ON",
            )
            op_r.action = "SET_RENDER"
            op_r.index = idx
            op_d = row.operator("maya_ux.uv_set_action", text="", icon="DUPLICATE")
            op_d.action = "DUPLICATE"
            op_d.index = idx
            op_x = row.operator("maya_ux.uv_set_action", text="", icon="TRASH")
            op_x.action = "DELETE"
            op_x.index = idx

    def execute(self, context):
        return {"FINISHED"}


class MAYA_UX_OT_uv_cut_and_sew_3d(bpy.types.Operator):
    """Prepare 3D Viewport for cutting & sewing UV seams (Edge Mode + Show Seams + Live Unwrap)."""

    bl_idname = "maya_ux.uv_cut_and_sew_3d"
    bl_label = "3D Cut & Sew UV Tool"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" or _get_target_mesh_object(context) is not None

    def execute(self, context):
        if context.mode != "EDIT_MESH":
            mesh_obj = _get_target_mesh_object(context)
            if mesh_obj is None:
                return {"CANCELLED"}
            context.view_layer.objects.active = mesh_obj
            mesh_obj.select_set(True)
            bpy.ops.object.mode_set(mode="EDIT")

        bpy.ops.mesh.select_mode(type="EDGE")

        wm = getattr(context, "window_manager", None)
        if wm is not None:
            for win in wm.windows:
                for area in win.screen.areas:
                    if area.type == "VIEW_3D" and area.spaces.active is not None:
                        area.spaces.active.overlay.show_edge_seams = True

        missing_seams = any(
            not any(e.seam for e in bmesh.from_edit_mesh(obj.data).edges)
            for obj in _collect_edit_meshes(context)
        )
        if missing_seams:
            try:
                bpy.ops.uv.seams_from_islands()
            except RuntimeError:
                pass

        ts = context.scene.tool_settings
        if hasattr(ts, "use_edge_path_live_unwrap"):
            ts.use_edge_path_live_unwrap = True

        self.report(
            {"INFO"},
            "3D Cut & Sew UV Mode ON (Edge Mode + Seams + Live Unwrap) — Use Cut UVs / Sew UVs",
        )
        return {"FINISHED"}


CLASSES = (
    MAYA_UX_OT_uv_mode,
    MAYA_UX_OT_uv_tool,
    MAYA_UX_OT_uv_cut,
    MAYA_UX_OT_uv_sew,
    MAYA_UX_OT_uv_create_shell,
    MAYA_UX_OT_uv_merge,
    MAYA_UX_OT_uv_delete_reset,
    MAYA_UX_OT_uv_unfold,
    MAYA_UX_OT_uv_optimize,
    MAYA_UX_OT_uv_layout,
    MAYA_UX_OT_uv_flip,
    MAYA_UX_OT_uv_auto_seams,
    MAYA_UX_OT_uv_toggle_texture_borders,
    MAYA_UX_OT_uv_grab_brush,
    MAYA_UX_OT_open_uv_editor,
    MAYA_UX_OT_uv_set_action,
    MAYA_UX_OT_uv_set_editor,
    MAYA_UX_OT_uv_cut_and_sew_3d,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
