"""Exercise the installed response panel through actual Blender clicks."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    sample = module(kit, "response_case")
    scene = module(kit, "response_scene")
    src = bpy.data.scenes.new("挡片复看")
    c.window.scene = src
    rig = sample.build(c, raw)
    r = sample.Response(raw)
    base = sample.measure(c, rig, r, active=False)
    orig = rig.animation_data.action
    space = area.spaces.active
    space.overlay.show_overlays = False
    space.shading.color_type = "OBJECT"
    space.region_3d.view_location = (0, 0, 0.025)
    space.region_3d.view_distance = 0.49
    space.region_3d.view_rotation = (0.905, 0.398, -0.09, -0.12)
    ui.active_panel_category = "联动"
    opt = c.window_manager.morpheion_agentkit_response
    p = Path(os.environ["TMPDIR"]) / "response.json"
    p.write_text(json.dumps(raw, ensure_ascii=False))
    opt.source = str(p)
    yield 1.1
    assert c.active_object == rig and ui.active_panel_category == "联动"
    shot("原动作")
    yield from click(send, 1093, 258)
    yield 0.45
    assert opt.receipt and scene.BACK not in rig and orig == rig.animation_data.action, opt.message
    assert sample.measure(c, rig, r, active=False) == base
    shot("试算")
    opt.delay = 0.5
    assert not opt.receipt
    opt.delay = 0.0
    yield 0.22
    yield from click(send, 1093, 258)
    yield 0.3
    assert opt.receipt
    yield from click(send, 1221, 258)
    yield 0.6
    assert rig[scene.BACK] == orig and scene.verify(c, rig)["改键数"] > 0
    peak = sample.measure(c, rig, r)
    assert peak["几何"]["风标"] == base["几何"]["风标"]
    shot("装入")
    yield from click(send, 1091, 180)
    yield 0.35
    assert "通过" in opt.message, opt.message
    yield from click(send, 1223, 180)
    yield 0.35
    t = c.scene.frame_current
    assert t == 20, opt.message
    shot("峰帧")
    yield from click(send, 1163, 205)
    yield 0.45
    assert scene.BACK not in rig and scene.ATTR not in rig and rig.animation_data.action == orig
    assert sample.measure(c, rig, r, active=False) == base and c.scene.frame_current_final == t
    shot("撤回")
    return dict(
        实际点击=["试算", "再算", "装入", "核对", "到峰帧", "撤回"],
        单撤一致=True,
        保护风标=True,
        峰帧=t,
        过期清除=True,
        复看时刻=peak["时刻"],
        峰差mm=peak["峰差mm"],
    )
