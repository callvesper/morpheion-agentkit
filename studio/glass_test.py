"""Repeatable transmission and layer checks outside Blender."""

import unittest
from copy import deepcopy

from morpheion_agentkit.glass_case import example
from morpheion_agentkit.grade import Adjustment
from morpheion_agentkit.pigment import recipe
from morpheion_agentkit.transmission import options
from glass_study import contrast


class Optics(unittest.TestCase):
    def setUp(self):
        self.glass = dict(样式="晶片", UV="次面", 不透明度=0.4, 透光=dict(类型="薄玻璃"))
        self.veil = dict(样式="织物", UV="布面", 不透明度=0.3, 透光=dict(类型="纱"))
        self.spec = example()["配方"]
        self.samples = {}
        for k in ("原片", "改后"):
            a = dict(无遮=0.1, 金属=0.27, 玻璃=0.11, 纱=0.18, 加密=0.3)
            b = dict(a, 无遮=0.7)
            if k == "改后":
                b.update(玻璃=0.41, 纱=0.54, 加密=0.31)
            for light, values in [("暗", a), ("亮", b)]:
                self.samples[k + light] = dict(线性亮度=values)

    def test_defaults(self):
        a = recipe(self.glass)
        self.assertEqual(a["透明方式"], "混合")
        self.assertEqual(a["透光"]["类型"], "薄玻璃")
        self.assertEqual(recipe(a), a)
        self.assertEqual(recipe(recipe(self.veil)), recipe(self.veil))

    def test_siblings(self):
        self.assertEqual(recipe(dict(self.glass, 样式="花瓣"))["透光"], recipe(self.glass)["透光"])
        self.assertEqual(recipe(dict(self.veil, 样式="轻纱"))["透光"], recipe(self.veil)["透光"])

    def test_old(self):
        self.assertNotIn("透光", recipe(dict(样式="织物", UV="a")))
        self.assertEqual(recipe(dict(样式="轻纱", UV="a", 不透明度=0.43))["透明方式"], "混合")

    def test_forbid_opaque(self):
        for q in (self.glass, self.veil):
            with self.assertRaises(ValueError):
                recipe(dict(q, 不透明度=1.0))

    def test_bad_type(self):
        for kind in ("皮肤", "金属", "发丝", "织物", "轻纱"):
            with self.assertRaises(ValueError):
                options(kind, self.glass["透光"])
        with self.assertRaises(ValueError):
            recipe(dict(self.veil, 样式="花瓣"))

    def test_wrong_data(self):
        for value in (False, [], {}, None, {"类型": "雾"}):
            with self.assertRaises(ValueError):
                recipe(dict(self.veil, 透光=value))

    def test_mixed_fields(self):
        with self.assertRaises(ValueError):
            options("晶片", dict(类型="薄玻璃", 丝量=1.0))
        with self.assertRaises(ValueError):
            options("轻纱", dict(类型="纱", 折射率=1.2))

    def test_colors(self):
        with self.assertRaises(ValueError):
            options("晶片", dict(类型="薄玻璃", 透色="明黄"))

    def test_boundaries(self):
        for item in (
            dict(花数=True),
            dict(花数=2.5),
            dict(丝量=1.1),
            dict(透散=0.95),
            dict(起伏=float("nan")),
            dict(纱密=0.11),
            dict(合成="相加"),
            dict(绣线=-0.1),
        ):
            with self.assertRaises(ValueError):
                options("织物", dict(类型="纱", **item))

    def test_material_energy(self):
        for item in (
            dict(折射率=1.0),
            dict(玻璃量=0),
            dict(柔光=2.1),
            dict(粗糙=0.001),
            dict(梢透=-0.01),
            dict(雾面=1.1),
        ):
            with self.assertRaises(ValueError):
                options("花瓣", dict(类型="薄玻璃", **item))

    def test_sides(self):
        optic = options("轻纱", dict(类型="纱", 收边=[0.1, 0.31, 0.67], 镶边=0.52))
        self.assertEqual(optic["镶边"], 0.52)
        self.assertEqual(optic["收边"], [0.1, 0.31, 0.67])
        self.assertEqual(options("轻纱", optic), optic)
        with self.assertRaises(ValueError):
            options("晶片", dict(类型="薄玻璃", 镶边=0.52))

    def test_lower(self):
        for params in (
            dict(镶边=2),
            dict(收边=[0.2, 0.2, 0.1]),
            dict(收边=[0.4, 0.1, 0.3]),
            dict(收边=[0.3, 0.7, 1.2]),
        ):
            with self.assertRaises(ValueError):
                options("织物", dict(类型="纱", **params))

    def test_band(self):
        for band in ([], None, [0, 1], [1, 0, 0.5], [0.4, 0.4001, 0.25], [0, 0.5, 1.1]):
            with self.assertRaises(ValueError):
                options("织物", dict(类型="纱", 加密=band))
        with self.assertRaises(ValueError):
            options("织物", dict(类型="纱", 加密轴="运动高度"))

    def test_compositing(self):
        spec = dict(self.glass, 透光=dict(类型="薄玻璃", 合成="抖动"))
        self.assertEqual(recipe(spec)["透明方式"], "抖动")
        with self.assertRaises(ValueError):
            recipe(dict(spec, 透明方式="混合"))
        self.assertEqual(recipe(dict(spec, 透光=dict(类型="薄玻璃", 合成="叠显")))["透明方式"], "混合")

    def test_revise(self):
        a = recipe(self.glass)
        b = Adjustment(self.spec).apply("弯片", a)
        prev = deepcopy(b)
        update = Adjustment(
            dict(名称="换合成", 调整=[dict(材质=["弯片"], 修改=dict(透光=dict(合成="抖动")))])
        )
        c = update.apply("弯片", b)
        self.assertEqual(b, prev)
        self.assertEqual(c["透光"], dict(prev["透光"], 合成="抖动"))
        self.assertEqual(c["透明方式"], "抖动")
        self.assertEqual(c["UV"], a["UV"])

    def test_fork(self):
        row = self.spec["调整"][0]
        row["分槽"] = dict(另名="新片", 槽位=[["左叶", 0]])
        plan = Adjustment(self.spec)
        base = recipe(dict(样式="花瓣", UV="瓣"))
        self.assertEqual(plan.routes.sources["新片"], "弯片")
        self.assertEqual(plan.apply("新片", base)["透光"]["粗糙"], 0.25)
        self.assertNotIn("透光", base)

    def test_controls(self):
        doc = deepcopy(self.spec)
        doc["调整"][0]["修改"]["透光"]["类型"] = "纱"
        with self.assertRaises(ValueError):
            Adjustment(doc).apply("弯片", self.glass)

    def test_exposure_preserves(self):
        doc = dict(名称="只调曝光", 调整=[dict(材质=["布"], 修改={})], 曝光EV=-0.5)
        a = recipe(self.veil)
        b = Adjustment(doc).apply("布", a)
        self.assertEqual(a["透光"], b["透光"])
        self.assertLess(b["明度"], a["明度"])

    def test_reading(self):
        trial = contrast(self.samples)["改后"]
        self.assertAlmostEqual(trial["玻璃"], 0.5)
        self.assertAlmostEqual(trial["纱"], 0.6)
        self.assertLess(trial["加密"], 0.02)

    def test_require_contrast(self):
        self.samples["原片亮"]["线性亮度"]["无遮"] = 0.31
        with self.assertRaises(ValueError):
            contrast(self.samples)

    def test_require_opaque_metal(self):
        self.samples["改后亮"]["线性亮度"]["金属"] = 0.42
        with self.assertRaises(ValueError):
            contrast(self.samples)

    def test_require_background(self):
        self.samples["原片亮"]["线性亮度"]["玻璃"] = 0.53
        with self.assertRaises(ValueError):
            contrast(self.samples)

    def test_require_transmission(self):
        for k, val in (("加密", 0.61), ("纱", 0.19), ("玻璃", 0.11)):
            samples = deepcopy(self.samples)
            samples["改后亮"]["线性亮度"][k] = val
            with self.assertRaises(ValueError):
                contrast(samples)


def run():
    x = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(Optics))
    if not x.wasSuccessful():
        raise ValueError("透光测试失败")
    return dict(透光自测=x.testsRun)
