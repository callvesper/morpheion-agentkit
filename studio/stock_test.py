"""A capped, asymmetric tool handle with an open removable grip."""

import copy
import unittest

import numpy as np

from morpheion_agentkit.cage import Cage, direct
from morpheion_agentkit.core import check
from morpheion_agentkit.function_mesh import load, unpack
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.stock import (
    Port,
    decode,
    encode,
    flip,
    pack,
    preview,
    split_concave,
    unpack_library,
)


def example(n=16, mirrored=False, shuffle=False):
    c = Cage("柄")
    rings = []
    t = np.arange(n) * 2 * np.pi / n
    for i in range(14):
        r = 7.0 + 2.4 * np.sin(0.22 * i) + 0.4 * np.sin(3.0 * t)
        z = 24.0 - 4.0 * i
        rings.append(
            c.add(np.column_stack([r * np.cos(t) + 0.014 * i**2, 0.8 * r * np.sin(t), np.full(n, z)]))
        )
    c.label("柄身")
    c.cap(rings[0])
    for j in range(1, len(rings)):
        if j == 4:
            c.label("握把")
        c.bridge(rings[j - 1], rings[j])
    c.label("尾端")
    c.cap(rings[-1])
    part, _ = c.recipe()
    mesh = load(part["形体"]["函数面"])[0]
    p, f, uv = mesh["v"], mesh["faces"], mesh["uv"]
    if mirrored:
        p[:, 0] *= -1
        f, uv = flip(f, uv)
    if shuffle:
        ids = np.random.default_rng(15).permutation(len(p))
        p = p[np.argsort(ids)]
        f = [ids[q].tolist() for q in f]
    part["形体"] = dict(函数面=direct(p, f, uv=uv))
    doc = dict(部件=[part])
    return doc, dict(
        来源=stamp(doc),
        部件="柄",
        面组=["握把", "尾端"],
        定位=dict(类别="其他", 名称="软握把", 侧别="右" if mirrored else "左"),
    )


