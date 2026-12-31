"""Material-space fixtures for fine sculpting, diagnosis and counterexamples."""

import unittest

import numpy as np

from morpheion_agentkit.landform import inspect
from morpheion_agentkit.loft import build
from precision_accept import sample


def specimen(*args, **kwargs):
    return build(sample(*args, **kwargs)["部件"][0]["形体"])[0]


class TestLandform(unittest.TestCase):
    def test_features(self):
        for name in ("凹沟", "凸脊", "短折", "台阶", "波纹", "平顺", "圆柱"):
            with self.subTest(kind=name):
                m = specimen(name, 61, angle=42, skew=0.20)
                report = inspect(m, 1860, 8, cap=39)
                self.assertEqual(report["缺测"], 0)
                self.assertEqual(report["主特征"], "平顺" if name == "圆柱" else name)

    def test_move_vs_fill(self):
        raw = specimen("凹沟")
        gone = specimen("平顺")
        shifted = specimen("凹沟", offset=4)
        for m, warn in [(gone, False), (shifted, True), (raw, False)]:
            report = inspect(raw, 3280, 8, other=m["v"], cap=56)
            self.assertEqual(report["疑似转移"], warn)

    def test_open_rim(self):
        raw = specimen("平顺")
        result = inspect(raw, 81 + 40, 5, cap=16)
        self.assertGreater(result["缺测"], 0)
        self.assertTrue(all(r == [None] for r in result["中心分档"]))
        with self.assertRaises(ValueError):
            inspect(raw, 40, 5)

    def test_rotation(self):
        m = specimen("凸脊")
        a = inspect(m, 3280, 8, cap=12)
        rot = np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
        b = inspect(dict(m, v=m["v"] @ rot + [2.0, 8.0, 17.0]), 3280, 8, cap=12)
        self.assertEqual(b["主特征"], a["主特征"])
        for x, y in zip(a["中心分档"], b["中心分档"]):
            self.assertAlmostEqual(x[0]["残差mm"], y[0]["残差mm"], 6)

    def test_separate(self):
        m = specimen("圆柱", 61)
        p = m["v"]
        q = p.copy()
        q[:, 2] += 0.1 * np.sin(q[:, 0] * 3)
        n = len(p)
        both = dict(v=np.vstack((p, q)), f=np.vstack((m["f"], m["f"] + n)), e=np.vstack((m["e"], m["e"] + n)))
        a = inspect(both, 1860, 8, cap=31)
        self.assertEqual(a["主特征"], "平顺")
        self.assertTrue(all(s["现状"]["峰点"] < n for s in a["尺度"]))
        with self.assertRaises(ValueError):
            inspect(both, [1860, 1860 + n], 8)

    def test_fixed_stations(self):
        from precision_cli import command
        import json

        base, after = sample(), sample("平顺")
        ids = [3280, 3282, 3278, 3281]
        r, rc = command([json.dumps(after), "--对照", json.dumps(base),
                         "--点", json.dumps(ids), "--半径", "8"], True, True)
        self.assertEqual(rc, 0)
        self.assertTrue(r["固定测点"])
        self.assertEqual([row["点"] for row in r["逐点"]], ids)
        self.assertGreater(r["最远采样间距mm"], 0)
        for i, level in enumerate(r["尺度"]):
            pair = level["同点"]
            values = np.array([[p["残差mm"] for p in row["分档"][i]] for row in r["逐点"]])
            self.assertEqual(pair["前后中位数mm"], np.median(values, axis=0).tolist())
            self.assertEqual(pair["前后达阈点"], (values >= 0.01).sum(axis=0).tolist())
            self.assertEqual(pair["降至阈下点"], level["原面"]["达阈点"])
            self.assertEqual(pair["持续达阈点"], 0)
        self.assertGreater(r["尺度"][-1]["同点"]["降至阈下点"], 0)
        mesh = specimen()
        self.assertEqual(inspect(mesh, ids, 8, adapt=True)["抽样点"], len(ids))
        self.assertNotIn("固定测点", inspect(mesh, 3280, 8, cap=8))
        for bad in ([], [3280, 3280], [3280, 0], [3280, False], [3280, 1.5], [3280] * 513):
            with self.assertRaises(ValueError):
                inspect(mesh, bad, 8)

    def test_fixed_missing_is_not_a_repair(self):
        from morpheion_agentkit.landform import compare

        read = lambda v: None if v is None else dict(残差mm=v)
        values = [(0.02, None), (None, 0.03), (0.01, 0.01), (0.0, 0.01), (0.02, 0.0)]
        rows = [dict(点=i, 分档=[[read(a), read(b)]]) for i, (a, b) in enumerate(values)]
        pair = compare(rows, 0, np.zeros((5, 3)), 0.01, 4, fixed=True)
        self.assertEqual(pair["可比点"], 3)
        self.assertEqual(pair["前后达阈点"], [2, 2])
        for field in ("持续达阈点", "降至阈下点", "新增超限点"):
            self.assertEqual(pair[field], 1)
        self.assertEqual(compare(rows[:2], 0, None, 0.01, 4, fixed=True)["可比点"], 0)

    def test_invalid(self):
        raw = specimen()
        for opt in (dict(k=-1), dict(radius=0), dict(scales=[5.0, 2.0]), dict(threshold=False)):
            with self.assertRaises(ValueError):
                inspect(raw, **dict(dict(k=3280, radius=8), **opt))


