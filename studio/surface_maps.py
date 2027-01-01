"""Orthographic inspection maps. One full-surface depth pass per input; no scene or image imports."""
import json
from pathlib import Path

import numpy as np

from figure_io import output
from morpheion_core.core import check
from morpheion_core.inspect_surface import LIMIT
from quickview import png
from storage import sha


# Signed world axes, ordered right, up, toward the viewer. The -Y frame matches loft's front.
AXES = {"X": (2, 3, 1), "-X": (-2, 3, -1), "Y": (-1, 3, 2), "-Y": (1, 3, -2),
        "Z": (1, 2, 3), "-Z": (1, -2, -3)}
SIZE = 768
MODES = ("curvature", "crease", "zebra")
BG = (22, 30, 42)
HEADER = (33, 45, 62)
STATES = {"outside": (78, 91, 103), "unmeasured": (148, 151, 156),
          "occluded": (9, 9, 15), "protected": (184, 95, 233)}
LEGEND = {
    "curvature": "有向平均曲率估计，蓝负、浅灰零、橙正，固定显示范围 ±0.10 /mm，符号随法线方向变化。",
    "crease": f"两环、三环折角绝对值取大，蓝为零，黄为 {LIMIT:g}°，红为 {2*LIMIT:g}° 及以上。两档一致性另查候选报告。",
    "zebra": "相机空间反射条纹。检查条纹转折和间距，非材质渲染。",
    "masks": "框外蓝灰、缺测灰、遮挡黑、保护紫。前层仍遮挡后层。",
}

# Small in-file label alphabet keeps PNG legends independent of OS fonts and Pillow.
_FONT = {
    "A": "0e11111f111111", "B": "1e11111e11111e", "C": "0f10101010100f", "D": "1e11111111111e",
    "E": "1f10101e10101f", "F": "1f10101e101010", "G": "0f10101711110f", "H": "1111111f111111",
    "I": "0e04040404040e", "J": "0702020202120c", "K": "11121418141211", "L": "1010101010101f",
    "M": "111b1515111111", "N": "11191513111111", "O": "0e11111111110e", "P": "1e11111e101010",
    "Q": "0e11111115120d", "R": "1e11111e141211", "S": "0f10100e01011e", "T": "1f040404040404",
    "U": "1111111111110e", "V": "11111111110a04", "W": "1111111515150a", "X": "11110a040a1111",
    "Y": "11110a04040404", "Z": "1f01020408101f", "0": "0e11131519110e", "1": "040c040404040e",
    "2": "0e11010204081f", "3": "1e01010601011e", "4": "02060a121f0202", "5": "1f10101e01011e",
    "6": "0e10101e11110e", "7": "1f010204080808", "8": "0e11110e11110e", "9": "0e11110f01010e",
    "+": "0004041f040400", "-": "0000001f000000", ".": "00000000000606", "/": "01010204081010",
}


def _text(tile, x, y, label, color=(226, 236, 243), scale=3):
    for c in label:
        if c != " ":
            rows = np.frombuffer(bytes.fromhex(_FONT[c]), dtype=np.uint8)
            dots = (rows[:, None] & [16, 8, 4, 2, 1]) != 0
            tile[y:y+7*scale, x:x+5*scale][dots.repeat(scale, 0).repeat(scale, 1)] = color
        x += 6*scale


def _ramp(values, colors):
    u = np.clip(values, 0, 1) * (len(colors) - 1)
    return np.column_stack([np.interp(u, np.arange(len(c)), c) for c in zip(*colors)]).round().astype("u1")


def _palette(mode, t):
    if mode == "curvature":
        return _ramp(t, [(20, 68, 161), (65, 171, 219), (236, 241, 235), (248, 166, 81), (182, 51, 23)])
    if mode == "crease":
        return _ramp(t, [(19, 59, 121), (23, 180, 195), (252, 223, 103), (255, 126, 50), (216, 37, 47)])
    return _ramp(t, [(19, 28, 42), (246, 248, 251)])


