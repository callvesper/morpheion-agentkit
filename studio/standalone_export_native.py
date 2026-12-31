"""Two independent Blender runs compare native datablocks and evaluated world geometry."""
import hashlib
import os
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bound_scene import dependencies
from morpheion_core.core import check
from morpheion_core.live import array
from storage import atomic, digest, sha


def _value(x):
    if x is None or isinstance(x, (str, int, float, bool)):
        return x
    if isinstance(x, bpy.types.ID):
        return (x.bl_rna.identifier, x.name_full)
    if hasattr(x, "items"):
        return sorted((k, _value(v)) for k, v in x.items())
    return [_value(v) for v in x]


def properties(block):
    return sorted((k, _value(v)) for k, v in block.items())


def name(block):
    return block.name if block is not None else None


def geometry(mesh):
    """Index order matters, including unreferenced vertices and loose edges."""
    h = hashlib.sha256()
    for table, key, size, fmt in (
        (mesh.vertices, "co", 3, "f"),
        (mesh.edges, "vertices", 2, "i"),
        (mesh.loops, "vertex_index", 1, "i"),
        (mesh.loops, "edge_index", 1, "i"),
        (mesh.polygons, "loop_start", 1, "i"),
        (mesh.polygons, "material_index", 1, "i"),
    ):
        data = array(table, key, size, fmt)
        h.update(len(data).to_bytes(8, "little"))
        h.update(data)
    return h.hexdigest()


def attribute_signature(attr):
    """Hash typed custom data as well as the attribute layout."""
    if not len(attr.data):
        return attr.name, attr.domain, attr.data_type, ""
    prop = attr.data[0].bl_rna.properties[1]
    if prop.type in {"INT", "FLOAT", "BOOLEAN"}:
        dtype = {"INT": "i", "FLOAT": "f", "BOOLEAN": "?"}[prop.type]
        raw = array(attr.data, prop.identifier, prop.array_length or 1, dtype)
        signature = hashlib.sha256(raw).hexdigest()
    else:
        signature = digest([_value(getattr(v, prop.identifier)) for v in attr.data])
    return attr.name, attr.domain, attr.data_type, signature


def mesh_signature(m):
    uv = [(layer.name, layer.active_render, hashlib.sha256(array(layer.uv, "vector", 2)).hexdigest())
          for layer in m.uv_layers]
    attributes = sorted(attribute_signature(a) for a in m.attributes)
    shapes = []
    if m.shape_keys:
        for block in m.shape_keys.key_blocks:
            shapes.append((block.name, block.value, block.relative_key.name, block.vertex_group,
                           hashlib.sha256(array(block.data, "co", 3)).hexdigest()))
    weights = hashlib.sha256()
    for i, v in enumerate(m.vertices):
        for g in v.groups:
            weights.update(f"{i}:{g.group}:{g.weight};".encode())
    return (m.name, geometry(m), uv, m.uv_layers.active_index, attributes, properties(m),
            [name(mat) for mat in m.materials], shapes, weights.hexdigest())


def material_signature(mat):
    tree = mat.node_tree
    nodes, links = [], []
    if tree:
        for node in tree.nodes:
            defaults = [(s.identifier, _value(s.default_value)) for s in node.inputs
                        if hasattr(s, "default_value")]
            nodes.append((node.name, node.bl_idname, name(getattr(node, "image", None)),
                          name(getattr(node, "node_tree", None)), defaults))
        links = [(e.from_node.name, e.from_socket.identifier, e.to_node.name, e.to_socket.identifier)
                 for e in tree.links]
    return (mat.name, properties(mat), list(mat.diffuse_color), mat.use_nodes, sorted(nodes), sorted(links))


