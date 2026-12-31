"""Isolated Blender UI smoke test for guide editing."""

import bpy
import numpy as np
from mathutils import Euler

from morpheion_agentkit.live import array
from morpheion_agentkit.workbench import fingerprint
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    panel = kit.lock_panel
    obj, guide = next(iter(panel.import_data(c, raw).values()))
    name = obj.name
    initial = fingerprint(obj.data)
    first = fingerprint(guide.data)
    root = array(obj.data.vertices, "co", 3)[:168].copy()
    view = area.spaces.active.region_3d
    view.view_distance = 0.122
    view.view_rotation = Euler((1.44, 0.0, -0.16)).to_quaternion()
    area.spaces.active.overlay.show_overlays = True
    ui.active_panel_category = "发束"
    yield 0.85
    assert ui.active_panel_category == "发束"
    yield from click(send, 1098, 180)
    assert c.active_object == guide and not guide.hide_get(), "未选择引导"
    shot("引导")
    guide.data.splines[0].points[3].co.x += 0.0045
    guide.data.splines[0].points[3].radius *= 0.7
    guide.data.update_tag()
    yield 0.35
    yield from click(send, 1098, 202)
    assert c.active_object == obj and guide.hide_get() and fingerprint(obj.data) != initial, "未能更新"
    assert np.array_equal(root, array(obj.data.vertices, "co", 3)[:168]), "发根已变"
    shot("更新")
    yield from click(send, 1214, 202)
    assert initial == fingerprint(obj.data) and first == fingerprint(guide.data), "撤回不符"
    shot("复原")
    yield from click(send, 1120, 225)
    assert c.active_object != obj and fingerprint(c.active_object.data) == initial, "未生成同形副本"
    send("key", "ctrl+z")
    yield 0.85
    assert len([o for o in c.scene.objects if o.get("生成器") == panel.link.OWNER]) == 4
    assert fingerprint(c.scene.objects[name].data) == initial
    # Reacquire datablocks after a Blender undo and protect both tracked data types.
    obj = c.scene.objects[name]
    guide = obj[panel.link.GUIDE]
    panel.select(c, obj)
    rejects = []
    for item, key, kind in (
        (guide.data.splines[0].points[0], "co", "固定根"),
        (obj.data.vertices[12], "co", "手改网格"),
        (obj.data.uv_layers.active.uv[17], "vector", "手改角点UV"),
    ):
        old = getattr(item, key)[0]
        getattr(item, key)[0] = old + 0.002
        current = (fingerprint(guide.data), fingerprint(obj.data))
        try:
            panel.link.edit(c)
        except ValueError as exc:
            assert ("发根" if kind == "固定根" else "手改") in str(exc), str(exc)
            assert current == (fingerprint(guide.data), fingerprint(obj.data)), "拦截时覆盖了手改"
            rejects.append(kind)
        else:
            raise AssertionError("未保护 " + kind)
        getattr(item, key)[0] = old
    assert fingerprint(obj.data) == initial and fingerprint(guide.data) == first
    from morpheion_agentkit.lock_guard import selected

    anchor = bpy.data.meshes.new("锚面")
    support = bpy.data.objects.new("锚面", anchor)
    c.scene.collection.objects.link(support)
    anchor.from_pydata(
        [(-0.05, -0.02, 0.037), (0.05, -0.02, 0.037), (0.05, 0.02, 0.037), (-0.05, 0.02, 0.037)],
        [],
        [[0, 1, 2, 3]],
    )
    anchor.update()
    panel.select(c, support)
    for o in c.scene.objects:
        if o.get("生成器") == panel.link.OWNER and o.type == "MESH":
            o.select_set(True)
    c.view_layer.update()
    report = selected(c)
    assert report["未接入"] == ["细丝"] and report["直接"] == 2, report
    assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_locks_roots()
    support.location.z = -0.006
    c.view_layer.update()
    assert selected(c)["直接"] == 3
    bpy.data.objects.remove(support, do_unlink=True)
    bpy.data.meshes.remove(anchor)
    panel.select(c, obj)
    before = [set(g.keys()) for g in (bpy.data.objects, bpy.data.meshes, bpy.data.curves)]
    crossed = dict(
        名称="交叠",
        层="错误层",
        横点=8,
        分段=6,
        宽向=[0.0, 1.0, 0.0],
        路径=[[x, 0.0, z, 1.0, 1.0, 0.0] for x, z in [(-12, 10), (12, -10), (-12, -10), (12, 10)]],
    )
    try:
        panel.import_data(c, dict(束组=[raw["束组"][0], crossed]))
    except ValueError as exc:
        assert "非邻面相穿" in str(exc), str(exc)
    else:
        raise AssertionError("未阻止自交")
    assert before == [set(g.keys()) for g in (bpy.data.objects, bpy.data.meshes, bpy.data.curves)], (
        "失败批次有残留"
    )
    # Load a recipe written by the installed operator. Exercise a driven, bone-mounted copy.
    import copy
    import importlib
    import tempfile
    from pathlib import Path

    follow = importlib.import_module(kit.__name__ + ".lock_follow")
    from morpheion_agentkit.lock_guard import evaluated

    with tempfile.TemporaryDirectory() as d:
        path = str(Path(d) / "output.json")
        file = bpy.ops.view3d.morpheion_agentkit_locks_file
        assert "FINISHED" in file(action="SAVE", filepath=path)
        assert "FINISHED" in file(action="ADD", filepath=path)
        made = c.active_object
        assert made != obj and fingerprint(made.data) == initial
    ctrl = made[panel.link.GUIDE]
    rig = bpy.data.objects.new("试骨", bpy.data.armatures.new("试骨"))
    c.scene.collection.objects.link(rig)
    panel.select(c, rig)
    bpy.ops.object.mode_set(mode="EDIT")
    joint = rig.data.edit_bones.new("挂点")
    joint.head = (0.0, 0.0, 0.0)
    joint.tail = (0.0, 0.02, 0.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig["控制_推移"] = 0.0
    follow.mount((made, ctrl), rig, "挂点")
    active = panel.describe(raw)
    target = dict(束组=copy.deepcopy(raw["束组"][:2]))
    for row in target["束组"]:
        for q in row["路径"]:
            q[0] += 4.0
    pairs = {"主层": (made, ctrl)}
    assert follow.morph(pairs, active, target, rig, "推移", 1000.0) == ["主层"]
    rig["控制_推移"] = 0.5
    rig.pose.bones["挂点"].location.y = 0.003
    rig.update_tag(refresh={"OBJECT"})
    c.view_layer.update()
    points, _ = evaluated(made, c.evaluated_depsgraph_get(), 1000.0)
    base = np.vstack([t.points for t in active["主层"]])
    error = float(np.max(abs(points - base - [2.0, 3.0, 0.0])))
    assert error < 0.0001, error
    return dict(
        随骨和半档形态峰差mm=error,
        插件配方往返=True,
        定位游离发根=report["未接入"],
        移动承载面后直接=3,
        拒绝自交并回退=True,
        保留现场=rejects,
        实际点击=["显示引导", "更新发层", "撤回一笔", "由引导建静态副本"],
        引导点改动="RNA 调整中段位置和半径",
        根段不变=True,
        撤回一致=True,
        副本原生撤回=True,
    )
