"""Drive real buttons inside the disposable X display used by the package test."""

import importlib

import bpy
import numpy as np
from mathutils import Euler

from morpheion_agentkit.live import Frame
from morpheion_agentkit.workbench import fingerprint
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    from morpheion_agentkit.bend_case import Case

    demo = importlib.import_module(kit.__name__ + ".bend_demo")
    panel = kit.bend_panel
    c.window.scene = bpy.data.scenes.new("关节 · 隔离桌面")
    case = Case(raw)
    obj = demo.make(c, case)
    original = fingerprint(obj.data)
    c.scene.frame_set(9)
    p = Frame(c).get(obj.name)["v"]
    view = area.spaces.active.region_3d
    view.view_location = (p.max(0) + p.min(0)) * 0.0005
    view.view_distance = np.ptp(p, axis=0).max() * 0.00176
    view.view_rotation = Euler((1.48, 0.03, 0.1)).to_quaternion()
    cfg = panel.settings(c, case.controls())
    ui.active_panel_category = "关节"
    yield 0.82
    assert ui.active_panel_category == "关节"
    yield from click(send, 1053, 128)
    assert cfg.note and not obj.data.shape_keys, "未点中诊断"
    assert fingerprint(obj.data) == original and c.scene.frame_current == 9
    shot("受压")
    yield from click(send, 1141, 128)
    yield 0.85
    assert obj.data.shape_keys and cfg.note, "未点中应用"
    assert c.active_object == obj and c.scene.frame_current == 9
    q = Frame(c).get(obj.name)["v"]
    assert np.array_equal(p[case.frozen], q[case.frozen])
    assert abs(q - p).max() > 0.5
    shot("补形")
    yield from click(send, 1223, 128)
    yield 0.6
    assert not obj.data.shape_keys and fingerprint(obj.data) == original, "未点中撤回"
    assert np.array_equal(p, Frame(c).get(obj.name)["v"])
    shot("还原")
    from unittest.mock import patch

    replay = importlib.import_module(kit.__name__ + ".bend_replay")
    v = np.array(
        [
            [0.0, 0.0, 0.0],
            [0.0, 2.0, 0.0],
            [2.0, 0.0, 0.0],
            [0.6, 0.9, 1.0],
            [0.6, 0.9, -1.0],
            [0.3, 0.1, 0.0],
        ]
    )
    contact = replay.Contact(np.array([[0, 1, 2], [3, 4, 5]]), 6, [0])
    assert contact.find(v) == [[0, 1]]
    with patch.object(replay.Contact, "find", return_value=[[7, 12]]):
        try:
            panel.evaluate(c, [case.controls()], install=True)
        except ValueError as exc:
            assert "相穿" in str(exc), str(exc)
        else:
            raise AssertionError("接触故障没有拦截")
    assert not obj.data.shape_keys and fingerprint(obj.data) == original
    assert np.array_equal(p, Frame(c).get(obj.name)["v"])
    batch = yield from serial(c, kit, demo, area, ui, send, shot)
    return dict(
        串联=batch,
        相穿检测=True,
        回装失败复原=True,
        实际点击=["诊断", "应用", "撤回"],
        原网格一致=True,
        保护点一致=True,
        保持当前帧=True,
        最大差mm=float(np.linalg.norm(q - p, axis=1).max()),
    )


def serial(c, kit, demo, area, ui, send, shot):
    from mathutils import Quaternion

    from morpheion_agentkit.bend_case import Case, example

    c.window.scene = bpy.data.scenes.new("关节 · 串联")
    spec = example()
    p = np.array(spec["点mm"])
    z = p[:, 2]

    def ramp(center):
        u = np.clip(0.5 + (z - center) / 74.0, 0.0, 1.0)
        return u * u * (3.0 - 2.0 * u)

    mid, end = ramp(-45.0), ramp(45.0)
    spec["远端权重"] = mid.tolist()
    spec["弯角度"] = [a * 0.68 for a in spec["弯角度"]]
    spec["参数"].update(中心mm=[0.0, 0.0, -45.0], 范围mm=[68.0, 66.0, 42.0])
    case = Case(spec)
    obj = demo.make(c, case)
    rig = obj.modifiers[0].object
    obj.select_set(False)
    rig.select_set(True)
    c.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    middle = rig.data.edit_bones["远端"]
    middle.tail = (0.0, 0.0, 0.045)
    tip = rig.data.edit_bones.new("末端")
    tip.parent = middle
    tip.head = middle.tail
    tip.tail = (0.0, 0.0, 0.125)
    tip.use_connect = True
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.vertex_groups.remove(obj.vertex_groups["远端"])
    demo.group(obj, "远端", mid - end)
    demo.group(obj, "末端", end)
    child = rig.pose.bones["末端"]
    child.rotation_mode = "QUATERNION"
    for k, a in enumerate(spec["弯角度"], 1):
        child.rotation_quaternion = Quaternion((-1.0, 0.0, 0.0), float(np.radians(a * 0.86)))
        child.keyframe_insert(data_path="rotation_quaternion", frame=k)
    rig.select_set(False)
    obj.select_set(True)
    c.view_layer.objects.active = obj
    c.scene.frame_set(9)
    c.view_layer.update()
    before = Frame(c).get(obj.name)["v"]
    initial = fingerprint(obj.data)
    panel = kit.bend_panel
    cfg = panel.settings(c, case.controls())
    ui.active_panel_category = "关节"
    view = area.spaces.active.region_3d
    view.view_location = (before.max(0) + before.min(0)) * 0.0005
    view.view_distance = np.ptp(before, axis=0).max() * 0.00191
    view.view_rotation = Euler((1.12, 0.02, -0.58)).to_quaternion()
    yield 0.92
    yield from click(send, 1090, 181)
    assert cfg.queue, "未加入第一个关节"
    cfg.distal = "末端"
    cfg.inside = (0.0, 1.0, 0.0)
    yield 0.52
    yield from click(send, 1141, 128)
    yield 0.95
    assert obj.data.shape_keys and cfg.note, "未写入串联补形"
    item = panel.bend_keys.verify(obj, frame=9)
    assert len(item["参数"]["参数"]["关节"]) == 2
    q = Frame(c).get(obj.name)["v"]
    assert np.array_equal(before[case.frozen], q[case.frozen])
    changes = [float(np.max(abs((q - before)[abs(z - k) < 18.0]))) for k in (-45.0, 45.0)]
    assert min(changes) > 0.25
    shot("双关节")
    yield from click(send, 1223, 128)
    yield 0.76
    assert not obj.data.shape_keys and fingerprint(obj.data) == initial
    assert np.array_equal(before, Frame(c).get(obj.name)["v"])
    return dict(同时修正=2, 最大坐标差mm=changes, 实际点击=["加入清单", "应用", "撤回"], 姿势还原=True)
