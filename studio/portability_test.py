"""Exercise the unpacked distribution on native Windows or on the single-run backend."""
from morpheion_core import json_io as json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from file_lock import exclusive

ROOT = Path(__file__).resolve().parent


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="morpheion-agentkit 测试 ")
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.env = dict(os.environ, MORPHEION_AGENTKIT_ISOLATED="1", MORPHEION_AGENTKIT_LOG="0")

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", ROOT/"runtime_paths.py", *args],
                           cwd=self.project, env=self.env, capture_output=True, encoding="utf-8", timeout=180)
        self.assertEqual(p.returncode, code, (args, p.stdout[-900:], p.stderr[-500:]))
        return json.loads(p.stdout)

    def test_locks(self):
        with exclusive(self.project, directory=True):
            with self.assertRaises(BlockingIOError):
                with exclusive(self.project, directory=True):
                    self.fail("重复获取写锁")
        with exclusive(self.project, directory=True):
            pass

    def test_index(self):
        self.assertEqual(len(self.cli("help","--index")["工具"]),101)
        self.assertEqual(len(self.cli("plan","袖口穿手，皮肤出现黑线")["待查"]),2)
        self.assertIsNone(self.cli("status")["后台"])
        if os.name=="nt":
            proc = subprocess.run(["cmd.exe","/d","/c","cli.cmd","status"],cwd=ROOT,
                                  env=self.env, capture_output=True, encoding="utf-8",timeout=60)
            self.assertEqual(proc.returncode,0,proc.stderr)
            self.assertIsNone(json.loads(proc.stdout)["后台"])
        if not sys.platform.startswith("linux"):
            self.assertIn("Linux",self.cli("verify","init","--desktop",code=1)["错误"])
            self.assertIn("Linux",self.cli("generate",ROOT/"samples"/"bracelet.cpp",code=1)["错误"])

    def test_scene(self):
        knob=ROOT/"samples/knob.json"
        data=self.cli("loft",knob,"--validate","--next")
        self.assertTrue(data["回位"] and data["实测诊断"])
        self.assertEqual(data["已开档"],0)
        saved=self.cli("loft",knob,"--sample")
        self.assertTrue(Path(saved["样件"]).is_file())
        result=self.cli("measure","--example")
        self.assertTrue(result["回位"] and result["复测档数"]==3 and not result["未过"])
        self.assertIsNone(self.cli("stop")["后台"])

    def test_reopen(self):
        self.cli("preview","--fit","--example","input")
        args=("preview","--fit","input/job.json","results","--isolated")
        r=self.cli(*args,"--project")
        self.assertTrue(r["区域"][0]["冷开复原"])
        self.assertTrue(r["运行"]["独立模式"])
        resumed=self.cli(*args,"--resume")
        self.assertEqual(resumed["统计"]["reused"],r["统计"]["fresh"])
        self.assertEqual(resumed["统计"]["fresh"],0)

    @unittest.skipUnless(os.environ.get("MORPHEION_AGENTKIT_ADDON"), "optional Blender sidebar integration")
    def test_install(self):
        r=self.cli("verify","init")
        self.assertTrue(r["卸载复装"])
        self.assertEqual((r["标签"],r["页数"]),(6,29))


if __name__=="__main__":
    unittest.main()
