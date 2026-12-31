"""Real Blender fixtures for preview-only geometry capture, no GPU or display."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from fast_capture import capture
from runtime_paths import resolve
from storage import ROOT

FIXTURE = '''
from pathlib import Path
import sys
import bpy
sys.path.insert(0, sys.argv[-2])
from fast_capture import collect

folder = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = .01
scene.frame_set(7)
def save(name):
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / (name + ".blend")), copy=True)

def plane(name, collection):
    data = bpy.data.meshes.new(name)
    data.from_pydata([(x, y, 0) for x in (0,1,3,4) for y in (0,1)] + [(999,999,0)],
                     [], [(0,2,3,1), (4,6,7,5)])
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    return obj

hidden = plane("hidden", scene.collection)
hidden.hide_render = True
other = bpy.data.collections.new("nested")
scene.collection.children.link(other)
other.hide_render = True
plane("excluded", other)
bpy.ops.object.add(type="EMPTY")
bpy.ops.object.add(type="MESH")
save("none")
ob = plane("样件", scene.collection)
ob.scale.x = -2
ob.location = (6,4,-1)
array = ob.modifiers.new("two copies", "ARRAY")
array.count = 2
array.use_relative_offset = False
array.use_constant_offset = True
array.constant_offset_displace = (0,3,0)
for i in range(2):
    mat = bpy.data.materials.new("tint")
    mat.use_nodes = True
    mat.diffuse_color = (0,0,1,1)
    tree = mat.node_tree
    base = tree.nodes.get("Principled BSDF").inputs["Base Color"]
    base.default_value = (1,0,0,1)
    if i:
        tree.links.new(tree.nodes.new("ShaderNodeRGB").outputs[0], base)
    ob.data.materials.append(mat)
    ob.data.polygons[i].material_index = i
save("two planes")
second = bpy.data.scenes.new("other scene")
piece = plane("second", second.collection)
curve = bpy.data.curves.new("trim", "CURVE")
curve.dimensions = "3D"
curve.bevel_depth = .01
spline = curve.splines.new("POLY")
spline.points.add(1)
spline.points[1].co = (0,0,1,1)
trim = bpy.data.objects.new("trim", curve)
second.collection.objects.link(trim)
for _ in range(2):
    assert collect(second, [ob, piece])[1]["object_count"] == 1
    assert collect(second, [piece, trim])[1]["object_count"] == 2
    assert collect(scene, [ob])[1]["object_count"] == 1
    assert bpy.context.scene == scene
'''


class GeometryCapture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="preview 测试 ")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.model = cls.folder / "two planes.blend"
        blender = resolve()[0]
        env = patch.dict(os.environ, BLENDER=blender, BLENDER_USER_CONFIG=tmp.name,
                         BLENDER_USER_SCRIPTS=tmp.name, HOME=tmp.name, DISPLAY="")
        env.start()
        cls.addClassCleanup(env.stop)
        script = cls.folder / "fixture.py"
        script.write_text(FIXTURE, encoding="utf-8")
        proc = subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec",
                               "--python-exit-code", "1", "-P", str(script), "--", str(ROOT), tmp.name],
                              cwd=tmp.name, capture_output=True, timeout=60)
        if proc.returncode:
            raise AssertionError((proc.stdout + proc.stderr)[-1200:])

    def test_evaluated_world_coordinates_and_materials(self):
        before = self.model.read_bytes()
        meshes, meta = capture(self.model)
        self.assertEqual(before, self.model.read_bytes())
        self.assertEqual(meta["model_sha256"], hashlib.sha256(before).hexdigest())
        self.assertEqual(meta["object_count"], 1)
        self.assertEqual(meta["triangle_count"], 8)
        self.assertEqual(meta["frame"], 7)
        self.assertAlmostEqual(meta["mm_per_blender_unit"], 10, places=5)
        self.assertTrue(meta["cold_open"])
        self.assertEqual(len(meshes), 2)
        for (v, f, rgb), color, x in zip(meshes, [(1,0,0), (0,0,1)], [40,-20]):
            np.testing.assert_allclose(rgb, color)
            np.testing.assert_allclose(v.min(axis=0), (x,40,-10))
            np.testing.assert_allclose(v.max(axis=0), (x+20,80,-10))
            p, q, r = v[f].transpose(1,0,2)
            self.assertTrue(np.all(np.cross(q-p,r-p)[:,2] > 0))

    def test_empty_and_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "No render-visible"):
            capture(self.folder / "none.blend")
        for name in ("fixture.py", "absent.blend"):
            with self.assertRaises(ValueError):
                capture(self.folder / name)
        bad = self.folder / "bad.blend"
        bad.write_bytes(b"not a blend")
        with self.assertRaises(ValueError):
            capture(bad)
        if os.name != "nt":
            link = self.folder / "link.blend"
            link.symlink_to(self.model)
            with self.assertRaises(ValueError):
                capture(link)
