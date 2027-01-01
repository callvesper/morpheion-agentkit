"""Generated head proportions and the optional detail pass share one vertical datum."""
import copy
from pathlib import Path
import sys
import unittest

import numpy as np

from head_controls import blank_lift, change_proportions, contacts, place_head, transfer
from morpheion_core import json_io
from morpheion_core.head_profile import shifts
from shape_check import gauges, head_gauges


SAMPLES = Path(__file__).resolve().parent / "samples"


class Landmarks(unittest.TestCase):
    def setUp(self):
        self.pen = json_io.loads((SAMPLES / "head-detail.json").read_bytes())
        self.params = dict(粗模=1, 肖像=1, head_basis=0, midface_height=-2, lower_face_height=-4)
        self.shape = dict(函数面=dict(参数=self.params), 修形=[self.pen], 立耳={})

    def test_stations_and_legacy(self):
        np.testing.assert_allclose(blank_lift(np.array([164, 140, 116, 88, 60]), self.params),
                                   [0, 1, 2, 4, 6])
        before = copy.deepcopy(self.pen)
        self.params.pop("head_basis")
        place_head(self.shape, self.pen)
        self.assertEqual(self.pen, before)
        self.params.update(head_basis=1, midface_height=0, lower_face_height=0, forehead_height=3)
        place_head(self.shape, self.pen)
        self.assertEqual(self.pen, before)

    def test_layers_and_gauges_travel_once(self):
        # Affine change about Z=164 and a separate sculpt adjustment.
        self.params.update(midface_height=0, lower_face_height=0, face_height_scale=1.04)
        before = copy.deepcopy(self.pen)
        place_head(self.shape, self.pen)
        change_proportions(self.pen, dict(下脸高度=-2, 口位高度=.5))
        delta = shifts(self.pen["head_proportions"])
        for old, new in zip(contacts(before), contacts(self.pen), strict=True):
            name, _, point, _ = new
            self.assertEqual(point[0], old[2][0])
            self.assertEqual(point[2:], old[2][2:])
            if name in {"上唇", "下唇", "唇缝", "口周"}:
                self.assertAlmostEqual(point[1] - old[2][1], -2.8 + delta["唇缝"], places=6)
        tests = gauges("头面")
        original = copy.deepcopy(tests)
        moved = head_gauges(self.shape, tests)
        self.assertEqual(original, tests)
        self.assertEqual(head_gauges(self.shape, tests), moved)
        change = {"上睑沟": -.52, "下睑沟": -.52, "唇缝": -2.8 + delta["唇缝"],
                  "鼻尖": -1.92 + delta["鼻尖"], "颏尖体量": -3.8 + delta["下巴"]}
        for spec, updated in zip(tests, moved, strict=True):
            self.assertEqual(updated.get("上下限"), spec.get("上下限"))
            if spec["名称"] in change:
                self.assertAlmostEqual(updated["线"][0][1] - spec["线"][0][1], change[spec["名称"]])
            elif spec["方向"] != "-Y":
                self.assertEqual(updated, spec)

    def test_compact_windows_round_trip_without_overwriting_custom_values(self):
        from head_controls import transfer_windows

        first = {"参数": dict(self.params)}
        second = {"参数": dict(self.params, face_height_scale=.74)}
        place_head({"函数面": first}, self.pen)
        before = copy.deepcopy(self.pen)
        transfer_windows(self.pen, first, second)
        layers = {layer["名称"]: layer for layer in self.pen["雕刻"]}
        self.assertEqual(layers["鼻梁"]["深度窗"], [36, 130, 16])
        self.assertNotEqual(layers["颧颊"]["纵窗"], before["雕刻"][0]["纵窗"])
        transfer_windows(self.pen, second, first)
        self.assertEqual(self.pen, before)
        layers["鼻梁"]["深度窗"] = [42, 95, 7]
        transfer_windows(self.pen, first, second)
        self.assertEqual(layers["鼻梁"]["深度窗"], [42, 95, 7])

    def test_spacing_near_scale_boundary(self):
        profile = dict(lower_face_height=-8, chin_length=-2)
        for scale in (.9, .899999):
            with self.assertRaisesRegex(ValueError, "间距过窄"):
                shifts(profile, dict(head_basis=1, face_height_scale=scale, lower_face_height=-8))
        self.assertIn("下巴", shifts(profile))

    def test_compact_edits_keep_clearance_and_move_the_stations_once(self):
        from head_controls import inspection_offsets
        from morpheion_core.head_profile import lift, station

        self.params.update(face_height_scale=.7, midface_height=0, lower_face_height=0)
        place_head(self.shape, self.pen)
        old = copy.deepcopy(self.pen)
        change_proportions(self.pen, dict(下脸高度=-1), self.shape)
        change_proportions(self.pen, dict(下脸高度=-1, 颏部宽度=1, 颏部长度=-.5), self.shape)
        profile = dict(self.pen["head_proportions"])
        delta = shifts(profile, self.params)
        offset = inspection_offsets(self.shape, profile)
        for name, h in (("下巴", 69), ("唇缝", 94), ("鼻尖", 116), ("下颊两侧", 96)):
            z = station(h, self.params)
            self.assertAlmostEqual(h + offset[name], z + lift(z, profile, self.params))
        for before, after in zip(contacts(old), contacts(self.pen), strict=True):
            self.assertAlmostEqual(after[2][1] - before[2][1], delta.get(after[0], 0), places=6)
        with self.assertRaisesRegex(ValueError, "间距过窄"):
            change_proportions(self.pen, dict(下脸高度=-8), self.shape)
        self.assertEqual(profile, self.pen["head_proportions"])

    @unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
    def test_compact_chin_probe_and_width(self):
        from cpp_runner import generate, load_source
        from morpheion_core.atelier import component
        from morpheion_core.head_profile import deform
        from morpheion_core.loft import build
        from morpheion_core.projection import rays

        params = dict(head_basis=1, 颅弧=.8, 面宽支撑=4.5, 颏宽=.6,
                      face_width_scale=1.08, face_height_scale=.7, 颈宽=-1)
        raw = generate(load_source(SAMPLES / "head.cpp"), params)[0]
        mesh = build(component(raw)["形体"])[0]
        p, f = mesh["v"], mesh["f"]
        # At Z=76 the probe now strikes the neck. The same material on the
        # chin lies at 90.4 mm and all three samples must hit the front sheet.
        self.assertLess(rays(p, f, "-Y", np.array([[0., 76.]]))[0], 45)
        profile = dict(lower_face_height=-2., chin_width=1., chin_length=-.5)
        q = deform(mesh, profile)
        k = np.linalg.norm(p - [16, -76, 85.5], axis=1).argmin()
        self.assertGreater(q[k, 0] - p[k, 0], .3)
        self.assertAlmostEqual(q[k, 2] - p[k, 2], 2.5, delta=.1)
        pad = deform(mesh, dict(chin_support=.25))
        tip = np.linalg.norm(p - [0, -80, 90.75], axis=1).argmin()
        self.assertAlmostEqual(p[tip, 1] - pad[tip, 1], .25, delta=.01)
        jaw = deform(mesh, dict(jaw_width=2))
        side = np.linalg.norm(p - [35, -76, 104], axis=1).argmin()
        self.assertGreater(jaw[side, 0] - p[side, 0], .9)
        fixed = (p[:, 1] >= 0) | (p[:, 2] > 145)
        np.testing.assert_allclose(q[fixed], p[fixed], atol=1e-7, rtol=0)
        with self.assertRaisesRegex(ValueError, "定位横截线"):
            deform(dict(mesh, v=p + [0, 100, 0]), profile)

    def test_untrusted_sampling_range(self):
        self.params["lower_face_height"] = 1e9
        with self.assertRaisesRegex(ValueError, "lower_face_height"):
            head_gauges(self.shape, gauges("头面"))

    def test_transfer_requires_matching_chart(self):
        other = dict(函数面=dict(参数=dict(self.params, head_basis=1)))
        with self.assertRaisesRegex(ValueError, "head_basis"):
            transfer(self.shape, other)

    @unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
    def test_only_builtin_head_uses_blank_landmarks(self):
        from cpp_runner import generate, load_source
        from morpheion_core.routes import canonical
        from sculpt_cli import command, current

        raw = generate(load_source(SAMPLES / "head.cpp"), self.params)[0]

        def detail(arg):
            result, rc = command([canonical(raw), arg, "--配方"], False, True)
            self.assertEqual(rc, 0)
            return current(result)

        custom = detail(str(SAMPLES / "head-detail.json"))
        self.assertEqual(custom, self.pen)
        built = detail("头面")
        self.assertNotIn("head_proportions", built)
        place_head(self.shape, self.pen)
        self.assertEqual(built, self.pen)

    @unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
    def test_replace_base_maps_existing_details_only_once(self):
        from cli import main
        from cpp_runner import generate, load_source
        from interface import dispatch
        from morpheion_core.routes import canonical
        from sculpt_cli import current

        code = load_source(SAMPLES / "head.cpp")
        source = canonical(generate(code, dict(粗模=1, 肖像=1))[0])
        target = canonical(generate(code, self.params)[0])
        original, rc = dispatch(["sculpt", source, "head", "--recipe"], main)
        self.assertEqual(rc, 0)
        args = ["sculpt", canonical(original), "--replace-base", target, "--recipe"]
        moved, rc = dispatch(args, main)
        self.assertEqual(rc, 0)
        # Replacement follows existing UV contacts, not the translated
        # centres of a second, freshly stamped default detail layer.
        after = {row["名称"]: row["落点"] for row in current(moved)["雕刻"]}
        self.assertAlmostEqual(after["鼻尖"][1], 118., delta=.01)
        for row in current(original)["雕刻"]:
            z = row["落点"][1]
            expected = z + blank_lift(z, self.params)
            self.assertAlmostEqual(after[row["名称"]][1], expected, delta=.02)
