"""Calibration, revision replay and assembly checks on a character-free loft band."""
import unittest

import numpy as np

from character_contour import calibrated_request, revise, verify_assembly
from contour_fit_test import BASE
from head_sections import projected_bounds
from morpheion_core.loft import build

REF = dict(front=dict(source_size=[400, 300]), top_y=20.0, chin_y=280.0, mm_per_pixel=0.5, center_x=200.0)
REQUEST = dict(bounds=[20.0, 100.0], targets=[[40.0, -19.0, 19.0], [60.0, -18.0, 19.0], [80.0, -19.0, 19.0]],
               pins=[], limit=2.0, tolerance=0.01)


class Calibration(unittest.TestCase):
    def test_pixel_rows_calibrate_and_fit(self):
        marks = dict(bounds_y_px=[110, 250],
                     rows_px=[[140, 162.0, 238.0], [180, 162.0, 238.0], [220, 162.0, 238.0]])
        request = calibrated_request(marks, REF, 140.0)
        self.assertEqual(request, dict(bounds=[25.0, 95.0], pins=[], limit=3.0, tolerance=0.1,
            targets=[[40.0, -19.0, 19.0], [60.0, -19.0, 19.0], [80.0, -19.0, 19.0]]))
        mesh, _ = build(BASE)
        revised, record, report = revise(mesh, request, None)
        self.assertEqual((report["status"], report["mode"], record is not None), ("fitted", "width", True))
        for z, left, right in request["targets"]:
            np.testing.assert_allclose(projected_bounds(revised["v"], revised["f"], z),
                                       [left, right], atol=1e-9, rtol=0)
        custom = calibrated_request(dict(bounds_y_px=[110, 250], rows_px=[[180, 162.0, None]],
                                         limit_mm=1.5, tolerance_mm=0.05, pins=[3]), REF, 140.0)
        self.assertEqual((custom["targets"], custom["pins"], custom["limit"], custom["tolerance"]),
                         ([[60.0, -19.0, None]], [3], 1.5, 0.05))

    def test_out_of_range_pixels_are_rejected(self):
        good = dict(bounds_y_px=[110, 250], rows_px=[[180, 162.0, 238.0]])
        cases = {
            "band above crown": dict(good, bounds_y_px=[19, 250]),
            "band past chin": dict(good, bounds_y_px=[110, 281]),
            "reversed band": dict(good, bounds_y_px=[250, 110]),
            "row at band top": dict(good, rows_px=[[110, 162.0, 238.0]]),
            "rows not descending": dict(good, rows_px=[[200, 162.0, 238.0], [180, 162.0, 238.0]]),
            "row at chin": dict(good, rows_px=[[280, 162.0, 238.0]]),
            "edge left of image": dict(good, rows_px=[[180, -0.1, 238.0]]),
            "edge past width": dict(good, rows_px=[[180, 162.0, 400.0]]),
            "reversed edges": dict(good, rows_px=[[180, 238., 162.]]),
            "too many rows": dict(good, rows_px=[[y, 162.0, 238.0] for y in range(111, 174)]),
        }
        for name, marks in cases.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                calibrated_request(marks, REF, 140.0)


class Revision(unittest.TestCase):
    def test_fit_replays_identically(self):
        mesh, _ = build(BASE)
        original = mesh["v"].copy()
        revised, record, report = revise(mesh, REQUEST, None)
        self.assertEqual((report["status"], report["mode"], report["replayed"], report["peak_after_mm"]),
                         ("fitted", "joint", False, 0.0))
        replay, again, replay_report = revise(mesh, None, record)
        self.assertEqual((replay_report["replayed"], replay_report["status"]), (True, "fitted"))
        np.testing.assert_array_equal(replay["v"], revised["v"])
        self.assertEqual(again, record)
        np.testing.assert_array_equal(mesh["v"], original)

    def test_changed_baseline_or_result_is_rejected(self):
        mesh, _ = build(BASE)
        _, record, _ = revise(mesh, REQUEST, None)
        faces = mesh["f"].copy(); faces[0] = faces[0][::-1]
        vertices = mesh["v"].copy(); vertices[0, 0] += 1.0
        polygons = [list(face) for face in mesh["faces"]]; polygons[0].reverse()
        for changed in (dict(mesh, f=faces), dict(mesh, v=vertices), dict(mesh, faces=polygons)):
            with self.subTest(), self.assertRaisesRegex(ValueError, "基底或拓扑已改变"):
                revise(changed, None, record)
        with self.assertRaisesRegex(ValueError, "无法复现轮廓修订结果"):
            revise(mesh, None, dict(record, result_sha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "轮廓修订格式错误"):
            revise(mesh, REQUEST, record)

    def test_pins_block_moving_edits_and_keep_fixed(self):
        mesh, _ = build(BASE)
        z = mesh["v"][:, 2]; original = mesh["v"].copy()
        ring = np.flatnonzero(np.isclose(z, 60.0, atol=1e-9)); pin = int(ring[np.argmax(mesh["v"][ring, 0])])
        rejected, record, report = revise(mesh, {**REQUEST, "pins": [pin]}, None)
        self.assertEqual((report["status"], record), ("blocked", None))
        np.testing.assert_array_equal(rejected["v"], original)
        edge = int(np.flatnonzero(np.isclose(z, 20.0, atol=1e-9))[0])
        fitted, record, report = revise(mesh, {**REQUEST, "pins": [edge]}, None)
        self.assertEqual((report["status"], record is not None), ("fitted", True))
        np.testing.assert_array_equal(fitted["v"][edge], original[edge])


class Assembly(unittest.TestCase):
    def setUp(self):
        mesh, _ = build(BASE)
        revised, self.record, _ = revise(mesh, REQUEST, None)
        self.mesh = mesh
        self.skin = [dict(name="Skin", v=revised["v"], f=revised["f"])]

    def test_assembly_requires_the_revision(self):
        report = {"contour": {}}
        self.assertTrue(verify_assembly(self.skin, report, self.record))
        self.assertEqual(report["contour"]["assembled_peak_mm"], 0.0)
        lost = {"contour": {}}
        self.assertFalse(verify_assembly([dict(name="Skin", v=self.mesh["v"], f=self.mesh["f"])],
                                         lost, self.record))
        self.assertEqual((lost["contour"]["status"], lost["contour"]["reason"],
                          lost["contour"]["assembled_peak_mm"]),
                         ("blocked", "装配后轮廓超差，未输出修订", 3.0))

    def test_other_part_envelope_is_not_accepted(self):
        occluder = np.array([[-30.0, -30.0, 30.0], [30.0, -30.0, 30.0],
                             [30.0, -30.0, 90.0], [-30.0, -30.0, 90.0]])
        report = {"contour": {}}
        parts = self.skin + [dict(name="Hair", v=occluder, f=[[0, 1, 2], [0, 2, 3]])]
        self.assertFalse(verify_assembly(parts, report, self.record))
        self.assertEqual((report["contour"]["status"], report["contour"]["reason"],
                           report["contour"]["missing_z_mm"]),
                         ("missing", "装配后无法确认目标外轮廓", [40.0]))
        occluder[:,0] = [-19,0,0,-19]
        report = {'contour': {'stroke': {}}}
        self.assertFalse(verify_assembly(parts, report, self.record))
        self.assertNotIn('stroke', report['contour'])


if __name__ == "__main__":
    unittest.main()
