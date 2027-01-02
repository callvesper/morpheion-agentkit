"""Tests for explicit observations only; no image, project or character files."""

import copy
import json
import unittest

from character_image import locate
from character_observations import observe_explicit


BASE = dict(crown_z=258., chin_z=58., skull_depth=175., skull_width=145.,
            jaw_width=108., chin_width=36., face_width=130.)
FRONT_META = dict(sha256="f" * 64, roi=None, source_size=[400, 500],
                  analysis_size=[200, 250], segmentation="alpha")
SIDE_META = dict(sha256="s" * 64, roi=None, source_size=[400, 500],
                 analysis_size=[200, 250], segmentation="alpha")
DATA = {
    "format": "morpheion/observations/1",
    "front": {
        "size_px": [400, 500],
        "center_x": 200,
        "crown_y": 30,
        "chin_y": 470,
        "eyes": [[100, 245, 168, 277], [232, 245, 300, 277]],
        "mouth": [170, 360, 230],
        "nose_y": 330,
    },
    "side": {
        "size_px": [400, 500],
        "crown_y": 30,
        "chin_y": 470,
        "facing": "left",
        "nose": [100, 330],
        "lip": [120, 360],
        "iris": [145, 260],
    },
}
EXCLUDED = {"skull_width", "face_width", "jaw_width", "chin_width", "skull_depth"}


def sample():
    return copy.deepcopy(DATA)


