"""Real Blender evaluation and optional local-only deliverables for the loft station."""

import hashlib
import math
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

from morpheion_core.core import check
from storage import sha
from storage import atomic, digest
from loft_intersections import pair_status, split
from session_client import CACHE
from morpheion_core.live import array, tree
from morpheion_core.workbench import Assembly
from morpheion_core import function_mesh


def snapshot(c):
    return (
        c.scene.as_pointer(),
        c.view_layer.as_pointer(),
        c.scene.frame_current,
        c.scene.frame_subframe,
        c.active_object and c.active_object.as_pointer(),
        tuple(sorted(o.as_pointer() for o in c.selected_objects)),
        tuple(
            (k, len(getattr(bpy.data, k)))
            for k in (
                "scenes",
                "objects",
                "meshes",
                "curves",
                "shape_keys",
                "worlds",
                "lights",
                "cameras",
                "materials",
            )
        ),
    )


@contextmanager
def separate(c, raw, *, transient=False):
    origin, layer = c.scene, c.view_layer
    scene = bpy.data.scenes.new("造型台 · 独立放样")
    scene.unit_settings.system = "METRIC"
    assembly = Assembly(scene, render=True)
    try:
        if transient:
            # Numerical readback needs an evaluated scene, not a window switch.
            # Specify both scene and view layer to avoid re-evaluating the full character.
            target = scene.view_layers[0]
            with c.temp_override(scene=scene, view_layer=target):
                check(c.scene == scene and c.view_layer == target, "未能隔离函数试样场景")
                assembly.populate(raw)
                target.update()
                dg = c.evaluated_depsgraph_get()
                check(dg.scene_eval.original == scene, "求值图不属于试样")
                yield assembly
            return
        c.window.scene = scene
        check(c.scene == scene and not c.scene.objects and not c.active_object, "放样空场景未就绪")
        assembly.populate(raw)
        c.view_layer.update()
        yield assembly
    finally:
        if not transient:
            c.window.scene = origin
            c.window.view_layer = layer
        assembly.clear()
        bpy.data.scenes.remove(scene)


def geometry_key(assembly):
    """Stamp the cages and trims used in the exposure. Do not depend on RNA names or pointers."""
    h = hashlib.sha256()
    for ob in assembly.objects:
        if ob.type == "CURVE":
            h.update(repr((ob.data.bevel_depth, ob.data.bevel_resolution)).encode())
            for s in ob.data.splines:
                h.update(array(s.points, "co", 4))
        else:
            h.update(array(ob.data.vertices, "co", 3))
            h.update(array(ob.data.loops, "vertex_index", 1, "i"))
        for mod in ob.modifiers:
            h.update(repr((mod.type, mod.thickness, mod.offset)).encode())
    return h.hexdigest()


def evaluated_mesh(data, unit):
    return dict(
        v=array(data.vertices, "co", 3).astype(float) * unit,
        f=array(data.loop_triangles, "vertices", 3, "i"),
    )


def material_map(data, ob, assembly):
    """Read the IDs actually propagated by Solidify. Never rely on its output vertex order."""
    labels = assembly.outputs[ob["部件"]]
    info = labels.get("函数网格")
    n = info["列数"] if info else labels["每环点"]
    rows = info["行数"] if info else labels["环数"]
    steps = labels.get("每段分段")
    row, col = (array(data.attributes[k].data, "value", 1, "i").ravel() for k in ("纵环", "周向"))
    ids = row * n + col
    labelled = rows * n + (2 if info and info["类型"] == "球面" else 0)
    valid = (row >= 0) & (col >= 0) & (col < n) & (ids < labelled)
    base = array(ob.data.vertices, "co", 3).astype(float) * assembly.unit
    eval_points = array(data.vertices, "co", 3).astype(float) * assembly.unit

    if info:
        # Compare each labelled *outer* vertex on the evaluated object, also after Solidify.
        errors = np.linalg.norm(base[ids[valid]] - eval_points[valid], axis=1)
        nearest = np.full(labelled, np.inf)
        np.minimum.at(nearest, ids[valid], errors)
        check(np.isfinite(nearest).all() and nearest.max() <= 1e-4, "求值后函数面有材料点缺失或偏离")
        labels["外面复测点"] = len(nearest)
        labels["求值外面最大漂移mm"] = round(float(nearest.max()), 10)

    def describe(i):
        if not valid[i]:
            return dict(层="封口中心", 求值点号=int(i))
        source = int(ids[i])
        layer = "外面" if np.linalg.norm(base[source] - eval_points[i]) <= 1e-4 else "内面"
        return dict(
            点=source,
            求值点号=int(i),
            层=layer,
            控制笼mm=base[source].round(6).tolist(),
            定位=function_mesh.selector(info, source)
            if info
            else dict(截面=round(int(row[i]) / steps, 8), 角度=round(int(col[i]) * 360 / n, 8)),
        )

    return describe


def hit_index(assembly):
    """Include the bevel and every bead, so an occluded textile is never the reported first hit."""
    dg = bpy.context.evaluated_depsgraph_get()
    index = []
    for obj in assembly.objects:
        ev = obj.evaluated_get(dg)
        data = ev.to_mesh(preserve_all_data_layers=True, depsgraph=dg)
        try:
            mesh = evaluated_mesh(data, assembly.unit)
            if obj.get("部件"):
                tag = dict(部件=obj["部件"], 命中="主体")
                mapping = material_map(data, obj, assembly)
            else:
                tag = dict(部件=obj.parent["部件"], 命中=obj["装饰"], 组=trim_number(assembly, obj))
                mesh["trim"] = assembly.details[obj]
                mapping = None
            index.append((tag, mesh, tree(mesh), mapping))
        finally:
            ev.to_mesh_clear()
    return index


def depth_reference(index, options, target):
    name = options.get("参照")
    if name is None:
        return None
    check(name != target, "参照与目标不能是同一个主体")
    matches = [m for tag, m, _, _ in index if tag["命中"] == "主体" and tag["部件"] == name]
    check(len(matches) == 1, "找不到参照部件 " + name)
    return matches[0]


