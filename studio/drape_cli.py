"""An editable drape attached to a rail on an animated mesh."""


from morpheion_agentkit.core import check
from morpheion_agentkit.drape import Plan
from morpheion_agentkit.drape_case import example
from interpose_cli import file_run, verify_copy
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="叠片 --示例 [--工程]，叠片 table.json，叠片 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="叠片自测、叠片复验、叠片复验 --桌面",
        定义="在承载网格指定连续的脊线点号，沿轨迹展开独立的带褶斜搭片。可叠加多件。",
        范围="站号从零沿脊线递增。截面依次为站号、左界、右界、左高、中高、右高和褶幅，距离均为毫米。",
        保护="原网格保持不变。摄影登记共用两场。复测起边、主伸缩和指定邻件，单撤当前叠片。",
        限制="脊线拓扑、朝向须连续。静态横向用世界向量，另可选随向点。只检查表内时刻。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="drape"), 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 叠片")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定对象和配方",
    )
    p = Plan(doc["配方"])
    info = dict(
        叠片表=str(publish(doc)),
        目标=doc["对象"],
        行列=[p.rows, p.cols],
        承载线点数=len(p.rail),
        时刻=len(p.times) if p.times else 1,
        输入=p.digest,
    )
    if detail:
        info["配方"] = doc
    if len(args) > 1:
        from drape_study import export

        info.update(export(doc))
    return info, 0


def verify():
    return verify_copy(command, "叠片")


def desktop():
    from adaptive_desktop import run

    return run(review=("叠片", example(), ("原片", "试算", "装入", "复测", "承载", "单撤", "手调")))
