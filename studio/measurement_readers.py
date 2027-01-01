"""Translate tool reports into typed observations. Ignore narrative advice and object labels."""

import re

from diagnosis import numeric
from morpheion_core import json_io
from morpheion_core.core import check


def count(v):
    check(type(v) is int and v >= 0, "计数应为非负整数")
    return v


def value(v):
    check(numeric(v), "实测值或限值无效")
    return v


def many(items):
    check(type(items) is list and items, "报告缺少测量项")
    return items


def selected(rows, key, sample):
    available = many(rows)
    if sample is None:
        return available
    chosen = [r for r in available if r[key] == sample]
    check(len(chosen) == 1, "样本名不存在或不唯一")
    return chosen


def _delivery_dimension(key, row, e):
    from delivery_check import AXES

    band = bool(re.fullmatch(r"[a-z][a-z0-9_]{0,60}_diameter", key))
    check(key in AXES or band, "未知交付尺寸")
    row = {} if row is None else row
    check(type(row) is dict, "交付尺寸应为读数对象")
    # The native diameter's actual_mm is an alias of the radial value, not a
    # substitute for the two independent spans. Recompute from the three samples.
    fields = ("span_x_mm", "span_y_mm", "radial_diameter_mm") if band else ("actual_mm",)
    required = ("target_mm", "tolerance_mm", *fields) + (("z_mm",) if band else ())
    absent = [name for name in required if row.get(name) is None]
    if absent:
        e.add("delivery_missing", 指标=key, missing_fields=absent)
        return
    target, tolerance = value(row["target_mm"]), value(row["tolerance_mm"])
    check(0 <= tolerance < target <= 1e12, "交付目标或容差无效")
    samples = {name: value(row[name]) for name in fields}
    check(min(samples.values()) >= 0, "交付尺寸应为非负读数")
    fact = dict(指标=key, target_mm=target, 容差mm=tolerance, **samples)
    if band:
        z = row["z_mm"]
        check(type(z) is list and len(z) == 2 and 0 <= value(z[0]) <= value(z[1]) <= 1e12,
              "直径测量高度带无效")
        fact["z_mm"] = z
    worst = max(fields, key=lambda name: abs(samples[name] - target))
    delta = samples[worst] - target
    fact.update(reading=worst, delta_mm=delta, max_error_mm=abs(delta))
    e.note(**fact)
    if abs(delta) > tolerance:
        e.add("delivery_dimension", excess=abs(delta) - tolerance, **fact)


def delivery(d, e):
    """Use only the cold-open report. Never open an embedded path or trust a pass flag."""
    # Both the CLI and plan --report decode wire aliases before diagnosis.
    if "宽高" in d or "通过" in d:
        d = json_io.external(d)
    if d.get("cold_open") is not True:
        e.add("delivery_missing", 指标="cold_open")
        return
    issues = d["issues"]
    check(type(issues) is list and all(type(s) is str for s in issues), "交付问题列表无效")
    check(not d.get("inventory"), "对象清单仅用于选择网格，复测请用 --spec")
    missing = set()
    # Older receipts only recorded the standalone requirement on failure.
    standalone = d.get("require_standalone", True if "EXTERNAL_DEPENDENCY" in issues else None)
    check(standalone is None or type(standalone) is bool, "独立交付要求无效")
    deps = {k: d.get(k) for k in ("external_paths", "linked_libraries")}
    e.note(require_standalone=standalone, **deps)
    for key, n in deps.items():
        if n is None:
            missing.add(key)
        elif count(n) and standalone:
            e.add("delivery_dependency", 指标=key, 实测=n, 限值=0)
    if "EXTERNAL_DEPENDENCY" in issues and not (standalone and any(deps.values())):
        missing.add("EXTERNAL_DEPENDENCY")

    for name in sorted(missing):
        e.add("delivery_missing", 指标=name)
    if "objects" not in d:
        return _delivery_object(d, e, issues)

    from diagnosis import Evidence
    rows, relations = d["objects"], d["relations"]
    check(type(rows) is list and 1 <= len(rows) <= 256 and type(relations) is list and len(relations) <= 512,
          "多对象报告格式无效")
    names = [row["object"] for row in rows]
    check(all(type(n) is str and n.strip() for n in names) and len(set(names)) == len(names), "对象名无效或重复")
    related = set()
    for i, row in enumerate(relations):
        spec = row["spec"]
        a, b = spec["a"], spec["b"]
        check(a in names and b in names and a != b, "关系中有未知对象")
        related.update((a, b))
        fact = dict(pair_index=i, a=a, b=b)
        tests = [("min_gap_mm","gap_mm"), ("max_gap_mm","gap_mm"), ("max_intersections","intersections")]
        check(any(key in spec for key, _ in tests), "缺少关系限值")
        for key, field in tests:
            if key not in spec:
                continue
            reading = row.get(field)
            test = count if field == "intersections" else value
            limit = test(spec[key])
            check(limit >= 0, "关系限值不可为负")
            if reading is None or (field == "gap_mm" and d.get("unit_system") not in ("METRIC","IMPERIAL")):
                e.add("delivery_missing", 指标=field, **fact)
                continue
            check(test(reading) >= 0, "读数不可为负")
            evidence = dict(fact, 指标=key, 实测=reading, 限值=limit)
            e.note(**evidence)
            excess = limit - reading if key == "min_gap_mm" else reading - limit
            if excess > 0:
                e.add("delivery_relation", excess=excess, **evidence)
    for row in rows:
        local = Evidence()
        _delivery_object(dict(row, unit_system=d.get("unit_system")), local, row["issues"], row["object"] in related)
        for finding in local.findings:
            finding.fact.update(object=row["object"], 来源=e.source)
            e.findings.append(finding)
        for fact in local.info:
            e.info.append(dict(fact, object=row["object"], 来源=e.source))
    for code in issues:
        if code == "AUTOEXEC_BLOCKED":
            e.add("delivery_execution", 指标=code)
        elif not (code == "EXTERNAL_DEPENDENCY" or code.startswith(("OBJECT_FAILED:", "RELATION_FAILED:"))):
            e.add("delivery_missing", 指标="unconfirmed_issue")


