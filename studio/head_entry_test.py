"""Public head generation, preset precedence, discovery and replay."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from cli import main
from interface import dispatch
from morpheion_core import json_io


def query(*args):
    data, code = dispatch(list(args), main)
    if code:
        raise AssertionError(str(data)[:500])
    return json_io.external(data)


class Entry(unittest.TestCase):
    def test_read_only_list_and_search(self):
        with patch("cpp_cli.generate", side_effect=AssertionError("catalog executed C++")):
            listing = query("generate", "head", "--list")
            self.assertEqual(set(listing["head_presets"]), {"oval", "round", "long", "square", "heart", "chibi"})
            self.assertEqual(listing["default_preset"], "oval")
            self.assertLess(len(json.dumps(listing)), 5300)
            help_text = query("help", "generate", "head")
            self.assertIn("head_basis", help_text["head_params"])
            expected = {"--" + name.replace("_", "-")
                        for group in listing["head_controls"].values() for name in group}
            self.assertEqual(set(listing["head_options"]), expected)
            self.assertEqual(help_text["head_options"], listing["head_options"])
            self.assertIn("--face-height-scale", expected)
            self.assertIn("--crown-follow", expected)
            for command in (("generate", "head"), ("generate",), ("inspect",)):
                self.assertIn("head-blank", query("help", *command)["blank_check"])
            for words in ("head", "头坯", "脸型", "参数化 头坯", "head cranIum", "chibi", "--face-height-scale", "头顶", "后枕", "--crown-follow"):
                row = query("help", "--index", words)
                self.assertEqual(row["recommended_tool"], "generate head", words)
                self.assertEqual(row["example_argv"], ["generate", "head", "--list"])

    def test_direct_options_are_local_and_unambiguous(self):
        def inspect_args(args):
            return args, 0

        sculpt, _ = dispatch(["sculpt", "D_ID", "--lower-face-height", "-2"], inspect_args)
        self.assertEqual(sculpt, ["雕刻", "D_ID", "--下脸高度", "-2"])
        with self.assertRaisesRegex(ValueError, "Unknown option"):
            dispatch(["generate", "other.cpp", "--face-height-scale", ".8"], inspect_args)
        with patch("cpp_cli.generate", side_effect=AssertionError("ambiguous controls reached C++")):
            for flags in (
                ["--head-basis", "1", "--head-basis", "1"],
                ["--params", '{"lower_face_height":-2}', "--lower-face-height", "-1"],
                ["--chin-arc", "1", "--params", '{"颏弧":1}'],
                ["--head-depth", "--preset", "round"], ["--chin-arc", "NaN"],
                ["--chin-length-offset", "inf"], ["--jaw-offset", "oops"],
            ):
                with self.subTest(flags=flags), self.assertRaisesRegex(ValueError, flags[0] if flags[0] != "--params" else flags[2]):
                    query("generate", "head", *flags)

    def test_reuse_cannot_move_material_strokes_to_another_basis(self):
        from cpp_cli import replay

        def blank(basis):
            form = dict(类型="球面", 封口=False, 参数=dict(head_basis=basis))
            return dict(名称="头坯", 形体=dict(函数面=form))

        old = blank(0)
        old["形体"]["修形"] = [dict(定位=dict(UV=[.4, .5]))]
        with self.assertRaisesRegex(ValueError, "head_basis"):
            replay(dict(部件=[blank(1)]), {"头坯": old})

    def test_invalid_combination(self):
        for flags in (
            ["--preset", "missing"], ["--preset", "oval", "--preset", "round"],
            ["--reuse", "old.json", "--preset", "chibi"], ["--list", "--sample"],
            ["--params", '{"model_blockout":0}'], ["--params", '{"portrait":0}'],
            ["--params", '{"experiment":1}'], ["--params", '{"chin_arc":0,"chin_arc":1}'],
        ):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                query("generate", "head", *flags)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class Generation(unittest.TestCase):
    def test_control_catalog_and_basis(self):
        listing = query("generate", "head", "--list")
        controls = {name for group in listing["head_controls"].values() for name in group}
        for basis in (0, 1):
            flags = ["--params", '{"head_basis":1}'] if basis else []
            data = query("generate", "head", *flags, "--verbose")["function_generation"]
            values = data["parameters"]
            self.assertEqual(set(values) - {"model_blockout", "portrait", "experiment"}, controls)
            self.assertEqual(values["head_basis"], basis)
            if basis:
                self.assertEqual(values["asymmetry"], 0)
                self.assertEqual(values["cheekbone_widening"], 3)
            else:
                self.assertEqual(data["head_preset"], "oval")
                self.assertLessEqual(listing["head_presets"]["oval"].items(), values.items())

    def test_direct_options_match_json(self):
        controls = query("generate", "head", "--list")["head_options"]
        values = {flag[2:].replace("-", "_"): 0. for flag in controls}
        values.update(face_height_scale=.98, face_width_scale=1, jaw_width_factor=1,
                      lower_face_height=-2, chin_arc=.5, head_basis=1)
        args = [token for name, value in values.items()
                for token in ("--" + name.replace("_", "-"), str(value))]
        direct = query("generate", "head", *args)["function_generation"]
        payload = query("generate", "head", "--params", json.dumps(values))["function_generation"]
        self.assertEqual(direct["recipe_file"], payload["recipe_file"])
        self.assertLessEqual(values.items(), direct["parameters"].items())
        bare = query("generate", "head", "--head-basis", "1")["function_generation"]
        self.assertEqual(bare["parameters"]["cheekbone_widening"], 3)
        self.assertNotIn("head_preset", bare)

    def test_jaw_station_matches_blank_and_recipe(self):
        options = ["--head-basis", "1", "--skull-arc", ".8", "--face-width-support", "4.5",
                   "--face-height-scale", ".70"]
        screen = query("generate", "head", *options, "--inspect", "jaw", "--verbose")
        path = screen["function_generation"]["recipe_file"]
        checked = query("inspect", path, "head-blank")["head_blank"]
        self.assertEqual(checked["jaw_shift_mm"], 12.5)
        self.assertEqual(checked["unmeasured_jaw_samples"], 0)
        self.assertEqual(query("inspect", path, "jaw")["model_failed"], [])

    def test_override_and_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "options.json"
            file.write_text('{"chin_width_offset":0.78,"lower_cheek_taper":0.25}')
            with self.assertRaisesRegex(ValueError, "--chin-width-offset"):
                query("generate", "head", "--params", str(file), "--chin-width-offset", ".78")
            first = query("generate", "head", "--preset", "round", "--params", str(file),
                          "--lower-face-height", "-2")["function_generation"]
        values = first["parameters"]
        self.assertEqual(first["head_preset"], "round")
        self.assertEqual(values["chin_width_offset"], .78)
        self.assertEqual(values["lower_face_height"], -2)
        self.assertEqual(values["lower_cheek_taper"], .25)
        second = query("generate", "head", "--reuse", first["recipe_file"],
                       "--params", '{"head_depth":1}', "--lower-face-height", "-1")["function_generation"]
        self.assertEqual(second["parameters"], {**values, "head_depth": 1, "lower_face_height": -1})
        self.assertNotIn("head_preset", second)
