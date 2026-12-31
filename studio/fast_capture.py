"""Read evaluated geometry and flat colour hints for a CPU-only preview."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from morpheion_core.core import check
from storage import ROOT, sha


def _color(material):
    """Only inspect constants. A linked socket does not represent its rendered colour."""
    if material is None:
        return (.55, .55, .55)
    rgb = material.diffuse_color[:3]
    if material.use_nodes and material.node_tree:
        out = material.node_tree.get_output_node("ALL")
        if out and out.inputs["Surface"].is_linked:
            node = out.inputs["Surface"].links[0].from_node
            if node.type == "BSDF_PRINCIPLED":
                socket = node.inputs["Base Color"]
                if not socket.is_linked:
                    rgb = socket.default_value[:3]
    check(np.isfinite(rgb).all(), "Invalid preview material colour")
    return tuple(float(x) for x in np.clip(rgb, 0, 1))


def _visible(layer):
    if not layer.exclude and not layer.collection.hide_render:
        yield from layer.collection.objects
        for child in layer.children:
            yield from _visible(child)


def _parts(obj, mesh, units):
    from morpheion_core.live import array

    mesh.calc_loop_triangles()
    if not mesh.loop_triangles:
        return
    matrix = np.asarray(obj.matrix_world)
    v = (array(mesh.vertices, "co", 3) @ matrix[:3, :3].T + matrix[:3, 3]) * units
    check(np.isfinite(v).all(), "Nonfinite evaluated preview coordinates")
    f = array(mesh.loop_triangles, "vertices", 3, "i")
    if np.linalg.det(matrix[:3, :3]) < 0:
        f = f[:, ::-1]
    slots = obj.material_slots
    indices = array(mesh.loop_triangles, "material_index", 1, "i").ravel()
    # Material subsets must have their own tight bounds. Loose vertices and
    # vertices from other material groups must not change the camera fit.
    materials = np.unique(indices)
    for index in materials:
        mat = slots[int(index)].material if 0 <= index < len(slots) else None
        part = f if len(materials) == 1 else f[indices == index]
        used = np.zeros(len(v), dtype=bool)
        used[part] = True
        if used.all():
            yield v, part, _color(mat)
        else:
            remap = np.cumsum(used, dtype=np.int32) - 1
            yield v[used], remap[part], _color(mat)


def collect(scene, objects=None):
    """Capture one active layer. An explicit loft assembly may include bevelled curves."""
    import bpy

    c = bpy.context
    layer = c.view_layer if c.scene == scene else scene.view_layers[0]
    units = 1000 * scene.unit_settings.scale_length
    check(np.isfinite(units) and units > 0, "Invalid preview scene scale")
    selected = set(objects) if objects is not None else None
    meshes = []
    count = 0
    with c.temp_override(scene=scene, view_layer=layer):
        layer.update()
        dg = c.evaluated_depsgraph_get()
        check(dg.scene_eval.original == scene, "Wrong preview dependency graph")
        visible = set(_visible(layer.layer_collection))
        for obj in layer.objects:
            if obj not in visible or (selected is not None and obj not in selected):
                continue
            if obj.type != "MESH" and not (selected is not None and obj.type == "CURVE"):
                continue
            ev = obj.evaluated_get(dg)
            if ev.hide_render or not ev.visible_camera or ev.is_holdout:
                continue
            start = len(meshes)
            if ev.type == "MESH":
                meshes.extend(_parts(ev, ev.data, units))
            else:
                try:
                    mesh = ev.to_mesh()
                    if mesh is not None:
                        meshes.extend(_parts(ev, mesh, units))
                finally:
                    ev.to_mesh_clear()
            count += int(len(meshes) > start)
    check(meshes, "No render-visible mesh triangles in the selected scene and view layer")
    meta = dict(object_count=count, triangle_count=sum(len(f) for _, f, _ in meshes),
                frame=scene.frame_current_final, unit_system=scene.unit_settings.system,
                mm_per_blender_unit=units, blender=bpy.app.version_string,
                limitations=["viewport_evaluation", "no_instances", "flat_colors", "opaque"])
    if scene.unit_settings.system == "NONE":
        meta["limitations"].append("assumed_unit_scale")
    return meshes, meta


def capture(path):
    """Open an explicitly supplied .blend once in a separate process, never save it."""
    model = Path(path)
    check(model.suffix.lower() == ".blend" and not model.is_symlink() and model.is_file(),
          "Expected an explicit regular .blend file")
    model = model.resolve(strict=True)
    checksum = sha(model)
    with tempfile.TemporaryDirectory(prefix="fast-capture-") as td:
        target = Path(td) / "preview.npz"
        env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td, XDG_CACHE_HOME=td, TMPDIR=td,
                   BLENDER_USER_CONFIG=td, BLENDER_USER_SCRIPTS=td, PYTHONDONTWRITEBYTECODE="1",
                   OPENBLAS_NUM_THREADS="1")
        argv = [os.environ["BLENDER"], "--factory-startup", "-b", "--disable-autoexec",
                "-t", "4", "--python-exit-code", "1", str(model), "-P",
                str(ROOT / "fast_capture_native.py"), "--", str(model), str(target)]
        proc = subprocess.run(argv, cwd=td, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=300)
        check(proc.returncode == 0 and target.is_file() and not target.is_symlink(),
              "Blender geometry preview failed: " + proc.stdout.decode("utf8", errors="replace")[-800:])
        check(sha(model) == checksum, "Preview input changed during capture")
        with np.load(target, allow_pickle=False) as data:
            meta = json.loads(data["meta"].item())
            meshes = [(data[f"v{i}"], data[f"f{i}"], tuple(rgb)) for i, rgb in enumerate(meta.pop("colors"))]
    check(meshes and meta["triangle_count"] == sum(len(f) for _, f, _ in meshes),
          "Incomplete geometry capture")
    meta.update(model_sha256=checksum, cold_open=True)
    return meshes, meta
