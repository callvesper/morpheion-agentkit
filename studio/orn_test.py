"""Geometry, material frames, rigid motion, safety and native round-trip fixtures."""

import json
import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.core import check
from morpheion_agentkit.flow_grid import apply
from morpheion_agentkit.orn_bend import DepthMap
from morpheion_agentkit.orn_float import hull_gap, suspend
from morpheion_agentkit.orn_motion import animate, pendulum, protect
from morpheion_agentkit.orn_mount import Mounts, arrange, hinge, transform_item
from morpheion_agentkit.orn_path import along, trace
from morpheion_agentkit.orn_route import Passage, route
from morpheion_agentkit.orn_stack import stack
from morpheion_agentkit.ornament import Assembly, Part
from orn_cli import (
    bowed,
    chain,
    channel,
    command,
    example,
    floating,
    laminate,
    placements,
    radial,
    wrapping,
)


def collision():
    def p(k, x):
        return dict(名=k, 形="珠", 层=k, 中心=[x, 0, 0], 横轴=[3, 0, 0], 纵轴=[0, 3, 0])

    return dict(组名="中途碰撞", 零件=[p("左", 20.0), p("右", 21.0)]), dict(
        关节=[dict(名称="转", 支点=[0.0, 0.0, 0.0], 转轴=[0.0, 0.0, 1.0], 带动层=["右"])],
        帧=[dict(转=-40.0), dict(转=40.0)],
        隔离=[["左", "右"]],
    )


class Geometry(unittest.TestCase):
    def setUp(self):
        self.raw = example()[0]
        self.a = Assembly(self.raw)

    def test_whole(self):
        a = self.a
        stats = a.summary()
        self.assertEqual(len(a.parts), 14)
        self.assertEqual(stats["保护点数"], 8)
        faces, sizes, _, uv, slots = a.buffers()
        self.assertEqual(len(faces), len(uv))
        self.assertEqual(len(faces), int(sizes.sum()))
        self.assertEqual(len(slots), stats["面数"])
        self.assertTrue(np.all((uv >= 0.0) & (uv <= 1.0)))
        self.assertEqual(set(slots), set(range(len(a.slots))))

    def test_manifold(self):
        for piece in self.a.parts.values():
            faces = np.split(piece.index, np.cumsum(piece.sizes[:-1]))
            edges = [(int(a), int(b)) for q in faces for a, b in zip(q, np.roll(q, 1), strict=True)]
            self.assertEqual(set(edges), {(b, a) for a, b in edges})
            self.assertEqual(len(edges), len(set(edges)))
            euler = len(piece.points) - len(edges) // 2 + len(faces)
            self.assertEqual(euler, 0 if piece.kind == "环" else 2)
            tri = [[face[0], face[i], face[i + 1]] for face in faces for i in range(1, len(face) - 1)]
            self.assertGreater(np.linalg.det(piece.points[tri]).sum(), 0.0)

    def test_camber_and_taper(self):
        raw = deepcopy(self.raw["零件"][2])
        blade = Part(raw)
        axis = np.array(raw["路径"][0][:3])
        self.assertGreater(np.ptp(blade.points, axis=0)[0], 60.0)
        self.assertLess(blade.width, 1.001)
        self.assertEqual(blade.guide[0].tolist(), axis.tolist())
        control = blade.guide.copy()
        control[-1, 0] += 1.0
        updated = Part(blade.replace(control))
        self.assertEqual(updated.points.shape, blade.points.shape)
        np.testing.assert_array_equal(updated.guide, control)
        control[0, 0] += 0.5
        with self.assertRaisesRegex(ValueError, "保护点"):
            blade.replace(control)

    def test_fold_limit(self):
        q = dict(
            名="转角", 形="圆线", 路径=[[0.0, 0.0, 0.0, 4.0], [0.0, 0.0, 2.0, 4.0], [2.0, 0.0, 2.0, 4.0]]
        )
        with self.assertRaises(ValueError):
            Part(dict(q, 最小保宽比=1.0))
        self.assertLess(Part(dict(q, 最小保宽比=0.01)).width, 0.6)

    def test_limits(self):
        p = self.raw["零件"][0]
        for changes in (
            dict(环分=7),
            dict(管半径=13.0),
            dict(周分=0),
            dict(名称="重名"),
            dict(纵轴=p["横轴"]),
            dict(形="螺钉"),
            dict(材质=""),
            dict(保护点=4),
            dict(中心=[0, 0, float("nan")]),
        ):
            with self.assertRaises(ValueError):
                Part(dict(p, **changes))
        with self.assertRaises(ValueError):
            Assembly(dict(self.raw, 零件=[p, p]))
        with self.assertRaises(ValueError):
            Assembly(dict(self.raw, 零件=[]))

    def test_invalid_path(self):
        p = self.raw["零件"][2]
        for changes in (
            dict(路径=[[1] * 7] * 2),
            dict(路径=[[1] * 4] * 2),
            dict(正向=[0.0, 0.0, 0.0]),
            dict(分段=True),
            dict(路径=[[0, 1, 1, 1, 0, 0, 0], [0, 2, 2, 1, 1, 1, 11]]),
        ):
            with self.assertRaises(ValueError):
                Part(dict(p, **changes))

    def test_rigid_copy(self):
        m = hinge(np.array([2.0, 1.0, 7.0]), [0.34, 0.64, 0.2], 37.0)
        for t in self.a.parts.values():
            u = Part(transform_item(t.spec, m, 1.6))
            np.testing.assert_allclose(u.guide, apply(m, t.guide * 1.6), atol=1.0e-8)
            np.testing.assert_allclose(u.points, apply(m, t.points * 1.6), atol=1.0e-8)