class TestBlend(unittest.TestCase):
    def test_hermite(self):
        from morpheion_agentkit.jet import hermite

        # A fifth-degree polynomial must be reproduced, including curvature at each end.
        f = np.polynomial.Polynomial([0.4, -2.5, 0.7, 1.5, -0.7, 1.2])
        left, right = ([f.deriv(i)(u) for i in range(3)] for u in (0, 1))
        steps = np.linspace(0, 1, 100)
        np.testing.assert_allclose(hermite(left, right, steps), f(steps), atol=1e-12)

    def test_repair(self):
        from morpheion_agentkit.series import Stack

        for kind in ("凹沟", "凸脊", "台阶", "短折", "波纹"):
            m = specimen(kind, angle=23)
            stack = Stack(m)
            e = stack.stroke(dict(精修="顺接", 定位=3280, 半径=8, 保护=[3290]))
            before, after = (e["row"][key] for key in ("顺接前", "顺接后"))
            self.assertLess(after["内区均方根mm"], before["内区均方根mm"])
            self.assertTrue(np.array_equal(m["v"][3290], stack.mesh["v"][3290]))
            self.assertTrue(np.array_equal(Stack(m).apply([e["pen"]]).mesh["v"], stack.mesh["v"]))

    def test_joint(self):
        from series_cli import example
        from morpheion_agentkit.series import Stack

        m = build(example()[0]["部件"][0]["形体"])[0]

        def op(k):
            return dict(半径=10, 控点=[dict(定位=k, 位移=[0, 0, 0.17])])

        s = Stack(m).apply([op(840), op(847)])
        sequential = s.mesh["v"].copy()
        result = s.join()
        row = result["row"]
        self.assertLess(row["折角差度"], row["联解前折角差度"])
        self.assertGreater(row["原目标误差mm"], 0.02)
        self.assertEqual(row["最大目标误差mm"], 0)
        joint = s.mesh["v"].copy()
        self.assertTrue(np.array_equal(joint, Stack(m).apply([result["pen"]]).mesh["v"]))
        s.step()
        self.assertTrue(np.array_equal(sequential, s.mesh["v"]))
        s.step(True)
        self.assertTrue(np.array_equal(joint, s.mesh["v"]))
        with self.assertRaises(ValueError):
            s.join()
        conflict = Stack(m).apply([op(840), op(840)])
        saved = conflict.mesh["v"].copy()
        with self.assertRaisesRegex(ValueError, "冲突"):
            conflict.join()
        np.testing.assert_array_equal(saved, conflict.mesh["v"])

    def test_joint_rejected(self):
        from series_cli import example
        from morpheion_agentkit.series import Stack

        m = build(example()[0]["部件"][0]["形体"])[0]
        s = Stack(m).apply([dict(半径=10, 控点=[dict(定位=k, 位移=[0, 0, 0.17])]) for k in (840, 841)])
        with self.assertRaises(ValueError):
            s.join()


