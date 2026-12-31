"""Raw cuts of actual evaluated triangles in the parent frame, in millimetres."""

import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.profile_field import crossings, segments


def coords(pb, region):
    rotation = (
        np.eye(3)
        if not pb.parent
        else np.array(pb.parent.matrix @ pb.parent.bone.matrix_local.inverted())[:3, :3]
    )
    center = np.array(pb.head) * 1000 + rotation @ region.get("偏心", [0, 0, 0])
    radius = float(region["半径"])
    check(np.isfinite(radius) and radius > 0 and np.isfinite(center).all(), "区域异常")
    normal = np.asarray(region["法向"], float)
    check(
        normal.shape == (3,)
        and np.isfinite(normal).all()
        and np.linalg.norm(normal) > 1e-9,
        "法向异常",
    )
    normal = normal / np.linalg.norm(normal)
    up = np.cross(normal, np.eye(3)[np.argmin(abs(normal))])
    up /= np.linalg.norm(up)
    basis = np.stack((normal, up, np.cross(normal, up)), axis=1)
    return center, rotation, basis


def cuts(v, f, region, axes):
    center, rotation, basis = axes
    local = (v - center) @ rotation @ basis
    out = []
    radius = region["半径"]
    check(region["偏移"], "需要至少一处截面")
    for offset in region["偏移"]:
        check(np.isfinite(offset) and abs(offset) < radius, "偏移超界")
        lines = segments(local, f, local[:, 0] - offset)
        delta = lines[:, 1] - lines[:, 0]
        t = (
            -(lines[:, 0] * delta).sum(1) / np.maximum(1e-15, (delta * delta).sum(1))
        ).clip(0, 1)
        lines = lines[
            np.linalg.norm(lines[:, 0] + t[:, None] * delta, axis=1) < radius, :, 1:
        ]
        check(len(lines) < 3000, "剖线过密，请缩小检查区")
        pts = crossings(lines)
        points = pts[(pts**2).sum(1) + offset**2 < radius**2].round(4).tolist()
        out.append((lines, points))
    return out


def ray_distances(lines, offset, radius, direction, station):
    """Intersect the unsmoothed section with a scan line. A missing ray is never zero."""
    check(direction in ("上", "下", "左", "右"), "外缘方向须为上、下、左、右")
    axis = 0 if direction in ("上", "下") else 1
    sign = 1 if direction in ("上", "右") else -1
    check(np.isfinite(station), "外缘站位不是有限数")
    a, b = lines.transpose(1, 0, 2)
    left, right = a[:, axis], b[:, axis]
    mask = ((left - station) * (right - station) <= 0) & (abs(right - left) > 1e-10)
    ratio = (station - left[mask]) / (right[mask] - left[mask])
    hits = sign * (a[mask, 1 - axis] * (1 - ratio) + b[mask, 1 - axis] * ratio)
    parallel = (abs(left - station) <= 1e-10) & (abs(right - station) <= 1e-10)
    if parallel.any():
        hits = np.r_[hits, sign * lines[parallel, :, 1 - axis].ravel()]
    hits = hits[(hits >= 0) & (hits**2 + station**2 + offset**2 < radius**2)]
    return hits


def edge(lines, offset, radius, direction, station):
    hits = ray_distances(lines, offset, radius, direction, station)
    return float(hits.max()) if len(hits) else None


def measures(regions, panels, requests):
    result = []
    for item in requests:
        check(type(item["区域序号"]) is int, "外缘区域序号须为整数")
        i = item["区域序号"] - 1
        check(0 <= i < len(regions), "外缘区域序号从 1 开始，不能超出配方")
        reg = regions[i]
        stations = item["站位mm"]
        check(isinstance(stations, list) and stations, "需要外缘站位")
        rows = []
        for off, (lines, _) in zip(reg["偏移"], panels[i], strict=True):
            values = [edge(lines, off, reg["半径"], item["方向"], s) for s in stations]
            rows.append(dict(偏移mm=off, 距离mm=values))
        result.append(
            dict(
                区域序号=i + 1,
                骨=reg["骨"],
                方向=item["方向"],
                站位mm=stations,
                各刀=rows,
            )
        )
    return result
