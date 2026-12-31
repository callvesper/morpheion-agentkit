"""A live moving seat, plus the measured counterexample from independently keyed poses."""

import importlib
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.flow_grid import apply
from morpheion_core.orn_branch_plan import parse
from storage import atomic, digest, sha


def export(spec):
    from scene_study import export_study

    def verify(rec):
        n = len(spec["原骨"]["角度"])
        check(
            rec["配方摘要"] == digest(spec)
            and rec["核对时刻数"] == 4 * n - 3
            and rec["整帧数"] == n
            and rec["连接检查数"] == len(spec["连接"])
            and rec["原件保留"]
            and rec["分数帧回位"]
            and max(rec["根跟随峰差mm"], rec["支点峰差mm"], rec["求值峰差mm"]) < 0.0015
            and rec["刚性边长峰差mm"] < 0.001,
            "原骨挂座复核不同",
        )

    return export_study("随骨摆", spec, __file__, verify)


def make_support(c, kit, spec, tracks):
    from mathutils import Euler

    from morpheion_core.sweep import normalized

    data = spec["原骨"]
    pivot = np.array(spec["随动"]["支点mm"])
    base = np.asarray(data["中心mm"])
    axis = normalized(np.asarray(data["转轴"], float), "原骨转轴为零")
    raw = dict(
        组名="旋臂",
        零件=[
            dict(
                名="转枢",
                形="珠",
                中心=base.tolist(),
                横轴=[2.0, 0.0, 0.0],
                纵轴=[0.0, 2.0, 0.0],
                半厚=2.0,
                材质="座",
            )
        ],
    )
    if np.linalg.norm(pivot - base) > 0.1:
        raw["零件"].append(
            dict(名="斜梁", 形="圆线", 路径=[[*base.tolist(), 1.1], [*pivot.tolist(), 1.1]], 材质="座")
        )
    g = kit.orn_panel.link.Assembly(raw)
    pair = kit.orn_panel.load(c, raw)
    engine = importlib.import_module(kit.__name__ + ".orn_rig")
    rig = engine.mount(
        c,
        [(*pair, g, {"默认": "轴"})],
        {"轴": (base.tolist(), (base + axis * 14.0).tolist(), None)},
        {"轴": tracks},
        name="独立旋臂",
    )
    item = pair[0]
    c.scene["架"] = rig.name
    c.scene["梁"] = item.name
    for area in c.screen.areas if c.screen else []:
        if area.type == "VIEW_3D":
            v = area.spaces.active
            v.overlay.show_overlays = False
            v.clip_start = 0.00001
            v.shading.color_type = "MATERIAL"
            view = v.region_3d
            view.view_rotation = Euler((1.15, 0.0, -0.45)).to_quaternion()
            view.view_perspective = "ORTHO"
            unit = c.scene.unit_settings.scale_length * 1000.0
            view.view_distance = max(
                0.015, 1.4 * (np.linalg.norm(pivot - base) + spec["随动"]["摆长mm"]) / unit
            )
            view.view_location = tuple(
                ((pivot + base) / 2 - [0.0, 0.0, spec["随动"]["摆长mm"] * 0.4]) / unit
            )
    return rig


def create(c, kit, spec, src):
    import bpy

    panel = kit.orn_panel
    link = panel.link
    group, tracks, options, _ = parse(spec)
    c.scene.frame_start = 1
    c.scene.frame_end = len(tracks)
    c.scene.render.fps = spec["原骨"]["帧率"]
    rig = make_support(c, kit, spec, tracks)
    obj, h = panel.load(c, spec["饰组"])
    status = link.status(obj)
    rig.select_set(True)
    c.scene.frame_set(1, subframe=0.5)
    branch = importlib.import_module(kit.__name__ + ".orn_branch")
    before = set(c.selected_objects)
    made, chain, notes = branch.copy(c, rig, "FKO_轴", len(tracks), options)
    check(
        c.active_object == made
        and c.scene.frame_current_final == 1.5
        and link.status(obj) == status
        and obj != made
        and not obj.modifiers
        and before == {obj, rig}
        and not h.modifiers,
        "副本改变原件或当前帧",
    )
    obj.hide_set(True)
    obj.hide_render = True
    c.scene["原组"] = obj.name
    c.scene["原网"] = status
    c.scene["新组"] = made.name
    c.scene["新架"] = chain.name
    c.scene["建盘"] = digest(spec)
    c.scene["曲线"] = len(chain.animation_data.action.fcurves)
    c.scene["时刻数"] = notes["核对时刻数"]
    rig.hide_set(True)
    c.scene.frame_set(1)
    check(
        not src.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(src), compress=True),
        "悬摆工程保存失败",
    )


