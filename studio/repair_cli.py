"""One command for bounded trials. Only the measured, replayable winner gets a new D code."""
import copy
import numpy as np

from morpheion_core.core import check
from region_cli import evaluate
from sculpt_cli import current, depths, recall, record
from model_input import read_sculpt
from morpheion_core.atelier import component,change
from morpheion_core.loft import build
from morpheion_core import surface_brush as brush
from morpheion_core import recheck
from morpheion_core.inspect_surface import scan,issue,restrictions,condition_key
from morpheion_core.routes import number


def read(path):
    raw, key, _ = read_sculpt(path)
    spec = component(raw)
    check(not spec["厚度"] and "函数面" in spec["形体"], "限单件未加厚独立函数面")
    return raw, key


def live(raw,quiet):
    p,f,report=evaluate(raw,quiet)
    part=next(iter(report['部件'].values()))
    check(not part["自交对"] and not report["提示"],"回装存在自交或警告 "+str(report["提示"])[:140])
    return p,f,report["进程"]


def layers(raw):
    pens=component(raw)["形体"].get("修形",[])
    return pens if type(pens) is list else [pens]


def face_details(row):
    return {key: row[key] for key in ("inspection_style", "style_readings", "guarded_vertices", "material_form") if key in row}


def compact(row):
    return dict(**face_details(row), curvature_comparison=row["curvature_comparison"],原峰度=row['原峰同位度'],全窗峰度=row["分区"]["全窗"].get("全窗峰度"),
                邻区新增=row["分区"]["邻区"].get("新增超限"),同边增角度=row["同边最大增角度"],
                移量mm=row["最大位移mm"],保护偏差mm=row["保护最大偏差mm"],轮廓差mm=row['轮廓支持差mm'],等效厚度mm=row['等效厚度mm'],
                需复核=row['需复核'])


def check_sculpt_locks(raw, mesh, p, f, q, g):
    """A local brush cannot invalidate an earlier explicit depth lock or protected disc."""
    from morpheion_core.sculpt import anchor, locked_weight

    prior = current(raw)
    if not prior:
        return
    if prior.get("目标深度"):
        actual = depths(q, g, prior, mesh)
        for name, target in prior["目标深度"].items():
            check(np.max(abs(np.subtract(actual[name], target))) <= .001, "笔刷影响锁定落点 " + name)
    if "护片" in prior:
        anchors = {(layer["名称"], bool(i)): anchor(layer, i) for layer in prior["雕刻"]
                   for i in range(1 + layer.get("镜像", False))}
        locked = locked_weight(p, f, anchors, prior["护片"]["半径"]) == 0
        check(np.max(np.linalg.norm(q[locked] - p[locked], axis=1), initial=0) <= 5.e-5, "笔刷移动了护片")


def review(raw,trial,pen,quiet,*,state=None,auto=False,inspect_name=None,mesh=None,style=None,smoothing=False):
    if state is None:
        p,f,pid=live(raw,quiet)
        base=scan(p,f,fields=True)
    else:p,f,pid,base=state
    q,g,other=live(trial,quiet)
    check(other==pid,"复测进程不一致")
    m = mesh if mesh is not None else build(component(raw)["形体"])[0]
    k,_=brush.resolve(m,pen)
    check_sculpt_locks(raw, m, p, f, q, g)
    protected,_=restrictions(p,f,pen.get("保护球",[]))
    if "face_guard" in pen:
        # Check both the stored and the current guards. On replay a prior edit
        # may have shifted the lip line, even when the stroke centre still fits.
        _, updated = face_focus(current(raw), pen["face_region"])
        protected |= brush.guard_weight(p, pen["face_guard"]) == 0
        protected |= brush.guard_weight(p, updated) == 0
    row = recheck.evaluate(p,q,f,g,k,pen["半径"],protected,base=base,repair=auto,
                            outline=pen.get('保持轮廓'),volume=pen.get('保持体量'),limit=pen.get('限移',1.),
                            smoothing=smoothing,form='form_profile' in pen)

    if "face_guard" in pen:
        row["guarded_vertices"] = int(protected.sum())
    if pen.get("层名") == "局部去褶":
        center, window = row["原峰同位度"], row["分区"]["全窗"].get("全窗峰度")
        if not center or center[1] >= center[0] or not window or window[1] > window[0] + 1.e-4:
            row["通过"] = False
            row["需复核"].append("去褶后原峰未降或全窗峰增大")
    if inspect_name:
        from shape_check import diagnose, gauges, inspect_features, style_report
        shape = component(trial)["形体"]
        checks = gauges(inspect_name, style=style)
        if inspect_name == "头面":
            from portrait_gauge import chin_transition
            row.update(chin_transition(q, g, shape))
        if inspect_name in ("头面", "耳廓"):
            lines, extra = inspect_features(shape, checks, q, g, m, inspect_name)
            row.update(extra)
        else:
            lines = diagnose(q, g, checks, shape)
        row.update(style_report(lines, style))
        row["形检"] = len(lines)
        row["未过"] = [name for name, result in lines.items() if not result["通过"]]
        if row["未过"]:
            row["通过"] = False
            row["需复核"].append("形检未过 " + "、".join(row["未过"]))
    return row


