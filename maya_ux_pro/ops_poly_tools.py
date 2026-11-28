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


def _find_curve_and_mesh_pair(context) -> tuple[bpy.types.Object | None, bpy.types.Object | None]:
    """Locate (curve_obj, mesh_obj) from selected objects (with active_object fallback)."""
    selected = list(getattr(context, "selected_objects", ()) or ())
    active = getattr(context, "active_object", None)
    if active is not None and active not in selected:
        selected.append(active)
    curve_obj = next((o for o in selected if o is not None and o.type == "CURVE"), None)
    mesh_obj = next((o for o in selected if o is not None and o.type == "MESH"), None)
    return curve_obj, mesh_obj


def _run_cleanup_bmesh(
    bm: bmesh.types.BMesh,
    target_faces: list[bmesh.types.BMFace],
    target_edges: list[bmesh.types.BMEdge],
    target_verts: list[bmesh.types.BMVert],
    *,
    merge_by_distance: bool,
    merge_distance: float,
    delete_loose: bool,
    dissolve_degenerate: bool,
    triangulate_ngons: bool,
    split_concave: bool,
    split_nonplanar: bool,
    nonplanar_angle: float,
    recalc_normals: bool,
) -> list[str]:
    summary: list[str] = []
    if merge_by_distance and target_verts:
        before_v = len(bm.verts)
        bmesh.ops.remove_doubles(bm, verts=list(target_verts), dist=merge_distance)
        diff_v = before_v - len(bm.verts)
        if diff_v > 0:
            summary.append(f"merged {diff_v} vert(s)")

    if dissolve_degenerate:
        live_edges = [e for e in target_edges if e.is_valid] if target_edges else list(bm.edges)
        if live_edges:
            before_e = len(bm.edges)
            bmesh.ops.dissolve_degenerate(bm, dist=max(merge_distance, 1e-5), edges=live_edges)
            diff_e = before_e - len(bm.edges)
            if diff_e > 0:
                summary.append(f"dissolved {diff_e} degenerate edge(s)")

    if delete_loose:
        loose_verts = [v for v in bm.verts if v.is_valid and not v.link_edges]
        loose_edges = [e for e in bm.edges if e.is_valid and not e.link_faces]
        if loose_edges:
            bmesh.ops.delete(bm, geom=loose_edges, context="EDGES")
        loose_verts = [v for v in bm.verts if v.is_valid and not v.link_edges]
        if loose_verts:
            bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")
        removed_loose = len(loose_verts) + len(loose_edges)
        if removed_loose > 0:
            summary.append(f"removed {removed_loose} loose element(s)")

    if triangulate_ngons:
        ngons = [f for f in bm.faces if f.is_valid and len(f.verts) > 4 and (not target_faces or f in target_faces)]
        if ngons:
            bmesh.ops.triangulate(bm, faces=ngons, quad_method="BEAUTY", ngon_method="BEAUTY")
            summary.append(f"triangulated {len(ngons)} n-gon(s)")

    if split_concave:
        live_faces = [f for f in bm.faces if f.is_valid and len(f.verts) > 3]
        if live_faces:
            bmesh.ops.connect_verts_concave(bm, faces=live_faces)
            summary.append("split concave faces")

    if split_nonplanar:
        live_faces = [f for f in bm.faces if f.is_valid and len(f.verts) > 3]
        if live_faces:
            bmesh.ops.connect_verts_nonplanar(bm, faces=live_faces, angle_limit=nonplanar_angle)
            summary.append("split non-planar faces")

    if recalc_normals and bm.faces:
        bmesh.ops.recalc_face_normals(bm, faces=[f for f in bm.faces if f.is_valid])
        bm.normal_update()

    return summary


