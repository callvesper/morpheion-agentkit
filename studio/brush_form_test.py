"""Deliberate material relief, protected editing and character handoff."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

from morpheion_core import brush_form, json_io, recheck, surface_brush
from morpheion_core.atelier import component
from morpheion_core.loft import build
from surface_test import patch


class MaterialForm(unittest.TestCase):
    def test_profile_does_not_override_outline_or_displacement_limits(self):
        p, f = patch(41)
        p[:, 2] = 0.
        mesh = dict(v=p, f=f, 函数网格={'类型': '直建'})
        pen = surface_brush.stroke(mesh, len(p)//2, '推拉', 6., .05, form_profile=brush_form.PROFILE)
        _, q = surface_brush.apply(mesh, pen)
        self.assertAlmostEqual(q[len(p)//2, 2], .05)
        for change, reason in ((dict(保持轮廓=True), '轮廓保护'), (dict(限移=.01), '限移'),
                               (dict(约束笔='平滑'), '--form'), (dict(form_profile='other'), '--form')):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, reason):
                surface_brush.apply(mesh, dict(pen, **change))
        self.assertFalse(p[:, 2].any())

    def test_signed_turn_catches_a_reversed_crease_and_cannot_replace_repair(self):
        p, f = patch(41)
        p[:, 2] = .016*abs(p[:, 0])
        q = p.copy()
        center = len(p)//2
        q[center, 2] += .025
        moved = (q != p).any(1)
        with self.assertRaisesRegex(ValueError, '有向折角'):
            brush_form.measure_increment(p, q, f, moved, 6., 1.)
        for repair, smoothing in ((True, False), (False, True)):
            with self.assertRaisesRegex(ValueError, '不能用于修复或平滑'):
                recheck.evaluate(p, q, f, f, center, 6., ~moved, repair=repair, smoothing=smoothing, form=True)

    def test_walk_never_adds_a_cross_fold_or_island_link(self):
        p = np.array([[0,0,0], [1,0,0], [1,1,0], [0,1,0], [0,0,.01]], float)
        mesh = dict(v=p, faces=[[0,1,2,3]])
        edges = np.array([[0,1], [1,2], [2,3], [3,0], [0,2]])
        walk = brush_form.walk_edges(mesh, edges)
        np.testing.assert_array_equal(walk[-1], [1,3])
        self.assertNotIn(4, walk)
        p[3, 2] = 1.
        np.testing.assert_array_equal(brush_form.walk_edges(mesh, edges), edges)


@unittest.skipUnless(sys.platform == 'linux', 'Native C++ generator and Blender')
class SculptWorkflow(unittest.TestCase):
    def test_form_stroke_review_and_character_handoff(self):
        from character_integration_test import CharacterWorkflow, ROOT, command, read
        helper = CharacterWorkflow()
        helper.setUp()
        self.addCleanup(helper.doCleanups)

        def cli(*args, code=0):
            return json.loads(helper.execute([*command(ROOT), *args], code))

        head = cli('generate', 'head', '--preset', 'round', '--features', 'on', '--strength', '眉弓', '.7')
        src = Path(head['function_generation']['recipe_file']).read_bytes()
        original = build(component(json_io.loads(src))['形体'])[0]
        p = original['v']
        k = int(np.argmin(np.linalg.norm(p-[35.2,-80.8,122.8], axis=1)))
        args = ('brush', head['model_id'], 'push', str(k), '16', '.25')
        denied = cli(*args, code=2)
        self.assertNotIn('sculpt_id', denied)
        self.assertIn('--form', denied['form_hint'])
        result = cli(*args, '--form')
        self.assertTrue(result['review_required'])
        self.assertTrue(result['review_reasons'])
        if result['material_form']['surface_crossings']:
            self.assertIn('crossing', [w['kind'] for w in result['material_form']['witnesses']])
        self.assertAlmostEqual(result['stroke_displacement_mm'], .25, delta=1e-4)
        key = result['sculpt_id']
        review = cli('review', key, '--region')
        self.assertEqual(review['material_form'], result['material_form'])
        self.assertEqual(cli('layers', key, '--replay')['sculpt_id'], key)
        folder = helper.work/'smile'
        params = dict(eyes=dict(iris_blue=1.), pose=dict(Smile=.6, Mouth_Open=.5))
        final = helper.generate('--base', key, '--style', 'anime', '--params', json.dumps(params), '--output', folder)
        self.assertTrue(final['verified'] and final['review_required'])
        self.assertIn('sculpt_form_review', final['warnings'])
        shape = component(json_io.loads((folder/'Head.json').read_bytes()))['形体']
        self.assertEqual(shape['修形'][-1]['form_profile'], brush_form.PROFILE)
        q = build(shape)[0]['v']
        self.assertAlmostEqual(np.linalg.norm(q[k]-p[k]), .25, places=8)
        transfer = read(folder/'Measurements.json')['sculpt_transfer']
        self.assertEqual(transfer['retained_peak_shift_mm'], 0.)
        self.assertGreater(transfer['removed_vertices'], 0)
        self.assertEqual(Path(head['function_generation']['recipe_file']).read_bytes(), src)
