"""Offline body fitting from analytic silhouettes only. No personal images or fitted characters."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from portrait_body import fit
from portrait_cli import run_node
from quickview import png
from storage import sha


def reference(path, profile):
    """Draw an independent symmetric A-stance and its side silhouette on a white ground."""
    y, x = np.ogrid[:640, :640]
    mask = ((x-320)/37)**2 + ((y-65)/42)**2 <= 1

    def limb(x0, y0, x1, y1, radius):
        u, v = x1-x0, y1-y0
        t = np.clip(((x-x0)*u + (y-y0)*v) / (u*u+v*v), 0, 1)
        mask[:] |= (x-x0-t*u)**2 + (y-y0-t*v)**2 <= radius**2

    limb(320, 96, 320, 150, 12)
    levels = [130, 148, 188, 235, 294, 333]
    if profile:
        left, right = [296, 294, 295, 296, 278, 290], [343, 346, 365, 346, 355, 357]
        limb(318, 314, 334, 448, 24)
        limb(334, 448, 314, 596, 15)
        limb(313, 600, 360, 601, 12)
    else:
        left = [289, 269, 279, 288, 273, 286]
        right = [640-n for n in left]
        for sign in (-1, 1):
            limb(320+sign*46, 150, 320+sign*105, 212, 14)
            limb(320+sign*105, 212, 320+sign*161, 270, 11)
            limb(320+sign*161, 270, 320+sign*182, 291, 8)
            limb(320+sign*22, 313, 320+sign*31, 459, 19)
            limb(320+sign*31, 458, 320+sign*35, 596, 13)
            limb(320+sign*35, 600, 320+sign*48, 603, 11)
    mask |= ((y >= levels[0]) & (y <= levels[-1]) &
             (x >= np.interp(y, levels, left)) & (x <= np.interp(y, levels, right)))
    pixels = np.full((640, 640, 3), 255, np.uint8)
    pixels[mask] = [30, 40, 50]
    png(path, pixels)
    path.with_suffix('.json').write_text(json.dumps(dict(pixel_provenance='FITTED', sha256=sha(path))))


def read(path):
    return json.loads(Path(path).read_bytes())


class Body(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.face = self.root / 'Face.json'
        self.face.write_text(json.dumps({'format':'face-lab/v1', 'parameters':{'ears':1}}))

    def test_reject_unspecified_paths_or_untrusted_commands(self):
        for settings in (
                {'method':'curve'}, {'method':'curve', 'side':'only.png'},
                {'method':'classic', 'front':'front.png'}, {'method':'classic', 'rigged':True},
                {'method':'curve', 'python':'other.py'}, {'method':'curve', 'model':'weights.onnx'},
                {'height_cm':-1}, {'rigged':1}, {'height_cm':162, 'params':{'heightCm':158}},
                {'params':{'__proto__':{}}}, {'method':'curve', 'observations':{'front':{}, 'side':[]}}):
            dest = self.root / 'result'
            with self.subTest(body=settings), self.assertRaises(ValueError):
                fit(self.face, dest, settings, self.fail)
            self.assertFalse(dest.exists())
        with self.assertRaises(ValueError):
            fit(self.face, self.root, {}, self.fail)

    def test_reject_symlink(self):
        link = self.root / 'linked.json'
        try:
            link.symlink_to(self.face)
        except OSError:
            self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError):
            fit(link, self.root / 'result', {'method':'classic'}, self.fail)

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_classic_measured_height_and_ratio(self):
        result = fit(self.face, self.root / 'classic', dict(method='classic', height_cm=165,
                     params=dict(rib=.95, waist=1.01)), run_node)
        saved, report = read(result['fit_file']), read(result['report_file'])
        self.assertNotIn('topology', saved)
        self.assertNotIn('pose', saved)
        self.assertEqual(saved['body'], dict(heightCm=165, rib=.95, waist=1.01))
        for name in ('low', 'final'):
            stage = result['stages'][name]
            self.assertAlmostEqual(stage['dimensions']['heightCm'], 165)
            self.assertEqual(report['stages'][name]['applied']['rib'], .95)
            self.assertNotIn('rigged_glb', stage)
            self.assertEqual(stage['sha256']['obj'], sha(Path(stage['obj'])))

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_invalid_guides(self):
        front = dict(points=dict(crown=[200, 10], chin=[200, 80], ground=[200, 510]))
        for bad in (dict(front, direction=0), dict(front, covered=['headwear']),
                    dict(front, curves={'Neck':{'points':[[12, 30, 1.1], [14, 40]]}}),
                    dict(front, widths={'waist':[0]}), dict(front, file='other.json')):
            with self.subTest(obs=bad), self.assertRaises(ValueError):
                fit(self.face, self.root / 'invalid', dict(method='curve', observations={'front':bad}), run_node)
            self.assertFalse((self.root / 'invalid').exists())

    @unittest.skipUnless(shutil.which('node'), 'requires Node')
    def test_standing_pair_and_expression_replay(self):
        front, side = self.root / 'front.png', self.root / 'side.png'
        reference(front, False)
        reference(side, True)
        dest = self.root / 'body'
        result = fit(self.face, dest, dict(method='curve', front=str(front), side=str(side), rigged=True,
                                           height_cm=165, topology='fixed', stance='A'), run_node)
        self.assertEqual(result['fit_mode'], 'surface-first')
        self.assertEqual(result['topology'], 'fixed')
        self.assertGreater(result['curve_fit']['after']['matched'], 50)
        self.assertLessEqual(result['curve_fit']['after']['relative'], result['curve_fit']['before']['relative']+.0005)
        for view, count in (('front', 15), ('side', 14)):
            row = result['views'][view]
            self.assertEqual(row['guide_count'], count)
            self.assertGreater(row['silhouette_iou'], .5)
            overlay = Path(row['overlay']).read_text()
            self.assertIn('<svg ', overlay)
            self.assertNotIn('href', overlay)
            self.assertNotIn(str(self.root), overlay)
        saved = read(result['fit_file'])
        self.assertTrue({'topology', 'body', 'pose', 'sidePose'} <= saved.keys())
        self.assertEqual(len(saved['body']['contour']), 85)
        self.assertNotIn(str(self.root), json.dumps(saved))
        # No original pictures are available during replay.
        front.unlink()
        side.unlink()
        for name in ('low', 'final'):
            stage = result['stages'][name]
            self.assertEqual(stage['joints'], 125)
            self.assertAlmostEqual(stage['dimensions']['heightCm'], 165)
            self.assertTrue(Path(stage['rigged_glb']).is_file())
            self.assertTrue(Path(stage['profile_glb']).is_file())
            run_node('expressions.cjs', ['Fit.json', name+'.json', name, 'body', '{"expressions":false}'], dest)
            replay = read(dest / (name+'.json'))
            self.assertEqual(len(replay['rig']['joints']), stage['joints'])
            points = [list(map(float, row.split()[1:])) for row in Path(stage['obj']).read_text().splitlines()
                      if row.startswith('v ')]
            np.testing.assert_allclose(replay['objects'][0]['v'], points, atol=5.1e-10, rtol=0)
