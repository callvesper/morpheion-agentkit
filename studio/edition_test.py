"""Validation, round trips, repeated edits and support of the two optional shader fields."""

import unittest
from copy import deepcopy

from morpheion_agentkit.grade import Adjustment
from morpheion_agentkit.grade_accent import aperture_settings, root_settings
from morpheion_agentkit.grade_case import accent, example, sample
from morpheion_agentkit.paint_case import programs
from morpheion_agentkit.pigment import recipe


class Multi(unittest.TestCase):
    def setUp(self):
        self.source = programs(sample())
        self.start = Adjustment(example()["配方"])
        self.second = Adjustment(dict(accent()["配方"], 接续="c" * 64))

    def step(self, k, **kw):
        before = self.source[k]
        return Adjustment(dict(名称="试笔", 调整=[dict(材质=[k], 修改=kw)])).apply(k, before)

    def test_globe(self):
        k = "虹膜"
        a = self.source[k]
        b = self.second.apply(k, self.start.apply(k, a))
        self.assertEqual(recipe(b), b)
        self.assertEqual(dict(a["眼球"], 眼白=b["眼球"]["眼白"], 瞳色=b["眼球"]["瞳色"]), b["眼球"])
        self.assertEqual(b["虹彩"]["瓣数"], 12)

    def test_hair(self):
        k = "发丝"
        original = deepcopy(self.source[k])
        a = self.start.apply(k, self.source[k])
        b = self.second.apply(k, a)
        self.assertEqual(recipe(b), b)
        self.assertEqual(original, self.source[k])
        self.assertEqual(a["UV"], b["UV"])
        self.assertEqual(b["根梢"]["股数"], 11)
        self.assertEqual(dict(a["丝光"], 强度=0.87), b["丝光"])

    def test_disjoint(self):
        k = "花瓣"
        self.assertNotIn(k, self.start.updates)
        self.assertEqual(self.second.apply(k, self.source[k])["基色"], "#e3c9ff")

    def test_primary(self):
        self.assertIsNone(self.start.prev)
        self.assertNotEqual(Adjustment(accent()["配方"]).digest, self.second.digest)

    def test_batch(self):
        for s in ["", True, None, 0, [], {}, "a" * 63, "a" * 65, "X" * 64, "B" * 64, "9" * 64 + "\n"]:
            self.assertRaises(ValueError, Adjustment, dict(accent()["配方"], 接续=s))

    def test_fiber_limit(self):
        for v in (0, -1, 0.77, False, 157):
            self.assertRaises(ValueError, self.step, "发丝", 根梢={"股数": v})

    def test_tint(self):
        for cfg in [
            dict(根色="深色"),
            dict(根染=2.0),
            dict(端点=0.3),
            dict(根透=-1),
            dict(根长=0),
            dict(边透=float("inf")),
            dict(梢透=True),
            dict(散丝=float("nan")),
        ]:
            self.assertRaises(ValueError, self.step, "发丝", 根梢=cfg)

    def test_overlapping(self):
        self.assertRaises(ValueError, self.step, "发丝", 根梢=dict(根长=0.6, 梢长=0.42))
        self.assertEqual(self.step("发丝", 根梢=dict(根长=0.6, 梢长=0.4))["根梢"]["梢长"], 0.4)

    def test_iridescence(self):
        for v in (None, True, 0, 2, 15.0, 65):
            self.assertRaises(ValueError, self.step, "虹膜", 虹彩=dict(瓣数=v))

    def test_iris_bounds(self):
        for cfg in [
            dict(光弧=3),
            dict(外环=-1),
            dict(未知=1),
            dict(瓣纹=float("nan")),
            dict(瞳深=True),
            dict(上影=1.1),
            dict(弧色="白"),
        ]:
            self.assertRaises(ValueError, self.step, "虹膜", 虹彩=cfg)

    def test_structure(self):
        self.assertRaises(ValueError, self.step, "虹膜", 虹彩=dict(角度=[10, 70]))
        self.assertRaises(ValueError, self.step, "虹膜", 眼球=dict(角度=[10, 70]), 虹彩={})
        self.assertRaises(ValueError, self.step, "发丝", UV="新层", 根梢={})

    def test_wrong(self):
        self.assertRaises(ValueError, self.step, "花瓣", 根梢={})
        self.assertRaises(ValueError, self.step, "发丝", 虹彩={})
        self.assertRaises(ValueError, self.step, "虹膜", 根梢={})

    def test_regrade(self):
        k = "虹膜"
        first = self.second.apply(k, self.source[k])
        next = Adjustment(dict(名称="光弧", 调整=[dict(材质=[k], 修改=dict(虹彩=dict(光弧=0.31)))]))
        self.assertEqual(next.apply(k, first), dict(first, 虹彩=dict(first["虹彩"], 光弧=0.31)))

    def test_identity(self):
        for fn, key in [(root_settings, "发丝"), (aperture_settings, "虹膜")]:
            a = fn(key, {})
            self.assertEqual(a, fn(key, a))
            for arg in (None, 0.5, "", []):
                self.assertRaises(ValueError, fn, key, arg)

    def test_untouched(self):
        for v in self.source.values():
            self.assertEqual(v, recipe(v))
            self.assertNotIn("根梢", v)
            self.assertNotIn("虹彩", v)


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Multi)
    )
    if not result.wasSuccessful():
        raise ValueError("复调验证失败")
    return dict(复调自测=result.testsRun)
