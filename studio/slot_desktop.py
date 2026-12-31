"""Test local and member-based colour forks on the installed desktop."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import lights, module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    case = module(kit, "slot_case")
    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    c.window.scene = bpy.data.scenes.new("分槽试样")
    first = case.create(c)
    lights(c, 3)
    base = mat.state(c, case.brushes())
    before = gs.paint.verify(c, first)
    camera = area.spaces.active
    camera.shading.color_type = "MATERIAL"
    camera.region_3d.view_camera_zoom = 4.0
    path = Path(os.environ["TMPDIR"]) / "parts.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "调色"
    opt = c.window_manager.morpheion_agentkit_grade
    opt.path = str(path)
    yield 1.0
    assert ui.active_panel_category == "调色" and c.active_object == first
    shot("试架")
    yield from click(send, 1101, 180)
    assert opt.token and mat.state(c, case.brushes()) == base and not gs.names(first), opt.message
    shot("试算")
    yield from click(send, 1217, 180)
    assert not opt.token and "已切换" in opt.message, opt.message
    assigned = gs.verify(c, first)
    assert (
        assigned["分出槽数"] == 3
        and assigned["保护槽数"] == 6
        and gs.paint.verify(c, first)["材质"].items() >= before["材质"].items()
    )
    shot("按件装入")
    yield from click(send, 1100, 205)
    r = c.scene.objects["右珠"]
    assert "一致" in opt.message and gs.verify(c, r) == assigned
    c.view_layer.objects.active = r
    yield from click(send, 1220, 205)
    assert mat.state(c, case.brushes()) == base
    shot("单撤")
    opt.path = ""
    r.active_material_index = 2
    opt.ev = 0.3
    yield 0.45
    yield from click(send, 1053, 231)
    assert opt.divide and not opt.token, "未选中仅当前槽"
    yield from click(send, 1100, 180)
    report = json.loads(opt.stats)
    assert (
        opt.token
        and report["分出槽数"] == 1
        and report["保护槽数"] == 8
        and report["分槽"]["独立色"]["槽位"] == [["右珠", 2]]
    )
    shot("仅当前槽")
    opt.alias = "琉璃"
    assert not opt.token
    yield from click(send, 1100, 180)
    yield from click(send, 1217, 180)
    assert (
        "琉璃" in gs.verify(c, first)["分项"]
        and gs.paint.verify(c, r)["对象"]["左珠"] == before["对象"]["左珠"]
    )
    shot("另名")
    c.view_layer.objects.active = first
    yield from click(send, 1220, 205)
    assert mat.state(c, case.brushes()) == base and gs.paint.verify(c, r) == before
    return dict(
        原色复原=True,
        改名清空=True,
        按件槽数=3,
        当前槽数=1,
        实际点击=[
            "按件试算",
            "装入",
            "核对",
            "换件单撤",
            "仅当前槽",
            "试算",
            "另名复算",
            "装入",
            "换件撤回",
        ],
    )
