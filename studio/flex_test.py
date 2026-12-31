"""Deterministic, scene-independent tests for sections, moving pivots and skin transport."""
from copy import deepcopy
import numpy as np

from morpheion_agentkit.core import check, edge_key, edge_runs
from morpheion_agentkit.forms import section_ring
from morpheion_agentkit.profile_field import segments
from morpheion_agentkit.flex_case import RADII,example,linked,study
from morpheion_agentkit.flex_link import RollingPair,Transfer,axis_rotation,check_path,packet,parse,rigid,swing,unpack
from morpheion_agentkit.flex_motion import Tracker
from morpheion_agentkit.flex_plan import plan
from morpheion_agentkit.flex_slice import rings


def rejected(fn):
    try:fn()
    except ValueError as e:return str(e)
    raise ValueError("缺少计划保护")


def twist_tests():
    from morpheion_agentkit.flex_arc import twist_band
    # Oblique shaft, elliptical rings, translated origin and both signs of roll.
    origin = np.array([17., 4., -9.])
    axes = axis_rotation(2, 41.) @ axis_rotation(1, 32.)
    stop = origin+axes[:,2]*120
    axis = origin.tolist(), stop.tolist()
    v = np.array([[x,y,z] for z in (0,12,60,108,120) for x,y in [(8,0),(0,5),(-8,0),(0,-5)]])
    p = origin + v @ axes.T
    before = p.copy()
    for turn in (-149., 137.5):
        out = twist_band(p, *axis, turn, [.1,.9])
        local = (out-origin) @ axes
        check(np.allclose(local[:,2],v[:,2]) and np.allclose(np.linalg.norm(local[:,:2],axis=1),
              np.linalg.norm(v[:,:2],axis=1)), "扭转改变轴位或截面半径")
        check(np.array_equal(out[:4],p[:4]) and np.allclose(local[8:12],v[8:12]@axis_rotation(2,turn/2).T)
              and np.allclose(local[-4:],v[-4:]@axis_rotation(2,turn).T), "扭转端点或中段不符")
        check(np.allclose(twist_band(out,*axis,-turn,[.1,.9]),p),"反扭未还原")
    check(np.array_equal(p,before),"不应修改输入点")
    rejected(lambda:twist_band(p,axis[0],axis[0],120.))
    rejected(lambda:twist_band(p,*axis,45.,[.5,.5]))
    rejected(lambda:twist_band(p,*axis,float("nan")))
    return dict(斜轴=True,正反转=True,固定端=True,等截面=True,复位=True)


def ring_tests():
    # Two rings share the plane, the near material sheet must come first.
    p=np.array([[x,y,z] for z in (-1.,1.) for x,y in ((-2,-1),(2,-1),(2,1),(-2,1))])
    tri=[]
    for i in range(4):
        j=(i+1)%4
        tri.extend([[i,j,4+i],[j,j+4,4+i]])
    a=np.array(tri)
    pieces=np.r_[p,p+[9.,0.,0.]]
    closed,skipped=rings(pieces,np.r_[a,a+8],np.r_[p[:,2],p[:,2]+12],10.)
    check(not skipped and len(closed)==2 and np.allclose(closed[0][1].mean(0),[9,0])
        and all(abs(k[2]-8.)<1.e-7 for k in closed),"闭环面积或材料归属错误")
    annotated,lost=rings(pieces,np.r_[a,a+8],np.r_[p[:,2],p[:,2]+12],10.,with_edges=True)
    check(not lost and (annotated[0][3]>=8).all() and (annotated[1][3]<8).all()
          and all(np.allclose(row[1],pieces[row[3]].mean(1)[:,:2])for row in annotated),
          "闭环与原始切边归属错位")
    broken,n=rings(p,a[:-1],p[:,2],0.)
    check(not broken and n==1,"断口不应补成凸包")
    # Keep face order for raw segments, material order for rings, and count a branch once.
    raw = segments(p, a, p[:, 2])
    check(raw.shape == (8, 2, 3) and np.array_equal(raw[0, :, :2], [[0, -1], [-2, -1]]), "切边方向改变")
    _, ring, _ = section_ring(p, a, 0., [0., 0.])
    check(np.array_equal(ring, closed[0][1] - [9., 0.]), "截面起点或绕序改变")
    branch, lost = rings(p, np.vstack([a, a[0]]), p[:, 2], 0.)
    check(not branch and lost == 1, "分叉应整组跳过")
    lo, hi = np.array([[70000, 70001, 0], [70001, 70000, 1]], dtype=np.int32)
    keys = edge_key(lo, hi, 100000)
    order, first, count = edge_runs(keys, stable=True)
    check(keys[0] == 7000070001 and order.tolist() == [2, 0, 1]
          and first.tolist() == [0, 1] and count.tolist() == [1, 2], "大网格边号或稳定顺序异常")
    return dict(闭环数=len(closed),开口数=n,已知面积mm2=closed[0][2])


