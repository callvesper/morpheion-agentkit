"""Workbench comparison of explicitly sampled positions, before and after installation."""

import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from figure_io import save
from morpheion_core.core import check
from storage import sha

PALETTE = {
    "原面": (0.62, 0.68, 0.78),
    "开边": (0.20, 0.32, 0.82),
    "折叠": (0.95, 0.28, 0.055),
    "拉伸": (0.86, 0.09, 0.24),
    "改线": (0.018, 0.76, 0.54),
}


def paint(mesh, tri, flags, removed):
    """Use face colours on the actual reference triangles. Never recolour the original mesh."""
    category = np.zeros(len(tri), np.int32)
    marks = np.bitwise_or.reduce(flags[tri], axis=1)
    for i, bit in enumerate((4, 2, 1), 1):
        category[marks & bit != 0] = i
    changed = np.isin(tri, removed).any(1)
    check(not category[changed].any(), "改线与保护面重叠")
    category[changed] = 4
    for label, rgb in PALETTE.items():
        mat = bpy.data.materials.new(label)
        mat.diffuse_color = (*rgb, 1.0)
        mesh.materials.append(mat)
    mesh.polygons.foreach_set("material_index", category)
    mesh.update()


def render(folder):
    check(bpy.app.background, "只在独立后台绘制对照")
    work = folder.parent
    views = json.loads((folder / "views.json").read_bytes())
    modes = ["poses", "evaluated"]
    cache = {}
    for name in modes:
        with np.load(work / (name + ".npz"), allow_pickle=False) as src:
            cache[name] = src["positions"][[s for s, _, _ in views]], src["triangles"]
    guarded = (work / "guard.npz").is_file()
    if guarded:
        modes.insert(1, "guard")
        cache["guard"] = cache["poses"]
        with (
            np.load(work / "guard.npz", allow_pickle=False) as g,
            np.load(work / "indices.npz", allow_pickle=False) as plan,
        ):
            flags, removed = g["flags"], plan["removals"][:, 0]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    camera = bpy.data.objects.new("Aligned", bpy.data.cameras.new("Aligned"))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.location = (0, -4000, 0)
    camera.rotation_euler = Matrix.Rotation(np.pi / 2, 3, "X").to_euler()
    camera.data.type = "ORTHO"
    camera.data.clip_end = 10000
    width, height = 520 * len(views), 540 * len(modes)
    camera.data.ortho_scale = max(width, height)
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.display.render_aa = "8"
    scene.world = bpy.data.worlds.new("Neutral")
    scene.world.color = (0.026, 0.031, 0.047)
    scene.view_settings.view_transform = "Standard"
    sh = scene.display.shading
    sh.light = "STUDIO"
    sh.studio_light = "paint.sl"
    sh.background_type = "WORLD"
    sh.color_type = "MATERIAL" if guarded else "SINGLE"
    sh.single_color = (0.68, 0.73, 0.81)
    sh.show_cavity = sh.show_shadows = False
    sh.show_specular_highlight = True
    for col, (_, yaw, pitch) in enumerate(views):
        rotation = np.array(
            Matrix.Rotation(np.deg2rad(yaw), 3, "Z") @ Matrix.Rotation(np.deg2rad(pitch), 3, "X")
        )
        for row, mode in enumerate(modes):
            p, tri = cache[mode]
            v = p[col] @ rotation
            if row == 0:
                center = (v.max(0) + v.min(0)) * 0.5
                scale = 1 / max(np.ptp(v[:, 0]) / 490, np.ptp(v[:, 2]) / 510, np.ptp(v[:, 1]) / 5000)
            shifted = (v - center) * scale + [(col + 0.5) * 520 - width / 2, 0, height / 2 - 270 - row * 540]
            mesh = bpy.data.meshes.new(mode)
            mesh.from_pydata(shifted.tolist(), [], tri.tolist(), shade_flat=False)
            mesh.update()
            if mode == "guard":
                paint(mesh, tri, flags, removed)
            elif guarded:
                material = bpy.data.materials.new(mode)
                material.diffuse_color = (*PALETTE["原面"], 1.0)
                mesh.materials.append(material)
            scene.collection.objects.link(bpy.data.objects.new(mode, mesh))
    path = work / "views.png"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    status = dict(
        pixel_provenance={path.name: "FITTED"},
        sha256=sha(path),
        views=views,
        source="BLENDER_WORKBENCH. Evaluated XYZ and triangles. Original above, installed below. "
        "Matching camera, light and scale within each column. Smooth diagnostic, no material check.",
    )
    if guarded:
        status["source"] += " Middle row shows the protected and edited areas on source faces."
        status["palette"] = PALETTE
    save(work / "STATIC_ACCEPTANCE_STATUS.json", status)
    save(folder / "views_done.json", dict(视图=views, 图板=path.name))


if __name__ == "__main__":
    render(Path(sys.argv[-2]))
