"""Analytic standing figures and seam tests. Blender -P adds geometric BVH checks."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest

import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import character_body
from character_body import build, measure, revise, revise_provenance, solve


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


def merged_silhouette():
    """A front figure whose leg spans merge below the crotch."""
    mask = silhouette()
    rows = np.flatnonzero(mask.any(axis=1))
    first, last = rows[0], rows[-1]
    for z in np.linspace(.08, .38, 300):
        y = int(round(first + (1 - z) * (last - first)))
        occupied = np.flatnonzero(mask[y])
        if len(occupied):
            mask[y, occupied[0]:occupied[-1] + 1] = True
    return mask


def single_arm_silhouette():
    """A front figure whose right arm is removed from the arm sampling band."""
    mask = silhouette()
    h = 420
    center = 60 + int(h * 1.22) / 2
    rows = np.arange(mask.shape[0])
    z = 1 - (rows - 10 + .5) / h
    columns = np.arange(mask.shape[1]) + .5
    for row in rows:
        if .38 < z[row] < .78:
            mask[row, columns > center + .11 * h] = False
    return mask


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

    def test_station_sources_cover_groups_and_are_not_direct(self):
        front = silhouette()
        side = silhouette(side=True, height=500)
        recipe, info = solve(front, side)
        prov = info["provenance"]
        self.assertEqual(set(prov), {"scalars", "torso", "leg", "arm", "shoulder_profile"})
        self.assertEqual(set(info), {
            "warnings", "symmetry", "observed_widths_mm", "head_height_mm",
            "crotch_height_mm", "arm_angle_deg", "arm_length_mm",
            "shoulder_width_mm", "provenance",
        })
        self.assertNotIn("provenance", recipe)
        self.assertNotIn("body_provenance", recipe)
        self.assertEqual(set(prov["scalars"]), {
            "head_height_mm", "crotch_height_mm", "neck_width_mm",
            "shoulder_width_mm", "shoulder_z_mm", "arm_angle_deg", "arm_length_mm",
        })
        fields = {
            "torso": ("width", "depth", "center_x", "center_y"),
            "leg": ("width", "depth", "center_x", "center_y"),
            "arm": ("width", "depth", "center"),
            "shoulder_profile": ("center_y", "depth"),
        }
        entries = list(prov["scalars"].values())
        for group, names in fields.items():
            self.assertEqual(len(prov[group]), len(recipe[group]) if group in recipe else 4)
            for row in prov[group]:
                self.assertEqual(set(row), set(names))
                entries.extend(row[name] for name in names)
        for entry in entries:
            self.assertIn(entry["status"], {"observed", "estimated", "manual", "missing"})
            self.assertFalse(entry["direct"])
            self.assertIsInstance(entry["basis"], str)
            self.assertTrue(entry["basis"])
            self.assertTrue(entry["reason"] is None or isinstance(entry["reason"], str))
        self.assertEqual(prov["torso"][0]["width"]["basis"], "front_band_median")
        self.assertEqual(prov["torso"][0]["width"]["status"], "observed")
        self.assertEqual(prov["torso"][0]["center_x"]["status"], "estimated")
        self.assertEqual(prov["torso"][0]["center_x"]["basis"], "bilateral_symmetry")
        self.assertEqual(prov["leg"][0]["width"]["basis"], "front_legs_median_bilateral_average")
        self.assertEqual(prov["leg"][0]["center_x"]["basis"], "front_legs_bilateral_center")
        self.assertEqual(prov["arm"][4]["width"]["status"], "observed")
        self.assertEqual(prov["arm"][4]["width"]["basis"], "front_arm_width_bilateral_average")
        self.assertEqual(prov["arm"][4]["depth"]["basis"], "width_ratio")
        self.assertEqual(prov["arm"][4]["center"]["basis"], "arm_axis")
        self.assertEqual(prov["arm"][-1]["width"]["basis"], "wrist_taper")
        self.assertEqual(prov["scalars"]["arm_angle_deg"]["basis"],
                         "front_arm_detection_bilateral_average")
        self.assertEqual(prov["scalars"]["arm_length_mm"]["basis"],
                         "front_arm_detection_bilateral_average")
        self.assertEqual(prov["shoulder_profile"][0]["depth"]["basis"], "side_band_median")
        for row in prov["leg"][-6:]:
            for name in ("width", "depth", "center_x", "center_y"):
                self.assertEqual(row[name]["status"], "estimated")
                self.assertEqual(row[name]["basis"], "foot_fit")
        json.dumps(recipe, allow_nan=False)
        json.dumps(info, allow_nan=False)

    def test_station_sources_mark_missing_views_and_fallback(self):
        front = silhouette()
        side = silhouette(side=True, height=500)
        _, front_only = solve(front)
        prov = front_only["provenance"]
        for row in prov["torso"]:
            self.assertEqual(row["depth"]["status"], "missing")
            self.assertEqual(row["depth"]["basis"], "proportion")
            self.assertEqual(row["depth"]["reason"], "side_missing")
            self.assertEqual(row["center_y"]["reason"], "side_missing")
        for row in prov["shoulder_profile"]:
            self.assertEqual(row["depth"]["status"], "missing")
            self.assertEqual(row["depth"]["basis"], "proportion")
            self.assertEqual(row["depth"]["reason"], "side_missing")
        self.assertEqual(prov["leg"][-1]["width"]["basis"], "foot_fit")
        _, side_only = solve(side=side)
        prov = side_only["provenance"]
        for row in prov["torso"]:
            self.assertEqual(row["width"]["status"], "missing")
            self.assertEqual(row["width"]["basis"], "proportion")
            self.assertEqual(row["width"]["reason"], "front_missing")
            self.assertEqual(row["depth"]["status"], "observed")
        self.assertEqual(prov["scalars"]["head_height_mm"]["status"], "missing")
        self.assertEqual(prov["scalars"]["arm_angle_deg"]["reason"], "front_missing")
        self.assertTrue(all(row["width"]["status"] == "missing" for row in prov["arm"]))
        _, none = solve()
        prov = none["provenance"]
        self.assertEqual(prov["scalars"]["head_height_mm"]["reason"], "front_missing")
        self.assertEqual(prov["torso"][0]["center_x"]["status"], "estimated")
        self.assertEqual(prov["arm"][0]["depth"]["status"], "estimated")
        self.assertEqual(prov["arm"][0]["center"]["status"], "estimated")
        self.assertEqual(prov["leg"][-1]["width"]["status"], "missing")

    def test_station_sources_mark_manual_options(self):
        front = silhouette()
        side = silhouette(side=True, height=500)
        base_recipe, base_info = solve(front, side)
        base = base_info["provenance"]
        edits = dict(chest_width_mm=277., waist_width_mm=207., hip_width_mm=304.,
                     arm_angle_deg=72., arm_length_mm=680., shoulder_width_mm=354.)
        _, info = solve(front, side, options=edits)
        prov = info["provenance"]
        for key in ("arm_angle_deg", "arm_length_mm", "shoulder_width_mm"):
            self.assertEqual(prov["scalars"][key]["status"], "manual")
            self.assertEqual(prov["scalars"][key]["basis"], "manual_option")
        revised = revise(base_recipe, edits)
        changed = {i for i in range(len(base_recipe["torso"]))
                   if abs(base_recipe["torso"][i][3] - revised["torso"][i][3]) > 1e-9}
        self.assertTrue(changed)
        for i, row in enumerate(prov["torso"]):
            if i in (2, 6, 10):
                self.assertEqual(row["width"]["status"], "manual")
                self.assertEqual(row["width"]["basis"], "manual_gauge")
            elif i in changed:
                self.assertEqual(row["width"]["status"], "manual")
                self.assertEqual(row["width"]["basis"], "manual_gauge_interpolation")
            else:
                self.assertEqual(row["width"], base["torso"][i]["width"])
            for key in ("depth", "center_x", "center_y"):
                self.assertEqual(row[key], base["torso"][i][key])
        same = revise_provenance(base_recipe, {"waist_width_mm": base_recipe["torso"][6][3]},
                                 previous=base)
        self.assertEqual(same["torso"][6]["width"]["status"], "manual")
        self.assertEqual(same["torso"][6]["width"]["basis"], "manual_gauge")
        self.assertEqual(same["torso"][3]["width"], base["torso"][3]["width"])
        same_angle = solve(front, side, options={"arm_angle_deg": base_recipe["arm_angle_deg"]})
        self.assertEqual(same_angle[1]["provenance"]["scalars"]["arm_angle_deg"]["status"], "manual")
        same_width = solve(front, side, options={"waist_width_mm": base_recipe["torso"][6][3]})
        self.assertEqual(same_width[1]["provenance"]["torso"][6]["width"]["status"], "manual")
        self.assertEqual(same_width[1]["provenance"]["torso"][6]["width"]["basis"], "manual_gauge")
        _, landmarks = solve(options=dict(head_height_mm=210., crotch_height_mm=760., neck_width_mm=75.))
        for key in ("head_height_mm", "crotch_height_mm", "neck_width_mm"):
            self.assertEqual(landmarks["provenance"]["scalars"][key]["status"], "manual")
            self.assertEqual(landmarks["provenance"]["scalars"][key]["basis"], "manual_option")

    def test_revise_provenance_marks_edits_and_legacy(self):
        front = silhouette()
        side = silhouette(side=True, height=500)
        settings, info = solve(front, side)
        previous = info["provenance"]
        previous_before = deepcopy(previous)
        settings_before = deepcopy(settings)
        edits = dict(waist_width_mm=219., arm_angle_deg=72., arm_length_mm=680.,
                     shoulder_width_mm=354.)
        revised = revise(settings, edits)
        changed = {i for i in range(len(settings["torso"]))
                   if abs(settings["torso"][i][3] - revised["torso"][i][3]) > 1e-9}
        self.assertEqual(changed, {3, 4, 5, 6, 7, 8, 9})
        marked = revise_provenance(settings, edits, previous=previous)
        self.assertEqual(previous, previous_before)
        self.assertEqual(settings, settings_before)
        for i, row in enumerate(marked["torso"]):
            expected = previous["torso"][i]["width"]
            if i == 6:
                self.assertEqual(row["width"]["status"], "manual")
                self.assertEqual(row["width"]["basis"], "manual_gauge")
            elif i in changed:
                self.assertEqual(row["width"]["status"], "manual")
                self.assertEqual(row["width"]["basis"], "manual_gauge_interpolation")
            else:
                self.assertEqual(row["width"], expected)
            for key in ("depth", "center_x", "center_y"):
                self.assertEqual(row[key], previous["torso"][i][key])
        for key in ("arm_angle_deg", "arm_length_mm", "shoulder_width_mm"):
            self.assertEqual(marked["scalars"][key]["status"], "manual")
            self.assertEqual(marked["scalars"][key]["basis"], "manual_option")
        for key in ("head_height_mm", "crotch_height_mm", "neck_width_mm", "shoulder_z_mm"):
            self.assertEqual(marked["scalars"][key], previous["scalars"][key])
        for group in ("leg", "arm", "shoulder_profile"):
            self.assertEqual(marked[group], previous[group])
        legacy = revise_provenance(settings, edits)
        self.assertEqual(len(legacy["torso"]), 12)
        self.assertEqual(len(legacy["leg"]), 21)
        self.assertEqual(len(legacy["arm"]), 17)
        self.assertEqual(len(legacy["shoulder_profile"]), 4)
        for i, row in enumerate(legacy["torso"]):
            expected = "manual" if i == 6 or i in changed else "missing"
            self.assertEqual(row["width"]["status"], expected)
            for key in ("depth", "center_x", "center_y"):
                self.assertEqual(row[key]["status"], "missing")
                self.assertEqual(row[key]["basis"], "not_recorded")
                self.assertEqual(row[key]["reason"], "source_not_recorded")
        for key in ("head_height_mm", "crotch_height_mm", "neck_width_mm", "shoulder_z_mm"):
            self.assertEqual(legacy["scalars"][key]["status"], "missing")
            self.assertEqual(legacy["scalars"][key]["reason"], "source_not_recorded")
        for key in ("arm_angle_deg", "arm_length_mm", "shoulder_width_mm"):
            self.assertEqual(legacy["scalars"][key]["status"], "manual")
        for row in legacy["leg"]:
            for key in ("width", "depth", "center_x", "center_y"):
                self.assertEqual(row[key]["status"], "missing")
        for row in legacy["arm"]:
            for key in ("width", "depth", "center"):
                self.assertEqual(row[key]["status"], "missing")
        for bad in ({"unknown": 1}, {"waist_width_mm": 0}, {"arm_angle_deg": 10}):
            with self.assertRaises(ValueError):
                revise_provenance(settings, bad, previous=previous)
        self.assertEqual(previous, previous_before)
        self.assertEqual(settings, settings_before)

    def test_revise_provenance_rejects_malformed_previous(self):
        front = silhouette()
        side = silhouette(side=True, height=500)
        settings, info = solve(front, side)
        valid = info["provenance"]

        def changed(mutate):
            value = deepcopy(valid)
            mutate(value)
            return value

        bad = [
            [], "previous", 7,
            changed(lambda p: p.update(extra=1)),
            changed(lambda p: p.pop("leg")),
            changed(lambda p: p.__setitem__("scalars", None)),
            changed(lambda p: p["scalars"].pop("head_height_mm")),
            changed(lambda p: p["scalars"].__setitem__("head_height_mm", {
                "status": "made_up", "basis": "front_chin_scan",
                "direct": False, "reason": None})),
            changed(lambda p: p["scalars"]["head_height_mm"].__setitem__("basis", "free/path")),
            changed(lambda p: p["torso"][0]["width"].__setitem__("extra", 1)),
            changed(lambda p: p["torso"][0]["width"].pop("reason")),
            changed(lambda p: p["torso"][0].__setitem__("width", {
                "status": ["observed"], "basis": "proportion",
                "direct": False, "reason": None})),
            changed(lambda p: p["torso"][0]["width"].__setitem__("direct", 1)),
            changed(lambda p: p["torso"][0]["width"].__setitem__("direct", True)),
            changed(lambda p: p["torso"][0]["width"].__setitem__("reason", {"nested": "bad"})),
            changed(lambda p: p["torso"][0].__setitem__("width", [1, 2])),
            changed(lambda p: p["torso"][0].__setitem__("extra", 1)),
            changed(lambda p: p["torso"].pop()),
            changed(lambda p: p["leg"].__setitem__(0, None)),
            changed(lambda p: p.__setitem__("shoulder_profile", None)),
            changed(lambda p: p["arm"][0].pop("center")),
        ]
        for index, previous in enumerate(bad):
            with self.subTest(case=index):
                with self.assertRaises(ValueError):
                    revise_provenance(settings, {}, previous=previous)

    def test_merged_legs_are_estimated_not_observed(self):
        front = merged_silhouette()
        _, info = solve(front)
        self.assertIn("legs_merged", info["warnings"])
        merged = [row for row in info["provenance"]["leg"]
                  if row["width"]["basis"] == "front_legs_merged_half"]
        self.assertTrue(merged)
        for row in merged:
            self.assertEqual(row["width"]["status"], "estimated")
            self.assertEqual(row["width"]["reason"], "legs_merged")
            self.assertEqual(row["center_x"]["status"], "estimated")
            self.assertEqual(row["center_x"]["basis"],
                             "front_legs_central_half+clearance_clamp")
            self.assertFalse(row["width"]["direct"])

    def test_arm_width_single_side_is_not_bilateral(self):
        _, info = solve(single_arm_silhouette())
        bases = {row["width"]["basis"] for row in info["provenance"]["arm"]}
        self.assertIn("front_arm_width_single_side", bases)
        self.assertNotIn("front_arm_width_bilateral_average", bases)
        for row in info["provenance"]["arm"]:
            if row["width"]["basis"] == "front_arm_width_single_side":
                self.assertEqual(row["width"]["status"], "observed")
                self.assertEqual(row["width"]["reason"], "arm_overlap_or_clipping")
                self.assertFalse(row["width"]["direct"])

    def test_shoulder_line_fit_requires_actual_change(self):
        front = silhouette(90, height=520)
        original = character_body._View.level_shoulders

        def unchanged(view, width, z):
            return width, z

        character_body._View.level_shoulders = unchanged
        try:
            _, info = solve(front)
        finally:
            character_body._View.level_shoulders = original
        scalars = info["provenance"]["scalars"]
        self.assertNotEqual(scalars["shoulder_width_mm"]["basis"], "shoulder_line_fit")
        self.assertEqual(scalars["shoulder_z_mm"]["status"], "estimated")
        self.assertEqual(scalars["shoulder_z_mm"]["basis"], "neck_offset")

        def changed(view, width, z):
            return width * .9, z - 10.

        character_body._View.level_shoulders = changed
        try:
            _, info = solve(front)
        finally:
            character_body._View.level_shoulders = original
        scalars = info["provenance"]["scalars"]
        self.assertEqual(scalars["shoulder_width_mm"]["status"], "observed")
        self.assertEqual(scalars["shoulder_width_mm"]["basis"], "shoulder_line_fit")
        self.assertEqual(scalars["shoulder_z_mm"]["basis"], "shoulder_line_fit")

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
