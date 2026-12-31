"""Build an editable garment in an empty scene, then read back the saved motion and material layout."""

import importlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.cloth_motion import simulate
from morpheion_agentkit.core import check
from storage import atomic, canonical, digest, sha


def export(spec, dynamic):
    from scene_study import export_study

    def verify(rec):
        check(
            rec["帧数"] == (len(dynamic["帧"]) if dynamic else 1)
            and rec["回位"]
            and rec["自身相穿对"] == 0
            and rec["求值峰差mm"] < 0.001
            and rec["配方摘要"] == digest(spec)
            and rec["动态摘要"] == digest(dynamic)
            and rec["片名"] == [x["名称"] for x in spec["裁片"]],
            "复开结果不符",
        )

    return export_study("裁片", dict(衣件=spec, 动态=dynamic), __file__, verify)


def make(c, kit, spec, motion, path):
    import bpy
    from mathutils import Euler

    from morpheion_agentkit.live import array

    obj, guide = kit.cloth_panel.load(c, spec)
    link = kit.cloth_panel.link
    scene = c.scene
    unit = 1000.0 * scene.unit_settings.scale_length
    scene.frame_start = 1
    scene.frame_end = len(motion) if motion is not None else 1
    scene.render.fps = 24
    if motion is not None:
        bake = importlib.import_module(kit.__name__ + ".lock_mesh").bake
        bake(obj, motion, unit)
        obj[link.CHECK] = link.status(obj)
        scene.frame_set(1)
    p = array(obj.data.vertices, "co", 3)
    for area in c.screen.areas:
        if area.type != "VIEW_3D":
            continue
        sp = area.spaces.active
        sp.clip_start = 1.0e-5
        sp.shading.light = "STUDIO"
        sp.shading.studio_light = "paint.sl"
        sp.overlay.show_overlays = True
        sp.overlay.show_floor = False
        sp.overlay.show_axis_x = False
        sp.overlay.show_axis_y = False
        v = sp.region_3d
        v.view_location = (p.min(0) + p.max(0)) * 0.5
        v.view_distance = max(0.002, float(np.ptp(p, axis=0).max()) * 1.37)
        sp.clip_end = max(1000.0, 4.0 * v.view_distance)
        v.view_rotation = Euler((1.45, 0.0, -0.24)).to_quaternion()
        v.view_perspective = "ORTHO"
    c.view_layer.update()
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "未保存衣件",
    )


