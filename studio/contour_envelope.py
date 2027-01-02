"""Bound the error between fitted triangle outlines and the requested cubic stroke.

Between consecutive vertex heights each crossing edge is an affine function
of Z. Split again wherever the extremal edge changes, for BOTH meshes. On
each resulting interval the error is a cubic; its only possible extrema are
the endpoints and the real roots of its derivative. No fixed sampling pitch.
"""
import numpy as np

from morpheion_core.core import check
from morpheion_core.sweep import interpolate


def _switches(left, right):
    """Interior knots of the upper envelope of lines given by their endpoints."""
    top = left.max()
    if right[left == top].max() == right.max():
        return
    i = int(np.argmax(np.where(left == top, right, -np.inf)))
    while True:
        # Only a line ending higher can overtake the current winner. Its
        # endpoint advantage strictly increases each time, including ties at t=0.
        candidates = np.flatnonzero(right > right[i])
        if not len(candidates):
            return
        d = left[i] - left[candidates]
        cross = d / (d + (right[candidates] - right[i]))
        pos = int(cross.argmin())
        i = candidates[pos]
        yield float(cross[pos])


def _outline_pieces(p, q, faces, stations):
    # With a second mesh, return the change in the two envelopes; without
    # one, keep the actual left/right traces for assembly ownership tests.
    if q is not None:
        check(np.array_equal(p[:, 2], q[:, 2]), '轮廓校验需要相同高度')
    z = p[:, 2]
    edges = np.stack([faces.ravel(), faces[:, [1, 2, 0]].ravel()], axis=1)
    # Keep one copy per undirected edge, including inconsistent face windings.
    ids = np.unique(np.sort(edges, axis=1), axis=0)
    lo, hi = np.where((z[ids[:, 0]] < z[ids[:, 1]])[:, None], ids, ids[:, ::-1]).T
    active = (z[lo] < z[hi]) & (z[lo] < stations[-1]) & (z[hi] > stations[0])
    lo, hi = lo[active], hi[active]
    low, high = z[lo], z[hi]
    events = np.unique(np.r_[low, high, stations])
    events = events[(events >= stations[0]) & (events <= stations[-1])]
    x = p[:, :1] if q is None else np.column_stack((p[:, 0], q[:, 0]))
    a, b = x[lo], x[hi]
    # Split at changes of the extremal edge even when neither end is a vertex.
    pieces = []
    for start, stop in zip(events[:-1], events[1:]):
        idx = np.flatnonzero((low <= start) & (high >= stop))
        check(len(idx), '轮廓带内有空缺高度')
        h = (high[idx] - low[idx])[:, None]
        slope = (b[idx] - a[idx]) / h
        left = a[idx] + slope * (start-low[idx])[:, None]
        right = b[idx] - slope * (high[idx]-stop)[:, None]
        cuts = {0., 1.}
        for u, v in zip(left.T, right.T):
            cuts.update(_switches(u, v))
            cuts.update(_switches(-u, -v))
        knots = np.array(sorted(cuts))
        values = left[None, :, :] + knots[:, None, None]*(right-left)[None, :, :]
        low_x, high_x = values.min(1), values.max(1)
        if q is None:
            trace = np.column_stack((low_x, high_x))
        else:
            dl, dr = np.diff(low_x, axis=1), np.diff(high_x, axis=1)
            trace = np.column_stack((dl, dr, dr-dl))
        heights = start+(stop-start)*knots
        pieces.append(np.column_stack((heights[:-1], heights[1:], trace[:-1], trace[1:])))
    return np.vstack(pieces)


def outline_trace(points, faces, bounds):
    return _outline_pieces(points, None, faces, bounds)


def intrusion(trace, triangles, side=0):
    """Find a row where another triangle can redefine the reference outline.

    New interior geometry must stay strictly inside. Explicitly separated
    ears must stay strictly outside on their own side. On each trace piece
    differences are affine along each clipped edge: test both endpoints,
    including horizontal edges and contacts between observation rows.
    """
    if not len(triangles):
        return None
    a = triangles.reshape(-1, 3)[:, [0, 2]]
    b = np.roll(triangles, -1, axis=1).reshape(-1, 3)[:, [0, 2]]
    flip = a[:, 1] > b[:, 1]
    a[flip], b[flip] = b[flip], a[flip]
    xmin, xmax = triangles[:, :, 0].min(), triangles[:, :, 0].max()
    for start, end, l0, r0, l1, r1 in trace:
        if end <= start:
            continue
        if not side and xmin > max(l0, l1) and xmax < min(r0, r1):
            continue
        hit = (a[:, 1] <= end) & (b[:, 1] >= start)
        if not hit.any():
            continue
        p, q = a[hit], b[hit]
        dz = q[:, 1]-p[:, 1]
        for z, t in ((start, 0.), (end, 1.)):
            w = np.clip(np.divide(z-p[:, 1], dz, out=np.full_like(dz, t), where=dz != 0), 0., 1.)
            x, height = (p+(q-p)*w[:, None]).T
            u = (height-start)/(end-start)
            left, right = l0+u*(l1-l0), r0+u*(r1-r0)
            if side:
                bad = x <= right if side > 0 else x >= left
            else:
                bad = (x <= left) | (x >= right)
            if bad.any():
                return float(height[bad][0])
    return None


def envelope_error(p, q, faces, delta):
    """Continuous left, right and full-width error against a flat-ended stroke."""
    stations = np.asarray(delta, float)
    pieces = _outline_pieces(p, q, faces, stations[:, 0])
    # Four values determine the cubic exactly (not a four-point acceptance test).
    t = np.linspace(0., 1., 4)
    start, end = pieces[:, 0], pieces[:, 1]
    z = start[:, None]+(end-start)[:, None]*t
    profile = interpolate(stations, 1, at=z.ravel(), flat_ends=True)
    width, center = profile[:, 1], profile[:, 3]
    target = np.stack((center-width/2, center+width/2, width), axis=1).reshape(-1, 4, 3)
    actual = pieces[:, None, 2:5]*(1-t[:, None]) + pieces[:, None, 5:8]*t[:, None]
    error = actual-target
    check(np.isfinite(error).all(), '站间轮廓误差非有限')
    inv = np.linalg.inv(np.vander(t, increasing=True))
    d, c, b, a = (inv @ error).transpose(1, 0, 2)
    peaks = np.abs(error[:, 0, :])
    where = np.broadcast_to(start[:, None], peaks.shape).copy()

    def update(u, value):
        hit = np.abs(value) > peaks
        np.copyto(where, start[:, None] + (end-start)[:, None]*u, where=hit)
        peaks[hit] = np.abs(value[hit])

    update(1., error[:, -1, :])
    # Solve 3*a*t^2 + 2*b*t + c = 0 without cancellation. c/r also
    # gives the single root of the linear derivative when a == 0.
    disc = b*b - 3*a*c
    r = -b - np.copysign(np.sqrt(np.maximum(disc, 0.)), b)
    for num, den in ((r, 3*a), (c, r)):
        u = np.divide(num, den, out=np.zeros_like(c), where=(disc >= 0) & (den != 0))
        u = np.clip(u, 0., 1.)
        update(u, ((a*u+b)*u+c)*u+d)
    i, j = np.unravel_index(peaks.argmax(), peaks.shape)
    return dict(peak_mm=float(peaks[i, j]), z_mm=float(where[i, j]),
                metric=('left', 'right', 'width')[j], intervals=len(pieces))
