"""Telemetry safety and accounting against raw, public CLI output."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from activity_cli import execute
from morpheion_core.activity import directory
from runtime_paths import command
from storage import ROOT


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.secret = "sensitive-PROJECT-NAME"
        env = patch.dict(os.environ, MORPHEION_AGENTKIT_LOG_DIR=str(self.work / "log"),
                         MORPHEION_AGENTKIT_LOG="1", MORPHEION_AGENTKIT_SESSION=self.secret)
        env.start()
        self.addCleanup(env.stop)

    def cli(self, *args, code=0):
        p = subprocess.run([*command(ROOT), *args], capture_output=True, cwd=self.work,
                           encoding="utf-8", timeout=30)
        self.assertEqual(p.returncode, code, (p.stdout[-600:], p.stderr[-300:]))
        self.assertNotIn(self.secret, p.stdout + p.stderr)
        if args[:1] == ("audit",):
            self.assertNotIn(str(self.work), p.stdout)

        def raw(pairs):
            for k, _ in pairs:
                self.assertTrue(k.isascii())
            return dict(pairs)
        return json.loads(p.stdout, object_pairs_hook=raw)

    def test_session_grouping(self):
        self.assertEqual(self.cli("audit")["totals"]["calls"], 0)
        self.assertFalse(directory().exists())
        self.cli("plan", "hip")
        self.cli("plan", "hip")
        self.cli("plan", self.secret)
        self.cli("not-a-command", self.secret, code=1)
        self.assertNotIn(self.secret, next(directory().glob("*.jsonl")).read_text())
        first = self.cli("audit", "--bottlenecks")
        self.assertEqual(first["totals"]["repeated"], 1)
        self.assertEqual(first["totals"]["unmatched"], 1)
        self.assertEqual(first["bottlenecks"]["by_repetition"][0]["tool"], "plan")
        self.assertEqual(first["tools"]["other"]["errors"], 1)
        self.assertEqual(first["totals"]["completed"], 4)
        os.environ["MORPHEION_AGENTKIT_SESSION"] = "next"
        self.cli("help")
        listed = self.cli("audit", "--sessions")["sessions"]
        self.assertEqual([s["calls"] for s in listed], [1, 4])
        old = self.cli("audit", "--session", first["session_id"])
        self.assertEqual(old["totals"], first["totals"])
        result = self.cli("audit", "--compare", self.secret, "next", "--days", "1")
        self.assertEqual(result["delta"]["calls"], -3)
        self.assertEqual(result["delta"]["errors"], -1)
        self.assertEqual(self.cli("audit", "--session", "latest")["totals"]["calls"], 1)
        self.cli("audit", "--session", "missing", code=1)

    def test_intent_statistics(self):
        self.cli("plan", "--intent", json.dumps(dict(symptoms=["unknown_shape_issue"])))
        self.cli("plan", "--intent", json.dumps(dict(checks=[{"category":"delivery"}])))
        result = self.cli("audit")
        self.assertEqual(result["measurements"]["planned_checks"], 1)
        self.assertEqual(result["measurements"]["unresolved_symptoms"], 1)
        self.assertEqual(result["totals"]["unmatched"], 1)
        log = next(directory().glob("*.jsonl")).read_text()
        self.assertNotIn(self.secret, log)
        self.assertNotIn("unknown_shape_issue", log)
        self.assertTrue(all(json.loads(line)["mode"] == "query" for line in log.splitlines()))

    def test_counts_and_partial_records(self):
        execute(["loft", self.secret], lambda: (dict(
            进程=322, 启动次数=0, 请求秒=.3, 部件={self.secret: dict(求值点=12, 三角面=5)}), 2))
        execute(["loft", self.secret], lambda: (dict(进程=322, 启动次数=0, 请求秒=.2), 0))
        execute(["inspect", "--delivery"], lambda: (dict(
            cold_open=True, passed=False, dimensions={self.secret: {}}, geometry_maxima={}), 2))
        log = next(directory().glob("*.jsonl"))
        self.assertNotIn(self.secret, log.read_text())
        start = json.loads(log.read_text().splitlines()[0])
        with log.open("a") as f:
            print(json.dumps(start), file=f)
            print(json.dumps(dict(start, id="b"*32)), file=f)
            print(json.dumps(dict(event="finish", op=self.secret)), file=f)
            print("broken", file=f)
        before = log.read_bytes()
        result = self.cli("audit")
        self.assertEqual(result["scan"], dict(duplicates=1, legacy_events=1, malformed=1))
        self.assertEqual(result["measurements"]["worker_reuse"], 2)
        self.assertEqual(result["measurements"]["vertices"], 12)
        self.assertEqual(result["measurements"]["dimension_checks"], 1)
        self.assertEqual(result["measurements"]["checks_failed"], 1)
        self.assertEqual(result["totals"]["after_failure"], 1)
        self.assertEqual(result["totals"]["blocked"], 2)
        self.assertEqual(result["unfinished"], 1)
        self.assertEqual(log.read_bytes(), before)

    def test_dsh(self):
        def call(time, name, key):
            return dict(type="tool/call", time=time, data=dict(name=name, callId=key, arguments=self.secret))

        def result(time, key, error):
            return dict(type="tool/result", time=time, data=dict(
                message=dict(toolCallId=key, isError=error, content=[dict(text=self.secret)])))

        records = [dict(type="session", version=4), dict(type="turn/start", data={}, time=0),
                   dict(type="step/start", data={}, time=1),
                   call(10, "bash", "A"), call(30, "bash", "B"),
                   result(40, "B", True), result(50, "A", False),
                   call(60, self.secret, "C"), result(70, "D", False), result(71, "A", False),
                   dict(type="assistant/message", time=79, data=dict(
                       usage=dict(totalTokens=175, inputTokens=10, cacheReadTokens=160, outputTokens=5),
                       message=dict(content=self.secret))),
                   dict(type="turn/end", time=80, data={})]
        payload = "\n".join(map(json.dumps, records))
        direct = self.work / "session.v4.jsonl"
        direct.write_text(payload)
        compressed = self.work / "log.zip"
        with zipfile.ZipFile(compressed, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("session.v4.jsonl", payload)
            z.writestr("../should-not-extract.txt", "inert")
        a = self.cli("audit", "--dsh", str(direct), "--bottlenecks")
        self.assertEqual(a, self.cli("audit", "--dsh", str(compressed), "--bottlenecks"))
        self.assertEqual(a["tool_wait_ms"], 40)
        self.assertEqual(a["elapsed_ms"], 80)
        self.assertEqual(a["totals"]["duration_ms"], 50)
        self.assertEqual(a["totals"]["repeated"], 1)
        self.assertEqual(a["totals"]["completed"], 2)
        self.assertEqual(a["totals"]["calls"], 3)
        self.assertEqual(a["totals"]["errors"], 1)
        self.assertEqual(a["usage"]["totalTokens"], 175)
        self.assertEqual(a["scan"]["steps"], 1)
        self.assertEqual(a["scan"]["duplicates"], 1)
        self.assertEqual((a["unfinished"], a["missing_starts"]), (1, 1))
        self.assertFalse(directory().exists())
        self.assertEqual(sorted(p.name for p in self.work.iterdir()), ["log.zip", "session.v4.jsonl"])
        self.cli("audit", "--dsh", self.secret + ".zip", code=1)
        self.cli("audit", "--dsh", str(direct), "--days", "1", code=1)

    def test_validation(self):
        target = self.work / "log.zip"
        with zipfile.ZipFile(target, "w") as z:
            z.writestr("other/session.v4.jsonl", "")
        self.cli("audit", "--dsh", str(target), code=1)
        for args in (["--days","0"], ["--session","missing","--sessions"], ["--bottlenecks","--bottlenecks"]):
            self.cli("audit", *args, code=1)

    def test_image_budget(self):
        log = self.work/"images.jsonl"
        rows = [dict(type="session",version=4),
                dict(type="assistant/attempt",time=1,data=dict(stream=[dict(chunk=dict(reason=dict(
                     failure=dict(code="IMAGE_OFFLOAD_REQUIRED",message=self.secret))))])),
                dict(type="image/offload",time=2,data=dict(targets=[dict(seq=0,imageIndexes=[0,1])])),
                dict(type="assistant/message",time=3,data=dict(usage=dict(inputTokens=200))),
                dict(type="assistant/message",time=4,data=dict(usage=dict(inputTokens=7)))]
        log.write_text("\n".join(map(json.dumps,rows)))
        self.assertEqual(self.cli("audit","--dsh",str(log))["image_context"],
                         dict(events=1,offloaded=2,budget_failures=1,next_input_tokens=200))


if __name__ == "__main__":
    unittest.main()
