"""Portable region reports and edits. No model writes, no implicit C++ execution."""

import base64
import json
import re
import shlex
from pathlib import Path

import numpy as np

from morpheion_agentkit.core import check
from storage import sha
from loft_payload import publish, read
from storage import atomic, digest
from region_scan import contrast, observe, retest, scan
from session_client import CACHE, study
from morpheion_agentkit.atelier import change, component

from morpheion_agentkit.loft import build

D = Path(__file__).resolve().parent
INDEX = CACHE / "regions"


def revision():
    return digest(
        [
            sha(D / f)
            for f in (
                "region_scan.py",
                "morpheion_agentkit/inspect_surface.py",
                "morpheion_agentkit/surface_brush.py",
                "region_cli.py",
                "morpheion_agentkit/region.py",
                "morpheion_agentkit/counterpart.py",
                "morpheion_agentkit/function_mesh.py",
                "morpheion_agentkit/loft.py",
                "morpheion_agentkit/atelier.py",
                "morpheion_agentkit/forms.py",
                "morpheion_agentkit/surface.py",
                "morpheion_agentkit/core.py",
                "morpheion_agentkit/curvature.py",
                "morpheion_agentkit/sculpt.py",
                "morpheion_agentkit/relief_field.py",
                "morpheion_agentkit/patch_distance.py",
                "morpheion_agentkit/brush_walk.py",
                "morpheion_agentkit/adaptive.py",
                "morpheion_agentkit/strain.py",
                "morpheion_agentkit/finish.py",
                "morpheion_agentkit/jet.py",
                "morpheion_agentkit/joint.py",
                "morpheion_agentkit/landform.py",
                "morpheion_agentkit/micro.py",
                "morpheion_agentkit/series.py",
                "morpheion_agentkit/stroke_check.py",
                "morpheion_agentkit/profile_stroke.py",
                "morpheion_agentkit/pin_field.py",
                "morpheion_agentkit/auricle.py",
                "morpheion_agentkit/projection.py",
                "morpheion_agentkit/continuity.py",
                "morpheion_agentkit/footforms.py",
            )
        ]
    )


def evaluate(raw, quiet=False, *, part=None, outline=False):
    """Receive Blender coordinates and actual triangle split, addressed by material ID."""
    name = component(raw,part)["名称"]
    check(not outline or part is None, "普通轮廓求值仅支持单件")
    mode = "轮廓求值" if outline else "区域求值"
    report,info=study(raw,mode if part is None else dict(连雕求值=part),quiet)
    data = report.pop("材料求值")
    scale = report.pop("原生单位mm", None)
    types = ("<f4", "<u4") if scale is not None else ("<f8", "<u2")
    p, tri = [
        np.frombuffer(base64.b64decode(a, validate=True), dtype=t).reshape(-1, 3).astype(out)
        for a, t, out in zip(data, types, (float, int))
    ]
    if scale is not None:
        p *= scale
        if outline:
            report["原生单位mm"] = scale
    check(
        len(p) == report["部件"][name]["求值点"] and tri.max() < len(p),
        "求值点数或三角面越界",
    )
    return p, tri, dict(**info, **report)


def record(raw, name, zones, index):
    recipe = publish(raw)
    doc = dict(算法=revision(), 配方=recipe.stem, 部件=name, 保护区=zones, 索引=index)
    key = "R" + digest(doc)[:20]
    check(not INDEX.is_symlink(), "拒绝索引目录链接")
    INDEX.mkdir(exist_ok=True, parents=True)
    atomic(INDEX / (key + ".json"), doc)
    return key


def recall(key):
    check(type(key) is str and re.fullmatch("R[0-9a-f]{20}", key), "无效区域复查码，请重新扫描")
    path = INDEX / (key + ".json")
    check(
        not INDEX.is_symlink() and not path.is_symlink() and path.is_file(), "找不到区域索引，请重新扫描"
    )
    doc = json.loads(path.read_bytes())
    check(
        key == "R" + digest(doc)[:20] and doc["算法"] == revision(),
        "区域记录已变或算法已更新，请重新扫描",
    )
    return read(doc["配方"]), doc["部件"], doc["保护区"], doc["索引"]


