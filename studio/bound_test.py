"""Synthetic hinged cap: cut a weighted patch, keep its driven insert, verify both after a reload."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check


def build(folder):
    import bpy
    from mathutils import Vector

    bpy.ops.wm.read_factory_settings(use_empty=True)
    c = bpy.context
    arm = bpy.data.armatures.new("Axis")
    rig = bpy.data.objects.new("Rig", arm)
    c.scene.collection.objects.link(rig)
    c.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    parent = arm.edit_bones.new("Root")
    parent.head = (0, 0, -1)
    parent.tail = (0, 0, 0)
    bone = arm.edit_bones.new("Hinge")
    bone.head = (0, 0, 0)
    bone.tail = (0, 0, 1)
    bone.parent = parent
    bone.roll = 0.42
    bpy.ops.object.mode_set(mode="OBJECT")
    part = rig.pose.bones["Hinge"]
    part.rotation_mode = "XYZ"
    for t, value in [(1, 0), (6, 1)]:
        part.rotation_euler[0] = value
        part.keyframe_insert("rotation_euler", frame=t)

    for tag in ("Shell", "Cap"):
        mesh = bpy.data.meshes.new(tag)
        base = 0.12 if tag == "Cap" else 0
        mesh.from_pydata(
            [(x, base, z) for z in (-1.0, 0.0, 1.0) for x in (-0.1, 0.1)], [], [(0, 1, 3, 2), (2, 3, 5, 4)]
        )
        mesh.uv_layers.new()
        obj = bpy.data.objects.new(tag, mesh)
        c.scene.collection.objects.link(obj)
        obj.parent = rig
        obj.vertex_groups.new(name="Hinge").add([2, 3, 4, 5], 1, "REPLACE")
        obj.vertex_groups.new(name="Root").add([0, 1], 1, "REPLACE")
        obj.modifiers.new("Skin", "ARMATURE").object = rig
        obj.shape_key_add(name="Base")
        key = obj.shape_key_add(name="Stop")
        key.data[4].co += Vector((0.01, 0.02, -0.03))
        if tag == "Shell":
            obj.vertex_groups.new(name="Tip").add([2, 3, 4, 5], 1, "REPLACE")
            for t, value in [(1, 0), (6, 1)]:
                key.value = value
                key.keyframe_insert("value", frame=t)
            master = key
        else:
            driver = key.driver_add("value").driver
            v = driver.variables.new()
            v.name = "travel"
            v.type = "SINGLE_PROP"
            v.targets[0].id_type = "KEY"
            v.targets[0].id = master.id_data
            v.targets[0].data_path = master.path_from_id("value")
            driver.expression = "1 - travel"
        obj.active_shape_key_index = 0
    c.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "original.blend"))


def verify():
    from blend_job import invoke
    from stock_bound import bound

    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        invoke(None, "bound_test.py", folder, "fixture")
        original = folder / "original.blend"
        part = folder / "part.blend"
        table = folder / "plan.json"
        plan = {
            "名称": "Tip",
            "骨架": "Rig",
            "网格": {"Shell": {"点组": "Tip"}, "Cap": {}},
            "时刻": [1, 3.5, 6],
        }
        table.write_text(json.dumps(plan))
        result = bound(original, table, part)
        replay = bound(original, table, part, verify=True)
        check(
            replay["各件峰差mm"] == result["各件峰差mm"]
            and result["网格"]["Shell"]["点数"] == 4
            and result["骨数"] == 2,
            "绑定件复查与新建不一致",
        )
        invoke(part, "bound_test.py", folder, "rescale")
        try:
            bound(original, table, folder / "rescaled.blend", verify=True)
        except ValueError as err:
            check("生成坐标空间" in str(err), str(err))
        else:
            raise AssertionError("未拦截裁切后生成坐标重缩放")
        for broken in ({"Shell": {"点组": "Tip", "保留修改器": []}, "Cap": {}}, {"Cap": {}}):
            plan["网格"] = broken
            table.write_text(json.dumps(plan))
            bad = folder / "bad.blend"
            try:
                bound(original, table, bad)
            except ValueError as err:
                check(("偏移" in str(err) or "依赖" in str(err)) and not bad.exists(), str(err))
            else:
                raise AssertionError("未拦截错误绑定")
        return result["各件峰差mm"]


if __name__ == "__main__":
    import bpy

    target, mode = Path(sys.argv[-2]), sys.argv[-1]
    if mode == "fixture":
        build(target)
    else:
        assert mode == "rescale"
        mesh = bpy.data.objects["Shell"].data
        assert not mesh.use_auto_texspace and bpy.data.objects["Cap"].data.use_auto_texspace
        assert mesh.texspace_location.z == 0 and mesh.texspace_size.z == 1
        mesh.use_auto_texspace = True
        mesh.update()
        bpy.ops.wm.save_as_mainfile(filepath=str(target / "rescaled.blend"))
    (target / (mode + ".json")).write_text("{}")
