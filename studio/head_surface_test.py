"""Measure both head bases. Run directly for JSON lines at --density 1 or 2."""
import argparse
import json
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from head_surface import chin_silhouette, inspect_blank, vault_outline
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.loft import build

SAMPLES = Path(__file__).resolve().parent / "samples"


def readings(density, names=()):
    presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())
    presets.update(cranial=dict(head_basis=1), cranial_wide=dict(head_basis=1, 颅弧=.8, 面宽支撑=3))
    code = load_source(SAMPLES / "head.cpp")
    for name in names or presets:
        raw, info, _ = generate(code, presets[name], density)
        mesh = build(component(raw)["形体"])[0]
        yield name, inspect_blank(mesh["v"], mesh["f"], info["参数"])


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class HeadSurface(unittest.TestCase):
    def test_local_damage_and_missing_surface(self):
        params = json_io.loads((SAMPLES / "head-presets.json").read_bytes())["oval"]
        raw = generate(load_source(SAMPLES / "head.cpp"), params, 1)[0]
        mesh = build(component(raw)["形体"])[0]
        p, tri = mesh["v"], mesh["f"]
        x, y, z = p.T
        weight = np.exp(-((x - 30)/4)**2 - ((z - 92)/4)**2) * (y < -45)
        for change, metric, limit in ((2, "sag_mm", "sag_limit_mm"), (-3, "bulge_ratio", "bulge_ratio_limit")):
            damaged = p.copy()
            damaged[:, 1] += change * weight
            result = inspect_blank(damaged, tri, params)
            self.assertIn("front_X", result["failed"])
            self.assertNotIn("front_-X", result["failed"])
            self.assertGreater(result["lines"]["front_X"][metric], result[limit])
        lost = inspect_blank(p + [0, 0, 300], tri, params)
        self.assertIn("vault_outline", lost["failed"])
        self.assertEqual(lost["vault_outline"]["missing_views_deg"], [0, 45, -45])
        self.assertEqual(lost["missing_lines"], lost["line_count"])
        self.assertEqual(lost["unmeasured_jaw_samples"], lost["jaw_samples"])
        self.assertGreater(lost["missing_chin_columns"], 0)
        self.assertEqual(lost["missing_chin_widths_mm"], [70, 80, 90])
        self.assertIsNone(lost["chin_turn_deg"])
        self.assertIn("chin", lost["failed"])
        json.dumps(lost, allow_nan=False)

    def test_shortened_face_clipped_widths_and_free_contour(self):
        from head_sections import _section
        from morpheion_core.head_profile import blank_lift

        presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())
        code = load_source(SAMPLES / "head.cpp")
        # Each scale is above the compact threshold. The third mesh still
        # reaches both clipping planes but loses part of its free outline.
        for name, scale, follow, stations in (
            ("oval", .94307, 0, (90,)),
            ("round", .93389, 1, (90,)),
            ("chibi", .91545, 0, (80, 90)),
        ):
            with self.subTest(preset=name):
                params = dict(presets[name], face_height_scale=scale, jaw_follow=follow)
                raw = generate(code, params)[0]
                mesh = build(component(raw)["形体"])[0]
                p, tri = mesh["v"], mesh["f"]
                report = inspect_blank(p, tri, params)
                self.assertEqual(report["missing_chin_widths_mm"], [])
                # Independently clip triangle sections instead of using
                # projected contour edges or the inspector's axial rays.
                z = p[:, 2][tri]
                for level in stations:
                    h = level + blank_lift(level, params)
                    crossed = tri[(z.min(1) < h) & (z.max(1) >= h)]
                    points = _section(p, crossed, h, -24)
                    width = np.ptp(points[:, 0])
                    self.assertAlmostEqual(report["clipped_widths_mm"][str(level)], width, delta=.00051)
                if name == "chibi":
                    self.assertGreater(report["missing_chin_columns"], 0)
                    self.assertIsNone(report["chin_turn_deg"])
                    self.assertIn("chin", report["failed"])
                else:
                    self.assertEqual(report["missing_chin_columns"], 0)
                    self.assertIsNotNone(report["chin_turn_deg"])
                    self.assertNotIn("chin", report["failed"])

    def test_oblique_chin_is_independent_of_axis_gauges(self):
        params = json_io.loads((SAMPLES / "head-presets.json").read_bytes())["heart"]
        params["contour_blend"] = 0
        raw = generate(load_source(SAMPLES / "head.cpp"), params)[0]
        mesh = build(component(raw)["形体"])[0]
        report = inspect_blank(mesh["v"], mesh["f"], params)
        self.assertEqual(report["missing_lines"], 0)
        self.assertEqual(set(report["failed"]), {"oblique_X", "oblique_-X", "silhouette_X", "silhouette_-X"})

    def test_compact_presets_and_landmark_coverage(self):
        code = load_source(SAMPLES / "head.cpp")
        presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())
        for name, default in presets.items():
            with self.subTest(preset=name):
                recipe, info, _ = generate(code, dict(default, face_height_scale=.72))
                mesh = build(component(recipe)["形体"])[0]
                report = inspect_blank(mesh["v"], mesh["f"], info["参数"])
                self.assertEqual(report["failed"], [], report)
                self.assertEqual(report["unmeasured_jaw_samples"], 0)
                self.assertGreater(report["jaw_shift_mm"], 0)
                self.assertEqual(report["missing_lines"], 0)
                for side in report["chin_silhouette"].values():
                    for cut in side:
                        self.assertGreater(cut["samples"], 0)
                        self.assertEqual(cut["missing"], 0)
                        self.assertFalse(cut["exceeded"])

    def test_scaled_portrait_shared_coordinates(self):
        from head_controls import common_grid

        params = json_io.loads((SAMPLES / "head-presets.json").read_bytes())["chibi"]
        params["face_height_scale"] = .72
        code = load_source(SAMPLES / "head.cpp")
        meshes = [build(component(generate(code, params, d)[0])["形体"])[0] for d in (1, 2)]
        a, b = common_grid(*meshes)
        np.testing.assert_allclose(a["v"], b["v"], atol=1e-7, rtol=0)
        report = inspect_blank(meshes[1]["v"], meshes[1]["f"], meshes[1]["head_parameters"])
        self.assertFalse(report["failed"])
        for row in report["oblique_chin"].values():
            self.assertLess(row["sag_mm"], .2)

    def test_compact_chin_in_three_dimensions(self):
        from head_controls import place_head
        from morpheion_core.atelier import change
        from morpheion_core.inspect_surface import scan
        from morpheion_core.jaw_check import inspect

        params = dict(head_basis=1, 颅弧=.8, 面宽支撑=4.5, 颏宽=.6, 颈宽=-1,
                      face_height_scale=.72, face_width_scale=1.08, midface_height=-3)
        raw = generate(load_source(SAMPLES / "head.cpp"), params, 2)[0]
        pen = json_io.loads((SAMPLES / "head-detail.json").read_bytes())
        place_head(component(raw)["形体"], pen)
        for recipe, top in ((raw, 116), (change(raw, None, [("加笔", pen)]), 94)):
            mesh = build(component(recipe)["形体"])[0]
            report = scan(mesh["v"], mesh["f"], roi_box=[-40, -108, 72, 40, -45, top])
            self.assertFalse(report["候选"])
            self.assertEqual(report["覆盖"]["采样不足"], 0)
            self.assertGreater(report["覆盖"]["已测无超限"], 2000)
        # In the absence of explicit parameters the Blender add-on and the
        # station hash the same fixed-window report.
        self.assertNotIn("jaw_shift_mm", inspect(mesh["v"], mesh["f"])["下颊跳变"])

    def test_preset_blanks(self):
        results = dict(readings(1))
        for name, row in results.items():
            with self.subTest(preset=name):
                vault = row["vault_outline"]
                self.assertFalse(vault["missing_views_deg"])
                self.assertFalse(vault["review_views_deg"])
                out = json_io.public_dumps(dict(vault_outline=vault), separators=(",", ":"))
                self.assertLess(len(out.encode()), 750)
                self.assertEqual(row["line_count"], 48)
                self.assertEqual(row["missing_lines"], 0)
                for region in row["oblique_chin"].values():
                    self.assertGreater(region["samples"], 0)
                    self.assertLess(region["sag_mm"], row["oblique_limit_mm"])
                self.assertEqual(row["unmeasured_jaw_samples"], 0)
                self.assertFalse(row["failed"], row)
        self.assertGreater(results["round"]["jaw_width_mm"], results["long"]["jaw_width_mm"])
        self.assertGreater(results["square"]["chin_width_mm"], results["heart"]["chin_width_mm"])
        self.assertGreater(results["cranial_wide"]["jaw_width_mm"], results["cranial"]["jaw_width_mm"])


