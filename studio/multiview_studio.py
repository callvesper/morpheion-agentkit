"""Render orthographic solid material and neutral views from an explicit recipe."""

import hashlib
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.actuator import apply, install, reset
from morpheion_agentkit.core import check
from morpheion_agentkit.live import Frame
from morpheion_agentkit.pose import plan, stamp
from morpheion_agentkit.silhouette import camera
from morpheion_agentkit.workbench import create
from storage import sha, atomic


def read_mesh(context, group):
    frame = Frame(context)
    info = {}
    for name, obj in group.parts.items():
        data = frame.surface(obj.name)
        s = hashlib.sha256(np.ascontiguousarray(data["v"]))
        s.update(np.ascontiguousarray(data["f"]))
        info[name] = s.hexdigest()
    return info


def generate(folder):
    from contextlib import ExitStack

    with ExitStack() as stack:
        render(folder, stack)


def render(folder, stack):
    c = bpy.context
    check(bpy.app.background and not bpy.data.filepath, "只用空后台")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    request = json.loads((folder / "input.json").read_text())
    doc, program = request["配方"], request.get("控制")
    settings = plan(doc, program) if program is not None else ({}, {}, [("静止", {}, {})])
    centers, edits, cases = settings
    poses = {label: (values, rotation) for label, values, rotation in cases}
    group = create(c, doc)
    if program is not None:
        install(group, program, centers, edits)
    rig = None
    references = {}
    rig_meta = {k + "摘要": stamp(request[k]) for k in ("绑定", "随面映射") if k in request}
    if "绑定" in request:
        from morpheion_agentkit.skinfield import Binding
        from morpheion_agentkit.stencil import Transfer
        from morpheion_agentkit import armature, follow_mesh

        binding = Binding(doc, program, request["绑定"])
        references = {title: (case, rot) for title, case, rot, _ in binding.poses}
        rig = stack.enter_context(armature.mount(c, group, binding))
        path = Transfer.from_data(request["随面映射"]) if "随面映射" in request else None
        stack.enter_context(follow_mesh.attach(c, group.parts[binding.name], path))
    scene = c.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    scene.display.render_aa = "16"
    style = scene.display.shading
    style.light = "STUDIO"
    style.studio_light = "paint.sl"
    style.single_color = (0.60, 0.61, 0.64)
    style.show_shadows = False
    style.show_cavity = False
    style.show_object_outline = False
    style.show_specular_highlight = True
    style.background_type = "WORLD"
    scene.world = bpy.data.worlds.new("背景")
    scene.world.color = (0.095, 0.105, 0.13)
    cam = bpy.data.cameras.new("正交")
    cam.type = "ORTHO"
    obj = bpy.data.objects.new("机位", cam)
    scene.collection.objects.link(obj)
    scene.camera = obj
    c.view_layer.update()
    neutral = read_mesh(c, group)
    entries = []
    doc_key = stamp(doc)
    ctrl_key = stamp(program)
    for i, spec in enumerate(request["机位"]):
        title = spec["姿势"]
        ref, rot = references.get(title, (title, {}))
        weights, turns = poses[ref]
        if program is not None:
            apply(c, group.parts, program["主件"], edits, centers, weights, turns)
        if rig is not None:
            armature.set_pose(c, rig, binding, rot, group.unit)
        key = read_mesh(c, group)
        for name, part in group.parts.items():
            part.hide_render = name not in spec["显示"]
        style.color_type = "MATERIAL" if spec["用色"] == "分件" else "SINGLE"
        w, h = spec["尺寸"]
        scene.render.resolution_x, scene.render.resolution_y = w, h
        span = spec["画宽mm"]
        cam.ortho_scale = span * max(w, h) / (w * group.unit)
        cam.clip_start = (20000.0 - spec["剖面mm"] if "剖面mm" in spec else 0.01) / group.unit
        cam.clip_end = 4.0e5 / group.unit
        x, minus_y, _, _ = camera(spec)
        y = -minus_y
        normal = np.cross(x, y)
        center = np.asarray(spec["中心mm"])
        transform = np.eye(4)
        transform[:3, :3] = np.column_stack([x, y, normal])
        transform[:3, 3] = (center + normal * 20000.0) / group.unit
        obj.matrix_world = Matrix(transform.tolist())
        c.view_layer.update()
        file = folder / ("%02d.png" % i)
        scene.render.filepath = str(file)
        check("FINISHED" in bpy.ops.render.render(write_still=True), "多视出图失败")
        check(key == read_mesh(c, group), "求值在出图中发生变化")
        row = dict(
            pixel_provenance="FITTED",
            来源="Blender Workbench 实体正交",
            版本=bpy.app.version_string,
            引擎=scene.render.engine,
            照明=style.studio_light,
            采样=scene.display.render_aa,
            机位=spec,
            机位矩阵=[list(a) for a in obj.matrix_world],
            每毫米像素=w / span,
            配方摘要=doc_key,
            控制摘要=ctrl_key,
            求值摘要=key,
            形态=weights,
            旋转度=turns,
            sha256=sha(file),
        )
        if "剖面mm" in spec:
            row["剖面回读mm"] = 20000.0 - cam.clip_start * group.unit
        if rig is not None:
            row.update(rig_meta, 动作=ref, 骨旋转度=rot)
        atomic(file.with_suffix(".json"), row)
        entries.append(row)
    if program is not None:
        reset(c, group.parts, program["主件"], edits, centers)
    if rig is not None:
        armature.set_pose(c, rig, binding, {}, group.unit)
    check(read_mesh(c, group) == neutral, "未还原静态")
    stack.close()
    group.clear()
    c.view_layer.update()
    atomic(folder / "result.json", dict(回位=True, 已开档=0, 视图=entries))


if __name__ == "__main__":
    generate(Path(sys.argv[sys.argv.index("--") + 1]))
