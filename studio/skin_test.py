"""Real rest axes, nonnegative fits, support conservation and binding failures."""

from copy import deepcopy
import unittest
import numpy as np

from morpheion_agentkit.follow_mesh import supports
from morpheion_agentkit.skinfield import Binding, pack, unpack, simplex, migrate, refit, solve_original
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.stencil import Stencil, Transfer
from skin_accept import demo, inverse_demo


class BoneTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d, cls.spec = demo()

    def bind(self, **replace):
        return Binding(self.d.source, self.d.program, dict(self.spec, **replace))

    def test_ranges(self):
        rng = np.random.default_rng(21)
        for n in (1, 2, 13, 121, 500):
            a = rng.integers(0, 11, size=n) / 10.0
            a[-1] = 1.0
            np.testing.assert_array_equal(unpack(pack(a), n), a)
        for bad in (
            [],
            [[0, 1, 1.2]],
            [[1, 1], [1, 1]],
            [[2, 1], [0, 1]],
            [[1, 0]],
            [[1, 2, 0.5], [1, 0.2]],
            [[2, 20, 0.3]],
            [[0.0, 0.7]],
            [[1, np.inf]],
        ):
            with self.assertRaises(ValueError):
                unpack(bad, 7)

    def test_binding(self):
        orig = self.bind()
        self.assertEqual(orig.encode(self.d.source, orig.w), self.spec)
        for bad in (
            dict(来源=stamp(self.d.after)),
            dict(保护=[-1]),
            dict(每点上限=1),
            dict(余量骨="没有"),
            dict(权重={"根": [[0, 0.9]]}),
            dict(权重={"摆动": [[0, 0.2], [0, 0.8]]}),
            dict(部件="没有"),
            dict(试姿=[dict(名称="静止", 旋转度={})]),
            dict(试姿=[dict(名称="跳", 旋转度={"未知": [1, 0, 0]})]),
        ):
            with self.assertRaises(ValueError):
                self.bind(**bad)
        bones = self.spec["骨骼"]
        for bad in (bones[::-1], [bones[0], bones[0]], [dict(bones[0], 尾mm=bones[0]["头mm"])], []):
            with self.assertRaises(ValueError):
                self.bind(骨骼=bad)
        with self.assertRaises(ValueError):
            self.bind(骨骼=bones + [dict(bones[1], 名称="另")], 权重={"另": [[1, 0.7]], "摆动": [[1, 0.4]]})

    def test_motion(self):
        model = self.bind()
        p = self.d.original.p
        np.testing.assert_array_equal(model.deform(p, {}), p)
        rot = {"根": [0.0, 0.0, 90.0]}
        q = model.deform(p, rot)
        center = np.array(self.spec["骨骼"][0]["头mm"])
        np.testing.assert_allclose((q - center)[:, 0], -(p - center)[:, 1], atol=1.0e-12)
        np.testing.assert_allclose((q - center)[:, 1], (p - center)[:, 0], atol=1.0e-12)
        self.assertGreater(np.linalg.norm(model.positions(p, "全开") - p), 0.01)

    def test_pose_scope(self):
        binding = self.bind()
        naive, updated, report = migrate(self.d, binding, True)
        np.testing.assert_array_equal(updated.w[: binding.count], binding.w)
        self.assertFalse(((updated.w > 0) & (naive.w == 0.0)).any())
        self.assertEqual(report["参与拟合档"], ["校准摆动"])
        self.assertEqual(report["不参与拟合档"], ["反向", "复合"])
        cases = deepcopy(self.spec["试姿"])
        cases[1]["旋转度"]["摆动"] = [80.0, 71.0, 37.0]
        fitted = migrate(self.d, self.bind(试姿=cases), True)[1]
        np.testing.assert_array_equal(fitted.w, updated.w)
        for cases in ([cases[0]], cases[1:]):
            with self.assertRaises(ValueError):
                migrate(self.d, self.bind(试姿=cases), True)

    def test_simplex(self):
        rng = np.random.default_rng(12)
        for count in (2, 3, 4, 5, 8):
            for _ in range(9):
                A = rng.normal(size=(15, count))
                ref = rng.normal(size=15)
                prior = rng.dirichlet(np.ones(count))
                q = simplex(A, ref, prior)
                self.assertTrue(np.all(q >= 0))
                self.assertAlmostEqual(q.sum(), 1.0)
                self.assertLessEqual(np.linalg.norm(A @ q - ref), np.linalg.norm(A @ prior - ref) + 1.0e-10)
                # Directional derivative toward every extreme point of the simplex.
                gradient = A.T @ (A @ q - ref)
                self.assertLess(float(gradient @ q - gradient.min()), 1.0e-8)

    def test_material_prefix(self):
        obj = Transfer(3)
        obj.append(Stencil(3, 4, {3: {0: 0.2, 1: 0.8}}))
        obj.append(Stencil(4, 5, {4: {3: 0.3, 2: 0.7}}))
        ids, weights = supports(obj)
        P = np.arange(9, dtype=float).reshape(-1, 3)
        np.testing.assert_allclose((weights[:, :, None] * P[ids]).sum(1), obj.apply(P)[3:])
        obj.append(Stencil(5, 6, {1: {1: 0.5, 2: 0.5}, 5: {0: 0.75, 3: 0.25}}))
        with self.assertRaises(ValueError):
            supports(obj)

    def test_no_drop(self):
        model = self.bind(每点上限=1, 权重={"摆动": [[221, 1.0]]})
        with self.assertRaisesRegex(ValueError, "骨数超限"):
            migrate(self.d, model, False)

    def test_inverse_original(self):
        from morpheion_agentkit.cage import direct
        from morpheion_agentkit.function_mesh import unpack as mesh

        doc, ctrl, prior, task = inverse_demo()
        saved = deepcopy(prior)
        _, rest, table = mesh(doc["部件"][0]["形体"]["函数面"])
        faces = [r[1 : 1 + int(r[0])] for r in table]
        cases = task["目标面"]["逐姿"]
        truth = self.bind()
        name, ref, rot, _ = truth.poses[2]
        cases[name] = dict(目标=direct(truth.deform(truth.positions(rest, ref), rot), faces))
        cases["复合"]["点对mm"].reverse()
        result, note = refit(doc, ctrl, prior, task)
        self.assertFalse(note["未过"])
        self.assertEqual(prior, saved)
        actual = Binding(doc, ctrl, result).w
        np.testing.assert_allclose(actual, truth.w, atol=1e-9, rtol=0)
        np.testing.assert_allclose(actual.sum(1), 1, atol=1e-12)
        self.assertTrue((actual >= 0).all())
        outside = np.setdiff1d(np.arange(len(actual)), task["点号"])
        np.testing.assert_array_equal(actual[outside], Binding(doc, ctrl, prior).w[outside])
        index = {tuple(rest[i]): i for i in task["点号"]}
        for (x, y, z), i in index.items():
            np.testing.assert_allclose(actual[i], actual[index[x, -y, z]], atol=1e-9, rtol=0)

    def test_inverse_reject(self):
        doc, ctrl, prior, task = inverse_demo()
        for key, reason in [("偏差上限", "权重偏差超限"), ("邻差上限", "邻点调整差超限")]:
            result, note = refit(doc, ctrl, prior, dict(task, **{key: 0.01}))
            self.assertIs(result, prior)
            self.assertIn(reason, note["未过"])
        fit = refit(doc, ctrl, prior, task)[1]
        held = task["目标面"]["逐姿"]["反向"]["点对mm"]
        held[0][-1] += 0.08
        result, note = refit(doc, ctrl, prior, task)
        self.assertIs(result, prior)
        self.assertEqual(note["未过"], ["留出超差"])
        self.assertEqual(note["最大权重调整"], fit["最大权重调整"])
        self.assertEqual(note["试调峰差mm"][0], fit["试调峰差mm"][0])

    def test_inverse_schema(self):
        doc, ctrl, prior, task = inverse_demo()
        for kw in (
            dict(点号=[220]),
            dict(点号=task["点号"][1:]),
            dict(可调骨=["根", "根"]),
            dict(绑定=""),
            dict(目标面=dict(task["目标面"], 阶段="蒙皮前")),
        ):
            with self.assertRaises(ValueError):
                refit(doc, ctrl, prior, dict(task, **kw))
        task["目标面"]["逐姿"]["复合"]["点对mm"].pop()
        with self.assertRaisesRegex(ValueError, "缺测"):
            refit(doc, ctrl, prior, task)

    def test_inverse_identifiability(self):
        w = np.array([[0.6, 0.2, 0.0, 0.2], [1.0, 0.0, 0.0, 0.0]])
        ids = np.array([0])
        frames = np.tile(np.eye(4), (2, 3, 1, 1))
        frames[:, 1, 0, 3] = [1.0, -1.0]
        frames[:, 2, 1, 3] = [1.0, 2.0]
        delta = np.array([[[0.1, 0.2, 0.0]], [[-0.1, 0.4, 0.0]]])

        def solve(limit=4):
            return solve_original(
                w,
                ids,
                [0, 1, 2],
                np.zeros_like(delta),
                frames,
                delta,
                [True, False],
                np.array([[0, 1]]),
                limit=limit,
                deviation=0.31,
                jump=0.31,
                tolerance=0.001,
            )

        trial, note = solve()
        self.assertFalse(note["未过"])
        np.testing.assert_allclose(trial, [[0.3, 0.3, 0.2]], atol=1e-9)
        self.assertIn("影响骨数超限", solve(3)[1]["未过"])
        frames[1] = frames[0]
        delta[1] = delta[0]
        self.assertEqual(solve()[1]["留出无响应点"], [0])
        frames[0, 2] = frames[0, 1]
        trial, note = solve()
        self.assertEqual(note["无法区分点"], [0])
        np.testing.assert_array_equal(trial, w[:1, :3])


