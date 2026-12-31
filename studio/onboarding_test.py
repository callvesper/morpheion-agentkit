"""CLI and native Blender checks for guided workbench entry points."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from delivery_check import read_spec
import environment_probe as probe
from intent_plan import intent
from morpheion_core import json_io
from runtime_paths import command
from session_client import _environment
from stage_plan import from_file
from starters import STARTERS, recipe
from storage import ROOT, digest, sha


class Entry(unittest.TestCase):
    def test_context(self):
        for kind, key in [("hair", "locks"), ("ornament", "ornaments"), ("material", "material")]:
            doc = dict(object_type=kind, stage="create")
            info = intent(doc)["entries"][0]
            self.assertEqual(info["tool"], key)
            self.assertEqual(info["starter"]["example_argv"], ["example", key])
            self.assertEqual(intent(dict(doc, stage="delivery", inputs=["scene.blend"]))["首选工具"], "inspect")
        refine = dict(object_type="hair", stage="refine")
        self.assertEqual(intent(refine)["首选工具"], "groom")
        self.assertEqual(intent(dict(refine, inputs=["guide.json"]))["首选工具"], "locks")
        self.assertEqual(intent(dict(refine, tool="strand"))["首选工具"], "strand")
        self.assertEqual(intent(dict(refine, checks=[{"category":"topology"}]))["首选工具"], "inspect")
        for bad in (dict(stage="motion"), dict(object_type="x"), dict(refine, stage="none")):
            with self.assertRaises(ValueError):
                intent(bad)

    def test_schema_inference(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "same file.json"
            for k in STARTERS:
                path.write_text(json_io.public_dumps(recipe(k)))
                plan = from_file(["--recipe", str(path)])["entries"][0]
                self.assertEqual(plan["argv_template"], [k, str(path)])
                self.assertFalse(plan["missing_inputs"])
                spot = from_file(["--recipe", str(path), "--stage", "preview"])["entries"][0]
                self.assertEqual(spot["tool"], "export")
                self.assertIn("views --quick", spot["after_export"])
            path.write_text(json_io.public_dumps({"部件": [{"形体": {}}, {"形体": {}}]}))
            assembly = from_file(["--recipe", str(path)])["entries"][0]
            self.assertEqual(assembly["argv_template"][:2], ["assembly", str(path)])
            self.assertEqual(assembly["missing_inputs"], ["PART", "OTHER"])
            scene = path.with_suffix(".blend")
            scene.touch()
            contact = from_file(["--recipe", str(scene), "--stage", "motion"])["entries"][0]
            self.assertIn(str(scene), contact["argv_template"])
            self.assertEqual(contact["missing_inputs"], ["pairs.json"])
            path.write_text('{"display_name":"hair","unknown":"material"}')
            with self.assertRaises(ValueError):
                from_file(["--recipe",str(path)])

    def test_legacy_and_dynamic_fields(self):
        raw = {"用途":"help", "分段":4, "自命名": {"中文":"unchanged"}, "$named":1, "segments":2}
        text = json_io.public_dumps(raw, ensure_ascii=False)
        self.assertNotIn("__utf8_", text)
        self.assertEqual(json.loads(text)["tool_purpose"], "help")
        self.assertEqual(json_io.loads(text), raw)
        literal = dict(raw, bead_piece="literal", tool_purpose=False)
        self.assertEqual(json_io.loads(json_io.dumps(literal)), literal)
        self.assertEqual(json_io.loads(json_io.public_dumps(literal)), literal)
        self.assertEqual(json_io.loads('{"__utf8_e794a8e98094":"test"}'), {"用途":"test"})
        for bad in ('{"tool_purpose":1,"__utf8_e794a8e98094":2}',
                    '{"$named":[["未登记字段",1],["未登记字段",2]]}',
                    '{"$named":[["分段",1]]}'):
            with self.assertRaises(ValueError):
                json_io.loads(bad)
        # Pin pre-upgrade object fingerprints even though the public spelling changes.
        import hashlib
        expected = hashlib.sha256(b'{"__utf8_e794a8e98094":"help"}').hexdigest()
        self.assertEqual(digest({"用途":"help"}), expected)

    def test_missing_relation_names(self):
        spec = dict(unit="mm", objects=[dict(object="A")], relations=[dict(a="A",b="neck",max_gap_mm=1)])
        with self.assertRaisesRegex(ValueError, r'relations\[0\].*objects.*"object": "neck"'):
            read_spec(json.dumps(spec))
        spec["objects"].append(dict(object="neck"))
        self.assertEqual(read_spec(json.dumps(spec)), spec)

    @unittest.skipUnless(hasattr(os, "ST_RDONLY"), "Linux mount flags")
    def test_userns_failure(self):
        error = "bwrap: cannot open /proc/sys/user/max_user_namespaces: Read-only file system"
        with tempfile.TemporaryDirectory() as tmp, patch.object(probe, "CACHE", Path(tmp)), \
                patch("os.statvfs", return_value=SimpleNamespace(f_flag=os.ST_RDONLY)), \
                patch("cpp_runner.local_cache", return_value=Path(tmp)), \
                patch.object(probe, "_programs", return_value={"gpp": "g++"}), \
                patch("cpp_runner.required", return_value="g++"), \
                patch("cpp_runner.invoke", side_effect=ValueError(error)) as invoke:
            cold = _environment({})
            self.assertEqual(cold["probe_state"], "not_probed")
            self.assertEqual(cold["disable_userns_mount"], "read_only")
            invoke.assert_not_called()
            report = probe.cpp_probe(refresh=True)
            self.assertEqual(report["issues"], ["BWRAP_DISABLE_USERNS_READ_ONLY"])
            self.assertTrue(report["disable_userns"]["required"])
            self.assertIn("help loft", report["routes"])
            self.assertFalse(report["ready"])
            self.assertEqual(invoke.call_count, 1)
        self.assertEqual(probe.cpp_failure(ValueError(error.replace("Read-only file system","Permission denied"))),
                         "BWRAP_DISABLE_USERNS_DENIED")


class NativeExamples(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.env = dict(os.environ, MORPHEION_AGENTKIT_LOG="0", MORPHEION_AGENTKIT_ISOLATED="1")
        self.env.pop("MORPHEION_AGENTKIT_ADDON", None)

    def run_cli(self, *args, code=0):
        p = subprocess.run([*command(ROOT),*args], env=self.env, cwd=self.folder,
                           capture_output=True, encoding="utf-8", timeout=90)
        self.assertEqual(p.returncode, code, (p.stdout[-500:], p.stderr[-300:]))
        self.assertNotIn('"__utf8_',p.stdout)
        if "--pretty" in args:
            self.assertIn("\n  ", p.stdout)
        return json.loads(p.stdout)

    def test_workflows(self):
        for key in STARTERS:
            with self.subTest(key=key):
                short = self.run_cli("help",key)
                full = self.run_cli("help",key,"--verbose")
                self.assertIn("starter", short)
                self.assertGreater(len(json.dumps(full)),len(json.dumps(short)))
                opts = short["starter"]
                sample = self.run_cli(*opts["example_argv"],"--pretty")
                (self.folder / opts["file_name"]).write_text(json.dumps(sample))
                report = self.run_cli(*opts["run_argv"])
                self.assertIn("model_recipe", report)
                saved = self.run_cli(*opts["export_argv"])
                self.assertTrue(saved["verified"])
                self.assertGreaterEqual(saved["readback"]["evaluated_meshes"], 1)
                self.assertEqual(sha(Path(saved["project"])),saved["sha256"])

    def test_iterate(self):
        src = self.folder / "test.json"
        src.write_text(json_io.public_dumps(recipe("ornaments")))
        dst = self.folder / "keep.blend"
        dst.write_bytes(b"unchanged")
        self.run_cli("export",src,dst,code=1)
        first = self.run_cli("export",src,dst,"--iterate")
        self.assertEqual(Path(first["project"]).name, "keep-v002.blend")
        second = self.run_cli("export",src,dst,"--iterate","--verify")
        self.assertEqual(Path(second["project"]).name, "keep-v003.blend")
        self.assertEqual(dst.read_bytes(), b"unchanged")
        self.assertEqual(sha(Path(first["project"])),first["sha256"])
        self.run_cli("export",dst,dst,"--iterate",code=1)
        self.run_cli("export",src,dst,"--iterate","--iterate",code=1)
