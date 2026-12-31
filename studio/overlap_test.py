"""Regression tests for intent, ambiguous measurements and strict intersection ownership."""

from copy import deepcopy
from morpheion_core import json_io as json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from morpheion_core.continuity import intersection_segment
from overlap_guard import Regions, strict_contacts
from overlap_audit import audit, command
from overlap_motion import transition, trace
from overlap_study import sample


def read(path):
    return json.loads(path.read_text())


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.p = np.array(
            [
                [-4.0, -2.0, 1.0],
                [4.0, -2.0, 1.0],
                [0.0, 3.0, 1.0],
                [0.0, -1.0, 0.0],
                [0.0, -1.0, 3.0],
                [0.0, 3.0, 1.5],
            ]
        )
        self.tri = np.arange(6).reshape(2, 3)
        self.data = dict(allow=np.ones(6, bool), front=np.arange(6) == 0)
        self.regions = dict(搭盖区="allow", 外露区="front", 折线mm=0.0)

    def count(self, box=None, spec=None, front=False):
        selected = (spec or self.regions).copy()
        if not front:
            selected.pop("外露区")
        g = Regions(selected, self.data, self.p, self.tri, "搭盖" if front else "待判断")
        return g.inspect(self.p, 10.0, box)["面对"]

    def test_boundaries(self):
        self.assertEqual(self.count()["褶内"], 1)
        self.assertEqual(
            self.count([-1.1, 0.25, 0.0, 2.0])["禁穿"], 1
        )  # midpoint fits, one endpoint does not
        self.assertEqual(self.count(spec=dict(self.regions, 折线mm=1.0))["禁穿"], 1)
        self.data["allow"][2] = False
        self.assertEqual(self.count()["禁穿"], 1)
        self.data["allow"][2] = True
        self.data["lock"] = np.arange(6) == 2
        self.assertEqual(self.count(spec=dict(self.regions, 禁穿区="lock"))["禁穿"], 1)

    def test_exposure_priority(self):
        z = Regions(self.regions, self.data, self.p, self.tri, "待判断")
        self.assertEqual(z.inspect(self.p, 10.0, None)["面对"]["外露"], 1)
        self.assertRaises(ValueError, Regions, self.regions, self.data, self.p, self.tri, "搭盖")
        with self.assertRaises(ValueError):
            Regions(dict(self.regions, 搭盖区="other"), self.data, self.p, self.tri, "搭盖")

    def test_shared_corner(self):
        p = np.array(
            [[0.0, 0.0, 0.0], [2.0, 1.0, 0.0], [2.0, -1.0, 0.0], [2.0, 0.0, 1.0], [2.0, 0.0, -1.0]]
        )
        tri = np.array([[0, 1, 2], [0, 3, 4]])
        self.assertEqual(len(list(strict_contacts(p, tri))), 1)
        p[3:, 0] *= -1.0
        self.assertEqual(len(list(strict_contacts(p, tri))), 0)

    def test_against_all_pairs(self):
        rng = np.random.default_rng(2607)
        p = rng.normal(size=(24, 3))
        f = np.array([rng.choice(len(p), 3, replace=False) for _ in range(49)])
        expect = {
            (i, j)
            for i in range(len(f))
            for j in range(i + 1, len(f))
            if intersection_segment(p[f[i]], p[f[j]]) is not None
        }
        actual = [(i, j) for i, j, _ in strict_contacts(p, f)]
        self.assertEqual(len(actual), len(expect))
        self.assertEqual(set(actual), expect)


class AuditTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        sample(self.root)
        self.cfg = read(self.root / "audit.json")

    def test_good_and_different_meshes(self):
        result = command([self.root / "audit.json", self.root / "plates"], True)
        report, code = result
        self.assertEqual(code, 0)
        self.assertTrue(report["通过"])
        self.assertIn("剖面", (self.root / "plates/index.html").read_text())
        self.assertRaises(ValueError, command, [self.root / "audit.json", self.root / "plates"], True)
        for sample0 in report["样本"]:
            self.assertGreater(sample0["逐姿"][-1]["接触"]["面对"]["褶内"], 0)
            self.assertAlmostEqual(sample0["首次搭盖度"], 90.0)
        self.assertTrue((self.root / "plates/sections/index.html").is_file())

    def test_regressions(self):
        report, code = command([self.root / "negative.json"], False)
        self.assertEqual(code, 2)
        tube, thin, flat = report["样本"][1:]
        self.assertIn("应搭盖却未搭盖", tube["问题"])
        self.assertIn("外侧过渡过宽", tube["问题"])
        self.assertFalse(any(tube["逐姿峰数"].values()))
        self.assertIn("截面塌陷", thin["问题"])
        self.assertIn("外弧过平", flat["问题"])
        self.assertGreater(flat["逐姿峰数"]["褶内"], 0)

    def test_return_and_pose_alignment(self):
        # Time is an explicit binding, never inferred from array length alone.
        cfg = deepcopy(self.cfg)
        cfg["样本"][1]["时刻"][1] += 1
        self.assertRaises(ValueError, audit, cfg, self.root)
        cfg = deepcopy(self.cfg)
        cfg["驱动角度"] = [0, 45, 110, 90]
        self.assertRaises(ValueError, audit, cfg, self.root)
        cfg = deepcopy(self.cfg)
        for s in cfg["样本"]:
            path = self.root / s["数据"]
            with np.load(path) as source:
                d = dict(source)
            for field in ("v", "j", "time"):
                d[field] = d[field][[0, 1, 2, 3, 1, 0]]
            s["时刻"] = d["time"].tolist()
            np.savez(path, **d)
        cfg["姿势"] += ["回程", "归零"]
        report, _ = audit(cfg, self.root)
        self.assertTrue(report["通过"])
        self.assertEqual(report["样本"][1]["逐姿"][-1]["接触"]["面对"]["褶内"], 0)

    def test_no_implicit_permission(self):
        cfg = deepcopy(self.cfg)
        del cfg["运动方式"]
        self.assertIsNone(audit(cfg, self.root)[0]["通过"])
        cfg["运动方式"] = "搭盖"
        del cfg["分区"]
        self.assertRaises(ValueError, audit, cfg, self.root)
        cfg = deepcopy(self.cfg)
        cfg["限值"]["未知"] = 1.0
        self.assertRaises(ValueError, audit, cfg, self.root)
        self.assertRaises(ValueError, audit, dict(self.cfg, 运动方式="随意"), self.root)

    def test_domain_and_time(self):
        cfg = deepcopy(self.cfg)
        cfg["分区"]["压褶区"] = "outer"
        self.assertRaises(ValueError, audit, cfg, self.root)
        cfg = deepcopy(self.cfg)
        path = self.root / "fold.npz"
        with np.load(path) as source:
            data = dict(source)
        data["time"][1] += 1
        cfg["样本"][1]["时刻"] = data["time"].tolist()
        np.savez(path, **data)
        self.assertRaises(ValueError, audit, cfg, self.root)
        data["v"][0, 0, 0] = np.nan
        np.savez(path, **data)
        self.assertRaises(ValueError, audit, cfg, self.root)

    def test_explicit_contact_schedule(self):
        cfg = deepcopy(self.cfg)
        cfg.pop("参照")
        cfg["样本"] = cfg["样本"][1:]
        cfg["限值"] = {}
        self.assertRaises(ValueError, audit, cfg, self.root)
        cfg["应搭盖"] = ["90°", "110°"]
        self.assertTrue(audit(cfg, self.root)[0]["通过"])
        cfg["应搭盖"] = ["110°"]
        report = audit(cfg, self.root)[0]
        self.assertFalse(report["通过"])
        self.assertEqual(report["样本"][0]["异常"][0]["原因"], "非搭盖姿势出现穿入")

    def test_no_misleading_missing_success(self):
        cfg = dict(self.cfg, 测厚站mm=[0.1], 测厚跨界mm=0.0)
        report, _ = audit(cfg, self.root)
        self.assertFalse(report["通过"])
        self.assertTrue(report["样本"][1]["缺测"])
        self.assertIsNone(transition(np.arange(5), np.array([0.0, 0.6, 0.2, 0.75, 1.0])))
        self.assertIsNone(trace(np.eye(3), np.array([[0, 1, 2]]), 4.0, np.arange(4), 1.0))

    def test_measured_guard(self):
        cfg = deepcopy(self.cfg)
        cfg["分区"]["外露区"] = [-20.0, 20.0, -60.0, 61.0, -11.0, 1.0]
        cfg["分区"]["禁穿区"] = [-2.0, 2.0, -22.0, 22.0, 7.0, 11.0]
        report, _ = audit(cfg, self.root)
        self.assertFalse(report["通过"])
        self.assertIn("禁穿或同侧相穿", {r["原因"] for r in report["样本"][1]["异常"]})

    def test_changed_faces(self):
        path = self.root / "fold.npz"
        with np.load(path) as source:
            data = dict(source)
        data["f"] = np.stack([data["f"]] * 4)
        data["f"][2] = data["f"][2][::-1]
        np.savez(path, **data)
        self.assertRaises(ValueError, audit, self.cfg, self.root)

    def test_separate_and_rigid(self):
        p = np.array(
            [[0.0, s, t] for s, t in ((-18, -1), (-16, 1), (-10, 0), (10, 0), (16, 1), (18, -1))]
        )
        q = p.copy()
        ch = np.array([[[0.0, -22.0, 0.0], [0.0, 0.0, 0.0], [0.0, 22.0, 0.0]]] * 2)
        for idx, sign in enumerate((-1, 1)):
            h = sign * np.pi / 6
            c, s = np.cos(h), np.sin(h)
            r = np.array([[c, s], [-s, c]])
            q[3 * idx : 3 * idx + 3, 1:] = p[3 * idx : 3 * idx + 3, 1:] @ r
            ch[1, idx * 2, 1:] = ch[1, idx * 2, 1:] @ r

        def save():
            np.savez(
                self.root / "gap.npz",
                v=[p, q],
                f=np.arange(6).reshape(2, 3),
                j=ch,
                near=p[:, 1] < 0,
                far=p[:, 1] > 0,
            )

        save()
        cfg = dict(
            名称="两个刚件",
            姿势=["起", "屈"],
            样本=[dict(名="单项", 数据="gap.npz")],
            取向="固定",
            横向=[0, 1, 0],
            纵向=[0, 0, 1],
            半径mm=36,
            站位mm=[-10, -5, 0, 5, 10],
            弦半跨mm=8,
            偏移mm=[0],
            运动方式="留隙",
            分区=dict(间隙两侧=["near", "far"]),
            限值=dict(最小间距mm=15),
        )
        self.assertTrue(audit(cfg, self.root)[0]["通过"])
        cfg["限值"]["最小间距mm"] = 18
        self.assertFalse(audit(cfg, self.root)[0]["通过"])
        cfg.update(运动方式="刚性", 限值=dict(刚性误差mm=0.01), 分区={})
        self.assertTrue(audit(cfg, self.root)[0]["通过"])
        q[1, 0] += 0.5
        save()
        self.assertFalse(audit(cfg, self.root)[0]["通过"])


def verify():
    suite = unittest.defaultTestLoader.loadTestsFromModule(__import__(__name__))
    result = unittest.TestResult()
    suite.run(result)
    if not result.wasSuccessful():
        raise ValueError((result.errors + result.failures)[0][1])
    return result.testsRun


if __name__ == "__main__":
    unittest.main()
