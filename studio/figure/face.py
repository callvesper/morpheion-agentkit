"""Read-only lower-face measurements. Coordinates are X across, +Y back, +Z up."""
from .figure_guide.guide import number, require

STATIONS = ("top", "U", "L", "F", "bottom", "C")
SPANS = ("LU", "FL", "CF", "CL", "CU")


def stations(eye, chin, seam):
    unit = (eye-chin)/100
    require(unit > 1e-8 and chin+.28*(seam-chin) < seam-12*unit and seam+12*unit < eye,
            "请核对颏底、唇缝与眼线高度，取样需覆盖唇缝上下两端")
    return unit, dict(top=seam+12*unit, U=seam+3*unit, L=seam-3*unit,
                      F=seam-12*unit, bottom=seam-14*unit, C=chin+.28*(seam-chin))


def relief(top, upper, lower, bottom):
    slope = (bottom-top)/26
    pu, pl = top+9*slope-upper, top+15*slope-lower
    return dict(弦面倾斜=6*slope, 上唇起伏=pu, 下唇起伏=pl, 起伏差=pu-pl)


def readout(depth, unit):
    require(isinstance(depth, dict) and set(depth) == set(STATIONS)
            and all(number(x) for x in depth.values()), "需要 top U L F bottom C 六处皮面深度，不补缺测")
    spans = {a+b: depth[a]-depth[b] for a, b in SPANS}
    return dict(后退量=spans, 归一化={k: v/unit for k, v in spans.items()},
                上下唇分解=relief(depth["top"], depth["U"], depth["L"], depth["bottom"]))


def corners(v, f, x, z, step, limits):
    """RMS of two directional second differences outside the central horizontal strip."""
    import numpy as np
    from morpheion_agentkit.continuity import project

    axis = np.arange(-80, 81)/4
    vertical = np.arange(-32, 33)/4
    depth, _ = project(v[:, [0, 2, 1]], f, x+axis*step, z+vertical*step)
    depth[(depth < limits[0]) | (depth > limits[1])] = np.nan
    dd = np.stack([np.roll(depth, 4, i)+np.roll(depth, -4, i)-2*depth for i in (0, 1)])
    result = {}
    for label, sign in (("负X", -1), ("正X", 1)):
        area = ((sign*axis >= 9) & (sign*axis <= 18))[None, :] & (
            (abs(vertical) >= 1.5) & (abs(vertical) <= 6))[:, None]
        values = dd[:, area]
        missing = int((~np.isfinite(values).all(axis=0)).sum())
        result[label] = dict(位置数=values.shape[1], 缺测=missing,
                             二阶差分均方根=None if missing else float(np.sqrt(np.mean(values**2))))
    return dict(步长=step, **result)


# (height above central seam, radius), in hundredths of eye-to-chin height.
LEVELS = (
    (14, 3),
    (11, 4),
    (8, 3),
    (5, 2),
    (-4.5, 2),
    (-7, 3),
    (-10, 3),
    (-13, 4),
    (-17, 5),
    (-21, 5),
    (-25, 5),
    (-29, 4),
    (-32, 3),
)


def patches(v, f, x, z, unit, limits, chin, radius_gain=1.0, samples=None):
    """Oriented surface jets. No imputation across cropped skin or missing rays."""
    import numpy as np
    from morpheion_agentkit.continuity import project
    from morpheion_agentkit.curvature import jet, shape
    from morpheion_agentkit.projection import bounds

    # Work in normalized X, height and posterior depth. Remove a common depth
    # origin before fitting, so translation cannot affect derivatives.
    points = (v[:, [0, 2, 1]] - [x, z, limits[0]]) / unit
    lo, hi = bounds(points, f)
    rows = []
    for t, radius in LEVELS:
        r = radius * radius_gain
        a = np.linspace(-r, r, 13)
        u, w = np.meshgrid(a, a)
        disc = u * u + w * w <= r * r * (1 + 1e-10)
        # A neck surface can fall inside the depth window below a short chin.
        height = (z - chin) / unit + t + w[disc]
        in_face = (height >= -1e-9) & (height <= 100 + 1e-9)
        for dx in (-8, 0, 8):
            active = (lo[0] <= dx + r) & (hi[0] >= dx - r) & (lo[1] <= t + r) & (hi[1] >= t - r)
            depth, _ = project(points, f[active], dx + a, t + a)
            y = depth[disc]
            ok = in_face & (y >= 0) & (y <= (limits[1] - limits[0]) / unit)
            if samples is not None:
                samples.append(np.where(ok, y, np.nan))
            row = dict(x=dx, t=t, r=r, 缺测=int((~ok).sum()), 拟合=None)
            if ok.all():
                sample = np.column_stack((u[disc], w[disc], y))
                c, error, _ = jet(sample, r)
                row["拟合"] = dict(
                    Dx=float(c[1]),
                    Dt=float(c[2]),
                    Dxx=float(c[3]),
                    Dxt=float(c[4]),
                    Dtt=float(c[5]),
                    残差P95=error,
                    主曲率=np.linalg.eigvalsh(shape(c)).tolist(),
                )
            rows.append(row)
    return dict(
        测区=rows,
        每区点数=int(disc.sum()),
        缺测区数=sum(r["拟合"] is None for r in rows),
        口径="眼颏高100格，正中唇缝为原点，t向上，深度向后。二阶导数和主曲率按每格计。"
        "Dxt为横纵混合项。检查残差和实际口缘，切勿横跨唇缝解释曲率。",
    )


