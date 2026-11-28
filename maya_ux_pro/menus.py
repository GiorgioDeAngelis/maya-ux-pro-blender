from __future__ import annotations

import bpy

from .preferences import is_macos_layout


class VIEW3D_MT_maya_component_pie(bpy.types.Menu):
    """Maya RMB Marking Menu for Object & Component mode switching."""

    bl_idname = "VIEW3D_MT_maya_component_pie"
    bl_label = "Maya Component Marking Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()

        # W: Vertex
        op = pie.operator("maya_ux.component_mode", text="Vertex", icon="VERTEXSEL")
        op.mode = "VERT"

        # E: Face
        op = pie.operator("maya_ux.component_mode", text="Face", icon="FACESEL")
        op.mode = "FACE"

        # S: Object Mode (+ Object actions box below in Object Mode)
        if context.mode == "EDIT_MESH":
            op = pie.operator("maya_ux.component_mode", text="Object Mode", icon="OBJECT_DATAMODE")
            op.mode = "OBJECT"
        else:
            col = pie.column()
            op = col.operator("maya_ux.component_mode", text="Object Mode", icon="OBJECT_DATAMODE")
            op.mode = "OBJECT"
            col.separator()
            box = col.box().column(align=True)
            box.operator("object.shade_smooth", text="Shade Smooth", icon="SHADING_RENDERED")
            box.operator("object.shade_auto_smooth", text="Shade Auto Smooth", icon="MOD_SMOOTH")
            box.operator("object.shade_flat", text="Shade Flat", icon="SHADING_SOLID")
            box.separator()
            box.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
            box.operator("maya_ux.smooth_mesh", text="Smooth", icon="MOD_SUBSURF")
            box.separator()
            box.operator("view3d.view_selected", text="Frame Selected (F)", icon="ZOOM_SELECTED")

        # N: Edge
        op = pie.operator("maya_ux.component_mode", text="Edge", icon="EDGESEL")
        op.mode = "EDGE"

        # NW: Multi-Component
        op = pie.operator("maya_ux.component_mode", text="Multi-Component", icon="UV_VERTEXSEL")
        op.mode = "MULTI"

        # NE: Edge Loop (Edit) or empty breathing room (Object)
        if context.mode == "EDIT_MESH":
            if hasattr(bpy.ops.mesh, "select_edge_loop_multi"):
                pie.operator("mesh.select_edge_loop_multi", text="Select Edge Loop", icon="EDGESEL")
            else:
                pie.operator("mesh.loop_multi_select", text="Select Edge Loop", icon="EDGESEL").ring = False
        else:
            pie.separator()

        # SW: Isolate Select
        pie.operator("maya_ux.isolate_select", text="Isolate Select", icon="HIDE_OFF")

        # SE: Center Pivot
        pie.operator("maya_ux.pivot_action", text="Center Pivot", icon="PIVOT_BOUNDBOX").action = "CENTER"


class VIEW3D_MT_maya_soften_harden(bpy.types.Menu):
    """Maya Soften/Harden Edge submenu."""

    bl_idname = "VIEW3D_MT_maya_soften_harden"
    bl_label = "Soften / Harden Edge"

    def draw(self, context):
        layout = self.layout
        layout.operator("maya_ux.soften_harden_edges", text="Soften Edge", icon="SHADING_RENDERED").action = "SOFTEN"
        layout.operator(
            "maya_ux.soften_harden_edges", text="Soften/Harden (Auto Angle)", icon="MOD_SMOOTH"
        ).action = "AUTO"
        layout.operator("maya_ux.soften_harden_edges", text="Harden Edge", icon="SHADING_SOLID").action = "HARDEN"


class VIEW3D_MT_maya_primitives(bpy.types.Menu):
    """Maya Polygon Primitives submenu."""

    bl_idname = "VIEW3D_MT_maya_primitives"
    bl_label = "Create Primitives"

    def draw(self, context):
        layout = self.layout
        layout.operator("mesh.primitive_cube_add", text="Polygon Cube", icon="MESH_CUBE")
        layout.operator("mesh.primitive_uv_sphere_add", text="Polygon Sphere", icon="MESH_UVSPHERE")
        layout.operator("mesh.primitive_cylinder_add", text="Polygon Cylinder", icon="MESH_CYLINDER")
        layout.operator("mesh.primitive_plane_add", text="Polygon Plane", icon="MESH_PLANE")
        layout.operator("mesh.primitive_cone_add", text="Polygon Cone", icon="MESH_CONE")
        layout.operator("mesh.primitive_torus_add", text="Polygon Torus", icon="MESH_TORUS")
        layout.separator()
        layout.operator("maya_ux.group_selected", text="Maya Null Group", icon="OUTLINER_OB_EMPTY")
        layout.operator("maya_ux.cam_from_view", text="Camera from View", icon="CAMERA_DATA")