class TestMicro(unittest.TestCase):
    def test_directional_stroke(self):
        from morpheion_agentkit.series import Stack

        m = specimen("凹沟")
        p = m["v"].copy()
        op = dict(精修="抚平", 定位=3280, 半径=8, 强度=0.6, 保护=[3290])
        stack = Stack(m)
        entry = stack.stroke(dict(op, 横向=[1, 0, 0]))
        q = stack.mesh["v"].copy()
        along = Stack(m).apply([dict(op, 横向=[0, 1, 0])]).mesh["v"]
        self.assertGreater(q[3280, 2] - p[3280, 2], 1.5 * (along[3280, 2] - p[3280, 2]))
        np.testing.assert_array_equal(q[[0, 3290]], p[[0, 3290]])
        np.testing.assert_array_equal(Stack(m).apply([entry["pen"]]).mesh["v"], q)
        np.testing.assert_array_equal(
            Stack(m).apply([dict(op, 横向=[-2, 0, 0])]).mesh["v"], q
        )
        stack.step()
        np.testing.assert_array_equal(stack.mesh["v"], p)
        stack.step(True)
        np.testing.assert_array_equal(stack.mesh["v"], q)
        for bad in ([0, 0, 0], [0, 0, 1], [1, 2]):
            with self.assertRaises(ValueError):
                Stack(m).stroke(dict(op, 横向=bad))
        np.testing.assert_array_equal(m["v"], p)

    def test_directional_reference(self):
        from morpheion_agentkit.micro import directional_smooth

        # Equal material lengths. The moved centre must still see the original weights.
        ref = np.array(
            [[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0], [0, 0, 1]]
        )
        p = ref.copy()
        p[0, 0] = 0.3
        p[1, 2] = 1
        edges = np.array([[0, k] for k in range(1, 5)])
        mask = np.array([1, 0, 0, 0, 0, 0])
        q = directional_smooth(p, edges, mask, [1, 0, 0], reference=ref)
        target = np.array([0, 0, 1.22 / (2 * 1.22 + 2 * 0.22)])
        np.testing.assert_allclose(q[0], target + (p[0] - target) * 0.6**6)
        np.testing.assert_array_equal(q[1:], p[1:])
        equal = directional_smooth(p, edges, mask, None, steps=3, gain=.6)
        avg = p[1:5].mean(axis=0)
        np.testing.assert_allclose(equal[0], avg+(p[0]-avg)*.4**3)
        np.testing.assert_array_equal(equal[1:],p[1:])
        for invalid in (dict(steps=0),dict(steps=65),dict(gain=1.2),dict(reference=ref)):
            with self.assertRaises(ValueError):
                directional_smooth(p, edges, mask, None, **invalid)
        for bad in (np.ones(6), mask * 2, mask[:-1]):
            with self.assertRaises(ValueError):
                directional_smooth(p, edges, bad, [1, 0, 0])

    def test_filter_sign(self):
        from morpheion_agentkit.series import Stack

        for kind, mode, sign in (
            ("凹沟", "填沟", 1),
            ("凸脊", "削峰", -1),
            ("凸脊", "锐化", 1),
            ("波纹", "抚平", -1),
        ):
            mesh = specimen(kind, angle=23)
            op = dict(精修=mode, 定位=3280, 半径=8, 强度=0.65)
            s = Stack(mesh).apply([op])
            self.assertGreater(sign * (s.mesh["v"][3280, 2] - mesh["v"][3280, 2]), 0.0)
            if mode in ("填沟", "削峰"):
                self.assertGreaterEqual(np.min(sign * (s.mesh["v"][:, 2] - mesh["v"][:, 2])), 0.0)
                with self.assertRaises(ValueError):
                    Stack(mesh).stroke(dict(op, 精修="填沟" if sign < 0 else "削峰"))

    def test_volume(self):
        from morpheion_agentkit.series import Stack

        m = specimen("凹沟")
        for desired in (-0.6, 0.6):
            req = dict(精修="体量补偿", 定位=3280, 半径=8, 补量mm3=desired)
            row = Stack(m).stroke(req)["row"]
            self.assertAlmostEqual(row["净扫量mm3"], desired, 7)
            with self.assertRaises(ValueError):
                Stack(m).stroke(dict(req, 限移=0.0001))
        e = Stack(m).stroke(dict(精修="填沟", 定位=3280, 半径=8, 保持体量=True))
        self.assertLess(abs(e["row"]["净扫量mm3"]), 1e-7)
        self.assertGreater(e["row"]["绝对扫量mm3"], 0.1)

    def test_tangent(self):
        from morpheion_agentkit.series import Stack
        from morpheion_agentkit.detail import material_normals

        m = specimen("平顺")
        m["v"][3280, 0] += 0.09
        normal = material_normals(m["v"], m["f"])
        for kind in ("捏合", "松弛"):
            op = dict(精修=kind, 定位=3280, 半径=8, 强度=0.6)
            if kind == "捏合":
                op["横向"] = [1.0, 0.0, 0.0]
            s = Stack(m).apply([op])
            move = s.mesh["v"] - m["v"]
            self.assertLess(abs((move * normal).sum(1)).max(), 1e-8)
            if kind == "松弛":
                self.assertLess(s.mesh["v"][3280, 0], 0.09)
            else:
                self.assertLess(s.mesh["v"][3284, 0] - s.mesh["v"][3276, 0], 4.0)


