"""Install the separate plug-in and replay both missed contacts and the safeguarded repair."""

import sys
import time
from copy import deepcopy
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
            and row["漏检"] == [1.5, 2.75, 3.25]
            and row["半帧命中"] == [1.5]
            and row["修正后"]["通过"]
            and row["修正后"]["接触时刻数"] == {"导销": 13}
            and row["撤回一致"]
            and row["中途取消"]
            and row["失联拦截"]
            and row["拒绝旧记录"]
            and row["复现时刻"] == [1.5, 2.75, 3.25]
            and row["密排复查"] == 24
            and row["近接复查"] == [True, False, False, False]
            and row["分区复查"]
            and row["额外误接拦截"],
            "碰撞工程样本发生改变",
        )

    return export_study("碰撞", spec, __file__, checked)


def reject(fun):
    try:
        fun()
    except ValueError as err:
        return str(err)
    raise AssertionError("应拒绝此操作")


def crowded(c, kit):
    import bpy

    nodes = module(kit, "contact_case").dense(c)
    api = module(kit, "contact_scene")
    t = c.scene.frame_current_final
    try:
        sim = api.native(c, nodes, dict(时段=[[1, 1, 1]]))
        rec = sim.inspect()
        row = api.replay(c, rec, 1)
        check(len(row["位置"]) == 16 and row["异常组合数"] == 24 and row["严格相穿对"] == 24, "密排试片失效")
        full = api.replay(c, rec, 1, details=True)["详列"]
        check(len(full["位置"]) == len(full["分对"]) == 24 and full["原记录省略"] == 8, "详列有误")
        one = api.replay(c, rec, 1, member="栅24")["详列"]
        check(
            one["位置"] == full["位置"][-1:] and one["候选对"] == 1 and one["位置"][0] not in row["位置"],
            "遗漏末对",
        )
        reject(lambda: sim.replay(rec, 1, stay=True, member="未知"))
        nodes["栅24"].location[2] = 0.0001
        reject(lambda: sim.replay(rec, 1, stay=True, details=True))
        check(c.scene.frame_current_final == t, "密排复现后时钟未复原")
        return len(full["位置"])
    finally:
        for ob in nodes.values():
            m = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            bpy.data.meshes.remove(m)


def proximity(c, kit):
    """Separated bounds in band, too close, too far, then a genuine crossing."""
    import bpy

    api = module(kit, "contact_scene")
    panel = module(kit, "contact_panel")
    spec = dict(时段=[[1, 1, 1]], 装配=[dict(名称="Gap", 要求="近接", 配对=[["A", "B"]], 范围mm=[0.1, 0.4])])
    u = c.scene.unit_settings.scale_length * 1000
    objects = {}
    start = c.scene.frame_current_final
    try:
        for name, points in [
            ("A", [(-6, -4, 0), (6, -4, 0), (0, 6, 0)]),
            ("B", [(0, 0, 0), (1, 0, 1), (0, 1, 1)]),
        ]:
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata([tuple(x / u for x in p) for p in points], [], [(0, 1, 2)])
            mesh.update()
            obj = objects[name] = bpy.data.objects.new(name, mesh)
            c.scene.collection.objects.link(obj)
        api_test = api.native(c, objects, spec)
        loose = api.native(c, objects, dict(spec, 装配=[dict(spec["装配"][0], 范围mm=[0.1, None])]))
        flags = []
        for gap in (0.2, 0.04, 1.2, -0.2):
            objects["B"].location.z = gap / u
            report = api_test.inspect()
            flags.append(report["统计"]["通过"])
            row = api_test.replay(report, 1)
            (record,) = row["近接"]
            check(
                abs(record["间距mm"] - max(0, gap)) < 1.0e-5 and record["达标"] == flags[-1],
                "近接复读间距错误",
            )
            check(bool(row["严格相穿对"]) == (gap < 0), "近接遮蔽相穿")
            if not flags[-1]:
                check(row["失联"] == ["Gap"] and panel.missing(row)[1] == record["最近点mm"], "近接未定位")
            cleared = loose.inspect()
            check(cleared["统计"]["通过"] == (gap >= 0.1), "留空间距误判")
            sample = loose.replay(cleared, 1)
            check(bool(sample["严格相穿对"]) == (gap < 0), "留空遮蔽相穿")
            if gap < 0.1:
                check("≥0.1" in panel.missing(sample)[0], "最小间距未定位")
        check(start == c.scene.frame_current_final, "近接复验改动时钟")
        return flags
    finally:
        for ob in objects.values():
            mesh = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            bpy.data.meshes.remove(mesh)


