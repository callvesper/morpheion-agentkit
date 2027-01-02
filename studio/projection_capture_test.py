"""Synthetic Blender scene and analytic checks for the independent measurement camera."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import projection_capture as projection
from runtime_paths import resolve
from storage import sha


FIXTURE = """
import bpy
import sys
from pathlib import Path

folder = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = .01

def add(name, data):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj

origin = add("Origin", None)
origin.location = (2, 3, 4)

def panel(name, coords, slot, color):
    data = bpy.data.meshes.new(name)
    data.from_pydata(coords, [], [list(range(len(coords)))])
    obj = add(name, data)
    obj.parent = origin
    for i in range(slot+1):
        m = bpy.data.materials.new(name+str(i))
        data.materials.append(m)
    data.polygons[0].material_index = slot
    m.diffuse_color = (*color, 1.)
    return obj

box = [(-.8,.2,-.8),(.8,.2,-.8),(.8,.2,.8),(-.8,.2,.8)]
back = panel("Back", box, 0, (1., 0., 0.))
ignored = panel("Unnamed occluder", box, 0, (1., 1., 0.))
ignored.location.y = -2
disabled = panel("Disabled", box, 0, (1., 1., 0.))
disabled.hide_viewport = True
side = panel("Side", [(.5,-.4,.1),(.5,.4,.1),(.5,.4,.4),(.5,-.4,.4)], 0, (0.,0.,1.))
# Concave loop mirrored in world space. A fan from vertex 0 would fill the notch.
outline = [(3,-3),(3,-1),(-1,-1),(-1,3),(-3,3),(-3,-3)]
front = panel("前片 A", [(-x/10,0,z/10) for x,z in outline], 1, (0.,1.,0.))
front.scale.x = -1
front.shape_key_add(name="Basis")
key = front.shape_key_add(name="Shift")
for point in key.data:
    point.co.y = -.4
