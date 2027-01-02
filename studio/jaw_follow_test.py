"""Exercise the optional jaw propagation on both continuous head charts."""
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from head_controls import common_grid
from head_surface import inspect_blank
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.core import risk
from morpheion_core.loft import build

SAMPLES = Path(__file__).resolve().parent / "samples"


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class JawFollow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = load_source(SAMPLES / "head.cpp")
        cls.preset = json_io.loads((SAMPLES / "head-presets.json").read_bytes())["oval"]

    def mesh(self, basis, density=1, **changes):
        params = dict(self.preset, head_basis=basis, **changes)
        recipe, _, knobs = generate(self.code, params, density)
        self.assertEqual(knobs["jaw_follow"][1:], [0., 0., 1.])
        return build(component(recipe)["形体"])[0]

    def test_bounds_and_inactive_control(self):
        for params in (dict(self.preset, jaw_follow=-.1), dict(self.preset, jaw_follow=1.1),
                       dict(粗模=0, 肖像=1, jaw_follow=1)):
            with self.subTest(params=params), self.assertRaisesRegex(ValueError, "jaw_follow"):
                generate(self.code, params)

    def test_short_chin_preserves_tip_and_reduces_edge_strain(self):
        for basis in (0, 1):
            with self.subTest(basis=basis):
                ref = self.mesh(basis)["v"]
                args = dict(face_height_scale=.72, 颏长=-4)
                before = self.mesh(basis, **args)
                after = self.mesh(basis, jaw_follow=1, **args)
                p, q, tri = before["v"], after["v"], after["f"]
                np.testing.assert_array_equal(before["f"], tri)
                np.testing.assert_array_equal(p, self.mesh(basis, jaw_follow=0, **args)["v"])
                middle = self.mesh(basis, jaw_follow=.5, **args)["v"]
                np.testing.assert_allclose(middle, .5*(p+q), atol=1e-8, rtol=0)
                np.testing.assert_array_equal(p[:, :2], q[:, :2])
                x, y, z = ref.T
                fixed = (y > 24) | (z > 132) | (z < 5)
                np.testing.assert_array_equal(p[fixed], q[fixed])
                tip = (abs(x) < 5) & (y < -50)
                self.assertLess(abs(q[tip, 2].min()-p[tip, 2].min()), .1)
                self.assertEqual(risk(p, q, tri)["翻面或垂直"], 0)

                # Compare the same material edges to an unshortened blank.
                i, j = tri.ravel(), tri[:, [1, 2, 0]].ravel()

                def lengths(v):
                    return np.linalg.norm(v[i]-v[j], axis=1)

                old, new = lengths(p)/lengths(ref), lengths(q)/lengths(ref)
                for region in ((z > 25) & (z < 100) & (y < -45),
                               (z > 20) & (z < 90) & (y >= -45) & (y < 0)):
                    edges = region[i] & region[j]
                    self.assertGreater(new[edges].min(), old[edges].min())
                    self.assertLess(np.mean(np.log(new[edges])**2), np.mean(np.log(old[edges])**2))

                report = inspect_blank(q, tri, after["head_parameters"])
                self.assertFalse(report["failed"], report)
                if not basis:
                    old_report = inspect_blank(p, tri, before["head_parameters"])
                    for side in ("front_X", "front_-X"):
                        self.assertGreater(old_report["lines"][side]["bulge_ratio"], 1)
                        self.assertLess(report["lines"][side]["bulge_ratio"], .8)
                    dense = self.mesh(basis, 2, jaw_follow=1, **args)
                    _, matched = common_grid(after, dense)
                    np.testing.assert_allclose(q, matched["v"], atol=1e-7, rtol=0)
