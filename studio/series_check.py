"""Replay each retained stroke prefix in the empty Blender worker."""

import numpy as np

from morpheion_core.atelier import component, components, change
from morpheion_core.core import check
from morpheion_core.packet import pose_tickets
from morpheion_core.stroke_check import geometry
from loft_payload import wire
from pose_cli import interpolate, peaks
from region_cli import evaluate
from session_client import study


def brief(row):
    return dict(
        轮廓差mm=row["轮廓差mm"],
        净扫量mm3=row["净扫量mm3"],
        绝对扫量mm3=row["绝对扫量mm3"],
        邻区增角度=row["邻区"]["最大增角度"] if row["邻区"] else None,
        提示=row["提示"],
        **{k: row[k] for k in ("保护偏差mm", "前笔目标偏差mm") if k in row},
    )


def observe(doc, name, stack, quiet, verbose, out, program, rulers, windows, steps):
    history = stack.effective
    pens = [r["pen"] for r in history]
    if program is not None:
        check(history, "动作复查至少保留一笔")
        if steps is not None:
            program = interpolate(doc, program, steps)
        source = dict(基准=wire(doc), 控制=wire(program))
    item = component(doc, name)
    p, f, a = evaluate(dict(部件=[item]), quiet)
    out.update(进程=a["进程"], 已开档=a["已开档"], 回位=a["回位"], 静区峰移mm=0.0, 回装峰差mm=0.0, 逐步回装=[])
    failed = []

    def verify(r, step):
        check(r["进程"] == a["进程"] and not r["已开档"] and r["回位"], "后台变化或未回位")
        if r.get("提示"):
            out["提示"].extend(t for t in r["提示"] if t not in out["提示"])
            issue = dict(步=step, 原因=r["提示"])
            if issue not in failed:
                failed.append(issue)

    verify(a, 0)
    base = stack.base["v"]
    check(base.shape == p.shape and np.linalg.norm(p - base, axis=1).max() < 0.0002, "原部件回装与材料点不符")
    current = base.copy()
    previous = p
    triangles = f
    for step, e in enumerate(history, 1):
        active = pens[:step]
        new = change(doc, name, [("加笔", pen) for pen in active])
        q, t, report = evaluate(new, quiet, part=name)
        verify(report, step)
        prior = current.copy()
        if e.get("replace"):
            # A joint event is stored as an undo delta from the sequential
            # result. Its retained prefix instead starts at the base mesh.
            current = stack.mesh["v"].copy()
            for later in reversed(history[step:]):
                current[later["ids"]] = later["old"]
        else:
            current[e["ids"]] = e["new"]
        check(q.shape == p.shape, "回装改变点数")
        errors = []
        for x, y in ((base, p), (prior, previous)):
            unchanged = np.all(x == current, 1)
            check(np.array_equal(y[unchanged], q[unchanged]), f"第{step}步静区偏移")
            errors.append(float(np.linalg.norm(q - y - (current - x), axis=1).max()))
        err = max(errors)
        check(err <= 0.0002, f"第{step}步位移回装不符")
        if np.array_equal(previous, q):
            failed.append(dict(步=step, 原因=["位移低于求值精度"]))
        out["回装峰差mm"] = max(out["回装峰差mm"], round(err, 9))
        actual = geometry(previous, q, triangles, e["ix"], e["radius"], latest=t)
        row = dict(步=step, 峰差mm=round(err, 9), 复查=actual if verbose else brief(actual))
        out["逐步回装"].append(row)
        previous, triangles = q, t
        if len(components(new)) > 1:
            count = sum(r["交叉对"] for r in report["部件间"])
            out["交叉对"] = max(out.get("交叉对", 0), count)
            row["交叉对"] = count
            if count:
                failed.append(dict(步=step, 原因=["部件交叉"]))
        if program is None:
            continue
        opts = dict(部件=name, 笔=active, 量尺=rulers, 视窗=windows)
        result, meta = study(source, dict(动作试笔=opts), quiet)
        verify({**meta, "回位": result["回位"]}, step)
        check(result["重放笔"] == active, "动作试笔与留笔不符")
        if steps is not None:
            peaks(result, program, steps)
        result["重叠档"] = [r["名称"] for r in result["分档"] if r["试笔"]["重叠点"]]
        if result["未过"]:
            failed.append(dict(步=step, 动作=result["未过"]))
        out["未覆盖"].extend(n for n in result["未覆盖"] if n not in out["未覆盖"])
        if verbose:
            result["选区"] = pose_tickets(result)
            del result["重放笔"]
            row["动作"] = result
        else:
            row["动作"] = {
                k: result[k]
                for k in (
                    "复测档数",
                    "重叠档",
                    "最高折角差度",
                    "保护峰移mm",
                    "静区峰移mm",
                    "笔外峰移mm",
                    "目检",
                    "未过",
                    "扫段",
                )
                if k in result
            }
    check(np.array_equal(current, stack.mesh["v"]), "逐步复查与最终留笔不符")
    if not history and len(components(doc)) > 1:
        group, meta = study(doc, "回装", quiet)
        verify({**group, **meta}, 0)
        out["交叉对"] = sum(r["交叉对"] for r in group["部件间"])
        if out["交叉对"]:
            failed.append(dict(步=0, 原因=["部件交叉"]))
    out["未过"] = failed
    return bool(failed)


