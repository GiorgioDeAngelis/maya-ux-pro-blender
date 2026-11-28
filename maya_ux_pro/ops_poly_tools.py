from __future__ import annotations

import math

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty


def _has_selected_or_active_mesh(context) -> bool:
    if context.mode == "EDIT_MESH":
        in_mode = getattr(context, "objects_in_mode", ()) or ()
        if any(o is not None and o.type == "MESH" for o in in_mode):
            return True
    elif any(
        o is not None and o.type == "MESH"
        for o in (getattr(context, "selected_objects", ()) or ())
    ):
        return True
    active = getattr(context, "active_object", None)
    return active is not None and active.type == "MESH"


def _ensure_active_mesh_in_edit(context) -> bool:
    """Switch active/selected Mesh into EDIT mode when operator is invoked from Object Mode."""
    if context.mode == "EDIT_MESH":
        return True
    active = getattr(context, "active_object", None)
    if active is None or active.type != "MESH":
        selected_meshes = [
            o
            for o in (getattr(context, "selected_objects", ()) or ())
            if o is not None and o.type == "MESH"
        ]
        if not selected_meshes:
            return False
        active = selected_meshes[0]
        context.view_layer.objects.active = active
    bpy.ops.object.mode_set(mode="EDIT")
    return context.mode == "EDIT_MESH"


def _collect_unique_object_meshes(context) -> list[bpy.types.Mesh]:
    """Return deduplicated Mesh datablocks from selected (or active) Mesh objects."""
    meshes = [
        o
        for o in (getattr(context, "selected_objects", ()) or ())
        if o is not None and o.type == "MESH"
    ]
    if not meshes:
        active = getattr(context, "active_object", None)
        if active is not None and active.type == "MESH":
            meshes = [active]

    seen_ptrs: set[int] = set()
    unique: list[bpy.types.Mesh] = []
    for obj in meshes:
        data = obj.data
        if data is None:
            continue
        ptr = data.as_pointer()
        if ptr not in seen_ptrs:
            seen_ptrs.add(ptr)
            unique.append(data)
    return unique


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


def _set_active_tool_safe(tool_id: str) -> bool:
    try:
        bpy.ops.wm.tool_set_by_id(name=tool_id)
        return True
    except Exception:
        return False


def _enable_crease_overlay(context):
    space = getattr(context, "space_data", None)
    if space is not None and getattr(space, "type", "") == "VIEW_3D":
        space.overlay.show_edge_crease = True


class MAYA_UX_OT_sculpt_tool(bpy.types.Operator):
    """Toggle Sculpt Mode on the active Mesh object (Maya Sculpt Tool)."""

    bl_idname = "maya_ux.sculpt_tool"
    bl_label = "Sculpt Tool"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        active = getattr(context, "active_object", None)
        return active is not None and active.type == "MESH"

    def execute(self, context):
        if context.mode == "SCULPT":
            bpy.ops.object.mode_set(mode="OBJECT")
            self.report({"INFO"}, "Exited Sculpt Mode")
        else:
            bpy.ops.object.mode_set(mode="SCULPT")
            self.report({"INFO"}, "Sculpt Tool active")
        return {"FINISHED"}


