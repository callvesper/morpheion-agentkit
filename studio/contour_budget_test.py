"""Budget prechecks on one synthetic closed loft loop."""
import unittest
from unittest.mock import patch

import numpy as np

import contour_fit
from head_sections import projected_bounds
from morpheion_core.loft import build

ROWS = (40., 60., 80.)


class Budget(unittest.TestCase):
    def setUp(self):
        self.mesh, _ = build(dict(截面=[[0, 40, 36], [120, 40, 36]],
                                  环点=32, 分段=48))
        self.v = self.mesh["v"].copy()
        self.f = self.mesh["f"].copy()
        self.seed = int(np.argmin(np.abs(self.v[:, 2] - 60.)))
        self.edges = [projected_bounds(self.v, self.f, z) for z in ROWS]

    def targets(self, left_shift=0., right_shift=0.):
        return [[z, left + left_shift, right + right_shift]
                for z, (left, right) in zip(ROWS, self.edges)]

    def invoke(self, targets, **params):
        saved = [list(row) for row in targets]
        with patch.object(contour_fit, "deform_sections",
                          wraps=contour_fit.deform_sections) as called:
            try:
                result = contour_fit.fit_contour(
                    self.mesh, seed=self.seed, bounds=[20, 100],
                    targets=targets, **params)
                error = None
            except ValueError as exc:
                result, error = None, exc
            np.testing.assert_array_equal(self.mesh["v"], self.v)
            np.testing.assert_array_equal(self.mesh["f"], self.f)
            self.assertEqual(targets, saved)
        return result, called.call_count, error

    def test_dominant_edge_or_width_refuses_before_solving(self):
        for shifts, metric, minimum in (((2., 0.), "left", 1.99),
                                        ((0., -2.), "right", 1.99),
                                        ((1., -1.), "width", .995)):
            with self.subTest(metric=metric):
                result, calls, error = self.invoke(
                    self.targets(*shifts), limit=.5)
                self.assertIsNone(error)
                report, points = result
                self.assertTrue(report["budget"]["exceeded"])
                self.assertAlmostEqual(report["budget"]["lower_bound_mm"], minimum)
                self.assertEqual(report["budget"]["metric"], metric)
                self.assertEqual(report["status"], "blocked")
                self.assertEqual(calls, 0)
                np.testing.assert_array_equal(points, self.v)

    def test_equal_boundary_may_attempt(self):
        result, calls, error = self.invoke(
            self.targets(1.005, -1.005), limit=1., tolerance=.01)
        self.assertIsNone(error)
        report, points = result
        self.assertFalse(report["budget"]["exceeded"])
        self.assertEqual(report["budget"]["metric"], "width")
        self.assertAlmostEqual(report["budget"]["lower_bound_mm"], 1., places=8)
        self.assertGreater(calls, 0)
        self.assertIn(report["status"], ("fitted", "blocked"))
        self.assertEqual(points.shape, self.v.shape)

    def test_missing_and_invalid_inputs_do_not_solve(self):
        missing = self.targets()
        missing[0][1] = None
        result, calls, error = self.invoke(missing)
        self.assertIsNone(error)
        report, points = result
        self.assertEqual(report["status"], "missing")
        self.assertNotIn('budget', report)
        self.assertEqual(calls, 0)
        np.testing.assert_array_equal(points, self.v)
        for invalid in ([], [[40., 19., -19.]]):
            with self.subTest(invalid=invalid):
                result, calls, error = self.invoke(invalid)
                self.assertIsInstance(error, ValueError)
                self.assertEqual(calls, 0)
