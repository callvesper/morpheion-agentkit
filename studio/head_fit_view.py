"""An offline orthographic comparison of two native head meshes, in millimetres."""
import json
import math

import numpy as np


# The two height gauges measure a coordinate, even when the chin lies below zero.
_GAUGES = {
    "face_width": ("面宽", 0),
    "jaw_width": ("下颌宽", 0),
    "chin_width": ("颏宽", 0),
    "skull_width": ("颅宽", 0),
    "skull_depth": ("颅深", 1),
    "neck_width": ("颈宽", 0),
    "crown_z": ("颅顶 Z", 2),
    "chin_z": ("颏底 Z", 2),
}


def _outline(points, triangles):
    """Union projected triangle spans at half-pixel intervals, retaining concavities and gaps."""
    x, y = points[triangles].transpose(2, 0, 1)
    x1, y1 = np.roll((x, y), -1, axis=2)
    slope = np.divide(x1-x, y1-y, out=np.zeros_like(x), where=y1 != y)
    low, high = y.min(axis=1), y.max(axis=1)
    edges = {}
    previous = []
    for row in range(math.ceil(2*low.min()), math.ceil(2*high.max())+1):
        h = row / 2
        ids = np.flatnonzero((low <= h) & (high > h))
        crossing = (y[ids] > h) != (y1[ids] > h)
        spans = (x[ids] + (h-y[ids])*slope[ids])[crossing].reshape(-1, 2)
        spans.sort(axis=1)
        start, end = spans[spans[:, 0].argsort()].T
        right = np.maximum.accumulate(end)
        gaps = np.flatnonzero(start[1:] > right[:-1]+1e-7) + 1
        current = []
        if len(start):
            for a, b in zip(start[np.r_[0, gaps]], right[np.r_[gaps-1, -1]]):
                if b-a > 1e-7:
                    current.extend(((a, h), (b, h)))
        # The symmetric difference of adjacent slices pairs up their boundary
        # points, including where a contour splits, joins, starts or ends.
        boundary = sorted(previous+current)
        for p, q in zip(boundary[::2], boundary[1::2]):
            edges.setdefault(p, []).append(q)
            edges.setdefault(q, []).append(p)
        previous = current

    paths = []
    while edges:
        start, neighbours = edges.popitem()
        path = [start]
        point = neighbours[0]
        while point != start:
            a, b = edges.pop(point)
            point, last = (a if b == path[-1] else b), point
            path.append(last)
        if len(path) > 2:
            paths.append("M" + " ".join(f"{u:.2f},{v:g}" for u, v in path) + "Z")
    return "".join(paths)


def _measure(segment, axis):
    p = np.asarray(segment, dtype=float)
    if p.shape != (2, 3) or not np.isfinite(p).all():
        raise ValueError("标尺需要两个有限的 XYZ 点")
    value = p[1, 2] if axis == 2 else abs(p[1, axis]-p[0, axis])
    return dict(points=p.tolist(), value=float(value))


