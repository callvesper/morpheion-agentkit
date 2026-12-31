"""Absolute-key overlay test on independent geometry, inside the installed Blender add-on."""

import sys
import time
from pathlib import Path
from unittest.mock import patch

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
            and row["修前"]["异常时刻数"] == 16
            and row["修后"]["通过"]
            and row["修后"]["时刻数"] == 33
            and row["原键保护"]
            and row["单撤一致"]
            and row["试算复原"]
            and row["中断复原"]
            and len(row["拦截"]) >= 8
            and row["盖布保护点"] == 28
            and row["整数帧一致"]
            and row["原生键数"] > 0
            and row["盖布面距下界mm"] >= 0.5,
            "间帧补样记录与预期不符",
        )

    out = export_study("补样", spec, __file__, checked)
    original = Path(out["工程"]).parent / "panel.blend"
    check(not original.is_symlink() and sha(original) == out["冷开"]["原件sha256"], "原片已改")
    return dict(out, 原片=str(original))


def inventory():
    import bpy

    return {
        key: sorted(getattr(bpy.data, key).keys())
        for key in ("objects", "meshes", "shape_keys", "actions", "node_groups", "collections", "armatures")
    }


def reject(fun):
    try:
        fun()
    except ValueError as e:
        return str(e)
    raise AssertionError("预期拦截但未拦截")


def shapes(c, hs, ob, times):
    clock = c.scene.frame_current, c.scene.frame_subframe
    try:
        return digest([hs.fingerprint(hs.read(c, ob, t, 1000.0)) for t in times])
    finally:
        c.scene.frame_set(clock[0], subframe=clock[1])


def snapshot():
    import bpy

    return dict(inventory(), 材料=sorted(bpy.data.materials.keys()), 摄影=sorted(bpy.data.scenes.keys()))


def export_panel(kind, doc, script, checked):
    from scene_study import export_study

    result = export_study(kind, doc, script, checked)
    src = Path(result["工程"]).with_name("source-panel.blend")
    check(src.is_file() and not src.is_symlink() and sha(src) == result["冷开"]["原件sha256"], "保留原片")
    return dict(result, 原片=str(src))


def panel_reset(c, source, stage, home, base):
    check(
        snapshot() == base
        and c.scene.frame_current_final == 3.25
        and c.active_object == source
        and stage.verify(c) == home,
        "回退后物件、机位或时间有变化",
    )


def edit_guard(c, scene, o, errors):
    """Check rejection and restore even when an assertion interrupts the probe."""
    def change(obj, key, value):
        initial = getattr(obj, key)
        setattr(obj, key, value)
        try:
            c.view_layer.update()
            errors.append(reject(lambda: scene.revoke(c, o)))
        finally:
            setattr(obj, key, initial)
            c.view_layer.update()
        try:
            scene.verify(c, o)
        except ValueError as err:
            raise ValueError("回退后仍不同 " + key + " " + str(initial)) from err

    return change


