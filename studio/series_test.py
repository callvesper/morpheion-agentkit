import unittest
import numpy as np
from morpheion_agentkit.series import Stack
from morpheion_agentkit.profile_stroke import expand, swept
from morpheion_agentkit.loft import build
from morpheion_agentkit.surface import mesh_key
from series_cli import example


class TestSeries(unittest.TestCase):
    def setUp(self):
        raw, self.ops = example()
        self.mesh = build(raw["部件"][0]["形体"])[0]
        self.stack = Stack(self.mesh)

    def test_sparse(self):
        a = self.stack.stroke(self.ops[0])
        self.assertLess(len(a["ids"]), len(self.mesh["v"]))
        first = mesh_key(self.stack.mesh)
        self.stack.stroke(self.ops[1])
        second = mesh_key(self.stack.mesh)
        self.stack.step()
        self.assertEqual(first, mesh_key(self.stack.mesh))
        self.stack.step(True)
        self.assertEqual(second, mesh_key(self.stack.mesh))
        self.stack.step()
        self.stack.step()
        self.assertEqual(self.stack.origin, mesh_key(self.stack.mesh))
        self.stack.stroke(self.ops[1])
        with self.assertRaises(ValueError):
            self.stack.step(True)

    def test_replay(self):
        self.stack.apply(self.ops)
        pens = [e["pen"] for e in self.stack.past]
        other = Stack(self.mesh).apply(pens)
        np.testing.assert_array_equal(self.stack.mesh["v"], other.mesh["v"])
        with self.assertRaises(ValueError):
            Stack(self.mesh).apply(pens[::-1])

    def test_reject(self):
        with self.assertRaises(ValueError):
            self.stack.stroke(dict(self.ops[0], 扫量上限mm3=0))
        self.assertFalse(self.stack.past)
        self.assertEqual(self.stack.origin, mesh_key(self.stack.mesh))
        with self.assertRaises(ValueError):
            self.stack.stroke(dict(self.ops[0], 收束=True))
        self.stack.stroke(self.ops[0])
        with self.assertRaises(ValueError):
            self.stack.stroke(dict(self.ops[0], 保持前笔=True))
        self.assertEqual(len(self.stack.past), 1)

    def test_retention(self):
        self.stack.stroke(self.ops[0])
        first = self.stack.mesh["v"][834].copy()
        self.stack.stroke(dict(半径=8, 控点=[dict(定位=839, 法向=0.04)], 保持前笔=True))
        np.testing.assert_array_equal(first, self.stack.mesh["v"][834])

    def test_sweep(self):
        p = np.eye(3)
        v = np.ones((3, 3)) * 0.1
        signed, absolute = swept(p, p + v, np.array([[0, 1, 2], [2, 1, 0]]))
        self.assertAlmostEqual(absolute, 0.3)
        self.assertAlmostEqual(signed, 0)

    def test_arc(self):
        p = np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 4.0, 0.0]])
        spec = dict(方式="曲线", 点号=[0, 1, 2], 推量=[0, 1, 0])
        r = expand(dict(v=p), dict(塑形=spec))
        self.assertAlmostEqual(r["控点"][1]["法向"], 0.375)
        spec["方向"] = [0, 0, 2]
        r = expand(dict(v=p), dict(塑形=spec))
        self.assertEqual(r["控点"][1]["位移"], [0, 0, 0.375])

    def test_profile(self):
        for kind, expected in [("截面", [-0.5, 0, 0]), ("定向", [0, 0, -1.0])]:
            spec = dict(方式=kind, 点号=[0, 1], 比例=0.5, 中心=[0, 0, 0], 方向=[0, 0, 1])
            r = expand(dict(v=np.array([[1.0, 0, 2], [0.0, 1, 0]])), dict(塑形=spec))
            np.testing.assert_allclose(r["控点"][0]["位移"], expected)
            spec["方向"] = [0, 0, 0]
            with self.assertRaises(ValueError):
                expand(self.mesh, dict(塑形=spec))

    def test_scan(self):
        from pose_cli import interpolate
        from pose_accept import paired_example

        doc, program, _ = paired_example()
        result = interpolate(doc, program, 4)["复测"]
        self.assertEqual(len(result), 8)
        self.assertEqual(result[5]["形态"], {"横移": 0.25, "顶起": 0.75})
        self.assertEqual(len(program["复测"]), 2)
        for n in (1, 25):
            with self.assertRaises(ValueError):
                interpolate(doc, program, n)

    def test_compact(self):
        from series_accept import saddle
        from morpheion_agentkit.adaptive import Trial

        for n, angle, skew in [(61, 0, 0.3), (61, 33, 0.3), (51, 0, 0), (41, 0, 0.3)]:
            doc, stroke = saddle(n, angle, skew)
            mesh = build(doc["部件"][0]["形体"])[0]
            s = Stack(mesh)
            if n == 41:
                with self.assertRaisesRegex(ValueError, "曲率差"):
                    s.stroke(stroke)
                self.assertFalse(s.past)
                continue
            entry = s.stroke(stroke)
            self.assertEqual(entry["pen"]["自适应"]["版本"], 3)
            t = Trial(mesh, {k: v for k, v in stroke.items() if k != "收束"})
            previous = t.solve(dict(半径=13, 指数=2.8, 叠加="缓冲", 顺接步数=176))[0]
            for k in ("曲率差每mm", "影响点", "影响积分比", "折角差度"):
                self.assertLessEqual(entry["row"][k], previous[k])
            s.step()
            self.assertEqual(s.origin, mesh_key(s.mesh))
            s.apply([entry["pen"]])
            self.assertTrue(np.array_equal(s.mesh["v"][stroke["保护"]], mesh["v"][stroke["保护"]]))
