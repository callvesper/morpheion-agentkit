"""Read-only plans from typed goals, declared inputs and existing tool contracts."""
from dataclasses import dataclass
import json
from pathlib import Path
import sys

from command_catalog import GROUPS
from morpheion_core.core import check
from morpheion_core import json_io
from tool_index import DIRECT, MODES, TOOLS, spec_for, template


@dataclass(frozen=True)
class Goal:
    routes: tuple
    evidence: tuple
    next_check: str


DELIVERY = "inspect --delivery"
CHECK_BATCH = 32
GOALS = {
    "surface_quality": Goal(("detail --surface", "detail --chord", "surface-scan", "diagnose", "protect"),
                            ("baseline", "candidate", "surface_metrics", "coverage"),
                            "同站对比表面和参照，复查邻区、轮廓与保护点。"),
    "dimensional_accuracy": Goal((DELIVERY, "measure", "outline", "inspect"),
                                 ("dimensions", "model_sha256", "spec_sha256"),
                                 "冷开按世界坐标和场景单位核对目标、读数和容差。"),
    "topology": Goal((DELIVERY, "mesh", "loft", "mesh --lod"),
                     ("geometry", "geometry_maxima", "model_sha256", "spec_sha256"),
                     "逐项核对边界、非流形和自交的设计限值。"),
    "deformation": Goal(("sections", "joint", "overlap", "protect", "contact"),
                        ("poses", "sections", "coverage"),
                        "同轴比较静止、过渡和目标姿势，另查回位。"),
    "delivery": Goal((DELIVERY, "export", "project"),
                     ("cold_open", "require_standalone", "external_paths", "linked_libraries", "model_sha256", "spec_sha256"),
                     "冷开确认依赖，按规格核对成品。另存一致不能代替尺寸合格。"),
    "assembly_relation": Goal((DELIVERY,), ("relations", "model_sha256", "spec_sha256"),
                              "按命名对象对核对间距和相交上限。"),
    "visual_comparison": Goal(("views --quick", "inspect --projection"), ("reference", "candidate", "matched_views", "images"),
                              "对照同机位图片，查看后引用实测回执与图片并记录观察。数值表面另测。"),
}
SYMPTOMS = {
    "sharp_transition": "sections", "volume_loss": "sections", "rest_pose_drift": "protect",
    "penetration": "contact", "shading_seam": "protect", "joint_fold": "overlap",
    "surface_deviation": "detail --surface", "outline_deviation": "outline",
    "dimension_error": DELIVERY, "topology_error": DELIVERY, "external_dependency": DELIVERY,
}
GUARDS = {
    "preserve_uv": "同拓扑逐面角核对 UV 层、坐标、接缝及指派。仅层数一致不足以验收。",
    "preserve_weights": "按顶点和骨骼组逐项比较权重，再复测姿势。",
    "preserve_silhouette": "固定机位与尺度，按目标轮廓和容差复测。",
    "preserve_identity": "按角色设计与多视角参照单独复核，无法仅凭几何指标确认。",
    "rest_pose_recovery": "同一点序对照启用前和撤回后的坐标与控制状态。",
}
KEYS = (*TOOLS, *MODES)
GROUP = {key: name for name, ids in GROUPS.items() for key in ids}
# Public template placeholders. Output directories and --write destinations are not inputs.
OUTPUTS = {"output-dir", "output.blend", "cuts", "capture"}
OUTPUT_FILES = {"generate character": ["json","images","blend_optional","glb_optional"],
                "surface-scan": ["json", "images_optional"], "views --quick": ["json", "images"], "loft --quick": ["json", "images"],
                "export": ["blend"], "contact": ["json"], "contact --balance": ["json"],
                "sections": ["json", "html"], "preview --fit": ["json", "blend_optional"],
                "inspect --projection": ["json","images","html"], "inspect --delivery": ["json"], "dataset render": ["json", "images"]}


