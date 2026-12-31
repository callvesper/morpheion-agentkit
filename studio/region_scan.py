"""Blind, multi-scale candidate discovery. Input is only positions and grid connectivity."""

import numpy as np

from morpheion_agentkit.core import check, groups
from morpheion_agentkit.function_mesh import selector
from morpheion_agentkit.region import directions, guards, lattice


def contrast(points, info, blocked=None):
    """Normal displacement against cubic extrapolation on four material lines.
    Use both stride 1 and stride 2. Estimate observed asymmetry, not a defect depth.
    """
    ids = lattice(info)
    p = points[ids]
    check(min(ids.shape) >= 9, "材料网格每向至少 9 个独立点，请加密")
    du = np.roll(p, -1, 1) - np.roll(p, 1, 1)
    dv = np.roll(p, -1, 0) - np.roll(p, 1, 0)
    normal = np.cross(du, dv)
    area = np.linalg.norm(normal, axis=-1)
    normal /= np.maximum(area[..., None], 1e-12)
    valid = area > 1e-9
    for axis, wrap in enumerate([info["闭合V"], info["闭合U"]]):
        if not wrap:
            v = valid.swapaxes(0, axis)
            v[:4] = v[-4:] = False
    strength, short, wide, steps = [np.zeros(ids.shape) for _ in range(4)]
    for y, x in ((0, 1), (1, 0), (1, 1), (1, -1)):

        def shift(i, y=y, x=x):
            return np.roll(p, (y * i, x * i), (0, 1))

        def chord(i):
            return np.einsum("ijk,ijk->ij", shift(i) + shift(-i) - 2 * p, normal)

        h = np.linalg.norm(shift(1) - shift(-1), axis=-1) / 2
        a, b, c, d = chord(1), chord(2), chord(4), chord(8)
        for stride, l, m, r, spacing in (
            (1, a, b, c, h),
            (2, b, c, d, 2 * h),
            (3, chord(3), chord(6), chord(12), 3 * h),
        ):
            near, far = (m - 4 * l) / 6, (r - 4 * m) / 6
            ratio = np.minimum(abs(near), abs(far)) / (
                0.009 + 0.0008 * spacing**2 + 0.000085 * spacing**4
            )
            replace = valid & (ratio > strength)
            if stride > 1:
                if min(ids.shape) < stride * 8 + 1:
                    continue
                replace &= (h < (1.7 if stride == 2 else 1.0)) & (h >= (1.0 if stride == 2 else 0.5))
                # Do not interpret a long chord across a turn, squeezed chart or
                # intentional edge as evidence at its midpoint.
                for side in (-1, 1):
                    far_point = shift(side * 4 * stride)
                    width = np.linalg.norm(far_point - p, axis=2)
                    replace &= (width >= 0.8 * spacing * 4) & (width <= 1.2 * spacing * 4)
                    alignment = np.einsum(
                        "ijk,ijk->ij",
                        normal,
                        np.roll(normal, (y * 4 * stride * side, x * 4 * stride * side), (0, 1)),
                    )
                    replace &= alignment > 0.945
                    if blocked is not None:
                        for j in (1, 2, 4):
                            replace &= ~np.roll(
                                blocked.reshape(ids.shape),
                                (y * stride * side * j, x * stride * side * j),
                                (0, 1),
                            )
                for axis, wrap in enumerate([info["闭合V"], info["闭合U"]]):
                    if not wrap:
                        inside = replace.swapaxes(0, axis)
                        inside[: 4 * stride] = inside[-4 * stride :] = False
            for dest, value in zip((strength, short, wide, steps), (ratio, near, far, spacing)):
                dest[replace] = value[replace]
    return [x.ravel() for x in (valid, strength, short, wide, steps)]


def cluster(ids, info, mask):
    # Eight-neighbour connectivity with explicit wraps. No links across open rims.
    pairs = []
    for y, x in ((0, 1), (1, 0), (1, 1), (1, -1)):
        other = np.roll(ids, (-y, -x), (0, 1))
        use = mask[ids] & mask[other]
        if not info["闭合V"] and y:
            use[-1] = False
        if not info["闭合U"] and x:
            use[:, -1 if x == 1 else 0] = False
        pairs.append(np.column_stack([ids[use], other[use]]))
    return groups(mask, np.vstack(pairs))