def cold(c, kit, spec, src):
    import bpy

    from morpheion_core.orn_live import validate
    from morpheion_core.orn_rig import PREFIX
    from morpheion_core.orn_socket import matrix

    scene = c.scene
    rig = scene.objects[scene["架"]]
    origin = scene.objects[scene["原组"]]
    chain = scene.objects[scene["新架"]]
    panel = kit.orn_panel
    link = panel.link
    pair = link.pair(c)
    branch = importlib.import_module(kit.__name__ + ".orn_branch")
    engine = importlib.import_module(kit.__name__ + ".orn_rig")
    group, tracks, opts, _ = parse(spec)
    n = len(tracks)
    check(
        scene["建盘"] == digest(spec)
        and scene.frame_current == 1
        and scene.frame_end == n
        and scene["时刻数"] == 2 * n - 1
        and pair[0].name == scene["新组"]
        and pair[0] != origin
        and link.status(origin) == scene["原网"]
        and not origin.modifiers
        and link.read(c) == spec["饰组"]
        and not bpy.data.libraries
        and not bpy.data.texts,
        "工程或配方变化",
    )
    grp = link.Assembly(spec["饰组"])
    bone = "FKO_轴"
    c.scene.frame_set(1, subframe=0.5)
    bones, paths, mapping, log = branch.plan(c, rig, bone, n, grp, opts)
    result = branch.compare(
        c, pair, chain, rig, bone, grp, paths, mapping, opts["支点mm"], steps=4, joints=spec["连接"]
    )
    check(c.scene.frame_current_final == 1.5, "非整数帧没有恢复")
    # For comparison only, install the same branch with both tracks independently keyed.
    demo = link.build(c, spec["饰组"])
    control = engine.mount(c, [(*demo, grp, mapping)], bones, paths)
    key = branch.BASE
    unit = c.scene.unit_settings.scale_length * 1000.0
    traj = []
    pivot = np.asarray(opts["支点mm"])
    for tick in range(4 * n - 3):
        i, j = divmod(tick, 4)
        scene.frame_set(i + 1, subframe=j * 0.25)
        dg = c.evaluated_depsgraph_get()
        ref = apply(matrix(rig, bone, dg, unit), pivot)
        separate = apply(matrix(control, PREFIX + key, dg, unit), pivot)
        native = apply(matrix(chain, PREFIX + key, dg, unit), pivot)
        traj.append(
            [1 + tick * 0.25, float(np.linalg.norm(separate - ref)), float(np.linalg.norm(native - ref))]
        )
    scene.frame_set(1, subframe=0.5)
    # Corrupted input and invalid parent are rejected before data is added.
    roster = len(bpy.data.objects), len(bpy.data.armatures), len(bpy.data.actions)
    bad = {k: t.copy() for k, t in paths.items()}
    bad[key][1, 0, 3] += 2.0
    guarded = []
    for msg, live, f in (
        ("原骨", {key: (rig, "错误原骨")}, paths),
        ("无上级", {branch.SWING: (rig, bone)}, paths),
        ("轨迹", {key: (rig, bone)}, bad),
    ):
        try:
            validate(c, live, bones, f, unit)
        except ValueError as e:
            check(msg in str(e), str(e))
            guarded.append(msg)
        else:
            raise ValueError("异常跟随未拦截")
    check(
        roster == (len(bpy.data.objects), len(bpy.data.armatures), len(bpy.data.actions))
        and c.scene.frame_current_final == 1.5
        and link.status(origin) == scene["原网"],
        "异常后原件或时钟变化",
    )
    scene.frame_set(1)
    worst = max(traj, key=lambda x: x[1])
    check(
        max(x[2] for x in traj) < 0.0015 and max(x[1] for x in traj[::4]) < 0.0015, "整数帧失配或跟随超差"
    )
    result.update(
        配方摘要=digest(spec),
        sha256=sha(src),
        子摆曲线=scene["曲线"],
        原件保留=True,
        分数帧回位=True,
        峰时刻与独立及随骨误差mm=worst,
        挂点偏差摘要=digest(traj),
        原骨联动峰差mm=max(x[2] for x in traj),
        独立整帧峰差mm=max(x[1] for x in traj[::4]),
        相对静止峰角度=log["相对静止峰角度"],
        拦截=guarded,
    )
    return result


def main():
    import bpy

    from plugin_test import installed

    name, step, key = sys.argv[sys.argv.index("--") + 1 :]
    src = Path(name)
    data = json.loads(src.read_bytes())
    path = src.with_suffix(".blend")
    check(bpy.app.background and step in ("构建", "复开"), "请从座舱调用")
    if step == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if step == "构建":
            create(bpy.context, kit, data, path)
        else:
            atomic(path.parent / "readback.json", dict(cold(bpy.context, kit, data, path), 标识=key))


if __name__ == "__main__":
    main()
