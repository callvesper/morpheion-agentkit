"""Static, time-varying and mirrored open hems, transported thickness, seam and failure checks."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.hem import Plan, axes
from morpheion_agentkit.hem_case import example, motion, pattern


class TestHem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fabric = Cloth(pattern())
        cls.base = motion(cls.fabric)
        cls.raw = np.empty((33, *cls.base.shape[1:]))
        cls.raw[::2] = cls.base
        cls.raw[1::2] = (cls.base[:-1] + cls.base[1:]) * 0.5

    def setUp(self):
        self.doc = example()["配方"]

    def bind(self, **kw):
        return Plan(dict(self.doc, **kw)).bind(self.fabric)

    def fail(self, **kw):
        with self.assertRaises(ValueError):
            self.bind(**kw).series(self.raw, 24.0)

    def test_occurrences(self):
        a = self.bind()
        d, k, r = a.series(self.raw, 24.0)
        self.assertEqual(r["时刻"], 33)
        self.assertEqual(r["保护点数"], 464)
        self.assertGreater(r["随动峰值mm"], 1.0)
        self.assertLessEqual(r["随动峰值mm"], 18.0)
        self.assertTrue(np.all(d[:, ~a.mask] == 0.0))
        self.assertTrue(np.allclose(d[0], d[-1], rtol=0.0, atol=1.0e-10))
        self.assertLess(r["留键数"], 33)
        self.assertLessEqual(r["留键误差mm"], 0.047)
        self.assertEqual(len(k), r["留键数"])
        self.assertEqual(r["留键"][-1], 17.0)

    def test_thickness(self):
        a = self.bind(留键容差mm=0.0)
        y, k, r = a.series(self.raw, 24.0)

        def thickness(v):
            return np.linalg.norm(v[:, self.fabric.n :] - v[:, : self.fabric.n], axis=2)

        self.assertTrue(np.allclose(thickness(y + self.raw), thickness(self.raw), rtol=0.0, atol=1e-10))

    def test_rigid(self):
        a = self.bind()
        rot = np.array([[0.0, 1.0, 0.0], [0, 0, 1.0], [1.0, 0, 0.0]])
        p = self.raw[4]
        moved = p @ rot + [24.0, -11.0, 29.0]
        lag = np.zeros((1, 2))
        self.assertTrue(
            np.allclose(a.change(p, lag) @ rot + [24.0, -11.0, 29.0], a.change(moved, lag), atol=1e-11)
        )

    def test_rotation_under_motion(self):
        a = self.bind(留键容差mm=0.0)
        rot = np.array([[0.0, 1.0, 0.0], [0, 0, 1.0], [1.0, 0, 0.0]])
        v = np.array([24.0, -11.0, 29.0])
        x = a.series(self.raw, 24.0)[0]
        y = a.series(self.raw @ rot + v, 24.0)[0]
        self.assertTrue(np.allclose(x @ rot, y, rtol=0, atol=1e-10))

    def test_independent(self):
        p = pattern(0)
        prior = deepcopy(p)
        c = Cloth(p)
        old = c.skin.copy()
        doc = example(False)["配方"]
        a = Plan(doc).bind(c)
        delta, key, res = a.series([c.skin], 24)
        self.assertEqual(p, prior)
        self.assertTrue(np.array_equal(c.skin, old))
        self.assertEqual(len(delta), len(key))
        self.assertEqual(res["活动点数"] + res["保护点数"], c.n)

    def test_no_response(self):
        self.doc.pop("随动")
        self.assertEqual(self.bind().series(self.raw, 24.0)[2]["随动峰值mm"], 0.0)

    def test_single(self):
        static = np.tile(self.raw[0], (33, 1, 1))
        d, k, r = self.bind().series(static, 24.0)
        self.assertEqual(r["留键数"], 2)
        self.assertTrue(np.allclose(d, d[0]))

    def test_full_key(self):
        a = self.bind(留键容差mm=0.0)
        self.assertEqual(a.series(self.raw, 24.0)[2]["留键误差mm"], 0.0)

    def test_protected(self):
        a = self.bind()
        q = self.raw[0].copy()
        q[0, 0] += 0.01
        self.assertRaisesRegex(ValueError, "保护区", a.measure, self.raw[0], q)

    def test_edge(self):
        self.fail(摆缘=dict(起点=1, 站=[[0, 0, 0, 0], [1, 0, 1, 2]]))
        self.fail(摆缘=dict(起点=0.1, 站=[[0, 0, 0, 0], [1, 0, 1, 2], [1, 0, 0, 0]]))
        self.fail(摆缘=dict(起点=0.1, 站=[[0, 0, 0, 0], [0.7, 0, 1, 2]]))

    def test_amount(self):
        for v in (-0.1, 0, 4.0, True, float("nan")):
            self.fail(强度=v)
        self.fail(限移mm=0.5)
        self.fail(主伸缩范围=[0.999, 1.001])

    def test_gate(self):
        for v in [1, 0, 500, True]:
            self.fail(保护行=v)
        self.fail(裁片="另一片")
        self.fail(多余=0)

    def test_station(self):
        self.fail(纵向站=[[0, 1, 1, 0, 0], [1, 1.0, 2, 1.0, 0.1]])
        self.fail(纵向站=[[0, 1, 0, 0, 0], [1, 0, 1, 1, 1]])
        self.fail(纵向站=[[0, 1, 0, 0, 0], [1, 0.4, 1, 1, 1]], 强度=2.0)
        self.fail(纵向站=[[0, 1, 0, 0, 0], [0.8, 1.0, 2, 1.0, 0.1]])

    def test_paste(self):
        for x in [[1, 1, 8], [1, 12000, 1], [1, 66, 3], [1, 2, 1], [1, 17, 2.0], None, [], [False, 4, 2]]:
            self.fail(时段=x)
        self.fail(时段=[1, 3, 4])

    def test_lag(self):
        cfg = self.doc["随动"]
        self.fail(随动=dict(cfg, 阻尼比=-1))
        self.fail(随动=dict(cfg, 响应=[0, 0]))
        self.fail(随动=dict(cfg, 频率Hz=25.0))
        self.fail(随动=dict(cfg, 收束帧=29))

    def test_inverted(self):
        self.fail(摆缘=dict(起点=0.75, 站=[[0, 0, 0, -450], [1, 0, 0, -440]]))

    def test_empty(self):
        self.fail(
            纵向站=[[0, 1, 0, 0, 0], [1, 1, 0, 0, 0]],
            摆缘=dict(起点=0.2, 站=[[0, 0, 0, 0], [1, 0, 0, 0]]),
            褶形=[],
            随动=None,
        )
        self.doc = example(False)["配方"]
        self.doc.update(
            纵向站=[[0, 1, 0, 0, 0], [1, 1, 0, 0, 0]],
            摆缘=dict(起点=0.2, 站=[[0, 0, 0, 0], [1, 0, 0, 0]]),
            褶形=[],
        )
        self.assertRaisesRegex(ValueError, "有效位移", self.bind().series, self.raw[:1], 24.0)

    def test_limits(self):
        self.fail(褶形=[dict(振幅mm=1.0, 波数=11.0)])
        self.fail(留键容差mm=1.1)
        self.fail(留键容差mm=float("nan"))

    def test_active_seam(self):
        a = pattern(0.0)["裁片"][0]
        right = deepcopy(a)
        right["名称"] = "侧片"
        for row, orig in zip(right["引导"], a["引导"], strict=True):
            for i, p in enumerate(row):
                p[:] = [orig[-1][0] + i * 8.0, orig[-1][1], orig[-1][2]]
        seq = dict(名称="开衩", 裁片=[a, right], 缝合=[dict(甲=["前片", "右"], 乙=["侧片", "左"])])
        cloth = Cloth(seq)
        self.assertRaisesRegex(ValueError, "缝合", Plan(self.doc).bind, cloth)
        seq["缝合"] = [dict(甲=["前片", "右", 0, 6], 乙=["侧片", "左", 0, 6])]
        clipped = Cloth(seq)
        b = Plan(example(False)["配方"]).bind(clipped)
        changed = b.change(clipped.skin, np.zeros((1, 2)))
        right = clipped.idx["侧片"]
        self.assertTrue(np.array_equal(changed[right], clipped.skin[right]))

    def test_reversed(self):
        pattern2 = pattern(0.4)
        pattern2["裁片"][0]["反面"] = True
        cloth = Cloth(pattern2)
        changed = Plan(example(False)["配方"]).bind(cloth).series(cloth.skin[None], 24)[2]
        self.assertGreater(changed["最小法向余弦"], 0.8)

    def test_degenerate(self):
        p = self.raw[1, self.fabric.idx["前片"]]
        p[1] = p[0]
        self.assertRaises(ValueError, axes, p)


def run():
    s = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(TestHem))
    if not s.wasSuccessful():
        raise ValueError("改摆自测失败")
    return dict(改摆自测=s.testsRun)
