"""Per-pair static loft intersection rules, separate from the signed shape recipe."""
from morpheion_core.core import check


def rule_key(rule, names):
    check(type(rule) is dict and {"a", "b"} <= rule.keys() <= {"a", "b", "max_intersections"},
          "allowed_intersections 需要 a、b，可选 max_intersections")
    a, b = rule["a"], rule["b"]
    check(type(a) is str and type(b) is str and a != b and a in names and b in names,
          "allowed_intersections 的 a 和 b 必须是组合中两个不同的部件名")
    cap = rule.get("max_intersections", 0)
    check(type(cap) is int and 0 <= cap <= 10**12, "max_intersections 须为 0–10^12 的整数")
    return frozenset((a, b))


def split(recipe):
    """Keep policy out of geometric signatures and per-object editable recipes."""
    if type(recipe) is not dict or "allowed_intersections" not in recipe:
        return recipe, {}
    from morpheion_core.atelier import components

    geometry = recipe.copy()
    entries = geometry.pop("allowed_intersections")
    check("部件" in geometry and type(entries) is list and 1 <= len(entries) <= 66,
          "allowed_intersections 仅用于有名称的组合放样，需 1–66 条声明")
    names = {spec["名称"] for spec in components(geometry)}
    rules = {}
    for rule in entries:
        key = rule_key(rule, names)
        check(key not in rules, "allowed_intersections 同一部件对只能声明一次，交换顺序也算重复")
        rules[key] = rule
    return geometry, rules


def pair_status(rule, count):
    if not count:
        return "clear"
    if "max_intersections" in rule and count > rule["max_intersections"]:
        return "exceeded"
    return "allowed"