class MAYA_UX_OT_maya_mirror(bpy.types.Operator):
    """Non-destructive Maya Mirror modifier with Bisect & Merge (optional Apply Immediately)."""

    bl_idname = "maya_ux.maya_mirror"
    bl_label = "Mirror"
    bl_options = {"REGISTER", "UNDO"}

    axis: EnumProperty(
        name="Mirror Axis",
        items=[("X", "X", "Mirror across X"), ("Y", "Y", "Mirror across Y"), ("Z", "Z", "Mirror across Z")],
        default="X",
    )
    use_bisect: BoolProperty(name="Cut Geometry (Bisect)", default=True)
    bisect_flip: BoolProperty(name="Flip Side", default=False)
    use_clip: BoolProperty(name="Clip Center", default=True)
    merge_threshold: FloatProperty(name="Merge Distance", default=0.001, min=0.0, max=1.0)
    apply_modifier: BoolProperty(name="Apply Immediately", default=False)

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        meshes = [
            o for o in (getattr(context, "selected_objects", ()) or ()) if o is not None and o.type == "MESH"
        ]
        if not meshes and context.active_object is not None and context.active_object.type == "MESH":
            meshes = [context.active_object]

        was_edit = context.mode != "OBJECT"
        if was_edit and self.apply_modifier:
            bpy.ops.object.mode_set(mode="OBJECT")

        ax_idx = {"X": 0, "Y": 1, "Z": 2}[self.axis]
        updated = 0
        for obj in meshes:
            mod = obj.modifiers.get("MayaMirror") or next(
                (m for m in obj.modifiers if m.type == "MIRROR"), None
            )
            if mod is None:
                mod = obj.modifiers.new(name="MayaMirror", type="MIRROR")
            for i in range(3):
                mod.use_axis[i] = i == ax_idx
                mod.use_bisect_axis[i] = self.use_bisect and (i == ax_idx)
                mod.use_bisect_flip_axis[i] = self.bisect_flip and (i == ax_idx)
            mod.use_clip = self.use_clip
            mod.merge_threshold = self.merge_threshold
            mod.show_in_editmode = True
            mod.show_on_cage = True
            if self.apply_modifier:
                with context.temp_override(object=obj, active_object=obj):
                    bpy.ops.object.modifier_apply(modifier=mod.name)
            updated += 1

        if was_edit and self.apply_modifier and context.active_object is not None:
            bpy.ops.object.mode_set(mode="EDIT")

        mode_lbl = "applied" if self.apply_modifier else "modifier added"
        self.report({"INFO"}, f"Maya Mirror ({self.axis}): {mode_lbl} on {updated} mesh(es)")
        return {"FINISHED"}


class MAYA_UX_OT_boolean_op(bpy.types.Operator):
    """Non-destructive Boolean Union / Difference / Intersection (Maya Mesh > Booleans)."""

    bl_idname = "maya_ux.boolean_op"
    bl_label = "Booleans"
    bl_options = {"REGISTER", "UNDO"}

    operation: EnumProperty(
        name="Operation",
        items=[
            ("UNION", "Union", "Combine volumes of selected meshes"),
            ("DIFFERENCE", "Difference", "Subtract secondary cutters from active mesh"),
            ("INTERSECT", "Intersection", "Keep only intersecting volume"),
        ],
        default="DIFFERENCE",
    )
    solver: EnumProperty(
        name="Solver",
        items=[
            ("EXACT", "Exact", "Exact Blender boolean solver"),
            ("FLOAT", "Float (Fast)", "Fast floating-point solver"),
            ("MANIFOLD", "Manifold", "Manifold boolean solver"),
        ],
        default="EXACT",
    )
    hide_cutter: BoolProperty(name="Wireframe Cutter", default=True)
    apply_modifier: BoolProperty(name="Apply Immediately", default=False)

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        if context.mode == "EDIT_MESH":
            return bpy.ops.mesh.intersect_boolean(operation=self.operation)

        meshes = [
            o for o in (getattr(context, "selected_objects", ()) or ()) if o is not None and o.type == "MESH"
        ]
        if len(meshes) < 2:
            self.report({"WARNING"}, "Select at least 2 Mesh objects (last active = base, others = cutters)")
            return {"CANCELLED"}

        active = getattr(context, "active_object", None)
        target = active if active in meshes else meshes[0]
        cutters = [o for o in meshes if o != target]

        for cutter in cutters:
            mod = target.modifiers.new(name=f"MayaBoolean_{self.operation.title()}", type="BOOLEAN")
            mod.operation = self.operation
            mod.object = cutter
            try:
                mod.solver = self.solver
            except (TypeError, ValueError):
                mod.solver = "EXACT"
            if self.hide_cutter:
                cutter.display_type = "WIRE"
                cutter.hide_render = True
            if self.apply_modifier:
                with context.temp_override(object=target, active_object=target):
                    bpy.ops.object.modifier_apply(modifier=mod.name)

        state = "applied" if self.apply_modifier else "modifier added"
        self.report({"INFO"}, f"Boolean {self.operation.title()} ({state}) on '{target.name}'")
        return {"FINISHED"}


