"""Verify the actual sidebar, including invalidating a stale preview and group rollback."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    case = module(kit, "groom_case")
    scene = module(kit, "groom_scene")
    c.window.scene = bpy.data.scenes.new("叠束试架")
    objects = case.build(c)
    space = area.spaces.active
    space.overlay.show_overlays = False
    space.shading.color_type = "OBJECT"
    region = space.region_3d
    region.view_location = (0.004, 0.0, -0.1)
    region.view_distance = 0.32
    from mathutils import Vector

    region.view_rotation = Vector((-0.34, -1.0, -0.16)).to_track_quat("-Z", "Y")
    path = Path(os.environ["TMPDIR"]) / "groom.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "梳理"
    opt = c.window_manager.morpheion_agentkit_groom
    opt.path = str(path)
    c.scene.frame_set(1, subframe=0.25)
    yield 1.0
    assert ui.active_panel_category == "梳理" and c.active_object == objects[0]
    shot("试架")
    yield from click(send, 1100, 230)
    yield 0.4
    probe = json.loads(opt.stats)
    assert not opt.token and probe["遮挡"]["背向透出"]["遮挡环数"] > 0
    assert all(d["可试算"] for d in probe["分层"].values())
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and not any(o.modifiers for o in objects), opt.message
    opt.gain = 0.95
    assert not opt.token
    opt.gain = 1.0
    yield 0.25
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and "已复原" in opt.message
    shot("试算")
    yield from click(send, 1217, 180)
    yield 0.4
    assert not opt.token and scene.ATTR in objects[0] and c.scene.frame_current_final == 1.25, opt.message
    shot("装入")
    yield from click(send, 1100, 205)
    yield 0.4
    assert "已复测" in opt.message and scene.inspect(c, objects[0])["背向透出"]["遮挡环数"] == 0, (
        opt.message
    )
    shot("核对")
    c.view_layer.objects.active = objects[1]
    yield 0.35
    yield from click(send, 1217, 205)
    yield 0.35
    assert not any(o.modifiers or scene.ATTR in o for o in objects) and "已撤回" in opt.message, opt.message
    shot("整撤")
    opt.path = ""
    c.view_layer.objects.active = objects[0]
    objects[0].vertex_groups.active_index = objects[0].vertex_groups["青弧"].index
    opt.pos = 54.0
    opt.radius = 38.0
    opt.width = 0.85
    opt.roll = 4.0
    opt.move = (1.0, 3.0, 0.75)
    yield 0.3
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and not any(o.modifiers for o in objects), opt.message
    opt.choice = "边线"
    assert not opt.token
    opt.choice = "青弧"
    yield 0.2
    yield from click(send, 1100, 180)
    yield from click(send, 1217, 180)
    yield 0.3
    assert scene.verify(c, objects[0])["指定束数"] == 1 and not objects[1].modifiers
    shot("单束")
    yield from click(send, 1217, 205)
    yield 0.3
    assert not any(o.modifiers or scene.ATTR in o for o in objects) and c.scene.frame_current_final == 1.25
    return dict(
        实际点击=["诊断", "试算", "调参后复算", "装入", "复测", "从随束撤回", "活动顶点组", "点名单束", "单撤"],
        时钟复原=True,
        调参清空=True,
        撤回一致=True,
    )
