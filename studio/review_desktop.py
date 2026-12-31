"""Mouse and keyboard checks on a fresh display with the distributed add-on."""

from morpheion_core import json_io as json
import os
import importlib
import numpy as np
import bpy
from mathutils import Euler
from plugin_test import array_selection
from morpheion_core.routes import canonical
from viewport_delta import capture


def click(send, x, y):
    send("mousemove", x, y)
    yield 0.22
    send("click", 1)
    yield 0.35
    send("mousemove", 213, 719)
    yield 0.46


def setup(c, area):
    c.preferences.system.viewport_aa = "8"
    c.preferences.view.language = "zh_HANS"
    c.preferences.view.use_translate_interface = True
    for obj in c.scene.objects:
        obj.hide_set(True)
    sp = area.spaces.active
    sp.overlay.show_overlays = False
    sp.shading.type = "SOLID"
    sp.shading.color_type = "SINGLE"
    sp.shading.studio_light = "paint.sl"
    sp.shading.single_color = (0.41, 0.44, 0.5)
    sp.shading.show_specular_highlight = False
    sp.clip_start = 0.0001
    sp.clip_end = 10
    sp.show_gizmo = False
    view = sp.region_3d
    view.view_perspective = "ORTHO"
    view.view_location = (0, 0, 0)
    view.view_rotation = Euler((0.5, 0.05, 0.15)).to_quaternion()
    view.view_distance = 0.036
    sp.show_region_ui = True


def back(c, kit, area, raw, folder, send, shot):
    panel = kit.review_panel
    bench = kit.adaptive_panel.workbench
    actuator = importlib.import_module(kit.__name__ + ".actuator")
    pose = importlib.import_module(kit.__name__ + ".pose")
    doc, control = raw["密网"], raw["密控"]
    group = bench.create(c, doc)
    actuator.install(group, control, *pose.plan(doc, control)[:2])
    pad = group.parts["软垫"]
    pad.select_set(True)
    c.view_layer.objects.active = pad
    c.view_layer.update()
    cfg = c.window_manager.morpheion_agentkit_review
    flags = array_selection(pad)
    stamp = bench.fingerprint(pad.data)
    source = folder / "stroke.json"
    source.write_text(canonical(raw["细节"]))
    cfg.path = str(source)
    yield 0.9
    yield from click(send, 1075, 154)
    state = panel.valid(c)
    assert state["side"] == "密网原面" and len(state["ids"]["回传超差"]) > 0
    shot("超差")
    yield from click(send, 1150, 353)
    assert panel.picker.current(c)["item"]["点号"] == state["ids"]["回传超差"].tolist()
    # Navigate measured points without losing the multi-selection.
    rv = area.spaces.active.region_3d
    for x, pos in ((1220, 0), (1220, 1), (1100, 0), (1100, 34)):
        yield from click(send, x, 515)
        assert state["cursor"] == pos, (pos, state["cursor"])
        point = state["ids"]["回传超差"][pos]
        np.testing.assert_allclose(rv.view_location, state["xyz"][point], rtol=1e-6, atol=1e-9)
        assert panel.picker.current(c)["item"]["点号"] == state["ids"]["回传超差"].tolist()
    yield from click(send, 1150, 378)
    assert panel.picker.current(c)["item"]["点号"] == [222]
    yield from click(send, 1190, 302)
    assert cfg.view == "PIN"
    shot("保护点")
    yield from click(send, 1150, 434)
    assert flags == array_selection(pad)
    c.window_manager.clipboard = canonical(raw["保护"])
    yield from click(send, 1150, 154)
    assert panel.valid(c)["ids"]["保护失准"].tolist() == [518]
    yield from click(send, 1100, 325)
    assert area.spaces.active.region_3d.view_distance < 0.035
    shot("保护失准")
    yield from click(send, 1150, 405)
    assert panel.picker.current(c)["item"]["点号"] == [518]
    yield from click(send, 1150, 434)
    assert flags == array_selection(pad)
    c.view_layer.objects.active = group.parts["触块"]
    assert not panel.current(c)
    c.view_layer.objects.active = pad
    pad["控制_顶起"] = 1.0
    pad.update_tag(refresh={"OBJECT"})
    c.view_layer.update()
    yield 0.4
    assert not panel.current(c)
    try:
        panel.load(c, raw["保护"])
    except ValueError as exc:
        assert "过期" in str(exc)
    else:
        raise AssertionError("旧姿势仍可用")
    pad["控制_顶起"] = 0.0
    pad.update_tag(refresh={"OBJECT"})
    c.view_layer.update()
    assert flags == array_selection(pad) and stamp == bench.fingerprint(pad.data)
    return dict(
        超差点=len(state["ids"]["回传超差"]),
        保护点=[222],
        保护失准=[518],
        选区还原=True,
        姿势过期拦截=True,
        换件失效=True,
        逐点聚焦=True,
        源件未变=True,
    )


