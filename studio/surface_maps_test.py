"""CPU map tests in world millimetres. No Blender session or external asset required."""
import json
from pathlib import Path
import struct
import tempfile
import unittest

import numpy as np

from morpheion_core.inspect_surface import scan
from storage import sha
from surface_maps import AXES, SIZE, STATES, _frame, _raster, _render, publish


def plane(z=0., n=2, offset=0.):
    x, y = np.meshgrid(*(np.linspace(-1, 1, n),)*2)
    p = np.column_stack((x.ravel()+offset, np.full(x.size, z), y.ravel()))
    k = np.arange(n*n).reshape(n, n)[:-1, :-1].ravel()
    f = np.vstack((np.column_stack((k, k+1, k+n)), np.column_stack((k+n, k+1, k+n+1))))
    report, fields = scan(p, f, fields=True)
    return dict(p=p, f=f, fields=fields, version=report["版本"])


def render(item, view="-Y", roi=None):
    return _render(item, *_frame([item], view, roi), roi, size=63)


class Maps(unittest.TestCase):
    def test_depth_uses_surfaces_outside_box(self):
        box = [-.5, 0., -.5, .5, 1., .5]
        item = plane(0., n=19)
        _, counts = render(item, roi=box)
        self.assertGreater(counts["valid"], 2000)
        # There are no vertices of the front sheet in the box, but it covers every pixel.
        front = plane(-1.)
        p = np.vstack((item["p"], front["p"]))
        f = np.vstack((item["f"], front["f"] + len(item["p"])))
        _, fields = scan(p, f, fields=True, roi_box=box)
        item = dict(p=p, f=f, fields=fields)
        for triangles in (f, f[::-1]):
            images, stats = render(dict(item, f=triangles), roi=box)
            self.assertEqual(stats["outside"], 63*63)
            for frame in images:
                self.assertTrue((frame == STATES["outside"]).all())
        _, opposite = render(item, view="Y", roi=box)
        self.assertGreater(opposite["valid"], 2000)

    def test_channels_and_mask_priority(self):
        item = plane(n=21)
        fields = item["fields"]
        low, _ = render(item)
        fields["angles"][:, 1] = 4.
        fields["curvature"][:] = .1
        fields["normal"][:, 0] = .05
        high, _ = render(item)
        for a, b in zip(low, high):
            self.assertTrue(np.any(a[31, 31] != b[31, 31]))
        self.assertGreater(high[0][31, 31, 0], high[0][31, 31, 2])
        fields["curvature"][:] = -.1
        negative, _ = render(item)
        self.assertLess(negative[0][31, 31, 0], negative[0][31, 31, 2])
        for field, state in (("valid", "unmeasured"), ("occluded", "occluded"), ("protected", "protected")):
            fields[field][:] = field != "valid"
            images, counts = render(item)
            self.assertGreater(counts[state], 0)
            for frame in images:
                np.testing.assert_array_equal(frame[31, 31], STATES[state])

    def test_axes_and_frame(self):
        a, b = plane(), plane(offset=2., n=4)
        for view in AXES:
            basis, center, span = _frame([a, b], view, None)
            np.testing.assert_array_equal(np.cross(*basis.T[:2]), basis[:, 2])
            np.testing.assert_array_equal(center, [1, 0, 0])
            self.assertEqual(span, _frame([b, a], view, None)[2])
        with self.assertRaises(ValueError):
            render(a, view="bad")
        with self.assertRaises(ValueError):
            render(a, roi=[0, 1, 2, -1, 3, 4])

    def test_batched_fragments(self):
        # Each triangle's projected footprint straddles multiple raster batches.
        p = np.array([[-5., -5., 3.], [1050., -5., 3.], [-5., 1050., 3.]])
        v = np.vstack((p, p+[0., 0., -1.]))
        pix, vertices, weights = _raster(v, np.array([[0, 1, 2], [3, 4, 5]]), 512)
        self.assertEqual(len(pix), 512*512)
        self.assertTrue((vertices <= 2).all())
        np.testing.assert_allclose(weights.sum(axis=1), 1.)

    def test_paired_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "maps"
            a, b = plane(n=17), plane(n=21, offset=1.)
            result = publish(dest, b, a)
            self.assertEqual(result["versions"], [a["version"], b["version"]])
            self.assertEqual(len(result["images"]), 3)
            self.assertEqual(result, json.loads((dest / "result.json").read_bytes()))
            self.assertEqual(result["pixel_provenance"], "FITTED")
            for file in result["images"]:
                self.assertEqual(struct.unpack(">II", Path(file).read_bytes()[16:24]), (SIZE*2, SIZE+160))
            status = json.loads((dest / "STATIC_ACCEPTANCE_STATUS.json").read_bytes())
            self.assertEqual(status["pixel_provenance"], "FITTED")
            for file, expected in status["files"].items():
                self.assertEqual(sha(dest / file), expected)
            with self.assertRaises(ValueError):
                publish(dest, b)
            with self.assertRaises(ValueError):
                publish(dest.parent / "side", b, view="X")
            self.assertFalse((dest.parent / "side").exists())


if __name__ == "__main__":
    unittest.main()
