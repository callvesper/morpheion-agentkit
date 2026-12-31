"""Field and provenance checks for receipts captured by the DSH/Codex adapter.

The adapter, not a user-supplied evidence file, supplies the live CLI reply.
Keep this module stdlib-only: the adapter may have no Blender or NumPy import.
"""
import math
from pathlib import Path

from morpheion_core import json_io as json

DELIVERY = "inspect --delivery model.blend --spec checks.json"
NEXT = {
    "dimensional_accuracy": DELIVERY,
    "topology": DELIVERY,
    "delivery": DELIVERY,
    "surface_quality": "detail --surface recipe.json --trial",
    "deformation": "sections recipe.json output-dir",
}


def inputs(argv, proof):
    """Resolve only command-selected inputs in the trusted workspace before execution."""
    if argv[:2] == ["inspect", "--delivery"] and len(argv) == 5 and argv[3] == "--spec":
        return [proof(argv[2]), proof(argv[4])]
    if argv[:2] == ["detail", "--surface"] and len(argv) >= 4 and argv[3] == "--trial":
        recipe = Path(argv[2])
        source = proof(str(recipe))
        doc = json.loads(recipe.read_bytes())
        files = [doc["当前"], doc["参照"]]
    elif argv[:1] == ["sections"] and len(argv) >= 3 and not argv[1].startswith("--"):
        recipe = Path(argv[1])
        source = proof(str(recipe))
        doc = json.loads(recipe.read_bytes())
        files = [s["数据"] for s in doc["样本"]]
    else:
        return []
    return [source] + [proof(str(recipe.resolve().parent / name)) for name in files]


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _dimension_ok(key, row, rule):
    if row.get("passed") is not True or row.get("target_mm") != rule["target"] or (
        row.get("tolerance_mm") != rule["tolerance"] or row.get("z_mm") != rule.get("z_mm")
    ):
        return False
    fields = ["actual_mm"]
    if key.endswith("_diameter"):
        fields += ["span_x_mm", "span_y_mm", "radial_diameter_mm"]
        if row.get("actual_mm") != row.get("radial_diameter_mm"):
            return False
    if not all(_number(row.get(k)) for k in [*fields, "max_error_mm"]):
        return False
    delta = max(abs(row[k] - rule["target"]) for k in fields)
    return delta == row["max_error_mm"] and delta <= rule["tolerance"]


def _delivery(data, sources):
    """A passing file check can cover several categories, but only within its spec."""
    d = json.external(data)
    model, spec = sources
    common = []
    if d.get("model_sha256") != model["sha256"] or d.get("spec_sha256") != spec["sha256"]:
        common.append("input_sha256")
    if d.get("cold_open") is not True:
        common.append("successful_cold_open")
    rules = json.loads(Path(spec["文件"]).read_bytes())
    rules = json.external(rules)
    missing = {k: common.copy() for k in ("dimensional_accuracy", "topology", "delivery")}

    targets = rules.get("objects", [rules])
    reports = d.get("objects", [d])
    specified_dims = specified_geometry = False
    if len(targets) != len(reports):
        for gaps in missing.values():
            gaps.append("object_count")
    for i, (rule, row) in enumerate(zip(targets, reports)):
        prefix = f"objects.{i}." if "objects" in rules else ""
        if "object" in rule and rule["object"] != row.get("object"):
            for gaps in missing.values():
                gaps.append(prefix + "object")
            continue
        dims, coords = rule.get("dimensions", {}), row.get("dimensions", {})
        if dims:
            specified_dims = True
            units = row.get("mm_per_blender_unit")
            if not _number(units) or not units:
                missing["dimensional_accuracy"].append(prefix + "dimensions")
            for key, criterion in dims.items():
                if not _dimension_ok(key, coords.get(key, {}), criterion):
                    missing["dimensional_accuracy"].append(prefix + "dimensions." + key)
        maxima, counts = rule.get("geometry", {}), row.get("geometry", {})
        if maxima:
            specified_geometry = True
            if row.get("geometry_maxima") != maxima:
                missing["topology"].append(prefix + "geometry_maxima")
            for key, limit in maxima.items():
                if type(counts.get(key)) is not int or not 0 <= counts[key] <= limit:
                    missing["topology"].append(prefix + "geometry." + key)
    if not specified_dims:
        missing["dimensional_accuracy"].append("dimensions")
    if not specified_geometry:
        missing["topology"].append("geometry_maxima")
    relations = rules.get("relations", [])
    if len(relations) != len(d.get("relations", [])):
        missing["delivery"].append("relation_count")
    for i, (rule, row) in enumerate(zip(relations, d.get("relations", []))):
        gap, hits = row.get("gap_mm"), row.get("intersections")
        if (row.get("spec") != rule or row.get("passed") is not True or row.get("issues") != []
                or type(hits) is not int or not 0 <= hits <= rule.get("max_intersections", hits)
                or (("min_gap_mm" in rule or "max_gap_mm" in rule) and
                    (not _number(gap) or not rule.get("min_gap_mm", 0) <= gap <= rule.get("max_gap_mm", gap)))):
            missing["delivery"].append(f"relations.{i}")
    if not (rules.get("require_standalone") is True and d.get("external_paths") == 0
            and d.get("linked_libraries") == 0):
        missing["delivery"].append("require_standalone")
    return missing


def _surface(data, sources):
    before, after = data.get("原面", []), data.get("试形", [])
    missing = []
    if any(data.get("来源", {}).get(k) != p["sha256"] for k, p in zip(("当前", "参照"), sources[1:], strict=True)):
        missing.append("source_sha256")
    if not (data.get("共同点", 0) > 0 and len(before) == len(after) == len(data.get("指标", [])) == 2
            and all(_number(x) and _number(y) and y <= x + 1e-8 for x, y in zip(before, after))):
        missing.append("comparable_surface_without_regression")
    return {"surface_quality": missing}


def _sections(data, sources):
    # One pose sampled with several cut angles is not a motion sequence.
    rows = data.get("逐姿", [])
    missing = []
    if data.get("配方摘要") != sources[0]["sha256"] or not sources[1:] or (
        [q["摘要"] for q in data.get("来源", [])] != [q["sha256"] for q in sources[1:]]
    ):
        missing.append("source_sha256")
    if len({r.get("输入姿势序", r["姿势"]) for r in rows}) < 2:
        missing.append("multiple_poses")
    if not data.get("来源") or any(s.get("has_distinct_frames") is not True for s in data["来源"]):
        missing.append("distinct_mesh_frames")
    if not rows or any(not r["样本"] or any(not s["各刀"] for s in r["样本"]) for r in rows):
        missing.append("section_samples")
    cuts = [cut for r in rows for s in r["样本"] for cut in s["各刀"]]
    if any(c["交点mm"] or any(c[k]["缺测"] or c[k]["多层"] for k in ("上", "下")) for c in cuts):
        missing.append("unambiguous_section_coverage")
    return {"deformation": missing}


def assess(argv, data, sources):
    """Give per-category missing fields for a supported measurement command."""
    if not sources or not isinstance(data, dict):
        return {}
    if argv[:2] == ["inspect", "--delivery"]:
        return _delivery(data, sources)
    if argv[:2] == ["detail", "--surface"]:
        return _surface(data, sources)
    if argv[0] == "sections":
        return _sections(data, sources)
    return {}