class MAYA_UX_OT_reduce_mesh(bpy.types.Operator):
    """Non-destructive Maya Reduce via Decimate modifier (optional Apply Immediately)."""

    bl_idname = "maya_ux.reduce_mesh"
    bl_label = "Reduce"
    bl_options = {"REGISTER", "UNDO"}

    decimate_type: EnumProperty(
        name="Method",
        items=[
            ("COLLAPSE", "Collapse (%)", "Reduce polygon count uniformly toward target Ratio"),
            ("UNSUBDIV", "Un-Subdivide", "Reverse Catmull-Clark / grid subdivisions"),
            ("DISSOLVE", "Planar", "Dissolve coplanar faces below Angle Limit"),
        ],
        default="COLLAPSE",
    )
    ratio: FloatProperty(name="Ratio", default=0.5, min=0.01, max=1.0, subtype="FACTOR")
    iterations: IntProperty(name="Iterations", default=2, min=1, max=8)
    angle_limit: FloatProperty(
        name="Angle Limit",
        subtype="ANGLE",
        default=math.radians(5.0),
        min=0.0,
        max=math.pi,
    )
    apply_modifier: BoolProperty(name="Apply Immediately", default=False)

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        meshes = [
            o for o in (getattr(context, "selected_objects", ()) or ()) if o is not None and o.type == "MESH"
        ]
        if not meshes and context.active_object is not None and context.active_object.type == "MESH":
            meshes = [context.active_object]

        was_edit = context.mode != "OBJECT"
        if was_edit and self.apply_modifier:
            bpy.ops.object.mode_set(mode="OBJECT")

        updated = 0
        for obj in meshes:
            mod = obj.modifiers.get("MayaReduce") or next(
                (m for m in obj.modifiers if m.type == "DECIMATE"), None
            )
            if mod is None:
                mod = obj.modifiers.new(name="MayaReduce", type="DECIMATE")
            mod.decimate_type = self.decimate_type
            mod.ratio = self.ratio
            mod.iterations = self.iterations
            mod.angle_limit = self.angle_limit
            if self.apply_modifier:
                with context.temp_override(object=obj, active_object=obj):
                    bpy.ops.object.modifier_apply(modifier=mod.name)
            updated += 1

        if was_edit and self.apply_modifier and context.active_object is not None:
            bpy.ops.object.mode_set(mode="EDIT")

        state = "applied" if self.apply_modifier else "modifier added"
        self.report({"INFO"}, f"Maya Reduce ({self.decimate_type}): {state} on {updated} mesh(es)")
        return {"FINISHED"}


class MAYA_UX_OT_uv_mapping(bpy.types.Operator):
    """Apply Maya-style UV Mapping (Automatic/Smart, Planar, Box/Cube, Cylindrical, Spherical)."""

    bl_idname = "maya_ux.uv_mapping"
    bl_label = "UV Mapping"
    bl_options = {"REGISTER", "UNDO"}

    method: EnumProperty(
        name="Projection",
        items=[
            ("SMART", "Automatic (Smart UV)", "Automatic angle-based UV layout"),
            ("PLANAR", "Planar (From View)", "Planar UV projection from current 3D view"),
            ("CUBE", "Box / Cube", "Six-sided cubic UV projection"),
            ("CYLINDER", "Cylindrical", "Cylindrical UV projection aligned to object"),
            ("SPHERE", "Spherical", "Spherical UV projection aligned to object"),
        ],
        default="SMART",
    )
    angle_limit: FloatProperty(
        name="Angle Limit",
        subtype="ANGLE",
        default=math.radians(66.0),
        min=math.radians(1.0),
        max=math.radians(89.0),
    )
    island_margin: FloatProperty(name="Island Margin", default=0.02, min=0.0, max=0.5)

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def execute(self, context):
        was_edit = context.mode == "EDIT_MESH"
        if not was_edit:
            if not _ensure_active_mesh_in_edit(context):
                return {"CANCELLED"}
            bpy.ops.mesh.select_mode(type="FACE")
            bpy.ops.mesh.select_all(action="SELECT")

        for obj in _collect_edit_meshes(context):
            if obj.data is not None and not obj.data.uv_layers:
                obj.data.uv_layers.new(name="UVMap")

        try:
            if self.method == "SMART":
                bpy.ops.uv.smart_project(angle_limit=self.angle_limit, island_margin=self.island_margin)
            elif self.method == "CUBE":
                bpy.ops.uv.cube_project()
            elif self.method == "CYLINDER":
                bpy.ops.uv.cylinder_project(direction="ALIGN_TO_OBJECT")
            elif self.method == "SPHERE":
                bpy.ops.uv.sphere_project(direction="ALIGN_TO_OBJECT")
            else:  # PLANAR
                try:
                    bpy.ops.uv.project_from_view(scale_to_bounds=True)
                except RuntimeError:
                    bpy.ops.uv.smart_project(angle_limit=self.angle_limit, island_margin=self.island_margin)
        finally:
            if not was_edit:
                bpy.ops.object.mode_set(mode="OBJECT")

        self.report({"INFO"}, f"UV Mapping ({self.method.title()}) applied")
        return {"FINISHED"}


