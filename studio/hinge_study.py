"""Build and cold-open portable hinge trials through the installed add-on."""

import importlib
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.bend_pack import lengths
from morpheion_agentkit.core import check
from morpheion_agentkit.hinge_case import Study
from storage import atomic, digest, sha


def export(spec):
    from scene_study import export_study

    def verify(record):
        check(
            record["配方摘要"] == digest(spec)
            and record["帧数"] == len(spec["材料"]["弯角度"])
            and record["自身相穿对"] == 0
            and record["保护峰差mm"] == 0.0
            and record["回位"]
            and record["原姿峰差mm"] <= 0.001
            and record["求值峰差mm"] <= 0.003
            and record["撤回一致"],
            "折角试片复开证据不符",
        )

    return export_study("折角", spec, __file__, verify)


def calibrated(c, study, kit):
    from morpheion_agentkit.bend_scene import Surface
    from morpheion_agentkit.hinge import Hinge

    recipe = study.case.controls()
    s = Surface(c, extra=["保护材料", "作用材料"])
    bend, _, _ = s.patch(recipe)
    op = Hinge(s.rest, s.tri, bend.ids, study.options, influence=np.clip(bend.weight, 0.0, 1.0))
    return s, op


def build(c, kit, path, study):
    import bpy
    from mathutils import Matrix

    from morpheion_agentkit.live import fingerprint
    from morpheion_agentkit.workbench import fingerprint as mesh_id

    trial = study.case
    demo = importlib.import_module(kit.__name__ + ".bend_demo")
    obj = demo.make(c, trial)
    obj["初始网格"] = mesh_id(obj.data)
    if study.layered:
        kit.bend_panel.evaluate(c, [trial.controls()], install=True, strain=trial.strain)
    panel = kit.hinge_panel
    operator = bpy.ops.morpheion_agentkit.hinge
    panel.settings(c, trial.controls(), study.options)
    s, op = calibrated(c, study, kit)
    before = [fingerprint(v) for _, v, _ in s.before()]
    obj["增量前轨迹"] = digest(before)
    obj["增量前网格"] = mesh_id(obj.data)
    start = time.monotonic()
    check(
        operator(action="SCAN") == {"FINISHED"}
        and digest([fingerprint(v) for _, v, _ in s.before()]) == digest(before),
        "折角诊断变动了当前动作",
    )
    check(operator(action="JUMP") == {"FINISHED"} and c.scene.frame_current in s.frames, "定位最重帧失败")
    c.scene.frame_set(1)
    scan = time.monotonic() - start
    begin = time.monotonic()
    result = panel.evaluate(c, trial.controls(), study.options, install=True)
    obj["折角写入"] = result["写入"]
    obj["折角键数"] = result["材料"]["形态数"]
    obj["折角步时"] = json.dumps([scan, time.monotonic() - begin])
    obj["峰度"] = json.dumps([result["原折角峰度"], result["新折角峰度"]])
    check(c.scene.frame_current == 1, "构建后未回位")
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
        view.view_rotation = Matrix(
            np.column_stack([trial.bend.params["弯向"], trial.bend.params["骨向"], -trial.axis])
        ).to_quaternion()
        view.view_perspective = "ORTHO"
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "独立试片未保存",
    )


