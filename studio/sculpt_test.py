"""Offline operator regressions on non-character geometry. No Blender or external tokenizer."""

import copy
from morpheion_core import json_io as json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from cli import main
from cpp_runner import generate
from region_test import PLATE
from sculpt_cli import recall
from morpheion_core.atelier import samples
from morpheion_core.projection import rays, visible
from morpheion_core.routes import canonical


class SculptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = generate(PLATE, {"lift": 0})[0]
        cls.brush = {
            "雕刻": [
                {
                    "名称": "顶",
                    "视向": "Z",
                    "落点": [0, 0],
                    "笔": [{"中心": [0, 0], "半径": [7, 6], "深度": 1}],
                },
                {
                    "名称": "翼",
                    "视向": "Z",
                    "落点": [8, 0],
                    "镜像": True,
                    "笔": [{"线": [[8, -8, 0], [8, 0, 1], [8, 8, 0]], "半径": 3, "深度": 0.5}],
                },
            ]
        }

    def test_pinna_insertion_is_not_height(self):
        from morpheion_core.auricle import rings, parameters

        for density in (1, 2):
            ref = parameters({"耳高": -6.5})
            p, n, _, _, sites, _ = rings(ref, density)
            for k in (-6.0, -4.0, 2.0):
                q, _, _, _, targets, _ = rings(dict(ref, 耳根高=k), density)
                self.assertEqual(targets, sites)
                self.assertAlmostEqual(q[n // 4, 1] - p[n // 4, 1], k)
                np.testing.assert_allclose(q[3 * n // 4], p[3 * n // 4], atol=1.0e-8)
                np.testing.assert_allclose(q[targets], p[sites], atol=1.0e-8)
                self.assertAlmostEqual(q[:, 1].max(), p[:, 1].max(), places=5)
        for bad in ({"耳根高": 8}, {"耳前保形": 2}, {"耳高": -9}):
            with self.assertRaises(ValueError):
                parameters(bad)

    def test_separate_root_and_support(self):
        source = (Path(__file__).parent / "samples/cranium.cpp").read_bytes()
        shape = generate(source, {"面宽支撑": 4, "颅弧": 0.85})[0]
        reply, rc = main(
            [
                "雕刻",
                canonical(shape),
                "--立耳",
                "--耳高",
                "-5",
                "--耳根高",
                "-3.5",
                "--耳前保形",
                "1",
                "--列",
                "--明细",
                "--形检",
                "耳廓",
            ]
        )
        self.assertEqual(rc, 0, msg=str(reply)[:400])
        z = reply["耳部坐标mm"]
        self.assertEqual([i["侧"] for i in z], [1, -1])
        self.assertEqual([i["耳根上缘"][2] for i in z], [143.5] * 2)
        self.assertEqual([i["耳根下缘"][2] for i in z], [107] * 2)
        self.assertEqual(main(["雕刻", reply["雕刻码"], "--撤"])[0]["雕刻码"], reply["上一步"])

    def setUp(self):
        self.start = main(["雕刻", canonical(self.base), canonical(self.brush)])[0]["雕刻码"]

    def act(self, *flags, key=None):
        data, rc = main(["雕刻", key or self.start, *flags])
        self.assertEqual(rc, 0)
        return data

    def test_absolute_relative_and_revert(self):
        depths = self.act("--查", "顶", "--查", "翼")["深度mm"]
        direct = self.act(
            "--定",
            "顶",
            canonical([round(depths["顶"][0] + 0.4, 7)]),
            "--定",
            "翼",
            canonical(depths["翼"]),
        )
        edit = self.act("--推", "顶", ".4", "--护", "翼")
        self.assertEqual(edit["雕刻码"], direct["雕刻码"])
        np.testing.assert_allclose(edit["实推mm"]["翼"], 0, atol=0.0001)
        self.assertAlmostEqual(edit["实推mm"]["顶"][0], 0.4, 4)
        self.assertEqual(self.act("--撤", key=edit["雕刻码"])["雕刻码"], self.start)
        raw = recall(self.act("--撤")["雕刻码"])[0]
        self.assertEqual(raw, self.base)
        self.assertEqual(self.act("--列", key=canonical(edit))["层名"], ["顶", "翼"])
        self.assertEqual(self.act("--释放", "顶", key=edit["雕刻码"])["层"], 2)

    def test_lock_disk_and_chained_edits(self):
        first = self.act("--推", "顶", ".25", "--护片", "翼", "2", "--同窗", "4", "14")
        self.assertEqual(set(first["同窗最大增角度"]), {"内区", "邻区"})
        second = self.act("--推", "顶", ".1", key=first["雕刻码"])
        self.assertGreater(first["护片点"], 20)
        self.assertEqual(second["护片最大差mm"], 0)

        def mesh(key):
            return next(samples(recall(key)[0]))[1]

        p, q = mesh(self.start)["v"], mesh(second["雕刻码"])["v"]
        both = np.hypot(abs(p[:, 0]) - 8, p[:, 1]) <= 2
        self.assertTrue(np.array_equal(p[both], q[both]))
        self.assertAlmostEqual(np.max(q[:, 2] - p[:, 2]), 0.35, 4)
        with self.assertRaisesRegex(ValueError, "同窗"):
            self.act("--同窗", "5", "12")
        for options in (["--移", "顶", "1", "0"], ["--推", "翼", "1"], ["--护片", "翼", "2"]):
            with self.assertRaises(ValueError):
                self.act(*options, key=second["雕刻码"])

    def test_replay_same_geometry_only(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "plate.cpp"
            path.write_bytes(PLATE)
            trial = self.act("--推", "顶", ".35", "--护片", "翼", "2")
            cmd = ["函数", str(path), "--沿用", trial["雕刻码"], "--倍率", "2"]
            res, rc = main(cmd)
            again = self.act("--查", "顶", key=canonical(res))
            self.assertLess(again["目标最大差mm"], 0.0001)
            self.assertEqual((rc, again["护片最大差mm"]), (0, 0))
            with self.assertRaisesRegex(ValueError, "改大形"):
                main([*cmd, "--参数", '{"lift":0.1}'])

    def test_profile_separates_lobule_and_detects_chin_fold(self):
        from portrait_gauge import inspect, outline

        # A smooth lower arc, plus a far ear crossing the y=-80 sampling row.
        x = np.arange(-50, 51, dtype=float)
        arc = np.column_stack((x, np.full(len(x), -70), 57 + 0.015 * x**2))
        top = arc.copy()
        top[:, 2] = 115
        n = len(arc)
        p = np.vstack([arc, top, [[-68, -5, 75], [-60, -5, 75], [-68, -5, 95]]])
        f = np.array(
            [[i, i + 1, i + n] for i in range(n - 1)]
            + [[i + 1, i + n + 1, i + n] for i in range(n - 1)]
            + [[2 * n, 2 * n + 1, 2 * n + 2]]
        )
        reference = dict(
            观察角=[0, 0, 0],
            模型锚mm=[0, 0, 0],
            图锚px=[0, 0],
            像素每mm=1,
            画面左缘px=[[-39, -80]],
            画面右缘px=[[39, -80]],
            颏尖px=[0, -57],
        )
        ear = [dict(侧=-1, 首点=2 * n, 末点=2 * n + 2)]
        self.assertEqual(outline(p, f, reference)["画面左缘px"]["原图XY及横差"][0][-1], -29)
        healthy = inspect(p, f, reference, ear)
        self.assertEqual(healthy["未过"], [])
        self.assertLess(healthy["左右绝对差中位与峰px"][0][1], 0.3)
        p[64, 2] += 2
        self.assertIn("正面颏底转角", inspect(p, f, reference, ear)["未过"])

    def test_layer_selection_and_occlusion(self):
        p = np.array(
            [
                [0, 0, 1],
                [1, 0, 1],
                [0, 1, 1],
                [0, 0, 2],
                [1, 0, 2],
                [0, 1, 2],
                [0.1, 0.3, 1.5],
                [2.0, 3.0, 0.1],
            ]
        )
        f = np.array([[0, 1, 2], [3, 4, 5]])
        vis = visible(p, f, np.arange(len(p)))
        self.assertEqual(vis.tolist(), [False, False, False, True, True, True, False, True])
        self.assertTrue(np.array_equal(vis, rays(p, f, "Z", p[:, :2]) <= p[:, 2] + 1.0e-6))
        spec = copy.deepcopy(self.brush)
        spec["雕刻"][0]["深度窗"] = [1, 5, 1]
        with self.assertRaisesRegex(ValueError, "作用面不足"):
            main(["雕刻", canonical(self.base), canonical(spec)])
        with self.assertRaisesRegex(ValueError, "保护区"):
            main(
                [
                    "雕刻",
                    canonical(self.base),
                    canonical(dict(self.brush, 保护区=[["keep", 0.5, 0.5, 0.05, 0.05]])),
                ]
            )

    def test_rejection_keeps_record(self):
        previous = recall(self.start)
        for flags in (
            ["--推", "顶", "8"],
            ["--推", "顶", ".2", "--护", "顶"],
            ["--强度", "顶", "4"],
            ["--护片", "翼", "15", "--推", "顶", ".5"],
            ["--推", "其他", "1"],
            ["--定", "翼", "[0]"],
            ["--列", "--列"],
            ["--护片", "翼", "0"],
            ["--撤", "--护", "翼"],
        ):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                main(["雕刻", self.start, *flags])
        with self.assertRaises(ValueError):
            main(["待验", "雕刻", self.start])
        self.assertEqual(previous, recall(self.start))
        with tempfile.TemporaryDirectory() as temp, patch("sculpt_cli.INDEX", Path(temp)):
            key = main(["雕刻", canonical(self.base), canonical(self.brush)])[0]["雕刻码"]
            doc = Path(temp) / (key + ".json")
            x = json.loads(doc.read_bytes())
            x["上一步"] = None
            doc.write_text(canonical(x))
            with self.assertRaisesRegex(ValueError, "重建"):
                recall(key)

    def test_failure_not_published_and_output_compact(self):
        spec = [dict(名称="tooHigh", 方向="Z", 线=[[-2, 0, 2, 0]], 量="高点", 上下限=[3, 5])]
        r, rc = main(["雕刻", self.start, "--推", "顶", ".2", "--形检", canonical(spec)])
        self.assertEqual(rc, 2)
        self.assertNotIn("雕刻码", r)
        brief, rc = main(["形检", self.start, canonical(spec), "--查", "tooHigh"])
        self.assertEqual(rc, 2)
        self.assertNotIn("截线", json.loads(canonical(brief)))
        full, _ = main(["形检", self.start, canonical(spec), "--查", "tooHigh", "--明细"])
        self.assertTrue(json.loads(canonical(full))["截线"]["tooHigh"]["分线"][0]["首交mm"])
        self.assertIn("雕刻", main(["帮助", "雕刻"])[0]["起稿"])

    def test_multi_hit_sheet_count(self):
        from shape_check import diagnose

        spec = dict(名称="耳后", 方向="X", 线=[[-0.5, 0, 0.5, 0]], 点数=3, 量="背隙", 上下限=[2, 6])
        faces = np.array([[0, 1, 2], [0, 2, 3]])

        def result(xs):
            p = np.array([[x, y, z] for x in xs for y, z in ((-1, -1), (1, -1), (1, 1), (-1, 1))], float)
            f = np.vstack([faces + i * 4 for i in range(len(xs))])
            return diagnose(p, f, [spec])["耳后"]

        self.assertEqual(result([5, 8, 10])["读数mm"], [3.0])
        for false in ([10], [5, 9], [5, 6, 9], [5, 9, 10, 11], [-8, 5, 7]):
            self.assertFalse(result(false)["通过"])

    def test_ear_summary_is_lossless_for_minima_and_rejections(self):
        from cpp_runner import load_source

        folder = Path(__file__).resolve().parent / "samples"
        source = load_source(str(folder / "head.cpp"))
        params = json.loads((folder / "head-base.json").read_bytes())
        blank = canonical(generate(source, params, 1)[0])
        sculpted, rc = main(["雕刻", blank, "头面"])
        self.assertEqual(rc, 0)
        cmd = ["形检", sculpted["雕刻码"], "耳廓"]
        brief, rc = main(cmd)
        full, _ = main([*cmd, "--明细"])
        self.assertEqual((rc, brief["组数"], len(full["截线"])), (0, 16, 16))
        self.assertNotIn("检查", brief)
        for label in ("耳背间隙", "耳廓厚度"):
            expected = [min(full["截线"][side + label]["读数mm"]) for side in ("", "负X")]
            self.assertEqual(brief[label + "最小mm"], expected)
        failed, rc = main(["形检", blank, "耳廓"])
        self.assertEqual(rc, 2)
        self.assertIn("耳背间隙", failed["未过"])
        self.assertEqual([row[0] for row in failed["检查"]], failed["未过"])

    def test_jump_gauge_missing_sheet_and_selective_reporting(self):
        from jaw_check import gauges, measure

        spec = gauges()[0]
        # Tilt, offset and a deep but smooth scoop are not discontinuities.
        z, y = np.mgrid[76:141, -70:-6]
        x = 52 + 0.018 * (z - 103) ** 2 + 0.12 * y
        p = np.stack((x, y, z), axis=-1).reshape(-1, 3)
        a = np.arange(len(p)).reshape(x.shape)[:-1, :-1].ravel()
        f = (a[:, None, None] + np.array([[0, 1, 65], [0, 65, 64]])).reshape(-1, 3)
        self.assertTrue(measure(p, f, spec)["通过"])
        missing = measure(p, f, gauges()[1])
        self.assertFalse(missing["通过"])
        self.assertIsNone(missing["峰值"])
        self.assertEqual(missing["缺测点向"], missing["采样点向"])
        hole = np.linalg.norm(p[f, 1:].mean(1) - [-40, 113], axis=1) < 2
        gap = measure(p, f[~hole], spec)
        self.assertFalse(gap["通过"])
        self.assertGreater(gap["缺测点向"], 0)
        with self.assertRaises(ValueError):
            measure(p, f, dict(spec, 机位=[0] * 6))
        # A step compressed into one mesh interval and a crease entirely
        # in the shorter window in front of the ear must both be located.
        p[:, 0] = (52 + 0.16 * (y > -38)).ravel()
        step = measure(p, f, spec)
        self.assertFalse(step["通过"])
        self.assertGreater(step["峰值"][0], step["上限"][0])
        self.assertEqual(step["沿"], "Y")
        p[:, 0] = (52 + 0.04 * abs(z - 113) * np.clip((y + 21) / 2, 0, 1)).ravel()
        inner = measure(p, f, spec)
        self.assertFalse(inner["通过"])
        self.assertEqual((inner["沿"], inner["峰位mm"][2]), ("Z", 113))
        self.assertGreater(inner["峰位mm"][1], -21)

    def test_jump_in_weld_and_undo(self):
        from cpp_runner import load_source
        from shape_check import gauges

        folder = Path(__file__).resolve().parent / "samples"
        source = load_source(folder / "head.cpp")
        blank = canonical(generate(source, json.loads((folder / "head-base.json").read_bytes()), 1)[0])
        names = ["下颊跳变", "负X下颊跳变"]
        self.assertEqual([row["名称"] for row in gauges("侧颌")], names)
        old, rc = main(["雕刻", blank, "头面", "--耳前顺接", "0"])
        self.assertEqual(rc, 0)
        key = old["雕刻码"]
        rejected, rc = main(["雕刻", key, "--形检", "头面"])
        self.assertEqual((rc, rejected["未过"], rejected["形检"]), (2, names, 31))
        self.assertNotIn("雕刻码", rejected)
        bad, rc = main(["形检", key, "头面"])
        self.assertEqual((rc, bad["未过"]), (2, names))
        self.assertIn("定窗复看", bad)
        fixed, rc = main(["雕刻", key, "--耳前顺接", "1", "--形检", "头面"])
        self.assertEqual((rc, fixed["未过"]), (0, []))
        self.assertEqual(list(fixed["仅单线超限点向"]), names)
        code = fixed["雕刻码"]
        pair = ["形检", code, "侧颌", "--查", names[0], "--对照", key]
        brief, rc = main(pair)
        self.assertEqual((rc, brief["组数"]), (0, 1))
        row = brief["侧颌"][names[0]]
        self.assertGreater(brief["仅单线超限点向"][names[0]], 0)
        self.assertLess(row["原峰同位"][1], row["原峰值"][1] / 2)
        detailed, _ = main(pair + ["--明细"])
        self.assertEqual(row["峰值"], detailed["截线"][names[0]]["峰值"])
        self.assertEqual(main(["雕刻", code, "--撤"])[0]["雕刻码"], key)
        with self.assertRaises(ValueError):
            main(["雕刻", code, "--耳前顺接", "1.1"])

    def test_indexed_and_material_picks_are_distinct(self):
        from morpheion_core.loft import _before_ears

        self.assertTrue(_before_ears(dict(控点=[dict(定位={"UV": [0.5, 0.6]})])))
        self.assertFalse(_before_ears(dict(控点=[dict(定位=104)])))
        with self.assertRaisesRegex(ValueError, "混用"):
            _before_ears(dict(控点=[dict(定位=104)], 保护=[dict(UV=[0.3, 0.4])]))

    def test_mirror_override_travels_with_the_layer(self):
        brush = copy.deepcopy(self.brush)
        wing = brush["雕刻"][1]
        wing["对侧"] = dict(落点=[7, 1], 笔=[dict(中心=[7, 1], 半径=[2, 2], 深度=0.35)])
        key = main(["雕刻", canonical(self.base), canonical(brush)])[0]["雕刻码"]
        from morpheion_core.sculpt import anchor

        raw = self.act("--移", "翼", "1", "2", "--配方", key=key)
        row = raw["部件"][0]["形体"]["修形"][0]["雕刻"][1]
        self.assertEqual(anchor(row, True), ("Z", -8, 3))
        self.assertEqual(row["对侧"]["笔"][0]["中心"], [8, 3])
        with self.assertRaises(ValueError):
            self.act("--换坯", canonical(self.base), key=key)
        with self.assertRaises(ValueError):
            self.act("--眼宽", "2", key=key)
