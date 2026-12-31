"""Recipe tests on disconnected local studies only. No scene or model reads."""

import copy
from unittest import TestCase, main

import numpy as np

from morpheion_core.atelier import change, component, probe, samples
from morpheion_core.loft import build

BENT = dict(路径=[[0, 0, 0, 24, 28], [20, 0, 80, 36, 42], [58, 25, 132, 33, 36]], 分段=10, 环点=32)


class DeclaredPairs(TestCase):
    def test_rules_require_distinct_known_parts(self):
        from loft_intersections import split
        raw = dict(部件=[dict(名称=name, 形体=BENT) for name in ("Plate", "Pin")])
        ok = dict(a="Pin", b="Plate")
        orig = copy.deepcopy(raw)
        shape, rules = split(dict(raw, allowed_intersections=[ok]))
        self.assertEqual(shape, orig)
        self.assertEqual(rules[frozenset(["Plate", "Pin"])], ok)
        cases = [None, {}, [], [ok, dict(a="Plate", b="Pin")], [dict(a="Pin", b="Pin")],
                 [dict(a="Unknown", b="Plate")], [dict(a="", b="Pin")], [dict(a=[], b="Pin")],
                 [dict(ok, max_intersections=True)], [dict(ok, max_intersections=-1)],
                 [dict(ok, max_intersections=1.5)], [dict(ok, unknown=True)]]
        for rules in cases:
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                split(dict(raw, allowed_intersections=rules))
        with self.assertRaises(ValueError):
            split(dict(BENT, allowed_intersections=[ok]))

    def test_static_edit_preserves_rules(self):
        from cli import main
        from morpheion_core import json_io
        spec = dict(a="Pin", b="Plate", max_intersections=12)
        raw = dict(部件=[dict(名称=name, 形体=BENT) for name in ("Plate", "Pin")],
                   allowed_intersections=[spec])
        args = ["放样", json_io.public_dumps(raw)]
        result, rc = main(args)
        self.assertEqual((rc, result["intersections_checked"]), (0, False))
        result, rc = main(args + ["--配方"])
        self.assertEqual((rc, result), (0, raw))

    def test_legacy_crossings(self):
        from morpheion_core import json_io
        old = '{"$named":[["交叉对",42]]}'
        self.assertEqual(json_io.external(json_io.loads(old)), dict(crossing_pairs=42))
        with self.assertRaises(ValueError):
            json_io.loads('{"crossing_pairs":1,"$named":[["交叉对",42]]}')
        with self.assertRaises(ValueError):
            json_io.loads('{"$named":[["截面",[]]]}')


