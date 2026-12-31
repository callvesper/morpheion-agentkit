"""Compare dense and small mesh queries inside the isolated installation, including errors."""

import gc
import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from storage import ROOT, canonical, digest


def cut_grid(n):
    y, x = np.mgrid[:n, :n].astype(float)
    q = np.stack([x, y, np.cos(0.07 * x) * 3.0 + np.sin(0.19 * y)], -1).reshape(-1, 3)
    i = np.arange(n * n).reshape(n, n)[:-1, :-1].reshape(-1)
    faces = np.vstack((np.stack([i, i + 1, i + n], 1), np.stack([i + 1, i + n + 1, i + n], 1))).astype(
        np.int32
    )
    return q, faces


def verify():
    r = subprocess.run(
        [
            os.environ["BLENDER"],
            "--factory-startup",
            "-b",
            "-Y",
            "-t",
            "3",
            "--python-exit-code",
            "1",
            "-P",
            str(Path(__file__).resolve()),
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    output = [json.loads(k[6:]) for k in r.stdout.splitlines() if k.startswith("TREES=")]
    check(
        r.returncode == 0 and len(output) == 1 and output[0]["故障复位"] and output[0]["大网相交对"] > 0,
        "碰撞树对照失败 " + r.stdout[-400:],
    )
    return output[0]


def exercise(guard):
    from mathutils.bvhtree import BVHTree

    def old(p, f):
        return BVHTree.FromPolygons(p.tolist(), f.tolist(), all_triangles=True)

    initial = gc.isenabled()
    before = gc.get_threshold()
    q, tri = cut_grid(202)
    spare = np.array([[0.37, -1.0, -6.0], [200.0, 200.0, 6.0], [199.0, 199.0, -6.0], [1.0, -0.2, 6.0]])
    shell = old(spare, np.array([[0, 2, 1], [0, 1, 3]]))

    def mark(unit):
        hit = sorted(unit.overlap(shell))
        distances = [tuple(unit.find_nearest([x, 0.8 * x, 3.0]))[2:] for x in [0.0, 3.0, 19.5, 92.0, 185.0]]
        ray = tuple(unit.ray_cast([1.1, 2.45, 10.0], [0.0, 0.0, -1.0]))[2:]
        return hit, distances, ray

    try:
        times = []
        for n, (points, f) in enumerate((cut_grid(6), (q, tri))):
            gc.enable()
            start = time.perf_counter()
            left = old(points, f)
            split = time.perf_counter()
            right = guard.tree(points, f)
            end = time.perf_counter()
            check(gc.isenabled(), "构树改变回收状态")
            if n:
                times = [split - start, end - split]
            a = mark(left)
            check(len(a[0]) and mark(right) == a, "重叠对、距离、射线或面号变化")
            gc.disable()
            check(mark(guard.tree(points, f)) == a and not gc.isenabled(), "原本停用的回收器状态变化")

        class Broken(np.ndarray):
            def tolist(self):
                raise ValueError("测试中断")

        for enabled in (False, True):
            (gc.enable if enabled else gc.disable)()
            try:
                guard.tree(q, tri.view(Broken))
            except ValueError as err:
                check(str(err) == "测试中断", "异常来源不同")
            else:
                raise ValueError("未进入中断分支")
            check(gc.isenabled() == enabled and before == gc.get_threshold(), "异常后未复原")
        return dict(
            大网三角片=len(tri),
            大网相交对=len(a[0]),
            原路径与当前秒=times,
            候选及距离摘要=digest(a),
            状态复位=True,
            故障复位=True,
        )
    finally:
        (gc.enable if initial else gc.disable)()


if __name__ == "__main__":
    import bpy

    from plugin_test import installed

    check(bpy.app.background, "只在新后台进程验证")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        print("TREES=" + canonical(exercise(importlib.import_module(kit.__name__ + ".lock_guard"))))
