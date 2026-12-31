"""No character data. Axis bias, pin protection, folded surfaces and missed bands."""

import unittest
import numpy as np
from batch_accept import sheet, pen, gauges, trial, readings
from morpheion_agentkit.loft import build
from morpheion_agentkit.banding import compare
from morpheion_agentkit.patch_distance import radial
from morpheion_agentkit.relief_field import DepthField


class TestPatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.part = sheet()
        m, _ = build(cls.part["形体"])
        cls.base = (m["v"], m["f"])

    def edited(self, brush):
        return build(trial(self.part, brush)["部件"][0]["形体"])

    def test_same_radius_and_negative_control(self):
        brush = dict(控点=[dict(定位=81 * 81 // 2, 位移=[0, 0, 1])], 半径=10)
        for mode in ("网格", "面片"):
            m, r = self.edited(dict(brush, 距离=mode))
            z = m["v"][:, 2].reshape(81, 81)
            self.assertEqual(z[40, 40], 1.0)
            self.assertEqual(z[40, 60], 0.0)
            gap = abs(z[40, 50] - z[46, 48])
            if mode == "网格":
                self.assertGreater(gap, 0.15)
            else:
                self.assertLess(gap, 1.0e-12)

    def test_rotated_and_missing(self):
        m, _ = self.edited(pen())
        q = readings(m["v"], m["f"], 81, self.base, 0.0)
        self.assertEqual(q["超限"], [])
        opts = [dict(gauges()[0], 中心=[100, 100], 转角=12)]
        r = compare(*self.base, opts, self.base)[0]
        self.assertTrue(r["缺测"])
        self.assertIsNone(r["竖带"]["窄带"])

    def test_reject_invalid_threshold_and_ambiguous_name(self):
        with self.assertRaises(ValueError):
            compare(*self.base, gauges())
        with self.assertRaises(ValueError):
            compare(*self.base, 2 * gauges(), self.base)

    def test_pins_and_extent(self):
        ids = [40 * 81 + 40, 40 * 81 + 33]
        m, r = self.edited(dict(pen(), 保护=ids))
        p = self.base[0]
        self.assertTrue(np.array_equal(p[ids], m["v"][ids]))
        anchors = [k["定位"] for k in pen()["控点"]]
        outside = np.linalg.norm(p[:, None] - p[None, anchors], axis=-1).min(1) >= 10.0
        self.assertTrue(np.array_equal(p[outside], m["v"][outside]))
        np.testing.assert_allclose(m["v"][anchors, 2], 1.0, atol=1.0e-8)

    def test_fold_contact_and_island(self):
        # A narrow hairpin next to the start and a disconnected coincident island.
        p = np.array(
            [
                [0, 0, 0],
                [1, 0, 0],
                [2, 0, 0],
                [3, 0, 0],
                [3, 0.1, 0],
                [2, 0.1, 0],
                [1, 0.1, 0],
                [0, 0.1, 0],
                [0, 0, 0.01],
                [1, 0, 0.01],
            ],
            float,
        )
        e = np.array([[i, i + 1] for i in range(7)] + [[8, 9]])
        vn = np.tile([0.0, 0.0, 1.0], (len(p), 1))
        d = radial(p, e, vn)(0, 8.0)
        self.assertTrue(np.isinf(d[[6, 7, 8, 9]]).all())
        np.testing.assert_allclose(d[:4], np.arange(4))
        vn[4:] *= -1
        self.assertTrue(np.isinf(radial(p, e, vn)(0, 8.0)[4:]).all())


class TestDepth(unittest.TestCase):
    config = dict(
        视向="Z",
        支撑=[8, 10],
        深度窗=[-5, -1],
        镜像=True,
        正则=0.0,
        落点=[[0, 0, 0], [3, 1, 0.6], [6, -2, -0.32]],
    )

    def test_mirrors_and_support(self):
        field = DepthField(self.config)
        p = np.array([[3, 1, 0], [-3, 1, 0], [0, 0, 0], [6, -2, 0], [0, 20, 0], [3, 1, -5]], float)
        q = field.apply(p)
        np.testing.assert_allclose(q[:, 2], [0.6, 0.6, 0, -0.32, 0, -5], atol=1.0e-8)
        self.assertTrue(np.array_equal(p[:, :2], q[:, :2]))
        self.assertEqual(p[0, 2], 0.0)

    def test_invalid_samples_and_fold(self):
        for bad in (
            dict(落点=[[1, 1, 0], [1, 1, 0]]),
            dict(视向="XY"),
            dict(支撑=[1, 0]),
            dict(深度窗=[3, -5]),
            dict(正则=-1),
            dict(边窗=[[-3, -2, 4, 6], [0, 1, 2, 3]]),
        ):
            with self.assertRaises(ValueError):
                DepthField(dict(self.config, **bad))
        with self.assertRaises(ValueError):
            DepthField(dict(self.config, 落点=[[0, 0, -3.0]])).apply([[0, 0, -3]])

    def test_passive_loft_integration(self):
        s = sheet(41)
        field = DepthField(self.config)
        p = build(s["形体"])[0]["v"]
        shape = trial(s, dict(散点纵深=self.config))["部件"][0]["形体"]
        mesh, r = build(shape)
        np.testing.assert_allclose(field.apply(p), mesh["v"])
        self.assertEqual(r["修形"][0]["拟合峰差mm"], 0.0)
