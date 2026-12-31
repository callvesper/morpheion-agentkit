"""Orthographic chord checks on explicitly supplied poses. Keep the original meshes read-only."""

import tempfile
from pathlib import Path

import figure_io as io
import numpy as np
from morpheion_agentkit import chord
from morpheion_agentkit.core import check
from storage import sha

USAGE = (
    "detail --chord recipe.json|--example [--trial] [--output output-dir] [--verbose]"
)


def vector(row, n):
    return type(row) is list and len(row) == n and all(map(io.number, row))


def array(rows, n, maximum, name):
    check(
        type(rows) is list
        and 0 < len(rows) <= maximum
        and all(vector(r, n) for r in rows),
        name + " 格式错误",
    )
    return np.array(rows, float)


def offsets(data, anchors):
    indices = data[:, 0].astype(int)
    check(
        np.all((indices == data[:, 0]) & (indices >= 0) & (indices < len(anchors))),
        "锚点序号越界",
    )
    return anchors[indices] + data[:, 1:3]


def groups(values, labels):
    """A duplicate pose family gets one vote, even with partially missing columns."""
    chunks = []
    for key in sorted(set(labels)):
        x = values[np.array(labels) == key]
        chunks.append(np.ma.median(np.ma.masked_invalid(x), axis=0).filled(np.nan))
    return np.stack(chunks)


def summary(values, ref, minimum, margin):
    n = np.isfinite(ref).sum(0)
    q = np.full((3, *values.shape), np.nan)
    if (n > 0).any():
        q[:, n > 0] = np.nanpercentile(ref[:, n > 0], [10, 50, 90], axis=0)
    # No reference, no anomaly label. Missing data breaks runs at adjacent scales.
    good = np.isfinite(values) & (n >= minimum)
    high = good & (values > q[2] + margin + 1e-8)
    low = good & (values < q[0] - margin - 1e-8)

    def runs(a):
        return (a[..., 1:] & a[..., :-1]).any(-1)

    return n, q, good, high, low, runs(high), runs(low)


def report(values, ref, points, angles, radii, minimum, margin, unit):
    n, q, good, high, low, deep, bulge = summary(values, ref, minimum, margin)
    result = dict(
        测站=len(points),
        截线档数=values.size,
        缺测=int((~np.isfinite(values)).sum()),
        参照不足=int(((n < minimum) & np.isfinite(values)).sum()),
        持续偏凹=int(deep.sum()),
        持续偏凸=int(bulge.sum()),
    )
    detail = []
    for i, j, k in np.ndindex(values.shape):
        value = values[i, j, k]

        def val(v):
            return round(float(v), 7) if np.isfinite(v) else None

        state = (
            "缺测"
            if not np.isfinite(value)
            else (
                "参照不足"
                if not good[i, j, k]
                else "偏凹"
                if high[i, j, k]
                else "偏凸"
                if low[i, j, k]
                else "范围内"
            )
        )
        detail.append(
            dict(
                站=i,
                中心格=points[i].tolist(),
                方向度=angles[j],
                半跨格=radii[k],
                弦高格=val(value),
                弦高mm=val(value * unit),
                有效组=int(n[i, j, k]),
                分位格=[val(v) for v in q[:, i, j, k]],
                状态=state,
            )
        )
    return dict(**result, 读数=detail)


