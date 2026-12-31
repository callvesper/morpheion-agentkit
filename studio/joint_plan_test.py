"""Exercise public plan routes and replay their independent trial commands."""

from morpheion_core import json_io as json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from cli import main
from interface import dispatch


def plan(words):
    result, status = dispatch(["plan", *words.split()], main)
    if status:
        raise AssertionError((words, result))
    return result


class JointPlanTest(unittest.TestCase):
    def test_discovery(self):
        topics = dispatch(["help", "plan"], main)[0]["topics"]
        self.assertTrue({"overlap", "knee", "joint", "joint-cases", "hinge"}.issubset(topics))
        for words in ("膝关节", "屈膝", "弯膝", "膝窝", "knee", "knee-flexion", "DEEP KNEE FLEXION"):
            with self.subTest(words=words):
                route = plan(words)
                self.assertEqual(route["部位"], ["膝"])
                self.assertEqual(route["复查入口"], "verify sections")
                self.assertIn("膝窝", route["步骤"][2]["检查"])
                self.assertTrue(
                    {"sections", "overlap", "joint", "flex", "hinge", "contact", "protect"}.issubset(
                        route["工具组合"]
                    )
                )
        for words in (
            "膝窝搭盖",
            "关节搭盖",
            "搭盖",
            "接触搭盖",
            "overlap",
            "knee overlap",
            "knee搭盖",
        ):
            with self.subTest(words=words):
                route = plan(words)
                self.assertEqual(route["运动方式"], "搭盖")
                self.assertEqual(route["建议"], "overlap --example sample")
                self.assertEqual(route["编辑入口"], "./cli help overlap")
                self.assertIn("fold-contact", [row["编号"] for row in route["案例"]])

    def test_intent_before_remedy(self):
        for words in (
            "膝盖坑洼",
            "关节有坑",
            "膝关节待判断",
            "关节接触",
            "膝窝禁止搭盖",
            "膝关节是否搭盖",
            "膝窝不允许搭盖",
            "刚性留隙关节",
            "knee no overlap",
            "joint overlap or gap",
            "knee overlap?",
            "肘关节不要留隙",
        ):
            with self.subTest(words=words):
                route = plan(words)
                self.assertTrue(route["只诊断"])
                self.assertEqual(route["运动方式"], "待判断")
                self.assertEqual(route["步骤"][0]["阶段"], "判别")
                self.assertEqual(route["步骤"][3]["运动方式"], "待判断")
                self.assertFalse(any("--project" in step["命令"] for step in route["步骤"]))
        for words, mode, field in (
            ("刚性关节", "刚性", "刚性误差mm"),
            ("knee rigid", "刚性", "刚性误差mm"),
            ("肘关节留隙", "留隙", "间隙两侧"),
            ("joint clearance", "留隙", "最小间距mm"),
            ("膝窝搭盖", "搭盖", "应搭盖"),
        ):
            with self.subTest(words=words):
                route = plan(words)
                self.assertEqual(route["运动方式"], mode)
                self.assertIn(field, route["步骤"][0]["检查"])
                self.assertEqual(route["步骤"][3]["运动方式"], mode)
        self.assertNotIn("joint", plan("刚性关节")["按症状选用"])

    def test_combined_motion(self):
        for words in ("屈肘时袖口穿手", "前臂旋转穿袖", "旋腕时袖子穿插", "elbow cuff collision"):
            route = plan(words)
            self.assertTrue(route["建议"].startswith("contact --scan"))
            self.assertIn("elbow-cuff", [item["编号"] for item in route["案例"]])
        for words in ("抬臂腋根压扁", "肩关节前伸", "肩膀前伸有坑洼"):
            route = plan(words)
            self.assertIn("figure", route["工具组合"])
            self.assertIn("肩峰", route["步骤"][2]["检查"])
        self.assertIn("allowance", plan("肩领边压短")["工具组合"])
        self.assertEqual(plan("屈肘叠加屈腕")["部位"], ["肘", "腕"])

    def test_no_specialist_regressions(self):
        for words, command in (
            ("关节滚滑", "flex"),
            ("关节弧", "flex"),
            ("关节压缩回传", "relay"),
            ("踝关节", "figure"),
            ("肩膀", "figure"),
            ("权重反求", "weights"),
            ("膝关节明暗台阶", "protect"),
            ("表面坑洼", "detail"),
            ("喇叭袖", "flare"),
            ("袖口搭盖", "flare"),
            ("搭盖袖子", "assembly"),
            ("成组刚性", "cohort"),
        ):
            self.assertEqual(plan(words)["建议"].split()[0], command, words)
        for words in ("胶合搭盖", "图层搭盖", "UV overlap", "及膝裙", "kneepad", "elbowroom"):
            self.assertNotIn("运动方式", plan(words), words)
        with self.assertRaises(ValueError):
            plan("joint-cases @asset")

    def test_index(self):
        rows = plan("joint-cases")["案例"]
        self.assertGreaterEqual(len(rows), 4)
        for row in rows:
            self.assertTrue(all(row[k] for k in ("症状", "失败", "成功", "复测", "工具")))
            self.assertEqual(plan("joint-cases " + row["编号"])["案例"], [row])
        for words, keep, drop in (
            ("joint-cases knee success", "成功", "失败"),
            ("关节案例 膝 失败", "失败", "成功"),
            ("膝窝搭盖反例", "失败", "成功"),
        ):
            found = plan(words)["案例"]
            self.assertTrue(found)
            for row in found:
                self.assertIn("膝", row["部位"])
                self.assertIn(keep, row)
                self.assertNotIn(drop, row)
        self.assertEqual(plan("joint-cases 袖口")["案例"][0]["编号"], "elbow-cuff")
        self.assertEqual(plan("joint-cases collar")["案例"][0]["编号"], "collar-edge")
        self.assertEqual(plan("joint-cases unknown")["案例"], [])
        for entry in plan("屈膝")["案例"]:
            self.assertEqual(plan(entry["查阅"].split(" ", 1)[1])["案例"][0]["编号"], entry["编号"])

    def test_machine_steps(self):
        route = plan("knee")
        steps = route["步骤"]
        self.assertEqual(steps[2]["轨迹"], steps[3]["轨迹"])
        self.assertEqual(steps[3]["轨迹"], "captured/track.npz")
        for cmd in [s["命令"] for s in steps] + steps[3]["同配方预检"]:
            self.assertTrue(cmd.isascii())
            dispatch(cmd.split(), lambda args: (args, 0))  # Parse only. No external model.
        for name in route["工具组合"]:
            self.assertEqual(dispatch(["help", name], main)[1], 0)

    def test_replay_examples(self):
        cli = str(Path(__file__).resolve().with_name("cli"))
        with TemporaryDirectory() as folder:

            def run(cmd, expected=0):
                p = subprocess.run([cli, *cmd.split()], cwd=folder, text=True, capture_output=True)
                self.assertEqual(p.returncode, expected, (cmd, p.stderr, p.stdout[:300]))
                return json.loads(p.stdout)

            route = run("plan 膝窝搭盖")
            case = run("plan joint-cases knee-arc")["案例"][0]
            results = {cmd: run(cmd) for cmd in route["示例步骤"]}
            for item in case["试片"]:
                cmd = item["命令"]
                report = results[cmd] if cmd in results else run(cmd, item["退出码"])
                if "通过" in item:
                    self.assertIs(report["通过"], item["通过"])
                if item["退出码"] == 2:
                    self.assertEqual(
                        {v["名"] for v in report["样本"] if v.get("通过") is False},
                        {"弯管", "塌陷", "过平"},
                    )
            for cmd in route["步骤"][3]["同配方预检"]:
                self.assertTrue(run(cmd.replace("audit.json", "sample/audit.json"))["通过"])


if __name__ == "__main__":
    unittest.main()
