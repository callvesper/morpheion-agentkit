"""Native mouth controls. Blender -P also checks self and pair intersections in metres."""
from itertools import product
from pathlib import Path
import sys
import unittest

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from character_mesh import SKIN, _compact
from character_mouth import build, KEYS
from character_preview import triangles
from cpp_cli import SAMPLES, head_presets
from cpp_runner import generate, load_source
from head_options import generation_details
from morpheion_core.atelier import component
from morpheion_core.function_mesh import invalid_quads
from morpheion_core.loft import build as loft
from morpheion_core.projection import rays


def head(basis, density, raise_chin):
    params = dict(head_presets()["round"], head_basis=basis, jaw_follow=1)
    params["lower_face_height"] -= raise_chin
    raw = generate(load_source(SAMPLES / "head.cpp"), params, density)[0]
    flags = ["--eyes", "off", "--mouth", "off", "--brows", "off", "--nose", "on", "--立耳", "on"]
    mesh = loft(component(generation_details(flags, {})(raw))["形体"])[0]
    return dict(name="Skin", v=mesh["v"], f=mesh["faces"], color=SKIN)


def poses():
    yield from product((0., 1.), repeat=4)
    yield from .5*np.eye(4)
    yield (.85, .55, .2, .7)


def check_visibility(test, skin, teeth, ids):
    # Sample the actual slot from the front. A smile alone must cover the
    # incisors, the same teeth should appear when the lips separate.
    n = len(ids)//2
    front, dental = triangles(skin)[0], triangles(teeth)[0]
    for key in ("Smile", "Mouth_Open"):
        points = skin["shapes"][key]
        ring = points[ids]
        top, bottom = ring[1:n], ring[:n:-1]
        uv = np.vstack([top+(bottom-top)*t for t in (.1, .3, .5, .7, .9)])[:, [0, 2]]
        visible = rays(teeth["v"], dental, "-Y", uv) > rays(points, front, "-Y", uv)
        test.assertEqual(visible.any(), key == "Mouth_Open")


def check_overlap(test, parts):
    from mathutils.bvhtree import BVHTree

    # Crop the head only beyond the union of moving and oral vertices.
    skin = parts[0]
    x, y, z = skin["v"].T
    region = (abs(x) < 49) & (y < -25) & (z > 55) & (z < 125)
    surface = [f for f in skin["f"] if any(region[i] for i in f)]
    trees = {}
    for item in parts:
        faces = surface if item is skin else item["f"]
        points = (.001*item["v"]).tolist()
        tree = BVHTree.FromPolygons(points, faces)
        test.assertFalse(any(a < b and set(faces[a]).isdisjoint(faces[b])
                             for a, b in tree.overlap(tree)), item["name"])
        for label, other in trees.items():
            test.assertFalse(tree.overlap(other), (label, item["name"]))
        trees[item["name"]] = tree


class Controls(unittest.TestCase):
    def test_invalid_inputs(self):
        for bad in ([], dict(eye_width=32), dict(width=True), dict(z=np.nan),
                    dict(smile=-1), dict(gap=12.01), dict(lift=5)):
            with self.subTest(options=bad), self.assertRaises(ValueError):
                build({}, bad)


@unittest.skipUnless(sys.platform == "linux", "Native C++ head generator")
class MouthGeometry(unittest.TestCase):
    def check_closed(self, part):
        edges = {(a, b) for f in part["f"] for a, b in zip(f, (*f[1:], f[0]))}
        self.assertEqual(len(edges), sum(map(len, part["f"])))
        self.assertTrue(all((b, a) in edges for a, b in edges))
        self.assertEqual(len(part["v"])-len(edges)//2+len(part["f"]), 2)
        self.assertEqual(len(part["materials"]), len(part["f"]))

    def check_pose(self, parts, report, quads, weights):
        cfg = report["parameters"]
        smile, opening, left, right = weights
        posed = []
        for part in parts:
            base = part["v"]
            points = base.copy()
            for key, amount in zip(KEYS, weights):
                if key in part["shapes"]:
                    points += amount*(part["shapes"][key]-base)
            posed.append(dict(part, v=points))
        skin, upper, lower, tongue = posed
        ring = skin["v"][report["seam_ids"]]
        n = len(ring)
        self.assertTrue((ring[1:n//2, 2] > ring[:n//2:-1, 2]).all())
        self.assertAlmostEqual(ring[n//4, 2]-ring[3*n//4, 2], .6*(1-opening)+cfg["gap"]*opening)
        for index, amount in ((0, left), (n//2, right)):
            self.assertAlmostEqual(ring[index, 2], cfg["z"]+cfg["corner"]+
                                   smile*cfg["smile"]+amount*cfg["lift"])
        self.assertEqual(len(invalid_quads(skin["v"], quads)), 0)
        np.testing.assert_array_equal(upper["v"], parts[1]["v"])
        if opening:
            jaw = (parts[2]["v"]-lower["v"])[:, 2].mean()
            tip = (parts[3]["v"]-tongue["v"])[:, 2].mean()
            self.assertGreater(jaw, tip)
            self.assertGreater(tip, 0.)
        if "bpy" in sys.modules:
            check_overlap(self, posed)

    def test_native_mouth_and_attachments(self):
        wide = dict(width=48, x=-5, corner=2, gap=12, lift=2.5, smile=4)
        narrow = dict(width=24, x=5, corner=-2, z=96, gap=12)
        for basis, density, rise, options in ((0, 1, 0, {}), (0, 1, 0, wide),
                                             (1, 1, 0, wide), (1, 2, 5, narrow)):
            skin = head(basis, density, rise)
            original = skin["v"]
            skin["shapes"] = {"Previous": original + [0., 0., .25]}
            others, report = build(skin, options)
            self.assertEqual([p["name"] for p in others], ["Teeth_Upper", "Teeth_Lower", "Tongue"])
            self.assertEqual(tuple(report["keys"]), ("Smile", "Mouth_Open", "Mouth_Corner_L", "Mouth_Corner_R"))
            n = len(original)
            np.testing.assert_array_equal(skin["v"][:n], original)
            np.testing.assert_array_equal(skin["shapes"]["Previous"][n:], skin["v"][n:])
            fixed = n+len(report["seam_ids"])
            for key in KEYS:
                np.testing.assert_array_equal(skin["v"][:fixed], skin["shapes"][key][:fixed])
            loop = skin["v"][report["seam_ids"]]
            parts = [skin, *others]
            for part in parts:
                _compact(part, [report] if part is skin else ())
                self.check_closed(part)
            np.testing.assert_array_equal(loop, skin["v"][report["seam_ids"]])
            first = report["seam_ids"][0]-(report["lip_loops"]-1)*len(loop)
            quads = np.array([f for f in skin["f"] if len(f) == 4 and min(f) >= first])
            self.assertEqual(len(quads), (report["lip_loops"]+report["cavity_loops"]-1)*len(loop))
            check_visibility(self, skin, others[0], report["seam_ids"])
            for weights in poses():
                with self.subTest(head_basis=basis, density=density, options=options, weights=weights):
                    self.check_pose(parts, report, quads, weights)


if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError("Mouth geometry regression")
