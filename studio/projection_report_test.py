"""The offline viewer is a snapshot of measurements only, never a file loader."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from projection_report import write


class ProjectionReport(unittest.TestCase):
    def test_safe_snapshot_and_single_edge(self):
        hostile = '</script><img src="https://invalid.example">&'
        samples = [dict(at=4, reference=[8], model=[7], error_px=[-1]),
                   dict(at=8, reference=[8], model=None, missing="model"),
                   dict(at=9, reference=None, model=[8], missing="reference")]
        curve = dict(id=hostile, kind="silhouette", axis="row", objects=["A"], edge="right",
                     source="annotation", max_px=2, passed=False, score_px=1, samples=3, valid=1,
                     rows=samples, missing=dict(model=1, reference=1))
        camera = dict(size=[20, 18], center_mm=[0, 0, 0], yaw_deg=90, mm_per_px=1., ss=2)
        view = dict(id=hostile, role="profile", passed=False, measures=[curve], camera=camera,
                    source={"image": "/private/original.png"}, roi=[20, 10, 20, 18])
        report = dict(format="morpheion/projection/1", model_sha256="7"*64, scope="blockout",
                      numerical_passed=False, human_review="not part of the snapshot", views=[view])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write(root, report)
            html = (root / "index.html").read_text("utf8")
            self.assertNotIn(hostile, html)
            self.assertNotIn("/private/", html)
            self.assertNotIn(report["human_review"], html)
            self.assertNotIn("innerHTML", html)
            self.assertIn("default-src 'none'", html)
            self.assertIn("inspect --projection --status DIR", html)
            data = json.loads(re.search(r'<script id="snapshot" type="application/json">(.*?)</script>',
                                        html, re.S).group(1))
            self.assertEqual(data["views"][0]["measures"], [curve])
            self.assertEqual(data["views"][0]["id"], hostile)
            with self.assertRaises(FileExistsError):
                write(root, report)

    def test_nonfinite_measure_is_not_a_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaises(ValueError):
                write(root, dict(views=[dict(camera=dict(mm_per_px=float("nan")), measures=[])]))
            self.assertFalse((root / "index.html").exists())


if __name__ == "__main__":
    unittest.main()