class MAYA_UX_OT_fill_holes(bpy.types.Operator):
    """Fill open boundary holes on selected meshes or selected boundary edges (Maya Fill Holes)."""

    bl_idname = "maya_ux.fill_holes"
    bl_label = "Fill Holes"
    bl_options = {"REGISTER", "UNDO"}

    sides: IntProperty(
        name="Max Sides",
        description="Maximum boundary edges per hole (0 = fill any hole)",
        default=0,
        min=0,
        max=64,
    )

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        filled = 0

        if context.mode == "EDIT_MESH":
            for obj in _collect_edit_meshes(context):
                bm = bmesh.from_edit_mesh(obj.data)
                sel_boundary = [e for e in bm.edges if e.select and e.is_boundary]
                target_edges = sel_boundary if sel_boundary else [e for e in bm.edges if e.is_boundary]
                if not target_edges:
                    continue
                res = bmesh.ops.holes_fill(bm, edges=target_edges, sides=self.sides)
                new_faces = [f for f in res.get("faces", ()) if f.is_valid]
                if new_faces:
                    for f in new_faces:
                        f.select_set(True)
                    bm.select_flush_mode()
                    bm.normal_update()
                    bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
                    filled += len(new_faces)

            if filled == 0:
                self.report({"WARNING"}, "No open holes found")
                return {"CANCELLED"}
            self.report({"INFO"}, f"Fill Holes: created {filled} face(s)")
            return {"FINISHED"}

        for mesh in _collect_unique_object_meshes(context):
            bm = bmesh.new()
            try:
                bm.from_mesh(mesh)
                boundary = [e for e in bm.edges if e.is_boundary]
                if not boundary:
                    continue
                res = bmesh.ops.holes_fill(bm, edges=boundary, sides=self.sides)
                new_faces = res.get("faces", ())
                if new_faces:
                    bm.normal_update()
                    bm.to_mesh(mesh)
                    mesh.update()
                    filled += len(new_faces)
            finally:
                bm.free()

        if filled == 0:
            self.report({"WARNING"}, "No open holes found")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Fill Holes: created {filled} face(s)")
        return {"FINISHED"}


class MAYA_UX_OT_multi_cut(bpy.types.Operator):
    """Enter Edit Mode if needed and launch Maya Multi-Cut (Blender Knife)."""

    bl_idname = "maya_ux.multi_cut"
    bl_label = "Multi-Cut"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def invoke(self, context, event):
        if not _ensure_active_mesh_in_edit(context):
            return {"CANCELLED"}
        try:
            return bpy.ops.mesh.knife_tool("INVOKE_DEFAULT")
        except Exception:
            _set_active_tool_safe("builtin.knife")
            return {"FINISHED"}

    def execute(self, context):
        if not _ensure_active_mesh_in_edit(context):
            return {"CANCELLED"}
        _set_active_tool_safe("builtin.knife")
        self.report({"INFO"}, "Multi-Cut (Knife) active")
        return {"FINISHED"}


class MAYA_UX_OT_insert_edge_loop(bpy.types.Operator):
    """Enter Edit Mode if needed and activate Maya Insert Edge Loop (Blender Loop Cut)."""

    bl_idname = "maya_ux.insert_edge_loop"
    bl_label = "Insert Edge Loop"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        if not _ensure_active_mesh_in_edit(context):
            return {"CANCELLED"}
        _set_active_tool_safe("builtin.loop_cut")
        self.report({"INFO"}, "Insert Edge Loop active")
        return {"FINISHED"}


class MAYA_UX_OT_append_polygon(bpy.types.Operator):
    """Bridge/create polygon from selected boundary elements or activate Poly Build (Maya Append Polygon)."""

    bl_idname = "maya_ux.append_polygon"
    bl_label = "Append to Polygon Tool"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        if context.mode != "EDIT_MESH":
            if not _ensure_active_mesh_in_edit(context):
                return {"CANCELLED"}
            _set_active_tool_safe("builtin.poly_build")
            self.report({"INFO"}, "Append to Polygon (Poly Build) active")
            return {"FINISHED"}

        can_add_face = False
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            sel_faces = sum(1 for f in bm.faces if f.select)
            sel_edges = sum(1 for e in bm.edges if e.select)
            sel_verts = sum(1 for v in bm.verts if v.select)
            if sel_faces == 0 and (sel_edges >= 2 or sel_verts >= 3):
                can_add_face = True
                break

        if can_add_face:
            try:
                res = bpy.ops.mesh.edge_face_add()
                if res == {"FINISHED"}:
                    return {"FINISHED"}
            except Exception:
                pass

        _set_active_tool_safe("builtin.poly_build")
        self.report({"INFO"}, "Append to Polygon (Poly Build) active")
        return {"FINISHED"}


