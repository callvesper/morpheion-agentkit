"""Pure tests for palette changes. Can run before opening any Blender file."""

import unittest
from copy import deepcopy

from morpheion_agentkit.grade import Adjustment, shading, sheen
from morpheion_agentkit.grade_case import example, sample
from morpheion_agentkit.paint_case import programs
from morpheion_agentkit.pigment import recipe


def change(key, delta, ev=0.0):
    return Adjustment(dict(名称="细调", 调整=[dict(材质=[key], 修改=delta)], 曝光EV=ev))


class TestGrade(unittest.TestCase):
    def setUp(self):
        self.raw = programs(sample())
        self.doc = example()["配方"]
        self.plan = Adjustment(self.doc)

    def amend(self, key, **changes):
        return change(key, changes).apply(key, self.raw[key])

    def test_explicit(self):
        self.assertEqual(set(self.plan.updates), {"发丝", "柔光", "虹膜", "金属", "珠玉"})
        with self.assertRaisesRegex(ValueError, "未列"):
            self.plan.apply("轻纱", self.raw["轻纱"])

    def test_pure(self):
        prior = deepcopy(self.raw)
        original = deepcopy(self.doc)
        for k in self.plan.updates:
            result = self.plan.apply(k, self.raw[k])
            self.assertEqual(recipe(result), result)
            self.assertEqual(result["UV"], self.raw[k]["UV"])
            self.assertEqual(result["样式"], self.raw[k]["样式"])
            self.assertNotEqual(result, self.raw[k])
        self.assertEqual(prior, self.raw)
        self.assertEqual(original, self.doc)

    def test_immutable_source(self):
        self.doc["调整"][0]["修改"]["丝光"]["强度"] = 2.4
        self.assertAlmostEqual(self.plan.apply("发丝", self.raw["发丝"])["丝光"]["强度"], 0.34)

    def test_shared(self):
        for name in ["金属", "珠玉"]:
            r = self.plan.apply(name, self.raw[name])
            self.assertEqual(r["纹色"].lower(), "#bfe7fb")
            self.assertEqual(r["明度"], 1.18)
        self.assertIsNot(self.plan.updates["金属"], self.plan.updates["珠玉"])

    def test_ev(self):
        for ev in [0.5, -0.75, 1.0, -4.0]:
            result = change("柔光", {}, ev).apply("柔光", self.raw["柔光"])
            self.assertAlmostEqual(result["明度"], 2**ev)
        self.assertAlmostEqual(
            change("金属", {"明度": 0.7}, 1).apply("金属", self.raw["金属"])["明度"], 1.4
        )

    def test_ev_limits(self):
        for ev in [True, float("nan"), 5.0, 4.0, -4.001]:
            with self.assertRaises(ValueError):
                change("发丝", {}, ev).apply("发丝", self.raw["发丝"])

    def test_reject_missing(self):
        for raw in [
            None,
            [],
            {},
            dict(名称="", 调整=[]),
            dict(self.doc, 调整=[]),
            dict(self.doc, 曝光=1),
            dict(self.doc, 调整=self.doc["调整"] * 2),
        ]:
            with self.assertRaises(ValueError):
                Adjustment(raw)
        with self.assertRaisesRegex(ValueError, "没有变化"):
            self.amend("发丝")

    def test_targets(self):
        for names in [[""], ["发丝"] * 2, [], ["项" + str(i) for i in range(129)], "发丝", [False]]:
            with self.assertRaises(ValueError):
                Adjustment(dict(self.doc, 调整=[dict(材质=names, 修改={})]))

    def test_keep_uv(self):
        for field in ["UV", "样式", "纹路", "透明方式", "槽", "默认材质"]:
            with self.assertRaises(ValueError):
                change("发丝", {field: "新值"})

    def test_eye(self):
        k = "虹膜"
        prev = self.raw[k]["眼球"]
        r = self.amend(k, 眼球=dict(光点=[[0.3, 0.1, 0.12, 1.2]]))["眼球"]
        self.assertEqual(dict(r, 光点=prev["光点"]), prev)
        for item in [
            dict(瞳孔比例=0.38),
            dict(角度=[1, 0]),
            dict(光点=[[0, 1, 0, 0]]),
            dict(光点=[[0, 1, 0.1, 1]] * 9),
            dict(瞳色="淡蓝"),
        ]:
            with self.assertRaises(ValueError):
                self.amend(k, 眼球=item)
        with self.assertRaises(ValueError):
            self.amend("发丝", 眼球=dict(瞳色="#ff1122"))

    def test_spot(self):
        r = self.amend("柔光", 色层={"雾点": {"明度": 0.7}})
        self.assertEqual(r["色层"], [dict(self.raw["柔光"]["色层"][0], 明度=0.7)])
        for v in [
            {"雾点": {"中心mm": [0, 0, 0]}},
            {"雾点": {"镜像": False}},
            {"缺失": {}},
            [],
            {"雾点": None},
        ]:
            with self.assertRaises(ValueError):
                self.amend("柔光", 色层=v)

    def test_order(self):
        plan = change("发丝", dict(丝光=dict(强度=0.17), 光阶=dict(暗调量=0.21)))
        a = self.plan.apply("发丝", self.raw["发丝"])
        b = plan.apply("发丝", a)
        self.assertEqual(b["丝光"], dict(a["丝光"], 强度=0.17))
        self.assertEqual(b["光阶"], dict(a["光阶"], 暗调量=0.21))

    def test_sheen(self):
        self.assertEqual(sheen("发丝", {}), sheen("发丝", sheen("发丝", {})))
        for s in [dict(强度=4), dict(细带=0), dict(偏角=0.7), dict(压纹=1.1), dict(光泽=0.13)]:
            with self.assertRaises(ValueError):
                self.amend("发丝", 丝光=s)
        with self.assertRaises(ValueError):
            self.amend("轻纱", 丝光={})

    def test_shading(self):
        self.assertEqual(shading({}), shading(shading({})))
        for s in [
            dict(分界=0),
            dict(过渡=0),
            dict(暗调="#000"),
            dict(描边=-1),
            dict(反光=float("inf")),
            dict(边幂=50),
            dict(刹车=True),
        ]:
            with self.assertRaises(ValueError):
                self.amend("金属", 光阶=s)

    def test_all(self):
        for k, p in self.raw.items():
            r = self.amend(k, 光阶={"边色": "#aa4326", "描边": 0.12})
            self.assertEqual(r["光阶"]["描边"], 0.12)
            self.assertEqual({a: b for a, b in r.items() if a != "光阶"}, p)

    def test_coupled(self):
        for s in [
            dict(光源轴=[0, 0, 0]),
            dict(明度=True),
            dict(不透明度=0.0),
            dict(明度=float("nan")),
            dict(暗色="#pp11qd"),
        ]:
            with self.assertRaises(ValueError):
                self.amend("发丝", **s)


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestGrade)
    )
    if not result.wasSuccessful():
        raise ValueError("调色自测失败")
    return dict(调色测试=result.testsRun)