def measure(spec, path=None, unit_name="mm", with_patches=False):
    require(isinstance(spec, dict) and all(number(spec.get(k)) for k in ("eye_z","chin_z","seam_z")),
            "需要 eye_z chin_z seam_z")
    eye, chin, z = (spec[k] for k in ("eye_z","chin_z","seam_z"))
    unit, h = stations(eye, chin, z)
    result = dict(单位=unit_name, 眼颏高=eye-chin, 每格=unit, 唇缝相对高度=(z-chin)/unit,
                  站高=h, 说明="深度向后为正。仅测外表面，闭合、露牙和动作须另查。")
    if path is None:
        require(not with_patches, "--patches 需要 --mesh")
        require(set(spec) == {"eye_z","chin_z","seam_z","depth"}, "手输需要 depth，网格取样请给 --mesh")
        depth = spec["depth"]
    else:
        try:
            import numpy as np
        except ImportError as exc:
            raise ValueError("取网格需 NumPy，请使用 studio/cli") from exc
        from figure_io import mesh
        from morpheion_agentkit.projection import rays
        from storage import sha

        require(set(spec) <= {"eye_z","chin_z","seam_z","center_x","depth_range","columns","corner_step"}
                and number(spec.get("center_x")), "网格需 center_x，不能混入手输深度或未知字段")
        x = spec["center_x"]
        limits = spec.get("depth_range")
        require(type(limits) is list and len(limits) == 2 and all(map(number, limits))
                and limits[0] < limits[1], "需要递增的皮面深度窗 depth_range")
        columns = spec.get("columns", [])
        require(type(columns) is list and len(columns) <= 512 and
                all(type(c) is list and len(c) == 2 and all(map(number, c)) for c in columns)
                and all(a[0] < b[0] for a,b in zip(columns, columns[1:])),
                "columns 需按 x 递增给出至多 512 个 [x, 唇缝高度]")
        points = [(x, h[k]) for k in STATIONS]
        for xx, zz in columns:
            _, local = stations(eye, chin, zz)
            points.extend((xx, local[k]) for k in ("top", "U", "L", "bottom"))
        result.update(网格摘要=sha(path), 中线=x, 深度窗=limits)
        try:
            v, f = mesh({"数据": path.name}, path.parent, {"数据摘要": result["网格摘要"]})
        except (KeyError, TypeError) as exc:
            raise ValueError("需要含 v 点阵和 f 三角面的 NPZ") from exc
        values = -rays(v, f, "-Y", np.array(points))
        valid = (values >= limits[0]) & (values <= limits[1])
        missed = [k for k, ok in zip(STATIONS, valid) if not ok]
        require(not missed, "正中首交缺测或超深度窗 " + " ".join(missed))
        n = len(STATIONS)
        depth = dict(zip(STATIONS, values[:n].tolist()))
        if columns:
            differences, parts = [], []
            for row, ok in zip(values[n:].reshape(-1, 4), valid[n:].reshape(-1, 4)):
                differences.append(float((row[2]-row[1])/unit) if ok[1:3].all() else None)
                parts.append(relief(*row.tolist()) if ok.all() else None)
            result["沿唇缝"] = dict(列=columns, 归一化LU=differences, 缺测列=differences.count(None),
                                  上下唇分解=parts, 分解缺测列=parts.count(None))
        if "corner_step" in spec:
            step = spec["corner_step"]
            require(number(step) and step > 0 and step/4 > np.spacing(max(abs(x),abs(z))),
                    "corner_step 需要有效正数")
            result["口角"] = corners(v, f, x, z, step, limits)
        if with_patches:
            result["双向曲面"] = patches(v, f, x, z, unit, limits, chin)
    return dict(**result, 深度=depth, **readout(depth, unit))


