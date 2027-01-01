"""Exercise public render entry points without invoking Cycles or using a display."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from interface import dispatch
from cli import main
from storage import ROOT
from runtime_paths import command

KNOB = str(ROOT / "samples/knob.json")


class PreviewOptions(unittest.TestCase):
    def test_overview_order_and_budget(self):
        import numpy as np
        from fast_preview import overview_sheet
        for count, shape in [(3,(100,80)),(8,(762,1121))]:
            sets = [[np.full((*shape,3),i*10+j,dtype=np.uint8) for i in range(count)] for j in range(2)]
            def capture(path,pixels):
                out.append(pixels)
                path.write_bytes(b"sample")
            out = []
            with tempfile.TemporaryDirectory() as root, patch("quickview.png",capture):
                meta = overview_sheet(sets,Path(root))
            image, = out
            h,w,_ = image.shape
            self.assertLessEqual(max(h,w),1536)
            self.assertLessEqual(h*w,1536*1024)
            th,tw = [(s+meta["downsample"]-1)//meta["downsample"] for s in shape]
            for i in range(count):
                r,c = divmod(i,meta["columns"])
                x,y = c*(tw*2+4),r*(th+4)
                self.assertEqual((image[y,x,0],image[y,x+tw,0]),(10*i,10*i+1))

    def test_options(self):
        bad = [["--render","--quick","--device","cpu"], ["--quick","--zebra"],
               ["--quick","--fill","1"], ["--quick","--size","200","7"],
               ["--quick","--angles","[[0,0,15]]"], ["--render","--device","random"],
               ["--render","--samples","0"], ["--samples","4"], ["--quick","--validate"]]
        with patch("session_client.study") as study:
            for args in bad:
                with self.subTest(args=args), self.assertRaises(ValueError):
                    dispatch(["loft", KNOB, *args], main)
            study.assert_not_called()
            study.return_value = ({}, {})
            dispatch(["loft", KNOB, "--render", "--device", "cpu", "--samples", "4"], main)
            opts = study.call_args.args[1]
            self.assertEqual(opts["render_policy"], "cpu")
            self.assertEqual(opts["render_samples"], 4)
            dispatch(["loft", KNOB, "--render"], main)
            self.assertEqual(study.call_args.args[1], "出图")

    def test_help(self):
        for key in ("views", "loft"):
            d = dispatch(["help", key], main)[0]
            self.assertIn("--quick", d["quick_preview"])
            menu = dispatch(["help", "--capabilities", "--tool", key + " --quick", "--verbose"], main)[0]
            self.assertIn("images", menu["entries"][0]["outputs"])


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("g++"), "Linux CPU rasterizer")
class Headless(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="headless views ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.env = dict(os.environ, MORPHEION_AGENTKIT_LOG="1",
                        MORPHEION_AGENTKIT_LOG_DIR=str(self.work/"activity"),
                        MORPHEION_AGENTKIT_SESSION="test", CUDA_VISIBLE_DEVICES="-1",
                        XDG_RUNTIME_DIR=tmp.name, MORPHEION_AGENTKIT_ISOLATED="0")
        for key in ("DISPLAY","WAYLAND_DISPLAY"):
            self.env.pop(key, None)
        self.addCleanup(self.call, "stop")

    def call(self, *args, code=0):
        proc = subprocess.run([*command(ROOT), *args], cwd=self.work, env=self.env,
                              timeout=90, encoding="utf-8", capture_output=True)
        self.assertEqual(proc.returncode, code, proc.stdout[:500]+proc.stderr[-200:])
        return json.loads(proc.stdout)

    def verify(self, doc, name, count, width):
        self.assertIs(doc["preview_only"], True)
        self.assertEqual(doc["acceptance"], 0)
        self.assertEqual(doc["renderer"], "cpu_raster")
        self.assertEqual(len(doc["images"]), count)
        self.assertEqual(Path(doc["output_dir"]), self.work/name)
        info = json.loads(Path(doc["preview_report"]).read_bytes())
        self.assertEqual(info["pixel_provenance"], "FITTED")
        self.assertEqual(len(info["frames"]), count)
        if count > 1:
            sheet = Path(doc["preview_sheet"])
            self.assertNotIn(str(sheet),doc["images"])
            self.assertEqual(info["sheet"]["pixel_provenance"],"FITTED")
            self.assertEqual(info["sheet"]["sha256"],hashlib.sha256(sheet.read_bytes()).hexdigest())
            self.assertEqual(info["sheet"]["columns"],doc["sheet_columns"])
            self.assertLessEqual(max(info["sheet"]["size"]),1536)
        else:
            self.assertNotIn("preview_sheet",doc)
        for path, meta in zip(doc["images"], info["frames"], strict=True):
            image = Path(path).read_bytes()
            self.assertEqual(hashlib.sha256(image).hexdigest(), meta["sha256"])
            self.assertEqual(struct.unpack(">II", image[16:24]), (width,160))
            self.assertTrue(all(r["foreground_pixels"] > 0 for r in meta["measurements"]))
        return info

    def test_loft(self):
        first = self.call("loft", KNOB, "--render", "--quick", "--size", "128", "160", "--output", "初稿")
        self.verify(first, "初稿", 3, 128)
        self.assertTrue(first["model_reset"])
        second = self.call("loft", "--quick", KNOB, "--reference", KNOB, "--size", "128", "160",
                           "--angles", "[[90,0]]", "--gray", "--output", "pair")
        self.assertEqual(second["launch_count"], 0)
        report = self.verify(second, "pair", 1, 256)
        self.assertEqual(report["layout"], "reference_left_current_right")
        self.assertEqual(report["sources"][0], report["sources"][1])
        self.call("loft", KNOB, "--quick", "--output", "初稿", code=1)
        self.verify(first, "初稿", 3, 128)
        self.assertEqual(self.call("audit")["measurements"]["quick_views"], 4)

    def test_saved_scene(self):
        self.call("export", KNOB, "scene.blend", "--verify")
        path = self.work/"scene.blend"
        key = hashlib.sha256(path.read_bytes()).hexdigest()
        shot = self.call("views", "--quick", path, "--size", "128", "160", "--output", "scene")
        record = self.verify(shot, "scene", 3, 128)
        self.assertEqual(shot["model_sha256"], key)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), key)
        self.assertEqual(record["sources"][0]["triangle_count"], 5472)
        self.assertFalse(record["clipped"])
        alias = self.call("views", path, "--quick", "--size", "128", "160", "--output", "file-first")
        paired = self.verify(alias, "file-first", 3, 128)
        self.assertEqual([f["sha256"] for f in paired["frames"]], [f["sha256"] for f in record["frames"]])
        self.call("views", "--quick", path, "--size", "512", "0", code=1)
        self.call("views", "--quick", path, "--output", "scene", code=1)
