"""Drive the installed add-on in the actual independent 3D viewport."""

from morpheion_core import json_io as json
import os
from pathlib import Path

from paint_study import module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    import bpy
    from mathutils import Vector

    case = module(kit, "drape_case")
    scene = module(kit, "drape_scene")
    stage = module(kit, "photo_scene")
    c.window.scene = bpy.data.scenes.new("叠片试片")
    source = case.install(c)
    home = stage.verify(c)
    frame = c.scene.frame_current_final
    path = Path(os.environ["TMPDIR"]) / "drape.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "叠片"
    rg = area.spaces.active
    rg.shading.color_type = "MATERIAL"
    rg.overlay.show_overlays = False
    rg.region_3d.view_distance = 0.51
    rg.region_3d.view_location = (0.0, 0.0, -0.016)
    rg.region_3d.view_rotation = Vector((0.045, -1.0, 0.045)).to_track_quat("Z", "Y")
    rg.region_3d.view_perspective = "ORTHO"
    opt = c.window_manager.morpheion_agentkit_drape
    opt.path = str(path)
    yield 1.0
    assert c.active_object == source and ui.active_panel_category == "叠片"
    shot("原片")
    yield from click(send, 1100, 180)
    assert opt.token and c.scene.frame_current_final == frame and stage.verify(c) == home, opt.message
    shot("试算")
    opt.amount = 1.1
    assert not opt.token
    yield from click(send, 1100, 180)
    assert opt.token, opt.message
    token = opt.token
    yield from click(send, 1217, 180)
    obj = c.active_object
    assert not opt.token and "已装入" in opt.message and obj != source, opt.message
    assert scene.verify(c, obj)["批次"] == token
    shot("装入")
    yield from click(send, 1087, 205)
    assert "一致" in opt.message and c.scene.frame_current_final == frame, opt.message
    shot("复测")
    yield from click(send, 1169, 205)
    assert c.active_object == source and "已选" in opt.message, opt.message
    shot("承载")
    c.view_layer.objects.active = obj
    yield from click(send, 1254, 205)
    assert "已撤回" in opt.message and c.active_object == source and stage.verify(c) == home, opt.message
    shot("单撤")
    opt.path = ""
    opt.layer = "快速试片"
    opt.route = "裁片"
    opt.fall = "L"
    opt.gauze = True
    opt.amount = 1.0
    yield 0.4
    yield from click(send, 1100, 180)
    assert opt.token and json.loads(opt.stats)["时刻"] == 17, opt.message
    shot("手调")
    yield from click(send, 1218, 180)
    assert c.active_object.name == "叠片 · 快速试片" and not opt.token, opt.message
    yield from click(send, 1254, 205)
    assert c.active_object == source and stage.verify(c) == home and c.scene.frame_current_final == frame, (
        opt.message
    )
    # Reuse the centre path as a manually selected open chain.
    opt.fall = "NONE"
    opt.route = "选边"
    rail = raw["配方"]["脊线"]
    wanted = {tuple(sorted(r)) for r in zip(rail, rail[1:])}
    for e in source.data.edges:
        e.select = tuple(sorted(e.vertices)) in wanted
    source.data.update()
    yield 0.45
    yield from click(send, 1100, 180)
    assert opt.token and json.loads(opt.stats)["时刻"] == 17 and stage.verify(c) == home, opt.message
    return dict(
        选边试算=True,
        实测切换=True,
        撤回一致=True,
        实际点击=[
            "试算",
            "调宽复算",
            "装入",
            "复测",
            "选承载",
            "单撤",
            "手调试算",
            "装入叠片",
            "撤叠片",
            "选边试算",
        ],
    )
