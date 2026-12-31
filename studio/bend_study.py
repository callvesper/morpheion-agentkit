"""Real linear skin, native relative keys, cold replay and removal on a disposable study."""

import importlib
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.bend_case import Case
from morpheion_core.bend_pack import lengths
from morpheion_core.core import check
from storage import atomic, digest, sha


def export(spec):
    from scene_study import export_study

    def verify(row):
        check(
            row["配方摘要"] == digest(spec)
            and row["帧数"] == len(spec["弯角度"])
            and row["回位"]
            and row["撤回一致"]
            and not row["自身相穿对"]
            and row["保护峰差mm"] == 0.0
            and row["求值峰差mm"] <= 0.005
            and row["原姿峰差mm"] <= 0.001,
            "关节冷开记录不符",
        )

    return export_study("关节", spec, __file__, verify)


def build(c, kit, path, case):
    import bpy
    from mathutils import Matrix

    from morpheion_core.workbench import fingerprint

    demo = importlib.import_module(kit.__name__ + ".bend_demo")
    obj = demo.make(c, case)
    obj["原始网格"] = fingerprint(obj.data)
    panel = kit.bend_panel
    panel.evaluate(c, [case.controls()], install=True, strain=case.strain)
    for area in c.screen.areas:
        if area.type != "VIEW_3D":
            continue
        sp = area.spaces.active
        sp.clip_start = 0.00001
        sp.overlay.show_overlays = False
        sp.shading.light = "STUDIO"
        sp.shading.studio_light = "paint.sl"
        v = sp.region_3d
        v.view_location = (case.p.min(0) + case.p.max(0)) * 0.0005
        v.view_distance = max(0.002, float(np.ptp(case.p, axis=0).max()) * 0.0014)
        sp.clip_end = max(1000.0, v.view_distance * 4.0)
        v.view_rotation = Matrix(
            np.column_stack([case.bend.params["弯向"], case.bend.params["骨向"], -case.axis])
        ).to_quaternion()
        v.view_perspective = "ORTHO"
    c.scene.frame_set(1)
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "未保存关节试片",
    )


def audit(c, kit, path, case):
    import bpy

    from morpheion_core.continuity import self_crossings
    from morpheion_core.live import Frame, fingerprint
    from morpheion_core.workbench import fingerprint as mesh_id

    scene = c.scene
    obj = c.active_object
    panel = kit.bend_panel
    check(
        path.samefile(bpy.data.filepath)
        and not bpy.data.libraries
        and not bpy.data.texts
        and not bpy.data.sounds
        and len(bpy.data.scenes) == 1
        and len(scene.objects) == 2
        and obj
        and len(obj.modifiers) == 1
        and obj.modifiers[0].type == "ARMATURE"
        and scene.frame_start == 1
        and scene.frame_end == len(case.angles)
        and scene.render.fps == 24
        and scene.frame_current == 1,
        "关节试片身份不符",
    )
    item = panel.bend_keys.verify(obj, frame=1)
    check(item["参数"]["参数"] == dict(关节=[case.controls()], 应变=case.strain), "补形配方不符")
    action = obj.data.shape_keys.animation_data.action
    check(
        len(action.fcurves) > 0 and all(len(f.keyframe_points) == len(case.angles) for f in action.fcurves),
        "缺少补形曲线",
    )
    corrected = []
    errors = []
    source_errors = []
    protected = []
    for k, angle in enumerate(case.angles, 1):
        scene.frame_set(k)
        mesh = Frame(c).surface(obj.name)
        check(np.array_equal(mesh["f"], case.f), "三角面序变化")
        q = mesh["v"]
        target = case.sample(angle)[1]
        errors.append(float(lengths(q - target).max()))
        check(errors[-1] <= 0.005, "实际关节补形超过误差")
        hits = self_crossings(mesh)
        check(not hits["严格相穿对"], f"第 {k} 帧试片相穿")
        corrected.append(fingerprint(q))
        protected.append(fingerprint(q[case.frozen]))
    scene.frame_set(1)
    check(fingerprint(Frame(c).get(obj.name)["v"]) == corrected[0], "未回到首帧")
    guarded = []

    def refuses(label):
        try:
            panel.rollback(c)
        except ValueError:
            check(obj.data.shape_keys is not None, "手改组被撤走")
            guarded.append(label)
        else:
            raise ValueError(label + "手改未拦截")

    point = obj.data.shape_keys.key_blocks[-1].data[0]
    co = point.co.copy()
    point.co.z += 0.001
    refuses("形态坐标")
    check(point.co != co, "形态坐标被覆盖")
    point.co = co
    curve = action.fcurves[0]
    curve.mute = True
    refuses("曲线")
    check(curve.mute, "曲线被覆盖")
    curve.mute = False
    mask = obj.vertex_groups["作用材料"]
    at = int(case.bend.ids[0])
    weight = mask.weight(at)
    alternate = 0.73 if weight < 0.53 else 0.27
    mask.add([at], alternate, "REPLACE")
    refuses("影响组")
    check(abs(mask.weight(at) - alternate) < 1.0e-6, "影响组被覆盖")
    mask.add([at], weight, "REPLACE")
    panel.rollback(c)
    check(not obj.data.shape_keys and mesh_id(obj.data) == obj["原始网格"], "撤回后试片不同")
    for k, angle in enumerate(case.angles, 1):
        scene.frame_set(k)
        q = Frame(c).surface(obj.name)["v"]
        check(fingerprint(q[case.frozen]) == protected[k - 1], "保护点变化")
        source_errors.append(float(lengths(q - case.sample(angle)[0]).max()))
    check(max(source_errors) <= 0.001, "未复现原姿")
    return dict(
        帧数=len(case.angles),
        配方摘要=digest(case.spec),
        逐帧摘要=digest(corrected),
        sha256=sha(path),
        形态数=sum(x["形态数"] for x in item["材料"]),
        保护点数=len(case.frozen),
        求值峰差mm=max(errors),
        原姿峰差mm=max(source_errors),
        保护峰差mm=0.0,
        自身相穿对=0,
        回位=True,
        撤回一致=True,
        手改拦截=guarded,
    )


def main():
    import bpy

    from plugin_test import installed

    filename, op, key = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(filename)
    dest = path.with_suffix(".blend")
    case = Case(json.loads(path.read_bytes()))
    check(bpy.app.background and op in ("构建", "复开"), "请从座舱运行")
    if op == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if op == "构建":
            build(bpy.context, kit, dest, case)
        else:
            atomic(path.parent / "readback.json", dict(audit(bpy.context, kit, dest, case), 标识=key))


if __name__ == "__main__":
    main()
