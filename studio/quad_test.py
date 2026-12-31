"""Independent angle, gradient, path, scope and refusal checks."""

from copy import deepcopy
from math import comb
import unittest

import numpy as np
from morpheion_agentkit.quad_audit import QuadAudit, angle_field
from morpheion_agentkit.quad_relief import adjust, bernstein, gradient, unresolved
from morpheion_agentkit.pose import expansion, matrices
from quad_accept import example


class Geometry(unittest.TestCase):
    def setUp(self):
        self.p = np.asarray([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]])
        self.face = np.arange(4)[None, :]

    def test_jacobian(self):
        p = self.p.copy()
        p[2] += [-0.7, -0.72, 0.09]
        v = angle_field(p[None])[0]
        self.assertLess(v[0, 2], 0.0)
        for s in (0.02, 1.0, 2.4, 1000.0):
            x = p @ matrices([22, 87, 56]) * s + [1, 5, 18]
            np.testing.assert_allclose(v, angle_field(x[None])[0], atol=1e-11)

    def test_gradient(self):
        rng = np.random.default_rng(7421)
        p = self.p + rng.normal(0.0, 0.23, (48, 4, 3))
        d = rng.normal(0.0, 0.4, p.shape)
        for i in range(4):
            val, g = gradient(p, np.full(len(p), i))
            np.testing.assert_allclose(val, angle_field(p)[0][:, i], atol=1.0e-12)
            h = 1.0e-6
            numeric = (angle_field(p + h * d)[0] - angle_field(p - h * d)[0])[:, i] / (2 * h)
            np.testing.assert_allclose((g * d).sum((1, 2)), numeric, rtol=2.0e-6, atol=2.0e-9)

    def test_bernstein(self):
        rng = np.random.default_rng(312)
        p = self.p + rng.normal(0.0, 0.4, (52, 4, 3))
        q = p + rng.normal(0.0, 0.9, p.shape)
        c = bernstein(p, q)
        for t in np.linspace(0, 1, 23):
            x = p * (1 - t) + q * t
            normals = np.cross(x[:, 2] - x[:, 0], x[:, 3] - x[:, 1])
            expected = []
            for j in range(4):
                v = np.cross(x[:, (j + 1) % 4] - x[:, j], x[:, j - 1] - x[:, j])
                expected.append(2 * np.einsum("ij,ij->i", v, normals))
            actual = c @ np.array([comb(4, i) * t**i * (1 - t) ** (4 - i) for i in range(5)])
            np.testing.assert_allclose(np.array(expected).T, actual, atol=1e-12)

    def test_hidden_collapse(self):
        q = -self.p * 1.97
        # Endpoints and the standard dyadic grid all look convex.
        for t in np.linspace(0.0, 1.0, 33):
            self.assertGreater(angle_field(((1 - t) * self.p + t * q)[None])[0].min(), 0.99)
        times = unresolved(self.p, q, self.face)
        self.assertAlmostEqual(times[0], 1 / 2.97, delta=0.001)
        self.assertFalse(unresolved(self.p, self.p @ matrices([0, 0, 160]), self.face))

    def test_random_paths(self):
        rng = np.random.default_rng(875)
        n = 380
        faces = np.arange(n * 4).reshape(-1, 4)
        p = np.tile(self.p, (n, 1))
        q = p + rng.normal(0.0, 1.3, p.shape)
        flagged = unresolved(p, q, faces)
        seen = set()
        for t in np.linspace(0.0, 1.0, 201):
            v = angle_field((p + t * (q - p))[faces])[0].min(axis=1)
            seen.update(np.flatnonzero(v <= 0.0))
        self.assertTrue(seen and len(flagged) < n)
        self.assertFalse(seen - flagged.keys())

    def test_real_split(self):
        diag = QuadAudit(self.face, [4], [[4, 5, "框", ""]])
        ids = np.array([4, 4])
        a, b = (np.array(pair) for pair in ([[0, 1, 2], [0, 2, 3]], [[0, 1, 3], [1, 2, 3]]))
        self.assertEqual(diag.read(self.p, a, ids)["换对角数"], 0)
        q = self.p.copy()
        q[2] = [0.25, 0.26, 0.0]
        good, bad = (diag.read(q, x, ids) for x in (a, b))
        self.assertEqual(good["非凸面号"], [4])
        self.assertEqual(good["反向三角面数"], 0)
        self.assertEqual(bad["反向三角面数"], 1)
        self.assertEqual(bad["换对角数"], 1)
        self.assertEqual(bad["重点"][0]["最差角点"], 2)
        with self.assertRaises(ValueError):
            diag.read(q, a[:1], ids[:1])

    def test_triangle_collapse(self):
        rec = QuadAudit([], [], []).read(self.p, np.asarray([[0, 1, 1]]), np.array([9]))
        self.assertEqual(rec["退化面号"], [9])


