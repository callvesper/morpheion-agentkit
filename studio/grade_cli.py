"""Safe material recipe revisions on verified native palettes."""

import tempfile
from pathlib import Path

from morpheion_core.core import check
from morpheion_core.grade import Adjustment
from morpheion_core.grade_case import example
from interpose_cli import file_run
from loft_payload import publish
from station import read_recipe
from storage import sha


def guide():
    return dict(
        用法="调色 --示例 [--工程 [--出图]]，调色 table.json，调色 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="调色自测、调色复验、调色复验 --桌面",
        定义="对已验材质批次中的指定配方调色。支持曝光、色阶、丝光和眼球光点，保留原材料与指派。",
        边界="试算后另存新副本。默认按配方名调整全部槽，局部用分槽。保护 UV、色层坐标和眼球结构。",
    )


def draw(result, multi=False):
    from morpheion_core import json_io as json
    import os
    import subprocess

    from session_client import locked
    from storage import ROOT

    model = Path(result["工程"])
    target = model.parent / "capture"
    with locked():
        check(sha(model) == result["冷开"]["sha256"] and not target.is_symlink(), "试件或目录变化")
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=model.parent) as folder:
                dest = Path(folder) / "两色"
                dest.mkdir()
                cmd = [
                    os.environ["BLENDER"],
                    "--factory-startup",
                    "-b",
                    "-Y",
                    "-t",
                    "4",
                    "--python-exit-code",
                    "1",
                    str(model),
                    "-P",
                    str(ROOT / ("edition_study.py" if multi else "grade_study.py")),
                    "--",
                    str(model.with_suffix(".json")),
                    "出图",
                    str(dest),
                ]
                env = dict(
                    os.environ, OPENBLAS_NUM_THREADS="1", HOME=folder, XDG_CONFIG_HOME=folder + "/config"
                )
                p = subprocess.run(
                    cmd,
                    cwd=ROOT,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=900,
                )
                check(
                    not p.returncode and sha(model) == result["冷开"]["sha256"],
                    "试片实拍失败 " + p.stdout[-700:],
                )
                dest.rename(target)
        paths = {}
        for name in ("复调", "首调", "原色") if multi else ("改色", "原色"):
            f = target / (name + ".png")
            side = f.with_suffix(".json")
            check(
                f.is_file() and side.is_file() and not f.is_symlink() and not side.is_symlink(),
                "试片视图不完整",
            )
            rec = json.loads(side.read_bytes())
            check(
                rec["pixel_provenance"] == "FITTED"
                and rec["试件"] == sha(model)
                and rec["批次"] == result["冷开"]["批次"][name]
                and rec["条件"] == name
                and rec["sha256"] == sha(f),
                "原有实拍或状态发生变化",
            )
            paths[name] = str(f)
        check(len(set(sha(Path(p)) for p in paths.values())) == len(paths), "未测到调色差异")
        return paths


def command(args, detail=False):
    render = args == ["--示例", "--工程", "--出图"]
    if render:
        args = args[:-1]
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="grade"), 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 调色")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    spec = doc["配方"] if type(doc) is dict and set(doc) == {"对象", "配方"} else doc
    plan = Adjustment(spec)
    result = dict(
        调色表=str(publish(doc)),
        材质=list(plan.updates),
        原输入=plan.digest,
    )
    if detail:
        result["配方"] = doc
    if len(args) == 2:
        from grade_study import export

        result.update(export(doc))
        if render:
            result["实拍"] = draw(result)
    return result, 0


def verify():
    a, _ = command(["--示例", "--工程"])
    b, _ = command(["--示例", "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], "调色复用不同")
    with tempfile.TemporaryDirectory() as folder:
        source = a["原片"]
        dest = Path(folder) / "copy-new.blend"
        before = sha(Path(source))
        args = ["--试算", source, a["调色表"]]
        trial, _ = command(args)
        actual, _ = command([*args, "--另存", str(dest)])
        check(
            sha(Path(source)) == before
            and trial["批次"] == actual["批次"]
            and actual["分项"] == a["冷开"]["测量"]
            and actual["冷开单撤"]
            and sha(dest) == actual["sha256"],
            "外部试算与调色副本不符",
        )
    return dict(a, 复用一致=True, 外部另存=True)


def desktop():
    from adaptive_desktop import run

    return run(review=("调色", example(), ("试架", "试算", "装入", "核对", "整撤")))
