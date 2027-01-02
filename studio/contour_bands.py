"""Identify closed sheets by material connectivity, not a ranking of widths.

The front of a native head is -Y. A part can be independent within a band
even though it is sewn to its neighbours elsewhere on the same mesh.
"""
import numpy as np

from morpheion_core.core import check, components, edge_key
from morpheion_core.profile_field import ring_edges, ring_paths


def ear_regions(mesh):
    """Mark the native pinnae and lock both sides of their welded seams."""
    ear = np.zeros(len(mesh['v']), np.int8)
    root = np.zeros(len(ear), bool)
    for chart in mesh.get('函数网格', {}).get('耳廓', ()):
        ear[chart['首点']:chart['末点']+1] = chart['侧']
        # The sewn collar closes the hole in the scalp. It may be part of
        # the main ring but must remain fixed. Free ear material may not.
        if '接区末点' in chart:
            ear[chart['首点']:chart['接区末点']+1] = 2*chart['侧']
        root[chart['根环']] = True
    locked = root | (ear != 0)
    if root.any():
        # Include the far corner of each incident quad across its diagonal.
        for face in mesh['faces']:
            if any(root[i] for i in face):
                locked[list(face)] = True
    return ear, locked


def in_band(p, faces, lo, hi):
    z = p[faces, 2]
    return faces[(z.min(1) < hi) & (z.max(1) > lo)]


def isolate(p, band, ear, target):
    """Return a triangle mask or an explanation. Never change the requested scope."""
    check(target in ('outline', 'front', 'face'), '轮廓目标须为 outline、front 或 face')
    labels = components(len(p), band.ravel(), band[:, [1, 2, 0]].ravel())
    group = labels[band[:, 0]]
    ids = np.unique(group)
    if not len(ids):
        return None, '截面带没有目标面'
    if target == 'outline':
        if len(ids) > 1:
            return None, '截面带含独立邻件，不能将合并包络当作单一目标'
        return np.ones(len(band), bool), None
    if len(ids) == 1:
        return None, '带内没有可独立分离的目标，请核对部位并避开合流处'
    if target == 'face':
        # Only entire components made from original auricle material may be
        # excluded. Never open the surface by removing individual ear faces.
        skin = np.unique(group[(ear[band] == 0).any(1)])
        if len(skin) != 1:
            return None, '无法仅凭原耳廓点号分离唯一头面，不能排除其他部件'
        keep = group == skin[0]
        if (abs(ear[band[keep]]) == 1).any() or not (abs(ear[band[~keep]]) == 1).all():
            return None, '自由耳廓与头面或接区未完整分离，请缩小高度带'
        return keep, None
    # Include the vertices of straddling triangles. A strict gap here proves
    # depth separation over every row, not just at the observation heights.
    y = p[band, 1]
    first = group[y.min(1).argmin()]
    keep = group == first
    if y[keep].max() >= y[~keep].min() or ear[band[keep]].any():
        return None, '前后环深度重叠或前环涉及耳廓，无法确认独立前环'
    return keep, None


def _cuts(p, band, levels):
    """Probe the operator's cuts and both sides of potential topology events.

    In a triangulated sheet, a regular interior vertex has two incident
    triangles with one higher and one lower neighbour. Order ties by material
    ID for this test only; probe actual heights, not perturbed geometry.
    """
    h = np.asarray(levels)
    samples = np.linspace(h[:-1], h[1:], 4, endpoint=False).T.ravel()[1:]
    z = p[:, 2]
    ids = np.unique(band)
    rank = np.empty(len(p), int)
    rank[ids[np.argsort(z[ids], kind='stable')]] = np.arange(len(ids))
    mid = np.take_along_axis(band, np.argsort(rank[band], axis=1)[:, 1:2], axis=1)
    count = np.bincount(mid.ravel(), minlength=len(p))
    critical = np.unique(z[ids[count[ids] != 2]])
    events = np.r_[h[0], critical[(critical > h[0]) & (critical < h[-1])], h[-1]]
    if len(events) > 2:
        samples = np.r_[samples, (events[1:]+events[:-1])/2]
    return np.unique(samples)


