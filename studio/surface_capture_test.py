"""Native fixture covering object selection, units, evaluated topology and read-only access."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from runtime_paths import resolve
from storage import sha
from surface_capture import read

FIXTURE = """
from pathlib import Path
import sys
import bpy
folder = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = .01
scene.frame_set(7)

def add(name, data):
    ob = bpy.data.objects.new(name, data)
    scene.collection.objects.link(ob)
    return ob

mesh = bpy.data.meshes.new('sheet')
mesh.from_pydata([(0,0,0),(1,0,0),(1,1,0),(0,1,0)], [], [(0,1,2),(2,3,0)])
for i in range(2):
    mesh.materials.append(bpy.data.materials.new(str(i)))
    mesh.polygons[i].material_index = i
main = add('双片 Mesh', mesh)
main.scale.x = -2
main.location = (6,4,-1)
array = main.modifiers.new('two copies', 'ARRAY')
array.use_relative_offset = False
array.use_constant_offset = True
array.constant_offset_displace = (0,3,0)
array.count = 2
add('other', mesh)
keyed = add('keyed', mesh.copy())
keyed.shape_key_add(name='Basis')
smile = keyed.shape_key_add(name='offset')
smile.data[1].co.z = .2
smile.value = .5
keyed.data.vertices[0].co.z = .3
keyed.data.update()
add('flat', mesh).scale.x = 0
add('empty', None)
add('disabled', mesh).hide_viewport = True
add('no faces', bpy.data.meshes.new('absent'))
bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'multi.blend'), copy=True)
scene.unit_settings.system = 'NONE'
bpy.ops.wm.save_as_mainfile(filepath=str(folder / 'unitless.blend'), copy=True)
"""


class SurfaceCapture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="surface 测试 ")
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.model = cls.folder / "multi.blend"
        blender = resolve()[0]
        env = patch.dict(os.environ, BLENDER=blender, BLENDER_USER_CONFIG=tmp.name,
                         BLENDER_USER_SCRIPTS=tmp.name, HOME=tmp.name, DISPLAY="")
        env.start()
        cls.addClassCleanup(env.stop)
        script = cls.folder / "fixture.py"
        script.write_text(FIXTURE, encoding="utf-8")
        proc = subprocess.run([blender, "--factory-startup", "-b", "--disable-autoexec",
                               "--python-exit-code", "1", "-P", str(script), "--", tmp.name],
                              cwd=tmp.name, capture_output=True, timeout=60)
        if proc.returncode:
            raise AssertionError((proc.stdout + proc.stderr)[-1200:])

    def test_evaluated_surface(self):
        before = sha(self.model)
        p, f, meta = read(str(self.model), "双片 Mesh")
        self.assertEqual(sha(self.model), before)
        self.assertEqual(meta["model_sha256"], before)
        self.assertEqual(meta["object_name"], "双片 Mesh")
        self.assertEqual(meta["frame"], 7)
        self.assertTrue(meta["cold_open"])
        self.assertEqual(meta["warnings"], [])
        self.assertAlmostEqual(meta["mm_per_blender_unit"], 10, places=5)
        self.assertEqual(p.dtype, np.float64)
        self.assertEqual(f.dtype, np.int32)
        # Two materials share vertices. The evaluated array modifier creates one more copy.
        self.assertEqual((p.shape, f.shape), ((8, 3), (4, 3)))
        np.testing.assert_allclose(p[:4], [[60,40,-10], [40,40,-10], [40,50,-10], [60,50,-10]])
        np.testing.assert_allclose(p[4:], p[:4] + [0,30,0])
        a, b, c = p[f].transpose(1,0,2)
        self.assertTrue(np.all(np.cross(b-a,c-a)[:,2] > 0))
        np.testing.assert_array_equal(np.sort(f[:2]), [[0,1,2],[0,2,3]])

    def test_shape_keys_override_direct_edits(self):
        p, _, meta = read(self.model, "keyed")
        self.assertEqual(meta["shape_key_count"], 2)
        self.assertAlmostEqual(meta["mesh_basis_delta_mm"], 3., places=5)
        self.assertIn("基础形态键", str(meta["warnings"]))
        np.testing.assert_allclose(p[:2, 2], [0, 1], atol=1e-5)

    def test_surface_followup_uses_blend(self):
        from cli import main
        from interface import dispatch
        row, code = dispatch(["surface-scan", str(self.model), "--object", "keyed", "--next"], main)
        self.assertEqual(code, 2)
        self.assertIn("基础形态键", str(row["提示"]))
        self.assertEqual(row["实测诊断"]["首选工具"], "surface-scan")
        self.assertIn(".blend", row["实测诊断"]["建议"])

    def test_missing_units(self):
        p, f, meta = read(self.folder / "unitless.blend", "other")
        self.assertEqual((len(p), len(f)), (4, 2))
        self.assertTrue(meta["assumed_unit_scale"])
        self.assertIn("未声明物理单位", meta["warnings"][0])
        np.testing.assert_allclose(p[-1], [0, meta["mm_per_blender_unit"], 0])

    def test_reject_invalid(self):
        for name in (None, "", "  ", "absent", "empty", "flat", "no faces"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                read(self.model, name)
        # A disabled dependency graph entry can hand back the original object.
        with self.assertRaisesRegex(ValueError, "视口开关"):
            read(self.model, "disabled")
        with self.assertRaisesRegex(ValueError, "inspect --delivery"):
            read(self.model, "wrong mesh")
        for path in ("fixture.py", "missing.blend"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                read(self.folder / path, "other")
        if os.name != "nt":
            link = self.folder / "link.blend"
            link.symlink_to(self.model)
            with self.assertRaises(ValueError):
                read(link, "other")
