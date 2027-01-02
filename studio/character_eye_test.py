"""Native 1× eye regression. Blender's -P entry also checks 3D intersections."""
from pathlib import Path
import sys
import unittest

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from character_eye import build
from cpp_cli import SAMPLES, head_presets
from cpp_runner import generate, load_source
from head_options import generation_details
from morpheion_core.atelier import component
from morpheion_core.loft import build as loft


def head(basis):
    params = dict(head_presets()["round"], head_basis=basis, jaw_follow=1)
    raw = generate(load_source(SAMPLES / "head.cpp"), params, 1)[0]
    flags = ["--eyes", "off", "--mouth", "off", "--brows", "off", "--nose", "on", "--立耳", "on"]
    source = generation_details(flags, {})(raw)
    mesh = loft(component(source)["形体"])[0]
    return dict(name="Skin", v=mesh["v"], f=mesh["faces"])


class Controls(unittest.TestCase):
    def test_eye_depth_map_preserves_order(self):
        from character_eye import orbit_offset, MAX_RECESS
        y = np.linspace(-100.,0.,801)
        p = np.column_stack((np.full_like(y,34.),y,np.full_like(y,142.)))
        q = y+MAX_RECESS*orbit_offset(p,34.,142.)
        self.assertTrue(np.all(np.diff(q) >= .5*np.diff(y)))
        p[:,0] = 0
        np.testing.assert_array_equal(orbit_offset(p,34.,142.),np.zeros_like(y))

    def test_invalid_inputs(self):
        for bad in ([], dict(width=36), dict(recess=16.01), dict(blink=True), dict(blink=1.001),
                    dict(eye_x=23, eye_width=43), dict(eye_width=24, iris_radius=13),
                    dict(brow_z=145), dict(eye_tip=np.nan), dict(lash=1.01),
                    dict(roundness=-.1), dict(iris_blue=True), dict(eye_height=28.1)):
            with self.subTest(options=bad), self.assertRaises(ValueError):
                build({}, bad)


@unittest.skipUnless(sys.platform == "linux", "Native C++ head generator")
class EyeGeometry(unittest.TestCase):
    def check_closed(self, obj):
        p = obj["v"]
        edges = {(a, b) for face in obj["f"] for a, b in zip(face, (*face[1:], face[0]))}
        self.assertEqual(len(edges), sum(map(len, obj["f"])))
        self.assertTrue(all((b, a) in edges for a, b in edges))
        used = {a for a, _ in edges}
        self.assertEqual(len(used) - len(edges)//2 + len(obj["f"]), 2)
        self.assertTrue(np.isfinite(p).all())

    def check_lids(self, skin, report, height):
        base = skin["v"]
        for name, other in (("L", "R"), ("R", "L")):
            seam = report[name]["seam_ids"]
            n = len(seam)
            target = skin["shapes"]["Blink_" + name]
            fixed = report[other]["seam_ids"]
            np.testing.assert_array_equal(base[fixed], target[fixed])
            np.testing.assert_array_equal(base[:, 0], target[:, 0])
            # Every exterior quad, including the lash at the outer corner.
            # X is fixed, so the projected turns vary linearly in the key.
            quads = np.array([f for f in skin["f"] if len(f) == 4
                              and seam[0]-7*n <= min(f) and max(f) <= seam[-1]])
            self.assertEqual(len(quads), 7*n)
            for w in (0., .5, .975, 1.):
                p = (1-w)*base + w*target
                q = p[quads][:, :, [0, 2]]
                edges = np.roll(q, -1, axis=1) - q
                next_edges = np.roll(edges, -1, axis=1)
                turn = edges[:, :, 0]*next_edges[:, :, 1] - edges[:, :, 1]*next_edges[:, :, 0]
                self.assertGreater(turn.min(), 0., (name, w))
                gap = p[seam[n//4], 2] - p[seam[3*n//4], 2]
                self.assertAlmostEqual(gap, height*(1-w)+.024*w)
                self.assertTrue((p[seam[1:n//2], 2] > p[seam[:n//2:-1], 2]).all())

    def check_blender(self, skin, others):
        from mathutils.bvhtree import BVHTree

        def tree(obj, points):
            faces = obj["f"]
            result = BVHTree.FromPolygons((points*.001).tolist(), faces)
            self.assertFalse(any(i < j and set(faces[i]).isdisjoint(faces[j])
                                 for i, j in result.overlap(result)), obj["name"])
            return result

        fixed = {o["name"]: tree(o, o["v"]) for o in others if not o["shapes"]}
        moving = [skin]+[o for o in others if o["shapes"]]
        for left, right in ((0., 0.), (.5, .5), (.975, 0.), (1., 1.)):
            trees = dict(fixed)
            for obj in moving:
                p = obj["v"]
                q = p + left*(obj["shapes"].get("Blink_L", p)-p)
                q += right*(obj["shapes"].get("Blink_R", p)-p)
                current = tree(obj, q)
                for name, t in trees.items():
                    self.assertFalse(t.overlap(current), (obj["name"], name, left, right))
                trees[obj["name"]] = current

    def test_blue_iris_and_animated_lashes(self):
        for basis, height in ((0, 25), (1, 28)):
            with self.subTest(head_basis=basis):
                skin = head(basis)
                options = dict(eye_x=30.4, eye_z=138, eye_width=40, eye_height=height,
                               eye_tip=2, brow_z=161, iris_radius=12.6, lash=1,
                               iris_blue=1, roundness=1)
                others, report = build(skin, options)
                self.check_lids(skin, report, height)
                for obj in others:
                    self.check_closed(obj)
                parts = {p["name"]: p for p in others}
                for side in ("L", "R"):
                    fan = parts["Lashes_"+side]
                    self.assertEqual(list(fan["shapes"]), ["Blink_"+side])
                    target = fan["shapes"]["Blink_"+side]
                    self.assertGreater(np.max(fan["v"][:, 2]-target[:, 2]), height*.6)
                    self.assertGreater(abs(fan["v"][:, 0]).max(), 54.)
                    iris = parts["Eye_"+side]
                    r, g, b = iris["colors"][14]
                    self.assertLess(r, g)
                    self.assertGreater(b-g, .35)
                if "bpy" in sys.modules:
                    self.check_blender(skin, others)

    def test_native_lids_and_attachments(self):
        for basis, options in ((0, {}), (1, dict(eye_width=42, eye_height=23, eye_tip=5,
                                                eye_z=143, iris_radius=12, brow_tilt=-7))):
            with self.subTest(head_basis=basis):
                skin = head(basis)
                original = skin["v"].copy()
                skin["shapes"] = {"Previous": original + [0., 0., .25]}
                others, report = build(skin, options)
                self.assertEqual([x["name"] for x in others], ["Eye_L", "Brow_L", "Eye_R", "Brow_R"])
                for obj in [skin, *others]:
                    self.check_closed(obj)
                for globe in others[::2]:
                    self.assertEqual(len(globe["materials"]), len(globe["f"]))
                    self.assertEqual(set(globe["materials"]), set(range(len(globe["colors"]))))
                n = len(original)
                np.testing.assert_array_equal(original, skin["v"][:n])
                np.testing.assert_array_equal(skin["shapes"]["Previous"][n:], skin["v"][n:])
                self.check_lids(skin, report, options.get("eye_height", 17))
                if "bpy" in sys.modules:
                    self.check_blender(skin, others)


if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Eye geometry regression")