def smooth_steps(passes, strength):
    """Prefer the requested stroke. Keep its radius, placement and locks at every step."""
    while passes > 1:
        yield passes, strength
        passes //= 2
    for factor in (1., .5, .25):
        if strength * factor >= .001:
            yield 1, strength * factor


def smooth_options(mesh, p, f, k, radius, strength, opts, base, locked, info, rejected):
    """Lazy trials: never evaluate a weaker alternative after a validated stroke."""
    recheck.check_cage(mesh, p)
    settings = opts.copy()
    requested = settings.pop("smooth_passes", 1)
    attempts = []
    info.update(候选=0, 初筛合格=0, requested_passes=requested, requested_strength=strength,
                smooth_attempts=attempts, smooth_status="rejected")
    for passes, power in smooth_steps(requested, strength):
        attempt = dict(passes=passes, strength=power, phase="screen")
        attempts.append(attempt)
        info["候选"] += 1
        # Absence of the field is the canonical one-pass stroke. Always
        # bind to the original mesh, never stack attempts on a rejected one.
        params = dict(settings, smooth_passes=passes) if passes > 1 else settings
        try:
            pen, row = recheck.preview(mesh, p, f, k, "平滑", radius, power, params, base, locked, smoothing=True)
        except ValueError as exc:
            attempt["reasons"] = [str(exc)]
        else:
            attempt.update(row["smooth_measurement"], measured="screen")
            attempt.pop("effect", None)  # Only the accepted live surface can claim a gain.
            if row["通过"]:
                info["初筛合格"] += 1
                attempt["phase"] = "validate"
                yield attempt, pen
                continue
            attempt["reasons"] = row["需复核"]
        rejected.append(["平滑", radius, "、".join(attempt["reasons"])])


