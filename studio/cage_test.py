"""Numeric topology, grouping, movement data and camera visibility fixtures."""

import base64, copy, hashlib, unittest
import numpy as np
from morpheion_agentkit.cage import Cage, branch_rows, subdivide, stitch, grouped_hits, boundary
from morpheion_agentkit.pose import plan, projected, from_pair, stamp, sparse, expansion
from morpheion_agentkit.function_mesh import unpack
from morpheion_agentkit.atelier import samples
from morpheion_agentkit.sight import prepare, longest
from pose_accept import example, block


class TestProjectionPitch(unittest.TestCase):
    def test_orthographic_sections(self):
        from morpheion_agentkit.continuity import project

        v = np.array([[0, 0, 0], [4, 0, 8], [0, 6, 6]], float)
        f = np.array([[0, 1, 2]])
        x = np.arange(0.0, 2.0, 0.5)
        for y in (np.arange(0.0, 6.0, 1.5), np.array([4., 2., 0.]), np.array([3.])):
            z, ids = project(v, f, x, y)
            expected = 2 * x + y[:, None]
            valid = x / 4 + y[:, None] / 6 <= 1
            np.testing.assert_array_equal(ids >= 0, valid)
            np.testing.assert_allclose(z[valid], expected[valid], atol=1e-12)
            self.assertTrue(np.isnan(z[~valid]).all())
        for bad in ([0, 0], [0, 2, 3], [0, np.nan], []):
            with self.assertRaises(ValueError):
                project(v, f, x, bad)


class TestCage(unittest.TestCase):
    def test_shorthand(self):
        from morpheion_agentkit.atelier import components

        item = block("放样", [0, 0, 0]).recipe()[0]
        bare = item["形体"]
        self.assertEqual(components(bare), components(dict(部件=[dict(名称="放样", 形体=bare)])))
        spec, mesh, _ = next(samples(bare))
        self.assertFalse(spec["光滑"])
        self.assertEqual(spec["面组"], [])

    def test_solid(self):
        c = block("体", [0, 0, 0])
        c.faces[1] = c.faces[1][::-1]
        item, report = c.recipe()
        self.assertEqual(report["点数"], 8)
        self.assertEqual(item["面组"], [[0, 2, "端面", "灰模"], [2, 6, "壁面", "灰模"]])
        _, m, r = next(samples(dict(部件=[item])))
        self.assertEqual(r["开口数"], 0)
        self.assertEqual(boundary(m["faces"]), [])
        p, f, labels, (track,) = subdivide(c, 1, [[0, 1, 3, 2]])
        self.assertEqual((len(p), len(f), len(track)), (26, 24, 8))
        self.assertEqual(labels.count(("端面", "灰模")), 8)
        np.testing.assert_allclose(p.mean(0), 0, atol=1e-8)

    def test_zip(self):
        for n, m in [(3, 5), (5, 3), (12, 12)]:
            rows = list(stitch(range(n), range(n, n + m)))
            self.assertEqual(sum(len(q) - 2 for q in rows), n + m)
            self.assertEqual(sorted(map(len, boundary(rows))), sorted([n, m]))

    def test_windows(self):
        c = Cage("环")
        r = np.arange(40).reshape(5, 8)
        (a,) = branch_rows(c, r, [(1, 3, 6, 9)])
        self.assertEqual(len(np.unique(a)), 10)
        self.assertEqual(sorted(map(len, boundary(c.faces))), [8, 8, 10])
        with self.assertRaises(ValueError):
            branch_rows(Cage("窗"), r, [(1, 3, 2, 5), (2, 4, 1, 3)])

    def test_reject_bad(self):
        for mode in ("empty", "edge", "id", "repeat", "open", "loose"):
            c = block("体", [0, 0, 0])
            if mode == "empty":
                c = Cage("空")
            elif mode == "edge":
                c.face([0, 1, 3])
            elif mode == "id":
                c.faces[0][0] = -1
            elif mode == "open":
                c.faces.pop()
                c.labels.pop()
            elif mode == "loose":
                c.face(c.add(np.eye(3) + 12))
            elif mode == "repeat":
                c.face([1, 1, 2])
            with self.subTest(mode), self.assertRaises(ValueError):
                c.recipe()

    def test_group_map(self):
        source, _ = example()
        item = source["部件"][0]
        p = np.arange(18).reshape(6, 3)
        tri = np.array([[0, 1, 2], [1, 2, 3], [3, 4, 5]])
        groups = [[0, 1, "乙", "灰模"], [1, 2, "甲", "灰模"]]
        r = grouped_hits(p, tri, np.array([0, 0, 1]), [(0, 2), (1, 2)], groups)
        self.assertEqual(r[0]["交叉对"], 2)
        self.assertEqual(r[0]["区域"], sorted(["甲", "乙"]))
        for bad in ([[0, 8, "A", "灰模"]], [[0, 2, "A", "灰模"], [1, 5, "B", "灰模"]], [[0, 1, "A", "假"]]):
            with self.assertRaises(ValueError):
                list(samples(dict(部件=[dict(item, 面组=bad)])))