class Anchors(unittest.TestCase):
    def setUp(self):
        self.spec = placements()
        s = self.spec["承载面"]
        self.p = np.array(s["点"])
        self.f = s["三角"]
        self.a = Mounts(self.p, self.f, self.spec["挂点"])

    def test_seating(self):
        output = arrange(self.spec)
        self.assertEqual(len(output["零件"]), 8)
        m = hinge(np.array([14.0, 3.0, 11.0]), [0.2, 1.0, 0.1], 46.0)
        for pose in self.a.at(apply(m, self.p)).values():
            np.testing.assert_allclose(pose, m, atol=1.0e-8)

    def test_rigidity_under_stretch(self):
        q = self.p.copy()
        q[1:3, 2] += 9.0
        chain = self.a.at(q)
        target = self.a.frames(q)
        for m, base, next_pose in zip(chain.values(), self.a.base, target, strict=True):
            np.testing.assert_allclose(m @ base, next_pose, atol=1.0e-8)
            np.testing.assert_allclose(np.linalg.det(m[:3, :3]), 1.0)

    def test_rejections(self):
        with self.assertRaises(ValueError):
            self.a.at(self.p[1:])
        with self.assertRaises(ValueError):
            self.a.at(self.p * 0.0)
        for edit in (dict(重心=[0.0, 0.0, 0.1]), dict(面=5), dict(比例=0.0), dict(重心=[1.0, 0.1, -0.1])):
            s = deepcopy(self.spec)
            s["挂点"][0].update(edit)
            with self.assertRaises(ValueError):
                arrange(s)
        s = deepcopy(self.spec)
        s["承载面"]["三角"][0][0] = -1
        with self.assertRaises(ValueError):
            arrange(s)


class Motion(unittest.TestCase):
    def setUp(self):
        data, self.spec = example()
        self.a = Assembly(data)

    def test_half_frame_fixture(self):
        data, run = collision()
        a = Assembly(data)
        p, stats = animate(a, run)
        fixed = a.spans["左"]
        moved = a.spans["右"]
        for pose in p:
            self.assertGreater(np.linalg.norm(pose[fixed].mean(0) - pose[moved].mean(0)), 6.0)
        self.assertEqual(stats["静止层"], ["左"])

    def test_layers(self):
        tracks = {}
        p, stats = animate(self.a, self.spec, tracks=tracks)
        np.testing.assert_allclose(p[0], p[-1], atol=1.0e-10)
        self.assertGreater(stats["峰移mm"], 45.0)
        self.assertGreater(stats["关节"]["悬"]["相对静止峰角度"], 0.5)
        self.assertLess(stats["支点峰差mm"], 1.0e-9)
        for part in self.a.parts.values():
            s = self.a.spans[part.name]
            d = np.linalg.norm(p[:, s, :] - p[:, s.start : s.start + 1, :], axis=2)
            self.assertLess(abs(d - d[0]).max(), 1.0e-9)
            if part.layer == "固定":
                self.assertEqual(float(abs(p[:, s] - p[0, s]).max()), 0.0)
        self.assertEqual(list(tracks), [q["名称"] for q in self.spec["关节"]])

    def test_swing(self):
        roots = np.tile(np.eye(4), (18, 1, 1))
        roots[3:8, 0, 3] = 80.0
        out, rec = pendulum(roots, [0.0, 0.0, 0.0], 54.0, angle=21.0, settle=3)
        self.assertLess(rec["相对静止峰角度"], 21.000001)
        self.assertGreater(rec["相对静止峰角度"], 20.0)
        np.testing.assert_allclose(out[-1], roots[-1])
        np.testing.assert_allclose(out[:, :3, 3], roots[:, :3, 3], atol=1.0e-9)
        hold, rec = pendulum(roots, [0.0, 0.0, 0.0], 54.0, angle=0.0)
        np.testing.assert_allclose(hold, roots)

    def test_invalid_movement(self):
        roots = np.tile(np.eye(4), (3, 1, 1))
        for m in (dict(angle=93.0), dict(substeps=0), dict(axis=[0.0, 0.0, 0.0]), dict(settle=4)):
            with self.assertRaises(ValueError):
                pendulum(roots, [0.0, 0.0, 0.0], 12.0, **m)
        roots[2, 0, 0] *= -1.0
        with self.assertRaises(ValueError):
            pendulum(roots, [0.0, 0.0, 0.0], 12.0)

    def test_hierarchy(self):
        for key, value in (("上级", "折"), ("带动层", ["东"]), ("转轴", [0.0, 0.0, 0.0]), ("摆长mm", 1.0)):
            v = deepcopy(self.spec)
            v["关节"][2][key] = value
            with self.assertRaises(ValueError):
                animate(self.a, v)
        v = deepcopy(self.spec)
        v["帧"][1]["东"] = 160.0
        with self.assertRaisesRegex(ValueError, "相邻帧"):
            animate(self.a, v)
        del v["帧"][1]["东"]
        with self.assertRaises(ValueError):
            animate(self.a, v)
        for val in ([["甲", "西"]], [["东", "西"], ["西", "东"]], [["固定", "固定"]], None):
            with self.assertRaises(ValueError):
                protect(self.a, val)

    def test_command(self):
        for args in ([], ["a", "--动态"], ["--示例", "--动态", "--排列"], ["-", "--动态", "-"]):
            with self.assertRaises(ValueError):
                command(args)
        a, _ = command(["--示例", "--动态"], True)
        self.assertEqual(len(a["零件"]), 14)
        b, _ = command([a["配方"], "--动态", a["动态文件"]])
        self.assertEqual(a["动态"], b["动态"])


