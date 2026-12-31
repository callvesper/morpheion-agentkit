"""Replay physical sidebar clicks on the distributed add-on in a private X server."""

import hashlib
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json

ROOT = Path(__file__).resolve().parent


def motion_reports():
    from pose_accept import paired_example, paired_args
    from pose_cli import command

    bad, code = command(paired_args(leak=True)[:2] + ["--定位"], False, True)
    assert code == 2 and bad["选区"][0]["点号"] == [0]
    return dict(试片=paired_example()[0], 误带=bad)


def measured_fault(c):
    """Introduce a wrong shape-key coordinate on a disposable copy, before evaluation."""
    from unittest.mock import patch
    import brush_motion
    import pose_studio
    from morpheion_core.packet import pose_tickets
    from pose_accept import paired_example

    raw, program, pen = paired_example()
    original = brush_motion.install

    def broken(group, *args):
        original(group, *args)
        body = group.parts["软垫"]
        body.data.shape_keys.key_blocks["顶起"].data[420].co.z += 0.02 / group.unit
        body.data.update()

    with patch.object(brush_motion, "install", broken):
        report = brush_motion.compare(
            c,
            dict(基准=raw, 控制=program),
            dict(部件="软垫", 笔=pen, 量尺=None, 视窗=None),
            lambda *a: None,
        )
    with patch.object(pose_studio, "install", broken):
        data = dict(基准=raw, 控制=program)
        plain = pose_studio.check_action(c, data, dict(样件=False, 静帧=[], 定位=True), lambda *a: None)
        assert plain["回位"] and len(plain["未过"]) == 2
        assert all(t["点号"] == [420] for t in pose_tickets(plain))
        assert pose_tickets(plain)[0]["类型"] == "静区偏移"
        try:
            pose_studio.check_action(c, data, dict(样件=True, 静帧=[]), lambda *a: None)
        except ValueError as e:
            assert "静区偏移" in str(e)
        else:
            raise AssertionError("静区故障未阻止常规导出")
    assert report["回位"] and len(report["未过"]) == 2
    for row in report["分档"][1:]:
        assert row["静区超差"]["软垫"]["点号"] == row["求值超差"]["软垫"]["点号"] == [420]
        assert all(row["试笔"][k]["点号"] == [420] for k in ("无笔静区", "有笔静区"))
    report["选区"] = pose_tickets(report)
    assert report["选区"][0]["类型"] == "静区偏移" and report["选区"][0]["点号"] == [420]
    return report


