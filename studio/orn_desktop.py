"""Interactive tests on an isolated Blender instance and an installed public plugin."""

from morpheion_core import json_io as json
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler

from morpheion_core.live import array
from morpheion_core.workbench import fingerprint
from orn_cli import bowed, example, laminate, placements, radial
from orn_test import collision
from review_desktop import click


def mesh_probes(kit):
    import importlib

    probe = importlib.import_module(kit.__name__ + ".orn_probe")
    route = importlib.import_module(kit.__name__ + ".orn_route")
    passage = route.Passage([-2.0, -2.0, -2.0], 1.0, [5, 5, 5], 3.0)
    passage.surface([[0.0, -20.0, -20.0], [0.0, 20.0, -20.0], [0.0, 0.0, 20.0]], [[0, 1, 2]], "大挡面")
    np.testing.assert_allclose(passage.field, abs(passage.points[:, 0]), atol=1.0e-6)
    try:
        passage.find([0, 2, 2], [4, 2, 2], 0.3)
    except ValueError as exc:
        assert "连续路径" in str(exc), exc
    else:
        raise AssertionError("路线穿过挡面")
    i = np.arange(90 * 90).reshape(90, 90)
    p = np.column_stack([np.indices(i.shape).reshape(2, -1).T, np.zeros(i.size)])
    a = i[:-1, :-1].ravel()
    f = np.concatenate([np.column_stack([a, a + 1, a + 90]), np.column_stack([a + 1, a + 91, a + 90])])
    plate = probe.Shell(p, f)
    small = probe.Shell([[4.3, 33.4, -1.0], [8.5, 36.1, 1.0], [3.0, 34.0, 1.0]], [[0, 1, 2]])
    reduced = plate.query(small)
    full = plate.query(small, crop=False)
    assert reduced and sorted(reduced) == sorted(full)
    return dict(挡面阻断=True, 格点数=len(passage.field), 全量面数=len(f), 候选对=len(full), 裁剪一致=True)


