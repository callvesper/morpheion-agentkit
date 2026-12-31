"""Axis transport, protected regions, shell thickness and deterministic cut checks."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.flare import Plan, Shape, direction, sector
from morpheion_agentkit.flare_case import example, motion, pattern


class Cases(unittest.TestCase):
    def setUp(self):
        self.raw = example()["配方"]
        self.plan = Plan(self.raw)
        self.c = Cloth(pattern(1))
        self.cut = self.plan.cuts[0]
        self.shape = Shape(self.plan, self.cut, self.c, self.c.skin)
        self.ref = self.c.skin.copy()
        self.tip = np.array([122.0, -4.0, -233.0])

    def bad(self, **changes):
        doc = deepcopy(self.raw)
        doc["组"][0].update(changes)
        with self.assertRaises(ValueError):
            Plan(doc)

    def test_range(self):
        self.assertEqual(len(self.plan.times), 41)
        self.assertEqual(self.plan.times[0], 1.0)
        self.assertEqual(self.plan.times[-1], 17.0)
        self.assertIn(6.25, self.plan.times)

    def test_mirror(self):
        self.assertTrue(np.allclose(self.cut.frame.T @ self.cut.frame, np.eye(3)))
        self.assertAlmostEqual(np.linalg.det(self.cut.frame), -np.linalg.det(self.plan.cuts[1].frame))

    def test_immutable(self):
        first = deepcopy(self.raw)
        old = deepcopy(self.ref)
        self.shape.deform(self.ref, self.tip)
        self.assertTrue(np.array_equal(self.ref, old))
        self.assertEqual(first, self.raw)
        self.assertEqual(Plan(first).digest, self.plan.digest)

    def test_strip(self):
        c = Cloth(pattern(-1))
        obj = Shape(self.plan, self.plan.cuts[1], c, c.skin)
        q, _ = obj.deform(c.skin, self.tip * np.array([-1, 1, 1]))
        self.assertGreater(obj.measure(c.skin, c.skin + q)["口沿倍数"], 1.25)

    def test_shell(self):
        d, _ = self.shape.deform(self.ref, self.tip)
        p = self.ref + d
        thick = np.linalg.norm(p[self.c.n :] - p[: self.c.n], axis=1)
        self.assertLess(abs(thick - self.c.thickness).max(), 1.0e-8)
        self.assertGreater(self.shape.measure(self.ref, p)["口沿倍数"], 1.25)

    def test_flutes(self):
        conf = example(False)["配方"]
        g = conf["组"][0]
        for k in ("褶形", "留背度", "内收", "让位", "侧偏mm"):
            del g[k]
        conf["组"] = [g]
        conf["邻件"] = []
        p = Plan(conf)
        ring = np.array([[12.0, 0.0, 200.0], [0.0, -10.0, 230.0], [0.0, 15.0, -12.0]])
        d, angle, held = p.cuts[0].project(ring, None)
        np.testing.assert_allclose(d, [[21, 0, 19], [0, -21, 19], [0, 0, 0]])
        self.assertEqual(angle, 0.0)
        self.assertEqual(held.tolist(), [False, False, True])

    def test_angle(self):
        fold = np.array([122.0, -125.0, -94.0])
        d, a = self.shape.deform(self.ref, fold)
        start, _ = self.shape.deform(self.ref, self.tip)
        self.assertAlmostEqual(a["屈角度"], 90.0)
        j = self.shape.rim[0]
        self.assertLess(np.linalg.norm(d[j]), 0.01)
        self.assertGreater(np.linalg.norm(start[j]), 10.0)

    def test_pose(self):
        m = motion(self.ref, 0.28)
        d, _ = self.shape.deform(self.ref, self.tip)
        v, _ = self.shape.deform(m, motion(self.tip, 0.28))
        np.testing.assert_allclose(motion(self.ref + d, 0.28), m + v, atol=1.0e-7)

    def test_back(self):
        d, _ = self.shape.deform(self.ref, self.tip)
        self.assertTrue(np.all(d[self.shape.mask] == 0))
        self.assertTrue(np.all(d[self.shape.rim[len(self.shape.rim) // 2]] == 0))
        self.assertTrue(np.all(d[: self.c.n][self.c.pin] == 0))

    def test_check_locked(self):
        q = self.ref.copy()
        q[0, 0] += 1.0e-5
        with self.assertRaisesRegex(ValueError, "保护"):
            self.shape.measure(self.ref, q)

    def test_error(self):
        m = self.ref.copy()
        m[-self.c.n - 1, 0] += 7.0
        with self.assertRaisesRegex(ValueError, "拟合误差"):
            self.shape.deform(m, self.tip)

    def test_duplicate(self):
        self.bad(目标=self.plan.targets[1])
        self.bad(目标="中轴")
        self.bad(目标=self.cut.tip)

    def test_missing_axis(self):
        self.bad(正向=[0, 0, -1])
        self.bad(轴向=[0, 0, 0])
        self.bad(镜向=True)
        self.bad(镜向=0)
        self.bad(轴原点mm=[20, 3])
        self.bad(扩径mm=True)

    def test_twist(self):
        self.bad(扩口段mm=[3, 2])
        self.bad(侧偏mm=[50, 0])
        self.bad(内收=[1, 10, 1.2])
        self.bad(留背度=[54, 4])
        self.bad(褶形=dict(self.raw["组"][0]["褶形"], 波数=1.5))
        self.bad(褶形=dict(self.raw["组"][0]["褶形"], 振幅mm=999.0))

    def test_reserved(self):
        self.bad(让位=dict(self.raw["组"][0]["让位"], 渐放段mm=[20, 15]))
        self.bad(让位=dict(self.raw["组"][0]["让位"], 末端扩径比例=-0.1))
        self.bad(让位=dict(self.raw["组"][0]["让位"], 多余=1))

    def test_driver(self):
        self.bad(屈曲=dict(self.raw["组"][0]["屈曲"], 屈角度=[0, 60]))
        p = np.array([[10.0, 8.0, 55.0]])
        for z in (self.cut.hinge, self.cut.hinge - 50):
            with self.assertRaises(ValueError):
                self.cut.project(p, np.array([0.0, 0.0, z]))

    def test_validation(self):
        for item in [
            dict(组=[]),
            dict(组=[{}]),
            dict(组=None),
            dict(邻件=["中轴", "中轴"]),
            dict(时段=[[1, 2, 3]]),
            dict(主伸缩范围=[1.0, 1.8]),
            dict(留键容差mm=4.0),
            dict(限移mm=np.nan),
            dict(附加=[]),
        ]:
            with self.assertRaises(ValueError):
                Plan(dict(self.raw, **item))

    def test_limits(self):
        d, _ = self.shape.deform(self.ref, self.tip)
        self.plan.hi = 1.002
        with self.assertRaisesRegex(ValueError, "主伸缩"):
            self.shape.measure(self.ref, self.ref + d)
        self.plan.limit = 1.0e-3
        with self.assertRaisesRegex(ValueError, "位移"):
            self.shape.measure(self.ref, self.ref + d)

    def test_unmoved(self):
        self.bad(扩长mm=0, 扩径mm=0, 侧偏mm=[0, 0], 褶形=dict(self.raw["组"][0]["褶形"], 振幅mm=0))

    def test_degenerate(self):
        with self.assertRaises(ValueError):
            sector([15.0, 15.0])
        with self.assertRaises(ValueError):
            direction([0.0, 0.0, 0.0])
        with self.assertRaises(ValueError):
            self.cut.project(np.array([[0.0, 0.0, 120.0]]), self.tip)


def run():
    u = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    if not u.wasSuccessful():
        raise ValueError("扩口测试失败")
    return dict(扩口自测=u.testsRun)