key.value = 0
key.keyframe_insert("value",frame=1)
key.value = .5
key.keyframe_insert("value",frame=11)
copies = front.modifiers.new("two pieces", "ARRAY")
copies.use_relative_offset = False
copies.use_constant_offset = True
copies.constant_offset_displace = (0,0,.8)
copies.count = 2
scene.frame_set(11)
text = bpy.data.texts.new("must_not_run.py")
text.write("from pathlib import Path\\nPath(" + repr(str(folder / "executed")) + ").touch()")
text.use_module = True
bpy.ops.wm.save_as_mainfile(filepath=str(folder/"sample.blend"))
"""

VIEW = dict(size=[25, 25], center_mm=[20., 30., 40.], mm_per_px=1., yaw_deg=0., ss=1)


@unittest.skipUnless(sys.platform.startswith("linux"), "quickview native kernel")
class ProjectionCapture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="projection check ")
        cls.addClassCleanup(tmp.cleanup)
        folder = cls.folder = Path(tmp.name)
        cls.model = folder / "sample.blend"
        cls.work = folder / "测量"
        script = folder / "fixture.py"
        script.write_text(FIXTURE, encoding="utf-8")
        env = dict(os.environ, HOME=tmp.name, BLENDER_USER_CONFIG=tmp.name, BLENDER_USER_SCRIPTS=tmp.name,
                   XDG_CACHE_HOME=tmp.name, XDG_CONFIG_HOME=tmp.name, TMPDIR=tmp.name)
        proc = subprocess.run([resolve()[0], "--factory-startup", "-b", "--disable-autoexec",
                               "--python-exit-code", "1", "-P", str(script), "--", tmp.name],
                              cwd=tmp.name, env=env, capture_output=True, timeout=60)
        if proc.returncode:
            raise AssertionError((proc.stdout + proc.stderr)[-1200:])

    def test_visible_first_hit_and_saved_frame(self):
        checksum = sha(self.model)
        names = ["Back", "前片 A", "Side"]
        views = [VIEW, dict(VIEW, yaw_deg=90.), dict(VIEW, yaw_deg=180.), dict(VIEW, ss=4)]
        front, side, back, fine = projection.capture(self.model, names, views, self.work)
        self.assertEqual(checksum, sha(self.model))
        self.assertFalse((self.folder / "executed").exists())
        self.assertFalse(list(self.work.iterdir()))
        self.assertEqual(len({row["meta"]["pid"] for row in (front, side, back, fine)}), 1)
        self.assertEqual(front["meta"]["frame"], 11)
        self.assertEqual(front["meta"]["model_sha256"], checksum)
        self.assertAlmostEqual(front["meta"]["mm_per_blender_unit"], 10., places=5)
        self.assertEqual(front["meta"]["triangles"], 12)
        self.assertEqual(front["ids"].dtype, np.int32)
        self.assertEqual(front["material"].dtype, np.int32)
        self.assertEqual(front["rgb"].dtype, np.uint8)
        self.assertEqual(front["rgb"].shape, (25, 25, 3))
        for channel in ("ids", "depth", "material"):
            np.testing.assert_array_equal(front[channel], fine[channel])
        self.assertGreater(np.count_nonzero(front["rgb"] != fine["rgb"]), 0)
        self.assertEqual(front["ids"][0, 0], -1)
        self.assertEqual(front["material"][0, 0], -1)
        self.assertEqual(front["depth"][0, 0], -np.inf)
        # The hidden corner of the L, the moving L itself, and its second copy.
        for y, x, idx, d in [(12,12,0,-2.), (12,10,1,2.), (14,14,1,2.), (2,10,1,2.)]:
            self.assertEqual(front["ids"][y,x], idx)
            self.assertEqual(front["material"][y,x], idx)
            self.assertAlmostEqual(front["depth"][y,x], d, places=4)
            self.assertEqual(front["rgb"][y,x].argmax(), idx)
        self.assertEqual(side["ids"][10, 12], 2)
        self.assertAlmostEqual(side["depth"][10, 12], 5., places=4)
        self.assertEqual(back["ids"][12, 14], 0)
        self.assertAlmostEqual(back["depth"][12, 14], 2., places=4)

    def test_invalid_mesh_is_not_silently_ignored(self):
        for name in ("Disabled", "Origin", "Absent"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                projection.capture(self.model, ["Back", name], [VIEW], self.work)


class Camera(unittest.TestCase):
    def test_invalid_input_fails_before_opening(self):
        for names, views in (([], [VIEW]), (["A", "A"], [VIEW]), (["  "], [VIEW]), (["A"], [])):
            with self.assertRaises(ValueError):
                projection.capture(None, names, views, None)
        for values in (dict(size=[0, 1]), dict(size=[2, True]), dict(center_mm=[0, 1]),
                       dict(yaw_deg=np.nan), dict(ss=True), dict(ss=3), dict(mm_per_px=0)):
            with self.subTest(change=values), self.assertRaises(ValueError):
                projection.capture(None, ["A"], [dict(VIEW, **values)], None)

    @unittest.skipUnless(sys.platform.startswith("linux"), "quickview native kernel")
    def test_even_grid_tiling_winding_and_scale(self):
        # Analytic depth 2*x + z + 4. The duplicate is exactly coplanar and reversed.
        p = np.array([[x, -(2*x+z+4), z] for x,z in [(-20,-20), (20,-20), (20,20), (-20,20)]])
        f = np.array([[0,1,2], [2,3,0], [2,1,0], [0,3,2]], np.int32)
        mesh = (p, f, np.array([1,1,2,2]), np.array([4,4,3,3]), np.full((4,3), 120.), {})
        view = dict(VIEW, size=[12, 10], center_mm=[1., 3., -2.], mm_per_px=.5, ss=2)
        normal = projection._project(mesh, view)
        with patch.object(projection, "TILE", 8):
            tiled = projection._project(mesh, view)
        for channel in ("ids", "depth", "material", "rgb"):
            np.testing.assert_array_equal(tiled[channel], normal[channel])
        j, i = np.mgrid[:10,:12]
        expected = 2*(1.+(i-5.5)*.5) + (-2.+(4.5-j)*.5) + 4. + 3.
        np.testing.assert_allclose(normal["depth"], expected, atol=1.e-6)
        self.assertTrue((normal["ids"] == 1).all())
        self.assertTrue((normal["material"] == 4).all())


if __name__ == "__main__":
    unittest.main()