def _delivery_object(d, e, issues, paired=False):
    from delivery_check import COUNTS
    check(type(issues) is list and all(type(s) is str for s in issues), "交付问题列表无效")
    dims = d.get("dimensions", {})
    limits, counts = d.get("geometry_maxima"), d.get("geometry")
    check(type(dims) is dict and len(dims) <= 64, "交付尺寸列表无效")
    check(all(v is None or type(v) is dict for v in (limits, counts)), "交付拓扑数据无效")
    missing = set()
    unavailable = {"MESH_NOT_FOUND", "AMBIGUOUS_OBJECT", "EMPTY_SURFACE", "NOT_MESH", "INVALID_SURFACE", "OBJECT_NOT_IN_VIEW_LAYER",
                   "PHYSICAL_UNITS_UNDEFINED", "DIMENSIONS_REQUIRE_SURFACE_VERTICES"}
    for code in issues:
        reason, _, key = code.partition(":")
        if code == "AUTOEXEC_BLOCKED":
            e.add("delivery_execution", 指标=code)
        elif code == "EXTERNAL_DEPENDENCY":
            continue
        elif reason == "GEOMETRY_LIMIT" and key in (limits or {}):
            continue  # Recompute flagged and unflagged criteria below.
        elif reason == "DIMENSION_OUT_OF_TOLERANCE" and key in dims:
            continue
        elif code in unavailable:
            missing.add(code)
        elif reason != "MISSING_BAND" or key not in dims:
            missing.add("unconfirmed_issue")

    if (counts is None or limits is None) and not missing.intersection(unavailable):
        missing.add("geometry" if counts is None else "geometry_maxima")
    for key, limit in sorted((limits or {}).items()):
        check(key in COUNTS, "未知交付拓扑限值")
        actual = (counts or {}).get(key)
        if actual is None or limit is None:
            missing.add(key)
            continue
        fact = dict(指标=key, 实测=count(actual), 限值=count(limit))
        e.note(**fact)
        if actual > limit:
            e.add("delivery_topology", excess=actual - limit, **fact)

    if dims:
        scale = d.get("mm_per_blender_unit")
        if d.get("unit_system") not in ("METRIC", "IMPERIAL") or scale is None or value(scale) <= 0:
            missing.add("PHYSICAL_UNITS_UNDEFINED")
        loose = (counts or {}).get("loose_vertices")
        if loose is None or count(loose):
            missing.add("DIMENSIONS_REQUIRE_SURFACE_VERTICES")
        if not missing.intersection(unavailable):
            for key, row in sorted(dims.items()):
                if "MISSING_BAND:" + key in issues:
                    e.add("delivery_missing", 指标=key, 原因="MISSING_BAND")
                else:
                    _delivery_dimension(key, row, e)
    elif ("dimensions" not in d and d.get("unit_system") in ("METRIC", "IMPERIAL")
          and (counts or {}).get("loose_vertices") == 0 and not missing.intersection(unavailable)):
        # A native report with usable units and surface vertices always includes
        # this container, even for a geometry-only specification.
        missing.add("dimensions")
    elif not limits and not missing and not paired:
        missing.add("criteria")
    for name in sorted(missing):
        e.add("delivery_missing", 指标=name)


