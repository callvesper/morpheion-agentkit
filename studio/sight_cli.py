from station import read_recipe
from region_cli import independent
from session_client import study
from morpheion_agentkit.core import check
from morpheion_agentkit.sight import prepare

USAGE = "视窗 assembly.json --标尺 view.json [--对照 旧配方] [--明细]"


def command(args, verbose, quiet):
    check(
        len(args) in (3, 5)
        and args[1] == "--标尺"
        and (len(args) == 3 or args[3] == "--对照")
        and args.count("-") <= 1,
        USAGE,
    )
    specs = read_recipe(args[2])
    previous = args[4:]
    out = {}
    rc = 0
    for label, path in zip(("现状", "对照"), [args[0], *previous]):
        source = independent(read_recipe(path))
        prepare(specs, [i["名称"] for i in source["部件"]])
        report, meta = study(source, dict(视窗=specs), quiet)
        check(
            report["回位"] and meta["已开档"] == 0 and meta["进程"] == out.get("进程", meta["进程"]),
            "视窗后台状态变化",
        )
        out.update(进程=meta["进程"], 已开档=0, 回位=True)
        data = report["窗口"]
        if any(row["状态"] not in ("可见", "遮挡") or row["边界截到目标"] for row in data.values()):
            rc = 2
        if not verbose:
            data = {
                k: {
                    a: q[a]
                    for a in ("状态", "可见面积mm2", "最大连续宽高mm", "左轮廓至目标mm", "边界截到目标")
                }
                for k, q in data.items()
            }
        if not verbose:
            for key, row in data.items():
                if "窗型" in report["窗口"][key]:
                    row.update(
                        {k: report["窗口"][key][k] for k in ("窗型", "口径", "取样列", "可见列", "覆盖列")}
                    )
        out[label] = data
    out["口径"] = (
        "逐格实测首交，宽高为最长连续采样段。左缘距离为未截断行的最小、中位、最大值。只测主体几何，不计透明度。"
    )
    return out, rc
