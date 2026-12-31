"""Local material-space feature checks, optionally on Blender readback."""

import numpy as np
from morpheion_agentkit.atelier import component
from morpheion_agentkit.core import check
from morpheion_agentkit.landform import inspect
from morpheion_agentkit.loft import build
from morpheion_agentkit.packet import surface_id, ticket
from region_cli import evaluate, independent
from station import read_recipe

USAGE = "细检 配方 --点 点号或固定点号数组 --半径 mm [--部件 名称] [--适配 | --尺度 '[3,5,7]'] [--阈值 mm] [--对照 原配方] [--回装] [--明细]"


def diagnose(raw, k, radius, *, name=None, previous=None, live=False, verbose=False, quiet=True, **options):
    meta = {}

    def read(doc):
        item = component(doc, name)
        check(not item.get("厚度"), "请指定未加厚的单层网格")
        m, _ = build(item["形体"])
        if live:
            p, f, r = evaluate(dict(部件=[item]), quiet)
            check(r["进程"] == meta.get("进程", r["进程"]) and r["回位"] and not r["已开档"], "回装进程变化")
            check(p.shape == m["v"].shape and np.max(abs(p - m["v"])) < 0.0002, "求值面与配方点序不符")
            meta.update(进程=r["进程"], 回位=True, 已开档=0)
            if r["提示"]:
                meta.setdefault("求值提示", []).extend(r["提示"])
            m = dict(m, v=p, 求值三角面=f)
        return m

    current = read(raw)
    base = read(previous) if previous is not None else current
    check(
        current["v"].shape == base["v"].shape
        and all(np.array_equal(current[k], base[k]) for k in ("f", "e")),
        "对照需要同点序、同面连接的配方",
    )
    result = inspect(
        base, k, radius, other=None if previous is None else current["v"], verbose=verbose, **options
    )
    result.update(来源="Blender求值点、配方连接" if live else "离线网格", **meta)
    if live:
        result["选区"] = []
        stamp = surface_id(current["v"], current["求值三角面"])
        for row in result["尺度"]:
            pair = row.get("同点", {})
            now = row["现状"]
            if now.get("形状中心") is not None:
                result["选区"].append(
                    ticket(
                        "细检",
                        f"{now['峰型']} · {row['半径mm']:.3f} mm",
                        stamp,
                        sorted(set([now["峰点"], now["形状中心"]])),
                    )
                )
            if pair.get("新增超限点"):
                result["选区"].append(
                    ticket(
                        "细检",
                        f"新增超限 · {row['半径mm']:.3f} mm",
                        stamp,
                        pair["新增点号"],
                        pair["新增超限点"] - len(pair["新增点号"]),
                    )
                )
            if pair.get("疑似转移"):
                result["选区"].append(
                    ticket(
                        "细检",
                        f"疑似转移 · {row['半径mm']:.3f} mm",
                        stamp,
                        pair["转移点号"],
                        pair["转移点数"] - len(pair["转移点号"]),
                    )
                )
        if not verbose:
            result["选区数"] = len(result.pop("选区"))
    if not verbose:
        result.pop("中心分档")
    return result, 2 if result["缺测"] or result["疑似转移"] or result.get("新增超限项") or meta.get(
        "求值提示"
    ) else 0


def command(args, verbose, quiet):
    check(args, USAGE)
    if args[0] == "--曲面":
        from fair_cli import command as fair_command

        return fair_command(args[1:])
    if args[0] == "--弦高":
        from chord_cli import command as chord_command

        return chord_command(args[1:], verbose)
    args = args.copy()
    check(args.count("--适配") <= 1, "重复指定适配")
    adapt = "--适配" in args
    if adapt:
        args.remove("--适配")
    check(args and not (adapt and "--尺度" in args), USAGE)
    if args[0] == "--示例":
        from precision_accept import sample

        check(
            len(args) in (1, 2, 3) and (len(args) < 3 or (args[1] != "--回装" and args[2] == "--回装")),
            "细检 --示例 [凹沟 | 凸脊 | 台阶 | 波纹 | 短折 | 圆柱 | 平顺 | 转移] [--回装]",
        )
        live = "--回装" in args
        kind = args[1] if len(args) > 1 and args[1] != "--回装" else "凹沟"
        prev = sample() if kind == "转移" else None
        raw = sample(offset=4) if prev is not None else sample(kind, angle=23)
        return diagnose(raw, 3280, 8, previous=prev, live=live, verbose=verbose, quiet=quiet, adapt=adapt)
    source, *flags = args
    opts = {}
    while flags:
        flag = flags.pop(0)
        check(
            flag in ("--点", "--半径", "--部件", "--尺度", "--阈值", "--对照", "--回装")
            and flag not in opts
            and (flags or flag == "--回装"),
            USAGE,
        )
        opts[flag] = flags.pop(0) if flag != "--回装" else True
    check("--点" in opts and "--半径" in opts and args.count("-") <= 1, USAGE)
    point = opts["--点"].strip()
    return diagnose(
        independent(read_recipe(source)),
        read_recipe(point) if point.startswith("[") else int(point),
        float(opts["--半径"]),
        name=opts.get("--部件"),
        previous=independent(read_recipe(opts["--对照"])) if "--对照" in opts else None,
        threshold=float(opts.get("--阈值", 0.01)),
        adapt=adapt,
        scales=read_recipe(opts["--尺度"]) if "--尺度" in opts else None,
        live="--回装" in opts,
        verbose=verbose,
        quiet=quiet,
    )