def trial(send, shot, installed, folder):
    c = bpy.context
    send("key", "Escape")
    yield 0.5
    raw = json.loads((folder / "review-input.json").read_bytes())
    area = next(a for a in c.screen.areas if a.type == "VIEW_3D")
    setup(c, area)
    with installed() as kit:
        yield 0.86
        ui = next(r for r in area.regions if r.type == "UI")
        if os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "导航":
            from sidebar_test import exercise
            results = yield from exercise(c, kit, area, ui, send, shot)
            (folder / "review.json").write_text(canonical(results))
            return
        if os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] in ("量体", "通用件", "骨架", "发束", "裁片", "关节", "关节弧", "折角", "饰组", "配色", "摄影", "联动", "碰撞", "补样", "同移","梳理","调色","复调","改摆","连拍","分槽","透光","适衣","覆层","扩口","转移","联片","柔摆","叠片","相位"):
            if os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="相位":
                from phase_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="柔摆":
                from sway_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="叠片":
                from drape_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="转移":
                from transfer_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="扩口":
                from flare_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="覆层":
                from cladding_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] in ("适衣","联片"):
                from allowance_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"]=="改摆":
                from hem_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] in ("调色","复调"):
                from grade_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "梳理":
                from groom_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "同移":
                from cohort_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "补样":
                from interpose_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "碰撞":
                from contact_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "联动":
                from response_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "透光":
                from glass_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "分槽":
                from slot_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "连拍":
                from burst_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "摄影":
                from photo_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "配色":
                from paint_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "关节弧":
                from flex_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "折角":
                from hinge_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "关节":
                from bend_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "饰组":
                from orn_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "裁片":
                from cloth_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "发束":
                from lock_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "骨架":
                from rig_desktop import exercise
            elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "通用件":
                from stock_desktop import exercise
            else:
                from measure_desktop import exercise

            results = yield from exercise(c, kit, area, ui, raw, send, shot)
            (folder / "review.json").write_text(canonical(results))
            return
        ui.active_panel_category = "迁移复查"
        yield 0.75
        assert ui.active_panel_category == "迁移复查"
        if os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "截面":
            results = yield from sections(c, kit, area, raw, folder, send, shot)
        elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] in ("原笔", "补点"):
            results = yield from projection(c, kit, area, raw, folder, send, shot)
        elif os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "峰值":
            results = yield from poses(c, kit, area, raw, folder, send, shot)
        else:
            assert os.environ["MORPHEION_AGENTKIT_TEST_REVIEW"] == "回传"
            results = yield from back(c, kit, area, raw, folder, send, shot)
        (folder / "review.json").write_text(canonical(results))


