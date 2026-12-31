"""Read-only attribution at the same material stations on related meshes."""

import re

from morpheion_agentkit.atelier import component
from morpheion_agentkit.core import check
from morpheion_agentkit.density import material
from morpheion_agentkit.loft import build
from morpheion_agentkit.packet import surface_id, ticket
from morpheion_agentkit.stations import assess
from region_cli import independent, evaluate
from station import read_recipe


USAGE = "测站 配方或T码 [--部件 名称] (--点 点号 --半径 mm [--尺度 数组] | --测区 数组) [--查站 原网点号 尺度档] [--展开 | --邻向 [--定位 | --桌面 [--视角 偏航 仰角]]] [--回装] [--明细]"


def help_text():
    return dict(
        用法=USAGE,
        示例="测站 --示例 弧片 / 细筒 / 双层 / 转折 / 稀疏 / 开口 / 折返",
        查询="从缺测示例取点号和档号。测站 --示例 细筒 --查站 512 0。全区统计和退出码不变。",
        展开="沿三角面追踪 24 条截面射线。--查站 取分侧读数，--明细 可附截面点。展开读数不替代原窗。",
        邻向="--邻向 含展开。指定侧中断时，单列止边、原因和双侧偏角均在 30° 内的邻向截面。仍报缺测。",
        截面="测站 --示例 转折 --展开 --查站 572 0 --桌面。定位和桌面均含回装。缺测保留原判断。",
        口径="固定原网的点号与尺度。先按原窗口测量，再以每站的法向和连通范围独立取样。另尺度仅供参考。",
    )


def views(source, name):
    from topology_cli import replay

    if re.fullmatch("T[a-f0-9]{20}", source):
        check(not name, "拓扑码已指定部件")
        d = replay(source, controls=False)
        return d.name, [(d.before, material(d.original, d.coarse)), (d.after, material(d.net, d.fine))]
    raw = independent(read_recipe(source))
    item = component(raw, name)
    check(not item["厚度"], "测站需要未加厚的网格")
    return item["名称"], [(raw, build(item["形体"])[0])]


def locate(entries, meshes, name, focus, stamps, rows, option, output):
    from morpheion_agentkit.review_data import edge_stamp, seal
    from loft_payload import publish

    targets = [z for z in rows if z["原网"].get("查站")]
    check(len(targets) == 1, "同一点档命中多个测区，请单独指定要定位的测区")
    zone = targets[0]
    labels = ("原网", "密网")[: len(entries)]
    records = {label: zone[label]["查站"] for label in labels}
    key = seal(
        dict(
            版本=1,
            类型="截面",
            部件=name,
            点档=list(focus),
            测区中心=zone["定位"],
            拓扑码=option["拓扑码"],
            指纹=dict(zip(labels, stamps)),
            连边摘要={k: edge_stamp(m["e"]) for k, m in zip(labels, meshes)},
            测站=records,
        )
    )
    path = publish(key)
    output.update(定位文件=str(path), 定位校验=key["校验"])
    if option["桌面"]:
        from adaptive_desktop import run as desktop

        scene = dict(
            复查=key,
            视角=option["视角"],
            网格={label: dict(部件=[component(doc, name)]) for label, (doc, _) in zip(labels, entries)},
        )
        output["视口"] = desktop(review=("截面", scene, [side + "截面" for side in labels]))


def overlay_options(args, develop, focus):
    from morpheion_agentkit.routes import number

    desktop = "--桌面" in args
    check(desktop or "--视角" not in args, "视角只用于桌面")
    if not desktop and "--定位" not in args:
        return None
    check(develop and focus is not None, "截面定位需给 --展开 --查站 点号 尺度档")
    for k in ("--桌面", "--定位", "--视角"):
        check(args.count(k) <= 1, USAGE)
    for k in ("--桌面", "--定位"):
        if k in args:
            args.remove(k)
    view = [-30.0, 30.0]
    if "--视角" in args:
        at = args.index("--视角")
        check(at + 2 < len(args), USAGE)
        view = [
            number(float(args[at + 1]), -180, 180, "偏航"),
            number(float(args[at + 2]), -90, 90, "仰角"),
        ]
        del args[at : at + 3]
    return dict(桌面=desktop, 视角=view, 拓扑码=None)


