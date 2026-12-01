from __future__ import annotations

import bpy
from bpy.props import BoolProperty, EnumProperty, PointerProperty, StringProperty

from .ops_materials import (
    MAYA_MATERIAL_CATALOG,
    assign_material_to_selection,
    build_maya_material,
)

HYPERSHADE_OVERVIEW_TREE_NAME = "__MayaHypershade_SceneGraph__"

_SYNCING = False
_LAST_SIGNATURES: dict[str, tuple] = {}
_LAST_MAT_LIST: tuple[str, ...] = ()
_PENDING_SEL_MAT: str | None = None

_SKIP_NODE_PROPS = frozenset({
    "rna_type",
    "name",
    "label",
    "location",
    "location_absolute",
    "width",
    "height",
    "parent",
    "select",
    "mute",
    "hide",
    "show_options",
    "show_preview",
    "show_texture",
    "use_custom_color",
    "color",
    "color_tag",
    "warning_propagation",
})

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


def _get_user_materials() -> list[bpy.types.Material]:
    return [m for m in bpy.data.materials if _is_user_material(m)]


def _get_selected_scene_objects(context) -> list[bpy.types.Object]:
    view_layer = getattr(context, "view_layer", None)
    if view_layer is None:
        return []
    return [obj for obj in view_layer.objects if obj.select_get()]


def _get_materials_on_objects(objs) -> list[bpy.types.Material]:
    mats: list[bpy.types.Material] = []
    seen: set[int] = set()
    for obj in objs:
        slots = getattr(obj, "material_slots", None)
        if slots is not None and len(slots) > 0:
            for slot in slots:
                mat = getattr(slot, "material", None)
                if _is_user_material(mat) and mat.as_pointer() not in seen:
                    seen.add(mat.as_pointer())
                    mats.append(mat)
        else:
            data = getattr(obj, "data", None)
            data_mats = getattr(data, "materials", None)
            if data_mats is not None:
                for mat in data_mats:
                    if _is_user_material(mat) and mat.as_pointer() not in seen:
                        seen.add(mat.as_pointer())
                        mats.append(mat)
    return mats


def _get_node_material_name(node) -> str:
    cur = node
    visited: set[int] = set()
    while cur is not None:
        ptr = cur.as_pointer()
        if ptr in visited:
            break
        visited.add(ptr)
        try:
            mname = cur.get("maya_hs_material", "")
        except Exception:
            mname = ""
        if isinstance(mname, str) and mname:
            return mname
        cur = getattr(cur, "parent", None)
    return ""


def _resolve_context_node_material(context) -> bpy.types.Material | None:
    active_node = getattr(context, "active_node", None)
    if active_node is not None:
        mname = _get_node_material_name(active_node)
        if mname:
            mat = bpy.data.materials.get(mname)
            if _is_user_material(mat):
                return mat

    for n in getattr(context, "selected_nodes", ()) or ():
        mname = _get_node_material_name(n)
        if mname:
            mat = bpy.data.materials.get(mname)
            if _is_user_material(mat):
                return mat

    space = getattr(context, "space_data", None)
    if space is not None and getattr(space, "type", "") == "NODE_EDITOR":
        nt = getattr(space, "node_tree", None)
        if nt is not None and nt.name == HYPERSHADE_OVERVIEW_TREE_NAME:
            return None
        space_id = getattr(space, "id", None)
        if isinstance(space_id, bpy.types.Material) and _is_user_material(space_id):
            return space_id
        if nt is not None:
            for mat in _get_user_materials():
                if getattr(mat, "node_tree", None) == nt:
                    return mat
    return None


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


def _norm_val(val):
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, float):
        return round(val, 6)
    if isinstance(val, bpy.types.ID):
        return (type(val).__name__, val.name)
    try:
        return tuple(_norm_val(x) for x in val)
    except TypeError:
        return repr(val)


def _node_prop_names(node) -> list[str]:
    names: list[str] = []
    for prop in node.bl_rna.properties:
        pid = prop.identifier
        if prop.is_readonly or pid.startswith("bl_") or pid in _SKIP_NODE_PROPS:
            continue
        names.append(pid)
    return names


def _copy_node_semantics(src, dst) -> None:
    """Copy semantic RNA properties, curves/ramps, and unlinked socket values from src to dst."""
    # 1. Copy RNA properties BEFORE socket values (so Mix.data_type / blend_type configure sockets first)
    for pid in _node_prop_names(src):
        try:
            val = getattr(src, pid)
            cur = getattr(dst, pid)
            if _norm_val(cur) != _norm_val(val):
                setattr(dst, pid, val)
        except Exception:
            pass

    for attr in ("label", "mute", "hide", "width"):
        try:
            s_val = getattr(src, attr)
            d_val = getattr(dst, attr)
            if _norm_val(d_val) != _norm_val(s_val):
                setattr(dst, attr, s_val)
        except Exception:
            pass

    # 2. ColorRamp special handling
    src_ramp = getattr(src, "color_ramp", None)
    dst_ramp = getattr(dst, "color_ramp", None)
    if src_ramp is not None and dst_ramp is not None:
        try:
            for attr in ("color_mode", "interpolation", "hue_interpolation"):
                if getattr(dst_ramp, attr) != getattr(src_ramp, attr):
                    setattr(dst_ramp, attr, getattr(src_ramp, attr))
            src_elems = list(src_ramp.elements)
            dst_elems = dst_ramp.elements
            while len(dst_elems) > len(src_elems) and len(dst_elems) > 1:
                dst_elems.remove(dst_elems[-1])
            while len(dst_elems) < len(src_elems):
                idx = len(dst_elems)
                dst_elems.new(src_elems[idx].position)
            for se, de in zip(src_elems, dst_ramp.elements):
                if abs(de.position - se.position) > 1e-6:
                    de.position = se.position
                if _norm_val(de.color) != _norm_val(se.color):
                    de.color = tuple(se.color)
        except Exception:
            pass

    # 3. CurveMapping special handling (RGB Curves, Vector Curves, Float Curve)
    src_map = getattr(src, "mapping", None)
    dst_map = getattr(dst, "mapping", None)
    if src_map is not None and dst_map is not None and hasattr(src_map, "curves"):
        try:
            for attr in ("use_clip", "clip_min_x", "clip_min_y", "clip_max_x", "clip_max_y"):
                if hasattr(src_map, attr) and _norm_val(getattr(dst_map, attr)) != _norm_val(getattr(src_map, attr)):
                    setattr(dst_map, attr, getattr(src_map, attr))
            for sc, dc in zip(src_map.curves, dst_map.curves):
                sp = list(sc.points)
                dp = dc.points
                while len(dp) > len(sp) and len(dp) > 2:
                    dp.remove(dp[-1])
                while len(dp) < len(sp):
                    idx = len(dp)
                    dp.new(sp[idx].location[0], sp[idx].location[1])
                for p_s, p_d in zip(sp, dc.points):
                    p_d.location = tuple(p_s.location)
                    p_d.handle_type = p_s.handle_type
            dst_map.update()
        except Exception:
            pass

    # 4. Copy unlinked input socket default_values by index
    for s_inp, d_inp in zip(src.inputs, dst.inputs):
        if s_inp.is_linked:
            continue
        if not hasattr(s_inp, "default_value") or not hasattr(d_inp, "default_value"):
            continue
        try:
            sv = s_inp.default_value
            dv = d_inp.default_value
            if _norm_val(dv) != _norm_val(sv):
                if hasattr(sv, "__len__") and not isinstance(sv, str):
                    d_inp.default_value = tuple(sv)
                else:
                    d_inp.default_value = sv
        except Exception:
            pass


