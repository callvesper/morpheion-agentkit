"""The planner sees only previously evaluated rows. The independent reference stays off its path."""

from copy import deepcopy
import unittest

from morpheion_agentkit.density import failures_at
from morpheion_agentkit.pursuit import sample_grid, Schedule
from pose_accept import example
from pose_cli import interpolate, interpolation_grid
from pursuit_cli import audit
from review_cli import options


def grid(n=16, k=1):
    return Schedule([None] + [dict(名称=str(i)) for i in range(1, n * k + 1)], n)


def row(s, index, v):
    return dict(
        名称=s.titles[index],
        旧点法向差度=0,
        新点法向差度=v,
        法向缺测=0,
        法向峰点=12,
        双向峰差mm=v * 0.001,
        映射峰差mm=0.0,
        保留点峰差mm=0.0,
    )


def simulate(s, data, budget, fixed=False, bad=()):
    known = {}

    def measure(ids):
        unseen = set(ids) - known.keys()
        if len(unseen) != len(ids):
            raise AssertionError("重复姿势")
        known.update({i: data[i] for i in ids})
        return [data[i] for i in ids], {s.titles[i] for i in ids if i in bad}

    note = s.walk(measure, budget, fixed)
    return dict(sorted(known.items())), note


class Pursuit(unittest.TestCase):
    def test_flat_topped_bracket(self):
        s = grid()
        ref = {i: row(s, i, 2.0 - (i - 11) ** 2 / 128) for i in s.all}
        found, log = simulate(s, ref, 3)
        self.assertEqual(list(found), [0, 8, 10, 11, 12, 16])
        self.assertEqual(log["每批档数"], [3, 1, 1, 1])
        result = s.summarize(found, ref, True)
        self.assertEqual(result["追峰"]["漏峰项目数"], 0)
        self.assertEqual(result["同预算等分"]["漏峰项目数"], 2)
        self.assertEqual(result["首轮"]["漏峰段项数"], 2)
        self.assertEqual(result["追峰"]["全程"]["映射"]["密采并列档数"], 17)

    def test_missed_local_peak(self):
        s = grid(8, 2)
        ref = {i: row(s, i, {3: 1, 8: 0, 12: 2, 13: 2}.get(i, 0)) for i in s.all}
        base, _ = simulate(s, ref, 0)
        result = s.summarize(base, ref, True)["追峰"]
        self.assertEqual(result["漏峰项目数"], 0)
        self.assertEqual(result["漏峰段项数"], 2)
        self.assertEqual(result["分段"][0]["法向"]["少计"], 1)
        self.assertEqual(result["全程"]["法向"]["密采并列档数"], 2)
        wrong = deepcopy(ref)
        wrong[0]["法向峰点"] += 1
        with self.assertRaisesRegex(ValueError, "不一致"):
            s.summarize(base, wrong, False)

    def test_batches_and_full_budget(self):
        s = grid(32, 4)
        ref = {i: row(s, i, i / 32) for i in s.all}
        allrows, note = simulate(s, ref, 1536)
        fixed, control = simulate(s, ref, 0, True)
        self.assertEqual(allrows, fixed)
        self.assertEqual(fixed, ref)
        self.assertEqual(sum(note["每批档数"]), 129)
        self.assertLessEqual(max(control["每批档数"]), 16)
        self.assertEqual(control["加测记录"], [])
        self.assertEqual(s.summarize(allrows, fixed, False)["追峰"]["漏峰项目数"], 0)

    def test_replay(self):
        s = grid()
        ref = {i: row(s, i, 2 - i * 0.08) for i in s.all}
        chosen, log = simulate(s, ref, 4, bad=[16])
        action = dict(分档=list(chosen.values()), 复测档数=len(chosen))
        failures = [dict(名称="16")]
        self.assertEqual(audit(s, action, failures, 4, False, log), chosen)
        self.assertTrue(log["加测记录"][0][0]["邻档异常"])
        changed = deepcopy(log)
        changed["加测记录"][0][0]["序号"] = 0
        with self.assertRaises(ValueError):
            audit(s, action, failures, 4, False, changed)
        with self.assertRaises(ValueError):
            audit(s, dict(action, 分档=action["分档"][:-1]), failures, 4, False, log)

    def test_rest_alias_and_signed_rotation(self):
        chain = [
            ("静止", {}, {}),
            ("反向", {}, {"乙": [-10.0, 0.0, 0.0]}),
            ("正向", {}, {"乙": [10.0, 0.0, 0.0]}),
        ]
        poses = sample_grid(chain, 8)
        self.assertIsNone(poses[12])
        self.assertEqual(poses[11]["旋转度"]["乙"], [-2.5, 0.0, 0.0])
        s = Schedule(poses, 8)
        ref = {i: row(s, i, float(i)) for i in s.all}
        found, _ = simulate(s, ref, 12)
        self.assertEqual(len(found), 16)
        self.assertNotIn(12, found)
        self.assertEqual(s.summarize(found, ref, True)["追峰"]["漏峰项目数"], 0)

    def test_long_replay(self):
        spec, program = example()
        sequence = interpolation_grid(spec, program, 32)
        self.assertEqual(len(sequence), 65)
        with self.assertRaisesRegex(ValueError, "48"):
            interpolate(spec, program, 32)
        name = "段2·23/32"
        outputs = interpolate(spec, program, 32, only=name)
        self.assertEqual(outputs["复测"], [sequence[55]])
        self.assertEqual(len(interpolate(spec, program, 32, only="静止")["复测"]), 1)
        with self.assertRaisesRegex(ValueError, "指定"):
            interpolate(spec, program, 32, only="其他")
        program["复测"][1]["名称"] = "段1·2/32"
        with self.assertRaisesRegex(ValueError, "冲突"):
            interpolation_grid(spec, program, 32)

    def test_flags(self):
        for flags in (
            ["--密采"],
            ["--加测上限", "5"],
            ["--追峰", "--扫段", "7"],
            ["--追峰", "--档", "段1·2/4"],
            ["--追峰", "--加测上限", "-1"],
            ["--追峰", "--追峰"],
        ):
            with self.assertRaises(ValueError):
                options(flags)
        self.assertEqual(options(["--追峰"])["--扫段"], 8)
        s = grid()
        example_row = dict(row(s, 0, 1), 法向缺测=1)
        self.assertTrue(failures_at(example_row, 0.001, 5))
        self.assertFalse(failures_at(example_row, 0.001, None))

    def test_budgets_and_repeated_rest(self):
        from random import Random

        rng = Random(5103)
        for _ in range(220):
            steps = rng.choice((4, 8, 16, 32))
            length = steps * rng.randint(1, 48)
            budget = rng.randint(0, length)
            samples = [
                None if j % steps and rng.random() < 0.12 else dict(名称=str(j))
                for j in range(1, length + 1)
            ]
            s = Schedule([None, *samples], steps)
            data = {
                i: dict(
                    row(s, i, rng.random()),
                    映射峰差mm=rng.randint(0, 4) * 0.001,
                    法向缺测=int(rng.random() < 0.01),
                )
                for i in s.all
            }
            bad = {i for i in s.all if rng.random() < 0.02}
            actual, log = simulate(s, data, budget, bad=bad)
            self.assertEqual(len(actual), min(len(s.all), len(s.base) + budget))
            self.assertLessEqual(max(log["每批档数"]), 16)
            issues = [dict(名称=s.titles[i]) for i in bad if i in actual]
            action = dict(分档=list(actual.values()), 复测档数=len(actual))
            self.assertEqual(audit(s, action, issues, budget, False, log), actual)
            report = s.summarize(actual, data, True)
            for key in ("漏峰项目数", "漏峰段项数"):
                self.assertLessEqual(report["追峰"][key], report["首轮"][key])