class Repair(unittest.TestCase):
    def test_protected(self):
        doc, ctrl, req = example()
        raw = deepcopy(ctrl)
        new, reports = adjust(doc, ctrl, req)
        self.assertEqual(raw, ctrl)
        self.assertEqual(new["形态"]["顶起"], ctrl["形态"]["顶起"])
        self.assertTrue(0 < reports[0]["存储峰移mm"] <= req[0]["限移mm"])
        src, dst = (expansion(x["形态"]["横移"]["软垫"], 442) for x in (ctrl, new))
        np.testing.assert_array_equal(src[0], dst[0])
        np.testing.assert_array_equal(src[1][:, 2], dst[1][:, 2])
        self.assertEqual(new, adjust(doc, ctrl, req)[0])
        with self.assertRaisesRegex(ValueError, "未发现"):
            adjust(doc, new, req)

    def test_refusal(self):
        doc, ctrl, req = example()
        for changes in (
            dict(保护=[220]),
            dict(固定轴="YX"),
            dict(固定轴="XYZ"),
            dict(形态="未知"),
            dict(限移mm=0.01),
            dict(限移mm=True),
            dict(限移mm=float("nan")),
            dict(缓冲圈=-1),
            dict(保护=[220, 220]),
            dict(余量=0.6),
            dict(平顺=200),
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                adjust(doc, ctrl, [{**req[0], **changes}])
        with self.assertRaises(ValueError):
            adjust(doc, ctrl, req * 2)
        with self.assertRaisesRegex(ValueError, "单独"):
            adjust(doc, dict(ctrl, 复测=ctrl["复测"][:2]), req)

    def test_no_transfer(self):
        from quad_cli import compare

        def rec(identifier):
            info = dict(局部非凸面数=1, 非凸面号=[identifier], 四边面数=6)
            return dict(静止指纹="zero", 分档=[dict(名称="活动", 面角={"面": info})])

        self.assertEqual(compare(rec(1), rec(2))[0]["面号"], [2])
        self.assertEqual(compare(rec(1), rec(1)), [])


class Strip(unittest.TestCase):
    def test_angles(self):
        from morpheion_agentkit.sight import prepare, series

        sample = dict(
            名称="弧口",
            部件="甲",
            角度=[0.0, 0.0],
            范围mm=[-1, -0.2, 1, 0.2],
            沿线mm=[[-1.0, 2.0], [0.0, 3.0], [1.0, 2.0]],
            格数=[10, 10],
        )
        row = prepare([sample], ["甲"])["弧口"]
        np.testing.assert_allclose(row[8], 3.0 - abs(row[4]), atol=1.0e-8)
        self.assertEqual(list(series([dict(sample, 姿势=["合"])], ["甲"], ["合", "开"])), ["合"])
        for path in (
            [[0, 2], [1, 3]],
            [[1.0, 0.0], [-1.0, 0.0]],
            [[-1, 2], [0, 0], [0, 1], [1, 2]],
            [],
            [[-1, 0], [1, True]],
        ):
            with self.assertRaises(ValueError):
                prepare([dict(sample, 沿线mm=path)], ["甲"])
        with self.assertRaises(ValueError):
            series([dict(sample, 姿势=["未知"])], ["甲"], ["合", "开"])

    def test_strip(self):
        from morpheion_agentkit.sight import prepare, inspect

        class Plate:
            def __init__(self, cover):
                self.cover = cover

            def ray_cast(self, origin, direction):
                x, _, z = origin
                dist = (None if abs(z - 3 + abs(x)) < 0.021 else 2.0) if self.cover else 3.0
                return None, None, None, dist

        sample = dict(
            名称="弧口",
            部件="内",
            角度=[0.0, 0.0],
            范围mm=[-1, -0.2, 1, 0.2],
            沿线mm=[[-1.0, 2.0], [0.0, 3.0], [1.0, 2.0]],
            格数=[100, 20],
        )
        boxes = {k: (np.array([-2.0, -1.0, 1.0]), np.array([2.0, 1.0, 4.0])) for k in ("内", "外")}
        views = prepare([sample], list(boxes))
        r = inspect(views, boxes, {"内": Plate(False), "外": Plate(True)})["弧口"]
        self.assertEqual(r["可见"], 200)
        self.assertEqual(r["最大连续宽高mm"], [2.0, 0.04])
        self.assertIsNone(r["左轮廓至目标mm"])
        self.assertTrue(r["边界截到目标"])

    def test_shared_return(self):
        from morpheion_agentkit.underlap import back_bend

        g = np.array([[-2.0, 0.0, 0.0], [2.0, 0.0, 0.0]])
        xy = np.array(
            [[0.0, 0.0, 0.0], [0.0, 0.3, 0.0], [0.0, 0.3, 0.04], [0.0, 1.0, 0.0], [2.2, 0.3, 0.0]]
        )
        opts = dict(
            ends=[-2.0, -1.0, 1.0, 2.0],
            height=[0.035, 0.11],
            depth=[0.3, 0.8],
            vertical=[0.1, 0.2],
            separation=[0.2, 0.4],
        )
        after = back_bend(xy, g, g - [0.0, 0.5, 0.0], **opts)
        np.testing.assert_allclose(
            after - xy,
            [[0.0, 0.0, 0.0], [0.0, 0.0, 0.11], [0.0, 0.0, 0.11], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]],
        )
        np.testing.assert_allclose(back_bend(xy, g, g, weights=np.zeros(5), **opts), xy)
        with self.assertRaises(ValueError):
            back_bend(xy, g[::-1], g, **opts)


