"""Store read-only, content-addressed transfer diagnostics separately from edit recipes."""

import re
import numpy as np

from morpheion_agentkit.atelier import component
from morpheion_agentkit.core import check
from morpheion_agentkit.packet import surface_id
from morpheion_agentkit.review_data import edge_stamp, checked, ranked, read_file, seal, tickets, MAX_BYTES
from loft_payload import publish, path_for, read
from storage import atomic, CACHE


def address(k):
    check(type(k) is str and re.fullmatch("[BP][a-f0-9]{20}", k), "无效的复查码")
    folder = CACHE / "review"
    check(not folder.is_symlink() and not CACHE.is_symlink(), "拒绝链接目录")
    path = folder / (k + ".json")
    check(not path.is_symlink(), "拒绝链接记录")
    return path


def save(payload):
    check(payload.get("类型") in ("回传", "峰值"), "只为回传或动作峰值分配复查码")
    data = seal(payload)
    key = ("B" if payload["类型"] == "回传" else "P") + data["校验"][:20]
    path = address(key)
    path.parent.mkdir(exist_ok=True)
    if path.exists():
        check(read_file(path) == data, "复查码对应文件损坏")
    else:
        import json

        check(
            len(json.dumps(data, indent=2, ensure_ascii=False).encode()) <= MAX_BYTES,
            "复查内容过大，请缩小范围",
        )
        atomic(path, data)
    return key, str(path)


def recall(k):
    record = read_file(address(k))
    payload = checked(record)
    check(
        record["校验"][:20] == k[1:] and payload["类型"] == ("回传" if k.startswith("B") else "峰值"),
        "复查码和类型不符",
    )
    return payload


def retrieve(key, undo):
    from topology_cli import recall as history

    raw = recall(key)
    check(raw["类型"] == "回传", "需要回传 B 码")
    h = history(raw["拓扑码"])
    check(raw["基面"] == h["结果"] and raw["映射"] == h["映射"], "原密网已失效")
    source = raw["基面"] if undo else raw["原笔"]
    read(source)
    out = dict(
        回传码=key,
        拓扑码=raw["拓扑码"],
        状态="密网试笔前" if undo else "密网带笔",
        配方=str(path_for(source)),
    )
    if h["控制"] and undo:
        read(h["控制"])
        out.update(控制=str(path_for(h["控制"])))
    return out


def describe_return(d, fine, key, trace, out, quiet, verbose, locate):
    from region_cli import evaluate

    r = out["回传"]
    groups = ranked(trace, r["限差mm"])
    at = r["峰点"]
    r.update(
        超差点数=len(groups["回传超差"]),
        保护点数=len(groups["回传保护"]),
        保护失准点数=len(groups["保护失准"]),
        峰点原网权重=d.transfer.describe(at),
        峰点损失向量mm=trace["residual"][at].tolist(),
    )
    if verbose:
        ids = groups["回传超差"][:64]
        r.update(
            超差前列=[[i, float(trace["gap"][i])] for i in ids],
            保护点=groups["回传保护"],
            保护失准点=groups["保护失准"],
        )
    if not locate:
        return
    stamps = {}
    selected = []
    for label, doc, expect in (("密网带笔", fine, trace["p"]), ("密网原面", d.after, d.fine)):
        item = component(doc, d.name)
        p, f, meta = evaluate(dict(部件=[item]), quiet, part=d.name)
        check(
            meta["回位"] and not meta["已开档"] and out.get("进程", meta["进程"]) == meta["进程"],
            "回传定位未回位",
        )
        check(p.shape == expect.shape and np.max(abs(p - expect)) < 0.0002, "回传点位和实际网格不符")
        out.update(进程=meta["进程"], 已开档=0, 回位=True)
        if meta["提示"]:
            out["提示"].append(dict(范围=label, 定位求值=meta["提示"]))
        stamps[label] = surface_id(p, f)
        selected.extend(tickets(groups, label, stamps[label]))
    code, path = save(
        dict(
            版本=1,
            类型="回传",
            部件=d.name,
            拓扑码=key,
            指纹=stamps,
            连边摘要=edge_stamp(d.net.edges),
            点组=groups,
            基面=publish(d.after).stem,
            原笔=publish(fine).stem,
            映射=d.mapping,
            峰差mm=r["重投影峰差mm"],
            限差mm=r["限差mm"],
        )
    )
    out.update(回传码=code, 定位文件=path, 选区数=len(selected))
    if verbose:
        out["选区"] = selected


USAGE = "对照 T码 [--追峰 [--分段] [--加测上限 N] [--密采]] [--峰值 法向|形差|映射|全部] [--档 名称] [--扫段 N] [--半径 mm] [--形差上限 mm] [--法向上限 度] [--桌面 [--视角 偏航 仰角]] [--明细]"


