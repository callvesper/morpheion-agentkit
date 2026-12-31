"""Reproduce a transferred collision, then keep the moving assembly and the old animation intact."""

import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import inventory, reject
from paint_study import module
from storage import canonical, digest, sha


def export(spec):
    from scene_study import export_study

    def checked(row):
        check(
            row["输入"] == digest(spec)
            and row["单修"]["异常时刻数"] == 22
            and row["原状"]["异常时刻数"] == 6
            and row["同移"]["通过"]
            and row["同移"]["时刻数"] == 33
            and len(row["拦截"]) >= 8
            and row["撤回一致"]
            and row["试算复原"]
            and row["漏件拒收"]
            and row["故障恢复"]
            and row["弦距峰差mm"] < 0.0001
            and row["小角峰差mm"] < 0.0001,
            "同移复验记录不同",
        )

    result = export_study("同移", spec, __file__, checked)
    seed = Path(result["工程"]).parent / "panel.blend"
    check(not seed.is_symlink() and sha(seed) == result["冷开"]["原件sha256"], "试片输入改变")
    return dict(result, 原片=str(seed))


def distances(c, objects):
    import numpy as np

    from morpheion_core.live import array

    original = c.scene.frame_current, c.scene.frame_subframe
    result = []
    try:
        for j in range(33):
            c.scene.frame_set(1 + j // 16, subframe=(j % 16) / 16)
            dg = c.evaluated_depsgraph_get()
            rows = [
                array(objects[k].evaluated_get(dg).data.vertices, "co", 3).astype(float)
                for k in ("转门", "铭牌", "引导轴")
            ]
            p = np.vstack(rows) * 1000.0
            result.append(np.linalg.norm(p[:, None] - p[None, :], axis=2))
        return np.asarray(result)
    finally:
        c.scene.frame_set(original[0], subframe=original[1])


def small_rotation(c, scene, objects, spec):
    """An object-space quaternion can round to w=1 while xyz still carry a real rotation."""
    import numpy as np

    from morpheion_core.flow_grid import apply
    from morpheion_core.orn_mount import hinge

    g = scene.Roster(spec).groups[0]
    old = c.scene.frame_current, c.scene.frame_subframe
    c.scene.frame_set(1, subframe=0.75)

    def points():
        dg = c.evaluated_depsgraph_get()
        return {k: scene.points(objects[k], dg).astype(float) * 1000.0 for k in g.members}

    before = points()
    m = hinge(np.array([3.0, 4.0, 2.0]), [0.0, 1.0, 0.0], 0.025)
    m[:3, 3] += [0.6, 0.13, 0.04]
    frames = [m if x == 1.75 else np.eye(4) for x in g.times]
    state = scene.drive.create(c, objects, g, frames)
    try:
        c.scene.frame_set(1, subframe=0.75)
        after = points()
        err = max(float(abs(apply(m, v) - after[k]).max()) for k, v in before.items())
        check(err < 0.0001, "小角度分量在原生求值时丢失")
        return err
    finally:
        scene.drive.clear(*state)
        c.scene.frame_set(old[0], subframe=old[1])


def creation(c, kit, spec, path):
    import bpy
    import numpy as np

    case = module(kit, "cohort_case")
    scene = module(kit, "cohort_scene")
    objects = case.build(c)
    seed = path.parent / "panel.blend"
    check(
        not seed.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(seed), copy=True, compress=True),
        "无法保存原片",
    )
    tiny = small_rotation(c, scene, objects, spec)
    born = inventory()
    start = case.contact(c, objects)
    clock = c.scene.frame_current_final
    initial = distances(c, objects)

    def restored():
        check(
            clock == c.scene.frame_current_final
            and inventory() == born
            and start == case.contact(c, objects)
            and np.array_equal(initial, distances(c, objects)),
            "试片未完整还原",
        )

    incomplete = case.example()
    incomplete["组"][0]["随行"] = ["引导轴"]
    smaller = {k: o for k, o in objects.items() if k != "铭牌"}
    trace = []

    def audit(c, items, plan):
        snap = case.contact(c, objects)
        trace.append(snap)
        return snap["通过"]

    reject(lambda: scene.evaluate(c, smaller, incomplete, install=True, validator=audit))
    check(
        trace[0]["涉及配对"] == [["转门", "铭牌"]] and start["涉及配对"] == [["转门", "销座"]],
        "没有复现穿插转移",
    )
    restored()
    report = scene.evaluate(c, objects, spec)
    restored()
    wrong = dict(组=[dict(spec["组"][0], 拟合容差mm=0.01)], 名称=spec["名称"])
    reject(lambda: scene.evaluate(c, objects, wrong, install=True))
    reject(lambda: scene.evaluate(c, objects, spec, install=True, expected="旧记录"))
    with patch.object(scene.drive, "state", side_effect=ValueError("模拟记录失败")):
        reject(lambda: scene.evaluate(c, objects, spec, install=True))
    restored()
    begin = time.monotonic()
    verified = scene.evaluate(c, objects, spec, install=True, expected=report["批次"], validator=audit)
    elapsed = time.monotonic() - begin
    check(
        verified["组"] == report["组"]
        and len(trace) == 2
        and trace[1]["通过"]
        and clock == c.scene.frame_current_final,
        "试算和复查不同",
    )
    error = float(abs(initial - distances(c, objects)).max())
    check(error < 0.0001, "组内弦距改变")
    c.scene["同移对照"] = canonical(
        dict(
            原状=start,
            单修=trace[0],
            同移=trace[1],
            库存=born,
            批次=verified["批次"],
            原帧=clock,
            原距=initial.tolist(),
            峰差=error,
            小角峰差mm=tiny,
            用时秒=round(elapsed, 5),
        )
    )
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "无法保存同移试架",
    )


