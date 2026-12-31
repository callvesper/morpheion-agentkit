"""End-to-end acceptance for standalone native surfaces, through the public CLI and Blender."""

from morpheion_core import json_io as json
from pathlib import Path

import numpy as np

from morpheion_core.core import check
from storage import atomic, digest
from session_client import CACHE
from morpheion_core.atelier import samples
from morpheion_core.routes import canonical
from morpheion_core.surface import hinges

D = Path(__file__).resolve().parent / "samples"


def read(file):
    return json.loads(Path(file).read_bytes())


def meshes(path):
    return {spec["名称"]: mesh for spec, mesh, _ in samples(read(path))}


def winding_link(disk, loop):
    """Oriented crossings of a planar disk in XZ. Half-open edges count a vertex only once."""
    check(abs(disk[:, 1]).max() < 1e-8, "校验盘偏离 XZ")
    ring = disk[:, [0, 2]]
    arc = loop.copy()
    arc[abs(arc[:, 1]) < 1e-8, 1] = 0
    result = 0
    for a, b in zip(arc, np.roll(arc, -1, axis=0)):
        if (a[1] > 0) == (b[1] > 0):
            continue
        p = a + (b - a) * (a[1] / (a[1] - b[1]))
        u = ring - p[[0, 2]]
        v = np.roll(u, -1, axis=0)
        winding = np.arctan2(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0], (u * v).sum(1)).sum() / (2 * np.pi)
        check(abs(winding - round(winding)) < 1e-6, "交点在盘边界")
        result += round(winding) * int(np.sign(b[1] - a[1]))
    return abs(result)


def linked(recipe):
    paths = {}
    for name, mesh in meshes(recipe).items():
        cols = mesh["函数网格"]["列数"]
        paths[name] = mesh["v"].reshape(-1, cols, 3).mean(0)
    # For this fixture the v-period is a centrally symmetric section.
    hoop = paths["扣环"]
    links = {n: winding_link(paths[n], hoop) for n in ("月环", "垂瓣")}
    check(
        list(links.values()) == [1, 1] and not winding_link(paths["垂瓣"], hoop + [50, 0, 0]),
        "扣环未实际穿过邻环或误判",
    )
    return links


def comparison(base, pen, final, observed):
    outer = 5.0
    step = 0.25
    line = np.arange(-40, 41) * step
    dist = np.hypot(line[:, None], line).ravel()
    p = base["v"]
    values = {}
    for name, mesh, key in (("控点", pen, "原稿"), ("函数", final, "测量")):
        check(np.array_equal(base["f"], mesh["f"]), "对照接线不同")
        moved = mesh["v"]
        d = np.linalg.norm(moved - p, axis=1)
        check(abs(d[3280] - 0.6) < 1e-7 and d[dist >= outer].max() < 1e-7, "抬高量或半径外位移不符")
        shared = hinges(p, moved, base["f"], dist, 0.7 * outer, outer)
        actual = observed[key]["连续性"]
        edge = actual["实边"]
        values[name] = dict(
            中心位移mm=round(float(d[3280]), 7),
            半径外最大位移mm=round(float(d[dist >= outer].max()), 9),
            位移模之和mm=round(float(d.sum()), 7),
            同边最大增角度={n: t["最大增角度"] for n, t in shared.items()},
            Blender最大夹角度=edge["最大夹角度"],
            Blender夹角P95度=edge["角度P50P95"][1],
            超限采样点=actual["超限点"],
            可测点=actual["可测点"],
            **actual["各项峰值"],
        )
    old, new = values.values()
    ratio = abs(new["位移模之和mm"] / old["位移模之和mm"] - 1)
    check(ratio < 1e-5, "总位移不匹配")
    check(
        all(new["同边最大增角度"][k] < old["同边最大增角度"][k] for k in ("内区", "邻区")),
        "同边峰值未改善",
    )
    check(
        new["Blender最大夹角度"] < old["Blender最大夹角度"] and new["切向差度"] < old["切向差度"],
        "求值峰值未改善",
    )
    return dict(
        对照=values,
        位移模之和相对差=round(ratio, 9),
        范围="同一圆柱试片、网格、中心和半径。有限跨距的连续性只定位候选。检查 P95，削弱峰值可能扩大转折范围。",
    )