class ProfileFairing(unittest.TestCase):
    def test_zero_detail(self):
        from morpheion_agentkit.ribbon import fit

        rng = np.random.default_rng(981)
        x, y = rng.uniform(-1.15, 1.15, (2, 600))
        z = 0.7 * x * y - 0.04 * x + 0.6 * y**2 + 0.02 * x * x - 0.3
        area = rng.uniform(0.05, 3.0, len(x))
        actual = fit(np.column_stack((x, y, z)), area, [0.2, 0.25])
        np.testing.assert_allclose(z, actual, atol=1.0e-12)

    def test_local_derivative(self):
        from morpheion_agentkit.ribbon import curvature

        x = np.linspace(-2.0, 2.0, 41)
        step = x[1] - x[0]
        k, r = curvature((0.1 * x**3 - 0.05 * x * x)[None], step)
        self.assertAlmostEqual(k[0, 16], -0.1)
        self.assertAlmostEqual(r[0, 16], 0.6)
        k2, r2 = curvature((0.1 * x**3 - 0.05 * x * x)[None] * 3.0, step * 3.0)
        np.testing.assert_allclose(r2, r / 9.0, atol=1.0e-11)
        np.testing.assert_allclose(k2, k / 3.0, atol=1.0e-11)

    def test_height_overlap_and_gap(self):
        from morpheion_agentkit.ribbon import heights

        p = np.array([[0.0, 0.0, 1.0], [2.0, 0.0, 0.0], [0.0, 2.0, 0.5]])
        f = np.arange(3)[None]
        s = np.array([[0.5, 0.5]])
        self.assertAlmostEqual(heights(p, f, s)[0], 0.625)
        with self.assertRaisesRegex(ValueError, "缺测"):
            heights(p, f, s + 3.0)
        with self.assertRaisesRegex(ValueError, "多层"):
            heights(np.vstack((p, p + [0.0, 0.0, 1.0])), np.vstack((f, f + 3)), s)

    def test_density_rotation_and_undo(self):
        from morpheion_agentkit.loft import build
        from morpheion_agentkit.series import Stack
        from ribbon_accept import specimen

        for size in (35, 51, 81, 101):
            spin = []
            for angle in (0, 43):
                doc, ops = specimen(size, angle)
                mesh = build(doc["部件"][0]["形体"])[0]
                log = Stack(mesh).apply(ops)
                entry = log.effective[0]
                row = entry["row"]
                a, b = row["曲带前"], row["曲带后"]
                self.assertEqual(a["实测点"], 205)
                self.assertTrue(np.all(np.array(b["各线变化率均方根"]) < a["各线变化率均方根"]))
                self.assertLess(b["变化率峰值"], a["变化率峰值"])
                self.assertLess(abs(row["净扫量mm3"]), 1.0e-7)
                self.assertFalse(row["复查"]["提示"])
                result = log.mesh["v"].copy()
                log.seek(0)
                np.testing.assert_array_equal(log.mesh["v"], mesh["v"])
                log.seek(1)
                np.testing.assert_array_equal(log.mesh["v"], result)
                replay = Stack(mesh).apply([entry["pen"]])
                np.testing.assert_array_equal(replay.mesh["v"], result)
                spin.append(np.linalg.norm(result - mesh["v"], axis=1))
            np.testing.assert_allclose(spin[0], spin[1], rtol=1.0e-3, atol=1.0e-5)

    def test_controls(self):
        from morpheion_agentkit.loft import build
        from morpheion_agentkit.series import Stack
        from ribbon_accept import specimen

        doc, ops = specimen(51)
        mesh = build(doc["部件"][0]["形体"])[0]
        raw = ops[0]
        pin = raw["定位"] + 3
        entry = Stack(mesh).stroke(dict(raw, 保护=[pin]))
        self.assertNotIn(pin, entry["ids"])
        for bad in [dict(带宽=0.01), dict(平顺尺度=[0, 1]), dict(补量mm3=1), dict(横向=[0, 0, 0])]:
            with self.assertRaises(ValueError):
                Stack(mesh).stroke(dict(raw, **bad))
        stale = deepcopy(entry["pen"])
        stale["精修笔"]["请求"]["强度"] = 0.25
        with self.assertRaises(ValueError):
            Stack(mesh).stroke(stale)


