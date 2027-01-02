"""Offline front/profile observations. No learned landmarks or character assets."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess

import numpy as np

from file_lock import check_path
from morpheion_core.core import check

# Decode inside an isolated interpreter: Blender Python often has no Pillow.
# Do not pass file names or script fragments from a job to the decoder.
DECODE = """
import io, struct, sys, json
from PIL import Image, ImageOps
with Image.open(io.BytesIO(sys.stdin.buffer.read()),formats=("PNG","JPEG","WEBP")) as source:
    if source.width*source.height>25000000 or getattr(source,'n_frames',1)!=1:
        raise ValueError("one frame, 25 megapixels maximum")
    image=ImageOps.exif_transpose(source)
    box=json.loads(sys.argv[1])
    if box:
        x,y,w,h=box
        if min(x,y)<0 or min(w,h)<48 or x+w>image.width or y+h>image.height:
            raise ValueError("outside image")
        image=image.crop((x,y,x+w,y+h))
    w,h=image.size
    image=image.convert("RGBA")
    image.thumbnail((1400,1600),Image.Resampling.LANCZOS)
    sys.stdout.buffer.write(struct.pack('<4I',w,h,*image.size)+image.tobytes())
"""


def image(path, roi=None, *, segment=True):
    src = Path(path).absolute()
    for p in (*src.parents,src):
        check_path(p)
    check(src.is_file() and 0<src.stat().st_size<=32*1024**2, "原画限 32 MiB 的普通图片文件")
    raw = src.read_bytes()
    python = shutil.which("python3") or shutil.which("python")
    check(python,"原画读取需要安装 Pillow 的系统 Python")
    try:
        p = subprocess.run([python,"-IB","-c",DECODE,json.dumps(roi)],input=raw,
                           capture_output=True,timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("原画解码超时") from exc
    check(b"No module named 'PIL'" not in p.stderr, "原画解码请为系统 Python 3 安装 Pillow")
    check(not p.returncode and len(p.stdout)>=16,"请检查裁框范围，使用单帧 PNG/JPEG/WebP，最大 2500 万像素")
    w,h,n,m = struct.unpack_from("<4I",p.stdout)
    check(len(p.stdout)==16+n*m*4 and min(n,m)>=48, "原画或裁框过小，最小边 48 像素")
    pixels = np.frombuffer(p.stdout,dtype=np.uint8,offset=16).reshape(m,n,4)
    # Explicit, calibrated measurements do not depend on border segmentation.
    mask,method = foreground(pixels) if segment else (None, 'explicit')
    return pixels[:,:,:3],mask,dict(sha256=sha256(raw).hexdigest(),roi=roi,
        source_size=[w,h],analysis_size=[n,m],segmentation=method)


def foreground(pixels):
    """Estimate the support from transparency or a flat border. Exclude isolated dust."""
    rgb = pixels[:,:,:3].astype(np.int16)
    alpha = pixels[:,:,3]
    if np.mean(alpha<32)>.025:
        mask,method = alpha>=100,"alpha"
    else:
        boundary = np.concatenate((rgb[0],rgb[-1],rgb[:,0],rgb[:,-1]))
        bg = np.median(boundary,axis=0)
        spread = np.max(abs(boundary-bg),axis=1)
        check(np.mean(spread<24)>.52, "背景过于复杂，请提供透明底、纯色底或单人裁框")
        mask = np.max(abs(rgb-bg),axis=2)>max(14,3*np.median(spread))
        method = "border"
    a = np.pad(mask.astype(np.uint8),1)
    neighbors = sum(a[j:j+len(mask),i:i+mask.shape[1]] for i in range(3) for j in range(3))
    mask = mask & (neighbors>=3)
    check(.012<mask.mean()<.97, "没有识别到有效主体，请保留原画轮廓和少量背景")
    return mask,method


def bounds(mask):
    y = np.flatnonzero(mask.sum(axis=1)>=max(2,.005*mask.shape[1]))
    x = np.flatnonzero(mask.sum(axis=0)>=max(2,.005*mask.shape[0]))
    check(len(y)>30 and len(x)>20,"头部轮廓覆盖不足")
    return int(x[0]),int(y[0]),int(x[-1]),int(y[-1])


def head_crop(mask):
    """The first narrow run below the skull separates a full-body view at the neck."""
    l,t,r,b = bounds(mask)
    w = mask.shape[1]
    width = np.where(mask.any(1),w-mask.argmax(1)-mask[:,::-1].argmax(1),0)
    a = np.convolve(width,np.ones(5)/5,mode="same")
    start = t+max(15,int((b-t)*.07))
    end = t+int((b-t)*.32)
    check(start<end,"站姿头部过小，请另给正面头部图")
    bottom = start+int(np.argmin(a[start:end]))
    # Stop at the first minimum, not the base of a long neck.
    hits = np.flatnonzero(a[start:bottom+1]<a[bottom]*1.14)
    bottom = start+hits[0] if len(hits) else bottom
    check(bottom-t>32,"站姿图的头部像素不足，请另给头部图")
    return int(bottom)


def frame(mask):
    """Estimate a front or side head frame. Account for an optional narrow neck."""
    l,t,r,b = bounds(mask)
    check(.43<(r-l)/(b-t)<1.7,"需要单独的正面或侧面头部图，全身请给 --body-front")
    width = mask.shape[1]
    left = mask.argmax(1)
    right = width-1-mask[:,::-1].argmax(1)
    widths = np.maximum(0,right-left+1)
    span = b-t+1
    band = slice(t+int(.22*span),t+int(.55*span))
    size = float(np.median(widths[band]))
    center = float(np.median((left[band]+right[band])/2))
    if .13*size < np.median(widths[b-max(2,span//18):b]) < .70*size:
        neck = np.median(widths[b-max(2,span//18):b])
        reaches = np.flatnonzero((widths[t:b]>neck+size*.065)&(np.arange(b-t)>.55*span))
        if len(reaches) and reaches[-1]<.94*span:
            b = t+int(reaches[-1])+int(.05*span)
    check(b-t>=30 and size>20,"头部过小，请单独裁出头像")
    return center,float(t),float(b),size


def width_at(mask, y):
    rows = mask[max(0,round(y)-1):min(len(mask),round(y)+2)]
    check(len(rows)>0 and rows.any(1).all(),"头部截线缺测，请检查原图和裁框")
    left = rows.argmax(1)
    right = mask.shape[1]-rows[:,::-1].argmax(1)
    return float(np.median(right-left))


def _band(signal, start, stop):
    """Return the strongest connected run inside a normalised search window."""
    start,stop = max(0,round(start)),min(len(signal),round(stop))
    if start>=stop or signal[start:stop].max()<=0:
        return None
    peak = start+int(signal[start:stop].argmax())
    threshold = max(signal[peak]*.14,.05)
    a,b = peak,peak
    while a>start and signal[a-1]>=threshold:
        a-=1
    while b+1<stop and signal[b+1]>=threshold:
        b+=1
    return a,b


def _ink(rgb,mask,cx,t,b,span):
    """Find paired contrast bands, then measure each eye separately in its own crop."""
    gray = rgb.astype(np.float32)@np.array([.26,.62,.12],np.float32)
    yy,xx = np.ogrid[:len(mask),:mask.shape[1]]
    h = b-t
    norm = (xx-cx)/span
    center = mask & (abs(norm)<.38) & (yy>t+.32*h) & (yy<t+.91*h)
    if center.sum()<50:
        return {},["low_contrast"]
    light = float(np.percentile(gray[center],78))
    # Suppress slow falloff from side lighting. Detect the rim with local
    # contrast even when the iris is darker than a one-pixel eyelid line.
    radius = max(3,round(.048*h))
    box = np.pad(gray,radius,mode="edge")
    integral = np.pad(box,((1,0),(1,0))).cumsum(0,dtype=float).cumsum(1)
    d = 2*radius+1
    local = (integral[d:,d:]+integral[:-d,:-d]-integral[d:,:-d]-integral[:-d,d:])/(d*d)
    dark = np.clip((np.maximum(local,.67*light)-gray-18)/max(36.,light*.46),0,1)*center
    def half(sign):
        return dark*((sign*norm>.052)&(sign*norm<.37))
    left,right = half(-1),half(1)
    win = max(2,round(.032*h))
    signal = np.sqrt(left.sum(1)*right.sum(1))
    score = np.convolve(signal,np.ones(win)/win,mode="same")
    y = (np.arange(len(score))-t)/h
    score *= np.exp(-((y-.535)/.128)**2)
    score[(y<.365)|(y>.705)] = 0
    peak = int(np.argmax(score))
    issues, found = [],{}
    boxes = []
    if score[peak]>.018*span:
        a,d = max(0,peak-int(.076*h)), min(len(mask),peak+int(.104*h))
        for part in (left,right):
            block = part[a:d].copy()
            ink_rows = np.flatnonzero(block.sum(1)>.005*span)
            if not len(ink_rows):
                break
            runs = np.split(ink_rows,np.where(np.diff(ink_rows)>max(2,round(.013*h)))[0]+1)
            run = min(runs,key=lambda r:min(abs(r+a-peak)))
            block[:run[0]]=0
            block[run[-1]+1:]=0
            col = block.sum(0)
            active = np.flatnonzero((col>max(col.max()*.05,.25))|(block.max(0)>.48))
            if len(active)<3:
                break
            x0,x1 = active[[0,-1]]
            row = block[:,x0:x1+1].sum(1)
            bounds_y = np.flatnonzero(row>max(row.max()*.15,.25))
            if not len(bounds_y):
                break
            y0,y1 = bounds_y[[0,-1]]+a
            q = max(1,(x1-x0)//5)
            end_y = [int(block[:,x:x+q].sum(1).argmax())+a for x in (x0,x1-q+1)]
            slope = (end_y[1]-end_y[0])*(1 if x1<cx else -1)
            boxes.append([float(x0),float(y0),float(x1),float(y1),float(slope)])
    if len(boxes)==2:
        p = np.array(boxes)
        lengths = p[:,2]-p[:,0]+1
        if min(lengths)>.076*span and min(lengths)>.56*max(lengths):
            found["eye_boxes"] = boxes
            found["eye_center"] = float(np.mean(p[:,[1,3]]))
            found["eye_x"] = float((p[1,0]+p[1,2]-p[0,0]-p[0,2])/4)
            found["eye_width"] = float(lengths.mean())
            found["eye_height"] = float(np.mean(p[:,3]-p[:,1]+1))
            found["eye_tip"] = float(p[:,4].mean())
            brow = _band(signal,peak-.165*h,min(p[:,1])-.018*h)
            if brow and signal[brow[0]:brow[1]+1].max()>.023*span:
                found["brow_y"] = sum(brow)/2
    if "eye_center" not in found:
        issues.append("eyes_unobserved")
    red = rgb[:,:,0].astype(float)-rgb[:,:,1]
    base = float(np.median(red[center]))
    lip = np.maximum(dark,np.clip((red-base-30)/60,0,1))*center*(abs(norm)<.215)
    row = lip.sum(1)
    mouth = _band(row,t+.742*h,t+.929*h)
    if mouth:
        a,d = mouth
        col = lip[a:d+1].sum(0)
        xs = np.flatnonzero(col>max(.18,col.max()*.12))
        if len(xs) and xs[0]<cx<xs[-1] and xs[-1]-xs[0]>.055*span:
            found["mouth_center"] = (a+d)/2
            found["mouth_width"] = float(xs[-1]-xs[0]+1)
            found["mouth_box"] = [float(xs[0]),a,float(xs[-1]),d]
            found["mouth_x"] = float((xs[0]+xs[-1])/2)
            outer = max(1,len(xs)//7)
            ends = np.r_[xs[:outer],xs[-outer:]]
            found["corner"] = float((d-a)/2-np.average(np.arange(d-a+1),weights=lip[a:d+1,ends].sum(1)))
    if "mouth_center" not in found:
        issues.append("mouth_unobserved")
    nose = _band((dark*(abs(norm)<.065)).sum(1),t+.613*h,t+.737*h)
    if nose and "mouth_center" in found and sum(nose)/2 < found["mouth_center"]-.045*h:
        found["nose_y"] = sum(nose)/2
    return found,issues


def observe(front,side,base,reference_mm=None):
    """Independent image calibration; keep unconstrained observations for error reporting."""
    rgb,mask,meta = front
    cx,top,chin,span = frame(mask)
    import character_portrait
    portrait = character_portrait.read(front,side,base,reference_mm,(cx,top,chin,span))
    if portrait:
        return portrait
    h = chin-top
    drawing,issues = _ink(rgb,mask,cx,top,chin,span)
    nominal = base["crown_z"]-base["chin_z"]
    width = width_at(mask,top+.27*h)
    natural = h*base["skull_width"]/width
    height = reference_mm if reference_mm is not None else float(np.clip(natural,nominal-13,nominal+9))
    if reference_mm is None and abs(height-natural)>1:
        issues.append("head_aspect_limited")
    unit = height/h
    crown = base["crown_z"]
    lower = crown-height
    raw = {"chin_z":lower}
    stations = {"skull_width":205,"face_width":132,"jaw_width":.4*lower+.6*132,"chin_width":lower+8}
    excluded = []
    for key,z in stations.items():
        if not lower<z<crown:
            excluded.append(key)
            continue
        value = width_at(mask,top+(crown-z)/unit)*unit
        # Ear or hair beyond the cranium and the neck behind the chin are
        # not observations of the requested facial section.
        if (key=="face_width" and value>raw["skull_width"]*1.06 or
                key=="chin_width" and chin+4<len(mask) and mask[int(chin+3)].sum()*unit>.75*value or
                key=="jaw_width" and value>raw["skull_width"]):
            excluded.append(key)
        else:
            raw[key]=value
    if excluded:
        issues.append("occluded_sections")
    if side is not None:
        _,profile,info = side
        _,y0,y1,_ = frame(profile)
        lateral_unit = height/(y1-y0)
        raw["skull_depth"] = width_at(profile,y0+(crown-175)/lateral_unit)*lateral_unit
        info["mm_per_pixel"] = lateral_unit
    else:
        issues.append("depth_unobserved")
    allowance = {"face_width":6., "jaw_width":6., "chin_width":3.,
                 "skull_depth":7., "skull_width":6., "chin_z":14.}
    bounded = {k:round(float(np.clip(v,base[k]-allowance[k],base[k]+allowance[k])),5)
               for k,v in raw.items()}
    changed = [k for k in raw if abs(bounded[k]-raw[k])>.01]
    if changed:
        issues.append("outline_limited")
    return dict(front=meta,side=side[2] if side is not None else None,center_x=cx,top_y=top,
                chin_y=chin,mm_per_pixel=unit,raw_mm=raw,targets=bounded,limited=changed,excluded=excluded,
                features_px=drawing,review=issues)


def locate(report, base, default_eye, default_mouth, default_nose):
    """Project observed centres into the calibrated native head frame."""
    unit = report["mm_per_pixel"]
    f = report["features_px"]
    def z(y):
        return base["crown_z"]-(y-report["top_y"])*unit
    def limit(k,v,l,h):
        if v<l or v>h:
            report.setdefault("limited_features",[]).append(k)
        return round(float(np.clip(v,l,h)),4)

    eyes,mouth,nose = {},{},{}
    if "eye_center" in f:
        x = limit("eye_x",f["eye_x"]*unit,26,35)
        w = limit("eye_width",f["eye_width"]*unit,25,min(40,2*(x-9),2*(51-x)))
        h = limit("eye_height",f["eye_height"]*unit,11,21)
        ez = limit("eye_z",z(f["eye_center"]),max(126,default_eye-16),min(164,default_eye+10))
        eyes.update(eye_x=x,eye_z=ez,eye_width=w,eye_height=h,
                    eye_tip=limit("eye_tip",f["eye_tip"]*unit,-4,5),
                    iris_radius=round(min(w*.39,h*.51),3))
        if "iris_color" in f:
            eyes["iris_"+f["iris_color"]] = 1.
            eyes["iris_radius"] = limit("iris_radius",f["iris_radius"]*unit,3,min(14.,.42*w))
        if "brow_y" in f:
            eyes.update(brow_z=limit("brow_z",z(f["brow_y"]),ez+h*.5+7,ez+h*.5+18))
    if "mouth_center" in f:
        mouth.update(z=limit("mouth_z",z(f["mouth_center"]),max(80,base["chin_z"]+24,default_mouth-10),min(109,default_mouth+5)),
                     x=limit("mouth_x",(f["mouth_x"]-report["center_x"])*unit,-3,3),
                     width=limit("mouth_width",f["mouth_width"]*unit,24,44),
                     corner=limit("corner",f["corner"]*unit,-1.5,1.5))
    if "nose_y" in f:
        nose["nose_position"] = limit("nose_position",z(f["nose_y"])-default_nose,-4,4)
    if report.get("profile"):
        # Relief strength is dimensionless. A small baseline offset accounts
        # for the native blank already projecting forward above the lips.
        depth = report["profile"]["nose_to_lip_mm"]
        nose["nose_gain"] = limit("nose_gain",(depth-1.4)/12.6,.26,1.14)
    if report.get("limited_features"):
        report["review"].append("feature_limits")
    return eyes,mouth,nose
