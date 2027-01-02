"""Independent cold-open regressions using only the local, fixed Face Lab module."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from portrait_blender import export
from runtime_paths import resolve
from storage import sha


class PortraitPublication(unittest.TestCase):
    def test_does_not_overwrite_or_publish_mismatched_geometry(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "study.blend"
            target.write_bytes(b"existing")
            with self.assertRaisesRegex(ValueError, "已存在"):
                export({}, target)
            self.assertEqual(target.read_bytes(), b"existing")
            target = target.with_name("new.blend")
            with self.assertRaisesRegex(ValueError, "拟合皮肤"):
                export(dict(scope="body", stage="final", objects=[]), target)

            def different(work, phase):
                if phase == "create":
                    (work / "portrait.blend").write_bytes(b"candidate")
                return dict(phase=phase)

            with patch("portrait_blender._native", side_effect=different):
                skin = dict(name="Head", group="skin", v=[], f=[], c=[], regions=["face"])
                data = dict(scope="head", stage="low", objects=[skin], neck=[1], paths=[1])
                with self.assertRaisesRegex(ValueError, "冷开不一致"):
                    export(data, target)
            self.assertFalse(target.exists())


@unittest.skipUnless(shutil.which("node") and shutil.which(os.environ.get("BLENDER") or resolve()[0]),
                     "Requires Node and Blender")
class NativePortrait(unittest.TestCase):
    def verify(self, scope, stage, settings):
        from portrait_cli import run_node

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            fit = dict(format="face-lab/v1", parameters={}, topology="adaptive")
            (work / "fit.json").write_text(json.dumps(fit))
            run_node("expressions.cjs", ["fit.json", "points.json", stage, scope, json.dumps(settings)], work)
            data = json.loads((work / "points.json").read_bytes())
            target = work / "edit.blend"
            result = export(data, target)
            self.assertTrue(result["verified"])
            self.assertEqual(result["cold_processes"], 2)
            self.assertEqual(result["sha256"], sha(target))
            self.assertEqual(result["object_count"], len(data["objects"]))
            self.assertEqual(result["uv"]["native"], 2)
            self.assertEqual(result["uv"]["collapsed_triangles"], 0)
            self.assertEqual(result["uv"]["outside_corners"], 0)
            self.assertEqual(result["uv"]["overlap_pairs"], 0)
            self.assertEqual(result["eye_seam_mm"], [0, 0])
            self.assertGreater(min(result["ear_height_mm"]), 20)
            for key, factor in (("skin_cage", 1), ("skin_subdivided", 4)):
                skin = result[key]
                self.assertEqual(skin["quad_count"], len(data["objects"][0]["f"])*factor)
                self.assertEqual(skin["self_crossings"], 0)
                self.assertEqual(skin["degenerate_triangles"], 0)
                self.assertEqual(skin["nonmanifold_edges"], 0)
            self.assertEqual(result["skin_cage"]["boundary_edges"], 48 if scope == "head" else 72)
            return result

    def test_linked_facial_keys_on_low_cage(self):
        result = self.verify("head", "low", {})
        poses = result["expressions"]
        self.assertLess(max(poses["Blink"]["eye_gap_mm"]), min(result["eye_gap_mm"]))
        self.assertGreater(poses["Mouth_Open"]["mouth_gap_mm"], result["mouth_gap_mm"]+3)
        self.assertGreater(min(poses["Smile"]["corner_height_mm"]), max(result["corner_height_mm"]))
        self.assertEqual(poses["Blink"]["eye_seam_mm"], [0, 0])
        self.assertEqual(result["rig"]["joint_count"], 0)
        self.assertEqual(result["review_required"], bool(result["review_reasons"]))
        for name, pose in poses.items():
            if pose["part_defects"]:
                self.assertIn(name+"/part_defects", result["review_reasons"])

    def test_native_body_joint_and_shared_neck(self):
        result = self.verify("body", "final", {"expressions": False})
        self.assertEqual(result["expressions"], {})
        self.assertGreater(result["rig"]["joint_count"], 20)
        self.assertGreater(result["rig"]["peak_motion_mm"], 1)
        self.assertEqual(result["skin_cage"]["neck_edges"], 24)
