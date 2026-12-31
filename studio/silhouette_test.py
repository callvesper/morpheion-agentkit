import unittest
import numpy as np
from morpheion_agentkit.silhouette import against, compare, drawing, mask_edges, measure


class GaugeTest(unittest.TestCase):
    p = np.array([[-2, 0, 0], [2, 0, 0], [2, 0, 3], [-2, 0, 3]], float)
    f = np.array([[0, 1, 2], [0, 2, 3]])

    def test_mask_to_loft(self):
        from morpheion_agentkit.loft import build

        channel = np.zeros((10, 20))
        channel[2, 5:11] = 1
        channel[8, 1:19] = .5
        edge = mask_edges(channel, [2, 8])
        spec = dict(正=dict(边界px=edge, 原点px=[9.5, 8], 像素每mm=2), 侧=[[0,-1,1], [3,-1,2]])
        target = drawing(spec)
        self.assertEqual(target["轮廓"]["正"], [[0,-4.5,4.5], [3,-2.5,.5]])
        mesh, _ = build(target)
        front, side = against(mesh["v"] + [1, 0, 0], mesh["f"], target, .9, True)
        self.assertTrue(front["超限"])
        self.assertFalse(side["超限"])
        self.assertEqual(front["逐站"][1]["实测宽比"], front["逐站"][1]["目标宽比"])
        self.assertEqual(front["逐站"][1]["边差mm"], [1, 1])
        for bad in ([2, 3], [-1, 8], [2, 10], [True, 2]):
            with self.assertRaises(ValueError):
                mask_edges(channel, bad)
        for j in (0, 8, 19):
            broken = channel.copy()
            broken[2, j] = 1 - broken[2, j]
            with self.assertRaises(ValueError):
                mask_edges(broken, [2, 8])
        for bad in (dict(像素每mm=0), dict(边界px=edge*2), dict(原点px=[0, 7])):
            with self.assertRaises(ValueError):
                drawing(dict(spec, 正=dict(spec["正"], **bad)))

    def test_native_height_does_not_bridge_a_real_gap(self):
        p = self.p + [0, 0, 115]
        p = (p/1000).astype("f").astype(float)*1000
        target = dict(轮廓=dict(正=[[115,-2,2],[118,-2,2]], 侧=[[115,-1,1],[118,-1,1]]))
        def sample(points):
            return against(points, self.f, target, verbose=True, native_unit=1000)[0]
        self.assertEqual(sample(p)["缺测高度mm"], [])
        clipped = sample(p + [0, 0, .001])
        self.assertEqual(clipped["缺测高度mm"], [115])
        self.assertIsNone(clipped["逐站"][1]["实测宽比"])

    def test_tangency_and_missing(self):
        spec = dict(原点px=[50, 20], 像素每mm=5, 行=[4, 5, 15, 20, 21])
        rows = measure(self.p, self.f, spec)
        self.assertEqual([r["横坐标px"] for r in rows], [None, [40, 60], [40, 60], [40, 60], None])

    def test_box_cuts_segment_with_both_ends_outside(self):
        spec = dict(行=[-1], 范围mm=[[-1, -1, -1], [0.25, 1, 2]])
        self.assertEqual(measure(self.p, self.f, spec)[0]["横坐标px"], [-1, 0.25])

    def test_front_excludes_attachment(self):
        spec = dict(行=[-1, -2], 范围mm=[[-8, -0.1, -1], [8, 0.1, 4]], 限移mm=0.02)
        p = np.concatenate((self.p, self.p + [3, 1, 0]))
        f = np.concatenate((self.f, self.f + 4))
        q = compare(p, f, [spec, dict(行=[-1], 侧="右", 限移mm=0.02)], (self.p, self.f))
        self.assertEqual(q[0]["最大位移mm"], 0)
        self.assertTrue(q[1]["超限"])
        self.assertEqual(q[1]["最大位移mm"], 3)

    def test_side_and_tilt(self):
        s = dict(角度=[-90, 0], 行=[-1])
        self.assertEqual(measure(self.p + [0, 2, 0], self.f, s)[0]["横坐标px"], [2, 2])
        q = measure(self.p, self.f, dict(角度=[0, 60], 行=[-1]))[0]
        self.assertAlmostEqual(q["落点mm"][0][-1], 2)

    def test_mixed_and_coplanar(self):
        p = np.array([[0, 0, 0], [2, 0, 1], [2, 0, -1], [3, 1, 0], [5, 1, 0]])
        r = measure(p, [[0, 1, 2], [0, 3, 4]], dict(行=[0]))[0]
        self.assertEqual(r["横坐标px"], [0, 5])

    def test_internal_gaps_and_occlusion(self):
        from morpheion_agentkit.imprint import profiles, difference

        # Nested segment, touching edges, two openings and a mirrored triangle order.
        intervals = [(0, 2), (0.25, 1), (2, 3), (4, 5), (7, 8)]
        p = np.vstack([self.p * [(b-a)/4, 1, 1] + [(a+b)/2, i, 0]
                       for i, (a, b) in enumerate(intervals)])
        f = np.vstack([self.f + 4*i for i in range(len(intervals))])[::-1, ::-1]
        full = (self.p * [2, 1, 1] + [4, 0, 0], self.f)
        spec = dict(名称="slot", 行=[-6, -1, 0], 像素每mm=2, 原点px=[10, 0], 读间隙=True)
        r = compare(p, f, [spec], full, True)[0]
        self.assertEqual(r["最大位移mm"], 0)
        self.assertEqual(r["间隙段数变化行"], spec["行"])
        self.assertEqual(r["截面"][1]["间隙px"], [[16, 18], [20, 24]])
        self.assertEqual(r["截面"][1]["隙宽mm"], [1, 2])
        self.assertEqual(r["间隙"]["采样面积mm2"], 9)
        self.assertEqual(r["对照间隙"]["采样面积mm2"], 0)
        window = [dict(spec, 间隙窗口px=[18, 21])]
        trial = difference(profiles(*full, window), profiles(p, f, window))
        self.assertEqual(trial["slot"]["试间隙"]["采样面积mm2"], 6)

    def test_gap_missing_is_not_closed(self):
        spec = dict(行=[-4, -1], 读间隙=True)
        r = compare(self.p, self.f, [spec])[0]
        self.assertEqual(r["间隙"]["段数"], [None, 0])
        self.assertIsNone(r["间隙"]["采样面积mm2"])
        self.assertNotIn("间隙px", measure(self.p, self.f, dict(行=[0]))[0])
        for bad in [dict(读间隙=1), dict(间隙窗口px=[0, 1]),
                    dict(读间隙=True, 间隙窗口px=[1, 1]), dict(读间隙=True, 行=[1, 0])]:
            with self.assertRaises(ValueError):
                compare(self.p, self.f, [dict({"行": [0]}, **bad)])

    def test_invalid_requests(self):
        for s in (
            dict(行=[]),
            dict(行=[True]),
            dict(行=[0], 角度=[0, np.inf]),
            dict(行=[1], 限移mm=0),
            dict(行=[1], 侧="其他"),
        ):
            with self.assertRaises(ValueError):
                compare(self.p, self.f, [s])