class Checks(unittest.TestCase):
    def setUp(self):
        self.d, self.r = example()
        self.slot = Port(self.d, self.r)
        self.part = self.slot.part

    def test_roundtrip(self):
        x, record = self.slot.apply(self.part)
        self.assertEqual(x, self.d)
        self.assertEqual(record["移动点数"], 0)
        self.assertEqual(len(self.part["接口"]), 16)

    def test_permuted_mirror(self):
        for n in (7, 16, 27):
            d, r = example(n, True, True)
            source = Port(*example(n))
            q, record = Port(d, r).apply(source.part)
            self.assertGreater(record["重排点数"], n)
            self.assertEqual(d, q)

    def test_oblique(self):
        d, r = example(19, True, True)
        r["定位"].update(横向=[-0.3, 0.8, 0.4], 上向=[1.0, 1.0, -0.3], 原点mm=[31.0, -22.0, 10.0])
        source = Port(*example(19))
        slot = Port(d, r)
        restored, report = slot.apply(source.part)
        self.assertEqual(restored, d)
        self.assertGreater(report["对齐转角度"], 45.0)
        self.assertLess(report["过渡前接口峰差mm"], 1.0e-10)
        self.assertRaises(ValueError, slot.apply, source.part, dict(对齐接口=False))

    def test_adjust(self):
        q, row = self.slot.apply(self.part, dict(比例=[1.0, 1.0, 1.025], 过渡圈=4))
        selected = self.slot.ids
        ids = np.setdiff1d(selected, selected[self.part["接口"]])
        _, p, f, u = unpack(q["部件"][0]["形体"]["函数面"], corners=True)
        self.assertTrue(np.array_equal(self.slot.f, f) and np.array_equal(self.slot.uv, u))
        self.assertEqual(row["移动点数"], len(ids))
        self.assertEqual(row["接口峰移mm"], 0)
        self.assertTrue(
            np.array_equal(
                self.slot.p[np.setdiff1d(np.arange(len(p)), ids)], p[np.setdiff1d(np.arange(len(p)), ids)]
            )
        )
        self.assertEqual(self.r["来源"], stamp(self.d))

    def test_inversion(self):
        self.assertRaises(ValueError, self.slot.apply, self.part, dict(过渡圈=1, 偏移mm=[0, 0, 9]))

    def test_opening(self):
        self.assertRaises(ValueError, Port, self.d, dict(self.r, 面组=["握把"]))
        self.assertRaises(ValueError, Port, self.d, dict(self.r, 面组=["不存在"]))
        self.assertRaises(ValueError, Port, self.d, dict(self.r, 定位=dict(self.r["定位"], 上向=[1, 0, 0])))

    def test_input(self):
        self.assertRaises(ValueError, Port, self.d, dict(self.r, 来源="0" * 64))
        other = copy.deepcopy(self.part)
        other["接口"].reverse()
        self.assertRaises(ValueError, decode, other)
        other["摘要"] = stamp({k: v for k, v in other.items() if k != "摘要"})
        self.assertRaises(ValueError, decode, other)

    def test_wrong_mesh(self):
        self.assertRaises(ValueError, self.slot.apply, Port(*example(13)).part)
        m = self.slot.mesh
        broken = encode("手", "手", self.part["来源"], m["v"], m["faces"], self.part["面组"])
        self.assertRaises(ValueError, self.slot.apply, broken)

    def test_controls(self):
        for bad in (
            {"比例": [1.0, 1.0, True]},
            {"比例": [1.6, 1, 1]},
            {"过渡圈": 0},
            {"起点": -1},
            {"限移mm": 0.001, "偏移mm": [0, 0, 1]},
        ):
            self.assertRaises(ValueError, self.slot.apply, self.part, bad)

    def test_uv(self):
        a = self.slot.mesh
        d = preview(self.part, "右")
        b = load(d["部件"][0]["形体"]["函数面"])[0]
        f, uv = flip(b["faces"], b["uv"])
        self.assertEqual(f, a["faces"])
        self.assertTrue(np.array_equal(a["uv"], uv))
        self.assertTrue(np.array_equal(a["v"], b["v"] * [-1, 1, 1]))

    def test_pack(self):
        a = self.part
        b = Port(*example(n=11, mirrored=True)).part
        both = pack([a, b])
        self.assertEqual(unpack_library(a), [a])
        self.assertEqual(unpack_library(both), [a, b])
        for bad in ([], [a, a], [b, dict(a, 摘要=stamp({}))]):
            self.assertRaises(ValueError, pack, bad)
        for bad in (dict(both, 候选=[b, a]), dict(both, 候选库版本=True), dict(both, 文件="test")):
            self.assertRaises(ValueError, unpack_library, bad)

    def test_simple_split(self):
        p = np.array([[0.0, 0.0, 0.0], [3.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 3.0, 0.0], [-3.0, 2.0, 0.0]])
        f = [[0, 3, 4], [0, 1, 2, 3]]
        uv = np.arange(14, dtype=np.float32).reshape(-1, 2) / 14.0
        chosen = []

        def actual(i):
            chosen.append(i)
            return [[0, 1, 2], [0, 2, 3]]

        faces, corners, changed = split_concave(p, f, uv, actual)
        self.assertEqual((changed, chosen), ([1], [1]))
        self.assertEqual(faces, [[0, 3, 4], [0, 1, 2], [0, 2, 3]])
        self.assertTrue(np.array_equal(corners, uv[[0, 1, 2, 3, 4, 5, 3, 5, 6]]))
        self.assertEqual(f[1], [0, 1, 2, 3])
        orig = encode("其他", "薄片", stamp(f), p, f, [[0, 2, "面"]], uv)
        self.assertRaises(ValueError, decode, orig)
        ready = encode("其他", "薄片", stamp(f), p, faces, [[0, 3, "面"]], corners)
        mesh = decode(ready)
        self.assertTrue(np.array_equal(mesh["v"], p))
        self.assertTrue(np.array_equal(mesh["uv"], corners))
        self.assertEqual(orig["接口"], ready["接口"])
        self.assertEqual(len(ready["接口"]), 5)
        self.assertEqual(split_concave(p, faces, None, actual), (faces, None, []))

    def test_diagonal(self):
        # Rotate the same concave face to exercise the other diagonal.
        p = np.array([[0.0, 0.0, 0.0], [3.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 3.0, 0.0]])
        f = [[1, 2, 3, 0]]
        tri = [[1, 2, 3], [1, 3, 0]]
        out, uv, bad = split_concave(p, f, None, lambda i: tri)
        self.assertEqual(out, [[2, 3, 0], [2, 0, 1]])
        self.assertEqual(bad, [0])
        self.assertIsNone(uv)
        for wrong in (
            [],
            [[0, 1, 2], [0, 2, 3]],
            [[1, 3, 0], [1, 3, 0]],
            [[1, 2, 3], [1, 0, 3]],
            [[0, 1, 4], [0, 2, 3]],
            [[1, 2, 2], [1, 3, 0]],
            [[0.0, 1.0, 2.0], [0.0, 2.0, 3.0]],
        ):
            self.assertRaises(ValueError, split_concave, p, f, None, lambda i: wrong)
        self.assertRaises(ValueError, split_concave, p, f, p[:3, :2], lambda i: tri)
        self.assertRaises(ValueError, split_concave, p, [[0, 3, 1, 1]], None, lambda i: tri)

    def test_split_keeps_valid_mesh(self):
        a = self.slot.mesh
        rows, uv, changes = split_concave(
            a["v"], a["faces"], a["uv"], lambda _: self.fail("有效四边形不应取对角线")
        )
        self.assertEqual(changes, [])
        self.assertIs(rows, a["faces"])
        self.assertIs(uv, a["uv"])
        p = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 2.0, 0.0], [0.0, 2.0, 0.0]])
        for f in ([[0, 2, 1, 3]], [[0, 3, 1, 2]]):
            self.assertRaises(ValueError, split_concave, p, f, None, lambda i: [[0, 1, 2], [0, 2, 3]])