class TestFollowup(unittest.TestCase):
    def test_projection(self):
        from morpheion_agentkit.stroke_check import outline
        from morpheion_agentkit.region import silhouette

        rand = np.random.default_rng(101)
        p = rand.normal(size=(9001, 3))
        for length in (0, 500, 9001):
            q = p.copy()
            q[:length, 2] -= 0.8
            self.assertAlmostEqual(outline(p, q, (q != p).any(1)), silhouette(p, q), 10)

    def test_hinge_transfer(self):
        from morpheion_agentkit.stroke_check import geometry

        m = specimen("凹沟")
        q = specimen("凹沟", offset=4)["v"]
        result = geometry(m["v"], q, m["f"], np.arange(len(q)), 8)
        self.assertTrue(result["疑似转移"])
        self.assertIn("疑似挪折", result["提示"])

    def test_history(self):
        from series_cli import example
        from morpheion_agentkit.series import Stack

        m = build(example()[0]["部件"][0]["形体"])[0]
        ops = [dict(半径=10, 控点=[dict(定位=k, 位移=[0, 0, 0.17])]) for k in (840, 847)]
        s = Stack(m).apply(ops)
        report = s.past[-1]["row"]["复查"]
        self.assertGreater(report["前笔目标偏差mm"], 0.02)
        self.assertIn("前笔目标偏移", report["提示"])
        self.assertGreater(report["邻区"]["内边数"], 0)
        last = s.join()
        self.assertIn("联解调整", last["row"])
        replay = Stack(m).stroke(last["pen"])
        self.assertEqual(replay["row"]["复查"], last["row"]["复查"])
        final = s.mesh["v"].copy()
        s.seek(0)
        np.testing.assert_array_equal(m["v"], s.mesh["v"])
        s.seek(3)
        np.testing.assert_array_equal(s.mesh["v"], final)
        s.seek(1)
        s.stroke(ops[1])
        self.assertFalse(s.future)
        with self.assertRaises(ValueError):
            s.seek(3)
        self.assertEqual(len(s.past), 2)

    def test_constraints(self):
        from morpheion_agentkit.series import Stack
        from copy import deepcopy

        m = specimen()
        s = Stack(m)
        op = dict(精修="顺接", 定位=3280, 半径=8, 保持体量=True)
        r = s.stroke(op)
        self.assertAlmostEqual(r["row"]["复查"]["净扫量mm3"], 0.0, 7)
        forged = deepcopy(r["pen"])
        forged["精修笔"]["请求"]["保持体量"] = False
        with self.assertRaisesRegex(ValueError, "摘要"):
            Stack(m).stroke(forged)
        s.stroke(dict(op, 定位=3281))
        with self.assertRaisesRegex(ValueError, "体量"):
            s.join()
        s.mesh["v"][r["ids"][0]] += 1
        with self.assertRaises(ValueError):
            s.seek(0)
        self.assertEqual(len(s.past), 2)

    def test_control_missing(self):
        from series_cli import command

        with self.assertRaisesRegex(ValueError, "控制"):
            command(["--示例", "--扫段", "4"], False, True)
        with self.assertRaisesRegex(ValueError, "重复"):
            command(["--示例", "--回装", "--回装"], False, True)


