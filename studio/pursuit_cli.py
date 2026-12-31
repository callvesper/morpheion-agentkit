"""Run a bounded adaptive pass. Only then may a new, independent uniform sweep start."""

from time import monotonic
from morpheion_agentkit.core import check
from morpheion_agentkit.pursuit import Schedule
from morpheion_agentkit.segmented import Segmented
from morpheion_agentkit.pose import stamp
from pose_cli import interpolation_grid
from topology_cli import verify


def audit(s, action, issues, limit, fixed, record):
    """Replay every choice from the already-observed prefix. Never use an unmeasured row."""
    values = action["分档"]
    measured = {s.index[r["名称"]]: r for r in values}
    check(
        len(measured) == len(values) == action["复测档数"] and list(measured) == sorted(measured),
        "逐段明细乱序或重复",
    )
    bad = {r["名称"] for r in issues}
    used = set()
    if isinstance(s, Segmented):
        check(set(action["逐档间距"]) == {s.titles[i] for i in measured}, "间距与实测档位不符")
        s.contacts = {}

    def read(batch):
        check(set(batch) <= measured.keys(), "加测轨迹缺少对应实测姿势")
        used.update(batch)
        if isinstance(s, Segmented):
            for i in batch:
                title = s.titles[i]
                s.contacts[title] = action["逐档间距"][title]
        return [measured[i] for i in batch], {s.titles[i] for i in batch if s.titles[i] in bad}

    expected = s.walk(read, limit, fixed)
    check(record == expected and used == measured.keys(), "轨迹与实际选档不符")
    return measured


def run(d, out, focus, opt, quiet, verbose):
    check(d.control is not None and focus["档位"] is None, "追峰需要有关键档的控制，不能指定单档")
    steps = opt.get("--扫段", 8)
    grid = interpolation_grid(d.before, d.prior_control, steps)
    check(grid == interpolation_grid(d.after, d.control, steps), "两端关键档或插值权重不一致")
    segmented = "--分段" in opt
    s = (Segmented if segmented else Schedule)(grid, steps)
    limit = opt.get("--加测上限", s.count * (steps.bit_length() - 2))

    def sweep(result, fixed):
        started = monotonic()
        graphs = verify(
            d,
            result,
            quiet,
            True,
            None,
            opt.get("--形差上限"),
            opt.get("--法向上限"),
            focus=focus,
            sweep=dict(每段步数=steps, 加测上限=limit, 固定=fixed, 分段=segmented),
        )
        seconds = monotonic() - started
        action = result["实际求值"]
        action["映射峰档"] = max(action["分档"], key=lambda r: r["映射峰差mm"])["名称"]
        record = action.pop("逐段实测")
        rows = audit(s, action, result["未过"], limit, fixed, record)
        if not verbose:
            for k in ("分档", "基准", "法向峰点来源", "逐档间距"):
                action.pop(k, None)
        cost = dict(
            不同档数=len(rows),
            座舱请求数=1,
            每批档数=record["每批档数"],
            两网合计求值档数=2 * len(rows),
            请求用时秒=round(seconds, 3),
        )
        return graphs, rows, record["加测记录"], cost

    graphs, actual, rounds, cost = sweep(out, False)
    note = dict(
        段数=s.count,
        每段步数=steps,
        基准档数=len(s.base),
        加测上限=limit,
        追加档数=len(actual) - len(s.base),
        各轮追加=[len(v) for v in rounds],
        全网格档数=len(s.all),
        未测档数=len(s.all) - len(actual),
        成本=cost,
        说明="先测静止、关键档和每段中点，按两端误差、峰顶位置与异常追加。限于离散时刻。",
        点法向="Blender 求值顶点法向与插值法向的夹角。实际着色另看同机位灰模。",
    )
    if segmented:
        note.update(
            模式="分段",
            说明="优先复查已测异常和接触提示，按段向读数变化处分配追加档。采样间距仅用于选档。",
            有加测段数=len({v["段"] for group in rounds for v in group}),
            接触提示档=[v["档位"] for group in rounds for v in group if "接触提示" in v],
        )
        contacts = s.contacts
    out["追峰"] = note
    if verbose:
        note.update(加测记录=rounds, 基准档=[s.titles[i] for i in s.base], 网格摘要=stamp(grid))
    out["范围"] = "已实测的追峰档位"
    if "--密采" not in opt:
        if note["未测档数"]:
            out["未覆盖"].append("未测时刻可能存在更大偏差或穿插")
        return graphs, None
    # The full reference is not available during scheduling.
    ref = dict(未过=[], 未覆盖=[], 对照={})
    ref_graphs, reference, _, ref_cost = sweep(ref, True)
    check(
        ref["进程"] == out["进程"]
        and (not verbose or ref["实际求值"]["基准"] == out["实际求值"]["基准"]),
        "两次采样进程或网格不同",
    )
    if segmented:
        check(all(s.contacts[k] == v for k, v in contacts.items()), "同档接触距离不一致")
    comparison = s.summarize(actual, reference, verbose)
    if segmented:
        comparison["间距同档一致"] = True
    missed = {r["名称"] for r in ref["未过"]} - {r["名称"] for r in out["未过"]}
    comparison.update(
        成本=ref_cost,
        实际求值=ref["实际求值"],
        未过=ref["未过"],
        未覆盖=ref["未覆盖"],
        漏检异常档=[s.titles[i] for i in s.all if s.titles[i] in missed],
        漏检法向缺测档=[r["名称"] for i, r in reference.items() if i not in actual and r["法向缺测"]],
    )
    note["密采对照"] = comparison
    out["范围"] = "追峰与独立等分对照。两组未过项合并判定，档间仍未覆盖。"
    for issue in ref["未过"]:
        if issue not in out["未过"]:
            out["未过"].append(dict(issue, 范围="密采"))
    for msg in ref["未覆盖"]:
        if msg not in out["未覆盖"]:
            out["未覆盖"].append(msg)
    if not verbose:
        for name in ("同预算等分", "首轮"):
            block = comparison[name]
            deltas = {k: v["少计"] for k, v in block.pop("全程").items()}
            block["全程少计"] = deltas
            block.pop("漏峰示例", None)
    comparison["对照"] = ref["对照"]
    return graphs, (ref, ref_graphs)
