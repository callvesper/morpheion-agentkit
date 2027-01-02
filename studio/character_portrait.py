"""Recover paired chromatic irises in an illustrated portrait with occluding hair.
All coordinates are local to the analysis frame. Fall back if landmarks disagree.
"""
import numpy as np


def _peaks(rgb, mask, center, top, bottom):
    # Use saturation in excess of the local skin tone. An accessory at just
    # one temple or one side of a profile is not a binocular observation.
    r,g,b = rgb.transpose(2,0,1).astype(float)
    scores = (r-.68*g-.32*b, b-.72*r-.28*g)
    h = bottom-top
    y,x = np.ogrid[:len(mask),:mask.shape[1]]
    zone = mask & (y>top+.39*h) & (y<top+.71*h) & (abs(x-center)<.32*h)
    result = None
    for name,field in zip(("red","blue"),scores):
        halves = [np.maximum(field-75,0)*zone*((x-center)*side>.05*h) for side in (-1,1)]
        n = max(2,round(.033*h))
        row = np.sqrt(halves[0].sum(1)*halves[1].sum(1))
        peak = np.convolve(row,np.ones(n),mode='same')
        cy = int(peak.argmax())
        if peak[cy]<.002*h*h:
            continue
        marks = []
        for a in halves:
            a = a * (abs(y-cy)<.036*h)
            col = a.sum(0)
            pos = int(np.argmax(np.convolve(col,np.ones(n*2+1),mode='same')))
            a *= abs(x-pos)<.05*h
            weight = a.sum()
            if weight<=0 or np.count_nonzero(a)<max(3,.00013*h*h):
                break
            px,py = (x*a).sum()/weight,(y*a).sum()/weight
            marks.append((px,py,np.sqrt((((x-px)**2)*a).sum()/weight)))
        if len(marks)!=2:
            continue
        (l,u,ls),(r,v,rs) = marks
        if not (.18*h<r-l<.45*h and abs(v-u)<.022*h and
                .004*h<min(ls,rs) and max(ls,rs)<2*min(ls,rs)):
            continue
        if result is None or peak[cy]>result[0]:
            result = peak[cy],name,marks
    return result


def _profile(side, front_mask, eye, lip, pitch, color):
    # Find a nose between the eye and upper lip. Ignore the rear hair edge.
    _,mask,meta = side
    h,w = mask.shape
    def rows(a):
        return np.flatnonzero(a.sum(1)>=max(2,.005*a.shape[1]))
    f,p = rows(front_mask),rows(mask)
    if min(len(f),len(p))<32:
        return None
    scale = float(np.ptp(p))/np.ptp(f)
    offset = p[0]-f[0]*scale
    eye,lip = round(eye*scale+offset),round(lip*scale+offset)
    if eye<0 or lip<=eye+8 or lip>=h:
        return None
    step = lip-eye
    a,b = eye+round(step*.29),lip-round(step*.13)
    if b-a<3:
        return None
    candidates = []
    for direction,arr in (("left",mask),("right",mask[:,::-1])):
        cols = np.argmax(arr,1)
        y = a+int(np.argmin(cols[a:b]))
        delta = float(np.median(cols[lip-2:lip+3])-cols[y])
        if not (.04*step<delta<.39*step and .32<(y-eye)/step<.81):
            continue
        region = cols[y:lip]
        if np.max(np.abs(np.diff(region)))>.22*step:
            continue
        if not mask[eye:lip+1].any(1).all():
            continue
        candidates.append((delta,direction,y,cols[y]))
    if not candidates:
        return None
    delta,direction,y,x = max(candidates)
    meta['mm_per_pixel'] = pitch/scale
    info = dict(direction=direction,nose_px=[int(x if direction=="left" else w-1-x),int(y)],
                nose_to_lip_mm=round(delta*pitch/scale,4),front_y=(y-offset)/scale)
    # Find the visible iris on the calibrated profile independently. A
    # hairpin or earring below the cheek cannot set the orbital depth.
    if side[0] is not None:
        cols = side[0] if direction=="left" else side[0][:,::-1]
        r,g,b = cols.transpose(2,0,1).astype(float)
        hue = r-.68*g-.32*b if color=="red" else b-.72*r-.28*g
        row,col = np.ogrid[:h,:w]
        iy,ix = np.where((hue>83)&(abs(row-eye)<.17*step)&
                         (col>x+.19*step)&(col<x+1.08*step))
        if len(ix)>=max(4,.001*step**2) and np.std(ix)<.117*step:
            u = float(np.median(ix))
            info.update(iris_px=[u if direction=="left" else w-1-u,float(np.median(iy))],
                        nose_to_iris_mm=round((u-x)*pitch/scale,4))
    return info


