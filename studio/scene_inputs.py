"""Resolve explicit CLI inputs without importing Blender controls."""
from morpheion_agentkit.core import check


def resolve(context, family, raw):
    objects = context.view_layer.objects
    check(type(raw) is dict, "需要对象与配方")
    if family in ("interpose", "cohort"):
        if set(raw) == {"配方", "对象"}:
            names, spec = raw["对象"], raw["配方"]
            limit = 128 if family == "interpose" else 160
            check(type(names) is dict and len(names) <= limit, "对象清单异常")
        else:
            spec = raw
            if family == "interpose":
                from morpheion_agentkit.interpose import Recipe
                plan = Recipe(spec)
                ids = set(plan.rules) | plan.drivers
            else:
                from morpheion_agentkit.cohort import Roster
                plan = Roster(spec)
                ids = plan.rigs.union(plan.members)
            names = {key: key for key in ids}
        return {k: objects.get(v) for k, v in names.items()}, spec

    required = {"对象", "配方"}
    allowed = required | {"试片"} if family == "flex" else required
    check(required <= raw.keys() <= allowed and type(raw["配方"]) is dict, "请指定对象与配方")
    key = raw["对象"]
    if family == "groom":
        check(type(key) is list and 1 <= len(key) <= 128 and all(type(n) is str and n for n in key),
              "需要明确的发层名")
        return [objects.get(n) for n in key], raw["配方"]
    check(type(key) is str, "请指定对象名称")
    mesh = objects.get(key)
    check(mesh and mesh.type == "MESH", "找不到指定网格")
    return mesh, raw["配方"]
