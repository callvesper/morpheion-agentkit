"""Exact visibility across both projected-grid expansion boundaries."""
import unittest

import numpy as np

from morpheion_core import projection


class VisibilityTests(unittest.TestCase):
    def test_chunked_indices(self):
        counts = np.array([0, 8, 0, 1, 0, 0, 3, 4, 0])
        expected = [(k, j) for k, n in enumerate(counts) for j in range(n)]
        for size in (1, 2, 3, 4, 8, 9, 20):
            actual = []
            for link, index in projection._expand_batches(counts, size):
                self.assertLessEqual(len(link), size)
                actual.extend(zip(link.tolist(), index.tolist()))
            self.assertEqual(expected, actual)
        self.assertEqual(list(projection._expand_batches(np.zeros(4, int), 3)), [])
        self.assertEqual(list(projection._expand_batches(np.zeros(0, int), 3)), [])

    def test_random_queries_agree_with_rays(self):
        rng = np.random.default_rng(321)
        p = rng.normal(size=(250, 3))
        f = np.arange(180).reshape(-1, 3)
        ids = rng.permutation(len(p))
        for axis in range(3):
            coords = np.roll(p, axis, axis=1)
            for sign in (1, -1):
                query = coords * [1, 1, sign]
                depths = projection.rays(query, f, "Z", query[ids, :2])
                expected = depths <= query[ids, 2] + 1.e-6
                np.testing.assert_array_equal(projection.visible(query, f, ids), expected)

    def test_many_grid_links(self):
        # 160^2 cells times 100 faces used to exceed the first expansion cap.
        x, y = np.meshgrid(np.arange(160), np.arange(160))
        points = np.column_stack([x.ravel(), y.ravel(), np.zeros(x.size)])
        vertices = np.vstack((points, [[0, 0, 1], [159, 0, 1], [0, 159, 1]]))
        faces = np.tile(np.arange(3) + x.size, (100, 1))
        np.testing.assert_array_equal(projection.visible(vertices, faces, np.arange(x.size)),
                                      (x + y).ravel() > 159)

    def test_dense_cell_and_depth_tolerance(self):
        # One bin with more targets than a batch, over five million pairs.
        # The first 50 faces miss the query and the last face covers it.
        n = 100_001
        points = np.zeros((n, 3))
        points[:, :2] = .75
        points[::2, 2] = 1 - .5e-6
        points[1::2, 2] = 1 - 1.5e-6
        vertices = np.vstack((points, [[0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]]))
        faces = n + np.vstack((np.tile([0, 1, 2], (50, 1)), [1, 2, 3]))
        ids = np.arange(n)[::-1]
        np.testing.assert_array_equal(projection.visible(vertices, faces, ids), ids % 2 == 0)

    def test_edge_on_collapsed_projection(self):
        p = np.zeros((6000, 3))
        p[:, 2] = np.arange(len(p))
        f = np.arange(len(p)).reshape(-1, 3)
        self.assertTrue(projection.visible(p, f, np.arange(len(p))).all())
        self.assertEqual(projection.visible(p, f, np.array([], int)).size, 0)
        self.assertTrue(projection.visible(p, f[:0], np.arange(7)).all())


if __name__ == "__main__":
    unittest.main()
