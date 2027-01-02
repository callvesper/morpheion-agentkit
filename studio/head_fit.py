"""Fit explicit section measurements on the native blank, in millimetres.

The search owns no mesh template. Its state is a small vector of changes to
the existing generator, a secant matrix, and the last accepted function mesh.
A trial never becomes a published model until the ordinary head checks run.
"""
from pathlib import Path
import math
import os
import tempfile

from file_lock import check_path
from morpheion_core.core import check
from morpheion_core import json_io

# Measurement -> initial local derivative and controls in order of use. Width
# offsets act on both sides. The two vertical pairs share an absolute datum.
AXES = {
    "crown_z": (1., "model_crown", "forehead_height"),
    "chin_z": (-1., "face_height_scale", "lower_face_height", "chin_length_offset"),
    "face_width": (2., "cheek_offset"),
    "jaw_width": (2., "jaw_offset"),
    "chin_width": (1.6, "chin_width_offset"),
    "skull_width": (.83, "skull_width"),
    "skull_depth": (1., "head_depth"),
    "neck_width": (2., "neck_width_offset"),
}
FLAGS = {"--fit", "--fit-view", "--fit-tolerance", "--fit-steps"}


def help_fields():
    return dict(fit_targets=list(AXES), fit_usage=(
        '用 --fit-view first.html 量裸坯。--fit 文件或 {"chin_z":65,"jaw_width":106} 设毫米目标。'
        '高度是绝对 Z，宽深为全幅。--fit-tolerance 默认 0.25 mm，--fit-steps 默认 6。'
        '仅调整目标关联的未手动指定项，误差未达标不提交。详见 head_blank.md。'))


def parse(flags, take):
    if not FLAGS.intersection(flags):
        return None
    from cpp_cli import parameters

    arg = take("--fit", None, str)
    path = take("--fit-view", None, str)
    check(arg is not None or path is not None, "请先给 --fit 或 --fit-view")
    check(arg is not None or not {"--fit-tolerance","--fit-steps"}.intersection(flags),
          "--fit-tolerance 和 --fit-steps 需同时给 --fit 目标")
    tol = take("--fit-tolerance", .25, float)
    steps = take("--fit-steps", 6, int)
    check(math.isfinite(tol) and tol > 0 and 1 <= steps <= 12, "拟合容差需为正数，步数为 1–12")
    targets = {}
    if arg is not None:
        check(len(arg) <= 65536, "拟合目标请给小型 JSON 对象")
        targets = parameters(arg)
        check(isinstance(targets, dict) and 0 < len(targets), "--fit 需要非空尺寸对象")
        invalid = targets.keys()-AXES.keys()
        check(not invalid, "--fit 未知标尺 " + ", ".join(sorted(invalid)) + "。可用 " + ", ".join(AXES))
        for name, value in targets.items():
            check(type(value) in (float,int) and abs(value) <= 1e5 and (name.endswith("_z") or value>0),
                  "--fit " + name + " 需要有限毫米数，宽度与深度须为正")
    if path is not None:
        path = Path(path).absolute()
        for part in (*path.parents, path):
            check_path(part)
        check(path.suffix.lower()==".html" and path.parent.is_dir() and not path.exists(),
              "--fit-view 需要现有目录下的新 .html 文件")
    check(not {"--定尺寸","--试参"}.intersection(flags), "--fit 不与 --size、--try-params 混用")
    return targets, tol, steps, path


def _write(path, html):
    """Exclusive publication; never replace another edit or a symlink."""
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp)/"sections.html"
        stage.write_text(html,encoding="utf-8")
        os.link(stage,path)