def outline(d, e):
    surface = "外形" in d
    current = many(d["外形" if surface else "机位"])
    for row in current:
        name = row["名称"]
        missing = row["缺测高度mm" if surface else "缺测行"]
        peak = row.get("最大边差mm" if surface else "最大位移mm")
        limit = d.get("容差mm") if surface else row.get("限移mm")
        if missing or row.get("对照缺测行") or peak is None or limit is None:
            e.add(
                "view",
                指标="外缘",
                分组=name,
                缺测数=len(missing) + len(row.get("对照缺测行", [])),
                实测=peak,
                限值=limit,
            )
            continue
        check(value(limit) >= 0 and value(peak) >= 0, "外缘测量无效")
        over = peak > limit + (0 if surface else 1.0e-8)
        data = {
            "分组": name,
            "指标": "外缘偏差mm",
            "实测": peak,
            "限值": limit,
            "位置": row.get("峰值高度mm", row.get("峰值行")),
        }
        e.note(**data)
        if over:
            e.add("outline", excess=peak - limit, **data)
    for row in d.get("对照外形", []):
        if row["缺测高度mm"]:
            e.add("view", 指标="对照缺测高度mm", 分组=row["名称"], 缺测数=len(row["缺测高度mm"]))


def contact(d, e):
    stats = d["统计"]
    check(count(stats["时刻数"]) > 0 and count(stats["检查总数"]) > 0, "接触报告没有实际配对")
    counters = {k: count(stats[k]) for k in ("失联累计", "异常对数", "严格相穿对", "异常时刻数")}
    e.note(**counters, 时刻数=stats["时刻数"])
    for k, v in counters.items():
        if v:
            e.add("contact", 指标=k, 实测=v, 姿势=stats.get("首发"), 峰帧=stats.get("峰帧"))
    if not any(counters.values()) and stats.get("通过") is not True:
        e.add("contact", 指标="配对结论未证实")


def balance(d, e):
    r = d["stats"]
    check(count(r["samples"]) > 0, "受力报告无取样")
    issues = r["issues"]
    check(type(issues) is dict and type(r["ok"]) is bool, "受力报告无效")
    e.note(姿势数=r["samples"], 最低余量=r.get("lowest_margin"), 负重滑移=r.get("max_loaded_drift"))
    if not r["ok"] or issues or d.get("refine_frames"):
        e.add(
            "balance",
            指标="支撑复核",
            异常=issues,
            加密帧=d.get("refine_frames", []),
            余量=r.get("lowest_margin"),
        )


def sections(d, e):
    if "逐姿" in d:
        cuts = [
            s for frame in many(d["逐姿"]) for item in many(frame["样本"]) for s in many(item["各刀"])
        ]
        sides = [s[k] for s in cuts for k in ("上", "下")]
        missed = sum(count(x["缺测"]) for x in sides)
        multi = sum(len(x["多层"]) for x in sides)
        crossings = sum(len(s["交点mm"]) for s in cuts)
    else:
        check(count(d["剖面数"]) > 0, "没有有效剖面")
        missed, multi, crossings = (count(d[k]) for k in ("缺测站数", "多层站数", "交点数"))
    e.note(缺测站数=missed, 多层站数=multi, 交点数=crossings)
    if missed or multi:
        e.add("coverage", 指标="剖面覆盖", 缺测站数=missed, 多层站数=multi)
    if crossings:
        e.add("mode", 指标="未分区交点", 实测=crossings)