class TestPose(unittest.TestCase):
    def test_arc_targets(self):
        from morpheion_agentkit.blend_curves import fit

        src, prog = example()
        points = {x["名称"]: unpack(x["形体"]["函数面"])[1] for x in src["部件"]}
        p = points["甲"]
        for degree in (2, 3, 4):

            def pose(a, b):
                return p * [1 + 0.4 * a, 1, 1] + [b, a * b ** (degree - 1), a - a**degree]

            prog["形态"]["横移"] = {"甲": sparse(p, pose(0, 1))}
            arc = fit("甲", ["伸展", "横移"], p, prog["形态"], pose, degree)
            plan_doc = dict(prog, 弧线补形=[arc])
            centers, edits, _ = plan(src, plan_doc)
            for a, b in ((0, 0), (0.8, 0.3), (0.31, 0.93), (1, 1), (0.5, 0.5), (1, 0)):
                got = projected(points, centers, edits, {"伸展": a, "横移": b}, {})
                np.testing.assert_allclose(got["甲"], pose(a, b), atol=1.0e-6)
        for bad in (
            [arc, arc],
            [dict(arc, 阶数=6)],
            [dict(arc, 控制=["伸展", "伸展"])],
            [dict(arc, 系数=[])],
            [dict(arc, 脚本="无效")],
        ):
            with self.assertRaises(ValueError):
                plan(src, dict(prog, 弧线补形=bad))
        altered = copy.deepcopy(plan_doc)
        q = p.copy()
        q[0] += 0.5
        altered["形态"]["横移"]["甲"] = sparse(p, q)
        with self.assertRaisesRegex(ValueError, "控制点集"):
            plan(src, altered)
        with self.assertRaisesRegex(ValueError, "静态"):
            fit("甲", ["伸展"], p, prog["形态"], lambda x: p + 1.0)

    def test_scoped_action(self):
        from morpheion_agentkit.pose import protected_points

        src, prog = example()
        item = src["部件"][0]
        _, p, tab = unpack(item["形体"]["函数面"])
        ends = protected_points(item, p, tab, {"面组": ["端面"]})
        self.assertTrue(ends.all())  # All cube vertices touch the protected side walls.
        box = [-2, -2, -2, -1, 2, 2]
        rule = {"避让盒": [box]}
        np.testing.assert_array_equal(protected_points(item, p, tab, rule), p[:, 0] < 0)
        prog["作用域"] = {"伸展": {"甲": rule, "乙": {"面组": ["端面", "壁面"]}}}
        with self.assertRaisesRegex(ValueError, "误动 4 点"):
            plan(src, prog)
        q = p.copy()
        q[p[:, 0] > 0] += [0.5, 0, 0]
        prog["形态"]["伸展"]["甲"] = sparse(p, q)
        audit = {}
        plan(src, prog, audit=audit)
        self.assertEqual(audit["作用域"]["伸展"]["甲"], dict(保护点=4, 移动点=4, 越界点=0))
        for bad in (
            {"面组": ["未知"]},
            {"避让盒": [[3, 3, 3, 4, 4, 4]]},
            {"避让盒": [box[:3]]},
            {"面组": ["端面", "端面"]},
            {"面组": []},
            {"避让盒": []},
            {},
        ):
            with self.subTest(bad), self.assertRaises(ValueError):
                protected_points(item, p, tab, bad)
        for bad in ({"伸展": {"甲": rule}}, {"拼错": {}}, {"伸展": []}):
            with self.subTest(bad), self.assertRaises(ValueError):
                plan(src, dict(prog, 作用域=bad))

    def test_protected_triangle_padding(self):
        from morpheion_agentkit.pose import protected_points

        item = {"面组": [[0, 1, "A", "灰模"], [1, 2, "B", "灰模"]]}
        tab = np.array([[3, 0, 1, 2, 0], [3, 1, 2, 3, 0]])
        protected = protected_points(item, np.zeros((4, 3)), tab, {"面组": ["A"]})
        np.testing.assert_array_equal(protected, [False, True, True, True])

    def test_sparse_and_pivot(self):
        src, prog = example()
        centers, edits, cases = plan(src, prog)
        p = {s["名称"]: unpack(s["形体"]["函数面"])[1] for s in src["部件"]}
        self.assertEqual(len(cases), 3)
        q = projected(p, centers, edits, {"伸展": 0.5}, {"乙": [0.0, 0.0, 90.0]})
        np.testing.assert_allclose(q["甲"], p["甲"] * [1.2, 1, 1])
        np.testing.assert_allclose(q["乙"][:, 0], 5 - 1.05 * p["乙"][:, 1])
        np.testing.assert_allclose(q["乙"][:, 1], p["乙"][:, 0] - 5)
        self.assertEqual(stamp(src), prog["来源"])

    def test_reject_stale(self):
        src, prog = example()
        for change in (
            dict(来源="0" * 64),
            dict(主件="丙"),
            dict(复测=[]),
            dict(转轴={"丙": [0.0, 0.0, 0.0]}),
            dict(局部原点={"丙": [0.0, 0.0, 1.0]}),
            dict(局部原点={"乙": [0.0, 0.0, 1.0]}),
            dict(局部原点={"甲": [float("nan"), 0.0, 0.0]}),
            dict(形态={"A.b": prog["形态"]["伸展"]}),
            dict(复测=[dict(名称="冲突", 形态=dict(伸展=1.1))]),
            dict(复测=[dict(名称="静止", 形态=dict(伸展=0.1))]),
            dict(复测=prog["复测"] * 2),
        ):
            with self.assertRaises(ValueError):
                plan(src, dict(prog, **change))
        other = copy.deepcopy(src)
        other["部件"][0]["材质"] = "哑白"
        with self.assertRaises(ValueError):
            plan(other, prog)

    def test_reject_invalid_data(self):
        a = np.eye(3)
        with self.assertRaises(ValueError):
            sparse(a, a)
        with self.assertRaises(ValueError):
            sparse(a, np.full_like(a, np.inf))
        v = sparse(a, a * 2)
        with self.assertRaises(ValueError):
            expansion(dict(v, 摘要="0" * 64), 3)
        with self.assertRaises(ValueError):
            expansion(v, 2)
        data = bytearray(base64.b64decode(v["数据"]))
        data[:4] = (1).to_bytes(4, "little")
        with self.assertRaises(ValueError):
            expansion(
                dict(v, 数据=base64.b64encode(data).decode(), 摘要=hashlib.sha256(data).hexdigest()), 3
            )
        src, _ = example()
        a, b = src["部件"]
        with self.assertRaises(ValueError):
            from_pair(a, b)

    def test_sight(self):
        mask = np.array([[1, 1, 0, 1, 1, 1], [0, 1, 0, 1, 1, 0]], bool)
        self.assertEqual(longest(mask), 3)
        self.assertEqual(longest(mask.T), 2)
        self.assertEqual(longest(~np.ones_like(mask)), 0)
        spec = dict(名称="测试", 部件="甲", 角度=[-90, 0], 范围mm=[-2, -1, 3, 1], 格数=[50, 20])
        row = prepare([spec], ["甲"])["测试"]
        np.testing.assert_allclose(row[1], [0, 1, 0], atol=1e-7)
        np.testing.assert_allclose(row[3], [-1, 0, 0], atol=1e-7)
        self.assertAlmostEqual(row[4][0], -1.95)
        with self.assertRaises(ValueError):
            prepare([spec, spec], ["甲"])
        with self.assertRaises(ValueError):
            prepare([spec], ["乙"])


