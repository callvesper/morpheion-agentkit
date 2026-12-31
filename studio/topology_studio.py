"""Paired Blender readback. Use actual posed diagonals on both sides of an edit."""

import numpy as np

from morpheion_agentkit.actuator import install
from morpheion_agentkit.core import check
from morpheion_agentkit.live import Frame, array
from morpheion_agentkit.density import compare_facets
from morpheion_agentkit.pose import plan
from morpheion_agentkit.stencil import Transfer
from loft_payload import restore, wire
from morpheion_agentkit.peak import request, score, build_layer
from loft_studio import evaluate, separate, snapshot
from pose_studio import exercise


def read_normals(a, b, path, details=None, retained=None):
    """Diagnostic only. Point normals need not equal split shading normals."""
    expected = path.apply(a)
    valid = (np.linalg.norm(expected, axis=1) > 1e-6) & (np.linalg.norm(b, axis=1) > 1e-6)
    angles = np.degrees(
        np.arctan2(np.linalg.norm(np.cross(expected, b), axis=1), np.einsum("ij,ij->i", expected, b))
    )
    angles[~valid] = 0
    if details is not None:
        details.update(valid=valid, angles=angles)
    old, new = (
        (angles[: path.n], angles[path.n :])
        if retained is None
        else (angles[retained], angles[~retained])
    )
    return dict(
        法向缺测=int((~valid).sum()),
        法向峰点=int(angles.argmax()),
        旧点法向差度=round(float(old.max()), 6),
        新点法向差度=round(float(new.max(initial=0)), 6),
    )


def sample_clearance(frame, group, name, boxes, trees):
    """Reuse the collision BVHs. Bounded vertex samples are hints only."""
    result = {}
    a = frame.surface(group.parts[name].name)["v"]
    center = sum(boxes[name]) * 0.5

    def probes(points):
        ix = np.linspace(0, len(points) - 1, min(len(points), 96), dtype=int)
        return points[np.unique(np.r_[ix, points.argmin(0), points.argmax(0)])]

    pa = probes(a)
    for other in sorted(set(boxes) - {name}):
        pb = probes(frame.surface(group.parts[other].name)["v"])
        gap = min(
            tree.find_nearest(tuple(point))[3]
            for points, tree in ((pa, trees[other]), (pb, trees[name]))
            for point in points
        )
        result[other] = dict(
            间距mm=round(float(gap), 7),
            相对中心mm=(sum(boxes[other]) * 0.5 - center).round(7).tolist(),
            采样点数=len(pa) + len(pb),
        )
    return result


