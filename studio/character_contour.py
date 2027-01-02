"""One optional, reversible front contour revision on the uncut native head."""
from hashlib import sha256

import numpy as np

from contour_bands import check_ear_clearance, closed_band, ear_regions, in_band, isolate
from contour_envelope import intrusion, outline_trace
from contour_fit import fit_contour
from head_sections import projected_bounds
from morpheion_core.core import check
from morpheion_core.routes import number, vec


def calibrated_request(data, ref, crown_z):
    """Convert unscaled, crop-relative image rows to ascending native Z once."""
    check(type(data) is dict and {'bounds_y_px', 'rows_px'} <= data.keys()
          <= {'bounds_y_px', 'rows_px', 'limit_mm', 'tolerance_mm', 'pins', 'target'}, '轮廓拟合字段无效')
    check(data.get('target', 'outline') in ('outline', 'front', 'face'), '轮廓目标须为 outline、front 或 face')
    w, h = ref['front']['source_size']
    top, bottom = vec(data['bounds_y_px'], 2, h, '轮廓带的顶行和底行')
    check(ref['top_y'] <= top < bottom <= ref['chin_y'] < h, '轮廓带须在颅顶与颏底之间')
    scale = ref['mm_per_pixel']

    def z(y):
        return crown_z - (y-ref['top_y'])*scale

    rows = data['rows_px']
    check(type(rows) is list and 1 <= len(rows) <= 62, '轮廓需要 1–62 行')
    targets = []
    last = top
    for row in rows:
        check(type(row) is list and len(row) == 3, '轮廓行需要 [行号, 左界, 右界]')
        y = number(row[0], 0, h-1, '轮廓行号')
        check(last < y < bottom, '轮廓行须在带内自上而下排列')
        edges = [None if x is None else (number(x, 0, w-1, '边界像素')-ref['center_x'])*scale
                 for x in row[1:]]
        check(None in edges or edges[0] < edges[1], '轮廓左界必须小于右界')
        targets.append([z(y), *edges])
        last = y
    request = dict(bounds=[z(bottom), z(top)], targets=targets[::-1], pins=data.get('pins', []),
                   limit=data.get('limit_mm', 3.), tolerance=data.get('tolerance_mm', .1))
    if 'target' in data:
        request['target'] = data['target']
    return request


def _digest(mesh):
    # Vertex order, triangles and polygon boundaries must all match the cached base.
    h = sha256()
    for data, dtype in ((mesh['v'], '<f8'), (mesh['f'], '<i8'),
                        ([i for face in mesh['faces'] for i in (*face, -1)], '<i8')):
        a = np.asarray(data, dtype=dtype)
        h.update(str(a.shape).encode('ascii'))
        h.update(a.tobytes())
    return h.hexdigest()


def revise(mesh, request, previous):
    """Re-evaluate from the unedited mesh. Never accumulate multiple strokes."""
    baseline = _digest(mesh)
    if previous is not None:
        check(request is None and type(previous) is dict and
              previous.keys() == {'baseline_sha256', 'request', 'result_sha256'}, '轮廓修订格式错误')
        check(previous['baseline_sha256'] == baseline, '轮廓修订基底或拓扑已改变，请先撤回再重新测量')
        request = previous['request']
    required = {'bounds', 'targets', 'pins', 'limit', 'tolerance'}
    check(type(request) is dict and required <= request.keys() <= required | {'target'}, '无效的轮廓拟合参数')
    number(request['limit'], 1e-7, 3., '头部轮廓限移 mm')
    number(request['tolerance'], 0., .5, '头部轮廓容差 mm')
    check(type(request['pins']) is list, '保护点需要点号数组')
    lo, hi = vec(request['bounds'], 2, 1e6, '轮廓高度带')
    height = mesh['v'][:, 2]
    candidates = np.flatnonzero((height > lo) & (height < hi))
    check(len(candidates), '轮廓带内没有原网格点')
    if request.get('target', 'outline') == 'outline':
        seed = int(candidates[np.argmin(abs(height[candidates]-(lo+hi)/2))])
    else:
        # The most anterior vertex proposes a seed only. The fitter still
        # requires a unique component and independently checks its identity.
        seed = int(candidates[mesh['v'][candidates, 1].argmin()])
    report, vertices = fit_contour(mesh, seed=seed, **request)
    report['replayed'] = previous is not None
    if report['status'] not in ('unchanged', 'fitted'):
        return mesh, None, report
    revised = dict(mesh, v=vertices)
    record = dict(baseline_sha256=baseline, request=request, result_sha256=_digest(revised))
    check(previous is None or previous == record, '无法复现轮廓修订结果，已拒绝输出')
    return revised, record, report