def audit(c, kit, path, study):
    import bpy

    from morpheion_agentkit.bend_scene import Surface
    from morpheion_agentkit.continuity import self_crossings
    from morpheion_agentkit.live import Frame, fingerprint
    from morpheion_agentkit.workbench import fingerprint as mesh_id

    trial = study.case
    obj = c.active_object
    check(
        path.samefile(bpy.data.filepath)
        and not bpy.data.libraries
        and not bpy.data.texts
        and not bpy.data.sounds
        and len(bpy.data.scenes) == 1
        and len(c.scene.objects) == 2
        and obj
        and c.scene.frame_current == 1
        and c.scene.frame_end == len(trial.angles)
        and c.scene.render.fps == 24,
        "折角试片身份不符",
    )
    panel = kit.hinge_panel
    installed = bool(obj["折角写入"])
    corrected = []
    marks = []
    triangles = []
    for i in range(1, len(trial.angles) + 1):
        c.scene.frame_set(i)
        mesh = Frame(c).surface(obj.name)
        check(
            np.array_equal(mesh["f"], trial.f) and not self_crossings(mesh)["严格相穿对"],
            f"第 {i} 帧面序变化或出现相穿",
        )
        corrected.append(mesh["v"])
        marks.append(fingerprint(mesh["v"]))
        triangles.append(fingerprint(mesh["f"]))
    c.scene.frame_set(1)
    check(fingerprint(Frame(c).surface(obj.name)["v"]) == marks[0], "首帧无法复现")
    guarded = []
    start = time.monotonic()
    if installed:

        def refuses(label):
            try:
                panel.rollback(c)
            except ValueError:
                check(obj.data.shape_keys is not None, "误删手改")
                guarded.append(label)
            else:
                raise ValueError(label + " 未拦截")

        block = obj.data.shape_keys.key_blocks[-1]
        before = block.data[0].co.copy()
        block.data[0].co.z += 0.0002
        refuses("键点")
        check(block.data[0].co != before, "改点被重置")
        block.data[0].co = before
        action = obj.data.shape_keys.animation_data.action
        curve = action.fcurves[-1]
        curve.mute = True
        refuses("曲线")
        check(curve.mute, "手动开关被重置")
        curve.mute = False
        masks = obj.vertex_groups["作用材料"]
        j = int(trial.bend.ids[len(trial.bend.ids) // 2])
        old = masks.weight(j)
        masks.add([j], 0.8 if old < 0.5 else 0.4, "REPLACE")
        refuses("影响组")
        check(abs(old - masks.weight(j)) > 0.1, "手改影响被重置")
        masks.add([j], old, "REPLACE")
        check(bpy.ops.morpheion_agentkit.hinge(action="BACK") == {"FINISHED"}, "插件未能撤回")
    elapsed = time.monotonic() - start
    check(mesh_id(obj.data) == obj["增量前网格"], "原有形态层有变化")
    context, op = calibrated(c, study, kit)
    before = []
    errors = []
    for i, q, t in context.before():
        before.append(fingerprint(q))
        d, log = op.solve(q)
        target = q.copy()
        target[op.ids] += d
        actual = corrected[i - 1]
        op.confirm(log["原姿"], actual, i)
        check(np.array_equal(q[trial.frozen], actual[trial.frozen]), "保护点变化")
        errors.append(float(lengths(target - actual).max()))
    check(digest(before) == obj["增量前轨迹"] and max(errors) <= 0.003, "底层轨迹或真实求值超差")
    injected = False
    if installed:
        from unittest.mock import patch

        core = importlib.import_module(kit.__name__ + ".bend_replay")
        old_action = obj.data.shape_keys.animation_data.action if study.layered else None
        with patch.object(core.Contact, "find", return_value=[[3, 4]]):
            try:
                panel.evaluate(c, trial.controls(), study.options, install=True)
            except ValueError as err:
                check("相穿" in str(err) or "自穿" in str(err), "故障原因与预期不同 " + str(err))
                injected = True
        check(
            injected
            and mesh_id(obj.data) == obj["增量前网格"]
            and (not study.layered or obj.data.shape_keys.animation_data.action == old_action),
            "故障后有错误残留",
        )
    # The public operator is exercised separately after the exact-recipe audit.
    panel.settings(c, trial.controls(), study.options)
    check(bpy.ops.morpheion_agentkit.hinge(action="APPLY") == {"FINISHED"}, "插件折角应用失败")
    if mesh_id(obj.data) != obj["增量前网格"]:
        check(bpy.ops.morpheion_agentkit.hinge(action="BACK") == {"FINISHED"}, "再次撤回失败")
    check(mesh_id(obj.data) == obj["增量前网格"], "重复应用后没有回到底层")
    if study.layered:
        kit.bend_panel.rollback(c)
    check(mesh_id(obj.data) == obj["初始网格"] and not obj.data.shape_keys, "未能恢复初始网格")
    baseline = Surface(c)
    original = []
    for i, q, t in baseline.before():
        v = study.raw_sample(i - 1)[0]
        original.append(float(lengths(v - q).max()))
    check(max(original) <= 0.001, "旧蒙皮与计算值不同")
    return dict(
        写入=installed,
        受压垫层=study.layered,
        帧数=len(trial.angles),
        配方摘要=digest(study.spec),
        逐帧摘要=digest([marks, triangles]),
        sha256=sha(path),
        形态数=int(obj["折角键数"]),
        保护点数=len(trial.frozen),
        求值峰差mm=max(errors),
        原姿峰差mm=max(original),
        保护峰差mm=0.0,
        原新峰度=json.loads(obj["峰度"]),
        接触故障复位=injected,
        自身相穿对=0,
        回位=True,
        撤回一致=True,
        手改拦截=guarded,
        诊断与应用秒=json.loads(obj["折角步时"]),
        干预与撤回秒=elapsed,
    )


def main():
    import bpy

    from plugin_test import installed

    filename, step, key = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(filename)
    dest = path.with_suffix(".blend")
    study = Study(json.loads(path.read_bytes()))
    check(bpy.app.background and step in ("构建", "复开"), "请使用座舱折角入口")
    if step == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if step == "构建":
            build(bpy.context, kit, dest, study)
        else:
            atomic(path.parent / "readback.json", dict(audit(bpy.context, kit, dest, study), 标识=key))


if __name__ == "__main__":
    main()