def trend(block, p, info, basis, weights):
    # Direction of strongest changes in the discrete normal curvature.
    ids = lattice(info)
    y, x = divmod(block, ids.shape[1])

    def at(a, b):
        return p[ids[(y + a) % ids.shape[0], (x + b) % ids.shape[1]]]

    def lap(a, b):
        return (at(a + 1, b) + at(a - 1, b) + at(a, b + 1) + at(a, b - 1) - 4 * at(a, b)) @ basis[2]

    J = np.stack([(at(0, 1) - at(0, -1)) @ basis[:2].T, (at(1, 0) - at(-1, 0)) @ basis[:2].T], axis=1)
    grad = np.column_stack([lap(0, 1) - lap(0, -1), lap(1, 0) - lap(-1, 0)])
    grad = np.einsum("ijk,ik->ij", np.linalg.pinv(J), grad)
    vals, vecs = np.linalg.eigh((grad.T * weights) @ grad)
    return vals, vecs[:, ::-1]


def describe(block, p, info, score, short, wide, step):
    peak = int(block[score[block].argmax()])
    weight = score[block] ** 1.4
    center = np.average(p[block], axis=0, weights=weight)
    # A non-convex cluster can surround a quiet vertex.
    site = int(block[np.linalg.norm(p[block] - center, axis=1).argmin()])
    basis = directions(p, info, site)
    xy = (p[block] - center) @ basis[:2].T
    cov = (xy.T * weight) @ xy / weight.sum()
    eig, axes = np.linalg.eigh(cov)
    power, direction = trend(block, p, info, basis, weight)
    if power[1] > 2 * power[0] and eig[1] < 3 * eig[0]:
        axes = direction
    local = xy @ axes
    length = np.ptp(local, axis=0)
    angle = np.degrees(np.arctan2(*axes[::-1, 0]))
    h = float(np.median(step[block]))
    half = np.maximum(np.percentile(abs(local), 96, axis=0) * 1.26 + 0.74 * h, 3 * h)
    aspect = np.sqrt(eig[1] / max(eig[0], 1e-9))
    kind = "长转折" if aspect >= 1.85 else "局部起伏"
    return dict(
        类型=kind,
        UV=selector(info, site)["UV"],
        中心mm=p[site].round(5).tolist(),
        峰UV=selector(info, peak)["UV"],
        峰位mm=p[peak].round(5).tolist(),
        横轴度=round(float((angle + 90) % 180 - 90), 2),
        宽长mm=length.round(3).tolist(),
        建议半轴mm=half.round(2).tolist(),
        双跨残差mm=[round(float(x[peak]), 6) for x in (short, wide)],
        峰位步长mm=round(float(step[peak]), 5),
        跨度同号=bool(short[peak] * wide[peak] > 0),
        峰倍数=round(float(score[peak]), 4),
        点数=len(block),
    )


def observe(points, info, zones):
    ids = lattice(info)
    protected = guards(info, list(zones))
    excluded = np.zeros(ids.size, bool)
    for mask in protected.values():
        excluded |= mask
    return protected, excluded, *contrast(points, info, excluded)


