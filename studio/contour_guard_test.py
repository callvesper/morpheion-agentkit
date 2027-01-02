"""Rejection and boundary tests for contour fitting on one isolated loft band.

The recipe and build call match loft_test.SectionDeform.setUp. No project,
scene, character, or reference artwork is read.
"""

import unittest

import numpy as np

from contour_fit import fit_contour
from head_sections import projected_bounds
from morpheion_core.loft import build


SECTION = dict(截面=[[0, 40, 36], [60, 40, 36], [120, 40, 36]], 环点=32, 分段=48)
BOUNDS = [20, 100]
TARGETS = [[40, -19.0, 19.0], [60, -18.0, 19.0], [80, -19.0, 19.0]]


class ContourGuard(unittest.TestCase):
    def setUp(self):
        self.mesh, _ = build(SECTION)
        self.vertices = self.mesh["v"].copy()
        self.faces = self.mesh["f"].copy()
        z = self.vertices[:, 2]
        inside = np.flatnonzero((z > BOUNDS[0]) & (z < BOUNDS[1]))
        self.assertTrue(len(inside))
        self.seed = int(inside[np.argmin(np.abs(z[inside] - 60.0))])
        self.assertTrue(BOUNDS[0] < z[self.seed] < BOUNDS[1])

    def tearDown(self):
        np.testing.assert_array_equal(self.mesh["v"], self.vertices)
        np.testing.assert_array_equal(self.mesh["f"], self.faces)

    def fit(self, **changes):
        arguments = dict(seed=self.seed, bounds=BOUNDS, targets=TARGETS)
        arguments.update(changes)
        report, changed = fit_contour(self.mesh, **arguments)
        np.testing.assert_array_equal(self.mesh["v"], self.vertices)
        np.testing.assert_array_equal(self.mesh["f"], self.faces)
        return report, changed

    def assertOriginal(self, report, changed, status):
        self.assertEqual(report["status"], status)
        np.testing.assert_array_equal(changed, self.vertices)
        np.testing.assert_array_equal(self.mesh["v"], self.vertices)

    def test_missing_edge_returns_original(self):
        for left, right in ((None, 19.0), (19.0, None), (None, None)):
            with self.subTest(left=left, right=right):
                targets = [[40, left, right], [60, -18.0, 19.0], [80, -19.0, 19.0]]
                report, changed = self.fit(targets=targets)
                self.assertOriginal(report, changed, "missing")

    def test_limit_refusal_returns_original(self):
        report, changed = self.fit(limit=0.5)
        self.assertOriginal(report, changed, "blocked")

    def test_tolerance_refusal_returns_original(self):
        # Valid observations at off-grid heights miss the default 0.01 mm tolerance.
        targets = [[40.5, -18.0, 18.0], [45.5, -19.0, 19.0], [50.5, -18.0, 18.0]]
        report, changed = self.fit(targets=targets)
        self.assertOriginal(report, changed, "blocked")

    def test_pin_conflict_returns_original(self):
        z = self.vertices[:, 2]
        ring = np.flatnonzero(np.isclose(z, 60.0, atol=1e-9))
        self.assertTrue(len(ring))
        pin = int(ring[np.argmax(np.abs(self.vertices[ring, 0]))])
        report, changed = self.fit(pins=[pin])
        self.assertOriginal(report, changed, "blocked")

    def test_invalid_targets_raise(self):
        cases = [
            ("empty targets", []),
            ("targets not a list", None),
            ("short row", [[40, -19.0]]),
            ("descending heights", [[60, -18.0, 19.0], [40, -19.0, 19.0], [80, -19.0, 19.0]]),
            ("duplicate heights", [[40, -19.0, 19.0], [40, -18.0, 19.0], [80, -19.0, 19.0]]),
            ("height below band", [[10, -19.0, 19.0]]),
            ("height on lower bound", [[20, -19.0, 19.0]]),
            ("height on upper bound", [[100, -19.0, 19.0]]),
            ("swapped edges", [[40, 19.0, -19.0]]),
            ("equal edges", [[40, 0.0, 0.0]]),
            ("non-finite height", [[float("nan"), -19.0, 19.0]]),
            ("non-finite left edge", [[40, float("nan"), 19.0]]),
            ("non-finite right edge", [[40, -19.0, float("inf")]]),
        ]
        for name, targets in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.fit(targets=targets)
                np.testing.assert_array_equal(self.mesh["v"], self.vertices)
                np.testing.assert_array_equal(self.mesh["f"], self.faces)

    def test_invalid_parameters_raise(self):
        cases = [
            ("empty bounds", dict(bounds=[])),
            ("short bounds", dict(bounds=[20])),
            ("long bounds", dict(bounds=[20, 100, 120])),
            ("non-finite bounds", dict(bounds=[20, float("nan")])),
            ("reversed bounds", dict(bounds=[100, 20])),
            ("zero limit", dict(limit=0.0)),
            ("negative limit", dict(limit=-1.0)),
            ("non-finite limit", dict(limit=float("inf"))),
            ("negative tolerance", dict(tolerance=-0.01)),
            ("non-finite tolerance", dict(tolerance=float("nan"))),
            ("seed below band", dict(seed=0)),
            ("negative pin", dict(pins=[-1])),
            ("pin out of range", dict(pins=[len(self.vertices)])),
        ]
        for name, change in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.fit(**change)
                np.testing.assert_array_equal(self.mesh["v"], self.vertices)
                np.testing.assert_array_equal(self.mesh["f"], self.faces)

    def test_joint_correction_returns_fitted(self):
        report, changed = self.fit()
        self.assertEqual(report["status"], "fitted")
        changed = np.asarray(changed, float)
        self.assertEqual(changed.shape, self.vertices.shape)
        self.assertTrue(np.isfinite(changed).all())
        self.assertFalse(np.array_equal(changed, self.vertices))
        for height, left, right in TARGETS:
            edges = projected_bounds(changed, self.faces, height)
            self.assertIsNotNone(edges)
            self.assertLessEqual(abs(edges[0] - left), 0.01)
            self.assertLessEqual(abs(edges[1] - right), 0.01)
        # Vertices on the declared Z endpoints are locked.
        on_bounds = np.isclose(self.vertices[:, 2], BOUNDS[0], atol=1e-9)
        on_bounds |= np.isclose(self.vertices[:, 2], BOUNDS[1], atol=1e-9)
        self.assertTrue(on_bounds.any())
        np.testing.assert_array_equal(changed[on_bounds], self.vertices[on_bounds])

    def test_already_within_tolerance_is_unchanged(self):
        targets = [
            [height, *projected_bounds(self.vertices, self.faces, height)]
            for height in (40.0, 60.0, 80.0)
        ]
        report, changed = self.fit(targets=targets)
        self.assertOriginal(report, changed, "unchanged")
        # A deviation smaller than the default 0.01 mm tolerance is also left alone.
        near = [[40.0, -19.996, 20.0], [60.0, -20.0, 20.0], [80.0, -20.0, 20.0]]
        report, changed = self.fit(targets=near)
        self.assertOriginal(report, changed, "unchanged")


if __name__ == "__main__":
    unittest.main()