def lip_field(
    v,
    *,
    center,
    half_width,
    depth_radius,
    height_radius,
    spread,
    lift,
    rise,
    compression,
    upper_back,
    lower_front,
    pads=(),
):
    """Continuous displacement of both sides of a relaxed lip seam, millimetres."""
    import numpy as np
    from morpheion_agentkit.core import smootherstep
    from morpheion_agentkit.routes import number as scalar, vec

    x, y, z = (v - vec(center, 3, 1e6, "唇心")).T
    w, d, h = [
        scalar(x, 1e-4, 1e5, "半宽或半径")
        for x in (half_width, depth_radius, height_radius)
    ]
    u, t = x / w, z / h
    envelope = (
        smootherstep(2 - abs(u))
        * smootherstep(2 - 2 * abs(t))
        * smootherstep(2 - 2 * abs(y / d))
    )
    lateral = scalar(spread, -0.45 * w, 0.45 * w, "单侧展宽") * u
    vertical = scalar(rise, -h, h, "抬高") + scalar(
        lift, -h, h, "口角抬高"
    ) * smootherstep(abs(u))
    vertical -= scalar(compression, -0.5, 0.5, "压薄") * z * np.exp(-16 * t * t)
    depth = np.zeros_like(x)
    require(isinstance(pads, (list, tuple)) and len(pads) <= 32, "局部弧面参数过多")
    for row in [
        [0, h * 0.18, w * 0.7, h * 0.23, scalar(upper_back, -d, d, "上唇后收")],
        [0, -h * 0.15, w * 0.7, h * 0.24, -scalar(lower_front, -d, d, "下唇前送")],
        *pads,
    ]:
        cx, cz, rx, rz, amount = vec(row, 5, 1e5, "弧面")
        require(cx >= 0 and rx > 0 and rz > 0, "弧面半径或偏移无效")
        # Sum the two lobes instead of reflecting an absolute value through the midline.
        lateral_lobe = np.exp(-(((x - cx) / rx) ** 2))
        if cx:
            lateral_lobe += np.exp(-(((x + cx) / rx) ** 2))
        depth += amount * lateral_lobe * np.exp(-(((z - cz) / rz) ** 2))
    return (
        np.stack(
            (lateral * np.exp(-3 * t * t), depth, vertical * np.exp(-3 * t * t)), axis=1
        )
        * envelope[:, None]
    )


def preset(spec, path, inside=None, points=False):
    import numpy as np
    from figure_io import mesh
    from morpheion_agentkit.aperture import visibility, rim_strip, edge_strip
    from morpheion_agentkit.pose_correct import contact_rows
    from morpheion_agentkit.routes import number as scalar
    from storage import sha

    require(isinstance(spec, dict) and path is not None, "预制需要 JSON 和 --mesh")
    kind = spec.get("kind")
    require(kind in ("lip", "contact", "visibility"), "未知的开口预制")

    def load(file):
        fingerprint = sha(file)
        return mesh(
            {"数据": file.name}, file.parent, {"数据摘要": fingerprint}
        ), fingerprint

    (v, f), stamp = load(path)
    result = dict(kind=kind, 单位="mm", 网格摘要=stamp)
    if kind == "visibility":
        require(
            inside
            and not points
            and set(spec) - {"edge_paths"}
            == {
                "kind",
                "upper",
                "lower",
                "center",
                "views",
                "grid",
                "closed",
                "tolerance",
            },
            "可见性需要内层、睑缘、视角和容差",
        )
        target, digest = load(inside)
        args = spec["upper"], spec["lower"], len(v)
        if "edge_paths" in spec:
            strip = edge_strip(*args, f, spec["edge_paths"])
            result.update(沿边点数=[len(spec["edge_paths"][side]) for side in ("upper", "lower")],
                          跨接面数=len(strip))
        else:
            strip = rim_strip(*args)
        rows = visibility(
            (v, f),
            target,
            strip,
            **{k: spec[k] for k in ("center", "views", "grid", "closed", "tolerance")},
        )
        return dict(
            result, 内层摘要=digest, 视角=rows, 漏点数=sum(r["leaks"] for r in rows)
        )
    required = {"kind", "field", "limit"} | (
        {"closure"} if kind == "contact" else set()
    )
    require(
        not inside
        and required <= spec.keys() <= required | {"pins"}
        and isinstance(spec["field"], dict),
        "补形预制字段错误",
    )
    pins = spec.get("pins", [])
    require(
        type(pins) is list and all(type(i) is int and 0 <= i < len(v) for i in pins),
        "保护点号无效",
    )
    limit = scalar(spec["limit"], 1e-6, 1e4, "限移")
    try:
        if kind == "contact":
            rows = contact_rows(
                v, spec["field"], spec["closure"], pins=pins, limit=limit
            )
            result["强度"] = spec["closure"] ** 3
        else:
            delta = lip_field(v, **spec["field"])
            active = np.flatnonzero(np.any(delta != 0, axis=1))
            require(
                len(active) and not np.isin(active, pins).any(), "未命中或触及保护点"
            )
            rows = [[int(i), *delta[i].tolist()] for i in active]
    except TypeError as e:
        raise ValueError("请检查 field 的名称、参数和维数") from e
    peak = float(np.linalg.norm(np.array(rows)[:, 1:], axis=1).max())
    require(peak <= limit, "补形超出限移")
    result.update(点数=len(rows), 峰移mm=peak)
    if points:
        result["点移mm"] = rows
    return result
