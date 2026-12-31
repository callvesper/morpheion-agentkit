"""Field and provenance checks for receipts captured by the DSH/Codex adapter.

The adapter, not a user-supplied evidence file, supplies the live CLI reply.
Keep this module stdlib-only: the adapter may have no Blender or NumPy import.
"""
from fractions import Fraction
import hashlib
import json as wire
import math
from pathlib import Path

from delivery_check import _object, read_spec
from morpheion_core import json_io as json

DELIVERY = "inspect --delivery model.blend --spec checks.json"
NEXT = {
    "dimensional_accuracy": DELIVERY,
    "assembly_relation": DELIVERY,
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


def validate_target(category, target):
    """Validate one public check target using the same contracts as inspect --delivery."""
    if type(target) is not dict:
        raise ValueError("target must identify an object or a pair of objects")
    if category == "assembly_relation" or (category == "dimensional_accuracy" and "a" in target):
        if not {"a", "b"} <= target.keys():
            raise ValueError("target needs two object names and one or more relation limits")
        endpoints = [{"object": target[key]} for key in ("a", "b")]
        read_spec(wire.dumps(dict(unit="mm", objects=endpoints, relations=[target])))
        # Swapping endpoints does not change the task's identity.
        a, b = sorted((target["a"], target["b"]))
        return dict(target, a=a, b=b)

    fields = {"dimensional_accuracy": {"object", "dimensions"},
              "topology": {"object", "geometry"}, "delivery": {"object"}}
    if category not in fields:
        raise ValueError("This category does not support a delivery target")
    if target.keys() != fields[category]:
        raise ValueError("target for " + category + " requires " + ", ".join(sorted(fields[category])))
    _object(target, allow_empty=category == "delivery")
    return target


class Coverage(dict):
    """Category gaps plus named criteria from the same single inspection."""

    def __init__(self, data, sources):
        super().__init__((key, []) for key in ("dimensional_accuracy", "topology", "assembly_relation", "delivery"))
        self.data = data
        self.sources = sources
        self.common = []
        self.objects = {}
        self.relations = {}

    def identity_error(self, gap):
        self.common.append(gap)
        for gaps in self.values():
            gaps.append(gap)


def _relation_ok(row, rule):
    gap, hits = row.get("gap_mm"), row.get("intersections")
    return (row.get("spec") == rule and row.get("passed") is True and row.get("issues") == []
            and type(hits) is int and 0 <= hits <= rule.get("max_intersections", hits)
            and (("min_gap_mm" not in rule and "max_gap_mm" not in rule)
                 or (_number(gap) and rule.get("min_gap_mm", 0) <= gap <= rule.get("max_gap_mm", gap))))


def _delivery(data, sources):
    """A passing file check can cover several categories, but only within its spec."""
    d = json.external(data)
    model, spec = sources
    missing = Coverage(data, sources)
    raw = Path(spec["文件"]).read_bytes()
    if (d.get("model_sha256") != model["sha256"] or d.get("spec_sha256") != spec["sha256"]
            or hashlib.sha256(raw).hexdigest() != spec["sha256"]):
        missing.identity_error("input_sha256")
    if d.get("cold_open") is not True:
        missing.identity_error("successful_cold_open")
    rules = read_spec(raw)
    targets = rules.get("objects", [rules])
    reports = d.get("objects", [d])
    specified_dims = specified_geometry = False
    if len(targets) != len(reports):
        missing.identity_error("object_count")
    for i, (rule, row) in enumerate(zip(targets, reports)):
        prefix = f"objects.{i}." if "objects" in rules else ""
        if "object" in rule and rule["object"] != row.get("object"):
            missing.identity_error(prefix + "object")
            continue
        # Index only criteria whose measurements independently meet their rules.
        covered = {"dimensions": {}, "geometry": {}}
        if row.get("object"):
            missing.objects[row["object"]] = covered
        dims, coords = rule.get("dimensions", {}), row.get("dimensions", {})
        if dims:
            specified_dims = True
            units = row.get("mm_per_blender_unit")
            physical = _number(units) and units > 0
            if not physical:
                missing["dimensional_accuracy"].append(prefix + "dimensions")
            for key, criterion in dims.items():
                if not _dimension_ok(key, coords.get(key, {}), criterion):
                    missing["dimensional_accuracy"].append(prefix + "dimensions." + key)
                elif physical:
                    covered["dimensions"][key] = criterion
        maxima, counts = rule.get("geometry", {}), row.get("geometry", {})
        if maxima:
            specified_geometry = True
            same_limits = row.get("geometry_maxima") == maxima
            if not same_limits:
                missing["topology"].append(prefix + "geometry_maxima")
            for key, limit in maxima.items():
                if type(counts.get(key)) is not int or not 0 <= counts[key] <= limit:
                    missing["topology"].append(prefix + "geometry." + key)
                elif same_limits:
                    covered["geometry"][key] = limit
    if not specified_dims:
        missing["dimensional_accuracy"].append("dimensions")
    if not specified_geometry:
        missing["topology"].append("geometry_maxima")
    relations = rules.get("relations", [])
    if not relations:
        missing["assembly_relation"].append("relations")
    same_count = len(relations) == len(d.get("relations", []))
    if not same_count:
        missing["delivery"].append("relation_count")
        missing["assembly_relation"].append("relation_count")
    for i, (rule, row) in enumerate(zip(relations, d.get("relations", []))):
        pair = frozenset((rule["a"], rule["b"]))
        if not _relation_ok(row, rule):
            missing["delivery"].append(f"relations.{i}")
            missing["assembly_relation"].append(f"relations.{i}")
        elif same_count:
            missing.relations[pair] = rule
    if not (rules.get("require_standalone") is True and d.get("external_paths") == 0
            and d.get("linked_libraries") == 0):
        missing["delivery"].append("require_standalone")
    return missing


def _inside(rule, requested):
    # Compare the full allowed intervals, never just the observed centre.
    # Decimal inputs such as 0.1 + 0.2 need exact arithmetic at the boundary.
    def interval(item):
        center, tolerance = (Fraction(str(item[k])) for k in ("target", "tolerance"))
        return center - tolerance, center + tolerance

    lo, hi = interval(rule)
    left, right = interval(requested)
    return left <= lo and hi <= right and rule.get("z_mm") == requested.get("z_mm")


def target_gaps(category, target, data, sources, *, coverage=None):
    """Check one declared target. Unrelated failures still block the combined receipt in the adapter."""
    target = validate_target(category, target)
    if not isinstance(data, dict) or len(sources) != 2:
        return ["delivery_inputs"]
    if coverage is None:
        coverage = _delivery(data, sources)
    if not isinstance(coverage, Coverage) or coverage.data is not data or coverage.sources is not sources:
        return ["delivery_inputs"]
    if coverage.common:
        return list(coverage.common)
    if "a" in target:
        pair = frozenset((target["a"], target["b"]))
        rule = coverage.relations.get(pair)
        if not rule:
            return ["target.relation"]
        gaps = []
        for key in ("min_gap_mm", "max_gap_mm", "max_intersections"):
            if key not in target:
                continue
            # A missing bound is not covered, even if the returned reading happens to fit.
            if key not in rule or (rule[key] < target[key] if key == "min_gap_mm" else rule[key] > target[key]):
                gaps.append("target.relation." + key)
        return gaps
    match = coverage.objects.get(target["object"])
    if not match:
        return ["target.object"]
    if category == "delivery":
        return list(coverage["delivery"])
    gaps = []
    if category == "topology":
        for key, limit in target["geometry"].items():
            maximum = match["geometry"].get(key)
            if maximum is None or maximum > limit:
                gaps.append("target.geometry." + key)
    else:
        for key, requested in target["dimensions"].items():
            measured = match["dimensions"].get(key)
            if not measured or not _inside(measured, requested):
                gaps.append("target.dimensions." + key)
    return gaps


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
