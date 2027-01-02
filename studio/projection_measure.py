"""Compare annotated or directly observed pixels to evaluated first hits.

This module knows nothing about head recipes, landmarks or vertex indices.
All points use the local reference ROI, pixel centres at integer coordinates.
"""
from collections import Counter
import numpy as np

from morpheion_core.core import check


def finite(v):
    return type(v) in (int,float) and abs(v)<1.e12


def _runs(mask):
    indices = np.flatnonzero(mask)
    return np.split(indices,np.flatnonzero(np.diff(indices)>1)+1) if len(indices) else []


def _bounds(mask, anchor=None):
    runs = _runs(mask)
    if anchor is not None:
        # Separate cheek seeds keep an intervening dark lip or nose shadow
        # from splitting a contour. Neither seed may be silently discarded.
        seeds = anchor if type(anchor) is list else [anchor]
        if not all(mask[s] for s in seeds):
            return None
        runs = [r for r in runs if any(r[0]<=s<=r[-1] for s in seeds)]
    if not runs:
        return None
    return [float(runs[0][0]),float(runs[-1][-1])]


def _dark(values, valid, contrast):
    if valid.sum()<3:
        return None
    sample = values[valid]
    if float(np.percentile(sample,85))-float(sample.min()) < contrast:
        return None
    dark = np.flatnonzero(valid & (values<=float(sample.min())+2))
    if np.any(np.diff(dark)>1):
        return None
    return [float(np.mean(dark))]


def _body_mask(rgba, opts):
    # Use a declared background or alpha, never a colour inferred from the mesh.
    if "background" not in opts:
        check("threshold" not in opts,"背景阈值需要 background")
        return rgba[:,:,3]>=128
    color = opts["background"]
    check(type(color) is list and len(color)==3 and all(type(v) is int and 0<=v<=255 for v in color),
          "background 需要三项 RGB 0–255")
    return (np.max(abs(rgba[:,:,:3].astype(np.int16)-color),axis=2)>opts.get("threshold",16)) & (rgba[:,:,3]>=128)


def _measure_line(kind,index,ref,model,indices,opts,mask):
    if kind=="silhouette":
        # Only pixels whose first hit is an explicitly requested part count.
        visible = np.isin(model["ids"][index],indices)
        target = None
        if mask is not None:
            target = _bounds(mask[index],opts.get("anchor"))
        return target,_bounds(visible,opts.get("anchor"))
    lo,hi = opts["window"]
    line = np.s_[lo:hi+1,index]
    raw,lit = ref[line],model["rgb"][line]
    seen = np.isin(model["ids"][line],indices)
    if kind=="eyelid":
        # The opening is the exposed globe, not a lid seam or the dark lash.
        expected = None
        runs = _runs(seen)
        hit = _bounds(seen) if len(runs)==1 else None
        if hit:
            # The boundary of an exposed surface lies between neighbouring
            # pixel centres. Report the midpoint, with half-pixel precision.
            hit = [hit[0]-.5,hit[1]+.5]
    elif kind=="lip_line":
        contrast = opts.get("contrast",24)
        expected = _dark(raw[:,1],raw[:,3]>=128,contrast)
        hit = _dark(lit[:,1],seen,contrast)
    else:
        def band(row,valid):
            active = (row[:,0].astype(np.int16)-row[:,1]>opts.get("threshold",55))&valid
            found = np.flatnonzero(active)
            if len(found)<2 or not valid[found[0]:found[-1]+1].all():
                return None
            # A narrow oral cleft can interrupt colour. A large gap or
            # scattered isolated coloured fragments do not define a lip.
            if np.max(np.diff(found))>3 or len(found)<.8*(found[-1]-found[0]+1):
                return None
            return _bounds(active)
        expected = band(raw,raw[:,3]>=128)
        hit = band(lit,seen)
    return tuple([v+lo for v in item] if item else None for item in (expected,hit))


