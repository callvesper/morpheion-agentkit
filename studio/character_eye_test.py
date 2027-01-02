"""Native 1× eye regression. Blender's -P entry also checks 3D intersections."""
from pathlib import Path
import sys
import unittest

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from character_eye import build, _globe, _socket, validate_aperture
from character_lids import LID_KEYS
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


STYLE_EYES = {
    "anime": dict(eye_width=40., eye_height=26., eye_tip=2., iris_radius=13.,
                  roundness=1., lash=.97),
    "portrait": dict(eye_width=34., eye_height=14., eye_tip=2., iris_radius=7.6,
                     roundness=.08, lash=.67),
}


def _lid_socket(options, side, closed, offsets):
    a, b = options["eye_width"] * .5, options["eye_height"] * .5
    slope = side * options["eye_tip"] / (2 * a)
    orb = (a + 2.25, max(b + 2.9, options["iris_radius"] * 1.16 +
                         abs(slope) * options["iris_radius"]))

    def plane(x, z):
        return np.zeros_like(x)

    return _socket((0., 0.), (a, b), orb, slope, side, plane, plane,
                   options["roundness"], options["lash"],
                   np.asarray(offsets, float), closed)


def _socket_min_turn(points):
    ids = np.arange(7*64)
    other = np.roll(ids.reshape(7, 64), -1, axis=1).ravel()
    quads = np.column_stack((ids, other, other+64, ids+64))
    q = points[quads][:, :, [0, 2]]
    edges = np.roll(q, -1, axis=1) - q
    nxt = np.roll(edges, -1, axis=1)
    return float((edges[:, :, 0] * nxt[:, :, 1] -
                  edges[:, :, 1] * nxt[:, :, 0]).min())


