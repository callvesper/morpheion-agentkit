"""One optional, reversible front contour revision on the uncut native head."""
from hashlib import sha256

import numpy as np

from contour_fit import fit_contour
from head_sections import projected_bounds
from morpheion_core.core import check
from morpheion_core.routes import number, vec


def calibrated_request(data, ref, crown_z):
    """Convert unscaled, crop-relative image rows to ascending native Z once."""
    check(type(data) is dict and {'bounds_y_px', 'rows_px'} <= data.keys()
          <= {'bounds_y_px', 'rows_px', 'limit_mm', 'tolerance_mm', 'pins'}, '轮廓拟合字段无效')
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
    return dict(bounds=[z(bottom), z(top)], targets=targets[::-1], pins=data.get('pins', []),
                limit=data.get('limit_mm', 3.), tolerance=data.get('tolerance_mm', .1))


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
    check(type(request) is dict and request.keys() == {'bounds', 'targets', 'pins', 'limit', 'tolerance'},
          '无效的轮廓拟合参数')
    number(request['limit'], 1e-7, 3., '头部轮廓限移 mm')
    number(request['tolerance'], 0., .5, '头部轮廓容差 mm')
    check(type(request['pins']) is list, '保护点需要点号数组')
    lo, hi = vec(request['bounds'], 2, 1e6, '轮廓高度带')
    height = mesh['v'][:, 2]
    candidates = np.flatnonzero((height > lo) & (height < hi))
    check(len(candidates), '轮廓带内没有原网格点')
    seed = int(candidates[np.argmin(abs(height[candidates]-(lo+hi)/2))])
    report, vertices = fit_contour(mesh, seed=seed, **request)
    report['replayed'] = previous is not None
    if report['status'] not in ('unchanged', 'fitted'):
        return mesh, None, report
    revised = dict(mesh, v=vertices)
    record = dict(baseline_sha256=baseline, request=request, result_sha256=_digest(revised))
    check(previous is None or previous == record, '无法复现轮廓修订结果，已拒绝输出')
    return revised, record, report


def verify_assembly(parts, report, revision):
    """Reject a correction lost after opening the eyes/mouth or attaching the body."""
    from character_preview import _assembled
    v, all_faces, skin = _assembled(parts, report)
    request = revision['request']
    evidence = report['contour']
    rows = evidence['assembled'] = []
    others = all_faces[len(skin):]
    for z, left, right in request['targets']:
        visible = projected_bounds(v, skin, z)
        other = projected_bounds(v, others, z) if len(others) else None
        # The full envelope cannot prove ownership when two edges coincide.
        if visible is None or (other and (other[0] <= visible[0] or other[1] >= visible[1])):
            evidence.pop('stroke', None)
            evidence.update(status='missing', reason='装配后无法确认目标外轮廓', missing_z_mm=[z])
            return False
        dl, dr = visible[0]-left, visible[1]-right
        rows.append(dict(z_mm=z, edge_error_mm=[dl, dr], width_error_mm=dr-dl))
    peak = max(max(abs(r['width_error_mm']), *map(abs, r['edge_error_mm'])) for r in rows)
    evidence['assembled_peak_mm'] = peak
    if peak > request['tolerance']:
        evidence.pop('stroke', None)
        evidence.update(status='blocked', reason='装配后轮廓超差，未输出修订')
        return False
    return True