from recipes import GENERATORS

def verify(quiet, export=True):
    from cli import main

    workers = set()
    loads = set()
    starts = 0

    def run(*args, code=0):
        nonlocal starts
        result, rc = main([*map(str, args), *(["--安静"] if quiet else [])])
        check(rc == code, "函数复验退出码异常 " + str(result.get("提示", args[0])))
        if "进程" in result:
            workers.add(result["进程"])
            loads.add(result["已开档"])
            starts += result["启动次数"]
            check(result["回位"] and not result["需要恢复"], "后台未完整回位")
        return result

    def generate(name, *flags, code=0):
        return run("函数", D / (GENERATORS[name] + ".cpp"), *flags, code=code)

    def recipe(data):
        return data["函数生成"]["配方文件"]

    def assemble(name, err, params, *flags):
        result = generate(
            name,
            "--明细",
            "--误差",
            err,
            "--参数",
            canonical(params),
            *flags,
            "--样件" if export else "--回装",
        )
        parts = result["部件"]
        check(not result["提示"] and all(not p["交叉对"] for p in result["部件间"]), "函数组装发生穿插")
        for k, item in parts.items():
            check(not item["自交对"] and not item["求值边界边数"], k + " 未闭合或自交")
            check(
                item["回装点位最大误差mm"] < 1e-5 and item["求值外面最大漂移mm"] < 1e-5, k + " 点位偏移"
            )
            check(
                item["生成采样偏差mm"] <= err and item["UV缝边"] > 0 and item["UV面角"] > 0,
                "采样或 UV 异常",
            )
        stats = dict(
            点数=sum(p["求值点"] for p in parts.values()),
            最小顶点采样间距mm=min((p["双向顶点采样最小距离mm"] for p in result["部件间"]), default=None),
            交叉对=0,
            自交对=0,
            回装最大误差mm=max(p["回装点位最大误差mm"] for p in parts.values()),
            函数抽检最大偏差mm=max(p["生成采样偏差mm"] for p in parts.values()),
        )
        if export:
            check(set(result["回读"]) == set(parts) and Path(result["样件"]).is_file(), "样件回读不完整")
            stats.update(样件=result["样件"], 记录=result["记录"])
        return stats, result

    pendant, first = assemble("回澜坠", 0.015, {})
    pendant["扣环与相邻中心线的环绕数绝对值"] = linked(recipe(first))
    bracelet, second = assemble(
        "游环弯镯", 0.025, {"挂位": 1}, "--部件", "弯镯", "--定尺寸", "横半径", "X", 48
    )
    check(second["部件"]["弯镯"]["外面复测点"] * 2 == second["部件"]["弯镯"]["求值点"], "弯镯未加厚")
    loop = meshes(recipe(second))["银游环"]["v"].mean(0)
    check(np.linalg.norm(loop - [23.65, 0, 0]) < 1e-6, "游环未跟随标架")

    pole = dict(控点=[dict(定位={"UV": [0.32, 1]}, 法向=0.04)], 半径=2.5)
    drop, third = assemble("露珠", 0.015, {}, "--定尺寸", "半径", "X", 8, "--加笔", canonical(pole))
    label = third["部件"]["露珠"]
    check(
        label["求值点"] == label["外面复测点"] and abs(label["求值尺寸mm"][0] - 8) < 1e-5,
        "露珠定尺寸或极点回读异常",
    )
    tip = run("放样", recipe(third), "--取点", 0.8, 1)
    check(
        tip["吸附材料点"] == {"UV": [0, 1]} and abs(tip["坐标mm"][2] - 6.04) < 1e-5,
        "顶点未合一或法向位移错误",
    )
    if export:
        mark = third["回读"]["露珠"]
        check(mark["含修前键"] and mark["修前求值摘要"] != mark["求值摘要"], "修前修后对照未保存")
    drop.update(
        反算=third["函数生成"]["定尺寸"], 实宽mm=label["求值尺寸mm"][0], 极点实移mm=tip["累计位移mm"]
    )

    # Mix the native assembly with an ordinary two-section mandrel, no remeshing.
    mandrel = dict(
        部件=[dict(名称="芯轴", 材质="素瓷", 形体=dict(截面=[[-8, 20, 20], [8, 20, 20]], 封口=True))]
    )
    mix = run("放样", recipe(second), "--合件", canonical(mandrel), "--回装")
    check(not mix["提示"] and len(mix["部件间"]) == 6, "普通截面件与函数件混装异常")
    pair = next(p for p in mix["部件间"] if set(p["部件"]) == {"芯轴", "弯镯"})
    check(pair["邻点"]["弯镯"]["层"] == "内面" and pair["双向顶点采样最小距离mm"] > 5, "混装内面定位异常")
    bracelet["混装芯轴采样间距mm"] = pair["双向顶点采样最小距离mm"]

    # Move just one link relative to its neighbours to force a crossing.
    other = generate("回澜坠", "--参数", '{"petal_height":13.6}', "--误差", 0.015, "--配方")
    collision = next(p for p in other["部件"] if p["名称"] == "月环")
    collision["名称"] = "交叉反例"
    bad = run("放样", recipe(first), "--合件", canonical(dict(部件=[collision])), "--样件", code=2)
    hits = sum(p["交叉对"] for p in bad["部件间"])
    check(hits and "未写样件" in bad and "样件" not in bad, "交叉反例未拦截")

    patch = "弧面试片"
    base = generate(patch, "--参数", '{"lift_height":0}', "--重算")
    control = dict(控点=[dict(定位={"UV": [0.5, 0.5]}, 法向=0.6)], 半径=5)
    brush = generate(patch, "--沿用", recipe(base), "--加笔", canonical(control))
    final = generate(patch)
    check(
        not base["函数生成"]["复用编译"]
        and brush["函数生成"]["复用编译"]
        and final["函数生成"]["复用编译"],
        "参数变化未复用编译",
    )
    dense = generate(patch, "--沿用", recipe(brush), "--倍率", 2, "--取点", 0.5, 0.5)
    check(dense["点"] == 12960 and dense["累计位移mm"] == [0, 0, 0.6], "UV 笔加密重放偏移")
    observed = run("放样", recipe(final), "--对照", recipe(brush), "--连续", 0.5, 0.5, 6, "--上限", 2)
    trial = comparison(*(meshes(recipe(r))["弧片"] for r in (base, brush, final)), observed)
    trial.update(
        复测配方={k: recipe(r) for k, r in zip(("底面", "控点", "函数"), (base, brush, final))},
        加密落点=dense["点"],
    )
    bend = dict(定位={"UV": [0.5, 0.5]}, 目标曲率=[0.025, 0.008], 半径=5)
    measured = generate(patch, "--沿用", recipe(base), "--加笔", canonical(bend), "--曲率", 0.5, 0.5, 5)
    trial["曲率笔回装每mm"] = measured["测量"]["原形曲率每mm"]
    check(np.allclose(trial["曲率笔回装每mm"], [0.025, 0.008, 0], atol=2e-6), "函数面曲率笔回装超差")
    scan = run("放样", recipe(final), "--总览", "--索引", "--步距", 0.25, "--上限", 2)
    marks = scan["总览"]["材料点"]
    check(marks and any(pt and "UV" in pt for _, pt, _ in marks), "全局问题未能回指函数 UV")
    trial["总览材料点"] = marks
    check(len(workers) == len(loads) == 1 and starts <= 1, "没有复用一个 Blender")
    detail = dict(
        回澜坠=first,
        游环弯镯=second,
        露珠=third,
        混装=mix,
        曲率笔=measured,
        穿插反例=bad,
        试片连续性=observed,
        试片总览=scan,
        对照=trial,
    )
    folder = CACHE / "cpp-check"
    check(not folder.is_symlink(), "复验目录不能为链接")
    folder.mkdir(exist_ok=True, parents=True)
    report = folder / (digest(detail)[:16] + ".json")
    atomic(report, detail)
    return dict(
        回澜坠=pendant,
        游环弯镯=bracelet,
        露珠=drop,
        交叉反例拦截对=hits,
        弧面试片=trial,
        进程=workers.pop(),
        累计开档=loads.pop(),
        启动次数=starts,
        回位=True,
        记录=str(report),
    )
