"""Cloth charts are passive data. The caller must explicitly request an editable study."""

import math

from morpheion_agentkit.cloth import Cloth
from morpheion_agentkit.cloth_motion import simulate
from morpheion_agentkit.core import check
from loft_payload import publish
from station import read_recipe

USAGE = "裁片 panels.json [--动态 steps.json] [--明细] [--工程] 或 裁片 --示例 [--动态 | --松弛 | --放量 | --整面] [--工程]，改衣用 裁片 panel.json --放量 section.json 或 --整面 avoid.json"


def example():
    def panel(k):
        rows = []
        for z, r in [(58.0, 18.0), (45.0, 19.0), (26.0, 25.0), (0.0, 36.0)]:
            row = []
            for i in range(6):
                a = (i / 5 + k - 1) * 0.93
                row.append([round(r * math.sin(a), 7), round(-r * math.cos(a), 7), z])
            rows.append(row)
        return dict(
            名称=("前片", "邻片")[k],
            引导=rows,
            加密=[6, 4],
            固定行=1,
            褶形=[dict(振幅mm=2.6, 波数=2, 偏转度=33, 收边=True)],
        )

    spec = dict(
        名称="双片弧摆",
        裁片=[panel(0), panel(1)],
        间隙mm=1.6,
        厚度mm=0.38,
        缝合=[dict(甲=["前片", "右"], 乙=["邻片", "左"])],
    )
    keys = []
    for i in range(37):
        t = min(i, 24) * math.pi / 12
        move = 1.0 - math.cos(t)
        keys.append(
            dict(
                旋转度=[0.7 * move, 0.0, 2.8 * move],
                位移mm=[1.9 * move, 0.2 * move, 0.0],
                障碍球=[[0.0, -44.1 + 2.48 * move, 5.0, 6.3]],
                外力步移mm=[0.07 * move, 0.0, -0.035 * move],
            )
        )
    return spec, dict(旋心mm=[0.0, 0.0, 58.0], 保速=0.64, 跟随=0.32, 收尾帧=8, 帧=keys)


def relaxation():
    import numpy as np

    p = np.linspace(-1.0, 1.0, 13)[None, :]
    t = np.linspace(0.0, 1.0, 17)[:, None]
    x = (21.0 + t * 12.0) * p
    y = (1.2 + 2.9 * t) * np.sin(np.pi * (p * 2.2 + 0.35 * t))
    z = 69.0 - 69.0 * t + 3.0 * (p * p - 1.0) * t
    guide = np.stack([x, y, z], axis=-1).round(8)
    spec = dict(名称="斜纹披片", 厚度mm=0.23, 裁片=[dict(名称="披片", 固定行=2, 引导=guide.tolist())])
    poses = []
    for i in range(17):
        w = 0.5 - 0.5 * math.cos(i * math.pi / 8.0)
        target = guide.copy()
        target[:, :, 0] += w * (8.0 * t + 12.0 * p * t * t)
        target[:, :, 1] += w * (5.0 * np.sin(3.0 * p + t) * t + 3.5 * p)
        target[:, :, 2] += w * (4.0 * np.sin(4.0 * p + 2.0 * t) * t + 1.0)
        poses.append(dict(内面mm=target.reshape(-1, 3).round(8).tolist()))
    return spec, dict(
        松弛=dict(迭代=48, 保护行=3, 保形=0.0008, 平滑=0.003, 横向权重=2.0, 应变上限=0.15), 帧=poses
    )


def guide():
    from recut_examples import ease_example, face_example

    spec, run = example()
    return dict(
        用法=USAGE,
        片组=spec,
        动态=dict(run, 帧=run["帧"][:3], 收尾帧=0),
        单位="毫米。每片按行给出等长的坐标列表，朝外方向为行方向叉乘列方向。固定行从第一行算起。",
        松弛="单张开放裁片可用 --动态 target.json。顶层给 松弛 参数和 帧，每帧只给 内面mm 的同序坐标。用 --示例 --松弛 生成两份输入。",
        放量参数=ease_example()[1],
        整面说明="以显式闭合三角面承载，承载点mm 属于世界坐标。整面自动在 Blender 创建工程并复验。",
        整面参数={k: v for k, v in face_example()[1].items() if k not in ("承载点mm", "三角")},
        范围="接缝按材料点共用，保护间隙按每一帧的三角形和障碍球检查。间隙mm 为相对引导面沿法线的偏移。",
    )


def adjust(args, save, detail):
    from recut_examples import ease_example, face_example

    if args == ["--示例", "--放量"]:
        spec, params = ease_example()
    elif args == ["--示例", "--整面"]:
        spec, params = face_example()
    else:
        check(
            len(args) == 3
            and args[1] in ("--放量", "--整面")
            and args.count("-") <= 1
            and "--示例" not in args,
            USAGE,
        )
        spec, params = read_recipe(args[0]), read_recipe(args[2])
    Cloth(spec)
    result = {}
    if args[1] == "--放量":
        from morpheion_agentkit.cloth_grade import EaseField

        fitted, report = EaseField(params).tailor(spec)
        result["放量"] = report
        if save:
            from cloth_study import export

            result.update(export(fitted, None))
    else:
        from recut_study import export

        result.update(export(spec, params))
        row = result["冷开"]
        fitted = row.pop("修正配方")
        if not detail and row["处理"]:
            row["处理"].pop("修正记录", None)
        result["整面"] = row["整面读回"]
    result.update(Cloth(fitted).summary())
    result.update(原片=str(publish(spec)), 参数=str(publish(params)), 配方=str(publish(fitted)))
    return result, 0


def command(args, detail=False):
    args = list(args)
    save = "--工程" in args
    if save:
        args.remove("--工程")
    if "--放量" in args or "--整面" in args:
        return adjust(args, save, detail)
    if args == ["--示例", "--松弛"]:
        spec, dynamic = relaxation()
    elif args in (["--示例"], ["--示例", "--动态"]):
        spec, dynamic = example()
        if len(args) == 1:
            dynamic = None
    else:
        check(len(args) == 1 or (len(args) == 3 and args[1] == "--动态" and args.count("-") <= 1), USAGE)
        spec = read_recipe(args[0])
        dynamic = read_recipe(args[2]) if len(args) == 3 else None
        check(len(args) == 1 or type(dynamic) is dict, "请输入动态配置")
    fabric = Cloth(spec)
    result = fabric.summary()
    if dynamic is not None:
        _, stats = simulate(fabric, dynamic)
        if not detail:
            stats.pop("分帧")
        result.update(动态=stats, 动态文件=str(publish(dynamic)))
    result.update(配方=str(publish(spec)))
    if save:
        from cloth_study import export

        result.update(export(spec, dynamic))
    return result, 0