class VIEW3D_MT_maya_object_history(bpy.types.Menu):
    """Maya Freeze & History submenu."""

    bl_idname = "VIEW3D_MT_maya_object_history"
    bl_label = "Freeze & History"

    def draw(self, context):
        layout = self.layout
        layout.operator("maya_ux.freeze_transforms", text="Freeze Transforms", icon="FREEZE")
        layout.operator("maya_ux.delete_history", text="Delete History", icon="TRASH")
        layout.separator()
        layout.operator("maya_ux.pivot_action", text="Center Pivot", icon="PIVOT_BOUNDBOX").action = "CENTER"
        layout.operator("maya_ux.reset_transforms", text="Reset Transforms", icon="LOOP_BACK").channel = "ALL"


class VIEW3D_MT_maya_modeling_pie(bpy.types.Menu):
    """Maya Shift+RMB 3-Context Modeling Marking Menu (Edit Mesh / Object Mesh / Empty Scene)."""

    bl_idname = "VIEW3D_MT_maya_modeling_pie"
    bl_label = "Maya Modeling Marking Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()

        if context.mode == "EDIT_MESH":
            # 7 1-line radial slots (W, E, _, N, NW, NE, SW, SE) + South column box
            pie.operator("mesh.bevel", text="Bevel", icon="MOD_BEVEL")
            pie.operator("maya_ux.maya_extrude", text="Extrude (Maya)", icon="FACESEL")

            col = pie.column()
            col.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
            col.separator()
            box = col.box().column(align=True)
            r1 = box.row(align=True)
            r1.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
            r1.operator("maya_ux.smooth_mesh", text="Smooth", icon="MOD_SUBSURF")
            r2 = box.row(align=True)
            r2.operator("maya_ux.offset_edge_loop", text="Offset Loop", icon="MOD_MULTIRES")
            r2.operator("maya_ux.crease_tool", text="Crease Tool", icon="EDGESEL")
            r3 = box.row(align=True)
            r3.operator("maya_ux.fill_holes", text="Fill Holes", icon="MESH_CIRCLE")
            r3.operator("maya_ux.append_polygon", text="Append Poly", icon="MOD_BUILD")
            r4 = box.row(align=True)
            r4.operator("maya_ux.triangulate_faces", text="Triangulate", icon="MOD_TRIANGULATE")
            r4.operator("maya_ux.quadrangulate_faces", text="Quadrangulate", icon="MESH_PLANE")
            r5 = box.row(align=True)
            r5.operator("mesh.vertices_smooth", text="Smooth Verts", icon="MOD_SMOOTH")
            r5.menu("VIEW3D_MT_maya_soften_harden", text="Soften/Harden", icon="SHADING_RENDERED")

            pie.operator("maya_ux.insert_edge_loop", text="Insert Edge Loop", icon="MOD_MULTIRES")
            pie.operator("maya_ux.multi_cut", text="Multi-Cut (Knife)", icon="SCULPTMODE_HLT")
            pie.operator("mesh.bridge_edge_loops", text="Bridge Loops", icon="MOD_SOLIDIFY")
            pie.operator("wm.call_menu", text="Merge (M)", icon="SNAP_VERTEX").name = "VIEW3D_MT_edit_mesh_merge"
            pie.operator("maya_ux.connect_components", text="Connect Tool", icon="MOD_EDGESPLIT")
            return

        has_mesh = any(
            o is not None and o.type == "MESH"
            for o in (getattr(context, "selected_objects", ()) or ())
        )
        if has_mesh:
            # Object Mode with Mesh selected: Polygon Tools Marking Menu
            pie.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
            pie.operator("maya_ux.maya_extrude", text="Extrude (Maya)", icon="FACESEL")

            col = pie.column()
            rtop = col.row(align=True)
            rtop.operator("maya_ux.combine", text="Combine", icon="SELECT_EXTEND")
            rtop.operator("maya_ux.separate", text="Separate", icon="UNLINKED")
            col.separator()
            box = col.box().column(align=True)
            r1 = box.row(align=True)
            r1.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
            r1.operator("maya_ux.fill_holes", text="Fill Holes", icon="MESH_CIRCLE")
            r2 = box.row(align=True)
            r2.operator("maya_ux.triangulate_faces", text="Triangulate", icon="MOD_TRIANGULATE")
            r2.operator("maya_ux.quadrangulate_faces", text="Quadrangulate", icon="MESH_PLANE")
            r3 = box.row(align=True)
            r3.operator("maya_ux.start_quad_draw", text="Quad Draw", icon="MOD_BUILD")
            r3.operator("maya_ux.append_polygon", text="Append Poly", icon="FACESEL")
            r4 = box.row(align=True)
            r4.menu("VIEW3D_MT_maya_soften_harden", text="Soften/Harden", icon="SHADING_RENDERED")
            r4.menu("VIEW3D_MT_maya_object_history", text="Freeze / History", icon="FREEZE")
            r5 = box.row(align=True)
            r5.menu("VIEW3D_MT_maya_primitives", text="Create Primitives", icon="MESH_CUBE")

            pie.operator("maya_ux.insert_edge_loop", text="Insert Edge Loop", icon="MOD_MULTIRES")
            pie.operator("maya_ux.multi_cut", text="Multi-Cut (Knife)", icon="SCULPTMODE_HLT")
            pie.operator("maya_ux.smooth_mesh", text="Smooth", icon="MOD_SUBSURF")
            pie.operator("maya_ux.smooth_preview", text="Subdiv Proxy", icon="MOD_SUBSURF").level = 2
            pie.operator("maya_ux.sculpt_tool", text="Sculpt Tool", icon="SCULPTMODE_HLT")
        else:
            # Object Mode without Mesh selection: Maya Polygon Primitives creation
            pie.operator("mesh.primitive_cube_add", text="Polygon Cube", icon="MESH_CUBE")
            pie.operator("mesh.primitive_uv_sphere_add", text="Polygon Sphere", icon="MESH_UVSPHERE")
            pie.operator("mesh.primitive_plane_add", text="Polygon Plane", icon="MESH_PLANE")
            pie.operator("mesh.primitive_cylinder_add", text="Polygon Cylinder", icon="MESH_CYLINDER")
            pie.operator("mesh.primitive_cone_add", text="Polygon Cone", icon="MESH_CONE")
            pie.operator("mesh.primitive_torus_add", text="Polygon Torus", icon="MESH_TORUS")
            pie.operator("maya_ux.group_selected", text="Maya Null Group", icon="OUTLINER_OB_EMPTY")
            pie.operator("maya_ux.cam_from_view", text="Camera from View", icon="CAMERA_DATA")


