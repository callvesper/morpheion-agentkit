"""Diagnose passive recipes. No writes to Blender data or the artist's document."""

import hashlib
from morpheion_agentkit.atelier import component
from morpheion_agentkit.core import check
from morpheion_agentkit.loft import build
from morpheion_agentkit.inspect_surface import brief, issue, scan, restrictions, condition_key
from region_cli import independent, evaluate


def command(args, verbose, quiet):
    from station import read_recipe
    import numpy as np

    check(args, "诊断 配方/D码 [--回装] [--保护球 X Y Z R] [--视向 -Y] [--查 版本/J1] [--明细]")
    path, *flags = args
    view = token = None
    live = compare = False
    regions = []
    while flags:
        key = flags.pop(0)
        if key == "--回装" and not live:
            live = True
        elif key == "--对测插件" and not compare:
            compare = True
        elif key == "--跳变":
            continue
        elif key == "--视向" and flags and view is None:
            view = flags.pop(0)
        elif key == "--保护球" and len(flags) >= 4:
            regions.append([float(flags.pop(0)) for _ in range(4)])
        elif key == "--查" and flags and token is None:
            token = flags.pop(0)
        else:
            raise ValueError("诊断选项重复、缺值或未知 " + key)
    raw = independent(read_recipe(path))
    check(not component(raw)["厚度"], "请先检查未加厚的独立面，实际厚层用插件选件诊断")
    if compare:
        check(not regions and view is None, "对测插件校准使用同一全表面")
        live = True
    if live:
        p, f, meta = evaluate(raw, quiet)
    else:
        m = build(component(raw)["形体"])[0]
        p, f = m["v"], m["f"]
    locked, hidden = restrictions(p, f, regions, view)
    r = scan(p, f, protected=locked, occluded=hidden, conditions=condition_key(regions, view))
    out = r if verbose else brief(r)
    if token:
        out = dict(版本=r["版本"], 定位=issue(r, token))
    out["范围"] = "求值" if live else "离线"
    if live:
        part = next(iter(meta["部件"].values()))
        out["回读误差mm"] = part["回装点位最大误差mm"]
        if meta["提示"] or part["自交对"]:
            out.update(提示=meta["提示"], 自交对=part["自交对"])
    if compare:
        from session_client import study
        from storage import digest
        from morpheion_agentkit import jaw_check
        a,info=study(raw,"安装包面检",quiet)
        check(info["进程"]==meta["进程"],"对测切换进程")

        def sha_array(data, t):
            return hashlib.sha256(np.ascontiguousarray(data, dtype=t)).hexdigest()

        check(
            a["点摘要"] == sha_array(p, "<f8") and a["面摘要"] == sha_array(f, "<i4"),
            "两入口点位或三角划分不符",
        )
        check(a["侧颌"] == digest(jaw_check.inspect(p, f)) and a["扫描"] == digest(r), "两入口诊断明细不符")
        out["对测"] = dict(
            点位与分面一致=True, 侧颌与全表逐项一致=True, 选择不变=a["原件与选择不变"], 进程=info["进程"]
        )
    return out, 2 if (
        r["候选"]
        or r["覆盖"]["采样不足"]
        or any(r["拓扑"].values())
        or out.get("提示")
        or out.get("自交对")
    ) else 0