def pick_one(index, camera, x, y, options=None):
    width, height = camera["单片像素"]
    scale = camera["每像素mm"]
    check(np.isfinite(scale) and 0 < scale < 1e5, "机位比例无效")
    screen = np.array(
        [scale * (x + 0.5 - width / 2), -camera["相距米"] * 1000, scale * (height / 2 - y - 0.5)]
    )
    best = np.inf
    answer = dict(命中="背景")
    matrices = camera["试样到机位"]
    check(1 <= len(matrices) <= 4, "机位数异常")
    for panel, frame in enumerate(matrices, 1):
        mat = np.asarray(frame, dtype=float)
        check(
            mat.shape == (4, 4)
            and np.isfinite(mat).all()
            and abs(mat).max() < 1e6
            and np.allclose(mat[:3, :3] @ mat[:3, :3].T, np.eye(3), atol=1e-5),
            "机位记录无效",
        )
        rot = mat[:3, :3]
        origin = rot.T @ (screen - mat[:3, 3] * 1000)
        for tag, mesh, bvh, mapping in index:
            point, normal, k, d = bvh.ray_cast(tuple(origin), tuple(rot[1]))
            if point is None or d >= best:
                continue
            best = d
            if options:
                chosen = mesh, origin, rot
            p = np.array(point)
            answer = dict(
                **tag,
                列=panel,
                命中mm=p.round(6).tolist(),
                面法线=np.round(normal, 6).tolist(),
                每像素位移mm=(np.stack([rot[0], -rot[2]]) * scale).round(10).tolist(),
            )
            if not mapping:
                trim = mesh["trim"]
                j = int(np.linalg.norm(np.vstack(trim["坐标"]) - p, axis=1).argmin())
                t, a = np.vstack(trim["锚点"])[j]
                answer.update(最近装饰锚点=dict(截面=round(float(t), 5), 角度=round(float(a), 5)))
            if mapping:
                tri = mesh["f"][k]
                dif = mesh["v"][tri] - p
                j = int(np.linalg.norm(dif, axis=1).argmin())
                entry = mapping(int(tri[j]))
                layers = {mapping(int(i))["层"] for i in tri}
                if layers == {"外面"}:
                    entry["同移定位"] = [mapping(int(i))["定位"] for i in tri]
                if layers == {"内面", "外面"}:
                    entry["层"] = "厚度回边"
                if "定位" in entry:
                    delta = np.asarray(entry["控制笼mm"]) - p
                    entry.update(
                        吸附距离mm=round(float(np.linalg.norm(delta)), 6),
                        落点偏差px=np.round(np.stack([rot[0], -rot[2]]) @ delta / scale, 4).tolist(),
                    )
                answer.update(entry)
    if options and answer["命中"] != "背景":
        from morpheion_core.depth import measure

        mesh, origin, rot = chosen
        ref = depth_reference(index, options, answer["部件"] if answer["命中"] == "主体" else None)
        q = dict(options, 定位=dict(起点=origin.tolist(), 方向=rot[1].tolist()))
        stats, _ = measure(mesh, q, ref, axes=rot[[0, 2]])
        check(
            np.linalg.norm(np.subtract(stats["测点mm"], answer["命中mm"])) < 0.002,
            "图点和测深首交不一致，请避开边界或掠射点",
        )
        if ref is not None:
            stats["参照"]["对象"] = options["参照"]
        answer["深度"] = stats
        if answer["命中"] == "头模":
            answer["原射线"] = q["定位"]
    return answer


def pick_pixels(c, recipe, previous, mode):
    camera = mode["机位"]
    points = mode["图点"]
    check(type(points) is list and 1 <= len(points) <= 64, "图点需 1–64 对坐标")
    options = None
    if "深度" in mode:
        from morpheion_core.routes import depth_options, check_grids

        options = depth_options(mode["深度"])
        check_grids([options] * len(points))
    w, h = camera["单片像素"]
    side = camera["顺序"] == "左原稿、右试形"
    sources = [previous, recipe] if previous is not None else [recipe]
    todo = [[] for _ in sources]
    result = [None] * len(points)
    for i, point in enumerate(points):
        check(
            type(point) is list and len(point) == 2 and all(type(a) is int for a in point),
            "图点为整数像素",
        )
        x, y = point
        check(
            0 <= x < w * (len(sources) if side else 1) and 0 <= y < h * (1 if side else len(sources)),
            "图点在图片之外",
        )
        k = x // w if side else y // h
        todo[k].append((i, x % w, y % h))
    for k, part in enumerate(todo):
        if not part:
            continue
        with separate(c, sources[k]) as group:
            check(geometry_key(group) == camera["几何"][k], "试样几何发生变化，请重新出图")
            index = hit_index(group)
            for i, x, y in part:
                r = pick_one(index, camera, x, y, options)
                result[i] = dict(像素=points[i], 版本="试形" if k == len(todo) - 1 else "原稿", **r)
    return dict(图点=result, 口径="原图左上为 [0,0]，向右下递增。按第一可见三角面命中，落点取该面最近顶点")


def trim_number(group, detail):
    return 1 + [
        o for o in group.details if o.parent == detail.parent and o["装饰"] == detail["装饰"]
    ].index(detail)


def contacts(assembly, dg, reads, warnings):
    """Check each ornament against its own host, including the evaluated inner skin."""
    anchors = 0
    floating = 0
    inner_hits = 0
    issues = []
    hosts = {}
    for ob, trim in assembly.details.items():
        parent = ob.parent
        name = parent["部件"]
        body, bvh = reads[name]
        if name not in hosts:
            outside = tree(evaluated_mesh(parent.data, assembly.unit))
            inner = None
            if parent.modifiers:
                # A triangle belongs to the inside only if all three vertices are on that side.
                # This excludes deliberate bindings that overlap the return edge at an open rim.
                data = parent.evaluated_get(dg).data
                row, col = (
                    array(data.attributes[k].data, "value", 1, "i").ravel() for k in ("纵环", "周向")
                )
                source = row * assembly.outputs[name]["每环点"] + col
                cage = array(parent.data.vertices, "co", 3).astype(float) * assembly.unit
                mask = np.linalg.norm(cage[source] - body["v"], axis=1) > 1e-4
                inner = mask[body["f"]].all(1)
            hosts[name] = outside, inner
        outside, inner = hosts[name]
        centers = np.vstack(trim["坐标"])
        tags = np.vstack(trim["锚点"])
        radius = trim["半径"]
        anchors += len(centers)
        gaps = np.array([outside.find_nearest(tuple(p))[3] for p in centers]) - radius
        lost = int((gaps > 1e-4).sum())
        floating += lost
        ev = ob.evaluated_get(dg)
        data = ev.to_mesh()
        try:
            mesh = evaluated_mesh(data, assembly.unit)
            pairs = bvh.overlap(tree(mesh))
        finally:
            ev.to_mesh_clear()
        inside = [i for i, j in pairs if inner is not None and inner[i]]
        inner_hits += len(inside)
        if not pairs or lost or inside:
            if inside:
                p = body["v"][body["f"][inside[0]]].mean(0)
                index = int(np.linalg.norm(centers - p, axis=1).argmin())
            else:
                index = int(gaps.argmax())
            t, a = tags[index]
            issues.append(
                dict(
                    部件=name,
                    类型=trim["类型"],
                    组=trim_number(assembly, ob),
                    邻近锚点=[round(float(t), 4), round(float(a), 4)],
                    悬空采样=lost,
                    最大间隙mm=max(0, round(float(gaps.max()), 5)),
                    接触面对=len(pairs),
                    穿内面对=len(inside),
                )
            )
    if issues:
        warnings.append(f"{len(issues)} 组装饰需查悬空或穿内，见装饰贴合")
    return dict(
        组数=len(assembly.details),
        锚点=anchors,
        悬空采样=floating,
        穿内面对=inner_hits,
        需复核=issues[:8],
        口径="锚点至所属外笼距离减半径，内面按求值三角面查交，不含加厚回边",
    )


