"""Batch local review on evaluated triangle snapshots. No automatic model writes."""

import os, subprocess
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile
import numpy as np
from figure_io import keys, label, number, output, read, save
from morpheion_agentkit.core import check
from rank_geometry import Graph, areas, unit
from rank_infer import archive, load_pack, propose_at, evaluate, gauges, gate, vote, locality
from storage import sha

USAGE = "preview --rank job.json output-dir [--numeric | --visual] [--validate]"


def validate(goal):
    keys(goal, "原样上限度 最小降幅 邻圈余量度")
    check(
        len(goal) == 3 and all(number(x) and x >= 0 for x in goal.values()) and 0 < goal["最小降幅"] < 1,
        "给出原样上限度、最小降幅 (0,1) 与邻圈余量度",
    )


def snapshot(path, digest):
    check(sha(path) == digest, "网格摘要不符")
    with ZipFile(path) as z:
        names = z.namelist()
    fields = (
        ["v", "f"]
        + (["ids"] if "ids.npy" in names else [])
        + (["candidates"] if "candidates.npy" in names else [])
    )
    a = archive(path, fields, 512 * 1024**2)
    check(sha(path) == digest, "网格读入期间有变化")
    v, f = a["v"], a["f"]
    check(
        v.ndim == 2
        and v.shape[1] == 3
        and 0 < len(v) <= 3000000
        and v.dtype.kind in "fiu"
        and np.isfinite(v).all(),
        "顶点无效",
    )
    check(
        f.ndim == 2
        and f.shape[1] == 3
        and 0 < len(f) <= 6000000
        and f.dtype.kind in "iu"
        and f.min() >= 0
        and f.max() < len(v),
        "三角面无效",
    )
    c = a.get("candidates")
    if c is not None:
        check(
            c.dtype.kind in "fiu"
            and c.ndim == 3
            and c.shape[1:] == v.shape
            and 1 <= len(c) <= 11
            and np.isfinite(c).all(),
            "外部候选无效",
        )
        c = c.astype(float)
    return v.astype(float), f.astype(np.int64), c


def visual(dest, f, candidates, names):
    from tempfile import TemporaryDirectory
    from quickview import run

    current = candidates[0]
    n = unit(areas(current, f)[np.any(f == 0, axis=1)].sum(0))
    up = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.96 else np.array([0.0, 1.0, 0.0])
    u = unit(np.cross(up, n))
    check(np.linalg.norm(n) > 0.99, "局部法线方向不稳定")
    matrix = np.stack([u, -n, np.cross(n, u)], 1)
    with TemporaryDirectory() as path:
        tmp = Path(path)
        job = dict(
            宽高=[320, 320],
            机位=[[0, 0], [50, 12]],
            通道=["clay", "reverse", "normal", "delta"],
            样本=[],
        )
        for j, x in enumerate(candidates):
            file = tmp / f"s{j}.npz"
            np.savez(file, v=(x - current[0]) @ matrix, f=f)
            job["样本"].append(dict(名称=names[j], 文件=file.name, 文件摘要=sha(file)))
        save(tmp / "job.json", job)
        info, code = run(tmp / "job.json", dest)
    return info["提示"]


def run_site(graph, ids, custom, anchor, kind, weights, limit, fixed, goal, stage, stem, show, screen):
    local = anchor if ids is None else int(np.searchsorted(ids, anchor))
    if graph.lock[local]:
        return dict(
            中心点=anchor,
            状态="需专项复核",
            原因="开边、退化或非流形中心，不得用局部模型重排边界",
            建议=0,
            候选=[],
            复验顺序=[],
        )
    patch, variants, names = propose_at(graph, local, custom)
    if ids is not None:
        patch.ids = ids[patch.ids]
    x, ok, peak, reasons = evaluate(patch, variants, limit, fixed)
    initial = ok.copy()
    measures = np.stack(
        [gauges(patch, v) if feasible else np.zeros(3) for v, feasible in zip(variants, ok)]
    )
    if goal and (screen or measures[0, 0] <= goal["原样上限度"]):
        for i in range(1, len(ok)):
            if ok[i]:
                reasons[i].extend(gate(measures[0], measures[i], goal))
                ok[i] = not reasons[i]
    if weights is not None:
        winner, queue, score, tally = vote(weights, x, ok)
    else:
        winner = 0
        queue = np.flatnonzero(ok)[1:].tolist()
        score = tally = None
    rows = []
    for i, n in enumerate(names):
        rows.append(
            dict(
                编号=i,
                方法=n,
                位移峰=float(peak[i]),
                有效=bool(initial[i]),
                拦截=reasons[i],
                核心与邻圈度=measures[i].tolist() if initial[i] else None,
                转折弦距=x[i, [0, 7, 14]].tolist(),
                相对分=float(np.median(score[:, i])) if score is not None else None,
                票数=int(tally[i]) if tally is not None else None,
            )
        )
    # Only screened coordinates can leave the numeric path. Every site uses its own input.
    accepted = np.flatnonzero(ok)
    target = stage / (stem + ".npz")
    np.savez(
        target,
        ids=patch.ids,
        f=patch.f,
        v=variants[0],
        order=accepted,
        delta=variants[accepted] - variants[0],
        protected=patch.lock | np.isin(patch.ids, fixed),
    )
    state = "建议复验" if winner else "保留原样"
    if goal and measures[0, 0] > goal["原样上限度"] and not winner:
        state = "目标未达，待复验" if queue else "无合格候选"
    row = dict(
        中心点=anchor,
        状态=state,
        建议=winner,
        复验顺序=queue,
        候选=rows,
        数据=target.name,
        摘要=sha(target),
    )
    if show:
        row.update(
            观感=stem + "/index.html",
            画面提示=visual(stage / stem, patch.f, variants[accepted], [names[i] for i in accepted]),
        )
    return row