def concise(out):
    """Return a small reading list and a verified local copy of all details."""
    from storage import CACHE, atomic, digest, sha
    from morpheion_core import json_io as json

    folder = CACHE / "series"
    check(not CACHE.is_symlink() and not folder.is_symlink(), "拒绝链接目录")
    folder.mkdir(exist_ok=True, parents=True)
    key = digest(out)
    path = folder / (key + ".json")
    check(not path.is_symlink(), "拒绝链接报告")
    if not path.exists():
        atomic(path, out)
    check(path.is_file() and digest(json.loads(path.read_bytes())) == key, "缓存报告校验失败")
    result = {
        k: out[k]
        for k in (
            "部件",
            "留笔",
            "累计峰移mm",
            "联解",
            "回装峰差mm",
            "静区峰移mm",
            "交叉对",
            "提示",
            "未覆盖",
            "未过",
            "配方",
            "起点",
            "进程",
            "已开档",
        )
        if k in out
    }
    result.update(明细=str(path), 文件SHA256=sha(path))
    steps = out.get("逐步回装", [])
    flags = {}
    for index, entry in enumerate(out["复查"], 1):
        issues = list(entry["提示"])
        if steps:
            issues.extend(steps[index - 1]["复查"]["提示"])
            if steps[index - 1].get("动作", {}).get("目检"):
                issues.append("动作增角")
        if issues:
            flags[str(index)] = list(dict.fromkeys(issues))
    result["需目检"] = flags
    states = [s["复查"] for s in steps] if steps else out["复查"]
    if states:
        result.update(
            轮廓差峰值mm=max(r["轮廓差mm"] for r in states),
            单笔绝对扫量峰值mm3=max(r["绝对扫量mm3"] for r in states),
        )
    tests = [(s["步"], s["动作"]) for s in steps if "动作" in s]
    if tests:
        result["累计动作档数"] = sum(x["复测档数"] for _, x in tests)
        result["动作保护峰移mm"] = max(x["保护峰移mm"] for _, x in tests)
        result["动作静区峰移mm"] = max(x["静区峰移mm"] for _, x in tests)
        result["动作笔外峰移mm"] = max(x["笔外峰移mm"] for _, x in tests)
        readings = [
            (i, r["名称"], r["试笔"]["形变"]) for i, x in tests for r in x["分档"] if "形变" in r["试笔"]
        ]
        if readings:
            i, name, peak = max(readings, key=lambda t: t[-1]["折角差度"])
            result["动作折角差峰值"] = dict(步=i, 姿势=name, 度=peak["折角差度"], 峰边=peak["折角峰边"])
    return result
