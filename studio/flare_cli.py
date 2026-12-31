"""Reversible axial opening on explicitly supplied moving sheets."""


from morpheion_agentkit.core import check
from morpheion_agentkit.flare import Plan
from morpheion_agentkit.flare_case import example
from interpose_cli import file_run, verify_copy
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="扩口 --示例 [--工程]，扩口 table.json，扩口 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="扩口自测、扩口复验、扩口复验 --桌面",
        定义="按裁片的移动轴扩宽与延长末行。可给收口扇区、屈曲导向和装饰让位。",
        保护="逐点保护根部、固定行和后侧连接区，查原生表面、同组和指定邻件。支持同移之上的单撤。",
        约定="轴和原点按首时刻的世界毫米给出，正向垂直轴向。导向件取当前求值点均值。",
        限制="仅检验采样时刻和明确邻件。屈角为几何导向，不估测人体生理角度。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="flare"), 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 扩口")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定对象和配方",
    )
    p = Plan(doc["配方"])
    check(doc["对象"] in p.targets, "对象应属于扩口组")
    info = dict(
        扩口表=str(publish(doc)), 目标=p.targets, 时刻=len(p.times), 输入=p.digest, 邻件=p.neighbours
    )
    if detail:
        info["配方"] = doc
    if len(args) > 1:
        from flare_study import export

        info.update(export(doc))
    return info, 0


def verify():
    return verify_copy(command, "扩口")


def desktop():
    from adaptive_desktop import run

    return run(review=("扩口", example(), ("原片", "试算", "装入", "复测", "峰帧", "单撤", "手调")))
