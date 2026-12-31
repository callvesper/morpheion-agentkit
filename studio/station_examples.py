"""Analytic specimens that isolate spacing, curvature, and near but inaccessible layers."""

import numpy as np
from morpheion_agentkit.cage import direct
from morpheion_agentkit.core import check


def example(kind, density=1, rotation=0.0):
    check(
        kind in ("弧片", "稀疏", "细筒", "双层", "转折", "开口", "折返"),
        "测站示例请选弧片、稀疏、细筒、双层、转折、开口、折返",
    )
    half = 18 * density
    i = np.arange(-half, half + 1)
    unit = 0.4 / density
    if kind in ("细筒", "折返"):
        n = 40 * density
        theta = np.arange(n) * 2 * np.pi / n
        profile = np.stack((2.4 * np.cos(theta), 2.4 * np.sin(theta)), 1)
        zone = dict(定位=half * n, 半径=3.75, 尺度=[1.8, 2.6, 3.55])
    elif kind == "双层":
        x = i * unit
        top = np.stack((x, np.zeros_like(x)), 1)
        low = np.stack((x[::-1], np.full_like(x, 0.065)), 1)
        profile = np.vstack((top, low))
        zone = dict(定位=half * (len(profile) + 1), 半径=2.9, 尺度=[1.5, 2.0, 2.6])
    elif kind == "转折":
        theta = np.where(i <= 0, 0, np.pi * 0.47)
        profile = np.stack((i * unit * np.cos(theta), i * unit * np.sin(theta)), 1)
        zone = dict(定位=half * (len(profile) + 1) - 1, 半径=3, 尺度=[1.7, 2.1, 2.75])
    else:
        x = i * unit
        profile = np.stack((x, 0.018 * x * x), 1)
        zone = dict(定位=half * (len(profile) + 1), 半径=3.1, 尺度=[1.55, 2.3, 2.95])
        if kind == "稀疏":
            zone["尺度"] = [0.78, 1.25, 2.8]
        if kind == "开口":
            zone.update(定位=half * len(profile) + 2, 半径=1.8, 尺度=[1.1, 1.5])
    n = len(profile)
    x = np.tile(profile[:, 0], len(i))
    y = np.repeat(i * unit, n)
    z = np.tile(profile[:, 1], len(i))
    p = np.stack((x, y, z), 1)
    if rotation:
        a = np.radians(rotation)
        p = p @ np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    faces = []
    for j in range(len(i) - 1):
        for col in range(n if kind in ("细筒", "折返") else n - 1):
            a = j * n + col
            b = j * n + (col + 1) % n
            faces.append([a, b, b + n, a + n])
    if kind == "折返":
        # Put the lowest numbered neighbour around the circumference, not along the axis.
        center = half * n
        order = np.arange(len(p))
        order[0], order[center + 1] = center + 1, 0
        p = p[order]
        faces = np.argsort(order)[faces].tolist()
        zone = dict(定位=center, 半径=5.2, 尺度=[5.0, 5.16])
    return dict(部件=[dict(名称=kind, 光滑=True, 形体=dict(函数面=direct(p, faces)))]), zone


