"""Build and reopen an editable fixture from the installed add-on, in separate processes."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from paint_study import module
from storage import canonical, digest, sha


def export(spec):
    from scene_study import export_study

    def checked(row):
        check(
            row["输入"] == digest(spec)
            and row["时刻"] == 97
            and row["保护曲线数"] == 7
            and row["保护风标"]
            and row["撤回一致"]
            and row["改键数"] > 0
            and row["峰差mm"] < 0.0004
            and len(row["手改拦截"]) >= 8
            and row["失败恢复"]
            and row["试算复原"]
            and row["纯转峰差mm"] < 0.0001,
            "联动样件或复验记录变化",
        )

    return export_study("联动", spec, __file__, checked)


def parts(kit):
    return module(kit, "response_scene"), module(kit, "response_case")


def fail(fun):
    try:
        fun()
    except ValueError as e:
        return str(e)
    raise AssertionError("异常输入没有拦截")


def creation(c, kit, spec, path):
    from unittest.mock import patch

    import bpy

    scene, case = parts(kit)
    rig = case.build(c, spec)
    r = case.Response(spec)
    base = case.measure(c, rig, r, active=False)
    source = rig.animation_data.action
    key = scene.signature(source, rig)[0]
    clock = c.scene.frame_current_final
    inventory = set(bpy.data.actions)

    def original():
        check(
            c.scene.frame_current_final == clock
            and scene.BACK not in rig
            and scene.ATTR not in rig
            and rig.animation_data.action == source
            and scene.signature(source, rig)[0] == key
            and set(bpy.data.actions) == inventory
            and case.measure(c, rig, r, active=False) == base,
            "试算或失败后未复原",
        )

    trial = scene.evaluate(c, rig, spec, validator=case.measure)
    original()

    def reject(c, rig, r):
        c.scene.frame_set(28, subframe=0.5)
        return False

    fail(lambda: scene.evaluate(c, rig, spec, install=True, validator=reject))
    original()
    with patch.object(scene, "write", side_effect=ValueError("模拟写入失败")):
        fail(lambda: scene.evaluate(c, rig, spec, install=True))
    original()
    rec = trial["试算校验"]
    source.name += "改"
    fail(lambda: scene.evaluate(c, rig, spec, install=True, expected=rec))
    source.name = source.name[:-1]
    original()
    start = time.monotonic()
    result = scene.evaluate(c, rig, spec, install=True, expected=rec, validator=case.measure)
    elapsed = time.monotonic() - start
    check(
        result["复查"] == trial["复查"]
        and scene.verify(c, rig)["改键数"] == trial["改键数"]
        and c.scene.frame_current_final == clock,
        "试算和安装不符",
    )
    note = dict(原始=base, 改后=result, 原动作=key, 装入和求值秒=round(elapsed, 5), 时钟=clock)
    c.scene["挡片现场"] = canonical(note)
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "未保存联动工程",
    )


def guards(c, rig, scene, spec):
    import bpy

    source = rig[scene.BACK]
    work = rig.animation_data.action
    out = {}

    def tamper(title, obj, attr, bad):
        previous = getattr(obj, attr)
        setattr(obj, attr, bad)
        try:
            out[title] = fail(lambda: scene.revoke(c, rig))
            check(rig[scene.BACK] == source and rig.animation_data.action == work, "手改后误撤")
        finally:
            setattr(obj, attr, previous)

    tamper("副本关键帧", work.fcurves[0].keyframe_points[3].co, "y", 0.81)
    tamper("原动作手柄", source.fcurves[-1].keyframe_points[1].handle_left, "x", 5.0)
    tamper("保护骨插值", work.fcurves[-1].keyframe_points[0], "interpolation", "BEZIER")
    tamper("禁用", work.fcurves[0], "mute", True)
    tamper("额外用户", work, "use_fake_user", True)
    tamper("工程帧率", c.scene.render, "fps", 54)
    tamper("骨架切换", rig.data, "pose_position", "REST")
    tamper("姿态骨变化", rig.pose.bones[spec["响应"][0]["骨名"]], "rotation_mode", "XYZ")
    out["重复装入"] = fail(lambda: scene.evaluate(c, rig, spec, install=True))
    other = bpy.data.objects.new("副用者", rig.data)
    try:
        other.animation_data_create().action = work
        out["动作共享"] = fail(lambda: scene.revoke(c, rig))
    finally:
        bpy.data.objects.remove(other, do_unlink=True)
    scene.verify(c, rig)
    return out


def rotation_only(c, kit, scene, rig, spec):
    """Alternate units and a four-channel root with no translation curves."""
    import bpy
    import numpy as np

    native = module(kit, "orn_socket").matrix
    source = rig.animation_data.action
    temp = source.copy()
    rig.animation_data.action = temp
    clock = c.scene.frame_current, c.scene.frame_subframe
    scale = c.scene.unit_settings.scale_length
    test = spec["响应"][0]["骨名"]
    bone = rig.pose.bones[test]
    try:
        c.scene.unit_settings.scale_length = 0.1
        unit = c.scene.unit_settings.scale_length * 1000.0
        for fc in list(temp.fcurves):
            if fc.data_path == bone.path_from_id("location"):
                temp.fcurves.remove(fc)
        bone.location = (0.0, 0.0, 0.0)
        params = dict(
            骨名=test,
            门限=[0.0, 65.0],
            支点mm=(np.asarray(bone.bone.head_local) * unit).tolist(),
            旋转=[[[0.0, 0.0, 1.0], 17.0]],
        )
        short = dict(spec, 信号=module(kit, "response_case").example()["信号"], 响应=[params])
        fail(lambda: scene.evaluate(c, rig, spec, install=True))
        params["平移mm"] = [1.0, 0.0, 0.0]
        fail(lambda: scene.evaluate(c, rig, short, install=True))
        del params["平移mm"]

        def sample():
            results = []
            for i in range(1, 50):
                c.scene.frame_set(i)
                results.append(native(rig, test, c.evaluated_depsgraph_get(), unit))
            return np.asarray(results)

        before = sample()
        n = scene.evaluate(c, rig, short, install=True)["曲线数"]
        solved = scene.Response(short)
        err = float(abs(before @ solved.delta[test] - sample()).max())
        scene.revoke(c, rig)
        check(n == 4 and err < 0.0001 and np.array_equal(before, sample()), "纯转根骨回放异常")
        return err
    finally:
        c.scene.unit_settings.scale_length = scale
        rig.animation_data.action = source
        c.scene.frame_set(clock[0], subframe=clock[1])
        bpy.data.actions.remove(temp, do_unlink=False)


def cold(c, kit, spec, path):
    import bpy

    scene, case = parts(kit)
    rig = c.active_object
    note = json.loads(c.scene["挡片现场"])
    r = case.Response(spec)
    old = note["原始"]
    new = note["改后"]
    result = scene.verify(c, rig)
    check(
        result["输入"] == digest(spec)
        and result["改键数"] == new["改键数"]
        and c.scene.frame_current_final == note["时钟"],
        "复开后的输入或时钟改变",
    )
    read = case.measure(c, rig, r)
    check(
        read == new["复查"]
        and read["几何"]["风标"] == old["几何"]["风标"]
        and all(read["几何"][k] != old["几何"][k] for k in case.KEYS[:2]),
        "复开后几何或保护风标不符",
    )
    conflicts = guards(c, rig, scene, spec)
    scene.revoke(c, rig)
    check(
        len(bpy.data.actions) == 1
        and scene.ATTR not in rig
        and scene.BACK not in rig
        and scene.signature(rig.animation_data.action, rig)[0] == note["原动作"]
        and c.scene.frame_current_final == note["时钟"]
        and case.measure(c, rig, r, active=False) == old,
        "联动撤回和原动作不同",
    )
    return dict(
        纯转峰差mm=rotation_only(c, kit, scene, rig, spec),
        sha256=sha(path),
        输入=result["输入"],
        时刻=read["时刻"],
        保护风标=True,
        保护曲线数=new["保护曲线数"],
        改键数=result["改键数"],
        峰差mm=read["峰差mm"],
        装入和求值秒=note["装入和求值秒"],
        失败恢复=True,
        试算复原=True,
        手改拦截=conflicts,
        撤回一致=True,
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold)