def actual(c, objects):
    import hashlib

    from morpheion_core.live import array

    old = c.scene.frame_current, c.scene.frame_subframe
    h = hashlib.sha256()
    try:
        for i in range(17):
            c.scene.frame_set(1 + i // 8, subframe=(i % 8) * 0.125)
            dg = c.evaluated_depsgraph_get()
            for k in ("转板", "盖布"):
                ob = objects[k]
                v = array(ob.evaluated_get(dg).data.vertices, "co", 3)
                if i % 8 == 0:
                    h.update(v)
                elif k == "盖布":
                    idx = ob.vertex_groups["边排"].index
                    ids = [q.index for q in ob.data.vertices if any(g.group == idx for g in q.groups)]
                    h.update(v[ids])
        return h.hexdigest()
    finally:
        c.scene.frame_set(old[0], subframe=old[1])


def creation(c, kit, spec, path):
    import bpy

    scene = module(kit, "interpose_scene")
    case = module(kit, "interpose_case")
    data = case.build(c)
    source = path.parent / "panel.blend"
    check(
        not source.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(source), compress=True, copy=True),
        "初始试架写入失败",
    )
    timeline = c.scene.frame_current_final
    born = inventory()
    raw = actual(c, data)
    start = case.collision(c, data)
    check(
        start["统计"]["异常时刻数"] == 16 and all(t % 1 for t in start["统计"]["异常时刻"]),
        "整数反例已失效",
    )

    def restored():
        check(
            actual(c, data) == raw
            and c.scene.frame_current_final == timeline
            and inventory() == born
            and case.collision(c, data) == start,
            "失败或试算后原现场未复原",
        )

    trial = scene.evaluate(c, data, spec)
    restored()
    trace = []

    def stop(c, objects, r):
        c.scene.frame_set(1, subframe=0.75)
        return False

    reject(lambda: scene.evaluate(c, data, spec, install=True, expected=trial["批次"], validator=stop))
    restored()
    previous = scene.delta.wire

    def interrupt(g, o):
        previous(g, o)
        trace.append(1)
        if len(trace) == 2:
            raise ValueError("模拟创建第二个节点组时中断")

    with patch.object(scene.delta, "wire", side_effect=interrupt):
        reject(lambda: scene.evaluate(c, data, spec, install=True))
    check(len(trace) == 2, "没有进入多件中断现场")
    restored()
    data["托台"].delta_location.z = 0.0001
    reject(lambda: scene.evaluate(c, data, spec, install=True, expected=trial["批次"]))
    data["托台"].delta_location.z = 0.0
    c.view_layer.update()
    restored()
    t0 = time.monotonic()
    success = scene.evaluate(c, data, spec, install=True, expected=trial["批次"])
    elapsed = time.monotonic() - t0
    good = case.collision(c, data)
    check(
        good["统计"]["通过"]
        and actual(c, data) == raw
        and success["对象"] == trial["对象"]
        and c.scene.frame_current_final == timeline,
        "保护点、初始帧或穿插检查失败",
    )
    c.scene["补样对照"] = canonical(
        dict(
            库存=born,
            原帧=timeline,
            保护=raw,
            修前=start["统计"],
            修后=good["统计"],
            读回=success,
            秒=round(elapsed, 5),
        )
    )
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "保存补样试片失败",
    )


def guards(c, scene, items, spec):
    out = {}
    anchor = items["转板"]
    ob = items["盖布"]
    mod, g, work, keys = scene.delta.patch(ob)

    def change(title, item, field, new):
        old = getattr(item, field)
        setattr(item, field, new)
        try:
            out[title] = reject(lambda: scene.revoke(c, anchor))
            check(len(anchor.modifiers) == len(ob.modifiers) == 1, "部分撤回")
        finally:
            setattr(item, field, old)

    change("原键", ob.data.shape_keys.key_blocks[1].points[0].co, "z", 0.216)
    change("原时间", ob.data.shape_keys.animation_data.action.fcurves[0].keyframe_points[1].co, "y", 20.2)
    change("补量", keys.key_blocks[1].points[0].co, "x", 0.003)
    change("补量曲线", keys.animation_data.action.fcurves[0].keyframe_points[0], "interpolation", "BEZIER")
    change("视口停用", mod, "show_viewport", False)
    change("渲染停用", mod, "show_render", False)
    change("节点静音", g.nodes["同号采样"], "mute", True)
    change("节点另用", g, "use_fake_user", True)
    change("辅助网格另用", work.data, "use_fake_user", True)
    change("场景单位", c.scene.unit_settings, "scale_length", 0.2)
    out["重复写入"] = reject(lambda: scene.evaluate(c, items, spec, install=True))
    scene.verify(c, ob)
    return out


def cold(c, kit, spec, path):
    case = module(kit, "interpose_case")
    scene = module(kit, "interpose_scene")
    data = json.loads(c.scene["补样对照"])
    items = {k: c.scene.objects[k] for k in ("转板", "盖布", "托台", "铰轴")}
    info = scene.verify(c, items["盖布"])
    check(
        info["批次"] == data["读回"]["批次"]
        and data["保护"] == actual(c, items)
        and case.collision(c, items)["统计"] == data["修后"],
        "复开补量层或几何不同",
    )
    evidence = guards(c, scene, items, spec)
    back = scene.revoke(c, items["转板"])
    check(
        back["撤回件数"] == 2
        and data["库存"] == inventory()
        and c.scene.frame_current_final == data["原帧"]
        and actual(c, items) == data["保护"]
        and case.collision(c, items)["统计"] == data["修前"],
        "撤回不同",
    )
    return dict(
        sha256=sha(path),
        原件sha256=sha(path.parent / "panel.blend"),
        输入=digest(spec),
        修前=data["修前"],
        修后=data["修后"],
        原生键数=back["撤回键数"],
        盖布保护点=info["成员"]["盖布"]["保护点数"],
        盖布面距下界mm=info["成员"]["盖布"]["面距下界mm"],
        原键保护=True,
        单撤一致=True,
        中断复原=True,
        试算复原=True,
        整数帧一致=True,
        装入复查秒=data["秒"],
        拦截=evidence,
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold)
