"""Transfer bone weights through a topology transaction and measure both real armatures."""

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.routes import number, vec
from morpheion_agentkit.skinfield import Binding, migrate
from loft_payload import publish, wire
from session_client import study
from station import read_recipe
from topology_cli import replay

USAGE = "权重 [--反求 | --比较] assembly.json controls.json binding.json target.json [--工程] [--明细] 或 权重 [--反求 | --比较] --示例 或 权重 T码 binding.json [--拟合 | --随面] [--限差 mm] [--法向上限 度] [--工程 [--特写 X Y Z 高度mm]] [--明细] 或 权重 --示例 [选项]"


def reasons(report, tolerance, angle):
    failures = []
    old, new = report["原"], report["新"]
    check(old["骨数"] == new["骨数"] and len(old["分档"]) == len(new["分档"]), "骨骼或复测档数变化")
    for title, part in (("原", old), ("新", new)):
        for row in part["分档"]:
            why = []
            if row["求值峰差mm"] >= 0.001:
                why.append("骨架或形态求值超差")
            if row["自交"] or row["交叉"]:
                why.append("自交或部件交叉")
            if any(row["面角"][k] for k in ("全部退化三角数", "反向三角面数", "局部非凸面数")):
                why.append("退化、反向三角或局部非凸")
            if title == "新":
                if row["法向缺测"] or max(row["新点法向差度"], row["旧点法向差度"]) > angle:
                    why.append("法向超限或缺测")
                if not row.get("全部改面取样", True):
                    why.append("改面未完整取样")
                if row["双向峰差mm"] > tolerance:
                    why.append("表面超差")
                if row["映射峰差mm"] > tolerance:
                    why.append("材料点超差")
                if row["保留点峰差mm"] >= 0.001:
                    why.append("保留点偏移")
            if why:
                failures.append(dict(网格=title, 名称=row["名称"], 原因=why))
    return failures


def run(
    d,
    spec,
    fit=False,
    follow=False,
    tolerance=0.001,
    angle=5.0,
    *,
    verbose=False,
    quiet=True,
    export=False,
    focus=None,
):
    check(d.program is not None and d.control is not None, "权重需要带动作控制的拓扑码")
    check(not (fit and follow), "拟合与随面分开使用")
    check(export or focus is None, "特写只用于工程")
    tolerance = number(tolerance, 0.0, 100.0, "限差")
    angle = number(angle, 0.0, 180.0, "法向上限")
    orig = Binding(d.source, d.program, spec)
    if follow:
        from morpheion_agentkit.follow_mesh import supports

        supports(d.transfer)
    naive, after, info = migrate(d, orig, fit)
    previous = dict(spec, 来源=stamp(d.before))
    payload = dict(
        原=wire(d.before),
        新=wire(d.after),
        原控=wire(d.prior_control),
        新控=wire(d.control),
        原权=wire(previous),
        新权=wire(after.raw),
        映射=wire(d.transfer.to_data()),
    )
    report, meta = study(payload, {"骨权": {"随面": follow}}, quiet)
    check(
        report["回位"]
        and meta["已开档"] == 0
        and len(report["新"]["分档"]) == len(after.poses)
        and ("随面" in report["新"]) == follow,
        "骨权回装证据不全",
    )
    failed = reasons(report, tolerance, angle)
    out = dict(
        部件=d.name,
        模式="随面" if follow else ("拟合" if fit else "插值"),
        迁移=info,
        映射摘要=d.mapping,
        原绑定摘要=stamp(spec),
        插值摘要=stamp(naive.raw),
        试绑定摘要=stamp(after.raw),
        进程=meta["进程"],
        已开档=0,
        回位=True,
        未过=failed,
        限差mm=tolerance,
        法向上限度=angle,
        复测档数=len(after.poses),
        实测秒=meta["请求秒"],
        范围="仅指定姿势。形态后按线性骨架变形，使用世界静止轴上的父子局部转角。",
    )
    if follow:
        out["随面"] = report["新"]["随面"]
        out["限制"] = "骨架后按材料点重算新增点。新增点不能独立移动。关闭随面后需复查自由权重的误差。"
    out["各网求值峰差mm"] = [max(r["求值峰差mm"] for r in report[k]["分档"]) for k in ("原", "新")]
    out["实际回读"] = {key: {k: v for k, v in report[key].items() if k != "分档"} for key in ("原", "新")}
    for key in ("保留点峰差mm", "映射峰差mm", "双向峰差mm", "新点法向差度", "旧点法向差度"):
        top = max(report["新"]["分档"], key=lambda row: row[key])
        out[key] = top[key]
        if key == "映射峰差mm":
            out.update(峰档=top["名称"], 峰点=top["映射峰点"], 峰点来源=top["峰点来源"])
    if verbose:
        out.update(原网=report["原"]["分档"], 新网=report["新"]["分档"])
    if failed:
        return out, 2
    out.update(
        原配方=str(publish(d.before)),
        原控制=str(publish(d.prior_control)),
        原绑定=str(publish(previous)),
        配方=str(publish(d.after)),
        控制=str(publish(d.control)),
        绑定=str(publish(after.raw)),
    )
    if follow:
        out["随面映射"] = str(publish(d.transfer.to_data()))
    if export:
        from skin_export import project

        out.update(project(d, after.raw, report, follow, focus))
    return out, 0


