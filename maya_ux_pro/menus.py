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
            box.operator("maya_ux.soften_harden_edges", text="Shade Smooth", icon="SHADING_RENDERED").action = "SOFTEN"
            box.operator("maya_ux.soften_harden_edges", text="Shade Auto Smooth", icon="MOD_SMOOTH").action = "AUTO"
            box.operator("maya_ux.soften_harden_edges", text="Shade Flat", icon="SHADING_SOLID").action = "HARDEN"
            box.separator()
            box.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
            box.operator("maya_ux.smooth_mesh", text="Smooth", icon="MOD_SUBSURF")
            box.separator()
            box.operator("view3d.view_selected", text="Frame Selected (F)", icon="ZOOM_SELECTED")
            box.separator()
            box.operator(
                "maya_ux.hypershade_isolate_object_shaders",
                text="Isolate Object Shader (Hypershade)",
                icon="MATERIAL",
            )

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


class VIEW3D_MT_maya_lock_normals(bpy.types.Menu):
    """Maya Lock / Unlock Normals submenu (Custom Split Normals Data)."""

    bl_idname = "VIEW3D_MT_maya_lock_normals"
    bl_label = "Lock / Unlock Normals"

    def draw(self, context):
        layout = self.layout
        meshes = [
            o.data
            for o in (getattr(context, "selected_objects", ()) or ())
            if o is not None and o.type == "MESH" and o.data is not None
        ]
        if not meshes:
            active = getattr(context, "active_object", None)
            if active is not None and active.type == "MESH" and active.data is not None:
                meshes = [active.data]
        is_locked = any(m.has_custom_normals for m in meshes)
        if is_locked:
            layout.label(text="Locked (Custom Split Normals)", icon="LOCKED")
        else:
            layout.label(text="Unlocked (Auto Normals)", icon="UNLOCKED")
        layout.separator()
        layout.operator(
            "maya_ux.lock_unlock_normals",
            text="Unlock Normals (Clear Custom Split)",
            icon="UNLOCKED",
        ).action = "UNLOCK"
        layout.operator(
            "maya_ux.lock_unlock_normals",
            text="Lock Normals (Freeze Custom Split)",
            icon="LOCKED",
        ).action = "LOCK"
        layout.separator()
        layout.operator(
            "maya_ux.lock_unlock_normals",
            text="Toggle Lock / Unlock Normals",
            icon="NORMALS_VERTEX_FACE",
        ).action = "TOGGLE"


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


class VIEW3D_MT_maya_booleans(bpy.types.Menu):
    """Maya Booleans submenu (Union / Difference / Intersection)."""

    bl_idname = "VIEW3D_MT_maya_booleans"
    bl_label = "Booleans"

    def draw(self, context):
        layout = self.layout
        layout.operator("maya_ux.boolean_op", text="Union", icon="MOD_BOOLEAN").operation = "UNION"
        layout.operator("maya_ux.boolean_op", text="Difference", icon="MOD_BOOLEAN").operation = "DIFFERENCE"
        layout.operator("maya_ux.boolean_op", text="Intersection", icon="MOD_BOOLEAN").operation = "INTERSECT"


class VIEW3D_MT_maya_uv_mapping(bpy.types.Menu):
    """Maya UV Mapping & UV Tools cascade submenu."""

    bl_idname = "VIEW3D_MT_maya_uv_mapping"
    bl_label = "UV Mapping"

    def draw(self, context):
        layout = self.layout
        layout.operator("maya_ux.uv_mapping", text="Automatic (Smart UV)", icon="UV_ISLANDSEL").method = "SMART"
        layout.operator("maya_ux.uv_mapping", text="Planar (From View)", icon="UV_FACESEL").method = "PLANAR"
        layout.operator("maya_ux.uv_mapping", text="Box / Cube", icon="MESH_CUBE").method = "CUBE"
        layout.operator("maya_ux.uv_mapping", text="Cylindrical", icon="MESH_CYLINDER").method = "CYLINDER"
        layout.operator("maya_ux.uv_mapping", text="Spherical", icon="MESH_UVSPHERE").method = "SPHERE"
        layout.separator()
        layout.operator("maya_ux.uv_cut_and_sew_3d", text="3D Cut & Sew UV Tool", icon="MOD_EDGESPLIT")
        layout.operator("maya_ux.uv_auto_seams", text="Auto Seams", icon="SCULPTMODE_HLT")
        layout.operator("maya_ux.uv_unfold", text="Unfold", icon="MOD_UVPROJECT")
        layout.operator("maya_ux.uv_optimize", text="Optimize", icon="MOD_SMOOTH")
        layout.operator("maya_ux.uv_layout", text="Layout", icon="UV_DATA")
        layout.operator("maya_ux.uv_flip", text="Flip U", icon="MOD_MIRROR").axis = "U"
        layout.operator("maya_ux.uv_toggle_texture_borders", text="Texture Borders", icon="EDGESEL")
        layout.separator()
        layout.operator("maya_ux.open_uv_editor", text="Open UV Editor (Floating)", icon="WINDOW")
        layout.operator("maya_ux.uv_set_editor", text="UV Set Editor...", icon="GROUP_UVS")