def _controls(keys, table, fixed):
    import numpy as np

    free = []
    for name in keys:
        fields = [json_io.FIELDS.get(k,k) for k in AXES[name][1:]]
        free.append([k for k in fields if k not in fixed])
    # Express scale in mm at the chart reference station. Prefer distributing
    # a height change over the face to bunching all of it below the mouth.
    bounds = {k:row[:] for k,row in table.items()}
    heights = bounds["face_height_scale"]
    for idx, scale in enumerate(heights):
        heights[idx] = 102*(scale-1)+60*max(0.,.9-scale)
    lo, hi = [np.array([sum(bounds[k][i]-bounds[k][0] for k in group) for group in free],
                       dtype=float) for i in (2,3)]
    if "chin_z" in keys:
        # Use the native chart bounds on total and local displacement.
        i = keys.index("chin_z")
        local = sum(table[k][0] for k in ("midface_height","lower_face_height","颏长"))
        full = local+heights[0]
        scale_lo, scale_hi = (0.,0.) if "face_height_scale" in fixed else (heights[2]-heights[0],heights[3]-heights[0])
        lo[i] = max(lo[i],scale_lo-15-local,-28-full)
        hi[i] = min(hi[i],scale_hi+15-local,15-full)

    def overrides(vector):
        changes = {}
        for amount, group in zip(vector,free):
            for key in group:
                start, _, lower, upper = bounds[key]
                value = max(lower,min(upper,start+float(amount)))
                if value != start:
                    if key == "face_height_scale":
                        scale = (value+48)/42 if value < -10.2 else 1+value/102
                        changes[key] = min(table[key][3],max(table[key][2],scale))
                    else:
                        changes[key] = value
                amount -= value-start
        return changes
    return overrides, lo, hi, [name for name,group in zip(keys,free) if not group]


def _redistribute(params, fixed, dz):
    """Move an existing local squeeze into the full-height field, keeping the tip.

    Apply only to a free local height with a free global scale. Parameter
    limits and all measured targets still apply to this second shape.
    """
    if {"lower_face_height","face_height_scale"} & fixed or not params["lower_face_height"]:
        return None
    scale = params["face_height_scale"]
    lever = 104. if params["head_basis"] else 108.
    # Follow the reference tip on each chart, including the short-face pivot.
    offset = lever*(scale-1)+60*max(0.,.9-scale)+params["lower_face_height"]+dz
    scale = 1+offset/lever if offset >= -.1*lever else 1+(offset+6)/(lever-60)
    local = params["midface_height"]+params["颏长"]
    total = 102*(scale-1)+60*max(0.,.9-scale)+local
    if .68 <= scale <= 1.1 and abs(local)<=15 and -28 <= total <=15:
        return dict(face_height_scale=scale,lower_face_height=0.)
    return None


def confirm(result, points, triangles):
    """Repeat target measurements after a real Blender evaluation of the blank."""
    from head_sections import measure
    readings = measure(points, triangles)
    errors = {k:readings[k]-v for k,v in result["target_mm"].items()}
    misses = [k for k,v in errors.items() if abs(v)>result["容差mm"]]
    result.update(evaluated_mm=readings,evaluated_error_mm=errors,evaluated_misses=misses)
    if misses:
        result.update(matched=False,accepted=False)
    return misses


