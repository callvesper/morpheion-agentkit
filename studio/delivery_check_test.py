"""Cold-open real Blender files through the public CLI. No existing scenes or profiles needed."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from delivery_check import read_spec
from runtime_paths import resolve

ROOT = Path(__file__).resolve().parent
FIXTURE = '''
import bpy, math, sys
from pathlib import Path
folder = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = .001
def save(name):
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / (name + ".blend")), copy=True)

bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=10, depth=18, location=(50,-30,100))
ob = bpy.context.object
ob.name = "测试件"
ob.scale.z = 2
ob.rotation_euler.z = math.pi / 2
save("round")
ob.scale *= .001
save("too_small")
ob.scale = (1, 1, 2)
scene.unit_settings.system = "NONE"
save("unitless")
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = .001
mod = ob.modifiers.new("test", "ARRAY")
mod.count = 2
mod.use_relative_offset = False
mod.use_constant_offset = True
mod.constant_offset_displace = (30,0,0)
save("array")
ob.modifiers.remove(mod)
bpy.ops.mesh.primitive_plane_add()
bpy.context.object.name = "sheet"
save("multi")
img = bpy.data.images.new("external image", width=2, height=2)
img.use_fake_user = True
img.filepath_raw = "//absent.png"
img.source = "FILE"
save("external")
'''


class DeliverySpec(unittest.TestCase):
    def test_invalid(self):
        for raw in ('{}', '{"unit":"mm"}', '{"unit":"mm","geometry":{"boundary_edges":false}}',
                    '{"unit":"mm","geometry":{"bad":0}}', '{"unit":"mm","unit":"mm","geometry":{}}',
                    '{"unit":"mm","dimensions":{"height":{"target":36,"tolerance":NaN}}}',
                    '{"unit":"mm","dimensions":{"height":{"target":36,"tolerance":36}}}',
                    '{"unit":"mm","dimensions":{"base_diameter":{"target":20,"tolerance":0.1}}}'):
            with self.subTest(spec=raw), self.assertRaises(ValueError):
                read_spec(raw)


class DeliveryFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="delivery test ")
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        blender = resolve()[0]
        cls.env = dict(os.environ, BLENDER=blender, MORPHEION_AGENTKIT_LOG="0",
                       BLENDER_USER_CONFIG=temp.name, BLENDER_USER_SCRIPTS=temp.name)
        script = cls.folder / "fixtures.py"
        script.write_text(FIXTURE, encoding="utf-8")
        subprocess.run([blender, "--factory-startup", "-b", "-Y", "-t", "4", "--python-exit-code", "1",
                        "-P", str(script), "--", temp.name], check=True, env=cls.env, cwd=temp.name,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)

    def cli(self, *args, rc=0):
        result = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", ROOT / "runtime_paths.py",
                                 "inspect", "--delivery", *args], cwd=self.folder, env=self.env,
                                capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(result.returncode, rc, (result.stdout[-700:], result.stderr[-300:]))
        def ascii_keys(pairs):
            self.assertTrue(all(key.isascii() and not key.startswith("__utf8_") for key, _ in pairs))
            return dict(pairs)
        return json.loads(result.stdout, object_pairs_hook=ascii_keys)

    def inspect(self, name, rc=0, **changes):
        spec = self.cli("--example")
        spec["dimensions"]["height"]["target"] = 36
        # No ring vertices inside this slab. Both ends must be cut against triangles.
        spec["dimensions"]["base_diameter"]["z_mm"] = [8, 20]
        spec.update(changes)
        path = self.folder / "spec.json"
        path.write_text(json.dumps(spec), encoding="utf-8")
        obj = self.folder / (name + ".blend")
        sha = hashlib.sha256(obj.read_bytes()).hexdigest()
        out = self.cli(obj, "--spec", path, rc=rc)
        self.assertEqual(sha, out["model_sha256"])
        self.assertEqual(sha, hashlib.sha256(obj.read_bytes()).hexdigest())
        self.assertEqual(out["passed"], rc == 0)
        return out

    def test_world_units(self):
        out = self.inspect("round")
        self.assertAlmostEqual(out["dimensions"]["height"]["actual_mm"], 36, places=4)
        self.assertAlmostEqual(out["dimensions"]["base_diameter"]["actual_mm"], 20, places=4)
        self.assertAlmostEqual(out["world_bounds_mm"][0][2], 82, places=4)
        tiny = self.inspect("too_small", 2)
        self.assertAlmostEqual(tiny["dimensions"]["height"]["actual_mm"], .036, places=4)
        self.assertIn("MISSING_BAND:base_diameter", tiny["issues"])
        self.assertIn("PHYSICAL_UNITS_UNDEFINED", self.inspect("unitless", 2)["issues"])

    def test_evaluated(self):
        dims = {key: {"target": value, "tolerance": .01}
                for key, value in (("width", 20), ("depth", 50), ("height", 36))}
        self.inspect("array", dimensions=dims)
        self.assertIn("DIMENSION_OUT_OF_TOLERANCE:base_diameter", self.inspect("array", 2)["issues"])

    def test_scope(self):
        self.assertIn("AMBIGUOUS_OBJECT", self.inspect("multi", 2)["issues"])
        self.assertIn("MESH_NOT_FOUND", self.inspect("multi", 2, object="missing")["issues"])
        self.inspect("multi", object="测试件")
        sheet = self.inspect("multi", 2, object="sheet", dimensions={}, geometry={"boundary_edges": 0})
        self.assertEqual(sheet["geometry"]["boundary_edges"], 4)
        self.assertIn("EXTERNAL_DEPENDENCY", self.inspect("external", 2, object="测试件")["issues"])

    def test_invalid_file(self):
        path = self.folder / "invalid.blend"
        path.write_bytes(b"not a Blender file")
        spec = self.folder / "spec.json"
        spec.write_text(json.dumps(self.cli("--example")), encoding="utf-8")
        self.assertIn("error_message", self.cli(path, "--spec", spec, rc=1))


if __name__ == "__main__":
    unittest.main()