def evaluate(c, assembly, material_readback=False, *, distances=True, outline=False, rules=None):
    """Use Blender's tessellation, including the actual thickness and return edges."""
    dg = c.evaluated_depsgraph_get()
    reads = {}
    details = {}
    warnings = []
    for name, ob in assembly.parts.items():
        data = ob.evaluated_get(dg).data
        mesh = evaluated_mesh(data, assembly.unit)
        mesh["map"] = material_map(data, ob, assembly)
        v, tri = mesh["v"], mesh["f"]
        a, b = tri[:, [0, 1, 2]].astype("int64"), tri[:, [1, 2, 0]].astype("int64")
        degree = np.unique(np.minimum(a, b) * len(v) + np.maximum(a, b), return_counts=True)[1]
        exposed = int((degree == 1).sum())
        if (degree > 2).any() or (ob.modifiers and exposed):
            warnings.append(name + " 有多重边或加厚后留下边界")
        bvh = tree(mesh)
        reads[name] = (mesh, bvh)
        hits = [(a, b) for a, b in bvh.overlap(bvh) if a < b and not set(tri[a]).intersection(tri[b])]
        item = dict(
            求值点=len(v),
            三角面=len(tri),
            自交对=len(hits),
            UV面角=len(data.uv_layers["放样展开"].data),
            原开口数=assembly.outputs[name]["开口数"],
            求值边界边数=exposed,
            网格指纹=ob["放样网格指纹"],
        )
        labels = assembly.outputs[name]
        if "函数网格" in labels:
            item["求值尺寸mm"] = np.ptp(v, axis=0).round(8).tolist()
            item["控制网格尺寸mm"] = (
                np.ptp(array(ob.data.vertices, "co", 3).astype(float) * assembly.unit, axis=0)
                .round(8)
                .tolist()
            )
            for k in (
                "外面复测点",
                "回装点位最大误差mm",
                "求值外面最大漂移mm",
                "UV缝边",
                "函数网格",
                "接缝",
                "格线抽检",
                "生成采样偏差mm",
            ):
                if k in labels:
                    item[k] = labels[k]
            warnings.extend(name + " " + w for w in labels["提示"])
        if hits:
            if labels.get("面组") and not ob.modifiers:
                from morpheion_core.cage import grouped_hits

                owner = array(data.loop_triangles, "polygon_index", 1, "i").ravel()
                item["自交分区"] = grouped_hits(v, tri, owner, hits, labels["面组"])
            i, j = hits[0]
            item["首对三角面中心mm"] = v[tri[[i, j]]].mean(1).round(4).tolist()
            item["首对邻点"] = [mesh["map"](tri[k, 0]) for k in (i, j)]
            warnings.append(name + " 加厚后自交" if ob.modifiers else name + " 自交")
        notes = assembly.outputs[name].get("修形", [])
        for index, pen in enumerate(notes if type(notes) is list else [notes], 1):
            if pen.get("提示"):
                warnings.append(name + f" 第{index}笔 " + "、".join(pen["提示"]))
        details[name] = item
    pairs = []
    names = list(reads)
    for i, left in enumerate(names):
        a, ba = reads[left]
        for right in names[i + 1 :]:
            b, bb = reads[right]
            hits = ba.overlap(bb)
            d = dict(部件=[left, right], 交叉对=len(hits))
            rule = rules.get(frozenset((left, right))) if rules else None
            if rule:
                d.update(intersection_rule=rule, intersection_status=pair_status(rule, len(hits)))
            if hits:
                x, y = hits[0]
                d["首对三角面中心mm"] = [
                    m["v"][m["f"][k]].mean(0).round(5).tolist() for m, k in ((a, x), (b, y))
                ]
                d["首对邻点"] = [m["map"](m["f"][k, 0]) for m, k in ((a, x), (b, y))]
                if not rule:
                    warnings.append(left + " 与 " + right + " 交叉")
                elif d["intersection_status"] == "exceeded":
                    warnings.append(f"{left} 与 {right} 交叉 {len(hits)} 对，超过声明上限 {rule['max_intersections']}")
            elif distances:

                def nearest(m, bvh):
                    return min((bvh.find_nearest(tuple(p))[3], k) for k, p in enumerate(m["v"]))

                gap, k, side = min((*nearest(a, bb), 0), (*nearest(b, ba), 1))
                source, target = (a, b) if not side else (b, a)
                spot = source["v"][k]
                point, _, face, _ = (bb if not side else ba).find_nearest(tuple(spot))
                tri = target["f"][face]
                index = tri[np.linalg.norm(target["v"][tri] - np.array(point), axis=1).argmin()]
                d.update(
                    双向顶点采样最小距离mm=round(float(gap), 5),
                    最近点=[(left, right)[side], k],
                    位置mm=spot.round(5).tolist(),
                    对面投影mm=np.round(point, 5).tolist(),
                    邻点={
                        (left, right)[side]: source["map"](k),
                        (right, left)[side]: target["map"](index),
                    },
                )
            pairs.append(d)
    result = dict(
        部件=details,
        部件间=pairs,
        装饰对象=len(assembly.details),
        提示=warnings,
        范围="主体按 Blender 求值三角面检查，顶点采样不等于面间最小距离。装饰仅查与所属件的贴合",
    )
    if not distances:
        result["范围"]="按 Blender 求值三角面检查自交与部件交叉，未采样部件间最近距离。装饰仅查与所属件的贴合"
    if material_readback:
        # Restrict the response to one unmodified topology, below the 12 MiB socket cap.
        import base64

        if material_readback is True:
            check(len(names) == 1, "区域求值只处理单个部件")
            part=names[0]
        else:
            part=material_readback
            check(type(part) is str and part in reads, "缺少求值部件")
        ob = assembly.parts[part]
        mesh = reads[part][0]
        v, tri = mesh["v"], mesh["f"]
        info = assembly.outputs[part].get("函数网格")
        compound = bool(info and info["类型"] == "直建")
        data = ob.evaluated_get(dg).data
        row, col = (array(data.attributes[k].data, "value", 1, "i").ravel() for k in ("纵环", "周向"))
        if outline:
            # Only outline measurement may include the two unlabelled cap centres.
            chart = assembly.outputs[part]
            check(not info and not ob.modifiers, "外形求值只接收未加厚普通放样")
            n = chart["每环点"]
            size = chart["环数"] * n
            check(
                len(v) - size in (0, 2) and (row[size:] == -1).all() and (col[size:] == -1).all(),
                "放样封口标记不符",
            )
        else:
            check(
                info and (compound or not info["封口"]) and not ob.modifiers,
                "区域求值请使用未加厚、无平封的函数面",
            )
            n, size = info["列数"], len(v)
        check(np.array_equal(row[:size] * n + col[:size], np.arange(size)), "求值材料点顺序改变")
        if compound or outline:
            # Carry Blender's native 32-bit coordinates plus the unit, leaving
            # room for 32-bit indices in the same bounded packet.
            check(len(v) <= 250000 and len(tri) <= 500000, "直建求值超过上限")
            result["原生单位mm"] = assembly.unit
            pairs = ((v / assembly.unit, "<f4"), (tri, "<u4"))
        else:
            check(len(v) <= 65536 and len(tri) <= 131072, "区域求值超过上限")
            pairs = ((v, "<f8"), (tri, "<u2"))
        result["材料求值"] = [
            base64.b64encode(points.astype(dtype).tobytes()).decode("ascii") for points, dtype in pairs
        ]
    if assembly.details:
        result["装饰贴合"] = contacts(assembly, dg, reads, warnings)
    return result


