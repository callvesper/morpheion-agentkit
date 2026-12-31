"""Use the installed sidebar on an isolated viewport and a fresh cloth sample."""

from morpheion_core import json_io as json
import os
from pathlib import Path

from paint_study import module
from review_desktop import click, check_layer


def exercise(c, kit, area, ui, raw, send, shot):
    import bpy
    from mathutils import Quaternion

    case = module(kit, "hem_case")
    hs = module(kit, "hem_scene")
    c.window.scene = bpy.data.scenes.new("下摆试架")
    ob = case.scene(c)
    rg = area.spaces.active
    rg.overlay.show_overlays = False
    rg.region_3d.view_distance = 0.54
    rg.region_3d.view_location = (0.0, 0.0, -0.014)
    rg.region_3d.view_rotation = Quaternion((0.70710678, 0.70710678, 0.0, 0.0))
    rg.region_3d.view_perspective = "ORTHO"
    c.scene.frame_set(6, subframe=0.25)
    loc = c.scene.frame_current_final
    base = hs.native.reference(c, ob, False)
    path = Path(os.environ["TMPDIR"]) / "hem.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    ui.active_panel_category = "改摆"
    opt = c.window_manager.morpheion_agentkit_hem
    opt.path = str(path)
    yield 1.0
    assert ui.active_panel_category == "改摆" and ob == c.active_object
    shot("原片")
    yield from click(send, 1100, 180)
    yield 0.55
    assert (
        opt.token
        and "已恢复" in opt.message
        and c.scene.frame_current_final == loc
        and hs.native.reference(c, ob, False) == base
    ), opt.message
    opt.amount = 0.75
    saved = yield from check_layer(c, opt, hs, ob, loc, send, shot)
    yield from click(send, 1255, 205)
    yield 0.4
    assert "已撤" in opt.message and hs.native.reference(c, ob, False) == base, opt.message
    shot("单撤")
    opt.path = ""
    opt.amount = 1.0
    opt.width = 1.13
    opt.tilt = 6.0
    yield 0.3
    yield from click(send, 1100, 180)
    yield 0.5
    assert opt.token and json.loads(opt.stats)["时刻"] == 17 and not ob.modifiers, opt.message
    shot("手调")
    return dict(
        实际点击=["试算", "改强度复算", "装入", "复测", "峰帧", "撤回", "选件手调试算"],
        撤回一致=True,
        调参清空=True,
        峰帧=saved["峰帧"],
        时钟复原=True,
    )
