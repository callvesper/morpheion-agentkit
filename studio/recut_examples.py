"""Small material-case fixtures. Coordinates and dimensions are in millimetres."""

import math


def ease_example():
    guide = []
    for j in range(13):
        row = []
        z = 84.0 - 7.0 * j
        for i in range(19):
            angle = (i - 9) * math.pi / 18.0
            radius = 23.0 + 0.125 * (84.0 - z)
            row.append([round(radius * math.sin(angle), 7), round(-radius * math.cos(angle), 7), z])
        guide.append(row)
    spec = dict(名称="改量半筒", 厚度mm=0.32, 裁片=[dict(名称="弧面", 引导=guide, 加密=[2, 2], 固定行=1)])
    old = []
    new = []
    for z in range(0, 85, 6):
        before = []
        after = []
        for i in range(36):
            angle = i * math.pi / 18.0
            radius = 19.0 + 0.125 * (84.0 - z)
            before.append(radius)
            after.append(
                round(
                    radius
                    + 5.0 * math.exp(-(((z - 42.0) / 14.0) ** 2)) * (0.65 + 0.35 * math.cos(2.0 * angle)),
                    7,
                )
            )
        old.append(before)
        new.append(after)
    params = dict(
        原点=[0.0, 0.0, 0.0],
        轴=[0.0, 0.0, 1.0],
        首向=[0.0, -1.0, 0.0],
        高度mm=list(range(0, 85, 6)),
        原半径mm=old,
        新半径mm=new,
        限移mm=6.0,
        过渡mm=[16.0, 14.0],
        轴向落差mm=1.2,
        周向落差mm=0.75,
        圆顺步=3,
    )
    return spec, params


def face_example():
    guide = [[[float(x), float(y), 0.0] for x in (-30, -10, 10, 30)] for y in (30, 10, -10, -30)]
    spec = dict(名称="面间保护", 厚度mm=0.35, 裁片=[dict(名称="罩片", 引导=guide, 固定行=1)])
    points = [[0.0, 0.0, -13.0]]
    faces = []
    n = 20
    for j in range(1, 10):
        t = j * math.pi / 10.0
        for i in range(n):
            a = i * 2.0 * math.pi / n
            points.append(
                [8.0 * math.sin(t) * math.cos(a), 8.0 * math.sin(t) * math.sin(a), -5.0 - 8.0 * math.cos(t)]
            )
            k = 1 + (j - 1) * n + i
            h = 1 + (j - 1) * n + (i + 1) % n
            if j == 1:
                faces.append([0, h, k])
            else:
                faces.extend([[k - n, h - n, h], [k - n, h, k]])
    for i in range(n):
        faces.append([len(points) - n + i, len(points) - n + (i + 1) % n, len(points)])
    points.append([0.0, 0.0, 3.0])
    return spec, dict(
        承载点mm=points, 三角=faces, 间隙mm=1.2, 扩散半径mm=42.0, 限移mm=12.0, 细分级数=6, 迭代=18
    )
