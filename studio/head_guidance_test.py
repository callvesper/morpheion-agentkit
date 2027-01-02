"""End-to-end checks on the two crown laws and the pre-sculpt arch forecast."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from cli import main
from cpp_runner import generate, load_source
from head_guidance import HISTORY, SAMPLES, profile_parameters
from interface import dispatch
from morpheion_core import json_io
from morpheion_core.atelier import component
from morpheion_core.function_mesh import pack, unpack


def run(*args, status=0):
    raw, rc = dispatch(list(args), main)
    if rc != status:
        raise AssertionError(str(raw)[:900])
    return json_io.external(raw)


class Sources(unittest.TestCase):
    def test_known_source_and_adapter_only(self):
        for entry, pair in HISTORY.items():
            target = sha256(load_source(SAMPLES / entry)).hexdigest()
            for version, old in enumerate(pair):
                params = dict(粗模=1, 肖像=1, head_basis=0)
                if version:
                    params["crown_follow"] = .35
                form = dict(类型="球面", 参数=params, 源摘要=old)
                new = profile_parameters(form, target)
                self.assertNotIn("crown_profile", params)
                self.assertEqual(new["crown_profile"], version)
                self.assertEqual(new["crown_follow"], .35 if version else 0)
                self.assertIsNone(profile_parameters(form, "a"*64))
                self.assertIsNone(profile_parameters(dict(form, 源摘要="a"*64), target))
                other = "head.cpp" if entry == "cranium.cpp" else "cranium.cpp"
                self.assertIsNone(profile_parameters(form, sha256(load_source(SAMPLES / other)).hexdigest()))


@unittest.skipUnless(sys.platform == "linux", "Linux C++ generator")
class CrownProfiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.enterClassContext(patch("loft_payload.CACHE", cls.root))
        cls.enterClassContext(patch("sculpt_cli.INDEX", cls.root / "sculpts"))
        cls.source = load_source(SAMPLES / "head.cpp")
        cls.presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())

    def test_legacy_coordinates(self):
        # 854aca1, one ordered XYZ stream per preset, quantized to 1e-5 mm
        # so the comparison tolerates last-bit differences across libm builds.
        fingerprints = {
            "oval": "399f5959c6b74bd6e4df979a41440d5bbe0c7d0b7ca56a63ec8dabac8dcc474e",
            "round": "7e028531542af34bc0e4283b59235e6d7b814772c8a5937f301ffa5e35e87af4",
            "long": "9bcfb97f3305339046616a136202cce696fb6fd18b1657d631e1838958f0f68a",
            "square": "4956eb492a8f51fd4c88f6373ed54fedc8c5afc6f6db10c4d3737a1d677e4ae8",
            "heart": "d1817e51c083dcbeacf3d73c606424bab8ce882531669254f6be0e68200f2985",
            "chibi": "b5e086792ca1eb11888d93bd693a19e74e62d82e30bb7de6ac078a9712713db0",
            "cranial": "7154119ea07bb8fd40d6ddf199ac60dc027ff5e83cedbb613b382acb8e197e02",
        }
        options = dict(self.presets, cranial=dict(粗模=1, 肖像=1, head_basis=1, 颅弧=.8, 面宽支撑=3,
                                                  颅顶=-10, forehead_height=-10, face_height_scale=.72))
        for name, params in options.items():
            with self.subTest(name=name):
                raw = generate(self.source, dict(params, crown_profile=0))[0]
                p = unpack(component(raw)["形体"]["函数面"])[1]
                actual = sha256(np.rint(p*100000).astype("<i8").tobytes()).hexdigest()
                self.assertEqual(actual, fingerprints[name])

    def test_follow_zero_preserves_current_height_law(self):
        def points(**changes):
            raw = generate(self.source, dict(self.presets["chibi"], **changes))[0]
            return unpack(component(raw)["形体"]["函数面"])[1]

        old, axial, current = points(crown_profile=0), points(crown_follow=0), points()
        np.testing.assert_array_equal(old[:, :2], axial[:, :2])
        np.testing.assert_array_equal(current[:, 2], axial[:, 2])
        self.assertAlmostEqual(abs(old-axial).max(), 1.979705, places=5)
        with self.assertRaisesRegex(ValueError, "crown_profile"):
            points(crown_profile=.5)
        with self.assertRaisesRegex(ValueError, "crown_follow"):
            points(crown_profile=0, crown_follow=.6)

    def test_reuse_passive_recipe_and_keep_its_profile(self):
        for profile, name in enumerate(("legacy", "current")):
            raw = generate(self.source, dict(self.presets["chibi"], crown_profile=profile))[0]
            shape = component(raw)["形体"]
            meta, p, _ = unpack(shape["函数面"])
            meta["参数"].pop("jaw_follow")
            meta["参数"].pop("crown_profile")
            if not profile:
                meta["参数"].pop("crown_follow")
            meta["源摘要"] = HISTORY["head.cpp"][profile]
            shape["函数面"] = pack(meta, p.astype("<f8").tobytes())
            original = json_io.public_dumps(raw)
            path = self.root / (name + ".json")
            path.write_text(original)
            again = run("generate", "head", "--reuse", str(path), "--recipe")
            direct = run("generate", "head", "--preset", "chibi", "--crown-profile", name, "--recipe")
            self.assertEqual(again, direct)
            self.assertEqual(path.read_text(), original)

    def test_same_arch_on_blank_and_stylized_face(self):
        base = ["generate", "head", "--preset", "round", "--head-basis", "1",
                "--face-height-scale", ".68", "--multiplier", "2"]
        blank = run(*base, "--inspect", "head-blank")
        arch = blank["head_blank"]["crown_arch"]
        self.assertFalse(blank["head_blank"]["failed"])
        self.assertEqual(arch["bounds_mm"], [14, 22])
        self.assertFalse(arch["passed"])
        face = run(*base, "--features", "on", "--style", "stylized", status=2)
        self.assertEqual(face["head_guidance"][0]["readings_mm"], arch["readings_mm"])
        corrected = run(*face["generation_retry_argv"])
        self.assertEqual(corrected["group_count"], 31)
        params = corrected["function_generation"]["parameters"]
        self.assertEqual(params["skull_arc"], .8)
        for key, value in blank["function_generation"]["parameters"].items():
            if key != "skull_arc":
                self.assertEqual(params[key], value)
        retry = run(*blank["generation_retry_argv"])
        self.assertTrue(retry["head_blank"]["crown_arch"]["passed"])
        self.assertNotIn("head_guidance", retry)
