"""Run against a prepared bundle or an installed module. Local fixtures only."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class HeadRoundTrip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def execute(self, *args, **kw):
        cmd = [sys.executable, "-IB", str(bundle / "bridge.py"), "execute", "head-test", "-"]
        result = subprocess.run(cmd, input=json.dumps(dict(argv=args, **kw)), text=True, capture_output=True,
                                cwd=self.root, env=dict(os.environ, MORPHEION_AGENTKIT_LOG="0",
                                                       MORPHEION_AGENTKIT_ISOLATED="1"))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr[-300:])
        self.assertLessEqual(len(result.stdout.strip()), 5900)
        output = json.loads(result.stdout)
        self.assertEqual(output["exit_code"], 0, output)
        return output

    def test_custom_ears_and_groups(self):
        catalog = self.execute("generate", "head", "--list-ears")["model_results"]
        self.assertEqual(set(catalog["ear_presets"]), {"normal", "elf", "horizontal", "airplane"})
        points = catalog["ear_outline"]
        points[3][1] += 1
        (self.root / "outline.json").write_text(json.dumps(points))
        generated = self.execute("generate", "head", "--features", "on", "--eye-height", ".5",
                                 "--nose-position", ".3", "--mouth-width", "1", "--ear-preset", "elf",
                                 "--ear-outline", "outline.json", "--ear-right", '{"ear_preset":"airplane"}',
                                 "--inspect", "head", "--validate", output="custom.json")["model_results"]
        for side in ("left", "right"):
            measured = generated["ear_surface"][side]
            self.assertEqual(measured["failed"], [])
            self.assertEqual(measured["weld_edges"], 86)
            self.assertEqual(measured["rim_probes"], 29)
        off = self.execute("sculpt", "custom.json", "--eyes", "off", "--ears", "off", "--inspect", "head")
        self.assertEqual(set(off["model_results"]["disabled_features"]), {"eyes", "ears"})
        on = self.execute("sculpt", off["sculpt_id"], "--eyes", "on", "--ears", "on", "--list")
        self.assertTrue(on["model_results"]["feature_groups"]["eyes"])
        self.assertEqual(on["model_results"]["ear_parameters"]["ear_right"]["ear_preset"], "airplane")
        self.assertEqual(self.execute("sculpt", on["sculpt_id"], "--undo")["sculpt_id"], off["sculpt_id"])

    def test_parametric_blank(self):
        catalog = self.execute("generate", "head", "--list")["model_results"]
        self.assertIn("chibi", catalog["head_presets"])
        self.assertIn("--crown-follow", catalog["head_options"])
        generated = self.execute("generate", "head", "--preset", "heart", "--multiplier", "2",
                                 "--inspect", "head-blank", "--validate", output="tested.json")
        report = generated["model_results"]["head_blank"]
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["line_count"], 48)
        self.assertEqual(report["missing_lines"], 0)
        checked = self.execute("inspect", "tested.json", "head-blank")["model_results"]
        self.assertEqual(checked["model_failed"], [])
        sculpted = self.execute("sculpt", "tested.json", "head", "--inspect", "head", "--validate")
        self.assertEqual(sculpted["model_results"]["inspection_count"], 31)
        self.assertEqual(sculpted["model_results"]["model_failed"], [])

    def test_compact_face_and_fine_adjustment(self):
        result = self.execute("generate", "head", "--head-basis", "1", "--skull-arc", ".8",
                              "--face-width-support", "4.5", "--face-width-scale", "1.08",
                              "--face-height-scale", ".72", "--midface-height", "-3",
                              "--chin-width-offset", ".6", "--neck-width-offset", "-1",
                              "--model-crown", "-10", "--forehead-height", "-10", "--crown-follow", ".6",
                              "--multiplier", "2", "--inspect", "head-blank", "--validate",
                              output="compact.json")["model_results"]
        report = result["head_blank"]
        self.assertEqual(report["failed"], [])
        self.assertEqual(report["unmeasured_jaw_samples"], 0)
        self.assertEqual(set(report["chin_silhouette"]), {"X", "-X"})
        vault = report["vault_outline"]
        self.assertEqual(vault["missing_views_deg"], [])
        self.assertEqual(vault["review_views_deg"], [])
        self.assertEqual(len(vault["views"]), 3)
        for view in vault["views"]:
            self.assertLess(view["peak_deg"][0], 5.5)
        self.assertEqual(result["function_generation"]["parameters"]["crown_follow"], .6)
        self.assertEqual(result["function_generation"]["parameters"]["face_height_scale"], .72)
        first = self.execute("sculpt", "compact.json", "head", "--strength", "鼻尖", ".25",
                             "--strength", "鼻梁", ".18", "--strength", "鼻翼", ".22",
                             "--strength", "眉弓", ".55", "--strength", "颧颊", ".45",
                             "--eye-gap", "6", "--eye-width", "4", "--eye-tip", "-1.4",
                             "--mouth-width", "1", "--mouth-corner", ".8", "--style", "stylized",
                             "--validate")
        edited = self.execute("sculpt", first["sculpt_id"], "--lower-face-height", "-2",
                              "--chin-width", "1", "--chin-length", "-.5", "--style", "stylized",
                              "--validate")
        for step in (first, edited):
            face = step["model_results"]
            self.assertTrue(face["reinstalled"])
            self.assertEqual(face["inspection_count"], 31)
            self.assertEqual(face["model_failed"], [])
            self.assertEqual(face["self_crossings"], 0)
            self.assertEqual(face["open_edges"], 0)
            self.assertTrue(face["chin_transition"]["measured"])
            self.assertEqual(face["chin_transition"]["central_retreat_mm"], 0)
        self.assertNotEqual(edited["sculpt_id"], first["sculpt_id"])
        self.assertEqual(self.execute("sculpt", edited["sculpt_id"], "--undo")["sculpt_id"], first["sculpt_id"])

    def test_workflow(self):
        samples = bundle / "runtime/studio/samples"
        generated = self.execute("generate", str(samples / "head.cpp"), "--params", str(samples / "head-base.json"),
                                 "--multiplier", "2", output="blank.json", summary=True)
        self.assertTrue(generated["model_results"]["function_generation"]["recipe_file"])
        first = self.execute("sculpt", "blank.json", "head", "--inspect", "head", summary=True)
        base = first["sculpt_id"]
        self.assertEqual(first["model_results"]["sculpt_id"], base)
        self.assertEqual(first["model_results"]["inspection_count"], 31)
        self.assertEqual(json.loads((self.root / first["full_result"]).read_bytes())["sculpt_id"], base)
        # Exercise the automatic (not requested) summary and the second envelope cut.
        self.execute("sculpt", base, "--recipe", output="head.json")
        head = json.loads((self.root / "head.json").read_bytes())
        def find_layers(node):
            if isinstance(node, dict) and "model_sculpt" in node:
                yield node["model_sculpt"]
            elif isinstance(node, (list, dict)):
                for child in (node.values() if isinstance(node, dict) else node):
                    yield from find_layers(child)
        layers, = find_layers(head)
        labels = ["region-" + str(i).zfill(33) for i in range(18)]
        for name in labels:
            layers.append(dict(layers[0], display_name=name, model_strength=.001))
        (self.root / "long.json").write_text(json.dumps(head))
        args = [flag for name in labels for flag in ("--query", name)]
        expanded = self.execute("sculpt", "long.json", "--list", "--inspect", "head", "--verbose", *args)
        self.assertTrue(expanded["model_results"]["truncated"])
        self.assertEqual(expanded["sculpt_id"], expanded["model_results"]["sculpt_id"])
        raw = json.loads((self.root / expanded["full_result"]).read_bytes())
        self.assertEqual(expanded["sculpt_id"], raw["sculpt_id"])
        smooth = self.execute("sculpt", base, "--smooth", "cheek+x", "5", ".1", "--inspect", "head")
        metrics = smooth["model_results"]
        self.assertGreater(metrics["curvature_comparison"]["window"]["samples"], 0)
        self.assertEqual(metrics["neighbor_new_exceedances"], 0)
        self.assertLess(metrics["silhouette_delta_mm"], .01)
        brush = self.execute("brush", base, "smooth", str(metrics["vertex_index"]), "5", ".1", "--max-move", ".35")
        self.assertEqual(brush["sculpt_id"], smooth["sculpt_id"])
        replay = self.execute("sculpt", smooth["sculpt_id"], "--mouth-corner", ".6", "--inspect", "head", "--validate")
        self.assertEqual(len(replay["model_results"]["replayed_strokes"]), 1)
        self.assertEqual(replay["parent_sculpt_id"], smooth["sculpt_id"])
        self.assertEqual(self.execute("sculpt", replay["sculpt_id"], "--undo")["sculpt_id"], smooth["sculpt_id"])
        self.assertEqual(replay["model_results"]["model_failed"], [])
        print("Head / automatic summary / brush / replay / undo OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=Path(__file__).resolve().parent)
    bundle = parser.parse_args().bundle.resolve()
    unittest.main(argv=[sys.argv[0]])