def inverse(doc, ctrl, raw, task, **kwargs):
    from morpheion_agentkit.skinfield import refit
    from rig_cli import run as verify

    candidate, note = refit(doc, ctrl, raw, task)
    result = dict(
        模式="原网格反求",
        反求=note,
        配方=str(publish(doc)),
        原控制=str(publish(ctrl)),
        原绑定摘要=stamp(raw),
        原绑定=str(publish(raw)),
        反求配方=str(publish(task)),
        未过=note["未过"],
    )
    if note["未过"]:
        return result, 2
    actual, rc = verify(doc, ctrl, candidate, **kwargs)
    result.update(actual)
    return result, rc


def comparison(doc, ctrl, raw, task, *, quiet=True, verbose=False, export=False, focus=None):
    from morpheion_agentkit.skin_compare import compare
    from rig_cli import deliver, evaluate

    evidence = {}

    def verify(mode, program, bound):
        obs, rc = evaluate(doc, program, bound, Binding(doc, program, bound), None, quiet, False)
        if not rc:
            evidence[mode] = obs
        return {k: obs[k] for k in ("未过", "回位", "档数", "求值峰差mm")}

    result, chosen = compare(doc, ctrl, raw, task, verify)
    result.update(
        配方=str(publish(doc)),
        原控制=str(publish(ctrl)),
        原绑定=str(publish(raw)),
        比较配方=str(publish(task)),
    )
    if not verbose:
        for row in result["方案"].values():
            row.pop("逐姿", None)
    if chosen is None:
        return result, 2
    program, bound = chosen
    if export:
        saved, rc = deliver(doc, program, bound, evidence[result["推荐"]], True, focus, False)
        result.update(saved)
        return result, rc
    result.update(控制=str(publish(program)), 绑定=str(publish(bound)))
    return result, 0


def command(args, verbose, quiet):
    args = list(args)
    check(args.count("-") <= 1, USAGE)
    options = {}
    for key, name, n in (
        ("--随面", "follow", 0),
        ("--拟合", "fit", 0),
        ("--限差", "tolerance", 1),
        ("--法向上限", "angle", 1),
        ("--工程", "export", 0),
        ("--特写", "focus", 4),
    ):
        if key not in args:
            continue
        i = args.index(key)
        check(args.count(key) == 1 and len(args) > i + n, USAGE)
        value = True
        if n:
            raw = list(map(float, args[i + 1 : i + n + 1]))
            value = vec(raw, 4, 1.0e5, "特写") if n == 4 else raw[0]
            if n == 4:
                check(1 <= value[-1] <= 1.0e4, "特写高度需要 1–10000 mm")
        options[name] = value
        del args[i : i + n + 1]
    if args[:1] in (["--反求"], ["--比较"]):
        check(
            set(options) <= {"export", "focus"} and ("focus" not in options or "export" in options), USAGE
        )
        if args[1:2] == ["--report"]:
            from loft_payload import report_inputs

            check(len(args) == 3, "weights --compare|--inverse --report run.json")
            task = "比较配方" if args[0] == "--比较" else "反求配方"
            inputs = report_inputs(read_recipe(args[2]), baseline=True, task=task)
        elif args[1:] == ["--示例"]:
            from skin_accept import inverse_demo, comparison_demo

            inputs = comparison_demo() if args[0] == "--比较" else inverse_demo()
        else:
            check(len(args) == 5 and not any(k.startswith("--") for k in args[1:]), USAGE)
            inputs = [read_recipe(k) for k in args[1:]]
        action = comparison if args[0] == "--比较" else inverse
        return action(*inputs, **options, verbose=verbose, quiet=quiet)
    if args == ["--示例"]:
        from skin_accept import demo

        d, spec = demo()
    else:
        check(len(args) == 2 and not any(k.startswith("--") for k in args), USAGE)
        d = replay(args[0])
        spec = read_recipe(args[1])
    result, rc = run(d, spec, **options, verbose=verbose, quiet=quiet)
    if args != ["--示例"]:
        result["拓扑码"] = args[0]
    return result, rc
