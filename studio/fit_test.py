"""Offline unit checks plus isolated Blender regression through the installed CLI."""

import copy
from morpheion_core import json_io as json
import os
import subprocess
from runtime_paths import command as cli_command
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

import fit_cli
import fit_session
from cli import main
from figure_io import read, save
from fit_cli import validate
from fit_gauges import gauges, measure
from morpheion_core.local_guard import Protection
from morpheion_core.proxy_fit import solve
from interface import TOPICS, dispatch
from storage import ROOT, digest, sha


class Reuse(unittest.TestCase):
    def test_runtime_identity(self):
        with TemporaryDirectory() as td:
            root = Path(td)
            exe = root / "binary"
            exe.write_bytes(b"old")
            before = exe.stat()
            with patch.dict(os.environ, BLENDER=str(exe)):
                session = fit_session.Session(root, "v1", True)
                exe.write_bytes(b"new")
                os.utime(exe, ns=(before.st_atime_ns, before.st_mtime_ns))
                with self.assertRaisesRegex(ValueError, "执行文件发生变化"):
                    session.check_binary()
                state = {"settings": session.settings, "binary_sha": session.binary_sha}
                with (
                    patch.object(fit_session, "inspect", return_value=state),
                    patch.object(fit_session, "retire") as retire,
                ):
                    fresh = fit_session.Session(root, "v1", False)
                    if fit_session.single_process():
                        retire.assert_not_called()
                    else:
                        retire.assert_called_once()
                    self.assertFalse(fresh.pinned)
                    self.assertEqual(fresh.binary_sha, sha(exe))
                    self.assertNotEqual(session.binary_sha, fresh.binary_sha)

    def test_record_replacement(self):
        job = {"区域": [{"名称": "patch", "帧": [{"时刻": 1}]}]}
        with TemporaryDirectory() as td:
            cache = Path(td)
            token = fit_cli.fingerprints("abc", job["区域"][0])[0]
            path = cache / (token + ".json")
            row = {"指纹": token}
            save(path, {"row": row, "sha256": digest(row)})
            frames = fit_cli.Frames(job, cache, "abc", False)
            self.assertFalse(frames.pending)
            replacement = dict(row, 时刻=3)
            save(path, {"row": replacement, "sha256": digest(replacement)})
            with self.assertRaisesRegex(ValueError, "帧记录发生变化"):
                frames.check_files()
            self.assertIsNone(fit_cli.cached(cache, token, digest(row)))
            path.write_text('{"row":{}, "row":{},"sha256":""}')
            self.assertIsNone(fit_cli.cached(cache, token))
            with (
                fit_cli.directory_lock(cache),
                self.assertRaises(BlockingIOError),
                fit_cli.directory_lock(cache),
            ):
                pass


class Routes(unittest.TestCase):
    def test_symptoms(self):
        for cmd, phrases in {
            "cloth": ["cloth", "袖子结构还是不对", "袖子褶皱和自然垂感"],
            "contact": ["袖口穿手", "鞋头穿模", "裙摆穿插"],
            "relay": ["双髋极端组合的局部应变", "双轴联合应变"],
            "hip": ["髋", "hip"],
            "protect": ["下巴又一条黑线", "唇边出现暗边"],
            "outline": ["正面高跟鞋观感太差", "鞋头太圆，鞋口鼓包", "鞋子本身就有凹陷"],
            "detail": ["脸颊有凹陷", "头部不对"],
            "preview": ["局部试修", "代理回传", "local-fit"],
        }.items():
            for phrase in phrases:
                with self.subTest(phrase=phrase):
                    d, rc = dispatch(["plan", phrase], main)
                    self.assertFalse(rc)
                    self.assertIn(cmd, d["建议"].split())
                    self.assertNotIn("head.cpp", str(d))
        d = dispatch(["plan", "没有对应专项xyz"], main)[0]
        self.assertIs(d["匹配"], False)
        self.assertNotIn("建议", d)
        self.assertNotIn("brush", str(d))
        for name in TOPICS:
            self.assertIsNot(dispatch(["plan", name], main)[0].get("匹配"), False, name)

    def test_measure(self):
        spec = {"点号": [0, 1, 2], "方向": [0, 0, 2], "范围mm": [1.0, 2.0]}
        guard = type("G", (), {"n": 4, "target": [1]})
        d = {"测站": [spec], "反例": [dict(spec, 点号=[1, 3])], "时刻": 1}
        s = gauges(d, guard)["测站"][0]
        self.assertEqual(measure(np.array([[0, 0, 1], [1, 1, 3], [2, 2, 1]]), s)["超差mm"], 0.0)
        for bad in [
            [],
            [dict(spec, 方向=[0, 0, -1], 点号=[2, 1, 0])],
            [dict(spec, 点号=[0, 2])],
            [dict(spec, 方向=[0, 0, 0])],
        ]:
            with self.assertRaises(ValueError):
                gauges(dict(d, 反例=bad), guard)


