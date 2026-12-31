"""Analytic controls for signed fairing, openings and the public CLI."""

from morpheion_core import json_io as json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from cli import main
from morpheion_core.fair_patch import fair, terms
from interface import dispatch


def sheet():
    u = np.arange(-16.0, 17.0)
    x, z = np.meshgrid(u, u)
    y = 0.01 * x**2 - 0.007 * z**2 + 0.005 * x * z
    dents = 0.53 * np.exp(-((x - 5) ** 2 + z * z) / 12) - 0.42 * np.exp(
        -((x + 5) ** 2 + z * z) / 12
    )
    v = np.stack([x, y, z], axis=-1).reshape(-1, 3)
    g = v.copy()
    g[:, 1] += dents.ravel()
    a = np.arange(v.shape[0]).reshape(x.shape)[:-1, :-1].ravel()
    f = np.vstack(
        [np.column_stack([a, a + 1, a + 34]), np.column_stack([a, a + 34, a + 33])]
    )
    spec = {
        "横窗": [-14, -9, 9, 14],
        "纵窗": [-14, -9, 9, 14],
        "深度窗": [-10, -6, 6, 10],
        "步距mm": 1,
        "控点距mm": 4,
        "差分步数": 2,
        "限移mm": 0.6,
    }
    return g, f, v, spec


class FairTest(unittest.TestCase):
    def test_both_signs(self):
        a, f, b, c = sheet()
        start = a.copy()
        v, result = fair(a, f, b, f, c)
        new = (v - b)[:, 1]
        self.assertLess(max(abs(new)), 0.25)
        self.assertLess(result["试形"][0], result["原面"][0])
        np.testing.assert_array_equal(a, start)
        np.testing.assert_array_equal(a[:, [0, 2]], v[:, [0, 2]])
        outside = (abs(a[:, [0, 2]]) >= 14).any(1)
        np.testing.assert_array_equal(v[outside], a[outside])

    def test_pin_and_cap(self):
        a, f, b, c = sheet()
        ix = len(a) // 2 + 5
        v, info = fair(a, f, b, f, {**c, "保护点": [ix], "限移mm": 0.05})
        np.testing.assert_array_equal(v[ix], a[ix])
        self.assertLessEqual(info["最大位移mm"], 0.0500001)
        self.assertGreater(info["最大位移mm"], 0.0)

    def test_quadratic_and_axis(self):
        _a, f, b, c = sheet()
        for key, perm in [("正", [0, 1, 2]), ("俯", [0, 2, 1])]:
            q = b[:, perm]
            v, _ = fair(q, f, q, f, {**c, "视向": key})
            np.testing.assert_allclose(v, q, atol=1.0e-9)

    def test_no_crossing(self):
        a, f, b, c = sheet()
        both = np.vstack([a, a + [0, 1, 0]])
        faces = np.vstack([f, f + len(a)])
        with self.assertRaisesRegex(ValueError, "不相连"):
            fair(both, faces, b, f, c)
        with self.assertRaisesRegex(ValueError, "遮挡"):
            fair(
                np.vstack([a, a - [0, 12, 0]]),
                np.vstack((f, f[:120] + len(a), f[410:478] + len(a))),
                b,
                f,
                c,
            )
        with self.assertRaisesRegex(ValueError, "差分窗"):
            fair(a, f, b + [0, 50, 0], f, c)

    def test_missing_taps(self):
        a = np.zeros((20, 20, 1))
        a[6, 7, 0] = np.nan
        # The missing location falls strictly between two taps.
        self.assertTrue(np.isnan(next(iter(terms(a, 3, 3)))[6, 2, 0]))
        self.assertTrue(np.isnan(list(terms(a, 3, 3))[1][5, 2, 0]))

    def test_entry(self):
        a, f, b, c = sheet()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name, v in [("a", a), ("b", b)]:
                np.savez(base / (name + ".npz"), v=v, f=f)
            path = base / "cfg.json"
            path.write_text(json.dumps({**c, "当前": "a.npz", "参照": "b.npz"}))
            args = [
                "detail",
                "--surface",
                str(path),
                "--trial",
                "--output",
                str(base / "out"),
            ]
            ans, code = dispatch(args.copy(), main)
            self.assertEqual(code, 0)
            self.assertIn("试形摘要", ans)
            with np.load(base / "out/trial.npz") as result:
                np.testing.assert_array_equal(result["f"], f)
            with self.assertRaisesRegex(ValueError, "新目录"):
                dispatch(args.copy(), main)
