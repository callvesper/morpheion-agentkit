"""Regression cases using the two bundled heads only."""
import sys
import unittest
from pathlib import Path

import numpy as np

import interface
from cpp_runner import generate, load_source
from morpheion_core import json_io as json
from morpheion_core.atelier import component
from morpheion_core.loft import build

SAMPLES = Path(__file__).resolve().parent / "samples"


class Syntax(unittest.TestCase):
    def test_brush_mode_is_positional(self):
        args = ["brush", "smooth", "smooth", "123", "5", ".1"]
        self.assertEqual(interface.dispatch(args, lambda x: (x, 0))[0],
                         ["笔刷", "smooth", "平滑", "123", "5", ".1"])

    @unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
    def test_conditions(self):
        src = load_source(SAMPLES / "head.cpp")
        for key in ("smile", "model_auricle", "cheek_volume", "nose_tip"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key + ".*model_blockout=1.*可用参数"):
                generate(src, {"粗模": 1, json.FIELDS[key]: 1})
        with self.assertRaisesRegex(ValueError, "smile.*portrait"):
            generate(src, {"微笑": 1})
        with self.assertRaisesRegex(ValueError, "cheek_typo.*可用参数.*lower_cheek_widening"):
            generate(src, {"粗模": 1, "cheek_typo": 1})
        _, details, _ = generate(src, {"粗模": 1, "下颊收束": 1, "下颊增宽": 8})
        self.assertEqual(details["参数"]["下颊收束"], 1)
        self.assertEqual(details["参数"]["下颊增宽"], 8)
        def mesh(smile):
            raw = generate(src, {"肖像": 1, "微笑": smile})[0]
            return build(component(raw)["形体"])[0]["v"]
        self.assertGreater(np.max(np.abs(mesh(1) - mesh(0))), .45)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class Portrait(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cli import main
        from morpheion_core.routes import canonical
        from sculpt_cli import recall
        src = load_source(SAMPLES / "head.cpp")
        blank = generate(src, json.loads((SAMPLES / "head-base.json").read_bytes()), 2)[0]
        head, rc = main(["雕刻", canonical(blank), "头面", "--形检", "头面"])
        if rc:
            raise ValueError(head)
        cls.key = head["雕刻码"]
        cls.chin = head["chin_transition"]
        cls.raw = recall(cls.key)[0]
        cls.mesh = build(component(cls.raw)["形体"])[0]

    def run_cli(self, *args):
        from cli import main
        return interface.dispatch(list(args), main)

    def test_proportions_and_undo(self):
        from sculpt_cli import recall, current
        from shape_check import gauges, head_gauges
        result, code = self.run_cli("sculpt", self.key, "--lower-face-height", "-6", "--chin-width", "3",
                                    "--chin-roundness", "1", "--chin-length", "-1", "--jaw-width", "2",
                                    "--nose-height", "-1", "--mouth-height", ".5", "--inspect", "head")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["形检"], 31)
        transition = result["chin_transition"]
        self.assertTrue(transition["measured"])
        self.assertEqual(transition["central_retreat_mm"], 0)
        self.assertLess(transition["peak_sag_mm"], .8)
        key = result["雕刻码"]
        raw, parent = recall(key)
        self.assertEqual(parent, self.key)
        shape = component(raw)["形体"]
        after = build(shape)[0]
        self.assertTrue(np.array_equal(after["f"], self.mesh["f"]))
        p, q = self.mesh["v"], after["v"]
        stable = (p[:, 1] >= 0) | (p[:, 2] < 42) | (p[:, 2] > 160)
        np.testing.assert_allclose(p[stable], q[stable], atol=1.e-6, rtol=0)
        chin = np.argmin(np.linalg.norm(p - [0, -80, 69], axis=1))
        self.assertGreater(q[chin, 2] - p[chin, 2], 6)
        self.assertEqual(len(current(raw)["head_proportions"]), 7)
        tests = gauges("头面")
        moved = head_gauges(shape, tests)
        self.assertNotEqual(moved, tests)
        self.assertEqual([row.get("上下限") for row in tests], [row.get("上下限") for row in moved])
        self.assertEqual(self.run_cli("sculpt", key, "--undo")[0]["雕刻码"], self.key)
        with self.assertRaises(ValueError):
            self.run_cli("sculpt", key, "--lower-face-height", "-7")

    def test_native_chin_and_cranium_landmarks(self):
        from morpheion_core.routes import canonical
        self.assertEqual(self.chin["central_retreat_mm"], 0)
        self.assertLess(self.chin["peak_sag_mm"], .8)
        src = load_source(SAMPLES / "cranium.cpp")
        raw = generate(src, {"颅弧": .8, "面宽支撑": 3}, 2)[0]
        head, status = self.run_cli("sculpt", canonical(raw), "head", "--inspect", "head")
        self.assertEqual(status, 0, head)
        self.assertEqual(head["chin_transition"]["central_retreat_mm"], 0)
        edited, status = self.run_cli("sculpt", head["雕刻码"], "--lower-face-height", "-6", "--chin-length", "-1",
                                      "--chin-width", "3", "--chin-roundness", "1", "--jaw-width", "2",
                                      "--mouth-height", ".5", "--nose-height", "-1", "--inspect", "head")
        self.assertEqual(status, 0, edited)
        self.assertEqual(edited["chin_transition"]["central_retreat_mm"], 0)

    def test_low_density_lip_keeps_its_seam(self):
        from morpheion_core.routes import canonical
        raw = generate(load_source(SAMPLES / "cranium.cpp"), {}, 1)[0]
        # Bare cranium differs from the portrait at the crown and upper eyelids.
        # Keep those findings separate from the lip and lower chin measurements.
        result, _ = self.run_cli("sculpt", canonical(raw), "head", "--inspect", "head")
        self.assertFalse({"颏尖体量", "颏唇交界", "下唇", "唇缝"}.intersection(result["未过"]))
        self.assertEqual(result["形检"], 31)

    def test_rejected_sculpt_keeps_parent(self):
        result, code = self.run_cli("sculpt", self.key, "--push", "鼻尖", "-8", "--inspect", "head")
        self.assertEqual((code, result["resume_sculpt_id"]), (2, self.key))
        self.assertNotIn("雕刻码", result)

    def test_replay_refuses_lost_anchor(self):
        from morpheion_core.atelier import change
        from morpheion_core.surface_brush import stroke
        from sculpt_cli import record
        p = self.mesh["v"]
        k = int(np.argmin(np.linalg.norm(p - [0, -80, 69], axis=1)))
        pen = stroke(self.mesh, k, "平滑", 6, .1)
        key = record(change(self.raw, None, [("加笔", pen)]), self.key)
        result, code = self.run_cli("sculpt", key, "--lower-face-height", "-6")
        self.assertEqual(code, 2, result)
        self.assertNotIn("雕刻码", result)
        self.assertEqual(result["resume_sculpt_id"], key)
        self.assertIn("锚点", str(result["提示"]))