def solve(cfg, folder, trial=False):
    io.keys(cfg, "视向 半跨格 方向度 测站 当前 参照 最少组 余量格 试补")
    axes = chord.frame(cfg.get("视向", "正"))
    radii = cfg.get("半跨格", [3, 6, 8, 12, 16, 24])
    angles = cfg.get("方向度", [0, 45, 90, 135])
    check(
        type(radii) is list
        and 2 <= len(radii) <= 16
        and all(io.number(r) and 0 < r <= 1e4 for r in radii)
        and radii == sorted(set(radii)),
        "半跨格需要2至16个递增正数",
    )
    check(
        type(angles) is list
        and 1 <= len(angles) <= 24
        and all(io.number(a) and 0 <= a < 180 for a in angles)
        and len(set(angles)) == len(angles),
        "方向度需要不重复的0至180度方向，不含180",
    )
    stations = array(cfg.get("测站"), 3, 512, "测站")
    margin = cfg.get("余量格", 0.0)
    minimum = cfg.get("最少组", 3)
    check(
        type(minimum) is int and minimum >= 1 and io.number(margin) and margin >= 0,
        "最少组或余量格错误",
    )
    sources = []

    def read(spec):
        io.keys(spec, "名称 数据 数据摘要 锚点格 每格mm 深度窗格 分组")
        name = io.label(spec["名称"])
        check(name not in {a["名称"] for a in sources}, "样本重名")
        path = folder / spec["数据"]
        mark = sha(path)
        check(spec.get("数据摘要", mark) == mark, "数据摘要不符")
        check(not sources or mark != sources[0]["数据摘要"], "当前文件不得兼作参照")
        group = io.label(spec.get("分组", name))
        check(
            not any(d["数据摘要"] == mark and d["分组"] != group for d in sources),
            "相同文件请合组",
        )
        v, f = io.mesh(spec, folder, {"数据摘要": mark})
        anchors = array(spec.get("锚点格", [[0, 0]]), 2, 512, "锚点格")
        unit = spec.get("每格mm", 1.0)
        window = spec.get("深度窗格")
        check(
            vector(window, 2)
            and window[0] < window[1]
            and io.number(unit)
            and unit > 0,
            "需要有效深度窗格和每格mm",
        )
        p = v @ axes.T / unit
        check(np.isfinite(p).all(), "单位换算超限")
        centers = offsets(stations, anchors)

        def sample(q):
            return chord.measure(q, f, centers, angles, radii, window)

        sources.append(dict(名称=name, 分组=group, 数据摘要=mark, 每格mm=unit))
        return sample(p), (v, f, p, unit, anchors, centers, window, sample)

    refs = cfg.get("参照", [])
    check(type(refs) is list and len(refs) <= 80, "最多80份参照")
    before, (v, f, p, unit, anchors, centers, window, sample) = read(cfg["当前"])
    ref = np.empty((0, *before.shape))
    if refs:
        values = np.stack([read(s)[0] for s in refs])
        ref = groups(values, [s["分组"] for s in sources[1:]])

    def describe(a):
        return report(a, ref, centers, angles, radii, minimum, margin, unit)

    record = dict(
        来源=sources,
        视向=cfg.get("视向", "正"),
        参照组=len(ref),
        最少组=minimum,
        余量格=margin,
        原面=describe(before),
        说明="向内为正。持续偏离按同站同向相邻两档计数，几何差异需复核。",
    )
    if not trial:
        return record, None
    spec = cfg["试补"]
    io.keys(spec, "作用区 目标 限移mm 保护点")
    brushes = array(spec.get("作用区"), 6, 12, "作用区")
    check((brushes[:, 3:] > 0).all(), "作用区半径须为正")
    locations = offsets(brushes, anchors)
    cap = spec.get("限移mm")
    check(io.number(cap) and 0 < cap <= 3, "限移mm应在(0,3]内")
    locked = spec.get("保护点", [])
    check(
        type(locked) is list
        and all(type(i) is int and 0 <= i < len(v) for i in locked),
        "保护点号无效",
    )
    targets = spec["目标"]
    check(type(targets) is list and 0 < len(targets) <= 512, "需要试补目标")
    selection = []
    for t in targets:
        check(
            type(t) is list
            and len(t) == 4
            and type(t[0]) is int
            and 0 <= t[0] < len(stations)
            and io.number(t[1])
            and t[1] in angles
            and io.number(t[2])
            and t[2] in radii,
            "目标需指定已有测站、方向和半跨",
        )
        key = t[0], angles.index(t[1]), radii.index(t[2])
        goal = t[3]
        if goal in ("P50", "P90"):
            x = ref[(slice(None),) + key]
            check(np.isfinite(x).sum() >= minimum, "目标参照不足")
            goal = float(np.nanpercentile(x, int(goal[1:])))
        check(
            io.number(goal) and all(i[:3] != key for i in selection),
            "目标弦高无效或重复",
        )
        selection.append((*key, goal))
    basis = chord.fields(p, f, np.c_[locations, brushes[:, 3:]], locked, window)
    _, qs, valid, *_ = summary(before, ref, minimum, margin)
    tol = margin + 1.0e-8
    lo = np.where(valid, np.where(before < qs[0] - tol, -np.inf, qs[0] - tol), -np.inf)
    hi = np.where(valid, np.where(before > qs[2] + tol, np.inf, qs[2] + tol), np.inf)
    q, after, info = chord.fit(
        p, f, basis, sample, before, selection, cap / unit, locked, (lo, hi)
    )
    w = v + (q - p) @ axes * unit
    ids = np.where(np.any(w != v, axis=1))[0]
    check(np.max(np.linalg.norm(w - v, axis=1)) <= cap + 1e-8, "试补位移异常")
    # Re-read the actual stored world-space points. Keep held-out stations in the output.
    recheck = sample(w @ axes.T / unit)
    check(np.allclose(after, recheck, equal_nan=True, atol=1e-7), "试补复算不符")
    result = describe(recheck)
    new = [
        i
        for i, (a, b) in enumerate(zip(record["原面"]["读数"], result["读数"]))
        if b["状态"] in ("偏凹", "偏凸", "缺测") and b["状态"] != a["状态"]
    ]
    record.update(
        试补=result,
        补偿=dict(
            **info,
            目标=targets,
            目标弦高格=[v[3] for v in selection],
            变动点=len(ids),
            最大位移mm=float(np.max(abs(w - v))),
            保护点数=len(set(locked)),
            新增异常读数序号=new,
        ),
    )
    return record, dict(v=w, f=f, ids=ids, base=v[ids])


