"""Exercise report readers against public wire JSON and the CLI alias codec."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from report_view import command, summarize
from storage import ROOT, canonical
from runtime_paths import resolve


def view(path, *args):
    value, code = command([str(path), *args])
    assert code == 0
    return json.loads(canonical(value))


class ReportView(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="report 复验 ")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.report = self.write("current", {
            "passed": False,
            "issues": [{"code": "OUT_OF_BOUNDS", "path": "a/α"}],
            "geometry": {"vertices": 42, "self_intersections": 0},
            "measurement_diagnosis": {"recommended_tool": "outline"},
            "regions": [{"name": "腰", "peak_mm": 0.8}, {"name": "腕", "peak_mm": 0.03}],
            "artifacts": {"project": "editable.blend", "views": ["a.png", "b.webp"]},
            "sha256": {"c.jpg": "123"},
        })

    def write(self, name, obj):
        f = self.folder / (name + ".json")
        f.write_text(json.dumps(obj, allow_nan=False), encoding="utf-8")
        return f

    def test_summary_and_diagnosis(self):
        expected = json.loads(self.report.read_bytes())
        summary = view(self.report)["summary"]
        self.assertEqual(summary, summarize(expected))
        self.assertLessEqual(len(canonical(summary)), 2000)
        rows = {r["pointer"]: r["value"] for r in summary["items"]}
        self.assertIs(rows["/passed"], False)
        self.assertEqual(rows["/measurement_diagnosis/recommended_tool"], "outline")
        self.assertEqual(rows["/geometry/self_intersections"], 0)
        self.assertEqual(rows["/artifacts/project"], "editable.blend")
        self.assertEqual(rows["/issues/0/code"], "OUT_OF_BOUNDS")
        self.assertNotIn("passed", summarize({"opaque": 12}))
        cmd = summarize({"advice": "inspect --delivery file.blend --spec checks.json"})
        self.assertEqual(cmd["items"][0]["kind"], "advice")
        rows = view(self.report, "--level", "diagnostic", "--pointer", "/regions/1")
        self.assertEqual(rows["items"], [dict(kind="metric", pointer="/regions/1/peak_mm", value=0.03)])
        rows = view(self.report, "--level", "diagnostic", "--pointer", "/passed")
        self.assertIs(rows["items"][0]["value"], False)
        visuals = view(self.report, "--level", "visual")
        self.assertTrue(visuals["references_only"])
        self.assertEqual([r["value"] for r in visuals["items"]], ["a.png", "b.webp", "c.jpg"])
        self.assertEqual(list(self.folder.iterdir()), [self.report])

    def test_raw_keys_and_pointer(self):
        doc = {"a/b": {"~1": [None, "名字", 0, -1.125, 2**68]}, "segments": 4,
               "__utf8_e799bd": {"dimensions": 7}, "": False}
        path = self.write("keys", doc)
        self.assertEqual(view(path, "--level", "raw")["data"], doc)
        for i, value in enumerate(doc["a/b"]["~1"]):
            self.assertEqual(view(path, "--level", "raw", "--pointer", f"/a~1b/~01/{i}")["data"], value)
        self.assertIs(view(path, "--pointer", "/", "--level", "raw")["data"], False)
        legacy = {"未知": {"分段": 1, "segments": 2}, "__utf8_invalid": 0}
        result = view(self.write("legacy", legacy), "--level", "raw")
        self.assertEqual(result["data_encoding"], "json-text")
        self.assertEqual(json.loads(result["data"]), legacy)

    def test_limits_and_resume(self):
        big = {"raw": ["x"] * 13000, "issues": ["\n" * 5000], "passed": False}
        projected = summarize(big)
        self.assertLessEqual(len(canonical(projected)), 2000)
        self.assertTrue(projected["scan_limited"] and projected["omitted"])
        self.assertTrue(any(r["value"] is False for r in projected["items"]))
        checks = [{"passed": True}] * 100 + [{"passed": False}]
        self.assertTrue(any(r["pointer"] == "/100/passed" for r in summarize(checks)["items"]))
        rows = ["长" * 1100] * 53
        path = self.write("long", rows)
        offset = 0
        seen = []
        while offset is not None:
            report = view(path, "--level", "detail", "--offset", str(offset), "--limit", "100")
            self.assertLess(len(canonical(report)), 5300)
            seen.extend(r["pointer"] for r in report["items"])
            offset = report["next_offset"]
        self.assertEqual(seen, ["/" + str(i) for i in range(len(rows))])
        self.assertEqual(view(path, "--level", "raw")["data"], rows)
        self.assertEqual(view(path, "--offset", "53")["items"], [])

    def test_compare(self):
        old = self.write("old", {"items": [False, "same", 2, None], "gone": 0})
        new = self.write("new", {"items": [0, "same", 3], "a/b": True})
        before = [p.read_bytes() for p in (old, new)]
        page = view(new, "--compare", str(old))
        changes = {row["pointer"]: row["change"] for row in page["items"]}
        self.assertEqual(changes, {"/items/0": "changed", "/items/2": "changed",
                                   "/items/3": "removed", "/a~1b": "added", "/gone": "removed"})
        self.assertEqual(page["before_sha256"], hashlib.sha256(before[0]).hexdigest())
        self.assertEqual(view(new, "--compare", str(old), "--pointer", "/gone")["items"][0]["before"], 0)
        self.assertEqual(view(new, "--compare", str(new))["items"], [])
        self.assertEqual(before, [p.read_bytes() for p in (old, new)])

    def test_invalid(self):
        for arg in (["--pointer", "invalid"], ["--pointer", "/regions/01"], ["--pointer", "/bad~"],
                    ["--pointer", "/regions/999"], ["--limit", "-1"], ["--offset", "1.0"],
                    ["--limit", "101"], ["--limit", "2", "--level", "raw"],
                    ["--level", "raw", "--compare", str(self.report)], ["--level", "missing"],
                    ["--level", "raw", "--level", "detail"], ["--unknown"]):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                view(self.report, *arg)
        for bad in ('{"x":0,"x":1}', "1e600", "NaN", "Infinity", "[] trailing"):
            self.report.write_text(bad)
            with self.assertRaises(ValueError):
                view(self.report)
        for name in ("-", "{}", str(self.folder), "missing.json"):
            with self.assertRaises(ValueError):
                view(name)

    def test_cli_without_blender(self):
        env = dict(os.environ, BLENDER=sys.executable, MORPHEION_AGENTKIT_LOG="0",
                   MORPHEION_AGENTKIT_PYTHON=resolve()[1])
        cmd = [sys.executable, "-I", "-B", ROOT / "runtime_paths.py", "report",
               self.report, "--level", "raw", "--pointer", "/regions/0"]
        raw = subprocess.check_output(cmd, env=env, cwd=self.folder, timeout=30)
        self.assertEqual(json.loads(raw)["data"], {"name": "腰", "peak_mm": .8})


if __name__ == "__main__":
    unittest.main()
