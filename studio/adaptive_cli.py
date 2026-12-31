"""Bounded brush comparison. Only a passing, reproducible recipe is returned."""

import numpy as np

from morpheion_agentkit.adaptive import Trial, verify_live
from morpheion_agentkit.atelier import change, component, components
from morpheion_agentkit.banding import compare, selections
from morpheion_agentkit.core import check
from morpheion_agentkit.loft import build
from morpheion_agentkit.strain import LIMITS
from loft_payload import publish
from region_cli import evaluate, independent
from session_client import study
from station import read_recipe

USAGE = "自适应 配方 --笔 points.json [--部件 名称] [--标尺 grid.json] [--回装] [--明细]"


def help_text():
    return dict(
        用法=USAGE,
        快速体验="自适应 --示例 --回装",
        示例=dict(半径=12, 控点=[dict(定位=150, 法向=0.2), dict(定位=160, 法向=0.2)], 保护=[180]),
        输入="未加厚的独立函数面。半径是上限，单位毫米。1–16 个控点指定法向、位移或目标，可锁定至多 32 个点。",
        定位="同向推拉试算可达保护点附近的缓冲。--回装 --明细 给出保护邻圈，加 --标尺 后可在原面按格纹选点。",
        返回="成功给带网格指纹的重放配方，源配方不变。超限、缺测或回装风险返回 2。参数或输入错误返回 1。",
        口径="同一原网格测边、面积、主伸缩、折角、曲率、过冲和同向笔反推。格纹过线按代价换案，缺测停下。回装另查真实三角面、自交和组合件间交叉。超过 3° 的增角仍需目检。",
        预筛限值=LIMITS,
    )


def compact(row):
    return {
        k: row[k]
        for k in (
            "参数",
            "折角差度",
            "增角度",
            "曲率差每mm",
            "主伸缩比",
            "过冲比",
            "反向峰移mm",
            "超限",
        )
        if k in row
    }