def example(root):
    # Tilted analytic sheet. The three comparison sheets are deliberately
    # different. No authored asset or installed sample library is needed.
    u, z = np.meshgrid(np.arange(-24, 25), np.arange(-24, 25))
    ids = np.arange(u.size).reshape(u.shape)[:-1, :-1].ravel()
    f = ids[:, None] + [0, 1, 50, 0, 50, 49]

    def sheet(k, a):
        y = 0.18 * u + 0.12 * z + a * np.maximum(0, 1 - (u * u + z * z) / 400) ** 3
        np.savez(
            root / (k + ".npz"),
            v=np.c_[u.ravel(), y.ravel(), z.ravel()],
            f=f.reshape(-1, 3),
        )
        return dict(名称=k, 数据=k + ".npz", 深度窗格=[-12, 12])

    return dict(
        当前=sheet("sample", 1.0),
        参照=[sheet("r" + str(i), i * 0.05) for i in range(3)],
        半跨格=[3, 6, 8, 12, 16],
        测站=[[0, 0, 0], [0, 6, 0], [0, -6, 0], [0, 0, 6]],
        试补=dict(
            作用区=[[0, 0, 0, 18, 18, 18]],
            限移mm=0.7,
            目标=[[0, 90, 8, "P90"], [0, 0, 12, "P90"]],
        ),
    )


