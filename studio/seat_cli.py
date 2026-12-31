"""Preflight and publish a reversible, multi-part seating transaction."""

import numpy as np

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.routes import vec
from morpheion_agentkit.seating import seat
from morpheion_agentkit.skinfield import unpack
from loft_payload import publish
from measure_cli import run as measure
from pose_cli import interpolate
from station import read_recipe

USAGE = "贴合 assembly.json controls.json fit.json [--扫段 步数] [--明细] 或 贴合 --示例"


def gauges(doc, request, limit):
    counts = {item["名称"]: item["形体"]["函数面"]["点数"] for item in doc["部件"]}
    masks = {}
    parts = {}
    contacts = {}
    for i, rule in enumerate(request["操作"]):
        src, dst = rule["部件"], rule["目标件"]
        masks[src] = np.flatnonzero(unpack(rule["权重"], counts[src])).tolist()
        a, b = f"源{i + 1}", f"目标{i + 1}"
        parts[a] = dict(部件=src)
        parts[b] = dict(部件=dst)
        if "目标面组" in rule:
            parts[b]["面组"] = rule["目标面组"]
        spec = dict(双方=[a, b])
        if limit:
            low, high = vec(
                rule.get("实距范围mm", [1.0e-5, rule["保留mm"] + 0.001]), 2, 1.0e4, "实距范围mm"
            )
            check(0 < low <= high, "实距范围需大于零且依次递增")
            spec.update(范围mm=[low, high])
        contacts[src] = spec
    return dict(来源=stamp(doc), 选区=parts, 贴合=contacts, 静区排除=masks)


def fit(doc, ctrl, request, *, steps=None, quiet=True, verbose=False):
    candidate, program, info = seat(doc, ctrl, request)
    out = dict(
        配方摘要=stamp(doc),
        控制摘要=stamp(ctrl),
        操作摘要=stamp(request),
        贴合=info,
        试配方摘要=stamp(candidate),
        试控制摘要=stamp(program),
    )
    reports = []
    for after, (data, actions) in enumerate(((doc, ctrl), (candidate, program))):
        scan = interpolate(data, actions, steps) if steps is not None else actions
        record, rc = measure(data, gauges(data, request, after), scan, quiet=quiet, verbose=verbose)
        reports.append(record)
    old, new = reports
    check(old["进程"] == new["进程"] and old["回位"] and new["回位"], "贴合对照进程或回位异常")
    rows = []
    for a, b in zip(old["分档"], new["分档"], strict=True):
        check(
            a["名称"] == b["名称"]
            and a["静区"] == b["静区"]
            and all(a["求值摘要"][k] == v for k, v in b["求值摘要"].items() if k not in info),
            "贴合误动了同档静区或其他部件",
        )
        rows.append(
            dict(名称=b["名称"], 间距mm={k: [a["贴合"][k]["间距mm"], b["贴合"][k]["间距mm"]] for k in info})
        )
    failures = [
        dict(构型=label, **row)
        for label, report in zip(("原件", "试件"), reports)
        for row in report["未过"]
    ]
    out.update(
        进程=old["进程"],
        回位=True,
        已开档=0,
        分档=rows,
        实测秒=[r["实测秒"] for r in reports],
        逐档区外不变=True,
        复测档数=len(rows),
        未过=failures,
        范围="直建位移，首个正向命中。保留量沿射线，实际验收按最近三角面间距。只覆盖指定复测档。",
    )
    if verbose:
        out.update(原件=old["分档"], 试件=new["分档"])
    if failures:
        return out, 2
    out.update(
        配方=str(publish(candidate)),
        控制=str(publish(program)),
        原配方=str(publish(doc)),
        原控制=str(publish(ctrl)),
    )
    return out, 0


def command(args, verbose, quiet):
    args = list(args)
    steps = None
    if "--扫段" in args:
        i = args.index("--扫段")
        check(i + 1 < len(args) and args[i + 1].isdigit(), USAGE)
        steps = int(args[i + 1])
        del args[i : i + 2]
    if args == ["--示例"]:
        from measure_accept import socket

        inputs = socket()
    else:
        check(len(args) == 3 and not any(x.startswith("--") for x in args) and args.count("-") <= 1, USAGE)
        inputs = [read_recipe(x) for x in args]
    return fit(*inputs, steps=steps, verbose=verbose, quiet=quiet)
