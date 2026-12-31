"""Synthetic test fixture with known sRGB code words and a straight-alpha cutout."""

import struct
import zlib

from morpheion_agentkit.core import check
from storage import atomic, sha


def fixture(folder, *, mask=False):
    def chunk(k, data):
        return struct.pack(">I", len(data)) + k + data + struct.pack(">I", zlib.crc32(k + data))

    # Nine rows of twelve known samples. The top and bottom rows are distinct.
    def at(x, y):
        if mask:
            return bytes([255 if 1 + y//3 <= x < 10 else 0]) * 4
        if x == 2 and y == 2:
            return bytes((11, 17, 237, 0))
        return bytes.fromhex(
            ("45998a" if x < 6 else "8030c1") if y < 5 else ("cf714d" if x < 6 else "789abc")
        ) + bytes([255])

    width, height = 12, 9
    buf = b"".join(b"\0" + b"".join(at(x, y) for x in range(width)) for y in range(height))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"sRGB", b"\0")
        + chunk(b"IDAT", zlib.compress(buf))
        + chunk(b"IEND", b"")
    )
    path = folder / ("mask.png" if mask else "steps.png")
    with path.open("xb") as out:
        out.write(png)
    atomic(
        path.with_suffix(".json"),
        dict(
            pixel_provenance="FITTED",
            sha256=sha(path),
            来源="阶梯边界试片" if mask else "独立测试使用固定的八位 sRGB 样本和一个透明样本",
        ),
    )
    return path


def verify():
    import tempfile
    from pathlib import Path

    from paint_cli import sample

    with tempfile.TemporaryDirectory() as tmp:
        f = fixture(Path(tmp))
        doc = Path(tmp) / "palette.json"
        stations = [
            dict(名称=k, 中心px=[x, y], 半径px=1)
            for k, x, y in (("上", 2, 2), ("下", 2, 6), ("中", 8, 2), ("右", 9, 6))
        ]
        atomic(doc, dict(色站=stations, sha256=sha(f), 明暗对照=[["上", "下"]]))
        rec, _ = sample([str(f), str(doc)], True)
        check(
            rec["色表"] == dict(上="#45998a", 下="#cf714d", 中="#8030c1", 右="#789abc")
            and rec["色站"]["上"]["有效像素"] == 4
            and rec["色站"]["上"]["实取px"] == [2, 1],
            "图像方向、色值或透明选择错误",
        )
        check(
            rec["明暗对照"] == [{"色站": ["上", "下"], "通道差8bit": [-138, 40, 61], "明暗差8bit": 3.673}],
            "色站通道中位数或明暗差错误",
        )
        atomic(doc, dict(色站=stations, sha256="0" * 64))
        try:
            sample([str(f), str(doc)], False)
        except ValueError as exc:
            check("变化" in str(exc), "拒绝原因不符")
        else:
            raise ValueError("未校验取色来源")
        from silhouette_cli import fit

        cut = fixture(Path(tmp), mask=True)
        trace = dict(图片=str(cut), sha256=sha(cut), 行=[0, 6], 原点px=[4.5, 6], 像素每mm=2)
        shape = fit(dict(正=trace, 侧=dict(trace, 通道="R")))["轮廓"]
        check(shape["正"] == shape["侧"] == [[0, -1, 2.5], [3, -2, 2.5]], "遮罩标定或方向有误")
        return dict(方向与色号=rec["色表"], 明暗对照=rec["明暗对照"], 透明跳过=True, 来源拦截=True, 轮廓=shape)
