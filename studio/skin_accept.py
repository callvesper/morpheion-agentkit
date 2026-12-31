"""Independent articulated material transfer checks on a soft pad."""

import numpy as np

from morpheion_agentkit.skinfield import pack
from morpheion_agentkit.retopology import Draft
from morpheion_agentkit.pose import stamp
from topology_accept import example


def demo():
    doc, name, ops, pens, ctrl = example("局部环切")
    d = Draft(doc, name).run(ops, pens, ctrl)
    t = np.clip((d.original.p[:, 0] + 3) / 7.0, 0.0, 1.0)
    b = dict(
        来源=stamp(d.source),
        部件=name,
        骨骼=[
            dict(名称="根", 头mm=[-9, 0, -0.75], 尾mm=[-5, 0, 0]),
            dict(名称="摆动", 头mm=[-5.0, 0.0, 0.0], 尾mm=[7.0, 0.2, 0.3], 父="根"),
        ],
        余量骨="根",
        权重={"摆动": pack(t)},
        保护=[220],
        每点上限=2,
        试姿=[
            dict(名称="校准摆动", 动作="全开", 旋转度={"摆动": [0, 0, 14]}, 校准=True),
            dict(名称="反向", 动作="中间", 旋转度={"摆动": [0, 0, -9]}),
            dict(名称="复合", 动作="全开", 旋转度={"摆动": [3, -2, 7], "根": [0, 3, -2]}),
        ],
    )
    return d, b


def inverse_demo():
    from morpheion_agentkit.skinfield import Binding

    d, spec = demo()
    doc, ctrl, rest = d.source, d.program, d.original.p
    truth = Binding(doc, ctrl, spec)
    x, y, z = rest.T
    ids = np.flatnonzero((abs(x) <= 2) & (abs(y) <= 3) & (y != 0) & (z == 0))
    prior = truth.w.copy()
    prior[ids, 1] += 0.06
    prior[ids, 0] -= 0.06
    raw = truth.encode(doc, prior)
    rig = Binding(doc, ctrl, raw)
    cases = {}
    for name, ref, rot, _ in rig.poses[1:]:
        p = rig.positions(rest, ref)
        base, goal = rig.deform(p, rot), truth.deform(p, rot)
        cases[name] = dict(点对mm=[[int(i), *base[i].tolist(), *goal[i].tolist()] for i in ids])
    task = dict(
        来源=stamp(doc),
        控制=stamp(ctrl),
        绑定=stamp(raw),
        可调骨=rig.keys,
        点号=ids.tolist(),
        偏差上限=0.08,
        邻差上限=0.07,
        容差mm=0.001,
        目标面=dict(阶段="蒙皮后", 坐标系="世界mm", 逐姿=cases),
    )
    return doc, ctrl, raw, task


def comparison_demo(weight=True, key=True):
    """Known corrections. The swing calibrates weights, the reverse motion calibrates the key."""
    doc, ctrl, raw, task = inverse_demo()
    raw["试姿"][1]["校准"] = True
    task.update(
        绑定=stamp(raw),
        调权档=["校准摆动"],
        补形=dict(名称="承压", 姿势="反向", 同用={"复合": 0.5}, 限移mm=0.5),
    )
    from morpheion_agentkit.skinfield import Binding
    from morpheion_agentkit.function_mesh import unpack

    rest = unpack(doc["部件"][0]["形体"]["函数面"])[1]
    rig = Binding(doc, ctrl, demo()[1] if weight else raw)
    for name, ref, rot, _ in rig.poses[1:]:
        sample = task["目标面"]["逐姿"][name]
        motion = np.zeros_like(rest)
        motion[:, 2] = {"校准摆动": 0.0, "反向": 0.06, "复合": 0.03}[name]
        shift = rig.deform(rest + motion, rot) - rig.deform(rest, rot)
        for row in sample["点对mm"]:
            if not weight:
                row[4:] = row[1:4]
            if key:
                row[4:] = (row[4:] + shift[row[0]]).tolist()
    return doc, ctrl, raw, task