class Seam(unittest.TestCase):
    def test_sheets(self):
        from seam_accept import example
        from morpheion_agentkit.function_mesh import unpack
        from morpheion_agentkit.seam import data, sheet_topology

        doc, program, req, _ = example()
        _, p, f = unpack(doc["部件"][0]["形体"]["函数面"])
        opts = data(req[0], len(p))
        quads = f[f[:, 0] == 4, 1:]
        sheet_topology(quads, opts["strips"])
        opts["strips"][0][:, [1, 2]] = opts["strips"][0][:, [2, 1]]
        with self.assertRaisesRegex(ValueError, "片区"):
            sheet_topology(quads, opts["strips"])
        with self.assertRaises(ValueError):
            data(dict(req[0], 角度=[[0, 90]]), len(p))
        with self.assertRaises(ValueError):
            data(dict(req[0], 可动=[len(p) - 1, len(p) - 1]), len(p))

    def test_vertex_face(self):
        from morpheion_agentkit.seam import obstacles

        p = np.array(
            [
                [0.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.2, 0.2, 0.01],
                [0.22, 0.2, 0.01],
                [0.2, 0.22, 0.01],
            ]
        )
        tri = np.arange(6).reshape(2, 3)
        sel = np.arange(6) == 3
        ids, coeff, g = obstacles(p, tri, sel)
        self.assertAlmostEqual(g.max(), -0.0095)
        self.assertGreater((g - (coeff * (-0.012 * sel)[ids]).sum(1)).max(), 0)
        np.testing.assert_allclose(coeff.sum(1), 0, atol=1.0e-12)

    def test_crossing_edges(self):
        from morpheion_agentkit.seam import obstacles

        p = np.array(
            [
                [-1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0],
                [1.0, 0.02, 0.0],
                [0.0, -1.0, 0.01],
                [0.0, 1.0, 0.01],
                [0.02, 1.0, 0.01],
            ]
        )
        tr = np.arange(6).reshape(2, 3)
        mask = np.arange(6) >= 3
        ids, coeff, g = obstacles(p, tr, mask)
        self.assertGreaterEqual(len(ids), 4)
        self.assertTrue((g - (coeff * (-0.012 * mask)[ids]).sum(1) > 0).all())


