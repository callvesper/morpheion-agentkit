"""显式输入的 Blender 求值网格和骨头位置取样。只读源装配。"""

import os, sys, tempfile, subprocess
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from storage import sha, canonical
from morpheion_core.core import check


def launch(args):
    cmd = [
        os.environ["BLENDER"],
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        "-t",
        "5",
        "--python-exit-code",
        "1",
        "-P",
        str(Path(__file__).resolve()),
        "--",
        *map(str, args),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    check(not proc.returncode, proc.stdout[-1600:])


def capture(spec, out):
    check(
        spec.is_file() and out.parent.is_dir() and not out.exists() and not out.is_symlink(),
        "方案须存在，输出须为新目录",
    )
    mark = sha(spec)
    cfg = json.loads(spec.read_text())
    path = (spec.parent / cfg["装配"]).resolve()
    check(path.suffix.lower() == ".blend" and path.is_file(), "显式指定一个实际 .blend 文件")
    digest = sha(path)
    if "装配摘要" in cfg:
        check(cfg["装配摘要"] == digest, "指定装配摘要不符")
    with tempfile.TemporaryDirectory(dir=out.parent) as td:
        base = Path(td)
        launch([spec.resolve(), base.resolve()])
        note = json.loads((base / "track.json").read_text())
        check(
            mark == sha(spec) == note["配方摘要"]
            and digest == sha(path) == note["装配摘要"]
            and sha(base / "track.npz") == note["数据摘要"],
            "取轨期间输入或输出发生变化",
        )
        from joint_sections import load

        load(base / "track.npz", len(cfg["时刻"]))
        check(not out.exists() and not out.is_symlink(), "输出已存在")
        base.rename(out)
    return dict(目录=str(out), **note)


def sample(spec, folder):
    import bpy
    from morpheion_core.lock_guard import evaluated

    cfg = json.loads(spec.read_text())
    path = (spec.parent / cfg["装配"]).resolve()
    check(
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        == {"FINISHED"},
        "打开装配失败",
    )
    c = bpy.context
    if "场景" in cfg:
        c.window.scene = bpy.data.scenes[cfg["场景"]]
    scene = c.scene
    scale = scene.unit_settings.scale_length * 1000.0
    mesh = scene.objects[cfg["网格"]]
    rig = scene.objects[cfg["骨架"]]
    check(
        mesh.type == "MESH"
        and rig.type == "ARMATURE"
        and mesh.name in c.view_layer.objects
        and rig.name in c.view_layer.objects,
        "指定的网格或骨架不在当前视图层",
    )
    times = cfg["时刻"]
    check(
        isinstance(times, list)
        and 1 <= len(times) <= 256
        and len(set(times)) == len(times)
        and all(
            type(t) in (float, int) and np.isfinite(t) and -1048574 <= t <= 1048574
            for t in times
        ),
        "时刻无效或重复",
    )
    chain = cfg["骨链"]
    check(
        isinstance(chain, list)
        and len(set(chain)) == len(chain) == 3
        and all(n in rig.pose.bones for n in chain),
        "需要三个不同的骨头名称",
    )
    groups = cfg.get("点组", [])
    threshold = cfg.get("权重下限", 0.0)
    check(
        isinstance(groups, list)
        and len(set(groups)) == len(groups)
        and type(threshold) in (int, float)
        and 0 <= threshold < 1
        and (groups or not threshold),
        "点组或权重下限异常",
    )
    slots = {mesh.vertex_groups[n].index for n in groups}
    points, faces, joints, anchors = [], [], [], []
    for i, t in enumerate(times):
        n = int(np.floor(t))
        scene.frame_set(n, subframe=t - n)
        check(abs(scene.frame_current + scene.frame_subframe - t) < 1.0e-5, "帧号不符")
        dg = c.evaluated_depsgraph_get()
        p, f = evaluated(mesh, dg, scale)
        arm = rig.evaluated_get(dg)
        bones = arm.pose.bones
        j = np.array([arm.matrix_world @ bones[name].head for name in chain]) * scale
        center = j[1].copy()
        orientation = np.eye(3)
        if "跟随骨" in cfg:
            follow = bones[cfg["跟随骨"]]
            m = arm.matrix_world @ follow.matrix @ follow.bone.matrix_local.inverted()
            u = np.asarray(m)[:3, :3]
            s = np.linalg.norm(u, axis=0)
            check(s.min() > 1.0e-9, "跟随骨缩放退化")
            orientation = u / s
            check(
                np.linalg.det(orientation) > 0
                and np.allclose(orientation.T @ orientation, np.eye(3), atol=1e-5),
                "跟随骨带反射或剪切",
            )
        if slots:
            verts = mesh.evaluated_get(dg).data.vertices
            selected = np.array(
                [sum(g.weight for g in v.groups if g.group in slots) > threshold for v in verts]
            )
            f = f[selected[f].all(1)]
            check(len(f) > 0, "点组无完整三角面")
            ids, local = np.unique(f, return_inverse=True)
            p, f = p[ids], local.reshape(-1, 3)
        check(
            not i or (p.shape == points[0].shape and f.shape == faces[0].shape),
            "逐姿点面数不同，请分组取轨",
        )
        points.append((p - center) @ orientation)
        faces.append(f)
        joints.append((j - center) @ orientation)
        anchors.append(dict(时刻=t, 中心mm=center.tolist(), 跟随旋转=orientation.tolist()))
    data = folder / "track.npz"
    np.savez(
        data,
        v=np.stack(points),
        f=faces[0] if all(np.array_equal(f, faces[0]) for f in faces[1:]) else np.stack(faces),
        j=np.stack(joints),
        time=times,
    )
    record = dict(
        配方摘要=sha(spec),
        装配摘要=sha(path),
        场景=scene.name,
        网格=mesh.name,
        骨架=rig.name,
        骨链=chain,
        点组=groups,
        权重下限=threshold,
        时刻=times,
        跟随骨=cfg.get("跟随骨"),
        毫米倍率=scale,
        数据摘要=sha(data),
        点数=len(points[0]),
        面数=len(faces[0]),
        位置=anchors,
    )
    (folder / "track.json").write_text(canonical(record) + "\n")


def example(data, path):
    """无角色的立体试片。用非单位场景倍率和旋转验证跟随方向。"""
    import bpy

    c = bpy.context
    bpy.ops.wm.read_factory_settings(use_empty=True)
    c.scene.unit_settings.scale_length = 0.01
    with np.load(data, allow_pickle=False) as a:
        v, j, f = a["v"][0] / 10, a["j"][0] / 10, a["f"]
    mesh = bpy.data.meshes.new("折片")
    mesh.from_pydata(v.tolist(), [], f.tolist())
    ob = bpy.data.objects.new("折片", mesh)
    c.scene.collection.objects.link(ob)
    group = ob.vertex_groups.new(name="全部")
    group.add(list(range(len(v))), 1.0, "REPLACE")
    rig = bpy.data.objects.new("折轴", bpy.data.armatures.new("折轴"))
    c.scene.collection.objects.link(rig)
    c.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for name, head in zip(["起", "折", "末"], j, strict=True):
        b = rig.data.edit_bones.new(name)
        b.head = head
        b.tail = head + [0, 0, 1]
    bpy.ops.object.mode_set(mode="OBJECT")
    ob.parent = rig
    for t, angle in [(1, 0), (4, 1.4)]:
        rig.rotation_euler = (0.1, angle, 0.3)
        rig.location = (3, 4, t)
        rig.keyframe_insert(data_path="rotation_euler", frame=t)
        rig.keyframe_insert(data_path="location", frame=t)
    c.scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), copy=True)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1 :]
    if args[0] == "--试件":
        example(*map(Path, args[1:]))
    else:
        sample(*map(Path, args))
