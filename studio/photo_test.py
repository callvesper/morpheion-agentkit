"""Photographic calibration, numerical conventions and input validation."""

import unittest

import numpy as np

from morpheion_agentkit.photo_recipe import example, lamp, lens, matrix, recipe, setup


class Calibration(unittest.TestCase):
    def setUp(self):
        self.raw = example()
        self.spec = self.raw["机位"][0]

    def test_origin(self):
        a = matrix(lens(self.spec), 1000)
        np.testing.assert_allclose(a[:3, 0], [1, 0, 0])
        np.testing.assert_allclose(a[:3, 1], [0, 0, 1])
        np.testing.assert_allclose(a[:3, 2], [0, -1, 0])

    def test_precision(self):
        rng = np.random.default_rng(2327)
        for i in range(50):
            row = lens(
                dict(
                    self.spec,
                    角度=list(rng.uniform(-180, 180, size=2).tolist()),
                    转屏度=float(rng.uniform(-180, 180)),
                    中心mm=[120.516, -97.138, 446.5],
                )
            )
            mat = matrix(row, 750.0)
            a = mat[:3, :3]
            np.testing.assert_allclose(a.T @ a, np.eye(3), atol=2.0e-14)
            self.assertAlmostEqual(np.linalg.det(a), 1.0)
            target = mat[:3, 3] * 750.0 - row["视距mm"] * a[:, 2]
            np.testing.assert_allclose(target, row["中心mm"], atol=2.0e-9)

    def test_roll(self):
        a = matrix(lens(dict(self.spec, 转屏度=90)), 1)
        np.testing.assert_allclose(a[:3, 0], [0, 0, 1], atol=1.0e-14)

    def test_normal(self):
        cfg = recipe(self.raw)
        self.assertEqual(recipe(cfg), cfg)

    def test_duplicate(self):
        for key in ("灯组", "机位"):
            with self.assertRaises(ValueError):
                recipe(dict(self.raw, **{key: self.raw[key] * 2}))

    def test_aspect(self):
        for size in ([0, 200], [512, True], [8192, 8192], [4096, 128]):
            with self.assertRaises(ValueError):
                lens(dict(self.spec, 尺寸=size))

    def test_empty(self):
        for s in (dict(灯组=[], 机位=[]), dict(self.raw, 采样=0), dict(self.raw, 摄影表={}), []):
            with self.assertRaises(ValueError):
                recipe(s)

    def test_projection(self):
        for s in (dict(视距mm=0.0), dict(视距mm=1.0e5, 镜头="透视"), dict(角度=[0]), dict(画宽mm=-1.0)):
            with self.assertRaises(ValueError):
                lens(dict(self.spec, **s))

    def test_lamp(self):
        for kwargs in (
            dict(方向=[0.0, 0.0, 0.0]),
            dict(能量=130.0),
            dict(能量=float("nan")),
            dict(投影=2),
            dict(色号="blue"),
        ):
            with self.assertRaises(ValueError):
                lamp(dict(self.raw["灯组"][0]["灯"][0], **kwargs))

    def test_background(self):
        for value in (dict(底色="#643f66", 星点=-1), dict(底色="none"), {}, dict(底色="#123456", 渐变=0)):
            with self.assertRaises(ValueError):
                setup(dict(self.raw["灯组"][0], 背景=value))


def run():
    r = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Calibration)
    )
    if not r.wasSuccessful():
        raise ValueError("摄影自测失败")
    return dict(摄影自测项=r.testsRun)
