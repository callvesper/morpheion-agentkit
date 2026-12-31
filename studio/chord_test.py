"""Conformance checks for broad hollows, short openings, controls and reversibility."""

from morpheion_core import json_io as json
import tempfile
import unittest
from pathlib import Path

import chord_cli as cli
import numpy as np
from cli import main
from morpheion_core import chord
from morpheion_core.landform import inspect
from morpheion_core.projection import rays
from interface import dispatch
from precision_test import specimen


class TestChord(unittest.TestCase):
    def test_integer_source_and_sequence_centers(self):
        p = np.array([[0, 0, 1], [4, 0, 0], [0, 4, 0], [-4, 0, 0], [0, -4, 0]])
        f = [[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 1]]
        raw = p.copy()
        # On this pyramid z = 1 - (abs(x) + abs(y)) / 4, so the
        # 45-degree chord has sqrt(2) times the axial sag.
        expected = np.array([[0.25, 0.5], [np.sqrt(2) / 4, np.sqrt(2) / 2]])
        for points in (p, p.astype(np.float32), p.tolist()):
            for station in ([[0, 0]], ((0.0, 0.0),), np.zeros((1, 2))):
                result = chord.measure(points, f, station, [0, 45], [1, 2], [-1, 2])
                np.testing.assert_allclose(result[0], expected, atol=1e-12, rtol=0)
        np.testing.assert_array_equal(p, raw)
        for invalid in ([], [0], [2, 1], [1, np.nan]):
            with self.assertRaises(ValueError):
                chord.measure(p, f, [[0, 0]], [0], invalid, [-1, 2])

    def test_dent_on_curved_sheet(self):
        # A cylinder has a nonzero chord height without any damage. Compare
        # translated cylinders, then recover the injected 0.48 mm hollow.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            cfg = cli.example(p)
            with np.load(p / "sample.npz") as mesh:
                base, f = mesh["v"], mesh["f"]
            x, _, z = base.T
            base[:, 1] = 40 - np.sqrt(40**2 - x * x)
            for i in range(3):
                np.savez(p / f"r{i}.npz", v=base + [0, 0.15 * (i + 1), 0], f=f)
            np.savez(p / "sample.npz", v=base, f=f)
            cfg["余量格"] = 0.001
            pristine, _ = cli.solve(cfg, p)
            self.assertEqual(pristine["原面"]["持续偏凸"], 0)
            self.assertEqual(pristine["原面"]["持续偏凹"], 0)
            dent = base.copy()
            dent[:, 1] += (
                0.48
                * np.maximum(0, 1 - (x / 18) ** 2) ** 3
                * np.maximum(0, 1 - (z / 18) ** 2) ** 3
            )
            np.savez(p / "sample.npz", v=dent, f=f)
            result, preset = cli.solve(cfg, p, True)
            self.assertGreater(result["原面"]["持续偏凹"], 0)
            self.assertEqual(result["试补"]["持续偏凹"], 0)
            np.testing.assert_allclose(preset["v"], base, atol=1e-7)

    def test_smooth_quadratic_is_still_a_hollow(self):
        raw = specimen("平顺")
        x, y, z = raw["v"].T
        z[:] = 0.1 * x - 0.2 * y + 0.6 * ((x * x + y * y) / 64 - 1)
        old = inspect(raw, [3280], 8, scales=[3, 6, 8])
        self.assertEqual(old["主特征"], "平顺")
        p = raw["v"] @ chord.frame("俯").T
        result = chord.measure(
            p, raw["f"], np.zeros((1, 2)), [0, 45, 90, 135], [3, 6, 8], [-10, 10]
        )
        np.testing.assert_allclose(result[0, [0, 2], -1], 0.6, atol=1e-8)
        self.assertTrue((abs(result[0, :, -1] - 0.6) < 0.003).all())
        # A diagonal's endpoints should agree with an independent projection.
        uv = np.array([[0.0, 0.0], [1.0, 1.0], [-1.0, -1.0]])
        h = rays(raw["v"], raw["f"], "Z", uv)
        measured = chord.measure(
            p, raw["f"], np.zeros((1, 2)), [45], [np.sqrt(2)], [-10, 10]
        )
        self.assertAlmostEqual(
            float(measured.item()), float((h[1] + h[2]) * 0.5 - h[0])
        )

    def test_ridge_and_tilt(self):
        raw = specimen("平顺", 41)
        p = raw["v"] @ chord.frame("俯").T
        x, y, z = p.T
        z[:] = 0.7 * x - 0.3 * y + 1.4
        args = (
            raw["f"],
            np.array([[0.02, 0.1]]),
            [0, 18, 45, 135],
            [3, 6, 12, 16],
            [-30, 30],
        )
        np.testing.assert_allclose(chord.measure(p, *args), 0.0, atol=1.0e-10)
        z += 0.01 * (x * x + y * y)
        self.assertTrue((chord.measure(p, *args) < 0).all())

    def test_subpixel_gap_overlap_and_occlusion(self):
        def sheet(a, b, depth):
            return [[a, -1, depth], [b, -1, depth], [a, 1, depth], [b, 1, depth]]

        part = np.array([[0, 1, 2], [1, 3, 2]])
        f = np.vstack((part, part + 4))

        def measure(p):
            return chord.measure(
                np.array(p, float), f, np.zeros((1, 2)), [0], [1, 3], [-2, 2]
            ).ravel()

        for other in [
            sheet(-4, 1.23, 0) + sheet(1.231, 4, 0),
            sheet(-4, 4, 0) + sheet(1.23, 1.231, 0.2),
            sheet(-4, 4, 0) + sheet(1.23, 1.231, -4),
        ]:
            a, b = measure(other)
            self.assertAlmostEqual(a, 0)
            self.assertTrue(np.isnan(b))
        np.testing.assert_allclose(measure(sheet(-4, 4, 0) + sheet(-4, 4, 3)), 0.0)

    def test_grid_edges_and_full_span_validity(self):
        y, x = np.mgrid[-10:11, -10:11]
        d = 2 - 0.01 * x * x - 0.02 * y * y
        for angle, expected in [(0, 0.16), (45, 0.48), (90, 0.32), (135, 0.48)]:
            o = list(chord.grid(d, [2, 4, 25], angle))
            self.assertAlmostEqual(o[1][10, 10], expected)
            self.assertTrue(np.isnan(o[2]).all())
        d[10, 12] = np.nan
        u, w = list(chord.grid(np.stack([d, d]), [1, 4], 0))
        self.assertTrue(np.isnan(w[:, 10, 10]).all())
        self.assertTrue(np.isfinite(u[:, 10, 10]).all())
        self.assertTrue(np.isnan(w[:, 0, 0]).all())
        with self.assertRaises(ValueError):
            list(chord.grid(d, [2, 1], 0))

    def test_group_weight_and_missing_break_runs(self):
        g = cli.groups(
            np.array([[[[0.0, np.nan]]], [[[2.0, np.nan]]], [[[6.0, 3.0]]]]),
            ["a", "a", "b"],
        )
        np.testing.assert_allclose(g[:, 0, 0], [[1, np.nan], [6, 3]], equal_nan=True)
        a = np.array([[[1.0, np.nan, 1.0, 1.0]]])
        ref = np.zeros((3, 1, 1, 4))
        ref[0, 0, 0, 3] = np.nan
        self.assertFalse(cli.summary(a, ref, 3, 0)[5].any())
        self.assertTrue(cli.summary(a, ref, 2, 0)[5].all())

    def test_trial_via_ascii_command(self):
        with tempfile.TemporaryDirectory() as t:
            dest = Path(t) / "new"
            args = [
                "detail",
                "--chord",
                "--example",
                "--output",
                str(dest),
                "--trial",
                "--verbose",
            ]
            answer, code = dispatch(args.copy(), main)
            self.assertEqual(code, 0)
            self.assertLess(answer["补偿"]["后误差格"], answer["补偿"]["前误差格"])
            self.assertLessEqual(answer["补偿"]["最大位移mm"], 0.7 + 1e-9)
            trial = dict(np.load(dest / "trial.npz"))
            trial["v"][trial["ids"]] = trial["base"]
            self.assertTrue(
                np.array_equal(trial["v"], np.load(dest / "sample.npz")["v"])
            )
            self.assertTrue(
                np.array_equal(trial["f"], np.load(dest / "sample.npz")["f"])
            )
            self.assertEqual(
                len(json.loads((dest / "target.json").read_text())["点对mm"]),
                len(trial["ids"]),
            )
            with self.assertRaises(ValueError):
                dispatch(args, main)

    def test_rigid_scale_locks_and_validation(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            cfg = cli.example(p)
            a, _ = cli.solve(cfg, p)
            original = np.load(p / "sample.npz")
            np.savez(p / "scaled.npz", v=original["v"] * 2, f=original["f"])
            cfg["当前"].update(数据="scaled.npz", 每格mm=2.0)
            cfg["试补"]["保护点"] = [1200 + 16]
            r, d = cli.solve(cfg, p, True)
            self.assertNotIn(1216, d["ids"])
            for h, k in zip(a["原面"]["读数"], r["原面"]["读数"]):
                self.assertEqual(h["弦高格"], k["弦高格"])
            for cfg2 in [
                dict(cfg, 半跨格=[3, 3]),
                dict(cfg, 方向度=[-1]),
                dict(cfg, 测站=[[9, 0, 0]]),
                dict(cfg, 当前=dict(cfg["当前"], 数据摘要="invalid")),
                dict(cfg, 试补=dict(cfg["试补"], 限移mm=-1)),
                dict(cfg, 参照=[]),
                dict(cfg, 参照=[cfg["当前"]]),
            ]:
                with self.assertRaises(ValueError):
                    cli.solve(cfg2, p, True)

    def test_scan_requires_two_usable_scales(self):
        y, x = np.mgrid[-14:15, -14:15]
        d = -(x * x + y * y) * 0.01
        base = np.zeros_like(d)
        refs = np.stack([base, base, base, d * 0.1])
        score, span = chord.scan(d, refs, [3, 6, 8], 90, 3, 0.01)
        self.assertAlmostEqual(score[0, 14, 14], 0.36 - 0.36 * 0.07 - 0.01)
        self.assertEqual(span[0, 14, 14], 8)
        self.assertEqual(score[1, 14, 14], 0)
        d[10, 14] = np.nan
        score, span = chord.scan(d, refs, [3, 6, 8], 90, 3, 0.01)
        self.assertTrue(np.isnan(score[:, 14, 14]).all())
        self.assertEqual(span[0, 14, 14], -1)

    def test_guard_reduces_solution(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            cfg = cli.example(p)
            q = np.load(p / "sample.npz")
            v, f = q["v"], q["f"]

            def sample(a):
                return chord.measure(
                    a, f, np.array([[0, 0], [6, 0]]), [90], [8], [-12, 12]
                )

            u = v @ chord.frame("正").T
            y = sample(u)
            brush = chord.fields(u, f, [[0, 0, 18, 18, 18]], [], [-12, 12])
            guard = y - 1.0
            guard[1] = y[1] - 0.02
            _, after, info = chord.fit(
                u, f, brush, sample, y, [(0, 0, 0, 0.0)], 0.7, [], (guard, y + 1.0)
            )
            self.assertEqual(info["邻区限制下标"], [1, 0, 0])
            self.assertLess(after[0].item(), y[0].item())
            self.assertGreaterEqual(after[1].item(), guard[1].item())
            cfg["试补"]["目标"] = [[0, 90, 8, 100]]
            result, _ = cli.solve(cfg, p, True)
            self.assertEqual(result["补偿"]["最大位移mm"], 0.0)

    def test_no_through_brush(self):
        p = np.array(
            [[0, 0, 0], [2, 0, 0], [0, 2, 0], [4, 0, 0], [6, 0, 0], [4, 2, 0]], float
        )
        f = np.array([[0, 1, 2], [3, 4, 5]])
        with self.assertRaisesRegex(ValueError, "不连通"):
            chord.fields(p, f, [[2, 1, 9, 9, 9]], [], [-2, 2])
        q = np.vstack((p[:3], p[:3] + [0, 0, 2]))
        with self.assertRaisesRegex(ValueError, "后层"):
            chord.fields(q, f, [[1, 1, 5, 5, 5]], [], [1, 3])

    def test_joint_targets_and_incompatible_faces(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            cfg = cli.example(p)
            (p / "trial.json").write_text(json.dumps(cfg))
            del cfg["试补"]
            (p / "still.json").write_text(json.dumps(cfg))
            (p / "poses.json").write_text(
                json.dumps(dict(逐姿={"A": "trial.json", "B": "still.json"}))
            )
            out = p / "out"
            report, _ = dispatch(
                [
                    "detail",
                    "--chord",
                    "--motion",
                    str(p / "poses.json"),
                    "--trial",
                    "--output",
                    str(out),
                ],
                main,
            )
            self.assertTrue(report["逐姿"]["A"]["采用"])
            self.assertFalse(report["逐姿"]["B"]["采用"])
            before, after = [
                np.array(row["点对mm"])
                for row in json.loads((out / "target.json").read_text())[
                    "逐姿"
                ].values()
            ]
            self.assertTrue(np.array_equal(before[:, 0], after[:, 0]))
            self.assertTrue(np.array_equal(after[:, 1:4], after[:, 4:]))
            a = np.load(p / "sample.npz")
            np.savez(p / "wrong.npz", v=a["v"], f=a["f"][::-1])
            cfg["当前"]["数据"] = "wrong.npz"
            (p / "still.json").write_text(json.dumps(cfg))
            with self.assertRaisesRegex(ValueError, "三角面"):
                cli.multiframe(p / "poses.json", p / "bad")
            self.assertFalse((p / "bad").exists())


if __name__ == "__main__":
    unittest.main()
