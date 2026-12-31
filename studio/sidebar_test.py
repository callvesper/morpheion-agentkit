"""Exercise the installed add-on both headlessly and by physical clicks in private Xvfb."""

import os
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json


def verify(desktop):
    if desktop:
        from adaptive_desktop import run

        return run(review=("导航", {}, ["起稿", "角色", "量体", "碰撞", "保护", "衣装"]))
    from morpheion_core.core import check
    from addon_reference import verified

    verified()
    proc = subprocess.run(
        [
            os.environ["BLENDER"],
            "--factory-startup",
            "-b",
            "-Y",
            "-t",
            "4",
            "--python-exit-code",
            "1",
            "-P",
            str(Path(__file__).resolve()),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=90,
    )
    logs = proc.stdout + proc.stderr
    check(not proc.returncode and "Traceback" not in logs and "SIDEBAR_OK " in logs, logs[-1600:])
    return json.loads(logs.split("SIDEBAR_OK ")[1].splitlines()[0])


def panels(kit):
    import bpy

    return [
        cls
        for mod in kit._active
        for cls in vars(mod).values()
        if isinstance(cls, type)
        and issubclass(cls, bpy.types.Panel)
        and cls.__module__ == mod.__name__
        and cls.is_registered
    ]


def probe():
    import bpy

    from morpheion_core.pages import PARENT, TABS
    from plugin_test import installed

    c = bpy.context
    assert bpy.app.background and not bpy.data.filepath
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ids = None
    for separate in (False, True, False):
        with installed(separate=separate) as kit:
            classes = panels(kit)
            actual = {cls.bl_idname for cls in classes}
            if ids is None:
                ids = actual
            assert ids == actual and len(actual) == 35
            if separate:
                assert len({cls.bl_category for cls in classes}) == 26
                continue
            nav = kit.navigation
            assert {cls.bl_category for cls in classes} == set(TABS)
            assert len(nav.FIELDS) == 6
            for tab, pages in TABS.items():
                for page in pages:
                    setattr(c.window_manager, nav.FIELDS[tab], page)
                    visible = [cls for cls in classes if cls.bl_category == tab and cls.poll(c)]
                    assert visible or page == "骨架复查", page
                    for cls in visible:
                        original = next(a for k, a in nav._originals if k is cls)
                        assert nav.SPLIT.get(cls.__module__.split(".")[-1], original["bl_category"]) == page
            state = c.window_manager.morpheion_agentkit_station
            assert state.general == "scale" and state.character == "head"
            assert not bpy.data.objects
        assert not any(hasattr(bpy.types.WindowManager, k) for k in nav.FIELDS.values())
    print(
        "SIDEBAR_OK "
        + json.dumps(dict(标签=len(TABS), 页数=len(PARENT), 工具面板=len(ids), 旧标签=26, 卸载复装=True))
    )


def exercise(c, kit, area, ui, send, shot):
    import bpy
    from mathutils import Euler

    from review_desktop import click

    nav = kit.navigation
    wm = c.window_manager
    raw = json.loads(Path(__file__).with_name("samples").joinpath("knob.json").read_text())
    assert bpy.ops.view3d.morpheion_agentkit_loft(recipe=json.dumps(raw)) == {"FINISHED"}
    ob = c.active_object
    fingerprint = kit.adaptive_panel.workbench.fingerprint
    initial = fingerprint(ob.data)
    raw["截面"][7][1] += 1
    assert bpy.ops.view3d.morpheion_agentkit_loft(recipe=json.dumps(raw), action="UPDATE") == {"FINISHED"}
    changed = fingerprint(ob.data)
    assert changed != initial
    old = ob["上次放样配方"]
    state = wm.morpheion_agentkit_station
    state.reach = 4.321
    view = area.spaces.active.region_3d
    view.view_distance = 0.070
    view.view_location = (0, 0, 0.017)
    view.view_rotation = Euler((1.13, 0.0, -0.33)).to_quaternion()

    def check_page(page):
        tab = nav.PARENT[page]
        assert ui.active_panel_category == tab, (page, ui.active_panel_category)
        assert getattr(wm, nav.FIELDS[tab]) == page, page
        assert c.active_object == ob and c.selected_objects == [ob]
        assert ob["上次放样配方"] == old and fingerprint(ob.data) == changed
        assert abs(state.reach - 4.321) < 1e-5

    ui.active_panel_category = "造型台"
    yield 0.8
    shot("起稿")
    yield from click(send, 1210, 212)
    assert wm.morpheion_agentkit_station.workflow == "character", wm.morpheion_agentkit_station.workflow
    shot("角色")
    yield from click(send, 1160, 150)
    check_page("量体")
    shot("量体")
    yield from click(send, 1309, 290)
    check_page("碰撞")
    shot("碰撞")
    yield from click(send, 1160, 150)
    check_page("保护")
    shot("保护")
    yield from click(send, 1309, 355)
    check_page("裁片")
    yield from click(send, 1160, 144)
    check_page("梳理")
    shot("衣装")
    yield from click(send, 1309, 414)
    check_page("摄影")
    yield from click(send, 1309, 226)
    check_page("关节")
    yield from click(send, 1210, 101)
    check_page("屈伸")
    yield from click(send, 1309, 115)
    check_page("起稿")
    assert state.workflow == "character"
    yield from click(send, 1160, 590)
    assert fingerprint(ob.data) == initial
    return dict(
        标签=len(nav.TABS),
        工具面板=len(panels(kit)),
        切页保留选择和参数=True,
        撤回恢复=True,
        实际点击=[
            "角色",
            "量体",
            "装配动作",
            "保护",
            "衣装发束",
            "梳理",
            "摄影材质",
            "骨架关节",
            "屈伸",
            "造型台",
            "撤回上一次",
        ],
    )


if __name__ == "__main__":
    probe()