class Floating(unittest.TestCase):
    def test_kinematics(self):
        roots = np.array(
            [hinge(np.array([2.0, 6.0, 0.0]), [0, 0, 1], a) for a in [0.0, 25.0, 55.0, 25.0, 0.0]]
        )
        roots[:, 1, 3] += [0.0, 30.0, 45.0, 2.0, 0.0]
        anchor, pivot = [5.0, 4.0, 3.0], [11.0, 2.0, -3.0]
        rigid, _ = suspend(roots, anchor, pivot)
        np.testing.assert_allclose(rigid, roots, atol=1e-10)
        straight, stats = suspend(roots, anchor, pivot, orbit=0.5, facing=0.0)
        self.assertLess(stats["悬距峰差mm"], 1e-8)
        self.assertGreater(stats["相对刚接峰移mm"], 2.0)
        np.testing.assert_allclose(straight[:, :3, :3], np.repeat(np.eye(3)[None], 5, axis=0))
        np.testing.assert_allclose(straight[0], straight[-1])

    def test_constraints(self):
        m = [np.eye(4), hinge(np.zeros(3), [0, 0, 1], 180.0)]
        for gain in [-0.1, True, 0.3, 1.5]:
            with self.assertRaises(ValueError):
                suspend(m, [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], orbit=gain)
        wrapped = [hinge(np.zeros(3), [0, 0, 1], a) for a in (176.0, -178.0)]
        with self.assertRaisesRegex(ValueError, "穿过半周"):
            suspend(wrapped, [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], orbit=0.15)
        for x in ([0.0, 0.0, 0.0], [1.0, 1.0]):
            with self.assertRaises(ValueError):
                suspend(m[:1], [0.0, 0.0, 0.0], x)
        raw, spec = floating()
        for rows in [[["内座", "悬晶", 0.0]], [["悬晶", "浮翎", 0.1]], [["悬晶", "内座", 8.0]], None]:
            with self.assertRaises(ValueError):
                animate(Assembly(raw), dict(spec, 留空=rows))

    def test_convex_gap(self):
        # Closest pair lies in the interior of both edges. Vertex samples overestimate it.
        a = np.array([[-5.0, 0.0, 0.0], [5.0, 0.0, 0.0]])
        b = np.array([[0.0, -10.0, 2.0], [0.0, 2.0, 2.0]])
        for v, w in [(a, b), (a[::-1], b), (b, a)]:
            lo, hi = hull_gap(v, w)
            self.assertAlmostEqual(lo, 2.0, places=6)
            self.assertAlmostEqual(hi, 2.0, places=6)
        lo, hi = hull_gap(a, b - [0.0, 0.0, 2.0])
        self.assertLess(hi, 1e-6)
        self.assertEqual(lo, 0.0)

    def test_hulls(self):
        sample = np.indices((2, 2, 2)).reshape(3, -1).T.astype(float)
        rng = np.random.default_rng(22)
        for move in rng.uniform(-4.0, 4.0, size=(40, 3)):
            exact = np.linalg.norm(np.maximum(0.0, abs(move) - 1.0))
            lower, upper = hull_gap(sample, sample + move)
            self.assertLessEqual(lower, exact + 1e-8)
            self.assertGreaterEqual(upper, exact - 1e-8)
            self.assertLess(upper - lower, 2e-5)

    def test_trace(self):
        p = chain()["引导"]
        edges = [[4, 3], [0, 1], [2, 1], [2, 3]]
        self.assertEqual(trace(p, edges), p)
        self.assertEqual(trace(p, edges, reverse=True), p[::-1])
        for other in [
            edges + [[1, 3]],
            edges + [[4, 0]],
            edges[1:] + [[0, 2]],
            [[0, 1], [2, 3], [3, 4], [2, 4]],
            [[2, 3], [3, 2]],
            [],
        ]:
            with self.assertRaises(ValueError):
                trace(p, other)

    def test_profile(self):
        raw = dict(
            组名="单线",
            引导=[[0.0, 0.0, 0.0], [2.0, 0.0, 58.0]],
            线形="翼片",
            半宽mm=6.0,
            半厚mm=1.6,
            扭角度=20.0,
        )
        group = Assembly(along(raw))
        part = group.parts["羽片"]
        self.assertEqual(len(part.guide), 7)
        self.assertGreater(part.spec["路径"][3][3], part.spec["路径"][-1][3] * 10)
        self.assertEqual(part.width, 1.0)
        with self.assertRaises(ValueError):
            along(dict(raw, 珠半径mm=0.5))

    def test_pearls(self):
        raw = chain()
        g = Assembly(along(raw))
        self.assertEqual(len(g.parts), 20)
        k = np.array([part.guide[0] for name, part in g.parts.items() if name != "芯线"])
        self.assertGreater(np.linalg.norm(np.diff(k, axis=0), axis=1).min(), raw["珠间距mm"] - 0.1)
        self.assertLess(len(Assembly(along(dict(raw, 端点含珠=False))).parts), len(g.parts))
        for a in [dict(珠间距mm=2.0), dict(珠半径mm=0.1), dict(珠间距mm=2000.0)]:
            with self.assertRaises(ValueError):
                along(dict(raw, **a))
        result, _ = command(["--示例", "--沿线"])
        self.assertEqual(command([result["沿线配方"]])[0]["配方"], result["配方"])

    def test_passage(self):
        raw = channel()
        wire, rec = route(raw)
        self.assertGreater(rec["余量下界mm"], 2.0)
        g = Assembly(wire)
        start = raw["原点"] + np.array(raw["起格"]) * raw["格距mm"]
        np.testing.assert_allclose(g.controls[0], start)
        for sphere in np.vstack(raw["球组"]):
            a, b = g.controls[:-1], g.controls[1:]
            k = np.sum((sphere[:3] - a) * (b - a), axis=1) / np.sum((b - a) ** 2, axis=1)
            closest = a + (b - a) * np.clip(k, 0, 1)[:, None]
            self.assertGreaterEqual(
                np.linalg.norm(closest - sphere[:3], axis=1).min() - sphere[3] + 1e-7, rec["净空下界mm"]
            )
        again, _ = command(["--示例", "--通道"])
        self.assertEqual(command([again["通道配方"]])[0]["配方"], again["配方"])

    def test_blocked(self):
        raw = channel()
        for row in [
            dict(格数=[200, 3, 2]),
            dict(起格=[-1, 0, 0]),
            dict(球组=[]),
            dict(球组=[[[0.0, 0.0, 0.0, 35.0]]]),
            dict(球组=[[[0.0, 0.0, 0.0, 26.0]]]),
            dict(终格=raw["起格"]),
        ]:
            with self.assertRaises(ValueError):
                route(dict(raw, **row))
        field = Passage([0.0, 0.0, 0.0], 3.0, [2, 2, 2], 10.0)
        field.spheres([[1.5, 1.5, 1.5, 1.2]], 0)
        with self.assertRaisesRegex(ValueError, "连续路径"):
            field.find([0, 0, 0], [1, 1, 1], 1.0)

    def test_replay(self):
        first, _ = command(["--示例", "--悬浮"])
        second, _ = command([first["配方"], "--动态", first["动态文件"]])
        self.assertEqual(first["动态"], second["动态"])
        self.assertGreater(first["动态"]["最小留空余量"]["余量mm"], 0.5)


