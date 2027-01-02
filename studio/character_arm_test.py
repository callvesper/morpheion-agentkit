"""Shoulder-arm sections to a rigged two-bone sleeve, with a cold-open readback."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

from character_arm import arm_piece, volume
from character_body import solve
from character_body_test import silhouette
from morpheion_core.sections import solid
from runtime_paths import resolve

THETA, PHI = -0.55, 0.8
POSES = ({"Upper": 0.0, "Forearm": 0.0}, {"Upper": THETA, "Forearm": 0.0},
         {"Upper": 0.0, "Forearm": PHI}, {"Upper": THETA / 2, "Forearm": PHI / 2},
         {"Upper": 0.0, "Forearm": 0.0})

CREATE = r'''
import bpy, json, os
from mathutils import Vector, Quaternion
D = json.load(open(os.environ["ARM_INPUT"]))
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.unit_settings.system = 'METRIC'
s.unit_settings.scale_length = .001
a = bpy.data.armatures.new("Arm")
r = bpy.data.objects.new("Rig", a)
s.collection.objects.link(r)
bpy.context.view_layer.objects.active = r
r.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
u = a.edit_bones.new("Upper"); u.head = D["joints"]["shoulder"]; u.tail = D["joints"]["elbow"]
f = a.edit_bones.new("Forearm"); f.head = D["joints"]["elbow"]; f.tail = D["joints"]["wrist"]; f.parent = u
bpy.ops.object.mode_set(mode="OBJECT")
m = bpy.data.meshes.new("ArmMesh"); m.from_pydata(D["v"], [], D["f"]); m.update()
o = bpy.data.objects.new("Arm", m); s.collection.objects.link(o)
g = {}
for i, w in enumerate(D["upper"]): g.setdefault(round(w, 9), []).append(i)
up = o.vertex_groups.new(name="Upper"); lo = o.vertex_groups.new(name="Forearm")
for w, ids in g.items():
    if w: up.add(ids, w, "REPLACE")
    if w < 1: lo.add(ids, 1 - w, "REPLACE")
mod = o.modifiers.new("Skin", "ARMATURE"); mod.object = r
for name in ("Upper", "Forearm"):
    r.pose.bones[name].rotation_mode = "QUATERNION"
for frame, angles in enumerate(D["poses"], 1):
    for name, angle in angles.items():
        pb = r.pose.bones[name]
        m3 = a.bones[name].matrix_local.to_3x3()
        pb.rotation_quaternion = Quaternion((m3.transposed() @ Vector((0, 1, 0))).normalized(), angle)
        pb.keyframe_insert("rotation_quaternion", frame=frame)
s.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=os.environ["ARM_BLEND"])
'''

COLD = r'''
import bpy, os, json
import numpy as np
from mathutils.bvhtree import BVHTree
s = bpy.context.scene
o = bpy.data.objects["Arm"]; r = bpy.data.objects["Rig"]
out = {}
overlaps = []
scale = 1000 * s.unit_settings.scale_length
for frame in (1, 2, 3, 4, 5):
    s.frame_set(frame)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    e = o.evaluated_get(dg); me = e.to_mesh()
    p = np.empty(len(me.vertices) * 3, dtype=np.float64)
    me.vertices.foreach_get("co", p)
    out[f"f{frame}"] = p.reshape(-1, 3) * scale
    faces = [tuple(face.vertices) for face in me.polygons]
    if frame == 1:
        out['triangles'] = np.asarray(faces)
    tree = BVHTree.FromPolygons((.001*out[f"f{frame}"]).tolist(), faces, all_triangles=True)
    overlaps.append(sum(i < j and set(faces[i]).isdisjoint(faces[j]) for i,j in tree.overlap(tree)))
    e.to_mesh_clear()
np.savez(os.environ["ARM_READ"], **out)
json.dump(dict(bones=[b.name for b in r.data.bones], vertices=len(o.data.vertices), overlaps=overlaps,
               groups=sorted(g.name for g in o.vertex_groups),
               modifiers=[m.type for m in o.modifiers]), open(os.environ["ARM_META"], "w"))
'''


def cold_run(front, side):
    recipe, _ = solve(front, side, 1650.0)
    arm = arm_piece(recipe)
    with tempfile.TemporaryDirectory(prefix="arm rig ") as tmp:
        folder = Path(tmp)
        (folder / "arm.json").write_text(json.dumps(dict(
            v=arm["v"].tolist(), f=arm["f"].tolist(), upper=arm["upper"].tolist(),
            joints=arm["joints"], poses=POSES)))
        (folder / "create.py").write_text(CREATE)
        (folder / "cold.py").write_text(COLD)
        env = dict(os.environ, BLENDER_USER_CONFIG=tmp, BLENDER_USER_SCRIPTS=tmp, TMPDIR=tmp,
                   MORPHEION_AGENTKIT_ISOLATED="1", MORPHEION_AGENTKIT_LOG="0",
                   ARM_INPUT=str(folder / "arm.json"), ARM_BLEND=str(folder / "arm.blend"),
                   ARM_READ=str(folder / "read.npz"), ARM_META=str(folder / "meta.json"))
        binary = resolve()[0]
        for argv in ([binary, "-b", "--factory-startup", "-Y", "-t", "2", "--python-exit-code", "1",
                      "--python", str(folder / "create.py")],
                     [binary, "-b", "--factory-startup", "-Y", "-t", "2", "--python-exit-code", "1",
                      str(folder / "arm.blend"), "--python", str(folder / "cold.py")]):
            p = subprocess.run(argv, env=env, capture_output=True, encoding="utf-8",
                               errors="replace", timeout=180)
            if p.returncode:
                raise AssertionError(p.stdout[-1500:] + p.stderr[-500:])
        with np.load(folder / "read.npz", allow_pickle=False) as data:
            frames = {key: data[key] for key in data.files}
        meta = json.loads((folder / "meta.json").read_text())
    return dict(arm=arm, recipe=recipe, frames=frames, meta=meta)


def centre(points, arm, row):
    return points[row * arm["rings"]:(row + 1) * arm["rings"]].mean(0)


class ArmSections(unittest.TestCase):
    def test_front_side_and_missing_side_build_closed_sleeves(self):
        front = silhouette(35.0)
        for label, side in (("front+side", silhouette(35.0, side=True)), ("missing", None)):
            with self.subTest(route=label):
                recipe, _ = solve(front, side, 1650.0)
                arm = arm_piece(recipe)
                self.assertEqual(np.asarray(recipe["arm"]).shape, (17, 3))
                self.assertTrue(np.isfinite(recipe["arm"]).all())
                np.testing.assert_allclose(arm["path"][0, 3:], recipe["arm"][0][1:], atol=1e-9, rtol=0)
                np.testing.assert_allclose(arm["path"][-1, 3:], recipe["arm"][-1][1:], atol=1e-9, rtol=0)
                self.assertEqual("shoulder_profile" in recipe, side is not None)
                self.assertEqual(len(arm["v"]), arm["rings"] * len(arm["path"]) + 2)
                directed = {(int(a), int(b)) for tri in arm["f"]
                            for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0]))}
                self.assertEqual(len(directed), 3 * len(arm["f"]))
                self.assertTrue(all((b, a) in directed for a, b in directed))
                self.assertGreater(volume(arm["v"], arm["f"]), 0.0)
                self.assertTrue((arm["upper"] >= 0.0).all() and (arm["upper"] <= 1.0).all())
                self.assertAlmostEqual(arm["upper"][arm["elbow"] * arm["rings"]], 0.5)
                self.assertTrue((arm["upper"] == 1.0).any() and (arm["upper"] == 0.0).any())


class ColdArm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        front = silhouette(35.0)
        cls.runs = {label: cold_run(front, side) for label, side in
                    (("front+side", silhouette(35.0, side=True)), ("missing", None))}

    def test_raise_moves_the_arm_and_keeps_volume(self):
        for label, run in self.runs.items():
            with self.subTest(route=label):
                arm, frames, meta = run["arm"], run["frames"], run["meta"]
                self.assertEqual((meta["bones"], meta["groups"], meta["modifiers"], meta["vertices"]),
                                 (["Upper", "Forearm"], ["Forearm", "Upper"], ["ARMATURE"], len(arm["v"])))
                rest, raised = frames["f1"], frames["f2"]
                rows = len(arm["path"])
                np.testing.assert_allclose(centre(rest, arm, 0), arm["joints"]["shoulder"], atol=1e-3, rtol=0)
                np.testing.assert_allclose(centre(rest, arm, arm["elbow"]), arm["joints"]["elbow"], atol=1e-3, rtol=0)
                np.testing.assert_allclose(centre(rest, arm, rows - 1), arm["joints"]["wrist"], atol=1e-3, rtol=0)
                self.assertGreater(centre(raised, arm, rows - 1)[2], centre(rest, arm, rows - 1)[2] + 100.0)
                v0 = volume(rest, arm["f"])
                self.assertGreater(v0, 0.0)
                self.assertLess(abs(volume(raised, arm["f"]) / v0 - 1.0), 1e-5)

    def test_cold_topology_and_intersections_at_each_pose(self):
        for label, run in self.runs.items():
            with self.subTest(route=label):
                p = run['frames']
                np.testing.assert_array_equal(p['triangles'], run['arm']['f'])
                np.testing.assert_allclose(p['f1'], run['arm']['v'], atol=.001, rtol=0)
                for i in range(1, 6):
                    self.assertGreater(solid(p[f'f{i}'], p['triangles'])['体积mm3'], 0.)
                self.assertEqual(run['meta']['overlaps'], [0]*5)

    def test_elbow_bend_protects_upper_arm_and_checks_volume(self):
        for label, run in self.runs.items():
            with self.subTest(route=label):
                arm, frames = run["arm"], run["frames"]
                rest, bent = frames["f1"], frames["f3"]
                rows = len(arm["path"])
                self.assertGreater(np.linalg.norm(centre(bent, arm, rows - 1) - centre(rest, arm, rows - 1)), 100.0)
                upper = np.flatnonzero(arm["upper"] == 1.0)
                self.assertGreater(len(upper), 0)
                self.assertLess(float(np.abs(bent[upper] - rest[upper]).max()), 1e-4)
                v0 = volume(rest, arm["f"])
                self.assertLess(abs(volume(bent, arm["f"]) / v0 - 1.0), 0.02)

    def test_transition_is_between_and_reset_returns(self):
        for label, run in self.runs.items():
            with self.subTest(route=label):
                arm, frames = run["arm"], run["frames"]
                rest, raised, middle, reset = frames["f1"], frames["f2"], frames["f4"], frames["f5"]
                rows = len(arm["path"])
                w0, w2, wm = (centre(frames[key], arm, rows - 1) for key in ("f1", "f2", "f4"))
                self.assertTrue((np.minimum(w0, w2) <= wm).all() and (wm <= np.maximum(w0, w2)).all())
                self.assertGreater(np.linalg.norm(wm - w0), 1.0)
                self.assertGreater(np.linalg.norm(wm - w2), 1.0)
                v0 = volume(rest, arm["f"])
                self.assertLess(abs(volume(middle, arm["f"]) / v0 - 1.0), 0.02)
                np.testing.assert_allclose(reset, rest, atol=1e-5, rtol=0)
                self.assertLess(abs(volume(reset, arm["f"]) / v0 - 1.0), 1e-9)


if __name__ == "__main__":
    unittest.main()