def multiframe(path, dest):
    """Export compatible pose targets, including measured zero rows on the union."""
    cfg = io.read(path)
    io.keys(cfg, "逐姿 采用下限mm")
    threshold = cfg.get("采用下限mm", 0.0)
    cases = cfg["逐姿"]
    check(
        isinstance(cases, dict)
        and 2 <= len(cases) <= 48
        and io.number(threshold)
        and 0 <= threshold <= 3,
        "逐姿需要2至48个名称和配方路径，采用下限mm应在0至3",
    )
    rows = {}
    targets = {}
    union = set()
    topology = None
    with io.output(dest) as work:
        for k, (name, file) in enumerate(cases.items()):
            io.label(name)
            recipe = path.parent / file
            spec = io.read(recipe)
            record, data = solve(spec, recipe.parent, "试补" in spec)
            source = spec["当前"]
            v, f = io.mesh(source, recipe.parent, record["来源"][0])
            if topology is None:
                topology = len(v), f
            check(
                len(v) == topology[0] and np.array_equal(f, topology[1]),
                "逐姿需要相同点序和三角面连接",
            )
            check(not record["原面"]["缺测"], name + " 存在缺测，不能作为联合目标")
            use = (
                data is not None
                and record["补偿"]["最大位移mm"] >= threshold
                and record["补偿"]["最大位移mm"] > 1e-6
            )
            if use:
                check(not record["补偿"]["新增异常读数序号"], name + " 新增超限")
                union.update(data["ids"].tolist())
            folder = work / f"pose-{k:02d}"
            folder.mkdir()
            io.save(folder / "result.json", record)
            if data is not None:
                np.savez_compressed(folder / "trial.npz", **data)
            rows[name] = dict(
                采用=use,
                最大位移mm=record.get("补偿", {}).get("最大位移mm", 0.0),
                文件=folder.name,
                原面摘要=record["来源"][0]["数据摘要"],
            )
            # Avoid retaining a complete head/body per pose in memory.
            targets[name] = recipe, source
        check(union, "没有达到采用下限的试补目标")
        ids = sorted(union)
        for name, (recipe, source) in targets.items():
            row = rows[name]
            v, _ = io.mesh(source, recipe.parent, {"数据摘要": row["原面摘要"]})
            before = v[ids]
            after = before
            if row["采用"]:
                with np.load(
                    work / row["文件"] / "trial.npz", allow_pickle=False
                ) as trial:
                    after = trial["v"][ids]
            targets[name] = dict(
                点对mm=[
                    [i, *a.tolist(), *b.tolist()] for i, a, b in zip(ids, before, after)
                ]
            )
        io.save(
            work / "target.json", dict(坐标系="世界mm", 阶段="蒙皮后", 逐姿=targets)
        )
        report = dict(
            逐姿=rows,
            并集点数=len(ids),
            采用下限mm=threshold,
            目标摘要=sha(work / "target.json"),
        )
        io.save(work / "result.json", report)
    return dict(**report, 输出=str(dest)), 0


def command(args, verbose):
    check(args, USAGE)
    if args[0] == "--动态":
        check(
            len(args) == 5 and args[2:4] == ["--试算", "--输出"],
            "detail --chord --motion poses.json --trial --output output-dir",
        )
        return multiframe(Path(args[1]), Path(args[4]))
    if args == ["--核对"]:
        import unittest

        import chord_test

        result = unittest.TextTestRunner(verbosity=0).run(
            unittest.defaultTestLoader.loadTestsFromModule(chord_test)
        )
        check(result.wasSuccessful(), "弦高自测失败")
        return dict(弦高用例=result.testsRun), 0
    source, *flags = args
    trial = "--试算" in flags
    if trial:
        flags.remove("--试算")
    check(not flags or (len(flags) == 2 and flags[0] == "--输出"), USAGE)
    with tempfile.TemporaryDirectory() as td:
        path = Path(source)
        demo = source == "--示例"
        folder = Path(td) if demo else path.parent
        cfg = example(folder) if demo else io.read(path)
        report, data = solve(cfg, folder, trial)
        if flags:
            dest = Path(flags[1])
            with io.output(dest) as d:
                if demo:
                    import shutil

                    for p in folder.glob("*.npz"):
                        shutil.copyfile(p, d / p.name)
                    io.save(d / "recipe.json", cfg)
                if data is not None:
                    np.savez_compressed(d / "trial.npz", **data)
                    report["补偿"]["试补摘要"] = sha(d / "trial.npz")
                    io.save(
                        d / "target.json",
                        {
                            "点对mm": [
                                [int(i), *p.tolist(), *data["v"][i].tolist()]
                                for i, p in zip(data["ids"], data["base"])
                            ]
                        },
                    )
                io.save(d / "result.json", report)
            report["输出"] = str(dest)
    status = (
        2
        if report["原面"]["缺测"] or (trial and report["补偿"]["新增异常读数序号"])
        else 0
    )
    if not verbose:
        for k in ("原面", "试补"):
            if k in report:
                del report[k]["读数"]
    return report, status
