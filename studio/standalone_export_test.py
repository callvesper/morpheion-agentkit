"""Real CLI delivery tests use fresh processes and no user scenes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runtime_paths import resolve
from standalone_export import command
from storage import ROOT, sha


class Export(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="export 验证 ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        binary = resolve()[0]
        self.env = dict(os.environ, BLENDER=str(binary), MORPHEION_AGENTKIT_ISOLATED="1",
                        MORPHEION_AGENTKIT_LOG="0", BLENDER_USER_CONFIG=temp.name,
                        BLENDER_USER_SCRIPTS=temp.name, TMPDIR=temp.name)

    def run_in_project(self, args, code=0):
        p = subprocess.run(args, env=self.env, cwd=self.base, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=180)
        self.assertEqual(p.returncode, code, p.stdout[-1200:] + p.stderr[-300:])
        return p.stdout

    def cli(self, *args, code=0):
        raw = self.run_in_project([sys.executable, "-I", "-B", ROOT / "runtime_paths.py",
                                   "export", *args], code)
        return json.loads(raw)

    def blender(self, expr, file=None):
        args = [self.env["BLENDER"], "-b", "--factory-startup", "-Y", "-t", "2", "--python-exit-code", "1"]
        if file:
            args.append(self.base / file)
        return self.run_in_project([*args, "--python-expr", "import bpy, os; " + expr])

    def test_permitted_intersections(self):
        def part(name, z0, z1, diameter):
            return dict(display_name=name, model_shape=dict(capped=True, segments=2, ring_points=12,
                        cross_sections=[[z, diameter, diameter] for z in (z0, z1)]))

        inputs = [part("Plate", 0, 10, 20), part("Pin", 7, 19, 8)]
        target = self.base / "result.blend"
        recipe = self.base / "joint.json"
        rule = dict(a="Pin", b="Plate")

        def save(*rules):
            doc = dict(model_parts=inputs)
            if rules:
                doc["allowed_intersections"] = rules
            recipe.write_text(json.dumps(doc))

        def validate(code):
            data = json.loads(self.run_in_project([sys.executable, "-I", "-B", ROOT / "runtime_paths.py",
                                                  "loft", recipe, "--validate", "--next"], code))
            return data, data["measurement_diagnosis"]["model_steps"][0]["model_rule"]

        save()
        blocked = self.cli(recipe, target, code=2)
        self.assertEqual(blocked["error_code"], "EXPORT_REVIEW_REQUIRED")
        self.assertFalse(target.exists())
        save(rule)
        allowed, advice = validate(0)
        self.assertEqual(advice, "shape_check")
        self.assertEqual(allowed["hints"], [])
        pair = allowed["between_parts"][0]
        count = pair["crossing_pairs"]
        self.assertGreater(count, 0)
        self.assertEqual(pair["intersection_rule"], rule)
        self.assertEqual(pair["intersection_status"], "allowed")
        self.assertEqual(len(pair["first_crossing_neighbors"]), 2)

        save(dict(rule, max_intersections=count - 1))
        capped, advice = validate(2)
        self.assertEqual(advice, "contact")
        self.assertEqual(capped["between_parts"][0]["intersection_status"], "exceeded")
        self.assertFalse(self.cli(recipe, target, code=2)["verified"])
        self.assertFalse(target.exists())

        inputs.append(part("Cover", 15, 24, 20))
        save(rule)
        outside = self.cli(recipe, target, code=2)
        self.assertEqual(len(outside["issues_found"]), 1)
        self.assertIn("Cover", outside["issues_found"][0])
        self.assertFalse(target.exists())
        inputs.pop()

        loop = [[x, y, 40, 2, 2] for x, y in ((-11, -11), (11, 11), (-11, 11), (11, -11))]
        inputs.append(dict(display_name="Loop", model_shape=dict(model_path=loop, width_direction=[0, 0, 1],
                           ring_points=12, segments=6, capped=True)))
        save(rule)
        bad, advice = validate(2)
        self.assertEqual(advice, "self_contact")
        self.assertGreater(bad["model_parts"]["Loop"]["self_intersections"], 0)
        inputs.pop()

        save(dict(rule, max_intersections=count))
        saved = self.cli(recipe, target, "--verify")
        self.assertTrue(saved["verified"])
        self.assertEqual(saved["cold_processes"], 2)
        self.assertEqual(saved["between_parts"][0]["crossing_pairs"], count)
        self.assertEqual(saved["sha256"], sha(target))
        self.blender("""
