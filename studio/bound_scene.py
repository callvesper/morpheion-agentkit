"""Operate only in an isolated Blender process. Preserve native ID links, actions and drivers."""

import hashlib
import sys
from collections import Counter
from pathlib import Path

import bmesh
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.live import array
from morpheion_core.lock_guard import evaluated
from storage import canonical

INDEX = "FormKit.source_index"


def digest(a):
    return hashlib.sha256(np.ascontiguousarray(a)).hexdigest()


def selection(obj, rule):
    mesh = obj.data
    if "点组" in rule:
        group = obj.vertex_groups[rule["点组"]].index
        mask = np.array(
            [
                any(g.group == group and g.weight > rule.get("权重下限", 0) for g in v.groups)
                for v in mesh.vertices
            ]
        )
    elif "点属性" in rule:
        attr = mesh.attributes[rule["点属性"]]
        check(attr.domain == "POINT" and attr.data_type in {"INT", "BOOLEAN"}, "点属性须为整数或布尔")
        a = np.empty(len(mesh.vertices), np.int32 if attr.data_type == "INT" else bool)
        attr.data.foreach_get("value", a)
        mask = a > 0
    else:
        return None
    ids = np.flatnonzero(mask)
    check(len(ids) >= 3 and INDEX not in mesh.attributes, "选区太小或已有源点映射")
    return ids


def cut(obj, ids):
    mesh = obj.data
    check(mesh.users == 1 and not obj.show_only_shape_key, "裁切需要单用户网格并取消独显形态")
    # Blender otherwise rescales Generated coordinates to the smaller bounding box.
    if mesh.use_auto_texspace and len(ids) < len(mesh.vertices):
        center, size = mesh.texspace_location[:], mesh.texspace_size[:]
        mesh.use_auto_texspace = False
        mesh.texspace_location = center
        mesh.texspace_size = size
    mesh.attributes.new(INDEX, "INT", "POINT").data.foreach_set(
        "value", np.arange(len(mesh.vertices), dtype=np.int32)
    )
    keep = np.zeros(len(mesh.vertices), bool)
    keep[ids] = True
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not keep[v.index]], context="VERTS")
        check(len(bm.faces) and all(v.link_faces for v in bm.verts), "裁切选区不能有游离点")
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    check(np.array_equal(array(mesh.attributes[INDEX].data, "value", 1, "i").ravel(), ids), "裁切点序变化")


def signature(obj, ids=None):
    """Hash the original selected faces, weights, UVs, rest keys, and their rig bindings."""
    mesh = obj.data
    if ids is None:
        ids = np.arange(len(mesh.vertices))
    order = np.full(len(mesh.vertices), -1, np.int32)
    order[ids] = np.arange(len(ids))
    loops = order[array(mesh.loops, "vertex_index", 1, "i").ravel()]
    lengths = array(mesh.polygons, "loop_total", 1, "i").ravel()
    use = np.minimum.reduceat(loops, np.cumsum(lengths) - lengths) >= 0
    corners = np.repeat(use, lengths)
    keys = mesh.shape_keys
    positions = [digest(array(k.data, "co", 3)[ids]) for k in keys.key_blocks] if keys else []
    weights = hashlib.sha256()
    for i in ids:
        weights.update(repr(sorted((g.group, g.weight) for g in mesh.vertices[int(i)].groups)).encode())
    anim = []
    for owner in (obj, mesh, keys):
        if owner:
            anim.append(binding(owner))
    return {
        "父级": obj.parent.name if obj.parent else None,
        "点数": len(ids),
        "面数": int(use.sum()),
        "角点": digest(loops[corners]),
        "面长": digest(lengths[use]),
        "基网": digest(array(mesh.vertices, "co", 3)[ids]),
        "点组": list(obj.vertex_groups.keys()),
        "权重": weights.hexdigest(),
        "生成坐标空间": [list(mesh.texspace_location), list(mesh.texspace_size)],
        "展开": {uv.name: digest(array(uv.uv, "vector", 2)[corners]) for uv in mesh.uv_layers},
        "形态": list(keys.key_blocks.keys()) if keys else [],
        "形态位置": positions,
        "动画": anim,
        "修改器": [
            [
                m.name,
                m.type,
                getattr(getattr(m, "object", None), "name", None),
                getattr(m, "vertex_group", None),
                getattr(m, "invert_vertex_group", None),
                getattr(m, "use_deform_preserve_volume", None),
            ]
            for m in obj.modifiers
        ],
    }


