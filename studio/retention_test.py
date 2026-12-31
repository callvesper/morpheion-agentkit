"""Same high-resolution stroke, stable material IDs and bounded recovery."""

from copy import deepcopy
from itertools import combinations
import unittest
import numpy as np

from morpheion_agentkit.atelier import component
from morpheion_agentkit.density import material
from morpheion_agentkit.loft import build
from morpheion_agentkit.material_error import difference
from morpheion_agentkit.packet import surface_id, unpack
from morpheion_agentkit.pose import plan, stamp
from morpheion_agentkit.retention import candidate, Choices, material_pairs, retained_rows
from morpheion_agentkit.retopology import Draft
from morpheion_agentkit.review_data import edge_stamp, retention_layer, tickets
from morpheion_agentkit.series import Stack
from morpheion_agentkit.stencil import Transfer
from retention_cli import assemble, options
from topology_accept import example


def sample(point=515, pin=222, height=0.028):
    src, name, ops, pens, control = example("迁移")
    d = Draft(src, name).run(ops, pens, control)
    trial = deepcopy(d.after)
    shape = component(trial, name)["形体"]
    stroke = Stack(build(shape)[0]).stroke(dict(半径=4, 控点=[dict(定位=point, 法向=height)], 保护=[pin]))
    shape["修形"] = [stroke["pen"]]
    trace = {}
    trace["原回传"], _ = d.back(trial, trace=trace)
    return d, trial, trace