def check_regions(c, kit):
    """Two sockets on one plate and two pins on one mesh. Exercise the installed path."""
    import bpy

    api = module(kit, "contact_scene")
    u = 1000 * c.scene.unit_settings.scale_length
    objects = {}
    try:
        for key, triangle in [
            ("plate", [(-4, -3, 0), (4, -3, 0), (0, 4, 0)]),
            ("pins", [(0, 0, -1), (1, 0, 1), (0, 1, 1)]),
        ]:
            mesh = bpy.data.meshes.new(key)
            # Interleave vertex indices. Neither vgroup order nor index spans delimit the parts.
            mesh.from_pydata(
                [((x + off) / u, y / u, z / u) for x, y, z in triangle for off in (0, 14)],
                [],
                [(0, 2, 4), (1, 3, 5)],
            )
            mesh.update()
            obj = objects[key] = bpy.data.objects.new(key, mesh)
            c.scene.collection.objects.link(obj)
            for i, k in enumerate(("A", "B")):
                obj.vertex_groups.new(name=k).add([i, i + 2, i + 4], 1, "REPLACE")
        spec = dict(
            时段=[[1, 1, 1]],
            装配=[dict(名称=k, 要求="必接", 配对=[[["plate", k], ["pins", k]]]) for k in ("A", "B")],
        )
        check(api.native(c, objects, spec).inspect()["统计"]["通过"], "同名点组未接合")
        spec["分区"] = {"pins": {"A": {"连通点": 0}, "B": {"连通点": 1}}}
        seq = api.native(c, objects, spec)
        good = seq.inspect()
        check(good["统计"]["通过"] and api.replay(c, good, 1)["失联"] == [], "连通片复现失败")
        pins = objects["pins"]
        for i in (1, 3, 5):
            pins.data.vertices[i].co.x -= 14 / u
        pins.data.update()
        missed = seq.inspect()
        check(
            missed["逐帧"][0]["失联"] == ["B"] and missed["逐帧"][0]["异常对数"] > 0, "其他位置误接掩盖失联"
        )
        reject(lambda: api.replay(c, good, 1))
        for i in (1, 3, 5):
            pins.data.vertices[i].co.x += 14 / u
            pins.data.vertices[i].co.z += 1.2 / u
        pins.data.update()
        spec["装配"][1].update(要求="近接", 范围mm=[0.1, 0.4])
        near = api.native(c, objects, spec).inspect()
        check(near["统计"]["通过"] and near["逐帧"][0]["近接"][0]["三角形对"] == [1, 1], "非连续分区面号丢失")
        spec["分区"]["pins"]["B"]["连通点"] = 2
        reject(lambda: api.native(c, objects, spec).inspect())
        spec["分区"]["pins"]["B"]["连通点"] = 1
        objects["plate"].vertex_groups["B"].add([0], 1, "REPLACE")
        reject(lambda: api.native(c, objects, spec).inspect())
        return True
    finally:
        for ob in objects.values():
            mesh = ob.data
            bpy.data.objects.remove(ob, do_unlink=True)
            bpy.data.meshes.remove(mesh)


def creation(c, kit, spec, path):
    import bpy

    items = module(kit, "contact_case").build(c)
    scene = module(kit, "contact_scene")
    full = scene.native(c, items, spec)
    clock = c.scene.frame_current_final
    stream = full.steps()
    next(stream)
    next(stream)
    stream.close()
    check(c.scene.frame_current_final == clock, "中断后未恢复")
    start = time.monotonic()
    result = full.inspect()
    elapsed = time.monotonic() - start
    check(
        result["统计"]["异常时刻"] == [1.5, 2.75, 3.25] and c.scene.frame_current_final == clock,
        "过渡反例未出现",
    )
    c.scene["碰撞原始记录"] = canonical(dict(用时秒=round(elapsed, 5), 原帧=clock, 报告=result))
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "保存新试架失败",
    )