# The field IDs come from overlap_audit.judge, never from the human-readable 原因.
JOINT = {
    "禁穿": "exposed",
    "外露": "exposed",
    "褶内": "flex",
    "最小间距mm": "contact",
    "刚性误差mm": "rigid",
    "最长主伸缩": "strain",
    "区外最大折角度": "hinge",
    "区外最小面比": "thickness",
    "厚度保留下限": "thickness",
    "厚度保留差": "thickness",
    "过渡宽差mm": "flex",
    "折返量差mm": "flex",
    "峰位差mm": "flex",
    "弦高损失mm": "flex",
    "交点差mm": "flex",
}


def overlap(d, e, sample):
    mode = d["运动方式"]
    check(mode in ("待判断", "搭盖", "刚性", "留隙"), "未知运动方式")
    if mode == "待判断":
        e.add("mode", 指标="运动方式", 实测=mode)
    for s in selected([r for r in d["样本"] if r["名"] != d.get("参照")], "名", sample):
        name = s["名"]
        if "逐姿" in s:
            issues = s["异常"]
            missing = len(s["缺测"])
            n = len(issues)
            peaks = {
                k: max(count(r["接触"]["面对"][k]) for r in many(s["逐姿"]))
                for k in ("外露", "禁穿", "褶内")
            }
        else:
            n = count(s["异常数"])
            missing = count(s["缺测数"])
            issues = [s["首例"]] if n and s.get("首例") else []
            peaks = s["逐姿峰数"]
        e.note(分组=name, 运动方式=mode, 异常数=n, 缺测数=missing, 接触峰=peaks)
        if missing:
            e.add("coverage", 指标="判形缺测", 分组=name, 实测=missing)
        for k in ("外露", "禁穿"):
            if count(peaks[k]) and not any(x["项目"] == k for x in issues):
                e.add("exposed", 指标=k, 分组=name, 实测=peaks[k])
        if n > len(issues) or (not n and not missing and mode != "待判断" and s.get("通过") is not True):
            e.add("detail_audit", 指标="异常明细不足", 分组=name, 实测=n, 可见=len(issues))
        for x in issues:
            metric = x["项目"]
            delta = abs(value(x["实测"]) - value(x["限值"])) if "实测" in x and "限值" in x else 0.0
            actual = x.get("实测", x.get("面对"))
            if metric == "褶内":
                actual = next(
                    (f["接触"]["面对"]["褶内"] for f in s.get("逐姿", []) if f["姿势"] == x["姿势"]),
                    None,
                )
            e.add(
                JOINT.get(metric, "detail_audit"),
                指标=metric,
                分组=name,
                excess=delta,
                姿势=x["姿势"],
                位置=x.get("位置mm"),
                实测=actual,
                限值=x.get("限值"),
            )


def coupled(d, e):
    r = d["all"]["after"]
    check(count(r["poses"]) > 0, "双轴无姿势")
    over = count(r["exceeded"])
    failed = count(r["failed"])
    peak = value(r["peak"])
    limit = d.get("settings", {}).get("upper")
    e.note(指标="主伸长比", 实测=peak, 限值=limit, 超限姿势=over, 姿势数=r["poses"], 保护拦截=failed)
    if over and "attribution" not in d:
        e.add("relay_detail", 指标="缺少同面单轴对照", 超限姿势=over)
    if over and any("unavailable" in r for r in d.get("attribution", [])):
        e.add(
            "motion_samples",
            指标="双轴缺单动对照",
            实测=sum("unavailable" in r for r in d["attribution"]),
        )
    if failed:
        e.add("escape", 指标="求解保护失败", 实测=failed)
    if over or (limit is not None and peak > value(limit) + 1e-10):
        single = any(count(r.get("single", 0)) for r in d.get("attribution", []))
        single = single or any(
            not all(r["after"]["angles"]) and r["after"]["over"] for r in d.get("observations", [])
        )
        e.add(
            "strain" if single else "coupled",
            指标="主伸长比",
            单轴亦超限=single if "observations" in d else None,
            实测=peak,
            限值=limit,
            超限姿势=over,
            留出超限=(d.get("holdout") or {}).get("after", {}).get("exceeded"),
        )
    if "envelope" in d and d["envelope"]["state"] != "bounded":
        e.add("envelope", 指标="角度区间", 实测=d["envelope"]["state"])
    elif d["state"] != "measured" and not over and not failed:
        e.add("layers", 指标="未确认双轴结果", 实测=d["state"])


