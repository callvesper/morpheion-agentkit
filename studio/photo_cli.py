"""New blank-scene proof of camera calibration, light isolation and rollback."""

from morpheion_core import json_io as json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from morpheion_core.core import check
from morpheion_core.photo_recipe import example, recipe
from loft_payload import publish
from station import read_recipe
from storage import ROOT, sha

USAGE = "摄影 --示例 或 摄影 recipe.json，可追加 --工程、--出图、--明细"


def help_text():
    return dict(
        用法=USAGE,
        建景="从三件带材质与九帧形态的样件出发，可选摄影表。插件用所选网格或明确的摄影表建景。",
        复验="摄影自测、摄影复验、摄影复验 --出图、摄影复验 --桌面",
        坐标="与轮廓测站相同，正面沿负 Y 放置相机。相机中心和横幅用毫米。",
        示例=example(),
        限制="背景是单独的摄影幕。对比图需核对主物和轮廓，明暗检查仅拒绝空白或近乎单色的成图。",
    )


def _images(model, record):
    from session_client import locked

    folder = model.parent / "灯光"
    with locked():
        check(sha(model) == record["sha256"] and not folder.is_symlink(), "试件散列或证据路径变化")
        if not folder.exists():
            check(record["机灯组合"] <= 24, "批量拍摄至多 24 张，请拆分摄影表")
            with tempfile.TemporaryDirectory(dir=model.parent) as temp:
                path = Path(temp) / model.name
                data = path.with_suffix(".json")
                shutil.copyfile(model, path)
                shutil.copyfile(model.with_suffix(".json"), data)
                cmd = [
                    os.environ["BLENDER"],
                    "--factory-startup",
                    "-b",
                    "-Y",
                    "-t",
                    "5",
                    "--python-exit-code",
                    "1",
                    str(path),
                    "-P",
                    str(ROOT / "photo_study.py"),
                    "--",
                    str(data),
                    "出图",
                    "-",
                ]
                out = subprocess.run(
                    cmd,
                    env=dict(
                        os.environ, HOME=temp, XDG_CONFIG_HOME=temp + "/config", OPENBLAS_NUM_THREADS="1"
                    ),
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    timeout=1800,
                )
                check(out.returncode == 0, "多机位出图失败 " + out.stdout[-850:])
                (path.parent / "灯光").rename(folder)
        index = folder / "camera.json"
        check(index.is_file() and not index.is_symlink(), "缺少成图记录")
        image_set = json.loads(index.read_bytes())
        check(
            image_set["来源"] == sha(model) and len(image_set["样本"]) == record["机灯组合"], "成图记录变化"
        )
        result = {}
        for x in image_set["样本"]:
            name = x["文件"]
            path = folder / name
            note = path.with_suffix(".json")
            check(
                Path(name).name == name
                and name.endswith(".png")
                and name not in result
                and path.is_file()
                and note.is_file()
                and not path.is_symlink()
                and not note.is_symlink(),
                "保留已有成图",
            )
            meta = json.loads(note.read_bytes())
            check(
                meta["pixel_provenance"] == "FITTED"
                and meta["sha256"] == sha(path) == x["散列"]
                and meta["来源"] == record["sha256"]
                and meta["摄影"] == record["输入"]
                and meta["机位"]["名称"] == x["机位"]
                and meta["灯光"] == x["灯组"]
                and meta["投影峰差px"] < 0.12,
                "成图或机位不符",
            )
            result[name] = str(path)
    return result


def command(args, detail=False):
    args = list(args)
    export = "--工程" in args
    draw = "--出图" in args
    if export:
        args.remove("--工程")
    if draw:
        args.remove("--出图")
    check(len(args) == 1, USAGE)
    doc = recipe(example() if args == ["--示例"] else read_recipe(args[0]))
    result = dict(
        配方=str(publish(doc)), 机位=[x["名称"] for x in doc["机位"]], 灯组=[x["名称"] for x in doc["灯组"]]
    )
    if detail:
        result["摄影表"] = doc
    if export or draw:
        import photo_study

        result.update(photo_study.export(doc))
        if draw:
            result["图像"] = _images(Path(result["工程"]), result["冷开"])
    return result, 0


def verify(draw=False):
    req = ["--工程"] + (["--出图"] if draw else [])
    a, _ = command(["--示例", *req])
    b, _ = command([a["配方"], *req])
    check(
        b["复用"]
        and a["冷开"] == b["冷开"]
        and a["冷开"]["机灯组合"] == 6
        and a.get("图像") == b.get("图像"),
        "摄影样件复用变化",
    )
    if draw:
        check(len({sha(Path(x)) for x in a["图像"].values()}) == 6, "取景图没有变化")
    return dict(a, 复用一致=True)


def desktop():
    from adaptive_desktop import run

    return run(
        review=(
            "摄影",
            dict(试片=dict(晶石=dict(样式="珠玉"), 铜座=dict(样式="金属"))),
            ("原灯", "新景", "切机", "切灯", "所选遮挡", "轮廓边","查像素","点画面", "撤摄影"),
        )
    )
