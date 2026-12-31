"""Resolve exact slot numbers on the supplied material set and keep the shared originals."""

import tempfile
from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.grade import Adjustment
from morpheion_agentkit.slot_case import example
from grade_cli import draw
from interpose_cli import file_run
from loft_payload import publish
from station import read_recipe
from storage import atomic, sha


def by_member():
    doc = example()
    for r in doc["配方"]["调整"]:
        info = r["分槽"]
        info["选件"] = [k for k, i in info.pop("槽位")]
    return doc


def guide():
    return dict(
        用法="分槽 --列槽 工程.blend 批内对象名，分槽 --示例 [--工程 [--出图]]，分槽 table.json，分槽 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        按件示例=by_member(),
        保护="以材质表的配方名定位，各槽从零计。分出独立材质后保留其他共享者。原材质需要保留至少一个槽。",
        接续="已有调色层时，在配方写入列槽返回的接续批次。按件清单在试算时转成明确槽位表。",
        复验="分槽自测、分槽复验、分槽复验 --桌面",
    )


def command(args, detail=False):
    if len(args) == 3 and args[0] == "--列槽":
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "object.json"
            atomic(path, dict(对象=args[2]))
            r = file_run(["--试算", args[1], str(path)], family="palette")
            r.pop("清单")
            return r, 0
    if len(args) in (3, 5) and args[0] == "--试算":
        info = file_run(args, family="slot")
        doc = info.pop("使用表")
        info["分槽表"] = str(publish(doc))
        if detail:
            info["使用表"] = doc
        return info, 0
    check(
        len(args) == 1 or args in (["--示例", "--工程"], ["--示例", "--工程", "--出图"]), "请查看 帮助 分槽"
    )
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定材质批次成员和分槽表",
    )
    adj = Adjustment(doc["配方"])
    check(adj.routes.split, "需要明确分槽")
    info = dict(分槽表=str(publish(doc)), 分槽=adj.routes.split, 输入=adj.digest)
    if detail:
        info["使用表"] = doc
    if len(args) > 1:
        from slot_study import export

        info.update(export(doc))
        if len(args) == 3:
            info["实拍"] = draw(info)
    return info, 0


def verify():
    r, _ = command(["--示例", "--工程"])
    again, _ = command(["--示例", "--工程"])
    check(again["复用"] and again["冷开"] == r["冷开"], "分槽复用失败")
    src = r["原片"]
    before = sha(Path(src))
    q, _ = command(["--列槽", src, "中珠"])
    check(
        q["来源"] == before
        and not q["接续"]
        and q["材质数"] == 3
        and q["槽数"] == 9
        and len(q["指派"]["翠釉"]) == 3,
        "列槽不全",
    )
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        path = folder / "parts.json"
        atomic(path, by_member())
        dst = folder / "copy.blend"
        p, _ = command(["--试算", src, str(path)], True)
        w, _ = command(["--试算", src, r["分槽表"], "--另存", str(dst)], True)
        live, _ = command(["--列槽", str(dst), "左珠"])
        check(
            p["使用表"] == w["使用表"] == example()
            and p["批次"] == w["批次"] == r["冷开"]["实测"]["批次"]
            and p["分槽"] == w["分槽"]
            and not p["写入"]
            and w["写入"]
            and w["冷开单撤"]
            and live["接续"] == w["批次"]
            and live["材质数"] == 5
            and live["槽数"] == 9
            and live["来源"] == w["sha256"] == sha(dst)
            and sha(Path(src)) == before,
            "展开与分槽指派不同",
        )
    return dict(r, 复用一致=True, 外部另存=True, 选件一致=True)


def desktop():
    from adaptive_desktop import run

    return run(review=("分槽", by_member(), ("试架", "试算", "按件装入", "单撤", "仅当前槽", "另名")))