class TestTransitions(unittest.TestCase):
    def test_bend(self):
        from morpheion_agentkit.transitions import bend

        # Independent tube. Check the rigid ends, section radius and tangent.
        along = np.linspace(-15.0, 15.0, 121)
        a = np.arange(16) * np.pi / 8
        p = np.stack(np.broadcast_arrays(along[:, None], 2 * np.cos(a), 2 * np.sin(a)), axis=2)

        def run(angle):
            return bend(
                p.reshape(-1, 3), [0.0, 0.0, 0.0], [0.0, 0.0, 1.0], [1.0, 0.0, 0.0], 20.0, angle
            ).reshape(p.shape)

        np.testing.assert_array_equal(run(0.0), p)
        q = run(60.0)
        np.testing.assert_array_equal(q[along <= -10.0], p[along <= -10.0])
        rot = np.array([[0.5, -np.sqrt(0.75), 0.0], [np.sqrt(0.75), 0.5, 0.0], [0.0, 0.0, 1.0]])
        np.testing.assert_allclose(q[along >= 10.0], p[along >= 10.0] @ rot.T, atol=1e-10)
        center = q.mean(1)
        np.testing.assert_allclose(np.linalg.norm(q - center[:, None], axis=2), 2.0, atol=1e-10)
        jump = np.diff(center, axis=0)
        self.assertLess(np.linalg.norm(np.diff(jump, axis=0), axis=1).max(), 0.005)
        with self.assertRaises(ValueError):
            run(180.0)

    def test_rim(self):
        from morpheion_agentkit.transitions import follow_rim

        x = np.linspace(-4.0, 4.0, 33)
        edge = np.column_stack([x, np.full(len(x), -18.0), np.zeros(len(x))])
        target = edge + [0.0, 0.0, 0.35]
        p = np.vstack([edge, edge - [0.0, 0.0, 0.05], edge - [0.0, 0.0, 4.0], edge - [0.0, 0.0, 10.0]])
        old = p.copy()
        old[: len(x)] = target
        old[len(x) :, 2] += 0.84
        w = np.ones(len(p))
        w[:: len(x)] = 0.0
        q = follow_rim(p, old, edge, target, w, center=[0.0, 0.0], reach=10.0)
        np.testing.assert_array_equal(q[: len(x)], target)
        np.testing.assert_array_equal(q[:: len(x)], old[:: len(x)])
        np.testing.assert_allclose(
            np.linalg.norm(q[len(x) :, 1:], axis=1),
            np.where(
                w[len(x) :] == 0,
                np.linalg.norm(old[len(x) :, 1:], axis=1),
                np.linalg.norm(p[len(x) :, 1:], axis=1),
            ),
            atol=1e-10,
        )
        self.assertAlmostEqual(q[34, 2] - p[34, 2], 0.35, 5)
        np.testing.assert_allclose(q[-32:], p[-32:])
        with self.assertRaisesRegex(ValueError, "递增"):
            follow_rim(p, old, edge[::-1], target, w, center=[0.0, 0.0], reach=10.0)

    def test_fan(self):
        from morpheion_agentkit.landform import Patch
        from morpheion_agentkit.inspect_surface import graph
        from precision_accept import disk

        mesh = build(disk()["部件"][0]["形体"])[0]
        p, f = mesh["v"], mesh["f"]
        self.assertTrue(graph(p, f)[3][0])
        patch = Patch(mesh, 0, 4.0)
        self.assertEqual(int((patch.nbr[patch.k] != len(patch.p)).sum()), 16)
        # A second, otherwise valid sheet shares just its centre point.
        b = np.r_[0, np.arange(len(p), 2 * len(p) - 1)]
        both = dict(
            v=np.vstack([p, p[1:] * [1.0, 1.0, -1.0]]),
            f=np.vstack([f, b[f]]),
            e=np.vstack([mesh["e"], b[mesh["e"]]]),
        )
        with self.assertRaisesRegex(ValueError, "非常规"):
            Patch(both, 0, 4.0)


