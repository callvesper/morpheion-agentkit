"""Public, offline generation and editing of independent facial and ear details."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from cli import main, write_json
from interface import dispatch
from morpheion_core import json_io
from morpheion_core.atelier import component


def run_cli(*args):
    data, code = dispatch(list(args), main)
    if code:
        raise AssertionError(str(data)[:500])
    return json.loads(write_json(data, False))


def generated(*flags):
    return run_cli("generate", "head", *flags)["function_generation"]["recipe_file"]


def shape(path):
    return component(json_io.loads(Path(path).read_bytes()))["形体"]


class Catalog(unittest.TestCase):
    def test_search_points_at_the_ear_template(self):
        for term in ("精灵耳", "飞机耳", "耳型 自定义轮廓", "elf", "--ear-preset"):
            result = run_cli("help", "--index", term)
            self.assertEqual(result["example_argv"], ["generate", "head", "--list-ears"])
        self.assertIn("--nose-position", run_cli("generate", "head", "--list")["feature_controls"])

    def test_ear_catalog_without_build_or_input(self):
        with patch("cpp_cli.generate", side_effect=AssertionError("catalog ran the generator")):
            options = run_cli("generate", "head", "--list-ears")
            self.assertEqual(set(options["ear_presets"]), {"normal", "airplane", "horizontal", "elf"})
            self.assertEqual(len(options["ear_outline"]), 20)
            self.assertEqual(len(options["ear_limits"]), 10)
            self.assertEqual(options["ear_limits"]["ear_length"], [0, 0, 50])
            self.assertEqual(run_cli("sculpt", "--list-ears"), options)
            with self.assertRaises(ValueError):
                run_cli("generate", "head", "--list-ears", "--ear-length", "30")


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class HeadCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cache = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.enterClassContext(patch("loft_payload.CACHE", cache))
        cls.enterClassContext(patch("sculpt_cli.INDEX", cache / "sculpts"))
        cls.cache = cache
        cls.blank = generated()

    def test_faces_and_ears_are_optional_and_separate(self):
        self.assertEqual(set(shape(self.blank)), {"函数面"})
        ears = shape(generated("--ear-type", "elf", "--ear-length", "36"))
        self.assertNotIn("修形", ears)
        self.assertEqual(ears["立耳"]["ear_preset"], "elf")
        self.assertEqual(ears["立耳"]["ear_length"], 36)
        face = shape(generated("--eyes", "off", "--features", "on", "--ears", "off"))
        self.assertNotIn("立耳", face)
        self.assertEqual(face["修形"][0]["disabled_features"], ["eyes"])
        self.assertEqual(ears["函数面"], face["函数面"])
        legacy = run_cli("sculpt", self.blank, "--ears", "--list")
        self.assertTrue(legacy["ears_enabled"])
        self.assertNotIn("feature_groups", legacy)

    def test_direct_flags_and_params_have_the_same_recipe(self):
        settings = dict(features=False, eyes=True, mouth=True, ears=True, ear_preset="elf",
                        ear_length=36, ear_left={"ear_elevation": 30}, ear_right={"ear_bend": 1},
                        eye_height=1.5, eye_width=1, nose_position=-.5, nose_height=-.25,
                        mouth_height=.5, mouth_width=1, face_height_scale=.97, lower_face_height=-1)
        direct = generated("--features", "off", "--eyes", "on", "--mouth", "on", "--ears", "on",
                           "--ear-preset", "elf", "--ear-length", "36", "--ear-left", '{"ear_elevation":30}',
                           "--ear-right", '{"ear_bend":1}', "--eye-height", "1.5", "--eye-width", "1",
                           "--nose-position", "-.5", "--nose-height", "-.25", "--mouth-height", ".5",
                           "--mouth-width", "1", "--face-height-scale", ".97", "--lower-face-height", "-1")
        self.assertEqual(generated("--params", json.dumps(settings)), direct)
        face = shape(direct)
        self.assertEqual(face["函数面"]["参数"]["lower_face_height"], -1)
        self.assertEqual(face["修形"][0]["disabled_features"], ["brows", "nose"])
        self.assertEqual(face["修形"][0]["head_proportions"],
                         dict(eye_height=1.5, nose_position=-.5, nose_height=-.25, mouth_height=.5))
        self.assertEqual(generated("--reuse", direct), direct)

    def test_joint_nose_and_mouth_clearance_uses_final_positions(self):
        args = ("--face-height-scale", ".70", "--lower-face-height", "-2", "--mouth-height", "4")
        with self.assertRaisesRegex(ValueError, "鼻唇间距"):
            generated(*args)
        combined = generated(*args, "--nose-position", "1")
        self.assertEqual(generated("--nose-position", "1", *args), combined)
        profile = shape(combined)["修形"][0]["head_proportions"]
        self.assertEqual(profile, {"mouth_height": 4, "nose_position": 1})
        with self.assertRaisesRegex(ValueError, "鼻唇间距"):
            generated(*args, "--nose-position", "-1")

    def test_all_ear_controls_accept_file_and_direct_values(self):
        values = dict(ear_length=32, ear_sharpness=2.1, ear_width=.98, ear_bend=-1,
                      ear_elevation=24, ear_spread=75, ear_sweep=18,
                      ear_rim=1.02, ear_bowl=.96, ear_lobe=1.03)
        options = [item for k, v in values.items() for item in ("--" + k.replace("_", "-"), str(v))]
        file = self.cache / "all.json"
        file.write_text(json.dumps(values))
        source = generated("--params", str(file))
        self.assertEqual(source, generated(*options))
        self.assertLessEqual(values.items(), shape(source)["立耳"].items())

    def test_files_and_per_side_reset(self):
        outline = run_cli("generate", "head", "--list-ears")["ear_outline"]
        outline[2][0] += .1
        local = {"ear_preset": "horizontal", "ear_left": {"ear_preset": "elf", "ear_length": 32}}
        outline_file, config = self.cache / "outline.json", self.cache / "ears.json"
        outline_file.write_text(json.dumps(outline))
        config.write_text(json.dumps(local))
        source = generated("--ear-params", str(config), "--ear-outline", str(outline_file))
        identity = generated("--params", json.dumps(dict(local, ear_outline=outline)))
        self.assertEqual(identity, source)
        listed = run_cli("sculpt", source, "--list")
        ears = listed["ear_parameters"]
        self.assertEqual(ears["ear_left"]["ear_length"], 32)
        self.assertEqual(ears["ear_right"]["ear_outline"], outline)
        restored = run_cli("sculpt", listed["sculpt_id"], "--ear-left", "{}", "--list")["ear_parameters"]
        self.assertEqual(restored["ear_left"], ears["ear_right"])
        self.assertEqual(restored["ear_right"], ears["ear_right"])

    def test_switch_preservation_in_history_and_reuse(self):
        source = generated("--features", "on", "--ear-preset", "elf", "--ear-left", '{"ear_length":30}',
                           "--strength", "鼻尖", ".6", "--strength", "下睑", "0")
        start = run_cli("sculpt", source, "--list")
        off = run_cli("sculpt", start["sculpt_id"], "--features", "off", "--ears", "off", "--list")
        self.assertFalse(off["ears_enabled"])
        self.assertFalse(any(off["feature_groups"].values()))
        self.assertEqual(off["ear_parameters"], start["ear_parameters"])
        self.assertEqual(run_cli("sculpt", off["sculpt_id"], "--undo")["sculpt_id"], start["sculpt_id"])
        on = run_cli("sculpt", off["sculpt_id"], "--features", "on", "--ears", "on", "--recipe")
        self.assertEqual(on, run_cli("sculpt", start["sculpt_id"], "--recipe"))
        self.assertEqual(generated("--reuse", off["sculpt_id"], "--features", "on", "--ears", "on"), source)
        tune = run_cli("sculpt", off["sculpt_id"], "--eye-height", "1", "--nose-position", "-.5",
                       "--ear-right", '{"ear_length":34}', "--strength", "鼻尖", ".7", "--list")
        self.assertFalse(tune["ears_enabled"])
        self.assertEqual(tune["ear_parameters"]["ear_right"]["ear_length"], 34)
        final = generated("--reuse", tune["sculpt_id"], "--features", "on", "--ears", "on")
        pen = shape(final)["修形"][0]
        self.assertNotIn("disabled_features", pen)
        self.assertEqual(pen["head_proportions"], dict(eye_height=1, nose_position=-.5))
        gains = {row["名称"]: row.get("强度", 1) for row in pen["雕刻"]}
        self.assertEqual((gains["下睑"], gains["鼻尖"]), (0, .7))

    def test_invalid_options_cannot_silently_override_details(self):
        for flags in (
            ("--eyes", "yes"), ("--nose", "off", "--nose", "on"),
            ("--ear-length", "-1"), ("--ear-preset", "normal", "--ear-type", "elf"),
            ("--ear-left", '{"ear_length":1,"ear_length":2}'), ("--ear-right", '{"unknown":0}'),
            ("--ear-params", '{"ear_length":30}', "--ear-length", "32"), ("--ear-outline", "[]"),
            ("--eye-height", "4.1"), ("--nose-position", "NaN"),
            ("--params", '{"eyes":1}'), ("--params", '{"nose_position":false}'),
            ("--params", '{"eyes":false}', "--eyes", "on"),
            ("--params", '{"eye_height":1}', "--eye-height", "1"),
            ("--params", '{"ear_preset":"elf"}', "--ear-preset", "elf"),
        ):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                generated(*flags)
