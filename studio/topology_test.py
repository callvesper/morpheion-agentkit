"""Metamorphic checks for polygon edits, sparse transfer and transaction replay."""

from copy import deepcopy
from itertools import product
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from morpheion_core.cage import direct, subdivide, Cage
from morpheion_core.function_mesh import unpack, load
from morpheion_core.loft import build
from morpheion_core.pose import stamp, plan, projected
from morpheion_core.retopology import Draft, edit
from morpheion_core.stencil import Transfer
from morpheion_core.topology import Surface
from morpheion_core.routes import canonical
from topology_accept import grid, strip, example, torus
from topology_cli import command
from storage import canonical as public_recipe
from pose_accept import example as blocks


class TestConnections(unittest.TestCase):
    def test_format(self):
        for raw in (grid(), blocks()[0]):
            item = raw["部件"][0]
            spec = item["形体"]["函数面"]
            m, _ = load(spec)
            new = direct(m["v"], m["faces"], uv=m["uv"])
            v, _ = load(new)
            np.testing.assert_array_equal(m["uv"].astype("f"), v["uv"])
            self.assertEqual(v["faces"], m["faces"])
            self.assertEqual(unpack(spec)[2].shape, unpack(new)[2].shape)
            for bad in (
                dict(new, 版本=1),
                dict(new, 角点数=1),
                dict(new, 角点数=True),
                dict(new, 数据=new["数据"][:-4]),
            ):
                with self.assertRaises(ValueError):
                    load(bad)

    def test_actual_edges(self):
        a = Draft(grid()).original
        self.assertEqual(a.chi, 1)
        self.assertEqual(a.rim, [48])
        self.assertEqual(a.seam.sum(), 48)
        self.assertEqual(len(a.ring([84, 85])), 13)
        for edge in ([84, 98], [84, 84], [0, -1], [True, 12], [2.5, 1]):
            with self.assertRaises(ValueError):
                a.edge(edge)

    def test_fan(self):
        pts = np.array(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [-1, 0, 0], [0, -1, 0], [0, 0, -1]], float
        )
        tetra = [[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2]]
        faces = tetra + [[v + 3 if v else 0 for v in f] for f in tetra]
        with self.assertRaisesRegex(ValueError, "扇区"):
            Surface(pts, faces, np.zeros((24, 2)))
        for f in ([[0, 1, 2], [0, 1, 3]], [[0, 1, 2], [1, 0, 3], [0, 1, 4]]):
            with self.assertRaises(ValueError):
                Surface(pts, f, np.zeros((len(f) * 3, 2)))

    def test_all_masks(self):
        for n, keep in product([3, 4], [False, True]):
            p = np.array([[0.0, 0, 0], [2.0, 0, 0], [2, 1, 0], [0, 1, 0]])[:n]
            net = Surface(p, [list(range(n))], p[:, :2])
            for mask in range(1, 1 << n):
                edges = [[k, (k + 1) % n] for k in range(n) if mask & (1 << k)]
                b, parent, path, _ = edit(net, [dict(操作="切边", 边=edges, 保面=keep)])
                self.assertAlmostEqual(net.area.sum(), b.area.sum())
                self.assertEqual(b.rim, [n + len(edges)])
                self.assertFalse(parent.any())
                np.testing.assert_array_equal(b.p, path.apply(p))
                np.testing.assert_array_equal(b.uv, b.p[b.a, :2])

    def test_merge_split(self):
        a = Draft(grid()).original
        b, _, _, _ = edit(a, [dict(操作="三角化", 面=[0, 1]), dict(操作="并面", 边=[0, 14])])
        self.assertEqual(len(a.faces) + 1, len(b.faces))
        self.assertEqual(set(b.faces[0]), set(a.faces[0]))
        self.assertEqual(b.faces[3:], a.faces[2:])
        self.assertEqual(b.seam.sum(), a.seam.sum())
        self.assertEqual(b.chi, a.chi)

    def test_rotate(self):
        p = np.array([[np.cos(t), np.sin(t), 0] for t in np.arange(6) * np.pi / 3])
        f = [[0, 1, 2, 3], [3, 4, 5, 0]]
        n = Surface(p, f, p[np.ravel(f), :2])
        a, b = [edit(n, [dict(操作="改线", 边=[0, 3], 方向=side)])[0] for side in (1, -1)]
        self.assertNotEqual(a.faces, b.faces)
        self.assertEqual(len(a.faces), 2)
        self.assertTrue(set(a.edges[~a.boundary].ravel()) in ({1, 4}, {2, 5}))
        self.assertAlmostEqual(n.area.sum(), a.area.sum())

    def test_flip_guard(self):
        n = Draft(strip()).original
        top, _, _, _ = edit(n, [dict(操作="优化", 全部=True)])
        self.assertGreater(top.angle.min(), n.angle.min() + 25)
        with self.assertRaises(ValueError):
            edit(top, [dict(操作="优化", 全部=True)])
        for op in [dict(操作="改线", 边=[0, 1]), dict(操作="并面", 边=[1, 3], 保护=[2])]:
            with self.assertRaises(ValueError):
                edit(n, [op])
        separate = Surface(n.p, n.faces, n.uv, [0, 1])
        with self.assertRaisesRegex(ValueError, "面组"):
            edit(separate, [dict(操作="改线", 边=[1, 3], 重铺=True)])

    def test_rechart(self):
        n = Draft(strip()).original
        raw = direct(n.p, n.faces)
        m = Draft(dict(函数面=raw)).original
        with self.assertRaisesRegex(ValueError, "接缝"):
            edit(m, [dict(操作="并面", 边=[1, 3])])
        b, _, _, rows = edit(m, [dict(操作="改线", 边=[1, 3], 重铺=True)])
        self.assertEqual(rows[0]["重铺对数"], 1)
        self.assertEqual(b.seam.sum(), 4)
        self.assertTrue((b.uv[:, 0] >= b.uv[:, 1]).all())
        self.assertTrue((b.uv < 0.5).all())

    def test_preserve_chart(self):
        doc = grid()
        d = Draft(doc).run([dict(操作="细分", 面=[12, 13, 25])])
        a, b = d.original, d.net
        counts = np.bincount(d.parent)
        for f, j in enumerate(d.parent):
            if counts[j] == 1:
                self.assertEqual(b.faces[f], a.faces[j])
                np.testing.assert_array_equal(b.uv[b.owner == f], a.uv[a.owner == j])
        self.assertEqual(b.seam.sum(), b.boundary.sum())
        m, _ = build(d.after["部件"][0]["形体"])
        np.testing.assert_array_equal(b.uv, m["uv"])

    def test_locality(self):
        doc = grid()
        d = Draft(doc)
        a = d.original
        op = dict(操作="细分", 定位=84, 半径=3.4, 保面=True)
        b = edit(a, [op])[0]
        c, m, _, rows = edit(a, [dict(op, 角下限=23)])
        self.assertGreater(rows[0]["额外对角点数"], 0)
        self.assertGreater(c.angle.min(), b.angle.min() + 15)
        self.assertTrue(np.array_equal(a.p, c.p[: a.n]))
        self.assertTrue(np.all(np.bincount(m) > 0))
        with self.assertRaises(ValueError):
            edit(a, [dict(op, 角下限=50)])

    def test_refusal(self):
        a = Draft(grid()).original
        bad = [
            None,
            {},
            dict(操作="细分", 全部=1),
            dict(操作="细分", 全部=True, 定位=84, 半径=4),
            dict(操作="细分", 面=[1, 1]),
            dict(操作="环切", 边=[84, 98]),
            dict(操作="切边", 边=[[0, 1], [1, 0]]),
            dict(操作="切边", 边=[0, 1]),
            dict(操作="细分", 面组=["不存在"]),
            dict(操作="细分", 全部=True, 保面=True, 平滑=0.5),
            dict(操作="优化", 全部=True, 保护=[-1]),
        ]
        old = a.stamp()
        for op in bad:
            with self.assertRaises(ValueError, msg=str(op)):
                edit(a, [op])
        with self.assertRaises(ValueError):
            edit(a, [dict(操作="细分", 全部=True)], budget=a.n)
        self.assertEqual(old, a.stamp())


