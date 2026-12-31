"""An independent layer, on an explicitly supplied animated mesh."""


from morpheion_agentkit.cladding import Plan
from morpheion_agentkit.cladding_case import example
from morpheion_agentkit.core import check
from interpose_cli import file_run, verify_copy
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="覆层 --示例 [--工程]，覆层 table.json，覆层 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="覆层自测、覆层复验、覆层复验 --桌面",
        定义="厚裁片内面和外面，或显式网格的点法线。对应点沿指定方向偏移，材料和 UV 独立。",
        范围="面段为不重叠的零基半开区间。法线按原网格的面号，内外侧按厚裁片单侧面号。",
        保护="原物件点、面、UV 和动作不变。摄影中同步加入原场和分场。撤回只移除这个覆层。",
        限制="需要求值前后点面顺序不变且有 UV。距离按对应点计算。只检查所列邻件及指定时刻。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="cladding"), 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 覆层")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定对象和配方",
    )
    p = Plan(doc["配方"])
    info = dict(
        覆层表=str(publish(doc)),
        目标=doc["对象"],
        方式=p.mode,
        离面mm=p.offset,
        时刻=len(p.times) if p.times else 1,
        输入=p.digest,
    )
    if detail:
        info["配方"] = doc
    if len(args) > 1:
        from cladding_study import export

        info.update(export(doc))
    return info, 0


def verify():
    return verify_copy(command, "覆层")


def desktop():
    from adaptive_desktop import run

    return run(review=("覆层", example(), ("原片", "试算", "装入", "复测", "承载", "单撤", "手调")))
