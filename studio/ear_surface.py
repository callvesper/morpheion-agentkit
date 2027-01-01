"""Bilateral checks on the welded root, its surrounding skin and the free pinna."""

import numpy as np

from morpheion_core.auricle import OUTLINE, side_parameters
from morpheion_core.core import check, unit
from morpheion_core.lod_distance import closest
from morpheion_core.projection import rays

# The coarse scalp chart has longer edges. The limits cover the normal
# turning of both head charts, including the short face, at each resolution.
# Order: sewn edge, whole collar, anterior collar, first adjacent scalp edges.
TURN_LIMITS = {56: (18, 22, 20, 10), 112: (12, 18, 12, 7)}
REGIONS = ("seam", "collar", "anterior", "scalp")


def replacement(options, side):
    """Only discard fixed windows that move off their anatomical features."""
    cfg = side_parameters(options, side)
    outline = cfg.get("ear_outline", OUTLINE) != OUTLINE
    if not (outline or cfg["ear_length"] or cfg["ear_bend"] or cfg["ear_width"] != 1):
        return set()
    names = {"耳背间隙", "耳廓厚度", "耳轮上缘", "对耳轮上支"}
    if outline:
        names.update(("耳轮前方开口", "耳甲凹面", "耳垂"))
    return names if side == 1 else {"负X" + name for name in names}


def _weld(p, tri, ear):
    """Every edge touching the ear or its scalp boundary needs two opposite uses."""
    first, end, n = ear["首点"], ear["末点"], ear["每环"]
    root = np.asarray(ear["根环"], int)
    check(n in TURN_LIMITS and len(root) == len(set(root)) == 86*(n//56)
          and 0 <= root.min() and root.max() < first < ear["接区末点"] < end < len(p),
          "耳根材料索引缺测")
    check(ear["盘面首点"] + 18*(n//56)*n == end and ear["盘面首点"] - 6*(n//56)*n > ear["接区末点"],
          "耳盘或轮缘材料索引缺测")
    zone = np.zeros(len(p), np.int8)
    zone[root] = 1
    zone[first:ear["接区末点"] + 1] = 2
    zone[ear["接区末点"] + 1:end + 1] = 3
    faces = tri[zone[tri].any(1)]
    a, b, c = p[faces].transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)
    check(np.all(np.linalg.norm(normal, axis=1) > 1e-8), "耳区三角面退化")
    links = faces[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    selected = np.flatnonzero(zone[links].any(1))
    check(np.unique(links[selected][zone[links[selected]] > 0]).size == np.count_nonzero(zone),
          "耳区孤立点")
    keys = np.sort(links[selected], axis=1) @ np.array([len(p), 1])
    order = np.argsort(keys)
    codes, counts = np.unique(keys[order], return_counts=True)
    check(np.all(counts == 2), "耳区开边或非流形")
    pair = selected[order].reshape(-1, 2)
    i, j = links[pair[:, 0]].T
    check(np.array_equal(links[pair[:, 1]], np.column_stack([j, i])), "耳区绕序不一致")
    ring = np.sort(np.column_stack([root, np.roll(root, -1)]), axis=1)
    seam = np.isin(codes, ring @ np.array([len(p), 1]))
    check(seam.sum() == len(root), "耳根缝环缺边")
    # Check the material on either side too. Two layers stitched to
    # themselves can still have two faces per edge.
    sides = zone[faces[pair[seam]//3]].max(2)
    check(np.all(np.sort(sides, axis=1) == [1, 2]), "耳根缝环未接头侧")
    highest = np.maximum(zone[i], zone[j])
    bridge = highest == 2
    anterior = bridge & ((p[i, 1]+p[j, 1])*.5 < -9)
    masks = (seam, bridge, anterior, (highest == 1) & ~seam)
    check(all(mask.any() for mask in masks), "耳前桥或邻面缺测")
    left, right = unit(normal)[pair//3].transpose(1, 0, 2)
    angles = np.degrees(np.arccos(np.clip((left*right).sum(1), -1, 1)))
    peaks = np.array([angles[m].max() for m in masks])
    # A joined root can be perfect while the two skins pinch at the tip.
    # Read actual adjacent face normals over the whole free ear, including its rim.
    free_peak = angles[highest == 3].max()
    return dict(weld_edges=len(root), turn_deg=peaks.round(3).tolist(), free_ear_turn_deg=round(float(free_peak), 3),
                failed=[name for name, value, limit in zip(REGIONS, peaks, TURN_LIMITS[n]) if value > limit])


def _rim(p, tri, ear):
    """The same 29 posterior stations at both densities, outside the fused tragus.

    The two sides of an elongated helix are sheared. Distance to the front
    disk triangles catches a thin tip that a fixed X ray can miss. Clearance
    is a lateral measurement from the back skin to the actual scalp sheet.
    """
    n, disk, side = ear["每环"], ear["盘面首点"], ear["侧"]
    d = n // 56
    stations = (np.arange(-14, 15) % 56)*d
    back = p[disk - 6*d*n + stations]
    scalp = tri[~((tri > ear["接区末点"]) & (tri <= ear["末点"])).any(1)]
    x = rays(p, scalp, "X" if side == 1 else "-X", back[:, 1:])
    gap = side*back[:, 0] - x
    front = tri[((tri >= disk) & (tri <= ear["末点"])).all(1)]
    check(len(front) and np.isfinite(gap).all() and (x > 25).all(), "耳背或耳盘缺测")
    faces = np.broadcast_to(p[front], (len(back), len(front), 3, 3))
    depth = closest(back[:, None], faces)
    check(np.isfinite(depth).all(), "耳轮厚度缺测")
    return gap, depth


def inspect_side(p, tri, chart, options):
    side = chart["侧"]
    adapted = replacement(options, side)
    out = dict(missing=0, failed=[])
    if adapted:
        out["replaced"] = sorted(adapted)
    try:
        out.update(_weld(p, tri, chart))
        gap, depth = _rim(p, tri, chart)
    except ValueError as exc:
        out["missing"] = 1
        out["failed"].append(str(exc))
        return out
    out.update(rim_probes=len(depth), gap_x_mm=round(float(gap.min()), 4),
               rim_thickness_mm=round(float(depth.min()), 4))
    if gap.min() < 1.2:
        out["failed"].append("gap_x_mm")
    if depth.min() < 2 or depth.max() > 11:
        out["rim_max_mm"] = round(float(depth.max()), 4)
        out["failed"].append("rim_thickness_mm")
    return out
