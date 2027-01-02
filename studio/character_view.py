"""Single-file, offline pose preview for the evaluated native cage."""
import base64
import json
from pathlib import Path

import numpy as np


LABELS = dict(Blink_L="左眼闭合", Blink_R="右眼闭合", Smile="微笑",
              Mouth_Open="张嘴", Mouth_Corner_L="左嘴角", Mouth_Corner_R="右嘴角")


def _pack(a, dtype):
    return base64.b64encode(np.asarray(a, dtype=dtype).tobytes()).decode("ascii")


def _scene(parts, report, pose):
    """Keep original polygon edges. Only moving vertices need a shape record."""
    vertices = np.vstack([p["v"] for p in parts])
    small = len(vertices) <= 65535
    index = "<u2" if small else "<u4"
    faces, slots, colors, shapes = [], [], [], []
    offset = 0
    for part in parts:
        # Repeat the last corner on triangles. The reader skips that edge.
        quads = [f if len(f) == 4 else (*f, f[-1]) for f in part["f"]]
        faces.append(np.asarray(quads) + offset)
        slots.append(np.asarray(part["materials"]) + len(colors))
        colors.extend(part["colors"])
        for key, target in part["shapes"].items():
            delta = target-part["v"]
            ids = np.flatnonzero(np.any(delta != 0, axis=1))
            if len(ids):
                shapes.append([key, _pack(ids+offset, index), _pack(delta[ids], "<f4")])
        offset += len(part["v"])
    order = np.argsort(np.concatenate(slots), kind="stable")
    counts = np.bincount(np.concatenate(slots), minlength=len(colors))
    loops = [report["eyes"][k]["seam_ids"] for k in ("L", "R")] + [report["mouth"]["seam_ids"]]
    apertures = [[row[len(row)//4], row[3*len(row)//4]] for row in loops]
    eye = vertices[loops[0]].mean(axis=0)
    scale = report.get("joint", {}).get("head_scale", 1.)
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    span = high-low
    head = [0., eye[1]+(75-report.get("eye_recess_mm",0))*scale, high[2]-114*scale]
    data = dict(vertices=_pack(vertices, "<f4"), faces=_pack(np.vstack(faces)[order], index),
                small=small, colors=colors, counts=counts.tolist(), shapes=shapes,
                pose={k: pose.get(k, 0.) for k in LABELS}, labels=LABELS, apertures=apertures,
                head=[head, 230*scale, 255*scale], depth=float(np.linalg.norm(span)*1.3),
                warnings=report.get("warnings", []), errors=report.get("observed_error", []),
                measures=report.get("measurements_mm", {}))
    if "body" in report:
        data.update(body=[((high+low)*.5).tolist(), span[0]*1.11, span[2]*1.09],
                    height=report["body"].get("height_mm"))
    return data


def write(folder, parts, report, pose):
    """Embed printable data only, never a source photograph or filesystem path."""
    folder = Path(folder)
    packet = json.dumps(_scene(parts, report, pose), ensure_ascii=False, allow_nan=False,
                        separators=(",", ":"), default=float).replace("<", r"\u003c")
    image = folder/"expressions.png"
    src = ("data:image/png;base64,"+base64.b64encode(image.read_bytes()).decode("ascii")
           if image.is_file() else "expressions.png")
    (folder/"index.html").write_text(_HTML.replace("@@IMAGE@@", src).replace("@@DATA@@", packet),
                                     encoding="utf-8")


_HTML = r"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>表情工作台 · Morpheion</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:dark;--mint:#7be5c7;--line:#303d4b;--muted:#a2b3c6}
body{margin:0;background:#10151c;color:#eef4ff;font:14px/1.55 system-ui,"Microsoft YaHei",sans-serif}
header,nav,.row,.buttons,label,footer{display:flex;align-items:center;gap:8px}
header,nav,.row,footer{justify-content:space-between}
header{padding:15px 22px;border-bottom:1px solid var(--line);gap:15px}
strong{color:var(--mint);letter-spacing:.16em;font-weight:650;font-size:13px}
h1,h2{margin:0;font-weight:620;font-size:15px}
h1{margin-right:auto;font-size:17px}
button{font:inherit;cursor:pointer;background:#222d39;border:1px solid #3b4a5b;color:inherit;border-radius:7px;padding:7px 13px}
button:hover{border-color:var(--mint)}button:disabled{opacity:.45;cursor:default}
button[aria-pressed=true],#save{color:#052c28;background:var(--mint);border-color:var(--mint);font-weight:600}
button:focus-visible,input:focus-visible,canvas:focus-visible{outline:2px solid var(--mint);outline-offset:2px}
main{display:grid;grid-template-columns:minmax(0,1fr) 310px;height:calc(100dvh - 69px);min-height:600px}
article{display:grid;grid-template-rows:auto 1fr auto;min-width:0}
aside,nav,footer{background:#161e28}
nav,footer{padding:12px 18px;border-bottom:1px solid var(--line);flex-wrap:wrap}
footer{border-top:1px solid var(--line);border-bottom:none;font-size:12px;color:var(--muted)}
#stage{position:relative;background:radial-gradient(ellipse at 54% 44%,#303f50,#17202b 76%);overflow:hidden}
#stage:before{content:"";position:absolute;inset:0;background:linear-gradient(#b3d6ff08 1px,transparent 1px),linear-gradient(90deg,#b3d6ff08 1px,transparent 1px);background-size:32px 32px}
canvas{position:absolute;inset:0;width:100%;height:100%;touch-action:none;cursor:grab}
canvas:active{cursor:grabbing}
#hud,#scale{position:absolute;top:16px;left:18px;background:#0d141ddd;padding:6px 10px;font-size:12px;border-radius:5px;pointer-events:none}
#scale{left:auto;right:18px;color:var(--mint)}
aside{border-left:1px solid var(--line);overflow:auto;scrollbar-width:thin;scrollbar-color:#43556a transparent}
section{border-bottom:1px solid var(--line);padding:17px 20px}
.row button{font-size:12px;padding:4px 10px}
label{margin:15px 0;display:grid;grid-template-columns:62px 1fr 43px}
input{width:100%;margin:0;accent-color:var(--mint);cursor:pointer}
output,dd,#hud,#scale{font-family:ui-monospace,monospace;font-variant-numeric:tabular-nums}
output,dd{margin:0;color:var(--mint);text-align:right}
small,summary,p{color:var(--muted);font-size:12px}
p{margin:7px 0 0;overflow-wrap:anywhere}
summary{cursor:pointer}summary:hover{color:var(--mint)}
dl{display:grid;grid-template-columns:1fr auto;gap:7px;margin:11px 0 0;font-size:13px}
dl dt{color:#cbd9e9}
#review{color:#ffc28b}
code{display:block;white-space:normal;line-height:1.7;margin-top:7px;font-size:12px;color:#d5e5f5}
#fallback{position:absolute;inset:0;padding:20px;overflow:auto;text-align:center}
#fallback p{color:var(--mint);margin:0 auto 16px}
img{max-width:100%;max-height:86%;object-fit:contain}
@media(max-width:930px){main{grid-template-columns:minmax(0,1fr) 275px}nav{padding:9px}button{padding:6px 9px}}
@media(min-width:721px) and (max-height:860px){section{padding:13px 18px}label{margin:11px 0}dl{gap:5px}}
@media(max-width:720px){#hud{display:none}#scale{right:8px;top:8px}main{display:block;height:auto}article{height:70dvh;min-height:445px}header{padding:11px 12px;gap:9px}strong{font-size:10px}h1{font-size:14px}aside{border:0}button{font-size:12px}.buttons{gap:5px}footer{padding:8px 12px}}
</style>
<header><strong>MORPHEION</strong><h1>表情工作台</h1><button id="save">导出 edits.json</button></header>
<main><article>
<nav><div class="buttons"><button id="head" aria-pressed="true">头部</button><button id="body" hidden>全身</button></div>
<div class="buttons"><button data-angle="0">正面</button><button data-angle="45">斜侧</button><button data-angle="90">侧面</button><button data-angle="180">背面</button></div>
<div class="buttons"><button id="wire" aria-pressed="false">线框</button><button id="home">视图复位</button></div></nav>
<div id="stage"><canvas tabindex="0" aria-label="三维模型。方向键旋转，加减键缩放"></canvas>
<span id="hud">正在准备网格…</span><span id="scale"></span>
<div id="fallback" hidden><p>当前浏览器无法使用 WebGL 2，以下为生成时的表情图。仍可调整并导出参数，图片不会随之更新。</p>
<img alt="生成时的表情预览" src="@@IMAGE@@"></div></div>
<footer><span>拖动旋转　滚轮缩放　Shift + 拖动平移</span><span id="angle"></span></footer>
</article><aside>
<section><div class="row"><h2>表情混合</h2><button id="reset">全部归零</button></div>
<div id="controls"></div><div class="row"><button id="restore">恢复初始值</button><small id="changes" role="status">初始值</small></div></section>
<section><div class="row"><h2>测量</h2><small>毫米</small></div><dl id="values"></dl></section>
<section><div class="row"><h2>生成记录</h2><small id="review"></small></div><div id="notes"></div>
<p>睑距和唇距随表情更新。新姿态需在重新生成后检查穿插。</p></section>
<section><details><summary>如何复用编辑结果</summary><p>导出的文件仅含六项表情权重。将原目录和新目录替换为实际路径。</p>
<code>generate character --reuse 原目录 --params edits.json --output 新目录</code></details></section>
</aside></main>
<script type="application/json" id="scene">@@DATA@@</script>
<script>
"use strict";
const $=s=>document.querySelector(s), data=JSON.parse($("#scene").textContent);
function unpack(str,T){
 const raw=atob(str), a=new Uint8Array(raw.length);
 for(let i=0;i<a.length;i++)a[i]=raw.charCodeAt(i);
 return new T(a.buffer);
}
const index=data.small?Uint16Array:Uint32Array, base=unpack(data.vertices,Float32Array);
const faces=unpack(data.faces,index), pos=base.slice(), pose={...data.pose};
const deltas=data.shapes.map(([key,ids,v])=>[key,unpack(ids,index),unpack(v,Float32Array)]);
function text(parent,tag,s){
 const el=document.createElement(tag);el.textContent=s;parent.append(el);return el;
}
function gauge(label){
 text($("#values"),"dt",label);return text($("#values"),"dd","");
}
const gaps=["左眼睑间距","右眼睑间距","唇间距"].map(gauge);
if(data.height)gauge("身高").textContent=data.height.toFixed(1);
for(const [key,label] of [["face_width","头坯面宽"],["jaw_width","头坯颌宽"]]){
 const value=data.measures[key];if(Number.isFinite(value))gauge(label).textContent=value.toFixed(2);
}
const warning={lids_unobserved:"睑缘证据不足，沿用原开口",lids_rejected:"睑缘拟合可能翻折，沿用原开口",pupil_unobserved:"瞳孔缺测，沿用原比例",orbit_depth_limited:"眶深保留部分偏差",hairline_estimated:"颅顶有发量估计",profile_unobserved:"侧面鼻尖缺测",depth_unobserved:"侧面深度缺测",eyes_unobserved:"眼部缺测",mouth_unobserved:"口部缺测",outline_rejected_base_retained:"尺寸拟合未通过，已保留基底",occluded_sections:"轮廓有遮挡",outline_limited:"轮廓拟合受限",feature_limits:"五官参数已限幅",standing_face_unobserved:"全身图未测面部"};
warning.nose_y_mismatch="正侧面鼻尖高度不一致，请核对定标与标注";
$("#review").textContent=data.warnings.length?data.warnings.length+" 项待复核":"未列警告";
for(const code of data.warnings)text($("#notes"),"p",warning[code]||code);
const measuredErrors=data.errors.filter(e=>Number.isFinite(e.error_px));
if(measuredErrors.length){
 const worst=measuredErrors.reduce((a,b)=>Math.abs(a.error_px)>Math.abs(b.error_px)?a:b);
 const names={nose_to_iris:"鼻尖至虹膜",nose_to_lip:"鼻唇前后差",chin_width:"颏宽",jaw_width:"颌宽",skull_width:"颅宽",skull_depth:"颅深",chin_z:"颏底",mouth_center:"嘴高",mouth_width:"嘴宽",eye_center:"眼位",eye_width:"眼宽",eye_height:"眼高",eye_x:"半眼距"};
 text($("#notes"),"p","拟合自检最大偏差 · "+(names[worst.metric]||worst.metric)+" "+Math.abs(worst.error_px).toFixed(2)+" px");
}
if(data.errors.length>measuredErrors.length)text($("#notes"),"p","部分截线缺测，详见 Measurements.json");
text($("#notes"),"p","可编辑素体初稿 · 独立验收请用 inspect --projection");
const sliders={}, canvas=$("canvas");
let draw=null,refresh=null,queued=false,dirty=true;
function request(){
 if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;if(dirty)update();if(draw)draw();});}
}
function update(){
 dirty=false;pos.set(base);
 for(const [key,ids,delta] of deltas){
  const w=pose[key];if(!w)continue;
  for(let i=0;i<ids.length;i++)for(let j=0;j<3;j++)pos[3*ids[i]+j]+=w*delta[3*i+j];
 }
 data.apertures.forEach(([a,b],i)=>gaps[i].textContent=(pos[a*3+2]-pos[b*3+2]).toFixed(2));
 if(refresh)refresh();
}
function edit(values){
 Object.assign(pose,values);
 for(const key in sliders){
  sliders[key].value=pose[key];sliders[key].nextSibling.value=Math.round(pose[key]*100)+"%";
 }
 $("#changes").textContent=Object.keys(pose).some(k=>pose[k]!==data.pose[k])?"已调整":"初始值";
 dirty=true;request();
}
for(const [key,label] of Object.entries(data.labels)){
 const row=text($("#controls"),"label",label),s=sliders[key]=document.createElement("input");
 Object.assign(s,{type:"range",min:0,max:1,step:.01,id:key});s.oninput=()=>edit({[key]:+s.value});
 row.append(s);text(row,"output","");
}
$("#reset").onclick=()=>edit(Object.fromEntries(Object.keys(pose).map(k=>[k,0])));
$("#restore").onclick=()=>edit(data.pose);
$("#save").onclick=()=>{
 const a=document.createElement("a"), file=new Blob([JSON.stringify({pose},null,2)+"\n"],{type:"application/json"});
 a.href=URL.createObjectURL(file);a.download="edits.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
 $("#changes").textContent="已请求下载";
};
function viewer(){
 const gl=canvas.getContext("webgl2",{antialias:true,alpha:true});
 if(!gl)throw Error("WebGL 2");
 const program=gl.createProgram();
 function shader(type,src){
  const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);
  if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
  gl.attachShader(program,s);
 }
 shader(gl.VERTEX_SHADER,`#version 300 es
 layout(location=0) in vec3 xyz;
 layout(location=1) in vec3 normal;
 uniform mat3 rot;
 uniform vec3 center,scale;
 uniform vec2 pan;
 out vec3 n;
 void main(){
  n=rot*normal;
  vec3 p=(rot*(xyz-center))*scale;
  gl_Position=vec4(p.xy+pan,p.z,1.);
 }`);
 shader(gl.FRAGMENT_SHADER,`#version 300 es
 precision highp float;
 in vec3 n;
 uniform vec3 color;
 uniform bool wire;
 out vec4 pixel;
 void main(){
  vec3 v=normalize(n);
  float light=dot(v,vec3(-.45,.52,.73));
  float gloss=pow(max(dot(v,normalize(vec3(-.33,.32,.88))),0.),32.);
  float rim=pow(1.-clamp(v.z,0.,1.),3.);
  vec3 tone=color*(.65+.36*max(light,0.)+.06*v.y)+.085*gloss+.085*rim;
  pixel=wire?vec4(.055,.19,.21,1.):vec4(tone,1.);
 }`);
 gl.linkProgram(program);
 if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
 gl.useProgram(program);
 const u=Object.fromEntries(["rot","scale","center","pan","color","wire"].map(k=>[k,gl.getUniformLocation(program,k)]));
 const triangles=[],edges=[],groups=[];
 let offset=0;
 for(let j=0;j<data.counts.length;j++){
  const start=triangles.length;
  for(let f=0;f<data.counts[j];f++){
   const a=faces[offset++],b=faces[offset++],c=faces[offset++],d=faces[offset++];
   triangles.push(a,b,c);edges.push(a,b,b,c,d,a);
   if(c!==d){triangles.push(a,c,d);edges.push(c,d);}
  }
  groups.push([data.colors[j],triangles.length-start,start*4]);
 }
 function elements(values){
  const buf=gl.createBuffer();gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,buf);
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint32Array(values),gl.STATIC_DRAW);return buf;
 }
 function attribute(i){
  const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);
  gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,3,gl.FLOAT,false,0,0);
  return arr=>{gl.bindBuffer(gl.ARRAY_BUFFER,buf);gl.bufferData(gl.ARRAY_BUFFER,arr,gl.DYNAMIC_DRAW);};
 }
 const tris=elements(triangles),lines=elements(edges),points=attribute(0),normals=attribute(1);
 const n=new Float32Array(pos.length);
 refresh=()=>{
  n.fill(0);
  for(let t=0;t<triangles.length;t+=3){
   const a=3*triangles[t],b=3*triangles[t+1],c=3*triangles[t+2];
   const x=pos[b]-pos[a],y=pos[b+1]-pos[a+1],z=pos[b+2]-pos[a+2];
   const i=pos[c]-pos[a],j=pos[c+1]-pos[a+1],k=pos[c+2]-pos[a+2];
   for(let s=t;s<t+3;s++){
    const v=3*triangles[s];n[v]+=y*k-z*j;n[v+1]+=z*i-x*k;n[v+2]+=x*j-y*i;
   }
  }
  for(let i=0;i<n.length;i+=3){
   const length=Math.hypot(n[i],n[i+1],n[i+2])||1;
   n[i]/=length;n[i+1]/=length;n[i+2]/=length;
  }
  points(pos);normals(n);
 };
 gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);
 let yaw=0,pitch=0,zoom=1,px=0,py=0,wire=false,focus="head";
 const drags=new Map();
 $("#hud").textContent=(base.length/3).toLocaleString()+" 顶点  ·  "+(faces.length/4).toLocaleString()+" 面";
 $("#body").hidden=!data.body;
 function reset(mode){
  focus=mode;px=py=yaw=pitch=0;zoom=1;
  for(const k of ["head","body"])$("#"+k).setAttribute("aria-pressed",k===mode);
  request();
 }
 $("#head").onclick=()=>reset("head");$("#body").onclick=()=>reset("body");
 $("#home").onclick=()=>reset(focus);canvas.ondblclick=()=>reset(focus);
 $("#wire").onclick=()=>{$("#wire").setAttribute("aria-pressed",wire=!wire);request();};
 if(matchMedia("(pointer:coarse)").matches)$("footer span").textContent="单指旋转　双指缩放或平移";
 const views=document.querySelectorAll("[data-angle]");
 views.forEach(el=>el.onclick=()=>{yaw=+el.dataset.angle;pitch=px=py=0;request();});
 function move(dx,dy,factor=1){
  yaw=(yaw+dx+540)%360-180;pitch=Math.min(89,Math.max(-89,pitch+dy));
  zoom=Math.max(.25,Math.min(12,zoom*factor));request();
 }
 canvas.onpointerdown=e=>{
  canvas.setPointerCapture(e.pointerId);
  drags.set(e.pointerId,{x:e.clientX,y:e.clientY,pan:e.shiftKey||e.button===2});
 };
 canvas.onpointermove=e=>{
  const drag=drags.get(e.pointerId);if(!drag)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  drag.x=e.clientX;drag.y=e.clientY;
  if(drags.size===2){
   const other=[...drags.values()].find(p=>p!==drag);
   const x=drag.x-other.x,y=drag.y-other.y;
   move(0,0,Math.max(1,Math.hypot(x,y))/Math.max(1,Math.hypot(x-dx,y-dy)));
   px+=dx/canvas.clientWidth;py-=dy/canvas.clientHeight;
  }else if(drag.pan){px+=2*dx/canvas.clientWidth;py-=2*dy/canvas.clientHeight;request();}
  else move(-dx*.42,dy*.42);
 };
 canvas.onlostpointercapture=e=>drags.delete(e.pointerId);
 canvas.oncontextmenu=e=>e.preventDefault();
 canvas.onwheel=e=>{e.preventDefault();move(0,0,Math.exp(-e.deltaY*.0014));};
 canvas.onkeydown=e=>{
  const delta={ArrowLeft:[-5,0],ArrowRight:[5,0],ArrowUp:[0,5],ArrowDown:[0,-5],"+":[0,0,1.1],"-":[0,0,.9]}[e.key];
  if(delta){e.preventDefault();move(...delta);}
 };
 draw=()=>{
  const ratio=Math.min(window.devicePixelRatio||1,2),w=Math.max(1,Math.round(canvas.clientWidth*ratio)),h=Math.max(1,Math.round(canvas.clientHeight*ratio));
  if(w!==canvas.width||h!==canvas.height){canvas.width=w;canvas.height=h;}
  gl.viewport(0,0,w,h);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  const [origin,sx,sy]=data[focus],unit=2*Math.min(w/sx,h/sy)*zoom;
  const a=yaw*Math.PI/180,b=pitch*Math.PI/180,c=Math.cos(a),s=Math.sin(a),C=Math.cos(b),S=Math.sin(b);
  gl.uniformMatrix3fv(u.rot,false,[c,-s*S,s*C,s,c*S,-c*C,0,C,S]);
  gl.uniform3fv(u.center,origin);gl.uniform3f(u.scale,unit/w,unit/h,-1/data.depth);gl.uniform2f(u.pan,px,py);
  gl.uniform1i(u.wire,0);gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,tris);
  if(wire){gl.enable(gl.POLYGON_OFFSET_FILL);gl.polygonOffset(1,1);}
  for(const [color,count,start] of groups){
   gl.uniform3fv(u.color,color);gl.drawElements(gl.TRIANGLES,count,gl.UNSIGNED_INT,start);
  }
  if(wire){
   gl.disable(gl.POLYGON_OFFSET_FILL);gl.uniform1i(u.wire,1);
   gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,lines);gl.drawElements(gl.LINES,edges.length,gl.UNSIGNED_INT,0);
  }
  $("#scale").textContent=Math.round(zoom*100)+"%";
  $("#angle").textContent="偏航 "+Math.round(yaw)+"°　俯仰 "+Math.round(pitch)+"°";
  views.forEach(el=>el.setAttribute("aria-pressed",pitch===0&&(yaw-Number(el.dataset.angle))%360===0));
 };
 new ResizeObserver(request).observe(canvas);
}
function fallback(){
 draw=refresh=null;$("#fallback").hidden=false;
 document.querySelectorAll("canvas,#hud,#scale,nav,footer").forEach(e=>e.style.display="none");
 $("article").style.gridTemplateRows="1fr";
}
canvas.addEventListener("webglcontextlost",fallback);
try{viewer();}catch(error){console.warn(error.message);fallback();}
edit({});
</script></html>"""
