"""CPU preview and fit diagnostics for native character jobs.

Widths use the assembled neutral mesh at the reference station. Eyelid
and lip seams, profile probes and blank gauges are construction checks.
These measurements reuse the fitting inputs and cannot certify a match.
"""
from html import escape
import numpy as np

from quickview import basis, png, raster


def _geometry(faces):
    t = np.array([f[:3] for f in faces], np.int32).reshape(-1, 3)
    q = np.array([(f[0], f[2], f[3]) for f in faces if len(f) == 4], np.int32).reshape(-1, 3)
    return np.vstack((t, q))


def triangles(part):
    sizes = np.fromiter((len(f) for f in part["f"]), np.int32)
    slots = np.asarray(part["materials"], int)
    return _geometry(part["f"]), np.r_[slots, slots[sizes == 4]]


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


def _assembled(parts, report):
    """Map the entire assembled Basis back to native head millimetres."""
    v = np.vstack([part["v"] for part in parts])
    joint = report.get("joint")
    if joint:
        shift = [0., 0., report["body"]["height_mm"]]
        v = (v-shift)/joint["head_scale"] + joint["origin_mm"]
    offset = 0
    faces = []
    for part in parts:
        faces.append(_geometry(part["f"]) + offset)
        offset += len(part["v"])
    return v, np.vstack(faces), faces[0]


def _profile_probes(v, skin, parts, report, nose_z):
    """Construction distances from the nose support to two registered landmarks."""
    from head_sections import _section

    def foremost(center, offsets):
        rows = [_section(v, skin, center+d, None) for d in offsets]
        if all(len(points) for points in rows):
            return min(float(points[:, 1].min()) for points in rows)

    tip = foremost(nose_z, range(-4, 5))
    if tip is None:
        return {}
    result = {}
    lip = foremost(report["mouth"]["parameters"]["z"], (-1., 0., 1.))
    if lip is not None:
        result["nose_to_lip"] = lip-tip
    start = 0
    for part in parts:
        if part["name"] == "Eye_L":
            result["nose_to_iris"] = float(v[start, 1])-tip
            break
        start += len(part["v"])
    return result