def _build_node_key_map(nodes, *, is_overview: bool) -> dict[int, str]:
    key_map: dict[int, str] = {}
    if not is_overview:
        for n in nodes:
            key_map[n.as_pointer()] = n.name
        return key_map

    src_counts: dict[str, int] = {}
    for n in nodes:
        sk = n.get("maya_hs_src_node", "")
        if isinstance(sk, str) and sk:
            src_counts[sk] = src_counts.get(sk, 0) + 1

    for n in nodes:
        sk = n.get("maya_hs_src_node", "")
        if isinstance(sk, str) and sk and src_counts.get(sk, 0) == 1:
            key_map[n.as_pointer()] = sk
        else:
            key_map[n.as_pointer()] = n.name
    return key_map


def _node_tree_signature(nodes, links, *, is_overview: bool) -> tuple:
    key_map = _build_node_key_map(nodes, is_overview=is_overview)
    node_items: list[tuple[str, str]] = []
    val_items: list[tuple] = []

    for n in nodes:
        k = key_map[n.as_pointer()]
        node_items.append((k, n.bl_idname))

        props_sig = []
        for pid in _node_prop_names(n):
            try:
                props_sig.append((pid, _norm_val(getattr(n, pid))))
            except Exception:
                pass
        props_sig.append(("__label", n.label))
        props_sig.append(("__mute", bool(n.mute)))
        props_sig.append(("__hide", bool(n.hide)))

        ramp = getattr(n, "color_ramp", None)
        if ramp is not None:
            try:
                ramp_sig = (
                    ramp.color_mode,
                    ramp.interpolation,
                    ramp.hue_interpolation,
                    tuple((round(e.position, 6), _norm_val(e.color)) for e in ramp.elements),
                )
                props_sig.append(("__ramp", ramp_sig))
            except Exception:
                pass

        mapping = getattr(n, "mapping", None)
        if mapping is not None and hasattr(mapping, "curves"):
            try:
                curves_sig = tuple(
                    tuple((_norm_val(p.location), p.handle_type) for p in c.points)
                    for c in mapping.curves
                )
                props_sig.append(("__mapping", curves_sig))
            except Exception:
                pass

        sock_sig = []
        for idx, inp in enumerate(n.inputs):
            if not inp.is_linked and hasattr(inp, "default_value"):
                try:
                    sock_sig.append((idx, _norm_val(inp.default_value)))
                except Exception:
                    pass

        val_items.append((k, tuple(props_sig), tuple(sock_sig)))

    node_ptrs = set(key_map.keys())
    out_idx_cache: dict[int, dict[int, int]] = {}
    in_idx_cache: dict[int, dict[int, int]] = {}
    for n in nodes:
        np = n.as_pointer()
        out_idx_cache[np] = {s.as_pointer(): i for i, s in enumerate(n.outputs)}
        in_idx_cache[np] = {s.as_pointer(): i for i, s in enumerate(n.inputs)}

    link_items: list[tuple[str, int, str, int]] = []
    for link in links:
        fp = link.from_node.as_pointer()
        tp = link.to_node.as_pointer()
        if fp not in node_ptrs or tp not in node_ptrs:
            continue
        fi = out_idx_cache[fp].get(link.from_socket.as_pointer(), -1)
        ti = in_idx_cache[tp].get(link.to_socket.as_pointer(), -1)
        if fi >= 0 and ti >= 0:
            link_items.append((key_map[fp], fi, key_map[tp], ti))

    link_items.sort()
    struct_sig = (tuple(node_items), tuple(link_items))
    value_sig = tuple(val_items)
    return (struct_sig, value_sig)


def _node_abs_location(node) -> tuple[float, float]:
    x = float(node.location.x)
    y = float(node.location.y)
    cur = getattr(node, "parent", None)
    visited: set[int] = set()
    while cur is not None:
        ptr = cur.as_pointer()
        if ptr in visited:
            break
        visited.add(ptr)
        x += float(cur.location.x)
        y += float(cur.location.y)
        cur = getattr(cur, "parent", None)
    return x, y


def _get_or_create_overview_tree() -> bpy.types.NodeTree:
    ov = bpy.data.node_groups.get(HYPERSHADE_OVERVIEW_TREE_NAME)
    if ov is not None and getattr(ov, "bl_idname", "") == "ShaderNodeTree":
        return ov
    if ov is not None:
        try:
            bpy.data.node_groups.remove(ov)
        except Exception:
            pass
    ov = bpy.data.node_groups.new(HYPERSHADE_OVERVIEW_TREE_NAME, "ShaderNodeTree")
    ov.use_fake_user = True
    return ov


