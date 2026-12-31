"""Live, independently sampled peaks on a curved pad, a contact and a rotating block."""

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.routes import canonical
from topology_cli import command as topology
from review_cli import command
from pose_accept import example as blocks, block
from topology_accept import example


def verify(quiet=True, desktop=False):
    first, status = topology(["--示例", "段中", "--回装"], False, quiet)
    pid = first["进程"]
    check(not status and first["回位"] and not first["已开档"], "段中试片未回位")

    def test(args, rc=0):
        result, code = command(args, True, quiet)
        check(
            code == rc and pid == result["进程"] and result["回位"] and not result["已开档"],
            "追峰状态或回位不符",
        )
        return result

    t = first["拓扑码"]
    focus = [t, "--扫段", "16", "--峰值", "全部"]
    trial = test([*focus, "--追峰", "--密采"])
    log = trial["追峰"]
    ref = log["密采对照"]
    fixed = test(focus)
    check(
        ref["实际求值"]["分档"] == fixed["实际求值"]["分档"]
        and ref["对照"] == fixed["对照"]
        and ref["同档一致"]
        and log["成本"]["不同档数"] == 6
        and ref["成本"]["不同档数"] == 17
        and ref["追峰"]["漏峰项目数"] == 0
        and ref["同预算等分"]["漏峰项目数"] >= 2,
        "固定扫段参照或组数有误",
    )
    for key in ("形差", "法向"):
        check(
            ref["首轮"]["全程"][key]["漏峰"] and trial["对照"][key]["档位"] == "段1·11/16",
            "未找到档间峰值",
        )
    reserved = test([*focus, "--追峰", "--分段", "--密采"])
    check(
        reserved["对照"] == trial["对照"] and reserved["实际求值"]["分档"] == trial["实际求值"]["分档"]
        and reserved["追峰"]["密采对照"]["间距同档一致"],
        "分段模式改变了同档测量或姿势复查码",
    )
    no_ref = test([*focus, "--追峰"])
    check(
        no_ref["实际求值"] == trial["实际求值"]
        and no_ref["对照"] == trial["对照"]
        and no_ref["追峰"]["加测记录"] == log["加测记录"]
        and "密采对照" not in no_ref["追峰"]
        and no_ref["未覆盖"],
        "追峰依赖参照数据或未说明档间风险",
    )
    summary = dict(
        进程=pid,
        回位=True,
        已开档=0,
        追峰档数=log["成本"]["不同档数"],
        密采档数=ref["成本"]["不同档数"],
        追峰与固定同档一致=True,
        追峰漏项=ref["追峰"]["漏峰项目数"],
        同预算等分漏项=ref["同预算等分"]["漏峰项目数"],
        峰档={k: v["档位"] for k, v in trial["对照"].items()},
    )
    for key, row in trial["对照"].items():
        show = desktop and key == "法向"
        revisit = test([row["复查码"], *(["--桌面"] if show else [])])
        check(revisit["复现一致"] and revisit["对照"][key] == row, "追峰档位复查不一致")
        if show:
            view = revisit["视口"]
            check(
                view["复现并还原"]
                and view["机位一致"]
                and view["灰模差异"]["像素数"] == 758400
                and min(view["灰模差异"]["各网取样次数"]) >= view["灰模差异"]["连续一致次数"] == 3,
                "追峰姿势与灰模对照错误",
            )
            summary.update(视口=view)
    gated = [t, "--追峰", "--扫段", "16", "--法向上限", "0.5228"]
    negative = test([*gated, "--加测上限", "0", "--密采"], 2)
    check(
        negative["追峰"]["密采对照"]["漏检异常档"] == ["段1·11/16"]
        and all(issue["范围"] == "密采" for issue in negative["未过"]),
        "独立密采发现的超限未阻止通过",
    )
    check(test(gated, 2)["未过"][0]["名称"] == "段1·11/16", "追峰未拦截档间超限")
    summary.update(密采补拦超限=True, 独立追峰拦截=True)
    # Contact occurs only between the reference key poses.
    doc, part, ops, pens, ctrl = example("段中")
    doc["部件"][1] = block("触块", [0.1, 0.2, 1.5]).recipe()[0]
    ctrl["来源"] = stamp(doc)
    contact, rc = topology(
        [
            canonical(doc),
            canonical(ops),
            "--笔",
            canonical(pens),
            "--部件",
            part,
            "--控制",
            canonical(ctrl),
        ],
        False,
        quiet,
    )
    check(not rc and contact["进程"] == pid, "接触试样关键档已穿插")
    collision = test([contact["拓扑码"], "--追峰", "--扫段", "16", "--密采", "--加测上限", "0"], 2)
    check(any(v.get("交叉") and v.get("范围") == "密采" for v in collision["未过"]), "未发现档间穿插")
    summary["密采补拦交叉档"] = collision["追峰"]["密采对照"]["漏检异常档"]

    doc, ctrl = blocks()
    rot, rc = topology(
        [
            canonical(doc),
            canonical([dict(操作="细分", 全部=True, 保面=True)]),
            "--部件",
            "乙",
            "--控制",
            canonical(ctrl),
        ],
        False,
        quiet,
    )
    check(not rc and rot["进程"] == pid, "转轴试样未回位")
    curved = test([rot["拓扑码"], "--追峰", "--扫段", "32", "--密采", "--峰值", "全部"])
    all_frames = curved["追峰"]["密采对照"]
    check(all_frames["成本"]["不同档数"] == 65 and all_frames["同档一致"], "长动作分批缺档")
    mid = test([rot["拓扑码"], "--档", "段2·16/32", "--扫段", "32"])
    pose = mid["对照"]["法向"]
    check(
        test([pose["复查码"]])["复现一致"] and pose["旋转度"] == {"乙": [1.5, 2.0, 2.5]},
        "长动作转轴复现不一致",
    )
    summary.update(分批密采档数=65, 转角中间档=pose["旋转度"])
    summary["分段接触"] = crossings(quiet, pid)
    return summary


