"""Independent curved quad fixtures for the joint brush. All lengths in mm."""

import numpy as np

from morpheion_agentkit.cage import Cage


def specimen(n=81, angle=0.0, skew=1.0, bend=1.0, uneven=True):
    """Same physical handles across density and rigid rotation, even with nonuniform spacing."""
    d = np.linspace(-20, 20, n)
    if uneven:
        d = d + 0.42 * 4 * np.sin(d / 4)
    u, v = [x.ravel() for x in np.meshgrid(d, d)]
    x, y = u + skew * v, v
    z = bend * (x * x / 70 - y * y / 112 + x * y / 240)
    c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
    p = np.column_stack((c * x - s * y, s * x + c * y, z))
    cage = Cage("曲面")
    cage.add(p)
    for i in range(n - 1):
        for j in range(n - 1):
            k = i * n + j
            cage.face([k, k + 1, k + n + 1, k + n])
    controls = [
        dict(定位=(n // 2 + i * (n // 10)) * n + n // 2 + j * (n // 10), 位移=[0.0, 0.0, 1.0])
        for i in (-1, 1)
        for j in (-1, 1)
    ]
    return cage.recipe(False)[0], dict(半径=10.0, 控点=controls)


def run(verbose=False, quiet=False):
    """Use the user-facing search and the installed Blender add-on on the same fixture."""
    from pathlib import Path

    from adaptive_cli import run as adapt
    from batch_accept import gauges, trial
    from morpheion_agentkit.adaptive import Trial
    from morpheion_agentkit.banding import compare
    from morpheion_agentkit.core import check
    from morpheion_agentkit.loft import build
    from loft_payload import publish, read
    from plugin_build import build as package
    from region_cli import evaluate
    from session_client import study
    from storage import digest

    package()
    meta = {}
    rows = []

    def track(r):
        check(r["进程"] == meta.get("进程", r["进程"]) and r["已开档"] == 0 and r["回位"], "后台变化")
        meta.update(进程=r["进程"], 已开档=0, 回位=True)

    def real(raw):
        p, f, info = evaluate(raw, quiet)
        track(info)
        return p, f, info

    for n, turn, skew in ((81, 0, 0.6), (81, 33, 0.6), (161, 0, 0.6), (81, 0, 1.0)):
        part, pen = specimen(n, turn, skew)
        raw = dict(部件=[part])
        windows = gauges(turn)
        result, rc = adapt(raw, pen, windows=windows, live=True, verbose=True, quiet=quiet)
        check(rc == 0, "曲面试算未过 " + str(result.get("拒绝")))
        track(result)
        live = result["回装"]
        check(live["静区峰移mm"] == 0 and live["最大目标误差mm"] < 1e-5, "静区或控点发生漂移")
        new = result["选择"]
        old = result["原笔"]
        check("折角" in old["超限"] and "主伸缩" in old["超限"], "未复现斜网误判")
        check(new["折角差度"] < 0.1 * old["折角差度"] and not new["超限"], "折角改善不足")
        check(new["参数"]["半径"] <= pen["半径"] and new["过冲比"] < 0.001, "半径越界或过冲")
        # At higher skew/density the legacy edit may actually invert triangles.
        # Keep it as a numerical control instead of installing invalid geometry.
        mesh = build(part["形体"])[0]
        brush = Trial(mesh, pen)
        _, before, _ = brush.solve(old["参数"], old=True)
        full = brush.expanded(before)
        bad = compare(full, mesh["f"], windows, (mesh["v"], mesh["f"]))[0]
        check(not bad["缺测"], "原笔缺测")

        def bands(row):
            return [row[k]["新增"]["峰值度每mm"] for k in ("横带", "竖带")]

        prev = bands(bad)
        latest = bands(result["格纹"][0])
        check(max(latest) < 0.15 * max(prev), "曲面格纹改善不足")
        rows.append(
            dict(
                格数=n,
                旋转度=turn,
                剪切=skew,
                试算数=result["试算数"],
                合格数=result["合格数"],
                参数=new["参数"],
                原笔折角差度=old["折角差度"],
                试算折角差度=live["实测"][0]["折角差度"],
                最大目标误差mm=live["最大目标误差mm"],
                原笔格纹=prev,
                试算格纹=latest,
                目检=result.get("目检"),
            )
        )
        if len(rows) == 1:
            base = real(raw)
            previous = real(trial(part, pen))
            check(
                np.linalg.norm(previous[0] - full, axis=1).max() < 0.00001 and previous[2]["提示"],
                "原笔回读不一致",
            )
            old_live = compare(*previous[:2], windows, base[:2])[0]
            check(
                not old_live["缺测"] and max(abs(np.subtract(prev, bands(old_live)))) < 0.01,
                "原笔格纹回读不同",
            )
            output = read(Path(result["配方"]).stem)
            after = real(output)
            tested, session = study(dict(配方=raw, 笔=pen), "安装包自适应", quiet)
            track(dict(**session, 回位=tested["回位"]))
            check(
                tested.pop("点摘要") == digest(after[0].tolist()) and tested["参数"] == new["参数"],
                "插件与座舱不一致",
            )
            check(tested.pop("格纹点号") == result["选区"][0]["点号"], "格纹选区与座舱不一致")
            meta.update(
                格纹选区一致=True,
                插件=tested,
                原笔回读格纹=bands(old_live),
                起点=str(publish(raw)),
                试算配方=result["配方"],
                笔=pen,
            )
    a, b = rows[:2]
    check(
        max(abs(np.subtract(a["试算格纹"], b["试算格纹"]))) < 0.002
        and abs(a["试算折角差度"] - b["试算折角差度"]) < 0.002,
        "旋转后笔迹不一致",
    )
    severe, pen = specimen(skew=1.75)
    refused, status = adapt(dict(部件=[severe]), pen)
    check(
        status == 2 and "配方" not in refused and not refused["合格数"] and "折角" in refused["拒绝"],
        "极斜反例误放行",
    )
    # The extra candidate must beat a feasible alternative on the same
    # non-character patch. Verify the actual installed plugin and its undo.
    pin_rows = []
    for rotation in (0, 33):
        part, pen = anchored(rotation)
        doc = dict(部件=[part])
        report, rc = adapt(doc, pen, live=True, verbose=True, quiet=quiet)
        check(not rc and report["选择"]["参数"]["叠加"] == "缓冲", "保护邻域未选中")
        track(report)
        prev = min(
            (r for r in report["逐案"] if not r["超限"] and r["参数"]["叠加"] != "缓冲"),
            key=lambda r: r["代价"],
        )
        measured = report["回装"]
        check(
            not measured["超限"] and measured["保护峰移mm"] == measured["静区峰移mm"] == 0, "保护点或静区偏移"
        )
        check(
            all(
                r["折角差度"] < prev["折角差度"]
                and r["曲率差每mm"] < prev["曲率差每mm"]
                and len(r["保护邻圈"]) == 2
                for r in measured["实测"]
            ),
            "保护邻圈未改善或缺测",
        )
        pin_rows.append(max(r["折角差度"] for r in measured["实测"]))
        if not rotation:
            installed, session = study(dict(配方=doc, 笔=pen), "安装包自适应", quiet)
            track(dict(**session, 回位=installed["回位"]))
            new_mesh = real(read(Path(report["配方"]).stem))
            check(
                installed["点摘要"] == digest(new_mesh[0].tolist()) and installed["撤回一致"],
                "缓冲笔安装包回读不一致",
            )
            meta.update(缓冲笔撤回=True)
    check(abs(pin_rows[0] - pin_rows[1]) < 0.005, "保护点旋转差异")
    meta.update(有保护折角度=pin_rows)
    if not verbose:
        for key in ("起点", "笔", "试算配方"):
            meta.pop(key)
    return dict(
        **meta,
        档数=len(rows),
        拒绝极斜=True,
        静区峰移mm=0.0,
        口径="原笔按原面片算法离线算，首档另作 Blender 回读。新笔全档回读，格纹为新增横竖带度/mm。",
        曲面=rows
        if verbose
        else [
            dict(
                格数=r["格数"],
                旋转度=r["旋转度"],
                剪切=r["剪切"],
                折角前后度=[r["原笔折角差度"], r["试算折角差度"]],
                格纹前后峰值=[max(r["原笔格纹"]), max(r["试算格纹"])],
            )
            for r in rows
        ],
    )


def anchored(angle=0, n=61, skew=0.3):
    """Two different clearances on a skew saddle, with fixed target positions."""
    part, _ = specimen(n, angle, skew, 0.8, False)

    def point(x, y):
        scale = (n - 1) / 40
        return (n // 2 + round(y * scale)) * n + n // 2 + round(x * scale)

    return part, dict(
        半径=15,
        控点=[dict(定位=point(x, y), 位移=[0.0, 0.0, 0.5]) for x in (-4, 4) for y in (-4, 4)],
        保护=[point(-8, -2), point(0, 11)],
    )
