"""Run a same-view geometry check on passive or Blender-evaluated inputs."""

from station import read_recipe
from region_cli import independent, evaluate
from morpheion_agentkit.atelier import component
from morpheion_agentkit.loft import build
from morpheion_agentkit.banding import compare, selections
from morpheion_agentkit.core import check

USAGE = "格纹 配方 --标尺 window.json [--部件 名称] [--对照 旧配方] [--回装] [--明细]"


def command(args, verbose, quiet):
    check(args, USAGE)
    path, *flags = args
    opts = {}
    while flags:
        op = flags.pop(0)
        check(
            op in ("--标尺", "--对照", "--部件", "--回装") and op not in opts and (op == "--回装" or flags),
            USAGE,
        )
        opts[op] = flags.pop(0) if op != "--回装" else True
    check("--标尺" in opts and [path, *opts.values()].count("-") <= 1, USAGE)
    meta = {}
    live = opts.get("--回装")

    def read(filename, label="求值提示"):
        raw = independent(read_recipe(filename))
        item = component(raw, opts.get("--部件"))
        check(not item.get("厚度"), "格纹检查选择未加厚的单层主体")
        if live:
            p, f, info = evaluate(dict(部件=[item]), quiet)
            check(
                info["已开档"] == 0 and info["进程"] == meta.get("进程", info["进程"]) and info["回位"],
                "后台变化",
            )
            if info["提示"]:
                meta[label] = info["提示"]
            meta.update(进程=info["进程"], 已开档=0, 回位=True)
            return p, f
        m, _ = build(item["形体"])
        return m["v"], m["f"]

    current = read(path)
    old = read(opts["--对照"], "对照提示") if "--对照" in opts else None
    report = compare(*current, read_recipe(opts["--标尺"]), old, locate=verbose)
    if verbose and live:
        meta["选区"] = selections(report, current)
    if not verbose:
        for row in report:
            for key in ("横带", "竖带"):
                row[key] = {k: v["峰值度每mm"] if v else None for k, v in row[key].items()}
    risk = "求值提示" in meta or any(r["缺测"] or r.get("超限") for r in report)
    return dict(
        口径="首交面两尺度截面转角差的同行中位数，单位度/毫米。新增是同位置绝对量增加。自然褶影和遮挡换层需另看。",
        来源="Blender求值" if live else "离线网格",
        窗口=report,
        **meta,
    ), 2 if risk else 0
