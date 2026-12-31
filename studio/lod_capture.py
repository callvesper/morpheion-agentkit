"""Blender worker for one explicit object and one take. Never saves a blend."""

import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bound_scene import INDEX, signature
from figure_io import read, save
from morpheion_agentkit.core import check
from morpheion_agentkit.live import array


def scalar(seq, key):
    return array(seq, key, 1, "i").ravel()


def source_ids(mesh):
    marker = mesh.attributes.get(INDEX)
    check(marker is not None and marker.domain == "POINT" and marker.data_type == "INT", "丢失源点标记")
    return scalar(marker.data, "value")


def protected(obj, names):
    mesh = obj.data
    group_ids = {obj.vertex_groups[k].index for k in names}
    keep = set()
    if group_ids:
        keep.update(
            p.index for p in mesh.vertices if any(g.group in group_ids and g.weight > 0 for g in p.groups)
        )
    for e in mesh.edges:
        check(not e.is_loose, "不接受游离边")
        if e.use_seam or e.use_edge_sharp:
            keep.update(e.vertices)
    loops = scalar(mesh.loops, "vertex_index")
    smooth = np.repeat(
        array(mesh.polygons, "use_smooth", 1, "?").ravel(), scalar(mesh.polygons, "loop_total")
    )
    keep.update(np.intersect1d(loops[smooth], loops[~smooth]).tolist())
    return sorted(keep)


def bindings(mesh):
    keys = mesh.shape_keys
    settings = None
    if keys:
        settings = (
            keys.use_relative,
            [
                (
                    k.name,
                    k.frame,
                    k.interpolation,
                    k.mute,
                    k.vertex_group,
                    k.relative_key.name if k.relative_key else None,
                )
                for k in keys.key_blocks
            ],
        )
    ids = source_ids(mesh)
    sharp = {
        tuple(sorted(ids[list(e.vertices)])): (e.use_seam, e.use_edge_sharp)
        for e in mesh.edges
        if e.use_seam or e.use_edge_sharp
    }
    maps = [(uv.name, uv.active, uv.active_render) for uv in mesh.uv_layers]
    return settings, sharp, maps


def install(obj, work):
    """Use the evaluated source tessellation only on touched polygons."""
    mesh = obj.data
    with np.load(work / "indices.npz", allow_pickle=False) as src:
        plan = dict(src)
    ids = plan["ids"]
    removed = plan["removals"][:, 0]
    if not len(removed):
        return
    # The number of triangles per polygon is n-2. The extraction checked
    # Blender's ordering and loop correspondence on every frame.
    face = np.repeat(np.arange(len(mesh.polygons)), scalar(mesh.polygons, "loop_total") - 2)
    with np.load(work / "poses.npz", allow_pickle=False) as src:
        triangles = src["triangles"]
    touched = np.zeros(len(mesh.polygons), bool)
    touched[face[np.isin(triangles, removed).any(1)]] = True
    parents = face[plan["source_faces"]]
    changed = np.flatnonzero(touched[parents])
    before = signature(obj, ids)
    layout = bindings(mesh)
    if mesh.use_auto_texspace:
        mesh.use_auto_texspace = False
        mesh.texspace_location, mesh.texspace_size = before["生成坐标空间"]
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        verts, faces = list(bm.verts), list(bm.faces)
        layers = [bm.loops.layers.uv[k] for k in mesh.uv_layers.keys()]
        bmesh.ops.delete(bm, geom=[faces[k] for k in np.flatnonzero(touched)], context="FACES_ONLY")
        bmesh.ops.delete(bm, geom=[verts[k] for k in removed], context="VERTS")
        for j in changed:
            poly = mesh.polygons[int(parents[j])]
            f = bm.faces.new([verts[k] for k in plan["triangles"][j]])
            f.smooth = poly.use_smooth
            f.material_index = poly.material_index
            if layers:
                maps = plan["corner_uv"][j].reshape(3, len(layers), 2)
                for loop, row in zip(f.loops, maps):
                    for layer, uv in zip(layers, row):
                        loop[layer].uv = uv
        check(all(e.link_faces for e in bm.edges), "重划后出现游离边")
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    check(np.array_equal(source_ids(mesh), ids), "重划后原点号改变")
    after = signature(obj)
    check(layout == bindings(mesh), "回装改变了形态设置、硬边、缝线或 UV 层")
    for key in ("基网", "点组", "权重", "形态", "形态位置", "动画", "修改器", "生成坐标空间"):
        check(before[key] == after[key], "回装改变了" + key)


