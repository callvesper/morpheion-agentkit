"""Exercise export of a picked triangle from Blender's live studio panel."""

from morpheion_core import json_io as json
import tempfile
from pathlib import Path

import bpy

from paint_study import lights, module
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    study = module(kit, "paint_case")
    p = kit.photo_panel.photo_scene
    bp = kit.burst_panel
    src = bpy.data.scenes.new("连拍试架")
    c.window.scene = src
    config = study.programs(raw)
    ob = study.build(c, config)
    lights(c, 1)
    base = study.state(c, config)
    space = area.spaces.active
    space.region_3d.view_distance = 0.61
    space.region_3d.view_perspective = "CAMERA"
    ui.active_panel_category = "摄影"
    yield 1.1
    assert ui.active_panel_category == "摄影" and ob == c.active_object
    yield from click(send, 1157, 155)
    yield 0.6
    st = c.scene
    original = p.verify(c)
    assert st != src and original["当前"] == [0, 0] and set(c.selected_objects) == {ob}
    opt = c.window_manager.morpheion_agentkit_burst
    view = c.window_manager.morpheion_agentkit_photo
    view.px = 540
    view.py = 540
    st.use_preview_range = True
    st.frame_preview_start = 2
    st.frame_preview_end = 8
    st.frame_set(4, subframe=0.5)
    with tempfile.TemporaryDirectory() as temp:
        dst = Path(temp) / "readback.json"
        opt.path = str(dst)
        yield 0.42
        shot("准备")
        yield from click(send, 1134, 540)
        yield from click(send, 1054, 566)
        assert opt.factor == "2" and opt.track and not opt.checked
        yield from click(send, 1102, 617)
        plan, key, n = bp.plan(c, opt)
        assert (
            key == opt.checked
            and len(plan["观察点"]) == 3
            and plan["时段"] == [2, 8, 2]
            and plan["对象"] == [ob.name]
            and n == 13
        )
        shot("三点")
        st.frame_set(5)
        try:
            bp.export(c, opt)
        except ValueError as e:
            assert "重新核对" in str(e) and not dst.exists()
        else:
            raise AssertionError("旧时刻应当拦截")
        st.frame_set(4, subframe=0.5)
        yield from click(send, 1227, 617)
        assert json.loads(dst.read_bytes()) == plan and "已另写表" in opt.message
        shot("写表")
        try:
            bp.export(c, opt)
        except ValueError as e:
            assert "新的" in str(e) and json.loads(dst.read_bytes()) == plan
        else:
            raise AssertionError("应保留已写表")
        yield from click(send, 1194, 540)
        assert not opt.checked and opt.factor == "4"

    assert (
        p.verify(c) == original
        and st.frame_current == 4
        and st.frame_subframe == 0.5
        and c.active_object == ob
    )
    yield from click(send, 1225, 206)
    yield 0.5
    assert c.scene == src and study.state(c, config) == base
    return dict(
        原场复原=True,
        实际点击=["按所选取景", "等分二", "跟踪前排三点", "核对", "写表", "等分四", "撤摄影"],
        时刻数=n,
        三点=plan["观察点"],
        过期拦截=True,
        保留已有=True,
    )