def exercise(c, kit, area, ui, raw, send, shot):
    panel = kit.orn_panel
    h = panel.link
    obj, guide = panel.load(c, raw)
    initial = obj[h.CHECK]
    before = fingerprint(guide.data)
    space = area.spaces.active
    space.region_3d.view_distance = 0.23
    space.region_3d.view_location = (0.011, 0.0, 0.021)
    space.region_3d.view_rotation = Euler((1.40, 0.0, -0.15)).to_quaternion()
    space.shading.color_type = "MATERIAL"
    space.overlay.show_overlays = True
    ui.active_panel_category = "饰组"
    yield 0.9
    assert ui.active_panel_category == "饰组"
    yield from click(send, 1098, 154)
    assert c.active_object == guide, "没有选到引导"
    shot("引导")
    anchor = array(guide.data.vertices, "co", 3)[:7].copy()
    guide.data.vertices[8].co.z += 0.018
    guide.data.update()
    yield 0.32
    yield from click(send, 1098, 205)
    assert c.active_object == obj and obj[h.CHECK] != initial, "没有更新"
    assert np.array_equal(array(guide.data.vertices, "co", 3)[:7], anchor)
    shot("修形")
    yield from click(send, 1210, 205)
    assert obj[h.CHECK] == initial and fingerprint(guide.data) == before, "没有撤回"
    shot("回位")
    saved = obj.name
    yield from click(send, 1098, 180)
    assert c.active_object != obj and c.active_object[h.CHECK] == initial, "没有静态副本"
    send("key", "ctrl+z")
    yield 0.9
    assert sum(o.get("生成器") == h.OWNER for o in c.scene.objects) == 2
    obj = c.scene.objects[saved]
    guide = obj[h.GUIDE]
    panel.select(c, obj)
    rejected = []
    for block, attr, expect in (
        (guide.data.vertices[6], "co", "保护点"),
        (obj.data.vertices[1], "co", "手改"),
        (obj.data.uv_layers[h.UV].uv[5], "vector", "手改"),
    ):
        old = getattr(block, attr).copy()
        getattr(block, attr)[0] += 0.001
        fixed = fingerprint(guide.data), fingerprint(obj.data)
        try:
            h.edit(c)
        except ValueError as exc:
            assert expect in str(exc), str(exc)
        else:
            raise AssertionError("未拦截 " + expect)
        assert fixed == (fingerprint(guide.data), fingerprint(obj.data))
        setattr(block, attr, old)
        rejected.append(expect)
    assert h.status(obj) == initial
    with tempfile.TemporaryDirectory() as temp:
        path = str(Path(temp) / "ornaments.json")
        op = bpy.ops.view3d.morpheion_agentkit_orn_file
        assert "FINISHED" in op(action="SAVE", filepath=path) and json.loads(Path(path).read_bytes()) == raw
        plan = Path(temp) / "motion.json"
        plan.write_text(json.dumps(example()[1]))
        assert "FINISHED" in op(action="RIG", filepath=str(plan))
        item, wire = h.pair(c)
        assert item != obj and len(item.modifiers[0].object.data.bones) == 4
        c.scene.frame_set(19)
        obj.hide_set(True)
        yield 0.48
        shot("收展")
        try:
            h.edit(c)
        except ValueError as exc:
            assert "绑定" in str(exc)
        else:
            raise AssertionError("改写了绑定件")
        obj.hide_set(False)
        assert h.status(obj) == initial
    bad, run = collision()
    bad_item, _ = panel.load(c, bad)

    def roster():
        return tuple(
            (len(group), tuple(sorted(group.keys())))
            for group in (
                bpy.data.meshes,
                bpy.data.objects,
                bpy.data.actions,
                bpy.data.armatures,
                bpy.data.materials,
            )
        )

    state = roster()
    try:
        panel.animated_copy(c, run)
    except ValueError as exc:
        assert "1.5 帧" in str(exc), str(exc)
    else:
        raise AssertionError("相撞的副本未拦截")
    assert roster() == state and c.active_object == bad_item and c.scene.frame_current == 19
    for o in c.scene.objects:
        o.hide_set(True)
    c.scene.frame_set(1)
    patch = placements()
    stamp, _ = panel.load(c, patch["模板"])
    support = bpy.data.meshes.new("承载")
    info = patch["承载面"]
    support.from_pydata((np.array(info["点"]) / 1000.0).tolist(), [], info["三角"])
    support.update()
    mount = bpy.data.objects.new("承载", support)
    c.scene.collection.objects.link(mount)
    for f in support.polygons:
        f.select = True
    mount.select_set(True)
    c.view_layer.objects.active = stamp
    c.view_layer.update()
    yield 0.45
    yield from click(send, 1110, 264)
    laid = c.active_object
    assert laid != stamp and len(h.Assembly(h.read(c)).parts) == 8, "未沿四面排列"
    stamp.hide_set(True)
    space.region_3d.view_distance = 0.082
    space.region_3d.view_location = (0.0, 0.0, 0.01)
    space.region_3d.view_rotation = Euler((0.47, 0.0, 0.25)).to_quaternion()
    yield 0.5
    shot("排列")
    mount.select_set(True)
    c.view_layer.objects.active = laid
    status = panel.touching(c)
    assert status["候选对"] == 0, status
    mount.location.z = 0.003
    c.view_layer.update()
    hit = panel.touching(c)
    assert hit["候选对"] > 0 and hit["涉及件数"] > 0, hit
    yield from click(send, 1110, 290)
    assert h.status(laid) == laid[h.CHECK]
    # The carrier crosses the jewellery only between two integer frames.
    for tick, dz in ((1, -0.002), (2, 0.008)):
        mount.location.z = dz
        mount.keyframe_insert(data_path="location", frame=tick, index=2)
    c.scene.frame_set(4, subframe=0.25)
    scan = bpy.ops.view3d.morpheion_agentkit_orn_sweep
    assert "FINISHED" in scan(action="SCAN", begin=1, end=2, half=True)
    data = json.loads(c.window_manager.morpheion_agentkit_orn_trace_report)["结果"]
    assert data["采样数"] == 3 and data["检出时刻数"] == 1 and data["首次"]["帧"] == 1.5, data
    assert c.scene.frame_current_final == 4.25
    assert "FINISHED" in scan(action="FIRST") and c.scene.frame_current_final == 1.5
    mount.location.x = 0.25
    c.view_layer.update()
    try:
        stale = scan(action="PEAK")
    except RuntimeError as exc:
        assert "重查" in str(exc), str(exc)
    else:
        assert "CANCELLED" in stale
    assert c.scene.frame_current_final == 1.5
    mount.location.x = 0.0
    stamp.hide_set(False)
    panel.select(c, stamp)
    mount.select_set(True)
    c.view_layer.update()
    assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_orn_follow(end=5, shift=1.2, scale=0.64, turn=12.0)
    moving = c.active_object
    assert (
        c.scene.frame_current_final == 1.5
        and moving != stamp
        and len(moving.modifiers[0].object.data.bones) == 4
    )
    assert h.status(stamp) == stamp[h.CHECK] and len(h.read(c)["零件"]) == 8
    c.scene.frame_set(1)
    panel.select(c, stamp)
    mount.select_set(True)
    c.view_layer.update()
    assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_orn_follow(
        end=5, shift=1.2, scale=0.64, turn=12.0, radius=69.0
    )
    patched = c.active_object
    assert patched not in (stamp, moving) and len(patched.modifiers[0].object.data.bones) == 4
    assert h.status(stamp) == stamp[h.CHECK] and c.scene.frame_current_final == 1.0
    from orn_cli import lace

    lace_raw, lace_run = lace()
    strand, _ = panel.load(c, lace_raw)
    before = h.status(strand)
    moving_thread, rig, n = panel.animated_copy(c, lace_run)
    assert moving_thread != strand and len(rig.data.bones) == 3 and n == 25 and before == h.status(strand)
    panel.select(c, strand)
    snapshot = roster()
    lace_run["柔链"]["线"]["边长比"] = [0.999, 1.001]
    try:
        panel.animated_copy(c, lace_run)
    except ValueError as exc:
        assert "柔链" in str(exc) and "边长比" in str(exc), str(exc)
    else:
        raise AssertionError("过度拉伸未被拦截")
    assert (
        roster() == snapshot
        and c.active_object == strand
        and h.status(strand) == before
        and c.scene.frame_current_final == 1.0
    )
    from orn_cli import avoidance
    from orn_test import missing_half

    raw_p, spin = avoidance()
    plate, _ = panel.load(c, raw_p)
    replica, carrier, _ = panel.animated_copy(c, spin)
    assert replica != plate and c.scene.frame_current == 1
    panel.select(c, plate)
    saved = roster()
    try:
        panel.animated_copy(c, missing_half()[1])
    except ValueError as e:
        assert "1.5 帧" in str(e) and "障碍球" in str(e), str(e)
    else:
        raise AssertionError("半帧障碍球未拒收")
    assert roster() == saved and c.active_object == plate
    carrier.hide_set(False)
    carrier.select_set(True)
    c.scene.frame_set(8, subframe=0.5)
    c.view_layer.update()
    original = h.status(plate)
    try:
        panel.bone_copy(c, carrier, "不存在", 19)
    except ValueError:
        pass
    else:
        raise AssertionError("错误原骨没有回退")
    assert c.active_object == plate and roster() == saved
    assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_orn_bone(bone="FKO_垂摆", end=25)
    attached = c.active_object
    assert (
        c.scene.frame_current_final == 8.5 and attached != plate and attached.modifiers[0].object == carrier
    )
    assert attached[h.GUIDE].modifiers[0].object == carrier and h.status(plate) == original
    c.scene.frame_set(1)
    # A new chain can be made interactively without an input file.
    for node in c.scene.objects:
        node.hide_set(True)
    edge_mesh = bpy.data.meshes.new("选边")
    edge_mesh.from_pydata(
        [(-0.040, 0.0, 0.0), (-0.016, 0.0, 0.016), (0.006, 0.0, 0.019), (0.035, 0.0, 0.014)],
        [(0, 1), (2, 3), (2, 1)],
        [],
    )
    edge_mesh.update()
    line = bpy.data.objects.new("选边", edge_mesh)
    c.scene.collection.objects.link(line)
    line.location = (0.002, 0.003, 0.004)
    panel.select(c, line)
    for edge in edge_mesh.edges:
        edge.select = True
    c.view_layer.update()
    base = fingerprint(edge_mesh)
    assert "FINISHED" in bpy.ops.ed.undo_push(message="选边试片")
    space.region_3d.view_distance = 0.138
    space.region_3d.view_rotation = Euler((1.48, 0.0, 0.0)).to_quaternion()
    yield 0.6
    send("mousemove", 1110, 180)
    yield 0.2
    send("click", 1)
    yield 0.55
    send("key", "Return")
    yield 0.7
    send("mousemove", 213, 719)
    yield 0.45
    assert c.active_object != line and c.active_object.get("生成器") == h.OWNER, "未从边链新建翼片"
    first = h.read(c)["零件"][0]
    assert first["形"] == "翼片" and fingerprint(edge_mesh) == base
    np.testing.assert_allclose(first["路径"][0][:3], [-38.0, 3.0, 4.0], atol=1e-5)
    line.hide_set(True)
    yield 0.3
    shot("沿线")
    line_name = line.name
    send("key", "ctrl+z")
    yield 0.85
    line = c.scene.objects[line_name]
    assert c.active_object == line and fingerprint(line.data) == base, "沿线撤回失败"
    line.hide_set(False)
    panel.select(c, line)
    assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_orn_trace(
        mode="BEADS", reverse=True, half=0.38, radius=1.6, spacing=5.0
    )
    beads = h.read(c)
    np.testing.assert_allclose(beads["零件"][0]["路径"][0][:3], [37.0, 3.0, 18.0], atol=1e-5)
    assert len(beads["零件"]) > 10 and fingerprint(line.data) == base
    line.hide_set(True)
    yield 0.35
    shot("珠链")
    folded, _ = panel.load(c, bowed()[0])
    first = folded[h.CHECK]
    before = fingerprint(folded[h.GUIDE].data)
    control = folded[h.GUIDE]
    control.data.vertices[3].co.y += 0.001
    control.data.update()
    h.edit(c)
    assert folded[h.CHECK] != first
    h.edit(c, True)
    assert folded[h.CHECK] == first and fingerprint(control.data) == before
    rear, _ = panel.load(c, laminate()["原组"])
    previous = rear[h.CHECK]
    run = bpy.ops.view3d.morpheion_agentkit_orn_repeat
    assert "FINISHED" in run(mode="STACK", gap=0.8, pin=True)
    assert c.active_object != rear and rear[h.CHECK] == previous
    assert h.read(c)["零件"][0] == laminate()["原组"]["零件"][0]
    pilot, _ = panel.load(c, radial()["模板"])
    assert "FINISHED" in run(mode="REPEAT", copies=9)
    assert c.active_object != pilot and len(h.read(c)["零件"]) == 18
    assert h.status(pilot) == pilot[h.CHECK]
    import importlib
    from unittest.mock import patch

    from branch_study import make_support
    from morpheion_core.orn_branch_plan import example as branch_spec
    from morpheion_core.orn_branch_plan import parse

    raw_demo = branch_spec()
    c.window.scene = bpy.data.scenes.new("原骨与子摆")
    c.scene.frame_start = 1
    c.scene.frame_end = len(raw_demo["原骨"]["角度"])
    c.scene.render.fps = 24
    cfg = raw_demo["随动"]
    arm = make_support(c, kit, raw_demo, parse(raw_demo)[1])
    left, _ = panel.load(c, raw_demo["饰组"])
    arm.select_set(True)
    arm.data.bones.active = arm.data.bones["FKO_轴"]
    c.scene.cursor.location = tuple(x * 0.001 for x in cfg["支点mm"])
    c.scene.frame_set(8, subframe=0.5)
    branch = importlib.import_module(kit.__name__ + ".orn_branch")
    c.view_layer.update()
    old = h.status(left)
    saved = roster()
    with patch.object(branch, "compare", side_effect=ValueError("断链")):
        try:
            branch.copy(c, arm, "FKO_轴", 25, cfg)
        except ValueError as e:
            assert str(e) == "断链", str(e)
        else:
            raise AssertionError("没有检查挂点")
    assert (
        c.scene.frame_current_final == 8.5
        and c.active_object == left
        and arm.select_get()
        and h.status(left) == old
        and roster() == saved
    )
    left_name = left.name
    arm_name = arm.name
    yield 0.5
    assert "FINISHED" in bpy.ops.ed.undo_push(message="原骨座")
    shot("挂座")
    yield from click(send, 1108, 444)
    yield 0.45
    send("key", "Return")
    yield 1.35
    item, wire = h.pair(c)
    chain = item.modifiers[0].object
    assert item != left and chain != arm and wire.modifiers[0].object == chain
    assert arm == chain.pose.bones["FKO_原骨座"].constraints[0].targets[0].target
    assert c.scene.frame_current_final == 8.5 and h.status(left) == old
    left.hide_set(True)
    arm.hide_set(True)
    yield 0.4
    shot("子摆")
    send("key", "ctrl+z")
    yield 0.95
    assert c.active_object.name == left_name and h.status(c.active_object) == old
    assert c.scene.frame_current_final == 8.5 and arm_name in c.scene.objects
    assert roster() == saved, "随原骨撤回残留"
    return dict(
        原骨挂座=True,
        子摆失败后保留原件=True,
        子摆原生撤销=True,
        沿线反向珠数=len(beads["零件"]) - 1,
        沿线原生撤销=True,
        弧面撤回=True,
        环排副本件数=18,
        分层首件保留=True,
        首次相交帧=data["首次"]["帧"],
        挂面随动数=4,
        邻域随动数=4,
        柔链原生联动=True,
        柔链超伸已撤回=True,
        复用既有骨架=True,
        错骨已回退=True,
        摆杆副本=True,
        半帧球障已回退=True,
        障碍面与裁剪=mesh_probes(kit),
        拦截过期定位=True,
        实际点击=[
            "编辑引导",
            "更新饰组",
            "撤回一笔",
            "建静态副本",
            "沿已选三角面排列",
            "查相交",
            "由已选边链生成",
            "随原骨摆动副本",
        ],
        拦截=rejected,
        动态副本=4,
        相撞副本回退帧=1.5,
        撤回一致=True,
        副本原生撤销=True,
        工程帧保留=True,
        沿面件数=8,
        推入承载面前=status,
        推入承载面后=hit,
    )
