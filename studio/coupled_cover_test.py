"""Independent evidence for the two-axis interval screen, including a missed interior peak."""

from morpheion_core import json_io as json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from coupled_cli import command
from morpheion_core.coupled_case import material, run, strip
from morpheion_core.coupled_cover import Cover, screen


def hump():
    # All registered poses agree; an additive pair of ramps opens a peak at 45 degrees.
    p = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    spec = {'通道': [[[[0, 90], [0, 90]]]], '数据': 'input.npz'}
    data = {
        'v': p,
        'f': np.array([[0, 1, 2]]),
        'axes': np.eye(3)[:2],
        'centers': np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 0.0]]),
        'weights': np.zeros((3, 2)),
        'angles': np.array([[0.0, 0.0], [90.0, 90.0]]),
        'poses': np.stack([p, p]),
        'train': np.array([True, False]),
    }
    off = np.zeros((2, 2, 3, 3))
    off[:, 0, 1, 0] = [0.65, -0.65]
    extra = {'offsets': off, 'ramps': np.array([[[0.0, 45.0], [0.0, 20.0]], [[45.0, 90.0], [0.0, 20.0]]])}
    settings = {'区间': [[0.0, 90.0], [0.0, 90.0]], '分段': [1, 1], '附加位移': 'motion.npz'}
    return spec, data, settings, extra


class Coverage(unittest.TestCase):
    def test_checked_surface_and_tilted_axes(self):
        for tilt in (False, True):
            spec, data = strip(tilt)
            m = material(spec, data)
            fields, nominal = run(spec, data)
            check = {'区间': [[-90.0, 90.0]] * 2, '分段': [4, 4]}
            out = screen(m, fields, data, check, {}, 1.5)
            self.assertEqual(out['state'], 'bounded')
            self.assertGreater(out['upper'][0], nominal['all']['after']['peak'])
            self.assertLessEqual(out['upper'][0], 1.5)
            self.assertEqual(sum(n / 4 ** int(k) for k, n in out['by_level'].items()), len(m.faces) * 16)
            self.assertLess(out['input_error_mm'], 1.0e-11)
            self.assertGreater(len(out['by_level']), 1)
            self.assertGreater(out['evaluated_triangles'], len(m.faces) * 25)

    def test_corner_samples_alone_are_insufficient(self):
        spec, data, settings, extra = hump()
        m = material(spec, data)
        fields = np.zeros(m.shape)
        self.assertEqual(Cover(m, fields, **extra).mismatch(data['angles'], data['poses']), 0.0)
        sparse = screen(m, fields, data, dict(settings, 细分深度=0), extra, 1.5)
        self.assertEqual(sparse['state'], 'unresolved')
        self.assertIsNone(sparse['upper'])
        self.assertIsNotNone(sparse['incomplete'])
        out = screen(m, fields, data, settings, extra, 1.5)
        self.assertEqual(out['state'], 'over')
        self.assertAlmostEqual(out['sampled'][0], 1.65)
        self.assertEqual(out['sampled'][1], 45.0)
        self.assertIsNone(out['upper'])

    def test_additive_fields_competing_gates_and_slide(self):
        spec, data = strip(True)
        spec.update(滑移mm=0.2, 通道=[[[[20, 60], [5, 90]], [[55, 90], [10, 55]]], [[[0, 80], [0, 80]]]])
        m = material(spec, data)
        rng = np.random.default_rng(212)
        d = m.project(rng.uniform(-0.001, 0.001, m.shape))
        off = rng.uniform(-0.01, 0.01, (1, 2, len(m.rest), 3))
        cover = Cover(m, d, ramps=np.array([[[15.0, 60.0], [-30.0, -60.0]]]), offsets=off)
        for x, y in [(23.0, 24.0), (60.0, 12.0), (70.0, 60.0), (18.0, -60.0), (58.0, 53.0), (87.0, 35.0)]:
            box = ((x - 1.0, x + 1.0), (y - 2.0, y + 2.0))

            def lengths(a, b):
                raw = cover.project((a, b), baseline=True)
                target = m.replay(raw, (a, b), d)
                np.testing.assert_allclose(cover.project((a, b)), target, atol=1.0e-12, rtol=0.0)
                return m.window.values(target, precise=True)[1]

            high = np.maximum.reduce([lengths(a, b) for a in box[0] for b in box[1]])
            upper = high + cover.effect(box)
            for _ in range(6):
                inner = lengths(rng.uniform(*box[0]), rng.uniform(*box[1]))
                self.assertLess(np.max(inner - upper), 1.0e-10)

    def test_mismatch_and_invalid_bounds_are_rejected(self):
        spec, data, settings, extra = hump()
        m = material(spec, data)
        f = np.zeros(m.shape)
        different = {**data, 'poses': data['poses'].copy()}
        different['poses'][0, 1, 1] = 0.005
        with self.assertRaisesRegex(ValueError, '0.001'):
            screen(m, f, different, settings, extra, 1.5)
        for variant in (
            {'上界': 1.5001},
            {'分段': [1, 0]},
            {'细分深度': -1},
            {'区间': [[-75, 90], [10, 1]]},
            {'区间': [[50, np.nan], [20, 50]]},
            {'区间': [[-10, 185], [0, 90]]},
            {'未知': 5},
        ):
            with self.assertRaises(ValueError):
                screen(m, f, data, dict(settings, **variant), extra, 1.5)
        for invalid in (
            {},
            {'ramps': extra['ramps']},
            dict(extra, offsets=np.zeros((1, 2, 3, 3))),
            dict(extra, ramps=np.zeros((2, 2, 2))),
        ):
            with self.assertRaises(ValueError):
                screen(m, f, data, settings, invalid, 1.5)

    def test_cli_reports_hidden_overrun_and_readback(self):
        spec, data, settings, extra = hump()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            np.savez(root / 'input.npz', **data)
            np.savez(root / 'motion.npz', **extra)
            scenario = root / 'recipe.json'
            scenario.write_text(json.dumps(spec))
            request = root / 'bounds.json'
            for depth, state in ((0, 'unresolved'), (3, 'over')):
                request.write_text(json.dumps(dict(settings, 细分深度=depth)))
                args = [str(scenario), '--量尺', '--包络', str(request), '--输出', str(root / state)]
                result, code = command(args)
                self.assertEqual(result['sample_state'], 'measured')
                self.assertEqual(result['state'], state)
                self.assertEqual(code, 2)
                stored = json.loads((root / state / 'result.json').read_text())
                self.assertEqual(stored['envelope']['state'], state)
            request.write_text(json.dumps(dict(settings, 区间=[[0, 20], [0, 20]], 分段=[5, 5])))
            result, code = command([str(scenario), '--量尺', '--包络', str(request)])
            self.assertEqual(result['envelope']['state'], 'bounded')
            self.assertEqual(code, 0)
