"""Analytic standing figures and seam tests. Blender -P adds geometric BVH checks."""
import json
import math
from pathlib import Path
import sys
import unittest

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from character_body import build, measure, revise, solve


def silhouette(angle=35., side=False, height=420):
    """Independent 2D shapes. Every dimension is a fraction of stature."""
    h = height
    y, x = np.mgrid[:h, :int(h * 1.22)]
    z = 1 - (y + .5) / h
    x = (x + .5 - x.shape[1] / 2) / h

    def oval(cx, cz, w, d):
        return ((x - cx) / w)**2 + ((z - cz) / d)**2 <= .25

    m = oval(0., .9275, .121 if side else .100, .145)
    m |= (z < .90) & (z > .79) & (abs(x) < .027)
    if side:
        trunk = np.interp(z, [.455, .52, .61, .73, .79, .835], [.043, .067, .049, .064, .056, .021])
        m |= (z > .455) & (z < .835) & (abs(x) < trunk)
        leg = np.interp(z, [.04, .17, .25, .38, .48], [.02, .03, .026, .044, .05])
        m |= (z > .04) & (z < .48) & (abs(x) < leg)
        m |= oval(-.04, .021, .15, .043)
    else:
        trunk = np.interp(z, [.46, .52, .61, .73, .79, .835], [.089, .098, .070, .088, .09, .03])
        m |= (z > .46) & (z < .835) & (abs(x) < trunk)
        leg = np.interp(z, [0, .03, .05, .17, .25, .38, .46], [.03, .025, .018, .027, .025, .043, .05])
        m |= (z < .46) & (abs(abs(x) - .055) < leg)
        a = math.radians(angle)
        u = (abs(x) - .102) * math.sin(a) + (.800 - z) * math.cos(a)
        v = (abs(x) - .102) * math.cos(a) - (.800 - z) * math.sin(a)
        arm = np.interp(u, [0, .12, .18, .23, .314, .38, .426], [.034, .027, .022, .024, .015, .023, .011])
        m |= (u > 0.) & (u < .426) & (abs(v) < arm)
        m |= oval(.096, .8, .079, .064) | oval(-.096, .8, .079, .064)
    return np.pad(m, ((10, 5), (60, 30)))