class ExplicitObservations(unittest.TestCase):
    def observe(self, data=None, **changes):
        options = dict(front_meta=FRONT_META, side_meta=SIDE_META, base=BASE)
        options.update(changes)
        return observe_explicit(sample() if data is None else data, **options)

    def test_full_explicit_conversion(self):
        report = self.observe()
        unit = 200.0 / (470.0 - 30.0)
        self.assertEqual(report["method"], "explicit")
        self.assertAlmostEqual(report["mm_per_pixel"], unit)
        self.assertEqual(report["center_x"], 200.0)
        self.assertEqual(report["top_y"], 30.0)
        self.assertEqual(report["chin_y"], 470.0)
        self.assertEqual(report["raw_mm"], {"chin_z": 58.0})
        self.assertEqual(report["targets"], {"chin_z": 58.0})
        self.assertEqual(report["limited"], [])
        self.assertEqual(report["review"], [])
        self.assertEqual(set(report["excluded"]), EXCLUDED)
        self.assertNotIn("skull_depth", report["raw_mm"])
        self.assertEqual(report["front"], FRONT_META)
        self.assertEqual(report["side"]["source_size"], SIDE_META["source_size"])
        self.assertAlmostEqual(report["side"]["mm_per_pixel"], unit)
        self.assertEqual(report["profile"], {
            "direction": "left",
            "nose_px": [100.0, 330.0],
            "nose_to_lip_mm": round(20.0 * unit, 4),
            "front_y": 330.0,
            "iris_px": [145.0, 260.0],
            "nose_to_iris_mm": round(45.0 * unit, 4),
        })
        self.assertEqual(report["features_px"], {
            "eye_center": 261.0,
            "eye_x": 66.0,
            "eye_width": 69.0,
            "eye_height": 33.0,
            "eye_tip": 0.0,
            "mouth_center": 360.0,
            "mouth_width": 61.0,
            "mouth_x": 200.0,
            "corner": 0.0,
            "nose_y": 330.0,
        })
        json.dumps(report, allow_nan=False)

    def test_does_not_mutate_inputs(self):
        data, front, side, base = sample(), copy.deepcopy(FRONT_META), copy.deepcopy(SIDE_META), copy.deepcopy(BASE)
        observe_explicit(data, front, side, base)
        self.assertEqual(data, DATA)
        self.assertEqual(front, FRONT_META)
        self.assertEqual(side, SIDE_META)
        self.assertEqual(base, BASE)

    def test_front_only_uses_front_nose(self):
        data = sample()
        del data["side"]
        data["front"]["nose_y"] = 335.0
        report = self.observe(data, side_meta=None)
        self.assertIsNone(report["side"])
        self.assertIsNone(report["profile"])
        self.assertEqual(report["features_px"]["nose_y"], 335.0)
        self.assertEqual(report["review"], ["depth_unobserved"])
        self.assertEqual(set(report["excluded"]), EXCLUDED)

    def test_side_only_is_allowed_and_marks_missing_front(self):
        data = sample()
        for key in ("eyes", "mouth", "nose_y"):
            del data["front"][key]
        report = self.observe(data)
        self.assertEqual(report["review"], ["eyes_unobserved", "mouth_unobserved"])
        self.assertEqual(report["features_px"], {"nose_y": 330.0})
        self.assertEqual(report["profile"]["direction"], "left")
        self.assertEqual(report["side"]["source_size"], SIDE_META["source_size"])

    def test_missing_front_features_are_listed(self):
        cases = [
            ("eyes only", ("mouth", "nose_y"), None,
             ["mouth_unobserved", "depth_unobserved"],
             {"eye_center", "eye_x", "eye_width", "eye_height", "eye_tip"}),
            ("mouth only", ("eyes", "nose_y"), None,
             ["eyes_unobserved", "depth_unobserved"],
             {"mouth_center", "mouth_width", "mouth_x", "corner"}),
            ("nose only", ("eyes", "mouth"), 335.0,
             ["eyes_unobserved", "mouth_unobserved", "depth_unobserved"],
             {"nose_y"}),
        ]
        for name, removed, nose, review, keys in cases:
            with self.subTest(name=name):
                data = sample()
                del data["side"]
                for key in removed:
                    del data["front"][key]
                if nose is None:
                    data["front"].pop("nose_y", None)
                else:
                    data["front"]["nose_y"] = nose
                report = self.observe(data, side_meta=None)
                self.assertEqual(report["review"], review)
                self.assertEqual(set(report["features_px"]), keys)

    def test_requires_a_front_feature_or_side(self):
        data = sample()
        for key in ("eyes", "mouth", "nose_y"):
            del data["front"][key]
        del data["side"]
        with self.assertRaises(ValueError):
            self.observe(data, side_meta=None)

    def test_side_and_meta_must_appear_together(self):
        with self.assertRaises(ValueError):
            self.observe(side_meta=None)
        data = sample()
        del data["side"]
        with self.assertRaises(ValueError):
            self.observe(data)

    def test_reference_mm_sets_scale_and_clamps_chin(self):
        report = self.observe(reference_mm=208.0)
        unit = 208.0 / 440.0
        self.assertAlmostEqual(report["mm_per_pixel"], unit)
        self.assertEqual(report["raw_mm"], {"chin_z": 50.0})
        self.assertEqual(report["targets"], {"chin_z": 50.0})
        self.assertEqual(report["limited"], [])
        clamped = self.observe(reference_mm=220.0)
        self.assertEqual(clamped["raw_mm"], {"chin_z": 38.0})
        self.assertEqual(clamped["targets"], {"chin_z": 44.0})
        self.assertEqual(clamped["limited"], ["chin_z"])
        self.assertIn("outline_limited", clamped["review"])
        self.assertAlmostEqual(clamped["mm_per_pixel"], 0.5)
        self.assertAlmostEqual(clamped["side"]["mm_per_pixel"], 0.5)
        self.assertEqual(clamped["profile"]["nose_to_lip_mm"], 10.0)
        self.assertEqual(clamped["profile"]["nose_to_iris_mm"], 22.5)
        for value in (100.0, 350.0):
            with self.subTest(value=value):
                self.assertAlmostEqual(self.observe(reference_mm=value)["mm_per_pixel"], value / 440.0)

    def test_side_scale_and_row_mapping(self):
        data = sample()
        del data["front"]["nose_y"]
        meta = copy.deepcopy(SIDE_META)
        data["side"].update(crown_y=60, chin_y=420, nose=[100, 270],
                            lip=[120, 300], iris=[145, 200])
        report = self.observe(data, side_meta=meta)
        side_unit = 200.0 / 360.0
        front_y = 30.0 + (270.0 - 60.0) * 440.0 / 360.0
        self.assertAlmostEqual(report["side"]["mm_per_pixel"], side_unit)
        self.assertAlmostEqual(report["profile"]["front_y"], front_y)
        self.assertAlmostEqual(report["features_px"]["nose_y"], front_y)
        self.assertEqual(report["profile"]["nose_to_lip_mm"], round(20.0 * side_unit, 4))
        self.assertEqual(report["profile"]["nose_to_iris_mm"], round(45.0 * side_unit, 4))
        self.assertAlmostEqual(report["mm_per_pixel"], 200.0 / 440.0)

    def test_right_facing_uses_mirrored_lateral_order(self):
        data = sample()
        data["side"].update(facing="right", nose=[300, 330], lip=[280, 360], iris=[255, 260])
        report = self.observe(data)
        unit = 200.0 / 440.0
        self.assertEqual(report["profile"]["direction"], "right")
        self.assertEqual(report["profile"]["nose_to_lip_mm"], round(20.0 * unit, 4))
        self.assertEqual(report["profile"]["nose_to_iris_mm"], round(45.0 * unit, 4))
        self.assertEqual(report["profile"]["nose_px"], [300.0, 330.0])

    def test_both_nose_views_are_preserved_and_warn(self):
        data = sample()
        data["front"]["nose_y"] = 335.0
        report = self.observe(data)
        self.assertEqual(report["features_px"]["nose_y"], 335.0)
        self.assertEqual(report["profile"]["front_y"], 330.0)
        self.assertEqual(report["review"], ["nose_y_mismatch"])

    def test_obvious_nose_view_mismatch_is_rejected(self):
        data = sample()
        data["front"]["nose_y"] = 400.0
        with self.assertRaises(ValueError):
            self.observe(data)

    def test_inclusive_pixel_limits_are_allowed(self):
        data = sample()
        del data["side"]
        data["front"]["eyes"][1][2] = 399
        data["front"]["chin_y"] = 499
        report = self.observe(data, side_meta=None)
        self.assertEqual(report["chin_y"], 499.0)
        self.assertAlmostEqual(
            report["features_px"]["eye_x"],
            ((232.0 + 399.0) - (100.0 + 168.0)) / 4.0,
        )
        self.assertEqual(report["review"], ["depth_unobserved"])

    def test_minimum_head_span_of_thirty_pixels_is_accepted(self):
        data = {
            "format": "morpheion/observations/1",
            "front": {
                "size_px": [400, 500],
                "center_x": 200,
                "crown_y": 100,
                "chin_y": 130,
                "eyes": [[100, 105, 168, 112], [232, 105, 300, 112]],
                "mouth": [170, 124, 230],
                "nose_y": 120,
            },
        }
        report = self.observe(data, side_meta=None)
        self.assertEqual(report["review"], ["depth_unobserved"])
        self.assertAlmostEqual(report["mm_per_pixel"], 200.0 / 30.0)

    def test_optional_iris_is_not_invented(self):
        data = sample()
        del data["side"]["iris"]
        report = self.observe(data)
        self.assertNotIn("nose_to_iris_mm", report["profile"])
        self.assertNotIn("iris_px", report["profile"])
        self.assertEqual(report["profile"]["nose_to_lip_mm"], round(20.0 * 200.0 / 440.0, 4))

    def test_locate_accepts_explicit_report(self):
        report = self.observe()
        unit = report["mm_per_pixel"]
        default_eye = BASE["crown_z"] - (report["features_px"]["eye_center"] - report["top_y"]) * unit
        default_mouth = BASE["crown_z"] - (report["features_px"]["mouth_center"] - report["top_y"]) * unit
        default_nose = BASE["crown_z"] - (report["features_px"]["nose_y"] - report["top_y"]) * unit
        eyes, mouth, nose = locate(report, BASE, default_eye, default_mouth, default_nose)
        self.assertAlmostEqual(eyes["eye_x"], 30.0)
        self.assertAlmostEqual(eyes["eye_z"], 153.0)
        self.assertAlmostEqual(mouth["width"], 61.0 * unit, places=3)
        self.assertAlmostEqual(nose["nose_position"], 0.0)
        self.assertNotIn("limited_features", report)

    def test_different_analysis_size_does_not_rescale(self):
        meta = copy.deepcopy(FRONT_META)
        meta["analysis_size"] = [50, 100]
        report = self.observe(front_meta=meta)
        self.assertEqual(report["features_px"]["eye_x"], 66.0)
        self.assertEqual(report["top_y"], 30.0)
        self.assertEqual(report["chin_y"], 470.0)
        self.assertAlmostEqual(report["mm_per_pixel"], 200.0 / 440.0)

    def test_rejects_unknown_missing_and_wrong_typed_keys(self):
        cases = []
        cases.append(("data not object", [], {}))
        data = sample(); data["extra"] = 1; cases.append(("unknown top key", data, {}))
        data = sample(); data["front"]["extra"] = 1; cases.append(("unknown front key", data, {}))
        data = sample(); data["side"]["extra"] = 1; cases.append(("unknown side key", data, {}))
        data = sample(); del data["format"]; cases.append(("missing format", data, {}))
        data = sample(); data["format"] = "morpheion/observations/2"; cases.append(("wrong format", data, {}))
        data = sample(); data["format"] = 1; cases.append(("bad format type", data, {}))
        data = sample(); del data["front"]; cases.append(("missing front", data, {}))
        data = sample(); data["front"] = []; cases.append(("front not object", data, {}))
        data = sample(); data["side"] = None; cases.append(("null side", data, {}))
        for key in ("size_px", "center_x", "crown_y", "chin_y"):
            data = sample(); del data["front"][key]; cases.append(("missing front " + key, data, {}))
        for key in ("size_px", "crown_y", "chin_y", "facing", "nose", "lip"):
            data = sample(); del data["side"][key]; cases.append(("missing side " + key, data, {}))
        for name, data, change in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.observe(data, **change)

    def test_rejects_bad_types_and_nonfinite_values(self):
        cases = []
        def add(name, mutate):
            data = sample()
            mutate(data)
            cases.append((name, data))
        add("float front size", lambda d: d["front"].update(size_px=[400.0, 500]))
        add("tuple front size", lambda d: d["front"].update(size_px=(400, 500)))
        add("bad front size", lambda d: d["front"].update(size_px=[400]))
        add("zero front size", lambda d: d["front"].update(size_px=[0, 500]))
        add("oversize front size", lambda d: d["front"].update(size_px=[25_000_001, 500]))
        add("bool center", lambda d: d["front"].update(center_x=True))
        add("string center", lambda d: d["front"].update(center_x="200"))
        add("nan center", lambda d: d["front"].update(center_x=float("nan")))
        add("infinite center", lambda d: d["front"].update(center_x=float("inf")))
        add("overflow center", lambda d: d["front"].update(center_x=10**400))
        add("nan crown", lambda d: d["front"].update(crown_y=float("nan")))
        add("infinite chin", lambda d: d["front"].update(chin_y=float("inf")))
        add("nan eye", lambda d: d["front"]["eyes"][0].__setitem__(0, float("nan")))
        add("overflow eye", lambda d: d["front"]["eyes"][0].__setitem__(2, 10**400))
        add("one eye box", lambda d: d["front"].update(eyes=d["front"]["eyes"][:1]))
        add("short eye box", lambda d: d["front"].update(eyes=[[100, 245, 168]]))
        add("null eye boxes", lambda d: d["front"].update(eyes=None))
        add("short mouth", lambda d: d["front"].update(mouth=[170, 360]))
        add("long mouth", lambda d: d["front"].update(mouth=[170, 360, 230, 1]))
        add("null mouth", lambda d: d["front"].update(mouth=None))
        add("string nose", lambda d: d["front"].update(nose_y="330"))
        add("nan nose", lambda d: d["front"].update(nose_y=float("nan")))
        add("bad facing", lambda d: d["side"].update(facing="front"))
        add("null facing", lambda d: d["side"].update(facing=None))
        add("short side nose", lambda d: d["side"].update(nose=[100]))
        add("nan side lip", lambda d: d["side"].update(lip=[120, float("nan")]))
        add("null side iris", lambda d: d["side"].update(iris=None))
        for name, data in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.observe(data)

    def test_rejects_out_of_bounds_and_degenerate_geometry(self):
        cases = []
        def add(name, mutate):
            data = sample()
            mutate(data)
            cases.append((name, data))
        add("center left of image", lambda d: d["front"].update(center_x=-1))
        add("center at width", lambda d: d["front"].update(center_x=400))
        add("center past last column", lambda d: d["front"].update(center_x=399.5))
        add("crown above image", lambda d: d["front"].update(crown_y=-1))
        add("chin at height", lambda d: d["front"].update(chin_y=500))
        add("crown equals chin", lambda d: d["front"].update(crown_y=470))
        add("crown below chin", lambda d: d["front"].update(crown_y=480))
        add("front span under 30", lambda d: d["front"].update(crown_y=450, chin_y=470))
        add("eye outside image", lambda d: d["front"]["eyes"][0].__setitem__(2, 400))
        add("eye past last column", lambda d: d["front"]["eyes"][0].__setitem__(2, 399.5))
        add("eye inverted", lambda d: d["front"]["eyes"][0].__setitem__(0, 200))
        add("eye zero height", lambda d: d["front"]["eyes"][0].__setitem__(3, 245))
        add("eyes reversed", lambda d: d["front"].update(eyes=d["front"]["eyes"][::-1]))
        add("eyes overlap", lambda d: d["front"]["eyes"][1].__setitem__(0, 160))
        add("eyes both left of center", lambda d: d["front"].update(center_x=350))
        add("eyes both right of center", lambda d: d["front"].update(center_x=50))
        add("eye at crown", lambda d: d["front"]["eyes"][0].__setitem__(1, 30))
        add("mouth reversed", lambda d: d["front"].update(mouth=[230, 360, 170]))
        add("mouth outside image", lambda d: d["front"].update(mouth=[170, 500, 230]))
        add("mouth at crown", lambda d: d["front"].update(mouth=[170, 30, 230]))
        add("nose outside image", lambda d: d["front"].update(nose_y=500))
        add("nose at chin", lambda d: d["front"].update(nose_y=470))
        add("side crown equals chin", lambda d: d["side"].update(crown_y=470))
        add("side span under 30", lambda d: d["side"].update(crown_y=450, chin_y=470))
        add("side nose outside image", lambda d: d["side"].update(nose=[-1, 330]))
        add("side lip outside image", lambda d: d["side"].update(lip=[120, 500]))
        add("side nose equals lip x", lambda d: d["side"].update(nose=[120, 330]))
        add("side lip behind nose left", lambda d: d["side"].update(lip=[80, 360]))
        add("side iris in front of nose", lambda d: d["side"].update(iris=[90, 260]))
        add("side nose at crown", lambda d: d["side"].update(nose=[100, 30]))
        add("side lip at chin", lambda d: d["side"].update(lip=[120, 470]))
        add("right-facing with left layout", lambda d: d["side"].update(facing="right"))
        for name, data in cases:
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.observe(data)

    def test_rejects_bad_meta_and_base(self):
        def changed_meta(source, **update):
            meta = copy.deepcopy(source)
            meta.update(update)
            return meta
        with self.assertRaises(ValueError):
            self.observe(front_meta=None)
        with self.assertRaises(ValueError):
            self.observe(front_meta={})
        with self.assertRaises(ValueError):
            self.observe(front_meta=changed_meta(FRONT_META, source_size=[401, 500]))
        with self.assertRaises(ValueError):
            self.observe(front_meta=changed_meta(FRONT_META, analysis_size=[401, 500]))
        with self.assertRaises(ValueError):
            self.observe(front_meta=changed_meta(FRONT_META, analysis_size=[200]))
        with self.assertRaises(ValueError):
            self.observe(side_meta=None)
        with self.assertRaises(ValueError):
            self.observe(side_meta=changed_meta(SIDE_META, source_size=[401, 500]))
        with self.assertRaises(ValueError):
            self.observe(side_meta=changed_meta(SIDE_META, analysis_size=[401, 500]))
        for name, base in (
            ("base not object", []),
            ("base missing chin", {"crown_z": 258.}),
            ("base missing crown", {"chin_z": 58.}),
            ("base not finite", {"crown_z": float("nan"), "chin_z": 58.}),
            ("base float overflow", {"crown_z": 1e308, "chin_z": 58.}),
            ("base int overflow", {"crown_z": 10**400, "chin_z": 58.}),
            ("base reversed", {"crown_z": 58., "chin_z": 258.}),
            ("base equal", {"crown_z": 58., "chin_z": 58.}),
        ):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    self.observe(base=base)

    def test_rejects_bad_reference_mm(self):
        for value in (0.0, -1.0, 99.0, 351.0, float("nan"), float("inf"),
                      10**400, "200", True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.observe(reference_mm=value)


if __name__ == "__main__":
    unittest.main()
