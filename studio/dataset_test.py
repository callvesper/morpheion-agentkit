"""Calibration, eligibility and reproducibility checks for the sampling CLI."""

import copy
import hashlib
from morpheion_core import json_io as json
import os
import struct
import subprocess
from runtime_paths import command as cli_command
import tempfile
import unittest
import zlib
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from dataset_cli import VERSION, collect, command, example, template
from dataset_measure import measure, profile
from dataset_mesh import inspect, load, pmx
from figure_io import read, save
from storage import ROOT, sha


def prism():
    v = np.array([[x, y, z] for z in (0.0, 4.0) for x, y in ((-2, -1), (2, -1), (2, 1), (-2, 1))])
    f = np.array(
        [[i, (i + 1) % 4, i + 4] for i in range(4)]
        + [[(i + 1) % 4, (i + 1) % 4 + 4, i + 4] for i in range(4)]
    )
    return v, f


def fixture():
    # Two equally named materials split a rectangular sleeve. Bind axes are X,Z,Y.
    def pack(fmt, *items):
        return struct.pack("<" + fmt, *items)

    def string(s):
        data = s.encode("utf8")
        return pack("i", len(data)) + data

    v, f = prism()
    raw = pack("4sf9B", b"PMX ", 2.1, 8, 1, 0, 1, 1, 1, 1, 1, 1) + string("") * 4 + pack("i", len(v))
    for i, (x, y, z) in enumerate(v):
        mode = i % 5
        weights = [
            b"\x00",
            pack("bbf", 0, 1, 0.5),
            pack("4b4f", 0, 1, -1, -1, 0.5, 0.5, 0, 0),
            pack("bbf", 0, 1, 0.5) + bytes(36),
            pack("4b4f", 0, 1, -1, -1, 0.5, 0.5, 0, 0),
        ][mode]
        raw += pack("3f", x, z, y) + bytes(20) + bytes([mode]) + weights + bytes(4)
    raw += pack("i", f.size) + bytes(f.astype("uint8").ravel()) + pack("ii", 0, 2)
    for opacity in (0.0, 0.75):
        raw += (
            string("同名")
            + string("")
            + bytes(12)
            + pack("f", opacity)
            + bytes(49)
            + pack("bbBBB", -1, -1, 0, 1, 0)
            + string("")
            + pack("i", 12)
        )
    raw += pack("i", 2)
    for i, name in enumerate(("底", "顶")):
        raw += string(name) + string("") + pack("3fbiH", 0, 4 * i, 0, i - 1, 0, 0) + bytes(12)
    return raw + bytes(20)


def png(color):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes([0, *color])))
        + chunk(b"IEND", b"")
    )


