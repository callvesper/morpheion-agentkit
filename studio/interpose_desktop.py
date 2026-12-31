"""Drive the installed infill UI from an isolated display."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    case = module(kit, "interpose_case")
    edit = module(kit, "interpose_scene")
    c.window.scene = bpy.data.scenes.new("铰板与盖布")
    data = case.build(c)
    ui.active_panel_category = "补样"
    area.spaces.active.overlay.show_overlays = False
    area.spaces.active.shading.color_type = "OBJECT"
    v = area.spaces.active.region_3d
    v.view_rotation = (0.932, 0.31, -0.08, -0.16)
    v.view_distance = 0.42
    for name, item in data.items():
        item.color = (0.54, 0.25, 0.68, 1.0) if name in ("盖布", "转板") else (0.81, 0.65, 0.26, 1.0)
    opt = c.window_manager.morpheion_agentkit_interpose
    path = Path(os.environ["TMPDIR"]) / "interpose.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    opt.path = str(path)
    c.scene.frame_set(2, subframe=0.5)
    yield 1.0
    assert ui.active_panel_category == "补样"
    check = case.collision(c, data)["统计"]
    assert not check["通过"] and c.active_object == data["盖布"]
    shot("修前")
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and not data["转板"].modifiers, opt.message
    assert case.collision(c, data)["统计"] == check
    shot("试算")
    yield from click(send, 1215, 180)
    yield 0.65
    assert not opt.token and len(data["盖布"].modifiers) == 1, opt.message
    assert case.collision(c, data)["统计"]["通过"]
    shot("装入")
    yield from click(send, 1096, 155)
    assert "核对" in opt.message, opt.message
    yield from click(send, 1220, 155)
    assert c.scene.frame_current_final in (1.5, 2.5)
    assert edit.verify(c, data["转板"])["成员"]["盖布"]["保护点数"] == 28
    shot("定位")
    yield from click(send, 1158, 180)
    yield 0.45
    assert "已撤回" in opt.message and case.collision(c, data)["统计"] == check, opt.message
    shot("撤回")
    return dict(
        实际点击=["试算", "装入", "核对", "峰帧", "撤回"],
        修前异常=check["异常时刻数"],
        修后异常=0,
        单撤一致=True,
    )
