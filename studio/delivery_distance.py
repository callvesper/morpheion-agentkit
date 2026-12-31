"""Bounded surface-to-surface distance and touching triangle pairs in world mm.

No vertex correspondence, consistent winding or solid interior is assumed. An
object enclosed without touching another one has positive surface clearance.
"""
from dataclasses import dataclass

import numpy as np

from morpheion_core.core import check


@dataclass
class Budget:
    """Remaining work over all requested relations in one inspection."""
    faces: int = 1_000_000
    boxes: int = 6_000_000
    candidates: int = 500_000


def _dot(x, y):
    return np.einsum("...i,...i->...", x, y)


def _triangles(mesh):
    v, f = np.asarray(mesh["v"]), np.asarray(mesh["f"])
    check(v.ndim == 2 and v.shape[1] == 3 and v.dtype.kind in "fiu" and
          f.ndim == 2 and f.shape[1] == 3 and f.dtype.kind in "iu" and
          0 < len(f) <= 250_000 and 0 <= f.min() <= f.max() < len(v),
          "Relation requires a valid mesh with 1–250000 triangles")
    tri = np.asarray(v[f], dtype=np.float64)
    check(np.isfinite(tri).all() and np.abs(tri).max() <= 1e12, "Invalid relation coordinates")
    a, b, c = tri.transpose(1, 0, 2)
    n = np.cross(b - a, c - a)
    longest = np.maximum.reduce([_dot(x, x) for x in (b - a, c - a, c - b)])
    check(np.all(_dot(n, n) > (longest * 1e-12)**2), "Degenerate relation triangle")
    return tri


def _tree(tri):
    """Group nearby leaves by interleaving the bits of their box centers."""
    lo, hi = tri.min(1), tri.max(1)
    mid = (lo + hi) * .5
    span = np.ptp(mid, axis=0)
    xyz = ((mid - mid.min(0)) / np.where(span > 0, span, 1) * 1023).astype(np.uint32)
    key = np.zeros(len(tri), dtype=np.uint32)
    for bit in range(10):
        for axis in range(3):
            key |= ((xyz[:, axis] >> bit) & 1) << (3*bit + axis)
    order = key.argsort(kind="stable")
    lo, hi = lo[order], hi[order]
    levels = [(lo, hi)]
    while len(lo) > 1:
        ids = np.arange(0, len(lo), 2)
        lo, hi = np.minimum.reduceat(lo, ids, 0), np.maximum.reduceat(hi, ids, 0)
        levels.append((lo, hi))
    return tri[order], levels


def _face(a, edges, b):
    """Point to face interiors and edges piercing that face, in both windings."""
    normal = np.cross(edges[:, 0], edges[:, 1])
    normal /= np.sqrt(_dot(normal, normal))[:, None]
    d = _dot(b - a[:, :1], normal[:, None])
    # Signed half-spaces at the three vertices of B against all edges of A.
    signs = _dot(b[:, :, None] - a[:, None], np.cross(normal[:, None], edges)[:, None])
    inner = np.all(signs >= 0, axis=2)
    best = np.where(inner, d*d, np.inf).min(1)
    end = np.roll(d, -1, axis=1)
    crosses = ((d > 0) & (end < 0)) | ((d < 0) & (end > 0))
    if crosses.any():
        t = np.divide(d, d - end, out=np.zeros_like(d), where=crosses)
        at_plane = signs + t[:, :, None] * (np.roll(signs, -1, axis=1) - signs)
        best[np.any(crosses & (at_plane >= 0).all(2), axis=1)] = 0
    return best


def _distance2(a, b):
    """Finite triangle distance. Edge minima include endpoints and interior pairs."""
    u, v = np.roll(a, -1, axis=1) - a, np.roll(b, -1, axis=1) - b
    best = np.minimum(_face(a, u, b), _face(b, v, a))
    # All nine edge pairs per triangle. Parallel edges always attain a
    # minimum at an endpoint projected onto the opposite finite edge.
    u, v = u[:, :, None], v[:, None]
    w = b[:, None] - a[:, :, None]
    for direction in (u, -v):
        t = (_dot(w, direction) / _dot(direction, direction)).clip(0, 1)
        rem = w - t[..., None]*direction
        best = np.minimum(best, _dot(rem, rem).min((1, 2)))
    n = np.cross(u, v)
    size2 = _dot(n, n)
    s = _dot(np.cross(w, v), n)
    t = _dot(np.cross(w, u), n)
    interior = (s > 0) & (s < size2) & (t > 0) & (t < size2)
    line2 = np.divide(_dot(w, n)**2, size2, out=np.full_like(size2, np.inf), where=interior)
    return np.minimum(best, line2.min((1, 2)))


def relation(mesh_a, mesh_b, *, budget=None):
    """Return the minimum gap and the number of distinct touching face pairs.

    Numerical contact also includes distances within 64 double-precision units
    of roundoff at the input scale. Never return a partial count on exhaustion.
    """
    budget = budget if budget is not None else Budget()
    budget.faces -= len(mesh_a["f"]) + len(mesh_b["f"])
    check(budget.faces >= 0, "Relation face budget exceeded")
    a, tree_a = _tree(_triangles(mesh_a))
    b, tree_b = _tree(_triangles(mesh_b))
    eps = 64 * np.spacing(max(1., np.abs(a).max(), np.abs(b).max()))
    best, hits = np.inf, 0
    i, j = np.zeros(1, dtype=np.intp), np.zeros(1, dtype=np.intp)
    root = max(len(tree_a), len(tree_b)) - 1
    for level in range(root, -1, -1):
        la, ha = tree_a[min(level, len(tree_a)-1)]
        lb, hb = tree_b[min(level, len(tree_b)-1)]
        if level < len(tree_a)-1:
            i, j = np.r_[2*i, 2*i+1], np.tile(j, 2)
            valid = i < len(la)
            i, j = i[valid], j[valid]
        if level < len(tree_b)-1:
            i, j = np.tile(i, 2), np.r_[2*j, 2*j+1]
            valid = j < len(lb)
            i, j = i[valid], j[valid]
        budget.boxes -= len(i)
        check(budget.boxes >= 0 and len(i) <= 1_000_000, "Relation box budget exceeded")
        sep = np.maximum(0, np.maximum(la[i] - hb[j], lb[j] - ha[i]))
        lower = _dot(sep, sep)
        # A sample of actual vertices only tightens the upper bound. All
        # boxes capable of improving it or touching the other surface survive.
        sample = np.argpartition(lower, min(len(i)-1, 63))[:64]
        shift = a[i[sample] << level, :, None] - b[j[sample] << level, None, :]
        best = min(best, np.sqrt(_dot(shift, shift).min()))
        keep = lower <= (best + eps)**2
        i, j = i[keep], j[keep]
        check(len(i), "Unresolved relation bounds")
    lower = lower[keep]
    order = lower.argsort()
    for start in range(0, len(order), 4096):
        batch = order[start:start+4096]
        batch = batch[lower[batch] <= (best + eps)**2]
        if not len(batch):
            break
        budget.candidates -= len(batch)
        check(budget.candidates >= 0, "Relation triangle pair budget exceeded")
        distances = _distance2(a[i[batch]], b[j[batch]])
        check(np.isfinite(distances).all(), "Unresolved relation distance")
        best = min(best, np.sqrt(distances.min()))
        hits += int(np.count_nonzero(distances <= eps**2))
    return dict(distance_mm=0. if hits else float(best), intersection_pairs=hits)