def poses(c, kit, area, raw, folder, send, shot):
    from hashlib import sha256
    from morpheion_core.live import Frame
    from morpheion_core.packet import surface_id

    panel = kit.review_panel
    bench = kit.adaptive_panel.workbench
    actuator = importlib.import_module(kit.__name__ + ".actuator")
    pose = importlib.import_module(kit.__name__ + ".pose")
    cfg = c.window_manager.morpheion_agentkit_review
    doc = raw["复查"]
    record = panel.checked(doc)
    label = record["档位"]
    part = record["部件"]
    source = folder / "峰值.json"
    source.write_text(canonical(doc))
    cfg.path = str(source)
    space = area.spaces.active
    rv = space.region_3d
    yaw, pitch = raw["视角"]
    views = []
    evidence = {}
    changed_pose = False
    for side, ctl, sig_name in (("原网", "原控", "原网指纹"), ("密网", "密控", "新网指纹")):
        spec = raw[side]
        program = json.loads(canonical(raw[ctl]))
        assert pose.stamp(spec) == record[side + "摘要"] and pose.stamp(program) == record[ctl + "摘要"]
        group = bench.create(c, spec)
        try:
            if program:
                axes, edits, cases = pose.plan(spec, program)
                actuator.install(group, program, axes, edits)
                _, w, r = next(case for case in cases if case[0] == label)
                assert (w, r) == (record["形态"], record["旋转度"])

            else:
                assert label == "静止" and not record["形态"] and not record["旋转度"]
            obj = group.parts[part]
            obj.select_set(True)
            c.view_layer.objects.active = obj
            c.view_layer.update()
            if program and label != "静止":
                yield 0.85
                yield from click(send, 1100, 206)
                assert panel.valid(c)["raw"]["档位"] == label
                panel.clear()
                area.tag_redraw()
            mesh = Frame(c).surface(obj.name)
            h = sha256(np.ascontiguousarray(mesh["v"]))
            h.update(np.ascontiguousarray(mesh["f"]))
            sig = h.hexdigest()
            assert (
                sig == record["全档读数"][sig_name]
                and surface_id(mesh["v"], mesh["f"]) == record["指纹"][side]
            )
            evidence[side] = sig
            flags = array_selection(obj)
            before = bench.fingerprint(obj.data)
            rv.view_rotation = Euler((np.pi / 2 - np.radians(pitch), 0, np.radians(yaw))).to_quaternion()
            rv.view_location = np.asarray(record["峰位mm"]) / group.unit
            rv.view_distance = record["半径mm"] * 3.25 / group.unit
            views.append([list(rv.view_location), list(rv.view_rotation), rv.view_distance])
            area.tag_redraw()
            yield 1.2
            yield from capture(
                shot, folder, side, c.preferences.system.viewport_aa, space.shading.studio_light
            )
            panel.load(c, doc)
            assert panel.valid(c)["stamp"] == record["指纹"][side]
            if side == "密网":
                panel.clear()
                yield 0.65
                yield from click(send, 1070, 154)
                state = panel.valid(c)
                assert cfg.layer == "原面"
                for name, x, y in (
                    ("原线", 1160, 330),
                    ("新线", 1235, 330),
                    ("形差", 1084, 355),
                    ("法向", 1160, 355),
                    ("映射", 1235, 355),
                ):
                    yield from click(send, x, y)
                    assert cfg.layer == name and panel.current(c) is state, (name, cfg.layer)
                    shot(name)
                yield from click(send, 1202, 379)
                assert panel.picker.current(c)["item"]["点号"] == [int(state["peak"])]
                yield from click(send, 1141, 407)
                assert flags == array_selection(obj)
                yield from click(send, 1100, 379)
                assert rv.view_distance < views[-1][2] and panel.current(c) is state
            assert flags == array_selection(obj) and before == bench.fingerprint(obj.data)
            if program:
                if label != "静止":
                    assert bpy.ops.object.morpheion_agentkit_peak_pose(restore=True) == {"FINISHED"}
                    assert not panel.current(c)
                else:
                    actuator.reset(c, group.parts, program["主件"], edits, axes)
                now = Frame(c).surface(obj.name)
                if surface_id(now["v"], now["f"]) not in record["指纹"].values():
                    assert not panel.current(c)
                    try:
                        panel.load(c, doc)
                    except ValueError as e:
                        assert "过期" in str(e)
                    else:
                        raise AssertionError("已变姿势仍可用")
                    changed_pose = True
        finally:
            panel.clear()
            group.clear()
            c.view_layer.update()
    assert views[0] == views[1]
    for name in ("原网", "密网", "原线", "新线", "形差", "法向", "映射"):
        p = folder / (name + ".json")
        data = json.loads(p.read_text())
        data.update(
            叠层=name,
            档位=label,
            相机=views[0],
            复查校验=doc["校验"],
            求值指纹=evidence["原网" if name == "原网" else "密网"],
        )
        p.write_text(canonical(data))
    return dict(
        档位=label,
        几何指纹=evidence,
        机位一致=True,
        控制一致=True,
        复现并还原=bool(record.get("动作绑定") and label != "静止"),
        选区还原=True,
        源件未变=True,
        姿势过期拦截=changed_pose,
        视角=raw["视角"],
    )


