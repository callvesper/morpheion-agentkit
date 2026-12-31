"""Material validation and editable character-independent multi-object rigs."""

from morpheion_agentkit.articulation import angles as extract
from morpheion_agentkit.core import check
from morpheion_agentkit.motion_frames import between
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.routes import vec
from morpheion_agentkit.skinfield import Binding
from loft_payload import publish
from measure_cli import run as measure
from station import read_recipe

USAGE = "骨架 assembly.json controls.json binding.json [--补形 correction.json] [--扫段 每段步数] [--标尺 rulers.json] [--工程 [--帧距 整数] [--强度复查 补形键 骨名 轴] [--特写 X Y Z 高度]] [--明细] 或 骨架 --示例"


def interpolate(doc, ctrl, raw, times):
    check(type(times) is int and 1 <= times <= 48, "每段步数为 1–48 的整数")
    if times == 1:
        return ctrl, raw
    rig = Binding(doc, ctrl, raw)
    check((len(rig.poses) - 1) * times <= 48, "加密后超过 48 个试姿")
    actions = []
    poses = []
    for row, (a, b) in enumerate(zip(rig.poses, rig.poses[1:]), 1):
        va, ra = rig.cases[a[1]]
        vb, rb = rig.cases[b[1]]
        for j in range(1, times + 1):
            t = j / times
            key = b[0] if j == times else f"段{row}·{j}-{times}"

            def scalar(x, y):
                return x * (1.0 - t) + y * t

            def angles(x, y):
                zero = (0.0, 0.0, 0.0)
                return {
                    k: [scalar(i, h) for i, h in zip(x.get(k, zero), y.get(k, zero))]
                    for k in sorted(set(x) | set(y))
                }

            weights = {k: scalar(va.get(k, 0.0), vb.get(k, 0.0)) for k in sorted(set(va) | set(vb))}
            turns = angles(ra, rb)
            zero = (0.0, 0.0, 0.0)
            bones = (
                b[2]
                if j == times
                else {
                    k: extract(between(a[2].get(k, zero), b[2].get(k, zero), t))
                    for k in sorted(set(a[2]) | set(b[2]))
                }
            )
            if all(max(map(abs, v)) < 1.0e-10 for v in bones.values()):
                bones = {}
            action = "静止"
            if any(weights.values()) or any(any(v) for v in turns.values()):
                action = key
                actions.append(dict(名称=key, 形态=weights, 旋转度=turns))
            request = dict(名称=key, 动作=action, 旋转度=bones, 校准=b[3] and j == times)
            if action == "静止" and not any(any(v) for v in bones.values()):
                request["回位"] = True
            poses.append(request)
    working = dict(ctrl, 复测=actions) if actions else ctrl
    skeleton = dict(raw, 试姿=poses)
    Binding(doc, working, skeleton)
    return working, skeleton


def example():
    from pose_accept import example as blocks

    doc, ctrl = blocks()
    raw = dict(
        来源=stamp(doc),
        部件="甲",
        骨骼=[
            dict(名称="根", 头mm=[0, 0, 0], 尾mm=[0, 0, 2]),
            dict(名称="支架", 头mm=[2, 0, 0], 尾mm=[5, 0, 0], 父="根"),
        ],
        余量骨="根",
        权重={},
        随骨={"乙": "支架"},
        试姿=[
            dict(名称="旋臂", 动作="半开", 旋转度={"根": [0, 0, 31], "支架": [0, -13, 8]}),
            dict(名称="复合", 动作="组合", 旋转度={"根": [5, -10, 20], "支架": [0, 22, -17]}),
        ],
    )
    return doc, ctrl, raw


def run(
    doc,
    ctrl,
    raw,
    steps=1,
    rulers=None,
    export=False,
    focus=None,
    gap=None,
    quiet=True,
    verbose=False,
    corrections=None,
    audit=None,
):
    note = {}
    if corrections is not None:
        from morpheion_agentkit.pose_correct import apply

        note = dict(原控制摘要=stamp(ctrl), 原绑定摘要=stamp(raw), 补形摘要=stamp(corrections))
        ctrl, raw, note["补形"], converted = apply(doc, ctrl, raw, corrections, include_targets=True)
    ctrl, raw = interpolate(doc, ctrl, raw, steps)
    binding = Binding(doc, ctrl, raw)
    request = None
    if audit is not None:
        check(
            export and gap is not None and corrections is not None and len(audit) == 3,
            "强度复查需指定补形、工程、帧距及键名、骨名和轴",
        )
        key, bone, axis = audit
        fit = note["补形"].get(key, {})
        check(
            "强度区间" in fit and bone in binding.keys and axis in ("X", "Y", "Z"),
            "复查需要已拟合强度区间的键、已绑定的骨和 X、Y 或 Z 轴",
        )
        row = next(item for item in corrections["补形"] if item["名称"] == key)
        request = dict(键=key, 骨=bone, 轴=axis, 区间=fit["强度区间"], 驱动值=row["驱动值"])
    out, rc = evaluate(doc, ctrl, raw, binding, rulers, quiet, verbose)
    out.update(note)
    if rc:
        if not verbose:
            out.pop("分档")
        return out, rc
    if corrections is not None and any("目标面转换" in r for r in note["补形"].values()):
        out["点移配方"] = str(publish(converted))
    return deliver(doc, ctrl, raw, out, export, focus, verbose, gap, rulers, request)