def run():
    result = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    )
    check(result.wasSuccessful(), "通用件自测失败")
    return dict(通用件测试=result.testsRun)


def verify(quiet=True):
    from bound_test import verify as verify_bound
    from station import read_recipe
    from stock_cli import run as command

    r, rc = command(["--示例", "--回装"], quiet, False)
    check(not rc and r["回位"] and r["试装"]["接口峰移mm"] == 0 and r["试装"]["移动点数"] > 0, "试装失败")
    results = [r]
    for args in (
        ["提取", r["原配方"], r["选区"]],
        ["预览", r["候选"], "--镜像"],
        ["试装", r["原配方"], r["选区"], r["候选"]],
        ["试装", r["原配方"], r["选区"], r["候选"], r["微调"]],
    ):
        row, rc = command([*args, "--回装"], quiet, True)
        check(
            not rc and row["回位"] and row["进程"] == r["进程"] and not row["已开档"],
            "通用件复验时场景变化",
        )
        results.append(row)
    check(
        results[-1]["配方"] == r["配方"]
        and results[-2]["配方"] == r["原配方"]
        and results[1]["候选"] == r["候选"],
        "套回或重放失败",
    )
    check(read_recipe(r["原配方"]) == example()[0], "输入改变")
    from loft_payload import publish

    second = Port(*example(n=9, mirrored=True)).part
    library, rc = command(["建库", r["候选"], str(publish(second))], quiet, True)
    check(
        not rc and library["候选数"] == 2 and library["原件未改"] and library["整库重读稳定"],
        "整库生成失败",
    )
    check(unpack_library(read_recipe(library["整库"])) == [read_recipe(r["候选"]), second], "整库候选不符")
    return dict(
        进程=r["进程"],
        已开档=0,
        回位=True,
        回装次数=len(results),
        绑定件峰差mm=verify_bound(),
        候选库=library,
        原件还原=True,
        重放一致=True,
        候选=r["候选"],
        试装=r["试装"],
    )


def desktop():
    from adaptive_desktop import run as start

    d, r = example()
    return start(
        review=("通用件", dict(配方=d, 选区=r, 候选=Port(d, r).part), ("选面", "候选", "试装", "镜像"))
    )
