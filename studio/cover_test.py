"""Exact rectangular counterexamples and a separate Möller–Trumbore oracle."""

import unittest

import numpy as np

from morpheion_agentkit.photo_recipe import lens, matrix
from morpheion_agentkit.photo_cover import _chunks, measure
from cover_cli import example, square


def brute(view, groups, w, h):
    camera = lens(view)
    m = matrix(camera, 1.0)
    tx, ty, v = m[:3, :3].T
    eye = m[:3, 3]
    i, j = np.meshgrid(np.arange(w), np.arange(h))
    x = ((i.ravel() + 0.5) / w - 0.5) * camera["画宽mm"]
    y = (0.5 - (j.ravel() + 0.5) / h) * camera["画宽mm"] * (camera["尺寸"][1] / camera["尺寸"][0])
    offsets = x[:, None] * tx + y[:, None] * ty
    rays = offsets - camera["视距mm"] * v
    starts = eye[None, :]
    if camera["镜头"] == "正交":
        rays = np.repeat(-v[None, :], w * h, axis=0)
        starts = eye + offsets
    found = {}
    for name, meshes in groups.items():
        z = np.full(w * h, np.inf)
        for points, faces in meshes:
            for a, b, c in np.array(points)[faces]:
                u = b - a
                v0 = c - a
                p = np.cross(rays, v0)
                det = p @ u
                s = starts - a
                t = np.cross(s, u)
                with np.errstate(divide="ignore", invalid="ignore"):
                    beta = (s * p).sum(1) / det
                    gamma = (rays * t).sum(1) / det
                    d = (t @ v0) / det
                valid = (det != 0) & (beta >= 0) & (gamma >= 0) & (beta + gamma <= 1) & (d > 0)
                z = np.minimum(z, np.where(valid, d, np.inf))
        found[name] = z
    return found


class Sight(unittest.TestCase):
    def setUp(self):
        self.doc = example()
        self.view = self.doc["机位"]
        self.group = self.doc["分组"]

    def read(self, g=None, **kw):
        return measure(self.group if g is None else g, self.view, long_side=400, **kw)

    def test_rectangles(self):
        row = self.read()
        self.assertEqual(row["总覆盖格"], 320 * 300)
        self.assertEqual(row["并列格"], 40 * 260)
        key = row["分组"]["底板"]
        self.assertEqual(key["被挡格"], 96000)
        self.assertEqual(key["多组并挡格"], 40 * 260)
        self.assertEqual(
            key["首遮者"], {"左片": 140 * 300 - 30 * 40, "右片": 140 * 300 - 30 * 40, "窗格": 4000}
        )
        self.assertEqual(key["投影框"], [40, 50, 359, 349])
        self.assertIsNone(key["前景框"])
        self.assertEqual(row["分组"]["窗格"]["独占前景率"], 1.0)

    def test_shared_border(self):
        g = dict(甲=[square(-90, 0, -50, 50, 1)], 乙=[square(0, 90, -50, 50, 1)])
        x = measure(g, self.view, long_side=101)
        self.assertEqual(x["并列格"], 51)
        self.assertEqual(x["总覆盖格"], 91 * 51)

    def test_loops(self):
        old = self.read()
        g = {
            k: [(x, [tri[::-1] for tri in f]) for x, f in m] for k, m in reversed(list(self.group.items()))
        }
        self.assertEqual(old, self.read(g))

    def test_stack(self):
        g = {"甲": [square(-50, 50, -50, 50, y) for y in [-1, 3]], "乙": [square(-50, 50, -50, 50, 0)]}
        self.assertEqual(self.read(g)["分组"]["甲"]["独占前景格"], 200 * 200)

    def test_miss(self):
        g = dict(self.group, 无=[square(100, 160, 0, 45, 0)])
        x = self.read(g)["分组"]["无"]
        self.assertIsNone(x["独占前景率"])
        self.assertTrue(x["出框顶点"])
        self.assertEqual(x["投影格"], 0)

    def test_clipping(self):
        for s in ((2, 3), (51, 12), (1, 25, 97), [0.0, 20.0]):
            with self.assertRaises(ValueError):
                self.read(clip_mm=s)

    def test_tolerance(self):
        g = dict(同层=[square(-80, 80, -80, 80, 0.004)], 底层=[square(-80, 80, -80, 80, 0.008)])
        self.assertEqual(self.read(g)["并列格"], 0)
        self.assertEqual(self.read(g, tolerance=0.005)["并列格"], 320**2)

    def test_zero_area(self):
        g = dict(self.group, 线=[square(3, 3, 0, 100, 1)])
        self.assertEqual(self.read(g)["分组"]["线"]["投影格"], 0)

    def test_chunk(self):
        x = np.array([2, 9, 30, 5])
        a, b = [np.concatenate(q) for q in zip(*_chunks(x, 5), strict=True)]
        np.testing.assert_equal(a, np.repeat(np.arange(4), x))
        np.testing.assert_equal(b, np.concatenate([np.arange(n) for n in x]))

    def test_bounds(self):
        for g in (
            {},
            {"A": []},
            {"A": self.group["底板"], "B": []},
            dict(self.group, 坏=[([[1, 2, 3]], [[0, 1, 2]])]),
            dict(self.group, 坏=[square(float("nan"), 2, 2, 3, 0)]),
        ):
            with self.assertRaises(ValueError):
                self.read(g)
        for k in (12, 512.5, 4096, True):
            with self.assertRaises(ValueError):
                measure(self.group, self.view, long_side=k)

    def test_projection(self):
        rng = np.random.default_rng(25103)
        for k in ("正交", "透视"):
            for i in range(6):
                view = dict(
                    self.view,
                    镜头=k,
                    角度=[36.5 * i, 11.0 + i],
                    转屏度=i * 27.7,
                    尺寸=[500, 312],
                    视距mm=332.0,
                )
                g = {
                    str(j): [(rng.uniform(-119, 119, (15, 3)), np.arange(15).reshape(-1, 3))]
                    for j in range(4)
                }
                r = measure(g, view, long_side=83, tolerance=1.0e-8)
                ref = brute(view, g, *r["网格"])
                depth = np.min(list(ref.values()), axis=0)
                for n, expected in ref.items():
                    line = r["分组"][n]
                    self.assertEqual(line["投影格"], int(np.isfinite(expected).sum()))
                    self.assertEqual(
                        line["独占前景格"], int((np.isfinite(expected) & (expected == depth)).sum())
                    )


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Sight)
    )
    if not result.wasSuccessful():
        raise ValueError("遮挡测试未通过")
    return dict(遮挡自测项=result.testsRun)
