"""Use the installed sidebar on an isolated viewport and a fresh cloth sample."""

from morpheion_core import json_io as json
import os
from pathlib import Path

from paint_study import module
from review_desktop import click, check_layer


def exercise(c, kit, area, ui, raw, send, shot):
    import bpy
    from mathutils import Quaternion

    case = module(kit, "sway_case")
    hs = module(kit, "transfer_scene")
    c.window.scene = bpy.data.scenes.new("弹片试架")
    ob, arm, rail = case.build(c)
    rg = area.spaces.active
    rg.shading.color_type = "OBJECT"
    rg.overlay.show_overlays = False
    rg.region_3d.view_distance = 0.66
    rg.region_3d.view_location = (0.0, 0.0, -0.014)
    rg.region_3d.view_rotation = Quaternion((0.70710678, 0.70710678, 0.0, 0.0))
    rg.region_3d.view_perspective = "ORTHO"
    c.scene.frame_set(9, subframe=0.5)
    loc = c.scene.frame_current_final
    base = hs.source(c, hs.objects(c, raw["配方"]["成员"]), False)
    path = Path(os.environ["TMPDIR"]) / "transfer.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "转移"
    opt = c.window_manager.morpheion_agentkit_transfer
    opt.path = str(path)
    yield 1.0
    assert ui.active_panel_category == "转移" and ob == c.active_object
    shot("原片")
    yield from click(send, 1100, 180)
    yield 0.55
    assert (
        opt.token
        and "已恢复" in opt.message
        and c.scene.frame_current_final == loc
        and hs.source(c, hs.objects(c, raw["配方"]["成员"]), False) == base
    ), opt.message
    opt.amount = 0.92
    saved = yield from check_layer(c, opt, hs, ob, loc, send, shot)
    yield from click(send, 1255, 205)
    yield 0.4
    assert "已撤" in opt.message and hs.source(c, hs.objects(c, raw["配方"]["成员"]), False) == base, (
        opt.message
    )
    shot("单撤")
    opt.path = ""
    opt.amount = 1.0
    opt.root = (0, 0, 158)
    opt.axis = (0, 0, -1)
    opt.mode = "轴向"
    opt.method = "SWAY"
    opt.src = arm
    opt.old = "FKO_摆杆"
    opt.limits = (43, 308)
    opt.tip = (0, 0, -150)
    opt.limit = 38.0
    yield 0.3
    yield from click(send, 1100, 180)
    yield 0.5
    assert opt.token and json.loads(opt.stats)["时刻数"] == 65 and len(ob.modifiers) == 1, opt.message
    shot("手调")
    return dict(
        实际点击=["试算", "改倍率复算", "装入", "复测", "峰帧", "撤回", "选件柔摆手调试算"],
        撤回一致=True,
        调参清空=True,
        峰帧=saved["峰帧"],
        时钟复原=True,
    )