def strip(scale=1., slope=.002, occluded=False):
    """Right-hand silhouette u(z)=63+slope*(z-90)^2, left-hand silhouette flat."""
    angle = np.deg2rad(40)
    def height(v):
        return 164 + (v-164)*scale

    z = np.arange(height(60), height(109)+13, .25)
    u = 63 + slope*(z-height(90))**2
    x = (u-66*np.sin(angle))/np.cos(angle)
    x0 = (63-66*np.sin(angle))/np.cos(angle)
    rings = np.zeros((len(z), 6, 3))
    rings[:, :, :2] = [[-x0,-66], [0,-80], [x0,-66], [40,-35], [0,20], [-40,-35]]
    rings[:, 2, 0] = x
    rings[:, :, 2] = z[:,None]
    if occluded:
        rings[np.abs(z-height(90)) < 1, 3, 0] = 72  # neck crosses outer jaw
    i = np.arange((len(z)-1)*6)
    j = i + np.where(i%6 == 5, -5, 1)
    faces = np.vstack((np.column_stack([i,j,j+6]), np.column_stack([i,j+6,i+6])))
    return rings.reshape(-1,3), faces, height


class JawProfile(unittest.TestCase):
    def test_physical_spans_independent_of_length_and_winding(self):
        for scale in (.70, 1., 1.1):
            points, faces, height = strip(scale)
            for tri in (faces, faces[:, ::-1]):
                result = chin_silhouette(points, tri, height)
                self.assertEqual(set(result), {"X", "-X"})
                for sign, side in ((1,"X"), (0,"-X")):
                    self.assertEqual([r["span_mm"] for r in result[side]], [12,20])
                    for r in result[side]:
                        self.assertGreater(r["samples"], 0)
                        self.assertEqual(r["missing"], 0)
                        # f(z-h)/2 + f(z+h)/2 - f(z) = slope*h^2 exactly.
                        self.assertAlmostEqual(r["signed_sag_mm"], sign*.002*(r["span_mm"]/2)**2)

    def test_outward_curvature_is_not_a_dent(self):
        result = chin_silhouette(*strip(slope=-.002))
        for r in result["X"]:
            self.assertEqual(r["sag_mm"], 0.)
            self.assertLess(r["signed_sag_mm"], 0.)

    def test_neck_interrupts_every_chord_crossing_it(self):
        result = chin_silhouette(*strip(occluded=True))
        for r in result["X"]:
            self.assertGreaterEqual(r["missing"], 4*r["span_mm"])
            self.assertAlmostEqual(r["signed_sag_mm"], .002*(r["span_mm"]/2)**2)
        self.assertFalse(any(r["missing"] for r in result["-X"]))

    def test_absent_jaw_never_reports_success(self):
        p,f,h = strip()
        p[:,1] += 80
        self.assertEqual(chin_silhouette(p, f, h), {})