class Data(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.job = self.root / "job.json"
        self.labels = self.root / "ratings.json"
        self.out = self.root / "run"

    def cli(self, *args, code=0):
        p = subprocess.run(
            [*cli_command(ROOT), "dataset", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            env=dict(os.environ, MORPHEION_AGENTKIT_LOG="0"),
        )
        self.assertEqual(p.returncode, code, p.stdout[-900:] + p.stderr[-300:])
        return json.loads(p.stdout)

    def test_geometry(self):
        v, f = prism()
        plan = {
            "主类": "形体",
            "部位": "试片",
            "原点": "底",
            "标尺": ["底", "顶"],
            "横轴": ["a", "b"],
            "纵轴": ["底", "顶"],
            "站高": [0.15, 0.5, 0.9],
            "截面": "闭环",
            "表面": "试片",
            "距离": {"宽": ["a", "b"]},
            "夹角": {"角": ["a", "b", "c"]},
            "弦高": {"高": ["a", "顶", "b", "Z"]},
        }
        row = {
            "标点": {
                "底": {"骨": "底"},
                "顶": {"骨": 1},
                "a": {"点号": 0},
                "b": {"点号": 1},
                "c": {"点号": 2},
            },
            "材质": [0, 1],
        }
        data = pmx(fixture())
        self.assertEqual(len(data), 4)
        self.assertEqual(pmx(fixture(), with_alpha=True)[-1], [0.0, 0.75])
        ids, weights, parents = pmx(fixture(), with_rig=True, with_alpha=True)[-1]
        np.testing.assert_array_equal(parents, [-1, 0])
        np.testing.assert_array_equal(ids[0], [0, -1, -1, -1])
        np.testing.assert_array_equal(weights[0], [1, 0, 0, 0])
        for i in range(1, 5):
            np.testing.assert_array_equal(ids[i], [0, 1, -1, -1])
            np.testing.assert_array_equal(weights[i], [0.5, 0.5, 0, 0])
        result = measure(row, plan, data)
        feats = result["特征"]
        for k, y in {
            "距离/宽": 1,
            "弦高/高": 1,
            "夹角/角": 90,
            "截面/001/围": 3,
            "截面/001/面积": 0.5,
            "截面/001/90/宽": 0.5,
            "截面/001/0/宽": 1,
        }.items():
            self.assertAlmostEqual(feats[k], y)
        self.assertEqual(result["缺测站数"], 0)

        # Uniform scale, rotation and translation must not change the features.
        def transform(a):
            return (np.asarray(a) @ np.array([[0, 1, 0], [0, 0, 1], [1, 0, 0]])) * 9 + [23, -7, 1]

        other = measure(row, plan, (transform(v), f, data[2], [(b, transform(p)) for b, p in data[3]]))
        self.assertEqual(feats, other["特征"])
        open_row = measure(dict(row, 材质=[0]), plan, data)
        self.assertEqual(open_row["缺测站数"], 3)
        self.assertIsNone(open_row["特征"]["截面/001/围"])
        self.assertRaises(ValueError, measure, dict(row, 材质=[0, 0]), plan, data)
        with self.assertRaisesRegex(ValueError, "骨名"):
            measure(row, plan, (*data[:3], [*data[3], data[3][0]]))

    def test_bad_sections(self):
        v, f = prism()
        feats = {}
        lines = profile(
            np.vstack([v, v * [0.7, 0.7, 1]]),
            np.vstack([f, f + 8]),
            {"截面": "闭环", "站高": [1, 8]},
            feats,
        )
        self.assertEqual([x["状态"] for x in lines], ["多分量", "缺测"])
        self.assertTrue(all(x is None for x in feats.values()))
        dup = profile(v, np.vstack([f, f]), {"截面": "闭环", "站高": [1, 2]}, {})
        self.assertEqual(dup[0]["状态"], "重复边")
        shell = {}
        profile(v, f, {"截面": "外廓", "站高": [1, 2]}, shell)
        self.assertNotIn("截面/000/围", shell)

    def test_archive(self):
        path = self.root / "assets.zip"
        with ZipFile(path, "w") as z:
            z.writestr("a.pmx", b"wrong")
            z.writestr("文件/b.pmx", fixture())
        self.assertEqual(self.cli("inspect", path)["成员"], ["a.pmx", "文件/b.pmx"])
        data = self.cli("inspect", path, "文件/b.pmx")
        self.assertEqual([m["编号"] for m in data["材质"]], [0, 1])
        self.assertEqual(data["模型摘要"], hashlib.sha256(fixture()).hexdigest())
        self.assertEqual(data["文件摘要"], sha(path))
        self.assertRaises(ValueError, load, path, "other.pmx")
        self.assertRaises(ValueError, pmx, fixture()[:60])
        self.assertRaises(ValueError, load, path, "a.pmx")
        (self.root / "b.pmx").write_bytes(fixture())
        self.assertEqual(inspect(self.root / "b.pmx")["骨"], data["骨"])
        doc = template("body")
        row = doc["样本"][0]
        (self.root / "proof").write_text("Synthetic test.")
        row.update(
            角色="shape",
            版本="original",
            姿势="bind",
            来源="generated",
            文件=path.name,
            文件摘要=sha(path),
            成员=data["成员"],
            模型摘要=data["模型摘要"],
            材质=[0, 1],
            标点={
                "髋中心": {"骨": 0},
                "肩中心": {"骨": 1},
                "右髋": {"点号": 0},
                "左髋": {"点号": 1},
                "右肩": {"点号": 4},
                "左肩": {"点号": 5},
            },
        )
        row["许可"].update(本地研究="明确允许", 凭证="proof", 凭证摘要=sha(self.root / "proof"))
        save(self.job, doc)
        self.assertEqual(self.cli("collect", self.job, self.out)["已测"], 1)
        self.assertFalse((self.out / "review.html").exists())

    def test_templates(self):
        for name in ("whole", "body", "face", "joint", "garment"):
            doc = template(name)
            doc["样本"][0]["文件"] = "does-not-exist"
            save(self.job, doc)
            self.assertEqual(collect(self.job)[-1]["已测"], 0)

    def test_register_and_revoke(self):
        d = self.root / "r1"
        d.mkdir()
        example(d)
        job = read(d / "job.json")
        for i, spec in enumerate(job["样本"]):
            save(d / (str(i) + ".json"), spec)
            job["样本"][i] = f"r1/{i}.json"
        save(self.job, job)
        _, rows, pairs, summary = collect(self.job)
        self.assertEqual(summary["可配对样本"], 6)
        self.assertEqual(rows["s0-0"]["关联组"], rows["s0-1"]["关联组"])
        job["样本"].reverse()
        save(self.job, job)
        self.assertEqual(pairs["p0"]["对照摘要"], collect(self.job)[2]["p0"]["对照摘要"])
        row = read(d / "0.json")
        row["许可"]["训练"] = "明确禁止"
        save(d / "0.json", row)
        _, _, pairs, summary = collect(self.job)
        self.assertEqual(summary["可盲评"], 2)
        self.assertIn("训练未获准", pairs["p0"]["排除"])

    def test_blender_snapshot(self):
        for args in [
            ("preview", "--fit", "--example", "pad"),
            ("body", "--capture", "job.json", "snap"),
        ]:
            save(self.job, {"装配": "pad/pad.blend", "名称": "patch", "网格": "Pad", "帧": 1})
            s = subprocess.run(
                [*cli_command(ROOT), *args],
                cwd=self.root,
                capture_output=True,
                env=dict(os.environ, MORPHEION_AGENTKIT_LOG="0"),
            )
            self.assertEqual(s.returncode, 0, s.stdout[-500:])
        path = self.root / "snap/faces.npz"
        info, data = load(path)
        self.assertEqual(info["模型摘要"], read(self.root / "snap/sample.json")["数据摘要"])
        points = {"基": {"坐标": [0, 0, 0]}, "右": {"坐标": [24, 0, 0]}, "上": {"坐标": [0, 24, 0]}}
        plan = {
            "主类": "形体",
            "部位": "试片",
            "表面": "试片",
            "原点": "基",
            "标尺": ["基", "右"],
            "横轴": ["基", "右"],
            "纵轴": ["基", "上"],
            "站高": [-0.3, 0.3],
            "截面": "外廓",
        }
        result = measure({"材质": [0], "标点": points}, plan, data)
        self.assertAlmostEqual(result["特征"]["截面/001/0/宽"], 2, places=6)
        self.assertEqual(result["选中面数"], 512)

    def test_browser_export(self):
        self.cli("example", "demo")
        job = self.root / "demo/job.json"
        summary = self.cli("collect", job, self.out)
        self.assertEqual((summary["已测"], summary["可盲评"], summary["候选独立组"]), (8, 3, 3))
        page = (self.out / "review.html").read_text()
        self.assertNotIn("s0-1", page)
        pairs = [json.loads(line) for line in (self.out / "pairs.jsonl").read_text().splitlines()]
        self.assertNotIn("对照摘要", pairs[-1])
        labels = {
            "格式": VERSION,
            "来源": "人工",
            "评价者": "test",
            "选择": [
                dict(编号=p["编号"], 对照摘要=p["对照摘要"], 选择=c)
                for p, c in zip(pairs[:3], ["A", "相当", "看不清"])
            ],
        }
        save(self.labels, labels)
        dest = self.root / "train"
        stats = self.cli("export", job, self.labels, dest)
        self.assertEqual(stats["偏好对"], dict(train=1, valid=0, test=0))
        self.assertEqual(stats["未决胜负"], 2)
        self.assertFalse((dest / "train.jsonl").exists())
        out = read(dest / "demo-train.jsonl")
        self.assertEqual(out["A胜"], 1)
        self.assertNotIn("角色", out)
        self.assertFalse((dest / "observations.jsonl").exists())
        self.cli("collect", job, self.out, code=1)
        for key, value in [("来源", "自动"), ("选择", labels["选择"] * 2)]:
            save(self.labels, {**labels, key: value})
            with self.assertRaises(ValueError):
                command(["export", str(job), str(self.labels), str(self.root / "bad")])
            self.assertFalse((self.root / "bad").exists())
        save(self.labels, labels)
        changed = read(job)
        changed["对照"][0]["问题"] = "改变问题"
        save(job, changed)
        self.cli("export", job, self.labels, "bad", code=1)
        self.assertFalse((self.root / "bad").exists())

    def test_integrity(self):
        example(self.root)
        original = read(self.job)
        for field in ("角色", "文件摘要", "模型摘要", "姿势"):
            job = copy.deepcopy(original)
            row = job["样本"][0]
            row[field] = job["样本"][2]["角色"] if field == "角色" else "changed"
            save(self.job, job)
            with self.assertRaises(ValueError):
                collect(self.job)
        job = copy.deepcopy(original)
        for k in ("文件", "文件摘要", "模型摘要"):
            job["样本"][2][k] = job["样本"][0][k]
        save(self.job, job)
        with self.assertRaisesRegex(ValueError, "泄漏"):
            collect(self.job)
        save(self.job, original)
        (self.root / "demo.txt").write_text("changed")
        with self.assertRaisesRegex(ValueError, "凭证"):
            collect(self.job)

    def test_images(self):
        example(self.root)
        spec = read(self.job)
        for i in range(2):
            row = spec["样本"][i]
            row["视图"] = {"条件": "fixed", "图片": {"正": f"{i}f.png", "侧": f"{i}s.png"}}
            for j, k in enumerate(("f", "s")):
                (self.root / f"{i}{k}.png").write_bytes(png([90 * i, 90 * j, 20]))
        save(self.job, spec)
        before = collect(self.job)[2]["p0"]
        self.assertEqual(before["证据类型"], "同机位图")
        (self.root / "0s.png").write_bytes(png([1, 2, 3]))
        after = collect(self.job)[2]["p0"]
        self.assertNotEqual(before["对照摘要"], after["对照摘要"])
        spec["样本"][1]["视图"]["条件"] = "different"
        save(self.job, spec)
        with self.assertRaisesRegex(ValueError, "拍摄条件"):
            collect(self.job)
        (self.root / "0s.png").write_bytes(png([1, 2, 3])[:-4])
        with self.assertRaisesRegex(ValueError, "PNG"):
            collect(self.job)