def audit(c, kit, path, spec, cloth, dynamic, motion):
    import bpy

    from morpheion_agentkit.cloth_contact import closest
    from morpheion_agentkit.continuity import self_crossings
    from morpheion_agentkit.live import array, fingerprint
    from morpheion_agentkit.lock_guard import evaluated

    link = kit.cloth_panel.link
    obj, guide = link.pair(c)
    scene = c.scene
    unit = scene.unit_settings.scale_length * 1000.0
    check(
        path.samefile(bpy.data.filepath)
        and not bpy.data.libraries
        and not bpy.data.texts
        and len(bpy.data.scenes) == 1
        and len(scene.objects) == 2
        and not bpy.data.sounds
        and scene.frame_start == 1
        and scene.frame_end == len(motion)
        and scene.render.fps == 24
        and canonical(link.read(c)) == canonical(spec)
        and guide.hide_get()
        and guide.hide_render
        and not obj.hide_get()
        and not obj.hide_render,
        "衣件冷开身份或引导不符",
    )
    m = obj.data
    check(
        np.array_equal(array(m.vertices, "co", 3), (cloth.skin / unit).astype("f"))
        and np.array_equal(array(m.loops, "vertex_index", 1, "i").ravel(), cloth.faces.ravel())
        and np.array_equal(array(m.uv_layers[link.UV].uv, "vector", 2), cloth.uv.reshape(-1, 2))
        and np.all(array(m.polygons, "loop_total", 1, "i") == 4),
        "内外层、包边或 UV 未还原",
    )
    if dynamic is not None:
        check(
            m.shape_keys
            and len(m.shape_keys.key_blocks) == len(motion) + 1
            and not m.shape_keys.use_relative
            and len(m.shape_keys.animation_data.action.fcurves) == 1,
            "绝对形态或动画曲线缺失",
        )
    else:
        check(not m.shape_keys, "静态试片不应有动画")
    peak = width = seam = keep = 0.0
    gap = None
    table = []
    for frame, ref in enumerate(motion, 1):
        scene.frame_set(frame)
        p, f = evaluated(obj, c.evaluated_depsgraph_get(), unit)
        check(self_crossings(dict(v=p, f=f), limit=1)["严格相穿对"] == 0, f"第 {frame} 帧出现裁片自穿")
        delta = float(abs(p - ref).max())
        peak = max(peak, delta)
        check(peak < 0.001, f"第 {frame} 帧求值差 {peak:.6f} mm")
        if cloth.thickness:
            w = np.linalg.norm(p[cloth.n :] - p[: cloth.n], axis=1)
            width = max(width, float(abs(w - cloth.thickness).max()))
            check(width < 0.001, "求值厚度超差")
        if dynamic and "松弛" in dynamic:
            from morpheion_agentkit.cloth_relax import Relax

            if frame == 1:
                run = Relax(cloth, dynamic["松弛"])
                fixed = run.idx[: run.n]
            raw = np.asarray(dynamic["帧"][frame - 1]["内面mm"])
            keep = max(keep, float(abs(p[fixed] - raw[fixed]).max()))
            check(keep < 0.001, "松弛固定区漂移")
        if dynamic:
            for x, y, z, r in dynamic["帧"][frame - 1].get("障碍球", []):
                center = np.array([x, y, z])
                q, _ = closest(p[f], center)
                nearest = float(np.linalg.norm(q - center, axis=1).min()) - r
                check(
                    nearest >= dynamic.get("保护间隙mm", 0.15) - 0.0005,
                    f"第 {frame} 帧实际三角面保护间隙不足",
                )
                gap = min(gap, nearest) if gap is not None else nearest
        table.append(fingerprint(p))
    scene.frame_set(1)
    start, _ = evaluated(obj, c.evaluated_depsgraph_get(), unit)
    check(fingerprint(start) == table[0], "跳回首帧不一致")
    # Shared vertex IDs on both sides of a seam have one position under every shape key.
    for item in spec.get("缝合", []):
        a, b = [cloth.charts[row[0]].edge(row) for row in (item["甲"], item["乙"])]
        check(np.array_equal(cloth.mapping[a], cloth.mapping[b[::-1]]), "缝边未共用点")
        seam = max(seam, float(abs(start[cloth.mapping[a]] - start[cloth.mapping[b[::-1]]]).max()))
    return dict(
        sha256=sha(path),
        配方摘要=digest(spec),
        动态摘要=digest(dynamic),
        片名=list(cloth.charts),
        帧数=len(table),
        逐帧摘要=digest(table),
        求值峰差mm=peak,
        厚度峰差mm=width,
        缝边离开mm=seam,
        **({"松弛固定峰差mm": keep} if dynamic and "松弛" in dynamic else {}),
        自身相穿对=0,
        求值三角面至球间隙mm=gap,
        回位=True,
    )


def main():
    import bpy

    from plugin_test import installed

    filename, op, key = sys.argv[sys.argv.index("--") + 1 :]
    path = Path(filename)
    dest = path.with_suffix(".blend")
    info = json.loads(path.read_bytes())
    spec, dynamic = info["衣件"], info["动态"]
    cloth = Cloth(spec)
    check(bpy.app.background and op in ("构建", "复开"), "请从座舱运行")
    if op == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if op == "构建":
            motion = (
                None
                if not dynamic
                else importlib.import_module(kit.__name__ + ".cloth_motion").simulate(cloth, dynamic)[0]
            )
            make(bpy.context, kit, spec, motion, dest)
        else:
            motion = [cloth.skin] if not dynamic else simulate(cloth, dynamic)[0]
            record = audit(bpy.context, kit, dest, spec, cloth, dynamic, motion)
            atomic(path.parent / "readback.json", dict(record, 标识=key))


if __name__ == "__main__":
    main()