def command(args, verbose=False):
    flags = args[2:]
    check(
        len(args) >= 2
        and len(set(flags)) == len(flags)
        and set(flags) <= {"--数值", "--观感", "--回装"}
        and not {"--数值", "--观感"} <= set(flags),
        USAGE,
    )
    native = "--回装" in flags
    start = perf_counter()
    job, dest = map(Path, args[:2])
    mark = sha(job)
    cfg = read(job)
    keys(cfg, "权重 权重摘要 任务 预筛")
    screen = cfg.get("预筛", True)
    check(type(screen) is bool and (native or screen), "关闭预筛仅限 --validate 定量对照")
    tasks = cfg["任务"]
    check(type(tasks) == list and 1 <= len(tasks) <= 64, "任务数应为 1–64")
    check(("权重" in cfg) == ("权重摘要" in cfg), "权重和摘要必须一起提供")
    model = job.parent / cfg["权重"] if "权重" in cfg else None
    weights = load_pack(model, cfg["权重摘要"]) if model else {"face": None, "cloth": None}
    show = "--观感" in args
    data = []
    names = set()
    totals = dict(部位=0, 候选=0, 通过=0, 建议复验=0, 转专项=0)
    with output(dest) as stage:
        for i, t in enumerate(tasks):
            keys(t, "名称 数据 摘要 部位 中心点 限移 保护点 法线目标 回装")
            name = label(t["名称"])
            kind = t["部位"]
            check(name not in names and kind in weights, "任务重名或部位非 face / cloth")
            names.add(name)
            v, f, c = snapshot(job.parent / t["数据"], t["摘要"])
            seeds = t["中心点"]
            fixed = t.get("保护点", [])
            for group in (seeds, fixed):
                check(
                    type(group) == list
                    and all(type(j) == int and 0 <= j < len(v) for j in group)
                    and len(set(group)) == len(group),
                    "点号无效或重复",
                )
            check(
                1 <= len(seeds) <= 64 and (c is None or len(seeds) == 1),
                "每项 1–64 个中心，外部候选只接受单中心",
            )
            check(number(t["限移"]) and t["限移"] > 0, "限移须为正数，单位同输入")
            goal = t.get("法线目标")
            if "法线目标" in t:
                validate(goal)
            if native:
                check(goal and "回装" in t, "回装要求显式装配和法线目标")
            graph, ids = locality(v, f, seeds) if c is None else (Graph(v, f), None)
            sites = []
            for j, center in enumerate(seeds):
                site = run_site(
                    graph,
                    ids,
                    c,
                    center,
                    kind,
                    weights[kind],
                    t["限移"],
                    fixed,
                    goal,
                    stage,
                    f"p{i}-{j}",
                    show,
                    screen,
                )
                sites.append(site)
                totals["部位"] += 1
                totals["候选"] += max(0, len(site["候选"]) - 1)
                totals["通过"] += len(site["复验顺序"])
                totals["建议复验"] += int(site["建议"] > 0)
                totals["转专项"] += int(site["状态"] == "需专项复核")
            data.append(
                dict(名称=name, 部位=kind, 输入摘要=t["摘要"], 点数=len(v), 面数=len(f), 中心=sites, 法线目标=goal)
            )
        if native:
            check(sha(job) == mark, "配方已变化")
            save(stage / "pending.json", data)
            proc = subprocess.run(
                [
                    os.environ["BLENDER"],
                    "-b",
                    "--factory-startup",
                    "--disable-autoexec",
                    "-t",
                    "4",
                    "--python-exit-code",
                    "1",
                    "-P",
                    str(Path(__file__).with_name("rank_native.py")),
                    "--",
                    str(job.resolve()),
                    str(stage.resolve()),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            check(proc.returncode == 0, "独立复验失败 " + proc.stdout[-1400:])
            data = read(stage / "checked.json")
            (stage / "checked.json").unlink()
            (stage / "pending.json").unlink()
            sites = [s for item in data for s in item["中心"]]
            for s in sites:
                if "实测" in s:
                    s["回装结论"] = "当前状态局部通过"
                    if show:
                        path = stage / s["实测"]
                        check(sha(path) == s["实测摘要"], "求值坐标摘要变化")
                        with np.load(path, allow_pickle=False) as z:
                            s["实测画面提示"] = visual(
                                stage / path.stem, z["f"], [z["original"], z["v"]], ["输入", "回装实测"]
                            )
                        s["实测观感"] = path.stem + "/index.html"
                else:
                    s["回装结论"] = "无通过项" if s["回装"] else "未进入回装"
            totals.update(
                实际回装=sum(len(s["回装"]) for s in sites), 回装通过=sum("复验通过" in s for s in sites)
            )
        for item in tasks:
            check(sha(job.parent / item["数据"]) == item["摘要"], "输入网格发生变化")
        check(sha(job) == mark and (model is None or sha(model) == cfg["权重摘要"]), "配方或权重变化")
        report = dict(
            配方摘要=mark,
            权重摘要=cfg.get("权重摘要"),
            任务=data,
            统计=totals,
            预筛=screen,
            说明="各中心独立，未写回。模型建议与求值复验分别记录。回装只检查当前姿势、同物体局部新增自交与保护，未验证跨对象和连续动作。",
        )
        save(stage / "result.json", report)
    summary = dict(结果=str(dest / "result.json"), 排序统计=totals, 耗时秒=perf_counter() - start)
    return (dict(**summary, **report) if verbose else summary), 0
