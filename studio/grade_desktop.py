"""Exercise the palette controls, the shared-source guard and a rollback via another member."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import lights, module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    scene = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    case = module(kit, "grade_case")
    c.window.scene = bpy.data.scenes.new("材质配方")
    brushes = mat.programs(case.sample())
    first = mat.build(c, brushes)
    scene.paint.apply(c, mat.plan(brushes))
    lights(c, len(brushes))
    base = mat.state(c, brushes)
    camera = area.spaces.active
    camera.overlay.show_overlays = False
    camera.shading.color_type = "MATERIAL"
    camera.region_3d.view_camera_zoom = 6.0
    path = Path(os.environ["TMPDIR"]) / "grade.json"
    multi = "初次" in raw
    path.write_text(json.dumps(raw["初次"] if multi else raw, ensure_ascii=False))
    ui.active_panel_category = "调色"
    opt = c.window_manager.morpheion_agentkit_grade
    opt.path = str(path)
    yield 1.0
    assert ui.active_panel_category == "调色" and c.active_object == first
    shot("试架")
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and mat.state(c, brushes) == base, opt.message
    opt.ev = 0.25
    assert not opt.token
    opt.ev = 0.0
    yield 0.25
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and "已复原" in opt.message, opt.message
    shot("试算")
    yield from click(send, 1217, 180)
    yield 0.5
    assert not opt.token and mat.state(c, brushes) != base and "已切换" in opt.message, opt.message
    shot("装入")
    yield from click(send, 1100, 205)
    yield 0.5
    assert "均一致" in opt.message and scene.verify(c, first)["改动槽数"] == 5, opt.message
    shot("核对")
    if multi:
        identity = mat.state(c, brushes)
        first_key = scene.verify(c, first)["批次"]
        second = path.with_name("第二版.json")
        second.write_text(json.dumps(raw["二次"], ensure_ascii=False))
        opt.path = str(second)
        yield 0.3
        yield from click(send, 1257, 155)
        yield 0.3
        assert opt.next_layer and not opt.token
        yield from click(send, 1100, 180)
        yield 0.55
        assert (
            opt.token and json.loads(opt.stats)["接续"] == first_key and mat.state(c, brushes) == identity
        ), opt.message
        yield from click(send, 1217, 180)
        yield 0.58
        assert (
            not opt.token and scene.verify(c, first)["层数"] == 2 and mat.state(c, brushes) != identity
        ), opt.message
        shot("复调")
        c.view_layer.objects.active = c.scene.objects["珠玉"]
        yield 0.3
        yield from click(send, 1217, 205)
        yield 0.65
        assert mat.state(c, brushes) == identity and scene.verify(c, first)["批次"] == first_key, (
            opt.message
        )
        shot("回到首调")
        opt.next_layer = False
    c.view_layer.objects.active = c.scene.objects["金属"]
    yield 0.25
    yield from click(send, 1217, 205)
    yield 0.4
    assert mat.state(c, brushes) == base and "已恢复" in opt.message, opt.message
    shot("整撤")
    opt.path = ""
    opt.ev = 0.3
    yield 0.35
    yield from click(send, 1100, 180)
    yield 0.45
    assert opt.token and list(json.loads(opt.stats)["分项"]) == ["金属"], opt.message
    return dict(
        实际点击=[
            "表试算",
            "改值复算",
            "装入",
            "核对",
            *(["接续", "次版试算", "再次装入", "换件单撤"] if multi else []),
            "换件撤回",
            "当前材质试算",
        ],
        撤回一致=True,
        调参清空=True,
    )
