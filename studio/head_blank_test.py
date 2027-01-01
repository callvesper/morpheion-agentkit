"""The two source names and the public command share a single shape vocabulary."""
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.loft import build

SAMPLES = Path(__file__).resolve().parent / "samples"


def blank(code, params):
    recipe, info, bounds = generate(code, params)
    mesh = build(component(recipe)["形体"])[0]
    return mesh["v"], mesh["f"], bounds


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class Blank(unittest.TestCase):
    def test_cranial_adapter_and_parameters(self):
        source = load_source(SAMPLES / "head.cpp")
        adapter = SAMPLES / "cranium.cpp"
        self.assertIn(source, load_source(adapter))
        # Exercise SDK callers which supply the adapter as bytes, bypassing load_source.
        args = dict(颅弧=.8, 面宽支撑=3, 颏宽=.5, 下颊收束=.25, 偏侧=.2)
        for basis in (0, 1):
            params = dict(args, 粗模=1, 肖像=1, head_basis=basis)
            legacy = args if basis else params
            a, f, controls = blank(source, params)
            b, g, other = blank(adapter.read_bytes(), legacy)
            self.assertEqual(controls.keys(), other.keys())
            np.testing.assert_array_equal(a, b)
            np.testing.assert_array_equal(f, g)

    def test_each_control_moves_the_surface_on_both_bases(self):
        code = load_source(SAMPLES / "head.cpp")
        for basis in (0, 1):
            args = dict(粗模=1, 肖像=1, head_basis=basis)
            p, f, knobs = blank(code, args)
            controls = knobs.keys() - {"粗模", "肖像", "head_basis", "试验"}
            self.assertEqual(len(controls), 27)
            for key in sorted(controls):
                with self.subTest(basis=basis, parameter=json_io.field(key)):
                    x, _, lo, hi = knobs[key]
                    offset = (hi-lo)*.1
                    q, g, _ = blank(code, {**args, key: x+offset if x+offset <= hi else x-offset})
                    np.testing.assert_array_equal(f, g)
                    self.assertGreater(np.linalg.norm(q-p, axis=1).max(), .01)

    def test_shortening_after_blending(self):
        from cli import main
        from interface import dispatch
        from morpheion_core.routes import canonical

        presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())
        for preset in ("heart", "round", "long", "chibi"):
            with self.subTest(preset=preset):
                recipe = generate(load_source(SAMPLES / "head.cpp"), presets[preset])[0]
                head, code = dispatch(["sculpt", canonical(recipe), "head", "--inspect", "head"], main)
                self.assertEqual(code, 0, head)
                result, code = dispatch(["sculpt", head["雕刻码"], "--lower-face-height", "-4",
                    "--chin-width", "3", "--chin-length", "-1", "--chin-roundness", "1",
                    "--jaw-width", "2", "--inspect", "head"], main)
                self.assertEqual(code, 0, result)
                self.assertEqual(result["形检"], 31)
                self.assertEqual(result["chin_transition"]["central_retreat_mm"], 0)

    def test_invalid_controls(self):
        code = load_source(SAMPLES / "head.cpp")
        for params, key in [({"head_basis": .5}, "head_basis"),
                            ({"face_height_scale": .5}, "face_height_scale"),
                            ({"lower_face_height": -10, "midface_height": -7}, "累计高差")]:
            with self.subTest(params=params), self.assertRaisesRegex(ValueError, key):
                generate(code, dict(params, 粗模=1, 肖像=1))

    def test_blank_inspection_and_trial(self):
        from interface import dispatch
        from cli import main
        # This deliberately narrow jaw has an oblique hollow on the side.
        args = ["generate", "head", "--preset", "heart", "--params",
                '{"jaw_width_factor":0.97,"chin_width_offset":-0.7,"contour_blend":0}', "--inspect", "head-blank"]
        refused, code = dispatch(args, main)
        self.assertEqual(code, 2)
        self.assertNotIn("函数生成", refused)
        self.assertIn("side_X", refused["head_blank"]["failed"])
        result, code = dispatch(args + ["--try-params", '[{"jaw_width_factor":1,"chin_width_offset":0,"contour_blend":1}]'], main)
        self.assertEqual(code, 0)
        self.assertEqual(len(result["试算"]), 2)
        recipe = result["函数生成"]["配方文件"]
        checked, code = dispatch(["inspect", recipe, "head-blank"], main)
        self.assertEqual(code, 0)
        self.assertEqual(checked["head_blank"], result["head_blank"])
        head, code = dispatch(["sculpt", recipe, "head"], main)
        self.assertEqual(code, 0)
        with self.assertRaisesRegex(ValueError, "head-blank"):
            dispatch(["inspect", head["雕刻码"], "head-blank"], main)
