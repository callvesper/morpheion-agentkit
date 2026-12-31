"""Exercise native evaluation, editable exports, occlusion guards and an unsafe arc."""

from copy import deepcopy

from morpheion_agentkit.core import check
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.pose_correct import apply
from rig_cli import example, run
from station import read_recipe
from rig_test import automatic_example, joint_proposal, proposal, surface_example


def verify(quiet=True, export=False, desktop=False):
    from plugin_build import build

    if export or desktop:
        build()
    doc, ctrl, raw = example()
    input_stamp = stamp([doc, ctrl, raw])
    rulers = dict(
        来源=stamp(doc),
        选区=dict(块=dict(部件="甲")),
        标志=dict(端点=dict(选区="块", 点=3)),
        视窗=[
            dict(
                名称="从动件",
                部件="乙",
                期望="可见",
                角度=[0.0, 0.0],
                范围mm=[-3.0, -4.0, 10.0, 5.0],
                格数=[130, 90],
            )
        ],
    )

    def inspect(source, **kwargs):
        return run(doc, ctrl, source, verbose=True, quiet=quiet, **kwargs)

    spec = proposal(doc, ctrl, raw)
    baseline, rc = inspect(raw, rulers=rulers)
    check(not rc and baseline["回位"], "原始姿势不符")
    changed, rc = inspect(raw, rulers=rulers, corrections=spec, export=export, gap=6 if export else None)
    check(
        not rc
        and not changed["未过"]
        and changed["回位"]
        and changed["骨数"] == 2
        and changed["档数"] == 3
        and 0.0 < changed["补形"]["承压"]["回投峰差mm"] < 0.0005,
        "补形失败",
    )
    for i, (old, new) in enumerate(zip(baseline["分档"], changed["分档"], strict=True)):
        a, b = old["求值摘要"], new["求值摘要"]
        check(a["乙"] == b["乙"] and (a["甲"] == b["甲"]) == (i == 0), "补形误带或未生效")
    mixed = dict(raw, 权重={"支架": [[0, 0.25], [3, 0.64]]})
    targets = joint_proposal(doc, ctrl, mixed)
    joint, rc = inspect(mixed, rulers=rulers, corrections=targets, steps=3)
    fit = joint["补形"]["承压"]
    check(
        not rc
        and joint["回位"]
        and joint["档数"] == 7
        and fit["联合均方根mm"] < fit["单姿外推均方根mm"]
        and fit["回投峰差mm"] <= fit["容差mm"],
        "多姿势联合补形失败",
    )
    surface, rc = inspect(mixed, corrections=surface_example(doc, ctrl, mixed))
    check(not rc and surface["回位"] and "点移配方" in surface, "目标面转换失败")
    repeated, rc = inspect(mixed, corrections=read_recipe(surface["点移配方"]))
    check(
        not rc
        and repeated["回位"]
        and all(surface[k] == repeated[k] for k in ("控制摘要", "绑定摘要"))
        and [r["求值摘要"] for r in surface["分档"]] == [r["求值摘要"] for r in repeated["分档"]],
        "目标面转点移后回放不同",
    )
    sweep, auto = automatic_example(doc, ctrl, mixed)
    playback = dict(export=True, gap=4, audit=["承压", "支架", "Y"]) if export else {}
    inferred, rc = inspect(sweep, corrections=auto, **playback)
    note = inferred["补形"]["承压"]
    check(
        not rc and inferred["回位"] and abs(note["同用"]["中"] - 0.5) < 1e-7 and note["同用"]["起"] == 0,
        "自动强度或回位失败",
    )
    dense, rc = inspect(raw, steps=3, rulers=rulers)
    check(not rc and dense["档数"] == 7 and dense["回位"], "短弧加密失败")
    negative = deepcopy(rulers)
    negative["视窗"][0]["期望"] = "遮挡"
    bad, rc = inspect(raw, rulers=negative)
    check(
        rc == 2
        and len(bad["未过"]) == 3
        and all(r["原因"][0]["项目"] == "视窗" for r in bad["未过"])
        and bad["回位"]
        and "配方" not in bad,
        "错误遮挡期望未被拦截",
    )
    check(input_stamp == stamp([doc, ctrl, raw]), "改变源数据")
    trials = (baseline, changed, joint, inferred, dense, bad, surface, repeated)
    check(
        len({q["进程"] for q in trials}) == 1 and not any(q["已开档"] for q in trials),
        "复测需同一空场景后台",
    )
    result = dict(
        进程=changed["进程"],
        已开档=0,
        骨数=2,
        有效姿势=3,
        联合补形=fit,
        目标面转换=surface["补形"]["承压"]["目标面转换"],
        点移复现=True,
        自动补形=note,
        扫段档数=dense["档数"],
        补形=changed["补形"],
        原始不变=True,
        随骨未误带=True,
        错误视窗拒收=True,
        回位=True,
        求值峰差mm=changed["求值峰差mm"],
    )
    if export:
        trace = inferred["冷开"]["强度复查"]
        rows = trace["逐帧"]
        check(
            trace["样本数"] == len(rows) == 49
            and [r["帧"] for r in rows] == [1 + i / 2 for i in range(49)]
            and trace["复原峰差mm"] == 0
            and max(r["强度差"] for r in rows if r["档位"]) < 1e-5
            and abs(rows[12]["曲线强度"] - 0.04296875) < 1e-6
            and abs(rows[12]["回放强度"] - 0.078125) < 1e-6
            and 0.092 < trace["强度峰差"]["强度差"] < 0.093
            and trace["位移峰差"]["帧"] == 24
            and 0.0071 < trace["位移峰差"]["位移差mm"] < 0.0073
            and rows[-1]["回放强度"] == rows[0]["回放强度"] == 0,
            "冷开补形强度或回放位移不符",
        )
        result["强度复查"] = {k: v for k, v in trace.items() if k != "逐帧"}
        cold = changed["冷开"]
        check(
            cold["求值档数"] == 3
            and cold["时间轴"]["回读帧数"] == 19
            and cold["保留手改"]
            and cold["插件重放"]
            and cold["复位一致"],
            "动画冷开不符",
        )
        trap = deepcopy(raw)
        trap["骨骼"][1].update(头mm=[2.5, -2.5, 0], 尾mm=[5, 0, 0])
        trap["试姿"] = [dict(名称="越界", 旋转度={"支架": [0, 0, 165]})]
        failed, rc = inspect(trap, export=True, gap=4)
        check(
            rc == 2
            and "工程" not in failed
            and failed["帧数"] == 9
            and [o["帧"] for o in failed["未过"]] == [3, 7]
            and all(o["原因"][0]["项目"] == "部件交叉" and o["原因"][0]["定位"] for o in failed["未过"]),
            "中间帧相撞未拦截",
        )
        result.update(
            试片包=specimen(doc, ctrl, raw, spec, rulers, changed, trap, mixed, targets),
            工程=changed["工程"],
            冷开=cold,
            中途拒收=[q["帧"] for q in failed["未过"]],
            定位样例=failed["未过"][0]["原因"][0]["定位"][0],
        )
    if desktop:
        from adaptive_desktop import run as start

        program, skel, _ = apply(doc, ctrl, raw, spec)
        result["桌面"] = start(
            review=(
                "骨架",
                dict(配方=doc, 控制=program, 绑定=skel, 分档=changed["分档"]),
                ("原位", "复合", "旋臂"),
            )
        )
    return result