def independent(raw):
    """Follow only content addresses verified by the station, never a path in a report."""
    check(type(raw) is dict and "求值头模" not in raw, "只接收独立试样配方或座舱结果")
    if "雕刻码" in raw:
        from sculpt_cli import recall as sculpt_recall

        return sculpt_recall(raw["雕刻码"])[0]
    if "复测码" in raw or "复查码" in raw:
        return recall(raw.get("复测码", raw.get("复查码")))[0]
    if "函数生成" in raw:
        meta = raw["函数生成"]
        check(type(meta) is dict and type(meta.get("配方文件")) is str, "函数结果缺少配方")
        return read(Path(meta["配方文件"]).stem)
    check("部件" in raw or "函数面" in raw, "未取得试样配方，请检查上一步结果")
    return raw


def local_pen(hit, zones):
    return dict(
        定位={"UV": hit["UV"]}, 半轴=hit["建议半轴mm"], 方向=hit["横轴度"], 区域重建="邻域", 保护区=zones
    )


def chart(mesh, points=None):
    """Expose original material indices away from the replaced scalp patches."""
    skin = mesh.get("底面", mesh)
    if "保留点" not in mesh:
        return skin if points is None else dict(skin, v=points)
    if points is None:
        points = mesh["v"]
    used = mesh["保留点"]
    p = skin["v"].copy()
    p[used] = points[: len(used)]
    return dict(skin, v=p)


def exclude_roots(mesh, zones):
    """Exclude both excisions plus four rings for the single-stride stencil.

    Longer chords already check all sampled vertices against the exclusion mask.
    """
    if "保留点" not in mesh:
        return zones
    u, v = mesh["底面"]["函数网格"]["格数"]
    result = list(zones)
    for ear in mesh["函数网格"]["耳廓"]:
        idx = mesh["保留点"][ear["根环"]]
        y, x = np.divmod(idx, u)
        result.append(
            [
                "耳根接区" + str(ear["侧"]),
                float((x.max() + x.min()) / (2 * u)),
                float((y.max() + y.min() + 2) / (2 * v)),
                float((np.ptp(x) / 2 + 4.01) / u),
                float((np.ptp(y) / 2 + 4.01) / v),
            ]
        )
    return result


def expand(hit, zones, extra):
    from morpheion_agentkit.routes import number

    pen = local_pen(hit, zones)
    delta = number(extra, 0, 3, "扩圈格数") * hit["峰位步长mm"]
    pen["半轴"] = (np.asarray(pen["半轴"]) + delta).round(3).tolist()
    return pen


