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
            self.assertIn("head_basis", query("help", "generate", "head")["head_params"])
            for command in (("generate", "head"), ("generate",), ("inspect",)):
                self.assertIn("head-blank", query("help", *command)["blank_check"])
            for words in ("head", "头坯", "脸型", "参数化 头坯", "head cranIum", "chibi"):
                row = query("help", "--index", words)
                self.assertEqual(row["recommended_tool"], "generate head", words)
                self.assertEqual(row["example_argv"], ["generate", "head", "--list"])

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

    def test_override_and_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "options.json"
            file.write_text('{"chin_width_offset":0.78,"lower_cheek_taper":0.25}')
            first = query("generate", "head", "--preset", "round", "--params", str(file))["function_generation"]
        values = first["parameters"]
        self.assertEqual(first["head_preset"], "round")
        self.assertEqual(values["chin_width_offset"], .78)
        self.assertEqual(values["lower_cheek_taper"], .25)
        second = query("generate", "head", "--reuse", first["recipe_file"],
                       "--params", '{"head_depth":1}')["function_generation"]
        self.assertEqual(second["parameters"], {**values, "head_depth": 1})
        self.assertNotIn("head_preset", second)
