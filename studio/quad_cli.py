"""Trial-only correction and same-case Blender readback of explicit linear morphs."""

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.quad_relief import adjust
from loft_payload import publish, wire
from session_client import study
from station import read_recipe

USAGE = (
    "顺角 assembly.json controls.json requests.json [--回装 [--视窗 rulers.json]] [--明细] 或 顺角 --示例 [--回装]"
)


def compare(first, last):
    check(first["静止指纹"] == last["静止指纹"], "静止面发生变化")
    check(len(first["分档"]) == len(last["分档"]), "复测档数发生变化")
    failed = []
    for a, b in zip(first["分档"], last["分档"]):
        check(a["名称"] == b["名称"] and a["面角"].keys() == b["面角"].keys(), "控制档位变化")
        if b["名称"] == "静止":
            check(a["求值摘要"] == b["求值摘要"], "静止求值发生变化")
        for name, r in b["面角"].items():
            old = a["面角"][name]
            check(old["四边面数"] == r["四边面数"], "原面数量发生变化")
            check(all(len(x["非凸面号"]) == x["局部非凸面数"] for x in (old, r)), "非凸面过多无法完整比对")
            new = set(r["非凸面号"]) - set(old["非凸面号"])
            if new:
                failed.append(dict(名称=b["名称"], 部件=name, 原因="新增局部非凸面", 面号=sorted(new)))
    return failed


def run(doc, control, requests, live, verbose, quiet, windows=None):
    proposal, reports = adjust(doc, control, requests)
    out = dict(
        原控制摘要=stamp(control),
        试算摘要=stamp(proposal),
        顺角=reports,
        未过=[],
        范围="区间检查只覆盖单个线性形态的四边面角。三角面、穿插和混合姿势只在给定档回装。",
    )
    if not live:
        return dict(**out, 未覆盖=["仅试算。加 --回装 才能取得控制配方"]), 0
    measured = []
    for label, program in (("原控", control), ("试算", proposal)):
        report, meta = study(
            dict(基准=wire(doc), 控制=wire(program)),
            dict(动作=dict(样件=False, 静帧=[], 定位=True, 面角=True, 视窗=windows)),
            quiet,
        )
        check(
            not meta["已开档"] and report["回位"] and meta["进程"] == out.get("进程", meta["进程"]),
            "回装未复位",
        )
        out.update(进程=meta["进程"], 已开档=0, 回位=True)
        out[label] = {k: report[k] for k in ("复测档数", "面角", "最大求值差mm", "静区峰移mm", "未过")}
        if windows is not None:
            out[label]["视窗"] = report["视窗"]
        if verbose:
            out[label].update(分档=report["分档"])
        measured.append(report)
    first, last = measured
    out["未过"].extend(compare(first, last))
    if windows is not None:
        out["未过"].extend(x for x in first["未过"] if "视窗" in x)
        for title, views in first["视窗"].items():
            for name, reading in views.items():
                if last["视窗"][title][name]["状态"] != reading["状态"]:
                    out["未过"].append(dict(名称=title, 视窗=name, 原因="可见与遮挡状态改变"))
    out["未过"].extend(last["未过"])
    if out["未过"]:
        return out, 2
    out.update(原控制=str(publish(control)), 控制=str(publish(proposal)))
    return out, 0


def command(args, verbose, quiet):
    args = list(args)
    live = "--回装" in args
    if live:
        args.remove("--回装")
    windows = None
    check(args.count("-") <= 1, USAGE)
    if "--视窗" in args:
        i = args.index("--视窗")
        check(live and i + 1 < len(args) and args.count("--视窗") == 1, USAGE)
        windows = read_recipe(args[i + 1])
        check(type(windows) is list and windows, "视窗需要非空标尺数组")
        del args[i : i + 2]
    if args == ["--示例"]:
        from quad_accept import example

        return run(*example(), live, verbose, quiet, windows)
    check(len(args) == 3 and args.count("-") <= 1 and not any(k.startswith("--") for k in args), USAGE)
    return run(*map(read_recipe, args), live, verbose, quiet, windows)
