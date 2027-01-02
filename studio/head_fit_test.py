"""Native measurements must describe the published cage, not a trial proposal."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from cli import main
from cpp_cli import head_presets, resume, SAMPLES
from cpp_runner import generate, load_source
from head_fit import AXES, _controls, confirm
from head_guidance import PRE_FOLLOW
from head_sections import measure
from head_workflow import request_argv
from interface import dispatch
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.function_mesh import load, pack, unpack
from model_input import read_model


def query(*args, status=0):
    output, rc = dispatch(list(args), main)
    if rc != status:
        raise AssertionError(str(output)[:700])
    return json_io.external(output)


class Contract(unittest.TestCase):
    def test_fit_only_on_heads(self):
        help_row = query("help","generate","head")
        self.assertEqual(set(help_row["fit_targets"]),set(AXES))
        self.assertEqual(query("help","--index","头坯 标尺")["example_argv"][2],"--fit-view")
        self.assertIn("--jaw-follow",help_row["head_options"])
        with patch("cpp_cli.generate", side_effect=AssertionError("Unexpected generator call")):
            for args in [
                ("--fit","{}"), ("--fit",'{"jaw_width":false}'),
                ("--fit",'{"chin_z":12,"chin_z":13}'), ("--fit",'{"crown_z":NaN}'),
                ("--fit",'{"mouth":1}'), ("--fit",'{"chin_width":-1}'),
                ("--fit-steps","5"), ("--fit-view","out.blend"),
                ("--fit",'{"chin_z":61}',"--fit-tolerance","0"),
                ("--fit",'{"chin_z":61}',"--fit-steps","13"),
                ("--fit",'{"chin_z":61}',"--try-params","[]"),
                ("--fit",'{"chin_z":61}',"--size","jaw_offset","X","110"),
            ]:
                with self.subTest(args=args),self.assertRaises(ValueError):
                    query("generate","head",*args)

    def test_fit_uses_explicit_structured_parameters_only(self):
        a = request_argv(dict(action="generate",fit={"chin_z":66},fit_tolerance=.3,fit_steps=4,fit_view="my fit.html"))
        self.assertEqual(a,["generate","head","--fit",'{"chin_z":66}',"--fit-view","my fit.html",
                            "--fit-tolerance","0.3","--fit-steps","4"])
        with self.assertRaises(ValueError):
            request_argv(dict(action="adjust",model_id="D_ANY",fit={"crown_z":248}))

    def test_height_budget_and_scale_knee(self):
        table = dict(face_height_scale=[1.,1.,.68,1.1],lower_face_height=[0.,0.,-10,10],
                     颏长=[0.,0.,-4,4],midface_height=[0.,0.,-7,7])
        changes, lo, hi, fixed = _controls(["chin_z"],table,set())
        self.assertEqual(fixed,[])
        self.assertAlmostEqual(lo[0],-28)
        self.assertAlmostEqual(hi[0],15)
        self.assertAlmostEqual(changes([-10.2])["face_height_scale"],.9)
        self.assertAlmostEqual(changes([-17.76])["face_height_scale"],.72)
        for d in np.linspace(-28,15,401):
            row=changes([d])
            h=row.get("face_height_scale",1)
            self.assertAlmostEqual(102*(h-1)+60*max(0.,.9-h)+row.get("lower_face_height",0)+row.get("颏长",0),d)

    def test_evaluated_drift_can_reject_a_solved_target(self):
        r=dict(accepted=True, matched=True, target_mm={"jaw_width":110}, 容差mm=.25)
        with patch("head_sections.measure", return_value={"jaw_width":110.3}):
            self.assertEqual(confirm(r,None,None),["jaw_width"])
        self.assertFalse(r["accepted"] or r["matched"])


@unittest.skipUnless(sys.platform=="linux","Linux native function isolation")
class Solver(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("loft_payload.CACHE",self.folder))
        self.enterContext(patch("sculpt_cli.INDEX",self.folder/"sculpts"))

    def test_rulers_and_protected_reuse(self):
        page=self.folder/"rulers.html"
        row=query("generate","head","--fit-view",str(page))
        m=row["head_fit"]
        self.assertEqual(set(m["measured_mm"]),set(AXES))
        self.assertEqual(m["generator_calls"],1)
        original=sha256(page.read_bytes()).digest()
        with self.assertRaises(ValueError):
            query("generate","head","--fit-view",str(page))
        self.assertEqual(sha256(page.read_bytes()).digest(),original)
        # A frozen control must not be replaced by a fit, even on a known D handle.
        bad=query("generate","head","--reuse",row["model_id"],"--jaw-offset","0",
                  "--fit",'{"jaw_width":114}',status=2)
        self.assertNotIn("model_id",bad)
        self.assertEqual(bad["head_fit"]["fixed_targets"],["jaw_width"])
        self.assertEqual(bad["error_code"],"HEAD_FIT_RESIDUAL")
        self.assertEqual(bad["head_fit"]["generator_calls"],1)
        path=self.folder/"too-far.blend"
        failed=query("generate","head","--fit",'{"crown_z":1000}',"--export",str(path),status=2)
        self.assertFalse(path.exists())
        self.assertEqual(failed["head_fit"]["outside_tolerance"],["crown_z"])
        self.assertNotIn("function_generation",failed)

    def test_eight_measured_targets_and_replay(self):
        targets=dict(crown_z=250,chin_z=58,face_width=128,jaw_width=108,
                     chin_width=34,skull_width=132,skull_depth=183,neck_width=60)
        source=self.folder/"targets.json"
        source.write_text(json.dumps(targets))
        with patch("cpp_cli.generate",wraps=generate) as gen:
            row=query("generate","head","--fit",str(source),"--jaw-follow","1",
                      "--inspect","head-blank","--fit-view",str(self.folder/"result.html"))
        r=row["head_fit"]
        self.assertTrue(r["accepted"] and r["matched"])
        self.assertEqual(gen.call_count,r["generator_calls"])
        self.assertLess(r["generator_calls"],len(targets))
        self.assertEqual(r["tolerance_mm"],.25)
        self.assertNotIn("$named",r["changed_parameters"])
        self.assertNotIn("$named",r)
        raw=read_model(row["model_id"])
        mesh=load(component(raw)["形体"]["函数面"])[0]
        actual=measure(mesh["v"],mesh["f"])
        self.assertEqual(actual,r["measured_mm"])
        for k in targets:
            self.assertLessEqual(abs(actual[k]-targets[k]),.25)
        replay=query("generate","head","--reuse",row["model_id"],"--fit",str(source))
        self.assertEqual(replay["head_fit"]["generator_calls"],1)
        self.assertEqual(replay["model_id"],row["model_id"])

    def test_reallocate_only_when_free_and_measured(self):
        args=["generate","head","--preset","chibi","--jaw-follow","1","--fit",'{"chin_z":72,"crown_z":246}']
        row=query(*args,"--validate")
        fit=row["head_fit"]
        self.assertTrue(fit["accepted"])
        self.assertEqual(fit["evaluated_misses"],[])
        self.assertLess(abs(fit["evaluated_error_mm"]["chin_z"]),.25)
        self.assertEqual(fit["redistribution"]["previous_failures"],["chin"])
        self.assertTrue(fit["redistribution"]["accepted"])
        rejected=query(*args,"--lower-face-height","-4",status=2)
        self.assertEqual(rejected["error_code"],"HEAD_FIT_SURFACE")
        self.assertNotIn("redistribution",rejected["head_fit"])
        self.assertNotIn("model_id",rejected)

    def test_pre_follow_recipes_use_native_zero(self):
        code=load_source(SAMPLES/"head.cpp")
        base=generate(code,head_presets()["round"])[0]
        shape=component(base)["形体"]
        meta,points,_=unpack(shape["函数面"])
        meta["参数"].pop("jaw_follow")
        meta["源摘要"]=PRE_FOLLOW["head.cpp"]
        shape["函数面"]=pack(meta,points.astype("<f8").tobytes())
        saved=self.folder/"old.json"
        saved.write_text(json_io.public_dumps(base))
        previous=saved.read_bytes()
        params,_,_=resume(str(saved), code)
        self.assertEqual(params["jaw_follow"],0)
        output=query("generate","head","--reuse",str(saved))
        recovered=read_model(output["model_id"])
        np.testing.assert_array_equal(unpack(component(recovered)["形体"]["函数面"])[1],points)
        self.assertEqual(saved.read_bytes(),previous)