def verify(quiet=True, develop=False, desktop=False, nearby=False):
    from station_cli import run
    from morpheion_agentkit.loft import build
    from morpheion_agentkit.stations import assess

    pid = None
    counts = {}
    verified_windows = 0
    expanded = {}
    false = normal = 0
    rays = 0
    for kind in ("弧片", "细筒", "双层", "转折", "稀疏", "开口"):
        cases = []
        for d, angle in ((1, 0), (1, 39), (2, 19)):
            raw, z = example(kind, d, angle)
            item = raw["部件"][0]
            m = build(item["形体"])[0]
            old = assess(m, None, [z], True)[0]
            report, code = run([(raw, m)], kind, [z], True, True, quiet, develop=develop, nearby=nearby)
            if pid is None:
                pid = report["进程"]
            check(report["进程"] == pid and not report["提示"] and not report["已开档"], "后台或实测异常")
            live = report["测区"][0]
            check(
                old["原测站点号"] == live["原测站点号"] and old["尺度mm"] == live["尺度mm"],
                "回装后改变测站",
            )
            out = live["原网"]
            f, s = out["原窗缺测"], out["沿面缺测"]
            rows = out["逐站"]
            e = out.get("展开", {}).get("缺测", 0)
            if develop:
                item = out["展开"]
                check(
                    item["可测"] + e == len(rows) and item["两者均缺测"] + item["沿面缺测中可展开"] == s,
                    "展开漏计",
                )
                check(
                    [(x["点号"], x["档"]) for x in rows]
                    == [(x["点号"], x["档"]) for x in old["原网"]["逐站"]],
                    "展开改变测站",
                )
                expanded.setdefault(kind, []).append([e, item["急转候选数"], item["沿面缺测中可展开"]])
                if kind != "转折":
                    false += item["急转候选数"]
                    normal += item["可测"]
                    check(not item["急转候选数"], "平顺样本误报急转")
                if kind in ("双层", "细筒", "弧片"):
                    check(not e, "完整面展开缺测")
                if kind == "转折":
                    check(item["沿面缺测中可展开"] > 0 and 82 < item["最大折转度"] < 85, "未测出已知转折")
                if kind == "稀疏" and d == 1:
                    check(e == 39, "截面插值掩盖稀疏")
                if kind == "开口":
                    check(e > 0 and item["缺测原因"].get("截面触及开口"), "开口被错误连接")
            check(code == (2 if f or s or e else 0) and len(rows) == live["项数"], "测站遗漏")
            check(len(report["选区"]) == int(f > 0) + int(s > 0) + int(e > 0), "测站选区遗漏")
            if kind in ("双层", "弧片"):
                check(not f and not s, "完整区域被误报")
            if kind == "双层":
                # The station table only lists a bounded set of example IDs.
                # Independently test all contributors, including the omitted ones.
                from morpheion_agentkit.density import support
                from morpheion_agentkit.landform import Patch
                from region_cli import evaluate

                size = 36 * d + 1
                points, _, meta = evaluate(raw, quiet, part=kind)
                check(meta["进程"] == pid and not meta["已开档"] and meta["回位"], "双层面复算未回位")
                patch = Patch(dict(m, v=points), z["定位"], z["半径"])
                if develop:
                    from morpheion_agentkit.develop import Surface, Sections

                    surface = Surface(patch)
                    for k in live["原测站点号"]:
                        j = int(np.searchsorted(patch.ix, k))
                        axis = patch.p[patch.nbr[j].min()] - patch.p[j]
                        test = Sections(surface, j, axis, max(live["尺度mm"]))
                        for path, _, _, edges, reason in test.traces:
                            check(not reason and path[-1] > max(live["尺度mm"]), "近邻双层展开中断")
                            check(
                                (patch.ix[patch.f[edges // 3]] % (2 * size) < size).all(), "展开路径跨层"
                            )
                            rays += 1
                for row in rows:
                    check(
                        row["球内不连通"] > 0 and row["同侧排除"] == row["原窗另裁"] == 0, "双层取样有误"
                    )
                    j = int(np.searchsorted(patch.ix, row["点号"]))
                    check(patch.ix[j] == row["点号"], "双层测站不符")
                    for local, view in enumerate(("原窗口", "逐站沿面")):
                        ids = patch.ix[support(patch, j, row["半径mm"], bool(local))]
                        check(
                            len(ids) == row[view]["样本数"] and (ids % (2 * size) < size).all(),
                            "采到相邻层",
                        )
                        verified_windows += 1
            elif kind == "细筒":
                check(f > 0 and s == 0 and out["归因"] == {"中心窗裁切": f}, "细筒中心裁切未检出")
            elif kind == "转折":
                check(out["归因"].get("表面转向", 0) > 0 and s > 0, "漏检表面转向")
            elif kind == "稀疏":
                check(
                    (f == s == 39 and out["归因"] == {"点数不足": 39}) if d == 1 else f == s == 0,
                    "密度判断错误",
                )
            elif kind == "开口":
                check(out["归因"].get("触边待判", 0) > 0 and s > 0, "有开口时仍判通过")
            cases.append([f, s])
        counts[kind] = cases
    folding = []
    if nearby:
        for d, angle in ((1, 0), (1, 39), (2, 19)):
            raw, z = example("折返", d, angle)
            m = build(raw["部件"][0]["形体"])[0]
            report, code = run(
                [(raw, m)], "折返", [z], True, True, quiet, nearby=True
            )
            check(code == 2 and report["进程"] == pid and not report["提示"], "折返回装异常")
            result = report["测区"][0]["原网"]
            item = next(v for v in result["逐站"] if v["点号"] == z["定位"] and v["档"] == 1)
            near = item["邻向参考"]
            check(
                item["展开"]["缺测"] == "指定分侧截面未走全"
                and "分侧截面" not in item["展开"]
                and near["指定射线"] == [0, 12]
                and near["偏移格"] == 1
                and all(abs(x - 15) < 0.05 for x in near["偏角度"])
                and all(rec["法向点积"] <= -0.5 for rec in item["中断来源"])
                and all(part["弧长mm"] == 5.16 for part in near["分侧截面"].values()),
                "原方向被替代或邻向错误",
            )
            short = next(v for v in result["逐站"] if v["点号"] == z["定位"] and v["档"] == 0)
            check(("邻向参考" in short) == (d == 1), "折返临界尺度改变")
            folding.append(dict(密度=d, 旋转度=angle, 偏角度=near["偏角度"], 原中断=item["展开"]["中断射线"]))
    views = {}
    if desktop:
        from station_cli import command

        demos = [("转折", 572, 2), ("稀疏", 684, 0)]
        if nearby:
            demos.append(("折返", 720, 2))
        for kind, k, expected in demos:
            flag = "--邻向" if nearby else "--展开"
            item, code = command(["--示例", kind, flag, "--查站", str(k), "0", "--桌面"], False, quiet)
            shot = item["视口"]
            check(
                code == 2
                and item["进程"] == pid
                and shot["源件未变"]
                and shot["选区还原"]
                and shot["截面条数"]["原网"] == expected,
                "测站桌面截面或缺测显示错误",
            )
            views[kind] = shot
    return dict(
        进程=pid,
        **(dict(折返邻向=folding) if nearby else {}),
        **(dict(视口=views) if desktop else {}),
        已开档=0,
        回位=True,
        组数=sum(map(len, counts.values())),
        原窗与沿面缺测=counts,
        同站同尺度=True,
        双层间距mm=0.065,
        未跨层=True,
        **(
            dict(
                展开=dict(
                    缺测与急转及沿面补测=expanded, 平顺可测点档=normal, 误报=false, 双层核验射线=rays
                )
            )
            if develop
            else {}
        ),
        双层逐窗核查数=verified_windows,
    )
