"""Portable checks on material coordinates, section sampling, moving basis and invalid paths."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.band_metric import measure
from morpheion_agentkit.bend_probe import Window
from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.drape import Plan, ordered
from morpheion_agentkit.drape_case import example, upper
from morpheion_agentkit.hem_case import motion, pattern


class Cases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cloth = Cloth(pattern())
        cls.seq = motion(cls.cloth)

    def setUp(self):
        self.doc = example()["配方"]
        del self.doc["下垂"]

    def plan(self, **kw):
        return Plan(dict(self.doc, **kw))

    def bad(self, **kw):
        self.assertRaises(ValueError, self.plan, **kw)

    def flat(self, **kw):
        p = np.zeros((4, 3))
        p[:, 2] = [34.0, 23.0, 12.0, 1.0]
        doc = dict(
            脊线=[0, 1, 2, 3],
            分段=[3, 4],
            截面=[[0, -2, 2, 2, 4, 7, 0], [3, -2, 2, 2, 4, 7, 0]],
            褶形=[1, 0, 0],
            跨距=1.0,
        )
        return self.plan(**dict(doc, **kw)), p

    def test_single_plane(self):
        plan, p = self.flat()
        g = plan.place(p).reshape(4, 5, 3)
        np.testing.assert_allclose(g[:, 2, :], p + [0, -4.0, 0.0])
        np.testing.assert_allclose(g[:, 0, :], p + [-2.0, -2.0, 0.0])
        np.testing.assert_allclose(g[:, -1, :], p + [2.0, -7.0, 0.0])

    def test_end_clamping(self):
        plan, p = self.flat(跨距=3.0)
        self.assertTrue(np.array_equal(plan.samples["前"][0], np.zeros(20)))
        self.assertTrue(np.array_equal(plan.samples["后"][1], np.full(20, 3)))
        self.assertTrue(np.array_equal(plan.samples["后"][2], np.ones(20)))

    def test_intermediate(self):
        v, p = self.flat(截面=[[0.25, -2, 2, 1, 3, 5, 0], [2.75, -2, 2, 1, 3, 5, 0]])
        np.testing.assert_allclose(
            v.place(p).reshape(4, 5, 3)[:, 2, 2], 34.0 - np.linspace(0.25, 2.75, 4) * 11
        )

    def test_winding(self):
        plan, p = self.flat()
        q = plan.place(p)
        a, b, c = q[plan.triangles].transpose(1, 0, 2)
        self.assertTrue((np.cross(b - a, c - a)[:, 1] < 0).all())

    def test_uv(self):
        v = self.plan()
        self.assertEqual(v.uv.shape, (2000, 2))
        for mode in ("左缘", "右缘", "上缘", "下缘"):
            a, metric = measure(v.place(self.seq[0]), v.faces, v.counts, v.uv, mode)
            self.assertEqual(metric["略过角数"], 0)
            self.assertTrue(np.isfinite(a).all())

    def test_rigid(self):
        plan = Plan(upper()["配方"])
        m = np.array([[0, 1, 0], [0, 0, -1], [-1, 0, 0]])
        b = [204.7, -15.0, -145.0]
        for p in self.seq[::4]:
            np.testing.assert_allclose(plan.place(p @ m + b), plan.place(p) @ m + b, atol=1.0e-10)

    def test_lift(self):
        d = example()["配方"]
        sag = Plan(d)
        flat = self.plan()
        keep = flat.offx >= -d["下垂"]["起弯mm"]
        self.assertTrue(keep.any() and not keep.all())
        peak = 0.0
        v = Window(sag.place(self.seq[0]), sag.triangles)
        for p in self.seq:
            s = sag.place(p)
            a = flat.place(p)
            np.testing.assert_array_equal(s[keep], a[keep])
            fraction, size = sag.sag(p)
            actual = np.linalg.norm(s - a, axis=1).max()
            self.assertAlmostEqual(size, actual, places=9)
            lo, hi, *_ = v.values(s)
            self.assertTrue(lo.min() >= sag.lo and hi.max() <= sag.hi)
            peak = max(peak, size)
        self.assertGreater(peak, 4.0)

    def test_ramp(self):
        cfg = dict(
            参考段=[0, 3], 向侧=1, 起弯mm=0.1, 中性高度mm=5.0, 半径mm=10.0, 限角度=25.0, 仰向段=[0.1, 0.9]
        )
        plan, p = self.flat(下垂=cfg)
        self.assertEqual(plan.sag(p), (0.0, 0.0))
        for angle, w in ((0.1, 0.0), (0.5, 0.5), (0.9, 1.0)):
            q = p.copy()
            q[:, 1] = p[:, 2] * angle
            q[:, 2] = p[:, 2] * np.sqrt(1 - angle**2)
            self.assertAlmostEqual(plan.sag(q)[0], w, places=9)
            self.assertTrue(np.isfinite(plan.place(q)).all())

    def test_arc(self):
        p, _ = self.flat(
            截面=[[0, -2, 2, 4, 4, 4, 0], [3, -2, 2, 4, 4, 4, 0]],
            下垂=dict(参考段=[0, 3], 向侧=-1, 起弯mm=0, 半径mm=10.0, 中性高度mm=4.0, 限角度=89.0),
        )
        self.assertAlmostEqual(p.offx[0] + p.drop.dx[0], -10 * np.sin(0.2))
        self.assertAlmostEqual(p.drop.dy[0], 10 * (np.cos(0.2) - 1))
        self.assertEqual(p.drop.dy[4], 0.0)

    def test_lift_limits(self):
        d = example()["配方"]["下垂"]
        for patch in [
            dict(起弯mm=999),
            dict(向侧=0),
            dict(向侧=1.0),
            dict(参考段=[1, 1]),
            dict(参考段=[1, 25]),
            dict(参考段=[7, 3]),
            dict(朝上=[0, 0, 0]),
            dict(仰向段=[0.8, 0.81]),
            dict(中性高度mm=99.0),
            dict(限角度=90.0),
        ]:
            self.bad(下垂=dict(d, **patch))

    def test_sag_points(self):
        p = Plan(example()["配方"])
        q = self.seq[0].copy()
        a, b = p.drop.ends
        q[a] = q[b]
        self.assertRaises(ValueError, p.sag, q)
        self.assertEqual(len(p.attributes(p.place(self.seq[1]), 1000.0)), 14)

    def test_motion(self):
        plan = self.plan()
        rest = plan.place(self.seq[0])
        window = Window(rest, plan.triangles)
        for seq in self.seq:
            lo, hi, *_ = window.values(plan.place(seq))
            self.assertGreater(lo.min(), 0.94)
            self.assertLess(hi.max(), 1.06)
        self.assertGreater(np.abs(plan.place(self.seq[5]) - rest).max(), 35)

    def test_attributes(self):
        doc = deepcopy(self.doc)
        p = self.plan()
        xyz = p.place(self.seq[0])
        a = p.attributes(xyz, 1000)
        self.assertEqual(len(a), 12)
        self.assertEqual(doc, self.doc)
        self.assertTrue(all(len(v) == len(xyz) for _, v in a.values()))
        self.assertEqual(p.digest, self.plan().digest)

    def test_window(self):
        p = self.plan()
        self.assertEqual(len(p.times), 35)
        self.assertIn(8.75, p.times)
        self.bad(时段=[[1, 4, 5]])

    def test_count(self):
        self.bad(分段=[0, 10])
        self.bad(分段=[2, 1])
        self.bad(分段=[True, 12])
        self.bad(分段=[3, 2000])

    def test_neighbours(self):
        self.bad(邻件=["A", "A"])
        self.bad(邻件=[""])
        self.bad(邻件=["甲", "乙 "])
        self.assertEqual(self.plan(邻件=["甲", "乙"]).others, ["甲", "乙"])

    def test_bounds(self):
        self.bad(主伸缩范围=[1.0, 2.0])
        self.bad(主伸缩范围=[0.6, 0.3])
        self.bad(起边限距mm=-0.1)
        self.bad(未知参数=True)

    def test_axis(self):
        self.bad(横向=[0.0, 0.0, 0.0])
        self.bad(随向点=[0, 0])
        self.bad(随向点=[2, 1, 0])
        self.assertRaises(ValueError, self.plan(随向点=[0, 5000]).place, self.seq[0])
        plan, p = self.flat(横向=[0, 0, 1])
        self.assertRaises(ValueError, plan.place, p)

    def test_rail(self):
        self.bad(脊线=[-1, 0, 1])
        self.bad(脊线=[0, 1, 1])
        self.bad(脊线=[0, 1])
        self.bad(跨距=0.001)
        self.bad(跨距=25)
        self.assertRaises(ValueError, self.plan().place, self.seq[0, :4])

    def test_layout(self):
        for a, b, w in [(0, 0, -0.1), (4, 0, 26), (2, 1, 100), (2, 0, 3.9), (1, 4, float("inf"))]:
            cfg = deepcopy(self.doc["截面"])
            cfg[a][b] = w
            self.bad(截面=cfg)

    def test_wave(self):
        self.bad(褶形=[7.0, 0.0, 45.0])
        self.bad(褶形=[0.0, 1.0])
        self.bad(褶形=[-1.0, 0.0, 0.0])
        p = self.plan(褶形=[0, 0, 0])
        self.assertFalse(np.allclose(p.offy, self.plan().offy))

    def test_material(self):
        self.bad(材料=dict(样式="轻纱", UV="自定义"))
        self.bad(材料=dict(样式="晶片"))
        self.bad(材料=dict(样式="轻纱", 不透明度=1.0, 透光=dict(类型="纱")))
        self.assertEqual(self.plan(材料=dict(样式="织物")).material["UV"], "叠片坐标")

    def test_order(self):
        self.assertEqual(ordered([(18, 4), (15, 13), (18, 15)]), [4, 18, 15, 13])
        self.assertEqual(ordered([(7, 2), (2, 5)]), [5, 2, 7])

    def test_branches(self):
        for edges in (
            [(1, 2), (1, 3), (1, 4)],
            [(1, 2), (2, 3), (1, 3)],
            [(1, 2), (2, 1)],
            [(1, 2), (3, 4)],
            [(1, 2), (3, 4), (3, 5), (5, 4)],
        ):
            self.assertRaises(ValueError, ordered, edges)

    def test_fold(self):
        p, g = self.flat()
        g[3, 2] = 12.5
        self.assertRaises(ValueError, p.place, g)

    def test_nonfinite(self):
        p, g = self.flat()
        g[1, 0] = float("nan")
        self.assertRaises(ValueError, p.place, g)

    def test_clock_size(self):
        self.bad(分段=[64, 512], 时段=[[1, 2000, 1]])


def run():
    r = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    if not r.wasSuccessful():
        raise ValueError("叠片测试失败")
    return dict(叠片自测=r.testsRun)
