"""Material and silhouette measurements in a registered [lateral, axial, inside] frame."""

import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.profile_field import cut_edges
from morpheion_agentkit.sections import section
from morpheion_agentkit.bend_probe import Window
from morpheion_agentkit.hinge import adjacency, vectors, angles
from joint_sections import vector
from overlap_section import cuts, ray_distances


def trace(rest, tri, off, stations, sign):
    """Select intersections at rest once. Carry both edge indices and both interpolation weights."""
    dist = rest[:, 0] - off
    i, j = cut_edges(tri, dist >= 0)
    if not len(i):
        return None
    u = dist[i] / (dist[i] - dist[j])

    def endpoints(p):
        return (p[i] * (1 - u[:, None]) + p[j] * u[:, None]).reshape(-1, 2, 3)

    a, b = endpoints(rest).transpose(1, 0, 2)
    ds = b[:, 1] - a[:, 1]
    active = abs(ds) > 1.0e-9
    weights = []
    for s in stations:
        t = (s - a[:, 1]) / np.where(active, ds, 1.0)
        y = sign * (a[:, 2] + t * (b[:, 2] - a[:, 2]))
        hits = np.flatnonzero(active & (t >= -1.0e-8) & (t <= 1.0 + 1.0e-8) & (y > 1.0e-8))
        if not len(hits) or np.ptp(y[hits]) > 1.0e-5:
            return None
        k = hits[0]
        weights.append((k, t[k]))
    idx = np.asarray([k for k, _ in weights])
    r = np.array([t for _, t in weights])[:, None]

    def follow(p):
        lines = endpoints(p)[idx]
        return (1 - r) * lines[:, 0] + r * lines[:, 1]

    return follow


def transition(stations, turn):
    """Reject folds with repeated level crossings, including ambiguous plateaus."""
    marks = []
    for level in (0.1, 0.5, 0.9):
        d = turn - level
        idx = np.flatnonzero((d[:-1] < 0) & (d[1:] >= 0))
        if (
            len(idx) != 1
            or np.any((d[:-1] >= 0) & (d[1:] < 0))
            or np.any((d[:-1] == 0) & (d[1:] == 0))
        ):
            return None
        i = idx[0]
        marks.append(float(stations[i] - d[i] * np.diff(stations)[i] / (d[i + 1] - d[i])))
    return marks if marks[0] < marks[1] < marks[2] else None


def material(track, p, angle):
    if track is None:
        return None
    stations, follow, q = track
    v = follow(p)[:, 1:]
    s = v[:, 0]
    k = len(s) // 2
    # Largest axial retreat between any earlier and later rest station.
    drop = np.maximum.accumulate(s) - s
    j = int(drop.argmax())
    i = int(s[: j + 1].argmax())
    result = dict(
        中央轴位mm=float(s[k]),
        中央深度mm=float(v[k, 1]),
        中央斜率=float((s[k + 1] - s[k - 1]) / (stations[k + 1] - stations[k - 1])),
        折返量mm=float(drop[j]),
        折返段mm=[float(stations[i]), float(stations[j])] if i != j else None,
        转角站mm=None,
        过渡宽mm=None,
    )
    if angle > 1.0e-5 and np.min(np.linalg.norm(v, axis=1)) > 1.0e-8:
        # Undo the moving frame's half-angle before measuring the fraction of the hinge turn.
        rel = np.arctan2(q[:, 0] * v[:, 1] - q[:, 1] * v[:, 0], (q * v).sum(1))
        marks = transition(stations, 0.5 + rel / np.deg2rad(angle))
        result["转角站mm"] = marks
        result["过渡宽mm"] = None if marks is None else marks[2] - marks[0]
    return result


def section_metrics(p, tri, chain, station):
    # Which faces belong to the segment was fixed on the rest mesh.
    axis = vector(chain[2] - chain[1] if station > 0 else chain[1] - chain[0])
    try:
        ring = section(p, tri, chain[1] + station * axis, axis, [1.0, 0.0, 0.0])
    except ValueError as e:
        return dict(轴位mm=station, 厚度mm=None, 宽度mm=None, 缺测=str(e))
    return dict(轴位mm=station, 厚度mm=ring["深mm"], 宽度mm=ring["宽mm"], 面积mm2=ring["面积mm2"])


