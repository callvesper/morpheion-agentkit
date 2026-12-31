"""Make an independent Blender ornament study, then re-open the saved file in another process."""

import importlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.core import check
from morpheion_agentkit.orn_motion import animate
from morpheion_agentkit.ornament import Assembly
from storage import atomic, canonical, digest, sha


def export(spec, dynamic):
    from scene_study import export_study

    def verify(rec):
        check(
            rec["帧数"] == (len(dynamic["帧"]) if dynamic else 1)
            and rec["配方摘要"] == digest(spec)
            and rec["联动摘要"] == digest(dynamic)
            and rec["回位"]
            and rec["求值峰差mm"] < 0.001
            and rec["刚性边长峰差mm"] < 0.001
            and rec["引导峰差mm"] < 0.001
            and rec["内部相穿对"] == rec["隔离层相穿对"] == 0,
            "饰组工程与参数不符",
        )

    return export_study("饰组", dict(组=spec, 动态=dynamic), __file__, verify)


def create(c, kit, spec, run, model):
    import bpy
    from mathutils import Euler

    panel = kit.orn_panel
    group = panel.link.Assembly(spec)
    item, h = panel.load(c, spec)
    scene = c.scene
    scene.frame_start = scene.frame_end = 1
    if run:
        scene.frame_end = len(run["帧"])
        scene.render.fps = run.get("帧率", 24)
        native = importlib.import_module(kit.__name__ + ".orn_rig")
        rig = native.from_joints(c, (item, h), group, run)
        rig.hide_set(True)
    scene.frame_set(1)
    p = group.points / (scene.unit_settings.scale_length * 1000.0)
    for area in c.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.shading.color_type = "MATERIAL"
            space.shading.light = "STUDIO"
            space.shading.studio_light = "paint.sl"
            space.overlay.show_overlays = False
            view = space.region_3d
            view.view_rotation = Euler((1.24, 0.0, -0.16)).to_quaternion()
            view.view_perspective = "ORTHO"
            view.view_distance = max(0.01, float(np.ptp(p, axis=0).max()) * 1.29)
            view.view_location = (p.min(0) + p.max(0)) * 0.5
            space.clip_start = 1.0e-5
    c.view_layer.update()
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "保存饰组失败",
    )


