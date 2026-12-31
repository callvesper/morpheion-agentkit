"""One command for bounded trials. Only the measured, replayable winner gets a new D code."""
import copy
import numpy as np

from morpheion_agentkit.core import check
from region_cli import independent,evaluate
from sculpt_cli import recall,record
from station import read_recipe
from morpheion_agentkit.atelier import component,change
from morpheion_agentkit.loft import build
from morpheion_agentkit import surface_brush as brush
from morpheion_agentkit import recheck
from morpheion_agentkit.inspect_surface import scan,issue,restrictions,condition_key
from morpheion_agentkit.routes import number


def read(path):
    data=read_recipe(path)
    raw=independent(data)
    spec=component(raw)
    check(not spec["厚度"] and "函数面" in spec["形体"],"限单件未加厚独立函数面")
    previous=data.get("雕刻码") if type(data) is dict else None
    if path.startswith('D') and len(path)==21: previous=path
    return raw,previous


def live(raw,quiet):
    p,f,report=evaluate(raw,quiet)
    part=next(iter(report['部件'].values()))
    check(not part["自交对"] and not report["提示"],"回装存在自交或警告 "+str(report["提示"])[:140])
    return p,f,report["进程"]


def layers(raw):
    pens=component(raw)["形体"].get("修形",[])
    return pens if type(pens) is list else [pens]


def compact(row):
    return dict(原峰度=row['原峰同位度'],全窗峰度=row["分区"]["全窗"].get("全窗峰度"),
                邻区新增=row["分区"]["邻区"].get("新增超限"),同边增角度=row["同边最大增角度"],
                移量mm=row["最大位移mm"],保护偏差mm=row["保护最大偏差mm"],轮廓差mm=row['轮廓支持差mm'],等效厚度mm=row['等效厚度mm'],
                需复核=row['需复核'])


def review(raw,trial,pen,quiet,*,state=None,auto=False):
    if state is None:
        p,f,pid=live(raw,quiet)
        base=scan(p,f,fields=True)
    else:p,f,pid,base=state
    q,g,other=live(trial,quiet)
    check(other==pid,"复测进程不一致")
    m=build(component(raw)['形体'])[0]
    k,_=brush.resolve(m,pen)
    protected,_=restrictions(p,f,pen.get("保护球",[]))
    return recheck.evaluate(p,q,f,g,k,pen["半径"],protected,base=base,repair=auto,
                            outline=pen.get('保持轮廓'),volume=pen.get('保持体量'),limit=pen.get('限移',1.))


def command(op,args,verbose,quiet):
    check(args,"请给配方/D码")
    path,*flags=args
    if op=='复核':
        check(flags in ([],['--邻区']),"复核 D码 [--邻区]")
        raw,parent=recall(path)
        check(parent and layers(raw) and "约束笔" in layers(raw)[-1],"复核需要约束笔生成的 D 码")
        prior=recall(parent)[0]
        pen=layers(raw)[-1]
        check(change(prior,None,[("加笔",pen)])==raw,"当前版本不是对上一步直接加笔")
        row=review(prior,raw,pen,quiet,auto=pen.get('层名')=='自动试修')
        return (row if verbose else compact(row)),0 if row["通过"] else 2
    raw,parent=read(path)
    if op=="分层":return history(raw,parent,flags,quiet,verbose)
    auto=op=='试修'
    check(flags,"试修 配方 版本/J号 [--半径 mm] 或 笔刷 配方 方式 点号 半径 幅度")
    if auto: token=flags.pop(0)
    else:
        check(len(flags)>=4,"笔刷 配方 方式 点号 半径 幅度，抓取给三个分量")
        mode=flags.pop(0)
        k=int(flags.pop(0))
        radius=float(flags.pop(0))
        if mode=="抓取":
            check(len(flags)>=3,"抓取需三轴位移")
            value=[float(flags.pop(0)) for _ in range(3)]
        else:value=float(flags.pop(0))
    opts=dict(保护球=[],层名='自动试修' if auto else mode)
    fixed=None
    while flags:
        flag=flags.pop(0)
        if flag in ('--保持体量','--保持轮廓','--对称') and flag[2:] not in opts: opts[flag[2:]]=True
        elif flag=="--限移" and flags and "限移" not in opts:opts["限移"]=float(flags.pop(0))
        elif flag=="--半径" and flags and auto and fixed is None:fixed=number(float(flags.pop(0)),.05,48,"半径")
        elif flag=="--保护球" and len(flags)>=4:opts["保护球"].append([float(flags.pop(0)) for _ in range(4)])
        else:raise ValueError("未知、重复或缺值选项 "+flag)
    m=build(component(raw)["形体"])[0]
    p,f,pid=live(raw,quiet)
    locked,hidden=restrictions(p,f,opts['保护球'])
    base=scan(p,f,fields=True,conditions=condition_key([],None))
    if auto:
        marked=base[0] if not locked.any() and not opts["保护球"] else scan(p,f,protected=locked,conditions=condition_key(opts["保护球"],None))
        if token=="--唯一":
            # Explicit opt-in only. Never silently choose among competing regions.
            from morpheion_agentkit.inspect_surface import brief
            if len(marked["候选"])!=1 or not marked["候选"][0]["两档一致点"]:
                return dict(保留原件=True,原因="需要唯一且两档有一致点的候选",**brief(marked)),2
            hit=marked["候选"][0]
        else:
            hit=issue(marked,token)
        k=hit["点"]
        choices=recheck.trials(hit,fixed)
    else:
        choices=[(mode,radius,value)]
    options,rejected=recheck.rank(m,p,f,k,choices,opts,base,auto)
    info=dict(候选=len(choices),初筛合格=len(options))
    if auto and token=="--唯一":
        info.update(覆盖=marked["覆盖"],拓扑={k:v for k,v in marked["拓扑"].items() if v},峰位mm=hit["位置mm"])
    for _,pen in options:
        try:
            trial=change(raw,None,[("加笔",pen)])
            row=review(raw,trial,pen,quiet,state=(p,f,pid,base),auto=auto)
            if not row["通过"]:raise ValueError('、'.join(row["需复核"]))
        except ValueError as exc:
            rejected.append([pen["约束笔"],pen["半径"],"回装 "+str(exc)])
            continue
        key=record(trial,parent or record(raw))
        return dict(**info,雕刻码=key,笔=pen["约束笔"],半径mm=pen["半径"],**(dict(复核=row,排除=rejected) if verbose else compact(row))),0
    return dict(**info,保留原件=True,排除=rejected if verbose else sorted({a[-1] for a in rejected}) or ["无可用半径"]),2


