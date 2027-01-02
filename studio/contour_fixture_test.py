"""P0-A contour fixtures: clipped gauge, eccentric center, occlusion, registration;
character-free shell through head_sections gauges, compare assembly mapping and
projection_measure first hits.
"""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from character_preview import _assembled, compare
from head_sections import _section, measure, projected_span, segments
from projection_measure import measure as outline_measure

# Closed diamond rings (z, half width, front Y, side Y, back Y); -25 front stays behind the Y<-54 chin window.
LEVELS = ((0.0, 30.0, -25.0, -20.0, 45.0), (60.0, 60.0, -80.0, -20.0, 60.0),
          (132.0, 60.0, -80.0, -20.0, 60.0), (260.0, 80.0, -80.0, -20.0, 60.0))
JOINT = dict(head_scale=1.3, origin_mm=[2.0, 4.0, 260.0])
HEIGHT = 1650.0
OBSERVED = dict(top_y=8.0, chin_y=418.0, mm_per_pixel=0.5, side=dict(mm_per_pixel=1.0),
                raw_mm=dict(chin_z=60.0, face_width=100.0, jaw_width=100.0, chin_width=76.0,
                            skull_width=140.0, skull_depth=140.0),
                features_px={}, excluded=(), targets={})


def shell(shift=0.0):
    """Closed four-ring shell; shift translates every ring in X only."""
    vertices = [(shift + dx, y, z) for z, half, front, side, back in LEVELS
                for dx, y in ((0.0, front), (half, side), (0.0, back), (-half, side))]
    faces = []
    for i in range(len(LEVELS) - 1):
        a, b = 4 * i, 4 * i + 4
        for k in range(4):
            k2 = (k + 1) % 4
            faces.extend(((a + k, a + k2, b + k2), (a + k, b + k2, b + k)))
    top = 4 * (len(LEVELS) - 1)
    # Outward winding matching the side quads: bottom -Z, top +Z.
    faces.extend(((0, 2, 1), (0, 3, 2), (top, top + 1, top + 2), (top, top + 2, top + 3)))
    return np.array(vertices, float), np.array(faces)


def placed(points):
    return (points - JOINT["origin_mm"]) * JOINT["head_scale"] + [0.0, 0.0, HEIGHT]


def compare_rows(points, faces, extra=None, **changes):
    observed = {**OBSERVED, "raw_mm": dict(OBSERVED["raw_mm"]), **changes}
    parts = [dict(name="Skin", v=placed(points), f=faces)]
    if extra: parts.append(dict(name="Fringe", v=placed(extra[0]), f=extra[1]))
    report = dict(body=dict(height_mm=HEIGHT), joint=dict(JOINT))
    with tempfile.TemporaryDirectory() as folder:
        rows = compare(observed, measure(points, faces), parts, report, Path(folder))
    return {row["metric"]: row for row in rows}


class GaugeAndProjection(unittest.TestCase):
    def test_clipped_gauge_and_full_projection(self):
        points, faces = shell()
        blank = measure(points, faces)
        self.assertEqual(blank, dict(crown_z=260.0, chin_z=60.0, face_width=100.0, jaw_width=100.0,
                                     chin_width=76.0, skull_width=142.8125, skull_depth=140.0, neck_width=92.0))
        z = 0.4 * blank["chin_z"] + 0.6 * 132.0
        full = projected_span(points, faces, z)
        self.assertEqual((z, full), (103.2, 120.0))
        for height, limit, bounds in ((z, -30.0, (-50.0, 50.0)), (68.0, -42.0, (-38.0, 38.0))):
            cut = _section(points, faces, height, limit)
            self.assertEqual((cut[:, 0].min(), cut[:, 0].max()), bounds)
        self.assertAlmostEqual(blank["jaw_width"], full * 5.0 / 6.0)
        self.assertAlmostEqual(blank["chin_width"], projected_span(points, faces, 68.0) * 19.0 / 30.0)
        self.assertEqual(blank["skull_width"], projected_span(points, faces, 205.0))


class Eccentric(unittest.TestCase):
    def test_shift_moves_center_only(self):
        points, faces = shell()
        moved, _ = shell(9.0)
        self.assertEqual(measure(points, faces), measure(moved, faces))
        for key in ("face_width", "jaw_width", "chin_width", "skull_width", "neck_width"):
            (l0, r0), (l1, r1) = segments(points, faces)[key], segments(moved, faces)[key]
            self.assertAlmostEqual((l1[0] + r1[0] - l0[0] - r0[0]) / 2.0, 9.0)
        for z in (103.2, 132.0, 205.0):
            self.assertEqual(projected_span(points, faces, z), projected_span(moved, faces, z))
        rows = compare_rows(points, faces)
        self.assertEqual(rows, compare_rows(moved, faces))
        self.assertEqual(rows["jaw_width"]["model_px"], 240.0)