def opposite(mesh, hit, zones, max_angle):
    """Compare bilateral fits on one physical area; the comparison never sees clean geometry."""
    from collections import Counter
    from morpheion_agentkit import function_mesh as fm
    from morpheion_agentkit.region import rebuild
    from morpheion_agentkit.routes import number

    budget = number(max_angle, 0, 2, "对侧邻区增角上限")
    p, info = mesh["v"], mesh["函数网格"]
    _, blocked, valid, before, *_ = observe(p, info, zones)
    center = fm.address(info, {"UV": hit["UV"]})
    check(info["类型"] == "球面" and info["列数"] % 2 == 0, "对侧请用左右材料对应的头坯")
    index = scan(p, info, zones)
    for row in index["候选"]:
        uv = row["UV"]
        if row["编号"] != hit["编号"]:
            mirror = fm.address(info, {"UV": [1 - uv[0], uv[1]]})
            check(
                np.linalg.norm(p[mirror] - p[center]) > max(hit["建议半轴mm"]),
                "两侧均有异常，不能互为参照",
            )
    nominal = float(np.sqrt(np.prod(hit["建议半轴mm"])))
    radii = sorted({round(nominal * f) for f in (0.55, 0.65, 0.75, 0.85, 1, 1.1, 1.2, 1.35, 1.5)})
    # A shallow natural turn can join the candidate and inflate both axes.
    # Only retry smaller radii if all normal windows were rejected.
    smaller = sorted({round(nominal * f) for f in (0.35, 0.45)} - set(radii))
    area = valid & ~blocked & (np.linalg.norm(p[: len(valid)] - p[center], axis=1) <= 1.7 * nominal)

    def noise(values):
        v = values[area]
        return float(v.max() + np.sqrt(np.mean(v * v)))

    initial = noise(before)
    rows, choices = [], []
    for attempt, r in enumerate(radii + smaller):
        if attempt == len(radii) and choices:
            break
        if r <= 0:
            continue
        pen = dict(定位={"UV": hit["UV"]}, 半轴=[r, r], 保护区=zones, 区域重建="对侧")
        row = dict(半轴mm=pen["半轴"])
        rows.append(row)
        try:
            stats, q = rebuild(mesh, pen)
            rise = stats["同边复核"]["邻区"]["最大增角度"]
            check(rise <= budget, "对侧邻区增角超出上限")
            observed = observe(q, info, zones)
            _, _, ok, after, *_ = observed
            check(ok[area].all(), "对侧固定窗可测点减少")
            remaining = scan(q, info, zones, observed=observed)
            check(
                not any(area[fm.address(info, {"UV": t["峰UV"]})] for t in remaining["候选"]),
                "对侧修后同窗仍有候选",
            )
            residual = noise(after)
            check(residual < initial, "对侧固定窗残差未降")
            # One hundredth of a millimetre of unexplained disagreement on
            # the healthy ring costs one unit of normalized defect signal.
            metric = residual + stats["对侧拟合均方根mm"] / 0.01
            row.update(
                原窗分=round(initial, 6),
                修后分=round(residual, 6),
                含参照误差=round(metric, 6),
                邻区最大增角度=rise,
            )
            choices.append((metric, pen, stats, q))
        except ValueError as exc:
            row["排除"] = str(exc)
    if not choices:
        reasons = Counter(t["排除"].split("，")[0] for t in rows)
        raise ValueError("对侧未落笔。" + "、".join(f"{k} {n}次" for k, n in reasons.items()))
    _, pen, stats, q = min(choices, key=lambda x: x[0])
    return pen, stats, q, rows


def windows(mesh, hit, zones, max_angle):
    """Compare admissible ellipses in one fixed observation window.

    No truth surface or error label enters this search. The caller supplies
    the allowed neighbouring hinge increase in degrees, not a fitted depth.
    """
    from collections import Counter

    from morpheion_agentkit.region import rebuild
    from morpheion_agentkit.routes import number

    budget = number(max_angle, 0, 2, "邻区增角上限")
    p, info = mesh["v"], mesh["函数网格"]
    _, blocked, valid, before, *_ = observe(p, info, zones)
    size = np.array(hit["建议半轴mm"])
    distance = np.linalg.norm(p[: len(valid)] - hit["中心mm"], axis=1)
    area = valid & ~blocked & (distance <= 1.5 * max(size))
    check(area.any(), "固定窗没有未保护的可测点")

    def score(s):
        return float(s.max() + np.sqrt(np.mean(s * s)))

    initial = score(before[area])
    # Try both directions of anisotropy, without changing orientation or centre.
    ratios = [(8, 8), (6, 6)]
    for x, y in [(7, 8), (5, 7), (6, 9), (5, 10)]:
        ratios.extend([(x, y), (y, x)])
    sizes = [np.round(size * np.array(ratio) / 8, 3).tolist() for ratio in ratios]
    sizes += [expand(hit, zones, n)["半轴"] for n in (1, 2)]
    attempts, choices = [], []
    for axes in sizes:
        candidate = dict(local_pen(hit, zones), 半轴=axes)
        row = dict(半轴mm=axes)
        attempts.append(row)
        try:
            stats, trial = rebuild(mesh, candidate)
            rise = stats["同边复核"]["邻区"]["最大增角度"]
            row["邻区最大增角度"] = rise
            check(rise <= budget, "邻区增角超出择窗上限")
            _, _, ok, current, *_ = observe(trial, info, zones)
            check(ok[area].all(), "固定窗可测点减少")
            metric = score(current[area])
            row.update(原窗分=round(initial, 6), 修后分=round(metric, 6))
            check(metric < initial, "固定窗残差未降")
            choices.append((metric, candidate, stats, trial))
        except ValueError as exc:
            row["排除"] = str(exc)
    if not choices:
        rejected = Counter(a["排除"].split("，")[0] for a in attempts)
        raise ValueError("择窗未落笔。" + "、".join(f"{k} {n}次" for k, n in rejected.items()))
    _, chosen, stats, trial = min(choices, key=lambda x: x[0])
    return chosen, stats, trial, attempts


