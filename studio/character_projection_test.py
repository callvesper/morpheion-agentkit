"""Synthetic drawing rows and assembled geometry, with no character files."""
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree

import numpy as np

from character_preview import compare
from head_sections import measure, projected_span


def model():
    """Diamond sections. The cropped jaw is 5/6 of its projected width."""
    vertices, faces = [], []

    def shell(levels):
        for i, (z, half, front, side, back) in enumerate(levels):
            start = len(vertices)
            vertices.extend(((0, front, z), (half, side, z), (0, back, z), (-half, side, z)))
            if i:
                for index in range(4):
                    a, b = start+index, start+(index+1)%4
                    faces.extend(((a-4, b-4, b), (b, a, a-4)))

    shell([(z, 12+z/4, -80, -20, 60) for z in (60, 68, 103.2, 132, 260)])
    # This rear neck extends past the chin in projection. It ends below the jaw.
    shell([(z, 65, -15, 12, 45) for z in (0, 80)])
    return np.array(vertices, float), np.array(faces)


class Projection(unittest.TestCase):
    def test_internal_ruler_is_unchanged(self):
        p, f = model()
        blank = measure(p, f)
        self.assertAlmostEqual(blank["jaw_width"], 63.)
        self.assertAlmostEqual(blank["chin_width"], 58*38/60)
        for indices in (f, f[::-1, ::-1]):
            self.assertAlmostEqual(projected_span(p, indices, 103.2), 75.6)
            self.assertAlmostEqual(projected_span(p, indices, 103.2, axis=1), 140.)
            self.assertAlmostEqual(projected_span(p, indices, 68.), 130.)
            self.assertAlmostEqual(projected_span(p+[13., 200., 0.], indices, 103.2), 75.6)

    def test_interval_endpoints_and_misses(self):
        p = np.array([[-4, 1, 0], [4, 1, 0], [.1, 1, 8], [888, 0, 4]])
        f = np.array([[0, 1, 2]])
        self.assertEqual(projected_span(p, f, 0.), 8.)
        self.assertAlmostEqual(projected_span(p, f, 4.), 4.)
        self.assertIsNone(projected_span(p, f, 8.))  # Only a point.
        self.assertIsNone(projected_span(p, f, 9.))
        self.assertIsNone(projected_span(p, f, 4., axis=1))
        with self.assertRaises(ValueError):
            projected_span(p, f, np.nan)

    def report(self, raw, features=None, *, extra_part=False, excluded=(), eye_fit=None):
        p, f = model()
        blank = measure(p, f)
        # The solved chin and the optimisation target are intentionally
        # different from the observed registration and contour width.
        blank["chin_z"] = 63.
        drawing = dict(top_y=7., chin_y=407., mm_per_pixel=.5, raw_mm=raw,
                       features_px=features or {}, excluded=excluded, targets=dict(jaw_width=70.))
        joint = dict(head_scale=1.3, origin_mm=[2., 4., 260.])
        report = dict(body=dict(height_mm=1680.), joint=joint,
                      eyes={"L": dict(seam_ids=[0, 1, 2, 3])},
                      mouth=dict(seam_ids=[4, 5, 6, 7], parameters={"z": 86.}))

        report["eye_fit"] = eye_fit or {}

        def placed(points):
            return (points-joint["origin_mm"])*joint["head_scale"]+[0., 0., 1680.]

        parts = [dict(name="Skin", v=placed(p), f=f)]
        if extra_part:
            # A wider component is visible on the right in the assembled view.
            points = np.array([[32, -40, 90], [48, -40, 90], [48, -40, 110], [32, -40, 110]])
            parts.append(dict(name="Extra", v=placed(points), f=[[0, 1, 2, 3]]))
        with tempfile.TemporaryDirectory() as d:
            rows = compare(drawing, blank, parts, report, Path(d))
            chart = (Path(d)/"fit.svg").read_text(encoding="utf-8")
        ElementTree.fromstring(chart)
        self.assertTrue(all(row["independent_acceptance"] is False for row in rows))
        return {row["metric"]: row for row in rows}, chart

    def test_fitted_width_is_measured_at_image_row_on_assembled_geometry(self):
        ref = dict(chin_z=60., jaw_width=63., chin_width=29.)
        rows, chart = self.report(ref, dict(eye_width=32., mouth_width=40.))
        jaw = rows["jaw_width"]
        self.assertEqual(jaw["scope"], "front_projection")
        self.assertEqual(jaw["row_y_px"], 320.6)
        self.assertEqual(jaw["section_z_mm"], 103.2)
        self.assertEqual(jaw["image_px"], 126.)
        self.assertEqual(jaw["model_px"], 151.2)
        self.assertEqual(jaw["error_px"], 25.2)
        self.assertIn("151.20", chart)
        self.assertEqual(rows["eye_width"]["scope"], "eye_seam")
        self.assertEqual(rows["mouth_width"]["scope"], "mouth_seam")
        other, _ = self.report(ref, extra_part=True)
        self.assertEqual(other["jaw_width"]["model_px"], (48.+37.8)/.5)

    def test_detected_rim_overrides_ink_band_only_when_applied(self):
        raw = dict(chin_z=60.)
        features = dict(eye_center=80., eye_height=24.)
        fit = dict(central_rims_px=[74., 90.], applied={"upper_lid_z": -2.})
        rows, _ = self.report(raw, features, eye_fit=fit)
        self.assertEqual(rows["eye_center"]["image_px"], 82.)
        self.assertEqual(rows["eye_height"]["image_px"], 16.)
        fit["applied"] = {"pupil_width_ratio": .25}
        rows, _ = self.report(raw, features, eye_fit=fit)
        self.assertEqual(rows["eye_center"]["image_px"], 80.)
        self.assertEqual(rows["eye_height"]["image_px"], 24.)

    def test_missing_projection_is_not_reported_as_zero(self):
        p = np.array([[-4, -70, 151], [4, -70, 151], [0, -60, 200]])
        parts = [dict(name="Skin", v=p, f=[[0, 1, 2]])]
        drawing = dict(top_y=7., chin_y=407., mm_per_pixel=.5,
                       raw_mm=dict(chin_z=60., jaw_width=65.), features_px={})
        with tempfile.TemporaryDirectory() as d:
            rows = compare(drawing, dict(crown_z=260.), parts, {}, Path(d))
        jaw = next(r for r in rows if r["metric"] == "jaw_width")
        self.assertEqual(jaw["reason"], "no_projected_interval")
        self.assertIsNone(jaw["model_px"])
        self.assertIsNone(jaw["error_px"])

    def test_excluded_source_lines_stay_missing(self):
        rows, chart = self.report(dict(chin_z=60.), excluded=["jaw_width", "skull_depth"])
        for name in ("jaw_width", "skull_depth"):
            self.assertEqual(rows[name]["reason"], "reference_section_unobserved")
            self.assertIsNone(rows[name]["image_px"])
            self.assertIsNone(rows[name]["model_px"])
            self.assertIsNone(rows[name]["error_px"])
        self.assertNotIn("<circle", chart)
        self.assertIn("原图截面缺测", chart)

    def test_neck_and_registration_have_no_visual_residual(self):
        rows, chart = self.report(dict(chin_z=60., chin_width=29.))
        self.assertEqual(rows["chin_width"]["silhouette_span_px"], 260.)
        self.assertEqual(rows["chin_width"]["reason"], "neck_boundary_unconfirmed")
        self.assertEqual(rows["chin_z"]["scope"], "blank_registration")
        for row in rows.values():
            self.assertEqual(row["status"], "missing")
            self.assertIsNone(row["model_px"])
            self.assertIsNone(row["error_px"])
        self.assertNotIn("<circle", chart)
        self.assertNotIn("None", chart)
        self.assertIn("缺测", chart)
        self.assertIn("独立验收", chart)


if __name__ == "__main__":
    unittest.main()
