"""Smoothing quality and failure provenance on deterministic synthetic surfaces."""
import json
import unittest
from unittest.mock import patch

import numpy as np

import repair_cli
from morpheion_core import recheck
from morpheion_core.inspect_surface import LIMIT, scan
from surface_test import patch as sheet


class SurfaceAcceptance(unittest.TestCase):
    def compare(self, mode, displacement):
        p, f = sheet(41, mode=mode)
        k = len(p)//2
        q = p.copy()
        q[k+4, 2] += displacement
        return recheck.evaluate(p, q, f, f, k, 6, np.zeros(len(p), bool), repair=False, smoothing=True)

    def test_one_scale_is_enough_to_reject(self):
        row = self.compare("smooth", .008)
        self.assertFalse(row["通过"])
        data = row["smooth_measurement"]
        self.assertEqual((data["new_exceedances"], data["new_stable_creases"]), (1, 0))
        sample, = data["witnesses"]
        self.assertEqual(sample["vertex_index"], 41**2//2+4)
        self.assertEqual(sample["at_mm"][:2], [2., 0.])
        self.assertLessEqual(sample["angles_deg"][0], LIMIT)
        self.assertGreater(sample["angles_deg"][1], LIMIT)

    def test_stationary_maximum_cannot_hide_new_crease(self):
        row = self.compare("short", .008)
        self.assertFalse(row["通过"])
        data = row["smooth_measurement"]
        self.assertEqual(data["全窗峰度"][0], data["全窗峰度"][1])
        self.assertEqual((data["new_exceedances"], data["new_stable_creases"]), (0, 1))
        self.assertTrue(data["witnesses"][0]["newly_stable"])

    def test_no_claim_when_curvature_does_not_improve(self):
        p, f = sheet(41)
        mesh = dict(v=p, f=f, 函数网格=dict(类型="直建"))
        _, row = recheck.preview(mesh, p, f, len(p)//2, "平滑", 6., .35,
                                 dict(保护球=[], smooth_passes=4), scan(p, f, fields=True),
                                 np.zeros(len(p), bool), smoothing=True)
        self.assertEqual(row["smooth_measurement"]["effect"], "no_measured_gain")


class Retry(unittest.TestCase):
    def run_trial(self, *, passes=4, crossing=False, budget=.35):
        # Substitute only model I/O and facial location. Run the real
        # smoothing, constraints, recheck, retry and publication decision.
        p, f = sheet(41, mode="short")
        original = p.copy()
        mesh = dict(v=p, f=f, 函数网格=dict(类型="直建"))
        parent = "D" + "a"*20
        raw = dict(函数面={}, 立耳={}, 修形=[dict(雕刻=[])])
        receipt = json.dumps(dict(exit_code=0, model_results=dict(model_id=parent)))
        evaluated = []

        def install(model, quiet):
            q, bad = p, False
            if model is not raw:
                self.assertEqual(len(model["修形"]), 2)
                pen = model["修形"][-1]
                evaluated.append(pen)
                q = repair_cli.brush.apply(mesh, pen)[1]
                bad = crossing and len(evaluated) == 1
            return q, f, dict(进程=1, 提示=[], 部件={"sheet": dict(自交对=int(bad))})

        with patch("sculpt_cli.recall", return_value=(raw, "D" + "b"*20)), \
             patch.object(repair_cli, "select_face", return_value=len(p)//2), \
             patch.object(repair_cli, "build", return_value=(mesh, {})), \
             patch.object(repair_cli, "evaluate", side_effect=install), \
             patch.object(repair_cli, "record", return_value="winner") as save:
            flags = ["--区域平滑", "chin", "6", ".35", "--轮次", str(passes), "--限移", str(budget)]
            out, rc = repair_cli.face_command(receipt, flags, False, True)
        np.testing.assert_array_equal(original, p)
        self.assertEqual(len(raw["修形"]), 1)
        if rc == 0:
            save.assert_called_once()
            saved, key = save.call_args.args
            self.assertEqual(key, parent)
            self.assertEqual(saved["修形"][-1], evaluated[-1])
            self.assertEqual(out["雕刻码"], "winner")
        else:
            self.assertEqual(rc, 2)
            save.assert_not_called()
            self.assertNotIn("雕刻码", out)
            self.assertEqual(out["resume_sculpt_id"], parent)
        return out, evaluated

    def test_first_safe_from_same_base(self):
        result, validated = self.run_trial()
        self.assertEqual(result["smooth_status"], "reduced")
        self.assertEqual((result["requested_passes"], result["applied_passes"]), (4, 2))
        self.assertEqual([pen["smooth_passes"] for pen in validated], [2])
        denied, accepted = result["smooth_attempts"]
        self.assertIn("同边增角超限", denied["reasons"])
        self.assertNotIn("effect", denied)
        self.assertEqual((accepted["measured"], accepted["reasons"]), ("validate", []))
        self.assertEqual(result["smooth_effect"], "improved")

    def test_no_automatic_downgrade_on_success(self):
        result, validated = self.run_trial(passes=2)
        self.assertEqual(result["smooth_status"], "requested")
        self.assertEqual(len(validated), 1)
        self.assertEqual(len(result["smooth_attempts"]), 1)

    def test_live_rejection_halves_strength_without_changing_single_pass_identity(self):
        result, validated = self.run_trial(passes=1, crossing=True)
        self.assertEqual(result["smooth_status"], "reduced")
        self.assertEqual([p["幅度"] for p in validated], [.35, .175])
        self.assertNotIn("smooth_passes", validated[-1])
        denied = result["smooth_attempts"][0]
        self.assertEqual((denied["phase"], denied["measured"]), ("validate", "screen"))
        self.assertIn("自交", denied["reasons"][0])
        self.assertNotIn("effect", denied)
        self.assertEqual((result["requested_strength"], result["applied_strength"]), (.35, .175))

    def test_all_denied_keeps_input_and_never_records(self):
        result, validated = self.run_trial(budget=.00001)
        self.assertFalse(validated)
        self.assertTrue(result["保留原件"])
        self.assertEqual(result["smooth_status"], "rejected")
        self.assertNotIn("applied_passes", result)
        attempts = result["smooth_attempts"]
        self.assertEqual([a["passes"] for a in attempts], [4, 2, 1, 1, 1])
        self.assertTrue(all(a["reasons"] for a in attempts))