def _rings(p, band, ear, selected, z):
    edges, links = ring_edges(band, p[:, 2] >= z)
    a, b = p[edges[:, 0]], p[edges[:, 1]]
    xy = a[:, :2] + (b[:, :2]-a[:, :2])*((z-a[:, 2])/(b[:, 2]-a[:, 2]))[:, None]
    rings = []
    for path in ring_paths(len(edges), links):
        check(path is not None, '截面有开口或分叉')
        ids = edges[path]
        side = ear[ids]
        role = 'ear_L' if (side == 1).all() else 'ear_R' if (side == -1).all() else 'surface'
        x, y = xy[path].T
        rings.append(dict(role=role, x_mm=[float(x.min()), float(x.max())],
                          y_mm=[float(y.min()), float(y.max())], selected=bool(selected[ids[0, 0]])))
    rings.sort(key=lambda r: r['y_mm'][0])
    if len(rings) == 2 and all(r['role'] == 'surface' for r in rings):
        if rings[0]['y_mm'][1] < rings[1]['y_mm'][0]:
            rings[0]['role'], rings[1]['role'] = 'front', 'rear'
    return rings


def closed_band(p, band, lo, hi):
    """Require two opposite uses for each edge crossing the open band."""
    a, b = band.ravel(), band[:, [1, 2, 0]].ravel()
    inside = (np.minimum(p[a, 2], p[b, 2]) < hi) & (np.maximum(p[a, 2], p[b, 2]) > lo)
    a, b = a[inside], b[inside]
    keys = edge_key(a, b, len(p))
    up = np.sort(keys[a < b])
    return (not (a == b).any() and np.array_equal(up, np.sort(keys[b < a]))
            and (np.diff(up) > 0).all())


def check_ear_clearance(trace, p, ear, excluded):
    from contour_envelope import intrusion
    for side in (1, -1):
        faces = excluded[ear[excluded[:, 0]] == side]
        check((ear[faces] == side).all() and intrusion(trace, p[faces], side) is None,
              '独立耳廓与目标头面投影重叠或相切，不能确认轮廓归属')


def survey(p, band, ear, keep, levels):
    """Validate the whole band, including neighbours, before any trial."""
    samples = []
    summary = dict(multiple=samples)
    if not len(band):
        return summary, '截面带没有目标面'
    if (np.ptp(p[band, 2], axis=1) == 0).any():
        return summary, '截面带包含水平三角面，请先隔离目标表面'
    if not closed_band(p, band, levels[0], levels[-1]):
        return summary, '截面带有开口、多邻边或绕序异常'
    selected = np.zeros(len(p), bool)
    if keep is not None:
        selected[band[keep]] = True
    issue = None
    cuts = _cuts(p, band, levels)
    summary['cuts'] = len(cuts)
    for z in cuts:
        try:
            rings = _rings(p, band, ear, selected, z)
        except ValueError as exc:
            return summary, str(exc)
        if len(rings) > 1:
            samples.append(dict(z_mm=float(z), count=len(rings), rings=rings))
        if keep is not None and sum(r['selected'] for r in rings) != 1:
            issue = '出现多个截面环或目标环中断，请让整条带避开分叉和合流处'
    roles = {r['role'] for row in samples for r in row['rings']}
    hints = []
    if roles & {'ear_L', 'ear_R'}:
        hints.append('检测到独立耳廓环；保留双耳和耳根，只有标注不含耳且整带能分离时才可指定 target=face')
    if 'front' in roles:
        hints.append('前后分层（下颌处可能是颏与颈）；仅标注前环时，缩至合流前的独立带并指定 target=front')
    if hints:
        summary['guidance'] = hints
    return summary, issue
