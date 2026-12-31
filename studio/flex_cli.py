"""Portable joint arc and articulated-chain entry points."""

import tempfile
from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.flex_case import RADII, example, study
from morpheion_agentkit.flex_plan import plan
from loft_payload import publish
from station import read_recipe
from storage import atomic, sha


def guide():
    simple = example()
    return dict(
        运动判别="flex --preflight audit.json 读取显式关节轨迹，先分刚性、留隙和内褶搭盖。详见 overlap --example sample。",
        用法="关节弧 --示例 [弯膝 | 屈肘 | 屈踝 | 斜指节] [--联动] [--工程]，关节弧 table.json，关节弧 --试算 工程.blend table.json [--另存 copy-new.blend]",
        分布扭转="flex --twist patch.json，显式点集、两端点、角度和可选的轴段。只输出同序点，不写入场景。",
        轴线偏移="关节内可选轴线偏移mm，逐行给轴位、横移、深移。先看沿段中线与厚度，单独调中心。首尾偏移为零。",
        量链="关节弧 --量链 工程.blend track.json [--明细]",
        保护="作用区外顶点和未接管骨矩阵保持。独立位移轨可配接管骨与分流骨。原形态和动作保留。",
        操作="在屈伸侧栏选远端骨和内弯方向，或给出对象及轮廓表。核对角度、测站、保护和量链记录。",
        示例=dict(对象=simple["对象"], 配方=simple["配方"]),
        限制="逐整数帧及运动谱提供的半帧校准。其他亚帧、衣物和相邻对象需要复查。被接管骨要保留自由位移。",
        复验="关节弧自测、关节弧复验、关节弧复验 --桌面",
    )


def command(args, detail=False):
    args = list(args)
    if args[:1] == ["--分布扭转"]:
        from morpheion_agentkit.flex_arc import twist_band
        check(len(args) == 2, "flex --twist patch.json")
        spec = read_recipe(args[1])
        fields = {"points", "start", "end", "angle_deg"}
        check(type(spec) is dict and fields <= spec.keys() <= fields | {"span"}, "需 points、start、end、angle_deg，可选 span")
        return {"points": twist_band(**spec).tolist()}, 0
    if (len(args) in (3, 5) and args[0] == "--试算") or (len(args) == 3 and args[0] == "--量链"):
        from interpose_cli import file_run

        result = file_run(args, family="flex" if args[0] == "--试算" else "flex_track")
        if not detail:
            for k in ("逐帧", "弯角离面中心偏差与峰移", "量测", "变化帧"):
                result.pop(k, None)
        return result, 0
    native = "--工程" in args
    move = "--联动" in args
    if move:
        args.remove("--联动")
        check(args[:1] == ["--示例"], "--联动仅用来构建两段链示例")
    if native:
        args.remove("--工程")
    if args[:1] == ["--示例"] and len(args) <= 2:
        spec = example(*args[1:])
        if move:
            from morpheion_agentkit.flex_case import linked

            spec = linked(spec)
    else:
        check(len(args) == 1 and not args[0].startswith("--"), "请查看 帮助 关节弧")
        spec = read_recipe(args[0])
    check(
        type(spec) is dict and type(spec.get("对象")) is str and spec["对象"] and "配方" in spec,
        "请指明对象和配方",
    )
    plan(spec["配方"])
    if "试片" in spec:
        result = study(spec, detail)
    else:
        check(
            not native and set(spec) == {"对象", "配方"},
            "仅含完整试片的配方能从零构建，其他工程请用 --试算",
        )
        result = dict(对象=spec["对象"], 关节数=len(spec["配方"]["关节"]))
    result["文件"] = str(publish(spec))
    if native:
        from flex_study import export

        result.update(export(spec))
    return result, 0


def verify():
    from flex_study import motion

    trials = {}
    for kind in RADII:
        r, _ = command(["--示例", kind, "--工程"])
        again, _ = command(["--示例", kind, "--工程"])
        check(again["复用"] and again["冷开"] == r["冷开"], "工程复用不一致")
        trials[kind] = r["冷开"]
    for sample in ("弯膝", "斜指节"):
        report, _ = command(["--示例", sample, "--联动", "--工程"])
        trial = report["冷开"]
        check(trial.get("中间帧数") == trial["帧数"] - 1 and trial["独立控制拦截"], "联动轨或半帧缺测")
        trials[sample + "联动"] = trial
    check(trials["屈肘"]["原形态数"] > 0, "未覆盖已有校正的动作")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        request = folder / "chain.json"
        dest = folder / "copy.blend"
        raw = example(kind)
        atomic(request, motion(raw))
        src = Path(r["原片"])
        key = sha(src)
        args = ["--试算", str(src), r["文件"]]
        old, _ = command(args)
        new, _ = command(args + ["--另存", str(dest)])
        angle, _ = command(["--量链", str(dest), str(request)], True)
        check(
            old["批次"] == new["批次"] == r["冷开"]["批次"]
            and not old["写入"]
            and new["写入"]
            and new["冷开单撤"]
            and sha(src) == key
            and new["sha256"] == sha(dest)
            and len(angle["逐帧"]) == len(raw["试片"]["弯角度"]),
            "外部试算、单撤或量链不符",
        )
    return dict(试片=trials, 复用一致=True, 原件不变=True, 外部单撤=True, 量链=angle["汇总"])


def desktop():
    from adaptive_desktop import run

    from morpheion_agentkit.flex_case import linked
    return run(
        review=("关节弧", linked(example()), ("原片", "试算", "装入", "核对", "单撤", "直接选骨", "量链"))
    )
