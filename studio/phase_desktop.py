"""Clicks in the installed add-on on an isolated desktop."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from flex_study import create, motion, snapshot
from paint_study import module
from phase_cli import measured
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    c.window.scene = bpy.data.scenes.new("活动轴对照")
    obj = create(c, kit, raw)
    p = Path(os.environ["TMPDIR"]) / "phase.json"
    old = p.with_name("chain.json")
    old.write_text(json.dumps(motion(raw), ensure_ascii=False))
    table = measured(raw)
    p.write_text(json.dumps(table, ensure_ascii=False))
    ui.active_panel_category = "屈伸"
    c.window_manager.morpheion_agentkit_flex.path = str(old)
    opt = c.window_manager.morpheion_agentkit_phase
    opt.path = str(p)
    c.scene.frame_set(2)
    before = snapshot(c, kit, obj)
    native = module(kit, "phase_panel")
    yield 1.0
    assert ui.active_panel_category == "屈伸" and obj == c.active_object
    shot("原片")
    y = 344
    yield from click(send, 1080, y)
    assert opt.key and snapshot(c, kit, obj) == before, opt.message
    shot("复查")
    expected = json.loads(opt.stats)[0][2]
    assert expected["峰差时刻"] == 9 and expected["峰差"] > 1.0
    yield from click(send, 1160, y)
    assert c.scene.frame_current == 9 and opt.back, opt.message
    shot("峰差")
    yield from click(send, 1240, y)
    assert not opt.back and "已返回" in opt.message and before == snapshot(c, kit, obj), opt.message
    shot("复位")
    table["相位"]["参照"][0]["数据"]["弯角"][1] += 0.5
    p.write_text(json.dumps(table, ensure_ascii=False))
    assert native.probe(c, opt)[1] != opt.key
    try:
        bpy.ops.morpheion_agentkit.phase(action="GOTO")
    except RuntimeError:
        pass
    assert not opt.key and "变化" in opt.message and before == snapshot(c, kit, obj), opt.message
    opt.path = ""
    assert not opt.message and not opt.key
    return dict(
        实际点击=["复查", "定位峰差", "返回"],
        峰差时刻=expected["峰差时刻"],
        列数=2,
        输入变化拦截=True,
        改表清空=True,
        原件不变=True,
        返回一致=True,
    )