def compare(observed, metrics, parts, report, folder):
    """Compare neutral geometry with observations, never the clamped targets.

    The image row is fixed by the observed chin and original calibration,
    not by the solved blank's chin height. Projection sees all assembled
    parts. At the chin a neck can define the entire outer silhouette. Without
    anatomical visibility labels, retain that span only as context. A missing
    comparison has no model value or signed residual.
    """
    from head_sections import projected_span

    unit = observed["mm_per_pixel"]
    top = observed["top_y"]
    raw = observed["raw_mm"]
    features = observed["features_px"]
    side_unit = (observed.get("side") or {}).get("mm_per_pixel")
    v, tri, skin = _assembled(parts, report)
    crown = metrics["crown_z"]
    chin = raw["chin_z"]
    chin_y = observed.get("chin_y", top + (crown-chin)/unit)
    source_crown = chin + (chin_y-top)*unit
    heights = dict(skull_width=205., face_width=132., jaw_width=.4*chin+.6*132.,
                   chin_width=chin+8., skull_depth=175.)
    rows = []

    def add(key, scope, target, value, **extra):
        status = "measured" if value is not None else "missing"
        rows.append(dict(metric=key, scope=scope, status=status, independent_acceptance=False,
                         image_px=None if target is None else round(float(target), 3),
                         model_px=None if value is None else round(float(value), 3),
                         error_px=None if value is None else (round(float(value-target), 3) or 0.), **extra))

    sections = dict(raw)
    for key in observed.get("excluded", ()):
        sections.setdefault(key, None)
    for key, target in sections.items():
        if key == "chin_z":
            # Kept for registration only. The internal blank landmark cannot
            # establish where the rendered chin ends against the neck.
            add(key, "blank_registration", chin_y, None, reason="internal_gauge_only")
            continue
        side = key == "skull_depth"
        pitch = side_unit if side else unit
        if key not in heights:
            continue
        scope = "side_projection" if side else "front_projection"
        if target is None or not pitch:
            add(key, scope, None, None, reason="reference_section_unobserved")
            continue
        down = source_crown-heights[key]
        z = crown-down
        span = projected_span(v, tri, z, axis=int(side))
        value = span/pitch if span is not None else None
        detail = dict(section_z_mm=round(float(z), 5))
        if not side:
            detail["row_y_px"] = round(float(top+down/unit), 3)
        if value is None:
            detail["reason"] = "no_projected_interval"
        elif key == "chin_width":
            detail.update(reason="neck_boundary_unconfirmed", silhouette_span_px=round(value, 3))
            value = None
        add(key, scope, target/pitch, value, **detail)

    profile = observed.get("profile")
    if profile and side_unit and "nose_y" in features:
        probes = _profile_probes(v, skin, parts, report, crown-(features["nose_y"]-top)*unit)
        for key in ("nose_to_iris", "nose_to_lip"):
            if key+"_mm" in profile:
                value = probes.get(key)
                add(key, "profile_fit_probe", profile[key+"_mm"]/side_unit,
                    None if value is None else value/side_unit)

    for key in ("mouth", "eye"):
        if not any(name.startswith(key+"_") for name in features):
            continue
        entry = report["mouth"] if key == "mouth" else report["eyes"]["L"]
        loop = v[entry["seam_ids"]]
        n = len(loop)
        upper, lower = loop[n//4], loop[3*n//4]
        mid = (upper+lower)*.5
        measured = {key+"_center": top+(crown-mid[2])/unit,
                    key+"_width": abs(loop[0, 0]-loop[n//2, 0])/unit}
        if key == "eye":
            measured.update(eye_height=(upper[2]-lower[2])/unit, eye_x=abs(mid[0])/unit)
        targets = features
        fit = report.get("eye_fit", {})
        if key == "eye" and "upper_lid_z" in fit.get("applied", {}):
            top_y, bottom_y = fit["central_rims_px"]
            targets = dict(features, eye_center=(top_y+bottom_y)*.5, eye_height=bottom_y-top_y)
        for name, value in measured.items():
            if name in targets:
                add(name, key+"_seam", targets[name], value)
    _chart(rows, folder/"fit.svg")
    return rows


def _chart(rows, path):
    """Qualify every row, and leave missing data off the signed-error plot."""
    labels = dict(front_projection="正面全宽", side_projection="侧面全深",
                  blank_registration="内部量规", profile_fit_probe="侧面标尺自检",
                  mouth_seam="唇缝自检", eye_seam="左睑缘自检")
    height = 108+len(rows)*34
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="940" height="{height}">',
           '<rect width="100%" height="100%" fill="#14212d"/>',
           '<g font-family="sans-serif" font-size="15" fill="#e6f4ef">',
           '<text x="20" y="29">拟合自检 · 装配后中性模型</text>',
           '<text x="294" y="29" fill="#a1b8ce">复用拟合标记，仅供诊断，不能作为独立验收。</text>',
           '<text x="20" y="62">项目</text><text x="195" y="62">测量范围</text>',
           '<text x="612" y="62" fill="#ffa96b">原图 px</text>',
           '<text x="718" y="62" fill="#67e5be">模型 px</text><text x="824" y="62">偏差 px</text>']
    limit = max((abs(r["error_px"]) for r in rows if r["error_px"] is not None), default=0.) or 1.
    for i, row in enumerate(rows):
        y = 94+i*34
        scope = labels[row["scope"]]
        if row.get("reason") == "neck_boundary_unconfirmed":
            scope = "颈部边界未确认"
        elif row.get("reason") == "reference_section_unobserved":
            scope = "原图截面缺测"
        elif "row_y_px" in row:
            scope += f' · 行 {row["row_y_px"]:.3f}'
        svg.append(f'<text x="20" y="{y}">{escape(row["metric"])}</text>')
        svg.append(f'<text x="195" y="{y}">{scope}</text>')
        delta = row["error_px"]
        if delta is not None:
            px = 462+110*delta/limit
            svg.extend([f'<line x1="462" y1="{y-5}" x2="{px:.2f}" y2="{y-5}" stroke="#5c8190" stroke-width="3"/>',
                        f'<circle cx="462" cy="{y-5}" r="5" fill="#ffa96b"/>',
                        f'<circle cx="{px:.2f}" cy="{y-5}" r="3.5" fill="#67e5be"/>'])
        for x, k in ((612, "image_px"), (718, "model_px"), (824, "error_px")):
            if row[k] is None:
                value = "缺测" if k != "error_px" and (k == "image_px" or row["image_px"] is not None) else "—"
            elif k == "error_px":
                value = f"{row[k]:+.2f}" if abs(row[k]) >= .005 else "0.00"
            else:
                value = f"{row[k]:.2f}"
            svg.append(f'<text x="{x}" y="{y}">{value}</text>')
    svg.append('</g></svg>')
    path.write_text("\n".join(svg), encoding="utf-8")
