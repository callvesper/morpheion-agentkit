"""Compare the same measured neighbourhood, material samples and triangle pairs."""
import numpy as np
from .activity import measured
from .inspect_surface import scan,LIMIT
from .surface import hinges
from .region import silhouette,volume_change
from .core import check,distances,risk


@measured
def evaluate(p,q,f,g,k,radius,protected,*,base=None,repair=True,outline=False,volume=False,limit=1.0,
             smoothing=False,form=False):
    check(not form or not (repair or smoothing), '主动塑形不能用于修复或平滑')
    check(p.shape==q.shape and f.shape==g.shape,"前后拓扑不可比")
    if base is None:base=scan(p,f,fields=True)
    old,a=base
    new,b=scan(q,g,fields=True)
    jump=np.linalg.norm(q-p,axis=1)
    moved=jump>1e-7
    check(moved.any(),"无可测位移")
    d=distances(dict(p1=p,e=a["edge"]),int(k),min(80.,radius*1.8))
    before=np.max(abs(a["angles"]),axis=1)
    after=np.max(abs(b["angles"]),axis=1)
    valid=a["valid"]&b["valid"]
    lost=a["valid"]&~b["valid"]
    diff=after-before
    zone=d<radius
    # Include distant companion strokes and the three-ring footprint of every moved point.
    affected=moved.copy()
    for graph in (a,b):
        area=moved.copy()
        for _ in range(3):
            e=graph["edge"]
            area[e[area[e].any(1)]]=True
        affected|=area
    near=affected|zone|(d<radius*1.45)
    alerts=[]
    def require(ok,why):
        if not ok: alerts.append(why)
    def pair(x,y):return np.round([x,y],6).tolist()
    def summary(mask):
        use=valid&mask
        ids=np.flatnonzero(use)
        if len(ids)==0:return dict(可比点=0)
        i=int(ids[before[ids].argmax()])
        j=int(ids[after[ids].argmax()])
        return dict(可比点=len(ids),原峰点=i,原峰同位度=pair(before[i],after[i]),现峰点=j,现峰同位度=pair(before[j],after[j]),
            全窗峰度=pair(before[i],after[j]),新增超限=int(((before[ids]<=LIMIT)&(after[ids]>LIMIT)).sum()),
            同点最大增角度=round(float(diff[ids].max()),6))
    regions={name:summary(mask) for name,mask in (("内区",d<radius*.73),("过渡", (d>=radius*.73)&zone),("邻区",near&~zone),("全窗",near),("全表",np.ones(len(p),bool)))}
    # Even if Blender retessellates a quad, both diagonal choices must remain valid.
    tests=[]
    for tri in ([f] if np.array_equal(f,g) else [f,g]):
        checks=risk(p,q,tri[moved[tri].any(1)])
        require(not checks['翻面或垂直'],"翻面")
        tests.append(hinges(p,q,tri,np.where(moved,np.minimum(d,.99*radius),d),.73*radius,radius))
    rise=max((entry["最大增角度"] for t in tests for entry in t.values()),default=None)
    protected_shift=float(jump[protected].max(initial=0))
    dv,h=volume_change(p,q,f)
    support=silhouette(p,q)
    require(protected_shift<=5.e-5,'保护点移动')
    require(jump.max()<=limit+5.e-5,'实际位移超限')
    require(support<=(5.e-5 if outline else .60005),'轮廓变化')
    require(abs(h)<=(5.e-5 if volume else .30005),'体量变化')
    require(not lost.any(),"出现新增缺测")
    require(not ((~valid)&moved).any(),"作用区有缺测点")
    require(rise is not None and rise<=2.,"同边增角超限")
    crossed = valid & (before <= LIMIT) & (after > LIMIT)
    neighbor = valid & ~zone & (after > LIMIT) & (diff > .05)
    extra = {}
    advisory = []
    if form:
        # Absolute surface diagnoses are still reported. Intentional relief
        # is judged on the actual increment, on BOTH material triangulations,
        # not by subtracting independently selected peak axes/conic fits.
        from .brush_form import measure_increment
        trials = [measure_increment(p, q, tri, moved, radius, limit)
                  for tri in ([f] if np.array_equal(f, g) else [f, g])]
        stable = valid & ~a['stable'] & b['stable']
        witnesses = []
        for kind, mask, label in (('crossing', crossed, '曲面新增超限点'),
                                  ('stable', stable, '新增双尺度一致点'),
                                  ('neighbor', neighbor, '邻区原曲面增角')):
            ix = np.flatnonzero(mask)
            if len(ix):
                i = int(ix[diff[ix].argmax()])
                advisory.append(f'{label} {len(ix)} 处，请复核点 {i}')
                witnesses.append(dict(kind=kind, vertex_index=i, at_mm=p[i].round(5).tolist(),
                                      angles_deg=pair(before[i], after[i]), moved=bool(moved[i])))
        extra['material_form'] = dict(
            measurements=trials, surface_crossings=int(crossed.sum()),
            surface_neighbor_rises=int(neighbor.sum()),
            new_stable_sites=int(stable.sum()), witnesses=witnesses,
            review_required=True)
        if not advisory:
            advisory.append('主动塑形仅通过增量检查，需复核外观')
    else:
        require(not crossed.any(), "出现新增超限点")
        require(not neighbor.any(),"邻区折角增加")
    if repair:
        require(valid[k] and after[k]<before[k],"原峰未降")
        require(regions["全窗"]["可比点"] and after[near&valid].max()<=LIMIT,"全窗仍超限")
        require(regions["邻区"]["可比点"]>0,"邻区缺测")
    elif not form:
        require(not (moved&valid&(diff>2.)).any(),"局部新增折角")
    # Signed trace of the fitted curvature tensor on identical, valid material samples.
    def curvature(mask):
        use = mask & valid
        if not use.any():
            return dict(samples=0)
        x, y = a["curvature"][use], b["curvature"][use]
        return dict(samples=int(use.sum()), rms_per_mm=pair(np.sqrt(np.mean(x*x)), np.sqrt(np.mean(y*y))),
                    peak_abs_per_mm=pair(np.max(abs(x)), np.max(abs(y))),
                    max_delta_per_mm=round(float(np.max(abs(y-x))), 7))
    comparison = dict(window=curvature(zone), neighbor=curvature(near & ~zone))
    if smoothing:
        # Smoothing has a narrower remit than a deliberate reshape. Never
        # accept a newly corroborated crease, even at a previously flagged
        # single-scale site or when a distant lip dominates the window peak.
        corroborated = valid & ~a["stable"] & b["stable"]
        window = regions["全窗"]
        require(valid[k] and regions["邻区"]["可比点"], "平滑落点或邻区缺测")
        require(not corroborated.any(), "新增双尺度一致折痕")
        if window["可比点"]:
            peak, now = window["原峰点"], window["现峰点"]
            require(after[now] <= before[peak] + 1e-4, "平滑后全窗峰增大")
        extra["smooth_measurement"] = smooth_measurement(
            p, q, k, window, before, after, valid, crossed, corroborated, comparison)
    return dict(通过=not alerts,curvature_comparison=comparison,需复核=list(dict.fromkeys(alerts+advisory)),原峰点=k,原峰同位度=pair(before[k],after[k]) if valid[k] else None, **extra,
                分区=regions,现峰点=regions['全窗'].get('现峰点'),同边复核=tests,同边最大增角度=rise,
                最大位移mm=round(float(jump.max()),7),保护点数=int(protected.sum()),保护最大偏差mm=round(protected_shift,8),
                轮廓支持差mm=round(support,8),体量变化mm3=round(dv,8),等效厚度mm=round(h,9),
                新增缺测=int(lost.sum()),三角划分一致=bool(np.array_equal(f,g)),覆盖前后=[old["覆盖"],new["覆盖"]])


