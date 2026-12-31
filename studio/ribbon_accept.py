"""Independent curved-sheet coupon with a short ridge."""

import numpy as np
from morpheion_agentkit.cage import Cage


def specimen(size=51, phi=0.0, amplitude=0.32):
    t = np.linspace(-20, 20, size)
    x, y = np.meshgrid(t, t)
    x = x.ravel()
    y = y.ravel()
    z = -(0.005 * x * x + 0.01 * y * y) + amplitude * np.exp(-((x / 1.4) ** 2) - (y / 5) ** 2)
    c, s = np.cos(np.deg2rad(phi)), np.sin(np.deg2rad(phi))
    cage = Cage("曲带")
    cage.add(np.column_stack([x * c - y * s, x * s + y * c, z]))
    cage.label("顶")
    for i in range(size - 1):
        for j in range(size - 1):
            k = i * size + j
            cage.face([k, k + 1, k + 1 + size, k + size])
    source = dict(部件=[cage.recipe(False)[0]])
    op = dict(
        精修="曲带",
        定位=size * size // 2,
        半径=11.0,
        横向=[float(c), float(s), 0],
        带宽=10.0,
        平顺尺度=[2.0, 1.2],
        强度=0.8,
        保持体量=True,
    )
    return source, [op, "撤回", "恢复"]


def verify(quiet):
    from morpheion_agentkit.core import check
    from series_cli import run

    doc, ops = specimen()
    result, code = run(doc, ops, live=True, verbose=True, quiet=quiet)
    check(
        not code
        and result["重放一致"]
        and result["回位"]
        and not result["提示"]
        and not result["未过"]
        and result["静区峰移mm"] == 0
        and result["操作数"] == 3
        and result["回装峰差mm"] < 0.001,
        "曲带回装或重放失败",
    )
    row = result["逐笔"][0]
    check(
        row["曲带前"]["变化率均方根"] > row["曲带后"]["变化率均方根"]
        and row["曲带前"]["变化率峰值"] > row["曲带后"]["变化率峰值"]
        and abs(row["净扫量mm3"]) < 1.0e-7,
        "曲率变化率或净扫量未过",
    )
    return dict(
        进程=result["进程"],
        回位=True,
        已开档=0,
        重放一致=True,
        影响点=result["影响点"],
        回装峰差mm=result["回装峰差mm"],
        净扫量mm3=row["净扫量mm3"],
        前=row["曲带前"],
        后=row["曲带后"],
    )