class VIEW3D_MT_maya_curve_mesh(bpy.types.Menu):
    """Maya Curve on Mesh projection & splitting submenu."""

    bl_idname = "VIEW3D_MT_maya_curve_mesh"
    bl_label = "Curve on Mesh"

    def draw(self, context):
        layout = self.layout
        layout.operator("maya_ux.project_curve_on_mesh", text="Project Curve on Mesh", icon="CURVE_BEZCURVE")
        layout.operator("maya_ux.split_mesh_with_curve", text="Split Mesh with Curve", icon="MOD_EDGESPLIT")


class VIEW3D_MT_maya_poly_display(bpy.types.Menu):
    """Maya Polygon Display viewport toggles submenu."""

    bl_idname = "VIEW3D_MT_maya_poly_display"
    bl_label = "Polygon Display"

    def draw(self, context):
        from .preferences import get_prefs

        layout = self.layout
        space = getattr(context, "space_data", None)
        prefs = get_prefs(context)

        if space is not None and getattr(space, "type", "") == "VIEW_3D":
            layout.prop(space.shading, "show_backface_culling", text="Backface Culling")
            layout.prop(space.overlay, "show_face_orientation", text="Face Orientation")
            layout.prop(space.overlay, "show_face_normals", text="Face Normals")
            layout.prop(space.overlay, "show_vertex_normals", text="Vertex Normals")
            layout.separator()
            layout.prop(space.overlay, "show_face_center", text="Face Centers")
            layout.prop(space.overlay, "show_edge_crease", text="Crease Edges")
            layout.prop(space.overlay, "show_edge_sharp", text="Sharp Edges")
            layout.prop(space.overlay, "show_edge_seams", text="UV Seams")
            layout.separator()
            layout.prop(prefs, "maya_selected_wireframe", text="Selection Wireframe (Maya)")
            layout.prop(space.overlay, "show_wireframes", text="Wireframe on Shaded (All)")
        else:
            layout.prop(prefs, "maya_selected_wireframe", text="Selection Wireframe (Maya)")
            layout.operator("maya_ux.toggle_wireframe_on_shaded", text="Wireframe on Shaded", icon="SHADING_WIRE")


class VIEW3D_MT_maya_invisible_faces(bpy.types.Menu):
    """Cascade submenu for Maya Assign / Reveal Invisible Faces."""

    bl_idname = "VIEW3D_MT_maya_invisible_faces"
    bl_label = "Invisible Faces"

    def draw(self, context):
        layout = self.layout
        layout.operator(
            "maya_ux.assign_invisible_faces",
            text="Assign Invisible Faces",
            icon="HIDE_ON",
        ).action = "HIDE"
        layout.operator(
            "maya_ux.assign_invisible_faces",
            text="Reveal Invisible Faces",
            icon="HIDE_OFF",
        ).action = "REVEAL"