GUARD = {
    "位移": "escape",
    "非流形或面向不一致": "topology",
    "退化面": "topology",
    "基面已退化": "topology",
    "零长边": "topology",
    "法线转角": "hinge",
    "内褶法线转角": "mode",
    "伸缩百分比": "strain",
    "新增陡折": "hinge",
    "反例": "regression",
    "原件反例超限": "regression",
    "限移": "escape",
    "无响应": "inactive",
    "测站": "local",
    "改善不足": "local",
    "新增自交": "self_contact",
}


def protect(d, e):
    response = count(d["有响应姿势"])
    blocked = count(d["拦截姿势"])
    warnings = count(d["有提示姿势"])
    e.note(响应姿势=response, 拦截姿势=blocked, 提示姿势=warnings)
    if not response:
        e.add("inactive", 指标="目标响应姿势", 实测=0)
    if "姿势" not in d:
        check(
            count(d["姿势数"]) > 0 and max(response, blocked, warnings) <= d["姿势数"], "保护姿势数不符"
        )
        if blocked or warnings:
            e.add("protect_detail", 指标="保护摘要缺分区", 实测=blocked + warnings)
        if d.get("目标联动姿势"):
            e.add("layers", 指标="双层联动", 姿势=d["目标联动姿势"])
        return
    totals = [0, 0, 0]
    for row in many(d["姿势"]):
        group = row["名称"]
        family = row.get("分层", {})
        samples = [row, *family.get("对照", [])]
        totals[0] += int(count(row["区域"]["目标"]["响应点"]) > 0)
        totals[1] += int(any(r["拦截"] for r in samples))
        totals[2] += int(any(r["提示"] for r in samples))
        if family and count(family["联动"]["目标"]["响应点"]):
            e.add("layers", 指标="双层联动", 姿势=group, 实测=family["联动"]["目标"]["位移峰"]["值"])
        for r in samples:
            for x in r["拦截"] + r["提示"]:
                key = x["检查"]
                peak = value(x["峰值"]["值"])
                e.add(
                    GUARD.get(key, "protect_detail"),
                    指标=key,
                    分组=x["区域"],
                    姿势=group,
                    实测=peak,
                    限值=d["阈值"].get(x["区域"] + key, d["阈值"].get(key)),
                    层=r.get("层"),
                    点号=x["峰值"]["点号"],
                    excess=peak,
                )
        if "复原误差" in row and value(row["复原误差"]) > 0.0005:
            e.add("restore", 指标="复原误差mm", 姿势=group, 实测=row["复原误差"], 限值=0.0005)
        for zone, part in row.get("着色", {}).get("区域", {}).items():
            if count(part["缺测面边"]):
                e.add("sampling", 指标="缺测面边", 分组=zone, 姿势=group, 实测=part["缺测面边"])
            peak = part["新增峰"]
            if peak:
                e.note(指标="分角法线新增峰度", 分组=zone, 实测=value(peak["值"]), 姿势=group)
                # A geometry normal guard is not a threshold for a shading seam.
                if not response and peak["值"] > 0:
                    e.add(
                        "shading",
                        指标="无几何响应时分角法线新增峰度",
                        分组=zone,
                        实测=peak["值"],
                        姿势=group,
                    )
    check(totals == [response, blocked, warnings], "保护摘要和实测不一致")


def preview(d, e, sample):
    for area in selected(d["区域"], "名称", sample):
        name = area["名称"]
        e.note(
            分组=name,
            状态=area["状态"],
            强度=area["选用"],
            原超差mm=value(area["原超差mm"]),
            改善mm=value(area["改善mm"]),
        )
        if value(area["撤回误差mm"]) > 0.0005:
            e.add("restore", 指标="复原误差mm", 分组=name, 实测=area["撤回误差mm"], 限值=0.0005)
        options = many(area["方案"])
        # Rejected alternatives must not turn an accepted winner into a failure.
        if area["选用"] is not None:
            test = [r for r in options if r["强度"] == area["选用"]]
            check(
                len(test) == 1
                and not test[0]["拦截"]
                and value(test[0]["最大超差mm"]) == 0
                and area["状态"] == "局部通过",
                "选中结果不符",
            )
        elif area["状态"] == "拦截":
            for trial in options:
                for k in many(trial["拦截"]):
                    e.add(
                        GUARD.get(k, "local"),
                        指标=k,
                        分组=name,
                        强度=trial["强度"],
                        主目标超差mm=value(trial["最大超差mm"]),
                        位移峰mm=value(trial["位移峰mm"]),
                    )
        else:
            check(area["状态"] == "保留原样" and area["原超差mm"] == 0, "未识别的试修状态")


