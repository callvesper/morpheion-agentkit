"""In-memory CPU snapshot checks, including crop alignment in many-part assemblies."""
import unittest

import numpy as np

from fast_raster import render


FACES = np.array([[0, 1, 2], [2, 3, 0]], dtype=np.int32)
SQUARE = np.array([[-1, 0, -1], [1, 0, -1], [1, 0, 1], [-1, 0, 1]], dtype=float)
RED = (1., 0., 0.)
BLUE = (0., 0., 1.)


class FastRaster(unittest.TestCase):
    def test_color_and_occlusion(self):
        # At zero yaw the nearer surface has a more negative world Y.
        back = SQUARE, FACES, BLUE
        front = SQUARE * .5 - [0, 1, 0], FACES, RED
        views = [[0, 0], [180, 0]]
        images, camera, stats = render([back, front], views, 96, 96)
        self.assertEqual(images[0].dtype, np.uint8)
        self.assertEqual(images[0].shape, (96, 96, 3))
        self.assertGreater(images[0][48, 48, 0], images[0][48, 48, 2])
        self.assertLess(images[1][48, 48, 0], images[1][48, 48, 2])
        self.assertLess(images[0][14, 48, 0], images[0][14, 48, 2])
        self.assertTrue(all(not row["clipped"] and row["foreground_pixels"] > 0 for row in stats))
        reverse, _, _ = render([front, back], views, 96, 96, camera=camera)
        np.testing.assert_array_equal(images, reverse)
        gray, _, _ = render([back, front], views, 96, 96, gray=True)
        np.testing.assert_array_equal(gray[0][48, 48], gray[0][14, 48])

    def test_cropped_tiles_match_single_mesh(self):
        # Cropping changes tile dimensions and may change parity. Samples
        # must still line up exactly with the original full-frame pixel grid.
        parts = [(SQUARE + [i*2.5, i*.125, j*2.5], FACES, RED) for i in range(8) for j in range(6)]
        merged = np.vstack([v for v, _, _ in parts]), np.vstack([FACES + 4*i for i in range(48)]), RED
        views = [[0, 0], [27, 22], [-46, -11]]
        images, camera, stats = render(parts, views, 233, 166)
        whole, same, counts = render([merged], views, 233, 166, camera=camera)
        np.testing.assert_array_equal(images, whole)
        self.assertEqual(camera, same)
        self.assertEqual(counts, stats)

    def test_fixed_frame_and_loose_vertex(self):
        mesh = SQUARE, FACES, RED
        images, camera, _ = render([mesh], [[0, 0]], 128, 96)
        loose = np.vstack([SQUARE, [0, 0, 999]]), FACES, RED
        same, frame, _ = render([loose], [[0, 0]], 128, 96)
        np.testing.assert_array_equal(images, same)
        self.assertEqual(frame, camera)
        self.assertEqual(camera["center_mm"], [0, 0, 0])
        for x, any_hit in [(1, True), (10, False)]:
            moved = SQUARE + [x, 0, 0], FACES, RED
            _, _, (stats,) = render([moved], [[0, 0]], 128, 96, camera=camera)
            self.assertTrue(stats["clipped"])
            self.assertEqual(stats["foreground_pixels"] > 0, any_hit)

    def test_invalid(self):
        for part in [(SQUARE, FACES + 1, RED), (SQUARE, FACES, [-1, 0, 0]),
                     (SQUARE, FACES, [1]), (SQUARE * np.nan, FACES, RED)]:
            with self.assertRaises(ValueError):
                render([part], [[0, 0]], 96, 96)
        for settings in [dict(angles=[]), dict(angles=[[0, 361]]), dict(width=10), dict(camera={}),
                         dict(camera=dict(center_mm=[0, 1, 2], height_mm=-1))]:
            with self.assertRaises(ValueError):
                config = dict(angles=[[0, 0]], width=96, height=96)
                render([(SQUARE, FACES, BLUE)], **(config | settings))


if __name__ == "__main__":
    unittest.main()