def measure(curve,ref,frame,names):
    """Collect signed per-ray residuals. A missing ray never contributes zero."""
    check(type(curve) is dict,"每条曲线需要对象")
    kind = curve.get("kind")
    check(kind in ("silhouette","eyelid","lip_line","lip_band"),"未知投影曲线类型")
    extra = {"silhouette":{"anchor","background","threshold","green_min","edge"},
             "eyelid":{"window"},"lip_line":{"window","contrast"},"lip_band":{"window","threshold"}}[kind]
    unknown = curve.keys()-({"id","kind","objects","samples","max_px"}|extra)
    check(not unknown,"曲线存在未知字段 "+str(sorted(unknown)))
    tolerance = curve.get("max_px")
    check(finite(tolerance) and tolerance>=0,"每条曲线须预先指定非负 max_px")
    scope = curve.get("objects")
    check(type(scope) is list and scope and all(type(s) is str and s in names for s in scope)
          and len(scope)==len(set(scope)),"曲线须指定参与投影的 objects 子集")
    ids = [names.index(s) for s in scope]
    h,w = ref.shape[:2]
    horizontal = kind=="silhouette"
    size,bound = (h,w) if horizontal else (w,h)
    samples = curve.get("samples")
    check(type(samples) is list and 3<=len(samples)<=4096,"每条曲线需 3–4096 个独立样本")
    manual = type(samples[0]) is list
    edge = curve.get("edge","both")
    check(edge in ("left","right","both"),"edge 需为 left、right 或 both")
    count = 1 if kind=="lip_line" or edge!="both" else 2
    check(kind!="eyelid" or manual,"须独立标注上、下眼睑开口，不能从眼线颜色猜测")
    for k in ("threshold","green_min","contrast"):
        if k in curve:
            check(type(curve[k]) is int and 0<curve[k]<255,k+" 需为 1–254")
    mask = None
    if horizontal:
        anchor = curve.get("anchor")
        seeds = anchor if type(anchor) is list else [anchor]
        check(anchor is None or len(seeds) in (1,2) and all(type(a) is int and 0<=a<w for a in seeds),
              "anchor 需要裁框内的一列或左右两列")
        if not manual:
            if "green_min" in curve:
                check(anchor is not None and not {"background","threshold"}.intersection(curve),
                      "连续亮区需要 anchor，不能与背景色模式混用")
                mask = (ref[:,:,1]>=curve["green_min"])&(ref[:,:,3]>=128)
            else:
                mask = _body_mask(ref,curve)
        else:
            check(not {"background","green_min","threshold"}.intersection(curve),"手工边界不能同时使用自动分割")
    else:
        win = curve.get("window")
        check(type(win) is list and len(win)==2 and all(type(x) is int for x in win)
              and 0<=win[0]<win[1]<h,"window 须为裁框内上下行号，含两端")
    rows,errors,delta,seen = [],[],[],set()
    for mark in samples:
        if manual:
            check(type(mark) is list and len(mark)==count+1,"请统一给出手工标注或扫描行列")
            index,*target = mark
            check(all(finite(v) and 0<=v<bound for v in target) and
                  (count==1 or target[0]<target[1]),"标注超出裁框或顺序错误")
        else:
            index = mark
        check(type(index) is int and 0<=index<size and index not in seen,"扫描行列越界或重复")
        seen.add(index)
        auto,hit = _measure_line(kind,index,ref,frame,ids,curve,mask)
        if edge!="both":
            col = 0 if edge=="left" else 1
            auto = [auto[col]] if auto else None
            hit = [hit[col]] if hit else None
        if not manual:
            target = auto
        lo,hi = (0,w-1) if horizontal else curve["window"]
        row = dict(at=index,reference=target,model=hit)
        if target is None or hit is None:
            row["missing"] = "reference" if target is None else "model"
        elif min(target)<=lo or max(target)>=hi or min(hit)<=lo or max(hit)>=hi:
            row["missing"] = "clipped"
        else:
            residual = np.subtract(hit,target).tolist()
            row["error_px"] = residual
            errors.append(residual)
            if count==2:
                row["span_error_px"] = residual[1]-residual[0]
                delta.append(row["span_error_px"])
        rows.append(row)
    missing = Counter(r["missing"] for r in rows if "missing" in r)
    stats = dict(samples=len(rows),valid=len(errors),missing=dict(missing))
    peak = None
    if errors:
        array = np.asarray(errors)
        peak = float(abs(array).max())
        stats.update(peak_px=peak,rms_px=float(np.sqrt(np.mean(array**2))),
                     mean_signed_px=np.mean(array,axis=0).tolist())
    if delta:
        stats.update(mean_span_error_px=float(np.mean(delta)),peak_span_error_px=float(max(map(abs,delta))))
        # A symmetric change can put each edge within tolerance even when
        # the opening height or silhouette width is far outside it.
        peak = max(peak,stats["peak_span_error_px"])
    return dict(id=curve["id"],kind=kind,objects=scope,edge=edge,source="annotation" if manual else "image",
                axis="row" if horizontal else "column",max_px=tolerance,score_px=peak,
                passed=bool(not missing and peak is not None and peak<=tolerance),**stats,rows=rows)
