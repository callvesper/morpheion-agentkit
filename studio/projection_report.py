"""Offline projection review. Only local, numbered PNGs are referenced."""
import json
from pathlib import Path


def write(folder: Path, report: dict):
    """Publish a measurement snapshot without copying source paths, images or later decisions."""
    def pick(row, fields):
        return {k: row[k] for k in fields.split() if k in row}

    data = pick(report, "format scope numerical_passed model_sha256")
    data["views"] = []
    for view in report["views"]:
        item = pick(view, "id role roi passed")
        item["camera"] = pick(view["camera"], "size center_mm mm_per_px yaw_deg ss")
        item["capture"] = pick(view.get("capture", {}), "frame limitations")
        item["measures"] = []
        for measure in view["measures"]:
            group = pick(measure, "id kind objects source axis edge max_px score_px passed samples valid missing "
                                  "peak_px rms_px mean_signed_px mean_span_error_px peak_span_error_px")
            group["rows"] = [pick(row, "at reference model error_px span_error_px missing")
                             for row in measure["rows"]]
            item["measures"].append(group)
        data["views"].append(item)
    # No data enters Javascript source, file names or element markup.
    packet = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    packet = packet.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    with (Path(folder) / "index.html").open("x", encoding="utf-8") as file:
        file.write(_HTML.replace("@REPORT@", packet))