def specimen(doc, ctrl, raw, spec, rulers, record, collision, mixed, targets):
    """Distribute just the independently reproducible numerical rig."""
    import hashlib
    import tempfile
    import zipfile
    from pathlib import Path

    from morpheion_agentkit.routes import canonical
    from plugin_build import ARCHIVE, verified
    from storage import ROOT, sha

    verified()
    directory = ROOT / "release"
    target = directory / "rig-check.zip"
    check(not directory.is_symlink() and not target.is_symlink(), "试片不写入链接")
    directory.mkdir(exist_ok=True)
    model = Path(record["工程"])
    check(sha(model) == record["工程sha256"], "试件变化")
    sweep, auto = automatic_example(doc, ctrl, mixed)
    files = {
        "surface.json": canonical(surface_example(doc, ctrl, mixed)).encode(),
        "morpheion-agentkit.zip": ARCHIVE.read_bytes(),
        "rig.blend": model.read_bytes(),
        "rig.json": Path(record["工程记录"]).read_bytes(),
        "readme.txt": (
            "造型台 · 骨架复查试片\n\n"
            "在 Blender 4.5 打开rig.blend。直接播放 1 至 19 帧即可查看。\n"
            "需要点选姿势时，安装并启用同包的 morpheion-agentkit.zip。\n"
            "物体模式选「试样 · 甲」，三维视图按 N 切到「骨架复查」。\n"
            "点「旋臂」「复合」切换姿势，点「静止」回位。\n\n"
            "把下列文件路径换为解压路径，在独立工具目录重测。\n"
            "./cli plugins\n"
            "./cli rig assembly.json controls.json binding.json --correction correction.json --rulers rulers.json --project --frame-gap 6\n"
            "./cli rig assembly.json controls.json mix.json --correction combined.json --steps 3\n"
            "./cli rig assembly.json controls.json mix.json --correction surface.json\n"
            "./cli rig assembly.json controls.json auto-binding.json --correction auto-correction.json --project --frame-gap 4 --audit-strength 承压 支架 Y\n"
            "下面的反例应在第 3、7 帧拦下相撞，命令返回 2。\n"
            "./cli rig assembly.json controls.json reject.json --project --frame-gap 4\n"
        ).encode(),
    }
    for key, obj in zip(
        ("assembly", "controls", "binding", "correction", "rulers", "reject", "mix", "combined", "auto-binding", "auto-correction"),
        (doc, ctrl, raw, spec, rulers, collision, mixed, targets, sweep, auto),
        strict=True,
    ):
        files[key + ".json"] = canonical(obj).encode()
    files["SHA256SUMS"] = "".join(
        hashlib.sha256(value).hexdigest() + "  " + name + "\n" for name, value in files.items()
    ).encode()
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage = Path(tmp) / target.name
        with zipfile.ZipFile(stage, "w") as z:
            for name, value in files.items():
                z.writestr(zipfile.ZipInfo(name), value, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(stage) as z:
            check(
                z.namelist() == list(files) and all(z.read(k) == v for k, v in files.items()),
                "复查试片清单不同",
            )
        stage.replace(target)
    return dict(文件=str(target), sha256=sha(target), 文件数=len(files))