def guards(c, scene, objects, spec):
    driver = objects["转门"]
    members = [driver, objects["铭牌"], objects["引导轴"]]
    mods, graph, empty, action = scene.drive.attached(members)
    record = {}

    def change(tag, item, prop, value):
        old = getattr(item, prop)
        setattr(item, prop, value)
        try:
            record[tag] = reject(lambda: scene.revoke(c, driver))
            check(all(scene.ATTR in o for o in members), "保护失效")
        finally:
            setattr(item, prop, old)

    change("原键", objects["铭牌"].data.shape_keys.key_blocks[1].points[2].co, "z", 0.33)
    change("共用曲线", action.fcurves[0].keyframe_points[1].co, "y", 0.31)
    change("原修改器", objects["引导轴"].modifiers[0], "show_viewport", False)
    change("末端显示", mods[1][1], "show_render", False)
    change("节点另用", graph, "use_fake_user", True)
    change("节点编辑", graph.nodes["整体变换"], "mute", True)
    change("轨迹另用", empty, "use_fake_user", True)
    change("单位", c.scene.unit_settings, "scale_length", 0.8)
    record["重复装入"] = reject(lambda: scene.evaluate(c, objects, spec, install=True))
    scene.verify(c, driver)
    return record


def cold(c, kit, spec, path):
    import numpy as np

    scene = module(kit, "cohort_scene")
    case = module(kit, "cohort_case")
    objects = {k: c.scene.objects[k] for k in ("转门", "铭牌", "引导轴", "摆轴")}
    data = json.loads(c.scene["同移对照"])
    member = objects["铭牌"]
    result = scene.verify(c, member)
    error = float(abs(np.asarray(data["原距"]) - distances(c, objects)).max())
    check(
        error == data["峰差"]
        and data["原帧"] == c.scene.frame_current_final
        and result["批次"] == data["批次"]
        and case.contact(c, objects) == data["同移"],
        "冷开状态不同",
    )
    trace = guards(c, scene, objects, spec)
    back = scene.revoke(c, member)
    check(
        back["撤回件数"] == 3
        and case.contact(c, objects) == data["原状"]
        and inventory() == data["库存"]
        and np.array_equal(np.asarray(data["原距"]), distances(c, objects)),
        "撤回或组内相对距离不同",
    )
    return dict(
        输入=digest(spec),
        sha256=sha(path),
        原件sha256=sha(path.parent / "panel.blend"),
        原状=data["原状"],
        单修=data["单修"],
        同移=data["同移"],
        装入复查秒=data["用时秒"],
        弦距峰差mm=error,
        小角峰差mm=data["小角峰差mm"],
        拦截=trace,
        撤回一致=True,
        试算复原=True,
        漏件拒收=True,
        故障恢复=True,
        测量=result["组"],
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold)
