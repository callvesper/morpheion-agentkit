"""Rigid fits, per-group scope and explicit failures."""

import unittest

import numpy as np

from morpheion_agentkit.cohort import Group, Roster, fit, solve
from morpheion_agentkit.cohort_case import example
from morpheion_agentkit.flow_grid import apply
from morpheion_agentkit.orn_mount import hinge


class TestCohort(unittest.TestCase):
    def setUp(self):
        self.p = np.array(
            [[1.0, 0.0, 20.0], [5.0, 7.0, 15.0], [12.0, 3.0, -11.0], [0.0, 12.0, -2.0], [8.0, 19.0, 1.0]]
        )
        self.m = hinge(np.array([0.4, 7.0, 10.0]), [1.0, 4.0, -3.0], 53.0)
        self.m[:3, 3] += [3.0, 5.0, -7.0]

    def test_rigid(self):
        for p in (self.p, self.p[:3]):
            got = fit(p, apply(self.m, p))
            np.testing.assert_allclose(got, self.m, atol=1e-12)

    def test_micro(self):
        m = hinge(np.array([115.0, -20.0, 1360.0]), [-1.0, 0.2, 0.06], 0.025)
        got = fit(self.p, apply(m, self.p))
        np.testing.assert_allclose(got, m, atol=1e-11)
        self.assertGreater(np.linalg.norm(got[:3, :3] - np.eye(3)), 0.0005)

    def test_partial(self):
        q = apply(self.m, self.p)
        q[0] += [0.02, 0.01, -0.04]
        result = fit(self.p, q)
        self.assertLess(
            np.linalg.norm(apply(result, self.p) - q), np.linalg.norm(apply(self.m, self.p) - q)
        )
        self.assertAlmostEqual(np.linalg.det(result), 1.0)

    def test_reflection(self):
        mirror = self.p * [-1.0, 1.0, 1.0]
        got = fit(self.p, mirror)
        self.assertAlmostEqual(np.linalg.det(got), 1.0)
        self.assertGreater(np.linalg.norm(apply(got, self.p) - mirror), 0.5)

    def test_translation(self):
        offset = self.p + np.array([1200.0, 580.0, 106.0])
        m = fit(self.p, offset)
        np.testing.assert_allclose(m[:3, :3], np.eye(3), atol=1e-12)
        np.testing.assert_allclose(apply(m, self.p), offset)

    def test_degenerate(self):
        for data in (np.zeros((3, 3)), np.arange(12).reshape(4, 3), [[1.0], [2.0]], [[np.nan] * 3] * 4):
            with self.assertRaises(ValueError):
                fit(data, data)

    def test_bad_sizes(self):
        with self.assertRaises(ValueError):
            fit(self.p, self.p[:-1])

    def test_band(self):
        g = Group(example()["组"][0])
        self.assertEqual(len(g.times), 17)
        self.assertEqual(g.members, ["转门", "铭牌", "引导轴"])
        self.assertEqual(g.rig, "摆轴")

    def test_bad_group(self):
        for fields in [
            dict(参照=[]),
            dict(随行=[]),
            dict(参照=["铭牌"]),
            dict(参照=["摆轴"]),
            dict(角限度=179.0),
            dict(时段=[[1, 3, 1]]),
            dict(时段=[[2, 2, 8]]),
            dict(未知=0),
        ]:
            doc = example()
            doc["组"][0].update(fields)
            with self.assertRaises(ValueError):
                Roster(doc)

    def test_range(self):
        doc = example()
        doc["组"].append(dict(doc["组"][0], 名称="乙", 参照=["二门"], 随行=["扣"], 时段=[[1, 2, 2]]))
        plan = Roster(doc)
        self.assertEqual([len(plan.at[t]) for t in [1.0, 1.125, 1.5, 2.125]], [2, 1, 2, 1])
        doc["组"][-1]["随行"] = ["转门"]
        with self.assertRaises(ValueError):
            Roster(doc)

    def test_limit(self):
        g = Group(example()["组"][0])
        a = np.eye(4)
        with self.assertRaises(ValueError):
            solve(self.p, self.p, a, a, self.m, 0.5, self.p, g)
        with self.assertRaises(ValueError):
            solve(self.p, self.p, a, a, a, 0.5, self.p * 3.0, g)

    def test_timing(self):
        g = Group(example()["组"][0])
        a = np.eye(4)
        m = hinge(np.zeros(3), [1.0, 2.0, 3.0], 0.024)
        fitting, value = solve(self.p, self.p, a, a, m, 0.6, self.p, g)
        np.testing.assert_allclose(fitting, m, atol=1e-10)
        self.assertLess(value["拟合峰差mm"], 1e-10)


def run():
    v = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestCohort)
    )
    if not v.wasSuccessful():
        raise ValueError("同移自测失败")
    return dict(同移测试=v.testsRun)