import json
rules = json.loads(bpy.context.scene["morpheion_allowed_intersections"])
assert rules == json.load(open("joint.json"))["allowed_intersections"]
assert set(o["部件"] for o in bpy.context.scene.objects if o.type == "MESH") == {"Plate", "Pin"}
""", target)

    def test_loft(self):
        recipe = ROOT / "samples/knob.json"
        result = self.cli(recipe, "旋钮.blend", "--verify")
        self.assertTrue(result["verified"])
        self.assertEqual(result["source_sha256"], sha(recipe))
        self.assertEqual(result["sha256"], sha(self.base / "旋钮.blend"))
        info = result["readback"]
        self.assertEqual((info["uv_layers"], info["embedded_recipes"]), (1, 1))
        self.assertAlmostEqual(info["dimensions_mm"][2], 34, places=4)
        # Open directly, independently of both exporter passes and the machine-readable report.
        log = self.blender("""
import json
scene = bpy.context.scene
o, = (o for o in scene.objects if o.type == 'MESH')
assert len(o.data.uv_layers) == 1 and len(o.data.materials) == 1
assert json.loads(o['放样配方'])['ring_points'] == 48
assert abs(o.dimensions.z * scene.unit_settings.scale_length * 1000 - 34) < .0001
print('EXPORT_OK')
""", "旋钮.blend")
        self.assertIn("EXPORT_OK", log)
        self.assertNotIn("Library file, loading empty scene", log)
        again = self.cli("旋钮.blend", "another.blend")
        self.assertEqual(again["source_sha256"], result["sha256"])
        self.assertEqual(again["readback"], info)
        self.assertEqual(again["worker_starts"], 0)

    def test_mm_rig(self):
        self.blender("""
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.unit_settings.system = 'METRIC'
s.unit_settings.scale_length = .001
bpy.ops.mesh.primitive_cube_add(size=12)
o = bpy.context.object
o.scale.z = 3
o['fixture'] = 'test'
o.data.attributes.new('mass', 'FLOAT', 'POINT').data[0].value = .25
o.vertex_groups.new(name='Root').add([0,2,4], .5, 'REPLACE')
o.shape_key_add(name='Basis')
key = o.shape_key_add(name='Variant')
key.data[0].co.x += .5
key.value = .5
bpy.ops.object.armature_add(enter_editmode=True)
rig = bpy.context.object
first = rig.data.edit_bones[0]
first.name = 'Root'
next_bone = rig.data.edit_bones.new('Child')
next_bone.head = first.tail
next_bone.tail = (0,0,2)
next_bone.parent = first
bpy.ops.object.mode_set(mode='OBJECT')
o.modifiers.new('Armature', 'ARMATURE').object = rig
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath('fixture.blend'))
""")
        result = self.cli("fixture.blend", "output.blend")
        info = result["readback"]
        self.assertEqual((info["modifiers"], info["shape_keys"], info["armature_count"]), (1, 2, 1))
        self.assertAlmostEqual(info["dimensions_mm"][2], 36, places=4)
        self.blender("""
o, = (o for o in bpy.context.scene.objects if o.type == 'MESH')
assert o.modifiers[0].object.data.bones['Child'].parent.name == 'Root'
assert o.vertex_groups['Root'].weight(0) == .5
assert o['fixture'] == 'test' and o.data.attributes['mass'].data[0].value == .25
assert o.data.shape_keys.key_blocks['Variant'].value == .5
""", "output.blend")

    def test_no_overwrite(self):
        src = self.base / "dummy.blend"
        src.write_bytes(b"not a blend")
        self.cli(src, src, code=1)
        self.assertEqual(src.read_bytes(), b"not a blend")
        target = self.base / "new.blend"
        self.cli(src, target, code=1)
        self.assertFalse(target.exists())

        def mismatch(folder, path, phase):
            if phase == "save":
                (folder / "project.blend").write_bytes(b"candidate")
            return {"uv_layers": int(phase == "save")}, {"issues": []}

        with patch("standalone_export._native", side_effect=mismatch):
            with self.assertRaisesRegex(ValueError, "uv_layers"):
                command([str(src), str(target)])
        self.assertFalse(target.exists())

    def test_external(self):
        self.blender("""
bpy.data.images.new('missing', width=2, height=2)
img = bpy.data.images['missing']
img.use_fake_user = True
img.source = 'FILE'
img.filepath = '//missing.png'
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath('external.blend'))
""")
        failure = self.cli("external.blend", "bad.blend", code=1)
        self.assertIn("missing.png", failure["error_message"])
        self.assertFalse((self.base / "bad.blend").exists())


if __name__ == "__main__":
    unittest.main()
