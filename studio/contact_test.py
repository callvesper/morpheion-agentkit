"""Scope, labels, lost attachments and chronology without Blender or project inputs."""

import unittest
import numpy as np

from morpheion_agentkit.contact_case import NAMES, example
from morpheion_agentkit.contact_plan import Plan, clock, expand, require, split, summarize, whole_links
from morpheion_agentkit.pose import stamp


def plan(d=None):
    return Plan(NAMES, example() if d is None else d, sections={"扣": ["轴头", "末珠"], "座": ["孔"]})


def note(t, n=0, broken=False):
    return dict(
        时刻=t,
        窄相检查数=2,
        装配={} if broken else {"导销": 4},
        异常对数=n,
        严格相穿对=max(0, n - 2),
        未细分对=0,
        异常组合数=int(n > 0),
        失联=["导销"] if broken else [],
    )


class TestContacts(unittest.TestCase):
    def test_negative_times(self):
        t = clock([[-1, 0, 4], [0, 1, 2]])
        self.assertEqual(t, [-1.0, -0.75, -0.5, -0.25, 0.0, 0.5, 1.0])
        self.assertEqual(split(-0.25), (-1, 0.75))

    def test_mix(self):
        x = clock([[1, 4, 1], [3, 4, 4], [1, 2, 2], [3, 4, 2]])
        self.assertEqual(x, [1.0, 1.5, 2.0, 3.0, 3.25, 3.5, 3.75, 4.0])
        self.assertEqual(clock([[6, 6, 16]]), [6.0])

    def test_time_limits(self):
        for w in (
            [],
            [[1, 1, 3]],
            [[5, 1, 2]],
            [[1, 50, True]],
            [[0, 8193, 1]],
            [[0, 8192, 1], [9000, 9001, 2]],
        ):
            with self.assertRaises(ValueError):
                clock(w)

    def test_all_pairs(self):
        p = plan()
        self.assertEqual(len(p.pairs), 6)
        self.assertEqual(p.required, {"导销"})
        self.assertEqual(p.match(("座", "扣"), "孔", "轴头"), "导销")
        self.assertIsNone(p.match(("座", "扣"), "孔", "末珠"))

    def test_focus(self):
        p = plan(dict(example(), 关注=["扣"], 跳过=[["止挡", "扣"]]))
        self.assertEqual(len(p.pairs), 2)
        self.assertNotIn("止挡", p.nodes)

    def test_inactive(self):
        for kw in [
            dict(关注=["探片"]),
            dict(关注=[]),
            dict(关注=["扣", "扣"]),
            dict(关注=["!"]),
            dict(跳过=[["扣", "座"]]),
            dict(跳过=[["座", "座"]]),
            dict(跳过=[["探片", "座"], ["座", "探片"]]),
            dict(默认=True),
        ]:
            with self.assertRaises(ValueError):
                plan(dict(example(), **kw))

    def test_bad_parts(self):
        for lhs in (["扣", "缺"], ["扣", "末珠", "轴头"], ["不存在", "孔"], "未知", ["探片", "轴头"]):
            d = example()
            d["装配"][0]["配对"] = [[lhs, "座"]]
            with self.assertRaises(ValueError):
                plan(d)

    def test_scope_notice(self):
        doc = example()
        self.assertEqual(whole_links(doc), [])
        doc["装配"][0]["配对"] = [["扣","座"]]
        self.assertEqual(whole_links(doc), ["导销"])
        doc["装配"][0]["要求"] = "可接"
        self.assertEqual(whole_links(doc), [])

    def test_optional(self):
        d = example()
        d["装配"][0]["要求"] = "可接"
        self.assertFalse(plan(d).required)

    def test_proximity(self):
        d = example()
        row = d["装配"][0]
        row["要求"] = "近接"
        with self.assertRaises(ValueError):
            plan(d)
        for bad in ([0, 1], [1, 0.1], [-1, 2], [True, 1], [1, float("nan")], [1]):
            row["范围mm"] = bad
            with self.assertRaises(ValueError):
                plan(d)
        row["范围mm"] = [0.1, 0.8]
        active = plan(d)
        self.assertEqual(active.bands, {"导销": (0.1, 0.8)})
        self.assertIn("导销", active.required)
        self.assertEqual(list(active.probes), [("座", "扣")])
        row["范围mm"] = [0.1, None]
        self.assertEqual(plan(d).bands, {"导销": (0.1, None)})
        with self.assertRaises(ValueError):
            plan(dict(d, 装配=[dict(row, 配对=[["扣", "座"], ["扣", "探片"]])]))
        for value in [0, -1, None, True, float("nan")]:
            with self.assertRaises(ValueError):
                plan(dict(d, 装配=[dict(row, 范围mm=[value, None])]))
        row["要求"] = "必接"
        with self.assertRaises(ValueError):
            plan(d)

    def test_collision_of_rules(self):
        for pair in [
            ["扣", "座"],
            ["座", ["扣", "轴头"]],
            [["座", "孔"], "扣"],
            [["座", "孔"], ["扣", "轴头"]],
        ]:
            d = example()
            d["装配"].append(dict(名称="歧义", 要求="可接", 配对=[pair]))
            with self.assertRaises(ValueError):
                plan(d)
            d["装配"].reverse()
            with self.assertRaises(ValueError):
                plan(d)

    def test_two_distinct(self):
        d = example()
        d["装配"].append(dict(名称="末端", 要求="可接", 配对=[["座", ["扣", "末珠"]]]))
        p = plan(d)
        self.assertEqual(p.match(("座", "扣"), "孔", "末珠"), "末端")
        self.assertIsNone(p.match(("探片", "止挡"), None, None))

    def test_ambiguous_names(self):
        for a in [[], ["a"], ["a", "a"], ["a", " "], ["", "b"]]:
            with self.assertRaises(ValueError):
                Plan(a, dict(时段=[[1, 2, 1]]))

    def test_summary(self):
        p = plan()
        rows = [note(t, 7 if t == 2.25 else 0, t == 1.5) for t in p.times]
        r = summarize(p, rows)
        self.assertEqual([r["首发"], r["峰帧"]], [1.5, 2.25])
        self.assertEqual(r["检查总数"], 78)
        self.assertEqual(r["失联累计"], 1)
        self.assertEqual(r["接触时刻数"], {"导销": 12})
        self.assertEqual(r["严格相穿对"], 5)
        self.assertEqual(r["取样摘要"], stamp(rows))
        with self.assertRaisesRegex(ValueError, "1.5"):
            require(dict(统计=r))

    def test_missing(self):
        p = plan()
        rows = [note(t) for t in p.times]
        for x in [rows[1:], rows[::-1], rows + rows]:
            with self.assertRaises(ValueError):
                summarize(p, x)

    def test_clean(self):
        p = plan()
        r = summarize(p, [note(t) for t in p.times])
        self.assertTrue(require(dict(统计=r))["通过"])
        self.assertIsNone(r["峰帧"])

    def test_no_double_count(self):
        p = plan()
        rows = [note(t, 2, t == 2) for t in p.times]
        r = summarize(p, rows)
        self.assertEqual(r["异常时刻数"], 13)
        self.assertEqual(r["峰帧"], 2.0)
        self.assertEqual(r["异常对数"], 26)

    def detail(self, member=None, size=26):
        rows = [
            dict(
                对象=["探片", "止挡"] if i < 17 else ["扣", "座"],
                候选对=3,
                严格相穿对=2,
                未细分对=1,
                序号=i,
            )
            for i in range(size)
        ]
        row = dict(异常组合数=size, 异常对数=size * 3, 严格相穿对=size * 2, 未细分对=size, 位置=rows[:16])
        return expand(plan(), row, rows, member)

    def test_expanded(self):
        data = self.detail()
        self.assertEqual(data["原记录省略"], 10)
        self.assertEqual(len(data["位置"]), 26)
        self.assertEqual([p["组合数"] for p in data["分对"]], [17, 9])
        self.assertEqual(data["未细分对"], 26)

    def test_exact_limit(self):
        self.assertEqual(self.detail(size=16)["原记录省略"], 0)
        self.assertEqual(self.detail(size=17)["原记录省略"], 1)

    def test_filtered(self):
        data = self.detail("座")
        self.assertEqual(len(data["分对"]), 1)
        self.assertEqual(data["位置"][0]["序号"], 17)
        self.assertEqual(data["候选对"], 27)
        self.assertEqual(data["严格相穿对"], 18)
        self.assertEqual(data["未细分对"], 9)

    def test_empty_details(self):
        self.assertEqual(self.detail("扣", 16)["位置"], [])
        self.assertEqual(self.detail(size=0)["分对"], [])

    def test_wrong_members(self):
        for member in ("漏", "", 0, False, []):
            with self.assertRaises(ValueError):
                self.detail(member)

    def test_truncated_again(self):
        row = dict(异常组合数=1, 异常对数=1, 严格相穿对=1, 未细分对=0, 位置=[])
        with self.assertRaises(ValueError):
            expand(plan(), row, [])

    def test_totals_recomputed(self):
        hit = dict(对象=["探片", "止挡"], 候选对=2, 严格相穿对=1, 未细分对=0)
        row = dict(异常组合数=1, 异常对数=2, 严格相穿对=1, 未细分对=0, 位置=[hit])
        for key in ("严格相穿对", "未细分对", "异常对数"):
            with self.assertRaises(ValueError):
                expand(plan(), {**row, key: 4}, [hit])

    def test_support_and_share(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        d["supports"] = {k: dict(points_mm=[[[x, -50, 0], [x, 50, 0]]] * 5) for k, x in [("A", -100), ("B", 100)]}
        a = d["supports"]["A"]
        r = solve(d, True)
        self.assertTrue(r["stats"]["ok"])
        self.assertAlmostEqual(r["stats"]["peak_mu"], 0.0)
        self.assertAlmostEqual(r["rows"][0]["supports"]["B"]["share"], 0.5)
        a["share"] = [0.6, 0.8]
        self.assertIn("no_witness", solve(d)["stats"]["issues"])
        a["share"] = [0.4, 0.5]
        self.assertTrue(solve(d)["stats"]["ok"])
        a["active"] = [True, True, False, True, True]
        v = solve(d)
        self.assertIn("no_contact:A", v["stats"]["issues"])
        self.assertIn(2.0, v["refine_frames"])

    def test_spin_and_yaw(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        d["mu"] = 0.001
        part = d["bodies"]["box"]
        # No translation, but a rotating distributed mass needs yaw traction.
        part["axes_mm"] = [[[100, 0, 0]]] * 3 + [[[0, 100, 0]]] * 2
        s = solve(d, True)
        self.assertAlmostEqual(s["rows"][1]["M_Nm"][2], 2.0)
        self.assertAlmostEqual(s["rows"][1]["margin_mm"], 50.0)
        self.assertIn("no_witness", s["stats"]["issues"])
        d["mu"] = 2.0
        out = solve(d, True)
        self.assertTrue(out["stats"]["ok"])
        self.assertLess(out["stats"]["torque_error_Nm"], 1e-8)
        self.assertGreater(out["stats"]["peak_mu"], 0)
        self.assertLessEqual(out["stats"]["peak_mu"], 2.0000001)

    def test_slip_and_support(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        d.update(max_slip_mm=0.5)
        rec = d["supports"]["pad"]
        rec["points_mm"][2] += [2, 0, 0]
        r = solve(d, True)
        self.assertIn("slip:pad", r["stats"]["issues"])
        self.assertEqual(r["rows"][1]["supports"]["pad"]["cancel_xy_mm"], [-2.0, 0.0])
        rec["ids"] = [list(range(4))] * 5
        rec["ids"][2] = list(range(4, 8))
        self.assertIn("untracked:pad", solve(d)["stats"]["issues"])
        rec["points_mm"][2] += [0, 0, 1]
        row = solve(d, True)["rows"][1]
        self.assertIn("unsupported", row["issues"])
        self.assertIsNone(row["margin_mm"])
        rec["points_mm"][2] -= [0, 0, 2]
        self.assertIn("sink:pad", solve(d)["stats"]["issues"])

    def test_trim_and_floor(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        d.update(min_margin_mm=5, shift=dict(groups=["box"], limit_mm=40))
        point = [120, 0, 400]
        d["bodies"]["box"]["center_mm"] = [point] * 5
        report = solve(d)
        self.assertFalse(report["stats"]["ok"])
        self.assertEqual(point, [120, 0, 400])
        self.assertAlmostEqual(report["shift"]["xy_mm"][0], -25)
        self.assertTrue(report["shift"]["trial"]["ok"])
        d["shift"]["limit_mm"] = 24
        self.assertIsNone(solve(d)["shift"]["xy_mm"])
        d["floor_mm"] = 34
        point[2] += 34
        d["supports"]["pad"]["points_mm"][:, :, -1] += 34
        self.assertEqual(solve(d)["stats"], report["stats"])

    def test_continuous_material_slip(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        d.update(ends="rest", max_drift_mm=1.6, max_slip_mm=1.1)
        d["supports"]["pad"]["points_mm"][:, :, 0] += np.array([0, 1, 2, 1, 0])[:, None]
        result = solve(d, True)
        self.assertEqual(result["stats"]["issues"], {"drift:pad": {"count": 1, "first": 2.0}})
        end = result["rows"][-1]["supports"]["pad"]
        self.assertEqual((end["drift_mm"], end["path_mm"], end["tracked_fraction"]), (0.0, 4.0, 1.0))

    def test_area_integrals_and_clock(self):
        from morpheion_agentkit.inertia import Surface
        from morpheion_agentkit.balance import solve

        tri = np.array([[0, 0, 0], [3, 0, 0], [0, 3, 0]], float)
        f = [[0, 1, 2]]
        patch = Surface(2)
        c, h = patch.sample(tri, f)
        np.testing.assert_allclose(c, [1, 1, 0])
        np.testing.assert_allclose(h, 0)
        patch.sample(tri + 1, f)
        p = tri[:, [1, 0, 2]] * [-1, 1, 1] + [5, 9, 0]
        np.testing.assert_allclose(patch.sample(p, f)[1], [0, 0, 1])
        with self.assertRaises(ValueError):
            patch.sample(p, [[1, 0, 2]])
        d = platform()
        d.update(stride=2)
        d["bodies"]["box"]["center_mm"] = [[0, 0, 400], [6, 0, 400], [1, 0, 400], [10, 0, 400], [6, 0, 400]]
        v = solve(d, True)
        self.assertEqual(len(v["rows"]), 1)
        self.assertAlmostEqual(v["rows"][0]["F_N"][0], 0.2)
        self.assertAlmostEqual(v["rows"][0]["cop_mm"][0], 1 - 400 * 0.1 / 9.81)

    def test_modal_response(self):
        from morpheion_agentkit.inertia import modal

        x = np.zeros((30, 1, 3))
        x[:, 0, 0] = np.arange(len(x)) ** 2 * 1e-4
        b = np.zeros((*x.shape, 1))
        b[:, 0, 0, 0] = 1000.0
        spec = dict(nominal_kg=2, hz=[3], damping=[1], basis_mm=b)
        _, q = modal(x, spec, 2, 0.01)
        # Analytic critical damping under constant base acceleration.
        omega = 6 * np.pi
        z = np.arange(30) * omega * 0.01
        np.testing.assert_allclose(q[:, 0], -2 * (1 - (1 + z) * np.exp(-z)) / omega**2, atol=1.2e-5)
        _, heavy = modal(x, spec, 4, 0.01)
        self.assertGreater(abs(heavy[-1, 0]), abs(q[-1, 0]))
        with self.assertRaises(ValueError):
            modal(x, dict(spec, basis_mm=b * 0), 2, 0.01)

    def test_mass_range(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        d["bodies"]["cantilever"] = dict(kg=1, center_mm=[[200, 0, 50]] * 5)
        d["capacity"] = dict(extra={"cantilever": 1}, bias={"box": -0.5, "cantilever": 1})
        ranges = solve(d)["cop_only"]
        np.testing.assert_allclose(ranges["extra"]["interval"], [-1, 1])
        np.testing.assert_allclose(ranges["bias"]["interval"], [-1, 0.5])
        d["min_margin_mm"] = 10
        self.assertLess(solve(d)["cop_only"]["extra"]["interval"][1], 1)
        d["supports"]["pad"]["points_mm"][1, :, 2] = 1
        self.assertIsNone(solve(d)["cop_only"]["extra"]["interval"])

    def test_transfer(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        patch = d["supports"]["pad"]
        d["supports"]["other"] = dict(points_mm=patch["points_mm"])
        patch["share_keys"] = [[0, 0], [4, 1]]
        report = solve(d, True)
        np.testing.assert_allclose(
            [s["supports"]["pad"]["share"] for s in report["rows"]], [0.103515625, 0.5, 0.896484375]
        )
        patch["share"] = [0, 1]
        with self.assertRaises(ValueError):
            solve(d)

    def test_balance_validation(self):
        from morpheion_agentkit.balance import solve

        d = platform()
        for bad in (
            dict(mu=True),
            dict(mu=-1),
            dict(frames=[0, 1, 3, 4, 5]),
            dict(stride=3),
            dict(bodies={}),
            dict(ends="unknown"),
            dict(band_mm=float("nan")),
            dict(supports=dict(a=dict(points_mm=[[]] * 5, share=[1, 0]))),
        ):
            with self.assertRaises(ValueError):
                solve(dict(d, **bad))
        d["bodies"]["box"]["center_mm"][2] = [0, 0, 1000]
        self.assertIn("nonpositive_normal", solve(d)["stats"]["issues"])


def platform():
    points = np.array([[[-100, -50, 0], [100, -50, 0], [100, 50, 0], [-100, 50, 0]]] * 5, float)
    return dict(
        fps=10,
        frames=[0, 1, 2, 3, 4],
        mu=0.5,
        band_mm=0.25,
        bodies=dict(box=dict(kg=2, center_mm=[[0, 0, 400]] * 5)),
        supports=dict(pad=dict(points_mm=points)),
    )


def run():
    x = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(TestContacts))
    if not x.wasSuccessful():
        raise ValueError("碰撞表自测失败")
    return dict(碰撞测试=x.testsRun)
