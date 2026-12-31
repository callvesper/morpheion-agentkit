"""Diagnostic plots of numeric projection grids. No rendering, artwork or image input."""

from base64 import b64encode
from html import escape
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

import numpy as np

from morpheion_agentkit.core import check
from storage import sha
from storage import atomic, digest
from session_client import CACHE

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
LIGHT = "#17293c"
DIM = "#576c81"
TITLE = "#113446"
RED = "#a42f35"


def png_url(image):
    """Lossless RGB tiles for an SVG heat map. Every pixel comes from the numerical report."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    h, w, _ = image.shape
    rows = b"".join(b"\0" + r.tobytes() for r in image)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + b64encode(data).decode()


def array(rows):
    return np.array([[ALPHABET.find(x) for x in row] for row in rows])


def tiles(data):
    d, score, normal = map(lambda key: array(data[key]), ("深度", "异常", "法向"))
    depth = d / 63
    shade = normal / 63

    def rgb(t, stops):
        i, c = zip(*stops)
        return np.stack([np.interp(t, i, channel) for channel in zip(*c)], axis=-1).astype(np.uint8)

    # A fixed normal component and a depth ramp. This encodes shape independently of materials.
    left = rgb(
        0.27 * (1 - depth) + 0.73 * shade,
        [(0, (31, 47, 72)), (0.5, (102, 146, 167)), (1, (221, 236, 227))],
    )
    right = rgb(
        score,
        [
            (-1, (255, 255, 255)),
            (0, (177, 186, 195)),
            (1, (37, 85, 99)),
            (16, (101, 180, 183)),
            (17, (250, 201, 100)),
            (25, (235, 133, 66)),
            (36, (203, 54, 53)),
            (63, (105, 14, 58)),
        ],
    )
    left[d < 0] = right[d < 0] = [244, 247, 249]
    return png_url(left), png_url(right)


def svg(o, q):
    order = [k for k in ("正", "正X", "俯", "背", "负X", "仰") if k in o["分视图"]]
    n = len(order)
    rows = (n + 2) // 3
    cw = 548
    rowh = 407 if n > 2 else 565
    columns = min(n, 3)
    tw = 3 * cw // columns
    width = 3 * cw + 80
    top = 155
    footer = top + rows * rowh + 23
    issues = o["问题区"]
    bands = o.get("连续带", [])
    table = max(3, len(issues), len(bands))
    height = footer + table * 35 + 207
    title = "几何总览"
    doc = [
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        '<g font-family="Source Han Mono SC, Noto Sans CJK SC, sans-serif">',
    ]

    def text(x, y, s, size=18, color=LIGHT, bold=False):
        doc.append(
            f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{700 if bold else 400}">{escape(str(s))}</text>'
        )

    def rect(x, y, w, h, color):
        doc.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{color}"/>')

    def fmt(p):
        return "   ".join(f"{v:.2f}" for v in p)

    text(42, 54, title, 36, TITLE, True)
    label = q.get("对象") or o.get("对象", "")
    text(
        245,
        50,
        f"{str(label)[:28]}    " + (f"F{q['帧']:g}   " if "帧" in q else "") + q.get("表情", ""),
        23,
        TITLE,
    )
    text(
        43,
        94,
        f"每格 {o['步距mm']:.3f} mm    轴向半跨 {o['正轴半跨mm'][0]:.2f} / {o['正轴半跨mm'][1]:.2f} mm    三角面 {o['三角面数']:,}    可测面面积占全件 {o['可测面面积占全件']:.1%}",
        19,
    )
    text(43, 128, "左图显示深度、几何法向与连续带，右图显示超限位置。白色无交，灰色缺覆盖。", 18, DIM)
    for i, (name, col) in enumerate(
        (("未超", "#377e89"), ("1×", "#fac964"), ("2×", "#eb8542"), ("5×", "#cb3635"), ("重", "#690e3a"))
    ):
        xx = 1145 + i * 103
        rect(xx, 106, 24, 24, col)
        text(xx + 32, 126, name, 17)
    # Same millimetres per plotted unit in every direction.
    ww = max(o["分视图"][k]["视野mm"][0] for k in order)
    hh = max(o["分视图"][k]["视野mm"][1] for k in order)
    scale = min((tw / 2 - 28) / ww, (rowh - 96) / hh)
    for ix, key in enumerate(order):
        v = o["分视图"][key]
        u0 = 40 + (ix % columns) * tw
        v0 = top + (ix // columns) * rowh
        rect(u0, v0, tw - 12, rowh - 12, "#f4f7f9")
        text(u0 + 18, v0 + 33, key, 23, TITLE, True)
        text(
            u0 + 102, v0 + 32, f"可测 {v['可测点']:,} / {v['命中点']:,}    超限 {v['超限点']:,}", 17, DIM
        )
        shape = v["图"]
        w, h = np.asarray(v["视野mm"]) * scale
        cy = v0 + (rowh - 12) / 2 + 7
        for side, url in enumerate(tiles(shape)):
            cx = u0 + (tw - 12) * (0.25 + 0.5 * side)
            doc.append(
                f'<image x="{cx - w / 2}" y="{cy - h / 2}" width="{w}" height="{h}" preserveAspectRatio="none" xlink:href="{url}"/>'
            )
            labels = []

            def project(point):
                a = np.subtract(point, o["原点mm"]) * scale
                return float(cx + a @ v["横轴"]), float(cy - a @ v["纵轴"])

            def pin(point, label, colour, leader=False):
                x, y = project(point)
                opts = [(x, y)] if not leader else []
                for radius in (20, 30, 40, 52):
                    for angle in (0, -1, 1, 3.14, -2, 2, 1.57, -1.57):
                        opts.append((x + radius * np.cos(angle), y + radius * np.sin(angle)))
                for lx, ly in opts:
                    if (
                        cx - tw / 4 + 17 < lx < cx + tw / 4 - 17
                        and v0 + 47 < ly < v0 + rowh - 49
                        and all(np.hypot(lx - a, ly - b) > 25 for a, b in labels)
                    ):
                        break
                labels.append((lx, ly))
                doc.append(f'<path d="M{x},{y}L{lx},{ly}" stroke="#ffffff" stroke-width="3"/>')
                doc.append(f'<path d="M{x},{y}L{lx},{ly}" stroke="{colour}" stroke-width="1.3"/>')
                doc.append(
                    f'<circle cx="{lx}" cy="{ly}" r="11" fill="{colour}" stroke="#ffffff" stroke-width="1.7"/>'
                )
                doc.append(
                    f'<text x="{lx}" y="{ly + 4.6}" text-anchor="middle" font-size="13" font-weight="700" fill="white">{escape(str(label))}</text>'
                )

            if not side:
                for band in bands:
                    if band["视图"] != key:
                        continue
                    coords = " ".join(
                        f"{px:.2f},{py:.2f}"
                        for px, py in map(project, band.get("轨迹mm", band["起止mm"]))
                    )
                    doc.append(
                        f'<polyline points="{coords}" fill="none" stroke="#ffffff" stroke-width="4"/>'
                    )
                    doc.append(
                        f'<polyline points="{coords}" fill="none" stroke="#185496" stroke-width="2"/>'
                    )
                    pin(band["中点mm"], band["编号"], "#185496", True)
            if side:
                for a in issues:
                    if a["视图"] != key:
                        continue
                    pin(a["位置mm"], a["编号"], "#492136")
        limits = shape["深度范围mm"]
        if limits:
            text(
                u0 + 18, v0 + rowh - 28, f"中心平面起算   {limits[0]:.2f} 至 {limits[1]:.2f} mm", 15, DIM
            )

    def stripe(y, x, w):
        rect(x, y - 24, w, 32, "#f3f7f8")

    text(44, footer + 22, "连续转折带", 23, "#185496", True)
    text(245, footer + 22, "宽表示双尺度复现。角度比较中心坡度与两侧平均坡度", 17, DIM)
    text(888, footer + 22, "局部候选", 23, "#492136", True)
    text(1054, footer + 22, "位置为各方向的几何首交。眼、唇和褶皱需另核。", 17, DIM)
    for x, label in zip(
        (48, 117, 208, 363, 511, 650), ("编号", "方向", "投影长度", "角差中位", "对侧同窗", "未挡 / 采样")
    ):
        text(x, footer + 65, label, 17, DIM)
    for x, label in zip(
        (892, 956, 1032, 1366, 1558), ("编号", "方向", "位置 X / Y / Z  (mm)", "主项", "超限倍数")
    ):
        text(x, footer + 65, label, 17, DIM)
    for i, r in enumerate(bands):
        y = footer + 103 + 35 * i
        if i % 2 == 0:
            stripe(y, 40, 813)
        paired = r.get("对侧同窗", {}).get("斜率转角中位度")
        value = f"{paired:.2f}°" if paired is not None else "—"
        mask = r.get("遮挡")
        seen = f"{mask['未挡']} / {mask['采样']}" if mask else "未测"
        for x, s in zip(
            (48, 117, 208, 363, 511, 650),
            (
                r["编号"],
                r["视图"] + (" 宽" if "窄跨复现" in r else ""),
                f"{r['投影长度mm']:.2f} mm",
                f"{r['斜率转角中位度']:.2f}°",
                value,
                seen,
            ),
        ):
            text(x, y, s, 17, "#185496" if x == 48 else LIGHT)
    for i, r in enumerate(issues):
        y = footer + 103 + 35 * i
        if i % 2 == 0:
            stripe(y, 884, 793)
        field = r["主项"]
        label = {"切向差度": "切向", "接续差mm": "接续", "曲率差每mm": "曲率"}[field]
        unit = {"切向差度": "°", "接续差mm": " mm", "曲率差每mm": "/mm"}[field]
        val = f"{label} {r[field]:.3f}{unit}"
        for x, s in zip(
            (892, 956, 1032, 1366, 1558),
            (r["编号"], r["视图"], fmt(r["位置mm"]), val, f"{r['超限倍数']:.2f}×"),
        ):
            text(x, y, s, 16, RED if x == 1558 else LIGHT)
    if not issues:
        text(
            893,
            footer + 103,
            "有效截线未超限"
            if any(v["可测点"] for v in o["分视图"].values())
            else "没有完整双跨截线，无法判断",
            18,
        )
    if not bands:
        text(47, footer + 103, "未检出达到跨度要求的连续转折带", 18)
    layers = " / ".join(q.get("遮挡", []))
    note = "遮挡按 " + layers + " 的实体几何计算，未计透明度。" if layers else "未计算外层遮挡。"
    text(
        45,
        height - 77,
        note
        + "对侧同窗只比较正负 X 两侧相同 Y、Z 的截线。常规带角基准 "
        + f"{o.get('带角阈值度', 7):g}°。",
        17,
        DIM,
    )
    t = o["阈值"]
    text(
        45,
        height - 46,
        f"筛查阈值   {t['接续差mm']:g} mm   /   {t['切向差度']:g}°   /   {t['曲率差每mm']:g} mm⁻¹      扫描范围   {fmt(o['范围mm'][0])}    →    {fmt(o['范围mm'][1])}  mm",
        17,
        DIM,
    )
    doc.append("</g></svg>")
    return "\n".join(doc)


def save(o, q, source):
    tag = digest([source, q, o, sha(Path(__file__))])
    folder = CACHE / "charts" / tag[:16]
    check(not folder.is_symlink() and not folder.parent.is_symlink(), "总览目录不能为链接")
    folder.mkdir(parents=True, exist_ok=True)
    record = folder / "overview.json"
    with tempfile.TemporaryDirectory(dir=folder) as d:
        path = Path(d) / "overview.svg"
        path.write_text(svg(o, q))
        target = folder / path.name
        os.replace(path, target)
        checks = {target.name: sha(target)}
        renderer = shutil.which("rsvg-convert")
        if renderer:
            image = path.with_suffix(".png")
            subprocess.run([renderer, "-o", str(image), str(target)], check=True)
            os.replace(image, folder / image.name)
            target = folder / image.name
            checks[target.name] = sha(target)
        atomic(
            record,
            dict(
                pixel_provenance="FITTED",
                来源="求值三角面正交深度、几何法向与截线数据图",
                编号=tag,
                输入=q,
                源=source,
                sha256=checks,
                测量=o,
            ),
        )
    return dict(问题图=str(target), 图记录=str(record))
