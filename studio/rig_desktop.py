"""Build an animated specimen on a clean desktop and use the installed panel."""

import importlib

from mathutils import Euler

from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    from rig_playback import bake

    def mod(key):
        return importlib.import_module(kit.__name__ + "." + key)

    armature = mod("armature")
    actuator = mod("actuator")
    preset = mod("rig_presets")
    binding = mod("skinfield").Binding(raw["配方"], raw["控制"], raw["绑定"])
    profile = mod("pose").plan(raw["配方"], raw["控制"])
    group = kit.adaptive_panel.workbench.create(c, raw["配方"])
    actuator.install(group, raw["控制"], *profile[:2])
    c.view_layer.update()
    with armature.mount(c, group, binding) as rig:
        preset.record(group, rig, binding, raw["控制"], profile, raw["分档"])
        log = bake(c, group, binding, profile, raw["配方"], 6)
        assert not log["未过"]
        frames, master, rig, parts = preset.context(c)
        space = area.spaces.active
        view = space.region_3d
        view.view_rotation = Euler((1.05, -0.22, 0.32)).to_quaternion()
        view.view_distance = 0.010
        view.view_location = (0.002, 0.0, 0.0)
        area.tag_redraw()
        yield 0.65
        yield from click(send, 1307, 442)

        def verify(index):
            assert ui.active_panel_category == "骨架复查", ui.active_panel_category
            assert c.scene.frame_current == 1 + index * 6, (index, c.scene.frame_current)
            assert preset.signatures(c, parts) == frames[index]["求值"]

        shot("原位")
        verify(0)
        for i, label in [(2, "复合"), (1, "旋臂"), (0, "原位")]:
            yield from click(send, 1100, 154 + i * 26)
            verify(i)
            if i:
                shot(label)
        # A change in a future shape key must refuse the jump and restore this frame.
        curve = master.animation_data.action.fcurves[0]
        point = curve.keyframe_points[1]
        before = point.co[1]
        point.co[1] = before + 0.21
        curve.update()
        try:
            preset.switch(c, 1)
        except ValueError as exc:
            assert "已退回" in str(exc), str(exc)
        else:
            raise AssertionError("已编辑目标仍可跳转")
        verify(0)
        point = curve.keyframe_points[1]
        assert abs(point.co[1] - before - 0.21) < 1.0e-6, (before, point.co[1])
        point.co[1] = before
        curve.update()
        c.scene.frame_set(4)
        assert preset.switch(c, 2) == "复合"
        verify(2)
        preset.switch(c, 0)
        verify(0)
        return dict(
            实际点击=["复合", "旋臂", "原位"],
            保留目标编辑=True,
            异常复位=True,
            中间帧切换=True,
            曲线数=log["曲线数"],
        )