class VIEW3D_MT_maya_modeling_pie(bpy.types.Menu):
    """Maya Shift+RMB Context-Sensitive Marking Menu (Vertex / Edge / Face / Multi / Object Mesh / Empty)."""

    bl_idname = "VIEW3D_MT_maya_modeling_pie"
    bl_label = "Maya Modeling Marking Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()

        if context.mode == "EDIT_MESH":
            sel_mode = tuple(bool(x) for x in context.tool_settings.mesh_select_mode)

            # Vertex Marking Menu
            if sel_mode == (True, False, False):
                pie.operator("mesh.bevel", text="Chamfer Vertex", icon="MOD_BEVEL").affect = "VERTICES"
                pie.operator("maya_ux.maya_extrude", text="Extrude (Maya)", icon="VERTEXSEL")

                col = pie.column()
                col.ui_units_x = 15.0
                col.operator("maya_ux.smart_delete", text="Delete Vertices", icon="X")
                col.separator()
                sp = col.box().split(factor=0.5, align=True)
                c1 = sp.column(align=True)
                c2 = sp.column(align=True)
                c1.operator("maya_ux.multi_cut", text="Multi-Cut", icon="SCULPTMODE_HLT")
                c1.operator("maya_ux.append_polygon", text="Append Poly", icon="MOD_BUILD")
                c1.operator("maya_ux.cleanup_mesh", text="Cleanup...", icon="BRUSH_DATA")
                c2.operator("maya_ux.fill_holes", text="Fill Hole", icon="MESH_CIRCLE")
                c2.menu("VIEW3D_MT_maya_uv_mapping", text="Mapping (UV)", icon="UV")
                c2.menu("VIEW3D_MT_maya_poly_display", text="Polygon Display", icon="HIDE_OFF")

                pie.operator("mesh.vertices_smooth", text="Average Vertices", icon="MOD_SMOOTH")
                pie.operator("wm.call_menu", text="Merge Vertices", icon="SNAP_VERTEX").name = "VIEW3D_MT_edit_mesh_merge"
                pie.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
                pie.operator("maya_ux.apply_vertex_color", text="Apply Color...", icon="COLOR")
                pie.operator("maya_ux.connect_components", text="Connect Tool", icon="MOD_EDGESPLIT")
                return

            # Edge Marking Menu
            if sel_mode == (False, True, False):
                pie.operator("mesh.bevel", text="Bevel Edge", icon="MOD_BEVEL").affect = "EDGES"
                pie.operator("maya_ux.maya_extrude", text="Extrude Edge", icon="EDGESEL")

                col = pie.column()
                col.ui_units_x = 15.0
                col.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
                col.separator()
                sp = col.box().split(factor=0.5, align=True)
                c1 = sp.column(align=True)
                c2 = sp.column(align=True)
                c1.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
                c1.operator("mesh.bridge_edge_loops", text="Bridge", icon="MOD_SOLIDIFY")
                c1.operator("maya_ux.fill_holes", text="Fill Hole", icon="MESH_CIRCLE")
                c1.menu("VIEW3D_MT_maya_soften_harden", text="Soften/Harden", icon="SHADING_RENDERED")
                c2.operator("maya_ux.crease_tool", text="Crease Tool", icon="EDGESEL")
                c2.operator("maya_ux.multi_cut", text="Multi-Cut", icon="SCULPTMODE_HLT")
                c2.operator("maya_ux.connect_components", text="Connect Tool", icon="MOD_EDGESPLIT")
                c2.menu("VIEW3D_MT_maya_poly_display", text="Polygon Display", icon="HIDE_OFF")

                pie.operator("maya_ux.insert_edge_loop", text="Insert Edge Loop", icon="MOD_MULTIRES")
                pie.operator("maya_ux.offset_edge_loop", text="Offset Edge Loop", icon="MOD_MULTIRES")
                pie.operator("transform.edge_slide", text="Slide Edge Tool", icon="ARROW_LEFTRIGHT")
                pie.operator("maya_ux.spin_edge", text="Flip/Spin Edge", icon="FILE_REFRESH")
                pie.operator("maya_ux.edit_edge_flow", text="Edit Edge Flow", icon="SMOOTHCURVE")
                return

            # Face Marking Menu
            if sel_mode == (False, False, True):
                pie.operator("mesh.bevel", text="Bevel Face", icon="MOD_BEVEL").affect = "EDGES"
                pie.operator("maya_ux.maya_extrude", text="Extrude Face", icon="FACESEL")

                col = pie.column()
                col.ui_units_x = 15.0
                col.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
                col.separator()
                sp = col.box().split(factor=0.5, align=True)
                c1 = sp.column(align=True)
                c2 = sp.column(align=True)
                c1.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
                c1.operator("maya_ux.triangulate_faces", text="Triangulate", icon="MOD_TRIANGULATE")
                c1.operator("maya_ux.quadrangulate_faces", text="Quadrangulate", icon="MESH_PLANE")
                c1.operator("maya_ux.reduce_mesh", text="Reduce Faces", icon="MOD_DECIM")
                c2.operator("mesh.bridge_edge_loops", text="Bridge Faces", icon="MOD_SOLIDIFY")
                c2.menu("VIEW3D_MT_maya_invisible_faces", text="Invisible Faces", icon="HIDE_ON")
                c2.menu("VIEW3D_MT_maya_uv_mapping", text="Mapping (UV)", icon="UV")
                c2.menu("VIEW3D_MT_maya_poly_display", text="Polygon Display", icon="HIDE_OFF")

                pie.operator("maya_ux.smooth_mesh", text="Smooth Faces", icon="MOD_SUBSURF")
                pie.operator("mesh.poke", text="Poke Face", icon="MESH_ICOSPHERE")
                pie.operator("maya_ux.wedge_face", text="Wedge Face", icon="MOD_SCREW")
                pie.operator("maya_ux.extract_faces", text="Extract Faces", icon="UNLINKED")
                pie.operator("maya_ux.duplicate_faces", text="Duplicate Face", icon="DUPLICATE")
                return

            # Multi-Component Mode: unified Edit Mesh menu
            pie.operator("mesh.bevel", text="Bevel", icon="MOD_BEVEL")
            pie.operator("maya_ux.maya_extrude", text="Extrude (Maya)", icon="FACESEL")

            col = pie.column()
            col.ui_units_x = 15.0
            col.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
            col.separator()
            sp = col.box().split(factor=0.5, align=True)
            c1 = sp.column(align=True)
            c2 = sp.column(align=True)
            c1.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
            c1.operator("maya_ux.offset_edge_loop", text="Offset Loop", icon="MOD_MULTIRES")
            c1.operator("maya_ux.fill_holes", text="Fill Holes", icon="MESH_CIRCLE")
            c1.operator("maya_ux.triangulate_faces", text="Triangulate", icon="MOD_TRIANGULATE")
            c1.operator("maya_ux.edit_edge_flow", text="Edit Edge Flow", icon="SMOOTHCURVE")
            c1.operator("mesh.vertices_smooth", text="Smooth Vertices", icon="MOD_SMOOTH")
            c1.menu("VIEW3D_MT_maya_soften_harden", text="Soften/Harden", icon="SHADING_RENDERED")
            c1.menu("VIEW3D_MT_maya_booleans", text="Booleans", icon="MOD_BOOLEAN")

            c2.operator("maya_ux.smooth_mesh", text="Smooth", icon="MOD_SUBSURF")
            c2.operator("maya_ux.wedge_face", text="Wedge Face", icon="MOD_SCREW")
            c2.operator("maya_ux.crease_tool", text="Crease Tool", icon="EDGESEL")
            c2.operator("maya_ux.append_polygon", text="Append Poly", icon="MOD_BUILD")
            c2.operator("maya_ux.quadrangulate_faces", text="Quadrangulate", icon="MESH_PLANE")
            c2.operator("maya_ux.cleanup_mesh", text="Cleanup...", icon="BRUSH_DATA")
            c2.menu("VIEW3D_MT_maya_uv_mapping", text="Mapping (UV)", icon="UV")
            c2.menu("VIEW3D_MT_maya_poly_display", text="Polygon Display", icon="HIDE_OFF")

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
            pie.menu("VIEW3D_MT_maya_booleans", text="Booleans", icon="MOD_BOOLEAN")
            pie.operator("maya_ux.maya_extrude", text="Extrude (Maya)", icon="FACESEL")

            col = pie.column()
            col.ui_units_x = 15.0
            rtop = col.row(align=True)
            rtop.operator("maya_ux.combine", text="Combine", icon="SELECT_EXTEND")
            rtop.operator("maya_ux.separate", text="Separate", icon="UNLINKED")
            col.separator()
            sp = col.box().split(factor=0.5, align=True)
            c1 = sp.column(align=True)
            c2 = sp.column(align=True)
            c1.operator("maya_ux.add_divisions", text="Add Divisions", icon="MESH_GRID")
            c1.operator("maya_ux.fill_holes", text="Fill Holes", icon="MESH_CIRCLE")
            c1.operator("maya_ux.triangulate_faces", text="Triangulate", icon="MOD_TRIANGULATE")
            c1.operator("maya_ux.reduce_mesh", text="Reduce", icon="MOD_DECIM")
            c1.operator("maya_ux.start_quad_draw", text="Quad Draw", icon="MOD_BUILD")
            c1.menu("VIEW3D_MT_maya_soften_harden", text="Soften/Harden", icon="SHADING_RENDERED")
            c1.menu("VIEW3D_MT_maya_lock_normals", text="Lock/Unlock Normals", icon="NORMALS_VERTEX_FACE")
            c1.menu("VIEW3D_MT_maya_curve_mesh", text="Curve on Mesh", icon="CURVE_BEZCURVE")
            c1.menu("VIEW3D_MT_maya_object_history", text="Freeze / History", icon="FREEZE")

            c2.operator("maya_ux.smooth_preview", text="Subdiv Proxy", icon="MOD_SUBSURF").level = 2
            c2.operator("maya_ux.target_weld", text="Target Weld", icon="AUTOMERGE_ON")
            c2.operator("maya_ux.quadrangulate_faces", text="Quadrangulate", icon="MESH_PLANE")
            c2.operator("maya_ux.cleanup_mesh", text="Cleanup...", icon="BRUSH_DATA")
            c2.operator("maya_ux.append_polygon", text="Append Poly", icon="FACESEL")
            c2.menu("VIEW3D_MT_maya_uv_mapping", text="Mapping (UV)", icon="UV")
            c2.menu("VIEW3D_MT_maya_poly_display", text="Polygon Display", icon="HIDE_OFF")
            c2.menu("VIEW3D_MT_maya_primitives", text="Create Primitives", icon="MESH_CUBE")

            pie.operator("maya_ux.insert_edge_loop", text="Insert Edge Loop", icon="MOD_MULTIRES")
            pie.operator("maya_ux.multi_cut", text="Multi-Cut (Knife)", icon="SCULPTMODE_HLT")
            pie.operator("maya_ux.smooth_mesh", text="Smooth", icon="MOD_SUBSURF")
            pie.operator("maya_ux.maya_mirror", text="Mirror", icon="MOD_MIRROR")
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


