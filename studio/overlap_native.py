"""Build an isolated linear skin and evaluate fold contacts in the parent frame."""

import bpy, sys, re
import numpy as np
from mathutils.bvhtree import BVHTree
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from overlap_plot import plot
from morpheion_core.surface_weights import transfer
from overlap_section import cuts, coords, measures
from overlap_guard import zones, weights, folds, excursion, materials, separated


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def validate(v, f, w):
    require(
        v.ndim == 2 and v.shape[1] == 3 and len(v) > 0 and np.isfinite(v).all(),
        "顶点异常",
    )
    require(
        f.ndim == 2
        and f.shape[1] == 3
        and f.dtype.kind in "iu"
        and f.min() >= 0
        and f.max() < len(v),
        "三角面异常",
    )
    require(
        w.shape == (len(v), len(bones))
        and np.isfinite(w).all()
        and w.min() >= 0
        and np.allclose(w.sum(1), 1, atol=1e-6),
        "权重异常",
    )


def unit(axis):
    a = np.array(axis, float)
    require(
        a.shape == (3,) and np.isfinite(a).all() and np.linalg.norm(a) > 1e-9,
        "轴向异常",
    )
    return a / np.linalg.norm(a)


spec, out = map(Path, sys.argv[-2:])
doc = json.loads(spec.read_text())
bones = doc["骨"]
d = np.load(spec.parent / doc["数据"], allow_pickle=False)
v, f, w = d["v"], d["f"], d["w"].astype(float)
validate(v, f, w)
if any(k in d for k in ("sv", "sf", "sw", "mask")):
    sv, sf, sw, mask = [d[k] for k in ("sv", "sf", "sw", "mask")]
    validate(sv, sf, sw)
    require(mask.shape == (len(v),) and ((mask >= 0) & (mask <= 1)).all(), "遮罩异常")
    active = mask > 0
    if active.any():
        mapped = transfer(sv, sf, sw, v[active])
        w[active] += mask[active, None] * (mapped - w[active])
    validate(v, f, w)
np.save(out / "weights.npy", w)
groups = zones(doc, d, len(v))
separate = materials(doc, d, len(v))
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
arm = bpy.data.armatures.new("搭盖")
rig = bpy.data.objects.new("搭盖控制", arm)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
for row in bones:
    b = arm.edit_bones.new(row["名"])
    require(b.name == row["名"], "骨名重复或过长")
    b.head = np.array(row["头"]) / 1000
    b.tail = np.array(row["尾"]) / 1000
    require((b.tail - b.head).length > 1e-6, "骨过短")
    if row.get("父"):
        b.parent = arm.edit_bones[row["父"]]
bpy.ops.object.mode_set(mode="OBJECT")
mesh = bpy.data.meshes.new("试片")
mesh.from_pydata(v / 1000, [], f.tolist())
mesh.polygons.foreach_set("use_smooth", np.ones(len(f), bool))
mesh.update()
obj = bpy.data.objects.new("搭盖试件", mesh)
scene.collection.objects.link(obj)
controls = set()
for i, row in enumerate(bones):
    group = obj.vertex_groups.new(name=row["名"])
    for ix in np.flatnonzero(w[:, i] > 0):
        group.add([int(ix)], float(w[ix, i]), "REPLACE")
    if "控制" not in row:
        continue
    name = row["控制"]
    require(re.fullmatch(r"[\w.-]+", name) and len(name.encode()) <= 60, "控制名异常")
    controls.add(name)
    rig[name] = 0.0
    pb = rig.pose.bones[row["名"]]
    pb.rotation_mode = "AXIS_ANGLE"
    axis = np.asarray(pb.bone.matrix_local)[:3, :3].T @ unit(row["轴"])
    pb.rotation_axis_angle = (0, *axis)
    driver = pb.driver_add("rotation_axis_angle", 0).driver
    var = driver.variables.new()
    var.name = "deg"
    var.targets[0].id = rig
    var.targets[0].data_path = '["' + name + '"]'
    factor = float(row.get("倍率", 1))
    require(np.isfinite(factor), "倍率异常")
    driver.expression = f"deg*{np.radians(factor)}"
