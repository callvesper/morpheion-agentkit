"""Evidence, not terminology, determines the next measurement or tool."""

import copy
from morpheion_core import json_io as json
import os
import subprocess
from runtime_paths import command as cli_command
import tempfile
import unittest
from pathlib import Path

from command_catalog import COMMANDS
from diagnosis import ACTIONS, METRICS, SCHEMA, diagnose, example
from interface import dispatch
from planning import plan
from storage import ROOT


def reading(metric, value, phase="rest", scope="region", **bounds):
    return dict(scope=scope, phase=phase, metric=metric, value=value, unit=METRICS[metric][0], **bounds)


def decision(*rows, **kwargs):
    return plan(dict(schema=SCHEMA, readings=list(rows), **kwargs))


def rule(data):
    return data["步骤"][0]["规则"]


class Numeric(unittest.TestCase):
    def test_comparable_states(self):
        case = example()
        self.assertEqual(rule(plan(case)), "coupled")
        case["readings"][1]["value"] = 1.6
        self.assertEqual(rule(plan(case)), "strain")
        case["readings"][1]["value"] = 1.1
        case["readings"][1]["scope"] = "unrelated"
        self.assertEqual(rule(plan(case)), "motion_samples")
        case["readings"][1]["scope"] = "patch-01"
        case["readings"][1]["max"] = 1.6
        self.assertEqual(rule(plan(case)), "motion_samples")
        case["readings"][1]["max"] = 1.5
        case["readings"][-1]["value"] = 1.5
        self.assertEqual(rule(plan(case)), "verify")
        case["readings"][-1]["value"] = 1.55
        case["readings"] = case["readings"][:-2] + case["readings"][-1:]
        self.assertEqual(rule(plan(case)), "motion_samples")

    def test_terms_never_change_outcome(self):
        for name in ("x", "屈膝", "黑线和高跟鞋", "log.obj", "袖口穿手"):
            a = reading("outline", 0.4, scope=name, max=0.5)
            b = reading("outline", 1.7, "pose", name, max=0.5)
            self.assertEqual(rule(decision(a, b)), "layers")
            a["value"] = 0.7
            self.assertEqual(rule(decision(a, b)), "outline")
            b["value"] = 0.2
            self.assertEqual(rule(decision(a, b)), "outline")

    def test_mode(self):
        x = reading("clearance", 0.1, min=0.2)
        for motion, expected in [("unknown", "mode"), ("gap", "contact"), ("fold", "flex")]:
            self.assertEqual(rule(decision(x, motion=motion)), expected)
        self.assertEqual(rule(decision(reading("strain", 1.04, max=1.0001), motion="rigid")), "rigid")
        self.assertEqual(rule(decision(reading("position", 0.8, "return", max=0.05))), "restore")

    def test_data_and_protection_win(self):
        a = reading("crease", 65, max=55)
        b = reading("thickness", None, min=10)
        c = reading("locked", 1.1, max=0.001)
        self.assertEqual(rule(decision(a, b)), "coverage")
        self.assertEqual(rule(decision(a, c, b)), "escape")
        self.assertEqual(rule(decision(b, c, a)), "escape")
        self.assertEqual(rule(decision(reading("outline", 0.3))), "limits")
        self.assertEqual(rule(decision(reading("normal", 45, max=15))), "shading")
        x = decision(a, reading("crease", 70, "holdout", max=55))
        self.assertEqual(x["步骤"][0]["证据数"], 2)
        self.assertEqual(x["步骤"][0]["依据"][0]["实测"], 70)
        self.assertTrue(decision(a, b)["步骤"][-1]["待前项解决"])

    def test_reject_bad_values(self):
        x = reading("surface", 0.2, max=0.1)
        for bad in (
            dict(x, value=True),
            dict(x, unit="m"),
            dict(x, phase="invented"),
            dict(x, value=float("nan")),
            dict(x, metric="guess"),
            dict(x, min=3),
            dict(x, scope=""),
            dict(x, comment="a"),
        ):
            with self.assertRaises(ValueError):
                decision(bad)
        with self.assertRaises(ValueError):
            decision(x, x)
        with self.assertRaises(ValueError):
            diagnose([{}])
        with self.assertRaises(ValueError):
            diagnose([{"schema": "test"}])
        with self.assertRaises(ValueError):
            diagnose([{"错误": "invalid", "统计": {}, "来源": 0, "校验": 0}])

    def test_templates(self):
        for name, (_, _, cmd, _) in ACTIONS.items():
            with self.subTest(rule=name):
                self.assertTrue(cmd.isascii())
                self.assertIn(cmd.split()[0], set(COMMANDS) | {"help"})
                dispatch(cmd.split(), lambda args: ({}, 0))

    def test_numeric_precedence_and_isolation(self):
        d = {
            "范围": "离线",
            "外形": [{"名称": "shoe", "缺测高度mm": [], "最大边差mm": 0.6, "超限": False}],
            "容差mm": 0.5,
        }
        self.assertEqual(rule(diagnose([d])), "outline")
        d["外形"][0]["最大边差mm"] = 0.1
        self.assertEqual(rule(diagnose([d])), "verify")
        d["外形"][0]["缺测高度mm"] = [25.0]
        self.assertEqual(rule(diagnose([d])), "view")
        partial = example()
        more = copy.deepcopy(partial)
        more["readings"] = more["readings"][:3]
        partial["readings"] = partial["readings"][3:]
        self.assertEqual(rule(diagnose([partial, more])), "motion_samples")

    def test_contact_prevents_false_completion(self):
        d = {
            "校验": "id",
            "来源": "source",
            "统计": {
                "时刻数": 1,
                "检查总数": 1,
                "失联累计": 0,
                "严格相穿对": 0,
                "异常对数": 0,
                "异常时刻数": 0,
                "通过": True,
            },
        }
        self.assertEqual(rule(diagnose([d])), "shape_check")
        d["统计"]["失联累计"] = 1
        self.assertEqual(rule(diagnose([d])), "contact")
        d["统计"]["失联累计"] = -1
        with self.assertRaises(ValueError):
            diagnose([d])