def cold(c, kit, spec, path):
    import bpy

    scene = module(kit, "contact_scene")
    sample = module(kit, "contact_case")
    rs = module(kit, "response_scene")
    stored = json.loads(c.scene["碰撞原始记录"])
    report = stored["报告"]
    items = {k: c.scene.objects[k] for k in sample.NAMES}
    near = dict(名称="末端", 要求="近接", 配对=[[["扣", "末珠"], "座"]], 范围mm=[1, 20])
    part_spec = dict(时段=[[1, 1, 1]], 装配=[near])
    pair = {k: items[k] for k in ("扣", "座")}
    probe = scene.native(c, pair, part_spec)
    mixed = probe.inspect()
    witness = mixed["逐帧"][0]["近接"][0]
    check(witness["达标"] and not mixed["统计"]["通过"], "合格间距遮蔽了同件另一位置的相穿")
    first = probe.groups["扣"].parts["轴头"].triangles
    check(witness["零件"] == [None, "末珠"] and witness["三角形对"][1] >= first, "近接面号未还原")
    part_spec["装配"].append(spec["装配"][0])
    check(scene.native(c, pair, part_spec).inspect()["统计"]["通过"], "相接与近接不能共存")
    seq = scene.native(c, items, spec)
    clock = stored["原帧"]
    check(seq.inspect() == report and c.scene.frame_current_final == clock, "冷开或恢复时钟失败")
    integer = scene.native(c, items, dict(spec, 时段=[[1, 4, 1]])).inspect()
    half = scene.native(c, items, dict(spec, 时段=[[1, 4, 2]])).inspect()
    check(integer["统计"]["通过"] and half["统计"]["异常时刻"] == [1.5], "基准采样失效")
    events = report["统计"]["异常时刻"]
    repeated = [scene.replay(c, report, t)["时刻"] for t in events]
    pin = scene.replay(c, report, 3.25)
    first = scene.replay(c, report, 1.5)
    check(
        pin["失联"] == ["导销"]
        and not pin["异常对数"]
        and first["严格相穿对"] > 0
        and first["位置"][0]["线段mm"]
        and first["位置"][0]["零件"] == ["端头", "挡头"],
        "无法区分脱开与穿插",
    )
    altered = deepcopy(report)
    altered["逐帧"][2]["位置"][0]["候选对"] += 1
    reject(lambda: scene.replay(c, altered))
    items["止挡"].location.y = 0.05
    reject(lambda: scene.replay(c, report, 1.5, stay=True))
    check(c.scene.frame_current_final == clock, "过期记录影响时钟")
    items["止挡"].location.y = 0.0
    # The second bead touches the same seat, but only the pin was authorized.
    items["座"].location.x = 0.012
    issue = seq.frame(1.0)
    items["座"].location.x = 0.0
    check(
        issue["失联"] == ["导销"] and any("末珠" in x["零件"] for x in issue["位置"]),
        "非装配零件误接被忽略",
    )
    c.scene.frame_set(1, subframe=0.125)
    rig = c.scene.objects["滑槽"]
    old = rig.animation_data.action
    inventory = set(bpy.data.actions)
    trace = []

    def guard(c, rig, response):
        snap = seq.inspect()
        trace.append(snap["统计"]["异常时刻"])
        return scene.require(snap)

    def install():
        return rs.evaluate(c, rig, sample.detour(), install=True, validator=guard)

    reject(install)
    check(
        trace == [[3.25]]
        and set(bpy.data.actions) == inventory
        and rig.animation_data.action == old
        and seq.inspect() == report,
        "未拒绝有失联的联动修改",
    )
    # Repair the latch only in memory. Keep source action and object alive, then restore them.
    d = items["扣"].animation_data
    original = d.action
    temp = original.copy()
    try:
        d.action = temp
        fc = temp.fcurves.find("location", index=2)
        check(fc.keyframe_points[2].co.x == 3.25, "扣件反例曲线已变")
        fc.keyframe_points[2].co.y = 0.0
        fc.update()
        fixed = install()["复查"]
        check(fixed["通过"] and fixed["接触时刻数"] == {"导销": 13}, "修正后仍有遗漏")
        rs.revoke(c, rig)
    finally:
        d.action = original
        bpy.data.actions.remove(temp, do_unlink=False)
    check(
        seq.inspect() == report
        and c.scene.frame_current_final == clock
        and set(bpy.data.actions) == inventory,
        "回退后无法重现故障",
    )
    return dict(
        sha256=sha(path),
        输入=digest(spec),
        漏检=events,
        半帧命中=half["统计"]["异常时刻"],
        复现时刻=repeated,
        初查=report["统计"],
        首发位置=first["位置"][0],
        修正后=fixed,
        失联拦截=True,
        中途取消=True,
        拒绝旧记录=True,
        撤回一致=True,
        额外误接拦截=True,
        分区复查=check_regions(c, kit),
        密排复查=crowded(c, kit),
        近接复查=proximity(c, kit),
        用时秒=stored["用时秒"],
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold)
