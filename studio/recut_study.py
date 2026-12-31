"""Round-trip whole-face relief on a supplied closed carrier in a clean Blender process."""

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.core import check
from morpheion_agentkit.locks import count
from morpheion_agentkit.routes import number, vec
from storage import atomic, canonical, digest, sha


def parameters(data):
    check(
        type(data) is dict
        and {"承载点mm", "三角", "间隙mm", "扩散半径mm", "限移mm"}
        <= data.keys()
        <= {"承载点mm", "三角", "间隙mm", "扩散半径mm", "限移mm", "迭代", "细分级数"},
        "整面避让参数不符",
    )
    p = data["承载点mm"]
    tri = data["三角"]
    check(
        type(p) is list and 4 <= len(p) <= 300000 and type(tri) is list and 4 <= len(tri) <= 650000,
        "需要闭合承载面，最多 30 万点和 65 万面",
    )
    check(
        all(
            type(f) is list and len(f) == 3 and all(type(i) is int and 0 <= i < len(p) for i in f)
            for f in tri
        ),
        "面号或点号无效",
    )
    vertices = np.asarray([vec(q, 3, 2e5, "承载点") for q in p])
    gap = number(data["间隙mm"], 0.001, 500.0, "间隙mm")
    args = dict(
        radius=number(data["扩散半径mm"], 0.01, 20000.0, "扩散半径mm"),
        budget=number(data["限移mm"], 0.0, 500.0, "限移mm"),
        rounds=count(data.get("迭代", 20), 0, 100, "迭代"),
        levels=count(data.get("细分级数", 6), 0, 9, "细分级数"),
    )
    return vertices, tri, gap, args


def export(spec, data):
    from scene_study import export_study

    parameters(data)

    def verify(record):
        check(
            record["旧片摘要"] == digest(spec)
            and record["输入摘要"] == digest(data)
            and record["撤回一致"]
            and record["再做一致"]
            and record["保护点峰差mm"] == 0.0
            and record["整面读回"]["通过"]
            and record["整面读回"]["绝对间距下界mm"] >= data["间隙mm"]
            and record["相交对"] == 0
            and record["修正摘要"] == digest(record["修正配方"]),
            "整面工程读回不同",
        )

    return export_study("整面", dict(原片=spec, 避让=data), __file__, verify)


def load_mesh(c, vertices, faces):
    import bpy

    unit = 1000.0 * c.scene.unit_settings.scale_length
    m = bpy.data.meshes.new("闭合承载面")
    m.from_pydata((vertices / unit).tolist(), [], faces)
    m.update()
    ob = bpy.data.objects.new(m.name, m)
    c.scene.collection.objects.link(ob)
    mat = bpy.data.materials.new("承载")
    mat.diffuse_color = (0.21, 0.39, 0.46, 1.0)
    m.materials.append(mat)
    for f in m.polygons:
        f.use_smooth = True
    ob.select_set(True)
    c.view_layer.update()
    return ob


def make(c, kit, spec, data, path):
    import bpy
    from mathutils import Euler

    link = kit.cloth_panel.link
    v, f, gap, options = parameters(data)
    obj, guide = kit.cloth_panel.load(c, spec)
    other = load_mesh(c, v, f)
    obj[link.MARGIN] = gap
    initial = obj[link.CHECK]
    logs = {}
    before = link.inspect_shell(c, gap, options["levels"])
    if not before["通过"]:
        link.edit(c, whole=options, log=logs)
    c.scene["比对"] = canonical(
        dict(承载=other.name, 初始=initial, 改前=before, 改后=obj[link.CHECK], 诊断=logs)
    )
    unit = 1000.0 * c.scene.unit_settings.scale_length
    points = np.vstack([v, Cloth(spec).skin]) / unit
    for area in c.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.overlay.show_overlays = False
            space.shading.color_type = "MATERIAL"
            space.shading.light = "STUDIO"
            space.shading.studio_light = "paint.sl"
            space.clip_start = 1.0e-6
            view = space.region_3d
            view.view_rotation = Euler((1.14, 0.0, -0.23)).to_quaternion()
            view.view_distance = max(0.01, float(np.ptp(points, axis=0).max()) * 1.47)
            view.view_location = 0.5 * (points.min(0) + points.max(0))
    c.view_layer.update()
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "面间工程创建失败",
    )


