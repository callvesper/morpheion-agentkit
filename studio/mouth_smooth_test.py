"""Controlled defects, feature-relative targeting and repeated stroke budgets."""
from unittest import TestCase

import numpy as np

from head_controls import change_features, change_proportions
from morpheion_core import json_io, surface_brush as brush
from morpheion_core.inspect_surface import graph, scan
from repair_cli import MOUTH_REGIONS, face_focus, select_face
from station import read_recipe
from storage import ROOT
from surface_test import patch


def portrait():
    return read_recipe(str(ROOT / "samples/head-detail.json"))


class Focus(TestCase):
    def test_moves_with_features(self):
        head = portrait()
        old = {name: face_focus(head, name)[0] for name in MOUTH_REGIONS}
        changes = change_proportions(head, {"下脸高度": -6., "口位高度": 1.})
        change_features(head, {"口宽": 4., "嘴角": 1.5})
        from morpheion_core.head_profile import shifts
        lift = shifts(changes)["下唇"]
        here = {name: face_focus(head, name)[0] for name in MOUTH_REGIONS}
        below = "below-lip"
        np.testing.assert_allclose(np.subtract(here[below], old[below]), [0, lift], atol=1.e-6)
        for sign, side in ((1, "+x"), (-1, "-x")):
            name = "mouth-corner" + side
            np.testing.assert_allclose(np.subtract(here[name], old[name]), [sign*2, lift+1.5], atol=1.e-6)
            cheek = here["lower-cheek" + side]
            self.assertGreater(cheek[0]*sign, here[name][0]*sign)
            self.assertGreater(cheek[1], here[name][1])
        _, guard = face_focus(head, below)
        seam = next(x for x in head["雕刻"] if x["名称"] == "唇缝")
        lines = np.array(seam["笔"][0]["线"])[:, :2]
        pts = np.vstack([lines, (lines[1:] + lines[:-1])*.5, list(here.values())])
        mask = brush.guard_weight(np.column_stack([pts[:, 0], np.zeros(len(pts)), pts[:, 1]]), guard)
        np.testing.assert_equal(mask[:-len(here)], 0)
        self.assertTrue(np.all(mask[-len(here):] > 0))

    def test_does_not_move_to_hidden_or_protected_site(self):
        head = portrait()
        p, f = patch(41, mode="short")
        p = p[:, [0, 2, 1]] + [0, -80, 85]
        # The nearer sheet hides the first. Both have a fold, and only one
        # vertex in each sheet is marked as a candidate.
        f = np.vstack([f, f + len(p)])
        index = len(p)//2
        front = len(p) + index
        p = np.vstack([p, p - [0, 1, 0]])
        flags = np.zeros(len(p), bool)
        fields = dict(valid=~flags, stable=flags.copy())
        fields["stable"][[index, front]] = True
        fields["angles"] = np.zeros((len(p), 2))
        for peak in (False, True):
            lock = flags.copy()
            args = [p, f, fields, head, "below-lip", 7., lock, peak]
            self.assertEqual(select_face(*args), front)
            lock[front] = True
            with self.assertRaises(ValueError):
                select_face(*args)


class Smooth(TestCase):
    def setUp(self):
        p, f = patch(41, mode="short")
        p = p[:, [0, 2, 1]] + [0, -80, 85]
        self.p, self.f, self.k = p, f, len(p)//2
        self.mesh = dict(v=p, f=f, 函数网格={"类型": "直建"})
        self.pen = brush.stroke(self.mesh, self.k, "平滑", 6., .35, 限移=.35)

    def test_crease_reduction_and_hard_locks(self):
        p, f = self.p, self.f
        _, guard = face_focus(portrait(), "below-lip")
        pen = dict(self.pen, face_region="below-lip", face_guard=guard)
        one = brush.apply(self.mesh, pen)[1]
        np.testing.assert_array_equal(one, brush.apply(self.mesh, dict(pen, smooth_passes=1))[1])
        pen["smooth_passes"] = 16
        more = brush.apply(self.mesh, pen)[1]
        rebuilt = json_io.loads(json_io.public_dumps(pen))
        np.testing.assert_array_equal(more, brush.apply(self.mesh, rebuilt)[1])

        def peak(points):
            fields = scan(points, f, fields=True)[1]
            return np.max(abs(fields["angles"][fields["valid"]]))

        self.assertGreater(peak(p), 10)
        self.assertLess(peak(more), peak(one) / 3)
        lock = brush.guard_weight(p, guard) == 0
        distances = np.linalg.norm(p-p[self.k], axis=1)
        self.assertTrue((lock & (distances < 6)).any())
        np.testing.assert_array_equal(p[lock | (distances >= 6)], more[lock | (distances >= 6)])
        with self.assertRaisesRegex(ValueError, "累计超出限移"):
            brush.apply(self.mesh, dict(pen, 限移=.02))

    def test_iteration_matches_repeated_full_mesh_reference(self):
        p, f = self.p, self.f
        edges, _, normals, bad, _ = graph(p, f)
        # The seam guard and a user pin stay fixed during every iteration.
        locked = bad | (np.arange(len(p)) == self.k-2)
        weights = np.maximum(0, 1 - np.linalg.norm(p-p[self.k], axis=1)/5)**2
        actual = brush.smooth_delta(p, edges, normals, weights, .3, 12, locked, 1.)
        moving = np.flatnonzero((weights > 0) & ~locked)
        neighbours = []  # Construct independently of the compact sparse solve.
        for i in moving:
            pairs = edges[(edges == i).any(1)]
            neighbours.append(pairs[pairs != i])
        scale = np.array([np.sum((p[ix] - p[i])**2, axis=1).mean() for i, ix in zip(moving, neighbours)])

        def projected_laplacian(points):
            return np.array([(points[ix].mean(0) - points[i]) @ normals[i]
                             for i, ix in zip(moving, neighbours)])

        baseline = scale * np.median(projected_laplacian(p) / scale)
        q = p.copy()
        for _ in range(12):
            heights = .3 * weights[moving] * (projected_laplacian(q) - baseline)
            q[moving] += normals[moving] * heights[:, None]
        np.testing.assert_allclose(actual, q-p, atol=2.e-12)

    def test_no_unbounded_iteration(self):
        for n in (True, 0, -1, 25, 2.5):
            with self.subTest(n=n), self.assertRaisesRegex(ValueError, "--passes"):
                brush.apply(self.mesh, dict(self.pen, smooth_passes=n))
        with self.assertRaisesRegex(ValueError, "--passes"):
            brush.apply(self.mesh, dict(self.pen, 约束笔="重塑", smooth_passes=3))

    def test_bounded_smooth_steps_respect_the_minimum_strength(self):
        from repair_cli import smooth_steps

        self.assertEqual(list(smooth_steps(1, .001)), [(1, .001)])
        self.assertEqual(list(smooth_steps(3, .003)), [(3, .003), (1, .003), (1, .0015)])
        self.assertEqual([n for n, _ in smooth_steps(24, 1.)], [24, 12, 6, 3, 1, 1, 1])
