"""Display unsmoothed cuts and actual crossings at a fixed scale per joint."""

from html import escape
from unicodedata import east_asian_width


def wrap(text, width):
    chunk, total = "", 0
    for letter in text:
        size = 18 if east_asian_width(letter) in "WF" else 11
        if total + size > width and chunk:
            yield chunk
            chunk, total = "", 0
        chunk += letter
        total += size
    if chunk:
        yield chunk


def stroke(lines, scale, color, width):
    path = "".join(
        "M%.2f %.2fL%.2f %.2f" % tuple((line * scale * [1, -1]).ravel())
        for line in lines
    )
    return f'<path d="{path}" stroke="{color}" fill="none" stroke-width="{width}" stroke-linecap="round"/>'


def plot(folder, number, regions, panels, *, heading=None, pose=None, reference=None):
    width = 270 * max(len(row["偏移"]) for row in regions)
    compare = reference is not None
    labels = []
    if heading is not None:
        controls = (
            "　".join(f"{k} {v:g}°" for k, v in (pose or {}).items()) or "默认角度"
        )
        title = f"{heading}　·　姿势 {number:02}　 /　{controls}"
        labels.extend(wrap(title, width - 22))
        if compare:
            labels.extend(
                wrap("紫线为完整装配　·　橙线为独立试片　·　红圈为装配交点", width - 22)
            )
    pad = 0 if not labels else len(labels) * 25 + 12
    height = 300 * len(regions) + pad
    result = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" font-family="sans-serif"><rect width="100%" height="100%" fill="#faf9f6"/>'
    ]
    for i, label in enumerate(labels):
        result.append(
            f'<text x="10" y="{25 + 25 * i}" font-size="16" font-weight="600" fill="#21374e">{escape(label)}</text>'
        )
    for j, (row, cuts) in enumerate(zip(regions, panels, strict=True)):
        for i, (offset, (lines, points)) in enumerate(
            zip(row["偏移"], cuts, strict=True)
        ):
            x, y = i * 270, j * 300 + pad
            title = escape(f"{row['骨']}   {offset:+g} mm   ·   {len(points)} 交点")
            result.append(
                f'<text x="{x + 10}" y="{y + 23}" fill="#253c50">{title}</text>'
            )
            result.append(
                f'<svg x="{x + 5}" y="{y + 32}" width="260" height="260" viewBox="-130 -130 260 260" overflow="hidden">'
            )
            scale = 128 / row["半径"]
            result.append(
                '<circle r="128" fill="#edf2f3"/><path d="M-128 0H128 M0 -128V128" stroke="#bfced4"/>'
            )
            if compare:
                result.append(stroke(reference[j][i][0], scale, "#bd5f2f", 2.25))
            result.append(
                stroke(
                    lines,
                    scale,
                    "#653ac7" if compare else "#026c74",
                    1.55 if compare else 1.6,
                )
            )
            for a, b in points:
                result.append(
                    f'<circle cx="{a * scale}" cy="{-b * scale}" r="4" stroke="#cb4328" stroke-width="1.8" fill="none"/>'
                )
            result.append("</svg>")
    (folder / f"section-{number:02}.svg").write_text("".join(result) + "</svg>")
