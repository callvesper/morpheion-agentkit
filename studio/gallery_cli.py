"""Compile or verify a review in an explicitly supplied directory."""

from morpheion_core import json_io as json
import os
import tempfile
from pathlib import Path

from morpheion_core.core import check
from gallery import INDEX, STATUS, catalog
from storage import canonical, sha

OBJECTS = ["暖金", "垂纱", "晶片"]
USAGE = "样册 manifest.json --编目 或 样册 manifest.json --核对。样册 --示例 --出图 可从独立工程开始。"


def example():
    return dict(
        标题="褶布与暖金",
        说明="同一摄影场景的两种机位，参照仅作轮廓参考。",
        版本=[dict(名称="原版", 工程="a" * 64), dict(名称="对照", 工程="b" * 64)],
        对象=OBJECTS,
        参照={"正向参考": dict(路径="参照/front.jpg", sha256="c" * 64, pixel_provenance="ORIGINAL_CROP")},
        对照=[
            dict(
                栏目="正面",
                图片=["甲/front.png", "乙/front.png"],
                参照="正向参考",
                说明="注意垂纱的前后关系。",
            ),
            dict(栏目="转面", 图片=["甲/oblique.png", "乙/oblique.png"]),
        ],
    )


def guide():
    return dict(
        用法=USAGE,
        示例=example(),
        实拍="列一至两版工程 SHA-256，每张摄影 PNG 应有同名记录。按版本顺序排列。相对路径从清单目录算起。",
        输出="在清单旁生成index.html index.json。核对只读。已有输出须完全一致，改版另用目录。",
        定位="本地打开，点实拍后导出取面表，配合对应的工程和实拍执行取面 --复现。参照不可取面。",
        复验="样册自测、样册复验、样册复验 --出图",
    )


def file_spec(path):
    check(
        path.is_file()
        and not path.is_symlink()
        and path.name != STATUS
        and path.suffix == ".json"
        and path.stat().st_size <= 4 * 1024**2,
        "请提供独立的样册清单 JSON 文件",
    )

    def pairs(items):
        doc = dict(items)
        check(len(doc) == len(items), "清单中有重复键")
        return doc

    return json.loads(path.read_bytes(), object_pairs_hook=pairs)


def gallery(path, create=False, detail=False):
    path = Path(path).absolute()
    spec = file_spec(path)
    state = catalog(path.parent, spec, create)
    check(file_spec(path) == spec, "读取期间清单变化")
    info = dict(
        样册=str(path.with_name(INDEX)),
        清单=str(path),
        记录=str(path.with_name(STATUS)),
        图组=state["图组"],
        实拍数=state["实拍数"],
        参照数=len(state["参照"]),
        页面=state["页面"],
        版本=state["版本"],
    )
    if detail:
        info["核对"] = state["核对"]
    return info


def trial(detail=False):
    from photo_cli import command as photograph
    from session_client import locked

    data, _ = photograph(["--示例", "--工程", "--出图"])
    model = Path(data["工程"])
    folder = model.parent / "灯光"
    path = folder / "manifest.json"
    spec = dict(
        标题="褶布与暖金",
        说明="三件样品、两种机位和三组灯光。点击实拍可导出像素位置。",
        版本=[dict(名称="独立样件", 工程=data["冷开"]["sha256"])],
        对象=OBJECTS,
        对照=[dict(栏目="形态与受光", 图片=[name]) for name in data["图像"]],
    )
    with locked():
        check(
            sha(model) == spec["版本"][0]["工程"] and not folder.is_symlink() and not path.is_symlink(),
            "摄影样品或输出路径变化",
        )
        if not path.exists():
            with tempfile.TemporaryDirectory(dir=folder) as sub:
                out = Path(sub) / path.name
                out.write_text(canonical(spec) + "\n", encoding="utf8")
                os.link(out, path)
        check(file_spec(path) == spec, "保留已有清单")
        return dict(gallery(path, True, detail), 工程=str(model))


def command(args, detail=False):
    if args == ["--示例"]:
        return example(), 0
    if args == ["--示例", "--出图"]:
        return trial(detail), 0
    check(len(args) == 2 and args[1] in ("--编目", "--核对"), USAGE)
    return gallery(args[0], args[1] == "--编目", detail), 0


def verify(shoot):
    if not shoot:
        from gallery_test import run

        return run()
    a = trial()
    b = gallery(a["清单"])
    check(a == dict(b, 工程=a["工程"]) and a["图组"] == a["实拍数"] == 6, "复查时机灯组合有变化")
    from pick_cli import native

    first = file_spec(Path(a["清单"]))["对照"][0]["图片"][0]
    image = Path(a["清单"]).parent / first
    r = json.loads(image.with_suffix(".json").read_bytes())
    query = dict(
        对象=OBJECTS,
        像素=[[x // 2 for x in r["尺寸"]]],
        机位=r["机位"]["名称"],
        灯光=r["灯光"],
        时刻=sum(r["时刻"]),
    )
    info = native(a["工程"], query, image)
    check(
        info["原场复原"]
        and info["工程"] == a["版本"][0]["工程"]
        and info["实拍"] == r["sha256"]
        and info["对象数"] == 3
        and info["逐点"][0]["逐层"][0]["对象"] == "垂纱",
        "中心实拍取面未复现",
    )
    return dict(a, 复核一致=True, 取面=info)