class MAYA_UX_OT_cleanup_mesh(bpy.types.Operator):
    """Maya Mesh > Cleanup dialog (Merge Vertices, Delete Loose, Degenerate, N-gons, Concave, Non-Planar)."""

    bl_idname = "maya_ux.cleanup_mesh"
    bl_label = "Cleanup Options"
    bl_options = {"REGISTER", "UNDO"}

    merge_by_distance: BoolProperty(name="Merge by Distance", default=True)
    merge_distance: FloatProperty(name="Merge Threshold", default=0.0001, min=0.0, max=0.5, precision=5)
    delete_loose: BoolProperty(name="Delete Loose Verts / Edges", default=True)
    dissolve_degenerate: BoolProperty(name="Dissolve Degenerate Geometry", default=True)
    triangulate_ngons: BoolProperty(name="Triangulate Faces > 4 Sides (N-gons)", default=False)
    split_concave: BoolProperty(name="Split Concave Faces", default=False)
    split_nonplanar: BoolProperty(name="Split Non-Planar Faces", default=False)
    nonplanar_angle: FloatProperty(
        name="Non-Planar Angle",
        subtype="ANGLE",
        default=math.radians(5.0),
        min=0.0,
        max=math.pi,
    )
    recalc_normals: BoolProperty(name="Recalculate Normals Outside", default=True)

    @classmethod
    def poll(cls, context):
        return _has_selected_or_active_mesh(context)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=330)

    def execute(self, context):
        notes: list[str] = []
        kwargs = {
            "merge_by_distance": self.merge_by_distance,
            "merge_distance": self.merge_distance,
            "delete_loose": self.delete_loose,
            "dissolve_degenerate": self.dissolve_degenerate,
            "triangulate_ngons": self.triangulate_ngons,
            "split_concave": self.split_concave,
            "split_nonplanar": self.split_nonplanar,
            "nonplanar_angle": self.nonplanar_angle,
            "recalc_normals": self.recalc_normals,
        }

        if context.mode == "EDIT_MESH":
            for obj in _collect_edit_meshes(context):
                bm = bmesh.from_edit_mesh(obj.data)
                sel_f = [f for f in bm.faces if f.select]
                sel_e = [e for e in bm.edges if e.select]
                sel_v = [v for v in bm.verts if v.select]
                t_f = sel_f if sel_f else list(bm.faces)
                t_e = sel_e if sel_e else list(bm.edges)
                t_v = sel_v if sel_v else list(bm.verts)
                notes.extend(_run_cleanup_bmesh(bm, t_f, t_e, t_v, **kwargs))
                bm.select_flush_mode()
                bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
        else:
            for mesh in _collect_unique_object_meshes(context):
                bm = bmesh.new()
                try:
                    bm.from_mesh(mesh)
                    notes.extend(
                        _run_cleanup_bmesh(bm, list(bm.faces), list(bm.edges), list(bm.verts), **kwargs)
                    )
                    bm.to_mesh(mesh)
                    mesh.update()
                finally:
                    bm.free()

        self.report({"INFO"}, "Cleanup: " + (", ".join(notes) if notes else "mesh is clean"))
        return {"FINISHED"}


