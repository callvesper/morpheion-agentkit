"""Probe contracts, cache invalidation, real Blender boot and safe degradation."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import environment_probe as env
from storage import ROOT


class Probe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        cp = patch.object(env, "CACHE", self.cache)
        cp.start()
        self.addCleanup(cp.stop)

    def test_failure_codes(self):
        for message, issue in (
            ("bwrap: Can't mount proc on /newroot/proc: Operation not permitted", "BWRAP_PROC_DENIED"),
            ("bwrap: Creating new namespace failed", "BWRAP_UNAVAILABLE"),
            ("libseccomp.so.2: cannot open shared object file", "SECCOMP_MISSING"),
            ("ld: cannot find -lstdc++", "CPP_LIBRARIES_MISSING"),
            ("函数生成需要 bwrap。当前环境缺失，未执行源码", "BWRAP_MISSING"),
        ):
            self.assertEqual(env.cpp_failure(ValueError(message)), issue)
        self.assertEqual(env.cpp_failure(ValueError("failure"), "run"), "CPP_RUN_FAILED")

    @unittest.skipUnless(sys.platform == "linux", "Linux command backend")
    def test_missing_and_blocked(self):
        with patch.object(env, "_programs", return_value=dict(gpp="g++", bwrap=None, prlimit="prlimit")), \
                patch("cpp_runner.invoke") as invoke:
            report = env.probe(refresh=True)
            self.assertIn("BWRAP_MISSING", report["issues"])
            self.assertIn("example knob", report["routes"])
            self.assertIn("loft", report["routing_hint"])
            invoke.assert_not_called()
        denied = "bwrap: Can't mount proc on /newroot/proc: private-file-name"
        with patch.object(env, "_programs", return_value={"gpp": "g++"}), \
                patch("cpp_runner.local_cache", return_value=self.cache), \
                patch("cpp_runner.required", return_value="g++"), \
                patch("cpp_runner.invoke", side_effect=ValueError(denied)) as invoke:
            result = env.cpp_probe(refresh=True)
            self.assertEqual(invoke.call_count, 1)
            self.assertFalse(result["ready"])
            self.assertEqual(result["issues"], ["BWRAP_PROC_DENIED"])
            self.assertNotIn("private-file-name", json.dumps(result))

    @unittest.skipUnless(sys.platform == "linux", "Linux command backend")
    def test_real_probe_and_cache(self):
        first = env.cpp_probe()
        self.assertFalse(first["cache_hit"])
        if first["ready"]:
            self.assertTrue(first["compiled"] and first["ran"])
        else:
            self.assertTrue(first["issues"] and first["routes"])
        with patch("cpp_runner.invoke", side_effect=OSError("secret")) as invoke:
            self.assertTrue(env.cpp_probe()["cache_hit"])
            invoke.assert_not_called()
            self.assertFalse(env.cpp_probe(refresh=True)["ready"])
        with patch.dict(os.environ, CUDA_VISIBLE_DEVICES="other"):
            self.assertIsNone(env._cache("cpp"))

    def test_disposable_records(self):
        with patch.object(env, "cpp_probe", side_effect=RuntimeError("private")):
            result = env.attach_environment({"runtime_devices": {}, "passed": True})
        self.assertEqual(result, {"runtime_environment": {"issues": ["ENVIRONMENT_PROBE_FAILED"],
                                                          "routes": []}, "passed": True})
        self.assertEqual(env.cached_environment(), result["runtime_environment"])
        next(self.cache.rglob("last-*.json")).write_text("broken")
        self.assertIsNone(env.cached_environment())


@unittest.skipUnless(sys.platform == "linux", "persistent worker")
class Startup(unittest.TestCase):
    def test_lazy_start_and_refresh(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            base = Path(tmp) / "studio"
            shutil.copytree(ROOT, base, ignore=shutil.ignore_patterns(".*", "__pycache__", "release", "*.zip"))
            values = dict(os.environ, XDG_RUNTIME_DIR=tmp, HOME=tmp, XDG_CONFIG_HOME=tmp,
                          MORPHEION_AGENTKIT_LOG="0", MORPHEION_AGENTKIT_ISOLATED="0",
                          CUDA_VISIBLE_DEVICES="-1")

            def call(*args):
                data = subprocess.check_output([sys.executable, "-I", "-B", "runtime_paths.py", *args],
                                               cwd=base, env=values, timeout=120)
                result = json.loads(data)
                if "runtime_environment" in result:
                    self.assertNotIn(tmp, json.dumps(result["runtime_environment"]))
                    self.assertNotIn("__utf8_", json.dumps(result["runtime_environment"]))
                return result

            try:
                call("help")
                call("plan", "loft")
                call("loft", "samples/knob.json", "--recipe")
                call("loft", "samples/knob.json", "--mesh")
                self.assertNotIn("runtime_environment", call("status"))
                self.assertFalse((base / ".work/environment").exists())
                args = ("loft", "samples/knob.json", "--validate")
                first = call(*args)
                info = first["runtime_environment"]
                self.assertTrue(info["devices"]["blender_version"])
                self.assertTrue(info["quick_preview"]["checked"] == "prerequisites")
                self.assertFalse(info["cpp"]["cache_hit"])
                self.assertNotIn("runtime_environment", call(*args))
                self.assertEqual(call("status")["runtime_environment"], info)
                call("stop")
                self.assertTrue(call("start")["runtime_environment"]["cpp"]["cache_hit"])
                self.assertFalse(call("refresh")["runtime_environment"]["cpp"]["cache_hit"])
            finally:
                call("stop")

            values["MORPHEION_AGENTKIT_ISOLATED"] = "1"
            for cmd in [("start",), args]:
                self.assertIn("runtime_environment", call(*cmd))
                self.assertIn("runtime_environment", call("status"))
            # The first study can fail after Blender starts. Verify status
            # even if no successful receipt has ever reached this CLI.
            for isolated in ("0", "1"):
                values["MORPHEION_AGENTKIT_ISOLATED"] = isolated
                values["CUDA_VISIBLE_DEVICES"] = "-1," + isolated
                try:
                    self.assertNotIn("runtime_environment", call("status"))
                    with self.assertRaises(subprocess.CalledProcessError):
                        call("loft", '{"cross_sections":[]}', "--validate")
                    self.assertIn("cpp", call("status")["runtime_environment"])
                finally:
                    call("stop")