def measure_part(c, raw, mode):
    from morpheion_core.atelier import component
    from morpheion_core.depth import measure
    from morpheion_core.routes import depth_options, number

    options = depth_options(mode["深度"]) if "深度" in mode else {}
    name = component(raw, mode["部件"])["名称"]
    with separate(c, raw) as group:
        dg = c.evaluated_depsgraph_get()
        obj = group.parts[name]
        data = obj.evaluated_get(dg).data
        mesh = evaluated_mesh(data, group.unit)
        if "总览" in mode:
            from morpheion_core.continuity import overview
            from morpheion_core.routes import overview_options

            result = overview(mesh, overview_options(mode["总览"]))
            mapping = material_map(data, obj, group)
            for point in result["问题区"]:
                from morpheion_core.depth import nearest

                position, idx, _ = nearest(mesh, point["位置mm"])
                face = mesh["f"][idx]
                k = int(face[np.linalg.norm(mesh["v"][face] - position, axis=1).argmin()])
                material = mapping(k)
                point.update(层=material["层"], 材料点=material.get("定位"))
            result.update(对象=name, 几何指纹=geometry_key(group))
            return result
        t = number(mode["截面"], 0, 1e6, "截面")
        angle = number(mode["角度"], -3600, 3600, "角度")
        # Use the original chart coordinates on the evaluated outside, even with a Solidify modifier.
        meta = group.outputs[name]
        if "函数网格" in meta:
            i = function_mesh.locate(meta["函数网格"], t, angle)
        else:
            count, step = meta["每环点"], meta["每段分段"]
            check(t <= (meta["环数"] - 1) / step, "截面超出范围")
            row, col = int(t * step + 0.5), int(angle % 360 * count / 360 + 0.5) % count
            i = row * count + col
        x = np.array(obj.data.vertices[i].co) * group.unit
        candidates = np.flatnonzero(np.linalg.norm(mesh["v"] - x, axis=1) < 1e-4)
        mapping = material_map(data, obj, group)
        ids = [int(j) for j in candidates if mapping(j).get("点") == i and mapping(j).get("层") == "外面"]
        check(len(ids) == 1, "材料点无法在求值外面唯一定位")
        if "曲率" in mode:
            from morpheion_core.curvature import rebuild

            mesh["e"] = array(data.edges, "vertices", 2, "i")
            stats, _ = rebuild(mesh, dict(定位=ids[0], 半径=number(mode["曲率"], 0.05, 250, "半径")))
            stats.update(对象=name, 材料点=mapping(ids[0])["定位"])
            return stats
        ref = None
        if "参照" in options:
            other = options["参照"]
            check(name != other and other in group.parts, "参照需为组合中的另一主体")
            ref = evaluated_mesh(group.parts[other].evaluated_get(dg).data, group.unit)
        stats, _ = measure(mesh, dict(options, 定位=ids[0]), ref)
        stats.update(对象=name, 材料点=mapping(ids[0])["定位"])
        if ref is not None:
            stats["参照"]["对象"] = other
        return stats


