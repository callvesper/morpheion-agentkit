"""Cold add-on regression on an explicit empty-scene grid. No user scenes."""

import bpy
import sys
from pathlib import Path
import numpy as np

archive, d = map(Path, sys.argv[-2:])
sys.path.insert(0, str(archive))
import morpheion_agentkit
sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_agentkit import local_panel

assert str(archive) in morpheion_agentkit.__file__
bpy.ops.wm.read_factory_settings(use_empty=True)
morpheion_agentkit.register()
try:
    c = bpy.context
    with np.load(d / "topology.npz") as z:
        target, locked, f = z["target"], z["locked"], z["f"]
    with np.load(d / "pair2.npz") as z:
        a, b = z["a"], z["b"]
    m = bpy.data.meshes.new("单层")
    m.from_pydata((a / 1000).tolist(), [], f.tolist())
    o = bpy.data.objects.new("网格", m)
    ctl = bpy.data.objects.new("控制", None)
    for obj in [o, ctl]:
        c.scene.collection.objects.link(obj)
    c.view_layer.objects.active = o
    ctl["增量"] = 0.0
    o.select_set(True)
    for p in m.vertices:
        p.select = False
    for idx in target:
        m.vertices[int(idx)].select = True
    o.vertex_groups.new(name="保护区").add(locked.tolist(), 1.0, "REPLACE")
    weights = m.attributes.new("浮点掩码", "FLOAT", "POINT")
    msk = np.zeros(len(a), "f")
    msk[target] = 1.0
    weights.data.foreach_set("value", msk)
    o.shape_key_add(name="原始")
    key = o.shape_key_add(name="修形")
    key.data.foreach_set("co", (b / 1000).astype("f").ravel())
    driver = key.driver_add("value").driver
    driver.type = "SCRIPTED"
    ctl["使能"] = 1.0
    gate = driver.variables.new()
    gate.type = "SINGLE_PROP"
    gate.name = "gate"
    gate.targets[0].id = ctl
    gate.targets[0].data_path = '["使能"]'
    driver.expression = "gate * gain"
    var = driver.variables.new()
    var.type = "SINGLE_PROP"
    var.name = "gain"
    var.targets[0].id = ctl
    var.targets[0].data_path = '["增量"]'
    c.scene.frame_set(1, subframe=0.5)
    p = c.scene.morpheion_agentkit_protect
    p.locked = "保护区"
    cmd = bpy.ops.morpheion_agentkit.local_protect

    def reject(step):
        try:
            r = cmd(step=step)
        except RuntimeError:
            return
        assert r == {"CANCELLED"}

    def setval(x):
        ctl["增量"] = float(x)
        ctl.update_tag()
        c.view_layer.update()

    assert cmd(step="记录") == {"FINISHED"}
    h = local_panel._snapshot
    assert np.array_equal(h["g"].target, target) and np.array_equal(h["g"].locked, locked)
    reject("记录")
    assert cmd(step="核对") == {"FINISHED"} and h["state"] == "无响应"
    c.scene.frame_set(2)
    reject("核对")
    c.scene.frame_set(1, subframe=0.5)
    setval(1)
    assert cmd(step="核对") == {"FINISHED"} and h["state"] == "保护通过"
    assert abs(h["report"]["区域"]["目标"]["位移峰"]["值"] - 1.3) < 1e-5
    p.output = str(d / "插件导出")
    setval(0)
    reject("导出")
    setval(1)
    assert cmd(step="导出") == {"FINISHED"}
    reject("导出")
    o.location.z = 0.001
    assert cmd(step="核对") == {"FINISHED"} and h["state"] == "拦截"
    o.location.z = 0
    assert cmd(step="清除") == {"FINISHED"} and not h
    p.region = "浮点掩码"
    assert cmd(step="记录") == {"FINISHED"} and np.array_equal(h["g"].target, target)
    mod = o.modifiers.new("横移", "DISPLACE")
    mod.direction = "X"
    mod.strength = 0.002
    mod.show_viewport = False
    dest = d / "sample.blend"
    assert bpy.ops.wm.save_as_mainfile(filepath=str(dest)) == {"FINISHED"}
    assert bpy.ops.wm.open_mainfile(filepath=str(dest), load_ui=False, use_scripts=False) == {
        "FINISHED"
    }
    assert not h
    (d / "sample.json").write_text(
        json.dumps(
            dict(
                名称="独立试片",
                装配=dest.name,
                网格="网格",
                帧=[1, 1.5],
                目标=dict(点属性="浮点掩码"),
                保护=dict(点组="保护区"),
                控制=[dict(对象="控制", 属性="增量", 前=0.0, 后=1.0)],
            ),
            ensure_ascii=False,
        )
    )
finally:
    morpheion_agentkit.unregister()
assert not hasattr(bpy.types.Scene, "morpheion_agentkit_protect")
print("PROTECT_ZIP_OK")