def history(raw,parent,flags,quiet,verbose):
    edits=layers(raw)
    if not flags:
        data=dict(雕刻码=parent or record(raw),层=[[n,t.get('层名',t.get('约束笔','既有修形')),t.get('定位')] for n,t in enumerate(edits,1)])
        if verbose:data["配方层"]=edits
        return data,0
    action=flags.pop(0)
    if action=='--重放':
        check(not flags and parent,"重放需要 D 码")
        p,f,pid=live(raw,quiet)
        q,g,new=live(recall(parent)[0],quiet)
        check(pid==new and np.array_equal(p,q) and np.array_equal(f,g),"同配方实测重放不一致")
        return dict(雕刻码=parent,层=len(edits),点数=len(q),求值逐点和三角划分一致=True),0
    check(len(flags)==1,"分层 D码 [--撤层 N | --对照 D码 | --迁移 新配方 | --重放]")
    if action=='--对照':
        other,_=read(flags[0])
        p,f,pid=live(other,quiet)
        q,g,new=live(raw,quiet)
        a,b=[component(x)["形体"] for x in (other,raw)]
        check(pid==new and a['函数面']['摘要']==b['函数面']['摘要'] and a.get("立耳")==b.get("立耳") and p.shape==q.shape,"底面或接耳不同，请用迁移复验")
        delta=np.linalg.norm(q-p,axis=1)
        return dict(层前后=[len(layers(other)),len(edits)],变化点=int((delta>1.e-7).sum()),峰值mm=round(float(delta.max()),8),点=int(delta.argmax()),分面相同=bool(np.array_equal(f,g))),0
    if action=='--撤层':
        index=int(flags[0])
        check(1<=index<=len(edits) and all("约束笔" in pen for pen in edits[index-1:]),"只能撤去约束笔并复放后续约束笔")
        trial=copy.deepcopy(raw)
        shape=component(trial)["形体"]
        tail=edits[index:]
        if index>1: shape["修形"]=edits[:index-1]
        else: shape.pop("修形")
        live(trial,quiet)
    elif action=='--迁移':
        check(edits and all("约束笔" in pen and type(pen['定位']) is dict for pen in edits),"换密度仅接受 UV 约束层，点号或未验证层须重定位")
        trial,_=read(flags[0])
        a,b=[component(x)["形体"] for x in (raw,trial)]
        check(not layers(trial) and '立耳' not in a and '立耳' not in b,"需要无笔未接耳的目标底面，接耳须另行定位")
        old,fresh=a['函数面'],b["函数面"]
        check(all(old[k]==fresh[k] for k in ('源摘要','类型','封口','参数')),"来源、材料图或参数有变，拒绝沿用")
        x,y=old.get("采样",[1])[0],fresh.get("采样",[1])[0]
        check(all(i*y==j*x for i,j in zip(old["起始格数"],fresh["起始格数"])),"采样倍率与基础材料格不符")
        # Compare all common material samples, not just the record's declared source hash.
        from morpheion_agentkit.function_mesh import load,grid_ids
        grids=[]
        common=np.gcd(old["格数"],fresh["格数"])
        for spec in (old,fresh):
            mesh=load(spec)[0]
            dx,dy=np.asarray(spec["格数"])//common
            ids=grid_ids(mesh["函数网格"])[::dy,::dx]
            grids.append(mesh["v"][ids])
        check(grids[0].shape==grids[1].shape and np.max(abs(grids[0]-grids[1]))<=1.e-5,"共用材料点已变，拒绝沿用")
        tail=edits
    else: raise ValueError("分层请选 --撤层、--重放、--迁移 或 --对照")
    receipts=[]
    for pen in tail:
        next_raw=change(trial,None,[("加笔",pen)])
        row=review(trial,next_raw,pen,quiet,auto=pen.get('层名')=='自动试修')
        if not row["通过"]:return dict(保留原件=True,未过层=len(layers(next_raw)),**compact(row)),2
        m=build(component(trial)["形体"])[0]
        _,gap=brush.resolve(m,pen)
        receipts.append(dict(层=len(layers(next_raw)),锚偏差mm=round(gap,7),保护点数=row["保护点数"],保护偏差mm=row['保护最大偏差mm'],实测=compact(row) if verbose else row["最大位移mm"]))
        trial=next_raw
    return dict(雕刻码=record(trial,parent or record(raw)),层=len(layers(trial)),重放=receipts),0