mod = obj.modifiers.new("线性蒙皮", "ARMATURE")
mod.object = rig
mod.use_deform_preserve_volume = False


def review(number, pose):
    panels = []
    require(set(pose) <= controls, "未知控制")
    for name in controls:
        rig[name] = float(pose.get(name, 0))
        require(np.isfinite(rig[name]), "角度异常")
    rig.update_tag()
    bpy.context.view_layer.update()
    e = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    p = np.empty(v.size, "f")
    e.data.vertices.foreach_get("co", p)
    p = p.reshape(-1, 3).astype(float) * 1000
    tree = BVHTree.FromPolygons(p.tolist(), f.tolist(), all_triangles=True)
    pairs = np.array(
        [
            (a, b)
            for a, b in tree.overlap(tree)
            if a < b and not set(f[a]).intersection(f[b])
        ],
        int,
    ).reshape(-1, 2)
    mid = p[f[pairs]].mean((1, 2))
    claimed = np.zeros(len(mid), bool)
    rows = []
    boxes = []
    for region in doc["区域"]:
        pb = rig.pose.bones[region["骨"]]
        axes = coords(pb, region)
        center, _, basis = axes
        radius = float(region["半径"])
        boxes.append((center, radius))
        hit = np.linalg.norm(mid - center, axis=1) <= radius
        claimed |= hit
        panel = cuts(p, f, region, axes)
        panels.append(panel)
        rows.append(
            dict(
                骨=pb.name,
                相交对=int(hit.sum()),
                交点=[pts for _, pts in panel],
                偏移=region["偏移"],
                基底=basis.tolist(),
            )
        )
    plot(
        out,
        number,
        doc["区域"],
        panels,
        heading=doc.get("剖面标题", spec.stem),
        pose=pose,
    )
    item = dict(控制=pose, 相交对=len(mid), 区外=int((~claimed).sum()), 区域=rows)
    if doc.get("严格复查"):
        from morpheion_core.continuity import intersection_segment

        inside = outside = 0
        for a, b in pairs:
            line = intersection_segment(p[f[a]], p[f[b]])
            if line is None:
                continue
            center = line.mean(0)
            if any(np.linalg.norm(center - x) <= r for x, r in boxes):
                inside += 1
            else:
                outside += 1
        item["严格复查"] = dict(
            区内=inside, 区外=outside, 未形成严格交段=len(pairs) - inside - outside
        )
    if doc.get("外缘"):
        item["外缘"] = measures(doc["区域"], panels, doc["外缘"])
    if groups:
        item["折角"] = folds(p, f, groups)
    if separate:
        item["分离核查"] = separated(p, f, separate)
    return item


require(doc["姿势"] and doc["区域"], "需要姿势与检查区域")
records = [review(i, pose) for i, pose in enumerate(doc["姿势"], 1)]
excursion(doc, records)
report = dict(
    逐姿=records,
    姿势数=len(records),
    最大区外=max(row["区外"] for row in records),
    说明="相交区域按面心中点估计，可重叠。交点不代表观感通过。",
)
if doc.get("严格复查"):
    report["最大严格区外"] = max(x["严格复查"]["区外"] for x in records)
if groups:
    report["局部权重"] = weights(w, groups)
(out / "overlap.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
(out / "STATIC_ACCEPTANCE_STATUS.json").write_text(
    json.dumps(
        dict(pixel_provenance="FITTED", 来源="输入网格实际求值截线"), ensure_ascii=False
    )
)
rig.show_in_front = False
rig.hide_render = True
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        area.spaces.active.overlay.show_overlays = False
        area.spaces.active.region_3d.view_location = (v.max(0) + v.min(0)) / 2000
        area.spaces.active.region_3d.view_distance = np.ptp(v, axis=0).max() / 550
bpy.ops.wm.save_as_mainfile(filepath=str(out / "overlap.blend"), compress=True)
