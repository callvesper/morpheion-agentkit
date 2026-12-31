"""Exercise the distributed dimensional overlay on an isolated Blender desktop."""

from copy import deepcopy
import importlib
from mathutils import Euler
from morpheion_agentkit.routes import canonical
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    panel = kit.measure_panel
    bench = kit.adaptive_panel.workbench
    actuator = importlib.import_module(kit.__name__ + ".actuator")
    pose = importlib.import_module(kit.__name__ + ".pose")
    doc, control, packet = raw["配方"], raw["控制"], raw["实测"]
    group = bench.create(c, doc)
    centers, edits, tests = pose.plan(doc, control)
    actuator.install(group, control, centers, edits)
    for ob in group.parts.values():
        ob.select_set(True)
    c.view_layer.objects.active = group.parts["甲"]
    c.view_layer.update()
    view = area.spaces.active.region_3d
    view.view_distance = 0.012
    view.view_location = (0.003, 0.0, 0.0)
    view.view_rotation = Euler((0.61, -0.1, -0.25)).to_quaternion()
    ui.active_panel_category = "量体"
    cfg = c.window_manager.morpheion_agentkit_measure
    c.window_manager.clipboard = canonical(packet)
    baseline = panel.signatures(c, group.parts)
    yield 0.82
    assert ui.active_panel_category == "量体"
    shot("空栏")
    # Xvfb, 1600 x 1000. Hit the actual panel, never the user's desktop.
    yield from click(send, 1098, 128)
    assert panel.active(c)["mode"] == "贴合", "读取失败"
    shot("最近点")
    yield from click(send, 1140, 154)
    assert cfg.mode == "RING" and not panel.active(c)
    yield from click(send, 1098, 128)
    assert panel.active(c)["mode"] == "围量"
    shot("截面")
    yield from click(send, 1219, 154)
    assert cfg.mode == "SITE" and not panel.active(c)
    yield from click(send, 1098, 128)
    assert panel.active(c)["mode"] == "标志"
    shot("标志")
    yield from click(send, 1210, 128)
    assert panel.active(c) is None
    cfg.mode = "CONTACT"
    false = deepcopy(packet)
    false["分档"][0]["贴合"]["间隙"]["最近点mm"][0][0] += 0.1

    def refused(data):
        try:
            panel.load(c, data)
        except ValueError:
            return True
        return False

    assert refused(false)
    group.parts["乙"].select_set(False)
    assert refused(packet)
    group.parts["乙"].select_set(True)
    yield from click(send, 1098, 128)
    assert panel.active(c)
    actuator.apply(c, group.parts, "甲", edits, centers, *tests[1][1:])
    yield 0.35
    assert not panel.active(c) and refused(packet)
    cfg.frame = 2
    yield from click(send, 1098, 128)
    assert panel.active(c)["text"][0] == "半开"
    shot("半开")
    actuator.reset(c, group.parts, "甲", edits, centers)
    yield 0.3
    assert not panel.active(c) and panel.signatures(c, group.parts) == baseline
    return dict(
        实际点击=["读取剪贴板", "最近点", "截面", "标志", "清除", "半开重读"],
        选错件拒绝=True,
        错档拒绝=True,
        篡改拒绝=True,
        切档清除=True,
        原件不变=True,
    )
