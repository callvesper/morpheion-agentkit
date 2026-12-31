"""Check attribution with unchanged 4.9 measurements, negative controls, and nearby layers."""

import unittest
import numpy as np

from morpheion_agentkit.density import material, compare
from morpheion_agentkit.landform import Patch
from morpheion_agentkit.loft import build
from morpheion_agentkit.retopology import Draft
from morpheion_agentkit.stations import assess, explain
from station_examples import example
from station_cli import command


def sample(k):
    doc, z = example(k)
    return build(doc["部件"][0]["形体"])[0], z


class Stations(unittest.TestCase):
    def test_no_new_acceptance(self):
        for name in ("稀疏", "转折", "细筒", "开口", "弧片", "双层"):
            m, z = sample(name)
            a = assess(m, None, [z], True)[0]
            b = assess(m, None, [z])[0]
            self.assertEqual(
                {k: v for k, v in a["原网"].items() if k != "逐站"},
                {k: v for k, v in b["原网"].items() if k != "缺测示例"},
            )
            for row in a["原网"]["逐站"]:
                if row.get("另尺度参考"):
                    self.assertTrue(row["沿面缺测"])
                    self.assertNotEqual(row["另尺度参考"]["另测半径mm"], row["半径mm"])
                    self.assertIsNone(row["沿面残差mm"])
                if "原窗口" not in row:
                    self.assertIn(row["归因"], ("测站失配", "触边待判"))
                    continue
                for key in ("原窗口", "逐站沿面"):
                    win = row[key]
                    self.assertEqual(sum(win["内中外圈"]), win["样本数"])
                    self.assertEqual(sum(win.get("方位分布", [])), win["外环方向数"])
                self.assertEqual(row["球内点数"], row["球内不连通"] + row["连通点数"])
                self.assertEqual(
                    row["连通点数"], row["同侧排除"] + row["原窗另裁"] + row["原窗口"]["样本数"]
                )

    def test_4_9_counts(self):
        for kind in ("弧片", "细筒", "双层"):
            src, z = example(kind)
            del z["尺度"]
            d = Draft(src).run([dict(操作="细分", 定位=z["定位"], 半径=1.7, 保面=True)])
            original = compare(d, [z], True)[0]
            r = assess(material(d.original, d.coarse), material(d.net, d.fine), [z], True)[0]
            self.assertEqual((r["原测站点号"], r["尺度mm"]), (original["测站点号"], original["尺度mm"]))
            for k, key in (("原窗口", "原窗缺测"), ("逐站沿面", "沿面缺测")):
                self.assertEqual(original[k]["原缺测"], r["原网"][key])
                self.assertEqual(original[k]["新缺测"], r["密网"][key])
                for s, v in r[k].items():
                    self.assertEqual(v, original[k][s])

    def test_parallel_normals(self):
        # Duplicate part of a mesh without joining either side. Both have
        # identical normals, with the second sheet much closer than a 1-ring.
        m, z = sample("弧片")
        p = m["v"]
        shifted = p + [0, 0, 0.001]
        mesh = {k: np.vstack((m[k], m[k] + len(p))) for k in ("f", "e")}
        mesh["v"] = np.vstack((p, shifted))
        base = Patch(m, z["定位"], z["半径"])
        check = Patch(mesh, z["定位"], z["半径"])
        ids = base.ix[base.stations(39)[0]]
        for key in ids:
            for r in z["尺度"]:
                a = explain(base, int(key), r, None, None, True)
                b = explain(check, int(key), r, None, None, True)
                self.assertGreater(b["球内不连通"], 0)
                for side in ("原窗口", "逐站沿面"):
                    self.assertEqual(a[side], b[side])
                    self.assertLess(max(b[side]["样本点号"]), len(p))

    def test_turning_evidence(self):
        m, z = sample("转折")
        rows = assess(m, None, [z], True)[0]["原网"]["逐站"]
        q = [x for x in rows if x["归因"] == "表面转向"]
        self.assertTrue(q)
        for x in q:
            self.assertGreater(x["逐站沿面"]["转向落入缺口"], 0)
            self.assertIsNone(x["沿面残差mm"])
            self.assertGreater(x["逐站沿面"]["最大缺口度"], 80)

    def test_window_clipping(self):
        m, z = sample("细筒")
        q = assess(m, None, [z], True)[0]["原网"]
        self.assertEqual(q["归因"], {"中心窗裁切": q["原窗缺测"]})
        for row in q["逐站"]:
            if row["归因"] == "中心窗裁切":
                self.assertGreater(row["原窗另裁"], 0)
                self.assertIsNotNone(row["沿面残差mm"])

    def test_options(self):
        for args in (
            [],
            ["--示例", "x"],
            ["--示例", "双层", "--回装", "--回装"],
            ["s", "--点", "2"],
            ["s", "--点", "-1", "--半径", "2"],
            ["s", "--测区", "[]", "--点", "1"],
        ):
            with self.assertRaises(ValueError):
                command(args)
        m, z = sample("弧片")
        for v in (
            [],
            [dict(z, 尺度=[])],
            [dict(z, 尺度=[2, 2])],
            [dict(z, 定位=False)],
            [dict(z, 半径=float("nan"))],
            [dict(z, 尺度=[20])],
            [dict(z, 未知=1)],
        ):
            with self.assertRaises(ValueError):
                assess(m, None, v)

    def test_unmatched(self):
        m, z = sample("弧片")
        p = Patch(m, z["定位"], z["半径"])
        row = explain(p, 0, 1, "超出", "超出")
        self.assertEqual(row["归因"], "测站失配")
        self.assertFalse("另尺度参考" in row)

    def test_one_station(self):
        args = ["--示例", "细筒"]
        baseline, expected = command(args, True)
        table = baseline["测区"][0]["原网"]
        for row in (
            next(x for x in table["逐站"] if x["原窗缺测"]),
            next(x for x in table["逐站"] if not x["原窗缺测"]),
        ):
            select = args + ["--查站", str(row["点号"]), str(row["档"])]
            for detail in (True, False):
                out, status = command(select, detail)
                self.assertEqual(status, expected)
                self.assertEqual(out["未覆盖"], baseline["未覆盖"])
                result = out["测区"][0]["原网"]
                self.assertNotIn("逐站", result)
                self.assertEqual(result["归因"], table["归因"])
                picked = result["查站"]
                self.assertEqual(picked["归因"], row["归因"])
                for window in ("原窗口", "逐站沿面"):
                    self.assertEqual(picked[window]["最大缺口度"], row[window]["最大缺口度"])
                    self.assertEqual("样本点号" in picked[window], detail)
        for bad in (
            ["512"],
            ["512", "-1"],
            ["512", "3"],
            ["999999", "0"],
            ["512", "0", "--查站", "512", "1"],
        ):
            with self.assertRaises(ValueError):
                command([*args, "--查站", *bad])

    def test_radial_arcs(self):
        # A regular cylinder has 9 degrees between facets. Its developed
        # cross-section must follow that surface, not a chord through it.
        for kind in ("细筒", "转折", "双层"):
            raw, z = example(kind)
            r = command(["--示例", kind, "--查站", str(z["定位"]), "2", "--展开"], True)[0]
            row = r["测区"][0]["原网"]["查站"]["展开"]
            self.assertIsNone(row["缺测"])
            self.assertEqual(row["有效方向"], 24)
            for name, side in row["分侧截面"].items():
                pts = np.array(side["截面点mm"])
                expected = z["尺度"][2]
                arc = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())
                self.assertAlmostEqual(arc, expected, places=5)
                self.assertAlmostEqual(np.linalg.norm(pts[-1] - pts[0]), side["弦长mm"], places=5)
                self.assertLessEqual(side["弦长mm"], expected + 1e-6)
                if kind == "双层":
                    self.assertEqual(side["弦高mm"], 0)
                    self.assertEqual(side["弦长mm"], expected)
                elif kind == "细筒":
                    self.assertLessEqual(row["最大折转度"], 9.01)
            self.assertEqual(row["急转候选"], kind == "转折")

    def test_unfold_is_separate(self):
        args = ["--示例", "转折", "--查站", "572", "0"]
        base, old = command(args)
        out, rc = command([*args, "--展开"])
        self.assertEqual(old, rc)
        row = out["测区"][0]["原网"]["查站"]
        section = row.pop("展开")
        self.assertEqual(base["测区"][0]["原网"]["查站"], row)
        self.assertIsNotNone(row["沿面缺测"])
        self.assertIsNone(section["缺测"])
        self.assertLess(section["缺口偏角度"], 8)
        self.assertEqual(section["截面依据"], "沿面缺口")
        with self.assertRaises(ValueError):
            command([*args, "--展开", "--展开"])

    def test_rigid_turn_and_identical_pair(self):
        values = []
        for angle in (0.0, 39.0):
            doc, z = example("转折", 1, angle)
            mesh = build(doc["部件"][0]["形体"])[0]
            row = assess(mesh, mesh, [z], True, develop=True)[0]
            self.assertEqual(row["展开对比"]["同向可比"], row["项数"])
            self.assertEqual(row["展开对比"]["残差最大变化mm"], 0)
            self.assertEqual(row["展开对比"]["新增急转候选数"], 0)
            values.append([(r["点号"], r["档"], r["展开"]["展开残差mm"]) for r in row["原网"]["逐站"]])
        # Symmetric farthest-point ties may choose different stations after rotation.
        common = {tuple(v[:2]): v[2] for v in values[1]}
        diffs = [abs(v[2] - common[v[:2]]) for v in values[0] if v[:2] in common]
        self.assertGreater(len(diffs), 20)
        self.assertLess(max(diffs), 1e-6)

    def test_insufficient_never_filled_by_interpolation(self):
        out, rc = command(["--示例", "稀疏", "--展开", "--查站", "684", "0"])
        self.assertEqual(rc, 2)
        k = out["测区"][0]["原网"]["查站"]["展开"]
        self.assertLess(k["材料点数"], 22)
        self.assertTrue(k["缺测"])
        self.assertNotIn("展开残差mm", k)

    def test_zero_and_stale_section(self):
        from copy import deepcopy
        from morpheion_agentkit.review_data import edge_stamp, seal, checked
        from morpheion_agentkit.packet import surface_id
        from morpheion_agentkit.section_review import layer

        m, z = sample("转折")
        row = assess(m, None, [z], True, focus=(572, 0), develop=True)[0]["原网"]["查站"]
        sig = surface_id(m["v"], m["f"])
        self.assertTrue(np.any((m["v"] == 0) & np.signbit(m["v"])))
        fixed = dict(m, v=m["v"] + 0.0)
        self.assertEqual(sig, surface_id(fixed["v"], m["f"]))
        raw = checked(
            seal(
                dict(
                    类型="截面",
                    版本=1,
                    部件="转折",
                    点档=[572, 0],
                    指纹={"原网": sig},
                    连边摘要={"原网": edge_stamp(m["e"])},
                    测站={"原网": row},
                )
            )
        )
        state = layer(raw, fixed)
        self.assertEqual((state["peak"], len(state["curves"])), (572, 2))
        shifted = fixed["v"].copy()
        shifted[572, 0] += 1e-12
        for changed in (dict(fixed, v=shifted), dict(fixed, e=m["e"][:-1]), dict(fixed, f=m["f"][::-1])):
            with self.assertRaisesRegex(ValueError, "过期"):
                layer(raw, changed)
        bad = deepcopy(raw)
        bad["测站"]["原网"]["展开"]["分侧截面"]["正向"]["弦高mm"] += 0.1
        with self.assertRaisesRegex(ValueError, "弦高"):
            layer(bad, fixed)
        for params in (
            ["--桌面"],
            ["--展开", "--定位"],
            ["--查站", "572", "0", "--定位"],
            ["--视角", "5", "5"],
        ):
            with self.assertRaises(ValueError):
                command(["--示例", "转折", *params])

    def test_all_rays_must_match(self):
        from morpheion_agentkit.develop import aligned_rays, RAYS

        x = np.tile([0.0, 0.0, 1.0], (RAYS, 1))
        b = dict(中断射线=[], 分侧截面={"正向": {"射线号": 0}, "反向": {"射线号": 12}})
        y = x.copy()
        y[6] = [1, 0, 0]
        self.assertTrue(aligned_rays(b, b, x, x))
        self.assertFalse(aligned_rays(b, b, x, y))
        missed = dict(b, 中断射线=[6])
        self.assertTrue(aligned_rays(missed, missed, x, y))
        self.assertFalse(aligned_rays(b, missed, x, y))

    def test_returning_flank_keeps_the_requested_heading(self):
        from morpheion_agentkit.develop import Sections, Surface

        m, z = sample("细筒")
        patch = Patch(m, z["定位"], 6)
        j = patch.k
        cuts = Sections(Surface(patch), j, patch.p[patch.nbr[j].min()] - patch.p[j], 6.5)
        # A 5 mm transverse section meets the back of this cylinder. A longitudinal
        # one is complete, and so is a shorter section in the requested direction.
        ok = cuts.read(5, None, True)
        self.assertIsNone(ok["缺测"])
        self.assertEqual(ok["中断"], {"面片折返": 4})
        ray = ok["中断射线"][0]
        target = dict(拟合法向=patch.n[j].tolist(), 缺口中向=cuts.axes[ray].tolist())
        short = cuts.read(4.7, target, True)
        self.assertEqual(short["分侧截面"]["正向"]["射线号"], ray)
        missing = cuts.read(5, target, True)
        self.assertEqual(missing["有效方向"], 20)
        self.assertEqual(missing["缺测"], "指定分侧截面未走全")
        self.assertNotIn("分侧截面", missing)
        self.assertNotIn("展开残差mm", missing)
        self.assertEqual(cuts.read(5.5, target, True)["缺测"], "展开方向不足")

    def test_neighbor_pair_never_fills_original(self):
        from morpheion_agentkit.develop import Sections, Surface

        reference = None
        for density, angle in ((1, 0), (1, 39), (2, 19), (3, -35)):
            raw, z = example("折返", density, angle)
            m = build(raw["部件"][0]["形体"])[0]
            p = Patch(m, z["定位"], z["半径"])
            j = p.k
            s = Sections(Surface(p), j, p.p[p.nbr[j].min()] - p.p[j], 5.2)
            extra = {}
            short = s.read(5.0, None, False, extra)
            self.assertEqual(bool(short["缺测"]), density == 1)
            self.assertEqual("邻向参考" in extra, density == 1)
            extra = {}
            row = s.read(5.16, None, True, extra)
            self.assertEqual(row, s.read(5.16, None, True))
            self.assertEqual(row["缺测"], "指定分侧截面未走全")
            self.assertEqual(row["中断射线"], [0, 11, 12, 23])
            self.assertNotIn("分侧截面", row)
            near = extra["邻向参考"]
            self.assertEqual(near["指定射线"], [0, 12])
            self.assertEqual(near["偏移格"], 1)
            for a in near["偏角度"]:
                self.assertLess(abs(a - 15), 0.05)
            for rec in extra["中断来源"]:
                self.assertLess(rec["已走mm"], 5.16)
                self.assertTrue(set(rec["止边"]) < set(rec["折返面"]))
                self.assertLessEqual(rec["法向点积"], -0.5)
                self.assertEqual("路径mm" in rec, rec["射线号"] in (0, 12))
            for k, ray in (("正向", 1), ("反向", 13)):
                side = near["分侧截面"][k]
                self.assertEqual(side["射线号"], ray)
                path = np.array(side["截面点mm"])
                self.assertAlmostEqual(np.linalg.norm(np.diff(path, axis=0), axis=1).sum(), 5.16, 5)
                # An inscribed regular cylinder has a known sagitta bound.
                radius = np.hypot(path[:, 0], path[:, 2])
                self.assertGreaterEqual(radius.min(), 2.4 * np.cos(np.pi / (40 * density)) - 1e-6)
                self.assertLessEqual(radius.max(), 2.4 + 1e-6)
            heights = near["分侧截面"]["正向"]["法向高度mm"]
            if reference is None:
                reference = heights
            np.testing.assert_allclose(heights, reference, atol=1e-6 if density == 1 else 0.02)

    def test_neighbor_no_stitch_and_no_opening(self):
        from morpheion_agentkit.develop import Sections, Surface

        m, z = sample("折返")
        p = Patch(m, z["定位"], z["半径"])
        j = p.k
        s = Sections(Surface(p), j, p.p[p.nbr[j].min()] - p.p[j], 5.2)
        live = np.ones(24, bool)
        live[[0, 12, 1, 23, 2, 22]] = False
        self.assertIn("未取原因", s.neighbor(0, live, 5.16, False))
        live[[23, 22]] = True
        live[[11, 10]] = False
        self.assertIn("未取原因", s.neighbor(0, live, 5.16, False))
        for name in ("开口", "双层", "稀疏"):
            m, z = sample(name)
            rows = assess(m, None, [z], True, nearby=True)[0]["原网"]
            self.assertEqual(rows["邻向复查"]["指定中断"], 0)
            if name == "开口":
                stops = [c for r in rows["逐站"] for c in r.get("中断来源", [])]
                self.assertTrue(any(c["原因"] == "触及开口" for c in stops))

    def test_neighbor_packet_and_corruption(self):
        from copy import deepcopy
        from morpheion_agentkit.review_data import edge_stamp
        from morpheion_agentkit.packet import surface_id
        from morpheion_agentkit.section_review import layer

        m, z = sample("折返")
        row = assess(m, m, [z], True, focus=(z["定位"], 0), nearby=True)[0]
        self.assertEqual(row["邻向对比"]["邻向同向点档"], [(z["定位"], 0), (z["定位"], 1)])
        self.assertEqual(row["展开对比"]["恢复"], 0)
        item = row["原网"]["查站"]
        raw = dict(
            类型="截面", 点档=[z["定位"], 0], 指纹={"原网": surface_id(m["v"], m["f"])},
            连边摘要={"原网": edge_stamp(m["e"])}, 测站={"原网": item},
        )
        state = layer(raw, m)
        self.assertEqual(len(state["stops"]), 2)
        self.assertEqual(len(state["curves"]), 2)
        for field, value in (("偏角度", [0, 0]), ("指定射线", [1, 13]), ("偏移格", 3)):
            bad = deepcopy(raw)
            bad["测站"]["原网"]["邻向参考"][field] = value
            with self.assertRaises(ValueError):
                layer(bad, m)
        for field, value in (("已走mm", 6), ("止边", [2, 3]), ("法向点积", 0.5)):
            bad = deepcopy(raw)
            bad["测站"]["原网"]["中断来源"][0][field] = value
            with self.assertRaises(ValueError):
                layer(bad, m)

    def test_neighbor_flag_compatible(self):
        args = ["--示例", "折返", "--查站", "720", "0"]
        old, code = command([*args, "--展开"])
        new, rc = command([*args, "--邻向"])
        self.assertEqual((code, rc), (2, 2))
        zone = new["测区"][0]["原网"]
        self.assertEqual(zone.pop("邻向复查")["有参考"], 2)
        near = zone["查站"].pop("邻向参考")
        self.assertNotIn("截面点mm", near["分侧截面"]["正向"])
        for rec in zone["查站"].pop("中断来源"):
            self.assertNotIn("路径mm", rec)
        self.assertEqual(old, new)
        with self.assertRaises(ValueError):
            command([*args, "--邻向", "--邻向"])
