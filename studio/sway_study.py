"""Reopen one damped strip and verify its moving root against the original rig."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
import numpy as np

from morpheion_core.core import check
from interpose_study import inventory, reject
from paint_study import module
from storage import canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def checked(row):
        v = row["转移"]
        m = v["柔摆"]
        check(
            row["输入"] == digest(doc)
            and row["单撤"]
            and row["根部保持"]
            and row["试算复位"]
            and v["时刻数"] == 71
            and v["控制点数"] == 7
            and len(row["保护"]) >= 10
            and m["信号数"] == 65
            and m["首尾回零"]
            and m["缓冲后帧峰差mm"] < m["缓冲前帧峰差mm"]
            and v["峰移mm"] > 15
            and v["分件"]["薄片"]["锚定点数"] >= 33
            and v["分件"]["薄片"]["原生峰差mm"] < 0.001,
            "柔摆冷开结果异常",
        )

    result = export_study("柔摆", doc, __file__, checked)
    src = Path(result["工程"]).with_name("source-panel.blend")
    check(
        src.is_file() and not src.is_symlink() and sha(src) == result["冷开"]["原件sha256"], "柔摆原片变化"
    )
    return dict(result, 原片=str(src))


def actual(c, kit, o, spec):
    ts = module(kit, "transfer_scene")
    motion = module(kit, "sway").Motion(spec)
    time = c.scene.frame_current, c.scene.frame_subframe
    try:
        group = {o.name: o}
        return np.array(
            [ts.geometry(ts.seek(c, t), group, 1000.0, True)[0][o.name].p for t in motion.samples]
        )
    finally:
        c.scene.frame_set(time[0], subframe=time[1])


def finger(kit, p):
    return module(kit, "live").fingerprint(p)


def create(c, kit, doc, model):
    import bpy

    hs = module(kit, "transfer_scene")
    case = module(kit, "sway_case")
    ob, rig, plate = case.build(c)
    spec = doc["配方"]
    c.scene.frame_set(9, subframe=0.5)
    src = model.with_name("source-panel.blend")
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), copy=True, compress=True),
        "柔摆原件另存失败",
    )
    before = inventory()
    origin = actual(c, kit, ob, spec)
    guard = []

    def same():
        check(
            inventory() == before
            and c.scene.frame_current_final == 9.5
            and np.array_equal(actual(c, kit, ob, spec), origin),
            "柔摆源片、时间或资源未恢复",
        )

    first = hs.evaluate(c, ob, spec)
    same()

    def invalid(raw, **opts):
        guard.append(reject(lambda: hs.evaluate(c, ob, raw, install=True, **opts)))
        same()

    invalid(dict(spec, 柔摆=dict(spec["柔摆"], 骨名="缺失")))
    invalid(dict(spec, 柔摆=dict(spec["柔摆"], 静梢mm=[0, 0, 158])))
    invalid(dict(spec, 时段=[[1, 33, 1]]))
    invalid(dict(spec, 限移mm=0.1))
    invalid(dict(spec, 单位帧限移mm=1.0))
    invalid(dict(spec, 幅度=0.55), expected=first["批次"])
    invalid(dict(spec, 守点={ob.name: [361]}))
    plate.delta_location.z = -0.14
    invalid(spec)
    plate.delta_location.z = 0.0
    invalid(spec, validator=lambda *_: False)
    result = hs.evaluate(c, ob, spec, install=True, expected=first["批次"])
    p = actual(c, kit, ob, spec)
    check(
        result == dict(first, 写入=True)
        and np.array_equal(p[:, 0:33], origin[:, 0:33])
        and np.array_equal(p[[0, -1]], origin[[0, -1]])
        and np.linalg.norm(p[:, -1] - origin[:, -1], axis=1).max() > 15.0,
        "原生端点或根部变化",
    )
    c.scene["柔摆测试"] = canonical(
        dict(原件sha256=sha(src), 保护=guard, 原面=finger(kit, origin), 新面=finger(kit, p))
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "柔摆保存失败",
    )


def cold(c, kit, doc, model):
    hs = module(kit, "transfer_scene")
    ob = c.scene.objects[doc["对象"]]
    data = json.loads(c.scene["柔摆测试"])
    spec = doc["配方"]
    stats = hs.replay(c, ob)
    guard = data["保护"]
    q = actual(c, kit, ob, spec)
    check(finger(kit, q) == data["新面"], "实测形态复开不同")
    rig = c.scene.objects[spec["柔摆"]["骨架"]]
    old = rig.location.x
    rig.location.x += 0.01
    guard.append(reject(lambda: hs.replay(c, ob)))
    rig.location.x = old
    c.view_layer.update()
    rig.data.pose_position = "REST"
    guard.append(reject(lambda: hs.replay(c, ob)))
    rig.data.pose_position = "POSE"
    c.view_layer.update()
    grp = ob.modifiers[-1].node_group
    grp.nodes["转移轨"].mute = True
    guard.append(reject(lambda: hs.revoke(c, ob)))
    grp.nodes["转移轨"].mute = False
    check(hs.replay(c, ob) == stats, "恢复试验失败")
    back = hs.revoke(c, ob)
    p = actual(c, kit, ob, spec)
    check(
        back["撤回件数"] == 1
        and c.scene.frame_current_final == 9.5
        and finger(kit, p) == data["原面"]
        and np.array_equal(p[:, :33], q[:, :33])
        and np.array_equal(p[[0, -1]], q[[0, -1]]),
        "撤回或守点不符",
    )
    return dict(
        data, 输入=digest(doc), sha256=sha(model), 转移=stats, 根部保持=True, 试算复位=True, 单撤=True
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(create, cold)
