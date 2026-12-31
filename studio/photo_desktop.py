"""Exercise the photographic scene controls with Blender on an isolated display."""

from morpheion_core import json_io as json

import bpy

from paint_study import lights, module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    study = module(kit, "paint_case")
    p = kit.photo_panel.photo_scene
    src = bpy.data.scenes.new("原始灯组样例")
    c.window.scene = src
    config = study.programs(raw)
    ob = study.build(c, config)
    other = next(x for x in src.objects if x != ob and x.type == "MESH" and not x.hide_render)
    other.location = ob.location.copy()
    other.location.y -= 0.34
    other.location.z += 0.04
    lights(c, 1)
    source = (src.camera, src.world, list(src.objects))
    base = study.state(c, config)
    clock = study.timeline(c, config)
    space = area.spaces.active
    space.region_3d.view_distance = 0.61
    space.region_3d.view_perspective = "CAMERA"
    ui.active_panel_category = "摄影"
    yield 1.0
    assert ui.active_panel_category == "摄影" and ob == c.active_object
    shot("原灯")
    yield from click(send, 1157, 155)
    yield 0.65
    st = c.scene
    assert st != src and p.verify(c)["当前"] == [0, 0] and len(bpy.data.scenes) >= 2, "未能创建分场"
    shot("新景")
    yield from click(send, 1100, 180)
    yield 0.45
    assert p.verify(c)["当前"] == [1, 0], "未切换机位"
    shot("切机")
    yield from click(send, 1231, 180)
    yield 0.45
    assert p.verify(c)["当前"] == [1, 1], "未切换灯光"
    shot("切灯")
    yield from click(send, 1100, 206)
    yield 0.4
    assert "投影差" in c.window_manager.morpheion_agentkit_photo.message and study.timeline(c, config) == clock
    # A second partially overlapping mesh makes a real, falsifiable target.
    rest = [x for x in src.objects if x != ob and x.type == "MESH" and not x.hide_render]
    assert len(rest) == 1 and rest[0] in list(st.objects)
    rest[0].select_set(True)
    ob.select_set(True)
    c.view_layer.objects.active = ob
    yield from click(send, 1152, 232)
    yield 0.60
    report = json.loads(c.window_manager.morpheion_agentkit_photo.report)
    assert report["活动物体"] == ob.name and len(report["分组"]) == 2 and report["投影峰差px"] < 0.12
    assert report["分组"][ob.name]["投影格"] > 0 and report["机位"] == "斜面"
    active = report["分组"][ob.name]
    assert 0.12 < active["独占前景率"] < 0.91 and active["首遮者"] == {other.name: active["被挡格"]}
    shot("所选遮挡")
    yield from click(send, 1169, 256)
    yield 0.62
    trace = json.loads(c.window_manager.morpheion_agentkit_photo.report)
    assert trace["主体"] == ob.name and trace["状态计数"] == {"可见": 1, "同屏遮挡": 1}, trace
    shot("轮廓边")
    # Reproject the patch where the two solids overlap from the actual framed view.
    options = c.window_manager.morpheion_agentkit_photo
    options.px = 540
    options.py = 540
    yield from click(send, 1092, 335)
    yield 0.28
    tapped = json.loads(options.report)
    assert tapped["逐点"][0]["总层数"] == 2 and tapped["逐点"][0]["逐层"][0]["对象"] == other.name, tapped[
        "逐点"
    ]
    assert set(c.selected_objects) == {ob, other} and c.active_object == ob
    shot("查像素")
    viewport = kit.photo_panel.pick_panel
    with c.temp_override(area=area):
        x0, y0, x1, y1 = viewport.frame(c)
        x, y = round((x0 + x1) * 0.5), round((y0 + y1) * 0.5)
        expected = viewport.screen(c, x, y)
    yield from click(send, 1225, 335)
    yield from click(send, x, 1000 - y)
    yield 0.36
    hit = json.loads(options.report)
    assert (
        max(abs(k - z) for k, z in zip(hit["逐点"][0]["像素"], expected, strict=True)) < 6
        and hit["逐点"][0]["总层数"] == 2
    ), hit["逐点"]
    assert set(c.selected_objects) == {ob, other} and c.active_object == ob
    shot("点画面")
    yield from click(send, 1155, 503)
    assert c.active_object == other and set(c.selected_objects) == {ob, other}, "活动件切换失败"
    c.view_layer.objects.active = ob
    yield from click(send, 1225, 335)
    send("key", "Escape")
    yield 0.38
    assert json.loads(options.report) == hit and c.active_object == ob

    yield from click(send, 1225, 206)
    yield 0.5
    assert (
        c.scene == src
        and (src.camera, src.world, list(src.objects)) == source
        and study.state(c, config) == base
    )
    assert study.timeline(c, config) == clock
    shot("撤摄影")
    return dict(
        实际点击=[
            "按所选物体取景",
            "下一机位",
            "下一灯组",
            "检查设备",
            "测所选遮挡",
            "测轮廓边",
            "查像素",
            "点画面",
            "定位前件",
            "取消点取",
            "撤摄影",
        ],
        遮挡=report,
        轮廓边=trace,
        实拍取面=hit,
        源灯保留=True,
        原帧一致=True,
    )
