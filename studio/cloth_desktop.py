"""Isolated UI exercise for a pair of sewn panels, with failure and preservation tests."""

import copy
import importlib
from morpheion_core import json_io as json
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler

from morpheion_core.live import array
from morpheion_core.workbench import fingerprint
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    panel = kit.cloth_panel
    link = panel.link
    obj, guide = panel.load(c, raw)
    name = obj.name
    original = obj[link.CHECK]
    initial = fingerprint(guide.data)
    points = array(obj.data.vertices, "co", 3)
    fixed_ids = np.flatnonzero(panel.Cloth(raw).pin)
    view = area.spaces.active.region_3d
    view.view_distance = 0.094
    view.view_location = (points.min(0) + points.max(0)) * 0.5
    view.view_rotation = Euler((1.35, 0.0, -0.12)).to_quaternion()
    area.spaces.active.overlay.show_overlays = True
    ui.active_panel_category = "裁片"
    yield 0.85
    assert ui.active_panel_category == "裁片"
    yield from click(send, 1098, 154)
    assert c.active_object == guide and not guide.hide_get(), "未点中编辑引导"
    shot("引导")
    guide.data.vertices[14].co.y -= 0.002
    guide.data.update()
    obj[link.THICK] = 0.55
    yield 0.4
    yield from click(send, 1098, 258)
    assert c.active_object == obj and guide.hide_get() and obj[link.CHECK] != original, "未更新衣件"
    assert np.array_equal(points[fixed_ids], array(obj.data.vertices, "co", 3)[fixed_ids]), "固定边变化"
    shot("重塑")
    yield from click(send, 1212, 258)
    assert obj[link.CHECK] == original and fingerprint(guide.data) == initial, "撤回失败"
    shot("复原")
    yield from click(send, 1107, 180)
    assert c.active_object != obj and c.active_object[link.CHECK] == original, "副本不同"
    send("key", "ctrl+z")
    yield 0.9
    assert len([o for o in c.scene.objects if o.get("生成器") == link.OWNER]) == 2, "撤销副本失败"
    obj = c.scene.objects[name]
    guide = obj[link.GUIDE]
    panel.select(c, obj)
    assert link.status(obj) == original
    tested = []
    for block, prop, expect in (
        (guide.data.vertices[0], "co", "固定"),
        (obj.data.vertices[8], "co", "手改"),
        (obj.data.uv_layers[link.UV].uv[10], "vector", "手改"),
        (guide.data.vertices[11], "co", "缝边"),
    ):
        before = getattr(block, prop).copy()
        getattr(block, prop)[0] += 0.001
        fixed = fingerprint(obj.data), fingerprint(guide.data)
        try:
            link.edit(c)
        except ValueError as ex:
            assert expect in str(ex), str(ex)
        else:
            raise AssertionError(expect + " 应拦截")
        assert (fingerprint(obj.data), fingerprint(guide.data)) == fixed
        setattr(block, prop, before)
        tested.append(expect)
    assert link.status(obj) == original
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "panels.json"
        op = bpy.ops.view3d.morpheion_agentkit_cloth_file
        assert "FINISHED" in op(action="SAVE", filepath=str(path))
        assert json.loads(path.read_bytes()) == raw
        assert "FINISHED" in op(action="ADD", filepath=str(path))
        assert c.active_object[link.CHECK] == original
    form = copy.deepcopy(raw)
    for item in form["裁片"]:
        item["固定行"] = 0
    trial, _ = panel.load(c, form)
    base = trial[link.CHECK]
    bpy.ops.mesh.primitive_cube_add(size=0.2, location=(0.0, 0.082, 0.03))
    block = c.active_object

    def choose(target):
        panel.select(c, block)
        target.select_set(True)
        c.view_layer.objects.active = target

    choose(obj)
    try:
        link.edit(c, fit=True)
    except ValueError as ex:
        assert "固定区" in str(ex), str(ex)
    else:
        raise AssertionError("固定区冲突未拦截")
    assert link.status(obj) == original
    choose(trial)
    before = link.measure(c)
    assert before["相交候选对"] and before["负向点数"]
    from morpheion_core.cloth import Cloth
    from morpheion_core.continuity import self_crossings

    support = link.support(c, trial, trial[link.GUIDE], 1000.0, True)
    cloth = Cloth(form)
    pushed = support.push(cloth.rest, 1.0, cloth.pin)

    def count_pair(fabric, skin):
        old = fabric.faces.copy()
        old[len(fabric.q) : 2 * len(fabric.q)] = fabric.q[:, ::-1]
        bad = old[:, [[0, 1, 2], [2, 3, 0]]].reshape(-1, 3)
        return [self_crossings(dict(v=skin, f=f))["严格相穿对"] for f in (bad, fabric.tri)]

    count = count_pair(cloth, cloth.shell(pushed))
    assert count == [8, 0], count
    saddle = Cloth(
        dict(
            名称="鞍面",
            厚度mm=0.2,
            裁片=[
                dict(
                    名称="弯布",
                    引导=[[[-8.0, 1.0, 8.0], [8.0, -1.0, 8.0]], [[-8.0, -1.0, -8.0], [8.0, 1.0, -8.0]]],
                )
            ],
        )
    )
    saddle_count = count_pair(saddle, saddle.skin)
    assert saddle_count == [4, 0], saddle_count
    yield 0.5
    yield from click(send, 1098, 346)
    assert c.active_object == trial and link.status(trial) == base, "测量不应改网格"
    yield from click(send, 1212, 346)
    after = link.measure(c)
    assert not after["相交候选对"] and after["最小有向距mm"] >= 0.9999, "未完成贴体避让"
    shot("避让")
    yield from click(send, 1212, 258)
    assert link.status(trial) == base, "避让后撤回失败"
    bind = importlib.import_module(kit.__name__ + ".cloth_fit")
    attachment = bind.Seat(support, cloth.rest)
    exposed = np.vstack([support.p, support.p * 0.35 + [290.0, 0.0, 0.0]])
    reversed_part = np.vstack([support.f, support.f[:, ::-1] + len(support.p)])
    try:
        bind.Support(exposed, reversed_part, closed=True)
    except ValueError as ex:
        assert "法向" in str(ex)
    else:
        raise AssertionError("部分反向的承载面未拦下")
    from morpheion_core.motion_frames import quaternion, rotation

    r = rotation(quaternion([10.0, 18.0, -4.0]))
    delta = np.array([-20.0, 34.0, 4.0])
    err = float(abs(attachment.at(support.p @ r.T + delta) - (cloth.rest @ r.T + delta)).max())
    assert err < 1.0e-7, f"随面坐标误差 {err}"
    radial = importlib.import_module(kit.__name__ + ".cloth_radial")
    polar = radial.Rings([0.0, 82.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0], [0.0, 50.0], 16)
    data = polar.measure(support, 200.0)
    assert np.max(abs(data[:, ::4] - 100.0)) < 0.001
    assert np.max(abs(data[:, 2::4] - 100.0 * np.sqrt(2.0))) < 0.001
    layers = importlib.import_module(kit.__name__ + ".cloth_pressure")
    result, stats = layers.pressure(cloth.rest, cloth.rest, support, 1.0, 80.0)
    assert stats["最小有向距mm"] >= 0.9999 and stats["推移次数"] > 0
    assert not support.measure(cloth.shell(result), cloth.tri)["相交候选对"]
    try:
        layers.pressure(cloth.rest, cloth.rest, support, 1.0, 80.0, np.zeros(cloth.n))
    except ValueError as ex:
        assert "固定区" in str(ex)
    else:
        raise AssertionError("固定区应阻止避让")
    slide = layers.SlidingSeat(support, cloth.rest, 20.0)
    anchor = cloth.rest @ r.T + delta
    assert abs(slide.at(support.p @ r.T + delta, anchor, 0.54) - anchor).max() < 1.0e-7
    grid_module = importlib.import_module(kit.__name__ + ".flow_grid")
    mesh_module = importlib.import_module(kit.__name__ + ".grid_mesh")
    from morpheion_core.lock_guard import evaluated

    lattice = grid_module.Grid([-45.0, -54.0, -10.0], [45.0, 0.0, 65.0], [5, 4, 5])
    stage = mesh_module.install(c, lattice, [lattice.rest, lattice.rest + [2.0, 0.0, 1.0]], [trial], "试摆")
    c.scene.frame_set(2)
    p, _ = evaluated(trial, c.evaluated_depsgraph_get(), 1000.0)
    assert np.max(abs(p - cloth.skin - [2.0, 0.0, 1.0])) < 0.0001
    controls = lattice.rest.copy()
    controls[:, 1] += (65.0 - controls[:, 2]) * 0.07
    shield = mesh_module.overlay(c, lattice, controls, [trial], "外层")
    after_overlay, _ = evaluated(trial, c.evaluated_depsgraph_get(), 1000.0)
    goal = lattice.at(controls, lattice.weights(p))
    overlay_error = float(abs(after_overlay - goal).max())
    assert overlay_error < 0.0001, overlay_error
    assert trial.modifiers[1].object == shield and trial.modifiers[0].object == stage
    try:
        mesh_module.overlay(c, lattice, controls, [trial], "重复")
    except ValueError:
        pass
    else:
        raise AssertionError("重复格架未拦下")
    trial.modifiers[1].show_viewport = False
    c.view_layer.update()
    restored, _ = evaluated(trial, c.evaluated_depsgraph_get(), 1000.0)
    assert np.array_equal(restored, p)
    c.scene.frame_set(1)
    from cloth_test import strip

    single = strip()
    draft, mesh = panel.load(c, single)
    old = fingerprint(draft.data), fingerprint(mesh.data), draft[link.CHECK]
    mesh.data.vertices[7].co.z -= 0.002
    mesh.data.update()
    yield 0.68
    yield from click(send, 1124, 372)
    assert link.BACK in draft, "没有触发松弛"
    first = Cloth(single)
    actual = Cloth(link.read(c))
    peak = float(abs(first.distortion(actual.rest) - 1.0).max())
    assert peak < 0.04 and np.array_equal(first.rest[first.pin], actual.rest[first.pin]), (
        "未改善或改动固定行"
    )
    yield from click(send, 1212, 258)
    assert old == (fingerprint(draft.data), fingerprint(mesh.data), draft[link.CHECK]), "松弛撤回不一致"
    from recut_examples import ease_example, face_example
    from recut_study import load_mesh, parameters

    for node in c.scene.objects:
        node.hide_set(True)
    source, params = face_example()
    v, faces, gap, options = parameters(params)
    obj, guide = panel.load(c, source)
    old_pair = fingerprint(obj.data), fingerprint(guide.data), obj[link.CHECK]
    obj[link.MARGIN] = gap
    carrier = load_mesh(c, v, faces)
    before_carrier = fingerprint(carrier.data)
    view.view_distance = 0.127
    view.view_location = (0.0, 0.0, -0.0015)
    view.view_rotation = Euler((1.31, 0.0, 0.21)).to_quaternion()
    area.spaces.active.shading.color_type = "MATERIAL"
    yield 0.74
    pre = link.inspect_shell(c, gap)
    assert not pre["通过"] and pre["顶点最小有向距mm"] > 6.0 and pre["采样最小有向距mm"] < 0.0
    shot("面间原形")
    yield from click(send, 1090, 422)
    assert link.BACK not in obj
    send("mousemove", 1210, 422)
    yield 0.25
    send("click", 1)
    yield 0.48
    send("key", "Return")
    yield 0.65
    send("mousemove", 200, 670)
    yield 0.45
    assert link.BACK in obj, "未应用整面避让"
    result = link.inspect_shell(c, gap)
    assert result["通过"] and result["绝对间距下界mm"] >= gap
    pinned = np.flatnonzero(Cloth(source).pin)
    expected = Cloth(source).skin[pinned] / 1000.0
    assert np.array_equal(array(obj.data.vertices, "co", 3)[pinned], expected.astype("f"))
    shot("面间避让")
    yield from click(send, 1212, 258)
    assert (
        old_pair == (fingerprint(obj.data), fingerprint(guide.data), obj[link.CHECK])
        and fingerprint(carrier.data) == before_carrier
    )
    carrier.select_set(True)
    c.view_layer.objects.active = obj
    try:
        link.edit(c, whole=dict(options, budget=0.001))
    except ValueError as exc:
        assert "限移" in str(exc)
    else:
        raise AssertionError("越限未拦截")
    assert old_pair == (fingerprint(obj.data), fingerprint(guide.data), obj[link.CHECK])
    obj.hide_set(True)
    carrier.hide_set(True)
    sleeve, recipe = ease_example()
    band, handle = panel.load(c, sleeve)
    mark = band[link.CHECK]
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "section.json"
        path.write_text(json.dumps(recipe))
        assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_cloth_file(action="SIZE", filepath=str(path))
        assert mark != band[link.CHECK] and link.BACK in band
        driver = Cloth(link.read(c))
        np.testing.assert_array_equal(driver.rest[driver.pin], Cloth(sleeve).rest[driver.pin])
        assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_cloth(action="BACK")
        assert band[link.CHECK] == mark
    return dict(
        整面改前=pre,
        整面改后=result,
        整面限移拦截=True,
        承载面未改=True,
        放量撤回一致=True,
        松弛后峰值=peak,
        松弛撤回=True,
        外格架关闭后复位=True,
        外格架峰差mm=overlay_error,
        避让推移=stats,
        截面实测=True,
        刚性滑移保留=True,
        实际点击=[
            "编辑引导",
            "更新衣件",
            "撤回一笔",
            "建静态副本",
            "测间隙",
            "避让",
            "撤回一笔",
            "松弛后应用",
            "撤回一笔",
            "查整面",
            "整面避让",
            "撤回一笔",
        ],
        引导操作="通过 RNA 改中段和厚度",
        固定边保留=True,
        撤回一致=True,
        配方往返=True,
        副本原生撤销=True,
        拒绝改写=tested,
        固定区冲突已拦截=True,
        避让前=before,
        避让后=after,
        避让旧剖分和修订相穿对=count,
        鞍面旧剖分和修订相穿对=saddle_count,
        随面峰差mm=err,
    )
