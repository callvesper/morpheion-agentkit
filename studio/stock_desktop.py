"""Drive the shipped shelf in a disposable desktop with a real grip mesh."""

from morpheion_core import json_io as json
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Euler

from morpheion_core.live import array
from morpheion_core.routes import canonical
from review_desktop import click


def split_test(c, kit, panel, bench, source):
    from morpheion_core.pose import stamp
    from morpheion_core.stock import encode, pack

    # One arm of a concave polygon and a second, independent folded strip.
    stock = c.scene.morpheion_agentkit_stock
    count = len(stock.parts)
    data = bpy.data.meshes.new("单面折角")
    ob = bpy.data.objects.new("单面折角", data)
    c.scene.collection.objects.link(ob)
    try:
        data.from_pydata(
            [(0.0, 0.0, 0.0), (0.003, 0.0, 0.0), (0.001, 0.001, 0.0), (0.0, 0.003, 0.0)], [], [[0, 1, 2, 3]]
        )
        layer = data.uv_layers.new()
        corner = np.array([[0.0, 0.0], [0.90, 0.05], [0.45, 0.42], [0.05, 0.90]], dtype="f")
        layer.uv.foreach_set("vector", corner.ravel())
        data.polygons[0].select = True
        data.update()
        panel.select(c, ob)
        baseline = bench.fingerprint(data)
        try:
            panel.selection(c, "其他", "左", "折角")
        except ValueError as e:
            assert "内凹" in str(e)
        else:
            raise AssertionError("内凹面应由用户选择拆面")
        stock.kind = "其他"
        stock.side = "左"
        stock.label = "折角"
        assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_stock(action="SPLIT")
        piece = panel.current(stock)
        mesh = panel.decode(piece)
        assert len(stock.parts) == count + 1 and len(mesh["faces"]) == 2 and len(piece["接口"]) == 4
        assert np.array_equal(mesh["uv"], corner[np.ravel(mesh["faces"])])
        assert bench.fingerprint(data) == baseline and len(data.polygons) == 1
    finally:
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.meshes.remove(data)
        panel.select(c, source)
    # A failed second member must undo a successful first import.
    vertices = np.array([[x, y, z] for x, y in [(0, 0), (3, 2), (0, 2), (3, 0)] for z in (0, 2)], float)
    folded = encode(
        "其他",
        "回折",
        stamp([1]),
        vertices,
        [[i, i + 2, i + 3, i + 1] for i in (0, 2, 4)],
        [[0, 3, "折面"]],
    )
    assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_stock(action="REMOVE")
    previous = stock.index, stock.kind, [row.key for row in stock.parts]
    try:
        panel.import_data(stock, pack([piece, folded]))
    except ValueError as e:
        assert "相穿" in str(e)
    else:
        raise AssertionError("相穿件进入了候选列表")
    assert (stock.index, stock.kind, [row.key for row in stock.parts]) == previous
    return dict(原剖分拆面=True, 角点UV不变=True, 原面未拆=True, 整库失败回退=True)


def exercise(c, kit, area, ui, raw, send, shot):
    panel = kit.stock_panel
    bench = kit.adaptive_panel.workbench
    group = bench.create(c, raw["配方"])
    source = group.parts["柄"]
    panel.select(c, source)
    cfg = c.scene.morpheion_agentkit_stock
    cfg.label = "握把"
    cfg.kind = "其他"
    cfg.scale = (1.08, 0.95, 1.05)
    cfg.band = 5
    selected = np.zeros(len(source.data.polygons), bool)
    for a, b, k, _ in raw["配方"]["部件"][0]["面组"]:
        if k in raw["选区"]["面组"]:
            selected[a:b] = True
    source.data.polygons.foreach_set("select", selected)
    source.data.update()
    view = area.spaces.active.region_3d
    view.view_distance = 0.084
    view.view_location = (0.015, 0.0, -0.003)
    view.view_rotation = Euler((1.13, -0.02, -0.31)).to_quaternion()
    ui.active_panel_category = "通用件"
    c.scene.cursor.location = (0.033, 0.0, 0.016)
    baseline = bench.fingerprint(source.data)
    name = source.name
    original = set(c.scene.objects.keys())
    yield 0.88
    assert ui.active_panel_category == "通用件"
    shot("选面")
    yield from click(send, 1098, 182)
    assert len(cfg.parts) == 1, "没有加入选面"
    key = cfg.parts[0].key
    shot("候选")
    yield from click(send, 1214, 371)
    assert c.active_object != source and "试装核对" in c.active_object, "没有试装"
    report = json.loads(c.active_object["试装核对"])
    assert report["接口峰移mm"] == 0 and report["移动点数"] == 161
    assert bench.fingerprint(source.data) == baseline
    assert np.array_equal(
        array(source.data.uv_layers.active.uv, "vector", 2),
        array(c.active_object.data.uv_layers.active.uv, "vector", 2),
    )
    shot("试装")
    send("key", "ctrl+z")
    yield 0.85
    source = c.scene.objects[name]
    cfg = c.scene.morpheion_agentkit_stock
    assert (
        set(c.scene.objects.keys()) == original
        and bench.fingerprint(source.data) == baseline
        and cfg.parts[0].key == key
    ), "试装未撤回"
    cfg.side = "右"
    yield 0.24
    yield from click(send, 1098, 371)
    assert c.active_object.get("通用件摘要") == key, "没有生成镜像预览"
    new = c.active_object
    q = panel.decode(panel.current(cfg))["v"] * np.array(cfg.scale) * [-1.0, 1.0, 1.0]
    assert np.max(abs(array(new.data.vertices, "co", 3) * 1000.0 - q)) < 1.0e-4
    shot("镜像")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "part.json"
        op = bpy.ops.view3d.morpheion_agentkit_stock_file
        assert "FINISHED" in op(action="SAVE", filepath=str(path))
        assert json.loads(path.read_text())["摘要"] == key
        assert "FINISHED" in bpy.ops.view3d.morpheion_agentkit_stock(action="REMOVE") and not cfg.parts
        assert "FINISHED" in op(action="ADD", filepath=str(path)) and cfg.parts[0].key == key
        assert "FINISHED" in op(action="ADD", filepath=str(path)) and len(cfg.parts) == 1
        p = Path(tmp) / "配方提取.json"
        p.write_text(canonical(raw["候选"]))
        assert "FINISHED" in op(action="ADD", filepath=str(p)) and len(cfg.parts) == 2
    assert bench.fingerprint(source.data) == baseline
    return dict(
        实际点击=["选面提取", "试装副本", "撤回", "镜像预览"],
        导入导出一致=True,
        选面UV不变=True,
        原件不变=True,
        试装撤回=True,
        接口点数=report["接口点数"],
        独立片=split_test(c, kit, panel, bench, source),
    )