def _collect_overview_mat_nodes(ov, mat_name: str) -> list[bpy.types.Node]:
    return [
        n
        for n in ov.nodes
        if n.get("maya_hs_material") == mat_name and not n.get("maya_hs_is_root_frame", False)
    ]


def _update_overview_frame_highlights(selected_name: str) -> None:
    ov = bpy.data.node_groups.get(HYPERSHADE_OVERVIEW_TREE_NAME)
    if ov is None:
        return
    for n in ov.nodes:
        if n.get("maya_hs_is_root_frame", False):
            mname = n.get("maya_hs_material", "")
            n.use_custom_color = True
            n.color = (0.16, 0.30, 0.44) if (selected_name and mname == selected_name) else (0.14, 0.14, 0.16)


def _select_material_nodes_in_overview(ov, selected_name: str) -> None:
    active_candidate = None
    fallback_candidate = None
    for n in ov.nodes:
        is_sel_mat = (not n.get("maya_hs_is_root_frame", False)) and n.get("maya_hs_material") == selected_name
        n.select = is_sel_mat
        if is_sel_mat:
            if fallback_candidate is None:
                fallback_candidate = n
            if n.type in ("BSDF_PRINCIPLED", "EMISSION", "BSDF_HAIR_PRINCIPLED", "MIX_SHADER", "VOLUME_PRINCIPLED"):
                active_candidate = n
            elif active_candidate is None and n.type == "OUTPUT_MATERIAL":
                active_candidate = n
    if active_candidate is not None:
        ov.nodes.active = active_candidate
    elif fallback_candidate is not None:
        ov.nodes.active = fallback_candidate


def _rebuild_overview_tree(materials: list[bpy.types.Material], selected_name: str = "") -> bpy.types.NodeTree:
    global _SYNCING, _LAST_MAT_LIST
    ov = _get_or_create_overview_tree()
    prev_sync = _SYNCING
    _SYNCING = True
    try:
        ov.nodes.clear()
        ov.links.clear()
        _LAST_SIGNATURES.clear()

        valid_mats = [m for m in materials if _is_user_material(m)]
        if not valid_mats:
            _LAST_MAT_LIST = ()
            return ov

        # 1. Measure bounding boxes per material
        bounds: list[tuple[float, float, float, float, float, float]] = []
        for mat in valid_mats:
            if not getattr(mat, "use_nodes", True):
                mat.use_nodes = True
            nt = mat.node_tree
            content_nodes = [n for n in nt.nodes if n.bl_idname != "NodeFrame"] if nt else []
            if not content_nodes:
                bounds.append((-200.0, 200.0, -160.0, 160.0, 540.0, 480.0))
                continue
            min_x = float("inf")
            max_x = float("-inf")
            min_y = float("inf")
            max_y = float("-inf")
            for n in content_nodes:
                ax, ay = _node_abs_location(n)
                w = max(float(getattr(n, "width", 140.0)), 140.0)
                h = 620.0 if n.type == "BSDF_PRINCIPLED" else 260.0
                min_x = min(min_x, ax)
                max_x = max(max_x, ax + w)
                max_y = max(max_y, ay)
                min_y = min(min_y, ay - h)
            cell_w = max(360.0, max_x - min_x) + 140.0
            cell_h = max(320.0, max_y - min_y) + 160.0
            bounds.append((min_x, max_x, min_y, max_y, cell_w, cell_h))

        # 2. Grid layout left-to-right, top-to-bottom without overlap
        count = len(valid_mats)
        cols = 1 if count <= 1 else (2 if count <= 6 else 3)
        h_gap = 180.0
        v_gap = 200.0

        col_widths = [0.0] * cols
        rows = (count + cols - 1) // cols
        row_heights = [0.0] * rows
        for idx, (_mnx, _mxx, _mny, _mxy, cw, ch) in enumerate(bounds):
            c = idx % cols
            r = idx // cols
            col_widths[c] = max(col_widths[c], cw)
            row_heights[r] = max(row_heights[r], ch)

        col_x: list[float] = []
        cx = 0.0
        for c in range(cols):
            col_x.append(cx)
            cx += col_widths[c] + h_gap

        row_y: list[float] = []
        ry = 0.0
        for r in range(rows):
            row_y.append(ry)
            ry -= row_heights[r] + v_gap

        # 3. Clone every material's nodes & links into its labeled NodeFrame
        for idx, mat in enumerate(valid_mats):
            c = idx % cols
            r = idx // cols
            cell_x = col_x[c]
            cell_y = row_y[r]
            min_x, _max_x, _min_y, max_y, _cw, _ch = bounds[idx]

            frame = ov.nodes.new("NodeFrame")
            frame.location = (0.0, 0.0)
            frame.label = mat.name
            frame.label_size = 24
            frame.shrink = True
            frame.use_custom_color = True
            frame.color = (0.16, 0.30, 0.44) if (selected_name and mat.name == selected_name) else (0.14, 0.14, 0.16)
            frame["maya_hs_material"] = mat.name
            frame["maya_hs_is_root_frame"] = True

            nt = mat.node_tree
            if nt is None:
                continue

            src_to_dst: dict[int, bpy.types.Node] = {}
            subframes: list[tuple[bpy.types.Node, bpy.types.Node]] = []
            for src in nt.nodes:
                dst = ov.nodes.new(src.bl_idname)
                dst.parent = frame
                if src.bl_idname == "NodeFrame":
                    dst.location = (0.0, 0.0)
                    subframes.append((src, dst))
                else:
                    ax, ay = _node_abs_location(src)
                    dst.location = (cell_x + (ax - min_x), cell_y - (max_y - ay))
                dst["maya_hs_material"] = mat.name
                dst["maya_hs_src_node"] = src.name
                _copy_node_semantics(src, dst)
                src_to_dst[src.as_pointer()] = dst

            for src, dst in subframes:
                if src.parent is not None and src.parent.as_pointer() in src_to_dst:
                    dst.parent = src_to_dst[src.parent.as_pointer()]
            for src in nt.nodes:
                if src.bl_idname != "NodeFrame" and src.parent is not None and src.parent.as_pointer() in src_to_dst:
                    dst = src_to_dst[src.as_pointer()]
                    loc = tuple(dst.location)
                    dst.parent = src_to_dst[src.parent.as_pointer()]
                    dst.location = loc

            for link in nt.links:
                fn = src_to_dst.get(link.from_node.as_pointer())
                tn = src_to_dst.get(link.to_node.as_pointer())
                if fn is None or tn is None:
                    continue
                try:
                    fi = list(link.from_node.outputs).index(link.from_socket)
                    ti = list(link.to_node.inputs).index(link.to_socket)
                    ov.links.new(fn.outputs[fi], tn.inputs[ti])
                except Exception:
                    pass

            _LAST_SIGNATURES[mat.name] = _node_tree_signature(nt.nodes, nt.links, is_overview=False)

        if selected_name:
            _select_material_nodes_in_overview(ov, selected_name)
        _LAST_MAT_LIST = tuple(m.name for m in valid_mats)
    finally:
        _SYNCING = prev_sync
    return ov


