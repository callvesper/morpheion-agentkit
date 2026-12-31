"""Executed only by the isolated Blender test."""

import sys, json
from pathlib import Path
import bpy
import numpy as np

archive, folder = sys.argv[-2:]
d = Path(folder)
sys.path.insert(0, archive)
import morpheion_agentkit

assert archive in morpheion_agentkit.__file__
morpheion_agentkit.register()
if hasattr(morpheion_agentkit, "json_io"):
    from morpheion_agentkit import json_io as json
try:
    scene = bpy.context.scene
    with np.load(d / "mesh.npz") as z:
        mesh = bpy.data.meshes.new("test")
        mesh.from_pydata((z["v"] / 1000).tolist(), [], z["f"].tolist())
    obj = bpy.data.objects.new("test", mesh)
    scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    scene.morpheion_agentkit_scan.anchors = (80, 50, 20)
    scene.morpheion_agentkit_scan.reference = str(d / "ref.json")
    scene.morpheion_agentkit_scan.slot = 1
    bpy.context.view_layer.update()
    assert bpy.ops.morpheion_agentkit.scan_body() == {"FINISHED"}
    name = json.loads(scene.morpheion_agentkit_scan.snapshot)["文本"]
    r = json.loads(bpy.data.texts[name].as_string())
    assert r["对标"]["最大侧差"] < 1e-5 and len(r["逐站"]) == 121
    assert max(map(abs, r["对标"]["比例差"].values())) < 0.001
    values = r["比例"]
    distribution = {
        k: dict(下四分位=v - 0.1, 中位=v, 上四分位=v + 0.1, 组数=3) for k, v in values.items()
    }
    ref = d / "groups.json"
    ref.write_text(json.dumps(dict(比例=values, 分布=distribution, 配方摘要="x")))
    scene.morpheion_agentkit_scan.reference = str(ref)
    assert bpy.ops.morpheion_agentkit.scan_body() == {"FINISHED"}
    note = json.loads(scene.morpheion_agentkit_scan.snapshot)
    assert note["参照分布"] == distribution
    data = json.loads(bpy.data.texts[note["文本"]].as_string())
    assert data["参照来源"] == "x" and data["参照分布"] == distribution
    from morpheion_agentkit.scan_panel import reference

    for key, value in [("组数", False), ("中位", 0), ("上四分位", -1)]:
        corrupt = json.loads(ref.read_text())
        corrupt["分布"][next(iter(values))][key] = value
        try:
            reference(corrupt)
        except ValueError:
            continue
        raise AssertionError("不应接受不一致的分组参考")
finally:
    morpheion_agentkit.unregister()
assert not hasattr(bpy.types.Scene, "morpheion_agentkit_scan")
print("SCAN_ZIP_OK")