class VIEW3D_MT_maya_view_pie(bpy.types.Menu):
    """Maya Spacebar View & Quad Camera Pie Menu."""

    bl_idname = "VIEW3D_MT_maya_view_pie"
    bl_label = "Maya View Marking Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()
        pie.operator("view3d.view_axis", text="Left", icon="TRIA_LEFT").type = "LEFT"
        pie.operator("view3d.view_axis", text="Right", icon="TRIA_RIGHT").type = "RIGHT"
        pie.operator("view3d.view_axis", text="Bottom", icon="TRIA_DOWN").type = "BOTTOM"
        pie.operator("view3d.view_axis", text="Top", icon="TRIA_UP").type = "TOP"
        pie.operator("view3d.view_axis", text="Front", icon="AXIS_FRONT").type = "FRONT"
        pie.operator("view3d.view_axis", text="Back", icon="AXIS_SIDE").type = "BACK"
        pie.operator("view3d.view_camera", text="Camera", icon="CAMERA_DATA")
        pie.operator("maya_ux.toggle_quad_view", text="Toggle Quad View", icon="VIEW_ORTHO")


class VIEW3D_MT_maya_pivot_pie(bpy.types.Menu):
    """Maya Alt+D Pivot Operations Pie Menu."""

    bl_idname = "VIEW3D_MT_maya_pivot_pie"
    bl_label = "Maya Pivot Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()
        pie.operator("maya_ux.pivot_action", text="World Origin (0,0,0)", icon="WORLD").action = "WORLD_ORIGIN"
        pie.operator("maya_ux.pivot_action", text="Match Active Pivot", icon="PIVOT_ACTIVE").action = "TO_ACTIVE"
        pie.operator("maya_ux.pivot_action", text="Bottom Center", icon="ANCHOR_BOTTOM").action = "BOTTOM_CENTER"
        pie.operator("maya_ux.pivot_action", text="Center Pivot", icon="PIVOT_BOUNDBOX").action = "CENTER"
        pie.operator("maya_ux.toggle_edit_pivot", text="Edit Pivot (D)", icon="OBJECT_ORIGIN")
        pie.operator("maya_ux.reset_transforms", text="Reset Transforms", icon="LOOP_BACK").channel = "ALL"


