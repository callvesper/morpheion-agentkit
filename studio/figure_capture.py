"""Explicit read-only Blender capture for one body. Use evaluated bone heads, not the data-block rest pose."""

from pathlib import Path
import os, sys, subprocess
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from figure_io import JOINTS, read, save, keys, number, label, output
from storage import sha
from morpheion_agentkit.core import check


def manifest(mode):
    # Body/curve samples consume sample.json themselves. Preserve the protect layout.
    return "capture.json" if mode == "量形" else "sample.json"


def launch(spec, out, mode="量形"):
    cfg = read(spec)
    path = (spec.parent / cfg["装配"]).resolve()
    check(path.is_file() and path.suffix.lower() == ".blend", "需要显式装配路径")
    mark, source = sha(spec), sha(path)
    check(cfg.get("装配摘要", source) == source, "装配摘要不符")
    with output(out) as work:
        cmd = [
            os.environ["BLENDER"],
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "-t",
            "6",
            "--python-exit-code",
            "1",
            "-P",
            str(Path(__file__).resolve()),
            "--",
            mode,
            str(spec.resolve()),
            str(work.resolve()),
        ]
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        check(proc.returncode == 0, proc.stdout[-1500:])
        note = read(work / manifest(mode))
        check(
            mark == sha(spec) == note["配方摘要"] and source == sha(path) == note["装配摘要"],
            "取样期间输入变化",
        )
        check(all(sha(work / p) == h for p, h in note["文件"].items()), "取样输出不一致")
    return dict(目录=str(out), **note)


def frame(c, t):
    check(number(t) and -1048574 <= t <= 1048574, "时刻无效")
    i = int(np.floor(t))
    c.scene.frame_set(i, subframe=t - i)
    check(abs(c.scene.frame_current_final - t) < 1e-5, "实际时间与请求不一致")
    return c.evaluated_depsgraph_get()


def take(cfg, c, obj, scale, work, info):
    from morpheion_agentkit.lock_guard import evaluated

    keys(cfg, "装配 装配摘要 名称 场景 网格 帧 关节 标高 锚高 中线 分组 类别 说明")
    dg = frame(c, cfg["帧"])
    v, f = evaluated(obj, dg, scale)
    check(len(f) > 0 and np.isfinite(v).all(), "网格无效")
    points = {}
    for side, values in cfg.get("关节", {}).items():
        check(side in ["左", "右"], "侧别无效")
        keys(values, JOINTS)
        points[side] = {}
        for name, ref in values.items():
            check(
                type(ref) is list
                and len(ref) in [2, 3]
                and (len(ref) == 2 or ref[2] in ["头", "尾"]),
                "关节用 [骨架,骨名,头或尾]",
            )
            rig = c.scene.objects[ref[0]]
            check(rig.type == "ARMATURE" and rig.name in c.view_layer.objects, "骨架不可用")
            r = rig.evaluated_get(dg)
            b = r.pose.bones[ref[1]]
            p = b.tail if len(ref) == 3 and ref[2] == "尾" else b.head
            points[side][name] = (np.array(r.matrix_world @ p) * scale).tolist()
    height = {}
    for name, choice in cfg.get("标高", {}).items():
        check(name in ["颅顶", "颏底", "足底"], "标高名无效")
        if type(choice) is int:
            check(0 <= choice < len(v), "标高点号无效")
            height[name] = float(v[choice, 2])
        elif choice in ["最高", "最低"]:
            height[name] = float((max if choice == "最高" else min)(v[np.unique(f), 2]))
        else:
            raise ValueError("标高取求值点号、最高或最低")
    np.savez(work / "faces.npz", v=v, f=f)
    row = {k: cfg[k] for k in ("名称", "分组", "类别", "说明", "锚高", "中线") if k in cfg}
    label(row["名称"])
    row.update(
        数据="faces.npz",
        单位="mm",
        数据摘要=sha(work / "faces.npz"),
        来源=dict(
            装配摘要=info["装配摘要"],
            网格=obj.name,
            帧=cfg["帧"],
            骨名=cfg.get("关节", {}),
            标高=cfg.get("标高", {}),
        ),
    )
    if height:
        row["标高"] = height
    if points:
        row["关节"] = points
    info.update(点数=len(v), 面数=len(f), 标高=height, 关节=points)
    save(work / "sample.json", row)


def run(mode, spec, work):
    import bpy

    cfg = read(spec)
    path = (spec.parent / cfg["装配"]).resolve()
    info = dict(配方摘要=sha(spec), 装配摘要=sha(path))
    check(
        bpy.ops.wm.open_mainfile(filepath=str(path), load_ui=False, use_scripts=False)
        == {"FINISHED"},
        "装配打开失败",
    )
    c = bpy.context
    if "场景" in cfg:
        c.window.scene = bpy.data.scenes[cfg["场景"]]
    scale = c.scene.unit_settings.scale_length * 1000
    obj = c.scene.objects[cfg["网格"]]
    check(obj.type == "MESH" and obj.name in c.view_layer.objects, "对象不在当前视图层")
    info.update(场景=c.scene.name, 网格=obj.name, 毫米倍率=scale)
    if mode == "量形":
        take(cfg, c, obj, scale, work, info)
    elif mode == "足部":
        from figure.foot import capture

        capture(cfg, c, obj, scale, info, frame)
    elif mode == "保护":
        from local_capture import capture

        capture(cfg, c, obj, scale, work, info, frame)
    else:
        raise ValueError("未知取样方式")
    info["文件"] = {p.name: sha(p) for p in work.iterdir() if p.is_file()}
    save(work / manifest(mode), info)


if __name__ == "__main__":
    run(sys.argv[-3], Path(sys.argv[-2]), Path(sys.argv[-1]))