def inputs_for(key):
    if key == "audit":
        return []
    words = spec_for(key).args.split()
    result = []
    for i, word in enumerate(words):
        if i and words[i - 1] == "--write":
            continue
        if word in OUTPUTS and not (key == "figure upper" and word == "capture"):
            continue
        if "." in word or word.isupper() or word == "capture":
            result.append(word)
    return list(dict.fromkeys(result))


def capability(key):
    spec = spec_for(key)
    from starters import STARTERS, guide
    return dict(**({"starter":guide(key)} if key in STARTERS else {}), tool=key, group=GROUP.get(key.split()[0], "anatomy"), 作用=spec.use,
                命令模板=template(key), required_inputs=inputs_for(key),
                outputs=OUTPUT_FILES.get(key, ["json"]), review_hint=spec.review,
                **{"可加 --next": key in DIRECT}, categories=[k for k, g in GOALS.items() if key in g.routes])


def catalog(args, verbose=False):
    """Page the existing registry, keeping exact mode identities."""
    options = {}
    check(len(args) % 2 == 0, "help --capabilities [--category ID] [--input ROLE] [--tool ID] [--group ID] [--offset N --limit N]")
    for k, v in zip(args[::2], args[1::2]):
        check(k in ("--category", "--tool", "--input", "--offset", "--limit", "--group")
              and k not in options and v.strip(), "未知或重复的能力筛选条件")
        options[k] = v
    cat = options.get("--category")
    check(cat is None or cat in GOALS, "未知检查类别，请查 plan --intent-schema")
    key = options.get("--tool")
    role = options.get("--input")
    group = options.get("--group")
    check(group is None or group in GROUPS, "未知工作台")
    start = int(options.get("--offset", "0"))
    limit = int(options.get("--limit", "12" if not verbose else "6"))
    check(start >= 0 and 1 <= limit <= 100, "offset >= 0, limit 1..100")
    rows = []
    for name in GOALS[cat].routes if cat else KEYS:
        if key and key != name:
            continue
        row = capability(name)
        if group and row["group"] != group:
            continue
        if role and not any(role == r or r.endswith("." + role.lstrip(".")) for r in row["required_inputs"]):
            continue
        if not verbose:
            row = {k: row[k] for k in ("tool", "作用", "required_inputs", "可加 --next")}
        rows.append(row)
    return dict(entries=rows[start:start + limit], count=len(rows),
                next_offset=start + limit if start + limit < len(rows) else None,
                categories=list(GOALS), 展开=verbose)


def schema():
    from stage_plan import ROUTES, STAGES
    return dict(object_types=list(ROUTES), stages=list(STAGES), categories=list(GOALS), symptoms=SYMPTOMS, 约束=GUARDS,
                example={"checks": [{"category": k} for k in GOALS]},
                target_examples=[
                    {"category": "assembly_relation", "target": {"a": "shell", "b": "insert",
                       "min_gap_mm": 0.1, "max_gap_mm": 0.5, "max_intersections": 0}},
                    {"category": "topology", "target": {"object": "shell", "geometry": {"boundary_edges": 0}}},
                ],
                fields=["object_type", "stage", "goal", "region", "tool", "checks", "symptoms", "constraints", "inputs", "poses"],
                帮助="按 object_type 和 stage 查询专项。checks 每项含 category，验收用 target 指定对象和限值，region 只描述范围。已有规格用 plan --from-spec FILE。inputs 用能力目录中的输入角色名。不会打开输入或执行命令。")


def _unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), "重复的 JSON 字段")
    return d


def _read(src):
    if src == "-":
        text = sys.stdin.read(65537)
    elif src.lstrip().startswith("{"):
        text = src
    else:
        path = Path(src)
        check(path.is_file() and path.stat().st_size <= 65536, "意图文件必须为 64 KiB 内的 JSON")
        text = path.read_text("utf-8-sig")
    check(len(text.encode()) <= 65536, "意图超过 64 KiB")
    return json.loads(text, object_pairs_hook=_unique)


