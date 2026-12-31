"""Optional checks on explicitly named material points. No bone or axis presets."""

import numpy as np

from morpheion_agentkit.core import check


def materials(doc, archive, n, ids=None):
    """Two named sets can be required to stay apart, even within a fold sphere."""
    items = doc.get("分离核查", [])
    check(isinstance(items, list), "分离核查须为点集对列表")
    pairs, seen = [], set()
    for pair in items:
        check(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(s, str) and s and s in archive for s in pair)
            and pair[0] != pair[1]
            and frozenset(pair) not in seen,
            "分离核查须为两个不同的点集名，不能重复",
        )
        seen.add(frozenset(pair))
        a, b = (archive[s] for s in pair)
        check(
            all(m.dtype == bool and m.shape == (n,) for m in (a, b)) and not (a & b).any(),
            "分离核查须用两组不相交的原网格布尔点集",
        )
        if ids is not None:
            a, b = a[ids], b[ids]
        pairs.append((pair, a, b))
    return pairs


def separated(v, f, pairs, ids=None):
    """Check complete triangles from different materials, regardless of fold allowances."""
    from morpheion_agentkit.continuity import intersection_segment
    from morpheion_agentkit.lock_guard import tree

    report = []
    for names, first, second in pairs:
        a, b = (f[m[f].all(1)] for m in (first, second))
        check(len(a) and len(b), f"分离核查需要两侧都有完整三角面 {names}")

        def compact(faces):
            ix, local = np.unique(faces, return_inverse=True)
            return tree(v[ix], local.reshape(-1, 3))

        hits = compact(a).overlap(compact(b))
        count = 0
        example = None
        for i, j in sorted(hits):
            line = intersection_segment(v[a[i]], v[b[j]])
            if line is None:
                continue
            count += 1
            if example is None:
                nodes = np.stack((a[i], b[j]))
                example = dict(
                    面点号=(nodes if ids is None else ids[nodes]).tolist(), 交段mm=line.tolist()
                )
        report.append(
            dict(
                点集=names,
                完整面数=[len(a), len(b)],
                候选对=len(hits),
                严格相穿对=count,
                首例=example,
            )
        )
    return report


def zones(doc, archive, n, ids=None):
    items = doc.get("局部核查", [])
    check(isinstance(items, list), "局部核查须为列表")
    names = [b["名"] for b in doc["骨"]]
    result = {}
    for item in items:
        key = item["点集"]
        check(
            isinstance(key, str) and key and key not in result and key in archive,
            "点集缺失或重复",
        )
        mask = archive[key]
        check(mask.dtype == bool and mask.shape == (n,), "点集须为试片每个点给一个布尔值")
        mask = mask if ids is None else mask[ids]
        check(mask.any(), "没有点号覆盖检查区 " + key)
        excluded = item.get("排除骨", [])
        check(
            isinstance(excluded, list)
            and all(s in names for s in excluded)
            and len(set(excluded)) == len(excluded),
            "排除骨未定义或重复",
        )
        result[key] = mask, [names.index(s) for s in excluded]
    return result


def weights(w, groups):
    """Inspect the final trial weights, after any surface transfer."""
    report = {}
    for name, (mask, columns) in groups.items():
        idx = np.flatnonzero(mask)
        item = dict(点数=len(idx))
        if columns:
            cross = w[np.ix_(idx, columns)].sum(1)
            peak = int(cross.argmax())
            item.update(
                排除骨权重峰值=float(cross[peak]),
                峰值点号=int(idx[peak]) if cross[peak] > 0 else None,
                超过百万分之一点数=int((cross > 1e-6).sum()),
            )
        report[name] = item
    return report