class IMAGE_MT_maya_uv_tools_pie(bpy.types.Menu):
    """Maya Shift+RMB Context-Sensitive UV & UV Shell Tools Marking Menu."""

    bl_idname = "IMAGE_MT_maya_uv_tools_pie"
    bl_label = "Maya UV Tools Marking Menu"

    def draw(self, context):
        pie = self.layout.menu_pie()
        is_shell = bool(getattr(context.scene.tool_settings, "use_uv_select_island", False))

        if is_shell:
            # UV Shell Marking Menu (Island mode)
            pie.operator("maya_ux.uv_optimize", text="Optimize", icon="MOD_SMOOTH")
            pie.operator("maya_ux.uv_layout", text="Layout", icon="UV_DATA")

            col = pie.column()
            col.ui_units_x = 15.0
            rtop = col.row(align=True)
            rtop.operator("maya_ux.uv_toggle_texture_borders", text="Texture Borders", icon="EDGESEL")
            rtop.operator("maya_ux.uv_set_editor", text="UV Set Editor...", icon="GROUP_UVS")
            col.separator()
            sp = col.box().split(factor=0.5, align=True)
            c1 = sp.column(align=True)
            c2 = sp.column(align=True)
            c1.operator("uv.average_islands_scale", text="Average Scale", icon="FULLSCREEN_ENTER")
            c1.operator("maya_ux.uv_flip", text="Flip V", icon="MOD_MIRROR").axis = "V"
            c1.operator("maya_ux.uv_cut", text="Cut UVs", icon="MOD_EDGESPLIT")
            c1.operator("maya_ux.uv_sew", text="Sew UVs", icon="AUTOMERGE_ON")
            c2.operator("maya_ux.uv_create_shell", text="Create UV Shell", icon="UV_ISLANDSEL")
            c2.operator("maya_ux.uv_merge", text="Merge UVs", icon="SNAP_VERTEX")
            c2.operator("maya_ux.uv_grab_brush", text="UV Relax Brush", icon="BRUSH_DATA").brush = "RELAX"
            c2.operator("maya_ux.uv_grab_brush", text="UV Pinch Brush", icon="BRUSH_DATA").brush = "PINCH"

            pie.operator("maya_ux.uv_unfold", text="Unfold", icon="MOD_UVPROJECT")
            pie.operator("maya_ux.uv_auto_seams", text="Auto Seams", icon="MOD_EDGESPLIT")
            pie.operator("maya_ux.uv_flip", text="Flip U", icon="MOD_MIRROR").axis = "U"
            pie.menu("VIEW3D_MT_maya_uv_mapping", text="Mapping (UV)", icon="UV")
            pie.operator("maya_ux.uv_grab_brush", text="UV Grab Brush", icon="BRUSH_DATA").brush = "GRAB"
            return

        # UV Marking Menu (Vertex / Edge / Face mode)
        pie.operator("maya_ux.uv_cut", text="Cut UVs", icon="MOD_EDGESPLIT")
        pie.operator("maya_ux.uv_sew", text="Sew UVs", icon="AUTOMERGE_ON")

        col = pie.column()
        col.ui_units_x = 15.0
        rtop = col.row(align=True)
        rtop.operator("maya_ux.uv_toggle_texture_borders", text="Texture Borders", icon="EDGESEL")
        rtop.operator("maya_ux.uv_set_editor", text="UV Set Editor...", icon="GROUP_UVS")
        col.separator()
        sp = col.box().split(factor=0.5, align=True)
        c1 = sp.column(align=True)
        c2 = sp.column(align=True)
        c1.operator("maya_ux.uv_unfold", text="Unfold", icon="MOD_UVPROJECT")
        c1.operator("maya_ux.uv_optimize", text="Optimize", icon="MOD_SMOOTH")
        c1.operator("maya_ux.uv_layout", text="Layout", icon="UV_DATA")
        c1.operator("maya_ux.uv_flip", text="Flip U", icon="MOD_MIRROR").axis = "U"
        c2.operator("maya_ux.uv_delete_reset", text="Delete / Reset UVs", icon="X")
        c2.operator("maya_ux.uv_flip", text="Flip V", icon="MOD_MIRROR").axis = "V"
        c2.operator("maya_ux.uv_grab_brush", text="UV Relax Brush", icon="BRUSH_DATA").brush = "RELAX"
        c2.operator("maya_ux.uv_grab_brush", text="UV Pinch Brush", icon="BRUSH_DATA").brush = "PINCH"

        pie.operator("maya_ux.uv_create_shell", text="Create UV Shell", icon="UV_ISLANDSEL")
        pie.operator("maya_ux.uv_auto_seams", text="Auto Seams", icon="SCULPTMODE_HLT")
        pie.operator("maya_ux.uv_merge", text="Merge UVs", icon="SNAP_VERTEX")
        pie.menu("VIEW3D_MT_maya_uv_mapping", text="Mapping (UV)", icon="UV")
        pie.operator("maya_ux.uv_grab_brush", text="UV Grab Brush", icon="BRUSH_DATA").brush = "GRAB"


CLASSES = (
    VIEW3D_MT_maya_soften_harden,
    VIEW3D_MT_maya_lock_normals,
    VIEW3D_MT_maya_primitives,
    VIEW3D_MT_maya_object_history,
    VIEW3D_MT_maya_booleans,
    VIEW3D_MT_maya_uv_mapping,
    VIEW3D_MT_maya_curve_mesh,
    VIEW3D_MT_maya_poly_display,
    VIEW3D_MT_maya_invisible_faces,
    VIEW3D_MT_maya_component_pie,
    VIEW3D_MT_maya_modeling_pie,
    VIEW3D_MT_maya_view_pie,
    VIEW3D_MT_maya_pivot_pie,
    GRAPH_MT_maya_tangents_pie,
    IMAGE_MT_maya_uv_pie,
    IMAGE_MT_maya_uv_tools_pie,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
