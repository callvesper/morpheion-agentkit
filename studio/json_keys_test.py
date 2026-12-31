"""Exercise the public wire format with the standard library, without decoding aliases."""
import json
import subprocess
import unittest

from morpheion_core import json_io
from storage import ROOT, view_page


def checked(text):
    def unique(pairs):
        if any(not k.isascii() for k, _ in pairs) or len(dict(pairs)) != len(pairs):
            raise ValueError("Expected distinct ASCII keys")
        return dict(pairs)
    return json.loads(text, object_pairs_hook=unique)


class WireFormat(unittest.TestCase):
    def test_packaged_data(self):
        for folder in ("samples", "figure"):
            for path in (ROOT / folder).rglob("*.json"):
                with self.subTest(path=path):
                    wire = checked(path.read_bytes())
                    self.assertEqual(json_io.external(json_io.loads(path.read_bytes())), wire)

    def test_cli(self):
        doc = checked((ROOT / "samples/knob.json").read_bytes())
        self.assertEqual(set(doc), {"cross_sections", "ring_points", "segments", "capped"})
        self.assertEqual(len(doc["cross_sections"]), 15)
        from runtime_paths import resolve
        python = resolve()[1]
        for args in (["example", "knob"], ["figure", "list"], ["init", "character"]):
            raw = subprocess.check_output([python, "-B", str(ROOT / "cli.py"), *args])
            checked(raw)
            self.assertNotIn(b'"__utf8_', raw)

    def test_labels_and_collisions(self):
        old = {"截面": [[0, 1, 2]], "名称": "保留中文", "对象": {"自定义对象": ["示例"]}}
        data = json_io.dumps(old)
        wire = checked(data)
        self.assertEqual(wire["display_name"], "保留中文")
        self.assertEqual(json_io.loads(data), old)
        self.assertEqual(json_io.loads(json.dumps(old)), old)
        for obj in ({"截面": [], "cross_sections": "user field"}, {"__utf8_01": 1}):
            self.assertEqual(json_io.loads(json_io.dumps(obj)), obj)
        for raw in ('{"segments":1,"segments":2}', json.dumps({"分段": 1, "segments": 2})):
            with self.assertRaises(ValueError):
                json_io.loads(raw)

    def test_view(self):
        text = view_page("/*VIEW_FIELDS*/\nDATA", "DATA", {"名称": "</script>", "姿势": [{"甲": 3}]})
        self.assertNotIn("</script>", text)
        checked(text.splitlines()[-1])