class Sweeps(TestCase):
    def test_orthogonal(self):
        mesh, report = build(BENT)
        self.assertEqual(report["放样最大误差mm"], 0)
        self.assertEqual(report["开口数"], 2)
        rings = mesh["v"].reshape(-1, 32, 3)
        for i, axis in enumerate(mesh["轴"]):
            self.assertLess(np.ptp(rings[i] @ axis), 1e-8)
        self.assertTrue(np.allclose(rings[::10].mean(1), np.array(BENT["路径"])[:, :3]))
        self.assertTrue(np.all(np.einsum("ij,ij->i", mesh["宽向"][:-1], mesh["宽向"][1:]) > 0))
        self.assertGreater(report["最小纵向推进mm"], 0)

    def test_beyond_vertical(self):
        curved = [
            [0, 0, 0, 5, 9],
            [10, 0, 30, 5, 9],
            [40, 0, 40, 5, 9],
            [70, 0, 25, 5, 9],
            [80, 0, 0, 5, 9],
        ]
        mesh, info = build(dict(路径=curved, 宽向=[0, 1, 0], 封口=True))
        self.assertEqual(info["开口数"], 0)
        self.assertTrue(np.allclose(mesh["宽向"], [0, 1, 0]))
        self.assertTrue(np.allclose(mesh["轴"][-1], np.array([10, 0, -25]) / np.hypot(10, 25)))

    def test_straight_match(self):
        rows = [[0, 10, 12], [25, 19, 20], [60, 11, 13]]
        a, _ = build(dict(截面=rows))
        b, _ = build(dict(路径=[[0, 0, *row] for row in rows]))
        np.testing.assert_allclose(a["v"], b["v"], atol=1e-10)
        self.assertEqual(a["faces"], b["faces"])

    def test_wave_and_pin(self):
        basic = dict(BENT, 起伏=[dict(波数=4, 径向=[0, 1, 0], 相位=0)])
        before, info = build(basic)
        self.assertEqual(info["起伏后宽深mm"][1], [38.0, 44.0])
        for n in (32, 64):
            raw = dict(
                basic,
                环点=n,
                修形=dict(
                    半径=14,
                    控点=[dict(定位=dict(截面=1, 角度=90), 局部位移=[0.1, 0, 0])],
                    保护=[dict(截面=1, 角度=135)],
                ),
            )
            original = copy.deepcopy(raw)
            edited, r = build(raw)
            point = 10 * n + n // 4
            self.assertEqual(r["修形"]["控点"][0]["点"], point)
            self.assertEqual(raw, original)
            np.testing.assert_allclose(
                edited["v"][point] - before["v"][328], before["深向"][10] * 0.1, atol=1e-6
            )
            self.assertEqual(r["修形"]["最大目标误差mm"], 0)
            self.assertFalse(r["修形"]["翻面或垂直"])

    def test_rejections(self):
        for raw in (
            dict(BENT, 路径=[[0, 0, 1, 3, 4], [0, 0, 1, 4, 5]]),
            dict(BENT, 路径=[[0, 0, 0, 10, 10], [0, 0, 4, 10, 10], [0, 0, 0, 10, 10]]),
            dict(BENT, 路径=[[0, 0, 0, 20, 20], [0, 0, 3, 20, 20], [3, 0, 3, 20, 20]]),
            dict(BENT, 宽向=[0, 0, 0]),
            dict(BENT, 截面=[[0, 10, 10], [1, 10, 10]]),
            dict(BENT, 起伏=[dict(波数=40, 径向=[1, 2, 1])]),
            dict(BENT, 起伏=[dict(波数=2, 径向=[45, 0, 0])]),
            dict(BENT, 修形=dict(半径=12, 控点=[dict(定位=dict(截面=5, 角度=90), 法向=0.1)])),
        ):
            with self.subTest(raw):
                self.assertRaises(ValueError, build, raw)