def verify(quiet=True, export=False):
    from morpheion_agentkit.core import check
    from skin_cli import run
    from morpheion_agentkit.skinfield import Binding
    from loft_payload import read
    from storage import sha
    from pathlib import Path

    d, spec = demo()
    result = {}
    views = {}
    pid = None
    for mode in ("插值", "拟合", "随面"):
        report, rc = run(
            d,
            spec,
            fit=mode == "拟合",
            follow=mode == "随面",
            verbose=True,
            quiet=quiet,
            export=export and mode == "随面",
        )
        if pid is None:
            pid = report["进程"]
        check(
            report["进程"] == pid
            and not report["已开档"]
            and report["回位"]
            and report["迁移"]["保护权重峰差"] == 0
            and report["保留点峰差mm"] == 0,
            "权重回位或保护点变化",
        )
        if mode != "随面":
            check(
                rc == 2
                and "配方" not in report
                and "绑定" not in report
                and "工程" not in report
                and report["映射峰差mm"] > 0.001
                and any("材料点超差" in r["原因"] for r in report["未过"]),
                "骨权超限没有拒收",
            )
        else:
            check(
                rc == 0
                and report["映射峰差mm"] < 1.0e-5
                and report["双向峰差mm"] < 1.0e-5
                and report["随面"]["新增点数"] == 15
                and not report["未过"],
                "随面精度不符",
            )
            old = Binding(d.before, d.prior_control, read(Path(report["原绑定"]).stem))
            new = Binding(d.after, d.control, read(Path(report["绑定"]).stem))
            check(
                np.array_equal(old.w, new.w[: old.count])
                and np.array_equal(old.w, Binding(d.source, d.program, spec).w),
                "原件权重或撤回地址有误",
            )
            if export:
                check(
                    report["冷开"]["保留手改"]
                    and report["冷开"]["求值档数"] == 4
                    and report["冷开"]["插件重放"]
                    and report["冷开"]["复位一致"]
                    and sha(Path(report["工程"])) == report["工程sha256"],
                    "独立工程或动作复查失败",
                )
                from multiview_cli import run as render

                shots = [
                    dict(
                        名称=title, 中心mm=[0, 0, 0], 姿势=title, 角度=[-10, 55], 画宽mm=28, 尺寸=[320, 320]
                    )
                    for title in ("静止", "复合")
                ]
                for label, prefix in [("原网", "原"), ("新网", "")]:
                    sample = render(
                        *[
                            read(Path(report[prefix + "配方"]).stem),
                            shots,
                            read(Path(report[prefix + "控制"]).stem),
                            True,
                            read(Path(report[prefix + "绑定"]).stem),
                        ],
                        mapping=read(Path(report["随面映射"]).stem) if not prefix else None,
                    )
                    expected = {r["名称"]: r["求值摘要"] for r in report[label]}
                    check(
                        all(expected[r["机位"]["姿势"]] == r["求值摘要"] for r in sample["视图"])
                        and sample["视图"][0]["求值摘要"] != sample["视图"][1]["求值摘要"],
                        "多视骨架实测不一致",
                    )
                    views[label] = len(sample["视图"])
        result[mode] = dict(
            处理="通过" if not rc else "超差拒收",
            材料峰差mm=report["映射峰差mm"],
            双向峰差mm=report["双向峰差mm"],
            逐档峰差mm={r["名称"]: r["映射峰差mm"] for r in report["新网"]},
        )
    check(result["拟合"]["材料峰差mm"] < result["插值"]["材料峰差mm"], "拟合没有改善试片")
    # Neutral intermediary frame for nearly antiparallel parent and child.
    # The real armature and the mesh must continue sharing their local origin.
    variant = dict(
        spec,
        骨骼=[
            dict(名称="根", 头mm=[0, 0, 0], 尾mm=[0, 0, 20]),
            dict(名称="摆动", 头mm=[-5, 0, 0], 尾mm=[-4.8, -0.3, -5.0], 父="根"),
        ],
    )
    ctrl = dict(d.program, 局部原点={"软垫": [0.0, 0.0, 1000.0]})
    alt = Draft(d.source, d.name).run(d.ops, None, ctrl)
    other, rc = run(alt, variant, follow=True, verbose=True, quiet=quiet)
    check(
        not rc
        and other["进程"] == pid
        and list(other["实际回读"]["新"]["静置辅助骨"]) == ["摆动"]
        and max(other["各网求值峰差mm"]) < 0.001,
        "近反向骨骼或局部原点不符",
    )
    from skin_cli import inverse, comparison

    doc, ctrl, prior, task = inverse_demo()
    fitted, rc = inverse(doc, ctrl, prior, task, quiet=quiet, export=export)
    check(
        not rc
        and fitted["回位"]
        and fitted["进程"] == pid
        and read(Path(fitted["原绑定"]).stem) == prior
        and np.max(
            abs(Binding(doc, ctrl, read(Path(fitted["绑定"]).stem)).w - Binding(doc, ctrl, spec).w)
        )
        < 1e-9,
        "原网格反求或原绑定回读不符",
    )
    compared, rc = comparison(*comparison_demo(), quiet=quiet, export=export)
    check(
        not rc
        and compared["推荐"] == "调权后补形"
        and all(item["复验"]["回位"] and item["复验"]["档数"] == 4 for item in compared["方案"].values()),
        "四组方案推荐或回位不符",
    )
    return dict(
        方案比较=compared,
        原网格反求=fitted,
        进程=pid,
        回位=True,
        已开档=0,
        保留权重不变=True,
        原件可回读=True,
        对照=result,
        多视实测=views,
        局部原点辅助骨=other["实际回读"]["新"],
        工程=report.get("工程"),
        冷开=report.get("冷开"),
    )
