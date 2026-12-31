"""Isolated, temporary Blender readback of screened displacements. Never save the loaded file."""

import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import bpy
from figure_capture import frame
from figure_io import read, save, keys, label, number
from fit_native import open_mesh, set_strength
from morpheion_agentkit.live import array, tree
from morpheion_agentkit.core import check
from morpheion_agentkit.continuity import intersection_segment
from local_capture import positions, topology
from rank_infer import evaluate, gauges, gate, locality
from rank_geometry import norm
from storage import sha


def state(mesh, spec):
    c, ob, scale, _ = mesh
    frame(c, spec["时刻"])
    for row in spec.get("属性", []):
        keys(row, "对象 属性 值")
        obj = c.scene.objects[label(row["对象"])]
        name = label(row["属性"])
        check(type(obj.get(name)) is float and number(row["值"]), "控制必须是现有浮点属性")
        obj[name] = float(row["值"])
        obj.update_tag()
    c.view_layer.update()
    ev = ob.evaluated_get(c.evaluated_depsgraph_get())
    return c, ob, scale, topology(ev.data)


def contacts(mesh, v, ids):
    c, ob, _, _ = mesh
    m = ob.evaluated_get(c.evaluated_depsgraph_get()).data
    f = array(m.loop_triangles, "vertices", 3, "i")
    polys = array(m.loop_triangles, "polygon_index", 1, "i").ravel()
    changed = np.zeros(len(v), bool)
    changed[ids] = True
    affected = np.flatnonzero(changed[f].any(1))
    tri = v[np.unique(f[affected])]
    # Bounding-box culling is exact for intersection with any affected triangle.
    pool = np.ones(len(f), bool)
    for col in range(3):
        x = v[:, col]
        pool &= ~((x[f] < tri[:, col].min() - 1e-6).all(1) | (x[f] > tri[:, col].max() + 1e-6).all(1))
    possible = np.flatnonzero(pool)

    def local_tree(idx):
        part, ix = np.unique(f[idx], return_inverse=True)
        return tree({"v": v[part], "f": ix.reshape(-1, 3)})

    a, b = local_tree(affected), local_tree(possible)
    hits = set()
    for x, y in a.overlap(b):
        i, j = affected[x], possible[y]
        if polys[i] == polys[j] or len(set(f[i]) & set(f[j])) >= 2:
            continue
        if intersection_segment(v[f[i]], v[f[j]]) is not None:
            hits.add(tuple(sorted((int(polys[i]), int(polys[j])))))
    return hits


class Trial:
    def __init__(self, mesh, source):
        self.mesh = mesh
        c, ob, scale, _ = mesh
        self.base = positions(*mesh)
        self.ids = source["ids"] if "ids" in source else np.arange(len(source["v"]))
        check(
            self.ids.shape == (len(source["v"]),)
            and self.ids.dtype.kind in "iu"
            and self.ids.min() >= 0
            and self.ids.max() < len(self.base)
            and len(np.unique(self.ids)) == len(self.ids),
            "点号映射无效",
        )
        check(
            np.max(norm(self.base[self.ids] - source["v"])) <= 1e-5, "求值坐标与输入不一致，请重新取样"
        )
        ev = ob.evaluated_get(c.evaluated_depsgraph_get())
        self.inv = np.linalg.inv(np.array(ev.matrix_world)[:3, :3])
        # A submitted face must refer to a real evaluated triangle with the same winding.
        actual = array(ev.data.loop_triangles, "vertices", 3, "i")

        def codes(f):
            f = f.astype(np.int64)
            ix = (np.argmin(f, axis=1)[:, None] + np.arange(3)) % 3
            i, j, k = np.take_along_axis(f, ix, 1).T
            return (i * len(self.base) + j) * len(self.base) + k

        check(np.isin(codes(self.ids[source["f"]]), codes(actual)).all(), "输入面与求值网格不一致")
        self.had_keys = ob.data.shape_keys is not None
        if not self.had_keys:
            ob.shape_key_add(name="Basis", from_mix=False)
        self.key = ob.shape_key_add(name="morpheion-agentkit.Check", from_mix=False)
        self.key.value = 0.0
        self.basis = array(ob.data.shape_keys.reference_key.data, "co", 3).astype(float)
        self.key.relative_key = ob.data.shape_keys.reference_key
        self.obj = ob

    def close(self):
        self.obj.shape_key_remove(self.key)
        if not self.had_keys:
            self.obj.shape_key_clear()
        self.mesh[0].view_layer.update()
        check(np.array_equal(positions(*self.mesh), self.base), "移除临时键后未复原")

    def apply(self, patch, delta, goal, limit, fixed, before_hits):
        start = perf_counter()
        ids = self.ids[patch.ids]
        c, ob, scale, _ = self.mesh
        co = self.basis.copy()
        co[ids] += delta @ self.inv.T / scale
        self.key.data.foreach_set("co", co.astype("f").ravel())
        ob.data.update()
        try:
            set_strength(c, self.key, 1.0)
            after = positions(*self.mesh)
            diff = norm(after - self.base)
            outer = np.ones(len(self.base), bool)
            outer[ids[patch.active]] = False
            peak = float(diff.max())
            outside = float(diff[outer].max(initial=0.0))
            added = contacts(self.mesh, after, ids[patch.active]) - before_hits
            current = after[ids]
            obs = self.base[ids]
            _, _, _, issues = evaluate(patch, np.stack([obs, current]), limit, fixed)
            target = gauges(patch, current)
            reasons = issues[1] + gate(gauges(patch, obs), target, goal)
            if outside > 1e-5:
                reasons.append("区外响应")
            if added:
                reasons.append("新自交")
            if peak < 0.001:
                reasons.append("响应不足")
            data = dict(
                核心与邻圈度=target.tolist(),
                拦截=reasons,
                新增自交=len(added),
                最大位移mm=peak,
                区外峰值mm=outside,
                回读偏差mm=float(norm(current - obs - delta).max()),
            )
        finally:
            set_strength(c, self.key, 0.0)
            check(np.array_equal(self.base, positions(*self.mesh)), "关闭临时键后未复原")
        data.update(撤回一致=True, 秒=perf_counter() - start)
        return data, current