class Refinement(TestCase):
    def setUp(self):
        self.location = dict(截面=1.125, 角度=50)
        self.first = dict(半径=16, 控点=[dict(定位=self.location, 法向=0.16)])
        self.shape = dict(
            路径=[[0, 0, 0, 28, 32], [0, 0, 24, 30, 31], [4, 0, 54, 28, 32]],
            环点=32,
            分段=7,
            修形=[self.first],
        )

    def test_align_replay(self):
        before = copy.deepcopy(self.shape)
        mesh, log = build(self.shape)
        self.assertGreater(log["修形"][0]["控点"][0]["吸附距离mm"], 0.1)
        aligned = change(self.shape, None, [("对齐", None)])
        self.assertEqual(self.shape, before)
        self.assertEqual((aligned["分段"], aligned["环点"]), (8, 36))
        self.assertEqual(probe(aligned, None, 1.125, 50)["吸附距离mm"], 0)
        _, log = build(aligned)
        self.assertEqual(log["修形"][0]["控点"][0]["吸附距离mm"], 0)
        self.assertRaises(ValueError, build, dict(self.shape, 修形=dict(self.first, 容差=0.01)))
        self.assertRaises(
            ValueError, change, dict(self.shape, 修形=dict(self.first, 保护=[2])), None, [("对齐", None)]
        )
        self.assertRaises(
            ValueError,
            change,
            dict(self.shape, 修形=dict(self.first, 保护=[dict(截面=1, 角度=1)])),
            None,
            [("对齐", None)],
        )

    def test_followup_preservation(self):
        later = dict(半径=16, 控点=[dict(定位=dict(截面=1.3, 角度=70), 法向=0.12)])
        plain = change(self.shape, None, [("加笔", later)])
        _, log = build(plain)
        self.assertGreater(log["修形"][0]["后笔带动mm"], 0.001)
        locked = change(self.shape, None, [("加笔", dict(later, 保持前笔=True))])
        mesh, log = build(locked)
        self.assertEqual(log["修形"][0]["后笔带动mm"], 0)
        self.assertEqual(log["修形"][1]["保护点"], [log["修形"][0]["控点"][0]["点"]])
        self.assertEqual(change(locked, None, [("去笔", 2)]), self.shape)
        self.assertRaises(ValueError, change, locked, None, [("去笔", 0)])
        self.assertRaises(
            ValueError, build, dict(self.shape, 修形=[self.first, dict(self.first, 保持前笔=True)])
        )

    def test_circumferential_symmetry(self):
        pen = dict(半径=15, 控点=[dict(定位=dict(截面=1, 角度=0), 位移=[0.4, 0, 0])])
        raw = dict(
            路径=[[0, 0, 0, 25, 25], [0, 0, 30, 25, 25], [0, 0, 60, 25, 25]], 分段=15, 环点=64, 修形=pen
        )
        mesh, report = build(raw)
        d = (mesh["v"] - mesh["original"]).reshape(31, 64, 3)[:, :, 0]
        np.testing.assert_allclose(d[:, 1:], d[:, :0:-1], atol=1e-10)
        np.testing.assert_allclose(d, d[::-1], atol=1e-10)
        self.assertAlmostEqual(d[15, 0], 0.4)
        self.assertEqual(d[15, 32], 0)
        self.assertGreater(d[15, 63], 0.3)

    def test_projected_pins(self):
        from morpheion_core.sweep import chart_distances

        raw = change(self.shape, None, [("对齐", None)])
        pen = raw["修形"][0]
        pen.update(联立保护=True, 保护=[dict(截面=1, 角度=70), dict(截面=1, 角度=40)])
        mesh, report = build(raw)
        stroke = report["修形"][0]
        self.assertEqual(stroke["最大目标误差mm"], 0)
        self.assertEqual(len(stroke["保护落点"]), 2)
        pins = stroke["保护点"]
        np.testing.assert_array_equal(mesh["original"][pins], mesh["v"][pins])
        grid = mesh["original"].reshape(-1, mesh["环点"], 3)
        distance = chart_distances(grid, len(mesh["v"]))(stroke["控点"][0]["点"], pen["半径"])
        outside = ~np.isfinite(distance)
        np.testing.assert_array_equal(mesh["original"][outside], mesh["v"][outside])
        pen.update(容差=0.005, 保护=[dict(截面=1.05, 角度=70)])
        self.assertRaisesRegex(ValueError, "保护点吸附", build, raw)

    def test_component_changes_and_wrapping(self):
        raw = dict(
            部件=[
                dict(
                    名称="甲",
                    形体=self.shape,
                    珠饰=[dict(轨迹=[[1, -1], [1, 359], [1, 719]])],
                    饰线=[dict(轨迹=[[0, 0], [0, 360]], 闭合=True)],
                ),
                dict(名称="乙", 形体=BENT),
            ]
        )
        trial = change(raw, "甲", [("改半径", (1, 13)), ("对齐", None)])
        self.assertEqual(trial["部件"][1], raw["部件"][1])
        self.assertEqual(trial["部件"][0]["形体"]["修形"][0]["半径"], 13)
        self.assertEqual(self.first["半径"], 16)
        mesh = next(samples(trial))[1]
        line, beads = mesh["装饰"]
        self.assertGreater(len(line["坐标"][0]), 36)
        self.assertFalse(np.allclose(line["坐标"][0][0], line["坐标"][0][-1]))
        self.assertTrue(np.allclose(beads["坐标"][0], beads["坐标"][0][0]))
        self.assertRaises(ValueError, component, trial, None)
        self.assertRaises(ValueError, component, trial, "丙")

    def test_invalid_assembly(self):
        for invalid in (
            dict(形体=BENT, 厚度=-1),
            dict(形体=dict(BENT, 封口=True), 厚度=1),
            dict(形体=BENT, 材质="无"),
            dict(形体=BENT, 布纹="错误"),
            dict(形体=BENT, 脚本="x"),
            dict(形体=BENT, 珠饰=[dict(轨迹=[[-1, 12]])]),
            dict(形体=BENT, 饰线=[dict(轨迹=[[0, 45], [0, 45]])]),
            dict(形体=BENT, 饰线=[dict(轨迹=[[1, 0], [1, 360]], 重复=129)]),
        ):
            with self.subTest(invalid):
                self.assertRaises(ValueError, list, samples(dict(部件=[dict(invalid, 名称="甲")])))
        duplicate = [dict(名称="甲", 形体=self.shape)] * 2
        self.assertRaises(ValueError, list, samples(dict(部件=duplicate)))


