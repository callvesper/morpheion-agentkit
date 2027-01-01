"""Regression probes on both portrait densities. No installed assets required."""
import copy
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.auricle import OUTLINE
from morpheion_core.loft import build
from shape_check import failures, gauges, head_gauges, inspect_features

SAMPLES = Path(__file__).resolve().parent / "samples"


def portrait(density, **options):
    params = json_io.loads((SAMPLES / "head-base.json").read_bytes())
    raw = generate(load_source(SAMPLES / "head.cpp"), params, density)[0]
    shape = component(raw)["形体"]
    pen = json_io.loads((SAMPLES / "head-detail.json").read_bytes())
    shape.update(立耳=dict(耳高=-3.5, 耳前顺接=1, **options), 修形=[pen])
    return shape


def evaluate(shape, mesh, task="头面"):
    return inspect_features(shape, gauges(task), mesh["v"], mesh["f"], mesh, task)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class EarSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shape = portrait(1)
        cls.mesh = build(cls.shape)[0]

    def test_default_and_bilateral_material_sections(self):
        rows, data = evaluate(self.shape, self.mesh)
        self.assertEqual((len(rows), failures(rows)), (31, {}))
        self.assertNotIn("replaced", data["ear_surface"]["left"])
        for density in (1, 2):
            with self.subTest(density=density):
                shape = portrait(density, ear_left=dict(ear_preset="elf"), ear_right=dict(ear_preset="airplane"))
                mesh = build(shape)[0]
                rows, info = evaluate(shape, mesh, "耳廓")
                self.assertEqual((len(rows), failures(rows)), (12, {}))
                for label in ("left", "right"):
                    side = info["ear_surface"][label]
                    self.assertEqual((side["weld_edges"], side["rim_probes"], side["missing"]), (86*density, 29, 0))
                    self.assertEqual(len(side["turn_deg"]), 4)
                    self.assertLess(side["free_ear_turn_deg"], 85 if density == 1 else 55)
                    self.assertGreater(side["rim_thickness_mm"], 2)
                    self.assertGreater(side["gap_x_mm"], 1.2)
                self.assertLess(info["ear_surface"]["right"]["rim_thickness_mm"],
                                info["ear_surface"]["left"]["rim_thickness_mm"])
                self.assertIn("负X对耳轮上支", info["ear_surface"]["right"]["replaced"])

    def test_coarse_upper_bridge_on_short_low_crown(self):
        from cli import main
        from interface import dispatch
        raw, code = dispatch(["generate", "head", "--head-basis", "1", "--skull-arc", ".8",
                              "--face-width-support", "4.5", "--chin-width-offset", ".6",
                              "--face-height-scale", ".72", "--face-width-scale", "1.08",
                              "--midface-height", "-3", "--neck-width-offset", "-1",
                              "--model-crown", "-10", "--forehead-height", "-10",
                              "--features", "on", "--ear-preset", "airplane", "--recipe"], main)
        self.assertEqual(code, 0)
        shape = component(raw)["形体"]
        rows, data = evaluate(shape, build(shape)[0], "耳廓")
        self.assertFalse(failures(rows))
        for side in ("left", "right"):
            self.assertEqual(data["ear_surface"][side]["failed"], [])
            self.assertEqual(data["ear_surface"][side]["weld_edges"], 86)

    def test_outline_only_replaces_its_own_windows(self):
        shape = copy.deepcopy(self.shape)
        shape["立耳"]["ear_left"] = dict(ear_outline=(np.array(OUTLINE)*[1.15, .93]).tolist())
        rows, data = evaluate(shape, build(shape)[0])
        self.assertFalse(failures(rows))
        self.assertNotIn("耳垂", rows)
        self.assertIn("负X耳垂", rows)
        self.assertIn("耳垂", data["ear_surface"]["left"]["replaced"])
        self.assertNotIn("replaced", data["ear_surface"]["right"])

    def test_broken_ring_and_local_crease_fail_even_with_good_fixed_windows(self):
        mesh = self.mesh
        ear = mesh["函数网格"]["耳廓"][0]
        tri = mesh["f"]
        index = np.flatnonzero((tri == ear["首点"]).any(1))[0]
        rows, info = evaluate(self.shape, dict(mesh, f=np.delete(tri, index, axis=0)), "耳廓")
        self.assertIn("耳根连接", failures(rows))
        self.assertEqual(info["ear_surface"]["left"]["missing"], 1)
        self.assertFalse(info["ear_surface"]["right"]["failed"])
        p = mesh["v"].copy()
        p[ear["首点"] + ear["每环"]//2, 0] += 1
        rows, info = evaluate(self.shape, dict(mesh, v=p), "耳廓")
        self.assertIn("anterior", info["ear_surface"]["left"]["failed"])
        self.assertIn("耳根连接", failures(rows))

    def test_thin_free_margin_fails(self):
        shape = copy.deepcopy(self.shape)
        shape["立耳"]["ear_right"] = dict(ear_preset="horizontal")
        mesh = build(shape)[0]
        ear = mesh["函数网格"]["耳廓"][1]
        front = ear["盘面首点"]
        back = front - 6*ear["每环"]
        mesh["v"][back] = .95*mesh["v"][front] + .05*mesh["v"][back]
        rows, info = evaluate(shape, mesh, "耳廓")
        self.assertIn("负X耳廓厚度", failures(rows))
        self.assertNotIn("负X耳根连接", failures(rows))
        self.assertLess(info["ear_surface"]["right"]["rim_thickness_mm"], 1)

    def test_disabled_features_leave_the_other_gauges_untouched(self):
        shape = copy.deepcopy(self.shape)
        tests = gauges("头面")
        original = copy.deepcopy(tests)
        pen = shape["修形"][0]
        for group, removed in (("eyes", {"上睑沟", "下睑沟"}), ("brows", set()),
                               ("nose", {"鼻尖", "鼻梁"}), ("mouth", {"唇缝", "下唇", "颏唇交界"})):
            pen["disabled_features"] = [group]
            kept = head_gauges(shape, tests)
            self.assertEqual(kept, [s for s in original if s["名称"] not in removed])
        self.assertEqual(tests, original)
        shape["disabled_ears"] = shape.pop("立耳")
        pen["disabled_features"] = ["brows", "eyes", "mouth", "nose"]
        mesh = build(shape)[0]
        rows, data = evaluate(shape, mesh)
        self.assertEqual((len(rows), failures(rows)), (8, {}))
        self.assertIn("负X下颊跳变", rows)
        self.assertIn("ears", data["disabled_features"])
        self.assertNotIn("ear_surface", data)
        with self.assertRaisesRegex(ValueError, "双耳已关闭"):
            evaluate(shape, mesh, "耳廓")


if __name__ == "__main__":
    unittest.main()