def smooth_measurement(p, q, k, window, before, after, valid, crossed, corroborated, comparison):
    """Compact material witnesses. Counts cover the mesh, examples show the largest rises."""
    result = dict(limit_deg=LIMIT, new_exceedances=int(crossed.sum()),
                  new_stable_creases=int(corroborated.sum()))
    ids = np.flatnonzero(crossed | corroborated)
    if len(ids):
        order = np.argsort(-(after[ids]-before[ids]), kind="stable")
        result["witnesses"] = [
            dict(vertex_index=int(i), at_mm=p[i].round(5).tolist(),
                 angles_deg=np.round([before[i], after[i]], 6).tolist(),
                 crossed=bool(crossed[i]), newly_stable=bool(corroborated[i]))
            for i in ids[order[:2]]
        ]
    if window["可比点"]:
        peak, now = window["原峰点"], window["现峰点"]
        result.update(全窗峰度=window["全窗峰度"], peak_indices=[peak, now],
                      peak_at_mm=q[now].round(5).tolist())
        if peak != now:
            result["prior_peak_at_mm"] = p[peak].round(5).tolist()
    if valid[k]:
        result["center_deg"] = np.round([before[k], after[k]], 6).tolist()
    if valid[k] and window["可比点"] and comparison["window"]["samples"]:
        # Safety and effect are separate. A better centre alone says
        # nothing about the rest of the measured patch.
        rms = comparison["window"]["rms_per_mm"]
        result["rms_per_mm"] = rms
        measures = [result["center_deg"], window["全窗峰度"], rms, comparison["window"]["peak_abs_per_mm"]]
        if not any(y < x for x, y in measures):
            result["effect"] = "no_measured_gain"
        elif any(y > x for x, y in measures) or not any(y < x for x, y in measures[1:]):
            result["effect"] = "mixed"
        else:
            result["effect"] = "improved"
    return result