def projection(c, kit, area, raw, folder, send, shot):
    from morpheion_core.live import Frame
    from morpheion_core.packet import surface_id

    panel = kit.review_panel
    bench = kit.adaptive_panel.workbench
    cfg = c.window_manager.morpheion_agentkit_review
    doc = raw["复查"]
    record = panel.checked(doc)
    retained = record["类型"] == "补点"
    assert retained or record["类型"] == "回传"
    part = record["部件"]
    source = folder / "imprint.json"
    source.write_text(canonical(doc))
    cfg.path = str(source)
    rv = area.spaces.active.region_3d
    yaw, pitch = raw["视角"]
    if retained:
        tasks = (("原网", "完整密网", "密网带笔", "密网标记"), ("密网", "补点网", "补点网", "补点标记"))
    else:
        tasks = (("原网", "试笔前", "密网原面", None), ("密网", "密网试笔", "密网带笔", "回传标记"))
    sources = {}
    peaks = {}
    cameras = []
    stamps = {}
    for key, title, side, mark in tasks:
        if retained:
            groupname = "密网" if key == "原网" else "补点网"
            wanted = record["点组"][groupname]
            k = (wanted["必留中点"] or wanted["过渡中点"])[0]
        else:
            k = record["点组"]["回传峰点"][0]
        peaks[side] = k
        sources[title] = side
        if mark:
            sources[mark] = side
        group = bench.create(c, raw[key])
        try:
            obj = group.parts[part]
            obj.select_set(True)
            c.view_layer.objects.active = obj
            c.view_layer.update()
            mesh = Frame(c).surface(obj.name)
            if key == "原网":
                center = mesh["v"][k]
            pose = surface_id(mesh["v"], mesh["f"])
            assert pose == record["指纹"][side]
            stamps[side] = pose
            flags = array_selection(obj)
            before = bench.fingerprint(obj.data)
            rv.view_rotation = Euler((np.pi / 2 - np.radians(pitch), 0, np.radians(yaw))).to_quaternion()
            rv.view_location = center / group.unit
            rv.view_distance = raw["半径"] * 3.25 / group.unit
            cameras.append([list(rv.view_location), list(rv.view_rotation), rv.view_distance])
            area.tag_redraw()
            yield 1.25
            yield from capture(
                shot,
                folder,
                title,
                c.preferences.system.viewport_aa,
                area.spaces.active.shading.studio_light,
            )
            yield from click(send, 1070, 154)
            state = panel.valid(c)
            assert state["stamp"] == pose and state["peak"] == k
            if state["side"] != side:
                # A solution retaining every point can be identical to the full dense grid.
                assert record["指纹"][state["side"]] == record["指纹"][side]
                if retained:
                    assert state["edges"] == record["连边摘要"][side]
                    assert all(state["ids"][kind].tolist() == v for kind, v in wanted.items())
            if mark:
                yield 0.45
                shot(mark)
            if retained:
                area_region = next(r for r in area.regions if r.type == "WINDOW")
                with c.temp_override(area=area, region=area_region):
                    for kind in ("必留中点", "过渡中点"):
                        if not wanted[kind]:
                            continue
                        for action in (kind, "NEXT"):
                            assert bpy.ops.view3d.morpheion_agentkit_review(action=action) == {"FINISHED"}
                        assert panel.picker.current(c)["item"]["点号"] == wanted[kind][:1024]
                        np.testing.assert_allclose(
                            rv.view_location, state["xyz"][wanted[kind][0]], rtol=1e-6, atol=1e-8
                        )
                        assert bpy.ops.view3d.morpheion_agentkit_review(action="RESTORE") == {"FINISHED"}
                    assert bpy.ops.view3d.morpheion_agentkit_review(action="FOCUS") == {"FINISHED"}
                    np.testing.assert_allclose(rv.view_location, state["xyz"][k], rtol=1e-6, atol=1e-8)
            elif mark:
                yield from click(send, 1210, 328)
                assert panel.picker.current(c)["item"]["点号"] == [k]
                yield from click(send, 1150, 433)
                yield from click(send, 1090, 328)
                np.testing.assert_allclose(rv.view_location, state["xyz"][k], rtol=1e-6, atol=1e-8)
                assert np.isclose(rv.view_distance, state["radius"] * 2.65, rtol=1e-5)
            assert flags == array_selection(obj) and before == bench.fingerprint(obj.data)
        finally:
            panel.clear()
            group.clear()
            c.view_layer.update()
    assert cameras[0] == cameras[1]
    for title, side in sources.items():
        p = folder / (title + ".json")
        meta = json.loads(p.read_text())
        meta.update(
            叠层=title,
            复查校验=doc["校验"],
            相机=cameras[0],
            求值指纹=stamps[side],
        )
        p.write_text(canonical(meta))
    return dict(
        峰点=peaks if retained else k,
        机位一致=True,
        几何指纹=stamps,
        选区还原=True,
        源件未变=True,
        视角=raw["视角"],
    )