def crossings(quiet, pid):
    """Translate a block across a fixed surface, then repeat with an offset near miss."""
    from morpheion_agentkit.pose import sparse
    import numpy as np

    result = {}
    for tag, y in (("滑越", .25), ("错开", 2.25)):
        a = block("固定", [0., 0., 0.])
        b = block("移动", [9.2, y, .12])
        p = np.asarray(b.points)
        doc = dict(部件=[a.recipe()[0], b.recipe()[0]])
        ctrl = dict(
            来源=stamp(doc), 主件="固定", 转轴={},
            形态={"滑动": {"移动": sparse(p, p - [12., 0, 0])}},
            复测=[dict(名称="终点", 形态={"滑动": 1.})],
        )
        source, rc = topology([
            canonical(doc), canonical([dict(操作="细分", 全部=True, 保面=True)]),
            "--部件", "固定", "--控制", canonical(ctrl),
        ], False, quiet)
        check(not rc and source["进程"] == pid, "滑越关键档异常")
        args = [source["拓扑码"], "--追峰", "--扫段", "4", "--加测上限", "1"]
        old, rc = command(args, True, quiet)
        check(not rc and old["实际求值"]["复测档数"] == 4, "等成本对照失败")
        run, rc = command([*args, "--分段"], True, quiet)
        check(
            rc == (2 if tag == "滑越" else 0) and run["进程"] == pid
            and run["实际求值"]["复测档数"] == 4 and run["回位"] and not run["已开档"],
            "滑越或错开结果不符",
        )
        confirmed, status = command([*args, "--分段", "--密采"], True, quiet)
        ref = confirmed["追峰"]["密采对照"]
        check(
            rc == status and run["实际求值"] == confirmed["实际求值"]
            and not ref["漏检异常档"] and ref["间距同档一致"] and ref["成本"]["不同档数"] == 5
            and run["追峰"]["接触提示档"] == ["段1·3/4"]
            and run["追峰"]["加测记录"] == confirmed["追峰"]["加测记录"],
            "接触加测依赖密采、误报或漏掉交叉",
        )
        if tag == "滑越":
            check(
                all(issue.get("交叉") and issue["名称"] == "段1·3/4" for issue in run["未过"])
                and len(run["未过"]) == 2, "未在两网定位同一滑越交叉",
            )
        result[tag] = dict(
            常规追加=old["追峰"]["加测记录"][0][0]["档位"],
            分段追加=run["追峰"]["加测记录"][0][0]["档位"],
            两网实测交叉数=len(run["未过"]), 密采漏检=ref["漏检异常档"],
        )
    return result
