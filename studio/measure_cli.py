"""Measure materials, reference landmarks and planar contours in Blender."""

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from loft_payload import wire
from session_client import study
from station import read_recipe

USAGE = "量体 assembly.json rulers.json [--控制 controls.json [--绑定 binding.json [--随面映射 map.json]]] [--明细] 或 量体 --示例"


def run(doc, spec, ctrl=None, raw=None, mapping=None, *, verbose=False, quiet=True):
    check(type(spec) is dict and spec.get("来源") == stamp(doc), "量体来源不符")
    packet = dict(配方=wire(doc), 控制=wire(ctrl), 绑定=wire(raw), 映射=wire(mapping), 标尺=wire(spec))
    out, meta = study(packet, {"量体": dict(明细=verbose)}, quiet)
    check(out["回位"] and not meta["已开档"] and out["分档"], "量体实测回位或空场异常")
    out.update(
        进程=meta["进程"],
        已开档=0,
        实测秒=meta["请求秒"],
        复测档数=len(out["分档"]),
        范围="世界毫米，按当前三角面和指定档位计算。间距为无符号最近距离，穿插和量尺超限单列。",
    )
    for k, v in (("配方", doc), ("控制", ctrl), ("绑定", raw), ("随面映射", mapping), ("标尺", spec)):
        if v is not None:
            out[k + "摘要"] = stamp(v)
    return out, 2 if out["未过"] else 0


def command(args, verbose, quiet):
    if args == ["--示例"]:
        from measure_accept import example

        return run(*example(), verbose=verbose, quiet=quiet)
    check(
        len(args) in (2, 4, 6, 8)
        and args.count("-") <= 1
        and args[2::2] == ["--控制", "--绑定", "--随面映射"][: len(args) // 2 - 1],
        USAGE,
    )
    return run(*[read_recipe(k) for k in args[:2] + args[3::2]], verbose=verbose, quiet=quiet)