def _assembled_band(v, band, source_ids, native, request, eyes):
    """Re-establish scope after eye/mouth cuts, compaction and body assembly."""
    target = request.get('target', 'outline')
    bounds = request['bounds']
    ear, protected = ear_regions(native)
    original = in_band(native['v'], native['f'], *bounds)
    if target != 'outline':
        keep, reason = isolate(native['v'], original, ear, target)
        check(keep is not None, reason)
        outside = original[~keep]
        protected[outside] = True
        original = original[keep]
    ids = np.flatnonzero(protected)
    pos = np.searchsorted(source_ids, ids)
    expected = native['v'][ids].copy()
    if eyes and eyes.get('recess'):
        # Compare against the same assembly without the stroke. Orbit depth
        # also acts on the untouched skin, including some ear/neck vertices.
        from character_eye import orbit_offset
        expected[:, 1] += eyes['recess'] * orbit_offset(expected, eyes.get('eye_x', 31.5), eyes['eye_z'])
    check((pos < len(source_ids)).all() and np.array_equal(source_ids[pos], ids)
          and np.allclose(v[pos], expected, rtol=0., atol=1e-8), '装配后耳根或非目标环发生变化')
    if target != 'outline':
        tags = np.zeros(len(v), np.int8)
        valid = source_ids < len(ear)
        tags[np.flatnonzero(valid)] = ear[source_ids[valid]]
        keep, reason = isolate(v, band, tags, target)
        check(keep is not None, reason)
        check(set(map(tuple, source_ids[band[~keep]])) == set(map(tuple, outside)), '装配后目标环归属改变')
        excluded, band = band[~keep], band[keep]

    # Eye and mouth cuts legitimately replace interior faces. Only unchanged
    # material triangles with the same XZ may witness the exterior boundary.
    # Both the deleted and inserted triangles must be strictly inside it.
    same = np.zeros(len(source_ids), bool)
    valid = source_ids < len(ear)
    same[valid] = (abs(v[np.flatnonzero(valid)][:, [0, 2]] -
                       native['v'][source_ids[valid]][:, [0, 2]]) <= 1e-8).all(1)
    retained = set(map(tuple, source_ids[band[same[band].all(1)]])) & set(map(tuple, original))
    stable = np.fromiter((tuple(f) in retained for f in source_ids[band]), bool)
    lost = np.fromiter((tuple(f) not in retained for f in original), bool)
    trace = outline_trace(v, band[stable], bounds)
    check(intrusion(trace, native['v'][original[lost]]) is None and intrusion(trace, v[band[~stable]]) is None,
          '装配换面涉及目标轮廓，无法确认原边界')
    if target == 'face':
        check_ear_clearance(trace, v, tags, excluded)
    return band, trace


def verify_assembly(parts, report, revision, native=None, eyes=None):
    """Reject a correction lost after opening the eyes/mouth or attaching the body."""
    from character_preview import _assembled
    v, all_faces, skin = _assembled(parts, report)
    request = revision['request']
    evidence = report['contour']
    target = request.get('target', 'outline')
    bounds = request['bounds']
    selected = in_band(v, skin, *bounds)
    try:
        check(len(selected) and closed_band(v, selected, *bounds), '装配后轮廓带有缺面、多邻边或绕序异常')
        if native is not None:
            check('_source_ids' in parts[0], '缺少目标面点号映射')
            selected, trace = _assembled_band(v, selected, parts[0]['_source_ids'], native, request, eyes)
        else:
            check(target == 'outline' and not evidence.get('ear_guard_vertices'), '缺少目标面点号映射')
            trace = outline_trace(v, selected, bounds)
    except ValueError as exc:
        evidence.pop('stroke', None)
        evidence.update(status='blocked', reason=str(exc))
        return False
    rows = evidence['assembled'] = []
    others = all_faces[len(skin):]
    for z, left, right in request['targets']:
        visible = projected_bounds(v, selected, z)
        other = projected_bounds(v, others, z) if len(others) else None
        # The full envelope cannot prove ownership when two edges coincide.
        if visible is None or (other and (other[0] <= visible[0] or other[1] >= visible[1])):
            evidence.pop('stroke', None)
            evidence.update(status='missing', reason='装配后无法确认目标外轮廓', missing_z_mm=[z])
            return False
        dl, dr = visible[0]-left, visible[1]-right
        rows.append(dict(z_mm=z, edge_error_mm=[dl, dr], width_error_mm=dr-dl))
        if target != 'outline':
            rows[-1]['outline_mm'] = projected_bounds(v, all_faces, z)
    hit = intrusion(trace, v[in_band(v, others, *bounds)])
    if hit is not None:
        evidence.pop('stroke', None)
        evidence.update(status='missing', reason='站间有其他部件占据目标外轮廓', missing_z_mm=[hit])
        return False
    peak = max(max(abs(r['width_error_mm']), *map(abs, r['edge_error_mm'])) for r in rows)
    evidence['assembled_peak_mm'] = peak
    if peak > request['tolerance']:
        evidence.pop('stroke', None)
        evidence.update(status='blocked', reason='装配后轮廓超差，未输出修订')
        return False
    return True