def _push_overview_material_to_real(ov, mat: bpy.types.Material) -> None:
    global _SYNCING
    if not getattr(mat, "use_nodes", True):
        mat.use_nodes = True
    nt = mat.node_tree
    if nt is None:
        return

    ov_nodes = _collect_overview_mat_nodes(ov, mat.name)
    ov_sig = _node_tree_signature(ov_nodes, ov.links, is_overview=True)
    real_sig = _node_tree_signature(nt.nodes, nt.links, is_overview=False)

    prev_sync = _SYNCING
    _SYNCING = True
    try:
        if ov_sig[0] == real_sig[0]:
            real_map = {n.name: n for n in nt.nodes}
            for ov_n in ov_nodes:
                rn = real_map.get(ov_n.get("maya_hs_src_node", ""))
                if rn is not None and rn.bl_idname == ov_n.bl_idname:
                    _copy_node_semantics(ov_n, rn)
        else:
            # Structural edit in overview -> rebuild real material node_tree cleanly
            non_frames = [n for n in ov_nodes if n.bl_idname != "NodeFrame"]
            if non_frames:
                xs = [_node_abs_location(n)[0] for n in non_frames]
                ys = [_node_abs_location(n)[1] for n in non_frames]
                cx = 0.5 * (min(xs) + max(xs))
                cy = 0.5 * (min(ys) + max(ys))
            else:
                cx, cy = 0.0, 0.0

            nt.nodes.clear()
            nt.links.clear()
            ov_to_real: dict[int, bpy.types.Node] = {}
            for ov_n in ov_nodes:
                rn = nt.nodes.new(ov_n.bl_idname)
                if ov_n.bl_idname == "NodeFrame":
                    rn.location = (0.0, 0.0)
                else:
                    ax, ay = _node_abs_location(ov_n)
                    rn.location = (ax - cx, ay - cy)
                _copy_node_semantics(ov_n, rn)
                ov_n["maya_hs_src_node"] = rn.name
                ov_to_real[ov_n.as_pointer()] = rn

            for ov_n in ov_nodes:
                p = getattr(ov_n, "parent", None)
                if p is not None and not p.get("maya_hs_is_root_frame", False):
                    rp = ov_to_real.get(p.as_pointer())
                    rn = ov_to_real.get(ov_n.as_pointer())
                    if rp is not None and rn is not None:
                        loc = tuple(rn.location)
                        rn.parent = rp
                        rn.location = loc

            ov_ptrs = set(ov_to_real.keys())
            for link in ov.links:
                if link.from_node.as_pointer() not in ov_ptrs or link.to_node.as_pointer() not in ov_ptrs:
                    continue
                fn = ov_to_real[link.from_node.as_pointer()]
                tn = ov_to_real[link.to_node.as_pointer()]
                try:
                    fi = list(link.from_node.outputs).index(link.from_socket)
                    ti = list(link.to_node.inputs).index(link.to_socket)
                    nt.links.new(fn.outputs[fi], tn.inputs[ti])
                except Exception:
                    pass

        try:
            mat.update_tag()
        except Exception:
            pass
        _LAST_SIGNATURES[mat.name] = _node_tree_signature(nt.nodes, nt.links, is_overview=False)
    finally:
        _SYNCING = prev_sync


def _push_real_material_to_overview(ov, mat: bpy.types.Material, scene) -> None:
    global _SYNCING
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return
    ov_nodes = _collect_overview_mat_nodes(ov, mat.name)
    ov_sig = _node_tree_signature(ov_nodes, ov.links, is_overview=True)
    real_sig = _node_tree_signature(nt.nodes, nt.links, is_overview=False)

    if ov_sig[0] == real_sig[0]:
        prev_sync = _SYNCING
        _SYNCING = True
        try:
            ov_map = {n.get("maya_hs_src_node", ""): n for n in ov_nodes}
            for rn in nt.nodes:
                ov_n = ov_map.get(rn.name)
                if ov_n is not None and ov_n.bl_idname == rn.bl_idname:
                    _copy_node_semantics(rn, ov_n)
            _LAST_SIGNATURES[mat.name] = real_sig
        finally:
            _SYNCING = prev_sync
    else:
        hs = getattr(scene, "maya_hypershade", None)
        sel_name = hs.selected_material if hs is not None else mat.name
        mats = _get_displayed_materials_from_scene(scene)
        _rebuild_overview_tree(mats, selected_name=sel_name)


def _get_displayed_materials_from_scene(scene) -> list[bpy.types.Material]:
    hs = getattr(scene, "maya_hypershade", None)
    if hs is not None and hs.graph_mode == "ISOLATE_OBJECT" and hs.isolated_materials:
        resolved: list[bpy.types.Material] = []
        for name in hs.isolated_materials.split("\x1f"):
            mat = bpy.data.materials.get(name)
            if _is_user_material(mat):
                resolved.append(mat)
        if resolved:
            return resolved
    return _get_user_materials()


