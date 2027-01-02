"""Check offline scene packing independently of a graphics driver."""
import base64
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

import character_view


def scene(n=4):
    base = np.zeros((n, 3))
    base[:4] = [(1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1)]
    skin = dict(v=base, f=[[0, 1, 2, 3]], materials=[0], colors=[[1., .8, .7]], shapes={})
    tip = base[:3].copy()
    moved = tip.copy()
    moved[2, 2] = -.75
    tongue = dict(v=tip, f=[[0, 1, 2]], materials=[0], colors=[[.7, .2, .3]],
                  shapes={"Mouth_Open": moved})
    loop = dict(seam_ids=[0, 1, 2, 3])
    return [skin, tongue], dict(eyes=dict(L=loop, R=loop), mouth=loop)


class Viewer(unittest.TestCase):
    def test_quads_and_sparse_attachment_offsets(self):
        for n, dtype in ((4, "<u2"), (65535, "<u4")):
            data = character_view._scene(*scene(n), {"Smile": .35})
            self.assertEqual(data["counts"], [1, 1])
            self.assertEqual(data["pose"]["Smile"], .35)
            self.assertEqual(data["pose"]["Mouth_Open"], 0.)
            self.assertEqual(data["apertures"], [[1, 3]]*3)
            faces = np.frombuffer(base64.b64decode(data["faces"]), dtype)
            self.assertEqual(faces.tolist(), [0, 1, 2, 3, n, n+1, n+2, n+2])
            key, ids, values = data["shapes"][0]
            self.assertEqual(key, "Mouth_Open")
            self.assertEqual(np.frombuffer(base64.b64decode(ids), dtype).tolist(), [n+2])
            self.assertEqual(np.frombuffer(base64.b64decode(values), "<f4").tolist(), [0., 0., -.75])

    def test_report_stays_data(self):
        parts, report = scene()
        report["warnings"] = ["</script><script>unsafe</script>"]
        report["reference"] = {"path": "private/portrait.png"}
        with tempfile.TemporaryDirectory() as tmp:
            character_view.write(tmp, parts, report, {})
            html = (Path(tmp)/"index.html").read_text(encoding="utf-8")
        self.assertNotIn("private/portrait.png", html)
        self.assertNotIn("<script>unsafe", html)
        packet = html.split('id="scene">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(packet)["warnings"], report["warnings"])
        self.assertNotIn("https://", html)
        self.assertNotIn("http://", html)
