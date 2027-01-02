"""Material brush profile regression on the five native-head free-brush counterexamples.

Uses the bundled synthetic head (samples/head.cpp + head-base.json with features),
generated once per density. No character project, external file or Blender process.
"""
from hashlib import sha256
from pathlib import Path
import unittest

import numpy as np

from cpp_runner import generate, load_source
from head_options import generation_details
from morpheion_core import json_io, surface_brush as brush
from morpheion_core.atelier import component
from morpheion_core.inspect_surface import restrictions
from morpheion_core.loft import build

ROOT = Path(__file__).resolve().parent

# world-mm target points select the same native-head vertices reported previously:
# cheek 7718, subchin 5684, eye 10451, philtrum 6818, jaw 5700 at density 1.
CASES = (
    ("cheek", (42.49, -73.76, 116.73), "推拉", 10.0, 0.05),
    ("subchin", (6.17, -80.29, 74.24), "推拉", 12.0, 0.05),
    ("eye_grab", (19.15, -80.28, 149.61), "抓取", 12.0, [0.0, 0.05, 0.0]),
    ("philtrum", (7.89, -83.11, 92.04), "膨胀", 10.0, 0.05),
    ("jaw", (30.90, -69.50, 87.10), "推拉", 10.0, 0.05),
)
# Legacy accepted cheek push (radius 6, 0.05) at density 1: q coordinates rounded to 1e-5 mm.
LEGACY_ACCEPTED = "a7c1d7f3a8a6fa0c34a4321a72756155acb0b3d0df20b9a765e1e0308b7f9a3e"


def head(density):
    src = load_source(ROOT / "samples" / "head.cpp")
    params = json_io.loads((ROOT / "samples" / "head-base.json").read_bytes())
    raw = generate(src, params, density)[0]
    source = generation_details(["--features", "on"], {})(raw)
    return build(component(source)["形体"])[0]


def centre(mesh, point):
    return int(np.argmin(np.linalg.norm(mesh["v"] - np.asarray(point), axis=1)))


class BrushProfile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.meshes = {density: head(density) for density in (1, 2)}

    def test_material_profile_moves_and_stays_under_two_degrees(self):
        for density, mesh in self.meshes.items():
            p = mesh["v"].copy()
            for name, point, mode, radius, amount in CASES:
                if density == 2 and name not in ("cheek", "eye_grab"):
                    continue  # keep the two-density run near ten seconds
                with self.subTest(density=density, case=name):
                    k = centre(mesh, point)
                    pen = brush.stroke(mesh, k, mode, radius, amount,
                                       form_profile="material-v1")
                    out, q = brush.apply(mesh, pen)
                    self.assertTrue(np.isfinite(q).all())
                    self.assertGreater(float(np.linalg.norm(q - p, axis=1).max()), 0.02)
                    self.assertLessEqual(out["同边复核"]["邻区"]["最大增角度"], 2.0)
                    form = out["material_form"]
                    self.assertLessEqual(float(form["signed_turn_deg"]), 2.0)
                    self.assertLessEqual(max(form["relief_hinge_deg"]), 2.0)
                    self.assertEqual(out["约束笔"], mode)
                    np.testing.assert_array_equal(mesh["v"], p)

    def test_legacy_profile_still_rejects_the_counterexamples(self):
        mesh = self.meshes[1]
        for name, point, mode, radius, amount in CASES:
            with self.subTest(case=name):
                pen = brush.stroke(mesh, centre(mesh, point), mode, radius, amount)
                self.assertNotIn("form_profile", pen)
                with self.assertRaisesRegex(ValueError, "邻区新增折角"):
                    brush.apply(mesh, pen)

    def test_legacy_accepted_stroke_replays_unchanged(self):
        mesh = self.meshes[1]
        p = mesh["v"].copy()
        pen = brush.stroke(mesh, centre(mesh, (42.49, -73.76, 116.73)), "推拉", 6.0, 0.05)
        out, q = brush.apply(mesh, pen)
        digest = sha256(np.ascontiguousarray(np.round(q, 5)).tobytes()).hexdigest()
        self.assertEqual(digest, LEGACY_ACCEPTED)
        self.assertEqual(out["同边复核"]["邻区"]["最大增角度"], 1.3043)
        self.assertEqual(int((np.linalg.norm(q - p, axis=1) > 0).sum()), 25)

    def test_protection_still_holds_with_material_profile(self):
        mesh = self.meshes[1]
        p = mesh["v"].copy()
        name, point, mode, radius, amount = CASES[0]
        k = centre(mesh, point)
        d = np.linalg.norm(p - p[k], axis=1)
        near = np.flatnonzero((d > 0.25 * radius) & (d < 0.60 * radius))
        self.assertTrue(len(near))
        pin = int(near[np.argmin(abs(d[near] - 0.45 * radius))])
        balls = [[*p[pin].tolist(), 1.0]]
        locked, _ = restrictions(p, mesh["f"], balls)
        self.assertTrue(locked.any())
        self.assertFalse(locked[k])
        pen = brush.stroke(mesh, k, mode, radius, amount,
                           form_profile="material-v1", **{"保护球": balls})
        out, q = brush.apply(mesh, pen)
        np.testing.assert_array_equal(q[locked], p[locked])
        self.assertEqual(out["保护点数"], int(locked.sum()))
        self.assertGreater(float(np.linalg.norm(q - p, axis=1).max()), 0.02)


if __name__ == "__main__":
    unittest.main()
