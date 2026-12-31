"""Exercise both optical material paths with the installed Blender add-on."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import lights, module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    case = module(kit, "glass_case")
    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    c.window.scene = bpy.data.scenes.new("透光标定")
    brushes = case.brushes()
    mat.build(c, brushes)
    lights(c, 3)
    case.card(c)
    gs.paint.apply(c, mat.plan(brushes))
    first = c.scene.objects["弯片"]
    c.view_layer.objects.active = first
    base = mat.state(c, brushes)
    camera = area.spaces.active
    camera.shading.color_type = "MATERIAL"
    camera.region_3d.view_camera_zoom = 4.0
    path = Path(os.environ["TMPDIR"]) / "glass.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "调色"
    opt = c.window_manager.morpheion_agentkit_grade
    opt.path = str(path)
    yield 1.0
    assert ui.active_panel_category == "调色" and c.active_object == first
    shot("原片")
    yield from click(send, 1101, 180)
    assert opt.token and mat.state(c, brushes) == base and not gs.names(first), opt.message
    shot("试算")
    yield from click(send, 1217, 180)
    assert not opt.token and "已切换" in opt.message, opt.message
    assigned = gs.verify(c, first)
    assert assigned["改动槽数"] == 2 and assigned["保护材质数"] == 1

    def material(obj):
        return json.loads(obj.active_material[gs.paint.TAG])["材料"]

    cloth = c.scene.objects["褶布"]
    assert material(first)["透光"]["类型"] == "薄玻璃" and material(cloth)["透光"]["类型"] == "纱"
    shot("装入")
    yield from click(send, 1100, 205)
    assert "一致" in opt.message and gs.verify(c, cloth) == assigned
    c.view_layer.objects.active = cloth
    yield from click(send, 1220, 205)
    assert mat.state(c, brushes) == base
    shot("撤回")
    opt.path = ""
    yield 0.55
    yield from click(send, 1053, 257)
    assert opt.optic and not opt.token, "未选中透光"
    yield from click(send, 1100, 180)
    assert opt.token and gs.paint.TAG in cloth.active_material, opt.message
    opt.coverage = 0.32
    opt.method = "叠显"
    assert not opt.token
    yield from click(send, 1100, 180)
    assert opt.token and json.loads(opt.stats)["改动槽数"] == 1
    yield from click(send, 1217, 180)
    assert not opt.token and "已切换" in opt.message, opt.message
    cfg = material(cloth)
    assert cfg["透光"]["类型"] == "纱" and cfg["透光"]["合成"] == "叠显"
    assert cloth.active_material.use_transparency_overlap and abs(cfg["不透明度"] - 0.32) < 1.0e-6
    assert "透光" not in material(first)
    shot("直接调节")
    yield from click(send, 1220, 205)
    assert mat.state(c, brushes) == base
    c.view_layer.objects.active = first
    yield from click(send, 1100, 180)
    assert opt.token, opt.message
    yield from click(send, 1217, 180)
    assert material(first)["透光"]["类型"] == "薄玻璃"
    yield from click(send, 1220, 205)
    assert mat.state(c, brushes) == base
    return dict(
        程序调节=2,
        侧栏识别=["薄玻璃", "纱"],
        恢复原件=True,
        实际点击=[
            "试算",
            "装入",
            "核对",
            "跨件单撤",
            "启用透光",
            "试算纱",
            "改密度与合成后试算",
            "装入",
            "单撤",
            "试算薄玻璃",
            "装入",
            "单撤",
        ],
    )
