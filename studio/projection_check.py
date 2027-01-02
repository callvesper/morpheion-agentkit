"""Measure final viewport geometry against separately supplied reference views."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np
from file_lock import check_path, exclusive
from morpheion_core.core import check
from morpheion_core.json_io import RawReport
from projection_measure import finite, measure
from storage import sha

FORMAT = "morpheion/projection/1"
REPORT = "Projection.json"
STATUS = "STATIC_ACCEPTANCE_STATUS.json"
REVIEW = "Human.json"
USAGE = "inspect --projection model.blend --spec checks.json --output new-dir"


def description():
    return dict(usage=[USAGE,"inspect --projection --example","inspect --projection --status DIR",
                       "inspect --projection --summary DIR",
                       "inspect --projection --record DIR --review decision.json"],
                scope="blockout 检查可编辑结构初稿。likeness 另查外观和人工相似度。均需独立正面和留出视角。",
                input="每视图给 image、roi、role、camera 与 curves。只读冷开最终 .blend，按可见首交测量。见 projection.md。",
                evidence="0 表示投影数值通过，2 表示超差或缺测。最终通过还须人工接受，查 --status 的 accepted。",
                review="决定文件含 evidence_id、decision (accept/reject)、reviewer、note，须来自人工明确结论。",
                summary="--summary 冷开复核后只输出分项读数与结论，无图像、路径、名称或评语。不能替代原证据。")


def example():
    return dict(format=FORMAT,scope="blockout",objects=["Skin","Eye_L","Eye_R","Lashes_L","Lashes_R"],
                fit_inputs=[dict(image="front.png",roi=[0,0,400,500],yaw_deg=0)],
                views=[dict(id="face",role="front",image="front.png",roi=[0,0,400,500],
                            camera=dict(center_mm=[0,0,150],yaw_deg=0,mm_per_px=.5,ss=2),
                            curves=[
                                dict(id="jaw",kind="silhouette",objects=["Skin"],samples=[293,298,303,308],
                                     anchor=200,green_min=100,max_px=4),
                                dict(id="left",kind="eyelid",objects=["Eye_L"],window=[200,290],
                                     samples=[[245,247,260],[260,242,262],[275,241,259]],max_px=3),
                                dict(id="right",kind="eyelid",objects=["Eye_R"],window=[200,290],
                                     samples=[[124,241,259],[139,242,262],[154,247,260]],max_px=3),
                                dict(id="lips",kind="lip_line",objects=["Skin"],window=[325,385],
                                     samples=[186,193,200,207,214],contrast=24,max_px=3)]),
                       dict(id="rear",role="holdout",image="back.png",roi=[0,0,400,500],
                            camera=dict(center_mm=[0,0,150],yaw_deg=180,mm_per_px=.5,ss=2),
                            curves=[dict(id="outline",kind="silhouette",objects=["Skin"],
                                         samples=[110,140,170,200],background=[255,255,255],max_px=4)])])


def _path(name):
    check(isinstance(name,Path) or type(name) is str and name.strip() and "\0" not in name,"输入路径无效")
    p = Path(os.path.abspath(name))
    for f in (*p.parents,p):
        check_path(f)
    return p


def _json(p,limit=2**21):
    def pairs(items):
        row = dict(items)
        check(len(row)==len(items),"JSON 含重复键")
        return row
    check(p.is_file() and 0<p.stat().st_size<=limit,"请检查文件大小或路径 "+str(p))
    data = json.loads(p.read_bytes(),object_pairs_hook=pairs)
    check(type(data) is dict,"需要 JSON 对象")
    json.dumps(data,allow_nan=False)
    return data


def _write(p,data):
    with p.open("x",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False,allow_nan=False,indent=2)
        f.write("\n")


def _keys(data,keys,label):
    check(type(data) is dict and set(data)==set(keys.split()),label+" 需要且仅接受 "+keys)


def _id(row,seen):
    name = row.get("id") if type(row) is dict else None
    check(type(name) is str and name.strip() and len(name)<=96 and name not in seen,"id 须非空、唯一且至多 96 字符")
    seen.add(name)


# Decode unscaled image pixels, not the generator's resized analysis frame.
_DECODE = """
import io,sys,hashlib
from PIL import Image,ImageOps
x,y,w,h=map(int,sys.argv[1:])
with Image.open(io.BytesIO(sys.stdin.buffer.read()),formats=('PNG','JPEG','WEBP')) as im:
    if im.width*im.height>25000000 or getattr(im,'n_frames',1)!=1:
        raise ValueError("size or frames")
    im=ImageOps.exif_transpose(im)
    if x+w>im.width or y+h>im.height:
        raise ValueError("ROI outside image")
    im=im.convert("RGBA")
    digest=hashlib.sha256(str(im.size).encode())
    for line in range(0,im.height,128):
        digest.update(im.crop((0,line,im.width,min(line+128,im.height))).tobytes())
    sys.stdout.buffer.write(digest.digest()+im.crop((x,y,x+w,y+h)).tobytes())
