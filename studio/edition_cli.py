"""Explicit continuation of an installed grade, without changing the previous palette."""

import tempfile
from pathlib import Path

from morpheion_agentkit.core import check
from morpheion_agentkit.grade import Adjustment
from morpheion_agentkit.grade_case import accent, example
from grade_cli import draw
from interpose_cli import file_run
from loft_payload import publish
from station import read_recipe
from storage import sha


def guide():
    return dict(
        用法="复调 --示例 [--工程 [--出图]]，复调 table.json，复调 --试算 工程.blend table.json [--另存 copy-new.blend]",
        复验="复调自测、复调复验、复调复验 --桌面",
        说明="只接续已通过核对的当前调色批次。配方中的接续字段可限定前层的批次指纹。至多八层，每次撤回一层。",
        色彩="虹彩调整瞳孔颜色覆盖、光弧和径向花纹。根梢按原 UV 的 V 轴从根到梢渐变，U 轴绕束。",
        保护="保留眼球半径、方向和瞳孔比例。默认整批，按需分槽。保留原始和每级材料。只写新副本。",
        示例=accent(),
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="edition"), 0
    check(
        len(args) == 1 or args in (["--示例", "--工程"], ["--示例", "--工程", "--出图"]), "请查看 帮助 复调"
    )
    doc = accent() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "需要对象和配方",
    )
    adj = Adjustment(doc["配方"])
    data = dict(
        复调表=str(publish(doc)), 材质=list(adj.updates), 接续=adj.prev or "当前调色", 输入=adj.digest
    )
    if detail:
        data["配方"] = doc
    if len(args) > 1:
        from edition_study import export

        data.update(export(dict(初次=example(), 二次=doc)))
        if len(args) == 3:
            data["实拍"] = draw(data, True)
    return data, 0


def verify():
    a, _ = command(["--示例", "--工程"])
    b, _ = command(["--示例", "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], "复调试片复用有变化")
    with tempfile.TemporaryDirectory() as temp:
        src = a["首调"]
        dst = Path(temp) / "edition.blend"
        before = sha(Path(src))
        args = ["--试算", src, a["复调表"]]
        p, _ = command(args)
        q, _ = command([*args, "--另存", str(dst)])
        old, new = a["冷开"]["层次"]
        check(
            sha(Path(src)) == before
            and p["批次"] == q["批次"] == new["批次"]
            and q["接续"] == old["批次"]
            and p["分项"] == q["分项"]
            and not p["写入"]
            and q["写入"]
            and q["层数"] == 2
            and q["冷开单撤"]
            and sha(dst) == q["sha256"],
            "复调独立另存与单撤不同",
        )
    return dict(a, 复用一致=True, 外部另存=True)


def desktop():
    from adaptive_desktop import run

    return run(
        review=(
            "复调",
            dict(初次=example(), 二次=accent()),
            ("试架", "试算", "装入", "核对", "复调", "回到首调", "整撤"),
        )
    )
