"""Dispatch passive hinge recipes and isolated verification through the existing cockpit."""

from morpheion_agentkit.core import check
from morpheion_agentkit.hinge import options
from morpheion_agentkit.hinge_case import KINDS, Study, example
from loft_payload import publish
from station import read_recipe

USAGE = "折角 recipe.json [--工程] [--明细] 或 折角 --示例 [" + " | ".join(KINDS) + "]"


def guide():
    return dict(
        用法=USAGE,
        输入="材料沿用关节试片配方。受压垫层为真时先应用关节补形，折角单独追加和撤回。",
        参数=options(),
        限角="取统一折角度和静止折角加原折余量中的较大值。只比较共享边两侧的材料片。",
        保护="选点范围外和保护组不能移动。应用前重算全段并回读形态，遇到手改、相穿或超过法向限制时保留原件。",
        输出="超额平方和按角度计算。比例为试探后实际采用的修正比例。原有自然折痕可能高于统一角度。",
        入口="Blender 物体模式，关节侧栏的折角约束。验证用折角自测、折角复验。",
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
    out = Study(spec).study(detail=detail)
    out["配方"] = str(publish(spec))
    if save:
        from hinge_study import export

        out.update(export(spec))
    return out, 0