def study(recipe, previous, mode, progress):
    from loft_payload import restore

    recipe, previous = restore(recipe), restore(previous)
    c = bpy.context
    if type(mode) is dict and set(mode) == {"量体"}:
        from measure_studio import confirm

        check(previous is None and bpy.app.background, "量体只在独立空后台复测")
        return confirm(c, recipe, mode["量体"], progress)
    if type(mode) is dict and set(mode) == {"骨权"}:
        from skin_studio import confirm

        check(previous is None and bpy.app.background, "骨权只在独立空后台复测")
        return confirm(c, recipe, mode["骨权"], progress)
    if type(mode) is dict and set(mode) == {"拓扑复查"}:
        from topology_studio import confirm

        check(previous is None and bpy.app.background, "拓扑复查只在独立后台使用")
        return confirm(c, recipe, mode["拓扑复查"], progress)
    if type(mode) is dict and set(mode) == {"视窗"}:
        from pose_studio import read_windows

        check(previous is None, "视窗逐个测量")
        return read_windows(c, recipe, mode["视窗"])
    if type(mode) is dict and set(mode) == {"动作试笔"}:
        from brush_motion import compare

        check(previous is None and bpy.app.background, "动作试笔只在独立后台使用")
        return compare(c, recipe, mode["动作试笔"], progress)
    if type(mode) is dict and set(mode) == {"动作"}:
        from pose_studio import check_action

        check(previous is None, "动作不收原稿")
        return check_action(c, recipe, mode["动作"], progress)
    if type(mode) is dict and set(mode) == {"组检"}:
        from morpheion_core.assembly_check import examples

        check(previous is None, "组检不收原稿")
        return examples(c, recipe, mode["组检"])
    if mode == "安装包动作":
        from plugin_test import compare_controls

        check(bpy.app.background and previous is None and c.mode == "OBJECT", "安装包动作只用于后台试片")
        return compare_controls(c, recipe)
    if mode == "安装包迁移复查":
        from review_studio import verify as verify_review

        check(bpy.app.background and previous is None and c.mode == "OBJECT", "安装包复查限独立后台")
        return verify_review(c, recipe)
    if mode == "安装包布线":
        from plugin_test import compare_topology

        check(bpy.app.background and c.mode == "OBJECT" and previous is None, "安装包布线只用于后台试片")
        return compare_topology(c, recipe)
    if mode == "安装包自适应":
        from plugin_test import compare_surface

        check(bpy.app.background and previous is None and c.mode == "OBJECT", "安装包自适应只用于后台试片")
        return dict(**compare_surface(c, recipe["配方"], adaptive=recipe["笔"]), 回位=True)
    if mode in ("安装包面检", "安装包试修"):
        from plugin_test import compare_surface

        check(
            bpy.app.background and c.mode == "OBJECT" and previous is None, "安装包对测仅用于后台独立试样"
        )
        return dict(**compare_surface(c, recipe, repair=mode == "安装包试修"), 回位=True)
    check(type(recipe) is dict and "求值头模" not in recipe, "需要独立配方")
    # Only the evaluated assembly decides whether a declared intersection is in bounds.
    original, reference = recipe, previous
    recipe, rules = split(recipe)
    previous, reference_rules = split(previous)
    if type(mode) is dict and set(mode) in (
        {"部件", "截面", "角度", "深度"},
        {"部件", "截面", "角度", "曲率"},
        {"部件", "总览"},
    ):
        check(bpy.app.background and c.mode == "OBJECT", "请在后台使用放样测深")
        before = snapshot(c)
        try:
            out = {"总览" if "总览" in mode else "测量": measure_part(c, recipe, mode), "回位": True}
            if previous is not None:
                out["原稿"] = measure_part(c, previous, mode)
            return out
        finally:
            check(snapshot(c) == before, "测深工具未回位")
    if type(mode) is dict and set(mode) in ({"机位", "图点"}, {"机位", "图点", "深度"}):
        check(bpy.app.background and c.mode == "OBJECT", "请在后台使用图点")
        before = snapshot(c)
        try:
            return dict(**pick_pixels(c, recipe, previous, mode), 回位=True)
        finally:
            check(snapshot(c) == before, "图点工具未回位")
    selected = None
    outline = mode == "轮廓求值"
    if outline:
        mode = "区域求值"
    if type(mode) is dict and set(mode)=={"连雕求值"}:
        selected=mode["连雕求值"]
        check(type(selected) is str and selected,"连雕求值需要非空部件名")
        mode="区域求值"
    closeup = None
    shade = None
    angles = None
    ev = fill = 0
    policy, sample_count = "hybrid", None
    quick, reference_mesh = None, None
    if type(mode) is dict and set(mode) == {"quick_preview"}:
        from fast_preview import loft_mesh, publish, settings
        quick = settings(**mode["quick_preview"])
        mode = "快览"
    if type(mode) is dict:
        from morpheion_core.routes import number, vec

        mode = mode.copy()
        policy = mode.pop("render_policy", "hybrid")
        sample_count = mode.pop("render_samples", None)
        check(policy in ("hybrid", "cpu") and (sample_count is None or
              (type(sample_count) is int and 1 <= sample_count <= 4096)), "无效的 Cycles 参数")
        check(
            set(mode) - {"补光"} == {"局部", "部件", "着色", "视角", "曝光"}
            and mode["着色"] in (None, "斑马", "原材", "灰模"),
            "机位参数有误",
        )
        ev = number(mode["曝光"], -4, 4, "曝光")
        fill = number(mode.get("补光", 0), 0, 2, "补光")
        check(not fill or mode["着色"] != "斑马", "反射条纹不接收漫反射补光")
        if mode["视角"] is not None:
            check(
                mode["局部"] is None and type(mode["视角"]) is list and 1 <= len(mode["视角"]) <= 4,
                "全件视角给 1–4 组 [偏航,仰角,可选画面逆时针转角]",
            )
            angles = [
                vec(pair, 3 if isinstance(pair, list) and len(pair) == 3 else 2, 360, "视角")
                for pair in mode["视角"]
            ]
        shade = mode["着色"]
        if mode["局部"] is not None:
            closeup = local_frame(recipe, mode["部件"], mode["局部"])
        mode = "出图"
    check(mode not in ("样件", "区域求值") or previous is None, "样件和区域求值不能附带原稿")
    check(
        bpy.app.background and c.mode == "OBJECT" and mode in ("回装", "出图", "样件", "区域求值", "快览"),
        "请在座舱后台回装放样",
    )
    before = snapshot(c)
    output = {}
    try:
        if previous is not None:
            with separate(c, previous, transient=mode == "回装") as prior:
                output["原稿"] = evaluate(c, prior, rules=reference_rules)
                if quick:
                    reference_mesh = loft_mesh(prior, reference)
        with separate(c, recipe, transient=mode in ("回装", "区域求值")) as current:
            result = evaluate(c, current, selected or mode == "区域求值", distances=selected is None,
                              outline=outline, rules=rules)
            output.update(result)
            if quick:
                output.update(publish(loft_mesh(current, original), reference_mesh, quick))
            elif mode == "出图":
                output.update(picture(current, original, reference, progress, closeup, shade, angles, ev,
                                      fill=fill, policy=policy, sample_count=sample_count))
            elif mode == "样件":
                if result["提示"] and any("函数网格" in x for x in current.outputs.values()):
                    output["未写样件"] = "函数件有待复核提示，请先处理接缝、修形或相交"
                else:
                    if rules:
                        from storage import canonical
                        current.scene["morpheion_allowed_intersections"] = canonical(original["allowed_intersections"])
                    output.update(save_study(current, original))
    finally:
        check(snapshot(c) == before, "放样清理后未能回位")
    return dict(**output, 回位=True)


