"""Public generate character workflow with a fresh, independent Blender readback."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from character_body import measure
from character_body_test import silhouette
from character_mesh import assemble
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.loft import build
from quickview import png
from runtime_paths import command, resolve

ROOT = Path(__file__).resolve().parent
KEYS = ('Blink_L', 'Blink_R', 'Smile', 'Mouth_Open', 'Mouth_Corner_L', 'Mouth_Corner_R')
HEIGHT = 1712

# Read the delivered file independently of the exporter's transient packet and report.
READBACK = """
import bpy, numpy as np
skin = bpy.data.objects["Skin"].data
def array(values, prop, n=1, dtype=np.int32):
    data = np.empty(len(values)*n, dtype=dtype)
    values.foreach_get(prop, data)
    return data if n == 1 else data.reshape(-1, n)
keys = skin.shape_keys.key_blocks
data = {k.name: array(k.data, "co", 3, np.float32) for k in keys}
np.savez("readback.npz", indices=array(skin.loops, "vertex_index"),
         starts=array(skin.polygons, "loop_start"), **data)
"""


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(sys.platform == 'linux', 'Native C++ head generator')
class CharacterWorkflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='character 站姿 ')
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        binary, python = resolve()
        self.env = dict(os.environ, BLENDER=binary, MORPHEION_AGENTKIT_PYTHON=python,
                        MORPHEION_AGENTKIT_ISOLATED='1', MORPHEION_AGENTKIT_LOG='0',
                        BLENDER_USER_CONFIG=temp.name, BLENDER_USER_SCRIPTS=temp.name,
                        TMPDIR=temp.name, PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1')

    def execute(self, args, code=0):
        proc = subprocess.run(args, cwd=self.work, env=self.env, capture_output=True,
                              encoding='utf-8', errors='replace', timeout=300)
        self.assertEqual(proc.returncode, code, proc.stdout[-1800:] + proc.stderr[-900:])
        return proc.stdout

    def generate(self, *args, code=0):
        return json.loads(self.execute([*command(ROOT), 'generate', 'character', *args], code))

    def inputs(self):
        files = {}
        for side, h, name in ((False, 640, 'front.png'), (True, 500, 'side.png')):
            mask = silhouette(side=side, height=h)
            pixels = np.full((*mask.shape, 3), 255, np.uint8)
            pixels[mask] = [106, 121, 146]
            png(self.work / name, pixels)
            files[name] = digest(self.work / name)
        status = dict(pixel_provenance='FITTED', source='Analytic standing figures', files=files)
        (self.work / 'STATIC_ACCEPTANCE_STATUS.json').write_text(json.dumps(status), encoding='utf-8')
        return files

    def check_states(self, report):
        self.assertTrue(report['verified'])
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['cold_processes'], 2)
        self.assertEqual(tuple(report['geometry']['Skin']['keys']), KEYS)
        for part in report['geometry'].values():
            self.assertEqual((part['open_edges'], part['nonmanifold_edges'], part['winding_errors']), (0, 0, 0))
        states = report['states']
        self.assertEqual(len({states[k]['digest'] for k in ('Basis', *KEYS)}), 7)
        for state in states.values():
            self.assertFalse(state['contacts'] or state['intersections'] or state['degenerate'])
            self.assertAlmostEqual(state['span_mm'][2], HEIGHT, delta=.001)
        for side, other in (('L', 'R'), ('R', 'L')):
            blink = states['Blink_' + side]['gaps_mm']
            self.assertLess(blink['eye_' + side], .1)
            self.assertEqual(blink['eye_' + other], states['Basis']['gaps_mm']['eye_' + other])
        self.assertLess(states['Basis']['gaps_mm']['mouth'], states['Mouth_Open_half']['gaps_mm']['mouth'])
        self.assertLess(states['Mouth_Open_half']['gaps_mm']['mouth'], states['Mouth_Open']['gaps_mm']['mouth'])

    def check_order(self, original, draft, recipe, metrics):
        # A draft has no .blend. Rebuild its actual point/face arrays from its own
        # explicit head and body recipes and compare with the original cold scene.
        self.execute([self.env['BLENDER'], '-b', '--factory-startup', '-Y', '-t', '2',
                      '--python-exit-code', '1', original / 'character.blend', '--python-expr', READBACK])
        form = component(json_io.loads((draft / 'Head.json').read_bytes()))['形体']
        skin = assemble(build(form)[0], form['函数面']['格数'], metrics['measurements_mm'],
                        recipe['eyes'], recipe['mouth'], recipe['body'])[0][0]
        with np.load(self.work / 'readback.npz', allow_pickle=False) as cold:
            self.assertEqual(set(cold.files), {'indices', 'starts', 'Basis', *KEYS})
            faces = skin['f']
            np.testing.assert_array_equal(cold['indices'], [i for f in faces for i in f])
            np.testing.assert_array_equal(cold['starts'], np.cumsum([0] + list(map(len, faces[:-1]))))
            basis = cold['Basis']
            revised = np.asarray(skin['v'], np.float32) * .001
            np.testing.assert_array_equal(basis[:, 1:], revised[:, 1:])
            displacement = np.abs(basis[:, 0] - revised[:, 0]) * 1000
            levels = recipe['body']['torso']
            # Hermite tangents and two smoothing steps also reach the next
            # ring past a landmark. The measured hip and chest stay fixed.
            moved = displacement > 0.
            self.assertGreater(displacement.max(), 5.)
            self.assertGreater(basis[moved, 2].min() * 1000, recipe['body']['crotch_height_mm'])
            self.assertLess(basis[moved, 2].max() * 1000, recipe['body']['shoulder_z_mm'])
            beyond = (basis[:, 2] * 1000 < levels[2][0]) | (basis[:, 2] * 1000 > levels[10][0])
            self.assertLess(displacement[beyond].max(), .1)
            for key in KEYS:
                delta = np.asarray(skin['shapes'][key], np.float32) * .001 - revised
                np.testing.assert_array_equal(cold[key] - basis, delta)
            settings = read(original / 'Character.json')['body']
            measured = measure([dict(v=basis * 1000, f=faces)], settings)
            self.assertAlmostEqual(measured['height_mm'], HEIGHT, delta=.001)
            for error in measured['width_errors_mm'].values():
                self.assertAlmostEqual(error, 0., delta=.001)

    def test_standing_export_reuse_and_no_overwrite(self):
        files = self.inputs()
        first = self.work / 'original'
        controls = dict(eyes=dict(eye_z=150., eye_tip=2.), mouth=dict(z=95., width=34.),
                        nose=dict(nose_gain=.48), ears=dict(enabled=True))
        result = self.generate('--body-front', 'front.png', '--body-side', 'side.png',
                               '--height', str(HEIGHT), '--params', json.dumps(controls), '--output', first)
        self.assertTrue(result['verified'] and result['full_body'])
        self.assertGreater(result['generator_calls'], 0)
        self.assertEqual(tuple(result['expression_keys']), KEYS)
        self.assertEqual(result['sha256'], digest(first / 'character.blend'))
        self.check_states(read(first / 'Blender.json'))
        baseline = read(first / 'Measurements.json')
        for key, name in (('body_front', 'front.png'), ('body_side', 'side.png')):
            self.assertEqual(baseline['standing']['images'][key]['sha256'], files[name])
        body = baseline['body']
        self.assertEqual(body['projection_region'], 'full')
        self.assertAlmostEqual(body['height_mm'], HEIGHT)
        self.assertGreater(body['front_iou'], .90)
        self.assertGreater(body['side_iou'], .90)
        self.assertEqual(body['widths_mm'], baseline['standing']['observed_widths_mm'])
        self.assertGreaterEqual(baseline['joint']['shared_neck_vertices'], 100)
        before = {p.name: digest(p) for p in first.iterdir()}
        draft = self.work / 'edited'
        edits = dict(pose=dict(Smile=.6, Blink_L=.75), body=dict(waist_width_mm=219.))
        other = self.generate('--reuse', first, '--params', json.dumps(edits), '--draft', '--output', draft)
        self.assertTrue(other['draft'] and other['reused_body'] and other['reused_head'])
        self.assertFalse(other['verified'] or (draft / 'character.blend').exists())
        self.assertEqual(other['generator_calls'], 0)
        self.assertEqual(other['vertices'], result['vertices'])
        for folder in (first, draft):
            status = read(folder / 'STATIC_ACCEPTANCE_STATUS.json')
            self.assertEqual(status['pixel_provenance'], 'FITTED')
            for name in ('expressions.png', 'figure.png'):
                self.assertEqual(status['files'][name], digest(folder / name))
        self.assertNotEqual(digest(draft / 'expressions.png'), before['expressions.png'])
        self.assertNotEqual(digest(draft / 'figure.png'), before['figure.png'])
        recipe = read(draft / 'Character.json')
        start = read(first / 'Character.json')
        self.assertEqual(recipe['pose'], edits['pose'])
        for key in ('eyes', 'mouth', 'nose', 'ears', 'head', 'multiplier', 'preset'):
            self.assertEqual(recipe[key], start[key])
        for name in ('Head.json', 'Blank.json'):
            self.assertEqual(digest(draft / name), before[name])
        after = read(draft / 'Measurements.json')
        self.assertEqual(after['generator_calls'], 0)
        for field in ('eyes', 'mouth', 'joint', 'measurements_mm'):
            self.assertEqual(after[field], baseline[field])
        self.assertEqual(after['body']['widths_mm'], dict(body['widths_mm'], waist=219.))
        self.check_order(first, draft, recipe, after)
        error = self.generate('--draft', '--output', first, code=1)
        self.assertIn('--output', error['error_message'])
        self.assertEqual({p.name: digest(p) for p in first.iterdir()}, before)

    def test_invalid_requests_leave_no_output(self):
        dest = self.work / 'failed'
        for args in (('--body-side', 'side.png'), ('--height', '0'), ('--draft', '--glb'),
                     ('--params', '{"pose":{"Smile":1.1}}'),
                     ('--params', '{"body":{"waist_width_mm":-1}}'),
                     ('--params', '{"eyes":{"unknown":0}}')):
            with self.subTest(args=args):
                error = self.generate(*args, '--output', dest, code=1)
                self.assertTrue(error['error_message'])
                self.assertFalse(dest.exists())
                self.assertFalse(list(self.work.glob('.character-*')))


if __name__ == '__main__':
    unittest.main()