def run(raw, pen, name=None, windows=None, live=False, verbose=False, quiet=True):
    item = component(raw, name)
    name = item["名称"]
    check("函数面" in item["形体"] and not item.get("厚度"), "自适应使用未加厚的函数面")
    base, _ = build(item["形体"])
    trial = Trial(base, pen)
    info, q, _ = trial.search()
    result = dict(
        部件名=name,
        试算数=len(info["试算"]),
        合格数=info["合格数"],
        半径上限mm=trial.radius,
        控点=[i for i, _ in trial.picks],
        保护点=trial.recipe["保护"],
        原笔={
            k: info["原笔"][k] for k in ("折角差度", "过冲比", "反向峰移mm", "超限") if k in info["原笔"]
        },
    )
    if verbose:
        result.update(采样=info["采样"], 原笔=info["原笔"], 逐案=info["试算"], 限值=LIMITS)
    row = info.get("选择")
    if "重放笔" not in info:
        if row:
            result["最低代价未过"] = row
        result["拒绝"] = list(dict.fromkeys(x for r in info["试算"] for x in r["超限"]))
        return result, 2
    risk = []

    def record(meta, report):
        check(
            meta["已开档"] == 0 and meta["进程"] == result.get("进程", meta["进程"]) and report["回位"],
            "回装进程变化",
        )
        result.update(进程=meta["进程"], 已开档=0, 回位=True)
        risk.extend(report["提示"])

    def actual(part):
        v, f, report = evaluate(dict(部件=[part]), quiet)
        record(report, report)
        return v, f

    previous = actual(item) if live else (base["v"], base["f"])
    candidates = sorted((r for r in info["试算"] if not r["超限"]), key=lambda r: r["代价"])
    rejected = []
    for index, candidate in enumerate(candidates):
        if index:
            row, q, _ = trial.solve(candidate["参数"])
            check(row == candidate, "候选复验读数变化")
        else:
            check(row == candidate, "候选顺序变化")
        stroke = trial.pen(row, q)
        new = change(raw, name, [("加笔", stroke)])
        updated = component(new, name)
        moved, notes = build(updated["形体"])
        check(np.array_equal(moved["v"], trial.expanded(q)), "试算与重放点位不一致")
        risk.extend(hint for entry in notes["修形"] for hint in entry.get("提示", []))
        current = moved["v"], moved["f"]
        if live:
            current = actual(updated)
            measured = verify_live(trial, q, previous, current)
            risk.extend(measured["超限"])
            result["回装"] = measured
        if windows is None:
            break
        reports = compare(*current, windows, previous, locate=verbose)
        if verbose and live:
            result["选区"] = selections(reports, previous)
        short = [
            dict(
                名称=r["名称"],
                新增度每mm=[(r[k]["新增"] or {}).get("峰值度每mm") for k in ("横带", "竖带")],
                缺测=r["缺测"],
                超限=r.get("超限", []),
            )
            for r in reports
        ]
        result["格纹"] = reports if verbose else short
        risk.extend(r["名称"] + "格纹缺测" for r in reports if r["缺测"])
        if risk:
            break
        hits = [r for r in short if r["超限"]]
        if not hits:
            break
        rejected.append(dict(参数=row["参数"], 超限窗=hits))
        if index + 1 == len(candidates):
            risk.append("全部候选均超过格纹限值")
    if rejected:
        result["格纹淘汰数"] = len(rejected)
        if verbose:
            result["格纹淘汰"] = rejected
    if live and not risk and len(components(new)) > 1:
        assembly, meta = study(new, "回装", quiet)
        record(meta, assembly)
        result.update(组合件数=len(assembly["部件"]), 交叉对=sum(p["交叉对"] for p in assembly["部件间"]))
    if not live:
        result["待查"] = "离线结果。回装另验求值点、自交与部件交叉。"
    if risk:
        result["拒绝"] = list(dict.fromkeys(risk))
        result["未过方案"] = row
        return result, 2
    if row["增角度"] > 3 or (live and any(r["增角度"] > 3 for r in measured["实测"])):
        result["目检"] = "局部增角超过 3°，请复看折角峰点和邻面"
    if verbose:
        result["选择"] = row
    else:
        result["选择"] = dict(
            compact(row),
            峰移mm=row["峰移mm"],
            最大目标误差mm=row["最大目标误差mm"],
            保护峰移mm=row["保护峰移mm"],
            界外峰移mm=row["界外峰移mm"],
        )
        if live:
            actual_rows = measured.pop("实测")
            measured.update(
                最大折角差度=max(r["折角差度"] for r in actual_rows),
                峰移mm=max(r["峰移mm"] for r in actual_rows),
            )
    result["配方"] = str(publish(new))
    if verbose:
        result["重放笔"] = stroke
        result["落点"] = trial.report(q, row)["控点"]
    return result, 0


def command(args, verbose, quiet):
    check(args, USAGE)
    if args[0] == "--示例":
        from adaptive_accept import specimen
        from batch_accept import gauges

        check(args[1:] in ([], ["--回装"]), "自适应 --示例 [--回装] [--明细]")
        item, pen = specimen(skew=0.6)
        raw = dict(部件=[item])
        result, rc = run(raw, pen, windows=gauges(), live=len(args) > 1, verbose=verbose, quiet=quiet)
        return dict(起点=str(publish(raw)), 笔=pen, **result), rc
    path, *flags = args
    opts = {}
    while flags:
        key = flags.pop(0)
        check(
            key in ("--部件", "--标尺", "--笔", "--回装")
            and key not in opts
            and (key == "--回装" or flags),
            USAGE,
        )
        opts[key] = flags.pop(0) if key != "--回装" else True
    check("--笔" in opts and [path, *opts.values()].count("-") <= 1, USAGE)
    windows = read_recipe(opts["--标尺"]) if "--标尺" in opts else None
    if "--标尺" in opts:
        check(isinstance(windows, list) and windows, "需要非空格纹窗口数组")
    return run(
        independent(read_recipe(path)),
        read_recipe(opts["--笔"]),
        opts.get("--部件"),
        windows,
        opts.get("--回装", False),
        verbose,
        quiet,
    )
