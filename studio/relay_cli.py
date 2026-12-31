"""CLI for selecting one calibrated shape and a piecewise-linear native activation curve."""

from morpheion_core import json_io as json
import os
import subprocess
import tempfile
from pathlib import Path

from morpheion_core.core import check
from morpheion_core.hinge_case import KINDS, Study
from morpheion_core.hinge_case import example as base
from morpheion_core.relay_stroke import timing
from morpheion_core.stretch_relay import options
from loft_payload import publish
from station import read_recipe
from storage import ROOT, atomic
from stretch_relay_check import CUES

USAGE = "回传 recipe.json 或 回传 --示例 [" + " | ".join(KINDS) + "]，均可加 --工程 或 --明细"


def example(kind="弯膝"):
    spec = base(kind)
    peak = len(spec["材料"]["弯角度"]) // 2 + 1
    low, area, step = CUES[kind]
    return dict(
        关节=spec,
        单键=dict(
            校准帧=peak, 起止=[peak - 2, peak + 2], 分段=4, 回传=dict(下限=low, 面积下限=area, 限移mm=step)
        ),
    )


def guide():
    return dict(
        用法=USAGE + "。双轴用 回传 --双轴 recipe.json [--包络 区间.json] 或 回传 --双轴 --示例 [--输出 新目录]。",
        双轴="顺序加权旋转，原位分配权重。配方含数据、通道，可指定求解、权重限改。示例、复核和输入格式见 bend.md。",
        关节="使用折角试片配方。起止含两端，校准姿势在中间，1 / 2 / 4 段分别检查整数帧、半帧、四分之一帧。",
        单键=example()["单键"],
        默认参数=options(),
        过渡="可给过渡帧列表和过渡参数，默认先处理校准帧再处理其前一帧。曲线可逐整数帧指定，首末为 0，校准帧为 1。",
        复核="回传自测、回传复验、折角复验 --桌面。原生姿势通过后只写一个键。挂接到受压层时可单独撤回。",
    )


def command(args, detail=False):
    args = list(args)
    if "--双轴" in args:
        from coupled_cli import command as coupled_command

        args.remove("--双轴")
        return coupled_command(args, detail)
    save = "--工程" in args
    if save:
        args.remove("--工程")
    if args[:1] == ["--示例"] and len(args) <= 2:
        spec = example(*args[1:])
    else:
        check(len(args) == 1 and not args[0].startswith("--"), USAGE)
        spec = read_recipe(args[0])
    check(type(spec) is dict and set(spec) == {"关节", "单键"}, USAGE)
    study = Study(spec["关节"])
    timing(spec["单键"], range(1, len(study.case.angles) + 1))
    if save:
        from relay_study import export

        files = export(spec)
        data = files["冷开"]["回传"]
    else:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "key.json"
            atomic(path, spec)
            proc = subprocess.run(
                [
                    os.environ["BLENDER"],
                    "--factory-startup",
                    "-b",
                    "-Y",
                    "-t",
                    "4",
                    "--python-exit-code",
                    "1",
                    "-P",
                    str(ROOT / "relay_study.py"),
                    "--",
                    str(path),
                    "试算",
                    "-",
                ],
                cwd=ROOT,
                env=dict(os.environ, HOME=temp, OPENBLAS_NUM_THREADS="1"),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            check(proc.returncode == 0, "单键试算失败 " + proc.stdout[-640:])
            data = json.loads((Path(temp) / "readback.json").read_bytes())
        files = {}
    end = {k: v for k, v in data.items() if k != "分帧" or detail}
    if save and not detail:
        files["冷开"] = {k: v for k, v in files["冷开"].items() if k != "回传"}
    return dict(end, 配方=str(publish(spec)), **files), 0


def run():
    from stretch_relay_check import run as mechanical

    values = mechanical()
    bad = []
    raw = example()["单键"]
    f = range(1, 18)
    for k, invalid in [
        ("起止", [9, 12]),
        ("起止", [3, 19]),
        ("分段", 3),
        ("分段", True),
        ("曲线", [0.0, 0.5, 0.0, 0.5, 0.0]),
        ("过渡帧", [9]),
        ("过渡帧", [8, 8]),
        ("过渡帧", [6]),
        ("校准帧", 8.5),
        ("校准帧", True),
        ("起止", [True, 12]),
        ("曲线", [0.0, 0.5, 1.0, 0.0]),
        ("曲线", [0.0, False, 1.0, 0.5, 0.0]),
        ("未登记", 0),
    ]:
        try:
            timing(dict(raw, **{k: invalid}), f)
        except ValueError:
            bad.append(k)
        else:
            raise ValueError("没有拒绝错误参数 " + k)
    cfg = timing(dict(raw, 曲线=[0.0, 0.0, 1.0, 0.0, 0.0]), f)
    check(not cfg["过渡帧"], "不应默认激活静止的过渡帧")
    from morpheion_core.coupled_case import run as solve, strip
    pairs = []
    for tilted in (False, True):
        spec, geometry = strip(tilted)
        spec['滑移mm'] = .3
        spec['求解'].update(jump=.04, fair=.1)
        fields, result = solve(spec, geometry)
        check(result['state'] == 'measured' and result['holdout']['before']['exceeded'] > 0 and
              not fields[:, geometry['locked']].any(), '双轴留出复核失败')
        pairs.append(dict(倾斜轴=tilted, 校准=result['training'], 留出=result['holdout']))
    return dict(values, 区间拦截=bad, 双轴=pairs)


def verify():
    from coupled_study import verify as verify_pair
    results = {}
    for k in KINDS:
        r, _ = command(["--示例", k, "--工程"])
        b, _ = command([r["配方"], "--工程"])
        check(
            b["复用"]
            and b["冷开"] == r["冷开"]
            and r["采样数"] == 17
            and r["形态数"] == int(k != "保留踝")
            and r["采用"]["超限边数"] <= r["原姿"]["超限边数"]
            and r["采用"]["半长受压mm2"] <= r["原姿"]["半长受压mm2"] + 1.0e-7,
            "整段复建不符 " + k,
        )
        results[k] = r
    return dict(回传复验=results, 复用一致=True, 双轴实机=verify_pair())
