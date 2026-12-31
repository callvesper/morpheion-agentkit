"""Validate the original and independently rebound assembly in the same empty Blender process."""

from morpheion_agentkit.core import check
from morpheion_agentkit.imprint import imprint, difference, gauges
from morpheion_agentkit.pose import stamp
from loft_payload import publish, wire
from session_client import study
from station import read_recipe

USAGE = "定形 assembly.json controls.json strokes.json [--部件 名称] [--视窗 rulers.json] [--轮廓 outline.json] [--明细] 或 定形 --示例"


def compare(before, after, part):
    failures = []
    check(len(before["分档"]) == len(after["分档"]), "定形档数变化")
    for a, b in zip(before["分档"], after["分档"], strict=True):
        title = a["名称"]
        check(title == b["名称"] and a["面角"].keys() == b["面角"].keys(), "定形的档位或部件变化")
        check(a["笔外摘要"] == b["笔外摘要"], "定形时笔外求值变化 " + title)
        check(
            a["面序与UV摘要"] == b["面序与UV摘要"] == before["分档"][0]["面序与UV摘要"],
            "逐档回读面序或 UV 变化",
        )
        for key, frame in b["面角"].items():
            original = a["面角"][key]
            if key != part:
                check(a["求值摘要"][key] == b["求值摘要"][key], "定形牵动其他部件 " + key)
            check(
                original["四边面数"] == frame["四边面数"]
                and all(x["局部非凸面数"] == len(x["非凸面号"]) for x in (frame, original)),
                "面数不符或非凸过多无法完整比对",
            )
            extra = set(frame["非凸面号"]) - set(original["非凸面号"])
            if extra:
                failures.append(dict(名称=title, 部件=key, 原因="新增局部非凸面", 面号=sorted(extra)))
        for name, reading in a.get("视窗", {}).items():
            if reading["状态"] != b["视窗"][name]["状态"]:
                failures.append(dict(名称=title, 视窗=name, 原因="遮挡状态改变"))
    check(before["静止指纹"][part] != after["静止指纹"][part], "定形没有产生可测的静态变化")
    return failures


def run(doc, program, ops, part=None, windows=None, *, contours=None, verbose=False, quiet=True):
    result, ctrl, moved, note = imprint(doc, program, ops, part)
    name = note["部件"]
    sections = gauges(contours, {"静止", *(x["名称"] for x in program["复测"])})
    if not verbose:
        note.pop("重放笔")
        note["逐笔"] = [
            {k: r[k] for k in ("精修", "净扫量mm3", "峰移mm", "实用强度", "增角度") if k in r}
            for r in note["逐笔"]
        ]
    out = dict(
        **note,
        原配方摘要=stamp(doc),
        原控制摘要=stamp(program),
        试配方摘要=stamp(result),
        试控制摘要=stamp(ctrl),
        未过=[],
        范围="直建面原序与形态增量。仅复测指定档位，未覆盖连续路径或外部骨架。",
    )
    audits = []
    for label, recipe, model in (("原样", doc, program), ("试样", result, ctrl)):
        report, meta = study(
            dict(基准=wire(recipe), 控制=wire(model)),
            dict(
                动作=dict(
                    样件=False,
                    静帧=[],
                    定位=True,
                    面角=True,
                    视窗=windows,
                    定形=[name, moved],
                    定形轮廓=contours,
                )
            ),
            quiet,
        )
        check(
            report["回位"] and not meta["已开档"] and meta["进程"] == out.get("进程", meta["进程"]),
            "定形前后需要相同空后台并回位",
        )
        out.update(进程=meta["进程"], 已开档=0, 回位=True)
        out[label] = {
            k: report[k]
            for k in ("复测档数", "面角", "最大求值差mm", "静区峰移mm", "未过", "视窗")
            if k in report
        }
        if verbose:
            out[label]["分档"] = report["分档"]
        audits.append(report)
    out["未过"].extend(compare(*audits, name))
    if sections:
        out["轮廓"] = {}
        for a, b in zip(*(item["分档"] for item in audits), strict=True):
            title = a["名称"]
            if title not in sections:
                continue
            check("定形轮廓" in a and "定形轮廓" in b, "定形轮廓未回装")
            summary = difference(a["定形轮廓"], b["定形轮廓"])
            check(summary.keys() == {s["名称"] for s in sections[title]}, "轮廓漏读")
            out["轮廓"][title] = summary
            for key, reading in summary.items():
                if reading["缺测行"] or reading.get("超限"):
                    out["未过"].append(dict(名称=title, 轮廓=key, 原因="轮廓缺测或超限"))
        check(sections.keys() == out["轮廓"].keys(), "轮廓姿势缺测")
    out["未过"].extend(x for x in audits[0]["未过"] if "视窗" in x)
    out["未过"].extend(audits[1]["未过"])
    out.update(逐档面序与UV一致=True, 逐档笔外一致=True, 其他部件逐档一致=True)
    if out["未过"]:
        return out, 2
    out.update(
        原配方=str(publish(doc)),
        原控制=str(publish(program)),
        配方=str(publish(result)),
        控制=str(publish(ctrl)),
    )
    return out, 0


def command(args, verbose, quiet):
    args = list(args)
    check(args.count("-") <= 1, USAGE)
    kwargs = {}
    for opt, key in (("--部件", "part"), ("--视窗", "windows"), ("--轮廓", "contours")):
        if opt in args:
            ix = args.index(opt)
            check(args.count(opt) == 1 and ix + 1 < len(args), USAGE)
            value = args[ix + 1]
            kwargs[key] = value if key == "part" else read_recipe(value)
            if key != "part":
                check(type(kwargs[key]) is list and kwargs[key], "视窗和轮廓需要非空数组")
            del args[ix : ix + 2]
    if args == ["--示例"]:
        from imprint_accept import example

        values = example()
    else:
        check(len(args) == 3 and not any(k.startswith("--") for k in args), USAGE)
        values = [read_recipe(k) for k in args]
    return run(*values, **kwargs, verbose=verbose, quiet=quiet)
