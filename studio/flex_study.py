"""Isolated Blender fixtures. The native add-on is loaded from the built zip twice."""

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json

from morpheion_core.core import check
from paint_study import module
from storage import atomic, digest, sha


def export(spec):
    from scene_study import export_study

    def validate(rec):
        check(
            rec["输入"] == digest(spec)
            and rec["帧数"] == len(spec["试片"]["弯角度"])
            and rec["保护峰差mm"] == 0.0
            and rec["回装峰差mm"] < 0.0031
            and rec["量链误差度"] < 0.001
            and rec["写入后单撤"]
            and rec["对象形态保留"]
            and rec["逐帧一致"]
            and len(rec["拦截"]) >= 7
            and rec["故障复原"],
            "关节弧工程冷开证据不完整",
        )

    result = export_study("关节弧", spec, __file__, validate)
    src = Path(result["工程"]).parent / "panel.blend"
    check(
        src.is_file() and not src.is_symlink() and sha(src) == result["冷开"]["原片sha256"], "原片变化"
    )
    return dict(result, 原片=str(src))


def motion(spec):
    arc = spec["配方"]["关节"][0]
    row = {k: arc[k] for k in ("名称", "近端骨", "远端骨", "骨向", "弯向", "中心mm")}
    peak = int(np.argmax(spec["试片"]["弯角度"])) + 1
    return dict(
        对象=spec["对象"], 配方=dict(名称="量角", 链=[row], 事件=[dict(帧=peak, 名称="最大屈曲")])
    )


def orient(c, trial):
    from mathutils import Matrix

    for area in c.screen.areas:
        if area.type != "VIEW_3D":
            continue
        space = area.spaces.active
        space.clip_start = 0.00001
        space.overlay.show_overlays = False
        space.shading.light = "STUDIO"
        view = space.region_3d
        view.view_location = (trial.p.min(0) + trial.p.max(0)) * 0.0005
        view.view_distance = max(0.002, float(np.ptp(trial.p, axis=0).max()) * 0.0014)
        # Local camera looks along the hinge axis; y on screen points towards the proximal shaft.
        view.view_rotation = Matrix(
            np.column_stack([trial.bend.params["弯向"], -trial.bend.params["骨向"], trial.axis])
        ).to_quaternion()
        view.view_perspective = "ORTHO"


def create(c, kit, raw):
    trial = module(kit, "bend_case").Case(raw["试片"])
    obj = module(kit, "bend_demo").make(c, trial)
    if "运动轨" in raw["配方"]:
        import bpy

        rig = obj.modifiers[0].object
        obj.select_set(False)
        rig.select_set(True)
        c.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        rig.data.edit_bones["远端"].use_connect = False
        bpy.ops.object.mode_set(mode="OBJECT")
        rig.select_set(False)
        obj.select_set(True)
        c.view_layer.objects.active = obj
        c.scene.frame_set(1)
    if raw["对象"] == "屈肘":
        module(kit, "bend_replay").evaluate(c, [trial.controls()], install=True, strain=trial.strain)
    orient(c, trial)
    return obj


def snapshot(c, kit, obj):
    import bpy

    kb = obj.data.shape_keys
    return dict(
        网格=module(kit, "workbench").fingerprint(obj.data),
        帧=c.scene.frame_current,
        形态数=len(kb.key_blocks) if kb else 0,
        原件=obj.data.name,
        修改器=[[m.type, m.name] for m in obj.modifiers],
        场景=len(c.scene.objects),
        对象=len(bpy.data.objects),
        网格数=len(bpy.data.meshes),
        控制集=len(bpy.data.collections),
        骨约束数=sum(len(x.constraints) for x in obj.modifiers[0].object.pose.bones),
        节点组=len(bpy.data.node_groups),
        动作=len(bpy.data.actions),
    )


def reject(fn):
    try:
        fn()
    except ValueError as exc:
        return str(exc)
    raise ValueError("未拦截非法操作")