class GRAPH_MT_maya_tangents_pie(bpy.types.Menu):
    """Maya Graph Editor Tangents & View Marking Menu (T)."""

    bl_idname = "GRAPH_MT_maya_tangents_pie"
    bl_label = "Maya Graph Tangents"

    def draw(self, context):
        pie = self.layout.menu_pie()
        pie.operator("maya_ux.graph_tangent", text="Linear (1)", icon="IPO_LINEAR").preset = "LINEAR"
        pie.operator("maya_ux.graph_tangent", text="Spline (4)", icon="IPO_BEZIER").preset = "SPLINE"
        pie.operator("maya_ux.graph_tangent", text="Stepped (3)", icon="IPO_CONSTANT").preset = "STEPPED"
        pie.operator("maya_ux.graph_tangent", text="Auto / Flat (2)", icon="HANDLE_AUTO").preset = "AUTO_FLAT"
        pie.operator("maya_ux.graph_tangent", text="Break Tangents (Free)", icon="HANDLE_FREE").preset = "FREE"
        pie.operator("maya_ux.graph_tangent", text="Unify Tangents (Aligned)", icon="HANDLE_ALIGNED").preset = "ALIGNED"
        pie.operator("graph.view_selected", text="Frame Selected (F)", icon="ZOOM_SELECTED")
        pie.operator("graph.view_all", text="Frame All (A)", icon="VIEWALL")


class IMAGE_MT_maya_uv_pie(bpy.types.Menu):
    """Maya UV Editor RMB Marking Menu."""

    bl_idname = "IMAGE_MT_maya_uv_pie"
    bl_label = "Maya UV Marking Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()
        m = "⌘" if is_macos_layout(context) else "Ctrl+"
        s = "⇧" if is_macos_layout(context) else "Shift+"
        pie.operator("maya_ux.uv_mode", text="UV Vertex", icon="UV_VERTEXSEL").mode = "VERTEX"
        pie.operator("maya_ux.uv_mode", text="UV Face", icon="UV_FACESEL").mode = "FACE"
        pie.operator("maya_ux.uv_mode", text="UV Shell (Island)", icon="UV_ISLANDSEL").mode = "ISLAND"
        pie.operator("maya_ux.uv_mode", text="UV Edge", icon="UV_EDGESEL").mode = "EDGE"
        pie.operator("uv.mark_seam", text=f"Cut Seams ({s}X)", icon="MOD_EDGESPLIT").clear = False
        pie.operator("uv.stitch", text=f"Sew / Stitch ({s}S)", icon="AUTOMERGE_ON")
        pie.operator("uv.unwrap", text=f"Unfold ({m}U)", icon="MOD_UVPROJECT")
        pie.operator("uv.pack_islands", text=f"Layout UVs ({m}L)", icon="UV_DATA")


CLASSES = (
    VIEW3D_MT_maya_soften_harden,
    VIEW3D_MT_maya_primitives,
    VIEW3D_MT_maya_object_history,
    VIEW3D_MT_maya_component_pie,
    VIEW3D_MT_maya_modeling_pie,
    VIEW3D_MT_maya_view_pie,
    VIEW3D_MT_maya_pivot_pie,
    GRAPH_MT_maya_tangents_pie,
    IMAGE_MT_maya_uv_pie,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
