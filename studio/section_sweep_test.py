"""Dense closed cuts, strict crossing semantics and bounded broad-phase batches."""
import unittest

import numpy as np

from morpheion_agentkit.body_scan import component
from morpheion_agentkit.profile_field import _candidate_pairs, crossings, has_crossings


def ring(p):
    return np.stack((p, np.roll(p, -1, axis=0)), axis=1)


class DenseSections(unittest.TestCase):
    def test_welding_must_not_change_crossing_result(self):
        # A submicron jog between two oblique edges can turn in either
        # direction when the endpoint keys are rounded for connectivity.
        for a, b, crossed in (([11, 11], [-2, 4], False), ([-8, 11], [-13, 6], True)):
            jog = np.array([a, b]) * 1e-7
            raw = ring(np.array([[-.10, -.101], *jog, [.103, .1], [.103, -1.], [-.10, -1.]]))
            self.assertEqual(has_crossings(raw), crossed)
            self.assertNotEqual(has_crossings(raw.round(6)), crossed)
            for lines in (raw, raw[::-1, ::-1], raw[[5, 4, 0, 2, 1, 3]]):
                result = component(lines, 0)
                self.assertEqual(result["状态"], "自交" if crossed else "闭环")
                self.assertEqual("围" in result, not crossed)

    def test_crossing_on_unselected_component(self):
        skin = ring(np.array([[-1., -1.], [1., -1.], [1., 1.], [-1., 1.]]))
        remote = ring(np.array([[4., 0.], [6., 2.], [4., 2.], [6., 0.]]))
        cut = np.vstack([remote, skin])
        self.assertEqual(component(cut, 0)["状态"], "闭环")
        self.assertEqual(component(cut, 5)["状态"], "自交")

    def test_dense_closed_and_crossed(self):
        a = 2 * np.pi * np.arange(8192) / 8192
        p = np.stack([7 * np.cos(a), 3 * np.sin(a)], axis=1)
        r = component(ring(p), 0)
        self.assertEqual(r["状态"], "闭环")
        self.assertAlmostEqual(r["面积"], 21 * np.pi, 4)
        p[1:3000] = p[1:3000][::-1]
        r = component(ring(p), 0)
        self.assertEqual(r["状态"], "自交")
        self.assertNotIn("围", r)

    def test_interval_sweep_against_all_pairs(self):
        rng = np.random.default_rng(708)
        for lines in (rng.normal(size=(81, 2, 2)), rng.integers(-4, 5, size=(134, 2, 2))):
            for x in (lines, lines[:, :, ::-1], lines[::-1]):
                low, high = x.min(1), x.max(1)
                i, j = np.triu_indices(len(x), 1)
                good = ((low[i] <= high[j]) & (high[i] >= low[j])).all(1)
                got = np.hstack([np.array(v) for v in _candidate_pairs(x)]).T
                np.testing.assert_array_equal(sorted(map(tuple, got)), np.c_[i[good], j[good]])
                self.assertEqual(has_crossings(x), bool(len(crossings(x))))

    def test_no_lost_pairs_between_batches(self):
        # All boxes coincide and shared endpoints are deliberately ignored.
        lines = np.tile([[0., 0.], [1., 1.]], (543, 1, 1))
        batches = list(_candidate_pairs(lines))
        self.assertGreater(len(batches), 2)
        self.assertLessEqual(max(len(i) for i, j in batches), 65536)
        np.testing.assert_array_equal(np.hstack(batches), np.triu_indices(len(lines), 1))
        self.assertFalse(has_crossings(lines))
        # Only the last two lines cross, with the rest parallel to each other.
        lines[:-2, 1, 1] = .05
        lines[-2:] = [[[0, .5], [1, 1]], [[0, 1], [1, .5]]]
        self.assertTrue(has_crossings(lines))

    def test_endpoints_and_empty(self):
        self.assertFalse(has_crossings([]))
        self.assertFalse(has_crossings([[[0, 0], [2, 2]], [[2, 2], [4, 3]]]))
        self.assertFalse(has_crossings([[[0, 0], [0, 1]], [[0, 0], [0, .5]]]))
        self.assertTrue(has_crossings([[[0, 0], [0, 1]], [[-1, .5], [1, .5]]]))
        with self.assertRaises(ValueError):
            has_crossings([[[0, 0], [0, 1]], [[np.nan, 0], [0, 0]]])