def command(op,args,verbose,quiet, *, face=False, peak=False, inspect_name=None, style=None):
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
        result = row if verbose else compact(row)
        if 'form_profile' in pen:
            result.update(form_profile=pen['form_profile'], review_required=True)
        return result,0 if row["通过"] else 2
    raw,parent=read(path)
    if op=="分层":return history(raw,parent,flags,quiet,verbose)
    auto=op=='试修'
    check(flags,"试修 配方 版本/J号 [--半径 mm] 或 笔刷 配方 方式 点号 半径 幅度")
    if auto: token=flags.pop(0)
    else:
        check(len(flags)>=4,"笔刷 配方 方式 点号 半径 幅度，抓取给三个分量")
        mode=flags.pop(0)
        location = flags.pop(0)
        if not face:
            k = int(location)
        else:
            pen = current(raw)
            check(pen and {"立耳", "disabled_ears"}.intersection(component(raw)["形体"]), "区域修形需要 sculpt head 的 D_ID")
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
        elif flag == '--塑形' and 'form_profile' not in opts:
            from morpheion_core.brush_form import PROFILE, MODES
            check(not auto and not face and mode in MODES, '--form 仅用于 brush push/grab/inflate/shrink')
            opts['form_profile'] = PROFILE
        elif flag=="--限移" and flags and "限移" not in opts:opts["限移"]=float(flags.pop(0))
        elif flag == "--轮次":
            check(not auto and mode == "平滑" and "smooth_passes" not in opts and flags
                  and flags[0].isascii() and flags[0].isdigit() and len(flags[0]) <= 2 and 1 <= int(flags[0]) <= 24,
                  "--passes 仅用于平滑，需为 1–24 的整数")
            opts["smooth_passes"] = int(flags.pop(0))
        elif flag=="--半径" and flags and auto and fixed is None:fixed=number(float(flags.pop(0)),.05,48,"半径")
        elif flag=="--保护球" and len(flags)>=4:opts["保护球"].append([float(flags.pop(0)) for _ in range(4)])
        else:raise ValueError("未知、重复或缺值选项 "+flag)
    if opts.get("smooth_passes") == 1:
        del opts["smooth_passes"]  # Preserve the original single-pass recipe and address.
    m=build(component(raw)["形体"])[0]
    p,f,pid=live(raw,quiet)
    locked,hidden=restrictions(p,f,opts['保护球'])
    base=scan(p,f,fields=True,conditions=condition_key([],None))
    if auto:
        marked=base[0] if not locked.any() and not opts["保护球"] else scan(p,f,protected=locked,conditions=condition_key(opts["保护球"],None))
        if token=="--唯一":
            # Explicit opt-in only. Never silently choose among competing regions.
            from morpheion_core.inspect_surface import brief
            if len(marked["候选"])!=1 or not marked["候选"][0]["两档一致点"]:
                return dict(保留原件=True,原因="需要唯一且两档有一致点的候选",**brief(marked)),2
            hit=marked["候选"][0]
        else:
            hit=issue(marked,token)
        k=hit["点"]
        choices=recheck.trials(hit,fixed)
    elif face:
        try:
            if location in MOUTH_REGIONS:
                _, segments = face_focus(pen, location)
                opts.update(face_region=location, face_guard=segments)
            k = select_face(p, f, base[1], pen, location, radius, locked, peak)
        except ValueError as exc:
            return dict(保留原件=True, 原因=str(exc), resume_sculpt_id=parent), 2
        choices = [(mode, radius, value)]
        if peak:
            opts["层名"] = "局部去褶"
            choices += [(mode, radius, value * t) for t in (.5, .25) if value * t >= .001]
    else:
        choices=[(mode,radius,value)]
    smoothing = face and not peak and mode == "平滑"
    if smoothing:
        info, rejected = {}, []
        options = smooth_options(m, p, f, k, radius, value, opts, base, locked, info, rejected)
    else:
        options,rejected=recheck.rank(m,p,f,k,choices,opts,base,auto)
        info=dict(候选=len(choices),初筛合格=len(options))
        if 'form_profile' in opts:
            info.update(form_profile=opts['form_profile'], review_required=True)
        if "smooth_passes" in opts:
            info.update(smooth_passes=opts["smooth_passes"])
    if face:
        info.update(face_region=location, vertex_index=k, center_mm=p[k].round(6).tolist())
    if auto and token=="--唯一":
        info.update(覆盖=marked["覆盖"],拓扑={k:v for k,v in marked["拓扑"].items() if v},峰位mm=hit["位置mm"])
    last_check = {}
    for attempt, pen in options:
        try:
            trial=change(raw,None,[("加笔",pen)])
            row=review(raw,trial,pen,quiet,state=(p,f,pid,base),auto=auto,inspect_name=inspect_name,
                       mesh=m,style=style,smoothing=smoothing)
            if smoothing:
                attempt.clear()  # Drop any preview-only witnesses before reporting the live result.
                attempt.update(passes=pen.get("smooth_passes", 1), strength=pen["幅度"], phase="validate",
                               measured="validate", reasons=row["需复核"], **row["smooth_measurement"])
            if inspect_name:
                info.update(形检=row["形检"], 未过=row["未过"])
                last_check = face_details(row)
                if verbose:
                    info.update(last_check)
                if "chin_transition" in row:
                    info["chin_transition"] = row["chin_transition"]
            if not row["通过"]:raise ValueError('、'.join(row["需复核"]))
        except ValueError as exc:
            if smoothing:
                attempt.pop("effect", None)
                attempt.setdefault("reasons", [str(exc)])
            rejected.append([pen["约束笔"],pen["半径"],"回装 "+str(exc)])
            continue
        if smoothing:
            info.update(smooth_status="requested" if info["候选"] == 1 else "reduced",
                        smooth_passes=attempt["passes"], applied_passes=attempt["passes"],
                        smooth_effect=attempt["effect"])
        prior = parent or record(raw)
        key=record(trial,prior)
        info.update(上一步=prior, 回装=True)
        if face:
            info["applied_strength"] = pen["幅度"]
        return dict(**info,雕刻码=key,笔=pen["约束笔"],半径mm=pen["半径"],**(dict(复核=row,排除=rejected) if verbose else compact(row))),0
    info.update(last_check)
    if not auto and not face and mode in ('推拉','抓取','膨胀','收缩'):
        if 'form_profile' not in opts:
            info['form_hint'] = '若目的是主动增加起伏而非修复，请核对笔心及半径后显式用 --form；保留原件和保护项'
        else:
            info['form_hint'] = '先查保护点、轮廓和同边增角；改用更平缓的幅度或更宽的作用区，不叠笔绕过保护'
    return dict(**info,保留原件=True,resume_sculpt_id=parent,排除=rejected if verbose else sorted({a[-1] for a in rejected}) or ["无可用半径"]),2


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
        from morpheion_core.function_mesh import load,grid_ids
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
    try:
        trial, receipts = replay_tail(trial, tail, quiet, verbose)
    except ReplayFailure as exc:
        return exc.rejection(parent), 2
    return dict(雕刻码=record(trial,parent or record(raw)),层=len(layers(trial)),重放=receipts),0