def _assign_orphan_overview_nodes(ov, scene) -> None:
    root_frames: list[bpy.types.Node] = [n for n in ov.nodes if n.get("maya_hs_is_root_frame", False)]
    if not root_frames:
        return

    orphans = [
        n
        for n in ov.nodes
        if not n.get("maya_hs_is_root_frame", False) and not n.get("maya_hs_material", "")
    ]
    if not orphans:
        return

    # Precompute frame centers from existing children
    frame_centers: dict[str, tuple[float, float]] = {}
    frame_map: dict[str, bpy.types.Node] = {}
    for rf in root_frames:
        mname = rf.get("maya_hs_material", "")
        if not mname:
            continue
        frame_map[mname] = rf
        children = [n for n in _collect_overview_mat_nodes(ov, mname) if n.bl_idname != "NodeFrame"]
        if children:
            xs = [_node_abs_location(c)[0] for c in children]
            ys = [_node_abs_location(c)[1] for c in children]
            frame_centers[mname] = (sum(xs) / len(xs), sum(ys) / len(ys))
        else:
            frame_centers[mname] = (float(rf.location.x), float(rf.location.y))

    hs = getattr(scene, "maya_hypershade", None)
    fallback = hs.selected_material if (hs is not None and hs.selected_material in frame_map) else ""
    if not fallback and frame_map:
        fallback = next(iter(frame_map.keys()))

    for node in orphans:
        mname = _get_node_material_name(node)
        if not mname or mname not in frame_map:
            nx, ny = _node_abs_location(node)
            best_name = fallback
            best_dist = float("inf")
            for cand_name, (cx, cy) in frame_centers.items():
                d = (nx - cx) ** 2 + (ny - cy) ** 2
                if d < best_dist:
                    best_dist = d
                    best_name = cand_name
            mname = best_name
        if not mname or mname not in frame_map:
            continue
        loc = tuple(_node_abs_location(node))
        node["maya_hs_material"] = mname
        if node.parent is None:
            node.parent = frame_map[mname]
            node.location = loc


def _sync_hypershade_live_changes(scene) -> None:
    """Two-way sync between __MayaHypershade_SceneGraph__ and real Material.node_tree(s)."""
    global _SYNCING
    if _SYNCING or scene is None:
        return
    ov = bpy.data.node_groups.get(HYPERSHADE_OVERVIEW_TREE_NAME)
    if ov is None:
        return

    hs = getattr(scene, "maya_hypershade", None)
    if hs is None:
        return

    displayed = _get_displayed_materials_from_scene(scene)
    displayed_names = tuple(m.name for m in displayed)
    if displayed_names != _LAST_MAT_LIST:
        sel_name = hs.selected_material or (displayed[0].name if displayed else "")
        _rebuild_overview_tree(displayed, selected_name=sel_name)
        return

    _assign_orphan_overview_nodes(ov, scene)

    prefer_overview = False
    wm = getattr(bpy.context, "window_manager", None)
    if wm is not None:
        area = getattr(bpy.context, "area", None)
        if area is not None and area.type == "NODE_EDITOR":
            sp = area.spaces.active
            if sp is not None and getattr(sp, "node_tree", None) == ov:
                prefer_overview = True

    for mat in displayed:
        if not getattr(mat, "use_nodes", True):
            mat.use_nodes = True
        nt = mat.node_tree
        if nt is None:
            continue
        ov_nodes = _collect_overview_mat_nodes(ov, mat.name)
        ov_sig = _node_tree_signature(ov_nodes, ov.links, is_overview=True)
        real_sig = _node_tree_signature(nt.nodes, nt.links, is_overview=False)
        last_sig = _LAST_SIGNATURES.get(mat.name)

        if ov_sig == real_sig:
            _LAST_SIGNATURES[mat.name] = real_sig
            continue

        if last_sig is None:
            _LAST_SIGNATURES[mat.name] = real_sig
            continue

        if ov_sig != last_sig and real_sig == last_sig:
            _push_overview_material_to_real(ov, mat)
        elif real_sig != last_sig and ov_sig == last_sig:
            _push_real_material_to_overview(ov, mat, scene)
        elif prefer_overview:
            _push_overview_material_to_real(ov, mat)
        else:
            _push_real_material_to_overview(ov, mat, scene)


def _is_overview_tree_open() -> bool:
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return False
    for win in wm.windows:
        screen = getattr(win, "screen", None)
        if screen is None:
            continue
        for area in screen.areas:
            if area.type == "NODE_EDITOR" and area.ui_type == "ShaderNodeTree":
                sp = area.spaces.active
                nt = getattr(sp, "node_tree", None) if sp is not None else None
                if nt is not None and nt.name == HYPERSHADE_OVERVIEW_TREE_NAME:
                    return True
    return False


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene, _depsgraph):
    if _SYNCING or bpy.app.background:
        return
    if not _is_overview_tree_open():
        return
    try:
        _sync_hypershade_live_changes(scene)
    except Exception:
        pass


@bpy.app.handlers.persistent
def _on_load_post(_dummy):
    global _LAST_MAT_LIST, _PENDING_SEL_MAT
    _LAST_SIGNATURES.clear()
    _LAST_MAT_LIST = ()
    _PENDING_SEL_MAT = None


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