class Lamination(unittest.TestCase):
    def test_follow(self):
        raw, run = wrapping()
        group = Assembly(raw)
        tracks = {}
        sequence, stats = animate(group, run, tracks=tracks)
        self.assertLess(stats["支点峰差mm"], 1e-9)
        self.assertGreater(stats["峰移mm"], 10.0)
        np.testing.assert_allclose(sequence[0], sequence[-1], atol=1e-9)
        for joint in run["关节"]:
            support = np.array(joint["三角轨"])
            direction = np.cross(support[:, 1] - support[:, 0], support[:, 2] - support[:, 0])
            direction /= np.linalg.norm(direction, axis=1)[:, None]
            expected = support.mean(1) + 1.9 * direction
            matrices = tracks[joint["名称"]]
            np.testing.assert_allclose(
                matrices[:, :3, :3] @ joint["支点"] + matrices[:, :3, 3], expected, atol=1e-9
            )

    def test_bad_face(self):
        raw, run = wrapping()
        group = Assembly(raw)
        for mode in range(5):
            bad = deepcopy(run)
            joint = bad["关节"][0]
            if mode == 0:
                joint["三角轨"].pop()
            if mode == 1:
                joint["三角轨"][9].reverse()
            if mode == 2:
                joint["三角轨"][9][2] = joint["三角轨"][9][0]
            if mode == 3:
                joint["支点"][0] += 2.0
            if mode == 4:
                joint["重心"] = [0.3, 0.5, 0.4]
            with self.assertRaises(ValueError):
                animate(group, bad)

    def test_orbit(self):
        data = radial()
        raw = arrange(data)
        self.assertEqual(len(raw["零件"]), 18)
        self.assertEqual(len(Assembly(raw).layers), 9)
        first = raw["零件"][0]["路径"][0][:3]
        params = data["环排"]
        for k in (
            dict(包含末端=True),
            dict(转轴=[0, 0, 0]),
            dict(数量=0),
            dict(数量=1.2),
            dict(起角度=float("inf")),
        ):
            with self.assertRaises(ValueError):
                arrange(dict(data, 环排=dict(params, **k)))
        arc = arrange(dict(data, 环排=dict(params, 总角度=180.0, 包含末端=True)))
        np.testing.assert_allclose(arc["零件"][-2]["路径"][0][:3], -np.asarray(first), atol=1e-8)

    def test_laminate(self):
        source = laminate()
        original = deepcopy(source)
        separated, report = stack(source)
        self.assertEqual(source, original)
        self.assertEqual(source["原组"]["零件"][1], separated["零件"][1])
        self.assertEqual(report["移动件数"], 2)
        self.assertEqual(report["移动mm"]["二"], 0.0)
        self.assertLess(report["投影峰差mm"], 1.0e-9)
        self.assertLess(report["投影格距mm"], 1.0)
        again, stats = stack(dict(source, 原组=separated))
        self.assertLess(stats["最大行程mm"], 1.0e-7)
        a = Assembly(separated)
        for i, j in (("一", "二"), ("二", "三")):
            self.assertGreaterEqual(hull_gap(a.parts[i].points, a.parts[j].points)[0], 0.79998)
        result, _ = command(["--示例", "--分层"])
        self.assertEqual(command([result["分层配方"]])[0]["配方"], result["配方"])

    def test_rejection(self):
        for params in [
            dict(行程mm=0.02),
            dict(锁定=["一", "三"]),
            dict(锁定=["四"]),
            dict(层序=["一", "一", "二"]),
            dict(法线=[0.0, 0.0, 1.0]),
            dict(原组=bowed()[0]),
        ]:
            with self.assertRaises(ValueError):
                stack(dict(laminate(), **params))

    def test_sparse(self):
        data = laminate()
        for row in data["原组"]["零件"][2]["路径"]:
            row[2] += 30.0
        raw, stats = stack(data)
        self.assertEqual(stats["移动件数"], 1)
        self.assertEqual(stats["移动mm"]["三"], 0.0)

    def test_bend(self):
        raw, run = bowed()
        leaf = raw["零件"][0]
        a = Part(leaf)
        plain = deepcopy(leaf)
        bend = DepthMap(plain.pop("弧面"))
        flat = Part(plain)
        np.testing.assert_allclose(flat.points[:, [0, 2]], a.points[:, [0, 2]], atol=1e-10)
        np.testing.assert_allclose(bend.project(a.points, inverse=True), flat.points, atol=1e-10)
        p = a.guide.copy()
        p[4] += np.array([0.8, -2.0, 0.3])
        proposal = a.replace(p)
        self.assertEqual(leaf["路径"][:4], proposal["路径"][:4])
        np.testing.assert_allclose(Part(proposal).guide, p, atol=1e-10)
        with self.assertRaisesRegex(ValueError, "保护点"):
            a.replace(p + 0.1)
        v = hinge(np.array([6.0, 21.0, -8.0]), [1.0, 1.0, 0.35], -47.0)
        remap = Part(transform_item(leaf, v, 1.45))
        np.testing.assert_allclose(remap.points, apply(v, a.points * 1.45), atol=1e-9)
        self.assertEqual(len(animate(Assembly(raw), run)[0]), 17)

    def test_bend_failure(self):
        shape = bowed()[0]["零件"][0]
        for change in [
            dict(厚比=-0.1),
            dict(纵站=[12.0, 1.0, 1.0]),
            dict(横轴=[0.0, 0.0, 1.0]),
            dict(原深度=[[12.0, -0.4]]),
            dict(目标深度=float("nan")),
        ]:
            with self.assertRaises(ValueError):
                Part(dict(shape, 弧面=dict(shape["弧面"], **change)))
        with self.assertRaisesRegex(ValueError, "超出弧面"):
            DepthMap(shape["弧面"]).project(np.array([[1e3, 1e3, 1e3]]))


