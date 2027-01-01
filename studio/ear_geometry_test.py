"""Weld, material ordering and independent ear controls on generated blanks."""
from pathlib import Path
import sys
import unittest

import numpy as np

from cpp_runner import generate, load_source
from morpheion_core import auricle, json_io
from morpheion_core.atelier import component
from morpheion_core.loft import build


def outline():
    return [list(p) for p in auricle.OUTLINE]


class EarOptions(unittest.TestCase):
    def test_only_explicit_extensions_are_stored(self):
        self.assertFalse(any(k.startswith("ear_") for k in auricle.parameters({})))
        data = dict(ear_preset="elf", ear_rim=1.1, ear_left=dict(ear_preset="airplane", 耳屏=.8))
        self.assertEqual(json_io.loads(json_io.public_dumps(data)), data)
        left, right = [auricle.side_parameters(data, side) for side in (1, -1)]
        self.assertEqual(left["耳屏"], .8)
        self.assertEqual(right["耳屏"], 1)
        self.assertEqual(left["ear_width"], .7)
        self.assertEqual(right["ear_width"], 1)
        self.assertEqual(left["ear_rim"], right["ear_rim"])

    def test_invalid_controls(self):
        for bad in [dict(ear_length=True), dict(ear_preset="invented"), dict(ear_right=[]),
                    dict(ear_left=dict(耳高=-2)), dict(ear_right=dict(ear_left={})),
                    dict(ear_right=dict(ear_bend=float("nan"))), dict(ear_outline=[])]:
            with self.subTest(options=bad), self.assertRaises(ValueError):
                auricle.parameters(bad)
        for change in ([13.6, 0], [13.6, -1], [21., 8], [10., float("inf")]):
            points = outline()
            points[1] = change
            with self.assertRaisesRegex(ValueError, "ear_outline"):
                auricle.parameters(dict(ear_left=dict(ear_outline=points)))

    def test_continuous_controls_change_geometry_and_leave_the_weld_still(self):
        def points(**overrides):
            cfg = auricle.side_parameters(dict(ear_preset="elf", **overrides), 1)
            ear, n, *_ = auricle.rings(cfg, 1)
            xyz = ear[:, [2, 0, 1]].copy()
            auricle._extend(xyz, n, cfg, 1)
            return xyz

        original = points()
        for key, value in auricle.EAR_PRESETS["elf"].items():
            with self.subTest(key=key):
                altered = points(**{key: value + .1})
                np.testing.assert_array_equal(altered[:56], original[:56])
                self.assertGreater(abs(altered-original).max(), .001)
        with self.assertRaisesRegex(ValueError, "折返"):
            points(ear_length=50, ear_spread=50, ear_sweep=0, ear_elevation=-25)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class EarGeometry(unittest.TestCase):
    @staticmethod
    def head(density):
        code = load_source(Path(__file__).parent / "samples/head.cpp")
        raw = generate(code, dict(粗模=1, 肖像=1, head_basis=1, 颅弧=.8, 面宽支撑=4.5), density)[0]
        return component(raw)["形体"]

    def test_tip_vectors_and_unchanged_attachment(self):
        head = self.head(1)
        old = build(dict(head, 立耳={}))[0]
        for name, vector in (("normal", (0, 0, 0)), ("elf", (32, 12, 24)),
                             ("horizontal", (39, 8, -6)), ("airplane", (41, 6, -10))):
            with self.subTest(preset=name):
                ear = build(dict(head, 立耳=dict(ear_preset=name)))[0]
                np.testing.assert_array_equal(old["f"], ear["f"])
                np.testing.assert_array_equal(old["uv"], ear["uv"])
                delta = ear["v"] - old["v"]
                mask = np.ones(len(delta), bool)
                for c in old["函数网格"]["耳廓"]:
                    region = slice(c["接区末点"]+1, c["末点"]+1)
                    mask[region] = False
                    # The crest is the controlled outline. The two adjacent
                    # skins rotate around it to keep a rounded cross section.
                    n = c["每环"]
                    crest = c["盘面首点"] - 3 * (n // 56) * n
                    moved = delta[crest:crest+n] * [c["侧"], 1, 1]
                    np.testing.assert_allclose(moved[moved[:, 0].argmax(), :2], vector[:2], atol=1.e-8)
                    if name == "elf":
                        self.assertAlmostEqual(moved[:, 2].max(), vector[2])
                    self.assertLessEqual((delta[region, 0] * c["侧"]).max(), vector[0] + .5)
                    from ear_surface import inspect_side
                    measured = inspect_side(ear["v"], ear["f"], c, dict(ear_preset=name))
                    self.assertLess(measured["free_ear_turn_deg"], 85)
                np.testing.assert_array_equal(delta[mask], 0)
                if name == "normal":
                    np.testing.assert_array_equal(delta, 0)

    def test_independent_outline_and_coupled_push(self):
        head = self.head(2)
        curve = outline()
        curve[1][0] += 1.5
        cfg = dict(ear_left=dict(ear_preset="elf", ear_rim=1.2, 耳甲=.9),
                   ear_right=dict(ear_preset="horizontal", ear_rim=.8))
        original = build(dict(head, 立耳=cfg))[0]
        cfg["ear_left"]["ear_outline"] = curve
        shaped = build(dict(head, 立耳=cfg))[0]
        left, right = shaped["函数网格"]["耳廓"]
        delta = shaped["v"] - original["v"]
        self.assertGreater(abs(delta[left["接区末点"]+1:left["末点"]+1]).max(), .5)
        np.testing.assert_array_equal(delta[:left["接区末点"]+1], 0)
        np.testing.assert_array_equal(delta[right["首点"]:], 0)
        auricle.adjust(shaped, cfg, {"耳轮": ("--推", .1), "耳甲": ("--护", 0)})
        after = build(dict(head, 立耳=cfg))[0]
        diff = after["v"] - shaped["v"]
        for c in (left, right):
            for key, value in (("耳轮", .1), ("耳甲", 0)):
                self.assertAlmostEqual(c["侧"]*diff[c["落点"][key], 0], value, places=6)
