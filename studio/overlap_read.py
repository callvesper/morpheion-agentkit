"""Compare a mounted surface to an independently rebuilt swatch. No saves in either input."""

from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.live import array
from storage import canonical
from overlap_plot import plot
from overlap_section import coords, cuts, measures
import overlap_guard


def indices(path, n, m):
    if path is None:
        check(n == m, "同序模式要求两边点数相同。局部比较请给出点号文件")
        return np.arange(n), np.arange(m)
    with np.load(path, allow_pickle=False) as data:
        ids = [data[k] for k in ("装配", "试片")]
    for a, size in zip(ids, (n, m)):
        check(
            a.ndim == 1
            and np.issubdtype(a.dtype, np.integer)
            and len(a) > 0
            and a.min() >= 0
            and a.max() < size
            and len(np.unique(a)) == len(a),
            "点号必须是一维、不重号、不越界的整数列",
        )
    check(len(ids[0]) == len(ids[1]), "装配与试片的点号未配对")
    return ids


def sample(dg, rig, body, ix):
    ob = body.evaluated_get(dg)
    mesh = ob.data
    check(
        len(mesh.vertices) == len(body.data.vertices),
        "修改器改变了点数，不能按同号点核对",
    )
    v = array(mesh.vertices, "co", 3)[ix].astype(float)
    m = np.linalg.solve(
        np.asarray(rig.evaluated_get(dg).matrix_world), np.asarray(ob.matrix_world)
    )
    p = 1000.0 * (v @ m[:3, :3].T + m[:3, 3])
    check(np.isfinite(p).all(), "求值含非有限点")
    return p


def mesh_faces(dg, body, ids):
    """Only include fully mapped triangles. Keep actual tessellation on each mesh."""
    mesh = body.evaluated_get(dg).data
    faces = array(mesh.loop_triangles, "vertices", 3, "i")
    index = np.full(len(mesh.vertices), -1, dtype=int)
    index[ids] = np.arange(len(ids))
    mapped = index[faces]
    return mapped[(mapped >= 0).all(1)]


def compare_cuts(data, folder, number, pose, regions, rig, assembled, source):
    rendered = []
    requests = data.get("外缘", [])
    info = {}
    for tag, (v, f) in zip(["完整装配", "独立试片"], [assembled, source]):
        check(len(f) > 0, "剖面比较需要至少一个全点映射的三角面")
        panels = []
        for r in regions:
            axes = coords(rig.pose.bones[r["骨"]], r)
            panels.append(cuts(v, f, r, axes))
        rendered.append(panels)
        info[tag] = dict(
            参与三角面=len(f),
            交点数=[[len(p) for _, p in row] for row in panels],
            外缘=measures(regions, panels, requests),
        )
    if data.get("输出剖面"):
        label = data.get("剖面标题", data["目标"])
        plot(
            folder,
            number,
            regions,
            rendered[0],
            heading=label,
            pose=pose,
            reference=rendered[1],
        )
    return info


