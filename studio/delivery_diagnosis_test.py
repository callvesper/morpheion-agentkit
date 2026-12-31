"""Exercise both the native cold-open reply and saved, incomplete delivery reports."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from delivery_check import example
from delivery_check_test import FIXTURE
from diagnosis import diagnose
from morpheion_core import json_io
from runtime_paths import command, resolve


def report():
    return dict(
        cold_open=True, issues=[], passed=True, unit_system="METRIC", mm_per_blender_unit=1,
        require_standalone=True, external_paths=0, linked_libraries=0,
        geometry=dict(loose_vertices=0, boundary_edges=0),
        geometry_maxima=dict(boundary_edges=0),
        dimensions={
            "height": dict(target_mm=36, tolerance_mm=.5, actual_mm=36.5, passed=True, max_error_mm=0),
            "base_diameter": dict(target_mm=20, tolerance_mm=.5, actual_mm=20, passed=True,
                                  span_x_mm=20, span_y_mm=20, radial_diameter_mm=20,
                                  max_error_mm=0, z_mm=[8, 20]),
        },
    )


def steps(data):
    return diagnose([json_io.loads(json.dumps(data))])["步骤"]


class DeliveryReadings(unittest.TestCase):
    def test_direct_and_decoded(self):
        d = report()
        self.assertEqual(diagnose([d])["步骤"], steps(d))
        self.assertEqual(steps(d)[0]["规则"], "delivery_review")
        d["dimensions"]["height"]["actual_mm"] = 35
        for field in ("span_x_mm", "span_y_mm", "radial_diameter_mm"):
            with self.subTest(reading=field):
                row = d["dimensions"]["base_diameter"]
                row[field] = 22
                step = steps(d)[0]
                self.assertEqual(step["规则"], "delivery_dimension")
                diameter, height = step["依据"]
                self.assertEqual(diameter["reading"], field)
                self.assertEqual(diameter["max_error_mm"], 2)
                self.assertEqual(height["delta_mm"], -1)
                row[field] = 20

    def test_missing_before_correction(self):
        for key in ("target_mm", "tolerance_mm", "z_mm", "span_x_mm", "span_y_mm", "radial_diameter_mm"):
            with self.subTest(key=key):
                d = report()
                del d["dimensions"]["base_diameter"][key]
                d["dimensions"]["height"]["actual_mm"] = 0
                missing, fix = steps(d)
                self.assertEqual(missing["规则"], "delivery_missing")
                self.assertEqual(missing["依据"][0]["missing_fields"], [key])
                self.assertEqual(fix["规则"], "delivery_dimension")
                self.assertTrue(fix["待前项解决"])
        d = report()
        d["dimensions"]["height"]["actual_mm"] = None
        self.assertEqual(steps(d)[0]["规则"], "delivery_missing")
        for key in ("dimensions", "mm_per_blender_unit", "geometry_maxima", "geometry", "linked_libraries"):
            d = report()
            del d[key]
            self.assertEqual(steps(d)[0]["规则"], "delivery_missing")
        d = report()
        d["geometry"]["loose_vertices"] = 1
        d["dimensions"]["height"]["actual_mm"] = 0
        self.assertEqual([r["规则"] for r in steps(d)], ["delivery_missing"])

    def test_protection_and_legacy_scope(self):
        d = report()
        d["external_paths"] = 1
        d["geometry"]["boundary_edges"] = 2
        d["dimensions"]["height"]["actual_mm"] = 0
        self.assertEqual([r["规则"] for r in steps(d)],
                         ["delivery_dependency", "delivery_topology", "delivery_dimension"])
        del d["require_standalone"]
        self.assertEqual(steps(d)[0]["规则"], "delivery_topology")
        d["issues"] = ["EXTERNAL_DEPENDENCY"]
        self.assertEqual(steps(d)[0]["规则"], "delivery_dependency")
        d["issues"] = ["AUTOEXEC_BLOCKED"]
        self.assertEqual(steps(d)[0]["规则"], "delivery_execution")
        d = report()
        d["geometry"]["boundary_edges"] = d["geometry_maxima"]["boundary_edges"] = 1
        d["dimensions"] = {}
        d["unit_system"] = "NONE"
        self.assertEqual(steps(d)[0]["规则"], "delivery_review")

    def test_malformed(self):
        for field, bad in (("actual_mm", True), ("target_mm", 0), ("tolerance_mm", -1),
                           ("actual_mm", float("nan")), ("tolerance_mm", 36)):
            d = report()
            d["dimensions"]["height"][field] = bad
            with self.subTest(field=field, value=bad), self.assertRaises(ValueError):
                steps(d)
        for key, bad in (("external_paths", -1), ("require_standalone", 1),
                         ("geometry_maxima", {"unknown": 0}), ("geometry", {"boundary_edges": False})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                steps({**report(), key: bad})


class NativeDeliveryDiagnosis(unittest.TestCase):
    def test_next_and_replay(self):
        temp = tempfile.TemporaryDirectory(prefix="delivery diagnosis ")
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        blender = resolve()[0]
        env = dict(os.environ, BLENDER=blender, MORPHEION_AGENTKIT_LOG="0",
                   BLENDER_USER_CONFIG=temp.name, BLENDER_USER_SCRIPTS=temp.name)
        script = folder / "fixtures.py"
        script.write_text(FIXTURE, encoding="utf-8")
        subprocess.run([blender, "--factory-startup", "-b", "-Y", "-t", "4", "--python-exit-code", "1",
                        "-P", str(script), "--", temp.name], check=True, env=env, cwd=temp.name,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        cli = command(Path(__file__).resolve().parent)
        spec = example()
        spec["dimensions"]["height"]["target"] = 36
        spec["dimensions"]["base_diameter"]["z_mm"] = [8, 20]
        for name, rule, changes in [
            ("round", "delivery_review", {}),
            ("unitless", "delivery_missing", {}),
            ("multi", "delivery_missing", {}),
            ("too_small", "delivery_missing", {}),
            ("array", "delivery_dimension", {}),
            ("multi", "delivery_topology", dict(object="sheet", dimensions={}, geometry={"boundary_edges": 0})),
            ("external", "delivery_dependency", dict(object="测试件")),
        ]:
            with self.subTest(name=name, rule=rule):
                (folder / "spec.json").write_text(json.dumps({**spec, **changes}), encoding="utf-8")
                run = subprocess.run([*cli, "inspect", "--delivery", name + ".blend", "--spec", "spec.json", "--next"],
                                     cwd=folder, env=env, capture_output=True, timeout=60)
                self.assertEqual(run.returncode, 0 if rule == "delivery_review" else 2, run.stdout[-500:])
                self.assertNotIn(b"__utf8_", run.stdout)
                result = json.loads(run.stdout)["measurement_diagnosis"]
                self.assertEqual(result["model_steps"][0]["model_rule"], rule)
                self.assertEqual(result["acceptance"], 0)
                self.assertIs(result["diagnosis_only"], True)
                replay = subprocess.run([*cli, "plan", "--report", "-"], input=run.stdout,
                                        cwd=folder, env=env, check=True, capture_output=True, timeout=60)
                self.assertEqual(result, json.loads(replay.stdout))


if __name__ == "__main__":
    unittest.main()