class Proxy(unittest.TestCase):
    def test_auto_density_and_original_error(self):
        # Independently solve the weighted Dirichlet problem on a curved patch.
        n = 23
        x, y = np.indices((n, n)).reshape(2, -1)
        v = np.column_stack([x * 0.7, y, 0.2 * np.sin(x * 0.5) * np.cos(y * 0.6)])
        c = np.flatnonzero((x < n - 1) & (y < n - 1))
        f = c[:, None] + np.array([0, 1, 1 + n, n])[None, :]
        target = np.flatnonzero((x > 1) & (x < n - 2) & (y > 1) & (y < n - 2))
        g = Protection(len(v), f.ravel(), np.full(len(f), 4), target, [0, 1])
        anchors = [[n * n // 2, 0.2, 0, -0.1], [n * n // 2 + 3, 0.1, 0.2, 0.1]]
        ref = np.zeros_like(v)
        for k, *vals in anchors:
            ref[k] = vals
        free = np.setdiff1d(target, [a[0] for a in anchors])
        i, j = g.edges.T
        w = np.zeros((len(v), len(v)))
        w[i, j] = w[j, i] = 1 / np.linalg.norm(v[i] - v[j], axis=1)
        lap = np.diag(w.sum(axis=1)) - w
        ref[free] = np.linalg.solve(lap[np.ix_(free, free)], w[free] @ ref)
        counts = []
        for budget in (0.05, 0.005, 0.0001):
            delta, info = solve(v, g, anchors, budget_mm=budget, max_strength=1.75)
            counts.append(info["代理点"])
            self.assertEqual(info["模式"], "自动")
            self.assertLessEqual(info["原网误差上界mm"], budget)
            self.assertLessEqual(
                1.75 * np.linalg.norm(delta - ref, axis=1).max(), info["原网误差上界mm"] + 1e-12
            )
            self.assertFalse(delta[g.parts["邻环"]].any() or delta[g.locked].any())
        self.assertLess(counts[0], counts[1])
        self.assertLess(counts[1], counts[2])
        self.assertEqual(info["粗化层数"], 0)
        for bad in (True, "0.01", 0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                solve(v, g, anchors, budget_mm=bad)
        for bad in ("3", -1, 9, True):
            with self.assertRaises(ValueError):
                solve(v, g, anchors, bad)
        _, manual = solve(v, g, anchors, 2)
        self.assertEqual(manual["粗化层数"], 2)
        self.assertNotIn("原网误差上界mm", manual)
        _, verified = solve(v, g, anchors, 2, budget_mm=0.01)
        self.assertEqual(verified["粗化层数"], 2)
        self.assertLessEqual(verified["原网误差上界mm"], 0.01)

    def test_large_patch(self):
        n = 295
        x, y = np.indices((n, n)).reshape(2, -1)
        v = np.column_stack([x, y, 3 * np.sin(x * 0.03) * np.cos(y * 0.03)])
        c = np.flatnonzero((x < n - 1) & (y < n - 1))
        f = c[:, None] + np.array([0, 1, 1 + n, n])[None, :]
        target = np.flatnonzero((x > 2) & (y > 2) & (x < n - 3) & (y < n - 3))
        g = Protection(len(v), f.ravel(), np.full(len(f), 4), target)
        for k in (0, 5):
            delta, report = solve(v, g, [[n * n // 2, 0, 0, 0.2]], k)
            self.assertEqual(delta[n * n // 2, 2], 0.2)
            self.assertFalse(delta[g.parts["邻环"]].any())
            self.assertFalse(g.evaluate(v, v + delta)["拦截"])
            if k:
                self.assertLess(report["代理点"], report["原局部点"] * 0.07)

    def test_close_sheets(self):
        n = 31
        v = np.array([[i, j, z] for z in (0, 0.001) for i in range(n) for j in range(n)])
        corners = [k for k in range(len(v)) if k % n != n - 1 and (k // n) % n != n - 1]
        f = np.array([[k, k + 1, k + 1 + n, k + n] for k in corners])
        ids = np.flatnonzero(((v[:, :2] > 1) & (v[:, :2] < n - 2)).all(1))
        g = Protection(len(v), f.ravel(), np.full(len(f), 4), ids, [0, 1])
        anchor = n * n // 2
        u, r = solve(v, g, [[anchor, 0.0, 0.0, 0.35]])
        self.assertLess(r["代理点"], len(ids) // 2)
        self.assertEqual(u[anchor, 2], 0.35)
        self.assertGreater(u[anchor + 1, 2], 0.01)
        self.assertFalse(u[n * n :].any())
        self.assertFalse(u[g.locked].any())
        self.assertFalse(g.evaluate(v, v + u)["拦截"])
        for bad in [[[0, 0, 0, 1]], [[anchor, 0, 0, float("inf")]], [[anchor, 1, 1, 1]] * 2]:
            with self.assertRaises(ValueError):
                solve(v, g, bad)


class Integrated(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.logs = self.work / "log"
        self.env = dict(os.environ, MORPHEION_AGENTKIT_LOG_DIR=str(self.logs), MORPHEION_AGENTKIT_LOG="1")
        self.addCleanup(self.stop_workers)

    def stop_workers(self):
        for d in ("results", "cases"):
            if (self.work / d / "format.json").is_file():
                self.run_cli("preview", "--fit", "--stop", d)

    def run_cli(self, *args, rc=0):
        p = subprocess.run(
            [*cli_command(ROOT), *args],
            cwd=self.work,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p.returncode, rc, p.stdout[-1300:] + p.stderr[-500:])
        return json.loads(p.stdout)

    def test_log(self):
        phrase = "private-XYZ-not-in-log"
        self.run_cli("plan", phrase)
        self.run_cli("plan", "hip")
        self.run_cli("plan", "髋")
        self.run_cli("no-such-command", phrase, rc=1)
        data = self.run_cli("status", "--log", "--days", "1")
        self.assertEqual(data["已结束"], 4)
        self.assertEqual(data["未见结束"], 0)
        self.assertEqual(sum(data["未匹配"].values()), 1)
        self.assertEqual(data["推荐"]["hip"], 2)
        log = next(self.logs.glob("*.jsonl"))
        self.assertNotIn(phrase, log.read_text())
        self.assertNotIn(str(self.work), log.read_text())
        prior = sha(log)
        self.env["MORPHEION_AGENTKIT_LOG"] = "0"
        self.run_cli("plan", "hip")
        self.assertEqual(sha(log), prior)
        self.env["MORPHEION_AGENTKIT_LOG"] = "1"
        with log.open("ab") as f:
            f.write(b"broken\n")
        self.assertEqual(self.run_cli("status", "--log")["损坏行"], 1)
        self.env["MORPHEION_AGENTKIT_LOG_DIR"] = str(log)
        self.run_cli("plan", "hip")

    def test_self_intersection(self):
        # A canopy cuts through the raised patch despite all requested widths being attained.
        source = self.work / "cross.blend"
        script = self.work / "scene.py"
        script.write_text("""import bpy,sys
bpy.ops.wm.read_factory_settings(use_empty=True)
m=bpy.data.meshes.new("m")
o=bpy.data.objects.new('pad',m)
bpy.context.scene.collection.objects.link(o)
v=[(x*.01,y*.01,0.) for y in range(-2,3) for x in range(-2,3)]
v.extend([(-.02,-.012,.001),(.02,-.012,.001),(.001,.02,.001)])
m.from_pydata(v,[],[[i,i+1,i+6,i+5] for i in range(20) if i%5!=4]+[[25,26,27]])
m.update()
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
""")
        from runtime_paths import resolve
        exe = resolve()[0]
        subprocess.run(
            [
                exe,
                "-b",
                "--factory-startup",
                "-Y",
                "--python-exit-code",
                "1",
                "-P",
                script,
                "--",
                source,
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        area = {
            "名称": "plate",
            "结构": "中心抬高",
            "目标": {"点号": [12]},
            "限移mm": 2.1,
            "锚点": [[12, 0, 0, 2]],
            "强度": [1],
            "帧": [
                {
                    "时刻": 1,
                    "测站": [{"点号": [12, 14], "方向": [0, 0, 1], "范围mm": [1.9, 2.1]}],
                    "反例": [{"点号": [12, 14], "方向": [1, 0, 0], "范围mm": [-20.1, -19.9]}],
                }
            ],
        }
        save(self.work / "job.json", {"装配": "cross.blend", "网格": "pad", "区域": [area]})
        d = self.run_cli("preview", "--fit", "job.json", "cases", "--project", rc=2)
        self.assertEqual(d["区域"][0]["方案"][0]["拦截"], ["新增自交"])
        self.assertFalse(list((self.work / d["目录"]).glob("*.blend")))

    def test_trial(self):
        self.run_cli("preview", "--fit", "--example", "input")
        spec = self.work / "input/job.json"
        source = self.work / "input/pad.blend"
        mark = sha(source)
        job = read(spec)
        area = job["区域"][0]
        area["结构"] = "</script> test"
        area2 = copy.deepcopy(area)
        area2["名称"] = "other"
        area2["目标"] = {"点号": [i for i in range(289) if 4 <= i % 17 <= 12 and 4 <= i // 17 <= 12]}
        job["区域"].append(area2)
        save(spec, job)
        command = ("preview", "--fit", spec, "results")
        result = self.run_cli(*command, "--project", "--visual")
        self.assertEqual(result["统计"]["fresh"], 6)
        pid = result["运行"]["试修进程"]
        self.assertNotEqual(pid, result["运行"]["冷开进程"])
        self.assertEqual(result["运行"]["帧读取数"], 6)
        self.assertFalse(result["运行"]["复用环境校验"])
        state = self.run_cli("preview", "--fit", "--status", "results")
        if fit_session.single_process():
            self.assertIn("独立进程", state["状态"])
        else:
            self.assertEqual((state["状态"], state["进程"], state["试修次数"]), ("空场景", pid, 1))
        out = self.work / result["目录"]
        self.assertNotIn("</script> test", (out / "index.html").read_text())
        for r in result["区域"]:
            self.assertTrue(r["冷开复原"])
            self.assertEqual(r["选用"], 1)
            self.assertEqual(r["撤回误差mm"], 0)
            self.assertEqual(sha(out / r["文件"]), r["文件摘要"])
            self.assertGreaterEqual(len(r["方案"][-1]["拦截"]), 2)
        files = self.work / "results/frames"
        records = [files / (key + ".json") for key in result["区域"][0]["帧指纹"]]
        m = read(records[0])["row"]["归因"]
        np.testing.assert_allclose(
            [m["层1mm"][0], m["层2mm"][0], m["合计mm"][0], m["联动mm"][0]],
            [0.2, 0.3, 0.5, 0],
            atol=1.0e-6,
        )
        self.run_cli(*command, rc=1)
        resume = (*command, "--resume")
        hit = self.run_cli(*resume)
        self.assertEqual(hit["统计"]["reused"], 6)
        self.assertEqual(hit["运行"]["帧读取数"], 6)
        self.assertEqual(hit["运行"]["复用环境校验"], not fit_session.single_process())
        self.assertIsNone(hit["运行"]["试修进程"])
        records[1].unlink()
        records[2].write_text("broken")
        repair = self.run_cli(*resume)
        self.assertEqual(repair["统计"]["fresh"], 2)
        self.assertEqual(repair["运行"]["帧读取数"], 7)
        if not fit_session.single_process():
            self.assertEqual(repair["运行"]["试修进程"], pid)
        # The primary still reaches its target. Only a counterexample on the last pose vetoes it.
        area["帧"][-1]["反例"][0]["范围mm"] = [-0.2, 0.2]
        save(spec, job)
        blocked = self.run_cli(*resume, "--project", rc=2)
        self.assertEqual(blocked["统计"]["fresh"], 1)
        self.assertEqual(blocked["统计"]["reused"], 5)
        self.assertEqual(blocked["运行"]["复用进程"], not fit_session.single_process())
        if not fit_session.single_process():
            self.assertEqual(blocked["运行"]["试修进程"], pid)
        self.assertNotIn(blocked["运行"]["冷开进程"], (None, pid, result["运行"]["冷开进程"]))
        r = blocked["区域"][0]
        self.assertIsNone(r["选用"])
        self.assertEqual(r["方案"][1]["拦截"], ["反例"])
        diagnosis = self.run_cli(
            "plan", "--report", self.work / blocked["目录"] / "result.json", "--sample", "crown"
        )
        self.assertIn("regression", [step["规则"] for step in diagnosis["步骤"]])
        self.assertEqual(diagnosis["阶段"], "保护")
        self.assertNotIn("文件", r)
        self.assertFalse((self.work / blocked["目录"] / "area-0.blend").exists())
        self.assertTrue((out / "area-0.blend").exists())
        self.assertEqual(sha(source), mark)
        logs = self.run_cli("status", "--log")
        self.assertEqual(logs["试修"]["fresh"], 9)
        for k, v in dict(
            frame_reads=25, runtime_hits=0 if fit_session.single_process() else 3, compute_runs=3,
            worker_hits=0 if fit_session.single_process() else 2, cold_checks=2
        ).items():
            self.assertEqual(logs["试修"][k], v, k)
        self.assertEqual(len(logs["按区最近结果"]), 2)
        self.assertEqual(sum(x["尝试"] for x in logs["按区最近结果"].values()), 3)
        self.assertIn("proxy_fit.solve", logs["模块"])
        self.assertNotIn("pad.blend", next(self.logs.glob("*.jsonl")).read_text())
        self.assertEqual(self.run_cli(*resume, "--rebuild", rc=2)["统计"]["fresh"], 6)
        area["帧"][-1].pop("反例")
        with self.assertRaises(ValueError):
            validate(job)
        save(spec, job)
        self.run_cli(*resume, rc=1)
        self.assertEqual(sha(source), mark)

    def test_optional_views(self):
        self.run_cli("preview", "--fit", "--example", "input")
        spec = self.work / "input/job.json"
        dest = self.work / "results"
        cmd = ("preview", "--fit", spec, dest)
        first = self.run_cli(*cmd, "--next")
        self.assertEqual(first["运行"]["报告"], "数值")
        self.assertEqual(first["区域"][0]["代理"]["模式"], "自动")
        self.assertIn("实测诊断", first)
        self.assertFalse((Path(first["目录"]) / "index.html").exists())
        self.assertFalse((dest / "views").exists())
        records = sorted((dest / "frames").glob("*.json"))
        previous = [p.stat().st_mtime_ns for p in records]
        self.assertEqual(len(records), 3)
        for rec in records:
            for trial in read(rec)["row"]["试修"]:
                self.assertNotIn("视图", trial)
                self.assertTrue({"保护", "自交", "反例", "坐标摘要"} <= trial.keys())
        resume = (*cmd, "--resume")
        visual = self.run_cli(*resume, "--visual")
        page = Path(visual["目录"]) / "index.html"
        self.assertEqual(visual["运行"]["生成视图帧"], 3)
        self.assertEqual(visual["统计"]["reused"], 3)
        self.assertEqual(visual["区域"][0]["方案"], first["区域"][0]["方案"])
        status = read(page.parent / "STATIC_ACCEPTANCE_STATUS.json")
        self.assertEqual(status["文件"]["index.html"], sha(page))
        cached = self.run_cli(*resume, "--visual")
        self.assertIsNone(cached["运行"]["试修进程"])
        self.assertEqual(cached["运行"]["复用视图帧"], 3)
        view = dest / "views" / records[0].name
        view.write_text("broken")
        numeric = self.run_cli(*resume, "--numeric", "--project")
        self.assertEqual(numeric["运行"]["生成视图帧"], 0)
        self.assertTrue(numeric["区域"][0]["冷开复原"])
        self.assertFalse((Path(numeric["目录"]) / "index.html").exists())
        self.assertEqual(view.read_text(), "broken")
        filled = self.run_cli(*resume, "--visual")
        self.assertEqual(filled["运行"]["生成视图帧"], 1)
        self.assertEqual(filled["运行"]["复用视图帧"], 2)
        self.assertEqual(sha(page), sha(Path(filled["目录"]) / "index.html"))
        self.assertEqual(previous, [p.stat().st_mtime_ns for p in records])
        direct = self.run_cli(*resume, "--visual", "--rebuild")
        self.assertEqual(sha(page), sha(Path(direct["目录"]) / "index.html"))
        self.run_cli(*resume, "--numeric", "--visual", rc=1)
        log = self.run_cli("status", "--log")
        for key, count in {
            "numeric_runs": 2,
            "visual_runs": 4,
            "fresh_views": 7,
            "reused_views": 5,
        }.items():
            self.assertEqual(log["试修"][key], count)
        self.assertTrue(next(iter(log["按区最近结果"].values()))["自动选层"])
        # A valid wrapper around the wrong coordinate signature must not be illustrated.
        bad = read(records[0])["row"]
        bad["试修"][0]["坐标摘要"] = "0" * 64
        save(records[0], {"row": bad, "sha256": digest(bad)})
        before = set(dest.glob("run-*"))
        self.run_cli(*resume, "--visual", rc=1)
        self.assertEqual(before, set(dest.glob("run-*")))
        job = read(spec)
        job["区域"][0]["误差预算mm"] = 0.001
        save(spec, job)
        rebudget = self.run_cli(*resume, "--visual")
        self.assertEqual(rebudget["统计"]["fresh"], 3)
        self.assertEqual(rebudget["运行"]["生成视图帧"], 3)
        self.assertLessEqual(rebudget["区域"][0]["代理"]["原网误差上界mm"], 0.001)
        self.assertLessEqual(rebudget["区域"][0]["代理"]["含写键误差上界mm"], 0.001)
        job["区域"][0]["误差预算mm"] = 1e-9
        save(spec, job)
        precision = self.run_cli(*resume, rc=1)
        self.assertIn("写入精度不足", str(precision))
        job["区域"][0]["误差预算mm"] = 0
        with self.assertRaises(ValueError):
            validate(job)

    @unittest.skipIf(fit_session.single_process(), "仅核对 Linux 常驻进程与同一试修缓存的复用")
    def test_session(self):
        self.run_cli("preview", "--fit", "--example", "input")
        spec = self.work / "input/job.json"
        dest = self.work / "results"
        cmd = ("preview", "--fit", spec, dest, "--visual")
        first = self.run_cli(*cmd)
        pid = first["运行"]["试修进程"]
        html = (Path(first["目录"]) / "index.html").read_bytes()
        resume = (*cmd, "--resume")
        env = dict(self.env)
        from runtime_paths import resolve
        env.setdefault("BLENDER", resolve()[0])
        with (
            patch.dict(os.environ, env),
            patch.object(fit_cli, "cached", wraps=fit_cli.cached) as load,
            patch.object(fit_session, "sha", wraps=sha) as hashed,
        ):
            exported, rc = fit_cli.run(spec, dest, True, True, visual=True)
            self.assertEqual(rc, 0)
            for folder in ("frames", "views"):
                self.assertEqual(
                    [c.args[1] for c in load.call_args_list if c.args[0].name == folder],
                    first["区域"][0]["帧指纹"],
                )
            self.assertNotIn(Path(env["BLENDER"]).resolve(), [c.args[0] for c in hashed.call_args_list])
            self.assertEqual(exported["运行"]["试修进程"], pid)
            self.assertTrue(exported["区域"][0]["冷开复原"])
        independent = self.run_cli(*resume, "--isolated", "--rebuild", "--project")
        runtime = independent["运行"]
        self.assertTrue(runtime["独立模式"])
        self.assertFalse(runtime["复用进程"] or runtime["复用环境校验"])
        self.assertEqual(len({pid, runtime["试修进程"], runtime["冷开进程"]}), 3)
        for report in [independent, exported]:
            self.assertEqual((Path(report["目录"]) / "index.html").read_bytes(), html)
        self.assertEqual(self.run_cli("preview", "--fit", "--status", dest)["进程"], pid)
        job = read(spec)
        bad = copy.deepcopy(job)
        bad["区域"][0]["锚点"][0][0] = 999999
        save(spec, bad)
        before = set(dest.glob("run-*"))
        self.run_cli(*resume, rc=1)
        self.assertEqual(set(dest.glob("run-*")), before)
        save(spec, job)
        restored = self.run_cli(*resume, "--rebuild")
        self.assertNotEqual(restored["运行"]["试修进程"], pid)
        self.assertFalse(restored["运行"]["复用环境校验"])
        self.assertEqual((Path(restored["目录"]) / "index.html").read_bytes(), html)
        self.env["MORPHEION_AGENTKIT_LOG"] = "0"
        switched = self.run_cli(*resume, "--rebuild")["运行"]
        self.assertFalse(switched["复用环境校验"])
        self.assertNotEqual(switched["试修进程"], restored["运行"]["试修进程"])
        self.assertEqual(self.run_cli("preview", "--fit", "--stop", dest)["进程"], switched["试修进程"])
        self.assertEqual(self.run_cli("preview", "--fit", "--status", dest)["状态"], "未启动")


if __name__ == "__main__":
    unittest.main()