def propose(mesh, hit, zones):
    """Only widen an automatically selected ellipse when transition checks require it.
    Compare possible edits over one fixed neighbourhood. Never relax protections.
    """
    from morpheion_agentkit.region import rebuild

    pen = local_pen(hit, zones)
    attempts = []
    choices = []
    scope = max(pen["半轴"]) + 3 * hit["峰位步长mm"]
    distance = np.linalg.norm(mesh["v"] - hit["中心mm"], axis=1)
    for stride in (0, 0.5, 1, 1.5):
        candidate = expand(hit, zones, stride)
        try:
            stats, points = rebuild(mesh, candidate)
        except ValueError as exc:
            attempts.append(dict(半轴mm=candidate["半轴"], 排除=str(exc)))
            if "新增折角" not in str(exc):
                break
            continue
        score = contrast(points, mesh["函数网格"])[1]
        peak = float(score[distance[: len(score)] <= scope].max())
        attempts.append(dict(半轴mm=candidate["半轴"], 邻域峰倍数=round(peak, 5)))
        choices.append((peak, candidate, stats, points))
        if not stride:
            break
    check(choices, "试算未落笔。" + attempts[-1].get("排除", "请检查支撑范围"))
    _, chosen, stats, points = min(choices, key=lambda item: item[0])
    return chosen, stats, points, attempts


def curves(points, info, pen, stats):
    from morpheion_agentkit import function_mesh as fm
    from morpheion_agentkit.curvature import jet, shape

    k = fm.address(info, pen["定位"])
    coords = (points - points[k]) @ np.asarray(stats["横纵法轴"]).T
    coords[:, 2] *= -1
    radius = stats["核心半径mm"]
    core = coords[(np.linalg.norm(coords[:, :2], axis=1) <= radius) & (abs(coords[:, 2]) < radius)]
    fit = jet(core, radius)
    check(fit is not None, "回装曲率覆盖不足")
    result = shape(fit[0])
    check(np.max(abs(result - np.diag(pen["区域重建"]))) < 1e-5, "回装曲率偏离目标")
    return dict(材料点数=len(core), 实测每mm=result.round(8).tolist(), 方向=stats["横纵法轴"])


