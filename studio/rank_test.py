"""Portable inference, measured gating and immutable preview command."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from cli import main
from interface import dispatch
from figure_io import read, save
from storage import sha
from rank_geometry import Graph
from rank_infer import SHAPES, locality, propose_at, gate, vote, load_pack, evaluate


def grid(n=24):
    y, x = np.mgrid[-n : n + 1, -n : n + 1]
    v = np.c_[x.ravel(), y.ravel(), (0.5 * np.exp(-x * x - y * y)).ravel()]
    m = 2 * n + 1
    i = (np.arange(m - 1)[:, None] * m + np.arange(m - 1)).reshape(-1, 1)
    f = np.vstack([i + [0, 1, m], i + [1, m + 1, m]])
    return v, f, len(v) // 2


class Rank(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        v, f, i = grid()
        self.p = self.root / "p.npz"
        np.savez(self.p, v=v, f=f)
        self.spec = dict(
            名称="弧面", 中心点=[i], 部位="face", 限移=0.8, 数据=self.p.name, 摘要=sha(self.p)
        )

    def call(self, extra=None, *opts):
        recipe = self.root / "input.json"
        save(recipe, dict(任务=[self.spec], **(extra or {})))
        value, rc = dispatch(["preview", "--rank", str(recipe), str(self.root / "out"), *opts], main)
        self.assertEqual(rc, 0)
        return read(Path(value["结果"]))["任务"][0]["中心"][0]

    def test_help(self):
        self.assertIn("--rank", dispatch(["help", "preview"], main)[0]["用法"])
        self.assertIn("--rank", dispatch(["plan", "surface-rank"], main)[0]["建议"])

    def test_numeric(self):
        raw = sha(self.p)
        s = self.call()
        self.assertEqual(len(s["候选"]), 6)
        self.assertEqual(sha(self.p), raw)
        self.assertEqual(s["建议"], 0)
        self.assertNotIn("观感", s)
        with np.load(self.root / "out" / s["数据"]) as z:
            self.assertTrue((z["delta"][:, z["protected"]] == 0).all())
        self.assertRaises(ValueError, self.call)

    def test_goal(self):
        self.spec["法线目标"] = dict(原样上限度=180, 最小降幅=0.1, 邻圈余量度=0.5)
        self.assertEqual(self.call()["复验顺序"], [])
        g = dict(原样上限度=0.1, 最小降幅=0.2, 邻圈余量度=0.01)
        self.assertIn("邻圈退化", gate(np.array([2.0, 0.2, 0.3]), np.array([1.0, 0.5, 0.2]), g))

    def test_pin(self):
        self.spec["保护点"] = self.spec["中心点"]
        self.assertEqual(self.call()["复验顺序"], [])

    def test_rim(self):
        self.spec["中心点"] = [1]
        self.assertEqual(self.call()["状态"], "需专项复核")

    def test_tamper(self):
        self.spec["摘要"] = "0" * 64
        self.assertRaises(ValueError, self.call)
        self.assertFalse((self.root / "out").exists())

    def test_locality(self):
        v, f, i = grid(47)
        graph, ids = locality(v, f, [i])
        self.assertIsNotNone(ids)
        a = graph.crop(int(np.searchsorted(ids, i)))
        b = Graph(v, f).crop(i)
        np.testing.assert_array_equal(ids[a.ids], b.ids)
        np.testing.assert_array_equal(a.f, b.f)

    def test_external(self):
        v, f, i = grid()
        c = v[None].copy()
        c[:, 0, 0] += 1
        self.assertRaises(ValueError, propose_at, Graph(v, f), i, c)
        c = v[None].copy()
        c[:, i, 2] -= 0.15
        p, a, _ = propose_at(Graph(v, f), i, c)
        self.assertTrue(evaluate(p, a)[1][1])
        self.assertFalse(evaluate(p, a, 0.1)[1][1])

    def test_numeric_weights(self):
        payload = {
            r + "_" + s: np.full(shape, 1.0 if s == "std" else 0.0)
            for r in ["face", "cloth"]
            for s, shape in SHAPES.items()
        }
        file = self.root / "w.npz"
        np.savez(file, schema=[1], **payload)
        w = load_pack(file, sha(file))["face"]
        x = np.ones((3, 30))
        x[0] = 0
        w["0_weight"][:, 0, 0] = 1.0
        w["2_weight"][:, 0, 0] = 1.0
        w["4_weight"][:, 0, 0] = 1.0
        w["threshold"][:3] = 10
        self.assertEqual(vote(w, x, np.array([True, True, False]))[0], 0)
        w["threshold"][2] = 0
        self.assertEqual(vote(w, x, np.array([True, False, True]))[0], 2)
        self.assertRaises(ValueError, load_pack, file, "invalid")

    def test_invalid(self):
        self.assertRaises(ValueError, self.call, None, "--validate")
        self.assertRaises(ValueError, self.call, None, "--visual", "--numeric")
        self.assertRaises(ValueError, self.call, dict(预筛=False))
        self.assertRaises(ValueError, self.call, dict(权重="none"))

    def test_visual(self):
        row = self.call(None, "--visual")
        self.assertTrue((self.root / "out" / row["观感"]).is_file())


if __name__ == "__main__":
    unittest.main()