class MAYA_UX_OT_soften_harden_edges(bpy.types.Operator):
    """Set soft/hard normals across selected objects or edges/faces (Maya Soften/Harden Edge)."""

    bl_idname = "maya_ux.soften_harden_edges"
    bl_label = "Soften / Harden Edge"
    bl_options = {"REGISTER", "UNDO"}

    action: EnumProperty(
        name="Action",
        items=[
            ("SOFTEN", "Soften Edge", "Smooth normals across edges"),
            ("HARDEN", "Harden Edge", "Sharpen normals across edges"),
            ("AUTO", "Soften/Harden (Auto Angle)", "Smooth below angle threshold, sharpen above"),
        ],
        default="SOFTEN",
    )
    angle: FloatProperty(
        name="Angle",
        subtype="ANGLE",
        default=math.radians(30.0),
        min=0.0,
        max=math.pi,
    )

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        if context.mode == "EDIT_MESH":
            touched = 0
            for obj in _collect_edit_meshes(context):
                bm = bmesh.from_edit_mesh(obj.data)
                sel_edges = [e for e in bm.edges if e.select]
                sel_faces = [f for f in bm.faces if f.select]

                target_edges = sel_edges or (
                    list({e for f in sel_faces for e in f.edges}) if sel_faces else list(bm.edges)
                )
                target_faces = sel_faces or (
                    list({f for e in sel_edges for f in e.link_faces}) if sel_edges else list(bm.faces)
                )

                if self.action == "SOFTEN":
                    for e in target_edges:
                        e.smooth = True
                    for f in target_faces:
                        f.smooth = True
                elif self.action == "HARDEN":
                    for e in target_edges:
                        e.smooth = False
                    for f in target_faces:
                        f.smooth = False
                else:  # AUTO
                    for f in target_faces:
                        f.smooth = True
                    for e in target_edges:
                        e.smooth = (e.calc_face_angle(0.0) <= self.angle) if len(e.link_faces) == 2 else True

                bm.normal_update()
                bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
                touched += len(target_edges)

            self.report({"INFO"}, f"{self.action.title()} applied ({touched} edge(s))")
            return {"FINISHED"}

        # Object Mode
        if self.action == "SOFTEN":
            return bpy.ops.object.shade_smooth()
        if self.action == "HARDEN":
            return bpy.ops.object.shade_flat()
        try:
            return bpy.ops.object.shade_auto_smooth(angle=self.angle)
        except TypeError:
            return bpy.ops.object.shade_auto_smooth()


class MAYA_UX_OT_offset_edge_loop(bpy.types.Operator):
    """Insert symmetric offset edge loops around selected edges (Maya Offset Edge Loop Tool)."""

    bl_idname = "maya_ux.offset_edge_loop"
    bl_label = "Offset Edge Loop Tool"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def _has_selected_edges(self, context) -> bool:
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            if any(e.select for e in bm.edges):
                return True
        return False

    def invoke(self, context, event):
        if context.mode != "EDIT_MESH":
            _ensure_active_mesh_in_edit(context)
            context.tool_settings.mesh_select_mode = (False, True, False)
            self.report({"INFO"}, "Select an edge loop and run Offset Edge Loop")
            return {"FINISHED"}
        if not self._has_selected_edges(context):
            self.report({"WARNING"}, "Select at least one edge for Offset Edge Loop")
            return {"CANCELLED"}
        try:
            return bpy.ops.mesh.offset_edge_loops_slide("INVOKE_DEFAULT")
        except Exception:
            return self.execute(context)

    def execute(self, context):
        if context.mode != "EDIT_MESH":
            _ensure_active_mesh_in_edit(context)
            context.tool_settings.mesh_select_mode = (False, True, False)
            self.report({"INFO"}, "Select an edge loop and run Offset Edge Loop")
            return {"FINISHED"}
        if not self._has_selected_edges(context):
            self.report({"WARNING"}, "Select at least one edge for Offset Edge Loop")
            return {"CANCELLED"}
        return bpy.ops.mesh.offset_edge_loops()


