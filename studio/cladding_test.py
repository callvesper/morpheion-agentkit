"""Source indexing, winding and correspondence without Blender."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.cladding import Plan
from morpheion_agentkit.cladding_case import cover, example
from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.hem_case import pattern


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Cloth(pattern())
        cls.f = cls.c.faces
        cls.uv = cls.c.uv.reshape(-1, 2)
        cls.lens = np.ones(len(cls.f), dtype="i") * 4

    def setUp(self):
        self.p = example()["配方"]

    def plan(self, **kw):
        return Plan(dict(self.p, **kw)).select(self.lens, self.f.ravel(), self.uv, cloth=self.c)

    def bad(self, **kwargs):
        with self.assertRaises(ValueError):
            self.plan(**kwargs)

    def test_clock(self):
        self.assertEqual(len(self.plan().times), 35)
        self.assertIn(8.75, self.plan().times)

    def test_pair(self):
        a = self.plan()
        self.assertEqual(len(a.source), self.c.n)
        np.testing.assert_array_equal(a.source[a.faces.reshape(-1, 4)], self.c.q)
        np.testing.assert_array_equal(a.paired, a.source + self.c.n)

    def test_inverse(self):
        a = self.plan()
        b = self.plan(方式="外面")
        np.testing.assert_array_equal(a.source, b.paired)
        np.testing.assert_array_equal(b.source, a.paired)
        np.testing.assert_array_equal(a.coordinates, b.coordinates)
        np.testing.assert_array_equal(a.faces, b.faces)

    def test_distance(self):
        a = self.plan()
        b = self.plan(方式="外面", 离面mm=0.45)
        d = b.place(self.c.skin) - a.place(self.c.skin)
        np.testing.assert_allclose(
            np.linalg.norm(d, axis=1), 0.45 + self.p["离面mm"] + self.c.thickness, atol=2.0e-9
        )

    def test_shift(self):
        delta = np.array([18.7, -44.0, 317.9])
        a = self.plan(方式="外面")
        np.testing.assert_allclose(a.place(self.c.skin) + delta, a.place(self.c.skin + delta), atol=2.0e-9)

    def test_disjoint(self):
        q = self.plan(面段=[[2, 11], [87, 101]])
        np.testing.assert_array_equal(q.source[q.faces], self.c.q[np.r_[2:11, 87:101]].ravel())
        self.assertEqual(len(q.ids), 23)

    def test_normal(self):
        s = self.plan(方式="法线", 面段=[[0, 3]])
        n = np.zeros_like(self.c.skin)
        n[:, 2] = 0.468
        moved = s.place(self.c.skin, n) - self.c.skin[s.source]
        np.testing.assert_allclose(moved[:, 2], s.offset)
        with self.assertRaises(ValueError):
            s.place(self.c.skin)

    def test_plane(self):
        s = self.plan(方式="内面", 面段=[[0, 47]])
        x = self.c.skin.copy()
        x[s.paired] = x[s.source]
        with self.assertRaises(ValueError):
            s.place(x)

    def test_polygon(self):
        p = Plan(dict(self.p, 方式="法线"))
        p.select([3, 4], np.array([0, 1, 2, 2, 1, 3, 4]), np.zeros((7, 2)))
        np.testing.assert_array_equal(p.counts, [3, 4])
        np.testing.assert_array_equal(p.source[p.faces], [0, 1, 2, 2, 1, 3, 4])

    def test_mixed(self):
        q = Plan(dict(self.p, 方式="法线"))
        for counts, ids in [
            ([4], [1, 1, 3, 4]),
            ([3], [0, 1]),
            ([5], [0, 1, 2, 3, 4]),
            ([3, 3], [0, 1, 2, 2, 0, 1]),
        ]:
            with self.assertRaises(ValueError):
                q.select(counts, ids, np.zeros((len(ids), 2)))

    def test_settings(self):
        self.bad(名称="")
        self.bad(方式="相机")
        self.bad(离面mm=-1)
        self.bad(离面mm=0)
        self.bad(离面mm=float("nan"))
        self.bad(原坐标="  ")

    def test_cloth(self):
        self.bad(材料=dict(样式="金属"))
        self.bad(材料=dict(样式="织物", UV="越位"))
        self.bad(材料=dict(样式="轻纱", 纹路={"强度": 1}))
        self.bad(材料=dict(样式="轻纱", 色层=[{}]))

    def test_sheer(self):
        v = Plan(cover()["配方"])
        self.assertEqual(v.material["透光"]["类型"], "纱")
        self.assertEqual(v.material["UV"], "覆层坐标")

    def test_nearby(self):
        self.bad(邻件=["甲", "甲"])
        self.bad(邻件="甲")
        self.bad(邻件=[""])
        self.bad(邻件=[str(i) for i in range(65)])

    def test_stable(self):
        a = deepcopy(self.p)
        p = self.plan()
        self.assertEqual(a, self.p)
        self.assertEqual(p.digest, self.plan().digest)
        self.assertNotEqual(p.digest, self.plan(离面mm=1.79).digest)

    def test_halfopen(self):
        for rows in [
            [],
            [0, 3],
            [[1, 2], [1, 5]],
            [[10, 13], [9, 11]],
            [[0, True]],
            [[1, 1]],
            [[0, len(self.c.q) + 1]],
            [[-1, 1]],
        ]:
            with self.subTest(rows=rows):
                self.bad(面段=rows)

    def test_pair_only(self):
        single = Cloth(pattern(0.0))
        with self.assertRaises(ValueError):
            Plan(self.p).select(self.lens, self.f.ravel(), self.uv, cloth=single)
        with self.assertRaises(ValueError):
            Plan(self.p).select(self.lens, self.f.ravel(), self.uv)

    def test_uv(self):
        p = self.plan()
        with self.assertRaises(ValueError):
            p.select(self.lens, self.f.ravel(), self.uv[:-1], cloth=self.c)
        self.assertEqual(self.plan(原坐标="甲").uv, "甲")


def run():
    r = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    if not r.wasSuccessful():
        raise ValueError("覆层测试失败")
    return dict(覆层自测=r.testsRun)