def sphere(radius=90., n=160):
    u = np.arange(n)*2*np.pi/n
    v = np.linspace(-np.pi/2, np.pi/2, n+1)[1:-1, None]
    p = np.stack([np.cos(v)*np.sin(u), np.cos(v)*np.cos(u),
                  np.broadcast_to(np.sin(v), (n-1, n))], axis=-1).reshape(-1, 3)
    # Close each end with one shared pole.
    size = len(p)
    p = np.vstack([p, [0, 0, -1], [0, 0, 1]])*radius+[0, 8, 170]
    i = np.arange(size-n)
    j = i + np.where(i%n == n-1, 1-n, 1)
    a = np.arange(n)
    b = (a+1)%n
    tri = np.vstack((np.column_stack((i, i+n, j+n)), np.column_stack((i, j+n, j)),
                     np.column_stack((b, a, a*0+size)),
                     np.column_stack((a+size-n, b+size-n, a*0+size+1))))
    return p, tri


class VaultProfile(unittest.TestCase):
    def test_circle_angle_is_half_span_over_radius(self):
        p, tri = sphere()
        for faces in (tri, tri[:, ::-1]):
            result = vault_outline(p, faces)
            self.assertEqual(result["half_span_mm"], [5, 10])
            self.assertEqual([v["azimuth_deg"] for v in result["views"]], [0, 45, -45])
            self.assertFalse(result["review_views_deg"])
            self.assertFalse(result["missing_views_deg"])
            for view in result["views"]:
                self.assertGreater(view["samples"], 0)
                for key in ("peak_deg", "median_deg"):
                    np.testing.assert_allclose(view[key], np.degrees(np.array([5., 10.])/90), atol=.15)

    def test_one_missing_arc_keeps_the_other_views(self):
        p, tri = sphere()
        depth = (p[:, 0] + p[:, 1] - 8) / np.sqrt(2)
        result = vault_outline(p, tri[(depth[tri] < 80).all(axis=1)])
        self.assertEqual(result["missing_views_deg"], [45])
        self.assertEqual([v["azimuth_deg"] for v in result["views"]], [0, -45])
        self.assertFalse(result["review_views_deg"])

    def test_local_flattening_concentrates_turn_on_near_vertical_arc(self):
        from morpheion_core.core import smootherstep

        p, tri = sphere()
        for drop, expected in ((16, []), (20, [0, 45, -45])):
            q = p.copy()
            q[:, 2] -= drop*smootherstep((p[:, 2]-164)/82)
            result = vault_outline(q, tri)
            self.assertFalse(result["missing_views_deg"])
            # Both profiles turn sharply. Only the deeper drop concentrates
            # both peaks relative to the median of the same outline.
            self.assertEqual(result["review_views_deg"], expected)
            for view in result["views"]:
                self.assertTrue(np.all(np.array(view["peak_deg"]) > result["review_deg"]))
            for _, y, z in result["views"][0]["at_mm"]:
                self.assertGreater(y, 90)
                self.assertTrue(180 < z < 200)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--density", type=int, choices=[1, 2], default=1)
    parser.add_argument("presets", nargs="*")
    args = parser.parse_args()
    failed = False
    for name, row in readings(args.density, args.presets):
        print(json.dumps(dict(preset=name, density=args.density, **row), allow_nan=False), flush=True)
        failed |= bool(row["failed"])
    sys.exit(2 if failed else 0)