class ReplayFailure(ValueError):
    def __init__(self, index, reason, row):
        super().__init__(f"第 {index} 层重放失败，{reason}。保留原件，请撤回该笔后重新定位")
        self.index, self.row = index, row

    def rejection(self, parent):
        metrics = compact(self.row) if self.row is not None else {}
        return dict(保留原件=True, 未过层=self.index, 提示=[str(self)], resume_sculpt_id=parent, **metrics)


def replay_tail(trial, tail, quiet, verbose, *, original=None):
    """Re-evaluate every stroke on its new predecessor, preserving index/UV witnesses and locks."""
    receipts = []
    if original is not None and any(pen.get("保护球") for pen in tail):
        before = build(component(original)["形体"])[0]
    for pen in tail:
        index = len(layers(trial)) + 1
        row = None
        try:
            mesh = build(component(trial)["形体"])[0]
            _, gap = brush.resolve(mesh, pen)
            if original is not None and pen.get("保护球"):
                locked, _ = restrictions(before["v"], before["f"], pen["保护球"])
                check(mesh["v"].shape == before["v"].shape and
                      np.max(abs(mesh["v"][locked] - before["v"][locked]), initial=0) <= 5e-5,
                      "编辑移动了后续保护球内的材料点")
            next_raw = change(trial, None, [("加笔", pen)])
            row = review(trial, next_raw, pen, quiet, auto=pen.get("层名") == "自动试修", mesh=mesh)
            check(row["通过"], "、".join(row["需复核"]))
        except ValueError as exc:
            raise ReplayFailure(index, exc, row) from exc
        receipts.append(dict(层=index, 锚偏差mm=round(gap, 7), 保护点数=row["保护点数"],
                             保护偏差mm=row["保护最大偏差mm"], 实测=compact(row) if verbose else row["最大位移mm"]))
        trial = next_raw
    return trial, receipts


MOUTH_REGIONS = ("below-lip", "mouth-corner+x", "mouth-corner-x", "lower-cheek+x", "lower-cheek-x")
FACE_REGIONS = ("cheek+x", "cheek-x", "brow-center", "forehead", "chin", *MOUTH_REGIONS)


def face_focus(pen, region):
    """Measure in the edited portrait's coordinate frame. Return a site and XZ keep-out capsules."""
    from morpheion_core.sculpt import anchor

    check(pen and region in MOUTH_REGIONS, "口周定位需要头面雕刻层及有效区域")
    layers = {item["名称"]: item for item in pen["雕刻"]}
    required = {"颧颊", "眼窝", "鼻尖", "鼻翼", "上唇", "下唇", "唇缝"}
    check(required <= layers.keys() and all(layers[key]["视向"] == "-Y" for key in required),
          "口周定位需要正面头部的眼、鼻、颧颊与唇层")
    guard = []
    for name in ("唇缝", "上唇"):
        line = layers[name]["笔"][0].get("线")
        check(line and len(line) >= 2, "口周定位需要连续的" + name + "曲线")
        guard.extend([*a[:2], *b[:2], 2.4] for a, b in zip(line, line[1:]))
    x, z = anchor(layers["下唇"], False)[1:]
    seam = layers["唇缝"]["笔"][0]["线"]
    lo, hi = seam[0][0], seam[-1][0]
    check(lo < x < hi and hi-lo > 10, "口周定位需要左右分明的唇缝")
    # Maintain the lower lip roll as well as the visible lip seam. Taper
    # outside each capsule to avoid forming a sharp border beside a held lip.
    guard.append([x + .42*(lo-x), z, x + .42*(hi-x), z, 2.1])
    for name, limit in (("眼窝", 16.), ("鼻翼", 5.), ("鼻尖", 7.)):
        layer = layers[name]
        for mirror in range(1 + layer.get("镜像", False)):
            a, b = anchor(layer, mirror)[1:]
            guard.append([a, b, a, b, limit])
    if region == "below-lip":
        return (x, z-5.), guard
    mirror = region.endswith("-x")
    cx, cz = seam[0 if mirror else -1][:2]
    if region.startswith("mouth-corner"):
        return (cx + (-5.5 if mirror else 5.5), cz-2.), guard
    check(layers["颧颊"].get("镜像"), "下颊定位需要双侧颧颊")
    qx, qz = anchor(layers["颧颊"], mirror)[1:]
    return (.85*qx + .15*cx, .25*qz + .75*cz), guard


