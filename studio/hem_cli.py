"""Explicit panel adjustment on a static garment or a linearly animated sheet."""


from morpheion_agentkit.core import check
from morpheion_agentkit.hem import Plan
from morpheion_agentkit.hem_case import example
from interpose_cli import file_run, verify_copy
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="改摆 --示例 [--工程]，改摆 table.json，改摆 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="改摆自测、改摆复验、改摆复验 --桌面",
        定义="仅改变指定裁片保护行以外的开口端。按行心与两边的方向控制宽度、偏移、褶形和下摆轮廓，响应实际下摆运动。毫米。",
        纵向站="[材料段位, 宽比, 横移, 向外, 纵向延长]，段位从保护区末行起算，向外取纵轴叉乘幅向。",
        摆缘站="[幅位, 横移, 向外, 纵向延长]，幅位按列号从零到一。",
        保护="只用静态或线性绝对键衣片，可保留已验证的间帧补样。另存后冷开重读所有样本再单撤。",
        限制="不覆盖未采样时刻、自由边之外的接缝、其他物体。改摆后请另查身体及邻件碰撞。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="hem"), 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 改摆")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定对象和配方",
    )
    p = Plan(doc["配方"])
    info = dict(
        改摆表=str(publish(doc)),
        目标=doc["对象"],
        裁片=p.panel,
        保护行=p.keep,
        时刻=len(p.times) if p.times else 1,
        输入=p.digest,
    )
    if detail:
        info["配方"] = doc
    if len(args) > 1:
        from hem_study import export

        info.update(export(doc))
    return info, 0


def verify():
    return verify_copy(command, "改摆")


def desktop():
    from adaptive_desktop import run

    return run(review=("改摆", example(), ("原片", "试算", "装入", "复测", "峰帧", "单撤", "手调")))
