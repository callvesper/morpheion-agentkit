"""Proof of identity, rollback and separation of the two return error budgets."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from morpheion_agentkit.packet import unpack, surface_id
from morpheion_agentkit.review_data import seal, checked, back_layer, ranked, tickets
from morpheion_agentkit.retopology import Draft
from morpheion_agentkit.loft import build
from morpheion_agentkit.series import Stack
from topology_accept import example
from topology_cli import command
from review_cli import recall, save, address


def returned(point=515, anchor=222, dist=0.028):
    src, name, ops, pens, prog = example("迁移")
    d = Draft(src, name).run(ops, pens, prog)
    raw = deepcopy(d.after)
    shape = raw["部件"][0]["形体"]
    pen = Stack(build(shape)[0]).stroke(dict(半径=4, 控点=[dict(定位=point, 法向=dist)], 保护=[anchor]))
    shape["修形"] = [pen["pen"]]
    trace = {}
    _, r = d.back(raw, trace=trace)
    mesh = build(shape)[0]
    rec = dict(
        版本=1,
        类型="回传",
        部件=name,
        拓扑码="T" + "0" * 20,
        指纹=dict(密网带笔=surface_id(mesh["v"], mesh["f"])),
        点组=ranked(trace, 0.001),
        峰差mm=r["重投影峰差mm"],
        限差mm=0.001,
    )
    return mesh, rec, trace


class Back(unittest.TestCase):
    def test_full_errors(self):
        mesh, rec, trace = returned()
        state = back_layer(checked(seal(rec)), mesh)
        np.testing.assert_allclose(
            np.linalg.norm(trace["residual"], axis=1), trace["gap"], atol=1e-14, rtol=0
        )
        self.assertEqual(state["peak"], 606)
        self.assertEqual(len(state["ids"]["回传超差"]), 35)
        self.assertEqual(state["ids"]["回传保护"].tolist(), [222])
        self.assertEqual(state["ids"]["保护失准"].tolist(), [])
        projected = tickets(rec["点组"], "密网带笔", rec["指纹"]["密网带笔"])
        for obj in projected:
            self.assertEqual(unpack(obj, 1, mesh["v"], mesh["f"])["点号"], rec["点组"][obj["类型"]])

    def test_pin_tighter_than_return(self):
        mesh, rec, _ = returned(220, 518, 0.001)
        v = back_layer(checked(seal(rec)), mesh)
        self.assertLess(v["gap"], v["tol"])
        self.assertEqual(v["ids"]["回传超差"].tolist(), [])
        self.assertEqual(v["ids"]["保护失准"].tolist(), [518])

    def test_stale(self):
        mesh, rec, _ = returned()
        for field in ("v", "f"):
            stale = dict(mesh)
            stale[field] = stale[field][::-1]
            with self.assertRaisesRegex(ValueError, "过期"):
                back_layer(rec, stale)
        bad = seal(rec)
        bad["限差mm"] = 1.0
        with self.assertRaisesRegex(ValueError, "校验"):
            checked(bad)
        for item in [dict(回传保护=[-1]), dict(保护失准=[81]), dict(回传峰点=[1, 2]), dict(回传超差=[])]:
            with self.assertRaises(ValueError):
                back_layer(dict(rec, 点组=dict(rec["点组"], **item)), mesh)

    def test_address(self):
        _, rec, _ = returned()
        with tempfile.TemporaryDirectory() as tmp, patch("review_cli.CACHE", Path(tmp)):
            code, path = save(rec)
            self.assertEqual(recall(code), rec)
            self.assertEqual((code, path), save(rec))
            Path(path).write_text("{}")
            with self.assertRaises(ValueError):
                recall(code)
            with self.assertRaises(ValueError):
                save(rec)
            for key in ("../demo", "Babc", "B" + "f" * 21, "X" + "c" * 20):
                with self.assertRaises(ValueError):
                    address(key)

    def test_inputs(self):
        for args in (
            ["--示例", "迁移", "--定位"],
            ["--撤笔"],
            ["--取笔", "../b"],
            ["--取笔", "b", "--回装"],
            ["--回传", "x", "y", "--定位", "--定位"],
        ):
            with self.assertRaises(ValueError):
                command(args)

    def test_paging(self):
        m = np.arange(4200).reshape(-1, 3)
        f = np.array([[0, 1, 2]])
        rec = tickets({"回传超差": list(range(1200))}, "密网带笔", surface_id(m, f))[0]
        self.assertEqual(unpack(rec, 1, m, f)["省略"], 176)
        self.assertEqual(len(rec["点号"]), 1024)


class Peak(unittest.TestCase):
    @staticmethod
    def sample():
        from morpheion_agentkit.peak import pack
        from morpheion_agentkit.review_data import edge_stamp

        v = np.array([[0.0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]])
        f = np.array([[0, 1, 2], [0, 2, 3]])
        edges = np.array([[0, 1], [1, 2], [2, 3], [3, 0]])
        other = np.vstack((edges, [0, 2]))
        face = surface_id(v, f)
        lines = [pack(v), pack(edges, True)]
        values = np.column_stack([v, np.arange(len(v))])
        doc = dict(
            版本=1,
            类型="峰值",
            拓扑码="T" + "a" * 20,
            部件="板",
            项目="法向",
            档位="中间",
            指纹=dict(密网=face, 原网=face),
            连边摘要=dict(原网=edge_stamp(edges), 密网=edge_stamp(other)),
            峰位mm=v[3].tolist(),
            半径mm=2,
            原网点=3,
            密网点=3,
            原线=lines,
            新线=[pack(v), pack(other, True)],
            标量={k: pack(values) for k in ("法向", "形差", "映射")},
            窗内峰值=dict(法向=3, 形差=3, 映射=3),
        )
        return doc, dict(v=v, f=f, e=edges), other

    def test_mesh_binding(self):
        from morpheion_agentkit.peak import layer

        doc, m, other = self.sample()
        self.assertEqual(layer(doc, dict(m, e=m["e"][::-1, ::-1]))["side"], "原网")
        self.assertEqual(layer(doc, dict(m, e=other))["side"], "密网")
        for changed in (dict(e=other[1:]), dict(v=m["v"] + 1e-9), dict(f=m["f"][::-1])):
            with self.assertRaisesRegex(ValueError, "过期"):
                layer(doc, dict(m, **changed))
        with tempfile.TemporaryDirectory() as tmp, patch("review_cli.CACHE", Path(tmp)):
            key, path = save(doc)
            self.assertTrue(key.startswith("P"))
            self.assertEqual(recall(key), doc)
            Path(path).write_text(Path(path).read_text().replace("中间", "末档"))
            with self.assertRaisesRegex(ValueError, "校验"):
                recall(key)

    def test_bounded_decode(self):
        import base64, zlib
        from morpheion_agentkit.peak import pack, unpack, MAX_ITEMS

        for n in (0, 1, 97):
            q = np.arange(3 * n).reshape(n, 3)
            for index in (True, False):
                np.testing.assert_array_equal(unpack(pack(q, index), 3, index), q)
        with self.assertRaises(ValueError):
            pack(np.zeros((MAX_ITEMS + 1, 3)))

        def compress(data):
            return base64.b64encode(zlib.compress(data)).decode()

        for block in (
            [1, compress(b"x" * 25)],
            [1, compress(b"x" * 23)],
            [1, "!"],
            [False, compress(b"")],
            [1, compress(b"x" * 24) + compress(b"x")],
            [1, compress(b"x" * 100000)],
            pack(np.array([[np.inf, 1, 2]])),
            [MAX_ITEMS + 1, ""],
        ):
            with self.assertRaises(ValueError):
                unpack(block, 3)

    def test_malformed(self):
        from morpheion_agentkit.peak import layer, pack

        doc, mesh, _ = self.sample()
        for item in (
            dict(原线=[doc["原线"][0], pack(np.array([[0, 4]]), True)]),
            dict(原网点=7),
            dict(窗内峰值=dict(法向=0)),
            dict(半径mm=0),
            dict(档位="\x00"),
        ):
            with self.assertRaises(ValueError):
                layer(dict(doc, **item), mesh)

    def test_material_neighborhood(self):
        from morpheion_agentkit.peak import neighborhood, unpack

        _, m, _ = self.sample()
        vertices = np.vstack([m["v"], m["v"] + [0, 0, 0.001]])
        e = np.vstack([m["e"], m["e"] + 4])
        for k in (0, 4):
            used, lines = neighborhood(vertices, e, vertices[0], 2, k)
            np.testing.assert_array_equal(np.flatnonzero(used), np.arange(4) + k)
            np.testing.assert_array_equal(unpack(lines[0], 3), vertices[k : k + 4])
        with self.assertRaisesRegex(ValueError, "半径"):
            neighborhood(vertices, e, vertices[0], 0.01, 0)
        with self.assertRaisesRegex(ValueError, "半径"):
            neighborhood(vertices, e, vertices[0], 1.1, 6)

    def test_cli(self):
        from review_cli import command as review

        with patch("topology_cli.command") as host:
            for args in (
                ["--示例", "迁移", "--视角", "1", "2"],
                ["--示例", "迁移", "--峰值", "未知"],
                ["--示例", "--峰值", "全部", "--桌面"],
                ["T", "--档", ""],
                ["P", "--扫段", "3"],
                ["B", "--档", "全开"],
                ["T", "--半径", "nan"],
                ["T", "--扫段", "1"],
                ["T", "--桌面", "--视角", "90", "91"],
                ["T", "--档", "静止", "--档", "中间"],
            ):
                with self.assertRaises(ValueError):
                    review(args)
            host.assert_not_called()

    def test_planner(self):
        from planning import plan

        self.assertIn("测站", plan("拓扑后窗口裁切")["建议"])
        self.assertIn("峰值 形差", plan("查形差峰值")["建议"])
        self.assertIn("--定位", plan("密网回传")["回传入口"])
        self.assertIn("P码", plan("迁移复查")["复查入口"])

    def test_peak_edge_and_point(self):
        from morpheion_agentkit.packet import ticket, pose_tickets

        _, m, _ = self.sample()
        v, f = m["v"], m["f"]
        stamp = surface_id(v, f)
        old = dict(
            部件="弧片",
            静止指纹=dict(弧片=stamp),
            误带=[],
            分档=[],
            扫段=dict(折角差度=dict(峰边点号=[2, 3], 姿势=dict(名称="中间"))),
        )
        edge = pose_tickets(old)[0]
        point = ticket("动作峰点", "映射", stamp, [3])
        self.assertEqual(edge, ticket("动作峰边", "中间 · 弧片", stamp, [2, 3]))
        for expected in (edge, point):
            self.assertEqual(unpack(expected, 1, v, f), expected)


class SolidReadback(unittest.TestCase):
    def test_anti_aliasing_must_settle(self):
        from hashlib import sha256
        from viewport_delta import ROI, verify_sample

        image = np.arange(24, dtype=np.uint8)
        sample, earlier = sha256(image).hexdigest(), sha256(image + 1).hexdigest()
        data = dict(区域=list(ROI), 抗锯齿="8", 照明="paint.sl", 逐次摘要=[earlier] + [sample] * 3)
        self.assertEqual(verify_sample(dict(灰模取样=data), image), 4)
        for change in (
            dict(区域=[0, 0, 100, 100]),
            dict(抗锯齿="FXAA"),
            dict(照明="不同"),
            dict(逐次摘要=[sample] * 2),
            dict(逐次摘要=[sample, earlier, sample, sample]),
            dict(逐次摘要=[earlier] * 3),
        ):
            with self.assertRaisesRegex(ValueError, "连续三次"):
                verify_sample(dict(灰模取样=dict(data, **change)), image)

    def test_unstable_viewport_has_no_result(self):
        from viewport_delta import capture, MAX_READS

        values = iter(np.array([i % 2], np.uint8) for i in range(MAX_READS))
        with patch("viewport_delta.pixels", side_effect=values) as read:
            with self.assertRaisesRegex(ValueError, "未稳定"):
                list(capture(lambda _: None, Path("."), "原网", "8", "paint.sl"))
            self.assertEqual(read.call_count, MAX_READS)