class TestMeridians(unittest.TestCase):
    def test_material_rims_with_unequal_turns(self):
        from morpheion_agentkit.aperture import edge_strip, rim_strip, visibility

        upper, lower = [0, 1, 2], [5, 6, 7]
        paths = dict(upper=[0, 3, 1, 4, 2], lower=lower)
        # A triangular bend in the rim is missed by sampling endpoints alone.
        v = np.array([[-2, 0, 1], [0, 0, 1], [2, 0, 1], [-1, 0, 1.6], [1, 0, 1.6],
                      [-2, 0, -1], [0, 0, -1], [2, 0, -1], [0, 0, 3], [0, 0, -3]], float)
        f = np.array([[0, 3, 8], [3, 1, 8], [1, 4, 8], [4, 2, 8], [5, 6, 9], [6, 7, 9]])
        inside = (np.array([[-1.2, 1., 1.14], [-.8, 1., 1.14], [-1., 1., 1.42]]), np.array([[0, 1, 2]]))
        opts = dict(center=[0, 0, 0], views=[[0, 0]], grid=[101, 101, .05], tolerance=0.)
        coarse = rim_strip(upper, lower, len(v))
        dense = edge_strip(upper, lower, len(v), f, paths)
        self.assertEqual(len(dense), 6)
        self.assertGreater(visibility((v, f), inside, coarse, closed=False, **opts)[0]["leaks"], 0)
        row = visibility((v, f), inside, dense, closed=False, **opts)[0]
        self.assertEqual(row["leaks"], 0)
        self.assertGreater(row["visible"], 0)
        self.assertEqual(visibility((v, f), inside, dense, closed=True, **opts)[0]["leaks"], row["visible"])
        for top in ([0, 1, 2], [0, 3, 0, 1, 4, 2], [0, 3, 8, 4, 2], [0, 1, 6, 2], [0, 3, 1, 20, 2]):
            with self.assertRaises(ValueError):
                edge_strip(upper, lower, len(v), f, dict(upper=top, lower=lower))

    def test_rim_corners_reuse_only_the_common_endpoints(self):
        from morpheion_agentkit.aperture import edge_strip

        f = np.array([[0, 4, 5], [4, 1, 5], [1, 5, 2], [2, 5, 3], [3, 5, 0]])
        paths = dict(upper=[0, 4, 1, 2], lower=[0, 3, 2])
        t = edge_strip([0, 1, 2], [0, 3, 2], 6, f, paths)
        self.assertEqual(len(t), 3)
        self.assertFalse(any(len(set(face)) != 3 for face in t))
        self.assertEqual(set(t.ravel()), {0, 1, 2, 3, 4})

    def test_reaim(self):
        from morpheion_agentkit.aperture import close_meridians

        y = np.array([[-14.0, -16.0, -18.0], [-19.0, -20.0, -17.0], [-13.0, -14.0, -15.0]])
        z = np.array([[12.0, 11.0, 9.0], [7.0, -3.0, 11.0], [-4.0, -3.0, -8.0]])
        seam = np.full_like(z, -3.0)
        weight = np.tile([[0.0], [1.0], [0.4]], (1, 3))
        args = dict(closure=1.0, margin=0.5, fade=2.0, allowance=0.207)
        a, b, r = close_meridians(y, z, seam, 1, weight, **args)
        self.assertGreater(r["全幅范围mm"], 14)
        np.testing.assert_allclose(b[1], seam[1], atol=1e-9)
        self.assertTrue(np.array_equal(y[0], a[0]))
        self.assertTrue(np.array_equal(z[0], b[0]))
        with self.assertRaises(ValueError):
            close_meridians(y, z, seam, 1, weight * 0.8, **args)
        with self.assertRaises(ValueError):
            close_meridians(y, z, seam * 10, 1, weight, **args)

    def test_graduated_patch(self):
        from morpheion_agentkit.relief_field import fair

        rng = np.random.default_rng(10)
        xy = rng.normal(size=(126, 2))
        d = 2.7 * xy[:, 0] - 0.21 * xy[:, 1] + 0.15
        use = xy[:, 0] < 0.8
        q = fair(xy, d, use, np.ones(len(d)))
        np.testing.assert_allclose(q, d, atol=1.0e-6)
        self.assertTrue(np.array_equal(q[~use], d[~use]))

    def test_planning(self):
        from planning import plan

        for word in ("批量编辑产生网格", "有横竖纹", "棋盘纹", "笔刷痕迹", "笔刷拉伸的痕迹"):
            self.assertIn("格纹", plan(word)["建议"])
        for word in ("闭眼时内眼角折影", "眨眼中段", "张口", "展臂带动大腿", "动作误带"):
            self.assertIn("动作", plan(word)["建议"])
        self.assertIn("lid-view", plan("眨眼中段")["复查入口"])
        self.assertIn("lid-view", plan("眨眼中段漏光")["建议"])
        for word in ("眼窝侧视深度", "眼球外凸", "侧视图深度有问题", "口腔发黑"):
            self.assertIn("视窗", plan(word)["建议"])
        self.assertNotIn("格纹", plan("增加面颊网格密度")["建议"])
