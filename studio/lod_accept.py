"""End-to-end LOD checks, generating only disposable, unrelated meshes."""

import subprocess
from runtime_paths import command as cli_command
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from blend_job import invoke
from figure_io import read, save
from morpheion_core.core import check
from storage import ROOT, sha


def specimens(folder):
    import bmesh
    import bpy

    check(bpy.app.background, "只在独立后台生成试件")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Bench"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 0.01

    def build(name, p, f):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(p.tolist(), [], f)
        mesh.update()
        for poly in mesh.polygons:
            poly.use_smooth = True
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    # Open quad patch, reflected non-uniform transform and two independent charts.
    x, y = np.meshgrid(np.arange(17), np.arange(13))
    x, y = x.flatten(), y.flatten()
    p = np.column_stack((x, y, np.zeros(len(x)))) * 0.1
    f = [[j, j + 1, j + 18, j + 17] for j in range(len(x)) if x[j] < 16 and y[j] < 12]
    sheet = build("Membrane", p, f)
    sheet.scale = (-1.2, 0.85, 1.1)
    sheet.location = (5, -4, 3)
    mesh = sheet.data
    for k in ("Outer", "Inner"):
        mesh.materials.append(bpy.data.materials.new(k))
    for poly in mesh.polygons:
        poly.material_index = int(y[poly.vertices[0]] >= 8)
    for name in ("Main", "Detail"):
        layer = mesh.uv_layers.new(name=name)
        for poly in mesh.polygons:
            for i in poly.loop_indices:
                j = mesh.loops[i].vertex_index
                u = x[j] / 16.0
                if name == "Detail":
                    u = (1.0 if x[poly.vertices[0]] < 6 else 1.5) - u
                layer.uv[i].vector = (u, y[j] / 12.0)
    for edge in mesh.edges:
        if set(edge.vertices) == {26, 27}:
            edge.use_seam = True
    sheet.vertex_groups.new(name="Pin").add([70], 1.0, "REPLACE")
    field = mesh.attributes.new("Coat", "FLOAT", "POINT")
    field.data.foreach_set("value", (x / 16).astype("f"))
    sheet.shape_key_add(name="Basis")
    key = sheet.shape_key_add(name="Ripple")
    for i, point in enumerate(key.data):
        point.co.z = 0.032 * np.sin(0.6 * x[i]) + 0.10 * (i == 96)
    for t, v in ((1, 0.0), (3, 1.0), (5, 0.3)):
        key.value = v
        key.keyframe_insert("value", frame=t)
    broken = build("Varying", p, f)
    broken.modifiers.new("Topology", "SUBSURF")

    # A capped, uneven triangulation with shuffled vertices and two action clips.
    n, h = 23, 15
    z, a = np.indices((h, n))
    theta = (a + 0.09 * np.sin(3 * z + 5 * a)) * 2 * np.pi / n
    v = np.stack([0.26 * np.cos(theta), 0.26 * np.sin(theta), 0.15 * z], -1).reshape(-1, 3)
    v = np.vstack((v, [0, 0, 0], [0, 0, 0.15 * (h - 1)]))
    faces = []
    for row in range(h - 1):
        for col in range(n):
            i = row * n + col
            j = row * n + (col + 1) % n
            faces.extend(
                [[i, j, j + n], [i, j + n, i + n]] if (row + col) % 2 else [[i, j, i + n], [j, j + n, i + n]]
            )
    for i in range(n):
        j = (i + 1) % n
        faces.extend([[n * h, j, i], [n * h + 1, (h - 1) * n + i, (h - 1) * n + j]])
    rng = np.random.default_rng(15)
    order = rng.permutation(len(v))
    remap = np.argsort(order)
    tube = build("Bellows", v[order], remap[rng.permutation(faces)].tolist())
    rig = bpy.data.objects.new("Mount", bpy.data.armatures.new("Hinge"))
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    root = rig.data.edit_bones.new("Fixed")
    root.head, root.tail = (0, 0, 0), (0, 0, 1.05)
    tip = rig.data.edit_bones.new("Flex")
    tip.head, tip.tail, tip.parent = (0, 0, 1.05), (0, 0, 2.1), root
    bpy.ops.object.mode_set(mode="OBJECT")
    base = tube.vertex_groups.new(name="Fixed")
    end = tube.vertex_groups.new(name="Flex")
    for i, w in enumerate(np.clip((v[order, 2] - 0.55), 0, 1)):
        base.add([i], float(1 - w), "REPLACE")
        end.add([i], float(w), "REPLACE")
    tube.modifiers.new("Joint", "ARMATURE").object = rig
    bone = rig.pose.bones["Flex"]
    bone.rotation_mode = "XYZ"
    for name, angles in (("Bend", (0.96, 0, 0)), ("Twist", (0, 1.15, 0))):
        action = bpy.data.actions.new(name)
        action.use_fake_user = True
        rig.animation_data_create().action = action
        for t, factor in ((1, 0), (5, 1)):
            bone.rotation_euler = np.array(angles) * factor
            bone.keyframe_insert("rotation_euler", frame=t)
    # Blender's built-in head has detached eye components intersecting the shell.
    # Keep it whole as a negative control. Sculpt a separate, open shell fixture.
    bpy.ops.mesh.primitive_monkey_add()
    whole = bpy.context.object
    whole.name = "Whole"
    for kind in ("SUBSURF", "TRIANGULATE"):
        modifier = whole.modifiers.new(kind, kind)
        bpy.ops.object.modifier_apply(modifier=modifier.name)
    for poly in whole.data.polygons:
        poly.use_smooth = True
    mask = bpy.data.objects.new("Mask", whole.data.copy())
    scene.collection.objects.link(mask)
    bm = bmesh.new()
    try:
        bm.from_mesh(mask.data)
        component = {max(bm.verts, key=lambda v: v.co.z)}
        stack = list(component)
        while stack:
            v = stack.pop()
            for edge in v.link_edges:
                u = edge.other_vert(v)
                if u not in component:
                    component.add(u)
                    stack.append(u)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v not in component], context="VERTS")
        bm.to_mesh(mask.data)
    finally:
        bm.free()
    mask.data.update()
    mask.shape_key_add(name="Basis")
    key = mask.shape_key_add(name="Flex")
    for point in key.data:
        x, y, z = point.co
        point.co.z -= 0.18 * np.exp(-5 * (x * x + (z + 0.7) ** 2 + (y + 0.6) ** 2))
    for t, amount in ((1, 0.0), (5, 1.0)):
        key.value = amount
        key.keyframe_insert("value", frame=t)
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / "sample.blend"), compress=True, check_existing=False)
    return dict(whole=len(whole.data.vertices))