def command(args, verbose, quiet):
    from station import read_recipe

    check(args, "区域 函数配方/-/复查码 [--查 A1 | --重建 A1 | --UV u v --半轴 a b]")
    source, *flags = args

    def take(flag, n=1, parse=str):
        if flag not in flags:
            return None
        k = flags.index(flag)
        check(flags.count(flag) == 1 and k + n < len(flags), flag + " 缺参数或重复")
        values = [parse(v) for v in flags[k + 1 : k + n + 1]]
        del flags[k : k + n + 1]
        return values[0] if n == 1 else values

    check([source, *flags].count("-") <= 1, "只能从管道读取一份数据")
    name = take("--部件")
    guards = take("--保护区", parse=read_recipe)
    query = take("--查")
    repair = take("--重建")
    for which in (query, repair):
        check(which is None or re.fullmatch(r"A[1-9][0-9]*", which), "请给有效候选编号，如 A1")
    uv = take("--UV", 2, float)
    axes = take("--半轴", 2, float)
    extra = take("--扩圈", parse=float)
    budget = take("--择窗", parse=float)
    bilateral = take("--对侧", 0) is not None
    if bilateral and budget is None:
        budget = 1.2
    check(extra is None or (repair and axes is None), "扩圈需要候选编号，不能同时指定半轴")
    angle = take("--方向", parse=float)
    axis = take("--横向", 3, float)
    target = take("--目标", 2, float)
    limit = take("--限移", parse=float)
    if budget is not None:
        check(
            repair and all(x is None for x in (axes, angle, axis, target, limit, extra)),
            "择窗给邻区增角上限，需用 --重建 编号，不与其他笔参数同用",
        )
    export = take("--配方", 0) is not None
    live = take("--回装", 0) is not None
    check(not flags, "未识别的区域参数 " + " ".join(flags))
    check(sum(x is not None for x in (query, repair, uv)) <= 1, "查、重建、UV 三选一")
    check(not (angle is not None and axis), "横向和方向二选一")
    check(not (export and live), "配方和回装分开使用")
    if not repair and uv is None:
        check(
            all(x is None for x in (axes, angle, axis, target, limit)) and not export,
            "先给 --重建 编号 或 --UV u v --半轴 a b",
        )
    mesh = whole = None
    key = source if re.fullmatch("R[0-9a-f]{20}", source) else None
    if not key:
        raw = read_recipe(source)
        if type(raw) == dict:
            key = raw.get("复测码", raw.get("复查码"))
    if key:
        check(name is None and guards is None, "区域复查码已绑定部件和保护区，重选请重新扫描")
        raw, name, zones, index = recall(key)
    else:
        raw = independent(raw)
        zones = [] if guards is None else guards
        check(type(zones) is list, "保护区请给矩形数组")
        part = component(raw, name)
        name = part["名称"]
        whole, _ = build(part["形体"])
        mesh = chart(whole)
        zones = exclude_roots(whole, zones)
        index = scan(mesh["v"], mesh.get("函数网格"), zones)
        key = record(raw, name, zones, index)
    out = dict(复查码=key, 启动次数=0)
    welded = "立耳" in component(raw, name)["形体"]
    if welded:
        out["范围"] = "区数只计底面，排除耳根周围四圈。侧颌另测成形面。"
        if whole is None:
            whole = build(component(raw, name)["形体"])[0]
            mesh = chart(whole)
    original = None
    hit = None
    if query or repair:
        hit = next((v for v in index["候选"] if v["编号"] == (query or repair)), None)
        check(hit, "找不到此编号，请查原索引")
    if repair or uv is not None:
        check(repair or axes, "指定 UV 时还需要 --半轴 横 纵")
        pen = local_pen(hit, zones) if hit else dict(定位={"UV": uv}, 区域重建="邻域", 保护区=zones)
        if extra is not None:
            pen = expand(hit, zones, extra)
        if axes:
            pen["半轴"] = axes
        if angle is not None:
            pen["方向"] = angle
        if axis:
            pen.pop("方向", None)
            pen["横向"] = axis
        if target:
            pen["区域重建"] = target
        if limit is not None:
            pen["限移"] = limit
        if mesh is None:
            mesh, _ = build(component(raw, name)["形体"])
        original, points = raw, mesh["v"]
        if hit and all(x is None for x in (axes, angle, axis, target, limit, extra)):
            if budget is None:
                pen, _, _, attempts = propose(mesh, hit, zones)
            else:
                solver = opposite if bilateral else windows
                pen, _, _, attempts = solver(mesh, hit, zones, budget)
            if len(attempts) > 1:
                out["半轴试算"] = (
                    attempts
                    if verbose
                    else dict(
                        总数=len(attempts), 排除=sum("排除" in a for a in attempts), 采用mm=pen["半轴"]
                    )
                )
        raw = change(raw, name, [("加笔", pen)])
        edited, report = build(component(raw, name)["形体"])
        mesh = chart(edited)
        if "保留点" in edited:
            k = len(edited["保留点"])
            check(np.max(abs(whole["v"][k:] - edited["v"][k:])) < 1e-6, "重建触及耳根拟合区，请缩小范围")
        stats = report["修形"][-1]
        after, review = retest(points, mesh["v"], mesh["函数网格"], pen, stats, hit)
        if export:
            check(
                not review["需复核"], "需复核，去掉 --配方 查看同窗结果 " + "、".join(review["需复核"])
            )
            return raw, 0
        out.update(
            重建笔=pen if verbose else {k: v for k, v in pen.items() if k != "保护区"},
            配方文件=str(publish(raw)),
            修后区数=after["区数"],
            复测码=record(raw, name, zones, after),
            同窗=review,
            试算=stats
            if verbose
            else {
                k: stats[k]
                for k in ("峰值mm", "影响点", "轮廓支持差mm", "体量变化mm3", "核心拟合每mm", "提示")
                if k in stats
            },
        )
    elif query:
        pair = hit["UV"]
        if whole is not None and "保留点" in whole:
            from morpheion_agentkit.function_mesh import address

            i = address(mesh["函数网格"], {"UV": pair})
            pair = [int(np.flatnonzero(whole["保留点"] == i)[0]), 0]
        out.update(
            候选=hit,
            建议笔=local_pen(hit, zones),
            复测="./cli loft "
            + shlex.quote(str(publish(raw)))
            + " --part "
            + shlex.quote(name)
            + " --continuous "
            + " ".join(map(str, pair + [min(hit["建议半轴mm"])])),
        )
    else:
        out.update(index, 候选=index["候选"] if verbose else index["候选"][:4])
        if index["候选"]:
            out["复测"] = f"./cli region {key} --query A1"
        out["提示"] = "候选按双跨残差排序，设计褶和硬边也可能命中。用保护区排除。"

    def lateral(p, tri):
        from jaw_check import advisory, compact, inspect

        rows = inspect(p, tri)
        bad = {k: v for k, v in rows.items() if not v["通过"]}
        out["侧颌"] = dict(未过=list(bad), **advisory(rows))
        if verbose:
            out["侧颌"]["截线"] = rows
        elif bad:
            out["侧颌"].update(compact(bad))

    if welded and not live:
        final = edited if original is not None else whole
        lateral(final["v"], final["f"])
    if live:
        check(component(raw)["名称"] == name, "回装复测限单件")
        if original is not None:
            before, _, first = evaluate(original, quiet)
        pos, tri, report = evaluate(raw, quiet)
        item = report["部件"][name]
        info = item["函数网格"]
        if "耳廓" in info:
            lateral(pos, tri)
            info = mesh["函数网格"]
            if original is not None:
                before = chart(whole, before)["v"]
                pos = chart(edited, pos)["v"]
            else:
                pos = chart(whole, pos)["v"]
        if target:
            out["回装曲率"] = curves(pos, info, pen, stats)
        if original is not None:
            check(
                first["进程"] == report["进程"] and first["已开档"] == report["已开档"], "复测更换了后台"
            )
            observed, review = retest(before, pos, info, pen, stats, hit)
            if verbose:
                out["离线同窗"] = out["同窗"]
            out.update(同窗=review, 同窗口径="两次实际求值", 原件提示=first["提示"])
            report["启动次数"] += first["启动次数"]
        else:
            observed = scan(pos, info, zones)
        out.update(
            求值区数=observed["区数"],
            求值=report
            if verbose
            else {k: item[k] for k in ("求值点", "求值边界边数", "自交对", "外面复测点")},
            进程=report["进程"],
            已开档=report["已开档"],
            启动次数=report["启动次数"],
            回位=report["回位"],
        )
        if report["提示"]:
            spec = component(raw, name)["形体"]["函数面"]
            from morpheion_agentkit.function_mesh import load

            formula = [name + " " + w for w in load(spec)[1]["提示"]]
            out["原公式提示"] = formula
            out["回装提示"] = [w for w in report["提示"] if w not in formula]
            return out, 2
    if original is not None and out["同窗"]["需复核"]:
        out["提示"] = "此项为独立试算，原件保留。请按原复查码检查范围。"
        return out, 2
    return out, 0
