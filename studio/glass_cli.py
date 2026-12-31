"""Measure the same patch against two background values in an isolated native study."""

from morpheion_core import json_io as json
import os
import subprocess
import tempfile
from pathlib import Path

from morpheion_core.core import check
from morpheion_core.glass_case import example
from morpheion_core.grade import Adjustment
from loft_payload import publish
from station import read_recipe
from storage import ROOT, sha


def guide():
    return dict(
        用法="透光 --示例 [--工程 [--出图]]，透光 table.json，透光 --试算 工程.blend table.json [--另存 copy-new.blend]",
        复验="透光自测、透光复验、透光复验 --出图、透光复验 --桌面",
        示例=example(),
        设置="晶片和花瓣可用薄玻璃。轻纱、织物可用纱。先设不透明度，再选透光类型。可合用分槽和接续批次。",
        操作="调色侧栏按表试算、装入或单撤。默认只在材质层内操作。几何随动另行核对。",
        测量="在固定机灯下改变均匀底板强度，比较透出的相对亮差。该值随光照、叠层、观察角和透明合成设置变化。",
    )


def calibrate(result):
    from glass_study import contrast
    from session_client import locked

    model = Path(result["工程"])
    target = model.parent / "透光实拍"
    with locked():
        check(sha(model) == result["冷开"]["sha256"] and not target.is_symlink(), "透光试片变化")
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=model.parent) as temp:
                dest = Path(temp) / "灰底"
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
                    str(ROOT / "glass_study.py"),
                    "--",
                    str(model.with_suffix(".json")),
                    "出图",
                    str(dest),
                ]
                proc = subprocess.run(
                    cmd,
                    cwd=ROOT,
                    env=dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp, OPENBLAS_NUM_THREADS="1"),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    timeout=1200,
                )
                check(
                    not proc.returncode and sha(model) == result["冷开"]["sha256"],
                    "透光实拍失败 " + proc.stdout[-1050:],
                )
                dest.rename(target)
        path = target / "plate.json"
        check(path.is_file() and not path.is_symlink(), "缺少校准记录")
        proof = json.loads(path.read_bytes())
        shots = proof["实拍"]
        check(
            sha(model) == proof["试片"]
            and proof["pixel_provenance"] == "FITTED"
            and set(shots) == {"改后暗", "改后亮", "原片暗", "原片亮"}
            and contrast(shots) == proof["相对亮差"],
            "校准记录不同",
        )
        for key, row in shots.items():
            image = target / (key + ".png")
            note = image.with_suffix(".json")
            check(
                image.is_file()
                and note.is_file()
                and not image.is_symlink()
                and not note.is_symlink()
                and row == json.loads(note.read_bytes())
                and sha(image) == row["sha256"]
                and row["试片"] == proof["试片"]
                and row["pixel_provenance"] == "FITTED"
                and row["阶段"] == key[:2]
                and row["引擎"] == "BLENDER_EEVEE_NEXT"
                and row["批次"] == result["冷开"]["批次"][key[:2]]
                and row["底板强度"] == (0.025 if key[-1] == "暗" else 0.67),
                "原画面或状态变化 " + key,
            )
    return dict(底板=str(path), 相对亮差=proof["相对亮差"], 张数=len(shots))


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        from interpose_cli import file_run

        raw = read_recipe(args[2])
        check(
            type(raw) is dict and set(raw) == {"对象", "配方"} and type(raw["配方"]) is dict,
            "需要对象和配方",
        )
        changes = raw["配方"].get("调整")
        check(
            type(changes) is list and all(type(r) is dict and type(r.get("修改")) is dict for r in changes),
            "需要逐项列出调整",
        )
        check(any("透光" in r["修改"] for r in changes), "请给出透光调整")
        if any("分槽" in r for r in changes):
            from slot_cli import command as divide

            return divide(args, detail)
        return file_run(args, family="edition" if "接续" in raw["配方"] else "grade"), 0
    check(
        len(args) == 1 or args in (["--示例", "--工程"], ["--示例", "--工程", "--出图"]), "请查看 帮助 透光"
    )
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "需要对象和配方",
    )
    plan = Adjustment(doc["配方"])
    check(any("透光" in s for s in plan.updates.values()), "请给出透光调整")
    result = dict(透光表=str(publish(doc)), 材质=list(plan.updates), 输入=plan.digest)
    if detail:
        result["配方"] = doc
    if len(args) > 1:
        from glass_study import export

        result.update(export(doc))
        if len(args) == 3:
            result["校准"] = calibrate(result)
    return result, 0


def verify(draw=False):
    r, _ = command(["--示例", "--工程"])
    again, _ = command(["--示例", "--工程"])
    check(again["复用"] and again["冷开"] == r["冷开"], "试片复用不同")
    with tempfile.TemporaryDirectory() as tmp:
        src = r["原片"]
        key = sha(Path(src))
        out = Path(tmp) / "copy.blend"
        args = ["--试算", src, r["透光表"]]
        a, _ = command(args)
        b, _ = command([*args, "--另存", str(out)])
        check(
            not a["写入"]
            and b["冷开单撤"]
            and b["写入"]
            and sha(out) == b["sha256"]
            and a["批次"] == b["批次"] == r["冷开"]["实测"]["批次"]
            and key == sha(Path(src)) == r["冷开"]["原件sha256"],
            "透光另存或单撤不符",
        )
    if draw:
        r["校准"] = calibrate(r)
    return dict(r, 复用一致=True, 外部另存=True)


def desktop():
    from adaptive_desktop import run

    return run(review=("透光", example(), ("原片", "试算", "装入", "撤回", "直接调节")))
