"""End-to-end study on the same two-density C++ head. The detector never receives the key."""

from morpheion_core import json_io as json
import sys
from pathlib import Path
from time import perf_counter

import numpy as np

from morpheion_core.core import check
from storage import sha
from cpp_runner import generate, load_source
from head_score import baseline, compare, hits, regression
from loft_payload import publish
from storage import atomic, digest
from region_cli import curves, evaluate, expand, opposite, propose, windows
from region_scan import retest, scan
from session_client import CACHE
from morpheion_core.atelier import change, component
from morpheion_core.loft import build

D = Path(__file__).resolve().parent
STUDIES = D / "samples"
SOURCE = STUDIES / "head.cpp"


def read(path):
    return json.loads(path.read_bytes())


def exercise(raw):
    return build(component(raw)["形体"])


def refusal(raw, pen, reason):
    before = digest(raw)
    try:
        exercise(change(raw, None, [("加笔", pen)]))
    except ValueError as exc:
        check(reason in str(exc) and digest(raw) == before, "异常原因或原稿不符 " + str(exc))
        return str(exc)
    raise ValueError("应当保留原件 " + reason)


class Round:
    def __init__(self, live, quiet):
        self.live = live
        self.quiet = quiet
        self.pids = set()
        self.loads = set()
        self.code = load_source(SOURCE)
        self.tests = read(STUDIES / "head-test.json")
        self.limits = self.tests["验收"]
        self.zones = read(STUDIES / "head-guard.json")
        self.report = dict(
            源码=sha(SOURCE),
            设置=self.tests,
            设计保护=self.zones,
            档位={},
            口径="Blender 实际求值" if live else "离线控制网格",
        )
        self.example = None

    def readback(self, raw, mesh):
        if not self.live:
            return mesh["v"], mesh["f"], {}
        p, tri, report = evaluate(raw, self.quiet)
        self.pids.add(report["进程"])
        self.loads.add(report["已开档"])
        proof = report["部件"]["头坯"]
        check(
            not proof["求值边界边数"] and not proof["自交对"] and not proof["原开口数"], "头坯开口或自交"
        )
        gap = float(np.linalg.norm(p - mesh["v"], axis=1).max())
        check(gap < self.limits["回读误差mm"] and proof["外面复测点"] == len(p), "材料回读有漂移")
        return p, tri, dict(实测最大回读差mm=gap, 提示=report["提示"], **proof)

    def run_case(self, d, label, spec, base, control=False, *, try_windows=False):
        zones = self.zones + ([["试验硬边", 0.816, 0.625, 0.042, 0.105]] if control else [])
        raw, meta, _ = generate(self.code, spec, d)
        original = digest(raw)
        mesh, original_report = exercise(raw)
        info = mesh["函数网格"]
        before, _, observed = self.readback(raw, mesh)
        # Score a frozen scan, including every false positive. Do not choose a repair
        # by looking at the answer: the first candidate is always tried.
        index = scan(before, info, zones)
        report = dict(筛查=index, 求值=observed, 参数=meta["参数"])
        if control:
            unprotected = scan(before, info, self.zones)
            check(
                not index["区数"] and unprotected["区数"] and index["保护区超线点"]["试验硬边"],
                "硬边保护反例未成立",
            )
            return dict(**report, 未声明硬边时区数=unprotected["区数"])
        if index["候选"]:
            hit = index["候选"][0]
            formula_notes = ["头坯 " + w for w in original_report["提示"]]
            report["原公式提示"] = formula_notes
            try:
                pen, stats, trial, attempts = propose(mesh, hit, zones)
            except ValueError as exc:
                report.update(保留原件=str(exc))
            else:
                current = change(raw, None, [("加笔", pen)])
                edited = dict(mesh, v=trial)
                after, faces, evidence = self.readback(current, edited)
                again = scan(after, info, zones)
                scores = compare(info, base, before, after, faces, pen, stats, self.limits, d)
                current_notes = [w for w in evidence.get("提示", []) if w not in formula_notes]
                report["求值新增提示"] = current_notes
                if again["区数"] or current_notes:
                    scores["通过"] = False
                    scores["未过"].append("复扫仍有候选或求值提示")
                report.update(
                    试修编号=hit["编号"],
                    笔=pen,
                    范围试算=attempts,
                    修后求值=evidence,
                    修后候选=again["候选"],
                    复测=scores,
                )
                # Retain the failed result and compare both trials on the original annuli.
                if scores["未过"] == ["过渡与外环偏差峰mm"]:
                    retry = expand(hit, zones, 1)
                    extended = change(raw, None, [("加笔", retry)])
                    larger, details = exercise(extended)
                    actual, tess, proof = self.readback(extended, larger)
                    audit = compare(
                        info, base, before, actual, tess, retry, details["修形"][0], self.limits, d
                    )
                    fixed = compare(info, base, before, actual, tess, pen, stats, self.limits, d)
                    second = scan(actual, info, zones)
                    if second["区数"] or any(w not in formula_notes for w in proof.get("提示", [])):
                        audit["通过"] = False
                        audit["未过"].append("扩圈后仍有候选或求值提示")
                    if "过渡与外环偏差峰mm" in fixed["未过"]:
                        audit["通过"] = False
                        audit["未过"].append("原窗过渡或外环仍超差")
                    report["扩圈复查"] = dict(笔=retry, 复测=audit, 原窗分区=fixed["分区"], 求值=proof)
                if label == "长浅沟" and d == 2 and self.example is None:
                    self.baseline, self.before = base, before
                    self.example = (raw, current, mesh, trial, pen)
            # Compare independent strategies on the original observation. No
            # attempt, window or weight is selected using the clean surface.
            solvers = [("择窗", windows)] if try_windows or "保留原件" in report else []
            if try_windows:
                solvers.append(("对侧", opposite))
            for strategy, solver in solvers:
                budget = self.limits["邻区新增折角度"][d - 1]
                try:
                    alt, more, proposed, traces = solver(mesh, hit, zones, budget)
                except ValueError as exc:
                    report[strategy + "复查"] = dict(保留原件=str(exc))
                else:
                    edited = change(raw, None, [("加笔", alt)])
                    actual, faces, proof = self.readback(edited, dict(mesh, v=proposed))
                    again, review = retest(before, actual, info, alt, more, hit)
                    audit = compare(info, base, before, actual, faces, alt, more, self.limits, d)
                    if (
                        again["区数"]
                        or review["需复核"]
                        or any(w not in formula_notes for w in proof.get("提示", []))
                    ):
                        audit["通过"] = False
                        audit["未过"].append(strategy + "后仍有候选、同窗或求值提示")
                    report[strategy + "复查"] = dict(
                        笔=alt,
                        范围试算=traces,
                        复测=audit,
                        同窗=review,
                        求值=proof,
                        邻区增角上限度=budget,
                        原稿=str(publish(raw)),
                        试修=str(publish(edited)),
                        试修编号=hit["编号"],
                    )
        check(digest(raw) == original, "试算改变了原配方")
        report["检测"] = hits(info, base, index, spec, self.limits["定位上限mm"][d - 1])
        for row in (
            report,
            report.get("择窗复查", {}),
            report.get("对侧复查", {}),
            report.get("扩圈复查", {}),
        ):
            if "复测" in row and row.get("试修编号", report.get("试修编号")) != report["检测"]["编号"]:
                row["复测"]["通过"] = False
                row["复测"]["未过"].append("修错区域")
        return report

    def run_level(self, d):
        raw, meta, _ = generate(self.code, {}, d)
        mesh, labels = exercise(raw)
        p, tri, proof = self.readback(raw, mesh)
        info = mesh["函数网格"]
        clean = baseline(mesh, p, tri, labels)
        index = scan(p, info, self.zones)
        check(
            not index["区数"] and index["保护区超线点"]["唇褶与颏唇转折"], "干净面误报或天然褶反例缺失"
        )
        row = dict(
            生成参数=meta["参数"],
            干净基准=clean,
            回装=proof,
            干净筛查=index,
            无保护时区数=scan(p, info)["区数"],
            校准={},
            保留={},
        )
        self.report["档位"][str(d)] = row
        row["硬边"] = self.run_case(d, "硬边", self.tests["保护反例"], p, True)
        target = dict(
            定位={"UV": [0.125, 0.5]},
            半轴=[19, 21],
            方向=-28,
            区域重建=[0.011, 0.009],
            保护区=self.zones,
        )
        test = change(raw, None, [("加笔", target)])
        sample, log = exercise(test)
        current, _, observed = self.readback(test, sample)
        row["双曲率"] = dict(笔=target, 回装=observed, **curves(current, info, target, log["修形"][0]))
        row["拒绝"] = [
            refusal(raw, dict(target, 区域重建=[1.0, 1.0]), "限移"),
            refusal(raw, dict(target, 保护区=[["核心", 0.125, 0.5, 0.008, 0.008]]), "保护区"),
            refusal(raw, dict(target, 定位={"UV": [0.125, 1]}), "极点"),
            refusal(raw, dict(target, 半轴=[1, 1]), "缺扇区"),
        ]
        for group in ("校准", "保留"):
            for label, spec in self.tests[group].items():
                case = self.run_case(d, label, spec, p)
                row[group][label] = case
                if not self.quiet:
                    print(
                        d,
                        group,
                        label,
                        case["检测"],
                        case.get("保留原件", case.get("复测", {}).get("未过")),
                        flush=True,
                        file=sys.stderr,
                    )
        return p

    def deliver(self, save, render):
        from cli import main

        raw, current, mesh, trial, pen = self.example
        result = dict(原稿=str(publish(raw)), 修后=str(publish(current)))
        removed = change(current, None, [("去笔", 1)])
        check(removed == raw and np.array_equal(exercise(removed)[0]["v"], mesh["v"]), "撤笔未回到原稿")
        check(
            np.array_equal(exercise(change(removed, None, [("加笔", pen)]))[0]["v"], trial), "重放不一致"
        )

        def run(*args):
            x, rc = main([*map(str, args), *(["--安静"] if self.quiet else [])])
            check(rc == 0, "头坯入口复测失败 " + str(x.get("提示")))
            if "进程" in x:
                self.pids.add(x["进程"])
                if "已开档" in x:
                    self.loads.add(x["已开档"])
                check(x["回位"], "未回到原场景")
            return x

        idx = run("区域", result["原稿"], "--保护区", STUDIES / "head-guard.json")
        selected = run("区域", idx["复查码"], "--查", "A1")
        check(selected["候选"]["峰UV"] == idx["候选"][0]["峰UV"], "复查码指错材料点")
        test = run("区域", idx["复查码"], "--重建", "A1", *(["--回装"] if self.live else []))
        check(test["配方文件"] == result["修后"] and test["修后区数"] == 0, "区域重放不符")
        check(not test["同窗"]["需复核"] and not test.get("求值区数"), "区域同窗重放异常")
        self.report["区域同窗"] = test
        # One known single-defect study, identical passive output either way.
        # No inference that A1 is the correct choice in a multi-region scene.
        from morpheion_core.routes import canonical

        first = idx["候选"][0]
        manual = run(
            "区域",
            idx["复查码"],
            "--UV",
            *first["UV"],
            "--半轴",
            *first["建议半轴mm"],
            "--方向",
            first["横轴度"],
        )
        direct = run("区域", result["原稿"], "--保护区", STUDIES / "head-guard.json", "--重建", "A1")
        check(manual["配方文件"] == direct["配方文件"] == test["配方文件"], "手填与按区所得配方不同")

        def size(*responses):
            return sum(len(canonical(r).encode()) + 1 for r in responses)

        self.report["区域交互成本"] = dict(
            列=["命令数", "返回字节", "手填UV组数", "手填数值数"],
            先查再手填=[2, size(idx, manual), 1, 5],
            指定候选=[1, size(direct), 0, 0],
        )
        result.update(撤笔和重放=True, 复查码=idx["复查码"], 复测码=test["复测码"])
        # Carry the coarser material stroke forward without inheriting a vertex ID.
        lo = self.report["档位"]["1"]["校准"]["长浅沟"]
        low = generate(self.code, self.tests["校准"]["长浅沟"], 1)[0]
        portable = change(low, None, [("加笔", lo["笔"])])
        replay = run("函数", SOURCE, "--沿用", publish(portable), "--倍率", 2, "--配方")
        replay_mesh, log = exercise(replay)
        p, tess, observed = self.readback(replay, replay_mesh)
        base = self.baseline
        replay_score = compare(
            mesh["函数网格"], base, self.before, p, tess, lo["笔"], log["修形"][0], self.limits, 2
        )
        check(replay_score["通过"], "跨密度沿用失败")
        result["加密原峰前后mm"] = replay_score["原峰前后mm"]
        self.report["加密重放"] = dict(复测=replay_score, 求值=observed)
        if save:
            for name in ["干净", "修后"]:
                x = (
                    run("函数", SOURCE, "--倍率", 2, "--样件", "--明细")
                    if name == "干净"
                    else run("放样", result["修后"], "--样件")
                )
                check(x["回读"]["头坯"]["含修前键"] == (name == "修后"), "形态键回读不符")
                result[name + "样件"] = x["样件"]
        if render:
            u, v = pen["定位"]["UV"]
            for shade in ("灰模", "斑马"):
                x = run(
                    "放样",
                    result["修后"],
                    "--出图",
                    "--" + shade,
                    "--对照",
                    result["原稿"],
                    "--局部",
                    u,
                    v,
                    69,
                )
                result[shade] = x["图片"]
        return result


