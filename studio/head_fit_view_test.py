"""Offline native-head comparison, including signed heights and partial targets."""
import json
import re
import unittest

import numpy as np

from head_fit_view import _outline, render


class FitView(unittest.TestCase):
    def setUp(self):
        # Two views of an asymmetric octahedron with different X and Y spans.
        self.vertices = np.array([[-70, 0, 100], [70, 0, 100], [0, -85, 100], [0, 95, 100],
                                  [0, 0, -5], [0, 0, 205]], dtype=float)
        self.faces = np.array([[i, j, k] for i in (0, 1) for j in (2, 3) for k in (4, 5)])
        self.segments = {
            "face_width": [[-70, 4, 100], [70, -2, 100]],
            "skull_depth": [[1, -85, 100], [-4, 95, 100]],
            "crown_z": [[0, 0, 0], [0, 0, 205]],
            "chin_z": [[0, 0, 0], [0, 0, -5]],
        }

    def page(self, targets):
        factors = np.array([1.1, .9, 1.2])
        return render(self.vertices, self.vertices*factors, self.faces, self.segments,
                      {k: v*factors for k, v in self.segments.items()}, targets, .25)

    def data(self, targets):
        html = self.page(targets)
        self.assertNotRegex(html, r'<(?:script|link|img)\b[^>]*(?:src|href)=')
        self.assertIn("targets.json", html)
        return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', html)[1])

    def test_axis_readings_and_subset(self):
        targets = {"face_width": 154.01, "chin_z": -6}
        data = self.data(targets)
        self.assertEqual(data["targets"], targets)
        self.assertEqual(data["tolerance"], .25)
        self.assertEqual(set(data["gauges"]), self.segments.keys())
        for key, initial, fitted in (("face_width", 140, 154), ("skull_depth", 180, 162),
                                     ("crown_z", 205, 246), ("chin_z", -5, -6)):
            g = data["gauges"][key]
            self.assertAlmostEqual(g["before"]["value"], initial)
            self.assertAlmostEqual(g["after"]["value"], fitted)

    def test_measure_only_page_shares_scale_and_keeps_axes(self):
        data = self.data({})
        self.assertEqual(data["targets"], {})
        front, oblique, side = data["views"]
        self.assertEqual(front["axis"], [1, 0])
        np.testing.assert_allclose(oblique["axis"], np.sqrt(.5))
        self.assertEqual(side["axis"], [0, 1])
        for view in data["views"]:
            self.assertNotEqual(view["before"], view["after"])
        for view, span in ((front, 140), (side, 180)):
            xy = np.array([p.split(",") for p in view["before"].strip("MZ").split()], float)
            self.assertAlmostEqual(np.ptp(xy[:, 0])/data["scale"], span, delta=1)

    def test_triangle_union_preserves_under_chin_gap(self):
        # Two strips join at the top, leaving an open notch underneath.
        p = np.array([[0, 0], [6, 0], [6, 2], [0, 2], [0, 6], [2, 2], [2, 6],
                      [4, 2], [4, 6], [6, 6]], float)
        f = np.array([[0, 1, 2], [0, 2, 3], [3, 4, 5], [4, 5, 6], [2, 7, 8], [2, 8, 9]])
        path = _outline(p, f)
        self.assertEqual(path.count("M"), 1)
        self.assertIn("2.00,4 ", path)
        self.assertIn("4.00,4 ", path)
        self.assertEqual(path, _outline(p, np.repeat(f[:, ::-1], 2, axis=0)))

    def test_bad_targets_and_geometry_rejected(self):
        for targets in ({"ignored": 1}, {"</script>": 1}, {"face_width": 0}, {"chin_z": 100001},
                        {"skull_depth": float("nan")}, {"crown_z": True}):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                self.page(targets)
        self.faces[0, 0] = -1
        with self.assertRaises(ValueError):
            self.page({})


if __name__ == "__main__":
    unittest.main()
