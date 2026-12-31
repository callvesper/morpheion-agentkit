"""Live two-pass seam trial. The original control stays available for rollback."""

from copy import deepcopy
import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.function_mesh import unpack
from morpheion_agentkit.pose import expansion, plan, sparse, stamp
from morpheion_agentkit.quad_relief import unresolved
from loft_payload import publish, wire
from quad_cli import compare
from session_client import study
from station import read_recipe

USAGE = "合缝 assembly.json controls.json requests.json [--验遮挡 view.json] [--明细] 或 合缝 --示例"


def corrected(doc, program, requests, log):
    result = deepcopy(program)
    parts = {item["名称"]: item for item in doc["部件"]}
    for request, info in zip(requests, log, strict=True):
        name, label = request["部件"], request["形态"]
        check(name == info["部件"] and request["档位"] == info["档位"], "回读顺序改变")
        _, p, table = unpack(parts[name]["形体"]["函数面"])
        shape = result["形态"][label]
        ix, delta = expansion(shape[name], len(p))
        u = p.copy()
        u[ix] += delta
        v = u.copy()
        v[info["点号"], 2] += info["纵移mm"]
        shape[name] = sparse(p, v)
        ids, motion = expansion(shape[name], len(p))
        q = p.copy()
        q[ids] += motion
        changed = q - u
        affected = np.flatnonzero(changed[:, 2])
        peak = float(abs(changed).max())
        check(
            len(affected)
            and not changed[:, :2].any()
            and np.isin(affected, request["可动"]).all()
            and peak <= request["限移mm"],
            "保护区域、水平深度或限移不满足要求",
        )
        f = table[table[:, 0] == 4, 1:]
        f = f[np.isin(f, affected).any(1)]
        check(len(f) and not unresolved(p, q, f), "线性形态沿途仍有不能排除的非凸角")
        info.update(实际动点数=len(affected), 存储峰移mm=peak, 复查四边面数=len(f), 保护峰移mm=0.0)
    plan(doc, result)
    return result


def run(doc, program, requests, windows, verbose, quiet):
    out = dict(
        未过=[],
        范围="沿世界 Z 的线性修正。间距和投影余量参与软约束，按二倍测线、实际剖分、自交和邻件逐档判定。",
    )
    observations = []
    trial = program
    for verify, label in ((False, "原控"), (True, "试算")):
        report, meta = study(
            dict(基准=wire(doc), 控制=wire(trial)),
            dict(
                动作=dict(
                    样件=False, 静帧=[], 定位=True, 面角=True, 视窗=windows, 合缝=requests, 测隙=verify
                )
            ),
            quiet,
        )
        check(
            not meta["已开档"] and report["回位"] and meta["进程"] == out.get("进程", meta["进程"]),
            "合缝试件未回位",
        )
        out.update(已开档=0, 回位=True, 进程=meta["进程"])
        out[label] = {
            k: report[k] for k in ("复测档数", "最大求值差mm", "静区峰移mm", "面角", "合缝", "未过")
        }
        if windows is not None:
            out[label]["视窗"] = report["视窗"]
        if verbose:
            out[label]["分档"] = report["分档"]
        observations.append(report)
        if not verify:
            trial = corrected(doc, program, requests, report["合缝"])
    first, last = observations
    out.update(原控制摘要=stamp(program), 试算摘要=stamp(trial))
    out["未过"].extend(compare(first, last))
    out["未过"].extend(x for x in first["未过"] if "视窗" in x)
    out["未过"].extend(last["未过"])
    for rec in last["合缝"]:
        if rec["开口列数"]:
            out["未过"].append(dict(部件=rec["部件"], 档位=rec["档位"], 原因="加密测线仍有投影开口"))
    for title, views in last.get("视窗", {}).items():
        for name, row in views.items():
            if row["状态"] != "遮挡":
                out["未过"].append(dict(名称=title, 视窗=name, 原因="要求遮挡的目标仍然可见或缺测"))
    if not verbose:
        for stage in ("原控", "试算"):
            for row in out[stage]["合缝"]:
                for key in ("点号", "纵移mm", "分向"):
                    row.pop(key, None)
    if out["未过"]:
        return out, 2
    return dict(**out, 原控制=str(publish(program)), 控制=str(publish(trial))), 0


def command(args, verbose, quiet):
    if args == ["--示例"]:
        from seam_accept import example

        return run(*example(), verbose, quiet)
    check(len(args) in (3, 5) and (len(args) == 3 or args[3] == "--验遮挡") and args.count("-") <= 1, USAGE)
    windows = read_recipe(args[4]) if len(args) > 3 else None
    if len(args) > 3:
        check(type(windows) is list and windows, "验遮挡需要视窗数组")
    return run(*map(read_recipe, args[:3]), windows, verbose, quiet)
