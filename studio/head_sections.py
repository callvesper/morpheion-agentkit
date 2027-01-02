"""Internal design gauges for a native blank and uncropped projection of a mesh.

World millimetres, Z up, -Y forward. The eight legacy rulers returned by
segments() and measure() are used by generate head to control the blank.
Three use a Y cutoff to avoid the neck and rear cranium. Keep them separate
from visible widths: projected_span() measures the actual projected envelope
at one row, including anything extending beyond the face in that view.
"""

import numpy as np

from morpheion_core.core import check


def _section(points, faces, height, limit_y):
    """Intersect straddling triangles with Z=height, then clip each segment."""
    below = points[:, 2][faces] < height
    # A half-open edge test gives exactly two crossings per triangle, even
    # if a vertex lies on the plane. Face order keeps the two hits together.
    row, col = np.nonzero(below != np.roll(below, -1, axis=1))
    a = points[faces[row, col]]
    b = points[faces[row, (col + 1) % 3]]
    t = (height - a[:, 2]) / (b[:, 2] - a[:, 2])
    hits = a + t[:, None] * (b - a)
    hits[:, 2] = height
    if limit_y is None:
        return hits

    # Keep the crossing of the clipping plane too. Discarding the back
    # endpoints alone would make the width jump as an edge passes the cut.
    keep = hits[:, 1] <= limit_y
    i = 2 * np.flatnonzero(keep[::2] != keep[1::2])
    a, b = hits[i], hits[i + 1]
    t = (limit_y - a[:, 1]) / (b[:, 1] - a[:, 1])
    cut = a + t[:, None] * (b - a)
    cut[:, 1] = limit_y
    return np.concatenate((hits[keep], cut))


def _mesh(points, triangles):
    """Validate input shared by the rulers and projection routine."""
    p = np.asarray(points, dtype=float)
    faces = np.asarray(triangles)
    check(p.ndim == 2 and p.shape[1] == 3 and np.isfinite(p).all(), "头坯需要有限的三维毫米坐标")
    check(faces.ndim == 2 and faces.shape[1] == 3 and faces.size
          and faces.dtype.kind in "iu" and faces.min() >= 0 and faces.max() < len(p),
          "头坯需要从零开始的有效三角面索引")
    return p, faces


def projected_bounds(points, triangles, height, *, axis=0):
    """Outer orthographic bounds in mm at a Z row, or None for no visible interval.

    Use axis=0 for front X width, axis=1 for profile Y depth. Each projected
    triangle contributes its horizontal interval. This includes horizontal
    boundary edges on either end of the mesh. A point contact has zero width.
    The envelope includes disconnected parts, ears and neck. Its outer pixels
    alone cannot establish which anatomical region they belong to.
    """
    p, faces = _mesh(points, triangles)
    check(type(axis) is int and axis in (0, 1) and not isinstance(height, (bool, np.bool_))
          and isinstance(height, (float, int, np.floating, np.integer)) and np.isfinite(float(height)),
          "需要正面或侧面的有限投影高度")
    z = p[:, 2][faces]
    cross = (z.min(1) <= height) & (z.max(1) >= height)
    z = z[cross]
    x = p[:, axis][faces[cross]]
    dz = np.roll(z, -1, axis=1) - z
    end = np.roll(x, -1, axis=1)
    t = np.divide(height-z, dz, out=np.full_like(z, np.inf), where=dz != 0)
    # Every vertex on the slice is a hit, even on a wholly horizontal face.
    t[z == height] = 0.
    hit = (t >= 0) & (t <= 1)
    # Reuse the exact endpoint on a vertex row. Rounding x+(end-x)
    # could turn a tangency into a sliver far outside the real span.
    ends = np.where(t == 1., end, x + np.where(hit, t, 0.) * (end-x))
    lo = np.where(hit, ends, np.inf).min(1)
    hi = np.where(hit, ends, -np.inf).max(1)
    spans = hi > lo
    if not spans.any():
        return None
    return float(lo[spans].min()), float(hi[spans].max())


def projected_span(points, triangles, height, *, axis=0):
    """Full width, not the cropped design gauge used by measure()."""
    bounds = projected_bounds(points, triangles, height, axis=axis)
    return None if bounds is None else bounds[1] - bounds[0]


def segments(points, triangles):
    """Internal blank gauges, returned as {dimension: [[x,y,z], [x,y,z]]}.

    Both absolute heights start at Z=0. All other endpoints are actual
    surface contacts in ascending order along the measured axis.
    """
    p, faces = _mesh(points, triangles)
    x, y, z = p.T
    used = np.zeros(len(p), dtype=bool)
    used[faces] = True
    # Same central registration window as head_surface.chin_silhouette.
    front = used & (abs(x) < 12) & (y < -54)
    check(front.any(), "头坯缺少颏底，请检查毫米坐标、Z 向上和 -Y 朝前")
    chin = p[np.where(front, z, np.inf).argmin()]
    crown = p[np.where(used, z, -np.inf).argmax()]
    result = {}
    for key, point in (("crown_z", crown), ("chin_z", chin)):
        result[key] = [[float(point[0]), float(point[1]), 0.0], point.tolist()]

    # Cull once for all six cuts. The lower face shortens around the
    # midface, so keep the jaw 60% of the way from the chin to the cheek.
    a, b, c = z[faces].T
    lo = np.minimum(np.minimum(a, b), c)
    hi = np.maximum(np.maximum(a, b), c)
    cheek = 132.
    jaw = .4 * chin[2] + .6 * cheek
    for key, height, axis, limit_y in (
        ("face_width", cheek, 0, -30.),
        ("jaw_width", jaw, 0, -30.),
        ("chin_width", chin[2] + 8., 0, -42.),
        ("skull_width", 205., 0, None),
        ("skull_depth", 175., 1, None),
        ("neck_width", 32., 0, None),
    ):
        crossing = faces[(lo < height) & (hi >= height)]
        hits = _section(p, crossing, height, limit_y)
        check(len(hits), f"头坯缺少 {key} 截面")
        v = hits[:, axis]
        first, last = v.argmin(), v.argmax()
        check(v[first] < 0 < v[last], f"头坯 {key} 截面未覆盖两侧")
        result[key] = hits[[first, last]].tolist()
    return result


def measure(points, triangles):
    """Read the eight internal blank gauges in mm without rounding for inverse fitting."""
    values = {}
    for key, (a, b) in segments(points, triangles).items():
        axis = 2 if key.endswith("_z") else 1 if key == "skull_depth" else 0
        values[key] = b[axis] - a[axis]
    return values
