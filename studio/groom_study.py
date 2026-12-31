"""Crossed ribbons, real guide points, protected strands, recovery and cold-open verification."""

import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import inventory, reject
from paint_study import module
from storage import canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def checked(row):
        check(
            row["输入"] == digest(doc)
            and row["原相穿"] > 0
            and row["现相穿"] == 0
            and row["读回峰差mm"] < 0.0001
            and row["原遮挡"] > 0
            and row["现遮挡"] == 0
            and row["固定根点"] == 80
            and row["试算复原"]
            and row["撤回一致"]
            and row["格架"]["时刻"] == 9
            and row["失败恢复"]
            and len(row["拦截"]) >= 10,
            "梳理样本变化",
        )

    result = export_study("梳理", doc, __file__, checked)
    seed = Path(result["工程"]).parent / "panel.blend"
    check(not seed.is_symlink() and sha(seed) == result["冷开"]["原件sha256"], "试片输入改变")
    return dict(result, 原片=str(seed))


def points(c, o):
    from morpheion_core.live import array

    hidden = o.hide_get()
    try:
        if hidden:
            o.hide_set(False)
        c.view_layer.update()
        a = o.evaluated_get(c.evaluated_depsgraph_get())
        if o.type == "MESH":
            return array(a.data.vertices, "co", 3).astype(float)
        m = a.to_mesh()
        try:
            return array(m.vertices, "co", 3).astype(float)
        finally:
            a.to_mesh_clear()
    finally:
        if hidden:
            o.hide_set(True)


def set_up(c, gs, objects, plan):
    unit = c.scene.unit_settings.scale_length * 1000.0
    if plan.paths:
        specs = [gs.source(o, o[gs.lock_mesh.GUIDE], unit)[1] for o in objects]
        plan.bind([l for ls in specs for l in ls])


def distances(c, gs, objects, plan):
    set_up(c, gs, objects, plan)
    worst = 0.0
    for o in objects:
        unit = c.scene.unit_settings.scale_length * 1000.0
        guide = o[gs.lock_mesh.GUIDE]
        spec, _, mesh, source = gs.source(o, guide, unit)
        for obj, x, lookup in zip((o, guide), (mesh, source), gs.layout(spec), strict=True):
            pred, _ = plan.offsets(lookup, x.astype(float) * unit)
            rebuilt = points(c, obj)
            check(
                rebuilt.shape == x.shape
                and np.array_equal(x[(pred == 0.0).all(1)], rebuilt[(pred == 0.0).all(1)]),
                "未选区、根段或零补量点变化",
            )
            error = float(abs((rebuilt - x) * unit - pred).max())
            worst = max(worst, error)
    return worst


def contact(c, kit, obs):
    sample = module(kit, "groom_case")
    support = c.scene.objects[sample.BACK]
    nodes = {ob.name: ob for ob in [*obs, support]}
    rec = module(kit, "contact_scene").native(c, nodes, dict(时段=[[1, 1, 1]], 关注=[support.name]))
    return rec.inspect()["统计"]


def protected(c, gs, obs, spec):
    issues = []

    def blocked(recipe):
        issues.append(reject(lambda: gs.evaluate(c, obs, recipe, install=True)))

    blocked(dict(spec, 限移mm=1.0))
    blocked(dict(spec, 强度=0.03))
    blocked(dict(spec, 主伸缩范围=[0.99, 1.01]))
    row = deepcopy(spec)
    if "沿束" in row["组"][0]:
        row["组"][0]["沿束"][1][1] = 1.0
        blocked(row)
        row = deepcopy(spec)
        row["组"][0]["随束半径mm"] = 0.1
        blocked(row)
        row = deepcopy(spec)
        row["组"][0]["对位"] = {"金线": [[0, 1], [1, 0]]}
    else:
        row["组"][0]["位移mm"][-1][-1] = 1.0
    blocked(row)
    row = deepcopy(spec)
    row["层次"][0]["命中下限"] = 1000
    blocked(row)
    issues.append(reject(lambda: gs.evaluate(c, obs[:-1], spec)))
    issues.append(reject(lambda: gs.evaluate(c, obs, spec, expected="过期")))
    issues.append(reject(lambda: gs.evaluate(c, obs, spec, install=True, validator=lambda *_: False)))
    o = obs[0]
    guide = o[gs.lock_mesh.GUIDE]
    t = guide.data.splines[0].points[5]
    x = t.co.copy()
    t.co.z += 0.001
    blocked(spec)
    t.co = x
    pt = o.data.vertices[250]
    v = pt.co.copy()
    pt.co.x += 0.001
    check(not gs.diagnose(c, [o])["分层"][o.name]["可试算"], "未识别手改")
    blocked(spec)
    o.data.vertices[250].co = v
    o.data.update()
    c.view_layer.update()
    before = inventory()
    saved = gs.drive.create

    def interrupt(obj, change):
        if obj == obs[-1]:
            raise ValueError("模拟中段失败")
        return saved(obj, change)

    with patch.object(gs.drive, "create", interrupt):
        blocked(spec)
    check("模拟中段失败" in issues[-1], "未到达中段回退检查")
    check(before == inventory() and all(gs.ATTR not in obj for obj in obs), "未清理失败尝试")
    return issues


