"""Expressions on solved Face Lab geometry, including its closed traced lip contour."""
import json
from pathlib import Path
import shutil
import struct
import tempfile
import unittest

import numpy as np

from portrait_cli import LAB, run_node


@unittest.skipUnless(shutil.which("node"), "requires Node 20+")
class ExpressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        run_node("Engine/agent.cjs", [LAB / "Engine/FrontExample.json", "front"], cls.root)
        cls.fit = cls.root / "front/Fit.json"
        assert json.loads(cls.fit.read_bytes())["parameters"]["lipTrace"] == 1

    def generate(self, stage, scope="head", settings=None, source=None, *, static=False):
        output = self.root / f"{self._testMethodName}-{stage}-{scope}.json"
        args = [source or self.fit, output, stage, scope, json.dumps(settings or {}), "portrait.glb"]
        if static:
            args.append("static")
        receipt = run_node("expressions.cjs", args, self.root)
        data = json.loads(output.read_bytes())
        binary = (self.root / "portrait.glb").rename(output.with_suffix(".glb"))
        self.check_glb(binary.read_bytes(), data)
        self.assertEqual(data["shapes"], json.loads(receipt)["shapes"])
        self.assertEqual(data["attribution"]["license"], "CC BY 4.0")
        return data

    def check_glb(self, raw, data):
        magic, version, size, length, kind = struct.unpack_from("<4sIII4s", raw)
        self.assertEqual((magic, version, size, kind), (b"glTF", 2, len(raw), b"JSON"))
        scene = json.loads(raw[20:20+length])
        binary = memoryview(raw)[28+length:]
        self.assertEqual(struct.unpack_from("<I4s", raw, 20+length), (len(binary), b"BIN\0"))
        self.assertEqual(scene["buffers"], [{"byteLength": len(binary)}])
        self.assertEqual(scene["asset"]["extras"]["attribution"], data["attribution"])
        self.assertEqual(len(scene["images"]), 2)
        self.assertEqual(len(scene["meshes"]), len(data["objects"]))
        self.assertEqual("skins" in scene, "rig" in data)

        def read(index):
            acc = scene["accessors"][index]
            view = scene["bufferViews"][acc["bufferView"]]
            start = view.get("byteOffset", 0)
            end = start + view["byteLength"]
            self.assertEqual(start % 4, 0)
            self.assertLessEqual(end, len(binary))
            dtype = {5126: "<f4", 5123: "<u2"}[acc["componentType"]]
            width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
            return np.frombuffer(binary[start:end], dtype=dtype).reshape(acc["count"], width)

        if "rig" in data:
            rig = data["rig"]
            joints = rig["joints"]
            skin = scene["skins"][0]
            self.assertEqual([scene["nodes"][i]["name"] for i in skin["joints"]], [j["name"] for j in joints])
            offsets = read(skin["inverseBindMatrices"])[:, 12:15]
            np.testing.assert_allclose(-offsets, [j["position"] for j in joints], atol=2e-7)
        for i, (mesh, obj) in enumerate(zip(scene["meshes"], data["objects"], strict=True)):
            node = next(n for n in scene["nodes"] if n.get("mesh") == i)
            self.assertEqual(mesh["name"], obj["name"])
            prim = mesh["primitives"][0]
            attr = prim["attributes"]
            points = read(attr["POSITION"])
            np.testing.assert_array_equal(points, np.array(obj["v"], dtype=np.float32))
            self.assertLess(read(prim["indices"]).max(), len(points))
            self.assertIn("TEXCOORD_0" if obj["group"] == "iris" else "COLOR_0", attr)
            names = mesh.get("extras", {}).get("targetNames", [])
            self.assertEqual(names, list(obj["shapes"]))
            self.assertEqual(mesh.get("weights", []), [0]*len(names))
            for name, target in zip(names, prim.get("targets", []), strict=True):
                # The adapter writes deltas in metres. Applying one full
                # weight must recover the same absolute target as Blender.
                np.testing.assert_allclose(points + read(target["POSITION"]), obj["shapes"][name],
                                           rtol=0, atol=3.e-7)
                self.assertTrue(np.isfinite(read(target["NORMAL"])).all())
            self.assertEqual("skin" in node, "rig" in data)
            self.assertEqual("WEIGHTS_0" in attr, "rig" in data)
            self.assertEqual("JOINTS_0" in attr, "rig" in data)
            if "rig" in data:
                self.assertEqual(node["skin"], 0)
                ids, weights = read(attr["JOINTS_0"]), read(attr["WEIGHTS_0"])
                self.assertLess(ids.max(), len(joints))
                np.testing.assert_allclose(weights.sum(axis=1), 1, rtol=0, atol=2e-7)
                if i == 0:
                    expected = np.zeros((len(points), 4, 2))
                    for j, row in enumerate(rig["weights"]):
                        expected[j, :len(row)] = row
                    np.testing.assert_array_equal(ids, expected[:, :, 0])
                    np.testing.assert_allclose(weights, expected[:, :, 1], atol=1e-7)
                else:
                    head = next(k for k, j in enumerate(joints) if j["name"] == "Head")
                    self.assertTrue((ids[:, 0] == head).all() and (weights[:, 0] == 1).all())

    def test_static_rig_override_and_restricted_output_name(self):
        source = self.root / "static.json"
        source.write_text(json.dumps(dict(format="face-lab/v1", topology="adaptive", parameters={})))
        data = self.generate("low", "body", {"expressions": False}, source, static=True)
        self.assertNotIn("rig", data)
        for extra in (["other.glb"], ["../portrait.glb"], ["portrait.glb", "other"]):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, "portrait.glb"):
                run_node("expressions.cjs", [source, "bad.json", "low", "body", "{}", *extra], self.root)
        self.assertFalse((self.root / "bad.json").exists())

    def test_same_topology_and_landmarks_at_both_stages(self):
        for stage in ("low", "final"):
            with self.subTest(stage=stage):
                data = self.generate(stage)
                skin = data["objects"][0]
                self.assertEqual(set(skin["shapes"]), {"Blink", "Smile", "Mouth_Open",
                                                       "Mouth_Corner_L", "Mouth_Corner_R"})
                self.assertEqual(len(skin["regions"]), len(skin["f"]))
                self.assertTrue(all(len(f) == 4 for f in skin["f"]))
                for part in data["objects"]:
                    v = np.array(part["v"])
                    for label, target in part["shapes"].items():
                        self.assertEqual(np.shape(target), v.shape)
                        self.assertTrue(np.isfinite(target).all())
                        if part is skin:
                            ids = data["neck"]
                            np.testing.assert_array_equal(v[ids], np.array(target)[ids])
                stats = data["expression_report"]
                self.assertEqual(stats["skin_adaptation"]["changed_vertices"], 0)
                rest, posed = stats["before"], stats["after"]
                for side in (0, 1):
                    self.assertLess(posed["Blink"]["eye_aperture_mm"][side],
                                    rest["eye_aperture_mm"][side]*.03)
                    corners = rest["corner_height_mm"]
                    self.assertGreater(posed["Smile"]["corner_height_mm"][side], corners[side]+2)
                    raised = posed[["Mouth_Corner_L", "Mouth_Corner_R"][side]]["corner_height_mm"]
                    self.assertGreater(raised[side], corners[side]+1)
                    self.assertAlmostEqual(raised[1-side], corners[1-side], places=4)
                self.assertLess(rest["mouth_gap_mm"], .03)
                self.assertGreater(posed["Mouth_Open"]["mouth_gap_mm"], 10)
                inside = np.array(skin["f"])[np.array(skin["regions"]) == "inside"]
                self.assertGreater(len(inside), 0)
                motion = np.array(skin["shapes"]["Mouth_Open"]) - skin["v"]
                self.assertGreater(abs(motion[inside]).max(), .005)
                by_name = {o["name"]: o for o in data["objects"]}
                for name in ("Tongue", "Upper_enamel", "Lower_enamel"):
                    self.assertIn("Mouth_Open", by_name[name]["shapes"])
                for side in ("L", "R"):
                    shifts = []
                    for name in ("Iris", "Pupil", "Catchlight"):
                        part = by_name[name + "_" + side]
                        shifts.extend(np.subtract(part["shapes"]["Blink"], part["v"]))
                    self.assertLess(np.ptp(shifts, axis=0).max(), 1.e-10)

    def test_wide_asymmetric_lip_uses_the_actual_centre_crossings(self):
        run_node("Engine/agent.cjs", [LAB / "Engine/LinesExample.json", "lines"], self.root)
        source = self.root / "lines/Fit.json"
        original = source.read_bytes()
        for stage in ("low", "final"):
            with self.subTest(stage=stage):
                data = self.generate(stage, source=source)
                stats = data["expression_report"]
                correction = stats["skin_adaptation"]
                self.assertTrue(correction["same_topology"])
                self.assertGreater(correction["changed_vertices"], 0)
                self.assertLess(correction["peak_mm"], 5.1)
                self.assertAlmostEqual(correction["adapted"]["mouth_gap_mm"], 30.14, delta=.1)
                self.assertLess(stats["after"]["Mouth_Close"]["mouth_gap_mm"], .03)
                ring = next(ids for tag, ids in data["paths"] if tag == "mouth")
                centre = len(ring)//2
                skin = data["objects"][0]
                for target in [skin["v"], *skin["shapes"].values()]:
                    x = np.array(target)[ring, 0]
                    self.assertTrue((np.diff(x[centre-2:centre+3]) < 0).all())
                self.assertEqual(source.read_bytes(), original)

    def test_disable_and_reject_invalid_controls(self):
        data = self.generate("low", settings={"expressions": False})
        self.assertEqual(data["shapes"], [])
        self.assertTrue(all(not part["shapes"] for part in data["objects"]))
        for settings in ({"blink": 1.1}, {"smile": True}, {"expressions": 1}, {"script": "x"}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                self.generate("final", settings=settings)

    def test_body_is_stationary_and_has_native_binding(self):
        source = self.root / "curve.json"
        source.write_text(json.dumps(dict(format="face-lab/v1", parameters=dict(mouthGap=.06),
                                          topology="adaptive")))
        data = self.generate("low", "body", {"blink": .85, "mouthGap": .12}, source)
        skin = data["objects"][0]
        self.assertEqual(len(data["rig"]["weights"]), len(skin["v"]))
        self.assertIn("Mouth_Close", data["shapes"])
        torso = np.array(skin["f"])[np.array(skin["regions"]) == "body"]
        self.assertGreater(len(torso), 0)
        for target in skin["shapes"].values():
            np.testing.assert_array_equal(np.array(target)[torso], np.array(skin["v"])[torso])
