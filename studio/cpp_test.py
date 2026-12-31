"""Native worker, numerical counterexamples and passive recipe checks. No Blender process."""

import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import cpp_runner as runner
import loft_payload
from cli import main
from morpheion_core import function_mesh
from morpheion_core.atelier import change, probe, samples
from morpheion_core.loft import material_point
from morpheion_core.routes import canonical

D = Path(__file__).resolve().parent / "samples"
# The sandbox fixture attempts to read its own executable. Opening even that file is disallowed.
CODE = r"""
#include <cstdio>
#include <cerrno>
void build(Model& m) {
    int mode = int(m.param("例", 0, 0, 21));
    double r = m.param("半径", 10, 2, 20);
    if (mode==1) {
        m.patch("折",12,4,[](double u,double v){return Vec3{10*u,10*v,std::abs(u-.5)};});
    } else if (mode==2) {
        m.patch("别名",8,2,[](double u,double v){return Vec3{50*u,3*v,sin(tau*8*u)};});
    } else if (mode==3) {
        m.patch("坏",8,8,[](double u,double v){return Vec3{u,v,std::sqrt(-1.)};});
    } else if (mode==4) {
        m.patch("过密",300,300,[](double u,double v){return Vec3{u,v,0};});
    } else if (mode==5) {
        m.mesh("晶片",{{0,0,0},{3,0,0},{3,2,0},{0,2,0},{1.5,1,4}},
               {{3,2,1,0},{0,1,4},{1,2,4},{2,3,4},{3,0,4}}).material("紫晶");
    } else if (mode==6) {
        m.mesh("反",{{0,0,0},{1,0,0},{0,1,0},{0,0,1}},{{0,1,2},{0,3,1},{1,3,2},{2,3,0}});
    } else if (mode==7) {
        m.mesh("折回",{{0,0,0},{2,0,0},{0,2,0},{2,2,0}},{{0,1,2,3}});
    } else if (mode==8) {
        m.mesh("多扇",{{0,0,0},{1,0,0},{0,1,0},{-1,0,0},{0,-1,0}},{{0,1,2},{0,3,4}});
    } else if (mode==9) {
        m.mesh("缺",{{0,0,0},{1,0,0},{0,1,0}},{{0,1,3}});
    } else if (mode==10) {
        m.patch("弯",16,8,[](double u,double v){return Vec3{10*u,10*v,5*pow(std::max(0.,u-.5),2)};});
    } else if(mode==11) {
        auto f=std::fopen("/gen","rb");
        if(f || errno!=EPERM) throw std::runtime_error("运行期允许打开文件");
        m.mesh("片",{{0,0,0},{1,0,0},{0,1,0}},{{0,1,2}});
    } else if(mode==12) {
        volatile unsigned j=0;
        while(true) ++j;
    } else if(mode==13) {
        m.patch("重复",4,4,[](double u,double){return Vec3{u,0,0};});
    } else if(mode==14) {
        m.torus("反环",12,8,[](double u,double v){
            double a=2+cos(tau*v);
            return Vec3{a*cos(tau*u),a*sin(tau*u),-sin(tau*v)};
        });
    } else if(mode==15) {
        m.torus("双闭",12,8,[](double u,double v){
            double a=2+cos(tau*v);
            return Vec3{a*cos(tau*u),a*sin(tau*u),sin(tau*v)+.1*v};
        });
    } else if(mode==20 || mode==21) {
        m.polar("坏极点",16,8,[&](double u,double v){
            double r=mode==20 ? 1 : v*(1-v);
            return Vec3{r*cos(tau*u),r*sin(tau*u),v};
        });
    } else {
        auto& p=m.tube("壳",16,8,[&](double u,double v){
            double radius=r+(mode==17? 4*u*(1-u):0);
            return Vec3{radius*cos(tau*u),radius*sin(tau*u),
                        v*8+(mode==16? .1*u:mode==18? .2*sin(2*tau*u):0)};
        });
        if (mode!=19) p.cap();
    }
}
""".encode()


def data(mode=0, **opts):
    return runner.generate(CODE, {"例": mode}, **opts)[0]


def sample(mode=0, **opts):
    return next(samples(data(mode, **opts)))


