"""NumPy inference for explicit, same-topology surface proposals. No training dependencies."""

from pathlib import Path
from zipfile import ZipFile
import numpy as np
from morpheion_agentkit.core import check
from rank_geometry import METHODS, inspect, propose, norm
from storage import sha

SHAPES = {
    "threshold": (5,),
    "mean": (5, 90),
    "std": (5, 90),
    "0_weight": (5, 40, 90),
    "0_bias": (5, 40),
    "2_weight": (5, 16, 40),
    "2_bias": (5, 16),
    "4_weight": (5, 1, 16),
    "4_bias": (5, 1),
}


def archive(p, names, limit):
    with ZipFile(p) as z:
        files = z.infolist()
        check(
            len(files) == len({f.filename for f in files})
            and {f.filename for f in files} == {n + ".npy" for n in names},
            "NPZ 字段异常或重复",
        )
        check(sum(f.file_size for f in files) <= limit, "NPZ 超出读取预算")
    with np.load(p, allow_pickle=False) as z:
        return {n: z[n] for n in names}


def load_pack(path, expected):
    path = Path(path)
    check(sha(path) == expected, "权重摘要不符")
    names = ["schema"] + [region + "_" + s for region in ("face", "cloth") for s in SHAPES]
    arrays = archive(path, names, 1 << 20)
    check(sha(path) == expected and np.array_equal(arrays.pop("schema"), [1]), "权重版本或摘要变化")
    pack = {}
    for kind in ("face", "cloth"):
        row = {key: arrays[kind + "_" + key] for key in SHAPES}
        for key, val in row.items():
            check(
                val.shape == SHAPES[key] and val.dtype.kind == "f" and np.isfinite(val).all(),
                "权重数值或维度异常",
            )
        check((row["std"] > 0).all() and (row["threshold"] >= 0).all(), "归一化尺度或门槛无效")
        pack[kind] = row
    return pack


def scores(w, x):
    # x: [jobs, choices, 30]. Only choice zero is special. All other IDs are interchangeable.
    check(x.ndim == 3 and x.shape[-1] == 30 and np.isfinite(x).all(), "局部描述无效")
    ref = np.broadcast_to(x[:, :1], x.shape)
    joined = np.concatenate((x, ref, x - ref), axis=-1).reshape(-1, 90)
    a = np.clip((joined[None] - w["mean"][:, None]) / w["std"][:, None], -6, 6).astype(np.float32)
    for k in ("0", "2", "4"):
        a = a @ w[k + "_weight"].transpose(0, 2, 1) + w[k + "_bias"][:, None, :]
        if k != "4":
            a = a / (1 + np.exp(np.clip(-a, -80, 80)))
    value = a.reshape((5,) + x.shape[:2])
    check(np.isfinite(value).all(), "模型评分无效")
    return value - value[:, :, :1]


def vote(w, x, ok):
    score = scores(w, x[None])[:, 0]
    masked = np.where(ok[None], score, -np.inf)
    picks = np.where(masked.max(1) > w["threshold"], masked.argmax(1), 0)
    tally = np.bincount(picks, minlength=len(x))
    winner = int(tally.argmax()) if tally.max() >= 3 else 0
    # A review queue is separate from the majority recommendation. No votes means keep.
    queue = sorted(
        [int(j) for j in np.flatnonzero(ok) if j], key=lambda j: (-tally[j], -np.median(score[:, j]), j)
    )
    return winner, queue, score, tally


def propose_at(graph, anchor, custom=None):
    patch = graph.crop(anchor)
    observed = graph.v[patch.ids]
    if custom is None:
        variants = propose(patch, observed)
        names = METHODS
    else:
        check(
            custom.ndim == 3
            and custom.shape[1:] == graph.v.shape
            and 1 <= len(custom) <= 11
            and np.isfinite(custom).all(),
            "外部候选需要 1–11 组同点序坐标",
        )
        allowed = np.zeros(len(graph.v), bool)
        allowed[patch.ids[patch.active]] = True
        check(not np.any(custom[:, ~allowed] != graph.v[~allowed]), "外部候选移动了保护圈或范围外的点")
        variants = np.concatenate([observed[None], custom[:, patch.ids]])
        names = ["原样"] + [f"候选 {i + 1}" for i in range(len(custom))]
    return patch, variants, names


