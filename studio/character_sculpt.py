"""Bind a sculpted character base to a freshly generated, identical native cage."""
from copy import deepcopy
from hashlib import sha256
import re

from morpheion_core import json_io as wire
from morpheion_core.atelier import component
from morpheion_core.core import check


def _strokes(shape):
    pens = shape.get('修形', [])
    return pens if type(pens) is list else [pens]


def sculpt_source(parts, density, sampling):
    check(len(parts) == 1, '--base 只接收单件原生头坯')
    spec, = parts.values()
    shape = spec['形体']
    if not shape.keys() & {'修形', '立耳', 'disabled_ears'}:
        return None
    check(sampling == [density, 0.], '雕刻底稿不能更换采样倍率或采样偏移')
    check(shape.keys() <= {'函数面', '立耳', 'disabled_ears', '修形'} and
          all('雕刻' in pen or '约束笔' in pen for pen in _strokes(shape)),
          '雕刻底稿仅支持原生头面层和约束笔，请先在原配方确认其他编辑')
    return spec


def restore(blank, spec):
    # resume() validates the generator ID. Compare the actual generated
    # material data as well, before accepting UV or welded vertex addresses.
    raw = deepcopy(blank)
    part = component(raw)
    shape = spec['形体']
    check(part['名称'] == spec['名称'] and part['形体']['函数面'] == shape['函数面'],
          '雕刻底稿与当前原生头坯的函数面或采样不符，拒绝套用旧点号')
    part['形体'].update(deepcopy({k:v for k,v in shape.items() if k != '函数面'}))
    return raw


def frozen(raw):
    shape = component(raw)['形体']
    return bool({'立耳', 'disabled_ears'} & shape.keys() or any('雕刻' in p for p in _strokes(shape)))


def describe(raw):
    shape = component(raw)['形体']
    return dict(mode='sculpted' if frozen(raw) else 'brush_then_features',
                strokes=len(_strokes(shape)),
                source_sha256=sha256(wire.public_dumps(shape, ensure_ascii=False).encode()).hexdigest())


def validate_record(record):
    check(type(record) is dict and record.keys() == {'mode', 'strokes', 'source_sha256', 'mesh_sha256'}
          and record['mode'] in ('sculpted', 'brush_then_features')
          and type(record['strokes']) is int and 0 <= record['strokes'] <= 16
          and all(type(record[k]) is str and re.fullmatch('[0-9a-f]{64}', record[k])
                  for k in ('source_sha256', 'mesh_sha256')), '雕刻底稿来源记录无效')


def transfer_report(mesh, skin, report):
    """Account for native points removed by eye/mouth cuts and neck assembly."""
    import numpy as np
    ids = skin['_source_ids']
    kept = ids < len(mesh['v'])
    v = skin['v'][kept]
    if 'joint' in report:
        joint = report['joint']
        v = (v-[0., 0., report['body']['height_mm']])/joint['head_scale'] + joint['origin_mm']
    shift = np.linalg.norm(v-mesh['v'][ids[kept]], axis=1)
    return dict(pre_cut_vertices=len(mesh['v']), retained_vertices=len(v),
                removed_vertices=len(mesh['v'])-len(v), retained_peak_shift_mm=float(shift.max()))