class TestTransfer(unittest.TestCase):
    def test_scattered_subdivision(self):
        rng = np.random.default_rng(49)
        for shape in (grid(17, 17), grid(11, 23, -0.38), torus(20, 16)):
            a = Draft(shape).original
            for _ in range(30):
                ops = [
                    dict(操作="细分", 面=rng.choice(len(a.faces), size=6, replace=False).tolist(), 保面=True)
                    for _ in range(3)
                ]
                b, _, path, _ = edit(a, ops)
                self.assertEqual((b.chi, len(b.rim)), (a.chi, len(a.rim)))
                np.testing.assert_array_equal(b.p[: a.n], a.p)
                np.testing.assert_array_equal(b.p, Transfer.from_data(path.to_data()).apply(a.p))
                if a.rim:
                    np.testing.assert_array_equal(b.seam, b.boundary)
                else:
                    # A periodic seam can split into segments, but must not leave the original seam.
                    for x, y in b.edges[b.seam].tolist():
                        parents = {k for j in (x, y) for k, _ in path.describe(j)}
                        self.assertEqual(len(parents), 2)
                        self.assertTrue(a.seam[a.edge(sorted(parents))])
                raw = rng.uniform(-0.2, 0.2, a.p.shape)
                returned, gap, _ = path.restrict(path.apply(raw))
                np.testing.assert_array_equal(raw, returned)
                self.assertEqual(gap.max(), 0)

    def test_subdivision_reference(self):
        c = Cage("闭合")
        raw, _ = blocks()
        item = raw["部件"][0]
        source = Draft(dict(部件=[item])).original
        c.add(source.p)
        for f in source.faces:
            c.face(f)
        ref, _, _, _ = subdivide(c, 1)
        net = Surface(source.p, source.faces, source.uv)
        b, _, path, _ = edit(net, [dict(操作="细分", 全部=True, 平滑=1)])
        np.testing.assert_allclose(b.p, ref, rtol=0, atol=1e-13)
        np.testing.assert_allclose(path.apply(np.ones(net.n)), 1, rtol=0, atol=1e-13)

    def test_adjoint_inverse(self):
        rng = np.random.default_rng(49)
        for mode in (0.0, 0.72, 1.0):
            a = Draft(grid()).original
            b, _, path, _ = edit(
                a,
                [
                    dict(操作="细分", 半径=3.4, 定位=84, 平滑=mode, 保护=[84]),
                    dict(操作="细分", 定位=84, 半径=1.8, 平滑=mode),
                ],
            )
            np.testing.assert_array_equal(b.p[84], a.p[84])
            np.testing.assert_array_equal(b.p[a.border.nonzero()], a.p[a.border])
            u = rng.normal(size=a.p.shape)
            v = rng.normal(size=b.p.shape)
            self.assertAlmostEqual(
                float(np.sum(path.apply(u) * v)), float(np.sum(u * path.transpose(v))), places=10
            )
            q, r, it = path.restrict(path.apply(u))
            self.assertLess(r.max(), 1e-8)
            np.testing.assert_allclose(q, u, atol=1e-8, rtol=0)
            for k in [84, 0, b.n - 1, b.n - 10]:
                self.assertAlmostEqual(sum(w for _, w in path.describe(k)), 1)
                np.testing.assert_allclose(sum(w * a.p[i] for i, w in path.describe(k)), b.p[k], atol=1e-9)
            self.assertEqual(int(it > 0), int(mode > 0))

    def test_storage(self):
        d = Draft(grid()).run([dict(操作="环切", 边=[0, 1]), dict(操作="细分", 面=[3])])
        data = d.transfer.to_data()
        other = Transfer.from_data(data)
        np.testing.assert_array_equal(other.apply(d.original.p), d.fine)
        for key, value in [("点数", 10000000), ("项", -1), ("摘要", "tampered"), ("数据", "AAAA")]:
            broken = deepcopy(data)
            broken["映射"][0][key] = value
            with self.assertRaises(ValueError):
                Transfer.from_data(broken)
        with self.assertRaises(ValueError):
            other.apply(np.ones(d.original.n + 1))

    def test_controls_pins_and_curves(self):
        src, name, ops, pens, control = example("迁移")
        before = stamp([src, control, ops, pens])
        d = Draft(src, name).run(ops, pens, control)
        self.assertEqual(stamp([src, control, ops, pens]), before)
        self.assertEqual(d.migration["锚点数"], 2)
        self.assertGreater(d.migration["新点带笔数"], 10)
        self.assertEqual(d.migration["补形项"], 1)
        a = plan(d.before, d.prior_control)
        b = plan(d.after, d.control)
        self.assertEqual(a[2], b[2])
        low = {i["名称"]: unpack(i["形体"]["函数面"])[1] for i in d.before["部件"]}
        high = {i["名称"]: unpack(i["形体"]["函数面"])[1] for i in d.after["部件"]}
        for t in np.arange(0, 1.01, 0.125):
            weights = {"顶起": t, "横移": 1 - t}
            p = projected(low, *a[:2], weights, {})
            q = projected(high, *b[:2], weights, {})
            np.testing.assert_allclose(d.transfer.apply(p[name]), q[name], rtol=0, atol=1.0e-6)
            np.testing.assert_array_equal(p["触块"], q["触块"])
        with self.assertRaises(ValueError):
            plan(d.after, control)
        with self.assertRaises(ValueError):
            plan(src, d.control)

    def test_inherited_regions(self):
        doc, program = blocks()
        d = Draft(doc, "甲").run([dict(操作="细分", 面组=["端面"], 保面=True)], program=program)
        groups = d.after["部件"][0]["面组"]
        self.assertEqual(groups[0][:3], [0, 8, "端面"])
        self.assertEqual(groups[1][0], 8)
        self.assertEqual(d.after["部件"][1], doc["部件"][1])
        self.assertEqual(d.net.chi, 2)
        self.assertEqual(d.net.rim, [])
        self.assertEqual(d.control["转轴"], program["转轴"])

    def test_unrepresentable(self):
        d = Draft(grid()).run([dict(操作="细分", 面=[31])])
        q = np.zeros_like(d.fine)
        q[-1, 2] = 0.123
        r, e, _ = d.transfer.restrict(q)
        self.assertFalse(r.any())
        self.assertEqual(e.max(), 0.123)
        fine = deepcopy(d.after)
        fine["部件"][0]["形体"]["修形"] = [{}]
        fine["部件"][0]["材质"] = "墨缎"
        with self.assertRaisesRegex(ValueError, "面组或参数"):
            d.back(fine)

    def test_index_staleness(self):
        from morpheion_core.series import Stack

        src = grid()
        d = Draft(src)
        pen = Stack(d.mesh).stroke(dict(半径=4, 控点=[dict(定位=84, 法向=0.03)]))["pen"]
        d.run([dict(操作="细分", 面=[12, 73])], [pen])
        raw = d.after["部件"][0]["形体"]
        with self.assertRaises(ValueError):
            Stack(build(raw)[0]).stroke(pen)
        self.assertEqual(d.migration["迁移笔峰差mm"], 0.0)

    def test_group_boundaries(self):
        src = grid()
        src["部件"][0].update(面组=[[0, 72, "上", "金线"], [72, 144, "下", "灰模"]])
        d = Draft(src).run([dict(操作="细分", 面组=["上", "下"], 平滑=1.0)])
        seam = np.arange(78, 91)
        np.testing.assert_array_equal(d.net.p[seam], d.original.p[seam])
        self.assertGreater(d.steps[0]["平滑旧点"], 30)


class TestHistory(unittest.TestCase):
    def test_addresses(self):
        from topology_cli import recall

        with tempfile.TemporaryDirectory() as tmp, patch("topology_cli.HISTORY", Path(tmp)):
            ops = [dict(操作="环切", 边=[84, 85]), dict(操作="细分", 面=[14])]
            raw = public_recipe(grid())
            out, code = command([raw, public_recipe(ops), "--查", "175"])
            self.assertFalse(code)
            k = out["拓扑码"]
            self.assertEqual(len(out["查点"]["原点权重"]), 2)
            # Both supported spellings must address the same published transaction.
            legacy, code = command([canonical(grid()), canonical(ops), "--查", "175"])
            self.assertEqual((code, legacy["拓扑码"]), (0, k))
            self.assertEqual(command(["--重放", k])[0]["拓扑码"], k)
            partial = command(["--重放", k, "--步", "1"])[0]
            self.assertEqual(partial["步数"], 1)
            old = command(["--撤回", k])[0]
            self.assertEqual(Path(old["配方"]).read_text(), raw)
            path = Path(tmp) / (k + ".json")
            path.write_text(canonical(dict(recall(k), 部件="改名")))
            with self.assertRaises(ValueError):
                command(["--重放", k])
            with self.assertRaises(ValueError):
                command(["--撤回", "../伪记录"])

    def test_control_replay_file_addresses(self):
        from topology_cli import record, replay
        from loft_payload import read

        with tempfile.TemporaryDirectory() as tmp, patch("topology_cli.HISTORY", Path(tmp)):
            doc, name, ops, pens, control = example("迁移")
            d = Draft(doc, name).run(ops, pens, control)
            key, history = record(d, control, pens)
            restored = replay(key)
            self.assertEqual(restored.after, read(history["结果"]))
            self.assertEqual(restored.control, read(history["控制"]))
            self.assertEqual(restored.control["来源"], stamp(restored.after))
            # Even a correctly addressed record must reject changed outputs.
            restored.control["来源"] = "0" * 64
            altered, _ = record(restored, control, pens)
            with self.assertRaisesRegex(ValueError, "原控制不一致"):
                replay(altered)
            restored.control = d.control
            restored.after["部件"][0]["名称"] = "改名"
            altered, _ = record(restored, control, pens)
            with self.assertRaisesRegex(ValueError, "原拓扑记录不一致|原记录不一致"):
                replay(altered)

    def test_options(self):
        from planning import plan as suggest

        self.assertIn("拓扑", suggest("加密网格并重布线")["建议"])
        self.assertIn("拓扑", suggest("笔迹跨密度迁移")["建议"])
        for tokens in (
            ["--示例", "不存在"],
            ["--示例", "改线", "--扫段", "4"],
            ["--示例", "平滑", "--查", "-1"],
            ["--示例", "环切", "--部件", "A"],
            ["--示例", "细分", "--步", "0"],
            ["--示例", "细分", "--形差上限", "nan"],
            ["--示例", "细分", "--回装", "--回装"],
            ["主模"],
        ):
            with self.assertRaises(ValueError):
                command(tokens)
        r, c = command([canonical(grid()), "--查", "84"])
        self.assertFalse(c)
        self.assertEqual(r["查点"]["价数"], 4)
        self.assertNotIn("配方", r)


