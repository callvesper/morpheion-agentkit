"""Explicit image samples and native, editable EEVEE colour studies."""

from morpheion_core import json_io as json
import os
import subprocess
import tempfile
from pathlib import Path

from morpheion_core.core import check
from morpheion_core.paint_case import example, programs
from morpheion_core.pigment import PAINTS
from loft_payload import publish
from station import read_recipe
from storage import ROOT, atomic, sha

USAGE = "材质 --示例 或 材质 recipe.json，均可追加 --工程、--出图、--明细"
SWATCH = "取色 reference.png palette.json [--明细]。JPEG 同样支持。"


def guide():
    return dict(
        入口=USAGE,
        取色=SWATCH,
        样式=list(PAINTS),
        试片=example(),
        色站例=dict(色站=[dict(名称="底色", 中心px=[14, 17], 半径px=4, 分位=0.50)]),
        取色说明="色站文档可加 sha256。坐标在源图中从左上角零起，亮度排序保留一个真实三通道样本。",
        对照说明='明暗对照可加 "lighting_comparison":[["lit","shade"]]，按色站通道中位数做前减后，输出显示色通道差及明暗差。原画选风格用 ./cli plan render-style。',
        细纹="材质 --示例 --细纹 --工程。可在发丝、花瓣、晶片和织物上控制相位、密度、辉点、浓度与扰动。",
        沿线="材质 --示例 --沿线 --工程。测量规则岛下、上、左、右缘或闭合截面中心轴，另加一层毫米纹路，可整批撤回。",
        空场景="独立试片使用试片坐标作为 UV 名，毫米半径 156。UV 映射、留样、往返形态与九帧验证一起提供。",
        插件="配色侧栏先核对 UV，再试配当前槽。批量表显式指定对象、槽号、原材质名和使用的材质。",
    )


def background(data, mode, model=None, result="-"):
    src = ROOT / "paint_study.py"
    cmd = [os.environ["BLENDER"], "--factory-startup", "-b", "-Y", "-t", "4", "--python-exit-code", "1"]
    if model:
        cmd.append(str(model))
    cmd.extend(["-P", str(src), "--", str(data), mode, str(result)])
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1")
    with tempfile.TemporaryDirectory() as home:
        env.update(HOME=home, XDG_CONFIG_HOME=home + "/config")
        proc = subprocess.run(
            cmd,
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=900,
        )
        check(proc.returncode == 0, mode + "失败 " + proc.stdout[-860:])


def sample(args, detail):
    check(len(args) == 2, SWATCH)
    photo = Path(args[0]).absolute()
    spec = read_recipe(args[1])
    check(
        type(spec) is dict
        and {"色站"} <= spec.keys() <= {"色站", "sha256", "明暗对照"}
        and ("明暗对照" not in spec or type(spec["明暗对照"]) is list)
        and ("sha256" not in spec or type(spec["sha256"]) is str),
        SWATCH,
    )
    with tempfile.TemporaryDirectory() as raw:
        path = Path(raw) / "request.json"
        atomic(path, dict(spec, 图片=str(photo)))
        background(path, "取色")
        result = json.loads((path.parent / "readback.json").read_bytes())
        check(result["输入sha256"] == sha(photo), "图像内容改变")
    return {k: v for k, v in result.items() if detail or k != "色站"}, 0


def draw(path, record):
    from session_client import locked

    target = path.with_name("swatch.png")
    meta = target.with_suffix(".json")
    with locked():
        check(
            not target.is_symlink() and not meta.is_symlink() and sha(path) == record["sha256"],
            "试片被修改",
        )
        if not target.exists() and not meta.exists():
            with tempfile.TemporaryDirectory(dir=path.parent) as temp:
                image = Path(temp) / target.name
                background(path.with_suffix(".json"), "出图", path, image)
                check(sha(path) == record["sha256"], "出图中试片变化")
                image.rename(target)
                image.with_suffix(".json").rename(meta)
        check(target.is_file() and meta.is_file(), "原图或附属记录缺失")
        report = json.loads(meta.read_bytes())
        check(
            report["试件"] == sha(path)
            and report["sha256"] == sha(target)
            and report["pixel_provenance"] == "FITTED"
            and report["批次"] == record["安装"]["批次"],
            "请保留手改图像",
        )
    return str(target)


