"""Front contour fitting: analytical targets, native recipe replay and cold evaluation."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

from contour_fit import fit_contour
from morpheion_core.atelier import change
from morpheion_core.json_io import public_dumps
from morpheion_core.loft import build
from runtime_paths import command, resolve


BASE = dict(截面=[[0, 40, 36], [60, 40, 36], [120, 40, 36]], 环点=32, 分段=48, 封口=True)
TARGETS = [[40, -19, 19], [60, -18, 19], [80, -19, 19]]


def fit(mesh, targets=TARGETS):
    return fit_contour(mesh, seed=1536, bounds=[20, 100], targets=targets,
                       pins=[512, 2560], tolerance=.01, limit=2.)


class Contour(unittest.TestCase):
    def test_prefer_width_for_symmetric_and_preserve_when_already_good(self):
        mesh, _ = build(BASE)
        for target, status in [([-19, 19], 'fitted'), ([-20, 20], 'unchanged')]:
            result, v = fit(mesh, [[60, *target]])
            self.assertEqual(result['status'], status)
            if status == 'fitted':
                self.assertEqual(result['mode'], 'width')
            else:
                self.assertNotIn('stroke', result)
            x = v[v[:, 2] == 60, 0]
            np.testing.assert_allclose([x.min(), x.max()], target)

    def test_joint_recut_replay_and_revoke(self):
        mesh, _ = build(BASE)
        original = mesh['v'].copy()
        report, v = fit(mesh)
        self.assertEqual(report['mode'], 'joint')
        self.assertFalse(report['independent_acceptance'])
        self.assertEqual(report['peak_before_mm'], 3.)
        self.assertEqual(report['trials']['width']['peak_mm'], .5)
        self.assertFalse(report['trials']['width']['passed'])
        self.assertEqual(report['trials']['joint']['between_mm'], [0.] * 4)
        self.assertEqual(report['trials']['joint']['protected_motion_mm'], [0., 0.])
        self.assertAlmostEqual(report['trials']['joint']['envelope']['peak_mm'], .004313535, places=8)
        self.assertEqual(report['trials']['joint']['outside_mm'], 0.)
        self.assertEqual(report['peak_after_mm'], 0.)
        self.assertEqual(report['trials']['joint']['movement_mm'], 2.)
        np.testing.assert_array_equal(v[:, 1:], original[:, 1:])
        np.testing.assert_array_equal(mesh['v'], original)
        recipe = change(BASE, None, [('加笔', report['stroke'])])
        replay, _ = build(recipe)
        np.testing.assert_array_equal(replay['v'], v)
        np.testing.assert_array_equal(replay['uv'], mesh['uv'])
        self.assertEqual(replay['faces'], mesh['faces'])
        restored, _ = build(change(recipe, None, [('去笔', 1)]))
        np.testing.assert_array_equal(restored['v'], original)

    def test_second_surface_cannot_supply_a_boundary(self):
        mesh, _ = build(BASE)
        v, f = mesh['v'], mesh['f']
        combined = dict(v=np.vstack((v, v+[7, -50, 0])), f=np.vstack((f, f+len(v))))
        result, retained = fit(combined)
        self.assertEqual(result['status'], 'missing')
        self.assertNotIn('stroke', result)
        np.testing.assert_array_equal(retained, combined['v'])

    def test_matching_but_open_band_is_not_accepted(self):
        mesh, _ = build(BASE)
        mesh['f'] = np.delete(mesh['f'], 3000, axis=0)
        report, retained = fit(mesh, [[60, -20, 20]])
        self.assertEqual(report['status'], 'blocked')
        self.assertNotIn('stroke', report)
        np.testing.assert_array_equal(retained, mesh['v'])

    def test_coarse_mesh_hits_every_probe_but_fails_between_probes(self):
        mesh, _ = build(dict(BASE, 分段=24))
        report, retained = fit_contour(mesh, seed=768, bounds=[20, 100], targets=TARGETS)
        self.assertEqual(report['status'], 'blocked')
        joint = report['trials']['joint']
        self.assertEqual(joint['peak_mm'], 0.)
        self.assertEqual(joint['between_mm'], [0.] * 4)
        self.assertAlmostEqual(joint['envelope']['peak_mm'], .016282547, places=8)
        np.testing.assert_array_equal(retained, mesh['v'])

    def test_width_only_cannot_erase_subtolerance_center_drift(self):
        mesh, _ = build(BASE)
        rows = [[z, -a+.009, a+.009] for z, a in ((40,19), (60,18.5), (80,19))]
        report, _ = fit(mesh, rows)
        trial = report['trials']['width']
        self.assertLess(trial['peak_mm'], .01)
        self.assertGreater(trial['envelope']['peak_mm'], .01)
        self.assertFalse(trial['passed'])
        self.assertEqual(report['mode'], 'joint')

    def test_irregular_spacing_matches_all_quarter_cuts_but_is_not_safe(self):
        stations = [-10., 30., 50., 70., 85., 130.]
        rings = np.r_[np.linspace(stations[:-1], stations[1:], 4, endpoint=False).T.ravel(), 130.]
        mesh, _ = build(dict(截面=[[float(z), 40, 36] for z in rings], 环点=16, 分段=1))
        report, _ = fit_contour(mesh, seed=128, bounds=[-10, 130],
                                targets=[[z, -18., 18.] for z in stations[1:-1]])
        self.assertEqual(report['status'], 'blocked')
        tr = report['trials']['width']
        self.assertEqual(tr['between_mm'], [0.] * 4)
        self.assertAlmostEqual(tr['envelope']['peak_mm'], .141056, places=5)

    def test_flat_triangle_and_invalid_axis(self):
        from head_sections import projected_bounds
        points = [[-10, 0, 5], [9, 0, 5], [0, 1, 5]]
        self.assertEqual(projected_bounds(points, [[0, 1, 2]], 5), (-10, 9))
        for axis, height in ((True, 5), (1., 5), (0, True)):
            with self.assertRaises(ValueError):
                projected_bounds(points, [[0, 1, 2]], height, axis=axis)


class ColdContour(unittest.TestCase):
    def test_exported_front_edges(self):
        # Do not call the fitting projection code in the independent readback.
        binary, python = resolve()
        root = Path(__file__).resolve().parent
        report, _ = fit(build(BASE)[0])
        recipe = change(BASE, None, [('加笔', report['stroke'])])
        with tempfile.TemporaryDirectory(prefix='contour ') as tmp:
            env = dict(os.environ, BLENDER=binary, MORPHEION_AGENTKIT_PYTHON=python,
                       MORPHEION_AGENTKIT_ISOLATED='1', MORPHEION_AGENTKIT_LOG='0',
                       BLENDER_USER_CONFIG=tmp, BLENDER_USER_SCRIPTS=tmp, TMPDIR=tmp)

            def run(*args):
                proc = subprocess.run(args, env=env, cwd=tmp, capture_output=True,
                                      encoding='utf-8', errors='replace', timeout=180)
                self.assertEqual(proc.returncode, 0, proc.stdout[-1200:]+proc.stderr[-500:])
                return proc.stdout

            path = Path(tmp) / 'fit.json'
            path.write_text(public_dumps(recipe), encoding='utf-8')
            result = json.loads(run(*command(root), 'export', path, 'fit.blend', '--verify'))
            self.assertTrue(result['verified'])
            self.assertEqual(result['cold_processes'], 2)
            run(binary, '-b', '--factory-startup', '-Y', '-t', '2', '--python-exit-code', '1',
                Path(tmp)/'fit.blend', '--python-expr', '''
import bpy, json
c = bpy.context
obj, = [o for o in c.scene.objects if o.type == 'MESH']
obj = obj.evaluated_get(c.evaluated_depsgraph_get())
unit = c.scene.unit_settings.scale_length * 1000
with open('points.json', 'w') as fp:
    json.dump([list((obj.matrix_world @ v.co)*unit) for v in obj.data.vertices], fp)
''')
            p = np.array(json.loads((Path(tmp)/'points.json').read_bytes()))
            for z, left, right in [[20, -20, 20], *TARGETS, [100, -20, 20]]:
                ring = p[np.isclose(p[:, 2], z, atol=1e-4, rtol=0)]
                self.assertEqual(len(ring), 32)
                np.testing.assert_allclose([ring[:, 0].min(), ring[:, 0].max(), np.ptp(ring[:, 1])],
                                           [left, right, 36], atol=.0001, rtol=0)
