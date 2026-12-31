"""No asset dependency. Exercise a four-handle push on a planar quad patch."""

import numpy as np
from morpheion_agentkit.banding import compare
from morpheion_agentkit.cage import Cage
from morpheion_agentkit.core import check
from morpheion_agentkit.loft import build
from loft_payload import publish
from region_cli import evaluate


def sheet(n=81, turn=0.0):
    d = np.linspace(-20, 20, n)
    a = np.deg2rad(turn)
    u, v = [p.ravel() for p in np.meshgrid(d, d)]
    p = np.column_stack((np.cos(a) * u - np.sin(a) * v, np.sin(a) * u + np.cos(a) * v, np.zeros(n * n)))
    c = Cage("试片")
    c.add(p)
    for i in range(n - 1):
        for j in range(n - 1):
            k = i * n + j
            c.face([k, k + 1, k + n + 1, k + n])
    return c.recipe(False)[0]


def pen(n=81):
    grid = np.arange(n * n).reshape(n, n)
    controls = []
    for i in (-1, 1):
        for j in (-1, 1):
            k = int(grid[n // 2 + i * (n // 10), n // 2 + j * (n // 10)])
            controls.append(dict(定位=k, 位移=[0.0, 0.0, 1.0]))
    return dict(控点=controls, 半径=10.0)


def gauges(turn=0.0):
    return [dict(名称="中心", 视图="俯", 半径=7, 中心=[0, 0], 尺度=0.45, 转角=turn, 新增限值=2.0)]


def trial(part, brush):
    return dict(部件=[dict(part, 形体=dict(part["形体"], 修形=[brush]))])


def readings(p, f, n, base, angle):
    d = compare(p, f, gauges(angle), base)[0]
    check(not d["缺测"], "四点试片漏测")
    # (9,4) and (8,7) both lie 5 mm from the (4,4) handle.
    values = p[:, 2].reshape(n, n)
    i = (n - 1) // 40
    pair = values[[24 * i, 27 * i], [29 * i, 28 * i]]
    return dict(
        横竖窄带度每mm=[d[k]["新增"]["峰值度每mm"] for k in ("横带", "竖带")],
        等半径点mm=pair.round(7).tolist(),
        超限=d.get("超限", []),
    )


def run(verbose=False, quiet=False, picture=False):
    meta = {}
    report = []

    def live(raw):
        p, f, info = evaluate(raw, quiet)
        check(
            info["回位"] and info["已开档"] == 0 and meta.get("进程", info["进程"]) == info["进程"],
            "批量复验后台变化",
        )
        meta.update(进程=info["进程"], 已开档=0, 回位=True)
        return p, f, info["提示"]

    for n, angle in ((81, 0.0), (161, 0.0), (81, 33.0)):
        patch = sheet(n, angle)
        base = live(dict(部件=[patch]))[:2]
        ctrl = pen(n)
        models = [trial(patch, dict(ctrl, 距离="网格")), trial(patch, ctrl)]
        results = []
        for i, doc in enumerate(models):
            p, f, hints = live(doc)
            stats = readings(p, f, n, base, angle)
            expected, detail = build(doc["部件"][0]["形体"])
            delta = float(np.linalg.norm(p - expected["v"], axis=1).max())
            check(delta < 0.00001, "点号或回装位置变化")
            info = detail["修形"][0]
            check(info["最大目标误差mm"] < 1.0e-7, "控点超差")
            check(abs(p[:, 2].max() - 1) < 0.005, "四点试片过冲")
            stats.update(求值峰差mm=round(delta, 8), 提示=hints, 距离=info["距离"])
            if i:
                check(not hints and not stats["超限"], "面片笔产生新折角或格纹")
            else:
                check(len(stats["超限"]) == 2, "未复现旧网格纹")
            results.append(stats)
        a, b = results
        check(
            abs(np.diff(a["等半径点mm"])[0]) > 0.1 and abs(np.diff(b["等半径点mm"])[0]) < 0.001,
            "等半径偏差异常",
        )
        check(max(b["横竖窄带度每mm"]) < 0.15 * min(a["横竖窄带度每mm"]), "窄带改善不足")
        if not report:
            meta.update(前后配方=[str(publish(doc)) for doc in models])
        report.append(dict(格数=n, 转角=angle, 原笔=a, 面片=b))
    if picture:
        from loft_cli import command

        first, last = meta["前后配方"]
        photo, rc = command(
            [
                "放样",
                last,
                "--对照",
                first,
                "--定窗",
                "0",
                "0",
                ".5",
                "30",
                "--视角",
                "[[0,52,16]]",
                "--斑马",
                "--曝光",
                "-0.5",
                "--出图",
            ],
            None,
            False,
            quiet,
        )
        check(
            not rc and photo.get("回位") and not photo["提示"] and photo["进程"] == meta["进程"],
            "试片出图异常",
        )
        meta.update(图片=photo["图片"], 记录=photo["记录"])
    if not verbose:
        meta.pop("前后配方")
        return dict(
            **meta,
            档数=len(report),
            四点横竖窄带度每mm=[
                dict(
                    密度=x["格数"],
                    旋转=x["转角"],
                    旧=x["原笔"]["横竖窄带度每mm"],
                    新=x["面片"]["横竖窄带度每mm"],
                )
                for x in report
            ],
            旧笔过线=len(report),
            面片过线=0,
        )
    return dict(
        **meta,
        档数=len(report),
        四点对照=report,
        范围="测试平面四点同移、两档密度及旋转。旧笔的转角警告用于确认能复现缺陷。",
    )