class ReservedTests(unittest.TestCase):
    def test_spread_without_flat_dilution(self):
        from morpheion_agentkit.segmented import Segmented

        s = Segmented(grid(4, 5).grid, 4)
        data = {i: row(s, i, 0 if i < 8 else (i - 8) ** 2) for i in s.all}
        selected, log = simulate(s, data, 3)
        self.assertEqual({r["段"] for r in log["加测记录"][0]}, {3, 4, 5})
        self.assertEqual(len(selected), 14)
        # If we have enough slots for all varying intervals, measure them all.
        selected, _ = simulate(s, data, 6)
        self.assertTrue(set(range(8, 21)) <= selected.keys())
        self.assertEqual(selected, simulate(s, data, 6)[0])

    def test_contact_replay_and_no_future_reads(self):
        from morpheion_agentkit.segmented import Segmented, contact_hint

        s = Segmented(grid(4).grid, 4)
        data = {i: row(s, i, 1) for i in s.all}

        def at(x):
            return {"邻件": dict(间距mm=abs(x) - 2, 相对中心mm=[x, 0, 0])}

        s.contacts = {"静止": at(9), "2": at(3), "4": at(-3)}
        self.assertIsNone(contact_hint(at(3), at(3.00001)))
        self.assertIsNone(contact_hint({}, at(3)))
        selected, log = simulate(s, data, 1)
        self.assertEqual(list(selected), [0, 2, 3, 4])
        self.assertTrue(log["加测记录"][0][0]["接触提示"]["中心换侧"])
        # The newly measured sample cannot influence the choice which requested it.
        hints = dict(s.contacts)
        hints["3"] = at(7)
        action = dict(分档=list(selected.values()), 复测档数=4, 逐档间距=hints)
        self.assertEqual(audit(s, action, [], 1, False, log), selected)
        hints["4"] = at(3)
        with self.assertRaisesRegex(ValueError, "轨迹"):
            audit(s, action, [], 1, False, log)
        del hints["3"]
        with self.assertRaisesRegex(ValueError, "间距"):
            audit(s, action, [], 1, False, log)

    def test_endpoint_and_gate(self):
        from morpheion_agentkit.segmented import Segmented

        s = Segmented(grid(8).grid, 8)
        vals = [1., .9, .8, .7, .6, .7, .9, 1.3, 1.2]
        data = {i: row(s, i, v) for i, v in enumerate(vals)}
        selected, log = simulate(s, data, 2)
        self.assertTrue(log["加测记录"][1][0]["端点复查"])
        self.assertIn(7, selected)
        for flags in (["--分段"], ["--追峰", "--分段", "--分段"]):
            with self.assertRaises(ValueError):
                options(flags)
        self.assertTrue(options(["--追峰", "--分段"])["--分段"])

    def test_varying_budgets_and_rest(self):
        from morpheion_agentkit.segmented import Segmented
        from random import Random

        rng = Random(5202)
        for _ in range(128):
            n = rng.choice((4, 8, 16, 32))
            length = rng.randint(1, 12) * n
            poses = [None] + [None if rng.random() < .1 else dict(名称=str(j)) for j in range(1, length+1)]
            s = Segmented(poses, n)
            data = {i: row(s, i, rng.random()) for i in s.all}
            budget = rng.randrange(0, length + 1)
            actual, log = simulate(s, data, budget)
            self.assertEqual(len(actual), min(len(s.all), len(s.base) + budget))
            self.assertLessEqual(max(log["每批档数"]), 16)
            action = dict(分档=list(actual.values()), 复测档数=len(actual),
                          逐档间距={s.titles[i]: {} for i in actual})
            self.assertEqual(audit(s, action, [], budget, False, log), actual)


