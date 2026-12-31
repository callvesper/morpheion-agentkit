"""Sewn-surface, motion and fail-closed fixture suite."""

import copy
import unittest

import numpy as np

from cloth_cli import command, example
from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.cloth_contact import Spheres, closest
from morpheion_agentkit.cloth_motion import simulate
from morpheion_agentkit.core import check


def strip():
    return dict(
        名称="方片",
        厚度mm=0.5,
        裁片=[
            dict(
                名称="左", 引导=[[[x, 0, z] for x in (0.0, 5.0, 10.0)] for z in (10.0, 5.0, 0.0)], 固定行=1
            )
        ],
    )


def aligned():
    d = strip()
    d["裁片"].append(
        dict(名称="右", 引导=[[[x, 0, z] for x in (10.0, 15.0, 20.0)] for z in (10.0, 5.0, 0.0)], 固定行=1)
    )
    d["缝合"] = [dict(甲=["左", "右"], 乙=["右", "左"])]
    return d


def turn():
    t = np.linspace(0.0, 2 * np.pi, 25)
    grid = [
        np.column_stack((r * np.sin(t), -r * np.cos(t), np.full(len(t), z))).round(8).tolist()
        for z, r in ((54.0, 10.0), (37.0, 12.0), (16.0, 19.0), (0.0, 22.0))
    ]
    panel = dict(名称="单片", 引导=grid, 加密=[3, 2], 固定行=1, 褶形=[dict(振幅mm=1.8, 波数=6)])
    return dict(名称="筒片", 厚度mm=0.18, 裁片=[panel], 缝合=[dict(甲=["单片", "左"], 乙=["单片", "右"])])


