"""Replay a dense stroke, retain only required material samples, then test both evaluated meshes."""

from types import SimpleNamespace
import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.retopology import apply_fields, bind, opaque
from morpheion_agentkit.atelier import component
from morpheion_agentkit.pose import stamp, plan
from morpheion_agentkit.retention import candidate
from morpheion_agentkit.routes import number
from loft_payload import publish
from review_cli import retrieve, reconstruct
from topology_cli import command as topology, verify

USAGE = "补点 B码 [--角下限 度] [--增点上限 N] [--回装] [--扫段 N] [--法向上限 度] [--形差上限 mm] [--定位] [--桌面 [--视角 偏航 仰角] [--半径 mm]] [--明细]"


def options(args):
    opt = {}
    while args:
        k = args.pop(0)
        check(
            k
            in (
                "--回装",
                "--定位",
                "--桌面",
                "--半径",
                "--视角",
                "--角下限",
                "--增点上限",
                "--扫段",
                "--法向上限",
                "--形差上限",
            )
            and k not in opt,
            USAGE,
        )
        if k == "--视角":
            check(len(args) >= 2, USAGE)
            opt[k] = [
                number(float(args.pop(0)), -180, 180, "偏航"),
                number(float(args.pop(0)), -90, 90, "仰角"),
            ]
            continue
        if k in ("--回装", "--桌面", "--定位"):
            opt[k] = True
            continue
        check(args, USAGE)
        v = args.pop(0)
        if k == "--半径":
            v = number(float(v), 0.05, 80, k)
        elif k in ("--增点上限", "--扫段"):
            check(v.isdecimal(), k + "需给整数")
            v = int(v)
            check(0 <= v <= 250000 if k == "--增点上限" else 2 <= v <= 48, k + "无效")
        else:
            v = number(float(v), 0, {"--角下限": 60, "--法向上限": 180, "--形差上限": 80}[k], k)
        opt[k] = v
    check("--桌面" in opt or not ({"--半径", "--视角"} & opt.keys()), "视角和半径只用于桌面")
    return opt


def undo(code):
    edited = retrieve(code, False)
    previous = retrieve(code, True)
    coarse, status = topology(["--撤回", edited["拓扑码"]])
    check(not status, "未能取回原始配方")
    return dict(回传码=code, 已撤回补点=True, 密网原笔=edited, 密网试笔前=previous, 原始输入=coarse)


def assemble(d, trial, raw, trace, result):
    points, net, parent, expand, compare, ids = result
    starts = np.searchsorted(parent, np.arange(len(d.original.faces) + 1))
    groups = [[int(starts[a]), int(starts[b]), name, kind] for a, b, name, kind in d.groups]
    candidate_doc = (
        trace["原回传"]
        if not ids
        else bind(opaque(d.source), d.name, points, net, groups, stamp([d.key, raw["原笔"], list(ids)]))
    )
    trial_doc = bind(trial, d.name, trace["p"], d.net, component(trial, d.name)["面组"], raw["原笔"])
    low = high = None
    if d.program:
        if ids:
            low, _ = apply_fields(d.program, d.source, candidate_doc, d.name, expand)
        else:
            low = dict(d.program, 来源=stamp(candidate_doc))
            plan(candidate_doc, low)
        high = dict(d.control, 来源=stamp(trial_doc))
        plan(trial_doc, high)
    preserved = dict(原点数=d.original.n, 补点=list(ids), 硬保护=trace["pins"])
    if hasattr(compare, "mandatory"):
        preserved["材料回投摘要"] = compare.steps[0].stamp()
    return SimpleNamespace(
        name=d.name,
        before=candidate_doc,
        after=trial_doc,
        prior_control=low,
        control=high,
        ops=[dict(保面=True)],
        transfer=compare,
        retained=preserved,
    )


