"""Real clicks on a three-member rig with a hidden guide."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    case = module(kit, "cohort_case")
    layer = module(kit, "cohort_scene")
    c.window.scene = bpy.data.scenes.new("摆门")
    objects = case.build(c)
    before = case.contact(c, objects)
    area.spaces.active.overlay.show_overlays = False
    area.spaces.active.shading.color_type = "OBJECT"
    objects["转门"].color = (0.16, 0.61, 0.8, 1.0)
    objects["铭牌"].color = (0.93, 0.71, 0.3, 1.0)
    c.scene.objects["销座"].color = (0.65, 0.27, 0.19, 1.0)
    region = area.spaces.active.region_3d
    region.view_location = (0.080, 0.0, 0.0)
    region.view_rotation = (0.951, 0.25, 0.13, 0.12)
    region.view_distance = 0.123
    path = Path(os.environ["TMPDIR"]) / "cohort.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "同移"
    opt = c.window_manager.morpheion_agentkit_cohort
    opt.path = str(path)
    c.scene.frame_set(1, subframe=0.375)
    yield 1.0
    assert ui.active_panel_category == "同移" and c.active_object == objects["转门"]
    shot("试架")
    yield from click(send, 1100, 180)
    yield 0.35
    assert opt.token and case.contact(c, objects) == before, opt.message
    shot("试算")
    yield from click(send, 1217, 180)
    yield 0.45
    assert not opt.token and case.contact(c, objects)["通过"], opt.message
    assert layer.verify(c, objects["引导轴"])["组"]["折页组"]["件数"] == 3
    shot("装入")
    yield from click(send, 1100, 155)
    assert "通过" in opt.message
    yield from click(send, 1217, 155)
    yield 0.3
    assert c.scene.frame_current_final in (1.5, 2.5)
    shot("峰帧")
    c.view_layer.objects.active = objects["铭牌"]
    yield 0.3
    yield from click(send, 1153, 180)
    yield 0.4
    assert "已撤回" in opt.message and case.contact(c, objects) == before
    shot("整撤")
    return dict(实际点击=["试算", "装入", "核对", "到峰帧", "随行件整撤"], 隐件同移=True, 撤回一致=True)