def read(front,side,base,reference_mm,frame):
    rgb,mask,meta = front
    center,top,bottom,_ = frame
    candidate = _peaks(rgb,mask,center,top,bottom)
    if not candidate:
        return None
    _,color,marks = candidate
    (left,yl,rl),(right,yr,rr) = marks
    cx,cy,d = (left+right)/2,(yl+yr)/2,right-left
    y,x = np.ogrid[:len(mask),:mask.shape[1]]
    r,g,b = rgb.transpose(2,0,1).astype(float)
    # Look for a short, warm line on the symmetry axis below the eyes.
    central = (abs(x-cx)<.29*d)&mask
    field = np.maximum(0,r-g-60)*central
    lower = (y[:,0]>cy+.49*d)&(y[:,0]<cy+1.09*d)
    row = field.sum(1)*lower
    lip = int(row.argmax())
    if row[lip]>0:
        # Refine to the dark oral cleft inside a wide tinted lip band.
        adjacent = np.flatnonzero(row>.7*row[lip])
        lip = int(adjacent[np.argmin(g[adjacent][:,abs(np.arange(g.shape[1])-cx)<.11*d].mean(1))])
    if row[lip]<d:
        return None
    ink = field * (abs(y-lip)<.088*d)
    xs = np.flatnonzero(ink.sum(0)>ink.sum(0).max()*.022)
    if len(xs)<3 or not (xs[0]<cx<xs[-1] and .24*d<xs[-1]-xs[0]<.58*d):
        return None
    # Require an actual chin edge on the axis, not the lower edge of the crop.
    profile = g[:,abs(np.arange(g.shape[1])-cx)<.048*d].mean(1)
    a,end = round(lip+.26*d),min(len(mask)-2,round(lip+.84*d))
    if a>=end:
        return None
    chin = a+int(np.argmin(profile[a:end]))
    if np.median(profile[lip+round(.15*d):a])-profile[chin]<29:
        return None
    crown = np.flatnonzero(mask[:,abs(np.arange(g.shape[1])-cx)<.13*d].mean(1)>.55)
    if not len(crown):
        return None
    hair = int(crown[0])
    # Hair depth at the crown is an estimate. The iris and lip coordinates
    # remain raw observations; the assumed inset is reported separately.
    origin = hair+round(.045*(chin-hair))
    span = chin-origin
    if not (.225<d/span<.39 and .44<(cy-origin)/span<.70):
        return None
    mm = reference_mm or base["crown_z"]-base["chin_z"]
    unit = mm/span
    boxes, brow = [],[]
    for sign,(px,py,sigma) in zip((-1,1),marks):
        zone = (abs(x-px)<.28*d)&(abs(y-py)<.17*d)
        outline = (g<77)&zone&mask
        inner = np.flatnonzero(((g<98)&zone&(abs(y-py)<.102*d)).sum(0)>=max(1,.014*d))
        if len(inner)<3:
            return None
        radius = max(sign*(px-inner[0]),sign*(px-inner[-1]))
        # The orbital centre lies just medial to the outer lash extension.
        half = float(np.clip(radius+sigma*.5,.20*d,.31*d))
        # Exclude the lash wing and brows from the opening height.
        core = np.flatnonzero((outline&(abs(x-px)<.095*d)).sum(1)>.045*d)
        if len(core)<3:
            return None
        runs = np.split(core,np.flatnonzero(np.diff(core)>max(2,.027*d))+1)
        run = min(runs,key=lambda a:min(abs(a-py)))
        low,high = float(run[0]),float(run[-1])
        if not (.07*d<high-low<.30*d):
            return None
        groups = []
        for u in (-1,1):
            section = (np.abs((x-px)*sign-u*half*.78)<.06*d)&outline
            line = np.flatnonzero(section.sum(1)>0)
            groups.append(np.percentile(line, 73 if u<0 else 28) if len(line) else py)
        boxes.append([px-half, low, px+half, high, float(groups[0]-groups[1])])
        rows = np.flatnonzero(((abs(x-px)<.21*d)&(g<104)&(y<low-.09*d)&(y>low-.29*d)).sum(1)>.12*d)
        if len(rows):
            brow.append(float(np.median(rows)))
    p = np.array(boxes)
    eye = float(np.mean(p[:,[1,3]]))
    features = dict(eye_boxes=boxes,iris_points=[[left,yl],[right,yr]],iris_color=color,
                    iris_radius=float(np.clip((rl+rr)*1.22,.085*d,.155*d)),
                    eye_x=d*.5,eye_center=eye,eye_tip=float(p[:,4].mean()),
                    eye_width=float(np.mean(p[:,2]-p[:,0])),eye_ink_height=float(np.mean(p[:,3]-p[:,1]+1)),
                    eye_height=float(.84*np.mean(p[:,3]-p[:,1]+1)),
                    mouth_center=lip,mouth_width=float(xs[-1]-xs[0]+1),mouth_x=float(xs[0]+xs[-1])*.5,
                    mouth_box=[int(xs[0]),lip-round(.07*d),int(xs[-1]),lip+round(.07*d)],corner=0.)
    if len(brow)==2:
        features["brow_y"] = float(np.mean(brow)+.026*d)
    profile = _profile(side,mask,eye,lip,unit,color) if side is not None else None
    review = ["hairline_estimated","occluded_sections"]
    if profile:
        features["nose_y"] = profile["front_y"]
    else:
        review.append("profile_unobserved")
    raw = {"chin_z":base["crown_z"]-mm}
    excl = ["skull_width","skull_depth","face_width"]
    for k,z in (("jaw_width",.4*raw["chin_z"]+.6*132),("chin_width",raw["chin_z"]+8)):
        if not raw["chin_z"]<z<base["crown_z"]:
            excl.append(k)
            continue
        j = round(chin-(z-raw["chin_z"])/unit)
        mid = round(cx)
        # Keep the connected light region at the jaw; a second light band
        # behind a dark boundary may be the neck or an ornament.
        line = np.median(g[j-1:j+2],0)
        threshold = line[mid]*.63
        edges = [np.flatnonzero(line[:mid][::-1]<threshold),np.flatnonzero(line[mid:]<threshold)]
        if any(not len(s) for s in edges) or max(s[0] for s in edges)>1.35*min(s[0] for s in edges):
            excl.append(k)
        else:
            raw[k] = float(sum(s[0] for s in edges)*unit)
    bounds = dict(chin_z=14.,jaw_width=8.,chin_width=3.)
    targets = {k:round(float(np.clip(v,base[k]-bounds[k],base[k]+bounds[k])),5) for k,v in raw.items()}
    limited = [k for k in raw if abs(raw[k]-targets[k])>.01]
    if limited:
        review.append("outline_limited")
    return dict(front=meta,side=side[2] if side else None,method="paired_iris",profile=profile,
        center_x=cx,top_y=origin,hair_y=hair,chin_y=chin,mm_per_pixel=unit,raw_mm=raw,targets=targets,
        excluded=excl,limited=limited,features_px=features,review=review)


