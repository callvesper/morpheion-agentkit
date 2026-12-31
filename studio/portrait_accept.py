"""Exercise the shared face gauges and restoration on a second parameter set of the same head."""

from time import perf_counter

from morpheion_agentkit.core import check
from storage import sha
from cpp_runner import generate
from head_accept import STUDIES, Round, exercise, read
from head_score import regression
from loft_payload import publish
from storage import atomic, digest
from portrait_gauge import outline
from region_scan import scan
from session_client import CACHE
from shape_check import diagnose
from morpheion_agentkit.routes import canonical


def timed_build(code, params, density):
    t = perf_counter()
    raw, meta, _ = generate(code, params, density)
    mesh, _ = exercise(raw)
    cost = dict(
        复用编译=meta["复用编译"],
        求值秒=meta["求值秒"],
        编译或查验秒=meta["编译或查验秒"],
        含组网秒=round(perf_counter() - t, 4),
    )
    return raw, mesh, cost


def verify(live, quiet, save=False, render=False):
    from cli import main

    start = perf_counter()

    case = Round(live, quiet)
    config = read(STUDIES / "portrait.json")
    case.zones = read(STUDIES / "portrait-guard.json")
    reference = read(STUDIES / "portrait-reference.json")
    gauges = read(STUDIES / "portrait-lines.json")
    report = dict(
        源码=case.report["源码"],
        参数=config,
        参照=reference,
        检查设置=gauges,
        保护区=case.zones,
        档位={},
        口径=case.report["口径"],
    )
    # Explicit regression cases. All use the same base, density, unmodified UVs and scale.
    probes = {
        "额头": (0.49, 0.845, 22),
        "枕侧": (0.05, 0.54, 22),
        "耳后": (0.12, 0.47, 22),
        "颏旁": (0.534, 0.341, 12),
        "下颊邻唇": (0.32, 0.365, 15),
    }
    for d in (1, 2):
        raw, mesh, cost = timed_build(case.code, config, d)
        p, tri, proof = case.readback(raw, mesh)
        info = mesh["函数网格"]
        check(not proof.get("提示"), "肖像回装存疑")
        checks = diagnose(p, tri, gauges)
        index = scan(p, info, case.zones)
        row = dict(
            截线=checks, 筛查=index, 生成=cost, 回装=proof, 轮廓=outline(p, tri, reference), 练习={}
        )
        report["档位"][str(d)] = row
        for name, (u, v, length) in probes.items():
            spec = dict(config, 试验=1, 中心U=u, 中心V=v, 半长=length, 方向=12, 幅值=0.36, 半宽=9)
            row["练习"][name] = case.run_case(d, name, spec, p, try_windows=True)
        check(not index["区数"] and all(g["通过"] for g in checks.values()), "肖像形检或保护区复验失败")
    # A shape-only A/B comparison, isolated from the repair algorithm and its scoring.
    old, old_mesh, first_cost = timed_build(case.code, dict(config, 下颊增宽=0, 颧弓增宽=0), 2)
    front, faces, proof = case.readback(old, old_mesh)
    before = diagnose(front, faces, gauges)
    failed = [name for name, test in before.items() if not test["通过"]]
    check("下颊两侧" in failed, "收窄下颊的反例没有触发")
    report["宽度反例"] = dict(
        命中=failed, 轮廓=outline(front, faces, reference), 截线=before, 回装=proof, 生成=first_cost
    )

    # Report where the real detection/repair chain stopped, including undersampling.
    def outcome(r):
        if not r["检测"]["命中"]:
            return "漏报"
        if "保留原件" in r:
            return "拒绝"
        return "通过" if r["复测"]["通过"] else "未过"

    summary = {d: {k: outcome(r) for k, r in v["练习"].items()} for d, v in report["档位"].items()}
    retests = {
        d: [
            k
            for k, r in v["练习"].items()
            if not r.get("复测", {}).get("通过") and r.get("择窗复查", {}).get("复测", {}).get("通过")
        ]
        for d, v in report["档位"].items()
    }
    paired = {
        d: [
            k
            for k, r in v["练习"].items()
            if k not in retests[d]
            and not r.get("复测", {}).get("通过")
            and r.get("对侧复查", {}).get("复测", {}).get("通过")
        ]
        for d, v in report["档位"].items()
    }
    result = dict(
        配方文件=str(publish(raw)),
        两档形检组数=len(gauges),
        练习=summary,
        择窗另过=retests,
        对侧另过=paired,
    )
    result["回归"] = regression(report["档位"])

    def studio(*args):
        out, rc = main(["放样", result["配方文件"], *args, *(["--安静"] if quiet else [])])
        check(not rc and out["回位"] and not out["需要恢复"], "独立样件未回位")
        case.pids.add(out["进程"])
        case.loads.add(out["已开档"])
        return out

    if save:
        out = studio("--样件")
        check(out["回读"]["头坯"]["求值点"] == len(p), "肖像样件回读丢点")
        result.update(样件=out["样件"], 回读=out["回读"])
    if render:
        result["四角度"] = studio(
            "--出图", "--灰模", "--视角", canonical([[0, 0], reference["观察角"], [-90, 0], [0, 90]])
        )["图片"]
        result["颊宽对照"] = studio(
            "--出图",
            "--灰模",
            "--视角",
            canonical([reference["观察角"]]),
            "--定窗",
            "0",
            "-65",
            "122",
            "182",
            "--对照",
            str(publish(old)),
        )["图片"]
    if live:
        check(
            case.loads == {0} and len(case.pids) == 1, "空场景或进程变化"
        )
        report.update(方式="空场景", 进程=next(iter(case.pids)), 已开档=next(iter(case.loads)))
    report.update(输出=result, 用时秒=round(perf_counter() - start, 3))
    path = CACHE / "head-check" / (digest(report)[:16] + ".json")
    check(not path.parent.is_symlink(), "复验目录不能为链接")
    path.parent.mkdir(exist_ok=True, parents=True)
    atomic(path, report)
    return dict(**result, 证据=str(path), 用时秒=report["用时秒"])