class TestCoverage(unittest.TestCase):
    def test_density_keeps_source_stations(self):
        from morpheion_core.density import compare
        from morpheion_core.landform import inspect

        d = Draft(grid(31, 31)).run([dict(操作="细分", 定位=480, 半径=6, 保面=True)])
        spec = dict(定位=480, 半径=6)
        prior = inspect(d.mesh, 480, 6, adapt=True, cap=39, verbose=True)
        entry = compare(d, [spec], True)[0]
        self.assertEqual(entry["原窗口"]["原缺测"], prior["缺测"])
        self.assertEqual(entry["测站点号"], [v["点"] for v in prior["逐点"]])
        self.assertEqual(entry["尺度mm"], [v["半径mm"] for v in prior["尺度"]])
        self.assertEqual(entry["原窗口"]["可比"], 117)
        with self.assertRaises(ValueError):
            compare(d, [dict(定位=d.original.n, 半径=2)])
        with self.assertRaises(ValueError):
            compare(d, [dict(spec, 其他=True)])

    def test_no_silent_drop(self):
        a = Draft(grid(31, 31))
        b = a.run([dict(操作="细分", 定位=480, 半径=3, 保面=True)])
        from morpheion_core.density import compare

        z = compare(b, [dict(定位=480, 半径=3)], True)[0]
        for view in ("原窗口", "逐站沿面"):
            entry = z[view]
            self.assertEqual(entry["原缺测"] - entry["恢复"] + entry["新增缺测"], entry["新缺测"])
            self.assertEqual(entry["可比"] + entry["原缺测"] + entry["新增缺测"], z["项数"])
        self.assertGreater(z["原窗口"]["原缺测"], 0)
        self.assertGreater(z["原窗口"]["恢复"], 0)

    def test_multilevel(self):
        src = grid(9, 9)
        steps = [dict(操作="细分", 全部=True, 保面=True), dict(操作="细分", 全部=True, 保面=True)]
        d = Draft(src).run(steps)
        self.assertEqual(d.net.n, 33 * 33)
        self.assertEqual(len(d.net.faces), 32 * 32)
        self.assertEqual(d.net.rim, [128])
        self.assertEqual(len(d.transfer.steps), 2)
        self.assertTrue(np.array_equal(d.original.p, d.net.p[:81]))
        self.assertLessEqual(max(len(d.transfer.describe(j)) for j in range(d.net.n)), 3)

    def test_dense_only_projection(self):
        src, name, ops, pens, ctrl = example("迁移")
        d = Draft(src, name).run(ops, pens, ctrl)
        new = deepcopy(d.after)
        item = new["部件"][0]
        from morpheion_core.series import Stack

        stack = Stack(build(item["形体"])[0])
        entry = stack.stroke(dict(半径=4, 控点=[dict(定位=220, 法向=0.001)]))
        item["形体"]["修形"] = [entry["pen"]]
        low, r = d.back(new)
        self.assertLess(r["重投影峰差mm"], 0.001)
        self.assertEqual(low["部件"][1], src["部件"][1])
        p = build(low["部件"][0]["形体"])[0]["v"]
        self.assertAlmostEqual(float(np.linalg.norm(p[220] - d.coarse[220])), 0.001, places=7)

    def test_precision_rejection(self):
        doc = grid()
        d = Draft(doc)
        p = d.original.p.copy()
        p[41] = p[42]
        from morpheion_core.retopology import validate

        with self.assertRaisesRegex(ValueError, "重合"):
            validate(d.original, p)


class TestGuards(unittest.TestCase):
    def test_uv_fold(self):
        a = Draft(grid(5, 5)).original
        uv = a.uv.copy()
        uv[0] = uv[1]
        b = Surface(a.p, a.faces, uv)
        with self.assertRaisesRegex(ValueError, "UV"):
            edit(b, [dict(操作="细分", 面=[0])])

    def test_pin_on_interpolated_vertex(self):
        from morpheion_core.series import Stack

        d = Draft(grid()).run([dict(操作="细分", 半径=3.4, 定位=84, 保面=True)])
        item = deepcopy(d.after)
        shape = item["部件"][0]["形体"]
        distances = np.linalg.norm(d.fine[d.original.n :] - d.coarse[84], axis=1)
        pin = int(np.argmin(distances) + d.original.n)
        pen = Stack(build(shape)[0]).stroke(dict(半径=4, 控点=[dict(定位=84, 法向=0.001)], 保护=[pin]))
        shape["修形"] = [pen["pen"]]
        _, r = d.back(item)
        self.assertGreater(r["保护点重投影峰差mm"], 1e-8)
        from topology_cli import return_edits

        out, rc = return_edits(d, item, {"--限差": 1.0}, {"未过": []}, True, True, "temporary")
        self.assertEqual(rc, 2)
        self.assertIn("保护点", out["未过"][0])
        self.assertNotIn("配方", out)

    def test_planner(self):
        from planning import plan as suggest

        for text, kind in [
            ("局部重布线", "改线"),
            ("环切一圈", "环切"),
            ("网格加密", "细分"),
            ("平滑细分", "平滑"),
            ("带笔跨密度", "迁移"),
            ("密网回传", "迁移"),
        ]:
            self.assertEqual(suggest(text)["建议"].split()[2], kind)
        self.assertIn("--回传", suggest("密网回传")["回传入口"])


class LocalRings(unittest.TestCase):
    def run_ring(self, source, pair, limit=(3, 3), t=0.36, keep=True, **other):
        op = dict(操作="局部环切", 边=pair, 两侧步数=list(limit), 比例=t, 保面=keep, **other)
        trial = Draft(source).run([op])
        seq = trial.steps[0]["线路"][0]
        edges = np.array(seq["有向边"])
        cut = np.array(seq["切点"])
        pos = trial.original.p[edges]
        np.testing.assert_allclose(trial.net.p[cut], (1.0 - t) * pos[:, 0] + t * pos[:, 1], atol=1.0e-10)
        self.assertEqual(len(seq["环点"]), len(cut) + (seq["经过面数"] if keep else 0))
        self.assertTrue(all(i >= trial.original.n for i in seq["环点"]))
        self.assertEqual(trial.original.chi, trial.net.chi)
        self.assertEqual(len(trial.original.rim), len(trial.net.rim))
        self.assertTrue(np.array_equal(trial.net.p[: trial.original.n], trial.original.p))
        return trial, seq

    def test_direction(self):
        for keep in (False, True):
            for t in (0.125, 0.37, 0.50, 0.74):
                for pair in ([84, 85], [84, 97]):
                    a, p = self.run_ring(grid(), pair, (4, 1), t, keep)
                    b, q = self.run_ring(grid(), pair[::-1], (1, 4), 1.0 - t, keep)
                    np.testing.assert_allclose(a.net.p, b.net.p, atol=1.0e-10)
                    np.testing.assert_allclose(a.net.uv, b.net.uv, atol=1.0e-7)
                    self.assertEqual(a.net.faces, b.net.faces)
                    self.assertEqual(p["环点"], q["环点"][::-1])
                    self.assertEqual(p["经过面数"], 5)
                    self.assertFalse(p["闭环"])
                    self.assertEqual(p["连边数"], 10 if keep else 5)

    def test_boundary(self):
        for pair in ([0, 1], [1, 0]):
            trial, out = self.run_ring(grid(), pair, (41, 41))
            self.assertEqual(len(out["切点"]), 13)
            self.assertTrue(all(a["停止"] == "开口" for a in out["两侧"]))
        _, out = self.run_ring(grid(), [84, 85], (6, 0), 止边=[[123, 124]])
        self.assertEqual(out["两侧"][0], dict(停止="止边", 追踪步数=2, 末边=[123, 124]))
        self.assertNotIn([123, 124], out["有向边"])

    def test_loop(self):
        for pair, count in (([0, 1], 9), ([0, 12], 12), ([1, 0], 9)):
            for t in (0.33, 0.5, 0.8):
                d, r = self.run_ring(torus(12, 9), pair, (3, 21), t)
                self.assertTrue(r["闭环"])
                self.assertEqual(len(set(r["环点"])), 2 * count)
                self.assertEqual(r["连边数"], 2 * count)
                self.assertEqual(d.net.seam.sum(), d.original.seam.sum() + 1)
                self.assertTrue(all(i >= d.original.n for i in r["环点"]))
        d, r = self.run_ring(torus(12, 9), [12, 13], (17, 17), 止于UV缝=True)
        self.assertEqual(len(r["切点"]), 8)
        self.assertFalse(r["闭环"])
        self.assertEqual([s["停止"] for s in r["两侧"]], ["UV缝", "UV缝"])

    def test_groups_and_uv(self):
        from morpheion_core.edge_run import routes

        s = Draft(grid()).original
        tags = np.zeros(len(s.faces), int)
        tags[8 * 12 :] = 1
        section = Surface(s.p, s.faces, s.uv, tags)
        for key, n in ((True, 2), (False, 5)):
            req = dict(边=[84, 85], 两侧步数=[4, 0], 止于组界=key)
            self.assertEqual(len(routes(section, req)[0]), n)
        d, r = self.run_ring(torus(12, 9), [12, 13], (2, 2), 0.31)
        for (a, b), mid in zip(r["有向边"], r["切点"]):
            edge = d.original.edge([a, b])
            seen = []
            for corner in (d.original.left[edge], d.original.right[edge]):
                x = d.original.uv[corner]
                y = d.original.uv[d.original.nxt[corner]]
                t = 0.31 if d.original.a[corner] == a else 0.69
                seen.append(x * (1 - t) + y * t)
            for uv in seen:
                self.assertTrue((np.linalg.norm(d.net.uv[d.net.a == mid] - uv, axis=1) < 2.0e-7).any())

    def test_disjoint(self):
        routes = [dict(边=[i, i + 1], 两侧步数=[2, 2], 比例=t) for i, t in ((81, 0.41), (87, 0.6))]

        def apply(lines):
            return Draft(grid()).run([dict(操作="局部环切", 线路=lines, 保面=True)])

        a, b = apply(routes), apply(routes[::-1])
        self.assertEqual(a.mapping, b.mapping)
        self.assertEqual(a.after, b.after)
        self.assertEqual(len(a.steps[0]["线路"]), 2)
        with self.assertRaisesRegex(ValueError, "相交"):
            apply(routes + routes)
        with self.assertRaisesRegex(ValueError, "相交"):
            apply([routes[0], dict(边=[81, 94], 两侧步数=[2, 2])])

    def test_invalid(self):
        op = dict(操作="局部环切", 边=[84, 85], 两侧步数=[3, 3], 保面=True)
        for x in (
            dict(两侧步数=[-1, 2]),
            dict(两侧步数=[False, 2]),
            dict(比例=True),
            dict(比例=0.001),
            dict(止边=[[85, 84]]),
            dict(止边=[[0, 1], [1, 0]]),
            dict(止于UV缝=0),
            dict(角下限=59),
            dict(线路=[{}]),
            dict(错名=0.1),
        ):
            with self.assertRaises(ValueError):
                Draft(grid()).run([dict(op, **x)])
        for bad in (None, {}, [[]], [], [dict(边=[1, 2], 两侧步数=[0, 0], 保面=True)]):
            with self.assertRaises(ValueError):
                Draft(grid()).run([dict(操作="局部环切", 线路=bad)])