def mark(code, data, d, trial, trace, pair, result, out, opt, quiet, verbose):
    from morpheion_agentkit.packet import surface_id
    from morpheion_agentkit.retention import necessary
    from morpheion_agentkit.review_data import read_file, edge_stamp, seal, tickets
    from region_cli import evaluate
    from review_cli import address

    p, net, _, _, _, ids = result
    view = opt.get("--视角", [12.0, 52.0])
    radius = opt.get("--半径", 6.0)
    if ids:
        report = out["补点"]
        required = (
            set(pair.transfer.mandatory) if "加密层数" in report
            else necessary(data["点组"], trace, report["面内限差mm"])
        )
        check(required <= set(ids), "必留点与补点清单不符")
        selected = sorted(required, key=lambda k: (-trace["gap"][k], k))
        extra = sorted(set(ids) - required)
        labels = {"必留中点": selected, "过渡中点": extra}
        low = {k: d.original.n + j for j, k in enumerate(ids)}
        groups = {
            "密网": labels,
            "补点网": {label: [low[k] for k in rng] for label, rng in labels.items()},
        }
        x, t, meta = evaluate(dict(部件=[component(pair.before, d.name)]), quiet, part=d.name)
        check(meta["回位"] and not meta["已开档"] and out["进程"] == meta["进程"], "补点定位未回位")
        check(p.shape == x.shape and np.max(abs(p - x)) < 0.0002, "补点坐标与实际网格不符")
        if meta["提示"]:
            out["定位提示"] = meta["提示"]
        stamps = dict(data["指纹"], 补点网=surface_id(x, t))
        edges = dict.fromkeys(data["指纹"], data["连边摘要"])
        edges["补点网"] = edge_stamp(net.edges)
        doc = seal(
            dict(
                版本=1,
                类型="补点",
                部件=d.name,
                拓扑码=data["拓扑码"],
                回传码=code,
                指纹=stamps,
                连边摘要=edges,
                点组=groups,
                补点摘要=out["建议摘要"],
                **({"加密层数": report["加密层数"]} if "加密层数" in report else {}),
                原笔=data["原笔"],
                回投峰差mm=report["回投峰差mm"],
                限差mm=data["限差mm"],
                最小角度=report["补点后最小角度"],
            )
        )
        path = publish(doc)
        chosen = [
            item
            for side, key in (("补点网", "补点网"), ("密网带笔", "密网"), ("密网原面", "密网"))
            for item in tickets(groups[key], side, stamps[side])
        ]
        out.update(选区数=len(chosen))
        if verbose:
            out["选区"] = chosen
        scene = dict(原网=trial, 密网=pair.before, 复查=doc, 视角=view, 半径=radius)
        review = ("补点", scene, ["完整密网", "密网标记", "补点网", "补点标记"])
    else:
        out["说明"] = "无需补点，沿用原回传定位"
        path = address(code)
        scene = dict(原网=d.after, 密网=trial, 复查=read_file(path), 视角=view, 半径=radius)
        review = ("原笔", scene, ["试笔前", "密网试笔", "回传标记"])
    out["定位文件"] = str(path)
    if "--桌面" in opt:
        from adaptive_desktop import run

        out["视口"] = run(review=review)


def command(args, verbose=False, quiet=True):
    check(args, USAGE)
    token, *args = args
    if token == "--撤回":
        check(len(args) == 1, "补点 --撤回 B码")
        return undo(args[0]), 0
    demo = token == "--示例"
    if demo:
        check(args and args[0] in ("平缓", "细节", "保护", "多级"), "补点 --示例 平缓|细节|保护|多级")
        tag = args.pop(0)
    option = options(args)
    live = bool({"--定位", "--桌面", "--回装", "--法向上限", "--形差上限", "--扫段"} & option.keys())
    if demo:
        from review_accept import returns

        _, pens = returns(quiet, tag)
        token = pens[tag]["回传码"]
    data, d, trial, trace, before = reconstruct(token, controls=live)
    check("--扫段" not in option or d.control is not None, "扫段需要动作")
    cap = option.get("--增点上限", d.net.n - d.original.n)
    angle = option.get("--角下限", 20.0)
    out = dict(
        回传码=token,
        拓扑码=data["拓扑码"],
        部件=d.name,
        原笔摘要=data["原笔"],
        限差mm=data["限差mm"],
        原回投峰差mm=before["重投影峰差mm"],
        原保护回投峰差mm=before["保护点重投影峰差mm"],
        未过=[],
        未覆盖=[],
        补点={},
        撤回="补点 --撤回 " + token,
    )
    try:
        result = candidate(
            d, trace, data["限差mm"], angle, cap, out["补点"], verbose, option.get("--形差上限", 0.001)
        )
        pair = assemble(d, trial, data, trace, result)
    except ValueError as exc:
        out["未过"].append(str(exc))
        return out, 2
    out["建议摘要"] = stamp(pair.before)
    if not live:
        out["未覆盖"].append("仅材料点试算，实际形差与动作需回装")
        return out, 0
    if pair.control is None:
        out["未覆盖"].append("未指定动作，仅静止")
    elif d.migration["未指定作用域"]:
        out["未覆盖"].append("部分动作未声明作用域")
    verify(
        pair,
        out,
        quiet,
        verbose,
        option.get("--扫段"),
        option.get("--形差上限"),
        option.get("--法向上限"),
        error=out["补点"]["回投峰差mm"],
    )
    if out["未过"]:
        return out, 2
    if "--定位" in option or "--桌面" in option:
        mark(token, data, d, trial, trace, pair, result, out, option, quiet, verbose)
    out.update(配方=str(publish(pair.before)))
    if pair.prior_control:
        out.update(控制=str(publish(pair.prior_control)))
    return out, 0