def creation(c, kit, doc, model):
    import bpy

    sample = module(kit, "groom_case")
    gs = module(kit, "groom_scene")
    obs = sample.build(c)
    spec = doc["配方"]
    before = contact(c, kit, obs)
    check(before["严格相穿对"] > 0, "初始状态缺少相穿")
    seed = model.parent / "panel.blend"
    check(
        not seed.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(seed), copy=True, compress=True),
        "原试片写出失败",
    )
    base = inventory()
    issues = protected(c, gs, obs, spec)
    report = gs.diagnose(c, obs, spec["层次"])
    check(all(row["可试算"] and row["截面峰值"] for row in report["分层"].values()), "原片诊断不符")
    r = gs.evaluate(c, obs, spec)
    check(report["遮挡"] == r["梳理前"], "只读遮挡与试算不同")
    check(inventory() == base and contact(c, kit, obs) == before, "试算未恢复")
    obj = c.scene.objects[sample.BACK]
    obj.location.y += 0.0002
    issues.append(reject(lambda: gs.evaluate(c, obs, spec, expected=r["批次"], install=True)))
    obj.location.y = 0.0
    c.view_layer.update()
    a = gs.evaluate(c, obs, spec, install=True, expected=r["批次"])
    check(a == dict(r, 写入=True) and contact(c, kit, obs)["通过"], "原生变形与试算不同")
    c.scene["梳理实测"] = canonical(dict(记录=a, 原状=before, 原件sha256=sha(seed), 拦截=issues))
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "梳理工程未写出",
    )


def cage(c, kit, objects, spec):
    gs = module(kit, "groom_scene")
    grid = module(kit, "flow_grid").Grid([-75.0, -40.0, -225.0], [75.0, 40.0, 25.0], [4, 4, 6])
    points0 = grid.rest
    q = points0.copy()
    q[:, 0] += 0.27 * q[:, 1] + 5.0 * np.cos(q[:, 2] * 0.02)
    q[:, 1] += 4.0 * np.sin(q[:, 2] * 0.032)
    frames = [points0, q, points0]
    whole = [item for ob in objects for item in (ob, ob[gs.lock_mesh.GUIDE])]
    module(kit, "grid_mesh").install(c, grid, frames, whole, "横摇")
    plan = gs.Plan(spec)
    set_up(c, gs, objects, plan)
    source = []
    for o in objects:
        guide = o[gs.lock_mesh.GUIDE]
        raw, _, body, control = gs.source(o, guide, 1000.0)
        for part, rows in zip((body, control), gs.layout(raw), strict=True):
            p = part.astype(float) * 1000.0
            d, _ = plan.offsets(rows, p)
            source.append((grid.weights(p), grid.weights(p + d)))
    worst = 0.0
    tms = np.linspace(1.0, 3.0, 9)
    c.scene.frame_set(1)
    gs.evaluate(c, objects, spec, install=True)
    for installed in (True, False):
        if not installed:
            gs.revoke(c, objects[-1])
        for t in tms:
            c.scene.frame_set(int(t), subframe=float(t - int(t)))
            w = 1.0 - abs(t - 2.0)
            controls = points0 + w * (q - points0)
            for obj, refs in zip(whole, source, strict=True):
                check(
                    [m.type for m in obj.modifiers] == (["NODES", "LATTICE"] if installed else ["LATTICE"]),
                    "修改器顺序错误",
                )
                pred = grid.at(controls, refs[int(installed)])
                actual = points(c, obj) * 1000.0
                worst = max(worst, float(abs(pred - actual).max()))
    check(worst < 0.00015, "带格架实测漂移 " + str(worst))
    return dict(时刻=len(tms), 装入与撤回峰差mm=worst)


def cold(c, kit, doc, model):
    gs = module(kit, "groom_scene")
    info = json.loads(c.scene["梳理实测"])
    obs = [c.scene.objects[k] for k in doc["对象"]]
    proof = info["记录"]
    check(
        gs.verify(c, obs[0]) == {k: v for k, v in proof.items() if k != "写入"}
        and gs.inspect(c, obs[-1]) == proof["梳理后"],
        "冷开表或遮挡不符",
    )
    flow = gs.Plan(doc["配方"])
    error = distances(c, gs, obs, flow)
    check(error < 0.0001, "引导或网格求值超差")
    actual = contact(c, kit, obs)
    check(actual["通过"], "冷开仍有相交")
    first = obs[0]
    guide = first[gs.lock_mesh.GUIDE]
    errors = info["拦截"]

    def blocked():
        errors.append(reject(lambda: gs.revoke(c, obs[-1])))

    mod = first.modifiers[0]
    mod.show_render = False
    blocked()
    mod.show_render = True
    helper = mod.node_group.nodes["补量轨"].inputs["Object"].default_value
    pt = helper.data.vertices[0]
    v = pt.co.copy()
    pt.co.y += 0.001
    blocked()
    pt.co = v
    hidden = guide.modifiers[0]
    hidden.show_viewport = False
    blocked()
    hidden.show_viewport = True
    graph = mod.node_group
    graph.nodes["加上补量"].mute = True
    blocked()
    graph.nodes["加上补量"].mute = False
    c.scene.collection.objects.link(helper)
    blocked()
    c.scene.collection.objects.unlink(helper)
    c.view_layer.update()
    check(gs.verify(c, guide)["批次"] == proof["批次"], "恢复手改后未能核对")
    back = gs.revoke(c, guide)
    check(back["撤回层数"] == len(obs) and contact(c, kit, obs) == info["原状"], "撤回后没有复现穿插")
    return dict(
        sha256=sha(model),
        原件sha256=info["原件sha256"],
        输入=digest(doc),
        拦截=errors,
        测量=proof["分层"],
        固定根点=sum(x["固定根点"] for x in proof["分层"].values()),
        原相穿=info["原状"]["严格相穿对"],
        现相穿=actual["严格相穿对"],
        原遮挡=proof["梳理前"]["背向透出"]["遮挡环数"],
        现遮挡=proof["梳理后"]["背向透出"]["遮挡环数"],
        读回峰差mm=error,
        格架=cage(c, kit, obs, doc["配方"]),
        试算复原=True,
        撤回一致=True,
        失败恢复=True,
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold)
