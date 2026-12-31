"""Extract an induced patch by graph distance. No nearest-neighbour welding across seams."""

from dataclasses import dataclass

import numpy as np


def norm(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    return x / np.maximum(norm(x)[..., None], 1e-12)


def areas(v, f):
    a, b, c = np.moveaxis(v[..., f, :], -2, 0)
    return np.cross(b - a, c - a)


def edges(f):
    pairs = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    e, idx, count = np.unique(pairs, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(idx.reshape(-1), kind="stable") % len(f)
    starts = np.cumsum(count) - count
    return e, count, np.stack((order[starts], order[starts + count - 1]), axis=1)


def normals(v, f):
    raw = areas(v, f)
    out = np.zeros_like(v)
    for j in range(3):
        np.add.at(out, f[:, j], raw)
    return unit(out)


class Graph:
    def __init__(self, v, f):
        if not (
            v.ndim == 2
            and v.shape[1] == 3
            and np.isfinite(v).all()
            and f.ndim == 2
            and f.shape[1] == 3
            and f.dtype.kind in "iu"
            and len(f)
            and f.min() >= 0
            and f.max() < len(v)
        ):
            raise ValueError("无效三角网格")
        self.v = v
        self.f = f
        e, n, _ = edges(f)
        self.lock = np.zeros(len(v), bool)
        self.lock[e[n != 2]] = True
        self.adj = [set() for _ in v]
        self.inc = [[] for _ in v]
        for a, b in e.tolist():
            self.adj[a].add(b)
            self.adj[b].add(a)
        for j, tri in enumerate(f.tolist()):
            for i in tri:
                self.inc[i].append(j)
        self.lock[f[norm(areas(v, f)) < 1e-11]] = True
        # Pin pinched vertices where two otherwise separate surface fans meet.
        for i, nb in enumerate(self.adj):
            if self.lock[i] or not nb:
                continue
            fan = set()
            stack = [next(iter(nb))]
            while stack:
                x = stack.pop()
                if x not in fan:
                    fan.add(x)
                    stack.extend((self.adj[x] & nb) - fan)
            if len(fan) != len(nb):
                self.lock[i] = True

    def neighborhood(self, seed, hops):
        shells = [{int(seed)}]
        seen = set(shells[0])
        for j in range(hops):
            nxt = set().union(*(self.adj[i] for i in shells[-1] if not self.lock[i])) - seen
            shells.append(nxt)
            seen.update(nxt)
        return shells

    def crop(self, seed):
        if seed < 0 or seed >= len(self.v) or self.lock[seed]:
            raise ValueError("中心位于边界或非流形顶点")
        shells = self.neighborhood(seed, 7)
        ids = np.array([j for layer in shells for j in sorted(layer)])
        ring = np.repeat(np.arange(8), [len(layer) for layer in shells])
        face_ids = sorted(set(i for j in ids[ring < 7] if not self.lock[j] for i in self.inc[j]))
        if len(ids) < 32 or not len(shells[5]):
            raise ValueError("邻域太小")
        lookup = np.full(len(self.v), -1)
        lookup[ids] = np.arange(len(ids))
        f = lookup[self.f[face_ids]]
        if f.min() < 0:
            raise ValueError("邻域不完整")
        return Patch(ids, f, ring, self.lock[ids] | (ring >= 5))


@dataclass
class Patch:
    ids: np.ndarray
    f: np.ndarray
    ring: np.ndarray
    lock: np.ndarray

    def __post_init__(self):
        self.e, n, h = edges(self.f)
        self.hinges = h[n == 2]
        self.face_ring = self.ring[self.f].min(1)
        self.hr = self.ring[self.e[n == 2]].min(1)
        self.active = ~self.lock
        self.facts = np.stack(
            [self.hr <= 1, (self.hr >= 2) & (self.hr <= 3), (self.hr >= 4) & (self.hr <= 5)]
        )
        if self.active.sum() < 12 or self.facts.sum(1).min() < 4:
            raise ValueError("缺少支撑层")
        self.star = self.ring[self.e].min(1) < 5

    def lengths(self, x):
        return norm(x[..., self.e[:, 1], :] - x[..., self.e[:, 0], :])


METHODS = ["原样", "轻整", "多步整形", "近环拟合", "远环拟合", "平面试件"]


def tangent(n):
    u = unit(np.cross(n, np.eye(3)[np.argmin(abs(n))]))
    return np.stack([u, np.cross(n, u), n], 1)


def normal_step(p, v, rate, scale):
    n = normals(v, p.f)
    a, b = p.e.T
    delta = v[b] - v[a]
    w = 1 / np.maximum(norm(delta), 0.1 * scale)
    bend = np.zeros_like(v)
    count = np.zeros(len(v))
    np.add.at(bend, a, delta * w[:, None])
    np.add.at(bend, b, -delta * w[:, None])
    np.add.at(count, a, w)
    np.add.at(count, b, w)
    move = np.sum(bend * n, 1) / np.maximum(count, 1e-10)
    return (
        v
        + n
        * (
            rate
            * np.clip(move, -0.55 * scale, 0.55 * scale)
            * p.active
            * np.clip((5 - p.ring) / 3, 0, 1)
        )[:, None]
    )


def fit_shell(p, x, scale, near, degree):
    # Estimate the tangent frame and support entirely from the current input.
    n = unit(areas(x, p.f)[p.face_ring <= 2].sum(0))
    local = (x - x[0]) @ tangent(n) / scale
    a, b, z = local.T
    design = np.c_[np.ones(len(x)), a, b]
    if degree == 2:
        design = np.c_[design, a * a, a * b, b * b]
    radius = norm(local)
    weight = ((p.ring >= near) & (p.ring <= near + 2)) * np.exp(-0.5 * (radius / (near + 1)) ** 2)
    A = design.T * weight
    beta = np.linalg.solve(A @ design + np.eye(design.shape[1]) * 0.002, A @ z)
    mask = np.clip((near + 1 - p.ring) / 2, 0, 1) * p.active
    return x + (np.clip(design @ beta - z, -0.85, 0.85) * mask * scale)[:, None] * n


def propose(p, current):
    s = np.median(p.lengths(current)[p.star])
    light = normal_step(p, current, 0.44, s)
    deep = current
    for _ in range(3):
        deep = normal_step(p, deep, 0.72, s)
    return np.stack(
        [
            current,
            light,
            deep,
            fit_shell(p, current, s, 2, 2),
            fit_shell(p, current, s, 3, 2),
            fit_shell(p, current, s, 3, 1),
        ]
    )


def inspect(p, candidates, baseline):
    # Orientation and area against the observed input, never the withheld target.
    x = candidates
    raw = areas(x, p.f)
    base = areas(baseline, p.f)
    area = norm(raw)
    a0 = norm(base)
    n = unit(raw)
    disp = norm(x - baseline)
    length = p.lengths(x)
    l0 = p.lengths(baseline)
    scale = np.median(l0[p.star])
    ratio = length / np.maximum(l0, 1e-12)
    local = area / np.maximum(a0, 1e-12)
    dot = (n * unit(base)).sum(-1)
    safe = ((dot > 0.10) & (local > 0.32) & (local < 2.5)).all(1) & (
        (ratio > 0.50) & (ratio < 1.65)
    ).all(1)
    safe &= (disp[:, p.lock].max(1) <= 1e-10 * scale) & (disp.max(1) <= 1.05 * scale)
    turn = norm(n[:, p.hinges[:, 0]] - n[:, p.hinges[:, 1]])
    features = []
    for j, mask in enumerate(p.facts):
        fm = (p.face_ring >= 2 * j) & (p.face_ring <= 2 * j + 1)
        em = (p.ring[p.e].min(1) >= 2 * j) & (p.ring[p.e].min(1) <= 2 * j + 1)
        values = turn[:, mask]
        surface = raw[:, fm]
        total = area[:, fm].sum(1).clip(1e-12)
        dev = norm(surface.sum(1)) / total
        lengths = length[:, em]
        features += [
            np.sqrt((values**2).mean(1)),
            np.quantile(values, 0.9, axis=1),
            values.max(1),
            values.mean(1),
            1 - dev,
            total / (scale**2 * fm.sum()),
            lengths.std(1) / lengths.mean(1),
        ]
    # Broad departures measured in each candidate's own outer tangent plane.
    axis = unit(raw[:, (p.face_ring >= 2) & (p.face_ring <= 4)].sum(1))
    centre = x[:, p.ring == 3].mean(1)
    height = abs(((x - centre[:, None]) * axis[:, None]).sum(-1)) / scale
    features += [
        features[0] - features[7],
        features[7] - features[14],
        height[:, 0],
        height[:, p.ring == 1].mean(1),
        np.sqrt(np.mean((disp[:, p.active] / scale) ** 2, 1)),
        disp.max(1) / scale,
        np.mean(1 - dot[:, p.face_ring < 5], 1),
        np.abs(ratio - 1).max(1),
        np.full(len(x), p.lock[p.ring < 5].mean()),
    ]
    desc = np.stack(features, axis=1)
    if not np.isfinite(desc).all():
        raise ValueError("局部特征非有限数")
    return desc, safe