def grid_sweep():
    from morpheion_core.grid_lod import reduce_grid
    from morpheion_core.patch_lod import topology

    rng = np.random.default_rng(627)
    cases = 0
    for rows in [2, 3, 4, 5, 9, 12, 13, 16, 18, 19, 31, 33, 38, 65]:
        for cols in [2, 3, 4, 5, 6, 7, 8, 9, 11, 13, 15, 16, 19, 23, 24, 31, 33, 48]:
            y, x = np.indices((rows, cols))
            for wrap in (False, True):
                if wrap and cols < 3:
                    continue
                if wrap:
                    p = np.stack((np.sin(x * 2 * np.pi / cols), np.cos(x * 2 * np.pi / cols), y * 0.15), -1)
                else:
                    p = np.stack((x, y, rng.normal(0, 0.019, x.shape)), -1)
                for tile in (2, 8, 64):
                    mesh, errors = reduce_grid(
                        dict(positions=p[None]),
                        wrap=wrap,
                        positions=0.16,
                        tile=tile,
                        protect=[rows * cols // 2],
                    )
                    q = mesh["quads"]
                    tri = np.vstack([mesh["triangles"], q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
                    _, _, border = topology(tri, rows * cols)
                    check(
                        len(border) == 2 * (cols if wrap else rows + cols - 2)
                        and np.array_equal(np.unique(tri), mesh["ids"])
                        and errors["positions"] <= 0.16,
                        f"不完整网格或超差 {rows} × {cols}, wrap={wrap}, tile={tile}",
                    )
                    cases += 1
    return cases


def contact_trial(folder, run):
    # The first shallow cap stands just above its neighbour. A collapse
    # creates a crossing. The second cap already touches one and would
    # lose it. A third disconnected edit must survive both vetoes.
    a = np.arange(6) * np.pi / 3
    ring = np.column_stack([np.cos(a), np.sin(a), a * 0])
    p = np.vstack([[0.03, 0.04, 0.03], ring])
    v = np.arange(1, 7)
    f = np.column_stack([v * 0, v, np.roll(v, -1)])
    flap = np.array([[-0.08, 0.11, -0.007], [0.12, 0.11, -0.007], [0.06, 0.11, 0.007]])
    points = np.vstack([p, p + [4, 0, 0], p + [8, 0, 0], flap, flap + [4, 0, 0.026]])
    tri = np.vstack([f, f + 7, f + 14, [21, 22, 23], [24, 25, 26]])
    np.savez(folder / "caps.npz", positions=np.stack([points, points]), triangles=tri)
    cfg = dict(positions=0.06, motion=0.01, strain=0.05, face_angle=7)
    save(folder / "ordinary.json", cfg)
    save(folder / "caps.json", dict(cfg, guard=dict(rim=False)))
    before = run("caps.npz", "ordinary.json", "draft.npz")
    check(before["删点数"] == 3, "原姿试删数量异常")
    rejected = run("--check", "caps.npz", "caps.json", "draft.npz", fail=True)
    check("原接触关系改变" in rejected["错误"], "未拒收失去接触或新增接触")
    result = run("--check", "caps.npz", "caps.json", "draft.npz", "--output", "safe.npz")
    check(
        result["删点数"] == 1 and {i["原因"] for i in result["接触撤回"]} == {"新增接触", "失去接触"},
        "局部接触撤回异常",
    )
    with np.load(folder / "safe.npz") as stored:
        check(stored["removals"][:, 0].tolist() == [14], "无关区域被撤回")
    replay = run("--check", "caps.npz", "ordinary.json", "safe.npz")
    check(replay["接触检查样本数"] == 2 and not replay["动态保护"]["参数"]["rim"], "索引丢失保护策略")
    strict = run("--check", "caps.npz", "caps.json", "safe.npz", "--intersections", fail=True)
    check("相交" in strict["错误"], "不应以接触一致取代严格自交检查")
    return result["接触撤回"]


def verify():
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        source = invoke(None, "lod_accept.py", folder, "build")
        original = folder / "sample.blend"
        digest = sha(original)

        def run(*args, fail=False):
            result = subprocess.run(
                [*cli_command(ROOT), "mesh", "--lod", *args],
                cwd=folder,
                capture_output=True,
                text=True,
                check=False,
            )
            check(result.returncode == (1 if fail else 0), result.stdout[-2000:] + result.stderr[-1200:])
            return json.loads(result.stdout)

        frames = [1, 2, 2.5, 3, 4, 5]
        limits = dict(
            positions=0.12,
            motion=0.10,
            strain=0.075,
            face_angle=12,
            normals=0.16,
            velocity=0.06,
            max_gap=1,
            fit=[0],
        )
        sheet = dict(
            blend=original.name,
            scene="Bench",
            object="Membrane",
            clips=[dict(frames=frames)],
            protect_groups=["Pin"],
            attributes=["Coat"],
            limits=dict(limits, corner_uv=0.001, attributes=0.001),
        )
        tube = dict(
            blend=original.name,
            scene="Bench",
            object="Bellows",
            clips=[dict(owner="Mount", action=name, frames=frames) for name in ("Bend", "Twist")],
            limits=limits,
        )
        mask = dict(
            blend=original.name,
            scene="Bench",
            object="Mask",
            clips=[dict(frames=frames)],
            limits=dict(limits, corner_uv=0.003, normals=0.13),
            views=[[0, 0, 0], [5, 70, 15]],
        )
        results = []
        for spec in (sheet, tube, mask):
            name = spec["object"]
            save(folder / "spec.json", spec)
            report = run("--capture", "spec.json", name, "--intersections", "--guard")
            out = folder / name
            check(sha(original) == digest == report["来源SHA256"], "源文件改变")
            check(
                all(sha(out / key) == value for key, value in report["文件SHA256"].items()), "交付物摘要不符"
            )
            row = run(
                "--check", out / "poses.npz", out / "limits.json", out / "indices.npz", out / "evaluated.npz"
            )
            with (
                np.load(out / "guard.npz") as g,
                np.load(out / "indices.npz") as plan,
                np.load(out / "poses.npz") as raw,
            ):
                keep = g["protected_faces"]
                check(
                    np.isin(keep, plan["source_faces"]).all()
                    and np.array_equal(
                        raw["triangles"][keep], plan["triangles"][np.searchsorted(plan["source_faces"], keep)]
                    ),
                    "保护区布线变化",
                )
            check(
                row["动态保护"] == report["动态保护"] and row["接触检查样本数"] == row["姿势"],
                "保护复验不一致",
            )
            tracks = len(spec["clips"])
            intervals = tracks * (len(frames) - 1)
            check(
                row["回装复测"]
                and row["删点数"] > 0
                and row["最大值"] == report["最大值"]
                and row["线性区间"]["区间数"] == report["改线区分离"]["时段数"] == intervals
                and report["自交抽检姿势"] == len(frames) * tracks,
                "复测范围或指标有误",
            )
            with (
                np.load(out / "indices.npz") as plan,
                np.load(out / "poses.npz") as data,
                np.load(out / "evaluated.npz") as got,
            ):
                ids = plan["ids"]
                positions = data["positions"]
                check(np.array_equal(positions[:, ids], got["positions"]), "实际求值点发生变化")
                check(np.abs(positions[: len(frames)] - positions[0]).max() > 0.5, "动作未实际生效")
                if name == "Membrane":
                    check(
                        set([26, 27, 70]).issubset(read(out / "limits.json")["protect"])
                        and set(range(6, len(positions[0]), 17)).issubset(ids)
                        and set(range(136, 153)).issubset(ids)
                        and plan["corner_uv"].shape[2:] == (2, 2)
                        and report["回装"]["形态键"] == ["Basis", "Ripple"],
                        "形态、材质、UV 或保护点丢失",
                    )
                    check(np.allclose(positions[0, 1], [48.8, -40, 30]), "没有使用场景单位或世界变换")
                elif name == "Mask":
                    status = read(out / "STATIC_ACCEPTANCE_STATUS.json")
                    check(
                        status["pixel_provenance"]["views.png"] == "FITTED"
                        and status["sha256"] == sha(out / "views.png"),
                        "对照图与求值记录不匹配",
                    )
                else:
                    check(
                        report["回装"]["修改器"] == ["ARMATURE"]
                        and np.linalg.norm(positions[len(frames) - 1] - positions[-1], axis=1).max() > 5,
                        "两个骨架动作没有独立求值",
                    )
            results.append(
                dict(
                    对象=name,
                    动作数=tracks,
                    姿势=row["姿势"],
                    区间=intervals,
                    原样保护面=row["动态保护"]["原样面数"],
                    原三角面=row["原三角面"],
                    现三角面=row["现三角面"],
                    退回=report["复查退回点数"],
                    峰值=row["最大值"],
                    最大速度差=row["线性区间"]["最大速度差"],
                )
            )
        save(folder / "search.json", tube)
        trial = run("--capture", "search.json", "advanced", "--optimize", "--strict", "--intersections")
        out = folder / "advanced"
        checked = run(
            "--check", out / "poses.npz", out / "limits.json", out / "indices.npz", out / "evaluated.npz"
        )
        check(checked["现三角面"] == trial["现三角面"] <= results[1]["现三角面"], "扩展搜索未保持原方案")
        check(
            trial["扩展搜索"]["原方案删点"] * 2 == results[1]["原三角面"] - results[1]["现三角面"], "基线变动"
        )
        with np.load(out / "envelope.npz") as env:
            for field in ("positions", "motion", "strain", "face_angle", "velocity", "normals", "surface"):
                old, new = env["before_" + field], env["after_" + field]
                check(
                    old.shape == new.shape == (checked["姿势"],) and (new <= old + 1.0e-10).all(),
                    "逐姿上限失效",
                )
                if field in checked["最大值"]:
                    check(abs(max(new) - checked["最大值"][field]) < 1.0e-9, "逐姿复查与最终验收不一致")
        save(
            folder / "spec.json",
            dict(mask, object="Whole", limits=dict(mask["limits"], protect=list(range(source["whole"])))),
        )
        refused = run("--capture", "spec.json", "whole", "--intersections", fail=True)
        check("非邻接三角相交" in refused["错误"] and not (folder / "whole").exists(), "相交原网没有停止")
        save(folder / "spec.json", dict(tube, object="Varying"))
        refused = run("--capture", "spec.json", "rejected", fail=True)
        check("求值改变" in refused["错误"] and not (folder / "rejected").exists(), "变点序模型没有安全停止")
        check("新目录" in run("--capture", "spec.json", "Bellows", fail=True)["错误"], "允许覆盖已有交付")
        check(sha(original) == digest, "源模型摘要变化")
        return dict(
            接触撤回=contact_trial(folder, run),
            网格组合=grid_sweep(),
            回装=results,
            扩展搜索=dict(
                原方案面数=results[1]["现三角面"],
                逐姿保峰面数=checked["现三角面"],
                搜索回装次数=trial["搜索回装次数"],
            ),
            拒收变拓扑=True,
            拒收原网相交=True,
            原文件未变=True,
        )


if __name__ == "__main__":
    save(Path(sys.argv[-2]) / "build.json", specimens(Path(sys.argv[-2])))