class Imprint(unittest.TestCase):
    def setUp(self):
        from imprint_accept import example

        self.doc, self.ctrl, self.ops = example()

    def test_index_order_and_repeat(self):
        from morpheion_agentkit.imprint import imprint
        from morpheion_agentkit.pose import stamp

        orig = stamp(self.doc)
        new, program, moved, note = imprint(self.doc, self.ctrl, self.ops)
        self.assertEqual(stamp(self.doc), orig)
        self.assertNotIn(220, moved)
        self.assertGreater(len(moved), 10)
        self.assertEqual(program, dict(self.ctrl, 来源=stamp(new)))
        self.assertEqual(stamp(imprint(self.doc, self.ctrl, note["重放笔"])[0]), stamp(new))
        with self.assertRaisesRegex(ValueError, "版本不匹配"):
            imprint(new, self.ctrl, self.ops)
        with self.assertRaisesRegex(ValueError, "已过期"):
            imprint(new, program, note["重放笔"])
        with self.assertRaisesRegex(ValueError, "没有变化"):
            imprint(self.doc, self.ctrl, self.ops[:-1])

    def test_compensation(self):
        from morpheion_agentkit.imprint import imprint
        from morpheion_agentkit.function_mesh import unpack

        raw = self.ops[0]
        args = dict(方向=[1, 0, 0], 起止mm=[-4, 4])
        op = dict(raw, 补偿带=args, 保护缓冲mm=1.0)
        doc, _, _, note = imprint(self.doc, self.ctrl, [op])
        q = unpack(doc["部件"][0]["形体"]["函数面"])[1]
        self.assertAlmostEqual(note["净扫量mm3"], 0.0, places=7)
        self.assertLess(q[222, 2], q[218, 2])
        self.assertEqual(q[220, 2], 0.0)
        for broken in (dict(方向=[0, 0, 0]), dict(起止mm=[1, 1]), dict(起止mm=[40, 50])):
            with self.assertRaises(ValueError):
                imprint(self.doc, self.ctrl, [dict(op, 补偿带=dict(args, **broken))])
        for change in (
            dict(保持体量=False),
            dict(保护=[]),
            dict(保护缓冲mm=-1),
            dict(深度场=dict(op["深度场"], 视向="-Z")),
        ):
            with self.assertRaises(ValueError):
                imprint(self.doc, self.ctrl, [dict(op, **change)])

    def test_clearance(self):
        from morpheion_agentkit.local_depth import clearance

        # The shortest route must follow the connecting edges, not jump a slit.
        p = np.array([[0.0, 0, 0], [1, 0, 0], [2, 0, 0], [2, 1, 0], [1, 0.001, 0], [1, 0.002, 0]])
        edges = np.array([[0, 1], [1, 2], [2, 3], [3, 4]])
        d = clearance(p, edges, np.arange(6) > 0, 6.0)
        np.testing.assert_allclose(d[:4], [0, 0, 1, 2])
        self.assertGreater(d[4], 3)
        self.assertEqual(d[5], 6.0)

    def test_turns(self):
        from morpheion_agentkit.silhouette import turns, camera, compare
        from morpheion_agentkit.imprint import difference, gauges, profiles
        from morpheion_agentkit.loft import build

        a, b, _, _ = camera(dict(转屏度=90))
        np.testing.assert_allclose(a, [0, 0, 1], atol=1.0e-14)
        np.testing.assert_allclose(b, [1, 0, 0], atol=1.0e-14)
        rows = [dict(行=v, 横坐标px=[v * v, -v * v]) for v in [-2, -1, 0, 1, 2]]
        reading = turns(rows, "双")
        self.assertEqual(reading["左"], reading["右"])
        self.assertEqual(reading["左"]["转角度"][1], 90.0)
        rows[2]["横坐标px"] = None
        self.assertEqual(turns(rows, "双")["左"]["缺测行"], [-1.0, 0.0, 1.0])
        m = build(self.doc["部件"][0]["形体"])[0]
        spec = dict(行=[-3.0, -1.0, 1.0, 3.0], 侧="右", 读转角=True, 转屏度=90, 名称="边")
        p, f = m["v"], m["f"]
        info = compare(p, f, [spec], (p, f))[0]
        self.assertEqual(info["转角"]["右"]["转角度"], [0.0, 0.0])
        self.assertEqual(info["转角"], info["对照转角"])
        old = profiles(p, f, [spec])
        self.assertAlmostEqual(difference(old, profiles(p + [0, 0, 0.26], f, [spec]))["边"]["峰移mm"], 0.26)
        for bad in (dict(读转角=1), dict(行=[-2, -2, 1]), dict(行=[1, 0, -1]), dict(转屏度=361)):
            with self.assertRaises(ValueError):
                compare(p, f, [dict(spec, **bad)])
        with self.assertRaises(ValueError):
            gauges([dict(spec, 姿势=["未知"])], {"静止"})

    def test_fail_closed(self):
        from imprint_cli import compare

        base = dict(
            名称="静止",
            笔外摘要="a",
            面序与UV摘要="b",
            面角={"块": dict(四边面数=1, 局部非凸面数=0, 非凸面号=[])},
        )
        a = dict(分档=[base], 静止指纹={"块": "a"})
        b = dict(分档=[deepcopy(base)], 静止指纹={"块": "b"})
        self.assertEqual(compare(a, b, "块"), [])
        for attr in ("笔外摘要", "面序与UV摘要"):
            with self.assertRaises(ValueError):
                compare(a, dict(b, 分档=[dict(base, **{attr: "bad"})]), "块")
        b["分档"][0]["面角"]["块"].update(局部非凸面数=1, 非凸面号=[0])
        self.assertEqual(compare(a, b, "块")[0]["面号"], [0])