class Test(unittest.TestCase):
    def test_open_relax(self):
        from cloth_cli import relaxation

        form, recipe = relaxation()
        fabric = Cloth(form)
        seq, r = simulate(fabric, recipe)
        self.assertGreater(r["原始应变峰值"], 0.50)
        self.assertLess(r["应变峰值"], 0.12)
        self.assertEqual(r["固定峰差mm"], 0.0)
        self.assertEqual(r["首尾峰差mm"], 0.0)
        for skin, goal in zip(seq, recipe["帧"], strict=True):
            i = fabric.idx["披片"][:3]
            np.testing.assert_array_equal(skin[i], np.asarray(goal["内面mm"])[i])
            np.testing.assert_allclose(np.linalg.norm(skin[fabric.n :] - skin[: fabric.n], axis=1), 0.23)

    def test_moving_frame(self):
        from morpheion_agentkit.cloth_relax import Relax

        c = Cloth(strip())
        target = c.rest.copy()
        target[-2] += np.array((0.0, 1.0, -1.0))
        m = np.array([[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        d = np.array([-22.0, 4.0, 18.0])
        run = Relax(c, {})
        a, _ = run.solve(target)
        b, _ = run.solve(target @ m.T + d)
        np.testing.assert_allclose(a @ m.T + d, b, atol=1.0e-10)
        t = c.rest @ m.T + d
        np.testing.assert_array_equal(run.solve(t)[0], t)
        self.assertFalse(np.shares_memory(a, target))

    def test_protect_and_fail(self):
        from morpheion_agentkit.cloth_relax import Relax

        c = Cloth(strip())
        for bad in (
            {"保护行": 3},
            {"保护行": 0},
            {"保形": 0.0},
            {"迭代": True},
            {"应变上限": float("nan")},
            {"漏项": False},
        ):
            with self.assertRaises(ValueError):
                Relax(c, bad)
        for invalid in (aligned(), turn()):
            with self.assertRaisesRegex(ValueError, "无缝单片"):
                Relax(Cloth(invalid), {})
        dirty = c.rest.copy()
        dirty[-2, 2] -= 2.0
        old = dirty.copy()
        for cfg in ({"位移上限mm": 0.02}, {"应变上限": 0.001}):
            with self.assertRaisesRegex(ValueError, "超过上限"):
                Relax(c, cfg).solve(dirty)
        np.testing.assert_array_equal(dirty, old)
        dirty[1] = dirty[0]
        with self.assertRaises(ValueError):
            Relax(c, {}).solve(dirty)
        dirty[1, 1] = float("nan")
        with self.assertRaises(ValueError):
            Relax(c, {}).solve(dirty)

    def test_rewrite(self):
        from morpheion_agentkit.cloth_relax import fit

        edited = strip()
        edited["裁片"][0]["引导"][-1][1][2] -= 2.0
        original = copy.deepcopy(edited)
        cloth, data, stats = fit(strip(), edited)
        self.assertEqual(edited, original)
        self.assertLess(stats["结果"]["峰值"], 0.04)
        np.testing.assert_array_equal(cloth.rest, Cloth(data).rest)
        for bad in (0, 2):
            edited["裁片"][0]["固定行"] = bad
            with self.assertRaises(ValueError):
                fit(strip(), edited)
        with self.assertRaisesRegex(ValueError, "改善"):
            fit(strip(), strip())

    def test_relax_payload(self):
        from cloth_cli import relaxation

        raw, motion = relaxation()
        c = Cloth(raw)
        motion["帧"] = motion["帧"][:2]
        for extra in (dict(错误=True), dict(保护间隙mm=0.2), dict(帧=motion["帧"][:1])):
            with self.assertRaises(ValueError):
                simulate(c, dict(motion, **extra))
        pose = motion["帧"][0]
        for broken in (dict(pose, 障碍球=[]), dict(内面mm=[]), dict(内面mm=pose["内面mm"][:-1])):
            with self.assertRaisesRegex(ValueError, "第 2 帧"):
                simulate(c, dict(motion, 帧=[pose, broken]))

    def test_fixed_count(self):
        from morpheion_agentkit.cloth_relax import Relax

        raw = strip()
        raw["裁片"][0].update(固定行=2, 加密=[3, 1])
        c = Cloth(raw)
        run = Relax(c, {})
        self.assertEqual(run.n, 4)
        with self.assertRaisesRegex(ValueError, "保护行"):
            Relax(c, {"保护行": 3})
        raw["裁片"][0].update(固定行=3)
        with self.assertRaisesRegex(ValueError, "自由行"):
            Relax(Cloth(raw), {})

    def test_shell(self):
        s = Cloth(strip())
        self.assertEqual((s.n, len(s.faces)), (9, 16))
        np.testing.assert_allclose(s.skin[s.n :, 1], -0.5)
        e = np.column_stack((s.faces.ravel(), np.roll(s.faces, -1, axis=1).ravel()))
        before = set(map(tuple, e.tolist()))
        self.assertEqual(len(e), len(before))
        self.assertEqual(before, {(j, i) for i, j in before})
        self.assertEqual(s.uv.shape, (16, 4, 2))

    def test_sheet(self):
        r = strip()
        r.update(厚度mm=0.0, 间隙mm=2.0)
        q = Cloth(r)
        np.testing.assert_allclose(q.rest[:, 1], -2.0)
        self.assertEqual(len(q.faces), 4)
        r["裁片"][0]["反面"] = True
        np.testing.assert_allclose(Cloth(r).rest[:, 1], 2.0)

    def test_seam(self):
        c = Cloth(aligned())
        self.assertEqual((c.n, c.pin.sum(), len(c.boundary)), (15, 5, 12))
        np.testing.assert_equal(c.idx["左"][:, -1], c.idx["右"][:, 0])

    def test_slit(self):
        r = aligned()
        r["缝合"] = [dict(甲=["左", "右", 0, 1], 乙=["右", "左", 0, 1])]
        r["裁片"][1]["引导"][-1][0][0] = 11.0
        c = Cloth(r)
        self.assertEqual(c.n, 16)
        self.assertNotEqual(c.idx["左"][-1, -1], c.idx["右"][-1, 0])

    def test_duplicate(self):
        r = aligned()
        r["缝合"] *= 2
        with self.assertRaisesRegex(ValueError, "重复"):
            Cloth(r)

    def test_seam_direction(self):
        r = aligned()
        r["裁片"][0]["反面"] = True
        with self.assertRaisesRegex(ValueError, "偏差"):
            Cloth(r)

    def test_pin_mismatch(self):
        r = aligned()
        r["裁片"][1]["引导"][0][0][0] += 0.01
        with self.assertRaisesRegex(ValueError, "固定点"):
            Cloth(r)
        r["裁片"][1]["固定行"] = 0
        c = Cloth(r)
        np.testing.assert_allclose(c.rest[c.idx["左"][0, -1]], [10.0, 0.0, 10.0])

    def test_loop(self):
        c = Cloth(turn())
        self.assertEqual(c.n, 480)
        self.assertEqual(len(c.boundary), 96)
        self.assertEqual(c.pin.sum(), 48)
        np.testing.assert_allclose(np.linalg.norm(c.skin[c.n :] - c.rest, axis=1), 0.18)

    def test_pin_cache(self):
        spec, _ = example()
        c = Cloth(spec)
        spec["裁片"][0]["引导"][2][2][1] -= 2.0
        self.assertGreater(np.max(abs(c.rest - Cloth(spec).rest)[c.pin]), 0.008)
        spec["固定基准mm"] = c.rest[c.pin].tolist()
        np.testing.assert_array_equal(c.rest[c.pin], Cloth(spec).rest[c.pin])

    def test_offset(self):
        r = strip()
        r["修正mm"] = [[5, 0.0, 0.15, 0.0]]
        q = Cloth(r)
        self.assertAlmostEqual(q.rest[5, 1], 0.15)
        for row in ([[0, 0, 0, 0]], [[20, 0, 0, 0]], [[4, 1.0, 0, 0]] * 2):
            with self.assertRaises(ValueError):
                Cloth(dict(r, 修正mm=row))

    def test_fields(self):
        for data in (
            dict(名称=""),
            dict(厚度mm=-0.1),
            dict(厚度mm=0.00001),
            dict(裁片=[]),
            dict(间隙mm=True),
            dict(未知=1),
            dict(缝合=[None]),
            dict(固定基准mm=[]),
        ):
            with self.assertRaises(ValueError):
                Cloth(dict(strip(), **data))
        for data in (
            dict(名称=" "),
            dict(反面=1),
            dict(加密=[1, True]),
            dict(固定行=4),
            dict(引导=[[[0, 0, 0]]]),
            dict(褶形=[dict(波数=4, 振幅mm=2)]),
        ):
            d = strip()
            d["裁片"][0].update(data)
            with self.assertRaises(ValueError):
                Cloth(d)

    def test_collapse(self):
        r = strip()
        r["裁片"][0]["引导"][1][1] = [5.0, 0.0, 11.0]
        with self.assertRaises(ValueError):
            Cloth(r)

    def test_fold_mismatch(self):
        r = aligned()
        r["裁片"][0]["褶形"] = [dict(振幅mm=0.5, 波数=0.0, 起相度=90)]
        with self.assertRaisesRegex(ValueError, "褶高"):
            Cloth(r)

    def test_contact_modes(self):
        face = np.array([[[0.0, 0.0, 0.0], [12.0, 0.0, 0.0], [0.0, 12.0, 0.0]]])
        for point, want in (
            ([3.0, 3.0, 2.0], [3.0, 3.0, 0.0]),
            ([4.0, -2.0, 1.0], [4.0, 0.0, 0.0]),
            ([-3.0, -2.0, 0.0], [0.0, 0.0, 0.0]),
            ([7.0, 7.0, 0.0], [6.0, 6.0, 0.0]),
        ):
            q, w = closest(face, np.array(point))
            np.testing.assert_allclose(q[0], want)
            self.assertAlmostEqual(w.sum(), 1.0)
            self.assertGreaterEqual(w.min(), 0.0)

    def test_triangle_interior(self):
        d = strip()
        d["厚度mm"] = 0.0
        c = Cloth(d)
        ball = np.array([[2.0, 0.3, 3.0, 0.8]])
        self.assertTrue((np.linalg.norm(c.rest - ball[0, :3], axis=1) > 0.8).all())
        spheres = Spheres(c, 0.01)
        p = c.rest.copy()
        with self.assertRaisesRegex(ValueError, "侵入"):
            spheres.push(p, ball, measure=True)
        for _ in range(18):
            if not spheres.push(p, ball):
                break
        spheres.push(p, ball, measure=True)
        self.assertGreaterEqual(spheres.minimum, -1.0e-7)
        np.testing.assert_array_equal(p[c.pin], c.rest[c.pin])

    def test_blocked(self):
        c = Cloth(strip())
        row = dict(障碍球=[[5.0, 0.2, 10.0, 0.7]])
        with self.assertRaisesRegex(ValueError, "固定区"):
            simulate(c, dict(帧=[row, {}]))

    def test_budget(self):
        c = Cloth(strip())
        for d in (
            dict(迭代=0),
            dict(收尾帧=2),
            dict(抗剪=1.5),
            dict(帧=[{}, dict(障碍球=[[1, 2, 3, -1]])]),
        ):
            with self.assertRaises(ValueError):
                simulate(c, dict({"帧": [{}, {}]}, **d))

    def test_strain(self):
        c = Cloth(strip())
        with self.assertRaisesRegex(ValueError, "应变"):
            simulate(c, dict(迭代=1, 应变上限=0.001, 帧=[{}, dict(位移mm=[3.0, 0.0, 0.0])]))

    def test_contact_return(self):
        c = Cloth(strip())
        first = dict(障碍球=[[2.0, 1.0, 1.0, 0.9]])
        motion = dict(帧=[first, dict(位移mm=[0.5, 0.75, 0]), first], 收尾帧=1)
        points, report = simulate(c, motion)
        self.assertEqual(report["首尾峰差mm"], 0.0)
        self.assertGreater(np.max(abs(points[0] - c.skin)), 0.1)
        np.testing.assert_array_equal(points[0], points[-1])

    def test_moving_obstacle(self):
        s, d = example()
        c = Cloth(s)
        p, report = simulate(c, d)
        self.assertEqual(report["固定峰差mm"], 0.0)
        self.assertLess(report["应变峰值"], 0.032)
        self.assertGreater(report["滞后峰值mm"], 1.0)
        self.assertEqual(report["首尾峰差mm"], 0.0)
        self.assertEqual(sum(x["余隙mm"] < 0.01 for x in report["分帧"]), 12)
        unsafe = copy.deepcopy(d)
        for frame in unsafe["帧"]:
            frame.pop("障碍球")
        q, _ = simulate(c, unsafe)
        self.assertGreater(np.max(abs(p - q)), 0.1)

    def test_shared_diagonal(self):
        item = Cloth(turn())
        n = len(item.q)
        loops = item.faces
        np.testing.assert_array_equal(loops[:n, ::2] - item.n, loops[n : n * 2, ::2])
        np.testing.assert_array_equal(item.uv[:n, ::2], item.uv[n : n * 2, ::2])

    def test_rings(self):
        from morpheion_agentkit.cloth_radial import Rings, tension

        ring = Rings([1.0, 2.0, 0.0], [0.0, 0.0, 2.0], [0.0, -1.0, 0.0], [0.0, 1.0, 2.0], 8)
        sample = np.full((3, 8), 2.0)
        sample[1, 0] = 7.0
        field = tension(sample, 1.0, 2.0, 0)
        np.testing.assert_array_equal(field[1], [7.0, 5.0, 3.0, 2.0, 2.0, 2.0, 3.0, 5.0])
        np.testing.assert_array_equal(field[:, 0], [6.0, 7.0, 6.0])
        np.testing.assert_allclose(
            ring.sample(field, 1.0, [-np.pi / 8.0, np.pi / 8.0, 2 * np.pi]), [6.0, 6.0, 7.0]
        )
        np.testing.assert_allclose(ring.xyz(1.0, 0.0, 3.0), [1.0, -1.0, 1.0])
        field[1, 7] = np.nan
        with self.assertRaisesRegex(ValueError, "未命中"):
            ring.sample(field, 1.0, -np.pi / 8.0)
        with self.assertRaises(ValueError):
            ring.sample(field, 3.0, 0.0)

    def test_spread(self):
        from morpheion_agentkit.cloth_pressure import Scatter

        c = Cloth(strip())
        step = Scatter(c.rest, 5.0)
        d = np.tile([0.2, 0.8, -2.0], (c.n, 1))
        np.testing.assert_allclose(step.at(d), d, atol=1.0e-12)
        d *= 0.0
        d[4, 0] = 3.0
        spread = Scatter(c.rest, 15.0).at(d)
        self.assertTrue(np.all((spread[:, 0] > 0.0) & (spread[:, 0] < 3.0)))

    def test_overlapping_start(self):
        s, trial = example()
        trial["帧"] = [trial["帧"][i] for i in (0, 1, -1)]
        trial["收尾帧"] = 1
        for frame in trial["帧"]:
            frame["障碍球"][0][1] = -41.8 + 1.85 * frame["旋转度"][0] / 0.7
        c = Cloth(s)
        p, report = simulate(c, trial)
        self.assertGreater(float(abs(p[0] - c.skin).max()), 1.0)
        np.testing.assert_array_equal(p[0], p[-1])

    def test_whole_triangle_counterexample(self):
        from morpheion_agentkit.cloth_clearance import clearance, tessellations
        from recut_examples import face_example

        spec, _ = face_example()
        cloth = Cloth(spec)
        body = Ball()
        f = tessellations(cloth.faces)
        report = clearance(body, cloth.skin, f, 1.2)
        self.assertGreater(report["顶点最小有向距mm"], 6.0)
        self.assertLess(report["采样最小有向距mm"], -2.9)
        self.assertEqual(report["细分层"], 1)
        np.testing.assert_allclose(
            np.array(report["重心"]) @ cloth.skin[f[report["定位面"]]], report["位置mm"]
        )

    def test_bounds(self):
        from morpheion_agentkit.cloth_clearance import cover

        # The distance to a plane has an exact minimum on any triangle lying on one side.
        p = np.random.default_rng(71).normal(size=(128, 3, 3))
        p[:, :, 2] += 4.0
        d = p[:, :, 2]
        r = cover(p, d)
        self.assertTrue((r <= d.min(1) + 1e-10).all())
        self.assertTrue((r >= 0.0).all())

    def test_inconclusive(self):
        from morpheion_agentkit.cloth_clearance import clearance
        from recut_examples import face_example

        p = Cloth(face_example()[0])
        for spec, status in [(dict(levels=0), "细分未决"), (dict(limit=32), "预算未决")]:
            report = clearance(Ball(), p.skin, p.tri, 1.0, **spec)
            self.assertFalse(report["通过"])
            self.assertEqual(report["结论"], status)
        with self.assertRaises(ValueError):
            clearance(Ball(), p.skin, p.tri, 1.0, limit=12)

    def test_whole_solve(self):
        from morpheion_agentkit.cloth_clearance import relieve
        from recut_examples import face_example

        piece = Cloth(face_example()[0])
        original = piece.rest.copy()
        new, log = relieve(piece, original, Ball(), 1.2, radius=42.0)
        self.assertTrue(log["改后"]["通过"])
        self.assertGreaterEqual(log["改后"]["绝对间距下界mm"], 1.2)
        np.testing.assert_array_equal(new[piece.pin], original[piece.pin])
        for changes in [
            dict(rounds=0),
            dict(free=np.zeros(piece.n)),
            dict(radius=0.1),
            dict(budget=0.01),
            dict(levels=-1),
        ]:
            with self.assertRaises(ValueError):
                relieve(piece, original, Ball(), 1.0, **changes)
        np.testing.assert_array_equal(original, piece.rest)

    def test_grade(self):
        from morpheion_agentkit.cloth_grade import EaseField
        from recut_examples import ease_example

        raw, data = ease_example()
        before = Cloth(raw)
        copy, stats = EaseField(data).tailor(raw)
        after = Cloth(copy)
        self.assertGreater(stats["最大放量mm"], 4.9)
        self.assertGreater(stats["改动点数"], 100)
        np.testing.assert_array_equal(before.rest[before.pin], after.rest[before.pin])
        np.testing.assert_array_equal(before.faces, after.faces)
        np.testing.assert_array_equal(before.rest[:, 2], after.rest[:, 2])
        frozen, _ = EaseField(data).tailor(raw, influence=np.zeros(before.n))
        np.testing.assert_array_equal(Cloth(frozen).rest, before.rest)

    def test_refused_grade(self):
        from morpheion_agentkit.cloth_grade import EaseField
        from recut_examples import ease_example

        raw, data = ease_example()
        for params in [
            dict(限移mm=1.0),
            dict(过渡mm=[50.0, 50.0]),
            dict(原半径mm=[[0.0] * 36] * 15),
            dict(原半径mm=[[float("nan")] * 36] * 15),
            dict(首向=[0.0, 0.0, 1.0]),
            dict(只放宽=1),
        ]:
            with self.assertRaises(ValueError):
                EaseField(dict(data, **params)).tailor(raw)
        raw["裁片"][0]["固定行"] = 4
        with self.assertRaisesRegex(ValueError, "固定行"):
            EaseField(data).tailor(raw)

    def test_shell_routing(self):
        a, rc = command(["--示例", "--放量"])
        self.assertEqual(rc, 0)
        replay, rc = command([a["原片"], "--放量", a["参数"]])
        self.assertEqual(a["配方"], replay["配方"])
        for args in [["--示例", "--放量", "--整面"], ["-", "--整面", "-"]]:
            with self.assertRaises(ValueError):
                command(args)


class Ball:
    # Analytic reference independent of Blender tessellation.
    def __init__(self):
        self.tree = self
        self.p = np.array([[0.0, 0.0, -5.0]])

    def find_nearest(self, x):
        v = np.asarray(x) - self.p[0]
        length = np.linalg.norm(v)
        n = v / length
        return self.p[0] + 8.0 * n, n, 0, abs(length - 8.0)


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Test)
    )
    check(result.wasSuccessful(), "裁片自测未通过")
    return dict(裁片自测项=result.testsRun)


def verify():
    import json

    grade, _ = command(["--示例", "--放量", "--工程"])
    whole, _ = command(["--示例", "--整面"])
    replay, _ = command([whole["原片"], "--整面", whole["参数"]])
    log = whole["冷开"]
    check(
        replay["复用"]
        and replay["冷开"] == log
        and log["改前"]["顶点最小有向距mm"] > 6.0
        and log["改前"]["采样最小有向距mm"] < 0.0
        and log["整面读回"]["通过"]
        and log["保护点峰差mm"] == 0.0
        and log["撤回一致"]
        and log["再做一致"]
        and grade["放量"]["最大放量mm"] >= 4.9,
        "改衣复验未通过",
    )
    closed, rc = command([json.dumps(turn()), "--工程"])
    check(rc == 0 and closed["冷开"]["缝边离开mm"] == 0.0, "筒片冷开失败")
    a, rc = command(["--示例", "--动态", "--工程"])
    b, _ = command([a["配方"], "--动态", a["动态文件"], "--工程"])
    check(
        rc == 0
        and b["复用"]
        and a["冷开"] == b["冷开"]
        and a["冷开"]["求值三角面至球间隙mm"] >= 0.1499
        and a["动态"]["首尾峰差mm"] == 0.0,
        "裁片动态回放失败",
    )
    fitted, _ = command(["--示例", "--松弛", "--工程"])
    sample = fitted["冷开"]
    check(
        sample["帧数"] == 17
        and sample["松弛固定峰差mm"] < 0.0001
        and sample["自身相穿对"] == 0
        and fitted["动态"]["应变峰值"] < 0.12
        and fitted["动态"]["原始应变峰值"] > 0.50,
        "松弛试件不符",
    )
    return dict(
        放量=grade["放量"],
        整面=log,
        整面工程=whole["工程"],
        松弛=sample,
        松弛动态=fitted["动态"],
        闭合筒片=closed["冷开"],
        双片弧摆=a["冷开"],
        动态=a["动态"],
        工程=a["工程"],
        复用一致=True,
    )


def desktop():
    from adaptive_desktop import run as start

    return start(review=("裁片", example()[0], ("引导", "重塑", "复原", "避让", "面间原形", "面间避让")))
