"""Feature visibility preserves the artist's brushes, gains and material contacts."""
import copy
from pathlib import Path
import sys
import unittest

import numpy as np

from head_controls import (
    change_features, change_proportions, contacts, inspection_offsets, place_head, set_groups,
)
from morpheion_core import json_io
from morpheion_core.sculpt import FEATURE_GROUPS, disabled_layers, sculpt
from sculpt_cli import update


SAMPLES = Path(__file__).resolve().parent / "samples"


def portrait():
    return json_io.loads((SAMPLES / "head-detail.json").read_bytes())


def layer(pen, label):
    return next(row for row in pen["雕刻"] if row["名称"] == label)


class Features(unittest.TestCase):
    def test_independent_switches_and_round_trip(self):
        pen = portrait()
        list(contacts(pen, split=True))
        layer(pen, "眉弓")["强度"] = .32
        layer(pen, "上睑")["对侧"]["笔"][0]["深度"] = -.8
        original = copy.deepcopy(pen)
        self.assertEqual(set_groups(pen, dict(eyes=False)), ["eyes"])
        self.assertEqual(disabled_layers(pen), {"眼窝", "眼球面", "上睑", "下睑"})
        self.assertEqual(set_groups(pen, dict(brows=False, eyes=True)), ["brows"])
        self.assertEqual(disabled_layers(pen), {"眉弓"})
        set_groups(pen, dict(mouth=False, nose=False, eyes=False))
        self.assertEqual(pen["disabled_features"], ["brows", "eyes", "mouth", "nose"])
        self.assertEqual(disabled_layers(pen), {r["名称"] for r in pen["雕刻"]} - {"颧颊", "下巴"})
        self.assertEqual(pen["雕刻"], original["雕刻"])
        pen = json_io.loads(json_io.public_dumps(pen))
        set_groups(pen, dict.fromkeys(FEATURE_GROUPS, True))
        self.assertEqual(pen, original)

    def test_reject_invalid_and_conflicting_states(self):
        pen = portrait()
        for groups in ({"eyes": 0}, {"ears": True}, {"eye": False}, ["eyes"]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                set_groups(pen, groups)
        for saved in ("eyes", [0], [["eyes"]], ["eyes", "eyes"], ["ear"], []):
            with self.subTest(saved=saved), self.assertRaisesRegex(ValueError, "disabled_features"):
                disabled_layers(dict(pen, disabled_features=saved))
        with self.assertRaisesRegex(ValueError, "上睑"):
            set_groups(dict(雕刻=[layer(pen, "眼窝")]), {"eyes": False})
        update(pen, {"鼻尖": ("--定", [89])}, None)
        old = copy.deepcopy(pen)
        with self.assertRaisesRegex(ValueError, "--release 鼻尖"):
            set_groups(pen, dict(eyes=False, nose=False))
        self.assertEqual(pen, old)
        set_groups(pen, dict(eyes=False))
        update(pen, {"上睑": ("--定", [80, 80])}, None)
        with self.assertRaisesRegex(ValueError, "--release 上睑"):
            disabled_layers(pen)
        pen = portrait()
        update(pen, {"下巴": ("--护片", 2)}, None)
        with self.assertRaisesRegex(ValueError, "撤回护片"):
            set_groups(pen, {"nose": False})
        pen = portrait()
        set_groups(pen, {"nose": False})
        update(pen, {"鼻梁": ("--护片", 2)}, None)
        with self.assertRaisesRegex(ValueError, "护片"):
            disabled_layers(pen)

    def test_elevation_moves_both_sides_and_gauges_once(self):
        pen = portrait()
        shape = dict(函数面=dict(参数=dict(粗模=1, 肖像=1, head_basis=1, face_height_scale=.7)))
        place_head(shape, pen)
        list(contacts(pen, split=True))
        change_proportions(pen, {"下脸高度": -1, "口位高度": .25, "鼻突高度": -.4}, shape)
        initial = copy.deepcopy(pen)
        before = inspection_offsets(shape, pen["head_proportions"])
        self.assertEqual(change_features(pen, {"眼位高度": 1.5, "鼻位高度": -1}, shape), 7)
        for previous, current in zip(contacts(initial), contacts(pen), strict=True):
            name, _, point, _ = current
            dz = 1.5 if name in FEATURE_GROUPS["eyes"] else -1 if name in FEATURE_GROUPS["nose"] else 0
            self.assertEqual(point[0], previous[2][0])
            self.assertEqual(point[2:], previous[2][2:])
            self.assertAlmostEqual(point[1] - previous[2][1], dz)
        after = inspection_offsets(shape, pen["head_proportions"])
        for name in ("上睑沟", "下睑沟", "鼻尖", "鼻梁", "唇缝", "下巴"):
            dz = 1.5 if "睑" in name else -1 if "鼻" in name else 0
            self.assertAlmostEqual(after[name] - before[name], dz)
        change_features(pen, {"眼位高度": -1.5, "鼻位高度": 1}, shape)
        self.assertEqual(pen, initial)

    def test_cumulative_range_and_actual_spacing(self):
        pen = portrait()
        shape = dict(函数面=dict(参数=dict(粗模=1, 肖像=1, head_basis=1, face_height_scale=.7)))
        place_head(shape, pen)
        change_features(pen, {"眼位高度": 2, "鼻位高度": -3}, shape)
        initial = copy.deepcopy(pen)
        for key, amount in (("眼位高度", 2.1), ("鼻位高度", -1.1)):
            with self.assertRaises(ValueError):
                change_features(pen, {key: amount}, shape)
            self.assertEqual(pen, initial)
        change_proportions(pen, {"口位高度": 1}, shape)
        with self.assertRaisesRegex(ValueError, "间距过窄"):
            change_features(pen, {"鼻位高度": -1}, shape)
        with self.assertRaisesRegex(ValueError, "间距过窄"):
            change_proportions(pen, {"口位高度": .5}, shape)


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class Geometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from cpp_runner import generate, load_source
        from morpheion_core.atelier import component
        from morpheion_core.loft import build

        params = json_io.loads((SAMPLES / "head-presets.json").read_bytes())["oval"]
        blank = generate(load_source(SAMPLES / "head.cpp"), params)[0]
        cls.mesh = build(component(blank)["形体"])[0]

    def test_inactive_fields_equal_omitted_brush_geometry(self):
        pen = portrait()
        original = sculpt(self.mesh, pen)[1]
        for group in (*FEATURE_GROUPS, "all"):
            with self.subTest(group=group):
                groups = FEATURE_GROUPS if group == "all" else (group,)
                set_groups(pen, dict.fromkeys(groups, False))
                names = disabled_layers(pen)
                active = [row for row in pen["雕刻"] if row["名称"] not in names]
                report, points = sculpt(self.mesh, pen)
                for name in names:
                    row = report["分层"][name]
                    self.assertEqual(row["影响点"], 0)
                    self.assertFalse(any(row["强度"]))
                np.testing.assert_array_equal(points, sculpt(self.mesh, dict(雕刻=active))[1])
                self.assertGreater(abs(points - original).max(), .5)
                set_groups(pen, dict.fromkeys(groups, True))
                np.testing.assert_array_equal(original, sculpt(self.mesh, pen)[1])

    def test_adjust_while_muted_and_restore_custom_gains(self):
        pen = portrait()
        list(contacts(pen, split=True))
        layer(pen, "鼻尖")["强度"] = .48
        layer(pen, "鼻翼")["对侧"]["笔"][0]["深度"] = 2.
        original = copy.deepcopy(pen)
        set_groups(pen, dict(nose=False, eyes=False, mouth=False, brows=False))
        before = sculpt(self.mesh, pen)[1]
        for target in (pen, original):
            update(target, {"上睑": ("--强度", .82), "下睑": ("--强度", 0.)}, None)
            change_proportions(target, {"鼻突高度": -.3})
            change_features(target, {"眼位高度": 1., "鼻位高度": 1., "鼻宽": 1., "嘴角": .2})
        np.testing.assert_array_equal(sculpt(self.mesh, pen)[1], before)
        set_groups(pen, dict.fromkeys(FEATURE_GROUPS, True))
        self.assertEqual(pen, original)
        np.testing.assert_array_equal(sculpt(self.mesh, pen)[1], sculpt(self.mesh, original)[1])