class AssemblyOcclusion(unittest.TestCase):
    def test_fringe_changes_envelope(self):
        points, faces = shell()
        # Opaque fringe in front (y=-100 < skin front y=-80) covering x=-80..-30.
        fringe = np.array([[-80.0, -100.0, 90.0], [-30.0, -100.0, 90.0],
                           [-30.0, -100.0, 110.0], [-80.0, -100.0, 110.0]])
        edges = np.array([[0, 1, 2], [0, 2, 3]])
        plain, occluded = compare_rows(points, faces), compare_rows(points, faces, (fringe, edges))
        self.assertEqual((plain["jaw_width"]["model_px"], occluded["jaw_width"]["model_px"]),
                         (240.0, 280.0))
        envelope = projected_span(np.vstack((points, fringe)),
                                  np.vstack((faces, edges + len(points))), 98.2)
        self.assertEqual(envelope, 140.0)
        self.assertEqual(occluded["jaw_width"]["model_px"], envelope / 0.5)
        chin = occluded["chin_width"]
        self.assertEqual((chin["status"], chin["reason"], chin["silhouette_span_px"], chin["model_px"],
                          occluded["jaw_width"]["independent_acceptance"]),
                         ("missing", "neck_boundary_unconfirmed", 240.0, None, False))


class FirstHitOutline(unittest.TestCase):
    def test_center_width_and_occlusion_differ(self):
        rows = (10, 20, 30)
        ref = np.full((40, 300, 4), 255, np.uint8)
        curve = dict(id="jaw", kind="silhouette", objects=["Skin"], max_px=4, samples=[[row, 50, 250] for row in rows])
        def run(bands):
            ids = np.full((40, 300), -1, int)
            for low, high, owner in bands:
                ids[np.ix_(rows, np.arange(low, high + 1))] = owner
            return ids, outline_measure(curve, ref, dict(ids=ids, rgb=ref[:, :, :3]), ["Skin", "Hair"])
        cases = ((((60, 260, 0),), ([10.0, 10.0], 0.0, 10.0, False)),
                 (((40, 260, 0),), ([-10.0, 10.0], 20.0, 20.0, False)))
        for bands, expected in cases:
            with self.subTest(bands=bands):
                _, item = run(bands)
                self.assertEqual((item["rows"][0]["error_px"], item["mean_span_error_px"],
                                  item["score_px"], item["passed"]), expected)
        # Envelope 50..250; foreground Hair hides Skin on 50..89, visible 90..250.
        ids, item = run(((50, 89, 1), (90, 250, 0)))
        row, span = item["rows"][0], np.flatnonzero(ids[rows[0]] >= 0)
        self.assertEqual((int(span[0]), int(span[-1]), row["model"], row["error_px"],
                          item["mean_span_error_px"], item["score_px"], item["passed"]),
                         (50, 250, [90.0, 250.0], [40.0, 0.0], -40.0, 40.0, False))
        self.assertEqual((int(span[-1]) - int(span[0]), row["model"][1] - row["model"][0]), (200, 160))
        _, item = run(((50, 250, 1),))
        self.assertEqual((item["missing"], item["valid"], item["score_px"], item["passed"]),
                         ({"model": 3}, 0, None, False))


class ScaleRegistration(unittest.TestCase):
    def test_image_row_and_scale_select_mesh_station(self):
        points, faces = shell()
        rows = compare_rows(points, faces)
        self.assertEqual(measure(points, faces)["jaw_width"], OBSERVED["raw_mm"]["jaw_width"])
        self.assertEqual((rows["jaw_width"]["section_z_mm"], rows["jaw_width"]["row_y_px"],
                          rows["jaw_width"]["image_px"], rows["jaw_width"]["model_px"],
                          rows["jaw_width"]["error_px"]), (98.2, 331.6, 200.0, 240.0, 40.0))
        depth = rows["skull_depth"]
        self.assertEqual((depth["scope"], depth["section_z_mm"], depth["image_px"], depth["model_px"]),
                         ("side_projection", 170.0, 140.0, 140.0))
        self.assertEqual((rows["chin_z"]["reason"], rows["chin_width"]["reason"],
                          rows["chin_width"]["model_px"]),
                         ("internal_gauge_only", "neck_boundary_unconfirmed", None))
        moved = compare_rows(points, faces, chin_y=408.0)
        for key in ("face_width", "jaw_width", "skull_width"):
            self.assertAlmostEqual(moved[key]["section_z_mm"], rows[key]["section_z_mm"] + 5.0)
            self.assertAlmostEqual(moved[key]["row_y_px"], rows[key]["row_y_px"] - 10.0)
        self.assertEqual(moved["skull_width"]["model_px"], 285.625)
        scaled = compare_rows(points, faces, chin_y=828.0, mm_per_pixel=0.25)
        self.assertEqual((scaled["jaw_width"]["section_z_mm"], scaled["jaw_width"]["row_y_px"],
                          scaled["jaw_width"]["image_px"], scaled["jaw_width"]["model_px"],
                          scaled["jaw_width"]["error_px"]), (98.2, 655.2, 400.0, 480.0, 80.0))
        native, _, _ = _assembled([dict(name="Skin", v=placed(points), f=faces)],
                                  dict(body=dict(height_mm=HEIGHT), joint=dict(JOINT)))
        np.testing.assert_allclose(native, points, atol=1e-9, rtol=0)
        world_z = (98.2 - JOINT["origin_mm"][2]) * JOINT["head_scale"] + HEIGHT
        self.assertEqual((projected_span(placed(points), faces, world_z),
                          projected_span(points, faces, 98.2),
                          rows["jaw_width"]["model_px"]), (156.0, 120.0, 240.0))


if __name__ == "__main__":
    unittest.main()