def folds(v, f, groups, ids=None):
    """Angles between incident face normals. Report open and non-manifold edges separately."""
    out = {}
    for name, (mask, _) in groups.items():
        faces = f[mask[f].sum(1) >= 2]
        e = faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
        pick = np.flatnonzero(mask[e].all(1))
        edge = np.sort(e[pick].astype(np.int64), axis=1)
        key = edge[:, 0] * len(v) + edge[:, 1]
        order = key.argsort()
        _, start, count = np.unique(key[order], return_index=True, return_counts=True)
        shared = start[count == 2]
        check(len(shared), "点集没有可比的双面共边 " + name)
        pairs = order[shared[:, None] + np.arange(2)]
        corners = v[faces[pick[pairs] // 3]]
        normals = np.cross(corners[:, :, 1] - corners[:, :, 0], corners[:, :, 2] - corners[:, :, 0])
        length = np.linalg.norm(normals, axis=2)
        check(np.isfinite(length).all() and length.min() > 1e-12, "检查区存在退化面 " + name)
        unit = normals / length[:, :, None]
        cos = np.einsum("ij,ij->i", unit[:, 0], unit[:, 1])
        angles = np.degrees(np.arccos(cos.clip(-1, 1)))
        i = int(angles.argmax())
        a = edge[pairs[i, 0]]
        out[name] = dict(
            共边数=len(shared),
            单面边数=int((count == 1).sum()),
            多于两面边数=int((count > 2).sum()),
            峰值度=float(angles[i]),
            百分位95度=float(np.percentile(angles, 95)),
            峰值边点号=(a if ids is None else ids[a]).tolist(),
        )
    return out


def excursion(config, rows):
    """Each side uses its own reference pose. None in either pose stays None."""
    if "外缘基准姿" not in config:
        return
    index = config["外缘基准姿"]
    check(
        type(index) is int and 1 <= index <= len(rows) and config.get("外缘"),
        "外缘基准姿须从 1 起且须指定外缘",
    )
    start = rows[index - 1]["外缘"]
    for row in rows:
        for now, ref in zip(row["外缘"], start, strict=True):
            now["基准姿"] = index
            for a, b in zip(now["各刀"], ref["各刀"], strict=True):
                pairs = zip(a["距离mm"], b["距离mm"], strict=True)
                a["相对基准变化mm"] = [
                    p - q if p is not None and q is not None else None for p, q in pairs
                ]


def point_region(spec, rest, archive, name):
    """An original material selection, either a fixed box or an explicit point set."""
    if isinstance(spec, str):
        check(spec in archive, f"{name}缺少原点集 {spec}")
        selected = archive[spec]
        check(selected.dtype == bool and selected.shape == (len(rest),), f"{name}须为逐点布尔值")
    else:
        check(
            isinstance(spec, list)
            and len(spec) == 6
            and all(type(v) in (float, int) and np.isfinite(v) for v in spec),
            f"{name}须指定点集名或三个轴的上下界",
        )
        lo, hi = np.array(spec).reshape(3, 2).T
        check((lo < hi).all(), f"{name}上下界错误")
        selected = ((rest >= lo) & (rest <= hi)).all(1)
    check(selected.any(), f"{name}没有选中点")
    return selected


def strict_contacts(points, faces):
    """Static, two-sided proper intersections. Include nonadjacent triangles sharing a single corner."""
    from morpheion_agentkit.continuity import intersection_segment
    from morpheion_agentkit.lod_contact import candidates, spatial_order, fan_batches

    tri = points[faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(n, axis=1)
    check((size > 1.0e-12).all(), "折区检查发现退化三角面")
    n /= size[:, None]
    active = np.arange(len(faces))
    order = spatial_order(tri.mean(1))

    def clip(ids):
        # Reject only pairs for which intersection_segment would fail its
        # signed-plane test. Keep the final segment in full precision.
        for i in range(0, len(ids), 8192):
            batch = ids[i : i + 8192]
            for k in (0, 1):
                if not len(batch):
                    break
                a, b = batch[:, k], batch[:, 1 - k]
                d = np.einsum("nij,nj->ni", tri[a] - tri[b, 0, None], n[b])
                batch = batch[(d.min(1) < -1.0e-6) & (d.max(1) > 1.0e-6)]
            for a, b in batch:
                line = intersection_segment(tri[a], tri[b])
                if line is not None:
                    yield int(a), int(b), line

    for start in range(0, len(faces), 4096):
        i, j = candidates(points, points, faces, active[start : start + 4096], order)
        # candidates also visits pairs with a face outside the current batch.
        keep = i < j
        yield from clip(np.column_stack((i[keep], j[keep])))
    for pairs, ids in fan_batches(faces, active):
        # Both planes intersect at the shared corner. Opposite rays can only
        # touch at that corner. Preserve all same-direction candidates.
        a, b, c, d = (points[ids[:, 1:]] - points[ids[:, 0, None]]).transpose(1, 0, 2)

        def ray(u, v, normal):
            return (
                u * abs(np.einsum("ij,ij->i", v, normal))[:, None]
                + v * abs(np.einsum("ij,ij->i", u, normal))[:, None]
            )

        x = ray(a, b, np.cross(c, d))
        y = ray(c, d, np.cross(a, b))
        yield from clip(pairs[np.einsum("ij,ij->i", x, y) >= 0.0])


class Regions:
    """An explicit material gate. Zone membership never changes during flexion."""

    def __init__(self, spec, archive, rest, faces, mode, reference=False):
        from joint_sections import number

        self.f = faces
        self.reference = reference
        self.mode = mode
        self.rest = rest
        self.regions = {}
        allowed = {"搭盖区", "禁穿区", "外露区", "折线mm", "压褶区", "间隙两侧", "力学区"}
        check(isinstance(spec, dict) and not set(spec) - allowed, "未知分区字段")
        for key in ("搭盖区", "禁穿区", "外露区", "压褶区"):
            self.regions[key] = (
                point_region(spec[key], rest, archive, key)
                if key in spec
                else np.zeros(len(rest), bool)
            )
        if "压褶区" in spec:
            check(
                mode in ("搭盖", "待判断")
                and not (self.regions["压褶区"] & ~self.regions["搭盖区"]).any(),
                "压褶区须在搭盖区内，不能用于留隙或刚性运动",
            )
        self.active = (
            point_region(spec["力学区"], rest, archive, "力学区")
            if "力学区" in spec
            else np.ones(len(rest), bool)
        )
        self.has_seam = "折线mm" in spec
        self.seam = spec.get("折线mm", 0.0)
        check(number(self.seam), "折线mm 须为有限值")
        self.sheet = rest[faces, 1].mean(1) - self.seam
        self.gap = []
        if not reference and mode == "搭盖":
            check({"搭盖区", "外露区", "折线mm"} <= spec.keys(), "搭盖须声明搭盖区、外露区和折线mm")
            inner = self.regions["搭盖区"] & ~self.regions["禁穿区"] & ~self.regions["外露区"]
            eligible = inner[faces].all(1)
            check(
                (eligible & (self.sheet > 0)).any() and (eligible & (self.sheet < 0)).any(),
                "折线两侧都要有完整可搭盖面",
            )
        if not reference and mode == "留隙":
            pair = spec.get("间隙两侧")
            check(isinstance(pair, list) and len(pair) == 2, "留隙须指定两个原材料点集")
            left, right = [point_region(k, rest, archive, "间隙两侧") for k in pair]
            check(not (left & right).any(), "两个间隙点集重叠")
            self.gap = [faces[m[faces].all(1)] for m in (left, right)]
            check(all(len(t) for t in self.gap), "间隙两侧须含完整三角面")

    def inspect(self, p, radius, box, *, segments=None):
        counts = dict(褶内=0, 禁穿=0, 外露=0)
        witness = {}
        # An independent mesh verifier may already have supplied all strict
        # segments (in the same joint frame). CLI recipes always rescan.
        if segments is None:
            segments = strict_contacts(p, self.f)
        for i, j, line in segments:
            ids = self.f[[i, j]]
            # Both endpoints must be inside the convex window. A sphere midpoint
            # or one material vertex cannot authorize a straddling segment.
            inside = bool((np.linalg.norm(line, axis=1) <= radius).all())
            if box is not None:
                x, y = line[:, 1:].T
                inside &= bool(((x >= box[0]) & (x <= box[1]) & (y >= box[2]) & (y <= box[3])).all())
            m = self.regions
            if m["外露区"][ids].any():
                label, why = "外露", "交面涉及外露区"
            elif m["禁穿区"][ids].any() or not inside:
                label, why = "禁穿", "禁穿点或交段越界"
            elif not self.reference and not m["搭盖区"][ids].all():
                label, why = "禁穿", "两面未完全落在原搭盖区"
            elif self.reference and m["搭盖区"].any() and not m["搭盖区"][ids].all():
                label, why = "禁穿", "参照范围外"
            elif (not self.reference or self.has_seam) and self.sheet[i] * self.sheet[j] >= 0:
                label, why = "禁穿", "同侧折入或面心压线"
            elif not self.reference and self.mode not in ("搭盖", "待判断"):
                label, why = "禁穿", "当前运动方式不允许穿入"
            else:
                label, why = (
                    "褶内",
                    ("参照范围内的实测交段" if self.reference else "在指定范围内跨折线"),
                )
            counts[label] += 1
            if label not in witness:
                witness[label] = dict(面号=[i, j], 原点号=ids.tolist(), 交段mm=line.tolist(), 原因=why)
        out = dict(面对=counts, 首例=witness)
        if self.gap:
            from morpheion_agentkit.clearance import Tree, measure

            out["间隙"] = measure(*(Tree(p[tri]) for tri in self.gap))
        return out
