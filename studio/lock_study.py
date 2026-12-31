"""Portable hair study with installed add-on playback verification."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.core import check
from morpheion_agentkit.lock_motion import simulate
from morpheion_agentkit.locks import describe
from storage import atomic, canonical, digest, sha


def export(spec, dynamic, field=False):
    from scene_study import export_study

    def verify(rec):
        check(
            rec["帧数"] == (1 if dynamic is None else len(dynamic["帧"]))
            and rec["求值峰差mm"] < 0.001
            and rec["回位"]
            and rec["配方摘要"] == digest(spec)
            and rec["动态摘要"] == digest(dynamic)
            and sorted(rec["层"]) == sorted({row["层"] for row in spec["束组"]}),
            "复开结果不同",
        )

    return export_study("发束", dict(引导=spec, 动态=dynamic, 格架=field), __file__, verify)


def create(c, panel, spec, motion, model, field):
    import bpy
    from mathutils import Euler

    from morpheion_agentkit.lock_mesh import bake

    pairs = panel.import_data(c, spec)
    scene = c.scene
    unit = scene.unit_settings.scale_length * 1000.0
    if motion:
        scene.frame_start = 1
        scene.frame_end = len(motion[1]) if field else len(next(iter(motion.values())))
        scene.render.fps = 24
        if field:
            from morpheion_agentkit.grid_mesh import install

            install(c, *motion, [o for group in pairs.values() for o in group], "发层格架")
        else:
            for name, seq in motion.items():
                bake(pairs[name][0], seq, unit)
        scene.frame_set(1)
    center = []
    from morpheion_agentkit.live import array

    for obj, _ in pairs.values():
        center.append(array(obj.data.vertices, "co", 3))
    points = np.vstack(center)
    location = (points.max(0) + points.min(0)) * 0.5
    size = max(np.ptp(points, axis=0)) * 1.48
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            sp = area.spaces.active
            sp.clip_start = 1e-5
            sp.clip_end = max(1000.0, size * 4.0)
            sp.shading.type = "SOLID"
            sp.shading.light = "STUDIO"
            sp.shading.studio_light = "paint.sl"
            sp.overlay.show_overlays = False
            view = sp.region_3d
            view.view_rotation = Euler((1.45, 0.0, -0.21)).to_quaternion()
            view.view_location = location
            view.view_perspective = "ORTHO"
            view.view_distance = max(0.001, float(size))
    c.view_layer.update()
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "未能保存工程",
    )


def audit(c, model, kit, spec, layers, motion, dynamic, field):
    import bpy

    from morpheion_agentkit.live import array
    from morpheion_agentkit.lock_guard import inspected
    from morpheion_agentkit.lock_mesh import CHECK, GUIDE, SOURCE, UV, buffers, enc, status, take

    check(
        Path(bpy.data.filepath).samefile(model)
        and not bpy.data.texts
        and not bpy.data.libraries
        and len(bpy.data.scenes) == 1
        and len(c.scene.objects) == 2 * len(layers) + int(field),
        "工程对象或外链不同",
    )
    pairs = {o["层"]: (o, o[GUIDE]) for o in c.scene.objects if o.type == "MESH"}
    check(pairs.keys() == layers.keys(), "发层不符")
    unit = c.scene.unit_settings.scale_length * 1000
    for name, locks in layers.items():
        obj, guide = pairs[name]
        check(
            guide.type == "CURVE"
            and guide.hide_render
            and guide.hide_get()
            and len(guide.data.splines) == len(locks)
            and obj[SOURCE] == canonical(dict(束组=[l.spec for l in locks]))
            and status(obj) == obj[CHECK],
            "控制引导或对象指纹不同",
        )
        for sp, t in zip(guide.data.splines, locks):
            check(np.array_equal(take(sp), enc(t.keys, unit)), "引导丢失")
        data = obj.data
        pts, idx, sizes, uv = buffers(locks)
        check(
            np.array_equal(array(data.loops, "vertex_index", 1, "i").ravel(), idx)
            and np.array_equal(array(data.polygons, "loop_total", 1, "i").ravel(), sizes)
            and np.array_equal(array(data.uv_layers[UV].uv, "vector", 2), uv.astype("f"))
            and np.max(abs(array(data.vertices, "co", 3).astype(float) * unit - pts)) < 0.001
            and [g.name for g in obj.vertex_groups] == [t.name for t in locks],
            "顶点、布线、组或 UV 有变化",
        )
    count = 1 if not motion else len(dynamic["帧"])
    check(not motion or c.scene.frame_end == count, "帧数不同")
    lookup = {}
    if field:
        grid, coords = motion
        for name, locks in layers.items():
            lookup[name] = grid.weights(np.vstack([t.points for t in locks]))
    peak = 0.0
    track = []
    for i in [*range(1, count + 1), 1]:
        c.scene.frame_set(i)
        dg = c.evaluated_depsgraph_get()
        frame = {}
        for name, (o, _) in pairs.items():
            if field:
                target = grid.at(coords[i - 1], lookup[name])
            else:
                target = motion[name][i - 1] if motion else np.vstack([t.points for t in layers[name]])
            ob = o.evaluated_get(dg)
            xyz = array(ob.data.vertices, "co", 3).astype(float)
            w = np.array(ob.matrix_world)
            p = (xyz @ w[:3, :3].T + w[:3, 3]) * unit
            triangles = array(ob.data.loop_triangles, "vertices", 3, "i")
            bad = inspected(layers[name], p, triangles)
            check(not bad, f"第 {i} 帧发束自身相穿 " + str(bad))
            peak = max(peak, float(np.max(abs(p - target))))
            import hashlib

            frame[name] = hashlib.sha256(p.tobytes()).hexdigest()
        track.append(frame)
    check(peak < 0.001 and track[0] == track[-1], "真实播放有漂移或回位不符")
    report = dict(
        自身相穿对=0,
        帧数=count,
        层=list(layers),
        求值峰差mm=peak,
        逐帧摘要=digest(track[:-1]),
        回位=True,
        配方摘要=digest(spec),
        动态摘要=digest(dynamic),
        sha256=sha(model),
    )
    panel = kit.lock_panel
    name = next(iter(layers))
    obj, guide = pairs[name]
    panel.select(c, obj)
    if motion:
        check(
            "FINISHED" in bpy.ops.view3d.morpheion_agentkit_locks(action="DRAFT")
            and c.active_object != obj
            and not c.active_object.data.shape_keys,
            "动态层静态副本不可用",
        )
        report["可抽静态层"] = True
    return report


def main():
    import bpy

    from plugin_test import installed

    path, action, key = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(path)
    model = path.with_suffix(".blend")
    raw = json.loads(path.read_bytes())
    spec, dynamic = raw["引导"], raw["动态"]
    layers = describe(spec)
    field = raw["格架"]
    if field:
        from morpheion_agentkit.flow_grid import plan, rigged

        grid, roots, seq, _ = plan(dynamic)
        motion = grid, rigged(grid, roots, seq)
    else:
        motion = simulate(layers, dynamic)[0] if dynamic is not None else None
    check(bpy.app.background and action in ("构建", "复开"), "需从座舱构建")
    if action == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if action == "构建":
            create(bpy.context, kit.lock_panel, spec, motion, model, field)
        else:
            result = audit(bpy.context, model, kit, spec, layers, motion, dynamic, field)
            atomic(path.parent / "readback.json", dict(result, 标识=key))


if __name__ == "__main__":
    main()