def snapshot():
    dependencies()
    c = bpy.context
    c.view_layer.update()
    dg = c.evaluated_depsgraph_get()
    objects, evaluated = [], []
    scale = c.scene.unit_settings.scale_length * 1000.0
    for ob in bpy.data.objects:
        objects.append((ob.name, ob.type, name(ob.data), name(ob.parent), properties(ob),
                        _value(ob.matrix_world), [g.name for g in ob.vertex_groups],
                        [(m.name, m.type, name(getattr(m, "object", None))) for m in ob.modifiers],
                        [(s.link, name(s.material)) for s in ob.material_slots]))
        if ob.type != "MESH" or ob.name not in c.view_layer.objects:
            continue
        ev = ob.evaluated_get(dg)
        mesh = ev.to_mesh()
        try:
            co = array(mesh.vertices, "co", 3)
            if len(co):
                matrix = np.asarray(ev.matrix_world)
                mm = (co @ matrix[:3, :3].T + matrix[:3, 3]) * scale
                check(np.isfinite(mm).all(), "求值出现非有限坐标")
                evaluated.append((ob.name, geometry(mesh), hashlib.sha256(mm).hexdigest(),
                                  mm.min(0), mm.max(0)))
        finally:
            ev.to_mesh_clear()
    check(evaluated, "当前视图层没有可求值的网格，拒绝导出空工程")
    ordered = sorted(evaluated)
    low = np.min([v[3] for v in ordered], axis=0)
    high = np.max([v[4] for v in ordered], axis=0)
    scenes = []
    for scene in bpy.data.scenes:
        units = scene.unit_settings
        scenes.append((scene.name, units.system, units.scale_length, units.length_unit,
                       scene.frame_current_final, name(scene.camera), sorted(o.name for o in scene.objects)))
        if "morpheion_allowed_intersections" in scene:
            scenes[-1] += (_value(scene["morpheion_allowed_intersections"]),)
    rigs = [(rig.name, [(b.name, name(b.parent), _value(b.matrix_local), list(b.tail_local))
                        for b in rig.bones]) for rig in bpy.data.armatures]
    return dict(
        scene_name=c.scene.name, scene_count=len(scenes), unit_system=c.scene.unit_settings.system,
        scale_length=c.scene.unit_settings.scale_length, length_unit=c.scene.unit_settings.length_unit,
        bounds_mm=[low.tolist(), high.tolist()], dimensions_mm=(high - low).tolist(),
        object_count=len(objects), mesh_count=len(bpy.data.meshes), evaluated_meshes=len(ordered),
        material_count=len(bpy.data.materials), armature_count=len(rigs),
        uv_layers=sum(len(m.uv_layers) for m in bpy.data.meshes),
        shape_keys=sum(len(m.shape_keys.key_blocks) for m in bpy.data.meshes if m.shape_keys),
        modifiers=sum(len(o.modifiers) for o in bpy.data.objects),
        embedded_recipes=sum("放样配方" in o for o in bpy.data.objects),
        scene_sha256=digest(sorted(scenes)), objects_sha256=digest(sorted(objects)),
        meshes_sha256=digest(sorted(mesh_signature(m) for m in bpy.data.meshes)),
        evaluated_sha256=digest([row[:3] for row in ordered]),
        material_sha256=digest(sorted(material_signature(m) for m in bpy.data.materials)),
        rig_sha256=digest(sorted(rigs)),
    )


def build_static(kind, src):
    from morpheion_core import json_io
    from starters import identify

    raw = json_io.loads(src.read_bytes())
    check(identify(raw) == kind, "配方类型已变化")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c = bpy.context
    c.scene.unit_settings.system = "METRIC"
    if kind == "locks":
        from morpheion_core import lock_mesh, locks
        lock_mesh.build(c, locks.describe(raw))
    elif kind == "ornaments":
        from morpheion_core import orn_mesh
        check("零件" in raw, "复合饰组请先运行 ornaments，再导出其 model_recipe 指向的零件配方")
        orn_mesh.build(c, raw)
    else:
        from morpheion_core import paint_case, paint_bind
        brushes = paint_case.programs(raw)
        paint_case.build(c, brushes)
        paint_bind.apply(c, paint_case.plan(brushes))
    c.scene["recipe_type"] = kind
    c.scene["recipe_sha256"] = sha(src)


def run(phase, src, receipt):
    from starters import STARTERS
    check(phase in ("save", "reopen", *STARTERS) and bpy.app.background, "导出模式错误")
    original = sha(src)
    if phase in STARTERS:
        build_static(phase, src)
    else:
        check(bpy.ops.wm.open_mainfile(filepath=str(src), load_ui=True, use_scripts=False) == {"FINISHED"}
              and src.samefile(bpy.data.filepath), "输入工程打开失败")
    check(not bpy.app.autoexec_fail, "工程依赖被禁用的自动执行脚本，拒绝导出")
    state = snapshot()
    if phase != "reopen":
        dest = receipt.with_name("project.blend")
        check(not dest.exists() and bpy.ops.wm.save_as_mainfile(
            filepath=str(dest), copy=True, compress=True, relative_remap=False) == {"FINISHED"},
            "工程另存失败")
    from environment_probe import device_probe
    atomic(receipt, dict(phase_name=phase, native_pid=os.getpid(), input_sha256=original, snapshot=state,
                         runtime_devices=device_probe() if phase != "reopen" else None))


if __name__ == "__main__":
    phase, src, receipt = sys.argv[sys.argv.index("--") + 1:]
    run(phase, Path(src), Path(receipt))
