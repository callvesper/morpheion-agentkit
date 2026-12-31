"""按相同的圆窗比例绘制未经拟合的截面。"""

from html import escape
import math
from overlap_plot import stroke

INK = "#203348"
MUTED = "#586c7f"
ACCENT = "#007772"
RED = "#cf3729"


def panel(cfg, row, data):
    n = len(data)
    offsets = cfg["偏移mm"]
    w, h = max(744, 366 * n + 36), 180 + 361 * len(offsets)
    r = cfg["半径mm"]
    scale = 151 / r
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="Source Han Sans SC, sans-serif">',
        '<rect width="100%" height="100%" fill="#f6f8fa"/>',
    ]

    def text(x, y, msg, size=17, color=INK, align="middle", weight=400):
        out.append(
            f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" fill="{color}" font-weight="{weight}">{escape(msg)}</text>'
        )

    text(26, 39, cfg["名称"] + "   /   " + row["姿势"], 23, INK, "start", 650)
    what = "屈曲面，向上为内侧" if cfg["取向"] == "屈曲" else "固定面，向右为横向"
    if "横轴转角度" in row:
        what = "相对初始剖面绕横轴转动"
    text(
        26,
        70,
        f"{what}　·　半径 {r:g} mm　·　红圈标严格交点"
        + ("　·　虚线为内褶框" if "内褶框mm" in cfg else ""),
        16,
        MUTED,
        "start",
    )
    for col, (group, s) in enumerate(zip(data, row["样本"], strict=True)):
        x = (w - 366 * n) // 2 + 183 + 366 * col
        text(x, 107, s["名"], 22, ACCENT if col == n - 1 else INK, weight=600)
        text(x, 132, f"两段折转 {s['折转度']:.1f}°", 16, MUTED)
        for index, (off, (lines, points)) in enumerate(zip(offsets, group, strict=True)):
            y = 300 + index * 361
            q = math.sqrt(r * r - off * off) * scale
            out.append(
                f'<g transform="translate({x},{y})"><clipPath id="disc{col}_{index}"><circle r="{q}"/></clipPath>'
            )
            out.append(f'<circle r="{q}" fill="#e8eff2"/>')
            out.append(
                f'<g clip-path="url(#disc{col}_{index})"><path d="M-151 0H151M0 -151V151" stroke="#bdcfd6"/>'
            )
            if "内褶框mm" in cfg:
                a, b, c, d = [v * scale for v in cfg["内褶框mm"]]
                out.append(
                    f'<rect x="{a}" y="{-d}" width="{b - a}" height="{d - c}" fill="none" stroke="#8797a5" stroke-dasharray="4 4"/>'
                )
            out.append(stroke(lines, scale, ACCENT if col == n - 1 else "#2e506d", 2))
            out.append("</g>")
            for px, py in points:
                out.append(
                    f'<circle cx="{px * scale}" cy="{-py * scale}" r="5.2" stroke="{RED}" stroke-width="2.4" fill="none"/>'
                )
            if len(lines) == 0:
                text(0, -20, "未截到表面", 17, MUTED)
            count = "无剖线" if not len(lines) else f"{len(points)} 交点"
            text(0, 178, f"{off:+g} mm　·　{count}", 17)
            out.append("</g>")
    text(
        26,
        h - 24,
        "长度按首姿首段等比归一" if "首段归一mm" in cfg else "各列使用相同毫米尺",
        16,
        MUTED,
        "start",
    )
    text(w - 26, h - 24, f"折转极差 {row['折转极差度']:.2f}°", 16, MUTED, "end")
    return "".join(out) + "</svg>\n"


def viewer(report, raw):
    """全离线。只传二维剖线，不把模型或本机路径写进浏览页。"""
    from pathlib import Path
    from storage import canonical

    data = dict(
        设置=report["设置"],
        来源=report["来源"],
        逐姿=report["逐姿"],
        各线=[
            [[lines.round(5).tolist() for lines, _ in specimen] for specimen in frame]
            for frame in raw
        ],
    )
    payload = (
        canonical(data).replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    )
    return (
        Path(__file__)
        .with_name("sections.html")
        .read_text()
        .replace("<!--SECTION_DATA-->", payload)
    )
