"""Numeric tests for colour transfer, UV quality, and recipe bounds."""

import unittest

import numpy as np

from morpheion_agentkit.paint_case import example, programs
from morpheion_agentkit.pigment import PAINTS, recipe
from morpheion_agentkit.swatch import color, hexcode, linear, palette, srgb
from morpheion_agentkit.uv_metric import measure


class UVTest(unittest.TestCase):
    def setUp(self):
        self.p = np.array([[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0.0]])
        self.f = np.array([[0, 1, 2], [2, 3, 0]])
        self.t = self.p[self.f, :2] / 2

    def test_square(self):
        z = measure(self.p, self.f, self.t)
        self.assertEqual((z["岛数"], z["拓扑开边数"], z["接缝边数"], z["共边折返数"]), (1, 4, 0, 0))
        self.assertEqual((z["图幅抽样"]["命中格数"], z["图幅抽样"]["复用格数"]), (4096, 0))
        self.assertEqual(z["体表面积mm2"], 4)
        np.testing.assert_allclose(z["每毫米图幅"], 0.5)
        np.testing.assert_allclose(z["轴比"], 1, rtol=2.0e-8)

    def test_sign(self):
        x = measure(self.p, self.f, self.t[:, :, ::-1])
        self.assertEqual((x["负向三角数"], x["共边折返数"]), (2, 0))

    def test_tilted(self):
        p = self.p.copy()
        p[:, 2] = 2 * p[:, 1]
        z = measure(p, self.f, self.t)
        np.testing.assert_allclose(z["轴比"], np.sqrt(5))
        np.testing.assert_allclose(z["体表面积mm2"], 4 * np.sqrt(5))

    def test_reversed_topology(self):
        self.f[1] = self.f[1, ::-1]
        z = measure(self.p, self.f, self.p[self.f, :2] * 0.5)
        self.assertEqual(z["共边折返数"], 0)

    def test_fold(self):
        self.t[1, 1] = self.t[0, 1]
        z = measure(self.p, self.f, self.t)
        self.assertEqual((z["岛数"], z["共边折返数"], z["图幅抽样"]["最高层数"]), (1, 1, 2))

    def test_seam(self):
        self.t[1, :, 0] += 1.0
        z = measure(self.p, self.f, self.t)
        self.assertEqual((z["岛数"], z["越界三角数"], z["接缝边数"]), (2, 1, 1))

    def test_degenerate(self):
        z = measure(self.p, self.f, self.t * 0)
        self.assertEqual(z["UV退化数"], 2)
        self.assertEqual(z["图幅抽样"]["命中格数"], 0)
        self.assertNotIn("轴比", z)
        self.assertEqual(measure(self.p * 0, self.f, self.t)["几何退化数"], 2)

    def test_invalid(self):
        for args in (
            (self.p, self.f.astype(float), self.t),
            (self.p, self.f + 1, self.t),
            (self.p, self.f, np.full_like(self.t, np.nan)),
            (self.p, self.f, self.t[:, 1:]),
            (self.p, self.f * 0, self.t),
        ):
            with self.assertRaises(ValueError):
                measure(*args)

    def test_readonly(self):
        p = np.random.default_rng(448).normal(size=(50, 3))
        t = np.random.default_rng(773).uniform(size=(48, 3, 2))
        f = np.arange(48)[:, None] + np.arange(3)
        for a in (p, f, t):
            a.flags.writeable = False
        z = measure(p, f, t, grid=None)
        self.assertEqual(z["岛数"], 48)
        self.assertNotIn("图幅抽样", z)

        # Compare the analytic metric against independent least-squares SVD.
        def aspect(v, uv):
            j = np.linalg.lstsq(v[1:] - v[0], uv[1:] - uv[0], rcond=None)[0]
            a, b = np.linalg.svd(j, compute_uv=False)
            return a / b

        values = [aspect(a, b) for a, b in zip(p[f], t, strict=True)]
        np.testing.assert_allclose(np.quantile(values, z["分位"]), z["轴比"], rtol=1.0e-10)

    def test_samples_bound(self):
        f = np.tile(self.f, (256, 1))
        t = np.tile(self.t, (256, 1, 1))
        z = measure(self.p, f, t, grid=512)
        self.assertIn("跳过", z["图幅抽样"])
        self.assertGreater(z["非流形多邻边数"], 0)


