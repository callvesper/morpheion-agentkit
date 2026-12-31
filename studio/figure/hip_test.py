"""Character-free two-scale regression through the command parser."""

from tempfile import TemporaryDirectory
from pathlib import Path
import numpy as np
from .figure_guide import motion, hip
from .hip_cli import command


def run():
    p = command(["示例"])

    def reject(fn):
        try:
            fn()
        except (ValueError, FileExistsError):
            return
        raise AssertionError("缺少拦截")

    reject(lambda: hip.validate({**p, "半幅": -1}))
    reject(lambda: hip.validate({**p, "角度": {**p["角度"], "退边": [10, 10]}}))
    # Two planar sheets are flat separately. Their foreground silhouette
    # has a 40 mm depth jump and must not become a 20 mm local dimple.
    wall = np.array([[-11., 0, -11], [11, 0, -11], [11, 0, 11], [-11, 0, 11]])
    front = wall.copy()
    front[[0, 3], 0] = 1.25
    front[:, 1] = -40
    mesh = np.vstack([wall, front])
    faces = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]])
    y, span, multi = motion.cut(mesh, faces, np.zeros(3), 2, 0., 9., trace=True)
    dip = (y[:-24] + y[24:]) / 2 - y[12:-12]
    assert span[-1] == 1 and multi > 0 and dip.max() == 20
    assert dip[span[:-24] == span[24:]].max() == 0
    assert np.array_equal(y, motion.cut(mesh, faces, np.zeros(3), 2, 0., 9.))
    grid = hip.surface(p, 600, [[20, 0, h, 15, 10, 0] for h in [1250, 960, 700]])
    assert (
        grid["截面"][0][3] == 15
        and grid["截面"][1][3] > 15
        and np.isclose(grid["局部曲面"][20][40][2], 1.2)
    )
    assert np.allclose(
        np.asarray(grid["局部曲面"])[:, :, 2], np.asarray(grid["局部曲面"])[:, ::-1, 2]
    )
    assert hip.weights(p, 75, 0)[5:] == [0.5, 0] and hip.weights(p, 0, 85)[5:] == [0, 1]
    angles = np.array(
        [
            [0, 0],
            [20, 0],
            [35, 0],
            [50, 0],
            [60, 0],
            [80, 0],
            [90, 0],
            [0, 45],
            [0, 60],
            [0, 90],
        ],
        float,
    )
    with TemporaryDirectory() as folder:
        tmp = Path(folder)
        old, target, new, mapping = [
            str(tmp / k) for k in ["a.npz", "b.npz", "c.npz", "m.json"]
        ]
        for scale, n in [(1, 15), (1.5, 19)]:
            x, z = np.meshgrid(*[np.linspace(-13, 13, n)] * 2)
            rest = (
                np.column_stack([x.ravel(), (0.01 * x**2).ravel(), z.ravel()]) * scale
            )
            f = np.array(
                [
                    [i, i + 1, i + n] if side else [i + n + 1, i + n, i + 1]
                    for i in range(n * (n - 1))
                    if i % n != n - 1
                    for side in range(2)
                ]
            )
            ids = np.arange(n * n) + 100
            v = np.tile(rest, (len(angles), 1, 1))
            np.savez(
                old,
                v=v,
                f=f,
                t=np.arange(len(v)),
                ids=ids,
                angle=-angles,
                model="fixture",
            )
            a = motion.load(old)
            mid = len(ids) // 2
            pivot = int(ids[mid])
            binding = dict(
                模型="fixture",
                拓扑=motion.topology(a),
                位移=[[pivot, 0, -0.15, -0.08, -0.08, 0, 0.2, 0.1, -0.2, 0.1]],
            )
            b = motion.deform(a, p, binding)
            assert np.array_equal(a["v"], v) and np.allclose(
                b["v"][[6, 9], mid, 0], [0.2, -0.2]
            )
            assert np.array_equal(motion.deform(a, p, binding, 0, 0)["v"], v)
            r = motion.audit(a, p, pivot, 400 * scale)
            assert not r["缺测数"] and abs(r["中央最小凸高"] - 0.81 * scale) < 0.02
            assert r["同段中央最小凸高"] == r["中央最小凸高"]
            assert r["同段横向最大凹深"] == r["横向最大凹深"] and not r["跨段弦数"]
            assert motion.audit(a, p, int(ids[0]))["缺测数"] > 0
            for bad in [
                dict(模型="wrong"),
                dict(拓扑="wrong"),
                dict(位移=binding["位移"] * 2),
                dict(位移=[[pivot, 0, 0, 0, 0, 0, 8, 0, 0, 0]]),
            ]:
                reject(lambda: motion.deform(a, p, {**binding, **bad}))
            reject(lambda: motion.fit(a, {**b, "angle": angles}, p))
            np.savez(target, **b)
            args = [
                "--轨迹",
                old,
                "--预制",
                str(Path(__file__).with_name("hip.json")),
            ]
            fit_args = ["拟合", *args, "--目标", target, "--另存", mapping]
            stats = command(fit_args)
            assert stats["独立通道"] == 7 and stats["最大误差"] < 1e-9
            reject(lambda: command(fit_args))
            command(
                ["试修", *args, "--映射", mapping, "--中心", str(pivot), "--另存", new]
            )
            assert np.allclose(motion.load(new)["v"], b["v"])
            Path(new).unlink()
            Path(mapping).unlink()
    return dict(
        通过=True,
        试片=2,
        姿势数=20,
        验证="预制缩放、镜像、左右展褶、拟合回放、区外保护、缺测、错档、翻面、拒绝覆盖",
    )
