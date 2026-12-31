"""Local views of corresponding edges, projected from Blender-evaluated positions."""

import json

import numpy as np

from figure_io import save
from storage import sha


def drawing(g, a, b, specs):
    # Limit only the drawing. The whole target and both sides of each changing edge are checked.
    near = g.edges[(g.distance[g.edges] <= g.rings).all(axis=1)]
    if len(near) > 4000:
        near = near[np.linspace(0, len(near) - 1, 4000, dtype=int)]
    probes = [ids for group in specs.values() for ids, _, _ in group]
    ids = np.unique(np.concatenate([near.ravel(), *probes]))
    origin = a[ids].mean(axis=0)
    return {
        "a": (a[ids] - origin).round(5).tolist(),
        "b": (b[ids] - origin).round(5).tolist(),
        "edges": np.searchsorted(ids, near).tolist(),
        "probes": [np.searchsorted(ids, p).tolist() for p in probes],
        "n": len(specs["测站"]),
    }


def write(folder, result, rows, views):
    items = []
    for region, frames in zip(result["区域"], rows, strict=True):
        for i, row in enumerate(frames):
            for trial, view in zip(row["试修"], views[row["指纹"]], strict=True):
                chosen = trial["强度"] == region["选用"]
                flag = (
                    "选用"
                    if chosen
                    else "本姿拦截 " + "、".join(trial["拦截"])
                    if trial["拦截"]
                    else "未选"
                )
                items.append(
                    {
                        "title": f"{region['名称']} · 姿势 {i + 1} · 帧 {row['时刻']} · 强度 {trial['强度']} · {flag}",
                        "original": row["原件"],
                        "after": {k: trial[k] for k in ("测站", "反例")},
                        "effects": row["归因"],
                        "target": region["结构"],
                        "view": view,
                        "chosen": chosen,
                    }
                )
    template = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>局部试修对照</title><style>
body{margin:3vw auto;width:min(94vw,1320px);font:16px/1.6 system-ui;color:#243444;background:#f6f7f8}
select,button{font:inherit;padding:6px;max-width:100%}canvas{display:block;background:white;width:100%}
h1{font-size:24px} section{display:flex;gap:14px;flex-wrap:wrap}section div{flex:1;min-width:280px}
small{color:#526479}table{border-collapse:collapse;background:white;width:100%}td,th{text-align:left;padding:6px;border-bottom:1px solid #e1e5eb}
</style><h1>局部试修对照</h1>
<select id="choice"></select> <button id="prev">上一项</button> <button id="next">下一项</button>
<p id="goal"></p>
<section><div>正视 XZ<canvas></canvas></div><div>侧视 YZ<canvas></canvas></div><div>俯视 XY<canvas></canvas></div></section>
<p><span style="color:#526479">灰色为原件</span>　<span style="color:#00796c">青色为试修</span>　
<span style="color:#b85b16">橙色为目标</span>　<span style="color:#6942a7">紫色为反例</span></p>
<table id="report"></table><p id="effects"></p>
<small>同尺度世界轴投影，局部最多显示 4000 条边。形态判读还需核对实际机位、灯光和接触。各区独立比较。</small>
<script>
const data=__DATA__, choice=document.querySelector('#choice');
data.forEach((d,i)=>choice.add(new Option(d.title,i)));
function show(){
 const d=data[choice.selectedIndex], v=d.view;
 document.querySelector('#goal').textContent=d.target;
 document.querySelectorAll('canvas').forEach((el,i)=>{
   el.width=820;el.height=720;
   const ctx=el.getContext('2d'), [x,y]=[[0,2],[1,2],[0,1]][i];
   let scale=1e-8;
   for(const p of v.a.concat(v.b))scale=Math.max(scale,...p.map(Math.abs));
   function line(p,edges,color,width){
    ctx.beginPath();ctx.lineWidth=width;ctx.strokeStyle=color;
    for(const e of edges)e.forEach((j,n)=>ctx[n?'lineTo':'moveTo'](410+325*p[j][x]/scale,360-325*p[j][y]/scale));
    ctx.stroke()
   }
   line(v.a,v.edges,'#8293a898',2);line(v.b,v.edges,'#00796c88',2);
   line(v.b,v.probes.slice(v.n),'#7543ba',6);line(v.b,v.probes.slice(0,v.n),'#da7023',3)
 });
 const table=document.querySelector('#report');table.replaceChildren();
 const add=list=>{const row=table.insertRow();for(const item of list)row.insertCell().textContent=item};
 add(['毫米','原件','试修','修前超差','修后超差']);
 for(const k of ['测站','反例'])d.original[k].forEach((p,i)=>{
 const q=d.after[k][i];add([k+' '+(i+1),...[p.读数mm,q.读数mm,p.超差mm,q.超差mm].map(x=>x.toFixed(5))])
 });
 const h=d.effects;
 document.querySelector('#effects').textContent=h.合计mm?
 (['合计mm','层1mm','层2mm','联动mm'].filter(k=>h[k]).map(k=>k+' '+h[k].map(x=>x.toFixed(5)).join(', ')).join('　')):
 '未给分层开关，不能从位移推断蒙皮或补形的贡献。';
}
choice.onchange=show;
function step(x){choice.selectedIndex=(choice.selectedIndex+x+data.length)%data.length;show()}
document.querySelector('#prev').onclick=()=>step(-1);document.querySelector('#next').onclick=()=>step(1);
choice.selectedIndex=Math.max(0,data.findIndex(d=>d.chosen));show()
</script></html>"""
    payload = json.dumps(items, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    (folder / "index.html").write_text(template.replace("__DATA__", payload))
    save(
        folder / "STATIC_ACCEPTANCE_STATUS.json",
        {"pixel_provenance": "FITTED", "文件": {p.name: sha(p) for p in folder.iterdir()}},
    )