def binding(owner):
    ad = owner.animation_data
    if not ad:
        return None
    check(not ad.action or ad.action_slot, "动作未指定槽 " + owner.name)
    curves = []
    for fc in ad.drivers:
        driver = fc.driver
        targets = []
        for var in driver.variables:
            targets.append(
                [
                    var.name,
                    var.type,
                    [
                        [t.id_type, t.id.name if t.id else None, t.data_path, t.bone_target]
                        for t in var.targets
                    ],
                ]
            )
        curves.append([fc.data_path, fc.array_index, fc.mute, driver.type, driver.expression, targets])
    return {
        "动作": ad.action.name if ad.action else None,
        "动作槽": ad.action_slot.identifier if ad.action_slot else None,
        "驱动": curves,
        "NLA": [t.name for t in ad.nla_tracks],
    }


def skeleton(rig):
    return {
        "骨名": [
            [b.name, b.parent.name if b.parent else None, b.use_connect, b.use_deform] for b in rig.data.bones
        ],
        "静置": digest(np.array([np.asarray(b.matrix_local) for b in rig.data.bones])),
        "动画": [binding(rig), binding(rig.data)],
    }


def sample(c, doc, meshes, selections, folder, compare):
    scale = c.scene.unit_settings.scale_length * 1000
    errors = {k: 0.0 for k in meshes}
    rows = []
    for j, t in enumerate(doc["时刻"]):
        f = int(t // 1)
        c.scene.frame_set(f, subframe=t - f)
        dg = c.evaluated_depsgraph_get()
        check(abs(c.scene.frame_current_final - t) < 1.0e-4, "无法取到指定时刻")
        values = {}
        for i, (k, o) in enumerate(meshes.items()):
            v, tri = evaluated(o, dg, scale)
            check(len(tri) > 0 and np.isfinite(v).all(), "求值面缺失或坐标无效 " + k)
            ids = selections.get(k)
            if ids is not None:
                mapped = o.evaluated_get(dg).data.attributes.get(INDEX)
                check(
                    mapped
                    and np.array_equal(
                        array(mapped.data, "value", 1, "i").ravel(), np.arange(len(o.data.vertices))
                    ),
                    "选区求值点序变化 " + k,
                )
                v = v[ids]
            values[str(i)] = v
        path = folder / f"t{j}.npz"
        if compare:
            with np.load(path) as ref:
                peak = 0.0
                for i, k in enumerate(meshes):
                    v = values[str(i)]
                    original = ref[str(i)]
                    check(v.shape == original.shape, f"{k} 第 {t} 帧求值点数变化")
                    change = np.linalg.norm(v - original, axis=1)
                    amount = float(change.max())
                    check(
                        amount <= doc.get("限差mm", 0.002),
                        f"{k} 第 {t} 帧点 {change.argmax()} 偏移 {amount:.6g} mm",
                    )
                    errors[k] = max(errors[k], amount)
                    peak = max(peak, amount)
                rows.append([t, peak])
        else:
            np.savez(path, **values)
    return {"各件峰差mm": errors, "逐姿峰差mm": rows}


def trim(o, rule):
    if "保留修改器" not in rule:
        return
    names = rule["保留修改器"]
    check([m.name for m in o.modifiers if m.name in names] == names, "保留修改器须按原顺序给出")
    for m in list(o.modifiers):
        if m.name in names:
            continue
        prefix = m.path_from_id()
        if o.animation_data:
            drivers = o.animation_data.drivers
            for fc in list(drivers):
                if fc.data_path.startswith((prefix + ".", prefix + "[")):
                    drivers.remove(fc)
        o.modifiers.remove(m)


def dependencies():
    # Append history records a weak path even when the library is no longer needed.
    paths = Counter(bpy.utils.blend_paths(absolute=True, packed=True))
    weak = Counter(
        bpy.path.abspath(ob.library_weak_reference.filepath)
        for ob in bpy.data.user_map()
        if ob.library_weak_reference
    )
    missing = paths - weak
    check(not bpy.data.libraries and not missing, "须先打包外部数据 " + str(list(missing)[:5]))
    return sum((paths & weak).values())


def isolate(c, scene, members, spec, folder, start):
    # Operate on the disposable in-memory copy, never partially serialize a Key driver graph.
    from collections import defaultdict

    edges = defaultdict(set)
    users = bpy.data.user_map()
    for target, owners in users.items():
        for parent in owners:
            edges[parent].add(target)
    needed = set(members)
    queue = list(members)
    while queue:
        for target in edges[queue.pop()]:
            if target not in needed:
                needed.add(target)
                queue.append(target)
    extras = sorted(o.name for o in needed if isinstance(o, bpy.types.Object) and o not in members)
    check(not extras, "需补列依赖物体 " + str(extras[:25]))
    check(not any(isinstance(o, bpy.types.Scene) or o.library for o in needed), "分件不能引用原场景或外链")
    keys = {getattr(obj.data, "shape_keys", None) for obj in members}
    check(
        not any(isinstance(item, bpy.types.Key) and item not in keys for item in needed),
        "请列出驱动依赖的形态键所属物体",
    )
    new = bpy.data.scenes.new("Part")
    group = bpy.data.collections.new("Export")
    new.collection.children.link(group)
    for obj in members:
        group.objects.link(obj)
    new.frame_start, new.frame_end = scene.frame_start, scene.frame_end
    new.render.fps, new.render.fps_base = scene.render.fps, scene.render.fps_base
    new.unit_settings.scale_length = scene.unit_settings.scale_length
    c.window.scene = new
    for other in list(bpy.data.scenes):
        if other != new:
            bpy.data.scenes.remove(other)
    # Remove leftovers even if the source marked unrelated assets as fake users.
    discard = []
    for field in (
        "objects",
        "collections",
        "actions",
        "texts",
        "materials",
        "meshes",
        "armatures",
        "images",
        "worlds",
        "node_groups",
        "curves",
        "lattices",
        "cameras",
        "lights",
        "sounds",
        "movieclips",
        "textures",
    ):
        for obj in getattr(bpy.data, field):
            if obj not in needed and obj != group and obj != new.collection and not obj.is_embedded_data:
                discard.append(obj)
    bpy.data.batch_remove(ids=discard)
    bpy.data.orphans_purge(do_recursive=True)
    group.name = spec["名称"]
    check(group.name == spec["名称"], "绑定件集合重名")
    new.frame_set(start[0], subframe=start[1])
    dependencies()
    check(
        bpy.ops.wm.save_as_mainfile(filepath=str(folder / "part.blend"), compress=True, copy=True)
        == {"FINISHED"},
        "写分件失败",
    )


def run(c, folder, mode):
    spec = json.loads((folder / "input.json").read_text())
    compare = mode == "compare"
    if not compare and "场景" in spec:
        c.window.scene = bpy.data.scenes[spec["场景"]]
    scene = c.scene
    rig = scene.objects[spec["骨架"]]
    meshes = {k: scene.objects[k] for k in spec["网格"]}
    check(rig.type == "ARMATURE" and all(o.type == "MESH" for o in meshes.values()), "请核对骨架与网格类型")
    members = [rig, *meshes.values(), *(bpy.data.objects[k] for k in spec.get("辅助", []))]
    if compare:
        expected = json.loads((folder / "manifest.json").read_text())
        check(
            set(scene.objects) == set(members) == set(bpy.data.objects) and not bpy.data.libraries,
            "分件带入了未声明的物体或外链",
        )
        check(set(bpy.data.collections[spec["名称"]].all_objects) == set(members), "追加集合不完整")
        check(skeleton(rig) == expected["rig"], "骨架、动作或静置轴发生变化")
        for k, o in meshes.items():
            fields = signature(o)
            changed = [x for x in fields if fields[x] != expected["meshes"][k][x]]
            check(not changed, k + " 冷开后变化 " + str(changed))
            if "indices" in expected["meshes"][k]:
                check(
                    digest(array(o.data.attributes[INDEX].data, "value", 1, "i").ravel())
                    == expected["meshes"][k]["indices"],
                    "源点号变化",
                )
        return dict(sample(c, spec, meshes, {}, folder, True), 历史追加路径数=dependencies())

    start = scene.frame_current, scene.frame_subframe
    selections = {k: selection(o, spec["网格"][k]) for k, o in meshes.items()}
    for k, o in meshes.items():
        if selections[k] is not None:
            check(o.data.users == 1, "裁切对象必须有独立网格数据")
            o.data.attributes.new(INDEX, "INT", "POINT").data.foreach_set(
                "value", np.arange(len(o.data.vertices), dtype=np.int32)
            )
            o.data.update()
    sample(c, spec, meshes, selections, folder, False)
    scene.frame_set(start[0], subframe=start[1])
    manifest = {}
    for k, o in meshes.items():
        ids = selections[k]
        rule = spec["网格"][k]
        trim(o, rule)
        manifest[k] = signature(o, ids)
        if ids is not None:
            manifest[k]["indices"] = digest(ids.astype(np.int32))
            if mode == "extract":
                o.data.attributes.remove(o.data.attributes[INDEX])
                cut(o, ids)
    check(
        any(m.type == "ARMATURE" and m.object == rig for o in meshes.values() for m in o.modifiers),
        "没有网格绑定所给骨架",
    )
    rig_info = skeleton(rig)
    (folder / "manifest.json").write_text(canonical({"rig": rig_info, "meshes": manifest}))
    if mode == "extract":
        isolate(c, scene, members, spec, folder, start)
    return {
        "集合": spec["名称"],
        "骨数": len(rig_info["骨名"]),
        "网格": {k: {f: manifest[k][f] for f in ("点数", "面数", "形态", "修改器")} for k in spec["网格"]},
    }


if __name__ == "__main__":
    check(bpy.app.background, "仅在单独后台取件")
    folder, mode = sys.argv[-2:]
    result = run(bpy.context, Path(folder), mode)
    (Path(folder) / (mode + ".json")).write_text(canonical(result))
