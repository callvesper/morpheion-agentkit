"""Read-only evaluation of one surface in a multipart scene, in world millimetres."""
import numpy as np
from .core import check
from .inspect_surface import compare_poses,restrictions,condition_key,scan,issue,brief,unit

from .live import Frame,array,tree,pair_count,self_hits


def attributed_edges(data):
    # Blender's own sharp attribute and explicit seams are independent. A UV seam
    # on a smooth face is not a licence to discard a geometric warning.
    sharp=data.attributes.get("sharp_edge")
    if sharp is None:return np.empty((0,2),int)
    check(sharp.domain=='EDGE' and sharp.data_type=='BOOLEAN','硬边属性格式异常')
    return array(data.edges,'vertices',2,'i')[array(sharp.data,'value',1,'?').ravel()]


def gap(mesh,bvh,depth,samples=1200):
    """First opposite-facing hit, not a continuous minimum thickness guarantee."""
    p,f=mesh['v'],mesh['f']
    chosen=np.linspace(0,len(f)-1,min(len(f),samples),dtype=int)
    a,b,c=p[f[chosen]].transpose(1,0,2)
    centers=(a+b+c)/3
    normal=unit(np.cross(b-a,c-a))
    values=[]
    miss=wrong=0
    eps=min(.0002,depth*.0002)
    for index,x,n in zip(chosen,centers,normal):
        if n@n<.99:miss+=1;continue
        point,other,face,length=bvh.ray_cast(tuple(x-eps*n),tuple(-n),depth-eps)
        if point is None:miss+=1
        elif face==index or n@other>-.5:wrong+=1
        else:values.append((length+eps,int(index),int(face)))
    out=dict(采样=len(chosen),命中=len(values),无交=miss,朝向不符=wrong,射程mm=depth)
    if values:
        closest=min(values)
        out.update(最小中位最大mm=np.percentile([v[0] for v in values],[0,50,100]).round(6).tolist(),最近面对=list(closest[1:]))
    return out


def nearest(p,bvh):
    best=np.inf
    hit=None
    for k,x in enumerate(p):
        q,_,face,d=bvh.find_nearest(tuple(x),min(best+1.e-4,1.e12))
        if q is not None and d<best:best=d;hit=[k,int(face)]
    check(hit is not None,"未能测得邻件距离")
    return [round(float(best),6),*hit]


def contacts(mesh,other,first=None):
    first=tree(mesh) if first is None else first
    second=tree(other)
    cross=pair_count(first,second)
    return dict(交叉面对=cross,本件点到邻面=nearest(mesh['v'],second),邻件点到本面=nearest(other['v'],first))


def inspect(c,ob,others,settings):
    frame=Frame(c)
    mesh=frame.surface(ob.name)
    p,f=mesh["v"],mesh["f"]
    data=frame.evaluated(ob.name).data
    sharp=attributed_edges(data)
    locked,hidden=restrictions(p,f,settings['保护球'],settings["视向"])
    if settings["护硬边"]:locked[sharp]=True
    options=condition_key(settings['保护球'],settings["视向"])+('/sharp' if settings['护硬边'] else '')
    r,fields=scan(p,f,protected=locked,occluded=hidden,conditions=options,fields=True)
    from hashlib import sha256
    key=sha256(array(data.loops,'vertex_index',1,'i').tobytes())
    key.update(array(data.polygons,'loop_total',1,'i').tobytes())
    out=brief(r,1)
    if settings['查']:out['定位']=issue(r,settings['查'])
    if settings['明细']:
        check(len(r['候选'])<=2000,'候选过多，请按编号定位或改用短回执')
        out['候选']=r['候选']
    bvh=tree(mesh)
    out.update(点数=len(p),显式硬边=len(sharp),自交面对=self_hits(mesh,bvh))
    if settings["层距"]:out["反向层距"]=gap(mesh,bvh,settings["层距"])
    if others:
        out["接触"]={name:contacts(mesh,frame.surface(other.name),bvh) for name,other in others.items()}
    return out,(p,f,key.hexdigest(),{k:fields[k] for k in ("valid","angles","stable")})


def examples(c,source,settings):
    from loft_studio import separate,snapshot
    import bpy
    check(bpy.app.background and c.mode=='OBJECT',"组检使用独立后台")
    check(type(settings) is dict and set(settings)=={'对象','邻件','护硬边','保护球','层距','视向','查','明细'},"组检参数不符")
    name=settings["对象"]
    adjacent=settings["邻件"]
    check(type(adjacent) is list and len(adjacent)<=4 and all(type(x) is str for x in adjacent) and len(set([name]+adjacent))==len(adjacent)+1,"邻件至多四个且不能重复")
    if settings["层距"] is not None:
        from .routes import number
        number(settings["层距"],.01,1000,"层距射程")
    before=snapshot(c)
    reports=[]
    first=None
    check(type(source) is dict and set(source)=={"组检配方"} and type(source["组检配方"]) is list and 1<=len(source["组检配方"])<=8,"给 1–8 份独立配方")
    from loft_payload import restore
    try:
        for index,item in enumerate(source["组检配方"]):
            with separate(c,restore(item),transient=True) as assembly:
                refs=assembly.parts
                target=name or next(iter(refs))
                check(target in refs and all(k in refs for k in adjacent),"可用部件 "+" / ".join(refs))
                check(all(refs[target]!=refs[x] for x in adjacent),"不得把本件当邻件")
                result,latest=inspect(c,refs[target],{k:refs[k] for k in adjacent},settings)
                if first is None:first=latest
                else:result["对首件"]=compare_poses(first,latest)
                reports.append(dict(部件=target,次序=index+1,**result))
    finally:check(snapshot(c)==before,"组检后现场未回位")
    return dict(组检=reports,回位=True)