def _frame(records, view, roi):
    check(view in AXES, "曲面图视向请用 X、-X、Y、-Y、Z 或 -Z")
    axes = np.array(AXES[view])
    basis = np.eye(3)[:, abs(axes) - 1] * np.sign(axes)
    if roi is None:
        bounds = []
        for item in records:
            used = np.zeros(len(item["p"]), bool)
            used[item["f"]] = True
            p = item["p"][used]
            bounds.extend([p.min(0), p.max(0)])
        low, high = np.min(bounds, 0), np.max(bounds, 0)
    else:
        box = np.asarray(roi, float)
        check(box.shape == (6,) and np.isfinite(box).all() and (box[3:] > box[:3]).all(), "曲面图选框无效")
        low, high = box[:3], box[3:]
    span = np.abs((high - low) @ basis[:, :2]).max() * 1.1
    check(1e-9 < span < 1e15, "曲面图投影没有有效范围，请换视向")
    return basis, (low + high) / 2, float(span)


def _raster(xyz, f, size):
    """Resolve depth first. Work in bounded batches even if one triangle covers the whole frame."""
    xy = xyz[:, :2]
    corners = xy[f]
    lo = np.ceil(np.clip(corners.min(1), 0, size)).astype(int)
    hi = np.floor(np.clip(corners.max(1), -1, size - 1)).astype(int)
    a, b, c = corners.transpose(1, 0, 2)
    u, v = b - a, c - a
    det = u[:, 0]*v[:, 1] - v[:, 0]*u[:, 1]
    w, h = np.maximum(hi - lo + 1, 0).T
    counts = np.where(abs(det) > 1.e-12, w*h, 0)
    end = np.cumsum(counts, dtype=np.int64)
    check(end[-1] <= 100_000_000, "曲面图投影重叠过密，请缩小选区或更换视向")
    start = end - counts
    zbuf = np.full(size*size, -np.inf)
    winner = np.full(size*size, -1, dtype=np.int32)
    for first in range(0, end[-1], 131072):
        ix = np.arange(first, min(first + 131072, end[-1]))
        j = np.searchsorted(end, ix, side="right")
        dy, dx = np.divmod(ix - start[j], w[j])
        x, y = lo[j, 0] + dx, lo[j, 1] + dy
        dx, dy = x - a[j, 0], y - a[j, 1]
        s = (dx*v[j, 1] - dy*v[j, 0]) / det[j]
        t = (dy*u[j, 0] - dx*u[j, 1]) / det[j]
        inside = (s >= -1e-9) & (t >= -1e-9) & (s+t <= 1+1e-9)
        pix = y[inside]*size + x[inside]
        tri = j[inside]
        za, zb, zc = xyz[f[tri], 2].T
        depth = za + s[inside]*(zb - za) + t[inside]*(zc - za)
        np.maximum.at(zbuf, pix, depth)
        nearest = depth == zbuf[pix]
        winner[pix[nearest]] = tri[nearest]
    pix = np.flatnonzero(winner != -1)
    j = winner[pix]
    x, y = pix % size - a[j, 0], pix // size - a[j, 1]
    s = (x*v[j, 1] - y*v[j, 0]) / det[j]
    t = (y*u[j, 0] - x*u[j, 1]) / det[j]
    return pix, f[j], np.stack([1-s-t, s, t], 1)


def _render(data, basis, center, span, roi, size=SIZE):
    p, f, fields = data["p"], data["f"], data["fields"]
    xyz = (p - center) @ basis
    xyz[:, 0] = xyz[:, 0] * size / span + .5*(size-1)
    xyz[:, 1] = .5*(size-1) - xyz[:, 1] * size / span
    pix, tri, bary = _raster(xyz, f, size)
    check(len(pix), "曲面图当前视向或选框无可见三角面，请更换视向或扩大选框")
    # Use the nearest barycentric corner for categorical masks. Do not blend invalid readings into valid ones.
    nearest = tri[np.arange(len(tri)), np.argmax(bary, axis=1)]
    state = np.full(len(p), 0, np.uint8)
    state[~fields["valid"]] = 2
    state[fields["occluded"]] = 3
    state[fields["protected"]] = 4
    labels = state[nearest]
    if roi is not None:
        box = np.asarray(roi, float)
        pos = np.einsum("ij,ijk->ik", bary, p[tri])
        # Roundoff must not turn a plane sitting on a box boundary into a stippled mask.
        eps = np.finfo(float).eps * 16 * max(1., np.abs(box).max())
        outside = ((pos < box[:3] - eps) | (pos > box[3:] + eps)).any(1)
        labels[outside] = 1
    normals = np.einsum("ij,ijk->ik", bary, fields["normal"][tri]) @ basis
    normals /= np.maximum(1.e-15, np.linalg.norm(normals, axis=1, keepdims=True))
    x, y, z = normals.T
    band = .5 + .5*np.tanh(3*np.cos(31 * (2*z*(x+.3*y))))
    weights = bary * (state[tri] == 0)
    weights /= np.maximum(1.e-15, weights.sum(axis=1, keepdims=True))
    curvature = np.einsum("ij,ij->i", weights, fields["curvature"][tri])
    peak = np.einsum("ij,ij->i", weights, np.max(abs(fields["angles"]), axis=1)[tri])
    values = (curvature/.2+.5, peak/(2*LIMIT), band)
    masks = np.array([BG, *STATES.values()], dtype="u1")
    maps = []
    for mode, t in zip(MODES, values):
        tile = np.full((size*size, 3), BG, dtype="u1")
        rgb = _palette(mode, t)
        rgb[labels != 0] = masks[labels[labels != 0]]
        tile[pix] = rgb
        maps.append(tile.reshape(size, size, 3))
    counts = {k: int((labels == i).sum()) for i, k in enumerate(("valid", *STATES))}
    return maps, counts