def surface(d, e):
    low = count(d["覆盖"]["采样不足"])
    stable = count(d["两档一致点数"])
    candidates = count(d["候选数"]) if "候选数" in d else len(d["候选"])
    e.note(采样不足=low, 一致点=stable, 候选=candidates)
    if "surface_metrics" in d and not count(d["surface_metrics"]["valid_vertices"]):
        e.add("sampling", 指标="有效测点", 实测=0, 原因="检查选区、保护和遮挡")
    if "source_mesh" in d:
        e.blend_scans.add(e.source)
        if d["source_mesh"].get("warnings"):
            e.add("sampling", 指标="工程求值条件需复核", 实测=1)
    for k, v in d.get("拓扑", {}).items():
        if count(v):
            if k == "开口边":
                e.note(开口边=v, 范围="按设计核对开边")
            else:
                e.add("topology", 指标=k, 实测=v)
    if low:
        e.add("sampling", 指标="采样不足", 实测=low)
    if count(d.get("自交对", 0)):
        e.add("self_contact", 指标="自交对", 实测=d["自交对"])
    if candidates:
        e.add("surface" if stable else "sampling", 指标="疑点区", 实测=candidates, 两档一致点=stable)


def cloth(d, e):
    r = d["动态"]
    e.note(
        应变峰值=value(r["应变峰值"]),
        固定峰差mm=value(r["固定峰差mm"]),
        最小包络余隙mm=value(r["最小包络余隙mm"]),
    )
    if r["固定峰差mm"] > 0:
        e.add("escape", 指标="固定峰差mm", 实测=r["固定峰差mm"], 限值=0)
    if r["最小包络余隙mm"] < 0:
        e.add("contact", 指标="最小包络余隙mm", 实测=r["最小包络余隙mm"], 限值=0)
    e.add("cloth_limits", 指标="应变峰值", 实测=r["应变峰值"])


def mechanical(d, e):
    drift = value(d["保护峰差mm"])
    if drift > 0:
        e.add("escape", 指标="保护峰差mm", 实测=drift, 限值=0)
    if "新折角峰度" in d:
        before, after = value(d["原折角峰度"]), value(d["新折角峰度"])
        e.note(原折角峰度=before, 新折角峰度=after)
        if after > before:
            e.add("hinge", 指标="新折角峰度", 实测=after, 修前=before)
    elif "全段最长主伸缩" in d:
        a, b = d["全段最长主伸缩"]
        e.note(原最长主伸缩=value(a), 当前最长主伸缩=value(b))
        if count(d["截面缺测数"]):
            e.add("coverage", 指标="截面缺测数", 实测=d["截面缺测数"])
        if b > a:
            e.add("strain", 指标="主伸长增加", 实测=b, 修前=a)
    else:
        if not d["首尾一致"]:
            e.add("restore", 指标="首尾一致", 实测=False)
        for key, part in d["分项"].items():
            if count(part["缺测"]):
                e.add("coverage", 指标="缺测", 实测=part["缺测"], 分组=key)
            e.note(分组=key, 缺测=part["缺测"], 局部压缩=part.get("局部压缩"))
    flipped = count(d.get("相对翻面数", d.get("相对翻面总数", 0)))
    if flipped:
        e.add("topology", 指标="相对翻面数", 实测=flipped)


def capture(d, e):
    err = value(d["复原最大误差"])
    e.add(
        "restore" if err > 0.0005 else "read_control",
        指标="复原误差mm",
        实测=err,
        限值=0.0005,
        目标点数=count(d["目标点数"]),
        姿势数=count(d["姿势数"]),
    )


def weights(d, e):
    limit = value(d["容差mm"])
    which = d.get("推荐")
    check(d["方案"] and (not which or which in d["方案"]), "方案为空或选中项不存在")
    for name, r in d["方案"].items():
        v = r.get("留出峰差mm")
        e.note(分组=name, 留出峰差mm=v, 容差mm=limit, 选用=name == which)
        if name != which:
            continue
        if r.get("复验", {}).get("回位") is False:
            e.add("restore", 指标="复验回位", 分组=name, 实测=False)
        if v is None or value(v) > limit or r["未过"]:
            e.add("layers", 指标="方案复验", 分组=name, 实测=v, 限值=limit)
    if not which:
        e.add("layers", 指标="无可用方案", 实测=len(d["方案"]))