class Patch(unittest.TestCase):
    def test_material_edges(self):
        from morpheion_agentkit.orn_patch import neighborhood

        p = np.array(
            [
                [0.0, 0.0, 0.0],
                [2.0, 0.0, 0.0],
                [0.0, 2.0, 0.0],
                [2.0, 2.0, 0.0],
                [1.0, 1.0, 0.0001],
                [1.0, 1.0, 5.0],
            ]
        )
        e = np.array([[0, 1], [1, 2], [2, 0], [1, 3], [2, 3], [4, 5]])
        ids, w = neighborhood(p, e, [0, 1, 2], 6.0)
        self.assertEqual(ids.tolist(), [0, 1, 2, 3])
        self.assertAlmostEqual(w.sum(), 1.0)
        for radius in [0.1, 2.0, -2.0, float("nan")]:
            with self.assertRaises(ValueError):
                neighborhood(p, e, [0, 1, 2], radius)
        with self.assertRaises(ValueError):
            neighborhood(p, e, [0, 1, 3], 6.0)
        with self.assertRaises(ValueError):
            neighborhood(p, e, [0, 1, 2], 6.0, cap=3)

    def test_rigid(self):
        from morpheion_agentkit.orn_patch import anchor, fit

        p = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [0.0, 4.0, 0.0], [1.0, 1.0, 0.0]])
        m = hinge([3.0, 2.0, 0.5], [0.5, 1.0, 0.2], 34.0)
        r, c, rec = fit([p, apply(m, p)], [1.0, 1.0, 0.3, 0.6])
        self.assertLess(rec["局部刚性拟合峰方均根mm"], 1e-10)
        self.assertTrue(np.allclose(anchor(r, c[0], c)[1], m, rtol=0, atol=1e-10))
        for a, b in (
            ([p, p], [1, 1, 0, 0]),
            ([p, p], [1, 1, -1, 1]),
            ([p, p * 0], [1] * 4),
            ([p, p * np.nan], [1] * 4),
            ([p, apply(hinge([0, 0, 0], [1, 0, 0], 94.0), p)], [1] * 4),
        ):
            with self.assertRaises(ValueError):
                fit(a, b)

    def test_wobble(self):
        from orn_cli import patched

        raw, motion = patched()
        g = Assembly(raw)
        tracks = {}
        seq, b = animate(g, motion, tracks=tracks)
        local = motion["关节"][0].pop("邻域")
        _, a = animate(g, motion)
        for r in [a, b]:
            self.assertLess(r["支点峰差mm"], 1e-9)
        face = b["关节"]["挂1"]
        self.assertGreater(face["参与点数"], 4)
        self.assertLess(face["最大单步转角度"], a["关节"]["挂1"]["最大单步转角度"] * 0.8)
        self.assertTrue(np.allclose(seq[0], seq[-1]))
        self.assertTrue(np.allclose(np.linalg.det(tracks["挂1"][:, :3, :3]), 1.0))
        from morpheion_agentkit.orn_patch import plate

        center = np.mean(np.array(local["邻域轨"])[:, :4, :], axis=1)
        self.assertTrue(np.allclose(center, plate(local["邻域轨"], 4).mean(1)))
        self.assertTrue(np.allclose(center, tracks["挂1"][:, :3, 3], atol=1e-10))

    def test_invalid(self):
        from orn_cli import patched

        raw, source = patched()
        g = Assembly(raw)
        for k in range(8):
            m = deepcopy(source)
            j = m["关节"][0]
            p = j["邻域"]
            if k == 0:
                p["邻域轨"][8][0][0] += 0.03
            elif k == 1:
                p["邻域轨"].pop()
            elif k == 2:
                p["权重"][6] = -1.0
            elif k == 3:
                p["面点数"] = 3
            elif k == 4:
                p["邻域轨"][7][0][2] = True
            elif k == 5:
                p["权重"].pop()
            elif k == 6:
                p["额外"] = 0.0
            else:
                j["支点"][1] += 0.01
            with self.assertRaises(ValueError):
                animate(g, m)