class Native(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.d = Path(temp.name)
        self.env = dict(os.environ, MORPHEION_AGENTKIT_LOG="1", MORPHEION_AGENTKIT_LOG_DIR=str(self.d / "logs"))

    def cli(self, *args, rc=0, stdin=None):
        p = subprocess.run(
            [*cli_command(ROOT), *args],
            cwd=self.d,
            env=self.env,
            input=stdin,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(p.returncode, rc, (args, p.stderr[-240:], p.stdout[-500:]))
        return json.loads(p.stdout)

    def test_replay_and_logging(self):
        sample = self.cli("plan", "--example")
        for r in sample["readings"]:
            r["scope"] = "sensitive-id"
        raw = json.dumps(sample)
        (self.d / "sensitive-file.json").write_text(raw)
        a = self.cli("plan", "--report", rc=1)
        self.assertIn("错误", a)
        x = self.cli("plan", "-", stdin=raw)
        self.assertEqual(x, self.cli("plan", "--input", "sensitive-file.json"))
        self.assertEqual(x, self.cli("plan", "鞋型", "--report", "sensitive-file.json"))
        self.assertEqual(x, self.cli("plan", raw))
        log = self.cli("status", "--log")
        self.assertEqual(log["实测首因"]["coupled"], 4)
        self.assertNotIn("sensitive", next((self.d / "logs").glob("*.jsonl")).read_text())
        for bad in ('{"x":1,"x":1}', '{"schema":NaN}', "{}"):
            self.cli("plan", "--report", "-", rc=1, stdin=bad)

    def test_real_overlap(self):
        self.cli("overlap", "--example", "sample")
        out = self.cli("overlap", "--audit", "sample/negative.json", "--verbose", "--next", rc=2)
        self.assertIs(out["通过"], False)
        self.assertEqual(rule(out["实测诊断"]), "coverage")
        for s in out["样本"]:
            for issue in s.get("异常", []):
                issue["原因"] = "任意措辞"
        out["下一步"] = "无依据的旧建议"
        (self.d / "test.json").write_text(json.dumps(out))
        for part, wanted in [("弯管", "flex"), ("塌陷", "coverage"), ("过平", "flex")]:
            r = self.cli("plan", "--report", "test.json", "--sample", part)
            self.assertEqual(rule(r), wanted)
        self.cli("plan", "--report", "test.json", "--sample", "unavailable", rc=1)
        ok = self.cli("joint", "--preflight", "sample/audit.json", "--next")
        self.assertEqual(rule(ok["实测诊断"]), "verify")

    def test_report_sequence(self):
        self.cli("protect", "--example", "data")
        checked = self.cli("protect", "data/recipe.json", "recheck", "--next")
        self.assertEqual(rule(checked["实测诊断"]), "shape_check")
        p = self.cli("plan", "--report", "recheck/result.json")
        self.assertEqual(p, checked["实测诊断"])
        self.cli("sections", "--example", "s")
        sec = self.cli("sections", "s/recipe.json", "cuts", "--next")
        self.assertEqual(rule(sec["实测诊断"]), "mode")
        result = self.cli("plan", "--report", "cuts/sections.json", "--report", "recheck/result.json")
        self.assertEqual(result["工具组合"], ["joint", "sections"])

    def test_coupled_measure_success_with_violations(self):
        coupled = self.cli("relay", "--coupled", "--example", "--measure", "--next")
        self.assertGreater(coupled["all"]["after"]["exceeded"], 0)
        self.assertEqual(rule(coupled["实测诊断"]), "coupled")
        self.assertNotIn("observations", coupled)
        # A saved compact result lacks the individual comparisons. Never trust its earlier advice.
        self.assertEqual(rule(self.cli("plan", "-", stdin=json.dumps(coupled))), "relay_detail")
        self.assertEqual(self.cli("status", "--log")["实测首因"], {"coupled": 1, "relay_detail": 1})

    def test_actual_shell(self):
        target = self.cli("outline", "--fit", str(ROOT / "samples/shell.json"))
        reference = json.dumps(target)
        target["轮廓"]["正"][2][2] += 2
        self.assertEqual(
            rule(
                self.cli("outline", reference, "--target", reference, "--tolerance", ".2", "--next")[
                    "实测诊断"
                ]
            ),
            "verify",
        )
        out = self.cli(
            "outline", json.dumps(target), "--target", reference, "--tolerance", ".2", "--next", rc=2
        )
        self.assertEqual(rule(out["实测诊断"]), "outline")
        self.assertAlmostEqual(out["实测诊断"]["步骤"][0]["依据"][0]["实测"], 2.0)
        self.assertEqual(
            rule(self.cli("outline", reference, "--target", reference, "--next")["实测诊断"]), "view"
        )

    def test_true_guard_exceeds(self):
        self.cli("protect", "--example", "parts")
        source = self.d / "parts/recipe.json"
        doc = json.loads(source.read_bytes())
        doc.setdefault("阈值", {})["新增角"] = 0.001
        doc["阈值"]["法线转角"] = 0.01
        source.write_text(json.dumps(doc))
        r = self.cli("protect", "parts/recipe.json", "check", "--next", rc=2)
        self.assertEqual(rule(r["实测诊断"]), "hinge")
        self.assertEqual(r["实测诊断"], self.cli("plan", "--report", "check/result.json"))
        self.assertEqual(rule(self.cli("plan", "-", stdin=json.dumps(r))), "protect_detail")

    def test_surface_and_cloth(self):
        trial = self.cli("detail", "--chord", "--example", "--trial", "--next")
        self.assertEqual(rule(trial["实测诊断"]), "review_fit")
        cloth = self.cli("cloth", "--example", "--motion", "--next")
        self.assertEqual(rule(cloth["实测诊断"]), "cloth_limits")
        stats = self.cli("contact", "--balance", "--example", "--next")
        self.assertEqual(rule(stats["实测诊断"]), "shape_check")


if __name__ == "__main__":
    unittest.main()