class MAYA_UX_OT_crease_tool(bpy.types.Operator):
    """Enable crease display and adjust edge creases (Maya Crease Tool)."""

    bl_idname = "maya_ux.crease_tool"
    bl_label = "Crease Tool"
    bl_options = {"REGISTER", "UNDO"}

    crease_value: FloatProperty(
        name="Crease",
        description="Edge crease delta when invoked without interactive drag",
        default=1.0,
        min=-1.0,
        max=1.0,
    )

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def _has_selected_edges(self, context) -> bool:
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            if any(e.select for e in bm.edges):
                return True
        return False

    def invoke(self, context, event):
        if context.mode != "EDIT_MESH":
            _ensure_active_mesh_in_edit(context)
            context.tool_settings.mesh_select_mode = (False, True, False)
            _enable_crease_overlay(context)
            self.report({"INFO"}, "Select edges to crease")
            return {"FINISHED"}
        _enable_crease_overlay(context)
        if not self._has_selected_edges(context):
            self.report({"WARNING"}, "Select edges to crease")
            return {"CANCELLED"}
        try:
            return bpy.ops.transform.edge_crease("INVOKE_DEFAULT")
        except Exception:
            return self.execute(context)

    def execute(self, context):
        _enable_crease_overlay(context)
        if context.mode != "EDIT_MESH":
            _ensure_active_mesh_in_edit(context)
            context.tool_settings.mesh_select_mode = (False, True, False)
            self.report({"INFO"}, "Select edges to crease")
            return {"FINISHED"}
        if not self._has_selected_edges(context):
            self.report({"WARNING"}, "Select edges to crease")
            return {"CANCELLED"}
        return bpy.ops.transform.edge_crease(value=self.crease_value)


class MAYA_UX_OT_triangulate_faces(bpy.types.Operator):
    """Triangulate selected meshes in Object Mode or selected faces in Edit Mode."""

    bl_idname = "maya_ux.triangulate_faces"
    bl_label = "Triangulate Faces"
    bl_options = {"REGISTER", "UNDO"}

    quad_method: EnumProperty(
        name="Quad Method",
        items=[
            ("BEAUTY", "Beauty", "Split quads nicely"),
            ("FIXED", "Fixed", "Split 1st and 3rd vertices"),
            ("SHORTEST_DIAGONAL", "Shortest Diagonal", "Split along shortest diagonal"),
        ],
        default="BEAUTY",
    )
    ngon_method: EnumProperty(
        name="N-gon Method",
        items=[
            ("BEAUTY", "Beauty", "Arrange triangles nicely"),
            ("CLIP", "Clip", "Ear-clipping triangulation"),
        ],
        default="BEAUTY",
    )

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        before = 0
        after = 0
        modified = 0

        if context.mode == "EDIT_MESH":
            for obj in _collect_edit_meshes(context):
                bm = bmesh.from_edit_mesh(obj.data)
                if not any(f.select for f in bm.faces):
                    continue
                before += len(bm.faces)
                tag_layer = bm.faces.layers.int.new("_maya_tri_sel")
                try:
                    for f in bm.faces:
                        f[tag_layer] = 1 if f.select else 0
                    target_faces = [f for f in bm.faces if f[tag_layer] == 1]
                    bmesh.ops.triangulate(
                        bm,
                        faces=target_faces,
                        quad_method=self.quad_method,
                        ngon_method=self.ngon_method,
                    )
                    for f in bm.faces:
                        if f.is_valid and f[tag_layer] == 1:
                            f.select_set(True)
                finally:
                    bm.faces.layers.int.remove(tag_layer)
                bm.select_flush_mode()
                bm.normal_update()
                bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
                after += len(bm.faces)
                modified += 1

            if modified == 0:
                self.report({"WARNING"}, "Select faces to Triangulate")
                return {"CANCELLED"}
            self.report({"INFO"}, f"Triangulate: {before} -> {after} faces")
            return {"FINISHED"}

        for mesh in _collect_unique_object_meshes(context):
            bm = bmesh.new()
            try:
                bm.from_mesh(mesh)
                if not bm.faces:
                    continue
                before += len(bm.faces)
                bmesh.ops.triangulate(
                    bm,
                    faces=list(bm.faces),
                    quad_method=self.quad_method,
                    ngon_method=self.ngon_method,
                )
                bm.normal_update()
                bm.to_mesh(mesh)
                mesh.update()
                after += len(bm.faces)
                modified += 1
            finally:
                bm.free()

        if modified == 0:
            self.report({"WARNING"}, "Select a Mesh object with faces to Triangulate")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Triangulate: {before} -> {after} faces")
        return {"FINISHED"}


