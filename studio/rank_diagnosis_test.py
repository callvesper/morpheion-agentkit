"""Independent trial for the shipped CLI, numerical screening and native readback."""

from morpheion_core import json_io as json
import os
import subprocess
from runtime_paths import command as cli_command
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from diagnosis import diagnose
from rank_test import grid
from storage import ROOT, sha


def cli(*args):
    p = subprocess.run(
        [*cli_command(ROOT), *args],
        text=True,
        capture_output=True,
        env=dict(os.environ, MORPHEION_AGENTKIT_LOG="0"),
        timeout=90,
    )
    if p.returncode:
        raise ValueError(p.stdout[-800:] + p.stderr[-500:])
    return json.loads(p.stdout)


def trial(root, native=False, case="target"):
    v, f, i = grid()
    snap = root / "patch.npz"
    np.savez(snap, v=v, f=f)
    mesh = root / "patch.blend"
    job = root / "job.json"
    task = dict(名称="patch", 部位="cloth", 数据=snap.name, 摘要=sha(snap), 限移=0.8, 中心点=[i])
    if case != "missing":
        task["法线目标"] = dict(原样上限度=0.24, 最小降幅=0.15, 邻圈余量度=0.08)
    if case == "locked":
        task["中心点"] = [1]
    if case == "blocked":
        task["限移"] = 1e-10
    if case == "original":
        task["法线目标"]["原样上限度"] = 180
    if native:
        code = """
import bpy,sys,numpy as np
bpy.ops.wm.read_factory_settings(use_empty=True)
src, dst=sys.argv[-2:]
with np.load(src,allow_pickle=False) as z:
    m=bpy.data.meshes.new("Surface")
    m.from_pydata((z["v"]*0.001).tolist(),[],z["f"].tolist())
    m.update()
o=bpy.data.objects.new("Surface",m)
bpy.context.scene.collection.objects.link(o)
bpy.ops.wm.save_as_mainfile(filepath=dst)
"""
        subprocess.run(
            [
                os.environ["BLENDER"],
                "--factory-startup",
                "-b",
                "-Y",
                "-t",
                "4",
                "--python-exit-code",
                "1",
                "--python-expr",
                code,
                "--",
                snap,
                mesh,
            ],
            check=True,
            stdout=subprocess.PIPE,
            timeout=90,
        )
        task["回装"] = dict(装配=mesh.name, 装配摘要=sha(mesh), 网格="Surface", 时刻=1)
    job.write_text(json.dumps(dict(任务=[task])))
    result = cli("preview", "--rank", job, root / "out", "--next", *(["--validate"] if native else []))
    report = Path(result["结果"])
    repeat = cli("plan", "--report", report, "--sample", "patch")
    if repeat != result["实测诊断"] or "任务" in result or repeat["验收"] != 0:
        raise ValueError("排序摘要与复诊不符")
    if native and task["回装"]["装配摘要"] != sha(mesh):
        raise ValueError("原网格工程发生变化")
    return repeat["步骤"][0]["规则"], json.loads(report.read_text())


class Ranking(unittest.TestCase):
    def test_screen(self):
        for name, rule in [
            ("target", "rank_check"),
            ("missing", "rank_target"),
            ("locked", "topology"),
            ("blocked", "rank_reject"),
            ("original", "installation"),
        ]:
            with self.subTest(case=name), TemporaryDirectory() as td:
                outcome, doc = trial(Path(td), case=name)
                self.assertEqual(outcome, rule)
                doc["任务"][0]["中心"][0]["复验通过"] = 1
                with self.assertRaises(ValueError):
                    diagnose([doc])

    def test_readback(self):
        with TemporaryDirectory() as td:
            result, doc = trial(Path(td), native=True)
            self.assertEqual(result, "installation")
            site = doc["任务"][0]["中心"][0]
            self.assertGreater(site["复验通过"], 0)
            row = site["回装"][-1]
            for key, bad, rule in [
                ("撤回一致", False, "restore"),
                ("新增自交", 1, "self_contact"),
                ("区外峰值mm", 1, "escape"),
                ("核心与邻圈度", [99, 99, 99], "regression"),
            ]:
                saved = row[key]
                row[key] = bad
                self.assertEqual(diagnose([doc])["步骤"][0]["规则"], rule)
                row[key] = saved

    def test_loft(self):
        d = dict(
            部件={"a": dict(求值点=8, 三角面=12, 原开口数=0, 求值边界边数=0, 自交对=0)},
            回位=True,
            装饰对象=0,
            部件间=[],
            提示=[],
        )
        self.assertEqual(diagnose([d])["步骤"][0]["规则"], "shape_check")
        d["部件"]["a"]["求值边界边数"] = 6
        self.assertEqual(diagnose([d])["步骤"][0]["规则"], "loft_edge")
        d["部件"]["a"]["自交对"] = 1
        self.assertEqual(diagnose([d])["步骤"][0]["规则"], "self_contact")


if __name__ == "__main__":
    unittest.main()