def eye_depth(ref,mesh,eyes,metrics):
    """Estimate orbital displacement from a profile with a visible iris."""
    from character_eye import front, orbit_offset, pole_depth, MAX_RECESS
    profile = ref.get("profile")
    if not profile or "nose_to_iris_mm" not in profile:
        return
    x,z = eyes["eye_x"],eyes["eye_z"]
    nz = metrics["crown_z"]-(profile["front_y"]-ref["top_y"])*ref["mm_per_pixel"]
    if not metrics["chin_z"]+10<nz<metrics["crown_z"]-10:
        ref["review"].append("profile_unobserved")
        return
    skin = dict(v=mesh["v"],f=mesh["faces"])
    nose = front(skin,(0.,nz),(6.,7.))
    # Projection along -Y is affine in the depth offset while the same
    # triangles remain visible. Calibrate the response with a second sample.
    tip = float(nose(np.zeros(9),nz+np.arange(-4,5)).min())
    depth = pole_depth(skin,eyes)-tip
    trial = skin["v"].copy()
    trial[:,1] += MAX_RECESS*orbit_offset(trial,x,z)
    shift = pole_depth(dict(skin,v=trial),eyes)-tip-depth
    if shift<1.:
        ref["review"].append("profile_unobserved")
        return
    offset = MAX_RECESS*(profile["nose_to_iris_mm"]-depth)/shift
    if offset<0 or offset>MAX_RECESS:
        ref["review"].append("orbit_depth_limited")
    eyes["recess"] = round(float(np.clip(offset,0.,MAX_RECESS)),4)
    profile["pre_cut_estimate_mm"] = round(depth,4)
