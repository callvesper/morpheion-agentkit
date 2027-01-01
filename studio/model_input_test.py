"""Model handles, passive receipts and the final CLI path to a standalone project."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import loft_payload
from model_input import read_model, read_sculpt
from runtime_paths import command
from sculpt_cli import record
from storage import ROOT, sha


def envelope(result, **extra):
    return dict(exit_code=0, model_blocked=False, model_results=result, **extra)


class Addresses(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("loft_payload.CACHE", self.work))
        self.enterContext(patch("sculpt_cli.INDEX", self.work / "sculpts"))
        self.raw = dict(部件=[dict(名称="study", 形体=dict(函数面={}))])
        self.path = loft_payload.publish(self.raw)
        self.parent = record(self.raw)
        self.key = record(self.raw, self.parent)
        self.generated = dict(function_generation=dict(recipe_file=str(self.path)))

    def test_handles_and_summary_preserve_history(self):
        for row in (self.generated, self.generated["function_generation"], envelope(self.generated),
                    envelope(dict(self.generated, truncated=True))):
            self.assertEqual(read_model(json.dumps(row)), self.raw)
        for row in (dict(sculpt_id=self.key), dict(model_id=self.key), dict(exit_code=0, model_id=self.key),
                    dict(self.generated, model_id=self.key), envelope(dict(sculpt_id=self.key), model_id=self.key),
                    envelope(dict(truncated=True), model_id=self.key, full_result="not-opened.json")):
            with self.subTest(row=row):
                self.assertEqual(read_sculpt(json.dumps(row)), (self.raw, self.key, self.parent))
        self.assertEqual(read_sculpt(self.key), (self.raw, self.key, self.parent))
        self.assertEqual(read_sculpt(str(self.path)), (self.raw, None, None))

    def test_no_failed_or_ambiguous_fallback(self):
        model = dict(sculpt_id=self.key)
        for invalid in (
            dict(envelope(model), exit_code=2), dict(envelope(model), exit_code=False),
            dict(envelope(model), model_blocked=True), envelope(dict(model, model_failed=["mouth"])),
            dict(model, resume_sculpt_id=self.parent), dict(model, kept_original=True),
            dict(model, output_failure="export"), dict(model, verified=False),
            dict(self.generated, hints=["pending"]), dict(model, clipped=True),
            envelope(envelope(model)), envelope(model, model_id=self.parent),
            envelope({}, full_result=str(self.path)), dict(model, model_id="D1"),
            dict(model, recipe_file=str(loft_payload.publish(dict(函数面={})))),
            dict(model, recipe_file=str(self.work / self.path.name)),
            dict(function_generation=dict(recipe_file=str(self.work / self.path.name))),
        ):
            with self.subTest(row=invalid), self.assertRaises(ValueError):
                read_model(json.dumps(invalid))

    def test_cached_receipt_cannot_chain_or_escape(self):
        reference = loft_payload.publish({"雕刻码": self.key})
        with self.assertRaisesRegex(ValueError, "独立模型"):
            read_model(json.dumps(dict(function_generation=dict(recipe_file=str(reference)))))
        with patch("sculpt_cli.revision", return_value="new"):
            with self.assertRaisesRegex(ValueError, "算法"):
                read_model(json.dumps(dict(self.generated, model_id=self.key)))
        self.path.write_bytes(b"{}")
        for src in (self.key, str(self.path), json.dumps(self.generated)):
            with self.subTest(src=src), self.assertRaisesRegex(ValueError, "内容已改变"):
                read_model(src)
        self.path.unlink()
        try:
            self.path.symlink_to(reference)
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaises(ValueError):
            read_model(json.dumps(self.generated))


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator and Blender")
class ModelCLI(unittest.TestCase):
    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(os.environ, MORPHEION_AGENTKIT_LOG="0", MORPHEION_AGENTKIT_ISOLATED="1",
                        BLENDER_USER_CONFIG=str(self.work), BLENDER_USER_SCRIPTS=str(self.work))

    def call(self, *args, code=0):
        run = subprocess.run([*command(ROOT), *args], cwd=self.work, env=self.env, capture_output=True,
                             text=True, timeout=180)
        self.assertEqual(run.returncode, code, run.stdout[:700] + run.stderr[-200:])
        return json.loads(run.stdout)

    def save(self, name, data):
        path = self.work / name
        path.write_text(json.dumps(data))
        return str(path)

    def test_generator_to_history(self):
        generated = self.call("generate", "head")
        path = self.save("generator.json", envelope(generated))
        replay = self.call("generate", "head", "--reuse", path)
        self.assertEqual(replay["function_generation"]["recipe_file"], generated["function_generation"]["recipe_file"])
        self.assertFalse(self.call("inspect", path, "head-blank")["model_failed"])
        first = self.call("sculpt", path, "head", "--verbose")
        key = first["sculpt_id"]
        path = self.save("detail.json", envelope(first, sculpt_id=key))
        second = self.call("sculpt", path, "--mouth-width", ".5")
        self.assertEqual(second["parent_sculpt_id"], key)
        summary = self.save("summary.json", envelope(dict(truncated=True), model_id=second["sculpt_id"]))
        self.assertEqual(self.call("sculpt", summary, "--undo")["sculpt_id"], key)
        self.assertEqual(self.call("generate", "head", "--reuse", path)["function_generation"]["recipe_file"],
                         first["recipe_file"])

    def test_quick_sample_and_cold_export(self):
        generated = self.call("generate", "head")
        path = self.save("generate.json", envelope(generated))
        first = self.call("sculpt", path, "head")
        key = first["sculpt_id"]
        summary = self.save("short.json", envelope(dict(sculpt_id=key, truncated=True), model_id=key))
        preview = self.call("loft", summary, "--quick", "--gray", "--reference", path,
                            "--size", "128", "160", "--output", "preview")
        self.assertTrue(Path(preview["preview_sheet"]).is_file())
        self.assertTrue(Path(self.call("loft", summary, "--sample")["sample_id"]).is_file())
        for index, source in enumerate((key, summary)):
            project = self.call("export", source, f"head-{index}.blend")
            self.assertTrue(project["verified"])
            self.assertEqual(project["sha256"], sha(Path(project["project"])))
            self.assertEqual(project["cold_processes"], 2)
        blocked = self.save("blocked.json", dict(envelope(first), exit_code=2))
        self.call("export", blocked, "blocked.blend", code=1)
        self.assertFalse((self.work / "blocked.blend").exists())