def pose_inputs(d, steps, at=None):
    from pose_cli import interpolate

    left, right = d.prior_control, d.control
    if steps is not None:
        left = interpolate(d.before, left, steps, only=at)
        right = interpolate(d.after, right, steps, only=at)
    return dict(原网=d.before, 密网=d.after, 原控=left, 密控=right)


def view_peak(d, steps, record, view):
    from adaptive_desktop import run

    scene = pose_inputs(d, steps, record["档位"])
    scene.update(视角=view, 复查=record)
    return run(review=("峰值", scene, ["原网", "密网", "原线", "新线", "形差", "法向", "映射"]))


def options(args):
    from morpheion_agentkit.routes import number

    opt = {}
    while args:
        k = args.pop(0)
        check(
            k not in opt
            and k
            in (
                "--追峰",
                "--分段",
                "--加测上限",
                "--密采",
                "--峰值",
                "--半径",
                "--扫段",
                "--档",
                "--桌面",
                "--视角",
                "--形差上限",
                "--法向上限",
            ),
            USAGE,
        )
        if k in ("--追峰", "--桌面", "--密采", "--分段"):
            opt[k] = True
        elif k == "--视角":
            check(len(args) >= 2, USAGE)
            opt[k] = [
                number(float(args.pop(0)), -180, 180, "偏航"),
                number(float(args.pop(0)), -90, 90, "仰角"),
            ]
        else:
            check(args, USAGE)
            v = args.pop(0)
            if k == "--加测上限":
                check(v.isdecimal() and 0 <= int(v) <= 1536, "加测上限应为 0–1536 档")
                v = int(v)
            elif k == "--扫段":
                check(v.isdecimal() and 2 <= int(v) <= 48, "扫段应为 2–48")
                v = int(v)
            elif k in ("--半径", "--形差上限", "--法向上限"):
                v = number(float(v), 0.05 if k == "--半径" else 0, 180 if k == "--法向上限" else 80, k)
            opt[k] = v
    check("--视角" not in opt or "--桌面" in opt, "视角只用于桌面对照")
    check("--追峰" in opt or not ({"--加测上限", "--密采", "--分段"} & opt.keys()), "分段、加测上限和密采需配合 --追峰")
    if "--追峰" in opt:
        opt.setdefault("--扫段", 8)
        check(
            "--档" not in opt and opt["--扫段"] in (4, 8, 16, 32), "追峰不指定档位，扫段可用 4、8、16、32"
        )
    return opt


def command(args, verbose=False, quiet=True):
    from morpheion_agentkit.peak import request
    from topology_cli import command as topology, replay, verify

    check(args, USAGE)
    key, *args = args
    demo = key == "--示例"
    if demo:
        sample = args.pop(0) if args and not args[0].startswith("--") else "迁移"
    opt = options(args)
    desk = opt.pop("--桌面", False)
    view = opt.pop("--视角", [12.0, 52.0])
    if key.startswith("B"):
        return revisit(key, opt, desk, view, verbose)
    stored = None
    if key.startswith("P"):
        check(not opt, "复现 P 码沿用记录的项目、档位、范围和控制")
        stored = key
        record = recall(stored)
        key = record["拓扑码"]
        opt = {
            "--扫段": record["扫段"],
            "--半径": record["半径mm"],
            "--档": record["档位"],
            "--峰值": record["项目"],
            "--形差上限": record["形差上限mm"],
            "--法向上限": record["法向上限度"],
        }
    focus = dict(项目=opt.get("--峰值", "法向"), 半径=opt.get("--半径", 6.0), 档位=opt.get("--档"))
    kinds = request(focus)
    check(len(kinds) == 1 or not desk, "桌面一次显示一个项目，请指定峰值项目或复查 P 码")
    steps = opt.get("--扫段")
    if demo:
        trial, rc = topology(["--示例", sample, "--回装"], False, quiet)
        check(not rc, "拓扑示例未通过")
        key = trial["拓扑码"]
    d = replay(key)
    out = dict(拓扑码=key, 部件=d.name, 未过=[], 未覆盖=[], 对照={})
    if d.control is None:
        out["未覆盖"].append("未指定动作，仅静止")
    elif d.migration["未指定作用域"]:
        out["未覆盖"].append("部分动作未声明作用域")
    if "--追峰" in opt:
        from pursuit_cli import run

        graphs, dense = run(d, out, focus, opt, quiet, verbose)
        if dense:
            save_graphs(d, key, steps, kinds, *dense, verbose)
            if not verbose:
                for metric, item in dense[0]["对照"].items():
                    dense[0]["对照"][metric] = {k: item[k] for k in ("档位", "峰值", "单位", "复查码")}
    else:
        graphs = verify(
            d, out, quiet, verbose, steps, opt.get("--形差上限"), opt.get("--法向上限"), focus=focus
        )
        out["范围"] = "静止和指定档" if focus["档位"] else "给定动作样本"
    save_graphs(
        d, key, steps, kinds, out, graphs, verbose, view if desk else None, record if stored else None
    )
    return out, 2 if out["未过"] else 0