class ElevatedSegments(unittest.TestCase):
    def test_two_sides_of_a_high_band(self):
        from morpheion_agentkit.segmented import Segmented

        # A slowly oscillating lead-in followed by one elevated segment.
        # The hidden pulse is placed on either side after the primary rows.
        for reverse in (False, True):
            s = Segmented(grid(8, 9).grid, 8)
            values = [0.12 + 0.05 * ((i // 4) % 3) if i < 64 else 0.99 for i in s.all]
            if reverse:
                values.reverse()
            edge = 0 if reverse else 64
            events = []
            for pulse in (1, 3, 5, 7):
                data = {i: row(s, i, 1.25 if i == edge + pulse else values[i]) for i in s.all}
                actual, log = simulate(s, data, 12)
                self.assertEqual(len(actual), len(s.base) + 12)
                self.assertIn(edge + pulse, actual)
                self.assertTrue(any(r["高位相邻"] for r in log["加测记录"][0]))
                events.append(log["加测记录"][0])
            self.assertEqual(events, [events[0]] * len(events))

    def test_flat_and_transient(self):
        from morpheion_agentkit.segmented import Segmented

        s = Segmented(grid(8, 6).grid, 8)
        data = {i: row(s, i, 1.0 + i * 0.00001) for i in s.base}
        self.assertFalse(s.elevated(data))
        data = {i: row(s, i, 1.0 if i == 16 else 0.4) for i in s.base}
        self.assertFalse(s.elevated(data))
        for i in (8, 12):
            data[i] = row(s, i, 1.0)
        self.assertIn("法向", s.elevated(data))
        s.contacts = {
            "24": {"部件": {"间距mm": 0.1, "相对中心mm": [1, 0, 0]}},
            "28": {"部件": {"间距mm": 0.1, "相对中心mm": [-1, 0, 0]}},
        }
        self.assertEqual(s.choose(data, 1, 0)[0]["序号"], 26)
