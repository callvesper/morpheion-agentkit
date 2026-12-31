"""Choose a workbench from declared intent or the shape of one explicit input."""
from pathlib import Path

from morpheion_core import json_io
from morpheion_core.core import check
from starters import STARTERS, guide, identify
from tool_index import spec_for, template

# Order is meaningful. A ready input can promote a compatible alternative.
ROUTES = {
    "hair": dict(create=["locks"], refine=["groom", "strand", "locks"], motion=["locks", "contact"]),
    "ornament": dict(create=["ornaments"], refine=["ornaments", "slot"], motion=["ornaments", "contact"]),
    "material": dict(create=["material"], refine=["grade", "material"], motion=["gallery"]),
    "loft": dict(create=["loft"], refine=["loft", "detail"], motion=["motion"]),
    "function_surface": dict(create=["generate"], refine=["sculpt", "detail"], motion=["motion"]),
    "assembly": dict(create=["loft"], refine=["assembly", "mesh"], motion=["rig", "contact"]),
    "cloth": dict(create=["cloth"], refine=["hem", "allowance", "cloth"], motion=["cloth", "contact"]),
    "scene": dict(refine=["views --quick", "slot"], motion=["contact"]),
}
STAGES = ("create", "refine", "motion", "preview", "delivery")
FAMILY = {"locks":"hair", "ornaments":"ornament", "material":"material"}


def detect(path):
    from loft_payload import MAX_BYTES

    path = Path(path)
    check(path.is_file() and not path.is_symlink(), "请给出明确的配方文件或工程")
    if path.suffix.lower() == ".blend":
        return "scene"
    check(path.suffix.lower() == ".json" and path.stat().st_size <= MAX_BYTES, "需要普通 JSON 配方")
    raw = json_io.loads(path.read_bytes())
    kind = identify(raw)
    if kind == "loft":
        parts = raw.get("部件")
        if parts is None:
            return "function_surface" if "函数面" in raw else "loft"
        check(isinstance(parts, list) and parts and all(type(p) is dict and type(p.get("形体")) is dict
              for p in parts), "需要组合配方。不能将测量结果当成几何输入")
        if len(parts) > 1:
            return "assembly"
        return "function_surface" if "函数面" in parts[0]["形体"] else "loft"
    check(kind in STARTERS, "无法确认对象类型。用 plan --intent 指定 object_type 和 stage")
    return FAMILY[kind]


def specialist(doc):
    from intent_plan import inputs_for

    kind = doc["object_type"]
    check(kind in ROUTES, "未知 object_type，请查 plan --intent-schema")
    stage = doc.get("stage", "preview" if kind == "scene" else "create")
    check(stage in STAGES, "未知 stage，请查 plan --intent-schema")
    available = set(doc.get("inputs", []))
    # The static, motion and export entry points use different names
    # for the same input. Keep the mapping specific to each object type.
    equivalent = {
        "hair": {"locks.json", "guide.json", "input.json"},
        "ornament": {"ornaments.json", "recipe.json", "input.json"},
        "material": {"material.json", "recipe.json", "input.json"},
        "assembly": {"assembly.json", "recipe.json", "input.json"},
        "loft": {"recipe.json", "input.json"},
        "function_surface": {"recipe.json", "input.json"},
    }.get(kind, set())
    if available & equivalent:
        available.update(equivalent)
    blend = kind == "scene" or any(s in ("blend", ".blend") or s.endswith(".blend") for s in available)
    if stage == "delivery":
        keys = ["inspect --delivery"] if blend else ["export", "inspect --delivery"]
    elif stage == "preview":
        keys = (["views --quick"] if blend else ["loft --quick"] if kind in ("loft", "function_surface", "assembly")
                else ["export", "views --quick"] if kind in FAMILY.values() else ["cloth"])
    else:
        keys = ROUTES[kind].get(stage)
    check(keys, "当前阶段需要明确的对象类型或已有配方")
    # Use static recipe contracts until a motion study is requested.
    def choice(key):
        if key in STARTERS and stage != "motion":
            return [key + ".json"], f"{key} {key}.json"
        return inputs_for(key), template(key)

    def missing(key):
        return [r for r in choice(key)[0] if r not in available
                and not (r.endswith(".blend") and blend and r != "output.blend")]

    ready = [k for k in keys if not missing(k)]
    key = (ready or keys)[0]
    entry = dict(object_type=kind, stage=stage, tool=key, 命令模板=choice(key)[1],
                 missing_inputs=missing(key), review_hint=spec_for(key).review,
                 selection_reason="stage_and_inputs" if ready else "object_and_stage",
                 alternatives=[k for k in keys if k != key])
    if key in STARTERS:
        entry["starter"] = guide(key)
    if key == "export" and stage in ("preview", "delivery"):
        entry["after_export"] = template(keys[-1])
    return entry


def from_file(args):
    check(len(args) in (2,4) and (len(args)==2 or args[2]=="--stage"),
          "plan --recipe FILE [--stage create|refine|motion|preview|delivery]")
    kind = detect(args[1])
    stage = args[3] if len(args) == 4 else ("preview" if kind == "scene" else "refine")
    role = {"hair": "locks.json", "ornament": "ornaments.json", "material": "material.json",
            "scene": "model.blend"}.get(kind, "recipe.json")
    row = specialist(dict(object_type=kind, stage=stage, inputs=[role]))
    argv = row["命令模板"].split()
    # Bind only the role that the selected operation consumes. An input
    # recipe cannot stand in for a motion table, a manifest or C++ source.
    from intent_plan import inputs_for
    roles = set(inputs_for(row["tool"])) | {role}
    match = next((item for item in argv if item in roles and item not in row["missing_inputs"]
                  and item.endswith(".blend" if kind == "scene" else ".json")), None)
    if match:
        argv[argv.index(match)] = args[1]
        row["argv_template"] = argv
    return dict(entries=[row], 首选工具=row["tool"].split()[0], 只诊断=True, 验收=0)