def mobile_tests():
    guides=[[0.,0.,0.,0.,0.],[45.,1.1,-3.2,1.45,.18],[112.,2.3,-1.,3.67,.25]]
    z=axis_rotation(2,26.)@axis_rotation(1,-32.)
    vec=lambda a:(z@np.asarray(a)).tolist()
    earlier=vec([0.,0.,36.]);joint=[0.,0.,0.];tip=vec([0.,0.,-45.])
    pair=RollingPair(earlier,joint,tip,tip,vec([0.,1.,0.]),guides)
    start=[23.,-7.,151.]
    rot=axis_rotation(0,-46.)@axis_rotation(1,72.)
    pos=lambda m,p:m[:3,:3]@p+m[:3,3]
    peak=0.
    track=dict(名称="独立量测",链=[dict(名称="弯曲",近端骨="a",远端骨="b",中心mm=joint,骨向=tip,弯向=vec([0.,1.,0.]))])
    sensor=Tracker(track,24.)
    for i,k in enumerate((19.,42.,58.,74.,112.)):
        h,b=pair.forward(start,rot,k)
        target=pos(b,tip)
        joint1,joint2,actual=pair.reach(start,rot,target.tolist())
        error=np.linalg.norm(pos(joint2,tip)-target)
        peak=max(peak,error)
        check(error<1.e-5 and abs(actual-k)<1.e-4,"移动轴双段反解超差")
        check(abs(np.linalg.norm(pos(joint1,joint)-start)-36.)<1.e-5 and
              abs(np.linalg.norm(pos(joint2,tip)-pos(joint2,joint))-45.)<1.e-5,"分段长度变化")
        data=sensor.record(i+.5,{"a":h,"b":b})["弯曲"]
        check(abs(data["屈伸度"]-k)<1.e-5,"斜面屈伸读取错误")
    check(abs(data["轴旋度"]+1.)<1.e-6 and abs(data["外弧滑移mm"]-3.67)<1.e-6
          and abs(data["横滑mm"]-.25)<1.e-6,"滑移坐标读反")
    blocked=[rejected(lambda:pair.reach(start,rot,[3000.,0.,0.])),rejected(lambda:swing(np.array(tip),-np.array(tip)))]
    return dict(末端误差mm=peak,量测=sensor.result(False)["汇总"],拦截=blocked)


def skin_tests():
    weights=np.array([[.42,.58],[.84,.16],[.0,1.]])
    T=Transfer(["a","b"],weights,["b"],np.array([],dtype=int))
    original=np.array([[1.,7.,17.],[4.,6.,8.],[7.,9.,22.]])
    def action(angle):
        r=axis_rotation(0,angle)
        return {"a":np.eye(4),"b":rigid(r,np.zeros(3),np.array([0.,1.,0.]))}
    def direct(x):
        q=T.blend(x)
        return np.einsum("ijk,ik->ij",q[:,:,:3],original)+q[:,:,3]
    m=action(87.)
    destination=action(64.)
    target=action(98.)
    drive,out=T.pair(direct(m),m,destination,target)
    eps=max(abs(out-direct(target)).max(),abs(drive-direct(destination)).max())
    check(eps<1.e-9,"线性蒙皮回代超差")
    broken=Transfer(["a","b"],np.array([[.5,.5]]),["b"],np.array([],dtype=int))
    msg=rejected(lambda:broken.pair(original[:1],action(180.),destination,target))
    return dict(分流峰差mm=float(eps),拒绝奇异=msg)


def data_tests():
    limits=[dict(近端骨="a",远端骨="b",中心mm=[0.,0.,0.],限移mm=2.)]
    d=np.eye(4);d[1,3]=1.
    raw=packet([1.,1.5,2.],{"a":[np.eye(4)]*3,"b":[np.eye(4),d,np.eye(4)]},
               split="a",limits=limits)
    check(raw==parse(raw),"运动轨序列化不稳定")
    rest={k:np.array([[0.,0.,0.],[0.,1.,0.]]) for k in ("a","b")}
    limits0=check_path(raw["时刻"],unpack(raw),rest,raw)
    check(limits0["连接峰差mm"]==1. and limits0["单帧峰位移mm"]==2.,"半帧速度或连接量错误")
    errors=[]
    for key,x in [("时刻",[1.,1.25,2.]),("时刻",[1.,1.5,3.]),("接管骨",["b","b"]),("分流骨","b"),
                  ("额外",False),("来源",True)]:
        bad=dict(raw,**{key:x})
        errors.append(rejected(lambda:parse(bad)))
    for k in (np.nan,-1.,.5):
        bad=deepcopy(raw);bad["变换"]["b"][1][0]=k
        errors.append(rejected(lambda:parse(bad)))
    errors.append(rejected(lambda:check_path(raw["时刻"],unpack(raw),rest,dict(raw,步距mm=1.9))))
    meta=deepcopy(raw);meta["连接"][0]["限移mm"]=.7
    errors.append(rejected(lambda:check_path(meta["时刻"],unpack(meta),rest,meta)))
    return errors


