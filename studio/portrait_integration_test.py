"""Exercise the public portrait command and its self-contained review files."""
from base64 import b64decode
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from cli import main, write_json
from interface import dispatch
from portrait_cli import LAB, editor
from quickview import png
from runtime_paths import resolve
from storage import sha


def read(path):
    return json.loads(Path(path).read_bytes())


def command(*args):
    data, status = dispatch(['generate', 'portrait', *map(str, args)], main)
    if status:
        raise AssertionError(str(data)[:500])
    return json.loads(write_json(data, False))


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.includes = []

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag in ('script', 'iframe', 'link', 'object') and fields.keys() & {'src','href','data'}:
            self.includes.append(tag)
        if fields.get('id') == 'unexpected-content':
            self.includes.append(tag)


@unittest.skipUnless(shutil.which('node'), 'requires Node')
class Portrait(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='portrait 复验 '))).resolve()
        self.out = self.root / '出图'
        self.enterContext(patch.dict(os.environ, BLENDER=resolve()[0], MORPHEION_AGENTKIT_LOG='0'))

    def check_page(self, path):
        html = Path(path).read_text(encoding='utf8')
        doc = Markup()
        doc.feed(html)
        self.assertFalse(doc.includes)
        for marker in ('/*DATA*/', '/*MODEL*/', '/*FIT*/', str(self.root), str(LAB), '.portrait-'):
            self.assertFalse(marker in html or json.dumps(marker, ensure_ascii=True)[1:-1] in html, marker)
        self.assertTrue("default-src 'none'" in html)
        return html

    def check_publish(self, result):
        root = Path(result['portrait_dir'])
        manifest = read(root / 'STATIC_ACCEPTANCE_STATUS.json')
        self.assertEqual(manifest['pixel_provenance'], 'FITTED')
        for name, digest in manifest['files'].items():
            self.assertEqual(sha(root / name), digest, name)
        self.assertIn('toyxyz', Path(result['credits']).read_text(encoding='utf8'))
        self.assertFalse((root / 'input.json').exists())
        self.assertFalse((root / 'face.rgba').exists())
        self.assertNotIn('.portrait-', Path(result['result_file']).read_text(encoding='utf8'))
        page = self.check_page(result['editor_file'])
        # Decode the exact payload used offline without running input-derived JS.
        payload, _ = json.JSONDecoder().raw_decode(page.rsplit('\nconst source=', 1)[1])
        if 'fitted_mesh' not in result:
            self.assertNotIn('objects', payload)
            return
        self.assertTrue(payload['job'] == read(result.get('edit_file', result['observations'])))
        self.assertEqual(payload['report']['warnings'], result['fit_warnings'])
        self.assertTrue(payload['overlay'] == read(root/'face/Overlay.json'))
        self.assertTrue(b64decode(payload['preview'], validate=True) == Path(result['portrait_preview']).read_bytes())
        glb = Path(result['portrait_glb'])
        self.assertEqual(sha(glb), result['glb_sha256'])
        blob = glb.read_bytes()
        size = int.from_bytes(blob[12:16], 'little')
        meta = json.loads(blob[20:20+size])
        self.assertEqual(meta['asset']['extras']['expressionKeys'], result['expression_keys'])
        self.assertEqual(bool(meta.get('skins')), result.get('body_rigged',False))
        mesh = read(result['fitted_mesh'])
        self.assertEqual(payload['keys'], result['expression_keys'])
        self.assertEqual(len(payload['objects']),len(mesh['objects']))
        for obj, model in zip(payload['objects'], mesh['objects']):
            self.assertTrue({'name','v','f','shapes'} <= set(obj) <= {'name','v','f','shapes','c'})
            self.assertTrue(all(value == model[key] for key,value in obj.items()), obj['name'])
            self.assertTrue(all(len(v) == len(obj['v']) for v in obj['shapes'].values()))
        self.assertEqual(set(payload['objects'][0]['shapes']), set(payload['keys']))

    def test_schema_and_rejections(self):
        schema = command('--schema')
        self.assertEqual(schema['frontJob']['format'], 'face-landmarks/v1')
        self.assertEqual(schema['lineJob']['format'], 'face-lines/v1')
        self.assertEqual(schema['format'], 'face-pair/v1')
        self.assertTrue({'left','right','chin','nose','lip'} <= schema['points'].keys())
        for args in (
            ('--example','not-found'), ('--front','front.png'), ('--editor','--blend'),
            ('--example','front','--roi','1','2','3','4'), ('--example','front','--stage','wrong'),
            ('--example','front','--example','pair'), ('{"format":"face-landmarks/v1","points":{}}',),
            ('{"format":"face-lab/v1","parameters":{"jaw":true}}',),
            ('{"format":"face-lab/v1","parameters":{"x":1,"x":2}}',),
            ('{"format":"face-lab/v1","parameters":{"x":NaN}}',),
            ('{"format":"face-lab/v1","__proto__":{}}',),
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                command(*args,'--output',self.out)
            self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob('.portrait-*')))

    def test_front_blend_and_unmodified_handles(self):
        result = command('--example','front','--output',self.out,'--blend')
        self.check_publish(result)
        face = self.out / 'face'
        check = read(result['portrait_report'])
        self.assertEqual(result['scope'], 'head')
        self.assertTrue(result['verified'])
        self.assertEqual(result['sha256'], sha(Path(result['project'])))
        blender = read(result['blender_report'])
        self.assertEqual(blender['project'], result['project'])
        self.assertEqual(blender['cold_processes'], 2)
        self.assertEqual(blender['stage'], 'final')
        self.assertEqual(blender['skin_cage']['quad_count'], result['head_quads']['final'])
        self.assertTrue({'Blink','Mouth_Open','Smile'} <= set(result['expression_keys']))
        self.assertEqual(set(blender['expressions']), set(result['expression_keys']))
        self.assertEqual(check['after']['frontRmsPx'], result['fit_metrics']['frontRmsPx'])
        self.assertLess(check['after']['frontRmsPx'], 1)
        self.assertEqual(set(check['lines']), {'eye','mouth'})
        self.assertEqual(len(read(face / 'Overlay.json')['points']), 14)
        self.assertIn('<svg', (face / 'Lines.svg').read_text(encoding='utf8'))
        self.assertEqual(Path(result['portrait_preview']).read_bytes()[:8], b'\x89PNG\r\n\x1a\n')
        topology = read(result['topology_report'])
        self.assertEqual(topology['final']['quads'], 4 * topology['low']['quads'])
        self.assertTrue(topology['refit']['sameFaces'])
        self.assertGreater(topology['refit']['movedPoints'], 0)
        for stage in ('low', 'final'):
            self.assertEqual((face / (stage+'.glb')).read_bytes()[:4], b'glTF')
            self.assertEqual((face / (stage+'.obj')).read_bytes().count(b'\nf '), topology[stage]['quads'])
        with self.assertRaises(ValueError):
            command('--example','front','--output',self.out)
        self.assertEqual(sha(Path(result['project'])), result['sha256'])
        edit = Path(result['edit_file'])
        self.assertTrue(read(edit)['editDefaults'])
        replay = command(edit, '--stage','low','--no-expressions','--output',self.root / 'replay')
        self.assertEqual(replay['stage'], 'low')
        self.assertFalse(replay['expression_keys'])
        self.assertEqual(read(replay['face_settings']), read(result['face_settings']))
        self.assertEqual(read(replay['portrait_report'])['after'], check['after'])

    def test_guided_body_and_chart(self):
        body = json.dumps(dict(method='classic', height_cm=164, params={'rib':.96}))
        result = command('--example','guided','--output',self.out,'--body',body,'--stage','low','--no-expressions')
        self.check_publish(result)
        self.assertEqual((result['scope'], result['body_method']), ('body', 'classic'))
        report = read(result['portrait_report'])
        self.assertEqual(report['profileMode'], 'features')
        self.assertTrue(report['sideGuidance']['arcs'])
        face = self.out / 'face'
        self.assertIn('<svg', (face/'Profile.svg').read_text(encoding='utf8'))
        self.assertTrue(read(face/'Overlay.json')['profile'])
        body_record = read(result['body_report'])
        self.assertAlmostEqual(body_record['stages']['low']['dimensions']['heightCm'], 164)
        self.assertEqual(read(result['fitted_settings'])['body']['rib'], .96)
        data = read(result['fitted_mesh'])
        self.assertEqual((data['scope'],data['stage']), ('body','low'))
        self.assertEqual(len(data['objects'][0]['f']), body_record['stages']['low']['quads'])

    def test_ear_residual_and_body_ranges(self):
        for method in ('classic','curve'):
            self.assertEqual(command('--schema',method)['heightCm']['unit'], 'cm')
        result = command('--example','ear','--output',self.out,'--no-expressions')
        self.check_publish(result)
        rows = read(result['portrait_report'])['ear']['segments']
        self.assertEqual(result['fit_metrics']['earWorstSegmentPx'],max(x['maxPx'] for x in rows if x))
        self.assertEqual(len(read(result['edit_file'])['earControls']),12)
        self.assertTrue((self.out / 'face/Ear.svg').is_file())

    def test_editor(self):
        result = command('--editor','--output',self.out)
        self.check_publish(result)
        self.assertFalse((self.out / 'geometry.json').exists())
        # A string containing an HTML delimiter must stay text, even when
        # included in a diagnostic message from a future solver revision.
        danger = '</script><script id="unexpected-content">x</script>'
        folder = self.root / 'escaped'
        folder.mkdir()
        editor(folder, read(LAB / 'Engine/FrontExample.json'), {}, {'warnings':[danger]})
        html = self.check_page(folder / 'index.html')
        self.assertFalse(danger in html)

    def test_weak_front_in_source_coordinates(self):
        # A white ROI in an otherwise black frame must trigger review. The
        # landmark coordinates must include both source offsets exactly once.
        roi = [541, 379, 1280, 960]  # downsampled for estimation
        x, y, w, h = roi
        source = self.root / 'private-crop.png'
        pixels = np.zeros((y+h+23, x+w+17, 3), np.uint8)
        pixels[y:y+h, x:x+w] = 255
        png(source, pixels)
        source.with_suffix('.json').write_text(json.dumps(dict(pixel_provenance='FITTED',sha256=sha(source))))
        for rect in ([-1,0,w,h], [x,y,w,10], [x,y,w+18,h]):
            with self.subTest(roi=rect), self.assertRaises(ValueError):
                command('--front',source,'--roi',*rect,'--output',self.out)
            self.assertFalse(self.out.exists())
        raw, status = dispatch(['generate','portrait','--front',str(source),'--roi',*map(str,roi),
                                '--output',str(self.out),'--strict','--stage','low','--no-expressions'], main)
        result = json.loads(write_json(raw, False))
        self.assertEqual(status, 2)
        self.check_publish(result)
        self.assertTrue(result['review_required'])
        self.assertTrue({'weak_image_landmarks','confirm_image_landmarks'} <= set(result['fit_warnings']))
        self.assertEqual(read(result['portrait_report'])['warnings'],result['fit_warnings'])
        self.assertEqual(read(self.out/'ImageSource.json'), dict(sha256=sha(source),crop=roi,width=w,height=h))
        job = read(result['observations'])
        self.assertEqual(job, read(self.out/'Draft.json'))
        self.assertEqual(set(job), {'format','palette','points'})
        self.assertEqual(len(job['points']),14)
        for point in ('chin', 'lip', 'nose'):
            u,v = job['points'][point]
            self.assertTrue(x+w*.35 <= u <= x+w*.65 and y <= v <= y+h, (point,u,v))
        for path in self.out.rglob('*'):
            if path.suffix in ('.json','.html','.svg'):
                self.assertFalse(source.name in path.read_text(encoding='utf8'), path.name)

    def test_source_metadata(self):
        private = str(self.root / 'private-source.png')
        samples = [read(LAB / 'Engine' / (name + 'Example.json'))
                   for name in ('Front','Guided','Pair','Lines','Ear')]
        samples.append({'format':'face-lab/v1','parameters':{}})
        for job in samples:
            with self.subTest(format=job['format']), self.assertRaises(ValueError):
                command(json.dumps(dict(job,source=private)), '--output', self.out)
            self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob('.portrait-*')))

    def test_untrusted_parent_directory(self):
        link = self.root / 'linked'
        try:
            link.symlink_to(LAB / 'Engine', target_is_directory=True)
        except OSError:
            self.skipTest('directory symlinks unavailable')
        with self.assertRaises(ValueError):
            command(link/'FrontExample.json', '--output', self.out)
        self.assertFalse(self.out.exists())