def build(c, kit, raw, path):
    import bpy

    scene = module(kit, "flex_scene")
    obj = create(c, kit, raw)
    original = snapshot(c, kit, obj)
    doc = raw["配方"]
    src = path.parent / "panel.blend"
    check(
        not src.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), compress=True, copy=True),
        "未保存原片",
    )
    start = time.monotonic()
    trial = scene.evaluate(c, doc)
    for row in trial["分项"].values():
        low = row["局部压缩"]
        check(low["采样数"] == trial["帧数"] + trial.get("中间帧数", 0)
              and len(low["三角点"]) == 3, "局部三角面或中间时刻缺测")
    stamp1 = time.monotonic()
    check(not trial["写入"] and snapshot(c, kit, obj) == original, "试算没有复位")
    errors = [reject(lambda: scene.evaluate(c, doc, install=True, expected="已过期"))]

    def fail(i, p, m):
        if i == 3:
            raise ValueError("中断装入")

    errors.append(reject(lambda: scene.evaluate(c, doc, install=True, audit=fail)))
    check(
        errors[-1] == "中断装入" and snapshot(c, kit, obj) == original,
        "故障后原件、动作、节点数量或登记发生变化",
    )
    start2 = time.monotonic()
    report = scene.evaluate(c, doc, install=True, expected=trial["批次"])
    have = snapshot(c, kit, obj)
    check(
        have["形态数"] == original["形态数"]
        and have["网格"] == original["网格"]
        and have["修改器"][-1][0] == "NODES"
        and report["涉及相穿对"] == 0
        and report["写入"]
        and report["批次"] == trial["批次"],
        "位移轨装入失败",
    )
    record = dict(
        原片sha256=sha(src),
        原始=original,
        批次=report["批次"],
        原轨迹=trial["原轨迹"],
        回装轨迹=report["逐帧摘要"],
        峰差=report["回装峰差mm"],
        拦截=errors,
        试算秒=stamp1 - start,
        装入秒=time.monotonic() - start2,
    )
    c.scene["关节弧试片"] = json.dumps(record, ensure_ascii=False)
    check(
        not path.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "独立试片没有保存",
    )


def cold(c, kit, raw, path):
    import bpy

    scene = module(kit, "flex_scene")
    native = module(kit, "flex_keys")
    obj = c.active_object
    info = json.loads(c.scene["关节弧试片"])
    check(
        path.samefile(bpy.data.filepath)
        and not (bpy.data.libraries or bpy.data.texts or bpy.data.sounds)
        and len(c.scene.objects) == 2
        and len(bpy.data.scenes) == 1
        and obj.name == raw["对象"],
        "试片来源异常",
    )
    trial = module(kit, "bend_case").Case(raw["试片"])
    live = scene.verify(c)
    check(live["逐帧摘要"] == info["回装轨迹"] and live["批次"] == info["批次"], "冷开轨迹变化")
    trace = scene.track(c, motion(raw)["配方"], detail=True)
    measured = [next(iter(row.values()))["屈伸度"] for t, row in trace["逐帧"]]
    error = float(np.abs(measured - np.asarray(trial.angles)).max())
    check(error < 0.001, "角度回读与真实输入不同")
    mod, graph, helper, keys = native.layer(obj)
    blocks = keys.key_blocks
    errors = info["拦截"]
    for target, prop, value in (
        (mod, "show_render", False),
        (graph.nodes["加上补量"], "mute", True),
        (blocks[1], "mute", True),
        (blocks[1], "lock_shape", True),
        (keys.animation_data.action.fcurves[0], "mute", True),
    ):
        old = getattr(target, prop)
        try:
            setattr(target, prop, value)
            errors.append(reject(lambda: scene.revoke(c)))
        finally:
            setattr(target, prop, old)
    protected = []
    if "运动轨" in raw["配方"]:
        s, item = native.inspect(c)
        bundle = module(kit, "flex_drive").recover(s, item["独立骨层"])
        obj2 = bundle.objects["远端"]
        f = obj2.animation_data.action.fcurves[0]
        for target, field, v in (
            (bundle.controls["远端"], "influence", 0.5),
            (obj2, "hide_render", False),
            (f, "mute", True),
            (f.keyframe_points[1], "interpolation", "BEZIER"),
        ):
            old = getattr(target, field)
            try:
                setattr(target, field, v)
                protected.append(reject(lambda: scene.revoke(c)))
            finally:
                setattr(target, field, old)
        check(item["中间帧"]["回装峰差mm"] < 0.0031, "半帧回读误差超限")
    c.scene.frame_set(1)
    rec = scene.revoke(c)
    base = snapshot(c, kit, obj)
    check(base == info["原始"] and rec["原轨迹"] == info["原轨迹"], "单撤未恢复原始动作和形态")
    return dict(
        输入=digest(raw),
        sha256=sha(path),
        原片sha256=info["原片sha256"],
        批次=live["批次"],
        原形态数=base["形态数"],
        补量键数=live["形态数"],
        帧数=len(measured),
        保护峰差mm=0.0,
        回装峰差mm=info["峰差"],
        量链误差度=error,
        中间帧数=live["中间帧数"],
        独立控制拦截=protected,
        写入后单撤=True,
        对象形态保留=True,
        逐帧一致=True,
        拦截=errors,
        故障复原=True,
        试算秒=info["试算秒"],
        装入秒=info["装入秒"],
    )


def main():
    import bpy

    from plugin_test import installed

    filename, stage, key = sys.argv[sys.argv.index("--") + 1 :]
    data = Path(filename)
    raw = json.loads(data.read_bytes())
    path = data.with_suffix(".blend")
    check(bpy.app.background and stage in ("构建", "复开"), "请从座舱进入")
    if stage == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if stage == "构建":
            build(bpy.context, kit, raw, path)
        else:
            atomic(data.parent / "readback.json", dict(cold(bpy.context, kit, raw, path), 标识=key))


if __name__ == "__main__":
    main()