def evaluate(patch, variants, limit=None, fixed=()):
    original = variants[0]
    x, ok = inspect(patch, variants, original)
    check(ok[0], "基线曲面退化")
    distance = norm(variants - original[None])
    peak = distance.max(1)
    fixed_mask = np.isin(patch.ids, fixed)
    reasons = [[] for _ in variants]
    for i in range(1, len(variants)):
        if not ok[i]:
            reasons[i].append("翻面、尺度或邻圈")
        if limit is not None and peak[i] > limit:
            reasons[i].append("限移")
        if np.any(distance[i, fixed_mask] > 0):
            reasons[i].append("固定点")
        if peak[i] <= 1e-12:
            reasons[i].append("无变化")
        ok[i] = not reasons[i]
    return x, ok, peak, reasons


def deviation(v, tri, edge):
    """Angle in degrees between an area-weighted vertex normal and a linear local field.

    Fit the adjacent normals as a linear function of tangent-plane offset; the
    residual suppresses uniform turns on irregular meshes. No central value in the fit.
    """
    from rank_geometry import normals, unit

    n = normals(v, tri)
    i, j = np.concatenate([edge, edge[:, ::-1]]).T
    basis = np.eye(3)[np.abs(n).argmin(1)]
    u = unit(np.cross(n, basis))
    w = np.cross(n, u)
    delta = v[j] - v[i]
    uv = np.stack([(delta * u[i]).sum(1), (delta * w[i]).sum(1)], 1)
    weight = 1.0 / np.maximum(norm(delta), 1e-12)
    a = np.column_stack([weight, weight[:, None] * uv])
    lhs = np.zeros((len(v), 3, 3))
    rhs = lhs.copy()
    np.add.at(lhs, i, a[:, :, None] * a[:, None, :])
    np.add.at(rhs, i, a[:, :, None] * (weight[:, None] * n[j])[:, None, :])
    # Tikhonov regularization preserves scale invariance of the two slope terms.
    lhs += np.diag([0, 1e-6, 1e-6])
    estimate = unit(np.linalg.solve(lhs, rhs)[:, 0])
    return np.degrees(np.arctan2(norm(np.cross(n, estimate)), (n * estimate).sum(1)))


def gauges(p, v):
    errors = deviation(v, p.f, p.e)
    core = errors[(p.ring <= 1) & ~p.lock]
    near = errors[(p.ring >= 2) & (p.ring <= 5) & ~p.lock]
    check(len(core) and len(near), "缺少有效核心或邻圈")
    return np.array([np.sqrt(np.mean(core**2)), np.sqrt(np.mean(near**2)), np.max(near)])


def gate(base, candidate, goal):
    if base[0] <= goal["原样上限度"]:
        return ["原样已满足"]
    out = []
    if candidate[0] > base[0] * (1 - goal["最小降幅"]):
        out.append("改善不足")
    if np.any(candidate[1:] > base[1:] + goal["邻圈余量度"]):
        out.append("邻圈退化")
    return out


def locality(v, f, seeds):
    """Keep two extra rings for exact incidence/fan tests at the seven-ring perimeter."""
    from rank_geometry import Graph

    if len(v) < 3000:
        return Graph(v, f), None
    mask = np.zeros(len(v), bool)
    mask[seeds] = True
    for _ in range(9):
        mask[f[mask[f].any(1)]] = True
    ids = np.flatnonzero(mask)
    inv = np.full(len(v), -1)
    inv[ids] = np.arange(len(ids))
    t = inv[f[mask[f].all(1)]]
    check(len(t) > 0, "定位点没有相邻三角面")
    return Graph(v[ids], t), ids