def confirm(c, payload, name, progress):
    check(
        type(name) is str
        and name
        and type(payload) is dict
        and set(payload) - {"峰值", "留点", "逐段"} == {"原", "新", "原控", "新控", "权重"},
        "拓扑复查需显式给两套网格和相同动作",
    )
    path = Transfer.from_data(restore(payload["权重"]))
    kept = None
    if "留点" in payload:
        from morpheion_agentkit.retention import retained_rows

        rows, kept, pins = retained_rows(restore(payload["留点"]), path)
    options = payload.get("峰值")
    kinds = request(options) if options is not None else ()
    peak_rows = {}
    neutral = {}
    edges = {}
    before = snapshot(c)
    frames = {}
    start = []
    issues = []
    pairs = []
    anchors = ~path.movable()
    baseline = {}
    old_cases = None
    old_names = None
    old_controls = None

    sweep = payload.get("逐段")
    audit = {}
    schedule = None

    def prepare(side, doc, program, group):
        nonlocal old_names, old_cases, old_controls
        check(name in group.parts and not group.parts[name].modifiers, "拓扑复查部件或修改器不符")
        report = evaluate(c, group, distances=False)
        stats = report["部件"][name]
        if report["提示"]:
            issues.append(dict(网格=side, 名称="基准", 原因=report["提示"]))
        if side == "原":
            old_names = set(group.parts)
            old_controls = program is not None
        check(
            set(group.parts) == old_names and old_controls == (program is not None),
            "组合件数量或动作输入不匹配",
        )
        check(stats["求值点"] == (path.n if side == "原" else path.count), "点映射与实际回装不匹配")
        baseline[side] = {
            k: stats[k] for k in ("求值点", "三角面", "UV面角", "UV缝边", "原开口数", "求值边界边数")
        }
        if program is not None:
            check(all(not d["求值边界边数"] for d in report["部件"].values()), "动作需要闭合部件")

        def capture(frame, boxes, trees, row, weights, rotation):
            label = row["名称"]
            surface = frame.surface(group.parts[name].name)
            p, f = surface["v"], surface["f"]
            if kinds and side not in edges:
                edges[side] = surface["e"]
                check(label == "静止", "首档需要静止")
                neutral["原网" if side == "原" else "密网"] = row["求值摘要"].copy()
            normals = array(frame.evaluated(group.parts[name].name).data.vertices, "normal", 3)
            sig = row["求值摘要"].get(name)
            if row.get("自交") or row.get("交叉") or "静区超差" in row or "求值超差" in row:
                issues.append(
                    dict(
                        网格=side,
                        名称=label,
                        原因="动作穿插或求值超差",
                        自交=row["自交"],
                        交叉=row["交叉"],
                        静区峰移mm=row["静区峰移mm"],
                        求值峰差mm=row["求值峰差mm"],
                    )
                )
            if sweep and sweep.get("分段"):
                hints = schedule.contacts.setdefault(label, {})
                for key, sample in sample_clearance(frame, group, name, boxes, trees).items():
                    if key not in hints or sample["间距mm"] < hints[key]["间距mm"]:
                        hints[key] = dict(网格=side, **sample)
            other = {k: v for k, v in row["求值摘要"].items() if k != name}
            if side == "原":
                frames[label] = (p, f, other, normals, sig)
                start.append(label)
            else:
                check(label in frames, "原网没有对应动作档")
                a, t, siblings, n0, prior = frames.pop(label)
                check(siblings == other, "邻件求值发生变化")
                error = np.linalg.norm(path.apply(a) - p, axis=1)
                extra = {}
                if kept is not None:
                    still = np.linalg.norm(p[rows] - a, axis=1)
                    extra.update(保护点求值差mm=float(error[pins].max(initial=0.0)))
                else:
                    still = np.linalg.norm(p[: len(a)][anchors] - a[anchors], axis=1)
                detail = {} if kinds else None
                pairs.append(
                    dict(
                        名称=label,
                        映射峰差mm=float(error.max()),
                        映射峰点=int(error.argmax()),
                        原网指纹=prior,
                        新网指纹=sig,
                        **read_normals(n0, normals, path, detail, kept),
                        **extra,
                        保留点峰差mm=float(still.max(initial=0)),
                        **compare_facets(a, t, p, f),
                    )
                )

                if kinds and options["档位"] in (None, label):
                    item = pairs[-1]
                    for kind in kinds:
                        if kind in peak_rows:
                            last = peak_rows[kind]["row"]
                            a0, b0 = score(last, kind), score(item, kind)
                            if a0 > b0 or (
                                a0 == b0
                                and (
                                    schedule is None
                                    or schedule.index[last["名称"]] <= schedule.index[label]
                                )
                            ):
                                continue
                        peak_rows[kind] = dict(
                            row=item,
                            neighbors=other,
                            old=(a, t),
                            new=(p, f),
                            weights=weights,
                            rotation=rotation,
                            error=error,
                            **detail,
                        )

        if program is None:
            import hashlib

            frame = Frame(c)
            other = {}
            for key, obj in group.parts.items():
                mesh = frame.surface(obj.name)
                h = hashlib.sha256(np.ascontiguousarray(mesh["v"]))
                h.update(np.ascontiguousarray(mesh["f"]))
                other[key] = h.hexdigest()
            capture(frame, None, None, dict(名称="静止", 求值摘要=other), {}, {})
        else:
            settings = plan(doc, program)
            if kinds and options["档位"] is not None:
                chosen = options["档位"]
                check(any(title == chosen for title, _, _ in settings[2]), "找不到指定动作档位")
                settings = (
                    *settings[:2],
                    [case for case in settings[2] if case[0] in ("静止", chosen)],
                )
            if side == "原":
                old_cases = settings[2]
            check(old_cases == settings[2], "迁移动作档位或权重不一致")
            original = {
                k: array(o.data.vertices, "co", 3).astype(float) * group.unit
                for k, o in group.parts.items()
            }
            install(group, program, *settings[:2])

            def collect(cases, rest=None):
                progress("迁移动作", len(cases), "档")
                exercise(
                    c,
                    group.scene,
                    doc,
                    program,
                    original,
                    (*settings[:2], cases),
                    observe=capture,
                    rest=rest,
                )

            if sweep is None:
                collect(old_cases)
            return collect

    try:
        if sweep is None:
            for side in ("原", "新"):
                doc = restore(payload[side])
                program = restore(payload[side + "控"])
                progress("拓扑复查", side + "网格")
                with separate(c, doc) as group:
                    prepare(side, doc, program, group)
        else:
            # Both disposable scenes live only for the duration of this request.
            # Keep one measured rest per side; never infer rest from an intermediate pose.
            from contextlib import ExitStack
            from morpheion_agentkit.pursuit import Schedule, sample_grid
            from morpheion_agentkit.density import failures_at
            from morpheion_agentkit.routes import number

            check(
                type(sweep) is dict
                and set(sweep) - {"分段"} == {"每段步数", "固定", "加测上限", "形差上限", "法向上限"}
                and type(sweep.get("分段", False)) is bool
                and kinds
                and options["档位"] is None
                and kept is None,
                "逐段参数不符",
            )
            for key, limit in (("形差上限", 80), ("法向上限", 180)):
                if sweep[key] is not None:
                    number(sweep[key], 0, limit, key)
            with ExitStack() as stack:
                targets = []
                for side in ("原", "新"):
                    doc = restore(payload[side])
                    program = restore(payload[side + "控"])
                    check(program is not None, "追峰需要动作")
                    progress("逐段复查", side + "网格")
                    group = stack.enter_context(separate(c, doc, transient=True))
                    targets.append((group.scene, prepare(side, doc, program, group), {}))
                steps = sweep["每段步数"]
                from morpheion_agentkit.segmented import Segmented

                planner = Segmented if sweep.get("分段") else Schedule
                schedule = planner(sample_grid(old_cases, steps), steps)

                def measure(batch):
                    offset = len(pairs)
                    cases = []
                    for i in batch:
                        pose = schedule.grid[i]
                        cases.append(
                            (pose["名称"], pose["形态"], pose["旋转度"]) if pose else old_cases[0]
                        )
                    for scene, collect, rest in targets:
                        view = scene.view_layers[0]
                        with c.temp_override(scene=scene, view_layer=view):
                            check(
                                c.evaluated_depsgraph_get().scene_eval.original == scene,
                                "逐段求值场景不符",
                            )
                            collect(cases, rest)
                    check(not frames, "逐段两侧读数不完整")
                    current = pairs[offset:]
                    failed = {r["名称"] for r in issues}
                    failed.update(
                        r["名称"] for r in current if failures_at(r, sweep["形差上限"], sweep["法向上限"])
                    )
                    return current, failed

                audit["逐段实测"] = schedule.walk(measure, sweep["加测上限"], sweep["固定"])
                if sweep.get("分段"):
                    audit["逐档间距"] = schedule.contacts
    finally:
        check(snapshot(c) == before, "拓扑复查未回位")
    check(not frames and start == [x["名称"] for x in pairs] and pairs, "动作对照不完整")
    if sweep is not None:
        pairs.sort(key=lambda r: schedule.index[r["名称"]])
    plots = {}
    for kind in kinds:
        check(kind in peak_rows, "当前试件没有指定档位")
        item = build_layer(peak_rows[kind], edges, path, kind, options["半径"])
        item.update(静止指纹=neutral, 邻件指纹=peak_rows[kind]["neighbors"])
        plots[kind] = wire(item)
    return dict(
        回位=True,
        基准=baseline,
        **audit,
        **(dict(保护点求值差mm=max(r["保护点求值差mm"] for r in pairs)) if kept is not None else {}),
        **({"峰图": plots} if plots else {}),
        分档=pairs,
        复测档数=len(pairs),
        未过=issues,
        **{
            k: max(r[k] for r in pairs)
            for k in (
                "映射峰差mm",
                "保留点峰差mm",
                "双向峰差mm",
                "旧点法向差度",
                "新点法向差度",
                "法向缺测",
            )
        },
    )
