"""Registered local coordinates, sparse probes and multi-view section profiles."""

from hashlib import sha256

import numpy as np

from figure_io import keys, label, number
from morpheion_agentkit.body_scan import component
from morpheion_agentkit.core import check
from morpheion_agentkit.profile_field import segments
from storage import digest

ANGLES = (0, 45, 90, -45)


def points(refs, v, bones):
    check(isinstance(refs, dict), "需要具名标点")
    out = {}
    for name, spec in refs.items():
        label(name)
        keys(spec, "点号 骨 坐标")
        check(len(spec) == 1, "一个标点只选一种定位方式")
        if "点号" in spec:
            i = spec["点号"]
            check(type(i) is int and 0 <= i < len(v), "标点点号越界")
            p = v[i]
        elif "骨" in spec:
            i = spec["骨"]
            if type(i) is str:
                matches = [j for j, (tag, _) in enumerate(bones) if tag == i]
                check(len(matches) == 1, "骨名缺失或不唯一，请核对骨编号")
                i = matches[0]
            check(type(i) is int and 0 <= i < len(bones), "骨号越界")
            p = bones[i][1]
        else:
            p = spec["坐标"]
            check(type(p) is list and len(p) == 3 and all(map(number, p)), "需要 3 个有限坐标")
        out[name] = np.asarray(p, float)
    return out


def frame(plan, marks):
    def vector(names):
        check(type(names) is list and len(names) == 2, "标尺和方向由两个具名点定义")
        a, b = names
        u = marks[b] - marks[a]
        check(np.linalg.norm(u) > 1e-10, "标尺或方向退化")
        return u

    scale = float(np.linalg.norm(vector(plan["标尺"])))
    origin = marks[plan["原点"]]
    axes = np.eye(3)
    if "横轴" in plan or "纵轴" in plan:
        x, z = vector(plan["横轴"]), vector(plan["纵轴"])
        z = z / np.linalg.norm(z)
        y = np.cross(z, x)
        check(np.linalg.norm(y) > 1e-8 * np.linalg.norm(x), "横轴与纵轴平行")
        y /= np.linalg.norm(y)
        axes = np.column_stack([np.cross(y, z), y, z])
    return origin, axes, scale


def gauges(plan, p):
    feats = {}
    for group, count in (("距离", 2), ("夹角", 3), ("弦高", 4)):
        specs = plan.get(group, {})
        check(isinstance(specs, dict), "量尺必须具名")
        for name, ref in specs.items():
            label(name)
            check(type(ref) is list and len(ref) == count, "量尺标点数不符")
            a, b = p[ref[0]], p[ref[1]]
            if group == "距离":
                result = np.linalg.norm(a - b)
            elif group == "夹角":
                u, v = a - b, p[ref[2]] - b
                size = np.linalg.norm(u) * np.linalg.norm(v)
                check(size > 1e-12, "夹角退化")
                result = np.degrees(np.arccos(np.clip(u @ v / size, -1, 1)))
            else:
                check(ref[3] in ("X", "Y", "Z"), "弦高方向取 X、Y 或 Z")
                result = (b - (a + p[ref[2]]) / 2)["XYZ".index(ref[3])]
            feats[group + "/" + name] = float(result)
    return feats


def profile(v, f, plan, feats):
    heights = plan["站高"]
    check(
        type(heights) is list
        and 2 <= len(heights) <= 201
        and all(map(number, heights))
        and all(a < b for a, b in zip(heights, heights[1:])),
        "需 2 至 201 个严格递增的相对站高",
    )
    mode = plan["截面"]
    check(mode in ("闭环", "外廓"), "截面取闭环或外廓")
    angles = np.radians(ANGLES)
    directions = np.stack((np.cos(angles), np.sin(angles)))
    sections = []
    for i, z in enumerate(heights):
        cut = segments(v, f, v[:, 2] - z)[:, :, :2]
        cut = cut[np.linalg.norm(cut[:, 0] - cut[:, 1], axis=1) > 1.0e-10]
        reading = component(cut, 0)
        status = reading["状态"]
        if not len(cut):
            status = "缺测"
        elif reading["分量"] != 1:
            status = "多分量"
        elif status == "缺测":
            status = "未跨中线"
        if mode == "闭环" and len(cut) and status == "闭环":
            edges = np.round(cut, 6)
            a, b = edges.transpose(1, 0, 2)
            reverse = (a[:, 0] > b[:, 0]) | ((a[:, 0] == b[:, 0]) & (a[:, 1] > b[:, 1]))
            edges[reverse] = edges[reverse, ::-1]
            if len(np.unique(edges, axis=0)) != len(cut):
                status = "重复边"
        valid = bool(len(cut)) and (mode == "外廓" or status == "闭环")
        row = {"高度": z, "状态": status, "有效": valid, "分量": reading["分量"]}
        tag = f"截面/{i:03d}/"
        if len(cut):
            xy = cut.reshape(-1, 2)
            projections = xy @ directions
            limits = np.stack((projections.min(0), projections.max(0)), axis=1)
            row["外廓"] = limits.tolist()
            for angle, (a, b) in zip(ANGLES, limits, strict=True):
                feats[tag + str(angle) + "/宽"] = float(b - a) if valid else None
                feats[tag + str(angle) + "/中心"] = float((b + a) / 2) if valid else None
        else:
            for angle in ANGLES:
                for kind in ("宽", "中心"):
                    feats[tag + str(angle) + "/" + kind] = None
        if mode == "闭环":
            for key in ("围", "面积"):
                feats[tag + key] = float(reading[key]) if valid else None
        sections.append(row)
    return sections


def measure(row, plan, data):
    keys(plan, "主类 部位 表面 原点 标尺 横轴 纵轴 站高 截面 距离 夹角 弦高")
    check(plan["主类"] in ("整体", "形体", "面部", "关节", "衣装"), "主类不符")
    label(plan["部位"])
    check(plan["表面"] in ("皮面", "衣装", "全装", "局部", "试片"), "表面类型不符")
    v, f, parts, bones = data
    ids = row["材质"]
    check(
        type(ids) is list
        and ids
        and all(type(i) is int and 0 <= i < len(parts) for i in ids)
        and len(set(ids)) == len(ids),
        "显式指定不重复的材质编号",
    )
    faces = np.concatenate([f[parts[k][1] : parts[k][2]] for k in sorted(ids)])
    check(len(faces) > 0, "所选材质无面")
    marks = points(row["标点"], v, bones)
    origin, axes, scale = frame(plan, marks)
    p = {k: (a - origin) @ axes / scale for k, a in marks.items()}
    verts = (v - origin) @ axes / scale
    feats = gauges(plan, p)
    slices = profile(verts, faces, plan, feats)
    # Extra duplicate screen for identical geometry in differently named archives.
    geom = np.round(verts[np.unique(faces)], 6)
    geom[geom == 0] = 0
    geom = geom[np.lexsort(geom.T)].astype("<f8")
    return {
        "协议摘要": digest(plan),
        "几何摘要": sha256(geom.tobytes()).hexdigest(),
        "校准": {"原点": origin.tolist(), "坐标轴": axes.tolist(), "基准长度": scale},
        "选中面数": len(faces),
        "截面": slices,
        "特征": feats,
        "缺测站数": sum(not z["有效"] for z in slices),
    }