def audit(c, kit, spec, data, path):
    import bpy

    from morpheion_agentkit.cloth_clearance import clearance
    from morpheion_agentkit.cloth_fit import Support
    from morpheion_agentkit.live import array
    from morpheion_agentkit.lock_guard import evaluated

    link = kit.cloth_panel.link
    v, f, gap, options = parameters(data)
    check(
        path.samefile(bpy.data.filepath)
        and len(c.scene.objects) == 3
        and not bpy.data.libraries
        and not bpy.data.texts
        and not bpy.data.sounds,
        "面间试片应完全独立",
    )
    initial = json.loads(c.scene["比对"])
    obj, guide = link.pair(c)
    support = c.scene.objects[initial["承载"]]
    check(
        set(c.selected_objects) == {support, obj}
        and guide.hide_get()
        and obj[link.MARGIN] == gap
        and link.status(obj) == obj[link.CHECK] == initial["改后"],
        "选择、配方或衣件数据不同",
    )
    unit = 1000.0 * c.scene.unit_settings.scale_length
    dg = c.evaluated_depsgraph_get()
    q, faces = evaluated(support, dg, unit)
    check(
        np.array_equal(faces, f)
        and np.array_equal(array(support.data.vertices, "co", 3), (v / unit).astype("f")),
        "承载网格变化",
    )
    actual = Support(q, faces, closed=True)
    p, tri = evaluated(obj, dg, unit)
    solved = link.read(c)
    garment = Cloth(solved)
    source = Cloth(spec)
    check(
        np.array_equal(garment.faces, source.faces)
        and np.array_equal(source.pin, garment.pin)
        and np.array_equal((garment.skin / unit).astype("f"), array(obj.data.vertices, "co", 3)),
        "拓扑、固定点或回装坐标变化",
    )
    pins = np.flatnonzero(source.pin)
    delta = np.abs(array(obj.data.vertices, "co", 3)[pins] - (source.skin[pins] / unit).astype("f"))
    peak = float(delta.max() * unit) if len(pins) else 0.0
    score = clearance(actual, p, tri, gap, levels=options["levels"])
    hits = actual.measure(p, tri)["相交候选对"]
    if initial["诊断"]:
        link.edit(c, undo=True)
        check(
            link.status(obj) == initial["初始"] and canonical(link.read(c)) == canonical(spec),
            "还原后坐标或配方不同",
        )
        again = {}
        link.edit(c, whole=options, log=again)
        check(
            link.status(obj) == initial["改后"]
            and canonical(link.read(c)) == canonical(solved)
            and again == initial["诊断"],
            "再次避让不同",
        )
    else:
        check(solved == spec and score["通过"], "无改动时面距不符")
    return dict(
        sha256=sha(path),
        旧片摘要=digest(spec),
        输入摘要=digest(data),
        修正配方=solved,
        修正摘要=digest(solved),
        保护点峰差mm=peak,
        整面读回=score,
        相交对=hits,
        撤回一致=True,
        再做一致=True,
        有修改=bool(initial["诊断"]),
        改前=initial["改前"],
        处理=initial["诊断"],
    )


def main():
    import bpy

    from plugin_test import installed

    name, cmd, key = sys.argv[sys.argv.index("--") + 1 :]
    src = Path(name)
    path = src.with_suffix(".blend")
    payload = json.loads(src.read_bytes())
    check(cmd in ("构建", "复开") and bpy.app.background, "请从座舱启动")
    if cmd == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        args = (bpy.context, kit, payload["原片"], payload["避让"], path)
        if cmd == "构建":
            make(*args)
        else:
            atomic(src.parent / "readback.json", dict(audit(*args), 标识=key))


if __name__ == "__main__":
    main()