def silhouette(lines, offset, r, h):
    # Single layers only. A missing half-ray cannot be counted as zero thickness.
    def read(side, s):
        d = ray_distances(lines, offset, r, side, s)
        return float(d.min()) if len(d) and np.ptp(d) < 1.0e-5 else None

    left, front, right = [read("下", station) for station in (-h, 0.0, h)]
    back = read("上", 0.0)
    apex = None
    v = lines.reshape(-1, 2)
    window = v[(abs(v[:, 0]) <= h) & (v[:, 1] < 0) & ((v * v).sum(1) + offset**2 < r * r)]
    if len(window) and None not in (left, front, right):
        top = window[window[:, 1].argmin()]
        if -top[1] > max(left, right) + 1.0e-7:
            peak = read("下", float(top[0]))
            if peak is not None:
                apex = float(top[0])
    return dict(
        外弧峰位mm=apex,
        外弧弦高mm=None if None in (left, front, right) else front - 0.5 * (left + right),
        单层厚度mm=None if None in (front, back) else front + back,
    )


class Mechanics:
    def __init__(self, rest, tri, regions):
        tri = tri[regions.active[tri].any(1)]
        check(len(tri), "力学区未覆盖三角面")
        self.w = Window(rest, tri)
        # A compression exception cannot extend onto an exposed or forbidden vertex.
        m = regions.regions
        soft = m["压褶区"] & ~m["外露区"] & ~m["禁穿区"]
        self.out = ~soft[tri].all(1)
        check(self.out.any(), "压褶区不能覆盖整个网格")
        self.tri = tri
        self.left = self.right = None
        if len(tri) > 1:
            edges = tri[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
            key = np.sort(edges, axis=1)
            _, count = np.unique(key[:, 0] * len(rest) + key[:, 1], return_counts=True)
            check(count.max() <= 2, "测量网格存在非流形边")
            if (count == 2).any():
                self.left, self.right, pairs = adjacency(len(rest), tri, np.ones(len(rest)))
                self.outer = ~soft[pairs].all(1)

    def read(self, p):
        low, high, area, _ = self.w.values(p, precise=True)
        stats = dict(
            最短主伸缩=float(low.min()),
            最长主伸缩=float(high.max()),
            最小面比=float(area.min()),
            区外最小面比=float(area[self.out].min()),
            最大折角度=None,
            区外最大折角度=None,
        )
        if self.left is not None:
            turns = np.degrees(angles(vectors(p, self.tri)[2], self.left, self.right))
            stats["最大折角度"] = float(turns.max())
            if self.outer.any():
                stats["区外最大折角度"] = float(turns[self.outer].max())
        return stats


class Motion:
    def __init__(self, rest, tri, config):
        self.cfg = config
        self.tri = tri
        self.r = config["半径mm"]
        self.off = config["偏移mm"]
        self.span = config["弦半跨mm"]
        self.tracks = []
        s = np.asarray(config["站位mm"], float)
        for offset in self.off:
            pair = []
            for sign in (-1, 1):
                fn = trace(rest, tri, offset, s, sign)
                pair.append((s, fn, fn(rest)[:, 1:]) if fn else None)
            self.tracks.append(pair)
        self.patches = []
        for x in config.get("测厚站mm", []):
            use = rest[:, 1] * np.sign(x) > -config.get("测厚跨界mm", 0.0)
            self.patches.append((x, tri[use[tri].all(1)]))

    def read(self, p, chain, angle):
        panels = cuts(
            p, self.tri, dict(半径=self.r, 偏移=self.off), (np.zeros(3), np.eye(3), np.eye(3))
        )
        rows = []
        for off, (line, pts), (outer, inner) in zip(self.off, panels, self.tracks, strict=True):
            rows.append(
                dict(
                    偏移mm=off,
                    外侧=material(outer, p, angle),
                    内侧=material(inner, p, angle),
                    交点mm=pts,
                    **silhouette(line, off, self.r, self.span),
                )
            )
        return dict(各刀=rows, 随骨截面=[section_metrics(p, t, chain, x) for x, t in self.patches])
