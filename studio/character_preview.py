"""CPU material preview and registered line comparison for native character jobs."""
import numpy as np

from quickview import basis, png, raster


def triangles(part):
    sizes = np.fromiter((len(f) for f in part["f"]),np.int32)
    t = np.array([f[:3] for f in part["f"]],np.int32)
    q = np.array([(f[0],f[2],f[3]) for f in part["f"] if len(f)==4],np.int32).reshape(-1,3)
    slots = np.asarray(part["materials"],int)
    return np.vstack((t,q)),np.r_[slots,slots[sizes==4]]


def prepare(parts):
    # Shared vertex normals across material boundaries, including lip accents.
    indices,palette = [],[]
    offset = 0
    for p in parts:
        tri,m = triangles(p)
        indices.append(tri+offset)
        palette.append(np.asarray(p["colors"],np.float32)[m])
        offset += len(p["v"])
    return parts,np.vstack(indices),np.vstack(palette)


def panel(ready, pose, center, span, yaw, size, samples=1):
    parts,tri,palette = ready
    w,h = size
    width,height = w*samples,h*samples
    camera = basis((yaw,0))
    vertices = []
    for p in parts:
        v = p["v"]
        for key,amount in pose.items():
            if key in p["shapes"]:
                v = v+(p["shapes"][key]-p["v"])*amount
        vertices.append(v)
    xyz = (np.vstack(vertices)-center)@camera
    buf,ids = raster(xyz,tri,width,height,span/height,True,with_ids=True)
    visible = ids>=0
    n = buf[:,:,1:][visible]
    color = palette[ids[visible]]
    gain = np.clip(.705+.32*(n@np.array([-.42,.56,.71],np.float32)),.56,1.035)
    rim = (1-n[:,2])**3
    gloss = np.maximum(0,n@np.array([-.30,.34,.891],np.float32))**28
    rgb = np.full((height,width,3),[35,45,60],np.uint8)
    rgb[visible] = np.clip((gain[:,None]*color+(.086*rim+.036*gloss)[:,None])*255+.5,0,255)
    if samples==1:
        return rgb
    return (rgb.reshape(h,samples,w,samples,3).sum((1,3),dtype=np.uint16)//(samples*samples)).astype(np.uint8)


def preview(parts, report, pose, folder):
    ready = prepare(parts)
    v = parts[0]["v"]
    scale = report.get("joint",{}).get("head_scale",1.)
    eye = v[report["eyes"]["L"]["seam_ids"]].mean(0)
    center = [0.,eye[1]+(74-report.get("eye_recess_mm",0))*scale,v[:,2].max()-114*scale]
    samples = [(pose,0),({},32),({},90),
               ({"Blink_L":1.,"Blink_R":1.},0),({"Smile":1.},0),({"Mouth_Open":.8,"Smile":.55},-19)]
    panels = [panel(ready,w,center,250*scale,yaw,(376,416),2) for w,yaw in samples]
    png(folder/"expressions.png",np.vstack((np.hstack(panels[:3]),np.hstack(panels[3:]))))
    if "joint" in report:
        span = np.ptp(v,axis=0)
        height = max(span[2],span[0])*1.08
        center = (v.min(0)+v.max(0))/2
        png(folder/"figure.png",np.hstack([panel(ready,pose,center,height,yaw,(680,696),2) for yaw in (0,90)]))


def compare(observed, metrics, parts, report, folder):
    """Compare with the original marks, never with the constrained optimisation targets."""
    unit = observed["mm_per_pixel"]
    f = observed["features_px"]
    joint = report.get("joint")
    v = parts[0]["v"]
    if joint:
        v = (v-[0.,0.,report["body"]["height_mm"]])/joint["head_scale"]+joint["origin_mm"]
    measured = {}
    for key,r in (("mouth",report["mouth"]),("eye",report["eyes"]["L"])):
        loop = v[r["seam_ids"]]
        n = len(loop)
        mid = (loop[n//4]+loop[3*n//4])*.5
        measured[key+"_center"] = observed["top_y"]+(metrics["crown_z"]-mid[2])/unit
        measured[key+"_width"] = abs(loop[0,0]-loop[n//2,0])/unit
        if key=="eye":
            measured["eye_height"] = (loop[n//4,2]-loop[3*n//4,2])/unit
            measured["eye_x"] = abs(mid[0])/unit
    pairs = [(k,raw,metrics[k]) for k,raw in observed["raw_mm"].items()]
    profile = observed.get("profile")
    if profile:
        # Independent support planes on the actual Skin, including the lip pads.
        # Probe after welding the body, back in the head chart in millimetres.
        from head_sections import _section
        tri = triangles(parts[0])[0]
        def foremost(z):
            pts = _section(v,tri,z,-25.)
            return float(pts[:,1].min())
        nose = metrics["crown_z"]-(f["nose_y"]-observed["top_y"])*unit
        mouth = report["mouth"]["parameters"]["z"]
        if metrics["chin_z"]+4<nose<metrics["crown_z"]-4:
            tip = min(foremost(nose+d) for d in range(-4,5))
            projection = min(foremost(mouth+d) for d in (-1.,0.,1.))-tip
            if "nose_to_iris_mm" in profile:
                pole = next(p["v"][0,1] for p in parts if p["name"]=="Eye_L")
                if joint:
                    pole = pole/joint["head_scale"]+joint["origin_mm"][1]
                pairs.append(("nose_to_iris",profile["nose_to_iris_mm"],pole-tip))
            pairs.append(("nose_to_lip",profile["nose_to_lip_mm"],projection))
    pairs.extend((k,f[k]*unit,value*unit) for k,value in measured.items() if k in f)
    rows = []
    for k,a,b in pairs:
        pitch = observed["side"]["mm_per_pixel"] if k in ("skull_depth","nose_to_lip","nose_to_iris") else unit
        if k=="chin_z":
            # Absolute Z is measured up from the native origin. Display it
            # beside facial landmarks in image coordinates, increasing down.
            a,b = (observed["top_y"]*unit+metrics["crown_z"]-z for z in (a,b))
        rows.append(dict(metric=k,image_px=round(a/pitch,3),model_px=round(b/pitch,3),
                         error_px=round((b-a)/pitch,3)))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="820" height="{76+len(rows)*34}">',
           '<rect width="100%" height="100%" fill="#14212d"/>',
           '<g font-family="monospace" font-size="15" fill="#e6f4ef">',
           '<text x="20" y="32">Native fit  /  drawn and measured</text>',
           '<text x="474" y="32" fill="#ffa96b">IMAGE  px</text>',
           '<text x="600" y="32" fill="#67e5be">MESH  px</text><text x="724" y="32">DELTA</text>']
    limit = max(abs(item["error_px"]) for item in rows) or 1
    for i,r in enumerate(rows):
        y = 63+i*34
        px = 324+112*r["error_px"]/limit
        svg.extend([f'<text x="20" y="{y}">{r["metric"]}</text>',
                    f'<line x1="324" y1="{y-5}" x2="{px:.2f}" y2="{y-5}" stroke="#5c8190" stroke-width="3"/>',
                    f'<circle cx="324" cy="{y-5}" r="5" fill="#ffa96b"/>',
                    f'<circle cx="{px:.2f}" cy="{y-5}" r="3.5" fill="#67e5be"/>'])
        for x,k in ((474,"image_px"),(600,"model_px"),(724,"error_px")):
            svg.append(f'<text x="{x}" y="{y}">{r[k]:.2f}</text>')
    (folder/"fit.svg").write_text("\n".join(svg+["</g></svg>"]),encoding="utf-8")
    return rows
