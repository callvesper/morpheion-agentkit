"""Signed spans and chord heights. Reject an invalid baseline, missing probes or regressions."""

from collections import Counter

import numpy as np

from figure_io import keys, number
from morpheion_agentkit.core import check
from morpheion_agentkit.local_guard import indices


def station(item, n):
    keys(item, "点号 方向 范围mm")
    ids = item["点号"]
    check(
        type(ids) is list and len(ids) in (2, 3) and all(type(i) is int for i in ids),
        "需要两点有向宽度或三点中弦高",
    )
    indices(ids, n)
    axis = item["方向"]
    check(type(axis) is list and len(axis) == 3 and all(map(number, axis)), "测站方向无效")
    length = np.linalg.norm(axis)
    check(1e-10 < length < 1e10, "测站方向退化")
    span = item["范围mm"]
    check(
        type(span) is list and len(span) == 2 and all(map(number, span)) and span[1] >= span[0],
        "测站范围无效",
    )
    return ids, np.asarray(axis) / length, span


def measure(p, spec):
    ids, direction, (lo, hi) = spec
    a = p[ids]
    diff = a[0] - a[1] if len(ids) == 2 else a[1] - (a[0] + a[2]) / 2
    v = float(diff @ direction)
    return {"读数mm": v, "超差mm": max(0.0, lo - v, v - hi)}


def gauges(step, guard):
    keys(step, "时刻 姿态 测站 反例")
    groups = {}
    for field in ("测站", "反例"):
        arr = step[field]
        check(type(arr) is list and arr, "每姿需结构测站和独立反例")
        groups[field] = [station(x, guard.n) for x in arr]
        for ids, _, _ in groups[field]:
            check(np.isin(ids, guard.target).any(), "测站必须涉及目标区")
    # Reversing the chord or axis does not produce an independent counterexample.
    seen = set()
    for group in groups.values():
        for ids, direction, _ in group:
            key = (
                min(tuple(ids), tuple(ids[::-1])),
                tuple(np.outer(direction, direction).round(10).ravel()),
            )
            check(key not in seen, "重复测站不能作为独立反例")
            seen.add(key)
    return groups


def readings(p, specs):
    return {field: [measure(p, s) for s in group] for field, group in specs.items()}


def judge(g, a, b, specs, limit):
    report = g.evaluate(a, b)
    reasons = {x["检查"] for x in report["拦截"] + report["提示"]}
    measured = readings(b, specs)
    for field, group in measured.items():
        if any(x["超差mm"] > 0 for x in group):
            reasons.add(field)
    peak = report["区域"]["目标"]["位移峰"]["值"]
    if peak > limit:
        reasons.add("限移")
    return dict(**measured, 拦截=sorted(reasons), 最大位移mm=peak, 保护=report)


def select(rows, strengths, minimum):
    """One strength must work at every pose. Never choose the least bad blocked result."""

    def worst(group):
        return max(m["超差mm"] for row in group for m in row["测站"])

    original = worst([row["原件"] for row in rows])
    baseline_ok = all(x["超差mm"] == 0 for row in rows for x in row["原件"]["反例"])
    blocked = Counter()
    eligible = []
    trials = []
    for k, strength in enumerate(strengths):
        at = [r["试修"][k] for r in rows]
        issues = {reason for trial in at for reason in trial["拦截"]}
        peak = max(trial["最大位移mm"] for trial in at)
        residual = worst(at)
        if original - residual < minimum:
            issues.add("改善不足")
        if peak < rows[0]["最小响应"]:
            issues.add("无响应")
        if not baseline_ok:
            issues.add("原件反例超限")
        if not issues:
            eligible.append((residual, peak, strength))
        blocked.update(issues)
        trials.append(
            {"强度": strength, "最大超差mm": residual, "位移峰mm": peak, "拦截": sorted(issues)}
        )
    chosen = min(eligible)[2] if eligible else None
    state = "局部通过" if eligible else "保留原样" if not original and baseline_ok else "拦截"
    return {
        "状态": state,
        "选用": chosen,
        "原超差mm": original,
        "改善mm": original - min(eligible)[0] if eligible else 0.0,
        "方案": trials,
        "原因": dict(blocked),
    }