def camera_light(scene, center, width, ratio, gray, light_span=None, fill=0):
    world = bpy.data.worlds.new("放样 · 环境")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs[0].default_value = (0.48, 0.52, 0.62, 1) if gray else (0.35, 0.33, 0.43, 1)
    bg.inputs[1].default_value = 0.44 if gray else 0.50
    camera = bpy.data.cameras.new("放样 · 等距相机")
    camera.type = "ORTHO"
    camera.ortho_scale = max(width, width / ratio)
    camera.clip_start = 0.0001
    camera.clip_end = max(100, width * 10)
    ob = bpy.data.objects.new(camera.name, camera)
    scene.collection.objects.link(ob)
    scene.camera = ob
    ob.location = Vector(center) + Vector((0, -3 * width, 0))
    ob.rotation_euler = (math.pi / 2, 0, 0)
    lights = []
    # A tight crop of a full head still needs the lights outside the head.
    width = light_span or width
    for pos, size, power, color, shape in [
        ((-0.55, -0.66, 0.74), 0.68, 70, (1, 0.88, 0.8), 1.3),
        ((0.64, -0.3, 0.25), 0.32, 32, (0.75, 0.82, 1), 2.3),
        ((-0.3, 0.44, 0.45), 0.5, 93, (0.83, 0.83, 1), 0.44),
        ((0.26, 0.48, -0.28), 0.4, 48, (1, 0.74, 0.54), 1.5),
    ]:
        light = bpy.data.lights.new("放样 · 条灯", "AREA")
        light.shape = "RECTANGLE"
        light.size = width * size
        light.size_y = light.size * shape
        light.energy = power * width**2 * (0.145 if gray else 0.52)
        light.color = color
        lamp = bpy.data.objects.new(light.name, light)
        scene.collection.objects.link(lamp)
        lamp.location = Vector(center) + Vector(pos) * width
        lamp.rotation_euler = (Vector(center) - lamp.location).to_track_quat("-Z", "Y").to_euler()
        lights.append(lamp)
    if fill:
        # A near-axis strip for inspecting a recess. It casts shadows like the
        # key and cannot turn a blocked line of sight into a visible surface.
        light = bpy.data.lights.new("放样 · 正面补光", "AREA")
        light.shape = "RECTANGLE"
        light.size = width * 0.66
        light.size_y = width * 0.27
        light.energy = width * width * 32 * fill
        light.color = (1.0, 0.94, 0.93)
        lamp = bpy.data.objects.new(light.name, light)
        scene.collection.objects.link(lamp)
        lamp.location = Vector(center) + Vector((0.045, -1.18, -0.12)) * width
        lamp.rotation_euler = (Vector(center) - lamp.location).to_track_quat("-Z", "Y").to_euler()
        lamp.visible_glossy = False
        lights.append(lamp)
    # Small reflected studio card for highly polished optical surfaces.
    # It does not illuminate the diffuse clay or change the geometry.
    if not gray and any(
        mat and mat.name.startswith("放样 · 眼白")
        for ob in scene.objects
        if ob.type == "MESH"
        for mat in ob.data.materials
    ):
        light = bpy.data.lights.new("放样 · 反射卡", "AREA")
        light.shape = "DISK"
        light.size = width * 0.097
        light.energy = width * width * 3.7
        light.color = (0.99, 0.978, 1.0)
        lamp = bpy.data.objects.new(light.name, light)
        scene.collection.objects.link(lamp)
        lamp.location = Vector(center) + Vector((-0.182, -1.3, 0.211)) * width
        lamp.rotation_euler = (Vector(center) - lamp.location).to_track_quat("-Z", "Y").to_euler()
        lamp.visible_diffuse = False
        lamp.visible_shadow = False
        lights.append(lamp)
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.engine = "CYCLES"
    scene.cycles.device = "GPU"
    scene.cycles.samples = 24 if gray else 48
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.seed = 248
    return world, [ob, *lights]


def clear_studio(scene, world, lights):
    scene.camera = None
    for ob in lights:
        reg = bpy.data.cameras if ob.type == "CAMERA" else bpy.data.lights
        block = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if not block.users:
            reg.remove(block)
    scene.world = None
    if not world.users:
        bpy.data.worlds.remove(world)


def bounds(group):
    rows = []
    for ob in group.parts.values():
        mat = np.asarray(ob.matrix_world)
        rows.append(array(ob.data.vertices, "co", 3) @ mat[:3, :3].T + mat[:3, 3])
    return np.vstack(rows)


def orientation(angles):
    from morpheion_core.routes import vec

    yaw, pitch, *roll = vec(
        angles, 3 if isinstance(angles, (list, tuple)) and len(angles) == 3 else 2, 360, "视角"
    )
    rotation = Matrix.Rotation(math.radians(pitch), 4, "X") @ Matrix.Rotation(math.radians(yaw), 4, "Z")
    if roll:
        rotation = Matrix.Rotation(math.radians(-roll[0]), 4, "Y") @ rotation
    return rotation


def local_frame(recipe, name, focus):
    from morpheion_core.atelier import probe
    from morpheion_core.routes import number

    if type(focus) is dict:
        from morpheion_core.routes import vec

        check(set(focus) == {"中心与视野", "观察角"}, "定窗需给固定中心、视野和观察角")
        x, y, z, w = vec(focus["中心与视野"], 4, 1e5, "中心与视野")
        width = number(w, 1, 1000, "视野")
        frame = orientation(focus["观察角"])
        frame.translation = -(frame.to_3x3() @ Vector((x, y, z))) / 1000
        return width / 1000, frame, dict(中心mm=[x, y, z], 观察角=focus["观察角"])
    check(type(focus) is list and len(focus) == 3, "局部给截面、角度和视野")
    t, angle, width = focus
    width = number(width, 1, 1000, "局部视野mm")
    info = probe(recipe, name, t, angle)
    outward = Vector(info["法线"]).normalized()
    x = Vector(info["截面轴"]).cross(outward)
    check(x.length > 0.01, "局部宽向退化，换附近的点")
    x.normalize()
    up = outward.cross(x).normalized()
    frame = Matrix((x, -outward, up)).to_4x4()
    frame.translation = -(frame.to_3x3() @ Vector(info["坐标mm"])) / 1000
    return width / 1000, frame, info


def display(group, previous, closeup, copies, angles):
    """Exactly the same camera, object matrices, lights and seed in each exposure."""
    groups = ([previous] if previous else []) + [group]
    angles = angles or ([(0, 0), (90, 0), (-39, 25)] if previous else [(16, 13), (118, -16), (-133, 28)])
    if closeup:
        across, frame, info = closeup
        ratio = 1.0
        matrices = [frame]
        meta = dict(局部=info)
    else:
        cloud = np.vstack([bounds(g) for g in groups])
        rotations = []
        for angle in angles:
            rot = orientation(angle)
            points = cloud @ np.asarray(rot.to_3x3()).T
            size = np.ptp(points, axis=0)
            mid = 0.5 * (points.min(0) + points.max(0))
            rotations.append((rot, mid, size))
        height = max(float(s[2]) for _, _, s in rotations)
        margins = max(height, max(s[0] for _, _, s in rotations)) * 0.095
        across = sum(float(s[0]) for _, _, s in rotations) + (len(angles) + 1) * margins
        ratio = across / (height + 2 * margins)
        left = -across * 0.5 + margins
        matrices = []
        for rot, mid, span in rotations:
            x = left + span[0] * 0.5
            left += span[0] + margins
            mat = rot.copy()
            mat.translation = Vector((x, 0, 0)) - Vector(mid)
            matrices.append(mat)
        meta = dict(角度=angles)
    meta["试样到机位"] = [np.array(m).tolist() for m in matrices]
    meta["几何"] = [geometry_key(g) for g in groups]
    sheets = []
    for assembly in groups:
        visible = assembly.objects.copy()
        for i, mat in enumerate(matrices):
            if i:
                mapping = {}
                for ob in assembly.objects:
                    dup = ob.copy()
                    copies.append(dup)
                    visible.append(dup)
                    mapping[ob] = dup
                    group.scene.collection.objects.link(dup)
                    if ob.parent:
                        dup.parent = mapping[ob.parent]
                    else:
                        dup.matrix_world = mat
            else:
                for ob in assembly.parts.values():
                    ob.matrix_world = mat
        sheets.append(visible)
    return float(across), float(ratio), meta, sheets


