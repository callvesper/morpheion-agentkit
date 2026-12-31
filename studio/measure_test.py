"""Independent simplex enumeration, contour identity, proportions and fail-closed inputs."""

import unittest
import numpy as np
from itertools import combinations

from morpheion_agentkit.clearance import Tree, pairs, measure, barycentric
from morpheion_agentkit.measures import Landmarks, validate
from morpheion_agentkit.sections import fit_section_axes, section, solid
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.function_mesh import unpack
from measure_accept import example


def sample(doc):
    parts = {}
    for item in doc["部件"]:
        _, p, f = unpack(item["形体"]["函数面"])
        parts[item["名称"]] = dict(
            v=p,
            f=np.vstack([f[:, [1, 2, 3]], f[:, [1, 3, 4]]]),
            groups=item["面组"],
            owner=np.tile(np.arange(len(f)), 2),
        )
    return parts


def enumerate_distance(a, b):
    # A separate convex reference. The nearest point is on the Minkowski
    # difference hull. Enumerate all 1-4 vertex simplexes in 3D.
    corners = (a[:, None, :] - b[None, :, :]).reshape(-1, 3)
    best = np.inf
    for n in range(1, 5):
        for ids in combinations(range(len(corners)), n):
            base = corners[ids[0]]
            field = corners[list(ids[1:])] - base
            w = np.linalg.lstsq(field.T, -base, rcond=None)[0]
            if np.all(w >= -1.0e-10) and w.sum() <= 1.0 + 1.0e-10:
                best = min(best, np.linalg.norm(w @ field + base))
    return best


class Distance(unittest.TestCase):
    def test_crossing_edges(self):
        a = np.array([[[-2.0, 0, 0], [2, 0, 0], [0, 0, -3.0]]])
        b = np.array([[[0, -2.0, 1], [0, 2, 1], [0, 0, 2.0]]])
        result = measure(Tree(a), Tree(b))
        self.assertEqual(result["方式"], "边到边")
        self.assertEqual(result["间距mm"], 1.0)
        for value in (1.0, 1.1, 2.0):
            self.assertAlmostEqual(measure(Tree(a), Tree(b - [0, 0, value]))["间距mm"], 0.0)
        self.assertAlmostEqual(measure(Tree(a), Tree(a))["间距mm"], 0.0)
        with self.assertRaises(ValueError):
            Tree(a * 0)

    def test_hull(self):
        rng = np.random.default_rng(548)
        a = rng.normal(size=(48, 3, 3))
        b = rng.normal(size=a.shape)
        b[:20] += np.arange(20)[:, None, None] * 0.4
        flat = np.array([[-1.0, -1.0, 0], [1, -1.0, 0], [0, 1.0, 0]])
        tip = np.array([[0.0, 0.0, 1.0], [-0.5, 0.0, 2.0], [0.5, 0.0, 2.0]])
        a = np.concatenate([a, [flat, tip]])
        b = np.concatenate([b, [tip, flat]])
        q, p1, p2, k = pairs(a, b)
        for i, (u, v) in enumerate(zip(a, b)):
            self.assertAlmostEqual(enumerate_distance(u, v), q[i] ** 0.5, places=9)
            for point, triangle in ((p1[i], u), (p2[i], v)):
                w = np.array(barycentric(triangle, point))
                self.assertGreaterEqual(w.min(), -1.0e-10)
                np.testing.assert_allclose(w @ triangle, point, atol=1.0e-10)
        self.assertEqual(set(k), {0, 1, 2, 3})

    def test_full_vs_tree(self):
        rng = np.random.default_rng(107)
        for n, m in ((1, 7), (4, 6), (9, 17), (16, 31), (45, 113), (107, 159)):
            a = rng.normal(size=(n, 3, 3)) * 0.3 + rng.normal(size=(n, 1, 3))
            b = rng.normal(size=(m, 3, 3)) * 0.3 + rng.normal(size=(m, 1, 3)) + [0, 0, 6]
            x = np.repeat(a, m, axis=0)
            y = np.tile(b, (n, 1, 1))
            goal = pairs(x, y)[0].min() ** 0.5
            for left, right in ((a, b), (b, a), (a + 1.0e4, b + 1.0e4)):
                self.assertAlmostEqual(measure(Tree(left), Tree(right))["间距mm"], goal, places=9)

    def test_parallel(self):
        a = np.array([[[0.0, 0, 0], [8, 0, 0], [4.0, 2, 0]]])
        for eps in (0.0, 1.0e-14, 1.0e-7, 0.1):
            b = np.array([[[3, eps, 0.03], [10, 1.0, 0.03], [10, 4.0, 0.03]]])
            self.assertAlmostEqual(measure(Tree(a), Tree(b))["间距mm"], 0.03)