def topology(mesh):
    return (
        scalar(mesh.loops, "vertex_index"),
        scalar(mesh.polygons, "loop_total"),
        scalar(mesh.polygons, "material_index"),
        array(mesh.polygons, "use_smooth", 1, "?"),
    )


def alignment(found, expected):
    """Match oriented cycles, allowing face permutation and corner rotation only."""

    def order(f):
        rotation = (np.argmin(f, axis=1)[:, None] + np.arange(3)) % 3
        sorted_faces = np.take_along_axis(f, rotation, axis=1)
        index = np.lexsort(sorted_faces.T[::-1])
        return index, rotation, sorted_faces[index]

    a, ra, fa = order(found)
    b, rb, fb = order(expected)
    check(np.array_equal(fa, fb), "回装后的实际三角面或绕序改变")
    rows = np.empty_like(a)
    rows[b] = a
    corners = np.take_along_axis(ra[rows], np.argsort(rb, axis=1), axis=1)
    return rows, corners


def surface(mesh, expected):
    mesh.calc_loop_triangles()
    tri = mesh.loop_triangles
    faces = array(tri, "vertices", 3, "i")
    loops = array(tri, "loops", 3, "i")
    parents = scalar(tri, "polygon_index")
    check(
        np.array_equal(
            parents, np.repeat(np.arange(len(mesh.polygons)), scalar(mesh.polygons, "loop_total") - 2)
        ),
        "三角化顺序无法追溯到原面",
    )
    if expected is not None:
        rows, corners = alignment(faces, expected)
        loops = np.take_along_axis(loops[rows], corners, axis=1)
        faces = np.take_along_axis(faces[rows], corners, axis=1)
        parents = parents[rows]
    result = dict(triangles=faces, materials=scalar(mesh.polygons, "material_index")[parents])
    maps = [array(layer.uv, "vector", 2)[loops] for layer in mesh.uv_layers]
    if maps:
        result["corner_uv"] = maps[0] if len(maps) == 1 else np.stack(maps, axis=2)
    return result


def channel(mesh, key):
    attr = mesh.attributes.get(key)
    fields = {
        "FLOAT": ("value", 1),
        "FLOAT_VECTOR": ("vector", 3),
        "FLOAT2": ("vector", 2),
        "BYTE_COLOR": ("color", 4),
        "FLOAT_COLOR": ("color", 4),
    }
    check(
        attr is not None and attr.domain == "POINT" and attr.data_type in fields, "无法读取连续点属性 " + key
    )
    return array(attr.data, *fields[attr.data_type])