def save_graphs(d, key, steps, kinds, out, graphs, verbose, view=None, record=None):
    from morpheion_agentkit.peak import score
    from morpheion_agentkit.pose import stamp
    from loft_payload import restore

    check(sorted(graphs) == sorted(kinds), "未得到指定峰值")
    partial = steps is not None and steps * len(d.control["复测"]) > 48
    signatures = None
    for metric in kinds:
        item = restore(graphs[metric])
        if signatures is None or partial:
            sources = pose_inputs(d, steps, item["档位"])
            signatures = {k + "摘要": stamp(v) for k, v in sources.items()}
        action = out["实际求值"]
        payload = dict(
            版本=1,
            类型="峰值",
            部件=d.name,
            拓扑码=key,
            扫段=steps,
            映射=d.mapping,
            动作绑定=(
                dict(
                    主件=d.control["主件"], 控制=sorted(d.control["形态"]), 转轴=sorted(d.control["转轴"])
                )
                if d.control
                else None
            ),
            连边摘要=dict(原网=edge_stamp(d.original.edges), 密网=edge_stamp(d.net.edges)),
            **signatures,
            形差上限mm=action["形差上限mm"],
            法向上限度=action["法向上限度"],
            **item,
        )
        if record is not None:
            check(record == payload, "复现结果与记录不一致，检查网格、控制和实际求值")
            out["复现一致"] = True
        code, path = save(payload)
        report = dict(
            复查码=code,
            定位文件=path,
            档位=item["档位"],
            峰值=score(item["全档读数"], metric),
            单位="度" if metric == "法向" else "mm",
            峰位mm=item["峰位mm"],
            原点权重=item["原点权重"],
            密网点=item["密网点"],
            形态=item["形态"],
            旋转度=item["旋转度"],
        )
        if verbose:
            report.update(
                窗内峰值=item["窗内峰值"],
                原网点=item["原网点"],
                形差分向样本数=item["形差分向样本数"],
                原线数=item["原线"][1][0],
                新线数=item["新线"][1][0],
            )
        out["对照"][metric] = report
        if view is not None:
            out["视口"] = view_peak(d, steps, read_file(path), view)


def reconstruct(key, *, controls=False):
    from topology_cli import replay
    from morpheion_agentkit.pose import stamp as stamp_base

    data = recall(key)
    d = replay(data["拓扑码"], controls=controls)
    check(d.mapping == data["映射"] and edge_stamp(d.net.edges) == data["连边摘要"], "基准网格已变")
    source = read(data["原笔"])
    trace = {}
    trace["原回传"], r = d.back(source, trace=trace)
    ids = ranked(trace, data["限差mm"])
    check(ids == data["点组"] and r["重投影峰差mm"] == data["峰差mm"], "复算回传损失不符")
    check(stamp_base(d.after) == data["基面"] and d.name == data["部件"], "回传基面或部件有变化")
    return data, d, source, trace, r


def revisit(key, opt, desk, view, verbose):
    """Compare the original dense edit to its own projection, even when the return was refused."""
    from adaptive_desktop import run

    radius = opt.pop("--半径", 6.0)
    check(not opt, "B 码沿用原回传限差。可指定 --半径 mm --桌面 --视角 偏航 仰角")
    data, d, source, _, r = reconstruct(key)
    ids = data["点组"]
    before = retrieve(key, True)
    after = retrieve(key, False)
    out = dict(
        回传码=key,
        定位文件=str(address(key)),
        部件=d.name,
        拓扑码=data["拓扑码"],
        复现一致=True,
        超差点数=len(ids["回传超差"]),
        保护点数=len(ids["回传保护"]),
        失准保护点数=len(ids["保护失准"]),
        限差mm=data["限差mm"],
        范围="复核原笔与回传损失。此命令不交付粗网。",
        **r,
    )
    if verbose:
        out.update(原笔=after["配方"], 试笔前=before["配方"], 点组=ids)
    if desk:
        scene = dict(原网=d.after, 密网=source, 复查=read_file(address(key)), 视角=view, 半径=radius)
        out["视口"] = run(review=("原笔", scene, ["试笔前", "密网试笔", "回传标记"]))
    return out, 0
