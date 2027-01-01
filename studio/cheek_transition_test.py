"""Regression for the oblique hollow below the cheekbone of the editable head."""
import sys
import unittest
from pathlib import Path

import numpy as np

from cpp_runner import generate, load_source
from head_controls import change_proportions
from morpheion_core import json_io
from morpheion_core.atelier import change, component
from morpheion_core.continuity import project
from morpheion_core.loft import build
from portrait_gauge import chin_profile
from sculpt_cli import current

SAMPLES = Path(__file__).resolve().parent / "samples"


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class CheekTransition(unittest.TestCase):
    def check_cheeks(self, recipe):
        mesh = build(component(recipe)["形体"])[0]
        p, f = mesh["v"], mesh["f"]
        y = np.arange(-50., -20.)
        z = np.arange(82., 139.)
        # Sweep down past the former trough, following the ascending jaw. The
        # free ear lies outside this window. A positive sag is an inward dip.
        window = (z[:, None] >= 93 + .22 * (y + 47)) & (z[:, None] <= 128)
        for side in (1, -1):
            depth, _ = project(p[:, [1, 2, 0]] * [1, 1, -side], f, y, z)
            self.assertTrue(np.all(np.isfinite(depth) & (depth < -25)))
            for half in (6, 8, 10):
                sag = depth[half:-half] - .5 * (depth[:-2*half] + depth[2*half:])
                values = sag[window[half:-half]]
                self.assertLess(values.max(), .08, (side, half))
                # Guard the opposite failure: a new bulbous jaw shelf.
                self.assertGreater(values.min(), -.02 * half**2, (side, half))
        return p, f

    def test_blank_sculpt_and_short_face(self):
        code = load_source(SAMPLES / "head.cpp")
        cases = (json_io.loads((SAMPLES / "head-base.json").read_bytes()),
                 dict(粗模=1, 肖像=1, 偏侧=0, 下颊增宽=9.5, 颧弓增宽=3.5))
        for density, params in enumerate(cases, 1):
            with self.subTest(density=density):
                raw = generate(code, params, density)[0]
                self.check_cheeks(raw)
                pen = json_io.loads((SAMPLES / "head-detail.json").read_bytes())
                head = change(raw, None, [("加笔", pen)])
                component(head)["形体"]["立耳"] = dict(耳高=-3.5, 耳前顺接=1)
                p, f = self.check_cheeks(head)
                # At z=90 the wider jaw reaches its contour behind y=-30.
                # Include both extrema while excluding the ear and nape.
                profile = chin_profile(p, f, cutoff=-24)
                self.assertFalse(profile["缺测列"])
                self.assertAlmostEqual(profile["宽mm"]["90"], (94.77, 98.25)[density-1], delta=.5)
                change_proportions(current(head), dict(
                    下脸高度=-6., 颏部长度=-1.5, 颏部圆度=1.8, 颏部宽度=2., 颌宽=2.))
                self.check_cheeks(head)