def run(*, topology=False, review=None):
    """Launch a disposable desktop. No user desktop or scene is ever targeted."""
    import shutil

    from morpheion_core.core import check
    from addon_reference import verified
    from storage import CACHE, sha, digest

    for name in ("xvfb-run", "xauth", "xdotool", "import"):
        check(shutil.which(name), "桌面复验缺少 " + name)
    binary = os.environ["BLENDER"]
    verified()
    dest = CACHE / ("desktop-" + (digest(review[0])[:10] if review else ("mesh" if topology else "batch")))
    check(not dest.is_symlink(), "拒绝证据目录链接")
    if review and review[0] in ("峰值", "原笔", "补点", "截面"):

        dest = dest / digest([review[1]["复查"]["校验"], review[1]["视角"], review[1].get("半径")])[:20]
        check(not dest.is_symlink(), "拒绝证据目录链接")
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if review:
            (folder / "review-input.json").write_text(
                json.dumps(review[1], ensure_ascii=False, allow_nan=False)
            )
        elif not topology:
            (folder / "motion.json").write_text(json.dumps(motion_reports(), ensure_ascii=False))
        env = dict(
            PATH=os.environ["PATH"],
            MORPHEION_AGENTKIT_ADDON=os.environ["MORPHEION_AGENTKIT_ADDON"],
            LANG="C.UTF-8",
            HOME=tmp,
            TMPDIR=tmp,
            XDG_RUNTIME_DIR=tmp,
            XDG_CONFIG_HOME=str(folder / ".config"),
            XDG_CACHE_HOME=str(folder / ".cache"),
            OPENBLAS_NUM_THREADS="1",
            PYTHONDONTWRITEBYTECODE="1",
        )
        args = [
            "xvfb-run",
            "--auto-servernum",
            "--server-args=-screen 0 1600x1000x24 -nolisten tcp",
            "/bin/bash",
            "-c",
            'export MORPHEION_AGENTKIT_PRIVATE_DISPLAY="$DISPLAY"; exec timeout -k 8 "${MORPHEION_AGENTKIT_TEST_TIMEOUT:-120}" "$@"',
            "_",
            binary,
            "--factory-startup",
            "-Y",
            "-t",
            "4" if review and review[0] in ("关节", "折角") else "8",
            "--python-exit-code",
            "1",
            "-P",
            str(Path(__file__).resolve()),
        ]
        if review:
            env["MORPHEION_AGENTKIT_TEST_REVIEW"] = review[0]
            env["MORPHEION_AGENTKIT_TEST_TIMEOUT"] = "480"
        if topology:
            env["MORPHEION_AGENTKIT_TEST_TOPOLOGY"] = "1"
        p = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        log = p.stdout.decode("utf8", "replace")
        if p.returncode or "Traceback" in log or "MORPHEION_AGENTKIT_DESKTOP_OK" not in log:
            for suffix in (".png", ".json"):
                src = folder / ("中断" + suffix)
                if src.exists() and not (dest / src.name).is_symlink():
                    shutil.copyfile(src, dest / src.name)
        check(p.returncode == 0 and "Traceback" not in log and "MORPHEION_AGENTKIT_DESKTOP_OK" in log, log[-1500:])
        paths = {}
        labels = (
            ("原线", "新线", "副本", "撤回", "局部环切")
            if topology
            else (
                "原面",
                "原笔",
                "试算",
                "反射条纹",
                "聚焦",
                "格纹选区",
                "误带",
                "静区",
                "连雕",
                "联解",
                "精修",
            )
        )
        if review:
            labels = review[2]
            measured = json.loads((folder / "review.json").read_text())
        for tag in labels:
            file = folder / (tag + ".png")
            status = file.with_suffix(".json")
            record = json.loads(status.read_text())
            check(
                record["pixel_provenance"] == "FITTED" and sha(file) == record["sha256"],
                "视口截图校验失败",
            )
            for src in (file, status):
                check(not (dest / src.name).is_symlink(), "证据文件不能为链接")
                shutil.copyfile(src, dest / src.name)
            paths[tag] = str(dest / file.name)
        # Equal grey renders can be the desired result of surface-preserving edits.
        # The interactive layer checks themselves must still show distinct images.
        exclusions = {"原网", "试笔前", "完整密网"} if review else set()
        if review and review[0] in ("截面", "补点") and len(set(measured["几何指纹"].values())) == 1:
            exclusions.add("原网截面" if review[0] == "截面" else "密网标记")
        unique = [p for k, p in paths.items() if k not in exclusions]
        check(len({sha(Path(p)) for p in unique}) == len(unique), "视口图像未变化")
    if review:
        pairs = {"峰值": ("原网", "密网"), "原笔": ("试笔前", "密网试笔"), "补点": ("完整密网", "补点网")}
        if review[0] in pairs:
            from viewport_delta import compare

            a, b = pairs[review[0]]
            measured["灰模差异"] = compare(paths[a], paths[b])
        return dict(桌面="隔离 Xvfb · 1600×1000", 布局="分组" if review[0]=="导航" else "独立标签", 图片=paths, **measured)
    if topology:
        return dict(
            桌面="隔离 Xvfb · 1600×1000", 布局="独立标签",
            实际点击=["试算", "原线", "新线", "复制操作", "生成静态副本", "撤回", "局部环切试算"],
            触止边=True,
            参数变更清除=True,
            源件未变=True,
            撤回一致=True,
            图片=paths,
        )
    return dict(
        桌面="隔离 Xvfb · 1600×1000", 布局="独立标签",
        实际点击=[
            "试算",
            "原面",
            "原笔",
            "试算面",
            "光照",
            "条纹",
            "风险",
            "聚焦",
            "格纹选区",
            "还原选区",
            "应用",
            "撤回",
            "连雕",
            "历史跳转",
            "联解",
            "精修",
            "误带",
            "静区",
        ],
        连雕=dict(
            联解后退回两笔=True,
            跳转历史=True,
            局部放大=True,
            精修保体量=True,
            强度调节=True,
            笔数=2,
            保护=True,
            圈选=True,
            撤回恢复=True,
            原面条纹=True,
            源件未变=True,
        ),
        选区回读=dict(误带=[0], 静区故障注入=[420], 过期报告拦截=True, 选区还原=True),
        撤回一致=True,
        图片=paths,
    )


