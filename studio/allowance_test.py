"""Synthetic pressure and compact-kernel checks with no Blender dependency."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.allowance import Plan, compress, taper
from morpheion_agentkit.allowance_case import example
from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.hem_case import pattern


class Cases(unittest.TestCase):
    def setUp(self):
        self.doc = example()["配方"]
        self.c = Cloth(pattern())
        self.i = self.c.idx["前片"][16, 13]
        self.k = self.i + self.c.n

    def task(self, **kwargs):
        return Plan(dict(self.doc, **kwargs)).bind(self.c)

    def bad(self, **kwargs):
        with self.assertRaises(ValueError):
            self.task(**kwargs)

    def charged(self, s, contacts):
        for j, t in enumerate(s.times):
            indices, vectors, depths = contacts.get(t, ([], np.empty((0, 3)), []))
            s.charge(j, np.array(indices, dtype=int), np.asarray(vectors), np.asarray(depths))
        return s

    def load(self, **kwargs):
        s = self.task(**kwargs)
        return self.charged(s, {8.5: ([self.i], [[0, -1, 0]], [-2.0])})

    def test_form(self):
        s = self.task()
        self.assertEqual(len(s.times), 37)
        self.assertEqual(s.times[18], 9.0)
        self.assertEqual(s.plan.others, ["旁柱"])

    def test_endpoints(self):
        self.assertEqual(set(self.task().times) - set(np.arange(1.0, 17.25, 0.5)), {8.25, 8.75, 9.25, 9.75})
        self.bad(加密时段=[[0, 3, 4]])
        self.bad(加密时段=[[5, 7, 3]])

    def test_frame_local(self):
        s = self.load(时间半窗帧=0.0)
        d, r, u = s.solve()
        self.assertEqual(int(np.sum(np.max(abs(d), axis=(1, 2)) > 0)), 1)
        self.assertGreater(-np.min(d[:, :, 1]), 3.79)
        self.assertEqual(u["原点距不足时刻数"], 1)
        self.assertEqual(u["原最小点距时刻"], 8.5)

    def test_two_sides(self):
        s = self.load()
        d, r, u = s.solve()
        self.assertTrue(np.array_equal(d[:, : self.c.n], d[:, self.c.n :]))
        self.assertTrue(np.array_equal(r[:, : self.c.n], r[:, self.c.n :]))

    def test_fixed(self):
        s = self.load()
        d, r, u = s.solve()
        self.assertFalse(d[:, ~s.mask].any())
        self.assertEqual(u["保护点数"], 290)
        self.assertTrue(np.all(np.diff(s.free[s.ids[:9, 0]]) >= 0))

    def test_support_cutoff(self):
        s = self.load(留键容差mm=0.0)
        d, r, u = s.solve()
        self.assertFalse(d[abs(s.times - 8.5) > 2.45].any())
        x = np.linalg.norm(self.c.rest - self.c.rest[self.i], axis=1) > s.plan.radius
        self.assertFalse(d[:, : self.c.n][:, x].any())

    def test_time(self):
        s = self.load(留键容差mm=0.0)
        d, _, _ = s.solve()
        center = d[s.times == 8.5, self.i, 1].item()
        self.assertLess(center, d[s.times == 8.0, self.i, 1].item())
        self.assertAlmostEqual(d[s.times == 8.0, self.i, 1].item(), d[s.times == 9.0, self.i, 1].item())
        self.assertFalse(d[:, :, [0, 2]].any())

    def test_formula(self):
        w = taper(np.array([0.0, 0.25, 1.0, 1.25]))
        np.testing.assert_allclose(w, [1.0, 0.75**3, 0.0, 0.0])

    def test_reduce(self):
        a = self.load(留键容差mm=0.0).solve()[0]
        x = a.copy()
        t = self.task().times
        keep, r, e = compress(t, x, 0.06)
        self.assertLess(len(keep), len(t))
        self.assertLessEqual(e, 0.06)
        self.assertLessEqual(float(np.max(np.linalg.norm(a - x, axis=2))), 0.06)

    def test_unresolved(self):
        s = self.task()
        self.charged(s, {1.0: ([self.i, self.k], [[0, -1, 0], [0, 1, 0]], [-1.0, -0.3])})
        with self.assertRaises(ValueError):
            s.solve()

    def test_no_pressure(self):
        with self.assertRaises(ValueError):
            self.charged(self.task(), {}).solve()

    def test_fixed_contact(self):
        with self.assertRaises(ValueError):
            self.charged(self.task(), {8.0: ([0], [[0, 0, 1]], [-3.0])})

    def test_bad_normal(self):
        for row in ([[0, 0, 0]], [[0, 1.1, 0]], [[0, 0, float("nan")]], []):
            with self.assertRaises(ValueError):
                self.task().charge(0, [int(self.i)], row, [-0.7])

    def test_gaps(self):
        self.bad(点距mm=-0.1)
        self.bad(点距mm=True)
        self.bad(预留mm=0.0)
        self.bad(留键容差mm=0.4, 预留mm=0.3)

    def test_list(self):
        self.bad(邻件=["移动球"])
        self.bad(邻件=["邻", "邻"])
        self.bad(邻件="单个")
        self.bad(承载=" ")

    def test_reject_unknown(self):
        self.bad(临时=1)
        self.bad(裁片="无")
        self.bad(时间半窗帧=17.0)
        self.bad(最多推移=0)

    def test_coverage(self):
        self.bad(保护行=1)
        self.bad(过渡行=500)
        self.bad(半径mm=0.0)
        self.bad(主伸缩范围=[1.1, 2.0])

    def test_incomplete(self):
        with self.assertRaises(ValueError):
            self.task().solve()
        with self.assertRaises(ValueError):
            self.task().charge(2, [1], [[0, 0, 1]], [-1.0])
        with self.assertRaises(ValueError):
            self.task().charge(0, [-1], [[0, 0, 1]], [-1.0])

    def test_budget(self):
        with self.assertRaises(ValueError):
            self.load(限移mm=0.1).solve()

    def test_stationary(self):
        p = example(False)["配方"]
        s = Plan(p).bind(Cloth(pattern(0.0)))
        d, r, u = self.charged(s, {1.0: ([self.i], [[1, 0, 0]], [-1.0])}).solve()
        self.assertEqual(d.shape, r.shape)
        self.assertEqual(u["留键"], [1.0])
        with self.assertRaises(ValueError):
            Plan(dict(p, 时间半窗帧=1))
        with self.assertRaises(ValueError):
            Plan(dict(p, 加密时段=[[1, 2, 2]]))

    def test_independent(self):
        a = deepcopy(self.doc)
        p = Plan(a)
        q = Plan(self.doc)
        s = self.load()
        d, _, rec = s.solve()
        e, _, other = s.solve()
        self.assertEqual(p.digest, q.digest)
        self.assertEqual(rec, other)
        self.assertTrue(np.array_equal(d, e))
        self.assertEqual(a, self.doc)


class SeamTests(unittest.TestCase):
    def setUp(self):
        from morpheion_agentkit.allowance_case import pattern

        self.raw = pattern()
        self.doc = example(joined=True)["配方"]
        self.c = Cloth(self.raw)
        self.a, self.b = self.c.idx.values()
        self.i = int(self.a[16, -1])

    def task(self, **kw):
        return Plan(dict(self.doc, **kw)).bind(self.c)

    def load(self, s, index=None):
        where = self.i if index is None else index
        for j, t in enumerate(s.times):
            s.charge(
                j,
                np.array([where], int),
                np.array([[0.0, -1.0, 0.0]]),
                np.array([-2.0 if t == 8.5 else 4.0]),
            )
        return s.solve()

    def test_shared(self):
        f = self.task()
        self.assertTrue(np.array_equal(self.a[:, -1], self.b[:, 0]))
        self.assertEqual(f.bound.seams.sum(), 25)
        self.assertEqual(f.free[self.i], 1)

    def test_old_rule(self):
        doc = deepcopy(self.doc)
        del doc["联片"]
        with self.assertRaisesRegex(ValueError, "缝合边"):
            Plan(doc).bind(self.c)

    def test_not_selected(self):
        a = self.task(联片=[])
        self.assertTrue(np.all(a.free[self.b] == 0))
        with self.assertRaisesRegex(ValueError, "固定区"):
            self.load(a)

    def test_foreign(self):
        for items in [None, ["左片"], ["右片", "右片"], ["未知片"], [1]]:
            with self.assertRaises(ValueError):
                self.task(联片=items)

    def test_closed(self):
        from morpheion_agentkit.flare_case import pattern as tube

        panel = Cloth(tube(1))
        t = Plan(dict(self.doc, 联片=[], 裁片="左风罩", 保护行=2)).bind(panel)
        d = t.bound.path2(int(t.ids[8, 0]), 60.0)
        self.assertTrue(d[t.ids[8, -2]] < 0.02)
        self.assertTrue(np.isinf(d[t.ids[8, 22]]))
        self.assertTrue(np.isinf(d[t.ids[0, 0]]))

    def test_pins(self):
        other = deepcopy(self.raw)
        other["裁片"][1]["固定行"] = 5
        f = Plan(self.doc).bind(Cloth(other))
        self.assertTrue(np.all(f.free[self.a[:9, -1]] == 0))
        self.assertGreater(f.free[self.a[8, -2]], 0)

    def test_radius(self):
        s = self.task()
        d = s.bound.path2(self.i, 38.0)
        near = self.b[16, 1]
        self.assertGreater(d[near], 0.0)
        self.assertTrue(d[near] < 1.0 and np.isinf(d[self.b[16, -1]]))
        self.assertAlmostEqual(
            d[near] ** 0.5 * 38.0, np.linalg.norm(self.c.rest[near] - self.c.rest[self.i])
        )

    def test_no_bridge(self):
        raw = deepcopy(self.raw)
        raw["缝合"] = []
        with self.assertRaisesRegex(ValueError, "不连通"):
            Plan(self.doc).bind(Cloth(raw))

    def test_coincident_unselected(self):
        raw = deepcopy(self.raw)
        raw["裁片"].append(dict(deepcopy(raw["裁片"][1]), 名称="重合片"))
        c = Cloth(raw)
        f = Plan(self.doc).bind(c)
        self.assertFalse(f.free[c.idx["重合片"]].any())
        d = f.bound.path2(self.i, 85.0)
        self.assertTrue(np.isinf(d[c.idx["重合片"]]).all())

    def test_pair(self):
        f = self.task()
        delta, _, r = self.load(f)
        self.assertGreater(r["移动缝点数"], 1)
        self.assertEqual(r["联片"], ["左片", "右片"])
        self.assertTrue(all(n > 1 for n in r["分片移动点"].values()))
        self.assertTrue(np.array_equal(delta[:, : self.c.n], delta[:, self.c.n :]))
        self.assertTrue(np.array_equal(delta[:, self.a[:, -1]], delta[:, self.b[:, 0]]))

    def test_same_pulse(self):
        p = self.load(self.task())
        q = self.load(self.task(), self.i + self.c.n)
        self.assertTrue(np.array_equal(p[0], q[0]))
        self.assertEqual(p[2], q[2])

    def test_interchanged(self):
        p = self.load(self.task())
        q = self.load(self.task(裁片="右片", 联片=["左片"]))
        np.testing.assert_array_equal(p[0], q[0])

    def test_patch(self):
        s = self.task(联片=[])
        inner = int(self.a[16, 7])
        d, _, stats = self.load(s, index=inner)
        self.assertTrue(np.all(d[:, self.b] == 0))
        self.assertEqual(stats["可动缝点数"], 0)


def run():
    u = unittest.TextTestRunner(verbosity=0).run(
        unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(t) for t in (Cases, SeamTests))
    )
    if not u.wasSuccessful():
        raise ValueError("适衣测试失败")
    return dict(适衣自测=u.testsRun)
