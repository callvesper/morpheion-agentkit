"""Passive hair recipes. Blender is only launched on explicit request."""

from morpheion_agentkit.core import check
from morpheion_agentkit.lock_motion import simulate
from morpheion_agentkit.locks import describe, summary
from loft_payload import publish
from station import read_recipe

USAGE = "发束 guide.json [--动态 dynamic.json | --格架 lattice.json] [--工程] [--明细] 或 发束 --示例 [--动态] [--工程]"


def example():
    lock = dict(
        名称="长卷",
        层="主层",
        横点=24,
        槽深=0.13,
        宽向=[1, 0, 0],
        分段=6,
        固定点=2,
        路径=[
            [-8.0, 0.0, 42.0, 3.0, 2.0, 0.0],
            [-12.0, -2.0, 28.0, 10.0, 5.0, -6.0],
            [-10.0, 0.0, 10.0, 14.0, 5.0, 27.0],
            [-3.0, 3.0, -6.0, 12.0, 4.0, 42.0],
            [-9.0, 7.0, -24.0, 8.0, 3.0, 26.0],
            [-11.0, 3.0, -38.0, 3.0, 1.0, -15.0],
            [-6.0, -2.0, -45.0, 0.08, 0.04, -25.0],
        ],
    )
    sheet = dict(
        名称="折光",
        层="主层",
        类型="片",
        横点=7,
        分段=6,
        宽向=[1, 0, 0],
        固定点=2,
        路径=[
            [6.0, 0.0, 40.0, 2.0, 0.0, 8.0],
            [4.0, 0.0, 22.0, 10.0, 1.8, 22.0],
            [10.0, 2.0, 4.0, 12.0, 1.4, -2.0],
            [13.0, 5.0, -14.0, 7.0, 1.0, -50.0],
            [8.0, 7.0, -29.0, 4.0, 0.65, -65.0],
            [11.0, 0.0, -42.0, 0.07, 0.0, -100.0],
        ],
    )
    trace = dict(
        名称="细丝",
        层="外层",
        横点=8,
        分段=5,
        固定点=1,
        路径=[
            [11.0, 1.0, 35.0, 0.2, 0.16, 0.0],
            [15.0, 0.0, 22.0, 1.45, 0.75, -13.0],
            [22.0, 1.0, 12.0, 1.7, 0.87, 5.0],
            [23.0, -4.0, -6.0, 1.2, 0.9, 31.0],
            [18.0, -4.0, -21.0, 0.03, 0.02, 74.0],
        ],
    )
    frames = []
    for i in range(29):
        k = min(i, 12)
        x = (6 - abs(k - 6)) / 6
        frames.append(
            dict(
                旋转度=[0.0, 8.0 * x, 12.0 * x],
                位移mm=[3.0 * x, 0.0, 0.0],
                障碍球=[[0.0, 26.0, -14.0, 6.0]],
            )
        )
    return dict(束组=[lock, sheet, trace]), dict(旋心mm=[0.0, 0.0, 40.0], 跟随=0.34, 保速=0.58, 帧=frames)


def grid_example():
    raw = example()[1]
    return dict(
        范围mm=[[-50.0, -50.0, -55.0], [50.0, 50.0, 55.0]],
        格点=[3, 2, 12],
        固定高度mm=15.0,
        过渡mm=47.0,
        旋心mm=raw["旋心mm"],
        帧=[dict(根={k: v for k, v in f.items() if k != "障碍球"}) for f in raw["帧"]],
        收尾帧=6,
    )


def guide():
    spec, dynamic = example()
    return dict(
        用法=USAGE,
        引导=spec,
        动态=dict(dynamic, 帧=dynamic["帧"][:3]),
        格架=dict(grid_example(), 帧=grid_example()["帧"][:3], 收尾帧=0),
        单位="毫米。路径依次为 x y z 全宽 厚度或发片拱高 转角度。固定点从根端开始。",
        范围="动力约束以等时间步给出，首帧初始化。逐帧检查根段、控制段长、网格轴向推进和障碍球。未解算束间接触。",
    )


def command(args, detail=False):
    args = list(args)
    save = "--工程" in args
    if save:
        args.remove("--工程")
    dynamic = None
    field = len(args) > 1 and args[1] == "--格架"
    if args in (["--示例"], ["--示例", "--动态"], ["--示例", "--格架"]):
        spec, motion = example()
        if len(args) == 2:
            dynamic = grid_example() if field else motion
    else:
        check(
            len(args) == 1 or (len(args) == 3 and args[1] in ("--动态", "--格架") and args.count("-") <= 1),
            USAGE,
        )
        spec = read_recipe(args[0])
        if len(args) == 3:
            dynamic = read_recipe(args[2])
            check(type(dynamic) is dict, "需要动态配置")
    layers = describe(spec)
    result = summary(spec, layers, detail)
    if dynamic is not None:
        if field:
            from morpheion_agentkit.flow_grid import coverage, plan

            grid, _, _, stats = plan(dynamic)
            stats.update(coverage(grid, layers, dynamic["固定高度mm"]))
            stats["模式"] = "格架"
        else:
            _, stats = simulate(layers, dynamic)
            stats["模式"] = "逐束"
            if not detail:
                stats.pop("逐帧")
        result.update(动态=stats, 动态文件=str(publish(dynamic)))
    result.update(配方=str(publish(spec)))
    if save:
        from lock_study import export

        result.update(export(spec, dynamic, field))
    return result, 0