class Retention(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d, cls.trial, cls.trace = sample()
        cls.report = {}
        cls.result = candidate(cls.d, cls.trace, 0.001, 24, 57, cls.report, True)
        cls.pair = assemble(cls.d, cls.trial, dict(原笔=stamp(cls.trial)), cls.trace, cls.result)

    def test_budget(self):
        a = self.report
        self.assertEqual(
            [a[k] for k in ("连通区数", "必留点数", "额外过渡点数", "触及原面数", "新增点数")],
            [11, 35, 22, 31, 57],
        )
        self.assertTrue(a["最小范围已证"])
        self.assertGreater(a["补点后最小角度"], 44.9)
        self.assertLess(a["材料面内峰差mm"], 0.001)
        for budget in (34, 56):
            failed = {}
            with self.assertRaisesRegex(ValueError, "上限"):
                candidate(self.d, self.trace, 0.001, 24, budget, failed, True)
            self.assertNotIn("最小范围已证", failed)

    def test_diagonal(self):
        # A point-only test accepts 43; the interior of a transition face violates the limit.
        a = {}
        candidate(self.d, self.trace, 0.001, 24, 200, a, False, 0.01)
        self.assertEqual(a["新增点数"], 43)
        self.assertLess(a["回投峰差mm"], 0.001)
        self.assertGreater(a["材料面内峰差mm"], 0.0015)
        with self.assertRaisesRegex(ValueError, "偏离"):
            difference(4, ((0, 1),), ((0, 1, 2, 3),), ((0, 1, 3), (1, 2, 3)))

    def test_preserved(self):
        p, net, parents, expand, check, ids = self.result
        self.assertEqual((net.n, net.rim), (self.d.original.n + 57, self.d.original.rim))
        self.assertTrue((np.diff(parents) >= 0).all())
        kept = np.r_[np.arange(self.d.original.n), ids]
        np.testing.assert_array_equal(p, self.trace["p"][kept])
        np.testing.assert_allclose(expand.apply(self.d.coarse), self.d.fine[kept], rtol=0, atol=1e-12)
        np.testing.assert_allclose(check.apply(self.d.fine[kept]), self.d.fine, rtol=0, atol=1e-12)
        self.assertEqual(
            plan(self.pair.before, self.pair.prior_control)[2],
            plan(self.pair.after, self.pair.control)[2],
        )
        self.assertEqual(len(self.pair.prior_control["弧线补形"]), 1)

    def test_material_ids(self):
        path = Transfer.from_data(self.pair.transfer.to_data())
        opts = self.pair.retained
        rows, mask, pins = retained_rows(opts, path)
        np.testing.assert_array_equal(np.flatnonzero(mask), rows)
        np.testing.assert_array_equal(pins, [222])
        np.testing.assert_array_equal(path.apply(self.result[0])[rows], self.result[0])
        for changes in (
            dict(补点=list(reversed(opts["补点"]))),
            dict(补点=opts["补点"][1:]),
            dict(硬保护=[-1]),
        ):
            with self.assertRaises(ValueError):
                retained_rows(dict(opts, **changes), path)

    def test_pin(self):
        d, trial, trace = sample(220, 518, 0.001)
        a = {}
        points, _, _, _, back, ids = candidate(d, trace, 0.001, 24, 200, a, True)
        self.assertEqual((a["原超差点数"], a["原失准保护点数"], a["保护回投峰差mm"]), (0, 1, 0))
        self.assertEqual(ids, (518, 616, 617))
        np.testing.assert_array_equal(back.apply(points)[518], trace["p"][518])
        # Exhaust all cheaper choices independently of best-first search.
        ch = Choices(d, material_pairs(d), trace["p"], 24, 0.001)
        for size in (0, 1):
            for others in combinations(set(ch.source) - {518}, size):
                picked = {518, *others}
                self.assertFalse(all(ch.valid(i, picked & ch.by_face[i]) for i in ch.touched(picked)))
        with self.assertRaisesRegex(ValueError, "尚未证明"):
            ch.solve({518}, 200, {}, max_checks=1)

    def test_identity(self):
        d, trial, trace = sample(220, 222, 0.001)
        res = candidate(d, trace, 0.001, 24, 0, {}, False)
        pair = assemble(d, trial, dict(原笔=stamp(trial)), trace, res)
        self.assertEqual(pair.before, trace["原回传"])
        self.assertEqual(pair.prior_control, dict(d.program, 来源=stamp(pair.before)))
        self.assertEqual(res[-1], ())

    def test_fail_closed(self):
        d = deepcopy(self.d)
        d.ops = [dict(操作="优化", 保面=True)]
        with self.assertRaisesRegex(ValueError, "仅支持"):
            candidate(d, self.trace, 0.001, 20, 200, {}, True)
        d.ops = [dict(操作="细分", 保面=False)]
        with self.assertRaises(ValueError):
            material_pairs(d)
        with self.assertRaisesRegex(ValueError, "不能同时"):
            candidate(self.d, self.trace, 0.001, 59, 200, {}, True)
        for args in (
            ["--半径", "5"],
            ["--视角", "0", "3"],
            ["--增点上限", "-1"],
            ["--角下限", "nan"],
            ["--扫段", "1"],
        ):
            with self.assertRaises(ValueError):
                options(args)

    def test_overlay(self):
        p, net, *_ = self.result
        m = material(net, p)
        groups = dict(必留中点=[482], 过渡中点=[443])
        key = surface_id(p, m["f"])
        data = dict(
            类型="补点",
            连边摘要={"补点网": edge_stamp(m["e"])},
            指纹={"补点网": key},
            点组={"补点网": groups},
            回投峰差mm=0.00099,
            限差mm=0.001,
            最小角度=44.0,
        )
        layer = retention_layer(data, m)
        self.assertEqual(layer["peak"], 482)
        self.assertGreater(len(layer["lines"]), 0)
        for t in tickets(groups, "补点网", key):
            self.assertEqual(unpack(t, 1, p, m["f"])["点号"], groups[t["类型"]])
        for stale in (dict(m, e=m["e"][:-1]), dict(m, v=p[::-1])):
            with self.assertRaisesRegex(ValueError, "过期"):
                retention_layer(data, stale)
        for change in (dict(必留中点=[]), dict(过渡中点=[482]), dict(过渡中点=[net.n])):
            with self.assertRaises(ValueError):
                retention_layer(dict(data, 点组={"补点网": dict(groups, **change)}), m)

    def test_minimum_by_enumeration(self):
        """Check the combinatorial search independently of the geometry routines."""
        from collections import defaultdict
        from random import Random

        rng = Random(511982)

        def subsets(ids):
            for n in range(len(ids) + 1):
                for values in combinations(sorted(ids), n):
                    yield frozenset(values)

        class Constraints(Choices):
            def __init__(self, faces, vertices):
                # Each midpoint touches 1–2 faces. A face can depend on up to
                # five points. Optional points can bridge distinct seed groups.
                self.by_face = defaultdict(set)
                self.by_point = {}
                for k in range(vertices):
                    free = [f for f in range(faces) if len(self.by_face[f]) < 5]
                    count = min(len(free), rng.choice((1, 2, 2, 2)))
                    if not count:
                        break
                    self.by_point[k] = set(rng.sample(free, count))
                    for f in self.by_point[k]:
                        self.by_face[f].add(k)
                self.rules = {
                    i: {p for p in subsets(choices) if rng.random() < 0.62 or not p}
                    for i, choices in self.by_face.items()
                }

            def valid(self, i, picks):
                return frozenset(picks) in self.rules[i]

        for _ in range(1200):
            case = Constraints(rng.randrange(2, 10), rng.randrange(3, 12))
            ids = set(case.by_point)
            seeds = set(rng.sample(sorted(ids), rng.randint(0, min(5, len(ids)))))
            cap = rng.randint(len(seeds), len(ids))
            feasible = []
            for extra in subsets(ids - seeds):
                selected = extra | seeds
                if len(selected) > cap:
                    break
                intersections = {f: selected & points for f, points in case.by_face.items()}
                if all(group in case.rules[i] for i, group in intersections.items()):
                    touched = sum(bool(group) for group in intersections.values())
                    feasible.append((len(selected), touched, tuple(sorted(selected))))
            if feasible:
                self.assertEqual(case.solve(seeds, cap, {}), min(feasible)[2])
            else:
                with self.assertRaisesRegex(ValueError, "上限|不能同时"):
                    case.solve(seeds, cap, {})


class LayeredRetention(unittest.TestCase):
    @staticmethod
    def chain(seam):
        """One open triangle or two triangles sharing a UV seam with distinct corner UVs."""
        from morpheion_agentkit.cage import direct

        n = 4 if seam else 3
        p = np.array([[-1., 0, 0], [0, 0, 0], [0, 1, 0], [1, 0, 0]])[:n]
        faces = [[0, 1, 2], [1, 3, 2]][: n - 2]
        uv = (p[np.ravel(faces), :2] + [1, 0]) / 2
        if seam:
            uv[3:, 1] += .5
        src = dict(部件=[dict(名称="试片", 形体=dict(函数面=direct(p, faces, uv=uv)))])
        ops = [dict(操作="切边", 边=e, 保面=True)
               for e in ([[1, 2]], [[1, n], [2, n]], [[1, n + 1]])]
        return Draft(src).run(ops)

    @staticmethod
    def trace(d, values, pins):
        p = d.fine.copy()
        p[d.original.n:, 2] += values
        error = p - d.fine
        return dict(p=p, pins=pins, gap=np.linalg.norm(error, axis=1), residual=error)

    def test_three_levels_exhaustive(self):
        # Each side is an exact fan from a fixed apex. In this independent
        # one-dimensional oracle, the maximum is attained at a dense knot.
        rng = np.random.default_rng(5201)
        for seam in (False, True):
            d = self.chain(seam)
            n = d.original.n
            t = d.fine[:, 1]
            for j in range(96):
                z = rng.integers(-6, 7, 4) * 0.00045
                pins = [n + j % 4] if j % 3 else []
                trace = self.trace(d, z, pins)
                feasible = []
                for mask in range(16):
                    if (mask & 6 and not mask & 1) or (mask & 8 and not mask & 2):
                        continue
                    ids = [n + k for k in range(4) if mask & (1 << k)]
                    knots = sorted([1, 2, *ids], key=t.__getitem__)
                    interpolated = np.interp(t[n:], t[knots], trace["p"][knots, 2])
                    loss = abs(interpolated - z)
                    if loss.max() <= 0.001 and (not pins or loss[j % 4] <= 1e-8):
                        feasible.append((len(ids), tuple(ids)))
                report = {}
                result = candidate(d, trace, 0.001, 0, 4, report, True)
                self.assertEqual(result[-1], min(feasible)[1])
                self.assertEqual(report["加密层数"], 3)
                self.assertLessEqual(report["保护回投峰差mm"], 1e-8)
                self.assertEqual(len(result[1].rim), 1)
                self.assertEqual(result[1].rim[0], 4 if seam else 3 + len(result[-1]))
                if seam:
                    net = result[1]
                    self.assertEqual(int((net.seam & ~net.boundary).sum()), 1 + len(result[-1]))
                    # Original corner field of the second face remains offset by 0.5.
                    expected = net.p[net.a, 1] * .5 + result[2][net.owner] * .5
                    np.testing.assert_array_equal(net.uv[:, 1], expected)
                if result[-1]:
                    with self.assertRaisesRegex(ValueError, "上限"):
                        candidate(d, trace, .001, 0, len(result[-1]) - 1, {}, False)

    def test_interpolated_child(self):
        d = self.chain(True)
        trace = self.trace(d, [0.008, 0.004, 0.004, 0.002], [7])
        report = {}
        result = candidate(d, trace, 0.001, 18, 1, report, True)
        self.assertEqual(result[-1], (4,))
        self.assertEqual(report["免补原待修点"], [5, 6, 7])
        self.assertEqual(report["回投峰差mm"], 0)
        self.assertEqual(result[4].describe(7), [[1, 0.75], [4, 0.25]])
        with self.assertRaisesRegex(ValueError, "不能同时"):
            candidate(d, trace, 0.001, 20, 4, {}, False)
        # A child-only detail forces the whole ancestor chain.
        trial = self.trace(d, [0, 0, 0, 0.004], [])
        self.assertEqual(candidate(d, trial, .001, 0, 4, {}, False)[-1], (4, 5, 7))

    def test_layered_material_and_budget(self):
        from morpheion_agentkit.multilevel import Hierarchy
        from morpheion_agentkit.retention import necessary
        from morpheion_agentkit.review_data import ranked

        src, name, ops, pens, control = example("多级")
        d = Draft(src, name).run(ops, pens, control)
        trial = deepcopy(d.after)
        shape = component(trial, name)["形体"]
        stroke = Stack(build(shape)[0]).stroke(dict(半径=2, 控点=[dict(定位=515, 法向=.009)], 保护=[222]))
        shape["修形"] = [stroke["pen"]]
        trace = {}
        trace["原回传"], _ = d.back(trial, trace=trace)
        ch = Hierarchy(d, trace, .001, 24, .001)
        failures = necessary(ranked(trace, .001), trace, .001)
        audit = {}
        with self.assertRaisesRegex(ValueError, "尚未证明"):
            ch.search(failures, ch.required(failures), 244, audit, max_checks=1)
        self.assertEqual(audit["已验组合数"], 1)
        report = {}
        result = candidate(d, trace, .001, 24, 13, report, True)
        self.assertEqual(report["新增点数"], 13)
        self.assertEqual(report["免补原待修点数"], 22)
        self.assertEqual(report["补点层级"].count(2), 2)
        pair = assemble(d, trial, dict(原笔=stamp(trial)), trace, result)
        path = Transfer.from_data(pair.transfer.to_data())
        rows, _, _ = retained_rows(pair.retained, path)
        np.testing.assert_allclose(path.apply(d.fine[rows]), d.fine, rtol=0, atol=1e-10)
        self.assertEqual(plan(pair.before, pair.prior_control)[2], plan(pair.after, pair.control)[2])
        with self.assertRaisesRegex(ValueError, "摘要"):
            retained_rows(dict(pair.retained, 材料回投摘要="0" * 64), path)
        with self.assertRaisesRegex(ValueError, "上限"):
            candidate(d, trace, .001, 24, 12, {}, False)