def area_tests():
    from morpheion_agentkit.bend_probe import Window

    p = np.array([[0., 0., 0.], [2., 0., 0.], [0., 2., 0.], [2., 2., 0.]])
    watch = Window(p, np.array([[0, 1, 2], [2, 1, 3]]))
    q = p.copy()
    q[3, 1] = 0.125
    a = watch.area_floor(p, 1)
    b = watch.area_floor(q, 1.5, a)
    c = watch.area_floor(p, 2, b)
    check(c == dict(最小面积比=0.0625, 时刻=1.5, 三角点=[2,1,3], 采样数=3)
          and a["采样数"] == 1 and b["采样数"] == 2, "中间局部压缩或点号丢失")
    q[3, 1] = 0
    check(watch.area_floor(q, 1.5)["最小面积比"] == 0, "完全退化未记零")
    rejected(lambda: watch.area_floor(p[:-1], 1))
    rejected(lambda: watch.area_floor(p, np.nan))
    return c


def offset_tests():
    from morpheion_agentkit.bend_case import Case, turn
    from morpheion_agentkit.flex_arc import Arc, axis_offsets, settings

    patch = example("斜指节")
    v = Case(patch["试片"])
    spec = patch["配方"]["关节"][0]
    data = [[-12., 0., 0.], [0., 0.4, -0.3], [19., 0., 0.]]
    check(np.allclose(axis_offsets(data, [-20., 0., 19., 24.]), [[0,0],[.4,-.3],[0,0],[0,0]]),
          "平移表保护端点失效")
    orig = Arc(v.p, v.f, spec)
    new = Arc(v.p, v.f, dict(spec, 轴线偏移mm=data))
    check(np.array_equal(orig.shift(orig.neutral()), new.shift(new.neutral())), "轴线偏移改变静态")
    flex = new.pose({"近端": np.eye(4), "远端": turn(v.center, v.axis, spec["弯角"])})
    delta = new.shift(flex) - orig.shift(flex)
    check(np.isclose(flex.gain, 1.) and np.allclose(np.linalg.norm(delta, axis=1),
          np.linalg.norm(new.offsets, axis=1)*new.weight), "偏移幅度与强度不符")
    ring = np.isclose(new.s, new.s[np.argmin(abs(new.s))]) & (new.weight > .9999)
    check(ring.sum() >= 4 and np.ptp(delta[ring], axis=0).max() < 1.e-6
          and np.linalg.norm(delta[ring][0]) > .4, "同站截面发生剪切")
    for rows in (data[:2], data[::-1], [data[0],data[0],data[2]],
                 [[-100.,0.,0.],*data], [*data[:2],[1.,.2,0.]], [data[0],[0.,8.,0.],data[2]]):
        rejected(lambda: settings(dict(spec,轴线偏移mm=rows)))
    return dict(同站点数=int(ring.sum()), 同站剪切mm=float(np.ptp(delta[ring],axis=0).max()))


def run():
    records={}
    for case in RADII:
        raw=example(case)
        for custom in (False,True):
            form=linked(raw) if custom else raw
            spec=plan(form["配方"])
            check(plan(spec)==spec,"关节弧重复读取不同")
            out=study(form)
            count=len(spec["运动轨"]["时刻"]) if custom else out["帧数"]
            check(all(v["局部压缩"]["采样数"]==count for v in out["分项"].values()),"漏查帧间压缩")
            check(out["首尾一致"] and out["保护峰差mm"]==0. and out["作用点数"]>0
                  and all(v["缺测"]==0 for v in out["分项"].values()),"试片保护或截面丢失")
            records[case+("联动" if custom else "")]=out["逐帧量测"]
    return dict(轴线偏移=offset_tests(),局部压缩=area_tests(),分布扭转=twist_tests(),截面=ring_tests(),运动=mobile_tests(),蒙皮=skin_tests(),试片=records,拦截=data_tests())
