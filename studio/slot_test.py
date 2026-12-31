"""Palette routing rules independent of any model and Blender runtime."""

import unittest
from copy import deepcopy

from morpheion_agentkit.grade import Adjustment
from morpheion_agentkit.grade_slot import expand, selection
from morpheion_agentkit.slot_case import ORDER, example
from slot_cli import by_member


class TestSlot(unittest.TestCase):
    def setUp(self):
        self.doc = example()["配方"]
        self.base = dict(
            材质={k: {} for k in ORDER["中珠"]},
            对象={
                o: dict(覆盖={str(i): k for i, k in enumerate(items)}, 原件=["底"] * 3)
                for o, items in ORDER.items()
            },
        )
        self.original = deepcopy(self.base)
        self.row = self.doc["调整"][0]
        self.part = self.row["分槽"]

    def tearDown(self):
        self.assertEqual(self.base, self.original)

    def rejects(self):
        with self.assertRaises(ValueError):
            Adjustment(self.doc).routes.resolve(self.base)

    def test_by_name(self):
        spec = by_member()["配方"]
        before = deepcopy(spec)
        self.assertEqual(self.doc, expand(self.base, spec))
        self.assertEqual(spec, before)

    def test_slots(self):
        adj = Adjustment(self.doc)
        objects, slots = adj.routes.resolve(self.base)
        self.assertEqual(len(slots), 3)
        self.assertEqual(objects["右珠"]["覆盖"], {"0": "银环", "1": "雾玉", "2": "朱釉"})
        self.assertEqual(objects["左珠"], self.base["对象"]["左珠"])
        self.assertEqual(adj.routes.report(self.base)["保护槽数"], 6)
        self.assertEqual(adj.routes.direct, set())
        self.assertEqual(adj.routes.sources, {"银环": "铜环", "朱釉": "翠釉"})

    def test_combined(self):
        self.doc["调整"].append(dict(材质=["翠釉"], 修改=dict(基色="#63479b")))
        route = Adjustment(self.doc).routes
        objects, slots = route.resolve(self.base)
        self.assertEqual(len(slots), 4)
        self.assertEqual(route.report(self.base)["保护槽数"], 5)
        self.assertEqual(route.direct, {"翠釉"})
        self.assertEqual(objects["左珠"]["覆盖"]["0"], "翠釉")

    def test_split_only(self):
        from morpheion_agentkit.pigment import recipe

        self.row["修改"] = {}
        p = recipe(dict(样式="珠玉"))
        self.assertEqual(Adjustment(self.doc).apply("朱釉", p), p)
        del self.row["分槽"]
        self.assertRaises(ValueError, Adjustment(self.doc).apply, "翠釉", p)

    def test_two_forks(self):
        self.part["槽位"].pop()
        self.doc["调整"].append(dict(材质=["翠釉"], 分槽=dict(另名="第三色", 槽位=[["右珠", 2]]), 修改={}))
        route = Adjustment(self.doc).routes
        self.assertEqual(route.sources["第三色"], "翠釉")
        self.assertEqual(len(route.resolve(self.base)[1]), 3)

    def test_count(self):
        self.base["材质"].update({str(i): {} for i in range(156)})
        self.assertRaises(ValueError, Adjustment(self.doc).routes.resolve, self.base)
        self.base = self.original

    def test_removes_source(self):
        self.part["槽位"].append(["左珠", 0])
        self.rejects()

    def test_ambiguous(self):
        self.row["材质"].append("铜环")
        self.rejects()

    def test_no_overlaps(self):
        self.part["槽位"].append(["右珠", 0])
        self.rejects()

    def test_repeated(self):
        self.part["槽位"].append(["中珠", 1])
        self.rejects()

    def test_input(self):
        for address in (
            [["右珠", 1]],
            [["右珠", -1]],
            [["右珠", False]],
            [["未知", 1]],
            [["", 0]],
            [["左珠", "0"]],
            [],
            [{}],
        ):
            self.part["槽位"] = address
            self.rejects()

    def test_name(self):
        for alias in ("", "朱  ", "铜环", "翠釉", "银环", None):
            self.part["另名"] = alias
            self.rejects()

    def test_no_forward(self):
        self.row["材质"] = ["银环"]
        self.rejects()

    def test_members(self):
        for names in ([], ["左珠", "左珠"], ["右珠", "未知"], "右珠", [[0]]):
            self.assertRaises(ValueError, selection, self.base, names, "翠釉", "分色", {})

    def test_missing(self):
        b = deepcopy(self.base)
        b["对象"]["左珠"]["覆盖"]["0"] = "铜环"
        self.assertRaises(ValueError, selection, b, ["左珠", "右珠"], "翠釉", "分色", {})

    def test_two_slots(self):
        b = deepcopy(self.base)
        b["对象"]["左珠"]["覆盖"]["8"] = "翠釉"
        row = selection(b, ["右珠", "左珠"], "翠釉", "分色", {})
        self.assertEqual(row["分槽"]["槽位"], [["右珠", 2], ["左珠", 0], ["左珠", 8]])

    def test_explicit(self):
        request = by_member()["配方"]
        request["调整"][0]["分槽"]["槽位"] = []
        self.assertRaises(ValueError, expand, self.base, request)

    def test_keep_coordinates(self):
        self.row["修改"]["UV"] = "别的"
        self.rejects()

    def test_normal(self):
        adj = Adjustment(dict(名称="全件", 调整=[dict(材质=["雾玉"], 修改=dict(明度=0.9))]))
        data, slots = adj.routes.resolve(self.base)
        self.assertEqual(self.base["对象"], data)
        self.assertEqual(len(slots), 3)
        self.assertEqual(adj.routes.report(self.base), {})


def run():
    x = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(TestSlot))
    if not x.wasSuccessful():
        raise ValueError("分槽测试失败")
    return dict(分槽自测=x.testsRun)