class FunctionTests(unittest.TestCase):
    def test_cache_parameter_and_rebuild(self):
        with patch.object(runner.subprocess, "run", wraps=runner.subprocess.run) as execute:
            raw, cold, params = runner.generate(CODE, {}, rebuild=True)
        compiler, generator = [c.args[0] for c in execute.call_args_list]
        for argv in (compiler, generator):
            self.assertNotIn("--proc", argv)
            self.assertNotIn("/proc", argv)
            self.assertIn("--unshare-all", argv)
            self.assertIn("--disable-userns", argv)
        self.assertIn("--seccomp", generator)
        self.assertFalse(cold["复用编译"])
        other, hot, _ = runner.generate(CODE, {"半径": 15})
        self.assertTrue(hot["复用编译"])
        self.assertEqual(cold["编译标识"], hot["编译标识"])
        self.assertEqual(params["半径"], [10, 10, 2, 20])
        self.assertNotEqual(raw, other)
        self.assertEqual(raw, data(0))
        self.assertEqual(probe(other, None, 0, 0.5)["坐标mm"], [15, 0, 4])

    def test_argument_validation(self):
        for bad in ({"不存在": 1}, {"半径": 1}, {"半径": True}, {"半径": float("inf")}):
            with self.subTest(arg=bad), self.assertRaises(ValueError):
                runner.generate(CODE, bad)
        with self.assertRaisesRegex(ValueError, "JSON 键重复"):
            main(["函数", str(D / "pendant.cpp"), "--参数", '{"petal_height":13,"petal_height":14}'])
        with self.assertRaises(ValueError):
            main(["待验", "函数", "-"])
        with self.assertRaisesRegex(ValueError, "编译失败"):
            runner.generate(b"void build(Model& x) { typo", {})

    def test_topology_rejections(self):
        for mode, expected in [
            (3, "非有限"),
            (4, "最多"),
            (6, "体积"),
            (7, "翻折"),
            (8, "扇区"),
            (9, "越界"),
            (13, "重复|零向量"),
            (14, "体积"),
            (15, "V 接缝开裂"),
            (16, "U 接缝开裂"),
            (18, "共面"),
        ]:
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, expected):
                sample(mode)

    def test_cylinder_and_cap_uv(self):
        _, m, r = sample(0, tolerance=0.02)
        self.assertEqual(r["开口数"], 0)
        self.assertEqual(m["函数网格"]["格数"], [64, 8])
        self.assertAlmostEqual(r["生成采样偏差mm"], 10 * (1 - np.cos(np.pi / 64)), 8)
        self.assertEqual(len(m["uv"]), sum(map(len, m["faces"])))
        self.assertTrue((m["uv"] >= 0).all() and (m["uv"] <= 1).all())
        self.assertTrue(np.array_equal(m["faces"][63], [63, 0, 64, 127]))
        self.assertEqual(m["uv"][4 * 63 + 1, 0], 1)
        with self.assertRaisesRegex(ValueError, "封口中心"):
            material_point(m, len(m["v"]) - 1)
        with self.assertRaisesRegex(ValueError, "采样上限"):
            data(0, tolerance=1e-8)

    def test_between_nodes_and_derivatives(self):
        _, _, crease = sample(1)
        self.assertEqual(crease["生成采样偏差mm"], 0)
        self.assertGreater(crease["格线抽检"]["切向差度"], 10)
        self.assertIn("切向", crease["提示"][0])
        _, _, curvature = sample(10)
        self.assertAlmostEqual(curvature["格线抽检"]["曲率向量差每mm"], 0.1, 5)
        self.assertLess(curvature["格线抽检"]["切向差度"], 0.001)
        self.assertIn("曲率", curvature["提示"][0])
        _, _, seam = sample(17)
        self.assertGreater(seam["接缝"]["切向差度"], 2)
        self.assertIn("接缝", seam["提示"][0])
        self.assertGreater(sample(2)[2]["生成采样偏差mm"], 0.5)
        _, m, adaptive = sample(2, tolerance=0.08)
        self.assertGreater(m["函数网格"]["格数"][0], 8)
        self.assertEqual(m["函数网格"]["格数"][1], 2)
        self.assertLessEqual(adaptive["生成采样偏差mm"], 0.08)

    def test_direct_mesh(self):
        raw = data(5)
        _, m, r = next(samples(raw))
        self.assertEqual([r["开口数"], len(m["v"]), len(m["f"])], [0, 5, 6])
        self.assertEqual(probe(raw, None, 4, 0)["吸附材料点"], 4)
        with self.assertRaisesRegex(ValueError, "点号"):
            probe(raw, None, 1, 0.7)
        with self.assertRaisesRegex(ValueError, "加密"):
            data(5, density=2)

    def test_wrapped_and_open_edits(self):
        raw = data(19, density=2)
        for t in (0.0, 1.0):
            self.assertEqual(probe(raw, None, t, 0.5)["点"], 256)
        pen = {"半径": 4, "控点": [{"定位": {"UV": [1, 0.5]}, "法向": 0.08}]}
        edited = change(raw, None, [("加笔", pen)])
        _, grid, r = next(samples(edited))
        disp = np.linalg.norm(grid["v"] - grid["original"], axis=1)
        self.assertAlmostEqual(disp[256], 0.08)
        self.assertAlmostEqual(disp[257], disp[287])
        self.assertEqual(disp[0], 0)
        self.assertEqual(disp[-1], 0)
        self.assertEqual(r["修形"][0]["距离"], "参数面")
        with self.assertRaisesRegex(ValueError, "UV"):
            probe(raw, None, 1.01, 0)
        s = data(1)
        _, m, _ = next(samples(s))
        with self.assertRaisesRegex(ValueError, "影响点不足"):
            function_mesh.distances(m)(0, 2.2)
        dist = function_mesh.distances(m)(0, 3.1)
        self.assertFalse(np.isfinite(dist[12]))
        with self.assertRaisesRegex(ValueError, "重采样"):
            change(raw, None, [("对齐", None)])

    def test_skew_metric(self):
        # Non-orthogonal axes. On a plane the true intrinsic metric equals the chord.
        y, x = np.indices((11, 11)).reshape(2, -1)
        p = np.column_stack((x + y, y, x * 0)).astype("<f8")
        raw = function_mesh.pack(
            dict(
                类型="片",
                格数=[10, 10],
                起始格数=[10, 10],
                封口=False,
                点数=len(p),
                直建面数=0,
                源摘要="a" * 64,
                参数={},
                测量=[[0, 0, 0]] * 6,
            ),
            p.tobytes(),
        )
        mesh, _ = function_mesh.load(raw)
        field = function_mesh.distances(mesh)
        np.testing.assert_allclose(field(60, 99), np.linalg.norm(p - p[60], axis=1), atol=1e-12)
        pen = dict(控点=[dict(定位={"UV": [0.5, 0.5]}, 法向=0.03)], 半径=2)
        altered = next(samples(dict(函数面=raw, 修形=pen)))[1]["v"]
        self.assertAlmostEqual(altered[70, 2], 0.03 * 3 / 16)
        np.testing.assert_array_equal(altered[72], p[72])
        self.assertTrue(np.isinf(field(60, 2)[72]))

    def test_passive_roundtrip_and_integrity(self):
        raw = data()
        with patch("cpp_runner.generate", side_effect=AssertionError("配方不应执行源码")):
            loaded, rc = main(["放样", canonical(raw), "--配方"])
            self.assertEqual((loaded, rc), (raw, 0))
            for k, v in [
                ("数据", "YQ=="),
                ("摘要", "0" * 64),
                ("参数", {}),
                ("源码", "void build(Model&){}"),
            ]:
                bad = copy.deepcopy(raw)
                bad["部件"][0]["形体"]["函数面"][k] = v
                with self.subTest(k=k), self.assertRaises(ValueError):
                    next(samples(bad))
            with self.assertRaisesRegex(ValueError, "待复核"):
                marked = copy.deepcopy(raw)
                item = marked["部件"][0]["形体"]
                x = item["函数面"]
                meta, p, table = function_mesh.unpack(x)
                meta["测量"][2][0] = 10
                item["函数面"] = function_mesh.pack(meta, p.tobytes())
                main(["放样", canonical(marked), "--配方"])
        self.assertNotIn("void build", canonical(raw))

    def test_payload_file_boundary(self):
        with tempfile.TemporaryDirectory() as d, patch("loft_payload.CACHE", Path(d)):
            big = {"名称": "演示", "部件": [], "数据": "A" * 1700000}
            wire = loft_payload.wire(big)
            self.assertLess(len(canonical(wire)), 100)
            self.assertEqual(loft_payload.restore(wire), big)
            path = loft_payload.publish(big)
            path.write_bytes(b"{}")
            for fn in (
                lambda: loft_payload.restore(wire),
                lambda: loft_payload.publish(big),
                lambda: loft_payload.read("../escape"),
            ):
                with self.assertRaises(ValueError):
                    fn()
            self.assertEqual(path.read_bytes(), b"{}")

    def test_runtime_restrictions(self):
        self.assertEqual(sample(11)[2]["面数"], 1)
        with self.assertRaisesRegex(ValueError, "函数求值"):
            data(12)
        with patch("cpp_runner.required", side_effect=ValueError("不可用")):
            with self.assertRaisesRegex(ValueError, "不可用"):
                data()

    def test_polar(self):
        with self.assertRaisesRegex(ValueError, "极点未收拢"):
            sample(20)
        self.assertIn("切向", sample(21)[2]["提示"][0])
        path = str(D / "drop.cpp")
        data, rc = main(["函数", path, "--误差", ".015", "--定尺寸", "半径", "X", "8", "--配方"])
        _, m, r = next(samples(data))
        self.assertEqual(rc, 0)
        self.assertEqual(r["开口数"], 0)
        self.assertAlmostEqual(r["尺寸mm"][0], 8, 5)
        u, v = m["函数网格"]["格数"]
        self.assertEqual(len(m["v"]), u * (v - 1) + 2)
        for high in (0, 1):
            points = [probe(data, None, s, high)["点"] for s in (0, 0.2, 0.47, 0.9, 1)]
            self.assertEqual(len(set(points)), 1)
            i = points[0]
            self.assertEqual(material_point(m, i), {"UV": [0, high]})
            dist = function_mesh.distances(m)(i, 1)
            self.assertEqual(dist[i], 0)
            self.assertEqual(np.isfinite(dist).sum() > u, True)
        self.assertEqual(len(m["v"]) - len(m["e"]) + len(m["faces"]), 2)
        with self.assertRaisesRegex(ValueError, "未收敛"):
            main(["函数", path, "--定尺寸", "半径", "X", "100"])

    def test_size_includes_pen_and_preserves_sampling(self):
        path = str(D / "drop.cpp")
        pen = {"半径": 2.5, "控点": [{"定位": {"UV": [0.25, 1]}, "法向": 0.04}]}
        old = main(["函数", path, "--误差", ".02", "--倍率", "2", "--加笔", canonical(pen)])[0]
        new, rc = main(
            ["函数", path, "--沿用", old["函数生成"]["配方文件"], "--定尺寸", "高度", "Z", "11"]
        )
        self.assertEqual(rc, 0)
        meta = new["函数生成"]
        self.assertEqual((meta["倍率"], meta["误差要求mm"]), (2, 0.02))
        self.assertAlmostEqual(meta["参数"]["高度"], 10.96, 5)
        self.assertAlmostEqual(new["部件"]["露珠"]["修形后尺寸mm"][2], 11, 5)

    def test_resume(self):
        path = str(D / "patch.cpp")
        active = ["函数", path, "--参数", '{"lift_height":0.1}', "--加笔"]
        pen = {"半径": 3, "控点": [{"定位": {"UV": [0.5, 0.5]}, "法向": 0.02}]}
        old = main([*active, canonical(pen)])[0]["函数生成"]["配方文件"]
        res, rc = main(["函数", path, "--沿用", old, "--倍率", "2", "--取点", ".5", ".5"])
        self.assertEqual((rc, res["点"], res["坐标mm"]), (0, 12960, [0, 0, 0.12]))
        with self.assertRaisesRegex(ValueError, "同一份源码"):
            main(["函数", str(D / "bracelet.cpp"), "--沿用", old])
        pen["控点"][0]["定位"] = 3280
        bound = main([*active, canonical(pen)])[0]["函数生成"]["配方文件"]
        with self.assertRaisesRegex(ValueError, "非 UV"):
            main(["函数", path, "--沿用", bound, "--倍率", "2"])


def verify():
    from region_test import RegionTests
    from sculpt_test import SculptTests

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(FunctionTests)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(RegionTests))
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(SculptTests))
    result = unittest.TestResult()
    suite.run(result)
    if not result.wasSuccessful():
        raise ValueError(
            "函数自测失败 "
            + " ".join(
                str(case) + " " + reason[-600:] for case, reason in result.failures + result.errors
            )
        )
    return dict(函数用例=result.testsRun, 启动次数=0)


if __name__ == "__main__":
    unittest.main()
