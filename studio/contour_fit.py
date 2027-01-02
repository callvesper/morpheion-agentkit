"""Fit calibrated front-view outlines on one isolated band, without changing the source.

Only fitting observations belong here. This is not an independent projection audit.
The result is an ordinary section-deformation stroke, not a second mesh solver.
"""
import numpy as np

from head_sections import projected_bounds
from contour_envelope import envelope_error
from morpheion_core.core import check, components
from morpheion_core.forms import deform_sections
from morpheion_core.routes import number, vec


def _observations(bounds, targets):
    start, end = vec(bounds, 2, 1e6, "截面带上下界")
    check(isinstance(targets, list) and 1 <= len(targets) <= 62, "轮廓需要 1–62 个内部测站")
    last = start
    rows = []
    for row in targets:
        check(isinstance(row, (tuple, list)) and len(row) == 3, "每站需要高度、左界和右界")
        z = number(row[0], -1e6, 1e6, "测站高度")
        check(z - last > 1e-4 and end - z > 1e-4, "轮廓高度须在带内严格递增")
        left, right = [None if x is None else number(x, -1e6, 1e6, "轮廓边界") for x in row[1:]]
        check(left is None or right is None or left < right, "左界须小于右界")
        rows.append((z, left, right))
        last = z
    return start, end, rows


def _measure(v, f, rows):
    results = []
    for z, left, right in rows:
        edges = projected_bounds(v, f, z)
        if edges is None:
            return None
        dl, dr = edges[0] - left, edges[1] - right
        results.append(dict(z_mm=z, bounds_mm=list(edges), edge_error_mm=[dl, dr],
                            width_error_mm=dr-dl, center_error_mm=(dl+dr)/2))
    return results


def _peak(result):
    return max(max(abs(row['width_error_mm']), *map(abs, row['edge_error_mm'])) for row in result)


def fit_contour(mesh, *, seed, bounds, targets, limit=3., pins=None, tolerance=.01):
    """Compare unchanged, width-only and width+centre strokes from the SAME base.

    World mm, Z up, X right. Each target is [z, left, right]; mark an obscured
    edge with None. Non-fitted outcomes return a copy of the original vertices.
    """
    start, end, rows = _observations(bounds, targets)
    limit = number(limit, 1e-7, 1e5, '限移')
    tolerance = number(tolerance, 0., 1e5, '轮廓容差')
    check(isinstance(mesh, dict) and {'v','f'} <= mesh.keys(), '需要网格顶点和三角面')
    p, f = np.asarray(mesh['v'], float), np.asarray(mesh['f'])
    # Use the same mesh/index checks as the front-view measurement.
    projected_bounds(p, f, rows[0][0])
    check(type(seed) is int and 0 <= seed < len(p) and start < p[seed, 2] < end, '选点须在截面带内')
    pins = [] if pins is None else pins
    check(type(pins) is list and all(type(i) is int and 0 <= i < len(p) for i in pins), '保护点号无效')
    report = dict(independent_acceptance=False, tolerance_mm=tolerance, trials={},
                  bounds_mm=[start, end], targets_mm=[list(row) for row in rows], protected_ids=pins.copy())

    def retain(status, reason):
        return dict(report, status=status, reason=reason), p.copy()

    missing = [z for z, left, right in rows if left is None or right is None]
    if missing:
        report['missing_z_mm'] = missing
        return retain('missing', '轮廓边界缺测或被遮挡')
    # Never use a second component's silhouette to shrink the selected one.
    heights = p[f, 2]
    band = f[(heights.min(1) < end) & (heights.max(1) > start)]
    labels = components(len(p), band.ravel(), band[:, [1, 2, 0]].ravel())
    if not len(band) or (labels[band[:, 0]] != labels[seed]).any():
        return retain('missing', '截面带不是单一目标，请先隔离遮挡与邻件')
    if (np.ptp(p[band, 2], axis=1) == 0).any():
        return retain('blocked', '截面带包含水平三角面，请先隔离目标表面')
    before = _measure(p, f, rows)
    if before is None:
        return retain('missing', '测站没有投影区间')
    report.update(before=before, peak_before_mm=_peak(before))
    operator_mesh = dict(mesh, v=p, f=f)
    # Keep a single target for all three comparisons. Width-only must not
    # silently discard a small centre error from the continuous acceptance gate.
    goal = [[start, 0., 0., 0., 0.]]
    goal.extend([r['z_mm'], -r['width_error_mm'], 0., -r['center_error_mm'], 0.] for r in before)
    goal.append([end, 0., 0., 0., 0.])
    if report['peak_before_mm'] <= tolerance:
        # A matching outline does not prove the band is closed and unbranched.
        zero = [[z, 0., 0., 0., 0.] for z in [start, *(r[0] for r in rows), end]]
        try:
            deform_sections(operator_mesh, dict(选点=seed, 增量=zero, 保护=pins, 限移=limit))
            report['original_envelope'] = envelope_error(p, p, band, goal)
        except ValueError as exc:
            return retain('blocked', str(exc))
        if report['original_envelope']['peak_mm'] <= tolerance:
            return retain('unchanged', '原样已达标')

    accepted = []
    for mode in ('width', 'joint'):
        delta = goal if mode == 'joint' else [[z, w, 0., 0., 0.] for z, w, *_ in goal]
        spec = dict(选点=seed, 增量=delta, 保护=pins.copy(), 限移=limit)
        trial = report['trials'][mode] = dict(passed=False)
        try:
            stats, q = deform_sections(operator_mesh, spec)
        except ValueError as exc:
            trial['reason'] = str(exc)
            continue
        after = _measure(q, f, rows)
        if after is None:
            trial['reason'] = '修后轮廓缺测'
            continue
        peak = _peak(after)
        movement = float(np.linalg.norm(q-p, axis=1).max())
        trial.update(after=after, peak_mm=peak, movement_mm=movement,
                     protected_motion_mm=np.linalg.norm(q[pins]-p[pins],axis=1).tolist(),
                     between_mm=stats['全段峰差mm'], outside_mm=stats['带外峰移mm'])
        if peak > tolerance:
            trial['reason'] = '轮廓测站超差'
            continue
        try:
            trial['envelope'] = envelope_error(p, q, band, goal)
        except ValueError as exc:
            trial['reason'] = str(exc)
            continue
        if trial['envelope']['peak_mm'] > tolerance:
            trial['reason'] = '站间连续轮廓超差'
            continue
        trial['passed'] = True
        accepted.append((movement, peak, mode, spec, q))
    if not accepted:
        return retain('blocked', '无安全达标修形，保留原件')
    movement, peak, mode, spec, q = min(accepted, key=lambda item: item[:2])
    report.update(status='fitted', mode=mode, stroke={'截面变形': spec}, peak_after_mm=peak)
    return report, q
