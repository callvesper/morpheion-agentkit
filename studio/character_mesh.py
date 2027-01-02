"""Assemble a native cage while keeping each moving vertex attached to its material."""
import numpy as np

from morpheion_core.core import check
from morpheion_core.head_profile import blank_lift

SKIN = (.99,.843,.766)


def anchors(values, params):
    def raised(h):
        return round(float(h+blank_lift(h,params)),4)
    return raised(150),max(raised(93.5),round(values["chin_z"]+25,4)),raised(116)


def _complete(part):
    """New remote loops have zero displacement on pre-existing keys."""
    v = np.asarray(part["v"],float)
    part["v"] = v
    for key,p in part.setdefault("shapes",{}).items():
        n = len(p)
        check(n<=len(v), "表情顶点超过基础点数 "+key)
        part["shapes"][key] = np.vstack((p,v[n:])) if n<len(v) else np.asarray(p,float)


def _compact(part, loops=()):
    """Compact only after all operations. Preserve face boundaries and shape correspondence."""
    f = part["f"]
    v = part["v"]
    check(f and v.ndim==2 and v.shape[1]==3 and np.isfinite(v).all(), "角色网格为空或无效")
    sizes = np.fromiter((len(a) for a in f),np.int32)
    check(sizes.min()>=3 and sizes.max()<=4, "角色部件需要三角形或四边形")
    flat = np.fromiter((i for a in f for i in a),np.int64)
    check(flat.min()>=0 and flat.max()<len(v),"角色面索引越界")
    ids,back = np.unique(flat,return_inverse=True)
    if loops:
        # Internal material map for verifying a protected native contour.
        part['_source_ids'] = ids
    for entry in loops:
        row = np.asarray(entry["seam_ids"],dtype=int)
        mapped = np.searchsorted(ids,row)
        check(np.all(mapped<len(ids)) and np.array_equal(ids[mapped],row),"形态键测量环缺点")
        entry["seam_ids"] = mapped.tolist()
    palette = list(part.get("colors",[part.get("color",SKIN)]))
    materials = list(part.get("materials",[0]*len(f)))
    manual = part.get("face_colors",{})
    if manual:
        colors = {tuple(c):n for n,c in enumerate(palette)}
        for j,face in enumerate(f):
            c = manual.get(tuple(sorted(face)))
            if c is not None:
                t = tuple(c)
                if t not in colors:
                    colors[t] = len(palette)
                    palette.append(t)
                materials[j] = colors[t]
    check(len(materials)==len(f) and min(materials)>=0 and max(materials)<len(palette),"面材质索引错误")
    part.update(colors=palette, materials=materials, v=v[ids])
    part.pop("face_colors",None)
    if len(ids)!=len(v):
        offset = sizes.cumsum()
        values = back.tolist()
        part["f"] = [values[j-n:j] for j,n in zip(offset,sizes)]
    for key,q in part["shapes"].items():
        check(q.shape==v.shape and np.isfinite(q).all(),"表情点序无效 "+key)
        part["shapes"][key] = q[ids]
    return int(len(v)-len(ids))


def _join(parts, grid, head, body, front, profile):
    """Attach the body to a material row on the neck, without spatial welding."""
    import character_body
    skin = parts[0]
    v = skin["v"]
    u,n = grid
    # Early rows of the native chart are below the ear operations on both bases.
    target_z = head["chin_z"] - (head["crown_z"]-head["chin_z"])*.18
    candidates = range(round(n*.08),round(n*.15))
    j = min(candidates,key=lambda k:abs(np.mean(v[k*u:(k+1)*u,2])-target_z))
    first = j*u
    seam = np.arange(first,first+u)
    # Drop only the rows below the seam, including the pole's incident faces.
    skin["f"] = [f for f in skin["f"] if min(f)>=first]
    ring = v[seam]
    factor = body["head_height_mm"]/(head["crown_z"]-head["chin_z"])
    # Ease the small non-planarity of the cut across several native neck rows.
    correction = target_z-ring[:,2]
    layers = max(3,round(n*.041))
    for i in range(layers):
        t = i/layers
        v[seam+i*u,2] += correction*(1-3*t*t+2*t*t*t)
    origin = np.array([float(np.mean(ring[:,0])),float(np.mean(ring[:,1])),head["crown_z"]])
    shift = np.array([0.,0.,body["height_mm"]])
    for part in parts:
        p = part["v"]
        for key,q in part["shapes"].items():
            if part is skin:
                q[seam[0]:seam[0]+layers*u] = p[seam[0]:seam[0]+layers*u]
            part["shapes"][key] = (q-origin)*factor+shift
        part["v"] = (p-origin)*factor+shift
    ring = skin["v"][seam].copy()
    items,_ = character_body.build(body,dict(z_mm=float(ring[0,2]),center_y_mm=float(np.mean(ring[:,1])),
        width_mm=float(np.ptp(ring[:,0])),depth_mm=float(np.ptp(ring[:,1])),ring=ring.copy()))
    trunk = items[0]
    check(np.allclose(trunk["v"][:u],ring,rtol=0,atol=1e-6),"身体颈圈点序不符")
    indices = np.r_[seam,len(v)+np.arange(len(trunk["v"])-u)]
    mapped = [[int(indices[i]) for i in f] for f in trunk["f"]]
    def boundary(faces):
        return {(int(a),int(b)) for f in faces for a,b in zip(f,(*f[1:],f[0]))
                if first<=a<first+u and first<=b<first+u}
    upper,lower = boundary(skin["f"]),boundary(mapped)
    if upper == lower:
        mapped = [row[::-1] for row in mapped]
        lower = boundary(mapped)
    check(len(upper)==u and upper=={(b,a) for a,b in lower},"颈圈未逐边对应")
    skin["v"] = np.vstack((skin["v"],trunk["v"][u:]))
    skin["f"].extend(mapped)
    _complete(skin)
    parts.extend(items[1:])
    return dict(shared_neck_vertices=u,neck_z_mm=float(ring[0,2]),head_scale=factor,origin_mm=origin.tolist())


