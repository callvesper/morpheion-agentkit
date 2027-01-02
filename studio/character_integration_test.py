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
        sources = start['body_provenance']
        self.assertEqual(sources, baseline['standing']['provenance'])
        waist = start['body']['gauges']['waist']
        self.assertEqual(sources['torso'][waist]['width']['status'], 'observed')
        self.assertEqual(recipe['body_provenance']['torso'][waist]['width']['status'], 'manual')
        self.assertEqual(recipe['body_provenance']['leg'], sources['leg'])
        for key in ('eyes', 'mouth', 'nose', 'ears', 'head', 'multiplier', 'preset'):
            self.assertEqual(recipe[key], start[key])
        for name in ('Head.json', 'Blank.json'):
            self.assertEqual(digest(draft / name), before[name])
        after = read(draft / 'Measurements.json')
        self.assertEqual(after['standing']['provenance'], recipe['body_provenance'])
        self.assertEqual(after['standing']['images'], {})
        self.assertEqual(after['generator_calls'], 0)
        for field in ('eyes', 'mouth', 'joint', 'measurements_mm'):
            self.assertEqual(after[field], baseline[field])
        self.assertEqual(after['body']['widths_mm'], dict(body['widths_mm'], waist=219.))
        self.check_order(first, draft, recipe, after)
        error = self.generate('--draft', '--output', first, code=1)
        self.assertIn('--output', error['error_message'])
        self.assertEqual({p.name: digest(p) for p in first.iterdir()}, before)

    def test_anime_lids_from_draft_to_cold_blinks(self):
        base, posed = self.work/'study', self.work/'eye-study'
        self.generate('--style', 'anime', '--draft', '--output', base)
        eyes = dict(upper_lid_z=-1.5, lower_lid_z=.2, lid_corner_z=-1., lower_lid_sweep=-.4,
                    lid_taper=.3, pupil_width_ratio=.28, pupil_height_ratio=.38, pupil_glint_deg=90.)
        result = self.generate('--reuse', base, '--params', json.dumps(dict(eyes=eyes)), '--output', posed)
        self.assertTrue(result['verified'] and result['reused_head'])
        cold = read(posed/'Blender.json')
        self.assertEqual(cold['issues'], [])
        self.assertEqual(cold['cold_processes'], 2)
        states = cold['states']
        self.assertEqual(len(states), 11)
        for side in ('L', 'R'):
            gap = 'eye_'+side
            self.assertAlmostEqual(states['Basis']['gaps_mm'][gap], 24.3, delta=.001)
            self.assertAlmostEqual(states['Blink_'+side]['gaps_mm'][gap], .024, delta=.001)
        for state in states.values():
            self.assertFalse(state['contacts'] or state['intersections'] or state['degenerate'])

    def test_partial_contours_keep_ears_and_replay_the_selected_sheet(self):
        from character_image_test import portrait
        from character_contour import revise
        png(self.work/'front.png', portrait()[0])
        (self.work/'STATIC_ACCEPTANCE_STATUS.json').write_text(json.dumps(dict(
            pixel_provenance='FITTED', source='Analytic face fixture',
            files={'front.png': digest(self.work/'front.png')})), encoding='utf-8')
        front = dict(size_px=[400,500], center_x=200, crown_y=30, chin_y=470,
                     eyes=[[104,250,164,280],[236,250,296,280]], mouth=[176,365,224])

        def generate(name, style, contour, *args, code=0):
            marks = dict(format='morpheion/observations/1', front=front, contour=contour)
            return self.generate('--front', 'front.png', '--observations', json.dumps(marks),
                                 '--style', style, '--output', self.work/name, *args, code=code)['contour']

        # These targets refer to the full envelope, not the isolated cheek.
        old = dict(bounds_y_px=[330,417], rows_px=[[363,76,326.5],[374,83.25,319.25],
                   [385,91.75,311]], tolerance_mm=.13)
        failed = generate('refuse', 'neutral', old, '--draft', code=2)
        self.assertEqual(failed['status'], 'blocked')
        self.assertFalse((self.work/'refuse').exists())
        self.assertEqual(failed['trials'], {})
        self.assertTrue(failed['budget']['exceeded'])
        self.assertEqual(failed['budget']['scope'], 'outline')
        self.assertEqual({r['role'] for row in failed['sections']['multiple'] for r in row['rings']},
                         {'surface', 'ear_L', 'ear_R'})
        # Different measurements: move the lower cheek only, leaving stationary
        # knots below both welded roots; separately select a chin below its merger.
        for style, target, bounds, rows in (
                ('neutral', 'face', [358,427], [[363,74.745,327.113],[374,81.899,319.926],
                                               [386,91.019,311.067],[400,102.975,299.095]]),
                ('anime', 'front', [454,468], [[458,169.708,230.292],[462,176.948,223.052],
                                               [466,184.093,215.907]])):
            with self.subTest(target=target):
                folder = self.work/target
                result = generate(target, style, dict(target=target, bounds_y_px=bounds,
                                  rows_px=rows, limit_mm=2., tolerance_mm=.13))
                self.assertEqual((result['target'], result['status']), (target, 'fitted'))
                self.assertLess(result['assembled_peak_mm'], .13)
                self.assertTrue(read(folder/'Blender.json')['verified'])
                self.assertIn('contour_partial_target', read(folder/'Result.json')['warnings'])
                evidence = read(folder/'Measurements.json')['contour']
                self.assertGreater(evidence['ear_guard_vertices'], 0)
                self.assertEqual(evidence['trials'][evidence['mode']]['guard_motion_mm'], 0.)
                full = evidence['assembled'][-1]['outline_mm']
                self.assertGreater(full[1]-evidence['targets_mm'][-1][2], 5.)
                # Verify ear, root and incident polygons by native ID, independently
                # of the masks emitted by the contour fitter.
                mesh = build(component(json_io.loads((folder/'Head.json').read_bytes()))['形体'])[0]
                recipe = read(folder/'Character.json')
                fitted, _, _ = revise(mesh, None, recipe['contour'])
                for ear in mesh['函数网格']['耳廓']:
                    root = set(ear['根环'])
                    guard = list(range(ear['首点'], ear['末点']+1))
                    guard.extend(i for face in mesh['faces'] if root.intersection(face) for i in face)
                    np.testing.assert_array_equal(fitted['v'][guard], mesh['v'][guard])
                if target == 'face':
                    # Selecting the face never grants permission to drag the seam.
                    request = recipe['contour']['request']
                    request['targets'][-1][1] += .5
                    kept, record, refusal = revise(mesh, request, None)
                    self.assertIsNone(record)
                    self.assertIs(kept, mesh)
                    self.assertEqual(refusal['status'], 'blocked')
                    self.assertGreater(refusal['trials']['joint']['guard_motion_mm'], 0.)
                replay = self.work/(target+'-again')
                repeated = self.generate('--reuse', folder, '--output', replay, '--draft')
                self.assertTrue(repeated['contour']['replayed'])
                self.assertEqual(digest(replay/'Character.json'), digest(folder/'Character.json'))

    def test_explicit_cold_generation_repeat_and_revoke(self):
        from character_image_test import portrait
        pixels, mask, _ = portrait()
        noisy = pixels.copy()
        noisy[~mask] = np.random.default_rng(17).integers(0, 256, ((~mask).sum(), 3), dtype=np.uint8)
        png(self.work/'front.png', pixels)
        png(self.work/'noisy.png', noisy)
        inputs = {name:digest(self.work/name) for name in ('front.png','noisy.png')}
        (self.work/'STATIC_ACCEPTANCE_STATUS.json').write_text(json.dumps(dict(
            pixel_provenance='FITTED', source='Analytic face fixture', files=inputs)), encoding='utf-8')
        marks = dict(format='morpheion/observations/1',
                     front=dict(size_px=[400,500], center_x=200, crown_y=30, chin_y=470,
                                eyes=[[104,250,164,280],[236,250,296,280]], mouth=[176,365,224]),
                     contour=dict(bounds_y_px=[330,417], rows_px=[[363,76,326.5],
                                  [374,83.25,319.25],[385,91.75,311]], tolerance_mm=.13))
        args = ['--observations', json.dumps(marks), '--params', '{"ears":{"enabled":false}}']
        runs = [self.work/name for name in ('first','repeat','noisy','replay','undo')]
        first, repeat, changed, replay, undo = runs
        for out in (first, repeat):
            result = self.generate('--front', 'front.png', *args, '--output', out)
            self.assertFalse(result['independent_acceptance'])
            self.assertTrue(result['verified'])
            self.assertGreater(result['generator_calls'], 0)
        self.generate('--front','noisy.png', *args, '--draft','--output',changed)
        original = {p.name:digest(p) for p in first.iterdir()}
        result = self.generate('--reuse', first, '--output', replay)
        self.assertEqual(result['generator_calls'], 0)
        self.assertTrue(result['verified'])
        for folder in (repeat, changed, replay):
            for name in ('Blank.json', 'Head.json', 'Character.json'):
                self.assertEqual(digest(folder/name), original[name], (folder.name, name))
            r = read(folder/'Measurements.json')['contour']
            self.assertEqual(r['status'], 'fitted')
            self.assertEqual(r['replayed'], folder == replay)
            self.assertLessEqual(r['assembled_peak_mm'], .13)
        def states(folder):
            return {k:v['digest'] for k,v in read(folder/'Blender.json')['states'].items()}
        self.assertEqual(states(first), states(repeat))
        self.assertEqual(states(first), states(replay))
        self.generate('--reuse', replay, '--drop-contour','--draft','--output', undo)
        unedited = read(undo/'Character.json')
        self.assertNotIn('contour', unedited)
        self.assertEqual(digest(undo/'Head.json'), original['Head.json'])
        self.assertNotEqual(digest(undo/'expressions.png'), original['expressions.png'])
        baseline = self.work/'no-contour'
        plain = {k:v for k,v in marks.items() if k != 'contour'}
        self.generate('--front','front.png','--observations',json.dumps(plain),*args[2:],
                      '--draft','--output',baseline)
        for name in ('Character.json', 'Head.json', 'expressions.png'):
            self.assertEqual(digest(baseline/name), digest(undo/name), name)
        refused = self.work/'refused'
        self.generate('--reuse',first,'--params','{"nose":{"nose_gain":0.31}}',
                      '--draft','--output',refused,code=1)
        self.assertFalse(refused.exists())
        marks['contour']['rows_px'][0][1] = None
        failure = self.generate('--front','front.png','--observations',json.dumps(marks),
                                '--draft','--output',refused,code=2)
        self.assertEqual(failure['contour']['status'], 'missing')
        self.assertFalse(refused.exists())
        self.assertEqual({p.name:digest(p) for p in first.iterdir()}, original)

    def test_side_iris_without_front_eyes_keeps_depth_unobserved(self):
        self.inputs()
        size = lambda name: list(map(int, np.frombuffer((self.work/name).read_bytes()[16:24], dtype='>u4')))
        marks = dict(format='morpheion/observations/1',
                     front=dict(size_px=size('front.png'), center_x=90, crown_y=30, chin_y=470),
                     side=dict(size_px=size('side.png'), crown_y=30, chin_y=470,
                               facing='left', nose=[40,330], lip=[60,370], iris=[90,268]))
        target = self.work/'side-only'
        self.generate('--front','front.png','--side','side.png','--observations',json.dumps(marks),
                      '--draft','--output',target)
        r = read(target/'Measurements.json')
        self.assertIn('eyes_unobserved', r['warnings'])
        self.assertEqual(r['eye_recess_mm'], 0.)
        self.assertNotIn('pre_cut_estimate_mm', r['reference']['profile'])

    def test_invalid_requests_leave_no_output(self):
        dest = self.work / 'failed'
        for args in (('--body-side', 'side.png'), ('--height', '0'), ('--draft', '--glb'),
                     ('--observations','{}'), ('--drop-contour',),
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