def chord(d, e):
    before = d["原面"]
    trial = d.get("试补", before)
    for row in [before] if trial is before else [before, trial]:
        insufficient = count(row["缺测"]) + count(row["参照不足"])
        if insufficient:
            e.add("sampling", 指标="读数或参照不足", 实测=insufficient)
    new = len(d.get("补偿", {}).get("新增异常读数序号", []))
    if new:
        e.add("regression", 指标="试补新增异常数", 实测=new)
    for key in ("持续偏凸", "持续偏凹"):
        e.note(指标=key, 修前=count(before[key]), 实测=count(trial[key]))
        if trial[key]:
            e.add("review_fit", 指标=key, 实测=trial[key])


def fair(d, e):
    check(len(d["原面"]) == len(d["试形"]) == len(d["指标"]) == 2, "试形指标不完整")
    for i, (a, b) in enumerate(zip(d["原面"], d["试形"])):
        e.note(指标=d["指标"][i], 修前=value(a), 实测=value(b))
        if b > a + 1.0e-8:
            e.add("regression", 指标=d["指标"][i], 修前=a, 实测=b)


def loft(d, e):
    parts = d["部件"]
    check(type(parts) is dict and parts and type(d["回位"]) is bool, "缺少放样求值结果")
    if not d["回位"] or d.get("需要恢复"):
        e.add("restore", 指标="放样复原", 实测=False)
    for name, row in parts.items():
        check(count(row["求值点"]) and count(row["三角面"]), "放样未求值")
        edges = count(row["求值边界边数"])
        hits = count(row["自交对"])
        holes = count(row["原开口数"])
        e.note(分组=name, 原开口数=holes, 求值边界边数=edges, 自交对=hits)
        if hits:
            e.add("self_contact", 指标="自交对", 分组=name, 实测=hits)
        if edges:
            e.add("loft_edge", 指标="边界边数", 分组=name, 实测=edges, 原开口数=holes)
    pairs = d["部件间"]
    check(type(pairs) is list and type(d["提示"]) is list, "放样摘要无效")
    remaining = len(d["提示"])
    for pair in pairs:
        hits = count(pair["交叉对"])
        if "intersection_rule" in pair:
            from loft_intersections import pair_status, rule_key
            rule = pair["intersection_rule"]
            key = rule_key(rule, parts)
            check(key == frozenset(pair["部件"]) and len(pair["部件"]) == 2,
                  "部件交叉声明与实测对象不符")
            status = pair_status(rule, hits)
            check(status == pair.get("intersection_status"), "部件交叉声明与实测读数不符")
            if status != "exceeded":
                e.note(分组=pair["部件"], 交叉对=hits, intersection_rule=rule, intersection_status=status)
                continue
        if hits:
            e.add("contact", 指标="部件交叉对", 分组=pair["部件"], 实测=hits)
            remaining -= 1
    if remaining > 0:
        e.add("loft_edge", 指标="另有提示", 实测=remaining)