def render(before, after, triangles, before_segments, after_segments, targets, tolerance):
    """Return a standalone HTML file. Editing goals never changes the recorded meshes."""
    a, b = (np.asarray(v, dtype=float) for v in (before, after))
    faces = np.asarray(triangles)
    if (a.ndim != 2 or a.shape[1] != 3 or a.shape != b.shape or not len(a)
            or not np.isfinite(a).all() or not np.isfinite(b).all()):
        raise ValueError("拟合前后需要同拓扑的有限 XYZ 顶点")
    if (faces.ndim != 2 or faces.shape[1] != 3 or not len(faces)
            or faces.dtype.kind not in "iu" or faces.min() < 0 or faces.max() >= len(a)):
        raise ValueError("需要有效的零起三角面索引")
    keys = set(before_segments)
    if (not keys or not keys <= _GAUGES.keys() or set(after_segments) != keys
            or not set(targets) <= keys or not math.isfinite(tolerance) or tolerance <= 0):
        raise ValueError("请核对标尺、目标键和正容差")
    gauges = {}
    for key, (label, axis) in _GAUGES.items():
        if key not in keys:
            continue
        if key in targets and (isinstance(targets[key], bool) or not math.isfinite(targets[key])
                               or abs(targets[key]) > 1e5 or (axis != 2 and targets[key] <= 0)):
            raise ValueError(f"无效目标 {key}")
        gauges[key] = dict(label=label, axis=axis, before=_measure(before_segments[key], axis),
                           after=_measure(after_segments[key], axis))

    # All views and both states share one scale and vertical origin. Only the
    # paths and measurements travel with the page, not the source mesh.
    points = np.vstack((a, b))
    angles = (("正面", 0), ("斜侧", 45), ("侧面", 90))
    axes = np.round([[math.cos(math.radians(t)), math.sin(math.radians(t))]
                     for _, t in angles], 14)
    u = points[:, :2] @ axes.T
    z = points[:, 2]
    span = max(np.ptp(u, axis=0).max(), np.ptp(z))
    if not span:
        raise ValueError("头部模型没有可见范围")
    scale = 236 / span
    y0 = 140 + (z.min()+z.max())*scale/2
    views = []
    for (label, angle), axis, x in zip(angles, axes, u.T):
        x0 = 160 - (x.min()+x.max())*scale/2
        xy = np.column_stack((x0+x*scale, y0-z*scale))
        views.append(dict(label=label, angle=angle, axis=axis.tolist(), x0=x0,
                          before=_outline(xy[:len(a)], faces), after=_outline(xy[len(a):], faces)))

    data = dict(views=views, scale=scale, y0=y0, gauges=gauges, tolerance=float(tolerance),
                targets={k: float(v) for k, v in targets.items()})
    return _HTML.replace("@DATA@", json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")))


_HTML = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>头部拟合对照 · Morpheion</title>
<style>
:root{--ink:#142f31;--sub:#546667;--jade:#006d62;--goal:#ae4b12;--rule:#dce4e1;--muted:#768493}
*{box-sizing:border-box}
body{margin:0;background:#f2f5f3;color:var(--ink);font:14px/1.5 system-ui,"Noto Sans CJK SC",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1232px;margin:auto;padding:24px 32px}
header,nav,.actions,.switch,.legend,.strip,footer{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header,nav,.strip,footer{justify-content:space-between}
header{margin-bottom:20px}
h1{font-size:23px;letter-spacing:.04em;margin:0}
small{font-size:11px;letter-spacing:.18em;font-weight:650;color:var(--jade)}
button,input{font:inherit;color:inherit;background:white;border:1px solid var(--rule);border-radius:7px;padding:8px 15px}
button{cursor:pointer;font-weight:550}
button:hover{background:#edf5f2}
:focus-visible{outline:2px solid var(--jade);outline-offset:1px}
#save{background:var(--jade);color:white;border-color:transparent}
#save:hover{background:#00584f}
#save:disabled{background:#dce4e1;color:#536767;cursor:default}
section{border:1px solid var(--rule);background:white;border-radius:14px;overflow:hidden}
nav,.strip{padding:12px 20px}
.switch{gap:2px;padding:3px;background:#edf1f0;border-radius:9px}
.switch button{padding:5px 14px;border:none;background:transparent;color:var(--sub)}
.switch button[aria-pressed=true]{background:white;color:var(--ink);box-shadow:0 1px 4px #1d49451e}
.legend,output,footer{color:var(--sub);font-size:13px}
.legend span:before{content:"";display:inline-block;width:20px;vertical-align:middle;margin-right:6px;border-top:2px solid var(--jade)}
.legend span:first-child:before{border-top:2px dashed var(--muted)}
.legend span:last-child:before{border-color:var(--goal)}
#views{display:grid;grid-template-columns:repeat(3,minmax(250px,1fr));overflow-x:auto;background:#f9fbfa;border-block:1px solid var(--rule)}
figure{margin:0;position:relative}
figure+figure{border-left:1px solid var(--rule)}
figcaption{position:absolute;top:12px;left:16px;color:var(--sub);font-size:13px}
svg{width:100%;display:block}
svg text{font:11px system-ui;fill:var(--sub)}
.before,.after,.ruler{fill:none;stroke:var(--jade);stroke-width:1.5;stroke-linejoin:round;fill-rule:evenodd}
.after{fill:#b8dcd45c}
.before{stroke:var(--muted);stroke-dasharray:4 3;stroke-width:1.2}
[data-mode=before] .after,[data-mode=after] .before{display:none}
[data-mode=before] .before{fill:#a0b3be33}
.ruler{stroke:var(--ink);stroke-width:1.1}
.goal{stroke:var(--goal);stroke-width:1.6}
#reading{color:var(--ink);font-size:14px}
#reading b{color:var(--jade)}
#reading em{font-style:normal;color:var(--goal)}
.sheet{margin-top:16px}
.scroll{overflow-x:auto}
table{border-collapse:collapse;white-space:nowrap;text-align:right;width:100%}
th,td{padding:5px 20px;border-top:1px solid #e8eeeb}
th:first-child,td:first-child{text-align:left}
thead th{background:#f6f8f7;color:var(--sub);padding-block:9px;font-weight:500;font-size:13px}
tbody tr:hover,tr.active{background:#eff8f5}
.active td:first-child{box-shadow:inset 3px 0 var(--jade)}
td button{padding:3px 0;border:0;background:none}
td code{font-size:12px;color:var(--sub);margin-left:10px}
input{font-variant-numeric:tabular-nums;text-align:right;width:112px;padding:4px 8px}
input:invalid{border-color:var(--goal)}
.good,.active button{color:var(--jade)}
.bad{color:var(--goal);font-weight:600}
footer{margin-top:14px;gap:6px}
code{user-select:all}
@media(max-width:760px){
 main{padding:14px 10px} th,td{padding-inline:9px} td code{display:none}
 nav,.strip{padding:10px 12px} .actions{gap:6px} #views{scroll-snap-type:x mandatory}
 figure{scroll-snap-align:center} input{width:87px} footer code{overflow-wrap:anywhere}
}
</style>
<main>
<header>
<div><small>MORPHEION</small><h1>头部拟合对照</h1></div>
<div class="actions"><button id="reset">还原目标</button><button id="save">保存目标 JSON ↓</button></div>
</header>
<section>
<nav>
<div class="switch" aria-label="显示轮廓"><button data-show="both" aria-pressed="true">叠加</button>
<button data-show="before" aria-pressed="false">拟合前</button><button data-show="after" aria-pressed="false">拟合后</button></div>
<div class="legend"><span>拟合前</span><span>拟合后</span><span>目标标尺</span></div>
</nav>
<div id="views" data-mode="both"></div>
<div class="strip"><output id="reading"></output><output id="summary"></output></div>
</section>
<section class="sheet">
<div class="strip"><strong>测量与目标 · mm</strong><output id="hint"></output></div>
<div class="scroll"><table>
<thead><tr><th>项目</th><th>拟合前</th><th>拟合后</th><th>目标</th><th>偏差（后 − 目标）</th></tr></thead>
<tbody></tbody></table></div>
</section>
<footer><span>只比较裸坯尺寸。编辑后请保留原生成参数，使用新文件名重新拟合。</span>
<code>./studio/cli generate head --fit targets.json --fit-view next.html</code></footer>
</main>
<script type="application/json" id="data">@DATA@</script>
<script>
'use strict';
const $ = selector=>document.querySelector(selector);
const {gauges, targets, views, scale, y0, tolerance} = JSON.parse($('#data').textContent);
const keys = Object.keys(gauges);
let active = keys.find(k=>k in targets) || keys[0];
const digits = Math.min(8, Math.max(2, 1-Math.floor(Math.log10(tolerance))));
function fmt(n) {return Number(n.toFixed(digits)).toFixed(digits)}
const grid = 10*scale;
$('#views').innerHTML = views.map((v,i)=>`
  <figure><figcaption>${v.label} · ${v.angle}°</figcaption>
  <svg viewBox="0 0 320 280" aria-label="${v.label}轮廓">
    <defs><pattern id="grid${i}" width="${grid}" height="${grid}" x="${v.x0}" y="${y0}" patternUnits="userSpaceOnUse">
      <circle cx="1" cy="1" r=".68" fill="#d4dfda"/></pattern></defs>
    <rect width="320" height="280" fill="url(#grid${i})"/>
    <path stroke="#ccd8d3" stroke-dasharray="2 4" d="M${v.x0} 0V280 M0 ${y0}H320"/>
    <path class="after" d="${v.after}"/><path class="before" d="${v.before}"/>
    <g class="marks"></g>
    <path stroke="#546667" d="M16 259v6m0 -3h${grid*2}m0 -3v6"/>
    <text x="${22+grid*2}" y="266">20 mm</text>
  </svg></figure>`).join('');
$('tbody').innerHTML = keys.map(k=>`
  <tr id="${k}"><td><button>${gauges[k].label}</button><code>${k}</code></td>
  <td>${fmt(gauges[k].before.value)}</td><td>${fmt(gauges[k].after.value)}</td>
  <td><input aria-label="${gauges[k].label}目标毫米" type="number" step="any" min="-100000" max="100000" placeholder="—"></td>
  <td class="error"></td></tr>`).join('');

function ruler(v, points, goal) {
  const [[x,y],[X,Y]] = points.map(([a,b,z])=>[v.x0+scale*(a*v.axis[0]+b*v.axis[1]), y0-scale*z]);
  const length = Math.hypot(X-x,Y-y);
  if (length<.1) return `<circle class="ruler ${goal?'goal':''}" cx="${x}" cy="${y}" r="${goal?5:3}"/>`;
  const angle = Math.atan2(Y-y,X-x)*180/Math.PI;
  const delta = goal ? (gauges[active].axis===2?'11 0':'0 11') : '0 0';
  return `<path class="ruler ${goal?'goal':''}" transform="translate(${delta}) translate(${x} ${y}) rotate(${angle})"
    d="M0 -4V4 M${length} -4V4 M0 0H${length}"/>`;
}
function redraw() {
  const goals = {};
  let over = 0, invalid = false;
  for (const k of keys) {
    const row = $('#'+k), g = gauges[k], input = row.querySelector('input'), error = row.querySelector('.error');
    row.classList.toggle('active',k===active);
    const n = input.valueAsNumber;
    input.setCustomValidity(g.axis!==2 && n<=0 ? '宽度和深度应大于 0' : '');
    error.className = 'error';
    if (!input.validity.valid) {
      invalid = true;
      error.textContent = '无效目标';
      error.classList.add('bad');
    } else if (input.value==='') {
      error.textContent = '—';
    } else {
      goals[k] = n;
      const d = g.after.value-n, outside = Math.abs(d)>tolerance;
      if (outside) over++;
      error.textContent = (Number(fmt(d))>0?'+':'') + fmt(d) + (outside?' · 超差':' · 达标');
      error.classList.add(outside?'bad':'good');
    }
  }
  const count = Object.keys(goals).length;
  $('#save').disabled = invalid || !count;
  $('#hint').textContent = invalid ? '宽深须为正数，所有目标的绝对值须不超过 100000 mm。' : '点击项目查看标尺，留空则不参与下一轮拟合。';
  $('#summary').textContent = `容差 ±${tolerance} mm　已设 ${count} 项　超差 ${over} 项`;
  const g = gauges[active], mode = $('#views').dataset.mode;
  const actual = mode==='before'?g.before:g.after;
  const n = goals[active], axis = g.axis;
  const target = actual.points.map(p=>p.slice());
  if (n!==undefined) {
    if (axis===2) target[1][2]=n;
    else {
      const a=target[0][axis], b=target[1][axis], half=(b<a?-n:n)/2;
      target[0][axis]=(a+b)/2-half;
      target[1][axis]=(a+b)/2+half;
    }
  }
  document.querySelectorAll('.marks').forEach((el,i)=>{
    el.innerHTML = ruler(views[i],actual.points,false)+(n===undefined?'':ruler(views[i],target,true));
  });
  $('#reading').innerHTML = `<b>${g.label}</b>　${mode==='before'?'拟合前':'拟合后'} ${fmt(actual.value)} mm`
      +(n===undefined?'':`　<em>目标 ${n} mm</em>　偏差 ${fmt(actual.value-n)} mm`);
  return goals;
}
for (const k of keys) {
  const row = $('#'+k);
  row.onclick = row.onfocusin = ()=>{active=k;redraw()};
  row.querySelector('input').oninput = redraw;
}
for (const b of document.querySelectorAll('[data-show]')) b.onclick = ()=>{
  $('[aria-pressed=true]').setAttribute('aria-pressed','false');
  b.setAttribute('aria-pressed','true');
  $('#views').dataset.mode=b.dataset.show;
  redraw();
};
$('#reset').onclick = ()=>{
  for (const k of keys) $('#'+k+' input').value=targets[k]??'';
  redraw();
};
$('#save').onclick = ()=>{
  const goals=redraw();
  if ($('#save').disabled) return;
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(goals,null,2)+'\n'],{type:'application/json'}));
  link.download='targets.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
$('#reset').click();
</script>
</html>
"""