def _sync_hypershade_graph(mat=None, *, context=None, frame_view: bool = True) -> None:
    """Sync Hypershade Shader Graph work area according to hs.graph_mode (ALL, ISOLATE_OBJECT, SINGLE)."""
    scene = getattr(context, "scene", None) if context is not None else getattr(bpy.context, "scene", None)
    if scene is None:
        return
    hs = getattr(scene, "maya_hypershade", None)
    mode = hs.graph_mode if hs is not None else "ALL"
    sel_name = mat.name if mat is not None else (hs.selected_material if hs is not None else "")

    target_tree = None
    if mode == "SINGLE":
        active_mat = mat if _is_user_material(mat) else _resolve_browser_material(context or bpy.context, sel_name)
        if active_mat is not None:
            if not getattr(active_mat, "use_nodes", True):
                active_mat.use_nodes = True
            target_tree = active_mat.node_tree
            mat = active_mat
        else:
            mode = "ALL"
            if hs is not None:
                hs.graph_mode = "ALL"

    if mode == "ISOLATE_OBJECT":
        iso_mats = []
        if hs is not None and hs.isolated_materials:
            for name in hs.isolated_materials.split("\x1f"):
                m = bpy.data.materials.get(name)
                if _is_user_material(m):
                    iso_mats.append(m)
        if len(iso_mats) == 1:
            if not getattr(iso_mats[0], "use_nodes", True):
                iso_mats[0].use_nodes = True
            target_tree = iso_mats[0].node_tree
            mat = iso_mats[0]
        elif len(iso_mats) >= 2:
            if not sel_name or sel_name not in {m.name for m in iso_mats}:
                sel_name = iso_mats[0].name
            target_tree = _rebuild_overview_tree(iso_mats, selected_name=sel_name)
            if mat is None:
                mat = iso_mats[0]
        else:
            mode = "ALL"
            if hs is not None:
                hs.graph_mode = "ALL"
                hs.isolated_materials = ""

    if mode == "ALL" or target_tree is None:
        all_mats = _get_user_materials()
        if not sel_name and all_mats:
            sel_name = all_mats[0].name
        target_tree = _rebuild_overview_tree(all_mats, selected_name=sel_name)
        if mat is None and all_mats:
            mat = bpy.data.materials.get(sel_name) or all_mats[0]

    if bpy.app.background:
        return

    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return

    ctx_area = getattr(context, "area", None) if context is not None else None
    ctx_win = getattr(context, "window", None) if context is not None else None
    target_windows = list(wm.windows)[1:]
    if ctx_win is not None and ctx_win not in target_windows and ctx_area is not None and ctx_area.type == "NODE_EDITOR":
        target_windows.append(ctx_win)

    for win in target_windows:
        win_ptr = win.as_pointer()
        has_node_editor = False
        for area in win.screen.areas:
            if area.type == "NODE_EDITOR" and area.ui_type == "ShaderNodeTree":
                has_node_editor = True
                sp = area.spaces.active
                try:
                    sp.pin = True
                    if target_tree is not None:
                        sp.node_tree = target_tree
                except Exception:
                    pass
                for reg in area.regions:
                    if reg.type == "UI":
                        try:
                            reg.width = 250
                        except Exception:
                            pass
            elif area.type == "PROPERTIES":
                sp = area.spaces.active
                if mat is not None:
                    try:
                        sp.pin_id = mat
                    except Exception:
                        pass
            area.tag_redraw()
        if has_node_editor and frame_view:
            bpy.app.timers.register(
                lambda p=win_ptr: _frame_hypershade_graph(p),
                first_interval=0.15,
            )


def _apply_active_node_selection_sync(mat_name: str):
    global _PENDING_SEL_MAT
    _PENDING_SEL_MAT = None
    scene = getattr(bpy.context, "scene", None)
    if scene is None:
        return None
    hs = getattr(scene, "maya_hypershade", None)
    mat = bpy.data.materials.get(mat_name)
    if hs is None or not _is_user_material(mat):
        return None
    if hs.selected_material != mat.name:
        hs.selected_material = mat.name
    _update_overview_frame_highlights(mat.name)
    wm = getattr(bpy.context, "window_manager", None)
    if wm is not None:
        for win in wm.windows:
            for area in win.screen.areas:
                if area.type == "PROPERTIES":
                    sp = area.spaces.active
                    try:
                        sp.pin_id = mat
                    except Exception:
                        pass
                area.tag_redraw()
    return None


