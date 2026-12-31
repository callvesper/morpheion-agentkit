"""Checks on generated strips and unrelated two-axis poses, without a scene."""
from pathlib import Path
import tempfile
import unittest

import numpy as np

from morpheion_agentkit import stretch_relay
from morpheion_agentkit.coupled import activation, cross_edge, fold_gradient, turn
from morpheion_agentkit.lod_guard import hinges
from morpheion_agentkit.coupled_case import material, run, strip
from morpheion_agentkit.coupled_fit import Rows, Sample, parameters
from coupled_cli import command


class Coupled(unittest.TestCase):
    def setUp(self):
        self.spec, self.data = strip(True)
        self.rig = material(self.spec, self.data)

    def test_tilted_sequential_derivative(self):
        m = self.rig
        args = m.axes, m.centers, [62., -89.]
        v, jac = turn(m.rest, m.w, *args, jacobian=True)
        direction = np.random.default_rng(141).normal(size=m.w.shape)
        step = 1.e-6 * direction
        a, b = [turn(m.rest, m.w + sign * step, *args) for sign in (1, -1)]
        np.testing.assert_allclose((a - b) * 5.e5, np.einsum("nik,nk->ni", jac, direction), atol=1.e-8)

    def test_fold_and_both_principal_derivatives(self):
        m = self.rig
        q = self.data['poses'][12]
        d = np.random.default_rng(324).normal(size=q.shape)
        ids, g = fold_gradient(q, m.faces, m.edges, m.left, m.right)
        a, b = q + 1.e-6*d, q - 1.e-6*d
        np.testing.assert_allclose((m.folds(a) - m.folds(b))*5.e5, (g*d[ids]).sum((1,2)), atol=1.e-7)
        def difference(step):
            def physical(v):
                tri = v[m.faces]
                strain = (tri[:, 1:] - tri[:, :1]).transpose(0, 2, 1) @ m.inverse
                s = np.linalg.svd(strain, compute_uv=False)
                return np.stack((s[:, 1], s[:, 0], s.prod(1)))

            return (physical(q + step*d) - physical(q - step*d)) / (2 * step)

        # Remove second-order error near the nearly equal stretches at the strip ends.
        measured = (4 * difference(1.e-6) - difference(2.e-6)) / 3
        for i, options in enumerate([{}, {'upper': True}, {'area': True}]):
            grad = stretch_relay.derivative(q[m.faces], m.inverse, **options)
            np.testing.assert_allclose(measured[i], (grad*d[m.faces]).sum((1,2)), atol=2.e-8)
        with self.assertRaises(ValueError):
            stretch_relay.derivative(q[m.faces], m.inverse, area=True, upper=True)

    def test_equal_stretches_and_permutation(self):
        m = self.rig
        tri = m.rest[m.faces]
        lo = stretch_relay.derivative(tri, m.inverse)
        hi = stretch_relay.derivative(tri, m.inverse, upper=True)
        np.testing.assert_allclose(hi, lo, atol=1.e-12)
        np.testing.assert_allclose((lo * tri).sum((1,2)), 1., atol=1.e-12)
        np.testing.assert_allclose(hi.sum(1), 0., atol=1.e-12)

    def test_joint_activation_and_partition(self):
        spec = self.rig.channels
        multi = [*spec, spec[0], [*spec[0], *spec[1]]]
        x = np.linspace(-100., 100., 101)
        az, el = np.meshgrid(x, x)
        a = activation(multi, np.stack((az, el), axis=2))
        self.assertTrue((a >= 0.).all() and (a.sum(2) <= 1. + 1.e-12).all())
        self.assertFalse(a[az == 0.].any() or a[el == 0.].any())
        np.testing.assert_array_equal(activation(multi, [90., -90.]), [1., 0., 0., 0.])
        for bad in ([], [[[[0, 0], [0, 45]]]], [[[[-1, 10], [0, 40]]]], [[[[0, 270], [0, 1]]]]):
            with self.assertRaises(ValueError):
                activation(bad, [30.,10.])

    def test_box_simplex_and_immutable_rest(self):
        m = self.rig
        m.w[3] = [.7, .3]
        proposed = np.random.default_rng(713).normal(size=m.shape)
        x = m.project(proposed)
        self.assertLessEqual(abs(x).max(), m.bound + 1.e-12)
        self.assertEqual(np.count_nonzero(x[:,m.locked]), 0)
        self.assertTrue(np.all((m.w + x).sum(2) <= 1. + 1.e-12))
        for ab in ([0.,0.], [30., 20.], [90.,0.], [0.,-90.]):
            v = turn(m.rest, m.w, m.axes, m.centers, ab)
            np.testing.assert_array_equal(m.replay(v, ab, x), v)
        for k in (0, 3):
            invalid = x.copy()
            invalid[0, k] = .01
            with self.assertRaises(ValueError):
                m.check(invalid)

    def test_neighbour_is_resolved_after_saturation(self):
        r = Rows(2)
        r.add(np.array([[0, 1], [0, 1]]), np.array([[1., 1.], [1., 0.]]), np.array([1., -1.]), 1.)
        # The unconstrained answer (-1, 2) would leave the second point too far away.
        result = r.solve("numpy", lambda x: np.maximum(x, 0.))
        np.testing.assert_allclose(result, [0., 1.], atol=1.e-12)

    def test_material_slope_on_unequal_triangles(self):
        f = np.array([[0, 1, 2], [1, 0, 3]])
        edge, a, b, _ = hinges(f)
        p = np.array([[0., 0., 0.], [3., 0., 0.], [.3, .25, 0.], [2., -2., 0.]])
        k, c = cross_edge(p, f, edge, a, b)
        affine = p @ [2., -5., 1.] + 7.
        self.assertAlmostEqual(float((c * affine[k]).sum()), 0.)
        affine[2] += .05
        self.assertAlmostEqual(float((c * affine[k]).sum()), .2)

    def test_local_jump_guard_and_compression(self):
        m = self.rig
        sample = Sample(m, m.rest, [0., 0.], parameters(dict(jump=.02)))
        q = m.rest.copy()
        q[36, 0] += .1
        self.assertIn('jump_major', sample.read(q)['guard'])
        q[:, 1:] *= .5
        self.assertIn('compression', sample.read(q)['guard'])
        self.assertEqual(sample.read(m.rest)['guard'], [])

    def test_reserve_on_unseen_diagonals(self):
        recipe = dict(self.spec, 滑移mm=.3, 求解=dict(self.spec['求解'], fair=.1, jump=.04))
        _, r = run(recipe, self.data)
        self.assertEqual(r['state'], 'measured')
        self.assertLess(max(r['holdout']['after']['jump_increase'].values()), .04)

    def test_axial_transport_guard_and_replay(self):
        spec = dict(self.spec, 滑移mm=.25)
        pair = material(spec, self.data)
        fields, report = run(spec, self.data)
        self.assertEqual(report['state'], 'measured')
        self.assertGreater(report['max_slide_mm'], 0.)
        self.assertLessEqual(report['max_slide_mm'], .25)
        self.assertEqual(np.count_nonzero(fields[:, pair.locked]), 0)
        for original, ab in zip(self.data['poses'][::7], self.data['angles'][::7]):
            params = Sample(pair, original, ab, parameters())
            actual = pair.replay(original, ab, fields)
            np.testing.assert_array_equal(actual, params.evaluate(fields))
        with self.assertRaises(ValueError):
            material(spec, dict(self.data, centers=np.zeros((2,3))))
        with self.assertRaises(ValueError):
            bad = fields.copy()
            bad[0, 1, 2] = .26
            pair.check(bad)

    def test_calibration_and_holdouts(self):
        for skew in (False, True):
            recipe, data = strip(skew)
            before = {k:v.copy() for k,v in data.items()}
            delta, report = run(recipe, data)
            self.assertEqual(report['state'], 'measured')
            self.assertEqual(report['training']['before']['poses'], 2)
            self.assertEqual(report['holdout']['before']['poses'], 167)
            for label in ('training', 'holdout'):
                self.assertGreater(report[label]['before']['peak'], 1.50)
                self.assertLess(report[label]['after']['peak'], 1.50)
                self.assertEqual(report[label]['after']['failed'], 0)
                self.assertEqual(report[label]['after']['new'], 0)
            self.assertTrue(all(k['single'] == 0 for k in report['attribution']))
            self.assertFalse(delta[:, data['locked']].any())
            for k, v in before.items():
                np.testing.assert_array_equal(data[k], v)
            np.testing.assert_array_equal(run(recipe, data, replay=delta)[1]['all'], report['all'])

    def test_bad_solution_is_not_deployed(self):
        m = self.rig
        v = self.data['poses'][12]
        sample = Sample(m, v, [90.,-90.], parameters())
        trial = v.copy()
        trial[10, 2] += 2.5
        report = sample.read(trial)
        self.assertIn('move', report['guard'])
        self.assertIn('new', report['guard'])
        self.data['locked'] = np.arange(len(m.rest))
        delta, info = run(self.spec, self.data)
        self.assertEqual(info['state'], 'over')
        self.assertEqual(info['solve']['selected'], 0)
        self.assertFalse(delta.any())

    def test_rejected_arrays(self):
        for key, bad in [('locked', [0, 0]), ('locked', [10**6]), ('train', np.ones(169)),
                         ('angles', np.ones((169,2))), ('v', self.data['v'] * np.nan),
                         ('axes', np.ones((2,3))), ('weights', self.data['weights'] + 1.)]:
            with self.assertRaises(ValueError, msg=key):
                material(self.spec, {**self.data, key:np.array(bad)})
        with self.assertRaises(ValueError):
            run(dict(self.spec, 求解={'missing': True}), self.data)

    def test_portability_and_stale_replay(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)/'example'
            a, code = command(['--示例','--输出', str(root)])
            self.assertEqual(code, 0)
            with self.assertRaises(ValueError):
                command(['--示例','--输出',str(root)])
            b, code = command([str(root/'recipe.json'),'--重放',str(root/'weights.npz')])
            self.assertEqual(code, 0)
            self.assertEqual(a['all'], b['all'])
            with np.load(root/'input.npz') as original:
                data = dict(original)
            data['poses'][0, 1, 0] += .003
            np.savez(root/'input.npz', **data)
            with self.assertRaises(ValueError):
                command([str(root/'recipe.json'), '--重放', str(root/'weights.npz')])
