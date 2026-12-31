"""Use explicit geometry, or trace native photographs back to triangles and parts."""

import json
import os
import struct
import subprocess
import tempfile
from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.photo_pick import capture
from morpheion_agentkit.pose import stamp
from station import read_recipe
from storage import ROOT, atomic, sha


def example():
    from cover_cli import example as windows

    table = windows()
    return dict(
        机位=table["机位"],
        网格={k: r[0] for k, r in table["分组"].items()},
        像素=[[256, 256], [256, 122], [128, 170], [0, 0]],
    )


def guide():
    return dict(
        用法="取面 --示例 或 取面 mesh.json 或 取面 --复现 工程.blend probe.json [--实拍 image.png]。加 --明细 查看重心权和世界坐标。",
        示例=example(),
        工程请求=dict(
            对象=["暖金", "垂纱", "晶片"], 像素=[[540, 290], [300, 290]], 机位="正面", 时刻=1, 返回层数=4
        ),
        位置="指定摄影场景。左上角像素 [0,0]。相机、灯光和时间可按实拍记录恢复。用求值三角面和点号，网格支持同件内分段。",
        限制="只测所选的双面网格，按不透明表面近似。图片须来自指定工程，带同名摄影记录。共深不指定胜者。",
        复验="取面自测、取面复验、取面复验 --桌面",
    )


def image_proof(file, source):
    path = Path(file)
    note = path.with_suffix(".json")
    check(
        path.suffix == ".png"
        and path.is_file()
        and not path.is_symlink()
        and note.is_file()
        and not note.is_symlink()
        and note.stat().st_size <= 4 * 1024**2,
        "请提供造型台实拍 PNG 与同名 JSON",
    )
    info = json.loads(note.read_bytes())
    with path.open("rb") as stream:
        head = stream.read(26)
    check(
        len(head) == 26
        and head[:8] == b"\x89PNG\r\n\x1a\n"
        and head[12:16] == b"IHDR"
        and head[24:26] == bytes([8, 2])
        and list(struct.unpack(">II", head[16:24])) == info["尺寸"]
        and info["pixel_provenance"] == "FITTED"
        and info["来源"] == source
        and info["sha256"] == sha(path),
        "实拍来源、画幅或文件指纹不符",
    )
    return info


def native(model, doc, image=None):
    from plugin_build import verified

    verified()
    src = Path(model).absolute()
    check(src.is_file() and src.suffix.lower() == ".blend" and not src.is_symlink(), "请提供摄影工程")
    key = sha(src)
    shot = image_proof(image, key) if image is not None else None
    with tempfile.TemporaryDirectory() as temp:
        table = Path(temp) / "probe.json"
        out = Path(temp) / "readback.json"
        atomic(table, dict(清单=doc, 实拍=shot))
        cmd = [
            os.environ["BLENDER"],
            "--factory-startup",
            "-b",
            "-Y",
            "-t",
            "4",
            "--python-exit-code",
            "1",
            str(src),
            "-P",
            str(ROOT / "pick_file.py"),
            "--",
            str(src),
            str(table),
            str(out),
        ]
        env = dict(
            os.environ,
            HOME=temp,
            XDG_CONFIG_HOME=temp,
            XDG_CACHE_HOME=temp,
            OPENBLAS_NUM_THREADS="1",
            PYTHONDONTWRITEBYTECODE="1",
            TMPDIR=temp,
        )
        run = subprocess.run(
            cmd,
            cwd=ROOT,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=1200,
        )
        check(run.returncode == 0 and out.is_file(), "取面失败 " + run.stdout[-1100:])
        result = json.loads(out.read_bytes())
        check(result.pop("校验") == stamp(result) and sha(src) == key, "取面记录或工程变化")
        if shot is not None:
            check(image_proof(image, key) == shot, "实拍已更改")
        result.update(工程=key, 实拍=shot["sha256"] if shot else None, 请求=stamp(doc), 原场复原=True)
        result["校验"] = stamp(result)
        return result


def summary(result):
    records = []
    for row in result["逐点"]:
        layers = []
        for h in row["逐层"]:
            layers.append(
                {
                    k: h[k]
                    for k in ("对象", "分段", "三角序", "求值面号", "材质", "环号", "距首层mm")
                    if k in h and h[k] != ""
                }
            )
        records.append(dict(row, 逐层=layers))
    data = {k: v for k, v in result.items() if k not in ("逐点", "校验", "来源", "原生分段", "机位")}
    return dict(data, 机位=result["机位"]["名称"], 逐点=records, 明细摘要=stamp(result))


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--复现":
        check(len(args) == 3 or args[3] == "--实拍", "请用 --实拍 指定取景图")
        result = native(args[1], read_recipe(args[2]), args[4] if len(args) == 5 else None)
    else:
        check(len(args) == 1, "请参阅 帮助 取面")
        doc = example() if args == ["--示例"] else read_recipe(args[0])
        check(
            type(doc) is dict
            and {"网格", "机位", "像素"}
            <= set(doc)
            <= {"网格", "机位", "像素", "分段", "并列容差mm", "返回层数", "裁切mm"},
            "请提供网格、机位和像素",
        )
        result = capture(
            doc["网格"],
            doc["机位"],
            doc["像素"],
            groups=doc.get("分段"),
            limit=doc.get("返回层数", 4),
            tolerance=doc.get("并列容差mm", 0.001),
            clip_mm=doc.get("裁切mm"),
        )
    return (result if detail else summary(result)), 0


def verify():
    from morpheion_agentkit.photo_recipe import example, recipe
    from photo_study import export

    doc = example()
    doc["机位"][1].update(名称="斜叠", 角度=[73, 3], 尺寸=[720, 640])
    shot = export(recipe(doc))
    model = shot["工程"]
    q = dict(
        对象=["暖金", "垂纱", "晶片"],
        像素=[[540, 290], [308, 290], [870, 290], [772, 290], [10, 10]],
        机位="正面",
        时刻=5.25,
    )
    a = native(model, q)
    b = native(model, dict(q, 对象=q["对象"][::-1]))
    x = native(model, dict(q, 机位="斜叠", 时刻=1, 像素=[[360, 320], [358, 319], [321, 315], [10, 10]]))
    check(
        a["逐点"] == b["逐点"]
        and a["场景几何"] == b["场景几何"]
        and a["时刻"] == [5, 0.25]
        and [[h["对象"] for h in row["逐层"]] for row in a["逐点"]]
        == [["垂纱"], ["暖金"], ["晶片"], [], []]
        and [[h["对象"] for h in row["逐层"]] for row in x["逐点"]]
        == [["暖金", "垂纱"], ["暖金", "垂纱"], ["暖金"], []],
        "查点冷开、次序独立性或斜叠复查不同",
    )
    return dict(工程=model, 正面=summary(a), 斜叠=summary(x), 顺序无关=True, 复原=True)
