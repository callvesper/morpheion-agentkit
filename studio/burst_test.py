"""Pure checks of time mapping, scene signatures and resume guards. No image synthesis."""

from morpheion_core import json_io as json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import burst_archive as ar
import burst_cli as cli
import burst_movie as movie
from morpheion_core import burst as api
from morpheion_core import photo_recipe as camera
from storage import digest


class TestBurst(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.doc = api.recipe(cli.example())
        self.stage = camera.recipe(camera.example())
        self.val = api.parameters(self.doc, self.stage, [1, 9], 24, 1.0)
        self.rows = list(api.schedule(self.doc))
        self.meta = dict(
            类型="连拍/1",
            来源="f" * 64,
            连拍=self.doc,
            摄影=self.stage,
            时间=dict(范围=[1, 9], 源帧率=24, 基准=1.0),
            条件=self.val,
            设备=["a" * 64, "b" * 64],
            求值器="样例",
        )
        self.stream = dict(
            codec_name="h264",
            codec_type="video",
            pix_fmt="yuv420p",
            width=1080,
            height=580,
            time_base="1/96",
            avg_frame_rate="48/1",
            start_pts=0,
            nb_frames="17",
            duration_ts=34,
        )
        self.pts = [dict(pts=2 * i) for i in range(17)]

    def test_half(self):
        self.assertEqual([sum(r["时刻"]) for r in self.rows], [1 + i / 2 for i in range(17)])
        self.assertEqual([r["镜次"] for r in self.rows], [0] * 8 + [1] * 9)
        self.assertEqual(self.val["帧率"], [48, 1])
        self.assertEqual(self.val["机灯序号"], [[0, 0], [1, 1]])

    def test_fraction(self):
        actual = api.parameters(self.doc, self.stage, [1, 9], 30, 1.00100004673)
        self.assertEqual(actual["帧率"], [60000, 1001])

    def test_negative(self):
        doc = api.recipe(dict(self.doc, 时段=[-1, 1, 4], 机灯=[[-1, "斜面", "夜色逆光"]], 标记=[]))
        rows = list(api.schedule(doc))
        self.assertEqual(rows[3]["时刻"], [-1, 0.75])
        self.assertEqual(rows[4]["时刻"], [0, 0])
        self.assertEqual(rows[-1]["时刻"], [1, 0])

    def test_interval(self):
        for raw in (
            [1, 1, 1],
            [0, 1, 3],
            [2, 1, 2],
            [1.0, 2, 1],
            [True, 2, 1],
            [1, 50, False],
            [0, 1000000, 1],
            None,
        ):
            with self.subTest(raw=raw):
                self.assertRaises(ValueError, api.interval, raw)

    def test_bad_columns(self):
        for row in (
            dict(覆写=True),
            dict(对象=[]),
            dict(对象=["物体", "物体"]),
            dict(名称=""),
            dict(名称="断行\n"),
        ):
            self.assertRaises(ValueError, api.recipe, dict(self.doc, **row))

    def test_cut(self):
        a, b = self.doc["机灯"]
        for rows in ([b], [a, a], [[True, "正", "侧"]], [a, [10, *b[1:]]], [], None):
            self.assertRaises(ValueError, api.recipe, dict(self.doc, 机灯=rows))

    def test_markers(self):
        for marks in (
            [[3.75, "跳"]],
            [[3, "甲"], [2, "乙"]],
            [[1, "甲"], [1, "乙"]],
            [[True, "乙"]],
            [[99, "丢"]],
        ):
            self.assertRaises(ValueError, api.recipe, dict(self.doc, 标记=marks))

    def test_probes(self):
        pt = self.doc["观察点"][0]
        for probes in (
            [pt, pt],
            [pt, ["其他", *pt[1:]]],
            [[pt[0], "虚构", 1]],
            [[*pt[:2], True]],
            [[*pt[:2], -1]],
        ):
            self.assertRaises(ValueError, api.recipe, dict(self.doc, 观察点=probes))

    def test_motion(self):
        samples = [[[i * 0.5, 0, 0], [0, (i * 0.5) ** 2, 0], [0, 0, 0]] for i in range(len(self.rows))]
        a, b, c = api.motion(self.doc, samples)
        self.assertEqual(a["每帧峰移mm"], 1)
        self.assertEqual(a["二阶峰差mm"], 0)
        self.assertEqual(b["二阶峰差mm"], 2)
        self.assertEqual(c["首尾差mm"], 0)
        self.assertRaises(ValueError, api.motion, self.doc, samples[:-1])
        samples[-1][1][2] = float("inf")
        self.assertRaises(ValueError, api.motion, self.doc, samples)

    def test_bounds(self):
        for span in ([2, 9], [1, 8], [0.0, 9.0]):
            self.assertRaises(ValueError, api.parameters, self.doc, self.stage, span, 24, 1.0)

    def test_sizes(self):
        for bad in ([960, 540], [1081, 580]):
            d = deepcopy(self.stage)
            d["机位"][1]["尺寸"] = bad
            self.assertRaises(ValueError, api.parameters, self.doc, d, [1, 9], 24, 1)
        d = deepcopy(self.stage)
        for v in d["机位"]:
            v["尺寸"] = [1081, 580]
        self.assertRaises(ValueError, api.parameters, self.doc, d, [1, 9], 24, 1)

    def test_missing_shot(self):
        for k in [1, 2]:
            d = deepcopy(self.doc)
            d["机灯"][0][k] = "不存在"
            self.assertRaises(ValueError, api.parameters, d, self.stage, [1, 9], 24, 1)

    def test_order(self):
        q, token, n = ar.open_job(self.root, self.meta, True)
        self.assertEqual(n, 0)
        self.assertEqual(token, digest(self.meta))
        self.assertEqual(ar.open_job(self.root, self.meta, True), (q, token, n))
        self.assertRaises(ValueError, ar.open_job, self.root)
        self.assertRaises(ValueError, ar.open_job, self.root, dict(self.meta, 来源="0" * 64), True)
        self.assertRaises(ValueError, ar.open_job, self.root, dict(self.meta, 求值器="不同"), True)

    def test_order_change(self):
        ar.open_job(self.root, self.meta, True)
        path = self.root / ar.ORDER
        spec = ar.read(path)
        spec["内容"]["连拍"]["名称"] = "手改"
        path.write_text(json.dumps(spec))
        self.assertRaises(ValueError, ar.open_job, self.root, self.meta, True)

    def test_existing(self):
        old = self.root / "别的材料"
        old.write_text("保留")
        self.assertRaises(ValueError, ar.open_job, self.root, self.meta, True)
        self.assertEqual(old.read_text(), "保留")
        self.assertFalse((self.root / ar.ORDER).exists())

    def test_missing_frame(self):
        ar.open_job(self.root, self.meta, True)
        (self.root / ar.FRAMES / "000002").mkdir()
        self.assertRaises(ValueError, ar.open_job, self.root, self.meta, True)

    def test_symlinks(self):
        (self.root / ar.ORDER).symlink_to(self.root / "未知")
        self.assertRaises(ValueError, ar.open_job, self.root, self.meta, True)
        self.assertFalse((self.root / "未知").exists())

    def test_lock(self):
        with ar.lock(self.root):
            with self.assertRaises(ValueError):
                with ar.lock(self.root):
                    self.fail("目录占用时被再次写入")

    def test_clock(self):
        self.assertAlmostEqual(movie.timing([self.stream], self.pts, self.val), 17 / 48)
        self.assertRaises(ValueError, movie.timing, [self.stream], self.pts[:-1], self.val)
        self.pts[-1]["pts"] -= 1
        self.assertRaises(ValueError, movie.timing, [self.stream], self.pts, self.val)

    def test_track(self):
        self.assertRaises(
            ValueError, movie.timing, [self.stream, dict(codec_type="audio")], self.pts, self.val
        )
        for diff in (
            dict(codec_name="vp9"),
            dict(average="无", avg_frame_rate="24/1"),
            dict(start_pts=2),
            dict(width=990),
            dict(duration_ts=33),
            dict(pix_fmt="gray"),
            dict(nb_frames="18"),
        ):
            self.assertRaises(ValueError, movie.timing, [dict(self.stream, **diff)], self.pts, self.val)

    def test_traces(self):
        data = [[[x / 2, 0, (x / 2) ** 2]] for x in range(11)]
        line = movie.traces(data, 2)[0]
        self.assertEqual(line[1], [[i, 2.0] for i in range(1, 10)])
        data = [[[int(i == 647), 0, 0]] for i in range(9999)]
        speed, change = movie.traces(data, 4)[0]
        self.assertLessEqual(len(speed), 512)
        self.assertIn([647, 32.0], change)
        self.assertEqual(movie.traces([[], []], 1), [])

    def test_safe_page(self):
        d = deepcopy(self.meta)
        d["连拍"]["名称"] = "</script><p>&"
        page = movie.render(d, dict(实拍=dict(self.val, 观察=[], 来源="c" * 64), sha256="e" * 64)).decode()
        self.assertNotIn("</script><p>&", page)
        self.assertNotIn("@@DATA@@", page)
        self.assertIn("\\u003c/script", page)
        self.assertNotIn("https://", page)

    def test_invalid_command(self):
        for args in (
            [],
            ["--示例", "--出图", "--明细"],
            ["--核对"],
            ["foo", "{}", "--输出", "new", "--覆盖"],
            ["foo", "{}", "--输出", "new", "--限张", "0.5"],
        ):
            self.assertRaises(ValueError, cli.command, args)


def run():
    x = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(TestBurst)
    )
    if not x.wasSuccessful():
        raise ValueError("连拍测试失败")
    return dict(连拍自测=x.testsRun)
