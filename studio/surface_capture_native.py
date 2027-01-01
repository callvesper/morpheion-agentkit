"""Read-only Blender subprocess for surface_capture.read."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core.core import check
from morpheion_core.live import Frame, array
from surface_capture import MAX_POINTS, MAX_TRIANGLES


def main():
    model, request, target = map(Path, sys.argv[sys.argv.index("--") + 1:])
    check(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute
          and bpy.data.filepath and model.samefile(bpy.data.filepath) and not target.exists(),
          "需要独立的只读 Blender 进程")
    name = json.loads(request.read_bytes())
    context = bpy.context
    scene, layer = context.scene, context.view_layer
    matches = [obj for obj in scene.objects if obj.name == name]
    check(len(matches) == 1 and matches[0].type == "MESH" and layer.objects.get(name) == matches[0],
          f"当前场景与视图层中需要唯一网格 {name!r}。用 inspect --delivery MODEL.blend --list 查询")
    layer.update()
    frame = Frame(context)
    evaluated = frame.evaluated(name)
    check(evaluated.is_evaluated and evaluated.type == "MESH", "无法取得该对象的求值网格，请确认视图层和视口开关")
    data = evaluated.data
    check(0 < len(data.vertices) <= MAX_POINTS, "需要非空求值网格，至多 50 万点")
    data.calc_loop_triangles()
    check(0 < len(data.loop_triangles) <= MAX_TRIANGLES, "需要非空求值面，至多 100 万三角面")
    surface = frame.surface(name)
    units = scene.unit_settings
    warnings = []
    # Direct vertex edits can be hidden by a shape-key basis after a cold open.
    # Compare the saved mesh to the basis, never to the intentionally posed result.
    original = matches[0].data
    keys = original.shape_keys
    basis = None
    if keys and keys.reference_key and len(original.vertices) <= MAX_POINTS:
        reference = keys.reference_key.data
        if len(original.vertices) == len(reference):
            delta = array(original.vertices, "co", 3) - array(reference, "co", 3)
            transform = np.asarray(evaluated.matrix_world)[:3, :3]
            basis = float(np.max(np.linalg.norm(delta @ transform.T, axis=1), initial=0) * frame.units)
            check(np.isfinite(basis), "基础形态键或原始顶点含非有限值")
            if basis > .0001:
                warnings.append(f"原始网格与基础形态键最大差 {basis:.6g} mm。仅修改网格可能未生效，本次检查求值面。")
    if units.system == "NONE":
        warnings.append("未声明物理单位，按场景 scale_length 假定每 Blender 单位为 "
                        f"{frame.units:g} mm，请复核尺度")
    if bpy.app.autoexec_fail:
        warnings.append("已阻止自动执行脚本，依赖脚本的几何可能不完整")
    meta = dict(cold_open=True, object_name=name, shape_key_count=len(keys.key_blocks) if keys else 0,
                mesh_basis_delta_mm=basis, scene=scene.name, view_layer=layer.name,
                blender=bpy.app.version_string, frame=scene.frame_current_final,
                evaluated_vertex_count=len(data.vertices), evaluated_triangle_count=len(data.loop_triangles),
                index_space="evaluated_mesh", unit_system=units.system, mm_per_blender_unit=frame.units,
                assumed_unit_scale=units.system == "NONE", autoexec_blocked=bool(bpy.app.autoexec_fail),
                warnings=warnings)
    with target.open("xb") as fp:
        np.savez(fp, p=surface["v"], f=surface["f"], meta=json.dumps(meta, allow_nan=False))


if __name__ == "__main__":
    main()