def _finish(skin, body, suit):
    # Material bands on the native surface only. Keep the expression chart,
    # tooth bands and eyelid return intact when the face moves.
    verts = skin["v"]
    faces = skin["f"]
    corners = np.array([list(f)+[f[-1]]*(4-len(f)) for f in faces],int)
    x,y,z = verts[corners].mean(1).T
    mats = np.asarray(skin["materials"],int)
    palette = list(skin["colors"])
    if body and suit:
        # Tint a fitted study suit. Use the arm axis so both A and T stances
        # stop near the wrist, without introducing a separate garment mesh.
        shoulder = body["shoulder_width_mm"]*.5
        a = np.radians(body["arm_angle_deg"])
        along = (abs(x)-shoulder)*np.sin(a)+(body["shoulder_z_mm"]-z)*np.cos(a)
        wrist = body["arm"][-1][0]*.793
        arm = (abs(x)>shoulder*.95+np.sin(a)*wrist*.62)&(z>body["crotch_height_mm"]*.72)
        fabric = (z<body["neck_z_mm"])&(z>body["height_mm"]*.092)&(~arm|(along<wrist))
        mats[fabric] = len(palette)
        palette.append(tuple(suit))
    skin.update(colors=palette,materials=mats.tolist())


def _complexion(skin,eye):
    # Restrict the wash to unpainted skin. Use seam-relative coordinates so
    # moving the eyes moves both the lid shadow and the lower malar colour.
    vertices = skin["v"]
    params = skin["face_colors"]
    x0,z0 = eye.get("eye_x",31.5),eye["eye_z"]
    width,half = eye.get("eye_width",36),eye.get("eye_height",17)/2
    tint = np.array([.92,.345,.39])
    skin_color = np.array(skin["color"])
    corners = np.array([list(f)+[f[-1]]*(4-len(f)) for f in skin["f"]],int)
    x,y,z = vertices[corners].mean(1).T
    dx = abs(x)-x0
    shadow = np.exp(-((dx-.045*width)/(.61*width))**2-((z-z0-half-2)/5.2)**2)
    cheek = np.exp(-((dx-.23*width)/(.57*width))**2-((z-z0+half+6)/10.)**2)
    weight = np.clip((-.031*y-1.06),0,1)*(.25*shadow+.185*cheek)
    tones = np.rint(weight*48).astype(int)
    for i in np.flatnonzero(tones):
        key = tuple(sorted(skin["f"][i]))
        if key not in params:
            params[key] = tuple(skin_color+(tint-skin_color)*(tones[i]/48))


def assemble(mesh,grid,metrics,eye,mouth,body=None,front=None,side=None,style="neutral",suit=None):
    import character_eye, character_mouth
    skin = dict(name="Skin",v=mesh["v"].copy(),f=[list(f) for f in mesh["faces"]],
                style=style,color={"anime":(1.,.914,.884),"portrait":(1.,.864,.837)}.get(style,SKIN),shapes={},face_colors={})
    parts = [skin]
    reports = {}
    for module,name,options in ((character_eye,"eyes",eye),(character_mouth,"mouth",mouth)):
        pieces,reports[name] = module.build(skin,options)
        _complete(skin)
        parts.extend(pieces)
    if style!="neutral":
        _complexion(skin,eye)
    if body is not None:
        reports["joint"] = _join(parts,grid,metrics,body,front,side)
    check(len(set(p["name"] for p in parts))==len(parts),"角色分件名称冲突")
    reports["unused_removed"] = {}
    loops = [reports["eyes"]["L"],reports["eyes"]["R"],reports["mouth"]]
    for p in parts:
        _complete(p)
        reports["unused_removed"][p["name"]] = _compact(p,loops if p is skin else ())
        check(p["shapes"].keys()<=skin["shapes"].keys(),"附件含未知驱动")
    if body is not None:
        import character_body
        if suit:
            _finish(skin,body,suit)
        reports["body"] = character_body.measure(parts,body,front,side)
    return parts,reports
