"""Evidence for a real pair of exported variants, with single-view and stale-file controls."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from morpheion_core import json_io
from runtime_paths import command
import visual_evidence

ROOT = Path(__file__).resolve().parent


class Contracts(unittest.TestCase):
    def test_inputs(self):
        seen = []
        pair = ["views", "--quick", "candidate name.blend", "--gray", "--reference", "before.blend"]
        self.assertEqual(visual_evidence.inputs(pair, lambda p: p), [pair[2], pair[-1]])
        for argv in [pair[:3], pair[:-1], ["report", "result.json"], ["loft", *pair[1:]]]:
            self.assertEqual(visual_evidence.inputs(argv, seen.append), [])
            self.assertEqual(visual_evidence.assess(argv, {}, [], seen.append)[0], ["reference_and_candidate"])
        self.assertFalse(seen)


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("g++"), "Linux CPU rasterizer")
class NativePairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="visual pair ")
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.env = dict(os.environ, MORPHEION_AGENTKIT_LOG="0", MORPHEION_AGENTKIT_ISOLATED="1",
                       XDG_RUNTIME_DIR=tmp.name)
        recipe = json.loads((ROOT / "samples/knob.json").read_bytes())
        recipe["cross_sections"][5][1] -= 1.0
        (cls.work / "revision.json").write_text(json.dumps(recipe))
        cls.call("export", str(ROOT / "samples/knob.json"), "base.blend")
        cls.call("export", "revision.json", "after.blend")
        cls.base = ["views", "--quick", "after.blend", "--reference", "base.blend", "--gray",
                    "--size", "128", "160"]
        cls.sources = visual_evidence.inputs(cls.base, cls.proof)

    @classmethod
    def call(cls, *args):
        proc = subprocess.run([*command(ROOT), *args], env=cls.env, cwd=cls.work, timeout=90,
                              capture_output=True, encoding="utf-8")
        if proc.returncode:
            raise AssertionError(proc.stdout[:600] + proc.stderr[-200:])
        return json_io.loads(proc.stdout)

    @classmethod
    def proof(cls, raw):
        path = (cls.work / raw).resolve()
        return {"文件": str(path.relative_to(cls.work)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def test_versions_and_directions(self):
        for label, requested in [("single", [[0, 0]]), ("repeat", [[0, 0], [360, 0]])]:
            argv = self.base + ["--angles", json.dumps(requested), "--output", label]
            result = self.call(*argv)
            self.assertEqual(len(result["images"]), len(requested))
            missing, _ = visual_evidence.assess(argv, result, self.sources, self.proof)
            self.assertEqual(missing, ["multiple_directions"])

    def test_pair(self):
        argv = self.base + ["--output", "dual"]
        data = self.call(*argv)

        def assess(sources=self.sources):
            return visual_evidence.assess(argv, data, sources, self.proof)

        gaps, proofs = assess()
        self.assertEqual(gaps, [])
        self.assertEqual(proofs, list(map(self.proof, [data["preview_report"], *data["images"]])))
        self.assertTrue(data["preview_only"])
        self.assertEqual(data["验收"], 0)
        self.assertIn("paired_cold_inputs", assess(self.sources[::-1])[0])
        self.assertIn("distinct_model_versions", assess(self.sources[:1] * 2)[0])
        image = Path(data["images"][0])
        raw = image.read_bytes()
        image.write_bytes(raw + b"extra")
        self.assertIn("frames.0.sha256", assess()[0])
        image.write_bytes(raw)
        sidecar = Path(data["preview_report"])
        sidecar.write_bytes(sidecar.read_bytes() + b" ")
        self.assertIn("preview_report_sha256", assess()[0])
        # Even with a matching hash, an incomplete or clipped pair cannot qualify.
        info = json.loads(sidecar.read_bytes())
        info["frames"][0]["measurements"][1]["clipped"] = True
        sidecar.write_text(json.dumps(info))
        data["preview_report_sha256"] = self.proof(sidecar)["sha256"]
        self.assertIn("frames.0.coverage", assess()[0])
        info["camera"]["height_mm"] = 0
        sidecar.write_text(json.dumps(info))
        data["preview_report_sha256"] = self.proof(sidecar)["sha256"]
        self.assertIn("shared_camera", assess()[0])


if __name__ == "__main__":
    unittest.main()