def send(*args):
    subprocess.run(["xdotool", *map(str, args)], check=True)


def shot(tag):
    p = folder / (tag + ".png")
    subprocess.run(["import", "-window", "root", str(p)], check=True)
    p.with_suffix(".json").write_text(
        json.dumps(
            dict(
                pixel_provenance="FITTED",
                来源="Blender 4.5.16 隔离图形界面原始截图，GPU 视口，无 Cycles",
                sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            ),
            ensure_ascii=False,
        )
    )


def tasks():
    c = bpy.context
    send("key", "Escape")
    yield 0.35
    c.preferences.view.language = "zh_HANS"
    c.preferences.view.use_translate_interface = True
    for ob in c.scene.objects:
        ob.hide_set(True)
    c.scene.unit_settings.scale_length = 0.001
    a = next(a for a in c.screen.areas if a.type == "VIEW_3D")
    sp = a.spaces.active
    v = sp.region_3d
    sp.overlay.show_overlays = False
    sp.shading.color_type = "SINGLE"
    sp.shading.single_color = (0.52, 0.53, 0.57)
    sp.shading.studio_light = "paint.sl"
    v.view_perspective = "ORTHO"
    v.view_location = (1.35, -1.0, 0.0)
    v.view_rotation = Euler((0.45, 0.12, -0.15)).to_quaternion()
    v.view_distance = 42
    from batch_accept import gauges
    from plugin_test import array_selection
    from morpheion_core.live import array

    with installed() as kit:
        panel = kit.adaptive_panel
        part, pen = specimen(skew=0.6)
        group = panel.workbench.create(c, dict(部件=[part]))
        obj = next(iter(group.parts.values()))
        c.view_layer.update()
        obj.select_set(True)
        c.view_layer.objects.active = obj
        c.view_layer.update()
        sp.show_region_ui = True
        yield 0.75
        ui = next(r for r in a.regions if r.type == "UI")
        ui.active_panel_category = "造型台"
        s = c.window_manager.morpheion_agentkit_adaptive
        s.controls = ",".join(str(i["定位"]) for i in pen["控点"])
        s.source = "OFFSET"
        s.offset = (0, 0, 1.0)
        s.radius = 10
        yield 1.1
        send("mousemove", 250, 780)
        assert ui.active_panel_category == "造型台"

        def click(x, y):
            send("mousemove", x, y)
            yield 0.20
            send("click", 1)
            yield 0.32
            send("mousemove", 192, 808)

        stamp = panel.workbench.fingerprint(obj.data)
        yield from click(1150, 481)
        yield 2.0
        assert panel._last and panel._last["new"]
        for x, layer in [(1088, "BASE"), (1163, "OLD"), (1244, "NEW")]:
            yield from click(x, 518)
            yield 0.7
            shot(dict(BASE="原面", OLD="原笔", NEW="试算")[layer])
            assert s.layer == layer and panel.workbench.fingerprint(obj.data) == stamp
        for x, display in [(1090, "LIT"), (1163, "STRIPE"), (1244, "RISK")]:
            yield from click(x, 544)
            yield 0.65
            if display == "STRIPE":
                shot("反射条纹")
            assert s.display == display
        s.windows = json.dumps(gauges(), ensure_ascii=False)
        s.band = "横带"
        initial = array_selection(obj)
        yield 0.35
        before = list(v.view_location)
        yield from click(1237, 726)
        yield 0.65
        shot("聚焦")
        assert list(v.view_location) != before
        yield from click(1220, 808)
        yield 0.55
        selection = panel.picker.current(c)
        assert selection and selection["item"]["类型"] == "格纹"
        assert panel.checked(c)
        ids = selection["item"]["点号"]
        assert ids and ids == [
            i for i, ok in enumerate(array(obj.data.vertices, "select", 1, "?").ravel()) if ok
        ]
        shot("格纹选区")
        yield from click(1220, 808)
        yield 0.5
        assert not panel.picker.current(c) and array_selection(obj) == initial
        yield from click(1220, 750)
        yield 0.7
        assert panel._last is None and panel.workbench.fingerprint(obj.data) != stamp
        yield from click(1145, 259)
        yield 0.75
        assert panel.workbench.fingerprint(obj.data) == stamp
        yield 0.5
        ui.active_panel_category = "连雕"
        v.view_distance = 42
        v.view_rotation = Euler((0.1, 0, 0)).to_quaternion()
        v.view_location = (0, 0, 0)
        yield 0.9
        region = next(r for r in a.regions if r.type == "WINDOW")
        x, y = region.x + region.width // 2, 1000 - region.y - region.height // 2
        send("mousemove", 1145, 153)
        yield 0.2
        send("click", 1)
        yield 0.35

        def drag(px, py, dx, dy, mod=None):
            send("mousemove", px, py)
            yield 0.14
            if mod:
                send("keydown", mod)
            send("mousedown", 1)
            yield 0.18
            send("mousemove", px + dx, py + dy)
            yield 0.4
            send("mouseup", 1)
            if mod:
                send("keyup", mod)
            yield 0.75

        active = kit.series_panel._active
        initial_radius = active.radius
        send("mousemove", x, y, "click", 4)
        yield 0.25
        assert active.radius > initial_radius
        send("click", 5)
        yield 0.25
        assert abs(active.radius - initial_radius) < 0.00001
        yield from drag(x - 110, y, 26, 0, "Control_L")
        assert 1 < len(active.pins) <= 32
        yield from drag(x, y, 26, 0, "Shift_L")
        assert 1 < len(active.handles) <= 16
        assert not set(active.handles).intersection(active.pins)
        send("key", "c")
        yield 0.3
        assert not active.handles and not active.pins
        yield from drag(x - 65, y, 7, 0, "Control_L")
        assert active.pins, "no pins"
        yield from drag(x, y, 9, 0, "Shift_L")
        assert active.handles, "no handles"
        yield from drag(x, y, 0, -25, "Alt_L")
        assert len(active.stack.past) == 1, "no stroke"
        first = active.stack.mesh["v"].copy()
        yield from drag(x + 98, y, 0, -7)
        assert len(active.stack.past) == 2, "no second stroke"
        second = active.stack.mesh["v"].copy()
        assert (first != second).any()
        send("key", "z")
        yield 0.4
        assert (first == active.stack.mesh["v"]).all()
        send("key", "y")
        yield 0.4
        assert (second == active.stack.mesh["v"]).all()
        send("key", "b")
        yield 0.4
        assert active.base_view
        send("key", "b", "t")
        yield 0.55
        assert not active.base_view and active.stripe
        shot("连雕")

        def press_hud(kind, number):
            boxes = kit.series_panel.hud.layout(active)[-1]
            _, _, bx, by, bw, bh, _ = next(b for b in boxes if b[:2] == (kind, number))
            send("mousemove", region.x + round(bx + 0.5 * bw), 1000 - region.y - round(by + 0.5 * bh))
            yield 0.15
            send("click", 1)
            yield 0.55

        yield from press_hud("step", 0)
        assert not active.stack.past and len(active.stack.future) == 2
        yield from press_hud("step", 1)
        assert (first == active.stack.mesh["v"]).all()
        send("key", "End")
        yield 0.45
        assert (second == active.stack.mesh["v"]).all()
        send("key", "j")
        yield 1.8
        assert len(active.stack.past) == 3 and len(active.stack.effective) == 1, active.notice
        solved = active.stack.effective[0]
        assert solved["row"]["原目标误差mm"] > 0 and solved["row"]["最大目标误差mm"] == 0
        assert "联解调整" in solved["row"] and "联解笔" in solved["pen"]
        shot("联解")
        yield from press_hud("step", 2)
        assert (second == active.stack.mesh["v"]).all() and len(active.stack.future) == 1
        send("mousemove", x, y)
        yield 0.3
        assert active.cursor and active.cursor[2] > 2
        send("keydown", "Control_L", "click", 5, "keyup", "Control_L")
        yield 0.35
        assert abs(active.strength - 0.95) < 0.001, active.strength
        distance = v.view_distance
        send("key", "f")
        yield 0.4
        assert v.view_distance < distance and active.saved_view
        send("key", "f")
        yield 0.4
        assert abs(v.view_distance - distance) < 0.0001 and not active.saved_view
        yield from press_hud("tool", 2)
        assert active.tool == 2
        send("mousemove", x, y)
        yield 0.2
        send("key", "v")
        yield 0.25
        send("click", 1)
        yield 1.1
        assert len(active.stack.past) == 3 and not active.stack.future, active.notice
        last = active.stack.past[-1]["row"]
        assert last["精修"] == "抚平" and abs(last["净扫量mm3"]) < 1e-7
        assert last["复查"]["邻区"]["内边数"] > 0 and last["复查"]["保护偏差mm"] == 0
        assert abs(last["复查"]["净扫量mm3"]) < 1.0e-7
        send("mousemove", x + 110, y - 65)
        yield 0.5
        shot("精修")
        yield from press_hud("step", 2)
        assert (second == active.stack.mesh["v"]).all()
        send("key", "Return")
        yield 0.4
        assert not kit.series_panel._active and len(json.loads(c.window_manager.clipboard)) == 2
        from morpheion_core.series import Stack
        from morpheion_core.loft import build as build_mesh
        import numpy as np

        copy = Stack(build_mesh(part["形体"])[0]).apply(json.loads(c.window_manager.clipboard))
        assert np.array_equal(copy.mesh["v"], second)
        assert panel.workbench.fingerprint(obj.data) == stamp
        ui.active_panel_category = "造型台"
        yield 0.8
        # Apply and revert both replace the generated mesh datablock.
        group.blocks = [(bpy.data.meshes, obj.data)]
        group.clear()
        c.scene.unit_settings.scale_length = 1.0
        docs = json.loads((folder / "motion.json").read_text())
        docs["静区"] = measured_fault(c)
        group = panel.workbench.create(c, docs["试片"])
        pad = group.parts["软垫"]
        c.view_layer.update()
        pad.select_set(True)
        c.view_layer.objects.active = pad
        v.view_location = (0.0, 0.0, 0.0)
        v.view_distance = 0.055
        v.view_rotation = Euler((0.5, 0.05, 0.15)).to_quaternion()
        c.view_layer.update()
        yield 0.8
        stamp = panel.workbench.fingerprint(pad.data)
        initial = array_selection(pad)
        for name, point in (("误带", 0), ("静区", 420)):
            c.window_manager.clipboard = json.dumps(docs[name], ensure_ascii=False)
            yield from click(1220, 539)
            yield 0.65
            assert panel.picker.current(c), name
            assert [
                i for i, ok in enumerate(array(pad.data.vertices, "select", 1, "?").ravel()) if ok
            ] == [point]
            shot(name)
            yield from click(1220, 565)
            yield 0.4
            assert not panel.picker.current(c) and array_selection(pad) == initial
        pad.location.x = 0.001
        c.view_layer.update()
        try:
            refused = bpy.ops.view3d.morpheion_agentkit_adaptive(action="REPORT") == {"CANCELLED"}
        except RuntimeError as e:
            refused = "已过期" in str(e)
        assert (
            refused and panel.workbench.fingerprint(pad.data) == stamp and initial == array_selection(pad)
        )
        pad.location.x = 0
        c.view_layer.update()
        yield 0.35


