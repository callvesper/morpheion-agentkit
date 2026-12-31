"""Independent bends, axial rotation, singularity, limits, protection and material reconstruction."""

import unittest

import numpy as np

from bend_cli import command
from morpheion_agentkit.bend import Bend, Frame, arc, exchange, fields, matrix, reverse
from morpheion_agentkit.bend_case import Case, example, turn
from morpheion_agentkit.bend_pack import Chain, compress, lengths, pack_indexed
from morpheion_agentkit.bend_probe import Window, faces_for, probe
from morpheion_agentkit.core import check


class Checks(unittest.TestCase):
    def test_quintic_blend_stays_in_unit_interval(self):
        from morpheion_agentkit.core import smootherstep
        for dtype in (np.float32, np.float64):
            t = np.linspace(.995, 1., 10001, dtype=dtype)
            w = smootherstep(t)
            self.assertTrue(np.all((w >= 0.) & (w <= 1.)))
            self.assertEqual(w[-1], 1.)
            p = np.column_stack([t, t, t])
            delta = arc(p, [0., 0., 0.], np.eye(4), turn(np.zeros(3), [1, 0, 0], 82), w)
            self.assertTrue(np.isfinite(delta).all())

    def test_indexed_corrections(self):
        # Reuse independent moving meshes, with sparse overlap and an empty pose.
        for kind in ("弯膝", "屈肘", "屈踝"):
            case = Case(example(kind))
            p, q, _, _, _ = case.sample(73)
            delta = np.asarray(q - p, dtype=np.float32)
            v = np.zeros_like(delta)
            v[::5] = delta[::5]
            v[1, 0] = np.float32(1e-22)
            w = np.arange(len(p), dtype=np.int32) % 7 == 0
            idx, cols = pack_indexed([dict(d=v), dict(d=v, mask=w), dict(d=v * 0)])
            self.assertEqual(idx.dtype, np.int32)
            self.assertEqual(cols["d"].dtype, np.float32)
            self.assertTrue((idx[2] == 0).all())
            np.testing.assert_array_equal(cols["mask"][idx[0]], False)
            np.testing.assert_array_equal(cols["mask"][idx[1]], w)
            for j in (0, 1):
                np.testing.assert_array_equal(cols["d"][idx[j]], v)
            cols["d"][idx[0, 1]] = 5
            np.testing.assert_array_equal(cols["d"][idx[1]], v)
            np.testing.assert_array_equal(cols["d"][0], 0)

    def test_indexed_invalid(self):
        x = np.ones(10, "f")
        for bad in (x[1:], x[:, None], x.astype(float), np.full(10, np.nan), x.astype(object)):
            self.assertRaises(ValueError, pack_indexed, [dict(d=x), dict(d=bad)])
        for bad in ([], [{}], [dict(d=x[:0])], [dict(d=x, b=x[:1])]):
            self.assertRaises(ValueError, pack_indexed, bad)
        idx, cols = pack_indexed([dict(d=x * 0)])
        self.assertEqual(len(cols["d"]), 1)
        self.assertFalse(idx.any())

    def test_examples(self):
        for name in ("弯膝", "屈肘", "屈踝"):
            report = Case(example(name)).study(detail=True)
            self.assertEqual(report["保护峰差mm"], 0.0)
            self.assertEqual(report["相对翻面总数"], 0)
            self.assertEqual(report["截面缺测数"], 0)
            self.assertEqual(report["分帧"][0]["最大移动mm"], 0.0)
            self.assertEqual(report["分帧"][-1]["最大移动mm"], 0.0)
            worst = report["受压最重"]
            a, b = worst["原姿"], worst["修正"]
            self.assertGreater(b["最短主伸缩"][0], a["最短主伸缩"][0])
            self.assertLess(abs(b["体积比"] - 1.0), abs(a["体积比"] - 1.0))
            for k in ("面积比", "厚度比"):
                self.assertLess(abs(b["中心截面"][k] - 1.0), abs(a["中心截面"][k] - 1.0))
            self.assertLessEqual(report["材料"]["形态数"], 6)

    def test_material(self):
        rng = np.random.default_rng(2025)
        raw = (rng.random((88, 6)) @ rng.standard_normal((6, 99))).reshape(88, 33, 3)
        layer = compress("复现", np.arange(33), raw, tolerance=0.0001, budget=6)
        self.assertLess(max(lengths(layer.at(i) - d).max() for i, d in enumerate(raw)), 1.0e-10)
        self.assertLessEqual(abs(layer.values).max(), 1.0)
        self.assertRaisesRegex(ValueError, "预算", compress, "不足", np.arange(33), raw, 0.0001, 4)

    def test_stationary(self):
        trial = Case(example())
        x = trial.bend
        rot = turn(trial.center, x.params["骨向"], 68.0)
        self.assertEqual(Frame(x.params, np.eye(4), rot).amount, 0.0)
        self.assertEqual(Frame(x.params, rot, rot).amount, 0.0)
        away = turn(trial.center, trial.axis, -64.0)
        self.assertEqual(Frame(x.params, np.eye(4), away).amount, 0.0)
        self.assertRaisesRegex(
            ValueError, "折返", Frame, x.params, np.eye(4), turn(trial.center, trial.axis, 175.0)
        )

    def test_rotation(self):
        c = Case(dict(example("屈肘"), 应变=dict(迭代=0)))
        q, t, _, a, b = c.sample(89.0)
        x = c.bend
        rot = turn(np.array([4.0, 1.0, -9.0]), np.array([0.0, 1.0, 0.0]), 112.0)
        rot[:3, 3] += [16.0, 3.0, -26.0]
        u = q @ rot[:3, :3].T + rot[:3, 3]
        moved = x.shift(u[x.ids], rot @ a, rot @ b)
        np.testing.assert_allclose(moved, (t - q)[x.ids] @ rot[:3, :3].T, atol=1.0e-10)

    def test_protection(self):
        raw = example()
        mid = len(raw["点mm"]) // 2
        raw["保护点"].append(mid)
        c = Case(raw)
        q, v, *_ = c.sample(92.0)
        self.assertTrue(np.array_equal(q[mid], v[mid]))
        raw["保护点"].append(mid)
        self.assertRaisesRegex(ValueError, "保护", Case, raw)

    def test_single_contact(self):
        c = Case(example())
        q, _, _, a, b = c.sample(90.0)
        with self.assertRaises(ValueError):
            probe(c.p, q, c.faces[c.p[c.faces[:, 0], 1] > 0], c.bend, a, b, [0.0])

    def test_strains(self):
        p = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [5.0, 7.0, 0.0]])
        tri = np.array([[0, 1, 2]])
        w = Window(p, tri)
        out = w.read(p * [-0.25, 1.75, 1.0], prior=p)
        self.assertAlmostEqual(out["最短主伸缩"][0], 0.25)
        self.assertAlmostEqual(out["最长主伸缩"][0], 1.75)
        self.assertEqual(out["相对原姿翻面数"], 1)
        self.assertRaisesRegex(ValueError, "退化", w.read, np.zeros_like(p))
        self.assertRaisesRegex(ValueError, "点号", faces_for, tri, 3, [0, 0])

    def test_principal_stretch_without_rigid_motion_noise(self):
        # Unequal lengths, oblique axes and a tilt. Invariant subtraction used
        # to report a rigid face as stretched by about 1e-8.
        p = np.array([[-3., -5., 1.], [-6., 2., 4.], [6., 0., -8.],
                      [1., 1., 5.], [6., -7., -8.], [5., -4., 5.]])
        f = np.arange(len(p)).reshape(-1, 3)
        for dtype in [np.float32, np.float64, int]:
            x = p.astype(dtype)
            w = Window(x, f)
            for gain in [1., 1.5]:
                y = gain * x[:, [2, 0, 1]] + [13., -6., 12.]
                for precise in [False, True]:
                    lo, hi, ratio, _ = w.values(y, precise=precise)
                    np.testing.assert_array_equal(hi, np.full(2, gain))
                    np.testing.assert_allclose(lo, gain, rtol=0, atol=1.e-14)
                    np.testing.assert_allclose(ratio, gain**2, rtol=0, atol=1.e-14)
                self.assertEqual(w.read(y)["超过一点五倍原面积mm2"], 0.)

    def test_tiny_shear_and_stretch_remain_visible(self):
        p = np.eye(3)
        p[2] = 0.
        w = Window(p, [[2, 0, 1]])
        for shear in [2.e-5, 2.e-8, 2.e-11]:
            q = 1.5 * p.copy()
            q[1, 0] += shear
            observed = w.values(q)
            self.assertGreater(observed[1][0], 1.5)
            self.assertLess(observed[0][0], 1.5)
            np.testing.assert_allclose([observed[1][0], observed[0][0]],
                                       np.linalg.svd(q[:2], compute_uv=False), atol=1.e-14, rtol=0.)
            self.assertGreater(w.read(q)["超过一点五倍原面积mm2"], 0.)

    def test_conditioned_material_frame_matches_svd(self):
        rng = np.random.default_rng(9861)
        p = rng.normal(size=(125, 3, 3))
        p[:, 2] = p[:, 1] + 0.0003 * (p[:, 2] - p[:, 1])
        f = np.arange(p.size//3).reshape(-1, 3)
        rest = p.reshape(-1, 3)
        w = Window(rest, f)
        x = (p[:, 1:] - p[:, :1]).transpose(0, 2, 1)
        mapped = rest * [.93, 1.12, .85]
        y = (mapped[f[:, 1:]] - mapped[f[:, :1]]).transpose(0, 2, 1)
        target = np.linalg.svd(y @ np.linalg.pinv(x), compute_uv=False)
        for mode in (False, True):
            lo, hi, *_ = w.values(mapped, precise=mode)
            np.testing.assert_allclose(np.column_stack((hi, lo)), target[:, :2], atol=2.e-9, rtol=0.)

    def test_membrane(self):
        from morpheion_agentkit.bend_membrane import Membrane

        trial = Case(example())
        p = trial.p
        ids = trial.bend.ids
        solver = Membrane(p, trial.f, ids, dict(下限=0.68, 上限=1.41, 迭代=14, 限移mm=0.8))
        bend = turn(trial.center, trial.axis, 93.0)
        self.assertTrue(np.array_equal(solver.solve(p @ bend[:3, :3].T), np.zeros((len(ids), 3))))
        q = trial.sample(101.0)[0]
        before = trial.window.read(q)
        fixed = np.zeros(len(ids))
        self.assertEqual(abs(solver.solve(q, activation=fixed)).max(), 0.0)
        d = solver.solve(q)
        self.assertLessEqual(lengths(d).max(), 0.8000001)
        q[ids] += d
        self.assertGreater(trial.window.read(q)["最短主伸缩"][0], before["最短主伸缩"][0])

    def test_arc(self):
        p = np.array([[1.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
        a = np.eye(4)
        b = turn(np.zeros(3), np.array([0.0, 0.0, 1.0]), 90.0)
        exchange_vec, curve = exchange(p, [0.0, 0.0, 0.0], a, b, [0.0, 0.0, 0.0], [0.0, 0.5, 1.0])
        np.testing.assert_allclose(
            p + exchange_vec + curve,
            [[1.0, 0.0, 0.0], [np.sqrt(0.5), np.sqrt(0.5), 0.0], [0.0, 1.0, 0.0]],
            atol=1.0e-10,
        )
        self.assertRaisesRegex(
            ValueError, "交接权", arc, p, [0.0, 0.0, 0.0], a, b, np.array([0.0, 1.3, 0.0])
        )

    def test_projection(self):
        a = np.eye(3)
        b = np.diag([1.0, -1.0, -1.0])
        d = np.ones((1, 3))
        self.assertRaisesRegex(ValueError, "奇异", reverse, [a, b], [[0.5, 0.5]], d, 10.0)
        self.assertRaisesRegex(ValueError, "限移", reverse, [a], [[1.0]], d, 1.0)
        self.assertRaisesRegex(ValueError, "刚性", matrix, np.diag([1.0, 0.5, 1.0, 1.0]))
        self.assertRaisesRegex(ValueError, "刚性", matrix, np.diag([1.0, -1.0, 1.0, 1.0]))

    def test_invalid_fields(self):
        raw = example()
        p = raw["参数"]
        for cfg in (
            dict(p, 范围mm=[1.0, 0.0, 1.0]),
            dict(p, 骨向=[0.0, 0.0, 0.0]),
            dict(p, 外弧=True),
            dict(p, 横向窗口mm=[0.0, 1.0, 1.0]),
            dict(p, 限移mm=float("inf")),
            dict(p, 未知=1),
        ):
            self.assertRaises(ValueError, fields, cfg)
        c = Case(raw)
        self.assertRaisesRegex(ValueError, "自由点", Bend, c.p, [1, 2], p, influence=[0.0, 0.0])
        self.assertRaisesRegex(
            ValueError, "位移|限移", Case(dict(raw, 参数=dict(p, 限移mm=0.01))).sample, 78.0
        )
        move = np.eye(4)
        move[0, 3] = 1.0
        self.assertRaisesRegex(ValueError, "转心", Frame, fields(p), np.eye(4), move)

    def test_overlapping_fields(self):
        c = Case(example())
        x = c.bend
        y = Bend(c.p, x.ids, dict(c.spec["参数"], 近端保留=0.3, 横向窗口mm=[-32.0, 32.0, 10.0]))
        both = Chain([(x, "近", "远"), (y, "近", "远")], ["近", "远"], np.column_stack([1.0 - c.w, c.w]))
        q, _, _, a, b = c.sample(67.0)
        t = {"近": a, "远": b}
        d, local, _ = both.solve(q, t)
        np.testing.assert_allclose(both.skin.move(t, local), d, atol=0.000001)
        with self.assertRaisesRegex(ValueError, "多关节"):
            both.solve(q, t, limit=0.01)


def run():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    result = unittest.TestResult()
    suite.run(result)
    check(result.wasSuccessful(), str(result.errors + result.failures))
    return dict(关节自测项=result.testsRun)


def verify():
    records = {}
    for name in ("弯膝", "屈肘", "屈踝"):
        out, code = command(["--示例", name, "--工程"])
        other, again = command([out["配方"], "--工程"])
        check(
            not code
            and not again
            and other["复用"]
            and out["冷开"] == other["冷开"]
            and out["材料"]["形态数"] == out["冷开"]["形态数"],
            "关节输入重放不符",
        )
        sample = out["受压最重"]
        records[name] = dict(
            工程=out["工程"],
            冷开=out["冷开"],
            最短主伸缩=[sample[k]["最短主伸缩"][0] for k in ("原姿", "修正")],
            中心厚度比=[sample[k]["中心截面"]["厚度比"] for k in ("原姿", "修正")],
            体积比=[sample[k]["体积比"] for k in ("原姿", "修正")],
        )
    return dict(试片=records, 复用一致=True)


def desktop():
    from adaptive_desktop import run as start

    return start(review=("关节", example(), ("受压", "补形", "还原", "双关节")))