def scan(points, info, zones=(), *, observed=None):
    ids = lattice(info)
    protected, excluded, valid, score, short, wide, step = observed or observe(points, info, zones)
    hits = []
    for block in cluster(ids, info, valid & ~excluded & (score >= 0.65)):
        if (score[block] >= 1).sum() < 3:
            continue
        extra = {}
        if score[block].max() < 2.25:
            # A narrow trough on a sparse grid can saturate both spans.
            # A broad, smooth turn instead grows rapidly with stencil size.
            a, b = short[block], wide[block]
            corroborated = block[
                (score[block] >= 1)
                & (a * b > 0)
                & (np.minimum(abs(a), abs(b)) >= 0.5 * np.maximum(abs(a), abs(b)))
            ]
            if len(corroborated) >= 5 and score[corroborated].max() >= 1.5:
                extra["双跨一致点"] = len(corroborated)
            else:
                # A dense patch can have a weaker response at the short
                # span. Require both lobes of the fourth difference, with
                # supporting samples of the same sign on the wider chord.
                agrees = (a * b > 0) & (score[block] >= 1.25)
                signs = [int(np.count_nonzero(agrees & (sign * a > 0))) for sign in (1, -1)]
                if score[block].max() < 2 or min(signs) < 4 or sum(signs) < 12:
                    continue
                extra["双跨正负点"] = signs
        hits.append(dict(describe(block, points, info, score, short, wide, step), **extra))
    hits.sort(key=lambda x: -x["峰倍数"])
    for i, item in enumerate(hits, 1):
        item["编号"] = "A" + str(i)
    return dict(
        全件点数=len(points),
        可测点=int(valid.sum()),
        不可测点=len(points) - int(valid.sum()),
        不可测范围="开放端与极点相邻四排、极点、平封心及退化标架",
        保护区可测点=int((valid & excluded).sum()),
        未保护可测点=int((valid & ~excluded).sum()),
        保护区超线点={k: int((mask & (score >= 1)).sum()) for k, mask in protected.items()},
        区数=len(hits),
        候选=hits,
    )


def retest(p, q, info, pen, stats, hit=None):
    """Blind comparison on identical material points, using the original local frame.

    A falling residual is only a screening signal. Geometric error against a known
    clean surface is measured independently in head_score.
    """
    from morpheion_agentkit.function_mesh import address

    zones = pen["保护区"]
    prior = observe(p, info, zones)
    post = observe(q, info, zones)
    index = scan(q, info, zones, observed=post)
    valid = prior[2] & post[2] & ~prior[1]
    before, after = prior[3], post[3]
    frame = np.asarray(stats["横纵法轴"])
    center = address(info, pen["定位"])
    xyz = (p[: len(valid)] - p[center]) @ frame.T
    r = np.linalg.norm(xyz[:, :2] / pen["半轴"], axis=1)
    r[abs(xyz[:, 2]) > 1.4 * max(pen["半轴"])] = np.inf
    rows = {}
    alerts = []
    for label, area in (
        ("内区", r < 0.73),
        ("过渡环", (r >= 0.73) & (r < 1)),
        ("外环", (r >= 1) & (r < 1.4)),
    ):
        ids = np.flatnonzero(area & valid)
        if not len(ids):
            rows[label] = dict(可比点=0)
            alerts.append(label + "缺少可比点")
            continue
        peak = ids[after[ids].argmax()]
        rows[label] = dict(
            可比点=len(ids),
            峰倍数前后=np.round([before[ids].max(), after[peak]], 4).tolist(),
            现峰UV=selector(info, int(peak))["UV"],
            新超线点=int(((before[ids] < 1) & (after[ids] >= 1)).sum()),
        )
    peak = address(info, {"UV": hit["峰UV"]}) if hit else center
    if hit and not valid[peak]:
        alerts.append("原峰不可比")
    if hit and pen["区域重建"] in ("邻域", "对侧"):
        if after[peak] >= before[peak]:
            alerts.append("原峰未降")
        if any(r[address(info, {"UV": h["峰UV"]})] < 1.4 for h in index["候选"]):
            alerts.append("同窗仍有候选")
    changed = np.linalg.norm(q - p, axis=1)[: len(r)]
    protected = float(changed[prior[1]].max(initial=0))
    outside = float(changed[r >= 1].max(initial=0))
    if max(protected, outside) > 5e-5:
        alerts.append("保护区或作用域以外发生位移")
    return index, dict(
        位置="原峰" if hit else "指定中心",
        峰倍数前后=np.round([before[peak], after[peak]], 4).tolist() if valid[peak] else None,
        分区=rows,
        保护区位移峰mm=round(protected, 7),
        圈外位移峰mm=round(outside, 7),
        需复核=alerts,
    )