def evaluate(doc, ctrl, raw, binding, rulers, quiet, verbose):
    """Measure once, keeping ordered pose evidence private until a candidate is selected."""
    if rulers is None:
        rulers = dict(
            来源=stamp(doc),
            选区=dict(主体=dict(部件=binding.name)),
            标志=dict(基点=dict(选区="主体", 点=0)),
        )
    check("姿势" not in rulers, "骨架验证须覆盖全部试姿，请在绑定内选择试姿")
    report, rc = measure(doc, rulers, ctrl, raw, verbose=verbose, quiet=quiet)
    check([r["名称"] for r in report["分档"]] == [r[0] for r in binding.poses], "骨架姿势次序不同")
    out = dict(
        进程=report["进程"],
        已开档=report["已开档"],
        回位=report["回位"],
        档数=len(report["分档"]),
        复测秒=report["实测秒"],
        骨数=len(binding.keys),
        影响骨数峰值=int((binding.w > 0).sum(1).max()),
        随骨=binding.joined,
        未过=report["未过"],
        求值峰差mm=max(r["求值峰差mm"] for r in report["分档"]),
        原始组合摘要=stamp(doc),
        控制摘要=stamp(ctrl),
        绑定摘要=stamp(raw),
        标尺摘要=stamp(rulers),
    )
    out["分档"] = report["分档"]
    return out, rc


def deliver(doc, ctrl, raw, out, export, focus, verbose, gap=None, rulers=None, request=None):
    rows = out["分档"] if verbose else out.pop("分档")
    check(
        not out["未过"]
        and out["绑定摘要"] == stamp(raw)
        and out["控制摘要"] == stamp(ctrl)
        and out["原始组合摘要"] == stamp(doc),
        "复验记录与候选不符",
    )
    out.update(配方=str(publish(doc)), 控制=str(publish(ctrl)), 绑定=str(publish(raw)))
    if export:
        from skin_export import export as save

        out.update(save(doc, ctrl, raw, rows, focus, timeline=gap, rulers=rulers, audit=request))
        if request and "冷开" in out and not verbose:
            out["冷开"]["强度复查"].pop("逐帧")
        if out.get("动画未过"):
            out["未过"] = out.pop("动画未过")
            return out, 2
    return out, 0


def command(args, verbose, quiet):
    args = list(args)
    opts = {}
    for flag, size in (
        ("--工程", 0),
        ("--特写", 4),
        ("--帧距", 1),
        ("--强度复查", 3),
        ("--标尺", 1),
        ("--补形", 1),
        ("--扫段", 1),
    ):
        if flag in args:
            j = args.index(flag)
            check(args.count(flag) == 1 and j + size < len(args), USAGE)
            opts[flag] = args[j + 1 : j + 1 + size]
            del args[j : j + 1 + size]
    export = "--工程" in opts
    check(export or not {"--特写", "--帧距"}.intersection(opts), USAGE)
    focus = None
    if "--特写" in opts:
        focus = vec(list(map(float, opts["--特写"])), 4, 1.0e5, "特写")
        check(1 <= focus[-1] <= 1.0e4, "特写高度应在 1 到 10000 毫米")
    if "--帧距" in opts:
        gap = int(opts["--帧距"][0])
        check(1 <= gap <= 48, "帧距范围为1–48帧")
    else:
        gap = None
    check(args.count("-") + sum(opts.get(k, []).count("-") for k in ("--标尺", "--补形")) <= 1, USAGE)
    if args[:1] == ["--report"]:
        from loft_payload import report_inputs

        check(
            len(args) == 2 or len(args) == 3 and args[2] == "--baseline",
            "rig --report run.json [--baseline]",
        )
        items = report_inputs(read_recipe(args[1]), baseline=len(args) == 3)
    elif args == ["--示例"]:
        items = example()
    else:
        check(len(args) == 3 and not any(k.startswith("--") for k in args), USAGE)
        items = [read_recipe(k) for k in args]
    rulers = read_recipe(opts["--标尺"][0]) if "--标尺" in opts else None
    corrections = read_recipe(opts["--补形"][0]) if "--补形" in opts else None
    return run(
        *items,
        corrections=corrections,
        audit=opts.get("--强度复查"),
        steps=int(opts.get("--扫段", [1])[0]),
        rulers=rulers,
        export=export,
        focus=focus,
        gap=gap,
        quiet=quiet,
        verbose=verbose,
    )
