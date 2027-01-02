"""Geometry checks for the rulers, independent of inverse-fit success."""
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from head_sections import measure, segments
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.function_mesh import load

SAMPLES = Path(__file__).resolve().parent / "samples"


def prisms():
    """Diamond sections plus an oversized neck behind the free chin."""
    points, faces = [], []

    def prism(ring, heights):
        for row, z in enumerate(heights):
            base = len(points)
            points.extend((x, y, z) for x, y in ring)
            if row:
                for i in range(4):
                    a, b = base + i, base + (i + 1) % 4
                    faces.extend([[a - 4, b - 4, b], [b, a, a - 4]])

    # A ring lies exactly on the cheek plane. The clipping stations at
    # Y=-30 and -42 are both strictly inside the triangle edges.
    prism([(0, -80), (40, -20), (0, 60), (-40, -20)], [60, 132, 260])
    prism([(0, -22), (85, 0), (0, 50), (-85, 0)], [0, 120])
    return np.array(points, float), np.array(faces)


class Sections(unittest.TestCase):
    def test_cut_plane_and_orthographic_endpoints(self):
        points, faces = prisms()
        # An unreferenced point must not move either vertical ruler.
        points = np.vstack((points, [[0, -75, -50], [0, -75, 300]]))
        expected = dict(crown_z=260, chin_z=60, face_width=80 * 50/60,
                        jaw_width=80 * 50/60, chin_width=80 * 38/60,
                        skull_width=80, skull_depth=140, neck_width=170)
        for triangles in (faces, faces[::-1, ::-1]):
            values = measure(points, triangles)
            rulers = segments(points, triangles)
            self.assertEqual(values.keys(), expected.keys())
            self.assertEqual(rulers.keys(), expected.keys())
            for key, value in expected.items():
                self.assertAlmostEqual(values[key], value)
                a, b = rulers[key]
                axis = 2 if key.endswith("_z") else 1 if key == "skull_depth" else 0
                self.assertAlmostEqual(b[axis] - a[axis], value)
            for key, height, y in (("chin_width", 68, -42), ("jaw_width", 103.2, -30),
                                   ("face_width", 132, -30)):
                for point in rulers[key]:
                    np.testing.assert_allclose(point[1:], [y, height])

    def test_invalid_mesh_and_missing_sections(self):
        points, faces = prisms()
        for p, t in ((points[:, :2], faces), (points, faces[:, :2]), (points, faces - 1),
                     (points, faces.astype(float)), (points, faces + 1), (points, faces[:8]),
                     (points * [1, 0, 1], faces), (points + np.nan, faces)):
            with self.assertRaises(ValueError):
                measure(p, t)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class NativeBlank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = load_source(SAMPLES / "head.cpp")
        cls.presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())

    def read(self, params, density=1):
        recipe = generate(self.code, params, density)[0]
        mesh = load(component(recipe)["形体"]["函数面"])[0]
        return measure(mesh["v"], mesh["f"])

    def test_both_bases_and_presets(self):
        for basis in (0, 1):
            rows = {}
            for name, preset in self.presets.items():
                with self.subTest(basis=basis, preset=name):
                    row = rows[name] = self.read(dict(preset, head_basis=basis))
                    self.assertTrue(row["crown_z"] > 205 > row["chin_z"] > 32)
                    self.assertTrue(row["face_width"] > row["jaw_width"] > row["chin_width"] > 0)
                    self.assertTrue(row["skull_depth"] > row["skull_width"] > row["neck_width"] > 0)
            self.assertGreater(rows["square"]["jaw_width"], rows["oval"]["jaw_width"])
            self.assertGreater(rows["round"]["face_width"], rows["long"]["face_width"])
            self.assertGreater(rows["chibi"]["chin_z"], rows["long"]["chin_z"])

    def test_compact_face_at_both_densities(self):
        for basis in (0, 1):
            params = dict(self.presets["oval"], head_basis=basis, 颅弧=.8, 面宽支撑=4.5,
                          face_width_scale=1.08, face_height_scale=.72, midface_height=-3, 颏宽=.6, 颈宽=-1)
            low, high = self.read(params), self.read(params, 2)
            self.assertGreater(low["chin_z"], 75)
            for key in low:
                with self.subTest(basis=basis, ruler=key):
                    self.assertAlmostEqual(low[key], high[key], delta=.12)

    def test_independent_control_response(self):
        controls = {"颅顶": "crown_z", "lower_face_height": "chin_z", "颧颊": "face_width",
                    "下颌": "jaw_width", "颏宽": "chin_width", "skull_width": "skull_width",
                    "head_depth": "skull_depth", "颈宽": "neck_width"}
        for basis in (0, 1):
            params = dict(self.presets["oval"], head_basis=basis)
            start = self.read(params)
            columns = []
            for parameter, key in controls.items():
                # Increasing lower-face height moves the chin downwards.
                step = -.25 if key == "chin_z" else .25
                end = self.read(dict(params, **{parameter: step}))
                with self.subTest(basis=basis, ruler=key):
                    self.assertGreater(end[key] - start[key], .15)
                columns.append([(end[k] - start[k])/step for k in controls.values()])
            self.assertLess(np.linalg.cond(columns), 8)


if __name__ == "__main__":
    unittest.main()