def face_command(src, flags, verbose, quiet, *, style=None):
    """A named region selects a material vertex. Editing still uses the constrained Blender brush."""
    modes = {"--区域平滑": "平滑", "--区域重塑": "重塑", "--局部去褶": "平滑"}
    index = next(i for i, flag in enumerate(flags) if flag in modes)
    flags = flags[index:] + flags[:index]
    check(len(flags) >= 4 and flags[0] in modes,
          "sculpt D_ID --smooth/--soften-crease/--reshape 区域 半径mm 强度，区域可选 " + ", ".join(FACE_REGIONS))
    action, region, radius, strength, *options = flags
    check(region in FACE_REGIONS, "面部区域可选 " + ", ".join(FACE_REGIONS))
    number(float(radius), 2, 12, "面部半径 mm")
    number(float(strength), .001, 1, "面部强度")
    inspect_name = None
    if "--形检" in options:
        i = options.index("--形检")
        check(i + 1 < len(options), "--inspect 缺少形检名称")
        inspect_name = options[i+1]
        del options[i:i+2]
    check(style is None or inspect_name == "头面", "--style 只能配合 --inspect head 使用")
    if "--回装" in options:
        options.remove("--回装")  # This path always evaluates before and after.
    if "--限移" not in options:
        options.extend(["--限移", "0.35"])
    return command("笔刷", [src, modes[action], region, radius, strength, *options],
                   verbose, quiet, face=True, peak=action == "--局部去褶", inspect_name=inspect_name, style=style)


def select_face(p, f, fields, pen, region, radius, locked, peak):
    from morpheion_core.projection import visible
    from morpheion_core.sculpt import anchor

    layers_by_name = {item["名称"]: item for item in pen["雕刻"]}
    check({"颧颊", "眉弓", "下巴", "眼窝", "唇缝"} <= layers_by_name.keys(), "需要完整头面层")
    cheek = layers_by_name["颧颊"]
    brow = anchor(layers_by_name["眉弓"], False)[2]
    sites = {"cheek+x": anchor(cheek, False)[1:], "cheek-x": anchor(cheek, True)[1:],
             "brow-center": (0, brow-8), "forehead": (0, brow+18), "chin": anchor(layers_by_name["下巴"], False)[1:]}
    check(region in FACE_REGIONS, "面部区域无效")
    if region in MOUTH_REGIONS:
        sites[region], guard = face_focus(pen, region)
        locked = locked | (brush.guard_weight(p, guard) == 0)
    front = p[:, [0, 2, 1]] * [1, 1, -1]
    dist = np.linalg.norm(front[:, :2] - sites[region], axis=1)
    # Never move to a different region when the requested spot is protected or hidden.
    ids = np.flatnonzero((dist <= (min(8., radius) if peak else 2.5)) & (front[:, 2] > 35))
    ids = ids[visible(front, f, ids)]
    check(len(ids), "选区缺少可见面，请核对头坯或加密")
    if peak:
        ids = ids[fields["stable"][ids] & ~locked[ids]]
        check(len(ids), "选区没有未受保护的双尺度一致折痕，保留原件")
        return int(ids[np.argmax(abs(fields["angles"][ids]).min(axis=1))])
    index = int(ids[dist[ids].argmin()])
    check(not locked[index] and fields["valid"][index], "面部落点受保护或采样不足")
    return index