class Thread(unittest.TestCase):
    def test_strand(self):
        from morpheion_agentkit.orn_lace import groups
        from orn_cli import lace

        raw, run = lace()
        group = Assembly(raw)
        line = group.parts["柔线"]
        tracks = {}
        seq, res = animate(group, run, tracks=tracks)
        record = res["绑定"]["线"]
        for guide in (True, False):
            total = np.zeros(len(line.guide) if guide else len(line.points))
            for _, ids, w in groups(line, record, guide):
                total[ids] += w
            self.assertTrue(np.allclose(total, 1.0, rtol=0, atol=1e-9))
        self.assertTrue(np.allclose(seq[0], seq[-1], rtol=0, atol=1e-8))
        for k, origin in zip(record["骨列"], [0, line.rows // 2, -1], strict=True):
            delta = (
                seq[:, group.spans["柔线"]].reshape(len(seq), line.rows, line.cols, 3)[:, origin].mean(1)
            )
            bead = group.parts[k].guide[0]
            f = tracks[k]
            self.assertLess(abs(delta - (f[:, :3, :3] @ bead + f[:, :3, 3])).max(), 1e-5)

    def test_limits(self):
        from orn_cli import lace

        raw, source = lace()
        g = Assembly(raw)
        for k in range(8):
            m = deepcopy(source)
            r = m["柔链"]["线"]
            if k == 0:
                r["骨列"][1] = "无"
            elif k == 1:
                r["骨列"][0] = r["骨列"][1]
            elif k == 2:
                r["分段"][1] = 0.0
            elif k == 3:
                r["分段"][-1] = 0.9
            elif k == 4:
                r["分段"][1] = 0.9999999
            elif k == 5:
                m["柔链"]["左座"] = r
            elif k == 6:
                r["边长比"] = [0.0, 1.1]
            else:
                r["分段"][1] = True
            with self.assertRaises(ValueError):
                animate(g, m)

    def test_flexible_edges(self):
        from morpheion_agentkit.orn_lace import EdgeAudit
        from orn_cli import lace

        raw, run = lace()
        g = Assembly(raw)
        seq, res = animate(g, run)
        a = g.spans["柔线"].start
        j = g.spans["左座"].start
        edges = np.array([[a, a + g.parts["柔线"].cols], [j, j + 1]])
        audit = EdgeAudit(g, edges, res["绑定"])
        for s in seq:
            audit.add(s)
        self.assertLess(audit.rigid, 1e-8)
        with self.assertRaises(ValueError):
            q = seq[0].copy()
            q[j, 0] += 2.0
            audit.add(q)
        with self.assertRaises(ValueError):
            q = seq[0].copy()
            q[a, 1] += 20.0
            EdgeAudit(g, edges, res["绑定"]).add(q)
        with self.assertRaises(ValueError):
            EdgeAudit(g, np.array([[a, j]]), res["绑定"])


class Swing(unittest.TestCase):
    def test_fan(self):
        from morpheion_agentkit.orn_swing import free_angles, gaps
        from morpheion_agentkit.sweep import normalized

        rng = np.random.default_rng(932)
        theta = np.linspace(0.0, np.deg2rad(158.0), 205)
        for _ in range(45):
            d = normalized(rng.normal(size=3), "")
            v = normalized(np.cross(d, rng.normal(size=3)), "")
            c = rng.uniform(-16.0, 16.0, (10, 3))
            r = rng.uniform(0.3, 4.3, len(c))
            guess = free_angles(c, r, 12.0, d, v, theta)
            ref = [
                gaps(np.zeros(3), d * np.cos(t) + v * np.sin(t), 12.0, 0.0, np.column_stack((c, r))).min()
                > 0
                for t in theta
            ]
            self.assertTrue(np.array_equal(guess, ref))

    def test_cover(self):
        from morpheion_agentkit.orn_swing import balls

        q = np.array([[0.0, 0.0, 0.0], [8.0, 0.0, 0.0], [0.0, 10.0, 0.0]])
        b = balls(q, [[0, 1, 2]], radius=1.0)
        self.assertTrue(0 < len(b) < 140 and b[:, 3].max() < 1.000001)
        sample = np.random.default_rng(3).dirichlet([1.0, 1.0, 1.0], size=500) @ q
        d = np.linalg.norm(sample[:, None, :] - b[None, :, :3], axis=-1) - b[:, 3]
        self.assertTrue(np.all(d.min(1) <= 0.0))
        self.assertFalse(len(balls(q, [[0, 1, 2]], radius=0.02, near=([0, 0, 12], 1.0))))
        with self.assertRaises(ValueError):
            balls(q, [[0, 1, 2]], radius=0.5, budget=10)

    def test_reuse(self):
        from orn_cli import avoidance

        raw, run = avoidance()
        g = Assembly(raw)
        seq, rec = animate(g, run)
        report = rec["关节"]["垂摆"]["避让"]
        self.assertGreater(report["改动帧数"], report["避让前不足帧数"])
        self.assertLess(report["最大单步摆角度"], 9.001)
        self.assertGreater(report["间距最小"]["余距mm"], 1.2499)
        self.assertLess(report["支点峰差mm"], 1.0e-8)
        self.assertTrue(np.allclose(seq[0], seq[-1], rtol=0.0, atol=1.0e-8))
        rows = run["关节"][0]["避让"]["球轨"]
        for a in rows:
            a[0][1] = 30.0
        clean, _ = animate(g, run)
        del run["关节"][0]["避让"]
        old, _ = animate(g, run)
        self.assertTrue(np.array_equal(clean, old))

    def test_impossible(self):
        from orn_cli import avoidance

        raw, run = avoidance()
        group = Assembly(raw)
        for k in range(10):
            m = deepcopy(run)
            rec = m["关节"][0]["避让"]
            if k == 0:
                rec["方向"] = [0.0, 0.0, 1.0]
            elif k == 1:
                rec["半径mm"] = 0.5
            elif k == 2:
                rec["包络长mm"] = 18.0
            elif k == 3:
                rec["单步转角度"] = 0.01
            elif k == 4:
                rec["球轨"][11][0][:3] = [0.0, 0.0, 34.0]
            elif k == 5:
                rec["球轨"][0][0][0] = 0.0
            elif k == 6:
                rec["球轨"][3].clear()
            elif k == 7:
                rec["球轨"][3][0][3] = -1.0
            elif k == 8:
                rec["球轨"][-1][0][0] = 0.0
            else:
                rec["最大偏转度"] = 4.0
            with self.assertRaises(ValueError):
                animate(group, m)

    def test_native_float(self):
        roots = np.repeat(np.eye(4)[None], 12, axis=0)
        roots[:, 2, 2] += 0.00000037
        pivot = np.array([0.0, 123.0, 1500.0])
        ref = roots.copy()
        live, info = pendulum(roots, pivot.tolist(), 188.0, settle=3)
        self.assertGreater(info["旋转校正峰差"], 0.0)
        self.assertLess(info["杆长峰差mm"], 1.0e-8)
        self.assertTrue(np.array_equal(roots, ref))
        self.assertTrue(np.allclose(live[:, :3, :3] @ pivot + live[:, :3, 3], ref[:, :3, :3] @ pivot))
        roots[4, 0, 0] = 0.99
        with self.assertRaises(ValueError):
            pendulum(roots, pivot.tolist(), 188.0)


class Branch(unittest.TestCase):
    def test_follow(self):
        from morpheion_agentkit.orn_branch_plan import example as source
        from morpheion_agentkit.orn_branch_plan import parse

        group, mats, cfg, report = parse(source())
        self.assertEqual(len(mats), 25)
        self.assertEqual(set(group.layers), {"座", "提灯"})
        self.assertLess(report["支点峰差mm"], 1.0e-5)
        self.assertAlmostEqual(report["相对静止峰角度"], 26.0)

    def test_bad_source(self):
        from morpheion_agentkit.orn_branch_plan import example as source
        from morpheion_agentkit.orn_branch_plan import parse

        for k, x in [
            ("帧率", 0),
            ("转轴", [0.0, 0.0, 0.0]),
            ("角度", [0.0, 180.0]),
            ("角度", [0.0, float("inf")]),
            ("角度", [1.0, True]),
        ]:
            rec = source()
            rec["原骨"][k] = x
            with self.assertRaises(ValueError):
                parse(rec)

    def test_bad_settings(self):
        from morpheion_agentkit.orn_branch_plan import example as source
        from morpheion_agentkit.orn_branch_plan import parse

        for k, x in [
            ("摆长mm", -4),
            ("摆动层", "无"),
            ("收尾帧", 25),
            ("保速", 1.01),
            ("支点mm", [1.0, 2.0]),
            ("限摆度", 88.0),
        ]:
            rec = source()
            rec["随动"][k] = x
            with self.assertRaises(ValueError):
                parse(rec)

    def test_bad_links(self):
        from morpheion_agentkit.orn_branch_plan import example as source
        from morpheion_agentkit.orn_branch_plan import parse

        for x in [["灯芯", "灯芯", 0.0], ["灯芯", "空位", 0.0], ["灯芯", "光环", -0.2], ["灯芯"]]:
            rec = source()
            rec["连接"] = [x]
            with self.assertRaises(ValueError):
                parse(rec)


def missing_half():
    from orn_cli import avoidance

    raw, run = avoidance()
    for i, t in enumerate(run["关节"][0]["避让"]["球轨"]):
        t.append([12.0 if i else -12.0, 0.0, 19.0, 2.0])
    return raw, run


def run():
    tests = unittest.TestSuite(
        unittest.defaultTestLoader.loadTestsFromTestCase(t)
        for t in (Geometry, Anchors, Motion, Floating, Lamination, Patch, Thread, Swing, Branch)
    )
    result = unittest.TextTestRunner(verbosity=0).run(tests)
    check(result.wasSuccessful(), "饰组自测未通过")
    return dict(饰组自测项=result.testsRun)


def verify():
    from tree_test import verify as verify_trees

    sample_branch, _ = command(["--示例", "--随骨摆", "--工程"])
    again, _ = command([sample_branch["配方"], "--随骨摆", "--工程"])
    seat = sample_branch["冷开"]
    check(
        again["复用"]
        and again["冷开"] == seat
        and seat["核对时刻数"] == 97
        and seat["连接检查数"] == 2
        and seat["子摆曲线"] == 4
        and seat["独立整帧峰差mm"] < 0.0001
        and seat["原骨联动峰差mm"] < 0.0001
        and seat["峰时刻与独立及随骨误差mm"][0] == 11.5
        and seat["峰时刻与独立及随骨误差mm"][1] > 0.55
        and len(seat["拦截"]) == 3,
        "不能区分原骨和独立轨迹的帧间误差",
    )
    controlled, _ = command(["--示例", "--摆避", "--工程"])
    swing = controlled["冷开"]
    check(
        swing["刚性与隔离采样数"] == 97
        and swing["摆件最小余量"]["余量mm"] > 0.3
        and swing["连接数"] == 2
        and controlled["动态"]["关节"]["垂摆"]["避让"]["避让前不足帧数"] > 0,
        "摆杆避让异常",
    )
    raw, bad = missing_half()
    try:
        command([json.dumps(raw), "--动态", json.dumps(bad), "--工程"])
    except ValueError as e:
        check("1.5 帧" in str(e) and "障碍球" in str(e), "障碍球半帧反例未定位 " + str(e))
    else:
        raise ValueError("没有识别穿过摆杆的障碍球")
    wire_flex, _ = command(["--示例", "--柔链", "--工程"])
    actual = wire_flex["冷开"]
    lo, hi = actual["柔链边长比"]["线"]
    check(
        actual["骨数"] == 3
        and actual["连接数"] == 3
        and len(actual["内部采样帧"]) == 49
        and 0.79 < lo < 0.95
        and 1.05 < hi < 1.23
        and actual["刚性边长峰差mm"] < 1e-4,
        "柔链与刚件读回有误",
    )
    patch, _ = command(["--示例", "--随片", "--工程"])
    replay, _ = command([patch["配方"], "--动态", patch["动态文件"], "--工程"])
    check(
        replay["复用"]
        and replay["冷开"] == patch["冷开"]
        and patch["冷开"]["刚性与隔离采样数"] == 49
        and patch["动态"]["关节"]["挂1"]["参与点数"] > 4,
        "邻域复验不同",
    )
    moving, _ = command(["--示例", "--随面", "--工程"])
    check(
        moving["冷开"]["骨数"] == 4
        and moving["冷开"]["刚性与隔离采样数"] == 49
        and moving["动态"]["支点峰差mm"] < 1e-8,
        "挂面动作不同",
    )
    orbit, _ = command(["--示例", "--环排", "--工程"])
    check(orbit["零件数"] == 18, "环排件数不同")
    curved, _ = command(["--示例", "--弧面", "--工程"])
    piled, _ = command(["--示例", "--分层", "--工程"])
    check(
        curved["冷开"]["刚性与隔离采样数"] == 33
        and curved["冷开"]["隔离层相穿对"] == 0
        and piled["分层记录"]["移动件数"] == 2
        and piled["分层记录"]["投影峰差mm"] < 1e-8,
        "叠层或弧面试片失败",
    )
    pair, _ = command(["--示例", "--动态", "--工程"])
    replay, _ = command([pair["配方"], "--动态", pair["动态文件"], "--工程"])
    laid, _ = command(["--示例", "--排列", "--工程"])
    free, _ = command(["--示例", "--悬浮", "--工程"])
    wire, _ = command(["--示例", "--通道", "--工程"])
    check(
        free["冷开"]["最小留空余量"]["余量mm"] > 0.79
        and free["冷开"]["刚性与隔离采样数"] == 81
        and wire["通道"]["余量下界mm"] >= 2.0,
        "浮座或通道未保留所需空隙",
    )
    strand, _ = command(["--示例", "--沿线", "--工程"])
    check(strand["零件数"] == 20, "沿线布珠数不同")
    sample = pair["冷开"]
    check(
        replay["复用"]
        and sample == replay["冷开"]
        and sample["连接数"] == 13
        and sample["连接峰距mm"] == 0.0
        and sample["骨数"] == 4
        and sample["原生曲线"] == 16
        and sample["刚性与隔离采样数"] == 97
        and laid["零件数"] == 8,
        "试件不一致",
    )
    a, run = collision()
    try:
        command([json.dumps(a), "--动态", json.dumps(run), "--工程"])
    except ValueError as e:
        check("1.5 帧" in str(e) and "隔离层" in str(e), "没有定位到预期半帧 " + str(e))
    else:
        raise ValueError("没有拦截半帧穿插")
    return dict(
        复用一致=True,
        碰撞树=verify_trees(),
        原骨挂座=seat,
        弧面=curved["冷开"],
        环排=orbit["冷开"],
        随面=moving["冷开"],
        随片=patch["冷开"],
        柔链=actual,
        让摆=swing,
        球障半帧拦截=1.5,
        邻域=patch["动态"]["关节"]["挂1"],
        分层=piled["分层记录"],
        珠链=strand["冷开"],
        悬浮试架=free["冷开"],
        通道=wire["通道"],
        双扇试架=sample,
        动态=pair["动态"],
        曲面排列=laid["冷开"],
        半帧拦截=1.5,
        工程=pair["工程"],
    )


def desktop():
    from adaptive_desktop import run as start

    return start(
        review=(
            "饰组",
            example()[0],
            ("引导", "修形", "回位", "收展", "排列", "沿线", "珠链", "挂座", "子摆"),
        )
    )
