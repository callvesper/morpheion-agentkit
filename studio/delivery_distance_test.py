"""Analytic triangle clearances and independent checks of pruning and budget limits."""
import unittest

import numpy as np

from delivery_distance import Budget, _distance2, relation


def mesh(*triangles):
    v = np.asarray(triangles, dtype=float).reshape(-1, 3)
    return {"v": v, "f": np.arange(len(v)).reshape(-1, 3)}


GROUND = np.array([[0, 0, 0], [8, 0, 0], [0, 8, 0]], dtype=float)


class TrianglePairs(unittest.TestCase):
    def compare(self, a, b, gap, count):
        for left, right in ((a, b), (b, a)):
            got = relation(left, right)
            self.assertAlmostEqual(got["distance_mm"], gap, places=10)
            self.assertEqual(got["intersection_pairs"], count)

    def test_face_and_edge_interiors(self):
        # The closest point lies strictly inside the opposing face.
        tip = [[1, 1, 1.5], [2, 1, 3], [1, 2, 3]]
        self.compare(mesh(GROUND), mesh(tip), 1.5, 0)
        # Only the two skew edge interiors attain this distance. Measuring
        # either mesh's vertices against the other surface gives a larger gap.
        a = np.array([[-2, 0, 0], [2, 0, 0], [0, 0, -2.]])
        b = np.array([[0, 0, 5], [0, 3, 2], [0, -3, 2.]])
        self.compare(mesh(a), mesh(b), 2., 0)
        q, _ = np.linalg.qr(np.random.default_rng(77).normal(size=(3, 3)))
        self.compare(mesh(a @ q), mesh(b[::-1] @ q), 2., 0)

    def test_piercing_touch_and_coplanarity(self):
        # No vertex or edge-to-edge minimum is zero for this piercing.
        blade = [[1, 2, -3], [1, 2, 3], [3, 4, 3]]
        self.compare(mesh(GROUND), mesh(blade), 0, 1)
        self.compare(mesh(GROUND), mesh(GROUND + [8, 0, 0]), 0, 1)
        self.compare(mesh(GROUND), mesh(GROUND + [8, 0, 1e-6]), 1e-6, 0)
        self.compare(mesh(GROUND), mesh(GROUND * .1 + [1, 1, 0]), 0, 1)
        # Coplanar edge crossings with no vertex inside either triangle.
        x = [[-2, -1, 0], [2, -1, 0], [0, 2, 0]]
        y = [[-2, 1, 0], [2, 1, 0], [0, -2, 0]]
        self.compare(mesh(x), mesh(y), 0, 1)

    def test_disjoint_boxes_and_pair_counts(self):
        # Odd and unequal tree sizes. Only corresponding tiles can touch.
        a = [GROUND + [n * 20, 0, 0] for n in range(35)]
        b = [GROUND + [n * 20, 0, (n % 3)] for n in range(11)]
        self.compare(mesh(*a), mesh(*b[::-1]), 0, 4)
        self.compare(mesh(*a), mesh(b[1] + [0, 0, .125]), 1.125, 0)
        # Multiple coincident pairs count independently, including shared edges.
        self.compare(mesh(GROUND, GROUND), mesh(GROUND, GROUND), 0, 4)
        self.compare(mesh(GROUND), mesh(GROUND + [10, 0, 0]), 2., 0)

    def test_pruning_against_full_cartesian_product(self):
        rng = np.random.default_rng(273)
        for n, m in [(1, 43), (19, 8), (80, 64)]:
            a = rng.normal(size=(n, 3, 3))
            for shift in (0., 4.):
                b = rng.normal(size=(m, 3, 3)) + shift
                all_pairs = _distance2(np.repeat(a, m, axis=0), np.tile(b, (n, 1, 1)))
                self.compare(mesh(*a), mesh(*b), np.sqrt(all_pairs.min()), int((all_pairs == 0).sum()))

    def test_refuse_incomplete_results(self):
        a = mesh(GROUND)
        for budget in (Budget(faces=1), Budget(boxes=0), Budget(candidates=0)):
            with self.assertRaises(ValueError):
                relation(a, a, budget=budget)
        shared = Budget(candidates=1)
        relation(a, a, budget=shared)
        with self.assertRaises(ValueError):
            relation(a, a, budget=shared)
        for invalid in (mesh(), mesh(np.zeros((3, 3))), mesh(GROUND * np.nan),
                        dict(v=GROUND, f=[[-1, 0, 1]])):
            with self.assertRaises(ValueError):
                relation(a, invalid)


if __name__ == "__main__":
    unittest.main()