def _panel(tile, mode, role, view):
    out = np.full((SIZE+160, SIZE, 3), HEADER, dtype="u1")
    out[64:-96] = tile
    _text(out, 22, 18, mode.upper(), scale=4)
    _text(out, 504, 22, role, (98, 226, 206))
    _text(out, 698, 22, view)
    if mode == "zebra":
        _text(out, 24, SIZE+80, "REFLECTION STRIPES")
    else:
        labels = ("-0.10", "0", "+0.10 /MM") if mode == "curvature" else ("0", f"{LIMIT:g}", f"{2*LIMIT:g}+ DEG")
        out[SIZE+81:SIZE+97, 24:376] = _palette(mode, np.linspace(0, 1, 352))
        for x, label in zip((392, 508, 574), labels):
            _text(out, x, SIZE+79, label)
    for i, (key, color) in enumerate(STATES.items()):
        x = (20, 186, 406, 588)[i]
        out[SIZE+117:SIZE+141, x:x+24] = color
        _text(out, x+34, SIZE+121, key.upper(), (196, 208, 219), 2)
    return out


def publish(dest, current, reference=None, *, view=None, roi=None, report=None):
    """Publish a complete new map set or leave no output. Reference and current can differ in topology."""
    path = Path(dest).absolute()
    rows = [reference, current] if reference is not None else [current]
    view = "-Y" if view is None else view
    basis, center, span = _frame(rows, view, roi)
    camera = dict(view=view, axes=list(AXES[view]), center_mm=center.tolist(), span_mm=span, size=[SIZE, SIZE])
    result = dict(pixel_provenance="FITTED", camera=camera, roi_box=None if roi is None else list(map(float, roi)), legend=LEGEND,
                  layout="reference_left_current_right" if reference is not None else "current",
                  versions=[row["version"] for row in rows], images=[], output_dir=str(path), measurements=[])
    files = {}
    with output(path) as folder:
        panels = []
        for i, row in enumerate(rows):
            tiles, counts = _render(row, basis, center, span, roi)
            result["measurements"].append(counts)
            panels.append([_panel(tile, mode, "REFERENCE" if i == 0 and len(rows) == 2 else "CURRENT", view)
                           for tile, mode in zip(tiles, MODES)])
        thumbs = []
        for mode, pair in zip(MODES, zip(*panels)):
            frame = np.hstack(pair)
            file = folder / (mode + ".png")
            png(file, frame)
            files[file.name] = sha(file)
            result["images"].append(str(path / file.name))
            h, w = frame.shape[:2]
            thumbs.append(frame.reshape(h//2, 2, w//2, 2, 3).mean((1, 3)).round().astype("u1"))
        sheet = folder / "overview.png"
        png(sheet, (np.vstack if reference is not None else np.hstack)(thumbs))
        files[sheet.name] = sha(sheet)
        if report is not None:
            from morpheion_core import json_io
            scan_path = folder / "scan.json"
            scan_path.write_text(json_io.public_dumps(report, ensure_ascii=False, allow_nan=False), "utf-8")
            files[scan_path.name] = sha(scan_path)
            result["scan_file"] = str(path / scan_path.name)
        result.update(overview=str(path / sheet.name), report_file=str(path / "result.json"), sha256=files)
        (folder / "result.json").write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2), "utf-8")
        status = dict(pixel_provenance="FITTED", files={**files, "result.json": sha(folder / "result.json")})
        (folder / "STATIC_ACCEPTANCE_STATUS.json").write_text(json.dumps(status, indent=2), "utf-8")
    return result
