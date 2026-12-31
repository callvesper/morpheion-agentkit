"""Real N-panel controls, including modal cancellation and readback."""

from morpheion_core import json_io as json
import os
from pathlib import Path

import bpy

from paint_study import module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    case = module(kit, "contact_case")
    scan = module(kit, "contact_scene")
    c.window.scene = bpy.data.scenes.new("扣件与滑杆")
    objects = case.build(c)
    opt = c.window_manager.morpheion_agentkit_contact
    base = c.scene.frame_current_final
    space = area.spaces.active
    space.overlay.show_overlays = False
    space.shading.color_type = "OBJECT"
    for n, o in objects.items():
        o.color = (0.8, 0.36, 0.21, 1.0) if n in ("探片", "扣") else (0.29, 0.56, 0.81, 1.0)
    v = space.region_3d
    v.view_location = (0.0, 0.0, 0.022)
    v.view_distance = 0.24
    v.view_rotation = (0.825, 0.514, -0.115, -0.194)
    ui.active_panel_category = "碰撞"
    root = Path(os.environ["TMPDIR"])
    path = root / "contact.json"
    path.write_text(json.dumps(raw, ensure_ascii=False))
    out = root / "现场.json"
    opt.path = str(out)
    opt.source = str(path)
    yield 1.0
    assert ui.active_panel_category == "碰撞" and set(c.selected_objects) == set(objects.values())
    shot("试架")
    yield from click(send, 1152, 180)
    for _ in range(60):
        if opt.record:
            break
        yield 0.1
    assert opt.record and c.scene.frame_current_final == base, opt.message
    proof = json.loads(opt.record)
    assert (
        proof["统计"]["异常时刻"] == [1.5, 2.75, 3.25] and proof == scan.native(c, objects, raw).inspect()
    )
    shot("扫段")
    yield from click(send, 1070, 205)
    assert c.scene.frame_current_final == 1.5 and "止挡" in opt.hit, opt.message
    yield from click(send, 1252, 205)
    assert v.view_distance < 0.2
    shot("交点")
    yield from click(send, 1190, 205)
    assert c.scene.frame_current_final == 2.75
    yield from click(send, 1190, 205)
    assert c.scene.frame_current_final == 3.25 and "失联" in opt.hit
    shot("脱开")
    yield from click(send, 1210, 256)
    assert out.is_file() and json.loads(out.read_bytes()) == proof, opt.message
    yield from click(send, 1130, 205)
    assert c.scene.frame_current_final == 1.5
    opt.source = ""
    opt.start = 1
    opt.end = 100
    opt.divisions = "16"
    yield 0.45
    yield from click(send, 1150, 232)
    assert "Esc" in opt.message, opt.message
    send("key", "Escape")
    yield 0.5
    assert c.scene.frame_current_final == 1.5 and not opt.record and "停止" in opt.message, opt.message
    opt.source = str(path)
    yield 0.4
    yield from click(send, 1100, 256)
    yield 0.7
    assert json.loads(opt.record) == proof and "读入" in opt.message, opt.message
    shot("复读")
    near = dict(名称="Gap", 要求="近接", 配对=[[["扣", "末珠"], "座"]], 范围mm=[0.1, 1])
    trial = dict(时段=[[1, 1, 1]], 装配=raw["装配"] + [near])
    path = root / "gap.json"
    path.write_text(json.dumps(trial))
    opt.source = str(path)
    yield 0.5
    yield from click(send, 1152, 180)
    for _ in range(60):
        if opt.record:
            break
        yield 0.1
    rec = json.loads(opt.record)
    assert rec["逐帧"][0]["失联"] == ["Gap"] and json.loads(opt.note)["间距mm"][0] > 1
    yield from click(send, 1070, 205)
    assert c.scene.frame_current_final == 1 and "Gap" in opt.hit and "mm" in opt.hit
    yield from click(send, 1252, 205)
    points = rec["逐帧"][0]["近接"][0]["最近点mm"]
    assert (
        max(abs(x - (a + b) / (2 * rec["单位"])) for x, (a, b) in zip(v.view_location, zip(*points))) < 1e-6
    )
    shot("gap")
    c.window.scene = bpy.data.scenes.new("密排板")
    batch = case.dense(c)
    sim = scan.native(c, batch, dict(时段=[[1, 1, 1]]))
    rec = sim.inspect()
    dst = root / "密排record.json"
    dst.write_text(json.dumps(rec, ensure_ascii=False))
    opt.path = str(dst)
    yield 0.45
    yield from click(send, 1100, 256)
    assert json.loads(opt.record) == rec and opt.index == 1 and not opt.member
    opt.index = 24
    yield 0.45
    yield from click(send, 1252, 205)
    assert "24/24" in opt.hit and "栅24" in opt.hit, (opt.message, opt.hit)
    expected = sim.replay(rec, 1, member="栅24")["详列"]["位置"][0]["定位mm"]
    assert max(abs(v.view_location[i] * 1000 - expected[i]) for i in range(3)) < 0.001
    opt.member = "栅23"
    opt.index = 1
    yield 0.35
    yield from click(send, 1252, 205)
    assert "1/1" in opt.hit and "栅23" in opt.hit and json.loads(opt.record) == rec, (opt.message, opt.hit)
    shot("全列")
    return dict(
        实际点击=[
            "扫段",
            "首发",
            "定位",
            "下个",
            "下个",
            "存记录",
            "峰帧",
            "长段",
            "读记录",
            "近接复查与定位",
            "读密排",
            "第24组",
            "选物体",
        ],
        省略位置复现=True,
        取消复原=True,
        时刻=proof["统计"]["异常时刻"],
        失联="导销",
        复现一致=True,
    )
