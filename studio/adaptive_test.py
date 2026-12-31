"""Independent geometry, binding and refusal tests for the adaptive brush."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np

from adaptive_accept import specimen
from adaptive_cli import command, run
from batch_accept import gauges, pen, sheet, trial
from morpheion_agentkit.adaptive import Trial, replay, verify_live
from morpheion_agentkit.brush_walk import Reach
from morpheion_agentkit.detail import material_normals
from morpheion_agentkit.loft import build
from morpheion_agentkit.strain import Meter


class TestWalk(unittest.TestCase):
    def test_skew_direction_and_irregular_sampling(self):
        for shear in (0.0, 0.6, 1.0, 1.75, 2.5):
            part, brush = specimen(41, 33, shear)
            m = build(part["形体"])[0]
            p = m["v"]
            gate = Reach(p, m["f"], material_normals(p, m["f"]), 10)
            for i in [len(p) // 2] + [c["定位"] for c in brush["控点"]]:
                chord = np.linalg.norm(p - p[i], axis=1)
                np.testing.assert_allclose(np.minimum(gate(i, 10), 10), np.minimum(chord, 10), atol=1e-8)

    def test_slit_cannot_be_crossed(self):
        part = sheet(11)
        m = build(part["形体"])[0]
        f, p = m["f"], m["v"] / 4
        mid = p[f].mean(1)
        f = f[~((mid[:, 0] > 0) & (mid[:, 0] < 1) & (mid[:, 1] > -4))]
        gate = Reach(p, f, material_normals(p, f), 10.0)
        d = gate(60, 10)
        self.assertTrue(np.isinf(d[61]))
        self.assertAlmostEqual(d[59], 1.0)

    def test_fold_and_coincident_shell(self):
        line = np.array(
            [[0, 0], [1, 0], [2, 0], [3, 0], [4, 0], [4, 0.1], [3, 0.1], [2, 0.1], [1, 0.1], [0, 0.1]]
        )
        p = np.array([[x, y, z] for y in range(3) for x, z in line])
        faces = []
        for y in range(2):
            for x in range(9):
                i = x + 10 * y
                faces.extend([[i, i + 1, i + 11], [i, i + 11, i + 10]])
        f = np.array(faces)
        f = np.vstack((f, f + len(p)))
        p = np.vstack((p, p))
        # Even if the endpoint normals are artificially aligned, the
        # unfolded path must not follow the chord through the hairpin.
        gate = Reach(p, f, np.tile([0.0, 0.0, 1.0], (len(p), 1)), 10)
        d = gate(10, 10)
        self.assertTrue(np.isinf(d[[9, 19, 29]]).all() and np.isinf(d[30:]).all())
        np.testing.assert_allclose(d[10:15], np.arange(5))

    def test_bad_winding_fails_closed(self):
        m = build(sheet(11)["形体"])[0]
        m["f"][1] = m["f"][1, ::-1]
        with self.assertRaisesRegex(ValueError, "绕序"):
            Reach(m["v"], m["f"], np.ones_like(m["v"]), 20)


class TestMeter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m = build(sheet(11)["形体"])[0]
        cls.p = m["v"] / 4
        cls.meter = Meter(cls.p, m["f"])

    def test_equal_area_shear(self):
        q = self.p.copy()
        q[:, 0] += 0.45 * q[:, 1]
        r, h = self.meter.measure(q, 3.0, 100.0)
        self.assertEqual(r["面积比"], [1.0, 1.0])
        self.assertIn("主伸缩", r["超限"])
        np.testing.assert_allclose(
            r["主伸缩比"], sorted(np.linalg.svd([[1, 0.45], [0, 1]], compute_uv=False)), atol=1e-6
        )
        self.assertGreater(h.max(), 1.0)

    def test_rigid_and_scale(self):
        angle = 0.07
        u, v = np.cos(angle), np.sin(angle)
        q = self.p @ np.array([[u, 0, -v], [0, 1, 0], [v, 0, u]]) + [0.1, 0.2, 0.1]
        row, _ = self.meter.measure(q, 1.0, 100.0)
        self.assertEqual(row["超限"], [])
        self.assertEqual(row["折角差度"], 0.0)
        self.assertEqual(row["曲率差每mm"], 0.0)
        row, _ = self.meter.measure(1.2 * self.p, 2.0, 100.0)
        self.assertEqual(row["面积比"], [1.44, 1.44])
        self.assertIn("边长", row["超限"])
        self.assertIn("面积", row["超限"])

    def test_bend_sign_reversal_and_flip(self):
        p = np.asarray([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0.1]])
        f = np.asarray([[0, 1, 2], [1, 0, 3]])
        m = Meter(p, f)
        q = p.copy()
        q[-1, 2] *= -1
        row, _ = m.measure(q, 0.2, 1.0)
        self.assertEqual(row["增角度"], 0)
        self.assertIn("折角", row["超限"])
        self.assertAlmostEqual(row["折角差度"], np.rad2deg(2 * np.arctan(0.1)), places=5)
        q[-1, 1] = 1
        self.assertIn("翻面", m.measure(q, 3.0, 1.0)[0]["超限"])
        q[-1] = p[1]
        with self.assertRaisesRegex(ValueError, "退化"):
            m.measure(q, 3.0, 1.0)


class TestJoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.part = sheet(41)
        cls.mesh = build(cls.part["形体"])[0]
        cls.i = 41 * 20 + 20
        cls.raw = dict(半径=10, 控点=[dict(定位=cls.i, 法向=0.15)], 保护=[cls.i + 5, 0])

    def test_targets_pins_extent_and_replay(self):
        p = self.mesh["v"]
        raw = deepcopy(self.raw)
        raw["控点"].extend(
            [dict(定位=self.i - 3, 目标=[-3, 0, 0.15]), dict(定位=[0, 3, 0], 位移=[0, 0, 0.15])]
        )
        t = Trial(self.mesh, raw)
        result, q, _ = t.search()
        self.assertTrue(result["合格数"])
        selected = result["选择"]
        self.assertLessEqual(selected["参数"]["半径"], raw["半径"])
        after = t.expanded(q)
        np.testing.assert_allclose(after[[self.i, self.i - 3, self.i + 123], 2], 0.15, atol=1e-10)
        self.assertTrue(np.array_equal(p[raw["保护"]], after[raw["保护"]]))
        far = t.ix[t.distance >= selected["参数"]["半径"]]
        self.assertTrue(len(far) > 0 and np.array_equal(p[far], after[far]))
        brush = json.loads(json.dumps(result["重放笔"]))
        new, r = build(trial(self.part, brush)["部件"][0]["形体"])
        self.assertTrue(np.array_equal(new["v"], after))
        self.assertEqual(r["修形"][0]["质量"], selected)
        self.assertEqual(r["修形"][0]["后笔带动mm"], 0.0)

    def test_no_change_to_legacy_pen(self):
        old = pen(41)
        m, r = build(trial(self.part, old)["部件"][0]["形体"])
        t = Trial(self.mesh, old)
        x, q, _ = t.solve(dict(半径=10, 指数=5, 叠加="插值"), old=True)
        self.assertEqual(r["修形"][0]["距离"], "面片")
        np.testing.assert_allclose(m["v"], t.expanded(q), atol=2e-13)
        self.assertEqual(x["最大目标误差mm"], 0.0)

    def test_no_coincident_island_motion(self):
        m = self.mesh
        p = m["v"]
        doubles = dict(
            v=np.vstack([p, p]), **{name: np.vstack([m[name], m[name] + len(p)]) for name in ("e", "f")}
        )
        t = Trial(doubles, self.raw)
        _, q, _ = t.solve(dict(半径=10, 指数=3, 叠加="插值", 顺接步数=12))
        self.assertTrue(np.array_equal(t.expanded(q)[len(p) :], p))

    def test_plateau_is_not_four_sequential_strokes(self):
        controls = [dict(定位=self.i + j, 位移=[0, 0, 0.3]) for j in (-2, 2, -82, 82)]
        t = Trial(self.mesh, dict(控点=controls, 半径=11))
        row, q, _ = t.solve(dict(叠加="并合", 指数=3, 半径=11))
        self.assertEqual(row["过冲比"], 0.0)
        self.assertGreater(t.expanded(q)[self.i, 2], 0.295)
        other = Trial(self.mesh, dict(控点=controls[::-1], 半径=11))
        _, v, _ = other.solve(row["参数"])
        np.testing.assert_allclose(v, q, atol=1e-12)

    def test_changed_mesh_and_forged_settings(self):
        brush = Trial(self.mesh, self.raw).search()[0]["重放笔"]
        moved = dict(self.mesh, v=self.mesh["v"] + [1e-5, 0, 0])
        with self.assertRaisesRegex(ValueError, "指纹"):
            replay(moved, brush)
        for k, v in (("半径", 10.1), ("顺接步数", 9999), ("指数", 4), ("叠加", "未知"), ("其他", 0)):
            invalid = deepcopy(brush)
            invalid["自适应"]["解"][k] = v
            with self.assertRaises(ValueError):
                replay(self.mesh, invalid)
        del brush["自适应"]["请求"]["网格指纹"]
        with self.assertRaisesRegex(ValueError, "指纹"):
            replay(self.mesh, brush)

    def test_bad_requests(self):
        for c in (
            dict(保护=[self.i]),
            dict(控点=self.raw["控点"] * 2),
            dict(半径=100),
            dict(半径=float("nan")),
            dict(控点=[dict(定位=self.i, 目标=[0, 0, 4])]),
            dict(控点=[dict(定位=self.i, 法向=0)]),
            dict(控点=[dict(定位=[0.5, 0.5, 0], 法向=0.1)]),
            dict(未知=1),
        ):
            with self.assertRaises(ValueError):
                Trial(self.mesh, dict(self.raw, **c))

    def test_radius_schedule(self):
        a = Trial(self.mesh, self.raw)
        b = Trial(self.mesh, dict(self.raw, 控点=[dict(定位=self.i, 位移=[0.5, 0, 0])]))
        self.assertLess(a.options()[0]["建议起径mm"], b.options()[0]["建议起径mm"])
        for t in (a, b):
            _, opts = t.options()
            self.assertGreater(len(set(k["半径"] for k in opts)), 2)
            self.assertTrue(all(0.01 <= k["半径"] <= t.radius for k in opts))

    def test_real_readback_guards(self):
        t = Trial(self.mesh, self.raw)
        _, q, _ = t.search()
        base = self.mesh["v"], self.mesh["f"]
        after = t.expanded(q)
        other = self.mesh["四边形"][:, [1, 2, 3, 3, 0, 1]].reshape(-1, 3)
        report = verify_live(t, q, base, (after, other))
        self.assertEqual(report["三角划分数"], 2)
        after[0, 0] += 0.00001
        with self.assertRaisesRegex(ValueError, "静区"):
            verify_live(t, q, base, (after, other))
        with self.assertRaisesRegex(ValueError, "偏离"):
            verify_live(t, q, base, (after + 1, other))

    def test_no_publication_when_rejected(self):
        narrow = dict(半径=2.0, 控点=[dict(定位=self.i, 法向=2.0)])
        self.assertNotIn("重放笔", Trial(self.mesh, narrow).search()[0])
        misses = [dict(gauges()[0], 中心=[96, 96])]
        with patch("adaptive_cli.publish", side_effect=AssertionError("不应发布")):
            for brush, windows in (
                (narrow, None),
                (self.raw, misses),
                (self.raw, [dict(gauges()[0], 新增限值=1e-6)]),
            ):
                result, status = run(dict(部件=[self.part]), brush, windows=windows)
                self.assertEqual(status, 2)
                self.assertNotIn("配方", result)

    def test_assembly_preserved_and_source_untouched(self):
        source = dict(部件=[self.part, dict(self.part, 名称="副件")])
        snapshot = deepcopy(source)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("adaptive_cli.publish", return_value=Path(tmp) / "trial.json") as saved,
        ):
            result, rc = command(
                [json.dumps(source), "--笔", json.dumps(self.raw), "--部件", self.part["名称"]], False, True
            )
            self.assertEqual(rc, 0)
            other = saved.call_args.args[0]
            self.assertEqual(snapshot, source)
            self.assertEqual(source["部件"][1], other["部件"][1])
            self.assertIn("修形", other["部件"][0]["形体"])
            self.assertTrue(result["配方"].endswith("trial.json"))

    def test_unidirectional_has_no_trough_at_pin(self):
        for sign in (-1, 1):
            req = dict(半径=12, 控点=[dict(定位=self.i, 法向=0.25 * sign)], 保护=[self.i + 4])
            fit = Trial(self.mesh, req)
            info, q, _ = fit.search()
            self.assertGreater(info["原笔"]["反向峰移mm"], 0.04)
            self.assertIn("反向", info["原笔"]["超限"])
            self.assertLess(info["选择"]["反向峰移mm"], 1e-7)
            self.assertAlmostEqual(q[fit.ids[0], 2], sign * 0.25)
            self.assertEqual(q[fit.pins[0], 2], 0.0)
            self.assertGreaterEqual((q[:, 2] * sign).min(), -1e-7)

    def test_signed_targets_must_not_be_clipped(self):
        for mode in ("法向", "位移"):
            push = [
                dict(定位=self.i + i, **{mode: v if mode == "法向" else [0, 0, v]})
                for i, v in ((-4, -0.15), (4, 0.15))
            ]
            t = Trial(self.mesh, dict(半径=10, 控点=push))
            row, q, _ = t.solve(dict(叠加="并合", 半径=10, 指数=3, 顺接步数=96))
            self.assertIsNone(row["反向峰移mm"])
            np.testing.assert_allclose(q[t.ids, 2], [-0.15, 0.15], atol=1e-9)

    def test_hidden_layer_cannot_change_sampling(self):
        m = self.mesh
        p = m["v"]
        # A much denser coincident surface behind the chosen sheet.
        other = build(sheet(51)["形体"])[0]
        deep = dict(
            v=np.vstack([p, other["v"] * 0.2 + [0, 0, -0.01]]),
            **{name: np.vstack([m[name], other[name] + len(p)]) for name in ("e", "f")},
        )
        self.assertEqual(Trial(m, self.raw).options(), Trial(deep, self.raw).options())

    def test_displacement_digest_rejects_another_feasible_result(self):
        request = Trial(self.mesh, self.raw).search()[0]["重放笔"]
        request["自适应"]["请求"]["控点"][0]["法向"] = 0.13
        with self.assertRaisesRegex(ValueError, "位移摘要"):
            replay(self.mesh, request)

    def test_activation_plan_and_standalone_example(self):
        from planning import plan

        self.assertIn("自适应", plan("批量编辑")["建议"])
        self.assertIn("格纹", plan("批量编辑产生网格")["建议"])
        self.assertIn("自适应", plan("保护点邻域的短折")["建议"])
        for term in ("带笔闭眼", "批量笔张口", "带笔误带点", "试笔静区偏移", "组合档笔迹"):
            self.assertIn("--试笔", plan(term)["建议"])
        for term in ("误带点", "静区偏移", "动作定位"):
            self.assertIn("--定位", plan(term)["建议"])
            self.assertNotIn("--试笔", plan(term)["建议"])
        with patch("adaptive_cli.publish", return_value=Path("example.json")):
            sample, rc = command(["--示例"], False, True)
        self.assertEqual(rc, 0)
        self.assertIn("原笔", sample)
        self.assertTrue(sample["合格数"])
        self.assertNotIn("逐案", sample)
        self.assertEqual(len(sample["笔"]["控点"]), 4)

    def test_explicit_gauge_falls_back_without_relaxing_the_target(self):
        brush = dict(控点=[dict(定位=self.i, 法向=0.15)], 半径=14)
        windows = [dict(名称="边缘", 视图="俯", 半径=4, 尺度=0.4, 格数=49, 中心=[6, 0], 新增限值=0.10)]
        with patch("adaptive_cli.publish", return_value=Path("sample.json")) as saved:
            x, status = run(dict(部件=[self.part]), brush, windows=windows, verbose=True)
            self.assertEqual(status, 0)
            self.assertEqual(x["格纹淘汰数"], 1)
            self.assertGreater(max(x["格纹淘汰"][0]["超限窗"][0]["新增度每mm"]), 0.1)
            self.assertFalse(x["格纹"][0].get("超限"))
            m, _ = build(saved.call_args.args[0]["部件"][0]["形体"])
            self.assertAlmostEqual(m["v"][self.i, 2], 0.15)
            self.assertEqual(saved.call_count, 1)


class TestProtectedBrush(unittest.TestCase):
    def test_new_choice_replay_and_boundaries(self):
        from adaptive_accept import anchored

        for angle in (0, 33):
            item, pen = anchored(angle)
            mesh = build(item["形体"])[0]
            t = Trial(mesh, pen)
            result, q, _ = t.search()
            stroke = result["重放笔"]
            self.assertEqual(stroke["自适应"]["版本"], 2)
            chosen = result["选择"]
            self.assertEqual(chosen["参数"]["叠加"], "缓冲")
            self.assertLess(chosen["折角差度"], 3)
            self.assertEqual(chosen["反向峰移mm"], 0)
            self.assertTrue(np.array_equal(replay(mesh, stroke)[1], t.expanded(q)))
            for field, v in (("版本", 1), ("解", dict(chosen["参数"], 顺接步数=96))):
                fake = deepcopy(stroke)
                fake["自适应"][field] = v
                with self.assertRaises(ValueError):
                    replay(mesh, fake)
            np.testing.assert_array_equal(q[t.pins], t.p[t.pins])
            np.testing.assert_array_equal(q[t.distance >= t.radius], t.p[t.distance >= t.radius])
            np.testing.assert_allclose(q[t.ids] - t.p[t.ids], t.requested, atol=1e-12)
            if not angle:
                displacement = q - t.p
            else:
                np.testing.assert_allclose(q - t.p, displacement, atol=1e-10)

    def test_rings_and_disconnected_points(self):
        from adaptive_accept import anchored

        item, pen = anchored()
        mesh = build(item["形体"])[0]
        n = len(mesh["v"])
        two = dict(v=np.tile(mesh["v"], (2, 1)), **{k: np.vstack((mesh[k], mesh[k] + n)) for k in ("f", "e")})
        t = Trial(two, dict(pen, 保护=pen["保护"] + [pen["保护"][0] + n]))
        info, q, _ = t.search()
        self.assertEqual(info["选择"]["参数"]["叠加"], "缓冲")
        np.testing.assert_array_equal(t.expanded(q)[n:], mesh["v"])
        out = t.meter.pin_zones(q, t.ix, t.recipe["保护"])
        self.assertEqual(len(out), 3)
        self.assertTrue(all(r["峰值"] == 0 for r in out[-1]["折角差度"]))
        self.assertTrue(all(r["边数"] > 0 and r["峰值"] > 0 for r in out[0]["曲率差每mm"]))
        isolated = Trial(two, dict(pen, 保护=[pen["保护"][0] + n]))
        self.assertFalse(isolated.bufferable)
        plain = Trial(two, dict(pen, 保护=[]))
        self.assertEqual(isolated.search()[0]["试算"], plain.search()[0]["试算"])

    def test_tied_pins_and_reversed_normals(self):
        item = sheet(41)
        mesh = build(item["形体"])[0]
        at = len(mesh["v"]) // 2
        values = []
        for sign in (1, -1):
            pen = dict(半径=12, 保护=[at], 控点=[dict(定位=at + sign * i, 法向=sign * 0.32) for i in (-5, 5)])
            t = Trial(mesh, pen)
            row, q, _ = t.solve(dict(半径=12, 指数=2.8, 叠加="缓冲", 顺接步数=176))
            self.assertFalse(row["超限"])
            values.append(sign * (q - t.p))
        np.testing.assert_allclose(*values, atol=1e-11)

    def test_rim_taper_and_actual_budget_failure(self):
        from adaptive_accept import anchored

        # A dense sheet has samples almost exactly on the support boundary.
        # Negative sub-micron tails must reach zero without enlarging the support.
        option = dict(半径=15, 指数=2.8, 叠加="缓冲", 顺接步数=176)
        for n, skew in ((101, 0.3), (61, -0.3)):
            item, pen = anchored(n=n, skew=skew)
            t = Trial(build(item["形体"])[0], pen)
            row, q, _ = t.solve(option)
            self.assertEqual(row["反向峰移mm"], 0)
            self.assertFalse(row["超限"])
            np.testing.assert_array_equal(q[t.pins], t.p[t.pins])
            np.testing.assert_array_equal(q[t.distance >= t.radius], t.p[t.distance >= t.radius])
        item, pen = anchored(skew=0.7)
        t = Trial(build(item["形体"])[0], pen)
        with self.assertRaisesRegex(ValueError, "修正余量"):
            t.solve(option)

    def test_skip_when_inactive(self):
        item = sheet(41)
        mesh = build(item["形体"])[0]
        at = len(mesh["v"]) // 2
        for pins, control in (
            ([0], [dict(定位=at, 法向=0.2)]),
            ([at], [dict(定位=at + i, 法向=i * 0.05) for i in (-4, 4)]),
        ):
            t = Trial(mesh, dict(半径=10, 保护=pins, 控点=control))
            self.assertFalse(t.bufferable)
            self.assertNotIn("缓冲", {r["参数"]["叠加"] for r in t.search()[0]["试算"]})


class TestBrushMotion(unittest.TestCase):
    def test_location_is_read_only(self):
        from pose_accept import paired_args
        from pose_cli import command

        for tail in (["--样件"], ["--静帧", "中间"], ["--定位"], ["--补光", "0.5"]):
            with self.assertRaises(ValueError):
                command(paired_args()[:2] + ["--定位", *tail], False, True)

    def test_leaking_domains_only_allow_diagnostic(self):
        from pose_accept import paired_example
        from morpheion_agentkit.pose import plan

        doc, program, _ = paired_example(leak=True)
        with self.assertRaisesRegex(ValueError, "误动 1 点"):
            plan(doc, program)
        leaks = []
        plan(doc, program, leaks=leaks)
        self.assertEqual(leaks[0]["点号"], [0])
        self.assertEqual(leaks[0]["部件"], "软垫")

    def test_moving_brush_and_fault_injection(self):
        from pose_accept import paired_example
        from morpheion_agentkit.pose_brush import PosePair
        from morpheion_agentkit.pose import plan, matrices

        doc, program, pen = paired_example()
        pair = PosePair(doc["部件"][0], pen, [dict(名称="两轴", 长=[220, 221], 宽=[220, 241])])
        m = pair.trial.mesh
        _, edits, _ = plan(doc, program)
        v = m["v"] + pair.delta
        a = pair.compare(m, dict(m, v=v), edits, {}, [0, 0, 0])
        self.assertFalse(a["未过"])
        turn = [3, -5, 40]
        rot = matrices(turn)
        b = pair.compare(dict(m, v=m["v"] @ rot.T), dict(m, v=v @ rot.T), edits, {}, turn)
        self.assertFalse(b["未过"])
        self.assertEqual(b["有笔静区"]["实测点"], 0)
        self.assertEqual(a["量尺"], b["量尺"])
        damaged = v.copy()
        damaged[225, 0] += 0.01
        damaged[0, 2] += 0.02
        c = pair.compare(m, dict(m, v=damaged), edits, {}, [0, 0, 0])
        self.assertEqual(c["有笔静区"]["点号"], [0, 225])
        self.assertEqual(c["笔外"]["点号"], [0, 225])
        self.assertEqual(c["保护"]["点号"], [225])

    def test_bad_gauges_and_no_export(self):
        from morpheion_agentkit.pose_brush import gauge, drift
        from pose_accept import paired_example
        from pose_cli import command
        from morpheion_agentkit.routes import canonical

        for pair in ([0, 0], [-1, 1], [0, 6], [1, False], [1.25, 0]):
            with self.assertRaises(ValueError):
                gauge([dict(名称="测量", 长=[0, 1], 宽=pair)], 6)
        leak = drift(np.ones((230, 3)), np.ones(230, bool), 0.001)
        self.assertEqual(leak["超差点"], 230)
        self.assertEqual(leak["省略"], 102)
        borderline = np.array([[0.001, 0, 0], [0.0, 0, 0]])
        for tol in (0, 0.001):
            self.assertEqual(drift(borderline, np.ones(2, bool), tol)["点号"], [0])
        doc, program, pen = paired_example()
        for args in (
            ["--静帧", "中间"],
            ["--样件"],
            ["--试笔", canonical(pen)],
            ["--量尺", "[]"],
            ["--视窗", "{}"],
            ["--部件"],
            ["--量尺", "[]", "--量尺", "[]"],
        ):
            with self.assertRaises(ValueError):
                command([canonical(doc), canonical(program), "--试笔", canonical(pen), *args], False, True)


class TestLiveSelection(unittest.TestCase):
    def test_rotated_support_excludes_back_sheet(self):
        from morpheion_agentkit.banding import compare, selections
        from morpheion_agentkit.packet import unpack

        for angle in (0.0, 33.0):
            part = sheet(41, angle)
            mesh = build(part["形体"])[0]
            fit = Trial(mesh, pen(41))
            info, q, _ = fit.search()
            self.assertIn("重放笔", info)
            upper = fit.expanded(q)
            n = len(upper)
            f = np.vstack((mesh["f"], mesh["f"] + n))
            lower = upper - [0, 0, 4.0]
            p = np.vstack((upper, lower))
            ref = np.vstack((mesh["v"], lower))
            rows = compare(p, f, gauges(angle), (ref, f), locate=True)
            packets = selections(rows, (ref, f))
            self.assertEqual(len(packets), 2)
            for index, record in enumerate(packets, 1):
                self.assertTrue(record["点号"] and max(record["点号"]) < n)
                self.assertEqual(record, unpack(dict(选区=packets), index, ref, f))
                self.assertEqual(record, unpack(record, 1, ref, f.astype("i")))
                with self.assertRaisesRegex(ValueError, "过期"):
                    unpack(record, 1, p, f)
                with self.assertRaisesRegex(ValueError, "过期"):
                    unpack(record, 1, ref, f[::-1])
                with self.assertRaisesRegex(ValueError, "校验"):
                    unpack(dict(record, 名称="已改"), 1, ref, f)
            self.assertEqual([], selections(compare(p, f, gauges(angle), (p, f), locate=True), (p, f)))
            missing = [dict(gauges(angle)[0], 中心=[100, 100])]
            self.assertEqual([], selections(compare(p, f, missing, (ref, f), locate=True), (p, f)))

    def test_bad_report_keeps_indices_out(self):
        from morpheion_agentkit.packet import ticket, unpack, surface_id

        p = np.eye(3)
        f = np.array([[0, 1, 2]])
        sig = surface_id(p, f)
        for ids in ([], [1, True], [0, 0], [3], [-1]):
            with self.assertRaises(ValueError):
                unpack(ticket("动作误带", "屈伸", sig, ids), 1, p, f)
        for n in (-1, 0, 2, True):
            with self.assertRaises(ValueError):
                unpack(ticket("静区偏移", "静止", sig, [0]), n, p, f)