def trials(hit,fixed=None):
    size=hit["跨度半径mm"][0]
    radii=[fixed] if fixed else [round(size*x,5) for x in (1.75,2.5,3.5) if .05<=size*x<=48]
    return [(name,r,a) for r in radii for name,a in (('重塑',1.),('平滑',.75))]


def preview(m, p, f, k, mode, radius, value, opts, base, locked, *, auto=False, smoothing=False):
    """Fit in the unchanged cage and score on the actual base triangulation."""
    from . import surface_brush as brush

    pen = brush.stroke(m, k, mode, radius, value, **opts)
    _, q = brush.apply(m, pen)
    if "face_guard" in opts:
        locked = locked | (brush.guard_weight(p, opts["face_guard"]) == 0)
    row = evaluate(p, p+(q-m["v"]), f, f, k, radius, locked, base=base, repair=auto,
                   outline=opts.get("保持轮廓"), volume=opts.get("保持体量"),
                   limit=opts.get("限移", 1.), smoothing=smoothing, form='form_profile' in pen)
    return pen, row


def check_cage(m, p):
    check(len(m["v"]) == len(p) and np.max(abs(m["v"]-p)) < 1.e-4,
          "回读与原配方点位不符，请确认变换和手动修改")


def rank(m,p,f,k,choices,opts,base,auto):
    from .inspect_surface import restrictions
    check_cage(m, p)
    locked,_=restrictions(p,f,opts["保护球"])
    options=[]
    rejected=[]
    for mode,radius,value in choices:
        try:
            pen,row=preview(m,p,f,k,mode,radius,value,opts,base,locked,auto=auto)
            if not row["通过"]:raise ValueError('、'.join(row["需复核"]))
            score=row['分区']['全窗']['全窗峰度'][1]+row['最大位移mm']*.05+abs(row['等效厚度mm'])
            options.append((score,pen))
        except ValueError as e:
            rejected.append([mode,radius,str(e)])
    options.sort(key=lambda x:x[0])
    return options,rejected
