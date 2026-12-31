"""Offline regression for the native-surface CLI, independent of role or Blender state."""

import copy
from morpheion_core import json_io as json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from cli import main
from cpp_runner import generate
from region_cli import recall, record
from region_scan import scan
from shape_check import diagnose, rays
from morpheion_core.atelier import change, component
from morpheion_core.loft import build
from morpheion_core.region import guards
from morpheion_core.routes import canonical

PLATE = b"""
void build(Model& m){
    double h=m.param("lift",.32,0,.7);
    m.patch("study",64,64,[&](double u,double v){
        double x=64*u-32,y=64*v-32;
        return Vec3{x,y,h*exp(-x*x/6-y*y/35)};
    });
}
"""


class RegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = generate(PLATE, {})[0]
        cls.mesh = build(component(cls.raw)["形体"])[0]
        cls.grid = cls.mesh["函数网格"]
        cls.pen = dict(区域重建="邻域", 定位={"UV": [0.5, 0.5]}, 半轴=[9, 17])

    def test_unseen_surface_and_translation(self):
        m = self.mesh

        def detect(p):
            return scan(p, self.grid)

        ref = detect(m["v"])
        self.assertEqual(ref["区数"], 1)
        self.assertLess(np.linalg.norm(np.subtract(ref["候选"][0]["UV"], 0.5)), 0.04)
        self.assertEqual(detect(m["v"] + [37, -19, 0.75])["候选"][0]["UV"], ref["候选"][0]["UV"])
        old = copy.deepcopy(self.raw)
        trial = change(self.raw, None, [("加笔", self.pen)])
        mesh, report = build(component(trial)["形体"])
        self.assertEqual(detect(mesh["v"])["区数"], 0)
        self.assertLess(abs(mesh["v"][:, 2]).max(), 0.005)
        self.assertFalse(report["累计"]["翻面或垂直"])
        self.assertEqual(change(trial, None, [("去笔", 1)]), old)
        self.assertEqual(old, self.raw)

    def test_immutable_key(self):
        with tempfile.TemporaryDirectory() as temp, patch("region_cli.INDEX", Path(temp)):
            key = record(self.raw, "study", [], scan(self.mesh["v"], self.grid))
            self.assertEqual(recall(key)[0], self.raw)
            summary, rc = main(["区域", key, "--查", "A1"])
            self.assertEqual((rc, summary["候选"]["编号"]), (0, "A1"))
            with self.assertRaisesRegex(ValueError, "编号"):
                main(["区域", key, "--重建", "A999"])
            with self.assertRaisesRegex(ValueError, "已绑定"):
                main(["区域", key, "--保护区", "[]"])
            path = Path(temp) / (key + ".json")
            data = json.loads(path.read_bytes())
            data["索引"]["候选"][0]["UV"] = [0, 0]
            path.write_text(canonical(data))
            with self.assertRaisesRegex(ValueError, "重新扫描"):
                recall(key)

    def test_direction_and_stop(self):
        data = canonical(self.raw)
        for args, error in [
            (["--UV", ".5", ".5", "--半轴", "9", "17", "--限移", ".01"], "限移"),
            (["--UV", ".5", ".5", "--半轴", "9", "17", "--横向", "0", "0", "1"], "横向"),
            (["--UV", ".01", ".01", "--半轴", "9", "17"], "边界|扇区"),
            (["--重建", "A1", "--半轴", "9", "17", "--扩圈", "1"], "扩圈"),
            (["--重建", "A1", "--扩圈", "-1"], "扩圈"),
            (["--重建", "A1", "--方向", "10", "--横向", "1", "0", "0"], "二选一"),
            (["--重建", "A1", "--回装", "--配方"], "分开"),
            (
                ["--UV", ".5", ".5", "--半轴", "9", "17", "--保护区", '[["rim",0.5,0.5,0.1,0.1]]'],
                "保护区",
            ),
        ]:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, error):
                main(["区域", data, *args])

    def test_guard_wrap(self):
        zone = [["seam", 0.01, 0.5, 0.06, 0.1]]
        self.assertFalse(guards(self.grid, zone)["seam"].reshape(65, 65)[32, -1])
        closed = dict(self.grid, 闭合U=True, 格数=[65, 64])
        self.assertTrue(guards(closed, zone)["seam"].reshape(65, 65)[32, -1])

    def test_dense_dimple_needs_two_corroborated_lobes(self):
        n = len(self.mesh["v"])
        patch = np.arange(n).reshape(65, 65)[29:33, 31:35].ravel()
        valid = np.ones(n, bool)
        score, short, wide = np.zeros((3, n))
        score[patch] = 2.1
        short[patch] = 0.022
        wide[patch] = 0.11

        def detect():
            values = ({}, ~valid, valid, score, short, wide, np.ones(n))
            return scan(self.mesh["v"], self.grid, observed=values)

        self.assertEqual(detect()["区数"], 0)
        short[patch[:8]] *= -1
        self.assertEqual(detect()["区数"], 0)
        wide[patch[:8]] *= -1
        self.assertEqual(detect()["候选"][0]["双跨正负点"], [8, 8])
        score[patch[:6]] = 0
        self.assertEqual(detect()["区数"], 0)

    def test_review_chains_to_post_scan(self):
        args = ["区域", canonical(self.raw), "--重建", "A1"]
        post, rc = main(args)
        self.assertEqual(rc, 0)
        self.assertEqual(post["同窗"]["需复核"], [])
        self.assertEqual(post["同窗"]["圈外位移峰mm"], 0)
        view, rc = main(["区域", canonical(post)])
        self.assertEqual((view["复查码"], view["区数"]), (post["复测码"], 0))
        other, rc = main([*args, "--择窗", "1.2"])
        self.assertEqual((other["半轴试算"]["总数"], rc), (12, 0))
        for options in (["--择窗", "3"], ["--择窗", "1", "--扩圈", "1"]):
            with self.assertRaises(ValueError):
                main([*args, *options])

    def test_regression_and_strict(self):
        from head_score import regression

        case = {"检测": {"误报": 0, "命中": 0}}
        report = regression({"1": {"保留": {"极浅宽沟": case, "长浅沟": case}}})
        self.assertEqual((len(report["基线退化"]), len(report["未完成"])), (1, 2))
        report = regression({"1": {"保留": {"极浅宽沟": case}}})
        with patch("head_accept.verify", return_value=dict(回归=report)):
            self.assertEqual(main(["头坯自测"])[1], 0)
            self.assertEqual(main(["头坯自测", "--严格"])[1], 2)
        with self.assertRaises(ValueError):
            main(["头坯自测", "--雕刻", "--肖像"])

    def test_bilateral_guards(self):
        from cpp_runner import load_source
        from region_cli import opposite
        from morpheion_core.region import rebuild

        files = Path(__file__).parent / "samples"
        code = load_source(str(files / "head.cpp"))
        cfg = json.loads((files / "portrait.json").read_bytes())
        zones = json.loads((files / "portrait-guard.json").read_bytes())
        sample = dict(cfg, 试验=1, 中心U=0.12, 中心V=0.47, 半长=22, 方向=12, 幅值=0.36, 半宽=9)

        def make(params):
            return build(component(generate(code, params, 1)[0])["形体"])[0]

        reference, trial = make(cfg), make(sample)
        info = trial["函数网格"]
        self.assertEqual(scan(reference["v"], info, zones)["区数"], 0)
        h = scan(trial["v"], info, zones)["候选"][0]
        self.assertGreaterEqual(h["双跨一致点"], 5)
        pen, stats, q, _ = opposite(trial, h, zones, 1.8)
        self.assertLess(np.max(np.linalg.norm(q - reference["v"], axis=1)), 0.05)
        self.assertEqual(scan(q, info, zones)["区数"], 0)
        with self.assertRaisesRegex(ValueError, "保护区"):
            rebuild(trial, dict(pen, 保护区=[["protected", *h["UV"], 0.02, 0.02]]))
        with self.assertRaisesRegex(ValueError, "中线"):
            rebuild(trial, dict(pen, 定位={"UV": [0.5, 0.5]}))
        # The mirror can carry the same violation. Neither side then supplies a reference.
        both = trial["v"].copy()
        rows, cols = info["行数"], info["列数"]
        i = np.arange(rows * cols)
        mirror = i // cols * cols + (-i) % cols
        both[i] += (trial["v"] - reference["v"])[mirror] * [-1, 1, 1]
        index = scan(both, info, zones)
        self.assertEqual(index["区数"], 2)
        with self.assertRaisesRegex(ValueError, "两侧"):
            opposite(dict(trial, v=both), index["候选"][0], zones, 1.8)
        with self.assertRaises(ValueError):
            main(["区域", canonical(self.raw), "--对侧"])

    def test_tilted_curvature(self):
        flat = generate(PLATE, {"lift": 0})[0]
        brush = dict(self.pen, 区域重建=[0.008, 0.003], 横向=[1, 1, 0], 半轴=[15, 15])
        raw = change(flat, None, [("加笔", brush)])
        _, log = build(component(raw)["形体"])
        result = log["修形"][0]
        np.testing.assert_allclose(result["核心拟合每mm"], np.diag(brush["区域重建"]), atol=1e-5)
        np.testing.assert_allclose(result["横纵法轴"][0], [0.5**0.5, 0.5**0.5, 0], atol=1e-7)

    def test_gauges_and_visibility(self):
        p = np.array([[0, 0, 1], [1, 0, 1], [0, 1, 1], [0, 0, 2], [1, 0, 2], [0, 1, 2]], float)
        f = np.array([[0, 1, 2], [3, 4, 5]])
        uv = np.array([[0.1, 0.3], [0.5, 0.5], [0.9, 0.9]])
        self.assertEqual(list(rays(p, f, "Z", uv)), [2, 2, -np.inf])
        self.assertEqual(list(rays(p, f, "-Z", uv)), [-1, -1, -np.inf])
        test = dict(名称="外面", 方向="Z", 线=[[0, 0, 0.2, 0.5]], 量="高点", 上下限=[1.99, 2.01])
        self.assertTrue(diagnose(p, f, [test])["外面"]["通过"])
        self.assertFalse(diagnose(p, f, [dict(test, 线=[[0, 0, 1, 1]])])["外面"]["通过"])
        with self.assertRaisesRegex(ValueError, "重复"):
            diagnose(p, f, [test, test])

    def test_cost_first_parameter_screen(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plate.cpp"
            path.write_bytes(PLATE)
            tests = [dict(名称="拱", 方向="Z", 线=[[-10, 0, 10, 0]], 量="拱高", 上下限=[0, 0.002])]
            cmd = ["函数", str(path), "--形检", canonical(tests)]
            out, rc = main(cmd)
            self.assertEqual(rc, 2)
            self.assertNotIn("函数生成", out)
            out, rc = main(cmd + ["--试参", '[{"lift":0.15},{"lift":0},{"lift":0.2}]'])
            self.assertEqual((rc, len(out["试算"]), out["函数生成"]["参数"]["lift"]), (0, 3, 0))
            self.assertEqual(out["启动次数"], 0)

    def test_start_to_finish(self):
        from cli import main

        for args in (["起稿"], ["从头开始"], ["计划", "从零开始做一件器物"]):
            out, rc = main(args)
            self.assertEqual((rc, out["workflow"], out["stage"]), (0, "general", "scale"))
            self.assertNotIn("素体待做", out)
        for args in (["起稿", "character"], ["新角色"], ["计划", "从头开始做一个角色"], ["计划", "新角色头发和饰品"]):
            out, rc = main(args)
            self.assertEqual((rc, out["当前"], out["下一步"]), (0, "素体", "头颈"))
            self.assertIn("口腔", out["素体待做"])
            self.assertIn("眼球", out["素体待做"])
        self.assertEqual(main(["起稿", "--已有", "头壳"])[0]["下一步"], "眼球")
        self.assertEqual(main(["起稿", "--已有", "头颈", "眼球", "素体复验"])[0]["下一步"], "口腔")
        self.assertEqual(main(["起稿", "--已有", "头颈", "眼球", "口腔"])[0]["下一步"], "躯干")
        self.assertEqual(main(["起稿", "--已有", "素体"])[0]["下一步"], "素体复验")
        self.assertEqual(main(["起稿", "--已有", "素体", "素体复验"])[0]["下一步"], "头发")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "projects"
            out, _ = main(["起稿", "character", "--新建", str(path)])
            self.assertTrue((path / "body").is_dir())
            self.assertEqual(main(["起稿", "--清单", out["进度清单"]])[0]["下一步"], "头颈")
            with self.assertRaises(ValueError):
                main(["起稿", "--新建", str(path)])

    def test_study_routes(self):
        for title in ["从零做一个有机头部白坯", "C++头坯太阳穴", "头坯区域重建"]:
            out, rc = main(["计划", title])
            self.assertEqual((rc, out["验收"]), (0, 0))
            self.assertIn("head.cpp", out["编辑入口"])
        self.assertIn("void build(Model&", main(["示例", "有机头坯", "--源码"])[0])
        for head in ("区域", "形检", "头坯复验"):
            with self.assertRaises(ValueError):
                main(["待验", head])

        for title, gauge in [
            ("白坯耳朵像环", "耳轮前方开口"),
            ("头坯耳朵融合到了头上", "耳背间隙"),
            ("白坯耳根粘着", "耳根连接"),
            ("白坯下吧和太阳穴凹陷", "颏唇交界"),
            ("头坯脸窄", "下颊两侧"),
        ]:
            out, _ = main(["计划", title])
            self.assertIn(gauge, out["重点截线"])
            self.assertIn("雕刻 - 头面", out["编辑入口"])
        self.assertNotIn("头坯", main(["计划", "函数面区域重建"])[0]["编辑入口"])
        self.assertIn("脸缘 --回装", main(["计划", "头坯下颌和耳位"])[0]["脸缘复测"])
        self.assertIn("耳背间隙", main(["计划", "上一版耳朵显然是错的，融合到了头上"])[0]["复查入口"])
        self.assertIn("耳轮前方开口", main(["计划", "耳朵不是一个环（）"])[0]["复查入口"])
        with self.assertRaisesRegex(ValueError, "不接受角色档"):
            main(["计划", "主模耳朵贴头"])
        with self.assertRaisesRegex(ValueError, "不接受角色档"):
            main(["计划", "主模头模查折痕"])
        for problem in (
            "头坯下颊跳变",
            "白坯耳前衔接",
            "独立头模面颊台阶",
            "D码耳前跳变",
            "耳前接缝跳变",
        ):
            plan = main(["计划", problem])[0]
            self.assertEqual(plan["建议"], "形检 D码 侧颌 --回装")
            self.assertIn("下颊跳变", plan["复查入口"])
        with self.assertRaisesRegex(ValueError, "不接受角色档"):
            main(["计划", "主模耳前衔接"])
        generic = main(["计划", "下颊跳变"])[0]
        self.assertIn("脸", generic["流程"])
        self.assertIn("形检 D码 侧颌", generic["独立头坯"])
        for problem in ("白坯下巴跳变", "头坯脸窄"):
            self.assertNotIn("侧颌", main(["计划", problem])[0].get("建议", ""))