def command(args, detail):
    args = list(args)
    opening = "--工程" in args
    view = "--出图" in args
    if view:
        args.remove("--出图")
    if opening:
        args.remove("--工程")
    if args in (["--示例", "--细纹"], ["--细纹", "--示例"]):
        from morpheion_core.paint_detail import example as samples

        spec = samples()
    elif args in (["--示例", "--沿线"], ["--沿线", "--示例"]):
        from morpheion_core.band_case import example as samples

        spec = samples()
    else:
        check(len(args) == 1, USAGE)
        spec = example() if args == ["--示例"] else read_recipe(args[0])
    values = programs(spec)
    result = dict(配方=str(publish(spec)), 试片=list(values))
    if detail:
        result.update(归一化=values)
    if opening or view:
        from paint_study import export

        record = export(spec)
        cold = record["冷开"]
        if view:
            result["图像"] = draw(Path(record["工程"]), cold)
        if not detail:
            del cold["UV"]
        result.update(record)
    return result, 0


def verify(draw=False):
    result, _ = command(["--示例", "--工程"] + (["--出图"] if draw else []), True)
    again, _ = command([result["配方"], "--工程"], True)
    check(
        again["复用"] and again["冷开"] == result["冷开"] and len(result["冷开"]["UV"]) == len(PAINTS),
        "试片再次读取不同",
    )
    cold = result["冷开"]
    check(all(not v["UV退化数"] and not v["共边折返数"] for v in cold["UV"].values()), "试片 UV 折返或退化")
    from swatch_fixture import verify as check_sample

    return dict(
        取色=check_sample(),
        试片=again["试片"],
        工程=result["工程"],
        复用一致=True,
        冷开=cold,
        图像=result.get("图像"),
    )


def verify_band(draw=False):
    out, _ = command(["--示例", "--沿线", "--工程"] + (["--出图"] if draw else []), True)
    replay, _ = command([out["配方"], "--工程"], True)
    data = out["冷开"]
    rows = data["安装"]["纹路"]
    check(
        replay["复用"]
        and data == replay["冷开"]
        and len(rows) == 5
        and "纹路坐标" in data["手改保留"]
        and all(t["沿线"]["毫米峰差"] < 0.0001 and t["原图幅"]["相对误差P95"] > 1.0 for t in rows.values()),
        "沿线工程复核失败",
    )
    return dict(试片=out["试片"], 工程=out["工程"], 复用一致=True, 冷开=data, 图像=out.get("图像"))


def verify_detail(draw=False):
    out, _ = command(["--示例", "--细纹", "--工程"] + (["--出图"] if draw else []), True)
    replay, _ = command([out["配方"], "--工程"], True)
    data = out["冷开"]
    check(
        replay["复用"]
        and data == replay["冷开"]
        and len(data["细纹"]) == 5
        and "细纹改动" in data["手改保留"]
        and data["原件复原"]
        and data["重复装配一致"]
        and len(data["安装"]["纹路"]) == 4,
        "细纹试片重开、共享或原件恢复不符",
    )
    return dict(试片=out["试片"], 工程=out["工程"], 复用一致=True, 冷开=data, 图像=out.get("图像"))


def desktop(line=False, detail=False):
    from adaptive_desktop import run

    if detail:
        row = dict(example()["试片"]["织物"], 细纹={})
        return run(
            review=(
                "配色",
                dict(试片=dict(织物=row)),
                ("配色设置", "纹理检查", "细纹设置", "配色应用", "配色撤回"),
            )
        )
    if line:
        from morpheion_core.band_case import example as samples

        row = samples()["试片"]["双线布"]
        return run(
            review=(
                "配色",
                dict(试片=dict(织物=row)),
                ("配色设置", "纹理检查", "纹路测量", "配色应用", "配色撤回"),
            )
        )
    return run(
        review=(
            "配色",
            dict(试片=dict(织物=example()["试片"]["织物"])),
            ("配色设置", "纹理检查", "配色应用", "配色撤回"),
        )
    )
