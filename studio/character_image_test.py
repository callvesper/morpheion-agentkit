"""No source artwork or external feature weights are required."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from character_cli import options,parse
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
