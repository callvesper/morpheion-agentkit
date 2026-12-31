"""Exercise the full receipt chain through the same entry points as the command line."""

from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import plan, stamp
from morpheion_agentkit.review_data import checked, read_file
from loft_payload import read
from review_accept import returns
from retention_cli import command
from topology_cli import recall
from review_cli import recall as lookup


def verify(quiet=True, desktop=False):
    dense, source = returns(quiet)
    pid = dense["进程"]
    original = recall(dense["拓扑码"])
    results = {}
    output = dict(进程=pid, 回位=True, 已开档=0, 结果=results)
    for name, prior in source.items():
        code = prior["回传码"]
        b = lookup(code)
        study = [code, "--角下限", "24", "--扫段", "4", "--定位", "--法向上限", "5"]
        if desktop and name == "细节":
            study.extend(["--桌面", "--半径", "4"])
        out, status = command(study, True, quiet)
        check(
            not status and not out["未过"] and out["回位"] and not out["已开档"] and out["进程"] == pid,
            "补点回装失败",
        )
        record = checked(read_file(out["定位文件"]))
        action = out["实际求值"]
        note = out["补点"]
        check(
            note["保护回投峰差mm"] == 0
            and action["保护点求值差mm"] < 0.001
            and note["超差点数"] == 0
            and note["最小范围已证"]
            and action["复测档数"] == 9
            and action["双向峰差mm"] < 0.001
            and action["保留点峰差mm"] < 0.001
            and action["法向缺测"] == 0,
            "补点计算与实际形差或保护不符",
        )
        check(out["原笔摘要"] == b["原笔"] and out["原回投峰差mm"] == b["峰差mm"], "密网原笔不一致")
        if name == "平缓":
            check(
                note["新增点数"] == 0 and all(out[k] == prior[k] for k in ("控制", "配方", "定位文件")),
                "无需补点时原回传有变化",
            )
        else:
            check(
                record["类型"] == "补点"
                and record["回传码"] == code
                and record["补点摘要"] == out["建议摘要"]
                and out["选区数"] == len(out["选区"]) == 6
                and note["补点后最小角度"] >= 24,
                "定位文件或角度不符",
            )
            added = note["补点序列"]
            names = record["点组"]
            kept = names["密网"]["必留中点"]
            for k, v in names["补点网"].items():
                check([added[i - note["原点数"]] for i in v] == names["密网"][k], "定位点号变化")
            if name == "细节":
                check(
                    len(kept) == 35
                    and added
                    and len(added) == 57
                    and note["连通区数"] == 11
                    and note["省下点数"] == 143
                    and note["回投峰差mm"] < b["峰差mm"],
                    "细节连接区或损失不符",
                )
            else:
                check(
                    kept == [518]
                    and len(added) == 3
                    and not b["点组"]["回传超差"]
                    and out["原保护回投峰差mm"] > 1e-8,
                    "保护点与一般超差混淆",
                )
        if "视口" in out:
            ui = out["视口"]
            check(
                ui["机位一致"]
                and ui["选区还原"]
                and ui["源件未变"]
                and ui["峰点"] == {"密网带笔": 606, "补点网": 482},
                "桌面点号不符",
            )
            output["视口"] = ui
        doc, ctrl = (read(Path(out[k]).stem) for k in ("配方", "控制"))
        check(stamp(doc) == out["建议摘要"], "建议与交付不符")
        plan(doc, ctrl)
        before, rc = command(["--撤回", code])
        check(not rc and before["已撤回补点"], "撤回未完成")
        for label, field, key in (
            ("原始输入", "配方", original["来源"]),
            ("原始输入", "控制", original["原控制"]),
            ("密网试笔前", "配方", original["结果"]),
            ("密网试笔前", "控制", original["控制"]),
            ("密网原笔", "配方", b["原笔"]),
        ):
            check(
                Path(before[label][field]).stem == key and stamp(read(key)) == key, "撤回文件内容不一致"
            )
        results[name] = {
            k: note[k]
            for k in (
                "连通区数",
                "必留点数",
                "额外过渡点数",
                "新增点数",
                "省下点数",
                "回投峰差mm",
                "保护回投峰差mm",
                "补点后最小角度",
            )
        }
        results[name].update(实际形差mm=action["双向峰差mm"], 复测档数=action["复测档数"], 撤回一致=True)
    code = source["细节"]["回传码"]
    for option in (["--增点上限", "56"], ["--法向上限", "0.05"]):
        failed, rc = command([code, "--角下限", "24", "--定位", *option], False, quiet)
        check(
            rc == 2 and failed["未过"] and not any(k in failed for k in ("配方", "控制", "定位文件")),
            "超限仍交付",
        )
        if "进程" in failed:
            check(failed["回位"] and failed["进程"] == pid and not failed["已开档"], "拒收未回位")
        check(
            command(["--撤回", code])[0]["密网原笔"]["配方"].endswith(lookup(code)["原笔"] + ".json"),
            "拒收后失去原笔",
        )
    output.update(限额拒收=True, 法向拒收=True, 拒收可撤回=True)
    output["多区弧片"] = disjoint(quiet, pid)
    output["多级"] = layered(quiet, pid, desktop)
    return output