class CompareTest(unittest.TestCase):
    def test_known_treatments(self):
        from morpheion_agentkit.skin_compare import compare, MODES
        from skin_accept import comparison_demo

        for i, mode in enumerate(MODES):
            args = comparison_demo(i & 1, i & 2)
            original = deepcopy(args)
            report, pair = compare(*args)
            self.assertEqual(args, original)
            self.assertEqual(report["推荐"], mode)
            row = report["方案"][mode]
            self.assertFalse(row["未过"])
            self.assertLess(row["留出峰差mm"], 1e-8)
            self.assertEqual(row["邻环峰移mm"] + row["保护峰移mm"] + row["静止峰移mm"], 0.0)
            self.assertEqual(row["新增键数"], i // 2)
            self.assertEqual(row["改动点数"], 30 if i else 0)
            if not i:
                self.assertEqual(pair, args[1:3])

    def test_held_targets_only_score(self):
        from morpheion_agentkit.skin_compare import compare
        from skin_accept import comparison_demo

        args = comparison_demo()
        saved = {}

        def observe(mode, ctrl, raw):
            saved[mode] = stamp(ctrl), stamp(raw)
            return dict(未过=[])

        report, _ = compare(*args, observe)
        expected = saved.copy()
        saved.clear()
        args[-1]["目标面"]["逐姿"]["复合"]["点对mm"][0][-1] += 0.1
        report, pair = compare(*args, observe)
        self.assertEqual(saved, expected)
        self.assertIsNone(pair)
        self.assertIsNone(report["推荐"])
        self.assertEqual(report["方案"]["调权后补形"]["未过"], ["留出超差"])

    def test_stage_guards(self):
        from morpheion_agentkit.skin_compare import compare
        from skin_accept import comparison_demo

        doc, ctrl, raw, task = comparison_demo()

        def run(**kw):
            return compare(doc, ctrl, raw, dict(task, **kw))

        for kw in [
            dict(调权档=["复合"]),
            dict(补形=dict(task["补形"], 姿势="复合")),
            dict(补形=dict(task["补形"], 点移mm=[])),
            dict(内褶=[220]),
        ]:
            with self.assertRaises(ValueError):
                run(**kw)
        for kw in [
            dict(偏差上限=0.001),
            dict(邻差上限=0.001),
            dict(补形=dict(task["补形"], 同用={})),
            dict(补形=dict(task["补形"], 限移mm=0.001)),
        ]:
            report, chosen = run(**kw)
            self.assertIsNone(chosen)
            self.assertTrue(report["方案"]["调权后补形"]["未过"])
        report, chosen = compare(doc, ctrl, raw, task, lambda *args: dict(未过=["实际自交"]))
        self.assertIsNone(chosen)
        self.assertTrue(all("实际求值未过" in r["未过"] for r in report["方案"].values()))