def solve(build, fixed, request, verbose=False):
    """Bounded secant updates. Evaluate each candidate on the real generator.

    Sample topology is shared within a fit. Shapes are always re-evaluated at
    the requested density, never deformed from the last trial's vertices.
    """
    import numpy as np
    from head_sections import measure, segments
    from head_surface import inspect_blank
    from morpheion_core.atelier import samples
    from morpheion_core.function_mesh import unpack

    targets, tol, steps, view = request
    keys = [k for k in AXES if k in targets]
    goal = np.array([targets[k] for k in keys])
    initial = build({})
    raw, info, table = initial
    spec, mesh, notes = next(samples(raw))
    before, tri = mesh["v"], mesh["f"]
    before_mm = measure(before,tri)
    knobs, lo, hi, pinned = _controls(keys,table,fixed)
    chart = spec["形体"]["函数面"]
    direction = np.diag([AXES[k][0] for k in keys])
    accepted, points, mm = initial, before, before_mm
    x = np.zeros(len(keys))
    errors = np.array([mm[k] for k in keys])-goal
    trace = []
    seen = {x.tobytes()}
    budget = 1.
    time = info["求值秒"]
    for _ in range(steps):
        if not keys or max(abs(errors)) <= tol:
            break
        # At a bound, solve again with the blocked amount held fixed.
        proposed = x.copy()
        active = np.flatnonzero(lo < hi)
        while len(active):
            rhs = errors+direction@(proposed-x)
            sub = direction[:,active]
            move = np.linalg.solve(sub.T@sub+np.eye(len(active))*.001, -sub.T@rhs)
            free = proposed[active]+move
            proposed[active] = np.clip(free,lo[active],hi[active])
            hit = proposed[active] != free
            if not hit.any():
                break
            active = active[~hit]
        trial = x + budget*(proposed-x)
        if np.linalg.norm(trial-x)<1e-7 or trial.tobytes() in seen:
            break
        seen.add(trial.tobytes())
        candidate = build(knobs(trial))
        temp = candidate[0]["部件"][0]["形体"]["函数面"]
        time += candidate[1]["求值秒"]
        check(all(temp[k]==chart[k] for k in ("格数","类型","封口","源摘要","点数")), "拟合中头坯采样已改变")
        vertices = unpack(temp)[1]
        readings = measure(vertices,tri)
        residual = np.array([readings[k] for k in keys])-goal
        delta = trial-x
        # One real generation updates the coupled response of every requested
        # section. No extra mesh builds per parameter for numerical derivatives.
        direction += np.outer(residual-errors-direction@delta,delta)/(delta@delta)
        better = max(abs(residual)) <= tol or residual@residual < errors@errors
        trace.append(dict(accepted=bool(better),peak_mm=round(float(max(abs(residual))),6)))
        if better:
            accepted, points, mm = candidate, vertices, readings
            x, errors = trial, residual
            budget = 1.
        else:
            budget *= .5

    # Never grade a tentative array alone. Rebuild the candidate at the
    # normal boundary including orientation, face validity and fit readings.
    if accepted is not initial:
        spec, mesh, notes = next(samples(accepted[0]))
        check(np.array_equal(mesh["v"],points) and np.array_equal(mesh["f"],tri),
              "实际网格点序或三角面与试算不符")
    failures = [k for k in keys if abs(mm[k]-targets[k])>tol]
    review = inspect_blank(points,tri,accepted[1]["参数"]) if keys else None
    issues = review["failed"] if review else []
    changes = knobs(x)
    # A clipped or pinched jaw can match the requested height yet fail
    # continuity. Try the alternate distribution once, within the same budget.
    alternate = None
    if issues and not failures and "chin_z" in targets and len(trace)<steps:
        alternate = _redistribute(accepted[1]["参数"], fixed, mm["chin_z"]-targets["chin_z"])
    if alternate:
        candidate = build({**changes, **alternate})
        time += candidate[1]["求值秒"]
        _, extra, warnings = next(samples(candidate[0]))
        check(np.array_equal(extra["f"],tri), "重新分配脸长后点序发生改变")
        trial_mm = measure(extra["v"],tri)
        peak = max(abs(trial_mm[k]-targets[k]) for k in keys)
        trial_check = inspect_blank(extra["v"],tri,candidate[1]["参数"])
        good = peak<=tol and not (trial_check["failed"] or warnings["提示"])
        trace.append(dict(accepted=good,peak_mm=round(peak,6),previous_failures=issues))
        if good:
            accepted, points, mm, issues, notes = candidate, extra["v"], trial_mm, [], warnings
            changes.update(alternate)
    result = dict(
        scope="head-blank", target_mm=targets, 容差mm=tol, before_mm=before_mm,
        measured_mm=mm, error_mm={k:mm[k]-targets[k] for k in keys}, outside_tolerance=failures,
        generator_calls=1+len(trace), 求值秒=round(time,4), surface_checked=bool(keys),
        changed_parameters=changes, fixed_targets=pinned, surface_failures=issues,
        matched=not failures, accepted=not (failures or issues or notes["提示"]),
    )
    if alternate:
        result["redistribution"] = trace[-1]
    if verbose:
        result.update(steps=trace)
    if view is not None:
        from head_fit_view import render
        _write(view,render(before,points,tri,segments(before,tri),segments(points,tri),targets,tol))
        result["view_file"] = str(view)
    if not result["accepted"]:
        reason = "目标超差，检查标尺和手动固定的参数" if failures else "头坯曲面检查未过，请复核尺寸目标"
        return None, dict(head_fit=result, head_blank=review, 保留原件=True, recovery=reason,
                          error_code="HEAD_FIT_RESIDUAL" if failures else "HEAD_FIT_SURFACE", 提示=notes["提示"])
    return accepted, dict(head_fit=result)
