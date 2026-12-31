"""Independent guide, transport, bounds and playback tests."""

import unittest

import numpy as np

from morpheion_agentkit.core import check
from morpheion_agentkit.lock_motion import gaps, simulate
from morpheion_agentkit.locks import Lock, describe, summary
from lock_cli import command, example


def straight():
    return dict(
        名称="引导", 层="组", 固定点=1, 路径=[[0.0, 0.0, -i * 10.0, 1.0, 1.0, 0.0] for i in range(6)]
    )


class Tests(unittest.TestCase):
    def setUp(self):
        self.spec, self.dynamic = example()
        self.a, self.b, self.c = self.spec["束组"]

    def test_malformed(self):
        for value in (
            None,
            {"束组": []},
            {"束组": [self.a, self.a]},
            dict(束组=[dict(self.a, 类型="环")]),
            dict(束组=[dict(self.a, 名称="  ")]),
            dict(束组=[dict(self.a, 横点=22)]),
            dict(束组=[dict(self.a, 分段=True)]),
            dict(束组=[dict(self.a, 收窄下限=0.0)]),
            dict(束组=[dict(self.a, 引导=[])]),
        ):
            self.assertRaises(ValueError, describe, value)
        for n in (float("inf"), float("nan"), -1.0, False):
            raw = straight()
            raw["路径"][1][3] = n
            self.assertRaises(ValueError, Lock, raw)

    def test_frames(self):
        t = Lock(self.a)
        np.testing.assert_allclose(t.center[:: t.steps], t.keys[:, :3], atol=1e-10)
        np.testing.assert_allclose(np.cross(t.u, t.v), t.tangent, atol=1e-10)
        np.testing.assert_allclose(t.rings[:: t.steps].mean(1), t.keys[:, :3], atol=1e-10)
        self.assertGreater(t.advance, 0.0)

    def test_uv(self):
        for row in self.spec["束组"]:
            t = Lock(row)
            self.assertEqual(t.sizes.sum(), len(t.index))
            self.assertEqual(t.uv.shape, (len(t.index), 2))
            self.assertTrue((t.uv >= 0).all() and (t.uv <= 1).all())
            self.assertEqual(set(t.index), set(range(len(t.points))))
            sides = t.uv[: (len(t.uv) if t.ribbon else -2 * t.cols)].reshape(-1, 4, 2)
            self.assertTrue((sides[:, 1, 0] > sides[:, 0, 0]).all())
            self.assertTrue((sides[:, 3, 1] > sides[:, 0, 1]).all())
            if not t.ribbon:
                self.assertEqual(set(t.uv[t.index == t.cols, 0]), {0.0, 1.0})

    def test_guides(self):
        a = straight()
        a["引导"] = [
            [float(np.cos(ang)), float(np.sin(ang)), 0.0]
            for ang in np.radians([145, 170, 190, 210, 240, 270])
        ]
        t = Lock(a)
        np.testing.assert_allclose(t.u[:: t.steps], a["引导"], atol=1e-12)
        a["引导"][1] = [0.0, 0.0, 1.0]
        self.assertRaises(ValueError, Lock, a)

    def test_pin(self):
        a = Lock(self.a)
        row = dict(self.a, 根基=self.a["路径"], 路径=[s.copy() for s in self.a["路径"]])
        row["路径"][2][1] += 3.0
        b = Lock(row)
        np.testing.assert_array_equal(a.rings[:7], b.rings[:7])
        self.assertFalse(np.array_equal(a.points, b.points))
        row["路径"][1][1] += 1.0
        self.assertRaises(ValueError, Lock, row)

    def test_tight(self):
        a = dict(straight(), 路径=[[0, 0, 0, 34, 5, 0], [3, 0, -4, 35, 6, 0], [6, 0, 0, 20, 6, 0]])
        self.assertRaisesRegex(ValueError, "转弯过急", Lock, a)
        t = Lock(dict(a, 收窄下限=0.04))
        self.assertGreater(t.advance, 0.0)
        self.assertTrue(0.04 <= t.factor.min() < 0.09)

    def test_closed_ends(self):
        t = Lock(self.a)
        start = np.r_[0, t.sizes.cumsum()]
        faces = [t.index[a:b] for a, b in zip(start, start[1:])]
        edges = np.vstack([np.column_stack([row, np.roll(row, -1)]) for row in faces])
        self.assertEqual(len(set(map(tuple, edges))), len(edges))
        self.assertEqual(set(map(tuple, edges)), set(map(tuple, edges[:, ::-1])))

    def test_path_degenerate(self):
        raw = straight()
        raw["路径"][1][2] = 0.0
        self.assertRaises(ValueError, Lock, raw)
        self.assertRaises(ValueError, Lock, dict(straight(), 宽向=[0.0, 0.0, 1.0]))

    def test_motion(self):
        layers = describe(self.spec)
        poses, stats = simulate(layers, self.dynamic)
        self.assertEqual(len(poses["主层"]), 29)
        self.assertEqual(stats["固定段峰差mm"], 0.0)
        self.assertEqual(stats["控制段长峰差mm"], 0.0)
        self.assertGreater(stats["包络余隙mm"], 0.0)
        self.assertGreater(stats["束尖滞后mm"], 1.0)
        self.assertLess(stats["逐帧"][-1]["束尖滞后mm"], 0.08)
        self.assertEqual(summary(self.spec, layers)["收窄环数"], 0)

    def test_no_slip(self):
        layers = describe({"束组": [dict(straight(), 固定点=6)]})
        q, v = simulate(layers, dict(帧=[{}, dict(旋转度=[-23, 10, 2], 位移mm=[30, 20, -10])]))
        self.assertEqual(v["束尖滞后mm"], 0.0)
        self.assertEqual(v["固定段峰差mm"], 0.0)

    def test_contact(self):
        layers = describe({"束组": [straight()]})
        for x in (1.0, 3.0, 5.0):
            ball = [x, 0.0, -50.0, 5.0]
            _, v = simulate(layers, dict(帧=[{}, dict(障碍球=[ball])]))
            self.assertGreater(v["包络余隙mm"], 0.0)
            self.assertGreater(v["束尖滞后mm"], 0.5)

    def test_reject(self):
        layers = describe({"束组": [dict(straight(), 固定点=2)]})
        for ball in ([0, 0, 0, 3], [2, 0, -4, 4], [4, 5, 6, -1]):
            self.assertRaises(ValueError, simulate, layers, dict(帧=[{}, dict(障碍球=[ball])]))
        self.assertRaises(ValueError, simulate, layers, dict(帧=[{"外力步移mm": [1, 0, 0]}, {}]))

    def test_projection(self):
        from morpheion_agentkit.ray_seat import RaySeat

        p = np.array([[0.0, -2.0, 0.0], [3.0, -2.0, 0.0], [0.0, -2.0, 3.0]])
        p = np.vstack([p, p + [0.0, -2.0, 0.0]])
        seat = RaySeat(p, [[0, 1, 2], [3, 4, 5]], [1, 0, 0], [0, 0, 1], [0, 1, 0])
        bind = seat.bind([[0.5, 1.0], [1.0, 2.0]])
        np.testing.assert_allclose(bind(p), [[0.5, -4.0, 1.0], [1.0, -4.0, 2.0]])
        p[5, 1] += 3.0
        np.testing.assert_allclose(bind(p), [[0.5, -3.0, 1.0], [1.0, -2.0, 2.0]])
        self.assertRaises(ValueError, seat.bind, [[3.0, 3.0]])
        self.assertRaises(ValueError, bind, p[1:])

    def test_detail(self):
        from morpheion_agentkit.lock_detail import trace

        a = straight()
        t = Lock(a)
        q = trace(
            t,
            "随丝",
            "分丝",
            [
                [0.0, 0.0, 0.0, 0.2, 0.1, 0.0],
                [0.5, 0.0, 1.0, 0.5, 0.2, 15.0],
                [1.0, 0.0, 0.0, 0.01, 0.01, 0.0],
            ],
        )
        b = Lock(q)
        np.testing.assert_allclose(
            b.keys[:, :3], [[0.0, -0.5, 0.0], [0.0, -1.5, -25.0], [0.0, -0.5, -50.0]]
        )
        self.assertRaises(
            ValueError,
            trace,
            t,
            "随丝",
            "分丝",
            [[0.6, 0.0, 0.0, 0.2, 0.1, 0.0], [0.2, 0.0, 0.0, 0.2, 0.1, 0.0]],
        )

    def test_lattice(self):
        from morpheion_agentkit.flow_grid import coverage, plan, rigged
        from lock_cli import grid_example

        grid, roots, seq, stats = plan(grid_example())
        self.assertGreater(stats["滞后峰值mm"], 1.0)
        self.assertGreater(stats["单元角点行列式下限"], 0.9)
        q = rigged(grid, roots, seq)
        np.testing.assert_allclose(q[0], q[-1], atol=1e-8)
        data = coverage(grid, describe(self.spec), 15.0)
        self.assertEqual(data["固定段点数"], 225)
        self.assertRaises(ValueError, coverage, grid, describe(self.spec), 25.0)
        top = grid.rest[:, 2] >= 15.0
        for x in seq:
            np.testing.assert_array_equal(x[top], grid.rest[top])
        p = grid.rest[::2]
        weights = grid.weights(p)
        np.testing.assert_allclose(grid.at(grid.rest, weights), p, atol=1e-10)
        self.assertRaises(ValueError, grid.check, [-grid.rest])
        self.assertRaises(ValueError, grid.weights, [[0.0, 500.0, 1.0]])

    def test_interval(self):
        a = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 10.0]])
        gap, u, _ = gaps(a, np.array([2.0, 1.0]), np.array([1.0, 0.0, 5.0, 2.0]))
        self.assertEqual(gap[0], -3.0)
        self.assertEqual(u[0], 0.5)


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    )
    check(result.wasSuccessful(), "发束自测未通过")
    return dict(发束测试=result.testsRun)


def verify():
    a, rc = command(["--示例", "--动态", "--工程"])
    b, _ = command([a["配方"], "--动态", a["动态文件"], "--工程"])
    c, _ = command(["--示例", "--工程"])
    check(
        not rc
        and a["冷开"] == b["冷开"]
        and b["复用"]
        and c["冷开"]["回位"]
        and a["冷开"]["可抽静态层"]
        and c["来源"] == a["来源"]
        and a["冷开"]["帧数"] == 29
        and c["冷开"]["帧数"] == 1,
        "动态或静态层重放不同",
    )
    field, _ = command(["--示例", "--格架", "--工程"])
    check(
        field["动态"]["固定区格点数"] == 30
        and field["动态"]["固定段点数"] == 225
        and field["冷开"]["帧数"] == 29,
        "格架回读不符",
    )
    return dict(
        格架=field["冷开"],
        静态=c["冷开"],
        动态=a["冷开"],
        动态工程=a["工程"],
        静态工程=c["工程"],
        复用一致=True,
    )


def desktop():
    from adaptive_desktop import run as start

    return start(review=("发束", example()[0], ("引导", "更新", "复原")))
