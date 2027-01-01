"""Head styles and recovery on a generic sampled portrait. Never load a character."""
import copy
from pathlib import Path
import sys
import unittest

import numpy as np

from cli import main
from cpp_runner import generate, load_source
from interface import dispatch
from morpheion_core import surface_brush
from morpheion_core.atelier import change, component
from morpheion_core.loft import build
from morpheion_core.routes import canonical
from sculpt_cli import recall, record
from shape_check import gauges


def run(*args):
    return dispatch(list(args), main)


class Style(unittest.TestCase):
    def test_stylization_changes_only_relief_minima(self):
        normal = gauges("头面")
        trial = gauges("头面", style="stylized")
        self.assertEqual(len(normal), 31)
        minima = {"鼻尖": 1., "鼻梁": .25, "颏唇交界": 0.}
        for row in normal:
            if row["名称"] in minima:
                row["上下限"][0] = minima[row["名称"]]
        self.assertEqual(normal, trial)
        self.assertNotEqual(normal, gauges("头面"))
        for args in [("inspect", "x", "jaw", "--style", "stylized"),
                     ("sculpt", "x", "head", "--style", "anything"),
                     ("sculpt", "x", "--style", "stylized", "--inspect", "ear")]:
            with self.assertRaisesRegex(ValueError, "style"):
                run(*args)

    def test_anchor_does_not_follow_a_fold(self):
        from head_replay import _local_check
        p = np.array([[0.,0,0],[1.,0,0],[0.,1,0]])
        mesh = dict(v=p, f=np.array([[0,1,2]]))
        _local_check(mesh, dict(mesh, v=p+5), 0, 3.)
        for other in (dict(mesh, v=p[::-1]),dict(mesh, v=p*.2),dict(mesh,f=mesh["f"][:,::-1])):
            with self.assertRaises(ValueError):
                _local_check(mesh, other, 0, 3.)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class Workflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = load_source(Path(__file__).resolve().parent / "samples/head.cpp")
        raw = generate(src, dict(粗模=1, 肖像=1, 下颊增宽=9.5, 颧弓增宽=3.5, 偏侧=0), 2)[0]
        cls.blank = canonical(raw)
        row, code = run("sculpt", cls.blank, "head", "--inspect", "head")
        if code:
            raise ValueError(row)
        cls.key = row["雕刻码"]
        base = recall(cls.key)[0]
        mesh = build(component(base)["形体"])[0]
        k = int(np.argmin(np.linalg.norm(mesh["v"]-[0, -81, 69], axis=1)))
        pen = surface_brush.stroke(mesh, k, "平滑", 8, .35)
        cls.trial = record(change(base, None, [("加笔", pen)]), cls.key)
        cls.args = "--lower-face-height -6 --chin-length -1.5 --chin-roundness 1.8 --chin-width 2 --jaw-width 2 --chin-support .3 --eye-width 4.5".split()

    def test_rejected_initial_edit_can_restart(self):
        edit = "head --strength 鼻梁 .15 --strength 鼻翼 .12 --strength 鼻尖 .35 --strength 眉弓 .18 --strength 颧颊 .18 --eye-width 5 --push 眼窝 -2.5 --inspect head".split()
        bad, code = run("sculpt", self.blank, *edit)
        self.assertEqual(code, 2)
        self.assertNotIn("雕刻码", bad)
        self.assertTrue({"鼻梁","鼻尖"} <= set(bad["未过"]))
        base = bad["resume_sculpt_id"]
        self.assertEqual(canonical(recall(base)[0]), self.blank)
        self.assertEqual(run(*bad["retry_argv"])[0]["雕刻码"], self.key)
        good, code = run("sculpt", base, *edit, "--style", "stylized")
        self.assertEqual(code, 0, good)
        self.assertEqual(good["上一步"], base)
        self.assertEqual(good["形检"], 31)
        self.assertEqual(len(good["style_readings"]), 3)
        inspect, code = run("inspect", good["雕刻码"], "head", "--style", "stylized")
        self.assertEqual(code, 0)
        self.assertEqual(inspect["style_readings"], good["style_readings"])
        self.assertEqual(run("inspect", good["雕刻码"], "head")[1], 2)

    def test_push_and_pin_fail_closed(self):
        for suffix in ([], ["--push", "眼窝", "-2.5"], ["--pin", "眼窝"]):
            result, code = run("sculpt", self.trial, *self.args, *suffix)
            self.assertEqual(code, 2)
            self.assertEqual(result["resume_sculpt_id"], self.trial)
            self.assertNotIn("雕刻码", result)
            self.assertEqual(result["error_code"], "STROKE_REPLAY_REJECTED")
            self.assertGreater(result["replay_failure"]["prior_anchor_gap_mm"], 6)
            self.assertEqual(result["replay_failure"]["anchor_limit_mm"], 1.)

    def test_registered_replay_and_undo(self):
        from session_client import command_scope
        before = copy.deepcopy(recall(self.trial))
        with command_scope():
            row, code = run("sculpt", self.trial, *self.args, "--push", "眼窝", "-2.5",
                            "--style", "stylized", "--reanchor", "--validate")
        self.assertEqual(code, 0, row)
        self.assertEqual(row["上一步"], self.trial)
        self.assertTrue(row["回装"])
        self.assertEqual(row["未过"], [])
        receipt, = row["replayed_strokes"]
        self.assertTrue(receipt["reanchored"])
        self.assertLess(receipt["锚偏差mm"], .001)
        self.assertGreater(receipt["prior_anchor_gap_mm"], 6)
        self.assertEqual(run("sculpt",row["雕刻码"],"--undo")[0]["雕刻码"], self.trial)
        self.assertEqual(recall(self.trial), before)
        with self.assertRaisesRegex(ValueError, "reanchor"):
            run("sculpt", self.key, *self.args, "--reanchor")
