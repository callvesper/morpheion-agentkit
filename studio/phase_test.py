"""Independent numerical checks for explicit clocks, identities, units and real chain receipts."""

import math
import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.flex_case import example as sample
from morpheion_agentkit.phase import chain_plan, compare, tracked
from morpheion_agentkit.pose import stamp
from phase_cli import command, example, measured


class Cases(unittest.TestCase):
    def setUp(self):
        self.x = example()

    def invalid(self, **kw):
        self.assertRaises(ValueError, compare, dict(self.x, **kw))

    def test_named_values(self):
        data = compare(self.x, True)
        self.assertEqual(data["列序"], ["弯角", "外移"])
        self.assertEqual(data["汇总"]["外移"]["单位"], "mm")
        np.testing.assert_allclose(data["参照中位"], [[0, 0], [30, 1.5], [60, 3], [80, 4.5], [100, 6]])
        self.assertEqual(data["汇总"]["外移"]["当前"]["峰差"], 0.0)

    def test_row_permutation(self):
        data = compare(self.x, True)
        self.x["列"].reverse()
        self.assertEqual(compare(self.x, True)["汇总"], data["汇总"])

    def test_measure_separately(self):
        self.x["参照"][0]["数据"]["外移"][1] = 0.0
        self.x["参照"][1]["数据"]["外移"][1] = 6.0
        r = compare(self.x, True)
        q = r["汇总"]["外移"]["当前"]
        # Median trace matches exactly. Neither individual record does.
        self.assertAlmostEqual(q["均方根差中位"], math.sqrt(13.5 / 5))
        self.assertAlmostEqual(q["平均绝对差中位"], 1.2)
        self.assertEqual(q["峰差时刻"], 6)
        self.assertEqual(q["峰差"], 3.0)

    def test_scale(self):
        r = compare(self.x, True)
        self.x["当前"]["弯角"] = [100 - y for y in self.x["当前"]["弯角"]]
        flip = compare(self.x, True)
        self.assertNotEqual(r["当前"], flip["当前"])
        self.assertEqual(flip["当前"][-1][0], -100)

    def test_origin(self):
        row = compare(self.x, True)
        self.x["当前"]["外移"] = [x + 50 for x in self.x["当前"]["外移"]]
        self.assertEqual(compare(self.x, True)["汇总"], row["汇总"])

    def test_raw(self):
        self.x["列"][1]["读法"] = "原值"
        q = compare(self.x)["汇总"]["外移"]["当前"]
        self.assertEqual(q["均方根差中位"], 2)
        self.assertEqual(q["平均绝对差中位"], 2)

    def test_pre_normalized(self):
        self.x["列"][1].update(单位="比例", 读法="原值")
        for x in self.x["参照"]:
            x["数据"]["外移"] = [0, 0.5, 1]
        self.x["当前"]["外移"] = [0.0, 0.25, 0.5, 0.75, 0.98]
        q = compare(self.x, True)
        self.assertEqual(q["汇总"]["外移"]["单位"], "百分点")
        self.assertAlmostEqual(q["汇总"]["外移"]["当前"]["峰差"], 2.0)
        self.x["当前"]["外移"][-1] = 100
        self.invalid()

    def test_reference_nonuniform(self):
        self.x["参照"][0]["时刻"] = [10, 11, 14]
        q = compare(self.x, True)
        self.assertAlmostEqual(q["上界"][1][1], 3.0)
        self.assertAlmostEqual(q["下界"][1][1], 1.5)

    def test_reversed(self):
        forward = compare(self.x, True)
        self.x["时刻"].reverse()
        for q in self.x["参照"]:
            q["时刻"].reverse()
        alt = compare(self.x, True)
        self.assertEqual(alt["进度"], forward["进度"])
        self.assertEqual(alt["参照中位"], forward["参照中位"])

    def test_missing_control(self):
        del self.x["校准"]
        self.assertFalse(compare(self.x)["校准已声明"])

    def test_no_old(self):
        del self.x["原轨"]
        r = compare(self.x, True)
        self.assertNotIn("原轨", r)
        self.assertNotIn("均方根差下降数", r["汇总"]["弯角"])

    def test_no_side_effects(self):
        old = deepcopy(self.x)
        self.assertEqual(compare(self.x)["输入"], stamp(self.x))
        compare(self.x, True)
        self.assertEqual(old, self.x)

    def test_overlapping_ids(self):
        self.invalid(校准=["乙"])
        self.invalid(校准=["原", "原"])
        self.x["参照"][0]["编号"] = "乙"
        self.invalid()

    def test_duplicate_column(self):
        self.x["列"][1]["名称"] = "弯角"
        self.invalid()

    def test_unnamed(self):
        self.invalid(当前=[[0, 3]] * 5)
        del self.x["当前"]["外移"]
        self.invalid()

    def test_extra_column(self):
        self.x["参照"][1]["数据"]["第三列"] = [1, 2, 3]
        self.invalid()

    def test_short(self):
        self.invalid(时刻=[1, 2])
        self.x["参照"][0]["时刻"] = [1, 2]
        self.invalid()

    def test_grid(self):
        self.invalid(时刻=[0, 1, 3, 4, 5])
        self.invalid(时刻=[0, 1, 2, 3, 3])
        self.invalid(时刻=[1, 2, 3, 2, 1])
        self.invalid(时刻=[True, 2, 3, 4, 5])
        self.invalid(时刻=[0, 1, 2, 3, float("nan")])

    def test_zero_span(self):
        self.x["参照"][1]["数据"]["弯角"] = [10, 10, 10]
        self.invalid()

    def test_bad_value(self):
        for value in (None, "2", True, -math.inf, math.inf, math.nan):
            self.x["当前"]["外移"][1] = value
            self.invalid()

    def test_unwrap(self):
        for values in ([0, 180, 177], [30, 178, -177]):
            self.x["参照"][0]["数据"]["弯角"] = values
            self.invalid()

    def test_unit(self):
        self.x["列"][0]["单位"] = "弧度"
        self.invalid()
        self.x["列"][0]["单位"] = "比例"
        self.invalid()

    def test_receipt_key(self):
        self.invalid(来源="未声明")
        self.x["参照"][1]["来源"] = "  "
        self.invalid()

    def test_clock_limit(self):
        self.invalid(时刻=list(range(8194)))
        self.invalid(参照=self.x["参照"] * 65)

    def test_guided(self):
        self.assertEqual(command(["--示例"])[0], example())
        self.assertEqual(command(["--示例"], True)[0], compare(self.x, True))
        self.assertRaises(ValueError, command, ["--量链", "1.blend"])

    def test_chain_input(self):
        for case in ("屈肘", "斜指节", "弯膝", "屈踝"):
            raw = command(["--量表示例", case])[0]
            doc = chain_plan(raw)
            self.assertEqual(doc["列"][0]["单位"], "mm")
            self.assertEqual(doc["列"][1]["单位"], "度")
            self.assertAlmostEqual(doc["参照"][1]["数据"]["弯角"][-1], 90.0)
            self.assertLess(doc["参照"][1]["数据"]["外移"][-1], 3.0)

    def test_bad_chain(self):
        for key, value in (("量", "股旋"), ("关节", "无"), ("名称", "弯角"), ("读法", "投影")):
            raw = measured(sample())
            raw["相位"]["列"][0][key] = value
            self.assertRaises(ValueError, chain_plan, raw)

    def test_bad_clock(self):
        raw = measured(sample())
        for values in ([1.0, 2], [1, 2], [1, 8194], [5, 5]):
            raw["相位"]["时段"] = values
            self.assertRaises(ValueError, chain_plan, raw)

    def test_tracker_fingerprints(self):
        raw = measured(sample())
        rows = [[i, {"关节试片": {"中心偏离mm": i * 0.1, "屈伸度": i * 3.0}}] for i in range(1, 10)]
        trace = dict(
            写入=False, 输入=stamp(raw["配方"]), 逐帧=rows, 轨迹=stamp(rows), 采样数=len(rows), 每秒帧数=24
        )
        r = tracked(raw, trace)
        self.assertEqual(r["采样数"], 9)
        self.assertNotIn("原轨", r["汇总"]["外移"])
        for bad in (dict(轨迹=""), dict(输入=""), dict(采样数=8), dict(写入=True), dict(每秒帧数=30)):
            self.assertRaises(ValueError, tracked, raw, trace, dict(trace, **bad))
        raw["相位"]["时段"] = [2, 10]
        self.assertRaises(ValueError, tracked, raw, trace)


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Cases)
    )
    if not result.wasSuccessful():
        raise ValueError("相位自测未通过")
    return dict(相位自测=result.testsRun)