class Body(unittest.TestCase):
    def check_mesh(self, part, seam=0):
        v, faces = part['v'], part['f']
        self.assertTrue(np.isfinite(v).all())
        edges = {(a, b) for face in faces for a, b in zip(face, (*face[1:], face[0]))}
        self.assertEqual(len(edges), sum(map(len, faces)))
        self.assertEqual({a for a, _ in edges}, set(range(len(v))))
        boundary = {(a, b) for a, b in edges if (b, a) not in edges}
        self.assertEqual({tuple(sorted(edge)) for edge in boundary},
                         {tuple(sorted((i, (i + 1) % seam))) for i in range(seam)})
        self.assertEqual(len(v) - (len(edges) + seam) // 2 + len(faces), 1 if seam else 2)
        tri = v[[(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)]]
        cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        self.assertGreater(np.linalg.norm(cross, axis=1).min(), 1.e-6)
        if not seam:
            self.assertGreater((cross * tri[:, 0]).sum(), 0.)
        if "bpy" in sys.modules:
            from mathutils.bvhtree import BVHTree
            tree = BVHTree.FromPolygons((v * .001).tolist(), faces)
            hits = [(i, j) for i, j in tree.overlap(tree)
                    if i < j and set(faces[i]).isdisjoint(faces[j])]
            self.assertFalse(hits[:3])

    def test_front_profile_and_pose(self):
        profile = silhouette(side=True, height=500)
        for angle in (15, 35, 60, 90):
            with self.subTest(angle=angle):
                front = silhouette(angle)
                recipe, info = solve(front, profile)
                self.assertAlmostEqual(info['arm_angle_deg'], angle, delta=1.5)
                self.assertAlmostEqual(info['arm_length_mm'], 1650 * .426, delta=7)
                self.assertAlmostEqual(info['crotch_height_mm'], 1650 * .46, delta=7)
                self.assertAlmostEqual(info['head_height_mm'], 1650 * .145, delta=10)
                parts, _ = build(recipe)
                self.check_mesh(parts[0])
                report = measure(parts, recipe, front, profile)
                self.assertEqual(report['projection_region'], 'body')
                self.assertGreater(report['front_iou'], .94)
                self.assertGreater(report['side_iou'], .96)
                self.assertEqual(report['floor_z_mm'], 0.)
                self.assertEqual(report['widths_mm'], info['observed_widths_mm'])
                self.assertAlmostEqual(report['widths_mm']['waist'], 1650 * .14, delta=7)

    def test_level_arms_with_highlights_and_leg_specks(self):
        h = 520
        front = silhouette(90, height=h)
        y, x = np.indices(front.shape)
        z = 1 - (y - 10 + .5) / h
        u = abs((x - 60 + .5 - int(h * 1.22) / 2) / h)
        front[(u > .065) & (z > .68) & (z < .86)] = False
        front |= (u > .055) & (u < .47) & (abs(z - .794) < .020)
        front |= ((u - .083) / .039)**2 + ((z - .794) / .033)**2 < 1
        clean, _ = solve(front)
        front[(u > .35) & (u < .46) & (abs(z - .798) < .003)] = False
        front[(u > .014) & (u < .017) & (z < .28) & (z > .13)] = True
        recovered, _ = solve(front)
        self.assertAlmostEqual(recovered['shoulder_z_mm'], .794 * 1650, delta=4)
        self.assertAlmostEqual(recovered['shoulder_width_mm'], .166 * 1650, delta=8)
        self.assertAlmostEqual(recovered['arm_angle_deg'], 90., delta=1)
        self.assertEqual(clean['leg'], recovered['leg'])
        np.testing.assert_allclose(np.array(clean['arm'])[10:15, 1],
                                   np.array(recovered['arm'])[10:15, 1], atol=3.5)
        self.check_mesh(build(recovered)[0][0])

    def test_measured_shoulder_profile_is_optional_and_reusable(self):
        settings, _ = solve(silhouette(90), silhouette(side=True, height=500))
        self.assertEqual(len(settings['shoulder_profile']), 4)
        edited = revise(settings, {'waist_width_mm': 225.})
        self.assertEqual(edited['shoulder_profile'], settings['shoulder_profile'])
        v = build(settings)[0][0]['v']
        del edited['shoulder_profile']
        old = build(edited)[0][0]['v']
        above = v[:, 2] > settings['shoulder_z_mm']
        self.assertGreater(np.max(abs(v[above, 1] - old[above, 1])), 1.)
        settings['shoulder_profile'][0][1] = -1.
        with self.assertRaises(ValueError):
            build(settings)

    def test_ankle_to_ground_and_clavicle(self):
        recipe, _ = solve(silhouette(), silhouette(side=True, height=500))
        parts, _ = build(recipe)
        v = parts[0]['v']
        # The contact patch must not flare back out below a pinched sole.
        levels = np.unique(v[v[:, 2] < 45, 2])
        depths = np.array([np.ptp(v[v[:, 2] == z, 1]) for z in levels])
        peak = int(np.argmax(depths))
        self.assertTrue((np.diff(depths[:peak + 1]) >= 0).all())
        self.assertTrue((np.diff(depths[peak:]) <= 0).all())
        self.assertGreater(depths[0], .88 * depths.max())
        self.assertLess(levels[peak], 20.)
        shoulder = v[(abs(v[:, 0]) > 124) & (abs(v[:, 0]) < 180), 2].max()
        self.assertGreater(recipe['neck_z_mm'] - shoulder, 15.)

    def test_mirrored_side_and_missing_views(self):
        f, p = silhouette(), silhouette(side=True)
        a, _ = solve(f, p)
        b, _ = solve(f, p[:, ::-1], options={'side_facing': 'right'})
        self.assertEqual(a['leg'], b['leg'])
        self.assertLess(a['leg'][-2][2], 0.)
        parts, _ = build(a)
        self.assertEqual(measure(parts, a, side=p)['side_iou'],
                         measure(parts, b, side=p[:, ::-1])['side_iou'])
        self.assertIn('depth_estimated', solve(f)[1]['warnings'])
        self.assertIn('front_proportions_estimated', solve(side=p)[1]['warnings'])
        self.assertEqual(solve()[0]['observed_widths_mm'], {})

    def test_edits_and_independent_measurements(self):
        f = silhouette()
        original, _ = solve(f)
        snapshot = json.dumps(original, allow_nan=False)
        edits = dict(waist_width_mm=207., hip_width_mm=304., chest_width_mm=277.,
                     arm_angle_deg=72., arm_length_mm=680., shoulder_width_mm=354.)
        new = revise(original, edits)
        self.assertEqual(json.dumps(original), snapshot)
        self.assertEqual(new['leg'], original['leg'])
        self.assertEqual(new['arm'][-1][0], 680.)
        self.assertEqual(new['arm_angle_deg'], 72.)
        self.assertEqual(new['shoulder_width_mm'], 354.)
        parts, r = build(json.loads(json.dumps(new)))
        for name, width in r['widths_mm'].items():
            self.assertAlmostEqual(width, edits[name + '_width_mm'])
            self.assertAlmostEqual(r['observed_errors_mm'][name], width - original['observed_widths_mm'][name])
        # Distort mesh coordinates, leaving the recipe alone. The cut must follow the mesh.
        parts[0]['v'][:, 0] *= 1.20
        changed = measure(parts, new, front=f)
        self.assertAlmostEqual(changed['widths_mm']['waist'], 1.20 * 207)
        self.assertIn('waist_section_mismatch', changed['warnings'])
        self.assertIn('front_silhouette_mismatch', changed['warnings'])

    def test_clearance_at_short_torso_and_low_arms(self):
        for settings in (dict(arm_angle_deg=15, shoulder_width_mm=264., chest_width_mm=355.),
                         dict(head_height_mm=355.74, crotch_height_mm=870.54, arm_angle_deg=43.9742,
                              shoulder_width_mm=254.265, chest_width_mm=393.195, arm_length_mm=550.44,
                              waist_width_mm=196.515),
                         dict(arm_angle_deg=20.6681, arm_length_mm=531.96, head_height_mm=183.975,
                              crotch_height_mm=746.955, shoulder_width_mm=418.275,
                              chest_width_mm=416.625, waist_width_mm=212.19)):
            with self.subTest(settings=settings):
                recipe, _ = solve(options=settings)
                parts, report = build(recipe)
                self.assertGreater(report['arm_clearance_offset_mm'], 0.)
                self.assertAlmostEqual(report['widths_mm']['chest'], settings['chest_width_mm'])
                self.check_mesh(parts[0])

    def test_neck_boundary_order_and_orientation(self):
        recipe, _ = solve()
        for count in (16, 143, 144, 288):
            with self.subTest(count=count):
                t = np.arange(count) * 2 * np.pi / count + .71
                ring = np.column_stack((49 * np.cos(t), 52 * np.sin(t),
                                        np.full(count, recipe['neck_z_mm'])))
                if count % 2 == 0:
                    ring = ring[::-1]
                parts, _ = build(recipe, {'ring': ring})
                np.testing.assert_array_equal(parts[0]['v'][:count], ring)
                self.check_mesh(parts[0], count)
        ring[[1, 2]] = ring[[2, 1]]
        with self.assertRaises(ValueError):
            build(recipe, {'ring': ring})

    def test_invalid_inputs(self):
        for opt in ([], {'unknown': 3}, {'chest_width_mm': True}, {'arm_angle_deg': 14.9},
                    {'neck_width_mm': np.nan}, {'side_facing': 'up'}, {'arm_length_mm': np.inf},
                    {'head_height_mm': 444., 'crotch_height_mm': 950.}):
            with self.subTest(options=opt), self.assertRaises(ValueError):
                solve(options=opt)
        for mask in (np.zeros((100, 10)), np.ones((16, 30)), np.full((100, 50), np.nan)):
            with self.assertRaises(ValueError):
                solve(mask)
        recipe, _ = solve()
        with self.assertRaises(ValueError):
            revise(recipe, {'head_height_mm': 210.})
        recipe['leg'][2][0] = recipe['leg'][1][0]
        with self.assertRaises(ValueError):
            build(recipe)


if __name__ == "__main__":
    result = unittest.main(argv=[__file__], exit=False).result
    if not result.wasSuccessful():
        raise RuntimeError('Standing body regression')