class ColorTest(unittest.TestCase):
    def setUp(self):
        self.p = np.ones((7, 9, 4))
        self.p[:, :, 0] = 0.5
        self.loc = dict(名称="亮", 中心px=[4, 3], 半径px=2)

    def test_all(self):
        c = np.tile(np.arange(256)[:, None] / 255.0, (1, 3))
        np.testing.assert_allclose(srgb(linear(c)), c, atol=1.0e-13)
        for i in range(256):
            code = "#%02x%02x%02x" % (i, 255 - i, i)
            self.assertEqual(hexcode(color(code)), code)

    def test_midtone(self):
        self.assertAlmostEqual(color("#808080")[0], 0.21586050011389926, places=12)

    def test_display_pairs(self):
        # Two distinct samples and one transparent centre. The swatch quantile
        # changes the selected colour, while the region statistic stays fixed.
        self.p[2:5, 3:6, 3] = 0
        self.p[3, 3] = [0, 0, 0, 1]
        self.p[3, 5] = [1, 1, 1, 1]
        self.p[0, 0] = [0, 0, 0, 1]
        ref = {"名称": "ref", "中心px": [0, 0]}
        for q, code in [(0.0, "#000000"), (1.0, "#ffffff")]:
            zones = [dict(self.loc, 半径px=1, 最低覆盖=0.4, 分位=q), ref]
            old = palette(self.p, zones)
            self.assertNotIn("明暗对照", old)
            for encoded in (True, False):
                report = palette(self.p, zones, encoded=encoded, pairs=[["亮", "ref"], ["ref", "亮"]])
                self.assertEqual(report["色表"]["亮"], code)
                self.assertEqual([p["明暗差8bit"] for p in report["明暗对照"]], [127.5, -127.5])

    def test_bad_pairs(self):
        for pairs in ([], {}, ["AB"], [["亮"]], [["亮", "亮"]], [["亮", "B"]], [["亮", 1]]):
            with self.assertRaises(ValueError):
                palette(self.p, [self.loc], pairs=pairs)

    def test_encoding(self):
        self.p[:, :, 0] = 128 / 255.0
        s = palette(self.p, [self.loc], encoded=True)["色站"]["亮"]
        self.assertEqual((s["色号"], s["有效像素"], s["实取px"]), ("#80ffff", 13, [4, 3]))
        self.assertEqual(palette(self.p, [self.loc])["色表"]["亮"], "#bcffff")

    def test_chosen(self):
        self.p[3, 4] = [0.05, 0.15, 0.21, 0.0]
        self.p[2, 4] = [0.9, 0.81, 0.61, 1.0]
        self.p[4, 3] = [0.07, 0.02, 0.03, 1.0]
        s = palette(self.p, [dict(self.loc, 分位=0.0)])["色站"]["亮"]
        self.assertEqual((s["实取px"], s["有效像素"]), ([3, 4], 12))
        self.assertEqual(s["线性RGB"], self.p[4, 3, :3].tolist())

    def test_alpha(self):
        self.p[:, :, 3] = 0
        with self.assertRaises(ValueError):
            palette(self.p, [dict(self.loc, 最低覆盖=0.0)])
        self.p[2, 4, 3] = 1.0
        with self.assertRaises(ValueError):
            palette(self.p, [self.loc])

    def test_invalid(self):
        for s in [
            dict(self.loc, 中心px=[True, 3]),
            dict(self.loc, 半径px=4),
            dict(self.loc, 分位=-1),
            dict(self.loc, 色号="#888888"),
            dict(self.loc, 最低覆盖=2),
        ]:
            with self.assertRaises(ValueError):
                palette(self.p, [s])
        with self.assertRaises(ValueError):
            palette(self.p, [self.loc, self.loc])
        for x in ("#", None, "#fefg9a", "#ffeeaadd", 1.0):
            with self.assertRaises(ValueError):
                color(x)

    def test_normalize(self):
        p = programs(example())
        self.assertEqual(set(p), set(PAINTS))
        for s in p.values():
            self.assertEqual(s, recipe(s))

    def test_invalid_style(self):
        for s in [
            dict(样式="柔光", 暗部下限=True),
            dict(样式="虹膜", 眼球=dict(虹膜半径mm=0)),
            dict(样式="虹膜", 眼球=dict(虹膜半径mm=1, 光点=[1])),
            dict(样式="发丝"),
            dict(样式="柔光", 透明方式="混合"),
            dict(样式="轻纱", UV="UV", 不透明度=0),
            dict(样式="金属", 色层=[{}]),
            dict(样式="细线", 光源轴=[0, 0, 0]),
        ]:
            with self.assertRaises(ValueError):
                recipe(s)