def replay(spec, swatch, folder):
    data = json.loads(spec.read_text())
    recipe_file = spec.parent / data["配方"]
    recipe = json.loads(recipe_file.read_text())
    limit = float(data.get("容差mm", 0.001))
    check(np.isfinite(limit) and limit >= 0, "需要非负毫米容差")
    target = (spec.parent / data["装配"]).resolve()
    bpy.ops.wm.open_mainfile(filepath=str(target), load_ui=False, use_scripts=False)
    c = bpy.context
    scene = c.scene
    t = data.get("基准帧", 1)
    check(type(t) in (int, float) and np.isfinite(t), "基准帧必须是有限帧号")
    scene.frame_set(int(np.floor(t)), subframe=t % 1)
    check(abs(scene.frame_current_final - t) < 1e-5, "基准帧超界或发生了时间重映射")
    ctrl = scene.objects[data["控制"]]
    dest = scene.objects[data["目标"]]
    check(dest.type == "MESH", "装配目标须为网格")
    tail = data.get("隔离后置", [])
    check(
        isinstance(tail, list) and all(isinstance(k, str) and k for k in tail),
        "隔离后置需要末尾修改器的有序名称列表",
    )
    layers = list(dest.modifiers)[-len(tail) :] if tail else []
    check(
        [o.name for o in layers] == tail and all(o.show_viewport for o in layers),
        "仅可隔离目标网格末尾连续、已启用的修改器",
    )
    if ctrl.animation_data:
        # Freeze unrelated channels at the base frame in this disposable process.
        ctrl.animation_data.action = None
        ctrl.animation_data.use_nla = False
    with bpy.data.libraries.load(str(swatch), link=False) as (_, imports):
        imports.objects = ["搭盖控制", "搭盖试件"]
    rig, source = imports.objects
    for o in imports.objects:
        scene.collection.objects.link(o)
    check(
        source.find_armature() == rig and rig != ctrl and source != dest,
        "试片没有独立的求值链",
    )
    c.view_layer.update()
    target_ids, source_ids = indices(
        spec.parent / data["点号"] if "点号" in data else None,
        len(dest.data.vertices),
        len(source.data.vertices),
    )
    with np.load(recipe_file.parent / recipe["数据"], allow_pickle=False) as archive:
        groups = overlap_guard.zones(recipe, archive, len(source.data.vertices), source_ids)
        separate = overlap_guard.materials(recipe, archive, len(source.data.vertices), source_ids)
    names = {b["控制"] for b in recipe["骨"] if "控制" in b}
    check(
        names and names <= set(ctrl.keys()) and names <= set(rig.keys()),
        "装配缺少原配方的角度控制",
    )
    rows = []
    initial = None
    excursion = np.zeros(len(source_ids))
    for number, pose in enumerate(recipe["姿势"], 1):
        for r in (ctrl, rig):
            for name in names:
                r[name] = float(pose.get(name, 0.0))
            r.update_tag()
        c.view_layer.update()
        dg = c.evaluated_depsgraph_get()
        for r in (rig, ctrl):
            evaluated = r.evaluated_get(dg)
            check(
                all(abs(evaluated[k] - pose.get(k, 0.0)) < 0.0001 for k in names),
                "控制角被其他驱动覆盖",
            )
        final = sample(dg, ctrl, dest, target_ids)
        b = sample(dg, rig, source, source_ids)
        a = final
        extra = {}
        if layers:
            # Measure both states, including the full output before isolation.
            try:
                for mod in layers:
                    mod.show_viewport = False
                c.view_layer.update()
                a = sample(c.evaluated_depsgraph_get(), ctrl, dest, target_ids)
            finally:
                for mod in layers:
                    mod.show_viewport = True
                c.view_layer.update()
            after = sample(c.evaluated_depsgraph_get(), ctrl, dest, target_ids)
            check(np.max(np.abs(after - final)) < 1e-5, "恢复后置层时目标求值变化")
            delta = np.linalg.norm(final - a, axis=1)
            extra = dict(
                含后置峰差mm=float(np.linalg.norm(final - b, axis=1).max()),
                后置改动点=int(np.sum(delta > limit)),
                后置峰移mm=float(delta.max()),
            )
        profile = data.get("输出剖面") or data.get("外缘")
        if profile or groups or separate:
            dg = c.evaluated_depsgraph_get()
            ta = mesh_faces(dg, dest, target_ids)
            tb = mesh_faces(dg, source, source_ids)
        if groups:
            extra["折角"] = {
                "完整装配": overlap_guard.folds(final, ta, groups, target_ids),
                "独立试片": overlap_guard.folds(b, tb, groups, source_ids),
            }
        if separate:
            extra["分离核查"] = {
                "完整装配": overlap_guard.separated(final, ta, separate, target_ids),
                "独立试片": overlap_guard.separated(b, tb, separate, source_ids),
            }
        if profile:
            extra["纵剖"] = compare_cuts(
                data, folder, number, pose, recipe["区域"], rig, (final, ta), (b, tb)
            )
        if initial is None:
            initial = b
        excursion = np.maximum(excursion, np.linalg.norm(b - initial, axis=1))
        err = np.linalg.norm(a - b, axis=1)
        k = int(err.argmax())
        rows.append(
            dict(
                控制=pose,
                峰差mm=float(err[k]),
                均方根mm=float(np.sqrt(np.mean(err**2))),
                超差点=int((err > limit).sum()),
                峰值点号=[int(target_ids[k]), int(source_ids[k])],
                **extra,
            )
        )
    if "外缘基准姿" in data:
        check(data.get("外缘"), "外缘基准姿须与外缘一起使用")
        for name in ("完整装配", "独立试片"):
            overlap_guard.excursion(data, [row["纵剖"][name] for row in rows])
    moving = int((excursion > limit).sum())
    peak = max(r["峰差mm"] for r in rows)
    if data.get("输出剖面"):
        (folder / "STATIC_ACCEPTANCE_STATUS.json").write_text(
            canonical(
                dict(
                    pixel_provenance="FITTED",
                    来源="完整装配与独立试片的求值三角面，仅含点号覆盖的整面",
                )
            )
        )
    full = max(r.get("含后置峰差mm", r["峰差mm"]) for r in rows)
    return dict(
        基准帧=t,
        比较层="隔离指定后置后的表面" if tail else "完整表面",
        隔离后置=tail,
        完整表面峰差mm=full,
        完整表面同形=full <= limit and moving > 0,
        姿势数=len(rows),
        核对点=len(source_ids),
        活动点=moving,
        试片相对首姿最大位移mm=float(excursion.max()),
        容差mm=limit,
        峰差mm=peak,
        超差姿势数=sum(r["超差点"] > 0 for r in rows),
        通过=peak <= limit and moving > 0,
        逐姿=rows,
    )


if __name__ == "__main__":
    spec, swatch, output = map(Path, sys.argv[-3:])
    output.write_text(canonical(replay(spec, swatch, output.parent)))
