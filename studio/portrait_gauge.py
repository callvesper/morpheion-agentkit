"""Head-study gauges. Front contour continuity and a fixed orthographic reference."""

import numpy as np

from morpheion_core.core import check


def border_edges(visible):
    edges = visible[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    unique, count = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    return unique[count == 1]


def chin_profile(p, tri, *, cutoff=-30, levels=(70, 80, 90)):
    """Trace the frontal lower contour. Sample both tangents 3 mm from each test point."""
    a, b, c = p[tri].transpose(1, 0, 2)
    edge = border_edges(tri[np.cross(b - a, c - a)[:, 1] < 0])
    mid = p[edge].mean(1)
    a, b = p[edge[(mid[:, 1] < cutoff) & (mid[:, 2] < 120)]].transpose(1, 0, 2)

    def across(axis, level):
        hit = (a[:, axis] < level) != (b[:, axis] < level)
        delta = b[hit] - a[hit]
        t = (level - a[hit, axis]) / delta[:, axis]
        return a[hit, 2 - axis] + t * delta[:, 2 - axis]

    x = np.arange(-39, 40)
    z = np.array([min(across(0, v), default=np.nan) for v in x])
    slope = np.degrees(np.arctan2(z[3:] - z[:-3], 3))
    bend = slope[3:] - slope[:-3]
    out = dict(缺测列=int(np.isnan(z).sum()), 宽mm={})
    if not out["缺测列"]:
        out.update(
            转角范围度=np.round([bend.min(), bend.max()], 3).tolist(),
            最小转角处Xmm=int(x[bend.argmin() + 3]),
        )
    for h, level in zip((70, 80, 90), levels, strict=True):
        hits = across(2, level)
        out["宽mm"][str(h)] = (
            round(float(np.ptp(hits)), 3) if np.any(hits < 0) and np.any(hits > 0) else None
        )
    return out


def outline(p, tri, reference, ears=()):
    """Fixed orthographic registration and silhouette intersections at the annotated rows."""
    yaw, pitch, roll = np.deg2rad(reference["观察角"])
    a, b, c = np.cos([yaw, pitch, roll])
    u, v, w = np.sin([yaw, pitch, roll])
    matrix = (
        np.array([[c, 0, -w], [0, 1, 0], [w, 0, c]])
        @ np.array([[1, 0, 0], [0, b, -v], [0, v, b]])
        @ np.array([[a, -u, 0], [u, a, 0], [0, 0, 1]])
    )
    projected = ((p - reference["模型锚mm"]) @ matrix.T)[:, [0, 2]]
    xy = projected * [1, -1] * reference["像素每mm"] + reference["图锚px"]
    p0, p1, p2 = xy[tri].transpose(1, 0, 2)
    # Image y is inverted. Keep only boundaries of the front-facing triangles.
    u, v = p1 - p0, p2 - p0
    border = border_edges(tri[u[:, 0] * v[:, 1] < u[:, 1] * v[:, 0]])
    # Clip after extracting the boundary. Clipping triangles first creates a
    # false silhouette at the root. A far lobule can hide the actual cheek.
    end = min((e["首点"] for e in ears), default=len(p))
    border = border[(border < end).all(axis=1)]
    mid = p[border].mean(1)
    region = border[(mid[:, 1] < 0) & (mid[:, 2] > 49)]
    a, b = xy[region].transpose(1, 0, 2)
    result = {}
    for name, select in (("画面左缘px", min), ("画面右缘px", max)):
        rows = []
        for x, y in reference[name]:
            match = (a[:, 1] < y) != (b[:, 1] < y)
            delta = b[match] - a[match]
            positions = a[match, 0] + (y - a[match, 1]) * delta[:, 0] / delta[:, 1]
            candidates = (
                positions[positions < reference["颏尖px"][0]]
                if select is min
                else positions[positions > reference["颏尖px"][0]]
            )
            rows.append([x, y, round(float(select(candidates) - x), 2) if len(candidates) else None])
        errors = [abs(item[2]) for item in rows if item[2] is not None]
        result[name] = dict(
            原图XY及横差=rows,
            可比=len(errors),
            缺测=len(rows) - len(errors),
            绝对差中位与峰px=np.percentile(errors, [50, 100]).round(2).tolist() if errors else None,
        )
    chin = xy[:end][(p[:end, 1] < -55) & (p[:end, 2] < 80)]
    check(len(chin), "该网格不在肖像头坯坐标系内")
    result["颏底最低点差px"] = (chin[chin[:, 1].argmax()] - reference["颏尖px"]).round(2).tolist()
    for ear in ears:
        if ear["侧"] == 1:
            # The new collar is still scalp, below the actual free margin.
            region = xy[ear["接区末点"] + 1 : ear["末点"] + 1]
            tip = region[region[:, 1].argmax()]
            result["画面右耳垂最低点差px"] = (tip - reference["画面右耳垂px"]).round(2).tolist()
    return result


def inspect(p, tri, reference, ears, verbose=False):
    face = outline(p, tri, reference, ears)
    front = chin_profile(p, tri)
    bad = []
    for name in ("画面左缘px", "画面右缘px"):
        if face[name]["缺测"]:
            bad.append(name + "缺测")
    if front["缺测列"] or None in front["宽mm"].values():
        bad.append("正面颏底缺测")
    elif front["转角范围度"][0] < -3 or front["转角范围度"][1] > 20:
        bad.append("正面颏底转角")
    if not verbose:
        face = dict(
            左右绝对差中位与峰px=[face[k]["绝对差中位与峰px"] for k in ("画面左缘px", "画面右缘px")],
            **{k: v for k, v in face.items() if k.endswith("最低点差px")},
        )
    return dict(**face, 正面颏底=front, 未过=bad)


def chin_transition(p, tri, shape):
    """Measure depth reversals and 12 mm chord sag on the exposed chin, below the lower lip."""
    from head_controls import inspection_offsets
    from morpheion_core.projection import rays

    layers = shape.get("修形", [])
    layers = layers if isinstance(layers, list) else [layers]
    pen = next((row for row in reversed(layers) if "雕刻" in row), None)
    if not pen or not any(layer["名称"] == "下巴" for layer in pen["雕刻"]):
        return {}
    offset = inspection_offsets(shape, pen.get("head_proportions", {}))
    z = np.arange(66 + offset["下巴"], 90 + offset["下唇"], .5)
    x = np.arange(-20, 21, 4)
    if len(z) < 25:
        return {"chin_transition": {"measured": False, "reason": "唇颏间距不足 12 mm"}}
    xy = np.stack(np.meshgrid(x, z), axis=-1).reshape(-1, 2)
    depth = rays(p, tri, "-Y", xy).reshape(len(z), len(x))
    # A ray below the free chin may hit the neck. Never bridge that gap.
    valid = np.isfinite(depth) & (depth > 45)
    windows = np.lib.stride_tricks.sliding_window_view(valid, 25, axis=0).all(axis=-1)
    central = abs(x) <= 8
    if not windows.any() or not valid[:, central].all():
        return {"chin_transition": {"measured": False, "reason": "颏部截线缺测或命中颈部"}}
    local = depth[:, central]
    retreat = np.maximum.accumulate(local, axis=0) - local
    sag = .5 * (depth[:-24] + depth[24:]) - depth[12:-12]
    i, j = np.unravel_index(np.where(windows, sag, -np.inf).argmax(), sag.shape)
    return {"chin_transition": dict(measured=True, chord_mm=12, sections=len(x),
                                    missing_windows=int((~windows).sum()),
                                    peak_sag_mm=round(float(max(0, sag[i, j])), 6),
                                    peak_xz_mm=[int(x[j]), round(float(z[i + 12]), 5)],
                                    central_retreat_mm=round(float(retreat.max()), 6))}
