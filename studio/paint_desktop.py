"""Drive the installed add-on through real Blender sidebar clicks on an isolated display."""

import importlib

import bpy
from mathutils import Euler

from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    demo = importlib.import_module(kit.__name__ + ".paint_case")
    c.window.scene = bpy.data.scenes.new("着色 · 隔离桌面")
    brushes = demo.programs(raw)
    primary = demo.build(c, brushes)
    state = demo.state(c, brushes)
    track = demo.timeline(c, brushes)
    twin = c.scene.objects[demo.TWIN]
    source = twin.material_slots[0].material
    form = kit.paint_panel
    cfg = c.window_manager.morpheion_agentkit_paint
    cfg.style = "织物"
    sp = area.spaces.active
    sp.shading.color_type = "MATERIAL"
    view = sp.region_3d
    view.view_location = (0.0, 0.0, 0.0)
    view.view_distance = 0.54
    view.view_rotation = Euler((1.48, 0.07, 0.14)).to_quaternion()
    ui.active_panel_category = "配色"
    yield 1.0
    assert ui.active_panel_category == "配色" and primary == c.active_object
    shot("配色设置")
    yield from click(send, 1128, 153)
    yield 0.4
    assert "共边折返" in cfg.note and state == demo.state(c, brushes), "UV 操作未到达"
    shot("纹理检查")
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from morpheion_agentkit.swatch import hexcode
    from swatch_fixture import fixture

    with TemporaryDirectory() as tmp:
        cfg.image = str(fixture(Path(tmp)))
        cfg.x = cfg.y = 2
        cfg.size = 1
        yield 0.45
        yield from click(send, 1211, 454)
        assert "实取" in cfg.note and hexcode(cfg.base) == "#45998a", "侧栏取色失败"
        cfg.image = ""
    line = "纹路" in brushes["织物"]
    if line:
        yield from click(send, 1055, 551)
        assert cfg.line, "未启用按静止弧长排纹"
        yield from click(send, 1152, 660)
        assert "沿线峰差" in cfg.note and demo.state(c, brushes) == state, "测量纹路失败"
        shot("纹路测量")
    has_detail = "细纹" in brushes["织物"]
    if has_detail:
        yield from click(send, 1055, 583)
        yield 0.3
        assert cfg.surface_detail, "未启用随形细纹"
        shot("细纹设置")
    yield from click(send, 1128, 336)
    yield 0.5
    assert (
        form.paint_bind.ATTR in primary
        and "已配色" in cfg.note
        and primary.material_slots[0].link == "OBJECT"
    ), "未应用配色"
    assert track == demo.timeline(c, brushes) and twin.material_slots[0].material == source
    if line:
        from morpheion_agentkit.band_metric import UV

        assert UV in primary.data.uv_layers and UV not in twin.data.uv_layers
    if has_detail:
        nodes = primary.material_slots[0].material.node_tree.nodes
        assert all(nodes["细纹" + k].outputs[0].is_linked for k in brushes["织物"]["细纹"])
    shot("配色应用")
    yield from click(send, 1082, 181)
    yield 0.4
    assert "读回一致" in cfg.note, "核对没有生效"
    yield from click(send, 1238, 181)
    yield 0.5
    assert (
        "复原" in cfg.note
        and form.paint_bind.ATTR not in primary
        and state == demo.state(c, brushes)
        and track == demo.timeline(c, brushes)
    )
    shot("配色撤回")
    return dict(
        实际点击=["检查活动 UV", "取色"]
        + (["按静止弧长排纹", "量纹路"] if line else [])
        + (["随形细纹"] if has_detail else [])
        + ["应用当前槽", "核对材质", "整批撤回"],
        共享网格保留=not line,
        独立留样保护=line,
        九帧不变=True,
    )
