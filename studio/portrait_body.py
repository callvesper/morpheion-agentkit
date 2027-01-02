"""Fit a resolved Face Lab head to a proportion cage or calibrated standing views."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from file_lock import check_path
from morpheion_core.core import check


# Use isolated system Python for Pillow. Blender's Python normally omits it.
# The decoder receives bytes and a numeric crop only, never the input path.
_DECODE = """
import io, json, struct, sys
from PIL import Image, ImageOps
with Image.open(io.BytesIO(sys.stdin.buffer.read()), formats=['PNG','JPEG','WEBP']) as im:
    if im.width * im.height > 24000000 or getattr(im, 'n_frames', 1) != 1:
        raise ValueError('Expected one image of at most 24 megapixels')
    frame = ImageOps.exif_transpose(im)
    crop = json.loads(sys.argv[1])
    if crop:
        x, y, w, h = crop
        if x+w > frame.width or y+h > frame.height:
            raise ValueError('Crop outside image')
        frame = frame.crop((x, y, x+w, y+h))
    if min(frame.size) < 32:
        raise ValueError('Image or crop smaller than 32 pixels')
    sys.stdout.buffer.write(struct.pack('<II', *frame.size))
    sys.stdout.buffer.write(frame.convert('RGBA').tobytes())
"""

_COMMON = {'method', 'params', 'height_cm', 'rigged'}
_CURVE = {'front', 'side', 'front_crop', 'side_crop', 'profile_left', 'observations',
          'front_pose', 'side_pose', 'stance', 'topology', 'lock', 'lock_pose'}
_VIEWS = ('front', 'side')
_JSON_MAX = 4 * 1024 * 1024


def _file(path, limit=_JSON_MAX):
    check(isinstance(path, (str, Path)) and str(path).strip(), "需提供本地文件路径")
    path = Path(path).absolute()
    for item in (*path.parents, path):
        check_path(item)
    check(path.is_file() and 0 < path.stat().st_size <= limit, f"文件为空、缺失或过大 {path.name}")
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    check(0 < len(data) <= limit, "输入超出读取上限")
    return data


def _decode(data):
    def pairs(items):
        row = dict(items)
        check(len(row) == len(items) and not row.keys() & {'__proto__', 'constructor', 'prototype'},
              "身体输入含重复键或保留键")
        return row

    check(len(data) <= _JSON_MAX, "身体 JSON 最大 4 MiB")
    return json.loads(data, object_pairs_hook=pairs)


def _document(value):
    if isinstance(value, (str, Path)):
        check(Path(value).suffix.lower() == '.json', '请给显式 JSON 文件或内联对象')
        return _decode(_file(value))
    return _decode(json.dumps(value, allow_nan=False).encode())


def _image(path, crop, dest):
    if crop is not None:
        check(type(crop) is list and len(crop) == 4 and all(type(x) is int for x in crop)
              and min(crop[:2]) >= 0 and min(crop[2:]) >= 32, "裁切需 [x, y, 宽, 高] 整数像素，宽高至少 32")
    data = _file(path, 32 * 1024 * 1024)
    python = shutil.which('python3') or shutil.which('python')
    check(python, "身体参考图解码需要装有 Pillow 的系统 Python 3")
    try:
        proc = subprocess.run([python, '-I', '-B', '-c', _DECODE, json.dumps(crop)], cwd=dest.parent,
                              input=data, capture_output=True, timeout=45)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("身体参考图解码超时，请先裁出单人") from exc
    if proc.returncode:
        if b"No module named 'PIL'" in proc.stderr:
            raise ValueError("系统 Python 3 缺少 Pillow，可安装 Pillow 或提供 observations 标点文件")
        raise ValueError("身体参考图需单帧 PNG、JPEG 或 WebP，最大 24 MP，请检查裁切范围")
    width, height = struct.unpack_from('<II', proc.stdout)
    check(len(proc.stdout) == 8 + width * height * 4, "身体参考图像素数据不完整")
    dest.write_bytes(memoryview(proc.stdout)[8:])
    return [width, height], dict(sha256=hashlib.sha256(data).hexdigest(), crop=crop, width=width, height=height)


def _prepare(fit_file, body, work):
    check(type(body) is dict, "body 需要参数对象")
    method = body.get('method', 'curve' if 'front' in body or 'observations' in body else 'classic')
    check(method in ('classic', 'curve'), "body.method 可选 classic 或 curve")
    unknown = body.keys() - _COMMON - (_CURVE if method == 'curve' else set())
    check(not unknown, f"{method} 不支持身体参数 " + ', '.join(sorted(unknown)))
    for key in ('rigged', 'profile_left', 'lock_pose'):
        check(type(body.get(key, False)) is bool, key + " 需要布尔值")
    rigged = body.get('rigged', False)
    check(not rigged or method == 'curve', "Classic 仅按比例生成静态网格。需要 rigged 时请用 curve")
    params = _document(body.get('params', {}))
    check(type(params) is dict, "body.params 需要数值对象")
    if 'height_cm' in body:
        height = body['height_cm']
        check('heightCm' not in params and type(height) in (float, int) and math.isfinite(height) and height > 0,
              "height_cm 应为正厘米数，不与 params.heightCm 重复")
        params['heightCm'] = height
    face = _document(fit_file)
    check(type(face) is dict and face.get('format') in ('face-lab/v1', 'face-landmarks/v1')
          and 'editDefaults' not in face, "请先完成头部拟合，使用 Fit.json")
    job = dict(method=method, face=face, params=params, rigged=rigged, inputs={})
    if method == 'classic':
        return job
    observations = _document(body.get('observations', {}))
    check(type(observations) is dict and observations.keys() <= set(_VIEWS)
          and all(type(v) is dict for v in observations.values()), "observations 需要 front 或 side 标点对象")
    check('front' in body or 'front' in observations, "curve 需要站姿正面图 front 或正面 observations")
    check(not body.get('profile_left') or 'side' in body or 'side' in observations, "profile_left 需要侧面")
    stance, topology = body.get('stance', 'auto'), body.get('topology', 'adaptive')
    check(stance in ('auto', 'A', 'T') and topology in ('adaptive', 'fixed'),
          "stance 选 auto、A、T，topology 选 adaptive、fixed")
    lock = body.get('lock', [])
    check(type(lock) is list and all(type(k) is str for k in lock) and len(set(lock)) == len(lock),
          "lock 请列出不重复的身体参数名")
    job.update(observations=observations, stance=stance, topology=topology, lock=lock,
               lock_pose=body.get('lock_pose', False), profile_left=body.get('profile_left', False),
               poses={}, images={})
    for view in _VIEWS:
        crop, pose = view + '_crop', view + '_pose'
        check(view in body or not ({crop, pose} & body.keys()), f"{crop}、{pose} 需要对应参考图")
        if pose in body:
            check(view not in observations, f"{view} 已提供 observations，不再接受关节点预测")
            points = _document(body[pose])
            check(type(points) is dict or (type(points) is list and 1 <= len(points) <= 16),
                  "姿势预测需要 JSON 对象或 1–16 个对象的数组")
            job['poses'][view] = points
        if view in body:
            job['images'][view], job['inputs'][view] = _image(body[view], body.get(crop), work / (view + '.rgba'))
    return job


def _glb(path, row, *, rigged):
    data = _file(path, 128 * 1024 * 1024)
    check(len(data) >= 28, "GLB 数据不完整")
    magic, version, length, n, kind = struct.unpack_from('<4sIII4s', data)
    check(magic == b'glTF' and version == 2 and length == len(data) and kind == b'JSON' and n+28 <= length,
          "GLB 头部或长度错误")
    doc = _decode(data[20:20+n])
    size, tag = struct.unpack_from('<I4s', data, 20+n)
    check(tag == b'BIN\0' and size+n+28 == length and doc.get('meshes') and
          all('uri' not in row for row in doc['buffers'] + doc.get('images', [])), "需自足的身体 GLB")
    skin = doc['meshes'][0]['primitives'][0]
    points = doc['accessors'][skin['attributes']['POSITION']]
    check(points['count'] == row['vertices'] and doc['accessors'][skin['indices']]['count'] == 6 * row['quads']
          and math.isclose((points['max'][1] - points['min'][1]) * 100, row['dimensions']['heightCm'], rel_tol=1e-6),
          "GLB 皮面点数、三角面数或身高与身体报告不符")
    if rigged:
        check(len(doc['skins'][0]['joints']) == row['joints'] and
              all({'JOINTS_0', 'WEIGHTS_0'} <= part['attributes'].keys()
                  for mesh in doc['meshes'] for part in mesh['primitives']), "GLB 骨架或蒙皮不完整")
    return hashlib.sha256(data).hexdigest()


def _receipt(folder, dest, job):
    def link(name):
        return str(dest / name)

    header = _document(folder / 'BodyReport.json')
    solved = _document(folder / 'Fit.json')
    check(header['method'] == job['method'] and header['rigged'] is job['rigged']
          and header['requested'] == solved['body'] and header['inputs'] == job['inputs'],
          "身体报告与输入或合并配方不一致")
    out = dict(method=job['method'], fit_file=link('Fit.json'), report_file=link('BodyReport.json'),
               height_mode=header['height_mode'], stages={}, rigged=job['rigged'])
    if job['method'] == 'curve':
        observed = _document(folder / 'Observations.json')
        report = _document(folder / 'StandingReport.json')
        check(report['requested'] == solved['body'] and report['topology'] == solved['topology'] == job['topology']
              and set(report['final']['views']) == set(observed), "轮廓测量或拓扑与配方不一致")
        out.update(observations_file=link('Observations.json'), standing_report_file=link('StandingReport.json'),
                   fit_mode=report['fitMode'], stance=report['stance'], topology=report['topology'],
                   pose_needs_review=report['poseNeedsReview'], review=report['review'],
                   prior_only=report['priorOnly'], views={})
        if job['poses']:
            _document(folder / 'PoseGuide.json')
            out['pose_guide_file'] = link('PoseGuide.json')
        for name, marks in observed.items():
            view = report['final']['views'][name]
            row = dict(guide_count=len(marks.get('curves', {})), covered=marks.get('covered', []),
                       silhouette_iou=view.get('silhouetteIoU'), relative_rms=view['relativeRMS'],
                       detection=report['detection'][name])
            if name in job['images']:
                check(type(row['silhouette_iou']) in (float, int) and 0 <= row['silhouette_iou'] <= 1,
                      "轮廓交并比缺测")
            if marks.get('width') and marks.get('height'):
                _file(folder / (name + '.svg'), 16 * 1024 * 1024)
                row['overlay'] = link(name + '.svg')
            out['views'][name] = row
        metrics = report.get('curveFit')
        if metrics:
            out['curve_fit'] = {k: {m: metrics[k][m] for m in ('matched', 'relative')} for k in ('before', 'after')}
    for stage in ('low', 'final'):
        row = header['stages'][stage]
        check(row['vertices'] > 0 and row['quads'] > 0 and row['dimensions']['heightCm'] > 0,
              "身体输出为空或尺寸错误")
        if job['method'] == 'curve':
            check(report[stage]['dimensions'] == row['dimensions'] and report[stage]['quads'] == row['quads'],
                  "身体网格与站姿报告不匹配")
        prefix = stage + '/Body_'
        names = {'glb': 'Fitted', 'obj': 'Fitted'}
        if job['rigged']:
            names.update(rigged_glb='Rigged', posed_glb='Posed')
            if 'side' in observed:
                names['profile_glb'] = 'Profile'
        summary = {k: v for k, v in row.items() if k != 'applied'}
        summary['sha256'] = {}
        for key, suffix in names.items():
            name = prefix + suffix + ('.obj' if key == 'obj' else '.glb')
            path = folder / name
            if key == 'obj':
                data = _file(path, 128 * 1024 * 1024)
                check(data.count(b'\nv ') == row['vertices'] and data.count(b'\nf ') == row['quads'],
                      "身体 OBJ 与报告的顶点或面数不匹配")
                digest = hashlib.sha256(data).hexdigest()
            else:
                digest = _glb(path, row, rigged=key != 'glb')
            summary[key] = link(name)
            summary['sha256'][key] = digest
        out['stages'][stage] = summary
    return out


def fit(fit_file, dest, body, run_node):
    """Use only the solved face and explicitly supplied references. Publish both stages together."""
    dest = Path(dest).absolute()
    check(dest.parent.is_dir() and not dest.exists() and not dest.is_symlink(), "身体输出请指定新目录")
    for item in dest.parents:
        check_path(item)
    with tempfile.TemporaryDirectory(prefix='.body-', dir=dest.parent) as tmp:
        work = Path(tmp)
        job = _prepare(fit_file, body, work)
        (work / 'input.json').write_text(json.dumps(job, allow_nan=False, ensure_ascii=False), encoding='utf-8')
        response = json.loads(run_node('body_job.cjs', ['input.json', 'result'], work))
        check(response == {'method':job['method'], 'stages':['low','final']}, "身体求解未完成两档输出")
        folder = work / 'result'
        out = _receipt(folder, dest, job)
        check(not dest.exists() and not dest.is_symlink(), "身体目标目录已被占用")
        os.rename(folder, dest)
        return out