def sample(obj, scene, frames, scale, channels, expected):
    poses = []
    normals = []
    values = []
    fixed = None
    base = obj.data
    topo = topology(base)
    ids = source_ids(base)
    uv = list(base.uv_layers.keys())
    for t in frames:
        f = math.floor(t)
        scene.frame_set(f, subframe=t - f)
        check(abs(scene.frame_current_final - t) < 1e-4, "取样时刻未生效")
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = ev.data
        check(
            len(mesh.vertices) == len(ids)
            and np.array_equal(source_ids(mesh), ids)
            and all(np.array_equal(a, b) for a, b in zip(topo, topology(mesh))),
            f"帧 {t} 求值改变点序、拓扑、材质号或平滑标记",
        )
        check(
            not mesh.has_custom_normals and list(mesh.uv_layers.keys()) == uv,
            f"帧 {t} 存在自定义分裂法线或改变 UV 层",
        )
        for key in uv:
            check(
                np.array_equal(
                    array(base.uv_layers[key].uv, "vector", 2), array(mesh.uv_layers[key].uv, "vector", 2)
                ),
                f"帧 {t} UV 与源网不同",
            )
        result = surface(mesh, expected)
        if fixed is None:
            fixed = result
        check(
            all(np.array_equal(v, fixed[k]) for k, v in result.items()),
            f"帧 {t} 改变三角化、材质号或 UV，须先固定三角化",
        )
        matrix = np.asarray(ev.matrix_world, dtype=float)
        linear = matrix[:3, :3]
        check(np.isfinite(matrix).all() and np.linalg.det(linear) != 0, "物体变换不可逆")
        poses.append((array(mesh.vertices, "co", 3).astype(float) @ linear.T + matrix[:3, 3]) * scale)
        n = array(mesh.vertices, "normal", 3).astype(float) @ np.linalg.inv(linear)
        norm = np.linalg.norm(n, axis=1, keepdims=True)
        check((norm > 0).all(), "逐点法线无效")
        normals.append(n / norm)
        if channels:
            values.append(np.column_stack([channel(mesh, k) for k in channels]))
    if values:
        fixed["attributes"] = np.stack(values)
    return dict(fixed, positions=np.stack(poses), normals=np.stack(normals))


def run(folder, mode):
    spec = read(folder / "request.json")
    scene = bpy.data.scenes[spec["scene"]]
    bpy.context.window.scene = scene
    obj = scene.objects[spec["object"]]
    check(
        obj.type == "MESH" and obj.mode == "OBJECT" and obj.name in bpy.context.view_layer.objects,
        "需要当前视图层中物体模式的网格",
    )
    mesh = obj.data
    check(
        mesh.users == 1 and not mesh.library and not obj.show_only_shape_key,
        "回装要求独立本地网格并取消形态键独显",
    )
    check(INDEX not in mesh.attributes and not mesh.has_custom_normals, "源点标记重名或存在自定义分裂法线")
    channels = spec.get("attributes", [])
    extra = [
        a.name
        for a in mesh.attributes
        if not a.is_internal
        and not a.is_required
        and a.name not in channels
        and a.name not in mesh.uv_layers
        and a.name not in ("material_index", "sharp_face", "sharp_edge", "uv_seam")
    ]
    protected_ids = protected(obj, spec.get("protect_groups", []))
    mesh.attributes.new(INDEX, "INT", "POINT").data.foreach_set(
        "value", np.arange(len(mesh.vertices), dtype=np.int32)
    )
    mesh.update()
    target = None
    if mode == "reduced":
        install(obj, folder.parent)
        with np.load(folder.parent / "indices.npz", allow_pickle=False) as src:
            target = np.searchsorted(src["ids"], src["triangles"])
    clip = spec["clips"][0]
    if "action" in clip:
        owner = scene.objects[clip["owner"]]
        ad = owner.animation_data_create()
        action = bpy.data.actions[clip["action"]]
        check(len(action.slots) == 1 and action.slots[0].target_id_type == "OBJECT", "指定动作要求单一物体槽")
        ad.action = action
        ad.action_slot = action.slots[0]
        check(ad.action == action and ad.action_slot == action.slots[0], "动作未绑定")
    scale = spec.get("mm_per_unit", 1000 * scene.unit_settings.scale_length)
    data = sample(obj, scene, clip["frames"], scale, channels, target)
    np.savez(folder / "part.npz", **data)
    info = dict(
        场景=scene.name,
        物体=obj.name,
        每单位毫米=scale,
        点数=len(mesh.vertices),
        UV=list(mesh.uv_layers.keys()),
        形态键=list(mesh.shape_keys.key_blocks.keys()) if mesh.shape_keys else [],
        点组=list(obj.vertex_groups.keys()),
        修改器=[m.type for m in obj.modifiers],
        连续属性=channels,
        未检附加属性=extra,
    )
    if mode == "original":
        info["保护点"] = protected_ids
    return info


if __name__ == "__main__":
    check(bpy.app.background, "仅供独立后台求值")
    folder, mode = Path(sys.argv[-2]), sys.argv[-1]
    save(folder / (mode + ".json"), run(folder, mode))