class MAYA_UX_OT_project_curve_on_mesh(bpy.types.Operator):
    """Non-destructive Curve projection onto a Mesh surface using Shrinkwrap (Maya Project Curve on Mesh)."""

    bl_idname = "maya_ux.project_curve_on_mesh"
    bl_label = "Project Curve on Mesh"
    bl_options = {"REGISTER", "UNDO"}

    wrap_method: EnumProperty(
        name="Projection Mode",
        items=[
            ("NEAREST_SURFACEPOINT", "Closest Surface Point", "Project onto nearest point on mesh surface"),
            ("PROJECT", "View / Axis Project", "Project along curve local Z axis"),
        ],
        default="NEAREST_SURFACEPOINT",
    )
    offset: FloatProperty(name="Surface Offset", default=0.001, min=-1.0, max=1.0)
    apply_modifier: BoolProperty(name="Apply Immediately", default=False)

    @classmethod
    def poll(cls, context):
        curve_obj, mesh_obj = _find_curve_and_mesh_pair(context)
        return curve_obj is not None and mesh_obj is not None

    def execute(self, context):
        curve_obj, mesh_obj = _find_curve_and_mesh_pair(context)
        if curve_obj is None or mesh_obj is None:
            self.report({"WARNING"}, "Select both 1 Curve and 1 Mesh object")
            return {"CANCELLED"}

        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        proj_data = curve_obj.data.copy()
        proj_obj = bpy.data.objects.new(f"{curve_obj.name}_Projected", proj_data)
        proj_obj.matrix_world = curve_obj.matrix_world.copy()
        target_col = curve_obj.users_collection[0] if curve_obj.users_collection else context.scene.collection
        target_col.objects.link(proj_obj)

        mod = proj_obj.modifiers.new(name="MayaCurveProject", type="SHRINKWRAP")
        mod.target = mesh_obj
        mod.wrap_method = self.wrap_method
        mod.offset = self.offset
        mod.use_apply_on_spline = True

        bpy.ops.object.select_all(action="DESELECT")
        proj_obj.select_set(True)
        context.view_layer.objects.active = proj_obj

        if self.apply_modifier:
            with context.temp_override(object=proj_obj, active_object=proj_obj):
                bpy.ops.object.modifier_apply(modifier=mod.name)

        self.report({"INFO"}, f"Projected '{curve_obj.name}' onto '{mesh_obj.name}' -> '{proj_obj.name}'")
        return {"FINISHED"}


class MAYA_UX_OT_split_mesh_with_curve(bpy.types.Operator):
    """Project selected Curve cuts onto selected Mesh via Knife Project (Maya Split Mesh with Curve)."""

    bl_idname = "maya_ux.split_mesh_with_curve"
    bl_label = "Split Mesh with Curve"
    bl_options = {"REGISTER", "UNDO"}

    cut_through: BoolProperty(name="Cut Through", default=False)

    @classmethod
    def poll(cls, context):
        curve_obj, mesh_obj = _find_curve_and_mesh_pair(context)
        return curve_obj is not None and mesh_obj is not None

    def execute(self, context):
        curve_obj, mesh_obj = _find_curve_and_mesh_pair(context)
        if curve_obj is None or mesh_obj is None:
            self.report({"WARNING"}, "Select both 1 Curve and 1 Mesh object")
            return {"CANCELLED"}

        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")

        bpy.ops.object.select_all(action="DESELECT")
        curve_obj.select_set(True)
        mesh_obj.select_set(True)
        context.view_layer.objects.active = mesh_obj

        bpy.ops.object.mode_set(mode="EDIT")
        curve_obj.select_set(True)
        try:
            res = bpy.ops.mesh.knife_project(cut_through=self.cut_through)
            self.report({"INFO"}, f"Split '{mesh_obj.name}' with curve '{curve_obj.name}'")
            return res
        except RuntimeError as exc:
            self.report({"WARNING"}, f"Split Mesh with Curve requires an active 3D View: {exc}")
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
    MAYA_UX_OT_maya_mirror,
    MAYA_UX_OT_boolean_op,
    MAYA_UX_OT_reduce_mesh,
    MAYA_UX_OT_uv_mapping,
    MAYA_UX_OT_cleanup_mesh,
    MAYA_UX_OT_project_curve_on_mesh,
    MAYA_UX_OT_split_mesh_with_curve,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