class TestGridLOD(unittest.TestCase):
    def test_quads_and_crossings(self):
        from morpheion_core.grid_lod import reduce_grid
        from morpheion_core.material_error import coefficients

        # A separate barycentric projection checks every integer sample and cell
        # centre against the emitted faces, including alternate source diagonals.
        x, y = np.indices((9, 9), dtype=float)
        xy = np.stack((x, y), -1).reshape(-1, 2)
        diag = np.random.default_rng(37).random((2, 8, 8)) > 0.5
        positions = np.array([np.stack((x, y, z), -1)
                              for z in (x*y*0.02, np.sin(x*0.6)*np.cos(y*0.5))])
        samples = np.concatenate((xy, xy.reshape(9, 9, 2)[:-1, :-1].reshape(-1, 2)+0.5))
        for tol in (0.005, 0.1, 0.31):
            parts, err = reduce_grid(dict(positions=positions, diagonal=diag), tile=4, positions=tol)
            self.assertLessEqual(err["positions"], tol)
            errors = []
            k = np.arange(81).reshape(9, 9)[:-1, :-1].ravel()
            source = k[:, None]+[0, 9, 10, 1]
            for pose, main in zip(positions, diag):
                def split(q):
                    on = main[q[:, 0]//9, q[:, 0]%9]
                    a = np.where(on[:, None], q, np.roll(q, -1, 1))
                    return a[:, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3)

                ref = coefficients(xy, split(source), samples)
                dst = coefficients(xy, np.vstack([split(parts["quads"]), parts["triangles"]]), samples)
                errors.append(np.linalg.norm((ref-dst) @ pose.reshape(-1, 3), axis=1).max())
            self.assertAlmostEqual(err["positions"], max(errors), places=10)

    def test_wrapped_motion(self):
        from morpheion_core.grid_lod import reduce_grid

        i, j = np.indices((17, 32))
        a = j * 2 * np.pi / 32
        p = np.stack((8*np.sin(a), 8*np.cos(a), i), axis=-1)
        n = np.stack((np.sin(a), np.cos(a), i*0), axis=-1)
        moved = p.copy()
        moved[7, 0, 0] += 0.5
        fields = np.zeros((17, 32, 2))
        fields[9, 11, 1] = 0.99
        ns = np.array([n, n])
        ns[0, 9, 25] = [0, 0, 1]
        mesh, errors = reduce_grid(
            dict(positions=np.array([p, moved]), normals=ns, attributes=fields),
            wrap=True, tile=8, positions=0.35, attributes=0.02, normals=0.08, protect=[195])
        self.assertLessEqual(errors["normals"], 0.08)
        self.assertTrue({195, 7*32, 9*32+11, 9*32+25} <= set(mesh["ids"]))
        self.assertLess(len(mesh["ids"]), i.size)
        edges = set()
        for face in [*mesh["triangles"], *mesh["quads"]]:
            for u, v in zip(face, np.roll(face, -1)):
                self.assertNotIn((u, v), edges)
                edges.add((u, v))
        self.assertEqual({u for u,v in edges}, set(mesh["ids"]))
        border = [(u, v) for u, v in edges if (v, u) not in edges]
        self.assertEqual(len(border), 64)
        self.assertEqual(set(u for u,v in border), set(range(32)) | set(range(512,544)))

    def test_grid_command(self):
        from grid_lod_cli import example

        data, _ = example()
        with tempfile.TemporaryDirectory() as temp:
            src, out = (Path(temp)/s for s in ("a.npz", "b.npz"))
            np.savez(src, **data)
            result, code = command(["--减面", str(src), '{"positions":0.05}', str(out)])
            self.assertEqual(code, 0)
            with np.load(out) as saved:
                self.assertEqual(result["现三角面"], len(saved["triangles"]) + 2*len(saved["quads"]))
            with self.assertRaises(FileExistsError):
                command(["--减面", str(src), '{"positions":0.05}', str(out)])
            for bad in ('{}', '{"positions":0}', '{"positions":1,"tile":3}',
                        '{"positions":1,"protect":[-1]}', '{"positions":1,"wrap":1}'):
                with self.assertRaises(ValueError):
                    command(["--减面", str(src), bad])


class TestPoseLOD(unittest.TestCase):
    @staticmethod
    def fan(n=6):
        t = np.arange(n) * (2 * np.pi / n)
        ids = np.arange(1, n + 1)
        ring = np.stack((np.cos(t), np.sin(t), np.zeros(n)), axis=1)
        p = np.vstack(([0.03, 0.04, 0.0], ring))
        f = np.column_stack((np.zeros(n, int), ids, np.roll(ids, -1)))
        data = dict(triangles=f, positions=np.stack((p, p)))
        limits = dict(fit=[0], positions=0.06, motion=0.03, strain=0.05, face_angle=7.0)
        return data, limits

    def test_one_bad_pose_vetoes_a_static_choice(self):
        from morpheion_core.patch_lod import Samples, simplify, audit

        raw, params = self.fan()
        raw["positions"][1] += [2, 5, 8]
        data = Samples(raw, params)
        mesh, rejected = simplify(data)
        self.assertEqual((len(mesh["triangles"]), rejected), (4, 0))
        self.assertLess(audit(data, mesh)["motion"], 1e-10)
        for delta, key in (([0, 0, 0.04], "motion"), ([0.16, 0, 0], "strain"), ([0, 0, 0.5], "face_angle")):
            d = deepcopy(raw)
            d["positions"][1, 0] += delta
            spec = dict(params, positions=1.0, motion=1.0, strain=0.9)
            spec[key] = params[key]
            new = Samples(d, spec)
            veto, rejected = simplify(new)
            self.assertEqual(rejected, 1)
            np.testing.assert_array_equal(veto["triangles"], d["triangles"])
            with self.assertRaisesRegex(ValueError, key):
                audit(new, mesh)

    def test_whole_fan_interior_and_tangent_stretch(self):
        from morpheion_core.patch_lod import Samples, rebuild, audit
        from morpheion_core.material_error import coefficients, crossings

        raw, spec = self.fan(7)
        spec.update(positions=1.0, motion=1.0, strain=0.5, face_angle=50.0)
        raw["positions"][1, :, 2] = [0, 0, 0.16, 0.13, -0.23, 0.04, 0.16, -0.12]
        data = Samples(raw, spec)
        mesh = rebuild(data, [(0, 1)])
        measured = audit(data, mesh)
        p, q = raw["positions"]
        f, g = raw["triangles"], mesh["triangles"]
        xy = p[:, :2]
        inter = crossings(xy[f[:, :2]], xy[g[:, [0, 2]]])
        sites = np.vstack((xy, inter))
        diff = (coefficients(xy, f, sites) - coefficients(xy, g, sites)) @ q
        dist = np.linalg.norm(diff, axis=1)
        self.assertGreater(dist.max(), dist[0])
        self.assertAlmostEqual(measured["positions"], dist.max(), places=10)
        # Check the two singular values of a uniform linear shear independently.
        from morpheion_core.patch_lod import deformation, geometry, flatten

        tri = np.array([[0, 1, 2]])
        p = np.array([[[0.0, 0, 0], [1.0, 0, 0], [0, 1.0, 0]]])
        inv = np.linalg.inv(flatten(p[:, :, :2], tri))
        s = np.array([[1.0, 0.4, 0], [0, 1.0, 0], [0, 0, 1.0]])
        pair = (np.array([0]),) * 3
        stretch, angle = deformation(geometry(p, tri, inv), geometry(p @ s, tri, inv), pair)
        self.assertAlmostEqual(stretch[0], np.max(abs(np.linalg.svd(s, compute_uv=False) - 1)))
        self.assertAlmostEqual(angle[0], 0.0)

    def test_preserve_material_uv_boundaries_and_attributes(self):
        from morpheion_core.patch_lod import Samples, simplify, audit

        data, params = self.fan()
        f = data["triangles"]
        uv = data["positions"][0, f, :2]
        m, _ = simplify(Samples(dict(data, corner_uv=uv), dict(params, corner_uv=0.01)))
        np.testing.assert_array_equal(m["corner_uv"], data["positions"][0, m["triangles"], :2])
        uv[0, 0, 0] += 0.8
        field = np.zeros((2, 7, 2))
        field[1, 0, 1] = 0.05
        for extra, options in [
            (dict(materials=np.arange(len(f))), {}),
            (dict(corner_uv=uv), dict(corner_uv=0.01)),
            ({}, dict(protect=[4])),
            (dict(attributes=field), dict(attributes=[0.1, 0.01])),
            (dict(attributes=field[1]), dict(attributes=0.01)),
        ]:
            obj = Samples(dict(data, **extra), dict(params, **options))
            fixed, _ = simplify(obj)
            np.testing.assert_array_equal(fixed["triangles"], f)
            audit(obj, fixed)

    def test_reject_malformed_source(self):
        from morpheion_core.patch_lod import Samples

        data, params = self.fan()
        f = data["triangles"]
        for tri in (
            np.vstack((f, f[0])),
            np.vstack((f[0, ::-1], f[1:])),
            f.astype(float),
            np.array([[0, 1, 2], [0, 3, 4], [4, 5, 6]]),
            f + 10,
        ):
            with self.assertRaises(ValueError):
                Samples(dict(data, triangles=tri), params)
        for cfg in (
            dict(fit=[]),
            dict(fit=[0, 0]),
            dict(protect=[True]),
            dict(strain=1),
            dict(motion=float("nan")),
            dict(positions=-1),
            dict(face_angle=90),
        ):
            with self.assertRaises(ValueError):
                Samples(data, dict(params, **cfg))
        data["positions"][1, 0] = data["positions"][1, 1]
        with self.assertRaises(ValueError):
            Samples(data, params)

    def test_post_install_recheck(self):
        from morpheion_core.patch_lod import Samples, simplify, audit

        data, params = self.fan()
        data["normals"] = np.tile([0.0, 0.0, 1.0], (2, 7, 1))
        obj = Samples(data, dict(params, normals=0.03))
        mesh, _ = simplify(obj)
        ids = mesh["ids"]
        actual = dict(
            triangles=np.searchsorted(ids, mesh["triangles"]),
            positions=data["positions"][:, ids],
            normals=data["normals"][:, ids],
        )
        self.assertLess(audit(obj, mesh, actual)["positions"], 1e-10)
        for key in ("positions", "normals", "triangles"):
            bad = deepcopy(actual)
            bad[key].flat[-1] += 1
            with self.assertRaises(ValueError):
                audit(obj, mesh, bad)
        bad = deepcopy(mesh)
        bad["source_faces"][0] += 1
        with self.assertRaises(ValueError):
            audit(obj, bad)

    def test_cli_roundtrip(self):
        from patch_lod_cli import example
        from morpheion_core import json_io as json

        data, params = example()
        with tempfile.TemporaryDirectory() as where:
            src, dst = (Path(where) / name for name in ("in.npz", "out.npz"))
            np.savez(src, **data)
            args = [str(src), json.dumps(params), str(dst)]
            result, _ = command(["--减面", *args])
            saved = dst.read_bytes()
            self.assertGreater(result["删点数"], 0)
            self.assertGreater(result["复查退回点数"], 0)
            with self.assertRaises(FileExistsError):
                command(["--减面", *args])
            checked, _ = command(["--减面", "--核对", *args])
            self.assertEqual(result["最大值"], checked["最大值"])
            self.assertEqual(dst.read_bytes(), saved)

    def test_grid_motion_recheck(self):
        from morpheion_core.grid_lod import reduce_grid

        x, y = np.indices((9, 9))
        p = np.stack((x, y, x * 0), axis=-1).astype(float)
        v = p.copy()
        v[3, 3, 2] = 0.1
        data = dict(positions=np.stack([p, v]))
        original, _ = reduce_grid(data, positions=0.25)
        self.assertNotIn(30, original["ids"])
        with self.assertRaisesRegex(ValueError, "超差"):
            reduce_grid(data, positions=0.25, motion=0.02, verify=original)
        updated, worst = reduce_grid(data, positions=0.25, motion=0.02)
        self.assertIn(30, updated["ids"])
        self.assertLessEqual(worst["motion"], 0.02)
        reduce_grid(data, positions=0.25, motion=0.02, verify=updated)
        updated["triangles"][0, 0] += 1
        with self.assertRaises(ValueError):
            reduce_grid(data, positions=0.25, motion=0.02, verify=updated)


class TestMotionIntervals(unittest.TestCase):
    def test_intermediate_failure_despite_legal_endpoints(self):
        from morpheion_core.patch_lod import Samples, simplify, audit, repair

        raw, spec = TestPoseLOD.fan()
        angle = np.deg2rad(179)
        c, s = np.cos(angle), np.sin(angle)
        raw["positions"][1, :, :2] = raw["positions"][0, :, :2] @ np.array([[c, s], [-s, c]])
        raw["positions"][1, 0, 0] += 0.015
        ends = Samples(raw, spec)
        mesh, _ = simplify(ends)
        self.assertEqual(len(mesh["removals"]), 1)
        self.assertLess(audit(ends, mesh)["strain"], spec["strain"])
        mid = deepcopy(raw)
        mid["positions"][1] = raw["positions"].mean(0)
        with self.assertRaises(ValueError):
            audit(Samples(mid, spec), mesh)
        series = Samples(dict(raw, times=np.array([4.0, 5.0])), dict(spec, velocity=0.05))
        with self.assertRaisesRegex(ValueError, "区间"):
            audit(series, mesh)
        recovered, count = repair(series, mesh)
        self.assertEqual(count, 1)
        np.testing.assert_array_equal(recovered["triangles"], raw["triangles"])

    def test_angle_peak_and_conservative_subdivision(self):
        from morpheion_core.lod_motion import certify

        j = np.eye(3, 2)[None]
        r = j.copy()
        # Large rigid changes of heading with no deformation. The Bernstein
        # hull is initially inconclusive but the whole interval is regular.
        a = np.deg2rad(151)
        r[:, :2] = [[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]
        passed, split = certify(j, r, j, r, 0.04, 7)
        self.assertTrue(passed[0])
        self.assertGreater(split, 0)
        self.assertFalse(certify(j, r, j, r, 0.04, 7, depth=0)[0][0])
        self.assertFalse(certify(j, -j, j, -j, 0.04, 7)[0][0])
        # A small out-of-plane mismatch can change a face angle dramatically
        # when intermediate tangents nearly coincide.
        a = j.copy()
        a[:, 2, 1] = 0.03
        self.assertFalse(certify(j, r, j, r + (a - j), 0.2, 3)[0][0])

    def test_speed_and_minimal_rollback(self):
        from morpheion_core.patch_lod import Samples, audit, repair, simplify

        raw, spec = TestPoseLOD.fan()
        p = raw["positions"]
        n = p.shape[1]
        p = np.concatenate((p, p + [4, 0, 0]), axis=1)
        raw = dict(positions=p, triangles=np.vstack([raw["triangles"], raw["triangles"] + n]))
        plan, _ = simplify(Samples(raw, spec))
        self.assertEqual(len(plan["removals"]), 2)
        moved = p[1].copy()
        moved[0, 2] = 0.015
        series = dict(raw, positions=np.array([p[0], p[1], moved]), times=np.array([2.0, 1.0, 1.125]))
        tightened = Samples(series, dict(spec, velocity=0.1))
        # Checking only storage-order neighbours would miss the shortest step.
        with self.assertRaisesRegex(ValueError, "velocity"):
            audit(tightened, plan)
        details = {}
        corrected, count = repair(tightened, plan, details)
        self.assertEqual(count, 1)
        self.assertEqual(details["撤回"][0]["时段"], [1.0, 1.125])
        np.testing.assert_array_equal(corrected["removals"], plan["removals"][1:])
        audit(tightened, corrected)
        np.testing.assert_array_equal(plan["removals"], simplify(Samples(raw, spec))[0]["removals"])
        corrupt = deepcopy(plan)
        corrupt["source_faces"][0] += 1
        with self.assertRaises(ValueError):
            repair(tightened, corrupt)

    def test_clock_validation_and_roundtrip(self):
        from morpheion_core.patch_lod import Samples, audit, simplify

        raw, spec = TestPoseLOD.fan()
        spec.update(velocity=0.04, max_gap=1.0)
        for bad in (np.array([0.0, 0.0]), np.array([0.0, np.nan]), np.array([0.0, 2.0]), np.arange(4)):
            with self.assertRaises(ValueError):
                Samples(dict(raw, times=bad), spec)
        with self.assertRaises(ValueError):
            Samples(raw, spec)
        data = Samples(dict(raw, times=np.arange(2)), spec)
        mesh, _ = simplify(data)
        ids = mesh["ids"]
        actual = dict(
            positions=raw["positions"][:, ids],
            triangles=np.searchsorted(ids, mesh["triangles"]),
            times=np.arange(2),
        )
        audit(data, mesh, actual)
        actual["times"] = actual["times"][::-1]
        with self.assertRaisesRegex(ValueError, "时间"):
            audit(data, mesh, actual)

    def test_swept_separation_and_parallel_slide(self):
        from morpheion_core.lod_contact import interval_pairs, sweep_contacts

        tri = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
        f = np.arange(6).reshape(2, 3)
        axis = (np.array([1.0, 1.25]), np.arange(2))
        a = np.stack([tri, tri])
        b = a.copy()
        b[0, :, 2] = -1
        b[1, :, 2] = 2
        self.assertFalse(interval_pairs(a[None], b[None])[0][0])
        with self.assertRaisesRegex(ValueError, "无法确认分离"):
            sweep_contacts(np.concatenate((a, b), axis=1), f, np.array([0]), axis)
        # Coplanar triangles whose AABBs overlap, but an in-plane direction separates them.
        b = a + [0.6, 0.6, 0.0]
        stat = sweep_contacts(np.concatenate((a, b), axis=1), f, np.array([0, 1]), axis)
        self.assertEqual(stat["包围盒相交对数"], 1)
        self.assertEqual(stat["细分次数"], 0)

    def test_swept_pair_clearance(self):
        from morpheion_core.lod_contact import candidates, interval_pairs, spatial_order, sweep_contacts

        tri = np.array([[0.0, 0, 0], [2, 0, 0], [0, 1, 0]])
        a = np.stack([tri, tri + [2.5, -1, 0]])
        b = a + [0, 0, 0.001]
        v = np.concatenate([a, b], 1)
        f = np.arange(6).reshape(2, 3)
        active = np.array([1])
        order = spatial_order(v[0, f].mean(1))
        clock = (np.arange(2), np.arange(2))
        args = (*v, f, active, order)
        self.assertFalse(len(candidates(*args, clearance=.0009)[0]))
        self.assertEqual(list(zip(*candidates(*args, clearance=.001))), [(1, 0)])
        self.assertTrue(interval_pairs(a[None], b[None], clearance=.0009)[0][0])
        self.assertFalse(interval_pairs(a[None], b[None], clearance=.001)[0][0])
        sweep_contacts(v, f, active, clock)
        with self.assertRaisesRegex(ValueError, "无法确认分离"):
            sweep_contacts(v, f, active, clock, clearance=.0011)
        # A small perpendicular separation may be lost only in the interior.
        b = a + np.array([[-4, 0, .0007], [4, 0, .0007]])[:, None, :]
        self.assertTrue(interval_pairs(a[None], b[None])[0][0])
        self.assertFalse(interval_pairs(a[None], b[None], clearance=.0008)[0][0])
        for value in (-1, True, np.inf, np.nan):
            with self.assertRaises(ValueError):
                candidates(*args, clearance=value)
            with self.assertRaises(ValueError):
                interval_pairs(a[None], b[None], clearance=value)

    def test_shared_corner_crossing_and_motion(self):
        from morpheion_core.lod_contact import fan_batches, interval_fans, sweep_contacts, verify_fans

        # Two faces touch at the origin. The second sweeps through the first
        # between both input poses. Neither face collapses in this example.
        f = np.array([[0, 1, 2], [4, 0, 3], [2, 1, 5]])
        p = np.array([[0., 0., 0.], [2, 0, 0], [0, 2, 0], [.4, .6, -1], [.8, .4, -1], [2, 2, 0]])
        q = p.copy()
        q[3:5, 2] = 2
        active = np.array([0])
        pairs = list(fan_batches(f, active))
        self.assertEqual(sum(len(a) for a, _ in pairs), 1)
        for pair, ids in pairs:
            self.assertEqual(pair.tolist(), [[0, 1]])
            self.assertTrue(interval_fans(p, p, ids)[0][0])
            self.assertFalse(interval_fans(p, q, ids)[0][0])
        with self.assertRaisesRegex(ValueError, "共点"):
            sweep_contacts(np.stack([p, q]), f, active, (np.array([0., 1.]), np.arange(2)))
        r = p.copy()
        r[3, 2] *= -1
        with self.assertRaisesRegex(ValueError, "共点"):
            verify_fans(r[None], f, np.array([1]), [(0, 0)], static=True)
        # A flat triangulated surface with opposite sectors is legal.
        r[3:5, :2] *= -1
        r[3:5, 2] = 0
        self.assertEqual(verify_fans(r[None], f, np.arange(3), [(0, 0)], static=True), (1, 0))

    def test_fans_match_incidence(self):
        from morpheion_core.lod_contact import fan_batches

        f = np.array([[i + 1, 0, (i + 1) % 12 + 1] for i in range(12)]) * 123
        for active in (np.arange(12), np.arange(3, 12), np.array([], int)):
            pairs = [(int(a), int(b)) for p, _ in fan_batches(f, active, batch=3) for a, b in p]
            expected = [(i, j) for i in active for j in range(len(f))
                        if (j > i or j not in active) and len(set(f[i]) & set(f[j])) == 1]
            self.assertEqual(sorted(pairs), sorted(expected))

    def test_swept_tree_against_exhaustive_boxes(self):
        from morpheion_core.lod_contact import candidates, spatial_order

        rng = np.random.default_rng(824)
        for n in (3, 7, 32, 39):
            f = np.arange(n * 3).reshape(-1, 3)
            a, b = rng.normal(size=(2, n * 3, 3))
            active = np.arange(0, n, 3)
            order = spatial_order(a[f].mean(1))
            lo = np.minimum(a, b)[f].min(1)
            hi = np.maximum(a, b)[f].max(1)
            expected = {
                (i, j)
                for i in active
                for j in range(n)
                if (i < j or j not in active) and np.all(lo[i] <= hi[j]) and np.all(lo[j] <= hi[i])
            }
            self.assertEqual(set(zip(*candidates(a, b, f, active, order))), expected)

    def test_file_repair_and_recheck(self):
        from morpheion_core import json_io as json

        raw, spec = TestPoseLOD.fan()
        with tempfile.TemporaryDirectory() as tmp:
            source, first, out = [Path(tmp) / p for p in ("src.npz", "old.npz", "new.npz")]
            np.savez(source, **raw)
            command(["--减面", str(source), json.dumps(spec), str(first)])
            original = first.read_bytes()
            raw["positions"][1, 0, 2] += 0.015
            raw["times"] = np.array([0.0, 0.1])
            spec["velocity"] = 0.1
            np.savez(source, **raw)
            args = ["--减面", "--核对", str(source), json.dumps(spec)]
            with self.assertRaisesRegex(ValueError, "velocity"):
                command([*args, str(first)])
            result, _ = command([*args, str(first), "--输出", str(out)])
            self.assertEqual(result["撤回"][0]["原点"], 0)
            self.assertEqual(result["现三角面"], 6)
            command([*args, str(out)])
            with self.assertRaises(FileExistsError):
                command([*args, str(first), "--输出", str(out)])
            self.assertEqual(original, first.read_bytes())

    def test_accepted_intervals_against_dense_svd(self):
        from morpheion_core.lod_motion import certify

        rng = np.random.default_rng(7049)
        a = np.eye(3, 2) + rng.normal(size=(240, 3, 2)) * 0.06
        b = a + rng.normal(size=a.shape) * 0.25
        x = a + rng.normal(size=a.shape) * 0.024
        y = b + rng.normal(size=a.shape) * 0.024
        ok, _ = certify(a, b, x, y, 0.07, 4)
        self.assertTrue(ok.any() and (~ok).any())
        t = np.linspace(0, 1, 65)[None, :, None, None]
        old = a[ok, None] * (1 - t) + b[ok, None] * t
        new = x[ok, None] * (1 - t) + y[ok, None] * t
        transform = new @ np.linalg.pinv(old)
        sigma = np.linalg.svd(transform, compute_uv=False)
        self.assertLessEqual(abs(sigma[..., :2] - 1).max(), 0.07)

        def normals(z):
            n = np.cross(z[..., 0], z[..., 1])
            return n / np.linalg.norm(n, axis=-1, keepdims=True)

        self.assertGreaterEqual((normals(old) * normals(new)).sum(-1).min(), np.cos(np.deg2rad(4)))

    def test_grid_local_restore_keeps_existing_sites(self):
        from morpheion_core.grid_lod import reduce_grid

        x, y = np.indices((17, 17))
        pos = np.stack([x, y, x * 0], -1).astype(float)
        poses = np.array([pos, pos, pos])
        poses[2, 5, 5, 2] = 0.03
        # Reference in the middle of the track, with non-uniform steps.
        inputs = dict(positions=poses, times=np.array([2.0, 1.0, 1.1]))
        params = dict(positions=0.2, motion=0.04, velocity=0.1, protect=[23])
        base, _ = reduce_grid(dict(positions=poses), positions=0.2, protect=[23])
        with self.assertRaisesRegex(ValueError, "超差"):
            reduce_grid(inputs, verify=base, **params)
        final, errors = reduce_grid(inputs, verify=base, repair=True, **params)
        self.assertTrue(set(base["ids"]) < set(final["ids"]))
        self.assertIn(90, final["ids"])
        self.assertLessEqual(errors["velocity"], 0.1)
        reduce_grid(inputs, verify=final, **params)
        bad = deepcopy(base)
        bad["triangles"][0, 1] += 1
        with self.assertRaisesRegex(ValueError, "层级"):
            reduce_grid(inputs, verify=bad, repair=True, **params)


class TestLODPortability(unittest.TestCase):
    def test_component_local_scale_permutation_and_reflection(self):
        from morpheion_core.patch_lod import Samples, audit, simplify

        raw, spec = TestPoseLOD.fan(7)
        size = raw["positions"].shape[1]
        pts = raw["positions"]
        rng = np.random.default_rng(2634)
        scales = [1e-8, 1.0, 1e8]
        for scale in scales:
            p = pts * [-scale, scale, scale]
            p[1] += [3 * scale, 0, 0]
            order = rng.permutation(size)
            f = np.argsort(order)[rng.permutation(raw["triangles"])]
            data = Samples(
                dict(positions=p[:, order], triangles=f),
                dict(spec, positions=0.01 * scale, motion=0.01 * scale),
            )
            result, _ = simplify(data)
            self.assertEqual(order[result["removals"][:, 0]].tolist(), [0])
            self.assertLess(audit(data, result)["positions"], scale * 1e-10)
        p = np.concatenate([pts * scales[0], pts * scales[-1]], axis=1)
        f = np.vstack((raw["triangles"], raw["triangles"] + size))
        data = Samples(dict(positions=p, triangles=f), spec)
        plan, _ = simplify(data)
        self.assertEqual(plan["removals"][:, 0].tolist(), [0, size])
        p[1, 0] = p[1, 1]
        with self.assertRaisesRegex(ValueError, "退化"):
            Samples(dict(positions=p, triangles=f), spec)

    def test_multiple_uv_maps_are_independent(self):
        from morpheion_core.patch_lod import Samples, audit, simplify

        raw, spec = TestPoseLOD.fan()
        uv = raw["positions"][0, :, :2]
        maps = np.stack([uv, uv * [-1, 1]], axis=1)
        all_uv = maps[raw["triangles"]]
        limits = dict(spec, corner_uv=0.01)

        def solve(source):
            samples = Samples(dict(raw, corner_uv=source), limits)
            mesh, _ = simplify(samples)
            audit(samples, mesh)
            return mesh

        out = solve(all_uv)
        self.assertEqual(len(out["removals"]), 1)
        np.testing.assert_array_equal(out["corner_uv"], maps[out["triangles"]])
        shifted = all_uv.copy()
        shifted[:, 0, :, 0] += 0.008
        self.assertEqual(len(solve(shifted)["removals"]), 1)
        # A discontinuity even in the second map only must lock its neighbourhood.
        shifted[0, 0, 1, 0] += 0.0001
        self.assertFalse(len(solve(shifted)["removals"]))
        for bad in (all_uv[:, :, :0], all_uv[..., 0:1], all_uv[..., None, :]):
            with self.assertRaisesRegex(ValueError, "UV"):
                solve(bad)

    def test_interleaved_clips_never_share_motion_velocity_or_intervals(self):
        from morpheion_core.patch_lod import Samples, audit, repair, simplify

        raw, spec = TestPoseLOD.fan()
        v = raw["positions"][0]
        w = v * [-1, -1, 1]
        w[0, 2] = 0.02
        raw.update(
            positions=np.array([v, w, v, w]), times=np.array([2, 1, 1, 2]), clips=np.array([9, 4, 9, 4])
        )
        limits = dict(spec, velocity=0.001, motion=0.01, max_gap=1)
        data = Samples(raw, limits)
        mesh, _ = simplify(data)
        self.assertEqual(len(mesh["removals"]), 1)
        details = {}
        self.assertEqual(audit(data, mesh, details=details)["motion"], 0)
        self.assertEqual(details["线性区间"]["区间数"], 2)
        self.assertEqual(details["线性区间"]["最大速度差"], 0)
        self.assertEqual([x["动作"] for x in details["线性区间"]["分动作"]], [4, 9])
        with self.assertRaises(ValueError):
            _ = data.clock
        actual = dict(
            raw,
            positions=raw["positions"][:, mesh["ids"]],
            triangles=np.searchsorted(mesh["ids"], mesh["triangles"]),
        )
        audit(data, mesh, actual)
        with self.assertRaisesRegex(ValueError, "动作"):
            audit(data, mesh, dict(actual, clips=actual["clips"][::-1]))
        raw["positions"][3, 0, 2] += 0.005
        recovered, count = repair(Samples(raw, limits), mesh, details)
        self.assertEqual((count, len(recovered["removals"])), (1, 0))
        self.assertEqual(details["撤回"][0]["动作"], 4)
        self.assertEqual(details["撤回"][0]["原因"], "velocity")

    def test_invalid_clips_and_gaps(self):
        from morpheion_core.patch_lod import Samples

        raw, spec = TestPoseLOD.fan()
        for clips in ([1, 2], [0, -1], [1.0, 1.0], [2], [[0, 0]]):
            with self.assertRaises(ValueError):
                Samples(dict(raw, times=np.arange(2), clips=np.array(clips)), dict(spec, velocity=0.1))
        named = dict(raw, clips=np.zeros(2, int))
        with self.assertRaises(ValueError):
            Samples(named, spec)
        for times in ([0, 0], [0, 2], [0, np.nan]):
            with self.assertRaises(ValueError):
                Samples(dict(named, times=np.array(times)), dict(spec, max_gap=1, velocity=0.1))

    def test_odd_grid_full_fringe_and_no_cracks(self):
        from morpheion_core.grid_lod import reduce_grid
        from morpheion_core.patch_lod import topology

        for rows, cols in [(2, 3), (8, 5), (10, 11), (18, 23), (21, 24), (27, 33)]:
            for wrap, tile in product([True, False], [2, 8, 64]):
                x, y = np.indices((rows, cols))
                theta = y * 2 * np.pi / cols
                p = np.stack((np.cos(theta), np.sin(theta), x) if wrap else (x, y, x * 0), axis=-1)
                raw = dict(positions=p[None])
                cfg = dict(positions=0.18, tile=tile, wrap=wrap, protect=[cols + 1])
                plan, errors = reduce_grid(raw, **cfg)
                reduce_grid(raw, verify=plan, **cfg)
                self.assertLessEqual(errors["positions"], 0.18)
                self.assertIn(cols + 1, plan["ids"])
                q = plan["quads"]
                tri = np.vstack([plan["triangles"], q[:, [0, 1, 2]], q[:, [0, 2, 3]]])
                _, _, border = topology(tri, x.size)
                np.testing.assert_array_equal(np.unique(tri), plan["ids"])
                self.assertEqual(len(border), 2 * (cols if wrap else rows + cols - 2))
                if rows == 2 or (wrap and cols < 6):
                    self.assertEqual(len(q), (rows - 1) * (cols if wrap else cols - 1))
                if rows > 15:
                    self.assertLess(len(plan["ids"]), x.size)

    def test_grid_clip_references_are_local(self):
        from morpheion_core.grid_lod import reduce_grid

        x, y = np.indices((9, 9))
        p = np.stack((x, y, x * 0), -1).astype(float)
        q = p.copy()
        q[3, 3, 2] = 0.12
        raw = dict(
            positions=np.array([p, q, q, p]), times=np.array([2, 2, 1, 1]), clips=np.array([0, 2, 2, 0])
        )
        cfg = dict(positions=0.25, motion=0.01, velocity=0.005)
        mesh, worst = reduce_grid(raw, **cfg)
        self.assertNotIn(30, mesh["ids"])
        self.assertEqual((worst["motion"], worst["velocity"]), (0, 0))
        raw["positions"][2, 3, 3, 2] += 0.006
        restored, _ = reduce_grid(raw, verify=mesh, repair=True, **cfg)
        self.assertIn(30, restored["ids"])

    def test_post_install_normal_rollback_is_local(self):
        from morpheion_core.patch_lod import Samples, audit, simplify, restore_shading

        raw, spec = TestPoseLOD.fan()
        p = raw["positions"]
        f = raw["triangles"]
        v = np.concatenate([p, p + [5, 0, 0]], axis=1)
        n = np.zeros_like(v)
        n[..., 2] = 1
        # The original centre and the actual surviving normals each differ
        # by less than .1 from flat, but in opposite directions.
        n[:, 0] = [0.06, 0, np.sqrt(1 - 0.06**2)]
        data = Samples(dict(positions=v, triangles=np.vstack([f, f + 7]), normals=n), dict(spec, normals=0.1))
        mesh, _ = simplify(data)
        self.assertEqual(len(mesh["removals"]), 2)

        def evaluated(plan):
            ids = plan["ids"]
            return dict(
                positions=v[:, ids], triangles=np.searchsorted(ids, plan["triangles"]), normals=n[:, ids]
            )

        for shift in (-0.06, -0.12):
            observed = evaluated(mesh)
            observed["normals"][1, :6] = [shift, 0, np.sqrt(1 - shift**2)]
            with self.assertRaisesRegex(ValueError, "法线|normals"):
                audit(data, mesh, observed)
            new, events = restore_shading(data, mesh, observed)
            self.assertEqual(new["removals"][:, 0].tolist(), [7])
            self.assertEqual([e["原点"] for e in events], [0])
            audit(data, new, evaluated(new))
        observed["positions"][0, 0, 2] += 0.00001
        with self.assertRaisesRegex(ValueError, "positions"):
            restore_shading(data, mesh, observed)

    def test_contact_classification_across_units_and_world_origins(self):
        from morpheion_core.lod_contact import interval_pairs

        tri = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
        for s in (1.0e-10, 1.0, 1.0e7):
            common = np.array([[1e5, 0, -100], [3e5, 900, 60]])
            a = (tri + common[:, None]) * s
            for offset, separate in (([0.6, 0.6, 0], True), ([0.4, 0.4, 0], False)):
                b = a + np.asarray(offset) * s
                self.assertEqual(bool(interval_pairs(a[None], b[None])[0][0]), separate)

    def test_closed_components_without_new_diagonals(self):
        from morpheion_core.patch_lod import Samples, audit, simplify

        raw, spec = TestPoseLOD.fan(3)
        p = raw["positions"]
        p[:, 0, 2] = 0.001
        # The tetrahedron already has the cap. On the second shell both
        # degree-three vertices would propose the very same cap.
        pair = np.concatenate([p, p[:, 0:1] * [1, 1, -1]], axis=1)
        tetra = np.vstack([raw["triangles"], [3, 2, 1]])
        shell = np.vstack([raw["triangles"], [[4, 2, 1], [4, 3, 2], [4, 1, 3]]])
        data = Samples(
            dict(
                positions=np.concatenate([p, pair + [10, 0, 0]], axis=1),
                triangles=np.vstack([tetra, shell + 4]),
            ),
            spec,
        )
        plan, _ = simplify(data)
        self.assertEqual(len(plan["removals"]), 1)
        self.assertIn(plan["removals"][0, 0], (4, 8))
        np.testing.assert_array_equal(tetra, plan["triangles"][:4])
        audit(data, plan)


class TestLODGuard(unittest.TestCase):
    def test_shear_and_world_motion(self):
        from morpheion_core.lod_guard import Guard, options

        p = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]])
        tri = np.array([[0, 1, 2], [2, 1, 3]])
        policy = options(dict(rim=False))
        for scale in (1e-7, 1.0, 1e7):
            a = p * scale
            rigid = a[:, [2, 0, 1]] + [scale * 16, -scale, scale * 41]
            guard = Guard([a, rigid], tri, policy)
            self.assertFalse(guard.flags.any())
            b = p.copy()
            b[:, 0] += 0.35 * p[:, 1]
            # Both coordinate-axis length changes are under 6%. The most
            # stretched tangent direction gains over 19%.
            guard = Guard([a, rigid, b * scale], tri, policy)
            sigma = np.linalg.svd([[1.0, 0.35], [0.0, 1.0]], compute_uv=False)
            np.testing.assert_allclose(guard.stretch, sigma[0] - 1)
            self.assertEqual(guard.flags.tolist(), [1] * len(p))

    def test_signed_hinge_and_wrapping(self):
        from morpheion_core.lod_guard import Guard, options

        def hinge(angle):
            a = np.deg2rad(angle)
            return np.array(
                [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, -np.cos(a), -np.sin(a)]]
            )

        f = np.array([[0, 1, 2], [1, 0, 3]])
        cfg = options(dict(rim=False))
        for seq, expected in [([-16, 16], 32), ([179, -179], 2), ([0, 0, 60], 60)]:
            q = Guard([hinge(v) for v in seq], f, cfg)
            np.testing.assert_allclose(q.bend, [expected, expected, 0, 0], atol=1e-9)
            self.assertEqual(q.flags.tolist(), [2, 2, 0, 0] if expected >= 20 else [0] * 4)
            self.assertEqual(bool(q.blocked.all()), expected >= 20)

    def test_disjoint_areas_and_postcheck(self):
        from morpheion_core.patch_lod import Samples, audit, simplify, repair

        raw, spec = TestPoseLOD.fan()
        f = raw["triangles"]
        p = raw["positions"]
        raw.update(
            triangles=np.vstack([f, f + 7]), positions=np.concatenate([p, p + [8.0, 0.0, 0.0]], axis=1)
        )
        raw["positions"][1, 0, 2] = 0.019
        plain = Samples(raw, spec)
        original, _ = simplify(plain)
        self.assertEqual(len(original["removals"]), 2)
        audit(plain, original)
        src = Samples(raw, dict(spec, guard=dict(rim=False, bend=1.0)))
        self.assertTrue(src.guard.blocked[:7].all())
        self.assertFalse(src.guard.blocked[7:].any())
        with self.assertRaisesRegex(ValueError, "保护面"):
            audit(src, original)
        details = {}
        saved, n = repair(src, original, details)
        self.assertEqual((n, details["撤回"][0]["原因"]), (1, "动态保护"))
        self.assertEqual(saved["removals"][:, 0].tolist(), [7])
        np.testing.assert_array_equal(saved["triangles"][:6], f)
        audit(src, saved)
        locked = Samples(raw, dict(spec, guard=True))
        unchanged, _ = simplify(locked)
        np.testing.assert_array_equal(unchanged["triangles"], raw["triangles"])
        self.assertFalse(len(unchanged["removals"]))
        audit(locked, unchanged)

    def test_grid_keeps_affected_quads_even_when_error_budget_is_loose(self):
        from morpheion_core.grid_lod import Grid, reduce_grid
        from morpheion_core.lod_guard import grid_guard, options

        x, y = np.indices((19, 23))
        v = np.stack([x, y, x * 0], -1).astype(float)
        w = v.copy()
        side = x > 9
        w[:, :, 0][side] = 9
        w[:, :, 2][side] = x[side] - 9
        diag = np.ones((2, 18, 22), bool)
        diag[1, 3, 7] = False
        cfg = dict(positions=100.0, tile=4)
        raw = dict(positions=np.stack([v, w]), diagonal=diag)
        old, _ = reduce_grid(raw, **cfg)
        with self.assertRaisesRegex(ValueError, "保护区"):
            reduce_grid(raw, verify=old, guard=True, **cfg)
        mesh, _ = reduce_grid(raw, verify=old, repair=True, guard=True, **cfg)
        fresh, _ = reduce_grid(raw, guard=True, **cfg)
        np.testing.assert_array_equal(fresh["ids"], mesh["ids"])
        g = Grid(*x.shape, False, 4)
        mask = grid_guard(raw, g, options(True))
        self.assertTrue(np.all(mask.flags.reshape(x.shape)[9] & 2))
        self.assertTrue(np.all(mask.flags[g.cells[3 * 22 + 7]] & 8))
        expected = {tuple(row) for row in g.cells[mask.protected_faces]}
        self.assertTrue(expected.issubset(set(map(tuple, mesh["quads"]))))
        self.assertLess(len(mesh["ids"]), x.size)
        reduce_grid(raw, guard=True, verify=mesh, **cfg)
        all_switched = np.stack([diag[0], ~diag[0]])
        original, _ = reduce_grid(dict(raw, diagonal=all_switched), guard=True, **cfg)
        self.assertEqual(len(original["quads"]), 18 * 22)

    def test_invalid_policy(self):
        from morpheion_core.lod_guard import options

        for value in (
            1,
            0,
            None,
            [],
            {"oops": 1},
            {"stretch": 0},
            {"stretch": True},
            {"bend": 181},
            {"bend": float("nan")},
            {"rim": 1},
        ):
            with self.assertRaises(ValueError):
                options(value)

    def test_guard_metadata_cannot_silently_disable_recheck(self):
        from morpheion_core.grid_lod import reduce_grid

        x, y = np.indices((13, 17))
        p = np.stack((x, y, 0 * x), -1).astype(float)
        inp = dict(positions=np.stack([p, p]))
        cfg = dict(positions=0.6, guard=dict(bend=12, rim=False))
        mesh, _ = reduce_grid(inp, **cfg)
        info = {}
        reduce_grid(inp, positions=0.6, verify=mesh, guard_report=info)
        self.assertEqual(info["参数"], dict(stretch=0.15, bend=12.0, rim=False))
        for forged in (np.ones(2), np.array([0.2, 5.0, 0.3]), np.array([np.nan, 1.0, 0.0])):
            with self.assertRaises(ValueError):
                reduce_grid(inp, positions=0.6, verify=dict(mesh, guard_config=forged))
        with self.assertRaisesRegex(ValueError, "配置"):
            reduce_grid(inp, positions=0.6, guard=dict(bend=32), verify=mesh)

    def test_rigid_wrapped_grid_does_not_create_fold(self):
        from morpheion_core.grid_lod import reduce_grid

        x, y = np.indices((11, 13))
        t = y * 2 * np.pi / 13
        p = np.stack((np.cos(t), np.sin(t), x), -1)
        moved = p[:, :, [1, 2, 0]] + [23, -8, 19]
        report = {}
        mesh, _ = reduce_grid(
            dict(positions=np.stack([p, moved])), wrap=True, guard=True, positions=0.45, guard_report=report
        )
        self.assertEqual((report["开边点"], report["拉伸点"], report["折叠点"]), (26, 0, 0))
        self.assertLess(len(mesh["ids"]), x.size)


