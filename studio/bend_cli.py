"""Only passive, explicitly supplied input is accepted by the cockpit."""

from morpheion_agentkit.bend_case import Case, example
from morpheion_agentkit.core import check
from loft_payload import publish
from station import read_recipe

USAGE = "关节 sample.json [--明细] [--工程] 或 关节 --示例 [弯膝 | 屈肘 | 屈踝] [--工程]"


def guide():
    trial = example()
    return dict(
        运动判别="joint --preflight audit.json 读取显式关节轨迹，先分刚性、留隙和内褶搭盖。详见 overlap --example sample。",
        用法=USAGE,
        输入="点mm 为世界毫米坐标。三角为从零计的点号。一个远端权重对应一点，近端取余量。弯角度每整数帧给一项。",
        参数=trial["参数"],
        可选="保护点按点号锁定，影响按点序给 0 至 1 的权重。应变可调迭代和主伸缩范围。中心、骨向与弯向用静止世界坐标。",
        范围="范围mm 依次为近端长度、远端长度和半径。截面需要单一闭环。开口也能测主伸缩。",
        输出="--示例 给出完整输入配方。--工程 从空场景建动画和可撤回形态，冷开实测，检查保护及自穿。",
        多骨="3D 视图侧栏的关节页可直接用于选中网格，按当前骨及清单处理。",
    )


def command(args, detail=False):
    args = list(args)
    save = "--工程" in args
    if save:
        args.remove("--工程")
    if args[:1] == ["--示例"] and len(args) <= 2:
        spec = example(*args[1:])
    else:
        check(len(args) == 1 and not args[0].startswith("--"), USAGE)
        spec = read_recipe(args[0])
    trial = Case(spec)
    out = trial.study(detail=detail)
    out["配方"] = str(publish(spec))
    if save:
        from bend_study import export

        check(not out["相对翻面总数"], "修正中出现相对翻面")
        out.update(export(spec))
    return out, 0
