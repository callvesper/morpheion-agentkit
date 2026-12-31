"""Field geometry and sampling without Blender or a character model."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.orn_mount import hinge
from morpheion_agentkit.transfer import Plan, knot, weight
from morpheion_agentkit.transfer_case import example


class Cases(unittest.TestCase):
    def setUp(self):
        self.doc = example()["配方"]
        self.plan = Plan(self.doc)
        self.u = np.array([[0.0, 0.0, 146.0], [1.0, 180.0, 146.0], [2.0, 0.0, -80.0], [8.0, -8.0, 93.0]])
        self.eye = np.eye(4)
        self.t = 8.25

    def row(self, **kwargs):
        a = deepcopy(self.doc)
        a["轨迹"][2].update(kwargs)
        return a

    def test_sampling(self):
        p = self.plan
        self.assertEqual(p.data.shape, (6, 7, 3))
        self.assertEqual(len(p.times), 37)
        self.assertTrue(set(p.knots) <= set(p.times))
        np.testing.assert_array_equal(p.sample(p.knots[2]), p.data[2])
        np.testing.assert_allclose(p.sample(9.125), (p.data[2] + p.data[3]) * 0.5)

    def test_weight(self):
        t = np.array([-9.0, -1.0, 4.0, 9.0, 51.0])
        np.testing.assert_allclose(weight(t, (-1.0, 9.0)), [0.0, 0.0, 0.5, 1.0, 1.0])
        np.testing.assert_allclose(weight(t, (9.0, -1.0)), [1.0, 1.0, 0.5, 0.0, 0.0])

    def test_unchanged(self):
        p = self.plan
        snapshot = p.data.copy()
        u = self.u.copy()
        p.shift(self.t, u)
        self.assertTrue(np.array_equal(p.data, snapshot) and np.array_equal(self.u, u))

    def test_protect(self):
        d, k = self.plan.shift(self.t, self.u)
        self.assertEqual(k.tolist(), [True, False, False, True])
        self.assertTrue(np.all(d[k] == 0))

    def test_shared(self):
        p = self.plan
        a, b = np.split(self.u, 2)
        x, y = p.shift(self.t, a), p.shift(self.t, b)
        np.testing.assert_allclose(np.vstack([x[0], y[0]]), p.shift(self.t, self.u)[0], atol=1.0e-10)

    def test_exact(self):
        a = hinge(np.array([0.0, 1.0, -23.0]), [0.0, 1.0, 0.0], 23.0)
        b = hinge(np.array([19.0, 2.0, -46.0]), [1.0, 0.0, 0.0], -23.0)
        b[:3, 3] += [17.0, -8.0, 6.0]
        raw = deepcopy(self.doc)
        del raw["远端段mm"]
        raw.update(
            作用段mm=[-10.0, -1.0], 轨迹=[knot(t, [0] * 3, [1, 0, 0], a, b, [0, 1, 9]) for t in [1, 17]]
        )
        q = Plan(raw)
        ref = self.u @ a[:3, :3].T + a[:3, 3]
        true = self.u @ b[:3, :3].T + b[:3, 3]
        np.testing.assert_allclose(ref + q.shift(9.0, ref)[0], true, atol=1.0e-9)

    def test_modes(self):
        for m in ["球面", "径向", "轴向"]:
            p = Plan(example(m)["配方"])
            d, k = p.shift(self.t, np.array([[500.0, 0.0, 146.0]]))
            self.assertEqual(k[0], m != "球面")

    def test_far(self):
        p = self.plan
        u = np.array([[9.0, 0.0, -400.0], [-300.0, 7.0, -600.0]])
        x = p.shift(self.t, u)[0]
        np.testing.assert_allclose(x[0], x[1])

    def test_scale(self):
        for gain in [0.0, 0.1, 0.95, 2.0]:
            a = Plan(dict(self.doc, 幅度=gain))
            np.testing.assert_allclose(
                a.shift(self.t, self.u)[0], self.plan.shift(self.t, self.u)[0] * gain
            )

    def test_reverse(self):
        p = Plan(dict(self.doc, 作用段mm=[192.0, 60.0]))
        d, k = p.shift(self.t, self.u)
        self.assertEqual(k.tolist(), [False, False, True, False])

    def test_member(self):
        for change in [
            dict(成员=[]),
            dict(成员=["a", "a"]),
            dict(邻件=self.plan.targets),
            dict(自查=["a"]),
            dict(守点={"a": [0]}),
        ]:
            with self.assertRaises(ValueError):
                Plan(dict(self.doc, **change))

    def test_time(self):
        for t in [4.5, 19.0, 8.241, 8.0625, 14.0]:
            with self.assertRaises(ValueError):
                Plan(self.row(时刻=t))
        for t in [0.5, 18.0]:
            with self.assertRaises(ValueError):
                self.plan.sample(t)

    def test_intervals(self):
        for use in [
            dict(时段=[[1, 17, 2]]),
            dict(作用段mm=[10, 10]),
            dict(远端段mm=[0, 0.001]),
            dict(方式="未知"),
            dict(限移mm=0),
            dict(幅度=np.inf),
        ]:
            with self.assertRaises(ValueError):
                Plan(dict(self.doc, **use))

    def test_rotate(self):
        for r in [np.diag([-1, 1, 1]), np.zeros((3, 3)), np.diag([1.0, 2.0, 1.0]), np.eye(2)]:
            with self.assertRaises(ValueError):
                Plan(self.row(转动=r.tolist()))

    def test_nonrigid(self):
        for m in [np.zeros((4, 4)), np.diag([1.0, -1.0, 1.0, 1.0]), np.eye(3)]:
            with self.assertRaises(ValueError):
                knot(1, [0] * 3, [1, 0, 0], m, self.eye, [0] * 3)

    def test_axis(self):
        for v in [[-1.0, 0.0, 0.0], [0.0, 0.0, 0.0], [np.nan, 0.0, 0.0]]:
            with self.assertRaises(ValueError):
                Plan(self.row(轴向=v))

    def test_finite(self):
        for u in [np.empty((0, 3)), np.ones((4, 2)), np.array([[0.0, np.inf, 5.0]])]:
            with self.assertRaises(ValueError):
                self.plan.shift(1.0, u)

    def test_protected_change(self):
        u = np.eye(3)
        p = Plan(dict(self.doc, 守点={self.plan.targets[0]: [1]}))
        v = u.copy()
        v[1, 0] += 1.0e-9
        with self.assertRaisesRegex(ValueError, "保护点"):
            p.validate(p.targets[0], u, np.array([[0, 1, 2]]), v, np.zeros(3, bool))

    def test_turnover(self):
        u = np.eye(3)
        p = Plan(dict(self.doc, 守点={}))
        with self.assertRaisesRegex(ValueError, "反转"):
            p.validate(p.targets[0], u, np.array([[0, 1, 2]]), u[::-1], np.zeros(3, bool))

    def test_independent_sample(self):
        v = self.plan.sample(1.0)
        v[:] = 0.0
        self.assertGreater(np.linalg.norm(self.plan.sample(1.0)), 100.0)
        self.assertEqual(self.plan.digest, Plan(deepcopy(self.doc)).digest)

    def test_zero_endpoint(self):
        p = self.plan
        for t in (1.0, 17.0):
            d, _ = p.shift(t, self.u)
            self.assertEqual(float(np.max(abs(d))), 0.0)


class Elastic(unittest.TestCase):
    def setUp(self):
        from morpheion_agentkit.sway import Motion
        from morpheion_agentkit.sway_case import example, track

        self.raw = example()["配方"]
        self.make = Motion
        self.model = Motion(self.raw)
        self.matrices = track(self.model.times)
        self.spec, self.summary = self.model.expand(self.matrices, 24.0)

    def invalid(self, **kw):
        with self.assertRaises(ValueError):
            self.make(dict(self.raw, 柔摆=dict(self.raw["柔摆"], **kw)))

    def test_motions(self):
        self.assertEqual(len(self.model.times), 65)
        self.assertEqual(self.summary["采样Hz"], 48.0)
        self.assertEqual(self.summary["信号数"], 65)
        self.assertTrue(self.summary["首尾回零"])
        self.assertEqual(len(Plan(self.spec).times), 71)

    def test_frame(self):
        p = Plan(self.spec)
        for j, t in enumerate(self.model.times):
            x = self.matrices[j]
            s = p.sample(t)
            np.testing.assert_allclose(s[0], x[:3, :3] @ self.model.anchor + x[:3, 3])
            np.testing.assert_allclose(s[1], x[:3, :3] @ self.model.axis)
            np.testing.assert_array_equal(s[4:], np.zeros((3, 3)))

    def test_protection(self):
        p = Plan(self.spec)
        for t in self.model.times:
            x = p.sample(t)
            u, w = p.shift(t, x[[0]])
            self.assertTrue(w.all() and not u.any())

    def test_buffer(self):
        self.assertGreater(self.summary["缓冲前帧峰差mm"], self.summary["缓冲后帧峰差mm"])
        self.assertGreater(self.summary["控制峰移mm"], 15)
        self.assertLessEqual(self.summary["控制峰移mm"], 38)

    def test_zero(self):
        s, a = self.model.expand(np.repeat(np.eye(4)[None], 65, axis=0), 24.0)
        self.assertEqual(a["控制峰移mm"], 0.0)
        self.assertFalse(Plan(s).data[:, 3:].any())

    def test_translation(self):
        p = Plan(self.spec)
        a = self.matrices.copy()
        a[:, :3, 3] += [11.0, -7.0, 28.0]
        s, _ = self.model.expand(a, 24.0)
        np.testing.assert_allclose(p.data[:, 3:], Plan(s).data[:, 3:], atol=1.0e-8)

    def test_off(self):
        raw = dict(self.raw["柔摆"])
        raw.pop("缓冲阻尼比")
        raw.pop("缓冲Hz")
        spec, r = self.make(dict(self.raw, 柔摆=raw)).expand(self.matrices, 24.0)
        self.assertEqual(r["缓冲前帧峰差mm"], r["缓冲后帧峰差mm"])
        self.assertTrue(r["首尾回零"])

    def test_missing(self):
        with self.assertRaises(ValueError):
            self.model.expand(self.matrices[:-1], 24.0)
        with self.assertRaises(ValueError):
            self.make(dict(self.raw, 轨迹=[]))
        with self.assertRaises(ValueError):
            self.make(dict(self.raw, 时段=[[1, 33, 1]]))

    def test_sensor(self):
        self.invalid(静梢mm=[0, 0, 158])
        self.invalid(静轴=[0.0, 0.0, 0.0])
        self.invalid(骨架="")
        self.invalid(收束帧=17)
        self.invalid(频率Hz=-1.0)
        self.invalid(响应倍数=0.0)
        self.invalid(限幅mm=np.nan)
        self.invalid(缓冲Hz=0.0)

    def test_bad_source(self):
        a = self.matrices.copy()
        a[3, 0] *= 2
        with self.assertRaises(ValueError):
            self.model.expand(a, 24.0)
        with self.assertRaises(ValueError):
            self.model.expand(self.matrices, 1.0)

    def test_limit(self):
        f = dict(self.raw["柔摆"], 响应倍数=5.0, 限幅mm=2.0, 缓冲阻尼比=0.01)
        raw = self.make(dict(self.raw, 柔摆=f))
        _, v = raw.expand(self.matrices, 24.0)
        self.assertAlmostEqual(v["控制峰移mm"], 2.0, places=6)


def run():
    u = unittest.TextTestRunner(verbosity=0).run(
        unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(t) for t in (Cases, Elastic))
    )
    if not u.wasSuccessful():
        raise ValueError("转移测试失败")
    return dict(转移自测=u.testsRun)
