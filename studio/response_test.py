"""Numeric, scope, guard and replay tests without bpy or character input."""

import unittest

import numpy as np

from morpheion_agentkit.flow_grid import apply
from morpheion_agentkit.orn_mount import hinge
from morpheion_agentkit.response import Response, spring, tune
from morpheion_agentkit.response_case import example
from morpheion_agentkit.routes import canonical


def reference(x, h, z, n=240):
    y = x[0]
    v = 0.0
    results = [y]
    dt = h / n
    for a, b in zip(x[:-1], x[1:], strict=True):

        def step(t, y, v):
            return dt * v, dt * (a + t * (b - a) - y - 2 * z * v)

        for i in range(n):
            u, w = step(i / n, y, v)
            p, q = step((i + 0.5) / n, y + 0.5 * u, v + 0.5 * w)
            r, s = step((i + 0.5) / n, y + 0.5 * p, v + 0.5 * q)
            j, k = step((i + 1) / n, y + r, v + s)
            y += (u + 2 * p + 2 * r + j) / 6
            v += (w + 2 * q + 2 * s + k) / 6
        results.append(y)
    return results


class TestResponse(unittest.TestCase):
    def test_exact(self):
        x = [0.0, 0.87, 0.01, 0.31, 1.0, 0.41, 0.0, 0.0]
        for z in [0.0, 0.02, 0.8, 1.0 - 1e-10, 1.0, 1.0 + 1e-10, 1.21, 8.0]:
            with self.subTest(z=z):
                y = spring(x, 24, 4, z)
                np.testing.assert_allclose(y, reference(x, np.pi / 3, z), rtol=0, atol=1e-9)

    def test_zero_velocity(self):
        for z in [0, 0.4, 1.0, 2.0]:
            np.testing.assert_array_equal(spring([0.7] * 15, 24, 5, z), [0.7] * 15)

    def test_resample(self):
        x = [0.01, 0.3, 0.91, 0.0, 0.6, 0.15]
        y = np.interp(np.arange(21) / 4, np.arange(len(x)), x)
        for z in [0.0, 0.9, 1.0, 1.1, 5.0]:
            np.testing.assert_allclose(
                spring(x, 24, 9.0, z), spring(y, 96, 9.0, z)[::4], rtol=0, atol=2e-13
            )

    def test_numeric_extreme(self):
        x = np.linspace(0.0, 1.0, 1000)
        y = spring(x, 960, 0.01, 8)
        self.assertTrue(np.all(np.diff(y) > -1e-9) and 0 < y[-1] < 0.01)

    def test_unstable_inputs(self):
        for x, fps, hz, z in [
            ([], 24, 3.0, 1.0),
            ([0.1, float("nan")], 24, 3.0, 1.0),
            ([0, 1], 24, 13, 1.0),
            ([0, 1], 24, 3, -1),
            ([0, 1], 0, 3, 1.0),
            ([0, 1], 24, 0.0, 1.0),
        ]:
            with self.assertRaises(ValueError):
                spring(x, fps, hz, z)

    def test_gate(self):
        spec = example()
        spec.update(
            起帧=-3,
            信号=[0.0, 10.0, 20.0, 10.0, 0.0],
            响应=[dict(骨名="逆", 支点mm=[1, 2, 3], 门限=[20, 0], 延迟帧=0.5, 平移mm=[2, 3, 4])],
        )
        r = Response(spec)
        np.testing.assert_allclose(r.weights["逆"], [1, 0.84375, 0.15625, 0.15625, 0.84375])
        self.assertEqual(r.report["逆"]["峰帧"], -3)

    def test_pivots(self):
        doc = example()
        r = Response(doc)
        for cfg in doc["响应"]:
            k = cfg["骨名"]
            p = np.asarray(cfg["支点mm"])
            for m, w in zip(r.delta[k], r.weights[k], strict=True):
                a, b = cfg["旋转"]
                expect = hinge(p, a[0], a[1] * w) @ hinge(p, b[0], b[1] * w)
                expect[:3, 3] += np.asarray(cfg["平移mm"]) * w
                np.testing.assert_allclose(m, expect, atol=5.0e-11)
                np.testing.assert_allclose(apply(m, p) - p, np.asarray(cfg["平移mm"]) * w, atol=1.0e-11)
                self.assertAlmostEqual(np.linalg.det(m), 1.0, places=12)

    def test_clip_and_exit(self):
        r = Response(example())
        self.assertEqual(r.report["FKO_左片"]["限幅帧数"], 0)
        self.assertGreater(r.report["FKO_右片"]["限幅帧数"], 0)
        for k, w in r.weights.items():
            self.assertTrue(w.min() >= 0 and w.max() <= 1 and w[0] == w[-1] == 0)
            np.testing.assert_array_equal(r.delta[k][-1], np.eye(4))

    def test_step_limits(self):
        for key in ["单步移限mm", "单步角限度"]:
            spec = example()
            spec["响应"][0][key] = 0.003
            with self.assertRaisesRegex(ValueError, "帧.*超限"):
                Response(spec)

    def test_config(self):
        for key, bad in [
            ("倍数", 1),
            ("频率Hz", 0.0),
            ("频率Hz", True),
            ("支点mm", [0, 0]),
            ("门限", [2, 2]),
            ("门限", [90, 95]),
            ("骨名", "FKO_右片"),
            ("旋转", [[[0, 0, 0], 3]]),
            ("旋转", [[[0, 0, 1], 999]]),
            ("延迟帧", -1.0),
            ("收尾帧", 100),
        ]:
            data = example()
            data["响应"][0][key] = bad
            with self.subTest(field=key), self.assertRaises(ValueError):
                Response(data)

    def test_validate_signal(self):
        for key, bad in [
            ("响应", []),
            ("起帧", 0.25),
            ("信号", [0.0, float("inf")]),
            ("信号", [0.0]),
            ("帧率", False),
            ("名称", " "),
            ("未知", 0),
        ]:
            data = example()
            data[key] = bad
            with self.assertRaises(ValueError):
                Response(data)

    def test_tail(self):
        data = example()
        data["信号"][-1] = 30.0
        with self.assertRaisesRegex(ValueError, "末端"):
            Response(data)

    def test_tune(self):
        doc = example()
        raw = canonical(doc)
        b = tune(doc, 0.8, 1.0, 0.75)
        self.assertEqual(1.0, b["响应"][0]["延迟帧"])
        self.assertAlmostEqual(2.85, b["响应"][0]["频率Hz"])
        self.assertAlmostEqual(31.2, b["响应"][0]["旋转"][0][1])
        self.assertEqual(doc["信号"], b["信号"])
        self.assertEqual(canonical(doc), raw)
        self.assertEqual(doc, tune(doc))

    def test_replay(self):
        r = Response(example())
        self.assertEqual(r.summary(True), Response(example()).summary(True))
        self.assertNotEqual(r.digest, Response(tune(example(), delay=1)).digest)


def run():
    v = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestResponse)
    )
    if not v.wasSuccessful():
        raise ValueError("联动测试失败")
    return dict(联动测试=v.testsRun)
