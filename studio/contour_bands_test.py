"""Anatomy-free tests for material selection and assembly ownership."""
import unittest

import numpy as np

from character_contour import calibrated_request, revise, verify_assembly
from character_contour_test import REF, REQUEST
from contour_envelope import intrusion, outline_trace
from contour_fit import fit_contour
from contour_fit_test import BASE
from morpheion_core.forms import deform_sections
from morpheion_core.loft import build


class Bands(unittest.TestCase):
    def setUp(self):
        self.mesh = build(BASE)[0]
        self.n = len(self.mesh['v'])

    def pair(self, gap=50., offset=12.):
        v, f = self.mesh['v'], self.mesh['f']
        return dict(v=np.vstack((v, v+[offset, gap, 0.])), f=np.vstack((f, f+self.n)),
                    faces=self.mesh['faces']+[[i+self.n for i in face] for face in self.mesh['faces']])

    def test_front_requires_explicit_selection_and_reprices_the_sheet(self):
        mesh = self.pair()
        original = mesh['v'].copy()
        default, q = fit_contour(mesh, seed=1536, **REQUEST)
        self.assertEqual(default['status'], 'missing')
        self.assertTrue(default['budget']['exceeded'])
        self.assertEqual(default['trials'], {})
        np.testing.assert_array_equal(q, original)
        front = dict(REQUEST, target='front')
        corrected, record, report = revise(mesh, front, None)
        self.assertEqual(report['status'], 'fitted')
        self.assertEqual(report['budget']['scope'], 'front')
        self.assertAlmostEqual(report['budget']['lower_bound_mm'], 1.99)
        cut = next(s for s in report['sections']['multiple'] if s['z_mm'] == 60.)
        self.assertEqual(cut['count'], 2)
        self.assertEqual([(r['role'], r['selected']) for r in cut['rings']], [('front', True), ('rear', False)])
        self.assertLess(cut['rings'][0]['y_mm'][1], cut['rings'][1]['y_mm'][0])
        _, actual = deform_sections(mesh, report['stroke']['截面变形'])
        np.testing.assert_array_equal(actual, corrected['v'])
        np.testing.assert_array_equal(actual[self.n:], original[self.n:])
        np.testing.assert_array_equal(mesh['v'], original)
        np.testing.assert_array_equal(revise(mesh, None, record)[0]['v'], actual)
        self.assertEqual(fit_contour(mesh, seed=1536+self.n, **front)[0]['status'], 'missing')
        skin = dict(v=actual.copy(), f=mesh['faces'], _source_ids=np.arange(len(actual)))
        self.assertTrue(verify_assembly([skin], {'contour': {}}, record, corrected))
        skin['v'][1536+self.n, 1] += .05  # X bounds unchanged; rear material moved.
        self.assertFalse(verify_assembly([skin], {'contour': {}}, record, corrected))

    def test_ties_unknown_roles_and_damaged_neighbours_never_select(self):
        bad = self.pair()
        bad['f'] = np.delete(bad['f'], -3000, axis=0)
        for mesh, target in ((self.mesh, 'front'), (self.pair(gap=36.), 'front'),
                             (self.pair(), 'face'), (bad, 'front')):
            with self.subTest(target=target):
                report, q = fit_contour(mesh, seed=1536, target=target, **REQUEST)
                self.assertEqual((report['status'], report['trials']), ('blocked', {}))
                np.testing.assert_array_equal(q, mesh['v'])
        marks = dict(bounds_y_px=[110,250], rows_px=[[180,162,238]])
        for value in (None, 'auto', {}, True):
            with self.assertRaises(ValueError):
                calibrated_request(dict(marks, target=value), REF, 140.)

    def test_free_ear_cannot_join_target_or_overlap_its_outline(self):
        for shift, mixed in ((80., True), (38., False)):
            mesh = self.pair(offset=shift)
            charts = [dict(首点=self.n, 末点=2*self.n-1, 侧=1, 根环=[])]
            if mixed:
                charts.append(dict(首点=1056, 末点=1056, 侧=1, 根环=[]))
            mesh['函数网格'] = dict(耳廓=charts)
            r, q = fit_contour(mesh, seed=1536, target='face', **REQUEST)
            self.assertEqual(r['status'], 'blocked')
            self.assertIn('耳廓', r['reason'])
            np.testing.assert_array_equal(q, mesh['v'])

    def test_substation_island_is_not_missed(self):
        # A tiny closed tetrahedron fits entirely between the quarter cuts.
        tetra = np.array([[30,0,52.], [30,1,52.1], [31,0,52.15], [30,0,52.2]])
        faces = np.array([[0,1,2], [1,0,3], [0,2,3], [1,3,2]])
        mesh = dict(v=np.vstack((self.mesh['v'], tetra)), f=np.vstack((self.mesh['f'], faces+self.n)))
        report, _ = fit_contour(mesh, seed=1536, **REQUEST)
        self.assertEqual(report['trials'], {})
        self.assertTrue(any(52. < s['z_mm'] < 52.2 for s in report['sections']['multiple']))

    def test_assembly_rejects_station_gaps_and_damaged_skin(self):
        revised, record, _ = revise(self.mesh, REQUEST, None)
        skin = dict(v=revised['v'], f=revised['f'])
        hair = dict(v=np.array([[-35,-30,45.], [35,-30,45.], [35,-30,55.]]), f=[[0,1,2]])
        evidence = {'contour': {'stroke': {}}}
        self.assertFalse(verify_assembly([skin, hair], evidence, record))
        self.assertNotIn('stroke', evidence['contour'])
        z, = evidence['contour']['missing_z_mm']
        self.assertTrue(45. <= z <= 55.)
        for remove in (False, True):
            f = revised['f'].copy()
            f[3000] = f[3000, ::-1]
            if remove:
                f = np.delete(f, 3000, axis=0)
            self.assertFalse(verify_assembly([dict(skin, f=f)], {'contour': {}}, record))

    def test_switch_of_extreme_edge_and_horizontal_tie(self):
        # Envelope is 2 at both ends and 1 at the middle. A vertical edge
        # at 1.5 wins inside even though neither endpoint touches the trace.
        p = np.array([[-2,0,0.], [2,0,0.], [0,0,2.], [-2,0,2.], [2,0,2.], [0,0,0.]])
        trace = outline_trace(p, np.array([[0,1,2],[3,4,5]]), [0.,2.])
        for triangle in ([[1.5,0,0], [1.5,0,2], [0,0,1]], [[0,0,1], [1,0,1], [.2,1,1]]):
            points = np.array([triangle], float)
            self.assertAlmostEqual(intrusion(trace, points), 1.)
            points[:, :, 0] *= .5
            self.assertIsNone(intrusion(trace, points))