class TestLODSearch(unittest.TestCase):
    def test_all_small_triangulations_against_independent_overlay(self):
        from morpheion_core.lod_patterns import patterns
        from morpheion_core.material_error import coefficients, crossings
        from morpheion_core.patch_lod import Samples, audit, rebuild

        rng = np.random.default_rng(143)
        for k, count in ((6, 8), (7, 35), (8, 124)):
            raw, spec = TestPoseLOD.fan(k)
            raw["positions"][1, :, 2] = rng.uniform(-0.012, 0.012, k + 1)
            raw["corner_uv"] = raw["positions"][0, raw["triangles"], :2]
            data = Samples(raw, dict(spec, corner_uv=0.001, face_angle=60, strain=0.5))
            self.assertEqual(len(patterns(k)), count)
            p, q = raw["positions"]
            f = raw["triangles"]
            xy = p[:, :2]
            distinct = set()
            for i in range(1, count + 1):
                mesh = rebuild(data, [(0, -i)])
                measured = audit(data, mesh)
                g = mesh["triangles"]
                distinct.add(frozenset(tuple(sorted(t)) for t in g))
                np.testing.assert_array_equal(mesh["corner_uv"], xy[g])
                self.assertEqual(len(set(mesh["source_faces"])), k - 2)
                edges = g[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
                sites = np.vstack((xy, crossings(xy[f[:, :2]], xy[edges])))
                diff = (coefficients(xy, f, sites) - coefficients(xy, g, sites)) @ q
                self.assertAlmostEqual(measured["positions"], np.linalg.norm(diff, axis=1).max(), places=10)
            self.assertEqual(len(distinct), count)

    def test_nonfan_only_then_new_expression_requires_rollback(self):
        from morpheion_core.patch_lod import Samples, audit, filter_changes, proposals, repair, replay
        from morpheion_core.lod_packing import candidate_map, pack

        raw, spec = TestPoseLOD.fan(8)
        raw["attributes"] = np.array([-0.8, 0.01, -0.24, -0.50, 0.45, 0.1, 0.54, 0.38, -0.78])[:, None]
        raw["times"] = np.arange(2)
        spec.update(attributes=0.4, guard=dict(rim=False), velocity=0.1)
        data = Samples(raw, spec)
        self.assertFalse(proposals(data, data.fit))
        options = proposals(data, data.fit, expand=True)
        self.assertTrue(options)
        self.assertTrue(all(r[2] < 0 for r in options))
        chosen = pack(data, candidate_map(data, options))
        mesh, n = filter_changes(data, chosen)
        self.assertEqual((n, len(mesh["triangles"])), (0, 6))
        self.assertEqual(chosen, replay(data, mesh))
        audit(data, mesh)
        for code in (None, np.array([125]), np.array([1.0]), np.array([0]), np.array([-1])):
            invalid = dict(mesh, patch_codes=code)
            if code is None:
                del invalid["patch_codes"]
            with self.assertRaises(ValueError):
                replay(data, invalid)
        changed = deepcopy(raw)
        changed["positions"][1, 0, 2] = 0.05
        new = Samples(changed, spec)
        with self.assertRaisesRegex(ValueError, "motion"):
            audit(new, mesh)
        fixed, n = repair(new, mesh)
        self.assertEqual(n, 1)
        self.assertNotIn("patch_codes", fixed)
        np.testing.assert_array_equal(fixed["triangles"], raw["triangles"])
        audit(new, fixed)

    def test_peak_curves_use_clip_local_predecessors_and_static_fields(self):
        from morpheion_core.lod_envelope import envelope, violations
        from morpheion_core.patch_lod import Samples, rebuild, audit

        raw, spec = TestPoseLOD.fan(6)
        p = np.repeat(raw["positions"][:1], 4, axis=0)
        p[:, 0, 2] = [0, 0.013, 0.006, 0.010]
        uv = p[0, :, :2].copy()
        uv[0, 0] += 0.001
        raw.update(
            positions=p,
            times=np.array([3, 1, 1, 2]),
            clips=np.array([7, 4, 7, 4]),
            corner_uv=uv[raw["triangles"]],
        )
        data = Samples(raw, dict(spec, velocity=0.1, corner_uv=0.01))
        for route in (1, -2):
            change = [(0, route)]
            mesh = rebuild(data, change)
            cap = envelope(data, mesh)
            np.testing.assert_allclose(cap["velocity"], [0.003, 0, 0, 0.003], atol=1e-12)
            np.testing.assert_allclose(cap["corner_uv"], 0.001, atol=1e-12)
            for k, top in audit(data, mesh).items():
                self.assertAlmostEqual(cap[k].max(), top)
            self.assertFalse(violations(data, cap, change))
            for name in ("velocity", "surface", "positions", "motion", "corner_uv"):
                tighter = dict(cap)
                tighter[name] = cap[name].copy()
                tighter[name][cap[name].argmax()] *= 0.9
                self.assertEqual(violations(data, tighter, change), set(change))

    def test_distance_inside_edge_outside_and_degenerate(self):
        from morpheion_core.lod_distance import closest

        tri = np.array([[[[0.0, 0, 0], [1, 0, 0], [0, 1, 0]]]])
        p = np.array([[[0.2, 0.2, 0.5]], [[0.7, 0.7, 0]], [[1, 2, 0]], [[-3, 0, 4]], [[0, 0, 0]]])
        f = np.repeat(tri, len(p), axis=0)
        f[-1] *= 0
        np.testing.assert_allclose(closest(p, f), [0.5, 0.4 / np.sqrt(2), np.sqrt(2), 5, np.inf])

    def test_independent_set_cardinality_and_cost(self):
        from morpheion_core.lod_packing import exact, approximate

        rng = np.random.default_rng(63)
        for n in range(1, 12):
            w = np.triu(rng.random((n, n)) < 0.31, 1)
            graph = {i: set(np.flatnonzero(row)) for i, row in enumerate(w | w.T)}
            cost = rng.integers(1, 220, size=n).tolist()

            def score(vs):
                return len(vs), -sum(cost[i] for i in vs)

            def independent(vs):
                return all(not (graph[i] & vs) for i in vs)

            options = ({i for i in graph if bits >> i & 1} for bits in range(1 << n))
            optimum = max(score(vs) for vs in options if independent(vs))
            chosen = exact(graph, set(graph), cost)
            self.assertTrue(independent(chosen))
            self.assertEqual(score(chosen), optimum)
            self.assertTrue(independent(approximate(graph, set(graph), cost)))
        graph = {i: {i - 1, i + 1} & set(range(80)) for i in range(80)}
        chosen = approximate(graph, set(graph), [1] * 80)
        self.assertEqual(len(chosen), 40)
        self.assertTrue(independent(chosen))
