"""Sequential, reversible trial strokes on an explicit sample."""

import numpy as np
from morpheion_agentkit.atelier import change, component
from morpheion_agentkit.core import check
from morpheion_agentkit.loft import build
from morpheion_agentkit.series import Stack
from loft_payload import publish
from region_cli import independent
from series_check import observe, brief, concise
from station import read_recipe

USAGE = "连雕 assembly.json operations.json [--联解] [--部件 名称] [--回装] [--控制 controls.json [--扫段 N] [--视窗 view.json] [--量尺 ruler.json]] [--明细 | --简报] 或 连雕 --示例 [精修 | 曲带 | 联解 | 逐笔动作]"


def example():
    from adaptive_accept import specimen

    item, _ = specimen(41, 0, 0.15, 0.6, False)
    return dict(部件=[item]), [dict(半径=8, 控点=[dict(定位=i, 法向=0.08)]) for i in (834, 846)] + [
        "撤回",
        "恢复",
    ]


def run(
    doc,
    ops,
    name=None,
    live=False,
    verbose=False,
    quiet=True,
    *,
    program=None,
    rulers=None,
    windows=None,
    steps=None,
):
    check(program is not None or rulers is windows is steps is None, "扫段、视窗、量尺需要给 --控制")
    item = component(doc, name)
    name = item["名称"]
    check("函数面" in item["形体"] and not item.get("厚度"), "连雕需要未加厚函数面")
    mesh, _ = build(item["形体"])
    stack = Stack(mesh).apply(ops)
    pens = [r["pen"] for r in stack.effective]
    new = change(doc, name, [("加笔", p) for p in pens])
    part = component(new, name)
    moved, notes = build(part["形体"])
    check(np.array_equal(moved["v"], stack.mesh["v"]), "笔序重放点位不符")
    delta = moved["v"] - mesh["v"]
    changed = np.any(delta != 0, axis=1)
    out = dict(
        部件=name,
        操作数=len(ops),
        留笔=len(pens),
        影响点=int(changed.sum()),
        累计峰移mm=round(float(np.linalg.norm(delta, axis=1).max()), 8),
        重放一致=True,
    )
    history = notes.get("修形", [])
    if type(history) is dict:
        history = [history]
    out["提示"] = [s for e in history for s in e.get("提示", [])]
    if any("联解笔" in r["pen"] for r in stack.effective):
        out["联解"] = [
            {
                k: r["row"][k]
                for k in (
                    "联解笔数",
                    "原目标误差mm",
                    "最大目标误差mm",
                    "联解前折角差度",
                    "折角差度",
                    "最大调整mm",
                )
            }
            for r in stack.effective
            if "联解笔" in r["pen"]
        ]
    if verbose:
        out.update(
            重放笔=pens,
            逐笔=[r["row"] for r in stack.effective],
            后笔带动mm=[e.get("后笔带动mm") for e in history],
        )
    out["复查"] = [brief(r["row"]["复查"]) for r in stack.effective]
    out["未覆盖"] = []
    if program is None:
        out["未覆盖"].append("未指定动作控制")
    if live or program is not None:
        if observe(doc, name, stack, quiet, verbose, out, program, rulers, windows, steps):
            return out, 2
    else:
        out["待查"] = "未回装。自交、部件交叉和实际求值另验"
        out["未覆盖"].append("未回装")
    out["配方"] = str(publish(new))
    return out, 0


def command(args, verbose, quiet):
    args = args.copy()
    small = "--简报" in args
    if small:
        check(not verbose and args.count("--简报") == 1, "简报与明细二选一")
        args.remove("--简报")
        verbose = True
    check(args.count("-") <= 1, "标准输入仅能使用一次")
    flags = {}
    for opt in ("--回装", "--联解", "--部件", "--控制", "--量尺", "--视窗", "--扫段"):
        if opt not in args:
            continue
        i = args.index(opt)
        args.pop(i)
        check(opt not in args, "重复参数 " + opt)
        if opt in ("--回装", "--联解"):
            flags[opt] = True
            continue
        check(i < len(args), USAGE)
        value = args.pop(i)
        if opt == "--扫段":
            check(value.isdigit() and len(value) <= 2, "扫段需要每段步数")
            value = int(value)
        elif opt != "--部件":
            value = read_recipe(value)
            if opt == "--控制":
                check(type(value) is dict, "控制需要动作对象")
            else:
                check(type(value) is list and value, opt + " 需要非空数组")
        flags[opt] = value
    sample = None
    if args == ["--示例", "精修"]:
        from precision_accept import sample as coupon

        doc = coupon("凹沟", angle=23)
        ops = [dict(精修="顺接", 定位=3280, 半径=8, 保持体量=True)]
        sample = "精修"
    elif args == ["--示例", "曲带"]:
        from ribbon_accept import specimen

        doc, ops = specimen()
        sample = "曲带"
    elif args == ["--示例", "联解"]:
        doc, _ = example()
        ops = [dict(半径=10, 控点=[dict(定位=k, 位移=[0, 0, 0.17])]) for k in (840, 847)]
        flags["--联解"] = True
        sample = "联解"
    elif args == ["--示例", "逐笔动作"]:
        from pose_accept import paired_args

        check(set(flags) <= {"--回装", "--扫段"}, "逐笔动作示例已有控制、量尺和视窗")
        x = paired_args()
        doc, flags["--控制"], first, flags["--量尺"], flags["--视窗"] = [
            read_recipe(x[i]) for i in (0, 1, 3, 5, 7)
        ]
        ops = [first, dict(半径=5, 控点=[dict(定位=214, 法向=0.03)], 保持前笔=True)]
        sample = "逐笔动作"
    elif args == ["--示例"]:
        doc, ops = example()
    else:
        check(len(args) == 2, USAGE)
        doc, ops = independent(read_recipe(args[0])), read_recipe(args[1])
    if flags.get("--联解"):
        check(type(ops) is list, "联解需要操作数组")
        ops = ops + ["联解"]
    name = flags.get("--部件")
    program = flags.get("--控制")
    if name is None and program is not None:
        name = program.get("主件")
    out, code = run(
        doc,
        ops,
        name,
        flags.get("--回装", False),
        verbose,
        quiet,
        program=program,
        rulers=flags.get("--量尺"),
        windows=flags.get("--视窗"),
        steps=flags.get("--扫段"),
    )
    if sample and not code:
        out["起点"] = str(publish(doc))
        if verbose:
            out["示例操作"] = ops
    return (concise(out) if small else out), code