class BandTest(unittest.TestCase):
    def setUp(self):
        from morpheion_agentkit.band_case import geometry

        self.cloth = geometry(False)
        self.vane = geometry(True)

    def test_four(self):
        from morpheion_agentkit.band_metric import measure

        p, f, u = self.cloth
        for mode in ("上缘", "下缘", "左缘", "右缘"):
            uv, r = measure(p, f.ravel(), np.full(len(f), 4), u, mode)
            self.assertEqual((r["规则岛"], r["略过角数"]), (1, 0))
            self.assertLess(r["沿线"]["毫米峰差"], 0.0001)
            self.assertTrue(np.all(uv >= 0))

    def test_axis(self):
        from morpheion_agentkit.band_metric import measure

        p, f, u = self.vane
        dest, r = measure(p, f.ravel(), np.full(len(f), 4), u, "片轴")
        self.assertEqual((r["参考线段"], r["规则岛"]), (50, 1))
        self.assertTrue(dest[:, 1].min() < 0 < dest[:, 1].max())
        self.assertLess(r["沿线"]["毫米峰差"], 0.0001)

    def test_combined(self):
        from morpheion_agentkit.band_metric import measure

        p, f, u = self.cloth
        tri = np.array([0, 1, 7])
        x, r = measure(
            np.vstack([p, p + 213.0]),
            np.r_[f.ravel(), f.ravel() + len(p), tri],
            np.r_[np.full(2 * len(f), 4), 3],
            np.vstack([u, u, u[:3]]),
            "上缘",
        )
        self.assertEqual((r["略过角数"], r["规则岛"]), (3, 2))
        np.testing.assert_array_equal(x[-3:], -1.0)
        np.testing.assert_array_equal(x[: len(u)], x[len(u) : -3])

    def test_shuffle(self):
        from morpheion_agentkit.band_metric import measure

        p, f, u = self.cloth
        idx = np.random.default_rng(322).permutation(len(f))
        a, _ = measure(p, f.ravel(), np.full(len(f), 4), u, "右缘")
        b, _ = measure(
            p, f[idx].ravel(), np.full(len(f), 4), u.reshape(-1, 4, 2)[idx].reshape(-1, 2), "右缘"
        )
        np.testing.assert_array_equal(a.reshape(-1, 4, 2)[idx], b.reshape(-1, 4, 2))

    def test_bad(self):
        from morpheion_agentkit.band_metric import measure, options

        p, f, u = self.cloth
        size = np.full(len(f), 4)
        for args in [
            (p, f.ravel(), size, u, "未知"),
            (p, f.ravel(), size, u, "片轴"),
            (p * 0, f.ravel(), size, u, "左缘"),
            (p, f[1:].ravel(), size[1:], u[4:], "下缘"),
            (p, f.ravel(), size, u + 2, "右缘"),
        ]:
            with self.assertRaises(ValueError):
                measure(*args)
        for obj in [
            dict(方向="左缘", 间距mm=0),
            dict(方向="右缘", 结构="点位"),
            dict(方向="右缘", 摆幅=False),
        ]:
            with self.assertRaises(ValueError):
                options(obj)


class Details(unittest.TestCase):
    def test_defaults(self):
        from morpheion_agentkit.paint_detail import example as sample

        rows = programs(sample())
        self.assertEqual(len(rows), 5)
        self.assertEqual(programs(dict(试片=rows)), rows)
        for cfg in rows.values():
            self.assertEqual(len(cfg["细纹"]), 5)

    def test_preserve(self):
        self.assertTrue(all("细纹" not in s for s in programs(example()).values()))

    def test_invalid(self):
        for field in (
            dict(相位=201),
            dict(浓度=-0.1),
            dict(扰动=True),
            dict(密度=float("nan")),
            dict(辉点=3.4),
            dict(光=0),
            [],
        ):
            with self.assertRaises(ValueError):
                recipe(dict(样式="轻纱", UV="图幅", 细纹=field))
        for style in ("金属", "珠玉", "柔光", "虹膜"):
            with self.assertRaises(ValueError):
                recipe(dict(样式=style, 细纹={}))


def run():
    suite = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromTestCase(k) for k in (UVTest, ColorTest, BandTest, Details)
    )
    r = unittest.TextTestRunner(verbosity=0).run(suite)
    if not r.wasSuccessful():
        raise ValueError("取色与材质自测失败")
    return dict(材质自测项=r.testsRun)