def desktop():
    import bpy as blender
    from mathutils import Euler as rotation

    global bpy, Euler, folder, installed, specimen
    bpy, Euler = blender, rotation
    from adaptive_accept import specimen
    from plugin_test import installed as install_package
    from functools import partial

    # Historical screen-coordinate trials target the user-selectable independent tabs.
    # The grouped layout has its own click and state-preservation trial.
    installed = partial(install_package, separate=os.environ.get("MORPHEION_AGENTKIT_TEST_REVIEW") != "导航")

    folder = Path(os.environ["TMPDIR"])
    if (
        bpy.app.background
        or bpy.data.filepath
        or not os.environ.get("MORPHEION_AGENTKIT_PRIVATE_DISPLAY")
        or os.environ.get("DISPLAY") != os.environ["MORPHEION_AGENTKIT_PRIVATE_DISPLAY"]
        or folder != Path.home()
    ):
        raise RuntimeError("桌面复验仅在新建的隔离 Xvfb 中运行")
    if os.environ.get("MORPHEION_AGENTKIT_TEST_REVIEW"):
        from review_desktop import trial as review_trial

        it = review_trial(send, shot, installed, folder)
    elif os.environ.get("MORPHEION_AGENTKIT_TEST_TOPOLOGY") == "1":
        from topology_desktop import trial

        it = trial(send, shot, installed)
    else:
        it = tasks()

    def advance():
        try:
            return next(it)
        except StopIteration:
            print("MORPHEION_AGENTKIT_DESKTOP_OK", flush=True)
        except Exception:
            traceback.print_exc()
            shot("中断")
        bpy.ops.wm.quit_blender()

    bpy.app.timers.register(advance, first_interval=1.15)


if __name__ == "__main__":
    desktop()
