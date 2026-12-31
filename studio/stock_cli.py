"""Portable one-port pieces and reversible same-topology installations."""

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.stock import Port, decode, preview
from loft_payload import publish
from station import read_recipe

USAGE = (
    "通用件 绑定件 source.blend plan.json part.blend [--回装] | 通用件 建库 candidate.json [候选2.json ...] | 提取 assembly.json selection.json | 预览 candidate.json [--镜像] | "
    "试装 assembly.json selection.json candidate.json [adjust.json] | --示例。可加 --回装 或 --样件"
)


def guide():
    return dict(
        用法=USAGE,
        选区=dict(
            来源="组合配方的规范摘要",
            部件="柄",
            面组=["握把", "尾端"],
            定位=dict(名称="软握把", 类别="其他", 侧别="左", 横向=[1, 0, 0], 上向=[0, 0, 1]),
        ),
        微调=dict(比例=[0.98, 1.0, 1.02], 过渡圈=6, 偏移mm=[0, 0, 0], 限移mm=8.0),
        绑定件示例={"名称":"Tip","骨架":"Rig","网格":{"Shell":{"点组":"Tip"},"Cap":{}},"时刻":[1,3.5,6]},
        绑定件说明="保留完整骨架与明确网格。点组或正值点属性指定局部，空表取整件。新文件冷开复测，已有件用 --回装 只读比较。",
        说明="候选为单接口局部网格。试装按接口和布线逐面配对，保留选区外各点和原网格点序。配方仅含静态面，旧控制、骨权和动作应单独复验。",
    )


def run(args, quiet, verbose):
    from session_client import study

    args = list(args)
    if args[:1] == ["绑定件"]:
        from stock_bound import bound

        check(len(args) == 4 or (len(args) == 5 and args[-1] == "--回装"), USAGE)
        return bound(*args[1:4], verify=len(args) == 5), 0
    if args[:1] == ["建库"]:
        from stock_library import build_library

        return build_library(args[1:]), 0
    mode = None
    for flag in ("--样件", "--回装"):
        if flag in args:
            check(mode is None, USAGE)
            mode = flag[2:]
            args.remove(flag)
    check(args and args.count("-") <= 1, USAGE)
    mirror = "--镜像" in args
    if mirror:
        args.remove("--镜像")
        check(args and args[0] == "预览", USAGE)
    out = {}
    if args == ["--示例"]:
        from stock_test import example

        doc, rule = example()
        p = Port(doc, rule)
        part = p.part
        settings = dict(比例=[1.06, 0.97, 1.025], 过渡圈=5)
        data, rec = p.apply(part, settings)
        out.update(原配方=str(publish(doc)), 选区=str(publish(rule)), 微调=str(publish(settings)), 试装=rec)
    elif len(args) == 3 and args[0] == "提取":
        doc, rule = map(read_recipe, args[1:])
        p = Port(doc, rule)
        part = p.part
        data = preview(part)
        out.update(原配方=str(publish(doc)), 选区=str(publish(rule)))
    elif len(args) == 2 and args[0] == "预览":
        part = read_recipe(args[1])
        data = preview(part, "右" if mirror else "左")
    elif len(args) in (4, 5) and args[0] == "试装":
        doc, rule, part = map(read_recipe, args[1:4])
        settings = read_recipe(args[4]) if len(args) == 5 else {}
        p = Port(doc, rule)
        data, rec = p.apply(part, settings)
        out.update(原配方=str(publish(doc)), 选区=str(publish(rule)), 试装=rec)
    else:
        raise ValueError(USAGE)
    metrics = decode(part)["topo"]
    out.update(
        名称=part["名称"],
        类别=part["类别"],
        候选=str(publish(part)),
        候选摘要=part["摘要"],
        配方=str(publish(data)),
        配方摘要=stamp(data),
        接口点数=len(part["接口"]),
        点数=metrics["点数"],
        面数=metrics["面数"],
    )
    if verbose:
        out.update(接口=part["接口"], 面组=part["面组"])
    if mode:
        record, details = study(data, mode, quiet)
        out.update(**details, **record)
        if record.get("提示"):
            return out, 2
    return out, 0