def verify(live, quiet, save=False, render=False):
    start = perf_counter()

    task = Round(live, quiet)
    low, high = (task.run_level(d) for d in task.tests["档位"])
    common = high[:-2].reshape(223, 288, 3)[1::2, ::2].reshape(-1, 3)
    check(
        np.allclose(common, low[:-2], rtol=0, atol=1e-6) and np.allclose(high[-2:], low[-2:]),
        "两档不共享公式",
    )
    report = task.report
    check(task.example, "缺少高密度长浅沟样例")
    report["交付"] = task.deliver(save, render)
    summary = {}
    for group in ("校准", "保留"):
        cases = [r for band in report["档位"].values() for r in band[group].values()]
        count = {k: sum(c["检测"][k] for c in cases) for k in ("命中", "漏报", "误报")}
        summary[group] = dict(
            **count,
            修复通过=sum(c.get("复测", {}).get("通过", False) for c in cases),
            拒绝=sum("保留原件" in c for c in cases),
            扩圈复测通过=sum(c.get("扩圈复查", {}).get("复测", {}).get("通过", False) for c in cases),
            择窗复测通过=sum(c.get("择窗复查", {}).get("复测", {}).get("通过", False) for c in cases),
            未过=sum("复测" in c and not c["复测"]["通过"] for c in cases),
        )
    if live:
        check(
            task.loads == {0} and len(task.pids) == 1,
            "空场景或进程变化",
        )
        report.update(方式="空场景", 进程=next(iter(task.pids)), 已开档=next(iter(task.loads)))
    summary["回归"] = regression(report["档位"])
    report.update(汇总=summary, 用时秒=round(perf_counter() - start, 3))
    path = CACHE / "head-check" / (digest(report)[:16] + ".json")
    check(not path.parent.is_symlink(), "复验目录不能为链接")
    path.parent.mkdir(exist_ok=True, parents=True)
    atomic(path, report)
    return dict(**summary, 证据=str(path), 用时秒=report["用时秒"], **report["交付"])