class Gauge(unittest.TestCase):
    def test_section_axes(self):
        y = np.array([7, 5, 2, 0])
        ring = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, 0]])
        lines = [ring * (1 + i / 4) + [2 + i, 1 - 2 * i] for i in y]
        axes = fit_section_axes(y, lines)
        np.testing.assert_allclose(axes.T @ axes, np.eye(3), atol=1e-12)
        np.testing.assert_allclose(axes[:, 1], np.array([1, 1, -2]) / np.sqrt(6))
        self.assertAlmostEqual(np.linalg.det(axes), 1)
        flat = fit_section_axes(y[::-1], lines[::-1], planar=True)
        np.testing.assert_allclose(flat[:, 1], np.array([1, 1, 0]) / np.sqrt(2))
        for stations, cuts in ((y, lines[:-1]), ([0, 0, 1, 2], lines), (y, [[], *lines[1:]])):
            with self.assertRaises(ValueError):
                fit_section_axes(stations, cuts)

    def setUp(self):
        self.doc, self.spec, _ = example()
        self.parts = sample(self.doc)
        self.p = self.parts["甲"]["v"]
        self.f = self.parts["甲"]["f"]

    def test_static(self):
        r, errors = Landmarks(self.spec, self.parts).read(True)
        self.assertFalse(errors)
        self.assertEqual(r["比例"]["长比距"], 0.5)
        self.assertEqual(r["贴合"]["间隙"]["间距mm"], 3.0)
        self.assertEqual(r["夹角度"]["方角"], 90.0)
        self.assertEqual(r["围量"]["中截"]["周长mm"], 8.0)
        self.assertEqual(r["体量"]["乙"]["体积mm3"], 8.0)
        self.assertEqual(r["标志"]["上缘"]["位置mm"][2], 1.0)

    def test_solid(self):
        p, f = self.p, self.f
        z = solid(p * [2, 3, 4] + [300, -404, 208], f)
        self.assertAlmostEqual(z["体积mm3"], 192.0)
        np.testing.assert_allclose(z["质心mm"], [300, -404, 208])
        for a, b in (
            (p, f[1:]),
            (p, f[:, ::-1]),
            (p, np.vstack([f, f])),
            (np.vstack([p, p + [9, 9, 9]]), np.vstack([f, f + 8])),
        ):
            with self.assertRaises(ValueError):
                solid(a, b)

    def test_section(self):
        p, f = self.p, self.f
        r = section(p, f, [0, 0, 0], [1, 1, 0], [0, 0, 1])
        self.assertAlmostEqual(r["面积mm2"], 4 * 2**0.5)
        self.assertAlmostEqual(r["周长mm"], 4 * (1 + 2**0.5))
        for a, b in [(p, f[:-2]), (np.vstack([p, p + [7, 0, 0]]), np.vstack([f, f + 8]))]:
            with self.assertRaises(ValueError):
                section(a, b, [0, 0, 0], [0, 0, 1], [1, 0, 0])
        for y in (1.0, 3.0):
            with self.assertRaises(ValueError):
                section(p, f, [0, 0, y], [0, 0, 1], [1, 0, 0])
        with self.assertRaises(ValueError):
            section(p, f, [0, 0, 0], [0, 0, 1], [0, 0, 2])

    def test_bad(self):
        for extra in (
            dict(标志=dict(甲=dict(选区="方块", 点=8))),
            dict(量距={"甲": {"两点": ["甲左", "不存在"]}}),
            dict(标志={"坏": {"选区": "邻块", "点集": [1, 1]}}),
            dict(比例={"坏": {"两距": ["长度", "长度"]}}),
            dict(贴合={"坏": {"双方": ["端面", "方块"]}}),
        ):
            with self.assertRaises(ValueError):
                Landmarks(dict(self.spec, **extra), self.parts).read()
        for extra in (dict(来源="other"), dict(姿势=["错误"]), dict(意外=[])):
            with self.assertRaises(ValueError):
                validate(dict(self.spec, **extra), stamp(self.doc), ["静止"])


class Seats(unittest.TestCase):
    def test_move(self):
        from morpheion_agentkit.seating import seat
        from measure_accept import socket

        doc, program, r = socket()
        a, b, c = seat(doc, program, r)
        self.assertEqual((a, b, c), seat(doc, program, r))
        src, dst = sample(doc), sample(a)
        self.assertEqual(b["来源"], stamp(a))
        np.testing.assert_array_equal(src["滑块"]["v"][:4], dst["滑块"]["v"][:4])
        np.testing.assert_array_equal(src["座"]["v"], dst["座"]["v"])
        np.testing.assert_allclose(dst["滑块"]["v"][4:, 0], 3.84, atol=1.0e-6)

    def test_deny(self):
        from morpheion_agentkit.seating import seat
        from measure_accept import socket

        doc, program, r = socket()
        rule = r["操作"][0]
        for opt in (
            dict(方向=[0.0, 1.0, 0.0]),
            dict(保护=[5]),
            dict(保护面组=["端面"]),
            dict(限移mm=1.0),
            dict(响应=["坏"]),
            dict(目标件="滑块"),
            dict(目标面组=["不存在"]),
            dict(权重=[[1, 8, 0.2]]),
        ):
            with self.assertRaises(ValueError):
                seat(doc, program, dict(r, 操作=[dict(rule, **opt)]))
        with self.assertRaises(ValueError):
            seat(doc, program, dict(r, 来源=stamp(program)))
        with self.assertRaises(ValueError):
            seat(doc, program, dict(r, 操作=[rule, rule]))


def run():
    suite = unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__))
    result = unittest.TextTestRunner(verbosity=0).run(suite)
    if not result.wasSuccessful():
        raise ValueError("量体自测失败")
    return dict(量体用例=result.testsRun)


if __name__ == "__main__":
    unittest.main()
