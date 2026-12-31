"""Independent image picks, exact depth and indexed component checks."""

import unittest
from copy import deepcopy

import numpy as np

from cover_cli import square
from morpheion_agentkit import locks
from morpheion_agentkit.ornament import Assembly
from morpheion_agentkit.photo_cover import _project, clip_limits
from morpheion_agentkit.photo_pick import capture
from morpheion_agentkit.photo_profile import nearest
from morpheion_agentkit.photo_recipe import lens, matrix
from morpheion_agentkit.pick_parts import describe
from pick_cli import example, summary


class Pick(unittest.TestCase):
    def setUp(self):
        self.doc = example()
        self.view = self.doc["机位"]
        self.mesh = self.doc["网格"]
        self.center = [256, 256]

    def trial(self, **kwargs):
        return capture(self.mesh, self.view, self.doc["像素"], **kwargs)

    def test_four(self):
        r = self.trial()
        self.assertEqual(r["统计"], {"独占": 2, "共深待判": 1, "未命中": 1})
        self.assertEqual([k["距首层mm"] for k in r["逐点"][0]["逐层"]], [0.0, 29.0, 29.0, 90.0])
        self.assertEqual(r["逐点"][1]["首层数"], 2)

    def test_deterministic(self):
        before = deepcopy(self.doc)
        a = self.trial()
        self.assertEqual(before, self.doc)
        self.mesh = dict(reversed(self.mesh.items()))
        self.assertEqual(a, self.trial())

    def test_limit(self):
        r = self.trial(limit=1)
        self.assertEqual(r["逐点"][0]["遗漏层数"], 3)
        self.assertEqual(r["逐点"][1]["首层数"], 2)
        self.assertEqual(r["逐点"][1]["结果"], "共深待判")
        self.assertEqual(summary(r)["逐点"][-1]["逐层"], [])
        for n in [0, 65, False]:
            with self.assertRaises(ValueError):
                self.trial(limit=n)

    def test_tolerance(self):
        self.mesh["右片"][0][0][1] += 0.05
        for p in self.mesh["右片"][0][1:]:
            p[1] += 0.05
        self.assertEqual(self.trial(tolerance=0.001)["逐点"][1]["结果"], "独占")
        self.assertEqual(self.trial(tolerance=0.07)["逐点"][1]["结果"], "共深待判")

    def test_shared_edge(self):
        self.mesh = {"正": square(-80, 80, -80, 80, 10.0)}
        self.doc["像素"] = [[254, 257]]
        r = self.trial()["逐点"][0]
        self.assertEqual(r["总层数"], 1)
        self.assertEqual(r["逐层"][0]["三角序"], 0)
        self.assertAlmostEqual(min(r["逐层"][0]["重心权"]), 0.0)

    def test_bad_pixels(self):
        for pts in (
            [],
            [[0, 0], [0, 0]],
            [[0.0, 0]],
            [[False, 0]],
            [[512, 0]],
            [[0, 512]],
            [[-1, 0]],
            [[1]],
            None,
            [[0, 0]] * 1025,
        ):
            self.doc["像素"] = pts
            with self.assertRaises(ValueError):
                self.trial()

    def test_clip(self):
        for clip in [[3000.0, 3200.0], [1.0, 3000.0], [20.0, 10.0]]:
            with self.assertRaises(ValueError):
                self.trial(clip_mm=clip)

    def test_mesh(self):
        for invalid in [
            {},
            {"件": [[[0, 0, 0]], [[0, 0, 0]]]},
            {"件": [[[0, 0, 0]], [[0, 1, 2]]]},
            {"件": [[[0, 0, float("nan")]] * 3, [[0, 1, 2]]]},
        ]:
            with self.assertRaises(ValueError):
                capture(invalid, self.view, [self.center])

    def test_orientation(self):
        a = self.trial()
        for _, f in self.mesh.values():
            for row in f:
                row.reverse()
        b = self.trial()
        self.assertEqual(a["统计"], b["统计"])
        self.assertNotEqual(a["场景几何"], b["场景几何"])
        self.assertTrue(np.allclose(a["逐点"][0]["逐层"][0]["落点mm"], b["逐点"][0]["逐层"][0]["落点mm"]))

    def test_parallel(self):
        self.mesh = {"窄边": [[[0, 0, -2], [0, 1, 1], [0, 0, 3]], [[0, 1, 2]]]}
        self.assertEqual(self.trial()["统计"], {"未命中": 4})

    def test_divide(self):
        axis = np.arange(15)
        x, z = np.meshgrid(axis, axis)
        p = np.column_stack([x.ravel() * 11 - 70, x.ravel() ** 2 * 0.4, z.ravel() * 8.0 - 55])
        f = [(i, i + 1, i + 15) for i in range(209) if i % 15 < 14]
        requests = [[int(i), int(j)] for i in range(32, 492, 23) for j in range(33, 467, 18)]
        for mode in ["正交", "透视"]:
            view = lens(dict(self.view, 角度=[17.0, 11.0], 转屏度=7.0, 视距mm=1000.0, 镜头=mode))
            proj = _project(p, view, matrix(view, 1.0), 512, 512, clip_limits(view, None))
            truth = nearest(proj, np.asarray(f), np.array(requests) + 0.5, mode == "透视")
            result = capture({"面片": [p, f]}, view, requests)
            self.assertGreater(result["统计"].get("独占", 0), 30)
            for t, s in zip(truth, result["逐点"], strict=True):
                if np.isinf(t):
                    self.assertEqual(s["总层数"], 0)
                    continue
                h = s["逐层"][0]
                self.assertAlmostEqual(h["轴深mm"], t)
                self.assertAlmostEqual(sum(h["重心权"]), 1.0)
                pos = np.array(h["重心权"]) @ p[h["点号"]]
                np.testing.assert_allclose(pos, h["落点mm"], atol=1e-10)
                screen = _project(pos[None, :], view, matrix(view, 1.0), 512, 512, clip_limits(view, None))
                np.testing.assert_allclose(screen[0, :2], np.array(s["像素"]) + 0.5, atol=1e-8)

    def test_named(self):
        p, a = square(-60, 60, -60, 60, -11)
        q, b = square(-60, 60, -60, 60, 15)
        self.mesh = {"同件": [p + q, a + (np.array(b) + 4).tolist()]}
        slices = {"同件": [dict(名称="前", 点数=4, 横点=2), dict(名称="后", 点数=4)]}
        self.assertEqual(self.trial()["逐点"][0]["总层数"], 1)
        data = self.trial(groups=slices)["逐点"][0]
        self.assertEqual([k["分段"] for k in data["逐层"]], ["前", "后"])
        self.assertEqual(data["逐层"][0]["总环数"], 2)
        self.mesh["同件"][1].append([2, 3, 7])
        with self.assertRaisesRegex(ValueError, "跨过分段"):
            self.trial(groups=slices)

    def test_partial(self):
        for doc in [
            {"无": []},
            {"底板": []},
            {"底板": None},
            {"底板": [dict(名称="一", 点数=3)]},
            {"底板": [dict(名称="一", 点数=4, 横点=3)]},
        ]:
            with self.assertRaises(ValueError):
                self.trial(groups=doc)

    def test_locks(self):
        doc = {"束组": []}
        for i, kind in enumerate(["束", "片"]):
            a = dict(名称="束" + str(i), 层="一", 路径=[[i, 0, 0, 2, 0.9, 0], [i, 0, 12, 1, 0.4, 0]])
            if kind == "片":
                a["类型"] = kind
            doc["束组"].append(a)
        locks0 = locks.describe(doc)["一"]
        n = len(locks0[0].points)
        m = sum(len(l.points) for l in locks0)
        x = np.r_[locks0[0].index, n + locks0[1].index]
        sizes = np.r_[locks0[0].sizes, locks0[1].sizes]
        r = describe(doc, True, m, x, sizes)
        self.assertEqual([i["横点"] for i in r], [12, 5])
        with self.assertRaises(ValueError):
            describe(doc, True, m, x[::-1], sizes)

    def test_hard_parts(self):
        common = dict(中心=[0, 0, 0], 横轴=[13, 0, 0], 纵轴=[0, 15, 0])
        rows = [
            dict(名="主环", 形="环", 管半径=0.24, **common),
            dict(名="碎晶", 形="晶石", **common),
            dict(名="明珠", 形="珠", **common),
            dict(名="连杆", 形="圆线", 路径=[[0, 0, 0, 0.3], [3, 2, 2, 0.2]]),
            dict(
                名="叶片",
                形="翼片",
                正向=[0, 1, 0],
                路径=[[0, 0, 0, 2, 2, 0.3, 0], [0, 0, 14, 3, 3, 0.2, 0]],
            ),
        ]
        doc = dict(组名="硬件", 零件=rows)
        a = Assembly(doc)
        x, sizes, *_ = a.buffers()
        labels = describe(doc, False, a.n, x, sizes)
        self.assertEqual(
            [dict(名称=p.name, 点数=len(p.points), 横点=p.cols) for p in a.parts.values()], labels
        )
        with self.assertRaises(ValueError):
            describe(doc, False, a.n, x, sizes[::-1])

    def test_cropped(self):
        self.mesh = {"整面": square(-400, 400, -400, 400, 0)}
        self.doc["像素"] = [[0, 0], [0, 511], [511, 511], [511, 0]]
        r = self.trial()
        self.assertEqual(r["统计"], {"独占": 4})
        p, q = [s["逐层"][0]["落点mm"] for s in r["逐点"][:2]]
        self.assertGreater(p[2], q[2])
        self.assertAlmostEqual(p[0], -100 + 100 / 512)


def run():
    x = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(Pick))
    if not x.wasSuccessful():
        raise ValueError("取面自测失败")
    return dict(取面自测=x.testsRun)
