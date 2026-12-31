"""Target scopes, bounds and cold-reader provenance. No Blender or third-party modules."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from morpheion_core import json_io
from task_evidence import assess, target_gaps, validate_target


DIMENSION = "dimensional_accuracy"
PAIR = "assembly_relation"
GAP = dict(a="Shell", b="Insert", min_gap_mm=1, max_gap_mm=1.6, max_intersections=0)
SIZE = dict(object="Shell", dimensions=dict(width=dict(target=10, tolerance=.5)))
MESH = dict(object="Shell", geometry=dict(boundary_edges=0))


class Targets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.spec_path = Path(tmp.name) / "measurement.json"
        self.spec = dict(unit="mm", require_standalone=True, objects=[
            {**SIZE, **MESH}, dict(object="Insert", geometry=dict(loose_vertices=0)),
        ], relations=[GAP.copy()])
        self.report = dict(cold_open=True, model_sha256="a"*64, passed=True, issues=[],
                           require_standalone=True, external_paths=0, linked_libraries=0, objects=[
            dict(object="Shell", passed=True, issues=[], mm_per_blender_unit=1000,
                 dimensions=dict(width=dict(actual_mm=10, target_mm=10, tolerance_mm=.5, max_error_mm=0, passed=True)),
                 geometry=dict(boundary_edges=0), geometry_maxima=dict(boundary_edges=0)),
            dict(object="Insert", passed=True, issues=[], geometry=dict(loose_vertices=0),
                 geometry_maxima=dict(loose_vertices=0)),
        ], relations=[dict(spec=GAP.copy(), passed=True, issues=[], gap_mm=1.3, intersections=0)])

    def capture(self):
        raw = json.dumps(self.spec).encode()
        self.spec_path.write_bytes(raw)
        self.report["spec_sha256"] = sha256(raw).hexdigest()
        self.data = json_io.loads(json.dumps(self.report))
        self.refs = [{"sha256": self.report["model_sha256"]},
                     {"文件": str(self.spec_path), "sha256": self.report["spec_sha256"]}]
        self.coverage = assess(["inspect", "--delivery"], self.data, self.refs)

    def gaps(self, category, target):
        return target_gaps(category, target, self.data, self.refs, coverage=self.coverage)

    def test_bad_targets(self):
        invalid = [
            (DIMENSION, {}), (DIMENSION, MESH), (DIMENSION, dict(object="A", dimensions={})),
            (DIMENSION, dict(SIZE, dimensions={"xx": {}})),
            (DIMENSION, dict(SIZE, dimensions=dict(width=dict(target=True, tolerance=.1)))),
            (PAIR, SIZE), (PAIR, dict(GAP, a="Insert")), (PAIR, dict(a="A", b="B")),
            (PAIR, dict(GAP, max_intersections=False)), (PAIR, dict(GAP, extra=1)),
            (PAIR, dict(GAP, min_gap_mm=2)), (PAIR, dict(GAP, max_gap_mm=float("nan"))),
            ("delivery", dict(object=" ")), ("delivery", GAP),
            ("topology", dict(object="A", geometry=dict(loose_vertices=-1))),
            ("surface_quality", SIZE),
        ]
        for category, target in invalid:
            with self.subTest(target=target), self.assertRaises(ValueError):
                validate_target(category, target)
        self.assertEqual(validate_target(PAIR, GAP), validate_target(PAIR, dict(GAP, a="Insert", b="Shell")))

    def test_distinct_targets_share_one_read(self):
        self.capture()
        self.assertTrue(all(not gaps for gaps in self.coverage.values()))
        with patch.object(Path, "read_bytes", side_effect=AssertionError("unexpected second read")):
            for cat, target in [(DIMENSION, SIZE), ("topology", MESH), ("delivery", dict(object="Insert")),
                                (DIMENSION, GAP), (PAIR, dict(GAP, a="Insert", b="Shell"))]:
                self.assertEqual(self.gaps(cat, target), [])
            self.assertTrue(self.gaps(DIMENSION, dict(SIZE, object="Insert")))
            self.assertTrue(self.gaps("topology", dict(MESH, object="Insert")))
            self.assertTrue(self.gaps("delivery", dict(object="Absent")))
            self.assertTrue(self.gaps(PAIR, dict(GAP, b="Other")))

    def test_no_relation_does_not_satisfy_pair(self):
        del self.spec["relations"], self.report["relations"]
        self.capture()
        self.assertFalse(self.coverage[DIMENSION])
        self.assertFalse(self.coverage["delivery"])
        self.assertTrue(self.coverage[PAIR])
        self.assertTrue(self.gaps(DIMENSION, GAP))
        self.assertTrue(self.gaps(PAIR, GAP))

    def test_pair_only_is_sufficient(self):
        self.spec["objects"] = [{"object": v} for v in ("Shell", "Insert")]
        self.spec.pop("require_standalone")
        self.report["require_standalone"] = False
        self.report["objects"] = [dict(r, passed=True, issues=[]) for r in self.spec["objects"]]
        self.capture()
        self.assertTrue(self.coverage[DIMENSION])
        self.assertTrue(self.coverage["delivery"])
        self.assertFalse(self.coverage[PAIR])
        self.assertEqual(self.gaps(PAIR, GAP), [])
        self.assertEqual(self.gaps(DIMENSION, GAP), [])
        self.assertTrue(self.gaps(DIMENSION, SIZE))
        self.assertTrue(self.gaps("delivery", {"object": "Shell"}))

    def test_missing_or_looser_relation_limits(self):
        for key, value in [("min_gap_mm", .9), ("max_gap_mm", 2), ("max_intersections", 1)]:
            for rule in [dict(GAP, **{key:value}), {k:v for k, v in GAP.items() if k != key}]:
                self.spec["relations"] = [rule]
                self.report["relations"][0]["spec"] = rule
                self.capture()
                self.assertFalse(self.coverage[PAIR])
                self.assertEqual(self.gaps(PAIR, GAP), ["target.relation." + key])

    def test_stricter_limits_cover_requested_scope(self):
        self.capture()
        self.assertFalse(self.gaps(PAIR, dict(GAP, min_gap_mm=.9, max_gap_mm=2, max_intersections=3)))
        self.assertFalse(self.gaps("topology", dict(MESH, geometry=dict(boundary_edges=1))))
        self.assertFalse(self.gaps(DIMENSION, dict(SIZE, dimensions=dict(width=dict(target=10.1, tolerance=.6)))))
        self.assertTrue(self.gaps(DIMENSION, dict(SIZE, dimensions=dict(width=dict(target=10.1, tolerance=.5)))))
        self.assertTrue(self.gaps(DIMENSION, dict(SIZE, dimensions=dict(width=dict(target=10, tolerance=.1)))))
        self.assertTrue(self.gaps(DIMENSION, dict(SIZE, dimensions=dict(height=dict(target=10, tolerance=.5)))))
        self.assertTrue(self.gaps("topology", dict(MESH, geometry=dict(boundary_edges=0, loose_vertices=0))))
        self.spec["objects"][0]["geometry"] = {"boundary_edges": 1}
        self.report["objects"][0]["geometry_maxima"] = {"boundary_edges": 1}
        self.capture()
        self.assertTrue(self.gaps("topology", MESH))

    def test_independent_criteria_with_a_failed_sibling(self):
        self.report["objects"][1]["geometry"]["loose_vertices"] = 2
        self.report["objects"][1].update(passed=False, issues=["GEOMETRY_LIMIT:loose_vertices"])
        self.report.update(passed=False, issues=["OBJECT_FAILED:1"])
        self.capture()
        self.assertTrue(self.coverage["topology"])
        self.assertEqual(self.gaps("topology", MESH), [])
        self.assertTrue(self.gaps("topology", dict(object="Insert", geometry=dict(loose_vertices=0))))
        self.assertEqual(self.gaps(PAIR, GAP), [])
        # The adapter separately checks the combined status before enabling review.

    def test_measurements_and_identity(self):
        self.report["relations"][0]["gap_mm"] = .25
        self.report["objects"][0]["dimensions"]["width"]["actual_mm"] = 10.01
        self.report["objects"][0]["geometry"]["boundary_edges"] = 1
        self.capture()
        self.assertTrue(self.gaps(PAIR, GAP))
        self.assertTrue(self.gaps(DIMENSION, SIZE))
        self.assertTrue(self.gaps("topology", MESH))
        self.report["cold_open"] = False
        self.capture()
        self.assertIn("successful_cold_open", self.gaps(PAIR, GAP))
        self.spec_path.write_bytes(self.spec_path.read_bytes() + b" ")
        self.assertIn("input_sha256", target_gaps(PAIR, GAP, self.data, self.refs))

    def test_single_and_diameter_band(self):
        dim = dict(base_diameter=dict(z_mm=[0, 4], target=10, tolerance=.05))
        self.spec = dict(unit="mm", dimensions=dim)
        row = dict(actual_mm=10, radial_diameter_mm=10, span_x_mm=10, span_y_mm=10, target_mm=10,
                   z_mm=[0, 4], tolerance_mm=.05, max_error_mm=0, passed=True)
        self.report.pop("objects")
        self.report.pop("relations")
        self.report.update(object="Ring", mm_per_blender_unit=1, dimensions=dict(base_diameter=row))
        self.capture()
        self.assertEqual(self.gaps(DIMENSION, dict(object="Ring", dimensions=dim)), [])
        self.assertTrue(self.gaps(DIMENSION, dict(object="Other", dimensions=dim)))
        changed = dict(base_diameter=dict(dim["base_diameter"], z_mm=[0, 5]))
        self.assertTrue(self.gaps(DIMENSION, dict(object="Ring", dimensions=changed)))


if __name__ == "__main__":
    unittest.main()