def _schedule_active_node_selection_sync(mat_name: str) -> None:
    global _PENDING_SEL_MAT
    if bpy.app.background or not mat_name or _PENDING_SEL_MAT == mat_name:
        return
    _PENDING_SEL_MAT = mat_name
    bpy.app.timers.register(
        lambda m=mat_name: _apply_active_node_selection_sync(m),
        first_interval=0.01,
    )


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
    graph_mode: EnumProperty(
        name="Graph Scope",
        items=[
            ("ALL", "All Shaders", "Show all scene materials in the Hypershade Shader Graph"),
            ("ISOLATE_OBJECT", "Object Shaders", "Isolate shader(s) applied to selected object(s)"),
            ("SINGLE", "Single Material", "Isolate a single material node graph"),
        ],
        default="ALL",
    )
    isolated_materials: StringProperty(
        name="Isolated Materials",
        description="Unit-separator-delimited list of isolated material names",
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
            _sync_hypershade_graph(_resolve_browser_material(context), context=context, frame_view=False)
            self.report({"INFO"}, "Floating Maya Hypershade requires GUI mode (skipped in background)")
            return {"FINISHED"}

        wm = context.window_manager
        if not self.force_new and len(wm.windows) > 1:
            for win in wm.windows[1:]:
                for area in win.screen.areas:
                    if area.type == "NODE_EDITOR" and area.ui_type == "ShaderNodeTree":
                        _sync_hypershade_graph(_resolve_browser_material(context), context=context, frame_view=True)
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

        _sync_hypershade_graph(_resolve_browser_material(context), context=context, frame_view=True)
        self.report({"INFO"}, "Opened floating Maya Hypershade window")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_show_all_materials(bpy.types.Operator):
    """Show all scene materials simultaneously in the Hypershade Shader Graph."""

    bl_idname = "maya_ux.hypershade_show_all_materials"
    bl_label = "Show All Scene Shaders"
    bl_options = {"REGISTER"}

    def execute(self, context):
        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.graph_mode = "ALL"
            hs.isolated_materials = ""
        mats = _get_user_materials()
        _sync_hypershade_graph(_resolve_browser_material(context), context=context, frame_view=True)
        self.report({"INFO"}, f"Showing all {len(mats)} scene shader(s)")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_isolate_object_shaders(bpy.types.Operator):
    """Isolate the shader(s) assigned to the selected scene object(s) in Hypershade."""

    bl_idname = "maya_ux.hypershade_isolate_object_shaders"
    bl_label = "Isolate Selected Object Shader(s)"
    bl_options = {"REGISTER"}

    def execute(self, context):
        sel_objs = _get_selected_scene_objects(context)
        if not sel_objs:
            self.report({"WARNING"}, "Select at least one object in the scene to isolate its shader(s)")
            return {"CANCELLED"}

        mats = _get_materials_on_objects(sel_objs)
        if not mats:
            self.report({"WARNING"}, f"Selected object '{sel_objs[0].name}' has no materials")
            return {"CANCELLED"}

        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.graph_mode = "ISOLATE_OBJECT"
            hs.isolated_materials = "\x1f".join(m.name for m in mats)
            hs.selected_material = mats[0].name

        if not bpy.app.background:
            wm = context.window_manager
            has_hs_editor = any(
                a.type == "NODE_EDITOR" and a.ui_type == "ShaderNodeTree"
                for w in wm.windows
                for a in w.screen.areas
            )
            if not has_hs_editor:
                try:
                    bpy.ops.maya_ux.open_hypershade()
                except Exception:
                    pass

        _sync_hypershade_graph(mats[0], context=context, frame_view=True)
        self.report({"INFO"}, f"Isolated {len(mats)} shader(s) from {len(sel_objs)} object(s)")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_isolate_material(bpy.types.Operator):
    """Isolate a single material node graph in the Hypershade Shader Editor."""

    bl_idname = "maya_ux.hypershade_isolate_material"
    bl_label = "Isolate Selected Shader"
    bl_options = {"REGISTER"}

    material_name: StringProperty(name="Material Name", default="")

    def execute(self, context):
        mat = None
        if self.material_name:
            cand = bpy.data.materials.get(self.material_name)
            if _is_user_material(cand):
                mat = cand
        if mat is None:
            mat = _resolve_context_node_material(context)
        if mat is None:
            mat = _resolve_browser_material(context)
        if mat is None:
            self.report({"WARNING"}, "No material available to Isolate")
            return {"CANCELLED"}

        hs = getattr(context.scene, "maya_hypershade", None)
        if hs is not None:
            hs.graph_mode = "SINGLE"
            hs.isolated_materials = mat.name
            hs.selected_material = mat.name

        _sync_hypershade_graph(mat, context=context, frame_view=True)
        self.report({"INFO"}, f"Isolated shader '{mat.name}'")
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

        if hs is not None:
            if hs.graph_mode == "ISOLATE_OBJECT":
                sel_objs = _get_selected_scene_objects(context)
                obj_mats = _get_materials_on_objects(sel_objs)
                if obj_mats and mat in obj_mats:
                    hs.isolated_materials = "\x1f".join(m.name for m in obj_mats)
                else:
                    hs.graph_mode = "ALL"
                    hs.isolated_materials = ""
            elif hs.graph_mode == "SINGLE":
                hs.graph_mode = "ALL"
                hs.isolated_materials = ""
            _sync_hypershade_graph(mat, context=context, frame_view=True)

        self.report({"INFO"}, f"Created Maya Hypershade material '{mat.name}'")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_select_material(bpy.types.Operator):
    """Select and highlight a material in Hypershade's Shader Editor work area."""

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
            if hs.graph_mode == "ALL":
                ov = bpy.data.node_groups.get(HYPERSHADE_OVERVIEW_TREE_NAME)
                if ov is None or tuple(m.name for m in _get_user_materials()) != _LAST_MAT_LIST:
                    _sync_hypershade_graph(mat, context=context, frame_view=False)
                else:
                    _update_overview_frame_highlights(mat.name)
                    _select_material_nodes_in_overview(ov, mat.name)
                    if not bpy.app.background:
                        wm = getattr(context, "window_manager", None) or bpy.context.window_manager
                        for win in wm.windows:
                            for area in win.screen.areas:
                                if area.type == "PROPERTIES":
                                    sp = area.spaces.active
                                    try:
                                        sp.pin_id = mat
                                    except Exception:
                                        pass
                                area.tag_redraw()
            else:
                _sync_hypershade_graph(mat, context=context, frame_view=True)

        active_obj = getattr(context, "active_object", None)
        if active_obj is not None and active_obj.data is not None and hasattr(active_obj.data, "materials"):
            for idx, existing in enumerate(active_obj.data.materials):
                if existing == mat:
                    active_obj.active_material_index = idx
                    break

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
            _sync_hypershade_graph(mat, context=context, frame_view=False)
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
        mat = None
        if self.material_name:
            cand = bpy.data.materials.get(self.material_name)
            if _is_user_material(cand):
                mat = cand
        if mat is None:
            mat = _resolve_context_node_material(context)
        if mat is None:
            mat = _resolve_browser_material(context)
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
            slots = getattr(obj, "material_slots", None)
            slot_mats = [s.material for s in slots if s.material is not None] if slots is not None else []
            data = getattr(obj, "data", None)
            data_mats = list(getattr(data, "materials", ()) or ())
            if mat in slot_mats or mat in data_mats:
                obj.select_set(True)
                matched.append(obj)

        if not matched:
            self.report({"INFO"}, f"No objects using '{mat.name}'")
            return {"CANCELLED"}

        context.view_layer.objects.active = matched[0]
        if not bpy.app.background:
            wm = getattr(context, "window_manager", None)
            if wm is not None:
                for win in wm.windows:
                    for area in win.screen.areas:
                        if area.type in ("VIEW_3D", "OUTLINER", "PROPERTIES"):
                            area.tag_redraw()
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
            _sync_hypershade_graph(copy_mat, context=context, frame_view=False)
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
        if removed > 0:
            _sync_hypershade_graph(_resolve_browser_material(context), context=context, frame_view=False)

        self.report({"INFO"}, f"Deleted {removed} unused material(s)")
        return {"FINISHED"}


def _resolve_target_node_tree(context) -> tuple[bpy.types.Material | None, bpy.types.NodeTree | None]:
    space = getattr(context, "space_data", None)
    if space is not None and getattr(space, "type", "") == "NODE_EDITOR":
        edit_tree = getattr(space, "edit_tree", None)
        if edit_tree is not None and getattr(edit_tree, "bl_idname", "") == "ShaderNodeTree":
            if edit_tree.name == HYPERSHADE_OVERVIEW_TREE_NAME:
                mat = _resolve_context_node_material(context) or _resolve_browser_material(context)
                if mat is None:
                    return None, None
                if not getattr(mat, "use_nodes", True):
                    mat.use_nodes = True
                return mat, mat.node_tree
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
            hs = getattr(context.scene, "maya_hypershade", None)
            if hs is not None and hs.graph_mode != "SINGLE":
                _sync_hypershade_graph(mat, context=context, frame_view=False)
        self.report({"INFO"}, f"Added '{primary.name}' to Shader Graph")
        return {"FINISHED"}


class MAYA_UX_OT_hypershade_arrange_graph(bpy.types.Operator):
    """Topologically arrange shader nodes left-to-right from Material Output (Maya Rearrange Graph)."""

    bl_idname = "maya_ux.hypershade_arrange_graph"
    bl_label = "Rearrange Graph"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mat, nt = _resolve_target_node_tree(context)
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

        hs = getattr(context.scene, "maya_hypershade", None)
        if mat is not None and hs is not None and hs.graph_mode != "SINGLE":
            _sync_hypershade_graph(mat, context=context, frame_view=True)
        else:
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


def draw_hypershade_node_context_menu(self, context) -> None:
    """Maya-style right-click actions inside Shader Node Editor (Isolate Object Shader / Select Objects / Show All)."""
    space = getattr(context, "space_data", None)
    if space is None or getattr(space, "type", "") != "NODE_EDITOR":
        return
    if getattr(space, "tree_type", "") != "ShaderNodeTree":
        return

    layout = self.layout
    sel_objs = _get_selected_scene_objects(context)
    sel_nodes = list(getattr(context, "selected_nodes", ()) or ())
    node_mat = _resolve_context_node_material(context)
    hs = getattr(context.scene, "maya_hypershade", None)
    is_isolated = hs is not None and hs.graph_mode != "ALL"

    drew_any = False

    if node_mat is not None and (sel_nodes or is_isolated):
        op_sel = layout.operator(
            "maya_ux.hypershade_select_objects",
            text=f"Select Objects with '{node_mat.name}'",
            icon="RESTRICT_SELECT_OFF",
        )
        op_sel.material_name = node_mat.name
        drew_any = True

        if sel_objs:
            op_asg = layout.operator(
                "maya_ux.hypershade_assign_material",
                text=f"Assign '{node_mat.name}' to Selection",
                icon="MATERIAL",
            )
            op_asg.material_name = node_mat.name

        if not (hs is not None and hs.graph_mode == "SINGLE" and hs.selected_material == node_mat.name):
            op_iso = layout.operator(
                "maya_ux.hypershade_isolate_material",
                text=f"Isolate Shader '{node_mat.name}'",
                icon="HIDE_OFF",
            )
            op_iso.material_name = node_mat.name

    if sel_objs:
        lbl = (
            f"Isolate Shader of '{sel_objs[0].name}'"
            if len(sel_objs) == 1
            else f"Isolate Shaders of {len(sel_objs)} Objects"
        )
        layout.operator("maya_ux.hypershade_isolate_object_shaders", text=lbl, icon="FILTER")
        drew_any = True

    if (not sel_objs) or is_isolated:
        layout.operator(
            "maya_ux.hypershade_show_all_materials",
            text="Show All Scene Shaders",
            icon="NODETREE",
        )
        drew_any = True

    if drew_any:
        layout.separator()


def draw_view3d_hypershade_context_menu(self, context) -> None:
    """Expose Maya Hypershade Object Shader Isolation in Blender's Object Context Menu."""
    sel_objs = _get_selected_scene_objects(context)
    if not sel_objs:
        return
    layout = self.layout
    layout.separator()
    layout.operator(
        "maya_ux.hypershade_isolate_object_shaders",
        text="Isolate Object Shader(s) in Hypershade",
        icon="MATERIAL",
    )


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

        space = getattr(context, "space_data", None)
        if space is not None:
            nt = getattr(space, "node_tree", None)
            if nt is not None and nt.name == HYPERSHADE_OVERVIEW_TREE_NAME:
                node_mat = _resolve_context_node_material(context)
                if node_mat is not None and node_mat.name != hs.selected_material:
                    _schedule_active_node_selection_sync(node_mat.name)

        scope_row = layout.row(align=True)
        scope_row.operator(
            "maya_ux.hypershade_show_all_materials",
            text="All Shaders",
            icon="NODETREE",
            depress=(hs.graph_mode == "ALL"),
        )
        scope_row.operator(
            "maya_ux.hypershade_isolate_object_shaders",
            text="Isolate Obj",
            icon="FILTER",
            depress=(hs.graph_mode == "ISOLATE_OBJECT"),
        )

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
            op_g = r2.operator("maya_ux.hypershade_isolate_material", text="Isolate", icon="HIDE_OFF")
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
    MAYA_UX_OT_hypershade_show_all_materials,
    MAYA_UX_OT_hypershade_isolate_object_shaders,
    MAYA_UX_OT_hypershade_isolate_material,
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

    if hasattr(bpy.types, "NODE_MT_context_menu"):
        bpy.types.NODE_MT_context_menu.prepend(draw_hypershade_node_context_menu)
    if hasattr(bpy.types, "VIEW3D_MT_object_context_menu"):
        bpy.types.VIEW3D_MT_object_context_menu.append(draw_view3d_hypershade_context_menu)

    if _on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update)
    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)


def unregister():
    if _on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph_update)
    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)

    if hasattr(bpy.types, "NODE_MT_context_menu"):
        try:
            bpy.types.NODE_MT_context_menu.remove(draw_hypershade_node_context_menu)
        except Exception:
            pass
    if hasattr(bpy.types, "VIEW3D_MT_object_context_menu"):
        try:
            bpy.types.VIEW3D_MT_object_context_menu.remove(draw_view3d_hypershade_context_menu)
        except Exception:
            pass

    if hasattr(bpy.types.Scene, "maya_hypershade"):
        del bpy.types.Scene.maya_hypershade
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