class MAYA_UX_OT_quadrangulate_faces(bpy.types.Operator):
    """Convert triangles to quads on selected meshes or selected faces (Maya Quadrangulate)."""

    bl_idname = "maya_ux.quadrangulate_faces"
    bl_label = "Quadrangulate Faces"
    bl_options = {"REGISTER", "UNDO"}

    face_threshold: FloatProperty(
        name="Max Face Angle",
        subtype="ANGLE",
        default=math.radians(40.0),
        min=0.0,
        max=math.pi,
    )
    shape_threshold: FloatProperty(
        name="Max Shape Angle",
        subtype="ANGLE",
        default=math.radians(40.0),
        min=0.0,
        max=math.pi,
    )
    compare_uvs: BoolProperty(name="Compare UVs", default=False)
    compare_sharp: BoolProperty(name="Compare Sharp", default=False)
    compare_materials: BoolProperty(name="Compare Materials", default=True)

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        before = 0
        after = 0
        modified = 0

        if context.mode == "EDIT_MESH":
            for obj in _collect_edit_meshes(context):
                bm = bmesh.from_edit_mesh(obj.data)
                if not any(f.select for f in bm.faces):
                    continue
                before += len(bm.faces)
                tag_layer = bm.faces.layers.int.new("_maya_quad_sel")
                try:
                    for f in bm.faces:
                        f[tag_layer] = 1 if f.select else 0
                    target_faces = [f for f in bm.faces if f[tag_layer] == 1]
                    bmesh.ops.join_triangles(
                        bm,
                        faces=target_faces,
                        cmp_seam=False,
                        cmp_sharp=self.compare_sharp,
                        cmp_uvs=self.compare_uvs,
                        cmp_vcols=False,
                        cmp_materials=self.compare_materials,
                        angle_face_threshold=self.face_threshold,
                        angle_shape_threshold=self.shape_threshold,
                    )
                    for f in bm.faces:
                        if f.is_valid and f[tag_layer] == 1:
                            f.select_set(True)
                finally:
                    bm.faces.layers.int.remove(tag_layer)
                bm.select_flush_mode()
                bm.normal_update()
                bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
                after += len(bm.faces)
                modified += 1

            if modified == 0:
                self.report({"WARNING"}, "Select faces to Quadrangulate")
                return {"CANCELLED"}
            self.report({"INFO"}, f"Quadrangulate: {before} -> {after} faces")
            return {"FINISHED"}

        for mesh in _collect_unique_object_meshes(context):
            bm = bmesh.new()
            try:
                bm.from_mesh(mesh)
                if not bm.faces:
                    continue
                before += len(bm.faces)
                bmesh.ops.join_triangles(
                    bm,
                    faces=list(bm.faces),
                    cmp_seam=False,
                    cmp_sharp=self.compare_sharp,
                    cmp_uvs=self.compare_uvs,
                    cmp_vcols=False,
                    cmp_materials=self.compare_materials,
                    angle_face_threshold=self.face_threshold,
                    angle_shape_threshold=self.shape_threshold,
                )
                bm.normal_update()
                bm.to_mesh(mesh)
                mesh.update()
                after += len(bm.faces)
                modified += 1
            finally:
                bm.free()

        if modified == 0:
            self.report({"WARNING"}, "Select a Mesh object with faces to Quadrangulate")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Quadrangulate: {before} -> {after} faces")
        return {"FINISHED"}


