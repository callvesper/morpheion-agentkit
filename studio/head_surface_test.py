"""Measure both head bases. Run directly for JSON lines at --density 1 or 2."""
import argparse
import json
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from head_surface import inspect_blank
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
        self.assertTrue(lost["failed"])
        self.assertEqual(lost["missing_lines"], lost["line_count"])
        self.assertEqual(lost["unmeasured_jaw_samples"], lost["jaw_samples"])
        self.assertGreater(lost["missing_chin_columns"], 0)
        json.dumps(lost, allow_nan=False)

    def test_oblique_chin_is_independent_of_axis_gauges(self):
        params = json_io.loads((SAMPLES / "head-presets.json").read_bytes())["heart"]
        params["contour_blend"] = 0
        raw = generate(load_source(SAMPLES / "head.cpp"), params)[0]
        mesh = build(component(raw)["形体"])[0]
        report = inspect_blank(mesh["v"], mesh["f"], params)
        self.assertEqual(report["missing_lines"], 0)
        self.assertEqual(set(report["failed"]), {"oblique_X", "oblique_-X"})

    def test_preset_blanks(self):
        results = dict(readings(1))
        for name, row in results.items():
            with self.subTest(preset=name):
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