class TestSampling(unittest.TestCase):
    def test_adaptive(self):
        mesh = specimen("平顺", 41)
        fixed = inspect(mesh, 840, 6, cap=25)
        fitted = inspect(mesh, 840, 6, cap=25, adapt=True)
        self.assertIn("样本不足22点", fixed["尺度"][0]["缺测原因"])
        self.assertEqual(fitted["缺测"], 0)
        self.assertEqual(fitted["主特征"], "平顺")
        self.assertGreater(fitted["尺度"][0]["半径mm"], fixed["尺度"][0]["半径mm"])
        with self.assertRaises(ValueError):
            inspect(mesh, 840, 6, adapt=True, scales=[4.0, 5.0])


class TestRoutes(unittest.TestCase):
    def test_specific_intent(self):
        from planning import plan

        self.assertIn("自适应", plan("保护点附近短折")["建议"])
        self.assertIn("细检", plan("局部短折")["建议"])
        self.assertIn("动作", plan("闭眼时的短折")["建议"])
        self.assertIn("--扫段", plan("逐笔动作")["建议"])
        self.assertIn("--联解", plan("多笔协调")["建议"])

    def test_example(self):
        from series_cli import command
        import json

        out, rc = command(["--示例", "精修"], True, True)
        self.assertEqual(rc, 0)
        replay, rc = command([out["起点"], json.dumps(out["重放笔"])], False, True)
        self.assertEqual(rc, 0)
        self.assertEqual(out["配方"], replay["配方"])
        self.assertEqual(out["复查"], replay["复查"])

    def test_concise(self):
        from series_cli import command
        from storage import sha
        import json
        from pathlib import Path

        out, code = command(["--示例", "--简报"], False, True)
        self.assertEqual(code, 0)
        path = Path(out["明细"])
        self.assertEqual(sha(path), out["文件SHA256"])
        full = json.loads(path.read_text())
        self.assertEqual(len(full["重放笔"]), 2)
        self.assertEqual(full["配方"], out["配方"])
        self.assertNotIn("重放笔", out)
        with self.assertRaises(ValueError):
            command(["--示例", "--简报"], True, True)


class TestOffCenter(unittest.TestCase):
    def test_crossing_is_separate(self):
        from morpheion_agentkit.landform import compare

        rows = [
            dict(点=i, 分档=[[dict(残差mm=x), dict(残差mm=y)]])
            for i, (x, y) in enumerate(((0.03, 0.03), (0.00999, 0.01001)))
        ]
        r = compare(rows, 0, np.array([[0.0, 0.0, 0.0], [4.0, 0.0, 0.0]]), 0.01, 4.0)
        self.assertEqual(r["新增超限点"], 1)
        self.assertEqual(r["新增点号"], [1])
        self.assertFalse(r["疑似转移"])

    def test_short_fold_stays_local(self):
        from precision_accept import perturbations
        from morpheion_agentkit.series import Stack

        kind, k, m = next(case for case in perturbations() if case[0] == "短折")
        s = Stack(m)
        r = s.stroke(dict(精修="顺接", 定位=k, 半径=8))["row"]
        self.assertIn("短折顺接", r)
        self.assertLess(r["顺接后"]["切线差度"], r["顺接前"]["切线差度"])
        report = inspect(m, k, 8, other=s.mesh["v"], cap=43)
        self.assertFalse(report["疑似转移"])
        self.assertGreater(report["新增超限项"], 0)