def run(entries, name, zones, live, verbose, quiet, focus=None, develop=False, overlay=None, nearby=False):
    develop = develop or nearby
    output = dict(部件=name, 来源="Blender 求值点与材料连接" if live else "材料网格", 提示=[])
    meshes = []
    stamps = []
    for raw, mesh in entries:
        if live:
            obj = component(raw, name)
            p, t, meta = evaluate(dict(部件=[obj]), quiet, part=name)
            check(
                p.shape == mesh["v"].shape and abs(p - mesh["v"]).max() <= 0.0002,
                "测站回装与原配方点位不符",
            )
            check(
                meta["进程"] == output.get("进程", meta["进程"]) and meta["回位"] and not meta["已开档"],
                "测站回装场景不符",
            )
            stamps.append(surface_id(p, t))
            output.update(进程=meta["进程"], 回位=True, 已开档=0)
            output["提示"].extend(meta["提示"])
            mesh = dict(mesh, v=p)
        meshes.append(mesh)
    rows = assess(
        meshes[0],
        meshes[1] if len(meshes) > 1 else None,
        zones,
        verbose or overlay is not None,
        focus=focus,
        develop=develop,
        nearby=nearby,
        reference=entries[0][1] if live else None,
    )
    output.update(测区=rows, 固定点档=sum(z["项数"] for z in rows))
    selections = []
    gaps = []
    for side, stamp in zip(("原网", "密网"), stamps or [None] * len(entries)):
        for z in rows:
            v = z[side]
            for key, label in (("原窗缺测", "原窗"), ("沿面缺测", "沿面")):
                if v[key]:
                    title = f"{side} · {z['定位']} · {label}"
                    gaps.append(dict(范围=title, 缺测项=v[key]))
                    if stamp and verbose:
                        ids = sorted(set(r["点号"] for r in v["逐站"] if r[key]))
                        selections.append(ticket("测站缺测", title, stamp, ids))
            if develop:
                n = v["展开"]["缺测"]
                if n:
                    title = f"{side} · {z['定位']} · 展开"
                    gaps.append(dict(范围=title, 缺测项=n))
                    if stamp and verbose:
                        ids = sorted({r["点号"] for r in v["逐站"] if r["展开"]["缺测"]})
                        selections.append(ticket("测站缺测", title, stamp, ids))
    if live and verbose:
        output.update(选区=selections)
    if focus is not None:
        check(
            any(z["原网"].get("查站") for z in rows), "给定点档不在原测站中，请核对点号和从零开始的档号"
        )
        output["查询点档"] = list(focus)
        if overlay is not None:
            locate(entries, meshes, name, focus, stamps, rows, overlay, output)
        if verbose or overlay is not None:
            for z in rows:
                for side in ("原网", "密网"):
                    if side in z:
                        ordered = z[side].pop("逐站")
                        if not verbose:
                            z[side]["缺测示例"] = [
                                [v["点号"], v["档"], v["归因"]]
                                for v in ordered
                                if v["原窗缺测"] or v["沿面缺测"]
                            ][:3]
                            info = z[side].get("查站")
                            if info:
                                for kind in ("原窗口", "逐站沿面", "展开"):
                                    group = info.get(kind, {})
                                    for field in ("样本点号", "省略", "材料点号"):
                                        group.pop(field, None)
                                for key in ("展开", "邻向参考"):
                                    for cut in info.get(key, {}).get("分侧截面", {}).values():
                                        cut.pop("截面点mm", None)
                                for stop in info.get("中断来源", []):
                                    stop.pop("路径mm", None)
    output.update(未覆盖=gaps)
    return output, 2 if gaps or output["提示"] else 0


def command(args, verbose=False, quiet=True):
    args = list(args)
    focus = None
    if "--查站" in args:
        at = args.index("--查站")
        check(
            args.count("--查站") == 1
            and at + 2 < len(args)
            and all(v.isdecimal() for v in args[at + 1 : at + 3]),
            USAGE,
        )
        focus = tuple(map(int, args[at + 1 : at + 3]))
        del args[at : at + 3]
    develop = "--展开" in args
    if develop:
        check(args.count("--展开") == 1, USAGE)
        args.remove("--展开")
    nearby = "--邻向" in args
    if nearby:
        check(args.count("--邻向") == 1, USAGE)
        args.remove("--邻向")
        develop = True
    live = "--回装" in args
    if live:
        args.remove("--回装")
    check(args and args.count("-") <= 1 and "--回装" not in args, USAGE)
    overlay = overlay_options(args, develop, focus)
    check(args, USAGE)
    live = live or overlay is not None
    source, *tail = args
    if overlay and re.fullmatch("T[a-f0-9]{20}", source):
        overlay["拓扑码"] = source
    if source == "--示例":
        from station_examples import example

        check(len(tail) <= 1, USAGE)
        raw, z = example(tail[0] if tail else "弧片")
        obj = component(raw, None)
        return run(
            [(raw, build(obj["形体"])[0])],
            obj["名称"],
            [z],
            live,
            verbose,
            quiet,
            focus,
            develop,
            overlay,
            nearby,
        )
    opts = {}
    while tail:
        flag = tail.pop(0)
        check(
            tail and flag in ("--点", "--半径", "--部件", "--测区", "--尺度") and flag not in opts, USAGE
        )
        opts[flag] = tail.pop(0)
    name = opts.pop("--部件", None)
    if "--测区" in opts:
        check(len(opts) == 1, USAGE)
        zones = read_recipe(opts["--测区"])
    else:
        check("--点" in opts and "--半径" in opts and opts["--点"].isdecimal(), USAGE)
        z = dict(定位=int(opts["--点"]), 半径=float(opts["--半径"]))
        if "--尺度" in opts:
            z["尺度"] = read_recipe(opts["--尺度"])
        zones = [z]
    name, entries = views(source, name)
    return run(entries, name, zones, live, verbose, quiet, focus, develop, overlay, nearby)
