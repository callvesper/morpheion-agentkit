"""Clipping, counterexamples, pose invariance and true camera reconstruction."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from cover_cli import square
from morpheion_core.photo_profile import trace
from morpheion_core.photo_recipe import lens, matrix
from morpheion_core.silhouette import measure
from rim_cli import example


class TestRim(unittest.TestCase):
    def setUp(self):
        case = example()
        self.view = case["机位"]
        self.groups = case["分组"]
        self.window = case["范围mm"]
        self.rows = case["行px"]

    def run_frame(self, **extra):
        return trace(self.groups, self.view, "双层", self.rows, window=self.window, **extra)

    def test_cut(self):
        v, f = self.groups["双层"][0]
        old = measure(v, f, dict(像素每mm=2, 原点px=[200, 160], 行=[160], 范围mm=self.window))
        self.assertEqual(old[0]["横坐标px"], [104, 296])
        x = self.run_frame()
        self.assertEqual(x["状态计数"], dict(缺测=4, 可见=5, 同屏遮挡=1))
        row = x["逐行"][2]
        self.assertAlmostEqual(row["左"]["横坐标px"], 132)
        self.assertAlmostEqual(row["右"]["横坐标px"], 268)
        self.assertEqual(row["左"]["首层"], ["斜前条"])

    def test_missing_does_not_fill(self):
        self.window = [[-20, -50, -50], [20, 50, 50]]
        r = self.run_frame()
        self.assertEqual(r["状态计数"], dict(缺测=10))

    def test_self(self):
        self.groups["双层"].append(square(-60, 60, -14, 14, -27))
        x = self.run_frame()["逐行"][2]
        self.assertEqual(x["左"]["状态"], "同屏遮挡")
        self.assertEqual(x["右"]["状态"], "自身遮挡")

    def test_tie(self):
        self.groups["斜前条"] = [square(-41, -26, -22, 22, -17.005)]
        self.assertEqual(self.run_frame(tolerance=0.007)["逐行"][2]["左"]["状态"], "共深待判")
        self.assertEqual(self.run_frame()["逐行"][2]["左"]["状态"], "同屏遮挡")

    def test_inverted(self):
        first = self.run_frame()
        for shapes in self.groups.values():
            for p, f in shapes:
                for tri in f:
                    tri.reverse()
        second = self.run_frame()
        self.assertEqual(first["状态计数"], second["状态计数"])

    def test_discontinuous(self):
        self.groups["双层"][0][1][0].reverse()
        with self.assertRaises(ValueError):
            self.run_frame()

    def test_nonmanifold(self):
        f = self.groups["双层"][1][1]
        f.append([0, 2, 1])
        with self.assertRaises(ValueError):
            self.run_frame()

    def test_perspective(self):
        self.view.update(镜头="透视", 视距mm=422, 转屏度=23, 角度=[24, -19])
        self.window = None
        m = matrix(lens(self.view), 1.0)
        reads = 0
        for rec in self.run_frame()["逐行"]:
            for part in ("左", "右"):
                pt = rec[part]
                if pt["状态"] == "缺测":
                    continue
                j = pt["网格序"]
                ab = np.array(self.groups["双层"][j][0])[pt["边"]]
                world = np.array(pt["落点mm"])
                self.assertLess(np.linalg.norm(np.cross(ab[1] - ab[0], world - ab[0])), 1.0e-8)
                x, y, z = (world - m[:3, 3]) @ m[:3, :3]
                self.assertAlmostEqual(200 - 2 * 422 * x / z, pt["横坐标px"])
                self.assertAlmostEqual(160 + 2 * 422 * y / z, rec["行px"])
                self.assertAlmostEqual(-z, pt["轴深mm"])
                reads += 1
        self.assertGreaterEqual(reads, 4)

    def test_bounds(self):
        for rows in ([], [160, 160], [-0.25], [320], [80, 20], [True]):
            self.rows = rows
            with self.assertRaises(ValueError):
                self.run_frame()

    def test_screen(self):
        self.window = None
        self.groups["双层"] = [square(-125, 110, -75, 75, -500)]
        self.assertEqual(self.run_frame()["状态计数"], {"画外": 10})

    def test_guided(self):
        from rim_cli import measure as inspect

        case = example()
        case.pop("范围mm")
        case.pop("行px")
        case.update(
            行段px=[100, 180],
            选边={"折线px": [[270, 100], [266, 180]], "半宽px": 9},
            错行步距px=[4, 6],
            对照分组=case["分组"],
        )
        r = inspect(case)
        self.assertEqual(r["状态计数"], {"可见": 81})
        self.assertEqual(r["逐行"][0]["指定"]["横坐标px"], 268.0)
        self.assertEqual(r["对照"]["指定"]["可比组数"], 10)
        self.assertEqual(r["对照"]["指定"]["最大横移px"], 0)
        self.assertEqual(r["转角"]["指定"]["转角绝对峰值度"], 0.0)
        case["选边"].update(折线px=[[132, 180], [132, 100]])
        r = inspect(case)
        self.assertGreater(r["状态计数"]["同屏遮挡"], 0)
        self.assertFalse(r["对照"]["指定"]["全段可比"])
        self.assertEqual(r["对照"]["指定"]["可比组数"], 0)
        self.assertIn(160, r["转角"]["指定"]["缺测行"])

    def test_ambiguity(self):
        guide = dict(折线px=[[314, 100], [314, 200]], 半宽px=50)

        def read():
            return trace(self.groups, self.view, "双层", [110, 120, 130], guide=guide)

        self.assertEqual(read()["状态计数"], {"多边待判": 3})
        guide["侧"] = "左"
        self.assertEqual(read()["逐行"][0]["指定"]["横坐标px"], 268.0)
        guide["侧"] = "右"
        self.assertEqual(read()["逐行"][0]["指定"]["横坐标px"], 360.0)
        guide["折线px"][1][1] = 111
        with self.assertRaises(ValueError):
            read()

    def test_shift(self):
        for kind in ("透视", "正交"):
            self.view.update(镜头=kind, 镜移=[0.1, -0.15])
            self.rows = [100]
            now = self.run_frame()["逐行"][0]["右"]
            self.view.pop("镜移")
            self.rows = [160]
            old = self.run_frame()["逐行"][0]["右"]
            self.assertAlmostEqual(now["横坐标px"], old["横坐标px"] - 40)
            np.testing.assert_allclose(now["落点mm"], old["落点mm"])

    def test_gaps(self):
        from morpheion_core.rim_detail import read

        rows = [dict(行px=i, 右=dict(状态="可见" if i != 4 else "缺测", 横坐标px=i * i)) for i in range(12)]
        result = read(rows, "右", [3], "右")
        self.assertEqual(result["缺测行"], [3, 4, 5])
        self.assertEqual(result["错行复测"][0]["各起点峰值度"], [None] * 3)

    def test_closed(self):
        # Octahedron. None of these contours is an open edge.
        p = np.array([[1, 0, 0], [0, 0, 1], [-1, 0, 0], [0, 0, -1], [0, -1, 0], [0, 1, 0]], float) * 30
        f = []
        for j in range(4):
            f.extend([[4, j, (j + 1) % 4], [5, (j + 1) % 4, j]])
        self.groups = {"双层": [(p, np.array(f))]}
        self.rows = [130, 160, 190]
        rows = self.run_frame()["逐行"]
        self.assertEqual([r["左"]["横坐标px"] for r in rows], [170, 140, 170])
        self.assertTrue(all(not r[k]["开边"] and r[k]["状态"] == "可见" for k in ("左", "右") for r in rows))


def run():
    v = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(TestRim))
    if not v.wasSuccessful():
        raise ValueError("轮廓边测试失败")
    return dict(轮廓边测试=v.testsRun)


if __name__ == "__main__":
    import bpy
    from plugin_test import installed
    from paint_study import module

    bpy.ops.wm.read_factory_settings(use_empty=True)
    c = bpy.context
    with installed() as kit:
        scene = module(kit, "photo_scene")
        setup = module(kit, "photo_recipe")
        m = bpy.data.meshes.new("Screen")
        m.from_pydata(
            [(-0.025, 0, -0.045), (0.025, 0, -0.045), (0.025, 0, 0.045), (-0.025, 0, 0.045)],
            [],
            [(0, 1, 2, 3)],
        )
        m.update()
        obj = bpy.data.objects.new("Screen", m)
        c.scene.collection.objects.link(obj)
        example = setup.example(width=200)
        for cam in example["机位"]:
            cam.update(尺寸=[400, 320], 角度=[0, 0], 镜移=[0.10, -0.15])
        scene.create(c, example)
        errors = []
        for index in range(2):
            scene.switch(c, index, 0)
            c.view_layer.objects.active = obj
            obj.select_set(True)
            opt = c.window_manager.morpheion_agentkit_photo
            for y in (60, 150):
                opt.px, opt.py = 210, y
                assert bpy.ops.morpheion_agentkit.photo(action="ADD_POINT") == {"FINISHED"}
            assert bpy.ops.morpheion_agentkit.photo(action="TRACE") == {"FINISHED"}
            report = json.loads(opt.report)
            errors.append(report["投影峰差px"])
            assert report["状态计数"] == {"可见": 91}
            assert abs(report["逐行"][0]["指定"]["横坐标px"] - 210) < 0.001
            assert bpy.ops.morpheion_agentkit.photo(action="CLEAR_PATH") == {"FINISHED"} and not opt.path
        scene.revoke(c)
    (Path(sys.argv[-2]) / "shift.json").write_text(json.dumps(errors))
