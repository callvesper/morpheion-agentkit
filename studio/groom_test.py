"""Offset profiles, front-order protection and strain checks independent of a .blend file."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.groom import Plan, Profile, axis, layout
from morpheion_agentkit.groom_case import example, paths


def plan():
    return example()["配方"]


def field(**kw):
    d = plan()
    d["组"][0].update(kw)
    return Plan(d).groups[0]


class TestGroom(unittest.TestCase):
    def test_bridge(self):
        from morpheion_agentkit.sweep import bridge
        from morpheion_agentkit.locks import Lock

        def strip(angles, cols, thickness):
            t = np.arange(cols) * 2 * np.pi / cols
            x = 40 + 3 * np.cos(t)
            return np.array(
                [np.column_stack((x * np.sin(a), -thickness * np.sin(t), x * np.cos(a))) for a in angles]
            )

        for h in (3.0, 0.25):
            a = strip([-0.04, 0], 16, h)
            b = np.roll(strip([0.6, 0.64], 24, h), 5, 1)
            r, v, m = bridge(a, b, 18)
            self.assertEqual(m["尾移列"], 19)
            self.assertEqual(r.shape, (21, 24, 3))
            np.testing.assert_array_equal(r[-2:], np.roll(b, -5, 1))
            np.testing.assert_allclose(r[:2, ::3], a[:, ::2])
            self.assertTrue(np.all(np.diff(v) > 0))
            lock = Lock(
                dict(
                    层="tube",
                    名称="arc",
                    固定点=2,
                    横点=24,
                    分段=1,
                    来源=m,
                    纵向UV=v.tolist(),
                    实测环=r.tolist(),
                )
            )
            self.assertEqual(layout(dict(束组=[lock.spec]))[0]["arc"], (0, 504, 48))
            np.testing.assert_allclose(lock.uv[::96][:20, 1], v[:-1])
            self.assertGreater(lock.advance, 0)
            self.assertLess(np.max(abs(np.linalg.norm(lock.center, axis=1) - 40)), 0.25)
            with self.assertRaises(ValueError):
                Lock(dict(lock.spec, 实测环=r[:, ::-1].tolist()))
            with self.assertRaises(ValueError):
                bridge(a, b, 2, fractions=[0, 1, 1])
            with self.assertRaises(ValueError):
                bridge(a, b[:, ::-1])
            with self.assertRaises(ValueError):
                bridge(a, a[::-1])
            with self.assertRaises(ValueError):
                Lock(dict(lock.spec, 纵向UV=v[::-1].tolist()))

    def test_profile(self):
        f = Profile([[0.0, 0.0], [1.0, 2.0], [3.0, 3.0]], (-3, 3))
        self.assertTrue(np.allclose(f(np.array([-1, 0, 1, 3, 6.0])), [0, 0, 2, 3, 3]))
        pos = np.linspace(-1, 4, 501)
        self.assertGreaterEqual(np.diff(f(pos)).min(), -1.0e-9)
        self.assertLessEqual((np.diff(f(pos)) / 0.01).max(), f.derivatives[1] + 1.0e-8)

    def test_reversals(self):
        f = Profile([[-1.0, 0.0], [0.0, 2.0], [3.0, -1.0], [5.0, -1.0]], (-1, 2))
        self.assertTrue(np.array_equal(f.m, np.zeros(4)))
        self.assertAlmostEqual(f.derivatives[0], -1.5)
        self.assertAlmostEqual(f.derivatives[1], 3.0)

    def test_bad_stations(self):
        for bad in (
            [],
            [[0, 0]],
            [[0, 0], [0, 1]],
            [[1, 0], [0, 2]],
            [[0, 0], [1, np.nan]],
            [[0, -5], [1, 1]],
        ):
            with self.assertRaises(ValueError):
                Profile(bad, (-2, 2))

    def test_mask(self):
        rule = field(遮罩=[[0, 0], [8, 1]])
        p = np.array([[2, 0, -102], [2, 4, -102], [2, 8, -102]])
        self.assertTrue(np.allclose(rule.shift(p)[:, 1], [0.0, 9.5, 19.0]))
        self.assertEqual(rule.minimum, 1.0)

    def test_no_collapse(self):
        with self.assertRaisesRegex(ValueError, "压扁"):
            field(遮罩=[[0, 1], [5, 0]])
        with self.assertRaisesRegex(ValueError, "翻转"):
            Plan(dict(plan(), 强度=2.0, 组=[dict(plan()["组"][0], 收幅=[[0, 0, 0.35], [10, 0, 0.35]])]))

    def test_front_axes(self):
        np.testing.assert_allclose(axis([0, 4, 0]), [0, 1, 0])
        with self.assertRaises(ValueError):
            field(方向=[0, 1, 1])
        with self.assertRaises(ValueError):
            field(测轴=[0, 0, 0])
        with self.assertRaises(ValueError):
            field(方向=[1, False, 0])

    def test_transverse_width(self):
        rule = field(收幅=[[-200, 3, 0.5], [0, 3, 0.5]])
        p = np.array([[5, 0, -72], [-3, 0, -72], [3, 0, -72]])
        q = p + rule.shift(p)
        np.testing.assert_allclose(q[:, 0], [4, 0, 3])
        np.testing.assert_allclose(q[:, 2], p[:, 2])
        np.testing.assert_allclose(q[:, 1], [14, 14, 14])

    def test_rotated(self):
        rule = field(测轴=[1.0, 0, 0], 方向=[0, 0, 1.0], 收幅=[[-200, 0, 0.5], [1, 0, 0.5]])
        p = np.array([[-102, 2.0, 4.0]])
        np.testing.assert_allclose(rule.shift(p), [[0, -1, 19]])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            field(随束=["青弧"])
        a = plan()
        a["组"].append(deepcopy(a["组"][0]))
        with self.assertRaises(ValueError):
            Plan(a)
        a["组"][-1]["名称"] = "第二次"
        with self.assertRaises(ValueError):
            Plan(a)

    def test_bad_spec(self):
        for kw in [dict(组=[]), dict(强度=-1), dict(限移mm=0), dict(主伸缩范围=[1.2, 2]), dict(多余=True)]:
            with self.assertRaises(ValueError):
                Plan(dict(plan(), **kw))
        with self.assertRaises(ValueError):
            field(主束=[])

    def test_read_sensors(self):
        entry = plan()["层次"][0]
        for kw in [
            dict(后层=[]),
            dict(名称=""),
            dict(后层=["xx", "xx"]),
            dict(环段=[3, 2]),
            dict(环段=[1.0, 3.0]),
            dict(方向=[0, 0, 0]),
            dict(命中下限=-1),
        ]:
            with self.assertRaises(ValueError):
                Plan(dict(plan(), 层次=[dict(entry, **kw)]))
        with self.assertRaises(ValueError):
            Plan(dict(plan(), 层次=[entry, entry]))

    def test_layout(self):
        a, b = layout(paths())
        self.assertEqual(a["青弧"], (0, 656, 80))
        self.assertEqual(b["金线"], (22, 33, 2))
        self.assertEqual(a["底面"], (1968, 2040, 8))
        q = paths()
        q["束组"].append(q["束组"][0])
        with self.assertRaises(ValueError):
            layout(q)

    def test_tied_root(self):
        p = np.array([[0, 0.0, -102], [2, 0, -102], [3, 0, -102]])
        x = Plan(plan())
        with self.assertRaisesRegex(ValueError, "固定根"):
            x.offsets({"青弧": (0, 2, 1)}, p)
        delta, info = x.offsets({"金线": (0, 2, 1)}, p)
        np.testing.assert_array_equal(delta[-1], [0.0, 0.0, 0.0])
        self.assertEqual(info["移动点数"], 2)

    def test_over_budget(self):
        x = Plan(dict(plan(), 限移mm=1.0))
        with self.assertRaisesRegex(ValueError, "限移"):
            x.offsets({"金线": (0, 1, 1)}, np.array([[0, 0.0, -102]]))

    def test_strain(self):
        x = Plan(plan())
        p = np.array([[0, 0.0, 0], [1.0, 0, 0], [0, 1.0, 0]])
        f = np.array([[0, 1, 2]])
        self.assertEqual(x.measure(p, p, f)["三角数"], 0)
        s = x.measure(p, p * [0.61, 1.0, 1.0], f)
        self.assertAlmostEqual(s["最短主伸缩"][0], 0.61)
        for bad in [[-1.0, 1.0, 1.0], [1.0, 3.0, 1.0], [0.12, 1.0, 1.0], [1, 0, 1]]:
            with self.assertRaises(ValueError):
                x.measure(p, p * bad, f)

    def test_missing_or_empty(self):
        for p in [np.array([]), np.zeros((0, 3)), [[1.0, np.nan, 0.0]]]:
            with self.assertRaises(ValueError):
                field().shift(p)


def run():
    x = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestGroom)
    )
    if not x.wasSuccessful():
        raise ValueError("梳理自测失败")
    return dict(梳理测试=x.testsRun)
