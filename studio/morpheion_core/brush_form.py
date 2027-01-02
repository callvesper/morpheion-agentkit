"""Explicit form strokes: resolve skewed quads and measure the added relief."""
import numpy as np

from .core import check
from .inspect_surface import LIMIT, fit, graph, ring, unit
from .strain import Meter

PROFILE = 'material-v1'
MODES = ('推拉', '抓取', '膨胀', '收缩')


def walk_edges(mesh, edges):
    """Use both diagonals only inside an actual, gently bent convex quad.

    A single display diagonal forces a long detour through a corner of a
    skew quad. It can make a near neighbour look like a different sheet.
    Never add a route across a slit, distant patch or sharply folded quad.
    """
    quads = mesh.get('四边形')
    if quads is None:
        quads = [face for face in mesh.get('faces', ()) if len(face) == 4]
    if not len(quads):
        return edges
    quads = np.asarray(quads, int)
    v = mesh['v'][quads]
    d = np.roll(v, -1, axis=1)-v
    n = unit(np.cross(d, np.roll(d, -1, axis=1)))
    # All four oriented corner normals must agree, on either split.
    ok = (n @ n.transpose(0, 2, 1)).min(axis=(1, 2)) > np.cos(np.deg2rad(12.))
    # Native quads use 0–2 for display; the walk also needs 1–3.
    return np.vstack((edges, quads[ok, 1::2]))


def measure_increment(p, q, faces, moved, radius, limit):
    """Inspect a fixed material stencil. A pre-existing curve isn't a new V.

    Keep all incident pairs, including the boundary to stationary triangles.
    The signed hinge change also detects a reversal at equal absolute angle.
    """
    touch = moved.copy()
    touch[faces[moved[faces].any(1)]] = True
    local = faces[touch[faces].any(1)]
    ix, index = np.unique(local, return_inverse=True)
    meter = Meter(p[ix], index.reshape(-1, 3))
    strain, _ = meter.measure(q[ix], limit, np.pi*radius**2, ix)
    check(not strain['超限'], '塑形应变超限：' + '、'.join(strain['超限']))
    check(strain['折角差度'] <= LIMIT, '塑形同边有向折角变化超过 2°，请增大半径或减小幅度')

    edges, nbr, normal, bad, _ = graph(p, faces)
    affected = moved.copy()
    for _ in range(3):
        affected[edges[affected[edges].any(1)]] = True
    blocked = np.r_[bad, False]
    centers = np.flatnonzero(affected & ~bad & ~blocked[nbr[:-1]].any(1))
    check(len(centers) and moved[centers].sum() == moved.sum(), '塑形作用区包含缺测点')
    shift = q-p
    peaks = np.zeros(2)
    for start in range(0, len(centers), 1024):
        ids = centers[start:start+1024]
        near = nbr[ids]
        reference = p[near.min(1)]-p[ids]
        for i in range(2):
            near = ring(nbr, near, ids)
            valid, angle, _, _, _ = fit(p, ids, near, normal[ids], reference, increment=shift)
            valid &= ~blocked[near].any(1)
            check(not (moved[ids] & ~valid).any(), '塑形增量存在缺测点')
            peaks[i] = max(peaks[i], abs(angle[valid]).max(initial=0.))
    check(peaks.max() <= LIMIT, '塑形位移场折角超过 2°，请增大半径或减小幅度')
    return dict(signed_turn_deg=strain['折角差度'], relief_hinge_deg=peaks.round(6).tolist(),
                stretch_ratio=strain['主伸缩比'])