"""


def _source(base,row):
    source,rect = row["image"],row["roi"]
    check(type(source) is str and source.strip() and "\0" not in source,"需显式提供参考图")
    path = _path(base/source)
    check(path.is_file() and 0<path.stat().st_size<=32*1024**2,"参考图须为不超过 32 MiB 的普通文件")
    check(type(rect) is list and len(rect)==4 and all(type(v) is int for v in rect),"roi 需要四个整数")
    x,y,w,h = rect
    check(min(x,y)>=0 and min(w,h)>=8 and max(w,h)<=4096 and w*h<=8_000_000,"roi 超限")
    data = path.read_bytes()
    python = shutil.which("python3") or shutil.which("python")
    check(python,"需要系统 Python 3 和 Pillow")
    try:
        p = subprocess.run([python,"-IB","-c",_DECODE,*map(str,rect)],input=data,
                           capture_output=True,timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("参考图解码超时") from exc
    check(not p.returncode and len(p.stdout)==32+4*w*h,"解码失败。请核对裁框、系统 Pillow 和 PNG/JPEG/WebP 单帧格式")
    pixels = np.frombuffer(p.stdout,np.uint8,offset=32).reshape(h,w,4)
    fingerprint = sha256(str((w,h)).encode()+p.stdout[32:]).hexdigest()
    return pixels,dict(image=str(path),roi=rect,sha256=sha256(data).hexdigest(),image_pixels_sha256=p.stdout[:32].hex(),crop_sha256=fingerprint)


def _disjoint(one,two):
    if one["crop_sha256"]==two["crop_sha256"]:
        return False
    if one["image_pixels_sha256"]!=two["image_pixels_sha256"]:
        return True
    a,b,w,h = one["roi"]
    x,y,u,v = two["roi"]
    return a+w<=x or x+u<=a or b+h<=y or y+v<=b


def _angles(role,yaw):
    check(finite(yaw) and -180<=yaw<=180,"yaw_deg 须在 -180 到 180 之间")
    if role=="holdout":
        check(abs(yaw) in (45,180),"留出视角须为 ±45° 或背面")
    elif role=="front":
        check(yaw==0,"正面 yaw_deg 须为 0")
    else:
        check(role=="profile" and abs(yaw)==90,"侧面 yaw_deg 须为 ±90")


def load_spec(spec,base):
    _keys(spec,"format scope objects fit_inputs views","投影规格")
    check(spec["format"]==FORMAT and spec["scope"] in ("blockout","likeness"),"需指定版本和 blockout 或 likeness 范围")
    names = spec["objects"]
    check(type(names) is list and 0<len(names)<=512 and all(type(n) is str and n.strip() for n in names)
          and len(names)==len(set(names)),"objects 需要不重复的显式网格名")
    check(type(spec["fit_inputs"]) is list and len(spec["fit_inputs"])<=16,"请声明全部拟合输入，无图建模时用 []")
    check(type(spec["views"]) is list and 2<=len(spec["views"])<=8,"需要正面和独立留出视角，最多 8 图")
    inputs,views,seen = [],[],set()
    for item in spec["fit_inputs"]:
        _keys(item,"image roi yaw_deg","拟合来源")
        check(finite(item["yaw_deg"]) and item["yaw_deg"] in (-90,0,90),"拟合仅用正面和侧面，斜侧和背面须留出")
        inputs.append(dict(_source(base,item)[1],yaw_deg=item["yaw_deg"]))
    pixels = 0
    for item in spec["views"]:
        _keys(item,"id role image roi camera curves","验收视图")
        _id(item,seen)
        role,cam = item["role"],item["camera"]
        _keys(cam,"center_mm yaw_deg mm_per_px ss","相机")
        _angles(role,cam["yaw_deg"])
        source,meta = _source(base,item)
        h,w = source.shape[:2]
        pixels += w*h
        check(pixels<=12_000_000,"总裁框不能超过 1200 万像素")
        curves = item["curves"]
        check(type(curves) is list and 1<=len(curves)<=32,"每幅图需 1–32 条曲线")
        ids = set()
        for curve in curves:
            _id(curve,ids)
            check(type(curve.get("kind")) is str,"需要曲线类型")
        kinds = {r["kind"] for r in curves}
        if role=="front":
            required = {"silhouette","eyelid","lip_line"}
            if spec["scope"]=="likeness":
                required.add("lip_band")
            check(required<=kinds,"正面缺测项 "+str(sorted(required-kinds)))
            eyes = [r.get("objects") for r in curves if r["kind"]=="eyelid"]
            check(len(eyes)==2 and all(type(group) is list and group and
                  all(type(obj) is str and obj in names for obj in group) for group in eyes)
                  and set(eyes[0]).isdisjoint(eyes[1]),"须分别指定两眼不同的眼球部件并各标注一条曲线")
        if role=="holdout":
            check("silhouette" in kinds,"留出视角须复核轮廓")
        views.append((item,source,meta,dict(cam,size=[w,h])))
    roles = {item["role"] for item,_,_,_ in views}
    check({"front","holdout"}<=roles,"缺少正面或留出视角")
    for i,(item,_,a,_) in enumerate(views):
        if item["role"]!="holdout":
            continue
        check(all(_disjoint(a,b) for b in inputs) and
              all(i==j or _disjoint(a,b) for j,(_,_,b,_) in enumerate(views)),
              "留出图与拟合或其他视图重复或相交，请改用独立视角")
    return inputs,views


def _validate_sources(report):
    for row in [report["project"],report["spec"],*report["fit_inputs"],*(v["source"] for v in report["views"])]:
        path = _path(row["file"] if "file" in row else row["image"])
        check(path.is_file() and sha(path)==row["sha256"],"输入已改变或丢失，需重新验收 "+path.name)


def _run(model,spec_path,out):
    from projection_capture import capture
    from projection_report import write
    from quickview import png
    check(model.is_file() and model.suffix.lower()==".blend","需要最终 .blend 工程")
    check(spec_path.is_file() and spec_path.stat().st_size<=2**21,"请提供 2 MiB 内的独立规格")
    checksum,spec_hash = sha(model),sha(spec_path)
    spec = _json(spec_path)
    inputs,views = load_spec(spec,spec_path.parent)
    names = spec["objects"]
    frames = capture(model,names,[cam for _,_,_,cam in views],out)
    check(len(views)==len(frames),"投影视角缺失")
    report = dict(format=FORMAT,scope=spec["scope"],model_sha256=checksum,objects=names,
                  project=dict(file=str(model),sha256=checksum),spec=dict(file=str(spec_path),sha256=spec_hash),
                  fit_inputs=inputs,holdout_basis="declared_fit_inputs_and_disjoint_pixels",
                  priority="front_first_no_averaging",views=[],failed=[])
    pixels = {}
    for i,((item,image,src,cam),frame) in enumerate(zip(views,frames),1):
        check(frame["meta"]["model_sha256"]==checksum,"工程摘要不符")
        measures = [measure(curve,image,frame,names) for curve in item["curves"]]
        if item["role"]=="front":
            abscissas = [set(row["at"] for row in c["rows"]) for c in measures if c["kind"]=="eyelid"]
            check(any(max(a)<min(b) for a in abscissas for b in abscissas),"两眼扫描列须有独立范围")
        failed = [m["id"] for m in measures if not m["passed"]]
        if "autoexec_blocked" in frame["meta"]["limitations"]:
            failed.append("autoexec_blocked")
        report["failed"].extend([dict(view=item["id"],curve=c) for c in failed])
        report["views"].append(dict(id=item["id"],role=item["role"],roi=src["roi"],source=src,camera=cam,
                                    capture=frame["meta"],measures=measures,passed=not failed))
        for name,rgb,origin in (("reference",image[:,:,:3],"ORIGINAL_CROP"),("model",frame["rgb"],"FITTED")):
            file = f"view-{i}-{name}.png"
            if name=="reference" and np.any(image[:,:,3]!=255):
                alpha = image[:,:,3:4].astype(float)/255
                rgb = (rgb*alpha+(1-alpha)*np.array([239,243,245])).round().astype(np.uint8)
                origin = "FITTED"
            png(out/file,rgb)
            pixels[file] = origin
    report["numerical_passed"] = not report["failed"]
    report["front_passed"] = all(v["passed"] for v in report["views"] if v["role"]=="front")
    report["holdout_passed"] = all(v["passed"] for v in report["views"] if v["role"]=="holdout")
    _validate_sources(report)
    _write(out/REPORT,report)
    write(out,report)
    files = {name:sha(out/name) for name in [REPORT,"index.html",*pixels]}
    _write(out/STATUS,dict(pixel_provenance="FITTED",images=pixels,files=files))
    return report


def _decision(row,identity,ok):
    _keys(row,"evidence_id decision reviewer note","人工记录")
    check(row["evidence_id"]==identity,"人工决定与本次证据不符")
    check(row["decision"] in ("accept","reject"),"人工决定须为 accept 或 reject")
    check(all(type(row[k]) is str and 0<len(row[k].strip())<=2000 for k in ("reviewer","note")),"请写明复核人和意见")
    check(ok or row["decision"]=="reject","投影未通过，不能登记接受")


def _status(folder,report,identity,review=None):
    decision = review["decision"] if review else "pending"
    numerical = report["numerical_passed"]
    check(type(numerical) is bool and numerical==(not report["failed"])
          and (not numerical or report["front_passed"] and report["holdout_passed"]),"投影各项结果不一致")
    accepted = numerical and decision=="accept"
    return RawReport(dict(scope=report["scope"],evidence_id=identity,report=str(folder/REPORT),
        viewer_file=str(folder/"index.html"),front_passed=report["front_passed"],holdout_passed=report["holdout_passed"],
        numerical_passed=numerical,failed=report["failed"],human_review=decision,accepted=accepted,
        review_file=str(folder/REVIEW) if review else None))


def _replay(report,files,parent):
    """Re-evaluate the same external inputs before trusting a saved verdict."""
    check(type(report.get("project")) is dict and type(report.get("spec")) is dict
          and 2<=len(report["views"])<=8,"验收快照不完整")
    _validate_sources(report)
    model = _path(report["project"]["file"])
    spec = _path(report["spec"]["file"])
    with tempfile.TemporaryDirectory(dir=parent,prefix=".recheck-") as tmp:
        rebuilt = _run(model,spec,Path(tmp))
        for name,digest in files.items():
            if name!=REPORT:
                check(sha(Path(tmp)/name)==digest,"重新渲染与验收快照不符，请重新检查")
        # The process ID changes on every cold open, not the measured values.
        for data in (report,rebuilt):
            for view in data["views"]:
                view["capture"].pop("pid",None)
        check(json.dumps(report,sort_keys=True)==json.dumps(rebuilt,sort_keys=True),
              "独立复测与存档不一致，不能接受")


def _summary(response, report):
    # Only verified numeric fields, enumerations and the evidence digest. Do
    # not copy user-defined IDs, object names, reviewer notes or image paths.
    fields = ('scope','evidence_id','numerical_passed','front_passed','holdout_passed','human_review','accepted')
    metrics = ('kind','samples','valid','max_px','score_px','passed')
    views = [dict(role=v['role'], passed=v['passed'],
                  measures=[{k:m[k] for k in metrics} for m in v['measures']]) for v in report['views']]
    return RawReport(dict(format='morpheion/projection-summary/1', views=views,
                          **{k:response[k] for k in fields}))


def review(folder,decision_path=None,*,summary=False):
    check(folder.is_dir(),"请提供已生成的独立验收目录")
    with exclusive(folder,directory=True,wait=True):
        status = _path(folder/STATUS)
        identity = sha(status)
        manifest = _json(status)
        report = _json(_path(folder/REPORT),64*1024**2)
        check(report.get("format")==FORMAT and isinstance(report.get("views"),list),"验收报告格式无效")
        files = {REPORT,"index.html"}|{f"view-{i}-{suffix}.png" for i in range(1,len(report["views"])+1)
                                       for suffix in ("reference","model")}
        digests = manifest.get("files")
        check(type(digests) is dict and set(digests)==files and
              all(sha(_path(folder/name))==digests[name] for name in files),"报告或图像已更改，请重测")
        _replay(report,digests,folder.parent)
        target = _path(folder/REVIEW)
        if decision_path:
            item = _json(decision_path)
            _decision(item,identity,report["numerical_passed"])
            check(not target.exists(),"已有人工记录，不能覆盖")
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                new = Path(tmp)/REVIEW
                _write(new,dict(item,recorded_utc=datetime.now(timezone.utc).isoformat()))
                os.link(new,target)
        decision = None
        if target.exists():
            decision = _json(target)
            stamp = decision.pop("recorded_utc",None)
            check(type(stamp) is str and stamp,"记录缺少时间")
            _decision(decision,identity,report["numerical_passed"])
        response = _status(folder,report,identity,decision)
        if summary:
            response = _summary(response,report)
        return response,0 if response["accepted"] else 2


def command(args):
    if args==["--example"]:
        return RawReport(example()),0
    if not args or args==["--help"]:
        return RawReport(description()),0
    if len(args)==2 and args[0]=="--status":
        return review(_path(args[1]))
    if len(args)==2 and args[0]=="--summary":
        try:
            return review(_path(args[1]),summary=True)
        except Exception:
            # The outer CLI prints exception text, including paths from nested
            # image decoders and Blender. Keep those diagnostics local to --status.
            raise ValueError('无法生成摘要：独立复测失败，请在本机使用 --status 查看原因') from None
    if len(args)==4 and args[0]=="--record" and args[2]=="--review":
        return review(_path(args[1]),_path(args[3]))
    check(len(args)==5 and set(args[1::2])=={"--spec","--output"},USAGE)
    opts = dict(zip(args[1::2],args[2::2]))
    dest = _path(opts["--output"])
    check(dest.parent.is_dir() and not dest.exists(),"--output 请用已有父目录下的新目录")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".projection-") as tmp:
        out = Path(tmp)/"result"
        out.mkdir()
        report = _run(_path(args[0]),_path(opts["--spec"]),out)
        identity = sha(out/STATUS)
        with exclusive(dest.parent,directory=True,wait=True):
            check(not dest.exists() and not dest.is_symlink(),"验收目录已被占用")
            out.rename(dest)
    return _status(dest,report,identity),0 if report["numerical_passed"] else 2