def disjoint(quiet, pid):
    """Six disjoint candidate patches. Treating them as one search exhausts the budget."""
    from morpheion_agentkit.routes import canonical
    from morpheion_agentkit.retention import material_pairs
    from series_cli import command as stroke
    from topology_accept import grid
    from topology_cli import command as topology, replay

    centers = [61 * 6 + i for i in (5, 15, 25, 35, 45, 55)]
    edits = [dict(操作="细分", 定位=k, 半径=2.4, 保面=True) for k in centers]
    source, status = topology([canonical(grid(61, 13, 0.0)), canonical(edits), "--回装"], False, quiet)
    check(not status and source["进程"] == pid and source["回位"], "多区弧片准备失败")
    code = source["拓扑码"]
    points = material_pairs(replay(code))
    controls = [dict(定位=points[k, k + 1], 法向=0.007) for k in centers]
    trial, status = stroke(
        [source["配方"], canonical([dict(半径=1.21, 控点=controls)]), "--回装"], False, quiet
    )
    check(not status and trial["进程"] == pid and trial["回位"], "六区原笔失败")
    old, status = topology(["--回传", code, trial["配方"], "--定位"], False, quiet)
    check(status == 2 and "配方" not in old and old["回传"]["超差点数"] == 6, "六区笔未按预期超限")
    out, status = command([old["回传码"], "--增点上限", "90", "--角下限", "24", "--定位"], True, quiet)
    a = out["补点"]
    check(
        not status
        and out["进程"] == pid
        and out["回位"]
        and not out["已开档"]
        and a["必留点数"] == a["连通区数"] == 6
        and a["新增点数"] == 90
        and a["已验组合数"] < 400
        and out["实际求值"]["双向峰差mm"] <= 0.001
        and "控制" not in out
        and out["未覆盖"] == ["未指定动作，仅静止"],
        "未能独立完成多区补点",
    )
    refused, status = command([old["回传码"], "--增点上限", "89", "--角下限", "24"], False, quiet)
    check(status == 2 and "上限" in refused["未过"][0] and "配方" not in refused, "多区预算未全局执行")
    return dict(
        连通区数=a["连通区数"],
        新增点数=a["新增点数"],
        完整增点=a["完整密网增点数"],
        已验组合数=a["已验组合数"],
        原峰差mm=out["原回投峰差mm"],
        回投峰差mm=a["回投峰差mm"],
        实际形差mm=out["实际求值"]["双向峰差mm"],
        最小角度=a["补点后最小角度"],
        全局限额拒收=True,
    )


def layered(quiet, pid, desktop):
    args = ["--示例", "多级", "--角下限", "24", "--扫段", "4", "--法向上限", "5", "--定位"]
    if desktop:
        args.extend(["--桌面", "--半径", "2"])
    out, rc = command(args, True, quiet)
    check(not rc and not out["未过"] and out["回位"] and not out["已开档"] and out["进程"] == pid,
          "多级试片回装失败")
    a, live = out["补点"], out["实际求值"]
    b = lookup(out["回传码"])
    t = recall(b["拓扑码"])
    check(
        a["加密层数"] == 2 and a["新增点数"] == 13 and a["完整密网增点数"] == 244
        and a["补点层级"].count(2) == 2 and a["免补原待修点数"] == 22
        and a["材料面内峰差mm"] <= .001 and a["补点后最小角度"] >= 24
        and live["复测档数"] == 9 and live["双向峰差mm"] <= .001
        and live["保护点求值差mm"] == live["保留点峰差mm"] == live["法向缺测"] == 0,
        "多级最小解、实际形差或保护不符",
    )
    record = checked(read_file(out["定位文件"]))
    groups = record["点组"]
    check(record["加密层数"] == 2 and sorted(groups["密网"]["必留中点"]) == a["必留点"],
          "多级定位与必留点不符")
    for key, values in groups["补点网"].items():
        check([a["补点序列"][i - a["原点数"]] for i in values] == groups["密网"][key],
              "多级补点编号不符")
    if desktop:
        view = out["视口"]
        check(all(view[k] for k in ("机位一致", "选区还原", "源件未变")), "多级桌面复查失败")
    check(stamp(read(Path(out["配方"]).stem)) == out["建议摘要"], "多级配方不符")
    refused, code = command([out["回传码"], "--角下限", "24", "--增点上限", "12"], False, quiet)
    check(code == 2 and "上限" in refused["未过"][0] and "配方" not in refused, "多级预算未拒收")
    before, rc = command(["--撤回", out["回传码"]])
    check(not rc and before["已撤回补点"], "多级补点无法撤回")
    for name, field, digest in (
        ("原始输入", "配方", t["来源"]), ("原始输入", "控制", t["原控制"]),
        ("密网试笔前", "配方", t["结果"]), ("密网试笔前", "控制", t["控制"]),
        ("密网原笔", "配方", b["原笔"]),
    ):
        check(Path(before[name][field]).stem == digest == stamp(read(digest)), "多级原件变化")
    return dict(
        新增点数=a["新增点数"], 免补原待修点数=a["免补原待修点数"], 组合数=a["已验组合数"],
        实际形差mm=live["双向峰差mm"], 复测档数=live["复测档数"], 限额拒收=True, 撤回一致=True,
        **(dict(视口=out["视口"]) if desktop else {}),
    )