def audit(c, kit, spec, run, model):
    import bpy

    from morpheion_agentkit.live import array, fingerprint
    from morpheion_agentkit.lock_guard import evaluated
    from morpheion_agentkit.orn_mesh import UV, contacts, inspect

    scene = c.scene
    check(
        Path(bpy.data.filepath).samefile(model)
        and not bpy.data.libraries
        and not bpy.data.texts
        and not bpy.data.sounds
        and len(bpy.data.scenes) == 1
        and len(scene.objects) == 2 + int(run is not None)
        and scene.frame_start == scene.frame_current == 1,
        "饰组工程不符或含外部引用",
    )
    group = Assembly(spec)
    ob, guide = kit.orn_panel.link.pair(c)
    check(
        canonical(kit.orn_panel.link.read(c)) == canonical(spec)
        and not ob.hide_get()
        and guide.hide_get()
        and guide.hide_render,
        "引导、参数或显示状态异常",
    )
    unit = scene.unit_settings.scale_length * 1000.0
    m = ob.data
    index, sizes, smooth, uv, slots = group.buffers()
    check(
        np.array_equal(array(m.vertices, "co", 3), (group.points / unit).astype("f"))
        and np.array_equal(array(m.polygons, "loop_total", 1, "i").ravel(), sizes)
        and np.array_equal(array(m.polygons, "material_index", 1, "i").ravel(), slots)
        and np.array_equal(array(m.loops, "vertex_index", 1, "i").ravel(), index)
        and np.array_equal(array(m.polygons, "use_smooth", 1, "?").ravel(), smooth)
        and np.array_equal(array(m.uv_layers[UV].uv, "vector", 2), uv.astype("f"))
        and len(m.materials) == len(group.slots),
        "实际槽序、点面或 UV 不同",
    )
    check(all(o.vertex_groups.get(k) is not None for o in (ob, guide) for k in group.parts), "编辑组丢失")
    tracks = {}
    curves = 0
    if run:
        seq, report = animate(group, run, tracks=tracks)
        rig = ob.modifiers[0].object
        check(
            len(rig.data.bones) == len(run["关节"])
            and rig.type == "ARMATURE"
            and len(guide.modifiers) == len(ob.modifiers) == 1
            and guide.modifiers[0].object == rig
            and scene.render.fps == report["帧率"],
            "原生骨架不同",
        )
        curves = len(rig.animation_data.action.fcurves)
        check(curves >= len(tracks) * 4, "动画曲线不完整")
        isolate = report["隔离层对"]
    else:
        seq = [group.points]
        isolate = []
        check(not ob.modifiers and not guide.modifiers, "静态件不应有修改器")
    check(scene.frame_end == len(seq), "动画长度不同")
    guide.hide_set(False)
    c.view_layer.update()
    edges = array(m.edges, "vertices", 2, "i")

    from morpheion_agentkit.orn_lace import EdgeAudit, deform

    binding = report["绑定"] if run else {}
    audit = EdgeAudit(group, edges, binding)
    guides = {
        t.name: deform(t, binding[t.layer], tracks, guide=True)
        for t in group.parts.values()
        if t.layer in binding
    }
    error = rigid = control = 0.0
    marks = []
    links = report["连接"] if run else []
    from morpheion_agentkit.orn_float import separation

    gap = 0.0
    from morpheion_agentkit.orn_swing import sample as swing_sample

    avoided = None
    margin = None
    for n in range(2 * len(seq) - 1):
        i, j = divmod(n, 2)
        scene.frame_set(1 + i, subframe=j * 0.5)
        dg = c.evaluated_depsgraph_get()
        p, tri = evaluated(ob, dg, unit)
        try:
            if run:
                record = swing_sample(rig, run, dg, unit, n)
                if record and (avoided is None or avoided["余量mm"] > record["余量mm"]):
                    avoided = record
            gap = max(gap, contacts(group, p, tri, links))
            if run and report["留空"]:
                item = separation(group, p, report["留空"])
                if margin is None or margin["余量mm"] > item["余量mm"]:
                    margin = dict(item, 帧=1 + n * 0.5)
            audit.add(p)
            inspect(
                group, p, tri, isolate=isolate, single=(bool(audit.limits) or n == 0 or n == len(seq) - 1)
            )
        except ValueError as exc:
            raise ValueError(f"第 {1 + 0.5 * n} 帧 {exc}") from exc
        marks.append(fingerprint(p))
        rigid = audit.rigid
        if j:
            continue
        error = max(error, float(abs(p - seq[i]).max()))
        q, _ = evaluated(guide, dg, unit)
        start = 0
        for t in group.parts.values():
            head = t.guide
            if t.name in guides:
                head = guides[t.name][i]
            end = start + len(head)
            control = max(control, float(abs(q[start:end] - head).max()))
            start = end
    scene.frame_set(1)
    p, _ = evaluated(ob, c.evaluated_depsgraph_get(), unit)
    check(
        fingerprint(p) == marks[0] and max(error, rigid, control) < 0.001,
        f"回位或位置超差 {error:.6f} / {rigid:.6f} / {control:.6f}",
    )
    return dict(
        sha256=sha(model),
        配方摘要=digest(spec),
        联动摘要=digest(run),
        帧数=len(seq),
        刚性与隔离采样数=len(marks),
        内部相穿对=0,
        内部采样帧=[1 + 0.5 * n for n in range(len(marks))]
        if audit.limits
        else ([1, 1 + (len(seq) - 1) * 0.5] if run else [1]),
        柔链边长比=audit.bounds,
        隔离层相穿对=0,
        连接数=len(links),
        连接峰距mm=gap,
        最小留空余量=margin,
        摆件最小余量=avoided,
        隔离层对=isolate,
        刚性边长峰差mm=rigid,
        求值峰差mm=error,
        引导峰差mm=control,
        原生曲线=curves,
        骨数=len(tracks),
        逐样摘要=digest(marks),
        回位=True,
    )


def main():
    import bpy

    from plugin_test import installed

    filename, op, key = sys.argv[sys.argv.index("--") + 1 :]
    src = Path(filename)
    record = json.loads(src.read_bytes())
    model = src.with_suffix(".blend")
    check(bpy.app.background and op in ("构建", "复开"), "请从座舱调用")
    if op == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        args = bpy.context, kit, record["组"], record["动态"], model
        if op == "构建":
            create(*args)
        else:
            atomic(src.parent / "readback.json", dict(audit(*args), 标识=key))


if __name__ == "__main__":
    main()