def rank(d, e, sample):
    """Ranks are proposals. Only a consistent independent readback is a checked candidate."""
    for task in selected(d["任务"], "名称", sample):
        goal = task.get("法线目标")
        if goal is not None:
            check(value(goal["原样上限度"]) >= 0 and 0 < value(goal["最小降幅"]) < 1
                  and value(goal["邻圈余量度"]) >= 0, "排序目标无效")
        for site in many(task["中心"]):
            where = dict(分组=task["名称"], 点号=count(site["中心点"]))
            choices, queue = site["候选"], site["复验顺序"]
            native = site.get("回装", [])
            check(all(type(x) is list for x in (choices, queue, native)), "候选记录无效")
            if not choices:
                check(not native and not queue and "复验通过" not in site, "边界点不可有选中项")
                e.add("topology", 指标="无有效中心邻域", **where)
                continue
            base = choices[0]["核心与邻圈度"]
            check(len(base) == 3 and all(value(v) >= 0 for v in base), "缺少原面法线读数")
            check([c["编号"] for c in choices] == list(range(len(choices))) and
                  len(set(queue)) == len(queue) and all(0 < count(j) < len(choices)
                  and not choices[j]["拦截"] and choices[j]["有效"] is True for j in queue),
                  "排序队列与候选不符")
            check([r["编号"] for r in native] == queue[:len(native)], "回装次序异常")
            winner = site.get("复验通过")
            e.note(**where, 原面度=base[0], 初筛数=len(queue), 回装数=len(native), 复验编号=winner)
            for r in native:
                if r.get("撤回一致") is not True:
                    e.add("restore", 指标="试修归零", **where)
            if winner is not None:
                check(count(winner) and native and native[-1]["编号"] == winner and
                      all(r["拦截"] for r in native[:-1]) and not native[-1]["拦截"] and
                      site.get("实测摘要"), "回装与选中项不一致")
                last = native[-1]
                if count(last["新增自交"]):
                    e.add("self_contact", 指标="新增自交", **where)
                if value(last["区外峰值mm"]) > 1e-5:
                    e.add("escape", 指标="区外峰值mm", 实测=last["区外峰值mm"], **where)
                if goal is not None:
                    measured = last["核心与邻圈度"]
                    check(len(measured) == 3 and all(value(v) >= 0 for v in measured), "缺少回装法线")
                    if (base[0] <= goal["原样上限度"] or measured[0] > base[0]*(1-goal["最小降幅"])
                            or any(measured[j] > base[j]+goal["邻圈余量度"] for j in (1,2))):
                        e.add("regression", 指标="实测未达到法线目标", **where)
            elif native:
                check(len(native) == len(queue) and all(r["拦截"] for r in native), "缺少选中项或回装记录")
                for r in native:
                    if count(r["新增自交"]):
                        e.add("self_contact", 指标="新增自交", **where)
                    if value(r["区外峰值mm"]) > 1e-5:
                        e.add("escape", 指标="区外峰值mm", 实测=r["区外峰值mm"], **where)
                e.add("rank_reject", 指标="全数回装被拦截", **where)
            elif goal is not None and base[0] > goal["原样上限度"]:
                e.add("rank_check" if queue else "rank_reject", 指标="原面度", 实测=base[0], **where)
            if goal is None:
                e.add("rank_target", 指标="缺少法线目标", **where)


# Exact schema signatures, not substring matches on the user's text. Reject ambiguity.
READERS = [
    ("delivery", {"cold_open", "issues"}, delivery),
    ("loft", {"部件", "部件间", "提示", "回位", "装饰对象"}, loft),
    ("rank", {"配方摘要", "预筛", "任务", "统计"}, rank),
    ("protect-capture", {"复原最大误差", "目标点数", "姿势数"}, capture),
    ("weights", {"方案", "调权档", "容差mm", "保护点数"}, weights),
    ("chord", {"原面", "参照组", "最少组", "视向"}, chord),
    ("surface", {"指标", "试形", "原面", "系数", "采样点"}, fair),
    ("outline", {"外形", "范围"}, outline),
    ("outline", {"机位", "范围"}, outline),
    ("protect", {"有响应姿势", "拦截姿势", "有提示姿势"}, protect),
    ("sections", {"交点数", "缺测站数", "多层站数"}, sections),
    ("sections", {"来源", "逐姿", "设置", "配方摘要"}, sections),
    ("contact", {"统计", "校验", "来源"}, contact),
    ("balance", {"stats", "stencil_s", "gravity"}, balance),
    ("overlap", {"运动方式", "样本", "限值"}, overlap),
    ("relay", {"all", "holdout", "state", "training", "mode"}, coupled),
    ("preview", {"区域", "装配摘要", "工具摘要", "统计"}, preview),
    ("diagnose", {"覆盖", "两档一致点数", "版本"}, surface),
    ("cloth", {"动态", "裁片", "固定点数"}, cloth),
    ("hinge", {"保护峰差mm", "原折角峰度", "新折角峰度"}, mechanical),
    ("joint", {"保护峰差mm", "全段最长主伸缩", "截面缺测数"}, mechanical),
    ("flex", {"保护峰差mm", "逐帧量测", "分项", "首尾一致"}, mechanical),
]


def ingest(doc, ev, sample=None):
    matched = [(kind, fn) for kind, required, fn in READERS if required <= doc.keys()]
    check("错误" not in doc and len(matched) == 1, "报告未识别或格式冲突，查 plan --schema")
    kind, fn = matched[0]
    if fn in (overlap, preview, rank):
        fn(doc, ev, sample)
    else:
        check(sample is None, "样本选择仅适用于 overlap、preview --fit 和 preview --rank 报告")
        fn(doc, ev)
    return kind
