"""Read-only orthographic measurements of explicitly named evaluated meshes.

U and V are right and down, with (0,0) at the centre of the first pixel.
Depth is relative to center_mm, increasing towards the observer. The integer
channels and depth always refer to the central ray. Only RGB is antialiased.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from file_lock import check_path
from morpheion_core.core import check
from storage import sha


MAX_POINTS = 2_000_000
MAX_TRIANGLES = 4_000_000
BACKGROUND = (239, 243, 245)
TILE = 1536


def _extract(project, request, target):
    """Blender worker. Never import or execute project text blocks."""
    import bpy
    from fast_capture import _color
    from morpheion_core.live import Frame, array

    check(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute,
          "投影检查需要禁用自动脚本的独立 Blender 后台进程")
    check(bpy.ops.wm.open_mainfile(filepath=str(project), load_ui=False, use_scripts=False) == {"FINISHED"}
          and project.samefile(bpy.data.filepath), "投影工程未正确打开")
    names = json.loads(request.read_bytes())
    context = bpy.context
    scene, layer = context.scene, context.view_layer
    layer.update()
    frame = Frame(context)
    vertices, triangles, owners, slots, colors = [], [], [], [], []
    nv = nf = 0
    limits = ["viewport_evaluation", "explicit_meshes_only", "opaque_double_sided",
              "no_instances", "constant_base_or_diffuse_color", "no_textures_or_scene_lighting"]
    if scene.unit_settings.system == "NONE":
        limits.append("assumed_unit_scale")
    if bpy.app.autoexec_fail:
        limits.append("autoexec_blocked")
    for index, name in enumerate(names):
        selected = [o for o in scene.objects if o.name == name]
        check(len(selected) == 1 and selected[0].type == "MESH" and layer.objects.get(name) == selected[0],
              f"当前场景和视图层需要唯一同名网格 {name!r}")
        check(selected[0].visible_get(view_layer=layer), f"指定对象在当前视图层不可见 {name!r}")
        obj = frame.evaluated(name)
        check(obj.is_evaluated and obj.type == "MESH", f"无法取得求值网格 {name!r}")
        mesh = obj.data
        check(0 < len(mesh.vertices) <= MAX_POINTS-nv, f"求值网格为空或超过总点数限制 {name!r}")
        mesh.calc_loop_triangles()
        faces = mesh.loop_triangles
        check(0 < len(faces) <= MAX_TRIANGLES-nf, f"求值面为空或超过总面数限制 {name!r}")
        surface = frame.surface(name)
        vertices.append(surface["v"])
        triangles.append(surface["f"] + nv)
        owners.append(np.full(len(faces), index, np.int32))
        # Keep Blender's local material slot, including the default zero
        # on a mesh without any explicit material. Palette rows are local.
        indices = array(faces, "material_index", 1, "i").ravel()
        slots.append(indices)
        table = obj.material_slots
        unique, inverse = np.unique(indices, return_inverse=True)
        palette = [_color(table[int(i)].material if 0 <= i < len(table) else None) for i in unique]
        colors.append(np.asarray(palette, dtype=np.float32)[inverse])
        nv += len(mesh.vertices)
        nf += len(faces)
    meta = dict(pid=os.getpid(), cold_open=True, scene=scene.name, view_layer=layer.name,
                frame=scene.frame_current_final, blender=bpy.app.version_string, objects=names,
                mm_per_blender_unit=frame.units, unit_system=scene.unit_settings.system,
                vertices=nv, triangles=nf, limitations=limits, pixel_provenance="FITTED")
    with target.open("xb") as stream:
        np.savez(stream, p=np.vstack(vertices), f=np.vstack(triangles), ids=np.concatenate(owners),
                 material=np.concatenate(slots), color=np.vstack(colors), meta=json.dumps(meta, allow_nan=False))


def _cold_open(project, names, work):
    from runtime_paths import resolve

    check_path(project)
    check(project.suffix.lower() == ".blend" and project.is_file(), "需明确指定普通 .blend 文件")
    project = project.resolve(strict=True)
    checksum = sha(project)
    check_path(work)
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="projection-", dir=work.resolve()) as td:
        folder = Path(td)
        request, target = folder / "objects.json", folder / "mesh.npz"
        request.write_text(json.dumps(names), encoding="utf-8")
        env = dict(os.environ, HOME=td, TMPDIR=td, XDG_CACHE_HOME=td, XDG_CONFIG_HOME=td,
                   BLENDER_USER_CONFIG=td, BLENDER_USER_SCRIPTS=td,
                   OPENBLAS_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
        args = [resolve()[0], "--factory-startup", "-b", "--disable-autoexec", "-t", "4",
                "--python-exit-code", "1", "-P", str(Path(__file__).resolve()), "--",
                str(project), str(request), str(target)]
        with (folder / "capture.log").open("w+b") as log, subprocess.Popen(
                args, cwd=td, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT) as proc:
            try:
                proc.wait(timeout=300)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                raise ValueError("Blender 投影求值超时") from exc
            check(sha(project) == checksum, "读取期间 .blend 已变更，请重新检查")
            if proc.returncode or target.is_symlink() or not target.is_file():
                log.seek(max(0, log.seek(0, os.SEEK_END)-1200))
                raise ValueError("Blender 投影求值失败 " + log.read().decode("utf-8", "replace"))
        check(target.stat().st_size <= 24*MAX_POINTS + 32*MAX_TRIANGLES + 1_048_576, "求值数据过大")
        with np.load(target, allow_pickle=False) as packet:
            meta = json.loads(packet["meta"].item())
            p, f = packet["p"], packet["f"]
            ids, material, color = packet["ids"], packet["material"], packet["color"]
    check(meta["pid"] == proc.pid and meta["objects"] == names and meta["cold_open"] is True
          and p.shape == (meta["vertices"], 3) and p.dtype == np.float64 and np.isfinite(p).all()
          and f.shape == (meta["triangles"], 3) and f.dtype == np.int32
          and 0 < len(p) <= MAX_POINTS and 0 < len(f) <= MAX_TRIANGLES
          and 0 <= f.min() <= f.max() < len(p) and ids.shape == material.shape == (len(f),)
          and ids.dtype == material.dtype == np.int32 and 0 <= ids.min() <= ids.max() < len(names)
          and material.min() >= 0 and color.shape == f.shape and np.isfinite(color).all(),
          "Blender 投影数据回读不完整")
    meta["model_sha256"] = checksum
    # Blender diffuse colours are scene-linear. The workbench preview
    # uses one constant display-space colour per triangle.
    color = np.where(color <= .0031308, 12.92*color, 1.055*color**(1/2.4)-.055)
    return p, f, ids, material, color*255, meta


def _shade(buf, face, colors):
    out = np.empty((*face.shape, 3), np.uint8)
    out[:] = BACKGROUND
    hit = face >= 0
    n = buf[:, :, 1:][hit]
    gain = np.clip(.68+.35*(n @ np.array([-.46, .62, .63], np.float32)), .52, 1.03)
    out[hit] = np.clip(colors[face[hit]]*gain[:, None]+.5, 0, 255)
    return out


def _project(mesh, view):
    from quickview import basis, raster

    points, faces, owners, slots, colors, meta = mesh
    w, h = view["size"]
    ss = view["ss"]
    step = view["mm_per_px"]
    axes = basis((view["yaw_deg"] % 360, 0))
    axes[np.abs(axes)<1e-15] = 0.
    xyz = (points-view["center_mm"]) @ axes
    rgb = np.empty((h, w, 3), np.uint8)
    ids = np.full((h, w), -1, np.int32)
    material = np.full_like(ids, -1)
    depth = np.empty((h, w), np.float32)
    # Align every tile by its pixel centre, including even resolutions.
    # The same physical centre applies to its finer subpixel grid.
    side = TILE//ss
    for y in range(0, h, side):
        for x in range(0, w, side):
            tw, th = min(side, w-x), min(side, h-y)
            rect = np.s_[y:y+th, x:x+tw]
            offset = [(x+(tw-w)*.5)*step, ((h-th)*.5-y)*step, 0.]
            q = xyz-offset
            buf, face = raster(q, faces, tw, th, step, True, with_ids=True)
            hit = face >= 0
            depth[rect] = buf[:, :, 0]
            ids[rect][hit] = owners[face[hit]]
            material[rect][hit] = slots[face[hit]]
            if ss == 1:
                rgb[rect] = _shade(buf, face, colors)
            else:
                buf, face = raster(q, faces, tw*ss, th*ss, step/ss, True, with_ids=True)
                samples = _shade(buf, face, colors).reshape(th, ss, tw, ss, 3)
                rgb[rect] = samples.mean(axis=(1, 3), dtype=np.float32).round()
    return dict(rgb=rgb, ids=ids, depth=depth, material=material,
                meta=dict(meta, pixel_center=[(w-1)*.5, (h-1)*.5], ss=ss,
                          measurements="center_ray", depth_origin="center_mm"))


def capture(project: Path, names: list[str], views: list[dict], work: Path) -> list[dict]:
    """Open once at the saved frame and project only the requested viewport meshes.

    Camera yaw is in degrees. At zero it looks along +Y, screen right is +X,
    up is +Z. Depth toward the eye is positive. Background indices are -1
    and background depth is -inf. Ties follow the input object order.
    """
    def finite(x):
        return type(x) in (float, int) and abs(x) < 1e30

    check(type(names) is list and names and all(type(s) is str and s.strip() and "\0" not in s
          for s in names) and len(set(names)) == len(names), "投影需要非空且无重复的网格名称列表")
    check(type(views) is list and views, "至少指定一个正交投影机位")
    pixels = 0
    for view in views:
        check(type(view) is dict, "投影机位须为对象")
        size, center = view.get("size"), view.get("center_mm")
        check(type(size) is list and len(size) == 2 and all(type(x) is int and x > 0 for x in size),
              "投影 size 须为正整数宽高")
        pixels += size[0]*size[1]
        check(pixels <= 32*1024**2, "投影总像素超过 32 Mi")
        check(type(center) is list and len(center) == 3 and all(finite(x) for x in center),
              "投影 center_mm 须为三个有限数")
        check(finite(view.get("yaw_deg")) and finite(view.get("mm_per_px"))
              and 1.e-14 <= view["mm_per_px"] < 1.e15, "投影偏航角或像素尺度无效")
        check(type(view.get("ss")) is int and view["ss"] in (1, 2, 4), "投影 ss 须为 1、2 或 4")
    mesh = _cold_open(Path(project), names, Path(work))
    return [_project(mesh, view) for view in views]


if __name__ == "__main__":
    _extract(*map(Path, sys.argv[sys.argv.index("--")+1:]))