_HTML = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>独立投影对照 · Morpheion</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:dark;--bg:#10151c;--card:#18212c;--line:#344152;--dim:#a8b8cb;--ref:#65e1d0;--model:#ffd080;--bad:#ff967f}
body{margin:0;background:var(--bg);color:#f1f5fa;font:14px/1.55 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1770px;margin:auto;padding:18px clamp(14px,2.2vw,36px) 28px}
header,nav,.bar,.row,.legend,footer{display:flex;align-items:center;flex-wrap:wrap;gap:8px 14px}
header{padding-bottom:15px;border-bottom:1px solid var(--line)}
h1,h2,h3,p,figure{margin:0}
h1{font-size:20px;font-weight:600}h2{font-size:16px}h3{font-size:14px}
.brand{color:var(--ref);font-size:13px;letter-spacing:.17em;font-weight:700}
.end{margin-left:auto}small,p,.quiet,footer{color:var(--dim);font-size:13px}
.ok,.ref{color:var(--ref)}.bad{color:var(--bad)}.model{color:var(--model)}
nav{padding:14px 0;gap:7px}
button{background:#212e3d;border:1px solid #3b4a5c;border-radius:6px;color:inherit;font:inherit;cursor:pointer;padding:6px 11px;overflow-wrap:anywhere}
button:hover,button:focus-visible{border-color:var(--ref)}button[aria-pressed=true]{color:var(--ref);border-color:#54bcaf;background:#153237}
button:disabled{cursor:default;opacity:.44}button small{margin-left:9px}
.workspace{display:grid;grid-template-columns:minmax(0,1fr) 285px;gap:14px}
section,aside{min-width:0;border:1px solid var(--line);border-radius:9px;overflow:hidden;background:var(--card)}
.bar,.legend,aside{padding:12px 15px}.bar{border-bottom:1px solid var(--line)}
label{display:inline-flex;gap:5px;align-items:center;cursor:pointer}input{accent-color:var(--ref)}
.pair{display:grid;grid-template-columns:1fr 1fr;background:#0d1219;gap:1px}
figure{min-width:0;background:#202b38}figcaption{padding:9px 14px;font-size:13px}
canvas{width:100%;height:clamp(330px,45vh,620px);display:block;touch-action:none;cursor:grab;background:#101722}
canvas:active{cursor:grabbing}.legend{font-size:12px;color:var(--dim);border-top:1px solid var(--line)}
.dot:before{content:"";display:inline-block;width:9px;height:9px;margin-right:6px;border-radius:50%;background:currentColor}
aside{display:flex;flex-direction:column;gap:10px;overflow-wrap:anywhere}
#curves{display:grid;gap:5px;max-height:clamp(340px,46vh,620px);overflow:auto}
#curves button{display:grid;gap:1px;text-align:left;padding:6px 10px}
#curves button small{margin:0}#curves .row{gap:6px}
#camera{margin-top:auto;border-top:1px solid var(--line);padding-top:10px;white-space:pre-line}
#detail{margin-top:14px}#stats{padding:10px 15px}#stats p+p{margin-top:5px}
.scroll{overflow:auto;max-height:470px}
table{border-collapse:collapse;width:100%;white-space:nowrap;text-align:right;font-size:13px}
td,th{padding:8px 15px;border-top:1px solid var(--line)}th{position:sticky;top:0;background:#213042;color:#ccd9e8;font-weight:500;z-index:1}
td:first-child,th:first-child{text-align:left}tbody tr:hover,tbody tr.focus{background:#233844}
td button{padding:2px 8px;font-size:13px;background:transparent}
footer{margin-top:16px;align-items:baseline}code{color:#d6e5f9;overflow-wrap:anywhere;font-size:12px}
#summary{margin-top:10px}#summary b{color:#e7edf5}
#warning{color:var(--bad)}#warning:not(:empty){padding:10px 15px}
@media(max-width:960px){.workspace{grid-template-columns:minmax(0,1fr)}#curves{grid-template-columns:repeat(auto-fit,minmax(min(230px,100%),1fr))}canvas{height:38vh}header .end{margin-left:0}}
@media(max-width:540px){main{padding:10px}canvas{height:280px}.brand{width:100%}.bar{gap:7px 10px}.legend{gap:5px 9px}button{padding:5px 8px}.bar .end{margin-left:0}figcaption{padding:8px}}
</style></head>
<body><main>
<header><span class="brand">MORPHEION</span><h1>独立投影对照</h1><b id="scope" class="end"></b><strong id="result"></strong></header>
<p id="summary"></p>
<nav id="views" aria-label="选择投影视角"></nav>
<div class="workspace">
<section>
<div class="bar">
<label><input type="checkbox" id="marks" checked>显示标线</label>
<label><input type="checkbox" id="all">全部曲线</label>
<label><input type="checkbox" id="ghost" checked>叠加对照</label>
<div class="row end" id="zoom"></div>
</div>
<div class="pair">
<figure><figcaption class="ref dot">参考图</figcaption><canvas id="reference" aria-label="参考图与测量标线"></canvas></figure>
<figure><figcaption class="model dot">模型投影</figcaption><canvas id="model" aria-label="模型投影与测量标线"></canvas></figure>
</div>
<div id="warning" role="alert"></div>
<div class="legend"><span class="ref dot">参考位置</span><span class="model dot">模型位置</span><span class="bad dot">超差或缺测</span><span>虚线表示另一幅图的标记</span><span class="end">放大后拖动任一画面，两图同步移动</span></div>
</section>
<aside><div class="row"><h2>测量曲线</h2><small class="end" id="count"></small></div>
<div id="curves"></div><p id="camera"></p></aside>
</div>
<section id="detail">
<div class="bar"><h2 id="caption">样本明细</h2><div id="pages" class="row end"></div></div>
<div id="stats"></div>
<div class="scroll"><table><thead><tr id="head"></tr></thead><tbody id="rows"></tbody></table></div>
</section>
<footer><p>本页保留测量时的快照。初稿检查约定的形体范围，角色外观与神似度还需逐视角对照原画。</p>
<span>查询当前人工状态请运行 <code>inspect --projection --status DIR</code></span>
<span>记录人工决定请使用 <code>inspect --projection --record DIR --review decision.json</code></span></footer>
<footer><span>模型 SHA-256</span><code id="digest"></code></footer>
<noscript>请在允许本地 JavaScript 的浏览器中打开本页。</noscript>
</main>
<script id="snapshot" type="application/json">@REPORT@</script>
<script>
"use strict";
const data=JSON.parse(document.getElementById("snapshot").textContent);
const $=id=>document.getElementById(id), panels=["reference","model"];
const rgb={reference:"#65e1d0",model:"#ffd080",bad:"#ff7257"};
const role={front:"正面",profile:"侧面",holdout:"留出视角"};
const kind={silhouette:"外轮廓",eyelid:"眼睑开口",lip_line:"唇线",lip_band:"唇色带"};
const missing={reference:"参考缺测",model:"模型缺测",clipped:"触及窗口边界"};
const single=c=>c.kind==="lip_line"||c.edge==="left"||c.edge==="right"||
  c.rows.some(r=>(r.reference||r.model)?.length===1);
const fmt=v=>Number.isFinite(v)?Number(v.toFixed(3)).toString():"—";
const pair=(values,signed=false)=>values?.map(v=>(signed&&v>0?"+":"")+fmt(v)).join(" / ")||"—";
const state=v=>v?"达标":"未达标";
const status=v=>v?"ok":"bad";
function node(parent,tag,text,cls=""){
  const el=document.createElement(tag);
  el.textContent=text; el.className=cls; parent.append(el); return el;
}
function button(parent,text,run,pressed){
  const el=node(parent,"button",text);
  if(pressed!==undefined)el.setAttribute("aria-pressed",String(pressed));
  el.onclick=run; return el;
}
function exceeds(c,r){
  return !r.missing&&(r.error_px.some(n=>Math.abs(n)>c.max_px)||
         (Number.isFinite(r.span_error_px)&&Math.abs(r.span_error_px)>c.max_px));
}
let v,curve,focusRow=null,zoom=1,pan=[0,0],page=0,images={};
const perPage=32;
const block=data.scope==="blockout";
$("scope").textContent=block?"可编辑素体初稿":"角色外观与神似度";
$("result").textContent="数值"+state(data.numerical_passed);
$("result").className=status(data.numerical_passed);
$("digest").textContent=data.model_sha256;
const groups=data.views.flatMap(v=>v.measures);
const miss=groups.reduce((s,c)=>s+c.samples-c.valid,0);
$("summary").textContent="测量快照  ·  "+data.views.length+" 个视角  ·  "+
    groups.filter(c=>c.passed).length+" / "+groups.length+" 条曲线达标  ·  "+miss+
    " 处缺测　｜　数值达标不等于人工验收通过。";
function draw(which){
  const canvas=$(which), image=images[which], dpr=window.devicePixelRatio||1;
  const W=canvas.clientWidth,H=canvas.clientHeight;
  canvas.width=Math.round(W*dpr);canvas.height=Math.round(H*dpr);
  if(!image?.naturalWidth||!W||!H)return;
  const [w,h]=v.camera.size, s=zoom*Math.min(W/w,H/h);
  const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);
  const X=x=>W/2+(x-(w-1)/2-pan[0])*s, Y=y=>H/2+(y-(h-1)/2-pan[1])*s;
  ctx.drawImage(image,X(-.5),Y(-.5),w*s,h*s);
  if(!$("marks").checked||!curve)return;
  ctx.save();ctx.beginPath();ctx.rect(X(-.5),Y(-.5),w*s,h*s);ctx.clip();
  const xy=(c,r,t)=>c.axis==="row"?[X(t),Y(r.at)]:[X(r.at),Y(t)];
  function trace(c,key,other){
    const rows=c.rows.slice().sort((a,b)=>a.at-b.at);
    ctx.beginPath();
    for(let i=0;i<(single(c)?1:2);i++){
      let pen=false;
      for(const r of rows){
        if(r.missing||!r[key]){pen=false;continue}
        const p=xy(c,r,r[key][i]);
        if(pen)ctx.lineTo(...p);else ctx.moveTo(...p);
        pen=true;
      }
    }
    ctx.setLineDash(other?[4,4]:[]);
    ctx.lineWidth=3;ctx.strokeStyle="#09121b9a";ctx.stroke();
    ctx.lineWidth=1.5;ctx.strokeStyle=rgb[key];ctx.stroke();
    ctx.setLineDash([]);
  }
  for(const c of $("all").checked?v.measures:[curve]){
    const other=which==="model"?"reference":"model";
    if($("ghost").checked)trace(c,other,true);
    trace(c,which,false);
    for(const r of c.rows){
      const active=c===curve&&r===focusRow;
      if(active||r.missing){
        ctx.strokeStyle=active?"white":rgb.bad;ctx.lineWidth=1;ctx.setLineDash([3,3]);
        ctx.beginPath();ctx.moveTo(...xy(c,r,0));ctx.lineTo(...xy(c,r,c.axis==="row"?w-1:h-1));ctx.stroke();ctx.setLineDash([]);
      }
      if(!r[which])continue;
      const bad=r.missing||exceeds(c,r);
      for(const value of r[which]){
        ctx.beginPath();ctx.arc(...xy(c,r,value),active?4.7:2.15,0,Math.PI*2);
        ctx.fillStyle=bad?rgb.bad:rgb[which];ctx.fill();
        ctx.strokeStyle=active?"white":"#10151cc0";ctx.lineWidth=active?2:1;ctx.stroke();
      }
    }
  }
  ctx.restore();
}
function repaint(){panels.forEach(draw)}
function magnify(factor){
  zoom=factor;
  if(zoom===1)pan=[0,0];
  $("zoom").replaceChildren();
  for(const f of [1,2,4,8])button($("zoom"),f===1?"适应":f+"×",()=>magnify(f),zoom===f);
  repaint();
}
for(const which of panels){
  const e=$(which);
  let start;
  e.onpointerdown=ev=>{
    if(zoom===1)return;
    start=[ev.clientX,ev.clientY,...pan];e.setPointerCapture(ev.pointerId);
  };
  e.onpointermove=ev=>{
    if(!e.hasPointerCapture(ev.pointerId)||!start)return;
    const [w,h]=v.camera.size, s=zoom*Math.min(e.clientWidth/w,e.clientHeight/h);
    pan=[w,h].map((l,i)=>Math.max(-l/2,Math.min(l/2,start[i+2]+(start[i]-[ev.clientX,ev.clientY][i])/s)));
    repaint();
  };
}
for(const key of ["all","ghost","marks"])$(key).onchange=repaint;
window.addEventListener("resize",repaint);
function detail(){
  const c=curve;
  for(const id of ["pages","stats","head","rows"])$(id).replaceChildren();
  if(!c){$("caption").textContent="此视角没有测量曲线";return}
  const axis=c.axis==="row", span=!single(c);
  const labels=axis?(span?"左 / 右":c.edge==="left"?"左界":c.edge==="right"?"右界":"横坐标"):span?"上 / 下":"纵坐标";
  $("caption").textContent=c.id+" · "+kind[c.kind]+" · "+state(c.passed);
  const total=Math.ceil(c.rows.length/perPage);
  if(total>1){
    button($("pages"),"上一页",()=>{page--;detail()}).disabled=!page;
    node($("pages"),"span",(page+1)+" / "+total);
    button($("pages"),"下一页",()=>{page++;detail()}).disabled=page+1>=total;
  }
  const source=c.source==="annotation"?"人工标注":"图像测量";
  node($("stats"),"p",source+"　对象 "+c.objects.join("、")+"　有效 "+c.valid+" / "+c.samples+
       "　计分偏差 "+fmt(c.score_px)+" px　限值 "+fmt(c.max_px)+" px　均方根 "+fmt(c.rms_px)+" px");
  node($("stats"),"p","坐标从裁框左上角像素中心 (0, 0) 起算。偏差为模型减参考，正值向"+
       (axis?"右。":"下。")+(span?"两端和跨度的偏差都参与计分。":"") + " 点选行列号可同步定位。");
  const headers=[axis?"行 Y":"列 X","参考 "+labels,"模型 "+labels,"偏差 "+labels];
  if(span)headers.push(axis?"宽度差":"高度差");
  headers.push("判定");
  for(const label of headers)node($("head"),"th",label);
  for(const r of c.rows.slice(page*perPage,(page+1)*perPage)){
    const tr=node($("rows"),"tr","",r===focusRow?"focus":"");
    const locate=()=>{
      focusRow=r;$("marks").checked=true;
      const [w,h]=v.camera.size, p=r.reference||r.model||[(axis?w:h)/2];
      const mid=(p[0]+p[p.length-1])/2;
      pan=[(axis?mid:r.at)-(w-1)/2,(axis?r.at:mid)-(h-1)/2];
      for(const row of $("rows").children)row.classList.toggle("focus",row===tr);
      const extent=(axis?w:h)/Math.max(1,Math.abs(p[0]-p[p.length-1]));
      magnify([8,4,2,1].find(z=>z<=Math.max(2,zoom)&&z<.9*extent)||1);
    };
    button(node(tr,"td",""),String(r.at),locate);
    node(tr,"td",pair(r.reference));node(tr,"td",pair(r.model));
    node(tr,"td",pair(r.error_px,true));
    if(span)node(tr,"td",r.span_error_px==null?"—":pair([r.span_error_px],true));
    const fail=exceeds(c,r);
    node(tr,"td",r.missing?missing[r.missing]:fail?"超差":"达标",r.missing||fail?"bad":"ok");
  }
  document.querySelector(".scroll").scrollTop=0;
}
function selectCurve(c){
  curve=c;focusRow=null;page=0;
  for(const [i,b] of [...$("curves").children].entries())b.setAttribute("aria-pressed",String(v.measures[i]===curve));
  detail(); magnify(1);
}
function selectView(index){
  v=data.views[index];images={};
  $("warning").textContent="";
  for(const [i,b] of [...$("views").children].entries())b.setAttribute("aria-pressed",String(index===i));
  const camera=v.camera, limits=v.capture.limitations||[];
  if(limits.includes("autoexec_blocked"))$("warning").textContent="自动脚本已被阻止，当前帧可能缺少相关变形。";
  if(limits.includes("assumed_unit_scale"))$("warning").textContent+=" 工程未声明物理单位，请核对比例。";
  $("camera").textContent=(v.capture.frame!=null?"帧 "+fmt(v.capture.frame)+"  ·  ":"")+"偏航 "+fmt(camera.yaw_deg)+"°  ·  "+fmt(camera.mm_per_px)+" mm/px  ·  "+camera.ss+"× 采样\n"+
    "裁框 "+v.roi.join(", ")+" px\n"+"机位中心 "+camera.center_mm.map(fmt).join(", ")+" mm";
  $("count").textContent=v.measures.filter(c=>c.passed).length+" / "+v.measures.length+" 达标";
  $("curves").replaceChildren();
  for(const c of v.measures){
    const b=button($("curves"),"",()=>selectCurve(c));
    const title=node(b,"span","","row");
    node(title,"b",c.id);node(title,"span",state(c.passed),"end "+status(c.passed));
    node(b,"small",kind[c.kind]+"　峰值 "+fmt(c.score_px)+" px　限值 "+fmt(c.max_px)+" px");
    if(c.samples!==c.valid)node(b,"small","有效 "+c.valid+" / "+c.samples+"　缺测 "+(c.samples-c.valid),"bad");
    else if(c.kind==="eyelid"&&c.mean_signed_px)node(b,"small","上睑平均偏差 "+pair([c.mean_signed_px[0]],true)+" px");
    else if(Number.isFinite(c.mean_span_error_px))node(b,"small",(c.axis==="row"?"平均宽度差 ":"平均高度差 ")+pair([c.mean_span_error_px],true)+" px");
  }
  for(const which of panels){
    const image=images[which]=new Image();
    image.onload=image.onerror=()=>{
      if(image!==images[which])return;
      if(!image.naturalWidth||image.naturalWidth!==camera.size[0]||image.naturalHeight!==camera.size[1]){
        delete images[which];
        $("warning").textContent+=" "+(which==="reference"?"参考图":"模型图")+"缺失或与机位尺寸不一致，无法对照。";
      }
      draw(which);
    };
    image.src="view-"+(index+1)+"-"+which+".png";
  }
  selectCurve(v.measures.find(c=>!c.passed)||v.measures[0]);
}
data.views.forEach((view,i)=>{
  const b=button($("views"),role[view.role]+" · "+view.id,()=>selectView(i));
  node(b,"small",state(view.passed),status(view.passed));
});
selectView(0);
</script></body></html>"""