def _label(x):
    return isinstance(x, str) and x == x.strip() and x.isprintable() and 0 < len(x) <= 160


def intent(doc):
    check(type(doc) is dict and doc.keys() <= set(schema()["fields"]), "未知意图字段，请查 plan --intent-schema")
    check("stage" not in doc or "object_type" in doc, "stage 需要 object_type")
    for name in ("goal", "region", "tool", "object_type", "stage"):
        check(name not in doc or _label(doc[name]), "请提供有效的 " + name)
    for name in ("inputs", "constraints", "poses", "symptoms"):
        value = doc.get(name, [])
        check(type(value) is list and len(value) <= 64 and all(map(_label, value)), name + " 需要短字符串数组")
    checks = doc.get("checks", [])
    check(type(checks) is list and len(checks) <= CHECK_BATCH, f"checks 需要至多 {CHECK_BATCH} 条检查")
    if not checks and doc.get("goal") in GOALS:
        checks = [{"category": doc["goal"]}]
    if not checks and doc.get("goal") == "improve_joint_deformation":
        checks = [{"category": "deformation"}]
    top = doc.get("tool")
    check(not top or (top in KEYS and len(checks) <= 1), "顶层 tool 须为已登记入口，多项目请逐项指定")
    available = set(doc.get("inputs", []))
    entries = []
    for item in checks:
        check(type(item) is dict and item.keys() <= {"category", "region", "tool", "target"}
              and _label(item.get("category")) and item["category"] in GOALS, "检查类别无效，请查 plan --intent-schema")
        cat = item["category"]
        g = GOALS[cat]
        target = None
        if "target" in item:
            from task_evidence import validate_target
            target = validate_target(cat, item["target"])
        route = item.get("tool", top)
        if "tool" in item:
            check(_label(route) and route in KEYS and not top, "未知或重复指定的工具")
        region = item.get("region", doc.get("region"))
        check("region" not in item or _label(region), "区域名称无效")
        # A sample lookup never verifies a delivery. A delivery spec alone
        # also cannot establish that the caller has an LOD capture job.
        ready = [k for k in g.routes if k not in ("project", "mesh --lod") and inputs_for(k)
                 and set(inputs_for(k)) <= available]
        if cat=="visual_comparison" and "inspect --projection" in ready:
            ready = ["inspect --projection"]
        selected = route or (DELIVERY if target else (ready or g.routes)[0])
        entry = dict(category=cat, tool=selected, 命令模板=template(selected),
                     required_evidence=list(g.evidence), review_hint=g.next_check,
                     missing_inputs=[r for r in inputs_for(selected) if r not in available],
                     alternatives=[k for k in g.routes if k != selected],
                     selection_reason="explicit" if route else "inputs" if ready else "category")
        if target:
            entry["target"] = json_io.loads(json.dumps(target))
            if "a" in target:
                entry.update(required_evidence=list(GOALS["assembly_relation"].evidence),
                             review_hint=GOALS["assembly_relation"].next_check)
        elif region and g.routes[0] == DELIVERY:
            entry["target_required"] = True
            entry["review_hint"] = "区域文字不能确定验收限值，请补 checks[].target 或使用 plan --from-spec FILE。"
        if cat == "visual_comparison" and selected == "views --quick":
            entry.update(命令模板="views --quick model.blend --reference reference.blend --gray --output output-dir",
                         missing_inputs=[f for f in ("model.blend", "reference.blend") if f not in available])
        if cat == "surface_quality" and selected == "views --quick":
            entry["suggested_category"] = "visual_comparison"
        if cat=="visual_comparison" and selected=="inspect --projection":
            entry.update(required_evidence=["model_sha256","spec","front_passed","holdout_passed","human_review"],
                         review_hint="先核正面与独立标注，再查侧面和留出画面。数值通过后仍需人工接受。")
        elif selected != g.routes[0]:
            entry["coverage_warning"] = "该入口可辅助排查。分项复核仍需 " + g.routes[0] + " 的实测回执。"
        if region:
            entry["region"] = region
        entries.append(entry)
    if top and not entries:
        entries.append(dict(tool=top, 命令模板=template(top),
                            missing_inputs=[r for r in inputs_for(top) if r not in available],
                            review_hint=spec_for(top).review, selection_reason="explicit"))
    symptoms = doc.get("symptoms", [])
    unknown = [s for s in symptoms if s not in SYMPTOMS]
    hints = [{"symptom": s, "tool": SYMPTOMS[s], "命令模板": template(SYMPTOMS[s])}
             for s in symptoms if s in SYMPTOMS]
    context = None
    if "object_type" in doc:
        from stage_plan import specialist
        context = specialist(doc)
        if not entries:
            entries.append(context)
    check(entries or symptoms, "需要 checks、object_type、tool、症状或支持的 goal，请查 plan --intent-schema")
    constraints = [dict(requirement=c, review_hint=GUARDS.get(c, "自定义保护项，需另定判据并复核。"))
                   for c in dict.fromkeys(doc.get("constraints", []))]
    result = dict(entries=entries, 约束=constraints, symptom_checks=hints,
                  unresolved_symptoms=unknown, 只诊断=True, 验收=0)
    if context and (checks or top):
        result["specialist"] = context
    if entries or hints:
        result["首选工具"] = (entries or hints)[0]["tool"].split()[0]
    for k in ("goal", "region", "poses", "inputs"):
        if k in doc:
            result[k] = doc[k]
    return result