def save_pair(scene, parts, path, side_by_side):
    """Combine the two linear captures before applying the scene view transform once."""
    pixels = []
    for part in parts:
        frame = bpy.data.images.load(str(part), check_existing=False)
        try:
            w, h = frame.size
            buffer = np.empty(w * h * 4, dtype="f")
            frame.pixels.foreach_get(buffer)
            pixels.append(buffer.reshape(h, w, 4))
        finally:
            bpy.data.images.remove(frame)
    merged = np.hstack(pixels) if side_by_side else np.vstack(pixels[::-1])
    h, w = merged.shape[:2]
    target = bpy.data.images.new("放样 · 同机位", w, h, alpha=True, float_buffer=True)
    try:
        target.pixels.foreach_set(merged.ravel())
        target.update()
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_depth = "8"
        target.save_render(str(path), scene=scene)
    finally:
        bpy.data.images.remove(target)


def location(recipe, prior, mode):
    import session_client

    root = CACHE / "loft"
    root.mkdir(exist_ok=True)
    check(not root.is_symlink(), "放样输出目录不能是链接")
    key = digest([recipe, prior, mode, session_client.worker_key(), bpy.app.version_string])
    folder = root / key[:14]
    folder.mkdir(exist_ok=True)
    check(not folder.is_symlink(), "放样输出目录不能是链接")
    return folder, key


