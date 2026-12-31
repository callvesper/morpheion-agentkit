"""Time selection, oriented transport and coverage contracts without bpy."""

import unittest

import numpy as np

from morpheion_agentkit.flow_grid import apply
from morpheion_agentkit.interpose import Recipe, Rule, geometry, maximum, reduce_samples, rigid
from morpheion_agentkit.interpose_case import example
from morpheion_agentkit.orn_mount import hinge


class TestInfill(unittest.TestCase):
    def test_complete(self):
        d = Recipe(example())
        self.assertEqual(set(d.rules), {"转板", "盖布"})
        self.assertEqual(set(d.schedule), {1, 2})
        self.assertEqual(sum(len(t) for r in d.rules.values() for t in r.period.values()), 20)

    def test_half(self):
        rule = Rule(dict(example()["补样"][0], 时段=[[-2, 2, 2], [1, 2, 4]]))
        self.assertEqual(rule.period, {-2: [-1.5], -1: [-0.5], 0: [0.5], 1: [1.25, 1.5, 1.75]})

    def test_times(self):
        for t in ([[1, 2, 1]], [[1, 1, 8]], [[1, 4, 3]], [[3, 2, 4]]):
            with self.assertRaises(ValueError):
                Rule(dict(example()["补样"][0], 时段=t))

    def test_aliases(self):
        d = example()
        d["补样"][1]["对象"] = "铰轴"
        with self.assertRaises(ValueError):
            Recipe(d)
        d["补样"][1]["对象"] = "转板"
        with self.assertRaises(ValueError):
            Recipe(d)

    def test_rules(self):
        for fields in [
            dict(骨名=""),
            dict(方式="随动"),
            dict(面距mm=1.0),
            dict(限移mm=0.0),
            dict(保护组=True),
            dict(容差mm=1e10),
            dict(对象="铰轴"),
            dict(承载=""),
            dict(错误参数=True),
        ]:
            with self.assertRaises(ValueError):
                Rule(dict(example()["补样"][0], **fields))

    def test_layers(self):
        for fields in [
            dict(近距mm=25.0),
            dict(近距mm=22.0),
            dict(同移层数=0),
            dict(扩散半径mm=-1.0),
            dict(面距mm=float("nan")),
            dict(骨名="骨"),
        ]:
            with self.assertRaises(ValueError):
                Rule(dict(example()["补样"][1], **fields))

    def test_straight(self):
        times = np.array([0, 0.25, 0.5, 0.625, 0.75, 1.0])
        v = np.arange(24).reshape(8, 3)
        k, e = reduce_samples(times, [v + t * 3 for t in times], 1e-10)
        self.assertFalse(k)
        self.assertLess(e, 1e-10)

    def test_crease(self):
        times = np.arange(9, dtype=float) / 8.0
        v = np.eye(3)
        k, e = reduce_samples(times, [v * (1 - abs(t - 0.5)) for t in times], 1.0e-6)
        self.assertEqual(k, [4])
        self.assertEqual(e, 0.0)

    def test_adaptive(self):
        t = np.linspace(0.0, 1.0, 33)
        y = np.array([np.sin(q * 5.0) * np.eye(3) for q in t])
        sm, err = reduce_samples(t, y, 0.08)
        self.assertTrue(3 <= len(sm) < 15)
        indices = [0, *sm, len(t) - 1]
        expected = np.interp(t, t[indices], y[indices, 0, 0])
        self.assertAlmostEqual(err, float(abs(expected - y[:, 0, 0]).max()))

    def test_unsorted(self):
        with self.assertRaises(ValueError):
            reduce_samples([0.0, 0.5, 0.5], [np.eye(3)] * 3, 0.1)

    def test_motion(self):
        center = np.array([25.0, 3.0, 8.0])
        p = np.array([[4.0, 9.0, -3.0], [30.0, 0.0, 2.0]])
        d = np.array([[1.0, 3.0, -2.0], [0.0, 0.0, 1.0]])
        a, b, c = [hinge(center, [0.0, 0.0, 1.0], x) for x in [-68.0, 54.0, -19.0]]
        x = rigid(apply(a, p), apply(b, p + d), a, b, c, 0.65)
        self.assertLess(maximum(x - apply(c, p + 0.65 * d)), 1e-12)

    def test_cut_corner(self):
        p = np.array([[100.0, 0.0, 0.0]])
        a, b = [hinge(np.zeros(3), [0, 0, 1], deg) for deg in (-60.0, 60.0)]
        chord = 0.5 * (apply(a, p) + apply(b, p))
        x = rigid(apply(a, p), apply(b, p), a, b, np.eye(4), 0.5)
        self.assertAlmostEqual(maximum(chord), 50.0)
        self.assertAlmostEqual(maximum(x), 100.0)

    def test_triangle(self):
        v = np.eye(3)
        f = np.array([[0, 1, 2]])
        self.assertEqual(geometry(v, v * 2, f), [4.0, 4.0])
        for y in [v[::-1], v * 0.001, np.zeros((3, 3))]:
            with self.assertRaises(ValueError):
                geometry(v, y, f)


def run():
    v = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestInfill)
    )
    if not v.wasSuccessful():
        raise ValueError("间帧补样自测失败")
    return dict(补样测试=v.testsRun)