class SectionDeform(TestCase):
    def setUp(self):
        self.raw = dict(截面=[[0, 40, 36], [120, 40, 36]], 环点=32, 分段=48)
        self.spec = dict(选点=768, 增量=[[20, 0, 0, 0, 0], [60, 1, -.5, .2, .4], [100, 0, 0, 0, 0]])

    def test_zero_section_offsets(self):
        self.spec["增量"][1][1:] = [0] * 4
        raw = change(self.raw, None, [("加笔", {"截面变形": self.spec})])
        mesh, report = build(raw)
        self.assertEqual(report["修形"][0]["后笔带动mm"], 0)
        np.testing.assert_array_equal(mesh["v"], build(self.raw)[0]["v"])

    def test_native_and_revoke(self):
        raw = change(self.raw, None, [("加笔", {"截面变形": self.spec})])
        src, _ = build(self.raw)
        mesh, report = build(raw)
        result = report["修形"][0]
        self.assertEqual(result["全段峰差mm"], [0] * 4)
        self.assertEqual(result["带外峰移mm"], 0)
        self.assertEqual(result["翻面或垂直"], 0)
        self.assertEqual(src["faces"], mesh["faces"])
        np.testing.assert_array_equal(src["uv"], mesh["uv"])
        restored, _ = build(change(raw, None, [("去笔", 1)]))
        np.testing.assert_array_equal(restored["v"], src["v"])

    def test_material_and_axis(self):
        from morpheion_core.forms import deform_sections

        src, _ = build(self.raw)
        p, f = src["v"], src["f"]
        # The two components share the same height range. Material connectivity selects only one.
        a = np.arctan2(p[:, 1] / 18, p[:, 0] / 20)
        p[:, :2] *= 1 + .03 * np.sin(2 * a[:, None]) ** 2
        p[:, 2] += .6 * np.cos(3 * a)
        v = np.roll(np.vstack([p, p + [41, 0, 0]]), 1, axis=1)
        mesh = dict(v=v, f=np.vstack([f, f + len(p)]))
        spec = dict(self.spec, 轴向=[1, 0, 0], 宽向=[0, 1, 0], 切线=[[0] * 4] * 3)
        log, q = deform_sections(mesh, spec)
        np.testing.assert_array_equal(q[len(p):], v[len(p):])
        np.testing.assert_array_equal(q[:, 0], v[:, 0])
        np.testing.assert_array_equal(q[np.isin(v[:, 0], [20, 100])], v[np.isin(v[:, 0], [20, 100])])
        locked = (v[:, 0] < 20) | (v[:, 0] > 100)
        guard = mesh["f"][locked[mesh["f"]].any(1)]
        np.testing.assert_array_equal(q[guard], v[guard])
        self.assertLess(max(log["全段峰差mm"]), .01)
        # Diagonal material detail survives independently of the four extrema.
        i = 768 + 4
        np.testing.assert_allclose(q[i, 1:], v[i, 1:] * [41/40, 35.5/36] + [.2, .4], atol=.002)

    def test_refusals(self):
        from morpheion_core.forms import deform_sections

        m, _ = build(self.raw)
        original = m["v"].copy()
        for invalid in [dict(选点=0), dict(限移=.1), dict(保护=[768]), dict(轴向=[1, 0, 0]),
                        dict(切线=[[1] * 4] * 3), dict(增量=self.spec["增量"][::-1]),
                        dict(增量=[[20, 0, 0, 0, 0], [60, -42, 0, 0, 0], [100, 0, 0, 0, 0]])]:
            with self.subTest(invalid):
                self.assertRaises(ValueError, deform_sections, m, dict(self.spec, **invalid))
        self.assertRaises(ValueError, deform_sections, dict(m, f=np.delete(m["f"], 1500, 0)), self.spec)
        np.testing.assert_array_equal(m["v"], original)