def stripe_material(group):
    """Surface-continuity aid: a tilted periodic field in reflected, world-space directions."""
    m = bpy.data.materials.new("放样 · 条纹反射")
    group.materials["斑马"] = m
    m.use_nodes = True
    nodes, join = m.node_tree.nodes, m.node_tree.links.new
    nodes.clear()
    coords = nodes.new("ShaderNodeTexCoord")
    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = (0.4, 0.09, 0.91)
    join(coords.outputs["Reflection"], dot.inputs[0])
    mul = nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = 29.0
    join(dot.outputs["Value"], mul.inputs[0])
    wave = nodes.new("ShaderNodeMath")
    wave.operation = "SINE"
    join(mul.outputs[0], wave.inputs[0])
    ramp = nodes.new("ShaderNodeValToRGB")
    a, b = ramp.color_ramp.elements
    a.color = (0.019, 0.026, 0.056, 1)
    b.color = (1.14, 1.21, 1.46, 1)
    b.position = 0.52
    join(wave.outputs[0], ramp.inputs["Fac"])
    emit = nodes.new("ShaderNodeEmission")
    join(ramp.outputs["Color"], emit.inputs["Color"])
    join(emit.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    return m


def picture(group, recipe, previous, progress, closeup, shade, angles, ev, head=False, fill=0,
            *, policy="hybrid", sample_count=None):
    from devices import devices

    scene = group.scene
    shade = shade or ("灰模" if previous is not None else "原材")
    gray = shade == "灰模"
    zebra = shade == "斑马"
    prior = Assembly(scene, render=True, gray=gray) if previous is not None else None
    copies = []
    lights = []
    folder, key = location(
        recipe,
        previous,
        dict(
            输出="出图",
            render_policy=policy, render_samples=sample_count,
            着色=shade,
            视角=angles,
            曝光=ev,
            补光=fill,
            局部=closeup and closeup[2],
            视野=closeup and closeup[0],
        ),
    )
    path = folder / ("head.png" if head else "aligned.png" if prior else "sample.png")
    status = path.with_suffix(".json")
    try:
        if prior:
            prior.populate(split(previous)[0])
        if gray:
            scene.view_layers[0].material_override = group.mat("灰模")
        if zebra:
            scene.view_layers[0].material_override = stripe_material(group)
        width, ratio, meta, sheets = display(group, prior, closeup, copies, angles)
        meta["着色"] = "反射斑马纹" if zebra else ("灰模" if gray else "配方材质")
        world, lights = camera_light(
            scene,
            (0, 0, 0),
            width,
            ratio,
            gray or zebra,
            0.31 if closeup and (head or "中心mm" in closeup[2]) else None,
            fill,
        )
        scene.view_settings.exposure = ev
        meta["曝光"] = ev
        meta["补光"] = fill
        if zebra:
            scene.cycles.samples = 12
            scene.cycles.use_denoising = False
        if sample_count is not None:
            scene.cycles.samples = sample_count
        render = scene.render
        render.resolution_percentage = 100
        render.resolution_x = (
            960 if closeup else min(1920 if gray or zebra else 2140, 2 * round(1420 * ratio / 2))
        )
        render.resolution_y = 2 * round(render.resolution_x / ratio / 2)
        check(min(render.resolution_x, render.resolution_y) >= 64, "长宽比过大，请拆件或使用局部机位")
        if closeup:
            extent = float(np.ptp(bounds(group), axis=0).max())
            scene.camera.location.y = -max(3 * extent, 3 * width, 0.1)
            scene.camera.data.clip_end = max(scene.camera.data.clip_end, 8 * extent)
        side = bool(prior and closeup)
        # Blender's ortho_scale is the longer image dimension with square pixels.
        meta.update(
            单片像素=[render.resolution_x, render.resolution_y],
            相距米=-scene.camera.location.y,
            每像素mm=1000 * scene.camera.data.ortho_scale / max(render.resolution_x, render.resolution_y),
        )
        camera = dict(
            **meta,
            顺序=("左原稿、右试形" if side else "上原稿、下试形") if prior else "试形",
            视野米=width,
            分辨率=[
                render.resolution_x * (2 if side else 1),
                render.resolution_y * (2 if prior and not side else 1),
            ],
        )
        with tempfile.TemporaryDirectory(dir=folder) as stage:
            png = Path(stage) / "sheet.png"
            render.image_settings.file_format = "OPEN_EXR" if prior else "PNG"
            render.image_settings.color_depth = "16" if prior else "8"
            record = dict(
                编号=key,
                机位=camera,
                逐次设备=[],
                render_policy=policy, render_samples=scene.cycles.samples,
                PID=os.getpid(),
                Blender=bpy.app.version_string,
                配方=recipe,
                原稿=previous,
                pixel_provenance="FITTED",
                来源=(
                    "F41 头部实际求值三角面，重算平滑法线，统一检测材质，Blender Cycles，无外层"
                    if head
                    else "独立参数网格、程序化材质与 Blender Cycles 渲染，无角色原画像素"
                ),
            )
            parts = []
            for index in range(len(sheets)):
                for k, objects in enumerate(sheets):
                    for ob in objects:
                        ob.hide_render = k != index
                dst = Path(stage) / f"take{index}.exr" if prior else png
                render.filepath = str(dst)
                active = devices(scene, policy)
                record["逐次设备"].append(dict(帧=index + 1, 设备=active))
                atomic(folder / "device.json", record)
                progress("Cycles", "头模测量" if head else "独立放样", index + 1, active)
                print("LOFT_CYCLES", index + 1, active, flush=True)
                check(
                    "FINISHED" in bpy.ops.render.render(scene=scene.name, write_still=True)
                    and dst.is_file(),
                    "放样渲染失败，已停止",
                )
                parts.append(dst)
            if prior:
                save_pair(scene, parts, png, side)
            record.update(sha256=sha(png), 设备=active)
            record["校验"] = digest(record)
            png.replace(path)
            atomic(status, record)
        brief = {k: v for k, v in camera.items() if k not in ("几何", "试样到机位", "相距米", "单片像素")}
        return dict(图片=str(path), 记录=str(status), 机位=brief, 设备=active,
                    render_policy=policy, render_samples=scene.cycles.samples)
    finally:
        scene.view_layers[0].material_override = None
        for ob in copies:
            bpy.data.objects.remove(ob, do_unlink=True)
        if lights:
            clear_studio(scene, world, lights)
        if prior:
            prior.clear()


def verify_library(path, group, sampler=None, reference=None):
    """Append just the generated scene, evaluate it, and dispose only the blocks imported here."""
    from morpheion_core.workbench import fingerprint

    c = bpy.context
    source, view = c.window.scene, c.window.view_layer
    tables = ("scenes", "objects", "curves", "meshes", "cameras", "lights", "worlds", "materials")
    before = {k: set(getattr(bpy.data, k)) for k in tables}
    keyset = set(bpy.data.shape_keys)

    def check_scene(scene):
        layer = scene.view_layers[0]
        check(layer and scene.camera and scene.camera.type == "CAMERA", "样件缺相机或视图层")
        c.view_layer.update()
        dg = c.evaluated_depsgraph_get()
        result = {}
        for ob in scene.objects:
            if not ob.get("部件"):
                continue
            data = ob.evaluated_get(dg).data
            check(ob["放样网格指纹"] == fingerprint(ob.data), "回读时放样指纹变化")
            check(
                all(child.get("放样网格指纹") == fingerprint(child.data) for child in ob.children),
                "回读装饰几何变化",
            )
            sig = hashlib.sha256(array(data.vertices, "co", 3))
            sig.update(array(data.loop_triangles, "vertices", 3, "i"))
            sig.update(array(data.uv_layers["放样展开"].uv, "vector", 2))
            if ob.data.shape_keys:
                check(ob.data.shape_keys.user == ob.data, "形态键未关联到样件主体")
            for child in sorted(ob.children, key=lambda x: x["装饰序"]):
                if ob.data.shape_keys:
                    child_key = child.data.shape_keys
                    check(
                        child_key.user == child.data
                        and child_key.animation_data.drivers[0].driver.variables[0].targets[0].id
                        == ob.data,
                        "挂件驱动未关联到样件主体",
                    )
                ev = child.evaluated_get(dg)
                m = ev.to_mesh()
                try:
                    sig.update(array(m.vertices, "co", 3))
                finally:
                    ev.to_mesh_clear()
            result[ob["部件"]] = dict(
                求值点=len(data.vertices),
                UV面角=len(data.loops),
                挂件=len(ob.children),
                含修前键=bool(ob.data.shape_keys),
                求值摘要=sig.hexdigest(),
            )
        return result

    def variants(scene):
        if sampler is not None:
            return sampler(scene)
        final = check_scene(scene)
        keys = [
            o.data.shape_keys.key_blocks["修前"]
            for o in scene.objects
            if o.get("部件") and o.data.shape_keys
        ]
        if keys:
            try:
                for key in keys:
                    key.value = 1
                old = check_scene(scene)
                for name, part in final.items():
                    part["修前求值摘要"] = old[name]["求值摘要"]
            finally:
                for key in keys:
                    key.value = 0
                c.view_layer.update()
        return final

    expected = variants(source) if reference is None else reference
    try:
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            check(
                set(src.objects) == set(o.name for o in source.objects)
                and src.scenes == [source.name]
                and not src.armatures
                and not src.actions
                and not src.texts
                and not src.images,
                "输出含意外数据或缺少局部网格",
            )
            dst.scenes = [source.name]
        loaded = dst.scenes[0]
        check(
            loaded not in before["scenes"] and not set(loaded.objects) & before["objects"],
            "回读引用了原场景",
        )
        c.window.scene = loaded
        actual = variants(loaded)
        check(expected and expected == actual, "样件回读与导出前不一致")
        return actual
    finally:
        c.window.scene = source
        c.window.view_layer = view
        for k in tables:
            reg = getattr(bpy.data, k)
            for block in set(reg) - before[k]:
                reg.remove(block, do_unlink=True)
        check(set(bpy.data.shape_keys) == keyset, "回读后未释放形态键")


def save_study(group, recipe, sampler=None, reference=None, fill=0):
    """Export only the standalone scene to a private, versioned location. Do not save the open file."""
    scene = group.scene
    folder, key = location(recipe, None, dict(样件=True, 补光=fill))
    path = folder / "sample.blend"
    status = folder / "sample.json"
    check(not path.is_symlink() and not status.is_symlink(), "样件路径不能是链接")
    exists = path.exists()
    if exists:
        from morpheion_core import json_io as json

        check(
            not path.is_symlink() and not status.is_symlink() and status.is_file(),
            "已有样件缺少有效记录，请另存手工作品",
        )
        info = json.loads(status.read_text())
        check(info["编号"] == key and info["sha256"] == sha(path), "已手工编辑，保留现有样件")
        if sampler is None:
            return dict(样件=str(path), 复用=True, 记录=str(status), 回读=info["回读"])
    first = scene.view_layers[0].objects.active if sampler else next(iter(group.parts.values()))
    first.select_set(True)
    scene.view_layers[0].objects.active = first
    points = bounds(group)
    center = (points.min(0) + points.max(0)) / 2
    span = max(np.ptp(points, axis=0)) * 1.3
    world, lights = camera_light(scene, center, float(span), 1, False, fill=fill)
    try:
        scene.render.resolution_x = 1200
        scene.render.resolution_y = 1200
        if sampler is not None:
            scene.view_settings.exposure = -0.5
            scene.render.resolution_y = 1800
        check(set(scene.objects) == set(group.objects + lights), "样件有意外场景引用")
        if exists:
            verified = verify_library(path, group, sampler, reference)
            return dict(样件=str(path), 复用=True, 记录=str(status), 回读=verified)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            name = Path(tmp) / "loft.blend"
            bpy.data.libraries.write(str(name), {scene}, fake_user=True, compress=True)
            verified = verify_library(name, group, sampler, reference)
            info = dict(
                编号=key,
                配方=recipe,
                对象=sorted(o.name for o in scene.objects),
                补光=fill,
                回读=verified,
                sha256=sha(name),
                Blender=bpy.app.version_string,
            )
            name.replace(path)
            atomic(status, info)
        return dict(样件=str(path), 复用=False, 记录=str(status), 回读=verified)
    finally:
        clear_studio(scene, world, lights)
