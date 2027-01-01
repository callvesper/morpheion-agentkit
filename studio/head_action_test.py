"""Translate DSH and CLI head actions and exercise the composed output boundary."""
import json
from pathlib import Path
import tempfile
import unittest

from cli import main
from head_workflow import adjust_flags, flatten, request_argv, finish
from interface import dispatch
from morpheion_core import json_io


class HeadActions(unittest.TestCase):
    def test_concrete_request_with_overrides(self):
        params = dict(eyes=dict(position=1, width=2), mouth=dict(corner=.5),
                      nose=dict(projection=-1), ears=dict(preset="elf", left=dict(length=30, bend=2)))
        args = request_argv(dict(action="generate", type="head", preset="round", params=params,
                                preview=True, inspect="head", validate=True, export="test.blend"))
        self.assertEqual(args[:5], ["generate", "head", "--preset", "round", "--params"])
        self.assertEqual(json.loads(args[5]), params)
        self.assertEqual(args[6:], ["--inspect", "head", "--validate", "--quick", "--gray", "--export", "test.blend"])
        self.assertEqual(flatten(params)[0], dict(eye_height=1, eye_width=2, mouth_corner=.5,
                         nose_height=-1, ear_preset="elf", ear_left=dict(ear_length=30, ear_bend=2)))
        out = adjust_flags(["DUMMY", "--adjust", json.dumps(params)])
        self.assertIn("--鼻突高度", out)
        self.assertIn("--眼位高度", out)
        self.assertIn("--ear-left", out)

    def test_bad_edit_is_not_a_command_or_an_implicit_generation(self):
        for row in (dict(model_id="",adjust=dict(eye_height=1)), dict(action="sculpt"),
                    dict(type="body"), dict(action="adjust", model_id="DUMMY", params={"a":1}),
                    dict(action="generate",model_id="DUMMY"), dict(export="test.txt"),
                    dict(action="generate",multiplier=True), dict(action="generate", preview=1)):
            with self.assertRaises(ValueError):
                request_argv(row)
        for values in (dict(eyes={"width":1}, eye_width=2), dict(eyes={"unknown":1}),
                       dict(ears={"left":{"length":2, "ear_length":3}}), dict(model_crown=1),
                       dict(lower_face_height=True), dict(eyes=1), dict(eye_gap=False)):
            with self.assertRaises(ValueError):
                adjust_flags(["DUMMY","--adjust",json.dumps(values)])

    def test_generation_and_delta_use_distinct_meanings(self):
        def call(*args):
            row, rc = dispatch(list(args), main)
            self.assertEqual(rc, 0)
            return json_io.external(row)
        row = call("generate","head","--params",json.dumps(dict(eyes=dict(height=.5),
                   ears=dict(preset="elf", left=dict(length=32)), lower_face_height=-1)))
        self.assertTrue(row["has_face_layers"])
        self.assertEqual(row["function_generation"]["parameters"]["lower_face_height"], -1)
        edit = call("sculpt",row["model_id"],"--adjust",
                    '{"eyes":{"height":1},"mouth":{"width":1},"lower_face_height":-1}',"--list")
        self.assertEqual(edit["parent_sculpt_id"],row["model_id"])
        self.assertEqual(edit["head_proportions"]["eye_height"],1.5)
        self.assertEqual(edit["head_proportions"]["lower_face_height"],-1)
        self.assertEqual(edit["ear_parameters"]["ear_left"]["ear_length"],32)
        self.assertEqual(call("sculpt",edit["model_id"],"--undo")["model_id"],row["model_id"])
        with self.assertRaisesRegex(ValueError,"已带头面层"):
            call("sculpt",row["model_id"],"head")

    def test_retry_keeps_structured_edits_without_export(self):
        args = request_argv(dict(action="generate", preset="round", multiplier=2,
                            params=dict(head_basis=1,face_height_scale=.68,eyes=dict(height=.5),
                                        ears=dict(preset="elf")), inspect="head", export="example.blend"))
        from head_workflow import keep_generation_options
        data = dict(generation_retry_argv=["generate","head","--skull-arc","0.8"])
        keep_generation_options(data, args)
        retry = data["generation_retry_argv"]
        self.assertIn("--skull-arc", retry)
        self.assertNotIn("--export", retry)
        self.assertEqual(json.loads(retry[retry.index("--params")+1])["eyes"], {"height":.5})

    def test_inspection_or_preview_failure_does_not_export(self):
        def never(_):
            self.fail("blocked edit reached output")
        tasks = (["--快览"], True, "model.blend")
        prior = {"resume_sculpt_id":"DUMMY"}
        self.assertEqual(finish(prior, 2, tasks, never), (prior, 2))
        calls = []
        def blocked(args):
            calls.append(args)
            return {"clipped":True},2
        out, rc = finish({"雕刻码":"DUMMY"}, 0, tasks, blocked)
        self.assertEqual(rc, 2)
        self.assertEqual(calls, [["放样","DUMMY","--快览"]])
        self.assertTrue(out["edit_committed"])
        self.assertEqual(out["resume_sculpt_id"], "DUMMY")
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d)/"existing.blend"
            dest.write_bytes(b"keep")
            with self.assertRaisesRegex(ValueError, "--export"):
                dispatch(["generate", "head", "--export", str(dest)], never)
            self.assertEqual(dest.read_bytes(), b"keep")