def verify(mesh, t, source, sites, folder):
    trial = Trial(mesh, source)
    try:
        for site in sites:
            site["回装"] = []
            if not site["复验顺序"]:
                continue
            p = folder / site["数据"]
            check(sha(p) == site["摘要"], "局部数据变化")
            with np.load(p, allow_pickle=False) as z:
                ids = z["ids"]
                # Rebuild on the original input: the outer ring of a cropped patch is artificial.
                graph, lookup = locality(source["v"], source["f"], [site["中心点"]])
                patch = graph.crop(
                    int(np.searchsorted(lookup, site["中心点"]))
                    if lookup is not None
                    else site["中心点"]
                )
                if lookup is not None:
                    patch.ids = lookup[patch.ids]
                check(np.array_equal(patch.ids, ids), "部位映射变化")
                hits = contacts(mesh, trial.base, trial.ids[ids[patch.active]])
                for j in site["复验顺序"]:
                    delta = z["delta"][z["order"].tolist().index(j)]
                    report, current = trial.apply(
                        patch, delta, t["法线目标"], t["限移"], t.get("保护点", []), hits
                    )
                    site["回装"].append(dict(编号=j, **report))
                    if not report["拦截"]:
                        site["复验通过"] = j
                        result = p.with_name(p.stem + "-evaluated.npz")
                        np.savez(
                            result,
                            ids=trial.ids[ids],
                            v=current,
                            f=patch.f,
                            original=trial.base[trial.ids[ids]],
                        )
                        site.update(实测=result.name, 实测摘要=sha(result))
                        break
    finally:
        trial.close()


def run(path, folder):
    check(bpy.app.background and not bpy.data.filepath, "要求无档启动")
    cfg = read(path)
    pending = read(folder / "pending.json")
    previous = None
    for t, row in zip(cfg["任务"], pending, strict=True):
        spec = t["回装"]
        keys(spec, "装配 装配摘要 网格 场景 时刻 属性")
        assembly = (path.parent / spec["装配"]).resolve()
        check(assembly.suffix.lower() == ".blend" and sha(assembly) == spec["装配摘要"], "装配摘要不符")
        signature = (assembly, spec["网格"], spec.get("场景"))
        if signature != previous:
            mesh = open_mesh(assembly, spec)
            previous = signature
        c = mesh[0]
        # Restore property overrides between tasks sharing a single open file.
        original = [
            (c.scene.objects[a["对象"]], a["属性"], c.scene.objects[a["对象"]][a["属性"]])
            for a in spec.get("属性", [])
        ]
        try:
            current = state(mesh, spec)
            source = path.parent / t["数据"]
            check(sha(source) == t["摘要"], "输入变化")
            with np.load(source, allow_pickle=False) as z:
                verify(current, t, dict(z), row["中心"], folder)
        finally:
            for ob, k, v in original:
                ob[k] = v
                ob.update_tag()
            c.view_layer.update()
        check(sha(assembly) == spec["装配摘要"], "装配发生变化")
    save(folder / "checked.json", pending)


if __name__ == "__main__":
    run(*(Path(n) for n in sys.argv[-2:]))