def sections(c, kit, area, raw, folder, send, shot):
    from morpheion_core.live import Frame
    from morpheion_core.packet import surface_id

    panel = kit.review_panel
    bench = kit.adaptive_panel.workbench
    cfg = c.window_manager.morpheion_agentkit_review
    doc = raw["复查"]
    record = panel.checked(doc)
    assert record["类型"] == "截面"
    source = folder / "section.json"
    source.write_text(canonical(doc))
    cfg.path = str(source)
    yaw, pitch = raw["视角"]
    k = record["点档"][0]
    rv = area.spaces.active.region_3d
    views = []
    sigs = {}
    count = {}
    for side, spec in raw["网格"].items():
        group = bench.create(c, spec)
        try:
            obj = group.parts[record["部件"]]
            obj.select_set(True)
            c.view_layer.objects.active = obj
            c.view_layer.update()
            mesh = Frame(c).surface(obj.name)
            sigs[side] = surface_id(mesh["v"], mesh["f"])
            assert sigs[side] == record["指纹"][side]
            before = bench.fingerprint(obj.data)
            flags = array_selection(obj)
            if not views:
                center = mesh["v"][k] / group.unit
            rv.view_location = center
            rv.view_rotation = Euler((np.pi / 2 - np.radians(pitch), 0, np.radians(yaw))).to_quaternion()
            rv.view_distance = record["测站"][side]["半径mm"] * 3.6 / group.unit
            views.append([list(rv.view_location), list(rv.view_rotation), rv.view_distance])
            area.tag_redraw()
            yield 0.95
            yield from click(send, 1070, 154)
            state = panel.valid(c)
            count[side] = len(state["curves"])
            item = record["测站"][side]
            ref = item.get("邻向参考", {})
            assert state["peak"] == k and count[side] == (
                2 if not item["展开"]["缺测"] or "分侧截面" in ref else 0
            )
            if ref:
                assert [i for i, _ in state["stops"]] == [
                    ref["指定射线"].index(r["射线号"]) for r in item["中断来源"] if "路径mm" in r
                ]
            yield 0.58
            title = side + "截面"
            shot(title)
            path = folder / (title + ".json")
            data = json.loads(path.read_bytes())
            data.update(
                叠层=title,
                复查校验=doc["校验"],
                相机=views[0],
                求值指纹=sigs[side],
                点档=record["点档"],
            )
            path.write_text(canonical(data))
            window = next(r for r in area.regions if r.type == "WINDOW")
            with c.temp_override(area=area, region=window):
                for group_name, field in (("中断止边", "止边"), ("折返面点", "折返面")):
                    expected = {
                        v
                        for r in item.get("中断来源", [])
                        if r["射线号"] in ref.get("指定射线", [])
                        for v in r.get(field, [])
                    }
                    if expected:
                        assert bpy.ops.view3d.morpheion_agentkit_review(action=group_name) == {"FINISHED"}
                        assert panel.picker.current(c)["item"]["点号"] == sorted(expected)
                        assert bpy.ops.view3d.morpheion_agentkit_review(action="RESTORE") == {"FINISHED"}
                        assert array_selection(obj) == flags
                assert bpy.ops.view3d.morpheion_agentkit_review(action="截面测站") == {"FINISHED"}
                assert panel.picker.current(c)["item"]["点号"] == [k]
                assert bpy.ops.view3d.morpheion_agentkit_review(action="FOCUS") == {"FINISHED"}
                np.testing.assert_allclose(rv.view_location, state["center"], rtol=1.0e-6, atol=1.0e-8)
                assert bpy.ops.view3d.morpheion_agentkit_review(action="RESTORE") == {"FINISHED"}
            assert array_selection(obj) == flags and before == bench.fingerprint(obj.data)
        finally:
            panel.clear()
            group.clear()
            c.view_layer.update()
    assert all(v == views[0] for v in views)
    return dict(
        选区还原=True,
        源件未变=True,
        机位一致=True,
        截面条数=count,
        点档=record["点档"],
        几何指纹=sigs,
        视角=raw["视角"],
    )


def check_layer(c, opt, hs, ob, loc, send, shot, *, allowance=False):
    assert not opt.token
    yield 0.1
    yield from click(send, 1100, 180)
    yield 0.4
    assert opt.token, opt.message
    token = opt.token
    shot("试算")
    yield from click(send, 1217, 180)
    yield 0.65
    assert not opt.token and "已装入" in opt.message and c.scene.frame_current_final == loc, opt.message
    saved = hs.verify(c, ob)
    assert saved["批次"] == token
    shot("装入")
    yield from click(send, 1088, 205)
    yield 0.34
    assert "复核" in opt.message and c.scene.frame_current_final == loc, opt.message
    shot("复测")
    yield from click(send, 1169, 205)
    yield 0.31
    peak = saved["峰移位置"][0] if allowance else saved["峰帧"]
    assert "已定位" in opt.message and c.scene.frame_current_final == peak, opt.message
    shot("峰帧")
    return saved
