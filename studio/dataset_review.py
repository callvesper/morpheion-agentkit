"""Side-blind, offline review. Only an explicit human decision can supply a target."""

import struct
import zlib
from base64 import b64encode
from hashlib import sha256

import numpy as np

from dataset_measure import ANGLES
from figure_io import keys, label
from morpheion_agentkit.core import check
from storage import canonical, digest


def png_shape(raw):
    check(raw.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") and len(raw) > 32, "只接受指定 PNG 对照图")
    w, h = struct.unpack(">II", raw[16:24])
    check(0 < w <= 16384 and 0 < h <= 16384, "图像尺寸无效")
    pos = 8
    pixels = False
    while pos + 12 <= len(raw):
        size, tag = struct.unpack_from(">I4s", raw, pos)
        end = pos + 8 + size
        check(
            end + 4 <= len(raw)
            and zlib.crc32(raw[pos + 4 : end]) == struct.unpack_from(">I", raw, end)[0],
            "PNG 不完整或校验失败",
        )
        if tag == b"IDAT" and size:
            pixels = True
        if tag == b"IEND" and not size and pixels and end + 4 == len(raw):
            return w, h
        pos = end + 4
    raise ValueError("缺少完整的 PNG 画面")


def photos(spec, base):
    keys(spec, "条件 图片")
    rig = label(spec["条件"])
    check(type(spec["图片"]) is dict and len(spec["图片"]) >= 2, "观感对照至少两机位")
    facts = {}
    images = {}
    for name, path in sorted(spec["图片"].items()):
        label(name)
        raw = (base / path).read_bytes()
        w, h = png_shape(raw)
        facts[name] = {"宽": w, "高": h, "摘要": sha256(raw).hexdigest()}
        images[name] = "data:image/png;base64," + b64encode(raw).decode("ascii")
    check(len({q["摘要"] for q in facts.values()}) == len(facts), "同一画面不能充当多机位")
    return {"条件": rig, "机位": facts}, images


def comparisons(job, records, base):
    specs = {r["编号"]: r for r in job["样本"]}
    result = {}
    seen = set()
    for item in job.get("对照", []):
        keys(item, "编号 候选 问题")
        k = label(item["编号"])
        ids = item["候选"]
        check(
            k not in result
            and type(ids) is list
            and len(ids) == 2
            and all(i in records for i in ids)
            and ids[0] != ids[1],
            "核对对照编号及两个不同候选",
        )
        a, b = sorted(ids)
        check((a, b) not in seen, "同对候选重复")
        seen.add((a, b))
        order = [a, b] if int(digest([k, a, b])[0], 16) % 2 == 0 else [b, a]
        pair = {"编号": k, "问题": label(item["问题"]), "顺序": order}
        result[k] = pair
        x, y = rows = [records[t] for t in order]
        excluded = sorted(set(x["排除"] + y["排除"]))
        pair["排除"] = excluded
        if excluded:
            continue
        check(
            all(x[q] == y[q] for q in ("角色", "几何组", "划分", "协议摘要", "姿势")),
            "对照需同角色、几何组、测量协议与姿势 " + k,
        )
        check(
            all(np.allclose(x["校准"][q], y["校准"][q], rtol=0, atol=1e-7) for q in x["校准"]),
            "对照需固定原点、坐标轴与标尺 " + k,
        )
        if x["特征"] == y["特征"]:
            excluded.append("量尺未分辨差异")
            continue
        plan = job["协议"][x["协议"]]
        views = [specs[t].get("视图") for t in order]
        show = {"编号": k, "问题": pair["问题"], "部位": plan["部位"], "姿势": x["姿势"]}
        if any(v is not None for v in views):
            check(all(v is not None for v in views), "候选缺少配对图")
            (first, images_a), (second, images_b) = [photos(v, base) for v in views]
            check(
                first["条件"] == second["条件"]
                and first["机位"].keys() == second["机位"].keys()
                and all(
                    (v["宽"], v["高"]) == (second["机位"][n]["宽"], second["机位"][n]["高"])
                    for n, v in first["机位"].items()
                ),
                "拍摄条件、机位或尺寸不一致",
            )
            check(first != second, "两侧画面相同")
            pair.update(证据类型="同机位图", 视图=[first, second])
            show["图片"] = [images_a, images_b]
        else:
            if all(u["外廓"] == v["外廓"] for u, v in zip(x["截面"], y["截面"], strict=True)):
                excluded.append("轮廓无差异，请提供同机位图")
                continue
            pair["证据类型"] = "截面外廓"
            show["外廓"] = [[[r["高度"], r["外廓"]] for r in row["截面"]] for row in rows]
        pair["对照摘要"] = digest(
            [
                job["格式"],
                job["用途"],
                pair,
                [
                    [r[q] for q in ("角色", "姿势", "模型摘要", "材质", "协议摘要", "特征", "截面")]
                    for r in rows
                ],
            ]
        )
        pair["展示"] = dict(show, 对照摘要=pair["对照摘要"])
    return result


def write(folder, pairs):
    from dataset_cli import VERSION

    rows = [p["展示"] for p in pairs.values() if not p["排除"]]
    if not rows:
        return
    data = (
        canonical({"格式": VERSION, "角度": ANGLES, "对照": rows})
        .replace("<", r"\u003c")
        .replace("&", r"\u0026")
    )
    page = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>造型台偏好对照</title>
<style>
body{max-width:1120px;margin:1.4rem auto;padding:0 14px;background:#f6f7f9;color:#233842;font:16px/1.55 system-ui}
h1{font-size:23px;margin:.35em 0} h2{font-size:18px;margin:.5em 0}
button,input{font:inherit;padding:6px 12px;border:1px solid #b6c6c9;background:white;color:inherit;border-radius:5px}
button{cursor:pointer}button:disabled{opacity:.5;cursor:default}button.active,#save{background:#075e61;color:white}
section{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:12px 0}
#frame{max-height:53vh;overflow:auto}article{display:grid;grid-template-columns:1fr 1fr;gap:9px}
figure{margin:0;min-width:0;position:relative;background:white}canvas,img{display:block;max-width:100%;margin:auto}
canvas{width:100%;height:auto}b{position:absolute;top:4px;left:7px;background:#fff;padding:0 4px}
#why{flex:1;min-width:160px}small{color:#52636c}
</style>
<section><h1>形体对照</h1><span id="count"></span><input id="who" placeholder="评价者代号" size="12" maxlength="40"></section>
<h2 id="question"></h2><small id="info"></small><section id="angles"></section><div id="frame"></div>
<section id="options"></section><section><label for="why">取舍依据</label><input id="why" maxlength="300" placeholder="可选，说明部位、方向和原因"></section>
<section><button id="prev">上一组</button><button id="next">下一组</button><button id="save">导出已选记录</button></section>
<small>可以跳过或只导出已选项。选择仅保存在本页内存，关闭前请导出。</small>
<script>
const pack=__PACK__,items=pack.对照,$=id=>document.getElementById(id);
let i=0;const votes=items.map(()=>({选择:'',原因:''}));
function draw(canvas,profile,j,size){
 canvas.width=600;canvas.height=480;const ctx=canvas.getContext('2d');
 ctx.beginPath();
 for(const side of [0,1]){
 const seq=side===0?profile:profile.slice().reverse();
 for(const [z,limits] of seq)ctx.lineTo(300+(limits[j][side]-size.x)*size.s,255-(z-size.z)*size.s);
 }
 ctx.closePath();ctx.fillStyle='#dce9ea';ctx.fill();ctx.strokeStyle='#1b6372';ctx.lineWidth=2;ctx.stroke()
}
function update(){
 $('count').textContent=(i+1)+' / '+items.length+'　已选 '+votes.filter(x=>x.选择).length+' 组';
 for(const b of $('options').children)b.classList.toggle('active',votes[i].选择===b.value);
 $('prev').disabled=i===0;$('next').disabled=i===items.length-1;
}
function show(){
 const d=items[i];$('question').textContent=d.问题;
 $('info').textContent=[d.部位,d.姿势,d.图片?'同机位图片，按画面判断':'四向截面外廓，仅判断轮廓。截面间为连线，亮暗、材质与动态未展示。'].join('　');
 $('why').value=votes[i].原因;
 const frame=$('frame'),tabs=$('angles');frame.replaceChildren();tabs.replaceChildren();
 const views=d.图片?Object.keys(d.图片[0]):pack.角度;
 const pts=d.外廓?.flat(),xs=pts?.flatMap(p=>p[1].flat()),zs=pts?.map(p=>p[0]);
 const box=pts?{x:(Math.min(...xs)+Math.max(...xs))/2,z:(Math.min(...zs)+Math.max(...zs))/2,
   s:Math.min(530/(Math.max(...xs)-Math.min(...xs)),407/(Math.max(...zs)-Math.min(...zs)))}:null;
 for(const [j,key] of views.entries()){
 const line=document.createElement('article'),tab=document.createElement('button');
 tab.textContent=d.图片?key:key+'°';
 tab.onclick=()=>{
   for(const row of frame.children)row.style.display=row===line?'grid':'none';
   for(const b of tabs.children)b.classList.toggle('active',b===tab);
   frame.scrollTop=0
 };
 tabs.append(tab);
 for(const side of [0,1]){
 const fig=document.createElement('figure'),b=document.createElement('b');b.textContent=side?'B':'A';
 const el=document.createElement(d.图片?'img':'canvas');
 if(d.图片){el.alt=key;el.src=d.图片[side][key]}else draw(el,d.外廓[side],j,box);
 fig.append(b,el);line.append(fig)
 }
 frame.append(line)
 }
 tabs.firstChild.click();update()
}
for(const val of ['A','B','相当','都不合适','看不清']){
 const b=document.createElement('button');b.textContent=val;b.value=val;b.onclick=()=>{votes[i].选择=votes[i].选择===val?'':val;update()};$('options').append(b)
}
$('why').oninput=e=>votes[i].原因=e.target.value;
$('prev').onclick=()=>{i--;show()};$('next').onclick=()=>{i++;show()};
$('save').onclick=()=>{
 const who=$('who').value.trim();
 const choices=votes.flatMap((v,k)=>v.选择?[{编号:items[k].编号,对照摘要:items[k].对照摘要,...v}]:[]);
 if(!who||!choices.length)return alert('请填评价者代号并至少选一组');
 const file=new Blob([JSON.stringify({格式:pack.格式,来源:'人工',评价者:who,选择:choices},null,2)],{type:'application/json'});
 const link=document.createElement('a');link.download='ratings.json';link.href=URL.createObjectURL(file);link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2000)
};show()
</script></html>"""
    (folder / "review.html").write_text(page.replace("__PACK__", data), encoding="utf-8")
