"""No source artwork or external feature weights are required."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from character_cli import options,parse,schema
from character_lids import LID_KEYS, PUPIL_KEYS, estimate
from character_image import foreground, image, locate, observe
from quickview import png

BASE = dict(crown_z=258.,chin_z=58.,skull_depth=175.,skull_width=145.,jaw_width=108.,
            chin_width=36.,face_width=130.)


def portrait():
    y,x = np.ogrid[:500,:400]
    mask = ((x-200)/160)**2+((y-250)/220)**2<=1
    rgb = np.full((500,400,3),255,np.uint8)
    rgb[mask] = [233,205,202]
    for xi in (134,266):
        rgb[((x-xi)/30)**2+((y-265)/15)**2<=1] = [33,23,25]
        rgb[((x-xi)/12)**2+((y-265)/12)**2<=1] = [5,20,220]
    rgb[363:368,176:225] = [195,33,34]
    rgb[470,:] = 50
    return rgb,mask,{}


def drawing(radius, blue=False):
    """Two painted almond openings defined independently of the lid chart."""
    y, x = np.ogrid[:100, :220]
    rgb = np.full((100, 220, 3), [231, 205, 199], np.uint8)
    for cx in (50, 170):
        curve = np.maximum(0., 1.-((x-cx)/30.)**2)
        top, bottom = 53.-10.*curve**.6, 53.+8.*curve**.7
        opening = (curve > 0) & (y >= top) & (y <= bottom)
        rgb[(curve > 0) & (y >= top-5) & (y <= bottom+2)] = [18, 12, 28]
        rgb[opening] = 225
        rgb[opening & (np.hypot(x-cx, y-50) <= 13)] = [45, 97, 188] if blue else [158, 50, 47]
        rgb[opening & (abs(x-cx) <= radius) & (abs(y-50) <= 5)] = [43, 28, 36]
        rgb[46:48, cx-1:cx+2] = 224
    f = dict(eye_width=60., eye_ink_height=26., eye_tip=0., eye_center=50.,
             iris_points=[[50., 50.], [170., 50.]], iris_radius=13.)
    eyes = dict(eye_width=30., eye_height=11., eye_tip=0., iris_radius=6.5, roundness=.1, lash=.6)
    return rgb, dict(features_px=f, mm_per_pixel=.5), eyes

class LidFit(unittest.TestCase):
    def test_painted_aperture_and_pupil(self):
        for radius, blue in ((2, True), (3, False), (5, True)):
            with self.subTest(radius=radius):
                rgb, ref, eyes = drawing(radius, blue)
                result, evidence, review = estimate(rgb, ref, eyes, {})
                self.assertFalse(review)
                self.assertFalse(evidence["independent_acceptance"])
                self.assertTrue(set(LID_KEYS) <= result.keys())
                self.assertLess(result["upper_lid_z"], -1.)
                self.assertAlmostEqual(result["pupil_width_ratio"]*26., radius*2+1, places=2)
                self.assertNotIn("pupil_height_ratio", result)
                self.assertEqual(result["pupil_glint_deg"], 90.)
                self.assertAlmostEqual(evidence["central_rims_px"][0], 43., delta=.5)
                self.assertAlmostEqual(evidence["central_rims_px"][1], 61., delta=1.)
                self.assertTrue(set(LID_KEYS+PUPIL_KEYS) <= set(schema()["eyes"]))

    def test_one_eye_or_too_few_pixels_does_not_invent_evidence(self):
        rgb, ref, eyes = drawing(3)
        for hidden in (rgb[:, :120], np.zeros_like(rgb), rgb[:58, :]):
            result, _, review = estimate(hidden, ref, eyes, {})
            self.assertFalse(result)
            self.assertEqual(review, ["lids_unobserved", "pupil_unobserved"])
        ref["features_px"].update(eye_width=18., iris_radius=5.)
        self.assertEqual(estimate(rgb, ref, eyes, {})[0], {})

    def test_manual_edits_and_missing_glints(self):
        rgb, ref, eyes = drawing(3)
        rgb[46:48, 169:172] = [43, 28, 36]
        edits, _, _ = estimate(rgb, ref, eyes, {"upper_lid_z": 0})
        self.assertEqual(set(edits), {"pupil_width_ratio"})
        edits, _, _ = estimate(rgb, ref, eyes, {"pupil_width_ratio": .38})
        self.assertEqual(set(edits), set(LID_KEYS))
        self.assertEqual(estimate(rgb, ref, eyes, {"eye_height": 15, "iris_radius": 7})[0], {})


class Analysis(unittest.TestCase):
    def test_side_alignment(self):
        y,x = np.ogrid[:500,:400]
        nose = 100-20*np.exp(-((y-320)/14)**2)
        profile = (x>=nose)&(x<=338)&(y>29)&(y<471)
        for margin in (0,90):
            for reverse in (1,-1):
                mask = np.pad(profile,((margin,0),(16,0)))[:,::reverse]
                rgb = np.full((*mask.shape,3),230,np.uint8)
                rgb[margin+260:margin+269,145:151] = [21,31,202]
                a = observe(portrait(),(rgb[:,::reverse],mask,{}),BASE)
                self.assertAlmostEqual(a["profile"]["nose_to_iris_mm"],51.5*a["side"]["mm_per_pixel"],places=4)
                self.assertEqual(a["method"],"paired_iris")
                self.assertEqual(a["profile"]["direction"],"left" if reverse==1 else "right")
                self.assertAlmostEqual(a["profile"]["front_y"],320,delta=.5)
                self.assertAlmostEqual(a["profile"]["nose_to_lip_mm"],20*a["side"]["mm_per_pixel"],places=4)
                eyes,_,_ = locate(a,BASE,150,93.5,116)
                self.assertEqual(eyes["iris_blue"],1)
                self.assertAlmostEqual(a["features_px"]["eye_x"],66,places=3)

    def test_low_contrast_and_outside(self):
        rgb,mask,meta = portrait()
        report = observe((np.full_like(rgb,230),mask,meta),None,BASE,100.)
        self.assertTrue({"mouth_unobserved","eyes_unobserved","depth_unobserved"}<=set(report["review"]))
        self.assertIn("face_width",report["excluded"])
        self.assertNotIn("face_width",report["targets"])
        with self.assertRaises(ValueError):
            foreground(np.zeros((90,90,4),np.uint8))

    def test_crop_and_decode(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"frame.png"
            rgb,mask,_ = portrait()
            png(path,rgb)
            read,_,data = image(path,[50,0,300,500])
            self.assertEqual(data["source_size"],[300,500])
            np.testing.assert_array_equal(read,rgb[:,50:350])
            with self.assertRaises(ValueError):
                image(path,[50,0,500,500])

    def test_recipe_validation(self):
        with self.assertRaises(ValueError):
            parse(["--style","unknown","--output","demo"])
        with tempfile.TemporaryDirectory() as root:
            for bad in (dict(multiplier=True),dict(preset=[]),dict(head=None),dict(body=[])):
                cfg = dict(format="morpheion/character/1",preset="oval",multiplier=1,head={},cache_key="")
                (Path(root)/"Character.json").write_text(json.dumps({**cfg,**bad}))
                with self.assertRaises(ValueError):
                    options(dict(reuse=root))