class FromScratch(TestCase):
    def test_roundtrip_across_resolutions(self):
        from morpheion_core import json_io as json
        from morpheion_core.loft import anchor, material_point
        from morpheion_core.routes import canonical

        rng = np.random.default_rng(7432)
        for n in (20, 24, 32, 48, 96, 124, 180, 224, 256):
            for steps in (3, 10, 19, 32):
                with self.subTest(n=n, steps=steps):
                    centers = np.cumsum(rng.uniform([-0.9, -1, 16], [4.8, 3.7, 27], (5, 3)), axis=0)
                    dims = rng.uniform([18, 25], [35, 42], (5, 2))
                    spec = dict(
                        路径=np.column_stack((centers, dims)).tolist(), 过渡="柔顺", 分段=steps, 环点=n
                    )
                    mesh, _ = build(spec)
                    np.testing.assert_allclose(mesh["中心"][::steps], centers, atol=1e-9, rtol=0)
                    idx = int(n * steps * 2 + n * 0.33)
                    pin = idx + max(1, n // 10)
                    for i in (0, idx, len(mesh["v"]) - 1):
                        self.assertEqual(anchor(mesh, material_point(mesh, i)), i)
                    delta = [0.08, -0.08, 0.04]
                    pen = dict(
                        联立保护=True,
                        半径=15,
                        控点=[dict(定位=material_point(mesh, idx), 位移=delta)],
                        保护=[material_point(mesh, pin)],
                    )
                    trial, result = build(json.loads(canonical(change(spec, None, [("加笔", pen)]))))
                    np.testing.assert_allclose(trial["v"][idx] - mesh["v"][idx], delta, atol=1e-9, rtol=0)
                    np.testing.assert_array_equal(trial["v"][pin], mesh["v"][pin])
                    self.assertFalse(result["累计"]["翻面或垂直"])

    def test_front_and_side(self):
        front = [[0, -1, 1], [12, -5, 6], [19, -4, 4], [40, -1, 1]]
        side = [[0, -0.7, 1], [7, -2, 2], [20, -3, 2.5], [40, -0.6, 0.7]]
        shape = dict(轮廓=dict(正=front, 侧=side), 封口=True)
        mesh, report = build(shape)
        stats = report["轮廓实测"]
        self.assertEqual(stats["最大偏差mm"], 0)
        self.assertEqual(report["开口数"], 0)
        self.assertEqual(stats["高度mm"], [0, 7, 12, 19, 20, 40])
        for levels, idx in ((front, 0), (side, 2)):
            for level, *span in levels:
                row = stats["高度mm"].index(level)
                self.assertEqual(stats["左右前后mm"][row][idx : idx + 2], span)
        for bad in (
            dict(shape, 转角=4),
            dict(shape, 轮廓=dict(正=front, 侧=side[1:])),
            dict(shape, 轮廓=dict(正=front[::-1], 侧=side)),
            dict(shape, 截面=front),
        ):
            self.assertRaises(ValueError, build, bad)
        pen = dict(半径=9, 控点=[dict(定位=dict(截面=2, 角度=0), 位移=[0.08, 0, 0])])
        _, trial = build(dict(shape, 修形=pen))
        self.assertAlmostEqual(trial["轮廓实测"]["最大偏差mm"], 0.08, places=5)

    def test_smooth_nonuniform(self):
        from morpheion_core.sweep import smooth_path

        t = np.array([0.0, 2.0, 15.0, 22.0, 31.0])
        pts = np.column_stack([t, 5 * t + 2, np.sin(t)])
        a, v = smooth_path(t, pts, 500)
        np.testing.assert_allclose(a[::500], pts, atol=1e-9)
        np.testing.assert_allclose(v[:, :2], np.broadcast_to([1.0, 5.0], v[:, :2].shape))
        for i in range(1, len(t) - 1):
            k = 500 * i
            prev = (v[k] - v[k - 1]) * 500 / (t[i] - t[i - 1])
            later = (v[k + 1] - v[k]) * 500 / (t[i + 1] - t[i])
            np.testing.assert_allclose(prev, later, atol=0.001)
        cage, report = build(dict(BENT, 过渡="柔顺"))
        self.assertIn("截面间超出端值mm", report)
        self.assertTrue(np.allclose(cage["中心"][::10], np.asarray(BENT["路径"])[:, :3]))

    def test_seat_on_seam(self):
        wear = dict(路径=[[0, 0, 0, 30, 30], [0, 0, 20, 30, 30]], 环点=64)
        row = dict(轨迹=[[0.5, 0]], 镶圈="鎏金", 半径=1)

        def ornate(bead):
            return dict(部件=[dict(名称="测试", 形体=wear, 厚度=0.38, 珠饰=[bead])])

        _, mesh, _ = next(samples(ornate(row)))
        bead, ring = mesh["装饰"]
        self.assertTrue(ring["闭合"])
        self.assertEqual(len(ring["坐标"][0]), 32)
        self.assertGreater(bead["坐标"][0][0][0] - 15, 0.62)
        np.testing.assert_allclose(ring["坐标"][0].mean(0)[1:], [0, 10], atol=1e-6)
        for bad in (dict(row, 镶圈="错误"), dict(row, 抬高=2), dict(row, 轨迹=[[0, 0]])):
            self.assertRaises(ValueError, list, samples(ornate(bad)))

    def test_common_region(self):
        from morpheion_core.atelier import compare_brush

        first = dict(控点=[dict(定位=dict(截面=1, 角度=90), 法向=0.1)])
        r = compare_brush(dict(BENT, 修形=first), 1, [14, 18, 21])
        self.assertEqual(len(r["试算"]), 3)
        self.assertEqual(r["试算"][0]["同范围边数"], r["试算"][2]["同范围边数"])
        self.assertNotEqual(r["试算"][0]["本笔影响点"], r["试算"][2]["本笔影响点"])

    def test_examples(self):
        from recipes import example

        for name in ("暮铃袖", "瓷胎", "栖羽簪", "弯袖"):
            _, mesh, report = next(samples(example(name, False)))
            if name == "栖羽簪":
                self.assertEqual(len(report["轮廓实测"]["高度mm"]), 23)
                self.assertEqual(report["轮廓实测"]["最大偏差mm"], 0)
            if name == "暮铃袖":
                self.assertEqual(len(mesh["装饰"]), 29)
                self.assertTrue(all(t["后笔带动mm"] == 0 and not t.get("提示") for t in report["修形"]))
                for entry in report["修形"]:
                    self.assertTrue(all(c["吸附距离mm"] == 0 for c in entry["控点"]))
            if name == "弯袖":
                self.assertTrue(report["修形"][0]["提示"])
                self.assertGreater(report["修形"][0]["控点"][0]["吸附距离mm"], 0.25)
                graph = example(name, False)
                graph["修形"][0]["距离"] = "网格"
                other = build(graph)[1]
                self.assertGreater(
                    other["修形"][0]["同边复核"]["内区"]["最大增角度"],
                    report["修形"][0]["同边复核"]["内区"]["最大增角度"],
                )

    def test_cli(self):
        from morpheion_core import json_io as json
        from pathlib import Path

        from cli import main as execute

        d = Path(__file__).parent / "samples"
        start = ["放样", str(d / "sleeve-arc.json")]
        result, rc = execute(start + ["--改半径", "1", "36", "--改半径", "2", "24", "--对齐", "--配方"])
        self.assertEqual(rc, 0)
        self.assertEqual(result["环点"], 180)
        result, _ = execute(["放样", json.dumps(result), "--去笔", "1", "--去笔", "1", "--配方"])
        self.assertNotIn("修形", result)
        combo, _ = execute(
            ["放样", str(d / "sleeve.json"), "--合件", str(d / "forearm.json"), "--配方"]
        )
        self.assertEqual(len(combo["部件"]), 2)
        part, _ = execute(["放样", json.dumps(combo), "--部件", "暮铃袖", "--裸形", "--配方"])
        self.assertEqual(part, combo["部件"][0]["形体"])
        for args in (
            ["--对照", "{}"],
            ["--局部", "1", "0", "20"],
            ["--斑马"],
            ["--改半径", "0", "21"],
            ["--部件", "不存在", "--取点", "1", "11"],
            ["--视角", "[[1,2]]"],
            ["--未知"],
        ):
            self.assertRaises(ValueError, execute, start + args)


def verify():
    import sys
    import unittest

    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TestResult()
    suite.run(result)
    if result.errors or result.failures:
        raise AssertionError((result.errors + result.failures)[0][1])
    return result.testsRun


if __name__ == "__main__":
    main()