class Controls(unittest.TestCase):
    def test_eye_depth_map_preserves_order(self):
        from character_eye import orbit_offset, MAX_RECESS
        y = np.linspace(-100.,0.,801)
        p = np.column_stack((np.full_like(y,34.),y,np.full_like(y,142.)))
        q = y+MAX_RECESS*orbit_offset(p,34.,142.)
        self.assertTrue(np.all(np.diff(q) >= .5*np.diff(y)))
        p[:,0] = 0
        np.testing.assert_array_equal(orbit_offset(p,34.,142.),np.zeros_like(y))

    def test_narrow_inner_stroke_follows_the_seam_depth(self):
        def plane(x, z):
            return np.zeros_like(x)

        geometry = ((0., 0.), (16., 6.), (18., 10.), .14, 1, plane, plane, .08, .67)
        for closed in (False, True):
            base = _socket(*geometry, np.zeros(5), closed)
            shaped = _socket(*geometry, np.array([-3., -.4, -3., -1.4, .83]), closed)
            # One row into the stroke at the inner corner. A fixed .5 mm
            # bulge on this sub-.3 mm ribbon produced a sharp ridge.
            at, rim = 5*64+34, 7*64+34
            self.assertAlmostEqual(base[rim, 1]-base[at, 1], .5)
            self.assertGreater(shaped[rim, 1]-shaped[at, 1], 0.)
            self.assertLess(shaped[rim, 1]-shaped[at, 1], .15)
            for sample in (16, 44, 48, 52):
                self.assertEqual(shaped[5*64+sample, 1], base[5*64+sample, 1])

    def test_lids_guard_crossing_and_fold(self):
        base = dict(eye_width=30., eye_height=11., eye_tip=0., iris_radius=6.5, roundness=.1, lash=.6)
        for key, message in (("lid_taper", "相交"), ("lid_corner_z", "翻折")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                validate_aperture(dict(base, **{key: 7.}))

    def test_pupil_limits_do_not_fold_or_move_the_limbus(self):
        def globe(params):
            return _globe("L", (0., 0.), (19., 12.), .15, 8., lambda x, z: np.zeros_like(x),
                          0., 1., params)
        original = globe((.4, .4, None))
        for w, h, angle in ((.15, .65, 90), (.65, .15, -180), (.23, .4, 0), (.28, .38, None)):
            with self.subTest(width=w, height=h, angle=angle):
                obj = globe((w, h, angle))
                self.assertEqual(obj["f"], original["f"])
                self.assertIn(16, obj["materials"])
                p = obj["v"]
                rim = p[1+2*72:1+3*72]
                np.testing.assert_allclose(np.ptp(rim[:, [0, 2]], axis=0), [16*w, 16*h])
                np.testing.assert_array_equal(p[1+14*72:], original["v"][1+14*72:])
                faces = np.array(obj["f"][72:15*72])
                chart = p[faces][:, :, [0, 2]]
                edge = np.roll(chart, -1, axis=1)-chart
                nxt = np.roll(edge, -1, axis=1)
                self.assertTrue((edge[:, :, 0]*nxt[:, :, 1] > edge[:, :, 1]*nxt[:, :, 0]).all())

    def test_invalid_inputs(self):
        for bad in ([], dict(width=36), dict(recess=16.01), dict(blink=True), dict(blink=1.001),
                    dict(eye_x=23, eye_width=43), dict(eye_width=24, iris_radius=13),
                    dict(brow_z=145), dict(eye_tip=np.nan), dict(lash=1.01),
                    dict(roundness=-.1), dict(iris_blue=True), dict(eye_height=28.1),
                    dict(upper_lid_z=8.1), dict(lower_lid_z=-8.1), dict(lid_taper=True),
                    dict(pupil_width_ratio=.14), dict(pupil_height_ratio=.66), dict(pupil_glint_deg=181)):
            with self.subTest(options=bad), self.assertRaises(ValueError):
                build({}, bad)


class LidLimits(unittest.TestCase):
    def test_zero_offsets_are_continuous_for_both_styles_and_eyes(self):
        zero = np.zeros(len(LID_KEYS))
        for style, options in STYLE_EYES.items():
            for side in (-1, 1):
                base_open = _lid_socket(options, side, False, zero)
                base_closed = _lid_socket(options, side, True, zero)
                for index, key in enumerate(LID_KEYS):
                    for delta in (-1e-6, 1e-6):
                        offsets = np.zeros(len(LID_KEYS))
                        offsets[index] = delta
                        current_open = _lid_socket(options, side, False, offsets)
                        current_closed = _lid_socket(options, side, True, offsets)
                        for weight in (0., .5, 1.):
                            before = (1 - weight) * base_open + weight * base_closed
                            after = (1 - weight) * current_open + weight * current_closed
                            with self.subTest(style=style, side=side, key=key,
                                              delta=delta, weight=weight):
                                self.assertTrue(np.isfinite(after).all())
                                self.assertLess(np.max(np.abs(after - before)), 2e-6)

    def test_upper_adjustment_preserves_lower_rim_and_closure_height(self):
        for options in STYLE_EYES.values():
            for side in (-1, 1):
                for lift in (-1.5, -.2, 1.5):
                    change = [lift, 0., 0., 0., 0.]
                    seam = slice(7*64, 8*64)
                    opened = _lid_socket(options, side, False, change)[seam]
                    baseline = _lid_socket(options, side, False, np.zeros(5))[seam]
                    np.testing.assert_array_equal(opened[32:], baseline[32:])
                    np.testing.assert_array_equal(opened[0], baseline[0])
                    closed = _lid_socket(options, side, True, change)[seam]
                    self.assertAlmostEqual(closed[[16, 48], 2].mean(),
                                           -.49*options['eye_height']/2+.255*lift)

    def test_shaped_lids_keep_open_half_and_closed_geometry(self):
        configs = {
            "zero": {},
            "upper_minus_0.2": {"upper_lid_z": -.2},
            "lower_plus_0.2": {"lower_lid_z": .2},
            "mild": {"upper_lid_z": -.6, "lower_lid_z": .1, "lid_corner_z": -.4},
            "docs": {"upper_lid_z": -1.5, "lower_lid_z": .2, "lid_corner_z": -1.,
                     "lower_lid_sweep": -.4, "lid_taper": .3},
        }
        for key in LID_KEYS:
            for value in (-1.5, 1.5):
                configs[f"{key}_{value:+.1f}"] = {key: value}
        for style, options in STYLE_EYES.items():
            for name, lid in configs.items():
                with self.subTest(style=style, case=name):
                    validate_aperture({**options, **lid})
                    offsets = np.array([lid.get(key, 0.) for key in LID_KEYS])
                    for side in (-1, 1):
                        opened = _lid_socket(options, side, False, offsets)
                        closed = _lid_socket(options, side, True, offsets)
                        for weight in (0., .5, .975, 1.):
                            points = (1 - weight) * opened + weight * closed
                            self.assertTrue(np.isfinite(points).all(), (side, weight))
                            self.assertGreater(_socket_min_turn(points), 0., (side, weight))

    def test_real_folds_are_still_rejected_on_both_eyes(self):
        cases = (("lid_taper", 7., "相交"),
                 ("lid_corner_z", 7., "翻折"),
                 ("lower_lid_sweep", 7., "翻折"))
        for style, options in STYLE_EYES.items():
            for key, value, pattern in cases:
                with self.subTest(style=style, key=key):
                    with self.assertRaisesRegex(ValueError, pattern):
                        validate_aperture({**options, key: value})
                    offsets = np.zeros(len(LID_KEYS))
                    offsets[LID_KEYS.index(key)] = value
                    for side in (-1, 1):
                        for closed in (False, True):
                            with self.subTest(side=side, closed=closed):
                                with self.assertRaisesRegex(ValueError, pattern):
                                    _lid_socket(options, side, closed, offsets)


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

    def test_tapered_opening_on_both_bases(self):
        controls = dict(eye_x=31., eye_z=140., eye_width=32., eye_height=12., eye_tip=4.5,
                        iris_radius=7.7, lash=.67, iris_red=1., roundness=.08,
                        upper_lid_z=-3.2, lower_lid_z=-.4, lid_corner_z=-3.3,
                        lower_lid_sweep=-1.45, lid_taper=.88, pupil_width_ratio=.23, pupil_glint_deg=90.)
        for basis in (0, 1):
            with self.subTest(head_basis=basis):
                skin = head(basis)
                original = skin["v"].copy()
                others, report = build(skin, controls)
                np.testing.assert_array_equal(skin["v"][:len(original)], original)
                self.check_lids(skin, report, 9.2)
                for side in ("L", "R"):
                    ids = report[side]["seam_ids"]
                    travel = skin["shapes"]["Blink_"+side][ids, 2]-skin["v"][ids, 2]
                    self.assertTrue((travel[1:32] <= 0.).all() and (travel[33:] >= 0.).all())
                    np.testing.assert_array_equal(travel[[0, 32]], [0., 0.])
                for obj in [skin, *others]:
                    self.check_closed(obj)
                if "bpy" in sys.modules:
                    self.check_blender(skin, others)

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
