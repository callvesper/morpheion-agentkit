"""Portable, synthetic hinge tracks, including three deliberately wrong shapes."""

import numpy as np

from storage import canonical


def specimen(kind, steps, count, degrees):
    axial = np.linspace(-64.0, 64.0, steps + 1)
    s = np.repeat(axial, count)
    phi = np.tile(2 * np.pi * (np.arange(count) + 0.19) / count, len(axial))
    x = 9.0 * np.cos(phi)
    d = 10.0 * np.sin(phi)
    i = np.arange(steps * count)
    j = i // count * count + (i + 1) % count
    tri = np.vstack((np.column_stack((i, i + count, j)), np.column_stack((j, i + count, j + count))))
    frames = []
    chains = []
    for a in degrees:
        h = np.deg2rad(a / 2.0)
        c, k = np.cos(h), np.sin(h)
        # The same endpoint motion can be carried by very different material bands.
        span = 12.4 if kind == "reference" else 12.0
        u = np.clip(0.5 + 0.5 * s / (49.0 if kind == "pipe" else span), 0, 1)
        w = 2 * u * u * (3 - 2 * u) - 1
        l = s * c - k * w * d
        y = d * c + k * w * s
        if kind == "pipe":
            l = s * np.cos(w * h) - d * np.sin(w * h)
            y = d * np.cos(w * h) + s * np.sin(w * h)
        elif kind == "collapse":
            y -= d * k * np.exp(-(((s - 23.0) / 10.0) ** 2)) * 0.68 * c
            l += d * k * np.exp(-(((s - 23.0) / 10.0) ** 2)) * 0.68 * k
        elif kind == "flat":
            strength = (
                np.clip((18.0 - abs(l)) / 7.0, 0.0, 1.0)
                * np.clip(-d / 7.0, 0.0, 1.0)
                * min(a / 80.0, 1.0)
            )
            y += strength * (d * c - y)
        frames.append(np.column_stack((x, l, y)))
        chains.append([[0.0, -56 * c, 56 * k], [0.0, 0.0, 0.0], [0.0, 56 * c, 56 * k]])
    return dict(
        v=np.stack(frames),
        f=tri,
        j=np.array(chains),
        time=degrees,
        inner=(d > 0.0) & (abs(s) < 37.0),
        outer=d <= 0.0,
        fold=(d > 0.0) & (abs(s) < 13.0),
    )


def sample(folder):
    degrees = [0, 45, 90, 110]
    config = dict(
        名称="折口与外缘",
        运动方式="搭盖",
        参照="参照",
        姿势=[str(v) + "°" for v in degrees],
        取向="屈曲",
        静止内向=[0, 0, 1],
        半径mm=52.0,
        偏移mm=[-3.0, 0.0, 3.0],
        站位mm=list(range(-42, 43)),
        内褶框mm=[-8.0, 8.0, 0.0, 35.0],
        弦半跨mm=9.0,
        测厚站mm=[-23.0, 23.0],
        测厚跨界mm=2.0,
        判形姿势=["90°", "110°"],
        分区=dict(搭盖区="inner", 外露区="outer", 压褶区="fold", 折线mm=0.0),
        限值=dict(厚度保留下限=0.85, 过渡宽差mm=4.0, 弦高损失mm=1.0, 交点差mm=3.0, 折返量差mm=2.0),
    )
    samples = []
    for name, kind in [
        ("参照", "reference"),
        ("正例", "fold"),
        ("弯管", "pipe"),
        ("塌陷", "collapse"),
        ("过平", "flat"),
    ]:
        spec = specimen(kind, 64 if not samples else 48, 24 if not samples else 20, degrees)
        np.savez(folder / (kind + ".npz"), **spec)
        samples.append(dict(名=name, 数据=kind + ".npz", 时刻=degrees))
    for filename, items in [("audit", samples[:2]), ("negative", samples[:1] + samples[2:])]:
        (folder / (filename + ".json")).write_text(canonical(dict(config, 样本=items)) + "\n")