def from_spec(path):
    """Expand the exact physical checks without inventing unmeasured targets."""
    from delivery_check import read_spec
    import hashlib

    path = Path(path)
    check(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1024 * 1024,
          "需要 1 MiB 以内的验收规格文件")
    raw = path.read_bytes()
    spec = read_spec(raw)
    checks = []
    for row in spec.get("objects", [spec]):
        for key, category in (("dimensions", "dimensional_accuracy"), ("geometry", "topology")):
            if row.get(key):
                check_row = {"category": category}
                if "object" in row:
                    check_row["target"] = {"object": row["object"], key: row[key]}
                checks.append(check_row)
    for pair in spec.get("relations", []):
        checks.append({"category": "assembly_relation", "target": pair})
    if spec.get("require_standalone"):
        checks.append({"category": "delivery"})
    check(checks, "清点清单不含验收指标")
    # Split only the requests to the intent validator. The physical specification
    # and the identity of the cold-read receipt remain indivisible.
    result = intent(dict(checks=checks[:CHECK_BATCH], inputs=["spec.json"]))
    for i in range(CHECK_BATCH, len(checks), CHECK_BATCH):
        batch = intent(dict(checks=checks[i:i + CHECK_BATCH], inputs=["spec.json"]))
        result["entries"].extend(batch["entries"])
    result.update(planned_spec_sha256=hashlib.sha256(raw).hexdigest(), check_count=len(checks),
                  batch_size=CHECK_BATCH, batch_count=(len(checks) + CHECK_BATCH - 1) // CHECK_BATCH)
    return result


def plan(args):
    if args[:1] == ["--from-spec"]:
        check(len(args) == 2, "plan --from-spec FILE")
        return from_spec(args[1])
    if args == ["--intent-schema"]:
        return schema()
    check(args[:1] == ["--intent"] and len(args) >= 2, "plan --intent FILE|- [--report report.json]")
    result = intent(_read(args[1]))
    if args[2:]:
        from diagnosis_cli import command
        check(args[2] in ("--report", "--input") and not (args[1] == "-" and "-" in args[2:]),
              "附加实测请用 --report 或 --input，标准输入只能使用一次")
        result["实测诊断"] = command(args[2:])[0]
        result["首选工具"] = result["实测诊断"]["首选工具"]
    return result
