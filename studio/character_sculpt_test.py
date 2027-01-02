"""Sculpted native head bases through the public character workflow."""
import json
from pathlib import Path
import shutil
import sys
import unittest

import numpy as np

from character_integration_test import ROOT, command, digest, read
from morpheion_core import json_io, surface_brush
from morpheion_core.atelier import change, component
from morpheion_core.loft import build


POSE = {'Smile': .6, 'Mouth_Open': .5}
CONTROLS = {'eyes': {'iris_blue': 1.}, 'pose': POSE}
CONFLICTS = (
    ('head', ('--params', json.dumps({'head': {'face_height_scale': .98}}))),
    ('nose', ('--params', json.dumps({'nose': {'nose_gain': .5}}))),
    ('ears', ('--params', json.dumps({'ears': {'ear_length': 30}}))),
    ('multiplier', ('--multiplier', '2')),
    ('fit', ('--fit', json.dumps({'chin_z': 80.}))),
)


@unittest.skipUnless(sys.platform == 'linux', 'Native C++ head generator')
class SculptBase(unittest.TestCase):
    def setUp(self):
        from character_integration_test import CharacterWorkflow

        helper = CharacterWorkflow()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        self.helper = helper
        self.work = helper.work

    def execute(self, args, code=0):
        return self.helper.execute(args, code)

    def generate(self, *args, code=0):
        return self.helper.generate(*args, code=code)

    def head(self):
        row = json.loads(self.execute([
            *command(ROOT), 'generate', 'head', '--preset', 'round', '--features', 'on',
            '--strength', '眉弓', '.7']))
        return row['function_generation']['recipe_file'], row['model_id']

    @staticmethod
    def shape(path):
        return component(json_io.loads(Path(path).read_bytes()))['形体']

    def test_sculpted_base_cold_open_and_identity(self):
        recipe, model_id = self.head()
        original = self.shape(recipe)
        brow, = [layer for layer in original['修形'][0]['雕刻'] if layer['名称'] == '眉弓']
        self.assertEqual(brow['强度'], .7)
        for name, base in (('recipe', recipe), ('code', model_id)):
            out = self.work / name
            result = self.generate(
                '--base', base, '--params', json.dumps(CONTROLS), '--output', str(out))
            with self.subTest(base=name):
                self.assertTrue(result['verified'])
                self.assertEqual(result['cold_processes'], 2)
                self.assertEqual(self.shape(out / 'Head.json'), original)
                record = read(out / 'Character.json')
                self.assertIn('sculpt_base', record)
                self.assertEqual(record['eyes']['iris_blue'], 1.)
                self.assertEqual(record['pose'], POSE)
                cold = read(out / 'Blender.json')
                self.assertEqual(cold['issues'], [])
                self.assertIn('Selected', cold['states'])
                self.assertNotEqual(cold['states']['Selected']['digest'],
                                    cold['states']['Basis']['digest'])

    def test_reuse_preserves_sculpt_and_refuses_conflicts(self):
        recipe, _ = self.head()
        initial = self.work / 'initial'
        self.generate('--base', recipe, '--params', json.dumps(CONTROLS),
                      '--draft', '--output', str(initial))
        original = read(initial / 'Character.json')
        shape = self.shape(initial / 'Head.json')
        posed = self.work / 'posed'
        pose = {'Smile': .9}
        self.generate('--reuse', str(initial), '--params', json.dumps({'pose': pose}),
                      '--draft', '--output', str(posed))
        changed = read(posed / 'Character.json')
        self.assertEqual(changed['pose'], pose)
        self.assertEqual(changed['sculpt_base'], original['sculpt_base'])
        self.assertEqual(changed['eyes'], original['eyes'])
        self.assertEqual(digest(posed / 'Head.json'), digest(initial / 'Head.json'))
        self.assertEqual(digest(posed / 'Blank.json'), digest(initial / 'Blank.json'))
        self.assertEqual(self.shape(posed / 'Head.json'), shape)

        for mode, source in (('base', recipe), ('reuse', str(initial))):
            option = '--base' if mode == 'base' else '--reuse'
            for label, extra in CONFLICTS:
                out = self.work / f'{mode}-{label}'
                with self.subTest(mode=mode, conflict=label):
                    self.generate(option, source, *extra, '--draft',
                                  '--output', str(out), code=1)
                    self.assertFalse(out.exists())

        broken = self.work / 'broken'
        shutil.copytree(initial, broken)
        (broken / 'Head.json').unlink()
        out = self.work / 'no-head'
        self.generate('--reuse', str(broken), '--draft', '--output', str(out), code=1)
        self.assertFalse(out.exists())

        del original['sculpt_base']
        (initial/'Character.json').write_text(json.dumps(original), encoding='utf-8')
        self.generate('--reuse', initial, '--draft', '--output', out, code=1)
        self.assertFalse(out.exists())

    def test_brushed_blank_adds_nose_and_ears_without_a_second_cheek_pass(self):
        row = json.loads(self.execute([*command(ROOT), 'generate', 'head', '--preset', 'round']))
        raw = json_io.loads(Path(row['function_generation']['recipe_file']).read_bytes())
        base = build(component(raw)['形体'])[0]
        k = int(np.argmin(np.linalg.norm(base['v']-[36.,-83.,124.], axis=1)))
        pen = surface_brush.stroke(base, k, '推拉', 12., .05, form_profile='material-v1')
        self.assertIn('UV', pen['定位'])
        edited = change(raw, None, [('加笔', pen)])
        source = self.work/'brushed.json'
        source.write_text(json_io.public_dumps(edited), encoding='utf-8')
        dest = self.work/'from-uv'
        result = self.generate('--base', source, '--style', 'anime', '--draft', '--output', dest)
        self.assertEqual(result['sculpt_base']['mode'], 'brush_then_features')
        shape = self.shape(dest/'Head.json')
        self.assertEqual(shape['修形'][0], pen)
        mesh = build(shape)[0]
        self.assertEqual(len(mesh['函数网格']['耳廓']), 2)
        self.assertAlmostEqual(np.linalg.norm(mesh['底面']['v'][k]-base['v'][k]), .05, places=7)