class MAYA_UX_OT_connect_components(bpy.types.Operator):
    """Connect selected vertices with edges or insert edges across selected edge rings (Maya Connect)."""

    bl_idname = "maya_ux.connect_components"
    bl_label = "Connect Tool"
    bl_options = {"REGISTER", "UNDO"}

    segments: IntProperty(
        name="Segments",
        description="Number of connecting edges inserted across selected edges",
        default=1,
        min=1,
        max=16,
    )

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" or _has_selected_or_active_mesh(context)

    def _connect_vertices(self) -> set[str]:
        try:
            if bpy.ops.mesh.vert_connect_path() == {"FINISHED"}:
                return {"FINISHED"}
        except Exception:
            pass
        try:
            return bpy.ops.mesh.vert_connect()
        except Exception:
            self.report({"WARNING"}, "Select at least 2 vertices or edges to Connect")
            return {"CANCELLED"}

    def execute(self, context):
        if context.mode != "EDIT_MESH":
            self.report({"WARNING"}, "Switch to Edit Mode and select vertices or edges to Connect")
            return {"CANCELLED"}

        sel_mode = tuple(bool(x) for x in context.tool_settings.mesh_select_mode)
        if sel_mode[0] and not sel_mode[1]:
            return self._connect_vertices()

        connected = 0
        has_any_vert_sel = False
        for obj in _collect_edit_meshes(context):
            bm = bmesh.from_edit_mesh(obj.data)
            sel_edges = [e for e in bm.edges if e.select]
            if len(sel_edges) >= 2:
                res = bmesh.ops.subdivide_edges(
                    bm,
                    edges=sel_edges,
                    cuts=self.segments,
                    use_grid_fill=True,
                    quad_corner_type="STRAIGHT_CUT",
                )
                for v in bm.verts:
                    v.select_set(False)
                for e in bm.edges:
                    e.select_set(False)
                for f in bm.faces:
                    f.select_set(False)
                inner = [
                    g
                    for g in res.get("geom_inner", ())
                    if isinstance(g, bmesh.types.BMEdge) and g.is_valid
                ]
                if not inner:
                    inner = [
                        g
                        for g in res.get("geom", ())
                        if isinstance(g, bmesh.types.BMEdge) and g.is_valid
                    ]
                for e in inner:
                    e.select_set(True)
                bm.select_flush_mode()
                bm.normal_update()
                bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
                connected += 1
            elif sum(1 for v in bm.verts if v.select) >= 2:
                has_any_vert_sel = True

        if connected > 0:
            self.report({"INFO"}, f"Connected edges ({self.segments} segment(s))")
            return {"FINISHED"}
        if has_any_vert_sel:
            return self._connect_vertices()

        self.report({"WARNING"}, "Select at least 2 vertices or 2 edges to Connect")
        return {"CANCELLED"}


CLASSES = (
    MAYA_UX_OT_sculpt_tool,
    MAYA_UX_OT_fill_holes,
    MAYA_UX_OT_multi_cut,
    MAYA_UX_OT_insert_edge_loop,
    MAYA_UX_OT_append_polygon,
    MAYA_UX_OT_soften_harden_edges,
    MAYA_UX_OT_offset_edge_loop,
    MAYA_UX_OT_crease_tool,
    MAYA_UX_OT_triangulate_faces,
    MAYA_UX_OT_quadrangulate_faces,
    MAYA_UX_OT_connect_components,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
